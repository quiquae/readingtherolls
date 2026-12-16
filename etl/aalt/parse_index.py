"""Parse cached AALT reign pages into the calendar-volume inventory.

Usage:
    python3 -m etl.aalt.parse_index            # writes CSV/JSON/INVENTORY.md
    python3 -m etl.aalt.parse_index --quiet

Reads  data/aalt/cache/<stem>.html (raw HTML, written by fetch_index) or
       data/aalt/cache/<stem>.md   (markdown extracts from the initial survey),
preferring .html when both exist.

Writes data/aalt/aalt_calendar_inventory.csv
       data/aalt/aalt_calendar_inventory.json
       data/aalt/INVENTORY.md

If data/aalt/validation.json exists ({ia_identifier: {"validated": "yes"|"no",
"detail": ...}}), its statuses are merged into the 'validated' column.

This module is the single source of truth for the inventory: do not edit the
CSV by hand.  Stdlib only.
"""
from __future__ import annotations
from etl.urls import ia_djvu_text

import argparse
import csv
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from .pages import REIGN_PAGES

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "data" / "aalt" / "cache"
OUT_DIR = ROOT / "data" / "aalt"

FIELDS = [
    "series", "reign", "years_label", "year_first", "year_last",
    "link_text", "url", "host", "ocr_class", "ia_identifier", "ia_text_url",
    "validated", "source_page", "notes",
]

MD_LINK = re.compile(r"\[([^\[\]]*)\]\((https?://[^)\s]+)\)")
HTML_LINK = re.compile(
    r"<a[^>]+href=[\"']?(https?://[^\"'>\s]+)[\"']?[^>]*>(.*?)</a>",
    re.IGNORECASE | re.DOTALL,
)
TAG = re.compile(r"<[^>]+>")

# Hosts that are never calendar text editions (navigation, catalogues,
# AALT's own photographic images, wiki finding aids, almanac references).
EXCLUDE_HOSTS = {
    "aalt.law.uh.edu", "law.uh.edu", "uh.edu", "waalt.uh.edu",
    "nationalarchives.gov.uk", "discovery.nationalarchives.gov.uk",
    "dignitymemorial.com", "bsky.app", "law.harvard.edu",
}
# archive.org items that are reference works, not calendar volumes
EXCLUDE_IA_IDS = {"almanacksforstud00fryerich"}

YEAR_RANGE = re.compile(r"(1\d{3})\s*[-–]\s*(\d{2,4})")
YEAR_SINGLE = re.compile(r"\b(1\d{3})\b")


# --------------------------------------------------------------------------
# small helpers (unit-tested)
# --------------------------------------------------------------------------

def host_of(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def canon_url(url: str) -> str:
    """Canonical form for dedupe: scheme/host case + www + #fragment removed."""
    parts = urlsplit(url)
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/")
    q = ("?" + parts.query) if parts.query else ""
    return f"{host}{path}{q}"


def ia_identifier(url: str) -> str:
    """Extract an Internet Archive item identifier from stream/details/download
    URLs, with or without www., https, page fragments or sub-file paths."""
    m = re.search(r"archive\.org/(?:stream|details|download)/([^/?#]+)", url)
    return m.group(1) if m else ""


def parse_years(text: str):
    """Return (label, first, last) from free text.

    Handles '1216-1225', '1231- 1234', '1261 - 1264', '1558-70',
    '1599-1600' and bare single years; returns ('', None, None) if no year."""
    m = YEAR_RANGE.search(text or "")
    if m:
        y1 = int(m.group(1))
        tail = m.group(2)
        if len(tail) == 4:
            y2 = int(tail)
        elif len(tail) == 2:  # '1558-70' -> 1570
            y2 = (y1 // 100) * 100 + int(tail)
            if y2 < y1:
                y2 += 100
        else:  # 3-digit oddity; best effort
            y2 = int(str(y1)[0] + tail)
        return f"{y1}-{y2}", y1, y2
    m = YEAR_SINGLE.search(text or "")
    if m:
        y = int(m.group(1))
        return str(y), y, y
    return "", None, None


def classify_series(link_text: str, context: str) -> str:
    s = (link_text or "").replace("\\_", "_").lower()
    c = (context or "").replace("\\_", "_").lower()
    if "calpatrolls" in s or s.startswith("cpr"):
        return "Calendar of Patent Rolls"
    if "patent roll supplement" in s or "patent roll supplement" in c:
        return "Calendar of Patent Rolls (Supplement)"
    if "calcloserolls" in s:
        return "Calendar of Close Rolls"
    if "close_rolls" in s or s.startswith("close rolls"):
        return "Close Rolls (Latin edition)"
    if "calfinerolls" in s:
        return "Calendar of Fine Rolls"
    if "callibrolls" in s or "liberate" in s:
        return "Calendar of Liberate Rolls"
    if "calchartrolls" in s or "charter" in s:
        return "Calendar of Charter Rolls"
    if "inquisitions post mortem" in s or "cipm" in s:
        return "Calendar of Inquisitions Post Mortem"
    if "acts of the privy council" in s or "acts of the privy council" in c:
        return "Acts of the Privy Council"
    if "curia regis" in s or "curia regis" in c:
        return "Curia Regis Rolls"
    # context fallbacks (numeric-only link texts in the 'Calendars' blocks)
    if "inquisitions post mortem" in c:
        return "Calendar of Inquisitions Post Mortem"
    if "calendar of fine rolls" in c:
        return "Calendar of Fine Rolls"
    if "calendar of patent rolls" in c:
        return "Calendar of Patent Rolls"
    if "calendar of close rolls" in c:
        return "Calendar of Close Rolls"
    if "calendar of charter rolls" in c:
        return "Calendar of Charter Rolls"
    if "calendar of liberate rolls" in c:
        return "Calendar of Liberate Rolls"
    return "Unclassified"


def classify_ocr(host: str, url: str) -> tuple[str, str]:
    """Return (ocr_class, default_note) for a host."""
    if host == "archive.org":
        return "ocr_text", "Internet Archive: full OCR text (_djvu.txt) downloadable"
    if host == "sdrc.lib.uiowa.edu":
        return ("ocr_text",
                "U. Iowa searchable HTML edition of the English Calendar of "
                "Patent Rolls. NOTE: front-end carries a 2016 deprecation "
                "notice ('volumes now on HathiTrust') but still responds "
                "(checked 2026-06-11); verify per-volume HTML before relying "
                "on it, with HathiTrust/IA as fallback")
    if host == "books.google.com":
        return "image_only", "Google Books image viewer (no bulk OCR text)"
    if host == "dcms.lds.org":
        return ("image_only",
                "FamilySearch (dcms.lds.org) image delivery; login required, "
                "images only")
    if host == "babel.hathitrust.org":
        return ("unknown",
                "HathiTrust full view; OCR text only page-by-page -- check "
                "for an Internet Archive duplicate of the same volume")
    if host == "reference.example.org":
        return ("unknown",
                "the reference edition full text (current corpus source; "
                "crown-copyright text behind partial paywall)")
    if host == "search.atomz.com":
        return ("unknown",
                "Atomz search front-end (U. Iowa Richard II supplementary "
                "patent rolls HTML edition)")
    return "unknown", ""


# --------------------------------------------------------------------------
# link extraction
# --------------------------------------------------------------------------

def iter_links(text: str):
    """Yield (link_text, url, context_before, chunk_idx) for every
    markdown/HTML link.

    The document is split into table cells on '|' (newlines are *not* cell
    boundaries, so 'Calendar of Fine Rolls\\n[Edward I](...)' keeps its
    context).  Context is the plain text between the previous link (or cell
    start) and the current link; when that gap is empty (consecutive links
    such as 'Calendar of Inquisitions Post Mortem [a](..) [b](..)') the last
    meaningful context within the same cell is carried forward.
    """
    for chunk_idx, chunk in enumerate(text.split("|")):
        if "http" not in chunk:
            continue
        # normalise HTML anchors to markdown so one pass handles both
        normalised = HTML_LINK.sub(lambda m: "[%s](%s)" % (TAG.sub("", m.group(2)).strip(), m.group(1)), chunk)
        pos = 0
        carried = ""
        for m in MD_LINK.finditer(normalised):
            raw_ctx = normalised[pos:m.start()]
            pos = m.end()
            ctx = TAG.sub(" ", raw_ctx)
            ctx = re.sub(r"[*#\[\]`]+", " ", ctx)
            ctx = re.sub(r"\s+", " ", ctx).strip()[-120:]
            if re.search(r"[A-Za-z]{3,}", ctx):
                carried = ctx
            else:
                ctx = carried
            link_text = re.sub(r"\s+", " ", m.group(1)).strip()
            yield link_text, m.group(2), ctx, chunk_idx


def parse_file(path: Path, stem: str, reign: str, source_page: str):
    """Parse one cached page; return list of inventory row dicts (pre-dedupe)."""
    text = path.read_text(encoding="utf-8", errors="replace")
    rows = []
    # within one table cell, the AALT pages write e.g.
    #   "[CalPatRolls 1216-1225](google) OR [CPR_Iowa](uiowa)"
    # -- the yearless Iowa link refers to the same volume/range as the
    # preceding same-series link, so inherit its years (reset per cell).
    last_years = {}  # (chunk_idx, series) -> (label, y1, y2)
    for link_text, url, ctx, chunk_idx in iter_links(text):
        host = host_of(url)
        if any(host == h or host.endswith("." + h) for h in EXCLUDE_HOSTS):
            continue
        ia_id = ia_identifier(url)
        if ia_id in EXCLUDE_IA_IDS:
            continue
        series = classify_series(link_text, ctx)
        if series == "Unclassified" and host not in (
            "archive.org", "sdrc.lib.uiowa.edu", "books.google.com",
            "dcms.lds.org", "babel.hathitrust.org", "reference.example.org",
        ):
            # unknown host + unclassifiable text: not a calendar edition
            continue
        clean_text = link_text.replace("\\_", "_")
        label, y1, y2 = parse_years(clean_text)
        if not label:
            label, y1, y2 = parse_years(ctx)
        if label:
            last_years[(chunk_idx, series)] = (label, y1, y2)
        elif (chunk_idx, series) in last_years:
            label, y1, y2 = last_years[(chunk_idx, series)]
        ocr_class, note = classify_ocr(host, url)
        rows.append({
            "series": series,
            "reign": reign,
            "years_label": label,
            "year_first": y1 if y1 is not None else "",
            "year_last": y2 if y2 is not None else "",
            "link_text": clean_text,
            "url": url.split("#", 1)[0],
            "host": host,
            "ocr_class": ocr_class,
            "ia_identifier": ia_id,
            "ia_text_url": (
                ia_djvu_text(ia_id)
                if ia_id else ""
            ),
            "validated": "not_checked",
            "source_page": source_page,
            "notes": note,
        })
    return rows


def build_inventory():
    """Parse every cached reign page; dedupe; return (rows, pages_parsed, missing)."""
    all_rows: dict[tuple, dict] = {}
    parsed, missing = [], []
    for stem, reign, url in REIGN_PAGES:
        path = CACHE_DIR / f"{stem}.html"
        if not path.exists():
            path = CACHE_DIR / f"{stem}.md"
        if not path.exists():
            missing.append(stem)
            continue
        parsed.append(stem)
        for row in parse_file(path, stem, reign, stem):
            key = (canon_url(row["url"]), row["years_label"] or row["link_text"].lower())
            if key in all_rows:
                prev = all_rows[key]
                if stem not in prev["source_page"].split(";"):
                    prev["source_page"] += ";" + stem
            else:
                all_rows[key] = row
    rows = sorted(
        all_rows.values(),
        key=lambda r: (r["series"], r["year_first"] or 9999, r["years_label"], r["host"]),
    )
    return rows, parsed, missing


def merge_validation(rows):
    vpath = OUT_DIR / "validation.json"
    if not vpath.exists():
        return
    data = json.loads(vpath.read_text(encoding="utf-8"))
    for row in rows:
        info = data.get(row["ia_identifier"]) if row["ia_identifier"] else None
        if info:
            row["validated"] = info.get("validated", "not_checked")
            detail = info.get("detail", "")
            if detail:
                row["notes"] = (row["notes"] + "; " if row["notes"] else "") + detail


# --------------------------------------------------------------------------
# coverage / report
# --------------------------------------------------------------------------

def _merge_spans(spans):
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def coverage_gaps(rows, series_names):
    """For the given series, return (covered_spans, gap_spans) where coverage
    counts only ocr_class == 'ocr_text' rows; the universe is the union of all
    linked spans for those series (any class)."""
    universe, covered = [], []
    for r in rows:
        if r["series"] not in series_names:
            continue
        if r["year_first"] == "" or r["year_last"] == "":
            continue
        span = (int(r["year_first"]), int(r["year_last"]))
        universe.append(span)
        if r["ocr_class"] == "ocr_text":
            covered.append(span)
    universe = _merge_spans(universe)
    covered = _merge_spans(covered)
    gaps = []
    for ua, ub in universe:
        cursor = ua
        for ca, cb in covered:
            if cb < cursor or ca > ub:
                continue
            if ca > cursor:
                gaps.append((cursor, ca - 1))
            cursor = max(cursor, cb + 1)
        if cursor <= ub:
            gaps.append((cursor, ub))
    return covered, gaps


def write_report(rows, parsed, missing):
    def table(rs):
        lines = ["| Series | Reign | Years | Host | IA identifier | Validated |",
                 "|---|---|---|---|---|---|"]
        for r in rs:
            lines.append("| {series} | {reign} | {years_label} | {host} | {ia_identifier} | {validated} |".format(**r))
        return "\n".join(lines)

    by_class, by_series = {}, {}
    for r in rows:
        by_class[r["ocr_class"]] = by_class.get(r["ocr_class"], 0) + 1
        by_series[r["series"]] = by_series.get(r["series"], 0) + 1

    ocr = [r for r in rows if r["ocr_class"] == "ocr_text"]
    img = [r for r in rows if r["ocr_class"] == "image_only"]
    unk = [r for r in rows if r["ocr_class"] == "unknown"]

    pat_cov, pat_gaps = coverage_gaps(rows, {"Calendar of Patent Rolls"})
    close_cov, close_gaps = coverage_gaps(
        rows, {"Calendar of Close Rolls", "Close Rolls (Latin edition)"})

    fmt_spans = lambda spans: ", ".join(f"{a}–{b}" for a, b in spans) or "(none)"

    md = []
    md.append("# AALT calendar-volume inventory\n")
    md.append("Generated by `python3 -m etl.aalt.parse_index` from the cached "
              "reign pages in `data/aalt/cache/`. Do not edit by hand.\n")
    md.append(f"- Reign pages parsed: {len(parsed)} ({', '.join(parsed)})")
    md.append(f"- Reign pages missing from cache: {', '.join(missing) if missing else 'none'}")
    md.append(f"- Distinct volume links: **{len(rows)}**\n")

    md.append("## Counts by OCR class\n")
    md.append("| ocr_class | volumes |\n|---|---|")
    for k in sorted(by_class):
        md.append(f"| {k} | {by_class[k]} |")
    md.append("\n## Counts by series\n")
    md.append("| series | volumes |\n|---|---|")
    for k in sorted(by_series):
        md.append(f"| {k} | {by_series[k]} |")

    md.append("\n## OCR-friendly volumes (part 1: archive.org + U. Iowa)\n")
    md.append(table(ocr))

    md.append("\n## Part 2 candidates (image-only: Google Books, FamilySearch)\n")
    md.append(table(img))

    md.append("\n## Other / to-evaluate (HathiTrust, REF, search front-ends)\n")
    md.append(table(unk))

    md.append("\n## Flagship-series OCR coverage (ocr_text only)\n")
    md.append(f"- **Calendar of Patent Rolls** covered: {fmt_spans(pat_cov)}")
    md.append(f"- **Calendar of Patent Rolls** gaps (no archive.org/Iowa text "
              f"within linked range): {fmt_spans(pat_gaps)}")
    md.append(f"- **Close Rolls (calendar + Latin edition)** covered: {fmt_spans(close_cov)}")
    md.append(f"- **Close Rolls** gaps: {fmt_spans(close_gaps)}")

    md.append("\n## Caveats\n")
    md.append("- The AALT tables link each multi-year volume from every year row "
              "it covers; rows here are deduplicated by (URL, year-range).")
    md.append("- The U. Iowa CPR rows share one search URL; each row is a "
              "distinct volume year-range labelled on the AALT pages.")
    md.append("- John (and Richard I) page has **no** calendar text links at all "
              "(the Latin Rotuli Litterarum Patentium/Clausarum, Hardy 1835-44, "
              "exist in print but are not linked from AALT).")
    md.append("- Post-1509 pages link almost no text editions: only Acts of the "
              "Privy Council (REF) and WAALT wiki C78/E126 calendars; everything "
              "else is AALT photographic images (out of scope here; see "
              "docs/AALT_MIGRATION.md part 2).")
    md.append("- 'unknown' REF close-roll rows (Edward I, Henry IV-Henry VII) are "
              "full text but crown-copyright/login-walled -- the very source this "
              "migration moves away from; prefer IA/HathiTrust copies of the same "
              "printed volumes.")

    (OUT_DIR / "INVENTORY.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    rows, parsed, missing = build_inventory()
    merge_validation(rows)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "aalt_calendar_inventory.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    (OUT_DIR / "aalt_calendar_inventory.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_report(rows, parsed, missing)

    if not args.quiet:
        by_class = {}
        for r in rows:
            by_class[r["ocr_class"]] = by_class.get(r["ocr_class"], 0) + 1
        print(f"parsed {len(parsed)} pages ({len(missing)} missing: {missing})")
        print(f"{len(rows)} distinct volume links; by class: {by_class}")
        print(f"wrote {OUT_DIR / 'aalt_calendar_inventory.csv'}")
        print(f"wrote {OUT_DIR / 'aalt_calendar_inventory.json'}")
        print(f"wrote {OUT_DIR / 'INVENTORY.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
