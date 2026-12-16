"""Batch-build structured entries from public-domain IA Calendar scans.

Given a list of volumes (Internet Archive identifier + reign), this fetches the
DjVu XML coordinate layer, runs the coordinate-aware parser (etl.aalt.parse_djvu,
which separates the marginal date/place column), and writes structured entries as
JSONL, one file per volume, plus a manifest with byte SHA-256 and a coverage
summary (entries, % dated, % with a place, detected year-range). Resumable and
throttled; the DjVu XML is cached so re-runs are free.

The parser AUTO-REPORTS each volume's detected year-range, which resolves the
"which Google re-host is which volume" problem (IA's metadata is unreliable):
parse it and read off the dates.

    # a small volume list (JSON: [{"id": "...", "reign": "edw3", "label": "..."}])
    python3 -m etl.aalt.build_ia --volumes volumes.json --out data/aalt/ia
    # or ad-hoc identifiers, all one reign:
    python3 -m etl.aalt.build_ia --ids calendarofpatent16grea --reign edw3 --out /tmp/ia

Falls back to the flattened _djvu.txt + etl.aalt.reader (which picks the English
calendar, the Latin or the Record Commission parser by edition) if a volume has
no DjVu XML.

Whichever path it took, the volume is then checked against the years its own
title page and running heads say it covers, and a date outside them is
withdrawn: see `validate`. Stdlib + the project's parser only.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import subprocess

from etl.net import curl_to_file, user_agent
from etl.urls import ia_download
import sys
import time

from . import parse_djvu, reader

UA = user_agent("ia-build")
THROTTLE = 2.0
TIMEOUT = 180


def _download(url: str, dest: str) -> int:
    """Download via the shared curl fetcher. Returns bytes written (0 on failure)."""
    ok = curl_to_file(url, dest, timeout=TIMEOUT, ua=UA, min_bytes=1)
    return os.path.getsize(dest) if ok else 0


def _fetch_cached(identifier: str, kind: str, cache_dir: str) -> str | None:
    """Fetch <id>_<kind> (kind: 'djvu.xml' | 'djvu.txt') to cache; return path or None."""
    os.makedirs(cache_dir, exist_ok=True)
    dest = os.path.join(cache_dir, f"{identifier}_{kind}")
    if os.path.exists(dest) and os.path.getsize(dest) > 100:   # non-empty guard
        return dest
    url = ia_download(identifier, f"{identifier}_{kind}")
    try:
        n = _download(url, dest)
        return dest if n > 100 else None
    except OSError as exc:
        print(f"  [fetch fail] {url}: {exc}", file=sys.stderr)
        if os.path.exists(dest):
            os.unlink(dest)
        return None


def _year_range(entries) -> tuple[str | None, str | None]:
    ds = sorted(e["entry_date"] for e in entries if e["entry_date"])
    return (ds[0], ds[-1]) if ds else (None, None)


# How far the DjVu page order may sit behind the leaf that holds it before the
# difference stops being a gap in the derivation and starts being a misread
# page number. Measured across the Inquisitions volumes, the real gaps run from
# -1 to +4 and the misreads land tens or hundreds of leaves away.
_LEAF_GAP = (-4, 8)


def align_leaves(entries: list, identifier: str, cache_dir: str) -> int:
    """Move every entry's leaf onto the Archive's own leaf numbering, and say by
    how much, on the median.

    A DjVu XML's OBJECTs are its pages, and the derivation drops leaves the
    Archive still serves: `page/leaf485` of calendarofinquis03grea prints page
    435, while the records the parser read off DjVu page 485 are on page 437.
    Not a constant, and not even constant WITHIN a volume: a leaf dropped
    halfway through moves everything after it, which is why volume 6 of the
    Edward II series divides 238 records at one offset and 195 at another.

    So each record is placed on the leaf the Archive says holds its printed
    page, and only a record whose own page could not be read, or was read as a
    page that sits an implausible distance away, is moved by the volume's
    median instead. Without this a reader who opened an entry's facsimile was
    shown a different page of the right book."""
    from .ocr_tesseract import page_map
    pm = page_map(identifier, cache_dir)
    if not pm:
        return 0
    first_leaf: dict = {}
    for leaf, page in sorted(pm.items()):
        first_leaf.setdefault(page, leaf)

    def gap(e):
        p, l = e.get("page_number"), e.get("leaf")
        if p is None or l is None or p not in first_leaf:
            return None
        d = first_leaf[p] - l
        return d if _LEAF_GAP[0] <= d <= _LEAF_GAP[1] else None

    gaps = sorted(g for g in (gap(e) for e in entries) if g is not None)
    if len(gaps) < 10:
        return 0
    med = gaps[len(gaps) // 2]
    for e in entries:
        if e.get("leaf") is None:
            continue
        g = gap(e)
        e["leaf"] += g if g is not None else med
    return med


def validate(entries: list, identifier: str, cache_dir: str) -> dict:
    """Withdraw every date the volume's own covers exclude, and say how many.

    The book states the years it holds, on its title page and at the head of
    nearly every page, and a date outside that is wrong by construction. It is
    also the one check that catches a misread regnal number, a misread reign
    and a misread day at once without anyone having to say which.

    The range is read from the flattened text rather than from the coordinate
    layer, because the title page and the running heads are exactly what the
    coordinate parser strips out on its way to the writs. That text is cached
    beside the XML and is fetched once.

    Two volumes already in the corpus say why this belongs here and not only in
    the pass that measures gaps: `calendarpatentr18offigoog` is A.D. 1340 to
    1343 by its 427 page heads and was ingested holding dates from 1320, and
    `calendarpatentr03offigoog` is 1350 to 1354 and was ingested holding dates
    to 1362.

    A range the volume itself contradicts wholesale is refused rather than
    acted on, at `reader.believable`. That guard is not decoration: the
    Inquisitions head their pages with a record number and a county rather than
    a year, so the range read off them is not a range, and all sixteen ingested
    Inquisitions volumes would have had every date they hold withdrawn."""
    txt = _fetch_cached(identifier, "djvu.txt", cache_dir)
    if not txt:
        return {"printed": [None, None], "outside": None}
    with open(txt, encoding="utf-8", errors="replace") as f:
        span = reader.printed_range(f.read())
    if not reader.believable(span, entries):
        return {"printed": [None, None], "outside": None}
    bad = reader.outside(entries, span)
    for e in bad:
        reader.undate(e)
    return {"printed": list(span), "outside": len(bad)}


def build_volume(vol: dict, cache_dir: str, out_dir: str, split: bool = True,
                 layout: str = "calendar", gate: bool = True) -> dict:
    ident, reign = vol["id"], vol.get("reign", "edw3")
    layout = vol.get("layout", layout)
    xml = _fetch_cached(ident, "djvu.xml", cache_dir)
    method = "coordinate"
    entries = (parse_djvu.parse_file(xml, reign=reign, split=split, layout=layout)
               if xml else [])
    if reign == "auto":               # the reign the volume's own pages settled on
        seen = collections.Counter(e.get("reign") for e in entries if e.get("reign"))
        reign = seen.most_common(1)[0][0] if seen else "auto"
    shift = align_leaves(entries, ident, cache_dir) if entries else 0
    # An empty coordinate parse is usually the wrong edition, not a bad scan:
    # the Latin volumes print no marginal date column for the coordinate parser
    # to separate, so it finds nothing to read however good the XML is. Fall
    # through to the flattened text and let etl.aalt.reader pick by edition.
    if not entries:
        txt = _fetch_cached(ident, "djvu.txt", cache_dir)
        if not txt:
            return {"id": ident, "reign": reign, "error": "no djvu.xml or djvu.txt"}
        entries = reader.parse_file(txt, identifier=ident, reign=reign, split=split)
        method = "flattened"

    checked = validate(entries, ident, cache_dir) if gate else {
        "printed": [None, None], "outside": None}
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"{ident}.jsonl")
    with open(out_path, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    y0, y1 = _year_range(entries)
    dated = sum(1 for e in entries if e["entry_date"])
    placed = sum(1 for e in entries if e.get("raw_location_text"))
    return {
        "id": ident, "reign": reign, "label": vol.get("label", ""),
        "method": method, "entries": len(entries), "leaf_shift": shift,
        "dated_pct": round(100 * dated / max(1, len(entries)), 1),
        "placed_pct": round(100 * placed / max(1, len(entries)), 1),
        "year_range": [y0, y1], "out": os.path.basename(out_path),
        "printed_range": checked["printed"], "outside": checked["outside"],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.build_ia", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--volumes", help="JSON list of {id, reign, label}")
    ap.add_argument("--ids", nargs="*", default=[], help="ad-hoc IA identifiers")
    ap.add_argument("--reign", default="edw3", help="reign for --ids")
    ap.add_argument("--out", default="data/aalt/ia", help="output dir for JSONL")
    ap.add_argument("--cache", default="data/aalt/ia_cache", help="DjVu cache dir")
    ap.add_argument("--no-split", action="store_true")
    ap.add_argument("--layout", default="calendar", choices=("calendar", "ipm"),
                    help="printed shape: a marginal date column, or the"
                         " Inquisitions' numbered record headings")
    ap.add_argument("--no-range-gate", action="store_true",
                    help="keep dates the volume's own printed range excludes"
                         " (they are wrong by construction; for diagnosis only)")
    args = ap.parse_args(argv)

    vols: list[dict] = []
    if args.volumes:
        vols = json.load(open(args.volumes, encoding="utf-8"))
    vols += [{"id": i, "reign": args.reign} for i in args.ids]
    if not vols:
        print("no volumes (use --volumes or --ids)", file=sys.stderr)
        return 2
    os.makedirs(args.out, exist_ok=True)

    results = []
    for k, vol in enumerate(vols):
        if k:
            time.sleep(THROTTLE)
        r = build_volume(vol, args.cache, args.out, split=not args.no_split,
                         layout=args.layout, gate=not args.no_range_gate)
        results.append(r)
        if "error" in r:
            print(f"[{k+1}/{len(vols)}] {r['id']}: ERROR {r['error']}", file=sys.stderr)
        else:
            lo, hi = r["printed_range"]
            print(f"[{k+1}/{len(vols)}] {r['id']} ({r['reign']}, {r['method']}): "
                  f"{r['entries']} entries, {r['dated_pct']}% dated, "
                  f"{r['placed_pct']}% placed, {r['year_range'][0]}..{r['year_range'][1]}"
                  + (f", printed {lo}-{hi}, {r['outside']} undated as outside it"
                     if lo else ", printed range unreadable, no check made"),
                  file=sys.stderr)
    with open(os.path.join(args.out, "build_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    ok = sum(1 for r in results if "error" not in r)
    print(f"\n{ok}/{len(results)} volumes built -> {args.out}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
