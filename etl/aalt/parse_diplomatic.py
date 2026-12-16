"""Read the Record Commission editions, where the clerk's own abbreviations survive.

There is a third edition of these rolls and it is not a calendar and not the
Latin the Public Record Office printed either. Between 1833 and 1844 the Record
Commission had Thomas Duffus Hardy set the earliest rolls in type as a
DIPLOMATIC transcription: not the clerk's Latin expanded into words, but the
membrane itself, every suspension and contraction kept, so that

    Teste me ipso apud Westmonasterium, xxix die Octobris,
    anno regni nostri nono

is printed as

    T. me ipo apud Westih. xxix. die Octobz , anno f. ii. ix*.

and a charter's date as

    Dat p man® S. Wetin archid 'l J. de Gray archid Gloc ap
    Porecestr , xxvij. die Ap't / anno regni nfi primo.

Both existing readers are blind to that. etl.aalt.parse_calendar wants a date in
the margin, which these volumes have not got. etl.aalt.parse_latin wants the
word "Teste" (these print "T."), a month spelled out (these print "Octobz",
"Ap't", "De&"), and the phrase "anno regni nostri" (these print "anno f. ii.").
Between them they took 86 writs out of Rotuli Chartarum and 230 out of Rotuli
Litterarum Clausarum I, against 1,512 and 7,587 dating clauses actually printed
in them; and because neither reader knows King John, whose rolls these mostly
are, every date they did produce fell outside the years the volume says on its
own title page. Rotuli Chartarum is "AB ANNO MCXCIX. AD ANNUM MCCXVI." and came
back dated 1217-1227: 29 dates, 29 of them wrong.

So this reads the edition as it is, and refuses rather than guesses:

  * the volume's OWN PRINTED RANGE is the gate. Hardy set it on the title page
    in Roman numerals and repeated the year at the head of nearly every page
    ("A.D. 1225.]"). Both are read; a date outside the range is not a date, and
    is dropped. That is the check that catches a misread regnal number, a
    misread reign, and a misread day, all at once, without knowing which.

  * the MONTH is resolved by walking the token against the Latin month names
    letter by letter and accepting only when one month is left. "De&" is
    December because no other month begins "de"; "Ap't" is April because none
    but Aprilis begins "ap"; "Jut" and "Jui" are refused, because Junii and
    Julii both begin "ju" and the letter that would separate them did not
    survive the scan. Nothing is guessed from context.

  * KING JOHN's regnal years are computed, not tabulated. He was crowned on
    Ascension Day and his years ran Ascension to Ascension, so the boundary
    moves five weeks across May; etl.aalt.reigns.reign_year_exact walks it with
    the computus this project already has.

    python3 -m etl.aalt.parse_diplomatic data/aalt/texts/*/rotuli*.txt
"""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import json
import os
import re
import sys

from etl import jdate
from etl.aalt import reigns
from etl.aalt.parse_latin import MONTHS, ORDINALS, roman
from etl.urls import ia_details

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MONTH_CSV = os.path.join(ROOT, "data", "aalt", "diplomatic_months.csv")
MONTH_COLS = ["token", "count", "month", "verdict", "matched_letters",
              "candidates", "example", "status", "decided_by", "note"]

# ---------------------------------------------------------------------------
# the volume's own statement of what it covers

# The title page, in Roman numerals: "AB ANNO MCCIV. AD ANNUM MCCXXIV." One
# scan reads the second as MCEXXIV, so the numerals are taken as candidates and
# checked against the running heads rather than trusted on their own.
TITLE_RANGE_RE = re.compile(
    r"\bAB\s+ANNO\s*[’'`]?\s*([MDCLXVIE]{2,12})\W{1,8}?AD\s+ANNUM\s+([MDCLXVIE]{2,12})",
    re.I)
# The head of nearly every page: "A.D. 1225.]", and where a page carries the
# turn of the year, "A.D. 1216-17.]" or "A.D. 1205-6.]".
AD_HEAD_RE = re.compile(r"\bA\.?\s?D\.?\s?(1[0-9]{3})(?:\s?[-–—]\s?(\d{1,4}))?")
# "Memb. 20." — the membrane, which is how these rolls are cited.
MEMBRANE_RE = re.compile(r"\bMem[bh]\w*\.?\s*(\d{1,3})\b")

# ---------------------------------------------------------------------------
# where the roll stops and the editor starts

# A running head: a short line of capitals, alone, which is what these volumes
# print at the top of every page. Hardy set each of the three parts of a volume
# under its own: the introduction under "INTRODUCTION." or "PREFACE.", the roll
# itself under the book's own title ("ROTULI CHARTARUM."), the indexes under
# "INDEX." or "INDEX NOMINUM.".
_HEAD_RE = re.compile(r"(?m)^[ \t]*([A-Z][A-Z \t.'’,\-]{3,60})[ \t]*$")
# The editor's own matter, in front of the roll: an essay ON the rolls, which
# QUOTES writs, dating clauses and all. Those quotations are the whole problem
# this span exists to solve — see `body_span`. The word is SEARCHED for rather
# than anchored, because Rotuli Litterarum Clausarum I heads its own with
# "GENERAL INTRODUCTION." and an anchored pattern read straight past it, leaving
# 173,868 characters of Hardy's essay as that volume's first entry.
# "ILLUSTRATIONS" is Hardy's "Illustrations of the Introduction", the appendix
# of specimen writs he prints to demonstrate the hands — front matter that
# quotes more dating clauses per page than the roll itself does.
_FRONT_HEAD_RE = re.compile(
    r"(?i)\b(INTRODUCTION|PREFACE|CONTENTS|ADVERTISEMENT|ILLUSTRATIONS)\b")
# The back matter: the indexes, each running its own head down its own pages.
# "INDE X." and "INDEX. NOMINUM." are the scanner's own damage to the same two
# words and are read as the head they are.
_BACK_HEAD_RE = re.compile(r"(?i)^(INDE\s?X|GENERAL\s+INDEX)\b")
# How many pages a head must run before it is taken as a running head and not a
# line of capitals the scanner happened to leave alone. Measured over the eight
# Record Commission volumes here: a real section head survives on 3 pages at the
# least (`GENERAL INTRODUCTION.` in the Bombay scan of Rotuli Litterarum
# Clausarum I, 3; `ILLUSTRATIONS`, 5; `INDEX NOMINUM.` in the same volume, 68)
# while the title page's own one-off lines appear once or twice — "INTRODUCTION."
# is printed twice on the title leaf of the Excerpta volumes, 2,074 characters
# in, and at a threshold of 2 the roll was declared to start there, 65,000
# characters before it does. So 3, which is the lowest value no title leaf in
# these volumes reaches.
MIN_RUNNING_HEADS = 3
# How far past the introduction's last head the roll's own head may sit before
# the gap stops being the last page of the introduction and starts being the
# roll itself. A page of these volumes runs about 3,500 characters (Rotuli
# Chartarum: 630 pages of roll over 2.2M characters), and the two volumes that
# print both heads put the roll's first head 9,105 and 13,489 characters past
# the introduction's last one — under four pages, which is the introduction's
# own last leaf plus the half-title in front of the roll. Rotuli de Oblatis
# prints its first "ROTULI DE FINIBUS." head 321,519 characters in, because
# that head belongs to the volume's SECOND half and the first half is headed by
# county; advancing to it would throw away 321,519 characters of real roll. So
# this refuses the advance rather than making it, and the cost of refusing is a
# page of preface at the head of the first entry, not a lost writ.
HEAD_ADVANCE_LIMIT = 20000


def body_span(text: str) -> tuple[int, int]:
    """(start, end): where this volume's ROLL sits in its raw text.

    A Record Commission volume is three books bound as one, and only the middle
    one is the roll. In front stands the editor's introduction; behind it stand
    his indexes. Neither is an enrolment and neither may be served as one.

    Nothing in this module knew that, and the cost was exact. `parse_text` cuts
    a writ at its dating clause and starts the next one where the last one
    ended, which means the FIRST writ of a volume began at character zero — so
    Rotuli Chartarum's first entry was the Google scanning notice, the title
    page ("ROTULI CHARTARUM ... AB ANNO MCXCIX. AD ANNUM MCCXVI. PRINTED BY
    COMMAND OF HIS MAJESTY KING WILLIAM IV"), the dedication and thirty-two
    pages of Hardy's introduction, 35,648 characters of it, served to readers as
    a charter of 21 January 1199.

    It was not even a charter of that date. The clause that ended it is inside a
    FOOTNOTE, where Hardy quotes a writ of the Close Rolls to show how charters
    came to be renewed, and the writ says so itself: "anno regni nostri
    undecimo ... Rot. Claus. 11 Hen. III." — 1227, a different roll in a
    different reign. The year came out as 1199 because the reader gates a date
    on the volume's printed range (1199-1216) and no other year fitted. Five
    entries of that volume were front matter, 190,792 characters between them.

    The boundary is the volumes' own running heads, which is how a reader of the
    printed page knows the same thing: the introduction is headed INTRODUCTION
    and the indexes are headed INDEX, on every one of their own pages. The body
    starts after the LAST front head and stops at the FIRST back head. A head
    must run `MIN_RUNNING_HEADS` pages to count.

    Both edges fall back to the whole text when the head is not there, the way
    `etl.aalt.parse_papal.calendar_span` and `etl.aalt.parse_escheat.calendar_end`
    do: a volume whose front matter this cannot locate is read whole rather than
    refused. Three of the eight volumes here print no front head at all (their
    prefaces are set under the book's own title) and are unchanged by this."""
    heads: dict = {}
    for m in _HEAD_RE.finditer(text):
        heads.setdefault(" ".join(m.group(1).split()), []).append(m.start())
    runs = [(h, ps) for h, ps in heads.items() if len(ps) >= MIN_RUNNING_HEADS]
    back = [h for h, _ps in runs if _BACK_HEAD_RE.search(h)]
    front = [(h, ps) for h, ps in runs
             if _FRONT_HEAD_RE.search(h) and h not in back]
    start = max((ps[-1] for _h, ps in front), default=0)
    end = min((ps[0] for h, ps in runs if h in back), default=len(text))
    if start:
        # The last front head sits at the top of the introduction's LAST page,
        # so the page under it is still the editor's. The roll's own head is the
        # one printed most often in the volume — "ROTULI CHARTARUM." 188 times,
        # "ROTULI LITTERARUM CLAUSARUM." 287 — and its first appearance at or
        # after the introduction ends is where the roll starts. Derived, not
        # typed: no volume's title is written down here, only the fact that the
        # roll is the longest of the three parts and so prints its head the most.
        inside = [(h, [p for p in ps if start <= p < end]) for h, ps in runs
                  if h not in back and not _FRONT_HEAD_RE.search(h)]
        inside = [(h, ps) for h, ps in inside if len(ps) >= MIN_RUNNING_HEADS]
        if inside:
            first = max(inside, key=lambda kv: len(kv[1]))[1][0]
            if first - start <= HEAD_ADVANCE_LIMIT:
                start = first
    return (start, end) if end > start else (start, len(text))


def title_range(text: str) -> tuple[int | None, int | None]:
    """(first year, last year) as the title page states them, either may be None.

    Roman numerals the scanner mangled come back None rather than wrong: `roman`
    refuses a string holding a letter that is not a numeral, which is what saves
    MCEXXIV from being read as anything at all."""
    m = TITLE_RANGE_RE.search(text)
    if not m:
        return None, None
    return roman(m.group(1)), roman(m.group(2))


def head_years(text: str) -> list[tuple[int, int, int]]:
    """(position, first year, last year) for every "A.D." printed at a page head.

    A page whose entries run over the turn of the year is headed with both
    ("A.D. 1216-17.", "A.D. 1205-6."), and the second is printed short. It is
    read as the smallest year above the first that ends in those digits, so
    1205-6 is 1205-1206 and 1212-13 is 1212-1213 without either being typed."""
    out = []
    for m in AD_HEAD_RE.finditer(text):
        lo = int(m.group(1))
        hi = lo
        if m.group(2):
            tail, step = int(m.group(2)), 10 ** len(m.group(2))
            hi = lo - lo % step + tail
            while hi <= lo:
                hi += step
        out.append((m.start(), lo, hi if hi - lo <= 1 else lo))
    return out


def _years_seen(heads: list) -> collections.Counter:
    """{year: heads printing it}; a turn-of-the-year head counts for both."""
    seen: collections.Counter = collections.Counter()
    for _pos, lo, hi in heads:
        seen[lo] += 1
        if hi != lo:
            seen[hi] += 1
    return seen


def longest_run(heads: list) -> tuple[int | None, int | None]:
    """The longest unbroken run of years the page heads print.

    The heads are the strongest statement a volume makes about itself, and they
    are also where the scanner does its cheapest damage: a 2 read as a 9 turns
    1224 into 1924. Those misreads scatter (1904, 1921, 1993, 1294) while the
    real years form a solid block, so the block is found by asking which run of
    CONSECUTIVE years holds the most heads. In Rotuli Litterarum Clausarum I
    that is 1212-1224 with 198 heads; its title page states the rest."""
    if not heads:
        return None, None
    seen = _years_seen(heads)
    best, best_n = None, 0
    for lo in sorted(seen):
        n, hi = 0, lo
        while hi in seen:               # the run of consecutive years from lo
            n += seen[hi]
            hi += 1
        if n > best_n:
            best, best_n = (lo, hi - 1), n
    return best if best else (None, None)


# How many years of wanting rolls the range may bridge. A book prints its rolls
# in order and some are lost: Excerpta e Rotulis Finium vol. 1 has none for
# Henry III's 21st and 22nd years (its page heads skip 1237, and the editors
# say "Desunt Rotuli Finium ... 21°. et 22°."), Rotuli de Oblatis et Finibus
# none for 1209 to 1212, Rotuli Litterarum Clausarum I none for 1209 to 1211.
# The longest is 4 years. A run of misread years lands far from its block (a 2
# read as a 9 in the hundreds is 700 years off; the nearest such run to a real
# block in the seven diplomatic volumes is 1282-1283 in vol. 1, 35 years past
# 1246).
MAX_WANTING_YEARS = 5
# How many heads a block beyond the gap must hold to be the book's years and
# not its misreads. Within MAX_WANTING_YEARS of a range in the seven
# diplomatic volumes a cluster of misread heads holds at most 2 (1248 beside
# Excerpta's 1246 in its second scan, 1221 beside Clausarum II's 1224); the
# smallest real block a gap separates holds 46 (Clausarum I's 1204 to 1208).
# Rotuli Chartarum prints 13 heads in all, in blocks of 3 to 5, and none is
# joined: its title page states its range.
MIN_BRIDGED_HEADS = 10


def _blocks(seen: collections.Counter) -> list[tuple[int, int, int]]:
    """[(first year, last year, heads)] for every run of consecutive years."""
    out, years = [], sorted(seen)
    i = 0
    while i < len(years):
        j = i
        while j + 1 < len(years) and years[j + 1] == years[j] + 1:
            j += 1
        out.append((years[i], years[j], sum(seen[y] for y in years[i:j + 1])))
        i = j + 1
    return out


def head_range(heads: list) -> tuple[int | None, int | None]:
    """The span the page heads agree on: the longest unbroken run of years, and
    any block of years beyond a gap of wanting rolls.

    A volume's rolls are not all extant, and where some are lost its heads skip
    those years: Excerpta vol. 1's heads hold every year 1216 to 1236, none of
    1237, and every year 1238 to 1246 (148 heads). Taking the longest run
    alone, the range stopped at 1236, every head after the gap was refused as a
    misread, and every writ after it was dated 1236 (489 rows). So a block
    joins the range where it lies within MAX_WANTING_YEARS of it, runs two
    years or more, and holds MIN_BRIDGED_HEADS: what misreads cannot make."""
    lo, hi = longest_run(heads)
    if lo is None:
        return lo, hi
    blocks = _blocks(_years_seen(heads))
    grew = True
    while grew:
        grew = False
        for b_lo, b_hi, n in blocks:
            if b_lo <= hi and b_hi >= lo:
                continue                         # inside the range already
            gap = b_lo - hi - 1 if b_lo > hi else lo - b_hi - 1
            if gap <= MAX_WANTING_YEARS and b_hi > b_lo \
                    and n >= MIN_BRIDGED_HEADS:
                lo, hi, grew = min(lo, b_lo), max(hi, b_hi), True
    return lo, hi


def printed_range(text: str) -> tuple[int | None, int | None]:
    """The years this volume covers, on its own authority.

    Two independent statements: the title page and the page heads. Where both
    are legible they agree in every volume here, and the wider of the two is
    taken so that a head lost to the scanner cannot narrow the gate onto real
    entries. Where the title page is mangled the heads stand alone, and where
    neither survives there is no gate, no validation, and therefore no dates."""
    return _widest(title_range(text), head_range(head_years(text)))


def _widest(title: tuple, heads: tuple) -> tuple[int | None, int | None]:
    lo = min([v for v in (title[0], heads[0]) if v], default=None)
    hi = max([v for v in (title[1], heads[1]) if v], default=None)
    if lo is None or hi is None or hi < lo:
        return None, None
    return lo, hi


def heads_in_their_place(heads: list, core: tuple) -> list:
    """The heads, less any of a year only the bridge admits that is printed
    among the pages of the range before it.

    `core` is the range without the bridge (the title page and the longest run
    of heads), and a head of its years is kept wherever it stands, as it always
    was. A head of a bridged block's year belongs where that block is printed:
    after every head of the core's years if the block is later, before every
    one if it is earlier. Excerpta vol. 1 prints `1239` among 1232's pages and
    `1238` among 1233's (a 2 read as a 9, a 3 read as an 8); let in there,
    each widened its neighbours' window to two years and left 18 right writs
    with no date. A head that straddles the core's edge (`1236-7`) was never
    in the range and is not now."""
    c_lo, c_hi = core
    if c_lo is None:
        return heads
    inside = [p for p, a, b in heads if c_lo <= a and b <= c_hi]
    if not inside:
        return heads
    first, last = min(inside), max(inside)
    out = []
    for h in heads:
        pos, a, b = h
        if c_lo <= a and b <= c_hi:
            out.append(h)
        elif a > c_hi and pos > last:
            out.append(h)
        elif b < c_lo and pos < first:
            out.append(h)
    return out


# ---------------------------------------------------------------------------
# the month, resolved letter by letter against the Latin calendar

# The twelve months as the corpus already spells them, shared with the reader of
# the Public Record Office editions rather than restated. Several names map to
# one month (marcii/martii, maii/mail/mali), which is exactly what makes the
# walk below tolerant: it stops when the surviving names agree on a MONTH, not
# when one name is left.
_MONTH_NAMES = sorted(MONTHS)
# How many of the token's letters must be confirmed against a month name before
# its verdict is allowed to stand. One is not enough: "Sci" (Sancti, in a feast
# date) begins with the only letter Septembris does, and a single letter would
# make every saint's day a September.
MIN_MONTH_LETTERS = 2


def month_of(token: str) -> tuple[int | None, str, int, str]:
    """(month, verdict, letters confirmed, surviving names) for one token.

    Walk the token's letters against the month names, keeping the names that
    still agree. Accept the moment the survivors all mean the same month;
    refuse when none survive, or when the token runs out with two months still
    standing. This is the whole month vocabulary: no list of what the scanner
    does to "Octobris" is written down anywhere, because none is needed."""
    letters = re.sub(r"[^A-Za-z]", "", token or "").lower()
    if not letters:
        return None, "empty", 0, ""
    if letters in MONTHS:                    # the name itself, printed in full
        return MONTHS[letters], "exact", len(letters), letters
    alive = list(_MONTH_NAMES)
    for i, ch in enumerate(letters):
        nxt = [n for n in alive if i < len(n) and n[i] == ch]
        if not nxt:
            return (None, "contradicted", i, " ".join(alive))
        alive = nxt
        months = {MONTHS[n] for n in alive}
        if len(months) == 1 and i + 1 >= MIN_MONTH_LETTERS:
            return months.pop(), "settled", i + 1, " ".join(alive)
    months = {MONTHS[n] for n in alive}
    if len(months) == 1 and len(letters) >= MIN_MONTH_LETTERS:
        return months.pop(), "settled", len(letters), " ".join(alive)
    return None, "ambiguous", len(letters), " ".join(alive)


def load_month_decisions(path: str = MONTH_CSV) -> dict:
    """Tokens a curator has settled by hand, token -> month.

    The walk above refuses "Jut" and "Jui" and it is right to: the letter that
    tells Junii from Julii is the one the scan lost. But a curator with the page
    in front of them can settle a token for good, and this is where that verdict
    lives. Only rows a human marked `confirmed` are honoured — the derivation's
    own `proposed` rows are what it already believes."""
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("status") == "confirmed" and (r.get("month") or "").isdigit():
                out[(r.get("token") or "").strip().lower()] = int(r["month"])
    return out


# ---------------------------------------------------------------------------
# the dating clause

# "xxix. die Octobz" — a Roman day, then the month. The numeral is what keeps
# weekdays and saints' days out: "die Jovis proxima post festum" and "in die
# Sci Jacobi" carry no day numeral, so they never reach the month walk.
DATE_RE = re.compile(
    r"(?<![A-Za-z])([ivxlcdmj]{1,9})\s*[.,;:]?\s*die\s+(\S{1,14})", re.I)
# "T. ut s*." — Teste ut supra, the date of the writ before. It closes more
# writs in these volumes than a date does: 2,811 of them in Clausarum II against
# 1,517 dated clauses.
UT_SUPRA_RE = re.compile(r"(?<![A-Za-z])(?:[T'\"]{1,2}\s*[.,]\s*)?ut\s?s(?:up)?"
                         r"(?:ra|ius)?\s*[.,*^?'°®”‘]", re.I)
# "anno f. ii. ix*." / "anno regni nfi primo." / "anno r. n. xj*." — everything
# between "anno" and the end of the clause is the scanner's rendering of "regni
# nostri", and the number is the last thing in it.
ANNO_RE = re.compile(r"\banno\b([^.]{0,12}(?:\.[^.]{0,12}){0,4})", re.I)
# The regnal year is stated once and then assumed, so a clause may say only
# "anno eod." — the same year as the one before.
EODEM_RE = re.compile(r"\beod\w{0,3}\b", re.I)
# How far after the month the regnal year may sit before it stops being part of
# this clause. Writs recite OTHER years inside their text ("pacavit nob ...
# anno f. i. vij."), and reading one of those as the writ's own date is exactly
# the mistake this window prevents.
ANNO_WINDOW = 46
# A chunk shorter than this is scanner debris between two clauses, not a writ.
MIN_ENTRY_CHARS = 40
# "T. ut s*." carried this far is still the date of a writ we read; carried
# further it is the date of a writ we may have misread, and is offered as
# uncertain. Same rule, same depth, as the Public Record Office reader.
MAX_INHERIT_DEPTH = 5


# A contraction keeps letters in order and drops the ones in between, which is
# what a medieval clerk's suspension IS: "secundo" written "sc̄do", "quarto"
# written "q'rto", "primo" written "p'mo". The month walk above cannot be used
# here, because these drop letters from the middle rather than the end.
MIN_ORDINAL_LETTERS = 3


def _subsequence(short: str, long: str) -> bool:
    it = iter(long)
    return all(ch in it for ch in short)


def _ordinal(word: str) -> int | None:
    """A regnal year written as a word, however the clerk contracted it.

    "sedo" is secundo, "q'rto" quarto, "p'mo" primo: the surviving letters stand
    in order inside the full word. Two ways of shortening a word and both are on
    these pages, so both are allowed and nothing else is: a CONTRACTION cuts the
    middle and keeps the ends ("sc̄do", "q'nto"), a SUSPENSION cuts the tail
    ("prim", "quart"). That distinction is what keeps "Dei" from being read as
    "decimo" — it is neither, and reading it as a number moved a charter of 14
    John from 1212 to 1208.

    More than one expansion can still fit ("sedo" also sits inside
    "sextodecimo") and the shortest wins: a clerk contracting sextodecimo wrote
    "xvj", and a longer word needs more of itself left to be recognised."""
    s = re.sub(r"[^a-z]", "", (word or "").lower())
    if not s:
        return None
    if s in ORDINALS:                    # the word printed in full wins outright
        return ORDINALS[s]
    if len(s) < MIN_ORDINAL_LETTERS:
        return None
    fits = sorted((n for n in ORDINALS
                   if _subsequence(s, n) and (n.startswith(s) or n[-1] == s[-1])),
                  key=len)
    return ORDINALS[fits[0]] if fits else None


def regnal_in(tail: str) -> tuple[int | None, bool]:
    """(regnal year, is "eodem") from the text after "anno".

    The number is the LAST numeral in the clause, not the first: "anno r. n. x*."
    puts two abbreviations in front of it, and "'Ic. vij°." opens with a token
    whose letters are Roman numerals ("Ic") and would otherwise be read as 99."""
    if EODEM_RE.search(tail):
        return None, True
    words = re.split(r"[\s.,;:]+", tail)
    # "decimo septimo" and "septimo decimo" are both 17; a pair of ordinal words
    # is one number, and the volumes write it in both orders.
    ords = [(i, _ordinal(w)) for i, w in enumerate(words) if _ordinal(w)]
    if len(ords) >= 2 and ords[-1][0] == ords[-2][0] + 1:
        return ords[-2][1] + ords[-1][1], False
    got = None
    for w in words:
        s = re.sub(r"[^A-Za-z]", "", w)
        if not s:
            continue
        n = _ordinal(s)
        if n is None and not re.fullmatch(r"[ivxlcdmjIVXLCDMJ]+", s):
            continue                          # not a number at all, keep looking
        got = n if n is not None else roman(s)
    return got, False


# What a finished sentence may end with, shared with etl.fragments, which reads
# the same characters to decide whether an entry was cut off mid-word.
_CLOSED = ".]!?');:’\""


def _closed(text: str) -> str:
    """The writ with the full stop its own page prints after the dating clause.

    Every entry this reader emits ends AT a dating clause, because that is where
    it cuts; a writ that ends with its date is a finished writ. What the page
    prints after that date is a full stop, and what the scanner leaves is
    whatever it made of the last abbreviation mark: 3,293 entries of Rotuli
    Litterarum Clausarum I end on the asterisk it read for the mark in "T. ut
    s*.", and 646 of Rotuli Chartarum end on the "i" of a Roman ordinal.

    etl.fragments reads that last character to decide whether an entry was torn
    in half by a page break, and on this edition it was reading it wrong: 1,219
    of 1,510 entries of Rotuli Chartarum looked unfinished, so it appended the
    NEXT writ onto them and the volume came out of the pipeline as 685 rows, 298
    of which held two or more separate charters. The Public Record Office's
    Latin volumes, whose entries the same reader was not used for, lost nothing:
    0 of 3,815 looked unfinished and 0 were merged.

    So this records that the sentence ended, which is a fact about the page and
    not a guess about the words."""
    t = text.rstrip()
    return t if not t or t[-1] in _CLOSED else t + "."


class Clause:
    """One dating clause, with where it ends and what it says."""

    __slots__ = ("pos", "end", "kind", "day", "month", "regnal", "eodem",
                 "raw", "token")

    def __init__(self, pos, end, kind, day=None, month=None, regnal=None,
                 eodem=False, raw=None, token=None):
        self.pos, self.end, self.kind = pos, end, kind
        self.day, self.month, self.regnal = day, month, regnal
        self.eodem, self.raw, self.token = eodem, raw, token


def clauses(text: str, month_overrides: dict | None = None) -> list:
    """Every dating clause in the volume, in printed order.

    Both kinds: the ones that state a date, and the "T. ut s*." that repeat the
    one before. They are what closes a writ, so they are also where one writ
    ends and the next begins."""
    over = month_overrides or {}
    found = []
    for m in DATE_RE.finditer(text):
        day = roman(m.group(1))
        token = m.group(2)
        key = re.sub(r"[^A-Za-z]", "", token).lower()
        month = over.get(key)
        if month is None:
            month = month_of(token)[0]
        end = m.end()
        regnal, eodem = None, False
        am = ANNO_RE.search(text, m.end(), m.end() + ANNO_WINDOW)
        if am:
            regnal, eodem = regnal_in(am.group(1))
            end = max(end, am.end())
        found.append(Clause(m.start(), end, "dated", day, month, regnal, eodem,
                            " ".join(m.group(0).split()), token))
    for m in UT_SUPRA_RE.finditer(text):
        found.append(Clause(m.start(), m.end(), "ut supra"))
    found.sort(key=lambda c: c.pos)
    # a dated clause and an "ut supra" cannot overlap; where the regex for one
    # ran into the other, the earlier start wins and the later is dropped
    out, last_end = [], -1
    for c in found:
        if c.pos >= last_end:
            out.append(c)
            last_end = c.end
    return out


# ---------------------------------------------------------------------------
# reading a volume


def _reign_candidates(lo: int, hi: int) -> list[str]:
    """Which kings could have issued a writ inside this volume's printed range.

    Derived from the reign table rather than the volume's title: Clausarum I is
    "AB ANNO MCCIV. AD ANNUM MCCXXIV." and that alone says John and Henry III,
    without anyone having to read the title. A volume whose range names one
    reign gets one candidate and no ambiguity to resolve."""
    out = []
    for code in reigns.REIGN_ORDER:
        start = reigns.accession_year(code)
        end = reigns._end_year(code)
        if start is None or end is None:
            continue
        if start <= hi and end >= lo:
            out.append(code)
    return out


def head_windows(heads: list, positions: list) -> list:
    """The years a clause can possibly be in, from the page heads either side.

    A clause printed between a page headed A.D. 1218 and a page headed A.D. 1218
    is in 1218, and it does not matter how many pages lie between them or how
    many heads the scanner lost: the roll is chronological, so nothing between
    two heads of the same year can be in another year. That is what makes the
    heads usable when only a third of them survive the scan, and it is stronger
    than the nearest head, which can be three pages and one year stale.

    Where the heads either side differ the window is a span, and the clause's
    own regnal year has to choose within it."""
    out, i = [], 0
    for pos in positions:
        while i < len(heads) and heads[i][0] <= pos:
            i += 1
        before = heads[i - 1] if i else None
        after = heads[i] if i < len(heads) else None
        lo = before[1] if before else (after[1] if after else None)
        hi = after[2] if after else (before[2] if before else None)
        if before and after:
            lo, hi = min(before[1], after[1]), max(before[2], after[2])
        out.append((lo, hi))
    return out


def _not_across_the_gap(windows: list, heads: list, core: tuple,
                        positions: list) -> list:
    """The windows, less any that run from the core's years into a bridged
    block's: such a clause takes the window the core's heads alone give it.

    The last writs before wanting rolls stand between the core's last head and
    the first head beyond the gap, so their window spans the gap (1236 to 1238
    in Excerpta vol. 1) and, with no regnal year of their own to choose, they
    would have no date. Without the bridge no head stood after them and they
    were dated by the one before, which for -01142 to -01144 (14 to 27 October
    1236, the end of 20 Henry III's roll) is right. So they keep that, and so
    does what follows them up to the first head beyond the gap: the editors'
    note says where one roll stops, and the parser cannot read it."""
    c_lo, c_hi = core
    if c_lo is None:
        return windows
    own = head_windows([h for h in heads if c_lo <= h[1] and h[2] <= c_hi],
                       positions)
    out = []
    for (lo, hi), mine in zip(windows, own):
        crosses = lo is not None and hi is not None and (
            lo < c_lo <= hi or lo <= c_hi < hi)
        out.append(mine if crosses else (lo, hi))
    return out


def _bounds_at(pos: int, heads: list, core: tuple, span: tuple) -> tuple:
    """The years a regnal number stated at `pos` is judged possible against:
    the core's among the core's own heads, the whole bridged span beyond them.

    A misread regnal year the narrow range refused would otherwise be accepted
    on the old pages, because the bridge makes its year one the book covers,
    and carried on to the writs after it. Clausarum I read without its title
    page, measured by the review of 2026-11-28: "anno 10" on a 1212 page (10
    John is 1208, which the bridged 1204-1224 allows) was taken and carried,
    and 138 right dates of 1212 to 1221 were lost."""
    c_lo, c_hi = core
    if c_lo is None or core == span:
        return span
    inside = [p for p, a, b in heads if c_lo <= a and b <= c_hi]
    if inside and min(inside) <= pos <= max(inside):
        return core
    return span


def _possible_regnal(regnal, candidates, lo, hi) -> bool:
    """Could any king in this volume have had such a regnal year in it?

    "anno regni nostri" is the noisiest thing on the page and the scan turns it
    into numbers that are not numbers: a carried 100, a carried 501. Left alone
    such a value not only fails, it WIPES the good year it replaced and misdates
    every writ after it. The volume's own printed range says which regnal
    numbers are possible in it, so an impossible one is dropped where it is read
    and the last good year stands."""
    for code in candidates:
        y = reigns.reign_year(code, regnal, None)
        if y is not None and lo - 1 <= y <= hi:
            return True
    return False


# A clause vouches for the year of one that could be of two from within a
# quarter of a year (`etl.regnalturnover.ORDER_DAYS`, measured there).
ORDER_DAYS = 90


def _year_of(code, regnal, month, day, wlo, whi, last):
    """The year `code`'s regnal year gives a day; of two, the one the page
    heads allow, or where they allow both, the one the writ before stands by.

    John's years ran from one Ascension Day to the next, so a long one holds
    the weeks after the feast twice, and `reign_year_exact` gives the first.
    The last membrane of 16 John's close roll, 33 writs of 8 to 24 May 1215,
    came out in May 1214 so (2026-12-14, `etl.regnalturnover --ascension`).
    `last` is (reign, regnal year, (year, month, day)) of the last clause on a
    day its regnal year holds once."""
    years = [y for y in reigns.years_of_day(code, regnal, month, day)
             if wlo <= y <= whi]
    if not years:
        return reigns.reign_year_exact(code, regnal, month, day)
    if len(years) == 2 and last and last[:2] == (code, regnal):
        near = [y for y in years
                if abs(jdate.jdn(y, month, day) - jdate.jdn(*last[2]))
                <= ORDER_DAYS]
        years = near or years
    return years[0]


def _resolve(reign_pref, candidates, regnal, month, day, window, lo, hi,
             last=None):
    """(year, reign, how) for one clause, or (None, None, why not).

    Two independent statements of the year, and both must hold. The clerk's
    regnal year says which year of which king; Hardy's page heads say which
    calendar years this stretch of the book covers. A regnal year that lands
    outside the window the heads allow is a misread or a carry that has gone
    stale, and is dropped rather than written down.

    Where no regnal year survives, the heads can still settle it alone, but only
    when they bracket the clause with a single year on both sides. A window two
    years wide with nothing to choose between them is not a date."""
    wlo, whi = window
    wlo = max(wlo, lo) if wlo is not None else lo
    whi = min(whi, hi) if whi is not None else hi
    fits = []
    if regnal:
        order = ([reign_pref] if reign_pref in candidates else []) + \
                [c for c in candidates if c != reign_pref]
        for code in order:
            y = _year_of(code, regnal, month, day, wlo, whi, last)
            if y is not None and wlo <= y <= whi:
                fits.append((y, code))
    if fits:
        if len({y for y, _c in fits}) == 1:
            return fits[0][0], fits[0][1], "regnal within page heads"
        return fits[0][0], fits[0][1], "regnal, reign from page heads"
    if wlo == whi:
        # the heads either side agree, so the year is theirs whatever the
        # regnal number said
        code = reign_pref if reign_pref in candidates else None
        for c in candidates:                 # the reign that year belongs to
            if (reigns.accession_year(c) or 0) <= wlo <= (reigns._end_year(c) or 0):
                code = code if code and code == c else c
                break
        return wlo, code, "page heads agree" if not regnal else \
            "page heads agree, regnal refused"
    return None, None, ("regnal outside page heads" if regnal
                        else "page heads span more than one year")


def parse_text(text: str, identifier: str | None = None,
               reign: str = "auto") -> list[dict]:
    """Every writ a Record Commission volume holds, in printed order."""
    lo, hi = printed_range(text)
    heads = head_years(text)
    if lo is not None:
        # a head outside the printed range is a misread digit, not a year
        heads = [h for h in heads if lo <= h[1] <= hi and lo <= h[2] <= hi]
        # and one of a year beyond wanting rolls counts where its rolls are
        core = _widest(title_range(text), longest_run(head_years(text)))
        heads = heads_in_their_place(heads, core)
    else:
        core = (None, None)
    over = load_month_decisions()
    seed = reign if reign not in ("auto", None) else None
    candidates = _reign_candidates(lo, hi) if lo is not None else []
    switches = reigns.reign_switches(text, seed) if seed else [(0, seed)]

    # The roll only. `printed_range` and `head_years` above still read the whole
    # text, because the title page is front matter and is the volume's own best
    # statement of the years it covers; it is the WRITS that are bounded, so an
    # introduction's quoted dating clause can no longer end an entry and no
    # entry can begin before the roll does (`body_span`).
    body_start, body_end = body_span(text)
    cls = [c for c in clauses(text, over) if body_start <= c.pos < body_end]
    windows = head_windows(heads, [c.pos for c in cls])
    if lo is not None:
        windows = _not_across_the_gap(windows, heads, core,
                                      [c.pos for c in cls])
    out: list[dict] = []
    prev_end, sw_at = body_start, 0
    carried_regnal: int | None = None
    carried_reign = seed
    last = None                  # the last clause that can date its neighbours
    membrane: str | None = None
    depth = 0
    for c, window in zip(cls, windows):
        while sw_at < len(switches) and switches[sw_at][0] <= c.pos:
            carried_reign = switches[sw_at][1] or carried_reign
            sw_at += 1
        chunk = text[prev_end:c.end]
        prev_end = c.end
        mm = None
        for mm in MEMBRANE_RE.finditer(chunk):
            pass
        if mm:
            membrane = mm.group(1)
        if len(chunk.strip()) < MIN_ENTRY_CHARS:
            continue
        entry = {
            "entry_text": _closed(" ".join(chunk.split())),
            "entry_date": None, "raw_date_text": c.raw,
            "raw_location_text": None, "membrane": membrane,
            "reign": carried_reign, "regnal_year": None,
            "year": None, "month": None,
            "date_confidence": "uncertain",
        }
        if c.kind == "ut supra":
            # the date of the writ before, which is what the clause says
            if out and out[-1]["entry_date"]:
                depth += 1
                entry["entry_date"] = out[-1]["entry_date"]
                entry["year"] = out[-1]["year"]
                entry["month"] = out[-1]["month"]
                entry["regnal_year"] = out[-1]["regnal_year"]
                entry["reign"] = out[-1]["reign"]
                entry["raw_location_text"] = out[-1]["raw_location_text"]
                entry["date_confidence"] = ("inferred" if depth <= MAX_INHERIT_DEPTH
                                            else "uncertain")
                entry["date_carried_from"] = depth
            out.append(entry)
            continue
        depth = 0
        # the regnal year is announced and then assumed: a clause that states one
        # sets it for the writs after it, and "anno eod." says so explicitly
        stated = bool(c.regnal) and _possible_regnal(
            c.regnal, candidates, *_bounds_at(c.pos, heads, core, (lo, hi)))
        if stated:
            carried_regnal = c.regnal
        regnal = carried_regnal
        entry["month"] = c.month
        if c.day is None or c.month is None or lo is None:
            out.append(entry)
            continue
        year, code, how = _resolve(carried_reign, candidates, regnal, c.month,
                                   c.day, window, lo, hi, last)
        # why this entry has the year it has, or has none: the reader's own
        # account of itself, kept beside the answer
        entry["date_source"] = how
        entry["head_window"] = f"{window[0]}-{window[1]}" if window[0] else None
        entry["regnal_stated"] = stated
        # only a regnal year that stood up is recorded: one the reader refused
        # is not a fact about this writ, and a column is a claim
        if how.startswith("regnal"):
            entry["regnal_year"] = regnal
        if year and jdate.is_valid(year, c.month, c.day):
            entry["year"] = year
            entry["reign"] = code or carried_reign
            carried_reign = entry["reign"]
            entry["entry_date"] = jdate.iso(year, c.month, c.day)
            entry["date_confidence"] = "inferred"
            if regnal and reigns.years_of_day(entry["reign"], regnal, c.month,
                                              c.day) == [year]:
                last = (entry["reign"], regnal, (year, c.month, c.day))
        out.append(entry)
    if identifier:
        for e in out:
            e["source"] = "ia"
            e["source_url"] = ia_details(identifier)
            e["source_ref"] = identifier
    return out


def parse_file(path: str, identifier: str | None = None,
               reign: str = "auto") -> list[dict]:
    ident = identifier or os.path.splitext(os.path.basename(path))[0]
    with open(path, encoding="utf-8", errors="ignore") as f:
        return parse_text(f.read(), identifier=ident, reign=reign)


# ---------------------------------------------------------------------------
# the month derivation, written out beside its evidence


def month_evidence(paths) -> list[dict]:
    """Every token these volumes print after a day numeral, and what it is.

    The verdict and the reason for it side by side, so a curator can see that
    "jut" is refused because Junii and Julii both begin "ju" and can settle it
    if the page shows which."""
    seen: collections.Counter = collections.Counter()
    example: dict[str, str] = {}
    for path in paths:
        with open(path, encoding="utf-8", errors="ignore") as f:
            flat = " ".join(f.read().split())
        for m in DATE_RE.finditer(flat):
            key = re.sub(r"[^A-Za-z]", "", m.group(2)).lower()
            seen[key] += 1
            example.setdefault(key, flat[max(0, m.start() - 40):m.end() + 12])
    rows = []
    for tok, n in seen.most_common():
        month, verdict, got, alive = month_of(tok)
        rows.append({"token": tok, "count": n, "month": month or "",
                     "verdict": verdict, "matched_letters": got,
                     "candidates": alive, "example": " ".join(example[tok].split()),
                     "status": "proposed",
                     "decided_by": "etl.aalt.parse_diplomatic", "note": ""})
    return rows


def write_month_evidence(rows, path: str = MONTH_CSV) -> int:
    from etl.io import upsert_decision_csv
    return upsert_decision_csv(path, MONTH_COLS, rows, "token")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.parse_diplomatic",
                                 description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--reign", default="auto")
    ap.add_argument("--jsonl-dir", default=None)
    ap.add_argument("--months", action="store_true",
                    help="write the month derivation and its evidence, then stop")
    args = ap.parse_args(argv)
    paths = sorted(p for pat in args.paths for p in glob.glob(pat)) or args.paths
    if args.months:
        rows = month_evidence(paths)
        n = write_month_evidence(rows)
        kept = sum(r["count"] for r in rows if r["month"] != "")
        total = sum(r["count"] for r in rows)
        print(f"{n} tokens -> {MONTH_CSV}; {kept}/{total} clauses"
              f" ({kept / max(1, total):.1%}) get a month", file=sys.stderr)
        return 0
    if args.jsonl_dir:
        os.makedirs(args.jsonl_dir, exist_ok=True)
    for path in paths:
        with open(path, encoding="utf-8", errors="ignore") as f:
            text = f.read()
        ident = os.path.splitext(os.path.basename(path))[0]
        lo, hi = printed_range(text)
        rows = parse_text(text, identifier=ident, reign=args.reign)
        dated = [r for r in rows if r["entry_date"]]
        years = sorted(r["entry_date"][:4] for r in dated)
        outside = sum(1 for y in years if lo is None or not (lo <= int(y) <= hi))
        if args.jsonl_dir:
            with open(os.path.join(args.jsonl_dir, f"{ident}.jsonl"), "w",
                      encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"{ident[:38]:38} printed {lo}-{hi}  {len(rows):6} writs,"
              f" {len(dated):6} dated"
              + (f", {years[0]}-{years[-1]}" if years else "")
              + f", {outside} outside the printed range", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
