"""The Victoria County History, read from the printed page.

WHY THIS IS ALLOWED, AND WHAT IS BEING REFUSED
----------------------------------------------
``data/aalt/external_sources.csv`` records that the Victoria County History
is not taken from reference.example.org, and nothing here touches that site.
What is avoided is a third-party TRANSCRIPTION of the VCH, which the public
build strips (``slim_db --strip-source ref``).

The VCH itself is a printed book. Its early county volumes are out of
copyright, the Internet Archive holds public-domain scans of them, and reading
a printed page from a public-domain scan is the method this whole corpus is
built on. So this module goes to the scan, not to the transcription.

WHICH VOLUMES, AND ON WHAT EVIDENCE
-----------------------------------
Publication year decides it. A work published in 1930 or earlier is in the
public domain in the United States, where the Archive serves from: the term is
95 years from publication, so on 1 January 2026 the 1930 imprints fell in. The
series is still being written, so most of what a title search returns is in
copyright and must not be read at all.

Two dates are gathered for every volume and BOTH are written down:

  * ``catalogue_year`` -- what the Archive's metadata says. This is often the
    year the SERIES began rather than the year this volume appeared, because a
    cataloguer copied the series statement: every one of the eight Lancashire
    volumes is catalogued 1906, and volume 8 is 1914.
  * ``imprint_year`` -- what is printed on the volume's own title page, read
    out of the scan. Lancashire volume 2 is catalogued 1906 and prints 1908.

Where they disagree the printed page wins, which is the rule this project
applies to every other source. Where the title page prints no year at all (and
many VCH title pages do not) the catalogue year stands and the row says so.

A volume is fetched only after its catalogue year has cleared 1930, so nothing
in copyright is downloaded on the way to finding out. If the scan then prints a
later year than the catalogue promised, the text is DELETED from disk and the
row is marked in-copyright.

    python3 -m etl.aalt.vch --dry-run     # search + decide, download nothing
    python3 -m etl.aalt.vch               # and fetch the ones that qualify
    python3 -m etl.aalt.vch --county Kent # one county

Writes data/aalt/vch_volumes.csv (proposals; a curator's row is never
rewritten) and, per volume, two small derivatives under
data/aalt/texts/victoria_county_history/ which git ignores:

  <id>.searchtext.txt.gz   the volume's OCR text
  <id>.pageindex.json      character offset -> leaf, so a house can cite the
                           scanned page it was read from

The searchtext is preferred over the usual ``_djvu.txt`` for one reason: it is
the only derivative whose character offsets the page index can resolve to a
leaf, and a citation without a page is not a citation.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import time
from pathlib import Path

from etl import counties
from etl.io import log, upsert_decision_csv
from etl.net import curl_json, user_agent
from etl.urls import ia_details, ia_download, ia_metadata

from . import acquire
from .discover import item_metadata, search_series

ROOT = Path(__file__).resolve().parents[2]
VOLUMES_CSV = str(ROOT / "data" / "aalt" / "vch_volumes.csv")
TEXTS_DIR = ROOT / "data" / "aalt" / "texts" / "victoria_county_history"
DECIDED_BY = "claude-opus-5"

# 95 years from publication is the United States term for a published work, so
# the 1930 imprints entered the public domain on 1 January 2026. Deliberately a
# constant with the arithmetic beside it, not a magic number.
PD_THROUGH_YEAR = 1930

# The Archive catalogues the series under three wordings and no single one
# returns it all. Asked as a phrase, "victoria history of the county" misses
# the volumes catalogued under the series title; asked unquoted it also drags
# in a Canadian atlas and two Ontario townships, which the county test below
# throws out.
TITLE_QUERIES = (
    "victoria history of the county",
    '"victoria county history"',
    '"victoria history of the counties of england"',
)

FIELDS = ["identifier", "county", "volume", "title", "catalogue_year",
          "imprint_year", "year_basis", "ia_restricted", "has_text",
          "has_page_index", "rights", "url", "status", "decided_by", "note"]

# The county volumes are what carry the religious houses. An index, a
# prospectus, a general introduction and a guide to the series are all real
# VCH publications and none of them is a county history.
NOT_A_COUNTY_VOLUME = re.compile(
    r"(?i)\b(index to|some press opinions|general introduction|a guide to)\b")
# Two Ontario townships and an atlas of the Dominion of Canada answer to
# "county of victoria".
NOT_ENGLISH = re.compile(r"(?i)\b(ontario|canada|dominion|mariposa|township)\b")
COUNTY_IN_TITLE = re.compile(
    r"(?i)(?:county of|counties of england[:,]?|county history\)?[:,]?)\s+"
    r"([A-Za-z][A-Za-z .'-]{2,30})")

# The title page names its publisher and then, usually, the year. Anchoring on
# the publisher is what keeps a bibliography's 1877 out of the imprint.
PUBLISHER = re.compile(
    r"(?i)(?:archibald\s+)?constable\s*(?:and|&)\s*company"
    r"|(?:the\s+)?st\.?\s+catherine\s+press"
    r"|(?:published\s+for\s+)?the\s+institute\s+of\s+historical\s+research"
    r"|oxford\s+university\s+press")
YEAR = re.compile(r"\b(1[89]\d{2})\b")
FRONT_MATTER_CHARS = 60000
# How far past the publisher's name the imprint year may stand. Wide enough
# for the address lines the imprint runs to, narrow enough to miss the
# advertisement pages that follow: at 400 characters Lincolnshire volume 2
# took 1900 out of a table of other counties' volumes.
IMPRINT_WINDOW = 200
# "A HISTORY OF LINCOLNSHIRE" is the running head on every verso of the body,
# which is a far better witness to which county a scan is than a catalogue
# record. One item catalogued as Lincoln carries a Staffordshire advertisement
# in its front matter; the running heads say Lincolnshire 230 times.
RUNNING_HEAD = re.compile(r"(?i)\bA\s+HISTORY\s+OF\s+([A-Z][A-Za-z]{3,20})\b")
RUNNING_HEAD_MIN = 20

# WHO PUBLISHED IT DATES IT. The VCH was published by Archibald Constable to
# 1911 and by the St Catherine Press to 1933; from 1933 it has been published
# for the University of London's Institute of Historical Research, latterly
# through Oxford University Press and Boydell. So an IHR imprint on the title
# page means the VOLUME is 1933 or later, whatever a cataloguer copied from
# the series statement. This is the guard that catches Somerset volume 8
# (2004) and Staffordshire volume 14, both catalogued 1906 and both new books.
MODERN_PUBLISHER = re.compile(
    r"(?i)institute\s+of\s+historical\s+research"
    r"|boydell|oxford\s+university\s+press|all\s+rights\s+reserved")
# Except that the same imprint appears on the facsimile reprints Dawsons of
# Pall Mall made in the 1970s, which reproduce a public-domain volume page for
# page and say so. A faithful photographic facsimile adds no new authorship,
# so what is being read there is still the original edition's text, and the
# original edition's own title page is reproduced inside it: that is the year
# imprint_year finds. A facsimile whose original year cannot be read is
# excluded, because Sussex volume 4 is a 1970s reprint of a 1953 book.
FACSIMILE = re.compile(
    r"(?i)reprinted\s+from\s+the\s+original\s+edition"
    r"|originally\s+printed\s+in\s+great\s+britain"
    r"|by\s+photolithograph"
    r"|reprinted\s+by\s+dawsons"
    r"|dawsons?\s+for\s+the\s+university\s+of\s+london")
# The front matter ends where the table of contents begins, and past that
# point a "publisher, then a year" is a bibliography entry: Staffordshire
# volume 14 cites "Calendar of Chancery Warrants (H.M.S.O. 1927)" and read
# 1927 as its imprint, which would have made a 1990 book public domain.
CONTENTS_LINE = re.compile(
    r"(?im)^[ \t]*(?:contents(?:\s+of\s+volume)?|list\s+of\s+illustrations)\b")
CONTENTS_MIN = 500

ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7,
         "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12}
WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
                "twelve": 12}
VOLUME_RE = re.compile(r"(?i)\bvol(?:ume)?\.?\s+([ivx]{1,5}|\d{1,3}|"
                       + "|".join(WORD_NUMBERS) + r")\b")


# ---------------------------------------------------------------------------
# What the Archive holds
# ---------------------------------------------------------------------------
def search(rows: int = 800) -> dict:
    """Every Archive item whose title answers to the series -> {id: doc}."""
    found: dict[str, dict] = {}
    for query in TITLE_QUERIES:
        for doc in search_series(query, rows=rows):
            found.setdefault(doc["identifier"], doc)
    return found


def county_of(title: str) -> str:
    """The English county a VCH title names, or "" when it names none.

    Resolution is etl.counties' job, not a second table here: "Nottingham",
    "Notts" and "Lancashire" are all its problem already."""
    if NOT_ENGLISH.search(title or ""):
        return ""
    for m in COUNTY_IN_TITLE.finditer(title or ""):
        for token in re.split(r"[ .,;]+", m.group(1).strip()):
            if len(token) < 3:
                continue
            name, basis = counties.resolve(token)
            if name and basis in ("exact", "prefix") and \
                    counties.is_english_county(name):
                return name
    return ""


def front_matter(text: str) -> str:
    """The prelims: everything before the table of contents."""
    front = (text or "")[:FRONT_MATTER_CHARS]
    m = CONTENTS_LINE.search(front, CONTENTS_MIN)
    return front[:m.start()] if m else front


def county_in_scan(text: str) -> str:
    """Which county the volume's own running heads say it is, or "".

    Checked against the title for the same reason the imprint year is checked
    against the catalogue date: the cataloguer is not the printer."""
    counted: dict[str, int] = {}
    for m in RUNNING_HEAD.finditer(text or ""):
        token = m.group(1)
        if not token.isupper():          # "a history of the manor" is prose
            continue
        name, basis = counties.resolve(token)
        if name and basis in ("exact", "prefix") and counties.is_english_county(name):
            counted[name] = counted.get(name, 0) + 1
    if not counted:
        return ""
    best = max(counted, key=counted.get)
    return best if counted[best] >= RUNNING_HEAD_MIN else ""


def volume_of(text: str) -> str:
    """"VOLUME TWO" / "Vol. II" -> "2". The scan's own statement of which
    volume it is; the title rarely says and the identifier only hints.

    "VOLUME 11" is the scanner reading II, not the eleventh volume: these
    title pages set the number in roman, so a token made only of ones is
    roman."""
    m = VOLUME_RE.search(text or "")
    if not m:
        return ""
    tok = m.group(1).lower()
    if set(tok) <= {"1"} and len(tok) > 1:
        tok = "i" * len(tok)
    if tok.isdigit():
        return tok
    n = WORD_NUMBERS.get(tok) or ROMAN.get(tok)
    return str(n) if n else ""


def imprint_year(text: str) -> tuple[str, str]:
    """The year printed on the title page -> (year, how it was read).

    Anchored on the publisher's imprint and taken from the LAST such block in
    the front matter, because a VCH opens with a half-title, then the series
    title page, then the volume's own. A year found anywhere else in the front
    matter is somebody's footnote and is not accepted."""
    front = front_matter(text)
    best = ""
    for m in PUBLISHER.finditer(front):
        window = front[m.end():m.end() + IMPRINT_WINDOW]
        y = YEAR.search(window)
        if y and 1899 <= int(y.group(1)) <= 1999:
            best = y.group(1)
    if best:
        return best, "title page imprint"
    return "", "no year printed on the title page"


def derivative_names(identifier: str) -> tuple[str, str]:
    """This item's (searchtext, pageindex) file names, "" where absent.

    Read from the item's own file list rather than assumed, because the
    Archive names a derivative after the stem the UPLOADER gave the scan and
    not after the identifier."""
    doc = curl_json(ia_metadata(identifier) + "/files",
                    cache_path=os.path.join(ROOT, "data", "aalt",
                                            "ia_search_cache",
                                            f"files_{identifier}.json"),
                    timeout=60, ua=user_agent("vch"))
    text = index = ""
    for f in (doc.get("result") or []):
        name = f.get("name") or ""
        if name.endswith("_hocr_searchtext.txt.gz"):
            text = name
        elif name.endswith("_hocr_pageindex.json.gz"):
            index = name
    return text, index


def is_restricted(meta: dict) -> bool:
    return str(meta.get("access-restricted-item", "")).lower() == "true"


# ---------------------------------------------------------------------------
# Rights
# ---------------------------------------------------------------------------
def edition_marks(text: str) -> tuple[bool, bool]:
    """-> (is a facsimile reprint, carries a post-1933 publisher's imprint)."""
    front = front_matter(text)
    return bool(FACSIMILE.search(front)), bool(MODERN_PUBLISHER.search(front))


def verdict(catalogue_year: str, printed_year: str, restricted: bool,
            has_text: bool, facsimile: bool = False,
            modern_publisher: bool = False) -> tuple[str, str]:
    """-> (rights, reasoning). The printed year wins over the catalogue's.

    Values: public-domain, in-copyright, unclear. Nothing is called public
    domain on a date this function was not shown."""
    if facsimile and not printed_year:
        return "unclear", (
            "the scan is a facsimile reprint and reproduces no dated title"
            " page, so which edition it reprints cannot be read; excluded"
            " (Sussex volume 4 is a 1970s reprint of a 1953 book)")
    if modern_publisher and not facsimile:
        return "in-copyright", (
            "the title page carries the Institute of Historical Research or a"
            " modern publisher, and the VCH has been published for the IHR"
            " only since 1933, so this is a volume of 1933 or later whatever"
            " the catalogue says; not read")
    year = printed_year or catalogue_year
    which = "printed on the title page" if printed_year else "the Archive's catalogue date"
    if not year:
        return "unclear", ("neither the catalogue nor the title page gives a"
                           " year, so the term cannot be computed; excluded")
    n = int(year)
    if n > PD_THROUGH_YEAR:
        return "in-copyright", (
            f"{year} ({which}) is after {PD_THROUGH_YEAR}, so the 95 year"
            " United States term has not run; not read")
    if restricted:
        return "unclear", (
            f"{year} ({which}) is within the public domain, but the Archive"
            " marks the item access-restricted and will not serve its text,"
            " so its date cannot be checked against the printed page; excluded")
    if not has_text:
        return "unclear", (
            f"{year} ({which}) is within the public domain, but the item"
            " carries no OCR text layer to read; excluded")
    facsimile_note = (
        "; the scan is a photographic facsimile reprint, which adds no new"
        " authorship, so the text read is the original edition's" if facsimile
        else "")
    if printed_year and catalogue_year and printed_year != catalogue_year:
        return "public-domain", (
            f"title page prints {printed_year}; the catalogue says"
            f" {catalogue_year}. The printed page wins. Published through"
            f" {PD_THROUGH_YEAR}, so the 95 year United States term has run"
            + facsimile_note)
    return "public-domain", (
        f"{year} ({which}) is {PD_THROUGH_YEAR} or earlier, so the 95 year"
        " United States term has run; the Archive serves the full text"
        " unrestricted" + facsimile_note)


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------
def text_path(identifier: str) -> Path:
    return TEXTS_DIR / f"{identifier}.searchtext.txt.gz"


def index_path(identifier: str) -> Path:
    return TEXTS_DIR / f"{identifier}.pageindex.json.gz"


def have_text(identifier: str) -> bool:
    p, q = text_path(identifier), index_path(identifier)
    return p.exists() and p.stat().st_size > 1000 and q.exists()


def fetch(identifier: str, text_name: str, index_name: str) -> int:
    """Both derivatives onto disk -> bytes of text. Raises OSError on failure."""
    TEXTS_DIR.mkdir(parents=True, exist_ok=True)
    nbytes, digest = acquire.download(ia_download(identifier, text_name),
                                      text_path(identifier), retries=3)
    acquire.download(ia_download(identifier, index_name),
                     index_path(identifier), retries=3)
    manifest = acquire.load_manifest(TEXTS_DIR)
    manifest[text_path(identifier).name] = {
        "url": ia_download(identifier, text_name),
        "sha256": digest, "bytes": nbytes,
        "series": "Victoria County History",
        "identifier": identifier,
    }
    acquire.save_manifest(TEXTS_DIR, manifest)
    return nbytes


def read_text(identifier: str) -> str:
    with gzip.open(text_path(identifier), "rt", encoding="utf-8",
                   errors="replace") as fh:
        return fh.read()


def read_index(identifier: str) -> list:
    """[(char_start, char_end), ...] by leaf."""
    with gzip.open(index_path(identifier), "rt", encoding="utf-8") as fh:
        return [(row[0], row[1]) for row in json.load(fh)]


def discard(identifier: str) -> None:
    """Remove a volume's text from disk. Called when the scan's own title page
    turns out to be later than the catalogue promised."""
    for p in (text_path(identifier), index_path(identifier)):
        p.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
def survey(county_filter: str | None = None, dry_run: bool = False,
           limit: int | None = None, quiet: bool = False) -> list:
    """Decide every candidate's rights, fetching only what clears the date."""
    docs = search()
    rows, fetched = [], 0
    for ident, doc in sorted(docs.items()):
        meta = item_metadata(ident).get("metadata") or {}
        title = str(meta.get("title") or doc.get("title") or "")
        catalogue_year = str(meta.get("date") or doc.get("year") or "")[:4]
        if not catalogue_year.isdigit():
            catalogue_year = ""
        county = county_of(title)
        row = {
            "identifier": ident, "county": county, "volume": "", "title": title,
            "catalogue_year": catalogue_year, "imprint_year": "",
            "year_basis": "", "ia_restricted": "", "has_text": "",
            "has_page_index": "", "rights": "", "url": ia_details(ident),
            "status": "proposed", "decided_by": DECIDED_BY, "note": "",
        }
        if NOT_A_COUNTY_VOLUME.search(title) or NOT_ENGLISH.search(title) \
                or not county:
            row["rights"] = "not-a-county-volume"
            row["note"] = ("the title names no English county, or names an"
                           " index, prospectus, guide or general introduction"
                           " rather than a county history")
            rows.append(row)
            continue
        if county_filter and county_filter.lower() not in county.lower():
            continue

        restricted = is_restricted(meta)
        row["ia_restricted"] = "yes" if restricted else "no"
        # Only ask what files an item has once its date might let us read it.
        if catalogue_year and int(catalogue_year) > PD_THROUGH_YEAR:
            row["rights"], row["note"] = verdict(catalogue_year, "", restricted, False)
            rows.append(row)
            continue
        text_name, index_name = ("", "") if restricted else derivative_names(ident)
        row["has_text"] = "yes" if text_name else "no"
        row["has_page_index"] = "yes" if index_name else "no"
        if not (text_name and index_name) or restricted:
            row["rights"], row["note"] = verdict(catalogue_year, "", restricted,
                                                 bool(text_name))
            if text_name and not index_name:
                row["note"] += ("; the item carries text but no page index, so"
                                " a house read from it could not cite a page")
            rows.append(row)
            continue
        if dry_run:
            row["rights"] = "unchecked"
            row["note"] = (f"catalogue year {catalogue_year} clears"
                           f" {PD_THROUGH_YEAR}; would fetch and check the"
                           " title page")
            rows.append(row)
            continue
        if limit is not None and fetched >= limit and not have_text(ident):
            row["rights"] = "unchecked"
            row["note"] = "not reached under --limit"
            rows.append(row)
            continue
        if not have_text(ident):
            try:
                time.sleep(acquire.THROTTLE_SECONDS)
                fetch(ident, text_name, index_name)
                fetched += 1
            except OSError as exc:
                row["rights"] = "unclear"
                row["note"] = f"download failed: {exc}"
                rows.append(row)
                continue
        text = read_text(ident)
        printed, basis = imprint_year(text)
        facsimile, modern = edition_marks(text)
        row["imprint_year"], row["year_basis"] = printed, basis
        row["volume"] = volume_of(front_matter(text))
        row["rights"], row["note"] = verdict(catalogue_year, printed,
                                             restricted, True, facsimile, modern)
        printed_county = county_in_scan(text)
        if printed_county and printed_county != county:
            row["county"] = printed_county
            row["note"] += (f"; the title says {county} and the volume's own"
                            f" running heads say {printed_county}, so the"
                            " printed page was followed")
        if row["rights"] != "public-domain":
            discard(ident)
            row["note"] += "; the downloaded text was deleted"
        rows.append(row)
        log(f"  {county:18} vol {row['volume'] or '?':>2}  {ident:<32}"
            f" {row['rights']}", quiet)
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.vch", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=VOLUMES_CSV)
    ap.add_argument("--county", default=None, help="one county only")
    ap.add_argument("--limit", type=int, default=None,
                    help="fetch at most this many new volumes")
    ap.add_argument("--dry-run", action="store_true",
                    help="decide on catalogue evidence only, download nothing")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    rows = survey(args.county, args.dry_run, args.limit, args.quiet)
    added = upsert_decision_csv(args.out, FIELDS, rows, key="identifier")
    tally: dict[str, int] = {}
    for r in rows:
        tally[r["rights"]] = tally.get(r["rights"], 0) + 1
    log(f"{len(rows)} archive items surveyed, {added} new to"
        f" {os.path.relpath(args.out, ROOT)}", args.quiet)
    for k in sorted(tally):
        log(f"  {tally[k]:4}  {k}", args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
