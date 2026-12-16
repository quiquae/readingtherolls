"""A date on the reading the page collapses, carried from its second reading.

On the served corpus of 2026-12-06, 564 canonical rows were undated while
their own second reading -- the other row of their `entry_identity.stable_id`
-- held a date, so a reader was shown "Undated entry" over the one reading
that had a date (`docs/review/2026-12-06-the-date-on-the-reading-the-page-
collapses.md`). A twin's date is no witness alone: over the 90,201 pairs
whose two readings are both dated, the two dates are the same in 82.8%, and
in the Papal Registers vol. 2 in 56.5%. What predicts the same date is the
row's own words: dated pairs whose two date texts are the same and which
state the same regnal year and king hold the same date in 71,477 of 71,478.

So this pass carries a date across a pair only where the canonical row's OWN
print names the same day and its own page names the year. The twin supplies
what the canonical's reading could not, never a day its own words do not
print, and which reading is primary does not change. Each guard is a refusal
class of its own, asked in this order:

1. One writ read twice: the pair is a row of `entry_rereadings`, the
   canonical row primary, its only dated twin, and the two texts share at
   least 0.8 of the LONGER one's words (`share_of_longer`): a row holding a
   second act shares less with either.
2. The twin's date is `inferred` and a real day; no ledger under `data/aalt`
   holds a withdrawn or rejected date for the canonical row (a date put back
   is not carried back), and no hold file there names it.
3. Not a papal letter, whose date is printed apart from its text.
4. The canonical's own date text names a margin day and month
   (`parse_djvu.margin_month_day`), the same the twin's names, and the
   twin's date is that day.
5. The regnal year (`regnal`): the twin's date falls in the twin's regnal
   year under the canonical row's OWN king (`reigns.regnal_of_day`), and the
   canonical's number is the twin's, or one its reign never had that is the
   twin's with one digit added (`53` for `5` under Edward II, `57` for `7`
   under Edward III), where the twin STATES its number. Only then is the
   regnal year written, stated. A year the canonical holds from the rows
   either side (`etl.regnalbetween`'s mark 2) is the year its date now falls
   in, so its mark becomes the counted one (1), which is what
   `etl.regnalfromdate` would write: left marked 2 on a dated row,
   `etl.regnalbetween.stale` names it and its gate fails.
6. A day ending in 3 or 8, read alike by two of Google's bold-face scans
   (both identifiers ending `goog`), is held until its crop is read and
   recorded in `data/aalt/twin_days_seen.csv`: in that face a printed 3
   reads as 8 (`docs/review/2026-10-26-the-251-on-their-scans.md`).
7. The canonical's own page prints the twin's year above the act, read back
   from the Tesseract cache by the parser that read it
   (`etl.regnalmisread.page_witness`, a page printing two years refused),
   or the same year with only its hundreds digit misread (`1881.` for
   `1381.`, `regnalmisread._hundreds_misread`, the rule the hundreds-digit
   dating was licensed by on 48 scans). Where the parser reads no year
   there, a reading of that page on its scan (`page_years_seen.csv`,
   confirmed) may stand in.
8. The day pass's reader finds the act by its opening words on its own leaf
   (or the next, under the twin's year) and reads the day printed beside its
   first line
   (`etl.collapsedday.day_reader`): it must be the day the row carries,
   level with the act, or above it by the calendar's convention with no
   margin text beside the act that is no date (`day_refusal`). Asked for by
   run 43's review: both readings can carry the same wrong day where the
   margin was read ahead of the body, and guards 4 and 7 find the row by
   its stored text, so a twin agreeing is no witness to the day. A row the
   reader cannot place is refused, by its reason.

A Latin writ prints its date in its own witness clause, not in the margin,
so guard 4 would refuse it; slice 2 (run 45) takes it by a path of its own
(`latin_judge`), after guards 1 to 3: its own clause (the words either side
of the last `die` after its last opener) must be the twin's date words within
ONE glyph, that glyph a misreading (`xyiij` for `xviij`, `y.` for `V.`,
`prime` for `primo`, `Seplembris`), never a day or month of its own; no
`(sic)` in it, no other regnal year stated, the regnal year guard 5's; and
`etl.latinday`'s own witnesses printed apart from either scan's clause: the
writs either side in its volume, dated by their own clauses, frame the twin's
day, and the running heads nearest it name the twin's year and regnal year.
No page year and no guard 8: a Latin writ prints no margin day, and
`closerollsreign00britgoog` stores no leaf. The row's `raw_date_text` is its
own clause as its text reads it, as `etl.latinday`'s misread passes write it.
Where the misread day word is one glyph from more than one day (`xy.` is
10, 11, 15 or 20), the day its print shows must be read on a scan and
recorded in `twin_days_seen.csv` first. Measured on the served corpus of
2026-12-06 (run 45): 51 Latin pairs, 10 carried, every one's twin printing
on its scan the date it holds; without the 10 readings recorded, 2.

At TWO glyphs (run 47) the canonical's own words cannot name the day: `xig.`
is one glyph from 12 and from 19 and two from the twin's `xxj` (21), and two
glyphs from a day word admit a dozen days. So such a clause is carried only
where the day and month its print shows have been read on a scan and
recorded in `twin_days_seen.csv`, always, as the twin's (where only the
month is misread, both readings already agree on the day, so a reading of
the day alone would witness nothing new); its words must still read as no
other day or month; and a misread month must be nearer the twin's
month's printed form (`parse_latin.MONTHS`) than any other month's
(`nearest_months`: `Januahi` is two glyphs from Januarii and further from
every other month, `Juiii` one from Junii and one from Julii, so it names
neither, at one glyph too). A month is compared with the twin's DATE, not
its word: the twin can misread it (`Juhi`, dated July) where the canonical
reads it right. Measured on the served corpus of 2026-12-06 (run 47): 9
Latin pairs two glyphs apart, 7 carried once their print was read on the
twin's scan (`\\i]` for `vij`, `xig.` for `xxj.`, `xx^nij.` for `xxviij.`,
`xxiig.` for `xxiiij.`, `Januahi`, `AprUis`, `JulM` for `Julii`), 7 of 7
printing the twin's date; the other 2 refused by the neighbours and the
regnal year. One row slice 2 already refused by its heads (`Juaii`, one
glyph from June and July) is refused now by its month.

A writ whose own clause reads "Teste ut supra" takes the writ above's date,
and the parser carries it at ingest only where the writ above is dated, so
its second reading, carried in its own scan, can hold a date the canonical
row does not. Slice 3 (run 46) takes such a row by a path of its own
(`chain_judge`), after guards 1 to 3, where neither row prints a date text
and its own last clause reads "ut supra" (`says_ut_supra`, as
`etl.latinday.carry_of` asks it): its chain is walked up its volume through
undated "ut supra" writs to the first dated writ, no further than
`parse_latin.MAX_INHERIT_DEPTH`; that root must print a clause of its own and
hold the twin's date, and its own second reading (paired, sharing 0.8) hold
the same by a clause of its own; every link must be one writ read twice (one
paired reading sharing 0.8 of the longer text, holding the date as inferred),
no ledger having put a date back on any; the second reading must hold the
chain's writs in the same order, each directly below the next; and its own
scan, read again from the Tesseract cache (`etl.latinday.nothing_between`),
must print nothing between them. The canonical's stored text cannot show a
writ it lost between two rows, which is how a carry goes wrong; a second
scan of the same print, read again, can, and it answers for a volume no
cache holds (`closerollsreign00britgoog`). Then guard 5 and `etl.latinday`'s
witnesses, as slice 2 asks them. A carry keeps its empty `raw_date_text`, as
the parser's own carries do. Where slice 2 dated the root from its twin, the
ledger note names the two one witness. Measured on the served corpus of
2026-12-06 (run 46): 90 rows take the path, 23 carried (12 chains, all in
`closerollsreign00britgoog`), 58 reach an undated writ that says no "ut
supra", 6 hold a link not one writ read twice, 3 a root with no second
reading dated by its own clause.

Slice 4 (run 48) reads what stopped those 53. On the served corpus of
2026-12-07 they stop at 31 writs, and 16 of those print "ut supra" misread
(`Teste at supra.`, `Teste nt supra.`, `Teste ut snpra.`, `Teste rege ut-
supra.`): over the 21 Latin volumes 473 last clauses open with `ut supra`
one glyph a word misread, against 15,787 read exactly. Where the canonical
text misread it, the parser's own carry stopped at ingest, so every writ
below stayed undated while the twin, read right, was carried. So a clause
opening (after an optional `rege`) with two words one glyph each from "ut"
and "supra", the marks the scan adds dropped (`ut_supra_misread`), is read
as "ut supra" only where the writ's one other reading's clause reads it
exactly (`reads_ut_supra`): the second scan of the same print is the
witness, asked where the row is judged and where a chain is walked through
it. That alone carried 2; 24 of the chains it reached stopped one writ up,
at a writ dated "ut supra" with no date text (21 by the parser at ingest,
3 by slice 3). So the walk takes such a carry as a link, not the root: it
must hold the twin's date as inferred (`C_CARRY_OTHER`), it counts toward
the parser's depth, and every link guard is asked of it. Measured: 8 writs,
32 cells, in one round; an independent review read all 8 right on the
twin's scan.

Measured on the served corpus of 2026-12-06 (run 43): the 564 pairs, 21
carried. Of run 42's 44 "A" rows (the same margin day words), the parser
read the page year right above 1, a hundred out above 20 (all a printed 3
read as 8: `1381.` read `1881.`, `1331.` read `1831.`, `1309.` read
`1809.`), no year above 21 (Calendar of Patent Rolls 1307-13, leaves 460 to
463) and could not find 2 (Calendar of Close Rolls 1333-37, leaf 28). Those
23 wait for their pages to be read on the scans. Guard 8, measured on the
served corpus of 2026-12-06 (run 45) over the 42 rows runs 43 and 44 wrote:
the reader places all 42 and reads the day each carries printed beside it,
34 level with the act's first line and 8 above it with nothing beside, so it
would have refused none; guards 1 to 7 propose no row today.

The share at one glyph a word (run 49; the default since run 59). Guard 1 and the
chain path ask that two readings be one writ read twice by the words they
share; run 48 read the near pairs that stop chains (0.75 to 0.79) as one
writ, its unshared words misread on one side or the other (`boberto` for
Roberto, `yicecomes`). `share_at_one_glyph` counts a word of four letters or
more shared where the other reading holds one within one edit, each matched
once. Calibrated on the served corpus of 2026-12-07 over the 4,385 pairs of
the Latin volumes against 6,440 adjacent DIFFERENT writs of the same two
scans (a reading against the other reading of the writ above or below it):
at 0.8 it admits one negative the plain share refuses, two Armagh writs to
different addressees at 33 of 41 words, so `GLYPH_SHARE` is 0.82, above it,
where it takes 104 of the 223 positive pairs the plain share refuses and no
negative. Asked only of the Latin volumes, and only where a pair is on the
chain path: the row's own guard 1, its chain's links and root. Opt-in and a
report until run 59 made it the default, in one commit with the 12 writs it
carries written; the plain share alone is a report now
(`--without-one-glyph`: `--apply` and `--revert` beside it are refused). An
independent review (run 51) found two ways round it, each now refused: a
link whose second reading prints a clause of its own was asked at one glyph
though the same pair as a row is asked at the plain share
(`on_the_chain_path`, asked of links too), and a pair whose one reading
holds a witness clause the other lacks (a row holding part of its
neighbour, clause and all) could still reach 0.82 at one glyph (`one_writ`
asks the two readings' clauses to agree there). Neither moves a verdict on
the served corpus of 2026-12-07: the 104 calibration pairs it takes in and
the 12 writs it carries are the same with both.

    python3 -m etl.twindate <db> --cache <tess_cache>           # report, read-only
    python3 -m etl.twindate <db> --cache <tess_cache> --without-one-glyph   # report
    python3 -m etl.twindate <db> --cache <tess_cache> --apply   # write (ledger first)
    python3 -m etl.twindate <db> --revert                       # put the originals back
"""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import os
import re
import sqlite3
import sys
from fractions import Fraction

from etl import refile
from etl.aalt import reigns
from etl.aalt.ocr_tesseract import cached_pages
from etl.aalt.parse_djvu import margin_month_day, real_date
from etl.db import connect
from etl.regnalfromdate import FLAG, has_flag

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AALT = os.path.join(ROOT, "data", "aalt")
LEDGER = os.path.join(AALT, "twin_dates.csv")
DAYS_SEEN = os.path.join(AALT, "twin_days_seen.csv")
PAGES_SEEN = os.path.join(AALT, "page_years_seen.csv")
CACHE = os.path.join(AALT, "tess_cache.nosync")
PROPOSER = "etl.twindate"
UNDO = "python3 -m etl.twindate <db> --revert"
WITHDRAWN = ("no longer proposed: the row is dated, its second reading moved,"
             " or a guard now refuses it")
SHARE = Fraction(4, 5)              # of the LONGER text's words
GLYPH_SHARE = Fraction(41, 50)      # the same, a word at one glyph shared
GLYPH_LEN = 4                       # letters a word needs to match at one
COUNTED = 1                         # etl.regnalfromdate's mark
BETWEEN = 2                         # etl.regnalbetween's mark

CARRIED = ("carried: its own margin prints the twin's day, its own page the"
           " twin's year, and its regnal number is the twin's")
NOT_PAIRED = "left: the two rows are no pair of entry_rereadings"
TWO_TWINS = "left: more than one other reading of it is dated"
NOT_PRIMARY = "left: the undated row is not the primary reading"
ONE_WRIT = ("left: the two texts share under 0.8 of the longer one's words,"
            " so they are not one writ read twice")
TWIN_UNSURE = "left: the twin's date is not inferred"
NOT_A_DAY = "left: the twin's date is not a day the calendar holds"
PUT_BACK = ("left: a ledger under data/aalt put a date back on, or refused"
            " one to, the undated row")
HELD = "left: a hold file under data/aalt names the undated row"
PAPAL = ("left: a papal letter, whose date is printed apart from its text"
         " (its volume's two readings agree 56.5%)")
NO_DAY = "left: its own date text names no margin day and month"
OTHER_DAY = "left: its own date text names another day than the twin's"
REGNAL_DAY = ("left: the twin's date is not in the twin's regnal year under"
              " the row's own king")
REGNAL_COUNTED = ("left: its regnal number is not the twin's, and the twin's"
                  " is counted, not printed, so no reading states the number")
REGNAL_OTHER = ("left: its regnal number is neither the twin's nor one its"
                " reign never had that is the twin's with a digit added")
HELD_38 = ("left: a day ending in 3 or 8 read alike by two of Google's"
           " bold-face scans, held until its crop is read")
PAGE = "left, page: "                # + regnalmisread's reason
DAY = "left, day: "                  # + etl.collapsedday's reason
DAY_LOST = ("the day it carries is printed above it, and margin text that is"
            " no date stands beside it, where its own date may be the text"
            " the scan lost")
OVERLEAF = ("printed on the next leaf, under another year than the twin's or"
            " none read, where guard 7 read the leaf it is filed under")

# Slice 2 (run 45): a Latin writ prints its date in its own witness clause,
# not in the margin, so guard 4 refuses it as naming no margin day. Its path
# is its own, its refusals named apart but for guard 5's regnal test, which
# it asks too and which keeps its own name.
LATIN = "a Latin writ: its date is in its own clause, the twin's a clause too"
LATIN_CLAUSE_RE = re.compile(r"^(\S+)\s+die\s+(\S+)$", re.I)
L = "left, Latin: "
L_NO_CLAUSE = L + "its text holds no witness clause naming a day"
L_SAME = (L + "its own clause reads the twin's words, so another reason left"
          " it undated")
L_GLYPHS = L + "its own clause is not the twin's date words within two glyphs"
L_OWN_READING = (L + "the glyph it differs in reads as another day or month,"
                 " not a misread one")
L_MONTHS = (L + "its misread month is as near another month's printed form as"
            " the twin's")
L_UNREAD = (L + "its misread day is one glyph from more than one day, held"
            " until the day its print shows is read on a scan and recorded"
            " in data/aalt/twin_days_seen.csv")
L_TWO_UNREAD = (L + "its clause is two glyphs from the twin's, held until the"
                " day and month its print shows are read on a scan and"
                " recorded in data/aalt/twin_days_seen.csv")
L_SIC = L + "the editors print (sic) in its clause"
L_REGNAL = L + "its clause states another regnal year than the twin's"
L_ALONE = (L + "no writ dated by its own clause on one side of it or the"
           " other in its volume")
L_FAR = (L + "the writs either side, dated by their own clauses, do not frame"
         " the twin's day")
L_HEADS = (L + "the running heads printed nearest it do not name the twin's"
           " year and regnal year")
LATIN_CARRIED = ("carried, Latin: its own clause is the twin's within one"
                 " glyph, framed by the writs either side and vouched for by"
                 " the running heads")
LATIN_CARRIED_TWO = ("carried, Latin: its own clause is the twin's within two"
                     " misread glyphs, the day and month its print shows read"
                     " on a scan,"
                     " framed by the writs either side and vouched for by the"
                     " running heads")

# Slice 3 (run 46): a Latin writ whose own clause reads "Teste ut supra" takes
# the writ above's date, carried down its chain to the first dated writ. Its
# twin's date is a carry too (no date text of its own), so slice 2's clause
# test cannot ask it; its path is its own (`chain_judge`).
CHAIN = ("a Latin writ dated 'ut supra': its date is its chain's, the twin's"
         " a carry too")
C = "left, ut supra: "
C_NO_ROOT = (C + "above it in its volume stands an undated writ that says no"
             " 'ut supra', or none at all, before any dated writ")
C_DEEP = (C + "more writs below its chain's first dated writ than the parser"
          " carries a date as inferred (parse_latin.MAX_INHERIT_DEPTH)")
C_ROOT_CARRY = (C + "the first dated writ above it prints no clause of its own"
                " (a carry itself), or its date is not inferred")
C_CARRY_OTHER = (C + "a writ of its chain dated 'ut supra' holds another date"
                 " than the twin's, or not as inferred")
C_ROOT_OTHER = (C + "the first dated writ above it holds another date than"
                " the twin's")
C_LINK = (C + "a writ of its chain is not one writ read twice: no single"
          " second reading, paired, sharing 0.8 of the longer text and"
          " holding the twin's date as inferred")
C_LINK_PUT = (C + "a ledger under data/aalt put a date back on, or refused one"
              " to, a writ of its chain, or a hold file names one")
C_ROOT_TWIN = (C + "the first dated writ above it has no single second"
               " reading, paired, sharing 0.8 of the longer text, dated the"
               " same by a clause of its own")
C_ORDER = (C + "the second reading does not hold its chain's writs in the"
           " same order, one directly below the other")
C_UNSEEN = (C + "no cached page of its twin's scan, so the second reading"
            " cannot be read again for what lies between")
C_BETWEEN = C + "its twin's scan, read again: "      # + latinday's reason
C_REGNAL = C + "its clause states another regnal year than the twin's"
C_ALONE = (C + "no writ dated by its own clause on one side of it or the"
           " other in its volume")
C_FAR = (C + "the writs either side, dated by their own clauses, do not frame"
         " the twin's day")
C_HEADS = (C + "the running heads printed nearest it do not name the twin's"
           " year and regnal year")
CHAIN_CARRIED = ("carried, ut supra: every writ of its chain read twice, in"
                 " one order in both readings, nothing printed between them"
                 " on the twin's scan, and the first dated writ above it"
                 " holding the twin's date, its second reading by a clause"
                 " of its own")

_WORD_RE = re.compile(r"[a-z]{3,}")


def share_of_longer(a: str | None, b: str | None) -> Fraction:
    """The words two readings share, as a share of the LONGER one's."""
    A = collections.Counter(_WORD_RE.findall((a or "").lower()))
    B = collections.Counter(_WORD_RE.findall((b or "").lower()))
    longer = max(sum(A.values()), sum(B.values()))
    return Fraction(sum((A & B).values()), longer) if longer else Fraction(0)


def _within_one(a: str, b: str) -> bool:
    """Are two words one insertion, deletion or substitution apart, or
    the same?"""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def share_at_one_glyph(a: str | None, b: str | None) -> Fraction:
    """`share_of_longer`, a word of one reading also counted shared where the
    other holds a word within one edit of it: the words each holds alone are
    matched once each, in sorted order, both of `GLYPH_LEN` letters or more
    (a word of three letters one edit off is too often another word: `cum`,
    `eum`). Never under the plain share."""
    A = collections.Counter(_WORD_RE.findall((a or "").lower()))
    B = collections.Counter(_WORD_RE.findall((b or "").lower()))
    longer = max(sum(A.values()), sum(B.values()))
    if not longer:
        return Fraction(0)
    exact = A & B
    alone_a, left = A - exact, dict(B - exact)
    near = 0
    for w in sorted(alone_a):
        if len(w) < GLYPH_LEN:
            continue
        for _ in range(alone_a[w]):
            hit = next((v for v in sorted(left) if left[v]
                        and len(v) >= GLYPH_LEN and _within_one(w, v)), None)
            if hit is None:
                break
            left[hit] -= 1
            near += 1
    return Fraction(sum(exact.values()) + near, longer)


def one_writ(a: str | None, b: str | None, glyphs: bool = False) -> bool:
    """Guard 1's test, one writ read twice: 0.8 of the longer text's words
    shared, or, asked at one glyph, 0.82 of them at one glyph a word where
    the two readings hold as many witness clauses (run 51's review: a row
    holding part of its neighbour lowers the share, and the share at one
    glyph must not lift it back over a clause one reading lacks; of the 104
    pairs it takes in the calibration and the 6 the 12 rows rest on, none
    holds more clauses in one reading)."""
    if share_of_longer(a, b) >= SHARE:
        return True
    if not glyphs or share_at_one_glyph(a, b) < GLYPH_SHARE:
        return False
    from etl import latinday
    return latinday._clauses(a) == latinday._clauses(b)


def on_the_chain_path(text: str | None, raw: str | None,
                      twin_text: str | None, twin_raw: str | None) -> bool:
    """A pair the chain path may ask at one glyph: neither reading prints a
    date text, and the writ's own last clause reads "ut supra"
    (`reads_ut_supra`). Asked of the row's own guard 1 (`judge`) and of every
    link of a chain (`chain_judge`), so a link whose second reading prints a
    clause of its own, which the row's guard 1 asks at the plain share, is
    asked at the plain share as a link too: else a chain dates the writs
    below a link its own guard 1 leaves undated (run 51's review)."""
    return not (raw or "").strip() and not (twin_raw or "").strip() \
        and reads_ut_supra(text, twin_text)


def _latin_volumes(conn: sqlite3.Connection) -> set:
    """The volume codes the share at one glyph was calibrated on."""
    if "language" not in {r[1] for r in
                          conn.execute("PRAGMA table_info(volumes)")}:
        return set()
    return {code for (code,) in conn.execute(
        "SELECT volume_code FROM volumes WHERE language = 'latin'")}


def digit_added(own, twin) -> bool:
    """Is `own` the number `twin` with one digit added before or after it?"""
    if own is None or twin is None:
        return False
    s, t = str(int(own)), str(int(twin))
    return len(s) == len(t) + 1 and (s.startswith(t) or s.endswith(t))


def never_had(king: str | None, n, month: int, day: int) -> bool:
    """Does regnal year `n` of `king` give this day no date at all? Asked as
    `reign_year_exact` asks it, the arithmetic every pass dates by, and not
    from `reign_bounds`, which end Henry VI's reign in 1461 although the
    readeption's 49 gives 1470 (the review of 2026-11-21 found the same in
    `etl.regnalturnover`; its review of this pass, 2026-12-06, here)."""
    if not king or n is None:
        return False
    return reigns.reign_year_exact(king, int(n), month, day) is None


def regnal(row, twin) -> tuple[str | None, list[tuple]]:
    """(refusal or None, [(column, old, new), ...]) for the regnal year."""
    if reigns.regnal_of_day(row["king"], twin["entry_date"]) \
            != twin["regnal_year"] or not twin["regnal_year"]:
        return REGNAL_DAY, []
    own, mark = row["regnal_year"], row["mark"]
    if own == twin["regnal_year"]:
        return None, ([(FLAG, mark, COUNTED)] if mark == BETWEEN else [])
    if twin["mark"] is not None:
        return REGNAL_COUNTED, []
    iso = twin["entry_date"]
    if mark is None and digit_added(own, twin["regnal_year"]) \
            and never_had(row["king"], own, int(iso[5:7]), int(iso[8:10])):
        return None, [("regnal_year", own, twin["regnal_year"])]
    return REGNAL_OTHER, []


def _google(volume_code: str | None) -> bool:
    return bool(volume_code) and volume_code.endswith("goog")


def _read(path: str) -> list[dict]:
    if not path or not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def days_seen(path: str | None = None) -> dict:
    """{slug: the day its crop prints} for every confirmed reading."""
    out = {}
    for r in _read(path or DAYS_SEEN):
        if r.get("status") == "confirmed" and (r.get("printed") or "").isdigit():
            out[r["slug"]] = int(r["printed"])
    return out


def months_seen(path: str | None = None) -> dict:
    """{slug: the month its crop prints} for every confirmed reading that
    names one (its `month` column; blank where only the day was read)."""
    out = {}
    for r in _read(path or DAYS_SEEN):
        if r.get("status") == "confirmed" and (r.get("month") or "").isdigit():
            out[r["slug"]] = int(r["month"])
    return out


def pages_seen(path: str | None = None) -> dict:
    """{(identifier, leaf): the one year a confirmed reading of it prints}."""
    out = {}
    for r in _read(path or PAGES_SEEN):
        if r.get("status") == "confirmed" and (r.get("printed") or "").isdigit():
            out[(r["identifier"], int(r["leaf"]))] = int(r["printed"])
    return out


def refused_elsewhere(slugs: set, aalt: str = AALT) -> tuple[dict, dict]:
    """({slug: ledger} where a cell ledger under `aalt` holds a withdrawn or
    rejected `entry_date` for it, {slug: hold file} where a hold file names
    it). Read from every file whose header has the columns, so a ledger
    added later is asked too; refusing is the safe direction."""
    csv.field_size_limit(10**9)
    put, held = {}, {}
    for path in sorted(glob.glob(os.path.join(aalt, "*.csv"))):
        name = os.path.basename(path)
        if os.path.abspath(path) == os.path.abspath(LEDGER):
            continue
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            rd = csv.DictReader(f)
            cols = set(rd.fieldnames or ())
            if "slug" not in cols:
                continue
            ledger = {"column", "status"} <= cols
            hold = "held" in name and "status" in cols
            if not (ledger or hold):
                continue
            for r in rd:
                s = r.get("slug")
                if s not in slugs:
                    continue
                st = r.get("status")
                if ledger and r.get("column") == "entry_date" and (
                        st in ("withdrawn", "rejected")
                        or (st == "acted" and not (r.get("new") or "").strip())):
                    put.setdefault(s, name)
                if hold and not ledger and st not in ("rejected", "withdrawn"):
                    held.setdefault(s, name)
    return put, held


def _pairs_sql(conn: sqlite3.Connection) -> str:
    mark = "{a}." + FLAG if has_flag(conn) else "NULL"
    cols = ("{a}.id AS {a}_id, {a}.slug AS {a}_slug, {a}.entry_date AS"
            " {a}_entry_date, {a}.year AS {a}_year, {a}.month AS {a}_month,"
            " {a}.regnal_year AS {a}_regnal_year, {a}.raw_date_text AS"
            " {a}_raw, {a}.date_confidence AS {a}_conf, {a}.entry_text AS"
            " {a}_text, " + mark + " AS {a}_mark")
    order = ("e.entry_order" if "entry_order" in
             {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
             else "NULL")
    return ("SELECT " + cols.format(a="e") + ", " + cols.format(a="t") + ","
            " e.volume_id AS e_vol_id, " + order + " AS e_order,"
            " e.source_url AS e_source_url, e.leaf AS e_leaf,"
            " ie.is_primary AS e_primary, me.short_code AS e_king,"
            " vme.short_code AS e_vol_king, ve.volume_code AS e_vol,"
            " vt.volume_code AS t_vol,"
            " EXISTS (SELECT 1 FROM entry_rereadings rr WHERE"
            "   (rr.entry_id = e.id AND rr.other_id = t.id) OR"
            "   (rr.entry_id = t.id AND rr.other_id = e.id)) AS paired"
            " FROM entries e"
            " JOIN entry_identity ie ON ie.entry_id = e.id"
            " JOIN entry_identity it ON it.stable_id = ie.stable_id"
            "  AND it.entry_id <> e.id"
            " JOIN entries t ON t.id = it.entry_id"
            " JOIN volumes ve ON ve.id = e.volume_id"
            " JOIN volumes vt ON vt.id = t.volume_id"
            " LEFT JOIN monarchs me ON me.id = e.monarch_id"
            " LEFT JOIN monarchs vme ON vme.id = ve.monarch_id"
            " WHERE e.is_canonical = 1"
            "   AND (e.entry_date IS NULL OR e.entry_date = '')"
            "   AND t.entry_date IS NOT NULL AND t.entry_date <> ''"
            " ORDER BY e.id, t.id")


def _side(r, a: str) -> dict:
    return {k: r[f"{a}_{k}"] for k in
            ("id", "slug", "entry_date", "year", "month", "regnal_year",
             "raw", "conf", "text", "mark")}


def judge(row: dict, twin: dict, paired, primary, twins: int, put: dict,
          held: dict, seen_days: dict,
          glyphs: bool = False) -> tuple[str | None, list[tuple]]:
    """Guards 1 to 6 for one pair: (refusal or None, regnal cells).
    `glyphs`: guard 1 asked at one glyph a word where the pair is on the
    chain path (the share at one glyph, the Latin volumes only)."""
    if twins > 1:
        return TWO_TWINS, []
    if not paired:
        return NOT_PAIRED, []
    if not primary:
        return NOT_PRIMARY, []
    chainable = on_the_chain_path(row["text"], row["raw"],
                                  twin["text"], twin["raw"])
    if not one_writ(row["text"], twin["text"], glyphs and chainable):
        return ONE_WRIT, []
    if twin["conf"] != "inferred":
        return TWIN_UNSURE, []
    iso = twin["entry_date"] or ""
    if len(iso) != 10 or real_date(int(iso[:4]), int(iso[5:7]),
                                   int(iso[8:10])) != iso:
        return NOT_A_DAY, []
    if row["slug"] in put:
        return PUT_BACK, []
    if row["slug"] in held:
        return HELD, []
    if (row["vol"] or "").startswith("papal/"):
        return PAPAL, []
    if not (row["raw"] or "").strip() and LATIN_CLAUSE_RE.match(
            " ".join((twin["raw"] or "").split())):
        return LATIN, []
    if not (row["raw"] or "").strip() and not (twin["raw"] or "").strip() \
            and reads_ut_supra(row["text"], twin["text"]):
        return CHAIN, []
    own = margin_month_day(row["raw"])
    if own is None:
        return NO_DAY, []
    if own != margin_month_day(twin["raw"]) \
            or own != (int(iso[5:7]), int(iso[8:10])):
        return OTHER_DAY, []
    why, cells = regnal(row, twin)
    if why:
        return why, []
    if own[1] % 10 in (3, 8) and _google(row["vol"]) and _google(twin["vol"]) \
            and seen_days.get(row["slug"]) != own[1]:
        return HELD_38, []
    return None, cells


def _lev(a: str, b: str) -> int:
    """Edit distance: the glyphs two readings of one word differ in."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1,
                           prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _bare(word: str) -> str:
    return re.sub(r"[.,;:'*]", "", word).lower()


def days_one_glyph_from(word: str) -> set[int]:
    """Every day of the month a numeral or ordinal one glyph from `word`
    reads as: `xy` is 10, 11, 15 or 20 (the review of slice 2, 2026-12-06),
    `prime` only 1 (`primo`)."""
    from etl.aalt import parse_latin
    w, out = _bare(word), set()
    alpha = "ijvx"
    near = ({w[:i] + c + w[i + 1:] for i in range(len(w)) for c in alpha}
            | {w[:i] + c + w[i:] for i in range(len(w) + 1) for c in alpha}
            | {w[:i] + w[i + 1:] for i in range(len(w))})
    for cand in near:
        v = parse_latin.roman(cand)
        if v and 1 <= v <= 31:
            out.add(v)
    out.update(v for k, v in parse_latin.ORDINALS.items()
               if 1 <= v <= 31 and _lev(w, k) <= 1)
    return out


def nearest_months(word: str) -> tuple[int, set[int]]:
    """(the fewest glyphs `word` is from a month's printed form in
    `parse_latin.MONTHS`, every month that near): `Juiii` is one glyph from
    Junii and one from Julii, so it names neither; `Januahi` is two from
    Januarii and further from every other month."""
    from etl.aalt import parse_latin
    w = _bare(word)
    far = {form: _lev(w, form) for form in parse_latin.MONTHS}
    best = min(far.values())
    return best, {parse_latin.MONTHS[f] for f, d in far.items() if d == best}


def latin_clause(text: str | None) -> tuple[str, str, str] | None:
    """(its day word, its month word, the clause from its opener) of a Latin
    writ's own witness clause: the words either side of the last `die` after
    the last opener `parse_latin.TESTE_RE` reads, so a clause inside the row
    (another writ's, run 42's 19) is never this row's. None where it has no
    such clause."""
    from etl.aalt import parse_latin
    text = " ".join((text or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(text))
    if not openers:
        return None
    tail = text[openers[-1].start():]
    words = tail.split()
    dies = [k for k, w in enumerate(words) if _bare(w) == "die"]
    if not dies or dies[-1] == 0 or dies[-1] + 1 >= len(words):
        return None
    k = dies[-1]
    return words[k - 1], words[k + 1], tail


def latin_judge(row: dict, twin: dict, near: dict, heads: dict,
                seen_days: dict | None = None,
                seen_months: dict | None = None
                ) -> tuple[str | None, list[tuple], dict | None]:
    """Slice 2: (refusal or None, regnal cells, {"raw": the clause as its own
    text reads it, "glyphs": 1 or 2}) for a canonical Latin writ whose twin
    is dated by its clause.

    Its own clause must be the twin's date words within ONE glyph, or TWO
    with the day AND month its print shows read on a scan and recorded in
    `twin_days_seen.csv` (run 47: two glyphs from a day word admit a dozen
    days, and where only the month is misread both readings already agree on
    the day, so the day's reading would witness nothing new), and each glyph a misreading (the canonical's word reading as no
    day or no month: `xyiij`, `xxv]`, `y.`, `prime`, `Seplembris`; `\\i]`,
    `xig.`, `Januahi`), never two readings of a day; a misread month must be
    nearer the twin's month's printed form than any other month's
    (`nearest_months`), the month compared with the twin's DATE. Then `etl.latinday`'s own witnesses, printed apart from either
    scan's clause: the writs either side in the row's volume, dated by their
    own clauses, frame the twin's day (`either_side`, `fits`), and the
    running heads printed nearest it name the twin's year and regnal year
    (`heads_agree`). No page year and no guard 8: no leaf is stored for
    `closerollsreign00britgoog`, and a Latin writ prints no margin day.

    The neighbours admit any day within a week of theirs and the heads name
    only the year, so where the misread word is one glyph from more than one
    day (`xy.` is 10, 11, 15 or 20), the twin's own OCR would be the day's
    only witness: such a row waits for the day its print shows, read on a
    scan and recorded in `twin_days_seen.csv` (the review of 2026-12-06).
    Asked last, so every other refusal names itself first."""
    from etl import latinday
    from etl.aalt import parse_latin
    got = latin_clause(row["text"])
    if got is None:
        return L_NO_CLAUSE, [], None
    day, month, tail = got
    t = (twin["raw"] or "").split()
    tn, tm = _bare(t[0]), _bare(t[-1])
    dn, dm = _lev(_bare(day), tn), _lev(_bare(month), tm)
    if dn + dm == 0:
        return L_SAME, [], None
    if dn + dm > 2:
        return L_GLYPHS, [], None
    tday = int(twin["entry_date"][8:10])
    tmonth = int(twin["entry_date"][5:7])
    reads = (parse_latin.roman(_bare(day))
             or parse_latin.ORDINALS.get(_bare(day)))
    if dn and reads and 1 <= reads <= 31 and reads != tday:
        return L_OWN_READING, [], None
    if dm:
        own = parse_latin.MONTHS.get(_bare(month))
        if own is not None and own != tmonth:
            return L_OWN_READING, [], None
        if own is None:
            near_by, months = nearest_months(month)
            if near_by > 2 or months != {tmonth}:
                return L_MONTHS, [], None
    if latinday.SIC.search(tail):
        return L_SIC, [], None
    why, cells = regnal(row, twin)
    if why:
        return why, [], None
    if latinday.clause_regnal(" ".join((row["text"] or "").split())) \
            not in (None, twin["regnal_year"]):
        return L_REGNAL, [], None
    sides = latinday.either_side(near.get(row["vol_id"], ([], [])),
                                 row["order"])
    if sides is None:
        return L_ALONE, [], None
    if not latinday.fits(sides, latinday._days(twin["entry_date"])):
        return L_FAR, [], None
    if not latinday.heads_agree(heads.get(row["vol_id"], ([], [])),
                                row["order"], twin["regnal_year"],
                                int(twin["entry_date"][:4])):
        return L_HEADS, [], None
    read = (seen_days or {}).get(row["slug"]) == tday
    if dn + dm == 2 and not (
            read and (seen_months or {}).get(row["slug"]) == tmonth):
        return L_TWO_UNREAD, [], None
    if dn and len(days_one_glyph_from(day)) > 1 and not read:
        return L_UNREAD, [], None
    return None, cells, {"raw": f"{day} die {month.rstrip('.,;:')}",
                         "glyphs": dn + dm}


def says_ut_supra(text: str | None) -> bool:
    """Does a writ's own (last) witness clause read "ut supra"? Asked as
    `etl.latinday.carry_of` asks it: an opener (`parse_latin.TESTE_RE`) and
    "ut supra" after the last one."""
    from etl.aalt import parse_latin
    t = " ".join((text or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(t))
    return bool(openers) and bool(
        parse_latin.UT_SUPRA_RE.search(t, openers[-1].end()))


def _misread_ut_supra(text: str | None) -> tuple[str, str] | None:
    """(the two words, the clause as the scan reads it) where a writ's own
    last witness clause opens, after an optional "rege", with two words one
    glyph each from "ut" and "supra", the marks the scan adds dropped, and
    `UT_SUPRA_RE` does not read it; else None."""
    from etl.aalt import parse_latin
    t = " ".join((text or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(t))
    if not openers or says_ut_supra(t):
        return None
    words, kept, first = [], [openers[-1].group(0)], True
    for tok in t[openers[-1].end():].split():
        kept.append(tok)
        word = re.sub(r"[^a-z]", "", tok.lower())
        if not word:
            continue
        if first and word == "rege":
            first = False
            continue
        first = False
        words.append(word)
        if len(words) == 2:
            break
    if len(words) != 2 or _lev(words[0], "ut") > 1 \
            or _lev(words[1], "supra") > 1:
        return None
    return " ".join(words), " ".join(kept)


def ut_supra_misread(text: str | None) -> str | None:
    """Slice 4: the words a writ's own last clause reads where it is "ut
    supra" misread one glyph a word (`at supra`, `nt supra`, `ut snpra`,
    `ut- supra`, `ut / supra`), else None (a clause `UT_SUPRA_RE` reads
    already is None too)."""
    got = _misread_ut_supra(text)
    return got[0] if got else None


def reads_ut_supra(text: str | None, twin_text: str | None) -> bool:
    """Does a writ's own last clause read "ut supra": as `says_ut_supra`
    reads it, or misread one glyph a word where its one other reading's
    clause reads it exactly (the second scan of the same print, which the
    parser carried at ingest, is the witness the canonical's glyphs lack)."""
    return says_ut_supra(text) or (
        _misread_ut_supra(text) is not None and says_ut_supra(twin_text))


_CHAIN_COLS = ("SELECT e.id, e.slug, e.entry_date, e.raw_date_text,"
               " e.date_confidence, e.entry_text, e.volume_id, e.entry_order"
               " FROM entries e")


def _above(conn: sqlite3.Connection, volume_id, order):
    return conn.execute(_CHAIN_COLS + " WHERE e.volume_id = ? AND"
                        " e.entry_order < ? ORDER BY e.entry_order DESC"
                        " LIMIT 1", (volume_id, order)).fetchone()


def _others(conn: sqlite3.Connection, entry_id) -> list:
    """Every other reading of a writ: the other rows of its stable id."""
    return conn.execute(
        _CHAIN_COLS.replace(" FROM entries e", "") + " FROM entry_identity a"
        " JOIN entry_identity b ON b.stable_id = a.stable_id"
        "  AND b.entry_id <> a.entry_id"
        " JOIN entries e ON e.id = b.entry_id WHERE a.entry_id = ?",
        (entry_id,)).fetchall()


def _paired(conn: sqlite3.Connection, a, b) -> bool:
    return conn.execute(
        "SELECT 1 FROM entry_rereadings WHERE (entry_id = ? AND other_id = ?)"
        " OR (entry_id = ? AND other_id = ?)", (a, b, b, a)).fetchone() \
        is not None


def chain_judge(conn: sqlite3.Connection, row: dict, twin: dict, near: dict,
                heads: dict, stream_for, put: dict | None = None,
                held: dict | None = None,
                glyphs: bool = False) -> tuple[str | None, list[tuple],
                                               dict | None]:
    """Slice 3: (refusal or None, regnal cells, the chain) for a canonical writ
    whose own
    clause reads "Teste ut supra" and whose twin holds a carried date.

    The canonical chain is walked up its volume, by `entry_order`, through
    undated writs that say "ut supra" to the first dated writ (the root),
    no further than `parse_latin.MAX_INHERIT_DEPTH` writs, the depth the
    parser itself carries a date as inferred. The root must print a clause of
    its own and hold the twin's date. Every writ of the chain must be one
    writ read twice (one other reading, paired in `entry_rereadings`,
    sharing 0.8 of the longer text, holding the twin's date as inferred),
    and the root's second reading, paired and sharing 0.8 of the longer
    text, must hold that date by a clause of its own; no ledger under
    `data/aalt` may have put a date back on (or refused one to) a writ of
    the chain, nor a hold file name one (`put`, `held`: `refused_elsewhere`
    over the chain's volume, which guard 2 asks of the row alone). The second reading must hold the chain's writs in the same order,
    each directly below the one above, and its own scan, read again from the
    Tesseract cache (`etl.latinday.nothing_between`), must print nothing
    between them: the canonical's stored text cannot show a writ it lost,
    and a second scan of the same print, read twice, can. Then guard 5's
    regnal test and `etl.latinday`'s witnesses printed apart from either
    scan, as slice 2 asks them: the writs either side dated by their own
    clauses frame the day, and the running heads name the year."""
    from etl import latinday
    from etl.aalt import parse_latin
    links, order, misread, carried = [], row["order"], [], []
    root = None
    first = conn.execute(_CHAIN_COLS + " WHERE e.id = ?",
                         (row["id"],)).fetchone()
    links.append(first)
    while root is None:
        a = _above(conn, row["vol_id"], order)
        if a is None:
            return C_NO_ROOT, [], None
        order = a["entry_order"]
        printed = bool((a["raw_date_text"] or "").strip())
        if a["entry_date"] and printed:
            root = a
            break
        if printed:
            return C_NO_ROOT, [], None
        if not says_ut_supra(a["entry_text"]):
            # slice 4: "ut supra" misread, its one other reading the witness
            other = _others(conn, a["id"])
            if len(other) != 1 or not reads_ut_supra(
                    a["entry_text"], other[0]["entry_text"]):
                return (C_ROOT_CARRY if a["entry_date"] else C_NO_ROOT), \
                    [], None
            misread.append(a["slug"])
        if a["entry_date"]:
            # slice 4: a writ dated 'ut supra' (no date text) is a link of
            # the chain, not its root: it holds the twin's date, inferred
            if a["entry_date"] != twin["entry_date"] \
                    or a["date_confidence"] != "inferred":
                return C_CARRY_OTHER, [], None
            carried.append(a["slug"])
        links.append(a)
        if len(links) > parse_latin.MAX_INHERIT_DEPTH:
            return C_DEEP, [], None
    iso = twin["entry_date"]
    if not (root["raw_date_text"] or "").strip() \
            or root["date_confidence"] != "inferred":
        return C_ROOT_CARRY, [], None
    if root["entry_date"] != iso:
        return C_ROOT_OTHER, [], None
    if any(link["slug"] in (put or {}) or link["slug"] in (held or {})
           for link in links):
        return C_LINK_PUT, [], None
    twins, glyphed = [], []
    for link in links:
        other = _others(conn, link["id"])
        if len(other) != 1 or not _paired(conn, link["id"], other[0]["id"]) \
                or not one_writ(link["entry_text"], other[0]["entry_text"],
                                glyphs and on_the_chain_path(
                                    link["entry_text"],
                                    link["raw_date_text"],
                                    other[0]["entry_text"],
                                    other[0]["raw_date_text"])) \
                or other[0]["entry_date"] != iso \
                or other[0]["date_confidence"] != "inferred":
            return C_LINK, [], None
        if share_of_longer(link["entry_text"],
                           other[0]["entry_text"]) < SHARE:
            glyphed.append(link["slug"])
        twins.append(other[0])
    other = _others(conn, root["id"])
    if len(other) != 1 or not _paired(conn, root["id"], other[0]["id"]) \
            or not one_writ(root["entry_text"], other[0]["entry_text"],
                            glyphs) \
            or other[0]["entry_date"] != iso \
            or other[0]["date_confidence"] != "inferred" \
            or not (other[0]["raw_date_text"] or "").strip():
        return C_ROOT_TWIN, [], None
    if share_of_longer(root["entry_text"], other[0]["entry_text"]) < SHARE:
        glyphed.append(root["slug"])
    chain = twins + [other[0]]
    for lower, upper in zip(chain, chain[1:]):
        a = _above(conn, lower["volume_id"], lower["entry_order"])
        if a is None or a["id"] != upper["id"]:
            return C_ORDER, [], None
    stream = stream_for(twin["vol"])
    if stream is None:
        return C_UNSEEN, [], None
    for lower, upper in zip(chain, chain[1:]):
        refused = latinday.nothing_between(stream, upper["entry_text"],
                                           lower["entry_text"])
        if refused:
            return C_BETWEEN + refused, [], None
    why, cells = regnal(row, twin)
    if why:
        return why, [], None
    if latinday.clause_regnal(" ".join((row["text"] or "").split())) \
            not in (None, twin["regnal_year"]):
        return C_REGNAL, [], None
    sides = latinday.either_side(near.get(row["vol_id"], ([], [])),
                                 row["order"])
    if sides is None:
        return C_ALONE, [], None
    if not latinday.fits(sides, latinday._days(iso)):
        return C_FAR, [], None
    if not latinday.heads_agree(heads.get(row["vol_id"], ([], [])),
                                row["order"], twin["regnal_year"],
                                int(iso[:4])):
        return C_HEADS, [], None
    own = _misread_ut_supra(row["text"])
    return None, cells, {"root": root["slug"], "root_raw": root["raw_date_text"],
                         "twin_root": other[0]["slug"],
                         "twin_root_raw": other[0]["raw_date_text"],
                         "depth": len(links),
                         "own": own[1] if own else None,
                         "misread": misread, "carried": carried,
                         "glyphed": glyphed}


def day_refusal(v: dict | None, year: int | None = None) -> str | None:
    """Guard 8: why the day pass's reader refuses the day a row carries, or
    None where it reads that day printed beside the act's first line, or
    above it by the calendar's convention with nothing else beside it.

    `v` is `etl.collapsedday.day_verdict`'s dict (None: no leaf of the volume
    in the cache), `year` the twin's. A day level with the act stands though
    margin text stands beside it too: that text is the place printed under
    the date. Taken from above, the same text may be the act's own date,
    lost, which is how the day pass's review of 2026-10-04 found 5 of 7 such
    acts wrong. An act the reader finds on the NEXT leaf must stand under
    the twin's year there, since guard 7 read the year of the leaf it is
    filed under (the review of 2026-12-06, run 45)."""
    from etl import collapsedday
    if v is None:
        return collapsedday.NO_PAGE
    if v["why"] != collapsedday.OWN_DAY:
        return v["why"]
    if not v["level"] and v["lost_beside"]:
        return DAY_LOST
    if v.get("overleaf") and v.get("above") != year:
        return OVERLEAF
    return None


def _page_year(year, twin_year: int) -> str | None:
    """How the page's year names the twin's, or None where it does not."""
    from etl.regnalmisread import _hundreds_misread
    if year == twin_year:
        return f"its own page prints {twin_year}"
    if year and _hundreds_misread(year, twin_year):
        return (f"its own page prints {twin_year} (read {year}, its hundreds"
                " digit misread)")
    return None


def survey(conn: sqlite3.Connection, cache: str = CACHE,
           pages_for=None, seen_days: dict | None = None,
           seen_pages: dict | None = None, aalt: str = AALT,
           days_for=None, stream_for=None, ledger: str | None = None,
           seen_months: dict | None = None, glyphs: bool = True) -> dict:
    """Every canonical undated row whose second reading is dated, judged.

    -> {"seen", "classes": Counter, "cells", "slugs", "unread", "carried",
    "glyphed"}. `glyphs`: a pair on the chain path in a Latin volume is one
    writ at 0.82 of the longer text at one glyph a word as well as at 0.8
    plain (the default since run 59; `glyphs=False` is the plain share
    alone, `--without-one-glyph`, a report); "glyphed" names the writs of
    the chains carried that were one writ only so.
    `pages_for(identifier)` hands over a volume's cached pages, and
    `days_for(identifier)` the day pass's reader of its acts
    (`etl.collapsedday.day_reader`), both from the Tesseract cache outside
    tests; `stream_for(volume_code)` the second reading of a twin's volume
    read again (`etl.latinday.page_stream`), or None with no cache.
    `ledger` is the ledger a write goes through (the tracked file under
    `aalt` by default): a chain's note names a root this pass dated from
    its own record, so a rehearsal through a scratch copy writes the notes
    the served write will (run 47: the 7 rows slice 2 dated at two glyphs
    became roots of slice 3's chains on the next round)."""
    from etl import collapsedday
    from etl import regnalmisread as rm
    if stream_for is None:
        streams: dict = {}

        def stream_for(volume_code):
            from etl import latinday
            ident = (volume_code or "").split("/ia_", 1)[-1]
            if ident not in streams:
                streams[ident] = latinday.page_stream(
                    latinday.CACHE_NAMES.get(ident, ident), cache)
            return streams[ident]
    pages_for = pages_for or (lambda ident: cached_pages(ident, cache))
    if days_for is None:
        readers: dict = {}

        def days_for(ident):
            if ident not in readers:
                readers[ident] = collapsedday.day_reader(ident, cache)
            return readers[ident]
    seen_days = days_seen() if seen_days is None else seen_days
    seen_months = months_seen() if seen_months is None else seen_months
    seen_pages = pages_seen() if seen_pages is None else seen_pages
    rows = list(conn.execute(_pairs_sql(conn)))
    twins = collections.Counter(r["e_id"] for r in rows)
    put, held = refused_elsewhere({r["e_slug"] for r in rows}, aalt)
    latin_vols = _latin_volumes(conn) if glyphs else set()
    classes: collections.Counter = collections.Counter()
    todo, latin, chain = [], [], []
    for r in rows:
        row, twin = _side(r, "e"), _side(r, "t")
        row.update(king=r["e_king"], vol=r["e_vol"], vol_id=r["e_vol_id"],
                   order=r["e_order"])
        twin.update(vol=r["t_vol"])
        why, cells = judge(row, twin, r["paired"], r["e_primary"],
                           twins[r["e_id"]], put, held, seen_days,
                           glyphs=row["vol"] in latin_vols)
        if why == LATIN:
            latin.append((row, twin))
        elif why == CHAIN:
            chain.append((row, twin))
        elif why:
            classes[why] += 1
        else:
            todo.append((r, row, twin, cells))
    undated = [({"id": r["e_id"], "slug": r["e_slug"],
                 "source_url": r["e_source_url"], "leaf": r["e_leaf"],
                 "raw_date_text": r["e_raw"], "reign": r["e_king"],
                 "vol_reign": r["e_vol_king"]}, None, twin["entry_date"], None)
               for r, row, twin, cells in todo]
    witness = rm.page_witness(conn, undated, pages_for, one_year_pages=True) \
        if undated else {}
    out_cells, slugs, unread, carried, glyphed = [], [], [], {}, set()
    for r, row, twin, rcells in todo:
        year, why = witness[r["e_id"]]
        ty = int(twin["entry_date"][:4])
        how = _page_year(year, ty) if why is None else None
        # only where the parser found the row on its leaf and read no year
        # there: where it cannot find the row, the stored leaf is unproved
        if how is None and why == rm._HELD_NO_YEAR:
            ident = rm.ia_identifier(r["e_source_url"])
            if seen_pages.get((ident, r["e_leaf"])) == ty:
                how = f"its own page prints {ty} (read on its scan)"
        if how is None:
            if why == rm._HELD_NO_PAGE:
                unread.append(row["slug"])
            reason = why or f"its page prints {year}, not the twin's {ty}"
            classes[PAGE + reason] += 1
            continue
        read_day = days_for(rm.ia_identifier(r["e_source_url"]))
        refused = day_refusal(read_day(r["e_leaf"], row["text"], row["raw"])
                              if read_day else None, ty)
        if refused:
            classes[DAY + refused] += 1
            continue
        classes[CARRIED] += 1
        slugs.append(row["slug"])
        carried[row["slug"]] = twin["slug"]
        note = (f"its second reading {twin['slug']} holds {twin['entry_date']};"
                f" its own margin prints {row['raw']!r} as the twin's does;"
                f" {how}; the date is in regnal year {twin['regnal_year']}")
        cells = [("entry_date", row["entry_date"], twin["entry_date"]),
                 ("year", row["year"], twin["year"]),
                 ("date_confidence", row["conf"], "inferred")]
        if refile._as_written(row["month"]) != refile._as_written(twin["month"]):
            cells.append(("month", row["month"], twin["month"]))
        for col, old, new in cells + rcells:
            if refile._as_written(old) == refile._as_written(new):
                continue
            out_cells.append(dict(refile._row("entries", row["id"],
                                              row["slug"], col, old, new,
                                              note), proposed_by=PROPOSER))
    if latin:
        from etl import latinday
        near, heads = latinday._neighbours(conn), latinday._heads(conn)
        for row, twin in latin:
            why, rcells, got = latin_judge(row, twin, near, heads,
                                           seen_days, seen_months)
            if why:
                classes[why] += 1
                continue
            raw, two = got["raw"], got["glyphs"] == 2
            classes[LATIN_CARRIED_TWO if two else LATIN_CARRIED] += 1
            slugs.append(row["slug"])
            carried[row["slug"]] = twin["slug"]
            apart = ("two glyphs apart, the day and month its print shows"
                     " read on a scan (data/aalt/twin_days_seen.csv)" if two
                     else "one glyph apart")
            note = (f"its second reading {twin['slug']} holds"
                    f" {twin['entry_date']}; its own clause reads"
                    f" {raw!r} where the twin's reads"
                    f" {' '.join(twin['raw'].split())!r}, {apart};"
                    f" the writs either side, dated by their own clauses,"
                    f" frame the day, and the running heads nearest it name"
                    f" {twin['entry_date'][:4]} and regnal year"
                    f" {twin['regnal_year']}")
            cells = [("entry_date", row["entry_date"], twin["entry_date"]),
                     ("year", row["year"], twin["year"]),
                     ("month", row["month"], twin["month"]),
                     ("date_confidence", row["conf"], "inferred"),
                     ("raw_date_text", row["raw"], raw)]
            for col, old, new in cells + rcells:
                if refile._as_written(old) == refile._as_written(new):
                    continue
                out_cells.append(dict(refile._row("entries", row["id"],
                                                  row["slug"], col, old, new,
                                                  note), proposed_by=PROPOSER))
    if chain:
        from etl import latinday
        near, heads = latinday._neighbours(conn), latinday._heads(conn)
        vols = sorted({row["vol_id"] for row, _ in chain})
        in_vols = {s for (s,) in conn.execute(
            "SELECT slug FROM entries WHERE volume_id IN (%s)"
            % ",".join("?" * len(vols)), vols)}
        put_c, held_c = refused_elsewhere(in_vols, aalt)
        own = ledger or os.path.join(aalt, os.path.basename(LEDGER))
        mine = {r["slug"] for r in refile.read_day_ledger(own)
                if r.get("status") == "acted" and r.get("column")
                == "entry_date"} if os.path.exists(own) else set()
        for row, twin in chain:
            why, rcells, got = chain_judge(conn, row, twin, near, heads,
                                           stream_for, put_c, held_c,
                                           glyphs=row["vol"] in latin_vols)
            if why:
                classes[why] += 1
                if why == C_UNSEEN:
                    unread.append(row["slug"])
                continue
            classes[CHAIN_CARRIED] += 1
            slugs.append(row["slug"])
            glyphed.update(got.get("glyphed") or ())
            carried[row["slug"]] = twin["slug"]
            how = ("dated from its second reading's clause by this pass's"
                   " slice 2, so one witness with it" if got["root"] in mine
                   else "dated by it")
            own = (f"its own clause reads {got['own']!r} (the scan's 'ut"
                   f" supra', as its second reading's clause reads it)"
                   if got.get("own") else "its own clause reads 'ut supra'")
            links = "".join(
                f"; {n} writ(s) of its chain {what}" for n, what in (
                    (len(got.get("carried") or ()),
                     "already dated 'ut supra'"),
                    (len(got.get("misread") or ()),
                     "read 'ut supra' misread one glyph a word, their second"
                     " readings reading it"),
                    (len(got.get("glyphed") or ()),
                     "one writ read twice only at one glyph a word")) if n)
            note = (f"its second reading {twin['slug']} holds"
                    f" {twin['entry_date']}, carried 'ut supra'; {own}"
                    f" {got['depth']} writ(s) below {got['root']},"
                    f" whose own clause reads"
                    f" {' '.join((got['root_raw'] or '').split())!r} ({how}),"
                    f" and whose second reading {got['twin_root']} reads"
                    f" {' '.join((got['twin_root_raw'] or '').split())!r}"
                    f"{links};"
                    f" both readings hold the chain's writs in one order, the"
                    f" twin's scan prints nothing between them, the writs"
                    f" either side frame the day and the running heads name"
                    f" {twin['entry_date'][:4]} and regnal year"
                    f" {twin['regnal_year']}")
            cells = [("entry_date", row["entry_date"], twin["entry_date"]),
                     ("year", row["year"], twin["year"]),
                     ("month", row["month"], twin["month"]),
                     ("date_confidence", row["conf"], "inferred")]
            for col, old, new in cells + rcells:
                if refile._as_written(old) == refile._as_written(new):
                    continue
                out_cells.append(dict(refile._row("entries", row["id"],
                                                  row["slug"], col, old, new,
                                                  note), proposed_by=PROPOSER))
    return {"seen": len(rows), "classes": classes, "cells": out_cells,
            "slugs": slugs, "unread": unread, "carried": carried,
            "glyphed": sorted(glyphed)}


def apply(conn: sqlite3.Connection, got: dict, path: str | None = None) -> int:
    """Write the dates, every original on disk first. A row whose volume has
    no cached page (`unread`) is neither written nor withdrawn."""
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo=UNDO, keep=frozenset(got["unread"]),
                              owner=PROPOSER)


def taken_over(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """{("entries", slug): why} for every row this pass dated of which some
    cell has moved since (a later pass re-dated its day) while another still
    holds what this pass wrote. A revert cell by cell would leave such a row
    dated with no year, `uncertain`, and its impossible regnal number back
    (the review of 2026-12-06), so it is left whole and named."""
    cells = collections.defaultdict(set)
    for r in refile.read_day_ledger(path or LEDGER):
        if r.get("status") != "withdrawn":
            cells[r["slug"]].add(refile._holds(conn, r))
    return {("entries", s): "a cell of it has moved since the carry (a later"
            " pass wrote over it), so the row is left whole"
            for s, held in cells.items() if "new" in held and held != {"new"}}


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    """Put back every row this corpus still holds as written, whole; a row
    another pass has partly moved since is left whole and named."""
    path = path or LEDGER
    return refile.revert_cells(conn, path, owner=PROPOSER,
                               leave=taken_over(conn, path))


def twins_moved(conn: sqlite3.Connection, path: str | None = None) -> list[str]:
    """The rows holding a date this pass carried whose second reading no
    longer holds it: the witness has moved since, so the carry is unproved."""
    out = []
    for r in refile.read_day_ledger(path or LEDGER):
        if r.get("status") == "withdrawn" or r["column"] != "entry_date" \
                or refile._holds(conn, r) != "new":
            continue
        dates = {d for (d,) in conn.execute(
            "SELECT t.entry_date FROM entries e"
            " JOIN entry_identity ie ON ie.entry_id = e.id"
            " JOIN entry_identity it ON it.stable_id = ie.stable_id"
            "  AND it.entry_id <> e.id"
            " JOIN entries t ON t.id = it.entry_id WHERE e.slug = ?",
            (r["slug"],))}
        if r["new"] not in dates:
            out.append(r["slug"])
    return out


def counts(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM entries WHERE entry_date IS"
                        " NULL OR entry_date = ''").fetchone()[0]


def report(conn: sqlite3.Connection, got: dict) -> None:
    print(f"  undated: {counts(conn):,}")
    print(f"  canonical undated rows with a dated second reading, pairs:"
          f" {got['seen']:,}")
    for cls, n in got["classes"].most_common():
        print(f"    {n:6,}  {cls}")
    for s in got["slugs"]:
        print(f"      {s}  <- {got['carried'][s]}")
    if got.get("glyphed"):
        print(f"    {len(got['glyphed']):,} writ(s) of the chains carried are"
              " one writ read twice only at one glyph a word:")
        for s in got["glyphed"]:
            print(f"      {s}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.twindate",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the dates (ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--cache", default=CACHE,
                    help="the Tesseract cache the pages are read back from")
    ap.add_argument("--without-one-glyph", action="store_true",
                    help="a report: the plain share alone, a pair on the"
                    " chain path in a Latin volume one writ only at 0.8 of"
                    " the longer text, not also at 0.82 at one glyph a word"
                    " (refused beside --apply, --revert)")
    args = ap.parse_args(argv)
    if args.without_one_glyph and (args.apply or args.revert):
        print("  --without-one-glyph is a report: nothing written",
              file=sys.stderr)
        return 2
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
    if not os.path.isdir(args.cache):
        print(f"  no Tesseract cache at {args.cache}: no page can be read"
              " back, so nothing is judged (pass --cache)", file=sys.stderr)
        return 2
    conn = connect(args.db, readonly=not args.apply)
    got = survey(conn, args.cache, ledger=args.ledger,
                 glyphs=not args.without_one_glyph)
    report(conn, got)
    if not got["seen"]:
        print("  no canonical undated row has a dated second reading: is this"
              " the corpus?", file=sys.stderr)
        return 2
    if args.apply:
        n = apply(conn, got, args.ledger)
        print(f"\n  wrote {n:,} cells ({len(got['slugs']):,} entries) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        report(conn, survey(conn, args.cache, ledger=args.ledger))
        print("\n  companions: python3 -m etl.refile <db>; python3 -m"
              " etl.sequence <db> (reports); python3 -m etl.precompute <db>"
              " --only facets; python3 -m etl.personconflation <db>"
              " --lives-only; then recount_stored_totals and stamp_corpus;"
              " and python3 -m etl.collapsedday <db> --cache <tess_cache> (a"
              " report: a dated row is the day pass's to judge, its day the"
              " one printed beside it)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
