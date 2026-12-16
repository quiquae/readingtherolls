"""A regnal year the parser's own page heads refused, and kept: cleared.

On 2026-12-09 a re-parse of the six `parse_diplomatic` volumes found 913 rows
(all canonical, all undated) holding a regnal year `_resolve` had refused as
"regnal outside page heads": `parse_text` records a regnal year wherever the
reason it was given `startswith("regnal")`, and this refusal starts with it
too, though the parser's own comment says a number the reader refused is not
a fact about the writ. GAP 2's `regnal_year IS NULL` cannot see such a row,
and `etl.regnalbetween` reads its number as a year the record states, so a run
of them refuses the rows between.

Rotuli Litterarum Clausarum II holds 9 (2026-12-12), every one in one run,
entry orders 3293 to 3325: 33 undated face writs of 11 Henry III whose own
days run 16 November to 9 December between rows dated 21 November and 9
December 1226 that state 11. The 9 hold 10. Row 3293's own clause reads
"xxj. die No , anno undecimo. 3X Ens R." and `regnal_in`, which takes a
clause's last numeral, read the stray "3X" as 10; row 3312's reads "anno 1&.
xj"."; the other seven carry the 10 on. The page heads print A.D. 1226, so
10 (November 1225) was refused and the rows left undated, the 10 kept. With
the 10s standing, `etl.regnalbetween` reached none of the 33: the 9 state a
year themselves, 22 others were refused because the rows dated in full either
side name 11 where their stated bracket named 10, and rows 3324 and 3325 stood
between a 10 and an 11. With the 10s cleared it proposes exactly those 33, 11
each, and nothing elsewhere (measured on an APFS clone).

This pass reads each named volume's text again, refusing a copy that is not
byte for byte the text measured (`etl.wantingrolls.text_of`), parses it with
today's parser, aligns the parse with the stored rows by order, and clears the
regnal year of every row the parse records as refused there, where the corpus
still holds that very number on an undated row with no mark, whose cell no
other pass's ledger holds (`held_in_ledgers`: a year written with no mark,
as `etl.rollheadingyears` and `etl.writdate` write one, is no parser's). It
writes nothing else: no date, no mark. A refused row whose parse keeps no
number (a parser fixed as `TODO.md` plans) says nothing of the corpus's
number, so it is not judged: a revert followed by `--apply` keeps its ledger
row instead of withdrawing it (the independent review of 2026-12-12). A volume is named only
once it has been read (`VOLUMES`), because where a row's own clause names a
year its heads allow, that year should be written rather than cleared.
Excerpta e Rotulis Finium vols. 1 and 2 and Rotuli de Oblatis (2026-12-12)
hold 252 such rows (119, 131 and 2), and not one names a year in its own
clause: each carries a number from an earlier clause across the heads
(vol. 1's 3 under "7° Hen. III. A.D. 1223", vol. 2's 37 under "34° Hen.
III. A.D. 1249-50", Oblatis's 5 from a cancellation note, "inrotulatur in
rotulo v^ti. anni", under "[An. 3° Johann."), read on the scans 4 of 4; the
one "anno" after a writ's date is the editors' next-roll heading
(`90772-00645`). RLC I (2026-12-12, run 39) holds 366: 335 carry a number
from an earlier clause, and are cleared; 31 state it in their own clause,
where the reader read on past the clerk's own number into the next writ
(`-01421`'s "anno &c. vij. iiij*. milia marc." read 4, `-01769`'s "anno &c.
viij?. Rxx" read 6 from "Vic."), so their clause names a year their heads
allow.

Such a row is read again (2026-12-14, `own_clause`): three readings of its
own clause, the roll headings' lenient reader, the strict first-number reader
cut where the next writ opens, and CATMuS's reading of the page (an OCR of
its own), and where `READINGS` of them name the one regnal year its own page
heads allow for its own day, that year is written, unmarked (the clause
states it), and the row dated where that year gives its day one date the
dated rows either side frame (`rollheadingyears._StatedDays.framed`). A
stated number no two readings name a year for is cleared as a carried one
is. Of RLC I's 31, 18 are written (16 dated) and 13 cleared, read row by row
in `docs/review/2026-12-14-the-year-the-refused-clause-names.md`. Asked of
the 875 rows of the five named volumes whose own number the parser stood
behind, the same reading names the parser's year 750 times, none 124, and
another once: RLC I `-09558`, whose clause prints "anno r. ñ. vij." where the
parser read 6 from the next writ's "Vic.", so that row is the parser's error,
not this reading's.

Rotuli Chartarum holds 286 (2026-12-15, GAP 2's forty-third run): 226 the
corpus dates by another pass's year, 39 hold the year their own clause
names, 3 another; of the 18 holding the parser's carried number, `-01241`
prints it whole in its own clause on its scan (`SEEN_OWN`, kept) and 17 were
cleared. One of the 17, `-01402`, prints "Sc'pt' apd Meves, xxvij. die Maii,
anno r. dni Reg' xiiijmo." on its scan (john_days_seen.csv, confirmed): the
year its roll's heading names, 14 John. So where a confirmed reading of a
refused row's own clause names the regnal year its roll's heading names
(`roll_years`, `etl.rollheadingyears`' own reader), that year is written,
unmarked, and no date (`SEEN_CLAUSE`, the forty-fifth run): two witnesses
apart, the clerk's clause and the editors' heading. A clause naming another
year than its roll's (`-00569`, 1 John on the roll of 2; `-01388`, 13 on the
roll of 14) is an earlier act enrolled later, the owner's call (TODO.md,
Blocked 17); a reading whose clause names no year (`-01242`, `-01243`,
`-01401`) is the roll's year alone, which waits for a mark of its own. And
`-01402`'s 27 May stands among acts of May and June 1213 at the end of the
roll of 14 John (`-01398` 22 April 1213, `-01406`, the next roll's first act,
27 May 1213): the clerk wrote 14 four days after Ascension 1213, a stated
year left as he wrote it (as the clerk's own clauses past Ascension were,
2026-12-12), and never a witness to date the row by: 14 John gives 27 May
only in 1212.
Clearing raises GAP 2's count by what it clears; `etl.regnalbetween` is the
companion that gives the rows the year the rows either side state. A row this
pass dates needs the date companions too (`main` prints them).

Every original goes to `data/aalt/regnal_years_refused_cleared.csv` through
`etl.refile.write_cells`. A cleared cell `etl.regnalbetween` then writes over
counts as written (the gate passes its ledger as a later one); a revert of
this pass waits for that one's (`refile.revert_cells` leaves a cell a later
pass moved, by name).

    python3 -m etl.regnalrefused <db>                 # report, read-only
    python3 -m etl.regnalrefused <db> --write-ledger  # the proposals; the corpus untouched
    python3 -m etl.regnalrefused <db> --apply         # write (ledger first)
    python3 -m etl.regnalrefused <db> --revert        # put the originals back
"""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import os
import re
import sqlite3
import sys

from etl import jdate
from etl import refile
from etl import regnalfromdate as rfd
from etl import rollheadingyears as rhy
from etl import wantingrolls
from etl.aalt import parse_diplomatic
from etl.aalt import reigns
from etl.aalt.parse_latin import roman
from etl.db import connect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AALT = os.path.join(ROOT, "data", "aalt")
LEDGER = os.path.join(AALT, "regnal_years_refused_cleared.csv")
TEXTS = wantingrolls.TEXTS
PROPOSER = "etl.regnalrefused"
UNDO = "python3 -m etl.regnalrefused <db> --revert"
WITHDRAWN = ("no longer proposed: the volume's own text, read again, no"
             " longer records this regnal year as refused")
# `parse_diplomatic._resolve`'s reason for a regnal year its page heads
# refuse, which `parse_text` records anyway
REFUSED = "regnal outside page heads"

# volume_code -> (Archive identifier, the acquire route's directory under
# data/aalt/texts, the SHA-256 of the text measured). RLC II: the text the
# 2026-11-28 run fetched; today's parser gives 4,394 rows, every stored text
# among them byte for byte. Excerpta e Rotulis Finium vols. 1 and 2 and
# Rotuli de Oblatis (2026-12-12): the acquire manifest's texts of
# 2026-08-08, aligned 1:1 (1,712, 1,469 and 314 rows); two of them are
# `etl.wantingrolls`' and read in its very copy.
VOLUMES = {
    "close/ia_rotuli-litterarum-clausarum-vol-2": (
        "rotuli-litterarum-clausarum-vol-2",
        "close_rolls_latin_edition",
        "84084cf1b2a7fd132b01daa66f66073bcafc42fdcba1f1ffef17a398d8d4e8ef"),
    **wantingrolls.VOLUMES,
    "fine/ia_india.history.resource.90774": (
        "india.history.resource.90774",
        "excerpta_e_rotulis_finium_record_commission",
        "b7418bc8deed905ed84c2c8ebfa4acc88788fec52d6402cbdb7213f9d7411aa4"),
    # RLC I (2026-12-12, run 39): the copy the 2026-11-28 run fetched beside
    # RLC II's; today's parser gives 11,878 rows, aligned 1:1 with the stored
    # rows. 366 refused: 335 carry a number from an earlier clause (cleared),
    # 31 state it in their own clause, read past the clerk's number (left,
    # `STATED_OWN`).
    "close/ia_rotuli-litterarum-clausarum-vol-1": (
        "rotuli-litterarum-clausarum-vol-1",
        "close_rolls_latin_edition",
        "fb9c7f3f659de05510d70815890532b13da06b56dde653dd442ec2141b170fdf"),
    # Rotuli Chartarum (2026-12-15, GAP 2's forty-third run): the acquire
    # manifest's text, aligned 1:1 with the 1,499 stored rows. 286 refused:
    # 226 the corpus dates by another pass's year (the roll headings' third
    # slice, GAP 1's John charters), 39 hold the year their own clause names,
    # 3 another year; 18 hold the parser's carried number, of which one,
    # `-01241`, prints it whole in its own clause on its scan (an act of 2
    # John enrolled on the roll of 7: `SEEN_OWN`, kept) and 17 are cleared;
    # `-01402` of the 17 then written 14 by its own clause read on its scan,
    # its roll's year (`SEEN_CLAUSE`, 2026-12-15).
    "charter/ia_rotulichartarumi00grea": (
        "rotulichartarumi00grea",
        "rotuli_chartarum_record_commission",
        "641fe122fc2c4e6cd50352f06989c37c12987819dc203650d5bb6f14e6b24202"),
}

CLEARED = ("written: its own page heads refused this regnal year, and the"
           " parser kept it")
SEEN_OWN = ("left: its own clause, read on its scan (john_days_seen.csv,"
            " confirmed), prints this regnal year: an act of an earlier year"
            " enrolled on a later roll, whose year is the owner's call"
            " (TODO.md, Blocked 17)")
SEEN_CLAUSE = ("written: its own clause, read on its scan (john_days_seen.csv,"
               " confirmed), names the regnal year its roll's heading names;"
               " the parser kept a carried number its page heads refused")
TEXT_DIFFERS = wantingrolls.TEXT_DIFFERS
DATED = "left: the corpus dates it (another pass's year)"
MARKED = "left: another pass wrote its regnal year"
OTHER = "left: it holds another regnal year than the one refused"
HELD = "left: another pass's ledger holds its regnal year"
CLAUSE = ("written: its own clause, read two ways of three, names the one"
          " year its own page heads allow for its own day (its day not"
          " dated: no one year, or not framed by the dated rows either side)")
CLAUSE_DATED = ("written and dated: its own clause, read two ways of three,"
                " names the one year its own page heads allow for its own"
                " day, and the dated rows either side frame that day")
NOT_JUDGED = ("not judged: its text read again records the refusal but keeps"
              " no number, so nothing says what the corpus's number was")
NOT_ALIGNED = wantingrolls.NOT_ALIGNED
NO_TEXT = wantingrolls.NO_TEXT


def held_in_ledgers(own: str | None = None,
                    root: str | None = None) -> dict:
    """{slug: the regnal years written} for every `regnal_year` cell a cell
    ledger under `root` (default `AALT`) wrote, at any status but withdrawn,
    this pass's own (`own`) apart. A row whose number one of them wrote is
    that pass's year, not the parser's: never cleared here. Keyed by the
    value too, because a ledger that wrote over a cleared cell
    (`etl.regnalbetween`'s 11 on 2026-12-12) still names the slug after its
    own revert, and must not stop a re-apply."""
    own = os.path.abspath(own or LEDGER)
    out: dict = collections.defaultdict(set)
    for path in sorted(glob.glob(os.path.join(root or AALT, "*.csv"))):
        if os.path.abspath(path) == own:
            continue
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            rows = csv.DictReader(f)
            if not {"slug", "column", "status", "new"} <= set(
                    rows.fieldnames or ()):
                continue
            for r in rows:
                if (r.get("column") == "regnal_year"
                        and r.get("status") != "withdrawn"):
                    out[r["slug"]].add(r["new"])
    return out


# How many readings of a row's own clause must name its year, of three: the
# lenient reader of the roll headings' third slice
# (`rollheadingyears.clause_numbers`), the strict first-number reader cut
# where the next writ opens (`regnalfromdate.anno_reads_past_its_number`),
# and CATMuS's reading of the page (`regnalfromdate.catmus_reads`).
READINGS = 2
# the regnal years asked of a row's own day (Henry III had 57)
YEARS_OF_A_REIGN = 60


def allowed_years(king: str | None, month: int | None, day: int | None,
                  window: str | None) -> dict:
    """{regnal year of `king`: [the calendar years]} where (`month`, `day`)
    falls in that regnal year inside the years `window` ("1206-1207", the
    page heads' `head_window` as the parse records it) allows. {} where the
    row has no window, king, month or day. John's long years hold some days
    twice (`reigns.years_of_day`), so a year may carry two."""
    m = re.fullmatch(r"(\d{4})-(\d{4})", window or "")
    if not (m and king and month and day):
        return {}
    lo, hi = int(m.group(1)), int(m.group(2))
    out = {}
    for n in range(1, YEARS_OF_A_REIGN + 1):
        ys = [y for y in reigns.years_of_day(king, n, month, day)
              if lo <= y <= hi]
        if ys:
            out[n] = ys
    return out


def own_clause(conn: sqlite3.Connection, r, following: str | None, n: dict,
               frames, i: int) -> dict | None:
    """The year a refused row's own dating clause names, or None.

    {"year", "date" (None where its day takes no one date the dated rows
    either side frame), "readings" (lenient, strict, CATMuS), "window"}.

    The year is the one regnal year of the king the row is filed under that
    at least `READINGS` of three readings of its own clause name, where that
    year gives its own month and day a year inside the window its page heads
    allow (`allowed_years`), and no reading names another such year. A
    reading that names a year the heads refuse counts neither way: it is
    the misreading this pass exists for (`-07921`'s "iiij°" read "iiijj" by
    two readers, 5 under heads that allow 3 or 4, is no witness to 5). The
    date is the one calendar year that regnal year gives the day, where the
    dated rows either side (`rollheadingyears._StatedDays`) frame it.

    The lenient and strict readers read one text, the djvu reading, so where
    CATMuS does not name the year their agreement is one witness, and the
    year stands only where the frame dates the row too (the review of
    2026-12-15; on RLC I it moves no cell: the two rows written on the text's
    readers alone, `-02363` and `-02877`, are framed)."""
    m = parse_diplomatic.DATE_RE.search(r["raw_date_text"] or "")
    day = roman(m.group(1)) if m else None
    month = n.get("month")
    king = r["king"]
    allowed = allowed_years(king, month, day, n.get("head_window"))
    if not allowed:
        return None
    text, raw = r["entry_text"], r["raw_date_text"]
    lenient = rhy.clause_numbers(text, following, raw)["numbers"]
    readings = (next(iter(lenient)) if len(lenient) == 1 else None,
                rfd.anno_reads_past_its_number(text, raw, king),
                rfd.catmus_reads(conn, r["id"], king, text, raw, day))
    named = collections.Counter(x for x in readings if x in allowed)
    if len(named) != 1:
        return None
    (year, count), = named.items()
    if count < READINGS:
        return None
    date = None
    ys = allowed[year]
    if len(ys) == 1 and jdate.is_valid(ys[0], month, day):
        iso = jdate.iso(ys[0], month, day)
        date = iso if frames.framed(i, iso) else None
    if date is None and readings[2] != year:
        return None
    return {"year": year, "date": date, "readings": readings,
            "window": n.get("head_window"), "month": month}


def _holds_own(r, own: dict) -> bool:
    """Whether the corpus already holds what `own_clause` gives the row."""
    return (refile._as_written(r["regnal_year"]) == str(own["year"])
            and (own["date"] is None or r["entry_date"] == own["date"]))


def _own_cells(r, n: dict, own: dict, ident: str) -> list[dict]:
    lenient, strict, catmus = (("none" if x is None else str(x))
                               for x in own["readings"])
    why = (f"its own clause names regnal year {own['year']} (read again in"
           f" {ident}: lenient {lenient}, strict {strict}, CATMuS {catmus}),"
           f" the one year its own page heads ({own['window']}) allow for its"
           f" own day; the parser read {n['regnal_year']} past the clerk's"
           " own number, and its heads refused it")
    new = [("regnal_year", own["year"])]
    if own["date"]:
        why += (f"; its day is {own['date']} in that year, framed by the"
                " dated rows either side")
        new += [("entry_date", own["date"]), ("year", int(own["date"][:4])),
                ("month", own["month"]), ("date_confidence", "inferred")]
    return [dict(refile._row("entries", r["id"], r["slug"], col, r[col], v,
                             why), proposed_by=PROPOSER)
            for col, v in new
            if refile._as_written(r[col]) != refile._as_written(v)]


def seen_readings() -> dict:
    """{slug: reading} of every confirmed reading of a row's dating clause
    on its scan (`etl.regnalturnover.read_john_days`, `john_days_seen.csv`
    under `AALT`); a missing file is no reading."""
    from etl.regnalturnover import read_john_days
    return read_john_days(os.path.join(AALT, "john_days_seen.csv"))


def _seen_own(r, readings: dict) -> bool:
    """Whether a confirmed reading of the row's own clause on its scan
    names the number the row holds (not its roll's year): the clerk's own
    statement, which a refusal by the page heads cannot clear (2026-12-15:
    the Chartarum's `-01241`, "anno &c. ijo." on the roll of 7 John)."""
    got = readings.get(r["slug"])
    return bool(got and not got["roll"]
                and refile._as_written(got["regnal"])
                == refile._as_written(r["regnal_year"]))


def roll_years(conn: sqlite3.Connection) -> dict:
    """{slug: the regnal year its roll's heading names} for every stored row
    of the volume whose roll headings `etl.rollheadingyears` reads (the
    Rotuli Chartarum), by that pass's own reader (`read_headings`,
    `governing`); {} where the corpus holds none of that volume."""
    rows = rhy._rows(conn)
    if not rows:
        return {}
    gov = rhy.governing(rhy.read_headings([r["entry_text"] for r in rows],
                                          [r["slug"] for r in rows]),
                        len(rows))
    return {r["slug"]: h["year"] for r, h in zip(rows, gov) if h is not None}


def _seen_clause(r, readings: dict, rolls: dict) -> int | None:
    """The regnal year a confirmed reading of the row's own clause on its
    scan names, where that is the year its roll's heading names; else None.
    Two witnesses apart: the clerk's clause and the editors' heading. A
    clause naming another year than its roll's is an act of an earlier year
    enrolled on a later roll (`-00569`, `-01388`), the owner's call (TODO.md,
    Blocked 17); a reading whose clause names no year (`roll`) is the
    heading alone."""
    got = readings.get(r["slug"])
    roll = rolls.get(r["slug"])
    if not got or got["roll"] or roll is None or got["regnal"] != roll:
        return None
    return roll


def _seen_cell(r, n: dict, year: int, got: dict) -> dict:
    why = (f"its own clause, read on its scan (john_days_seen.csv, confirmed,"
           f" leaf {got['leaf']}: \"{got['prints']}\"), names regnal year"
           f" {year}, the year its roll's heading names; the parser kept"
           f" {n['regnal_year']}, carried from another clause and refused by"
           " its own page heads; its day is given no date here")
    return dict(refile._row("entries", r["id"], r["slug"], "regnal_year",
                            r["regnal_year"], year, why), proposed_by=PROPOSER)


def survey(conn: sqlite3.Connection, texts: str = TEXTS,
           volumes: dict | None = None, parse=None,
           held: dict | None = None, readings: dict | None = None,
           rolls: dict | None = None) -> dict:
    """Every stored row of the named volumes whose text, read again, records
    a regnal year its page heads refused, and the cells that clear it.

    -> {"seen", "classes": Counter, "cells", "slugs" (rows written or to
    write), "left" ([(class, slug)]), "unread" (slugs of a volume whose text
    was not read), "volumes_read"}."""
    parse = parse or parse_diplomatic.parse_text
    volumes = VOLUMES if volumes is None else volumes
    held = held_in_ledgers() if held is None else held
    readings = seen_readings() if readings is None else readings
    rolls = roll_years(conn) if rolls is None else rolls
    classes: collections.Counter = collections.Counter()
    cells: list[dict] = []
    slugs: list[str] = []
    left: list[tuple] = []
    unread: list[str] = []
    seen = read = 0
    for code, (ident, sub, sha) in sorted(volumes.items()):
        rows = wantingrolls._rows(conn, code)
        if not rows:
            continue
        seen += len(rows)
        text = wantingrolls.text_of(texts, ident, sub, sha)
        new = parse(text, identifier=ident) if text is not None else None
        if new is None or len(new) != len(rows):
            classes[NO_TEXT if new is None else NOT_ALIGNED] += len(rows)
            unread.extend(r["slug"] for r in rows)
            continue
        read += 1
        frames = rhy._StatedDays(rows)
        for i, (r, n) in enumerate(zip(rows, new)):
            if n.get("date_source") != REFUSED:
                continue
            if n.get("regnal_year") is None:
                classes[NOT_JUDGED] += 1
                unread.append(r["slug"])     # kept: never withdrawn by this
                continue
            same = r["entry_text"] == n["entry_text"]
            own = None
            if same and n.get("regnal_stated") and r["mark"] is None:
                following = (rows[i + 1]["entry_text"] if i + 1 < len(rows)
                             else None)
                own = own_clause(conn, r, following, n, frames, i)
            done = own is not None and _holds_own(r, own)
            by_scan = (_seen_clause(r, readings, rolls)
                       if same and own is None else None)
            cls = (TEXT_DIFFERS if not same else
                   (CLAUSE_DATED if own["date"] else CLAUSE) if done else
                   DATED if r["entry_date"] else
                   MARKED if r["mark"] is not None else
                   SEEN_CLAUSE if by_scan is not None and refile._as_written(
                       r["regnal_year"]) == str(by_scan)
                   and str(by_scan) not in held.get(r["slug"], ()) else
                   CLEARED if r["regnal_year"] is None else
                   OTHER if r["regnal_year"] != n["regnal_year"] else
                   HELD if refile._as_written(r["regnal_year"])
                   in held.get(r["slug"], ()) else
                   SEEN_OWN if _seen_own(r, readings) else None)
            if cls is None and own is not None:
                cells.extend(_own_cells(r, n, own, ident))
                cls = CLAUSE_DATED if own["date"] else CLAUSE
            elif cls is None and by_scan is not None:
                cells.append(_seen_cell(r, n, by_scan, readings[r["slug"]]))
                cls = SEEN_CLAUSE
            elif cls is None:
                why = (f"its volume's own text ({ident}), read again, records"
                       f" regnal year {n['regnal_year']} as refused by its"
                       " own page heads (parse_diplomatic: \"regnal outside"
                       " page heads\"), and leaves it undated; the parser"
                       " kept the number anyway, so it is no year the record"
                       " states")
                if n.get("regnal_stated"):
                    why += ("; the parser read it in its own clause, and"
                            " three readings of that clause settle no year"
                            " its heads allow for its own day")
                cells.append(dict(refile._row("entries", r["id"], r["slug"],
                                              "regnal_year", r["regnal_year"],
                                              None, why),
                                  proposed_by=PROPOSER))
                cls = CLEARED
            classes[cls] += 1
            if cls in (CLEARED, CLAUSE, CLAUSE_DATED, SEEN_CLAUSE):
                slugs.append(r["slug"])
            else:
                left.append((cls, r["slug"]))
    return {"seen": seen, "classes": classes, "cells": cells, "slugs": slugs,
            "left": left, "unread": unread, "volumes_read": read}


def apply(conn: sqlite3.Connection, got: dict, path: str | None = None,
          write: bool = True) -> int:
    """Write the cells, every original on disk first (`write=False` saves the
    originals and stops). A volume whose text was not read is neither written
    nor withdrawn."""
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo=UNDO, write=write,
                              keep=frozenset(got["unread"]), owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def later_ledgers() -> tuple:
    """The ledgers that may write over a cleared cell: the usual later
    ledgers, and `etl.regnalbetween`'s, which gives a cleared row the year
    the rows either side state. Not one of `refile.LATER_LEDGERS` itself:
    `etl.regnalbetween.held_elsewhere` reads that list, and would then refuse
    every row the between pass wrote."""
    from etl import regnalbetween
    return tuple(refile.LATER_LEDGERS) + (regnalbetween.LEDGER,)


def held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What the corpus holds of every row this pass cleared
    (`refile.entries_held`, its later ledgers `later_ledgers()`)."""
    return refile.entries_held(conn, path or LEDGER, later=later_ledgers())


def report(conn: sqlite3.Connection, got: dict) -> None:
    no_year = conn.execute("SELECT COUNT(*) FROM entries"
                           " WHERE regnal_year IS NULL").fetchone()[0]
    print(f"  regnal_year IS NULL: {no_year:,}")
    print(f"  rows of the named volumes read: {got['seen']:,}"
          f" ({got['volumes_read']} of {len(VOLUMES)} volumes' texts read)")
    for cls, n in got["classes"].most_common():
        print(f"    {n:7,}  {cls}")
    print(f"  cells: {len(got['cells']):,}")
    for cls, slug in got["left"]:
        print(f"      {slug}  {cls}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.regnalrefused",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="clear the refused years (ledger first)")
    ap.add_argument("--write-ledger", action="store_true",
                    help="save the proposals and their originals; the corpus"
                         " is not written")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back"
                         " (revert etl.regnalbetween's rows over them first)")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--texts", default=TEXTS,
                    help="a directory holding each volume's text (the acquire"
                         " route's data/aalt/texts, or <id>_djvu.txt)")
    args = ap.parse_args(argv)
    if sum((args.apply, args.revert, args.write_ledger)) > 1:
        print("  --apply, --write-ledger and --revert are one at a time:"
              " nothing done", file=sys.stderr)
        return 2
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
    got = survey(conn, args.texts)
    report(conn, got)
    if not got["volumes_read"]:
        why = (f"no row of a named volume is in {args.db}" if not got["seen"]
               else "the text read again does not give the stored rows' number"
               " of rows" if got["classes"][NOT_ALIGNED] else
               f"no named volume's text was found in {args.texts}, byte for"
               " byte the one measured (pass --texts)")
        print(f"  {why}: nothing is judged", file=sys.stderr)
        return 2
    if args.apply or args.write_ledger:
        n = apply(conn, got, args.ledger, write=args.apply)
        verb = "wrote" if args.apply else "proposed"
        n = n if args.apply else len(got["cells"])
        print(f"\n  {verb} {n:,} cells ({len(got['slugs']):,} entries) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        if args.apply:
            report(conn, survey(conn, args.texts))
            print("\n  companion: python3 -m etl.regnalbetween <db> --apply"
                  " (the rows either side give the cleared rows their year)")
            if any(c["column"] == "entry_date" for c in got["cells"]):
                print("  and, for the rows dated: python3 -m etl.refile <db>"
                      " (a report); python3 -m etl.sequence <db> (a report,"
                      " never a bare --apply); python3 -m etl.precompute <db>"
                      " --only facets; python3 -m etl.personconflation <db>"
                      " --lives-only; etl.db.recount_stored_totals and"
                      " stamp_corpus")
    return 0


if __name__ == "__main__":
    sys.exit(main())
