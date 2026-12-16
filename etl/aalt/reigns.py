"""Regnal-year -> calendar-year for every reign the OCR gap covers.

The core corpus (MONARCHS in etl.config) only knows Henry III - Edward III, but
the public-domain CPR gap runs on to Henry VII (1509). This adds the later
accessions and defers to etl.parsing.regnal_to_year for reigns the config already
knows — so OCR dates for the overlapping reigns match the existing REF dates
exactly, and the new reigns use the identical accession-anniversary rule.
"""
from __future__ import annotations

import re

from etl.config import MONARCHS
from etl.parsing import regnal_to_year

# code -> display name for EVERY reign the project can hold (config core +
# the later reigns below). The web layer derives its king-parsing from this,
# so a reign the ETL can ingest can never be invisible to the search box.
KING_NAMES: dict[str, str] = {
    **{code: m.name for code, m in MONARCHS.items()},
    "john": "John",
    "ric2": "Richard II", "hen4": "Henry IV", "hen5": "Henry V",
    "hen6": "Henry VI", "edw4": "Edward IV", "edw5": "Edward V",
    "ric3": "Richard III", "hen7": "Henry VII",
}

# (accession year, accession month, accession DAY) for reigns beyond the core
# config. The day was in the comment on each line and nowhere the code could
# reach it, so this table stated the anniversary to the month and the rule
# below assigned the whole accession month to the earlier year — the same fault
# `etl.parsing.regnal_to_year` carried, in a second copy. Richard II acceded on
# 22 June, so his first year holds two Junes: the 22nd onward in 1377 and the
# 1st to the 21st in 1378, and both were being called 1377.
_ACCESSION = {
    "john": (1199, 5, 27),   # John         — crowned Ascension Day, 27 May 1199
    "ric2": (1377, 6, 22),   # Richard II   — 22 Jun 1377
    "hen4": (1399, 9, 30),   # Henry IV     — 30 Sep 1399
    "hen5": (1413, 3, 21),   # Henry V      — 21 Mar 1413
    "hen6": (1422, 9, 1),    # Henry VI     —  1 Sep 1422
    "edw4": (1461, 3, 4),    # Edward IV    —  4 Mar 1461
    "edw5": (1483, 4, 9),    # Edward V     —  9 Apr 1483
    "ric3": (1483, 6, 26),   # Richard III  — 26 Jun 1483
    "hen7": (1485, 8, 22),   # Henry VII    — 22 Aug 1485
}
# Last calendar year of each reign — used to reject a mis-read regnal number
# (e.g. "38 Richard II" from OCR would give 1414, impossible for a king who
# reigned 1377-1399). hen6 spans the 1470-71 readeption. An out-of-span result
# is returned as None (flagged uncertain), never a fabricated year.
_REIGN_END = {
    "john": 1216, "ric2": 1399, "hen4": 1413, "hen5": 1422, "hen6": 1471,
    "edw4": 1483, "edw5": 1483, "ric3": 1485, "hen7": 1509,
}
# The DAY each reign beyond the core config ended, by death or deposition --
# the other half of `_ACCESSION`, so that `reign_bounds` can state both and
# the corpus's `monarchs` table can be corrected from code instead of typed.
# That table had the first of each accession month and 31 December of each
# last year, Richard II `1377-06-01` to `1399-12-31` for 22 June 1377 to 29
# September 1399, while every date in the corpus was counted from the day in
# `_ACCESSION`. So `etl.refile`, which files a record by the table, put 307
# entries under a king before his accession, and every king page printed
# "Reigned 1 June 1377 to 31 December 1399". From Edward III on, a successor's
# reign begins the day after, or on the same day where it was dated from the
# death or the deposition itself, so no day falls between two of those
# reigns. John is the exception in this table: he died on 19 October 1216 and
# Henry III's years are counted from his coronation on the 28th.
#
# HENRY VI IS STATED BY HIS FIRST REIGN. He was restored from 3 October 1470
# to 11 April 1471, and his clerks dated those months as his 49th year (1
# September 1470 to 31 August 1471), which is why `_REIGN_END` allows him
# 1471. A one-row table cannot state a reign in two parts, so the table
# states the first, and `etl/tests/test_the_day_a_reign_began.py` checks that
# he is the only reign whose end day and end year disagree. It also pins
# every day below a second time, because a wrong one here would be vouched
# for by the gate, which compares the table with these same constants.
_ENDED = {
    "john": (1216, 10, 19),  # John        — died the night of 18/19 Oct 1216
    "ric2": (1399, 9, 29),   # Richard II  — deposed 29 Sep 1399
    "hen4": (1413, 3, 20),   # Henry IV    — died 20 Mar 1413
    "hen5": (1422, 8, 31),   # Henry V     — died 31 Aug 1422
    "hen6": (1461, 3, 4),    # Henry VI    — deposed 4 Mar 1461 (first reign)
    "edw4": (1483, 4, 9),    # Edward IV   — died 9 Apr 1483
    "edw5": (1483, 6, 25),   # Edward V    — deposed 25 Jun 1483
    "ric3": (1485, 8, 22),   # Richard III — killed at Bosworth, 22 Aug 1485
    "hen7": (1509, 4, 21),   # Henry VII   — died 21 Apr 1509
}


def reign_bounds(reign: str) -> tuple[str, str] | None:
    """The first and last day of a reign, as ISO dates, or None if no table
    here knows it.

    The first day is the day the reign's regnal years are counted from, which
    is the day every date in this corpus was computed against, so a table
    that states the reign and a page that prints it say what the dates
    already assume. The core reigns come from `etl.config.MONARCHS` unchanged;
    the later ones from `_ACCESSION` and `_ENDED`. John's first day is his
    coronation on Ascension Day 1199, which is also where his regnal years
    begin; after that they wander with the feast, and `regnal_start` computes
    them, but a reign has one first day."""
    m = MONARCHS.get(reign)
    if m:
        return (m.reign_start, m.reign_end)
    if reign in _ACCESSION and reign in _ENDED:
        return ("%04d-%02d-%02d" % _ACCESSION[reign],
                "%04d-%02d-%02d" % _ENDED[reign])
    return None


def _end_year(reign: str) -> int | None:
    """Last calendar year of a reign, for the out-of-span guard — from the extended
    table or, for the core config reigns, their reign_end."""
    if reign in _REIGN_END:
        return _REIGN_END[reign]
    m = MONARCHS.get(reign)
    return int(m.reign_end[:4]) if m else None


def _year_from_accession(acc_y: int, acc_m: int, acc_d: int, regnal: int,
                         month: int | None, day: int | None) -> int | None:
    """The calendar year a regnal year's (month, day) falls in.

    One rule, stated once. `etl.parsing.regnal_to_year` applies it to the
    reigns `etl.config.MONARCHS` knows and this applies it to the later ones;
    both compare the (month, day) pair against the accession anniversary
    rather than the month alone, and both answer None inside the accession
    month when the day is unknown, because that month straddles two calendar
    years and nothing in the record says which."""
    start_year = acc_y + regnal - 1
    if month is None:
        return start_year
    if month < acc_m:
        return start_year + 1
    if month > acc_m:
        return start_year
    if day is None:
        return None
    return start_year if day >= acc_d else start_year + 1


def reign_year(reign: str, regnal: int | None, month: int | None,
               day: int | None = None) -> int | None:
    """Calendar year for a regnal year + month (+ day) under `reign`.

    A regnal that lands outside the reign's own span (an OCR misread of the
    small marginal figure) yields None — flagged uncertain, never a fabricated
    out-of-reign date. The guard applies to EVERY reign: the core config ones
    (edw1-edw3, dated via the shared `etl.parsing.regnal_to_year`) as well as
    the extended ones (ric2-hen7).

    PASS THE DAY WHENEVER YOU HAVE IT. A regnal year turns over on the
    accession ANNIVERSARY, so the accession month belongs to two different
    calendar years either side of that day. Without the day this returns None
    for a date inside the accession month, because the year is genuinely
    undetermined there and choosing one is how 17,344 entries came to be dated
    a year early. With the day it is exact.

    The extended reigns now run the identical rule off the identical table
    rather than a second copy of it (`_year_from_accession`), so a fix to the
    anniversary logic cannot land in one half of the corpus and miss the
    other — which is exactly what had happened."""
    if not regnal or regnal < 1:
        return None
    exact = regnal_start(reign, regnal) if (month and day) else None
    if exact is not None:
        # The reign states its boundary to the day, so use it rather than a
        # table of it. This is what makes JOHN come out right: his years ran
        # Ascension to Ascension, so his boundary wanders five weeks across
        # May and June and no fixed (month, day) can stand for it. `_ACCESSION`
        # carries 27 May for him, which is the 1199 coronation and not the
        # anniversary in any other year, and the two writs of 28 and 29 May
        # 1205 sat between the fixed date and the real Ascension of 3 June —
        # dated 1204 by the table and 1205 by the computus, which is what the
        # roll says.
        y0, m0, d0 = exact
        y = y0 if (month, day) >= (m0, d0) else y0 + 1
    elif reign in MONARCHS:
        y = regnal_to_year(reign, regnal, month, day)
    elif reign in _ACCESSION:
        acc_y, acc_m, acc_d = _ACCESSION[reign]
        y = _year_from_accession(acc_y, acc_m, acc_d, regnal, month, day)
    else:
        return None
    start, end = accession_year(reign), _end_year(reign)
    if y is None or (start is not None and y < start) or (end is not None and y > end + 1):
        return None                             # mis-read regnal -> flag, don't fabricate
    return y


def regnal_start(reign: str, regnal: int | None) -> tuple[int, int, int] | None:
    """The day a regnal year BEGINS, exactly, or None if the reign does not say.

    John is why this exists. His years were not counted from a fixed date: he
    was crowned on Ascension Day 1199 and his clerks counted from one Ascension
    to the next, so the boundary wanders across five weeks of May with the
    moveable feast. The volumes say so themselves — "Coronatus fuit in die
    Ascensionis Dominice, A.D. 1199. Anni autem regni sui computabantur a festo
    Ascensionis Domini" (Rotuli Litterarum Clausarum I, introduction) — and the
    computus that gives Ascension is already in this project, so the boundary is
    computed rather than tabulated.

    For every other reign it is the accession anniversary, which both tables
    now record to the day: the core config in `accession_md`, and `_ACCESSION`
    above for Richard II onward. That second half used to return None here —
    "month-only reign: no exact boundary" — which sent every Richard II to
    Henry VII date back to the month-only rule even when the entry stated its
    own day, and the month-only rule is the one that was wrong."""
    if not regnal or regnal < 1:
        return None
    if reign == "john":
        from etl.dates import moveable_feast
        return moveable_feast("ascension", 1198 + regnal)
    m = MONARCHS.get(reign)
    if m:
        start_year = int(m.reign_start[:4]) + regnal - 1
        acc_m, acc_d = m.accession_md
        return (start_year, acc_m, acc_d)
    if reign in _ACCESSION:
        acc_y, acc_m, acc_d = _ACCESSION[reign]
        return (acc_y + regnal - 1, acc_m, acc_d)
    return None                          # a reign neither table knows


def reign_year_exact(reign: str, regnal: int | None, month: int | None,
                     day: int | None) -> int | None:
    """Calendar year for a regnal year when the DAY is known too.

    The month-only rule in `reign_year` cannot place a date inside the month the
    regnal year turns over in, and simply assigns the whole month to the earlier
    year. For Henry III that month is October, and 27 days in 31 of every
    October come out a year early. Given the day the boundary is exact.

    Falls back to `reign_year` whenever the day or the boundary is unknown, so
    this is never a second, competing answer: it is the same rule with one more
    fact. Out-of-reign results are refused here as they are there."""
    if day is None or month is None:
        return reign_year(reign, regnal, month)
    start = regnal_start(reign, regnal)
    if start is None:
        return reign_year(reign, regnal, month)
    y0, m0, d0 = start
    y = y0 if (month, day) >= (m0, d0) else y0 + 1
    lo, hi = accession_year(reign), _end_year(reign)
    if (lo is not None and y < lo) or (hi is not None and y > hi + 1):
        return None                      # mis-read regnal -> flag, don't fabricate
    return y


def years_of_day(reign: str, regnal: int | None, month: int | None,
                 day: int | None) -> list[int]:
    """Every calendar year in which (month, day) falls inside a regnal year.

    `reign_year_exact` answers with one year, and for every king but John one
    is all there is. John's years ran from one Ascension Day to the next, so
    they are not 365 days long: 16 John, 8 May 1214 to 27 May 1215, holds
    every day from 8 to 27 May TWICE, and 7 John, 19 May 1205 to 10 May 1206,
    holds no day from 11 to 18 May at all. `reign_year_exact` gives the first
    of two years and, for none, a day after the year had ended, and says
    neither. On 2026-12-14 the corpus held 35 acts of the Mays of 1204 and
    1215 in the Mays before them by the first of those answers
    (`etl.regnalturnover --ascension`).

    [] is a day or a number misread, [y] a date, and [y, y + 1] a question
    only the roll's own order or its page can answer. A number past the reign's
    end gives [] here as it gives None there: there was no 20 John."""
    from etl import jdate
    if not month or not day or reign_year_exact(reign, regnal, month,
                                                day) is None:
        return []
    start, nxt = regnal_start(reign, regnal), None
    if start is not None:
        nxt = regnal_start(reign, regnal + 1)
    if nxt is None:
        return []
    return [y for y in (start[0], start[0] + 1)
            if start <= (y, month, day) < nxt and jdate.is_valid(y, month, day)]


def regnal_of_date(reign: str, year: int | None, month: int | None,
                   day: int | None) -> int | None:
    """Which regnal year of `reign` holds this date — the inverse of
    `reign_year_exact`, and the direction that has exactly one answer.

    `etl.headrefusal.regnal_of` asks a weaker question of a calendar YEAR
    alone and says so in its own docstring: two regnal years touch every
    calendar year and only the month and day can choose between them. Given
    all three there is one answer and no candidates to choose among, which is
    what lets `etl.regnalmisread` correct a regnal number that belongs to no
    part of the reign without preferring one reading over another.

    It answers by walking the same `regnal_start` the parsers date by and
    confirming through `reign_year_exact`, so the two directions cannot come
    to disagree about one entry. A date the reign does not cover — before the
    accession, or after the last year the reign's own table gives it —
    answers None rather than a number that king never had.

    The walk is bounded by the reign's own length rather than by a constant:
    a reign that ran `hi - lo` calendar years cannot have more than two more
    regnal years than that."""
    if not year or not month or not day:
        return None
    lo, hi = accession_year(reign), _end_year(reign)
    if lo is None or hi is None:
        return None                      # a reign neither table knows
    for n in range(1, hi - lo + 3):
        start = regnal_start(reign, n)
        nxt = regnal_start(reign, n + 1)
        if start is None or nxt is None:
            return None
        if (year, month, day) < start:
            return None                  # before this reign began
        if (year, month, day) < nxt:
            return n if reign_year_exact(reign, n, month, day) == year else None
    return None



# Henry VI's readeption. He was restored from 3 October 1470 to 11 April 1471,
# and his clerks dated those months as his 49th year, so a day inside them is
# no day of Edward IV's reign whatever row it is filed under (245 acts of the
# readeption are filed under Edward IV), and Henry VI's own first reign ends on
# 4 March 1461 in `reign_bounds`.
READEPTION = ("1470-10-03", "1471-04-11")


def regnal_of_day(reign: str | None, iso: str | None) -> int | None:
    """The regnal year of `reign` that a stated day falls in, or None.

    The question asked of an entry whose roll's own figure was never read:
    its date is known, its king is known, and the regnal year is the one the
    date sits in. `etl.regnalfromdate` writes the answer into
    `entries.regnal_year` and marks it `regnal_year_from_date`, because it is
    the date restated and never a second witness to it.

    It walks `regnal_start` forward and stops at the first year whose next
    start lies after the day, inside the reign's own first and last day
    (`reign_bounds`), so a day after a deposition or before an accession has
    no answer. It does not confirm through `reign_year_exact` the way
    `regnal_of_date` does, and King John is the reason: his years run from one
    Ascension Day to the next, so the weeks between the two feasts' days occur
    twice in one regnal year and the inverse cannot say which calendar year
    "18 May, 5 John" is, while the day, given whole, lies in one regnal year
    only. 18 May 1204 is in 5 John (Ascension 1203 was 15 May, Ascension 1204
    3 June), and `regnal_of_date` refuses it; for every other reign the two
    answer alike, which `etl/tests/test_the_regnal_year_from_its_date.py`
    checks day by day. A day of the readeption is Henry VI's 49th year, and
    no other reign's. (Written by a stopped run of 2026-10-26, `d8609584`.)"""
    if not reign or not iso or len(iso) < 10:
        return None
    bounds = reign_bounds(reign)
    if bounds is None:
        return None
    day = iso[:10]
    if READEPTION[0] <= day <= READEPTION[1]:
        if reign != "hen6":
            return None
    elif not (bounds[0] <= day <= bounds[1]):
        return None
    try:
        ymd = (int(day[:4]), int(day[5:7]), int(day[8:10]))
    except ValueError:
        return None
    lo, hi = accession_year(reign), _end_year(reign)
    if lo is None or hi is None:
        return None
    for n in range(1, hi - lo + 3):
        start, nxt = regnal_start(reign, n), regnal_start(reign, n + 1)
        if start is None or nxt is None or ymd < start:
            return None
        if ymd < nxt:
            return n
    return None

def accession_year(reign: str) -> int | None:
    """Accession (calendar) year of a reign — the chronological key that lets a
    volume's per-page reign detection move *forward only*. Patent rolls are
    chronological, so a running-head misread to an earlier king ("EDWARD IV" ->
    "EDWARD I") can be rejected instead of fabricating a centuries-off date."""
    if reign in _ACCESSION:
        return _ACCESSION[reign][0]
    m = MONARCHS.get(reign)
    return int(m.reign_start[:4]) if m else None


def accession_month(reign: str) -> int | None:
    """Accession month of a reign — `accession_year`'s sibling, for a caller
    that needs to place a date against a reign boundary finer than the year
    alone (etl.aalt.parse_papal derives which reign a Roman-calendar day falls
    in, and a date in the accession year but before the accession month is the
    reign before). Read from the same two tables as `accession_year`, so the
    two can never disagree about which reign started when."""
    if reign in _ACCESSION:
        return _ACCESSION[reign][1]
    m = MONARCHS.get(reign)
    return m.accession_md[0] if m else None


def covers_year(reign: str, year: int | None) -> bool:
    """Does any regnal year of this reign touch this calendar year?

    The cheap half of checking a running head against itself. A head prints
    both its regnal number and the calendar year of the page ("36 EDWARD
    HI.— PARTI. 1361."), and either can be misread. When the two disagree,
    this says which of them is even possible: a printed year outside the
    reign altogether is the corrupt one, and the regnal number beside it
    still stands. Measured over the 223 heads in this corpus whose two
    numbers disagree, 51 fail here — the year is the misread side — and 172
    do not, which is a genuine contradiction between two numbers the same
    line prints.

    Both bounds inclusive, and the reign's last year counts: a reign and its
    successor share the calendar year of the accession."""
    if year is None:
        return False
    lo, hi = accession_year(reign), _end_year(reign)
    return lo is not None and hi is not None and lo <= year <= hi


KNOWN_REIGNS = set(MONARCHS) | set(_ACCESSION)

# Every reign this project knows, in the order they happened, read off their own
# accession years so there is no second table to fall out of step. Edward V and
# Richard III both acceded in 1483; the tie is broken by code, and they are
# adjacent either way.
REIGN_ORDER: list[str] = sorted(KNOWN_REIGNS,
                                key=lambda r: (accession_year(r) or 0, r))
_REIGN_INDEX = {r: i for i, r in enumerate(REIGN_ORDER)}


def reign_adjacent(a: str, b: str, span: int = 1) -> bool:
    """True if two reigns are the same, or `span` accessions apart or fewer.

    A volume prints one reign's records and often straddles one accession: a
    writ of the dying king, the inquisition returned under his successor. It
    does not straddle four. So this is the test for whether a date read inside
    a record can belong to the same proceedings as the page it is printed on:
    "18 Henry III" on a page headed HENRY VII is 250 years adrift, and in that
    case it really is a slip in the printed book, not a reading of it."""
    ia, ib = _REIGN_INDEX.get(a), _REIGN_INDEX.get(b)
    return ia is not None and ib is not None and abs(ia - ib) <= span


# The running head names the king, and it is the only thing on the page that
# does. "A volume is one reign" is a convenient assumption and a false one: the
# Charter Rolls print 1226-1516 in six volumes, so most of them straddle an
# accession, and reading one against a single reign maps every regnal number
# onto that king's accession. Every Charter volume then came back spanning
# 1272-1371, which is the shape of the error, not of the rolls.
KING_ROMAN_RE = re.compile(r"\b(\d{1,2})\s+(EDWARD|HENRY|RICHARD)\s+([IVXLl]{1,4})\b")
ROMAN_ORDINALS = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7}
REIGN_OF = {("edward", 1): "edw1", ("edward", 2): "edw2", ("edward", 3): "edw3",
            ("edward", 4): "edw4", ("henry", 3): "hen3", ("henry", 4): "hen4",
            ("henry", 5): "hen5", ("henry", 6): "hen6", ("henry", 7): "hen7",
            ("richard", 2): "ric2", ("richard", 3): "ric3"}
# The kings' known absences abroad, as general history gives them (not read
# off a scan here), each a few days generous. `scripts/homonym_places.py
# --absences` asks the index about the places they point to (the index
# decides each), and `etl.inqmiscdate --witnesses` silences the itinerary
# on a day its king was abroad: the acts beside such a day are the
# regency's at home or the king's overseas, some of them filed at a
# homonym in Britain (Meilhan, Bazas).
ABSENCES = (
    ("John", "Poitou", "1206-06-07", "1206-12-12"),
    ("John", "Ireland", "1210-06-16", "1210-08-26"),
    ("John", "Poitou", "1214-02-09", "1214-10-15"),
    ("Henry III", "Brittany and Poitou", "1230-04-30", "1230-10-28"),
    ("Henry III", "Poitou and Gascony", "1242-05-09", "1243-09-25"),
    ("Henry III", "Gascony", "1253-08-06", "1254-12-27"),
    ("Henry III", "France", "1259-11-14", "1260-04-23"),
    ("Henry III", "France", "1262-07-14", "1262-12-20"),
    ("Henry III", "Boulogne", "1263-09-18", "1263-10-07"),
    ("Henry III", "Amiens", "1264-01-02", "1264-02-15"),
    ("Edward I", "the crusade, then Gascony", "1272-11-16", "1274-08-02"),
    ("Edward I", "Amiens", "1279-05-13", "1279-06-19"),
    ("Edward I", "Gascony", "1286-05-13", "1289-08-12"),
    ("Edward I", "Flanders", "1297-08-22", "1298-03-14"),
    ("Edward II", "Boulogne", "1308-01-22", "1308-02-07"),
    ("Edward II", "Paris", "1313-05-23", "1313-07-16"),
    ("Edward II", "Amiens", "1320-06-19", "1320-07-22"),
    ("Edward III", "Amiens", "1329-05-26", "1329-06-11"),
    ("Edward III", "France", "1331-04-04", "1331-04-20"),
    ("Edward III", "the Low Countries", "1338-07-16", "1340-02-21"),
    ("Edward III", "Sluys and Tournai", "1340-06-22", "1340-11-30"),
    ("Edward III", "Brittany", "1342-10-05", "1343-03-02"),
    ("Edward III", "Sluys", "1345-07-03", "1345-07-26"),
    ("Edward III", "Crécy and Calais", "1346-07-11", "1347-10-12"),
    ("Edward III", "Calais", "1355-10-26", "1355-11-12"),
    ("Edward III", "France", "1359-10-28", "1360-05-18"),
    ("Edward III", "Calais", "1360-10-09", "1360-11-01"),
    ("Richard II", "Ireland", "1394-10-02", "1395-05-15"),
    ("Richard II", "Calais", "1396-10-07", "1396-11-13"),
    ("Richard II", "Ireland", "1399-06-01", "1399-07-27"),
    ("Henry V", "France", "1415-08-11", "1415-11-16"),
    ("Henry V", "France", "1417-07-30", "1421-02-01"),
    ("Henry V", "France", "1421-06-10", "1422-08-31"),
    ("Henry VI", "France", "1430-04-23", "1432-02-09"),
    ("Edward IV", "France", "1475-07-04", "1475-09-28"),
    ("Henry VII", "France", "1492-10-02", "1492-11-17"),
)


def king_abroad(reign: str | None, iso: str | None) -> bool:
    """True where `ABSENCES` puts the king of `reign` (a code, "hen3") abroad
    on the ISO day `iso`."""
    if not reign or not iso:
        return False
    for king, _where, first, last in ABSENCES:
        name, _sp, numeral = king.partition(" ")
        code = (REIGN_OF.get((name.lower(), ROMAN_ORDINALS.get(numeral.lower())))
                if numeral else name.lower())
        if code == reign and first <= iso <= last:
            return True
    return False


# How many heads must name the new king before a switch commits. The king is
# almost always read correctly and only the numeral scatters ("III" -> "II"),
# so a lone head is a misread and four in a row is a reign.
REIGN_SWITCH_MIN = 4


def reign_of_head(match) -> str | None:
    """The reign a KING_ROMAN_RE match names, or None if the numeral is noise."""
    rom = ROMAN_ORDINALS.get(match.group(3).lower().replace("l", "i").strip("."))
    return REIGN_OF.get((match.group(2).lower(), rom)) if rom else None


# A king as a DATE names him, inside the prose rather than in the running head:
# "Writ, 10 Nov. 8 Edw. I.", "13 Henry VII", "2 Ric. III", "7 Edward". Mixed
# case, usually abbreviated, and the ordinal is the OCR's weakest token: the
# small roman capitals scatter ("III" -> "Ill" / "HI") or drop out entirely.
# Two groups: the king word, then the ordinal if it survived.
# The `[A-Za-z]{0,2}` is the scanner's noise, not a spelling: "9 EdwL II" is
# how one page prints "9 Edw. II", and without it the stray L was taken FOR the
# ordinal (L -> I) and the writ moved from 1316 to 1281.
KING_NAMED = (r"(Edw(?:ard)?|Hen(?:ry)?|Ric(?:hard)?)[A-Za-z]{0,2}\.?\s*"
              r"([IVXLl]{1,4})?")
# reign code -> the royal name it belongs to, inverted from REIGN_OF so the
# house test below and the code table can never drift apart.
HOUSE_OF: dict[str, str] = {code: house for (house, _n), code in REIGN_OF.items()}


def reign_named(king: str, roman: str | None, fallback: str | None = None) -> str | None:
    """The reign a DATE'S OWN WORDS name, or None if they cannot settle it.

    A volume is not one reign and neither is a page. The running head names the
    king whose roll is being printed; a date inside a record may name a
    different one, because the record recites an older title or an earlier
    writ. Reading "15 June, 19 Edward IV" against a Henry VII running head put
    it in 1504 instead of 1479, the same class of error the running-head
    tracker was built for, one level further in.

    So the date's own king wins whenever it is legible. When the ordinal is
    lost ("7 Edward"), the running head can stand in for it only if it names
    the SAME royal house, which is the case where the ordinal is redundant. An
    Edward named on a Henry's page cannot be resolved to a king at all, and
    returns None so the caller leaves the entry undated rather than guessing.
    """
    house = {"edw": "edward", "hen": "henry", "ric": "richard"}.get(
        (king or "").lower().strip(". ")[:3])
    if not house:
        return None
    n = ROMAN_ORDINALS.get((roman or "").lower().replace("l", "i").strip("."))
    code = REIGN_OF.get((house, n)) if n else None
    if code:
        return code
    return fallback if fallback and HOUSE_OF.get(fallback) == house else None


def is_forward(new: str, cur: str) -> bool:
    """True if `new` is the same or a later reign than `cur`.

    The rolls are chronological, so a head misread to an earlier king is a
    misread. Without this a stray "EDWARD I" in an Edward III volume would
    move a page of writs seventy years."""
    na, ca = accession_year(new), accession_year(cur)
    return na is not None and ca is not None and na >= ca


# A reign a volume really covers prints on a fifth of its heads or more; a
# misread king prints on one. Measured across the Charter Rolls, where the
# real reigns took 21-100% of the heads and every stray took under 1%.
MIN_HEAD_SHARE = 0.05


def seed_reign(text: str) -> str | None:
    """The reign a volume OPENS in, read from its own running heads.

    The earliest reign the heads attest, not the most frequent: a volume that
    opens in Henry III and runs into Edward I is mostly Edward I, and seeding
    it with Edward I would misdate everything printed before the accession."""
    counts: dict[str, int] = {}
    for m in KING_ROMAN_RE.finditer(text):
        code = reign_of_head(m)
        if code:
            counts[code] = counts.get(code, 0) + 1
    total = sum(counts.values())
    if not total:
        return None
    real = [r for r, n in counts.items() if n >= total * MIN_HEAD_SHARE]
    return min(real, key=lambda r: accession_year(r) or 0) if real else None


def reign_switches(text: str, seed: str) -> list:
    """(position, reign) for each point in a plain-text volume where the reign
    really changes, starting from `seed`.

    Confirmation and the forward-only rule are what make this safe to trust:
    the switch is recorded at the FIRST of the confirming heads, since that is
    where the new reign actually began, not where we became sure of it."""
    out = [(0, seed)]
    cur, pending, since, count = seed, None, 0, 0
    for m in KING_ROMAN_RE.finditer(text):
        code = reign_of_head(m)
        if not code or code == cur:
            pending, count = None, 0        # a current-reign head breaks the run
            continue
        if not is_forward(code, cur):
            continue
        if code != pending:
            pending, since, count = code, m.start(), 1
        else:
            count += 1
        if count >= REIGN_SWITCH_MIN:
            out.append((since, code))
            cur, pending, count = code, None, 0
    return out
