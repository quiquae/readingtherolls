"""An inquisition's writ, read twice: the date and the regnal year it prints.

On the served corpus of 2026-11-11, 4,021 entries of the inquisitions post
mortem had neither a date nor a regnal year, and `etl.regnalfromdate` could
count none of them: there is no date to count from. Many print one. Their
rows were read from the Archive's own text (`_djvu.xml`), where a king's name
is often misread (`Writ, 16 April, 10 P]dward II.`), and the parser takes a
date only beside a king it can name (`_IPM_DATE_RE`). So the writ's date was
skipped, and the record was left undated rather than dated by its
inquisition: the corpus dates these calendars by the writ (432 of 443 dated
entries whose writ and inquisition print different days carry the writ's,
`docs/review/2026-11-10-gap-2-what-is-left.md` §4).

The same pages were read a second time by Tesseract, and that reading is in
the cache (`data/aalt/tess_cache.nosync`). Today's IPM parser,
`etl.aalt.parse_djvu._parse_pages_ipm`, run on it, dates some of those
records from their writ line (`Writ, 16 April, 10 Edward II.`). This pass
writes that date only where the two readings agree on the writ:

- the stored row and one record read again carry the same record number,
  and no other row or record of its volume carries it;
- today's parser dates that record, under the king the row is filed under;
- both texts print, after their first `Writ` and before any inquisition
  opens (`Inq.`, `Ing.`, `Jnq.`), the same day, month and regnal number,
  and that is the date the parser gave (`writ_date`). The king's name is the
  one thing the second reading alone supplies.

So no date is taken from one OCR's digits: a writ day the stored text misread
(`Writ, G March, 17 Edward II.`) is left by name, and so is a record whose
writ is wanting or whose date reading is the inquisition's. The date and the
year are the parser's own (`reign_year_exact`, `jdate`), and the regnal year
is STATED, read off the writ, so it is written unmarked and every regnal
repair reads it as a witness. A row is chosen by the year it STATES
(`etl.regnalfromdate.stated_regnal_sql`), not by a bare `regnal_year IS
NULL`: since 2026-11-26 `etl.regnalbetween` gives an undated inquisition
the year of the rows printed either side, marked 2, and such a row is still
this pass's to date. Where it writes one, the mark goes too (both cells or
neither, the original of each in the ledger), so the writ's year reads as
stated. Up to six cells an entry -- `entry_date`, `year`, `month`,
`regnal_year`, `raw_date_text` and `date_confidence` (`uncertain` to
`inferred`, what the parser writes for a dated record) -- every original in
`data/aalt/writ_dates_read_again.csv` through `etl.refile.write_cells`.

Measured on the served corpus of 2026-11-11 (3,347 IPM entries with neither
a date nor a regnal year, 20 volumes read again in 109 s): 43 written, all
canonical; 1,509 in volumes with no cached page; 1,297 that today's parser
leaves undated too; 293 whose number no record read again carries; 171 with
no writ's date in one reading; 19 whose number names two rows or records; 12
dated under another king; 3 whose two readings print different writ dates.
The first version took the first day, month and number after `Writ`, and
in the Henry VII volume, which prints `Writ 22 October, inquisition 4
November, 13 Henry VII`, that is the inquisition's: 14 of its 60 were,
and 3 more a writ wanting or missing, or one sent to take a proof of age.
A writ's day must now carry its own number, with no inquisition, proof
of age or assignment opening before it.

    python3 -m etl.writdate <db>            # report, read-only
    python3 -m etl.writdate <db> --apply    # write (ledger first)
    python3 -m etl.writdate <db> --revert   # put the originals back
"""
from __future__ import annotations

import argparse
import collections
import os
import re
import sqlite3
import sys

from etl import refile
from etl.aalt.ocr_tesseract import cached_pages
from etl.aalt.parse_djvu import _parse_pages_ipm
from etl.dates import MONTH_ALT, month_number
from etl.db import connect
from etl.regnalfromdate import FLAG, has_flag, stated_regnal_sql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "writ_dates_read_again.csv")
CACHE = os.path.join(ROOT, "data", "aalt", "tess_cache.nosync")
PROPOSER = "etl.writdate"
WITHDRAWN = ("no longer proposed: the entry is dated, or its two readings"
             " no longer agree on the writ")
UNDO = "python3 -m etl.writdate <db> --revert"

WRITTEN = ("written: both readings print the writ's day, month and regnal"
           " year, and today's parser dates the record by them")
NO_PAGES = "left: no page of its volume is cached to read it again"
NO_NUMBER = "left: no record number to find it by"
NONE_AGAIN = "left: no record of its number in the reading again"
TWICE = "left: its number names two rows or two records"
UNDATED = "left: today's parser leaves it undated too"
OTHER_KING = ("left: read again, it is dated under another king than the one"
              " it is filed under")
NO_WRIT = ("left: a reading prints no writ's date (a commission, the"
           " inquisition alone, the writ wanting, or a figure unread)")
DIFFER = "left: the two readings print different writ dates"

_NUM_RE = re.compile(r" no\.(\d+)\b")
_WRIT_RE = re.compile(r"\bWrit\b")
# Words that say the date after them is not the writ's: an inquisition
# opening as both OCRs print it (Inq., Ing., Jnq., Intj.), a proof of age or
# an assignment of dower, or a writ the editors found wanting or missing.
_NOT_THE_WRIT_RE = re.compile(
    r"\b(?:[IJl1]n[qgt]|inquisition|proof|assignment|wanting|missing)", re.I)
# the writ's day and month: its FIRST after the word `Writ`
_DAY_MONTH_RE = re.compile(rf"\b(\d{{1,2}})\s+({MONTH_ALT})\b", re.I)
# the regnal number right after it, whatever the king's name reads as: the
# name is what the stored reading misreads
_ITS_YEAR_RE = re.compile(r"\]?[.,;'\s]*(\d{1,2})\b")


def writ_date(text: str | None) -> tuple[int, int, int] | None:
    """(day, month, regnal year) a record's writ prints, or None.

    The record's first `Writ`, then the first day and month after it, which
    must carry its own regnal number, with no inquisition, proof of age or
    assignment opening between. So `Writ 22 October, inquisition 4 November,
    13 Henry VII` gives None: the writ prints no year of its own, and the date
    with one is the inquisition's, which never stands in for the writ's."""
    if not text:
        return None
    w = _WRIT_RE.search(text[:400])
    if not w:
        return None
    rest = text[w.end():w.end() + 160]
    m = _DAY_MONTH_RE.search(rest)
    if not m or _NOT_THE_WRIT_RE.search(rest[:m.start()]):
        return None
    y = _ITS_YEAR_RE.match(rest, m.end())
    month = month_number(m.group(2))
    if not y or not month:
        return None
    return int(m.group(1)), month, int(y.group(1))


def judge(row, records: list[dict], stored_count: int) -> tuple[str, dict | None]:
    """-> (class, the record read again to write from, or None) for one row.

    `records` are the records read again that carry the row's number,
    `stored_count` how many rows of its volume carry it."""
    if not records:
        return NONE_AGAIN, None
    if len(records) > 1 or stored_count > 1:
        return TWICE, None
    g = records[0]
    if not g.get("entry_date"):
        return UNDATED, None
    if g.get("reign") != row["king"]:
        return OTHER_KING, None
    a, b = writ_date(row["entry_text"]), writ_date(g.get("entry_text"))
    if a is None or b is None:
        return NO_WRIT, None
    if not a == b == (int(g["entry_date"][8:10]), g["month"], g["regnal_year"]):
        return DIFFER, None
    return WRITTEN, g


def _rows_sql(conn: sqlite3.Connection) -> str:
    """The IPM entries with no date and no regnal year of their own: a year
    `etl.regnalbetween` gave from the rows either side (mark 2) is none."""
    mark = f"e.{FLAG}" if has_flag(conn) else "NULL"
    return ("SELECT e.id, e.slug, e.source_ref, e.entry_text, e.entry_date,"
            "       e.year, e.month, e.regnal_year, e.raw_date_text,"
            f"      e.date_confidence, {mark} AS mark,"
            "       m.short_code AS king, v.volume_code,"
            "       vm.short_code AS volume_king"
            "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
            "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
            "  LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            " WHERE v.volume_code LIKE 'ipm/%'"
            "   AND (e.entry_date IS NULL OR e.entry_date = '')"
            f"  AND {stated_regnal_sql(conn, 'e')} IS NULL"
            " ORDER BY e.id")


def survey(conn: sqlite3.Connection, cache: str = CACHE) -> dict:
    """Every IPM entry with no date and no regnal year, read again and judged.

    -> {"seen", "classes": Counter, "cells", "slugs", "unread" (slugs whose
    volume has no cached page), "volumes_read"}."""
    rows = list(conn.execute(_rows_sql(conn)))
    byvol: dict = collections.defaultdict(list)
    for r in rows:
        byvol[r["volume_code"]].append(r)
    classes: collections.Counter = collections.Counter()
    cells: list[dict] = []
    slugs: list[str] = []
    unread: list[str] = []
    volumes_read = 0
    for code, rs in sorted(byvol.items()):
        ident = code.split("/ia_", 1)[1] if "/ia_" in code else None
        pages = cached_pages(ident, cache) if ident else None
        if not pages or not rs[0]["volume_king"]:
            classes[NO_PAGES] += len(rs)
            unread.extend(r["slug"] for r in rs)
            continue
        volumes_read += 1
        again: dict = collections.defaultdict(list)
        for g in _parse_pages_ipm(pages, ident, rs[0]["volume_king"]):
            m = _NUM_RE.search(g["source_ref"] or "")
            if m:
                again[m.group(1)].append(g)
        held = collections.Counter(
            m.group(1) for (ref,) in conn.execute(
                "SELECT e.source_ref FROM entries e JOIN volumes v"
                " ON v.id = e.volume_id WHERE v.volume_code = ?", (code,))
            if (m := _NUM_RE.search(ref or "")))
        for r in rs:
            m = _NUM_RE.search(r["source_ref"] or "")
            if not m:
                classes[NO_NUMBER] += 1
                continue
            cls, g = judge(r, again.get(m.group(1), []), held[m.group(1)])
            classes[cls] += 1
            if g is None:
                continue
            slugs.append(r["slug"])
            why = (f"the writ prints {g['raw_date_text']!r} in both readings"
                   f" of record no.{m.group(1)}; today's parser dates it"
                   f" {g['entry_date']}")
            for col, new in (("entry_date", g["entry_date"]),
                             ("year", g["year"]), ("month", g["month"]),
                             ("regnal_year", g["regnal_year"]),
                             ("raw_date_text", g["raw_date_text"]),
                             ("date_confidence", g["date_confidence"])):
                if refile._as_written(r[col]) == refile._as_written(new):
                    continue
                cells.append(dict(refile._row("entries", r["id"], r["slug"],
                                              col, r[col], new, why),
                                  proposed_by=PROPOSER))
            if r["mark"]:                # the year is the writ's own now
                cells.append(dict(refile._row("entries", r["id"], r["slug"],
                                              FLAG, r["mark"], None, why),
                                  proposed_by=PROPOSER))
    return {"seen": len(rows), "classes": classes, "cells": cells,
            "slugs": slugs, "unread": unread, "volumes_read": volumes_read}


def apply(conn: sqlite3.Connection, got: dict, path: str | None = None) -> int:
    """Write the dates and years, every original on disk first. A row this
    run could not read again (`unread`) is neither written nor withdrawn."""
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo=UNDO, keep=frozenset(got["unread"]),
                              owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def counts(conn: sqlite3.Connection) -> tuple[int, int]:
    """(entries with no regnal year, entries with no date)."""
    return (conn.execute("SELECT COUNT(*) FROM entries"
                         " WHERE regnal_year IS NULL").fetchone()[0],
            conn.execute("SELECT COUNT(*) FROM entries WHERE entry_date IS"
                         " NULL OR entry_date = ''").fetchone()[0])


def report(conn: sqlite3.Connection, got: dict) -> None:
    no_year, no_date = counts(conn)
    print(f"  regnal_year IS NULL: {no_year:,}; undated: {no_date:,}")
    print(f"  IPM entries with neither, read: {got['seen']:,}"
          f" ({got['volumes_read']} volumes read again)")
    for cls, n in got["classes"].most_common():
        print(f"    {n:7,}  {cls}")
    for s in got["slugs"]:
        print(f"      {s}")


# --- an inquisition dated "as above" (2026-12-15) ---------------------------
#
# The Henry VII calendar prints a run of inquisitions taken under one
# commission as "Commission and inquisition, as above." (or "Inquisition, as
# above."), and the IPM parser reads no date there, so each record is left
# with no date and no regnal year. The record it refers to is the one printed
# above it, and the calendar numbers its records: a record numbered n refers
# to n - 1, and a run of them goes back to the first that prints its own
# date. This mode gives each the REGNAL YEAR that record states in its own
# dating clause, and nothing else: no date is carried (the day is the
# commission's or the inquisition's, which the corpus stores in one cell).
#
# Asked only along an unbroken run: every record from the one asked back to
# the one that prints its date is the row before the next (entry_order),
# numbered one less (`source_ref`'s "no.N"), held once in its volume, and
# says "as above" in its own dating clause. A link that holds a date the
# parser took from its body ("He died 8 August, 4 Henry VII") is still a
# link: that date is the death's, not the record's. The record it reaches
# must state its regnal year (`stated_regnal_sql`), print it as the first
# year of its own dating clause, be dated by that clause (its stored date
# text stands in it), not be marked uncertain, and print ONE regnal year:
# where its commission and its inquisition fall in two (a commission of 18
# July, 10 Henry VII, and an inquisition of 2 October, 11 Henry VII), the
# corpus dates that record by its commission and the book files it by its
# inquisition, so the run's year is a convention and the run is left (the
# first form wrote the commission's, and `etl.sequence` then flagged the
# next record, of 12, after a run of 10s: `calendarofinquis03great-01097`).
# A commission as above, under a record that prints none, is refused.
#
# The year is the record's own statement by reference, so it is written
# unmarked; a mark the rows-either-side pass left (2) goes with it, as the
# writ's does. Measured on the served corpus of 2026-12-15: see
# `docs/review/2026-12-15-the-inquisitions-dated-as-above.md`.

AS_ABOVE_LEDGER = os.path.join(ROOT, "data", "aalt", "ipm_years_as_above.csv")
AS_ABOVE_PROPOSER = "etl.writdate --as-above"
AS_ABOVE_WITHDRAWN = ("no longer proposed: the run of records as above no"
                      " longer reaches a record that prints its own year")
AS_ABOVE_UNDO = "python3 -m etl.writdate <db> --as-above --revert"
# the kings whose year this mode reads: the regnal pattern below spells
# Henry VII as the Henry VII calendar's scans read him
AS_ABOVE_KINGS = ("hen7",)

AA_WRITTEN = ("written: its own dating clause says 'as above', and every"
              " record above it back to one that prints its own date is the"
              " row before the next, numbered one less")
AA_NOT_AS_ABOVE = "not asked: its own dating clause does not say 'as above'"
AA_PART = ("left: its own dating clause is as above in part only (its"
           " commission as above, its inquisition its own)")
AA_NO_NUMBER = "left: no record number to find it by"
AA_NUMBER = "left: the record numbered one less is held twice or not at all"
AA_NOT_BEFORE = ("left: the record numbered one less is not the row before"
                 " it (a record lost or moved between)")
AA_OTHER = ("left: a record above it is as above in part only, so the run"
            " does not reach a record that prints its own date")
AA_NO_COMMISSION = ("left: its commission is as above, but the record above"
                    " prints no commission or writ")
AA_ROOT_CLAUSE = ("left: the record it refers to is not dated by a year of"
                  " its king printed in its own dating clause")
AA_ROOT_NO_YEAR = "left: the record it refers to states no regnal year"
AA_ROOT_UNREAD = ("left: the record it refers to names its king in its dating"
                  " clause beside a number the text misread (2i for 21), so"
                  " how many years it prints is not known")
AA_ROOT_UNCERTAIN = "left: the date of the record it refers to is marked uncertain"
AA_TWO_YEARS = ("left: the record it refers to prints its commission and its"
                " inquisition in two regnal years, so which the run is of is"
                " a convention (the commission's, as the corpus dates that"
                " record, or the inquisition's, as the book files it)")

_COMMISSION = r"(?:Com\W?m\W?ission|Comtnission|Writ\b)"
_OPEN_RE = re.compile(rf"\b(?:{_COMMISSION}|[Ii][n7]\w{{4,10}}tion\b|Inq\.)")
_BOTH_RE = re.compile(rf"\b{_COMMISSION}\s*,?\s*and\s+i\w{{5,11}}\s*[,;]?\s*"
                      r"as\s+above\b", re.I)
_INQ_RE = re.compile(r"\bi\w{5,11}\s*[,;]?\s*as\s+above\b", re.I)
_AS_ABOVE_RE = re.compile(r"\bas\s+above\b", re.I)
_HAS_COMMISSION_RE = re.compile(rf"\b{_COMMISSION}", re.I)
# "20 Henry VII" as the scans read it: Henrv, Hemy, Henry Vll, Henry Yll
_REG7_RE = re.compile(r"\b(\d{1,2})\s*,?\s+H[ce]?[nm]r?[yvt]\s*,?\s+[VY]\s?"
                      r"[IlY1|L]{2}\b")
# the king's name alone, whatever stands before it: a clause naming him more
# often than it reads a number before him holds a year the text misread
# ("inquisition 3 November, 2i Henry VII", 21 on its scan: the independent
# review of 2026-12-15)
_KING7_RE = re.compile(r"\bH[ce]?[nm]r?[yvt]\s*,?\s+[VY]\s?[IlY1|L]{2}\b")
# a dating clause ends where its sentence does: a stop before a capital
_SENTENCE_END_RE = re.compile(r"\.\s+(?=[A-Z\[(])")


def dating_clause(text: str | None) -> str | None:
    """A record's own dating clause: its first Commission, Writ or
    Inquisition (within its head) to the end of that sentence, at most 260
    characters. None where the record opens with none."""
    t = text or ""
    o = _OPEN_RE.search(t[:220])
    if not o:
        return None
    w = t[o.start():o.start() + 260]
    end = _SENTENCE_END_RE.search(w)
    return w[:end.start() + 1] if end else w


def clause_years(clause: str | None) -> list[int]:
    """Every regnal year of Henry VII a dating clause prints, in order."""
    return [int(m.group(1)) for m in _REG7_RE.finditer(clause or "")]


def as_above_kind(text: str | None) -> str | None:
    """"both" (its commission or writ and its inquisition as above), "inq"
    (an inquisition as above, no commission of its own), "other" (as above
    in part only) or None (its dating clause does not say as above)."""
    c = dating_clause(text)
    if c is None:
        return None
    head = c[:110]
    if _BOTH_RE.search(head):
        return "both"
    m = _INQ_RE.search(head)
    if m and not _HAS_COMMISSION_RE.search(head[:m.start()]):
        return "inq"
    if _AS_ABOVE_RE.search(head):
        return "other"
    return None


def _same_text(a: str, b: str) -> bool:
    """`a` stands in `b`, spaces aside."""
    return re.sub(r"\s+", "", a) in re.sub(r"\s+", "", b)


def _judge_root(r, kind: str) -> tuple[str | None, int | None]:
    """(a refusal, or None, and the year) for the record a run refers to."""
    clause = dating_clause(r["entry_text"])
    years = clause_years(clause)
    if not years:
        return AA_ROOT_CLAUSE, None
    if len(_KING7_RE.findall(clause)) != len(years):
        return AA_ROOT_UNREAD, None
    if r["stated"] is None:
        return AA_ROOT_NO_YEAR, None
    if (r["stated"] != years[0] or not r["raw_date_text"]
            or not _same_text(r["raw_date_text"], clause)):
        return AA_ROOT_CLAUSE, None
    if r["date_confidence"] == "uncertain":
        return AA_ROOT_UNCERTAIN, None
    if len(set(years)) != 1:
        return AA_TWO_YEARS, None
    if kind == "both" and not _HAS_COMMISSION_RE.search(clause):
        return AA_NO_COMMISSION, None
    return None, r["stated"]


def _walk(rs: list, kinds: list, nums: list, bynum: dict, i: int):
    """-> (a refusal or None, the index of the record the run reaches, the
    numbers walked)."""
    k0, j, walked = kinds[i], i, [nums[i]]
    while True:
        held = bynum.get(nums[j] - 1, [])
        if len(held) != 1:
            return AA_NUMBER, None, walked
        p = held[0]
        if p != j - 1:
            return AA_NOT_BEFORE, None, walked
        walked.append(nums[p])
        if kinds[p] in ("both", "inq"):
            if k0 == "both" and kinds[p] == "inq":
                return AA_NO_COMMISSION, None, walked
            j = p
            continue
        if kinds[p] == "other":
            return AA_OTHER, None, walked
        return None, p, walked


def as_above_survey(conn: sqlite3.Connection) -> dict:
    """Every IPM entry of an asked king with no date and no regnal year of
    its own, judged by the record its "as above" refers to.

    -> {"seen", "classes": Counter, "by_class": {class: [slug]}, "cells",
    "slugs", "unread" (always empty: nothing is read again), "volumes" (how
    many IPM volumes of an asked king the corpus holds)}."""
    mark = f"e.{FLAG}" if has_flag(conn) else "NULL"
    stated = stated_regnal_sql(conn, "e")
    marks = ", ".join("?" for _ in AS_ABOVE_KINGS)
    codes = [c for (c,) in conn.execute(
        "SELECT v.volume_code FROM volumes v JOIN monarchs m"
        " ON m.id = v.monarch_id WHERE v.volume_code LIKE 'ipm/%'"
        f" AND m.short_code IN ({marks}) ORDER BY v.volume_code",
        AS_ABOVE_KINGS)]
    classes: collections.Counter = collections.Counter()
    by_class: dict = collections.defaultdict(list)
    cells: list[dict] = []
    slugs: list[str] = []
    seen = 0
    for code in codes:
        rs = list(conn.execute(
            "SELECT e.id, e.slug, e.source_ref, e.entry_text, e.entry_date,"
            " e.regnal_year, e.raw_date_text, e.date_confidence,"
            f" {stated} AS stated, {mark} AS mark, m.short_code AS king,"
            " vm.short_code AS volume_king"
            "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
            "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
            "  LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            " WHERE v.volume_code = ? ORDER BY e.entry_order, e.id", (code,)))
        kinds = [as_above_kind(r["entry_text"]) for r in rs]
        nums = []
        bynum: dict = collections.defaultdict(list)
        for i, r in enumerate(rs):
            m = _NUM_RE.search(r["source_ref"] or "")
            nums.append(int(m.group(1)) if m else None)
            if m:
                bynum[int(m.group(1))].append(i)
        for i, r in enumerate(rs):
            if r["entry_date"] or r["stated"] is not None:
                continue
            if r["king"] != r["volume_king"]:
                continue
            seen += 1
            cls, year, root, walked = None, None, None, []
            if kinds[i] is None:
                cls = AA_NOT_AS_ABOVE
            elif kinds[i] == "other":
                cls = AA_PART
            elif nums[i] is None:
                cls = AA_NO_NUMBER
            else:
                cls, p, walked = _walk(rs, kinds, nums, bynum, i)
                if cls is None:
                    root = rs[p]
                    cls, year = _judge_root(root, kinds[i])
            if cls is not None:
                classes[cls] += 1
                by_class[cls].append(r["slug"])
                continue
            classes[AA_WRITTEN] += 1
            by_class[AA_WRITTEN].append(r["slug"])
            slugs.append(r["slug"])
            run = (f"no.{walked[-1]} is the row before it"
                   if walked[-1] + 1 == nums[i] else
                   f"no.{walked[-1] + 1} to no.{nums[i] - 1} above it are each"
                   " the row before the next and each as above, back to no."
                   f"{walked[-1]}")
            why = (f"record no.{nums[i]}'s own dating clause says it is as"
                   f" above; {run}, which prints {root['raw_date_text']!r} in"
                   f" its own dating clause, one regnal year: {year}")
            if refile._as_written(r["regnal_year"]) != refile._as_written(year):
                cells.append(dict(refile._row("entries", r["id"], r["slug"],
                                              "regnal_year", r["regnal_year"],
                                              year, why),
                                  proposed_by=AS_ABOVE_PROPOSER))
            if r["mark"]:                # the year is the record's own now
                cells.append(dict(refile._row("entries", r["id"], r["slug"],
                                              FLAG, r["mark"], None, why),
                                  proposed_by=AS_ABOVE_PROPOSER))
    return {"seen": seen, "classes": classes, "by_class": dict(by_class),
            "cells": cells, "slugs": slugs, "unread": [],
            "volumes": len(codes)}


def as_above_apply(conn: sqlite3.Connection, got: dict,
                   path: str | None = None) -> int:
    """Write the years, every original on disk first."""
    return refile.write_cells(conn, got["cells"], path or AS_ABOVE_LEDGER,
                              decided_by=AS_ABOVE_PROPOSER,
                              withdrawn=AS_ABOVE_WITHDRAWN, undo=AS_ABOVE_UNDO,
                              owner=AS_ABOVE_PROPOSER)


def as_above_revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or AS_ABOVE_LEDGER,
                               owner=AS_ABOVE_PROPOSER)


def as_above_report(conn: sqlite3.Connection, got: dict) -> None:
    no_year, no_date = counts(conn)
    print(f"  regnal_year IS NULL: {no_year:,}; undated: {no_date:,}")
    print(f"  IPM entries of {', '.join(AS_ABOVE_KINGS)} with neither a date"
          f" nor a regnal year, read: {got['seen']:,}")
    for cls, n in got["classes"].most_common():
        print(f"    {n:7,}  {cls}")
    print(f"  {len(got['cells']):,} cells over {len(got['slugs']):,} entries"
          " to write")


def _as_above_main(args) -> int:
    ledger = args.ledger or AS_ABOVE_LEDGER
    if args.revert:
        if not os.path.exists(ledger):
            print(f"  nothing to revert: no ledger at {ledger}", file=sys.stderr)
            return 2
        conn = connect(args.db)
        n, left = as_above_revert(conn, ledger)
        print(f"  reverted {n:,} cells; {len(left):,} left by name")
        for line in left[:10]:
            print(f"    {line}")
        return 0
    conn = connect(args.db, readonly=not args.apply)
    got = as_above_survey(conn)
    as_above_report(conn, got)
    if not got["volumes"]:
        print(f"  no IPM volume of {', '.join(AS_ABOVE_KINGS)} in this"
              " corpus: is this the corpus?", file=sys.stderr)
        return 2
    if args.apply:
        n = as_above_apply(conn, got, ledger)
        print(f"\n  wrote {n:,} cells ({len(got['slugs']):,} entries) through"
              f" {os.path.relpath(ledger, ROOT)}")
        as_above_report(conn, as_above_survey(conn))
    return 0


# --- the year its own dating clause prints ------------------------------------
#
# Of the 452 Henry VII inquisitions with neither a date nor a regnal year on
# 2026-12-15, 276 do not say "as above". 122 of those print their own year in
# their own dating clause, which the IPM parser could not read because the
# day beside it is no day and month (`_IPM_DATE_RE`): "inquisition the last
# day of October, 15 Henry VII", "Saturday after All Hallows, 14 Henry VII",
# "[14 Henry VII]", "23 Hemy VII". The year is the record's own statement, so
# this mode writes it, unmarked and with no date, where:
#
# - its own dating clause (`dating_clause`) does not say "as above" (that is
#   `--as-above`'s, and a part-as-above record's commission is another's);
# - the clause prints ONE regnal year of Henry VII (`clause_years`), and every
#   king it names (`_ANY_KING_RE`: Henry, Hen., Edward, Richard beside a
#   numeral) has that number read before him, so "20 Henry VI ; inquisition
#   2 July, 21 Henry VII" (the commission's VII misread) is two years and
#   refused, as a commission and an inquisition of two years are (Blocked 18);
# - no figure or dash stands before the number ("30 September, 1 1 Henry
#   VII" is 11 split by the scan, and was read 1) and no "?" ("[? 18 Henry
#   VII]", the editors in doubt);
# - every numeral VII it prints has a year read before it ("16 Henry' VII"
#   hides its year from both patterns), it is not cut at an abbreviation
#   ("St. Luke", the rest of the clause unread), and its days fall in order
#   within the year it prints: "Writ 15 May, inquisition 4 November, 23 Hemy
#   VII" is a writ of 23 and an inquisition of 24, since a Henry VII year
#   begins on 22 August (the independent review of 2026-12-15 found these
#   three written as one-year records; put back);
# - its king had that year;
# - the nearest DATED row on one side or the other in the volume
#   (`entry_order`) states that same year, and there is one on each side.
#   Between neighbours of 5 and 9 a 7 is no more witnessed than an 8, so a
#   year merely inside a wide bracket is refused (4 on 2026-12-15). A row
#   this mode wrote is undated, so it is never another's neighbour here and
#   a second run writes 0.
#
# The neighbour is the second witness: the three Henry VII volumes' dated
# rows disagree with the rows either side 7 to 13% of the time, too often to
# give a year alone (etl.regnalbetween leaves them), but a misread number
# ("18 Henry VII" for 13, the bold 3 read 8) names neither neighbour's year.
# It refuses right years too: a writ of September after the regnal year
# turned, among records of the year before.

OWN_LEDGER = os.path.join(ROOT, "data", "aalt", "ipm_years_own_clause.csv")
OWN_PROPOSER = "etl.writdate --own-clause"
OWN_WITHDRAWN = ("no longer proposed: its own dating clause no longer prints"
                 " one regnal year a dated row beside it states")
OWN_UNDO = "python3 -m etl.writdate <db> --own-clause --revert"

OC_WRITTEN = ("written: its own dating clause prints one regnal year of its"
              " king, and the nearest dated row on one side states it")
OC_AS_ABOVE = ("not asked: its own dating clause says 'as above'"
               " (etl.writdate --as-above)")
OC_NO_CLAUSE = ("left: no dating clause opens its head (a Commission, Writ"
                " or Inquisition)")
OC_NO_YEAR = "left: its own dating clause prints no regnal year the reader reads"
OC_TWO_YEARS = ("left: its own dating clause prints two regnal years (which"
                " the record is of is a convention, the owner's)")
OC_UNREAD = ("left: its own dating clause names a king beside no number the"
             " reader reads, or another king")
OC_SPLIT = ("left: a figure or a dash stands before the year's number (a"
            " number the scan split, '1 1 Henry VII')")
OC_DOUBT = "left: the editors print the year in doubt ('[? 18 Henry VII]')"
OC_NOT_HAD = "left: its king had no such regnal year"
OC_CUT = ("left: its own dating clause is cut at an abbreviation ('St."
          " Luke'), so the rest of it is not read")
OC_ORDER = ("left: a date in its own clause falls before an earlier one"
            " within the regnal year it prints, so the clause runs over two"
            " regnal years ('Writ 15 May, inquisition 4 November, 23 Henry"
            " VII', the inquisition in 24)")
OC_ONE_SIDE = "left: no dated row on one side of it states a regnal year"
OC_OUTSIDE = ("left: neither nearest dated row, above it or below, states"
              " the year it prints")

# every king a clause names beside a numeral, however the scan reads him
_ANY_KING_RE = re.compile(r"\b(?:H[ce]?[nm]r?[yvt]|Hen|Edw(?:ard)?|Ric(?:hard)?)"
                          r"\b\.?\s*,?\s+[IVXLWY1l|]")
_BEFORE_SPLIT_RE = re.compile(r"[\d\-\u2013]\s*\[?\s*$")
_BEFORE_DOUBT_RE = re.compile(r"\?\s*\[?\s*$")
# the numeral itself, however the king's name before it is read: "16 Henry'
# VII" hides its year from both patterns above (the review of 2026-12-15)
_NUMERAL7_RE = re.compile(r"\b[VY]\s?[IlY1|L]{2}\b")
# a sentence end after an abbreviation is no end of the clause
_ENDS_ON_ABBREV_RE = re.compile(
    r"\b(?:St|SS|Sts|co|Co|Hen|Edw|Ric|ing|inq|Ing|Inq|esq|Esq|viz)\.$")
# a day recited as past ("held on 4 June last") is no date of the clause's own
_LAST_RE = re.compile(r"\s*,?\s*last\b")


def _had(king: str, year: int) -> bool:
    """`king` had a regnal year `year`."""
    from etl.aalt import reigns
    start = reigns.regnal_start(king, year)
    bounds = reigns.reign_bounds(king)
    if not start or not bounds or year < 1:
        return False
    return "%04d-%02d-%02d" % tuple(start) <= bounds[1]


def own_clause_year(text: str | None, king: str = "hen7"):
    """(a refusal or None, the year) its own dating clause states."""
    clause = dating_clause(text)
    if clause is None:
        return OC_NO_CLAUSE, None
    ms = list(_REG7_RE.finditer(clause))
    if not ms:
        return OC_NO_YEAR, None
    years = [int(m.group(1)) for m in ms]
    if len(set(years)) != 1:
        return OC_TWO_YEARS, None
    if (len(_ANY_KING_RE.findall(clause)) != len(ms)
            or len(_NUMERAL7_RE.findall(clause)) != len(ms)):
        return OC_UNREAD, None
    if _ENDS_ON_ABBREV_RE.search(clause):
        return OC_CUT, None
    for m in ms:
        before = clause[:m.start(1)]
        if _BEFORE_DOUBT_RE.search(before):
            return OC_DOUBT, None
        if _BEFORE_SPLIT_RE.search(before):
            return OC_SPLIT, None
    if not _had(king, years[0]):
        return OC_NOT_HAD, None
    if not _in_order(clause[:ms[0].start(1)], king, years[0]):
        return OC_ORDER, None
    return None, years[0]


def _in_order(text: str, king: str, year: int) -> bool:
    """The days and months `text` prints (a writ's, then an inquisition's)
    fall in order within one regnal year of `king`, which begins on the day
    of its accession: else the clause runs over two regnal years though it
    prints one. A day recited as past ("held on 4 June last") is skipped."""
    from etl.aalt import reigns
    start = reigns.regnal_start(king, year)
    if not start:
        return True
    turn = start[1] * 31 + start[2]
    keys = [(month_number(m.group(2)) * 31 + int(m.group(1)) - turn) % 372
            for m in _DAY_MONTH_RE.finditer(text)
            if not _LAST_RE.match(text, m.end())]
    return all(a <= b for a, b in zip(keys, keys[1:]))


def own_clause_survey(conn: sqlite3.Connection) -> dict:
    """Every IPM entry of an asked king with no date and no regnal year of
    its own, judged by the year its own dating clause prints.

    -> {"seen", "classes", "by_class", "cells", "slugs", "volumes"}."""
    mark = f"e.{FLAG}" if has_flag(conn) else "NULL"
    stated = stated_regnal_sql(conn, "e")
    marks = ", ".join("?" for _ in AS_ABOVE_KINGS)
    codes = [c for (c,) in conn.execute(
        "SELECT v.volume_code FROM volumes v JOIN monarchs m"
        " ON m.id = v.monarch_id WHERE v.volume_code LIKE 'ipm/%'"
        f" AND m.short_code IN ({marks}) ORDER BY v.volume_code",
        AS_ABOVE_KINGS)]
    classes: collections.Counter = collections.Counter()
    by_class: dict = collections.defaultdict(list)
    cells: list[dict] = []
    slugs: list[str] = []
    seen = 0
    for code in codes:
        rs = list(conn.execute(
            "SELECT e.id, e.slug, e.entry_text, e.entry_date, e.regnal_year,"
            f" {stated} AS stated, {mark} AS mark, m.short_code AS king,"
            " vm.short_code AS volume_king"
            "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
            "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
            "  LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            " WHERE v.volume_code = ? ORDER BY e.entry_order, e.id", (code,)))
        # the dated rows that state a year, the witnesses either side
        dated = [i for i, r in enumerate(rs)
                 if r["entry_date"] and r["stated"] is not None]
        for i, r in enumerate(rs):
            if r["entry_date"] or r["stated"] is not None:
                continue
            if r["king"] != r["volume_king"]:
                continue
            seen += 1
            if as_above_kind(r["entry_text"]) is not None:
                cls, year = OC_AS_ABOVE, None
            else:
                cls, year = own_clause_year(r["entry_text"], r["king"])
            lo = hi = None
            if cls is None:
                below = [j for j in dated if j < i]
                above = [j for j in dated if j > i]
                if not below or not above:
                    cls = OC_ONE_SIDE
                else:
                    lo, hi = rs[below[-1]]["stated"], rs[above[0]]["stated"]
                    if year not in (lo, hi):
                        cls = OC_OUTSIDE
            if cls is not None:
                classes[cls] += 1
                by_class[cls].append(r["slug"])
                continue
            classes[OC_WRITTEN] += 1
            by_class[OC_WRITTEN].append(r["slug"])
            slugs.append(r["slug"])
            clause = dating_clause(r["entry_text"])
            supplied = bool(re.search(r"\[\s*\d{1,2}\s*,?\s+H", clause))
            why = (f"its own dating clause prints one regnal year, {year}"
                   + (" (supplied by the editors, in square brackets)"
                      if supplied else "")
                   + f" ({clause[:90]!r}); the nearest dated rows either side"
                   f" state {lo} and {hi}")
            if refile._as_written(r["regnal_year"]) != refile._as_written(year):
                cells.append(dict(refile._row("entries", r["id"], r["slug"],
                                              "regnal_year", r["regnal_year"],
                                              year, why),
                                  proposed_by=OWN_PROPOSER))
            if r["mark"]:                # the year is the record's own now
                cells.append(dict(refile._row("entries", r["id"], r["slug"],
                                              FLAG, r["mark"], None, why),
                                  proposed_by=OWN_PROPOSER))
    return {"seen": seen, "classes": classes, "by_class": dict(by_class),
            "cells": cells, "slugs": slugs, "volumes": len(codes)}


def own_clause_apply(conn: sqlite3.Connection, got: dict,
                     path: str | None = None) -> int:
    """Write the years, every original on disk first."""
    return refile.write_cells(conn, got["cells"], path or OWN_LEDGER,
                              decided_by=OWN_PROPOSER, withdrawn=OWN_WITHDRAWN,
                              undo=OWN_UNDO, owner=OWN_PROPOSER)


def own_clause_revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or OWN_LEDGER, owner=OWN_PROPOSER)


def own_clause_report(conn: sqlite3.Connection, got: dict) -> None:
    no_year, no_date = counts(conn)
    print(f"  regnal_year IS NULL: {no_year:,}; undated: {no_date:,}")
    print(f"  IPM entries of {', '.join(AS_ABOVE_KINGS)} with neither a date"
          f" nor a regnal year, read: {got['seen']:,}")
    for cls, n in got["classes"].most_common():
        print(f"    {n:7,}  {cls}")
    print(f"  {len(got['cells']):,} cells over {len(got['slugs']):,} entries"
          " to write")


def _own_clause_main(args) -> int:
    ledger = args.ledger or OWN_LEDGER
    if args.revert:
        if not os.path.exists(ledger):
            print(f"  nothing to revert: no ledger at {ledger}", file=sys.stderr)
            return 2
        conn = connect(args.db)
        n, left = own_clause_revert(conn, ledger)
        print(f"  reverted {n:,} cells; {len(left):,} left by name")
        for line in left[:10]:
            print(f"    {line}")
        return 0
    conn = connect(args.db, readonly=not args.apply)
    got = own_clause_survey(conn)
    own_clause_report(conn, got)
    if not got["volumes"]:
        print(f"  no IPM volume of {', '.join(AS_ABOVE_KINGS)} in this"
              " corpus: is this the corpus?", file=sys.stderr)
        return 2
    if args.apply:
        n = own_clause_apply(conn, got, ledger)
        print(f"\n  wrote {n:,} cells ({len(got['slugs']):,} entries) through"
              f" {os.path.relpath(ledger, ROOT)}")
        own_clause_report(conn, own_clause_survey(conn))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.writdate",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the dates and regnal years (ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=None,
                    help="the cell ledger (default: the mode's own)")
    ap.add_argument("--cache", default=CACHE,
                    help="the Tesseract cache the pages are read again from")
    ap.add_argument("--as-above", action="store_true",
                    help="give an inquisition dated 'as above' the regnal"
                         " year of the record it refers to (its own ledger)")
    ap.add_argument("--own-clause", action="store_true",
                    help="give an inquisition the regnal year its own dating"
                         " clause prints, where the dated rows either side"
                         " bracket it (its own ledger)")
    args = ap.parse_args(argv)
    if args.apply and args.revert:
        print("  --apply and --revert together: nothing done", file=sys.stderr)
        return 2
    if args.as_above and args.own_clause:
        print("  --as-above and --own-clause together: nothing done",
              file=sys.stderr)
        return 2
    if args.as_above:
        return _as_above_main(args)
    if args.own_clause:
        return _own_clause_main(args)
    args.ledger = args.ledger or LEDGER
    if args.revert:
        if not os.path.exists(args.ledger):
            print(f"  nothing to revert: no ledger at {args.ledger}",
                  file=sys.stderr)
            return 2
        conn = connect(args.db)
        n, left = revert(conn, args.ledger)
        print(f"  reverted {n:,} cells; {len(left):,} left by name")
        for line in left[:10]:
            print(f"    {line}")
        return 0
    conn = connect(args.db, readonly=not args.apply)
    got = survey(conn, args.cache)
    report(conn, got)
    if not got["seen"]:
        print("  no IPM entry without a date and a regnal year was read: is"
              " this the corpus?", file=sys.stderr)
        return 2
    if not got["volumes_read"]:
        print(f"  no volume had a page in {args.cache}: nothing was read"
              " again, so nothing is judged (pass --cache)", file=sys.stderr)
        return 2
    if args.apply:
        n = apply(conn, got, args.ledger)
        print(f"\n  wrote {n:,} cells ({len(got['slugs']):,} entries) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        report(conn, survey(conn, args.cache))
    return 0


if __name__ == "__main__":
    sys.exit(main())
