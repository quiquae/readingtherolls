"""Read the Record Commission's Calendarium, which is an INDEX and not a roll.

The other three readers in this package all read a CALENDAR: a series of writs,
each with a date, a place and a body of prose. etl.aalt.parse_calendar reads the
Record Office's English ones, etl.aalt.parse_latin the Public Record Office's
Latin ones, etl.aalt.parse_diplomatic the Record Commission's transcripts. All
three look for a date and a paragraph.

The `Calendarium Inquisitionum post Mortem sive Escaetarum` (Record Commission,
1806-1828, four volumes) has neither. It is a printed finding aid to the
escheators' inquisitions, set as a TABLE in two columns per page:

    ESCAET' DE ANNO PRIMO RICARDI SECUNDI.
    Num'.
    1.  JOH'ES AUBREY.
        Tatynton maner' 7^a pars et un' et dimid' virgat' terr'  -  Somerset'.
    2.  JOH'A QUE FUIT UXOR RESI AP GRIFFITH.
        Orreby maner' 4^a pars                                   -  Lincoln'.

A row is a PERSON, the LANDS they held, a COUNTY and a place in the file: the
regnal year in the heading above and the number in the left margin. Together
those two are the reference the record is cited by to this day - "Esc. 1 Ric.
II, n. 1", which is C 136/1 in the modern class list. There is no date, no
issuing place and no writ text, because none of that is in the book.

So the three existing readers find nothing here, and reported it: over the eight
downloaded scans they took between 0 and 17 entries each. The book is not
damaged and the scan is not bad. They were reading for the wrong thing.

What a row from this module IS
------------------------------
An INDEX ATTESTATION, not a writ. It says: the Record Commission's editors, in
1806-1828, read a membrane of the escheators' files and recorded that an
inquisition was taken after the death of this person, holding land in this
county, in this regnal year. It is evidence that an inquisition EXISTED and
where to find it. It is not the inquisition, and nothing here should be read as
though it were: there is no jury, no extent, no heir's age, no date of death.
`entry_text` holds what the book prints and no more.

The date, and why there is not one
----------------------------------
The heading gives a REGNAL year and nothing finer. A regnal year is not a date:
30 Edward I ran from 20 November 1301 to 19 November 1302, so it lies across two
calendar years and the book never says which. This module therefore writes NO
`entry_date` at all - there is no day to write, and inventing one would be
inventing a date. What it writes is `regnal_year` and `reign`, which the book
does state, and a `year` from etl.aalt.reigns.reign_year with the month left
unknown, which is the project's own existing answer for that case: the calendar
year the regnal year BEGAN. `raw_date_text` keeps the printed heading verbatim,
so a reader can always see that the evidence was a regnal year and not a day.

`date_confidence` is "inferred" when the reign and regnal year were both read,
"uncertain" when they were not. Never "exact": nothing here is exact to a day.

Reading the headings, which is the whole problem
------------------------------------------------
Everything above rests on getting the section headings right, and they are the
worst-scanned lines in the book: they are set in a smaller face, and the two
volumes number their years differently.

  * Volumes I and III-IV print an Arabic ordinal - "Anno 36 Hen. III."
  * Volume II (Edward III) prints a LATIN ORDINAL WORD - "Anno Vicesimo Secundo
    Edwardi III.", "anno quadragesimo nono Edw. III."

and the scanner mangles both. The long s of the printed text comes back as f or
J, so `vicesimo` is read `vicefimo` and `secundo` is read `Jecundo`; `octavo`
arrives as `odtavo`, `odfavo`, `Oavo` and `Of.vo`; `quadragesimo` as
`guadragefima`, `quadragefina` and `quadragefiie`. Matching those against a
fixed list recovered 9 of volume II's 44 headings. Matching on a folded stem
with a similarity floor recovers them, which is why `ordinal_value` is fuzzy
where `etl.aalt.parse_latin.ORDINALS` (whose table this shares) is exact: that
module reads a witness clause set in full-size type, and this one does not.

Telling a heading from a citation
---------------------------------
The same words appear inside entries, because an inquisition often recites when
the tenant died:

    124. JOH'ES DEPEDEN qui obiit anno 42 Edwardi Tertii.

Taken for a heading, that one line would have moved a block of Richard II's
inquisitions into Edward III. Two things separate them and both are needed. A
heading OWNS ITS LINE - it is centred, so the match fills most of the line it
sits on - and a recital does not, because the entry goes on around it. And a
recital says `obiit`. Neither test alone is enough: the scan flattens the two
printed columns onto single text lines, so a genuine heading sometimes shares a
line with the column beside it.

The king, who is unreadable
---------------------------
The heading names the king twice over - as a house (`Edw`, `Hen`, `Ric`) and as
an ordinal - and only the house survives scanning. The ordinal arrives as
`Edw. Ul`, `Edw. WU`, `Edw. Ml`, `Edw. MU`, `Edw. Hi`, `Edw. tl`, `Ediw. Ill`.
etl.aalt.reigns already warns about exactly this ("the small roman capitals
scatter"), and here it is worse, because a wrong reign moves a whole section by
up to a century.

So the numeral is not trusted on its own. Three witnesses settle the reign and
they must agree:

  1. the TITLE PAGE, which states the volume's kings outright ("TEMPORIBUS
     REGUM HEN.III. ED.I. & ED.II.") - the same authority `printed_range` rests
     on elsewhere in this package;
  2. the HOUSE in each heading, which scans reliably;
  3. DOCUMENT ORDER. The book is chronological, so within one reign the regnal
     years ascend, and when they reset to a low number the next king of that
     house has begun. That is what separates Edward I's `Anno 12` from Edward
     II's in volume I without either page having to be legible.

A heading whose reign cannot be settled by all three leaves its section
UNDATED rather than guessing, which is the same choice
etl.aalt.reigns.reign_named makes when a date names an Edward on a Henry's page.

    python3 -m etl.aalt.parse_escheat data/aalt/texts/calendarium*/*.txt
"""
from __future__ import annotations

import argparse
import difflib
import glob
import json
import os
import re
import sys

from etl import counties
from etl.aalt import reigns
from etl.aalt.parse_latin import ORDINALS
from etl.urls import ia_details

# --- the section heading ---------------------------------------------------

# "Escaet'" as the scanner returns it: Escaet, Efcaet, Efcact, Escaef, Eicaet,
# &scae, Xiscaet, Escae, Esca, Efc, Efe. The stem is loose on purpose - it only
# has to find the line, and the year and the king still have to parse out of it
# before anything is believed.
_ESCAET = r"(?:[EX&B]?[sfi]?[ct][ah]?[ae]?[etfr]|E[sf]e)[?!'’*^.]?\s*(?:de\s*)?"
# The king, house only: the ordinal after it is read separately and distrusted.
_HOUSE = r"(?:Ed[wb]|Hen|Ric)[a-z]*"
# One Latin ordinal word. Four letters minimum keeps "de" and "et" out; the
# accented forms are the scanner's ("tricefímo" for tricesimo).
_WORD = r"[A-Za-zÀ-ſ]{4,14}"
# Either the book's own section marker or a king must be present. Without that
# rule "Anno 27°." matches, and in volume I seven of those stand in the FRONT
# MATTER, in a list of the escheat rolls printed before the calendar begins.
# They are not headings, and dating a section from one moved a block of Edward
# I into Henry III. `ADAM DE ANNO` is a surname and matches too.
HEAD_RE = re.compile(
    rf"(?i)(?:(?P<esc>{_ESCAET})|\b)ann[o0]\s+"
    rf"(?:(?P<num>\d{{1,2}})\s*[°º*'’,.]"
    # the second ordinal word must not be the KING's name. Without that guard
    # "anno Tertio Edwardi Quarti" reads "Edwardi" as the second half of the
    # year, leaves the heading with no king at all, and the section inherits
    # the reign above it: nine sections of Edward IV were filed under Henry VI.
    rf"|(?P<w1>{_WORD})(?:[-‐\s]+(?P<w2>(?!{_HOUSE}\b){_WORD}))?)"
    rf"\s*[.,]?\s*"
    rf"(?:(?P<house>{_HOUSE})\b\.?\s*"
    rf"(?:(?P<rom>[IVXLlij1\]]{{1,5}})\b|(?P<kw>{_WORD}))?)?")
# A recital of when the tenant died, not a heading: "qui obiit anno 42 Edwardi
# Tertii". 26 of these stand on the Calendarium's own lines.
_OBIIT_RE = re.compile(r"(?i)\bob[ij]{1,2}t\b")
# How much of its own line a heading must fill. A heading is centred on the
# page, so it has the line almost to itself; a recital sits inside an entry
# that goes on around it. Measured over the eight scans: raising this to 0.45
# drops every recital and keeps every heading whose line the two-column flatten
# did not merge with its neighbour.
_LINE_SHARE = 0.45
# How close a scanned ordinal must be to a real Latin one to be read as it.
# Measured against the 55 ordinal forms these eight scans actually print: 0.74
# reads 52 of them and misreads none. Below 0.70 "Ricardi" starts matching
# "tricesimo"; above 0.80 the "Jecundo"/"odfavo" class is lost again.
_ORDINAL_FLOOR = 0.74
# The book's own running head, which it prints on every page of itself:
# "Calendarium Inquis' post Mortem".
TITLE_RE = re.compile(r"(?i)calendari\w*\s+inquis")
# What makes a volume this book, measured over all 314 downloaded volume texts.
# TWO signals are needed and neither would do alone.
#
# The running head separates the books outright: the eight scans in this
# directory carry it 79 to 381 times and no other volume in the corpus carries
# it more than 6.
#
# The section headings then say whether this scan can be READ. A count alone
# cannot: `excerpta-e-rotulis-finium-in-turri` and its two fellow scans are a
# different Record Commission book that heads its sections the same way ("Anno
# 36 Hen. III.") and they yield 18, 25 and 26 headings, more than the 14 of the
# Calendarium scan that yields fewest. The running head refuses those three,
# and the heading count refuses `india.history.resource.74625`, which carries
# the running head 79 times but parses no heading at all, being the Record
# Commission's Calendars of Proceedings in Chancery bound with a fragment of
# this one. Read by this module it would yield nothing; read as a calendar it
# yields its 17 entries, so it is left to that reader.
#
# The seven readable scans hold 14 to 59 headings, so both floors sit clear of
# both edges by a wide margin.
MIN_TITLE_HEADS = 20
MIN_HEADINGS = 10


def is_escheat(text: str) -> bool:
    """Is this volume the Record Commission's Calendarium, and readable as it?

    Asked of the text and not of the directory or the title, the way
    `etl.aalt.reader.edition` asks every other edition, because the directory
    holds a volume that is not this book."""
    return (len(TITLE_RE.findall(text)) >= MIN_TITLE_HEADS
            and len(headings(text)) >= MIN_HEADINGS)

# Latin ordinals: the tens, which the units are added to ("vicesimo secundo" is
# 22), and the units, which are etl.aalt.parse_latin's own table rather than a
# second copy of it. Only the simple words are taken from there - that module's
# run-together compounds ("terciodecimo") are not how this book sets them.
# "viginti" is the CARDINAL twenty, not the ordinal, and volume IV's editors
# print it in two headings where the rest of the book prints "vicesimo".
_TENS = {"vicesimo": 20, "vigesimo": 20, "viginti": 20, "tricesimo": 30,
         "quadragesimo": 40, "quinquagesimo": 50}
_UNITS = {w: n for w, n in ORDINALS.items() if n <= 12 and len(w) < 11}


def fold(word: str) -> str:
    """A scanned Latin ordinal reduced to the letters that carry its meaning.

    Every substitution here is one the scanner actually makes in these eight
    volumes, and each is undone the same way for every word rather than
    per-word, so nothing is spelled twice:

      f, J   the printed LONG S ("vicefimo", "Jecundo" for vicesimo, secundo)
      dt df  the ct of octavo ("odtavo", "odfavo")
      g      the q of quadragesimo, where the tail of the q closed up
      -a -e  the case ending, which varies with the grammar the editors used
             ("tricesima nono" and "tricesimo nono" are the same year)

    `di` is deliberately NOT one of the ct pairs, though "odiavo" would want
    it: every Latin genitive in this book ends in -di, so folding it turned
    SECUNDI into "secunct" and cost the king's own ordinal in every heading of
    volumes III and IV.
    """
    w = (word or "").lower()
    for a, b in (("í", "i"), ("ó", "o"), ("è", "e"),
                 ("é", "e"), ("ü", "u"), ("à", "a")):
        w = w.replace(a, b)
    w = re.sub(r"[^a-z]", "", w)
    # the ct pairs BEFORE the long s: "odfavo" folded f to s first became
    # "odsavo", which no pair matches, so the heading of 38 Edward III read 30
    w = re.sub(r"(dt|df|tt|ft)", "ct", w)
    w = w.replace("f", "s").replace("j", "s")
    if w[:1] == "g":
        w = "q" + w[1:]
    return re.sub(r"[aeiou]$", "o", w)


def _nearest(word: str) -> int | None:
    """The Latin ordinal this scanned word is, or None if it is not one."""
    w = fold(word)
    if len(w) < 3:
        return None
    best, score = None, 0.0
    for table in (_TENS, _UNITS):
        for known, value in table.items():
            ratio = difflib.SequenceMatcher(None, known, w).ratio()
            if ratio > score:
                best, score = value, ratio
    return best if score >= _ORDINAL_FLOOR else None


def ordinal_value(words) -> int | None:
    """The number one or two Latin ordinal words name.

    Two words are added when the first is a ten and the second a unit, which is
    how the book sets everything from 11 to 59: "decimo quinto" is 15,
    "vicesimo secundo" 22, "quadragesimo nono" 49. Anything else is the first
    word alone, so a heading whose second word is unreadable still yields a
    year - wrongly, if the lost word was a unit, which is why `sections` then
    requires the years to ascend and drops any that does not."""
    values = [v for v in (_nearest(w) for w in words if w) if v]
    if not values:
        return None
    if len(values) >= 2 and values[0] >= 10 and values[1] < 10:
        return values[0] + values[1]
    return values[0]


def _roman(text: str | None) -> str | None:
    """A scanned roman ordinal, with the letters the scanner confuses for I put
    back: "EDW.]V." is IV, "EDWARDI IIL" is III, "EDW.L" is I, "RIC. IL" is II.

    L is read as I here and nowhere else. It is a real numeral, 50, but no king
    of England has a fiftieth ordinal, so in this one position it can only be a
    misread stroke - the same reasoning etl.aalt.reigns.ROMAN_ORDINALS uses.
    Returns None rather than a guess when nothing legible is left."""
    if not text:
        return None
    out = re.sub(r"[LlIij1\]|!\[]", "I", text.strip(". ").upper())
    return out if out and set(out) <= set("IV") else None


def _line_of(text: str, start: int, end: int) -> str:
    left = text.rfind("\n", 0, start) + 1
    right = text.find("\n", end)
    return text[left:right if right >= 0 else len(text)]


_HOUSE_OF_WORD = {"edw": "edward", "ed": "edward", "hen": "henry",
                  "ric": "richard"}
_ROMAN_OF_N = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII"}


def headings(text: str) -> list[dict]:
    """Every section heading the volume prints, in the order it prints them.

    Each is `{at, regnal, house, roman, raw}`: the position, the regnal year,
    the king's house where the heading names one, his ordinal where the scan
    left one, and the printed line itself. The reign is NOT settled here - that
    needs the whole sequence, and `sections` does it."""
    found = []
    for m in HEAD_RE.finditer(text):
        if not (m.group("esc") or m.group("house")):
            continue                     # neither the marker nor a king
        line = _line_of(text, m.start(), m.end())
        if len(m.group(0)) < _LINE_SHARE * len(line.strip()):
            continue                     # inside an entry, so not a heading
        before = m.start() - (text.rfind("\n", 0, m.start()) + 1)
        if _OBIIT_RE.search(line[:before]):
            continue                     # "qui obiit anno 42 Edw. III"
        regnal = (int(m.group("num")) if m.group("num")
                  else ordinal_value([m.group("w1"), m.group("w2")]))
        if not regnal or not 1 <= regnal <= 60:
            continue
        house = _HOUSE_OF_WORD.get((m.group("house") or "")[:3].lower())
        roman = _roman(m.group("rom"))
        if not roman and m.group("kw"):  # "RICARDI SECUNDI": the king's own
            roman = _ROMAN_OF_N.get(_nearest(m.group("kw")))  # ordinal is a WORD
        found.append({"at": m.start(), "regnal": regnal, "house": house,
                      "roman": roman, "raw": " ".join(line.split())[:110]})
    return found


# --- what the volume says it covers ----------------------------------------

# The volume's own statement of its kings, which it prints on one line under
# the title, in one of two forms:
#
#     TEMPORIBUS REGUM HEN.III. ED.I. & ED.II.        (volumes I, III, IV)
#     TEMPORE REGIS EDWARDI III.                      (volume II, one king)
#
# Only THAT line is read. The front matter also lists the other three volumes
# of the set and so names every king in it: read as a window rather than a
# line, volume II declared Edward I as well as Edward III, and Edward I is the
# earlier king, so the candidate list began at the wrong one.
_TITLE_LINE_RE = re.compile(r"(?im)^.*\bTEMPOR[EI]\w*\s+REG(?:UM|IS)\b.*$")
_TITLE_KING_RE = re.compile(
    r"(?i)\b(ED[WB]?|HEN|RIC)[A-Z]*\.?\s*([IVX\]L1lij|!]{1,5})\b\.?")
# How far into a scan that line is. It is on the title page, which is the first
# leaf after the scanning house's own boilerplate.
_TITLE_WINDOW = 40_000


def declared_reigns(text: str) -> list[str]:
    """The kings this volume says it holds, in order, from its own title page.

    One statement, and one statement is one scan away from nonsense - the same
    caution `etl.aalt.reader.printed_range` states about title pages. So this is
    never used alone: `sections` takes it as the candidate list and then makes
    the headings and the order of the book agree with it."""
    line = _TITLE_LINE_RE.search(text[:_TITLE_WINDOW])
    if not line:
        return []
    seen: list[str] = []
    for m in _TITLE_KING_RE.finditer(line.group(0)):
        house = _HOUSE_OF_WORD.get(m.group(1)[:3].lower())
        code = reigns.reign_named(house or "", _roman(m.group(2)))
        if code and code not in seen:
            seen.append(code)
    return seen


def printed_range(text: str) -> tuple:
    """(first year, last year) this volume states it covers.

    The kings on the title page, turned into years by the accession table, the
    way every other volume in this package is asked what it covers. A row dated
    outside this is wrong by construction and `etl.aalt.reader.outside` will
    say so.

    (None, None) when the title page is unreadable, because a guessed range
    would gate real rows out."""
    declared = declared_reigns(text)
    if not declared:
        return None, None
    lo = min(y for y in (reigns.accession_year(r) for r in declared) if y)
    hi = max(y for y in (reigns._end_year(r) for r in declared) if y)
    return (lo, hi) if lo <= hi else (None, None)


def _house_reigns(house: str, declared: list[str]) -> list[str]:
    """The reigns of one house that this volume might be in, in reign order."""
    order = [r for r in reigns.REIGN_ORDER if reigns.HOUSE_OF.get(r) == house]
    within = [r for r in order if r in declared]
    return within or order


def _holds(reign: str, regnal: int) -> bool:
    """Did this king ever reach this regnal year? etl.aalt.reigns answers by
    refusing to date one he did not."""
    return reigns.reign_year(reign, regnal, None) is not None


# How low a regnal year must fall to be a new king's rather than a misread.
# A reign begins at 1, and the first section of a new king that these scans
# actually preserve is at worst his third (volume IV loses Edward IV's first
# two). A drop that lands above this is not a coronation: volume II reads "anno
# triesfime odfavo" (38 Edward III) as 30 and volume II's other scan reads
# "quadragefimo fapiimo" (47) as 40, because the second word of the ordinal was
# lost and the first stands alone. Both drop from a higher year and neither
# begins anything.
RESET_CEILING = 6


def runs(found: list[dict], declared: list[str] | None = None) -> list[list[dict]]:
    """Headings grouped into the sections of one king, in document order.

    The book is chronological, so the regnal years ascend inside a reign and
    RESET when the next king begins. That reset is what separates Edward I's
    "Anno 12" from Edward II's in volume I, and it is read off the sequence
    rather than off either page, because neither page's numeral survived.

    A misread year must not be allowed to look like a coronation, and three
    things together stop it. The year has to land at `RESET_CEILING` or below;
    the heading after it has to ascend from it; and the volume has to DECLARE a
    second king of that house for it to reset into. Volume II declares one king
    only, Edward III, so when its "anno Doctoes tertio" (13) came back as 3, a
    reset there was impossible by the book's own title page - and that mattered,
    because reading it as one left the fifteen sections after it, 1341 to 1361,
    with no reign at all.

    A heading that fails those tests is `suspect`. It becomes a section of its
    own carrying no reign, so the entries under it are undated - never merged
    into the section above, which would give them a year the book does not."""
    houses = [reigns.HOUSE_OF.get(r) for r in (declared or [])]
    multi = {h for h in houses if h and houses.count(h) > 1} if declared else None
    out: list[list[dict]] = []
    live: list[dict] | None = None
    anchor: dict | None = None
    for i, head in enumerate(found):
        if anchor and head["house"] in (None, anchor["house"]) \
                and head["regnal"] >= anchor["regnal"]:
            # a later year of the same king - or the SAME year again, because
            # a heavy year is printed in two halves and both are headed:
            # "Prima pars escaet' de anno quadragesimo nono Edw. III." and
            # "Secunda pars ... nono Edw. III." Read as a drop, the second half
            # of five such years was left undated.
            live.append(head)
            anchor = head
            continue
        changed = bool(anchor) and bool(head["house"]) \
            and head["house"] != anchor["house"]
        nxt = next((h for h in found[i + 1:]
                    if h["house"] in (None, head["house"])), None)
        low = (head["regnal"] <= RESET_CEILING
               and (nxt is None or nxt["regnal"] > head["regnal"]))
        house = head["house"] or (anchor or {}).get("house")
        if anchor is None or changed or (low and (multi is None
                                                  or house in multi)):
            head["reset"] = bool(anchor) and not changed
            live = [head]
            out.append(live)
            anchor = head
        else:
            head["suspect"] = True
            out.append([head])         # its own section, and `live` stands
    return out


def sections(text: str) -> list[dict]:
    """The volume's headings with a reign settled on each, or none settled.

    The three witnesses of the module docstring. The HOUSE is read off each
    heading. The candidate kings of that house come from the TITLE PAGE. And
    DOCUMENT ORDER, through `runs`, says which of them a section belongs to.

    Two facts then narrow the candidates to one. A king cannot hold a regnal
    year he never reached, so the highest year in a run rules out every king
    who died before it - only Edward III reached a fifty-first year, which
    settles volume II without a legible numeral anywhere in it. And the book
    runs forward, so a run cannot belong to a king earlier than the one before
    it, which is `etl.aalt.reigns.is_forward`.

    The heading's own roman ordinal is preferred whenever it names a king those
    two allow, because the page's own word should win when it is legible. It is
    ignored when it does not, because it is the token the scanner destroys.

    Where they cannot be made to agree the run carries no reign, and every
    entry under it is left undated rather than dated by a guess."""
    declared = declared_reigns(text)
    found = headings(text)
    settled: list[dict] = []
    current: str | None = None
    for run in runs(found, declared):
        house = next((h["house"] for h in run if h["house"]), None)
        top = max(h["regnal"] for h in run)
        if run[0].get("suspect"):
            settled.append({**run[0], "reign": None})
            continue                               # a year we could not read
        if house is None and not run[0].get("reset"):
            # "Escaet' de Anno Primo." names no king, so it continues the one
            # the section above it named
            reign = current if current and _holds(current, top) else None
        else:
            house = house or reigns.HOUSE_OF.get(current or "")
            allowed = [r for r in _house_reigns(house, declared)
                       if _holds(r, top) and (current is None
                                              or reigns.is_forward(r, current))]
            if run[0].get("reset") and current in allowed:
                # the years went back to the beginning, so the king changed:
                # whatever the page's numeral says. Volume I prints Edward II's
                # own sections "Edw. i.", and trusting that held 5,000 entries
                # in Edward I, twenty years early.
                allowed = allowed[allowed.index(current) + 1:]
            votes = [reigns.reign_named(house, h["roman"]) for h in run]
            stated = [v for v in votes if v and v in allowed]
            reign = stated[0] if stated else (allowed[0] if allowed else None)
        if reign:
            current = reign
        for head in run:
            settled.append({**head, "reign":
                            reign if _holds(reign or "", head["regnal"]) else None})
    return sorted(settled, key=lambda h: h["at"])


# --- the counties the right-hand column prints ------------------------------

# The county abbreviations this book uses, Latin and heavily contracted, mapped
# to the one authoritative county vocabulary in etl.counties. They are here and
# not there because they are a fact about THIS book's printing, the way
# etl.aalt.parse_latin's month spellings are a fact about the Latin rolls;
# etl/tests/test_parse_escheat.py holds every value below to etl.counties, so
# the two can never drift.
#
# etl.counties.resolve cannot be used on them: it derives its misreadings from
# the ENGLISH printed indexes, so it reads "Kanc'" (Kent) as Lancashire,
# "Wigor'" (Worcester) as Wigtownshire and "London" as Londonderry. A wrong
# county is worse than none.
#
# "London'" is deliberately absent. The City had its own escheator and was not
# a shire, etl.counties agrees it is not one of the 39, and the printed token
# is kept in `raw_location_text` either way.
COUNTY_FORMS = {
    "lincoln": "Lincolnshire", "essex": "Essex", "ebor": "Yorkshire",
    "wiltes": "Wiltshire", "somerset": "Somerset", "norfolc": "Norfolk",
    "devon": "Devon", "oxon": "Oxfordshire", "bucks": "Buckinghamshire",
    "salop": "Shropshire", "berks": "Berkshire", "suffolc": "Suffolk",
    "bedford": "Bedfordshire", "lancastr": "Lancashire", "dorset": "Dorset",
    "gloucestr": "Gloucestershire", "hereford": "Herefordshire",
    "northumbr": "Northumberland", "cantabr": "Cambridgeshire",
    "leicestr": "Leicestershire", "sussex": "Sussex", "cumbr": "Cumberland",
    "kanc": "Kent", "warr": "Warwickshire", "stafford": "Staffordshire",
    "wigorn": "Worcestershire", "notting": "Nottinghamshire",
    "derb": "Derbyshire", "hertford": "Hertfordshire", "cornub": "Cornwall",
    "surr": "Surrey", "midd": "Middlesex", "huntingdon": "Huntingdonshire",
    "northton": "Northamptonshire", "southton": "Hampshire",
    "cestr": "Cheshire", "hibern": "Ireland", "rotland": "Rutland",
    "westmorland": "Westmorland",
}
# Words that end in an apostrophe in the right-hand column and are NOT counties:
# the column head, the editors' own abbreviations, and forenames caught by the
# same shape. Listed so they are refused outright rather than fuzzily matched
# onto a county they happen to resemble.
_NOT_A_COUNTY = {
    "num", "convent", "forest", "hundr", "hundred", "inquis", "inq", "ing",
    "north", "south", "thom", "tho", "henr", "will", "robert", "roger",
    "walter", "eliz", "eliza", "joh", "ric", "edw", "hen", "abb", "priorat",
    "maner", "terr", "ten", "feod", "extent", "reddit", "villa", "eccl",
    "capell", "advoc", "acr", "prat", "bosc", "mess", "messuag", "car",
    "caruc", "virgat", "bovat", "molend", "pars", "part", "com", "regis",
    "domin", "milit", "cur", "custod", "honor", "baron", "castr", "capit",
}
# The county sits at the right edge, contracted with an apostrophe and closed
# with a stop: "- Lincoln'." , "Ebor'," , "SEbor'.".
_COUNTY_RE = re.compile(r"\b([A-Z][A-Za-zÀ-ſ]{2,13})['’][.,;:]")
# How close a scanned county token must be to a printed form to be read as it.
# Higher than the ordinal floor because there are 39 candidates and they are
# short: at 0.80 "Northton" and "Southton" - the same word but for one letter,
# and two different counties - stay apart, and the scanner's own "Nortliton",
# "Somerfer" and "Dorfer" still land.
_COUNTY_FLOOR = 0.80


def county_of(token: str) -> str | None:
    """The historic county a printed abbreviation names, or None.

    Folded through the same long-s rule as the ordinals, because the column
    prints "Effex'", "Suffex'" and "Glouceftr'" for Essex, Sussex and
    Gloucestershire."""
    key = re.sub(r"[^a-z]", "", (token or "").lower().replace("f", "s"))
    if not key or key in _NOT_A_COUNTY:
        return None
    if key in COUNTY_FORMS:
        return COUNTY_FORMS[key]
    best, score = None, 0.0
    for form, name in COUNTY_FORMS.items():
        ratio = difflib.SequenceMatcher(None, form, key).ratio()
        if ratio > score:
            best, score = name, ratio
    return best if score >= _COUNTY_FLOOR else None


def counties_in(text: str, limit: int = 0) -> list[str]:
    """Every county named in a block of the right-hand column, in order and
    without repeats. An inquisition covering land in three shires prints three,
    and all three are the record.

    `limit` caps the joined length in characters, dropping whole counties from
    the end rather than cutting one in half: etl/verify.py holds
    raw_location_text under 80 and a sliced name would be a county that does
    not exist."""
    out: list[str] = []
    for m in _COUNTY_RE.finditer(text):
        name = county_of(m.group(1))
        if not name or name in out:
            continue
        if limit and len(", ".join(out + [name])) > limit:
            break
        out.append(name)
    return out


# --- the rows ---------------------------------------------------------------

# An entry opens with its number in the margin and the deceased's name in SMALL
# CAPITALS: "151. BARTH'US DE ACRE DE NORWICO PRO ABBATE DE LANGELE."
#
# The NAME is what an entry is found by here, not the number, and that is the
# difference between reading a quarter of this book and reading most of it. The
# scan does not always keep the two printed columns side by side: often it reads
# the narrow marginal number column as a block of its own, so a page arrives as
# "13. \n 14. \n 15. \n 19." on one run of lines and the names on another, and
# the number that belongs to a name is nowhere near it. Anchored on the number,
# one section of volume III yielded 29 entries where the page numbers them to
# 164. Anchored on the name it yields most of them, and the number is attached
# when it did survive next to its name.
#
# A name is a run of capitalised words on ONE line - small capitals come back
# from the scanner half-lowercased ("Jon'es ParernosTeER", "Rogertus ritius
# THom#z BusrTarp"), so the test is the SHAPE of the run and not its case. Runs
# are not allowed to cross a line, because the county column is a stack of
# capitalised words too and a run that crossed lines swallowed it.
_WORD_RE = re.compile(r"[A-Za-zÀ-ſ][A-Za-zÀ-ſ'’ÆæŒœ]*")
# How many capitalised words make a name, and how many of them must be strongly
# capitalised. "Alneburgh maner' extent'" is a holding and opens with one
# capital; "Wilv'us Corser DOMINUS DE CHADDESLYE" is a name.
_MIN_WORDS, _MIN_STRONG = 2, 2
# A word is strongly capitalised when at least two of its letters are, and at
# least half of them. That admits every small-capital form the scanner produces
# and refuses the ordinary place names of the left-hand column.
_MIN_UPPER = 2
# An entry's number, where the scan did keep it beside the name - on the SAME
# printed line, which is the only place it means this name. A number on the
# line above is the de-columned margin, a stack of numbers belonging to entries
# further down the page, and attaching one would be a citation to the wrong
# document.
_NUMBER_RE = re.compile(r"(?:^|[\s|(\[])(\d{1,3})\s*[.,:;«]\s*$")
_NUMBER_REACH = 14
# A name that wraps onto the next line arrives as two runs ("...DE ASSIGNACOE
# DOTIs ALIctr" / "UXORIS EJus"). They are rejoined when the gap between them is
# short and holds no sentence stop, because a stop is what ends an entry's
# heading - including the "49." that opens the next one.
_WRAP_GAP = 40
_STOPS = ".:;"
# A row's text is capped so a missed entry head cannot swallow a page. The
# longest real entry in these volumes (a tenant-in-chief with land in nine
# counties) runs to about 900 characters.
MAX_ENTRY_CHARS = 1200
# etl/verify.py check_column_integrity: raw_location_text under 80 characters
# and raw_date_text under 120, both without newlines.
_MAX_LOCATION, _MAX_RAW_DATE = 79, 119


# Each volume closes with its own INDEX LOCORUM and INDEX NOMINUM, and they are
# a third of the book. They are set the same way the calendar is - a name, then
# a list of numbers - so every line of them reads as an entry: unbounded, the
# back matter of volume III alone added 3,180 rows, all of them dated to
# whatever the last section heading had been. The index announces itself, and
# it runs its own title as a head on every page of itself, so the first of the
# 40 to 210 occurrences in each of these scans is where the calendar stops.
_INDEX_RE = re.compile(r"(?i)\bindex[.:,;\s]*(?:locorum|nominum|rerum|personarum)")
# Volume IV closes its calendar with an APPENDIX of inquisitions that is not in
# the sequence at all: "Appendix. INQUISITIONES TEMPORE REGIS EDWARDI III.",
# and it runs from Edward III to James I, four reigns past the volume's own
# covers. It sits after the last section heading, Richard III's, so unbounded
# it fell inside it: 1,147 rows of Edward III, Henry VII, Elizabeth and James I
# were being dated to 1484. It announces itself and is stopped here.
#
# The appendix is NOT read. Its sections are headed differently ("Anno 1 Edw.
# III."), most of its years lie outside the volume's printed range and would be
# gated out anyway, and reading it would take its own pass. Leaving it out
# loses records; dating it to Richard III would have invented them.
_APPENDIX_RE = re.compile(r"(?im)^\W*appendix\b")


def calendar_end(text: str, after: int = 0) -> int:
    """Where the calendar stops and the volume's back matter begins.

    `after` is where the calendar is known to have started, so a word in the
    front matter cannot end the book before it has begun."""
    ends = [m.start() for pattern in (_INDEX_RE, _APPENDIX_RE)
            if (m := pattern.search(text, after))]
    return min(ends) if ends else len(text)


def _strong(word: str) -> bool:
    """Is this word set in capitals, however the scanner mangled the case?"""
    letters = [c for c in word if c.isalpha()]
    upper = sum(1 for c in letters if c.isupper())
    return (len(letters) >= 2 and upper >= _MIN_UPPER
            and upper * 2 >= len(letters))


def _line_runs(line: str, offset: int) -> list[tuple]:
    """(position, text) for every run of capitalised words in one line."""
    out, run, strong = [], [], 0
    for m in _WORD_RE.finditer(line):
        if m.group(0)[:1].isupper():
            run.append(m)
            strong += _strong(m.group(0))
            continue
        if len(run) >= _MIN_WORDS and strong >= _MIN_STRONG:
            out.append((offset + run[0].start(),
                        line[run[0].start():run[-1].end()]))
        run, strong = [], 0
    if len(run) >= _MIN_WORDS and strong >= _MIN_STRONG:
        out.append((offset + run[0].start(),
                    line[run[0].start():run[-1].end()]))
    return out


def entry_heads(text: str) -> list[tuple]:
    """(position, number or None, name) for every entry this block opens.

    The number is None wherever the scan lost the marginal column, which is
    often. That is recorded as None and never filled in by counting, because
    the number is the archival reference and a counted one would be a citation
    to a document that may not be there."""
    runs: list[tuple] = []
    offset = 0
    for line in text.split("\n"):
        for at, found in _line_runs(line, offset):
            gap = text[runs[-1][0] + len(runs[-1][1]):at] if runs else ""
            if runs and len(gap) <= _WRAP_GAP and not set(gap) & set(_STOPS):
                runs[-1] = (runs[-1][0], runs[-1][1] + " " + found)
            else:
                runs.append((at, found))
        offset += len(line) + 1
    out = []
    for at, found in runs:
        line_at = text.rfind("\n", 0, at) + 1
        before = text[max(line_at, at - _NUMBER_REACH):at]
        number = _NUMBER_RE.search(before)
        out.append((at, int(number.group(1)) if number else None,
                    " ".join(found.split())))
    return out


def parse_text(text: str, identifier: str | None = None,
               reign: str = "auto") -> list[dict]:
    """Every index row this volume prints, in the order it prints them.

    `reign` is accepted for the router's sake and used only as the fallback the
    volume's own title page cannot supply: the reign of a row comes from the
    section it stands in, never from a caller's guess, because a single volume
    of this book covers up to four kings."""
    marks = sections(text)
    if not marks:
        return []
    stop = calendar_end(text, marks[0]["at"])
    marks = [m for m in marks if m["at"] < stop]
    rows: list[dict] = []
    bounds = [m["at"] for m in marks[1:]] + [stop]
    for i, mark in enumerate(marks):
        # from the END of the heading's line: the heading is set in capitals
        # and is itself a run of them, so it read as the section's first entry
        opens = text.find("\n", mark["at"]) + 1 or mark["at"]
        block = text[min(opens, bounds[i]):bounds[i]]
        code = mark["reign"] or (reign if reign in reigns.KNOWN_REIGNS else None)
        year = reigns.reign_year(code, mark["regnal"], None) if code else None
        heads = entry_heads(block)
        for j, (at, number, name) in enumerate(heads):
            end = heads[j + 1][0] if j + 1 < len(heads) else len(block)
            body = " ".join(block[at:min(end, at + MAX_ENTRY_CHARS)].split())
            shires = counties_in(block[at:end], _MAX_LOCATION)
            king = reigns.KING_NAMES.get(code, "")
            rows.append({
                "source": "ia",
                # the reference this record is cited by: regnal year and the
                # number in the margin, which is what the modern class list
                # (C 132-C 142) is built on
                "source_ref": (f"{identifier or ''} Esc. {mark['regnal']}"
                               f"{' ' + king if king else ''}"
                               + (f", n. {number}" if number else "")).strip(),
                "source_url": ia_details(identifier) if identifier else None,
                "membrane": None,          # the book cites a year and a number
                "reign": code,
                "regnal_year": mark["regnal"] if code else None,
                # the printed heading, so the evidence for the year is visible
                "raw_date_text": mark["raw"][:_MAX_RAW_DATE] or None,
                # NO entry_date: a regnal year is not a day. See the docstring.
                "entry_date": None,
                "date_confidence": "inferred" if year else "uncertain",
                "year": year,
                "month": None,
                "raw_location_text": ", ".join(shires) or None,
                "act_index": None,
                # already in etl.itemtypes, and what etl.aalt.parse_djvu stamps
                # on the English Inquisitions
                "primary_type": "inquisition",
                "has_warranty": False,
                "entry_text": body,
                "entry_number": number,
                "index_name": name,
            })
    return rows


def parse_file(path: str, identifier: str | None = None,
               reign: str = "auto") -> list[dict]:
    ident = identifier or os.path.splitext(os.path.basename(path))[0].replace(
        "_djvu", "")
    with open(path, encoding="utf-8", errors="replace") as f:
        return parse_text(f.read(), identifier=ident, reign=reign)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.aalt.parse_escheat", description=__doc__,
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
