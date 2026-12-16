"""The regnal year a confident date falls in, written and marked as counted.

73,582 of the 584,660 served entries carried no `regnal_year` on 2026-10-26
and still did on 2026-11-09. A run of 26 October (`d8609584`) counted the
year from the date on the page and wrote nothing, because
`entries.regnal_year` is what the record says (`etl.aalt.parse_diplomatic`:
"a column is a claim") and the regnal repairs read it as a witness beside the
date, which a number counted from the date agrees with by construction. The
owner asked for it written. So this pass writes it into `regnal_year`, sets
`regnal_year_from_date = 1` beside it, and every pass that reads the column
as a witness reads it through `stated_regnal_sql`, which hides a counted
year: each of them sees exactly the corpus it saw before this pass ran. The
page says "from the date" beside a counted year.

What the sum can reach, on the served corpus of 2026-11-09 (`survey`):

    58,738  papal letters, dated by the pope's year: no English regnal year,
            by rule (`etl.itemtypes.NON_CROWN_SERIES`; `parse_papal` writes
            none), however the letter is filed for browsing
     8,974  crown entries with no date at all: nothing to count from
       321  crown entries whose date the corpus marks uncertain: a year
            counted from it would make a confident claim of it (decision 3)
       536  crown entries whose own dating clause closes with an "anno" the
            reader did not stand behind (`parse_diplomatic.ANNO_RE`, in its
            own window): the clerk's words are the witness to read, and one
            of them (Rotuli Chartarum, Marlborough, 3 July 1214, "anno r. n.
            xvij") contradicts the count
     5,013  WRITTEN: a crown entry, a full day the corpus stands behind,
            inside its own king's reign (`etl.aalt.reigns.regnal_of_day`)

On 2026-11-10 the 536 held for an "anno" were read (`anno_reads`): 55 whose
every "anno" reads the year the day gives are written too, marked as the
5,013 are, and 481 stay left: 296 whose every "anno" reads another year,
103 no number, 24 only "eodem", 58 a mix of those. The 8,974 undated and
the 321 uncertain are unchanged: no sum reaches them.

On 2026-12-05 the 472 then held were read again (`anno_names`): 27, all
canonical, are written, marked as the rest are. In each, `regnal_in` read
the clause's last numeral from the next writ's words ("D' coput" as 500,
"m" as 1000, "MmL" as 2050), a number the reign never had, while the
clause's first number, after the "r. n." the scan misreads ("f. fi.",
"'Ic."), is the year the day gives: Rotuli Litterarum Clausarum I 22,
Rotuli Chartarum 4, the Excerpta e Rotulis Finium 1 (10 of the 27 read
right on their scans by an independent review). The words read past are
the next writ's for most, a running head's for 2, and for 3 the writ's own
body, where its "anno" is a term it recites; 7 are "T. ut s." writs whose
"anno" is the writ above's clause carried into their opening, as on 10
November. 56 more name their day's year first where the reader's last
numeral is a year the reign had (6 from "Vic."): two readings of one
clause, left for the scan.

On 2026-12-06 the scan was read (`anno_reads_to_the_next_writ`): the 56
were 53 once the review's two guards were in, and in 40 the reader's
other year is the next writ's address, "Rex Vic. Warewic.", which the
scan reads "Rzx Vié." (6), its "et" read "X" (10). 6 of 6 read on their
leaves print the clause's own number, the year the day gives, as its last
word before "REX". So each held clause is read again cut where the next
writ opens (`NEXT_WRIT_RE`), and the count is written where every clause
so cut reads it: 53 entries, all canonical (Rotuli Litterarum Clausarum I
51, II 2), the 40 and 13 whose first tokens hold the scan's "ii" for "ñ."
beside the clerk's number. 392 stay held.

On 2026-12-07 the held clauses were read from the front again
(`anno_reads_past_its_number`): 13 of the 392 name their day's year first
while the reader, taking the LAST numeral, read on into the scan's "i" for
"⁊" or "ī" ("i Epm Wintoñ"), a brace before the next writ ("| f j Rz"), a
sum ("D' vij. libr.", "x. marc."), the day of the writ's own teste after a
recited term ("ij. die Febr."), a warrant's initial ("M." for 1000) or a
running head ("84 ROTULI L", 50). The first
number stands where every numeral after it counts money or a day, is a lone
"i" or "j", or is no year of the reign, the clause cut where the next writ
or a running head begins: 12 entries, all canonical (Rotuli Litterarum
Clausarum I 6, II 2, the Excerpta e Rotulis Finium 3, Rotuli Chartarum 1).
Over the 70 dated crown clauses with a lone "i" or "j" after the clerk's
number, the day gives his number 60 times, another year 10, and the
letter's 1 never. 380 stay held.

Later on 2026-12-07 the held clauses were read for the editors' words
(`anno_heads_the_next_roll`): in 12 of the 380 the one "anno" after the
writ's teste is no clause of the clerk's at all but Roberts' heading of the
next roll of the Excerpta e Rotulis Finium, "Anno 4° Hen. III. memb. 9.",
printed where that regnal year's fine roll begins, in Arabic figures with a
degree mark (the clerk writes "anno r. n. iiij."); `regnal_in`, which reads
Roman numerals only, read in the 11 written the king's "III" as 3 (5), "ILL"
as 99, the next writ's "Vié" as 6, a stray "D" as 500, and nothing (3). Over
the Excerpta's 47 such headings (the corpus holds 53: 6 more are the
Calendarium Inquisitionum's year headings), every one Henry III's, 15 stand
after a writ's teste: 13 name the
year after the writ's day's (one beside a year its writ states, 48 under
the heading's 49), 1 its own, a part's heading, and 1 follows an undated
writ. A heading naming the next year, the writ within a fortnight of it, is
written as the count it agrees with: 11 entries, all canonical (Excerpta
vol. 1 5, vol. 2 6), dated 2 to 7 days before 28 October, the last writs of
their roll; the first writ printed after the heading is dated in the next
year for 9 of them. Left: the part's heading ("Anno 26° Hen. III. P."),
whose part number the row's text cuts off, and a row holding eight
"anno"s. 369 stay held.

Later the same day (GAP 2's twenty-sixth run) the 369 were read again. Three
more headings: the king cut to "He." where the row's text ends ("Anno 17°
He.", "Anno 30° He.", the rest, "n. III. memb. 10.", opening the next row)
and the degree mark read "?" ("Anno 55? Hen. ITT."), each read on its scan
as "Anno 17° Hen. III. memb. 10." (30°, 55°) after a rule below the teste:
written, 1 to 13 days before 28 October. And 31 whose one "anno" ends the row
with no number at all (`anno_continues_in_the_next_row`): the parser cut the
dating clause there, and the next row of the volume opens with the clerk's
number ("primo. Johannes Dei gratia ...", "ctavo. Et sciend ...", the cut
word "o" joined to it). Where that number is the year the day gives they are
written (Rotuli Chartarum 20, Rotuli Litterarum Clausarum I 11, all
canonical; 4 of 4 drawn at random read on their scans, each printing the
whole clause, "anno regni nri octavo.", "... primo.", "... scdo."). 17 read
another year from the next row (the Rotuli Chartarum's charters of November
and December 1200 "primo", of 1214 "decimo septimo" or "xviij"): the date
is the doubtful part there, and they stay held. 335 stay held.

5,436 of the 5,549 with a confident date are writs of the Record
Commission's Latin editions and the Latin fine rolls, dated by the editors'
page heads where no regnal year of the clerk's stood up.

ONE STATED YEAR IS COUNTED OVER: a year of John's the arithmetic accepted
after it had ended (2026-12-12, `past_its_end`). John's regnal years ran from
Ascension Day, a moveable feast, so 6 John began 3 June 1204 and 7 John on 19
May 1205; `etl.aalt.reigns.reign_year_exact` places a day before its year's
start month and day in the next calendar year without asking whether the next
regnal year has begun, so "20 May, 6 John" came out 20 May 1205, a day of 7
John, and `parse_diplomatic` carries the last year a clause stated across the
feast. Asked of every reign, regnal year and day (257,424 asks), the
arithmetic differs from a bounded one for John's alone. 60 served rows (all
canonical) held such a year; 58 of them carried, the parser's own replay of
Rotuli Chartarum and Rotuli Litterarum Clausarum I says, from a clause before
them (`docs/review/2026-12-12-johns-year-carried-past-ascension.md`). Where the
row's own text stands with the count (`_judged`, the same readers as above), a
row dated in full beside it comes within 45 days (`_beside_its_rows`: Rotuli
Chartarum `-00778`'s "Mai-cii" is Marcii misread, between rows of 5 and 6
March 1201), and no hold names it (`ENDED_HELD_BY_NAME`: RLC I's fragment of
16 John's roll, misfiled under 12 and dated May 1209 by the carry), the year
its day falls in is written over the one it held, marked counted, the ended
year the ledger's original: 45 rows, written on 2026-12-12. A row whose own
clause names the ended year is left (two of the 60, Rotuli Chartarum `-01089`
and `-01143`: the number was right and the day misread, so their scans date
them, `etl.regnalturnover --ascension`), as is one another pass's ledger
wrote. Changing the arithmetic itself is not this pass's: a plain refusal
would undate a row on any re-parse where the page heads span two years
(`TODO.md`).

Every cell goes through `etl.refile.write_cells` with its original (NULL, or
the ended year a stated row held) in `data/aalt/regnal_years_from_dates.csv`,
two cells an entry: the year and the mark. `--revert` puts both back. A later pass that moves a counted
entry's date leaves its year stale; `etl.verify`'s
`check_every_regnal_year_counted_from_a_date_still_agrees_with_it` says so.

    python3 -m etl.regnalfromdate <db>            # report, read-only
    python3 -m etl.regnalfromdate <db> --apply    # write (ledger first)
    python3 -m etl.regnalfromdate <db> --revert   # put the originals back
"""
from __future__ import annotations

import argparse
import collections
import difflib
import os
import re
import sqlite3
import sys
import unicodedata

from etl import refile
from etl.aalt.parse_diplomatic import (ANNO_RE, ANNO_WINDOW, EODEM_RE,
                                       _ordinal, regnal_in)
from etl.aalt.parse_latin import ORDINALS, roman
from etl import jdate
from etl.aalt.reigns import (regnal_of_day, regnal_start, reign_year,
                             reign_year_exact)
from etl.db import connect
from etl.itemtypes import issued_by_crown

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "regnal_years_from_dates.csv")
PROPOSER = "etl.regnalfromdate"
FLAG = "regnal_year_from_date"
COUNTED = 1     # counted from the entry's own confident date (this pass)
BETWEEN = 2     # stated by the rows printed either side (etl.regnalbetween)
WITHDRAWN = ("no longer proposed: the entry's date, king or dating clause"
             " no longer gives this regnal year")

WRITTEN = "written: counted from a confident day inside its king's reign"
ANNO_AGREES = ("written: counted from a confident day, and every \"anno\" its"
               " text holds reads the same year")
ANNO_NAMES = ("written: counted from a confident day, and every \"anno\" its"
              " text holds names that year as its first number, where the"
              " reader read on past it to a number the reign never had")
ANNO_TO_NEXT = ("written: counted from a confident day, and every \"anno\" its"
                " text holds reads that year once cut where the next writ"
                " opens (\"Rex\"), whose words the reader had read on into")
ANNO_PAST = ("written: counted from a confident day, and every \"anno\" its"
             " text holds names that year first, every numeral the reader"
             " read after it a sum, a day, a lone letter or no year at all")
ANNO_HEADING = ("written: counted from a confident day, and its one \"anno\""
                " is the editors' heading of the next roll printed after its"
                " teste (\"Anno 4° Hen. III.\"), the year after, within a"
                " fortnight")
ANNO_NEXT_ROW = ("written: counted from a confident day, and its one \"anno\""
                 " ends its row with no number, the clerk's number opening the"
                 " next row (the parser cut the clause there), the same year")
ANNO_CATMUS = ("written: counted from a confident day, and its own dating"
               " clause, which the stored text misreads, names that year in"
               " CATMuS's reading of its page")
ANNO_EODEM = ("written: counted from a confident day, and its own dating"
              " clause says \"anno eodem\", the same year as the writ above,"
              " which the nearest rows stating a year above and below it both"
              " state")
PAPAL = "left: a papal letter, dated by the pope's year, no English one"
NO_DATE = "left: a crown entry with no full date to count from"
UNCERTAIN = "left: a crown entry whose date the corpus marks uncertain"
ANNO = ("left: its own dating clause states a year (\"anno\") the reader"
        " did not stand behind")
OUTSIDE = "left: a date outside its own king's reign"
STALE = ("stale: counted from a date the entry no longer holds"
         " (revert, then apply)")
BETWEEN_HELD = ("left: its year was written from the rows printed either"
                " side (etl.regnalbetween); revert that to count it here")
# The reigns whose regnal years run from a moveable feast, so that the
# arithmetic can give a day to a year that has ended (`past_its_end`): asked
# of every reign, regnal year and day (2026-12-12, 257,424 asks), the bounded
# and unbounded arithmetic differ for John's alone, 284 times.
MOVEABLE = ("john",)
ENDED = ("written: a stated regnal year that had ended by its own confident"
         " day, counted from the date")
ENDED_LEFT = "left: a stated regnal year that had ended by its day, and "
ENDED_HELD = ENDED_LEFT + "another pass's ledger wrote that year"
# How near a row dated in full beside it must come to a day past its stated
# year's end, as `etl.latinday` frames a Latin writ's day: a stale carry sits
# in a run of the new year's first days (all 54 within 14 days of a row
# beside them, 2026-12-12), where a misread month stands apart (Rotuli
# Chartarum `-00778`, "vj. die Mai-cii" read as May for Marcii, 61 and 62
# days from the rows of 5 and 6 March either side; its stated 2 is right).
ENDED_FRAME_DAYS = 45
# Rows past their stated year's end whose DATE is no day the carry gave,
# held by name, as `etl.rollheadingyears.HELD` holds `-01030` (the
# independent review, 2026-12-12). RLC I prints after "Desunt Rotuli de annis
# regni Regis Johannis decimo et undecimo" a "Fragmentum Rotuli Litterarum
# Clausarum de anno regni Regis Johannis duodecimo", and the editors' own
# note says it belongs to 16 John's roll ("Hoc Fragmentum erronice ad annum
# duodecimum ascribitur, portio esse exemplaris Rotuli anni sextidecimi"):
# the parser carried 10 across the note and the heading, so its rows hold 13
# and 14 May 1209, where the same writs stand on the 16 John roll stating 16
# (`-02660` and `-04078`, `-02665` and `-04083`). A year counted from 1209
# would be counted from a wrong date. Their re-date is `TODO.md`'s.
_FRAGMENT = ("the fragment of 16 John's roll printed after the wanting rolls"
             " of 10 and 11 John, headed 12 John (the editors' own note says"
             " it is misfiled): its date is no day of 1209")
ENDED_HELD_BY_NAME = {
    f"close-ia_rotuli-litterarum-clausarum-vol-1-{n:05d}": _FRAGMENT
    for n in (2659, 2660, 2661, 2663, 2664, 2665, 2666, 2667, 2668)}
ENDED_NAMED = ENDED_LEFT + "held by name: its date is no day the carry gave"
ENDED_APART = (ENDED_LEFT + f"no row dated beside it comes within"
               f" {ENDED_FRAME_DAYS} days of its day (a misread day or month,"
               " not a year carried past its end)")


def ended_left(cls: str) -> str:
    """The class of a stated year past its end that `judge` leaves (`cls`)."""
    return ENDED_LEFT + (cls[len("left: "):] if cls.startswith("left: ")
                         else cls)


def has_flag(conn: sqlite3.Connection) -> bool:
    return FLAG in {r[1] for r in conn.execute("PRAGMA table_info(entries)")}


def stated_regnal_sql(conn: sqlite3.Connection, alias: str | None = "e") -> str:
    """`regnal_year` as the record states it: NULL where this pass counted it.

    The single home of that predicate. `etl.regnalmisread`,
    `etl.regnalturnover`, `etl.headrefusal`, `etl.sequence`,
    `etl.collapsedday`, `etl.refile` and `etl.verify` read `regnal_year` as a
    witness beside the date, and a year counted from the date would agree
    with it by construction, so each reads it through this expression and
    sees the corpus it saw before the write. A year `etl.regnalbetween`
    wrote from the rows either side (mark 2) is hidden the same way: read
    back as the row's own statement, it would bracket its neighbours and
    vouch for itself. A corpus without the mark gives the bare column."""
    col = f"{alias}.regnal_year" if alias else "regnal_year"
    if not has_flag(conn):
        return col
    flag = f"{alias}.{FLAG}" if alias else FLAG
    return f"(CASE WHEN {flag} IN ({COUNTED}, {BETWEEN}) THEN NULL ELSE {col} END)"


# The editors' heading of a roll, printed in the text where a regnal year's
# fine roll begins (the Excerpta e Rotulis Finium, "Anno 4° Hen. III. memb.
# 9."): a number in Arabic figures, a degree mark (the scan's "°", "o", "*",
# "^" or "?"), then the king. The clerk's own clause is "anno r. n. iiij.", in
# Roman numerals, so nothing he wrote has this shape.
HEADING_RE = re.compile(r"\W{0,3}(\d{1,2})\s*[°ºo*^?]?\s*(Hen|He|H)\b",
                        re.I)
# The kings a heading has been measured for: the corpus's 53 headings (the
# Excerpta's 47, the Calendarium Inquisitionum's 6) are all Henry III's
# (2026-12-07), and another king's would be read by nobody. The king cut to
# "He." (`90772-00936`, `-01628`: the row's text ends there, "n. III. memb."
# going to the next row) and the degree mark read "?" (`90774-01383`, "Anno
# 55? Hen. ITT.") are read too: on their scans all three print "Anno 17°
# Hen. III. memb. 10.", "Anno 30° Hen. III. memb. 20." and "Anno 55° Hen.
# III. memb. 15." after a rule below the writ's teste (2026-12-07, GAP 2's
# twenty-sixth run).
HEADING_KINGS = {"hen3": ("hen", "he", "h")}
# How near the end of its regnal year a writ printed before the next roll's
# heading may stand: the 14 written stand 1 to 13 days before 28 October.
HEADING_DAYS = 14


# The same heading inside a clause's window, which `ANNO_RE` runs four full
# stops on ("anno r. n. vj. Anno 4° Hen. III").
HEADING_WITHIN_RE = re.compile(
    r"\banno\s+\d{1,2}\s*[°ºo*^?]?\s*(?:Hen|He|H)\b", re.I)


def _a_heading_among(annos: list) -> bool:
    """Is any of these "anno" clauses the editors' heading of a roll
    (`HEADING_RE`), or does one run on into it, whatever king it names?
    Every reader of the clerk's clause refuses such an entry: the heading's
    "III" is the king's, and `regnal_in` reads it as the year 3 (2026-12-07's
    review)."""
    return any(HEADING_RE.match(m.group(1)) or
               HEADING_WITHIN_RE.search(m.group(1)) for m in annos)


def _annos(text: str | None, raw_date_text: str | None) -> list:
    """The "anno" clauses of an entry's own dating clause: the one in the
    window `parse_diplomatic` searched, `ANNO_WINDOW` characters after the
    printed date words; where those words are not in the text, every one."""
    text = text or ""
    if raw_date_text and raw_date_text in text:
        end = text.rfind(raw_date_text) + len(raw_date_text)
        m = ANNO_RE.search(text, end, end + ANNO_WINDOW)
        return [m] if m else []
    return list(ANNO_RE.finditer(text))


def states_a_year_of_its_own(text: str | None, raw_date_text: str | None) -> bool:
    """Does the entry's dating clause carry an "anno"? The window is the one
    `parse_diplomatic` searched, `ANNO_WINDOW` characters after the printed
    date words; where those words are not in the text, any "anno" counts."""
    return bool(_annos(text, raw_date_text))


def anno_reads(text: str | None, raw_date_text: str | None) -> int | None:
    """The one regnal year every "anno" `states_a_year_of_its_own` finds
    states, read by `parse_diplomatic.regnal_in`, the reader that left it;
    None where any says "eodem", any holds no number it can read, or two
    differ.

    On the served corpus of 2026-11-10 the 536 entries held back for an
    "anno" read 55 the year their day gives (the other 481 another year,
    no number, "eodem", or a mix), and those 55 are written. They are two kinds, and
    neither is read as a stated year: the count is what is written, marked
    as counted. In 6 the "anno" follows the entry's own printed date words,
    so the clerk and the day name one year. The other 49 carry no date
    words of their own: each closes "T. ut supra", dated as the writ above,
    and its "anno" is the writ above's clause carried into its text (23 in
    its first 80 characters) or a day the writ recites. Neither is a
    witness to this writ's day; what matters is that nothing in its text
    stands against the count, which was all the hold was for."""
    got = set()
    annos = _annos(text, raw_date_text)
    if _a_heading_among(annos):
        return None
    for m in annos:
        n, _eodem = regnal_in(m.group(1))   # "eodem" gives no number
        if n is None:
            return None
        got.add(n)
    return got.pop() if len(got) == 1 else None


# How many tokens of an "anno" clause its own numeral stands among: "anno r.
# n. ix°." puts two abbreviations before it, which the scan reads as "f.
# fi.", "r. D.", "'Ic.", "T,c.", or drops ("anno vij.").
CLAUSE_TOKENS = 3


def clause_names(tail: str, king: str | None) -> int | None:
    """The one regnal year of `king` that the first `CLAUSE_TOKENS` tokens of
    an "anno" clause read, as a Roman numeral or an ordinal word; None where
    the clause says "eodem", or where none or two of them read one.

    `regnal_in` reads a clause from the back, its LAST numeral, because the
    abbreviations before the number can read as one ("'Ic." as 99). But
    `ANNO_RE` lets a clause run four full stops on, past its number into the
    words after it, and there the last numeral is their letters: on the
    served corpus of 2026-12-05, 27 entries held for an "anno" read 500 from
    "D' coput", 50 from "L.", 1000 from "m", 2050 from "MmL", where the
    clause's first number is the year the entry's day gives. Read from the
    front, a token is a number only where it is a year the king's reign had,
    so "'Ic." (99) and "D" (500) are passed over as no number.

    Two refusals an independent review asked for (2026-12-05): a numeral
    the scan split at its superscript ("x° vj°" for 16, as leaf 360 of
    Rotuli Litterarum Clausarum I prints "x°iiij°") reads as its first part,
    so the number is refused where the token after it is a number of the
    reign too; and a word `_ordinal` reads by its last letter alone
    ("pdco", predicto, as septimodecimo) is no ordinal unless it keeps the
    word's first letter too, as a contraction does ("sedo", "scdo")."""
    if EODEM_RE.search(tail):
        return None
    words = [w for w in re.split(r"[\s.,;:]+", tail) if w]
    got: dict = {}
    for i, w in enumerate(words[:CLAUSE_TOKENS]):
        n = _clause_number(w, king)
        if n is not None:
            got.setdefault(n, i)
    if len(got) != 1:
        return None
    (n, i), = got.items()
    if i + 1 < len(words) and _clause_number(words[i + 1], king) is not None:
        return None
    return n


def _clause_number(word: str, king: str | None) -> int | None:
    """The regnal year of `king` one token reads, or None."""
    s = re.sub(r"[^A-Za-z]", "", word)
    if not s:
        return None
    n = _ordinal(s)
    if n is not None and not any(v == n and k[0] == s[0].lower()
                                 for k, v in ORDINALS.items()):
        n = None
    if n is None and re.fullmatch(r"[ivxlcdmjIVXLCDMJ]+", s):
        n = roman(s)
    if n is not None and reign_year(king, n, None) is not None:
        return n
    return None


def anno_names(text: str | None, raw_date_text: str | None,
               king: str | None) -> int | None:
    """The year every "anno" `states_a_year_of_its_own` finds names as its
    first number (`clause_names`), only where `regnal_in`'s own reading of
    each is a number `king`'s reign never had; else None.

    Narrow on purpose. Where the reader's last numeral is a year the reign
    had (6 from "Vic.", 2 from "ii" for a misread "n."), the two readings of
    one clause disagree and only the scan can say which is the clerk's: on
    2026-12-05, 56 such entries named their day's year first and stayed
    left. The scan said (2026-12-06): the other number is the next writ's,
    and `anno_reads_to_the_next_writ` reads them.
    A reading the reign never had is no year at all, so the clause's first
    number is the only reading of it left, and it agrees with the day."""
    got = set()
    annos = _annos(text, raw_date_text)
    if _a_heading_among(annos):
        return None
    for m in annos:
        n, eodem = regnal_in(m.group(1))
        if eodem or n is None or reign_year(king, n, None) is not None:
            return None
        named = clause_names(m.group(1), king)
        if named is None:
            return None
        got.add(named)
    return got.pop() if len(got) == 1 else None


# The next writ's opening as these scans read it. A writ of the Record
# Commission's Latin rolls opens "Rex Vic. Warewic. &c." (the king to the
# sheriff), and the scan reads its small capitals "Rzx", "Rrx", "Rrzx",
# "Rxx", "REx", "Rx", "Rrex", "Kex" or "Rz": on the served corpus of
# 2026-12-06 it matches inside 1,128 "anno" clauses, in 21 forms, every one
# a reading of "Rex". Capital R only, so the clause's own "r. n." (regni
# nostri) never matches.
NEXT_WRIT_RE = re.compile(r"(?<![A-Za-z])(?:R[A-Za-z]{0,2}x|Kex|Rz)(?![A-Za-z])")


def anno_reads_to_the_next_writ(text: str | None,
                                raw_date_text: str | None) -> int | None:
    """`anno_reads` with each "anno" clause cut where the next writ opens
    (`NEXT_WRIT_RE`): the one year `regnal_in` reads in every clause so cut,
    or None where any says "eodem", reads no number, or two differ.

    `ANNO_RE` lets a clause run four full stops on, and in the Record
    Commission's Close Rolls the words after the clerk's number are the next
    writ's: "anno r. n. ix. Rex Vic. Warewic." reads 6 from "Vic." (the
    sheriff), 10 from "X" (its "et"), 1 from "J." (an addressee's initial),
    5 from "V.", each a year the reign had, so `anno_names` (which wants a
    reading the reign never had) left them. Read on their scans
    (2026-12-06), 6 of 6 print the year their day gives as the clause's last
    word before the next writ ("anno r. ñ. ix°." then "REX Vic Warewic.";
    leaves 146, 154, 176, 255, 421 and 681 of Rotuli Litterarum Clausarum
    I). A clause with no next writ in it reads as it did, and one whose cut
    leaves another number, or none, stays left."""
    got = set()
    annos = _annos(text, raw_date_text)
    if _a_heading_among(annos):
        return None
    for m in annos:
        tail = m.group(1)
        opens = NEXT_WRIT_RE.search(tail)
        if opens is not None:
            tail = tail[:opens.start()]
        n, eodem = regnal_in(tail)
        if eodem or n is None:
            return None
        got.add(n)
    return got.pop() if len(got) == 1 else None


# A running head the clause ran into: the page number, then the title in
# capitals ("84 ROTULI LITTERARUM CLAUSARUM."), whose "L" the reader read
# as 50. Capitals of four letters or more, so a place ("Westm") is no head.
RUNNING_HEAD_RE = re.compile(r"\b\d{1,4}\s+[A-Z]{4,}\b")
# What a numeral counts when the next word is one of these: money ("vij.
# lib.", "x. marc." read "maré") or a day ("ij. die"). Either way it is no
# year of the reign, which a clause states as "anno r. n. vij.", no noun after.
COUNTS_SOMETHING = ("lib", "mar", "sol", "den", "die")
# The scan's "i" for the clerk's "⁊" (et: "⁊ Epm Wintoñ" read "i Epm") and
# for "ī" (in: "ī pte solucionis"), and its braces and marks ("4j", "f j"),
# which `regnal_in` reads as 1.
LONE_LETTERS = ("i", "j")


def _is_numeral(word: str) -> int | None:
    """The number `regnal_in` would read one word as, or None."""
    s = re.sub(r"[^A-Za-z]", "", word)
    if not s:
        return None
    n = _ordinal(s)
    if n is None and re.fullmatch(r"[ivxlcdmjIVXLCDMJ]+", s):
        n = roman(s)
    return n


def anno_reads_past_its_number(text: str | None, raw_date_text: str | None,
                               king: str | None) -> int | None:
    """The year every "anno" `states_a_year_of_its_own` finds names first
    (`clause_names`), cut where the next writ opens or a running head
    begins, where every numeral `regnal_in` could read after that number is
    no year: one counting money or a day (the next word `COUNTS_SOMETHING`),
    a lone "i" or "j", or a number the reign never had. Else None.

    `regnal_in` reads a clause's LAST numeral, and on the served corpus of
    2026-12-07 13 entries held for an "anno" name the year their day gives
    first, where the reader read on: the scan's "i" for "⁊" or "ī" ("anno
    r. n. v. per eundem i Epm Wintoñ", 1), a brace before the next writ ("|
    f j Rz", 1), a sum or a margin note's ("D' vij. libr. redd.", 7; "xxvj.
    et x. marc.", 10), the day of the writ's own teste after a recited
    term's "anno" ("ij. die Febr.", 2), a warrant's initial ("p Magtm M.
    Belet.", 1000) or a running head ("84 ROTULI L", 50). All 12 read on
    their scans by an independent review print the year written. This reads 12
    of them; the 13th holds "Huc Malet v[enit]" cut at the window's end on
    "v", a year the reign had, and stays left.

    A lone letter beside the number may be the number's own part, split at
    its stop ("xx. j." for xxj): `clause_names` already refuses a number
    whose next word is a year of the reign, so a lone letter accepted here
    always stands a word or more away from it."""
    got = set()
    annos = _annos(text, raw_date_text)
    if _a_heading_among(annos):
        return None
    for m in annos:
        tail = m.group(1)
        for cut in (NEXT_WRIT_RE, RUNNING_HEAD_RE):
            at = cut.search(tail)
            if at is not None:
                tail = tail[:at.start()]
        named = clause_names(tail, king)
        if named is None:
            return None
        words = [w for w in re.split(r"[\s.,;:]+", tail) if w]
        first = next(i for i, w in enumerate(words[:CLAUSE_TOKENS])
                     if _clause_number(w, king) == named)
        if re.sub(r"[^A-Za-z]", "", words[first]).lower() in LONE_LETTERS:
            return None    # the scan's "ñ." read as "i" ("f, i. vp."), no year
        for j in range(first + 1, len(words)):
            n = _is_numeral(words[j])
            if n is None:
                continue
            after = (re.sub(r"[^A-Za-z]", "", words[j + 1]).lower()
                     if j + 1 < len(words) else "")
            if after.startswith(COUNTS_SOMETHING):
                continue
            if re.sub(r"[^A-Za-z]", "", words[j]).lower() in LONE_LETTERS:
                continue
            if reign_year(king, n, None) is None:
                continue
            return None
        got.add(named)
    return got.pop() if len(got) == 1 else None




def is_a_heading(tail: str, king: str | None) -> int | None:
    """The year an "anno" tail names where it is the editors' heading of a
    roll of `king` (`HEADING_RE`), else None."""
    h = HEADING_RE.match(tail)
    if h is None or h.group(2).lower() not in HEADING_KINGS.get(king, ()):
        return None
    return int(h.group(1))


def anno_heads_the_next_roll(text: str | None, raw_date_text: str | None,
                             king: str | None, date: str | None) -> int | None:
    """The year the writ's day gives, where every "anno"
    `states_a_year_of_its_own` finds is the editors' heading of the NEXT
    roll printed after its teste (`is_a_heading`: "... xxiij die Oct. Anno
    4° Hen. III. memb. 9."), naming the year after the day's, and that year
    begins within `HEADING_DAYS` of the day. Else None.

    The heading names the roll the writs printed after it belong to, so a
    writ printed before it is the last of the roll before: the year its day
    gives (from the editors' page heads) and the roll the next heading
    begins are two printed witnesses, and they meet. A heading naming the
    writ's own year (a part's, "Anno 26° Hen. III. P.") or any other is
    left: a writ dated a year late would be followed by the heading of its
    own year's next roll, so only the year after is read."""
    if king not in HEADING_KINGS or not date or len(date) < 10:
        return None
    n = regnal_of_day(king, date)
    if n is None:
        return None
    annos = _annos(text, raw_date_text)
    if not annos:
        return None
    if any(is_a_heading(m.group(1), king) != n + 1 for m in annos):
        return None
    start = regnal_start(king, n + 1)
    if start is None:
        return None
    if not 0 < jdate.diff_days(jdate.iso(*start), date) <= HEADING_DAYS:
        return None
    return n


# The row's own clause may stop at "anno regni nostri", where the parser cut
# the entry and gave the clerk's number to the next row, which opens with it:
# Rotuli Chartarum "... anno regni nostri." then "primo. Johannes Dei gratia",
# Rotuli Litterarum Clausarum I "... anno regni nostri o" then "ctavo. p Pli de
# Lucy." (2026-12-07, GAP 2's twenty-sixth run). At most this many tokens of
# the formula may stand after "anno" in the row.
NEXT_ROW_TAIL_TOKENS = 3
# A cut word left at the row's end: this many letters at most.
NEXT_ROW_FRAGMENT = 2
_OPENING_SPLIT = re.compile(r"[\s.,;:'\"*^»«|!?\-]+")
_OPENING_TOKEN = re.compile(r"[^\s.,;:'\"*^»«|!?\-]+")
_CLOSES = re.compile(r"[^\w\s]*\.")


def _opening_word(word: str, king: str | None) -> int | None:
    """The regnal year of `king` that one token opening the next row reads
    as an ordinal WORD, strictly: printed in full, or a contraction that
    keeps both its ends ("sedo", "scdo", "p'mo"). Never a suspension, which
    `parse_diplomatic._ordinal` allows inside a clause: at a row's opening an
    ordinary word is a suspension too ("qui" is no quinto)."""
    low = re.sub(r"[^A-Za-z]", "", word or "").lower()
    if not low:
        return None
    n = ORDINALS.get(low)
    if n is None and len(low) >= 3:
        fits = sorted((k for k in ORDINALS
                       if k[0] == low[0] and k[-1] == low[-1]
                       and _in_order(low, k)), key=len)
        n = ORDINALS[fits[0]] if fits else None
    if n is not None and reign_year(king, n, None) is not None:
        return n
    return None


def _opening_number(word: str, king: str | None) -> int | None:
    """The regnal year one opening token reads: an ordinal word
    (`_opening_word`) or a Roman numeral of two letters or more."""
    n = _opening_word(word, king)
    if n is not None:
        return n
    s = re.sub(r"[^A-Za-z]", "", word or "")
    # a lone letter is an initial ("J. Dei gratia") or a mark, never a year
    if len(s) >= 2 and re.fullmatch(r"[ivxlcdmjIVXLCDMJ]+", s):
        n = roman(s)
        if n is not None and reign_year(king, n, None) is not None:
            return n
    return None


def _in_order(short: str, long: str) -> bool:
    it = iter(long)
    return all(ch in it for ch in short)


def clause_ends_its_row(text: str | None, raw_date_text: str | None,
                        king: str | None) -> list[str] | None:
    """The words of the entry's one "anno" clause where it ends the row with
    no number: at most `NEXT_ROW_TAIL_TOKENS` tokens of the formula ("regni
    nostri", a cut word), no numeral, no "eodem", no heading. Else None."""
    text = text or ""
    annos = _annos(text, raw_date_text)
    if len(annos) != 1 or _a_heading_among(annos):
        return None
    m = annos[0]
    if text[m.end():].strip(" .,;:") or EODEM_RE.search(m.group(1)):
        return None                      # the clause does not end the row
    tail = m.group(1)
    words = [w for w in _OPENING_SPLIT.split(tail) if w]
    if not words or len(words) > NEXT_ROW_TAIL_TOKENS:
        return None
    if clause_names(tail, king) is not None or regnal_in(tail) != (None, False):
        return None                      # it holds a number of its own
    return words


def anno_continues_in_the_next_row(text: str | None, raw_date_text: str | None,
                                   king: str | None,
                                   following: str | None) -> int | None:
    """The clerk's number where the entry's one "anno" clause ends its row
    with none (`clause_ends_its_row`) and the next row in its volume opens
    with it: the first token, or a cut word at the row's end joined to it
    ("o" + "ctavo"), or two ordinal words that make one ("sexto decimo").
    None where nothing, or two numbers, can be read so.

    Measured on the served corpus of 2026-12-07 over the 366 entries held
    for an "anno": 31 read the year their day gives this way (Rotuli
    Chartarum 20, Rotuli Litterarum Clausarum I 11), 17 another year (the
    Rotuli Chartarum's charters of November and December 1200 read "primo",
    those of 1214 "decimo septimo" or "xviij": a date a year off, left)."""
    if not following:
        return None
    words = clause_ends_its_row(text, raw_date_text, king)
    if words is None:
        return None
    head = following[:120]
    spans = list(_OPENING_TOKEN.finditer(head))
    ow = [t.group(0) for t in spans]
    if not ow:
        return None
    got = set()
    last = re.sub(r"[^A-Za-z]", "", words[-1])
    if 0 < len(last) <= NEXT_ROW_FRAGMENT:
        j = _opening_number(last + ow[0], king)
        if j is not None:
            got.add(j)
    a = _opening_number(ow[0], king)
    if a is not None:
        two = len(ow) > 1 and _opening_number(ow[1], king) is not None
        # standing alone, the number closes its clause: a full stop after
        # it (or after the second of two words), OCR marks aside ("viij?.",
        # "ix*."). "Pro civibus", "quo warranto", "duo tonelli" run on.
        if not _CLOSES.match(head, spans[1 if two else 0].end()):
            a = None
    if a is not None:
        if two:
            # two ordinal WORDS may make one ("sexto decimo"), joined in
            # either order and read as a word, so any other number beside
            # it refuses: a numeral split at its superscript ("x. vj."), or
            # the next charter's "J." (John) read as 1, which a Roman join
            # made "xviij" into 19
            a = next((c for c in (_opening_word(ow[0] + ow[1], king),
                                  _opening_word(ow[1] + ow[0], king))
                      if c is not None), None)
            if a is None:
                return None              # two numbers that make none
        got.add(a)
    return got.pop() if len(got) == 1 else None


# --- the clause in CATMuS's reading of the page ------------------------------
#
# The stored texts of the Latin record editions are the Archive's djvu
# reading, and where it sets a numeral with a superscript ending it drops the
# minims before it: "anno regni nri v." where Rotuli Litterarum Clausarum I's
# leaf 142 prints "viijo" (8 John), "i." for "ix°", "1X?" for "ix°", "x9vy"
# for "x°vj". CATMuS read the same pages again (24-28 November 2026), and
# `etl.catmuspages` placed each entry on the page or pages it read
# (`entry_catmus_pages`). Its reading is a second witness to the clause,
# independent of the djvu text and of the date, whose year the parser took
# from the running heads or the writ above where it could not read the clause.
#
# Measured on the served corpus of 2026-12-08: of the rows whose own printed
# date words, one clause and day already agree, CATMuS's clause, found by the
# words before it, names the same year 893 times in 917 (unique matches 624
# of 643, near-tied 269 of 274); among the 340 rows held for an "anno" that
# CATMuS read it names the day's year 160 times and the years either side 11
# and 12, so it is no coincidence with the date. The pass wrote 98 (the other
# 27 of the 125 with their own date words and one clause are run 26's
# next-row rows, already counted, and CATMuS names the year written for every
# one); the independent review's two refusals below leave 90. See
# `docs/review/2026-12-08-the-clause-catmus-reads.md`.
#
# The counted gate now asks `entry_catmus_pages` for these 90: an
# `etl.catmuspages --revert`, a re-placement or a corpus built without the
# CATMuS readings makes them stale, so revert this pass's ANNO_CATMUS rows
# first (`--revert`, then `--apply`). `etl.rollheadingyears` and
# `etl.wantingrolls` ask the plain `judge`, which cannot see CATMuS: neither
# reaches the 90 today.

# characters of the stored text before its clause's "anno": the teste's
# place, day and month, which find the same clause on CATMuS's page
CATMUS_BEFORE = 40
# a CATMuS clause is the row's where the words before it match this well
CATMUS_MATCH = 0.6
# every CATMuS clause within this of the best match must read one year
CATMUS_NEAR = 0.1
# the stored words before the clause must hold this many letters to match
CATMUS_LETTERS = 12

CATMUS_ANNO_RE = re.compile(r"\banno\b", re.I)
# the day a clause's window prints before "die": "xxviij. die Marc̃"
_CATMUS_DAY = re.compile(r"\b([ivxlcdmj]+)\W*die\b", re.I)
_CATMUS_NUMERAL = re.compile(r"([ivxlcdmjIVXLCDMJ]+)[oeOE]?")


def _plain(s: str) -> str:
    """CATMuS's marks of abbreviation dropped (ẽ, ñ, ĩ, r̃ to e, n, i, r)."""
    return "".join(ch for ch in unicodedata.normalize("NFD", s)
                   if not unicodedata.combining(ch))


def _letters(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _plain(s).lower())


def catmus_number(word: str, king: str | None) -> int | None:
    """The regnal year of `king` one CATMuS token names: a Roman numeral
    that may carry its superscript ending ("viijo", "ix°", "x°vje"), or an
    ordinal word or its contraction ("sedo", "primo"), as `_clause_number`
    reads one; None otherwise."""
    s = re.sub(r"[^A-Za-z]", "", _plain(word))
    if not s:
        return None
    m = _CATMUS_NUMERAL.fullmatch(s)
    if m:
        n = roman(m.group(1))
        if n is not None and reign_year(king, n, None) is not None:
            return n
    return _clause_number(s, king)


def catmus_names(tail: str, king: str | None) -> int | None:
    """The one regnal year the first `CLAUSE_TOKENS` tokens of a CATMuS
    "anno" clause name; None where it says "eodem", is an editors' heading
    ("Anno 4° Hen. III."), or none or two of its tokens name one."""
    tail = _plain(tail)
    if EODEM_RE.search(tail) or HEADING_RE.match(tail):
        return None
    words = [w for w in re.split(r"[\s.,;:]+", tail) if w]
    got = {catmus_number(w, king) for w in words[:CLAUSE_TOKENS]} - {None}
    return got.pop() if len(got) == 1 else None


def _catmus_clauses(page: str):
    """(the words before, the clause) of every "anno" on a CATMuS page, its
    lines joined and a word broken at a line's end closed up."""
    joined = re.sub(r"-\n", "", page).replace("\n", " ")
    for m in CATMUS_ANNO_RE.finditer(joined):
        yield (joined[max(0, m.start() - CATMUS_BEFORE):m.start()],
               joined[m.end():m.end() + 40])


def has_catmus(conn: sqlite3.Connection) -> bool:
    names = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'")}
    return {"catmus_pages", "entry_catmus_pages"} <= names


def _window_day(window: str) -> int | None:
    """The day the last "N. die" of a CATMuS window prints, or None."""
    days = _CATMUS_DAY.findall(_plain(window))
    return roman(days[-1]) if days else None


def catmus_reads(conn: sqlite3.Connection, entry_id: int | None,
                 king: str | None, text: str | None,
                 raw_date_text: str | None,
                 day: int | None = None) -> int | None:
    """The year the entry's own dating clause names in CATMuS's reading of
    the page or pages it was placed on, or None.

    Asked only of an entry whose printed date words are in its own text, so
    `_annos` gives the one clause after them, the clause the parser read the
    date's words for (a carried date has no clause of its own on the page).
    The clause is found on the page by the `CATMUS_BEFORE` characters before
    its "anno" in the stored text, letters only; the best match must reach
    `CATMUS_MATCH`, and every clause within `CATMUS_NEAR` of it must read one
    year (two testes of the same words in two years give nothing).

    Two refusals the independent review asked for (2026-12-08): a stored
    clause that says "eodem" has no number to find (RLC I `-11396`, whose
    own clause prints "anno eod.", was matched to the Prior of Bath writ's
    "anno viij" on its page, the right year by another writ's words); and
    CATMuS reads a page's two columns as one line, so a row's own clause can
    lose its window to a sibling writ's: the best match must print the
    row's own `day` before its "die"."""
    if entry_id is None or not text or not raw_date_text \
            or raw_date_text not in text or not has_catmus(conn):
        return None
    annos = _annos(text, raw_date_text)
    if len(annos) != 1 or _a_heading_among(annos):
        return None
    m = annos[0]
    if EODEM_RE.search(m.group(1)):
        return None
    before = _letters(text[max(0, m.start() - CATMUS_BEFORE):m.start()])
    if len(before) < CATMUS_LETTERS:
        return None
    scored = []
    for (page,) in conn.execute(
            "SELECT p.text FROM entry_catmus_pages e JOIN catmus_pages p"
            "  ON p.volume_id = e.volume_id AND p.leaf = e.leaf"
            " WHERE e.entry_id = ? ORDER BY e.leaf", (entry_id,)):
        for window, tail in _catmus_clauses(page or ""):
            ratio = difflib.SequenceMatcher(None, before,
                                            _letters(window)).ratio()
            scored.append((ratio, tail, window))
    if not scored:
        return None
    best, _tail, window = max(scored, key=lambda x: x[0])
    if best < CATMUS_MATCH:
        return None
    if day is not None and _window_day(window) != day:
        return None
    years = {catmus_names(tail, king) for ratio, tail, _w in scored
             if ratio >= best - CATMUS_NEAR}
    return years.pop() if len(years) == 1 else None


# "anno eodem" opening an entry's own dating clause: the clerk's "in the
# same year" as the writ above. `parse_diplomatic` reads it as no number and
# carries the year the last clause before it stated, recording it unless the
# page heads' window refuses it, so a held "eodem" row is one whose carried
# year and date may disagree. "Eodem" must be the clause's first word: "anno
# r. n. xv. Eodem modo scribitur" is the next writ's "in the same way".
#
# The witness is the year the record states for the nearest rows ABOVE and
# BELOW (`stated_regnal_sql`: a year the parser read from a clause, or
# carried from the clause before, as RLC I `-10713` holds 8 carried from
# `-10708`'s "anno r. viij"), never one counted from a date:
# the first form of this rule took the row above's year counted from its own
# day, and the independent review (2026-12-08) found it wrong for RLC II
# `-03172`, which sits on the dorse of the 10 Henry III roll (page 146, its
# running head "[AN. 10° HEN. III.", the writ above printing "anno r. nri
# x^mo") with a date a year late, as the whole dorse from Memb. 29 has from
# page 145's head "A.D. 1226-5."; the row above's counted 11 came from that
# same head, so it vouched for the wrong year. On the served corpus of
# 2026-12-08, of the 9 held entries whose own clause opens "eodem", the
# nearest stated years either side agree with the day's count for 5 (RLC I
# `-09343`, `-09831`, `-09833`, `-10375`, `-11396`, each read right on its
# leaf by the review); `-03172` sits between rows stating 10, and Rotuli
# Chartarum `-01448`, right by its leaf, under a row stating 1. The nearest
# stated rows sat 3 to 27 rows away (`entry_order`); a stricter rule asking
# only rows whose own clause names the year proposes the same 6 (the second
# review, 2026-12-08). No distance limit is set.
EODEM_FIRST_RE = re.compile(r"\W*eod", re.I)


def stated_year_beside(conn: sqlite3.Connection, volume_id: int | None,
                       entry_order: int | None,
                       above: bool = True) -> int | None:
    """The regnal year the record states for the nearest row above (or
    below) an entry in its volume, by `entry_order` (`stated_regnal_sql`: a
    year the parser read from a clause or carried from the clause before,
    never one counted from a date or given by the rows either side); None
    where no such row stands there."""
    if volume_id is None or entry_order is None:
        return None
    stated = stated_regnal_sql(conn, "e")
    op, order = ("<", "DESC") if above else (">", "ASC")
    row = conn.execute(
        f"SELECT {stated} FROM entries e WHERE e.volume_id = ?"
        f" AND e.entry_order {op} ? AND {stated} IS NOT NULL"
        f" ORDER BY e.entry_order {order} LIMIT 1",
        (volume_id, entry_order)).fetchone()
    return row[0] if row else None


def eodem_reads(conn: sqlite3.Connection, text: str | None,
                raw_date_text: str | None, volume_id: int | None,
                entry_order: int | None) -> int | None:
    """The year an entry's own dating clause names by "anno eodem": the year
    the record states for the nearest rows above and below it in its volume,
    both alike (`stated_year_beside`); None where the clause does not open
    "eodem", the
    entry's printed date words are not in its text (a fine's "ad festum Sci
    Michis anno eodem" is a payment term, not a dating clause), or the two
    stated years are missing or differ."""
    if not text or not raw_date_text or raw_date_text not in text:
        return None
    annos = _annos(text, raw_date_text)
    if len(annos) != 1 or _a_heading_among(annos):
        return None
    if not EODEM_FIRST_RE.match(_plain(annos[0].group(1))):
        return None
    above = stated_year_beside(conn, volume_id, entry_order, above=True)
    below = stated_year_beside(conn, volume_id, entry_order, above=False)
    if above is None or above != below:
        return None
    return above


def judge(series: str | None, king: str | None, date: str | None,
          conf: str | None, text: str | None = None,
          raw: str | None = None,
          following: str | None = None) -> tuple[str, int | None]:
    """(class, regnal year or None) for one entry with no regnal year."""
    if not issued_by_crown(series):
        return PAPAL, None
    if not date or len(date) < 10:
        return NO_DATE, None
    if conf == "uncertain":
        return UNCERTAIN, None
    n = regnal_of_day(king, date)
    if states_a_year_of_its_own(text, raw):
        if n is not None and anno_reads(text, raw) == n:
            return ANNO_AGREES, n
        if n is not None and anno_names(text, raw, king) == n:
            return ANNO_NAMES, n
        if n is not None and anno_reads_to_the_next_writ(text, raw) == n:
            return ANNO_TO_NEXT, n
        if n is not None and anno_reads_past_its_number(text, raw, king) == n:
            return ANNO_PAST, n
        if n is not None and anno_heads_the_next_roll(text, raw, king,
                                                      date) == n:
            return ANNO_HEADING, n
        if n is not None and anno_continues_in_the_next_row(
                text, raw, king, following) == n:
            return ANNO_NEXT_ROW, n
        return ANNO, None
    return (WRITTEN, n) if n is not None else (OUTSIDE, None)


def following_row(conn: sqlite3.Connection, volume_id: int | None,
                  entry_order: int | None) -> str | None:
    """The text of the next row of the volume, by `entry_order`, or None."""
    if volume_id is None or entry_order is None:
        return None
    row = conn.execute(
        "SELECT entry_text FROM entries WHERE volume_id = ? AND entry_order > ?"
        " ORDER BY entry_order LIMIT 1", (volume_id, entry_order)).fetchone()
    return row[0] if row else None


def _judged(conn: sqlite3.Connection, r) -> tuple[str, int | None]:
    """`judge` of one survey row, asked again with the next row's text where
    its own clause leaves it held (`anno_continues_in_the_next_row`), so the
    next row is read for those entries alone; and, where it is still held,
    asked of CATMuS's reading of its page (`catmus_reads`), which must name
    the year the day gives."""
    args = (r["series"], r["king"], r["entry_date"], r["date_confidence"],
            r["entry_text"], r["raw_date_text"])
    cls, n = judge(*args)
    if cls == ANNO and clause_ends_its_row(r["entry_text"], r["raw_date_text"],
                                           r["king"]) is not None:
        cls, n = judge(*args, following=following_row(
            conn, r["volume_id"], r["entry_order"]))
    if cls == ANNO:
        count = regnal_of_day(r["king"], r["entry_date"])
        if count is not None and catmus_reads(
                conn, r["id"], r["king"], r["entry_text"],
                r["raw_date_text"], day=int(r["entry_date"][8:10])) == count:
            cls, n = ANNO_CATMUS, count
    if cls == ANNO:
        count = regnal_of_day(r["king"], r["entry_date"])
        if count is not None and eodem_reads(
                conn, r["entry_text"], r["raw_date_text"], r["volume_id"],
                r["entry_order"]) == count:
            cls, n = ANNO_EODEM, count
    return cls, n


def _count_why(r, n: int, cls: str) -> str:
    """Why a counted year is written: the day, and what the row's own
    text says beside the count (`cls`, `judge`'s class)."""
    return (f"{r['entry_date']} is in regnal year {n} of {r['king']},"
           " counted from the date; " +
           ("every \"anno\" its text holds reads the same, so"
            " nothing in it stands against the count"
            if cls == ANNO_AGREES else
            "every \"anno\" its text holds names that year as its first"
            " number (the reader read on past it, to a number the reign"
            " never had), so nothing in it stands against the count"
            if cls == ANNO_NAMES else
            "every \"anno\" its text holds reads the same once cut where"
            " the next writ opens (\"Rex\", whose words the reader read"
            " on into), so nothing in it stands against the count"
            if cls == ANNO_TO_NEXT else
            "every \"anno\" its text holds names that year first, and"
            " every numeral the reader read after it counts money or a"
            " day, is a lone \"i\" or \"j\", or is no year of the reign"
            " (cut where the next writ or a running head begins), so"
            " nothing in it stands against the count"
            if cls == ANNO_PAST else
            "its one \"anno\" is the editors' heading of the next roll,"
            " printed after its teste (\"Anno N° Hen. III.\"), naming"
            " the year after, which begins within a fortnight of the"
            " day, so nothing in it stands against the count"
            if cls == ANNO_HEADING else
            "its one \"anno\" ends its row with no number (\"anno regni"
            " nostri\"), and the next row opens with the clerk's number"
            " (the parser cut the clause there), the same year, so"
            " nothing in it stands against the count"
            if cls == ANNO_NEXT_ROW else
            "its own dating clause, which the stored text reads as"
            " another year or none, names that year in CATMuS's reading"
            " of the page the entry was placed on (found by the words"
            " before it), a second reading of the same print standing"
            " with the count"
            if cls == ANNO_CATMUS else
            "its own dating clause says \"anno eodem\", the same year as"
            " the writ above, and the nearest rows stating a year above"
            " and below it both state that year"
            if cls == ANNO_EODEM else "the record states none"))


def survey(conn: sqlite3.Connection, ledgers: str | None = None) -> dict:
    """Every entry the record gives no regnal year, judged.

    -> {"seen", "classes": Counter, "series": {class: Counter}, "cells"}.
    A counted entry already written is judged again, so a re-run finds the
    same cells and a date moved since finds its year withdrawn."""
    stated = stated_regnal_sql(conn, "e")
    flag = f"e.{FLAG}" if has_flag(conn) else "NULL"
    classes: collections.Counter = collections.Counter()
    series: dict = collections.defaultdict(collections.Counter)
    cells: list[dict] = []
    seen = 0
    for r in conn.execute(
            "SELECT e.id, e.slug, rt.code AS series, m.short_code AS king,"
            "       e.entry_date, e.date_confidence, e.entry_text,"
            f"      e.raw_date_text, e.regnal_year, {flag} AS counted,"
            "       e.volume_id, e.entry_order"
            "  FROM entries e"
            "  JOIN roll_types rt ON rt.id = e.roll_type_id"
            "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
            f" WHERE {stated} IS NULL ORDER BY e.id"):
        seen += 1
        cls, n = _judged(conn, r)
        if r["counted"] == COUNTED and n != r["regnal_year"]:
            cls = STALE                  # the gate names it; no cell here
        if r["counted"] == BETWEEN:
            cls = BETWEEN_HELD           # another pass's cell: never written over
        classes[cls] += 1
        series[cls][r["series"]] += 1
        if n is None or r["counted"] is not None:
            continue                     # left, or already written
        why = _count_why(r, n, cls)
        for col, new in (("regnal_year", n), (FLAG, COUNTED)):
            cells.append(dict(refile._row("entries", r["id"], r["slug"], col,
                                          None, new, why),
                              proposed_by=PROPOSER))
    ended = _past_their_end(conn, stated, cells, ledgers)
    return {"seen": seen, "classes": classes, "series": series,
            "cells": cells, "ended": ended}


def past_its_end(king: str | None, n: int | None, iso: str | None) -> bool:
    """True where the stated regnal year `n` had ended by the day `iso` though
    the arithmetic dated the day by it: `reign_year_exact` gives the day's
    own calendar year from `n`, and the day falls in `n + 1` (on or after its
    start, before that of `n + 2`). A day two years on is a misread number,
    and a date the arithmetic did not give from `n` was moved by something
    else: neither is this."""
    if not king or not n or not iso or len(iso) != 10:
        return False
    y, m, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
    return (reign_year_exact(king, n, m, d) == y
            and regnal_of_day(king, iso) == n + 1)


def _beside_its_rows(conn: sqlite3.Connection, r, days: int) -> bool:
    """True where the nearest row above or below `r` in its volume, by
    `entry_order`, dated in full and not graded uncertain, stands within
    `days` of its own date; False where neither does, or there is none."""
    if r["volume_id"] is None or r["entry_order"] is None:
        return False
    for op, order in (("<", "DESC"), (">", "ASC")):
        row = conn.execute(
            "SELECT entry_date FROM entries WHERE volume_id = ?"
            f" AND entry_order {op} ? AND length(entry_date) = 10"
            " AND COALESCE(date_confidence, '') != 'uncertain'"
            f" ORDER BY entry_order {order} LIMIT 1",
            (r["volume_id"], r["entry_order"])).fetchone()
        if row and abs(jdate.diff_days(row[0], r["entry_date"])) <= days:
            return True
    return False


def _past_their_end(conn: sqlite3.Connection, stated: str, cells: list,
                    ledgers: str | None) -> collections.Counter:
    """Every stated year of a `MOVEABLE` reign that had ended by its row's
    own day (`past_its_end`), judged as a row with none is: where the row's
    own text stands with the count, its two cells are added to `cells`, the
    ended year as the original. -> a Counter of what each was."""
    out: collections.Counter = collections.Counter()
    held = None
    for r in conn.execute(
            "SELECT e.id, e.slug, rt.code AS series, m.short_code AS king,"
            "       e.entry_date, e.date_confidence, e.entry_text,"
            f"      e.raw_date_text, {stated} AS regnal_year,"
            "       e.volume_id, e.entry_order"
            "  FROM entries e"
            "  JOIN roll_types rt ON rt.id = e.roll_type_id"
            "  JOIN monarchs m ON m.id = e.monarch_id"
            f" WHERE m.short_code IN ({', '.join('?' * len(MOVEABLE))})"
            f"   AND {stated} IS NOT NULL AND length(e.entry_date) = 10"
            "  ORDER BY e.id", MOVEABLE):
        n = r["regnal_year"]
        if not past_its_end(r["king"], n, r["entry_date"]):
            continue
        if r["slug"] in ENDED_HELD_BY_NAME:
            out[ENDED_NAMED] += 1
            continue
        if held is None:                  # read once, and only if needed
            from etl.regnalrefused import held_in_ledgers
            held = held_in_ledgers(own=LEDGER, root=ledgers)
        if refile._as_written(n) in held.get(r["slug"], ()):
            out[ENDED_HELD] += 1          # that pass's year, not the parser's
            continue
        cls, count = _judged(conn, r)
        if count != n + 1 or not cls.startswith("written"):
            out[ended_left(cls)] += 1
            continue
        if not _beside_its_rows(conn, r, ENDED_FRAME_DAYS):
            out[ENDED_APART] += 1
            continue
        out[ENDED] += 1
        y, m, d = regnal_start(r["king"], count)
        why = (f"the regnal year {n} it held had ended: {r['king']}'s year"
               f" {count} began at Ascension, {y}-{m:02d}-{d:02d}, and"
               " reigns.reign_year_exact gave the day its calendar year from"
               f" {n} without asking whether {count} had begun; "
               + _count_why(r, count, cls))
        for col, old, new in (("regnal_year", n, count),
                              (FLAG, None, COUNTED)):
            cells.append(dict(refile._row("entries", r["id"], r["slug"], col,
                                          old, new, why),
                              proposed_by=PROPOSER))
    return out


def ensure_flag(conn: sqlite3.Connection) -> bool:
    """Add the mark's column where the corpus lacks it. -> added?"""
    if has_flag(conn):
        return False
    conn.execute(f"ALTER TABLE entries ADD COLUMN {FLAG} INTEGER")
    conn.commit()
    return True


def apply(conn: sqlite3.Connection, cells: list[dict],
          path: str | None = None) -> int:
    """Write the counted years and their marks, every original on disk first."""
    return refile.write_cells(conn, cells, path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo="python3 -m etl.regnalfromdate <db> --revert",
                              owner=PROPOSER)


def taken_over(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """{("entries", slug): why} for every entry a later pass
    (`refile.LATER_LEDGERS`) wrote over a cell of, where the corpus still
    holds what that pass wrote: `etl.wantingrolls` re-dating a row past a gap
    in its rolls and counting its year again from the new date.

    A revert must leave such a row whole. Its `regnal_year` cell holds the
    later pass's count, so the revert leaves that cell by name, but it would
    put the mark it did not touch back: a counted year left unmarked, which
    `stated_regnal_sql` then reads as the record's own and the counted gate
    never asks again (the review of 2026-11-30: 585 rows of volumes 842 and
    844). Revert the later pass first, then this one."""
    path = path or LEDGER
    rows = [r for r in refile.read_day_ledger(path)
            if r.get("status") != "withdrawn"]
    over = refile._written_over(conn, path,
                                keys={refile._key(r) for r in rows})
    out = {}
    for r in rows:
        o = over.get(refile._key(r))
        if o is not None:
            out[(r["table"], r["slug"])] = (
                f"{o.get('proposed_by') or 'a later pass'} has since written"
                f" over its {r['column']}: revert that pass first")
    return out


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER,
                               leave=taken_over(conn, path))


def stale(conn: sqlite3.Connection) -> list[tuple]:
    """Counted years their entry no longer gives: [(slug, held, now)]."""
    if not has_flag(conn):
        return []
    out = []
    for r in conn.execute(
            "SELECT e.id, e.slug, rt.code AS series,"
            "       m.short_code AS king,"
            "       e.entry_date, e.date_confidence, e.entry_text,"
            "       e.raw_date_text, e.regnal_year, e.volume_id, e.entry_order"
            "  FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id"
            "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
            f" WHERE e.{FLAG} = {COUNTED}"):
        cls, n = _judged(conn, r)
        if n != r["regnal_year"]:
            out.append((r["slug"], r["regnal_year"], n))
    return out


def report(conn: sqlite3.Connection, got: dict) -> None:
    total = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    null = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE regnal_year IS NULL").fetchone()[0]
    print(f"  regnal_year IS NULL: {null:,} of {total:,} entries")
    print(f"  the record states no regnal year for {got['seen']:,}:")
    for cls, n in got["classes"].most_common():
        parts = ", ".join(f"{k} {v:,}" for k, v in
                          got["series"][cls].most_common())
        print(f"    {n:7,}  {cls}\n             {parts}")
    ended = got.get("ended") or {}
    print(f"  stated years of {', '.join(MOVEABLE)} that had ended by their"
          f" own day: {sum(ended.values()):,}")
    for cls, n in sorted(ended.items(), key=lambda kv: -kv[1]):
        print(f"    {n:7,}  {cls}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.regnalfromdate",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the counted years and marks (ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=LEDGER)
    args = ap.parse_args(argv)
    if args.apply and args.revert:
        print("  --apply and --revert together: nothing done", file=sys.stderr)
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
    if args.apply:
        if ensure_flag(conn):
            print(f"  added entries.{FLAG}")
    got = survey(conn)
    report(conn, got)
    if not got["seen"]:
        print("  no entry without a regnal year was read: is this the corpus?",
              file=sys.stderr)
        return 2
    if args.apply:
        n = apply(conn, got["cells"], args.ledger)
        print(f"\n  wrote {n:,} cells ({n // 2:,} entries) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        report(conn, survey(conn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
