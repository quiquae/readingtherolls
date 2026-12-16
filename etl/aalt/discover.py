"""Ask the Internet Archive directly what it holds, instead of one link list.

The volume inventory is built by parsing AALT's reign pages, so "no public
scan" has only ever meant "AALT did not link one". Asked directly, the Archive
returns 219 items in these same series that the inventory has never seen, and
every single one carries a machine-readable text layer.

That matters twice over. The site's coverage tables were telling readers a
volume had no public scan when a public-domain scan with text was a search
away. And the volumes marked "transcription only" are Victorian and Edwardian
government publications: what a licence covers there is somebody's
transcription, not the printed volume, which is long out of Crown copyright.

Nothing is downloaded here and the inventory is not rewritten. This writes a
list of candidates for a human to look at, because a title match is a lead:
the Archive holds several scans of some volumes, none of others, and a few
things that merely share a name.

    python3 -m etl.aalt.discover                 # report
    python3 -m etl.aalt.discover --out data/aalt/ia_candidates.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import urllib.parse

from etl.io import upsert_decision_csv
from etl.net import curl_json, curl_text, user_agent
from etl.urls import ia_details, ia_metadata

SEARCH = "https://archive.org/advancedsearch.php"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
INVENTORY = os.path.join(ROOT, "data", "aalt", "aalt_calendar_inventory.json")
DEFAULT_OUT = os.path.join(ROOT, "data", "aalt", "ia_candidates.csv")
CACHE = os.path.join(ROOT, "data", "aalt", "ia_search_cache")

# The printed series this project reads. Titles as the Archive catalogues
# them, which is the Record Office's own wording.
SERIES_QUERIES = {
    "Calendar of Patent Rolls": '"calendar of the patent rolls"',
    "Calendar of Close Rolls": '"calendar of the close rolls"',
    # The earliest volumes were published under different titles, and asking
    # only for "Calendar of the …" misses them entirely — which is why the
    # Patent Rolls looked unfillable for 1217-1231 when seven volumes of
    # "Patent rolls of the reign of Henry III" were sitting there.
    "Patent Rolls (Henry III)": '"patent rolls of the reign of henry"',
    "Close Rolls (Henry III)": '"close rolls of the reign of henry"',
    "Rotuli (Record Commission)": '"rotuli litterarum"',
    # The Charter Rolls before 1226 were never calendared in English: the
    # Record Commission printed them in full Latin as Rotuli Chartarum (1837),
    # and asking only for "calendar of the charter rolls" is why 1199-1216 read
    # as unfillable when a Boston Public Library scan with a text layer was
    # sitting on the Archive under a title that shares not one word with ours.
    "Rotuli Chartarum (Record Commission)": '"rotuli chartarum"',
    "Calendar of Fine Rolls": '"calendar of the fine rolls"',
    # The Calendar of Fine Rolls begins in 1272, so asking only for it leaves
    # the first seventy-three years of the series looking as though no edition
    # exists. Two do, and neither shares a word with our title: the Record
    # Commission printed the fines of John as Rotuli de Oblatis et Finibus
    # (Hardy, 1835) and those of Henry III as Excerpta e Rotulis Finium
    # (Roberts, 1835-36). Both are on the Archive, open, with a text layer.
    "Excerpta e Rotulis Finium (Record Commission)": '"excerpta e rotulis finium"',
    "Rotuli de Oblatis et Finibus (Record Commission)": '"rotuli de oblatis"',
    "Calendar of Charter Rolls": '"calendar of the charter rolls"',
    "Calendar of Liberate Rolls": '"calendar of the liberate rolls"',
    "Inquisitions Post Mortem": '"inquisitions post mortem"',
    # The English Calendar of Inquisitions Post Mortem stops, in the open, at
    # Richard II; everything after it was published from 1988 onwards. For 1370
    # to 1484 the only printed calendar anyone can take is the Record
    # Commission's Latin one, Calendarium Inquisitionum Post Mortem sive
    # Escaetarum (1806-1828), which covers Henry III to Richard III in four
    # volumes and is catalogued under a title our query could never match.
    "Calendarium Inquisitionum (Record Commission)": '"calendarium inquisitionum"',
    "Inquisitions Miscellaneous": '"inquisitions miscellaneous"',
    "Papal Registers": '"papal registers"',
    "Papal Registers (entries)": '"calendar of entries in the papal registers"',
    # An uploader typed the title twice ("...Papal Register Register...") for
    # volume 7 (1417-1421), so the plural phrase this project already searches
    # for does not match it as a substring and the singular does. Found by
    # hand on 9 August 2026 only because the plural query came back empty for
    # 1417 onward; the singular phrase also catches nothing the plural already
    # does, so it costs nothing to keep asking both.
    "Papal Registers (singular)": '"papal register"',
    "Acts of the Privy Council": '"acts of the privy council"',
}
FIELDS = ["identifier", "title", "year", "publicdate", "language"]
CANDIDATE_COLS = ["series", "reign", "year_first", "year_last", "identifier",
                  "title", "has_text", "url", "status", "decided_by", "note"]


def known_identifiers(path: str = INVENTORY) -> set:
    """Every archive.org id the inventory already accounts for."""
    try:
        rows = json.loads(open(path, encoding="utf-8").read())
    except (OSError, ValueError):
        return set()
    return {(r.get("ia_identifier") or "").strip() for r in rows
            if (r.get("ia_identifier") or "").strip()}


def search_series(query: str, rows: int = 400, cache_dir: str | None = CACHE) -> list:
    """One series' worth of Archive hits. Cached: the catalogue is not a
    moving target within a session, and a re-run should cost nothing."""
    params = [("q", f"title:({query}) AND mediatype:texts"), ("rows", str(rows)),
              ("output", "json"), ("page", "1")]
    params += [("fl[]", f) for f in FIELDS]
    url = SEARCH + "?" + urllib.parse.urlencode(params)
    cache_path = None
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        safe = "".join(c if c.isalnum() else "_" for c in query)[:60]
        cache_path = os.path.join(cache_dir, safe + ".json")
    doc = curl_json(url, cache_path=cache_path, timeout=90, retries=2,
                    ua=user_agent("discover"))
    return (doc.get("response") or {}).get("docs") or []


def djvu_text_name(identifier: str, cache_dir: str | None = CACHE) -> str | None:
    """The name of this item's OCR text file, or None if it carries no text.

    The name matters, not just its existence. The Archive names a derivative
    after the stem the UPLOADER gave the scan, which is frequently not the
    identifier: item `calendar-liberate-rolls-henry-iiivol-2` serves its text as
    `CalendarLiberateRollsHenryIIIvol2_djvu.txt`. Asking for the conventional
    <id>/<id>_djvu.txt then 404s on a book that really does carry text, which is
    how three volumes of Liberate Rolls, two of Close, one of Fine and three
    Record Commission Rotuli went missing from the corpus."""
    cache_path = None
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        cache_path = os.path.join(cache_dir, f"files_{identifier}.json")
    doc = curl_json(ia_metadata(identifier) + "/files", cache_path=cache_path,
                    timeout=60, ua=user_agent("discover"))
    for f in (doc.get("result") or []):
        name = f.get("name") or ""
        if name.endswith("_djvu.txt"):
            return name
    return None


def item_metadata(identifier: str, cache_dir: str | None = CACHE) -> dict:
    """The item's own metadata record, cached. One fetch serves every question
    asked of it below."""
    cache_path = None
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        cache_path = os.path.join(cache_dir, f"meta_{identifier}.json")
    return curl_json(ia_metadata(identifier), cache_path=cache_path, timeout=60,
                     ua=user_agent("discover"))


def is_restricted(identifier: str, cache_dir: str | None = CACHE) -> bool:
    """Is this item lending-only, so its text cannot be downloaded?

    The Archive lists a `_djvu.txt` for these exactly as it does for a free
    item, and only answers 401 or 403 when you ask for it. Six candidates were
    carried as readable for that reason, and each one landed an HTML error page
    on disk in place of a book."""
    return str((item_metadata(identifier, cache_dir).get("metadata") or {})
               .get("access-restricted-item", "")).lower() == "true"


def has_text_layer(identifier: str, cache_dir: str | None = CACHE) -> bool:
    """Does this item carry OCR text we could actually read?

    Both halves matter: a text file must exist, AND the item must not be
    lending-restricted. Answering on existence alone is what put unfetchable
    volumes in the download plan."""
    return (djvu_text_name(identifier, cache_dir) is not None
            and not is_restricted(identifier, cache_dir))


# "Edward III, A.D. 1327-1330" — the Record Office's own way of saying which
# volume this is. The search API returns a short title; the item's own
# metadata carries the whole one.
REIGN_RE = re.compile(
    r"\b(Henry|Edward|Richard|John|Stephen|Elizabeth|James|Mary|Philip)"
    r"\s+([IVX]+)", re.I)
YEARS_RE = re.compile(r"\b(?:A\.?\s?D\.?\s*)?(1[0-9]{3})\s*[-\u2013]\s*(1[0-9]{3})")


def identify(identifier: str, cache_dir: str | None = CACHE) -> dict:
    """Which printed volume this scan is: full title, reign, years.

    A title alone rarely says; the Archive's own metadata usually does. Empty
    fields where it does not, because guessing which volume a scan is would
    put the wrong years on a coverage table."""
    meta = item_metadata(identifier, cache_dir).get("metadata") or {}
    title = str(meta.get("title") or "")
    reign = REIGN_RE.search(title)
    years = YEARS_RE.search(title)
    return {
        "title": title,
        "reign": f"{reign.group(1).title()} {reign.group(2).upper()}" if reign else "",
        "year_first": years.group(1) if years else "",
        "year_last": years.group(2) if years else "",
        "published": str(meta.get("date") or ""),
    }


def discover(check_text: bool = True, limit_per_series: int = 400,
             quiet: bool = False) -> list:
    """Archive items in our series that the inventory has never seen."""
    have = known_identifiers()
    seen, out = set(have), []
    for series, query in SERIES_QUERIES.items():
        docs = search_series(query, rows=limit_per_series)
        fresh = [d for d in docs if (d.get("identifier") or "") not in seen]
        for d in fresh:
            ident = d["identifier"]
            seen.add(ident)
            who = identify(ident) if check_text else {}
            out.append({
                "series": series,
                "reign": who.get("reign", ""),
                "year_first": who.get("year_first", ""),
                "year_last": who.get("year_last", ""),
                "identifier": ident,
                "title": who.get("title") or str(d.get("title") or ""),
                "has_text": "yes" if (check_text and has_text_layer(ident))
                            else ("" if check_text else "unchecked"),
                "url": ia_details(ident),
                "status": "proposed", "decided_by": "etl.aalt.discover",
                "note": ""})
        if not quiet:
            print(f"  {series:30} archive has {len(docs):4}, new to us"
                  f" {len(fresh):4}", file=sys.stderr)
    return out


# --------------------------------------------------------------------------
# A dead library site, preserved
#
# The University of Iowa's Patent Rolls project (G. R. Boynton, 2003) put the
# Calendar of Patent Rolls online a printed page at a time, as PDFs carrying
# the publisher's own OCR. The site died: sdrc.lib.uiowa.edu answers 403, and
# every earlier hunt recorded those volumes as lost with it. They are not lost.
# The Internet Archive crawled the whole tree in 2016 and the page PDFs are
# still served, which makes the Wayback Machine a source here rather than a
# citation. Nothing else found in this project holds Edward III vols X-XV,
# Richard II vols II and VI, Henry IV vol IV, Henry V vols I-II or Henry VI
# vols I and V in the open at all.
#
# This asks the Wayback index what survives, per volume. It downloads one page
# out of each volume, because the PDFs state their own volume and year span in
# their metadata ("Edward III, vol. 10, p. 6" / "1354-1358") and a range read
# off the file beats a range read off a catalogue.
CDX = "https://web.archive.org/cdx/search/cdx"
IOWA_PREFIX = "sdrc.lib.uiowa.edu/patentrolls"
IOWA_SERIES = "Calendar of Patent Rolls"
IOWA_TERMS = ("(c) 2003, G. R. Boynton. 'These files are available for teaching"
              " and research. There should be no charge for using them. All we"
              " ask is that you acknowledge our project as you use them.'")
WAYBACK_CACHE = os.path.join(ROOT, "data", "aalt", "wayback_cache")
WAYBACK_OUT = os.path.join(ROOT, "data", "aalt", "wayback_candidates.csv")
WAYBACK_COLS = ["site", "volume", "series", "reign", "year_first", "year_last",
                "pages", "page_first", "page_last", "index_url", "status",
                "decided_by", "note"]
# h3v1 -> "Henry III", e3v10 -> "Edward III". The reign is in the directory
# name and nowhere else machine-readable on that site.
IOWA_REIGNS = {"h3": "Henry III", "e1": "Edward I", "e2": "Edward II",
               "e3": "Edward III", "r2": "Richard II", "h4": "Henry IV",
               "h5": "Henry V", "h6": "Henry VI", "h7": "Henry VII"}
# .../h4v4/body/Henry4vol4page0231.pdf, but Henry III vol VI was rescanned
# into .../h3v6/body/new/, and a pattern that did not allow for that dropped a
# whole volume without saying so.
_IOWA_PAGE_RE = re.compile(r"/patentrolls/([a-z]\d+v\d+[a-z]*)/body/"
                           r"(?:[a-z]+/)?\w+?page(\d+)\.pdf$", re.I)


def index_cache_path(prefix: str, cache_dir: str = WAYBACK_CACHE) -> str:
    """Where `wayback_index` keeps the capture index of `prefix`.

    Its own function because a reader that only wants to READ the record
    (`scripts/source_urls_resolve.py --fetched`) must ask whether it exists
    before calling `wayback_index`, which fetches it live when it does not."""
    safe = "".join(c if c.isalnum() else "_" for c in prefix)[:80]
    return os.path.join(cache_dir, f"cdx_{safe}.txt")


def wayback_index(prefix: str, cache_dir: str | None = WAYBACK_CACHE,
                  limit: int = 100000) -> list:
    """[(timestamp, url)] for every 200-status PDF the Wayback Machine holds
    under `prefix`, one capture per URL.

    Cached, because the CDX endpoint answers 503 and 504 often enough that an
    uncached re-run is a coin toss, and the index of a dead site is not a
    moving target."""
    params = urllib.parse.urlencode([
        ("url", prefix), ("matchType", "prefix"), ("output", "text"),
        ("fl", "timestamp,original"), ("collapse", "urlkey"),
        ("filter", "statuscode:200"), ("filter", "mimetype:application/pdf"),
        ("limit", str(limit))])
    cache_path = None
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        cache_path = index_cache_path(prefix, cache_dir)
    if cache_path and os.path.exists(cache_path):
        body = open(cache_path, encoding="utf-8").read()
    else:
        body = curl_text(CDX + "?" + params, timeout=180, retries=4,
                         ua=user_agent("discover")) or ""
        # A gateway error is HTML and is emphatically not an empty index;
        # caching one would make the site look permanently gone.
        if body.lstrip().startswith("<"):
            raise OSError(f"wayback CDX returned an error page for {prefix}")
        if cache_path and body.strip():
            with open(cache_path, "w", encoding="utf-8") as fh:
                fh.write(body)
    out = []
    for line in body.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit():
            out.append((parts[0], parts[1]))
    return out


def iowa_volumes(cache_dir: str | None = WAYBACK_CACHE) -> dict:
    """{volume dir: {page number: (timestamp, url)}} for the whole Iowa site.

    Keyed on the PRINTED page number in the filename, not on crawl order, so a
    volume assembles in the book's order and a missing page is visible as a
    hole rather than as a silently shorter book."""
    vols: dict = {}
    for ts, url in wayback_index(IOWA_PREFIX, cache_dir=cache_dir):
        m = _IOWA_PAGE_RE.search(url)
        if not m:
            continue                       # front matter, index, catalogue
        vols.setdefault(m.group(1).lower(), {}).setdefault(int(m.group(2)),
                                                           (ts, url))
    return vols


def wayback_discover(cache_dir: str | None = WAYBACK_CACHE,
                     quiet: bool = False) -> list:
    """One proposal per Iowa volume the Wayback Machine still serves."""
    from .acquire import pdf_span            # local: acquire imports discover
    rows = []
    for vol, pages in sorted(iowa_volumes(cache_dir).items()):
        nums = sorted(pages)
        reign = IOWA_REIGNS.get(vol[:2], "")
        # A volume's first archived page can be a plate or a blank whose Info
        # dictionary is empty, so ask a few before calling the range unknown.
        lo = hi = None
        for probe in nums[:3] + nums[len(nums) // 2:len(nums) // 2 + 1]:
            lo, hi = pdf_span(*pages[probe], cache_dir=cache_dir)
            if lo:
                break
        rows.append({
            "site": "sdrc.lib.uiowa.edu (dead; via web.archive.org)",
            "volume": vol, "series": IOWA_SERIES, "reign": reign,
            "year_first": lo or "", "year_last": hi or "",
            "pages": len(nums), "page_first": nums[0], "page_last": nums[-1],
            "index_url": f"http://{IOWA_PREFIX}/{vol}/body/",
            "status": "proposed", "decided_by": "etl.aalt.discover",
            "note": IOWA_TERMS})
        if not quiet:
            print(f"  {vol:8} {reign:12} {lo or '?'}-{hi or '?'}"
                  f" {len(nums):4} pages", file=sys.stderr)
    return rows


def write_candidates(rows: list, path: str = DEFAULT_OUT) -> int:
    """Candidates for a human, never an inventory edit. Rows a curator has
    already decided on keep their decision."""
    decided = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if (r.get("status") or "") != "proposed":
                    decided[r.get("identifier")] = r
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CANDIDATE_COLS)
        w.writeheader()
        for r in rows:
            w.writerow(decided.get(r["identifier"], r))
    return len(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.discover", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--no-text-check", action="store_true",
                    help="skip the per-item check for a readable text layer")
    ap.add_argument("--wayback", action="store_true",
                    help="index the dead University of Iowa Patent Rolls site"
                         " as the Wayback Machine preserved it")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if args.wayback:
        rows = wayback_discover(quiet=args.quiet)
        out = args.out if args.out != DEFAULT_OUT else WAYBACK_OUT
        added = upsert_decision_csv(out, WAYBACK_COLS, rows, ("site", "volume"))
        pages = sum(r["pages"] for r in rows)
        print(f"{len(rows)} preserved volume(s), {pages} printed pages"
              f" ({added} new) -> {out}", file=sys.stderr)
        return 0
    rows = discover(check_text=not args.no_text_check, quiet=args.quiet)
    n = write_candidates(rows, args.out)
    with_text = sum(1 for r in rows if r["has_text"] == "yes")
    print(f"{n} archive items the inventory has never seen"
          + (f", {with_text} with a readable text layer" if not args.no_text_check
             else "")
          + f" -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
