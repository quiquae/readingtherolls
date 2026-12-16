"""Read the Calendar of Papal Registers, whose date is Roman and whose year is
a running head, not a margin an English calendar prints or a witness clause a
Latin roll closes with.

What the page looks like
-------------------------
The *Calendar of Entries in the Papal Registers relating to Great Britain and
Ireland* (H.M.S.O., 1893-) is an English calendar, printed the way the Patent
and Close Rolls are: a date, a place and a summary of the letter's contents.
What differs is the date itself. A papal letter is dated by the Roman
calendar's Kalends, Nones and Ides, and the calendar keeps that:

    6  Kal.  May.        Exemplification and confirmation of an exchange made
    St.  Peter's,  Rome. between Walter archbishop of Rouen and king Richard
    (f.  26  d.)          of the manor of Andeli ...

    [8  Kal.  May.]       Inhibition to the archbishop, on complaint by the
    St.  Peter's,  Rome.  prior and convent of Canterbury, from building a
    (f.  23.)             new chapel at Lambeth ...

"6 Kal. May." is not the 6th of May: it is the sixth day counted INCLUSIVELY
backward from the Kalends (the 1st) of May, which is 26 April. `roman_day`
does that arithmetic for Kalends, Nones (the 5th of the month, or the 7th in
March, May, July and October) and Ides (the 13th, or the 15th in those same
four months), the same inclusive-counting rule Rome used for all three.

The CALENDAR YEAR is not restated on every entry. It is printed as a bare
"1198." wherever it changes and again at the top of most pages that are still
in it - functionally the same running head `etl.aalt.reader._YEAR_HEAD_RE`
already reads on the Public Record Office's Patent and Close volumes, just
carried here rather than reused, because this module must not import
`etl.aalt.reader` (which imports every edition reader, this one included).
A PONTIFICAL year also appears ("1 INNOCENT III.", "8 BONIFACE IX."), less
often, and it is read nowhere in this module - see "The regnal-year trap"
below for why.

Why the three existing readers see nothing
-------------------------------------------
`etl.aalt.reader.edition` tries each of them and none fits:

  * `parse_calendar` wants a date that opens "Oct. 30." - an English month
    name and a plain day. It finds a handful of these by accident, where an
    entry's own PROSE happens to cite a transaction "on October 16, 1197", and
    reads those as if they were the entry's own dateline. The real dateline,
    "6 Kal. May.", it cannot see at all.
  * `parse_latin` wants "xv. die Decembris" - a Roman numeral, the word
    "die", and a Latin month spelled out. This calendar is English prose with
    an English-abbreviated Roman date ("Kal.", "Non.", "Id." + "May"/"Jan."),
    which matches neither the day-then-"die"-then-month shape nor the Latin
    month list.
  * `parse_diplomatic` wants the same "die" clause in the Record Commission's
    contracted spelling. Same mismatch, for the same reason.

Even a date recognised by accident could not be dated: every regnal-year
reader in this package (`parse_calendar`, `parse_latin`, `parse_diplomatic`)
resolves a year through `etl.parsing.REGNAL_KING_ALT` or
`etl.aalt.reigns.KING_ROMAN_RE`, which know Edward, Henry and Richard. A
heading that says "1 INNOCENT III." names a pope, not a king, and none of
those patterns can read it. So the diagnosis is not "the date is hard to
parse" - it is that neither the date's own grammar nor its year's authority
is one any reader here already knows, and each has to be built fresh.

The OCR trap: margins batch before their text
-----------------------------------------------
The printed page sets the marginal column (date, place, folio) beside the
FIRST line of the entry it belongs to. Some scans keep that adjacency in the
flattened text - `[8 Kal. May.]` opens the very line "Inhibition to the
archbishop ..." continues on. Others do not: Google's column detection
sometimes reads several marginal columns in a row before it reads any of
their entries' text, so the flattened order is

    date1 place1 folio1  date2 place2 folio2  ...  dateN placeN folioN
    text1  text2  ...  textN

with the WHOLE run of margins ahead of the WHOLE run of texts they belong to.
A reader that pairs "the next date" with "the next paragraph of text" get
this right when N=1 and wrong whenever N>1: the run of margins is not,
count for count, the same length as the run of paragraphs that follows it,
because the book also splits one entry into two or more PARAGRAPHS on
occasion (a continuation clause, a citation printed on its own line) that
carry no date of their own. Paired positionally, that surplus paragraph
steals the date meant for the entry after it, and every entry from there to
the end of the batch is off by one.

So this module does not pair by position. Each paragraph (the flattened
text's own unit, split on a blank line) is classified as MARGIN - short,
recognisably a date/place/folio/running-head fragment - or PROSE - long
enough to be a letter's summary. Every date a margin paragraph carries is
queued, oldest first. Every run of CONSECUTIVE prose paragraphs is closed
against however many dates are sitting in the queue at the moment the run
began: if the run holds more paragraphs than there are dates waiting, the
SHORTEST paragraphs in it are folded into a neighbour before anything is
paired off, because a continuation clause is reliably shorter than a second
genuine act - and folding under-splits rather than mis-dates, which is the
safer of the two failures. Only then does each remaining paragraph take the
oldest unclaimed date. A run with nothing queued for it - the state entries
0 and 1 of every volume are in, before any date has been read yet - is left
undated rather than borrowing a date that belongs to what comes later.

The Kalends/Nones/Ides token is not the only thing that can open this queue.
A handful of entries carry only a bracketed, dayless month ("[March.]") where
the editors could not read a day at all; read as nothing, that paragraph's
own place in the queue is skipped and the FOLLOWING entry's real date is
stolen by the one before it. So a bracketed bare month claims a queue slot
the same way a Kalends/Nones/Ides token does, and simply carries no day when
it is drained.

A stray "1300." two pages into a book stated "A.D. 1362-1404" is not a
second Renaissance pope; it is a misread "1390." (or similar) - the scanner's
cheapest kind of damage, a wrong digit, on the one four-digit token that
governs every entry's year until the next one. Trusting every such line
blindly moves a run of entries a century off. `etl.aalt.reader._head_spine`
guards the same signal on the Public Record Office volumes by keeping only
the longest unbroken run of CONSECUTIVE years and discarding the rest as
noise - which does not fit here, because a single volume of this calendar can
run 106 years (vol. I, 1198-1304) and the year a bare line states is not
printed on every one of them, so no run of consecutive years that long
survives intact. What does survive is the volume's own title page, which
states its span in Arabic numerals ("A.D. 1198-1304.") and is wrong by more
than the width of a page number only when the whole page is unreadable. So a
year line is trusted here when it falls within the title's own stated span
(widened by ten years either side, because a volume's true content can run
a little past what its title claims, as it does on the one volume this
project has independently verified against its own page heads) and refused
otherwise, catching the "1300." and every stray like it without narrowing a
genuinely long volume down to whichever decade happened to repeat its year
line most densely.

The regnal-year trap
---------------------
`etl.aalt.reader.settle_regnal_years` runs on every row this package
produces and re-derives a date from `regnal_year` + `reign` whenever both are
set, on the assumption - true of every OTHER reader here - that
`regnal_year` is the ENGLISH king's regnal number. If this module wrote a
pope's regnal year into that column next to an English `reign` code (because
the site organises every series by English reign, see below), that function
would compute what "Innocent III's year 2" means as a regnal year of
whichever English king the row was filed under, find it does not match the
year this module actually computed, and downgrade a correctly, honestly
resolved exact date to `uncertain` for no reason connected to the date at
all. So `regnal_year` is NEVER written here, on any row, for any reason: this
module has no English regnal number to state, and the pontifical one is not
that number. The pontificate is still evidence, and it survives in
`raw_date_text` as the book prints it; it is simply never asked to settle a
date the way a king's regnal year does elsewhere in this package.

Papal letters are not royal acts, but they still need a reign
----------------------------------------------------------------
`etl.itemtypes.NON_CROWN_SERIES` already says papal entries "fall inside a
reign without being acts of it" - the pope issued the letter, not the king -
and the site still organises its whole 1199-1509 span by English reign, so
every entry needs one to be found by. This module supplies it the opposite
way round from every other reader here: instead of reading a king's own
regnal year off the page, `reign_of_date` looks up which reign was sitting on
the English throne on the exact day this module has already computed, via
`etl.aalt.reigns.REIGN_ORDER`. A letter of 1198, the year before John's
accession, gets no reign at all rather than a wrong one; the same choice
`etl.aalt.reigns.reign_year` makes for a regnal number a king never reached.

Petitions to the Pope: a different book, not read here
----------------------------------------------------------
One of the volumes this project holds is not the calendar above at all. The
*Calendar of Entries in the Papal Registers: Petitions to the Pope* (vol. I,
1342-1419) prints the SAME Roman dates, but at the CLOSE of each entry, in the
pope's own reply ("Granted. Avignon, 7 Id. Nov."), often standing in for the
day with "Dated as above" - carrying a date forward the way a witness clause
does, not stating one in the margin. Reading it with this module's queue
would misfire in both directions: dates would attach to the petition BEFORE
the one that states them, and "Dated as above" would be read as a fresh,
undated entry rather than a carried one. It is a real gap and a real book,
and it would need its own reader, built the way `parse_latin`'s "Teste ut
supra" carry-forward is; nothing here attempts it. `is_papal` refuses it by
its own running head, "PETITIONS, VOL. ###." rather than "REGESTA, VOL.
###." - a signal specific enough that the volume carries zero of the one this
module looks for and 382 of its own.

    python3 -m etl.aalt.parse_papal data/aalt/texts/papal_registers*/*.txt
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

from etl import itemtypes, jdate
from etl.aalt import folios, reigns
from etl.dates import MONTH_ALT, month_number
from etl.urls import ia_details

# Read once: the derivation is a file, and this parser runs over fourteen
# volumes a paragraph at a time.
_MARKERS = folios.load()

# --- routing: is this volume the Calendar of Papal Registers ("Letters")? --

# "REGESTA, VOL. ###." (or "REGrESTA"/"KEGESTA"/"YOL", the scanner's own
# spellings) is the running head of every page of the real calendar - the
# Vatican manuscript register a page's entries are drawn from, printed above
# "LATERAN"/"VATICAN"/"AVIGNON" or alone. Measured over the 316 texts this
# corpus holds: the fourteen Letters scans of this series carry it 119 to 373
# times, no scan of any OTHER series carries it more than 0 times, and the
# one Petitions volume this project also holds - the same overall book, a
# different sub-series, see the module docstring - carries it 0 times too and
# would otherwise be misread by this module's own queue.
_REGESTA_RE = re.compile(r"[RKE]EG[Rr]?ESTA,?\s*(?:VOL|YOL|EOL)\b", re.I)
# The Petitions volume's own head, "PETITIONS, VOL. XXVIII.", printed 299 times
# in the one scan of it this project holds and 0 times in any other text here.
# It is the SAME series and the same editors; only the sub-series differs, and
# only the position of the date differs with it (see `_parse_petitions`).
_PETITIONS_RE = re.compile(r"PETITI[O0]NS,?\s*(?:VOL|YOL|EOL)\b", re.I)
# Either head is this book. Kept as one pattern because three things ask the
# same question of it: `is_papal` (is this the book?), `_CAL_START_RE` (where
# does the calendar begin?) and `title_range` (which is bounded to before it).
_HEAD_RE = re.compile(f"(?:{_REGESTA_RE.pattern}|{_PETITIONS_RE.pattern})", re.I)
MIN_REGESTA_HEADS = 20
# A second, independent signal, the same way `etl.aalt.parse_escheat.is_escheat`
# asks two questions rather than one: the running head says this IS the book,
# and a real count of Roman dates says the book can actually be READ. Measured
# over the fourteen Letters scans: 918 to 3,967 recognised dates each.
MIN_ROMAN_DATES = 100

# --- the Roman calendar day: Kalends, Nones, Ides -------------------------

# "6  Kal.  May.", "[8 Kal. May.]", "3 Non. June", "Id. June.", "5Kal.Dec."
# The leading numeral is absent for the reference day itself ("Kal. April." is
# 1 April, not a count backward from it) - see `roman_day`. Bounded by
# look-behind rather than \b so a run-together "5Kal." still matches.
_ROMAN_DATE_RE = re.compile(
    rf"(?<![A-Za-z0-9])(\d{{1,2}})?\s*(Kal|Non|Id)s?\.?\s*({MONTH_ALT})\.?", re.I)
# The book's own "no date": printed exactly where a date would be, meaning the
# editors found none in the register either. A real entry, honestly undated.
_NODATE_RE = re.compile(r"(?<![A-Za-z0-9])n\.\s*d\.?", re.I)
# A bracketed, dayless month - "[March.]" - the editors' own inference where
# no day survives. Never confused with a full bracketed date ("[8 Kal. May.]"
# already matches `_ROMAN_DATE_RE`, brackets or not) because this pattern
# requires the bracket to hold NOTHING but the month.
_MONTHONLY_RE = re.compile(rf"\[\s*({MONTH_ALT})\.?\s*\]", re.I)
# The folio in the Vatican register: this book's citation, and the nearest
# thing it has to a membrane number. Read by `etl.aalt.folios` rather than by
# a pattern here, because the marker glyph is OCR-damaged more often than it
# is not - "(£. 33.)", "(t Sid.)", "(f. 22\>" - and which glyphs stand in for
# `f` is measured from the corpus, not typed. The old pattern here asked for
# a clean f, clean digits AND a closing bracket, so every damaged folio
# stayed glued to the place beside it and minted a new place per leaf.
# March, May, July, October: the four months where Nones falls on the 7th and
# Ides on the 15th rather than the 5th and 13th, as Rome counted every month
# that opened with more than four days to its Nones.
_LONG_MONTHS = {3, 5, 7, 10}
# How many days back a numeral may legitimately count. Nones/Ides never count
# past their own reference day (the 5th/7th or 13th/15th), because that would
# cross into the previous month, which is what "Kal." of the NEXT month is
# for. Kalends counts back across the month boundary by design, and 19 is
# generous for any month's worth of days before its own Nones/Ides - this is
# a sanity ceiling against a garbled numeral, not a rule of the calendar.
_KAL_CEILING = 19


def roman_day(kind: str, n: int | None, month: int | None,
              year: int | None) -> tuple[int, int, int] | None:
    """(year, month, day) for "N Kal./Non./Id. <month>" in `year`, or None.

    Kalends is the 1st of `month`; Nones and Ides are the 5th/7th and 13th/15th
    of `month` ITSELF, not the next one - the three reference days Rome dated
    everything else against. `n` counts backward from that reference day,
    INCLUSIVELY (the reference day itself is "1", not "0"), which is exactly
    `etl.jdate.add_days` subtracting `n - 1` days - and for Kalends that
    subtraction crosses the month boundary on its own, the same arithmetic
    that makes "6 Kal. May." 26 April without any special case for it."""
    if not month or not year:
        return None
    kind = (kind or "").lower()
    if kind == "kal":
        ref_month, ref_day, ceiling = month, 1, _KAL_CEILING
    elif kind == "non":
        ref_day = 7 if month in _LONG_MONTHS else 5
        ref_month, ceiling = month, ref_day
    elif kind == "id":
        ref_day = 15 if month in _LONG_MONTHS else 13
        ref_month, ceiling = month, ref_day
    else:
        return None
    n = n or 1
    if not (1 <= n <= ceiling):
        return None
    y, m, d = jdate.add_days(year, ref_month, ref_day, -(n - 1))
    return (y, m, d) if jdate.is_valid(y, m, d) else None


# --- where the calendar body starts and stops ------------------------------

# The calendar proper opens at its own section title, "[CALENDAR OF SELECTIONS
# FROM] PAPAL REGESTA.", immediately followed by the first "REGESTA, VOL."
# running head - which is also how every OTHER page of the calendar is found,
# so one pattern serves both. Everything before it is the title page, the
# preface, the Papal Chronology table and the corrigenda, which recite dates
# of their own (a corrigenda note reads "Insert: -5 Id. Dec. Anagni. (f. 90.)
# Confirmation to ..." - a whole entry-shaped sentence) that this module must
# not read as the calendar's.
_CAL_START_RE = _HEAD_RE
# The back matter: two indexes, Persons-and-Places then Subjects, each
# running "INDEX OF PERSONS AND PLACES." (or "OP"/"A.ND", the scan's own
# damage) on every one of their own pages. The first occurrence is where the
# calendar stops; reading into either index would try to date thousands of
# name-then-page-number lines that carry no date at all.
_CAL_END_RE = re.compile(r"(?i)index\s+(?:of|op)\s+persons")


def calendar_span(text: str) -> tuple[int, int]:
    """(start, end): where this volume's calendar body sits in its raw text.

    (0, len(text)) on either edge when the marker is not found, so a volume
    whose front matter this pattern cannot locate is read whole rather than
    refused outright - the same fallback `etl.aalt.parse_escheat.calendar_end`
    takes when its own back-matter markers are absent."""
    m = _CAL_START_RE.search(text)
    start = m.start() if m else 0
    m2 = _CAL_END_RE.search(text, start)
    end = m2.start() if m2 else len(text)
    return start, (end if end > start else len(text))


# --- the volume's own printed range ----------------------------------------

# The title page, in Arabic numerals: "A.D. 1198-1304." or "AD 1417-1431."
# The same shape `etl.aalt.reader._AD_TITLE_RE` reads on the Public Record
# Office volumes; kept here rather than imported because this module must not
# import `etl.aalt.reader` (see the module docstring).
_TITLE_RANGE_RE = re.compile(
    r"\bA\.?\s?D\.?\s*(1[0-9]{3})\s*[-‐-―]\s*(\d{1,4})")
# How far a trusted year-marker may sit outside the title's own stated span.
# Measured against this project's own finding on vol. VII: its page heads
# state 1417-1429 against a title of 1417-1431, no widening needed there, but
# `etl.aalt.reader.printed_range`'s own doctrine is that a title can be a
# true but narrower statement than the book's content, so this leaves room
# either side rather than gating on the title alone.
TITLE_MARGIN = 10
# A year outside this floor/ceiling is not this book's: the printer's own
# date, a modern edition cited in a footnote, or a misread digit run outside
# any plausible medieval range. Matches the tolerance
# `etl.aalt.reader._YEAR_FLOOR`/`_YEAR_CEILING` already use for the same kind
# of bare-year-line signal on the Public Record Office volumes.
_YEAR_FLOOR, _YEAR_CEILING = 1150, 1600
_YEAR_RE = re.compile(r"(?m)^[ \t]*(1[0-9]{3})[ \t]*\.?[ \t]*$")


def title_range(text: str) -> tuple[int | None, int | None]:
    """(first year, last year) as this volume's own title page states them.

    The search is bounded to BEFORE the calendar body starts (`calendar_span`),
    never the whole text: one scan's title page did not survive its own OCR at
    all (`calendarentries00offigoog`, whose front matter opens mid-preface),
    and an unbounded search then fell through to the back matter, which in
    every one of these volumes is a bound "CATALOGUE OF ... RECORD
    PUBLICATIONS" advertising a dozen OTHER Record Office series, each with its
    own "A.D. NNNN-NNNN" - "Index of Chancery Proceedings, Series II. A.D.
    1558-1579" was read as this book's own span and gated out every real entry
    in it. The same caution `etl.aalt.parse_escheat.declared_reigns` takes with
    its own `_TITLE_WINDOW`, for the same reason: a statement is not this
    book's merely for being the first one a search happens to reach.

    The second year is never printed short here (unlike the Public Record
    Office volumes' "A.D. 1216-17"): every title in this series gives both
    years in full, so no expansion is attempted and a short second number
    would simply fail to parse as a sensible year rather than be misread."""
    front_matter_end = calendar_span(text)[0]
    m = _TITLE_RANGE_RE.search(text, 0, front_matter_end)
    if not m:
        return None, None
    lo, hi = int(m.group(1)), int(m.group(2))
    return (lo, hi) if len(m.group(2)) == 4 and hi >= lo else (None, None)


def printed_range(text: str) -> tuple[int | None, int | None]:
    """The years this volume states it covers, on its own title page.

    `etl.aalt.reader.printed_range` calls this directly for the PAPAL edition,
    the way it hands the escheat and diplomatic editions to their own readers:
    its shared default path (`_head_spine` widened by `_title_range`) cannot
    read this series at all, because this book's own running head states a
    Vatican REGISTER number, not a calendar year, so there is no year spine
    for `_head_spine` to find - and that function's title search is
    unbounded, which on the one volume here whose title page did not survive
    scanning reached into the back matter and read an unrelated series'
    range as this book's own (see `etl.aalt.reader.printed_range`'s own
    docstring). `title_range`, above, is bounded to before this book's
    calendar body starts and does not make that mistake."""
    return title_range(text)


def is_papal(text: str) -> bool:
    """Is this volume the Calendar of Papal Registers, readable as it?

    Two independent signals, neither sufficient alone: the running head says
    this book and not another one, and a real count of Roman dates says this
    module can actually read it (a scan too damaged to carry many would
    otherwise be claimed and yield almost nothing, the same trap
    `etl.aalt.parse_escheat.is_escheat` guards against with its own heading
    count).

    Either running head answers the first question. The Petitions volume was
    refused here until this line, on the ground that its dates sit at the CLOSE
    of an entry rather than in front of one and that reading it with the
    Letters' queue would attach every date to the wrong petition. That ground
    was true and is still true — measured on the scan, 999 of its 1,153 dated
    paragraphs carry the date in their last 30% and only 92 in their first
    quarter — so what changed is not the judgement but the reader: the volume
    now goes to `_parse_petitions`, which reads a date only where that layout
    prints one. Refusing it entirely cost more than it saved. The volume still
    reached the corpus, through `parse_calendar`, which found no boundary in it
    at all and emitted the book as FIVE entries, one of them 1,058,747
    characters long, opening with the title page and dated by whatever the
    first English-looking date in the front matter happened to be."""
    if len(_HEAD_RE.findall(text)) < MIN_REGESTA_HEADS:
        return False
    start, end = calendar_span(text)
    return len(_ROMAN_DATE_RE.findall(text, start, end)) >= MIN_ROMAN_DATES


def is_petitions(text: str) -> bool:
    """Is this the Petitions sub-series rather than the Letters?

    Asked of a volume `is_papal` has already claimed, so it only has to tell
    the two sub-series apart, and the running head does that outright: the one
    Petitions scan here prints "PETITIONS, VOL." 299 times and "REGESTA, VOL."
    0 times, and the fourteen Letters scans print the reverse (119 to 373
    against 0). Whichever head the volume prints more of is the sub-series it
    belongs to."""
    return len(_PETITIONS_RE.findall(text)) > len(_REGESTA_RE.findall(text))


# --- which English reign a computed date falls in ---------------------------

def reign_of_date(year: int, month: int, day: int) -> str | None:
    """The English reign in force on this exact day, or None outside it.

    `etl.aalt.reigns.REIGN_ORDER` is already chronological, so the latest
    reign whose own start is not still in the future is the answer. The
    boundary is exact to the day for John and the four reigns
    `etl.config.MONARCHS` carries (`etl.aalt.reigns.regnal_start`), and to the
    month for the rest (`etl.aalt.reigns.accession_month`) - the same
    precision the rest of this project already accepts for them, nowhere
    finer. A date before John's accession (1199) or after the reign this
    project can still name gets no reign at all: this series opens in 1198,
    one year into Richard I's reign, which nothing in this corpus reads."""
    target = (year, month, day)
    best = None
    for code in reigns.REIGN_ORDER:
        acc_year = reigns.accession_year(code)
        if acc_year is None:
            continue
        start = reigns.regnal_start(code, 1)
        if start is None:
            start = (acc_year, reigns.accession_month(code) or 1, 1)
        if start <= target:
            best = code
        else:
            break
    if best is not None:
        end = reigns._end_year(best)
        if end is not None and year > end + 1:
            return None                # past the last reign this project names
    return best


# --- reading a volume --------------------------------------------------------

# A paragraph is the flattened text's own unit: text bounded by a run of
# otherwise-blank lines. A genuine entry, a bare marginal token, a running
# head and a corrigenda note all arrive as separate paragraphs; nothing here
# assumes one paragraph is one entry (see the module docstring on why not).
_PARA_RE = re.compile(r"\n[ \t]*\n+")
# How many LETTERS (not characters - punctuation and digits do not count) a
# paragraph must hold, once every date/folio token in it is stripped out, to
# be read as an entry's own prose rather than a bare marginal fragment.
# Measured against these fourteen volumes: a genuine entry runs from about 60
# letters to several hundred, and every marginal fragment (a place, "Ibid,",
# a folio, a running head, a pontifical-year heading) sits under 30.
MIN_PROSE_LETTERS = 40
# A row's text is capped so a queue that drifted cannot swallow a page's worth
# of later paragraphs into one entry - the same defence
# `etl.aalt.parse_escheat.MAX_ENTRY_CHARS` takes, sized a little larger
# because a papal letter's summary runs longer on average than an escheat
# index row's.
MAX_ENTRY_CHARS = 2000
# etl/verify.py check_column_integrity: raw_location_text under 80 characters,
# raw_date_text under 120, neither holding a newline.
_MAX_LOCATION, _MAX_RAW_DATE = 79, 119


def _anchors(seg: str) -> list[tuple]:
    """(start, end, kind, numeral, month token, raw text) for every date-shaped
    token in one paragraph, in the order the paragraph prints them.

    `kind` is "kal"/"non"/"id" for a Roman day, "nodate" for the book's own
    "n.d.", or "monthonly" for a bracketed dayless month - the one kind with
    no Kalends/Nones/Ides in it at all, and the one that still has to claim
    its own place in the queue (see "The OCR trap" in the module docstring)."""
    found = []
    for m in _ROMAN_DATE_RE.finditer(seg):
        found.append((m.start(), m.end(), m.group(2).lower(),
                      m.group(1), m.group(3), m.group(0)))
    for m in _NODATE_RE.finditer(seg):
        found.append((m.start(), m.end(), "nodate", None, None, m.group(0)))
    for m in _MONTHONLY_RE.finditer(seg):
        found.append((m.start(), m.end(), "monthonly", None, m.group(1), m.group(0)))
    found.sort(key=lambda a: a[0])
    out, last_end = [], -1
    for a in found:
        if a[0] >= last_end:            # drop an overlap; none is expected
            out.append(a)
            last_end = a[1]
    return out


def _clean_place(raw: str) -> str | None:
    """A short marginal fragment as a place, or None.

    "Ibid," (the same place as the entry above) and "n.p." (no place stated)
    are both real answers the book gives, and both mean this row cannot state
    ITS OWN place without a lookup this module does not attempt - so both come
    back None rather than as a word a reader would have to already know the
    convention to understand.

    The punctuation stripped here is not cosmetic. "Avignon," and "Avignon"
    are one place printed two ways - the comma is the one that stood in front
    of the folio - and left on, it splits the papal itinerary as surely as the
    folio number did (72 entries were filed under the comma'd form alone).
    The brackets are the residue of a folio reference lifted out."""
    t = raw.strip(" .,;:[]()'’‘-")
    if not t or t.lower().rstrip(".,") in ("n.p", "np", "ibid"):
        return None
    return t[:_MAX_LOCATION]


def _merge_to_fit(chunks: list[str], limit: int) -> list[str]:
    """`chunks`, with the shortest folded into a neighbour until at most
    `limit` remain (never below 1).

    A paragraph that is part of the SAME entry as the one before it - a
    continuation clause, a citation printed on its own line - is reliably
    shorter than a genuine second act, so folding the shortest ones first is
    what tells a split entry from a real run of separately dated ones without
    reading either for its own act-type vocabulary (which `etl.itemtypes`
    does not fully cover - "Inhibition", "Injunction" and "Exhortation" all
    open real entries in this series and match none of its rules)."""
    chunks = list(chunks)
    while len(chunks) > max(limit, 1):
        i = min(range(len(chunks)), key=lambda k: len(chunks[k]))
        if i == 0:
            chunks[1] = chunks[0] + " " + chunks[1]
            del chunks[0]
        else:
            chunks[i - 1] = chunks[i - 1] + " " + chunks[i]
            del chunks[i]
    return chunks


def _year_marks(text: str, span: tuple) -> list[tuple]:
    """(position, year) for every bare year-line inside `span`, cleaned of the
    single-digit misreads a bare four-digit line is defenceless against.

    A marker is trusted when it falls within the volume's own title span,
    widened by `TITLE_MARGIN` either side; when the title is unreadable every
    marker in the floor/ceiling band is trusted, because there is then no
    stronger witness to check it against and refusing all of them would leave
    the whole volume undated instead of merely unguarded."""
    start, end = span
    marks = [(m.start(), int(m.group(1))) for m in _YEAR_RE.finditer(text, start, end)
             if _YEAR_FLOOR <= int(m.group(1)) <= _YEAR_CEILING]
    lo, hi = title_range(text)
    if lo is not None:
        marks = [(p, y) for p, y in marks if lo - TITLE_MARGIN <= y <= hi + TITLE_MARGIN]
    return marks


# --- the Petitions sub-series: the date at the CLOSE, not in front ----------

# "Granted. Villeneuve by Avignon, 7 Id. Nov." — the pope's reply, which is
# where a petition states its date, and it is the LAST thing in the paragraph.
# Measured on the one scan of this volume: of its 1,153 paragraphs carrying a
# Roman date, 999 carry it in their final 30% and 92 in their opening quarter.
# That is why the Letters' queue cannot read this book — it pairs a date with
# the paragraph AFTER it, so every petition would be dated by the one before.
_PET_TAIL = 0.55
# "Dated as above." / "Date as above" — the reply repeating the date of the
# reply before it, exactly as a Latin writ's "Teste ut supra" repeats the
# witness clause before it. 737 of them in this volume, against 1,981 stated
# Roman dates, so this is not a rare form and dropping it would leave a third
# of the datable petitions undated.
_PET_SUPRA_RE = re.compile(r"\bdate[ds]?\s+as\s+abo[uv]e", re.I)
# How far "as above" may be carried before the chain is a guess rather than a
# reading. The same depth, for the same reason, as
# `etl.aalt.parse_diplomatic.MAX_INHERIT_DEPTH` and `etl.aalt.parse_latin`:
# a date carried this far is still the date of a reply we read, and carried
# further it is the date of a reply we may have misread.
MAX_INHERIT_DEPTH = 5


def _parse_petitions(text: str, identifier: str | None = None) -> list[dict]:
    """Every petition the Petitions volume prints, in the order it prints them.

    The split is the easy half and the book gives it away: one petition is one
    paragraph, and there are 7,038 of them where `parse_calendar` — which had
    this volume by default, having no reader that claimed it — found five
    boundaries in 2.7 million characters and emitted the book as five entries,
    one of them 1,058,747 characters long.

    The date is the half that needed a different rule, and it is the reason
    this module refused the volume until now. A Letters entry opens with its
    date in the margin; a petition CLOSES with it, in the pope's own reply
    ("Granted. Villeneuve by Avignon, 7 Id. Nov."), and often says only "Dated
    as above". So the date is read out of the paragraph it stands IN, from the
    last Roman date in its closing stretch, and "as above" carries the previous
    reply's date forward the way a witness clause does. Nothing is taken from a
    neighbouring paragraph and nothing is invented: a petition whose reply
    states no date, and follows none that did, comes back undated.

    The YEAR is the running head's, as in the Letters volumes, read by
    `_year_marks` and gated to the title page's own span (1342-1419 here)."""
    start, end = calendar_span(text)
    marks = _year_marks(text, (start, end))

    def year_at(pos: int) -> int | None:
        y = None
        for p, v in marks:
            if p <= pos:
                y = v
            else:
                break
        return y

    rows: list[dict] = []
    carried: dict | None = None       # the last reply that stated a date
    depth = 0
    pos = start
    bounds = []
    for m in _PARA_RE.finditer(text, start, end):
        if m.start() > pos:
            bounds.append((pos, m.start()))
        pos = m.end()
    if pos < end:
        bounds.append((pos, end))

    for pstart, pend in bounds:
        seg = text[pstart:pend]
        flat = " ".join(seg.split())
        if sum(c.isalpha() for c in flat) < MIN_PROSE_LETTERS:
            continue                  # a running head, a folio, a bare place
        # "(f. 99.)" opens most petitions: the folio of the Vatican register
        # the entry was read from, which is this series' equivalent of a
        # membrane and the only pointer it prints back at the manuscript.
        # `_build_row` puts it in `source_ref`, so capturing it here is what
        # lets a reader of one of these entries reach the leaf it came off.
        found = list(folios.finditer(seg, _MARKERS))
        folio = found[0] if found else None
        unit = None
        tail_from = int(len(seg) * _PET_TAIL)
        stated = [a for a in _anchors(seg)
                  if a[0] >= tail_from and a[2] in ("kal", "non", "id")]
        if stated:
            a_start, _a_end, kind, n_str, month_tok, raw = stated[-1]
            unit = {"kind": kind, "n": int(n_str) if n_str else None,
                    "month": month_number(month_tok) if month_tok else None,
                    "raw": " ".join(raw.split()),
                    "year": year_at(pstart + a_start), "place": None,
                    "folio": folio}
            depth = 0
        elif _PET_SUPRA_RE.search(seg) and carried is not None:
            depth += 1
            unit = dict(carried, raw="Dated as above", folio=folio)
        elif folio:
            # no date this row can defend, but it can still say which leaf it
            # was read from
            unit = {"kind": None, "n": None, "month": None, "raw": None,
                    "year": None, "place": None, "folio": folio}
        row = _build_row(unit, flat[:MAX_ENTRY_CHARS], identifier)
        if stated and row["entry_date"]:
            carried = unit
        elif unit is not None and row["entry_date"] and depth > MAX_INHERIT_DEPTH:
            # carried further than a reading, so it is offered as a guess and
            # labelled one, the same withdrawal parse_diplomatic makes
            row["date_confidence"] = "uncertain"
        rows.append(row)

    prev_type = None
    for row in rows:
        code, _src = itemtypes.classify(row["entry_text"], prev_type)
        row["primary_type"] = code
        prev_type = code
    return rows


def parse_text(text: str, identifier: str | None = None,
               reign: str = "auto") -> list[dict]:
    """Every entry this volume's calendar prints, in the order it prints them.

    `reign` is accepted for the router's sake, the way every other parser in
    this package accepts it, and is not used: this module never has a caller's
    guess to fall back on, because it derives the reign FROM the date it
    computes rather than the date from a reign (see the module docstring)."""
    if is_petitions(text):
        return _parse_petitions(text, identifier)
    start, end = calendar_span(text)
    body = text
    marks = _year_marks(text, (start, end))

    def year_at(pos: int) -> int | None:
        y = None
        for p, v in marks:
            if p <= pos:
                y = v
            else:
                break
        return y

    paras = []
    pos = start
    for m in _PARA_RE.finditer(body, start, end):
        if m.start() > pos:
            paras.append((pos, m.start()))
        pos = m.end()
    if pos < end:
        paras.append((pos, end))

    queue: list[dict] = []          # pending date-units, oldest first
    last_unit: dict | None = None   # the freshest one, eligible for a place/folio
    run: list[str] = []             # prose paragraphs since the queue last opened
    q_at_run_start = 0
    rows: list[dict] = []

    def close_run():
        nonlocal run
        if not run:
            return
        chunks = _merge_to_fit(run, q_at_run_start) if q_at_run_start > 0 else run
        for chunk in chunks:
            unit = queue.pop(0) if queue else None
            rows.append(_build_row(unit, chunk, identifier))
        run = []

    for pstart, pend in paras:
        seg = body[pstart:pend]
        anchors = _anchors(seg)
        found = list(folios.finditer(seg, _MARKERS))

        pushed = []
        for a_start, _a_end, kind, n_str, month_tok, raw in anchors:
            month = month_number(month_tok) if month_tok else None
            unit = {"kind": kind, "n": int(n_str) if n_str else None,
                    "month": month, "raw": " ".join(raw.split()),
                    "year": year_at(pstart + a_start), "place": None, "folio": None}
            queue.append(unit)
            pushed.append(unit)
        if pushed:
            last_unit = pushed[-1]
        for fm in found:
            if last_unit is not None and last_unit.get("folio") is None:
                last_unit["folio"] = fm

        spans = sorted([(a[0], a[1]) for a in anchors]
                       + [(m.start, m.end) for m in found])
        parts, p0 = [], 0
        for s, e in spans:
            parts.append(seg[p0:s])
            p0 = e
        parts.append(seg[p0:])
        residual = " ".join(" ".join(parts).split())
        letters = sum(c.isalpha() for c in residual)

        if letters < MIN_PROSE_LETTERS:
            if last_unit is not None and last_unit.get("place") is None:
                last_unit["place"] = _clean_place(residual)
            close_run()
            continue

        if not run:
            q_at_run_start = len(queue)
        run.append(residual[:MAX_ENTRY_CHARS])
        last_unit = None

    close_run()

    # `primary_type` in a second pass, in final document order, so "The like
    # ..." inherits the type of the act immediately BEFORE it the way the
    # shared classifier expects, whatever the run-merging above did to reach
    # that order.
    prev_type = None
    for row in rows:
        code, _src = itemtypes.classify(row["entry_text"], prev_type)
        row["primary_type"] = code
        prev_type = code
    return rows


def _build_row(unit: dict | None, entry_text: str, identifier: str | None) -> dict:
    """One entry: `unit` is its parsed marginal cluster, or None when no date
    was left in the queue to give it (see the module docstring)."""
    year = month = day = None
    entry_date = None
    raw_date_text = None
    reign_code = None
    if unit:
        raw_date_text = (unit["raw"] or None)
        month = unit["month"]
        if unit["kind"] in ("kal", "non", "id"):
            got = roman_day(unit["kind"], unit["n"], unit["month"], unit["year"])
            if got:
                year, month, day = got
                entry_date = jdate.iso(year, month, day)
        elif unit["kind"] in ("nodate", "monthonly"):
            year = unit["year"]         # whatever the carried year gives, honestly
            if not raw_date_text:
                raw_date_text = "n.d."
        if year and month and day:
            reign_code = reign_of_date(year, month, day)
    # The folio is this series' only pointer back at the manuscript, so it
    # goes into the citation - but ONLY where the numeral survived the scan.
    # 61% of them did not, and "f.bid" is not a reference anybody can follow.
    # The raw folio is kept whole in its own column either way, because what
    # the book prints is evidence even when OCR destroyed the number, and a
    # reader who can see a folio was printed here knows to go and look.
    folio = unit.get("folio") if unit else None
    cite = folio.ref if folio is not None and folio.number is not None else None
    source_ref = f"{identifier} {cite}" if identifier and cite else identifier
    return {
        "source": "ia",
        "source_ref": source_ref,
        "folio": folio.raw if folio is not None else None,
        "source_url": ia_details(identifier) if identifier else None,
        "membrane": None,               # this book cites a Vatican folio, not one
        "reign": reign_code,
        "regnal_year": None,            # NEVER a pontifical year: see the module
                                         # docstring, "The regnal-year trap"
        "raw_date_text": (raw_date_text or "")[:_MAX_RAW_DATE] or None,
        "entry_date": entry_date,
        "date_confidence": "inferred" if entry_date else "uncertain",
        "year": year,
        "month": month,
        "raw_location_text": (unit.get("place") if unit else None),
        "act_index": None,
        "primary_type": None,           # filled by the second pass in parse_text
        "has_warranty": False,          # no chancery warranty note in this series
        "entry_text": entry_text,
    }


def parse_file(path: str, identifier: str | None = None,
               reign: str = "auto") -> list[dict]:
    """The identifier defaults to the file's own name, which is how `acquire`
    stores a volume, so provenance survives without being restated."""
    ident = identifier or os.path.splitext(os.path.basename(path))[0].replace(
        "_djvu", "")
    with open(path, encoding="utf-8", errors="replace") as f:
        return parse_text(f.read(), identifier=ident, reign=reign)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.aalt.parse_papal", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="volume text file(s), globs allowed")
    ap.add_argument("--jsonl-dir", default=None,
                    help="write <identifier>.jsonl per volume here")
    args = ap.parse_args(argv)
    paths = sorted(p for pat in args.paths for p in glob.glob(pat)) or args.paths
    if args.jsonl_dir:
        os.makedirs(args.jsonl_dir, exist_ok=True)
    for path in paths:
        ident = os.path.splitext(os.path.basename(path))[0]
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        rows = parse_text(text, identifier=ident)
        span = printed_range(text)
        dated = [r for r in rows if r.get("year")]
        years = sorted({r["year"] for r in dated})
        if args.jsonl_dir:
            with open(os.path.join(args.jsonl_dir, f"{ident}.jsonl"), "w",
                      encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{ident[:38]:38} {len(rows):6} rows, {len(dated):6} dated"
              + (f", {years[0]}-{years[-1]}" if years else ", undated")
              + (f", printed {span[0]}-{span[1]}" if span[0] else
                 ", printed range unreadable"), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
