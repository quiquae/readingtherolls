"""Read the Calendar of Inquisitions Miscellaneous (Chancery), whose date is
neither in a margin nor a witness clause nor a heading, but INLINE in the
entry's own opening sentence.

What the page looks like
-------------------------
The *Calendar of Inquisitions Miscellaneous (Chancery), preserved in the
Public Record Office* (H.M.S.O., 1916-) numbers its entries and states each
one's own date in full, in English, before the substantive finding:

    1.  Writ to the sheriff of Norfolk.  Westminster.  12 January 3 Henry III.
    [1219.]

    Extent.  Thursday after the Purification:-- The manor of Couteshale
    is of ancient demesne ...                          C. Inq. Misc. File 1. (1.)

The dateline is a day, an English month, a regnal year and the king who held
it - "12 January 3 Henry III" - printed by the clerks themselves, not read
off a running head or a margin column. Most entries also carry a bracketed
Arabic year immediately after, the editors' own conversion: "[1219.]" A
second, rarer sub-series within the same volumes - inquisitions "de
Rebellibus", taken after the battle of Evesham (Nos. 609-940 of vol. I) -
opens without a "Writ to ..." address at all and states its date the same
way, with the day sometimes standing in an editorial bracket after a feast
name instead of a plain numeral:

    773.  Lincoln City.

    Inquisition concerning the lands ... Lincoln.  Tuesday, the octave of
    Michaelmas [6 October], 49 Henry III.

Both shapes are read by the one regular expression below: a day (plain or
inside a bracket), a month, a regnal number and a named king, wherever they
sit in the entry's opening clause.

Why the four existing readers see almost nothing
---------------------------------------------------
`etl.aalt.reader.edition` tries each of them and none fits:

  * `parse_calendar` wants a date that opens "Oct. 30." - the MONTH first,
    then the day, with the year read off a running head. This book prints
    the DAY first, then the month, and states its own year inline; the two
    grammars share no anchor, so almost nothing matches by accident (a stray
    hit here and there where an entry's own prose happens to cite a date in
    that shape).
  * `parse_latin` and `parse_diplomatic` want a Roman-numeral day, the word
    "die", and a Latin month ("xv. die Decembris"). This is English prose
    with an English month spelled out; neither pattern matches at all.
  * `parse_escheat` wants a regnal year ALONE in a section heading, with no
    day - the Record Commission's INDEX, not this book's calendar of
    abstracts. Every entry here already states a day, which that reader
    throws away by design.
  * `parse_papal` wants Kalends/Nones/Ides under a Vatican register running
    head. This book's calendar is dated in plain English and its running
    head states the book's own name, not a register number.

So every entry fell to `parse_calendar` by default and was read for a
margin-style month-then-day pattern that is not on the page, which is why
the corpus held only 488 entries for this series (`etl.verify.py`'s own
`A_LIFETIME` comment already named this book, next to the Papal Registers, as
one of the two series whose "raw text carries no year at all" - it does; the
old reader could not find it).

The entry number is the anchor, not the date
-----------------------------------------------
Every entry opens with its own number at the left margin: "1.", "2.", ...
continuously through the volume (each volume restarts at 1; vol. I runs to
2,424, vol. II opens again at 1). That is a far more reliable boundary than
hunting for dates directly, because the corrigenda at the front of each
volume ALSO prints bare numbers at the start of a line ("1007.  The date of
the inquisition is 3 Edward II.") while correcting the calendar's own
entries, and reading those as headings would scatter the sequence by
hundreds before the calendar even begins. `calendar_span` bounds the search
to between the book's own section banner - printed once on the outer title
page and again, verbatim, immediately above entry 1, and nowhere else in
this project's corpus (measured: four Inquisitions POST MORTEM volumes each
mention "Inquisitions Miscellaneous" once, in a cross-reference sentence
that runs on to something else, and none of them continue "(CHANCERY)") -
and the back matter's own running head, "GENERAL INDEX". Inside that span,
`headings` keeps a numbered line only while the numbers keep ascending
(tolerant of a small gap, the way `etl.aalt.parse_djvu`'s IPM reader accepts
one), which is what tells a real heading from a stray corrigenda number
or an OCR digit caught at a line start.

The recital is not the date: the opening clause is a short WINDOW, not a
character count
------------------------------------------------------------------------
A writ's address can run to a long recital before its own dateline
("Writ to the sheriff of Kent to enquire whether the prior of Modinden was
in seisin ... Rochester.  18 January 20 Henry III.  [1236.]" runs to nearly
500 characters before the date), and the dateline itself is sometimes its
own short paragraph, separated by blank lines from both the address before
it and the "Inquisition:--"/"Extent." response after
("2.  Writ to the sheriff of Oxford.  Witness H. de Burgo.  Westminster.

16 May.  7 Henry III.  [1223.]

Inquisition ..."). Stopping at the first blank line therefore missed the
second shape, and a single large character cap risked reading past the
dateline into the substantive finding, where a LATER date can appear that
belongs to something the record recites, not the record itself: "Philippa
de Tilby ... died about the feast of St. Peter ad Cathedram, 32 Henry III
[18 January, 1248]" is a date IN an inquisition taken years afterward, not
the date OF it - the identical trap `etl.aalt.parse_djvu`'s IPM reader
documents hitting and fixing the same way. So `_date_window` consumes up to
three short paragraphs or 900 characters, whichever comes first, and the
LAST matching clause within that window is taken: the operative dateline is
what a "Witness ...", a place and a regnal citation converge on immediately
before the response opens, and a recital's own, earlier citation (measured:
none of the entries this module could check cite an earlier YEAR this way,
because they name the king only in prose - "in the first year of King
Richard" - never as "N King", the one shape this module's regular
expression looks for) sits before it, not after.

A second witness the OCR can defeat
--------------------------------------
Most entries also carry the editors' own bracketed Arabic year right after
the regnal clause. It is not needed to compute a date - the regnal year and
the day already do that, the way every other regnal-dated reader in this
package works - but it is independent evidence the manuscript itself was
read, and it catches a failure nothing else here can. Volume I, entry 205
reads, in the scan, "2 May 38 Edward III. [1254.]": 38 Edward III is 1364,
not 1254, and 1254 is exactly 38 HENRY III - the surrounding entries (204,
206) are both Henry III writs of 1253-54. The king's name is a single word
an OCR scanner mis-set once in roughly 1,500 dated entries; the bracketed
year is a second, independently printed statement of the same fact. When
the two disagree by more than a turnover year can explain, neither can be
preferred without reading the page (the same principle
`etl.aalt.reader.settle_regnal_years` applies to a stated regnal year that
contradicts the date it comes with), so the date is withdrawn rather than
guessed either way - this is the ONE failure mode `settle_regnal_years`
itself cannot catch here, because it recomputes the SAME regnal+king this
module already used to build the date, and a wrong king word passes its own
cross-check every time.

County brackets, read by the shared resolver
------------------------------------------------
Entries that touch several counties print each as its own bracket, "[co.
York]", "[co. Salop]" - English abbreviations, not the Latin-contracted
forms `etl.aalt.parse_escheat.county_of` exists to fold, so they are read
with `etl.counties.resolve` directly (measured: every county form this
book's brackets print resolves at "exact" confidence).

No printed span to gate against
-----------------------------------
Every OTHER edition in this package can check a volume's dates against a
statement the book itself makes of its own span - an "A.D. NNNN-NNNN" title,
the Record Commission's "TEMPORIBUS REGUM ...". This book states none.
Volume I's preface recounts the history of the class and gives no year at
all; volume II's states only where it ENDS ("carries the Calendar down to
the twenty-second year of Edward III") and never where it begins ("the
preface to the first volume" is who is asked instead, and volume I does not
answer). `printed_range` therefore looks for the one statement that WOULD
be trustworthy if either volume printed it - the same "A.D. NNNN-NNNN" title
several other editions in this project carry - and returns (None, None)
when it finds none, exactly the fallback `etl.aalt.parse_papal.printed_range`
and `etl.aalt.parse_escheat.printed_range` take for a title page that cannot
be read. Here the title page CAN be read; it simply never states a span.
That is a verified fact about the book, not a gap to fill in later, and it
means `etl.aalt.reader.believable`/`outside` do not gate this edition - the
per-entry guard already does the equivalent work, because
`etl.aalt.reigns.reign_year`/`reign_year_exact` refuse a regnal number no
king of that name ever reached.

Only two of the printed volumes are on the Internet Archive
----------------------------------------------------------------
The Calendar ran to seven volumes in print (I: 1219-1307, II: 1307-1349,
III: 1348-1377, IV: 1377-1388, V: 1387-1393, VI: 1392-1399, VII: 1399-1422),
but only I and II (both 1916, so out of copyright when Google/university
mass-digitisation ran) carry a machine-readable scan on the Archive.
Searched directly (`archive.org/advancedsearch.php`, three independent
phrasings of the title, on 2026-08-10) it returns exactly these same two
identifiers and nothing else; guessing at the Record Office's own numbering
convention for the other five (`calendarofinquis0{3..7}lond`, etc.) resolves
to nothing, or - the trap this project has hit before, a title sharing no
word with the one being searched for - to five DIFFERENT, already-catalogued
volumes of the Inquisitions POST MORTEM series (1904) that merely reused the
same identifier stem. Volumes III-VII (1937-1968) were still in Crown
copyright throughout the era mass scanning happened and nobody has since
uploaded them; they are not a HathiTrust-shaped problem either (that
project's Google-partner scans are the same pre-1923 stratum IA already
holds). So 1219-1349 is what this reader can recover from the Archive as it
stands today; 1349-1422 remains genuinely absent, not merely unread.

    python3 -m etl.aalt.parse_inq_misc data/aalt/texts/inquisitions_miscellaneous/*.txt
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

from etl import counties, itemtypes, jdate
from etl.aalt import reigns
from etl.aalt.reigns import KING_NAMED
from etl.dates import MONTH_ALT, month_number
from etl.urls import ia_details

# --- routing: is this volume the Calendar of Inquisitions Miscellaneous? ---

# The book's own section banner: printed on the outer title page and again,
# verbatim, immediately above entry 1 - nowhere else in this project's
# corpus (see the module docstring). Requiring the "(CHANCERY)" continuation
# is what keeps this from firing on the Inquisitions POST MORTEM prefaces,
# which mention the bare phrase "Inquisitions Miscellaneous" once each, in a
# sentence that runs on to something else.
_BANNER_RE = re.compile(r"INQUISITIONS\s+MISCELLANEOUS\s*\n+\s*\(CHANCERY\)\.?", re.I)
MIN_BANNER = 1
# The second, independent signal, the same two-witness caution
# `etl.aalt.parse_escheat.is_escheat` and `etl.aalt.parse_papal.is_papal`
# both take: the banner says this IS the book, and a real count of its own
# numbered entries says this module can actually READ it. The Inquisitions
# POST MORTEM series numbers its entries the identical way, so it is the
# banner that tells the two books apart, not this count; this count exists
# so a stray, single mention of the banner phrase elsewhere can never be
# mistaken for the book itself.
MIN_HEADINGS = 100

# The back matter's own running head, repeated on every page of the General
# Index - the same signal `etl.aalt.parse_papal._CAL_END_RE` and
# `etl.aalt.parse_escheat._INDEX_RE` each use to stop before their own
# index floods the reader with name/page-number fragments.
_INDEX_RE = re.compile(r"(?im)^[ \t]*GENERAL\s+INDEX\b")


def calendar_span(text: str) -> tuple[int, int]:
    """(start, end): where this volume's numbered calendar sits in its raw
    text. (0, len(text)) on either edge when a marker is not found, the same
    fallback `etl.aalt.parse_papal.calendar_span` takes."""
    marks = list(_BANNER_RE.finditer(text))
    start = marks[-1].start() if marks else 0
    m2 = _INDEX_RE.search(text, start)
    end = m2.start() if m2 else len(text)
    return start, (end if end > start else len(text))


# --- the numbered heading, and telling it from a corrigenda citation -------

# "1.  Writ to ...", "773-  Lincoln City." (OCR reads the heading's period as
# a hyphen often enough to name), "205,  Writ ...". Leading whitespace is
# tolerated for the same reason: the number is not always flush with the
# text column the way `etl.aalt.parse_djvu._IPM_HEAD_RE` can assume of its
# own coordinate-aware column, because this module has no coordinates, only
# flattened text.
_HEAD_RE = re.compile(r"(?m)^[ \t]{0,6}(\d{1,4})[.\-,]\s+[A-Z]")
# How far a heading number may drop before it is read as a new sequence
# rather than a misread digit - the same tolerance
# `etl.aalt.parse_djvu._parse_pages_ipm` measured for the sibling Inquisitions
# POST MORTEM series, which this book shares its numbering convention with.
_ASCENT_BACK, _ASCENT_FORWARD = 2, 80


def headings(text: str, start: int, end: int) -> list[tuple[int, int, int]]:
    """(match start, first-letter position, entry number) for every heading
    in [start, end), kept only while the numbers keep ascending.

    The corrigenda before the calendar begins prints its own bare numbers at
    a line's start ("1007.  The date of the inquisition is 3 Edward II.",
    correcting entry 1007's date) - `calendar_span` already excludes it, but
    the ascent guard is kept here too as a second defence, the way
    `etl.aalt.parse_djvu._parse_pages_ipm`'s own sequence guard is: a
    misread digit or a rent broken across a line is refused by falling
    outside the running sequence, not by knowing what it is."""
    out = []
    last = None
    for m in _HEAD_RE.finditer(text, start, end):
        n = int(m.group(1))
        if last is None or (last - _ASCENT_BACK) <= n <= (last + _ASCENT_FORWARD):
            out.append((m.start(), m.end() - 1, n))   # end-1: the capital itself
            last = n
    return out


def is_inq_misc(text: str) -> bool:
    """Is this volume the Calendar of Inquisitions Miscellaneous, and
    readable as it? Two signals, neither sufficient alone - see the module
    docstring."""
    if len(_BANNER_RE.findall(text)) < MIN_BANNER:
        return False
    start, end = calendar_span(text)
    return len(headings(text, start, end)) >= MIN_HEADINGS


# --- the entry's own dateline -----------------------------------------------

# "12 January 3 Henry III. [1219.]", "6 October 17 Henry III. [1223.]",
# "[6 October], 49 Henry III." (the de Rebellibus feast-day form),
# "[33] Henry III. [1249]." (an editorially-bracketed regnal number). The
# optional "]" after the day and after the regnal number absorbs both
# bracket shapes without needing two patterns; KING_NAMED (shared with
# `etl.aalt.parse_djvu`'s IPM reader, which reads the identical "day Month,
# regnal King" clause on the sibling Inquisitions POST MORTEM series) is
# wrapped in one named group and re-read afterwards by `_parse_king`, so
# this module never depends on its own internal group numbering - the same
# guard against a silent miscount that a positional `m.group(N)` risks
# whenever a shared sub-pattern is embedded in more than one place.
_DATE_RE = re.compile(
    rf"\b(?P<day>\d{{1,2}})\s+(?P<month>{MONTH_ALT})\.?\s*\]?\s*[,.]?\s*"
    rf"(?P<regnal>\d{{1,2}})\s*\]?\s+(?P<king>{KING_NAMED})\b", re.I)
# The fallback when no day survives near a king: just the regnal citation,
# the same "year only, no day claimed" honesty
# `etl.aalt.parse_escheat.parse_text` writes for its own regnal-only source.
_REGNAL_RE = re.compile(
    rf"\b(?P<regnal>\d{{1,2}})\s*\]?\s+(?P<king>{KING_NAMED})\b", re.I)
_KING_RE = re.compile(KING_NAMED, re.I)


def _parse_king(s: str) -> tuple[str | None, str | None]:
    """(house word, roman numeral) from a "king" capture, read independently
    of whatever group position it happened to occupy in the outer match."""
    m = _KING_RE.match(s)
    return (m.group(1), m.group(2)) if m else (None, None)


# The editors' own bracketed Arabic year, immediately after the clause -
# "III. [1219.]", "III [1219]." A second, independent printed statement of
# the entry's year; see the module docstring, "A second witness the OCR can
# defeat". No leading "^": this is matched with `pos=m.end()` via
# `Pattern.match(string, pos)`, and "^" anchors to the true start of the
# STRING even then, never to `pos` (a real bug caught by testing this
# module against its own worked example, entry 205, before trusting it) -
# `match()` already anchors at `pos` on its own, so no "^" is needed.
_AD_BRACKET_RE = re.compile(r"\s{0,2}\.?\s{0,2}\[(\d{4})\.?\]")
# How far the regnal-derived year and the editors' bracketed year may differ
# before they are two witnesses contradicting each other rather than the
# same turnover-year ambiguity every regnal reader in this package already
# allows for (`etl.aalt.reader._in_turnover`). Measured against the one
# confirmed case this project has found (volume I, entry 205: "38 Edward
# III. [1254.]" is 110 years adrift of "[1254.]" read as 38 HENRY III, the
# correct king by every neighbouring entry) - a genuine turnover slip is at
# most one year out, never a reign apart.
_YEAR_DISAGREE = 1

# A paragraph is the flattened text's own unit, the way
# `etl.aalt.parse_papal._PARA_RE` reads it: a run of otherwise-blank lines.
_PARA_RE = re.compile(r"\n[ \t]*\n+")
# How many short paragraphs, and how many characters, the entry's OWN
# opening clause may run to before the window stops looking - see the
# module docstring, "The recital is not the date".
_WINDOW_PARAS = 3
_WINDOW_CHARS = 900


def _date_window(text: str, pos: int, end: int) -> str:
    """The entry's own opening clause, collapsed to single spaces: up to
    `_WINDOW_PARAS` short paragraphs or `_WINDOW_CHARS` characters,
    whichever comes first."""
    p = pos
    parts: list[str] = []
    total = 0
    for _ in range(_WINDOW_PARAS):
        pm = _PARA_RE.search(text, p, end)
        seg_end = pm.start() if pm else end
        parts.append(text[p:seg_end])
        total += seg_end - p
        if not pm or total >= _WINDOW_CHARS:
            break
        p = pm.end()
    return " ".join(" ".join(parts).split())[:_WINDOW_CHARS]


def _read_date(window: str) -> dict:
    """The entry's own date evidence from its opening-clause window, or {}.

    The LAST combined match in the window is taken, not the first: the
    operative dateline is what "Witness ...", a place and a regnal citation
    converge on immediately before the response opens, and a recital's own
    earlier mention - where one exists at all - sits before it. See the
    module docstring."""
    matches = list(_DATE_RE.finditer(window))
    if matches:
        m = matches[-1]
        king, roman = _parse_king(m.group("king"))
        adm = _AD_BRACKET_RE.match(window, m.end())
        return {"day": int(m.group("day")), "month": month_number(m.group("month")),
                "regnal": int(m.group("regnal")), "king": king, "roman": roman,
                "raw": " ".join(m.group(0).split()),
                "ad_year": int(adm.group(1)) if adm else None}
    matches = list(_REGNAL_RE.finditer(window))
    if matches:
        m = matches[-1]
        king, roman = _parse_king(m.group("king"))
        adm = _AD_BRACKET_RE.match(window, m.end())
        return {"day": None, "month": None, "regnal": int(m.group("regnal")),
                "king": king, "roman": roman, "raw": " ".join(m.group(0).split()),
                "ad_year": int(adm.group(1)) if adm else None}
    return {}


# --- counties, read by the shared resolver ----------------------------------

# "[co. York]", "[co. Salop]" - English abbreviations the way
# `etl.counties.resolve` already expects them (unlike the Latin-contracted
# forms `etl.aalt.parse_escheat.county_of` was built for): see the module
# docstring.
_COUNTY_RE = re.compile(r"\[co\.\s*([A-Za-z]+)\]", re.I)
# etl/verify.py check_column_integrity: raw_location_text under 80 chars,
# raw_date_text under 120, neither holding a newline.
_MAX_LOCATION, _MAX_RAW_DATE = 79, 119


def _counties_in(span: str) -> str | None:
    """Every county this entry's own bracket(s) name, in order, without
    repeats, capped so the joined string never exceeds `_MAX_LOCATION` -
    dropping a whole county from the end rather than cutting one in half,
    the same rule `etl.aalt.parse_escheat.counties_in` follows."""
    out: list[str] = []
    for m in _COUNTY_RE.finditer(span):
        name, _confidence = counties.resolve(m.group(1))
        if not name or name in out:
            continue
        if sum(len(x) for x in out) + len(name) + 2 * len(out) > _MAX_LOCATION:
            break
        out.append(name)
    return ", ".join(out) or None


# --- reading a volume --------------------------------------------------------

# A row's text is capped so a missed heading cannot swallow several entries'
# worth of a page into one row. Measured over volume I's 2,330 kept
# headings: the median entry runs 704 characters and the 99th percentile
# 5,211; the rare outlier past that (one runs 18,466) is where consecutive
# headings were not both recognised, not a single inquisition that long, so
# capping loses no ENTRY - the row still exists, dated from its own
# heading - only the tail of its stored text.
MAX_ENTRY_CHARS = 4000


def _build_row(unit: dict, identifier: str | None, num: int, entry_text: str,
               primary_type: str, county_span: str) -> dict:
    reign_code = year = month = day = entry_date = regnal_year = None
    raw_date_text = unit.get("raw") if unit else None
    if unit and unit.get("king"):
        reign_code = reigns.reign_named(unit["king"], unit["roman"])
    if reign_code and unit:
        regnal, m, d = unit["regnal"], unit["month"], unit["day"]
        y = (reigns.reign_year_exact(reign_code, regnal, m, d) if (m and d)
             else reigns.reign_year(reign_code, regnal, m))
        ad = unit.get("ad_year")
        if ad and y and abs(ad - y) > _YEAR_DISAGREE:
            # two independent printed statements of the year disagree by more
            # than a turnover can explain - neither can be preferred without
            # reading the page. See the module docstring.
            reign_code = None
        elif y:
            year, regnal_year = y, regnal
            if m and d and jdate.is_valid(y, m, d):
                month, day = m, d
                entry_date = jdate.iso(y, m, d)
            # else: the year stands: the day/month is missing or the calendar
            # cannot hold it (an OCR digit misread) - never fabricated either way
    source_ref = f"{identifier} no.{num}" if identifier else None
    return {
        "source": "ia",
        "source_ref": source_ref,
        "source_url": ia_details(identifier) if identifier else None,
        "membrane": None,               # this book cites a File + item number,
                                         # kept in entry_text, not a membrane
        "reign": reign_code,
        "regnal_year": regnal_year,
        "raw_date_text": (raw_date_text or "")[:_MAX_RAW_DATE] or None,
        "entry_date": entry_date,
        "date_confidence": "inferred" if (entry_date or year) else "uncertain",
        "year": year,
        "month": month,
        "raw_location_text": _counties_in(county_span),
        "act_index": None,
        "primary_type": primary_type,
        "has_warranty": False,          # no chancery warranty note in this series
        "entry_text": entry_text,
    }


def parse_text(text: str, identifier: str | None = None,
               reign: str = "auto") -> list[dict]:
    """Every entry this volume's calendar prints, in the order it prints them.

    `reign` is accepted for the router's sake, the way `etl.aalt.parse_papal`
    accepts it, and is not used: every entry states its own king, so there is
    no caller's guess to fall back on."""
    start, end = calendar_span(text)
    heads = headings(text, start, end)
    rows: list[dict] = []
    prev_type: str | None = None
    for i, (pos, letter_pos, num) in enumerate(heads):
        next_pos = heads[i + 1][0] if i + 1 < len(heads) else end
        window = _date_window(text, pos, next_pos)
        unit = _read_date(window)
        # rebuild the heading with a normalised "N. " lead, whatever the scan's
        # own separator was ("773-" as well as "773."), so the shared
        # classifier's numbered-heading rule (etl.itemtypes RULES, "inquisition")
        # sees the shape it expects.
        entry_text = f"{num}. " + " ".join(text[letter_pos:next_pos].split())
        entry_text = entry_text[:MAX_ENTRY_CHARS]
        code, _src = itemtypes.classify(entry_text, prev_type)
        prev_type = code
        rows.append(_build_row(unit, identifier, num, entry_text, code,
                               text[pos:next_pos]))
    return rows


# --- the volume's own printed range -----------------------------------------

# "A.D. NNNN-NNNN" - the same statement several other editions in this
# project read (`etl.aalt.reader._AD_TITLE_RE`,
# `etl.aalt.parse_papal._TITLE_RANGE_RE`). Neither of the two volumes this
# project holds prints it - see the module docstring, "No printed span to
# gate against" - so this exists for a volume that might yet.
_AD_TITLE_RE = re.compile(
    r"\bA\.?\s?D\.?\s*(1[0-9]{3})\s*[-‐-―]\s*(\d{4})\b")


def printed_range(text: str) -> tuple[int | None, int | None]:
    """The years this volume states it covers, on its own title page.

    (None, None) for both volumes this project has actually read: neither
    prints an "A.D. NNNN-NNNN" title, and volume II's own "carries the
    Calendar down to the twenty-second year of Edward III" has no matching
    statement of where it opens to pair with. That is a verified fact about
    the book, not a gap in this function - see the module docstring."""
    start, _end = calendar_span(text)
    m = _AD_TITLE_RE.search(text, 0, start)
    if not m:
        return None, None
    lo, hi = int(m.group(1)), int(m.group(2))
    return (lo, hi) if hi >= lo else (None, None)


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
        prog="etl.aalt.parse_inq_misc", description=__doc__,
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
