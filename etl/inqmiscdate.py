"""The Inquisitions Miscellaneous dateline a scan misread, read against the
editors' year printed beside it.

On 2026-12-05 the served corpus held 63,449 entries with no regnal year and
the sum from the date (`etl.regnalfromdate`) could reach none of them, as on
every run since 10 November. 674 of them are rows of the two volumes of the
Calendar of Inquisitions Miscellaneous, all undated, all filed under Henry
III (the ingest's default for a row whose reign it could not read), 105 of
them in the volume of Edward II. `etl.aalt.parse_inq_misc` dates an entry by
its own dateline, "12 January 3 Henry III. [1219.]", and wants the regnal
number in digits and the king's numeral in letters. Where the scan reads
the numeral as digits ("13 Edward 11. [1320.]", "8 July 15 Edward 1.
[1287.]") or drops it ("26 May 17 Edward? [1324.]"), `KING_NAMED` cannot say
which Edward, and the row is left with neither date nor year.

The editors print their own conversion beside every dateline: the bracketed
year. So this pass reads the dateline leniently, the king's numeral as one
stroke a glyph (I, l, 1, T) and the regnal number as digits a scan may split
("1 6") or read as letters ("IS" for 18), and writes it only where EXACTLY
ONE reading of a king the volume's own dated rows hold gives the very year
the bracket prints, a valid day of it, and a year within one of the nearest
dated rows either side (the calendar is printed in regnal-year order). The
editors' year is a second printed witness, independent of the misread
glyph, and the order a third (on this corpus it refuses nothing: the
bracket alone decides every row). On the served corpus before the write
(`survey`):

       70  written: one reading names the editors' year (43 of Henry III
           and Edward I's volume, 27 of Edward II's and III's), all
           canonical; the Tesseract reading of the same records gives the
           same date for 47, the same year by the parser's strict rule for
           5, and another for none
       35  left: no reading gives the bracket's year (two witnesses
           disagree: "2 May 38 Edward III. [1254.]", the parser's own case
           of a misread king, and "19 Edward II. [1316.]", a misread
           number); only the scan can say which
      559  left: no dateline stands before a bracketed year (the de
           Rebellibus inquisitions of 1265, extents, a year printed alone)
        6  left: two different datelines before a bracketed year (a second
           writ, or the next record run into the row: vol. I no. 1315 holds
           no. 1316, whose heading lost its stop)
        4  left: a day and month, or an editors' year, before its dateline
           (vol. II no. 1152 prints a first commission, "8 February 1
           Edward II. [1303.]", whose month the scan broke: written as 71
           first, and that row put back once an independent review found it)

Seven cells a row at most, each through `etl.refile.write_cells` with its
original in `data/aalt/inq_misc_datelines_read.csv`: the date, its year and
month, the regnal year (stated: the record prints it), the dateline as
read (`13 Edward 11.`), `date_confidence` `inferred` (the parser's own
grade for a dated row), and the king the dateline names (`monarch_id`),
since a row filed under Henry III with a date of Edward II's reign would
sit outside its king's reign. `--revert` puts every original back. A rebuild of either
volume reads the same scan with the same parser and leaves them undated
again; `etl.verify`'s `check_every_inq_misc_dateline_read_is_still_held`
says so.

**A second reading, opt-in (`--second-reading`, 2026-12-05).** Of the 35
rows no reading of their dateline gives the editors' year, six are the
text the entries were read from (the Archive's djvu text) misreading ONE
glyph that the Tesseract reading of the same scan reads right: a 6 read as
0, in the regnal number ("23 June 10 Edward 1. [1288.]", 16 Edward I
printed, vol. I nos. 1428-1430; "12 August 10 Edward II. [1322.]", vol. II
no. 624) or in the editors' year ("9 April 52 Henry III. [1208.]", [1268.]
printed, no. 348; "7 February 4 Edward I. [1270.]", [1276.], no. 1025).
Written 2026-12-05, 41 cells, each read right on a crop of its leaf. The mode finds the same record in the Tesseract
reading of its volume (`data/aalt/tess_cache.nosync`, read back and never
re-read: `ocr_tesseract.cached_pages`) by its record number at a line's
head, the one such line whose opening is the row's own (an index line
"624. Killingholme, 637." is not record 624), bounded at the next heading,
and reads its dateline by the same rule. It writes only where that reading
is WRITTEN by every guard above, names the same day, month and king as the
stored dateline (the king's numeral one the stored one can be), and the
two readings differ in exactly one glyph of ONE
printed number, the regnal number or the editors' year, the other agreeing.
Every refusal is a class of its own, prefixed "second reading". A row
whose volume the cache holds no page of is not judged and its ledger row
is kept.

**The three it could not reach, read on their crops (2026-12-06).** Each
looked the same one-glyph fault by its arithmetic, and the leaves say
otherwise for two. Vol. II no. 569 (leaf 160) prints "8 August 16 Edward
II. [1322.]": the text the entries were read from has 10 for 16, and the
Tesseract reading reads 16 but ends its line at "[1322.", the bracket's
close lost. So the second reading reads its record's bracket leniently
(`_AGAIN_BRACKET_RE`, the close or the year's stop at a line's end): on
the served corpus that moves this row and no other. Vol. I nos. 1345
(leaf 410) and 1503 (leaf 448) PRINT the disagreement: "28 June 15 Edward
I. [1285.]" and "7 November 16 Edward I. [1290.]", read alike by both
OCRs, so no reading writes them; which printed number is the editors' slip
is a judgement (no. 1503's writ is witnessed by Edmund of Cornwall at
Westminster, the regent while the king was in Gascony, 1286-89: 16 Edward
I, 1288, and the bracket the slip, where "18 gives 1290" would have
written a date two years late). And a found heading must stand between the
headings of the record numbers either side of it (`heads_either_side`),
which closes the review's one hole: another record's heading misread to
this one's number, with the same opening.

**The witnesses, opt-in (`--second-reading --witnesses`, 2026-12-06).** 28
rows print a dateline and bracket that disagree, and 6 of 6 read on their
crops print it cleanly: the book's own slip, which only another witness can
settle (`docs/review/2026-12-06-the-inq-misc-28-third-witnesses.md`). For a
row the first reading leaves NONE and the second reading reads and leaves,
each candidate (the number's date N, the bracket's year B, the number under
the volume's other king K) is asked of five families calibrated on the
2,382 rows whose dateline and bracket agree, and the one two or more
families NAME (judge standing and refute every other) and none refutes is
written: on the served corpus 14 of the 28 (8 N, 5 K, 1 B), the rest left
by name. A B row's regnal year is counted from the date and marked
(`regnal_year_from_date = 1`). Asked of the 2,382 agreeing rows as if each
disagreed (its right date beside the same day 1, 2 or 10 years out), the
rule writes the right date 6,852 times of 24,744 and the wrong one never;
naming by elimination alone wrote the wrong one 4 times (2 rows), and is
not naming here. See `decide` and the section above `_rows`.

    python3 -m etl.inqmiscdate <db>            # report, read-only
    python3 -m etl.inqmiscdate <db> --apply    # write (ledger first)
    python3 -m etl.inqmiscdate <db> --revert   # put the originals back
    python3 -m etl.inqmiscdate <db> --second-reading [--cache DIR] [--apply]
    python3 -m etl.inqmiscdate <db> --second-reading --witnesses [--apply]
"""
from __future__ import annotations

import argparse
import collections
import csv
import difflib
import itertools
import os
import re
import sqlite3
import sys

from etl import canonical, jdate, refile
from etl.aalt import reigns
from etl.aalt.ocr_tesseract import cached_pages
from etl.aalt.parse_inq_misc import _WINDOW_CHARS
from etl.dates import MONTH_ALT, feast_in_text, month_number, resolve_feast
from etl.db import connect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "inq_misc_datelines_read.csv")
TESS_CACHE = os.path.join(ROOT, "data", "aalt", "tess_cache.nosync")
PROPOSER = "etl.inqmiscdate"
WITHDRAWN = ("no longer proposed: the entry is dated, or its dateline no"
             " longer gives the editors' year by one reading")
UNDO = "python3 -m etl.inqmiscdate <db> --revert"
SERIES = "inq-misc"

WRITTEN = ("written: one reading of its dateline gives the year the editors"
           " print beside it")
NO_DATELINE = ("left: no dateline stands before a bracketed year (a date"
               " printed alone, an extent, the inquisitions de Rebellibus)")
NONE = ("left: no reading of its dateline gives the editors' year (two"
        " witnesses disagree; only the scan can say which)")
SEVERAL = "left: more than one reading gives the editors' year"
TWO_LINES = ("left: its opening holds two datelines before a bracketed year"
             " (a second writ, or the next record run into it)")
NOT_FIRST = ("left: a day and month, or an editors' year, stand before its"
             " dateline (another record or commission before it, its date"
             " read otherwise by the scan)")
OTHER_KING = "left: the reading names a king none of its volume's dated rows hold"
NO_NEIGHBOURS = "left: no dated row on one side of it in its volume"
OUT_OF_ORDER = ("left: its year lies more than a year outside the nearest"
                " dated rows either side")

# The second reading's own classes. A refusal on the Tesseract text is the
# first reading's class with this prefix, so the two never share a count.
SECOND = "second reading, "
WRITTEN_AGAIN = ("written: its dateline read again on the Tesseract reading of"
                 " the same record gives the editors' year by one reading")
AGAIN_NO_REF = SECOND + "left: its source reference names no record number"
AGAIN_UNSEEN = (SECOND + "not judged: the cache here holds no page of its"
                " volume (its ledger row is kept)")
AGAIN_NOT_FOUND = (SECOND + "left: its record number heads no line of the"
                   " Tesseract reading whose opening is the row's own, or"
                   " heads more than one")
AGAIN_OTHER_LINE = (SECOND + "left: the two datelines are not one misread in"
                    " one glyph (another day, month or king, or more than one"
                    " glyph or number between them)")
AGAIN_NEIGHBOURS = (SECOND + "left: the headings either side of the line its"
                    " number heads are not the record numbers either side of"
                    " it (another record's heading read as its number, a"
                    " neighbour's heading misread, or a line read as a"
                    " heading)")

# A glyph a scan reads where the editors print a numeral of the regnal
# number: digits are digits, and "I", "l" and "|" are a 1, "O" a 0, "S" and
# "B" an 8, "Z" a 2. Two digits split by one space ("1 6") are one number.
_DIGIT = {"I": "1", "l": "1", "|": "1", "O": "0", "o": "0", "S": "8",
          "B": "8", "Z": "2"}
# The king's numeral as printed, one stroke a glyph: "I", "l", "1", "|" and
# a "T" or "t" whose bar the scan joined (measured: "Edward T [1294.]").
_STROKE = re.compile(r"[Il1|Tt]{1,3}")
# The dateline before the editors' bracket: a day, a month, the regnal
# number and the king, the numeral optional (the scan may print "Edward?").
# Only the month is read in either case: a lower-case "s" or "l" is no
# glyph of a printed number or numeral here.
_LINE_RE = re.compile(
    rf"\b(?P<day>\d{{1,2}})\s+(?P<month>(?i:{MONTH_ALT}))\.?\s*\]?\s*[,.]?\s*"
    r"(?P<regnal>[0-9Il|OoSBZ]{1,2}(?: [0-9Il|OoSBZ])?)\s*\]?\s+"
    r"(?P<king>Edw(?:ard)?|Hen(?:ry)?|Ric(?:hard)?)[A-Za-z]{0,2}\.?\s*"
    r"(?P<roman>[IVXl1|Tt]{1,4})?[.,?]?")
# The editors' year, printed right after the dateline: "[1320.]", "[ 1256.]".
_BRACKET_RE = re.compile(r"\s{0,2}[.,]?\s{0,2}\[\s?(\d{4})\s?\.?\]")
# The second reading's: the same, or the bracket's close lost after the
# year's own stop, a space or the text's end after it: "[1322." ending a
# Tesseract line, the next "Writ of venire facias" (vol. II no. 569, whose
# leaf 160 prints "[1322.]": read on its crop, 2026-12-06). A record's lines
# are joined before the rule reads them, so "[1322. " inside a line passes
# too; `one_misreading` still holds the year to the stored text's closed
# bracket, the same or one glyph apart. Only the record read again is read so: on
# the text the entries were read from it moves no row (measured, 598 of 598
# undated rows the same class), and there the source's own bracket stands.
_AGAIN_BRACKET_RE = re.compile(
    r"\s{0,2}[.,]?\s{0,2}\[\s?(\d{4})(?:\s?\.?\]|\.(?=\s|$))")
_HOUSE = {"edw": "edward", "hen": "henry", "ric": "richard"}
# Any day and month at all, to ask whether the dateline is the first date
# the record prints: where a heading was missed, a row holds the record
# after its own, whose dateline the scan read and its own it did not
# ("1315. ... 3 November 12 EdAvard I. [1284.] ... 1316 Writ ... 21 October
# 12 Edward I. [1284.]").
_DAY_MONTH_RE = re.compile(rf"\b\d{{1,2}}\s+(?i:{MONTH_ALT})\b")
# And any editors' year at all: a first commission whose month the scan
# broke ("8 JFebruary 1 Edward II. [1303.]", vol. II no. 1152) prints no
# day and month this reader sees, and its bracket still stands before the
# dateline read (an independent review's finding, 2026-12-05).
_ANY_BRACKET_RE = re.compile(r"\[\s?\d{4}")


def regnal_readings(token: str) -> set[int]:
    """The numbers a regnal token can be: its digits, its two digits split
    by a space, or letters a scan reads for digits. Empty where any glyph is
    none of these."""
    t = token.replace(" ", "")
    s = "".join(_DIGIT.get(ch, ch) for ch in t)
    return {int(s)} if s.isdigit() and 0 < int(s) < 100 else set()


def numeral_readings(token: str | None) -> set[int]:
    """The king's numerals a token can be: one stroke a glyph, so "11" and
    "Il" are II and "1" and "T" are I. A token of V or X, or of four
    strokes, is no king's numeral this pass reads. No token at all (the scan
    printed "Edward?" or nothing) can be any of I, II, III."""
    if not token:
        return {1, 2, 3}
    t = token.rstrip(".,?")
    return {len(t)} if _STROKE.fullmatch(t) else set()


def _window(text: str | None) -> str:
    """A record's opening as the rule reads it: its words, one space apart."""
    return " ".join((text or "").split())[:_WINDOW_CHARS]


def _lines(window: str, bracket: re.Pattern = _BRACKET_RE) -> list:
    """Every dateline in a window that the editors' bracket follows, with
    its bracket: [(line match, bracket match)]."""
    return [(m, b) for m in _LINE_RE.finditer(window)
            if (b := bracket.match(window, m.end()))]


def dateline(text: str | None,
             bracket: re.Pattern = _BRACKET_RE) -> tuple[str, dict | None]:
    """-> (class, the one reading) for an entry's own opening.

    The entry's own dateline is the one before a bracketed year in its
    opening window, and only where it is the one such dateline there (a
    second writ, or a record run into the row, prints another) and no day
    and month, nor any editors' year, stand before it. The reading is kept only where exactly one
    (king, number) gives the bracket's year and a real day of it."""
    window = _window(text)
    lines = _lines(window, bracket)
    if not lines:
        return NO_DATELINE, None
    if len({" ".join(m.group(0).split()) for m, _b in lines}) > 1:
        return TWO_LINES, None
    m, b = lines[0]
    first = _DAY_MONTH_RE.search(window)
    if (first is None or first.start() != m.start("day")
            or _ANY_BRACKET_RE.search(window, 0, m.start())):
        return NOT_FIRST, None
    ad = int(b.group(1))
    day, month = int(m.group("day")), month_number(m.group("month"))
    house = _HOUSE[m.group("king")[:3].lower()]
    found = set()
    for regnal, n in itertools.product(regnal_readings(m.group("regnal")),
                                       numeral_readings(m.group("roman"))):
        code = reigns.REIGN_OF.get((house, n))
        if not code or not month:
            continue
        y = reigns.reign_year_exact(code, regnal, month, day)
        if y == ad and jdate.is_valid(y, month, day):
            found.add((code, regnal, y))
    if not found:
        return NONE, None
    if len(found) > 1:
        return SEVERAL, None
    code, regnal, y = found.pop()
    return WRITTEN, {"reign": code, "regnal_year": regnal, "year": y,
                     "month": month, "day": day, "bracket": ad,
                     "entry_date": jdate.iso(y, month, day),
                     "raw_date_text": " ".join(m.group(0).split())[:119]}


# The second reading. A record heads its own line with its number ("1428.
# Writ to the sheriff of Oxford"); the same number heading another line is an
# index or corrigenda line ("624. Killingholme, 637."), told apart by its
# opening: the first OPENING_LETTERS letters after the number, which must
# agree with the stored row's at OPENING_RATIO or more (difflib's ratio; the
# two OCRs differ in a letter or two, "DeyviU" against "Deyvill"). A record
# runs to the next line a number heads, or RECORD_CHARS where none does.
_REF_RE = re.compile(r"^(\S+) no\.(\d{1,4})$")
_ANY_HEAD_RE = re.compile(r"(?m)^[ \t]{0,6}\d{1,4}[.\-,]\s+[A-Z]")
_LEAD_NUMBER_RE = re.compile(r"^\W{0,3}\d{1,4}\s?[.\-,]?")
OPENING_LETTERS = 40
OPENING_RATIO = 0.8
RECORD_CHARS = 1500


def tesseract_text(identifier: str, cache_dir: str) -> str | None:
    """A volume's Tesseract reading as one text, a line a line and a blank
    line between pages, read back from the cache and never re-read; None
    where the cache holds no page of it."""
    pages = cached_pages(identifier, cache_dir)
    if pages is None:
        return None
    return "\n\n".join("\n".join(" ".join(w[1] for w in line)
                                 for line in lines)
                       for lines, _x, _leaf in pages)


def opening(text: str | None) -> str:
    """A record's first letters after its own number, lower-cased."""
    body = _LEAD_NUMBER_RE.sub("", " ".join((text or "").split()), count=1)
    return "".join(ch for ch in body.lower() if ch.isalpha())[:OPENING_LETTERS]


def _record_at(text: str, start: int) -> str:
    """The record whose heading opens at `start`, to the next heading."""
    nxt = _ANY_HEAD_RE.search(text, start + 1)
    return text[start: nxt.start() if nxt else start + RECORD_CHARS]


def heading_at(text: str, number: int, own: str) -> int | None:
    """Where record `number` opens in a volume's Tesseract text: the one line
    it heads whose opening is `own`. None where no such line is, or more
    than one."""
    found = []
    for m in re.finditer(rf"(?m)^[ \t]{{0,6}}{number}[.\-,]\s+[A-Z]", text):
        if (own and difflib.SequenceMatcher(
                None, opening(_record_at(text, m.start())), own).ratio()
                >= OPENING_RATIO):
            found.append(m.start())
    return found[0] if len(found) == 1 else None


def record_again(text: str, number: int, own: str) -> str | None:
    """Record `number` in a volume's Tesseract text: the one line it heads
    whose opening is `own`, to the next heading. None where no such line is,
    or more than one."""
    start = heading_at(text, number, own)
    return None if start is None else _record_at(text, start)


# A heading as the neighbours are asked of it: the record's number, its
# stop and a capital ON ITS OWN LINE. `_ANY_HEAD_RE`, which bounds a record,
# lets its space run over a line's end, so the editors' year with both
# brackets lost ("1317.\nBe hicition", inside record 337) heads a "record"
# there (the review of 2026-12-06: 78 such bare lines in the two volumes).
_NEIGHBOUR_HEAD_RE = re.compile(r"(?m)^[ \t]{0,6}(\d{1,4})[.\-,][ \t]+[A-Z]")


def heads_either_side(text: str, start: int, number: int) -> bool:
    """Do the headings either side of the line opening at `start` read the
    record numbers either side of `number`? The one hole the second reading
    left (its review, 2026-12-05): a record whose own heading the scan
    misread, while ANOTHER record's heading was misread to its number with
    the same 40-letter opening (a formula: "Writ to the sheriff of Oxford to
    enquire whether" is exactly 40), was found as it, and only `judge()`
    could refuse it. That line's neighbours are the other record's. A
    neighbour no heading stands for (the volume's first or last record) asks
    nothing. Of the 3,729 inq-misc records whose number heads one line of
    their own opening, 3,521 pass (measured 2026-12-06); every row the second
    reading has written is among them. The 208 refused are refusals only:
    a neighbour's heading missed or misread, or a line read as one ("pp.
    400,\n502. C. Inq. Misc.", a page reference wrapped: vol. II no. 792)."""
    before = list(_NEIGHBOUR_HEAD_RE.finditer(text, 0, start))
    after = _NEIGHBOUR_HEAD_RE.search(text, start + 1)
    return ((not before or int(before[-1].group(1)) == number - 1)
            and (after is None or int(after.group(1)) == number + 1))


def _digits(token: str) -> str:
    return "".join(_DIGIT.get(ch, ch) for ch in token.replace(" ", ""))


def _one_glyph(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1


def one_misreading(stored: tuple, again: tuple) -> bool:
    """Are two (dateline, bracket) matches one dateline, the readings apart
    in exactly one glyph of ONE printed number? The day, month and king must
    be the same; then either the editors' year is the same and the regnal
    number differs in one glyph ("10" and "16"), or the regnal number is the
    same and the editors' year differs in one ("1208" and "1268")."""
    (m1, b1), (m2, b2) = stored, again
    if (int(m1["day"]) != int(m2["day"])
            or month_number(m1["month"]) != month_number(m2["month"])
            or _HOUSE[m1["king"][:3].lower()] != _HOUSE[m2["king"][:3].lower()]):
        return False
    r1, r2 = _digits(m1["regnal"]), _digits(m2["regnal"])
    y1, y2 = b1.group(1), b2.group(1)
    return (y1 == y2 and _one_glyph(r1, r2)) or (r1 == r2 and _one_glyph(y1, y2))


def read_again(row, text_of) -> tuple[str, dict | None]:
    """-> (class, reading) for a row whose own dateline no reading gives the
    editors' year, read again on the Tesseract reading of the same record.
    `text_of(identifier)` is that volume's Tesseract text, or None."""
    ref = _REF_RE.match((row["source_ref"] or "").strip())
    if not ref:
        return AGAIN_NO_REF, None
    text = text_of(ref.group(1))
    if text is None:
        return AGAIN_UNSEEN, None
    number = int(ref.group(2))
    start = heading_at(text, number, opening(row["entry_text"]))
    if start is None:
        return AGAIN_NOT_FOUND, None
    if not heads_either_side(text, start, number):
        return AGAIN_NEIGHBOURS, None
    record = _record_at(text, start)
    cls, reading = dateline(record, _AGAIN_BRACKET_RE)
    if reading is None:
        return SECOND + cls, None
    stored = _lines(_window(row["entry_text"]))
    if not stored or not one_misreading(
            stored[0], _lines(_window(record), _AGAIN_BRACKET_RE)[0]):
        return AGAIN_OTHER_LINE, None
    m, b = stored[0]
    # The king too: the numeral the stored dateline prints must be able to
    # be the one the second reading chose. Without this, "10 Edward II." read
    # again as "16 Edward I." is two glyphs apart and passed (an independent
    # review's probe, 2026-12-05); all six written print the same king.
    house = _HOUSE[m["king"][:3].lower()]
    if reading["reign"] not in {reigns.REIGN_OF.get((house, n))
                                for n in numeral_readings(m["roman"])}:
        return AGAIN_OTHER_LINE, None
    reading["stored"] = (f"{' '.join(m.group(0).split())}"
                         f" [{b.group(1)}.]")
    reading["record"] = f"{ref.group(1)} no.{ref.group(2)}"
    return WRITTEN_AGAIN, reading


def _printed(line, bracket) -> tuple:
    """A dateline and its bracket as the rule compares two readings of one
    print: the day, month, regnal readings, house, numeral readings, year."""
    return (int(line["day"]), month_number(line["month"]),
            frozenset(regnal_readings(line["regnal"])),
            _HOUSE[line["king"][:3].lower()],
            frozenset(numeral_readings(line["roman"])), int(bracket.group(1)))


def read_alike(row, text_of) -> bool | None:
    """True where the Tesseract reading of the same record prints the stored
    dateline and bracket alike (the same day, month, number, king and year),
    False where it prints another, None where it finds no record. Of the 28
    rows whose dateline and bracket disagree, no. 31's text reads "25 October
    20 Henry III. [1241.]" where Tesseract and its crop (leaf 30) read 26: a
    candidate built from the stored 20 is built from a misread (an
    independent review, 2026-12-06)."""
    ref = _REF_RE.match((row["source_ref"] or "").strip())
    text = text_of(ref.group(1)) if ref else None
    if text is None:
        return None
    number = int(ref.group(2))
    start = heading_at(text, number, opening(row["entry_text"]))
    if start is None or not heads_either_side(text, start, number):
        return None
    again = _lines(_window(_record_at(text, start)), _AGAIN_BRACKET_RE)
    stored = _lines(_window(row["entry_text"]))
    if not again or not stored:
        return False
    return _printed(*stored[0]) == _printed(*again[0])


def seen_datelines(path: str | None = None) -> dict:
    """{slug: the dateline and bracket as its crop prints them} of the
    confirmed rows of `inq_misc_datelines_seen.csv`; none where the file is
    missing (the witnesses then judge only rows read alike, the safe side)."""
    path = path or SEEN
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {r["slug"]: r["printed"] for r in csv.DictReader(f)
                if (r.get("status") or "").strip() == "confirmed"}


def _seen_alike(text: str, printed: str | None) -> bool:
    """The stored dateline is the one its crop was read to print."""
    if not printed:
        return False
    stored = _lines(_window(text))
    seen = _lines(_window(printed))
    return bool(stored and seen) and _printed(*stored[0]) == _printed(*seen[0])


# ---------------------------------------------------------------------------
# The witnesses (opt-in: --witnesses, beside --second-reading; 2026-12-06).
#
# 28 rows print a dateline and a bracket that disagree, and 6 of 6 read on
# their crops print it cleanly: the book's own slip, which no reading of the
# scan can settle. Each row has two candidates, sometimes three: N the date
# the regnal number gives under the king as printed, B the bracket's year
# under that king, K the number under another king of the volume where it
# gives the bracket's year (the king's name or numeral the odd one out).
# Five families of witnesses, each calibrated on the 2,382 rows whose
# dateline and bracket agree before it judged one of the 28
# (`docs/review/2026-12-06-the-inq-misc-28-third-witnesses.md` §3), each
# leave a candidate standing or refute it:
#
#   the volume       its king must be one the volume's dated rows hold, its
#                    year within one of their span;
#   the own date     the record's own return (its inquisition, extent, view)
#                    dated after its writ, and a fixed-day weekday that holds
#                    only in some years (1.0% false refutations; a writ of
#                    mittatis or certiorari sends for an inquisition already
#                    taken, so its return may precede it, and is not asked);
#   file and order   the regnal years of its C. Inq. Misc. File's dated rows
#                    and of the nearest dated rows either side (1.3%, 0.3%;
#                    blind to a writ two years EARLY, as a record is filed by
#                    its return);
#   the teste        the years of dated rows printing the same "Witness";
#   the itinerary    the crown's acts within 3 days at the writ's place
#                    (wrong 19% alone), silent on a day `reigns.ABSENCES`
#                    puts its king abroad and where no candidate's day has
#                    him there.
#
# A family names a candidate where it leaves it standing and refutes every
# other. One is written where two or more families name it and none refutes
# it; a row with one candidate (a bracket naming no year of its king) has
# nothing to choose between. No printed number can be preferred by rule: of
# the 26 rows the families decide, the number is right in 16 and the
# bracket's year in 10.
WITNESSES = "witnesses, "
W_WRITTEN = {
    "N": ("written: two or more families of witnesses name the date its"
          " regnal number gives, and none refutes it"),
    "K": ("written: two or more families of witnesses name the date its"
          " number gives under the volume's other king, the year the editors"
          " print, and none refutes it"),
    "B": ("written: two or more families of witnesses name the editors'"
          " year, and none refutes it (its regnal year counted from the date"
          " and marked)"),
}
W_ONE = (WITNESSES + "left: one candidate only (the bracket names no year of"
         " its king), so no witness chooses between two; a rule of its own")
W_SEVERAL = (WITNESSES + "left: a candidate has more than one reading (the"
             " numeral or the number read more than one way)")
W_REFUTED = WITNESSES + "left: a family of witnesses refutes every candidate"
W_UNNAMED = (WITNESSES + "left: no candidate is named by two families with"
             " none refuting it (the owner's to judge, by name)")
W_UNSEEN = (WITNESSES + "not judged: the second reading could not read its"
            " record (its ledger row is kept)")
W_UNALIKE = (WITNESSES + "left: the second reading prints another dateline or"
             " bracket, or finds none, and no reading of its crop is recorded"
             " (a candidate could be built from a misread)")
# A dateline read on its crop where the second reading cannot find the
# record (vol. I no. 1503, whose heading Tesseract reads "1508."): the page's
# own disagreement, recorded so the witnesses may judge it.
SEEN = os.path.join(ROOT, "data", "aalt", "inq_misc_datelines_seen.csv")

FAMILIES = ("volume", "own date", "file and order", "teste", "itinerary")
_W_REG_RE = re.compile(
    r"(?P<reg>\d{1,2})\s+(?P<king>Edward|Henry|Hen\.|Edw\.|Richard)\s*"
    r"(?P<rom>[IVXl1|]{1,4})\b")
_W_DM_RE = re.compile(
    rf"\b(?P<day>\d{{1,2}})\s+(?P<month>(?i:{MONTH_ALT}))\.?,?\s*$")
_FILE_RE = re.compile(r"File\s+(\d{1,4})\b")
_RETURN_RE = re.compile(
    r"\b(Inquisition|Inquisitions|Perambulation|Extent|View|Return)\b")
_DAYSTART_RE = re.compile(
    r"^(?:\d{1,2}\s+[A-Z][a-z]+|(?:Monday|Tuesday|Wednesday|Thursday|Friday"
    r"|Saturday|Sunday)\b|the\s+(?:morrow|eve|feast|vigil|octave|quinzaine"
    r"|quindene)\b|(?:Morrow|Eve|Feast|Octave|Quinzaine|Quindene)\b)")
_HEAD_END_RE = re.compile(r"\s?:\s?[—-]{1,2}\s?|\s:\s")
_SENTENCE_RE = re.compile(r"(?<!St)(?<!SS)\.\s")
_CLAUSE_RE = re.compile(r"(?<!St)(?<!SS)[.:;—]\s")
_WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
             "friday": 4, "saturday": 5, "sunday": 6}
_WALK_RE = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday"
                      r"|sunday)\s+(after|before|next after|next before)\b")
_FIXED_RE = re.compile(
    r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
    r"(?:the\s+(?:morrow|eve|feast|vigil|octave)\s+of|the feast of"
    r"|on the feast of)\s+((?:SS?t\.\s)?[^.;:]{3,60})")
# A writ that sends for an inquisition already taken (vol. II no. 862, a
# mittatis of 6 August 1325 whose inquisition of 30 November 1324 is right
# as printed): its return may stand before it.
_EXEMPT_RE = re.compile(r"\b(?:mittatis|certiorari)\b", re.I)
_ABROAD = ("Gascony", "France", "Flanders", "Brabant", "Poitou", "Normandy",
           "Italy", "Aquitaine")
_CROWN = ("patent", "close", "fine", "charter", "liberate")
ITINERARY_DAYS = 3
# Where no ":-" closes a return's heading, read its own sentence as the
# heading (vol. I no. 1854's "Extent of lands of William le Taylur in
# Langedon. West Langedon. Friday before the Annunciation 29 Edward I.", and
# no. 2083's "Inquisition taken at Culiford bridge, Thursday after St.
# Hilary 38 Henry III [15 January 1254], before ...").
HEADING_TO_ITS_STOP = True
ITINERARY_MIN = 3            # acts within the days, or the itinerary is silent
ITINERARY_SHARE = 0.3        # of them at the writ's place: the king there


def _codes(king: str, roman: str | None) -> set[str]:
    house = _HOUSE[king[:3].lower()]
    return {c for n in numeral_readings(roman)
            if (c := reigns.REIGN_OF.get((house, n)))}


def regnal_span(code: str, regnal: int) -> tuple[str, str] | None:
    """The first and last day (ISO) of a regnal year, None outside the reign."""
    s = reigns.regnal_start(code, regnal)
    if not s:
        return None
    n = reigns.regnal_start(code, regnal + 1)
    if n:
        e = jdate.add_days(*n, -1)
    else:
        b = reigns.reign_bounds(code)
        e = (jdate.parse_iso(b[1]) if b
             else jdate.add_days(s[0] + 1, s[1], s[2], -1))
    return jdate.iso(*s), jdate.iso(*e)


def feast_day(phrase: str, code: str, regnal: int) -> str | None:
    """The one day (ISO) a feast phrase names inside a regnal year, walked to
    the weekday it names after or before the feast; None where no feast is
    read or it names more than one day."""
    span = regnal_span(code, regnal)
    if not span or not feast_in_text(phrase):
        return None
    hits = []
    for y in range(int(span[0][:4]), int(span[1][:4]) + 1):
        got = resolve_feast(phrase, y)
        if not got:
            continue
        yy, mm, dd, _key = got
        wm = _WALK_RE.search(phrase.lower())
        if wm:
            target = _WEEKDAYS[wm.group(1)]
            step = 1 if "after" in wm.group(2) else -1
            j = jdate.jdn(yy, mm, dd) + step
            while j % 7 != target:
                j += step
            yy, mm, dd = jdate.from_jdn(j)
        day = jdate.iso(yy, mm, dd)
        if span[0] <= day <= span[1]:
            hits.append(day)
    return hits[0] if len(hits) == 1 else None


def _named_day(ctx: str, code: str, regnal: int) -> str | None:
    """The day a regnal date's words before it name: "12 April", or a feast."""
    dm = _W_DM_RE.search(ctx)
    if dm and month_number(dm["month"]):
        mo, d = month_number(dm["month"]), int(dm["day"])
        y = reigns.reign_year_exact(code, regnal, mo, d)
        return jdate.iso(y, mo, d) if y and jdate.is_valid(y, mo, d) else None
    return feast_day(_CLAUSE_RE.split(ctx)[-1], code, regnal)


def return_date(after: str) -> list | None:
    """-> [(ISO day or None, regnal span, phrase)] for the return's OWN date,
    or None.

    The heading before the editors' ":-" may print it ("Inquisition at
    Reading on Sunday the quindene of Easter 8 Edward I [5 May 1280] :-");
    else the sentence after ":-" (or after a place sentence there) must OPEN
    with a day ("Tuesday before St. Mark 20 Edward I.") and hold the regnal
    number itself. A date a finding recites ("On 10 June 16 Edward II", "in
    the year 30 Edward I") is no return's date: the first reader, which took
    every later regnal date, refuted 295 of 614 right dates (48%); this one
    2 of 196 (1.0%)."""
    m = _RETURN_RE.search(after)
    if not m:
        return None
    rest = after[m.end():m.end() + 400]
    he = _HEAD_END_RE.search(rest)
    if he and he.start() < 200:
        head, body = rest[:he.start()], rest[he.end():]
    elif HEADING_TO_ITS_STOP:
        # The heading's ":-" lost (the scan, or the editors' own form):
        # the return's own sentence is its heading, to its first stop.
        stop = _SENTENCE_RE.search(rest)
        head = rest[:stop.start()] if stop else rest
        body = rest[stop.end():] if stop else ""
    else:
        head, body = "", rest
    rm = _W_REG_RE.search(head) if head else None
    if rm:
        ctx = head[:rm.start()]
    else:
        sents = [p.strip() for p in _SENTENCE_RE.split(body) if p.strip()][:3]
        said = None
        for i, p in enumerate(sents[:2]):
            if _DAYSTART_RE.match(p):
                said = p
                break
            if i == 0 and (len(p) > 40 or re.search(r"\d", p)):
                break                    # not a place: the findings began
        if not said or len(said) > 90:
            return None
        rm = _W_REG_RE.search(said)
        if not rm:
            return None
        ctx = said[:rm.start()]
    reg = int(rm["reg"])
    return [(_named_day(ctx, c, reg), regnal_span(c, reg),
             " ".join((ctx.strip()[-60:] + " " + rm.group(0)).split()))
            for c in sorted(_codes(rm["king"], rm["rom"]))]


def weekday_holds(phrase: str, want: str, writ: str) -> bool | None:
    """True or False: the fixed day the phrase names falls on its weekday in
    the first year whose day is on or after the writ; None where no feast is
    read. On the 2,382 agreeing rows it holds 85.6% of right dates and
    10.9% of the same dates two years late."""
    if not feast_in_text(phrase):
        return None
    y0 = int(writ[:4])
    for y in (y0, y0 + 1):
        got = resolve_feast(phrase, y)
        if not got:
            return None
        if jdate.iso(*got[:3]) >= writ:
            return jdate.jdn(*got[:3]) % 7 == _WEEKDAYS[want.lower()]
    return None


def _after(text: str, bracket: re.Match, window: str) -> str:
    """The record's words after its dateline's bracket, one space apart."""
    flat = " ".join((text or "").split())
    bs = " ".join(bracket.group(0).split())
    k = flat.find(bs)
    return flat[k + len(bs):] if k >= 0 else flat[len(window):]


def own_date(after: str, window: str, writ_at: int,
             cands: dict) -> dict:
    """The record's own date and weekday, one family: {kind: True/False}."""
    if _EXEMPT_RE.search(window[:writ_at]):
        return {}
    out: dict = {}
    got = return_date(after)
    if got:
        for k, (_c, _r, _y, day) in cands.items():
            j = jdate.jdn(*jdate.parse_iso(day))
            late = any((iso and jdate.jdn(*jdate.parse_iso(iso)) < j)
                       or (span and jdate.jdn(*jdate.parse_iso(span[1])) < j)
                       for iso, span, _p in got)
            out[k] = not late
    fm = _FIXED_RE.search(after[:260])
    if fm:
        for k, (_c, _r, _y, day) in cands.items():
            v = weekday_holds(fm.group(0), fm.group(1), day)
            if v is not None:
                out[k] = out.get(k, True) and v
    return out


def _file_fits(code: str, regnal: int, mates: list) -> bool | None:
    """The file's dated rows (at least 5) hold the regnal year: 2 before
    their tenth percentile to 1 after their ninetieth, under the file's own
    king; a file of another king refutes, a mixed one (a spread of more than
    4 years) says nothing."""
    if len(mates) < 5:
        return None
    ys = sorted(rg for c, rg in mates if c == code)
    if len(ys) * 2 < len(mates):
        return False
    p10, p90 = ys[len(ys) // 10], ys[min(len(ys) - 1, (len(ys) * 9) // 10)]
    if p90 - p10 > 4:
        return None
    return p10 - 2 <= regnal <= p90 + 1


def _order_fits(code: str, regnal: int, before: list, after: list) -> bool | None:
    """The nearest dated rows either side (3 each): the regnal year 2 before
    the nearest of the same king to 1 after; none of that king refutes."""
    if not before or not after:
        return None
    b = [x for x in before if x[0] == code]
    a = [x for x in after if x[0] == code]
    if not b and not a:
        return False
    near = ([b[-1][1]] if b else []) + ([a[0][1]] if a else [])
    return min(near) - 2 <= regnal <= max(near) + 1


class Witnesses:
    """What the corpus holds that a witness reads: the series' dated rows
    (by volume, by file, with their texts for the teste), the volumes' kings
    and spans, and the itinerary's places. Read once per survey."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.canon = canonical.canonical_sql(conn, "e")
        self.dated: dict = collections.defaultdict(list)
        self.by_file: dict = collections.defaultdict(list)
        self.texts: list = []
        for r in conn.execute(
                "SELECT e.id, e.volume_id, e.entry_order, e.year,"
                "       e.regnal_year, m.short_code, e.entry_text"
                "  FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id"
                "  JOIN monarchs m ON m.id = e.monarch_id"
                " WHERE rt.code = ? AND e.regnal_year IS NOT NULL"
                "   AND e.entry_date IS NOT NULL AND e.entry_date != ''"
                f"   AND ({self.canon})"         # a second reading, once
                " ORDER BY e.volume_id, e.entry_order", (SERIES,)):
            row = (r["entry_order"], r["short_code"], r["regnal_year"],
                   r["year"], r["id"])
            self.dated[r["volume_id"]].append(row)
            f = _FILE_RE.search(r["entry_text"] or "")
            if f:
                self.by_file[(r["volume_id"], int(f.group(1)))].append(row)
            self.texts.append((r["id"], r["year"],
                               " ".join((r["entry_text"] or "").split())))
        self.kings = {v: {x[1] for x in rows} for v, rows in self.dated.items()}
        self.span = {v: (min(x[3] for x in rows), max(x[3] for x in rows))
                     for v, rows in self.dated.items()}
        self.locs: dict = collections.defaultdict(set)
        for lid, name in conn.execute("SELECT id, canonical_name FROM locations"):
            self.locs[re.sub(r"[^a-z]", "", (name or "").lower())].add(lid)
        for lid, name in conn.execute(
                "SELECT location_id, variant_name FROM location_variants"):
            self.locs[re.sub(r"[^a-z]", "", (name or "").lower())].add(lid)
        self.abroad = {lid for lid, c in conn.execute(
            "SELECT id, county FROM locations") if (c or "") in _ABROAD}
        self.memo: dict = {}

    def volume(self, vid, cands: dict) -> dict:
        kings, span = self.kings.get(vid), self.span.get(vid)
        if not kings:
            return {}
        return {k: c in kings and span[0] - 1 <= y <= span[1] + 1
                for k, (c, _r, y, _d) in cands.items()}

    def file_and_order(self, vid, order: int, rid, text: str,
                       cands: dict) -> dict:
        f = _FILE_RE.search(text or "")
        mates = ([(x[1], x[2]) for x in self.by_file.get((vid, int(f.group(1))), [])
                  if x[4] != rid] if f else [])
        rows = [x for x in self.dated.get(vid, []) if x[4] != rid]
        before = [(x[1], x[2]) for x in rows if x[0] < order][-3:]
        after = [(x[1], x[2]) for x in rows if x[0] > order][:3]
        out: dict = {}
        for k, (c, r, _y, _d) in cands.items():
            for v in (_file_fits(c, r, mates), _order_fits(c, r, before, after)):
                if v is not None:
                    out[k] = out.get(k, True) and v
        return out

    def teste(self, before: str, place: str, cands: dict, rid=None) -> dict:
        ti = before.find("Witness")
        if ti < 0:
            return {}
        cut = before.rfind(place) if place else len(before)
        teste = before[ti:cut if cut > ti else len(before)].strip(" .")
        key = " ".join(teste.split())[:28]
        ys = [y for i, y, t in self.texts if key in t and i != rid]
        if len(ys) < 2:
            return {}
        lo, hi = min(ys), max(ys)
        return {k: lo <= y <= hi for k, (_c, _r, y, _d) in cands.items()}

    def _place_ids(self, place: str) -> set:
        k = re.sub(r"[^a-z]", "", place.lower())
        if k in self.locs:
            return self.locs[k]
        out: set = set()
        if len(k) >= 6:
            for v, ids in self.locs.items():
                if len(v) >= 6 and (v.startswith(k) or k.startswith(v)):
                    out |= ids
        return out

    def at(self, place: str, day: str) -> tuple[int, int, int]:
        """(acts at the place, acts with a place, acts abroad) of the crown
        within ITINERARY_DAYS of a day: canonical, not uncertain."""
        key = (place, day)
        if key not in self.memo:
            y, m, d = jdate.parse_iso(day)
            lo = jdate.iso(*jdate.add_days(y, m, d, -ITINERARY_DAYS))
            hi = jdate.iso(*jdate.add_days(y, m, d, ITINERARY_DAYS))
            rows = list(self.conn.execute(
                "SELECT coalesce(l.canonical_name, e.raw_location_text) AS p,"
                "       e.location_id AS lid"
                "  FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id"
                "  LEFT JOIN locations l ON l.id = e.location_id"
                " WHERE e.entry_date BETWEEN ? AND ?"
                f"   AND rt.code IN ({','.join('?' * len(_CROWN))})"
                "   AND coalesce(e.date_confidence, '') != 'uncertain'"
                f"   AND ({self.canon})"
                "   AND coalesce(l.canonical_name, e.raw_location_text, '') != ''",
                (lo, hi, *_CROWN)))
            five = re.sub(r"[^a-z]", "", place.lower())[:5]
            ids = self._place_ids(place)
            at = sum(1 for r in rows if r["lid"] in ids
                     or re.sub(r"[^a-z]", "", (r["p"] or "").lower())[:5] == five)
            self.memo[key] = (at, len(rows),
                              sum(1 for r in rows if r["lid"] in self.abroad))
        return self.memo[key]

    def itinerary(self, place: str, cands: dict) -> dict:
        if not place:
            return {}
        out: dict = {}
        for k, (c, _r, _y, day) in cands.items():
            if reigns.king_abroad(c, day):
                continue                 # the regency's acts, or his abroad
            at, n, abroad = self.at(place, day)
            if n < ITINERARY_MIN or abroad >= n * ITINERARY_SHARE:
                continue
            out[k] = at >= n * ITINERARY_SHARE
        if out and len(out) == len(cands) and not any(out.values()):
            return {}                    # it names another year, or none
        return out


def witness_candidates(text: str, vol_kings: set) -> tuple[str, dict | None]:
    """-> (class, {kind: (reign, regnal year, year, ISO day)}) for a row the
    first reading leaves NONE: N, B and K as above. A row whose kinds each
    hold one reading and two or more of them stand is asked of the
    witnesses (class None)."""
    window = _window(text)
    lines = _lines(window)
    if not lines:
        return NO_DATELINE, None
    m, b = lines[0]
    day, month = int(m["day"]), month_number(m["month"])
    if not month:
        return NONE, None
    regs = regnal_readings(m["regnal"])
    codes = _codes(m["king"], m["roman"])
    ad = int(b.group(1))
    found: dict = collections.defaultdict(set)
    for c in sorted(codes):
        for r in regs:
            y = reigns.reign_year_exact(c, r, month, day)
            if y and jdate.is_valid(y, month, day):
                found["N"].add((c, r, y, jdate.iso(y, month, day)))
        if jdate.is_valid(ad, month, day):
            rb = reigns.regnal_of_day(c, jdate.iso(ad, month, day))
            if rb:
                found["B"].add((c, rb, ad, jdate.iso(ad, month, day)))
    for c in sorted((vol_kings or set()) - codes):
        for r in regs:
            if reigns.reign_year_exact(c, r, month, day) == ad \
                    and jdate.is_valid(ad, month, day):
                found["K"].add((c, r, ad, jdate.iso(ad, month, day)))
    if any(len(v) > 1 for v in found.values()):
        return W_SEVERAL, None
    cands = {k: next(iter(v)) for k, v in found.items()}
    if len({c[3] for c in cands.values()}) < 2:
        return W_ONE, None
    return None, cands


def witness_verdicts(row, cands: dict, w: "Witnesses") -> dict:
    """{family: {kind: True (it stands) / False (refuted)}} for a row."""
    text = row["entry_text"]
    window = _window(text)
    m, b = _lines(window)[0]
    before = window[:m.start()]
    sentences = [s.strip() for s in re.split(r"\.\s+", before) if s.strip()]
    place = sentences[-1] if sentences else ""
    if len(place) > 40 or not re.match(r"[A-Z]", place):
        place = ""
    after = _after(text, b, window)
    return {"volume": w.volume(row["volume_id"], cands),
            "own date": own_date(after, window, m.start(), cands),
            "file and order": w.file_and_order(row["volume_id"],
                                               row["entry_order"], row["id"],
                                               text, cands),
            "teste": w.teste(before, place, cands, row["id"]),
            "itinerary": w.itinerary(place, cands)}


def decide(cands: dict, verdicts: dict) -> tuple[str | None, list]:
    """-> (the kind written or None, the families that name it). A family
    names a kind where it judged that kind standing AND refuted every other:
    paired. One that only refutes the other, never having judged the kind
    (the itinerary with no acts beside its day), names nothing; asked of the
    2,382 agreeing rows, that looser rule wrote the wrong date of two
    (vol. I nos. 346 and 1651, writs a decade and two years older than the
    file their late returns are filed in)."""
    kinds = list(cands)
    refuted = {k for d in verdicts.values() for k, ok in d.items() if ok is False}
    names = {k: [f for f, d in verdicts.items()
                 if d.get(k) is True
                 and all(d.get(o) is False for o in kinds if o != k)]
             for k in kinds}
    got = [k for k in kinds if k not in refuted and len(names[k]) >= 2]
    return (got[0], names[got[0]]) if len(got) == 1 else (None, [])


def _rows(conn: sqlite3.Connection) -> list:
    # the counted mark, written beside a year the witnesses take from the
    # editors' bracket; a corpus without the column holds no such row
    mark = ("e.regnal_year_from_date" if "regnal_year_from_date" in {
        c[1] for c in conn.execute("PRAGMA table_info(entries)")}
        else "NULL AS regnal_year_from_date")
    return list(conn.execute(
        "SELECT e.id, e.slug, e.volume_id, e.entry_order, e.entry_text,"
        "       e.entry_date, e.year, e.month, e.regnal_year,"
        "       e.raw_date_text, e.date_confidence, e.monarch_id,"
        f"       e.source_ref, {mark}"
        "  FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id"
        " WHERE rt.code = ? AND e.regnal_year IS NULL"
        "   AND (e.entry_date IS NULL OR e.entry_date = '')"
        " ORDER BY e.id", (SERIES,)))


def _dated(conn: sqlite3.Connection) -> dict:
    """{volume_id: [(entry_order, year, reign code)]} of the series' rows
    dated in full with a regnal year, in printed order."""
    out: dict = collections.defaultdict(list)
    for vid, order, year, code in conn.execute(
            "SELECT e.volume_id, e.entry_order, e.year, m.short_code"
            "  FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id"
            "  JOIN monarchs m ON m.id = e.monarch_id"
            " WHERE rt.code = ? AND e.regnal_year IS NOT NULL"
            "   AND e.entry_date IS NOT NULL AND e.entry_date != ''"
            " ORDER BY e.volume_id, e.entry_order", (SERIES,)):
        out[vid].append((order, year, code))
    return out


def judge(row, reading: dict | None, dated: list) -> str | None:
    """The class that leaves a read row, or None to write it: the king must
    be one its volume's dated rows hold, and its year within one of the
    nearest dated rows either side."""
    if reading["reign"] not in {code for _o, _y, code in dated}:
        return OTHER_KING
    before = [y for o, y, _c in dated if o < row["entry_order"]]
    after = [y for o, y, _c in dated if o > row["entry_order"]]
    if not before or not after:
        return NO_NEIGHBOURS
    lo, hi = sorted((before[-1], after[0]))
    if not lo - 1 <= reading["year"] <= hi + 1:
        return OUT_OF_ORDER
    return None


def survey(conn: sqlite3.Connection, text_of=None,
           witnesses: bool = False) -> dict:
    """Every undated inq-misc row with no regnal year, its dateline read.

    `text_of(identifier)`, given, is the second reading: a row no reading of
    whose own dateline gives the editors' year is read again on that
    volume's Tesseract text (`read_again`). None leaves the pass as it was.
    `witnesses`, with the second reading, asks the families of witnesses of
    a row the first reading leaves NONE and the second reading read and did
    not write (`witness_candidates`, `witness_verdicts`, `decide`).

    -> {"seen", "classes": Counter, "cells", "slugs", "keep", "witnessed"};
    `keep` the slugs the second reading could not judge, for
    `refile.write_cells`; `witnessed` [(slug, kind, families, day)]."""
    rows = _rows(conn)
    dated = _dated(conn)
    kings = {code: mid for mid, code in conn.execute(
        "SELECT id, short_code FROM monarchs")}
    wit = Witnesses(conn) if witnesses and text_of is not None else None
    seen = seen_datelines() if wit is not None else {}
    classes: collections.Counter = collections.Counter()
    cells: list[dict] = []
    slugs: list[str] = []
    keep: set[str] = set()
    witnessed: list = []
    for r in rows:
        cls, reading = dateline(r["entry_text"])
        first = cls
        if cls == NONE and text_of is not None:
            cls, reading = read_again(r, text_of)
            if cls == AGAIN_UNSEEN:
                keep.add(r["slug"])
        if reading is not None:
            left = judge(r, reading, dated.get(r["volume_id"], []))
            if left:
                cls = SECOND + left if cls == WRITTEN_AGAIN else left
                reading = None
        if (wit is not None and first == NONE
                and cls not in (WRITTEN_AGAIN, AGAIN_UNSEEN)):
            if (read_alike(r, text_of)
                    or _seen_alike(r["entry_text"], seen.get(r["slug"]))):
                cls, reading = _witnessed(r, wit)
            else:
                cls, reading = W_UNALIKE, None
        classes[cls] += 1
        if cls not in (WRITTEN, WRITTEN_AGAIN, *W_WRITTEN.values()):
            continue
        slugs.append(r["slug"])
        why = (f"its dateline {reading['raw_date_text']!r} read as"
               f" {reading['regnal_year']} {reading['reign']} gives"
               f" {reading['entry_date']}, the year the editors print beside"
               f" it ([{reading['bracket']}.])")
        if cls == WRITTEN_AGAIN:
            why = (f"its dateline read again on the Tesseract reading of the"
                   f" same record ({reading['record']}): {why[len('its dateline '):]};"
                   f" the text it was read from has {reading['stored']!r},"
                   " one glyph apart")
        marks = ()
        if cls in W_WRITTEN.values():
            why = reading["why"]
            witnessed.append((r["slug"], reading["kind"], reading["families"],
                              reading["entry_date"]))
            if reading["kind"] == "B":
                marks = (("regnal_year_from_date", 1),)
        for col, new in (("entry_date", reading["entry_date"]),
                         ("year", reading["year"]),
                         ("month", reading["month"]),
                         ("regnal_year", reading["regnal_year"]),
                         ("raw_date_text", reading["raw_date_text"]),
                         ("date_confidence", "inferred"),
                         ("monarch_id", kings[reading["reign"]]), *marks):
            if refile._as_written(r[col]) == refile._as_written(new):
                continue
            cells.append(dict(refile._row("entries", r["id"], r["slug"], col,
                                          r[col], new, why),
                              proposed_by=PROPOSER))
    return {"seen": len(rows), "classes": classes, "cells": cells,
            "slugs": slugs, "keep": frozenset(keep), "witnessed": witnessed}


def _witnessed(row, wit: "Witnesses") -> tuple[str, dict | None]:
    """-> (class, the reading to write or None) of the witnesses' rule."""
    cls, cands = witness_candidates(row["entry_text"],
                                    wit.kings.get(row["volume_id"], set()))
    if cls is not None:
        return cls, None
    verdicts = witness_verdicts(row, cands, wit)
    kind, families = decide(cands, verdicts)
    if kind is None:
        refuted = {k for d in verdicts.values() for k, ok in d.items() if not ok}
        return (W_REFUTED if refuted >= set(cands) else W_UNNAMED), None
    code, regnal, year, day = cands[kind]
    m, b = _lines(_window(row["entry_text"]))[0]
    raw = " ".join(m.group(0).split())[:119]
    told = "; ".join(f"{k} {c[1]} {c[0]} {c[3]}" for k, c in sorted(cands.items()))
    why = (f"its dateline {raw!r} and the editors' [{b.group(1)}.] disagree"
           f" as the page prints them (candidates {told}); the"
           f" {', '.join(families)} witnesses name {kind}, {regnal}"
           f" {code}, {day}, and none refutes it")
    return W_WRITTEN[kind], {
        "reign": code, "regnal_year": regnal, "year": year,
        "month": int(day[5:7]), "day": int(day[8:]), "entry_date": day,
        "bracket": int(b.group(1)), "raw_date_text": raw, "kind": kind,
        "families": families, "why": why}


def apply(conn: sqlite3.Connection, got: dict, path: str | None = None) -> int:
    """Write the dates, years and kings, every original on disk first."""
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo=UNDO, owner=PROPOSER,
                              keep=got.get("keep", frozenset()))


def texts_from(cache_dir: str):
    """`text_of` for `survey`: each volume's Tesseract text, read once."""
    memo: dict = {}

    def text_of(identifier: str) -> str | None:
        if identifier not in memo:
            memo[identifier] = tesseract_text(identifier, cache_dir)
        return memo[identifier]
    return text_of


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
    print(f"  inq-misc entries with neither, read: {got['seen']:,}")
    for cls, n in got["classes"].most_common():
        print(f"    {n:7,}  {cls}")
    print(f"  cells proposed: {len(got['cells']):,}")
    for slug, kind, families, day in got.get("witnessed", []):
        print(f"    witnessed {kind} {day}  {slug}  ({', '.join(families)})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.inqmiscdate",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the dates, regnal years and kings (ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--second-reading", action="store_true",
                    help="read a row no reading of whose dateline gives the"
                         " editors' year again on the Tesseract reading of"
                         " the same record")
    ap.add_argument("--witnesses", action="store_true",
                    help="with --second-reading: ask the families of"
                         " witnesses of a row whose dateline and bracket"
                         " disagree as printed, and write the candidate two"
                         " or more name and none refutes")
    ap.add_argument("--cache", default=None,
                    help="the Tesseract cache the second reading reads back"
                         f" (default {os.path.relpath(TESS_CACHE, ROOT)})")
    args = ap.parse_args(argv)
    if args.apply and args.revert:
        print("  --apply and --revert together: nothing done", file=sys.stderr)
        return 2
    if args.cache and not args.second_reading:
        print("  --cache is the second reading's: pass --second-reading too;"
              " nothing done", file=sys.stderr)
        return 2
    if args.witnesses and not args.second_reading:
        print("  --witnesses judges the rows the second reading reads and"
              " leaves: pass --second-reading too; nothing done",
              file=sys.stderr)
        return 2
    if args.second_reading and args.revert:
        print("  --revert puts back every cell of the ledger, the second"
              " reading's with the first's: pass --revert alone; nothing done",
              file=sys.stderr)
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
    text_of = (texts_from(args.cache or TESS_CACHE) if args.second_reading
               else None)
    got = survey(conn, text_of, witnesses=args.witnesses)
    report(conn, got)
    if not got["seen"]:
        print("  no inq-misc entry without a date and a regnal year was read:"
              " is this the corpus?", file=sys.stderr)
        return 2
    asked = sum(n for cls, n in got["classes"].items()
                if cls == WRITTEN_AGAIN or cls.startswith(SECOND))
    if args.second_reading and asked and asked == got["classes"][AGAIN_UNSEEN]:
        print(f"  the cache at {args.cache or TESS_CACHE} holds no page of"
              " these volumes: nothing judged, nothing written",
              file=sys.stderr)
        return 2
    if args.apply:
        n = apply(conn, got, args.ledger)
        print(f"\n  wrote {n:,} cells ({len(got['slugs']):,} entries) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        report(conn, survey(conn, text_of, witnesses=args.witnesses))
    return 0


if __name__ == "__main__":
    sys.exit(main())
