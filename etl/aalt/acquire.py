"""Download OCR text for inventory volumes (part 1: archive.org).

Usage:
    python3 -m etl.aalt.acquire --dry-run                 # print the plan
    python3 -m etl.aalt.acquire --limit 3                 # first 3 volumes
    python3 -m etl.aalt.acquire --series "Close Rolls"    # substring filter
    python3 -m etl.aalt.acquire                           # everything

Reads  data/aalt/aalt_calendar_inventory.csv (run parse_index first).
Writes data/aalt/texts/<series_slug>/<ia_identifier>.txt
       data/aalt/texts/<series_slug>/manifest.json   (url, sha256, fetched_at,
                                                      bytes per file)

Behaviour:
- only rows with ocr_class == 'ocr_text' AND host == 'archive.org' are
  downloaded (the U. Iowa HTML edition needs a different walker -- see
  docs/AALT_MIGRATION.md);
- resumable: a file already on disk whose size matches the manifest entry is
  skipped;
- throttled to 1 request / 2 seconds with an identifying User-Agent;
- text URL is https://archive.org/download/{id}/{id}_djvu.txt which follows
  redirects to the storage node.

Stdlib only.
"""
from __future__ import annotations

import argparse
import csv
import os
import hashlib
import json
import re
import shutil
import subprocess

from etl import net
from etl.net import curl_to_file, user_agent
from etl.textnorm import slugify
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from .pages import USER_AGENT

ROOT = Path(__file__).resolve().parents[2]
INVENTORY_CSV = ROOT / "data" / "aalt" / "aalt_calendar_inventory.csv"
from etl.urls import ia_djvu_text, ia_download
from .discover import djvu_text_name

TEXTS_DIR = ROOT / "data" / "aalt" / "texts"
THROTTLE_SECONDS = 2.0
TIMEOUT = 120


CANDIDATES_CSV = ROOT / "data" / "aalt" / "ia_candidates.csv"


def load_candidate_plan(series_filter: str | None, limit: int | None,
                        db_path: str | None = None):
    """The scans etl.aalt.discover found and the corpus has not ingested.

    The inventory lists what one bibliography linked; this lists what the
    Archive actually holds. Same download path, same manifest, same resume."""
    if not CANDIDATES_CSV.exists():
        raise SystemExit(f"missing {CANDIDATES_CSV}; run: python3 -m etl.aalt.discover")
    ingested = set()
    if db_path and os.path.exists(db_path):
        import re as _re
        import sqlite3 as _sq
        con = _sq.connect(f"file:{db_path}?mode=ro", uri=True)
        for (v,) in con.execute("SELECT volume_code FROM volumes"):
            m = _re.search(r"ia_(.+)$", v or "")
            if m:
                ingested.add(m.group(1))
        con.close()
    plan = []
    with open(CANDIDATES_CSV, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("status") not in ("proposed", "confirmed"):
                continue                     # a curator rejected it
            if row.get("has_text") != "yes" or row["identifier"] in ingested:
                continue
            if series_filter and series_filter.lower() not in row["series"].lower():
                continue
            plan.append({
                "series": row["series"],
                "ia_identifier": row["identifier"],
                "ia_text_url": ia_djvu_text(row["identifier"]),
                "years_label": f"{row.get('reign','')} {row.get('year_first','')}"
                               f"-{row.get('year_last','')}".strip(),
                "year_first": row.get("year_first") or "9999",
            })
    plan.sort(key=lambda r: (r["series"], r["year_first"]))
    return plan[:limit] if limit is not None else plan


def load_plan(series_filter: str | None, limit: int | None):
    if not INVENTORY_CSV.exists():
        raise SystemExit(f"missing {INVENTORY_CSV}; run: python3 -m etl.aalt.parse_index")
    plan = []
    with open(INVENTORY_CSV, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["ocr_class"] != "ocr_text" or row["host"] != "archive.org":
                continue
            if not row["ia_identifier"]:
                continue
            if series_filter and series_filter.lower() not in row["series"].lower():
                continue
            plan.append(row)
    # stable order: series then first year
    plan.sort(key=lambda r: (r["series"], r["year_first"] or "9999"))
    if limit is not None:
        plan = plan[:limit]
    return plan


def load_manifest(series_dir: Path) -> dict:
    """This series' record of what has been downloaded and from where.

    An ABSENT manifest beside volumes that are already on disk is not an empty
    manifest, and treating it as one deletes the record of every volume in the
    directory the next time anything is saved. That is not hypothetical: this
    repository's `data/aalt/texts/` manifests are tracked inside a directory the
    .gitignore excludes, so in a sparse checkout they are tracked-but-not-
    materialised, `manifest.json` does not exist, and one Wayback run wrote a
    fresh 15-entry manifest over the record of 58 archive.org volumes whose text
    was sitting in the same folder. Nothing failed and nothing said so.

    So an empty manifest is only believed when the directory is empty too.
    Restoring the file (`git checkout -- <path>`) is the fix, and the caller is
    told that rather than left to find out from a diff."""
    mpath = series_dir / "manifest.json"
    if mpath.exists():
        return json.loads(mpath.read_text(encoding="utf-8"))
    already = sorted(p.name for p in series_dir.glob("*.txt")) if series_dir.exists() else []
    if already:
        raise SystemExit(
            f"{mpath} is missing but {len(already)} volume(s) are already in"
            f" {series_dir}. Saving now would drop their record. Restore it"
            f" first: git checkout -- {mpath}")
    return {}


def save_manifest(series_dir: Path, manifest: dict) -> None:
    (series_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def is_ocr_text(path: Path) -> bool:
    """Is this file a book's OCR text, rather than a server's error page?

    Deliberately a content test, not a size test: a short book is still a book,
    but no printed volume's text layer opens with markup. The Archive answers a
    lending-restricted item with an HTML page, and volumes fetched before
    etl.net learned to reject those are still on disk carrying a manifest entry
    with a byte count, so 'the size we wrote down' proves nothing."""
    try:
        with open(path, "rb") as f:
            head = f.read(400)
    except OSError:
        return False
    return not head.lstrip().startswith(b"<")


def download(url: str, dest: Path, retries: int = 1) -> tuple[int, str]:
    """Fetch url -> dest via the shared curl fetcher (this machine's Python SSL
    fails where curl succeeds), then hash the landed file. (bytes, sha256hex).

    `retries` is passed through because the Archive's storage nodes drop a
    transfer often enough that a single attempt calls a readable book missing."""
    if not curl_to_file(url, str(dest), timeout=TIMEOUT, ua=USER_AGENT,
                        min_bytes=1, retries=retries):
        raise OSError(f"download failed: {url}")
    if not is_ocr_text(dest):
        dest.unlink(missing_ok=True)
        raise OSError(f"not OCR text, an error page answered: {url}")
    sha = hashlib.sha256()
    with open(dest, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            sha.update(chunk)
    return dest.stat().st_size, sha.hexdigest()


def download_text(identifier: str, url: str, dest: Path) -> tuple[int, str, str]:
    """One volume's OCR text. Returns (bytes, sha256hex, the url that worked).

    The conventional <id>/<id>_djvu.txt is right for most items and costs a
    single request, so it is tried first. When it fails the item is asked what
    its text file is actually called (discover.djvu_text_name, whose metadata
    fetch is cached) and the real URL is tried once. Returning the URL that
    worked keeps the manifest a record of where the bytes came from.

    Both attempts are retried, because download()'s default of one attempt is
    not enough here: curl's timeout bounds the whole transfer rather than the
    connect, so a 3 MB volume from a slow storage node fails outright and the
    conventional-URL attempt then spends a metadata fetch chasing a filename
    that was never the problem. Calendar of Close Rolls 1369-1374 failed that
    way on a run where the same URL fetched by hand in 6 seconds."""
    try:
        nbytes, digest = download(url, dest, retries=3)
        return nbytes, digest, url
    except OSError:
        name = djvu_text_name(identifier)
        alt = ia_download(identifier, name) if name else None
        if not alt or alt == url:
            raise
        nbytes, digest = download(alt, dest, retries=3)
        return nbytes, digest, alt


# --------------------------------------------------------------------------
# Part 2: a dead library site, read out of the Wayback Machine
#
# See the long note in etl.aalt.discover. The University of Iowa served the
# Calendar of Patent Rolls as one PDF per printed page, each carrying an OCR
# text layer; the site is gone and the Internet Archive's 2016 crawl of it is
# not. A volume here is therefore ~600 fetches rather than one, and the text
# is extracted locally instead of downloaded, but everything downstream is
# unchanged: what lands is a plain .txt in the same directory, with the same
# manifest, and pickscan, gapfill and ingest never learn where it came from.
WAYBACK_RAW = "https://web.archive.org/web/{ts}id_/{url}"
WAYBACK_CACHE = ROOT / "data" / "aalt" / "wayback_cache"
WAYBACK_JOBS = 3                 # concurrent requests to web.archive.org
WAYBACK_BACKOFF = (5, 15, 45, 120, 300)   # seconds to wait out a refusal
WAYBACK_CHUNK = 25               # pages per connection
_UTF16 = re.compile(rb"^\xfe\xff")


def pdf_meta(path: Path, key: str) -> str:
    """One field of a PDF's Info dictionary, read off the bytes.

    Deliberately not pdfinfo: this is the only metadata this project wants,
    every one of these files writes it uncompressed, and shelling out per page
    would triple the cost of a volume. PDFlib writes the value in UTF-16BE
    with a byte-order mark."""
    m = re.search(rb"/" + key.encode() + rb"\s*\(([^)]*)\)", path.read_bytes())
    if not m:
        return ""
    raw = m.group(1)
    return (raw[2:].decode("utf-16-be", "replace") if _UTF16.match(raw)
            else raw.decode("latin-1", "replace")).strip()


def wayback_fetch(ts: str, url: str, dest: Path,
                  backoff: tuple = WAYBACK_BACKOFF) -> bool:
    """One archived file, as it was served. True when a PDF lands.

    The `id_` flag asks the Wayback Machine for the original bytes rather than
    its rewritten viewer page, and the magic-number test is the same guard
    is_ocr_text gives the text path: curl exits 0 on an error page, and an
    error page saved as p0231.pdf would be skipped as complete for ever.

    The backoff is the whole design, not a nicety. Asked for more than about
    three archived originals at once, web.archive.org stops answering this IP
    altogether: curl reports no HTTP status at all in a fifth of a second, and
    it stays that way for minutes. A run that treated that as "page missing"
    would assemble a book out of the pages that happened to arrive and write a
    confident manifest over the hole. So a refusal waits, for longer each
    time, and only a page that is still unavailable after the last wait is
    called missing."""
    if dest.exists() and dest.stat().st_size > 400 and _is_pdf(dest):
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    for i, wait in enumerate((0,) + tuple(backoff)):
        if wait:
            time.sleep(wait)
        if curl_to_file(WAYBACK_RAW.format(ts=ts, url=url), str(dest),
                        timeout=TIMEOUT, ua=USER_AGENT, min_bytes=400,
                        retries=1):
            if _is_pdf(dest):
                return True
            dest.unlink(missing_ok=True)     # an error page, not a page image
            return False
    return False


def _is_pdf(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(5) == b"%PDF-"
    except OSError:
        return False


def wayback_fetch_batch(jobs_: list, timeout: int = 900) -> int:
    """Fetch many archived files down ONE connection. -> how many landed.

    `jobs_` is [(timestamp, url, destination)]. curl is handed every URL in a
    single invocation, so it opens one TCP connection and keeps it, and this is
    what makes reading a per-page site out of the Wayback Machine possible at
    all. Measured on 8 August 2026 against the same pages:

        a new connection per page      3 pages, then refused for a minute
        one connection, 30 pages       30/30 in 57s
        three connections, 75 pages    75/75 in 59s

    So what web.archive.org rate-limits is connections, not requests, and the
    fast way here is also the polite one: three connections is fewer than a
    browser opens to read one page."""
    if not jobs_:
        return 0
    net.curl_batch_to_files(
        [(WAYBACK_RAW.format(ts=ts, url=url), dest) for ts, url, dest in jobs_],
        timeout=timeout, ua=USER_AGENT)
    # ITS count is "a file landed"; OURS is "a PDF landed", which is the
    # question here, so the loop below is not redundant with it.
    landed = 0
    for _ts, _url, dest in jobs_:
        if _is_pdf(dest):
            landed += 1
        else:
            dest.unlink(missing_ok=True)   # curl leaves a stub on a refusal
    return landed


def pdf_span(ts: str, url: str, cache_dir=WAYBACK_CACHE) -> tuple:
    """(first year, last year) as one page PDF states them, or (None, None).

    The Iowa files carry their volume's printed range in /Subject
    ("1354-1358"), so the span costs one page rather than a whole volume and
    comes from the file instead of from a catalogue."""
    dest = Path(cache_dir) / "meta" / (re.sub(r"\W+", "_", url)[-80:] + ".pdf")
    if not wayback_fetch(ts, url, dest):
        return None, None
    m = re.match(r"(\d{3,4})\s*-\s*(\d{3,4})", pdf_meta(dest, "Subject"))
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def pdf_text(path: Path) -> str:
    """The page's own OCR layer. Empty string when the page carries none."""
    po = subprocess.run(["pdftotext", "-layout", "-q", str(path), "-"],
                        capture_output=True)
    return po.stdout.decode("utf-8", "replace") if po.returncode == 0 else ""


def page_copy(vol: str, page: int, cache_dir=WAYBACK_CACHE) -> Path:
    """Where the fetch keeps its copy of one printed page of an Iowa volume.

    One home for the shape, because `scripts/source_urls_resolve.py --fetched`
    compares what a citation serves with exactly this file: a second spelling
    of the path is how a check ends up comparing against a file nobody
    wrote."""
    return Path(cache_dir) / "pdf" / vol / f"p{page:04d}.pdf"


def assemble_volume(vol: str, pages: dict, dest: Path, cache_dir=WAYBACK_CACHE,
                    jobs: int = WAYBACK_JOBS, quiet: bool = False) -> dict:
    """Fetch every archived page of `vol` and write one volume text.

    Pages are joined in the book's own order with a form feed between them,
    which is what a printed volume's text layer looks like anyway, so the
    reader's page-head spine works on this exactly as it works on a scan from
    the Archive. Returns a provenance record: how many pages the index
    promised, how many landed, and which are missing.

    Fetched a few at a time, and this is the difference between a usable tool
    and an unusable one rather than a micro-optimisation. The Wayback Machine
    resolves one archived original in about five seconds, so 7,400 pages
    sequentially is ten hours; the whole point of a per-page site is that the
    pages are independent. `jobs` is deliberately small: this is somebody
    else's archive doing us a favour, and the pacing it buys (two or three
    requests a second) is the pacing a polite crawler would have chosen
    anyway."""
    nums = sorted(pages)
    paths = {n: page_copy(vol, n, cache_dir) for n in nums}
    # Two passes. The first takes the volume down a few long-lived connections;
    # the second picks up whatever that dropped, one page at a time with the
    # backoff, so a transient refusal never becomes a hole in the book.
    for attempt in (1, 2, 3, 4):
        todo = [n for n in nums if not _is_pdf(paths[n])]
        if not todo:
            break
        if not quiet:
            print(f"        {vol}: pass {attempt}, {len(todo)} pages to fetch",
                  flush=True)
        if attempt < 4:
            chunks = [[(pages[n][0], pages[n][1], paths[n])
                       for n in todo[i:i + WAYBACK_CHUNK]]
                      for i in range(0, len(todo), WAYBACK_CHUNK)]
            done = 0
            with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
                for got in pool.map(wayback_fetch_batch, chunks):
                    done += got
                    if not quiet and done % 200 < WAYBACK_CHUNK:
                        print(f"        {vol}: {done}/{len(todo)}", flush=True)
        else:
            for n in todo:
                wayback_fetch(*pages[n], paths[n])
    got, missing, chunks = 0, [], []
    for num in nums:
        text = pdf_text(paths[num]) if _is_pdf(paths[num]) else ""
        if not text.strip():
            missing.append(num)   # never fetched, or an image-only page
            continue
        got += 1
        chunks.append(text)
    dest.parent.mkdir(parents=True, exist_ok=True)
    body = "\f".join(chunks)
    dest.write_text(body, encoding="utf-8")
    return {"pages_indexed": len(pages), "pages_read": got,
            "pages_missing": missing[:40], "bytes": len(body.encode("utf-8")),
            "sha256": hashlib.sha256(body.encode("utf-8")).hexdigest()}


def load_wayback_plan(volumes: list | None, limit: int | None) -> list:
    """The Iowa volumes a curator has left as wanted, in reign order."""
    from .discover import IOWA_SERIES, WAYBACK_OUT
    path = Path(WAYBACK_OUT)
    if not path.exists():
        raise SystemExit(f"missing {path}; run: "
                         "python3 -m etl.aalt.discover --wayback")
    want = {v.lower() for v in volumes} if volumes else None
    plan = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if row.get("status") not in ("proposed", "confirmed"):
                continue                     # a curator rejected it
            if want and row["volume"].lower() not in want:
                continue
            row.setdefault("series", IOWA_SERIES)
            plan.append(row)
    plan.sort(key=lambda r: (r.get("year_first") or "9999", r["volume"]))
    return plan[:limit] if limit is not None else plan


def acquire_wayback(volumes: list | None, limit: int | None,
                    dry_run: bool = False, jobs: int = WAYBACK_JOBS) -> int:
    from .discover import iowa_volumes
    plan = load_wayback_plan(volumes, limit)
    print(f"{len(plan)} preserved volume(s) in plan")
    if not plan:
        return 0
    if not dry_run and not shutil.which("pdftotext"):
        raise SystemExit("pdftotext not found: install poppler "
                         "(brew install poppler / apt install poppler-utils)")
    index = iowa_volumes() if not dry_run else {}
    failures = 0
    for row in plan:
        vol = row["volume"]
        series_dir = TEXTS_DIR / slugify(row["series"], "_")
        dest = series_dir / f"iowa_{vol}.txt"
        label = f"{row.get('reign','')} {row.get('year_first','')}-{row.get('year_last','')}"
        manifest = load_manifest(series_dir) if series_dir.exists() else {}
        entry = manifest.get(dest.name)
        if (dest.exists() and entry and dest.stat().st_size == entry.get("bytes")
                and is_ocr_text(dest)):
            print(f"[skip]  {vol} {label}: already complete "
                  f"({entry['bytes']} bytes)")
            continue
        if dry_run:
            print(f"[plan]  {vol} {label}: {row.get('pages')} pages -> {dest}")
            continue
        pages = index.get(vol)
        if not pages:
            print(f"[FAIL]  {vol}: no archived pages in the Wayback index")
            failures += 1
            continue
        print(f"[fetch] {vol} {label}: {len(pages)} pages", flush=True)
        rec = assemble_volume(vol, pages, dest, jobs=jobs)
        if rec["pages_read"] < 0.5 * rec["pages_indexed"]:
            print(f"[FAIL]  {vol}: only {rec['pages_read']} of "
                  f"{rec['pages_indexed']} pages read; leaving it out")
            dest.unlink(missing_ok=True)
            failures += 1
            continue
        manifest = load_manifest(series_dir)
        manifest[dest.name] = {
            "url": row.get("index_url", ""),
            "sha256": rec["sha256"], "bytes": rec["bytes"],
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "series": row["series"], "years_label": label.strip(),
            "source_page": "https://web.archive.org/web/*/"
                           + row.get("index_url", ""),
            "pages_indexed": rec["pages_indexed"],
            "pages_read": rec["pages_read"],
            "pages_missing": rec["pages_missing"],
            "terms": row.get("note", "")}
        save_manifest(series_dir, manifest)
        print(f"[ok]    {vol} {label}: {rec['pages_read']}/"
              f"{rec['pages_indexed']} pages, {rec['bytes']} bytes -> {dest}")
    if failures:
        print(f"{failures} volume(s) failed")
        return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="print plan, download nothing")
    ap.add_argument("--limit", type=int, default=None, help="max volumes this run")
    ap.add_argument("--series", default=None, help="substring filter on series name")
    ap.add_argument("--candidates", action="store_true",
                    help="download what etl.aalt.discover found, rather than"
                         " what the inventory lists")
    ap.add_argument("--wayback", action="store_true",
                    help="assemble the dead U. Iowa volumes out of the"
                         " Wayback Machine (data/aalt/wayback_candidates.csv)")
    ap.add_argument("--volume", action="append", default=None,
                    help="with --wayback: one Iowa volume dir, e.g. e3v10"
                         " (repeatable)")
    ap.add_argument("--jobs", type=int, default=WAYBACK_JOBS,
                    help="with --wayback: concurrent page fetches"
                         f" (default {WAYBACK_JOBS})")
    ap.add_argument("--db", default=None,
                    help="skip identifiers this corpus has already ingested")
    args = ap.parse_args(argv)

    if args.wayback:
        return acquire_wayback(args.volume, args.limit, args.dry_run,
                               args.jobs)

    plan = (load_candidate_plan(args.series, args.limit, args.db)
            if args.candidates else load_plan(args.series, args.limit))
    print(f"{len(plan)} archive.org volume(s) in plan"
          + (f" (series~'{args.series}')" if args.series else ""))

    failures = 0
    first = True
    for row in plan:
        series_dir = TEXTS_DIR / slugify(row["series"], "_")
        dest = series_dir / f"{row['ia_identifier']}.txt"
        url = row["ia_text_url"]
        manifest = load_manifest(series_dir) if series_dir.exists() else {}
        entry = manifest.get(dest.name)
        # A resumed file has to be readable text as well as the right size, so a
        # volume poisoned by an error page re-fetches itself instead of being
        # skipped as complete for ever.
        if (dest.exists() and entry and dest.stat().st_size == entry.get("bytes")
                and is_ocr_text(dest)):
            print(f"[skip]  {row['series']} {row['years_label']}: {dest.name} "
                  f"already complete ({entry['bytes']} bytes)")
            continue
        if args.dry_run:
            print(f"[plan]  {row['series']} {row['years_label']}: {url} -> {dest}")
            continue
        # A series directory this call is the first to create has nothing a
        # manifest could lose, so it is seeded with an empty one immediately:
        # otherwise the download below leaves a .txt sitting beside no
        # manifest.json for the few seconds until save_manifest runs, and
        # load_manifest's own sparse-checkout guard (rightly) refuses to
        # believe an absent manifest is empty and aborts the run. Checked
        # BEFORE mkdir, because exist_ok=True makes mkdir itself silent about
        # which case this is, and seeding a manifest for a directory that
        # already existed without one is exactly the data loss that guard
        # exists to prevent.
        freshly_made = not series_dir.exists()
        series_dir.mkdir(parents=True, exist_ok=True)
        if freshly_made:
            save_manifest(series_dir, {})
        if not first:
            time.sleep(THROTTLE_SECONDS)
        first = False
        try:
            nbytes, digest, url = download_text(row["ia_identifier"], url, dest)
        except (urllib.error.URLError, OSError) as exc:
            print(f"[FAIL]  {row['series']} {row['years_label']}: {url}: {exc}")
            if dest.exists():
                dest.unlink()  # don't leave partial files for the resume check
            # and drop any manifest entry the failure invalidates: the entries
            # written before etl.net rejected error pages record the size and
            # sha256 of an nginx 404, which is a provenance record of nothing.
            manifest = load_manifest(series_dir)
            if manifest.pop(dest.name, None) is not None:
                save_manifest(series_dir, manifest)
            failures += 1
            continue
        manifest = load_manifest(series_dir)
        manifest[dest.name] = {
            "url": url,
            "sha256": digest,
            "bytes": nbytes,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "series": row["series"],
            "years_label": row["years_label"],
            "source_page": row.get("source_page", ""),
        }
        save_manifest(series_dir, manifest)
        print(f"[ok]    {row['series']} {row['years_label']}: {nbytes} bytes -> {dest}")

    if failures:
        print(f"{failures} download(s) failed")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
