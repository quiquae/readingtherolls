"""The 29 February the Julian calendar holds, dated where the parser refused it.

`etl.aalt.parse_djvu.real_date`, the calendar parser's one date builder,
tested a day with `datetime.date`, whose proleptic GREGORIAN calendar has no
29 February in 1300, 1400 or 1500. The calendars, and every other builder
here (`etl.jdate`), are Julian, and the Julian calendar held all three. So on
the served corpus of 2026-11-10 four entries the scans print beside `Feb. 29.`
were undated, though each kept its year, its month and its regnal year:

    close-ia_calendarofcloser04grea-01871      28 Edward I   1300  Greenwich
    fine-ia_calendaroffiner12greauoft-00201    1 Henry IV    1400  Westminster
    patent-ia_calendarpatentr16offigoog-02500  1 Henry IV    1400  Westminster
    patent-ia_calendarpatentr16offigoog-02501  1 Henry IV    1400  Westminster

Each margin token was read at confidence 95.7 to 96.5 and the crop of each
shows `Feb. 29.` printed; the acts on either side are dated 23 February and
1 March 1300, 23 February and 5 March 1400, and 26 February 1400 (the fourth
is the mandate in pursuance of the third, under the same margin). No entry of
the corpus held 29 February of 1300, 1400 or 1500 before this pass, dated or
not, so no reader of `entry_date` had met one; the two in `etl.collapsedday`
that parsed it with `datetime` now count Julian days.

`real_date` is Julian now, so a fresh parse dates these days itself. This
pass dates the rows already stored, as `flush` would have: the date is
`real_date(year, month, day)` of the row's own year and month and the day its
`raw_date_text` states, and only where the reign's arithmetic
(`etl.aalt.reigns.reign_year`) gives the stored year from the stored regnal
year, so the year is the parser's and not this pass's. A day both calendars
refuse (`Feb. 29` in 1325, a misread) is no business of this pass and stays
undated (decision 3). Two cells an entry, `entry_date` and `date_confidence`
(`uncertain` to `inferred`, what `flush` writes for a dated entry), every
original in `data/aalt/julian_leap_days.csv` through `etl.refile.write_cells`.

The second class, written the same day: 58 Iowa patent rows whose margin
day reads `80` or `81`, the bold 3 read as 8. `parse_djvu._repair_day`
repairs exactly this at parse time ("June 80." is June 30), but these rows
came through the Iowa reader, which does not call it, so they were stored
undated. A rule that repairs a digit is not a witness to the digit, so this
pass dates such a row only where its own page was looked at and printed 30
or 31: `data/aalt/margin_days_seen.csv`, one row per act, `confirmed` only
after the crop was read (59 located and cropped from the local page PDFs,
58 print the flat-topped 3; the 59th, in small type, still reads as an 8 at
400 dpi and stays `proposed`). Their cells go to a ledger of their own,
`data/aalt/repaired_margin_days.csv`. The 3 IPM rows of
`ipm/ia_cu31924011387838` (`81 Dec. 3 Edw`, day 31 of 3 Edward II, which
the margin pattern reads as 3 December) are `ROUTINE` and never written.

A stored margin day is not always the act's own. Of the 38 rows left
`UNSEEN` that day, 26 were refused once their pages were read by position
(the act's first line against the margin dates printed beside it): most
carry the LAST margin date their page read, printed beside another act,
while their own day is printed beside them (a Charter Roll grant of 1277
stored `May 80.` sits beside `June 30.`). So a page is read for the act's
own margin, and a row refused on its page is `rejected` in the same file,
`REFUSED` here and never `UNSEEN` again.

A day must also fall inside the years its volume states. Of the 96 days
this pass wrote on 2026-11-10, one did not: `patent-ia_iowa_e3v15-01444`
was dated 30 December 1366 in "Patent Rolls, Edward III (1370-1374)",
whose page prints `1372.` above `Dec. 30.`. Its stored year and regnal year
(40 for 46) are one misreading, so the reign test above agreed with itself.
It was put back by hand. Now a row the pass would date outside its
volume's years is `OUTSIDE` and named: the span its book prints
(`etl.printed_spans.spans_by_volume_code`, 15 volumes) where there is one,
else the span its title states (`title_years`). A volume that states no
years is counted (`unspanned`), not guessed.

    python3 -m etl.julianleap <db>            # report, read-only
    python3 -m etl.julianleap <db> --apply    # write (ledger first)
    python3 -m etl.julianleap <db> --revert   # put the originals back
"""
from __future__ import annotations

import argparse
import collections
import datetime
import os
import sqlite3
import sys

from etl import refile
import csv

from etl.aalt.parse_djvu import _MARGIN_DATE_RE, margin_month_day, real_date
from etl.aalt.reigns import reign_year
from etl.db import connect
from etl.printed_spans import spans_by_volume_code, title_years

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "julian_leap_days.csv")
DAYS_LEDGER = os.path.join(ROOT, "data", "aalt", "repaired_margin_days.csv")
SEEN = os.path.join(ROOT, "data", "aalt", "margin_days_seen.csv")
PROPOSER = "etl.julianleap"
WITHDRAWN = ("no longer proposed: the entry is dated, or no longer states a"
             " day the Julian calendar holds and the Gregorian refuses")
WRITTEN = "written: a day the Julian calendar holds, by the parser's builder"
NO_DAY = "left: its date text states no month and day"
BOTH_REFUSE = "left: a day neither calendar holds, a misread (decision 3)"
NO_YEAR = "left: no year, regnal year or reign to build the date from"
OTHER_YEAR = ("left: its regnal year gives another year than the one stored,"
              " so the year is not the parser's")
ROUTINE = "left: a day the Gregorian test holds too, not this pass's"
REPAIRED = ("written: a margin day 80 or 81, the bold 3 read as 8, whose own"
            " page prints 30 or 31 (margin_days_seen.csv)")
UNSEEN = ("left: a margin day the parser now repairs (80 to 30), whose page"
          " nobody has read")
REFUSED = ("left: a margin day read 80 or 81 whose page was read and prints"
           " another day beside the act, or the row is no act"
           " (margin_days_seen.csv, rejected)")
OUTSIDE = ("left: a day outside the years its volume states (the book's"
           " span, else its title's), so its year is in doubt")


def read_seen(path: str | None = None) -> frozenset:
    """The acts whose page was looked at and printed 30 or 31."""
    path = path or SEEN
    if not os.path.exists(path):
        return frozenset()
    with open(path, newline="", encoding="utf-8") as f:
        return frozenset(r["slug"] for r in csv.DictReader(f)
                         if r.get("status") == "confirmed"
                         and r.get("printed") in ("30", "31"))


def read_refused(path: str | None = None) -> frozenset:
    """The acts whose page was read and does not print 30 or 31 beside them."""
    path = path or SEEN
    if not os.path.exists(path):
        return frozenset()
    with open(path, newline="", encoding="utf-8") as f:
        return frozenset(r["slug"] for r in csv.DictReader(f)
                         if r.get("status") == "rejected")


def _day_as_read(raw: str | None) -> int | None:
    dm = _MARGIN_DATE_RE.search(raw or "")
    return int(dm.group(2)) if dm and dm.group(2).isdigit() else None


def gregorian_refuses(year: int, month: int, day: int) -> bool:
    """Whether `datetime.date`, the test `real_date` used, refuses the day."""
    try:
        datetime.date(year, month, day)
    except ValueError:
        return True
    return False


def _outside(span: tuple[int, int] | None, year: int) -> bool:
    return span is not None and not span[0] <= year <= span[1]


def judge(r, seen: frozenset = frozenset(),
          refused: frozenset = frozenset(),
          span: tuple[int, int] | None = None) -> tuple[str, str | None]:
    """-> (class, the date to write or None) for one undated row.

    `span` is the (first, last) years its volume states; a date it would
    write outside them is `OUTSIDE`."""
    md = margin_month_day(r["raw_date_text"])
    if md is None:
        return NO_DAY, None
    month, day = md
    if not (r["year"] and r["regnal_year"] and r["reign"]):
        return NO_YEAR, None
    iso = real_date(r["year"], month, day)
    if iso is None:
        return BOTH_REFUSE, None
    if reign_year(r["reign"], r["regnal_year"], month, day) != r["year"]:
        return OTHER_YEAR, None
    if gregorian_refuses(r["year"], month, day):
        return (OUTSIDE, None) if _outside(span, r["year"]) else (WRITTEN, iso)
    if _day_as_read(r["raw_date_text"]) not in (None, day):
        # `_repair_day` read 8x as 3x: a rule, so only a seen page dates it
        if r["slug"] in seen:
            if _outside(span, r["year"]):
                return OUTSIDE, None
            return REPAIRED, iso
        return (REFUSED, None) if r["slug"] in refused else (UNSEEN, None)
    return ROUTINE, None


def survey(conn: sqlite3.Connection, seen: frozenset | None = None,
           refused: frozenset | None = None,
           printed: dict | None = None) -> dict:
    """Every undated entry whose date text states a month and day, judged.

    -> {"seen", "classes": Counter, "cells", "slugs", "day_cells",
    "day_slugs", "outside", "unspanned"}: the Julian days' cells, and the
    repaired days' (their own ledger); the rows refused for falling outside
    their volume's years, and how many it would date in a volume that
    states none. `printed` is {volume_code: (first, last)} as
    `spans_by_volume_code` gives it, read from the tracked file when None.
    The rows with no date text at all are not read: there is no day for
    either calendar to test."""
    seen_slugs = read_seen() if seen is None else seen
    refused_slugs = read_refused() if refused is None else refused
    if printed is None:
        printed = spans_by_volume_code(
            [c for (c,) in conn.execute("SELECT volume_code FROM volumes")])
    classes: collections.Counter = collections.Counter()
    cells: list[dict] = []
    slugs: list[str] = []
    day_cells: list[dict] = []
    day_slugs: list[str] = []
    outside: list[str] = []
    unspanned = 0
    seen = 0
    for r in conn.execute(
            "SELECT e.id, e.slug, e.entry_date, e.year, e.month,"
            "       e.regnal_year, e.raw_date_text, e.date_confidence,"
            "       m.short_code AS reign, v.volume_code, v.title"
            "  FROM entries e LEFT JOIN monarchs m ON m.id = e.monarch_id"
            "  LEFT JOIN volumes v ON v.id = e.volume_id"
            " WHERE (e.entry_date IS NULL OR e.entry_date = '')"
            "   AND e.raw_date_text IS NOT NULL AND e.raw_date_text != ''"
            " ORDER BY e.id"):
        seen += 1
        span = printed.get(r["volume_code"]) or title_years(r["title"])
        cls, iso = judge(r, seen_slugs, refused_slugs, span)
        classes[cls] += 1
        if cls == OUTSIDE:
            outside.append(r["slug"])
        if iso is None:
            continue
        if span is None:
            unspanned += 1
        if cls == REPAIRED:
            out, names = day_cells, day_slugs
            why = (f"{r['raw_date_text']!r} in {r['regnal_year']} {r['reign']}"
                   f" is {iso}: the page prints {iso[8:]}, the bold 3 read"
                   " as 8")
        else:
            out, names = cells, slugs
            why = (f"{r['raw_date_text']!r} in {r['regnal_year']} {r['reign']}"
                   f" is {iso}, a day the Julian calendar holds; the parser's"
                   " Gregorian test refused it")
        names.append(r["slug"])
        for col, old, new in (("entry_date", r["entry_date"], iso),
                              ("date_confidence", r["date_confidence"],
                               "inferred")):
            out.append(dict(refile._row("entries", r["id"], r["slug"], col,
                                        old, new, why),
                            proposed_by=PROPOSER))
    return {"seen": seen, "classes": classes, "cells": cells, "slugs": slugs,
            "day_cells": day_cells, "day_slugs": day_slugs,
            "outside": outside, "unspanned": unspanned}


def apply(conn: sqlite3.Connection, cells: list[dict],
          path: str | None = None) -> int:
    """Write the dates and their confidence, every original on disk first."""
    return refile.write_cells(conn, cells, path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo="python3 -m etl.julianleap <db> --revert",
                              owner=PROPOSER)


def apply_days(conn: sqlite3.Connection, cells: list[dict],
               path: str | None = None) -> int:
    """Write the repaired days, every original on disk first."""
    return refile.write_cells(conn, cells, path or DAYS_LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo="python3 -m etl.julianleap <db> --revert",
                              owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def undated(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM entries WHERE entry_date IS NULL"
                        " OR entry_date = ''").fetchone()[0]


def report(conn: sqlite3.Connection, got: dict) -> None:
    print(f"  undated entries: {undated(conn):,}")
    print(f"  undated with a date text, read: {got['seen']:,}")
    for cls, n in got["classes"].most_common():
        print(f"    {n:7,}  {cls}")
    for s in got["slugs"] + got["day_slugs"]:
        print(f"      {s}")
    for s in got["outside"]:
        print(f"      outside its volume's years: {s}")
    if got["unspanned"]:
        print(f"  {got['unspanned']:,} it would date in a volume that states"
              " no years: no span to ask")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.julianleap",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the dates and their confidence (ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--days-ledger", default=DAYS_LEDGER)
    args = ap.parse_args(argv)
    if args.apply and args.revert:
        print("  --apply and --revert together: nothing done", file=sys.stderr)
        return 2
    if args.revert:
        if not os.path.exists(args.ledger):
            print(f"  nothing to revert: no ledger at {args.ledger}",
                  file=sys.stderr)
            return 2
        conn = connect(args.db)
        for path in (args.days_ledger, args.ledger):
            if not os.path.exists(path):
                continue
            n, left = revert(conn, path)
            print(f"  {os.path.basename(path)}: reverted {n:,} cells;"
                  f" {len(left):,} left by name")
            for line in left[:10]:
                print(f"    {line}")
        return 0
    conn = connect(args.db, readonly=not args.apply)
    got = survey(conn)
    report(conn, got)
    if not got["seen"]:
        print("  no undated entry with a date text was read: is this the"
              " corpus?", file=sys.stderr)
        return 2
    if args.apply:
        n = apply(conn, got["cells"], args.ledger)
        print(f"\n  wrote {n:,} cells ({n // 2:,} entries) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        n = apply_days(conn, got["day_cells"], args.days_ledger)
        print(f"  wrote {n:,} cells ({n // 2:,} entries) through"
              f" {os.path.relpath(args.days_ledger, ROOT)}")
        report(conn, survey(conn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
