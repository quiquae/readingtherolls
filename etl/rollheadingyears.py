"""The year a roll's own heading gives: four runs of the Rotuli Chartarum.

On the served corpus of 2026-12-07 the Rotuli Chartarum
(`rotulichartarumi00grea`, 1,499 rows, every one filed under John) held 101
dated rows in a calendar year their roll's own heading refutes, 83 of them in
four runs: the 1 John Fragmenta (rows 421-436, 16 of 16 a year late), the 5
John roll after its first January (rows 920-926 and 981, 8 a year early),
the whole 15 John roll (rows 1406-1438, 22 of 22 a year early) and 16 to 18
John (rows 1439-1499, 36 of 45 one or two years early). The volume prints a
heading at the head of each roll ("ROTULUS Chartarum de anno regni Regis
Johannis primo. Prima Pars. [Incepit annus regni 27 die Maii.]"), and the
stored texts keep fourteen of them; `parse_diplomatic` reads none. Its year
comes from the running heads (`head_years` reads 13 of at least 82 recto
heads, none after 1214) and from the regnal year a clause last stated, so
where a clause's year phrase was cut into the next row nothing corrected the
carried year. Six leaves read on their scans print the heading's year and
never the corpus's
(`docs/review/2026-12-07-the-roll-headings-the-parser-never-read.md`).

This pass reads the headings from the stored rows, in `entry_order`, across
row boundaries: five of the fourteen are cut between two rows ("ROTULUS
Chartarum de anno regni Reg." + "is Johannis primo."), so the rows are read
as one stream. A heading is an anchor ("ROTULUS", "CARTE", "Carte" as these
scans read them), an "anno" within `ANCHOR_TOKENS` words, the year (an
ordinal word, two joined, or a Roman numeral, of John's 18) within
`YEAR_TOKENS` words of it, and after it the roll's apparatus ("Pars",
"Memb.", the editors' "[Incipit annus regni ...]"). A heading followed by
"[Exemplar Rotuli praecedentis]" names the copy of the roll before and
governs nothing, and a heading whose printed "Incipit" day is not the day
`reigns.regnal_start` counts that year from is refused (12 of 12 print it).
A heading governs from the row holding its year, where a dating clause
follows it in that row (the row's stored date is its last act's), else from
the next row, to the next heading.

A dated row is given the one calendar year its stored month and day fall in
under its roll's regnal year N (`reigns.regnal_of_day`, John's years from
Ascension), with N as its regnal year, unmarked (the heading states it):
`entry_date`, `year`, `regnal_year`, and a year `etl.regnalfromdate` counted
from the wrong date (`regnal_year_from_date = 1`) loses its mark in the same
ledger. Only where:

- the day falls in exactly one year of N, and the row holds another;
- it is not held by name (`HELD`);
- its own clause, read LENIENTLY (`clause_numbers`: the words after its last
  "anno", and the next row's opening where the clause ends the row with no
  number), names N, "eodem", "ut supra" or no number. Read leniently because
  the heading alone would move a right date: `-00919`'s "anno 'Ic. q(r)to"
  is read by no strict reader, and the roll's own note says the charter was
  written and sealed in Normandy "anno regni quarto, sed liberata fuit anno
  quinto" (22 March 1203, as stored);
- no running head in its own text ("A.D. 1213.]", "[An. 15 Johann.") names
  another year.

A clause read STRICTLY (`regnalfromdate.anno_names`, or
`anno_continues_in_the_next_row`) that names another year M of the reign
dates its row by M where its day falls in exactly one year of M and that is
not the year it holds: a late enrolment (`-01473`, "quinto", 5 May 1204, in
the 17 John roll). Where M gives the year the row holds, the row is left
(`-00919`). A day the heading puts in two years, the row holding neither and
its clause choosing neither, is graded, not guessed (decision 3):
`date_confidence` 'uncertain', its date kept (`-01439`, 23 May, which falls
in 16 John in 1214 and in 1215, a row holding the 15 John roll's last
charter and the 16 John roll's first). A date already marked uncertain is
judged like the others and keeps its grade, as `etl.wantingrolls` kept
another pass's (`-00427` and `-00981`, graded at ingest, are in the four
runs).

A row with no full date is moved only where `etl.regnalbetween` gave it a
regnal year from the entries printed either side (`regnal_year_from_date =
2`) and that year is not its roll's: the heading's year is written and the
mark cleared, the heading stating it (`_judge_undated`). Measured on
2026-12-09: 14 such rows, 11 of the 15 John roll holding 14 and `-01465`,
`-01467`, `-01468` of the 17 John roll holding 16, because the rows either
side were dated a year early. The dated rows' write alone leaves them
standing between rows of another year (14 of 143 stale, the review of
2026-12-08); written here, `etl.regnalbetween`'s gate reads this ledger as
having written over them (`refile.LATER_LEDGERS`) and its `stale` no longer
asks them (no mark). The dated path's guards hold them but for the day: the
row's own clause, read leniently and strictly, names N or no year the
reign had, and no running head in its own text names another year. A
clause reading a year John never had is no year: `-01465`'s
"septimodecimo", read "aeptii nodecimo", is 19 to both readers, and 19
John would begin at Ascension 1217, after his death (`_had`).

The third slice (`survey(stated=True)`, the default since its write on
2026-12-11; `--without-stated` a report of the earlier slices alone): a
row with no full date holding a STATED regnal year (no mark) its roll's
heading refutes. `parse_diplomatic` kept it although its own page
heads had refused it ("regnal outside page heads", which `parse_text`'s
`how.startswith("regnal")` records), and the number is mostly the next
charter's: `regnal_in` reads a clause from the back, and nearly every
charter opens "J. Dei gratia" (164 of 247 hold 1; 54 hold 12 from one
letter's "K'mo dño suo"). Written where the row's own clause names the
heading's year N two ways (`_judge_stated`): the lenient reader reads
exactly {N}, and the strict first-number reader (`regnalfromdate.
clause_names`) names N on the clause cut at the next charter's opening
(`clause_to_the_next_charter`). Then its own day and month, read by the
parser's `DATE_RE` and `month_of`, are dated (`_StatedDays`) where they fall
in exactly one year of N, that year lies inside the window the A.D. page
heads the stored rows keep either side give (the text is not read again,
decision 1), and the dated rows either side frame it within `FRAME_DAYS`:
`entry_date`, `year`, `month` where it differs, `date_confidence`
'inferred'. Measured read-only on the served corpus of 2026-12-10 (§12 of
the evidence): 141 regnal years, 109 of them dated, the 2026-12-09
measurement slug for slug; 247 = 141 + 60 (the clause names none or
another) + 38 (one reader alone) + 8 (a heading after its date). After the
write the 141 hold N, so a second run asks none of them: the 32 left
undated stay so until a reader of their own.

Measured read-only on the served corpus of 2026-12-08: see the evidence's
section 8. Every original goes to `data/aalt/roll_heading_years.csv` through
`etl.refile.write_cells`; the ledger is one of `refile.LATER_LEDGERS`,
because it writes over regnal years `etl.regnalfromdate` counted from the
wrong dates.

    python3 -m etl.rollheadingyears <db>                 # report, read-only
    python3 -m etl.rollheadingyears <db> --write-ledger  # proposals only
    python3 -m etl.rollheadingyears <db> --apply         # write (ledger first)
    python3 -m etl.rollheadingyears <db> --revert        # put them back
    python3 -m etl.rollheadingyears <db> --without-stated  # earlier slices, report
"""
from __future__ import annotations

import argparse
import bisect
import collections
import os
import re
import sqlite3
import sys

from etl import jdate
from etl import refile
from etl import regnalfromdate as rfd
from etl.aalt import parse_diplomatic as pd
from etl.aalt.parse_latin import ORDINALS, roman
from etl.aalt.reigns import (reign_bounds, reign_year, regnal_of_day,
                              regnal_start)
from etl.db import connect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "roll_heading_years.csv")
PROPOSER = "etl.rollheadingyears"
UNDO = "python3 -m etl.rollheadingyears <db> --revert"
VOLUME = "charter/ia_rotulichartarumi00grea"
KING = "john"
WITHDRAWN = ("no longer proposed: its roll's heading, its own clause or its"
             " running heads no longer give it this year")

WRITTEN = ("written: its roll's heading gives its day one year, and nothing"
           " in its own text names another")
ENROLLED = ("written: its own clause, read strictly, names another year of"
            " the reign, which gives its day one year (a late enrolment)")
MARKED = ("marked uncertain: its roll's heading gives its day two years, and"
          " it holds neither")
AGREES = "agrees: it holds the one year its roll's heading gives its day"
EITHER = ("agrees: its roll's heading gives its day two years, and it holds"
          " one of them")
NO_YEAR = "left: its roll's heading gives its day no year"
CLAUSE_OTHER = "left: its own clause, read leniently, names another year"
CLAUSE_STORED = ("left: its own clause names another year of the reign, which"
                 " gives it the year it holds")
CLAUSE_TWO = ("left: its own clause, read strictly, names another year, which"
              " gives its day no year or two")
HEAD_OTHER = "left: a running head in its own text names another year"
ALONE = ("left: its own clause names no year, and the dated rows either side"
         " under its heading hold the year it gives it (one row out of year,"
         " no run: its date may be a day inside the act)")
COUNTED_OTHER = ("left: its regnal year was counted from its date, and"
                 " etl.regnalfromdate would not count N from the new one")
UNCERTAIN = ("left: its roll's heading gives its day two years, it holds"
             " neither, and its date is marked uncertain already")
UNDATED = "left: no full date"
NO_HEADING = "left: no roll heading stands before it"
HELD_BY_NAME = "left by name: read on its scan (`HELD`)"
BETWEEN_WRITTEN = ("written: no full date, and the year etl.regnalbetween gave"
                   " it from the entries either side is not the one its"
                   " roll's heading states, and nothing in its own text names"
                   " another")
BETWEEN_CLAUSE = ("left: no full date, and its own clause names another year"
                  " than its roll's heading")
BETWEEN_HEAD = ("left: no full date, and a running head in its own text names"
                " another year than its roll's heading")
# The third slice (`survey(stated=True)`, the default): a row with no full
# date holding a stated regnal year (no mark) that its roll's heading
# refutes, the year `parse_diplomatic` kept although its own page heads had
# refused it ("regnal outside page heads").
_STATED = ("no full date, a stated year its roll's heading refutes, and its"
           " own clause, read two ways (leniently, and strictly cut at the"
           " next charter's opening), names the heading's year")
STATED_DATED = (f"written and dated: {_STATED}; its own day falls in one"
                " year of it, inside the window its page heads give, framed"
                " by the dated rows either side")
STATED_YEAR = (f"written: {_STATED}; its own day is given no date here (see"
               " `no_date`)")
STATED_CLAUSE = ("left: no full date, a stated year its roll's heading"
                 " refutes, and its own clause, read leniently, names no year,"
                 " or another than the heading's")
STATED_ONE_READER = ("left: no full date, a stated year its roll's heading"
                     " refutes, and its own clause names the heading's year"
                     " to one reader alone")
STATED_HEADING = ("left: no full date, a stated year its roll's heading"
                  " refutes, and a roll heading stands in its text after its"
                  " date (the \"anno\" read may be the heading's)")
STATED_HEAD = ("left: no full date, a stated year its roll's heading refutes,"
               " and a running head or a year of grace in its own text names"
               " another year")
STATED_LONE_LETTER = ("left: no full date, a stated year its roll's heading"
                      " refutes, and the number both readers read is a lone"
                      " \"j\" or \"i\", as often the next charter's \"J.\""
                      " as the clerk's primo")
# Why a row written STATED_YEAR keeps no date (`got["no_date"]`).
DAY_NONE = "no day and month the parser reads in its date words"
DAY_NO_YEAR = "its day falls in no year of its roll's regnal year"
DAY_TWO = "its day falls in two years of its roll's regnal year"
DAY_IMPOSSIBLE = "no such day"
DAY_NO_HEADS = "no A.D. page head kept in the stored rows on one side of it"
DAY_OUTSIDE = "outside the window the A.D. page heads either side give"
DAY_UNFRAMED = "the dated rows either side do not frame it within 45 days"

# Rows read on their scans whose stored year stands against their roll's
# heading and their own clause. `-01030` is the 6 John roll's first act,
# "apud Fernham, xv. die Maii, anno regni nostri sexto" (leaf 186), and the
# editors underline the "sexto"; the king's itinerary (Westminster on 15 and
# 16 May 1205, `rotuli-litterarum-clausarum-vol-1-00734` to `-00741`, and
# this volume's own `-01128`), the datary (Simon, elect of Chichester, gives
# the charters of 3 to 19 May 1204, never those of 1205) and the roll's order
# (the acts after it run from 28 July 1204) all give 15 May 1204, as stored
# (the independent review of 2026-12-08).
HELD = {"charter-ia_rotulichartarumi00grea-01030":
        "the 6 John roll's first act, its \"sexto\" underlined by the editors:"
        " the itinerary, the datary and the roll's order give 15 May 1204,"
        " as stored"}
MOVES = (WRITTEN, ENROLLED, MARKED, BETWEEN_WRITTEN, STATED_DATED,
         STATED_YEAR)

# The heading's first word as these scans read it: ROTULUS ("IIOTULUS",
# "KOTULUS"), CARTE ("CAUTE"), and "Carte" or "Carta^" at the 6 John roll.
_ANCHOR = re.compile(r"(?<![A-Za-z])(?:[RKI]{1,2}[O0]TULUS|CA[RU]TE|Cart[ae])"
                     r"(?![a-z])")
# "anno" within this many words of the anchor ("ROTULUS Chartarum inceptus
# die Ascensionis Dni anno": 6)
ANCHOR_TOKENS = 7
# the year within this many words of "anno" ("anno regni Reg. is Johannis
# primo": 5; "anno regni Jotis Reg Angt xvj": 5)
YEAR_TOKENS = 7
# the roll's apparatus after its year: the part, the membrane, the editors'
# "Incipit" bracket, the copy's "Exemplar"
_APPARATUS = re.compile(r"Pars|Pa\S{0,2}s\b|M[ce]m[bh]|a\w{1,3}us\s+\S{4,6}\s+"
                        r"|x\w{0,2}mp\w{0,2}[lh]", re.I)
APPARATUS_CHARS = 80
_EXEMPLAR = re.compile(r"x\w{0,2}mp\w{0,2}[lh]\w{0,3}", re.I)
# "[Incipit annus regni 27 die Maii.]" as read: "atmus rcyni 15 die Man",
# "annus regni 1 9 die Maii", "armus regni 8' die Maii", "tertio die Junii",
# "dic Maii"
_INCIPIT = re.compile(r"\ba[nrt]\w{0,2}us\s+\S{4,6}\s+"
                      r"(?P<day>\d[\d '®°]{0,5}|[A-Za-z]{4,8})"
                      r"\W{0,3}\s*di[ec]\b\W{0,2}\s*(?P<mon>[A-Za-z]{0,6})")
_TOKEN = re.compile(r"[^\s.,;:]+")


def _letters(word: str) -> str:
    return re.sub(r"[^A-Za-z]", "", word or "").lower()


def _of_the_reign(n: int | None) -> int | None:
    return n if n is not None and reign_year(KING, n, None) is not None \
        else None


def _had(n: int | None) -> int | None:
    """`n` only where John's reign had a regnal year `n`, one that began
    before he died. `_of_the_reign` takes 19 (`reign_year` gives it 1217),
    which would begin at Ascension 1217, after his death on 19 October 1216:
    `-01465`'s "septimodecimo", read "aeptii nodecimo", is 19 to both
    readers. Asked only of rows with no full date (`_judge_undated`)."""
    if n is None:
        return None
    y, m, d = regnal_start(KING, n)
    return n if f"{y:04d}-{m:02d}-{d:02d}" <= reign_bounds(KING)[1] else None


def _heading_number(word: str) -> int | None:
    """The year one word of a heading names: an ordinal word, a Roman
    numeral of two letters or more ("xv", "xvj", "xvii"), or an ordinal word
    whose first letter the scan lost (`-00421`'s "])rimo" for primo)."""
    low = _letters(word)
    if not low:
        return None
    n = ORDINALS.get(low)
    if n is None and len(low) >= 2 and re.fullmatch(r"[ivxlj]+", low):
        n = roman(low)
    if n is None and len(low) >= 4:
        lost = [v for k, v in ORDINALS.items() if k[1:] == low]
        n = lost[0] if len(lost) == 1 else None
    return _of_the_reign(n)


def _joined(a: str, b: str) -> int | None:
    """Two ordinal words that make one ("decimo quarto", "septimo decimo")."""
    for w in (_letters(a) + _letters(b), _letters(b) + _letters(a)):
        if w in ORDINALS:
            return _of_the_reign(ORDINALS[w])
    return None


class Heading(dict):
    """{"row": index of the row its year stands in, "first": the first row it
    governs, "year": N, "slug", "incipit": (day, month) as read or None,
    "exemplar": bool, "refused": why or None, "text": the heading as read}."""


def _incipit(after: str):
    m = _INCIPIT.search(after)
    if not m:
        return None
    raw = m.group("day")
    digits = re.sub(r"\D", "", raw)
    day = int(digits) if digits else ORDINALS.get(_letters(raw))
    mon = _letters(m.group("mon"))
    month = (5 if mon.startswith("ma") else 6 if mon.startswith("jun")
             else 7 if mon.startswith("jul") else None)
    return day, month


def read_headings(texts: list[str], slugs: list[str]) -> list[Heading]:
    """Every roll heading in the rows `texts` (in `entry_order`), read as one
    stream so a heading cut between two rows is read whole."""
    clean = [re.sub(r"\s+", " ", t or "") for t in texts]
    starts, pos = [], 0
    for t in clean:
        starts.append(pos)
        pos += len(t) + 1
    stream = " ".join(clean)
    anchors = list(_ANCHOR.finditer(stream))
    out: list[Heading] = []
    seen = set()
    for k, a in enumerate(anchors):
        stop = anchors[k + 1].start() if k + 1 < len(anchors) else len(stream)
        toks = list(_TOKEN.finditer(stream, a.end(), min(stop, a.end() + 400)))
        anno = next((i for i, t in enumerate(toks[:ANCHOR_TOKENS])
                     if _letters(t.group(0)) in ("anno", "ano")), None)
        if anno is None:
            continue
        year = None
        for i in range(anno + 1, min(anno + 1 + YEAR_TOKENS, len(toks))):
            n = _heading_number(toks[i].group(0))
            if n is None:
                continue
            if i + 1 < len(toks) and _heading_number(toks[i + 1].group(0)):
                n = _joined(toks[i].group(0), toks[i + 1].group(0))
                end = toks[i + 1].end()
            else:
                end = toks[i].end()
            year = (n, toks[i].start(), end)
            break
        if year is None or year[0] is None:
            continue
        n, ystart, yend = year
        after = stream[yend:min(stop, yend + 160)]
        if not _APPARATUS.search(after[:APPARATUS_CHARS]):
            continue                     # a charter's clause, not a heading
        if ystart in seen:
            continue
        seen.add(ystart)
        row = bisect.bisect_right(starts, ystart) - 1
        exemplar = bool(_EXEMPLAR.search(after[:60]))
        inc = _incipit(after[:120])
        refused = None
        if inc and inc[0] is not None:
            y, m, d = regnal_start(KING, n)
            if inc[0] != d or (inc[1] is not None and inc[1] != m):
                refused = (f"its Incipit day ({inc[0]}/{inc[1]}) is not the"
                           f" day {d}/{m} regnal year {n} begins")
        # where the heading's own text ends: past its Incipit bracket
        im = _INCIPIT.search(after[:120])
        end = yend + (im.end() if im else 0)
        rest = stream[end:starts[row] + len(clean[row])]
        first = row if re.search(r"\bdi[ec]\b", rest) else row + 1
        out.append(Heading(row=row, first=first, year=n, slug=slugs[row],
                           incipit=inc, exemplar=exemplar, refused=refused,
                           text=stream[a.start():yend + 40]))
    return out


def governing(headings: list[Heading], n_rows: int) -> list[Heading | None]:
    """For each row, the heading that governs it (None before the first)."""
    live = sorted((h for h in headings if not h["exemplar"]
                   and not h["refused"]), key=lambda h: h["first"])
    out: list = [None] * n_rows
    j, cur = 0, None
    for i in range(n_rows):
        while j < len(live) and live[j]["first"] <= i:
            cur = live[j]
            j += 1
        out[i] = cur
    return out


# "anno" in a clause as these scans read it ("ano", "ann", "anu", "anfi",
# "ao"), and "a." before "r." (regni), "eod" or a numeral ("a. xv.", "a. eod.",
# "a. r. n. xvij", "a. 16. xv")
_ANNO = re.compile(r"(?<![A-Za-z])(?:an(?:no?|o|u|fi|ni?)|ao)(?![A-Za-z])"
                   r"|(?<![A-Za-z])a\.(?=[^A-Za-z]{0,12}(?:r\.|eod|[xvij]{1,6}\W))",
                   re.I)
# how many words of a clause its number stands among ("anno regni nri
# decimo septimo": the fourth and fifth)
CLAUSE_TOKENS = 5
# a clause that ends its row in at most this many words continues in the
# next row ("anno regni nri." + "quinto.")
ENDS_ITS_ROW = 3
# the next row's opening read as the clause's continuation, in characters
OPENING_CHARS = 60
_INCARNATION = re.compile(r"M\W{0,2}\s*C\W{0,2}C\W{0,2}\s*[xvij]+\W?", re.I)
_MARKED = re.compile(r"[°®'^]")


def _fits(low: str) -> set[int]:
    """The years of the shortest ordinal words a contraction or suspension
    may stand for: the word's first and last letters kept and its letters in
    order ("q'rto" quarto, "q'nto" quinto, "p'mo" primo), or its first three
    letters ("prim.", "prini" for primo). Ties are all kept ("q'to": quarto
    or quinto)."""
    fits = [k for k in ORDINALS
            if (len(low) >= 3 and k[0] == low[0] and k[-1] == low[-1]
                and rfd._in_order(low, k))
            or (3 <= len(low) <= 8 and k[:3] == low[:3])]
    if not fits:
        return set()
    short = min(len(k) for k in fits)
    return {v for k in fits if len(k) == short
            for v in [_of_the_reign(ORDINALS[k])] if v}


def _clause_word(word: str) -> set[int]:
    """Every year of the reign one clause word may name, read leniently: an
    ordinal word, a contraction or suspension of one (`_fits`), a Roman
    numeral with or without its ordinal ending ("xv", "xvij", "v'to"), and a
    lone letter only with a mark ("x" with a degree, decimo). An empty set
    names nothing."""
    low = _letters(word)
    if not low:
        return set()
    if low in ORDINALS:
        return {n for n in [_of_the_reign(ORDINALS[low])] if n}
    if re.fullmatch(r"[ivxlj]+", low):
        n = _of_the_reign(roman(low)) if (len(low) >= 2
                                           or _MARKED.search(word)) else None
        return {n} if n else set()
    if re.fullmatch(r"[xv][ivxljn]+", low) and "n" in low:
        n = _of_the_reign(roman(low.replace("n", "ii")))
        return {n} if n else set()
    stem = re.sub(r"(?:to|mo|o)$", "", low)
    if stem != low and stem and re.fullmatch(r"[ivxlj]+", stem):
        n = _of_the_reign(roman(stem))          # "v'to", "xvij'mo"
        return {n} if n else set()
    return _fits(low)


def _word_of(n: int) -> str | None:
    words = sorted((k for k, v in ORDINALS.items() if v == n), key=len)
    return words[0] if words else None


def _compound(a: set[int], b: set[int]) -> int | None:
    """Two numbers that make one, as the clerk writes it ("decimo septimo",
    "septio decimo-", "x. vj."): their ordinal words joined either way."""
    if len(a) != 1 or len(b) != 1:
        return None
    wa, wb = _word_of(next(iter(a))), _word_of(next(iter(b)))
    if not wa or not wb:
        return None
    for w in (wa + wb, wb + wa):
        if w in ORDINALS:
            return _of_the_reign(ORDINALS[w])
    return None


def _date_end(text: str, raw: str | None) -> int:
    """Where the row's stored date ends in its text: the last place its
    `raw_date_text` stands, else the last "die" and the word after it, else
    the row's end."""
    r = re.sub(r"\s+", " ", raw or "").strip()
    if r:
        k = text.rfind(r)
        if k >= 0:
            return k + len(r)
    found = list(re.finditer(r"\bdi[ec]\b\W{0,3}\s*\S+", text))
    return found[-1].end() if found else len(text)


def clause_numbers(text: str | None, following: str | None,
                   raw: str | None = None) -> dict:
    """The row's own dating clause, read leniently: {"numbers": the years of
    the reign its number may name (empty: none read), "eodem": bool,
    "incarnation": the A.D. year it states or None, "read": the words read}.

    The clause is what follows the row's stored date (`_date_end`): its
    "anno" and the words after it, up to the first number and the word
    after that (a compound). Where the row ends before its "anno", or its
    "anno" ends the row in `ENDS_ITS_ROW` words with no number, the next
    row's opening continues it: the parser cut the clause there
    ("anno regni nri." + "quinto.", "ij. die Febr." + "ano 'Ic. q'nto.")."""
    text = re.sub(r"\s+", " ", text or "")
    out = {"numbers": set(), "eodem": False, "incarnation": None, "read": []}
    tail = text[_date_end(text, raw):]
    opening = re.sub(r"\s+", " ", following or "")[:OPENING_CHARS]
    m = _ANNO.search(tail)
    if m is None:
        tail = tail + " " + opening
        m = _ANNO.search(tail)
        if m is None:
            return out
        after = tail[m.end():]
    else:
        after = tail[m.end():]
        own = [w.group(0) for w in _TOKEN.finditer(after)]
        if (2 <= len(own) <= CLAUSE_TOKENS + 1 and opening
                and _clause_word(own[-2])
                and 0 < len(_letters(own[-1])) <= 2
                and not _clause_word(own[-1])):
            after = after.rstrip(" .") + opening     # "septimo d" + "ecimo"
        elif len(own) <= ENDS_ITS_ROW and not any(_clause_word(w)
                                                   for w in own):
            after = after + " " + opening
    inc = _INCARNATION.search(after)
    if inc:
        # "anno ab incarnacione Dni M.CC.xiij. regni vero nri xv" (`-01427`):
        # the A.D. year is no regnal one, and the regnal year follows it,
        # after "regni vero nostri" ("v." is vero, never quinto)
        out["incarnation"] = 1200 + (roman(_letters(inc.group(0))[3:]) or 0)
        after = re.sub(r"(regni\W+)v\W*(?=\s)", r"\1", after[inc.end():],
                       count=1)
    words = [w.group(0) for w in _TOKEN.finditer(after)][:CLAUSE_TOKENS + 1]
    for i, w in enumerate(words[:CLAUSE_TOKENS]):
        out["read"].append(w)
        if _letters(w).startswith("eod"):
            out["eodem"] = True
            break
        got = _clause_word(w)
        if got:
            nxt = _clause_word(words[i + 1]) if i + 1 < len(words) else set()
            both = _compound(got, nxt) if nxt else None
            out["numbers"] = {both} if both else got
            if nxt:
                out["read"].append(words[i + 1])
            break
    return out


_AD = re.compile(r"A\.?\s*[DU]\.?\s*(1[12]\d\d)\s*\.?\s*\]")
_VERSO = re.compile(r"\[\s*A\s*[nN]\s*\.?\s*(\d{1,2})\s*[°o*®]?\s*J")


def running_heads(text: str | None) -> tuple[list[int], list[int]]:
    """(the A.D. years of the recto heads, the regnal years of the verso
    heads) printed in the row's own text."""
    t = text or ""
    return ([int(x) for x in _AD.findall(t)],
            [int(x) for x in _VERSO.findall(t)])


def _years(n: int, date: str) -> list[int]:
    """The calendar years in which `date`'s month and day fall in regnal
    year `n` of John."""
    return [y for y in range(1198 + n, 1201 + n)
            if regnal_of_day(KING, f"{y}{date[4:10]}") == n]


def _rows(conn: sqlite3.Connection) -> list:
    mark = f"e.{rfd.FLAG}" if rfd.has_flag(conn) else "NULL"
    return list(conn.execute(
        "SELECT e.id, e.slug, e.entry_text, e.entry_date, e.year, e.month,"
        f"       e.regnal_year, {mark} AS mark, e.date_confidence,"
        "       e.raw_date_text, rt.code AS series"
        "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
        "  LEFT JOIN roll_types rt ON rt.id = e.roll_type_id"
        " WHERE v.volume_code = ? ORDER BY e.entry_order, e.id", (VOLUME,)))


def _same(a, b) -> bool:
    return refile._as_written(a) == refile._as_written(b)


def survey(conn: sqlite3.Connection, stated: bool = True) -> dict:
    """Every stored row of the volume under its roll's heading.

    `stated`: judge the rows with no full date holding a stated regnal year
    their roll's heading refutes too (the third slice, `_judge_stated`). The
    default since its write (2026-12-11): the roll heading gate's remedy is
    a bare `--apply`, which must propose every cell the ledger holds.
    `stated=False` measures the earlier slices alone (`--without-stated`).

    -> {"seen", "headings", "classes": Counter, "rows": {class: [slug]},
    "cells", "slugs" (rows written or marked), "taken_over" (slugs whose
    counted year loses its mark), "between_over" (slugs whose year from the
    entries either side the heading's replaces), "no_date" (slug -> why, for
    each row written STATED_YEAR)}."""
    rows = _rows(conn)
    texts = [r["entry_text"] for r in rows]
    slugs = [r["slug"] for r in rows]
    heads = read_headings(texts, slugs)
    gov = governing(heads, len(rows))
    days = _StatedDays(rows) if stated else None
    no_date: dict = {}
    # whether each dated row holds a year its heading does not give it: a
    # row with no year in its own clause is moved only inside such a run
    off: list = [None] * len(rows)
    for i, r in enumerate(rows):
        d = r["entry_date"]
        if gov[i] is not None and d and len(d) >= 10:
            off[i] = r["year"] not in _years(gov[i]["year"], d)
    classes: collections.Counter = collections.Counter()
    by: dict = collections.defaultdict(list)
    cells: list[dict] = []
    written: list[str] = []
    taken: list[str] = []
    between: list[str] = []
    for i, r in enumerate(rows):
        h = gov[i]
        d = r["entry_date"]
        following = rows[i + 1]["entry_text"] if i + 1 < len(rows) else None
        new: list = []
        if not d or len(d) < 10:
            if h is None:
                cls, new = UNDATED, []
            elif (days is not None and r["mark"] is None
                  and r["regnal_year"] not in (None, h["year"])):
                cls, new = _judge_stated(r, h["year"], following)
                if cls == STATED_YEAR:
                    date, why = days.date_of(i, h["year"])
                    if date is None:
                        no_date[r["slug"]] = why
                    else:
                        cls, new = STATED_DATED, new + _date_cells(date)
            else:
                cls, new = _judge_undated(r, h["year"], following)
        elif h is None:
            cls = NO_HEADING
        else:
            cls, new = _judge(r, h["year"], d, following,
                              _in_a_run(off, gov, i))
        if cls in MOVES:
            why = (f"its roll's heading (regnal year {h['year']}, at"
                   f" {h['slug']}) "
                   + ("and its own clause read strictly"
                      if cls == ENROLLED else "")
                   + f": {cls.split(': ', 1)[1]}")
            if cls == STATED_YEAR:
                why = why.replace("(see `no_date`)",
                                  f"({no_date[r['slug']]})")
            for col, val in new:
                old = r["mark"] if col == rfd.FLAG else r[col]
                if not _same(old, val):
                    cells.append(dict(refile._row(
                        "entries", r["id"], r["slug"], col, old, val,
                        why), proposed_by=PROPOSER))
            written.append(r["slug"])
            if any(col == rfd.FLAG for col, _ in new):
                (between if r["mark"] == rfd.BETWEEN
                 else taken).append(r["slug"])
        classes[cls] += 1
        by[cls].append(r["slug"])
    return {"seen": len(rows), "headings": heads, "classes": classes,
            "rows": dict(by), "cells": cells, "slugs": written,
            "taken_over": taken, "between_over": between,
            "no_date": no_date}


def _in_a_run(off: list, gov: list, i: int) -> bool:
    """Whether a nearest dated row either side of row `i` under the same
    heading holds a year it does not give it too: the parser's carried year
    moves runs of rows (a run's first row has a right one before it,
    `-01453`), and one row out of year between rows that agree is some other
    fault (`-00666`'s stored "xxv. die Maii" is the day a fair begins,
    inside the act)."""
    sides = []
    for step in (-1, 1):
        j = i + step
        while 0 <= j < len(off) and off[j] is None and gov[j] is gov[i]:
            j += step
        if 0 <= j < len(off) and gov[j] is gov[i] and off[j] is not None:
            sides.append(off[j])
    return any(sides)


def _judge(r, n: int, d: str, following: str | None, in_run: bool = True):
    """(class, [(column, new value)]) for one dated row under heading year
    `n`; `in_run`: whether its neighbours under the heading are out of year
    too (`_in_a_run`)."""
    if r["slug"] in HELD:
        return HELD_BY_NAME, []
    cands = _years(n, d)
    if r["year"] in cands:
        return (AGREES if len(cands) == 1 else EITHER), []
    if not cands:
        return NO_YEAR, []
    text, raw = r["entry_text"], r["raw_date_text"]
    lenient = clause_numbers(text, following, raw)
    strict = rfd.anno_names(text, raw, KING)
    if strict is None:
        strict = rfd.anno_continues_in_the_next_row(text, raw, KING, following)
    nums = lenient["numbers"]
    other = strict is not None and strict != n
    if n in nums:
        # the clause names N, or may (a contraction read two ways, "q'to"):
        # the lenient reader saw the whole clause where the strict one read
        # half a compound cut at the row's end (`-01489`, "septimo d" +
        # "ecimo": 7 to the strict reader, 17 here)
        pass
    elif other and nums == {strict}:
        late = _years(strict, d)
        if len(late) != 1:
            return CLAUSE_TWO, []
        if late[0] == r["year"]:
            return CLAUSE_STORED, []
        return ENROLLED, _cells(r, strict, late[0], d)
    elif nums or other:
        named = nums | ({strict} if other else set())
        if any(r["year"] in _years(m, d) for m in named):
            return CLAUSE_STORED, []
        return CLAUSE_OTHER, []
    if not nums and not in_run:
        return ALONE, []
    if len(cands) == 2:
        if r["date_confidence"] == "uncertain":
            return UNCERTAIN, []
        return MARKED, [("date_confidence", "uncertain")]
    y = cands[0]
    if lenient["incarnation"] and lenient["incarnation"] not in (y - 1, y):
        return CLAUSE_OTHER, []
    ads, versos = running_heads(text)
    if any(a != y for a in ads):
        return HEAD_OTHER, []
    # a verso head names the page's regnal year, and a page can hold the
    # end of one roll and the start of the next (`-00434`, the Fragmenta's
    # charter turning onto page 64, "[An. 2 Johann.", its own clause
    # "primo"): the act's own clause outranks it where it names N
    if not lenient["numbers"] and any(v != n for v in versos):
        return HEAD_OTHER, []
    if r["mark"] == rfd.COUNTED:
        _cls, again = rfd.judge(r["series"], KING, f"{y}{d[4:10]}",
                                r["date_confidence"], text, raw)
        if again != n:                   # 16 of 16 count N on 2026-12-08
            return COUNTED_OTHER, []
    return WRITTEN, _cells(r, n, y, d)


def _judge_undated(r, n: int, following: str | None):
    """(class, [(column, new value)]) for a row with no full date under
    heading year `n`. Only a year `etl.regnalbetween` wrote from the entries
    either side (mark 2) that is not `n` moves: the rows either side were
    the four runs' dated rows, a year off, and the heading names the year
    the rows of its roll fall in (2026-12-09: 14 rows). The mark is cleared,
    the heading stating it, as `_cells` clears a counted one. The dated
    path's guards, but for the day: its own clause read leniently and
    strictly (a year the reign never had is none, `_had`), the year of
    grace it states, and the running heads in its own text (an A.D. head
    may name either calendar year regnal year `n` spans)."""
    if r["mark"] != rfd.BETWEEN or r["regnal_year"] in (None, n):
        return UNDATED, []
    if r["slug"] in HELD:
        return HELD_BY_NAME, []
    text, raw = r["entry_text"], r["raw_date_text"]
    lenient = clause_numbers(text, following, raw)
    nums = {m for m in lenient["numbers"] if _had(m)}
    strict = rfd.anno_names(text, raw, KING)
    if strict is None:
        strict = rfd.anno_continues_in_the_next_row(text, raw, KING,
                                                    following)
    strict = _had(strict)
    if n not in nums and (nums or strict not in (None, n)):
        return BETWEEN_CLAUSE, []
    spans = (1198 + n, 1199 + n)
    if lenient["incarnation"] and lenient["incarnation"] not in spans:
        return BETWEEN_CLAUSE, []
    ads, versos = running_heads(text)
    if any(a not in spans for a in ads):
        return BETWEEN_HEAD, []
    if not nums and any(v != n for v in versos):
        return BETWEEN_HEAD, []
    return BETWEEN_WRITTEN, [("regnal_year", n), (rfd.FLAG, None)]


# The next charter's opening as these scans read it: "J. Dei gratia" ("J. Di
# gra", "I. D'i g", a lone mark before it), "Joh's Di gra", a letter's "K'mo
# dño suo", "Carta", a membrane note. Nearly every charter of this volume
# opens "J. Dei gratia", and `parse_diplomatic.regnal_in`, reading a clause
# from the back, took its "J." for the year 1 (164 of the 247 stated years,
# 2026-12-09). Case-blind, as measured (`witness.py` of the scratch).
_NEXT_CHARTER = re.compile(
    r"(?:(?<![A-Za-z])[ijIJ]\W{0,3}\s+)?(?:(?<![A-Za-z])(?:J|I)\W{0,4}\s*D\W?"
    r"[eio]{0,2}\W?\s*g|(?<![A-Za-z])Joh\w{0,6})"
    r"|(?<![A-Za-z])K\W{0,3}\.?mo\b|(?<![A-Za-z])Car[tc]a\b"
    r"|(?<![A-Za-z])Mem[bh]", re.I)
# "anno" as the scans read it, without `_ANNO`'s "a." (2026-12-09's strict
# reader asked this form)
_ANNO_WORD = re.compile(r"(?<![A-Za-z])(?:an(?:no?|o|u|fi|ni?)|ao)"
                        r"(?![A-Za-z])", re.I)
# How far from the dated rows either side a row's own day may fall
FRAME_DAYS = 45


def clause_to_the_next_charter(text: str | None, following: str | None,
                               raw: str | None = None) -> int | None:
    """The row's own clause read STRICTLY, cut where the next charter opens:
    the one year `regnalfromdate.clause_names` reads in the words after the
    "anno" that follows the row's stored date, up to `_NEXT_CHARTER`. Where
    no next charter opens in the row and its "anno" ends the row in
    `ENDS_ITS_ROW` words, the next row's opening, up to its own next charter
    (else `OPENING_CHARS`), continues it ("anno regni nri." + "xvij. J. Dei
    gra"). None where no "anno" stands before the next charter, or the
    clause reads none or two."""
    t = re.sub(r"\s+", " ", text or "")
    tail = t[_date_end(t, raw):]
    nxt = _NEXT_CHARTER.search(tail)
    cut = tail[:nxt.start()] if nxt else tail
    m = _ANNO_WORD.search(cut)
    if m is None:
        return None
    after = cut[m.end():]
    if (nxt is None and following
            and len(_TOKEN.findall(after)) <= ENDS_ITS_ROW):
        f = re.sub(r"\s+", " ", following)
        fn = _NEXT_CHARTER.search(f)
        after = after + " " + (f[:fn.start()] if fn else f[:OPENING_CHARS])
    return rfd.clause_names(after, KING)


def _judge_stated(r, n: int, following: str | None):
    """(class, [(column, new value)]) for a row with no full date holding a
    stated regnal year (no mark) that is not its roll's heading's `n`.

    Written (STATED_YEAR, the caller asks its day next) only where its own
    clause names `n` two ways: the lenient reader (`clause_numbers`, a year
    John never had read as none) reads exactly {n}, and the strict reader
    cut at the next charter's opening (`clause_to_the_next_charter`) names
    `n`. Calibrated on 2026-12-09 over the volume's 978 dated rows holding
    their heading's year: both readers name another year in 2 (0.2%).
    Refused, in order: a roll heading's first word in its text after its
    date (`-00178`: its "anno" is the next roll's heading); a clause the
    lenient reader reads as no year, another, or two (`-01241`, "anno &c.
    ij°." under a heading of 7); a year of grace or an A.D. page head in its
    own text outside the two calendar years `n` spans (asked before the
    strict reader, which reads no number in "ab incarnacione Dni" and would
    hide the reason); then the strict reader; then a number both read as a
    lone "j" or "i" (the review of 2026-12-10). "eodem" stops the lenient
    reader before any number, so a clause saying it names no year. A verso
    head is not asked: the clause names `n`, and outranks it (`_judge`'s
    `-00434`). `_had` changes no cell here (no heading names 19, and no
    lenient reading holds 19 beside `n`; measured 2026-12-10): it is the
    second slice's reading, kept as one."""
    if r["slug"] in HELD:
        return HELD_BY_NAME, []
    text, raw = r["entry_text"], r["raw_date_text"]
    t = re.sub(r"\s+", " ", text or "")
    if _ANCHOR.search(t[_date_end(t, raw):]):
        return STATED_HEADING, []
    lenient = clause_numbers(text, following, raw)
    if {m for m in lenient["numbers"] if _had(m)} != {n}:
        return STATED_CLAUSE, []
    spans = (1198 + n, 1199 + n)
    if lenient["incarnation"] and lenient["incarnation"] not in spans:
        return STATED_HEAD, []
    if any(a not in spans for a in running_heads(text)[0]):
        return STATED_HEAD, []
    if clause_to_the_next_charter(text, following, raw) != n:
        return STATED_ONE_READER, []
    # the review of 2026-12-10: a clause whose number is lost, before a next
    # charter garbled past `_NEXT_CHARTER` ("J'. Hi gfa"), gives both readers
    # its "J'" as 1. No row of the volume is written so (the 30 written 1
    # read primo, p'mo or prim), so refusing a lone "j" or "i" costs nothing
    if any(_letters(w) in ("i", "j") and _clause_word(w)
           for w in lenient["read"]):
        return STATED_LONE_LETTER, []
    return STATED_YEAR, [("regnal_year", n)]


class _StatedDays:
    """The witnesses a stated row's own day is dated by, from the stored rows
    alone (decision 1: the volume's text is not read again): the A.D. page
    heads the rows' own texts keep (`running_heads`), and the full dates
    the rows hold, in `entry_order`."""

    def __init__(self, rows: list):
        self.rows = rows
        self.heads = [(i, y) for i, r in enumerate(rows)
                      for y in running_heads(r["entry_text"])[0]]
        self.decisions = pd.load_month_decisions()
        dated = [i for i, r in enumerate(rows)
                 if r["entry_date"] and len(r["entry_date"]) >= 10]
        self.dated = dated

    def day_of(self, r) -> tuple[int, int] | None:
        """(month, day) the parser reads in the row's date words."""
        m = pd.DATE_RE.search(r["raw_date_text"] or "")
        if not m:
            return None
        day = roman(m.group(1))
        month = (self.decisions.get(_letters(m.group(2)))
                 or pd.month_of(m.group(2))[0])
        return (month, day) if day and month else None

    def window(self, i: int) -> tuple[int, int] | None:
        """The A.D. years of the nearest page heads before row `i` and at or
        after it, lowest first; None where one side keeps none."""
        k = bisect.bisect_left([h[0] for h in self.heads], i)
        if k == 0 or k == len(self.heads):
            return None
        b, a = self.heads[k - 1][1], self.heads[k][1]
        return min(a, b), max(a, b)

    def frame(self, i: int) -> tuple[str | None, str | None]:
        """The full dates of the nearest dated rows before and after `i`."""
        k = bisect.bisect_left(self.dated, i)
        before = self.rows[self.dated[k - 1]]["entry_date"] if k else None
        after = (self.rows[self.dated[k]]["entry_date"]
                 if k < len(self.dated) else None)
        return before, after

    def date_of(self, i: int, n: int) -> tuple[str | None, str | None]:
        """(the date row `i`'s own day takes in regnal year `n`, None) or
        (None, why not)."""
        got = self.day_of(self.rows[i])
        if got is None:
            return None, DAY_NONE
        month, day = got
        years = _years(n, f"0000-{month:02d}-{day:02d}")
        if not years:
            return None, DAY_NO_YEAR
        if len(years) > 1:
            return None, DAY_TWO
        y = years[0]
        if not jdate.is_valid(y, month, day):
            return None, DAY_IMPOSSIBLE
        win = self.window(i)
        if win is None:
            return None, DAY_NO_HEADS
        if not win[0] <= y <= win[1]:
            return None, DAY_OUTSIDE
        date = jdate.iso(y, month, day)
        if not self.framed(i, date):
            return None, DAY_UNFRAMED
        return date, None

    def framed(self, i: int, date: str) -> bool:
        """Whether the dated rows either side of row `i` frame `date` within
        `FRAME_DAYS` (`etl.regnalrefused` asks it of its own rows too)."""
        before, after = self.frame(i)
        return bool(before and after
                    and _days(before, date) >= -FRAME_DAYS
                    and _days(date, after) >= -FRAME_DAYS)


def _days(a: str, b: str) -> int:
    """Days from `a` to `b` (ISO, Julian)."""
    return jdate.jdn(*jdate.parse_iso(b[:10])) - jdate.jdn(
        *jdate.parse_iso(a[:10]))


def _date_cells(date: str) -> list[tuple]:
    """The date's cells; `survey` drops one the row already holds (its
    month, mostly: the parser kept the month of the 109 on 2026-12-10)."""
    y, m, _d = jdate.parse_iso(date)
    return [("entry_date", date), ("year", y), ("month", m),
            ("date_confidence", "inferred")]


def _cells(r, n: int, y: int, d: str) -> list[tuple]:
    new = [("entry_date", f"{y}{d[4:10]}"), ("year", y), ("regnal_year", n)]
    if r["mark"] is not None:
        new.append((rfd.FLAG, None))     # the heading states it: unmarked
    return new


def apply(conn: sqlite3.Connection, got: dict, path: str | None = None,
          write: bool = True) -> int:
    """Write the cells, every original on disk first (`write=False` saves
    the originals and stops)."""
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo=UNDO, write=write, owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def report(conn: sqlite3.Connection, got: dict) -> None:
    print(f"  rows of {VOLUME}: {got['seen']:,}")
    print(f"  roll headings read: {len(got['headings'])}")
    for h in got["headings"]:
        flag = (" (Exemplar: governs nothing)" if h["exemplar"] else
                f" REFUSED: {h['refused']}" if h["refused"] else "")
        print(f"    {h['slug']}  year {h['year']:>2}  from row {h['first']+1:>5}"
              f"  incipit {h['incipit']}{flag}")
    for cls, n in got["classes"].most_common():
        print(f"    {n:6,}  {cls}")
    print(f"  cells: {len(got['cells']):,} over {len(got['slugs']):,} rows;"
          f" counted years taken over: {len(got['taken_over'])};"
          f" years from the entries either side replaced:"
          f" {len(got['between_over'])}")
    for cls in (MARKED, HELD_BY_NAME, CLAUSE_STORED, CLAUSE_OTHER, CLAUSE_TWO,
                HEAD_OTHER, ALONE, COUNTED_OTHER, NO_YEAR, UNCERTAIN,
                BETWEEN_CLAUSE, BETWEEN_HEAD, STATED_HEADING, STATED_HEAD,
                STATED_ONE_READER, STATED_LONE_LETTER, STATED_DATED):
        for slug in got["rows"].get(cls, []):
            print(f"      {slug}  {cls}")
    if got.get("no_date"):
        print(f"  stated years written with no date: {len(got['no_date'])}")
        for why, k in collections.Counter(got["no_date"].values()).most_common():
            print(f"    {k:6,}  {why}")
        for slug, why in got["no_date"].items():
            print(f"      {slug}  {why}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.rollheadingyears",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the years (ledger first)")
    ap.add_argument("--write-ledger", action="store_true",
                    help="save the proposals and their originals; the corpus"
                         " is not written")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--without-stated", action="store_true",
                    help="leave out the third slice (the undated rows holding"
                         " a stated year their roll's heading refutes): a"
                         " report of the earlier slices alone")
    args = ap.parse_args(argv)
    if sum((args.apply, args.revert, args.write_ledger)) > 1:
        print("  --apply, --write-ledger and --revert are one at a time:"
              " nothing done", file=sys.stderr)
        return 2
    if args.without_stated and (args.apply or args.revert
                                or args.write_ledger):
        print("  --without-stated is a report: a write without the third"
              " slice would leave the roll heading gate's remedy short of"
              " the cells the ledger holds. Nothing done", file=sys.stderr)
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
    got = survey(conn, stated=not args.without_stated)
    report(conn, got)
    if not got["seen"]:
        print(f"  no row of {VOLUME} in this corpus: nothing judged",
              file=sys.stderr)
        return 2
    if args.apply or args.write_ledger:
        n = apply(conn, got, args.ledger, write=args.apply)
        verb = "wrote" if args.apply else "proposed"
        n = n if args.apply else len(got["cells"])
        print(f"\n  {verb} {n:,} cells ({len(got['slugs']):,} entries) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        if args.apply:
            report(conn, survey(conn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
