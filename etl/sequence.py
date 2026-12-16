"""Printed order as evidence about dates.

A calendar volume runs forward in time. When one entry's date jumps far away
from the entries either side of it, and those neighbours agree with each
other, the odd one out is almost always a misreading rather than a clerk
revisiting old business: a garbled margin, or a date carried over from another
page when this page's own margin could not be read.

We do not repair the date, because the evidence does not say what it should
have been. We mark it *uncertain*, so the site stops presenting a probably
wrong date as a fact. The reader still sees what was printed, and the review
queue gains a well-founded entry.

IT WATCHED ONE DIRECTION, AND TRUSTED ITSELF TOO FAR

`_days(a, b)` returns b - a, so the original `back > BREAK_DAYS` was true only
where the entry sat EARLIER than both neighbours: a date that leapt FORWARD
was never tested. That is now tested too, on the SIZE of the jump rather than
its direction.

But making it symmetric alone would have made a bad rule worse, because a
jump is weak evidence on its own. A regnal year runs from the accession
anniversary and straddles the calendar year, and within one the printed order
follows the roll, not the clock — so "15 May, 22 Henry VII" sitting beside
"27 October, 22 Henry VII" is six months out of order and entirely correct.
Asked how the flagged entries stand against their NEIGHBOURS' regnal year:

                     same regnal year   differs   no regnal year
        backward             5,164          145        1,718
        forward              3,293           98        1,153

The pass was withdrawing 8,457 correct dates to catch 243 suspect ones. So
the jump now only counts where the regnal year does not vouch for it, and
`_same_regnal_year_as_neighbours` is the guard.

What survives is real. `xliij` read for `xiiij` put a Close Roll writ in 1259
that names Brian de Insula, dead since 1234; its neighbours all read regnal
14. Because it was the only Close Roll entry the corpus dated to 1259, the
coverage page drew a band there — the gap list reads "1252 to 1258 · 1260 to
1271", a one-year island in a twenty-year hole. A misread numeral bought a
year of coverage.

WHEN THE NEIGHBOURS ARE THEMSELVES UNDATED

The date test needs two dated neighbours, and a broken running head takes its
neighbours down with it — the entry after the 1259 one inherited the same bad
regnal year and lost its date entirely. `contradicted_by_head` covers that
case from the other side, comparing regnal years across a window rather than
dates across two rows. It runs second, and
catches the entries whose neighbours lost their dates to the same bad head.

MARKED BY NAME, WITH THE ORIGINALS ON RECORD

A bare `--apply` marks the whole set and records nothing; a rebuild runs it
that way. Once the set is a few rows a later pass left behind, that is not
good enough: from 18 November it was the 1242 campaign's four acts of CPR
1232-47, and every pass since left `--apply` a report because one of them,
`patent-ia_patentrollsreig01lytegoog-03424`, was believed written right
among neighbours still a year late. Read on the scan (leaf 342, page 320,
which prints `1242.` and no other year), it is wrong too, by its day: the
row holds the memorandum of Peter le Leche's grant (under `Sept. 2.`) and
the bond to Richard of Cornwall (beside `Sept. 3.`, the bold 3 read as 8),
and its `Sept. 5` is printed beside the bond to the abbot of Maillezais,
further down the page. So `--only SLUG` marks exactly the rows a reading has
proved wrong, each of which the pass must find, and `etl.refile.write_cells`
records every original before the write (`--revert` puts them back).

    python3 -m etl.sequence data/rolls.db          # report only, by name
    python3 -m etl.sequence data/rolls.db --apply  # downgrade confidence
    python3 -m etl.sequence data/rolls.db --apply --only SLUG --because WHY
    python3 -m etl.sequence data/rolls.db --apply --only SLUG --read-on-scan \
        --because WHAT-THE-SCAN-PRINTS   # a day the scan refutes, in sequence
    python3 -m etl.sequence data/rolls.db --revert # the --only marks back
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from collections import Counter

from etl import jdate, refile
from etl.aalt.parse_djvu import _IPM_DATE_RE
from etl.aalt.reigns import reign_named, reign_year_exact
from etl.dates import month_number
from etl.db import connect as db_connect
from etl.regnalfromdate import stated_regnal_sql

# A gap this size is beyond ordinary clerical re-ordering.
BREAK_DAYS = 45

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The marks `--only` makes, one row per cell, every original on disk first.
LEDGER = os.path.join(ROOT, "data", "aalt", "sequence_marks.csv")
PROPOSER = "etl.sequence"
UNDO = "python3 -m etl.sequence <db> --revert"
WITHDRAWN = "no longer proposed: this run did not name it"
# The report names the set by slug up to here, and says how many it left out.
NAMED_IN_REPORT = 50


def _days(a: str, b: str) -> int:
    """Rough day distance between two ISO dates; calendar-exactness is not
    needed to tell a two-day reshuffle from a two-year jump."""
    try:
        ya, ma, da = int(a[:4]), int(a[5:7]), int(a[8:10])
        yb, mb, db = int(b[:4]), int(b[5:7]), int(b[8:10])
    except (ValueError, IndexError):
        return 0
    return (yb - ya) * 365 + (mb - ma) * 30 + (db - da)


def _same_regnal_year_as_neighbours(prev, cur, nxt, days=()) -> bool:
    """Is this entry in the same regnal year as the entries either side?

    If it is, a date that jumps is not evidence of anything. A regnal year
    runs from the accession anniversary, so it straddles the calendar year,
    and WITHIN one the printed order follows the roll rather than the clock.
    "15 May, 22 Henry VII" beside "27 October, 22 Henry VII" is six months
    apart and both are right: Henry acceded in August.

    This is the guard the rule never had, and without it the pass was wrong
    far more often than it was right. Of the entries the jump test finds:

                     same regnal year   differs   no regnal year
        backward             5,164          145        1,718
        forward              3,293           98        1,153

    8,457 correct dates were being marked uncertain to catch 243 suspect
    ones. Note this compares the entry's regnal year to its NEIGHBOURS', not
    to its own date: the date's year is usually DERIVED from the regnal year,
    so asking whether they agree asks the same thing twice and always says
    yes. The neighbours are the independent witness.

    `days` is the days the record's own proceedings print
    (`proceedings_days`). An inquisition dated by its writ and printed among
    its return's year prints both, and either vouches for it: `Writ 10
    February, 14 Henry VII ; proof of age, 28 October, 15 Henry VII` sits
    beside records of 15 and is right (`_returned_the_next_year`)."""
    cr, pr, nr = cur["regnal_year"], prev["regnal_year"], nxt["regnal_year"]
    if cr is None or pr != nr:
        return False
    return cr == pr or _returned_the_next_year(cur, pr, days)


# An inquisition post mortem is dated by its writ
# (`etl.aalt.parse_djvu._parse_pages_ipm`) and printed among the records of
# the year its inquisition, proof of age or assignment of dower came back, so
# a writ of one regnal year can sit among the next year's records, rightly.
# Only this series: Inquisitions Miscellaneous has its own reader, which
# dates a record by its inquisition where the commission's day is another.
TWO_DATED_SERIES = ("ipm",)

# The proceedings a record prints a day for: its writ, its inquisition as the
# OCRs print the word (`etl.writdate` refuses the same words as the writ's),
# a proof of age, an assignment of dower.
_PROCEEDING_RE = re.compile(
    r"\bWrit\b|\b(?:[IJl1]n[qgt]j?\.|[Ii]nquisition|[Pp]roof|[Aa]ssignment)")
# A proceeding's day stands just after its word: "proof of age, 28 October",
# "Assignment of dower (as under) 1 September", 20 characters on.
PROCEEDING_REACH = 40
# Between the word and the day, a digit is another day's, and a death or a
# birth is the finding's: "inquisition wanting. He died 28 October".
_NOT_THE_PROCEEDINGS_RE = re.compile(r"\d|\b(?:died|death|born|baptized)\b",
                                     re.I)


def _names_the_king(m, king: str) -> bool:
    """Does a date's own king read as `king`? A numeral the OCR kept must
    name him: `reign_named`'s fallback would hand "15 Henry VIII" to Henry
    VII, its ordinals stopping at vii. A numeral it lost (`Henry VJI` reads
    as "Henry") is the record's king where the house is his, as the parser
    takes it."""
    roman = m.group(5)
    return reign_named(m.group(4), roman, None if roman else king) == king


def proceedings_days(text: str | None,
                     king: str | None) -> list[tuple[int, str | None]]:
    """(regnal year, ISO day) for each day of `king` a record's own
    proceedings print: its writ's, its inquisition's, its proof of age's, its
    assignment of dower's. Never a death's, a birth's or another king's. The
    day is None where it is no day of that regnal year."""
    out: list[tuple[int, str | None]] = []
    if not text or not king:
        return out
    for m in _IPM_DATE_RE.finditer(text):
        if not _names_the_king(m, king):
            continue
        before = text[max(0, m.start() - PROCEEDING_REACH):m.start()]
        words = list(_PROCEEDING_RE.finditer(before))
        if not words or _NOT_THE_PROCEEDINGS_RE.search(
                before[words[-1].end():]):
            continue
        regnal, month, day = (int(m.group(3)), month_number(m.group(2)),
                              int(m.group(1)))
        year = reign_year_exact(king, regnal, month, day)
        real = bool(year and month and jdate.is_valid(year, month, day))
        out.append((regnal, jdate.iso(year, month, day) if real else None))
    return out


# A return comes back after its writ and within a year of it: the writ of 17
# June, 17 Henry VII, the dower assigned 1 September, 18 Henry VII. Of the 45
# rows a rule without this stopped finding on 18 November, the 29 that meet
# it are writs a few months before a regnal anniversary; 8 print a second
# year before the writ or three to eight years after it, the first year
# misread (`8 Edw. I` and `3 Edw. I` on one record); 8 print a later year's
# day more than a year on, which the page cannot tell from a misread writ.
RETURN_WITHIN_DAYS = 366


def _returned_the_next_year(cur, theirs: int, days) -> bool:
    """Is `cur` a writ whose return its neighbours' regnal year holds? The
    record must print its own regnal year, and a proceeding's day in
    `theirs` after its own date and within a year of it."""
    if cur["regnal_year"] not in {r for r, _ in days}:
        return False
    for regnal, day in days:
        if regnal != theirs or not day:
            continue
        try:
            later = jdate.diff_days(day, cur["entry_date"])
        except (ValueError, TypeError):
            continue
        if 0 < later <= RETURN_WITHIN_DAYS:
            return True
    return False


def _proceedings_days(conn: sqlite3.Connection):
    """row -> the days its own proceedings print, read only for a record of
    `TWO_DATED_SERIES`; nothing where the corpus holds no text or kings to
    ask."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
    try:
        vols = {r[0] for r in conn.execute(
            "SELECT v.id FROM volumes v JOIN roll_types r"
            "    ON r.id = v.roll_type_id"
            f" WHERE r.code IN ({','.join('?' * len(TWO_DATED_SERIES))})",
            TWO_DATED_SERIES)}
        kings = {r[0]: r[1] for r in conn.execute(
            "SELECT id, short_code FROM monarchs")}
    except sqlite3.OperationalError:
        vols = set()
    if not vols or not {"entry_text", "monarch_id"} <= cols:
        return lambda row: []

    def days_of(row) -> list:
        if row["volume_id"] not in vols:
            return []
        got = conn.execute("SELECT monarch_id, entry_text FROM entries"
                           " WHERE id = ?", (row["id"],)).fetchone()
        return proceedings_days(got[1], kings.get(got[0])) if got else []
    return days_of

def out_of_sequence(conn: sqlite3.Connection) -> list[dict]:
    """Entries whose date contradicts the printed order around them.

    The test is deliberately strict: the entry must sit far off BOTH
    neighbours while those neighbours sit close to each other. A genuine
    re-entry of older business usually starts a run, and a page whose whole
    date is wrong moves its neighbours with it; neither trips this."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, volume_id, entry_order, entry_date, date_confidence,"
        f"       {stated_regnal_sql(conn, None)} AS regnal_year"
        " FROM entries WHERE entry_date IS NOT NULL"
        " ORDER BY volume_id, entry_order, id").fetchall()
    days_of = _proceedings_days(conn)
    out = []
    for i in range(1, len(rows) - 1):
        prev, cur, nxt = rows[i - 1], rows[i], rows[i + 1]
        if not (prev["volume_id"] == cur["volume_id"] == nxt["volume_id"]):
            continue
        # Magnitude, not direction. A date is the odd one out whether it fell
        # behind its neighbours or ran ahead of them, and testing only the
        # first left 4,565 forward leaps unexamined.
        back = abs(_days(cur["entry_date"], prev["entry_date"]))
        fwd = abs(_days(cur["entry_date"], nxt["entry_date"]))
        span = abs(_days(prev["entry_date"], nxt["entry_date"]))
        if not (back > BREAK_DAYS and fwd > BREAK_DAYS and span <= BREAK_DAYS):
            continue
        if _same_regnal_year_as_neighbours(prev, cur, nxt, days_of(cur)):
            continue
        out.append({"id": cur["id"], "date": cur["entry_date"],
                    "before": prev["entry_date"], "after": nxt["entry_date"],
                    "confidence": cur["date_confidence"]})
    return out


# Entries either side making up "the running head around this one". A printed
# page carries six to twelve entries, so this reaches about one page each way:
# a window wide enough to cross two page turns would find disagreement
# everywhere and mean nothing.
HEAD_WINDOW = 6
# Below this many neighbours the window sits too near the end of a volume for
# "they all agree" to be worth anything.
MIN_NEIGHBOURS = 4
# The regnal year turns over on the accession anniversary, which falls
# mid-page, so neighbours differing by exactly one are the calendar working
# correctly and 237 entries do it. Asked how far the disagreements run, the
# corpus splits there: 237 at one, then 145 spread from two to twenty-nine.
MIN_REGNAL_GAP = 2


def contradicted_by_head(conn: sqlite3.Connection) -> list[dict]:
    """Entries whose regnal year disagrees with a unanimous running head.

    The second signal, for the entries `out_of_sequence` cannot reach: it
    needs two DATED neighbours, and a broken head takes its neighbours' dates
    down with it.

    The head is only allowed to speak where it speaks with one voice. A single
    dissenter among the neighbours is tolerated, because a misread head takes
    the entry after it too; two or more and this stays silent, since a genuine
    change of regnal year mid-volume must not be read as an error in every
    entry that follows."""
    conn.row_factory = sqlite3.Row
    stated = stated_regnal_sql(conn, None)   # never a year counted from the date
    rows = conn.execute(
        f"SELECT id, volume_id, entry_order, {stated} AS regnal_year, year,"
        "       date_confidence"
        f"  FROM entries WHERE {stated} IS NOT NULL"
        " ORDER BY volume_id, entry_order, id").fetchall()

    by_vol: dict = {}
    for r in rows:
        by_vol.setdefault(r["volume_id"], []).append(r)

    out = []
    for seq in by_vol.values():
        for i, cur in enumerate(seq):
            lo, hi = max(0, i - HEAD_WINDOW), min(len(seq), i + HEAD_WINDOW + 1)
            neigh = [seq[j]["regnal_year"] for j in range(lo, hi) if j != i]
            if len(neigh) < MIN_NEIGHBOURS:
                continue
            head, n_head = Counter(neigh).most_common(1)[0]
            if (n_head < len(neigh) - 1
                    or abs(cur["regnal_year"] - head) < MIN_REGNAL_GAP):
                continue
            head_years = [seq[j]["year"] for j in range(lo, hi)
                          if seq[j]["regnal_year"] == head and seq[j]["year"]]
            # Only where believing the entry over the head actually MOVED it.
            # A bad numeral beside a year the head supplied anyway is already
            # right, and 8,703 entries are in exactly that state; withdrawing
            # their dates would lose a reading to punish a field nobody dates
            # by.
            if not head_years or cur["year"] == head_years[0] or not cur["year"]:
                continue
            out.append({"id": cur["id"], "regnal": cur["regnal_year"],
                        "head": head, "year": cur["year"],
                        "head_year": head_years[0],
                        "confidence": cur["date_confidence"]})
    return out


def phantom_years(conn: sqlite3.Connection) -> list[tuple]:
    """(series, year) held ONLY by entries this pass contradicts; -> sorted.

    The reader-facing fault, and the reason any of this matters. A year band
    on the coverage page says entries exist for that year, and `web.coverage`
    counts only dates better than uncertain — so a year held solely by entries
    whose own page contradicts them is the site promising a year it cannot
    show. On a corpus this pass has run over there should be none."""
    suspect = {b["id"] for b in out_of_sequence(conn)
               if b["confidence"] != "uncertain"}
    suspect |= {b["id"] for b in contradicted_by_head(conn)
                if b["confidence"] != "uncertain"}
    if not suspect:
        return []
    counted, held = Counter(), {}
    for eid, series, year in conn.execute(
        "SELECT e.id, r.code, e.year FROM entries e"
        "  JOIN volumes v ON v.id = e.volume_id"
        "  JOIN roll_types r ON r.id = v.roll_type_id"
        " WHERE e.year IS NOT NULL"
        "   AND COALESCE(e.date_confidence, '') <> 'uncertain'"):
        held[(series, year)] = held.get((series, year), 0) + 1
        if eid in suspect:
            counted[(series, year)] += 1
    return sorted(k for k, n in counted.items() if held.get(k, 0) == n)


def to_mark(conn: sqlite3.Connection, counts: dict | None = None) -> list[dict]:
    """The entries the pass would mark uncertain, by name, in the order found.

    -> [{"id", "slug", "date", "confidence", "why"}]: every entry either
    detector finds that is not uncertain already, once. `why` says which
    detector found it and what it set the date against. A corpus with no
    slug column names an entry by its id. `counts`, if given, is told how
    many entries the detectors found in all ("found")."""
    found: dict = {}
    for b in out_of_sequence(conn):
        found.setdefault(b["id"], dict(
            b, why=f"out of sequence: {b['date']} between {b['before']}"
                   f" and {b['after']}"))
    for b in contradicted_by_head(conn):
        found.setdefault(b["id"], dict(
            b, date=None, why=f"regnal year {b['regnal']} against a head of"
                              f" {b['head']}"))
    todo = [b for b in found.values() if b["confidence"] != "uncertain"]
    if counts is not None:
        counts["found"] = len(found)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
    for b in todo:
        got = conn.execute(
            f"SELECT {'slug' if 'slug' in cols else 'id'}, entry_date"
            " FROM entries WHERE id = ?", (b["id"],)).fetchone()
        b["slug"], b["date"] = str(got[0]), got[1]
    return todo


def _mark_ids(conn: sqlite3.Connection, ids) -> None:
    conn.executemany(
        "UPDATE entries SET date_confidence = 'uncertain' WHERE id = ?",
        [(i,) for i in ids])
    conn.commit()


def flag_out_of_sequence(conn: sqlite3.Connection, apply: bool = False,
                         quiet: bool = False) -> int:
    breaks = out_of_sequence(conn) + contradicted_by_head(conn)
    # Both detectors can find the same entry; it is one withdrawal.
    todo = list(dict.fromkeys(
        b["id"] for b in breaks if b["confidence"] != "uncertain"))
    if apply and todo:
        _mark_ids(conn, todo)
    if not quiet:
        verb = "marked uncertain" if apply else "would be marked uncertain"
        print(f"out-of-sequence dates: {len(breaks)} found, {len(todo)} {verb}",
              file=sys.stderr)
    return len(todo)


def _recorded(path: str | None) -> dict:
    """slug -> the ledger's live `date_confidence` row."""
    return {r["slug"]: r for r in refile.read_day_ledger(path or LEDGER)
            if r.get("status") != "withdrawn"
            and r.get("column") == "date_confidence"}


def marks_by_name(conn: sqlite3.Connection, slugs, because: str,
                  path: str | None = None, read: bool = False) -> dict:
    """The cells that mark exactly `slugs` uncertain, each original kept.

    -> {"cells": [...], "already": [slugs the corpus holds uncertain],
    "again": [slugs marked again from the ledger], "refused": [slugs
    neither]}. A named entry must be one the pass would mark: a name is a
    reading's verdict on the pass's finding, never a way round it. One
    already uncertain is named, not written, so a second run writes nothing.

    One the ledger already records, whose original the corpus holds again
    (a rebuild re-read it), is marked again with the ledger's reason,
    whether or not the pass still finds it: the reading proved the date
    wrong, and the pass stops finding `-03424` the day its neighbours on
    page 320 are dated, though its day stays another act's (the review of
    2026-11-19). Without this the gate's remedy could never clear it.

    `read` (`--read-on-scan`) marks a named entry the pass does NOT find,
    where the reading itself is the witness: a day the scan refutes, which
    no neighbour contradicts. CPR 1232-47's `-03425` is printed beside
    `Sept. 3.` and holds Sept. 8 (the bold 3 read as 8), and `-03254`
    beside `July 6. [rectius June 5.]`: the range pass re-dated both on
    2026-11-21, the year right and the day not, and neither is out of
    sequence. Its reason is `because` alone, opening `read on its scan:`,
    so no pass reads it as a finding of its own (`regnalturnover.
    _lifts_mark` lifts only an `out of sequence:` mark, and never one
    saying `read on its scan:`). A name the pass finds keeps its finding as
    the mark's first witness, the reading after it, and one the corpus does
    not hold, or holds with no confidence to put back, is refused."""
    found = {b["slug"]: b for b in to_mark(conn)}
    recorded = _recorded(path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
    key = "slug" if "slug" in cols else "id"
    out: dict = {"cells": [], "already": [], "again": [], "refused": [],
                 "read": []}
    for slug in dict.fromkeys(slugs):
        b = found.get(slug)
        held = conn.execute(
            f"SELECT date_confidence FROM entries WHERE {key} = ?",
            (slug,)).fetchall()
        now = refile._as_written(held[0][0]) if len(held) == 1 else None
        if now == "uncertain":
            out["already"].append(slug)
            continue
        r = recorded.get(slug)
        if r is not None and now == r["old"]:
            row = refile._row("entries", r["row_id"], slug, "date_confidence",
                              r["old"], "uncertain", r["why"])
            out["cells"].append(dict(row, proposed_by=PROPOSER))
            out["again"].append(slug)
            continue
        if b is None:
            if not read or len(held) != 1 or held[0][0] is None:
                out["refused"].append(slug)
                continue
            (row_id,) = conn.execute(
                f"SELECT id FROM entries WHERE {key} = ?", (slug,)).fetchone()
            row = refile._row("entries", row_id, slug, "date_confidence",
                              held[0][0], "uncertain",
                              f"read on its scan: {because}")
            out["cells"].append(dict(row, proposed_by=PROPOSER))
            out["read"].append(slug)
            continue
        row = refile._row("entries", b["id"], slug, "date_confidence",
                          b["confidence"], "uncertain",
                          f"{b['why']}; read on its scan: {because}" if read
                          else f"{b['why']}; {because}")
        out["cells"].append(dict(row, proposed_by=PROPOSER))
    return out


def apply_by_name(conn: sqlite3.Connection, got: dict,
                  path: str | None = None) -> int:
    """Write `marks_by_name`'s cells, every original on disk first.

    Every slug the ledger already holds is `keep`: a run names some rows,
    and a reverted mark it does not name is not one it has refused, so it is
    left `proposed` and the gate goes on asking for it (the review of
    2026-11-19: `--only s1` withdrew two reverted marks it never named)."""
    keep = frozenset(r["slug"] for r in refile.read_day_ledger(path or LEDGER))
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo=UNDO, keep=keep, owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    """Put back every mark `--only` made that the corpus still holds."""
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def report(todo: list[dict], found: int | None = None,
           limit: int = NAMED_IN_REPORT) -> None:
    """The set by name, so two runs can be compared row for row."""
    seen = f"{found:,} found, " if found is not None else ""
    print(f"  out of sequence or against their head: {seen}"
          f"{len(todo):,} to mark uncertain")
    for b in todo[:limit]:
        print(f"    {b['slug']}  {b['date']}  {b['why']}")
    if len(todo) > limit:
        print(f"    ... and {len(todo) - limit:,} more not named here")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.sequence",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (--apply and --revert"
                               " write it)")
    ap.add_argument("--apply", action="store_true",
                    help="mark the set uncertain (with --only, only those)")
    ap.add_argument("--only", action="append", default=[], metavar="SLUG",
                    help="mark only this entry, which the pass must find;"
                         " repeatable; every original recorded in --ledger")
    ap.add_argument("--because", metavar="WHY",
                    help="what proves the named entries wrong (required"
                         " with --only --apply)")
    ap.add_argument("--read-on-scan", action="store_true",
                    help="with --only: mark a named entry the pass does not"
                         " find, where a reading of its scan refutes its"
                         " day (--because says what the scan prints)")
    ap.add_argument("--revert", action="store_true",
                    help="put back every mark --only made")
    ap.add_argument("--ledger", default=None,
                    help=f"the --only marks' ledger (default {LEDGER})")
    args = ap.parse_args(argv)
    bad = ("--revert with --apply or --only" if args.revert and (
               args.apply or args.only) else
           "--because without --only" if args.because and not args.only else
           "--read-on-scan without --only" if args.read_on_scan
           and not args.only else
           "--only --apply without --because" if args.only and args.apply
           and not (args.because or "").strip() else
           "--ledger without --only or --revert" if args.ledger
           and not (args.only or args.revert) else None)
    if bad:
        print(f"  {bad}: nothing done", file=sys.stderr)
        return 2
    path = args.ledger or LEDGER
    if args.revert:
        if not os.path.exists(path):
            print(f"  nothing to revert: no ledger at {path}", file=sys.stderr)
            return 2
        conn = db_connect(args.db)
        try:
            n, left = revert(conn, path)
        except (RuntimeError, ValueError) as e:
            print(f"  {e}", file=sys.stderr)
            return 2
        print(f"  reverted {n:,} cells; {len(left):,} left by name")
        for line in left[:10]:
            print(f"    {line}")
        conn.close()
        return 0
    conn = db_connect(args.db, readonly=not args.apply)
    counts: dict = {}
    todo = to_mark(conn, counts)
    report(todo, counts["found"])
    if not args.only:
        if args.apply and todo:
            _mark_ids(conn, [b["id"] for b in todo])
        print(f"  {len(todo):,} {'marked' if args.apply else 'would be marked'}"
              " uncertain", file=sys.stderr)
        conn.close()
        return 0
    try:
        got = marks_by_name(conn, args.only, args.because or "", path,
                            read=args.read_on_scan)
    except ValueError as e:                  # a ledger line it cannot read
        print(f"  {e}", file=sys.stderr)
        return 2
    for slug in got["already"]:
        print(f"  already uncertain: {slug}")
    for slug in got["again"]:
        print(f"  marked again from the ledger: {slug}")
    for slug in got["read"]:
        print(f"  marked as read on its scan, which the pass does not find:"
              f" {slug}")
    if got["refused"]:
        print(f"  {len(got['refused'])} named entries the pass does not find"
              " to mark, so nothing was written:", file=sys.stderr)
        for slug in got["refused"]:
            print(f"    {slug}", file=sys.stderr)
        conn.close()
        return 2
    if not args.apply:
        print(f"  would mark {len(got['cells']):,} of them by name")
        conn.close()
        return 0
    try:
        n = apply_by_name(conn, got, path)
    except RuntimeError as e:                # a clash or a foreign ledger
        print(f"  {e}", file=sys.stderr)
        conn.close()
        return 2
    print(f"  marked {n:,} by name through {os.path.relpath(path, ROOT)}")
    counts = {}
    todo = to_mark(conn, counts)
    report(todo, counts["found"])
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
