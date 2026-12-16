"""Read the Latin editions, where the date is inside the sentence.

The English calendars print a date and a place in the margin, and the whole
parser rests on that column. The earliest volumes are not calendars at all:
the Record Commission and the early Public Record Office printed the rolls in
full Latin, and the date sits in the witness clause that closes each writ.

    Teste apud Westmonasterium, xxx die Octobris, anno regni nostri ij.
    Teste me ipso, apud Gloucestre, xxviij die Decembris, anno regni nostri j.
    Teste ut supra.

So this reads what those volumes actually offer: the day as a Roman numeral
(with the medieval final j, xxviij for 28), the month in Latin, the place after
"apud", and the regnal year where the clause states one. "Teste ut supra"
means what it says, the witness and the date of the one before, which is the
same inheritance the English volumes use for "The like".

This matters because it is where the gaps are. The Patent Rolls lack 61 years
in this corpus and the Close Rolls stop at 1395 and start at 1272; the volumes
covering those years exist, and are Latin.

    python3 -m etl.aalt.parse_latin <text> --reign hen3
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys

from etl import jdate
from etl.aalt.reigns import reign_switches, reign_year, seed_reign
from etl.urls import ia_details

# Latin months as the volumes spell them, with the misreadings the scanner
# reliably makes: "maii" comes back as "mail" and "mali" often enough to be
# worth naming rather than losing 10 entries a volume to.
MONTHS = {
    "januarii": 1, "februarii": 2, "marcii": 3, "martii": 3, "aprilis": 4,
    "maii": 5, "mail": 5, "mali": 5, "junii": 6, "julii": 7, "augusti": 8,
    "septembris": 9, "octobris": 10, "novembris": 11, "decembris": 12,
}
# More misreadings of a month, read only beside a numeral day in a writ's own
# witness clause, and only where `DATE_RE` reads no date at all
# (`clause_misread_date`). On the served corpus of 30 November 2026, 438
# undated Latin writs held a numeral day there beside a month `MONTHS` cannot
# read: the bold face's li read as h or U ("vij. die Aprihs"), S as B, F as P,
# c as o or e, u as n or a, m as rn, ri as n, a final i as "!" or L. Each form
# is printed as the scan reads it, case-folded, with the rows it held, and
# names the months it can be read as. "Juhi" is Julii with its li read as h,
# or Junii, so it names both: the parser dates only a form that names one
# month, and etl.latinday a form that names two only where the writs either
# side frame one of them. A form held by one row only is not named, nor one
# whose month is in doubt ("Man": Maii with ii read as n, or Mar'; "Janii":
# Junii or Januarii), nor the editors' bracketed supply ("[Octobris]").
MONTH_MISREADINGS = {
    "janoarii": (1,), "jauuarii": (1,), "januani": (1,), "jannarii": (1,),  # 4 4 2 2
    "pebruarii": (2,), "febraarii": (2,), "febrnarii": (2,),               # 7 3 3
    "febmarii": (2,), "februaiii": (2,),                                   # 2 2
    "march": (3,), "maroii": (3,), "mareii": (3,), "imarcii": (3,),        # 28 6 3 2
    "mardi": (3,),                                                         # 2: ci read as d
    "aprihs": (4,), "apriiis": (4,), "aprius": (4,), "apnlis": (4,),       # 42 5 3 3
    "april": (4,),                                                         # 2
    "mau": (5,),                                                           # 2: ii read as u
    "jnnii": (6,),                                                         # 4
    "jolii": (7,), "jnlii": (7,), "jul'": (7,),                            # 4 2 2
    "august!": (8,), "august": (8,), "augosti": (8,), "augusta": (8,),     # 18 6 3 3
    "aagusti": (8,), "augustl": (8,), "angusti": (8,),                     # 2 2 2
    "beptembris": (9,), "septembns": (9,), "septerabris": (9,),            # 9 2 2
    "ootobris": (10,), "octebris": (10,), "octobria": (10,),               # 6 3 3
    "oetobris": (10,), "octobhs": (10,), "cctobris": (10,),                # 2 2 2
    "uctobris": (10,),                                                     # 2
    "xovembris": (11,), "novembria": (11,), "noyembris": (11,),            # 4 3 3
    "noverabris": (11,), "novenibris": (11,),                              # 2 2
    "deoembris": (12,), "decerabris": (12,), "decernbris": (12,),          # 6 2 2
    "deeembris": (12,),                                                    # 2
    # Julii or Junii: the li (or the ni) of the bold face read as h or U
    "juhi": (6, 7), "juui": (6, 7), "jimii": (6, 7),                       # 41 8 2
    "juiiii": (6, 7), "juuii": (6, 7),                                     # 2 2
}
# Misreadings of the day's NUMERAL, read only in a writ's own witness clause
# beside a month `MONTHS` reads, and only where no reading above dates the
# writ (`clause_misread_numeral`). On the served corpus of 30 November 2026,
# 437 undated Latin writs printed "die" in their own clause beside a day the
# parser could not read, and 160 of them a numeral the scan had misread in
# one of three ways: the bold x read as z ("xzvj die Julii", "ziiij"), a v
# read as y ("yij", "xyj") and the final j read as "]" ("xv]", "ii]"). 8 of
# 8 such clauses found on the cached leaf images print the reading named
# here (leaf 408 of the Patent Rolls 1225-32 prints "xix die Augusti" where
# the text reads "xiz"; leaf 532 "xvj" for "xv]"; leaf 239 "xvj" for "xyj").
# Each form is printed as the scan reads it, case-folded, with the rows it
# held, and names the numeral it reads as. A form held by one row only is
# not named, nor one ending in y: a final y is a v ("xxy" for xxv on leaf
# 330) or a j ("viy" for vij), two days four or five apart that the writs
# either side cannot choose between ("xy", "xxy", "y", "viy": 17 rows).
NUMERAL_MISREADINGS = {
    "yj": "vj", "yiij": "viij", "yij": "vij", "xyj": "xvj",                # 9 6 5 3
    "xxyj": "xxvj", "xxyij": "xxvij",                                      # 3 2
    "z": "x", "zj": "xj", "zij": "xij", "ziij": "xiij", "ziiij": "xiiij",  # 4 2 2 3 3
    "zix": "xix", "ziz": "xix", "xiz": "xix", "zviij": "xviij",            # 2 2 4 2
    "xzj": "xxj", "xzij": "xxij", "xziiij": "xxiiij", "xzv": "xxv",        # 2 3 2 2
    "zxv": "xxv", "xzvj": "xxvj", "zxvj": "xxvj", "xzvij": "xxvij",        # 2 3 2 3
    "zzvij": "xxvij", "zzviij": "xxviij", "zxviij": "xxviij",              # 3 2 2
    "xzix": "xxix", "zxix": "xxix", "xzx": "xxx", "zzz": "xxx",            # 3 3 2 2
    "ii]": "iij", "iii]": "iiij", "xv]": "xvj", "xxii]": "xxiij",          # 3 2 5 3
}
_ROMAN = {"i": 1, "j": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
# The volumes write the regnal year as a numeral or as a word, and mix the two
# on facing pages: "anno regni nostri ij" and "anno regni nostri primo".
ORDINALS = {
    "primo": 1, "secundo": 2, "tercio": 3, "tertio": 3, "quarto": 4,
    "quinto": 5, "sexto": 6, "septimo": 7, "octavo": 8, "nono": 9,
    "decimo": 10, "undecimo": 11, "duodecimo": 12, "terciodecimo": 13,
    "quartodecimo": 14, "quintodecimo": 15, "sextodecimo": 16,
    "septimodecimo": 17, "octavodecimo": 18, "nonodecimo": 19,
    "vicesimo": 20, "vicesimoprimo": 21, "tricesimo": 30, "quadragesimo": 40,
    "quinquagesimo": 50,
}

_MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_RE = re.compile(
    rf"\b([ivxlcdmj]{{1,9}})\.?\s*,?\s*die\s+({_MONTH_ALT})\b", re.I)
# The day as a WORD. A clerk who wrote the regnal year as a word wrote the day
# as one too: "Teste comite, apud Farnham, nono die Marcii, anno regni domini
# regis primo." DATE_RE reads only numerals, so on the served corpus of 30
# November 2026 175 undated Latin writs held such a day, in a month MONTHS
# reads, inside their own witness clause (primo 106, secundo 46, tercio and
# tertio 9, nono 6, quarto 5, ...), and `patentrollsreig00sirgoog-00155`'s
# "nono die Marcii" sits between writs of 9 and 11 March 1217. The words are
# ORDINALS, the table the regnal year is read from. Read only as a fallback,
# where no numeral date is printed, and only after the writ's own witness
# clause opens (`clause_word_date`): an ordinal earlier in a writ is a term it
# recites, and the text before a clause can be the tail of the writ above.
_ORD_ALT = "|".join(sorted(ORDINALS, key=len, reverse=True))
WORD_DATE_RE = re.compile(
    rf"\b({_ORD_ALT})\s*,?\s*die\s+({_MONTH_ALT})\b", re.I)
# A numeral day and whatever word follows "die", with the fragment after it
# where the scan broke the month at a line ("Sep- tembris", "Angus ti"):
# `clause_misread_date` reads the word, or the word and that fragment joined,
# only where the table above or `MONTHS` names it exactly.
ANY_DAY_RE = re.compile(
    r"\b([ivxlcdmj]{1,9})\.?\s*,?\s*die\s+([A-Za-z!'\[\]]+)"
    r"(?:-?\s+([a-z]{1,8})\b)?", re.I)
# A numeral-shaped day, the numeral's letters with the scan's z, y and ]
# beside them, and the letters of whatever word follows "die" (none where the
# scan put a figure or a dash there): `clause_misread_numeral` asks only the
# first, and reads it only where `NUMERAL_MISREADINGS` names the numeral and
# `MONTHS` the word.
NUMERAL_DAY_RE = re.compile(
    r"\b([ivxlcdmjzy\]]{1,9})\.?\s*,?\s*die\b\s*([A-Za-z]*)", re.I)
REGNAL_RE = re.compile(
    r"\banno\s+regni\s+(?:nostri|regis|ipsius\s+domini\s+regis)\s+"
    r"([ivxlcdmj]+|[a-z]+)\b", re.I)
PLACE_RE = re.compile(r"\bapud\s+([A-Z][A-Za-z'\-]*(?:\s+[A-Z][A-Za-z'\-]*){0,2})")
# Some volumes never state the regnal year in the writ at all: it stands at
# the head of the page, "19 HENRY III", and every writ under it is assumed to
# share it. Without reading those heads, one volume dated 20 writs of 3,116.
RUNNING_HEAD_RE = re.compile(
    r"\b(\d{1,2})\s+(HENRY|EDWARD|RICHARD|JOHN)\s+([IVX]{1,4})\b")
# A witness clause closes a writ, so it is where one entry ends and the next
# begins. "Teste ut supra" repeats the one before it.
#
# A CHARTER CLOSES DIFFERENTLY. The Patent and Close Rolls witness with
# "Teste"; Rotuli Chartarum gives the charter by the chancellor's hand --
# "Dat per manum H. Cantuariensis archiepiscopi cancellarii nostri, apud
# Westmonasterium, xxv die Julii, anno regni nostri" -- and that clause
# carries the same place and date in the same order. On raw page text --
# this parser's real input -- reading only "Teste" found 73 clauses in a
# volume of 1,499 entries, and with the charter's clause 1,364 (measured
# 20 November 2026 on a CATMuS reading of all 358 cached pages).
#
# A FIGURE WITHDRAWN. The first version of this comment also cited "57 ->
# 804 on the text the corpus stores". That comparison was meaningless: the
# corpus's text is ALREADY SPLIT INTO ENTRIES, so feeding it back through
# split_entries measures nothing about ingest. The 1,499 stored entries
# were not produced by this path.
#
# The loose middle is not laxity, it is the spellings the scan makes. The
# preposition is printed abbreviated and comes back p, p', po, pro and the
# p-with-stroke (U+A753, which \w does not match); "Dat" is read "Dal" and
# "Dai" about as often as itself. The clause is still anchored at both ends
# by Da- and man-, so ordinary prose ("de manu sua", "data est carta")
# does not fire it.
TESTE_RE = re.compile(
    r"\bTest[eiu]b?u?s?\b|\bDa[tli]\s+[p\u00FE\uA751\uA753][\w']*\s+man\w*",
    re.I)
UT_SUPRA_RE = re.compile(r"\but\s+supra\b", re.I)
# Google's scanning boilerplate sits in front of the text and mentions none of
# this; the roll starts at the first witness clause.
MIN_ENTRY_CHARS = 40
# "Teste ut supra" means the date of the writ before, and for a writ or two
# that is exactly what it means. Carried far enough it stops being evidence:
# one undated writ in the chain whose own date we failed to read moves every
# writ after it. Beyond this depth the date is offered as uncertain.
MAX_INHERIT_DEPTH = 5


def roman(value: str) -> int | None:
    """A Roman numeral as the rolls write it, where a final i is written j."""
    s = (value or "").lower().replace("j", "i")
    if not s or any(c not in _ROMAN for c in s):
        return None
    total = 0
    for i, c in enumerate(s):
        n = _ROMAN[c]
        nxt = _ROMAN.get(s[i + 1]) if i + 1 < len(s) else 0
        total += -n if nxt > n else n
    return total or None


# What a scanning house prints in front of a book. None of it is a writ, and
# the first witness clause is where the roll really starts.
BOILERPLATE = ("digital copy of a book", "digitized by google",
               "public domain", "google book search", "usage guidelines")


def _clause_end(text: str, after: int) -> int:
    """Where the witness clause really ends.

    Not at the first period: the day is abbreviated, so "Teste rege apud
    Basing', xj. die Decembris." carries a period in the middle of its own
    date, and stopping there cut the day from its month and left nine writs
    in ten undated. A period that ends a sentence is followed by a capital;
    one that marks an abbreviation is followed by more of the same sentence."""
    i = after
    while True:
        dot = text.find(".", i)
        if dot == -1:
            return len(text)
        j = dot + 1
        while j < len(text) and text[j].isspace():
            j += 1
        if j >= len(text) or text[j].isupper() or text[j] in "[\u2014-":
            return dot + 1
        i = dot + 1


def split_entries(text: str) -> list[str]:
    """One writ per witness clause.

    The clause closes the document, so the text between one clause's end and
    the next is a whole writ with its date at the far end."""
    out, start = [], 0
    for m in TESTE_RE.finditer(text):
        end = _clause_end(text, m.end())
        chunk = text[start:end].strip()
        # the scanned boilerplate wraps across lines, so the phrases only
        # match once the whitespace is flattened
        low = " ".join(chunk.lower().split())
        if len(chunk) >= MIN_ENTRY_CHARS and \
                not any(b in low for b in BOILERPLATE):
            out.append((start, chunk))
        start = end
    return out


def running_heads(text: str) -> list:
    """(position, regnal year) for every page head, in order.

    A head governs everything printed after it until the next one, which is
    how the volumes that never repeat the year inside a writ are read at
    all."""
    return [(m.start(), int(m.group(1))) for m in RUNNING_HEAD_RE.finditer(text)]


def clause_word_date(chunk: str):
    """The day a writ's own witness clause spells as a word, or None.

    A match of WORD_DATE_RE after the LAST witness clause opener in `chunk`
    (TESTE_RE): `split_entries` ends every chunk at its own clause, so the
    last opener is this writ's. A chunk with no opener has no clause to
    read, and an ordinal before the opener is refused: "a primo die Maii"
    is a term the writ recites, and the words before a clause can be the
    end of the writ above ("etc. apud Ware, primo die Julii. De conductu").
    On the served corpus of 30 November 2026, 33 undated Latin rows held a
    word date only there, and none of them is read."""
    openers = list(TESTE_RE.finditer(chunk))
    if not openers:
        return None
    m = WORD_DATE_RE.search(chunk, openers[-1].end())
    if m is None:
        return None
    # A day of two words ("vicesimo octavo die Aprilis", 28 April) is read
    # by its last word alone, 8 April: so a word date after another ordinal
    # is refused, not read. 8 stored Latin entries print the two-word form.
    before = re.search(r"([A-Za-z]+)\W*$", chunk[max(0, m.start() - 30):m.start()])
    if before and before.group(1).lower() in ORDINALS:
        return None
    return m


Misread = collections.namedtuple("Misread", "day months printed end")


def clause_misread_date(chunk: str) -> Misread | None:
    """The numeral day a writ's own clause prints beside a misread month.

    Only the FIRST "<numeral> die <word>" after the last witness clause
    opener is asked, as `clause_word_date` reads only the clause: its word
    must be a form `MONTH_MISREADINGS` names, or, where the scan broke the
    month at a line, the word and the lower-case fragment after it joined
    ("Sep- tembris", "Decern bris") must be a month `MONTHS` reads or a named
    form. -> Misread(day numeral, the months the form names, the printed
    words, where they end), or None. Nothing is read where `DATE_RE` reads a
    date anywhere in the chunk: this is the last of the parser's readings."""
    if DATE_RE.search(chunk):
        return None
    openers = list(TESTE_RE.finditer(chunk))
    if not openers:
        return None
    m = ANY_DAY_RE.search(chunk, openers[-1].end())
    if m is None:
        return None
    word, frag = m.group(2).lower(), m.group(3)
    months, end = MONTH_MISREADINGS.get(word), m.end(2)
    if months is None and frag and frag.islower():
        joined = word + frag
        months = ((MONTHS[joined],) if joined in MONTHS
                  else MONTH_MISREADINGS.get(joined))
        end = m.end(3)
    if not months:
        return None
    return Misread(m.group(1), months, chunk[m.start():end], end)


def clause_misread_numeral(chunk: str) -> Misread | None:
    """The day a writ's own clause prints as a numeral the scan misread.

    Only the FIRST numeral-shaped day after the last witness clause opener
    is asked (`NUMERAL_DAY_RE`), as `clause_misread_date` asks only the
    first: its numeral must be a form `NUMERAL_MISREADINGS` names and the
    word after "die" a month `MONTHS` reads, so one misreading is read in a
    date and never two. Refused inside the editors' bracket ("xiij [or
    xvij] die Augusti": that ] closes their doubt, it is no j). -> Misread(
    the numeral the form reads as, (month,), the printed words, where they
    end), or None. Nothing is read where `DATE_RE` reads a date anywhere in
    the chunk: this is the last of the parser's readings."""
    if DATE_RE.search(chunk):
        return None
    openers = list(TESTE_RE.finditer(chunk))
    if not openers:
        return None
    start = openers[-1].end()
    m = NUMERAL_DAY_RE.search(chunk, start)
    if m is None:
        return None
    numeral = NUMERAL_MISREADINGS.get(m.group(1).lower())
    month = MONTHS.get(m.group(2).lower())
    if numeral is None or month is None:
        return None
    before = chunk[start:m.start()]
    if before.rfind("[") > before.rfind("]"):
        return None
    # A numeral the scan split at a space ("xx yj die Marcii", 26) would be
    # read by its last part (vj, 6): the word before must not be numeral-
    # shaped too. An independent review's probe; none of the 72 written on
    # 30 November 2026 stands so. The WHOLE word before is asked: in "apud
    # Rading'y zzz die Marcii" the scan read the comma after the place as y,
    # and its last letters alone would refuse a day the page prints (xxx).
    prev = before.split()[-1:]
    if prev and re.fullmatch(r"[ivxlcdmjzy\]]+[.,]?", prev[0], re.I):
        return None
    return Misread(numeral, (month,), chunk[m.start():m.end()], m.end())


def dated(reign: str, regnal: int | None, month: int | None,
          day: int | None) -> tuple:
    """(year, ISO date or None) for a clause's day and month under the
    regnal year: the arithmetic `read_entry` dates by, and etl.latinday's
    for a misread month the parser cannot choose."""
    # the day is already read out of the witness clause, and the accession
    # month needs it: a regnal year turns over on the anniversary.
    year = reign_year(reign, regnal, month, day) if (regnal and month) else None
    # the shared calendar check, not a day range: 1 to 31 admits 30 February
    date = (jdate.iso(year, month, day)
            if year and month and day and jdate.is_valid(year, month, day)
            else None)
    return year, date


def read_entry(chunk: str, reign: str, regnal_carried: int | None):
    """(entry dict, regnal year to carry on) for one writ.

    A clause that states its regnal year sets it for the writs that follow,
    which is how the volumes work: the year is announced and then assumed."""
    regnal = regnal_carried
    rm = REGNAL_RE.search(chunk)
    if rm:
        word = rm.group(1).lower()
        got = ORDINALS.get(word) or roman(word)
        if got:
            regnal = got
    day = month = raw = None
    dm = DATE_RE.search(chunk)
    if dm:
        day = roman(dm.group(1))
        month = MONTHS.get(dm.group(2).lower())
        raw = dm.group(0)
    else:
        # the day spelled as a word, read only in the writ's own clause
        dm = clause_word_date(chunk)
        if dm:
            day = ORDINALS.get(dm.group(1).lower())
            month = MONTHS.get(dm.group(2).lower())
            raw = dm.group(0)
        else:
            # a numeral day beside a month the scan misread, read only in
            # the writ's own clause and only where the form names one month
            mis = clause_misread_date(chunk)
            if mis is None:
                # a numeral the scan misread beside a month it read, read
                # only in the writ's own clause and only where the form is
                # named
                mis = clause_misread_numeral(chunk)
            if mis is not None and len(mis.months) == 1:
                day, month, raw = roman(mis.day), mis.months[0], mis.printed
    place = None
    pm = PLACE_RE.search(chunk)
    if pm:
        place = pm.group(1).strip()
    year, date = dated(reign, regnal, month, day)
    return {
        "entry_text": " ".join(chunk.split()),
        "entry_date": date,
        # the scan breaks lines mid-phrase, so "xiij \ndie Novembris" is one
        # date and "Turrim \nLondonie" one place: flatten before storing, the
        # way the entry text is flattened
        "raw_date_text": " ".join(raw.split()) if raw else None,
        "raw_location_text": " ".join(place.split()) if place else None,
        # the reign this writ was printed under, so ingest can stamp the right
        # king on a volume that runs past an accession (same key, same meaning
        # as the calendar parser's)
        "reign": reign,
        "regnal_year": regnal,
        "year": year, "month": month,
        # never claim a date the clause did not give: an entry that only says
        # "ut supra" inherits the year, not the day
        "date_confidence": "inferred" if date else "uncertain",
    }, regnal


def parse_text(text: str, reign: str = "auto",
               identifier: str | None = None) -> list[dict]:
    """Every writ a Latin volume holds, in printed order.

    `reign` is where the volume STARTS, not the whole of it; "auto" reads even
    that off the volume's own heads. The same head that carries the regnal
    number carries the king ("19 HENRY III"), and both are read from it through
    the SHARED etl.aalt.reigns rules the calendar parser uses, so a Latin volume
    that runs past an accession dates its later writs against the later king
    instead of mapping every regnal number onto the first one."""
    if reign == "auto":
        # hen3 is the fallback rather than a refusal: every Latin edition in
        # this corpus is Henry III or earlier, and a volume whose heads the
        # scanner lost is still worth reading.
        reign = seed_reign(text) or "hen3"
    out: list[dict] = []
    carried: int | None = None
    heads = running_heads(text)
    head_at = 0
    switches = reign_switches(text, reign)
    switch_at = 0
    depth = 0                          # how far this date has been carried
    for pos, chunk in split_entries(text):
        # the last page head printed before this writ governs it, unless the
        # writ states its own year
        while head_at < len(heads) and heads[head_at][0] <= pos:
            carried = heads[head_at][1]
            head_at += 1
        while switch_at < len(switches) and switches[switch_at][0] <= pos:
            reign = switches[switch_at][1]
            switch_at += 1
        entry, carried = read_entry(chunk, reign, carried)
        if entry["raw_date_text"]:
            depth = 0                  # read from the writ itself
        elif UT_SUPRA_RE.search(chunk) and out and out[-1]["entry_date"]:
            # "Teste ut supra": the date of the one before. Say so, and say
            # how far it has come, because that is what a reader needs to
            # judge it.
            depth += 1
            entry["entry_date"] = out[-1]["entry_date"]
            # The year and month go with the date, always. They are not a
            # second opinion about it: across 541,822 entries that carry both,
            # `year` equals the year of `entry_date` without one exception, so
            # a row holding the date and not the year is simply incomplete.
            # Carrying only `entry_date` left 7,757 confidently dated writs
            # with a NULL year, and every measure this project keys on
            # `entries.year` — the gap report above all
            # (etl.aalt.gapfill.years_held) — cannot see them: the year reads
            # as unheld while the entries sit there dated. Six Latin Close
            # Roll volumes of Henry III went that way. etl.aalt.parse_diplomatic
            # carries both at the same juncture; this is the same rule.
            entry["year"] = out[-1]["year"]
            entry["month"] = out[-1]["month"]
            entry["raw_location_text"] = (entry["raw_location_text"]
                                          or out[-1]["raw_location_text"])
            entry["date_confidence"] = ("inferred" if depth <= MAX_INHERIT_DEPTH
                                        else "uncertain")
            entry["date_carried_from"] = depth
        else:
            depth = 0
        if identifier:                 # provenance, as the calendar parser does
            entry["source"] = "ia"
            entry["source_url"] = ia_details(identifier)
            entry["source_ref"] = identifier
        out.append(entry)
    return out


def parse_file(path: str, reign: str = "auto",
               identifier: str | None = None) -> list[dict]:
    """The identifier defaults to the file's own name, which is how acquire
    stores a volume, so provenance survives without being restated."""
    ident = identifier or os.path.splitext(os.path.basename(path))[0]
    with open(path, encoding="utf-8", errors="ignore") as f:
        return parse_text(f.read(), reign=reign, identifier=ident)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.parse_latin", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("path")
    ap.add_argument("--reign", default="auto")
    ap.add_argument("--sample", type=int, default=4)
    ap.add_argument("--jsonl", default=None)
    args = ap.parse_args(argv)
    rows = parse_file(args.path, reign=args.reign)
    dated = [r for r in rows if r["entry_date"]]
    years = sorted({r["entry_date"][:4] for r in dated})
    print(f"{len(rows)} writs, {len(dated)} dated"
          + (f", {years[0]}-{years[-1]}" if years else ""), file=sys.stderr)
    for r in rows[:args.sample]:
        print(f"  {r['entry_date'] or '----------'} {r['raw_location_text'] or '':22}"
              f" {r['entry_text'][:80]}", file=sys.stderr)
    if args.jsonl:
        with open(args.jsonl, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"wrote {args.jsonl}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
