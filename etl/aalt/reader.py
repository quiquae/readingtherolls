"""Read a downloaded volume with the parser its own edition calls for.

Three editions of the same roll are in this corpus and they are not the same
document. The Record Office calendared most rolls into English, printing the
date in the margin ("Oct. 30. Westminster."), and etl.aalt.parse_calendar reads
that. The earliest volumes were printed in full Latin instead, with the date
inside the closing witness clause ("Teste rege apud Clarendon', xv. die
Decembris"), and etl.aalt.parse_latin reads that. Earlier still, the Record
Commission had the first rolls set as a DIPLOMATIC transcription, with the
clerk's own suspensions kept ("T. me ipo apud Westm. xxix. die Octobz, anno f.
ii. ix*."), and etl.aalt.parse_diplomatic reads that.

Nothing chose between them. Every caller in the pipeline imported
parse_calendar by name, so a Latin volume was read by a parser that cannot see
a Latin date and reported as empty. Six downloaded volumes, all of them Henry
III and all of them filling years this corpus does not otherwise hold, sat at
zero entries for that reason alone:

    patent_rolls_henry_iii/patentrollsreig02lytegoog     0 -> 3,119 writs
    patent_rolls_henry_iii/patentrollsreig00sirgoog      0 -> 2,365
    patent_rolls_henry_iii/patentrollsreig03lytegoog     0 -> 2,626
    close_rolls_henry_iii/closerollsreign00britgoog      0 -> 3,235
    close_rolls_henry_iii/closerollsofreig03grea         0 -> 3,103
    close_rolls_henry_iii/closerollsreign00stamgoog      0 -> 3,024

The edition is read off the text, not off the directory or the title, because
neither says: "Patent Rolls of the Reign of Henry III" is the title of both the
Latin volumes and the English ones that follow them in the same series.

Every one of these books also states the years it covers, and `printed_range`
reads that statement back. A date outside it is wrong by construction, whatever
produced it, so the range is what a caller checks a reading against before
trusting it.

    python3 -m etl.aalt.reader data/aalt/texts/*/*.txt
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

from etl import jdate
from . import (parse_calendar, parse_diplomatic, parse_escheat, parse_inq_misc,
               parse_latin, parse_papal, reigns)

# How many Latin witness-clause dates a volume must hold before it is read as a
# Latin edition. Measured over every downloaded volume: the six Latin editions
# carry 916 to 1,742 of them and no calendar date at all, while the largest
# incidental count anywhere else is 8 (a Lancashire family history quoting a
# writ). Any floor between those two is safe; this one sits an order of
# magnitude clear of each, so a volume is never reclassified by a quotation.
MIN_LATIN_CLAUSES = 50
# The same floor for the Record Commission's clauses, which are the Latin ones
# with the month contracted past recognition ("xxix. die Octobz"). Measured
# over all 286 downloaded volumes: the four Record Commission volumes carry
# 1,512 to 7,611 of them, and the largest count in any volume that is not one
# of them is 1,787, which is a Latin edition whose months are spelled out.
MIN_DIPLOMATIC_CLAUSES = 200
# So the count alone cannot separate them and the RATIO does. A clause the
# Record Commission printed is one etl.aalt.parse_latin cannot read, because
# the month is not spelled; a clause the Public Record Office printed is one
# both readers see. Measured, the Record Commission volumes carry 5.3 to 13.9
# contracted clauses for every spelled one and the Public Record Office's Latin
# volumes carry 1.03 to 1.39. This threshold sits clear of both.
DIPLOMATIC_RATIO = 3.0

LATIN = "latin"
CALENDAR = "calendar"
DIPLOMATIC = "diplomatic"
ESCHEAT = "escheat"
PAPAL = "papal"
INQ_MISC = "inq_misc"

# The running head of a Public Record Office page is the year alone on its own
# line, "1350.", above the writs enrolled in it. The Record Commission prints
# "A.D. 1225.]" instead, which etl.aalt.parse_diplomatic already reads.
_YEAR_HEAD_RE = re.compile(r"(?m)^[ \t]*(1[0-9]{3})[ \t]*\.?[ \t]*$")
# The title page, in Arabic numerals: "EDWARD III. VOL. IX. A.D. 1350-1354."
# The second year is sometimes printed short ("A.D. 1216-17").
_AD_TITLE_RE = re.compile(r"\bA\.?\s?D\.?\s*(1[0-9]{3})\s*[-\u2010-\u2015]\s*(\d{1,4})")
# Years outside this are not a medieval English roll's; they are the printer's
# own date, a library stamp, or a misread digit.
_YEAR_FLOOR, _YEAR_CEILING = 1150, 1600
# What share of a volume's running heads the longest unbroken run of years must
# hold before those heads are taken as the volume's own statement, unaided.
# Measured over the 158 downloaded Patent and Close volumes: the spine holds 82%
# of the heads or more in 153 of them, and in the five where it does not (80%,
# 53%, 34%, 17%, 9%) the heads are in pieces and the title page is the better
# witness. `patentrollsreig01lytegoog` is the one that matters: 224 of its 423
# heads make a run of 1240-1248, and its title page says 1232-1247.
_HEAD_SPINE = 0.80
# How much of a volume's own dated entries a printed range may exclude before
# the range, and not the volume, is the thing in doubt. Argued at `believable`.
_RANGE_DISBELIEF = 0.5


def edition(text: str) -> str:
    """Which edition this volume is, judged by the dates it actually prints.

    A calendar prints "Oct. 30."; a Latin roll prints "xxx. die Octobris"; a
    Record Commission transcript prints "xxix. die Octobz". Each is counted and
    the volume goes where its own dating clauses are, so a calendar that quotes
    a witness clause and a Latin roll that carries an English preface each stay
    themselves.

    The ESCHEAT edition is tested for first, and not by a date at all, because
    it prints none: the Calendarium Inquisitionum is an index and dates its
    sections by regnal year in a heading. Counted by the other three tests it
    has almost nothing of anything - 0 to 2 clauses of any kind in each of the
    eight scans - so it fell to the calendar reader by default and yielded
    between 0 and 17 entries a volume. What it does have is its own running
    head and its own section headings, and `etl.aalt.parse_escheat.is_escheat`
    weighs both.

    The PAPAL edition is tested next, for the same reason and the same way:
    the Calendar of Papal Registers dates its entries by the Roman calendar
    ("6 Kal. May.") under a running head that states the volume's own Vatican
    register ("REGESTA, VOL. IV."), neither of which any of the other three
    tests can read, so it too fell to the calendar reader by default - and
    was dated by it only where an entry's own PROSE happened to quote an
    English-style date by accident. `etl.aalt.parse_papal.is_papal` weighs the
    running head against a real count of Roman dates, the same two-signal
    caution `is_escheat` uses.

    The Record Commission's transcripts are tested for next, because their
    volumes hold Latin witness clauses too and would otherwise be read as Latin
    editions and mostly refused: the month those clauses print is not a month
    any of the other readers can spell.

    The Inquisitions Miscellaneous edition is tested for last of the four
    specialised readers, and again not by counting a date shape: it states
    its own date inline ("12 January 3 Henry III"), day before month, which
    `parse_calendar`'s month-before-day pattern cannot see and so this book
    fell to it by default too, empty of everything but the rare entry whose
    own prose happened to quote an English-style date by accident - the same
    failure the papal and escheat editions had before their readers existed
    (`etl.verify.py`'s own `A_LIFETIME` comment names this book, next to the
    Papal Registers, as one of the two series whose "raw text carries no
    year at all"). `etl.aalt.parse_inq_misc.is_inq_misc` weighs the book's
    own section banner against a real count of its numbered entries, the
    same two-signal caution `is_escheat` and `is_papal` use - measured
    against every volume in this corpus, it fires on exactly the two that
    are this book and no other."""
    if parse_escheat.is_escheat(text):
        return ESCHEAT
    if parse_papal.is_papal(text):
        return PAPAL
    if parse_inq_misc.is_inq_misc(text):
        return INQ_MISC
    latin = len(parse_latin.DATE_RE.findall(text))
    calendar = len(parse_calendar._DATE_RE.findall(text))
    contracted = sum(1 for _ in parse_diplomatic.DATE_RE.finditer(text))
    if (contracted >= MIN_DIPLOMATIC_CLAUSES
            and contracted > DIPLOMATIC_RATIO * max(latin, calendar)):
        return DIPLOMATIC
    if latin < MIN_LATIN_CLAUSES:
        return CALENDAR
    return LATIN if latin > calendar else CALENDAR


def _head_spine(text: str) -> tuple:
    """((first year, last year), heads in the run, heads in all), from the
    running heads a Public Record Office volume prints.

    The longest UNBROKEN run of years (`parse_diplomatic.longest_run`; the
    Record Commission's own range also bridges a gap of wanting rolls, which
    is not proved on these volumes and so not asked here), because a scanner's cheapest damage is a digit: the real years
    form a solid block with every year in it present and the misreads scatter
    (1851, 1922, 1601). Counting which run holds the most heads separates
    them without anyone deciding which digit was wrong."""
    years = [int(m.group(1)) for m in _YEAR_HEAD_RE.finditer(text)]
    years += [y for _pos, y, _hi in parse_diplomatic.head_years(text)]
    years = [y for y in years if _YEAR_FLOOR < y < _YEAR_CEILING]
    if not years:
        return (None, None), 0, 0
    run = parse_diplomatic.longest_run([(0, y, y) for y in years])
    if run[0] is None:
        return (None, None), 0, len(years)
    held = sum(1 for y in years if run[0] <= y <= run[1])
    return run, held, len(years)


def _title_range(text: str) -> tuple:
    """(first year, last year) as a Public Record Office title page states them.

    "A.D. 1216-17" is 1216 to 1217: the second year is printed short and is
    read as the smallest year above the first that ends in those digits, the
    same way the page heads are read."""
    m = _AD_TITLE_RE.search(text)
    if not m:
        return None, None
    lo, tail = int(m.group(1)), m.group(2)
    if len(tail) == 4:
        return lo, int(tail)
    step = 10 ** len(tail)
    hi = lo - lo % step + int(tail)
    while hi < lo:
        hi += step
    return lo, hi


def printed_range(text: str, ed: str | None = None) -> tuple:
    """The years this volume says it covers, on its own authority.

    Every one of these books states its range, and a date outside it is wrong
    by construction. That is the one check that catches a misread regnal
    number, a misread reign and a misread day at once, without anyone having to
    say which of the three it was.

    Two witnesses, and the stronger leads. The running HEADS are the spine: a
    year stands at the head of nearly every page, so they are hundreds of
    independent statements and the true ones form an unbroken block. The TITLE
    page is one statement, and one statement is one scan away from nonsense:
    `calendarpatentr18offigoog` prints its range as "A.D. 1840-1848" and its
    427 page heads say 1340 to 1343. So the title is used to widen the range
    only when the heads are in pieces, and is dropped when it does not touch
    them at all.

    The Record Commission volumes are handed to their own reader, which has a
    title page in Roman numerals to read and page heads in a different form,
    and which needs the answer to date anything at all. So is the Calendarium,
    whose title page states its KINGS rather than its years ("TEMPORIBUS REGUM
    HEN.III. ED.I. & ED.II.") and which heads its pages with a record number
    and a county, exactly the case `believable` measured and could not gate.

    So is the papal calendar, for a reason this function's own two witnesses
    would fall into: its running head states a Vatican REGISTER number
    ("REGESTA, VOL. IV."), not a calendar year, so the head spine above finds
    nothing to count at all, and its title search would have to fall back to
    the TITLE alone unbounded - which, on the one volume whose own title page
    did not survive scanning, reached past the whole book into a "CATALOGUE OF
    ... RECORD PUBLICATIONS" in the back matter and read a wholly unrelated
    series' "A.D. 1558-1579" as this book's own span.
    `etl.aalt.parse_papal.printed_range` reads the same "A.D. NNNN-NNNN"
    statement, bounded to before its own calendar body starts, which is what
    keeps that page from ever being reached.

    So is the Inquisitions Miscellaneous calendar, whose running head states
    the book's own name on every page, never a year, so the head spine finds
    nothing here either - and whose title page, verified against both
    volumes this project holds, never states a span at all (one gives no
    year anywhere in its preface, the other states only where it ENDS).
    `etl.aalt.parse_inq_misc.printed_range` looks for the same "A.D.
    NNNN-NNNN" statement in case a volume this project has not read ever
    prints one, and returns (None, None) precisely because neither of these
    two does.

    (None, None) when the volume makes no legible statement: then there is no
    gate, and a caller is told that rather than given a guess."""
    ed = ed or edition(text)
    if ed == ESCHEAT:
        return parse_escheat.printed_range(text)
    if ed == PAPAL:
        return parse_papal.printed_range(text)
    if ed == INQ_MISC:
        return parse_inq_misc.printed_range(text)
    if ed == DIPLOMATIC:
        return parse_diplomatic.printed_range(text)
    (lo, hi), held, total = _head_spine(text)
    t_lo, t_hi = _title_range(text)
    if lo is None:
        return (t_lo, t_hi) if t_lo and t_hi and t_hi >= t_lo else (None, None)
    if t_lo and t_hi and t_hi >= t_lo and held < _HEAD_SPINE * max(1, total):
        # the heads are fragmented, so the title page is the better witness;
        # taken together, never instead, because it is the heads that are many
        if t_lo <= hi and t_hi >= lo:            # and only if the two touch
            return min(lo, t_lo), max(hi, t_hi)
    return lo, hi


def believable(span: tuple, rows: list) -> bool:
    """Is this range the book's, or is it something the reader misread?

    A printed book does not misdate most of itself. A range that says it does is
    the thing in doubt, and acting on it would withdraw the volume's dates
    wholesale.

    Measured over the 126 ingested volumes whose range this reader can read at
    all: the rolls whose books head their pages with a YEAR run from 0% to 46%
    of their dated entries falling outside it, and the Inquisitions run from 87%
    to 100%, all sixteen of them, because those books head their pages with a
    record number and a county and the run of years this reader looks for is not
    there to find. Nothing lands between 46% and 87%.

    So a range that would exclude half a volume is refused, and the caller is
    told there is no range rather than handed one that would empty the book."""
    lo, hi = span
    if lo is None or hi is None:
        return False
    dated = [y for y in (year_of(r) for r in rows) if y is not None]
    if not dated:
        return True                    # nothing to contradict it
    out = sum(1 for y in dated if not (lo <= y <= hi))
    return out < _RANGE_DISBELIEF * len(dated)


def year_of(row: dict) -> int | None:
    """The year an entry is dated to, read off the date the corpus will hold.

    `entry_date` and not `year`, because the parsers do not agree about `year`:
    etl.aalt.parse_latin fills it only when the writ states its own regnal year
    and leaves it None for a date it took from a running head, so 427 dated
    entries of one Close Roll carry a date and no year. `entry_date` is the
    field the corpus indexes, sorts and searches on, so it is the one a check
    has to read or the check will pass what the corpus will show."""
    date = row.get("entry_date")
    if date and str(date)[:4].isdigit():
        return int(str(date)[:4])
    return int(row["year"]) if row.get("year") else None


def outside(rows: list, span: tuple) -> list:
    """The entries whose date falls outside the volume's own printed range.

    Wrong by construction: the book says which years it holds. An empty list
    where a range was found is the only way a caller can know the reading is
    sound; no range found means no check was possible, and that is reported as
    itself rather than as a pass."""
    lo, hi = span
    if lo is None or hi is None:
        return []
    return [r for r in rows
            if (y := year_of(r)) is not None and not (lo <= y <= hi)]


def undate(row: dict) -> dict:
    """The same entry with its date withdrawn, and the printed words kept.

    An unreadable date yields no date. What the page actually printed stays in
    `raw_date_text`, because that is the evidence and it is not in doubt; what
    the reader made of it is, and a wrong date is worse than none. The entry
    itself is never dropped: the writ is real and a reader can still find it by
    its words."""
    row.update({"entry_date": None, "year": None, "month": None,
                "regnal_year": None, "date_confidence": "uncertain"})
    return row


def settle_regnal_years(rows: list, span: tuple) -> dict:
    """Redo the regnal arithmetic with the day supplied, and say what changed.

    A regnal year turns on the day the king acceded, not at the start of the
    month he acceded in, and etl.aalt.reigns says so: `reign_year` places a
    date by its month alone and `reign_year_exact` is "the same rule with one
    more fact". Two of the three parsers here reach for the month-only rule, so
    every writ enrolled in the days between the first of the accession month
    and the anniversary itself came out a year early. Measured over the 23,764
    entries that state their own regnal year, 763 land in that window: 692 in
    Henry III's October, whose 28th is his anniversary, and 71 in Edward II's
    July, whose 8th is his. Not one falls on or after the anniversary, which is
    what says this is the boundary and not a disagreement about numerals.

    So inside that window the day-exact answer is taken, provided the book's own
    covers still hold it. Outside it, a stated regnal year that disagrees with
    the date is two witnesses contradicting each other and neither can be
    preferred without reading the page: 43 such entries keep the date the
    parser read, because the running head it came from is real evidence, and
    lose the confidence and the regnal claim, because the corpus should not
    advertise a year it cannot stand behind. A regnal number that belongs to no
    part of the reign is refused outright and the entry is left undated."""
    counts: dict = {"agree": 0, "corrected": 0, "contradicted": 0, "refused": 0}
    lo, hi = span
    for r in rows:
        date, regnal, reign = r.get("entry_date"), r.get("regnal_year"), r.get("reign")
        if not date or not regnal or not reign or len(str(date)) < 10:
            continue
        try:
            year, month, day = int(date[:4]), int(date[5:7]), int(date[8:10])
        except ValueError:
            continue
        exact = reigns.reign_year_exact(reign, regnal, month, day)
        if exact is None:                     # not a year this reign ever had
            undate(r)
            counts["refused"] += 1
        elif exact == year:
            counts["agree"] += 1
        elif (_in_turnover(reign, regnal, month, day)
              and (lo is None or lo <= exact <= hi)
              and jdate.is_valid(exact, month, day)):
            r["entry_date"] = jdate.iso(exact, month, day)
            r["year"] = exact
            counts["corrected"] += 1
        else:
            r["date_confidence"] = "uncertain"
            r["regnal_year"] = None
            counts["contradicted"] += 1
    return counts


def _in_turnover(reign: str, regnal: int, month: int, day: int) -> bool:
    """Is this date in the days the month-only rule cannot place?

    The stretch from the first of the accession month to the anniversary
    itself, which belongs to the regnal year that is ending. John is why this
    is asked of `reigns` rather than tabulated: his years ran Ascension to
    Ascension, so his boundary wanders five weeks across May."""
    start = reigns.regnal_start(reign, regnal)
    return bool(start) and month == start[1] and day < start[2]


def read(text: str, identifier: str, reign: str = "auto",
         split: bool = False) -> tuple:
    """(entries, edition, printed range): one volume, read out once.

    Three questions are asked of every volume and each of them costs a pass
    over several megabytes of text. Asking them separately means asking the
    same question twice: which edition this is, which the parser router needs
    and the caller wants to report, and what years the book covers, which the
    date settling needs and the caller checks against. So they are answered
    together and handed back together.

    `reign` is passed through as given; "auto" lets each parser read the king
    off the volume's own running heads rather than trusting a caller's guess."""
    ed = edition(text)
    span = printed_range(text, ed)
    if ed == ESCHEAT:
        rows = parse_escheat.parse_text(text, identifier=identifier,
                                        reign=reign)
    elif ed == PAPAL:
        rows = parse_papal.parse_text(text, identifier=identifier, reign=reign)
    elif ed == INQ_MISC:
        rows = parse_inq_misc.parse_text(text, identifier=identifier, reign=reign)
    elif ed == DIPLOMATIC:
        rows = parse_diplomatic.parse_text(text, identifier=identifier,
                                           reign=reign)
    elif ed == LATIN:
        rows = parse_latin.parse_text(text, reign=reign, identifier=identifier)
    else:
        rows = parse_calendar.parse_volume(text, identifier, reign=reign,
                                           split=split)
    if not believable(span, rows):
        span = (None, None)            # a range the book itself contradicts
    # PAPAL rows never carry a regnal_year (etl.aalt.parse_papal derives their
    # reign FROM the date, never the other way round - see that module's
    # docstring, "The regnal-year trap"), so settle_regnal_years is a no-op on
    # every one of them: it only ever touches a row that has both a
    # regnal_year and a reign.
    settle_regnal_years(rows, span)
    return rows, ed, span


def parse_text(text: str, identifier: str, reign: str = "auto",
               split: bool = False) -> list[dict]:
    """Every entry in one volume, read by the right parser for its edition,
    with the regnal arithmetic settled against the years the book covers.

    The entries alone, for the callers that want nothing else; `read` answers
    the other two questions at the same time and without a second pass."""
    return read(text, identifier, reign=reign, split=split)[0]


def parse_file(path: str, identifier: str | None = None, reign: str = "auto",
               split: bool = False) -> list[dict]:
    """The identifier defaults to the file's own name, which is how acquire
    stores a volume, so provenance survives without being restated."""
    ident = identifier or os.path.splitext(os.path.basename(path))[0].replace(
        "_djvu", "")
    with open(path, encoding="utf-8", errors="replace") as f:
        return parse_text(f.read(), ident, reign=reign, split=split)


def pick(paths, roll: str = "", quiet: bool = False) -> list:
    """One scan per printed book, chosen on what each scan really holds.

    The choosing is etl.aalt.pickscan's and none of it is repeated here: the
    same ranking, the same keeper, the same accounting of what retiring the
    others would cost. What is different is who read the files. pickscan's own
    --dir mode reads every scan with the English calendar parser, so a volume
    printed in Latin or set by the Record Commission tallies zero entries, zero
    words and a span of (0, 0). Two such scans then "overlap" completely,
    because two empty spans do, and the pass groups unrelated books together
    and keeps one of them on a coin toss it reports as a near tie.

    Measured on the volumes this corpus holds, that is not a hypothetical: the
    nine downloaded Close Rolls of Henry III are six separate printed books and
    read by the calendar parser they came back as one group of two scans with
    one keeper, which would have dropped five books.

    Two scans are of one book when they carry the same PRINTED range, not when
    the dates the parser recovered from them happen to overlap. The range is
    the book's own statement and a second scan of it says exactly the same
    thing; a parsed span is the reading's, and these readings spill. Grouped on
    the parsed spans the same nine scans still collapsed into five groups, one
    of them holding 1227-1231, 1231-1234 and 1234-1237 together, because
    `closerollsofrei03grea` prints 1234 to 1237 and dated writs 1225 to 1238.
    Where a scan states no legible range, its parsed span stands in, because
    something has to.

    A date outside the book's own covers is withdrawn before any of this is
    counted, which is what lets pickscan's ranking see the difference. It ranks
    on words in DATED entries, on the argument that a scan which read 900 writs
    and dated 300 has lost the column the date lives in; a scan that dated them
    all to years the book does not cover has lost the same thing and should be
    charged the same way. Two scans of the Close Rolls for 1307-1313 settled it:
    one dates 228 of its entries outside those years and the other 16, and
    ungated the first was kept, on a margin of 1.73%."""
    from . import pickscan

    def read_scan(path):
        """(the rows a tally wants, the range the book prints)."""
        with open(path, encoding="utf-8", errors="replace") as f:
            rows, _ed, span = read(
                f.read(), os.path.splitext(os.path.basename(path))[0])
        for r in outside(rows, span):
            undate(r)
        return [(r.get("entry_date"), r.get("entry_text") or "")
                for r in rows], span

    scans = []
    for path in paths:
        try:
            rows, span = read_scan(path)
            got = pickscan.tally(rows)
            got["note"] = "" if span[0] else "no printed range on the page"
            if span[0]:
                got["span"] = span
        except Exception as exc:                   # a scan we cannot read
            got = pickscan.tally([])
            got["note"] = str(exc)[:80]
        got.update({"identifier": os.path.splitext(os.path.basename(path))[0],
                    "roll": roll, "at": path})
        scans.append(got)
    # Read a second time rather than held, the way pickscan does it: only the
    # scans in a contested group are ever asked for their entries again.
    return pickscan.judge(
        scans, pickscan._lazily(lambda p: pickscan.index(read_scan(p)[0])),
        lambda a, b: (pickscan.overlap(a["span"], b["span"])
                      >= pickscan.SAME_VOLUME_OVERLAP), quiet=quiet)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.reader", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="volume text file(s), globs allowed")
    ap.add_argument("--reign", default="auto")
    ap.add_argument("--split", action="store_true")
    ap.add_argument("--jsonl-dir", default=None,
                    help="write <identifier>.jsonl per volume here, ready for"
                         " etl.aalt.ingest")
    ap.add_argument("--drop-outside", action="store_true",
                    help="write no date for an entry dated outside the years"
                         " the volume says it covers")
    ap.add_argument("--pick", default=None, metavar="CSV",
                    help="instead of reading each volume out, group these"
                         " scans by the printed book they are of and propose"
                         " one per book into CSV (etl.aalt.pickscan's"
                         " judgement, this module's parsers)")
    ap.add_argument("--roll", default="", help="roll code for --pick rows")
    args = ap.parse_args(argv)

    paths = sorted(p for pat in args.paths for p in glob.glob(pat)) or args.paths
    if args.pick:
        from . import pickscan
        rows = pick(paths, args.roll)
        merged, extra = pickscan.merge_decisions(args.pick, rows)
        pickscan.write_decisions(args.pick, merged, extra)
        keep = pickscan.chosen(rows)
        print(f"{len(rows)} scans of {len(keep)} books -> {args.pick}",
              file=sys.stderr)
        print("nothing has been deleted: these are proposals", file=sys.stderr)
        for ident in keep:
            print(ident)
        return 0
    if args.jsonl_dir:
        os.makedirs(args.jsonl_dir, exist_ok=True)
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        ident = os.path.splitext(os.path.basename(path))[0]
        rows, ed, span = read(text, ident, reign=args.reign, split=args.split)
        bad = outside(rows, span)
        if args.drop_outside:
            for r in bad:
                undate(r)
        # `year_of` and not `entry_date`, because that is this module's own
        # definition of the year an entry is dated to and it is what `outside`
        # and `believable` are measured with. The escheat edition dates every
        # row and writes no entry_date, having no day to write, and counted on
        # entry_date alone a volume of it reported 4,169 entries and none dated.
        dated = [r for r in rows if year_of(r) is not None]
        years = sorted({year_of(r) for r in dated})
        if args.jsonl_dir:
            out = os.path.join(args.jsonl_dir, f"{ident}.jsonl")
            with open(out, "w", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{ed:10} {ident[:40]:40} {len(rows):6} entries,"
              f" {len(dated):6} dated"
              + (f", {years[0]}-{years[-1]}" if years else ", undated")
              + (f", printed {span[0]}-{span[1]}, {len(bad)} outside"
                 if span[0] else ", printed range unreadable"),
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
