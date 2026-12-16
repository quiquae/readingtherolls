"""The day a Latin writ spells as a word, dated where the parser read numerals.

The Latin editions of Henry III's Patent and Close Rolls close each writ with
its witness clause, and `etl.aalt.parse_latin.DATE_RE` reads the day there
only as a numeral (`xxx die Octobris`). A clerk who wrote the regnal year as
a word wrote the day as one too, so on the served corpus of 30 November 2026
writs like these were stored undated, each keeping its place and its regnal
year:

    patent-ia_patentrollsreig00sirgoog-00155   Teste comite, apud Farnham,
        nono die Marcii, anno regni domini regis primo.
    patent-ia_patentrollsreig00sirgoog-00251   Teste comite, apud Wintoniam,
        primo die Aprilis, anno regni nostri primo.

`-00155` sits between writs its volume dates 9 and 11 March 1217 by their
own clauses. The parser now reads a day spelled as a word, as a fallback and
only in the writ's own clause (`parse_latin.clause_word_date`), so a fresh
parse dates these itself. This pass dates the rows already stored, by
calling the parser's own `read_entry` on the stored text, under the reign
and regnal year the row holds, so the repair and the ingest read each writ's
own clause alike. (A fresh parse would also carry the new date to the "Teste
ut supra" writs after it; this pass writes no carry.) Two printed things in
the writ: its clause's day and month, and the regnal year it states or the
parser carried to it.

A carried regnal year can be stale, and a wrong one moves a date by a year,
which nothing in the writ could show; a clerk can write June for July. So a
date is written only where the writs either side agree: the nearest writ
before it AND the nearest after it in its volume dated by their own clauses
(`inferred`, a date text of their own) both lie within `NEAR_DAYS` of it,
and it lies between them, give or take `BETWEEN_SLACK` days. Refused and
named: a clause, or the writ's text as the parser reads it, stating another
regnal year than the row holds; a day no calendar has; a date outside the
years its volume states; a day the editors mark "(sic)"; a writ whose other
reading (the same coordinate, or the same opening letters in its volume: a
page the scan holds twice) holds or is given another date; and a date its
neighbours do not frame.

The first version, written 2026-11-30 02:01, asked only the nearer
neighbour, and dated 168 rows. An independent review read the 168 against
their pages, their twins and the king's itinerary and found 8 probably
wrong: 3 a year or more out (a body recital or a stale carry shared by the
neighbour that vouched for them; a twin dated four years later; one page
scanned twice and given two years), 2 days the editors mark "(sic)", 3
a month out (June printed among acts of July twice; October among acts of
September). The rules above refuse all 8, and 14 more; the 22 were put
back through a ledger cut to them.

A NUMERAL DAY BESIDE A MISREAD MONTH, since 2026-11-30 (run 31). 438 undated
Latin writs printed a numeral day in their own clause beside a month the scan
misread ("vij. die Aprihs", "xxv die August!", "ij. die Juhi"), which
`parse_latin.DATE_RE` cannot read. The parser now reads the forms
`parse_latin.MONTH_MISREADINGS` names (`clause_misread_date`), and this pass
dates the stored rows by the same guards. A form that names two months
("Juhi": Julii with its li read as h, or Junii) the parser leaves undated;
here each month is asked of the writs either side, and the row is written
only where exactly one is framed. Measured on the served corpus of 30
November 2026: 311 rows read, 247 written (Juhi 37 to July, Jimii, Juiiii and
Juuii 6 to June: the months the scan's confusions predict), 53 refused as far
from their neighbours, 1 as two months framed. 5 drawn at random were read on
their leaf images, 5 printing the day and month written.

A DAY WHOSE NUMERAL THE SCAN MISREAD, since 2026-11-30 (run 32). 437 undated
Latin writs printed "die" in their own clause beside a day the parser could
not read; 160 of them a numeral the scan misread as z for x, y for v or ]
for the final j ("xzvj die Julii", "yij die Januarii", "xv] die
Februarii"). The parser reads the 34 forms `parse_latin.NUMERAL_MISREADINGS`
names (`clause_misread_numeral`; never a form ending in y, which is a v or a
j), only beside a month `MONTHS` reads, and this pass dates the stored rows
by the same guards. Measured on the served corpus of 30 November 2026: 94
rows read, 72 written, 22 refused (10 far from their neighbours, 8 by the
heads, 2 by a twin, 1 stating another regnal year, 1 outside its volume's
years). A fresh parse of the six Latin Close Roll texts on disk moves only
the 4 of them it holds and the 7 "ut supra" carries after them.

THE WRIT "TESTE UT SUPRA" BELOW ONE THIS PASS DATED, since 2026-11-30
(run 33). A writ whose own clause reads "Teste ut supra" is dated as the writ
above it: `parse_latin.parse_text` carries that date at ingest, but where the
writ above was stored undated (its day a word, a misread month or numeral)
there was nothing to carry, so 248 such writs stood undated directly below a
writ this pass dated. The stored text is no witness that the writ above IS the
writ above: the Archive's text can lose a writ, or a "Teste" that split two
(an earlier carry over stored rows, `etl.asabove`, was wrong 7 times in 19
where the text had lost what lay between). So a carry is written only where a
second reading of the page, the Tesseract cache of the same scan
(`ocr_tesseract.cached_pages`, read, never written), places the writ above
and the writ below in that order, on one leaf or the next, with no witness
clause between them or inside either that the stored texts lack, and no more
than `CARRY_GAP_WORDS` words between (a page's head and a membrane note, not a
writ). And only where the writ above is dated by its own clause, the row
states the same regnal year, the writs either side dated by their own
clauses frame the date, and the editors' heads vouch for its year. Over the
23,376 adjacent stored pairs of the 9 cached Latin volumes, the second reading
held another witness clause between or inside them for 2,053 (8.8%): mostly
a "Teste" the Archive's text misread, which merged two writs into one row.
A volume no cache here holds carries nothing: the rows are left by name.
The writ below is placed from the words after the writ above's own clause
opens (`nothing_between`, `own_opener`): run 33 placed it from the first run
of words it shares with the page, which can start inside the writ above
through a run the two share, and refused 4 right carries as "a clause
between" (run 34, both placements asked; run 36, 2026-12-01, the second
alone, once the 4 were read on their scans). And every carry the corpus
holds as written must still copy its writ above's date (`carries_held`, a
gate in `etl.verify`).

A writ below one of those carries is dated as it (depth two, run 35's
report, the default since run 36): the writ above may be a carry this
ledger wrote that the corpus still holds, still copying its own writ above,
which stands directly above it and is dated by its own clause
(`carries_below`, read from the ledger the pass writes); every other guard
and the second reading are asked as of a writ dated by its own clause. On
the served corpus (2026-11-30) that dated 89 (71 canonical) and refused 3.
"Teste ut supra" runs on down a page: asked to a fixpoint on a clone, the
chains run to depth 11 (89, 63, 36, 22, 14, 9, 4, 3, 1, 1 below the 164
dated as the writ above), and `parse_latin.MAX_INHERIT_DEPTH` (5) is where
the parser's own carries stop being `inferred`. Past depth two a carry of
a carry is a witness too, round by round (run 38's report; the default
since run 39, `DEPTH`, which dated 63 at depth three, since run 40 36
at depth four, and since run 41 22 at depth five, `MAX_INHERIT_DEPTH`
itself, past which the parser's own carries are `uncertain` and the carry
gate fails an `inferred` one): a carry AT the depth asked is none, so a
write at a depth proposes nothing again.

A MONTH READ IN THE BOOK'S OTHER SCAN, since 2026-12-07 (run 52, opt-in
then: `--twin-scan`, a report; the default since run 60, below). A writ
whose own clause prints a numeral day beside a month form no table names
("xxix. die Juoii", "xxij. die Aphlis")
and that has no second reading the twin pass can ask is read again in the
book's other scan, the cached Tesseract reading of the same print scanned
again (`twin_scan_month`): placed where its own clause opens, by at least
TWIN_SCAN_VOTES runs of four words, its clause there must print the same
numeral day beside a month the form is nearest to, and every guard above
still holds. Calibrated first over every writ read twice in the two pairs of
scans the cache holds: placed so, the other scan's clause beside the same
numeral day prints the writ's own month 1,345 times of 1,345, and its day
disagrees 10.6% of the time (it drops minims), so a day the two read
otherwise is refused. On the served corpus of 7 December 2026 it would date
10 writs (50 cells), each read on the other scan's leaf image, and refuses
an editors' footnote quoting a cancelled clause (`-02051`). The default
survey, and so the date gate, was unchanged then: main's and that code's
surveys of the served corpus were byte-identical.

A MISREAD "UT SUPRA" READ IN THE BOOK'S OTHER SCAN, since 2026-12-07 (run
53, opt-in then under the same `--twin-scan`; the default since run 60). A
writ whose own last clause is "ut supra" misread one glyph a word ("Teste at
supra.", "ut snpra", "ut. supi*a", `twindate.ut_supra_misread`) is read as
"ut supra" where the other scan, placed as use 1 places a writ, prints "ut
supra" in the first words of the clause at its opener and no day there
(`twin_scan_ut_supra`), and is then a carry, every guard of a carry asked
(`carry_of(misread=True)`). A volume with no cache of its own
(`closerollsreign00britgoog`) has what lies between the carry and its writ
above read in the other scan (`twin_scan_carry`), as `etl.twindate`'s slice
3 reads the twin's. A row holding anything after its clause's "ut supra" but
the clause's own regnal year and page furniture is refused
(`only_furniture`): `closerollsreign00britgoog-01642` holds a second writ
there. Refused by name: `patentrollsreig00sirgoog`'s writs
(`TWIN_SCAN_WEAK`), the direction where a dated clause was read "ut supra" 6
times of 404. On the served corpus of 7 December 2026 it would date 24 more
writs (96 cells), all canonical: 10 whose clause the scan misread and 14 of
`britgoog` read in the other scan; 14 of them read on the other scan's leaf
images, 14 right (13 printed writs: `britgoog` holds `-02486`'s page twice,
as `-02500`), and 7 already hold a twin dated the same day. The default
survey was unchanged then (byte-identical to main's on the served corpus).

THE BOOK'S OTHER SCAN READ BY DEFAULT, since 2026-12-09 (run 60): both
uses of the other scan, and run 56's carry below a carry the parser wrote,
are the default survey's, so `--apply` and the date gate ask one survey;
`--without-twin-scan` is a report (exit 2 beside a write). The command's
survey asks the ledger it writes through (`ledger=`), so the slugs a
later pass's ledger dated (`dated_by_ledgers`) include the rows this pass
dated in an earlier round of the same run, however `--ledger` is named.

A WEAK PLACEMENT HANDS THE PAIR TO THE OTHER SCAN TOO (run 64, 2026-12-09;
the default since run 65, `--without-weak-between` a report). 315 of
`patentrollsreig02lytegoog`'s 768 cached leaf images are the Internet
Archive's outage page, and `place` accepts three agreeing runs of four
words, which overlapping are one six-word phrase: a writ whose page the
reading lacks is "placed" on any page sharing a formula, the pair reads out
of order, and the other scan was never asked. Where the own reading places
either writ by fewer than WEAK_RUNS non-overlapping runs, or reads no "ut
supra" in the writ below's span (`placed_weakly`), the other scan is asked
as where it places one nowhere. On the served corpus of 9 December 2026 the
report dated 11 lytegoog02 writs (44 cells), and to its fixpoint 13 (52),
13 of 13 read right on sirgoog's leaves; run 65 made it the default and
wrote the 13 in the same commit, since the date gate asks the default.

THE BETWEEN READ IN THE BOOK'S OTHER SCAN, since 2026-12-09 (run 63, the
default; `--without-other-scan-between` is a report). A carry's between test is asked of the
book's other scan where the row's own cached reading places the writ or the
writ above nowhere (`between_in_either`): `patentrollsreig02lytegoog`'s
cache holds words on 439 of its 768 leaves, `patentrollsreig00sirgoog`'s on
752. A placement out of order or leaves apart is the own reading's word, and
stands. Calibrated first over every row of the two scans whose last clause
reads "ut (proximo) supra", with the row above it (`scratch-gap1-run63/
calib.py`): where both readings place both writs they agree 535 times of 547
for lytegoog02's rows and 438 of 443 for sirgoog's. Of the 8 lytegoog02
pairs its own reading refuses and sirgoog's passes, every one a dated row,
the two read were the own reading's misplacements (a formula writ placed on
its like of another writ, a writ above's span begun a writ early). On the
served corpus of 9 December 2026 it would date 14 lytegoog02 writs (56
cells; lytegoog02 holds two of their pages twice), each read on sirgoog's
leaves: 14 of 14 directly below the writ above's dated clause. And a writ
above must print the date stored for it in its own last witness clause
(`dated_by_its_last_clause`): `-01711` is stored 23 September 1222 from the
end of the writ above it, which opens its row, while its own clause, cut
into `-01712`, prints 23 April (CARRY_ABOVE_FIRST).

Five cells an entry where they change (`raw_date_text`, the clause's day
words; `entry_date`; `year`; `month`; `date_confidence` to `inferred`, what
the parser writes for a writ it dates; a carry keeps its empty date text, as
the parser's own carries do), every original in
`data/aalt/latin_word_days.csv` through `etl.refile.write_cells`.

    python3 -m etl.latinday <db>            # report, read-only
    python3 -m etl.latinday <db> --apply    # write (ledger first)
    python3 -m etl.latinday <db> --revert   # put the originals back
"""
from __future__ import annotations

import argparse
import bisect
import collections
import datetime
import os
import re
import sqlite3
import sys

from etl import refile
from etl.aalt import parse_latin
from etl.db import connect
from etl.printed_spans import spans_by_volume_code, title_years
from etl.regnalfromdate import stated_regnal_sql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "latin_word_days.csv")
PROPOSER = "etl.latinday"
# The depth of the deepest carry the survey a write asks may date, and the
# date gate asks with it: the carries in its chain back to a writ dated by
# its own clause, itself included (a writ directly below that writ is depth
# one), as `carry_chains` counts them. Three since run 39 (2026-12-02),
# four since run 40 (2026-12-05) and five since run 41 (2026-12-05), each
# in the same commit as the ledger holding that depth's rows (63, 36, then
# 22), so the gate is never asked a depth its ledger does not hold. Each
# depth is a round of its own, written after the one above it, since a writ
# is a witness only once the corpus holds its date. Five is the last: the
# parser carries "ut supra" as `inferred` to parse_latin.MAX_INHERIT_DEPTH
# (5) and as `uncertain` past it, and the carry gate fails an `inferred`
# carry deeper than that.
DEPTH = 5
# A writ is dated within this many days of a neighbour dated by its own
# clause, or not at all. A Latin roll runs by membrane, and a membrane's
# writs fall within weeks of each other; a regnal year a year out is 300
# days or more from both neighbours.
NEAR_DAYS = 45
# ...and it lies between the two of them, give or take this many days. An
# independent review read three writs printed "primo die Junii" between
# acts of 30 June and 3 July: the nearer neighbour alone lay within 45 days
# of 1 June, and the clerk had written June for July.
BETWEEN_SLACK = 7

WITHDRAWN = ("no longer proposed: the entry is dated, or its clause no longer"
             " spells a day this pass reads")
WRITTEN = ("written: its own witness clause spells the day as a word, between"
           " writs either side dated by their own clauses within 45 days")
MISREAD = ("written: its own witness clause prints a numeral day beside a"
           " month the scan misread, a form parse_latin.MONTH_MISREADINGS"
           " names, between writs either side dated by their own clauses"
           " within 45 days")
NUMERAL_MISREAD = ("written: its own witness clause prints a day whose"
                   " numeral the scan misread, a form"
                   " parse_latin.NUMERAL_MISREADINGS names, between writs"
                   " either side dated by their own clauses within 45 days")
NO_WORD = ("left: its own clause spells no day and month as words, prints no"
           " day beside a misread month the table names, and no day whose"
           " misread numeral the numeral table names")
NUMERAL = "left: its clause prints a day as a numeral, not this pass's"
OTHER_REGNAL = ("left: its clause states another regnal year than the one the"
                " row holds")
NO_DAY = "left: a day no calendar holds, or no reign to count the year in"
OUTSIDE = "left: a date outside the years its volume states"
FAR = (f"left: the writs either side, dated by their own clauses, are not"
       f" both within {NEAR_DAYS} days of it with it between them, so the"
       " carried regnal year or the clause's month is in doubt")
ALONE = ("left: no writ dated by its own clause on one side of it or the"
         " other in its volume, to compare")
EDITORS_SIC = ("left: the editors print (sic) after its day: the roll's own"
               " day, which they doubt")
HEADS = ("left: the running heads printed nearest it, before and after, name"
         " neither its year of grace or neither its regnal year, or it has"
         " none: the regnal year carried to it is in doubt")
TWO_MONTHS = ("left: its misread month is a form that names two months, and"
              " the writs either side frame a day in each")
TWIN_DIFFERS = ("left: another reading of the same writ (its coordinate's"
                " twin) holds or is given another date")
CARRIED = ("written: its own clause reads 'Teste ut supra', and the writ"
           " directly above it is dated by its own clause; a second reading"
           " of the page (the Tesseract cache) holds the two in that order"
           " with no witness clause between them, or inside either, that the"
           " stored text lacks")
CARRIED_BELOW_A_CARRY = (
    "written: its own clause reads 'Teste ut supra', and the writ directly"
    " above it is a carry this pass wrote, still copying its own writ above,"
    " which is dated by its own clause; the second reading of the page holds"
    " the two in that order with nothing between them")
CARRIED_BELOW_A_CHAIN = (
    "written: its own clause reads 'Teste ut supra', and the writ directly"
    " above it is a carry of a carry this pass wrote, each link still"
    " copying the writ directly above it, back to a writ dated by its own"
    " clause; the second reading of the page holds the two in that order"
    " with nothing between them")
# Run 56 (opt-in then, the default since run 60): the writ directly above is
# a carry the parser wrote at ingest ("Teste ut supra" dated as the writ
# before it, `parse_latin.parse_text`), not one this pass wrote. The chain
# is walked up its volume through such carries to the first writ dated by
# its own clause, every link asked, its depth counted as the parser counts
# it.
CARRIED_BELOW_THE_PARSERS = (
    "written: its own clause reads 'Teste ut supra', and the writ directly"
    " above it is a carry the parser wrote at ingest, its chain of such"
    " carries going back to a writ dated by its own clause, each link"
    " holding that date as inferred, reading 'ut supra' and no more than"
    " parse_latin.MAX_INHERIT_DEPTH deep with it; the second reading of the"
    " page holds every writ of the chain in order with nothing between them")
# Run 58 (the default since run 60): a carry this pass wrote below the
# parser's carries is a writ above in its turn, and so is a carry of it:
# its depth is counted through the parser's links (`carry_levels`), and the
# carry gate walks them (`carry_chains`).
CARRIED_BELOW_A_PARSERS_CHAIN = (
    "written: its own clause reads 'Teste ut supra', and the writ directly"
    " above it is a carry this pass wrote whose chain goes back, through"
    " carries the parser wrote at ingest, to a writ dated by its own clause,"
    " each link holding that date as inferred, no more than"
    " parse_latin.MAX_INHERIT_DEPTH deep with it; the second reading of the"
    " page holds the two in that order with nothing between them")
PC = "left, a carry the parser wrote above it: "
PC_NO_ROOT = (PC + "above its chain stands an undated writ, or none: no writ"
              " dated by its own clause to carry from")
PC_NOT_UT_SUPRA = (PC + "a writ of its chain holds no date text and its own"
                   " last clause reads no 'ut supra'")
PC_NOT_PARSERS = (PC + "a writ further up its chain was dated by a later"
                  " pass's ledger (latin_word_days.csv, twin_dates.csv), not"
                  " by the parser at ingest")
PC_UNSURE = (PC + "a writ of its chain, or its root, is not inferred: carried"
             " past parse_latin.MAX_INHERIT_DEPTH at ingest, or marked since")
PC_OTHER = (PC + "a writ of its chain holds another date than the writ dated"
            " by its own clause it goes back to")
PC_REGNAL = (PC + "a writ of its chain, or its root, states another regnal"
             " year than it")
PC_DEEP = (PC + "it would stand more writs below its chain's root than the"
           " parser carries a date as inferred (parse_latin.MAX_INHERIT_DEPTH)")
PC_BETWEEN = PC + "the second reading, between two writs of its chain: "
CARRY_ABOVE = ("left: its clause reads 'ut supra', and the writ directly above"
               " it is not dated by its own clause")
# Run 58: the writ directly above is a carry this pass wrote, its chain
# holding, already MAX_INHERIT_DEPTH writs below its root. Before, such a
# row had been named PC_NOT_PARSERS, as if its chain stood on the parser's
# carries; the three run 57 found stand below this pass's own five
# (`-01586`, `-02152`, `-02378`).
CARRY_DEEP = ("left: its clause reads 'ut supra', and the writ directly above"
              " it is a carry this pass wrote at the parser's own depth: it"
              " would stand more writs below its chain's root than the parser"
              " carries a date as inferred (parse_latin.MAX_INHERIT_DEPTH)")
# Run 62 (run 60's review): the writ directly above was dated, with no date
# text of its own, by a later pass's ledger, so no walk through the
# parser's carries starts there (`whose_carry`). Such a row had been named
# PC_NOT_PARSERS, "a carry the parser wrote above it", false of the writ
# the walk met: on the served corpus of 9 December 2026, 4 rows below
# `etl.twindate`'s carries (`closerollsreign00britgoog-01241`, `-01641`,
# `-01736`, `-02152`), and any row below a carry this pass wrote that the
# walk does not take.
CARRY_NOT_WALKED = (
    "left: its clause reads 'ut supra', and the writ directly above it is a"
    " carry this pass wrote that the walk does not take there: at or past"
    " the depth asked (a report's --depth), its chain broken, its writ above"
    " no longer directly above it, its date moved or marked uncertain since,"
    " or its ledger row rejected or withdrawn")
CARRY_LATER = (
    "left: its clause reads 'ut supra', and the writ directly above it was"
    " dated, with no date text of its own, by another pass's ledger"
    " (etl.twindate's twin_dates.csv), not by this pass or the parser: this"
    " pass walks no chain across another pass's ledger, whose links that"
    " pass's own gate holds")
# Run 63: the writ above's stored date words are not in its own last
# clause, so its stored date is an earlier writ's (`dated_by_its_last_clause`).
CARRY_ABOVE_FIRST = (
    "left: its clause reads 'ut supra', and the date stored for the writ"
    " directly above it is not printed in that writ's own last witness"
    " clause: the row above holds an earlier writ's date, not the date of"
    " the writ this one copies")
# Run 66 (2026-12-10): the guard asked of a chain's ROOT too (run 63's
# review: a carry of a carry copies its root's stored date, and the writ
# directly above, a carry, holds no date words to ask), and the writs it
# refuses for a reason not its own named apart (`last_clause_refusal`).
# Each still refuses. On the served corpus of 10 December 2026 the default
# survey is unchanged in every class, refusal and cell: the one row the
# guard refuses for its own reason (`patentrollsreig02lytegoog-01712`,
# whose writ above stores an earlier writ's date) keeps CARRY_ABOVE_FIRST,
# and no row reaches the guard with a writ above or a root it would refuse
# for another: every such row is refused first by another guard.
CARRY_ROOT_FIRST = (
    "left: its clause reads 'ut supra', and the date stored for the writ"
    " dated by its own clause its chain goes back to is not printed in"
    " that writ's own last witness clause: the root holds an earlier"
    " writ's date, not the date the chain copies")
_ABOVE_WRIT = ("left: its clause reads 'ut supra', and the writ directly"
               " above it")
_ROOT_WRIT = ("left: its clause reads 'ut supra', and the writ dated by its"
              " own clause its chain goes back to")
_UNREAD = (" holds date words but no witness clause this pass reads (the"
           " Record Commission's editions print 'T.' for 'Teste'): where"
           " they stand is not asked")
_ITS_OWN = (" reads 'ut supra' in its own last witness clause, its stored"
            " date words standing before it (most often the clause of the"
            " writ above it, cut into its row): the date that clause copies"
            " is not asked")
CARRY_ABOVE_UNREAD = _ABOVE_WRIT + _UNREAD
CARRY_ABOVE_ITS_OWN = _ABOVE_WRIT + _ITS_OWN
CARRY_ROOT_UNREAD = _ROOT_WRIT + _UNREAD
CARRY_ROOT_ITS_OWN = _ROOT_WRIT + _ITS_OWN
CARRY_REGNAL = ("left: its clause reads 'ut supra', and it states another"
                " regnal year than the writ dated above it")
CARRY_UNSEEN = ("left: its clause reads 'ut supra', and no second reading of"
                " its page is cached here to show that nothing lies between"
                " it and the writ dated above it")
CARRY_UNPLACED = ("left: its clause reads 'ut supra', and the second reading"
                  " of its page places it or the writ above it nowhere, out of"
                  " order, or leaves apart")
CARRY_BETWEEN = ("left: its clause reads 'ut supra', and the second reading of"
                 " its page holds a witness clause between it and the writ"
                 " dated above it, or inside either, that the stored text"
                 " lacks, or more words between them than a page's head")
TWIN_SCAN = ("written: its own witness clause prints a numeral day beside a"
             " month form no table names, and the book's other scan, read"
             " again, prints the same day beside a month the form is nearest"
             " to, between writs either side dated by their own clauses"
             " within 45 days")
TS = "left, the other scan: "
TS_NO_DAY = TS + "its own clause prints no numeral day after its opener"
TS_TABLED = TS + "its month is a form a table names: another reader's"
TS_CANCELLED = (TS + "the editors mark its clause cancelled, or quote it:"
                " a struck clause is no witness to the writ's date")
TS_UNSEEN = TS + "no cached reading of the book's other scan here"
TS_NO_OTHER = (TS + "no other scan of the book is known: no writ of its"
               " volume is read twice")
TS_NO_DATE = TS + "the other scan's clause prints no numeral day and month"
TS_OTHER_DAY = (TS + "the other scan's clause prints another day: a minim"
                " count the two readings disagree on is the scan's to settle")
TS_NOT_NEAREST = (TS + "the month the other scan prints is not the month its"
                  " own form is nearest to")
# Slice 5 places a writ in the book's other scan only where at least this
# many runs of four words agree on its first word (`place` asks _VOTES).
# Calibrated on 2026-12-07 (run 52) over every writ read twice in the two
# pairs of scans the cache holds (`closerollsreign00britgoog` read in
# `closerollsofrei03grea`; `patentrollsreig02lytegoog` and
# `patentrollsreig00sirgoog` each in the other): of 1,345 placed so whose
# other scan's clause prints the same numeral day as the writ's own clause,
# 0 print another month; the 5 that do, all `sirgoog` writs read in
# `lytegoog02`'s scan, were placed by fewer than 6.
TWIN_SCAN_VOTES = 6
_MONTH_NAMES = {n: datetime.date(2000, n, 1).strftime("%B") for n in
                range(1, 13)}
# Use 2 (run 53, opt-in): a last clause "ut supra" misread one glyph a word,
# read as "ut supra" where the other scan prints it at the writ's opener.
TS_NOT_UT_SUPRA = (TS + "the other scan's clause at its opener reads no 'ut"
                   " supra' in its first words, or prints a day")
TS_TWO_WRITS = (TS + "words follow its clause's 'ut supra' beyond page"
                " furniture: the row holds a second writ")
TS_WEAK = (TS + "its volume's writs are read in the other scan in the"
           " direction the calibration found weak (a dated clause read 'ut"
           " supra' there 6 times of 404): no second witness")
TWIN_SCAN_CARRIED = ("written: its own clause is 'ut supra' misread one glyph"
                     " a word, which the book's other scan, read again, prints"
                     " at its opener; the writ directly above is dated")
TWIN_SCAN_BETWEEN = ("written: its clause reads 'Teste ut supra', and the"
                     " book's other scan, read again, holds nothing between it"
                     " and the writ above (its volume has no cache of its own)")
# Run 52's calibration of use 2 by direction (§18 of the twin-dates review):
# where a stored last clause is dated, the other scan read "ut supra" there
# 0 times of 752 (closerollsreign00britgoog in closerollsofrei03grea) and 0 of
# 685 (patentrollsreig02lytegoog in patentrollsreig00sirgoog), but 6 of 404
# for patentrollsreig00sirgoog's writs read in lytegoog02's scan, under the
# same guards. That direction is refused, by its volume's identifier.
TWIN_SCAN_WEAK = frozenset({"patentrollsreig00sirgoog"})
TS_UNPLACED = (TS + f"the other scan's reading places it by fewer than"
               f" {TWIN_SCAN_VOTES} agreeing runs, or holds another number"
               " of witness clauses before its own than its stored text does")
CACHE = os.path.join(ROOT, "data", "aalt", "tess_cache.nosync")
# A volume whose code is not its Archive item's name: the text manifest of
# data/aalt/texts/close_rolls_latin_edition fetched closerollsofrei03grea.
CACHE_NAMES = {"closerollsofreig03grea": "closerollsofrei03grea"}
# Words of the second reading allowed between the writ above and the writ
# carrying its date: a page's head, its number, a membrane note. A writ is
# longer, and holds a witness clause besides.
CARRY_GAP_WORDS = 30
# The formula the carry reads: "ut supra", or "ut proximo supra" ("as next
# above"), the clerks of the 1216-1225 Patent Rolls naming the writ above it
# is: the one next above, which is the writ this pass reads. The parser's
# `UT_SUPRA_RE` read neither form with the word between, so 65 undated rows
# (36 canonical, 4 printing "proxima") were judged as clauses dating
# nothing; read on the book's other scan, 6 of 6 drawn at random stand
# directly below the writ above's dated clause (run 61, 2026-12-09). The
# parser's own pattern is not widened: ingest reads as it did, and only
# this pass's carry, which asks every guard, reads the word.
CARRY_UT_SUPRA_RE = re.compile(r"\but\s+(?:prox\w*\s+)?supra\b", re.I)
CARRY_SLACK = 6  # words between where the stored text puts the writ above's
                 # clause and where the second reading holds it (4 seen)
_RUN = 4        # words in a run that places a writ in the second reading
_COMMON = 6     # a run found more often than this is a formula, not a place
_VOTES = 3      # runs that must agree where a writ begins
# The editors' mark that the roll's own words are as printed though wrong:
# "secundo die Marcii (sic)" between writs of 2 and 3 April.
SIC = re.compile(r"[\s,.]*[\(\[]\s*sic\s*[\)\]]", re.I)


def _days(iso: str) -> int:
    """A day number for distances only (proleptic; both ends alike)."""
    y, m, d = (int(x) for x in iso.split("-"))
    try:
        return datetime.date(y, m, d).toordinal()
    except ValueError:                 # 29 February a Julian leap year holds
        return datetime.date(y, m, 28).toordinal() + 1


def _neighbours(conn: sqlite3.Connection) -> dict:
    """{volume_id: (entry_orders, day numbers)} of the writs dated by their
    own clause: `inferred`, holding a date text."""
    out: dict = collections.defaultdict(lambda: ([], []))
    for vid, order, iso in conn.execute(
            "SELECT e.volume_id, e.entry_order, e.entry_date"
            "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
            " WHERE v.language = 'latin' AND e.entry_date IS NOT NULL"
            "   AND e.entry_date != '' AND e.date_confidence = 'inferred'"
            "   AND e.raw_date_text IS NOT NULL AND e.raw_date_text != ''"
            "   AND e.entry_order IS NOT NULL"
            " ORDER BY e.volume_id, e.entry_order"):
        orders, days = out[vid]
        orders.append(order)
        days.append(_days(iso))
    return out


# The running head the editors printed over each page, as the stored text
# keeps it where a page turned inside a writ: "19 HENRY III. 1234. [m. 26.]",
# "12 HENRY III. 13 1227." (the page number between), or the year of grace
# first, "1242. 27 HENRY III.": the roll's regnal year and the page's year.
# An independent review of the misread months (2026-11-30) found 10 of 247
# proposed dates a year or more out, each vouched for by neighbours carrying
# the same stale regnal year (a term recited in an earlier writ's body,
# "anno regni nostri decimo", carried on); the heads either side named the
# true year in all 10. 9 of the 10 Latin volumes the class touches keep such
# heads; the 1216-1225 Patent Rolls keep none.
HEAD_RE = re.compile(
    r"\b(?P<r1>\d{1,2})\s*HENR[YV]\s*I[IL1l|]{1,2}\b.{0,40}?\b(?P<y1>1[12]\d\d)\b"
    r"|\b(?P<y2>1[12]\d\d)\b\W{0,4}(?P<r2>\d{1,2})\s*HENR[YV]\s*I[IL1l|]{1,2}\b")


def heads_in(text: str) -> list[tuple[int, int]]:
    """(regnal year, year of grace) of every running head in `text`."""
    out = []
    for m in HEAD_RE.finditer(" ".join((text or "").split())):
        if m.group("r1"):
            out.append((int(m.group("r1")), int(m.group("y1"))))
        else:
            out.append((int(m.group("r2")), int(m.group("y2"))))
    return out


def _heads(conn: sqlite3.Connection) -> dict:
    """{volume_id: ([entry_order], [(regnal, year)])} of the running heads
    the Latin volumes' stored texts keep, in printed order."""
    out: dict = collections.defaultdict(lambda: ([], []))
    for vid, order, text in conn.execute(
            "SELECT e.volume_id, e.entry_order, e.entry_text"
            "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
            " WHERE v.language = 'latin' AND e.entry_order IS NOT NULL"
            "   AND e.entry_text LIKE '%HENR%'"
            " ORDER BY e.volume_id, e.entry_order"):
        for head in heads_in(text):
            out[vid][0].append(order)
            out[vid][1].append(head)
    return out


def heads_agree(heads: tuple, order: int, regnal: int, year: int) -> bool:
    """The nearest head at or before `order` (a head in the writ's own text
    counts as before) or the nearest after names `year`, and one of them
    names `regnal`. No head on either side: no witness, so False."""
    orders, got = heads
    i = bisect.bisect_right(orders, order)
    near = [got[i - 1]] if i else []
    if i < len(orders):
        near.append(got[i])
    return (any(y == year for _, y in near)
            and any(r == regnal for r, _ in near))


def either_side(near: tuple, order: int) -> tuple[int, int] | None:
    """The day numbers of the writs dated by their own clause just before
    and just after `order` in its volume; None unless there are both."""
    orders, days = near
    i = bisect.bisect_left(orders, order)
    j = i + 1 if i < len(orders) and orders[i] == order else i
    if i - 1 < 0 or j >= len(orders):
        return None
    return days[i - 1], days[j]


def fits(sides: tuple[int, int], day: int) -> bool:
    """Both neighbours lie within NEAR_DAYS of `day`, and `day` lies between
    them, give or take BETWEEN_SLACK days."""
    lo, hi = min(sides), max(sides)
    return (all(abs(d - day) <= NEAR_DAYS for d in sides)
            and lo - BETWEEN_SLACK <= day <= hi + BETWEEN_SLACK)


# The regnal year a clause states, in any of the forms its clerks wrote:
# "anno regni nostri ij", "anno regni domini regis primo", "anno etc. xj".
# `parse_latin.REGNAL_RE` reads the first two of its own three forms only, so
# a clause's "anno regni domini regis secundo" would otherwise go unasked.
_CLAUSE_ANNO = re.compile(
    r"\banno\s+(?:regni\s+(?:nostri|regis|domini\s+regis(?:\s+H\.?)?|ipsius"
    r"\s+domini\s+regis)\s+|etc\.?\s+)?([ivxlcdmj]+|[a-z]+)\b", re.I)


def clause_regnal(text: str) -> int | None:
    """The regnal year the writ's own clause states, or None: the first
    "anno ..." after the last witness clause opener that reads as a number
    (a numeral, or a word of `parse_latin.ORDINALS`). "anno eodem" and a
    bare "anno etc." state none."""
    openers = list(parse_latin.TESTE_RE.finditer(text))
    if not openers:
        return None
    for m in _CLAUSE_ANNO.finditer(text, openers[-1].end()):
        word = m.group(1).lower()
        got = parse_latin.ORDINALS.get(word) or parse_latin.roman(word)
        if got:
            return got
    return None


def _readings(text: str, got: dict, mis, reign: str, regnal: int) -> list:
    """The dates a clause can be read as: the parser's own, or, for a misread
    month the table names as one of two, one reading per month (the parser
    leaves those undated, having no neighbours to choose by)."""
    if mis is None or (len(mis.months) == 1 and got["entry_date"]):
        return [got] if got["entry_date"] else []
    # A form no table names, its month read in the book's other scan
    # (`twin_scan_month`): the parser read nothing, so the reading is built
    # here, as for a form naming two months. A one-month form the parser
    # could not date builds none either (`dated` gives the parser's answer).
    out = []
    for month in mis.months:
        year, iso = parse_latin.dated(reign, regnal, month,
                                      parse_latin.roman(mis.day))
        if iso:
            out.append(dict(got, entry_date=iso, year=year, month=month,
                            raw_date_text=" ".join(mis.printed.split()),
                            date_confidence="inferred"))
    return out


def judge(r, near: tuple, span, heads: tuple = ([], []),
          supplied=None) -> tuple[str, dict | None]:
    """-> (class, the parser's reading or None) for one undated Latin row.
    `supplied`: a reading of its clause no parser reader makes (a
    `parse_latin.Misread`, from `twin_scan_month`), asked only where none
    of them reads it, and judged by every guard after."""
    text = " ".join((r["entry_text"] or "").split())
    if parse_latin.DATE_RE.search(text):
        return NUMERAL, None
    word = parse_latin.clause_word_date(text)
    mis = None if word else parse_latin.clause_misread_date(text)
    num = (None if (word or mis)
           else parse_latin.clause_misread_numeral(text))
    if word is None and mis is None and num is None:
        if supplied is None:
            return NO_WORD, None
        mis = supplied
    got, _ = parse_latin.read_entry(text, r["reign"], r["regnal"])
    stated = clause_regnal(text)
    if got["regnal_year"] != r["regnal"] or stated not in (None, r["regnal"]):
        return OTHER_REGNAL, None
    readings = _readings(text, got, mis or num, r["reign"], r["regnal"])
    if not readings:
        return NO_DAY, None
    if span is not None:
        readings = [g for g in readings if span[0] <= g["year"] <= span[1]]
        if not readings:
            return OUTSIDE, None
    if SIC.match(text, word.end() if word else (mis or num).end):
        return EDITORS_SIC, None
    sides = either_side(near, r["entry_order"])
    if sides is None:
        return ALONE, None
    # Both neighbours within NEAR_DAYS name ONE year: no day lies within 45
    # days of a date and of that date moved a year. The first version asked
    # only the nearer neighbour, and an independent review found it vouched
    # for by a writ carrying the same stale regnal year (`-00511`).
    framed = [g for g in readings if fits(sides, _days(g["entry_date"]))]
    if not framed:
        return FAR, None
    # "Juhi" read as June and as July, both between the writs either side:
    # the neighbours cannot choose, and nothing else in the writ can
    if len(framed) > 1:
        return TWO_MONTHS, None
    # The neighbours can share a stale regnal year: the editors' heads are a
    # witness the carry never touched (an independent review, 2026-11-30)
    if not heads_agree(heads, r["entry_order"], r["regnal"],
                       framed[0]["year"]):
        return HEADS, None
    return (WRITTEN if word
            else TWIN_SCAN if supplied is not None and mis is supplied
            else MISREAD if mis else NUMERAL_MISREAD), framed[0]


def twin_scan_month(text: str, stream) -> tuple:
    """Slice 5 (GAP 1, run 52): the month a writ's own clause prints as a
    form no table names, read in the book's OTHER scan read again (its cached
    Tesseract reading, `page_stream`). -> (a `parse_latin.Misread` of the
    stored clause's day with the other scan's month, None) or (None, the
    refusal).

    The writ is placed where its own last clause opens (`own_opener`), by at
    least TWIN_SCAN_VOTES runs of four words agreeing on its first word, the
    other scan holding as many witness clauses before that opener as the
    stored writ holds before its last; the clause read there, to its end
    (`parse_latin._clause_end`), must print the SAME numeral day (by value:
    the other scan's Tesseract reading drops minims, `ij` for `iiij`, and a
    count the two disagree on is the scan's to settle, run 50) beside a
    month `MONTHS` reads, and the stored form must be nearest that month of
    all months (`twindate.nearest_months`; a form nearest two, `Juoii` June
    or July, is read as the one the other scan prints, and the writs either
    side must still frame it). Refused: a clause the editors mark cancelled
    or quote (`closerollsreign00britgoog-02051` is the editors' footnote
    "In MS. the words 'Teste rege apud Brist', xxx. die Junii,' are
    cancelled here", read on the other scan's leaf 383)."""
    from etl import twindate
    t = " ".join((text or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(t))
    if not openers:
        return None, TS_NO_DAY
    m = parse_latin.ANY_DAY_RE.search(t, openers[-1].end())
    if m is None or parse_latin.roman(m.group(1)) is None:
        return None, TS_NO_DAY
    word = m.group(2)
    if (word.lower() in parse_latin.MONTHS
            or word.lower() in parse_latin.MONTH_MISREADINGS):
        return None, TS_TABLED
    if (re.search(r"cancel", t[openers[-1].start():], re.I)
            or t[max(0, openers[-1].start() - 2):openers[-1].start()]
            .strip() in ("'", "‘", "“", '"')):
        return None, TS_CANCELLED
    if stream is None:
        return None, TS_UNSEEN
    clause, why = _other_clause(t, stream)
    if clause is None:
        return None, why
    dm = parse_latin.DATE_RE.search(clause)
    if dm is None:
        return None, TS_NO_DATE
    if parse_latin.roman(dm.group(1)) != parse_latin.roman(m.group(1)):
        return None, TS_OTHER_DAY
    month = parse_latin.MONTHS[dm.group(2).lower()]
    if month not in twindate.nearest_months(word)[1]:
        return None, TS_NOT_NEAREST
    return parse_latin.Misread(m.group(1), (month,), t[m.start():m.end(2)],
                               m.end(2)), None


def _other_clause(t: str, stream) -> tuple[str | None, str | None]:
    """(the clause the other scan prints where the writ's own last clause
    opens, None), or (None, TS_UNPLACED): placed by at least TWIN_SCAN_VOTES
    runs of four words agreeing on the writ's first word, at its own opener
    (`own_opener`), the other scan holding as many witness clauses before
    that opener as the stored writ holds before its last (run 52's V and K);
    read to its end (`parse_latin._clause_end`)."""
    got = _votes(t, stream)
    op = own_opener(stream, t)
    if got is None or op is None:
        return None, TS_UNPLACED
    best, hits = got
    lo = min(p for b, p in hits if abs(b - best) <= 40)
    if (sum(1 for b, _p in hits if b == best) < TWIN_SCAN_VOTES
            or _clauses(" ".join(stream[1][min(lo, op):op]))
            != _clauses(t) - 1):
        return None, TS_UNPLACED
    clause = " ".join(stream[1][op:op + 40])
    return clause[:parse_latin._clause_end(clause, 0)], None


def twin_scan_ut_supra(text: str, stream) -> str | None:
    """Slice 5, use 2 (GAP 1, run 53): None where the book's OTHER scan, read
    again (`page_stream`), prints "ut supra" in the first words of the
    clause at the writ's own opener and no day there, so that the writ's own
    last clause, "ut supra" misread one glyph a word
    (`twindate.ut_supra_misread`), is read as "ut supra"; else the refusal.

    Placed as use 1 places a writ (`_other_clause`). Calibrated by run 52
    over every writ read twice in the two pairs of scans (§18 of the
    twin-dates review): where a stored last clause is dated, the other scan
    read "ut supra" there 0 times of 752 (`closerollsreign00britgoog`) and
    0 of 685 (`patentrollsreig02lytegoog`), and 6 of 404 in the weak
    direction (`TWIN_SCAN_WEAK`, refused before this is asked); where it
    reads "ut supra", 1,242 of 1,257 and 657 of 690."""
    if stream is None:
        return TS_UNSEEN
    clause, why = _other_clause(" ".join((text or "").split()), stream)
    if clause is None:
        return why
    # ANY_DAY_RE: a numeral day beside any word, DATE_RE's matches and more
    if (not parse_latin.UT_SUPRA_RE.search(" ".join(clause.split()[:4]))
            or parse_latin.ANY_DAY_RE.search(clause)):
        return TS_NOT_UT_SUPRA
    return None


def after_ut_supra(text: str | None) -> str | None:
    """What a row holds after its own last clause's "ut supra" (read by
    `parse_latin.UT_SUPRA_RE`, or misread one glyph a word, as
    `twindate.ut_supra_misread` walks it), or None where its last clause
    reads neither."""
    from etl import twindate
    t = " ".join((text or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(t))
    if not openers:
        return None
    start = openers[-1].end()
    m = parse_latin.UT_SUPRA_RE.search(t, start)
    if m is not None:
        return t[m.end():]
    if twindate.ut_supra_misread(t) is None:
        return None
    words, first = 0, True
    for tok in re.finditer(r"\S+", t[start:]):
        word = re.sub(r"[^a-z]", "", tok.group(0).lower())
        if not word:
            continue
        if first and word == "rege":
            first = False
            continue
        first = False
        words += 1
        if words == 2:
            return t[start + tok.end():]
    return None


# What may follow a carry's "ut supra" in its stored row and leave the row
# one writ (use 2, run 53): the clause's own regnal year first ("anno
# eodem", "anno nono"), then only page furniture: a running head (a verso's
# "448 CLOSE ROLLS. 1237.", ROLLS as the scan misreads it, "E0LL8", "KOLLS";
# a recto's "19 HENRY III. 71 1235."), a page number or a year alone, a
# membrane note ("[m. 9]", its bracket lost at the row's end), an editors'
# footnote to its first stop ("• Sic in MS.", "*Corrected from '...'"). The
# clause's end is no help: `parse_latin._clause_end` ends a clause at a stop
# before a capital, so a page number after "supra." carries it to the row's
# end. Anything else is a second writ or its heading:
# `closerollsreign00britgoog-01642` holds its own clause, the page's head,
# "[m. 9]" and a second writ cut before its clause (run 52's reach).
# The tail holds no capital: where the clause's stop is lost, a capital is
# the next writ's heading ("anno eodem De hmiore de Waliwjeford.",
# `patentrollsreig00sirgoog-00907`, an independent review, run 55); of the
# 344 tails the Latin rows hold, only that one and an editors' "[unfinished]"
# hold one, both on rows dated already.
_CLAUSE_TAIL = re.compile(r"[\s,]*(?i:anno)\b[^.A-Z]{0,40}(?:\.|$)")
# An editors' footnote after its mark is English, the editors' language, and
# a writ is Latin: the footnote must hold one of these words, which no writ
# holds ("Sic in MS.", "Substituted for '...'", "Corrected from '...'", "This
# entry is cancelled", "The words between brackets are struck out", "altered
# from", "(cancelled)"). A mark the scan reads before the next writ's italic
# heading ("• De fustis datis.", "* Pro Waleramo Teutonico.", "* Eodem modo
# scribitur ...") is no footnote: an independent review (run 55) found 28 such
# rows over the Latin volumes passed as furniture, none among the writs
# use 2 proposes. Measured over the 74 pieces the old pattern took:
# every English one keeps a word below (`Correokd froui "...'` alone excepted,
# `closerollsofreig03grea-02539`, a volume use 2 never reads).
_APPARATUS = (r"\b(?:M[S8]|for|from|words?|entry|struck|altered"
              r"|\w*ancelled|substituted|corrected)\b")
# The heads and marks as the scan reads them, measured on the 19 rows the
# first patterns refused on use 2's path (run 53): "400 GLOBE ROLLS.",
# "d90 CLOSE BOLLS.", "21 HENKY III.", "19 HENRY m.", "ai HENRY m.", "21
# HENRY in.", "12S5", and a footnote's dagger read "t" or "f" ("* Slo in
# MS. t Omitted in MS."): a verso's head is two capitalised words of four to
# seven letters (no writ's words are), a recto's HEN- and its numeral.
_FURNITURE = re.compile(
    r"[\s.,:;—-]*(?:"
    r"(?:\S{1,4}\s+)?[A-Z][A-Z0-9]{3,6}\s+[A-Z][A-Z0-9]{3,6}\.?"
    r"(?:\s*1[12]\d\d\b[.,]?)?"
    r"|[\dIlai]{1,2}\s*HEN[A-Z]{2}\.?\s*(?:I[IL1l|]{1,2}|[mn]|i[nl])\.?"
    r"|\[\s*m\.?\s*\d*\s*d?\.?\s*\]?"
    r"|[*•†]\s*(?=[^*•†.]{0,100}" + _APPARATUS + r")"
    r"[^*•†.]{0,100}\.['’]?(?=\s|$)"
    # a mark before a head, a page number, a year or a stop: the mark
    # alone, the furniture after it read by the alternative that owns it
    r"|[*•†](?=\s*(?:[\d.]|[\dIlai]{1,2}\s*HEN"
    r"|(?:\S{1,4}\s+)?[A-Z][A-Z0-9]{3,6}\s+[A-Z][A-Z0-9]{3,6}))"
    r"|(?:\S\s*)?(?:Sic|Slo|Omitted|Substituted|Corrected|In MS)\b[^.]{0,100}"
    r"\.['’*]*(?=\s|$)"
    r"|\d[\dSOol]{0,4}\b[.,]?"
    r")")


def only_furniture(rest: str | None) -> bool:
    """Is what a row holds after its clause's "ut supra" (`after_ut_supra`)
    the clause's own regnal year and page furniture alone?"""
    if rest is None:
        return False
    m = _CLAUSE_TAIL.match(rest)
    if m:
        rest = rest[m.end():]
    while (m := _FURNITURE.match(rest)) is not None and m.end():
        rest = rest[m.end():]
    return re.search(r"[A-Za-z0-9]", rest) is None


def twin_scan_carry(conn: sqlite3.Connection, r, st: str, near: tuple,
                    heads: tuple, own, other, ident,
                    carries: dict | None = None,
                    parser_carries: frozenset | None = None,
                    deep: frozenset = frozenset(),
                    own_dated: frozenset = frozenset(),
                    other_for=None,
                    weak_between: bool = False) -> tuple | None:
    """Slice 5, use 2 (run 53; the default since run 60): -> (class, the
    carry or None), or None where the default carry is the row's to judge
    (its clause reads "ut supra" and its volume holds its own cached
    reading, or no other scan is known).

    A last clause "ut supra" misread one glyph a word is read as "ut supra"
    where the other scan prints it at the writ's opener
    (`twin_scan_ut_supra`); and a volume with no cache of its own
    (`closerollsreign00britgoog`) has what lies between the writ above and
    the carry read in the other scan (`nothing_between` over its stream),
    as `etl.twindate`'s slice 3 reads the twin's. Either way the row must
    hold nothing after its clause's "ut supra" but page furniture
    (`only_furniture`), and `carry_of` asks every guard of a carry."""
    from etl import twindate
    text = " ".join((r["entry_text"] or "").split())
    misread = twindate.ut_supra_misread(text)
    if misread is None and (own is not None or other is None
                            or not twindate.says_ut_supra(text)):
        return None
    if misread is not None:
        if r["volume_code"].split("/ia_", 1)[-1] in TWIN_SCAN_WEAK:
            return TS_WEAK, None
        why = twin_scan_ut_supra(text, other)
        if why is not None:
            return (TS_NO_OTHER if ident is None and why == TS_UNSEEN
                    else why), None
    if not only_furniture(after_ut_supra(text)):
        return TS_TWO_WRITS, None
    between = own if own is not None else other
    cls, got = carry_of(conn, r, st, near, heads, lambda _r: between,
                        carries=carries, misread=misread is not None,
                        parser_carries=parser_carries, deep=deep,
                        own_dated=own_dated,
                        other_for=other_for if own is not None else None,
                        weak_between=weak_between)
    if got is None:
        return cls, None
    got = dict(got, other_scan=ident,
               between_in=(got.get("between_in") if own is not None
                           else ident),
               misread=(twindate._misread_ut_supra(text)[1]
                        if misread is not None else None))
    return (TWIN_SCAN_CARRIED if misread is not None
            else TWIN_SCAN_BETWEEN), got


def twin_scans(conn: sqlite3.Connection) -> dict:
    """{Latin volume id: the cache name of the book's other scan}: the volume
    most of its writs read twice (`entry_rereadings`) are read in, where
    that is another volume."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table'"
                        " AND name = 'entry_rereadings'").fetchone():
        return {}
    latin = {vid: code for vid, code in conn.execute(
        "SELECT id, volume_code FROM volumes WHERE language = 'latin'")}
    codes = dict(conn.execute("SELECT id, volume_code FROM volumes"))
    pairs: dict = collections.defaultdict(collections.Counter)
    for a, b in conn.execute(
            "SELECT ea.volume_id, eb.volume_id FROM entry_rereadings r"
            "  JOIN entries ea ON ea.id = r.entry_id"
            "  JOIN entries eb ON eb.id = r.other_id"):
        if a != b:
            pairs[a][b] += 1
            pairs[b][a] += 1
    out = {}
    for vid in latin:
        if pairs.get(vid):
            other = pairs[vid].most_common(1)[0][0]
            ident = (codes.get(other) or "").split("/ia_", 1)[-1]
            out[vid] = CACHE_NAMES.get(ident, ident)
    return out


# A page the scan holds twice gives one writ two canonical rows, each carried
# its own regnal year: `patentrollsreig03lytegoog-00843` and `-00889` are one
# writ, which this pass first dated 1 September 1227 and 1228 (an independent
# review's finding). So rows of one volume opening with the same letters are
# read as one writ, and one this pass would date otherwise than another of
# them is refused.
TEXT_KEY_LETTERS = 100


def text_key(volume_id, text: str | None) -> tuple:
    letters = re.sub(r"[^a-z]", "", (text or "").lower())
    return (volume_id, letters[:TEXT_KEY_LETTERS])


def _dates_by_text(conn: sqlite3.Connection) -> dict:
    """{text_key: {entry_date}} over the dated rows of the Latin volumes."""
    out: dict = collections.defaultdict(set)
    for vid, text, iso in conn.execute(
            "SELECT e.volume_id, e.entry_text, e.entry_date FROM entries e"
            "  JOIN volumes v ON v.id = e.volume_id"
            " WHERE v.language = 'latin' AND e.entry_date IS NOT NULL"
            "   AND e.entry_date != ''"):
        out[text_key(vid, text)].add(iso)
    return out


def _twins(conn: sqlite3.Connection):
    """-> entry id -> (its coordinate, the dates its other readings hold).

    A writ read twice (`etl.identity`'s pairs, one coordinate) must not be
    given a date its other reading contradicts: an independent review found
    one Close Roll writ this pass would date 4 October 1233 whose other
    reading is dated 4 October 1237. A corpus without the table has none."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table'"
                        " AND name = 'entry_identity'").fetchone():
        return lambda entry_id: (None, [])

    def twin_of(entry_id):
        got = conn.execute("SELECT stable_id FROM entry_identity"
                           " WHERE entry_id = ?", (entry_id,)).fetchone()
        if got is None:
            return None, []
        others = [d for (d,) in conn.execute(
            "SELECT e.entry_date FROM entry_identity i"
            " JOIN entries e ON e.id = i.entry_id"
            " WHERE i.stable_id = ? AND i.entry_id != ?", (got[0], entry_id))]
        return got[0], others
    return twin_of


def _letters(text: str) -> list[str]:
    """A text's words as letters only, lower case, two or more: what two OCRs
    of one page share (figures and stops they read differently)."""
    out = []
    for w in (text or "").split():
        n = re.sub(r"[^a-z]", "", w.lower())
        if len(n) >= 2:
            out.append(n)
    return out


def page_stream(identifier: str, cache: str):
    """A volume's cached Tesseract reading, word by word in leaf order:
    (words, raw words, leaves, {run of _RUN words: [positions]}), or None
    where the cache holds no leaf of it. Reads; never writes or fetches."""
    from etl.aalt import ocr_tesseract
    pages = ocr_tesseract.cached_pages(identifier, cache)
    if not pages:
        return None
    return stream_of((leaf, [w for line in lines for _x, w, _c in line])
                     for lines, _, leaf in pages)


def stream_of(leaves_words) -> tuple:
    """The stream `page_stream` returns, from [(leaf, [raw word])]."""
    words, raws, leaves = [], [], []
    for leaf, ws in leaves_words:
        for w in ws:
            n = re.sub(r"[^a-z]", "", w.lower())
            if len(n) >= 2:
                words.append(n)
                raws.append(w)
                leaves.append(leaf)
    runs: dict = collections.defaultdict(list)
    for i in range(len(words) - _RUN + 1):
        runs[tuple(words[i:i + _RUN])].append(i)
    return words, raws, leaves, runs


def _votes(text: str, stream, after: int = 0) -> tuple[int, list] | None:
    """(where the runs of _RUN words a stored writ shares with the second
    reading agree its first word stands, every (estimate, position) hit), or
    None where fewer than _VOTES agree. A run the second reading holds
    before word `after` is not asked."""
    runs = stream[3]
    mine = _letters(text)
    votes: collections.Counter = collections.Counter()
    hits = []
    for o in range(len(mine) - _RUN + 1):
        at = runs.get(tuple(mine[o:o + _RUN]))
        if not at or len(at) > _COMMON:
            continue
        for p in at:
            if p < after:
                continue
            votes[p - o] += 1
            hits.append((p - o, p))
    if not votes:
        return None
    best, n = votes.most_common(1)[0]
    return (best, hits) if n >= _VOTES else None


def place(text: str, stream, after: int = 0) -> tuple[int, int] | None:
    """Where a stored writ stands in the second reading: (its first word, one
    past its last), by the runs of _RUN words the two share that agree on
    where it begins; None where fewer than _VOTES runs agree. A run the
    second reading holds before word `after` is not asked."""
    got = _votes(text, stream, after)
    if got is None:
        return None
    best, hits = got
    near = [p for b, p in hits if abs(b - best) <= 40]
    return min(near), max(near) + _RUN


# A placement resting on fewer non-overlapping agreeing runs than this is
# weak: three overlapping runs of _RUN words are one phrase of six words.
WEAK_RUNS = _VOTES


def independent_runs(text: str, stream) -> int:
    """How many of the runs agreeing where `place` puts a writ's start do
    not overlap one another; 0 where it places the writ nowhere.

    Run 64 (2026-12-09): `place` takes a start where `_VOTES` runs of
    `_RUN` words agree, and runs overlap, so three of them can be ONE
    phrase of six words. `patentrollsreig02lytegoog`'s cache holds the
    Internet Archive's outage page for 315 of its 768 leaves, and a writ
    whose page it lacks is "placed" on any page sharing a six-word formula
    (`-00231` at leaf 505). Over the nine cached Latin volumes a placement
    resting on one non-overlapping run lands more than 3 leaves from its
    neighbours' 439 times in 480 in that volume, against 1 to 18 of 20 to
    179 in the eight whose cache holds their pages."""
    got = _votes(text, stream)
    if got is None:
        return 0
    best, hits = got
    n, last = 0, None
    for p in sorted(p for b, p in hits if b == best):
        if last is None or p >= last + _RUN:
            n, last = n + 1, p
    return n


def placed_weakly(stream, above: str, below: str) -> bool:
    """Does a reading place the writ above or the writ below only by a
    phrase (fewer than WEAK_RUNS non-overlapping runs), or place the writ
    below and read no "ut supra" in its span? Either says the reading may
    lack the page or misread the formula, not where the writs stand."""
    if (independent_runs(above, stream) < WEAK_RUNS
            or independent_runs(below, stream) < WEAK_RUNS):
        return True
    b = place(below, stream)
    return (b is not None and _ut_supra_after(
        stream[1], b[0], b[1] + CARRY_GAP_WORDS) is None)


def _clauses(text: str) -> int:
    return len(parse_latin.TESTE_RE.findall(" ".join((text or "").split())))


def _openers(raws: list, lo: int, hi: int) -> list[int]:
    """The words of the second reading from `lo` to `hi` at which a witness
    clause opens, by `parse_latin.TESTE_RE` (the one definition)."""
    starts, at = [], 0
    for w in raws[lo:hi]:
        starts.append(at)
        at += len(w) + 1
    return [lo + bisect.bisect_right(starts, m.start()) - 1
            for m in parse_latin.TESTE_RE.finditer(" ".join(raws[lo:hi]))]


def nothing_between(stream, above: str, below: str) -> str | None:
    """None where the second reading holds the writ `above` and then the
    writ `below`, on one leaf or the next, with no witness clause between
    them or inside either beyond what their stored texts hold, and no more
    than CARRY_GAP_WORDS words between the end of the writ above's own
    clause and the writ below; else the refusal.

    The writ below is placed first as run 33 placed it, which finds its
    "ut supra" (`end`), and is judged as placed again from the words after
    the writ above's own clause opens (below). Run 34 asked both placements
    to hold; the first refused 4 right carries as "a clause between", read
    on their scans, and since run 36 (2026-12-01) the second alone is
    asked."""
    raws, leaves = stream[1], stream[2]
    a, b = place(above, stream), place(below, stream)
    if a is None or b is None or b[0] <= a[0]:
        return CARRY_UNPLACED
    # The writ below's own "ut supra" is made of runs too common to place
    # it, so its span can end before its clause, and a writ merged into the
    # stored row (its "Teste" misread by the Archive's text, read by
    # Tesseract) would fill the slot the clause leaves (an independent
    # review, 2026-11-30). So every clause is counted through the writ
    # below's own "ut supra", found in the second reading.
    end = _ut_supra_after(raws, b[0], b[1] + CARRY_GAP_WORDS)
    if end is None:
        return CARRY_UNPLACED
    # And its span can START inside the writ above, through a run the two
    # share: closerollsofreig03grea-02594 was placed 4 words into -02593 by
    # "quod habere faciat Herefordensi episcopo" (the run 33 review,
    # 2026-11-30). The writ above's clause is then counted as the writ
    # below's, and the gap measured from the wrong word; where the span also
    # reaches the writ below's own clause it holds two, and a right carry is
    # refused (4 of the 10 refused so on the served corpus). So the writ
    # below is placed again from the words after the writ above's own clause
    # opens, and every count runs from that opener (`own_opener`).
    own = own_opener(stream, above)
    if own is None:
        return CARRY_UNPLACED
    k = _clauses(below)
    b = place(below, stream, after=own + 1)
    if (b is None
            or _ut_supra_after(raws, b[0], b[1] + CARRY_GAP_WORDS) != end
            or leaves[b[0]] - leaves[min(own, len(leaves) - 1)] not in (0, 1)):
        return CARRY_UNPLACED
    if (_clauses(" ".join(raws[min(a[0], own):own])) > _clauses(above) - 1
            or _clauses(" ".join(raws[own + 1:b[0]])) > 0
            or _clauses(" ".join(raws[b[0]:b[1]])) > k
            or b[0] - own - clause_words(above) > CARRY_GAP_WORDS):
        return CARRY_BETWEEN
    if _clauses(" ".join(raws[own + 1:end])) > k:
        return CARRY_BETWEEN
    return None


def between_in_either(own, other, above: str, below: str,
                      weak: bool = False) -> tuple[str | None, bool]:
    """(`nothing_between`'s refusal or None, whether the book's other scan
    answered): the row's own reading first; the other scan's reading
    (`other`, a stream; None asks none) only where the own reading places
    the writ above or the writ below nowhere, as a page its cache holds no
    words of does. A placement out of order or leaves apart is the own
    reading's word, and stands.

    Run 63 (2026-12-09): `patentrollsreig02lytegoog`'s cache holds words on
    439 of its 768 leaves, so 23 of its "ut proximo supra" writs were
    refused as CARRY_UNPLACED that `patentrollsreig00sirgoog`'s reading of
    the same print (752 leaves) places, 5 of 5 sampled on its leaves.

    `weak` (run 64; False, the default, asks as above): the other scan is
    also asked where the own reading refuses the pair as placed nowhere
    having placed a writ only by a phrase, or read no "ut supra" in the
    writ below's span (`placed_weakly`). A weak placement says the page may
    be missing, not where the writ is; a refusal the own reading places
    strongly stands. The other scan's verdict is taken however it places
    the pair, weakly too: run 65's review found 2 of the 13 writs this
    wrote resting on a weak placement in `patentrollsreig00sirgoog`, both
    read right on its leaves."""
    refused = nothing_between(own, above, below)
    if refused != CARRY_UNPLACED or other is None:
        return refused, False
    nowhere = place(above, own) is None or place(below, own) is None
    if not nowhere and not (weak and placed_weakly(own, above, below)):
        return refused, False
    return nothing_between(other, above, below), True


def dated_by_its_last_clause(text: str | None, raw: str | None) -> bool:
    """Do a writ's stored date words stand in its own last witness clause
    (after its last `parse_latin.TESTE_RE` opener)? True where it stores
    none (a carry, whose date is its chain's): only a writ dated by date
    words is asked.

    Run 63 (2026-12-09): `parse_latin.read_entry` dates a row by
    `DATE_RE`'s FIRST match, so a row holding two writs stores its first
    writ's date (run 61's 157). The writ below copies the writ directly
    above it in print, its LAST: `patentrollsreig02lytegoog-01711` opens
    with "apud Norwicum, xxiij die Septembris, anno regni nostri vj" (the
    end of a writ above it) and is stored 23 September 1222, while its own
    writ's clause, "Teste H. de Burgo etc. apud Westmonasterium, xxiij die
    Aprilis", runs on into `-01712`, which would have carried September."""
    words = " ".join((raw or "").split())
    if not words:
        return True
    t = " ".join((text or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(t))
    # words, not letters: "vij die Februarii" stands inside "xvij die
    # Februarii" (11 dated Latin rows on the served corpus of 9 December
    # 2026 passed so only, an independent review's finding)
    return bool(openers) and re.search(
        r"(?<![A-Za-z\]])" + re.escape(words),
        t[openers[-1].start():]) is not None


def last_clause_refusal(text: str | None, raw: str | None,
                        root: bool = False) -> str | None:
    """Run 66: None where `dated_by_its_last_clause` holds of a writ (the
    writ directly above a carry, or with `root` the writ dated by its own
    clause its chain goes back to); else the refusal, named by why.

    The guard refuses more than its reason (run 63's review). Over the
    dated Latin rows of the served corpus of 10 December 2026 holding date
    words (20,468): 8,282 hold no `TESTE_RE` opener, all in the Record
    Commission's editions, whose clause prints "T." (CARRY_ABOVE_UNREAD);
    560 read "ut supra" in their own last clause, plainly or misread one
    glyph a word (CARRY_ABOVE_ITS_OWN), 414 of them opening with the writ
    above's clause cut into their row, whose date that "ut supra" copies,
    143 a merged row's earlier writ, 3 the clause before their last; the
    rest, 1,046, an earlier writ's date (CARRY_ABOVE_FIRST). Every name
    refuses: they say why, and move no cell."""
    if dated_by_its_last_clause(text, raw):
        return None
    from etl import twindate
    t = " ".join((text or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(t))
    if not openers:
        return CARRY_ROOT_UNREAD if root else CARRY_ABOVE_UNREAD
    if (CARRY_UT_SUPRA_RE.search(t, openers[-1].end()) is not None
            or twindate.ut_supra_misread(t) is not None):
        return CARRY_ROOT_ITS_OWN if root else CARRY_ABOVE_ITS_OWN
    return CARRY_ROOT_FIRST if root else CARRY_ABOVE_FIRST


def own_opener(stream, above: str) -> int | None:
    """The word of the second reading at which the writ above's own (last)
    witness clause opens: the opener nearest where its stored text puts it
    (where the runs agree its first word stands, and as many words on as its
    stored text holds before that clause), within CARRY_SLACK words; where
    the second reading misread the opener, that place itself.

    Not counted: counted back from the writ below's "ut supra", the opener
    before the writ below's own is a lost writ's where one lies between;
    counted forward from the writ above's first placed word, it is the writ
    below's own where the writ above holds only a clause whose formula is
    too common to place (closerollsofreig06grea-01777). By place, over the
    164 carries (the 160 written and the 4 the first placement refused) the
    right opener stood within 2 words of it for 163, and 4 for one writ of
    269 words (run 34, after an independent review found both faults of the
    counts, 2026-11-30)."""
    got = _votes(above, stream)
    if got is None:
        return None
    text = " ".join((above or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(text))
    if not openers:
        return None
    expect = got[0] + len(_letters(text[:openers[-1].start()]))
    near = _openers(stream[1], max(expect - CARRY_SLACK, 0),
                    expect + CARRY_SLACK + 1)
    return min(near, key=lambda o: (abs(o - expect), o)) if near else expect


def clause_words(text: str) -> int:
    """How many words (as `_letters` counts them) a stored writ holds from
    its own last witness clause's opening to its end: the words the second
    reading should hold between that opening and the writ after it."""
    openers = list(parse_latin.TESTE_RE.finditer(" ".join(
        (text or "").split())))
    if not openers:
        return 0
    return len(_letters(" ".join((text or "").split())[openers[-1].start():]))


def _ut_supra_after(raws: list, lo: int, hi: int) -> int | None:
    """One past the first "ut supra" (or "ut proximo supra",
    `CARRY_UT_SUPRA_RE`) the second reading holds from word `lo` to `hi`, or
    None."""
    word = lambda w: re.sub(r"[^a-z]", "", w.lower())
    for i in range(max(lo, 1), min(hi, len(raws))):
        if word(raws[i]) != "supra":
            continue
        if (word(raws[i - 1]) == "ut" or i >= 2 and word(raws[i - 2]) == "ut"
                and word(raws[i - 1]).startswith("prox")):
            return i + 1
    return None


def dated_by_ledgers(paths=None) -> frozenset:
    """Every slug a later pass's day ledger dated (an `entry_date` row of
    latin_word_days.csv or twin_dates.csv, at any status): a writ dated so
    is no carry the parser wrote at ingest, whatever its text says."""
    from etl import twindate
    out = set()
    for path in (paths or (LEDGER, twindate.LEDGER)):
        out.update(r["slug"] for r in refile.read_day_ledger(path)
                   if r["column"] == "entry_date")
    return frozenset(out)


# How a carry this pass wrote below the parser's carries (run 56,
# CARRIED_BELOW_THE_PARSERS) names its chain in its ledger row. Read back by
# the carry gate and `carry_levels`, which walk the corpus again from the
# writ above it (`parser_links`) and ask the walk to end where the row says.
_PARSER_WHY = re.compile(
    r"its clause reads 'Teste ut (?:prox\w+ )?supra'; the writ directly"
    r" above it, \S+,"
    r" is dated \S+ as a carry the parser wrote at ingest, one of (\d+) such"
    r" above it going back to (\S+), which is dated by its own clause")


def parser_named(why: str) -> tuple[int, str] | None:
    """(the parser's carries it stands below, the writ dated by its own
    clause they go back to) as a carry's ledger row names them, where its
    writ above is a carry the parser wrote at ingest; None for any other
    row."""
    m = _PARSER_WHY.match(why or "")
    return (int(m.group(1)), m.group(2)) if m else None


_LINK = ("SELECT slug, volume_id, entry_order, entry_date, raw_date_text,"
         " date_confidence FROM entries")


def parser_links(conn: sqlite3.Connection, slug: str) -> tuple:
    """Walk up from `slug`'s row by `entry_order` in its volume through the
    rows dated with no date text, the carries the parser wrote at ingest,
    to the first that holds a date text, as `parser_chain` walks them.

    -> (links, root, stop), each a (slug, entry_date, date_confidence):
    `links` from `slug`'s own row up, `root` the row holding a date text
    or None, and `stop`, where no root is reached, the undated row the walk
    met (None at the volume's head, or for a slug this corpus does not hold
    exactly once)."""
    got = conn.execute(_LINK + " WHERE slug = ?", (slug,)).fetchall()
    if len(got) != 1:
        return [], None, None
    a, links = tuple(got[0]), []
    while True:
        s, vol, order, date, text, conf = a
        if not date:
            return links, None, (s, date, conf)
        if (text or "").strip():
            return links, (s, date, conf), None
        links.append((s, date, conf))
        got = conn.execute(_LINK + " WHERE volume_id = ? AND entry_order = ?",
                           (vol, order - 1)).fetchall() if order else []
        if len(got) != 1:
            return links, None, None
        a = tuple(got[0])


def whose_carry(slug: str, own_dated) -> str:
    """The refusal of a row whose writ directly above, `slug`, a later
    pass's ledger dated with no date text of its own, where no walk takes
    it (run 62, run 60's review): CARRY_NOT_WALKED where this pass's own
    ledger dated it (`own_dated`), else CARRY_LATER. No walk through the
    parser's carries starts at such a writ, so it is no PC_ refusal."""
    return CARRY_NOT_WALKED if slug in own_dated else CARRY_LATER


def parser_chain(conn: sqlite3.Connection, r, st: str, p,
                 later: frozenset) -> tuple[str | None, list]:
    """Run 56 (the default survey's since run 60): (refusal or None, the
    chain) where the writ directly above `r`, `p`, is dated with no date
    text and no later pass's ledger dated it (`carry_of` names such a writ
    by `whose_carry` before asking): walk up `r`'s volume by `entry_order`
    from `p` through the carries the parser wrote at ingest to the first
    writ dated by its own clause (the root), as
    `etl.twindate.chain_judge` walks the canonical chain. Every link must
    hold the root's date, year and month as `inferred`, read "ut supra" in
    its own last clause (`twindate.says_ut_supra`, as `carry_of` asks it of
    the row), state the row's regnal year, and be dated by no later pass's
    ledger (`later`); the root must be `inferred` and state the row's
    regnal year. Depth is the
    parser's: the row stands `len(links) + 1` writs below the root, and the
    parser carries a date as `inferred` no further than
    `parse_latin.MAX_INHERIT_DEPTH`. -> the chain, `p` first and the root
    last; `carry_of` asks the second reading of every pair of it."""
    from etl import twindate
    links, order = [], r["entry_order"] - 1
    a = p
    while True:
        if not a["entry_date"]:
            return PC_NO_ROOT, []
        if (a["raw_date_text"] or "").strip():
            root = a
            break
        if a["slug"] in later:
            return PC_NOT_PARSERS, []
        if not twindate.says_ut_supra(a["entry_text"]):
            return PC_NOT_UT_SUPRA, []
        links.append(a)
        if len(links) + 1 > parse_latin.MAX_INHERIT_DEPTH:
            return PC_DEEP, []
        order -= 1
        a = conn.execute(
            "SELECT e.slug, e.entry_text, e.entry_date, e.year, e.month,"
            f"      e.raw_date_text, e.date_confidence, {st} AS regnal"
            "  FROM entries e WHERE e.volume_id = ? AND e.entry_order = ?",
            (r["volume_id"], order)).fetchone()
        if a is None:
            return PC_NO_ROOT, []
    for w in links + [root]:
        if w["date_confidence"] != "inferred":
            return PC_UNSURE, []
        if w["regnal"] != r["regnal"]:
            return PC_REGNAL, []
    for w in links:
        if (w["entry_date"], w["year"], w["month"]) != (
                root["entry_date"], root["year"], root["month"]):
            return PC_OTHER, []
    return None, links + [root]


def carry_of(conn: sqlite3.Connection, r, st: str, near: tuple, heads: tuple,
             stream_for,
             carries: dict | None = None,
             misread: bool = False,
             parser_carries: frozenset | None = None,
             deep: frozenset = frozenset(),
             own_dated: frozenset = frozenset(),
             other_for=None,
             weak_between: bool = False
             ) -> tuple[str, dict | None]:
    """-> (class, the date to carry or None) for an undated Latin row whose
    own clause dates nothing: a carry where it reads "ut supra" below a writ
    dated by its own clause, and every guard holds.

    `carries` ({carry: its writ above}, `carries_below`) lets the writ above
    be a carry this pass wrote, back by an unbroken chain to a writ dated
    by its own clause (depth two, or deeper to `DEPTH`); every other guard
    is asked as of a writ dated by its own clause. Since run 58 that chain
    may pass through carries the parser wrote at ingest
    (`carry_levels`, CARRIED_BELOW_A_PARSERS_CHAIN). `misread` (use 2,
    `twin_scan_carry` alone): a last clause "ut supra" misread one glyph a
    word (`twindate.ut_supra_misread`) reads as "ut supra", the other scan
    having printed it there. `parser_carries` (run 56; the default
    survey's since run 60; a set of slugs a later pass's ledger dated,
    `dated_by_ledgers`): where the writ above is no carry the walk takes,
    and no ledger of those dated it, its chain of the parser's own carries
    is walked to a writ dated by its own clause (`parser_chain`), and the
    second reading must hold every pair of it in order with nothing
    between; None, this function's default, refuses such a writ above.
    `deep` (run 58): the carries this pass wrote whose chain holds and that
    already stand `parse_latin.MAX_INHERIT_DEPTH` writs below its root
    (`too_deep_to_carry`): a row below one is named CARRY_DEEP, where it had
    been read as standing on the parser's carries and named PC_NOT_PARSERS.
    `own_dated` (run 62): the slugs this pass's own ledger dated; a writ
    above that a later pass's ledger dated and no walk takes is named by
    whose ledger it is (`whose_carry`), where it had been named
    PC_NOT_PARSERS too. `other_for(row)` (run 63; None, the default, asks
    no other scan): (the cache name of the book's other scan, its reading),
    asked only where the row's own reading places a writ of a pair nowhere
    (`between_in_either`); with `weak_between` (run 64; the survey's
    default since run 65) also where it places one only by a phrase or
    reads no "ut supra" there. The writ directly above, and since run 66
    the root of its chain, must print its stored date words in its own
    last witness clause (`last_clause_refusal`)."""
    from etl import twindate
    text = " ".join((r["entry_text"] or "").split())
    openers = list(parse_latin.TESTE_RE.finditer(text))
    said = (CARRY_UT_SUPRA_RE.search(text, openers[-1].end())
            if openers else None)
    if not openers or not (
            said or misread and twindate.ut_supra_misread(text) is not None):
        return NO_WORD, None
    p = conn.execute(
        "SELECT e.slug, e.entry_text, e.entry_date, e.year, e.month,"
        f"      e.raw_date_text, e.date_confidence, {st} AS regnal"
        "  FROM entries e WHERE e.volume_id = ? AND e.entry_order = ?",
        (r["volume_id"], r["entry_order"] - 1)).fetchone()
    if p is None or not p["entry_date"] or p["date_confidence"] != "inferred":
        if (parser_carries is not None and p is not None and p["entry_date"]
                and not (p["raw_date_text"] or "").strip()
                and p["slug"] not in (carries or {})):
            # a carry no walk takes, not inferred: name whose, and why
            if p["slug"] in parser_carries:
                return whose_carry(p["slug"], own_dated), None
            why, _ = parser_chain(conn, r, st, p, parser_carries)
            return why or PC_UNSURE, None
        return CARRY_ABOVE, None
    via = None
    chain: list = []
    if not (p["raw_date_text"] or "").strip():
        via = (carries or {}).get(p["slug"])
        if via is None:
            if parser_carries is None:
                return CARRY_ABOVE, None
            if p["slug"] in deep:
                return CARRY_DEEP, None
            if p["slug"] in parser_carries:
                return whose_carry(p["slug"], own_dated), None
            why, chain = parser_chain(conn, r, st, p, parser_carries)
            if why:
                return why, None
    if (p["regnal"] != r["regnal"]
            or clause_regnal(text) not in (None, r["regnal"])):
        return CARRY_REGNAL, None
    sides = either_side(near, r["entry_order"])
    if sides is None:
        return ALONE, None
    if not fits(sides, _days(p["entry_date"])):
        return FAR, None
    if not heads_agree(heads, r["entry_order"], r["regnal"], p["year"]):
        return HEADS, None
    stream = stream_for(r)
    if stream is None:
        return CARRY_UNSEEN, None
    ident, other = other_for(r) if other_for is not None else (None, None)
    refused, in_other = between_in_either(stream, other, p["entry_text"],
                                          r["entry_text"], weak=weak_between)
    if refused:
        return refused, None
    chain_other = False
    for lower, upper in zip(chain, chain[1:]):
        refused, also = between_in_either(stream, other, upper["entry_text"],
                                          lower["entry_text"],
                                          weak=weak_between)
        if refused:
            return PC_BETWEEN + refused, None
        chain_other = chain_other or also
    why = last_clause_refusal(p["entry_text"], p["raw_date_text"])
    if why:
        return why, None
    # the writ dated by its own clause the writ above's chain goes back to,
    # and the carries the parser wrote at ingest it passes on the way
    root, through, mine = (chain_top(conn, carries or {}, p["slug"])
                           if via is not None else (None, 0, 0))
    # run 66: the guard asked of that root too, whose stored date every
    # carry of the chain copies (a parser chain's root is its last writ)
    top = (chain[-1] if chain else
           conn.execute("SELECT entry_text, raw_date_text FROM entries"
                        " WHERE slug = ?", (root,)).fetchone()
           if root is not None else None)
    if top is not None:
        why = last_clause_refusal(top["entry_text"], top["raw_date_text"],
                                  root=True)
        if why:
            return why, None
    cls = (CARRIED_BELOW_THE_PARSERS if chain else
           CARRIED if via is None else
           CARRIED_BELOW_A_PARSERS_CHAIN if through else
           CARRIED_BELOW_A_CHAIN if via in (carries or {}) else
           CARRIED_BELOW_A_CARRY)
    got = {
        "entry_date": p["entry_date"], "year": p["year"], "month": p["month"],
        "raw_date_text": r["raw_date_text"], "above": p["slug"], "via": via,
        "formula": (" ".join(said.group(0).lower().split()) if said
                    else "ut supra")}
    if in_other:
        if (place(p["entry_text"], stream) is None
                or place(r["entry_text"], stream) is None):
            got.update(between_in=ident, own_unplaced=True)
        else:   # asked only under `weak_between`: placed, but weakly
            got.update(between_in=ident, own_weak=True)
    if chain_other:
        got["chain_between_in"] = ident
    if chain:
        got["parser_chain"] = [w["slug"] for w in chain]
    if through:
        got.update(parser_root=root, parser_links=through,
                   depth=mine + through + 1)
    return cls, got


def survey(conn: sqlite3.Connection, printed: dict | None = None,
           cache: str | None = CACHE, carries: dict | None = None,
           ledger: str | None = None, twin_scan: bool = True,
           other_scan_for=None, later_dated=None,
           deep: frozenset | None = None, own_dated=None,
           other_between: bool = True,
           weak_between: bool = True) -> dict:
    """Every undated Latin row with no date text and a stated regnal year.

    -> {"seen", "classes": Counter, "cells", "slugs", "far", "left"}:
    `left` is {slug: class} for every row read with a word day and not
    written. `carries` (`carries_below`) lets a writ below a carry this pass
    wrote be dated as it (to `DEPTH`); None, the default, reads them from
    `ledger` (the pass's own ledger by default, none if it does not exist),
    and `{}` asks a writ above dated by its own clause only (under the
    default `twin_scan`, a carry the parser wrote is still walked to its
    root). `deep`
    (`too_deep_to_carry`) names the carries at the parser's own depth, read
    from the same ledger where `carries` is None, else none unless given.
    `twin_scan` (slice 5, the default since run 60; False is the report
    `--without-twin-scan`): a row no reader and no
    carry dates, whose clause prints a numeral day beside a month form no
    table names, read again in the book's other scan (`twin_scan_month`).
    `other_scan_for(row)` hands over (the other scan's cache name, its
    reading) in tests; outside them it is read from the cache. Under
    `twin_scan` a writ above may also be a carry the parser wrote at ingest
    (`parser_chain`, run 56); `later_dated` names the slugs a later pass's
    ledger dated, which are no such carry (`dated_by_ledgers` of this
    pass's ledger and etl.twindate's by default), and `own_dated` those
    this pass's own ledger dated (`dated_by_ledgers` of it by default), by
    which a writ above that no walk takes is named (`whose_carry`, run
    62). `other_between` (run 63, under `twin_scan`; the default since
    run 63, False the report `--without-other-scan-between`): where a
    carry's own reading
    places it or the writ above nowhere, the between test is asked of
    the book's other scan (`between_in_either`). `weak_between` (run 64;
    the default since run 65, False the report `--without-weak-between`):
    also where it places one only by a phrase or reads no "ut supra" in the
    writ below's span (`placed_weakly`)."""
    if carries is None:
        path = ledger or LEDGER
        levels = carry_levels(conn, path) if os.path.exists(path) else {}
        carries = below_at(levels, DEPTH)
        if deep is None:
            deep = too_deep_to_carry(levels)
    deep = frozenset(deep or ())
    if printed is None:
        printed = spans_by_volume_code(
            [c for (c,) in conn.execute("SELECT volume_code FROM volumes")])
    near_by_volume = _neighbours(conn)
    heads_by_volume = _heads(conn)
    twin_of = _twins(conn)
    st = stated_regnal_sql(conn, "e")
    streams: dict = {}

    def stream_for(r):
        """The volume's second reading, read once; None with no cache."""
        if r["volume_id"] not in streams:
            ident = r["volume_code"].split("/ia_", 1)[-1]
            streams[r["volume_id"]] = (
                page_stream(CACHE_NAMES.get(ident, ident), cache)
                if cache else None)
        return streams[r["volume_id"]]
    other_scans = (twin_scans(conn) if twin_scan and other_scan_for is None
                   else {})
    other_streams: dict = {}

    def other_scan(r):
        """The cache name of the book's other scan and its reading, read
        once; (None, None) where none is known."""
        if other_scan_for is not None:
            return other_scan_for(r)
        ident = other_scans.get(r["volume_id"])
        if ident is None:
            return None, None
        if ident not in other_streams:
            other_streams[ident] = page_stream(ident, cache) if cache else None
        return ident, other_streams[ident]
    # run 63: the between test asked of the other scan where a carry's own
    # reading places a writ nowhere (`between_in_either`), by default
    other_for = other_scan if twin_scan and other_between else None
    # run 56: with the twin scan (the default since run 60) a writ above may
    # be a carry the parser wrote at ingest (`parser_chain`); None, the
    # report --without-twin-scan, keeps the plain refusal
    own: frozenset = frozenset()
    if not twin_scan:
        later = None
    else:
        from etl import twindate
        if later_dated is not None:
            later = frozenset(later_dated)
        else:
            # the pass's own tracked ledger too: a --ledger naming none of
            # this pass's carries must not walk them as the parser's (run
            # 60's review; adding slugs only refuses)
            later = dated_by_ledgers(tuple(dict.fromkeys(
                (ledger or LEDGER, LEDGER, twindate.LEDGER))))
        # run 62: which of them this pass's own ledger dated; it only names
        # a refusal (`whose_carry`), and moves no cell
        own = (frozenset(own_dated) if own_dated is not None else
               dated_by_ledgers(tuple(dict.fromkeys((ledger or LEDGER,
                                                     LEDGER)))))
    unseen: list[str] = []
    classes: collections.Counter = collections.Counter()
    cells: list[dict] = []
    slugs: list[str] = []
    far: list[tuple] = []
    chosen: list[tuple] = []
    left: dict = {}
    seen = 0
    for r in conn.execute(
            "SELECT e.id, e.slug, e.entry_text, e.entry_date, e.year,"
            "       e.month, e.raw_date_text, e.date_confidence,"
            f"      e.entry_order, e.volume_id, {st} AS regnal,"
            "       m.short_code AS reign, v.volume_code, v.title"
            "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
            "  JOIN monarchs m ON m.id = e.monarch_id"
            " WHERE v.language = 'latin'"
            "   AND (e.entry_date IS NULL OR e.entry_date = '')"
            "   AND (e.raw_date_text IS NULL OR trim(e.raw_date_text) = '')"
            f"  AND {st} IS NOT NULL AND e.entry_order IS NOT NULL"
            " ORDER BY e.id"):
        seen += 1
        span = printed.get(r["volume_code"]) or title_years(r["title"])
        near = near_by_volume.get(r["volume_id"], ([], []))
        heads = heads_by_volume.get(r["volume_id"], ([], []))
        cls, got = judge(r, near, span, heads)
        # The other scan is a reader of the writ's own clause, so it is asked
        # with the readers, before the carry: a clause printing its own day
        # ("xxiiij die Jiinii, anno ut supra", the year as above) is no carry
        # of the writ above's day. Its refusal is named only where the carry
        # reads nothing either.
        twin_why = None
        if cls == NO_WORD and twin_scan:
            ident, other = other_scan(r)
            supplied, twin_why = twin_scan_month(r["entry_text"], other)
            if ident is None and twin_why == TS_UNSEEN:
                twin_why = TS_NO_OTHER
            if supplied is not None:
                cls, got = judge(r, near, span, heads, supplied=supplied)
                if got is not None:
                    got = dict(got, other_scan=ident)
        if cls == NO_WORD:
            # use 2 (run 53): a misread "ut supra", or the writ above read in
            # the other scan where the volume has no cache of its own
            done = None
            if twin_scan:
                ident, other = other_scan(r)
                done = twin_scan_carry(conn, r, st, near, heads,
                                       stream_for(r), other, ident,
                                       carries=carries,
                                       parser_carries=later, deep=deep,
                                       own_dated=own, other_for=other_for,
                                       weak_between=weak_between)
            cls, got = (done if done is not None else
                        carry_of(conn, r, st, near, heads, stream_for,
                                 carries=carries, parser_carries=later,
                                 deep=deep, own_dated=own,
                                 other_for=other_for,
                                 weak_between=weak_between))
            if cls == NO_WORD and twin_why not in (None, TS_NO_DAY):
                cls = twin_why
        # not judged for want of a page: a carry whose own page no cache
        # holds, or (with the twin scan, the default) a row whose other
        # scan is known and not cached here. Both are counted, so the date
        # gate says how much it could not see, and both are kept: a run
        # without the cache must withdraw nothing it wrote (an independent
        # review, run 55).
        if cls in (CARRY_UNSEEN, TS_UNSEEN):
            unseen.append(r["slug"])
        stable, others = twin_of(r["id"])
        if got is not None and any(d and d != got["entry_date"]
                                   for d in others):
            cls, got = TWIN_DIFFERS, None
        classes[cls] += 1
        if cls == FAR:
            far.append((r["slug"], r["regnal"]))
        if got is None:
            if cls not in (NO_WORD, NUMERAL, CARRY_ABOVE):
                left[r["slug"]] = cls
            continue
        chosen.append((r, got, stable, cls))
    # two readings of one writ this pass would date differently: neither
    by_stable = collections.defaultdict(set)
    by_text = _dates_by_text(conn)
    for r, got, stable, cls in chosen:
        if stable:
            by_stable[stable].add(got["entry_date"])
        by_text[text_key(r["volume_id"], r["entry_text"])].add(
            got["entry_date"])
    for r, got, stable, cls in chosen:
        key = text_key(r["volume_id"], r["entry_text"])
        if ((stable and len(by_stable[stable]) > 1)
                or len(key[1]) >= TEXT_KEY_LETTERS and len(by_text[key]) > 1):
            classes[cls] -= 1
            classes[TWIN_DIFFERS] += 1
            left[r["slug"]] = TWIN_DIFFERS
            continue
        slugs.append(r["slug"])
        why = (f"its clause reads {got['raw_date_text']!r}; in"
               f" {r['regnal']} {r['reign']} that is {got['entry_date']},"
               " a day the parser's numeral pattern could not read"
               if cls == WRITTEN else
               f"its clause reads {got['raw_date_text']!r}, its month"
               " misread by the scan (a form parse_latin.MONTH_MISREADINGS"
               f" names); in {r['regnal']} {r['reign']} that is"
               f" {got['entry_date']}, between writs either side dated by"
               " their own clauses"
               if cls == MISREAD else
               f"its clause reads {got['raw_date_text']!r}, its day's numeral"
               " misread by the scan (a form parse_latin.NUMERAL_MISREADINGS"
               f" names); in {r['regnal']} {r['reign']} that is"
               f" {got['entry_date']}, between writs either side dated by"
               " their own clauses"
               if cls == NUMERAL_MISREAD else
               f"its clause reads {got['raw_date_text']!r}, its month a form"
               " no table names; the book's other scan, read again"
               f" ({got.get('other_scan')}), prints the same day beside"
               f" {_MONTH_NAMES[got['month']]}, the month the form is nearest"
               f" to; in {r['regnal']} {r['reign']} that is"
               f" {got['entry_date']}, between writs either side dated by"
               " their own clauses"
               if cls == TWIN_SCAN else
               f"its clause reads 'Teste {got.get('formula', 'ut supra')}';"
               f" the writ directly above it, {got['above']}, is dated"
               f" {got['entry_date']}"
               + (" as a carry the parser wrote at ingest, one of"
                  f" {len(got['parser_chain']) - 1} such above it going back"
                  f" to {got['parser_chain'][-1]}, which is dated by its own"
                  " clause, the row standing"
                  f" {len(got['parser_chain'])} writs below it"
                  if got.get("parser_chain") else
                  " by its own clause" if got["via"] is None else
                  # run 58: the writ above's chain passes the parser's
                  # carries; worded so `parser_named` never reads it
                  f" as a carry of {got['via']}, itself a carry the parser"
                  f" wrote at ingest, its chain of {got['parser_links']}"
                  f" such going back to {got['parser_root']}, which is dated"
                  " by its own clause, the row standing"
                  f" {got['depth']} writs below it"
                  if got.get("parser_links") and got["via"] not in carries
                  else
                  f" as a carry of {got['via']}, itself a carry, its chain"
                  f" going back through {got['parser_links']} carries the"
                  f" parser wrote at ingest to {got['parser_root']}, which is"
                  " dated by its own clause, the row standing"
                  f" {got['depth']} writs below it"
                  if got.get("parser_links") else
                  f" as a carry of {got['via']}, which is dated by its own"
                  " clause" if got["via"] not in carries else
                  f" as a carry of {got['via']}, itself a carry, its chain"
                  f" going back to {_root(carries, got['via'])}, which is"
                  " dated by its own clause")
               + (", and the Tesseract reading of the page holds nothing"
                  " between them" if not got.get("between_in") else
                  ", and the book's other scan, read again"
                  f" ({got['between_in']}), holds nothing between them"
                  + (", where its own scan's reading places one of them"
                     " nowhere" if got.get("own_unplaced") else
                     ", where its own scan's reading places one of them"
                     " only by a phrase, or reads no 'ut supra' after it"
                     if got.get("own_weak") else ""))
               + ("; and the book's other scan, read again"
                  f" ({got['chain_between_in']}), holds nothing between the"
                  " writs of its chain where its own scan's reading places"
                  " one of them nowhere" if got.get("chain_between_in")
                  else "")
               + ("; its own clause, read by the scan as"
                  f" {got['misread']!r}, is 'ut supra' misread one glyph a"
                  " word, which the book's other scan, read again"
                  f" ({got['other_scan']}), prints at its opener"
                  if got.get("misread") else ""))
        for col, new in (("raw_date_text", got["raw_date_text"]),
                         ("entry_date", got["entry_date"]),
                         ("year", got["year"]), ("month", got["month"]),
                         ("date_confidence", "inferred")):
            if r[col] == new:
                continue
            cells.append(dict(refile._row("entries", r["id"], r["slug"], col,
                                          r[col], new, why),
                              proposed_by=PROPOSER))
    return {"seen": seen, "classes": classes, "cells": cells, "slugs": slugs,
            "far": far, "left": left, "unseen": unseen}


_CARRY_WHY = re.compile(r"its clause reads 'Teste ut (?:prox\w+ )?supra'; the"
                        r" writ directly above it, (\S+), is dated")


def carried_from(why: str) -> str | None:
    """The writ above that a carry's ledger row names, or None for a row
    of another kind."""
    m = _CARRY_WHY.match(why or "")
    return m.group(1) if m else None


def carry_chains(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """Does every carry this corpus holds as written still copy a date its
    chain gives, link by link back to a writ dated by its own clause?

    A carry copies a date this same ledger wrote (all 160 of run 33), and a
    carry of a carry (depth two, run 35's 89) copies a carry. The pass puts
    dates back by name (22 word days on 2026-11-30 after a review, 2 more
    by the heads); nothing re-reads a row once it is dated, so a writ above
    put back, moved or marked uncertain would leave the carry below holding
    a date its witness no longer gives (the run 33 review). Asking only
    each carry's own writ above names the first carry below a broken link
    and passes the rest, whose own writ above still holds the date, so its
    count and the cut its remedy asks for left them out (the run 35
    review). So every link is asked: the writ above holds the date the
    carry copied, as `inferred`, and is either a carry held as written
    (the walk goes on to its own writ above) or the root. A chain that
    comes back to a carry already walked reaches no root, and is loose.

    A carry whose ledger row says its writ above is a carry the PARSER wrote
    at ingest (run 56, `parser_named`) stands below a chain no ledger holds:
    taking that writ above as the root counted it at depth one and asked
    nothing above it (run 57). So the walk goes on through the corpus
    (`parser_links`): every carry of the parser's above it must still hold
    the date as `inferred`, up to a writ holding a date text that holds it
    too, the root and the number of links the row names; and the depth is
    counted through them, as the parser counts it.

    -> {"carries": n held as written, "loose": [(slug, the writ whose date
    no longer gives its own: its writ above, or one further up its chain,
    the date it holds, that writ's date now, its confidence now)],
    "not_held": [slug the ledger says was written that holds another date],
    "absent": n this corpus does not hold, "depths": {links to the root: n
    carries whose chain holds}, "depth_of": {slug: its links to the root,
    for each carry whose chain holds}, "below_a_break": n loose only
    because a link above their own writ above broke, "too_deep": [(slug,
    its depth) for each carry whose chain holds, more links deep than
    `parse_latin.MAX_INHERIT_DEPTH`, that the corpus still calls
    `inferred`: the parser's own carries are `uncertain` past it (run 39)]}.
    Read off the corpus by
    `refile._holds`, never the file's status column: a row marked withdrawn
    whose cell the corpus still holds is asked too (the run 34 review)."""
    out: dict = {"carries": 0, "loose": [], "not_held": [], "absent": 0,
                 "depths": {}, "depth_of": {}, "below_a_break": 0,
                 "too_deep": []}
    held: dict = {}   # carry -> (its writ above, the date written, the
    #                   parser's carries above it and their root, or None)
    seen: set = set()
    for r in refile.read_day_ledger(path or LEDGER):
        above = carried_from(r["why"])
        if above is None or r["column"] != "entry_date" or r["slug"] in seen:
            continue
        holds = refile._holds(conn, r)
        if holds == "gone":
            seen.add(r["slug"])
            out["absent"] += 1
            continue
        if holds != "new":
            if r["status"] == "acted":
                out["not_held"].append(r["slug"])
            continue
        seen.add(r["slug"])
        held[r["slug"]] = (above, r["new"], parser_named(r["why"]))
    out["not_held"] = [x for x in out["not_held"] if x not in seen]
    out["carries"] = len(held)
    dated: dict = {}

    def now(slug: str) -> tuple:
        if slug not in dated:
            got = conn.execute("SELECT entry_date, date_confidence FROM"
                               " entries WHERE slug = ?", (slug,)).fetchall()
            dated[slug] = tuple(got[0]) if len(got) == 1 else (None, None)
        return dated[slug]

    def through_the_parsers(up: str, want: str, named: tuple):
        """(the writ where it broke: (slug, date, confidence), or None; the
        parser's carries walked) from `up`, the first of them, whose own
        date the walk has asked already."""
        n, root_named = named
        links, root, stop = parser_links(conn, up)
        for link in links[1:]:
            if (link[1] or "") != want or link[2] != "inferred":
                return link, len(links)
        if root is None:
            return stop or (links[-1] if links else (up, None, None)), 0
        if ((root[1] or "") != want or root[2] != "inferred"
                or root[0] != root_named or len(links) != n):
            return root, len(links)
        return None, len(links)

    depths: collections.Counter = collections.Counter()
    for slug, (_, date, _named) in held.items():
        link, walked = slug, {slug}
        while True:
            up, want, named = held[link]
            date_now, conf = now(up)
            if (date_now or "") != want or conf != "inferred" or up in walked:
                out["loose"].append((slug, up, date, date_now, conf))
                out["below_a_break"] += link != slug
                break
            if up not in held:
                depth = len(walked)
                if named is not None:
                    # run 58: `up` is a carry the parser wrote at ingest
                    broke, n = through_the_parsers(up, want, named)
                    if broke is not None:
                        out["loose"].append((slug, broke[0], date, broke[1],
                                             broke[2]))
                        out["below_a_break"] += 1
                        break
                    depth += n
                depths[depth] += 1
                out["depth_of"][slug] = depth
                if (depth > parse_latin.MAX_INHERIT_DEPTH
                        and now(slug)[1] == "inferred"):
                    out["too_deep"].append((slug, depth))
                break
            walked.add(up)
            link = up
    out["depths"] = dict(depths)
    return out


def carries_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """`carry_chains` without its depths: {"carries", "loose", "not_held",
    "absent"}, a carry loose wherever any link of its chain broke."""
    got = carry_chains(conn, path)
    return {k: got[k] for k in ("carries", "loose", "not_held", "absent")}


def carry_levels(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """{carry: (its writ above, its depth below the writ dated by its own
    clause its chain goes back to)} for each carry this ledger wrote that a
    writ below it may be dated from at some depth: the corpus holds the
    date written, its chain holds (`carry_chains`), its writ above still
    stands directly above it in its volume, and that writ is dated by its
    own clause (depth one), or is a carry the parser wrote at ingest whose
    chain the walk asked (run 58: its depth counted through the parser's
    links, `depth_of`), or is a carry this function keeps, one depth less
    (run 38). A row the ledger marks `rejected` or `withdrawn` is no
    witness although the corpus still holds its date: this makes a write
    possible, so a refusal acts at any status (decision 5; the run 35
    review), and neither is any carry below it."""
    chains = carry_chains(conn, path)
    loose = {x[0] for x in chains["loose"]}
    depth_of = chains["depth_of"]
    above_of: dict = {}   # carry -> its writ above, where it stands there
    level: dict = {}      # carry -> its depth, where its chain allows one
    for r in refile.read_day_ledger(path or LEDGER):
        above = carried_from(r["why"])
        if (above is None or r["column"] != "entry_date"
                or r["slug"] in above_of
                or r["status"] in ("rejected", "withdrawn")
                or r["slug"] in loose or refile._holds(conn, r) != "new"):
            continue
        got = conn.execute(
            "SELECT a.raw_date_text FROM entries c JOIN entries a"
            "    ON a.volume_id = c.volume_id"
            "   AND a.entry_order = c.entry_order - 1"
            " WHERE c.slug = ? AND a.slug = ?", (r["slug"], above)).fetchall()
        if len(got) != 1:
            continue
        above_of[r["slug"]] = above
        if (got[0][0] or "").strip():
            level[r["slug"]] = 1
        elif parser_named(r["why"]) and r["slug"] in depth_of:
            level[r["slug"]] = depth_of[r["slug"]]
    while True:
        more = {s: level[a] + 1 for s, a in above_of.items()
                if s not in level and a in level}
        if not more:
            break
        level.update(more)
    return {s: (above_of[s], d) for s, d in level.items()}


def below_at(levels: dict, depth: int = DEPTH) -> dict:
    """{carry: its writ above} of `levels` (`carry_levels`) a writ below may
    be dated from at a chain of at most `depth` writs: a carry AT `depth`
    is none, so a write at `depth` proposes nothing again, and each depth
    is a round (run 38)."""
    return {s: a for s, (a, d) in levels.items() if d <= max(depth - 1, 1)}


def carries_below(conn: sqlite3.Connection, path: str | None = None,
                  depth: int = DEPTH) -> dict:
    """{carry: its writ above} for each carry this ledger wrote that a writ
    below it may be dated from, at a chain of at most `depth` writs
    (`DEPTH` by default): `carry_levels`, cut at `depth` (`below_at`)."""
    return below_at(carry_levels(conn, path), depth)


def too_deep_to_carry(levels: dict) -> frozenset:
    """The carries of `levels` (`carry_levels`) that already stand
    `parse_latin.MAX_INHERIT_DEPTH` writs below their root: a writ below
    one would stand deeper than the parser carries a date as inferred."""
    return frozenset(s for s, (_, d) in levels.items()
                     if d >= parse_latin.MAX_INHERIT_DEPTH)


def _root(carries: dict, slug: str) -> str:
    """The writ dated by its own clause a chain of `carries` goes back to."""
    seen = {slug}
    while slug in carries and carries[slug] not in seen:
        slug = carries[slug]
        seen.add(slug)
    return slug


def chain_top(conn: sqlite3.Connection, carries: dict,
              slug: str) -> tuple[str, int, int]:
    """(the writ dated by its own clause, the carries the parser wrote at
    ingest on the way, the carries of `carries` on the way, `slug` among
    them) for the chain going up from `slug`, a writ above a carry: up
    `carries`, then through the parser's carries where the last of them
    stands below one (run 58, `parser_links`). `carries` holds only chains
    the carry gate's walk asked, so this names a chain and asks nothing."""
    top = _root(carries, slug)
    mine = len(_chain(carries, slug))   # `slug` and the carries above it
    links, root, _ = parser_links(conn, top)
    if root is None or not links:
        return top, 0, mine
    return root[0], len(links), mine


def _chain(carries: dict, slug: str) -> list:
    """The writs up `carries` from `slug`, `slug` itself left out, to the
    first `carries` does not hold."""
    out, seen = [], {slug}
    while slug in carries and carries[slug] not in seen:
        slug = carries[slug]
        seen.add(slug)
        out.append(slug)
    return out


def apply(conn: sqlite3.Connection, cells: list[dict],
          path: str | None = None, keep=frozenset()) -> int:
    """Write the dates, every original on disk first. `keep` names the
    carries this run could not judge (no second reading cached here): a
    proposed row of theirs is neither written nor withdrawn."""
    return refile.write_cells(conn, cells, path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo="python3 -m etl.latinday <db> --revert",
                              keep=frozenset(keep), owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def undated(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM entries WHERE entry_date IS NULL"
                        " OR entry_date = ''").fetchone()[0]


def report(conn: sqlite3.Connection, got: dict) -> None:
    print(f"  undated entries: {undated(conn):,}")
    print(f"  undated Latin rows with no date text and a stated regnal year,"
          f" read: {got['seen']:,}")
    for cls, n in got["classes"].most_common():
        print(f"    {n:7,}  {cls}")
    print(f"  would date {len(got['slugs']):,} entries,"
          f" {len(got['cells']):,} cells")
    for slug, regnal in got["far"]:
        print(f"      far from its neighbours: {slug} (regnal {regnal})")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.latinday",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the dates (ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--cache", default=CACHE,
                    help="the Tesseract cache a carry's page is read again"
                         " from (read, never written)")
    ap.add_argument("--depth", type=int, default=DEPTH,
                    help="the depth of the deepest carry to date, counting it"
                         " and every carry above it back to a writ dated by"
                         f" its own clause ({DEPTH} by default, the depth the"
                         " date gate asks; another is a report, writing"
                         " nothing)")
    ap.add_argument("--without-twin-scan", action="store_true",
                    help="a report: the survey without the book's other scan"
                         " (slice 5, the default since run 60; writes"
                         " nothing)")
    ap.add_argument("--without-other-scan-between", action="store_true",
                    help="a report: the survey without the between test"
                         " asked of the book's other scan where a carry's own"
                         " reading places it or the writ above nowhere (the"
                         " default since run 63; writes nothing)")
    ap.add_argument("--without-weak-between", action="store_true",
                    help="a report: the survey without the between test"
                         " asked of the book's other scan where a carry's own"
                         " reading places a writ only by a phrase (fewer than"
                         " WEAK_RUNS non-overlapping runs) or reads no 'ut"
                         " supra' in its span (the default since run 65;"
                         " writes nothing)")
    args = ap.parse_args(argv)
    if args.without_weak_between and (args.apply or args.revert):
        print("  --without-weak-between is a report; nothing done",
              file=sys.stderr)
        return 2
    if args.without_other_scan_between and (args.apply or args.revert):
        print("  --without-other-scan-between is a report; nothing done",
              file=sys.stderr)
        return 2
    if args.without_twin_scan and (args.apply or args.revert):
        print("  --without-twin-scan is a report; nothing done",
              file=sys.stderr)
        return 2
    if args.depth < 2:
        print(f"  --depth {args.depth}: depth two is the least a carry of a"
              " carry asks; nothing done", file=sys.stderr)
        return 2
    if args.depth != DEPTH and (args.apply or args.revert):
        print(f"  --depth {args.depth}: a depth other than {DEPTH} is a"
              " report; nothing done", file=sys.stderr)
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
    conn = connect(args.db, readonly=not args.apply)
    levels = (carry_levels(conn, args.ledger)
              if os.path.exists(args.ledger) else {})
    carries = below_at(levels, args.depth)
    print(f"  {len(carries):,} carries a writ below may be dated from"
          f" ({os.path.relpath(args.ledger, ROOT)})")
    got = survey(conn, cache=args.cache, carries=carries,
                 ledger=args.ledger, twin_scan=not args.without_twin_scan,
                 deep=too_deep_to_carry(levels),
                 other_between=not args.without_other_scan_between,
                 weak_between=not args.without_weak_between)
    report(conn, got)
    if not got["seen"]:
        print("  no undated Latin row was read: is this the corpus?",
              file=sys.stderr)
        return 2
    if args.apply:
        n = apply(conn, got["cells"], args.ledger, keep=got["unseen"])
        print(f"\n  wrote {n:,} cells through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        report(conn, survey(conn, cache=args.cache, ledger=args.ledger))
    return 0


if __name__ == "__main__":
    sys.exit(main())
