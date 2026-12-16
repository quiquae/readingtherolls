"""Read the "Houses of..." sections out of a Victoria County History volume.

The VCH is not a calendar and must not be pushed through parse_calendar: it has
no marginal date column, no membrane numbers and no entry boundaries. It is
prose under printed headings, and the headings are what make it readable by
machine.

WHAT THE PAGE ACTUALLY LOOKS LIKE
---------------------------------
Each county's religious houses are a numbered sequence, gathered under group
headings that name the order:

    HOUSE OF BENEDICTINE MONKS
    1. THE PRIORY OF BLYTH
    The priory of Blyth was founded for Benedictine monks in the year 1088 ...

    HOUSES OF AUSTIN CANONS
    6. THE PRIORY OF FELLEY
    Ralph Britto of Annesley founded the priory of Felley in the year 1156 ...

So four things are legible with no inference at all: the NUMBER (which proves
the heading is one of the series and not a stray line of capitals), the KIND
(priory, abbey, hospital, preceptory, college, friary), the NAME, and the
ORDER. The order is what this corpus is short of: the calendars name a house on
every other page and hardly ever say whose rule it kept.

The order is taken, in this order of trust, from
  1. the group heading above the house ("HOUSES OF AUSTIN CANONS"), which is
     the editors' own classification of the section;
  2. the adjective inside the house's own heading ("THE FRANCISCAN FRIARS OF
     NOTTINGHAM"), for the mendicants, who are filed by order and not by
     superior;
  3. the opening sentences of the house's own section ("The Augustinian priory
     of Conishead was originally founded as a hospital"), which is the only
     one that works in the volumes whose group headings the scanner lost.
The words themselves come from etl.houses.ORDER_WORDS, the closed set this
project already uses, so there is one order vocabulary and not two. A house
whose section names no order gets none.

WHAT THE PAGE PRINTS THAT THE SCAN DOES NOT HAND OVER
-----------------------------------------------------
The heading is what makes the section readable, so every way the scan can
break a heading is a lost house, and each of these was measured against the
numbering before it was written down:

  * the number read as the letters it looks like: 50 as "so.", 70 as "7o.",
    90 as "go.", 110 as "no.". Admitted only where it continues the run;
  * a footnote reference dropped onto the heading line, before it or after it;
  * the heading broken over two lines by the compositor or by the scan, or the
    number left standing alone on a line of its own;
  * ONE printed section covering several numbered houses, "173-4. THE
    HOSPITALS OF WHITBY". Sixty four numbered houses are printed inside
    thirteen of these and every one looked like a loss;
  * a heading with no kind word at all ("30. ELLERTON IN SWALEDALE"), or with
    no number ("THE HOSPITAL OF ICKBURGH" between houses 72 and 74). Filled
    only from the numbering on either side, and never given an order;
  * the two columns read out of the printed order, so 78 arrives before 77.

WHICH VOLUMES HAVE A SECTION AT ALL
-----------------------------------
Ninety volumes are on disk and nineteen of them carry the houses. That is not
a failure to read the other seventy one: it is where the VCH printed the
section. ``--coverage`` asks every volume what it contains, using the running
head the compositor set at the top of every page, and writes the answer with
its evidence to data/aalt/vch_coverage.csv.

WHAT IS NOT RELIABLY EXTRACTABLE, AND IS THEREFORE NOT EXTRACTED
----------------------------------------------------------------
* The lists of heads (abbots, priors) with their accession dates. They are set
  as a dense two-column table of name + year + footnote number, and the
  scanner interleaves the columns; reading them would produce plausible,
  checkable-looking, wrong dates.
* Endowments, valuations and the Taxatio figures, for the same reason.
* Any date the printed page does not state. A foundation year is recorded only
  where a founding word stands beside a four-figure year in the same clause,
  and the matched phrase is written into the row so a reader can check it. A
  house founded "in the reign of Henry II" gets no year, because the page did
  not give one.

    python3 -m etl.aalt.parse_vch                       # every fetched volume
    python3 -m etl.aalt.parse_vch --county Nottinghamshire --show
    python3 -m etl.aalt.parse_vch --coverage            # why each volume does
                                                        # or does not yield
"""
from __future__ import annotations

import argparse
import bisect
import io
import os
import re
import sys

from etl.houses import MONASTIC_KINDS, ORDER_KINDS, ORDER_WORDS
from etl.io import atomic_write, log, upsert_decision_csv
from etl.textnorm import collapse_ws, slugify
from etl.urls import ia_details

from . import vch

ROOT = vch.ROOT
HOUSES_CSV = str(ROOT / "data" / "aalt" / "vch_houses.csv")
DECIDED_BY = "claude-opus-5"

FIELDS = ["key", "name", "place", "county", "kind", "order", "order_basis",
          "founded", "founded_evidence", "dissolved", "dissolved_evidence",
          "vch_volume", "vch_number", "identifier", "leaf", "page_url",
          "heading", "status", "decided_by", "note"]

# The words the VCH sets in its house headings. A closed set on purpose: it is
# what separates "23. THE COLLEGE OF TUXFORD" from a stray line of capitals in
# a quoted charter. Each maps to the kind vocabulary etl.houses already uses,
# so the two files can be compared column for column.
#
# The plurals are not tidiness. The VCH prints ONE section for several numbered
# houses where they were too small to separate ("173-4. THE HOSPITALS OF
# WHITBY", "77-80. LAZAR-HOUSES, LYNN"), and without the plural those sections
# are not headings at all.
HEADING_KINDS = {
    "PRIORY": "priory", "ALIEN PRIORY": "priory", "CELL": "priory",
    "QUASI-CELL": "priory", "GRANGE": "priory", "PRIORIES": "priory",
    "ABBEY": "abbey", "MONASTERY": "abbey", "NUNNERY": "abbey",
    "MINSTER": "minster", "CATHEDRAL CHURCH": "minster",
    "HOSPITAL": "hospital", "LAZAR HOUSE": "hospital",
    "LEPER HOSPITAL": "hospital", "ALMSHOUSE": "hospital",
    "LEPER HOUSE": "hospital", "MAISON DIEU": "hospital",
    "HOSPITALS": "hospital", "LAZAR HOUSES": "hospital",
    "LEPER HOUSES": "hospital", "ALMSHOUSES": "hospital",
    # BAILIWICK is the Hospitallers' word for the house that governed their
    # preceptories in a shire. BALLIVATE is deliberately NOT here: Sussex's
    # ballivates of Atherington and Warminghurst are the granges a Norman
    # abbey sent a bailiff to manage, and no order ever kept them.
    "PRECEPTORY": "preceptory", "COMMANDERY": "preceptory",
    "BAILIWICK": "preceptory", "PRECEPTORIES": "preceptory",
    "COLLEGE": "college", "COLLEGIATE CHURCH": "college",
    "COLLEGIATE CHAPEL": "college", "COLLEGES": "college",
    "COLLEGIATE CHURCHES": "college",
    "CHANTRIES OR COLLEGE": "college", "COLLEGE OR CHANTRY": "college",
    "FREE CHAPEL": "chapel", "CHAPEL": "chapel", "HERMITAGE": "hermitage",
    "FRIARS": "friary", "FRIARY": "friary", "FRIARS MINORS": "friary",
    "FRIARS PREACHERS": "friary", "FRIARS OF THE SACK": "friary",
    "CRUTCHED FRIARS": "friary", "AUSTIN FRIARS": "friary",
    "WHITE FRIARS": "friary", "GREY FRIARS": "friary",
    "BLACK FRIARS": "friary", "MINORESSES": "friary",
}
# An adjective in front of one of those words is the order, not the kind:
# "THE FRANCISCAN FRIARS OF NOTTINGHAM", "THE ALIEN PRIORY OF WAREHAM".
# A space inside a kind word matches a hyphen too, because the compositor sets
# "LAZAR-HOUSE" and "MAISON DIEU" in the same list.
_KINDS_ALT = "|".join(k.replace(" ", "[ -]")
                      for k in sorted(HEADING_KINDS, key=len, reverse=True))
_KIND_TAIL = re.compile(r"(?:^|\s)(" + _KINDS_ALT + r")$")
_KIND_ANYWHERE = re.compile(r"\b(" + _KINDS_ALT + r")\b")
# The quotation marks the scanner leaves in a heading. Kept in the character
# classes rather than stripped, so "THE 'PRIORY HERMITAGE' OF BLACKMOOR" is
# still a heading and "ST. MARY'S" is still spelt with its apostrophe.
_Q = "'’‘\"“”"


def kind_of(printed: str) -> str:
    """The kind a matched heading word names. "LAZAR-HOUSE" -> hospital."""
    return HEADING_KINDS[re.sub(r"[ -]+", " ", printed).upper()]


# The number as the scan renders it. Four printed shapes, all real:
#   7.        the ordinary one
#   1 6.      the scanner splitting a two figure number
#   ii.       the volumes that set the series in roman, either case
#   57-59.    ONE printed section covering several numbered houses; Norfolk
#   107, 108. and Yorkshire both do this for the small hospitals
# and one that is not a shape but a misreading: a number whose figures the
# scanner read as the letters they look like. Yorkshire prints 50, 70, 90 and
# 91 and the scan says "so.", "7o.", "go." and "gt."; Norfolk prints 110 and
# the scan welds the two ones into "no.". A misread token is admitted only
# where it CONTINUES the run, which is the one piece of evidence that can
# settle it (see number_after).
#
# All-letter misreadings are a CLOSED list rather than a rule, because a rule
# that lets letters stand for the figures they resemble reads "ST." as 51 and
# turns the seal legends and the dedications into house headings.
_LOOKALIKE = "oOlIiSsgGtTbBzZ|"
_MISREAD = {"so": 50, "go": 90, "gt": 91, "no": 110, "lo": 10, "loo": 100}
_MISREAD_ALT = "|".join(sorted(_MISREAD, key=len, reverse=True))
_NUMBER = (r"(?P<num>\d{1,3}\s*[-–—,]\s*\d{1,3}|\d{1,3}(?:\s\d)?"
           r"|[ivxlIVXL]{1,6}|" + _MISREAD_ALT
           + r"|\d[" + _LOOKALIKE + r"]{1,2}"
           r"|[" + _LOOKALIKE + r"]{1,2}\d)\s*[.,)&]{1,2}\s*")
# "1. THE PRIORY OF BLYTH". The number is required: it is what makes a line of
# capitals a member of the county's numbered series.
HOUSE_HEAD = re.compile(
    r"^" + _NUMBER + r"(?P<kind>(?:THE\s+)?[A-Z][A-Z" + _Q + r".\- ]{3,}?)"
    r"\s+(?:OF|CALLED)\s+(?P<name>[A-Z" + _Q + r"][A-Z" + _Q + r".,:\- ]+)")
# The counties that file a house the other way round: "2. REDBOURN PRIORY",
# "205. JESUS COLLEGE, ROTHERHAM", "92. THE GREY FRIARS, RICHMOND". The whole
# of Hertfordshire is set like this. The heading must END the line, or give
# way to prose in ordinary case: the two column setting puts the first line of
# the section on the same line as the heading it sits under, and anchoring on
# the end of the line alone lost Redbourn priory and Salburn priory in Standon.
HOUSE_HEAD_REVERSE = re.compile(
    r"^" + _NUMBER + r"(?:THE\s+)?(?P<name>[A-Z][A-Z" + _Q + r".\- ]{2,}?)\s+"
    r"(?P<kind>" + _KINDS_ALT + r")(?P<tail>,\s*[A-Z][A-Z" + _Q + r".\- ]+?)?"
    r"(?:\s*$|\s+(?=[A-Z][a-z]))")
REVERSE_MAX_LINE = 70
# What stands in front of the kind word is the house's name only when it is
# something a house could be called. In a collective section it is a counting
# word instead ("LESSER HOSPITALS, BEVERLEY", "THE SIX HOSPITALS OF THETFORD"),
# and Beverley is the place, not a hospital called Lesser.
_QUALIFIERS = frozenset({"OTHER", "LESSER", "SMALL", "MINOR", "SIX", "FIVE",
                         "FOUR", "THREE", "TWO", "REMAINING"})
# The footnote reference the compositor sets in superscript after a heading,
# as the scanner renders it. The reverse shape is anchored at the end of the
# line, so a single stray mark ("62. EGGLESTONE ABBEY +") loses the house, and
# a figure dropped onto the line ("9. THE PRIORY 1 OF ST. MARY") breaks the
# heading in half. A figure counts as a footnote only where it stands against
# a capital, which is where the superscript was.
FOOTNOTE_TAIL = re.compile(r"[\s.,;:]*[*+!?^~|°†‡•]+[\s.]*$")
FOOTNOTE_GLUED = re.compile(r"(?<=[A-Z])\s?\d{1,2}(?=[\s,.]|$)")
# The Oxfordshire scan was recognised against a Cyrillic alphabet in places
# and its heading for Oseney reads "THE ABBEY OF OSENEY" with four Russian
# letters in the middle of it. Only the capitals whose shapes are the same in
# both alphabets are folded, which is why this is a table and not a range.
HOMOGLYPHS = str.maketrans("АВСЕНКМОРТХЅЈІҮ", "ABCEHKMOPTXSJIY")
# "HOUSES OF AUSTIN CANONS", "HOUSE OF KNIGHTS HOSPITALLERS". "RELIGIOUS
# HOUSES" is the running head at the top of every recto and is not a group.
GROUP_HEAD = re.compile(r"^(?:THE\s+)?HOUSES?\s+OF\s+(?P<what>[A-Z][A-Z'’ ]{3,})$")
# A group heading the scanner half ate. Yorkshire's Cistercians are headed
# "HOUSES OF CISTERCIAN MONKS" and the scan kept the word "HOUSES"; with the
# Benedictine heading still standing from twenty houses back, Fountains,
# Rievaulx, Byland, Kirkstall, Meaux, Roche, Jervaulx, Sawley and eleven
# Cistercian nunneries all came out Benedictine. A bare heading still says a
# NEW GROUP BEGINS HERE, so it ends the last one; it just cannot name the new
# one, and no order is asserted from it. Deliberately does NOT match the
# running head "RELIGIOUS HOUSES", which stands at the top of every recto.
GROUP_HEAD_ANONYMOUS = re.compile(
    r"^(?:THE\s+|ALIEN\s+|OTHER\s+)?"
    r"(?:HOUSES?|COLLEGES?|HOSPITALS?|FRIARS|PRECEPTORIES|CHANTRIES"
    r"|COLLEGIATE\s+CHURCHES|LAZAR[- ]HOUSES)"
    r"(?:\s+OF)?$")
# A heading counts as a house only inside an ascending numbered run: at least
# this many in a row, and no jump wider than this between them. The gap has to
# be forgiving because the scanner drops a heading here and there, and the run
# length has to be short enough for Rutland, which has five houses in all.
SERIES_GAP = 6
SERIES_MIN = 3
ROMAN_VALUES = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7,
                "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12, "xiii": 13,
                "xiv": 14, "xv": 15, "xvi": 16, "xvii": 17, "xviii": 18,
                "xix": 19, "xx": 20}

# Which kinds of house a group heading may cover at once (see
# apply_group_headings).
KIND_FAMILY = {"abbey": "monastic", "priory": "monastic", "minster": "monastic",
               "hospital": "hospital", "friary": "friary",
               "college": "college", "chapel": "college",
               "preceptory": "preceptory", "hermitage": "hermitage"}

# A year is recorded only where a founding or a dissolving word stands in the
# same clause. "in the year 1088", "founded in 1156", "surrendered 1539".
#
# A foundation CHARTER is a document and not an act, and the year beside it is
# the year somebody read it, entered it or witnessed it. "The foundation
# charter, for James de Ispannya was dean in 1298" made St. Clement's chapel
# at Pontefract a foundation of 1298, three centuries after Ilbert de Lacy
# built it. The negative lookahead is what refuses that reading.
#
# "Same clause" also has to mean it. A comma and a conjunction start a new
# statement about somebody else, and the year in it is somebody else's: the
# nunnery of Ramstead "was founded by Richard, archbishop of Canterbury
# (1171-83), and was in existence about 1200" came out founded in 1200, and
# St. Thomas at Cirencester was "founded by Sir William Nottingham, who died
# in 1427". A conjunction with no comma in front of it is not a clause break,
# because "founded and endowed in 1139" and "by the Lords Vesey, Percy and
# Clifford in 1281" are one statement each.
_CLAUSE_BREAK = (r"(?:,\s*(?:and|but|for|which|who|when|while|though|although"
                 r"|since|until)\b|\b(?:but|which|who|whose|although|though)\b)")
FOUNDED_RE = re.compile(
    r"(?i)\b(founded|foundation|founder|established|begun)\b"
    r"(?!\s+(?:charter|deed|stone|document))"
    r"(?:(?!" + _CLAUSE_BREAK + r")[^.;]){0,90}?"
    r"\b(?:in|about|circa|before|by)\s+(?:the\s+year\s+)?(1[0-5]\d{2})\b")
DISSOLVED_RE = re.compile(
    r"(?i)\b(surrender\w*|dissol\w+|suppress\w+)\b"
    r"(?:(?!" + _CLAUSE_BREAK + r")[^.;]){0,90}?\b(1[45]\d{2})\b")
# The order words, longest first, so "austin canons" beats "austin friars"
# never mind alphabetical order and "black canons" is not read as "black".
_ORDER_WORDS_SORTED = sorted(ORDER_WORDS, key=len, reverse=True)
_ORDER_ALTERNATION = "|".join(re.escape(w) for w in _ORDER_WORDS_SORTED)
ORDER_IN_TEXT = re.compile(r"(?i)\b(" + _ORDER_ALTERNATION + r")\b")
# In prose an order word only names an order when a religious noun stands with
# it: "Augustinian priory", "Benedictine monks", "a house of the order of St.
# Benedict". And the noun has to be about THIS house. "The hospital of St.
# Leonard at Newark was granted to the Cistercian abbey of Rufford" names
# Rufford's order in a sentence that also names Newark, so the sentence test
# alone lets it through; what catches it is that the noun is an abbey and the
# house is a hospital.
_NOUN_KINDS = {
    # The people are the house being described, whatever it is called.
    "monk": None, "monks": None, "nun": None, "nuns": None, "canon": None,
    "canons": None, "canonesses": None, "friar": None, "friars": None,
    "sister": None, "sisters": None, "brethren": None, "brothers": None,
    "house": None, "order": None, "rule": None, "convent": None,
    "abbey": {"abbey"}, "monastery": {"abbey"}, "nunnery": {"abbey", "priory"},
    "priory": {"priory"}, "cell": {"priory"}, "minster": {"minster"},
    "hospital": {"hospital"}, "preceptory": {"preceptory"},
    "commandery": {"preceptory"}, "friary": {"friary"},
    "college": {"college"}, "chapel": {"chapel"},
}
_RELIGIOUS_NOUN = r"(?:" + "|".join(sorted(_NOUN_KINDS, key=len, reverse=True)) + r")"
# The kinds of house that belong to an order at all (see order_in_prose).
ORDERED_KINDS = frozenset({"abbey", "priory", "minster", "friary", "preceptory"})
ORDER_IN_PROSE = re.compile(
    r"(?i)\b(?P<orderA>" + _ORDER_ALTERNATION + r")\b(?:\s+\w+){0,1}\s+"
    r"(?P<nounA>" + _RELIGIOUS_NOUN + r")\b"
    r"|\b(?P<nounB>" + _RELIGIOUS_NOUN + r")\s+of\s+(?:the\s+)?"
    r"(?:order\s+of\s+)?(?:st\.?\s+)?\b(?P<orderB>" + _ORDER_ALTERNATION + r")\b")
_SENTENCE = re.compile(r"(?<=[.;])\s+")
# How much of a house's section counts as "the opening", where a naming of the
# order is about THIS house and not about a neighbour it was subject to.
OPENING_CHARS = 900
FOUNDED_CHARS = 2500


def lines_with_offsets(text: str) -> list:
    """[(char_offset, tidied line)]. Offsets index the ORIGINAL text, which is
    what the page index resolves, so a heading can name the leaf it sits on."""
    out, pos = [], 0
    for raw in text.split("\n"):
        out.append((pos, collapse_ws(raw)))
        pos += len(raw) + 1
    return out


def leaf_of(index: list, offset: int) -> int:
    """Which leaf of the scan a character offset falls on."""
    starts = [a for a, _ in index]
    i = bisect.bisect_right(starts, offset) - 1
    return max(i, 0)


def page_url(identifier: str, leaf: int) -> str:
    """The scanned page itself, so an enrichment can be checked by looking."""
    return f"{ia_details(identifier)}/page/n{leaf}"


_RANGE = re.compile(r"^(\d{1,3})\s*[-–—,]\s*(\d{1,3})$")


def _number(token: str) -> int | None:
    """The number a printed token states, or None. The FIRST of a range."""
    tok = collapse_ws(token)
    m = _RANGE.match(tok)
    if m:
        return int(m.group(1))
    tok = tok.replace(" ", "").lower()
    if tok.isdigit():
        return int(tok)
    return ROMAN_VALUES.get(tok)


def _range_end(token: str) -> int | None:
    """The LAST number a range heading covers, or None.

    The compositor abbreviates the second figure against the first, so 156-8
    is 156 to 158 and 179-94 is 179 to 194. Sixty four of Yorkshire's and
    Norfolk's numbered houses are printed inside thirteen such sections, and
    without this the series looks as if it had lost them."""
    m = _RANGE.match(collapse_ws(token))
    if not m:
        return None
    first, tail = int(m.group(1)), m.group(2)
    if int(tail) > first:
        return int(tail)
    head = str(first)[:len(str(first)) - len(tail)]
    if not head:
        return None
    last = int(head + tail)
    return last if last > first else None


def _misread_number(token: str) -> int | None:
    """The number a misread token would state, or None.

    Never trusted on its own: number_after takes it only where it continues
    the run."""
    tok = collapse_ws(token).replace(" ", "")
    if tok.lower() in _MISREAD:
        return _MISREAD[tok.lower()]
    figures = "".join("0" if c in "oO" else "1" if c in "lIi|" else
                      "5" if c in "sS" else "6" if c in "bB" else
                      "2" if c in "zZ" else c for c in tok)
    return int(figures) if figures.isdigit() else None


def split_kind(caps: str) -> tuple[str, str]:
    """"THE FRANCISCAN FRIARS" -> ("friary", "FRANCISCAN FRIARS").

    -> (kind, the words to read an order out of). The words are the WHOLE run
    and not just the part in front of the kind, because "GREY FRIARS" is an
    order phrase entire and cutting the kind off it leaves "GREY".

    A heading that names the same thing twice ("THE CELL OR GRANGE OF
    FARINGDON", "HOSPITAL OR LAZAR-HOUSE, DORCHESTER") is read from whichever
    of the two words this file knows."""
    s = re.sub(r"^THE\s+", "", caps.strip(" .,-" + _Q))
    m = _KIND_TAIL.search(s)
    if not m and re.search(r"\bOR\b", s):
        m = _KIND_ANYWHERE.search(s)
    if not m:
        return "", ""
    return kind_of(m.group(1)), s


def read_heading(line: str) -> tuple[str, str, str, str] | None:
    """One heading line -> (number as printed, kind, heading words, name).

    Three printed shapes, all of them real and all of them numbered:

      1. THE PRIORY OF BLYTH                  the commonest
      13. THE HOUSE OF FRANCISCAN FRIARS, BEDFORD    the mendicants, filed by
                                              order, so the kind is inside the
                                              name and not in front of the OF
      2. REDBOURN PRIORY                      the whole of Hertfordshire, and
      92. THE GREY FRIARS, RICHMOND           the friaries of Yorkshire

    None when the line is not a heading."""
    line = FOOTNOTE_GLUED.sub("", FOOTNOTE_TAIL.sub("", line)).translate(HOMOGLYPHS)
    m = HOUSE_HEAD.match(line)
    if m:
        number = collapse_ws(m.group("num"))
        kind, words = split_kind(m.group("kind"))
        rest = m.group("name")
        if not kind and re.fullmatch(r"(?:THE\s+)?HOUSES?", m.group("kind").strip()):
            # "THE HOUSE OF DOMINICAN FRIARS, LANCASTER": the kind word is
            # past the OF, and what follows it is the place.
            inner = _KIND_ANYWHERE.search(rest)
            if inner:
                kind = kind_of(inner.group(1))
                words = rest[:inner.end()].strip()
                rest = re.sub(r"^(?:,|\s+OF)\s*", "", rest[inner.end():])
                # Oxford's six friaries are printed "24. THE HOUSE OF BLACK
                # FRIARS" and nothing else: the heading names the order and
                # never the town, so the order phrase is the only name the
                # page gives. place_of then refuses to read a town out of it.
                rest = rest or words
        name = clean_heading_name(rest)
        if _readable(number) and kind and name:
            return number, kind, words, name
    if len(line) <= REVERSE_MAX_LINE:
        m = HOUSE_HEAD_REVERSE.match(line)
        if m:
            number = collapse_ws(m.group("num"))
            kind = kind_of(m.group("kind"))
            words = f"{m.group('name')} {m.group('kind')}".strip()
            head, tail = m.group("name"), (m.group("tail") or "").strip(" ,")
            # "GREY FRIARS, RICHMOND" is an order and a place, not a name and
            # a place; "LESSER HOSPITALS, BEVERLEY" is a counting word and a
            # place; "THE MAISON DIEU, NORTHALLERTON" and "HOSPITAL OR
            # LAZAR-HOUSE, DORCHESTER" are the kind said twice. What stands in
            # front of the kind word is the house's own name only when it is
            # none of those.
            if order_from(words) or not _own_name(head):
                head = ""
            name = clean_heading_name(", ".join(p for p in (head, tail) if p))
            if _readable(number) and name:
                return number, kind, words, name
    return None


def _readable(token: str) -> bool:
    """Is this token a number at all, on any of the readings we allow?"""
    return _number(token) is not None or _misread_number(token) is not None


def _own_name(words: str) -> bool:
    """Is this run of words something a house could actually be CALLED?

    "Northallerton" is; "The", "Lesser" and "Maison Dieu" are not. What is
    left when the article, the counting word and the kind word are taken away
    is the house's own name, and where nothing is left there was none."""
    rest = [w for w in re.split(r"[\s,.]+", (words or "").upper())
            if w and w not in _QUALIFIERS
            and w not in ("THE", "OF", "OR", "AND", "A")]
    return bool(rest) and not _KIND_TAIL.search(" ".join(rest))


_SMALL_WORDS = frozenset({"of", "the", "and", "at", "in", "on", "by", "upon",
                          "under", "next", "le", "la", "de", "sur", "juxta",
                          "without", "within", "near", "super"})


def _shouted(word: str) -> bool:
    """Is this word part of the heading, or the first word of the prose?

    Two thirds of its letters, not all of them, because the scanner slips a
    letter out of case inside a word set in capitals: Sussex's hospital is
    printed LODDESDOWN and read "LODDiS-", and demanding every letter cut the
    name off at "Lodd". "The", "In" and "Sir" are still prose."""
    letters = [c for c in word if c.isalpha()]
    if not letters:
        return True
    upper = sum(1 for c in letters if c.isupper())
    return upper == len(letters) or (len(letters) >= 4 and upper * 3 >= len(letters) * 2)


def clean_heading_name(raw: str) -> str:
    """The name out of a heading, with the body text that ran on cut off.

    The heading and the first line of prose share a line in a two-column
    setting, so "BLYTH The foundation charter" arrives as one match: the caps
    end where the prose begins. A trailing single letter is the scanner
    bleeding the next word's initial, and "WALLING- WELLS" is a line break the
    compositor put inside the word."""
    toks = collapse_ws(raw).split()
    out = []
    for tok in toks:
        core = tok.strip(".,-" + _Q)
        if core and not _shouted(core):
            break
        # Set in capitals, so read as capitals: the letter the scanner dropped
        # out of case is not a spelling.
        out.append(tok.upper())
    while out and len(out[-1].strip(".,-" + _Q)) <= 1:
        out.pop()
    while out and out[-1].rstrip("." + _Q).upper() in ("OF", "THE", "AND", "ST", "SS"):
        out.pop()
    name = re.sub(r"-\s+", "", " ".join(out)).strip(" .,;:-" + _Q)
    # A quotation mark the compositor closed round a doubtful name, left
    # standing against the punctuation: "'LODDESDOWN,' CHICHESTER".
    name = re.sub(r"[" + _Q + r"]+(?=[\s,]|$)", "", name)
    # Title case, because the printed heading is in capitals only because it is
    # a heading. "ST. MARY MAGDALEN, SOUTHWELL" is not how the editors spell it
    # in the index, and the corpus's own house names are not shouted.
    def _case(m):
        word = m.group(1) + m.group(2).lower()
        small = word.lower() in _SMALL_WORDS and m.start() > 0
        return word.lower() if small else word
    return re.sub(r"\b([A-Z])([A-Z'’]*)\b", _case, name)


# What follows this in a house's name is not where the house stood: it is the
# abbey the house belonged to, or another name for the same house. "St.
# Martin, Richmond, cell of St. Mary's abbey, York" is at RICHMOND, and taking
# the last thing after a comma put it at York, seventy miles away.
NOT_THE_PLACE = re.compile(r"(?i)^(?:a\s+)?(?:quasi[- ])?cell\b|^alias\b"
                           r"|^or\b|^otherwise\b|^belonging\b|^subject\b")


def place_of(name: str) -> str:
    """The place a house name points at, or "" where it points at none.

    A dedication carries its town after a comma ("St. Leonard, Newark"); a
    house named after its site is its own place ("Rufford"). An ORDER is not
    a place: Oxford's friaries are printed "THE HOUSE OF BLACK FRIARS" with no
    town, and Black Friars is not somewhere the join may go looking. Neither
    is the mother house a cell was subject to."""
    parts = [p.strip() for p in name.split(",") if p.strip()]
    for i, part in enumerate(parts):
        if i and NOT_THE_PLACE.match(part):
            parts = parts[:i]
            break
    place = parts[-1] if parts else name.strip()
    return "" if order_from(place) else place


def order_from(words: str) -> str:
    """The order a run of text names, or "". etl.houses owns the vocabulary."""
    m = ORDER_IN_TEXT.search(words or "")
    return ORDER_WORDS[m.group(1).lower()] if m else ""


def order_possible(order: str, kind: str) -> bool:
    """Could an order of this name have run a house of this kind?

    etl.houses' constraint, reused rather than restated: an abbey is never
    Dominican and a friary is never Cistercian."""
    return kind in ORDER_KINDS.get(order, MONASTIC_KINDS | {"college", "chapel",
                                                            "hermitage"})


def order_in_prose(opening: str, name: str, kind: str) -> str:
    """The order named in a house's own opening sentences, or "".

    Four guards, because prose is not a heading. The house must be of a kind
    that HAS an order at all; the order word must be part of an order PHRASE
    ("Augustinian priory", "Benedictine monks"); the phrase must stand in the
    same sentence as the house's own name; and the thing the phrase describes
    must be the same kind of house as this one, or its inhabitants.

    The first guard matters as much as the rest. A hospital, a college and a
    free chapel are not houses of an order, and the VCH files them under no
    order heading; the religious named in their sections are the monastery
    down the road. St. Nicholas's hospital at Pontefract came out Cluniac
    because Robert de Lacy "granted to the Cluniac monks the full custody of
    the hospital", which says whose the monks were and not whose the hospital
    was."""
    if kind not in ORDERED_KINDS:
        return ""
    keys = [t for t in re.split(r"[ ,.]+", name) if len(t) > 3]
    for sentence in _SENTENCE.split(opening or ""):
        if keys and not any(k.lower() in sentence.lower() for k in keys):
            continue
        for m in ORDER_IN_PROSE.finditer(sentence):
            word = (m.group("orderA") or m.group("orderB") or "").lower()
            noun = (m.group("nounA") or m.group("nounB") or "").lower()
            kinds = _NOUN_KINDS.get(noun, set())
            if kinds is not None and kind not in kinds:
                continue
            if word in ORDER_WORDS:
                return ORDER_WORDS[word]
    return ""


def number_after(token: str, previous: int | None) -> int | None:
    """The number a heading carries, read against the one before it.

    "ii" is 2 at the head of a series and 11 after 10, and the scanner sets
    both. Nottinghamshire's eleventh house is printed 11 and read "ii", which
    would otherwise break the series in half and lose Welbeck abbey.

    Everything the scanner may have mangled is settled the same way: a reading
    that continues the run beats one that does not, and a reading nothing
    supports is refused. That is why "so" can be 50 here and can never be a
    number anywhere else."""
    n = _number(token)

    def fits(value):
        return value is not None and previous is not None \
            and previous < value <= previous + SERIES_GAP

    if previous is None or fits(n):
        return n
    # A page number the scan ran into the series number: "23 7. THE ABBEY OF
    # WYMONDHAM" is house 7 on page 23, not house 237.
    if " " in collapse_ws(token):
        tail = _number(collapse_ws(token).split()[-1])
        if fits(tail):
            return tail
    if fits(_misread_number(token)):
        return _misread_number(token)
    return n


def in_a_numbered_series(found: list) -> list:
    """Keep the headings that belong to an ascending numbered run.

    This is what tells a house heading from a line of capitals in a quoted
    charter, and it replaces looking for the words "RELIGIOUS HOUSES" above
    it. Those words are a running head, and the scanner loses them in about
    half the volumes; the numbering is set in the text itself and survives.

    Two things can put a heading out of its turn and neither ends the run.
    The page is set in two columns and the scan does not always read them in
    the printed order, so Yorkshire hands over 78 before 77 and Lincolnshire
    91 before 90: a number just BEHIND where the run has got to is one of its
    own, and it does not move the run backwards. And a number that fits
    nowhere is passed over when the heading after it carries on from where the
    run had got to, because a quoted charter's own numbering is not the
    series and the series printed on either side of it is the better witness."""
    runs, current, previous = [], [], None
    for i, head in enumerate(found):
        n = number_after(head["number"], previous)

        def ahead(value, mark=None):
            mark = previous if mark is None else mark
            return value is not None and mark is not None \
                and mark < value <= mark + SERIES_GAP

        behind = n is not None and previous is not None \
            and previous - SERIES_GAP <= n < previous
        if current and not ahead(n) and not behind:
            after = found[i + 1] if i + 1 < len(found) else None
            if after is not None and ahead(number_after(after["number"], previous)):
                continue
            if len(current) >= SERIES_MIN:
                runs.append(current)
            current, previous = [], None
            n = number_after(head["number"], None)
        head["sequence"] = n
        current.append(head)
        if not behind:
            previous = _range_end(head["number"]) or n
    if len(current) >= SERIES_MIN:
        runs.append(current)
    return [h for run in runs for h in run]


def apply_group_headings(heads: list) -> None:
    """Let each group heading govern its own run, and no further.

    In Nottinghamshire "HOUSE OF KNIGHTS HOSPITALLERS" stands over the
    preceptory of Ossington and nothing else; the friars, colleges and
    hospitals that follow lost their own group headings to the scanner, and
    letting the Hospitallers' heading run on made thirteen town hospitals
    Hospitaller. An abbey and a priory under one Benedictine heading are the
    same family and the heading does govern both.

    A house whose printed heading gave no kind word neither sets the family
    nor is thrown out of it: it cannot argue either way, and it takes no order
    from the heading in any case, because an order needs a kind it could
    possibly have belonged to."""
    seen_group, family = None, ""
    for head in heads:
        if head["group"] != seen_group:
            seen_group, family = head["group"], KIND_FAMILY.get(head["kind"], "")
        elif not family:
            family = KIND_FAMILY.get(head["kind"], "")
        elif KIND_FAMILY.get(head["kind"], family) != family:
            head["group"] = ""


# A heading that has not finished at the end of its line. The compositor sets
# it over two lines and the scanner sets it over two more of its own: it can
# break on the connective ("15. THE FRANCISCAN FRIARS OF" / "NOTTINGHAM"), on
# the comma before the town ("106. THE HOSPITAL OF ST. MARY," / "YARMOUTH"),
# inside a word ("109. THE COLLEGE OF ATTLE-" / "BOROUGH"), or leave the
# number standing alone ("32." / "THE PRIORY OF HYRST").
RUNS_ON = re.compile(r"(?:\b(?:OF|AT|IN|OR|THE)|[,\-])$")
# The two column setting sometimes puts the connective AFTER the heading it
# belongs inside: "53. THE DOMINICAN FRIARS NORWICH" / "OF".
STRANDED = frozenset({"OF", "AT", "IN"})


def readings_of(line: str, following: str) -> list:
    """Every way the printed heading at this line might have been broken.

    Tried in order, first one that reads wins. The run-on reading goes first
    where the line has plainly not finished, so the town at the start of the
    next line joins the name instead of being lost."""
    line, following = line.strip(), following.strip()
    if not following:
        return [line]
    out = [collapse_ws(f"{line} {following}"), line]
    if not RUNS_ON.search(line):
        out.reverse()
    if following in STRANDED:
        words = line.split()
        if len(words) >= 2:
            out.append(" ".join(words[:-1] + [following, words[-1]]))
    return out


def year_in(pattern: re.Pattern, body: str) -> tuple[str, str]:
    """-> (year, the exact printed phrase it was read from), or ("", "")."""
    m = pattern.search(body or "")
    if not m:
        return "", ""
    return m.group(2), collapse_ws(m.group(0))[:160]


# A gap-filled heading is a line of capitals: the running heads, the seal
# legends set in Latin capitals and the tables of priors are the company it
# keeps, so it has to be told from them.
GAP_MAX_LINE = 90
NOT_A_HEADING = re.compile(
    r"(?i)^(?:religious\s+house|a\s+history\s+of|house\s+of|houses\s+of"
    r"|prior|prioress|abbot|abbess|master|warden|keeper|rector|custos"
    r"|sigill|s['’]|[+*]|contents|index|the\s+seal)")


def fill_gaps(heads: list, lines: list) -> list:
    """The headings the printed page numbers and the scan did not hand over.

    Two shapes, both of them provable from the numbering rather than from the
    words. Some houses are printed with no kind word at all ("30. ELLERTON IN
    SWALEDALE", "55. HOOD", "215. HEDLEY"), so nothing but the number says
    they are headings; and some lost the number to the scanner and kept the
    words ("THE HOSPITAL OF ICKBURGH" standing between houses 72 and 74).

    Neither is admitted on its own. A candidate is taken only where it stands
    BETWEEN two headings the series already accepted and fills a number that
    is missing between them, and no gap is filled with more candidates than it
    has numbers to spare. The kind is left empty, because the page did not
    print one, and an empty kind refuses every order.

    The alternative was to loosen what counts as a heading, which is how a
    Cistercian group heading once made twenty Yorkshire houses Benedictine."""
    by_offset = {offset: i for i, (offset, _) in enumerate(lines)}
    filled = []
    for a, b in zip(heads, heads[1:]):
        if a["sequence"] is None or b["sequence"] is None:
            continue
        start = (_range_end(a["number"]) or a["sequence"]) + 1
        missing = list(range(start, b["sequence"]))
        if not missing:
            continue
        lo, hi = by_offset.get(a["offset"]), by_offset.get(b["offset"])
        if lo is None or hi is None:
            continue
        found = []
        for i in range(lo + 1, hi):
            offset, line = lines[i]
            line = collapse_ws(line)
            if len(line) > GAP_MAX_LINE or NOT_A_HEADING.match(line):
                continue
            line = line.translate(HOMOGLYPHS)
            m = re.match(r"^(\d{1,3})\s*[.,)]\s*(\S.*)$", line)
            if m and int(m.group(1)) in missing:
                # Printed with its number and no kind word.
                name = clean_heading_name(m.group(2))
                if len(name) >= 3 and _capitals(m.group(2)) and _own_name(name) \
                        and not re.search(r"[^A-Za-z0-9 ,.'’\-]", name):
                    found.append({"offset": offset, "number": m.group(1),
                                  "sequence": int(m.group(1)), "kind": "",
                                  "words": "", "name": name,
                                  "heading": line[:120]})
                continue
            if not _capitals(line) or not _KIND_ANYWHERE.search(line):
                continue
            # Printed with its kind word and no number.
            read = read_heading(f"0. {line}")
            if read:
                found.append({"offset": offset, "number": "", "sequence": None,
                              "kind": read[1], "words": read[2], "name": read[3],
                              "heading": line[:120]})
        if not found or len(found) > len(missing):
            continue
        # A candidate that kept its own number keeps it; the numbers nobody
        # claimed go, in order, to the candidates that lost theirs.
        spare = [n for n in missing
                 if n not in {h["sequence"] for h in found if h["sequence"]}]
        for head in found:
            if head["sequence"] is None:
                if not spare:
                    break
                head["sequence"] = spare.pop(0)
                head["number"] = str(head["sequence"])
            head["gap_filled"] = True
        filled.extend(h for h in found if h["sequence"] is not None)
    return filled


def _capitals(line: str) -> bool:
    """Is this line set in capitals? A heading is; the prose under it is not."""
    upper = sum(1 for c in line if c.isupper())
    return upper >= 4 and upper > sum(1 for c in line if c.islower())


def houses(text: str, index: list, identifier: str, county: str,
           volume: str) -> list:
    """Every numbered house section in one volume."""
    rows = []
    lines = lines_with_offsets(text)
    found: list = []
    groups: list = []
    for i, (offset, line) in enumerate(lines):
        g = GROUP_HEAD.match(line)
        if g and len(line) < 60:
            groups.append((offset, g.group("what")))
            continue
        if GROUP_HEAD_ANONYMOUS.match(line):
            groups.append((offset, ""))
            continue
        following = lines[i + 1][1] if i + 1 < len(lines) else ""
        for probe in readings_of(line, following):
            read = read_heading(probe)
            if read:
                number, kind, heading_words, name = read
                found.append({"offset": offset, "number": number, "kind": kind,
                              "words": heading_words, "name": name,
                              "heading": collapse_ws(probe)[:120]})
                break
    group_starts = [o for o, _ in groups]

    def group_at(offset: int) -> str:
        i = bisect.bisect_right(group_starts, offset) - 1
        return groups[i][1] if i >= 0 else ""

    for head in found:
        head["group"] = group_at(head["offset"])
    heads = in_a_numbered_series(found)
    for head in fill_gaps(heads, lines):
        head["group"] = group_at(head["offset"])
        heads.append(head)
    heads.sort(key=lambda h: h["offset"])
    apply_group_headings(heads)

    used: set = set()
    numbered: set = set()
    for j, h in enumerate(heads):
        # One printed number is one house. The Suffolk scan hands over leaves
        # 137 and 141, and 192 to 195, twice over, so Ixworth, Wingfield,
        # Blakenham and the two Creetings each arrived as two rows of one
        # house. The second reading of a number the volume has already given
        # out is the scan repeating itself.
        if h["sequence"] is not None and h["sequence"] in numbered:
            continue
        numbered.add(h["sequence"])
        end = heads[j + 1]["offset"] if j + 1 < len(heads) else len(text)
        body = collapse_ws(text[h["offset"]:end])
        order = order_from(h["group"])
        basis = f"group heading: {h['group']}" if order else ""
        if not order and h["words"]:
            order = order_from(h["words"])
            basis = f"named in the heading: {h['heading']}" if order else ""
        if not order:
            order = order_in_prose(body[:OPENING_CHARS], h["name"], h["kind"])
            basis = "named in the section's opening sentences" if order else ""
        if order and not order_possible(order, h["kind"]):
            order, basis = "", ""
        founded, founded_ev = year_in(FOUNDED_RE, body[:FOUNDED_CHARS])
        dissolved, dissolved_ev = year_in(DISSOLVED_RE, body)
        leaf = leaf_of(index, h["offset"])
        key = f"{identifier}-{slugify(h['name'] or 'house')}"
        while key in used:                     # one town, several friaries
            key += "-" + str(h["sequence"] or h["number"])
        used.add(key)
        # The number the SERIES resolved, not the token the scan handed over:
        # "ii" is the eleventh house and "so" is the fiftieth. What the page
        # actually prints is kept verbatim in `heading`.
        number = str(h["sequence"] or h["number"])
        last = _range_end(h["number"])
        note = ""
        if last:
            number = f"{h['sequence']}-{last}"
            note = (f"the printed page gives one section to houses {number}"
                    " of the county series, so this row stands for all of them")
        if h.get("gap_filled"):
            note = ("the numbering places a house here and the printed heading"
                    " gives no kind word" if not h["kind"] else
                    "the printed heading gives no number; the numbering on"
                    " either side places it here")
        rows.append({
            "key": key,
            "name": h["name"], "place": place_of(h["name"]), "county": county,
            "kind": h["kind"], "order": order, "order_basis": basis,
            "founded": founded, "founded_evidence": founded_ev,
            "dissolved": dissolved, "dissolved_evidence": dissolved_ev,
            "vch_volume": volume, "vch_number": number,
            "identifier": identifier, "leaf": str(leaf),
            "page_url": page_url(identifier, leaf), "heading": h["heading"],
            "status": "proposed", "decided_by": DECIDED_BY, "note": note,
        })
    return rows


# ---------------------------------------------------------------------------
# Which of the fetched volumes have a religious houses section at all
# ---------------------------------------------------------------------------
# The compositor sets a running head at the top of every page, and over the
# religious houses it says RELIGIOUS HOUSES. That is the VOLUME'S OWN
# statement of what is printed in it, page by page, and it is the evidence
# that a volume which yields nothing yields nothing because the section is not
# there. Every volume this pass reads carries between 22 and 134 of them;
# every volume it does not carries none at all.
HOUSES_RUNNING_HEAD = re.compile(r"(?m)^[ \t]*RELIGIOUS\s+HOUSES[ \t]*$")
# The other running heads name the volume's other sections, which is how a
# volume can be asked what it contains without opening a catalogue. The verso
# head is the county's name and is not a section.
SECTION_HEAD = re.compile(r"^[A-Z][A-Z'’ .,&-]{4,45}$")
SECTION_MIN = 8

COVERAGE_CSV = str(ROOT / "data" / "aalt" / "vch_coverage.csv")
COVERAGE_FIELDS = ["identifier", "county", "volume", "verdict", "houses",
                   "houses_section_pages", "characters", "sections", "url",
                   "evidence"]


def sections_of(text: str) -> list:
    """[(section, pages)] from the volume's own running heads, commonest first."""
    counted: dict = {}
    for _, line in lines_with_offsets(text):
        if SECTION_HEAD.match(line) and not line.startswith("A HISTORY OF"):
            counted[line] = counted.get(line, 0) + 1
    return [(k, v) for k, v in sorted(counted.items(), key=lambda kv: -kv[1])
            if v >= SECTION_MIN]


def coverage(county_filter: str | None = None, quiet: bool = False) -> list:
    """Why each fetched volume does or does not yield houses. One row each.

    A measurement and not a decision, so it is written fresh every run: the
    counts are what the parser reads TODAY and freezing them would make the
    file a record of an older parser."""
    scans: dict = {}
    rows = []
    for vol in public_domain_volumes(county_filter):
        ident = vol["identifier"]
        text = vch.read_text(ident)
        found = houses(text, vch.read_index(ident), ident, vol["county"],
                       vol["volume"])
        pages = len(HOUSES_RUNNING_HEAD.findall(text))
        sections = sections_of(text)
        scans.setdefault(volume_key(vol), []).append((found, vol))
        rows.append({
            "identifier": ident, "county": vol["county"],
            "volume": vol["volume"], "verdict": "", "houses": str(len(found)),
            "houses_section_pages": str(pages),
            "characters": str(len(text)),
            "sections": "; ".join(f"{name} ({n})" for name, n in sections[:12]),
            "url": ia_details(ident), "evidence": "",
        })
        log(f"  {vol['county']:18} vol {vol['volume'] or '?':>2} {ident:<32}"
            f" {len(found):4} houses, {pages:4} pages headed RELIGIOUS HOUSES,"
            f" {len(sections)} sections", quiet)
    # Which scan parse_all would keep, decided by the same rule, so the two
    # files cannot disagree about which reading of a volume is the one used.
    best = {}
    for key, group in scans.items():
        found, vol = min(group, key=scan_rank)
        best[key] = (vol["identifier"], str(len(found)))
    for row in rows:
        key = (row["county"], row["volume"] or row["identifier"])
        pages, read = int(row["houses_section_pages"]), int(row["houses"])
        sections = row["sections"].count(";") + 1 if row["sections"] else 0
        if sections <= 1:
            row["verdict"] = "not a county volume"
            row["evidence"] = (
                "the volume's own running heads name a single section"
                f" ({row['sections'] or 'none at all'}) over"
                f" {row['characters']} characters, so this is an index or a"
                " part issued separately and not a county history volume")
        elif read and best[key][0] == row["identifier"]:
            row["verdict"] = "read"
            row["evidence"] = (f"{read} houses read from {pages} pages headed"
                               " RELIGIOUS HOUSES")
        elif read:
            row["verdict"] = "another scan of the same volume"
            row["evidence"] = (
                f"{read} houses read, against {best[key][1]} from"
                f" {best[key][0]}; one printed volume is read once")
        elif pages:
            row["verdict"] = "section present, nothing read"
            row["evidence"] = (f"{pages} pages are headed RELIGIOUS HOUSES and"
                               " no numbered series was found under them")
        else:
            row["verdict"] = "no religious houses section"
            row["evidence"] = (
                "no page in the volume carries the running head RELIGIOUS"
                f" HOUSES; its own running heads name {sections} sections and"
                " this is not one of them")
    rows.sort(key=lambda r: (r["county"], r["volume"], r["identifier"]))
    return rows


def public_domain_volumes(county_filter: str | None = None) -> list:
    """The volumes etl.aalt.vch cleared and fetched. Nothing else is opened."""
    import csv
    if not os.path.exists(vch.VOLUMES_CSV):
        raise SystemExit(f"missing {vch.VOLUMES_CSV}; run: python3 -m etl.aalt.vch")
    out = []
    with open(vch.VOLUMES_CSV, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("rights") != "public-domain":
                continue
            if row.get("status") not in ("proposed", "confirmed"):
                continue
            if county_filter and county_filter.lower() not in row["county"].lower():
                continue
            if vch.have_text(row["identifier"]):
                out.append(row)
    return out


def volume_key(vol: dict) -> tuple:
    """Which printed volume a scan is a scan OF. A volume whose number could
    not be read is never merged with another."""
    return (vol["county"], vol["volume"] or vol["identifier"])


def scan_rank(scan: tuple) -> tuple:
    """Sort key: the best reading of a printed volume comes first."""
    found, vol = scan
    return (-len(found), -sum(len(r["name"]) for r in found), vol["identifier"])


def parse_all(county_filter: str | None = None, quiet: bool = False) -> list:
    """Every house in every cleared volume, one scan per printed volume.

    The Archive holds three scans of some of these books, and reading them all
    would enrol Nottinghamshire's houses twice over and put two of every
    printed house in front of the join. etl.aalt.pickscan makes the same
    judgement for the calendars. The scan kept is the one that READS the most
    houses, because the scans differ in quality and a heading the tesseract
    pass lost survives in the older one.

    Where two scans read the same NUMBER of houses the fuller reading wins,
    counted in characters of heading: Durham has four scans that all read 35,
    and one of them prints "THE PRIORY OF ST. DURHAM" where the others print
    "ST. CUTHBERT, DURHAM". The identifier breaks a remaining tie, so the file
    does not change from one run to the next for no reason."""
    readings: dict = {}
    for vol in public_domain_volumes(county_filter):
        ident = vol["identifier"]
        found = houses(vch.read_text(ident), vch.read_index(ident), ident,
                       vol["county"], vol["volume"])
        readings.setdefault(volume_key(vol), []).append((found, vol))
    rows = []
    for (county, volume), scans in sorted(readings.items()):
        scans.sort(key=scan_rank)
        best, vol = scans[0]
        if not best:
            continue
        others = ", ".join(v["identifier"] for _, v in scans[1:])
        log(f"  {county:18} vol {vol['volume'] or '?':>2}  {vol['identifier']:<32}"
            f" {len(best):4} houses"
            + (f"  (also scanned as {others}, read"
               f" {', '.join(str(len(f)) for f, _ in scans[1:])})" if others else ""),
            quiet)
        rows.extend(best)
    return rows


def forget_own_proposals(path: str, fields: list, decided_by: str) -> int:
    """Drop the rows this pass proposed and nobody has since touched.

    upsert_decision_csv never rewrites a row already in the file, which is
    right for a curator's decision and wrong for a stale machine reading: a
    better read of the same volume would otherwise sit in the file BESIDE the
    worse one, both would go to the join, and one printed house would be two.
    A row is forgotten only where it is still exactly as this pass left it
    (proposed, and decided by this pass); every other row stays untouched,
    which is the whole of the contract these files carry.

    -> how many rows were forgotten."""
    import csv as _csv
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8-sig", newline="") as fh:
        existing = list(_csv.DictReader(fh))
    keep = [r for r in existing
            if not (r.get("status") == "proposed"
                    and r.get("decided_by") == decided_by)]
    if len(keep) == len(existing):
        return 0
    buf = io.StringIO()
    w = _csv.DictWriter(buf, fieldnames=list(fields))
    w.writeheader()
    for r in keep:
        w.writerow({k: r.get(k, "") for k in fields})
    atomic_write(path, buf.getvalue())
    return len(existing) - len(keep)


def write_coverage(rows: list, path: str) -> None:
    import csv as _csv
    buf = io.StringIO()
    w = _csv.DictWriter(buf, fieldnames=COVERAGE_FIELDS)
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in COVERAGE_FIELDS})
    atomic_write(path, buf.getvalue())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.parse_vch", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=HOUSES_CSV)
    ap.add_argument("--county", default=None)
    ap.add_argument("--show", action="store_true", help="print what was read")
    ap.add_argument("--coverage", action="store_true",
                    help="classify every fetched volume and write"
                         " data/aalt/vch_coverage.csv, reading nothing else")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.coverage:
        rows = coverage(args.county, args.quiet)
        write_coverage(rows, COVERAGE_CSV)
        tally: dict = {}
        for r in rows:
            tally[r["verdict"]] = tally.get(r["verdict"], 0) + 1
        log(f"{len(rows)} public-domain volumes on disk"
            f" -> {os.path.relpath(COVERAGE_CSV, ROOT)}", args.quiet)
        for k in sorted(tally, key=lambda k: -tally[k]):
            log(f"  {tally[k]:4}  {k}", args.quiet)
        return 0

    rows = parse_all(args.county, args.quiet)
    if args.show:
        for r in rows:
            print(f"{r['county'][:14]:<14} {r['vch_number']:>3} {r['kind']:<10}"
                  f" {r['name'][:36]:<36} {r['order'][:22]:<22}"
                  f" {r['founded']:>4} {r['dissolved']:>4}  {r['page_url']}")
    forgotten = forget_own_proposals(args.out, FIELDS, DECIDED_BY)
    added = upsert_decision_csv(args.out, FIELDS, rows, key="key")
    with_order = sum(1 for r in rows if r["order"])
    with_founded = sum(1 for r in rows if r["founded"])
    log(f"{len(rows)} houses read from"
        f" {len({r['identifier'] for r in rows})} volumes;"
        f" {with_order} carry an order, {with_founded} a foundation year;"
        f" {added} new to {os.path.relpath(args.out, ROOT)}"
        + (f" ({forgotten} stale proposals of this pass replaced)"
           if forgotten else ""), args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
