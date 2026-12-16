"""The two numbers on these rows were read off different printed things.

`TODO.md` §Next carried "7,092 entries are still dated before their own
regnal year", and of the four classes it listed the big one was **6,704
whose regnal number belongs to no part of the reign** — the figure
`etl.regnalturnover`'s own docstring reports as `settle_regnal_years` saying
`refused`. The item called it "a misread numeral: the only repair withdraws
the date, so it is decision 3 territory and needs the scan".

**The item is right that the numeral is misread and wrong that the date must
go with it, and the reason is provenance.** `etl.aalt.parse_djvu.flush`
derives the year from the regnal figure on the running head:

    y = (reign_year(cur.get("reign") or reign, cur["regnal"],
                    cur["month"], cur["day"]) if cur["regnal"] else None)
    if (y is None and cur["year"] and 1000 <= cur["year"] <= 1600
            and cur.get("year_on_page")):
        y = cur["year"]

When the head's figure is outside the reign's span `reign_year` returns None
— the guard working exactly as designed — and the year then falls back to
**the AD year printed in the margin of the entry's own page**, under a
same-page test that module's own comment calls load-bearing. So the date
these rows carry was read off four printed digits and the regnal number off
two, and only the two-digit one is provably impossible: Henry III never had
an 82nd year.

THE SIGNATURE, AND WHY IT IS NOT A COINCIDENCE. Ask each row which regnal
year of its reign actually holds its own date (`reigns.regnal_of_date`) and
compare that with the number recorded. Measured on the served corpus of
2026-09-29, over the 6,292 such rows in volumes of their own reign:

    the two differ by exactly ONE substituted character   4,956   78.8%
      of those, the differing character is the FIRST      4,877   98.4%
      3 read as 8                                         3,731
      2 read as 9                                         1,028
      4 read as 8                                           103
      the other five pairs together                          94

(4,956 is what the one-character test alone admits; the run test below then
refuses 123 of them, leaving 4,833.)

Against a negative control — the same question asked of a random two-digit
number and a sound row's date — **one-digit agreement is 18.9%** (2,490 of
13,149) and its confusions are flat, about a hundred to each pair. So the
observed rate is 4.2x chance and its mass sits on three confusions that are
the classic ones for this typeface. It is also consistent per volume:
`ia_calendarofcloser10grea` is 3->8 in 395 of 399, `ia_calendarpatentr03blacgoog`
is 2->9 in 62 of 62.

WHY ONE DIGIT AND NOT TWO. Not squeamishness, and not a threshold that could
be loosened: **for a two-digit number every pair is within Hamming 2**, so a
rule admitting two substitutions accepts every candidate and the entry's own
date constrains nothing at all. One substitution is the last point at which
the date is still doing the work. The 1,017 rows where two digits differ
(88->33, 98->23, 49->10) are therefore left, and so are the 317 where the
recorded number has a digit the implied one does not (38->3, 56->5) — that is
a digit GAINED rather than misread, a different fault, and 224 of them are
one head in `ia_calendarpatentr00britgoog`.

A HEAD IS ONE FIGURE, SO THE RUN HAS TO AGREE, and an entry-at-a-time rule
was not enough. The year each entry carries came from the AD figure in ITS
OWN page margin, and that figure is OCR too: where one was misread by a
decade its date implies a regnal number ten years from its neighbours', and
the rule would move that one entry alone, giving a single printed head two
different readings. `_settled_by_its_run` refuses those. Measured: 123 of the
4,956 are the minority of their run. It was first written that every one is
exactly ten years out; **121 are, and 2 are one year out** -- a new roll the
run swallowed, whose date is right (see THE OTHER HALF below). The gate found
this, not a review -- see that function's docstring for the entry that did it.

Two independent signals pick the same number in every disagreeing run, which
is why no threshold on the majority's size is needed: the majority, and which
of the two substitutions the corpus attests better. The clearest proof is
that the guard was not told about the second one and produced it anyway --
**all 103 readings of `4 read as 8` are among the 123 refused, and none
survives into the acted set**, 4 read as 8 being 36 times rarer here than
3 read as 8.

WHAT IS ACTED ON, AND WHAT IS NOT. Measured on the served corpus:

    regnal number belongs to no part of the reign,
    in a volume of the entry's own reign                       6,292
      differs by exactly one character, and the entry's
      own run agrees on it                    ACT              4,833
      the run says a different number         (123, below)
        ten years out: the margin year was
        misread, and the run re-dates it      RE-DATE            121
        one year out: a new roll              LEAVE                2
      two digits differ                       LEAVE            1,017
      recorded has one digit more             LEAVE              317
      other shapes                            LEAVE                2

    the same, where the entry's reign is not the reign its
    volume is a calendar of                   LEAVE              415

4,833 + 123 + 1,017 + 317 + 2 + 415 = 6,707, which is every impossible figure
in the corpus beside a date.

The 415 are left on `etl.verify`'s own recorded analysis: where the two
disagree "the REIGN is the doubtful part", and a regnal number implied by a
date under a doubtful reign is a number derived from a premise in question.

THE CORRECTION VERIFIES ITSELF. There is exactly one regnal year holding a
given date, so this is never a choice between candidates, and every proposal
is confirmed through `reigns.reign_year_exact` before it is written: after
the correction the entry's own date falls inside the regnal year it now
records, which is the very check that flagged it. Measured, that drops
nothing — 4,833 of 4,833 — because `regnal_of_date` is the inverse of the
function that confirms it.

ONE COLUMN MOVES, AND IT IS THE MIRROR OF THE LAST PASS. `etl.regnalturnover`
writes `entry_date` and `year` and deliberately not `regnal_year`, because
there the regnal number was the evidence. Here the date is the evidence, so
`entry_date`, `year` and `date_confidence` are deliberately not in the
UPDATE. `etl.headrefusal` is the precedent for writing `regnal_year` in place
at all: it does, in the same shape, with the same ledger and the same revert.

THE WEB LAYER HAD ALREADY DERIVED THIS AND USED IT ONLY TO HIDE THE NUMBER.
`web.context.regnal_as_read`'s docstring, written long before this pass,
states the same finding from the other side of the corpus — "the misreadings
are a leading digit, not a wild guess, 3 read as 8 and 2 as 9: 88 stands for
38 (722 entries)" — and 722 is exactly what this pass measures for that pair.
It also recorded the corroboration that matters most, reached by a different
walk: of the entries carrying an impossible figure, **not one carries a date
outside the stated reign**. Still true — 0 of 8,830 before this pass and 0 of
3,997 after, and 0 of 3,876 after the re-dating of 2026-09-30. What that function does with the finding is drop the figure and
print "Regnal year not read", so the arithmetic existed, was right, and
reached a reader only as an absence: `docs/LONG_TERM_PLAN.md`'s "work already
done that has not reached a reader". This pass writes the number the same
arithmetic implies, and the two cannot come to disagree because both refuse
through `reigns.reign_year`.

DISJOINT FROM BOTH OF TODAY'S EARLIER REPAIRS, measured: 0 of the 789 rows in
`head_refusal_dates.csv` and 0 of the 17,032 in `regnal_turnover_dates.csv`
are in this set. They could not be — both of those act on rows whose regnal
number the reign really has.

WHAT THIS DOES NOT CLAIM. It does not say the date is right; it says the date
is the better-attested of the two numbers and the other one is impossible. A
row whose margin year was itself misread, and whose run could not catch it,
keeps its wrong date and now carries a regnal number agreeing with it, which
is a row that has stopped contradicting itself without becoming true. That is
why the ledger keeps every original and why `--revert` exists.

THE OTHER HALF: WHEN THE RUN REFUTES THE DATE (2026-09-30). The 123 the run
guard refused were left with the note that their margin year was misread, and
`TODO.md` asked whether that was "a rule rather than a scan". It is a rule,
and the scans are what license it. **121 of the 123 sit on 17 pages, and all
17 print `125x.` or `135x.` in the margin where Tesseract read `126x.` or
`136x.`** -- a 5 read as a 6, in the decade digit, every time, each page
checked against its scan in `data/aalt/tess_cache.nosync`. The page that
`etl.verify` caught, leaf 445 of `patentrollsreig00offigoog`, prints `1255.`;
it was written up as the transposition of a neighbour's 1256, and is not.

Why a misread that size got in at all is `etl.aalt.parse_djvu`'s year window,
`(year - 3) <= cand <= (year + 30)`: a head may run up to thirty years AHEAD
without confirmation, so `1261.` after `1251.` is accepted on sight, and the
correct `1251.` on the next page is then held back as a jump of minus ten.
That is why 117 entries on 12 of the 17 following pages carry no date at all:
wherever that page's own head figure was impossible too, its date needed the
very year the parser had just refused. They were left that day -- their day
is only in `raw_date_text`, and the second witness, their page's own margin
year, is only in the OCR -- and are dated now where the two witnesses meet:
see THE YEAR THE PARSER HELD BACK below. A confirm-before-switch fix in the
parser would not have caught all of it: leaves 111 and 112 misread the same
way twice running, and two agreeing misreads confirm each other.

The repair is `_redate`. A row the run outvotes has BOTH of its own numbers
against it -- an impossible head figure and a date implying a figure the run
disagrees with -- so the evidence is the run: the regnal year its majority
settled on gives the entry's own month and day exactly one year
(`reigns.reign_year_exact`). That year is written only where it differs from
the margin year by one DECADE digit, two readings of different printed
things meeting at one glyph. The date, the year and the regnal number move
together; `date_confidence` does not. Measured on the served corpus, it
admits exactly the 121 and nothing else, anywhere: every other shape of
disagreement between a margin year and its run's year is a units digit or
two digits, and the decade test refuses all of them.

The 2 it leaves are `calendarpatentr12offigoog` leaf 360, Membrane 1 of the
23 Edward IV roll, printing `1483.`. Their date is RIGHT. Their head `23` was
read `28`, one character from the 22 of the roll before, so `_same_head`
joined a new roll to the old one and the old one outvoted it. A units digit
is exactly what a new roll or a turnover looks like, which is why the rule
cannot touch the units digit at all.

THE YEAR THE PARSER HELD BACK (2026-10-01). `TODO.md` then carried "117
entries on 12 pages are undated because the misread above made the parser
refuse their own page's year", and named two witnesses: the regnal year the
run settled on, which gives the entry's own day exactly one year, and the
year the entry's own page prints in its margin, in the Tesseract TSV. They
are printed things and different ones -- the head that governs the run, the
margin of the entry's own page -- so where they name ONE year the entry is
dated (`_held_back`, `page_witness`, `_date_held`).

The item was right about the 117 and wrong twice about them. Every one of
the 12 pages does print its year -- the scans show `1251.` on leaf 113 and
`1255.` on leaf 446 -- but the second witness is what the PARSER reads off
the page, and there it read none: Tesseract made `1251.` into `125].` and
spread `1255.` over four tokens. So 21 of the 117 have one witness and not
two and stay undated; 21 sit under a page whose own margin is misread as
well (leaf 321 reads `1954.` for 1254) or prints a year one ahead of its run
(leaf 306 of `calendarpatentr03offigoog`, `1353.` over a run giving 1352);
and 2 are readings the parser no longer produces word for word. 73 meet.

And the class is wider than the 117, because the fault is not the decade
misread: it is ANY misread the window accepts. Measured on the served corpus
of 2026-09-30, the 235 entries this dates sit under a parser year that had
been carried AHEAD of their page's by 10 (the decade misread, 101 rows), 5
(`1258.` for `1253.`, a 3 read as 8 in the units, 50), 700 (two pages that
agree on `1954.`, which the window takes for a confirmed jump, 36), 7
(`1449.` for `1442.`, 21), 30, 500, 4 and 505 (27 between them), on 31 pages
in 7 volumes.

THE WITNESS IS THE PARSER'S OWN READING. `parse_djvu._parse_pages` now
records `page_year`, the last year a page's margin printed above each entry,
whether or not the window accepted it, and still dates nothing by a refused
one. `page_witness` replays each volume through it from
`ocr_tesseract.cached_pages`, which reads the TSVs the volume was parsed from
and cannot run Tesseract, crop a border or fetch a page -- a witness must not
be manufactured while it is being consulted -- and finds each entry by its
leaf, its margin text and its whole reading. A second margin reader would be
two opinions about one page.

EQUAL, AND NOT ONE GLYPH APART. 592 of the class print another year above
the entry, and most are the margin misread in its HUNDREDS digit: a 2 read
as 3 (200, `1251.` read `1351.`), a 2 read as 9 (196, `1254.` read `1954.`),
a 3 read as 8 (65, `1302.` read `1802.`) -- the last two the very
confusions the head figures carry.
Such a page is a witness that needs a human with the scan before it counts,
and a one-year disagreement (29) is also what a new roll looks like. The day
must be one the calendar holds, which `real_date`, the parser's own builder,
decides: 14 rows are refused for a day like "March 38". An entry carrying a
year but no date (23) had its page year ACCEPTED and its day refused, which
is a different fault. And 570 are in volumes with no page cached at all, 502
of them Iowa's.

EVERY PAGE WAS CHECKED AGAINST ITS SCAN, as the re-dating's were: all 31
print the year in the margin and the run's number in the running head --
leaf 96 `35 HENRY III.` over `1251.`, leaf 212 of `calendarpatentr00offigoog`
`32 EDWARD I.` over `1303.`, read at confidence 30. The scan checked the
rule; the rule, not the eye, wrote the corpus.

FOUR COLUMNS MOVE: `entry_date` and `year` from NULL, `regnal_year` to the
run's number, and `date_confidence` from `uncertain` to `inferred`, which is
what the parser gives a date it read off a margin. The originals go to
`data/aalt/held_back_page_years.csv` first, "" standing for NULL (`_cell`),
and `--revert --only undated` undoes these alone. And because the page is
not in the database, `etl.verify` cannot re-derive this repair the way it
re-derives the other two: it reads the ledger back instead (`undone`).

THE UNITS DIGIT, WHERE ONE MISREADING EXPLAINS BOTH NUMBERS (2026-10-01).
`TODO.md` then carried "260 units-digit margin misreads", refused by the
decade rule on purpose because a one-year disagreement is what a new roll or
a turnover looks like, and noted that 143 of them are two or more years out,
"which no turnover produces". Both halves held, and neither was enough.

The 260 are not the decade repair's rows at all: 258 of them are rows this
pass's first test had refused, whose figure is more than one character from
the number their own date implies -- 87 Henry III over May 1258, which is 42.
They are too far apart because BOTH were misread, by one misreading: leaf
202 of `patentrollsreig00offigoog` prints `37 HENRY III.` over `1253.`, and
Tesseract read `87` and `1258.`, a 3 taken for an 8 twice. So `survey` now
keeps those rows (`far`) beside the number their run settled on, and `_units`
re-dates one where `_units_misread` says that a single substitution turns the
run's number into the head figure AND the run's year into the margin year,
in the units digit, two or more years apart. Measured on the served corpus:
124 entries on 12 pages in 3 volumes, 81 `3 read as 8` and 43 `2 read as 9`,
and every one of the 12 pages prints, on its scan, the year the run gives.

Two or more years is not enough, and the counter-example is what licenses
the second test: in `close/ia_calendarofcloser09grea` 10 rows are five years
from their run, and it is the RUN that is misread. Leaves 143 and 145 are
headed `23 EDWARD III.--Part 2.` over `1349.` and `1350.` on their scans;
most heads were read `28`, a year Edward III had, so the run settles on 28
and those pages'
sound rows are dated 1354-55 -- 336 entries on leaves 0-199, a fault no
impossible-figure test can see (`TODO.md`). Their figure's misreading, 2
read as 9, is not their margin's, 5 read as 0, and the scan agrees with the
margin.

And one year is left whatever the glyphs say, because the head cannot tell
a turnover from a misread: a head names the ROLL, not the year an act on it
is dated in. Measured against the reference text, used as a private oracle
and never as a source: of the 91 one-year rows it could judge, 55 print the
margin year (leaf 173, the first page of the 37 roll under the 36 head
before it; leaves 254-258 under the range head `37-38 HENRY III.`) and 36
the run's (leaves 146, 440 and 443, and one on 304); off the oracle's
volumes, `calendarpatentr03offigoog` leaf 290 prints `1352.` where
Tesseract read `1353.`. A distance from the regnal anniversary separates
every one of them, but only through a gap of 97 to 121 days fitted to these
pages, after `blacgoog` leaf 52 printed `1442.` correctly 96 days into the
next regnal year. That is a judgement and not a rule, and it is in
`TODO.md` for a human.

THE HEAD MISREAD AS A YEAR ITS REIGN HAD (2026-10-03). `TODO.md` then
carried "336 entries of `close/ia_calendarofcloser09grea` are dated five
years late": leaves 13-168 are headed `23 EDWARD III.` over `1349.`, and
Tesseract read most of those heads `28`, a year Edward III DID have, so
`parse_djvu` dated their entries by it, the date and the number agreed, and
every test above was blind to them. The volume advertised itself as
1349-1374. The item asked for the number repair's mirror and warned that
here the run is the misread witness. It is, and the warning is the design.

WHERE HEADS ARE MISREAD BY TURNS THE RUN IS CIRCULAR: a sound run of 23 sits
between misread 28s exactly as a misread 28 sits between 23s. So the run
around an entry is only a reason to ask its page. `_bracketed` admits a run
of one figure whose nearest SOUND neighbours on both sides carry one other
number, a character from it and two or more years from it -- a calendar
prints its rolls in order -- and `head_proposals` asks the entry's own page,
whose margin must print EXACTLY the year that number gives its day.
Measured on the served corpus of 2026-10-03:

    bracketed by one number a character from its head      24,230
      the page prints the year that number gives    ACT     9,778
      ... but one misreading could explain both     LEAVE     129
      the page prints the head's own year           LEAVE   8,732
      the page's reading no longer matches          LEAVE   2,180
      the page prints another year                  LEAVE   1,681
      the page prints no year                       LEAVE     971
      no page of the volume on this machine         LEAVE     759
    refused before the page: two characters apart           1,442
                             no such day in the true year       1

The 8,732 are the mirror, and the page refuses every one. The bracket earns
its place the other way: 3,221 rows whose page alone would take them -- a
page year a character's number away, two or more years out -- it refuses,
among them margins this module has met before, 212 in
`calendarpatentr03blacgoog` printing `1298.` for `1293.` beside a sound
`21 EDWARD I.`, and 66 in `patentrollsreig00offigoog` printing `1261.` for
1251 beside 35 Henry III, the decade misread of 2026-09-30.

The 9,778 are 45 volumes and 6,314 canonical readings, `13` read as `18`,
`23` as `28` and `3` as `8` above all -- the typeface's flat-topped 3, 9,216
of them five years late -- and the item's 336 are 270 of them: 11 more sit
on pages whose margin reads `1849.`, and 55 on pages whose reading no longer
matches.

THE PAGE IS A SECOND WITNESS ONLY IF ONE MISREADING CANNOT MAKE BOTH
(`_one_misreading`). Edward IV's years begin in March 1461, so the units
digit of his regnal number is the units digit of the year, and one 3/8
confusion turns a sound `3 EDWARD IV.` over a misread `1468.` into exactly
what a misread head over a sound margin looks like. The independent review
of the first commit found it on the scan of leaf 296 of
`calendarpatentr14offigoog` (`3 EDWARD IV.--PART II.` over `1463.`), where
29 entries had been moved to 1468; the 129 rows of that shape, all Edward
IV's, are refused, the right ones among them too, because the page cannot
tell them apart. CHECKED THREE WAYS IT NEVER READS. The scans: 8
leaves of Close vol. 9, all `23 EDWARD III.`, one recto from each of the 22
largest groups, of which 21 print the bracketing number where Tesseract read
the head figure, and the review's own sample of nine more groups; the 22nd, leaf 232 of `calendarpatentr03blacgoog`,
PRINTS `21 EDWARD I.` over `1296.` -- a misprint in the book, above a pardon
"for his services in the Scotch war" dated at Berwick, which is 24 Edward I
-- so each row's `why` records what was READ and never claims the scan. The
reference text, as validation only: of the 2,282 rows of five close volumes
it matches, 2,271 sit in a section headed with the new year and 0 with the
old; 6 of the other 11 are a year off at a regnal turnover and 5 formulaic
writs matching sections of 1281 and 1283.

THREE COLUMNS MOVE TOGETHER -- `entry_date`, `year` and `regnal_year` --
through `etl.refile.write_cells`, whose status is read off the corpus, into
`data/aalt/head_misread_dates.csv`; `date_confidence` does not move.
`--heads` is never part of `--apply`, and `--heads --revert` undoes it
alone. 259 of the first 9,907 had been moved a year by `etl.regnalturnover` under
their misread figure, and their rows in its ledger now name a date the
corpus no longer holds; that module still believes its file, so do not run
its `--revert` over this repair.

IT MAY BE RUN TWICE. `--apply` leaves nothing for a second run to do — 0
proposals, measured on the served corpus straight after the write — which is
not free: see `_same_head`.

Every original goes to `data/aalt/regnal_misread_numbers.csv` (numbers),
`data/aalt/margin_misread_dates.csv` (dates),
`data/aalt/margin_units_misread_dates.csv` (the units digit) or
`data/aalt/held_back_page_years.csv` (the undated) before the write. All
four are recovery records and not queues — one rule each, not thousands of
judgements — the same shape as `regnal_turnover_dates.csv`, named in
`web/curate.py::NOT_DECISIONS` for the same reason, and disjoint: a row the
number repair corrects is one its run agrees with, a row the date repair
touches is one its run outvotes, a row the units repair touches is one too
far from its own date to vote at all, and all three are dated, which the
fourth repair's rows are not.

COMPANIONS. This docstring said on 2026-09-29 that the number correction
needs none, because no date moves and `regnal_year` appears nowhere in
`etl/precompute.py`. The second half is still true and the conclusion was
not: **`etl.sequence` reads `regnal_year`** -- `_same_regnal_year_as_neighbours`
and `contradicted_by_head` both compare an entry's regnal year with its
neighbours' -- and measured on 2026-09-30 the 4,833 corrections had left 2
entries it would mark and nobody had run it. One of them,
`patent-ia_patentrollsreig00offigoog-01395`, is dated 1261-01-02 on a page
that prints `1252.`; the other sits in a window 7 of whose 13 members were
corrected. So `--apply` prints the companions whenever either repair wrote
anything, and the date repair adds the volume aggregates: two volumes
advertise the misread years in their own titles,
`patent/ia_calendarpatentr03offigoog` as 1350–1362 and
`close/ia_cu31924091767933` as 1328–1361.

    python3 -m etl.regnalmisread <db>                  # report, writes nothing
    python3 -m etl.regnalmisread <db> --write-ledger   # capture the originals
    python3 -m etl.regnalmisread <db> --apply          # all four repairs
    python3 -m etl.regnalmisread <db> --revert         # all four ledgers
    python3 -m etl.regnalmisread <db> --revert --only dates     # only 2026-09-30's
    python3 -m etl.regnalmisread <db> --revert --only undated   # 2026-10-01's first
    python3 -m etl.regnalmisread <db> --revert --only units     # 2026-10-01's second
    python3 -m etl.regnalmisread <db> --revert --only misread   # 2026-11-18's
    python3 -m etl.regnalmisread <db> --revert --only iowa      # 2026-11-19's first
    python3 -m etl.regnalmisread <db> --revert --only iowaseen  # 2026-11-19's second
    python3 -m etl.regnalmisread <db> --revert --only iowaday   # 2026-11-20's
    python3 -m etl.regnalmisread <db> --revert --only iowadayseen  # 2026-11-21's
    python3 -m etl.regnalmisread <db> --revert --only iowatwo   # 2026-11-21's second
    python3 -m etl.regnalmisread <db> --revert --only iowafirst # 2026-11-23's
    python3 -m etl.regnalmisread <db> --heads --cache DIR       # 2026-10-03: report
    python3 -m etl.regnalmisread <db> --heads --apply --cache DIR
    python3 -m etl.regnalmisread <db> --heads --revert
"""
from __future__ import annotations

import argparse
import bisect
import collections
import csv
import dataclasses
import os
import re
import sqlite3
import sys

from etl.aalt import ocr_tesseract, reigns
from etl.aalt.parse_djvu import _parse_pages, margin_month_day, real_date
from etl.db import connect
from etl.regnalfromdate import stated_regnal_sql
from etl.iiif import ia_identifier

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "regnal_misread_numbers.csv")
DATE_LEDGER = os.path.join(ROOT, "data", "aalt", "margin_misread_dates.csv")
HELD_LEDGER = os.path.join(ROOT, "data", "aalt", "held_back_page_years.csv")
UNITS_LEDGER = os.path.join(ROOT, "data", "aalt",
                            "margin_units_misread_dates.csv")
HUNDREDS_LEDGER = os.path.join(ROOT, "data", "aalt",
                               "margin_hundreds_misread_dates.csv")
# What the head of a page's margin prints, read on the scan where Tesseract
# could not read it (one row a leaf), and the record of what was dated by it.
SEEN_PAGES = os.path.join(ROOT, "data", "aalt", "page_years_seen.csv")
SEEN_LEDGER = os.path.join(ROOT, "data", "aalt", "page_years_read_dates.csv")
MISREAD_LEDGER = os.path.join(ROOT, "data", "aalt",
                              "page_years_misread_dates.csv")
IOWA_LEDGER = os.path.join(ROOT, "data", "aalt", "iowa_page_years_dates.csv")
IOWA_SEEN_PAGES = os.path.join(ROOT, "data", "aalt",
                               "iowa_page_years_seen.csv")
IOWA_SEEN_LEDGER = os.path.join(ROOT, "data", "aalt",
                                "iowa_page_years_read_dates.csv")
# The undated Iowa rows whose opening stands on more than one page, placed by
# their own margin day on the line their opening begins on.
IOWA_DAY_LEDGER = os.path.join(ROOT, "data", "aalt",
                               "iowa_page_by_day_dates.csv")
# The rows of that placement whose page's text holds no margin year, dated by
# the year read on the page PDF (`iowa_page_years_seen.csv`).
IOWA_DAY_SEEN_LEDGER = os.path.join(ROOT, "data", "aalt",
                                    "iowa_page_by_day_seen_dates.csv")
# The rows those four Iowa datings refuse because their page prints TWO
# years, dated by the year in force at the row's own first line, read off the
# page PDF's word boxes and its crop (`iowa_rows_seen.csv`).
IOWA_TWO_LEDGER = os.path.join(ROOT, "data", "aalt",
                               "iowa_two_year_rows_dates.csv")
# The rows of that dating whose page, read on the scan, prints another margin
# day than the text gave them: the day test reads the same OCR as the date, so
# only the scan refutes a misread day (`Sept. 6.` for a printed `Sept. 5.`).
IOWA_DAY_HELD = os.path.join(ROOT, "data", "aalt", "iowa_day_held.csv")
# The dating of an Iowa row before its volume's first head by that head and
# its page's one margin year (`--only iowafirst`), in a file of its own.
IOWA_FIRST_LEDGER = os.path.join(ROOT, "data", "aalt",
                                 "iowa_before_first_head_dates.csv")
# The same dating for such a row whose opening stands on more than one page,
# placed by its own margin day (`--only iowafirstday`), in a file of its own.
IOWA_FIRST_DAY_LEDGER = os.path.join(ROOT, "data", "aalt",
                                     "iowa_before_first_head_by_day_dates.csv")
# The same dating for such a row on a page whose text holds no margin year,
# where the year read on its page PDF is the head's (`--only iowafirstseen`),
# in a file of its own.
IOWA_FIRST_SEEN_LEDGER = os.path.join(ROOT, "data", "aalt",
                                      "iowa_before_first_head_seen_dates.csv")
# The same dating for such a row on a page printing TWO years, where the year
# in force at its own first line (`iowa_rows_seen.csv`) is the head's
# (`--only iowafirsttwo`), in a file of its own.
IOWA_FIRST_TWO_LEDGER = os.path.join(ROOT, "data", "aalt",
                                     "iowa_before_first_head_two_year_dates.csv")
# The same rows where the page prints another day beside the row's own first
# line than the text read there, dated by the printed day
# (`--only iowafirstprinted`), in a file of its own.
IOWA_FIRST_PRINTED_LEDGER = os.path.join(
    ROOT, "data", "aalt", "iowa_before_first_head_printed_days.csv")
# Where the Iowa volumes' text is: `pdftotext` of each printed page, a page
# a form-feed pair, read by `etl.aalt.reader` at ingest.
IOWA_TEXTS = os.path.join(ROOT, "data", "aalt", "texts",
                          "calendar_of_patent_rolls")
# Where the Tesseract TSVs the page witness is read from live. Not in git, and
# on this machine only: a corpus checked anywhere else has no page to consult,
# and the undated repair then proposes nothing and says why.
CACHE = os.path.join(ROOT, "data", "aalt", "tess_cache")

FIELDS = ["entry_id", "slug", "volume_code", "reign", "entry_date",
          "old_regnal_year", "new_regnal_year", "old_regnal_began",
          "new_regnal_began", "misread", "date_confidence",
          "status", "proposed_by", "decided_by", "note"]

DATE_FIELDS = ["entry_id", "slug", "volume_code", "reign", "leaf",
               "page_number", "old_entry_date", "new_entry_date", "old_year",
               "new_year", "old_regnal_year", "new_regnal_year", "misread",
               "date_confidence", "status", "proposed_by", "decided_by",
               "note"]

HELD_FIELDS = ["entry_id", "slug", "volume_code", "reign", "leaf",
               "page_number", "raw_date_text", "page_year", "old_entry_date",
               "new_entry_date", "old_year", "new_year", "old_regnal_year",
               "new_regnal_year", "old_date_confidence", "new_date_confidence",
               "misread", "status", "proposed_by", "decided_by", "note"]

PROPOSER = "etl.regnalmisread"


@dataclasses.dataclass(frozen=True)
class Ledger:
    """One recovery record: where it lives, what it holds, what it moves.

    `moves` is every column the repair writes, as (column, key of the
    original, key of the correction, the type the column holds). `rests_on`
    is what a correction was derived from and must still be in the corpus
    when it is applied: the number repair rests on the entry's own date. The
    date repair rests on its RUN, which no single row can re-check, so it
    checks every column it moves and nothing else. One set of ledger
    functions serves both, rather than a fourth copy of the ones
    `etl.headrefusal` and `etl.regnalturnover` each carry."""
    path: str
    fields: tuple
    moves: tuple
    rests_on: tuple
    withdrawn: str


NUMBERS = Ledger(
    LEDGER, tuple(FIELDS),
    moves=(("regnal_year", "old_regnal_year", "new_regnal_year", int),),
    rests_on=(("entry_date", "entry_date"),),
    withdrawn=("no longer proposed: the recorded number is no longer one"
               " character from the number this entry's own date implies"))

DATES = Ledger(
    DATE_LEDGER, tuple(DATE_FIELDS),
    moves=(("entry_date", "old_entry_date", "new_entry_date", str),
           ("year", "old_year", "new_year", int),
           ("regnal_year", "old_regnal_year", "new_regnal_year", int)),
    rests_on=(),
    withdrawn=("no longer proposed: this entry's run no longer refutes its"
               " margin year by one decade digit"))

# The units re-dating moves the same three columns as the decade one, for the
# same reason, and keeps its own file so that `--revert --only units` undoes
# it without touching the decade repair of the day before.
UNITS = Ledger(
    UNITS_LEDGER, tuple(DATE_FIELDS),
    moves=DATES.moves,
    rests_on=(),
    withdrawn=("no longer proposed: this entry's margin year is no longer its"
               " run's year with the units digit misread the way its head"
               " figure is"))

# The undated repair moves four columns, and its originals are NULLs: an
# undated row has no date and no year. A CSV cannot write NULL, so "" stands
# for it in the file and `_cell` turns it back. It rests on the margin text
# its day was read from and on the leaf its page witness was read from.
HELD = Ledger(
    HELD_LEDGER, tuple(HELD_FIELDS),
    moves=(("entry_date", "old_entry_date", "new_entry_date", str),
           ("year", "old_year", "new_year", int),
           ("regnal_year", "old_regnal_year", "new_regnal_year", int),
           ("date_confidence", "old_date_confidence", "new_date_confidence",
            str)),
    rests_on=(("raw_date_text", "raw_date_text"), ("leaf", "leaf")),
    withdrawn=("no longer proposed: this entry is dated, or its page no"
               " longer prints the year its run's head gives its own day"))

# The hundreds-digit dating moves the undated repair's four columns, rests on
# the same two, and keeps its own file, so that `--revert --only hundreds`
# undoes it without touching the 235 dated on 2026-10-01.
HUNDREDS = Ledger(
    HUNDREDS_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or its page no"
               " longer prints its run's year with the hundreds digit"
               " misread, on a page printing one year"))

# The dating by a page year read on the scan moves the undated repair's four
# columns, rests on the same two, and keeps its own file, so that `--revert
# --only seen` undoes it without touching the 235 or the 469.
SEEN = Ledger(
    SEEN_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or the year its"
               " page prints, as read on the scan, is no longer the year its"
               " run's head gives its own day"))

# The dating by a page year the TSV MISREAD, read on the scan, moves the same
# four columns, rests on the same two, and keeps its own file, so that
# `--revert --only misread` undoes it without touching the 235, the 469 or
# the 351.
MISREAD = Ledger(
    MISREAD_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or the year its"
               " page prints, as read on the scan where the TSV reads"
               " another, is no longer the year its run's head gives its own"
               " day"))

# The dating by the year an IOWA volume's page prints in its text layer moves
# the same four columns, rests on the same two, and keeps its own file, so
# that `--revert --only iowa` undoes it without touching any other dating.
IOWA = Ledger(
    IOWA_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or the one year its"
               " page prints in the Iowa text is no longer the year its run's"
               " head gives its own day"))

# The dating by the year an IOWA page prints where its text layer reads none,
# read on the page PDF (`iowa_page_years_seen.csv`), moves the same four
# columns, rests on the same two, and keeps its own file, so that `--revert
# --only iowaseen` undoes it without touching the 279 the text dated.
IOWA_SEEN = Ledger(
    IOWA_SEEN_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or the year its"
               " Iowa page prints, as read on the page PDF where the text"
               " reads none, is no longer the year its run's head gives its"
               " own day"))

# The dating of an Iowa row whose opening letters stand on more than one page,
# placed on the ONE page where the line its opening begins on opens with its
# own margin day, moves the same four columns, rests on the same two, and
# keeps its own file, so that `--revert --only iowaday` undoes it without
# touching the rows the text or the PDF reading dated.
IOWA_DAY = Ledger(
    IOWA_DAY_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or it is no longer"
               " placed on one page by its own margin day on the line its"
               " opening begins on, or that page's one year is no longer the"
               " year its run's head gives its own day"))

# The dating of a row that placement puts on a page whose TEXT holds no margin
# year, by the year read on that page's PDF (`iowa_page_years_seen.csv`),
# moves the same four columns, rests on the same two, and keeps its own file,
# so that `--revert --only iowadayseen` undoes it without touching the rows
# `--only iowaday` or `--only iowaseen` dated.
IOWA_DAY_SEEN = Ledger(
    IOWA_DAY_SEEN_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or it is no longer"
               " placed on one page by its own margin day, or that page's"
               " year, read on its page PDF where the text reads none, is no"
               " longer the year its run's head gives its own day"))

# The dating of a row on a page printing two years, by the year in force at
# its own first line (`iowa_rows_seen.csv`), moves the same four columns,
# rests on the same two, and keeps its own file, so that `--revert --only
# iowatwo` undoes it without touching the rows the other Iowa datings dated.
IOWA_TWO = Ledger(
    IOWA_TWO_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or its page no"
               " longer prints two years, or the year in force at its own"
               " first line, read on the page PDF, is no longer the year its"
               " run's head gives its own day"))

# The dating of an Iowa row that stands BEFORE its volume's first row stating a
# regnal year, by that head's number and its page's one margin year, moves the
# same four columns, rests on the same two, and keeps its own file, so that
# `--revert --only iowafirst` undoes it without touching the rows the other
# Iowa datings dated.
IOWA_FIRST = Ledger(
    IOWA_FIRST_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or it no longer"
               " stands before its volume's first row stating a regnal"
               " year, or the one year its page prints in the Iowa text is"
               " no longer the year that head's number gives its own day"))

# The same dating for a row whose opening stands on more than one page, placed
# on the one page whose act line opens with its own margin day, keeps its own
# file, so that `--revert --only iowafirstday` undoes it alone.
IOWA_FIRST_DAY = Ledger(
    IOWA_FIRST_DAY_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or it no longer"
               " stands before its volume's first row stating a regnal"
               " year, or its own day no longer places it on one page, or"
               " the one year that page prints in the Iowa text is no longer"
               " the year that head's number gives its own day"))

# The same dating for a row on a page whose Iowa text holds no margin year,
# the page's one year read on its page PDF instead (iowa_page_years_seen.csv),
# keeps its own file, so that `--revert --only iowafirstseen` undoes it alone.
IOWA_FIRST_SEEN = Ledger(
    IOWA_FIRST_SEEN_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or it no longer"
               " stands before its volume's first row stating a regnal"
               " year, or no longer on one page whose text holds no margin"
               " year, or the year read on that page's PDF is no longer the"
               " year that head's number gives its own day"))

# The same dating for a row on a page printing two years, the year in force at
# its own first line read on its page PDF (iowa_rows_seen.csv), keeps its own
# file, so that `--revert --only iowafirsttwo` undoes it alone.
IOWA_FIRST_TWO = Ledger(
    IOWA_FIRST_TWO_LEDGER, tuple(HELD_FIELDS),
    moves=HELD.moves,
    rests_on=HELD.rests_on,
    withdrawn=("no longer proposed: this entry is dated, or it no longer"
               " stands before its volume's first row stating a regnal"
               " year, or no longer on one page printing two years, or the"
               " year read at its own first line is no longer one the page"
               " prints or the year that head's number gives its own day"))

# The dating of the same rows by the day the page PRINTS beside the row's own
# first line, where the text misread it (`July 12.` for `July 2.`), moves the
# margin text too: the row's day is the printed one, and the text's reading
# stays in the file as the original. So `raw_date_text` is a column it moves
# and not one it rests on, and the file names both.
PRINTED_FIELDS = ["entry_id", "slug", "volume_code", "reign", "leaf",
                  "page_number", "old_raw_date_text", "new_raw_date_text",
                  "page_year", "old_entry_date", "new_entry_date", "old_year",
                  "new_year", "old_regnal_year", "new_regnal_year",
                  "old_date_confidence", "new_date_confidence", "misread",
                  "status", "proposed_by", "decided_by", "note"]
IOWA_FIRST_PRINTED = Ledger(
    IOWA_FIRST_PRINTED_LEDGER, tuple(PRINTED_FIELDS),
    moves=(("raw_date_text", "old_raw_date_text", "new_raw_date_text",
            str),) + HELD.moves,
    rests_on=(("leaf", "leaf"),),
    withdrawn=("no longer proposed: this entry is dated, or it no longer"
               " stands before its volume's first row stating a regnal"
               " year on one page printing two years, or the day read"
               " beside its own first line on the page PDF is no longer one"
               " that head's number puts in the year at that line"))

# A ceiling, and exceeding it is an ERROR rather than a shorter list. 4,956 is
# what the served corpus of 2026-09-29 holds, and the whole class it is drawn
# from -- every row `etl.aalt.reader.settle_regnal_years` calls `refused` --
# is 6,704, which no run of this pass can legitimately exceed because every
# proposal is one of them. So the honest headroom is the size of that class
# and not a round number above the figure acted on. NOTHING is truncated:
# `proposals` raises TooManyToCorrect and the run processes zero rows.
MAX_CORRECTED = 6704

# The same kind of ceiling for the re-dating, and set the same way: AT the size
# of the class its proposals are drawn from. Every re-dating is one of the rows
# `_settled_by_its_run` outvotes, which is 123 on the served corpus of
# 2026-09-30, against 121 re-dated -- so no run can legitimately exceed it, and
# a breach means `reign_year_exact`, `_same_head` or the vote has changed
# meaning. NOTHING is truncated: `redate_proposals` raises TooManyToRedate.
MAX_REDATED = 123


class TooManyToCorrect(RuntimeError):
    """More entries want correcting than the class they are drawn from holds."""


class TooManyToRedate(RuntimeError):
    """More entries want re-dating than their run outvotes."""


# The same kind of ceiling for the dating of undated rows, set the same way:
# AT the size of the class its proposals are drawn from -- every UNDATED row
# whose figure its reign never had, in a run that settles, whose run's number
# gives its own day a date the calendar holds. That is `survey`'s `undated`,
# 1,832 on the served corpus of 2026-09-30, against 235 dated; every dating
# is one of them, so a breach means the class itself has changed meaning.
# NOTHING is truncated: `held_proposals` raises TooManyToDate and the run
# processes zero rows.
MAX_HELD = 1832


class TooManyToDate(RuntimeError):
    """More undated entries want a date than the class they are drawn from."""


# The same kind of ceiling for the units re-dating, set the same way: AT the
# size of the class its proposals are drawn from -- every dated row whose
# figure is more than one character from the number its own date implies, in
# a run that settles, whose margin year differs from the year the run gives
# its own day in the units digit and nowhere else. 258 on the served corpus of
# 2026-10-01, against 124 re-dated; every re-dating is one of them, so a
# breach means the class itself has changed meaning. NOTHING is truncated:
# `units_proposals` raises TooManyUnitsToRedate and the run processes zero
# rows.
MAX_UNITS = 258


class TooManyUnitsToRedate(RuntimeError):
    """More entries want a units-digit re-dating than the class they are from."""


# The same kind of ceiling for the hundreds-digit dating, set the same way: AT
# the size of the class its proposals are drawn from -- every undated row of
# `survey`'s `undated` whose own page prints ANOTHER year than the one its
# run's head gives its own day. 592 on the served corpus of 2026-11-10,
# against 478 whose page year differs in the hundreds digit alone. NOTHING is
# truncated: `hundreds_proposals` raises TooManyHundredsToDate.
MAX_HUNDREDS = 592


class TooManyHundredsToDate(RuntimeError):
    """More undated entries want a hundreds-digit dating than their class."""


# The same kind of ceiling for the dating by a page year read on the scan:
# AT the size of its class, every undated row of `survey`'s `undated` whose
# page prints no year the parser could read. 382 on the served corpus of
# 2026-11-17 (375 of them on a page the TSV reads no second year on).
# NOTHING is truncated: `seen_proposals` raises TooManySeenToDate.
MAX_SEEN = 382


class TooManySeenToDate(RuntimeError):
    """More undated entries want a page year read on the scan than their class."""


# And for the dating by a page year the TSV misread: AT the size of its class,
# every undated row of `survey`'s `undated` whose one-year page the TSV reads
# as another year than its run's, and not by the hundreds digit alone. 93 on
# the served corpus of 2026-11-18, on 11 leaves of 5 volumes. NOTHING is
# truncated: `misread_proposals` raises TooManyMisreadToDate.
MAX_MISREAD = 93


class TooManyMisreadToDate(RuntimeError):
    """More undated entries want a misread page year read on the scan than
    their class."""


# And for the dating by the year an Iowa page prints: AT the size of its
# class, every undated row of `survey`'s `undated` in an Iowa volume, which
# the undated repair refuses for want of a Tesseract page. 595 on the served
# corpus of 2026-11-19, in 10 volumes (93 of them brought by the Iowa ingest
# of 2026-11-18). NOTHING is truncated: `iowa_proposals` raises
# TooManyIowaToDate.
MAX_IOWA = 595


class TooManyIowaToDate(RuntimeError):
    """More undated Iowa entries want a date from their page than their class."""


# And for the Iowa page years read on the page PDF: AT the size of its class,
# every undated Iowa row the Iowa page reader refuses because its page's text
# holds no margin year. 171 on 37 pages of the served corpus of 2026-11-19.
# NOTHING is truncated: `iowa_seen_proposals` raises TooManyIowaSeenToDate.
MAX_IOWA_SEEN = 171


class TooManyIowaSeenToDate(RuntimeError):
    """More undated Iowa entries want a page year read on the PDF than their
    class."""


# And for the rows placed by their own day: AT the size of its class, every
# undated Iowa row the Iowa page reader refuses because its opening stands on
# more than one page. 79 on the served corpus of 2026-11-20. NOTHING is
# truncated: `iowa_day_proposals` raises TooManyIowaDayToDate.
MAX_IOWA_DAY = 79


class TooManyIowaDayToDate(RuntimeError):
    """More undated Iowa entries placed by their own day want a date than
    their class."""


# And for the rows placed by their own day on a page whose text holds no
# margin year: AT the size of its class, every undated Iowa row the day
# placement puts on such a page. 12 on the served corpus of 2026-11-21, after
# the 32 `--only iowaday` wrote (`e3v10` 5, `e3v11` 4, `h5v2` 2, `h6v1` 1).
# NOTHING is truncated: `iowa_day_seen_proposals` raises
# TooManyIowaDaySeenToDate.
MAX_IOWA_DAY_SEEN = 12


class TooManyIowaDaySeenToDate(RuntimeError):
    """More undated Iowa entries placed by their own day want a page year read
    on the PDF than their class."""


# The undated Iowa rows the four Iowa datings refuse because their page prints
# two years: AT the size of its class. 72 on the served corpus of 2026-11-21,
# after the 11 `--only iowadayseen` wrote: 52 found on one page whose text
# prints two years, 9 placed there by their own day, 10 on pages read on their
# PDF as printing two, and `e3v10-02188`. NOTHING is truncated:
# `iowa_two_proposals` raises TooManyIowaTwoToDate.
MAX_IOWA_TWO = 72


class TooManyIowaTwoToDate(RuntimeError):
    """More undated Iowa entries on two-year pages want the year at their own
    line than their class."""


# The undated Iowa rows that stand before their volume's first row stating a
# regnal year: AT the size of its class. 576 in 18 volumes on the served
# corpus of 2026-11-23 (`h6v1` 210, `e3v13` 90, `e3v12` 42, `e3v10` and
# `e3v14` 35 each, `e3v15` 34, ...), which no other Iowa dating can ask
# because `survey` walks only rows that state a regnal year. NOTHING is
# truncated: `iowa_first_proposals` raises TooManyIowaFirstToDate.
MAX_IOWA_FIRST = 576


class TooManyIowaFirstToDate(RuntimeError):
    """More undated Iowa entries before their volume's first head want a date
    than their class."""


# The undated Iowa rows before their volume's first head whose opening stands
# on more than one page of the text, or on none: AT the size of its class. 111
# on the served corpus of 2026-11-26 (`h6v1` 69, `e3v13` 12, `e3v12` 7,
# `e3v14` 4, `e3v4` 4, `h6v5` 4, ...). NOTHING is truncated:
# `iowa_first_day_proposals` raises TooManyIowaFirstDayToDate.
MAX_IOWA_FIRST_DAY = 111


class TooManyIowaFirstDayToDate(RuntimeError):
    """More undated Iowa entries before their volume's first head, placed by
    their own day, want a date than their class."""


# The undated Iowa rows before their volume's first head placed (by their
# opening, else by their own day) on a page whose text holds no margin year:
# AT the size of its class. 128 on 21 pages on the served corpus of 2026-11-26,
# after the 36 (119 by their opening, 9 by their own day; `e3v10` 20, `h6v1`
# 19, `r2v2` 18, `e3v12` 14, `e3v15` 12, `e3v11` 10, ...), and 5 more from
# 2026-11-27, when a confirmed reading came to govern a text reading another
# year (CPR 1354-58's page 1, `1364.` for `1354.`: `e3v10-00001` to `-00005`).
# NOTHING is truncated: `iowa_first_seen_proposals` raises
# TooManyIowaFirstSeenToDate.
MAX_IOWA_FIRST_SEEN = 133


class TooManyIowaFirstSeenToDate(RuntimeError):
    """More undated Iowa entries before their volume's first head, on a page
    whose text holds no year, want a date from the PDF reading than their
    class."""


# The undated Iowa rows before their volume's first head placed (by their
# opening, else by their own day) on a page printing two years: AT the size of
# its class. 117 on 18 pages on the served corpus of 2026-11-27, after the 128
# (90 by their opening, 27 by their own day; `h6v1` 97, `h4v4` 14, `e3v13`
# 6). NOTHING is truncated: `iowa_first_two_proposals` raises
# TooManyIowaFirstTwoToDate.
MAX_IOWA_FIRST_TWO = 117


class TooManyIowaFirstTwoToDate(RuntimeError):
    """More undated Iowa entries before their volume's first head, on a page
    printing two years, want a date from the year at their own line than
    their class."""


# The rows `iowa_first_two_proposals` refuses because the day read beside
# their own first line is not the day they carry (`_IOWA_TWO_ANOTHER_DAY`):
# AT the size of that class, 3 on the served corpus of 2026-11-28
# (`h4v4-00011`, `h6v1-00056`, `-00198`). NOTHING is truncated:
# `iowa_first_printed_proposals` raises TooManyIowaFirstPrintedToDate.
MAX_IOWA_FIRST_PRINTED = 3


class TooManyIowaFirstPrintedToDate(RuntimeError):
    """More undated Iowa entries before their volume's first head want a date
    from the day printed beside their own line than their class."""


def _differing_digits(a: int, b: int) -> list[int] | None:
    """Where two numbers differ, digit by digit; None when their lengths do."""
    a, b = str(a), str(b)
    if len(a) != len(b):
        return None
    return [i for i, (x, y) in enumerate(zip(a, b)) if x != y]


def _misread_glyph(recorded: int, true: int) -> str:
    """The first substitution between two numbers, in the form the evidence is
    counted in -- "3 read as 8" -- so a reader of a ledger can see at a glance
    whether a row belongs to the confusions this corpus is full of."""
    a, b = str(recorded), str(true)
    at = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)
    return f"{b[at]} read as {a[at]}"


def _decade_misread(printed: int, run_year: int) -> bool:
    """Is this margin year the run's year with its DECADE digit misread?

    The re-dating's conservatism filter, and each half is a constraint. ONE
    character, for the reason `_one_digit_misread` gives. The DECADE digit,
    because a disagreement in the units digit is also what a new roll or a
    regnal turnover produces -- the two Edward IV rows this pass leaves are a
    new roll, `23 EDWARD IV`, Membrane 1, whose `1483.` is right -- so it
    cannot say which number is misread. A decade cannot be a turnover: one
    head governs one regnal year, and a date ten years from its run can only
    be a misread figure."""
    return len(str(printed)) == 4 and _differing_digits(printed, run_year) == [2]


def _units_misread(printed: int, run_year: int, figure: int,
                   number: int) -> bool:
    """Is this margin year the run's year with its UNITS digit misread, by the
    very misreading that turned the run's number into this row's head figure?

    The units re-dating's conservatism filter. Three tests, and each one has a
    counter-example measured on the served corpus of 2026-10-01 that it is
    there to refuse:

      * ONE character, in the UNITS place, for the reasons `_one_digit_misread`
        and `_decade_misread` give.
      * TWO OR MORE YEARS out. A one-year disagreement is also what a regnal
        turnover produces -- a roll still in use for an act dated just after
        its anniversary, or a new roll its run swallowed -- and the head cannot
        tell the two apart, because a head names the ROLL and not the year an
        act on it is dated in. Measured against the reference text, kept as a
        private oracle only: of the one-year rows it could match, 55 print
        the margin year and 36 the run's. `blacgoog` leaf 52 prints `1442.` in
        plain type beside acts the run would date 1441.
      * THE SAME SUBSTITUTION in the head figure. Two or more years out is not
        enough on its own: in `close/ia_calendarofcloser09grea` 10 rows are
        five years from their run, and it is the RUN that is misread -- its
        sound majority, 28, is the 23 the page prints with a 3 read as 8, a
        number the reign did have -- and the oracle prints their margin year.
        Their figure's misreading (2 read as 9) is not their margin's (5 read
        as 0), so no single misreading explains both numbers. Where one does
        -- 87 for 37 over `1258.` for `1253.`, a 3 read as 8 twice -- the head
        and the margin of one page carry one fault, and the run, read off
        other pages, is the witness to what both should say."""
    return (len(str(printed)) == 4
            and _differing_digits(printed, run_year) == [3]
            and abs(printed - run_year) >= 2
            and _one_digit_misread(figure, number)
            and _misread_glyph(printed, run_year)
            == _misread_glyph(figure, number))


def _one_digit_misread(recorded: int, implied: int) -> bool:
    """Do these two numbers differ by exactly one substituted character?

    The conservatism filter, and the measured reason it is one and not two:
    for a two-digit number EVERY pair is within Hamming 2, so a rule
    admitting two substitutions would accept every candidate and the entry's
    own date -- the only evidence here -- would constrain nothing. Measured
    against a negative control, one substitution runs at 78.8% on this class
    and 18.9% on random pairs.

    A difference in LENGTH is refused rather than treated as a small edit: a
    digit gained ("3" read as "38", 224 rows under one head) is a different
    fault from a digit misread, and the OCR that produces it is a different
    OCR."""
    diff = _differing_digits(recorded, implied)
    return diff is not None and len(diff) == 1


def _same_head(a: int, b: int, a_ok: bool, b_ok: bool) -> bool:
    """Could these two recorded figures be two readings of ONE printed head?

    Equal figures obviously can. So can an impossible figure and the possible
    one a single character away from it, and THAT case is what makes this
    pass idempotent: once `--apply` has corrected part of a run from 85 to 35,
    the rows it refused still read 85, and a run keyed on the figure alone
    would split into fresh runs of 85 that then agree with themselves and get
    corrected on the next run -- exactly the 116 rows the guard exists to
    refuse. Grouping 85 with 35 reconstructs the original run without needing
    the ledger, because the repair only ever writes a number the reign has."""
    if a == b:
        return True
    if a_ok == b_ok:                  # both sound or both impossible: no pair
        return False
    return _one_digit_misread(a, b) if not a_ok else _one_digit_misread(b, a)


def _runs(rows: list, possible: dict) -> list[list]:
    """Split a volume's entries into the runs one printed head governs.

    A regnal figure is printed ONCE, on a running head, and governs every
    entry from there to the next head -- which is where `parse_volume`'s
    `latest()` puts it. So a maximal stretch of entries whose figures could be
    readings of one head is one head's reading of one number, and the
    corrections their dates imply have to agree. `etl.headrefusal.survey`
    states the same fact the other way round: "a run therefore ends at the
    next head and not at the next change of regnal year"."""
    out: list[list] = []
    for r in rows:
        n = r["regnal_year"]
        if out and _same_head(out[-1][-1]["regnal_year"], n,
                              possible[out[-1][-1]["id"]], possible[r["id"]]):
            out[-1].append(r)
        else:
            out.append([r])
    return out


def survey(conn: sqlite3.Connection) -> dict:
    """Every row carrying a regnal number no part of its reign ever had.

    Walks volume by volume in enrolment order, because the last test is about
    a RUN and not about a row: see `_settled_by_its_run`.

    Reports how much it saw, not only what it found: a walk that stopped
    matching would otherwise read as a corpus with nothing wrong with it.
    `rows walked` is every dated entry carrying a regnal year, which is
    477,615 on the served corpus, and `impossible` is the class this pass
    draws from, which was 6,707 across both of `etl.verify`'s regnal lines
    before either repair and is 1,753 after both (2026-09-30).

    `outvoted` holds the rows a run refused with the number it settled on,
    which is what `_redate` re-dates from; `redate` and `redate_left` are
    that repair's proposals and its refusals, by reason. `undated` holds the
    UNDATED rows of the class whose run settles, as (entry, the run's number,
    the date that number gives the entry's own day, the misread), and
    `undated_left` the ones refused before any page is consulted: see
    `_held_back`. Nothing here reads a page; `held_proposals` does."""
    conn.row_factory = sqlite3.Row
    seen = collections.Counter()
    act: list[dict] = []
    outvoted: list[tuple] = []
    far: list[tuple] = []
    undated: list[tuple] = []
    left: dict = collections.defaultdict(list)
    undated_left: dict = collections.defaultdict(list)
    units_left: dict = collections.defaultdict(list)
    heads: list[dict] = []
    heads_left: dict = collections.defaultdict(list)
    heads_far: list[dict] = []
    stated = stated_regnal_sql(conn, "e")    # never a year counted from the date
    for vol in conn.execute("SELECT id FROM volumes ORDER BY id"):
        rows = list(conn.execute(
            "SELECT e.id, e.slug, e.entry_date, e.year, e.month,"
            f" {stated} AS regnal_year, e.date_confidence, e.entry_order, e.leaf,"
            " e.page_number, e.raw_date_text, e.source_url,"
            " m.short_code AS reign, v.volume_code, vm.short_code AS vol_reign"
            " FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
            " JOIN volumes v ON v.id = e.volume_id"
            " LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            f" WHERE e.volume_id = ? AND {stated} IS NOT NULL"
            " ORDER BY e.entry_order, e.id", (vol["id"],)))
        if not rows:
            continue
        seen["volumes walked"] += 1
        # Whether the reign really has each recorded figure, beside the date
        # the entry carries. Computed once: `_runs` needs it to tell a sound
        # head from a misread one, and the classification below needs it too.
        possible, ymd = {}, {}
        for e in rows:
            iso = e["entry_date"]
            if iso and len(str(iso)) == 10:
                try:
                    ymd[e["id"]] = (int(iso[:4]), int(iso[5:7]), int(iso[8:10]))
                except ValueError:
                    pass
            y_m_d = ymd.get(e["id"])
            possible[e["id"]] = bool(
                e["reign"] and y_m_d
                and reigns.reign_year_exact(e["reign"], e["regnal_year"],
                                            y_m_d[1], y_m_d[2]) is not None)
        _bracketed(rows, ymd, heads, heads_left, seen, heads_far)
        for run in _runs(rows, possible):
            candidates: list[tuple] = []
            beyond: list = []         # more than one character from its date
            # Every member of the run votes on what its one head said. A
            # sound member votes with the figure it records; a member of the
            # class votes with the number its own date implies.
            votes: collections.Counter = collections.Counter()
            for e in run:
                reign, regnal = e["reign"], e["regnal_year"]
                y_m_d = ymd.get(e["id"])
                if not reign or not y_m_d or not reigns.regnal_start(reign, regnal):
                    continue
                y, mo, d = y_m_d
                seen["rows walked"] += 1
                # The class: a regnal number the reign never had.
                # `reign_year_exact` answers None for exactly that, and is the
                # same guard the parsers date by, so this pass and the ingest
                # agree about which rows these are without either of them
                # restating the test.
                if possible[e["id"]]:
                    votes[regnal] += 1
                    continue
                seen["impossible regnal number"] += 1
                if e["vol_reign"] and e["vol_reign"] != reign:
                    left["the entry's reign is not the reign its volume is a"
                         " calendar of, so the REIGN is the doubtful part and"
                         " a number implied by the date rests on it"
                         " (etl.verify says so)"].append(e["slug"])
                    continue
                implied = reigns.regnal_of_date(reign, y, mo, d)
                if implied is None:
                    left["the date lies in no regnal year of this reign at"
                         " all, so the reign or the date is wrong and not"
                         " only the number"].append(e["slug"])
                    continue
                if not _one_digit_misread(regnal, implied):
                    left["the recorded number and the one the date implies"
                         " differ by more than one character, and for a"
                         " two-digit number that admits every"
                         " candidate"].append(e["slug"])
                    beyond.append(e)
                    continue
                votes[implied] += 1
                candidates.append((e, implied))
            settled, odd = _settled_by_its_run(candidates, votes)
            act.extend(_proposal(e, n) for e, n in settled)
            for e, n, why, majority in odd:
                left[why].append(e["slug"])
                if majority is not None:
                    outvoted.append((e, n, majority))
            # A row too far from its own date to vote is still a member of
            # its run, and the run's number is what the units re-dating reads.
            majority = _settles(votes) if beyond else None
            for e in beyond:
                if majority is None:
                    units_left[EVEN if votes else _UNITS_NO_VOTE].append(
                        e["slug"])
                else:
                    far.append((e, majority))
            _held_back(run, votes, undated, undated_left, seen)
    redate, redate_left = _redate(outvoted)
    units, by_shape = _units(far)
    for why, slugs in by_shape.items():
        units_left[why].extend(slugs)
    return {"seen": seen, "act": act, "left": left, "outvoted": outvoted,
            "redate": redate, "redate_left": redate_left,
            "far": far, "units": units, "units_left": units_left,
            "undated": undated, "undated_left": undated_left,
            "heads": heads, "heads_left": heads_left, "heads_far": heads_far,
            "volumes": len({p["volume_code"] for p in act})}


def _settled_by_its_run(candidates: list[tuple],
                        votes: collections.Counter | None = None,
                        ) -> tuple[list, list]:
    """Keep only the correction a run's own dates agree on.

    -> (kept, refused), each refused row as (entry, implied, why, majority),
    where `majority` is the number the run settled on, or None when it could
    not settle at all. `_redate` reads the majority: it is what a refused
    row's date is re-derived from.

    THE GUARD THE CORRECTNESS GATE FOUND, and it is worth knowing why an
    entry-at-a-time rule was not enough. A head is one figure, so one number
    is right for the whole run; but the year each entry carries was read off
    the AD figure in ITS OWN page margin, and that figure is OCR too. Where
    one page's margin year was misread by a decade, its dates imply a regnal
    number ten years from its neighbours' and the rule would happily move
    those entries alone -- giving a single head two different readings, which
    no printed page can support.

    Measured on the served corpus of 2026-09-30: 123 of the 4,956 one-digit
    candidates are the minority of their run. **121 are exactly ten years
    from their run's majority, on 17 pages, and every one of those pages
    prints `125x.` or `135x.` in its margin where Tesseract read `126x.` or
    `136x.`** -- a 5 read as a 6, checked against the scan of all 17 on
    2026-09-30. `_redate` repairs those. The other 2 are one year out and are
    not a misread margin at all: `calendarpatentr12offigoog` leaf 360 is
    Membrane 1 of the 23 Edward IV roll and prints `1483.`, and its head `23`
    read as `28` is one character from the 22 before it, so the run swallowed
    a new roll. Their date is right and their figure is the misread part; the
    run cannot see that, so they are refused and left.

    `etl.verify.check_no_year_rests_on_a_contradicted_entry` is what caught
    this, by going red on `patent 1265`: entry
    `patent-ia_patentrollsreig00offigoog-04366`, dated 1265 in a run whose
    majority is dated 1255, was alone being moved from 89 to 49. It was
    written up at first as the same four digits transposed from a
    neighbour's 1256; the scan of its page prints `1255.`.

    The majority is not taken on weight alone. In all 13 disagreeing runs it
    is also the reading whose substitution is the better attested of the two
    in this corpus -- 3 read as 8 occurs 3,731 times against 103 for 4 read
    as 8, and 2 read as 9 1,028 times against 28 for 3 read as 9 -- so two
    independent signals choose the same number every time, which is why no
    threshold on the majority's size is needed. A run with NO single most
    common answer is refused whole.

    `votes` is the whole run's opinion and not only the candidates': an entry
    already recording a number its reign has votes with that number. After an
    `--apply` the corrected rows are exactly those entries, so the run goes on
    saying what it said and the refused rows go on being refused. That is what
    makes this pass idempotent, and it is not a nicety -- without it a second
    run would correct the rows the first one refused."""
    if not candidates:
        return [], []
    best = _settles(votes or collections.Counter(n for _, n in candidates))
    if best is None:
        return [], [(e, n, EVEN, None) for e, n in candidates]
    kept = [(e, n) for e, n in candidates if n == best]
    # ONE key, not one per run: the reason is the same reason, and
    # `etl.verify` prints these grouped, where "the run says 35" and "the run
    # says 38" read as two different findings when they are one.
    odd = [(e, n, "this entry's date implies a regnal number its own run"
                  " disagrees with, and a head is one figure, so the margin"
                  " year of this page, or the run's grouping of it, is what"
                  " was misread", best)
           for e, n in candidates if n != best]
    return kept, odd


EVEN = ("this run's dates are evenly split about what its one head said, so"
        " the run cannot settle itself")


def _settles(votes: collections.Counter) -> int | None:
    """The one number a run's members agree its head printed, or None.

    None when nobody voted, or when the two commonest answers tie: a head is
    one figure, and a run that cannot say which is no evidence of either."""
    ranked = votes.most_common(2)
    if not ranked or (len(ranked) > 1 and ranked[0][1] == ranked[1][1]):
        return None
    return ranked[0][0]


def _redate(outvoted: list[tuple]) -> tuple[list[dict], dict]:
    """The outvoted rows whose margin year their run refutes by one decade.

    -> (proposals, left). A row the run outvotes has two numbers against it:
    its head figure is impossible, and its date implies a figure the run
    disagrees with. So the evidence is the RUN -- the regnal year its
    majority settled on -- and the year that regnal year gives the entry's
    OWN month and day (`reigns.reign_year_exact`) is exactly one, so this is
    never a choice. It is accepted only where it differs from the margin
    year by one decade digit (`_decade_misread`): two readings of different
    printed things, the head and the margin, meeting at one glyph."""
    act, left = [], collections.defaultdict(list)
    for e, _, majority in outvoted:
        iso = e["entry_date"]
        printed, mo, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        run_year = reigns.reign_year_exact(e["reign"], majority, mo, d)
        if run_year is None:
            left["the regnal year the run settled on cannot hold this entry's"
                 " own month and day, so the two disagree about more than a"
                 " digit"].append(e["slug"])
        elif real_date(run_year, mo, d) is None:
            left[_NO_SUCH_DAY].append(e["slug"])
        elif _decade_misread(printed, run_year):
            act.append(_date_proposal(e, majority, run_year))
        elif _differing_digits(printed, run_year) == [3]:
            left["the margin year and the year the run gives differ only in"
                 " the units digit, which is what a new roll or a regnal"
                 " turnover also looks like, so the disagreement cannot say"
                 " which number is misread"].append(e["slug"])
        else:
            left["the margin year and the year the run gives differ in more"
                 " than one digit, so they are not one misread glyph"
                 ].append(e["slug"])
    return act, left


def _date_proposal(row: sqlite3.Row, majority: int, run_year: int) -> dict:
    """One row of the re-dating record: the date, the year and the figure.

    All three move together because here BOTH of the row's own numbers were
    misread -- the head figure and the margin year -- and the evidence is the
    run, so neither is left standing as evidence for the other. The page is
    carried so a human can open it: every one of these was checked against
    its scan, and the next one should be too.

    The new date is built by `real_date`, the parser's own builder, so that a
    row re-dated here holds a day the calendar has, exactly as a row the parser
    dated would. Both callers refuse a day the run's year lacks before they get
    here -- 29 February moved by ten years always lands in a common year -- so
    a None is a caller that forgot, and it is an error, not a date."""
    iso = row["entry_date"]
    new = real_date(run_year, int(iso[5:7]), int(iso[8:10]))
    if new is None:
        raise RuntimeError(f"{row['slug']}: {run_year} has no {iso[5:]}, and"
                           " the caller should have refused it")
    return {
        "entry_id": row["id"], "slug": row["slug"],
        "volume_code": row["volume_code"], "reign": row["reign"],
        "leaf": row["leaf"] if row["leaf"] is not None else "",
        "page_number": (row["page_number"]
                        if row["page_number"] is not None else ""),
        "old_entry_date": iso, "new_entry_date": new,
        "old_year": row["year"], "new_year": run_year,
        "old_regnal_year": row["regnal_year"], "new_regnal_year": majority,
        "misread": _misread_glyph(int(iso[:4]), run_year),
        "date_confidence": row["date_confidence"],
        "status": "proposed", "proposed_by": PROPOSER, "decided_by": "",
        "note": "",
    }


# A re-dating keeps the entry's own month and day and changes the year, so a
# 29 February can land in a year without one: ten years always does. The
# review of 2026-10-01 found that `reign_year_exact` never asks, and neither
# re-dating did either. No acted row of either ledger is a 29 February.
_NO_SUCH_DAY = ("the year the run gives has no such day -- a 29 February the"
                " re-dating would move into a common year -- so the date cannot"
                " be built as the parser would build it")

# Why a row too far from its own date for the number repair is left by the
# units re-dating too. ONE key per reason, so the report prints them grouped.
_UNITS_NO_VOTE = ("no member of its run carries a figure its reign had, or a"
                  " date to vote with, so the run's head says nothing")
_UNITS_NO_YEAR = ("the regnal year the run settled on cannot hold this entry's"
                  " own month and day, so the two disagree about more than a"
                  " digit")
_UNITS_AGREE = ("the margin year is the year the run gives its day, so only"
                " the head figure is wrong, by more than one character -- a"
                " different fault, and one no date settles")
_UNITS_ELSEWHERE = ("the margin year and the year the run gives differ in more"
                    " than one digit, or in a digit other than the units, so"
                    " they are not one misread glyph in the units")
_UNITS_ONE_YEAR = ("the margin year is one year from the year the run gives,"
                   " which is also what a regnal turnover or a new roll looks"
                   " like -- the head names the roll, not the year an act on it"
                   " is dated in -- so the disagreement cannot say which number"
                   " is misread")
_UNITS_TWO_FAULTS = ("the margin year's misread digit is not the one the head"
                     " figure's is, so no single misreading explains both"
                     " numbers, and the run itself may be the misread one")


def _units(far: list[tuple]) -> tuple[list[dict], dict]:
    """The far rows whose margin year their run refutes in the units digit.

    -> (proposals, left). `far` is every dated row whose figure is impossible
    and more than one character from the number its own date implies, with
    the number its run settled on. Those rows were the number repair's to
    refuse -- for a two-digit number, two substitutions admit every candidate
    -- and for most of them that is the end of it. But where the margin year
    was misread TOO, by the misreading that made the head figure impossible,
    the date implies a number two characters from the figure precisely
    because both of the row's own numbers carry one fault: `1258.` over 87
    Henry III, where the page prints `1253.` over 37, a 3 read as 8 twice.

    The run's number gives the entry's OWN month and day exactly one year
    (`reigns.reign_year_exact`), so this is never a choice. It is accepted
    only where `_units_misread` says that one misreading explains both
    numbers and the two years are too far apart for a turnover."""
    act, left = [], collections.defaultdict(list)
    for e, majority in far:
        iso = e["entry_date"]
        printed, mo, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        run_year = reigns.reign_year_exact(e["reign"], majority, mo, d)
        figure = e["regnal_year"]
        if run_year is None:
            why = _UNITS_NO_YEAR
        elif real_date(run_year, mo, d) is None:
            why = _NO_SUCH_DAY
        elif run_year == printed:
            why = _UNITS_AGREE
        elif _differing_digits(printed, run_year) != [3]:
            why = _UNITS_ELSEWHERE
        elif abs(printed - run_year) < 2:
            why = _UNITS_ONE_YEAR
        elif not _units_misread(printed, run_year, figure, majority):
            why = _UNITS_TWO_FAULTS
        else:
            act.append(_date_proposal(e, majority, run_year))
            continue
        left[why].append(e["slug"])
    return act, left


# Why an undated row of the class is left, before any page is consulted. ONE
# key per reason, so `etl.verify` and the report print them grouped.
_HELD_REIGN = ("the entry's reign is not the reign its volume is a calendar of,"
               " so the REIGN is the doubtful part (etl.verify says so)")
_HELD_MONTH = ("the stored month and the month the margin text states disagree,"
               " so the day is not one reading")
_HELD_YEAR = ("the entry carries a year but no date, so a date was withdrawn"
              " from it or its day was refused, and neither is this fault")
_HELD_NO_VOTE = ("no member of its run carries a date to vote with, so the"
                 " run's head says nothing")
_HELD_FAR = ("the recorded figure is more than one character from the number"
             " its run settled on, so it is not one misread head")
_HELD_DAY = ("the run's number gives its day no date the calendar holds -- a"
             " misread day such as 'March 38', which the parser refused too")
# ... and after it, by what the page says.
_HELD_NO_PAGE = ("no page of this volume is in the Tesseract cache, so there is"
                 " no second witness to consult")
_HELD_NOT_READ = ("the page's reading of this entry is not one the corpus holds"
                  " -- its text has changed since, or the parser now splits it"
                  " differently -- so its witness cannot be found, and is not"
                  " guessed")
_HELD_AMBIGUOUS = ("the page holds two readings of this entry under two"
                   " different printed years, so it cannot say which is this one")
_HELD_NO_YEAR = ("the page prints no year above this entry that the parser"
                 " could read, so there is one witness and not two")
_HELD_TWO_YEARS = ("the page prints more than one year, so the year in force"
                   " where its entry begins is not a witness to every act the"
                   " parser joined to it or split from it")
_HELD_ANOTHER = ("the page prints another year above this entry than the one"
                 " its run's head gives its own day, so the two witnesses"
                 " disagree and neither is taken")


def _held_back(run: list, votes: collections.Counter, undated: list,
               left: dict, seen: collections.Counter) -> None:
    """The run's UNDATED members whose figure its reign never had.

    -> appends (entry, the run's number, the date it gives the entry's own
    day, the misread) to `undated`, or a refusal to `left`. Reads nothing but
    the corpus: which year the entry's PAGE prints is `page_witness`'s.

    THE FAULT. `etl.aalt.parse_djvu` lets a margin year run up to thirty
    years ahead unconfirmed, so `1261.` misread for `1251.` is accepted, and
    the correct `1251.` on the next page is then a jump backwards that it
    holds as `pending_year`. That page has no same-page year, and wherever
    its head figure was impossible as well -- 85 Henry III -- its entries
    got no date at all. The day survives in `raw_date_text`, read by the
    same match and repair the parser used (`margin_month_day`).

    The run's settled number gives that day exactly one year
    (`reigns.reign_year_exact`), and the date is built by `real_date`, the
    parser's own builder, so a day the calendar cannot hold stays undated
    here exactly as it did there."""
    for e in run:
        if e["entry_date"]:
            continue                  # dated: the other two repairs' rows
        reign, figure = e["reign"], e["regnal_year"]
        md = margin_month_day(e["raw_date_text"])
        if not reign or md is None:
            continue                  # no day the margin states
        mo, d = md
        if reigns.reign_year_exact(reign, figure, mo, d) is not None:
            continue                  # a figure the reign had: not this fault
        seen["undated, impossible regnal number"] += 1
        settled = _settles(votes)
        if e["vol_reign"] and e["vol_reign"] != reign:
            why = _HELD_REIGN
        elif e["month"] is not None and e["month"] != mo:
            why = _HELD_MONTH
        elif e["year"] is not None:
            why = _HELD_YEAR
        elif settled is None:
            why = EVEN if votes else _HELD_NO_VOTE
        elif not _one_digit_misread(figure, settled):
            why = _HELD_FAR
        else:
            iso = real_date(reigns.reign_year_exact(reign, settled, mo, d),
                            mo, d)
            if iso is not None:
                undated.append((e, settled, iso,
                                _misread_glyph(figure, settled)))
                continue
            why = _HELD_DAY
        left[why].append(e["slug"])


def _readings(conn: sqlite3.Connection, ids: list[int]) -> dict:
    """{entry id: entry_text}, fetched for these rows only: the survey does
    not carry the text of 477,615 rows to use it on a few hundred."""
    out = {}
    for i in range(0, len(ids), 900):
        chunk = ids[i:i + 900]
        out.update(conn.execute(
            f"SELECT id, entry_text FROM entries WHERE id IN"
            f" ({','.join('?' * len(chunk))})", chunk).fetchall())
    return out


def page_witness(conn: sqlite3.Connection, undated: list, pages_for,
                 one_year_pages: bool = False) -> dict:
    """{entry id: (the year its own page prints above it, or None, why not)}.

    The page is read back from the Tesseract cache through the parser that
    read it in the first place, `parse_djvu._parse_pages`, which now records
    the year each page prints whether or not its window accepted it
    (`page_year`). Reading it any other way would be a second margin reader,
    and two readers of one margin are how a corpus comes to hold two opinions
    about one page. `pages_for(identifier)` hands over a volume's pages, or
    None when it has none; it is `ocr_tesseract.cached_pages` outside tests,
    which writes nothing and fetches nothing.

    An entry is found on its page by its leaf, its margin text and its whole
    reading, exactly. Measured on the served corpus of 2026-09-30, the
    parser's splitting has drifted since these volumes were read -- 6,414
    entries out of `patentrollsreig00offigoog` against the 6,460 it was
    ingested from -- and 6,358 of those 6,460 align exactly, so a reading
    that no longer matches is refused rather than matched by position.
    `split=True` because these volumes were read with act splitting on:
    over all 17 volumes holding the class, it matches more rows than off.

    `one_year_pages=True` refuses an entry whose page prints more than one
    year (`_HELD_TWO_YEARS`). The year recorded is the one in force where
    the parsed entry BEGINS, and every act split from it or merged into it
    inherits it: leaf 86 of CPR 1340-43 prints `1340.`, `1341.` and `1340.`
    again, Tesseract set the whole margin column ahead of the body, and all
    13 acts on the leaf came out carrying `Jan. 4` under 1341, Christmas
    1340 among them. Found by the review of `etl.regnalturnover --reign`;
    the passes that called this before it keep their meaning."""
    rows_of = collections.defaultdict(list)
    for e, *_ in undated:
        rows_of[ia_identifier(e["source_url"])].append(e)
    text = _readings(conn, [e["id"] for e, *_ in undated])
    out = {}
    for ident, rows in rows_of.items():
        pages = pages_for(ident) if ident else None
        if pages is None:
            out.update((e["id"], (None, _HELD_NO_PAGE)) for e in rows)
            continue
        read = collections.defaultdict(set)
        printed = collections.defaultdict(set)
        for r in _parse_pages(pages, ident, rows[0]["vol_reign"]
                              or rows[0]["reign"], split=True):
            key = (r["leaf"], r["raw_date_text"], r["entry_text"])
            read[key].add(r["page_year"])
            printed[key].update(r.get("page_years") or ())
        for e in rows:
            key = (e["leaf"], e["raw_date_text"], text[e["id"]])
            years = read.get(key)
            if not years:
                out[e["id"]] = (None, _HELD_NOT_READ)
            elif len(years) > 1:
                out[e["id"]] = (None, _HELD_AMBIGUOUS)
            elif one_year_pages and len(printed[key]) > 1:
                out[e["id"]] = (None, _HELD_TWO_YEARS)
            else:
                year = next(iter(years))
                out[e["id"]] = (year, None if year else _HELD_NO_YEAR)
    return out


def _date_held(undated: list, witness: dict) -> tuple[list[dict], dict]:
    """The undated rows whose page and run name the SAME year.

    -> (proposals, left). Equal, and not one glyph apart: the page year is
    the second witness, and a page whose margin was itself misread -- 597 of
    the class print `1351.` or `1950.` for `1251.` -- is a witness that has
    to be read again, by a human with the scan, before it can count."""
    act, left = [], collections.defaultdict(list)
    for e, n, iso, misread in undated:
        page_year, why = witness[e["id"]]
        if why is None and page_year != int(iso[:4]):
            why = _HELD_ANOTHER
        if why:
            left[why].append(e["slug"])
        else:
            act.append(_held_proposal(e, n, iso, page_year, misread))
    return act, left


# Refused by the hundreds-digit dating, beside the undated repair's reasons.
_HUNDREDS_SAME = ("the page prints the very year its run's head gives its own"
                  " day: the undated repair's to date (--only undated), not"
                  " this one's")
_HUNDREDS_NOT = ("the page prints another year than its run's, and not by its"
                 " hundreds digit alone: a decade, a units digit or two digits"
                 " apart is a misread witness no rule here reads")


def _hundreds_misread(printed: int, run_year: int) -> bool:
    """Is this page year the run's year with its HUNDREDS digit misread?

    The hundreds-digit dating's one test, and the argument is the decade
    repair's, a place further left: a disagreement in the units digit is also
    what a new roll or a regnal turnover produces, so it cannot say which
    number is misread; a disagreement of a hundred years cannot be either,
    because no reign is a hundred years long. The tens and units still agree,
    and the run, read off other pages, is the witness to the rest.

    Licensed by the scans, as the decade rule was, and only then written:
    on 2026-11-10 the 478 undated rows whose page year differs from their
    run's in the hundreds digit alone sit on 48 leaves of 8 volumes, and the
    margin year was cropped from every one of the 48. 47 print the run's year
    and the OCR misread it (`1254.` read `1954.`, `1251.` read `1351.`,
    `1302.` read `1802.`, `1303.` read `1503.`); the 48th, leaf 494 of
    `calendarofcloser10grea` (Close Rolls 1354-60), prints `1258.` beside
    acts of 1358 -- the book's own misprint, read right -- and is no less a
    year a hundred out. The ledger says what was read."""
    return (len(str(printed)) == 4
            and _differing_digits(printed, run_year) == [1])


def _date_hundreds(undated: list, witness: dict) -> tuple[list[dict], dict]:
    """The undated rows whose page prints their run's year, hundreds misread.

    -> (proposals, left). The row is `_held_proposal`'s, whose `page_year`
    is the year as READ, so the file states its own evidence, and whose note
    names the misread digit. A page printing its run's year exactly is the
    undated repair's, and is left to it rather than dated twice."""
    act, left = [], collections.defaultdict(list)
    for e, n, iso, misread in undated:
        page_year, why = witness[e["id"]]
        run_year = int(iso[:4])
        if why is None and page_year == run_year:
            why = _HUNDREDS_SAME
        elif why is None and not _hundreds_misread(page_year, run_year):
            why = _HUNDREDS_NOT
        if why:
            left[why].append(e["slug"])
            continue
        p = _held_proposal(e, n, iso, page_year, misread)
        p["note"] = (f"the page prints {page_year} for {run_year}:"
                     f" {_misread_glyph(page_year, run_year)} in the"
                     " hundreds digit")
        act.append(p)
    return act, left


# Refused by the dating from a page year read on the scan.
_SEEN_TSV = ("the TSV reads a year on this page, so the undated or the"
             " hundreds-digit repair judges it, not this one")
_SEEN_UNREAD = ("the year at the head of this page's margin has not been read"
                " on its scan (page_years_seen.csv holds no confirmed row for"
                " its leaf)")
_SEEN_REFUSED = ("the page was read on its scan and refused there: it prints"
                 " more than one year, so the year above an act on it is not"
                 " one witness to all of them")
_SEEN_ANOTHER = ("the page prints another year on its scan than the one its"
                 " run's head gives its own day, so the two witnesses disagree"
                 " and neither is taken")


def read_page_years(path: str | None = None) -> dict:
    """{(identifier, leaf): (status, printed)}, from `page_years_seen.csv`.

    One row a LEAF, not an entry: what the head of its margin prints, read on
    a crop of the scan in the cache because Tesseract read the year as
    `14438` (`1443.`, the stop read as 8), `12538.` (`1253.`) or nothing.
    `confirmed` with one year means every other token on the page with a
    year's digits was looked at and is body text; `rejected` names a page
    printing two years. A missing file reads as no row, so a corpus checked
    anywhere else dates nothing by it and says why."""
    path = path or SEEN_PAGES
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {(r["identifier"], int(r["leaf"])):
                (r["status"].strip(), r["printed"].strip())
                for r in csv.DictReader(f)}


def _date_seen(undated: list, witness: dict,
               seen: dict) -> tuple[list[dict], dict]:
    """The undated rows whose page's year, unread by Tesseract and read on
    the scan, is the year their run's head gives their own day.

    -> (proposals, left). The undated repair's rule exactly -- two printed
    witnesses, EQUAL -- with the second read off the scan where the TSV has
    none. The scan is the witness and not the writer: the date is the run's,
    built by `real_date`, and a page read as another year, or as two, dates
    nothing. Only rows the page witness refuses for want of a year are asked;
    a page whose TSV reads a year is the other repairs' to judge."""
    act, left = [], collections.defaultdict(list)
    for e, n, iso, misread in undated:
        _, why = witness[e["id"]]
        run_year = int(iso[:4])
        if why is None:
            why = _SEEN_TSV
        elif why == _HELD_NO_YEAR:
            status, printed = seen.get(
                (ia_identifier(e["source_url"]), e["leaf"]), ("", ""))
            if status == "rejected":
                why = _SEEN_REFUSED
            elif status != "confirmed":
                why = _SEEN_UNREAD
            elif not (printed.isdigit() and len(printed) == 4):
                why = _SEEN_REFUSED
            elif int(printed) != run_year:
                why = _SEEN_ANOTHER
            else:
                why = None
        if why:
            left[why].append(e["slug"])
            continue
        p = _held_proposal(e, n, iso, run_year, misread)
        p["note"] = (f"the page prints {run_year}., read on its scan"
                     " (page_years_seen.csv); the TSV reads no year there")
        act.append(p)
    return act, left


# Refused by the dating from a page year the TSV misread, read on the scan.
_MISREAD_NO_TSV = ("the TSV reads no year on this page: the dating from a page"
                   " year read on the scan judges it (--only seen), not this"
                   " one")
_MISREAD_HUNDREDS = ("the TSV reads its run's year with the hundreds digit"
                     " misread: the hundreds-digit dating's (--only"
                     " hundreds), not this one's")
_MISREAD_UNREAD = ("the TSV reads another year on this page than its run's"
                   " head gives its own day, and the page has not been read on"
                   " its scan (page_years_seen.csv holds no confirmed row for"
                   " its leaf), so which of the two is misread is not known")


def _date_misread(undated: list, witness: dict,
                  seen: dict) -> tuple[list[dict], dict]:
    """The undated rows whose page's year, MISREAD by Tesseract and read on
    the scan, is the year their run's head gives their own day.

    -> (proposals, left). The seen dating's rule, two printed witnesses
    EQUAL, asked of the rows that rule leaves to the other repairs because
    the TSV reads a year there: another year than the run's, and not by the
    hundreds digit alone. Such a disagreement says only that one of the two
    numbers is misread. A units or a decade digit is also what a new roll, a
    turnover or a misread head leaves, so the TSV's reading decides nothing
    and the scan decides which: a page read printing its run's year dates
    the row by its run, and a page read printing any other year dates
    nothing.

    Measured on the served corpus of 2026-11-18: 93 rows on 11 leaves, and
    the head of every margin read on its scan. 9 print the run's year where
    the TSV read another (`1305.` read `1895.`, `1303.` read `1808.`,
    `1252.` read `1959.`, and `1252.` read `1253.`, a 2 read as 3); 2 print
    the year the TSV read. Leaf 364 of CPR 1476-85 prints `1483.` over days
    of April to June that its run, 22 Edward IV, puts in 1482: they fall
    after Edward IV's death, and are refused."""
    act, left = [], collections.defaultdict(list)
    for e, n, iso, misread in undated:
        page_year, why = witness[e["id"]]
        run_year = int(iso[:4])
        if why == _HELD_NO_YEAR:
            why = _MISREAD_NO_TSV
        elif why is None and page_year == run_year:
            why = _HUNDREDS_SAME
        elif why is None and _hundreds_misread(page_year, run_year):
            why = _MISREAD_HUNDREDS
        elif why is None:
            status, printed = seen.get(
                (ia_identifier(e["source_url"]), e["leaf"]), ("", ""))
            if status == "rejected":
                why = _SEEN_REFUSED
            elif status != "confirmed":
                why = _MISREAD_UNREAD
            elif not (printed.isdigit() and len(printed) == 4):
                why = _SEEN_REFUSED
            elif int(printed) != run_year:
                why = _SEEN_ANOTHER
        if why:
            left[why].append(e["slug"])
            continue
        p = _held_proposal(e, n, iso, run_year, misread)
        p["note"] = (f"the page prints {run_year}., read on its scan"
                     f" (page_years_seen.csv); the TSV reads {page_year}")
        act.append(p)
    return act, left


def _held_proposal(row: sqlite3.Row, n: int, iso: str, page_year: int,
                   misread: str) -> dict:
    """One row of the record: the four columns that move, and both witnesses.

    `page_year` is the year the page prints and `new_year` the one the run
    gives; they are equal by construction, and both are written so that the
    file states its own evidence. The originals of an undated row are NULLs,
    written "" -- `_cell` reads them back as NULL. `date_confidence` becomes
    "inferred", which is what the parser gives a date it read off a margin."""
    return {
        "entry_id": row["id"], "slug": row["slug"],
        "volume_code": row["volume_code"], "reign": row["reign"],
        "leaf": row["leaf"] if row["leaf"] is not None else "",
        "page_number": (row["page_number"]
                        if row["page_number"] is not None else ""),
        "raw_date_text": row["raw_date_text"], "page_year": page_year,
        "old_entry_date": "", "new_entry_date": iso,
        "old_year": "", "new_year": int(iso[:4]),
        "old_regnal_year": row["regnal_year"], "new_regnal_year": n,
        "old_date_confidence": row["date_confidence"],
        "new_date_confidence": "inferred",
        "misread": misread,
        "status": "proposed", "proposed_by": PROPOSER, "decided_by": "",
        "note": "",
    }


def _proposal(row: sqlite3.Row, implied: int) -> dict:
    """One row of the recovery record, with both numbers and the misread.

    `misread` names the substitution in the form the evidence is counted in
    ("3 read as 8"), so a reader of the file can see at a glance whether a
    correction belongs to the confusions this corpus is full of or is a
    one-off that deserves a look."""
    old, reign = row["regnal_year"], row["reign"]
    was, now = reigns.regnal_start(reign, old), reigns.regnal_start(reign, implied)
    return {
        "entry_id": row["id"], "slug": row["slug"],
        "volume_code": row["volume_code"], "reign": reign,
        "entry_date": row["entry_date"],
        "old_regnal_year": old, "new_regnal_year": implied,
        "old_regnal_began": f"{was[0]}-{was[1]:02d}-{was[2]:02d}" if was else "",
        "new_regnal_began": f"{now[0]}-{now[1]:02d}-{now[2]:02d}" if now else "",
        "misread": _misread_glyph(old, implied),
        "date_confidence": row["date_confidence"],
        "status": "proposed", "proposed_by": PROPOSER, "decided_by": "",
        "note": "",
    }


def _walked(got: dict) -> None:
    """Refuse to report nothing as nothing.

    An empty list has two meanings and they are not the same: every misread
    numeral has already been corrected, or the walk has stopped seeing the
    corpus. The second is the failure `CLAUDE.md` names -- a check that
    matched nothing and read as a pass."""
    if not got["seen"]["rows walked"]:
        raise RuntimeError(
            "no entry in this corpus carries both a date and a regnal year"
            " the reign can place, so nothing could have been judged. The"
            " served corpus of 2026-09-29 walks 477,615. Either this is a"
            " fixture, or the query has stopped matching. Refusing to report"
            " 0 proposals as if there were nothing to do.")


def _sorted(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda p: (p["volume_code"], int(p["entry_id"])))


def proposals(conn: sqlite3.Connection, got: dict | None = None) -> list[dict]:
    """The regnal numbers this pass would correct."""
    got = got or survey(conn)
    _walked(got)
    rows = got["act"]
    if len(rows) > MAX_CORRECTED:
        raise TooManyToCorrect(
            f"{len(rows)} entries want correcting and the ceiling is"
            f" {MAX_CORRECTED}, which is the size of the whole class they are"
            " drawn from -- every row settle_regnal_years calls `refused` on"
            " the served corpus of 2026-09-29. Exceeding it means"
            " regnal_of_date, reign_year_exact or regnal_start has changed"
            " meaning; re-measure it and move MAX_CORRECTED deliberately"
            " rather than rewriting the difference in silence.")
    return _sorted(rows)


def redate_proposals(conn: sqlite3.Connection,
                     got: dict | None = None) -> list[dict]:
    """The margin years this pass would re-date, from their run's head."""
    got = got or survey(conn)
    _walked(got)
    rows = got["redate"]
    if len(rows) > MAX_REDATED:
        raise TooManyToRedate(
            f"{len(rows)} entries want re-dating and the ceiling is"
            f" {MAX_REDATED}, which is every row the run guard outvoted on"
            " the served corpus of 2026-09-30. Exceeding it means"
            " reign_year_exact, _same_head or the vote has changed meaning;"
            " re-measure it and move MAX_REDATED deliberately rather than"
            " re-dating the difference in silence.")
    return _sorted(rows)


def units_proposals(conn: sqlite3.Connection,
                    got: dict | None = None) -> list[dict]:
    """The margin years this pass would re-date by their units digit."""
    got = got or survey(conn)
    _walked(got)
    rows = got["units"]
    if len(rows) > MAX_UNITS:
        raise TooManyUnitsToRedate(
            f"{len(rows)} entries want a units-digit re-dating and the ceiling"
            f" is {MAX_UNITS}, which is every row too far from its own date"
            " whose margin year differs from its run's year in the units digit"
            " alone, on the served corpus of 2026-10-01. Exceeding it means"
            " reign_year_exact, _same_head or the vote has changed meaning;"
            " re-measure it and move MAX_UNITS deliberately rather than"
            " re-dating the difference in silence.")
    return _sorted(rows)


def held_proposals(conn: sqlite3.Connection, got: dict,
                   pages_for) -> list[dict]:
    """The undated entries this pass would date, from their page and their run.

    `got` is `survey`'s, and its `held_left` is filled with every refusal of
    the class, before the page and after it, so the report and the ceiling
    see one list. `pages_for` is how a volume's pages are read back -- see
    `page_witness`."""
    _walked(got)
    act, after = _date_held(got["undated"],
                            page_witness(conn, got["undated"], pages_for))
    got["held_left"] = collections.defaultdict(list)
    for refused in (got["undated_left"], after):
        for why, slugs in refused.items():
            got["held_left"][why].extend(slugs)
    if len(act) > MAX_HELD:
        raise TooManyToDate(
            f"{len(act)} undated entries want a date and the ceiling is"
            f" {MAX_HELD}, which is the whole class they are drawn from on the"
            " served corpus of 2026-09-30. Exceeding it means margin_month_day,"
            " reign_year_exact, _same_head or the vote has changed meaning;"
            " re-measure it and move MAX_HELD deliberately rather than dating"
            " the difference in silence.")
    return _sorted(act)


def hundreds_proposals(conn: sqlite3.Connection, got: dict,
                       pages_for) -> list[dict]:
    """The undated entries whose page prints their run's year with its
    hundreds digit misread, dated by their run.

    The page is read through `page_witness` with `one_year_pages=True`: the
    year recorded for an entry is the one in force where the parsed entry
    BEGINS, and on a page printing two years an act split from it inherits
    the wrong one (`etl.regnalturnover --reign` found it on leaf 86 of CPR
    1340-43). The undated repair of 2026-10-01 asked the page for an EQUAL
    year and kept its reading; this one asks less of the digits, so it asks
    more of the page. Its refusals are `got["hundreds_left"]`."""
    _walked(got)
    act, left = _date_hundreds(got["undated"],
                               page_witness(conn, got["undated"], pages_for,
                                            one_year_pages=True))
    got["hundreds_left"] = left
    if len(act) > MAX_HUNDREDS:
        raise TooManyHundredsToDate(
            f"{len(act)} undated entries want a hundreds-digit dating and the"
            f" ceiling is {MAX_HUNDREDS}, which is every undated row whose page"
            " prints another year than its run's, on the served corpus of"
            " 2026-11-10. Exceeding it means margin_month_day,"
            " reign_year_exact, _same_head or the vote has changed meaning;"
            " re-measure it and move MAX_HUNDREDS deliberately rather than"
            " dating the difference in silence.")
    return _sorted(act)


def seen_proposals(conn: sqlite3.Connection, got: dict, pages_for,
                   path: str | None = None) -> list[dict]:
    """The undated entries whose page's year, read on the scan, is the year
    their run's head gives their own day.

    The page is read through `page_witness` with `one_year_pages=True`, as
    the hundreds-digit dating reads it, so a page on which the TSV reads two
    years is refused before the scan is asked. `path` is the reading
    (`page_years_seen.csv` by default). Its refusals are `got["seen_left"]`."""
    _walked(got)
    act, left = _date_seen(got["undated"],
                           page_witness(conn, got["undated"], pages_for,
                                        one_year_pages=True),
                           read_page_years(path))
    got["seen_left"] = left
    if len(act) > MAX_SEEN:
        raise TooManySeenToDate(
            f"{len(act)} undated entries want a date from a page year read on"
            f" the scan and the ceiling is {MAX_SEEN}, which is every undated"
            " row whose page prints no year the parser could read, on the"
            " served corpus of 2026-11-17. Exceeding it means the page witness"
            " or the vote has changed meaning; re-measure it and move MAX_SEEN"
            " deliberately rather than dating the difference in silence.")
    return _sorted(act)


def misread_proposals(conn: sqlite3.Connection, got: dict, pages_for,
                      path: str | None = None) -> list[dict]:
    """The undated entries whose page's year, misread by the TSV and read on
    the scan, is the year their run's head gives their own day.

    The page is read through `page_witness` with `one_year_pages=True`, as
    the two datings before it read it. `path` is the reading
    (`page_years_seen.csv` by default). Its refusals are
    `got["misread_left"]`."""
    _walked(got)
    act, left = _date_misread(got["undated"],
                              page_witness(conn, got["undated"], pages_for,
                                           one_year_pages=True),
                              read_page_years(path))
    got["misread_left"] = left
    if len(act) > MAX_MISREAD:
        raise TooManyMisreadToDate(
            f"{len(act)} undated entries want a date from a misread page year"
            f" read on the scan and the ceiling is {MAX_MISREAD}, which is"
            " every undated row whose one-year page the TSV reads as another"
            " year than its run's, not by the hundreds digit alone, on the"
            " served corpus of 2026-11-18. Exceeding it means the page witness"
            " or the vote has changed meaning; re-measure it and move"
            " MAX_MISREAD deliberately rather than dating the difference in"
            " silence.")
    return _sorted(act)


# The Iowa volumes have no Tesseract page: their entries were read from
# `pdftotext` of each printed page, and that text layer is the page reader.
IOWA_PREFIX = "patent/ia_iowa_"
# A year in the margin is a year at the start of a line, before the body's
# indent, with its stop: "   1335.           Membrane 32—cont." heads page 83
# of CPR 1334-38. `etl.aalt.reader._YEAR_HEAD_RE` wants the year ALONE on its
# line, and on these pages a membrane heading or an act shares it.
_MARGIN_YEAR_RE = re.compile(r"(?m)^[ \t]{0,12}(1[0-5]\d\d)[ \t]*[.,:;]")
_YEARISH_RE = re.compile(r"(?<!\d)(1[0-5]\d\d)(?!\d)")
# How far from the margin's year another year-like token may be and still be
# a margin year the pattern above did not read as one. Every other token on
# the 68 pages that print the run's year, measured 2026-11-19, is 165 to 232
# years away (a recited grant) or 3 to 11 (a misread or a second margin
# year), and the near ones refuse their page.
_NEAR_YEARS = 40
# The letters of an act's opening that find it on its page, and the fewest
# that may: "Grant to" alone opens hundreds of acts.
_OPENING, _OPENING_MIN = 40, 25

_IOWA_NO_TEXT = ("no text of this Iowa volume is on this machine, so there is"
                 " no page to read")
_IOWA_SHORT = ("the entry's reading is too short to find on one page by its"
               " opening letters")
_IOWA_PAGES = ("the entry's opening letters stand on more than one page of"
               " the volume's text, or on none, so its page is not known")
_IOWA_NEAR = ("the page holds another year-like token near the year its"
              " margin prints, which may be a second margin year misread")
_IOWA_OPENS_DATED = ("the entry's own reading opens with a margin date the"
                     " reader did not take (`Eeb, 3.`), so the day it carries"
                     " is the act above's and not its own")
# A margin date the reader's `_DATE_RE` did not take, left at the head of the
# act it stands beside: a capitalised word of a month's length, a day, a stop.
# The independent review of 2026-11-19 read `patent-ia_iowa_e3v3-00685` on its
# scan: page 88 prints `Feb. 3. Roxburgh.` beside the Heslarton licence, the
# text reads `Eeb, 3.`, and the row carries the mortmain confirmation's
# `March 10.` above it. Of the 595 undated Iowa rows this pass asks, it is
# the only one whose reading opens so; of all 58,110 Iowa rows, 33.
_OPENS_WITH_A_DATE_RE = re.compile(
    r"^\W{0,3}[A-Z][A-Za-z]{1,5}[.,:;]?\s{0,3}\d{1,2}\s{0,2}[.,:;]")


def _letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def iowa_text(volume_code: str, texts: str | None = None) -> str | None:
    """The text of an Iowa volume, or None where this machine holds none.

    `patent/ia_iowa_e3v3` is `iowa_e3v3.txt` under `texts` (IOWA_TEXTS)."""
    name = volume_code.split("/ia_", 1)[-1]
    path = os.path.join(texts or IOWA_TEXTS, f"{name}.txt")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def iowa_page_witness(conn: sqlite3.Connection, undated: list,
                      text_for) -> tuple[dict, dict]:
    """({entry id: (the one year its page prints, or None, why not)},
    {entry id: its page}), for undated rows of the Iowa volumes.

    `text_for(volume_code)` hands over the volume's text, or None. A page is
    the text between two form-feed pairs, and page N is mostly `p{N:04d}.pdf`
    of the volume's page PDFs (582 pages and 582 PDFs for CPR 1334-38), but
    not always: CPR 1422-29's text page N is p(N+1). An entry is
    found on its page by the first letters of its reading, letters only, so
    a line break or a hyphen does not hide it: on exactly one page, or it is
    refused. The page's year is every year printed in its margin
    (`_MARGIN_YEAR_RE`), and it must be ONE: a page printing two years is
    refused, as the Tesseract datings refuse it, and so is a page holding
    another year-like token within `_NEAR_YEARS` of it, which may be a
    second margin year the pattern did not read."""
    by_vol = collections.defaultdict(list)
    for e, *_ in undated:
        by_vol[e["volume_code"]].append(e)
    reading = _readings(conn, [e["id"] for e, *_ in undated])
    out, page_of = {}, {}
    for code, rows in by_vol.items():
        text = text_for(code)
        if text is None:
            out.update((e["id"], (None, _IOWA_NO_TEXT)) for e in rows)
            continue
        pages, starts, stream = _iowa_pages(text)
        for e in rows:
            if _OPENS_WITH_A_DATE_RE.match(reading[e["id"]] or ""):
                out[e["id"]] = (None, _IOWA_OPENS_DATED)
                continue
            key = _letters(reading[e["id"]] or "")[:_OPENING]
            if len(key) < _OPENING_MIN:
                out[e["id"]] = (None, _IOWA_SHORT)
                continue
            hits = {bisect.bisect_right(starts, m.start()) - 1
                    for m in re.finditer(re.escape(key), stream)}
            if len(hits) != 1:
                out[e["id"]] = (None, _IOWA_PAGES)
                continue
            n = hits.pop()
            page_of[e["id"]] = n + 1
            out[e["id"]] = _iowa_page_year(pages[n])
    return out, page_of


def _iowa_pages(text: str) -> tuple[list[str], list[int], str]:
    """(pages, where each page's letters start, every page's letters as one
    stream), the index both Iowa page readers find an opening in."""
    pages = text.split("\f\f")
    stream, starts = [], []
    at = 0
    for page in pages:
        starts.append(at)
        letters = _letters(page)
        stream.append(letters)
        at += len(letters)
    return pages, starts, "".join(stream)


def _iowa_page_year(page: str) -> tuple[int | None, str | None]:
    """(the one year an Iowa page prints in its margin, None), or (None, why
    not): no year, two years, or a year-like token near the margin's."""
    printed = {int(m.group(1)) for m in _MARGIN_YEAR_RE.finditer(page)}
    if not printed:
        return None, _HELD_NO_YEAR
    if len(printed) > 1:
        return None, _HELD_TWO_YEARS
    year = next(iter(printed))
    near = {int(m.group(1)) for m in _YEARISH_RE.finditer(page)} - {year}
    if any(abs(y - year) <= _NEAR_YEARS for y in near):
        return None, _IOWA_NEAR
    return year, None


def iowa_proposals(conn: sqlite3.Connection, got: dict,
                   text_for) -> list[dict]:
    """The undated Iowa entries whose page prints the year their run's head
    gives their own day.

    The undated repair's rule exactly, two printed witnesses EQUAL, with the
    page read from the Iowa text layer where the Tesseract datings read the
    cache: the regnal number the run settled on (`_held_back`) gives the
    entry's own day one year, and its page's margin prints one year. The
    page alone is no witness to every act on it: page 320 of CPR 1358-61
    prints only `1359.` at its head and carries acts of January 1360 below.
    It is the two AGREEING that dates a row, and those January rows, whose
    run gives 1360, are refused. Only
    rows of the Iowa volumes are asked, so no row is the business of two
    datings. Its refusals are `got["iowa_left"]`.

    Measured on the served corpus of 2026-11-19: the undated repair settles
    595 Iowa rows and refuses every one for want of a Tesseract page. Of the
    93 the Iowa ingest of 2026-11-18 brought, 68 sit under heads of CPR
    1334-38 read `0 EDWARD III.` between heads read `9` (page 83 prints
    `1335.` beside membrane 32), and 25 under heads of CPR 1258-66 read `60`
    between heads read `50`."""
    _walked(got)
    rows = [u for u in got["undated"]
            if (u[0]["volume_code"] or "").startswith(IOWA_PREFIX)]
    witness, page_of = iowa_page_witness(conn, rows, text_for)
    act, left = _date_held(rows, witness)
    got["iowa_left"] = left
    got["iowa_asked"] = len(rows)
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        p["note"] = (f"page {p['page_number']} of the Iowa text prints"
                     f" {p['page_year']}. in its margin, and no other year")
    if len(act) > MAX_IOWA:
        raise TooManyIowaToDate(
            f"{len(act)} undated Iowa entries want a date from their page and"
            f" the ceiling is {MAX_IOWA}, which is every undated Iowa row the"
            " undated repair settles, on the served corpus of 2026-11-19."
            " Exceeding it means the run, the vote or the page reader has"
            " changed meaning; re-measure it and move MAX_IOWA deliberately"
            " rather than dating the difference in silence.")
    return _sorted(act)


_IOWA_SEEN_TEXT = ("the Iowa text reads a year on this page, so the dating by"
                   " the Iowa text (--only iowa) judges it, not this one")
_IOWA_SEEN_UNREAD = ("the year at the head of this page's margin has not been"
                     " read on its page PDF (iowa_page_years_seen.csv holds no"
                     " confirmed row for it)")
_IOWA_SEEN_REFUSED = ("the page was read on its PDF and refused there: it"
                      " prints more than one year, so the year above an act"
                      " on it is not one witness to all of them")


def read_iowa_page_years(path: str | None = None) -> dict:
    """{(volume_code, page): (status, printed)}, from
    `iowa_page_years_seen.csv`.

    One row a PAGE of an Iowa volume, `page` the page of the volume's TEXT
    (the pages `iowa_page_witness` counts) and `pdf` the page PDF that was
    read for it: what the head of its margin prints, read on a crop of that
    PDF because the text layer read the year as `1856.`, `I860.`, `1047`,
    `13S2.` or not at a line's start. `confirmed` with one year means the
    whole margin column was read and prints no other year; `rejected` names
    a page printing two. A row that names no PDF counts as unread.

    The text's page N is not always `p{N:04d}.pdf`: in CPR 1422-29 (`h6v1`)
    it is p(N+1), a page the text skipped, and a reading keyed by the PDF's
    number would have answered for the page before it (the independent
    review of 2026-11-19). So `pdf` is the file whose own text layer is the
    text's page, by word overlap (`pdf_text_overlap`), and the key is the
    text's page. A missing file reads as no row, so a corpus checked
    anywhere else dates nothing by it and says why."""
    path = path or IOWA_SEEN_PAGES
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {(r["volume_code"].strip(), int(r["page"])):
                (r["status"].strip() if (r.get("pdf") or "").strip() else "",
                 r["printed"].strip())
                for r in csv.DictReader(f)}


def iowa_seen_proposals(conn: sqlite3.Connection, got: dict, text_for,
                        path: str | None = None) -> list[dict]:
    """The undated Iowa entries whose page's year, which their text does not
    hold, is read on the page PDF as the year their run's head gives their own
    day.

    The dating by the Iowa text (`iowa_proposals`) exactly, the same page
    reader finding each entry on ONE page by its opening letters, with the
    second witness read off the page PDF where the text layer holds no margin
    year: `--only seen`'s way for the Tesseract leaves. The scan is the
    witness and not the writer: the date is the run's, and a page read as
    another year, or as two, dates nothing. Only rows the page reader refuses
    for want of a year are asked; a page whose text reads a year is
    `--only iowa`'s to judge. `path` is the reading
    (`iowa_page_years_seen.csv` by default). Its refusals are
    `got["iowa_seen_left"]`.

    Measured on the served corpus of 2026-11-19, after the 279: 171 rows on
    37 pages whose text holds no margin year (`e3v10` 80, `e3v11` 26, `h3v3`
    18, `h5v2` 15, `r2v2` 14, `h6v1` 9, `r2v6` 7, `e3v3` 1, `h3v5` 1). All 37
    heads were read on 300 dpi crops and every margin column whole: 34 print
    one year, 3 print two (`e3v10` p364 prints `1355.` beside an act of
    November among acts of 1356)."""
    _walked(got)
    rows = [u for u in got["undated"]
            if (u[0]["volume_code"] or "").startswith(IOWA_PREFIX)]
    witness, page_of = iowa_page_witness(conn, rows, text_for)
    seen = read_iowa_page_years(path)
    asked = {}
    for e, *_ in rows:
        year, why = witness[e["id"]]
        if why is None:
            why = _IOWA_SEEN_TEXT
        elif why == _HELD_NO_YEAR:
            status, printed = seen.get(
                (e["volume_code"], page_of[e["id"]]), ("", ""))
            if status == "rejected":
                why = _IOWA_SEEN_REFUSED
            elif status != "confirmed":
                why = _IOWA_SEEN_UNREAD
            elif not (printed.isdigit() and len(printed) == 4):
                why = _IOWA_SEEN_REFUSED
            else:
                year, why = int(printed), None
        asked[e["id"]] = (year, why)
    act, left = _date_held(rows, asked)
    got["iowa_seen_left"] = left
    got["iowa_seen_asked"] = len(rows)
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        p["note"] = (f"page {p['page_number']} of the Iowa volume prints"
                     f" {p['page_year']}. at the head of its margin and no"
                     " other year, read on its page PDF"
                     " (iowa_page_years_seen.csv); the text reads no year"
                     " there")
    if len(act) > MAX_IOWA_SEEN:
        raise TooManyIowaSeenToDate(
            f"{len(act)} undated Iowa entries want a date from a page year"
            f" read on the page PDF and the ceiling is {MAX_IOWA_SEEN}, which"
            " is every undated Iowa row whose page's text holds no margin"
            " year, on the served corpus of 2026-11-19. Exceeding it means"
            " the run, the vote or the page reader has changed meaning;"
            " re-measure it and move MAX_IOWA_SEEN deliberately rather than"
            " dating the difference in silence.")
    return _sorted(act)


# Refused by the dating of a row placed by its own day.
_IOWA_DAY_ONE_PAGE = ("the entry's opening stands on one page, so the dating"
                      " by the Iowa text (--only iowa or iowaseen) judges it,"
                      " not this one")
_IOWA_DAY_NO_PAGE = ("the entry's opening letters stand on no page of the"
                     " volume's text")
_IOWA_DAY_NO_DAY = ("the entry carries no margin month and day to find on the"
                    " line its opening begins on")
_IOWA_DAY_HELD_WHY = ("its page, read on the scan, prints another margin day"
                      " beside the act than the one the text gave it"
                      " (iowa_day_held.csv)")
_IOWA_DAY_NOT_LONGEST = ("the one page whose act line opens with the entry's own"
                         " day is not where its reading runs on longest: a"
                         " same-day act with the same opening on another"
                         " page")
_IOWA_DAY_NOT_ONE = ("the line the entry's opening begins on opens with its"
                     " own margin day on more than one of the pages its"
                     " opening stands on, or on none, so its page is not"
                     " known")
# The row's own margin day, as the reader took it: a month's letters and a day.
_OWN_DAY_RE = re.compile(r"([A-Za-z]{3,})\W*(\d{1,2})(?!\d)")


class IowaDayHeldUnreadable(RuntimeError):
    """`iowa_day_held.csv` lacks its `slug` or `status` column."""


def read_iowa_day_held(path: str | None = None) -> frozenset:
    """The slugs held back from the day dating: every row of
    `iowa_day_held.csv` but one `rejected` or `withdrawn`. A missing file
    holds nothing; a file whose header lacks `slug` or `status` (a byte-order
    mark, a spreadsheet's capitals) is refused, never read as holding
    nothing. A ledger row marked `rejected` cannot hold a row back, because
    `write_ledger` proposes it again: the proposer must read the hold."""
    path = path or IOWA_DAY_HELD
    if not os.path.exists(path):
        return frozenset()
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not {"slug", "status"} <= set(reader.fieldnames or ()):
            raise IowaDayHeldUnreadable(
                f"{path} has no slug and status columns: {reader.fieldnames}")
        return frozenset(r["slug"].strip() for r in reader
                         if (r["status"] or "").strip()
                         not in ("rejected", "withdrawn"))


def _day_line_re(raw_date_text: str | None) -> re.Pattern | None:
    """A line that opens with the row's own margin day, before the body's
    indent: `Nov. 9.` for a row the reader took as `Nov. 9.`.

    The calendar prints an act's margin date level with its first line, and
    `pdftotext -layout` keeps the two on one line (page 448 of CPR 1422-29:
    `Nov. 9.        Writ of aid for Giles Seyntlowe,`). The day must end at
    its stop, so `Jan. 2.` is not `Jan. 28.`. None where the row carries no
    month and day."""
    m = _OWN_DAY_RE.match((raw_date_text or "").strip())
    if not m:
        return None
    month, day = re.escape(m.group(1)[:3].lower()), int(m.group(2))
    return re.compile(rf"(?i)^[ \t]{{0,14}}{month}[a-z]*\W{{0,3}}{day}\s*[.,]")


def iowa_rows_read(path: str | None = None) -> dict:
    """{slug: (volume_code, text page, (month, day))}: the CONFIRMED readings
    of `iowa_rows_seen.csv` (`regnalturnover.read_iowa_rows`, a slug read
    twice two ways being rejected there), each with the margin day it reads
    beside the entry's own first line (`read_iowa_row_days`). A reading not
    confirmed, naming no page, or reading no day is none. `iowa_day_witness`
    places a row by it where the text cannot."""
    from etl.regnalturnover import read_iowa_row_days, read_iowa_rows
    lines, days = read_iowa_rows(path), read_iowa_row_days(path)
    return {slug: (code, page, days[slug])
            for slug, (status, code, page, _year) in lines.items()
            if status == "confirmed" and page is not None and slug in days}


def _placed_by_its_reading(e, code: str, read: dict | None, at: list,
                           starts: list, runs: dict, longest: int, on: set,
                           own_day) -> int | None:
    """The page (0-based) a confirmed reading of the row's own first line on
    its page PDF names, for a row the day test places on several pages or on
    none (`_IOWA_DAY_NOT_ONE`), or None.

    The reading must name this volume; read the row's own margin day (a
    misread day is `--only iowafirstprinted`'s, not a placement); name a page
    whose line opens with that day where the text has any such page; and name
    the ONE page whose occurrence of the opening runs on with the row's whole
    reading longest (so one of the pages its opening stands on), so the text
    and the scan agree on the page. CPR 1422-29's first pages
    print the council's inspeximus and "The like of letters patent, dated 12
    June, 1 Henry V" beside `Dec. 15.` on up to eight pages each; only the
    name in the act (Hampstede, Socurman, Bolron) tells them apart, and it
    was read on the scan (2026-11-28)."""
    if not read or e["slug"] not in read:
        return None
    r_code, r_page, r_day = read[e["slug"]]
    n = r_page - 1
    if r_code != code or r_day != own_day:
        return None
    if on and n not in on:
        return None
    longest_pages = {bisect.bisect_right(starts, a) - 1 for a in at
                     if runs[a] == longest}
    return n if longest_pages == {n} else None


def iowa_day_witness(conn: sqlite3.Connection, undated: list,
                     text_for, held: frozenset = frozenset(),
                     read: dict | None = None, how: dict | None = None
                     ) -> tuple[dict, dict]:
    """({entry id: (the one year its page prints, or None, why not)},
    {entry id: its page}), for the undated rows of the Iowa volumes whose
    opening letters stand on MORE THAN ONE page of the text.

    `iowa_page_witness` refuses such a row (`_IOWA_PAGES`). Here it is placed
    on the ONE page where the line its opening begins on opens with its own
    margin day (`_day_line_re`): a formula opening (`To the escheator`) can
    stand on sixteen pages, but the act's own date is printed beside its own
    first line. The day found anywhere else on a page does not place it. A
    row whose opening stands on one page is the other Iowa datings', so no
    row is the business of two. And the one page the day places it on must
    hold an occurrence whose text runs on with the row's reading LONGEST: a
    same-day act with the same formula opening on another page must not win
    where the true page indents its date past the test's 14 spaces (the independent review of 2026-11-20
    found 69 of 6,070 rows on two or more pages placed so, `e3v10-00352`
    among them). A row `held` (`iowa_day_held.csv`) is refused. The page's
    year is then read as `iowa_page_witness` reads it (`_iowa_page_year`).

    `read` (`iowa_rows_read`), where a caller passes it, places a row the day
    test places on several pages or none on the page a confirmed reading of
    its own first line names (`_placed_by_its_reading`), and `how` records
    each such row as "read". Only the datings of the rows before a volume's
    first head pass it (2026-11-28: 35 of the 36 such rows were read on their
    page PDFs, each found by a name in its act); the datings of rows with a
    run do not, so a reading moves none of them."""
    by_vol = collections.defaultdict(list)
    for e, *_ in undated:
        by_vol[e["volume_code"]].append(e)
    reading = _readings(conn, [e["id"] for e, *_ in undated])
    out, page_of = {}, {}
    for code, rows in by_vol.items():
        text = text_for(code)
        if text is None:
            out.update((e["id"], (None, _IOWA_NO_TEXT)) for e in rows)
            continue
        pages, starts, stream = _iowa_pages(text)
        lines = {}                  # page -> (its lines, each line's letters'
        for e in rows:              # offset within the page's letters)
            if e["slug"] in held:
                out[e["id"]] = (None, _IOWA_DAY_HELD_WHY)
                continue
            if _OPENS_WITH_A_DATE_RE.match(reading[e["id"]] or ""):
                out[e["id"]] = (None, _IOWA_OPENS_DATED)
                continue
            key = _letters(reading[e["id"]] or "")[:_OPENING]
            if len(key) < _OPENING_MIN:
                out[e["id"]] = (None, _IOWA_SHORT)
                continue
            at = [m.start() for m in re.finditer(re.escape(key), stream)]
            hits = {bisect.bisect_right(starts, a) - 1 for a in at}
            if not hits:
                out[e["id"]] = (None, _IOWA_DAY_NO_PAGE)
                continue
            if len(hits) == 1:
                out[e["id"]] = (None, _IOWA_DAY_ONE_PAGE)
                continue
            own = _day_line_re(e["raw_date_text"])
            if own is None:
                out[e["id"]] = (None, _IOWA_DAY_NO_DAY)
                continue
            own_day = margin_month_day(e["raw_date_text"])
            whole = _letters(reading[e["id"]] or "")
            runs = {a: len(os.path.commonprefix(
                [whole, stream[a:a + len(whole)]])) for a in at}
            longest = max(runs.values())
            on, longest_on = set(), set()
            for a in at:
                n = bisect.bisect_right(starts, a) - 1
                if n not in lines:
                    page_lines, offs, o = pages[n].split("\n"), [], 0
                    for line in page_lines:
                        offs.append(o)
                        o += len(_letters(line))
                    lines[n] = (page_lines, offs)
                page_lines, offs = lines[n]
                line = page_lines[bisect.bisect_right(offs, a - starts[n]) - 1]
                if own.match(line):
                    on.add(n)
                    if runs[a] == longest:
                        longest_on.add(n)
            if len(on) != 1:
                n = _placed_by_its_reading(e, code, read, at, starts, runs,
                                           longest, on, own_day)
                if n is None:
                    out[e["id"]] = (None, _IOWA_DAY_NOT_ONE)
                    continue
                on, longest_on = {n}, {n}
                if how is not None:
                    how[e["id"]] = "read"
            if on != longest_on:
                out[e["id"]] = (None, _IOWA_DAY_NOT_LONGEST)
                continue
            n = on.pop()
            page_of[e["id"]] = n + 1
            out[e["id"]] = _iowa_page_year(pages[n])
    return out, page_of


def iowa_day_proposals(conn: sqlite3.Connection, got: dict,
                       text_for, held_path: str | None = None) -> list[dict]:
    """The undated Iowa entries whose opening stands on more than one page,
    placed by their own margin day on the line it begins on, whose page
    prints the year their run's head gives their own day.

    The Iowa dating's rule exactly (`iowa_proposals`), two printed witnesses
    EQUAL, with the page found by `iowa_day_witness` where the opening alone
    cannot find it. Measured on the served corpus of 2026-11-20: 79 undated
    Iowa rows stand on 2 to 57 pages (`e3v3-01042` on 57, the independent
    review measured); 55 are placed on one page by their own day, and 33 of those sit on a page printing one year, the year their run
    gives their own day. Its refusals are `got["iowa_day_left"]`."""
    _walked(got)
    rows = [u for u in got["undated"]
            if (u[0]["volume_code"] or "").startswith(IOWA_PREFIX)]
    witness, page_of = iowa_day_witness(conn, rows, text_for,
                                        held=read_iowa_day_held(held_path))
    act, left = _date_held(rows, witness)
    got["iowa_day_left"] = left
    got["iowa_day_asked"] = len(rows)
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        p["note"] = (f"its opening stands on more than one page of the Iowa"
                     f" text, and only on page {p['page_number']} of the text"
                     f" does the"
                     f" line it begins on open with its own margin day; that"
                     f" page prints {p['page_year']}. in its margin, and no"
                     f" other year")
    if len(act) > MAX_IOWA_DAY:
        raise TooManyIowaDayToDate(
            f"{len(act)} undated Iowa entries placed by their own day want a"
            f" date from their page and the ceiling is {MAX_IOWA_DAY}, which"
            " is every undated Iowa row whose opening stands on more than"
            " one page, on the served corpus of 2026-11-20. Exceeding it"
            " means the run, the vote or the page reader has changed"
            " meaning; re-measure it and move MAX_IOWA_DAY deliberately"
            " rather than dating the difference in silence.")
    return _sorted(act)


# Refused by the dating of a row placed by its own day, by the PDF reading.
_IOWA_DAY_SEEN_TEXT = ("the Iowa text reads a year on the page the row's own"
                       " day places it on, so the dating by that text"
                       " (--only iowaday) judges it, not this one")


def iowa_day_seen_proposals(conn: sqlite3.Connection, got: dict, text_for,
                            path: str | None = None,
                            held_path: str | None = None) -> list[dict]:
    """The undated Iowa entries placed by their own margin day on a page whose
    text holds no margin year, where that page's year, read on its page PDF,
    is the year their run's head gives their own day.

    `--only iowaday`'s placement (`iowa_day_witness`: the ONE page where the
    line the row's opening begins on opens with its own margin day, the
    reading running on longest there, the hold read) with `--only
    iowaseen`'s second witness (`iowa_page_years_seen.csv`, the page's
    margin read on a crop of the PDF named for the text's page). Nothing is
    new but the pairing: the scan is the witness and not the writer, the
    date is the run's, and a page not read, read as two years, or read as
    another year than the run gives dates nothing. Only rows the placement
    puts on a page whose text holds no year are asked; a placed page whose
    text reads a year is `--only iowaday`'s, a row on one page `--only
    iowa`'s or `iowaseen`'s, so no row is the business of two. `path` is
    the reading, `held_path` the hold. Its refusals are
    `got["iowa_day_seen_left"]`.

    Measured on the served corpus of 2026-11-21, after the 32 `--only
    iowaday` wrote: 12 rows placed on a page whose text holds no year, on
    pages all read on 2026-11-19 (`e3v10` 5, `e3v11` 4, `h5v2` 2, `h6v1`
    1). 11 sit on a page read as one year, the year their run gives their
    day; `e3v10-02188` sits on p364, which prints `1355.` beside an act of
    November among acts of 1356, so it dates nothing."""
    _walked(got)
    rows = [u for u in got["undated"]
            if (u[0]["volume_code"] or "").startswith(IOWA_PREFIX)]
    witness, page_of = iowa_day_witness(conn, rows, text_for,
                                        held=read_iowa_day_held(held_path))
    seen = read_iowa_page_years(path)
    asked = {}
    for e, *_ in rows:
        year, why = witness[e["id"]]
        if why is None:
            why = _IOWA_DAY_SEEN_TEXT
        elif why == _HELD_NO_YEAR:
            status, printed = seen.get(
                (e["volume_code"], page_of[e["id"]]), ("", ""))
            if status == "rejected":
                why = _IOWA_SEEN_REFUSED
            elif status != "confirmed":
                why = _IOWA_SEEN_UNREAD
            elif not (printed.isdigit() and len(printed) == 4):
                why = _IOWA_SEEN_REFUSED
            else:
                year, why = int(printed), None
        asked[e["id"]] = (year, why)
    act, left = _date_held(rows, asked)
    got["iowa_day_seen_left"] = left
    got["iowa_day_seen_asked"] = len(rows)
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        p["note"] = (f"its opening stands on more than one page of the Iowa"
                     f" text, and only on page {p['page_number']} of the text"
                     f" does the line it begins on open with its own margin"
                     f" day; that page prints {p['page_year']}. at the head"
                     " of its margin and no other year, read on its page PDF"
                     " (iowa_page_years_seen.csv); the text reads no year"
                     " there")
    if len(act) > MAX_IOWA_DAY_SEEN:
        raise TooManyIowaDaySeenToDate(
            f"{len(act)} undated Iowa entries placed by their own day want a"
            f" date from a page year read on the page PDF and the ceiling is"
            f" {MAX_IOWA_DAY_SEEN}, which is every undated Iowa row the day"
            " placement puts on a page whose text holds no margin year, on"
            " the served corpus of 2026-11-21. Exceeding it means the run,"
            " the vote, the placement or the page reader has changed"
            " meaning; re-measure it and move MAX_IOWA_DAY_SEEN deliberately"
            " rather than dating the difference in silence.")
    return _sorted(act)


_IOWA_TWO_ONE = ("its page does not print two years, so another Iowa dating"
                 " judges it (--only iowa, iowaseen, iowaday or iowadayseen),"
                 " not this one")
_IOWA_TWO_UNREAD = ("its page prints two years and the entry's own first line"
                    " has not been read on the page PDF (iowa_rows_seen.csv"
                    " holds no confirmed row for it on that page)")
_IOWA_TWO_REJECTED = ("iowa_rows_seen.csv reads the entry's own first line on its"
                      " page and rejects it as a witness to the row: the row runs"
                      " on past a year mark the text lost, or the line was read"
                      " twice two ways, or no year was read (its note says"
                      " which), or the year it records is not the last of its"
                      " own year marks printed at or above its line")
_IOWA_TWO_ANOTHER_DAY = ("iowa_rows_seen.csv reads beside the entry's own first"
                         " line another margin day than the one it carries, or"
                         " none, so the line is another act's or the day is"
                         " misread: read the day on the scan and repair it"
                         " first")
_IOWA_TWO_NOT_PRINTED = ("iowa_rows_seen.csv reads the entry's own first line"
                         " under a year its page is not read as printing")
_IOWA_TWO_SPANS = ("its own text holds another year its page prints, with its"
                   " stop, and words after it, so the row runs on past a year"
                   " mark and holds acts of both years: no one year is its"
                   " own")
_IOWA_TWO_REPAIRED = ("its stored margin day is not the day it would be dated"
                      " by (`Jan. 80.` read as 30): a repaired day is written"
                      " only after its page is read on the scan, as"
                      " etl.julianleap writes it")
# The first figure a margin date holds, its day as the OCR read it.
_RAW_DAY_RE = re.compile(r"\d{1,2}")
# What may follow another margin year at the END of a row's text: nothing, or
# the membrane heading printed with it. The reader reads the year line printed
# over the NEXT act's date into the row above (`Thomas Cobbyld. 1359.` closes
# `e3v11-01917`, and page 315 prints `1359.` over the next act's `Dec. 3.`;
# `... of the household. 1427. MEMBRANE23.` closes `h6v1-02348`), so such a
# tail marks where the row stops, not an act of that year inside it.
_NEXT_ACTS_YEAR_RE = re.compile(r"\s*(?:membrane\s*\S{0,4}\s*)?", re.I)


def _runs_past_a_year(text: str, year: int, printed: set) -> bool:
    """True where the row's text holds another year its page prints, with its
    stop, and anything but a membrane heading after it: the reader joined
    acts printed below that year mark to the row (`e3v11-01933`: `... in the
    hanaper. 1359. NOT.21. Pardon to Edmund de la Bec...`)."""
    for other in printed - {year}:
        for m in re.finditer(rf"(?<!\d){other}\.(?!\d)", text):
            if not _NEXT_ACTS_YEAR_RE.fullmatch(text[m.end():]):
                return True
    return False


def iowa_two_proposals(conn: sqlite3.Connection, got: dict, text_for,
                       path: str | None = None, seen_path: str | None = None,
                       held_path: str | None = None) -> list[dict]:
    """The undated Iowa entries on a page printing TWO years, where the year
    in force at the entry's own first line is the year their run's head gives
    their own day.

    Every Iowa dating refuses such a page whole (`_HELD_TWO_YEARS`, or
    `_IOWA_SEEN_REFUSED` where the year was read on the PDF), because the
    year at the head of the page is not every act's. The editors print a
    margin year where the date's year changes, so an act's year is the last
    one printed at or above its own first line: on page 315 of CPR 1358-61,
    `1359.` heads the margin, `1360.` stands over `Jan. 16.`, `1359.` over
    `Dec. 3.` and `1360.` again over `Jan. 20.`. That year is read off the
    page PDF's word boxes and looked at on a crop, one row an entry
    (`iowa_rows_seen.csv`, `etl.regnalturnover --iowa`'s reading of dated
    rows on such pages), and it must EQUAL the year the entry's run gives its
    own day, the undated repair's rule (`_date_held`).

    The entry is placed as the other datings place it: on the one page its
    opening letters stand on (`iowa_page_witness`), else on the one page
    whose act line opens with its own margin day (`iowa_day_witness`, the
    hold read). The reading must name that volume and page, a year the
    page prints, and beside the line the day the row carries
    (`_reads_another_day`). A row whose own text holds another year the page prints,
    with its stop, runs on past a year mark (the reader joined acts below
    it), so it dates nothing (`h3v5-02134`, 2026-11-21), unless that year
    only closes its text, the next act's mark (`_runs_past_a_year`); and a
    row whose
    stored day is a repaired misread (`80` for 30) dates nothing here.
    A page of one year is another dating's, so no row is the business of
    two. `path` is the row reading, `seen_path` the page reading,
    `held_path` the hold. Its refusals are `got["iowa_two_left"]`.

    Measured on the served corpus of 2026-11-21, after the 11 `--only
    iowadayseen` wrote: 72 rows on 13 pages; 50 placed on their PDF by their
    own day and the body words level with it and looked at on crops of all 9
    of their pages; 48 dated, `e3v11-01933` running on past a year mark and
    `e3v12-01980` (`Dec. 30.` under `1362.`, its run giving 1363) refused."""
    from etl.regnalturnover import read_iowa_row_days, read_iowa_rows
    _walked(got)
    rows = [u for u in got["undated"]
            if (u[0]["volume_code"] or "").startswith(IOWA_PREFIX)]
    one, one_page = iowa_page_witness(conn, rows, text_for)
    day, day_page = iowa_day_witness(conn, rows, text_for,
                                     held=read_iowa_day_held(held_path))
    seen = read_iowa_page_years(seen_path)
    lines = read_iowa_rows(path)
    days = read_iowa_row_days(path)
    reading = _readings(conn, [e["id"] for e, *_ in rows])
    pages: dict = {}
    asked, page_of = {}, {}
    for e, n, iso, misread in rows:
        code = e["volume_code"]
        why, page = one[e["id"]][1], one_page.get(e["id"])
        if why == _IOWA_PAGES:
            why, page = day[e["id"]][1], day_page.get(e["id"])
        if why == _HELD_TWO_YEARS:
            if code not in pages:
                pages[code] = _iowa_pages(text_for(code))[0]
            printed = {int(m.group(1)) for m in
                       _MARGIN_YEAR_RE.finditer(pages[code][page - 1])}
        elif (why == _HELD_NO_YEAR
              and seen.get((code, page), ("",))[0] == "rejected"):
            printed = {int(y) for y in seen[(code, page)][1].split()
                       if y.isdigit() and len(y) == 4}
        else:
            asked[e["id"]] = (None, why or _IOWA_TWO_ONE)
            continue
        page_of[e["id"]] = page
        status, r_code, r_page, year = lines.get(e["slug"],
                                                 ("", None, None, None))
        raw_day = _RAW_DAY_RE.search(e["raw_date_text"] or "")
        if status == "rejected" and (r_code, r_page) == (code, page):
            asked[e["id"]] = (None, _IOWA_TWO_REJECTED)
        elif status != "confirmed" or (r_code, r_page) != (code, page):
            asked[e["id"]] = (None, _IOWA_TWO_UNREAD)
        elif year not in printed:
            asked[e["id"]] = (None, _IOWA_TWO_NOT_PRINTED)
        elif _runs_past_a_year(reading[e["id"]] or "", year, printed):
            asked[e["id"]] = (None, _IOWA_TWO_SPANS)
        elif raw_day is None or int(raw_day.group()) != int(iso[8:10]):
            asked[e["id"]] = (None, _IOWA_TWO_REPAIRED)
        elif _reads_another_day(e, iso, days):
            asked[e["id"]] = (None, _IOWA_TWO_ANOTHER_DAY)
        else:
            asked[e["id"]] = (year, None)
    act, left = _date_held(rows, asked)
    got["iowa_two_left"] = left
    got["iowa_two_asked"] = len(rows)
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        p["note"] = (f"page {p['page_number']} of the Iowa text prints more"
                     f" than one year in its margin, and the entry's own first"
                     f" line stands under {p['page_year']}., the last printed"
                     " above it, read off the page PDF's word boxes and its"
                     " crop (iowa_rows_seen.csv)")
    if len(act) > MAX_IOWA_TWO:
        raise TooManyIowaTwoToDate(
            f"{len(act)} undated Iowa entries on two-year pages want the year"
            f" at their own line and the ceiling is {MAX_IOWA_TWO}, which is"
            " every undated Iowa row the four Iowa datings refuse for a page"
            " printing two years, on the served corpus of 2026-11-21."
            " Exceeding it means the run, the vote, the placement or the row"
            " reading has changed meaning; re-measure it and move"
            " MAX_IOWA_TWO deliberately rather than dating the difference in"
            " silence.")
    return _sorted(act)


_IOWA_FIRST_ANCHOR = ("its volume's first row stating a regnal year is no sound"
                      " head (undated, of another reign than its volume, or"
                      " its number does not give its own day its own year),"
                      " so there is no number to carry back to it")
_IOWA_FIRST_NO_DAY = ("the entry carries no margin month and day the parser"
                      " reads, so there is no day to date")


def _sound_first_head(head) -> bool:
    """True where the volume's first row stating a regnal year is a sound
    head: dated, of its volume's reign, and its number gives its own day its
    own stored year.

    That is all it asks, and it cannot catch a head misread as another
    number the reign had: the reader dated the head BY its number, so 57,306
    of the 57,308 dated Iowa rows stating one pass (the review of
    2026-11-23). The safeguard against a wrong head is the page's year, which
    a wrong number refuses unless the page's own year is misread by exactly
    the same amount."""
    iso = head["entry_date"]
    if not (iso and len(str(iso)) == 10 and head["reign"]):
        return False
    if head["vol_reign"] and head["vol_reign"] != head["reign"]:
        return False
    try:
        y, mo, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
    except ValueError:
        return False
    return reigns.reign_year_exact(head["reign"], head["regnal_year"],
                                   mo, d) == y


def _iowa_first_candidates(conn: sqlite3.Connection, held: frozenset
                           ) -> tuple[list, dict, int, dict]:
    """(candidates, left, asked, heads) for the undated Iowa rows that stand
    before their volume's first row stating a regnal year: each row the
    head's number can date, with that number and the date it gives the row's
    own margin day; the rows it cannot, by why; how many were asked; and
    each volume's first head, (slug, number).

    ONE builder for `--only iowafirst`, `iowafirstday`, `iowafirstseen` and
    `iowafirsttwo`,
    which differ only in how a row's page is found and its year read, so they
    cannot come to disagree about which rows stand before a head. The rows
    ANY of them dated hold the
    number carried back to them, so read as heads they would move the
    first head forward and leave the rows it refused in no class at all (the
    rehearsal of 2026-11-23 asked 98 rows after the write, where it had
    asked 576). The head that licenses a row is the first one the READER
    read."""
    conn.row_factory = sqlite3.Row
    stated = stated_regnal_sql(conn, "e")    # never a year counted from the date
    own = {r["slug"] for spec in (IOWA_FIRST, IOWA_FIRST_DAY, IOWA_FIRST_SEEN,
                                  IOWA_FIRST_TWO, IOWA_FIRST_PRINTED)
           for r in read_ledger(ledger=spec) if r.get("status") == "acted"}
    left: dict = collections.defaultdict(list)
    candidates: list[tuple] = []
    heads: dict = {}
    asked = 0
    for vol in conn.execute(
            "SELECT id FROM volumes WHERE volume_code LIKE ? ORDER BY id",
            (IOWA_PREFIX + "%",)):
        rows = list(conn.execute(
            "SELECT e.id, e.slug, e.entry_date, e.year, e.month,"
            f" {stated} AS regnal_year, e.date_confidence, e.entry_order,"
            " e.leaf, e.page_number, e.raw_date_text,"
            " m.short_code AS reign, v.volume_code, vm.short_code AS vol_reign"
            " FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
            " JOIN volumes v ON v.id = e.volume_id"
            " LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            " WHERE e.volume_id = ? ORDER BY e.entry_order, e.id",
            (vol["id"],)))
        first = next((i for i, e in enumerate(rows)
                      if e["regnal_year"] is not None
                      and e["slug"] not in own), None)
        if first is None:
            continue                  # no head anywhere: nothing to carry
        head = rows[first]
        sound = _sound_first_head(head)
        n = head["regnal_year"]
        heads[head["volume_code"]] = (head["slug"], n)
        for e in rows[:first]:
            if e["entry_date"]:
                continue
            asked += 1
            md = margin_month_day(e["raw_date_text"])
            raw_day = _RAW_DAY_RE.search(e["raw_date_text"] or "")
            if e["vol_reign"] and e["vol_reign"] != e["reign"]:
                why = _HELD_REIGN
            elif not sound:
                why = _IOWA_FIRST_ANCHOR
            elif md is None:
                why = _IOWA_FIRST_NO_DAY
            elif e["month"] is not None and e["month"] != md[0]:
                why = _HELD_MONTH
            elif e["year"] is not None:
                why = _HELD_YEAR
            elif raw_day is None or int(raw_day.group()) != md[1]:
                why = _IOWA_TWO_REPAIRED
            elif e["slug"] in held:
                why = _IOWA_DAY_HELD_WHY
            else:
                mo, d = md
                iso = real_date(reigns.reign_year_exact(e["reign"], n, mo, d),
                                mo, d)
                if iso is not None:
                    candidates.append((e, n, iso, "no head read"))
                    continue
                why = _HELD_DAY
            left[why].append(e["slug"])
    return candidates, left, asked, heads


# Refused by a first-head dating by the text where the page PDF's reading
# contradicts the year the text reads.
_IOWA_FIRST_GOVERNED = ("its page was read on its page PDF"
                        " (iowa_page_years_seen.csv) as printing another year"
                        " than its text reads, so the datings by that reading"
                        " (--only iowafirstseen or iowafirsttwo) judge it, not"
                        " this one")


def _page_read(seen: dict, code: str, page) -> tuple[str, frozenset]:
    """(status, years) the page PDF reading in `iowa_page_years_seen.csv`
    gives a page of the Iowa TEXT: `confirmed` with the one year it prints,
    `rejected` with the two or more it prints. ("", frozenset()) where the
    page was not read, the reading names no PDF, its status is any other, or
    its years are not one (`confirmed`) or several (`rejected`) years of four
    digits: a reading that says nothing governs nothing."""
    status, printed = seen.get((code, page), ("", ""))
    years = frozenset(int(y) for y in printed.split()
                      if y.isdigit() and len(y) == 4)
    if (status == "confirmed" and len(years) == 1) or (
            status == "rejected" and len(years) > 1):
        return status, years
    return "", frozenset()


def _reading_governs(verdict: tuple, read: tuple) -> bool:
    """True where a page whose text reads ONE margin year was read on its
    page PDF as printing another, or two, so the reading and not the text
    says what the page prints.

    `verdict` is the text's (`_iowa_page_year`), `read` the reading's
    (`_page_read`). A text holding one year, or one beside a near year-like
    token, is contradicted by any reading but a `confirmed` one of exactly
    that year (which settles a near token too: the whole margin column was
    read). The rows stay with the dating their TEXT verdict gives, and the
    reading only supplies the years: a page whose text reads two years is
    `--only iowafirsttwo`'s, which takes a reading's years in place of the
    text's without asking this function, and a page whose text reads none
    is asked as before. So no revert of one dating hands its rows to
    another when it proposes again.

    Measured 2026-11-27: the one page this governs today is CPR 1354-58's
    text page 1, which reads `1364.` where its PDF prints `1354.` (5 rows).
    The two pages whose text reads two years take the reading's years in
    `iowa_first_two_proposals`: CPR 1364-67's page 15, whose text reads the
    body's `120l.` as `1201.` where its PDF prints only `1364.` (1 row), and
    CPR 1408-13's page 2, which reads `1400.` where its PDF prints `1409.`
    (6 rows). The reading was asked only where the text held no year, so
    its correction reached none of the 12."""
    year, why = verdict
    status, years = read
    if not status or why not in (None, _IOWA_NEAR):
        return False
    return not (status == "confirmed" and years == {year})


def _govern(candidates: list, witness: dict, page_of: dict,
            seen: dict) -> None:
    """Refuse, in a first-head dating by the TEXT, every row whose placed
    page's PDF reading contradicts the year the text reads: the datings by
    the reading judge it, so no row is the business of two."""
    for e, *_ in candidates:
        if e["id"] in page_of and _reading_governs(
                witness[e["id"]],
                _page_read(seen, e["volume_code"], page_of[e["id"]])):
            witness[e["id"]] = (None, _IOWA_FIRST_GOVERNED)


def _text_years(text_for, code: str, page: int, cache: dict) -> str:
    """The margin years an Iowa text's page reads, as a note says them."""
    if code not in cache:
        cache[code] = _iowa_pages(text_for(code))[0]
    ys = sorted({int(m.group(1))
                 for m in _MARGIN_YEAR_RE.finditer(cache[code][page - 1])})
    return " and ".join(f"{y}." for y in ys) or "no year"


def iowa_first_proposals(conn: sqlite3.Connection, got: dict,
                         text_for, seen_path: str | None = None
                         ) -> list[dict]:
    """The undated Iowa entries before their volume's first head whose page
    prints the year that head's number gives their own day.

    THE CLASS. `etl.aalt.reader` gives an Iowa row a regnal year only once it
    has read a running head with a number, and on the opening pages of 18
    Iowa volumes it read none: CPR 1364-67's text page 1 prints `38 EDWARD
    III.??? PART II.` (the dash read as three marks), and its next pages
    `111.—FART II.` and `III.—PABT 11.`, the number lost. So the first 90
    rows of that volume, and 576 rows in all, carry their margin day and no
    year, regnal year or date. `survey` walks only rows that state a regnal
    year, so no other dating asks them.

    THE RULE is the undated repair's, two printed witnesses EQUAL: the number
    of the volume's first row stating a regnal year, where that row is a
    sound head (`_sound_first_head`), gives the entry's own margin day one
    year (`reigns.reign_year_exact`), and the entry's page in the Iowa text
    prints one margin year (`iowa_page_witness`, the `iowa` dating's reader).
    The head alone is no witness: a volume could open with the end of the
    roll before, whose acts its first head would date a year late, and the
    page's year would refuse them (none of the 12 volumes it dates does, read
    on their scans by the review of 2026-11-23). The page alone is no witness
    either: page 320 of CPR 1358-61 prints only `1359.` at its head and
    carries acts of January 1360 below, which a head's number puts in 1360,
    so they are refused. A regnal year gives a month and day exactly one
    year, so where the two agree the number written is the regnal year of
    the date written. The page's year is read from the Iowa text, so a page
    whose year the text misreads refuses rows that are right: CPR 1354-58's
    first five, acts of 27-30 January 1354 under `28 EDWARD III.—PART I.`,
    whose page prints `1354.` and whose text reads `1364.`.

    A row holding two acts the reader did not split (`Felr. 16.`, `July18.`:
    7 of the 232 of 2026-11-23) takes its first act's day, as every dated row
    of the corpus does; the acts after it are the year's, not the day's.

    Refused besides, as the other Iowa datings refuse: a row of another
    reign than its volume, a stored month the margin text contradicts, a
    stored year (a date once withdrawn), a repaired margin day (`Jan. 80.`),
    a row held by `iowa_day_held.csv`, and a reading that opens with a margin
    date the reader did not take. Its refusals are `got["iowa_first_left"]`.
    """
    candidates, left, asked, heads = _iowa_first_candidates(
        conn, read_iowa_day_held())
    witness, page_of = iowa_page_witness(conn, candidates, text_for)
    _govern(candidates, witness, page_of, read_iowa_page_years(seen_path))
    act, refused = _date_held(candidates, witness)
    for why, slugs in refused.items():
        left[why].extend(slugs)
    got["iowa_first_left"] = left
    got["iowa_first_asked"] = asked
    got["iowa_first_candidates"] = len(candidates)
    got["iowa_first_heads"] = heads
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        slug, n = heads[p["volume_code"]]
        p["note"] = (f"page {p['page_number']} of the Iowa text prints"
                     f" {p['page_year']}. in its margin, and no other year;"
                     f" the entry stands before its volume's first row"
                     f" stating a regnal year, {slug}, whose head reads {n}")
    if len(act) > MAX_IOWA_FIRST:
        raise TooManyIowaFirstToDate(
            f"{len(act)} undated Iowa entries before their volume's first"
            f" head want a date and the ceiling is {MAX_IOWA_FIRST}, which is"
            " every undated Iowa row before its volume's first row stating a"
            " regnal year, on the served corpus of 2026-11-23. Exceeding it"
            " means the head, the page reader or the class has changed"
            " meaning; re-measure it and move MAX_IOWA_FIRST deliberately"
            " rather than dating the difference in silence.")
    return _sorted(act)


def _found_by_day(page: int, by_reading: bool) -> str:
    """How a row whose opening stands on several pages was placed: by the one
    page whose act line opens with its own day, or, where its day opens such
    a line on several pages or none, by the reading of its own first line on
    the page PDF (`iowa_day_witness`'s `read`)."""
    if not by_reading:
        return (f"its opening stands on more than one page of the Iowa text,"
                f" and only on page {page} does the line it begins on open"
                f" with its own margin day")
    return (f"its opening stands on more than one page of the Iowa text, and"
            f" its own margin day opens the line it begins on on more than"
            f" one of them or on none; page {page} is the one whose text runs"
            f" on with its whole reading, and its page PDF prints that day"
            f" beside the act's own first line, found by a name in it"
            f" (iowa_rows_seen.csv)")


def iowa_first_day_proposals(conn: sqlite3.Connection, got: dict, text_for,
                             held_path: str | None = None,
                             seen_path: str | None = None,
                             rows_path: str | None = None) -> list[dict]:
    """The undated Iowa entries before their volume's first head whose
    opening stands on more than one page of the text, placed on the ONE page
    where the line it begins on opens with its own margin day, where that
    page prints the one year the head's number gives their own day.

    `--only iowafirst`'s rows and rule (`_iowa_first_candidates`: the
    volume's first sound head gives the row's own margin day one year) with
    `--only iowaday`'s placement (`iowa_day_witness`: the one page whose act
    line opens with the row's own day, the reading running on longest there,
    the hold read). Nothing is new but the pairing: two printed witnesses
    EQUAL, the head's number and the placed page's one margin year, read
    from the Iowa text as `iowa_page_witness` reads it (`_iowa_page_year`).
    A row whose opening stands on one page is `--only iowafirst`'s (the day
    witness refuses it), so no row is the business of two; a placed page
    printing two years, none, a near year-like token or another year than
    the head gives dates nothing.

    Measured on the served corpus of 2026-11-26: of the 576 rows before
    their volume's first head, 111 have an opening standing on several pages
    or none, and 36 of them are placed by their own day on a page printing
    the year the head's number gives that day. Its refusals are
    `got["iowa_first_day_left"]`."""
    held = read_iowa_day_held(held_path)
    candidates, left, asked, heads = _iowa_first_candidates(conn, held)
    by_read: dict = {}
    witness, page_of = iowa_day_witness(conn, candidates, text_for,
                                        held=held,
                                        read=iowa_rows_read(rows_path),
                                        how=by_read)
    _govern(candidates, witness, page_of, read_iowa_page_years(seen_path))
    act, refused = _date_held(candidates, witness)
    for why, slugs in refused.items():
        left[why].extend(slugs)
    got["iowa_first_day_left"] = left
    got["iowa_first_day_asked"] = asked
    got["iowa_first_day_candidates"] = len(candidates)
    got["iowa_first_day_heads"] = heads
    got["iowa_first_day_by_reading"] = len(by_read)
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        slug, n = heads[p["volume_code"]]
        p["note"] = (f"{_found_by_day(p['page_number'], p['entry_id'] in by_read)};"
                     f" that"
                     f" page prints {p['page_year']}. in its margin, and no"
                     f" other year; the entry stands before its volume's"
                     f" first row stating a regnal year, {slug}, whose head"
                     f" reads {n}")
    if len(act) > MAX_IOWA_FIRST_DAY:
        raise TooManyIowaFirstDayToDate(
            f"{len(act)} undated Iowa entries before their volume's first"
            f" head, placed by their own day, want a date and the ceiling is"
            f" {MAX_IOWA_FIRST_DAY}, which is every such row whose opening"
            " stands on more than one page or none, on the served corpus of"
            " 2026-11-26. Exceeding it means the head, the placement or the"
            " class has changed meaning; re-measure it and move"
            " MAX_IOWA_FIRST_DAY deliberately rather than dating the"
            " difference in silence.")
    return _sorted(act)


# Refused by the dating of a row before its volume's first head by the year
# read on its page PDF.
_IOWA_FIRST_SEEN_TEXT = ("the Iowa text reads a year on the page the entry is"
                         " placed on, so the datings by that text (--only"
                         " iowafirst or iowafirstday) judge it, not this one")


def iowa_first_seen_proposals(conn: sqlite3.Connection, got: dict, text_for,
                              path: str | None = None,
                              held_path: str | None = None,
                              rows_path: str | None = None) -> list[dict]:
    """The undated Iowa entries before their volume's first head, on a page
    whose text holds no margin year, where that page's year read on its page
    PDF is the one year the head's number gives their own day.

    `--only iowafirst`'s rows and rule (`_iowa_first_candidates`) with BOTH
    of its placements: the one page the row's opening stands on
    (`iowa_page_witness`, `iowafirst`'s), else the one page whose act line
    opens with the row's own margin day (`iowa_day_witness`,
    `iowafirstday`'s); and the second witness read off the page PDF where the
    text layer holds no margin year (`iowa_page_years_seen.csv`), as `--only
    iowaseen` and `iowadayseen` read it for the rows that have a run. Nothing
    is new but the pairing: two printed witnesses EQUAL, the head's number
    and the page's one year, and the scan is the witness and not the writer.
    Rows whose placed page's text holds no year are asked; so, since
    2026-11-27, are rows whose page's text reads ONE year (or one beside a
    near year-like token) that a `confirmed` reading contradicts or settles
    (`_reading_governs`: CPR 1354-58's text reads `1364.` where page 1
    prints `1354.`). A placed page whose text reads a year the reading does
    not contradict is `iowafirst`'s or `iowafirstday`'s, which refuse a page
    the reading does contradict, and a text reading two years is
    `iowafirsttwo`'s, so no row is the business of two. A page not read, read as two years or as junk,
    or read as another year than the head gives dates nothing. `path` is the
    reading, `held_path` the hold. Its refusals are
    `got["iowa_first_seen_left"]`.

    Measured on the served corpus of 2026-11-26, after the 36 `--only
    iowafirstday` wrote: 128 rows sit on pages whose text holds no margin
    year, 119 placed by their opening and 9 by their own day, on 21 pages
    (`e3v10` 2, 4, 6; `r2v2` 2, 3, 4; `h6v1` 14, 15, 24; ...). All 21 were
    read on their PDFs that day: each prints ONE year, the year the first
    head gives its rows (`1854.` and `1S54` for `1354.`, `13S1.` for
    `1381.`, `1418.` for `1413.`, or nothing in the text)."""
    held = read_iowa_day_held(held_path)
    candidates, left, asked, heads = _iowa_first_candidates(conn, held)
    one, one_page = iowa_page_witness(conn, candidates, text_for)
    by_read: dict = {}
    by_day, day_page = iowa_day_witness(conn, candidates, text_for,
                                        held=held,
                                        read=iowa_rows_read(rows_path),
                                        how=by_read)
    seen = read_iowa_page_years(path)
    witness, page_of, placed, reads, pages = {}, {}, {}, {}, {}
    for e, *_ in candidates:
        year, why = one[e["id"]]
        page = one_page.get(e["id"])
        how = "one"
        if why == _IOWA_PAGES:      # several pages or none: its own day
            year, why = by_day[e["id"]]
            page = day_page.get(e["id"])
            how = by_read.get(e["id"], "day")
        read = (_page_read(seen, e["volume_code"], page)
                if page is not None else ("", frozenset()))
        if _reading_governs((year, why), read):
            if read[0] == "confirmed":
                reads[e["id"]] = _text_years(text_for, e["volume_code"],
                                             page, pages)
                if why == _IOWA_NEAR:
                    reads[e["id"]] += " beside a year-like token near it"
                year, why = next(iter(read[1])), None
            else:                    # read as two years: iowafirsttwo's
                year, why = None, _IOWA_SEEN_REFUSED
        elif why is None:
            year, why = None, _IOWA_FIRST_SEEN_TEXT
        elif why == _HELD_NO_YEAR:
            status, printed = seen.get((e["volume_code"], page), ("", ""))
            if status == "rejected":
                why = _IOWA_SEEN_REFUSED
            elif status != "confirmed":
                why = _IOWA_SEEN_UNREAD
            elif not (printed.isdigit() and len(printed) == 4):
                why = _IOWA_SEEN_REFUSED
            else:
                year, why = int(printed), None
        witness[e["id"]] = (year, why)
        if page is not None:
            page_of[e["id"]], placed[e["id"]] = page, how
    act, refused = _date_held(candidates, witness)
    for why, slugs in refused.items():
        left[why].extend(slugs)
    got["iowa_first_seen_left"] = left
    got["iowa_first_seen_asked"] = asked
    got["iowa_first_seen_candidates"] = len(candidates)
    got["iowa_first_seen_heads"] = heads
    got["iowa_first_seen_by_reading"] = len(by_read)
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        slug, n = heads[p["volume_code"]]
        found = (f"page {p['page_number']} of the Iowa text holds its opening"
                 if placed[p["entry_id"]] == "one" else
                 _found_by_day(p["page_number"],
                               placed[p["entry_id"]] == "read"))
        p["note"] = (f"{found}; that page prints {p['page_year']}. at the head"
                     f" of its margin and no other year, read on its page PDF"
                     f" (iowa_page_years_seen.csv), where the text reads"
                     f" {reads.get(p['entry_id'], 'no year')}; the entry"
                     f" stands before its volume's first row"
                     f" stating a regnal year, {slug}, whose head reads {n}")
    if len(act) > MAX_IOWA_FIRST_SEEN:
        raise TooManyIowaFirstSeenToDate(
            f"{len(act)} undated Iowa entries before their volume's first"
            f" head, on a page whose text holds no margin year, want a date"
            f" from the year read on the page PDF and the ceiling is"
            f" {MAX_IOWA_FIRST_SEEN}, which is every such row, on the served"
            " corpus of 2026-11-27. Exceeding it means the head, the"
            " placement, the reading or the class has changed meaning;"
            " re-measure it and move MAX_IOWA_FIRST_SEEN deliberately rather"
            " than dating the difference in silence.")
    return _sorted(act)


def _reads_another_day(e: dict, iso: str, days: dict) -> bool:
    """True where the row reading (`iowa_rows_seen.csv`, as
    `regnalturnover.read_iowa_row_days` reads its `day`) reads beside the
    entry's first line another month and day than the one it would be dated
    by, or none. A reading is of the entry's own line only where the day
    printed beside it is the day it carries: CPR 1408-13 page 2 prints
    `July 2.` beside `h4v4-00011`, which the text read `July 12.`, and CPR
    1422-29 prints `Dec. 15.` beside `h6v1-00056` and `-00198`, read `Dec.
    16.` and `Dec. 18.` (2026-11-28); taken without its day, each reading
    would date its row by the text's misread day."""
    return days.get(e["slug"]) != (int(iso[5:7]), int(iso[8:10]))


# Refused by the dating of a row before its volume's first head by the year at
# its own line on a two-year page.
_IOWA_FIRST_TWO_ONE = ("its page does not print two years, so another"
                       " first-head dating judges it (--only iowafirst,"
                       " iowafirstday or iowafirstseen), not this one")


def iowa_first_two_proposals(conn: sqlite3.Connection, got: dict, text_for,
                             path: str | None = None,
                             seen_path: str | None = None,
                             held_path: str | None = None) -> list[dict]:
    """The undated Iowa entries before their volume's first head, on a page
    printing TWO years, where the year in force at their own first line is
    the one year the head's number gives their own day.

    `--only iowafirst`'s rows and rule (`_iowa_first_candidates`) with BOTH
    of its placements (the one page the opening stands on, else the one page
    whose act line opens with the row's own day), and the second witness
    `--only iowatwo` reads for the rows that have a run: the year last
    printed at or above the row's own first line, read off the page PDF's
    word boxes and looked at on crops (`iowa_rows_seen.csv`). A page prints
    two years where its text's margin holds two (`_HELD_TWO_YEARS`), or where
    its PDF was read as printing two (`iowa_page_years_seen.csv`,
    `rejected`); the years it prints are the text's, or, where the page was
    read on its PDF, the reading's, which GOVERN the text's (2026-11-27:
    CPR 1408-13's page 2 reads `1400.` where it prints `1409.`, and CPR
    1364-67's page 15 reads the body's `120l.` as a second year where it
    prints only `1364.`; such a page stays this dating's, with the reading's
    one year, so a revert of it re-proposes its own rows).
    The reading must be `confirmed`, name that volume and page, and a year
    the page prints, and read beside the line the day the row carries
    (`_reads_another_day`); a row whose own text runs on past another year
    mark (`_runs_past_a_year`) dates nothing. Two printed witnesses EQUAL, the
    head's number and the year at the row's line: nothing is new but the
    pairing. A page of one year is another first-head dating's, so no row is
    the business of two. `path` is the row reading, `seen_path` the page
    reading, `held_path` the hold. Its refusals are
    `got["iowa_first_two_left"]`.

    Measured on the served corpus of 2026-11-27, after the 128 `--only
    iowafirstseen` wrote: 117 rows on 18 pages (`h6v1` 97 on 16 pages, whose
    margin turns between 1422 and 1423 inside 1 Henry VI, up to six times a
    page; `h4v4` 14 on page 2; `e3v13` 6 on page 15). 94 were placed on their
    PDF by their own day and the body words level with it, every page looked
    at whole, every mark at 200 dpi and 46 day lines read (all 12 days ending
    in 3 or 8). Three marks the word boxes misread or lost were read off the
    crops: `e3v13` p15's `1201.` is the body's `120l.` (the page prints only
    `1364.`), `h4v4` p2's `1400` prints `1409.`, and a third `1408.` on that
    page has no box at all."""
    from etl.regnalturnover import read_iowa_row_days, read_iowa_rows
    held = read_iowa_day_held(held_path)
    candidates, left, asked, heads = _iowa_first_candidates(conn, held)
    one, one_page = iowa_page_witness(conn, candidates, text_for)
    by_read: dict = {}
    by_day, day_page = iowa_day_witness(conn, candidates, text_for,
                                        held=held, read=iowa_rows_read(path),
                                        how=by_read)
    seen = read_iowa_page_years(seen_path)
    lines = read_iowa_rows(path)
    days = read_iowa_row_days(path)
    reading = _readings(conn, [e["id"] for e, *_ in candidates])
    pages: dict = {}
    witness, page_of, placed, governed = {}, {}, {}, {}
    witnessed: dict = {}
    for e, n, iso, misread in candidates:
        code = e["volume_code"]
        verdict, page = one[e["id"]], one_page.get(e["id"])
        how = "one"
        if verdict[1] == _IOWA_PAGES:   # several pages or none: its own day
            verdict, page = by_day[e["id"]], day_page.get(e["id"])
            how = by_read.get(e["id"], "day")
        why = verdict[1]
        read = (_page_read(seen, code, page) if page is not None
                else ("", frozenset()))
        if _reading_governs(verdict, read):
            if read[0] != "rejected":   # read as one year: iowafirstseen's
                witness[e["id"]] = (None, _IOWA_FIRST_TWO_ONE)
                continue
            printed = set(read[1])
            governed[e["id"]] = (printed, _text_years(text_for, code, page,
                                                      pages))
        elif why == _HELD_TWO_YEARS and read[0]:
            printed = set(read[1])      # the PDF's years govern the text's
            governed[e["id"]] = (printed, _text_years(text_for, code, page,
                                                      pages))
        elif why == _HELD_TWO_YEARS:
            if code not in pages:
                pages[code] = _iowa_pages(text_for(code))[0]
            printed = {int(m.group(1)) for m in
                       _MARGIN_YEAR_RE.finditer(pages[code][page - 1])}
        elif (why == _HELD_NO_YEAR
              and seen.get((code, page), ("",))[0] == "rejected"):
            printed = {int(y) for y in seen[(code, page)][1].split()
                       if y.isdigit() and len(y) == 4}
        else:
            witness[e["id"]] = (None, why or _IOWA_FIRST_TWO_ONE)
            continue
        page_of[e["id"]], placed[e["id"]] = page, how
        witnessed[e["slug"]] = (code, page, frozenset(printed))
        status, r_code, r_page, year = lines.get(e["slug"],
                                                 ("", None, None, None))
        if status == "rejected" and (r_code, r_page) == (code, page):
            witness[e["id"]] = (None, _IOWA_TWO_REJECTED)
        elif status != "confirmed" or (r_code, r_page) != (code, page):
            witness[e["id"]] = (None, _IOWA_TWO_UNREAD)
        elif year not in printed:
            witness[e["id"]] = (None, _IOWA_TWO_NOT_PRINTED)
        elif _runs_past_a_year(reading[e["id"]] or "", year, printed):
            witness[e["id"]] = (None, _IOWA_TWO_SPANS)
        elif _reads_another_day(e, iso, days):
            witness[e["id"]] = (None, _IOWA_TWO_ANOTHER_DAY)
        else:
            witness[e["id"]] = (year, None)
    act, refused = _date_held(candidates, witness)
    for why, slugs in refused.items():
        left[why].extend(slugs)
    got["iowa_first_two_left"] = left
    got["iowa_first_two_asked"] = asked
    got["iowa_first_two_candidates"] = len(candidates)
    got["iowa_first_two_heads"] = heads
    got["iowa_first_two_witnessed"] = witnessed
    got["iowa_first_two_by_reading"] = len(by_read)
    for p in act:
        p["page_number"] = page_of[p["entry_id"]]
        slug, n = heads[p["volume_code"]]
        found = (f"page {p['page_number']} of the Iowa text holds its opening"
                 if placed[p["entry_id"]] == "one" else
                 _found_by_day(p["page_number"],
                               placed[p["entry_id"]] == "read"))
        if p["entry_id"] in governed:
            years, text_reads = governed[p["entry_id"]]
            prints = (" and ".join(f"{y}." for y in sorted(years))
                      + " in its margin, read on its page PDF"
                      + f" (iowa_page_years_seen.csv), where the text reads"
                      + f" {text_reads}")
        else:
            prints = "more than one year in its margin"
        p["note"] = (f"{found}; that page prints {prints}, and the entry's"
                     f" own first line stands under"
                     f" {p['page_year']}., the last printed above it, read"
                     f" off the page PDF's word boxes and its crop"
                     f" (iowa_rows_seen.csv); the entry stands before its"
                     f" volume's first row stating a regnal year, {slug},"
                     f" whose head reads {n}")
    if len(act) > MAX_IOWA_FIRST_TWO:
        raise TooManyIowaFirstTwoToDate(
            f"{len(act)} undated Iowa entries before their volume's first"
            f" head, on a page printing two years, want a date from the year"
            f" at their own line and the ceiling is {MAX_IOWA_FIRST_TWO},"
            " which is every such row, on the served corpus of 2026-11-27."
            " Exceeding it means the head, the placement, the reading or the"
            " class has changed meaning; re-measure it and move"
            " MAX_IOWA_FIRST_TWO deliberately rather than dating the"
            " difference in silence.")
    return _sorted(act)


# Refused by the dating by the day printed beside the row's own first line.
_PRINTED_NOT_ITS_LINE = ("the two-year dating's other tests of the line do not all"
                         " hold (a confirmed reading on the entry's own page,"
                         " under a year the page prints, the row not running"
                         " past a year mark), so the line is no witness to a"
                         " printed day")
_PRINTED_NO_DAY = ("iowa_rows_seen.csv reads no margin day beside the entry's"
                   " own first line, so there is no printed day to date it by")
_PRINTED_MONTH = ("the day read beside the entry's own first line is in"
                  " another month than its text reads, so the line may be"
                  " another act's: read it on the scan again")
_PRINTED_NOT_REPLACED = ("the printed day could not be put in place of the day"
                         " in the entry's margin text so that the margin reads"
                         " as the page prints it")
_PRINTED_NO_SUCH_DAY = ("the head's number gives the printed day no date the"
                        " calendar holds")
_PRINTED_ANOTHER_YEAR = ("the head's number puts the printed day in another"
                         " year than the one printed above the entry's own"
                         " line, so the two witnesses disagree")


def iowa_first_printed_proposals(conn: sqlite3.Connection, got: dict,
                                 text_for, path: str | None = None,
                                 seen_path: str | None = None,
                                 held_path: str | None = None) -> list[dict]:
    """The undated Iowa entries before their volume's first head, on a page
    printing two years, whose own first line the page PDF reads beside
    ANOTHER day than the text read there, dated by the printed day.

    Exactly the rows `iowa_first_two_proposals` refuses as reading another
    day (`_IOWA_TWO_ANOTHER_DAY`), so every test it asks first holds: placed
    on one page, the line read `confirmed` on that page under a year the page
    prints, the row not running past a year mark, no hold naming it. The
    text's day is a misreading of the printed one (CPR 1408-13 page 2
    prints `July 2.` beside Thomas Laton's presentation, `h4v4-00011`, read
    `July 12.`; CPR 1422-29 prints `Dec. 15.` beside `h6v1-00056` and
    `-00198`, read `Dec. 16.` and `Dec. 18.`). Dated where the printed day is
    in the month the text reads and the head's number gives it the one year
    printed above the line: two printed witnesses equal, the day the scan
    prints. The margin text moves with the date (the text's day replaced by
    the printed one, `July 12.` to `July 2.`), as `etl.ownday` writes a day
    read on the scan, and the text's reading stays in the ledger as the
    original. Its refusals are `got["iowa_first_printed_left"]`; the rows
    the two-year dating refuses for any other reason are not this dating's.
    It asks that dating's tests of the line again itself, so it does not
    rest on the order in which that dating asks them: were "another day"
    asked before "runs past a year mark", a row of both (`h4v4-00013`'s
    shape, put back on 2026-11-28) would reach this pass (the review of
    2026-11-28).

    Measured on the served corpus of 2026-11-28: the 3 named above, each
    line read on its page PDF at 150 to 400 dpi by the twenty-fifth GAP 1
    run and again at 300 dpi by the twenty-sixth."""
    from etl.regnalturnover import read_iowa_row_days, read_iowa_rows
    inner: dict = {}
    iowa_first_two_proposals(conn, inner, text_for, path, seen_path,
                             held_path)
    held = read_iowa_day_held(held_path)
    candidates, _, _, heads = _iowa_first_candidates(conn, held)
    by_slug = {e["slug"]: (e, n, iso, misread)
               for e, n, iso, misread in candidates}
    lines = read_iowa_rows(path)
    days = read_iowa_row_days(path)
    inner_left = inner["iowa_first_two_left"]
    another = list(inner_left.get(_IOWA_TWO_ANOTHER_DAY, ()))
    witnessed = inner["iowa_first_two_witnessed"]
    reading = _readings(conn, [by_slug[s][0]["id"] for s in another])
    left: dict = collections.defaultdict(list)
    if inner_left.get(_IOWA_NO_TEXT):
        left[_IOWA_NO_TEXT].extend(inner_left[_IOWA_NO_TEXT])
    act = []
    for slug in another:
        e, n, _, misread = by_slug[slug]
        status, code, page, year = lines.get(slug,
                                             ("", None, None, None))
        seen = witnessed.get(slug)
        if (seen is None or status != "confirmed"
                or (code, page) != seen[:2] or year not in seen[2]
                or _runs_past_a_year(reading[e["id"]] or "", year,
                                     set(seen[2]))):
            left[_PRINTED_NOT_ITS_LINE].append(slug)
            continue
        day = days.get(slug)
        md = margin_month_day(e["raw_date_text"])
        if day is None:
            left[_PRINTED_NO_DAY].append(slug)
            continue
        mo, d = day
        if md is None or mo != md[0]:
            left[_PRINTED_MONTH].append(slug)
            continue
        printed = _RAW_DAY_RE.sub(str(d), e["raw_date_text"], count=1)
        if margin_month_day(printed) != (mo, d):
            left[_PRINTED_NOT_REPLACED].append(slug)
            continue
        iso = real_date(reigns.reign_year_exact(e["reign"], n, mo, d), mo, d)
        if iso is None:
            left[_PRINTED_NO_SUCH_DAY].append(slug)
            continue
        if int(iso[:4]) != year:
            left[_PRINTED_ANOTHER_YEAR].append(slug)
            continue
        head_slug, _ = heads[e["volume_code"]]
        act.append({
            "entry_id": e["id"], "slug": e["slug"],
            "volume_code": e["volume_code"], "reign": e["reign"],
            "leaf": e["leaf"] if e["leaf"] is not None else "",
            "page_number": page,
            "old_raw_date_text": e["raw_date_text"],
            "new_raw_date_text": printed, "page_year": year,
            "old_entry_date": "", "new_entry_date": iso,
            "old_year": "", "new_year": int(iso[:4]),
            "old_regnal_year": e["regnal_year"], "new_regnal_year": n,
            "old_date_confidence": e["date_confidence"],
            "new_date_confidence": "inferred",
            "misread": misread,
            "status": "proposed", "proposed_by": PROPOSER, "decided_by": "",
            "note": (f"the Iowa text reads {e['raw_date_text']} beside the"
                     f" entry's own first line on page {page}, where the"
                     f" page PDF prints {printed} (iowa_rows_seen.csv, read"
                     f" on its crop); that line stands under {year}., the"
                     f" last year printed above it, and the entry stands"
                     f" before its volume's first row stating a regnal year,"
                     f" {head_slug}, whose head reads {n}, which gives"
                     f" {printed} that year"),
        })
    got["iowa_first_printed_left"] = left
    got["iowa_first_printed_asked"] = len(another)
    got["iowa_first_printed_candidates"] = inner["iowa_first_two_candidates"]
    got["iowa_first_printed_heads"] = heads
    if len(act) > MAX_IOWA_FIRST_PRINTED:
        raise TooManyIowaFirstPrintedToDate(
            f"{len(act)} undated Iowa entries before their volume's first"
            f" head want a date from the day printed beside their own line"
            f" and the ceiling is {MAX_IOWA_FIRST_PRINTED}, which is every"
            " row the two-year dating refused for reading another day, on"
            " the served corpus of 2026-11-28. Exceeding it means the"
            " reading, the placement or the class has changed meaning;"
            " re-measure it and move MAX_IOWA_FIRST_PRINTED deliberately"
            " rather than dating the difference in silence.")
    return _sorted(act)


def read_ledger(path: str | None = None,
                ledger: Ledger | None = None) -> list[dict]:
    ledger = ledger or NUMBERS
    path = path or ledger.path
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def save_ledger(rows: list[dict], path: str | None = None,
                ledger: Ledger | None = None) -> int:
    """Write exactly these rows. For a caller that already holds the file.

    Kept apart from `write_ledger`, and `etl/headrefusal.py` records the bug
    the split fixes: `revert` holds the file's own rows with their status put
    back to `proposed`, and pushing them through the merge made the merge do
    its job -- keep the `acted` row it found on disk -- and throw the reverted
    status away. The next `--revert` would then have reverted rows that were
    already their originals."""
    ledger = ledger or NUMBERS
    path = path or ledger.path
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(ledger.fields))
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in ledger.fields}
                    for r in _sorted(rows))
    os.replace(tmp, path)
    return len(rows)


def write_ledger(rows: list[dict], path: str | None = None,
                 ledger: Ledger | None = None) -> int:
    """Every original, before anything is written to the corpus.

    Merges rather than overwrites where a row is already `acted`: the point of
    the file is that the value it holds is the one the corpus had BEFORE this
    pass, and re-deriving it from a corpus this pass has already changed would
    record the new value as the old one and make the revert a no-op.

    A row nothing proposes any more is `withdrawn` rather than dropped, which
    is decision 6 in the annotation layer: a ledger that only ever adds cannot
    notice that its own verdict has changed."""
    ledger = ledger or NUMBERS
    have = {r["slug"]: r for r in read_ledger(path, ledger)}
    out = []
    for r in rows:
        prev = have.get(r["slug"])
        if prev and prev.get("status") == "acted":
            out.append(prev)          # live: its originals are the real ones
        else:
            out.append(dict(r))
    seen = {r["slug"] for r in out}
    for slug, prev in have.items():
        if slug not in seen:
            prev = dict(prev)
            if prev.get("status") != "acted":
                prev["status"] = "withdrawn"
                prev["note"] = ledger.withdrawn
            out.append(prev)
    return save_ledger(out, path, ledger)


def _cell(raw, cast):
    """A ledger cell as the corpus holds it. "" is NULL: a CSV cannot write
    one, and an undated row's original date and year are exactly that."""
    return None if raw in ("", None) else cast(raw)


def _as_written(v) -> str:
    """A corpus value as a ledger cell holds it, NULL as ""."""
    return "" if v is None else str(v)


def _recoverable(conn: sqlite3.Connection, rows: list[dict],
                 ledger: Ledger | None = None) -> list[str]:
    """Rows whose recorded original no longer matches the corpus.

    Checked BEFORE the write, not after: a ledger that disagrees with the
    corpus cannot undo the corpus, and that is the whole warrant for writing
    at all. Every column the repair moves is checked, and whatever the
    correction rests on."""
    ledger = ledger or NUMBERS
    cols = [c for c, *_ in ledger.moves] + [c for c, _ in ledger.rests_on]
    keys = ([old for _, old, _, _ in ledger.moves]
            + [k for _, k in ledger.rests_on])
    sql = f"SELECT {', '.join(cols)} FROM entries WHERE id=?"
    bad = []
    for r in rows:
        got = conn.execute(sql, (int(r["entry_id"]),)).fetchone()
        if got is None:
            bad.append(f"{r['slug']}: no such entry")
            continue
        want = tuple(_as_written(r[k]) for k in keys)
        have = tuple(_as_written(v) for v in got)
        if want != have:
            bad.append(f"{r['slug']}: ledger says {want}, corpus has {have}")
    return bad


def _write(conn: sqlite3.Connection, rows: list[dict], ledger: Ledger,
           side: str) -> None:
    """Put one side of each row -- its correction or its original -- in."""
    sets = ", ".join(f"{c}=?" for c, *_ in ledger.moves)
    for r in rows:
        conn.execute(
            f"UPDATE entries SET {sets} WHERE id=?",
            [_cell(r[new if side == "new" else old], cast)
             for _, old, new, cast in ledger.moves] + [int(r["entry_id"])])


def apply_correction(conn: sqlite3.Connection, rows: list[dict],
                     path: str | None = None,
                     decided_by: str = PROPOSER,
                     ledger: Ledger | None = None) -> int:
    """Write the `proposed` rows' corrections, and no other column.

    For the numbers, `entry_date`, `year` and `date_confidence` are
    deliberately not in the UPDATE: the date is the evidence that repair
    stands on -- four printed digits from the page margin against two from
    the head -- and a pass that rewrote it could not be checked against it
    afterwards. That is the mirror of `etl.regnalturnover`, which for the
    same reason writes the date and leaves the regnal number alone. For the
    dates, all three of `entry_date`, `year` and `regnal_year` move, because
    there both of the row's own numbers were misread and the evidence is its
    run; `date_confidence` stays.

    An `acted` row is never re-applied: it is live, and `--revert` is the only
    way out of it."""
    ledger = ledger or NUMBERS
    todo = [r for r in rows if r.get("status") == "proposed"]
    if not todo:
        return 0
    bad = _recoverable(conn, todo, ledger)
    if bad:
        raise RuntimeError(
            f"{len(bad)} of {len(todo)} rows record an original the corpus no"
            " longer has, so this could not be undone. Refusing to write:\n  "
            + "\n  ".join(bad[:10]))
    _write(conn, todo, ledger, "new")
    for r in todo:
        r["status"] = "acted"
        r["decided_by"] = decided_by
    conn.commit()
    save_ledger(rows, path, ledger)
    return len(todo)


def revert(conn: sqlite3.Connection, rows: list[dict],
           path: str | None = None, ledger: Ledger | None = None) -> int:
    """Put every `acted` row's originals back. The only way out."""
    ledger = ledger or NUMBERS
    todo = [r for r in rows if r.get("status") == "acted"]
    _write(conn, todo, ledger, "old")
    for r in todo:
        r["status"] = "proposed"
        r["decided_by"] = ""
    conn.commit()
    save_ledger(rows, path, ledger)
    return len(todo)


def undone(conn: sqlite3.Connection, rows: list[dict],
           ledger: Ledger | None = None,
           written_over: list | None = None) -> tuple[int, list[dict]]:
    """-> (how many `acted` rows this corpus holds, the ones no longer as written).

    The undated repair is the one of the three that `survey` cannot re-check
    from the corpus alone: its second witness is a page, and the page is not
    in the database. So if a rebuild re-read these volumes and the dates went
    back to nothing, a check calling `survey` would see a class of undated
    rows it never could judge, and pass. This asks the ledger instead: every
    row it says was dated must still carry the date, year, number and
    confidence it was given, on the same margin text and leaf.

    Looked up by SLUG, because a re-ingest mints new ids but the same slugs in
    the same order, so a slug that names a different reading now is drift,
    not absence. A slug this corpus does not hold at all is not counted: that
    is a different corpus -- a fixture -- and not one this repair touched.

    A column a LATER pass wrote over from exactly the value this ledger
    records (`refile.LATER_LEDGERS`) is explained, not drift: 15 of these 235
    were given the day printed beside them by `etl.collapsedday` on
    2026-10-04, `raw_date_text` and `entry_date` with it. Such rows go to
    `written_over` when a list is passed."""
    from etl import refile
    ledger = ledger or HELD
    cols = [c for c, *_ in ledger.moves] + [c for c, _ in ledger.rests_on]
    over = refile._written_over(conn, ledger.path, keys={
        ("entries", r["slug"], c) for r in rows for c in cols})
    keys = ([new for _, _, new, _ in ledger.moves]
            + [k for _, k in ledger.rests_on])
    sql = f"SELECT {', '.join(cols)} FROM entries WHERE slug=?"
    seen, drifted = 0, []
    for r in rows:
        if r.get("status") != "acted":
            continue
        got = conn.execute(sql, (r["slug"],)).fetchone()
        if got is None:
            continue
        seen += 1
        diff = [(c, k) for c, k, v in zip(cols, keys, got)
                if _as_written(v) != _as_written(r[k])]
        if not diff:
            continue
        if all((o := over.get(("entries", r["slug"], c)))
               and o["old"] == _as_written(r[k]) for c, k in diff):
            if written_over is not None:
                written_over.append(r)
            continue
        drifted.append(r)
    return seen, drifted


# ------------------------------------- the head its run and its page refute

# The cell ledger of the head repair, written and undone through
# `etl.refile.write_cells` and `revert_cells` -- the writer whose four faults
# the review of the reign days found, and whose status is read off the corpus
# -- rather than through this module's own ledger functions, which still
# believe their file (`TODO.md` §Housekeeping). Its own proposer, so that
# `refile._owned_by` tells this file from every other cell ledger.
HEADS_LEDGER = os.path.join(ROOT, "data", "aalt", "head_misread_dates.csv")
HEADS_PROPOSER = "etl.regnalmisread --heads"
HEADS_WITHDRAWN = ("no longer proposed: the run around this entry no longer"
                   " carries one number a character from its head, or its own"
                   " page no longer prints the year that number gives it")

# A ceiling, set AT the size of the class the proposals are drawn from: every
# row `_bracketed` admits -- a figure its reign had, its date the one that
# figure gives, in a run between sound rows of ONE other number a character
# away and two or more years from it, which gives the entry's own day a date.
# 24,230 on the served corpus of 2026-10-03 (23,471 of them in the 138
# volumes this machine holds pages of), against 9,778 its page settles; every
# re-dating is one of them, so a breach means the class has changed meaning.
# NOTHING is truncated: `head_proposals` raises TooManyHeads and nothing is
# written.
MAX_HEADS = 24230


class TooManyHeads(RuntimeError):
    """More entries want a head's re-dating than the class they are drawn from."""


_HEADS_FAR = ("the run is bracketed by sound rows of one number, but it is more"
              " than one character from the head figure, and for a two-digit"
              " number that admits every candidate")
_HEADS_NO_DAY = ("the number the run around it carries gives this entry's day no"
                 " date the calendar holds")
_HEADS_OWN = ("the page prints the year the entry's own head figure gives it,"
              " so the head and the page agree and the run around it is the"
              " doubtful part: a sound run between misread ones")
_HEADS_ANOTHER = ("the page prints another year than either number gives this"
                  " day -- a misread margin, `1849.` for `1349.` -- which is not"
                  " a witness until a human has read the scan")
_HEADS_ONE_MISREADING = (
    "the page's year differs from the year the head gives in one digit, by"
    " the very substitution that separates the head from the run's number,"
    " so ONE misreading explains both and the page is not a second witness:"
    " Edward IV's years begin in March 1461, so the units digit of his"
    " regnal number is the units digit of the year")


def _bracketed(rows: list, ymd: dict, heads: list, left: dict,
               seen: collections.Counter, far: list | None = None) -> None:
    """The rows whose own head figure the run around them refutes.

    -> appends a candidate per row to `heads`, or a refusal to `left`. Reads
    nothing but the corpus: which year the entry's own PAGE prints is
    `page_witness`'s, asked in `head_proposals`.

    `far` collects, beside the refusal `_HEADS_FAR` (which still names
    them), the rows whose run is bracketed by one number more than one
    character from their figure -- two or more years from it, giving their
    day a date -- for `head_seen_proposals`, which moves one only where its
    head was read on its scan.

    A run here is a maximal stretch of entries carrying ONE figure, in
    enrolment order -- equality, not `_same_head`, because both figures here
    are ones the reign had. Its neighbours are the nearest SOUND rows on
    either side carrying any other figure: sound meaning the reign had the
    figure and the row's date is the one that figure gives its day, so the
    row's head and its date are one reading. Where both neighbours carry the
    same number, one character from the run's figure and two or more years
    from it, the run is a candidate, because a calendar prints its rolls in
    order: a run of 28 between pages of 23 is a roll printed out of its
    order or a head misread, and the entry's own page says which.

    Both sides, because the misreads cluster: where a volume's heads read 23
    and 28 by turns, every sound run of 23 is ALSO bracketed by 28s -- 8,732
    rows on the served corpus of 2026-10-03 whose pages print their own head's
    year -- so the bracket is a reason to ask the page and never an answer."""
    agrees = []
    for e in rows:
        t = ymd.get(e["id"])
        agrees.append(bool(
            e["reign"] and t and reigns.reign_year_exact(
                e["reign"], e["regnal_year"], t[1], t[2]) == t[0]))
    i, n = 0, len(rows)
    while i < n:
        figure, j = rows[i]["regnal_year"], i
        while j + 1 < n and rows[j + 1]["regnal_year"] == figure:
            j += 1
        before = next((rows[k]["regnal_year"] for k in range(i - 1, -1, -1)
                       if agrees[k] and rows[k]["regnal_year"] != figure), None)
        after = next((rows[k]["regnal_year"] for k in range(j + 1, n)
                      if agrees[k] and rows[k]["regnal_year"] != figure), None)
        number = before if before is not None and before == after else None
        for k in range(i, j + 1) if number is not None else ():
            e = rows[k]
            if not agrees[k] or (e["vol_reign"] and e["vol_reign"] != e["reign"]):
                continue
            if not _one_digit_misread(figure, number):
                left[_HEADS_FAR].append(e["slug"])
                if far is not None and abs(number - figure) >= 2:
                    y, mo, d = ymd[e["id"]]
                    new_year = reigns.reign_year_exact(e["reign"], number,
                                                       mo, d)
                    iso = real_date(new_year, mo, d) if new_year else None
                    if iso is not None:
                        far.append({"entry": e, "figure": figure,
                                    "number": number, "old_year": y,
                                    "new_year": new_year, "new_date": iso})
                continue
            if abs(number - figure) < 2:
                # A new roll, or a turnover: one year is what both look like.
                seen["bracketed by the next or the last regnal year"] += 1
                continue
            y, mo, d = ymd[e["id"]]
            new_year = reigns.reign_year_exact(e["reign"], number, mo, d)
            iso = real_date(new_year, mo, d) if new_year else None
            if iso is None:
                left[_HEADS_NO_DAY].append(e["slug"])
                continue
            seen["bracketed by one number a character from its head"] += 1
            heads.append({"entry": e, "figure": figure, "number": number,
                          "old_year": y, "new_year": new_year,
                          "new_date": iso})
        i = j + 1


def head_proposals(conn: sqlite3.Connection, got: dict,
                   pages_for) -> tuple[list[dict], dict]:
    """-> (the cells `apply_heads` would write, {why not: [slugs]}).

    `got` is `survey`'s, and `got["heads"]` the rows `_bracketed` admits. The
    entry's own page decides: the year its margin prints above the entry,
    read back through the parser that read it (`page_witness`, from
    `ocr_tesseract.cached_pages`, which writes nothing and fetches nothing),
    must be EXACTLY the year the bracketing number gives the entry's day.
    Three printed things then name one year -- the heads of the pages around
    it, the margin of its own page, and its head figure a character away --
    and the date, the year and the regnal number move together."""
    _walked(got)
    cands = got["heads"]
    if len(cands) > MAX_HEADS:
        raise TooManyHeads(
            f"{len(cands)} entries are bracketed by one number a character"
            f" from their head and the ceiling is {MAX_HEADS}, the whole class"
            " on the served corpus of 2026-10-03. Exceeding it means"
            " reign_year_exact, real_date or the bracket has changed meaning;"
            " re-measure it and move MAX_HEADS deliberately rather than"
            " re-dating the difference in silence.")
    left: dict = collections.defaultdict(list)
    for why, slugs in got["heads_left"].items():
        left[why].extend(slugs)
    witness = (page_witness(conn, [(c["entry"],) for c in cands], pages_for)
               if cands else {})
    cells = []
    for c in cands:
        e = c["entry"]
        page_year, why = witness.get(e["id"], (None, _HELD_NOT_READ))
        if why is None and page_year != c["new_year"]:
            why = _HEADS_OWN if page_year == c["old_year"] else _HEADS_ANOTHER
        elif why is None and _one_misreading(c):
            why = _HEADS_ONE_MISREADING
        if why:
            left[why].append(e["slug"])
            continue
        cells.extend(_head_cells(c, page_year))
    return cells, left


def _one_misreading(c: dict) -> bool:
    """Could one misreading have made BOTH the head and the page disagree?

    The page is a second witness only when its year could not have been
    misread from the head's year by the same glyph that separates the head
    from the run's number. Under Edward IV it can: his regnal year begins 4
    March 1461, so for most of every year the year is 1460 plus the figure,
    the units digit of the head is the units digit of the margin, and one
    3/8 confusion in the type turns a sound `3 EDWARD IV.` over a misread
    `1468.` into exactly what a misread head over a sound margin looks like.
    The review of the first commit found it on scans: leaf 296 of
    `calendarpatentr14offigoog` prints `3 EDWARD IV.--PART II.` over
    `1463.`, and 29 such entries had been moved to 1468. 129 rows of the
    first 9,907, all in Edward IV volumes, have this shape; the refusal costs
    the right ones among them too, because the page cannot tell them apart."""
    diff = _differing_digits(c["new_year"], c["old_year"])
    return (diff is not None and len(diff) == 1
            and _misread_glyph(c["new_year"], c["old_year"])
            == _misread_glyph(c["number"], c["figure"]))


def _head_cells(c: dict, page_year: int) -> list[dict]:
    """The cell-ledger rows of one re-dated entry, every one stating why.

    The why says what was READ, not that the scan was misread: on one page
    in 22 sampled the book itself prints the wrong figure -- leaf 232 of
    `calendarpatentr03blacgoog` is headed `21 EDWARD I.` over `1296.`, above
    a pardon for the Scottish war dated at Berwick, which is 24 Edward I."""
    from etl import refile
    e = c["entry"]
    why = (f"its head figure reads {c['figure']}; the nearest sound entries on"
           f" both sides carry {c['number']}, one character from it, which"
           f" gives {c['new_date'][5:]} the year {c['new_year']}, and the"
           f" entry's own page prints {page_year}.")
    moves = [("entry_date", e["entry_date"], c["new_date"]),
             ("year", e["year"], c["new_year"]),
             ("regnal_year", c["figure"], c["number"])]
    return [dict(refile._row("entries", e["id"], e["slug"], col, old, new,
                             why), proposed_by=HEADS_PROPOSER)
            for col, old, new in moves]


def unread_of(left: dict) -> set:
    """The entries `head_proposals` left because their page could not be read
    here -- no page of the volume, or no reading of the entry on it: no
    verdict on them was reached, so none may be recorded.

    Both, and not only the first: `ocr_tesseract.cached_pages` hands a leaf
    missing from the cache over as an EMPTY page, so a partial cache reads as
    "not read", and the review of the first commit withdrew 19 entries that
    way under a note saying their page no longer prints the year -- exit 0,
    and the gate green over the late dates. The cost is that an entry whose
    reading truly drifted stays `proposed` rather than `withdrawn`, which the
    gate then reports, rather than a withdrawal nobody can see."""
    return set(left.get(_HELD_NO_PAGE, ())) | set(left.get(_HELD_NOT_READ, ()))


def apply_heads(conn: sqlite3.Connection, cells: list[dict],
                path: str | None = None, write: bool = True,
                unread: set | None = None) -> int:
    """Write the cells, every original on disk first. -> cells written.

    Through `etl.refile.write_cells`, as `etl.regnalturnover.apply_reach`
    does and for its reasons: a row's status is read off THIS corpus, the
    originals are saved before the corpus is written, rows are found by slug,
    and a ledger row nothing proposes any more is withdrawn only on its
    page's word -- `unread` names the entries whose page this run could not
    read, and None keeps every row."""
    from etl import refile
    path = path or HEADS_LEDGER
    keep = ({r["slug"] for r in refile.read_day_ledger(path)}
            if unread is None else set(unread))
    return refile.write_cells(conn, cells, path, decided_by=HEADS_PROPOSER,
                              withdrawn=HEADS_WITHDRAWN,
                              undo="--heads --revert", write=write,
                              keep=frozenset(keep), owner=HEADS_PROPOSER)


def revert_heads(conn: sqlite3.Connection,
                 path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original the head repair wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or HEADS_LEDGER,
                               owner=HEADS_PROPOSER)


def heads_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the head ledger settled
    (`refile.entries_held`), read off the corpus and never the file."""
    from etl import refile
    return refile.entries_held(conn, path or HEADS_LEDGER)


# A head misread MORE than one character from its run, read on its scan
# (`--heads-seen`, 2026-12-14). Leaf 410 of `calendarpatentr02offigoog`
# (page 401) prints `11 RICHARD II.--PART II.` over `1388.`; Tesseract read
# the head `‘7 RICHARD I1.--Parr II.`, the first 1's broken flag as a mark and
# the second 1 as a 7, so the parser dated its 14 acts by 7, February 1384,
# between leaves dated 1388 under 11. 7 is a year the reign had, and two
# characters from 11, so `_bracketed` refuses it before its page is asked
# (`_HEADS_FAR`): one substitution is the heads pass's conservatism filter,
# and a digit lost, a digit gained or a second glyph admits every candidate.
# The far class on the served corpus of 2026-12-14 is 920 rows in 79 runs,
# mostly ONE digit lost or gained (`31` read `1`, `3` read `38`) and four runs
# two characters apart; 251 sit on pages printing the year the run's number
# gives (docs/review/2026-12-14-a-head-read-on-its-scan.md). The head read on
# its scan (`heads_seen.csv`, as `etl.regnalturnover --one-digit` reads it) is
# the witness that lets one move; the bracket and the page are checks.
HEADS_SEEN_LEDGER = os.path.join(ROOT, "data", "aalt", "head_seen_dates.csv")
HEADS_SEEN_PROPOSER = "etl.regnalmisread --heads-seen"
HEADS_SEEN_WITHDRAWN = ("no longer proposed: the run around this entry no"
                        " longer carries the number its head, read on its"
                        " scan, prints, or its own page no longer prints the"
                        " year that number gives it")
# A ceiling, set AT the size of the class the proposals are drawn from: every
# row `_bracketed` collects as far (a figure its reign had, its date the one
# that figure gives, in a run between sound rows of ONE other number more
# than one character from it and two or more years away, which gives the
# entry's own day a date): 920 on the served corpus of 2026-12-14. NOTHING is
# truncated: `head_seen_proposals` raises and nothing is written.
MAX_HEADS_SEEN = 920


class TooManyHeadsSeen(RuntimeError):
    """More entries want a scan-read head's re-dating than their class."""


_SEEN_RANGE = ("the head in force over its page prints a range, which"
               " `etl.regnalturnover --range` reads")
_SEEN_NOT_STATED = ("the parser reads another number over it on its page"
                    " than the entry states")
_SEEN_UNSEEN = ("the head the parser read over it has not been read on its"
                " scan (heads_seen.csv holds no confirmed reading of that"
                " leaf)")
_SEEN_READ_ANOTHER = ("heads_seen.csv's reading of that leaf records another"
                      " number in the TSV than the parser read there, so it"
                      " is the record of another line")
_SEEN_PRINTS_ANOTHER = ("the head read on its scan prints another number than"
                        " the one the run around it carries, so the run, not"
                        " the head, is the doubtful part")


def head_seen_proposals(conn: sqlite3.Connection, got: dict, pages_for,
                        seen: dict | None = None
                        ) -> tuple[list[dict], dict]:
    """-> (the cells `apply_heads_seen` would write, {why not: [slugs]}).

    `got` is `survey`'s, and `got["heads_far"]` the rows `_bracketed`
    collects as more than one character from the number bracketing them. A
    row moves to the year that number gives its day where:

      * its own page, parsed from the cache as `page_witness` parses it,
        holds exactly one reading of it, under a single head (a range is
        `--range`'s) reading the figure it states, read from one leaf
        (`regnal_leaf`);
      * its page prints ONE year, exactly the year the bracketing number
        gives its day: the page is a second witness, and a page printing
        two can hand an act another act's year (`_HELD_TWO_YEARS`);
      * `heads_seen.csv` holds a `confirmed` reading of the head on that
        leaf that records the figure the parser read there and prints the
        bracketing number: the witness. Two characters admit every pair of
        figures, so no character test can say the head was misread; the
        scan can.

    The date, the year and the regnal number move together, as the heads
    pass moves them, through its writer and a ledger of their own."""
    from etl.regnalturnover import _read_by_key, read_heads_seen
    _walked(got)
    cands = got["heads_far"]
    if len(cands) > MAX_HEADS_SEEN:
        raise TooManyHeadsSeen(
            f"{len(cands)} entries are bracketed by one number more than one"
            f" character from their head and the ceiling is {MAX_HEADS_SEEN},"
            " the whole class on the served corpus of 2026-12-14. Exceeding"
            " it means reign_year_exact, real_date or the bracket has changed"
            " meaning; re-measure it and move MAX_HEADS_SEEN deliberately"
            " rather than re-dating the difference in silence.")
    seen = read_heads_seen() if seen is None else seen
    left: dict = collections.defaultdict(list)
    by_ident = collections.defaultdict(list)
    for c in cands:
        by_ident[ia_identifier(c["entry"]["source_url"])].append(c)
    text = _readings(conn, [c["entry"]["id"] for c in cands]) if cands else {}
    cells = []
    for ident, cs in sorted(by_ident.items(), key=lambda kv: kv[0] or ""):
        pages = pages_for(ident) if ident else None
        if pages is None:
            left[_HELD_NO_PAGE].extend(c["entry"]["slug"] for c in cs)
            continue
        e0 = cs[0]["entry"]
        read = _read_by_key(_parse_pages(pages, ident, e0["vol_reign"]
                                         or e0["reign"], split=True),
                            head_leaf=True)
        for c in cs:
            e = c["entry"]
            readings = read.get((e["leaf"], e["raw_date_text"], text[e["id"]]))
            if not readings:
                left[_HELD_NOT_READ].append(e["slug"])
                continue
            if len(readings) > 1:
                left[_HELD_AMBIGUOUS].append(e["slug"])
                continue
            first, second, page_year, years, head_leaf = next(iter(readings))
            why = _seen_refusal(c, ident, first, second, page_year, years,
                                head_leaf, seen)
            if why:
                left[why].append(e["slug"])
                continue
            cells.extend(_head_seen_cells(c, head_leaf, page_year))
    return cells, left


def _seen_refusal(c: dict, ident: str, first, second, page_year, years,
                  head_leaf, seen: dict) -> str | None:
    """Why this far row may not move, or None. The page is asked before the
    scan, so a refusal for want of a reading names only rows the page would
    let move: those are the heads worth reading next."""
    if first is not None:
        return _SEEN_RANGE
    if second != c["figure"]:
        return _SEEN_NOT_STATED
    if not page_year:
        return _HELD_NO_YEAR
    if len(set(years or ())) > 1:
        return _HELD_TWO_YEARS
    if page_year != c["new_year"]:
        return _HEADS_OWN if page_year == c["old_year"] else _HEADS_ANOTHER
    head = seen.get((ident, head_leaf)) if head_leaf is not None else None
    if not head or head.get("status") != "confirmed":
        return _SEEN_UNSEEN
    if head.get("read") != c["figure"]:
        return _SEEN_READ_ANOTHER
    if (head.get("printed") or "").strip() != str(c["number"]):
        return _SEEN_PRINTS_ANOTHER
    return None


def _head_seen_cells(c: dict, head_leaf, page_year: int) -> list[dict]:
    """The cell-ledger rows of one re-dated entry, every one stating why."""
    from etl import refile
    e = c["entry"]
    why = (f"its head figure reads {c['figure']}; the head on leaf {head_leaf},"
           f" read on its scan (heads_seen.csv), prints {c['number']}, and the"
           f" nearest sound entries on both sides carry {c['number']}, which"
           f" gives {c['new_date'][5:]} the year {c['new_year']}; the entry's"
           f" own page prints {page_year}.")
    moves = [("entry_date", e["entry_date"], c["new_date"]),
             ("year", e["year"], c["new_year"]),
             ("regnal_year", c["figure"], c["number"])]
    return [dict(refile._row("entries", e["id"], e["slug"], col, old, new,
                             why), proposed_by=HEADS_SEEN_PROPOSER)
            for col, old, new in moves]


def apply_heads_seen(conn: sqlite3.Connection, cells: list[dict],
                     path: str | None = None, write: bool = True,
                     unread: set | None = None) -> int:
    """Write the cells, every original on disk first. -> cells written.
    `apply_heads`'s writer and contract, with this pass's own ledger."""
    from etl import refile
    path = path or HEADS_SEEN_LEDGER
    keep = ({r["slug"] for r in refile.read_day_ledger(path)}
            if unread is None else set(unread))
    return refile.write_cells(conn, cells, path,
                              decided_by=HEADS_SEEN_PROPOSER,
                              withdrawn=HEADS_SEEN_WITHDRAWN,
                              undo="--heads-seen --revert", write=write,
                              keep=frozenset(keep), owner=HEADS_SEEN_PROPOSER)


def revert_heads_seen(conn: sqlite3.Connection,
                      path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original this pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or HEADS_SEEN_LEDGER,
                               owner=HEADS_SEEN_PROPOSER)


def heads_seen_held(conn: sqlite3.Connection,
                    path: str | None = None) -> dict:
    """What THIS corpus holds of every entry this pass's ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or HEADS_SEEN_LEDGER)


COMPANIONS_HEADS = """
Dates moved by years, and regnal numbers with them. Run these next, in order:

    python3 -m etl.refile <db>                  # report: must refile 0
    python3 -m etl.sequence <db> --apply        # dates out of enrolment order
    python3 -m etl.precompute <db>              # the decade facets
    python3 -m etl.personconflation <db> --lives-only   # the lifetime bands
    python3 -m etl.collapsedday <db> --cache <tess_cache> --workers 2
                                                # report, the day gate: a row
                                                # given its regnal year or date
                                                # may now take the day printed
                                                # beside it (76 acts, 30 Nov
                                                # 2026); read each on its crop
                                                # before --apply
  and re-derive the volume aggregates (etl.db.recount_stored_totals +
  stamp_corpus): a volume that advertised a misread year in its title moves.
"""


COMPANIONS_HEADS_SEEN = """
Dates moved by years, and regnal numbers with them. Run these next, in order:

    python3 -m etl.refile <db>                  # report: must refile 0
    python3 -m etl.sequence <db>                # REPORT ONLY: a run written in
                                                # part leaves rows under the
                                                # misread head beside rows
                                                # written right, and --apply
                                                # would mark the right ones
                                                # uncertain (2 of the 5 it
                                                # named on 2026-12-14); mark a
                                                # row its report names wrongly
                                                # with --only, read on its scan
    python3 -m etl.precompute <db> --only facets    # the decade facets
    python3 -m etl.personconflation <db> --lives-only   # the lifetime bands
  and re-derive the volume aggregates (etl.db.recount_stored_totals +
  stamp_corpus).
"""


def _report_heads(got: dict, cells: list[dict], left: dict) -> None:
    """What the head repair found, and how much of the corpus it saw."""
    seen = got["seen"]
    re_dated = {c["slug"]: c for c in cells if c["column"] == "regnal_year"}
    print("\nthe head its run and its page refute")
    for k in ("bracketed by one number a character from its head",
              "bracketed by the next or the last regnal year"):
        print(f"  {seen[k]:>9,}  {k}")
    print(f"  this pass re-dates {_plural(len(re_dated), 'entry', 'entries')}"
          f" in {_plural(len({c['slug'].rsplit('-', 1)[0] for c in re_dated.values()}), 'volume', 'volumes')},"
          f" where the entry's own page prints the year the number around it"
          f" gives")
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {', '.join(slugs[:3])}")
    by = collections.Counter(
        (c["slug"].rsplit("-", 1)[0], c["old"], c["new"])
        for c in re_dated.values())
    for (vol, old, new), n in by.most_common(12):
        print(f"  {n:>9,}  {vol}: head read {old}, the run and the page {new}")


COMPANIONS = """
Run these next, in this order. etl.sequence reads regnal_year as well as the
date, so the number correction needs it too: the 4,833 corrected on
2026-09-29 were declared to need no companion, and left 2 marks pending.

    python3 -m etl.refile <db> --apply          # entries filed under the wrong reign
    python3 -m etl.sequence <db> --apply        # dates out of enrolment order
    python3 -m etl.precompute <db>              # the decade facet keeps old counts
    python3 -m etl.personconflation <db> --lives-only   # the lifetime bands
    python3 -m etl.collapsedday <db> --cache <tess_cache> --workers 2
                                                # report, the day gate: a row
                                                # given its regnal year or date
                                                # may now take the day printed
                                                # beside it (76 acts, 30 Nov
                                                # 2026); read each on its crop
                                                # before --apply
  and, where dates moved, re-derive the volume aggregates
  (etl.db.recount_stored_totals + stamp_corpus): a volume's span is its
  dates, and both date repairs move them.

The lifetime bands count DATED entries, so dating an undated one leaves a
person's bands one short of the record: on 2026-10-01 the owner's own check
caught /person/thomas-wake reading "the bands hold 1,221 of 1,222". No date
repair before it had listed the rebuild, and rebuilding from the unrepaired
corpus moved 324 persons' bands that earlier repairs had left stale.
"""


def _report_heads_seen(got: dict, cells: list[dict], left: dict) -> None:
    """What the scan-read head repair found, and how much it saw."""
    re_dated = {c["slug"]: c for c in cells if c["column"] == "regnal_year"}
    far = got["heads_far"]
    print("\nthe head its scan, its run and its page refute, more than one"
          " character from its run")
    print(f"  {len(far):>9,}  bracketed by one number more than one character"
          f" from its head, two or more years away")
    print(f"  this pass re-dates {_plural(len(re_dated), 'entry', 'entries')}"
          f" in {_plural(len({c['slug'].rsplit('-', 1)[0] for c in re_dated.values()}), 'volume', 'volumes')},"
          f" where heads_seen.csv reads the head on its scan as the number"
          f" around it and the entry's own page prints the year it gives")
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {', '.join(slugs[:3])}")
    by = collections.Counter(
        (c["slug"].rsplit("-", 1)[0], c["old"], c["new"])
        for c in re_dated.values())
    for (vol, old, new), n in by.most_common(12):
        print(f"  {n:>9,}  {vol}: head read {old}, the scan, the run and the"
              f" page {new}")


def _report_hundreds(got: dict, rows: list[dict]) -> None:
    """The hundreds-digit dating's count, its misreadings and its refusals."""
    left = got.get("hundreds_left", {})
    print(f"\nof the {len(got['undated']):,} undated rows whose run gives their"
          f" own day a date, the hundreds-digit dating dates {len(rows):,},"
          f" on {len({(r['volume_code'], r['leaf']) for r in rows}):,} pages")
    for glyph, n in collections.Counter(
            r["note"].rsplit(": ", 1)[-1] for r in rows).most_common():
        print(f"  {n:>6,}  {glyph}")
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {slugs[0]}")


def _report_seen(got: dict, rows: list[dict], key: str = "seen_left",
                 what: str = "the page year read on the scan") -> None:
    """A dating by a page year read on the scan: its count and refusals."""
    left = got.get(key, {})
    print(f"\nof the {len(got['undated']):,} undated rows whose run gives their"
          f" own day a date, {what} dates"
          f" {len(rows):,}, on"
          f" {len({(r['volume_code'], r['leaf'] or r['page_number']) for r in rows}):,}"
          f" pages")
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {slugs[0]}")


def _report_first(got: dict, rows: list[dict], key: str = "iowa_first",
                  how: str = "the first head and the year their page prints"
                  ) -> None:
    """The dating before a volume's first head: its count and refusals."""
    left = got.get(f"{key}_left", {})
    print(f"\nof the {got.get(f'{key}_asked', 0):,} undated Iowa rows"
          f" before their volume's first row stating a regnal year, {how}"
          f" date {len(rows):,},"
          f" on {len({(r['volume_code'], r['page_number']) for r in rows}):,}"
          f" pages of"
          f" {len({r['volume_code'] for r in rows}):,} volumes")
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {slugs[0]}")


def _plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def _report(got: dict, rows: list[dict], dated: list[dict] = (),
            given: list[dict] | None = None,
            units: list[dict] | None = None) -> None:
    """What this run found, and how much of the corpus it saw finding it.

    `given` is the undated repair's proposals, or None when no page was
    consulted (`--only numbers`, `--only dates` or `--only units`), which is
    said rather than reported as nothing to do. `units` is the units
    re-dating's proposals, which are `got`'s own when not passed."""
    seen = got["seen"]
    print("what the walk was offered, and what it found")
    for k in ("rows walked", "impossible regnal number"):
        print(f"  {seen[k]:>9,}  {k}")
    print(f"\nof the {seen['impossible regnal number']:,} whose regnal number"
          f" no part of the reign ever had, this pass corrects"
          f" {len(rows):,} in {got['volumes']} volumes")
    for why, slugs in sorted(got["left"].items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {slugs[0]}")
    if rows:
        by_misread = collections.Counter(r["misread"] for r in rows)
        print("\nthe substitution, counted (the negative control for a random"
              " pair is 18.9%, flat across all pairs)")
        for m, n in by_misread.most_common(10):
            print(f"  {n:>9,}  {m}")
        by_vol = collections.Counter(r["volume_code"] for r in rows)
        print(f"\nworst volumes of the {len(by_vol)}")
        for v, n in by_vol.most_common(10):
            print(f"  {n:>9,}  {v}")
        conf = collections.Counter(r["date_confidence"] for r in rows)
        print("\ndate_confidence, untouched by this pass: "
              + ", ".join(f"{k} {n:,}" for k, n in conf.most_common()))
    else:
        print("\nnothing to correct: every regnal number this corpus records"
              " is one its reign really had, or is further than one character"
              " from the number the entry's own date implies")
    pages = {(r["volume_code"], r["leaf"]) for r in dated}
    vols = {r["volume_code"] for r in dated}
    print(f"\nof the {len(got['outvoted']):,} entries their own run outvotes,"
          f" this pass re-dates {_plural(len(dated), 'entry', 'entries')} on"
          f" {_plural(len(pages), 'page', 'pages')} in"
          f" {_plural(len(vols), 'volume', 'volumes')}")
    for why, slugs in sorted(got["redate_left"].items(),
                             key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {slugs[0]}")
    for m, n in collections.Counter(r["misread"] for r in dated).most_common():
        print(f"  {n:>9,}  {m}, in the decade digit of the margin year")
    units = got.get("units", []) if units is None else units
    beyond = len(got.get("far", ())) + sum(
        len(s) for w, s in got.get("units_left", {}).items()
        if w in (EVEN, _UNITS_NO_VOTE))
    pages = {(r["volume_code"], r["leaf"]) for r in units}
    print(f"\nof the {beyond:,} entries whose figure is more than one character"
          f" from the number their own date implies, {len(got.get('far', ())):,}"
          f" are in a run that settles, and this pass re-dates"
          f" {_plural(len(units), 'entry', 'entries')} on"
          f" {_plural(len(pages), 'page', 'pages')} in"
          f" {_plural(len({r['volume_code'] for r in units}), 'volume', 'volumes')},"
          f" where one misreading turned the run's number into the head figure"
          f" and the run's year into the margin's")
    for why, slugs in sorted(got.get("units_left", {}).items(),
                             key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {slugs[0]}")
    for m, n in collections.Counter(r["misread"] for r in units).most_common():
        print(f"  {n:>9,}  {m}, in the units digit of the margin year and in"
              f" the head figure")
    print(f"\nof the {seen['undated, impossible regnal number']:,} UNDATED"
          f" entries whose regnal number no part of the reign ever had,"
          f" {len(got['undated']):,} are in a run whose head gives their own"
          f" day a date")
    if given is None:
        print("  no page was consulted, so none is dated (--only)")
        return
    pages = {(r["volume_code"], r["leaf"]) for r in given}
    print(f"  this pass dates {_plural(len(given), 'entry', 'entries')} on"
          f" {_plural(len(pages), 'page', 'pages')} in"
          f" {_plural(len({r['volume_code'] for r in given}), 'volume', 'volumes')},"
          f" where the year their page prints is the same year")
    for why, slugs in sorted(got["held_left"].items(),
                             key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {slugs[0]}")
    for m, n in collections.Counter(r["misread"] for r in given).most_common():
        print(f"  {n:>9,}  {m}, in the head figure the run outvotes")


USAGE = """usage: python3 -m etl.regnalmisread <db> [--write-ledger|--apply|--revert] [--only numbers|dates|units|undated|hundreds|seen|misread|iowa|iowaseen|iowaday|iowadayseen|iowatwo|iowafirst|iowafirstday|iowafirstseen|iowafirsttwo|iowafirstprinted] [--cache DIR] [--texts DIR]
       python3 -m etl.regnalmisread <db> --heads [--write-ledger|--apply|--revert] [--cache DIR] [--ledger CSV]

Corrects a regnal number that belongs to no part of its reign to the one the
entry's own date implies, where the two differ by exactly one character;
re-dates an entry whose margin year its own run refutes by one decade digit;
re-dates one whose margin year its run refutes in the units digit, two or
more years out, by the misreading its own head figure carries; and dates an
UNDATED entry where the year its own page prints is the year its run's head
gives its own day, reading the page from the Tesseract cache in --cache;
and dates one whose page prints that year with its hundreds digit misread,
on a page printing one year; and dates one whose page's year Tesseract could
not read, where the year read on its scan (page_years_seen.csv) is that year;
and one whose page's year Tesseract misread, where the year read on its scan
is that year; and dates an undated entry of an Iowa volume, which has no
Tesseract page, where the one year its page prints in the Iowa text (--texts)
is the year its run's head gives its own day; and one whose Iowa page's
text holds no margin year, where the year read on its page PDF
(iowa_page_years_seen.csv) is that year; and one whose opening stands on
more than one page, placed on the one page where the line it begins on
opens with its own margin day; and one so placed on a page whose text holds
no margin year, where the year read on that page's PDF is that year;
and one that stands before its volume's first row stating a regnal year,
where the one year its page prints is the year that head's number gives
its own day; and one so standing whose opening stands on more than one
page, placed on the one page where the line it begins on opens with its
own margin day; and one so standing on a page whose text holds no margin
year, where the year read on that page's PDF is the year the head gives;
and one so standing on a page printing two years, where the year printed
above its own first line (iowa_rows_seen.csv) is the year the head gives;
and one of those whose page PDF prints another day beside that line than
the text read, dated by the printed day, its margin text with it.
Reports and writes nothing unless told to.
--only confines a write or a revert to one of the repairs: they landed
on different days, and undoing one must not undo another. --heads re-dates an entry whose head figure is a
year its reign had, where the nearest sound entries on both sides carry one
number a character from it and the entry's own page prints the year that
number gives; it keeps its own cell ledger and is never part of --apply.
"""

# What each repair is called when it reports, beside the ledger it writes.
DONE = {"numbers": ("corrected", "regnal numbers"),
        "dates": ("re-dated", "dates"),
        "units": ("re-dated by the units digit", "units-digit dates"),
        "undated": ("dated", "undated readings"),
        "hundreds": ("dated by the hundreds digit",
                     "hundreds-digit dates"),
        "seen": ("dated by the page year read on its scan",
                 "dates from page years read on the scan"),
        "misread": ("dated by the page year read on its scan where the TSV"
                    " misread it",
                    "dates from misread page years read on the scan"),
        "iowa": ("dated by the year their Iowa page prints",
                 "dates from Iowa page years"),
        "iowaseen": ("dated by the year their Iowa page prints, read on its"
                     " page PDF",
                     "dates from Iowa page years read on the page PDF"),
        "iowaday": ("dated by the year their Iowa page prints, the page"
                    " found by their own margin day",
                    "dates from Iowa page years, the page found by its"
                    " margin day"),
        "iowadayseen": ("dated by the year their Iowa page prints, the page"
                        " found by their own margin day and its year read"
                        " on its page PDF",
                        "dates from Iowa page years read on the page PDF,"
                        " the page found by its margin day"),
        "iowatwo": ("dated by the year in force at their own first line on"
                    " an Iowa page printing two years",
                    "dates from the year at an Iowa row's own line"),
        "iowafirst": ("dated by their volume's first head and the year their"
                      " Iowa page prints",
                      "dates from an Iowa volume's first head and its page"
                      " years"),
        "iowafirstday": ("dated by their volume's first head and the year"
                         " their Iowa page prints, the page found by their"
                         " own margin day",
                         "dates from an Iowa volume's first head, the page"
                         " found by its margin day"),
        "iowafirstseen": ("dated by their volume's first head and the year"
                          " their Iowa page prints, read on its page PDF",
                          "dates from an Iowa volume's first head and page"
                          " years read on the page PDF"),
        "iowafirsttwo": ("dated by their volume's first head and the year in"
                         " force at their own first line on an Iowa page"
                         " printing two years",
                         "dates from an Iowa volume's first head and the year"
                         " at the row's own line"),
        "iowafirstprinted": ("dated by their volume's first head and the day"
                             " their Iowa page prints beside their own first"
                             " line, where the text misread it",
                             "dates from an Iowa volume's first head and the"
                             " day printed beside the row's own line")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.regnalmisread", usage=USAGE,
                                 add_help=True)
    ap.add_argument("db", help="the database to read (and, with --apply, write)")
    ap.add_argument("--write-ledger", action="store_true",
                    help="capture every original before anything is written")
    ap.add_argument("--apply", action="store_true",
                    help="make the repairs; writes their ledgers first")
    ap.add_argument("--revert", action="store_true",
                    help="put every acted row's originals back")
    ap.add_argument("--only", choices=tuple(DONE),
                    help="confine --write-ledger, --apply or --revert to one"
                         " repair")
    ap.add_argument("--cache", default=CACHE,
                    help="the Tesseract cache the undated repair reads pages"
                         " from (read, never written)")
    ap.add_argument("--texts", default=IOWA_TEXTS,
                    help="the Iowa volumes' text the Iowa dating reads pages"
                         " from (read, never written)")
    ap.add_argument("--heads", action="store_true",
                    help="the head misread as a year its reign had, where the"
                         " run around it and its own page refute it")
    ap.add_argument("--heads-seen", action="store_true",
                    help="the head misread more than one character from its"
                         " run, where its scan (heads_seen.csv), the run"
                         " around it and its own page refute it")
    ap.add_argument("--ledger", default=None,
                    help=f"--heads's cell ledger (default {HEADS_LEDGER}),"
                         f" or --heads-seen's ({HEADS_SEEN_LEDGER})")
    args = ap.parse_args(argv)
    if args.heads and args.heads_seen:
        ap.error("--heads and --heads-seen are two repairs with two ledgers;"
                 " run one at a time")
    if args.heads or args.heads_seen:
        flag = "--heads" if args.heads else "--heads-seen"
        if args.only:
            ap.error(f"--only names the repairs of --apply; {flag}"
                     " is its own")
        conn = connect(args.db)
        try:
            return _heads_main(conn, args,
                               _HEADS if args.heads else _HEADS_SEEN)
        finally:
            conn.close()
    if args.ledger:
        ap.error("--ledger is --heads's or --heads-seen's; the other repairs"
                 " keep their own files")

    specs = {"numbers": NUMBERS, "dates": DATES,       # looked up now, not at
             "units": UNITS, "undated": HELD,          # import
             "hundreds": HUNDREDS, "seen": SEEN,
             "misread": MISREAD, "iowa": IOWA, "iowaseen": IOWA_SEEN,
             "iowaday": IOWA_DAY, "iowadayseen": IOWA_DAY_SEEN,
             "iowatwo": IOWA_TWO, "iowafirst": IOWA_FIRST,
             "iowafirstday": IOWA_FIRST_DAY,
             "iowafirstseen": IOWA_FIRST_SEEN,
             "iowafirsttwo": IOWA_FIRST_TWO,
             "iowafirstprinted": IOWA_FIRST_PRINTED}
    kinds = (args.only,) if args.only else tuple(DONE)
    conn = connect(args.db)
    if args.revert:
        for k in kinds:
            n = revert(conn, read_ledger(ledger=specs[k]), ledger=specs[k])
            print(f"reverted {n:,} entries to their original {DONE[k][1]}")
        return 0

    got = survey(conn)
    found = {"numbers": proposals(conn, got),
             "dates": redate_proposals(conn, got),
             "units": units_proposals(conn, got)}
    if "undated" in kinds:          # the one repair that reads pages: ~40 s
        found["undated"] = held_proposals(
            conn, got, lambda ident: ocr_tesseract.cached_pages(ident,
                                                                args.cache))
    if "hundreds" in kinds:         # reads the pages again, one year a page
        found["hundreds"] = hundreds_proposals(
            conn, got, lambda ident: ocr_tesseract.cached_pages(ident,
                                                                args.cache))
    if "seen" in kinds:             # the page year read on the scan
        found["seen"] = seen_proposals(
            conn, got, lambda ident: ocr_tesseract.cached_pages(ident,
                                                                args.cache))
    if "misread" in kinds:          # the page year the TSV misread, on the scan
        found["misread"] = misread_proposals(
            conn, got, lambda ident: ocr_tesseract.cached_pages(ident,
                                                                args.cache))
    if "iowa" in kinds:             # the page year the Iowa text prints
        found["iowa"] = iowa_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        asked = got.get("iowa_asked", 0)
        if asked and len(got["iowa_left"].get(_IOWA_NO_TEXT, ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowaseen" in kinds:         # the Iowa page year read on its PDF
        found["iowaseen"] = iowa_seen_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        asked = got.get("iowa_seen_asked", 0)
        if asked and len(got["iowa_seen_left"].get(_IOWA_NO_TEXT,
                                                     ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowaday" in kinds:          # the page found by the row's own day
        found["iowaday"] = iowa_day_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        asked = got.get("iowa_day_asked", 0)
        if asked and len(got["iowa_day_left"].get(_IOWA_NO_TEXT,
                                                    ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowadayseen" in kinds:      # that page's year read on its PDF
        found["iowadayseen"] = iowa_day_seen_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        asked = got.get("iowa_day_seen_asked", 0)
        if asked and len(got["iowa_day_seen_left"].get(_IOWA_NO_TEXT,
                                                         ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowatwo" in kinds:          # the year at the row's own line
        found["iowatwo"] = iowa_two_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        asked = got.get("iowa_two_asked", 0)
        if asked and len(got["iowa_two_left"].get(_IOWA_NO_TEXT,
                                                    ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowafirst" in kinds:        # before the volume's first head
        found["iowafirst"] = iowa_first_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        # The rows that reached a page reader, not every row asked: a
        # held row or a day no calendar holds is refused before any page
        # is read, so against `asked` this never fired (343 of 345, the
        # review of 2026-11-26), and a run with no texts withdrew every
        # proposal and exited 0.
        asked = got.get("iowa_first_candidates", 0)
        if asked and len(got["iowa_first_left"].get(_IOWA_NO_TEXT,
                                                      ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowafirstday" in kinds:     # before the head, placed by its own day
        found["iowafirstday"] = iowa_first_day_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        # The rows that reached a page reader, not every row asked: a
        # held row or a day no calendar holds is refused before any page
        # is read, so against `asked` this never fired (343 of 345, the
        # review of 2026-11-26), and a run with no texts withdrew every
        # proposal and exited 0.
        asked = got.get("iowa_first_day_candidates", 0)
        if asked and len(got["iowa_first_day_left"].get(_IOWA_NO_TEXT,
                                                          ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowafirstseen" in kinds:    # before the head, its page read on the PDF
        found["iowafirstseen"] = iowa_first_seen_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        # The rows that reached a page reader, not every row asked (the
        # review of 2026-11-26, above).
        asked = got.get("iowa_first_seen_candidates", 0)
        if asked and len(got["iowa_first_seen_left"].get(_IOWA_NO_TEXT,
                                                           ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowafirsttwo" in kinds:     # before the head, the year at its line
        found["iowafirsttwo"] = iowa_first_two_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        # The rows that reached a page reader, not every row asked (the
        # review of 2026-11-26, above).
        asked = got.get("iowa_first_two_candidates", 0)
        if asked and len(got["iowa_first_two_left"].get(_IOWA_NO_TEXT,
                                                          ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    if "iowafirstprinted" in kinds:  # the day printed beside its line
        found["iowafirstprinted"] = iowa_first_printed_proposals(
            conn, got, lambda code: iowa_text(code, args.texts))
        # The rows that reached a page reader, not every row asked (the
        # review of 2026-11-26, above).
        asked = got.get("iowa_first_printed_candidates", 0)
        if asked and len(got["iowa_first_printed_left"].get(
                _IOWA_NO_TEXT, ())) == asked:
            print(f"no Iowa volume's text is under {args.texts}, so none of"
                  f" the {asked:,} undated Iowa rows can be read against its"
                  " page; nothing written. Pass --texts, or --only another"
                  " repair.", file=sys.stderr)
            return 2
    _report(got, found["numbers"], found["dates"], found.get("undated"),
            found["units"])
    if "hundreds" in found:
        _report_hundreds(got, found["hundreds"])
    if "seen" in found:
        _report_seen(got, found["seen"])
    if "misread" in found:
        _report_seen(got, found["misread"], "misread_left",
                     "the page year the TSV misread, read on the scan,")
    if "iowa" in found:
        _report_seen(got, found["iowa"], "iowa_left",
                     "the year an Iowa page prints")
    if "iowaday" in found:
        _report_seen(got, found["iowaday"], "iowa_day_left",
                     "the year an Iowa page prints, the page found by the"
                     " row's own margin day,")
    if "iowaseen" in found:
        _report_seen(got, found["iowaseen"], "iowa_seen_left",
                     "the year an Iowa page prints, read on its page PDF,")
    if "iowadayseen" in found:
        _report_seen(got, found["iowadayseen"], "iowa_day_seen_left",
                     "the year an Iowa page prints, the page found by the"
                     " row's own margin day and its year read on its page"
                     " PDF,")
    if "iowatwo" in found:
        _report_seen(got, found["iowatwo"], "iowa_two_left",
                     "the year in force at an Iowa row's own first line on a"
                     " page printing two years,")
    if "iowafirst" in found:
        _report_first(got, found["iowafirst"])
    if "iowafirstday" in found:
        _report_first(got, found["iowafirstday"], "iowa_first_day",
                      "the first head and the year their page prints, the"
                      " page found by their own margin day,")
    if "iowafirstseen" in found:
        _report_first(got, found["iowafirstseen"], "iowa_first_seen",
                      "the first head and the year their page prints, read"
                      " on its page PDF,")
    if "iowafirsttwo" in found:
        _report_first(got, found["iowafirsttwo"], "iowa_first_two",
                      "the first head and the year at their own line on a"
                      " page printing two years,")
    if "iowafirstprinted" in found:
        _report_first(got, found["iowafirstprinted"], "iowa_first_printed",
                      "whose own line their page PDF reads beside another"
                      " day than their text, the first head and the printed"
                      " day")

    if args.write_ledger or args.apply:
        for k in kinds:
            n = write_ledger(found[k], ledger=specs[k])
            print(f"\nledger: {n:,} rows at"
                  f" {os.path.relpath(specs[k].path, ROOT)}")
    if args.apply:
        done = {}
        for k in kinds:
            done[k] = apply_correction(conn, read_ledger(ledger=specs[k]),
                                       ledger=specs[k])
            print(f"{DONE[k][0]} {done[k]:,} entries")
        print(COMPANIONS if any(done.values()) else
              "\nnothing was written, so nothing follows")
    return 0


@dataclasses.dataclass(frozen=True)
class _HeadsMode:
    """One of the two head repairs, so one command body serves both: the
    flag, the module global naming its default ledger (read when called, as
    a test points it elsewhere), and its proposer, writer, reverter, reader
    and report."""
    flag: str
    ledger: str
    proposals: object
    apply: object
    revert: object
    held: object
    report: object
    companions: str


_HEADS = _HeadsMode("--heads", "HEADS_LEDGER",
                    lambda conn, got, pages: head_proposals(conn, got, pages),
                    apply_heads, revert_heads, heads_held, _report_heads,
                    COMPANIONS_HEADS)
_HEADS_SEEN = _HeadsMode(
    "--heads-seen", "HEADS_SEEN_LEDGER",
    lambda conn, got, pages: head_seen_proposals(conn, got, pages),
    apply_heads_seen, revert_heads_seen, heads_seen_held, _report_heads_seen,
    COMPANIONS_HEADS_SEEN)


def _heads_main(conn: sqlite3.Connection, args, mode=None) -> int:
    """`--heads` or `--heads-seen`. Exit 0 only when the command did what it
    is named for."""
    from etl.regnalturnover import _holds_a_page
    mode = mode or _HEADS
    path = args.ledger or globals()[mode.ledger]
    if args.revert:
        try:
            n, skipped = mode.revert(conn, path)
        except (RuntimeError, ValueError) as exc:
            print(f"etl.regnalmisread: {exc}", file=sys.stderr)
            return 1
        print(f"{n:,} originals put back from {path}")
        for line in skipped:
            print(f"  left alone  {line}")
        if n:
            print(mode.companions)
        if skipped or not n:
            print("etl.regnalmisread: "
                  + (f"{_plural(len(skipped), 'row was', 'rows were')} moved"
                     " by a later pass and left as it wrote them" if skipped
                     else f"nothing to put back: no row of {path} is acted on"
                          " this corpus"), file=sys.stderr)
            return 1
        return 0
    if not _holds_a_page(args.cache):
        # Every worktree is this case: data/aalt/tess_cache is a symlink into
        # the main checkout's ignored tess_cache.nosync, and dangles there.
        print(f"etl.regnalmisread: there is no page in a Tesseract cache at"
              f" {args.cache}, so none can be read and every entry would be"
              f" left for want of one. Pass --cache <the main checkout's"
              f" data/aalt/tess_cache>. Nothing was read or written.",
              file=sys.stderr)
        return 2
    got = survey(conn)
    try:
        cells, left = mode.proposals(
            conn, got,
            lambda ident: ocr_tesseract.cached_pages(ident, args.cache))
    except (RuntimeError, ValueError) as exc:
        print(f"etl.regnalmisread: {exc}", file=sys.stderr)
        return 1
    mode.report(got, cells, left)
    if not (args.write_ledger or args.apply):
        return 0
    entries = _plural(len({c["slug"] for c in cells}), "entry", "entries")
    try:
        n = mode.apply(conn, cells, path, write=args.apply,
                       unread=unread_of(left))
    except (RuntimeError, ValueError) as exc:
        print(f"etl.regnalmisread: {exc}", file=sys.stderr)
        return 1
    if not args.apply:
        print(f"\nledger: every original of {entries} at {path}; nothing"
              " written")
        return 0
    held = mode.held(conn, path)
    print(f"\nre-dated {entries} ({n:,} cells); the ledger at {path} settles"
          f" {held['entries']:,} entries this corpus holds, and it holds"
          f" {len(held['written']):,} of them as written")
    if held["unwritten"] or held["drifted"]:
        # The gate names this command as its repair, so it may not exit 0
        # over a corpus it has left as the gate would fail it.
        print(f"etl.regnalmisread: NOT re-dated: {len(held['unwritten'])}"
              f" settled entries still carry their old date and"
              f" {len(held['drifted'])} carry a third value; first:"
              f" {(held['unwritten'] + held['drifted'])[0]}. Run it on the"
              f" machine holding the Tesseract cache, or {mode.flag} --revert"
              " first if a later pass moved them", file=sys.stderr)
        return 1
    if n:
        print(mode.companions)
    return 0


if __name__ == "__main__":
    sys.exit(main())
