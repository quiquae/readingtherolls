"""Coordinate-aware parser for IA Calendar scans (the accuracy fix).

The flattened ``_djvu.txt`` throws away geometry, so the marginal date/place
column bleeds into the entry text ("… for New Temple, Juliana … London. assent")
— which capped the pilot at 55% alignment. The DjVu XML (``_djvu.xml``) keeps a
bounding box on every word, and in these volumes the layout is rigid:

    ┌─ margin (x < threshold) ─┬───────── body (x ≥ threshold) ──────────┐
    │ 1273.                    │                                          │
    │ Nov. 3.                  │  Mandate to the sheriff of York to …     │
    │ Westminster.             │  … all the aforesaid, notwithstanding …  │
    └──────────────────────────┴──────────────────────────────────────────┘

So we split each physical line by x-coordinate: the **margin** yields the year,
the issuing **date**, and the issuing **place** (which the flat parser left null);
the **body** yields clean entry text with the marginal column removed. A margin
date starts a new entry. Body text is then handed to the existing act-splitter and
type classifier (etl.aalt.parse_calendar), so this is a drop-in higher-fidelity
front end.

    python3 -m etl.aalt.parse_djvu <volume>_djvu.xml --reign edw1 [--split] [--sample 3]
"""
from __future__ import annotations

import argparse
import bisect
import collections
import json
import os
import re
import statistics
import sys
import xml.etree.ElementTree as ET

from etl import jdate
from etl.dates import MONTHS, MONTH_ALT, month_number
from etl.urls import ia_details
from etl.parsing import REGNAL_KING_ALT
from .reigns import (KING_NAMED, KING_ROMAN_RE, REIGN_OF, ROMAN_ORDINALS,
                     accession_year, reign_adjacent, reign_named, reign_year,
                     reign_year_exact)
from .parse_calendar import (_MEMBRANE_RE, _WARRANTY_RE, classify_type,
                             first_of_range, split_acts, _clean)

# One shared month vocabulary (etl.dates), split by form: an abbreviation in the
# margin is always a leaked date, but a FULL month name standing alone may be a
# town (March, Cambs.) and is only a leak when text already follows it.
_MONTH_ABBR = {k for k in MONTHS if len(k) <= 4}
_MONTH_FULL = {k for k in MONTHS if len(k) > 4}

_YEAR_RE = re.compile(r"\b(1[0-9]{3})\b")
# common OCR misreadings of the month word, folded before date-matching so a
# garbled month still delimits its entry (else its date/place bleed into the
# previous entry's place field).
_MONTH_FIX = {"bee": "Dec", "dee": "Dec", "jnne": "June", "jime": "June",
              "ang": "Aug", "angnst": "Aug", "febrnary": "Feb", "jnly": "July",
              "octoher": "Oct", "novemher": "Nov", "decemher": "Dec", "noy": "Nov"}
# a date heading in the margin: "Nov. 3." / "May 1." (month word + day number)
_MARGIN_DATE_RE = re.compile(rf"\b({MONTH_ALT})\.?\s+(\d{{1,2}})", re.I)
# the Papal Registers' margins date by the ROMAN calendar instead: "16 Kal.
# May." / "3 Non. Oct." / "2 Id. Nov." / bare "Kal. June" — and "Ibid." as the
# editors' explicit same-date ditto. Resolved to a real day at flush time
# (needs the year: "2 Kal. Mar." is 28 or 29 February).
_ROMAN_DATE_RE = re.compile(
    rf"\b(?:(\d{{1,2}})\s+)?(Kal|Non|Id)[a-z]*\.?\s+({MONTH_ALT})\b", re.I)
_IBID_RE = re.compile(r"\bIbid\b", re.I)
_IDES_15 = {3, 5, 7, 10}                 # March, May, July, October

# The editors' correction of the margin above it: `July 5.` / `[rectius` /
# `June 5.]` / `Pons.` beside the protection for William Ernaldi de Tantalun
# (leaf 327 of CPR 1232-47), `Dec. 8.` / `[rectius 18.)` / `Breamore.`, `Jan.
# 13.` / `[rectius June]` / `Brill.`. Read as a margin line of its own, a date
# inside the bracket opened an entry with no words, dropped at flush, which
# took `Pons.` with it, and the act kept `[rectius` for its place; a bracket
# holding no date (`[rectius 18.)`) went into the place ahead of the name
# (`rectius Breamore`). The bracket is the editors' and not the roll's: it
# opens no entry and names no place. Every one cached in a calendar's margin
# closes on the margin line after the one opening it (`]`, or `)` for it);
# one left open past that line is read as main read it, the bracket's own
# words aside (Latin body text cut into the margin, `[rectius inquisi-` on
# leaf 230 of `patentrollsreig00sirgoog`, never closes).
_CORRECTION_RE = re.compile(r"[\[(]\s*rectius\b", re.I)
_CORRECTION_CLOSE_RE = re.compile(r"[\])]")


def without_correction(text: str, open_: bool) -> tuple[str, bool]:
    """`text`, a margin line, with the editors' `[rectius ...]` taken out,
    and whether one is still open at its end. `open_` says the margin line
    before opened one: it runs to the first `]` or `)` here, and where none
    stands the line is returned as it is."""
    if open_:
        close = _CORRECTION_CLOSE_RE.search(text)
        if close:
            text = text[close.end():]
    while True:
        m = _CORRECTION_RE.search(text)
        if not m:
            return _clean(text), False
        close = _CORRECTION_CLOSE_RE.search(text, m.end())
        if close is None:
            return _clean(text[:m.start()]), True
        text = text[:m.start()] + " " + text[close.end():]


def roman_day(kind: str, n: int, month: int, year: int):
    """(month, day) for 'n KIND month' in `year` — classical inclusive
    backward counting. Kal. = the 1st (counting into the PREVIOUS month);
    Ides = 13th, but the 15th in March/May/July/October; Nones = Ides - 8.
    Returns None for a count that runs off the calendar (an OCR misread)."""
    import datetime as dt
    try:
        if kind == "kal":
            anchor = dt.date(year, month, 1)
        else:
            ides = 15 if month in _IDES_15 else 13
            anchor = dt.date(year, month, ides if kind == "id" else ides - 8)
        d = anchor - dt.timedelta(days=max(1, n) - 1)
    except ValueError:
        return None
    if kind == "kal":
        # N Kal. lands in the month immediately before (or the 1st itself);
        # anything further back is a misread count.
        prev = 12 if month == 1 else month - 1
        if not (d.month == month if n <= 1 else d.month == prev):
            return None
    elif d.month != month:                # Nones/Ides never leave their month
        return None
    return (d.month, d.day) if d.year == year else None
_REGNAL_RE = re.compile(
    rf"\b(\d{{1,2}})\s+{REGNAL_KING_ALT}(?:\s+[IVXLl]{{1,4}})?\b")
_RUNHEAD_RE = re.compile(r"CALENDAR|PATENT\s+ROLLS|CLOSE\s+ROLLS", re.I)


def _repair_day(raw: str) -> int:
    """A margin day past 31 is an OCR digit confusion, not a date. The one
    attested pattern is a leading 3 read as 8 ("March 80." for March 30,
    "81 of January" for 31): repair 8x to 3x when that lands on a real day,
    else keep the misread (the entry stays honestly undated). Never invents:
    only this attested substitution is tried."""
    day = int(raw)
    if day > 31 and raw[0] == "8":
        cand = int("3" + raw[1:])
        if 1 <= cand <= 31:
            return cand
    return day


def _month_day(dm) -> tuple[int | None, int]:
    """(month, day) out of a `_MARGIN_DATE_RE` match, the day repaired."""
    return month_number(dm.group(1)), _repair_day(dm.group(2))


def margin_month_day(raw: str | None) -> tuple[int, int] | None:
    """The month and day a stored `raw_date_text` states, read as the parser
    read them when it stored it -- the same match, the same repair -- or None
    for a margin with no "Month day" in it (a Roman date, an "Ibid.")."""
    dm = _MARGIN_DATE_RE.search(raw or "")
    if not dm:
        return None
    month, day = _month_day(dm)
    return (month, day) if month else None


def real_date(year: int | None, month: int | None,
              day: int | None) -> str | None:
    """The ISO date, only if the calendar holds that day; otherwise None.

    The marginal day-numeral is the OCR's weakest cell (small italic figures),
    so it can read "Sept. 30" as "Sept. 80": day 80, Feb 30 and month 13 are
    refused, and an impossible read stays undated. ONE builder, so a repair
    that dates an entry the parser left undated builds the date exactly as
    the parser would have.

    The test is the JULIAN one (`etl.jdate.is_valid`), the calendar these
    dates are in and the one every other builder here uses. Until 2026-11-10
    it was `datetime.date`'s proleptic Gregorian test, which refuses 29
    February in 1300, 1400 and 1500: on the served corpus that left 4 days
    the scans print undated -- `Feb. 29` in 28 Edward I (1300) once and in 1
    Henry IV (1400) three times, e.g. `close-ia_calendarofcloser04grea-01871`
    -- and `etl.julianleap` dated those 4 in place, by this builder."""
    if not (year and month and day):
        return None
    if not jdate.is_valid(year, month, day):
        return None
    return jdate.iso(year, month, day)


def _fix_months(text: str) -> str:
    return re.sub(r"[A-Za-z]{3,7}",
                  lambda m: _MONTH_FIX.get(m.group().lower(), m.group()), text)


# OCR bullets / rule characters / stray glyphs that are never real text.
_JUNK_RE = re.compile(r"[^\w\s.,;:'\"()\[\]£&/?-]")
_CONT_RE = re.compile(r"[—–-]+\s*cont\b\.?", re.I)


_INDEX_HEAD_RE = re.compile(r"\bINDEX\b", re.I)
_ANY_NUM_RE = re.compile(r"\b\d{1,4}\b")


def is_index_page(page) -> bool:
    """An index leaf: an 'INDEX' running head over a dense numbered body.

    THE detector — the index parser reads these pages, the body parser must
    SKIP them (an index leaf parsed as body text leaks 'Thorneton. See
    Thornton, 454' fragments into entries and fabricates junk persons)."""
    if not page or len(page) < 12:
        return False
    head = " ".join(w[1] for line in page[:2] for w in line)
    if not _INDEX_HEAD_RE.search(head):
        return False
    numbered = sum(1 for line in page
                   if _ANY_NUM_RE.search(" ".join(w[1] for w in line)))
    return numbered >= 10


def _clean_body_line(text: str) -> str:
    """Strip section-header cruft (Membrane / regnal / '— cont.') and OCR bullet
    glyphs (♦ ■ …) from a body line, so headers don't leak into entry text."""
    t = _MEMBRANE_RE.sub(" ", text)
    t = _REGNAL_RE.sub(" ", t)
    t = _CONT_RE.sub(" ", t)
    t = _JUNK_RE.sub(" ", t)
    return _clean(t)


def _join_body(lines: list[str]) -> str:
    """Join a run of physical body lines into prose, healing words the printer
    hyphenated across a line break ('here-' + 'ditary' -> 'hereditary'). We can do
    this safely because we know the line boundaries: a line-FINAL hyphen after a
    letter, followed by a lower-case continuation, is a split word — so we drop the
    hyphen and rejoin with no space. A real compound ('safe-conduct') stays intact
    because it does not sit at a line end."""
    parts: list[str] = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if parts and re.search(r"[A-Za-z]-$", parts[-1]) and re.match(r"[a-z]", ln):
            parts[-1] = parts[-1][:-1] + ln          # heal the split word
        else:
            parts.append(ln)
    return " ".join(parts)


# function words never appear inside an issuing-place name, so they mark where
# body text has leaked into the margin column — stop the place there.
_PLACE_STOP = {"and", "the", "of", "to", "for", "in", "at", "by", "with", "on",
               "upon", "during", "from", "his", "her", "who", "all", "that",
               "view", "made", "before", "witness", "witnessed"}
# (_MONTH_ABBR/_MONTH_FULL are derived from etl.dates.MONTHS at the top.)
# abbreviations that end in a period but do NOT terminate the place ("St. Albans",
# "co. Kent") — so period-truncation of the marginal place doesn't cut them short.
_PLACE_ABBR = {"st", "co", "cos", "gt", "lt", "nr", "abbey"}
# calendar act/heading words that print in the margin above the place and leak onto
# the front of it ("Grant Westminster", "Inspeximus Westminster") - never part of a
# place name, so they are dropped from the LEADING position (a trailing one already
# stops at its period). Keeps "Westminster" a clean, linkable place.
#
# This overlaps etl.placewords, which derives the same kind of vocabulary by
# measurement, and it looks like the hardcoded twin of a derived list. It is
# not, and the two must both stay. Asked how many of these 49 words the
# derivation finds, the answer is none of them, because this list runs at
# PARSE time: it takes "Grant" off before the place ever reaches the corpus,
# so the corpus never records a place written with it, and a pass that
# measures the corpus cannot see a word this one has already removed. The
# filter erases its own evidence.
#
# So they cover different ground and neither subsumes the other. This holds
# the act vocabulary the calendars print as headings; etl.placewords holds
# what survives into the corpus, which is forenames ("John Westminster") and
# the OCR's own spellings of the words here - inspevimus, jnspeximus,
# lnspeximus, inspextmus, none of which anyone would think to type.
#
# Do not "simplify" one into the other. Deleting this list regresses the
# parser silently, and the regression shows up as act words standing in the
# place column months later.
_PLACE_LEAD_SKIP = {
    "grant", "grants", "mandate", "order", "licence", "license", "pardon", "pardons",
    "presentation", "presentations", "protection", "protections", "commission",
    "commissions", "appointment", "appointments", "confirmation", "confirmations",
    "exemption", "exemptions", "lease", "ratification", "inspeximus", "writ", "writs",
    "signification", "restitution", "revocation", "association", "notification",
    "exemplification", "prohibition", "acknowledgment", "acknowledgement", "vacated",
    "memorandum", "whereas", "safe", "conduct", "letters", "release", "respite",
    "restoration", "acceptance", "acquittance", "general",
    # Close Rolls open "To the sheriff of ...": the address leaks a leading "To the"
    # (and a courtesy "Master") onto the place — "To Westminster" -> "Westminster",
    # bare "To" -> no place; an addressee's name simply won't match a location. A
    # leading "the" is dropped too: the gazetteer canonicalises "the New Temple" as
    # "New Temple", so stripping it makes the place linkable, never less so.
    "to", "master", "the",
}


def _clean_place(text: str) -> str | None:
    """A place is a short proper name (1-4 words). Drop date/year/page-number
    fragments, stop at the first function word (body text that leaked in), and
    strip leading OCR junk."""
    text = _MARGIN_DATE_RE.sub(" ", _YEAR_RE.sub(" ", _fix_months(text)))
    out: list[str] = []
    for t in re.split(r"\s+", text):
        letters = re.sub(r"[^A-Za-z]", "", t).lower()
        if not letters or re.fullmatch(r"[\d.,]+", t):
            continue
        if letters in _MONTH_ABBR or (letters in _MONTH_FULL and out):
            continue                           # a bare month ("Oct"/"April") is a
                                               # leaked date; keep a standalone town
                                               # named like a month (March, Cambs.)
        if not out and letters in _PLACE_LEAD_SKIP:
            continue                           # a marginal act heading ("Grant") that
                                               # printed above the place and leaked on
        if letters in _PLACE_STOP and out:
            break
        if letters in {re.sub(r"[^a-z]", "", w.lower()) for w in out}:
            continue                       # a place names one location: drop a
                                           # repeated token (merged "Westminster
                                           # Westminster..." from a missed split)
        out.append(t.strip(" ,.;:"))
        # the marginal place is period-terminated ("Westminster.") with the body
        # continuing after it on the same line — so a sentence period ends the place,
        # unless the token is an abbreviation that legitimately carries one.
        if t.rstrip().endswith(".") and letters not in _PLACE_ABBR:
            break
        if len(out) >= 4:
            break
    place = re.sub(r"^[^A-Za-z]+", "", _clean(" ".join(out))).strip(" ,.;:")
    return place or None


def _djvu_x1(word) -> int | None:
    c = word.get("coords")
    if not c:
        return None
    try:
        return int(c.split(",")[0])
    except (ValueError, IndexError):
        return None


def _volume_threshold(pages: list) -> int:
    """One column-split x for the WHOLE volume. The printed text block and its
    marginal date/place column sit at a fixed x on every page, so pooling all the
    word positions across the volume gives a crisp, stable gutter — far better
    than a per-page guess (which swings hundreds of px on sparse pages and then
    pulls body words like "Grant" into the place, or drops the date into the
    body). We histogram the pooled x's, drop near-empty bins (stray words that
    leak into the gutter), and put the threshold in the widest gap between the
    populated margin bins and the body block. Scale-invariant. `pages` is a list
    of pages, each a list of lines of (x, text[, conf]) from ANY OCR source."""
    xs = [w[0] for page in pages for line in page for w in line
          if w and w[0] is not None]
    if len(xs) < 50:                                  # too little to pool (unit tests)
        return 400
    lo, hi = min(xs), max(xs)
    span = hi - lo
    if span < 200:
        return 400
    B = 25
    nb = int((hi - lo) // B) + 1
    counts = collections.Counter(int((x - lo) // B) for x in xs)
    # "dense" relative to the peak column: the body's per-bin count and the narrow
    # margin columns both clear this, while gutter noise and front-matter stragglers
    # do not (an absolute floor mislabels gutter noise as a column and drags the
    # body edge left).
    peak = max(counts.values())
    floor = max(3, int(peak * 0.10))
    dense = [counts.get(i, 0) >= floor for i in range(nb)]
    # The body is the justified text block: it spans most of the page width, so it
    # is the single WIDEST contiguous run of dense bins. The marginal date/place
    # columns are dense too but narrow (short runs), and front-matter junk is
    # sparse — so the longest run is the body, and its left edge is the anchor.
    best_len = best_start = 0
    i = 0
    while i < nb:
        if dense[i]:
            j = i
            while j < nb and dense[j]:
                j += 1
            if j - i > best_len:
                best_len, best_start = j - i, i
            i = j
        else:
            i += 1
    thr = None
    if best_start > 0 and best_len >= 8:
        j = best_start - 1                            # walk left across the gutter
        while j > 0 and not dense[j]:
            j -= 1
        margin_right = lo + (j + 1) * B               # right edge of the margin column
        body_left = lo + best_start * B
        thr = (margin_right + body_left) // 2
    # Sanity + fallback. A correct split leaves only the marginal minority (a
    # handful of date/place tokens per entry) to its left. If the run-based split
    # collapsed — e.g. a front-matter-heavy slice merged margin+gutter+body into
    # one run and anchored on the place column — the left fraction falls outside
    # that band; fall back to a percentile that sits in the plausible gutter.
    if thr is None or not (0.04 <= sum(x < thr for x in xs) / len(xs) <= 0.30):
        thr = sorted(xs)[int(len(xs) * 0.09)]
    # The amputation guard. Whatever split the histogram found, the decisive
    # invariant is about LINE-FIRST words: the marginal column holds a date or
    # place only at the head of an entry, so only a minority of lines start in
    # it. A threshold that puts most line-starts in the margin has landed
    # inside the body's hanging indent — and then the first word of every
    # continuation line is silently amputated ("Order to cause Geoffrey de
    # [Corton] to be acquitted": the surname was read at 95% confidence and
    # thrown away; measured 67% of line-firsts amputated on one volume).
    # When that happens, re-split on the line-first distribution itself, which
    # is cleanly bimodal (margin starts vs body starts), at its widest gap.
    return max(150, thr)


def _gutter(starts: list[int], B: int = 25) -> int | None:
    """The margin/body split for one set of line-start x's, or None if the
    distribution is not bimodal enough to trust.

    The body is where most lines start; the margin column sits left of it with
    a clear empty gutter between. So: take the densest bins, and split at the
    LAST gap before the body's own left edge — not the widest gap, since a
    wide empty strip often sits further left (page numbers, running heads) and
    splitting there classes the margin date itself as body."""
    if len(starts) < 12:
        return None
    lo = min(starts)
    counts = collections.Counter(int((x - lo) // B) for x in starts)
    floor = max(2, int(len(starts) * 0.02))
    dense = sorted(i for i, n in counts.items() if n >= floor)
    if not dense:
        return None
    body = max(dense, key=lambda i: counts[i])       # the busiest column
    gap_at = gap_len = None
    for a, b in zip(dense, dense[1:]):
        if b - a >= 2 and b <= body:
            gap_at, gap_len = a, b - a
    if gap_at is None:
        return None
    # three-quarters across the gutter, towards the body: a margin date trails
    # its day numeral right of where the line starts, and it must stay margin
    return lo + (gap_at + 1) * B + gap_len * B * 3 // 4


def _page_thresholds(pages: list, keep_margin: bool = False) -> list[int]:
    """A column-split x for EACH page, found on that page's own geometry.

    Scans drift sideways AND change scale between sections, so no single
    volume-wide split holds: one 771-leaf volume needed 951 at the front and
    508 later, and a global value emptied every margin (the volume parsed to
    zero). Each page therefore finds its own gutter from its own line-starts;
    pages too sparse to be sure fall back to the volume's median of the pages
    that were sure. Index leaves are excluded from that fallback: they are a
    different book (dense two-column lists, no margin) and the body parser
    skips them anyway.

    `keep_margin=True` moves a split that took the page's margin for its
    body to the page's own gutter, found off its words' boxes
    (`_keeps_the_margin`); without it every page is split as it always
    was."""
    own, fallback = _page_splits(pages)
    thrs = [max(150, g if g is not None else fallback) for g in own]
    if not keep_margin:
        return thrs
    return [_keeps_the_margin(page, thr) for page, thr in zip(pages, thrs)]


# A margin prints a date and a place, a few words to a line. A split that
# puts more of a line's words than this in the margin is inside the body,
# and no date it reads there is a margin's.
_MARGIN_WORDS = 8
_DIGIT_RE = re.compile(r"\d")


def _crossing(words: list):
    """x -> how many of `words` a split at x runs through: a word is
    crossed where its left < x < its right. A word of no width is given
    one pixel, so that it never counts below zero; a split, a whole pixel,
    never runs through it."""
    starts = sorted(w[0] for w in words)
    ends = sorted(w[0] + max(1, w[5]) for w in words)
    return lambda x: (bisect.bisect_left(starts, x)
                      - bisect.bisect_right(ends, x))


def _split_bands(page: list) -> list:
    """Every way a split can divide a page's words between margin and
    body, left to right.

    -> [(lo, hi, x, crossed, dates, body), ...]: one row per band of splits
    (lo, hi] that put the same words in the margin (a word is margin where
    its left x lies left of the split, as `_parse_pages` reads it). `x` is
    the split in the band that runs through fewest word boxes, which is
    always `hi`: no word starts inside the band, so a word crossing any
    split in it started at or before `lo` and crosses every split up to its
    end. `crossed` is how many words `x` runs through, `dates` how many
    lines open a dated entry there (the margin words read as `_parse_pages`
    reads them, up to `_MARGIN_WORDS` of them), and `body` how many lines
    keep a word in the body.

    Words must carry their width (`ocr_tesseract.tsv_to_page(...,
    boxes=True)`): a split is judged by where words END, and a page
    without that is refused rather than judged on where they start, which
    is how `_gutter` came to take a margin for a body."""
    lines = [sorted(line, key=lambda w: w[0]) for line in page if line]
    words = [w for line in lines for w in line]
    if any(len(w) < 6 or w[0] is None or w[5] is None for w in words):
        raise ValueError(
            "keep_margin needs each word's x and width: read the page with"
            " ocr_tesseract.tsv_to_page(..., boxes=True)")
    if not words:
        return []
    crossed = _crossing(words)
    last = max(w[0] + max(1, w[5]) for w in words)
    dated = [_dated_prefixes(line) for line in lines]
    starting = collections.defaultdict(list)
    for i, line in enumerate(lines):
        for w in line:
            starting[w[0]].append(i)
    rows, held = [], [0] * len(lines)
    dates, body, lo = 0, len(lines), -1
    for hi in sorted(starting) + [last + 1]:
        rows.append((lo, hi, hi, crossed(hi), dates, body))
        for i in starting.get(hi, ()):
            dates -= dated[i][held[i]]
            held[i] += 1
            dates += dated[i][held[i]]
            body -= held[i] == len(lines[i])
        lo = hi
    return rows


def _dated_prefixes(line: list) -> list[int]:
    """[0 or 1 for each n = 0..len(line)]: whether the line's first n words,
    read as a margin, open a dated entry (`_MARGIN_DATE_RE` on them as
    `_parse_pages` cleans them). A date needs a digit, and neither `_clean`
    (whitespace) nor `_fix_months` (letters) makes one, so no prefix is
    read before the first word holding a digit: most lines hold none in
    their first words, and this read is most of what the opt-in costs."""
    flags = [0] * (len(line) + 1)
    first = next((i for i, w in enumerate(line[:_MARGIN_WORDS])
                  if _DIGIT_RE.search(w[1])), None)
    if first is None:
        return flags
    for n in range(first + 1, min(len(line), _MARGIN_WORDS) + 1):
        flags[n] = int(bool(_MARGIN_DATE_RE.search(
            _fix_months(_clean(" ".join(w[1] for w in line[:n]))))))
    return flags



def _keeps_the_margin(page: list, thr: int) -> int:
    """`thr`, or the page's own gutter where `thr` took its margin for its
    body.

    Leaf 135 of CPR 1330-34 starts more lines in its margin than at its
    body's edge, `_gutter` split it at 623, inside the margin (through 18
    words), and the page read no date: its acts carry the foot of leaf 134
    (the grant to Isabella la Converse, printed beside `April 13. / Pont
    Ste. / Maxence.`). The first opt-in (`06c96d96`, withdrawn) gave such a
    page the volume's split, which ran through more than 10 of the lines on
    65 of the 170 pages it was for. This one finds the page's own gutter
    off its words' boxes (`_split_bands`): leaf 135 moves to 990, through
    no word, and reads 10 dates; leaf 237 of `calendarofpatent06grea`,
    whose volume split, 617, runs through 30 words, keeps its own 364; and
    leaf 294 of CPR 1330-34 and leaf 473 of `calendarpatentr00offigoog`,
    scanned at a third of their volumes' width, where the volume's split
    runs through 38 and 35 words and reads no date, move into the gutters
    their scans show (330 to 423, 315 to 452).
    Measured over every cached volume on 2026-10-26
    (docs/review/2026-10-26-the-split-that-cuts-no-line.md).

    A page moves only to a split RIGHT of `thr` that reads more of its
    margin's dates, runs through no more word boxes than `thr` does and
    through at most one line in ten (a gutter is crossed only by what runs
    across it, a heading or a margin's long place-name; a split crossed
    more often is inside a column of text), and leaves at least half the
    page's lines a word in the body; of those, the one reading most dates,
    then crossing fewest words, then the leftmost, which keeps fewest words
    in the margin. That last is a choice between faults: the independent
    review of 2026-10-26 built a page on which it puts a short place-name
    centred under its date in the body (`Ely.`, starting right of every
    `May k.`), and the rightmost and the widest band each take a body word
    into the margin where the body's words line up. How often the tie
    arises on real pages is measured in
    docs/review/2026-10-26-the-split-that-cuts-no-line.md."""
    rows = _split_bands(page)
    if not rows or thr > rows[-1][1]:
        return thr
    here = next(r for r in rows if r[0] < thr <= r[1])
    most = sum(1 for line in page for w in line
               if w[0] < thr < w[0] + max(1, w[5]))
    lines = sum(1 for line in page if line)
    better = [r for r in rows if r[2] > thr and r[3] <= most
              and 10 * r[3] <= lines and 2 * r[5] >= lines
              and r[4] > here[4]]
    if not better:
        return thr
    return max(better, key=lambda r: (r[4], -r[3], -r[2]))[2]


def _page_splits(pages: list) -> tuple[list, int]:
    """(each page's own gutter, or None where `_gutter` is not sure; the
    volume's fallback split), the two halves `_page_thresholds` joins.

    Kept apart for a reader that must tell a page's own split from the
    volume's: `_gutter` takes the busiest column of line starts for the
    body, and on a page where more lines start in the margin than at the
    body's edge it splits INSIDE the margin. Leaf 135 of CPR 1330-34 starts
    13 lines at x 611 (its dates) and 12 at x 986 (its body), so its split
    is 623 against the volume's 908, every margin date on it is read as
    body, and its acts carry the foot of leaf 134 (`June 4. Thetford.`):
    `scripts/the_split_that_took_the_margin.py`, 2026-10-25."""
    own = []
    for page in pages:
        starts = [l[0][0] for l in page if l and l[0][0] is not None]
        own.append(_gutter(starts))
    solid = sorted(g for g, page in zip(own, pages)
                   if g is not None and not is_index_page(page))
    fallback = solid[len(solid) // 2] if solid else _volume_threshold(pages)
    return own, fallback

def _page_number(page: list) -> int | None:
    """The printed page number: a bare integer on the running-head line — kept so
    every entry can cite an honest volume + page reference."""
    for line in ((page[0], page[-1]) if page else ()):
        if _RUNHEAD_RE.search(" ".join(w[1] for w in line)):
            for w in line:
                m = re.fullmatch(r"(\d{1,4})\.?", (w[1] or "").strip())
                if m:
                    return int(m.group(1))
    return None


# A reign switch must be confirmed by this many running heads showing the new reign
# (with no intervening current-reign head) before it commits — a glyph misread cluster
# must not flip a single-reign volume. 3 (not 2) also stops a two-page "II"->"III"
# misread from flipping, while genuine reign transitions span many leaves; combined
# with symmetric confirmation this fully fixed the Richard II close-roll mis-flip and
# kept the real Edward IV->Richard III split clean.
_REIGN_SWITCH_MIN = 4


def _in_printed_order(lines: list, thr: int) -> list:
    """A page's lines in the order they are PRINTED, for `_parse_pages(...,
    by_position=True)`.

    Tesseract often sets a page's margin column as blocks AHEAD of its body,
    so in its reading order the parser meets every date before any act,
    opens an entry for each, drops the empty ones at `flush`, and gives every
    act the last date it read. Measured on the served corpus of 2026-10-04,
    **24,971 of 352,194 acts placed on their page carry another act's day**
    (18,393 canonical, 94 volumes), and 120 of them a year out where the
    carried day crosses a regnal anniversary: leaf 87 of CPR 1388-92 prints
    `June 28.` to `July 6.` under `1389.`, and all 8 of its entries carry the
    foot's `June 16.` (docs/review/2026-10-04-the-collapsed-day.md).

    Each line stands at the MEDIAN top of its words, because the least top
    lets one bad box lift an act off its own date (`Protection,` 51 px high
    on leaf 501 of CPR 1307-13); a line of margin words only stands half a
    line earlier, because an act's first line often sits a few pixels above
    the date printed level with it (leaf 87: 1062 against 1071); and
    Tesseract's own order breaks ties. Half a line is half the median height
    of every word on the page. Measured with this order before it was
    written here (`scripts/the_act_sits_under_its_year.py --positional`):
    16,595 of the 22,949 wrong-day rows the parser still aligns take the day
    printed beside them; of the 272,728 aligned rows carrying the right day,
    15 take another, 4,677 are no longer one act, and 10,428 take another
    YEAR, which is why a repair never takes its year from this reading.

    Words must carry their top and height (`ocr_tesseract.tsv_to_page(...,
    tops=True)`). A page without them is refused rather than read in
    Tesseract's order, which would be the collapsed day again, quietly."""
    words = [w for line in lines for w in line]
    if (any(not line for line in lines)
            or any(len(w) < 5 or w[0] is None or w[3] is None for w in words)):
        raise ValueError(
            "by_position needs every line to hold words, and each word its x,"
            " top and height: read the page with ocr_tesseract.tsv_to_page("
            "..., tops=True)")
    half = 0.5 * (statistics.median(w[4] for w in words) if words else 30)

    def at(item):
        i, line = item
        top = statistics.median(w[3] for w in line)
        return (top - (half if all(w[0] < thr for w in line) else 0), i)

    return [line for _, line in sorted(enumerate(lines), key=at)]


def _parse_pages(pages, identifier: str, reign: str, split: bool,
                 source: str = "ia", by_position: bool = False,
                 keep_margin: bool = False, corrections: bool = False):
    """Source-agnostic core. `pages` yields pages, each a list of lines, each a
    list of (x1, text) words — so it runs identically on IA's ABBYY DjVu XML, on
    Tesseract hOCR, or on ALTO. Separates the marginal date/place column by x and
    tracks the printed page number.

    `by_position=True` reads each page's lines in the order they are printed
    (`_in_printed_order`), so that an act takes the date printed beside it
    rather than the last one Tesseract read. It is opt-in: ingest, every
    repair's page witness (`regnalmisread.page_witness`) and the gates built
    on them read in Tesseract's order, and keep doing so. Read in position the
    parser meets a page's running head before its dates, so a misread head
    governs them -- leaf 87's `18 RICHARD II.` (13, the bold 3 read as 8) puts
    acts of 1389 in 1394 -- and a repair built on this reading must take its
    DAY from it and its year from the regnal year the row already holds.

    `keep_margin=True` moves a split that took a page's margin for its body
    to the page's own gutter, found off its words' boxes
    (`_keeps_the_margin`), and needs every word's width
    (`ocr_tesseract.tsv_to_page(..., boxes=True)`); a page without one is
    refused. It is opt-in, as `by_position` is: a page read at another
    split reads other words, days, places and leaves, and on the densest
    pages other acts, so no pass may take it as a cell repair.
    `corrections=True` reads the editors' `[rectius ...]` in the margin as
    the correction it is (`without_correction`): it opens no entry and names
    no place, so the act keeps the date printed outside it and takes the
    place printed under it (leaf 327 of CPR 1232-47: `July 5.` /
    `[rectius` / `June 5.]` / `Pons.`). It is opt-in, as the two above are:
    the default reading is the stored corpus's, and the place gate asks the
    default survey, so the place pass takes it with its write. No pass may
    take a DATE from it: where the acts after a bracketed act print no date
    of their own, main's reading gave them the bracket's (the editors'
    corrected day, by opening an entry at it) and this one gives them the
    roll's (leaves 330 and 332 of CPR 1232-47, one page scanned twice:
    `June 2.` / `[rectius |` / `July 2.]` / `Saintes.`, the acts below it
    stored at 2 July 1242 and read here at 2 June). The place pass asks the
    date only to refuse an act whose day it no longer reads."""
    out = []
    cur = None
    prev = {"type": None}    # threads act-type inheritance ("The like…") across acts
    year = membrane = regnal = page_no = leaf_no = None
    regnal_leaf = None       # the leaf whose line the head in force was read
    #                          from: a misread head is held to the next one the
    #                          parser accepts, so this says which printed head
    #                          governs an act (`--one-digit` asks heads_seen.csv)
    regnal_from = None       # the first number of a printed range (`26—27
    #                          HENRY III.`) whose second half `regnal` is
    year_leaf = None         # the page whose margin last printed an AD year
    pending_year = None      # an out-of-sequence year head awaiting confirmation
    page_year = None         # the last AD year THIS page's margin printed,
    #                          kept whether or not the window accepted it
    prev_roman = None        # last Roman-calendar margin date, for "Ibid." 
    cur_reign = reign                            # the driver's reign is the fallback;
    # the UPPERCASE running head ("16 EDWARD IV") is authoritative per page below.
    pending_reign = None                         # a tentative forward switch, not yet
    pending_count = 0                            # confirmed by _REIGN_SWITCH_MIN heads.

    def flush():
        nonlocal cur
        if not cur:
            return
        body = _clean(_join_body(cur["body"]))
        if len(body) < 15:
            cur = None
            return
        place = _clean_place(cur["place"])
        y = (reign_year(cur.get("reign") or reign, cur["regnal"],
                        cur["month"], cur["day"])
             if cur["regnal"] else None)
        # No regnal year in force (the Papal Registers date by pontifical year,
        # not the English king's) — fall back to the AD year the margin printed
        # ON THIS ENTRY'S OWN PAGE, exactly as the editors meant it to be read.
        # The page test is load-bearing: a year head carried forward across
        # pages goes stale and would mass-misdate whole letter-books (measured:
        # a 2,114-entry volume collapsed onto 2 distinct years). No same-page
        # year, no date.
        if (y is None and cur["year"] and 1000 <= cur["year"] <= 1600
                and cur.get("year_on_page")):
            y = cur["year"]
        # A Roman-calendar margin ("16 Kal. May.") resolves to month/day only
        # here, where the year is known ("2 Kal. Mar." needs the leap test).
        if cur.get("roman") and y and not cur["month"]:
            rk, rn, rm = cur["roman"]
            md = roman_day(rk, rn, rm, y)
            if md:
                cur["month"], cur["day"] = md
        # Only a day the calendar holds: an impossible read is flagged
        # uncertain, never fabricated (`real_date` says why).
        date_iso = real_date(y, cur["month"], cur["day"])
        ref = f"{identifier} m.{cur['membrane'] or '?'}"
        if cur["page"]:
            ref += f" p.{cur['page']}"
        base = {
            "source": source, "source_ref": ref,
            "source_url": ia_details(identifier),
            "membrane": cur["membrane"], "page_number": cur["page"],
            "leaf": cur["leaf"],                    # IA scan leaf -> the page image
            "reign": cur.get("reign"),              # reign in force (multi-reign vols)
            "regnal_year": cur["regnal"], "raw_date_text": cur["raw_date"],
            "entry_date": date_iso,
            "date_confidence": "inferred" if date_iso else "uncertain",
            "year": y, "month": cur["month"], "raw_location_text": place,
            # The AD year this entry's own page prints above it, or None. It
            # dates nothing here: where the window refused it, it is what
            # `etl.regnalmisread` reads as the page's own witness.
            "page_year": cur["page_year"],
            # Every year that page prints: the page's one live set while the
            # volume is read, a sorted list once `_parse_pages` returns.
            "page_years": cur["page_years"],
            # Where the head in force prints a RANGE (`26—27 HENRY III.`),
            # its first number; `regnal_year` is the second, which is what
            # `_REGNAL_RE` reads. It dates nothing here: `etl.regnalturnover
            # --range` asks the entry's own page which of the two it is.
            "regnal_from": cur["regnal_from"],
            # The leaf whose line the head in force was read from. It dates
            # nothing here: `etl.regnalturnover --one-digit` asks
            # heads_seen.csv what that head prints on its scan.
            "regnal_leaf": cur.get("regnal_leaf"),
            # mean OCR word confidence (0-100) — the triage signal: high => trust,
            # low => send to a second pass (Kraken) or human review.
            "ocr_confidence": (round(sum(cur["confs"]) / len(cur["confs"]))
                               if cur["confs"] else None),
        }
        acts = split_acts(body) if split else [body]
        for j, act in enumerate(acts):
            ptype = classify_type(act, prev.get("type"))
            prev["type"] = ptype       # "The like …" inherits the antecedent's type
            out.append({**base, "act_index": j if split else None,
                        "primary_type": ptype,
                        "has_warranty": bool(_WARRANTY_RE.search(act)),
                        "entry_text": act})
        cur = None

    # each item is (lines, printed_page_no[, scan_leaf]); leaf is optional so this
    # stays backward-compatible with 2-tuple callers and the unit tests.
    pages = [((list(it[0]), it[1] if len(it) > 1 else None,
               it[2] if len(it) > 2 else None)) for it in pages]
    def thresholds(pages):
        # per-page split; the default reading calls it exactly as it always
        # did, so that nothing standing in for it sees another argument
        page_lines = [lines for lines, _, _ in pages]
        return (_page_thresholds(page_lines, keep_margin=True) if keep_margin
                else _page_thresholds(page_lines))

    thrs = thresholds(pages)
    if by_position:
        pages = [(_in_printed_order(lines, thr), pn, leaf)
                 for (lines, pn, leaf), thr in zip(pages, thrs)]
        # Found again on the pages as printed: `is_index_page` reads a page's
        # first two lines, so which leaves count as index -- and with them
        # the fallback split of every sparse page -- depends on the order.
        # Measured over the 138 cached volumes, splitting by the first split
        # instead changes 25 volumes: 571 entries come out only this way and
        # 582 only that (98,158 against 98,169), the split differing on
        # 6,113 of their 20,540 pages. Lines are still ORDERED by the first
        # split, as the measured design was.
        thrs = thresholds(pages)
    for page_i, (lines, given_pn, given_leaf) in enumerate(pages):
        thr = thrs[page_i]
        page_year = None
        # EVERY AD year this page's margin prints, filled as the page is read
        # and shared by every entry that begins on it, so that once the page
        # is done each of them can say whether its page printed one year or
        # two. `etl.regnalturnover --reign` refuses a page that prints two:
        # leaf 86 of CPR 1340-43 prints `1340.` `1341.` `1340.`, Tesseract set
        # the margin column ahead of the body, and all 13 acts on it came out
        # carrying `Jan. 4` and the year in force there.
        page_years = set()
        correcting = False   # an editors' `[rectius` the margin line before opened
        if is_index_page(lines):
            continue                     # the General Index is the index parser's
        pn = given_pn if given_pn is not None else _page_number(lines)
        if pn is not None:
            page_no = pn
        if given_leaf is not None:
            leaf_no = given_leaf
        # per-page reign from the UPPERCASE running head ("16 EDWARD IV"): body prose
        # cites earlier kings in mixed case ("charter of Henry III"), so keying on
        # uppercase and only moving forward in time switches a multi-reign volume
        # Edw IV -> Edw V -> Ric III while rejecting an earlier-king glyph misread.
        page_reign = _page_head_reign(lines)
        # A switch must be confirmed across pages, in EITHER direction. A page whose
        # head matches the current reign clears any tentative switch, so one misread
        # can't flip the reign; and because confirmation is SYMMETRIC (not forward-
        # only) a two-page misread flip SELF-HEALS once the correct running head
        # returns for two pages. This fixes the sticky "RICHARD II"->"III" flips that
        # a forward-only guard left stuck for the rest of the volume (mislabelling
        # 1,299 Richard II close-roll entries as Richard III dated 1484-86).
        if page_reign == cur_reign:
            pending_reign, pending_count = None, 0
        elif page_reign is not None:
            pending_count = pending_count + 1 if page_reign == pending_reign else 1
            pending_reign = page_reign
            if pending_count >= _REIGN_SWITCH_MIN:
                cur_reign, pending_reign, pending_count = page_reign, None, 0
        for li, line in enumerate(lines):
            margin, bodyw, bodyc = [], [], []
            for w in line:                       # w = (x, text[, confidence])
                x, t = w[0], w[1]
                if x is not None and x < thr:
                    margin.append(t)
                else:
                    bodyw.append(t)
                    if len(w) > 2 and w[2] is not None:
                        bodyc.append(w[2])
            mtext = _fix_months(_clean(" ".join(margin)))   # fold OCR'd month names
            if corrections and mtext:
                # a line with no margin words keeps a bracket open: read in
                # position, a line of the act's body stands between
                # `[rectius` and `June 5.]`
                mtext, correcting = without_correction(mtext, correcting)
            btext = _clean(" ".join(bodyw))
            if li == 0 and _RUNHEAD_RE.search(btext + " " + mtext):
                continue
            if btext and _RUNHEAD_RE.match(btext):
                btext = ""
            ym = _YEAR_RE.search(mtext)
            if ym:
                # Year heads run chronologically, so a head far outside the
                # sequence is a misread — UNLESS it repeats: a real jump (a new
                # letter-book, or the title page having walked the year to the
                # volume's end) re-asserts itself on the next page, a misread
                # digit does not. Same confirm-before-switch shape as the
                # reign tracker. An unconfirmed head leaves the page yearless,
                # so its entries stay honestly undated rather than misdated.
                cand = int(ym.group(1))
                page_year = cand
                page_years.add(cand)
                here = leaf_no if leaf_no is not None else page_no
                if year is None or (year - 3) <= cand <= (year + 30):
                    year = cand
                    year_leaf = here
                    pending_year = None
                elif pending_year is not None and abs(cand - pending_year) <= 3:
                    year = cand                      # confirmed jump
                    year_leaf = here
                    pending_year = None
                else:
                    pending_year = cand
            heads = mtext + " " + btext
            for m in _REGNAL_RE.finditer(heads):
                regnal = int(m.group(1))
                regnal_from = first_of_range(heads, m.start())
                regnal_leaf = leaf_no if leaf_no is not None else page_no
            mm = _MEMBRANE_RE.search(mtext + " " + btext)
            if mm:
                membrane = _clean(mm.group(1))
            dm = _MARGIN_DATE_RE.search(mtext)
            rm = None if dm else _ROMAN_DATE_RE.search(mtext)
            ib = None if (dm or rm) else (_IBID_RE.search(mtext)
                                          if prev_roman else None)
            if dm or rm or ib:                        # a new dated entry begins
                flush()
                on_page = (year_leaf is not None and
                           year_leaf == (leaf_no if leaf_no is not None
                                         else page_no))
                cur = {"raw_date": None, "month": None, "day": None,
                       "roman": None, "year": year, "regnal": regnal,
                       "regnal_from": regnal_from,
                       "regnal_leaf": regnal_leaf,
                       "year_on_page": on_page, "page_year": page_year,
                       "page_years": page_years,
                       "reign": cur_reign,       # the reign in force at this page
                       "membrane": membrane, "page": page_no, "leaf": leaf_no,
                       "place": "", "place_lines": 0, "body": [], "confs": []}
                if dm:
                    cur["raw_date"] = _clean(dm.group(0))
                    cur["month"], cur["day"] = _month_day(dm)
                    end = dm.end()
                elif rm:
                    cur["raw_date"] = _clean(rm.group(0))
                    cur["roman"] = (rm.group(2).lower()[:3],
                                    int(rm.group(1) or 1),
                                    month_number(rm.group(3)))
                    prev_roman = cur["roman"]
                    end = rm.end()
                else:                     # "Ibid." — the editors' same-date ditto
                    cur["raw_date"] = _clean(ib.group(0))
                    cur["roman"] = prev_roman
                    end = ib.end()
                rest = _clean(mtext[end:])
                if rest and not _YEAR_RE.fullmatch(rest):
                    cur["place"] += " " + rest
            elif (cur is not None and mtext and not ym and not mm
                  and cur["place_lines"] < 2):
                cur["place"] += " " + mtext           # stacked place line (the place
                cur["place_lines"] += 1               # sits directly under the date;
                                                      # later margin tokens are bleed)
            body_line = _clean_body_line(btext)
            if (body_line and len(body_line) >= 3
                    and not _RUNHEAD_RE.search(body_line) and cur is not None):
                cur["body"].append(body_line)
                cur["confs"].extend(bodyc)
    flush()
    for r in out:     # every page is read now: hand each a list JSON can hold
        r["page_years"] = sorted(r.get("page_years") or ())
    return out


# The head vocabulary lives in etl.aalt.reigns so the plain-text calendar
# parser reads the same heads as this one.
_KINGROMAN_RE = KING_ROMAN_RE
# an IPM-style running head carries no regnal year: "EDWARD I. 97"
_KINGONLY_RE = re.compile(r"\b(EDWARD|HENRY|RICHARD)\s+([IVXLl]{1,4})\b")
_ROMAN = ROMAN_ORDINALS
_REIGN_OF = REIGN_OF


def _page_head_reign(lines) -> str | None:
    """Reign code from a page's UPPERCASE running head, or None. Accepts both
    the calendar form ("16 EDWARD IV") and the year-less IPM form ("EDWARD I.")
    — uppercase only, so mixed-case prose citing earlier kings never matches."""
    for head_line in lines[:2]:
        head = " ".join((w[1] or "") for w in head_line)
        for pat, king_g, rom_g in ((_KINGROMAN_RE, 2, 3), (_KINGONLY_RE, 1, 2)):
            for hm in pat.finditer(head):
                rom = _ROMAN.get(hm.group(rom_g).lower()
                                 .replace("l", "i").strip("."))
                code = (_REIGN_OF.get((hm.group(king_g).lower(), rom))
                        if rom else None)
                if code:
                    return code
    return None


def detect_reign_pages(pages) -> str | None:
    """The volume's dominant reign, read from its UPPERCASE running heads — the
    reliable seed for `_parse_pages` when IA's (Google-rehost) metadata can't be
    trusted, so a whole batch can be OCR'd with reign='auto'. The king is almost
    always read correctly; only the roman numeral scatters ("II"->"I"/"IIl"), so the
    MODE reign is robust while "earliest seen" is not (repeated II->I misreads would
    pick Edward I). Per-page detection then advances through any later reigns. `pages`
    is a list as _parse_pages consumes (each a list of lines, or a (lines, ...) tuple)."""
    counts: collections.Counter = collections.Counter()
    for page in pages:
        lines = page[0] if isinstance(page, tuple) else page
        code = _page_head_reign(lines)
        if code:
            counts[code] += 1
    return counts.most_common(1)[0][0] if counts else None


# ---------- Inquisitions Post Mortem: a different printed layout ----------
# The IPM calendars have no marginal date/place column. Each record is a
# NUMBERED heading at the far left of the text block ("154. John de
# Maundeville"), dated by its first writ line ("Writ, 10 Nov. 8 Edw. I."),
# organized under county subheads ("Norfolk. Inq. …"), and closed by an
# archival file reference ("C. Edw. I. File 11. (18.)") — which is the record's
# citation, stored where the calendar layouts store the membrane.

# "154. John de Maundeville". A record heading names a PERSON, so the number
# must be followed by a capital. A lower-case word after it is the tail of a
# money sum or a rent broken across a line ("45. rent yearly, for all
# service,"), and admitting those cost far more than the phantom records
# themselves: one at the front of a volume set the running record number to 45
# and the sequence guard below then rejected the next FORTY-ONE real headings
# as out of order, merging all of them into the record above.
_IPM_HEAD_RE = re.compile(r"^(\d{1,4})\.\s+[A-Z]")
# "…, 11 Feb. 1 Edw. I.": day, month, regnal year and the king the date
# itself names. The king is CAPTURED, not merely required: computing the year
# against the running head instead put "15 June, 19 Edward IV" in 1504 under
# Henry VII, twenty-five years out (see reigns.reign_named). A supplied date
# closes its editorial bracket right after the month ("[20 October], 13 Henry
# VII"), so one is allowed THERE and nowhere else: a bracket standing in front
# of the regnal number is not punctuation, it is a misread digit ("8 February,
# ] 8 Edward II" for 18 Edward II), and reading past it dates the record ten
# years early.
_IPM_DATE_RE = re.compile(
    rf"\b(\d{{1,2}})\s+({MONTH_ALT})\b\]?[.,;'\s]*"
    rf"(\d{{1,2}})\s+{KING_NAMED}\b", re.I)
_IPM_FILE_RE = re.compile(r"\b(?:[CE]\.\s+)?[A-Za-z. ]{0,16}File\s+\d+[^A-Za-z]*$")
# A dating clause that runs off the end of its printed line, and the regnal
# year that finishes it on the next one: "…, 30 Oct." + "33 Henry III." The
# only line the clause is allowed to reach past its own paragraph, and only to
# complete a date it has already begun.
_IPM_DANGLING_RE = re.compile(rf"\b\d{{1,2}}\s+({MONTH_ALT})\b[.,]?\s*$", re.I)
_IPM_REGNAL_HEAD_RE = re.compile(rf"^[^A-Za-z0-9]*\d{{1,2}}\s+{KING_NAMED}\b", re.I)
# A new paragraph is set this far in from its neighbours, as a share of the
# printed text width, measured at 5% (105px of a 2,050px block) in both
# printing styles the series uses, so half of it separates them cleanly.
_IPM_INDENT_SHARE = 0.025
# A record heading sits AT the text block's left edge; a line further in than
# this share of the width is inside a paragraph, so a number opening it
# ("45. rent yearly, for all service,") is a rent, not a record.
_IPM_HEAD_SHARE = 0.02


def _ipm_geometry(pages):
    """((left edge, text width) per page, and whether the volume is set with a
    HANGING indent).

    The left edge and width are per page, not per volume, for the reason
    `_page_thresholds` gives: these scans drift sideways and change scale
    between sections. One IPM volume's text block starts at x=62 on one leaf
    and x=225 on the next, and a single volume-wide left edge therefore missed
    579 of its 971 record headings, which does not merely lose those records:
    it MERGES each into the record above and hands the merged body a date
    belonging to neither. The left edge is a low percentile of the page's own
    line starts (the justified block's edge, immune to the odd line that juts
    left) and the width is that page's own, so both survive the change of scale.

    The indent is a property of the printing, so it is decided once for the
    volume. The series is set both ways and it matters which: the Henry VII
    volumes indent a paragraph's FIRST line, so a line stepping in begins the
    narrative, while the Henry III and Edward I volumes indent its
    CONTINUATIONS, so a line stepping in is still the writ clause. The test is
    where the bulk of the lines sit: with a hanging indent most lines are
    continuations, so the commonest line start is well inside the left edge."""
    lefts, widths, insets = [], [], []
    for lines in pages:
        starts = sorted(min(w[0] for w in ln if w[0] is not None)
                        for ln in lines if any(w[0] is not None for w in ln))
        ends = sorted(max(w[0] for w in ln if w[0] is not None)
                      for ln in lines if any(w[0] is not None for w in ln))
        if len(starts) < 8:
            lefts.append(None)
            widths.append(None)
            continue
        left = starts[len(starts) // 10]
        width = max(200, ends[int(len(ends) * 0.9)] - left)
        lefts.append(left)
        widths.append(width)
        mode = collections.Counter(x // 25 for x in starts).most_common(1)[0][0] * 25
        insets.append((mode - left) / width)
    solid_l = sorted(v for v in lefts if v is not None)
    solid_w = sorted(v for v in widths if v is not None)
    med_l = solid_l[len(solid_l) // 2] if solid_l else 60
    med_w = solid_w[len(solid_w) // 2] if solid_w else 2000
    insets.sort()
    hanging = bool(insets) and insets[len(insets) // 2] > _IPM_INDENT_SHARE
    return ([(l if l is not None else med_l, w if w is not None else med_w)
             for l, w in zip(lefts, widths)], hanging)


def _ipm_page_number(lines) -> int | None:
    """The printed page number from an IPM running head.

    Its head is not the calendars' ("CALENDAR OF PATENT ROLLS") but the king
    and the page: "EDWARD I. 13", "338 INQUISITIONS.", "ADDENDA TO VOL. I.
    347", so `_page_number` never matched it, and instead matched a FOOTNOTE
    ("See Calendar of Close Rolls, 1272-1279, p. 67.") whose "Calendar" its
    pattern does recognise. Records then cited page 67 from leaf 385 and every
    leaf after it until the next stray footnote. Read the head instead: the
    number is the first or last word of a short capitalised first line."""
    def read(lns):
        words = [(w[1] or "").strip() for ln in lns for w in ln if (w[1] or "").strip()]
        if not (1 < len(words) <= 9):
            return None
        letters = "".join(c for w in words for c in w if c.isalpha())
        if not letters or sum(c.isupper() for c in letters) < len(letters) * 0.6:
            return None                   # a head is set in capitals; prose is not
        for w in (words[0], words[-1]):
            m = re.fullmatch(r"(\d{1,4})\.?", w)
            if m:
                return int(m.group(1))
        return None

    if not lines or not lines[0]:
        return None
    got = read(lines[:1])
    if got is not None:
        return got
    # Some scans read the head as TWO lines with the figure alone on one of
    # them ("290" / "CALENDAR OF INQUISITIONS."). Joining them is safe on that
    # signature and only there, because joining a real head to the first line of the
    # BODY would drag prose into the test. Eight of these volumes read four
    # page numbers between them until this was allowed for.
    if len(lines) > 1 and any(
            ln and len(ln) == 1 and re.fullmatch(r"\d{1,4}\.?", (ln[0][1] or "").strip())
            for ln in lines[:2]):
        return read(lines[:2])
    return None


def _ipm_date(clause: str, page_reign: str | None):
    """(reign, regnal year, month, day, raw text) for a record's dating clause,
    or Nones. The reign is the one the DATE names, falling back to the page's
    running head only for a date that names no legible king of another house.

    A record's own writ belongs to the proceedings the volume is printing, so a
    king more than one accession from the page's is not a reading of the date:
    "inquisition 30 January, 18 Henry III" is printed in the Henry VII volume,
    verified against the scan, and is a slip of the calendar's own editors. The
    raw text is kept and the entry stays undated: the reader can see the words,
    and the corpus does not gain a Henry VII inquisition dated 1234."""
    m = _IPM_DATE_RE.search(clause)
    if not m:
        return None, None, None, None, None
    raw = _clean(m.group(0))
    reign = reign_named(m.group(4), m.group(5), page_reign)
    if not reign or (page_reign and not reign_adjacent(reign, page_reign)):
        return None, None, None, None, raw
    return (reign, int(m.group(3)), month_number(m.group(2)), int(m.group(1)), raw)


def _parse_pages_ipm(pages, identifier: str, reign: str, source: str = "ia"):
    """IPM twin of `_parse_pages`: numbered headings start records instead of
    marginal dates; the writ date (never guessed) dates them; no issuing place
    is claimed. Yields the same record shape, so OCR drivers and ingest are
    untouched."""
    out = []
    cur = None
    page_no = leaf_no = raw_pn = None
    last_num = None            # record numbers ascend; a wild number is a misread
    cur_reign = reign
    pending_reign = None
    pending_count = 0

    pages = [((list(it[0]), it[1] if len(it) > 1 else None,
               it[2] if len(it) > 2 else None)) for it in pages]
    geom, hanging = _ipm_geometry([ls for ls, _pn, _lf in pages])

    def flush():
        nonlocal cur
        if not cur:
            return
        body = _clean(_join_body(cur["body"]))
        if len(body) < 25:
            cur = None
            return
        # The date is read from the record's DATING CLAUSE, the heading line
        # and the rest of its own paragraph, and nowhere else. A Henry VII
        # record recites the titles behind the land it describes ("he died 4
        # July, 3 Richard III", "by charter dated 3 September, 21 Edward IV"),
        # and those are dates in the record, not dates OF it. Taking the first
        # one in the whole body dated an inquisition of 1503 to 1482.
        reign, regnal, month, day, raw_date = _ipm_date(
            _clean(_join_body(cur["clause"])), cur["reign"])
        date_iso = year = None
        if reign:
            # The IPM writ prints its DAY, so the exact rule applies: a regnal
            # year turns over on the accession anniversary, and the month-only
            # rule puts the whole of that month in the earlier year. "Writ, 10
            # Nov. 8 Edw. I." is 1280, not 1279: Edward acceded on 20 November.
            year = reign_year_exact(reign, regnal, month, day)
            # jdate, not datetime.date: these are JULIAN dates, and 1300-02-29
            # is a day the Julian calendar holds. An impossible day (the small
            # italic figures are the OCR's weakest cell) stays undated.
            if year and month and jdate.is_valid(year, month, day):
                date_iso = jdate.iso(year, month, day)
            else:
                year = None
        ref = f"{identifier} no.{cur['num']}"
        if cur["page"]:
            ref += f" p.{cur['page']}"
        fm = _IPM_FILE_RE.search(body[-220:])
        out.append({
            "source": source, "source_ref": ref,
            "source_url": ia_details(identifier),
            "membrane": _clean(fm.group(0)) if fm else None,
            "page_number": cur["page"], "leaf": cur["leaf"],
            # the reign the DATE was computed under when a date came of it (a
            # volume can print a date of an earlier king), else the page's own
            # running head. A reign that produced no date is not evidence.
            "reign": reign if date_iso else cur["reign"], "regnal_year": regnal,
            "raw_date_text": raw_date, "entry_date": date_iso,
            "date_confidence": "inferred" if date_iso else "uncertain",
            "year": year, "month": month, "raw_location_text": None,
            "ocr_confidence": (round(sum(cur["confs"]) / len(cur["confs"]))
                               if cur["confs"] else None),
            "act_index": None, "primary_type": "inquisition",
            "has_warranty": False, "entry_text": body,
        })
        cur = None

    for page_i, (lines, given_pn, given_leaf) in enumerate(pages):
        if is_index_page(lines):
            continue
        left, width = geom[page_i]
        band = left + int(width * _IPM_HEAD_SHARE)
        indent = max(8, int(width * _IPM_INDENT_SHARE))
        pn = given_pn if given_pn is not None else _ipm_page_number(lines)
        # Printed page numbers only go up. A head read as "805" between 303 and
        # 307 is the small figure misread, and taking it would put that page
        # number on every record until the next legible head. But a guard that
        # only ever looks forward is worse than none: one misread HIGH number
        # rejects every real page below it for the rest of the volume, which is
        # how 500 records of one volume came to cite page 130. So a second,
        # lower head that simply continues from the first is believed instead:
        # two leaves running agree, and one stray does not.
        if pn is not None and (page_no is None or page_no <= pn <= page_no + 12
                               or pn == (raw_pn or 0) + 1):
            page_no = pn
        raw_pn = pn if pn is not None else raw_pn
        if given_leaf is not None:
            leaf_no = given_leaf
        page_reign = _page_head_reign(lines)
        if page_reign == cur_reign:
            pending_reign, pending_count = None, 0
        elif page_reign is not None:
            pending_count = pending_count + 1 if page_reign == pending_reign else 1
            pending_reign = page_reign
            if pending_count >= _REIGN_SWITCH_MIN:
                cur_reign, pending_reign, pending_count = page_reign, None, 0
        for li, line in enumerate(lines):
            xs = [w[0] for w in line if w[0] is not None]
            text = _clean(" ".join(w[1] for w in line))
            if not text or (li == 0 and _page_head_reign([line])):
                continue                             # running head
            confs = [w[2] for w in line if len(w) > 2 and w[2] is not None]
            hm = _IPM_HEAD_RE.match(text)
            # The printed numbers ascend 1, 2, 3…: a candidate far outside the
            # running sequence is an OCR misread (a garbled heading digit or a
            # money sum) — its lines stay with the current record rather than
            # opening a phantom one.
            in_seq = (hm is not None and
                      (last_num is None
                       or last_num - 2 <= int(hm.group(1)) <= last_num + 80))
            if hm and in_seq and xs and min(xs) <= band:
                flush()
                last_num = int(hm.group(1))
                cur = {"num": last_num, "reign": cur_reign,
                       "page": page_no, "leaf": leaf_no, "body": [text],
                       "clause": [text], "clause_x": min(xs), "open": True,
                       "stops": int(text.rstrip().endswith(".")),
                       "lines": 0,                      # 6 lines is a runaway
                       "confs": list(confs)}            # guard, never the rule
            elif cur is not None and len(text) >= 3:
                cur["body"].append(text)
                cur["confs"].extend(confs)
                # The dating clause is the heading line and the dating sentence
                # under it, and it closes on whichever of two things comes
                # first.
                #
                # SENTENCES. The record prints two sentences before its
                # narrative: the name, and the writ/inquisition clause. Each
                # ends a printed line with a full point, so two line-final
                # points close the clause. This is the load-bearing rule
                # because it holds across the three ways the series is set.
                #
                # GEOMETRY, for the clause that ends in a comma instead (OCR
                # loses the point, and "13 Henry VII," then runs on into the
                # will that follows). Which step means "new block" depends on
                # how the volume is set, so it is asked of the volume: under a
                # hanging indent the clause's continuations step IN and the
                # next block steps back OUT; under a first-line indent the
                # clause sits at the heading's level and the next block steps
                # in. The clause's own first line is always taken, wherever it
                # is set, and the level is judged from THAT line.
                if cur["open"]:
                    if cur["lines"] == 0:
                        broke = False                    # the clause's own line
                    elif hanging:
                        broke = bool(xs) and min(xs) < cur["clause_x"] - indent
                    else:
                        broke = bool(xs) and min(xs) > cur["clause_x"] + indent
                    if cur["stops"] < 2 and not broke and cur["lines"] < 6:
                        cur["clause"].append(text)
                        if cur["lines"] == 0 and xs:
                            cur["clause_x"] = min(xs)
                        cur["lines"] += 1
                        cur["stops"] += text.rstrip().endswith(".")
                    else:
                        # …with one exception, and only one: a clause whose
                        # last printed line breaks mid-date ("…, 30 Oct.")
                        # takes the regnal year that finishes it off the line
                        # below ("33 Henry III."). It can complete a date it
                        # has already begun; it can never start one.
                        if (_IPM_DANGLING_RE.search(" ".join(cur["clause"]))
                                and _IPM_REGNAL_HEAD_RE.match(text)):
                            cur["clause"].append(text)
                        cur["open"] = False
    flush()
    return out


def _djvu_pages(xml_path: str):
    """Pages of (x1, text) words from IA's ABBYY DjVu XML.

    The leaf number is the OBJECT's position PLUS ONE, because that is the leaf
    the Archive serves it as. Its OBJECTs are the DjVu pages, numbered from 1
    (`usemap="…_0001.djvu"`), while `page/leafN` and the item's page_numbers.json
    count from a leaf 0 the DjVu derivation does not carry. Measured both ways
    and on both layouts: the printed page numbers on OBJECT i match the
    Archive's own for leaf i+1 on four Inquisitions volumes (95-99% of the
    heads either reader could read), and fetching the images confirms it: the
    record the parser puts on OBJECT 413 of calendarofinquis02grea is printed
    on page/leaf414, and OBJECT 200 of calendarofpatent06grea is page/leaf201.
    Emitting the OBJECT's own index sent every facsimile link one leaf back."""
    ctx = ET.iterparse(xml_path, events=("end",))
    leaf = 1
    for _ev, el in ctx:
        if el.tag != "OBJECT":
            continue
        yield ([[(_djvu_x1(w), w.text or "") for w in ln.findall("WORD")]
                for ln in el.iter("LINE")], None, leaf)   # page no. from running head
        leaf += 1
        el.clear()


def parse_djvu(xml_path: str, identifier: str, reign: str = "edw3",
               split: bool = False, layout: str = "calendar"):
    """Structured entries from a volume's DjVu XML (IA's ABBYY OCR).

    `layout` picks the printed shape: "calendar" (a marginal date/place column)
    or "ipm" (numbered record headings, no margin). The IPM reader used to be
    reachable only by re-OCRing every page image with Tesseract, which is hours
    of CPU per volume; it reads IA's own coordinate layer just as well, and
    that is a download."""
    pages = list(_djvu_pages(xml_path))
    if reign == "auto":                      # the running heads, not IA metadata
        reign = detect_reign_pages(pages) or "edw3"
    if layout == "ipm":
        return _parse_pages_ipm(pages, identifier, reign, source="ia")
    return _parse_pages(pages, identifier, reign, split, source="ia")


def parse_file(path: str, identifier: str | None = None, reign: str = "edw3",
               split: bool = False, layout: str = "calendar"):
    identifier = identifier or os.path.splitext(os.path.basename(path))[0].replace(
        "_djvu", "")
    return parse_djvu(path, identifier, reign=reign, split=split, layout=layout)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.parse_djvu", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xml")
    ap.add_argument("--reign", default="edw3")
    ap.add_argument("--layout", default="calendar", choices=("calendar", "ipm"))
    ap.add_argument("--split", action="store_true")
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    if not os.path.exists(args.xml):
        print(f"not found: {args.xml}", file=sys.stderr)
        return 2
    recs = parse_file(args.xml, reign=args.reign, split=args.split,
                      layout=args.layout)
    dated = sum(1 for r in recs if r["entry_date"])
    placed = sum(1 for r in recs if r["raw_location_text"])
    print(f"{os.path.basename(args.xml)}: {len(recs)} entries, "
          f"{dated} dated ({100*dated//max(1,len(recs))}%), "
          f"{placed} with a place ({100*placed//max(1,len(recs))}%)", file=sys.stderr)
    for r in recs[:args.sample]:
        print(json.dumps({k: r[k] for k in ("raw_date_text", "entry_date",
              "raw_location_text", "membrane", "primary_type", "entry_text")},
              ensure_ascii=False)[:320], file=sys.stderr)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"wrote {len(recs)} -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
