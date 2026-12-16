"""The turnover of 1 to 2 Henry III in the Patent Rolls of 1216-1225.

THE INCIDENT (run 61 found it, run 62 measured it, 2026-12-09; §30 of
`docs/review/2026-12-06-the-date-on-the-reading-the-page-collapses.md`).
The book is held twice, `patentrollsreig02lytegoog` and
`patentrollsreig00sirgoog`, and its turnover of 1 to 2 Henry III was dated
wrong three ways:

  (a) 70 October writs of 1 Henry III (40 + 30, 42 canonical) held as
      October 1216, before the accession, `uncertain` and filed under
      JOHN: an older parse's arithmetic. Today's `parse_latin.read_entry`
      gives each October 1217;
  (b) 8 writs of 10 and 14 October 1217 held as 1218 under a stated regnal
      year 2: `read_entry` takes the FIRST "anno regni" of a writ, and a
      safe conduct's term in its body ("usque ad festum apostolorum Simonis
      et Jude, anno regni nostri secundo") is the first, so the writ and
      the writs below it that state no year took the conduct's end for
      their own (page 102: "Teste ipso comite, apud Lamhethe, x die
      Octobris, anno regni nostri primo"); `etl.regnalturnover`'s turnover
      repair of 29 September then dated them by that year, 1218
      (`data/aalt/regnal_turnover_dates.csv`);
  (c) 4 writs of 28 October 1217 held as 1216: the clerk still called the
      anniversary "anno regni nostri primo", which the turnover rule puts
      on the accession day (page 106 prints `1217.` and `[m. 1.]` over both).

THE WITNESS is the year of grace the editors print over each writ on its
own page (`1217.` at the head of pages 99 to 106), read off the cached
Tesseract reading of either scan: the writ placed in a scan's reading by at
least `latinday.WEAK_RUNS` non-overlapping runs of its own words, and the
last year printed at or above its first line on that leaf, else on a leaf
before. lytegoog02's cache holds the Internet Archive's outage page for 315
of its 768 leaves (run 64), so most of its writs are placed only in the
book's other scan; every strong placement must name the same year.

THE RULE. Only October rows of the two scans stored in 1216 or 1218, and
only where the page prints 1217: (a) a day before the 28th held in 1216,
stating the first year, its own clause stating no other; (c) the 28th held
in 1216, its own clause stating the first year, kept as the clerk wrote it;
(b) a day held in 1218 under a stated second year its own clause does not
state, the second year read from a body term before its clause, or its
own clause stating the first, or carried from such a writ directly above.
The day and month stay as the row holds them. Then the bracket is asked,
AFTER the three are re-dated (the writs either side were wrong too, so
asked first it refuses 61 of the 65): the writs either side dated by their
own clauses, at their new dates, must frame each new date, or the row is
left. Every refusal is named.

Writes `entry_date`, `year`, `monarch_id` (John to Henry III), the stated
`regnal_year` of (b) (2 to 1) and `date_confidence` (`uncertain` to
`inferred` where the row's own clause gives the day), every original first
in `data/aalt/latin_turnover_dates.csv` (`--revert`).

    python3 -m etl.latinturnover <db> --cache <tess_cache>   # report
    python3 -m etl.latinturnover <db> --cache <tess_cache> --apply
    python3 -m etl.latinturnover <db> --revert

READ BY NAME (2026-12-10, §35 of the twin-dates evidence): a row of the
book read on its scan and decided in `data/aalt/latin_turnover_seen.csv`
(`--seen`) is dated as the reading gives it, in any month, its year the year
printed over it: a `confirmed` reading writes the date, year, Henry III, the
regnal year and the grade it records, only where the corpus still holds the
date the row was read with (`held`) and the reading's date lies in its
page's year and the reign; a `proposed` one is the owner's and writes
nothing. Its rows are never judged by the page or refused by the bracket
(the reading looked at the writs either side); one graded `inferred` whose
date text is its own stands in the bracket for its neighbours at the
reading's date. The reading's regnal year must hold its date (else
`etl.regnalturnover`'s rule would put it back), its grade be one the corpus
has, and its day a day. They are the carried
years the October rule cannot see: the first writ of the year-1 roll's
dorse, safe conducts held a year late by a body term in any month, a date an
editors' footnote quotes.

REVERT THIS PASS FIRST. Its (b) cells, and lytegoog02 `-00779`'s read by
name, write back the original of 8 (and 2) cells
`etl.regnalturnover`'s turnover repair holds as written, and that repair's
revert puts back by id without asking the corpus (the independent review,
2026-12-10): reverted after it, this pass would leave 1218 under regnal 2,
neither original.
"""
from __future__ import annotations

import argparse
import collections
import os
import re
import sqlite3
import sys

from etl import latinday, refile
from etl.aalt import ocr_tesseract, parse_latin, reigns
from etl.db import connect
from etl.regnalfromdate import stated_regnal_sql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "latin_turnover_dates.csv")
PROPOSER = "etl.latinturnover"
UNDO = ("python3 -m etl.latinturnover <db> --revert (first: before"
        " etl.regnalturnover's turnover revert)")
CACHE = latinday.CACHE
# one book, scanned twice: the Patent Rolls of Henry III, 1216-1225
BOOK = ("patentrollsreig02lytegoog", "patentrollsreig00sirgoog")
REIGN = "hen3"
YEAR = 1217          # the year of grace the turnover of 1 to 2 falls in
EARLY, LATE = 1216, 1218
OCTOBER = 10
ANNIVERSARY_DAY = 28
# A year printed level with a writ's first line governs it: the margin's
# year and the line beside it are read a few pixels apart.
MARK_SLACK = 25
# Leaves walked back for the year in force where a leaf prints none.
BACK = 4

EARLY_WHY = ("written: an October writ of 1 Henry III held as 1216, before"
             " the accession; the editors print 1217 over it")
ANNIVERSARY_WHY = ("written: 28 October, the anniversary, which the clerk"
                   " still called the first year; the editors print 1217 over"
                   " it, and its regnal year stays the clerk's")
BODY_WHY = ("written: its second year is a body term's (a safe conduct's"
            " end), or its own clause states the first; the editors print"
            " 1217 over it")
CARRY_WHY = ("written: it states no year of its own, and the writ directly"
             " above it, re-dated here, gave it the body term's second year;"
             " the editors print 1217 over it")
AGREES = "agrees: the year printed over it is the year it holds"
UNPLACED = (f"left: neither scan's reading places it by"
            f" {latinday.WEAK_RUNS} non-overlapping runs of its words")
NO_HEAD = "left: no year printed over it is read on the leaf that places it"
TWO_YEARS = "left: the two scans print different years over it"
INSIDE_YEAR = ("left: another year is printed between the year read over it"
               " and its end (a margin year the reader did not take as one,"
               " or a second year on its page)")
HEAD_OTHER = "left: the year printed over it is neither 1217 nor its own"
CLAUSE_OTHER = ("left: its own clause states another regnal year than the"
                " first, which the year printed over it contradicts")
OTHER_REGNAL = "left: it states another regnal year than the turnover's"
NOT_TURNOVER = ("left: a day of October 1216 after the accession, which the"
                " turnover rule does not move")
CARRIED_TWO = ("left: its second year is carried, from no writ this pass"
               " corrects, and its own clause states no year")
BRACKET = ("left: the writs either side, dated by their own clauses once"
           " this pass has re-dated them, do not frame its new date")
WITHDRAWN = ("no longer proposed: the row moved, or the year printed over it"
             " no longer settles it")
MOVES = (EARLY_WHY, ANNIVERSARY_WHY, BODY_WHY, CARRY_WHY)

# Rows read on their scans and decided one by one (§35 of the twin-dates
# evidence): the reading gives the date, its year the year printed over the
# row, in any month. The rule above reads October only, and a carried year
# crosses boundaries no rule reads (a dorse's head, a new roll, a footnote).
SEEN = os.path.join(ROOT, "data", "aalt", "latin_turnover_seen.csv")
_SEEN_COLS = {"slug", "held", "page_year", "date", "regnal_year", "grade",
              "status"}
ACCESSION = "1216-10-28"
READ_WHY = ("written: read on its scan and dated by name as the reading gives"
            " it (data/aalt/latin_turnover_seen.csv)")
READ_PROPOSED = ("left: its reading by name is proposed, the owner's to"
                 " confirm")
READ_MOVED = ("left: read by name, but the corpus holds neither the date it"
              " was read with nor the reading's")
READ_OTHER = ("left: its reading names a year its page does not print, a day"
              " before Henry III's accession or no day at all, a regnal year"
              " its date does not fall in, or a grade the corpus has not")
READ_AGREES = "agrees: it holds the date its reading by name gives"
_ISO = re.compile(r"\d{4}-\d\d-\d\d")
_GRADES = ("inferred", "uncertain")
_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _a_day(iso: str) -> bool:
    """A real day of the Julian calendar, the one the rolls count by."""
    if not _ISO.fullmatch(iso):
        return False
    y, m, d = (int(x) for x in iso.split("-"))
    if not 1 <= m <= 12:
        return False
    last = _MONTH_DAYS[m - 1] + (1 if m == 2 and y % 4 == 0 else 0)
    return 1 <= d <= last


def read_seen(path: str | None = None) -> dict:
    """{slug: reading} of every `confirmed` or `proposed` row of the readings
    ledger (`SEEN`), its headers read in any case. No ledger is no reading
    (a reading only adds a write); a ledger lacking a column the dating
    needs is refused, never read as empty."""
    import csv
    path = path or SEEN
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        names = {(n or "").strip().lower() for n in rd.fieldnames or ()}
        if not _SEEN_COLS <= names:
            raise RuntimeError(f"{path} names no {sorted(_SEEN_COLS - names)}"
                               " column: its readings cannot be told."
                               " Nothing read.")
        rows = [{(k or "").strip().lower(): (v or "").strip()
                 for k, v in r.items() if k is not None} for r in rd]
    return {r["slug"]: r for r in rows if r.get("slug")
            and r.get("status") in ("confirmed", "proposed")}


def by_name(r: dict, reading: dict, hen3: int) -> tuple[str, dict]:
    """(the class of a row read by name, {column: new} it moves). Only a
    `confirmed` reading writes; only where its date lies in the year its
    page prints and in Henry III's reign; only where the corpus still holds
    the date the row was read with (or the reading's)."""
    if reading["status"] != "confirmed":
        return READ_PROPOSED, {}
    date = reading["date"]
    regnal = reading["regnal_year"]
    if (not _a_day(date) or date[:4] != reading["page_year"]
            or date < ACCESSION or reading["grade"] not in _GRADES
            or not regnal.isdigit()
            or reigns.regnal_of_day(REIGN, date) != int(regnal)):
        return READ_OTHER, {}
    if r["entry_date"] not in (reading["held"], date):
        return READ_MOVED, {}
    want = {"entry_date": date, "year": int(date[:4]), "monarch_id": hen3,
            "regnal_year": int(reading["regnal_year"]),
            "date_confidence": reading["grade"]}
    # An optional `raw`: "-" clears a date text that is not the row's own (an
    # editors' footnote quoting a struck reading), as the parser's carries
    # hold none; any other text is written; blank leaves it.
    raw = reading.get("raw", "")
    if raw:
        want["raw_date_text"] = "" if raw == "-" else raw
    want = {k: v for k, v in want.items()
            if ((r[k] or "") if k == "raw_date_text" else r[k]) != v}
    return (READ_WHY if want else READ_AGREES), want

# A line of the margin holding only a year of grace ("1217."), or the year
# beside a membrane note ("1216. [m. 15d.]").
_YEAR_MARK = re.compile(r"^\W{0,2}(1[12]\d\d)\W{0,3}$")
# Any word that is a year of grace, wherever Tesseract set it: the review of
# 2026-12-10 found 16 margin years in sirgoog's cache grouped with body words,
# which `_YEAR_MARK` reads as no mark. Only a refusal reads these.
_YEAR_WORD = re.compile(r"^\W{0,3}(1[12]\d\d)\W{0,4}$")


def read_scan(ident: str, cache: str) -> dict | None:
    """A scan's cached reading: its stream (`latinday.stream_of`), each
    stream word's (leaf, top), and the years of grace each leaf prints as
    {leaf: [(top, year)]}. None where the cache holds no leaf of it. Reads;
    never writes or fetches (`ocr_tesseract.cached_pages`)."""
    pages = ocr_tesseract.cached_pages(ident, cache, tops=True)
    if not pages:
        return None
    stream = latinday.stream_of(
        (leaf, [w[1] for line in lines for w in line])
        for lines, _, leaf in pages)
    tops, marks = [], collections.defaultdict(list)
    years = collections.defaultdict(list)
    for lines, _, leaf in pages:
        for line in lines:
            for w in line:
                y = _YEAR_WORD.match(w[1])
                if y:
                    years[leaf].append((w[3], int(y.group(1))))
            m = _YEAR_MARK.match(line[0][1]) if line else None
            if m and not any(len(re.sub(r"[^A-Za-z]", "", w[1])) > 2
                             for w in line[1:]):
                marks[leaf].append((min(w[3] for w in line),
                                    int(m.group(1))))
            for w in line:
                if len(re.sub(r"[^a-z]", "", w[1].lower())) >= 2:
                    tops.append((leaf, w[3]))
    if len(tops) != len(stream[0]):
        raise RuntimeError(f"{ident}: {len(tops)} word positions for"
                           f" {len(stream[0])} stream words")
    return {"stream": stream, "tops": tops, "marks": dict(marks),
            "years": dict(years)}


def printed_year(scan: dict, text: str) -> tuple[int | None, int, bool]:
    """(the year printed over the writ's first placed line in this scan, or
    None; the non-overlapping runs placing it; whether another year is
    printed between that year and the writ's last placed word). A
    placement resting on fewer than `latinday.WEAK_RUNS` runs is no
    placement."""
    runs = latinday.independent_runs(text, scan["stream"])
    b = latinday.place(text, scan["stream"]) if runs >= latinday.WEAK_RUNS \
        else None
    if b is None:
        return None, runs, False
    leaf, top = scan["tops"][b[0]]
    end = scan["tops"][min(b[1], len(scan["tops"])) - 1]
    here = [(t, y) for t, y in sorted(scan["marks"].get(leaf, ()))
            if t <= top + MARK_SLACK]
    if here:
        at, year = (leaf, here[-1][0]), here[-1][1]
    else:
        at = year = None
        for lf in range(leaf - 1, leaf - 1 - BACK, -1):
            if scan["marks"].get(lf):
                t, year = sorted(scan["marks"][lf])[-1]
                at = (lf, t)
                break
    if year is None:
        return None, runs, False
    other = any(y != year
                for lf in range(at[0], end[0] + 1)
                for t, y in scan.get("years", {}).get(lf, ())
                if (lf, t) > at and (lf, t) <= end)
    return year, runs, other


def witness(text: str, scans: dict) -> tuple[str | None, int | None]:
    """(a refusal or None, the one year every strong placement prints)."""
    strong = []
    for scan in scans.values():
        if scan is None:
            continue
        y, runs, other = printed_year(scan, text)
        if runs >= latinday.WEAK_RUNS:
            if other:
                return INSIDE_YEAR, None
            strong.append(y)
    if not strong:
        return UNPLACED, None
    read = {y for y in strong if y is not None}
    if not read:
        return NO_HEAD, None
    if len(read) > 1:
        return TWO_YEARS, None
    return None, read.pop()


def own_regnal(text: str) -> tuple[int | None, bool]:
    """(the regnal year `read_entry` reads from the writ's first "anno
    regni", whether that "anno regni" stands before its own clause)."""
    rm = parse_latin.REGNAL_RE.search(text)
    if not rm:
        return None, False
    word = rm.group(1).lower()
    got = parse_latin.ORDINALS.get(word) or parse_latin.roman(word)
    openers = list(parse_latin.TESTE_RE.finditer(text))
    return got, bool(openers) and rm.start() < openers[-1].start()


def _rows(conn: sqlite3.Connection) -> dict:
    """{volume_id: [row]} of the book's two scans, in printed order."""
    st = stated_regnal_sql(conn, "e")
    out: dict = collections.defaultdict(list)
    for ident in BOOK:
        for r in conn.execute(
                "SELECT e.id, e.slug, e.volume_id, e.entry_order,"
                " e.entry_text, e.entry_date, e.year, e.month,"
                " e.raw_date_text, e.date_confidence, e.regnal_year,"
                f" {st} AS stated, e.monarch_id"
                " FROM entries e JOIN volumes v ON v.id = e.volume_id"
                " WHERE v.volume_code LIKE ? AND e.entry_order IS NOT NULL"
                " ORDER BY e.entry_order", (f"%/ia_{ident}",)):
            out[r["volume_id"]].append(dict(r, ident=ident))
    return out


def _monarch(conn: sqlite3.Connection) -> int:
    got = conn.execute("SELECT id FROM monarchs WHERE short_code = ?",
                       (REIGN,)).fetchone()
    if got is None:
        raise RuntimeError(f"no {REIGN} in monarchs")
    return got[0]


def judge(r: dict, scans: dict, above: str | None) -> tuple[str, int | None]:
    """(the row's class or refusal, its new regnal year where it moves).
    `above` is the class of the writ directly above it in its volume."""
    text = " ".join((r["entry_text"] or "").split())
    why, y = witness(text, scans)
    if why:
        return why, None
    if y == r["year"]:
        return AGREES, None
    if y != YEAR:
        return HEAD_OTHER, None
    clause = latinday.clause_regnal(text)
    day = int(r["entry_date"][8:10])
    if r["year"] == EARLY:
        if day > ANNIVERSARY_DAY:
            return NOT_TURNOVER, None
        if clause not in (None, 1):
            return CLAUSE_OTHER, None
        if r["stated"] != 1:
            return OTHER_REGNAL, None
        return (ANNIVERSARY_WHY if day == ANNIVERSARY_DAY else EARLY_WHY), 1
    if r["stated"] != 2 or day >= ANNIVERSARY_DAY or clause not in (None, 1):
        return (CLAUSE_OTHER if clause not in (None, 1) else OTHER_REGNAL), None
    read, in_body = own_regnal(text)
    if clause == 1 or (read == 2 and in_body):
        return BODY_WHY, 1
    if read is None and above in (BODY_WHY, CARRY_WHY):
        return CARRY_WHY, 1
    return CARRIED_TWO, None


def _bracket(rows: dict, moved: dict, fixed: dict | None = None) -> set:
    """The slugs of `moved` ({slug: (row, new ISO date, dated by its own
    clause)}) the writs either side do not frame, asked once every row is
    re-dated and again, without the refused, until nothing more is refused.
    `fixed` ({slug: (ISO date, dated)}) are rows read by name: neighbours at
    the reading's date, never refused."""
    fixed = fixed or {}
    refused: set = set()
    while True:
        near = {}
        for vid, rs in rows.items():
            orders, days = [], []
            for r in rs:
                m = moved.get(r["slug"])
                f = fixed.get(r["slug"])
                if f is not None:
                    if f[1]:
                        orders.append(r["entry_order"])
                        days.append(latinday._days(f[0]))
                elif m and r["slug"] not in refused:
                    if m[2]:
                        orders.append(r["entry_order"])
                        days.append(latinday._days(m[1]))
                elif (r["date_confidence"] == "inferred" and r["entry_date"]
                      and (r["raw_date_text"] or "").strip()
                      and r["slug"] not in moved):
                    orders.append(r["entry_order"])
                    days.append(latinday._days(r["entry_date"]))
            near[vid] = (orders, days)
        more = set()
        for slug, (r, iso, _) in moved.items():
            if slug in refused:
                continue
            sides = latinday.either_side(near[r["volume_id"]],
                                         r["entry_order"])
            if sides is None or not latinday.fits(sides, latinday._days(iso)):
                more.add(slug)
        if not more:
            return refused
        refused |= more


def survey(conn: sqlite3.Connection, cache: str = CACHE,
           scans: dict | None = None, seen: str | None = None) -> dict:
    """-> {"cells", "classes", "left": {slug: refusal}, "slugs", "seen"
    (October rows judged by the page), "read" (rows read by name, `seen`
    the readings ledger, default `SEEN`), "scans": idents read}. Reads
    only."""
    scans = scans if scans is not None else {
        ident: read_scan(ident, cache) for ident in BOOK}
    hen3 = _monarch(conn)
    rows = _rows(conn)
    classes: collections.Counter = collections.Counter()
    left: dict = {}
    moved: dict = {}
    why_of: dict = {}
    readings = read_seen(seen)
    named: dict = {}     # slug -> (row, {column: new}) read by name
    fixed: dict = {}     # slug -> (ISO date, dated) for the bracket
    asked = read = 0
    named_rows = set()
    for vid, rs in rows.items():
        above = None
        for r in rs:
            reading = readings.get(r["slug"])
            if reading is not None and r["entry_date"]:
                read += 1
                named_rows.add(r["slug"])
                cls, want = by_name(r, reading, hen3)
                above = cls
                classes[cls] += 1
                if cls in (READ_WHY, READ_AGREES):
                    raw = want.get("raw_date_text", r["raw_date_text"])
                    fixed[r["slug"]] = (
                        reading["date"], reading["grade"] == "inferred"
                        and bool((raw or "").strip()))
                    if want:
                        named[r["slug"]] = (r, want)
                else:
                    left[r["slug"]] = cls
                continue
            if not (r["month"] == OCTOBER and r["year"] in (EARLY, LATE)
                    and r["entry_date"]):
                above = None
                continue
            asked += 1
            cls, regnal = judge(r, scans, above)
            above = cls
            classes[cls] += 1
            if cls not in MOVES:
                if cls != AGREES:
                    left[r["slug"]] = cls
                continue
            iso = f"{YEAR}{r['entry_date'][4:]}"
            own = bool((r["raw_date_text"] or "").strip())
            dated = own and (cls != CARRY_WHY or r["date_confidence"]
                             == "inferred")
            moved[r["slug"]] = (r, iso, dated)
            why_of[r["slug"]] = (cls, regnal)
    for slug in _bracket(rows, moved, fixed):
        cls, _ = why_of.pop(slug)
        classes[cls] -= 1
        classes[BRACKET] += 1
        left[slug] = BRACKET
        moved.pop(slug)
    cells = []
    for slug, (r, iso, _) in moved.items():
        cls, regnal = why_of[slug]
        want = {"entry_date": iso, "year": YEAR}
        if r["monarch_id"] != hen3:
            want["monarch_id"] = hen3
        if regnal is not None and r["regnal_year"] != regnal:
            want["regnal_year"] = regnal
        if (cls == EARLY_WHY and (r["raw_date_text"] or "").strip()
                and r["date_confidence"] != "inferred"):
            want["date_confidence"] = "inferred"
        for col, new in want.items():
            cells.append(dict(refile._row("entries", r["id"], slug, col,
                                          r[col], new, cls),
                              proposed_by=PROPOSER))
    for slug, (r, want) in named.items():
        for col, new in want.items():
            cells.append(dict(refile._row("entries", r["id"], slug, col,
                                          r[col], new, READ_WHY),
                              proposed_by=PROPOSER))
    return {"cells": cells, "classes": classes, "left": left,
            "slugs": sorted(set(moved) | set(named)), "seen": asked,
            "read": read, "unread": sorted(set(readings) - named_rows),
            "scans": sorted(i for i, s in scans.items() if s)}


def apply(conn: sqlite3.Connection, got: dict, path: str | None = None,
          write: bool = True) -> int:
    """Write the cells, every original on disk first (`write=False` saves
    the originals and stops)."""
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo=UNDO, write=write, owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    return refile.entries_held(conn, path or LEDGER)


COMPANIONS = """
Dates, years, kings and regnal years moved. Run these next, in this order:

    python3 -m etl.refile <db>                  # report: must refile 0
    python3 -m etl.latinday <db>                # report: the bracket the
                                                # writs either side give the
                                                # undated now; read each on
                                                # its scan before --apply
    python3 -m etl.sequence <db>                # a REPORT only, never a bare
                                                # --apply: compare its to-mark
                                                # set with the set before
    python3 -m etl.precompute <db> --only facets
    python3 -m etl.personconflation <db> --lives-only
  and etl.db.recount_stored_totals + stamp_corpus.
"""


def report(got: dict) -> None:
    print(f"  October rows of the book held in {EARLY} or {LATE}, judged by"
          f" the page: {got['seen']:,} (scans read:"
          f" {', '.join(got['scans'])}); rows read by name:"
          f" {got.get('read', 0):,}")
    for slug in got.get("unread", ()):
        print(f"    unread  {slug}  a reading of no dated row of the book")
    for cls, n in got["classes"].most_common():
        if n:
            print(f"    {n:5,}  {cls}")
    for slug, why in sorted(got["left"].items()):
        print(f"    left  {slug}  {why}")
    print(f"  {len(got['slugs']):,} entries, {len(got['cells']):,} cells")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.latinturnover",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass"
                               " writes with --apply)")
    ap.add_argument("--cache", default=CACHE,
                    help="the Tesseract cache the pages are read from (read,"
                         " never written)")
    ap.add_argument("--apply", action="store_true",
                    help="write the dates (ledger first)")
    ap.add_argument("--write-ledger", action="store_true",
                    help="save the proposals and their originals; the corpus"
                         " is not written")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=None,
                    help=f"the cell ledger (default {LEDGER})")
    ap.add_argument("--seen", default=SEEN,
                    help="the rows read on their scans and dated by name"
                         f" (default {SEEN}; read, never written)")
    args = ap.parse_args(argv)
    if sum((args.apply, args.revert, args.write_ledger)) > 1:
        print("etl.latinturnover: --apply, --write-ledger and --revert are"
              " one at a time; nothing done", file=sys.stderr)
        return 2
    path = args.ledger or LEDGER
    if args.revert:
        if not os.path.exists(path):
            print(f"etl.latinturnover: no ledger at {path}: nothing to put"
                  " back", file=sys.stderr)
            return 2
        conn = connect(args.db)
        n, skipped = revert(conn, path)
        print(f"  {n:,} originals put back from {path}")
        for line in skipped:
            print(f"    left alone  {line}")
        return 0 if n and not skipped else 1
    scans = {ident: read_scan(ident, args.cache) for ident in BOOK}
    if not any(scans.values()):
        print(f"etl.latinturnover: no page of {' or '.join(BOOK)} in a"
              f" Tesseract cache at {args.cache}, so no year printed over a"
              f" writ can be read. Pass --cache <the main checkout's"
              f" data/aalt/tess_cache>. Nothing was read or written.",
              file=sys.stderr)
        return 2
    conn = connect(args.db, readonly=not args.apply)
    try:
        got = survey(conn, args.cache, scans, seen=args.seen)
    except RuntimeError as exc:
        print(f"etl.latinturnover: {exc}", file=sys.stderr)
        return 2
    report(got)
    if not (args.apply or args.write_ledger):
        return 0
    try:
        n = apply(conn, got, path, write=args.apply)
    except (RuntimeError, ValueError) as exc:
        print(f"etl.latinturnover: {exc}", file=sys.stderr)
        return 1
    if not args.apply:
        print(f"\n  ledger: every original of {len(got['slugs']):,} entries"
              f" at {path}; nothing written")
        return 0
    h = held(conn, path)
    print(f"\n  wrote {n:,} cells; the ledger settles {h['entries']:,}"
          f" entries and this corpus holds {len(h['written']):,} as written")
    if h["unwritten"] or h["drifted"]:
        print(f"etl.latinturnover: NOT reached: {len(h['unwritten'])} still"
              f" hold their old cells, {len(h['drifted'])} a third value",
              file=sys.stderr)
        return 1
    if n:
        print(COMPANIONS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
