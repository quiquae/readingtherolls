"""The rule that fixes these dates has existed all along and never ran on them.

`TODO.md` §Next carried "27 entries in `patent/ia_iowa_r2v2` are dated June
1380 and the rule that fixes them already exists", and told a later session to
"find out which volumes never had it run, then run it; it is arithmetic on a
stated regnal year, not an inference."

The item is right about the rule and wrong about the size by three orders of
magnitude. **17,032 entries are dated exactly one year early at their own
regnal turnover, in 122 volumes**, and `etl.aalt.reigns.reign_year`'s own
docstring already carried the figure -- "choosing one is how 17,344 entries
came to be dated a year early" -- while `etl.verify` has been failing on it in
public since August:

    [FAIL] no entry is dated before its own regnal year began
           23429 of 477615 dated entries carrying a regnal year

The r2v2 twenty-seven are 27 of those 23,429. (The item says June days 1-17;
measured, they are days 1-20. All 27 carry regnal 4 Richard II, whose year
began 22 June 1380, so June 1-21 under it is 1381.)

WHY THE CHECK HAS BEEN RED FOR A MONTH. Its own message names its repair --
"regnal_to_year already computes it correctly: a rebuild carries them" -- and
a rebuild is the one thing this corpus may not have. Measured by the pass
before this one, re-reading `patent/ia_iowa_r2v2` yields 4,267 entries against
the corpus's 3,974 with only 3,268 sharing a text hash, so re-ingest would
delete 706 citable readings (`etl/headrefusal.py`'s docstring carries the
measurement, and decision 1 forbids it). So the repair is applied in place, to
the rows that already exist, exactly as the head refusal was.

THE RULE IS CALLED, NOT REIMPLEMENTED. `etl.aalt.reader.settle_regnal_years`
is the ingest-time rule, and `proposals` below hands it corpus rows in its own
shape and reads back what it did. Nothing here re-derives a year. That is the
discipline `etl/canonical.py` states for the duplicate predicate: one home for
the predicate, so the ingest and the repair cannot come to hold different
opinions about one entry.

WHAT IS ACTED ON, AND WHAT IS NOT. Called over the whole served corpus,
`settle_regnal_years` reports `corrected` 17,321, `contradicted` 543 and
`refused` 6,704. Only the first is arithmetic, and not all of it:

    corrected by the rule                                    17,321
      the move is exactly +1 year, in a volume of its
      own reign                          ACT                 17,032
      the move is exactly +1 year, but the entry's reign
      is not the reign its volume is a calendar of
                                         LEAVE                  240
      the move is NOT one year: +2, +3, +5, +8, +11, -3
                                         LEAVE                   49

    contradicted (loses `regnal_year`)   LEAVE                  543
    refused      (undates the entry)     LEAVE                6,704

17,032 + 240 + 49 = 17,321 exactly, and all 17,032 are inside `etl.verify`'s
own 23,429 -- re-measured from the ledger against `reigns.regnal_start`,
17,032 of 17,032, which is why that line falls by exactly 17,032 to 6,397.

The three LEAVE classes are left for three separate reasons, none of them
squeamishness. `contradicted` and `refused` DESTROY -- one drops a regnal
claim and marks the date uncertain, the other withdraws the date -- and
decision 5's asymmetry says the destructive direction waits for a human.
The 240 are refused on `etl.verify`'s own recorded analysis of exactly this
shape: where an entry's reign is not its volume's, "the REIGN is the doubtful
part, and re-dating to agree with it moves the entry by decades in the wrong
direction", and this pass is not entitled to stand on a regnal number the
gate already doubts. All three already have a reporting home in that check's
two FAIL lines, so no new queue is invented for them; see NOT_DECISIONS in
`web/curate.py`.

THE 49 ARE THE FINDING INSIDE THE FINDING, and they are why this module does
not simply act on everything `settle_regnal_years` corrects.
`reader._in_turnover` asks whether a date's (month, day) falls in the window
the month-only rule cannot place. That is a WINDOW, not the fault's
SIGNATURE. The fault is "the accession month was given wholly to the earlier
year", so it always dates an entry exactly ONE year early -- and any date
whose month and day happen to land in that window passes the window test no
matter why its year is wrong:

    patent-ia_patentrollsreig03lytegoog-01620   1233-10-19 -> 1230
    close-ia_closerollsreign00britgoog-00924    1234-10-18 -> 1231

Both are regnal 14/15 Henry III in October, both land in the window, and both
would move BACKWARDS by three years on the strength of a coincidence. Neither
is in `etl.verify`'s 23,429 -- its "dated before its own regnal year" test
cannot see them, because they are dated after it. So `_one_year_early` adds
the signature to the window, it costs nothing in reach (17,032 of 17,081 pass
it, 99.7%), and it is the reason this pass can act unattended at all.

THE CHECK THAT SETTLES IT is the running head's printed CALENDAR year -- the
four digits `parse_calendar._REGNAL_RE` discards, which this repair never
reads and could not have learnt anything from. It needed calibrating before
it could be read, and calibrating it is what turned an ambiguous result into
a decisive one.

A head prints the calendar year of its page, but it is not reset on every page
at the calendar new year, so in the TAIL of a regnal year it lags. Measured
over 42,279 rows that are already sound AND in the tail of their regnal year
-- which is where every row in the repair set sits, by construction:

    head year == the entry's year        77.4%
    head one year BEHIND the entry       18.8%
    head one year AHEAD of the entry      0.5%   <-- sound rows are not here

Against that control, over the 2,641 rows of the repair set a printed head
year can judge:

                        exact   one behind   one AHEAD   in the sound buckets
    control (sound)     77.4%        18.8%        0.5%                  96.2%
    BEFORE the repair   17.0%         5.2%       75.2%                  22.2%
    AFTER  the repair   75.2%        17.0%        0.1%                  92.2%

Before the repair three quarters of these rows sit in the one bucket sound
rows occupy 0.5% of the time -- a 150x enrichment. After it, 0.1%, below the
control, and the distribution is the control's to within 2.2 points. Reading
the raw exact-match figure alone would have called 75.2% a weak result and
the 448 rows where only the OLD year matched the head a regression; the
control says 448 of 2,641 is 17.0% and sound rows do that 18.8% of the time.

A second and independent witness, the page PDFs' own metadata
(`etl.printed_spans`, which never reads an entry): 789 of the 17,032 are in
one of the 15 volumes it can speak for, and **0 of the 789 corrections are
refused by the book's printed years**. 0 of 17,032 produce an invalid Julian
date. Both guards are kept anyway -- they are `settle_regnal_years`'s own,
and a guard that refuses nothing today is not a guard that will refuse
nothing for ever.

`date_confidence` is NOT touched. The 17,032 are 16,039 `inferred` +
993 `uncertain`; they were derived before and are derived afterwards, by the
same arithmetic on the same two printed facts, so nothing here makes a
doubtful date look confident.

DISJOINT FROM YESTERDAY'S REPAIR, measured: 0 of the 789 entries
`etl.headrefusal` re-dated are in this set. They could not be. That pass
derives its year through `reigns.reign_year(reign, held, month, day)` WITH
the day, which is the exact rule, so it cannot leave a turnover error behind.

Every original goes to `data/aalt/regnal_turnover_dates.csv` before the write
and `--revert` restores from it. That file is a recovery record and not a
queue -- one arithmetic rule, not 17,032 judgements -- the same shape as
`head_refusal_dates.csv` and named in `web/curate.py::NOT_DECISIONS` for the
same reason.

THE TWO SHAPES IT COULD NOT STAND ON, AND THE PAGE THAT SETTLES THEM. On
2026-10-02 this walk acted on nothing more and `etl.verify`'s turnover check
was green, while 606 entries were still a year early at their turnover in
two shapes it deliberately does not count. 366 are a king's FIRST regnal
year dated in his accession month before his accession day -- the
month-only rule's own mistake -- which `etl.refile` had therefore filed
under his PREDECESSOR: 238 of 1 Edward III under Edward II, 70 of 1 Henry
III under John, 31 of 1 Edward I under Henry III, 27 of 1 Edward II under
Edward I. Under the wrong king "regnal year 1" began decades before their
date, so the rule only CONTRADICTS them and no gate ever saw them.
`close-ia_calendarofcloser01grea-00230` was dated 7 November 1272 under Henry
III, nine days before he died, while its own text speaks of "the 52nd year
of the late king". The other 240 are corrected by the rule but sit in a
volume whose majority king is another's, which is where `etl.verify`
records that "the REIGN is the doubtful part".

`--reach` takes both, and two things decide each entry. The reign must be
one its volume prints at that point (`_why_not_printed`): the volume holds
sound entries of it and has not already printed a sound entry of a LATER
reign, because a calendar prints its rolls in order. That refuses exactly
13 of the 606, all one fault -- blocks of heads read `EDWARD II.` for
`EDWARD III.` in Close Rolls Edward III vol. 4 and Patent Rolls 1340-43,
whose dates are twenty years early; a year more would have been called a
repair. And the entry's own PAGE must print the year the arithmetic gives,
exactly (`reach_proposals`), read back from the Tesseract cache through the
parser that read it. For a first year the rule is called again under the
SUCCESSOR, and the date, the year and the king move together.

The page is the witness, and not the run or the arithmetic alone, because
the page is what refused every entry they would have got wrong: 14 on two
leaves of Patent Rolls Edward II vol. 1 carry regnal 1 under pages printing
`1311.`, a July of 4 Edward II that a +1 would have dated 1308; the 13
print 1338 and 1340; 3 print the year the entry already carries. Of the
593 the guard lets through, 242 entries' pages print the arithmetic's year,
686 cells. Checked three ways it never reads: three scans (leaf 212 of
`calendarpatentr10offigoog` is headed `1 EDWARD III.--PART III.` and prints
`1328.` over `Jan. 1. Lychfeld.`, the entry the corpus held as 1 January
1327 under Edward II); the reference text, as validation only, where 64 of
the 66 close-roll rows it matches print the new year and the other 2 match
formulaic text twice; and the enrolment order, where 215 of the 242 have a
dated neighbour on BOTH sides within 120 days of the new date. What is left
is printed by name: 192 in volumes with no page cached (all four Charter
Rolls volumes came by plain text and carry no leaf), 81 whose page reading
no longer matches (70 are the Latin Patent Rolls of Henry III, which
`parse_latin` read, not this parser), 55 whose margin is itself misread --
`1828.` for `1328.` 39 times, `1808.` for `1308.` 8, and `1278.` for `1273.`
8, the last checked on its scan (Fine Rolls vol. 1, leaf 29, `1 EDWARD I.`
over `1273.`) -- 14 under a misread figure, and 6 under no year. A misread
margin is a witness once a human licenses that rule, not before.

THE REIGN ITSELF MISREAD, AND WHAT `--reign` TAKES. The 13 the reach's
reign guard refused were the visible edge of a larger class: 1,346 rows in
23 volumes of the served corpus of 2026-10-03 are filed under the
PREDECESSOR of their volume's reign after the volume had printed a sound
entry of its own; 1,124 of them are this pass's to weigh (58 have no day
in the volume's reign, 164 are the reach's first years). Leaf 521 of Close
Rolls Edward III vol. 4 prints `12 EDWARD III.--PART II.` over `1338.`, and
Tesseract read `12 EDWARD II.--Parr IL.`: a dropped I, so every act under
that head was dated by Edward II's arithmetic with a figure he really had
-- 1318 for 1338 -- and no impossible-figure test could see it, because the
figure, the reign and the date agree with one another. `--reign` keeps the
figure, refiles the row under its volume's reign and re-dates it by that
reign's arithmetic, where the entry's own page prints exactly that year and
no other: 686 entries in 5 volumes, 2,058 cells -- 663 acts of Edward III
filed under Edward II in both copies of Close Rolls vol. 4
(`calendarofclos04grea` 130, `cu31924091767883` 258, the canonical one) and
Patent Rolls 1327-30 (62) and 1340-43 (213), and 23 of 11 Edward IV filed
under Henry VI in Patent Rolls 1467-77, whose head on leaf 267 prints `11
EDWARD IV.--PART I.`. Five scans checked, one per block; the reference text,
as validation only, puts the close-roll rows it matches unambiguously in a
section of the new year and none in the old; and over the 16,772 sound rows
of those volumes' own reign whose page could be judged, 0 sit on a page
printing the year the predecessor's arithmetic gives their figure -- the
mirror of the question asked. The review of the first commit found 27 acts
of December 1340 that a page printing both 1340 and 1341 would have dated
1341; a page printing two years is refused outright now. What is left is
printed by name.

COMPANIONS. A date repair alone is what made four volumes advertise a stale
span on 2026-09-29, so `--apply` prints the passes that follow it rather than
leaving them to be remembered:

    python3 -m etl.refile <db> --apply
    python3 -m etl.sequence <db> --apply
    python3 -c "...recount_stored_totals; stamp_corpus..."
    python3 -m etl.precompute <db>

    python3 -m etl.regnalturnover <db>                  # report, writes nothing
    python3 -m etl.regnalturnover <db> --write-ledger   # capture the originals
    python3 -m etl.regnalturnover <db> --apply
    python3 -m etl.regnalturnover <db> --revert
    python3 -m etl.regnalturnover <db> --reach          # read the pages, report
    python3 -m etl.regnalturnover <db> --reach --write-ledger
    python3 -m etl.regnalturnover <db> --reach --apply  # then COMPANIONS_REACH
    python3 -m etl.regnalturnover <db> --reach --revert
    python3 -m etl.regnalturnover <db> --reign          # read the pages, report
    python3 -m etl.regnalturnover <db> --reign --write-ledger
    python3 -m etl.regnalturnover <db> --reign --apply  # then COMPANIONS_REACH
    python3 -m etl.regnalturnover <db> --reign --revert
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sqlite3
import sys

from etl.aalt import reader, reigns
from etl.aalt.parse_djvu import real_date
from etl.db import connect
from etl.printed_spans import spans_by_volume_code

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "regnal_turnover_dates.csv")

FIELDS = ["entry_id", "slug", "volume_code", "reign", "regnal_year",
          "regnal_began", "old_entry_date", "old_year",
          "new_entry_date", "new_year", "printed_span", "span_verdict",
          "date_confidence", "status", "proposed_by", "decided_by", "note"]

PROPOSER = "etl.regnalturnover"

# A ceiling, and exceeding it is an ERROR rather than a shorter list. 17,032 is
# what the served corpus of 2026-09-29 holds, and `etl.aalt.reigns`'s own
# docstring measured the same fault at 17,344 before any of it was repaired --
# so the honest headroom is "a little above the largest figure anybody has
# measured", not a round number. NOTHING is truncated here: `proposals` raises
# TooManyToRedate and the run processes zero rows. A run that wanted to re-date
# substantially more would mean `settle_regnal_years`, `_in_turnover` or
# `regnal_start` had changed meaning, and re-dating the difference in silence
# is the failure this project keeps finding.
MAX_REDATED = 19000


class TooManyToRedate(RuntimeError):
    """More entries want re-dating than any measured run has produced."""


# THE REACH. The two shapes of the same fault the walk above could not stand
# on, and what `--reach` re-dates where the entry's own page settles it.
REACH_LEDGER = os.path.join(ROOT, "data", "aalt", "regnal_turnover_reached.csv")
CACHE = os.path.join(ROOT, "data", "aalt", "tess_cache")
FIRST_YEAR = "a first year filed under the predecessor"
ANOTHER_REIGN = "a reign its volume prints beside its majority king's"

# Set AT the size of the class the reach is drawn from, as
# `etl.regnalmisread.MAX_HELD` is: the 606 entries of the served corpus of
# 2026-10-02 that are a year early at a turnover this walk could not act on
# -- 366 first years filed under the predecessor and 240 in a volume whose
# majority king is another's -- against 242 that their own pages settle.
# Every reached entry is one of those rows, so exceeding it is an ERROR: it
# means `settle_regnal_years`, the successor table or the reign guard has
# changed meaning. Nothing is truncated; `reach_proposals` raises.
MAX_REACHED = 606


class TooManyToReach(RuntimeError):
    """More entries want reaching than the class they are drawn from held."""


# THE VOLUME'S OWN REIGN, READ AS ITS PREDECESSOR'S. What `--reign` refiles
# and re-dates where the entry's own page prints the year.
MISREAD_LEDGER = os.path.join(ROOT, "data", "aalt",
                              "regnal_reign_misread.csv")
MISREAD_PROPOSER = "etl.regnalturnover --reign"
MISREAD_REIGN = "its volume's own reign, read in the head as its predecessor's"
MISREAD_WITHDRAWN = ("no longer proposed: the entry is no longer filed under"
                     " its volume's predecessor after the volume's own reign,"
                     " or its own page no longer prints the year its"
                     " volume's reign gives it")

# Set AT the size of the class, as MAX_REACHED is: every row of the served
# corpus of 2026-10-03 filed under the predecessor of their volume's reign
# after the volume had printed a sound entry of its own, whose number that
# reign gives a day inside it, and which the reach does not claim -- 1,124 in
# 23 volumes, against 686 in 5 that their own pages settle (58 more have no
# such day and are refused before a page is read; 164 are the reach's own
# first years, and stay the reach's after a `--reach --revert` puts 202 more
# of them back). A breach means the class has changed meaning. Nothing is
# truncated: `misread_proposals` raises.
MAX_MISREAD = 1124


class TooManyMisread(RuntimeError):
    """More rows are filed under their volume's predecessor than the class held."""


# Every reign this project knows, in the order they happened, and the one that
# followed each: a first-year entry is re-dated by its SUCCESSOR's arithmetic.
RANGE_LEDGER = os.path.join(ROOT, "data", "aalt", "regnal_range_heads.csv")
# What a running head prints, read on a crop of its scan where Tesseract
# misread a range's first number (`96-27 HENRY IT.` for page 313's
# `26–27 HENRY III.`): one row a leaf an act sits on, the verso under a
# recto's head included. A witness the range pass asks, as it asks
# `page_years_seen.csv` for a margin year.
RANGE_HEADS_SEEN = os.path.join(ROOT, "data", "aalt", "range_heads_seen.csv")
RANGE_PROPOSER = "etl.regnalturnover --range"
RANGE_WITHDRAWN = ("no longer proposed: the entry's own page no longer prints"
                   " the year an earlier number of its range head gives it")

# A ceiling AT the class, as every page-witnessed pass here sets one: the
# 472 dated acts of the served corpus of 2026-11-18 under a printed range
# head (`26—27 HENRY III.`, `37-38 HENRY III.`) that still carry the date
# its second number gives them, in 4 volumes, against 199 their own page
# re-dates. Every proposal is one of them, so exceeding it means the range
# reading, the page witness or reign_year_exact has changed meaning: an
# ERROR, and zero rows re-dated, never a shorter list. The readings taken on
# the scans on 2026-11-19 (13 margin years, page 313's head) reach 122 more
# of the same 472, so the class, and the ceiling, are unchanged.
MAX_RANGED = 472


class TooManyRanged(RuntimeError):
    """More acts under a range head would be re-dated than the class holds."""


_ORDER = {r: i for i, r in enumerate(reigns.REIGN_ORDER)}
_SUCCESSOR = dict(zip(reigns.REIGN_ORDER, reigns.REIGN_ORDER[1:]))

_UNDATE = ("the regnal number belongs to no part of the reign, so the rule"
           " would UNDATE the entry")
_DROP = ("the date and the regnal year contradict each other, so the rule"
         " would drop the regnal claim")
_NOT_PRINTED = ("the entry's reign is not the reign its volume is a calendar"
                " of, and the volume holds no sound entry of it, so the REIGN"
                " is the doubtful part (etl.verify says so)")
_LATER_FIRST = ("the entry's reign is not the reign its volume is a calendar"
                " of, and the volume had already printed a sound entry of a"
                " later reign, so the REIGN is the doubtful part: a calendar"
                " prints its rolls in order")
_SUCCESSOR_NOT_PRINTED = ("its regnal year 1 is its successor's, and the"
                          " volume holds no sound entry of that reign, so the"
                          " REIGN is the doubtful part")
_SUCCESSOR_LATER_FIRST = ("its regnal year 1 is its successor's, and the"
                          " volume had already printed a sound entry of a"
                          " later reign than that, so the REIGN is the"
                          " doubtful part: a calendar prints its rolls in"
                          " order")
_OUTSIDE = ("the year its own regnal number gives it falls outside that"
            " reign's own days, so the number and the reign cannot both be"
            " right")
_UNKNOWN_KING = ("its successor is not in this corpus's monarchs table, so"
                 " there is no king to file it under")
# What the reach's own guards refuse before a page is read. `--reach` names
# every row they leave, as it names every row the pages refuse.
_REACH_GUARDS = (_NOT_PRINTED, _LATER_FIRST, _SUCCESSOR_NOT_PRINTED,
                 _SUCCESSOR_LATER_FIRST, _OUTSIDE, _UNKNOWN_KING)


def _one_year_early(old_year: int, new_year: int) -> bool:
    """Is this the month-only rule's own mistake, and not some other one?

    The window `reader._in_turnover` tests is necessary and not sufficient.
    The fault gave the whole accession month to the earlier calendar year, so
    it is always out by exactly one year and always early; a date that lands
    in the same window while being wrong for another reason will move by two,
    three, five, eight or eleven years, or backwards by three. Measured on the
    served corpus of 2026-09-29, 49 of 17,081 rows the rule would correct fail
    this and 17,032 pass -- 99.7% -- so adding the signature to the window
    costs no reach and is what makes the pass safe to run unattended."""
    return new_year == old_year + 1


def survey(conn: sqlite3.Connection) -> dict:
    """Every row the ingest-time rule would touch, classified by what it did.

    One walk, volume by volume, because the rule takes a volume's printed span
    and the span is per volume. `settle_regnal_years` MUTATES the rows it is
    given, which is how it reports: a corrected row's `entry_date` moves, a
    contradicted row loses its `regnal_year`, a refused row loses its date.
    So each row's original is recorded first, and the rule is CALLED rather
    than restated, which means this module never states it a second time.

    Reports how much it saw, not only what it found: a walk that stopped
    matching would otherwise read as a corpus with nothing wrong with it.

    The rule is called ONE ROW AT A TIME, which it permits -- it carries
    nothing from one row to the next -- so that each row's verdict is the
    rule's own word rather than a difference read back afterwards, and so
    that the rows it calls sound (`agree`) are in hand for the reign guard
    (`_why_not_printed`). `reach` is every row `--reach` may re-date if its
    own page agrees; it reads no page."""
    conn.row_factory = sqlite3.Row
    mon = {r["id"]: r["short_code"] for r in conn.execute(
        "SELECT id, short_code FROM monarchs")}
    mid_of = {code: mid for mid, code in mon.items()}
    vols = list(conn.execute(
        "SELECT id, volume_code, monarch_id FROM volumes ORDER BY id"))
    spans = spans_by_volume_code([v["volume_code"] for v in vols])

    seen = collections.Counter()
    act: list[dict] = []
    reach: list[dict] = []
    left: dict = collections.defaultdict(list)
    misread: list[dict] = []
    misread_left: dict = collections.defaultdict(list)
    from etl.regnalfromdate import stated_regnal_sql   # imports refile, which imports this
    stated = stated_regnal_sql(conn, None)   # never a year counted from the date
    for v in vols:
        span = spans.get(v["volume_code"]) or (None, None)
        vol_reign = mon.get(v["monarch_id"])
        rows = []
        for e in conn.execute(
                "SELECT id, slug, entry_order, entry_date, year, month,"
                f" {stated} AS regnal_year, monarch_id, date_confidence"
                " FROM entries WHERE volume_id=? AND entry_date IS NOT NULL"
                f"   AND {stated} IS NOT NULL ORDER BY entry_order, id",
                (v["id"],)):
            d = dict(e)
            d["reign"] = mon.get(e["monarch_id"])
            rows.append(d)
        if not rows:
            continue
        seen["volumes walked"] += 1
        reached_before = len(reach)
        pending: list[dict] = []
        pending_left: dict = collections.defaultdict(list)
        seen["rows offered to the rule"] += len(rows)
        judged = []
        first_sound: dict = {}
        for r in rows:
            was = dict(r)
            said = reader.settle_regnal_years([r], span)
            verdict = next((k for k, n in said.items() if n), None)
            if verdict:
                seen[f"rule says {verdict}"] += 1
            if verdict == "agree":
                first_sound.setdefault(r["reign"], _at(r))
            judged.append((r, was, verdict))
        for r, was, verdict in judged:
            if vol_reign and _SUCCESSOR.get(was["reign"]) == vol_reign:
                # Before the verdict, because most of these the rule calls
                # sound: the figure and the date are one reading, under the
                # wrong king. Whatever the reach does with the row below, it
                # never re-dates one the volume printed after its own reign.
                _misread_reign(v, vol_reign, was, first_sound,
                               mid_of.get(vol_reign), pending, pending_left)
            if verdict in (None, "agree"):
                continue
            if verdict == "refused":
                left[_UNDATE].append(r["slug"])
                continue
            if verdict == "contradicted":
                got = _first_year(was, span)
                if got is None:
                    left[_DROP].append(r["slug"])
                    continue
                heir, new_date, new_year = got
                why = (_UNKNOWN_KING if heir not in mid_of else
                       _why_not_printed(first_sound, heir, _at(was),
                                        _SUCCESSOR_NOT_PRINTED,
                                        _SUCCESSOR_LATER_FIRST))
                if why:
                    left[why].append(r["slug"])
                else:
                    reach.append(_reach_row(v, vol_reign, was, FIRST_YEAR,
                                            heir, mid_of[heir], new_date,
                                            new_year))
                continue
            if not _one_year_early(was["year"], r["year"]):
                left[f"the move is {r['year'] - was['year']:+d} years, not"
                     " +1, so this is not the month-only rule's own"
                     " mistake"].append(r["slug"])
                continue
            if vol_reign and vol_reign != r["reign"]:
                why = (_why_not_printed(first_sound, r["reign"], _at(r),
                                        _NOT_PRINTED, _LATER_FIRST)
                       or (None if _inside(r["reign"], r["entry_date"])
                           else _OUTSIDE))
                if why:
                    left[why].append(r["slug"])
                else:
                    reach.append(_reach_row(v, vol_reign, was, ANOTHER_REIGN,
                                            r["reign"], was["monarch_id"],
                                            r["entry_date"], r["year"]))
                continue
            act.append(_proposal(v, r, was["entry_date"], was["year"], span))
        # A row the reach takes -- a first year filed under the predecessor,
        # whose successor's arithmetic both passes would give it -- is the
        # reach's, and stays the reach's after `--reach --revert` puts 202 of
        # them back under the predecessor: two passes never propose one row.
        theirs = {c["slug"] for c in reach[reached_before:]}
        misread.extend(c for c in pending if c["slug"] not in theirs)
        for why, slugs in pending_left.items():
            misread_left[why].extend(x for x in slugs if x not in theirs)
    return {"seen": seen, "act": act, "left": left, "reach": reach,
            "reign": misread, "reign_left": misread_left,
            "volumes": len({p["volume_code"] for p in act})}


def _at(row: dict) -> tuple:
    """Where a row is printed in its volume: its enrolment order."""
    return (row["entry_order"] if row.get("entry_order") is not None
            else row["id"], row["id"])


def _inside(code: str | None, iso: str | None) -> bool:
    """Does this day fall inside the reign's own first and last day?

    Asked of `reigns.reign_bounds` -- the days every date here is counted
    from, which the `monarchs` table is corrected from and `etl.verify`
    holds it to -- so the reach never files a record by a table it could not
    see: the fixtures this module is tested on carry no days at all."""
    bounds = reigns.reign_bounds(code) if code else None
    return bool(bounds and iso) and bounds[0] <= iso <= bounds[1]


def _first_year(row: dict, span: tuple) -> tuple | None:
    """-> (successor, new date, new year) when a regnal-1 entry the
    predecessor's arithmetic contradicts is a year early at the SUCCESSOR's
    turnover, else None.

    The shape `etl.refile` left behind at the four accessions where the
    `monarchs` table was already exact: an entry of a king's first regnal
    year, dated in his accession month before his accession day -- which the
    month-only rule did -- and so filed under his predecessor, under whom
    "regnal year 1" began decades before and contradicts the date outright.
    The ingest-time rule is CALLED again, under the successor, on a copy;
    it corrects only inside that reign's turnover window and inside the
    volume's printed span. The move must be the signature, exactly one year,
    and the new day must be the successor's own, or refiling would move it
    again.

    Edward V is why the predecessor's own arithmetic decides first: 1 Edward
    V ran 9 April to 25 June 1483, so "June 10" in it IS 1483 and agrees
    under him, though Richard III's window would call it a year early. Such
    a row is `agree`, never `contradicted`, and never reaches here."""
    if str(row.get("regnal_year")) != "1":
        return None
    heir = _SUCCESSOR.get(row.get("reign"))
    if not heir:
        return None
    trial = dict(row, reign=heir)
    said = reader.settle_regnal_years([trial], span)
    # The year the rule compared with: the DATE's, as `settle_regnal_years`
    # reads it, and not the `year` column, which one parser leaves empty.
    if not said["corrected"] or not _one_year_early(
            int(row["entry_date"][:4]), trial["year"]):
        return None
    if not _inside(heir, trial["entry_date"]):
        return None
    return heir, trial["entry_date"], trial["year"]


def _why_not_printed(first_sound: dict, reign: str, at: tuple,
                     none_of_it: str, later_first: str) -> str | None:
    """Does the volume print this reign at this point? None if it does.

    Believed only where the volume holds sound entries of the reign -- rows
    the rule itself calls `agree` -- and had not already printed a sound
    entry of a LATER reign, because a calendar prints its rolls in order.
    Measured on the served corpus of 2026-10-02 this refuses exactly 13 of
    the 606 and every one is the same fault: Close Rolls Edward III vol. 4
    and Patent Rolls 1340-43 hold blocks of heads read `EDWARD II.` for
    `EDWARD III.` -- 164 and 383 sound rows, all printed after the volume's
    first sound Edward III entry -- so their dates are twenty years early,
    and a year more would have been called a repair."""
    if reign not in first_sound:
        return none_of_it
    if any(_ORDER.get(r, -1) > _ORDER.get(reign, len(_ORDER))
           and where < at for r, where in first_sound.items()):
        return later_first
    return None


def _reach_row(vol: sqlite3.Row, vol_reign: str | None, was: dict,
               kind: str, reign: str, monarch_id, new_date: str,
               new_year: int) -> dict:
    """One row the reach may re-date if its page agrees: both dates, the
    reign whose arithmetic governs it, and the king it will be filed under."""
    return {"entry_id": was["id"], "slug": was["slug"], "kind": kind,
            "volume_code": vol["volume_code"], "vol_reign": vol_reign,
            "filed": was["reign"], "monarch_id": was["monarch_id"],
            "reign": reign, "new_monarch_id": monarch_id,
            "regnal_year": was["regnal_year"],
            "old_entry_date": was["entry_date"], "old_year": was["year"],
            "new_entry_date": new_date, "new_year": new_year,
            "date_confidence": was["date_confidence"]}


def _proposal(vol: sqlite3.Row, row: dict, old_date: str, old_year: int,
              span: tuple) -> dict:
    """One row of the recovery record, with both dates and the span's verdict.

    `span_verdict` says which of the three it is -- the book vouches for the
    new year, the book cannot see this volume, or the book disagrees -- so a
    reader of the file can tell a correction two witnesses agree on from one
    only the arithmetic speaks for."""
    began = reigns.regnal_start(row["reign"], row["regnal_year"])
    if span[0] is None:
        verdict = "no printed span for this volume"
    elif span[0] <= row["year"] <= span[1]:
        verdict = ("moves INSIDE the printed years"
                   if not (span[0] <= old_year <= span[1])
                   else "was inside and stays inside")
    else:
        verdict = "moves OUTSIDE the printed years"
    return {
        "entry_id": row["id"], "slug": row["slug"],
        "volume_code": vol["volume_code"], "reign": row["reign"],
        "regnal_year": row["regnal_year"],
        "regnal_began": f"{began[0]}-{began[1]:02d}-{began[2]:02d}" if began else "",
        "old_entry_date": old_date, "old_year": old_year,
        "new_entry_date": row["entry_date"], "new_year": row["year"],
        "printed_span": f"{span[0]}-{span[1]}" if span[0] else "",
        "span_verdict": verdict, "date_confidence": row["date_confidence"],
        "status": "proposed", "proposed_by": PROPOSER, "decided_by": "",
        "note": "",
    }


def proposals(conn: sqlite3.Connection, got: dict | None = None) -> list[dict]:
    """The rows this pass would re-date, refusing to report nothing as nothing.

    An empty list has two meanings and they are not the same: every turnover
    error has already been repaired, or the walk has stopped seeing the
    corpus. The second is the failure `CLAUDE.md` names -- a check that
    matched nothing and read as a pass -- so a walk that was offered no rows
    at all is an error, while a walk that was offered hundreds of thousands
    and found nothing to correct is the goal."""
    got = got or survey(conn)
    offered = got["seen"]["rows offered to the rule"]
    if not offered:
        raise RuntimeError(
            "no entry in this corpus carries both a date and a regnal year,"
            " so nothing could have been judged. The served corpus of"
            " 2026-09-29 offers 477,615. Either this is a fixture, or the"
            " query has stopped matching. Refusing to report 0 proposals as"
            " if there were nothing to do.")
    rows = got["act"]
    if len(rows) > MAX_REDATED:
        raise TooManyToRedate(
            f"{len(rows)} entries want re-dating and the ceiling is"
            f" {MAX_REDATED}. The measured figure on the served corpus of"
            " 2026-09-29 is 17,032, and etl.aalt.reigns measured the same"
            " fault at 17,344 before any of it was repaired. A jump past the"
            " ceiling means settle_regnal_years, _in_turnover or regnal_start"
            " has changed meaning; re-measure it and move MAX_REDATED"
            " deliberately rather than re-dating the difference in silence.")
    rows.sort(key=lambda p: (p["volume_code"], int(p["entry_id"])))
    return rows


# ------------------------------------------------------------------ the reach

_ALREADY = ("the page prints the year the entry already carries, so the page"
            " and the regnal number disagree and neither is taken")
_ANOTHER = ("the page prints another year above the entry than its regnal"
            " number gives its day -- a misread figure, or a misread margin,"
            " which is not a witness until a human has read the scan")


def _page_rows(conn: sqlite3.Connection, cands: list[dict]) -> list[dict]:
    """The candidates as `etl.regnalmisread.page_witness` reads them.

    Fetched for these rows only, because the walk does not carry the page
    columns of 477,615 rows to use them on a few hundred -- and because the
    smallest corpora this module is tested on have no page columns at all."""
    out, by_id = [], {c["entry_id"]: c for c in cands}
    ids = list(by_id)
    for i in range(0, len(ids), 900):
        chunk = ids[i:i + 900]
        for e in conn.execute(
                f"SELECT id, slug, source_url, leaf, raw_date_text FROM entries"
                f" WHERE id IN ({','.join('?' * len(chunk))})", chunk):
            c = by_id[e["id"]]
            out.append(dict(e, reign=c["reign"], vol_reign=c["vol_reign"]))
    return out


def reach_proposals(conn: sqlite3.Connection, got: dict,
                    pages_for) -> tuple[list[dict], dict]:
    """-> (the cells `apply_reach` would write, {why not: [slugs]}).

    `got` is `survey`'s, and `got["reach"]` the rows its arithmetic and its
    reign guard would let through. The SECOND witness is the entry's own
    page: the year the page's margin prints above it, read back through the
    parser that read it in the first place (`regnalmisread.page_witness`,
    from `ocr_tesseract.cached_pages`, which writes nothing and fetches
    nothing). It must print the year the arithmetic gives, EXACTLY.

    Exactly, and not one glyph off, because measured on the served corpus of
    2026-10-02 the page is what refused everything the arithmetic alone
    would have got wrong: 14 rows of Patent Rolls Edward II vol. 1 on leaves
    368-369 carry regnal 1 under pages printing `1311.` -- a July of 4
    Edward II, which a +1 would have dated 1308; 13 under an `EDWARD II`
    head misread for `EDWARD III` print 1338 and 1340 against 1319 and 1321;
    and 55 print `1828.` or `1278.` where the scan prints `1328.` and
    `1273.`, a misread margin that is a witness only once a human has read
    it, the line `etl.regnalmisread` holds for the same reason.

    `pages_for(identifier)` hands over a volume's pages or None; the cells
    are one per column per entry: `entry_date` and `year`, and for a first
    year filed under the predecessor `monarch_id` as well, because the date
    and the king are one correction and are undone together."""
    from etl import regnalmisread
    cands = got["reach"]
    left: dict = collections.defaultdict(list)
    if not cands:
        return [], left
    conn.row_factory = sqlite3.Row
    rows = _page_rows(conn, cands)
    witness = regnalmisread.page_witness(conn, [(e,) for e in rows],
                                         pages_for)
    reached, cells = 0, []
    for c in cands:
        page_year, why = witness.get(c["entry_id"], (None,
                                                     regnalmisread._HELD_NOT_READ))
        if why is None and page_year != c["new_year"]:
            why = (_ALREADY if page_year == int(c["old_entry_date"][:4])
                   else _ANOTHER)
        if why:
            left[why].append(c["slug"])
            continue
        reached += 1
        cells.extend(_cells(c, page_year))
    if reached > MAX_REACHED:
        raise TooManyToReach(
            f"{reached} entries want reaching and the ceiling is"
            f" {MAX_REACHED}, which is the whole class they are drawn from on"
            " the served corpus of 2026-10-02: 366 first years filed under"
            " the predecessor and 240 in a volume of another reign. Exceeding"
            " it means settle_regnal_years, the successor table or the reign"
            " guard has changed meaning; re-measure it and move MAX_REACHED"
            " deliberately rather than re-dating the difference in silence.")
    return cells, left


def _cells(c: dict, page_year: int) -> list[dict]:
    """The cell-ledger rows of one reached entry, every one stating why."""
    from etl import refile
    began = reigns.regnal_start(c["reign"], int(c["regnal_year"]))
    day = c["new_entry_date"][5:]
    why = (f"regnal {c['regnal_year']} {c['reign']} began"
           f" {began[0]}-{began[1]:02d}-{began[2]:02d}, so {day} in it is"
           f" {c['new_year']}, and the entry's own page prints {page_year}."
           if began else
           f"its regnal year gives {day} the year {c['new_year']}, and the"
           f" entry's own page prints {page_year}.")
    if c["kind"] == FIRST_YEAR:
        why += (f" Regnal year 1 is {c['reign']}'s first; the month-only rule"
                f" had dated it a year early, before his accession, so it"
                f" was filed under {c['filed']}.")
    else:
        why += (f" {c['reign']} is a reign its volume prints beside"
                f" {c['vol_reign']}'s.")
    moves = [("entry_date", c["old_entry_date"], c["new_entry_date"]),
             ("year", c["old_year"], c["new_year"])]
    if c["new_monarch_id"] != c["monarch_id"]:
        moves.append(("monarch_id", c["monarch_id"], c["new_monarch_id"]))
    return [dict(refile._row("entries", c["entry_id"], c["slug"], col, old,
                             new, why), proposed_by=PROPOSER)
            for col, old, new in moves]


REACH_WITHDRAWN = ("no longer proposed: the entry's own page no longer prints"
                   " the year its regnal number gives it, or the rule no"
                   " longer reaches it")


def _holds_a_page(cache: str) -> bool:
    """Is there a single page in this cache? Asked before anything is read,
    because a path with no page in it -- a dangling symlink, a typo, an empty
    directory -- reads exactly like a corpus whose pages refuse everything.
    Stops at the first TSV: the real cache holds hundreds of thousands."""
    if not os.path.isdir(cache):
        return False
    with os.scandir(cache) as entries:
        return any(e.name.endswith(".tsv") for e in entries)


def unread_of(left: dict) -> set:
    """The entries `reach_proposals` left because this machine holds no page
    of their volume: no verdict on them was reached, so none may be recorded."""
    from etl import regnalmisread
    return set(left.get(regnalmisread._HELD_NO_PAGE, ()))


def apply_reach(conn: sqlite3.Connection, cells: list[dict],
                path: str | None = None, write: bool = True,
                unread: set | None = None) -> int:
    """Write the reached cells, every original on disk first. -> cells written.

    Through `etl.refile.write_cells`, the day correction's own writer, so the
    four faults the review of that correction found stay fixed here too: a
    row's status is read off THIS corpus rather than believed, the originals
    are saved before the corpus is written, rows are found by slug, and a
    ledger acted on one copy still corrects another. `write=False` saves the
    originals and stops.

    A ledger row nothing proposes any more is withdrawn only on the page's
    word: `unread` names the entries whose page this run could not read
    (`unread_of`), and their rows are kept as they are. None keeps every
    row, so a caller that does not say which pages it read withdraws
    nothing."""
    from etl import refile
    path = path or REACH_LEDGER
    keep = ({r["slug"] for r in refile.read_day_ledger(path)}
            if unread is None else set(unread))
    return refile.write_cells(conn, cells, path,
                              decided_by=PROPOSER, withdrawn=REACH_WITHDRAWN,
                              undo="--reach --revert", write=write,
                              keep=frozenset(keep), owner=PROPOSER)


def revert_reach(conn: sqlite3.Connection,
                 path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original the reach wrote. -> (cells, rows left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or REACH_LEDGER, owner=PROPOSER)


def reach_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the reach ledger settled.

    -> {"entries": n the corpus holds, "written": [...], "unwritten": [...],
    "drifted": [...], "absent": n}. One entry is its cells together: written
    when the corpus holds every cell's `new`, unwritten when it holds an
    `old` of one, drifted when it holds a third value -- a later pass, or a
    rebuild that re-read the volume. A slug this corpus does not hold at all
    is counted apart, because that is some other corpus, not one this repair
    touched. Read off the corpus, never the file's status column."""
    from etl import refile
    return refile.entries_held(conn, path or REACH_LEDGER)


# ------------------------------------------- the volume's reign, misread

_MISREAD_NO_DAY = ("its volume's reign gives its regnal number no day the"
                   " calendar holds, or a day outside that reign's own, so"
                   " the reign it is filed under may be the right one")
_MISREAD_OLD = ("the page prints the year the reign it is filed under gives"
                " it, so the page and the volume disagree and neither is"
                " taken")


def _misread_reign(vol: sqlite3.Row, vol_reign: str, was: dict,
                   first_sound: dict, monarch_id, out: list,
                   left: dict) -> None:
    """A row filed under the PREDECESSOR of its volume's reign, printed after
    the volume's first sound entry of its own: `_why_not_printed` inverted.

    A calendar prints its rolls in order, so a row of the predecessor's
    printed after the volume's own reign has begun is a head that misread
    the reign -- or a reign that really came back: CPR 1467-77 prints the
    roll of Henry VI's readeption, 49 Henry VI, after 10 Edward IV. The
    arithmetic and the page tell them apart (Edward IV had no 49th year, and
    the readeption's pages print 1470-71), so this only ASKS; it never takes
    the order alone as proof. Rows of his printed BEFORE the volume's own
    reign are left alone, because a volume that opens with the last roll of
    the old reign is ordinary. The regnal number is kept -- it is the figure
    the head printed -- and the date is the one the volume's reign gives
    that number and the row's own day, which the entry's page must then
    print (`misread_proposals`).

    `out` gains a candidate, `left` a refusal; a row the volume printed
    before its own reign gains neither."""
    at = _at(was)
    if vol_reign not in first_sound or first_sound[vol_reign] >= at:
        return
    y, mo, d = (int(x) for x in was["entry_date"].split("-"))
    new_year = reigns.reign_year_exact(vol_reign, was["regnal_year"], mo, d)
    iso = real_date(new_year, mo, d) if new_year else None
    if iso is None or monarch_id is None or not _inside(vol_reign, iso):
        left[_MISREAD_NO_DAY].append(was["slug"])
        return
    out.append(_reach_row(vol, vol_reign, was, MISREAD_REIGN, vol_reign,
                          monarch_id, iso, new_year))


def misread_proposals(conn: sqlite3.Connection, got: dict,
                      pages_for) -> tuple[list[dict], dict]:
    """-> (the cells `apply_misread` would write, {why not: [slugs]}).

    `got` is `survey`'s and `got["reign"]` every row `_misread_reign`
    admits. The entry's own page decides, read back exactly as the reach
    reads it (`regnalmisread.page_witness`, from `cached_pages`, which
    writes nothing and fetches nothing): it must print, EXACTLY, the year
    the volume's reign gives the row's number and day.

    The page must also print ONE year (`page_witness(one_year_pages=True)`).
    The year recorded is the one in force where the parsed entry begins, and
    every act split from it or merged into it inherits it: leaf 86 of CPR
    1340-43 prints `1340.`, `1341.`, `1340.`, Tesseract set the margin column
    ahead of the body, and all 13 acts on it came out carrying `Jan. 4`
    under 1341 -- 27 acts of December 1340 on eight such leaves would have
    been dated January 1341 (found by the review of the first commit, and
    every one of the 27 sits on a page printing both years). On a page that
    prints one year every act is of that year, because these calendars print
    the year at the head of every page, so the DAY an act carries may still
    be its neighbour's -- refusing every act whose margin date another on
    its leaf shares would cost 415 of the 686 -- but the day is not what this
    pass writes, and it is left as it was.

    That is a second witness and not the first one twice. The head's fault
    is in the reign's NAME -- `12 EDWARD II.` for `12 EDWARD III.`, a dropped
    I, on leaf 521 of Close Rolls Edward III vol. 4 -- and the margin's year
    is four digits elsewhere on the page, so no one glyph confusion makes
    both. Measured on the served corpus of 2026-10-03, over the 16,772
    sound rows of the five volumes holding the class whose page could be
    judged, 0 sit on a page printing the year the PREDECESSOR's arithmetic
    gives their number -- the mirror of what this asks -- against 686 of
    the 1,124 rows asked. (Under Edward IV the units digit of the figure is
    the units digit of the year, so there the page vouches for the reign
    and not for the figure; the figure is not changed here.)"""
    from etl import regnalmisread
    cands = got["reign"]
    if len(cands) > MAX_MISREAD:
        raise TooManyMisread(
            f"{len(cands)} rows are filed under the predecessor of their"
            f" volume's reign after it had printed its own, and the ceiling"
            f" is {MAX_MISREAD}, the whole class on the served corpus of"
            " 2026-10-03. Exceeding it means the reign guard, the successor"
            " table or reign_year_exact has changed meaning; re-measure it"
            " and move MAX_MISREAD deliberately rather than re-dating the"
            " difference in silence.")
    left: dict = collections.defaultdict(list)
    for why, slugs in got["reign_left"].items():
        left[why].extend(slugs)
    if not cands:
        return [], left
    conn.row_factory = sqlite3.Row
    rows = _page_rows(conn, cands)
    witness = regnalmisread.page_witness(conn, [(e,) for e in rows],
                                         pages_for, one_year_pages=True)
    cells = []
    for c in cands:
        page_year, why = witness.get(c["entry_id"], (
            None, regnalmisread._HELD_NOT_READ))
        if why is None and page_year != c["new_year"]:
            why = (_MISREAD_OLD if page_year == int(c["old_entry_date"][:4])
                   else _ANOTHER)
        if why:
            left[why].append(c["slug"])
            continue
        cells.extend(_misread_cells(c, page_year))
    return cells, left


def _misread_cells(c: dict, page_year: int) -> list[dict]:
    """The cell-ledger rows of one refiled entry: its date, its year and its
    king, every one saying what was READ. The regnal number stays."""
    from etl import refile
    why = (f"filed under {c['filed']} in a calendar of {c['vol_reign']} that"
           f" had already printed {c['vol_reign']}; regnal {c['regnal_year']}"
           f" {c['vol_reign']} gives {c['new_entry_date'][5:]} the year"
           f" {c['new_year']}, and the entry's own page prints {page_year}.")
    moves = [("entry_date", c["old_entry_date"], c["new_entry_date"]),
             ("year", c["old_year"], c["new_year"]),
             ("monarch_id", c["monarch_id"], c["new_monarch_id"])]
    return [dict(refile._row("entries", c["entry_id"], c["slug"], col, old,
                             new, why), proposed_by=MISREAD_PROPOSER)
            for col, old, new in moves if old != new]


def apply_misread(conn: sqlite3.Connection, cells: list[dict],
                  path: str | None = None, write: bool = True,
                  unread: set | None = None) -> int:
    """Write the refiled cells, every original on disk first. -> cells
    written. `apply_reach`'s contract exactly, with its own ledger: a row
    nothing proposes any more is withdrawn only on its page's word, and
    `unread` (`misread_unread_of`) names the rows no page was read for."""
    from etl import refile
    path = path or MISREAD_LEDGER
    keep = ({r["slug"] for r in refile.read_day_ledger(path)}
            if unread is None else set(unread))
    return refile.write_cells(conn, cells, path,
                              decided_by=MISREAD_PROPOSER,
                              withdrawn=MISREAD_WITHDRAWN,
                              undo="--reign --revert", write=write,
                              keep=frozenset(keep), owner=MISREAD_PROPOSER)


def misread_unread_of(left: dict) -> set:
    """The rows left because no page of theirs could be read HERE -- no page
    of the volume, or no reading of the entry on its page. Both, as
    `regnalmisread.unread_of` keeps both: `cached_pages` hands a leaf the
    cache lacks over as an empty page, so a partial cache reads as "not
    read", and a verdict nobody reached must not withdraw a row."""
    from etl import regnalmisread
    return (set(left.get(regnalmisread._HELD_NO_PAGE, ()))
            | set(left.get(regnalmisread._HELD_NOT_READ, ())))


def revert_misread(conn: sqlite3.Connection,
                   path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original the reign pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or MISREAD_LEDGER,
                               owner=MISREAD_PROPOSER)


def misread_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the reign ledger settled
    (`refile.entries_held`), read off the corpus and never the file."""
    from etl import refile
    return refile.entries_held(conn, path or MISREAD_LEDGER)


_RANGE_FIRST = ("the range head's first number is no regnal year before its"
                " second (`96-27 HENRY IT.` on page 313 of CPR 1232-47), so"
                " the head names no year to ask the page about")
_RANGE_MOVED = ("the entry no longer carries the date the range head's"
                " second number gives its day: another pass, or a hand, has"
                " moved it since it was read")
_RANGE_SECOND = ("the page prints the year the range head's second number"
                 " gives, so the entry is dated as its page prints it")
_RANGE_ANOTHER = ("the page prints a year no earlier number of the range head"
                  " gives this day (a misread margin, `1249.` for `1242.`),"
                  " so the two printed things do not meet")
_RANGE_NO_DAY = ("the earlier number gives this day no date the calendar"
                 " holds")
_RANGE_SCAN_ANOTHER = ("the page prints, read on its scan"
                       " (page_years_seen.csv), a year no earlier number of"
                       " the range head gives this day")
_RANGE_SCAN_REFUSED = ("the page was read on its scan and refused there: it"
                       " prints more than one year, or the record names no"
                       " one four-digit year")
_RANGE_SCAN_DISAGREES = ("the page's year read on its scan"
                         " (page_years_seen.csv) is not the year the TSV"
                         " reads there, so the two readings disagree and"
                         " neither is taken")
_RANGE_HEAD_ANOTHER = ("the head was read on its scan (range_heads_seen.csv)"
                       " and prints no range closing in the number the parser"
                       " read")
_RANGE_NO_HEAD = ("its page reads no range head over it, though it states the"
                  " second number of a range and lies among the leaves its"
                  " volume reads under that range, and its page's year as"
                  " read is not the one it carries (leaf 364 of CPR 1232-47,"
                  " page 330 scanned again: `27 HENRY III.` alone, and"
                  " `1249.` for `1242.`), so the pass has no head to ask its"
                  " page about, and none was read on its scan"
                  " (range_heads_seen.csv)")
# Where the parser in Tesseract's order does not hold an entry, the cells of
# one found in printed order say so (`range_proposals(positioned_for=)`).
_IN_PRINTED_ORDER = (" Found on its page in printed order (parse_djvu"
                     " by_position), where Tesseract's order gives every act"
                     " the page's last margin date; read so, the parser gives"
                     " it the margin date it carries, as Tesseract read that"
                     " date.")
# Where an act and the editors' note under it are rows of their own, and the
# parser reads the two as one entry (`_notes_joined`), the cells say so.
_WITH_ITS_NOTE = (" The act is read with the editors' note row after it,"
                  " which the parser reads with it as one entry (the join of"
                  " collapsedday.only_a_note, 2026-10-26).")
_WITH_ITS_ACT = (" The row is the editors' note on the act above it, and is"
                 " read with the act above it, which the parser reads with it"
                 " as one entry (the join of collapsedday.only_a_note,"
                 " 2026-10-26).")
# The same where the row after the act opens with the note and holds more
# (`Cancelled, Mandate to him to the above effect.`): the range pass's own
# join, which `only_a_note` does not make (`_opens_with_a_note`).
_OPENS_WITH_ITS_NOTE = (" The act is read with the row after it, which opens"
                        " with the editors' note on it and holds more, and"
                        " which the parser reads with it as one entry (the"
                        " range pass's join of a row opening with a note,"
                        " 2026-11-26).")
_OPENS_THE_NOTE_ON_ITS_ACT = (" The row opens with the editors' note on the"
                              " act above it and holds more, and is read with"
                              " the act above it, which the parser reads with"
                              " it as one entry (the range pass's join of a"
                              " row opening with a note, 2026-11-26).")
# A row opening with a bare `Cancelled`, which `_MARGINALIA_RE` reads as a
# note only before `on payment`.
_CANCELLED_RE = re.compile(r"^\W{0,4}cancell?ed\b", re.I)


def _opens_with_a_note(text: str | None) -> bool:
    """Whether a row opens with the editors' note word, whatever follows it:
    a note as `_MARGINALIA_RE` reads one (`Vacated`, `Cancelled on payment`,
    `Satisfied`, ...), or a bare `Cancelled`. Over the six volumes that print
    a range head, 213 rows open so and hold more than `only_a_note` takes
    (183 by `_MARGINALIA_RE`, 30 by a bare `Cancelled`), measured
    2026-11-23."""
    from etl.aalt.parse_calendar import _MARGINALIA_RE
    text = (text or "").strip()
    return bool(text) and bool(_MARGINALIA_RE.match(text)
                               or _CANCELLED_RE.match(text))
_NEVER_HAD_FIRST = ("the range head's second number, as the parser read it, is"
                    " a regnal year the reign never had, and its first number"
                    " gives the entry's day no date either: not as the TSV"
                    " reads it, nor on a crop of the scan"
                    " (range_heads_seen.csv) printing a range whose second"
                    " number the parser read as that one, a 3 as an 8")
_NEVER_HAD_PAGE = ("the range head's second number is a regnal year the reign"
                   " never had, and the entry does not carry the year its own"
                   " page prints, so its date is no witness to the first")
_NEVER_HAD_DAY = ("the range head's second number is a regnal year the reign"
                  " never had, and its first number does not give the"
                  " entry's own day the year its page prints")


def read_range_heads(path: str | None = None) -> dict:
    """{(identifier, leaf): (status, printed)}, from `range_heads_seen.csv`.

    `printed` is the range the running head in force over that leaf prints,
    `26-27`, read on a crop of the scan; `confirmed` means the crop was
    read, and the head was compared with the heads either side of it. A
    missing file reads as no row, so a corpus checked anywhere else
    re-dates nothing by it."""
    path = path or RANGE_HEADS_SEEN
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {(r["identifier"], int(r["leaf"])):
                (r["status"].strip(), r["printed"].strip())
                for r in csv.DictReader(f)}


def _head_read(seen, second: int) -> int | None:
    """The first number of a head read on its scan, where it closes in the
    number the parser read, or None."""
    status, printed = seen or ("", "")
    a, _, b = printed.partition("-")
    if status != "confirmed" or not (a.isdigit() and b.isdigit()):
        return None
    return int(a) if int(b) == second and 1 <= int(a) < int(b) else None


def _year_read(seen) -> int | None:
    """A page year read on its scan, `confirmed` and four digits, or None."""
    status, printed = seen or ("", "")
    if status == "confirmed" and printed.isdigit() and len(printed) == 4:
        return int(printed)
    return None


def _gives_no_date(reign: str | None, n: int | None, month: int,
                   day: int) -> bool:
    """Does regnal year `n` of `reign` give this day no date? 88 of Henry III,
    who had 57, gives none. Asked as `reign_year_exact` asks it, the reign
    arithmetic every pass dates by, and not from `reign_bounds`: those end
    Henry VI's reign in 1461, and the readeption's 49 gives 1470."""
    return reigns.reign_year_exact(reign, n, month, day) is None


def _three_read_as_eight(printed: int, read: int) -> bool:
    """Is `read` the number `printed` with one or more of its 3s read as 8s,
    and nothing else? CPR 1247-58's flat-topped bold 3 (`37-38` read
    `87-88`), the one confusion `_head_misread` admits."""
    p, r = str(printed), str(read)
    diff = [(a, b) for a, b in zip(p, r) if a != b]
    return len(p) == len(r) and bool(diff) and all(
        x == ("3", "8") for x in diff)


def _head_misread(seen, second: int) -> int | None:
    """The first number of a head read on its scan whose second number the
    parser read as `second`, a 3 as an 8, or None."""
    status, printed = seen or ("", "")
    a, _, b = printed.partition("-")
    if status != "confirmed" or not (a.isdigit() and b.isdigit()):
        return None
    if not (1 <= int(a) < int(b) and _three_read_as_eight(int(b), second)):
        return None
    return int(a)


def _range_candidates(conn: sqlite3.Connection) -> dict:
    """{Archive identifier: [rows]}: the dated entries whose page a reader
    could ask, with the regnal year as the record STATES it
    (`regnalfromdate.stated_regnal_sql`), so a year counted from the date
    is never read as the head's."""
    from etl.iiif import ia_identifier
    from etl.regnalfromdate import stated_regnal_sql
    conn.row_factory = sqlite3.Row
    out = collections.defaultdict(list)
    for e in conn.execute(
            f"SELECT e.id, e.slug, e.source_url, e.leaf, e.raw_date_text,"
            f" e.volume_id, e.entry_order,"
            f" e.entry_date, e.year, {stated_regnal_sql(conn)} AS regnal_year,"
            f" m.short_code AS reign, vm.short_code AS vol_reign"
            f" FROM entries e JOIN volumes v ON v.id = e.volume_id"
            f" LEFT JOIN monarchs m ON m.id = e.monarch_id"
            f" LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            f" WHERE e.leaf IS NOT NULL AND e.entry_date IS NOT NULL"
            f" AND e.entry_date != '' AND e.source_url IS NOT NULL"
            f" ORDER BY e.id"):
        ident = ia_identifier(e["source_url"])
        if ident:
            out[ident].append(dict(e))
    return out


def _prints_a_range(pages: list) -> bool:
    """Does any line of these pages hold a regnal head that closes a printed
    range? A cheap look before the parse, read with the parser's own two
    patterns, so a volume holding none is never parsed."""
    from etl.aalt.parse_calendar import first_of_range
    from etl.aalt.parse_djvu import _REGNAL_RE
    for lines, *_ in pages:
        for line in lines:
            text = " ".join(w[1] for w in line)
            if any(first_of_range(text, m.start()) is not None
                   for m in _REGNAL_RE.finditer(text)):
                return True
    return False


def _read_by_key(parsed, head_leaf: bool = False) -> dict:
    """{(leaf, margin text, reading): {(first, second, page year, page
    years)}}: what a parse of a volume says of each entry it reads, keyed as
    `page_witness` keys the corpus's rows. With `head_leaf`, each reading
    also names the leaf whose line the head in force was read from
    (`regnal_leaf`), so two readings under two printings of one number are
    two readings (`--one-digit`)."""
    read = collections.defaultdict(set)
    for r in parsed:
        key = (r["leaf"], r["raw_date_text"], r["entry_text"])
        got = (r.get("regnal_from"), r["regnal_year"], r["page_year"],
               tuple(r.get("page_years") or ()))
        read[key].add(got + (r.get("regnal_leaf"),) if head_leaf else got)
    return read


def _notes_joined(conn: sqlite3.Connection, rows: list[dict]) -> dict:
    """{slug: ("act" | "note", the words the parser reads as one entry,
    whether the row after the act is only a note)}, for each of these rows
    held as an act with the editors' note under it as a row of its own: the
    act, and the note row, each read as the act's words followed by the
    note row's.

    The pairing is first `collapsedday.notes_after`'s, the day pass's since
    2026-10-26 (#81): the row after the act on its leaf, in the order the
    corpus holds them (`entry_order`), that is only a note (`only_a_note`:
    `Vacated because otherwise entered below.`, one sentence). The corpus
    cut such a note off its act when the splitter still cut at `Vacated`,
    and the parser no longer does, so neither row's own words are a reading
    of the page (CPR 1232-47's leaves 329 and 331, measured 2026-11-21).

    Then, for a row neither pair names, the range pass's own: the row after
    the act on its leaf that OPENS with a note word, whatever follows it
    (`_opens_with_a_note`): leaf 361's `Cancelled, Mandate to him to the
    above effect.`, the note and a second act, which `only_a_note` refuses
    (measured 2026-11-23, `docs/review/2026-11-23-what-the-43-leave.md`).
    Such a row is read only where the parser holds the act's words and the
    whole row's as one entry, which is the lookup `range_proposals` makes
    with these words: where it reads the second act apart, nothing is read.
    `only_a_note` is not widened for it, since the day and place passes pair
    with it and both gates survey the corpus with it. Every row of the
    leaves these rows stand on is read, dated or not, so the row after is
    the corpus's own; only rows of these rows' own scan (their Archive
    identifier) are paired, so a row of another scan filed in the same
    volume on the same leaf neither makes nor breaks a pair."""
    from etl.collapsedday import notes_after
    from etl.iiif import ia_identifier
    idents = {ia_identifier(e.get("source_url") or "") for e in rows}
    wanted = collections.defaultdict(set)
    for e in rows:
        if e.get("volume_id") is not None and e.get("leaf") is not None:
            wanted[e["volume_id"]].add(e["leaf"])
    out: dict = {}
    for vol, leaves in wanted.items():
        held = [dict(zip(("slug", "leaf", "entry_order", "entry_text"), r))
                for r in conn.execute(
                    "SELECT slug, leaf, entry_order, entry_text, source_url"
                    " FROM entries WHERE volume_id = ? AND leaf IS NOT NULL"
                    " AND entry_order IS NOT NULL", (vol,))
                if r[1] in leaves and ia_identifier(r[4] or "") in idents]
        after = notes_after(held)
        held.sort(key=lambda r: (r["leaf"], r["entry_order"]))
        pairs = [(act, note) for act, note in zip(held, held[1:])
                 if act["leaf"] == note["leaf"]]
        for act, note in pairs:
            if act["slug"] in after:
                words = f"{act['entry_text']} {after[act['slug']]}"
                out[act["slug"]] = ("act", words, True)
                out.setdefault(note["slug"], ("note", words, True))
        # The range pass's own pairs give a row a join only where the first
        # gave it none, so every answer above stands as it was.
        for act, note in pairs:
            if act["slug"] in after or not _opens_with_a_note(
                    note["entry_text"]):
                continue
            words = f"{act['entry_text']} {note['entry_text'].strip()}"
            out.setdefault(act["slug"], ("act", words, False))
            out.setdefault(note["slug"], ("note", words, False))
    return out


def marks_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """{slug: the `etl.sequence --only` mark this corpus still holds}.

    Four acts of CPR 1232-47 were marked uncertain by name on 2026-11-19,
    each because its date was read on the scan as wrong
    (`sequence_marks.csv`). A pass that gives such an act the date its page
    prints lifts the mark in its own ledger, which `refile.LATER_LEDGERS`
    names, or the marks' gate reads its write as the mark undone. Read off
    the corpus (`refile._holds`), never the file's status column; a missing
    file marks nothing."""
    from etl import refile, sequence
    path = path or sequence.LEDGER
    if not os.path.exists(path):
        return {}
    return {r["slug"]: r for r in refile.read_day_ledger(path)
            if r.get("status") != "withdrawn"
            and r.get("column") == "date_confidence"
            and refile._holds(conn, r) == "new"}


def _lifts_mark(e: dict, mark: dict | None, cells: list[dict],
                proposer: str | None = None) -> list[dict]:
    """The `date_confidence` cell that lifts an `etl.sequence --only` mark,
    or none. Only where the mark was written against exactly the date this
    pass moves (its `why` opens `out of sequence: <that date> `) and this
    pass moves it: a mark against another date stands.

    This pass moves only the year, so a mark whose reason names the
    editors' correction of the day stands too (`[rectius July 2.]`:
    `-03294` and `-03321`, marked for the year AND the day). It tests the
    date and that one word, and cannot read any other reason a mark gives:
    a mark about the day alone, against the date this pass moves, would be
    lifted (none is on 2026-11-21: `-03424`'s is against a date this pass
    never moves). A mark whose reason says the scan refutes the day
    (`read on its scan:`, `etl.sequence --only --read-on-scan`) stands
    whatever date it was written against: this pass moves the year, and
    the day stays the one the scan refuted (the review of 2026-11-21).
    `proposer` names the pass whose ledger lifts it (`--range`'s by
    default; `--iowa` lifts its own since 2026-11-23, `--iowa-day` since
    2026-11-28). `--iowa-day` moves the day as well, so for it the two
    phrases only keep a mark it could lift: the row keeps `uncertain` with
    the day its scan prints, which errs on the safe side."""
    from etl import refile
    date = next((c["new"] for c in cells if c["column"] == "entry_date"), None)
    why = (mark or {}).get("why", "")
    if (mark is None or date is None or "rectius" in why
            or "read on its scan:" in why
            or not why.startswith(f"out of sequence: {e['entry_date']} ")):
        return []
    why = (f"etl.sequence --only marked it {mark['new']} because"
           f" {e['entry_date']} was out of sequence (sequence_marks.csv), and"
           f" its own page gives it {date}: the mark is lifted to"
           f" {mark['old']}, the confidence it held before it.")
    return [dict(refile._row("entries", e["id"], e["slug"], "date_confidence",
                             mark["new"], mark["old"], why),
                 proposed_by=proposer or RANGE_PROPOSER)]


def range_proposals(conn: sqlite3.Connection, got: dict | None,
                    pages_for, years_seen: dict | None = None,
                    heads_seen: dict | None = None, positioned_for=None,
                    marks: dict | None = None
                    ) -> tuple[list[dict], dict]:
    """-> (the cells `apply_range` would write, {why not: [slugs]}).

    CPR 1232-47 prints the king's roll of his campaign in Poitou and Gascony
    under `26—27 HENRY III.` on every recto from page 306 to page 340, and
    the parser's `_REGNAL_RE` reads the SECOND number: so every act of May
    to October 1242 at Pons, Saintes, Tonnay, Taillebourg, Blaye and La
    Sauve was dated by 27 Henry III, in 1243, while each of those pages
    prints `1242.` in its margin. The head names two regnal years and the
    margin one calendar year, and the two printed things meet in exactly
    one regnal year for any day: that is the year this pass writes.

    Each entry is found on its page as `regnalmisread.page_witness` finds
    it -- its leaf, its margin text and its whole reading, exactly, in the
    parser's own reading of the cached page (`ocr_tesseract.cached_pages`,
    which writes nothing and fetches nothing) -- and the parse records,
    beside the second number, the first (`regnal_from`). An entry is taken
    where:

      * the head in force on its page prints a range, first number below
        the second;
      * it still carries the date the second number gives its day, so no
        other pass has moved it;
      * its page prints ONE year (`page_years`), and not that date's year;
      * exactly one earlier number of the range gives its day that year.

    The date, the year and the regnal number move; the day, the month, the
    king and the confidence do not. `got` is unused: the walk this module's
    other passes share cannot see a range head.

    Where Tesseract misread or lost one of the two printed things, the
    thing as read on a crop of the scan stands in for it, and only there:
    the margin year from `page_years_seen.csv` (`years_seen`), where the
    TSV reads no year or one that meets no number of the range (CPR
    1232-47's `1342.`, `1949.` and `12492.` for `1242.`, 13 leaves read on
    2026-11-19); the head's first number from `range_heads_seen.csv`
    (`heads_seen`), where the TSV's is no regnal year below the second
    (page 313's `96-27` for `26–27`). A page record that is `rejected`,
    or that names another year than the TSV where the TSV's year settles
    the act, refuses it: two readings of one printed year that disagree are
    no witness. Each defaults to its tracked file.

    `positioned_for(identifier)` hands the same cached pages with each
    word's top and height (`cached_pages(..., tops=True)`), and an entry
    the parser in Tesseract's order does not hold is looked up in the
    parser's reading of them in printed order (`by_position=True`), every
    guard after the lookup unchanged. Where Tesseract read a page's margin
    ahead of its body, the parser in its order gives every act the page's
    last margin date, and `etl.collapsedday` (2026-10-04) moved each such
    act's `raw_date_text` to the day printed beside it: so in Tesseract's
    order no reading holds the row, and the pass never asked its page
    (`_HELD_NOT_READ`; 26 acts of leaves 327, 334 and 342 of CPR 1232-47,
    measured 2026-11-20). Read in printed order each takes its own day, and
    the head and the page's year are the page's own printed things, read
    off the same lines. The parser's YEAR in printed order is never taken
    (a misread head governs it there: `parse_djvu._parse_pages`): this pass
    takes only the head's numbers and the page's year, as it does in
    Tesseract's order. Without `positioned_for` nothing is looked up so.

    Where neither order holds a row's own words, it is looked up read with
    the editors' note row after it, or, for that note row, with the act
    above it (`_notes_joined`, `collapsedday.notes_after`'s pairing): the
    corpus holds such an act and its note (`Vacated because otherwise
    entered below.`) as two rows, the parser reads them as one entry, and
    both rows are dated as that entry is (CPR 1232-47's leaves 329 and 331,
    2026-11-21). Where no such note follows, the row after that opens with
    a note word and holds more is joined the same way (leaf 361's
    `Cancelled, Mandate to him to the above effect.`, 2026-11-26). Both
    lookups are made in both orders, the row's own words first.

    `marks` ({slug: mark}, default `marks_held`) are the acts `etl.sequence
    --only` marked uncertain by name: one this pass re-dates against
    exactly the date the mark was written for has the mark lifted, a
    `date_confidence` cell in this pass's own ledger (`_lifts_mark`).

    An entry its page reads under no range head is no business of this pass
    and is not named, except one that states the second number of a range,
    on a leaf inside that range's run of leaves, whose page's year as read
    is not the one it carries (`_RANGE_NO_HEAD`): the pass cannot ask that
    page, and says so, unless the head in force over its leaf was read on
    its scan (`range_heads_seen.csv`, `confirmed`): then that head is the
    one asked, as on `_range_cells`' path. Leaf 364 of CPR 1232-47 (page 330
    scanned again, a verso the scan files after page 341's `27 HENRY
    III.`) is that shape, its head (page 329's `26-27`) and its year
    (`1242.`, read `1249.`) read on 2026-11-21; the single-head
    leaves after the run, whose margin years Tesseract misread (`1342.`,
    `1943.`, `1248.`, 94 rows), are not."""
    from etl import regnalmisread
    from etl.aalt.parse_djvu import _parse_pages
    if years_seen is None:
        years_seen = regnalmisread.read_page_years()
    if heads_seen is None:
        heads_seen = read_range_heads()
    if marks is None:
        marks = marks_held(conn)
    left: dict = collections.defaultdict(list)
    cells = []
    for ident, rows in sorted(_range_candidates(conn).items()):
        pages = pages_for(ident)
        if pages is None:
            # Not asked, and named, so that a ledger row of this volume is
            # kept as it stands (`range_unread_of`): a run on a machine
            # without the cache must not withdraw what one with it wrote.
            left[regnalmisread._HELD_NO_PAGE].extend(e["slug"] for e in rows)
            continue
        if not _prints_a_range(pages):
            continue
        reign = rows[0]["vol_reign"] or rows[0]["reign"]
        read = _read_by_key(_parse_pages(pages, ident, reign, split=True))
        # {second number: (first leaf, last leaf)} the volume reads under a
        # range head closing in it: the run of the range.
        runs: dict = {}
        for (leaf, *_), readings in read.items():
            for f, sec, *_ in readings:
                if f is not None:
                    lo, hi = runs.get(sec, (leaf, leaf))
                    runs[sec] = (min(lo, leaf), max(hi, leaf))
        position: list = []                 # parsed only if a row asks it

        def lookup(key):
            """(the readings of `key`, whether they were found in printed
            order): Tesseract's order first, then printed order."""
            got_ = read.get(key)
            if got_ or positioned_for is None:
                return got_, False
            if not position:
                pos = positioned_for(ident)
                position.append(_read_by_key(_parse_pages(
                    pos, ident, reign, split=True, by_position=True)
                    if pos else []))
            return position[0].get(key), True

        text = regnalmisread._readings(conn, [e["id"] for e in rows])
        joins = None                        # read only if a row asks it
        for e in rows:
            got_, positioned = lookup(
                (e["leaf"], e["raw_date_text"], text[e["id"]]))
            joined = None
            if not got_:
                if joins is None:
                    joins = _notes_joined(conn, rows)
                joined = joins.get(e["slug"])
                if joined is not None:
                    got_, positioned = lookup(
                        (e["leaf"], e["raw_date_text"], joined[1]))
            if not got_:
                left[regnalmisread._HELD_NOT_READ].append(e["slug"])
                continue
            if len(got_) > 1:
                left[regnalmisread._HELD_AMBIGUOUS].append(e["slug"])
                continue
            first, second, page_year, years = next(iter(got_))
            at = (ident, e["leaf"])
            seen = (heads_seen.get(at) or ("",))[0] == "confirmed"
            if e["regnal_year"] != second or (first is None and not seen):
                # No range head over this entry: named only where it states
                # a range's second number, inside that range's run of
                # leaves, on a page whose year as read is not its own.
                lo, hi = runs.get(second, (None, None))
                if (first is None and e["regnal_year"] == second
                        and lo is not None and lo <= e["leaf"] <= hi
                        and page_year and page_year != e["year"]):
                    left[_RANGE_NO_HEAD].append(e["slug"])
                continue
            mine = _range_cells(e, first, second, page_year, years, left,
                                years_seen.get(at), heads_seen.get(at))
            mine += _lifts_mark(e, marks.get(e["slug"]), mine) if mine else []
            for c in mine:
                if joined is not None and joined[2]:
                    c["why"] += (_WITH_ITS_NOTE if joined[0] == "act"
                                 else _WITH_ITS_ACT)
                elif joined is not None:
                    c["why"] += (_OPENS_WITH_ITS_NOTE if joined[0] == "act"
                                 else _OPENS_THE_NOTE_ON_ITS_ACT)
                if positioned:
                    c["why"] += _IN_PRINTED_ORDER
            cells.extend(mine)
    n = len({c["slug"] for c in cells})
    if n > MAX_RANGED:
        raise TooManyRanged(
            f"{n} acts under a printed range head would be re-dated, and the"
            f" ceiling is {MAX_RANGED}, the whole class on the served corpus"
            " of 2026-11-18. Exceeding it means the range reading, the page"
            " witness or reign_year_exact has changed meaning; re-measure it"
            " and move MAX_RANGED deliberately rather than re-dating the"
            " difference in silence.")
    return cells, left


def _range_cells(e: dict, first: int, second: int, page_year,
                 years: tuple, left: dict, year_seen=None,
                 head_seen=None) -> list[dict]:
    """The cell-ledger rows of one act under a range head, or none and its
    reason in `left`. `year_seen` and `head_seen` are this leaf's rows of
    `page_years_seen.csv` and `range_heads_seen.csv`. A record supplies a
    printed thing only where the TSV's own reading of it fails; a page
    record that is `rejected`, or that names another year than a TSV
    reading which settles the act, refuses it wherever it stands."""
    from etl import refile, regnalmisread
    reign = e["reign"] or e["vol_reign"]
    y, mo, d = (int(x) for x in e["entry_date"].split("-"))
    if _gives_no_date(reign, second, mo, d):
        return _never_had_cells(e, first, second, page_year, years, left,
                                year_seen, head_seen)
    tsv_first, tsv_year = first, page_year
    if first is None or not 1 <= first < second:
        first = _head_read(head_seen, second)
        if first is None:
            confirmed = (head_seen or ("",))[0] == "confirmed"
            left[_RANGE_HEAD_ANOTHER if confirmed
                 else _RANGE_FIRST].append(e["slug"])
            return []
    if reigns.reign_year_exact(reign, second, mo, d) != e["year"] or y != e["year"]:
        left[_RANGE_MOVED].append(e["slug"])
        return []
    if len(years) > 1:
        left[regnalmisread._HELD_TWO_YEARS].append(e["slug"])
        return []

    def meeting(year: int) -> list[int]:
        return [r for r in range(first, second)
                if reigns.reign_year_exact(reign, r, mo, d) == year]

    status, read = (year_seen or ("",))[0], _year_read(year_seen)
    if status == "rejected" or (status == "confirmed" and read is None):
        left[_RANGE_SCAN_REFUSED].append(e["slug"])
        return []
    if page_year and (page_year == e["year"]
                      or len(meeting(page_year)) == 1):
        if status == "confirmed" and read != page_year:
            # Two readings of one printed year disagree: neither is taken.
            left[_RANGE_SCAN_DISAGREES].append(e["slug"])
            return []
    elif read is None:
        left[_RANGE_ANOTHER if tsv_year
             else regnalmisread._HELD_NO_YEAR].append(e["slug"])
        return []
    else:
        page_year = read
    if page_year == e["year"]:
        left[_RANGE_SECOND].append(e["slug"])
        return []
    meet = meeting(page_year)
    if len(meet) != 1:
        left[_RANGE_SCAN_ANOTHER].append(e["slug"])
        return []
    iso = real_date(page_year, mo, d)
    if iso is None:
        left[_RANGE_NO_DAY].append(e["slug"])
        return []
    head = (f"the head in force prints the range {first}-{second} {reign}"
            + ("" if first == tsv_first else
               f", read on its scan (range_heads_seen.csv) where the TSV"
               f" reads {tsv_first}-{second}," if tsv_first is not None else
               f", read on its scan (range_heads_seen.csv) where the parser"
               f" reads no range over it, {second} alone,")
            + f" and the parser read {second}")
    page = (f"the entry's own page prints {page_year}"
            + ("" if page_year == tsv_year else
               f", read on its scan (page_years_seen.csv) where the TSV"
               f" reads {tsv_year or 'no year'}"))
    why = (f"{head}; regnal {meet[0]} gives {iso[5:]} the year {page_year},"
           f" and {page}.")
    moves = [("entry_date", e["entry_date"], iso),
             ("year", e["year"], page_year),
             ("regnal_year", second, meet[0])]
    return [dict(refile._row("entries", e["id"], e["slug"], col, old, new,
                             why), proposed_by=RANGE_PROPOSER)
            for col, old, new in moves if old != new]


def _never_had_cells(e: dict, first: int, second: int, page_year,
                     years: tuple, left: dict, year_seen=None,
                     head_seen=None) -> list[dict]:
    """An act under a range head whose second number the parser read as a
    regnal year the reign never had: its `regnal_year` cell, or none and its
    reason in `left`.

    CPR 1247-58 prints the Gascon roll of 1253-54 under `37-38 HENRY III.`,
    and its flat-topped bold 3 reads as an 8: Tesseract read the head
    `37-88` (pages 243, 245) and `87-88` (pages 247, 293). The parser keeps
    the second number, so 33 acts of September and October 1253 state 88,
    and carry the date their margin gives, because 88 gives none. Their day
    gives 37, the head's first number: the head and the margin, two printed
    things, meet in it. So the act takes the first number where:

      * it carries the year its own page prints, on a page printing one;
      * the head's first number gives the act's day a date, as the TSV
        reads it, or, where the TSV's gives none (`87`), on a crop of the
        scan whose second number the parser read as this one, a 3 as an 8
        (`range_heads_seen.csv`);
      * that number gives the act's own day the year its page prints.

    Only the regnal year moves: the date is the page's already. A page
    record that is `rejected`, or names another year than the TSV, refuses
    the act, as it does on `_range_cells`' path."""
    from etl import refile, regnalmisread
    reign = e["reign"] or e["vol_reign"]
    y, mo, d = (int(x) for x in e["entry_date"].split("-"))
    if len(years) > 1:
        left[regnalmisread._HELD_TWO_YEARS].append(e["slug"])
        return []
    if not page_year or page_year != e["year"] or y != e["year"]:
        left[_NEVER_HAD_PAGE].append(e["slug"])
        return []
    status, read = (year_seen or ("",))[0], _year_read(year_seen)
    if status == "rejected" or (status == "confirmed" and read is None):
        left[_RANGE_SCAN_REFUSED].append(e["slug"])
        return []
    if status == "confirmed" and read != page_year:
        left[_RANGE_SCAN_DISAGREES].append(e["slug"])
        return []
    if first is not None and not _gives_no_date(reign, first, mo, d):
        head = f"the head in force reads {first}-{second} {reign} in the TSV"
    else:
        tsv = f"{first}-{second}" if first is not None else f"{second} alone"
        first = _head_misread(head_seen, second)
        if first is None or _gives_no_date(reign, first, mo, d):
            left[_NEVER_HAD_FIRST].append(e["slug"])
            return []
        head = (f"the head in force prints the range {head_seen[1]} {reign},"
                f" read on its scan (range_heads_seen.csv) where the TSV"
                f" reads {tsv},")
    if reigns.reign_year_exact(reign, first, mo, d) != e["year"]:
        left[_NEVER_HAD_DAY].append(e["slug"])
        return []
    why = (f"{head} and the parser read {second}, a regnal year {reign} never"
           f" had; regnal {first} gives {e['entry_date'][5:]} the year"
           f" {e['year']}, which the entry's own page prints and the entry"
           f" carries.")
    return [dict(refile._row("entries", e["id"], e["slug"], "regnal_year",
                             second, first, why),
                 proposed_by=RANGE_PROPOSER)]


def apply_range(conn: sqlite3.Connection, cells: list[dict],
                path: str | None = None, write: bool = True,
                unread: set | None = None) -> int:
    """Write the re-dated cells, every original on disk first. -> cells
    written. `apply_misread`'s contract, with its own ledger."""
    from etl import refile
    path = path or RANGE_LEDGER
    keep = ({r["slug"] for r in refile.read_day_ledger(path)}
            if unread is None else set(unread))
    return refile.write_cells(conn, cells, path,
                              decided_by=RANGE_PROPOSER,
                              withdrawn=RANGE_WITHDRAWN,
                              undo="--range --revert", write=write,
                              keep=frozenset(keep), owner=RANGE_PROPOSER)


def range_unread_of(left: dict) -> set:
    """The rows left for want of a page read HERE (`misread_unread_of`)."""
    return misread_unread_of(left)


def revert_range(conn: sqlite3.Connection,
                 path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original the range pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or RANGE_LEDGER,
                               owner=RANGE_PROPOSER)


def range_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the range ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or RANGE_LEDGER)


# A single running head whose 3s Tesseract read as 8s (`--threes`,
# 2026-11-21). CPR 1247-58 prints `33 HENRY III.` over leaves 45 to 64 in its
# flat-topped bold 3, and the TSV reads it `88`: a regnal year Henry III never
# had, so the parser dated those acts by their page's margin year and kept
# the 88. The range pass reads a head printing two numbers; this one reads a
# head printing one.
THREES_LEDGER = os.path.join(ROOT, "data", "aalt",
                             "regnal_threes_read_as_eights.csv")
THREES_PROPOSER = "etl.regnalturnover --threes"
THREES_WITHDRAWN = ("no longer proposed: the entry's own page no longer prints"
                    " the year its day and its head's number, each 8 a 3,"
                    " meet in")
# Every dated row of the served corpus of 2026-11-21 whose stated number its
# reign never had for its day, holds an 8, and has exactly one reading with
# 3s for 8s that its own day gives: 311 in 6 volumes, before any page is
# asked. More means the reading, the page witness or reign_year_exact has
# changed meaning.
MAX_THREES = 311


class TooManyThrees(RuntimeError):
    pass


_THREES_RANGE = ("the head in force over its page prints a range, which"
                 " `--range` reads")
_THREES_NOT_STATED = ("the parser reads another number over it on its page"
                      " than the entry states")
_THREES_PAGE = ("the entry does not carry the year its own page prints, so"
                " its date is no witness to the head's number")
_THREES_DAY = ("its day gives no number the head's could be with one or more"
               " of its 8s a 3 (the margin year misread too, or an act of"
               " another regnal year enrolled under the head)")


def threes_for_eights(n: int) -> list[int]:
    """Every number `n` could be with one or more of its 8s a 3 the TSV read
    as 8, and nothing else (`_three_read_as_eight`): 88 gives 33, 38 and 83;
    86 gives 36; a number holding no 8 gives none."""
    s = str(n)
    at = [i for i, c in enumerate(s) if c == "8"]
    out = []
    for mask in range(1, 1 << len(at)):
        t = list(s)
        for k, i in enumerate(at):
            if mask >> k & 1:
                t[i] = "3"
        out.append(int("".join(t)))
    return sorted(out)


def _threes_candidate(e: dict) -> bool:
    """Does this dated row state a number its reign never had for its day,
    holding an 8? Only such a row can be a head's 3 read as 8 that the
    parser could not date by."""
    n, reign = e["regnal_year"], e["reign"] or e["vol_reign"]
    if n is None or not reign or "8" not in str(n):
        return False
    try:
        _, mo, d = (int(x) for x in e["entry_date"].split("-"))
    except ValueError:
        return False
    return _gives_no_date(reign, n, mo, d)


def threes_proposals(conn: sqlite3.Connection, got: dict | None, pages_for
                     ) -> tuple[list[dict], dict]:
    """-> (the cells `apply_threes` would write, {why not: [slugs]}).

    A dated row whose stated regnal number its reign never had for its day
    (`_gives_no_date`) was dated by its page's margin year, not by its head:
    the parser falls back to the year printed on the entry's own page when
    the head's number gives none (`etl.regnalmisread`'s docstring). Where
    that number holds an 8 and the book prints its 3s flat-topped, the head
    may be a 3 read as 8: CPR 1247-58's `33 HENRY III.` read `88`, Close
    Edward I vol. V's `33 EDWARD I.` read `88`. So the row takes the reading
    with 3s for 8s where:

      * its own page, parsed from the cache as `page_witness` parses it,
        holds exactly one reading of it, under a single head (a range is
        `--range`'s) reading the number it states;
      * that page prints ONE year, and the row carries it, so its date is
        the page's own;
      * the day it carries falls in exactly one regnal year of its reign,
        inside the reign's own first and last day (`regnal_of_day`), and
        that year is one of the number's readings with 3s for 8s
        (`threes_for_eights`). Where the parser gave an act the day of the
        act above it (`etl.collapsedday`'s class), that day is another
        act's on the same page; the review of 2026-11-21 read 36 such rows
        and every printed day on their pages fell in the same regnal year.

    The head's number and the margin's year are two printed things, and the
    only confusion admitted between the head as printed and as read is a 3
    read as 8, each differing digit: 88 is 33, 38 or 83 and no other number,
    so the day chooses between at most two years five apart. Only the
    regnal year moves; the date is the page's already. `got` is unused."""
    from etl import regnalmisread
    from etl.aalt.parse_djvu import _parse_pages
    left: dict = collections.defaultdict(list)
    cells = []
    for ident, rows in sorted(_range_candidates(conn).items()):
        mine = [e for e in rows if _threes_candidate(e)]
        if not mine:
            continue
        pages = pages_for(ident)
        if pages is None:
            # Not asked, and named, so a ledger row of this volume is kept
            # as it stands (`range_unread_of`).
            left[regnalmisread._HELD_NO_PAGE].extend(e["slug"] for e in mine)
            continue
        reign = rows[0]["vol_reign"] or rows[0]["reign"]
        read = _read_by_key(_parse_pages(pages, ident, reign, split=True))
        text = regnalmisread._readings(conn, [e["id"] for e in mine])
        for e in mine:
            got_ = read.get((e["leaf"], e["raw_date_text"], text[e["id"]]))
            if not got_:
                left[regnalmisread._HELD_NOT_READ].append(e["slug"])
                continue
            if len(got_) > 1:
                left[regnalmisread._HELD_AMBIGUOUS].append(e["slug"])
                continue
            cells.extend(_threes_cells(e, *next(iter(got_)), left))
    n = len({c["slug"] for c in cells})
    if n > MAX_THREES:
        raise TooManyThrees(
            f"{n} rows would take a reading of their head's number with 3s"
            f" for 8s, and the ceiling is {MAX_THREES}, the whole class on"
            " the served corpus of 2026-11-21. Exceeding it means the"
            " reading, the page witness or reign_year_exact has changed"
            " meaning; re-measure it and move MAX_THREES deliberately rather"
            " than writing the difference in silence.")
    return cells, left


def _threes_cells(e: dict, first, second, page_year, years: tuple,
                  left: dict) -> list[dict]:
    """The `regnal_year` cell of one row under a single head read with its
    3s as 8s, or none and its reason in `left`."""
    from etl import refile, regnalmisread
    reign = e["reign"] or e["vol_reign"]
    y, mo, d = (int(x) for x in e["entry_date"].split("-"))
    if first is not None:
        left[_THREES_RANGE].append(e["slug"])
        return []
    if second != e["regnal_year"]:
        left[_THREES_NOT_STATED].append(e["slug"])
        return []
    if len(years) > 1:
        left[regnalmisread._HELD_TWO_YEARS].append(e["slug"])
        return []
    if not page_year or page_year != e["year"] or y != e["year"]:
        left[_THREES_PAGE].append(e["slug"])
        return []
    # `regnal_of_day` answers only inside the reign's own first and last day:
    # `regnal_of_date` keeps counting after a death or a deposition, and
    # would give 3 Richard III to a day of September 1485 (the review of
    # 2026-11-21; no row of the served corpus lies past its reign's end).
    gives = reigns.regnal_of_day(reign, e["entry_date"])
    meet = [m for m in threes_for_eights(second)
            if m == gives and reigns.reign_year_exact(reign, m, mo, d) == y]
    if len(meet) != 1:
        left[_THREES_DAY].append(e["slug"])
        return []
    why = (f"the head in force over its page reads {second} {reign} in the"
           f" TSV, a regnal year {reign} never had for this day; with"
           f" {'its 8s' if str(second).count('8') > 1 else 'its 8'}"
           f" read as the 3s the book prints flat-topped it is {meet[0]},"
           f" the regnal year the day it carries, {e['entry_date'][5:]} {y},"
           f" falls in, and {y} is the year its own page prints and the"
           f" entry carries.")
    return [dict(refile._row("entries", e["id"], e["slug"], "regnal_year",
                             second, meet[0], why),
                 proposed_by=THREES_PROPOSER)]


def apply_threes(conn: sqlite3.Connection, cells: list[dict],
                 path: str | None = None, write: bool = True,
                 unread: set | None = None) -> int:
    """Write the cells, every original on disk first (`apply_range`'s
    contract, with its own ledger)."""
    from etl import refile
    path = path or THREES_LEDGER
    keep = ({r["slug"] for r in refile.read_day_ledger(path)}
            if unread is None else set(unread))
    return refile.write_cells(conn, cells, path,
                              decided_by=THREES_PROPOSER,
                              withdrawn=THREES_WITHDRAWN,
                              undo="--threes --revert", write=write,
                              keep=frozenset(keep), owner=THREES_PROPOSER)


def revert_threes(conn: sqlite3.Connection,
                  path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original `--threes` wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or THREES_LEDGER,
                               owner=THREES_PROPOSER)


def threes_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the threes ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or THREES_LEDGER)


# A running head printing ONE digit that Tesseract read as two
# (`--one-digit`, 2026-11-26). CPR 1307-13 prints `3 EDWARD II.` over leaves
# 204 to 250 and the TSV reads it `38`, a regnal year Edward II never had, so
# the parser dated those acts by their page's margin year and kept the 38:
# class B of the 1,121 rows classed on 2026-11-23
# (docs/review/2026-11-23-the-number-their-reign-never-had.md), every head
# over the class read on its scan into `heads_seen.csv`. The TSV's own box
# says how many digits a head prints and not which (`3` read `38` keeps the
# first, `9` read `59` the second), so the reading on the scan is the
# witness, and the box and the day are checks.
HEADS_SEEN = os.path.join(ROOT, "data", "aalt", "heads_seen.csv")
ONE_DIGIT_LEDGER = os.path.join(ROOT, "data", "aalt",
                                "regnal_one_digit_heads.csv")
ONE_DIGIT_PROPOSER = "etl.regnalturnover --one-digit"
ONE_DIGIT_WITHDRAWN = ("no longer proposed: the entry's own page no longer"
                       " reads it under a head heads_seen.csv reads as the"
                       " one digit its own day gives")
# A head's number token over one digit's width read off the same line's page
# number (`heads_seen.csv`'s `glyphs`): the 23 heads read on their scans as
# one digit measure 0.85 to 1.03, the 35 printing two 1.79 to 2.95. Where the
# TSV's box cannot say (a stray mark read into the token, a page number read
# as letters, a mid-page part heading printing none), the width is measured
# on the crop's ink and the row's note says against what: leaf 313 of
# `calendarofpatent06grea` 1.06 (its box 1.86), leaf 449 0.95, leaf 158 of
# `calendarpatentr05offigoog` 0.98, measured 2026-11-27. Ink over ink is a
# slightly different scale from box over box (a box's pitch holds the space
# between digits): by boxes leaf 449 measures 0.84, and leaf 313's digit
# alone about 0.93. All five figures stand far from 1.5.
ONE_GLYPH = 1.5
# Every dated row of the served corpus of 2026-11-26 stating a two-figure
# number its reign never had for its day, read on its page under a head
# heads_seen.csv reads on its scan as one of those two figures, before the
# box, the page or the day is asked: 322 (318 of the 340 rows the classing of
# 2026-11-23 called B, 20 of them not read on their page and 2 under
# `49 HENRY VI.`, and 4 it called D or Z under the same heads). 242 are
# written. More means the reading, the page witness or reign_year_exact has
# changed meaning.
MAX_ONE_DIGIT = 322


class TooManyOneDigit(RuntimeError):
    pass


class HeadsSeenUnreadable(RuntimeError):
    pass


_ONE_RANGE = ("the head in force over its page prints a range, which"
              " `--range` reads")
_ONE_NOT_STATED = ("the parser reads another number over it on its page than"
                   " the entry states")
_ONE_UNSEEN = ("the head the parser read over it has not been read on its"
               " scan (heads_seen.csv holds no confirmed reading of that"
               " leaf)")
_ONE_NOT_ONE = ("the head read on its scan prints more than one digit, so it"
                " is not one digit read as two (another confusion: the 3"
                " read 8, or the date misread too)")
_ONE_READ_ANOTHER = ("heads_seen.csv's reading of that leaf names another"
                     " number in the TSV than the parser read, so it is the"
                     " record of another line")
_ONE_NOT_IN_READING = ("the digit the scan prints is not one of the two the"
                       " TSV read, so the TSV did not read that one digit as"
                       " two")
_ONE_BOX = ("the head's number token is not one digit wide by its line's"
            " page number (heads_seen.csv's glyphs), or was not measured, so"
            " the box does not confirm the one digit the scan prints")
_ONE_PAGE = ("the entry does not carry the year its own page prints, so its"
             " date is no witness to the head's number")
_ONE_DAY = ("its own day does not give the digit its head prints (its margin"
            " year misread too, or an act of another regnal year enrolled"
            " under the head)")


def read_heads_seen(path: str | None = None) -> dict:
    """{(identifier, leaf): {"status", "read", "printed", "glyphs"}}, from
    `heads_seen.csv`: the running head printed on that leaf, read on a crop
    of the scan (`printed`, `5` or `33`), the number the TSV read in it
    (`read`, the first figures of `read_as`), and its number token's width
    in digits by the same line's page number (`glyphs`, None where it was
    not measured; measured on the crop's ink where the TSV's box could not
    be, the note saying against what).

    A missing or unreadable file is an error, not an empty ledger: read as
    no row, it would refuse every row and withdraw every proposal."""
    path = path or HEADS_SEEN
    need = {"identifier", "leaf", "read_as", "printed", "glyphs", "status"}
    try:
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
            fields = set(rows[0]) if rows else set()
    except (OSError, UnicodeDecodeError) as exc:
        raise HeadsSeenUnreadable(f"{path}: {exc}") from exc
    if not need <= fields:
        raise HeadsSeenUnreadable(
            f"{path} holds no rows, or lacks the columns"
            f" {', '.join(sorted(need - fields))}: refusing to read it as"
            f" no heads read")
    out = {}
    for n, r in enumerate(rows, start=2):
        read = re.match(r"\D*(\d+)", r["read_as"] or "")
        glyphs = (r["glyphs"] or "").strip()
        try:
            key = (r["identifier"].strip(), int(r["leaf"]))
            width = float(glyphs) if glyphs else None
        except (AttributeError, TypeError, ValueError) as exc:
            raise HeadsSeenUnreadable(
                f"{path} line {n}: a leaf or a box width that is no number"
                f" ({exc}): refusing to read the file as fewer heads") from exc
        out[key] = {
            "status": (r["status"] or "").strip(),
            "read": int(read.group(1)) if read else None,
            "printed": (r["printed"] or "").strip(),
            "glyphs": width}
    return out


def _one_digit_candidate(e: dict) -> bool:
    """Does this dated row state a two-figure number its reign never had for
    its day? Only such a row can sit under a one-digit head read as two."""
    n, reign = e["regnal_year"], e["reign"] or e["vol_reign"]
    if not isinstance(n, int) or not reign or not 10 <= n <= 99:
        return False
    try:
        _, mo, d = (int(x) for x in e["entry_date"].split("-"))
    except ValueError:
        return False
    return _gives_no_date(reign, n, mo, d)


def one_digit_proposals(conn: sqlite3.Connection, got: dict | None,
                        pages_for, seen: dict | None = None
                        ) -> tuple[list[dict], dict]:
    """-> (the cells `apply_one_digit` would write, {why not: [slugs]}).

    A dated row whose stated regnal number its reign never had for its day
    (`_gives_no_date`) was dated by its page's margin year, not by its head
    (`etl.regnalmisread`'s docstring). Where the head in force over it
    prints ONE digit and the TSV read that glyph as two figures, one of them
    the printed digit (`3 EDWARD II.` read `38`, `5` read `53` or `56`, `9`
    read `59`, `2` read `29`), the row takes the printed digit where:

      * its own page, parsed from the cache as `page_witness` parses it,
        holds exactly one reading of it, under a single head (a range is
        `--range`'s) reading the number it states, read from one leaf
        (`regnal_leaf`);
      * `heads_seen.csv` holds a `confirmed` reading of the head on that
        leaf, printing one digit, the TSV's reading of which is the number
        the parser read, and that digit is one of its two figures: this is
        the witness;
      * the head's number token is one digit wide by its line's page
        number (`glyphs` under `ONE_GLYPH`): a check;
      * its page prints ONE year and the row carries it, so its date is the
        page's own;
      * the day it carries falls in exactly the regnal year the scan
        prints, inside the reign's own first and last day
        (`regnal_of_day`): a check. The day alone meets one of a two-figure
        reading's digits on 12.3% of random days of the reign (2026-11-23),
        so it cannot choose the digit. Leaf 480 of CPR 1307-13 prints
        `5 EDWARD II.` (read `56`) over 3 acts the corpus holds on 20 to 23
        February 1313, which 6 gives, and they are refused here: the page
        prints `1312.`, which the TSV read `1313.`, so their date is a year
        late and 5 is right for the day printed (a date repair, `TODO.md`).

    `--threes` cannot take a row this pass takes: it gives a reading of the
    same length as the number read, two figures, where this pass gives one,
    and each takes only the number the row's own day gives. Only the
    regnal year moves; the date is the page's already. `got` is unused."""
    from etl import regnalmisread
    from etl.aalt.parse_djvu import _parse_pages
    seen = read_heads_seen() if seen is None else seen
    left: dict = collections.defaultdict(list)
    cells = []
    for ident, rows in sorted(_range_candidates(conn).items()):
        mine = [e for e in rows if _one_digit_candidate(e)]
        if not mine:
            continue
        pages = pages_for(ident)
        if pages is None:
            # Not asked, and named, so a ledger row of this volume is kept
            # as it stands (`range_unread_of`).
            left[regnalmisread._HELD_NO_PAGE].extend(e["slug"] for e in mine)
            continue
        reign = rows[0]["vol_reign"] or rows[0]["reign"]
        read = _read_by_key(_parse_pages(pages, ident, reign, split=True),
                            head_leaf=True)
        text = regnalmisread._readings(conn, [e["id"] for e in mine])
        for e in mine:
            got_ = read.get((e["leaf"], e["raw_date_text"], text[e["id"]]))
            if not got_:
                left[regnalmisread._HELD_NOT_READ].append(e["slug"])
                continue
            if len(got_) > 1:
                left[regnalmisread._HELD_AMBIGUOUS].append(e["slug"])
                continue
            cells.extend(_one_digit_cells(e, ident, *next(iter(got_)), seen,
                                          left))
    n = len({c["slug"] for c in cells})
    if n > MAX_ONE_DIGIT:
        raise TooManyOneDigit(
            f"{n} rows would take the one digit their head prints, and the"
            f" ceiling is {MAX_ONE_DIGIT}, class B on the served corpus of"
            " 2026-11-26. Exceeding it means the reading, the page witness"
            " or reign_year_exact has changed meaning; re-measure it and move"
            " MAX_ONE_DIGIT deliberately rather than writing the difference"
            " in silence.")
    return cells, left


def _one_digit_cells(e: dict, ident: str, first, second, page_year,
                     years: tuple, head_leaf, seen: dict,
                     left: dict) -> list[dict]:
    """The `regnal_year` cell of one row under a one-digit head read as two
    figures, or none and its reason in `left`."""
    from etl import refile, regnalmisread
    reign = e["reign"] or e["vol_reign"]
    y, mo, d = (int(x) for x in e["entry_date"].split("-"))
    if first is not None:
        left[_ONE_RANGE].append(e["slug"])
        return []
    if second != e["regnal_year"]:
        left[_ONE_NOT_STATED].append(e["slug"])
        return []
    head = seen.get((ident, head_leaf)) if head_leaf is not None else None
    if not head or head["status"] != "confirmed":
        left[_ONE_UNSEEN].append(e["slug"])
        return []
    printed = head["printed"]
    if not (len(printed) == 1 and printed in "123456789"):
        left[_ONE_NOT_ONE].append(e["slug"])
        return []
    if head["read"] != second:
        left[_ONE_READ_ANOTHER].append(e["slug"])
        return []
    if not (10 <= second <= 99 and printed in str(second)):
        left[_ONE_NOT_IN_READING].append(e["slug"])
        return []
    if head["glyphs"] is None or head["glyphs"] >= ONE_GLYPH:
        left[_ONE_BOX].append(e["slug"])
        return []
    if len(years) > 1:
        left[regnalmisread._HELD_TWO_YEARS].append(e["slug"])
        return []
    if not page_year or page_year != e["year"] or y != e["year"]:
        left[_ONE_PAGE].append(e["slug"])
        return []
    p = int(printed)
    # `regnal_of_day` answers only inside the reign's own first and last day
    # (`--threes`' reason: `regnal_of_date` counts on past a death).
    if (reigns.regnal_of_day(reign, e["entry_date"]) != p
            or reigns.reign_year_exact(reign, p, mo, d) != y):
        left[_ONE_DAY].append(e["slug"])
        return []
    why = (f"the head in force over its page, read from leaf {head_leaf},"
           f" reads {second} {reign} in the TSV, a regnal year {reign} never"
           f" had for this day; read on its scan it prints {p}"
           f" (heads_seen.csv), one digit {head['glyphs']:.2f} digits wide"
           f" by its line's page number, and {p} is the regnal year the day"
           f" it carries, {e['entry_date'][5:]} {y}, falls in, and {y} is the"
           f" year its own page prints and the entry carries.")
    return [dict(refile._row("entries", e["id"], e["slug"], "regnal_year",
                             second, p, why),
                 proposed_by=ONE_DIGIT_PROPOSER)]


def apply_one_digit(conn: sqlite3.Connection, cells: list[dict],
                    path: str | None = None, write: bool = True,
                    unread: set | None = None) -> int:
    """Write the cells, every original on disk first (`apply_range`'s
    contract, with its own ledger)."""
    from etl import refile
    path = path or ONE_DIGIT_LEDGER
    keep = ({r["slug"] for r in refile.read_day_ledger(path)}
            if unread is None else set(unread))
    return refile.write_cells(conn, cells, path,
                              decided_by=ONE_DIGIT_PROPOSER,
                              withdrawn=ONE_DIGIT_WITHDRAWN,
                              undo="--one-digit --revert", write=write,
                              keep=frozenset(keep), owner=ONE_DIGIT_PROPOSER)


def revert_one_digit(conn: sqlite3.Connection,
                     path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original `--one-digit` wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or ONE_DIGIT_LEDGER,
                               owner=ONE_DIGIT_PROPOSER)


def one_digit_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the one-digit ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or ONE_DIGIT_LEDGER)


# The dated Iowa rows its running head misdated, re-dated by a page read on
# its PDF (`--iowa`, 2026-11-21). The Iowa volumes have no Tesseract cache,
# so the passes above cannot ask their pages; the head and the margin are
# read on crops of the page PDFs instead and recorded in IOWA_HEADS_SEEN.
IOWA_HEADS_SEEN = os.path.join(ROOT, "data", "aalt", "iowa_heads_seen.csv")
# Where a page prints two years, the year in force at one row's first line,
# read off the page PDF's word boxes and its crop (2026-11-21, second pass).
IOWA_ROWS_SEEN = os.path.join(ROOT, "data", "aalt", "iowa_rows_seen.csv")
IOWA_LEDGER = os.path.join(ROOT, "data", "aalt", "iowa_heads_redated.csv")
IOWA_PROPOSER = "etl.regnalturnover --iowa"
IOWA_WITHDRAWN = ("no longer proposed: the entry's own page, read on its PDF,"
                  " no longer gives it this date")
IOWA_PREFIX = "patent/ia_iowa_"
# Every dated Iowa row outside its book's printed years on the served corpus
# of 2026-11-19, all 109 read on their scans that day
# (docs/review/2026-11-19-the-iowa-rows-before-their-book.md), and the 500
# dated rows the three range heads (`46-47 HENRY III.` of CPR 1258-66,
# `12-14 EDWARD III.` of CPR 1338-40, `26-27 HENRY III.` of CPR 1232-47)
# would re-date by the head and the margin years their text layer reads,
# measured with this pass's own placement on 2026-11-21; with every one of
# their 108 pages read on its PDF the pass re-dates 502, two pages of CPR
# 1258-66 printing a year the text layer lost
# (docs/review/2026-11-21-the-iowa-range-rows.md). With six more read on
# their PDFs on 2026-11-23, two enrolled on the roll of the year before
# theirs and four the text placed on no one page
# (docs/review/2026-11-23-the-iowa-range-leftovers.md), 615.
MAX_IOWA = 615


class TooManyIowa(RuntimeError):
    """More dated Iowa rows would be re-dated than the class measured."""


class IowaHeadsUnreadable(RuntimeError):
    """`iowa_heads_seen.csv` is missing or holds no page."""


_IOWA_UNSEEN = ("its page has not been read on its PDF (iowa_heads_seen.csv"
                " holds no confirmed row for it)")
_IOWA_TWO = ("its page prints two years, read on its PDF, and the entry's"
             " place between them has not been read (iowa_rows_seen.csv"
             " holds no confirmed row for it on that page naming one of"
             " them)")
_IOWA_ROW_DISAGREES = ("its page prints one year, read on its PDF, and"
                       " iowa_rows_seen.csv reads the entry's own line at"
                       " another year, or on another page")
_IOWA_SPANS_YEARS = ("its own text holds the year its page prints after the"
                     " one in force at its first line, so the row runs on"
                     " past the year mark and holds acts of both years: no"
                     " one year is its own")
_IOWA_NO_HEAD = ("the head in force on its page prints no regnal number, read"
                 " on its PDF")
_IOWA_NOT_TEXTS = ("the entry carries another regnal number than the one the"
                   " text layer read in the head in force on its page, so"
                   " that head did not date it")
_IOWA_MOVED = ("the entry no longer carries the date its own regnal number"
               " gives its day")
_IOWA_AGREES = "its page prints the year the entry already carries"
_IOWA_NO_MEET = ("no number the head prints on the scan (nor, for a single"
                 " number and a day of its accession month, the one before"
                 " it before its anniversary or the one after it on and"
                 " after) gives the entry's day the year its page prints")
_IOWA_NO_DAY = "the number gives this day no date the calendar holds"
_IOWA_NEXT_UNREAD = ("only the number after its head's gives its day the year"
                     " its page prints, and the day beside its line has not"
                     " been read on the scan (iowa_rows_seen.csv): a printed"
                     " 3 read as 8 (`Oct. 23.` as `Oct. 28.`) would carry it"
                     " across the anniversary")
_IOWA_PREV_UNREAD = ("only the number before its head's gives its day the"
                     " year its page prints, and the day beside its line has"
                     " not been read on the scan (iowa_rows_seen.csv): a"
                     " printed 8 read as 3 (`Jan. 28.` as `Jan. 23.`) would"
                     " carry it back across the anniversary")
_IOWA_NOT_PLACED = ("the line its opening begins on opens with its own margin"
                    " day on no page of the volume's text, or on more than"
                    " one: it carries no date of its own, or its page is not"
                    " known")
_IOWA_NOT_LONGEST = ("the page whose line opens with the entry's own day is"
                     " not where its reading runs on longest")
_IOWA_HELD = ("held by name (iowa_day_held.csv): its page, read on the scan,"
              " prints another margin day beside the act than the one it"
              " carries")


def read_iowa_heads(path: str | None = None) -> dict:
    """{(volume_code, text page): (status, head, the text's number, years)},
    from `iowa_heads_seen.csv`.

    One row a PAGE of an Iowa volume: `head` is the regnal number, or the
    range `12-14`, that the running head in force over it prints, read on a
    crop of the page PDF (`head_page` names the page printing it: a verso
    prints no regnal head, and a head that prints no number leaves the last
    number in force); `text_reads` the number the text layer, and so the
    reader, took from that head; `years` every margin year in force on the
    page, in order: the one carried from the page before, then each it
    prints (`1339 1340` for a page turning the year at `Jan. 20.`). A page
    of one year is one whose year heads its margin, or is carried unchanged
    from the page before, so that it governs every act on it. A row naming no `pdf` counts as unread, and a missing file as
    no row, so a corpus checked anywhere else re-dates nothing by it."""
    path = path or IOWA_HEADS_SEEN
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            status = ((r.get("status") or "").strip()
                      if (r.get("pdf") or "").strip() else "")
            years = (r.get("years") or "").split()
            if not all(y.isdigit() and len(y) == 4 for y in years):
                status, years = "rejected", []  # a year not read is no witness
            reads = (r.get("text_reads") or "").strip()
            out[(r["volume_code"].strip(), int(r["page"]))] = (
                status, (r.get("head") or "").strip(),
                int(reads) if reads.isdigit() else None,
                tuple(int(y) for y in years))
    return out


def read_iowa_rows(path: str | None = None) -> dict:
    """{slug: (status, volume_code, text page, year)}, from
    `iowa_rows_seen.csv`.

    One row an ENTRY on a page printing two years: the margin day printed
    beside its first line (`day`) and that line's place on the page PDF
    (`line_y`, pdftotext's word box), the margin years the page prints with
    theirs (`year_marks`, `1339.@199.9 1340.@324.4`), and `year`, the one
    in force at the line: the last printed at or above it. Read off the
    word boxes and looked at on a crop. A row naming no `pdf`, or whose
    year is not four digits, counts as unread, and a missing file as no
    row, so a corpus checked anywhere else re-dates nothing by it.

    A row whose `year` is not the year its own `year_marks` give at its
    `line_y` (`_marked_year`: the last mark printed at or above the line,
    none where no mark stands there, the line was not read or a mark is not
    four digits and a place) counts as rejected, as the day pass refuses it
    (`_DAY_YEAR_NOT_MARKED`): on a page printing two years a year mistyped
    in the ledger would otherwise date the row, here and in every
    `etl.regnalmisread` Iowa dating that reads this function. Only a
    confirmed row is asked: a row naming no `pdf` stays unread, and a
    proposed one proposed. A row whose line stands above its page's first
    mark (its year carried from the page before) cannot be confirmed, as in
    the day pass. 0 of the 298 confirmed readings of 2026-11-28 disagree,
    nor any of the 20 read that evening."""
    path = path or IOWA_ROWS_SEEN
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            year = (r.get("year") or "").strip()
            status = ((r.get("status") or "").strip()
                      if (r.get("pdf") or "").strip() else "")
            if not (year.isdigit() and len(year) == 4):
                status, year = "rejected", "0"  # a year not read is no witness
            elif status == "confirmed" and _marked_year(
                    r.get("year_marks"), _float(r.get("line_y"))) != int(year):
                status = "rejected"  # a year its own marks do not give
            slug = (r.get("slug") or "").strip()
            row = (status, (r.get("volume_code") or "").strip(),
                   int(r["page"]) if (r.get("page") or "").strip().isdigit()
                   else None, int(year))
            if slug in out and out[slug] != row:
                row = ("rejected",) + row[1:]  # read twice, two ways
            out[slug] = row
    return out


def _row_year(e: dict, code: str, page: int, years: tuple,
              rows_seen: dict) -> int | None:
    """The year iowa_rows_seen.csv reads at this entry's own line on THIS
    page, where it holds a confirmed row for it naming one of the years the
    page prints, else None."""
    status, r_code, r_page, year = rows_seen.get(e["slug"],
                                                 ("", None, None, None))
    if status != "confirmed" or (r_code, r_page) != (code, page):
        return None
    return year if year in years else None


def read_iowa_row_days(path: str | None = None) -> dict:
    """{slug: (month, day)}: the margin day `iowa_rows_seen.csv` reads beside
    each entry's first line, as `parse_djvu.margin_month_day` reads a stored
    margin, for its confirmed rows naming a `pdf`. A slug read twice with two
    days gives none, and a missing file none at all."""
    from etl.aalt.parse_djvu import margin_month_day
    path = path or IOWA_ROWS_SEEN
    if not os.path.exists(path):
        return {}
    out: dict = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if ((r.get("status") or "").strip() != "confirmed"
                    or not (r.get("pdf") or "").strip()):
                continue
            slug = (r.get("slug") or "").strip()
            day = margin_month_day(r.get("day"))
            out[slug] = None if slug in out and out[slug] != day else day
    return {k: v for k, v in out.items() if v is not None}


def _placed_by_reading(e: dict, code: str, rows_seen: dict, days: dict,
                       seen: dict) -> int | None:
    """The page `iowa_rows_seen.csv` reads this entry on, for an entry the
    text places on no one page (`_iowa_place`), or None.

    Two mandates of CPR 1338-40 open with the same eleven words (`Mandate to
    Oliver de Ingham, seneschal of Gascony, to make enquiry`, pp. 381 and
    382), so the text finds each opening on both pages; a line opening with
    a speck (`* Sept. 7.`, p.393) or beside a margin that prints a feast
    (`Saturday after the Purification`, CPR 1258-66 p.199) does not open
    with the day. Each was read on its PDF's word boxes and on a crop,
    beside its own day (2026-11-23). It is placed only where that reading is
    confirmed, names a page of this volume read on its PDF (confirmed in
    `iowa_heads_seen.csv`) at one of the years the page prints, and reads
    beside its first line the day the entry carries: a reading of another
    day is another act's."""
    from etl.aalt.parse_djvu import margin_month_day
    status, r_code, r_page, year = rows_seen.get(e["slug"],
                                                 ("", None, None, None))
    if status != "confirmed" or r_code != code or r_page is None:
        return None
    p_status, _, _, years = seen.get((code, r_page), ("", "", None, ()))
    if p_status != "confirmed" or year not in years:
        return None
    own = margin_month_day(e["raw_date_text"])
    if own is None or days.get(e["slug"]) != own:
        return None
    return r_page


def _from_anniversary(reign: str, regnal: int, month: int, day: int) -> bool:
    """Is this day in `regnal`'s accession month, on or after its
    anniversary: the first days of that regnal year, which the roll of the
    year before can still hold (`reader._in_turnover`'s mirror). False where
    the reign gives that year no start."""
    start = reigns.regnal_start(reign, regnal)
    return bool(start) and month == start[1] and day >= start[2]


def _head_numbers(head: str, reign: str, month: int, day: int) -> list[int]:
    """The regnal numbers a head read on its scan lets an act under it on
    this day be dated by: every number of a printed range (`12-14`); for a
    single number n, n, and n - 1 only where the day falls in the days of
    n's accession month before its anniversary (`reader._in_turnover`), the
    days that belong to the year then ending: an act dated just before its
    roll's year began, whose year the editors print (`14 EDWARD III.` over
    `1340.` beside `Jan 23.`, 14 Edward III beginning 25 January); and n + 1
    only where the day falls in n + 1's accession month on or after its
    anniversary (`_from_anniversary`), the first days of the year then
    beginning, still enrolled on n's roll (`49 HENRY III.` over `1265.`
    beside `Oct. 28.`, 50 Henry III beginning 28 October 1265; `45 HENRY
    III.` over `1261.` beside `Oct. 30.`, under the editors' heading
    `JUSTICES OF THE FORTY-SIXTH YEAR.`, read on their PDFs 2026-11-23).
    Empty where no number is printed. Each number gives a day a different
    year, so at most one meets a page's. A number lent either side rests on
    the day's digits alone, so `_iowa_cells` writes it only for a day read
    on the scan (`_IOWA_NEXT_UNREAD`, `_IOWA_PREV_UNREAD`)."""
    a, dash, b = head.partition("-")
    if not a.isdigit():
        return []
    if not dash:
        n = int(a)
        return (([n - 1] if n > 1 and reader._in_turnover(reign, n, month, day)
                 else []) + [n]
                + ([n + 1] if _from_anniversary(reign, n + 1, month, day)
                   else []))
    if not (b.isdigit() and int(a) < int(b)):
        return []
    return list(range(int(a), int(b) + 1))


def _iowa_place(rows: list[dict], text: str, reading: dict) -> dict:
    """{entry id: (its text page, None, the pages its opening stands on) or
    (None, why not, those pages)}.

    An entry is placed on the ONE page of the volume's text where the line
    its opening letters begin on opens with its own margin day
    (`regnalmisread._day_line_re`), and where its reading runs on longest
    (`regnalmisread.iowa_day_witness`'s rule, asked of dated rows). So an
    entry the reader gave the date above it, which prints no day of its
    own, is not placed, and neither is one whose reading opens with a
    margin date the reader did not take."""
    import bisect
    import re
    from etl import regnalmisread as rm
    pages, starts, stream = rm._iowa_pages(text)
    lines: dict = {}
    out = {}
    for e in rows:
        mine = reading.get(e["id"]) or ""
        key = rm._letters(mine)[:rm._OPENING]
        at = ([m.start() for m in re.finditer(re.escape(key), stream)]
              if len(key) >= rm._OPENING_MIN else [])
        hits = frozenset(bisect.bisect_right(starts, a) for a in at)
        if rm._OPENS_WITH_A_DATE_RE.match(mine):
            out[e["id"]] = (None, rm._IOWA_OPENS_DATED, hits)
            continue
        own = rm._day_line_re(e["raw_date_text"])
        if not at or own is None:
            out[e["id"]] = (None, _IOWA_NOT_PLACED, hits)
            continue
        whole = rm._letters(mine)
        runs = {a: len(os.path.commonprefix(
            [whole, stream[a:a + len(whole)]])) for a in at}
        longest = max(runs.values(), default=0)
        on, longest_on = set(), set()
        for a in at:
            n = bisect.bisect_right(starts, a) - 1
            if n not in lines:
                page_lines, offs, o = pages[n].split("\n"), [], 0
                for line in page_lines:
                    offs.append(o)
                    o += len(rm._letters(line))
                lines[n] = (page_lines, offs)
            page_lines, offs = lines[n]
            line = page_lines[bisect.bisect_right(offs, a - starts[n]) - 1]
            if own.match(line):
                on.add(n)
                if runs[a] == longest:
                    longest_on.add(n)
        if len(on) != 1:
            out[e["id"]] = (None, _IOWA_NOT_PLACED, hits)
        elif on != longest_on:
            out[e["id"]] = (None, _IOWA_NOT_LONGEST, hits)
        else:
            out[e["id"]] = (on.pop() + 1, None, hits)
    return out


def iowa_proposals(conn: sqlite3.Connection, got: dict | None, text_for,
                   seen: dict | None = None, held: frozenset | None = None,
                   rows_seen: dict | None = None, days: dict | None = None,
                   marks: dict | None = None
                   ) -> tuple[list[dict], dict]:
    """-> (the cells `apply_iowa` would write, {why not: [slugs]}).

    The Iowa reader dated an act by the regnal number its text layer read in
    the running head in force, and on twenty pages of CPR 1258-66, 1334-38
    and 1338-40 the text read another number than the head prints: `14` for
    a broken `44 HENRY III.`, `40` for `49`, `3` for `8`, `1 2` for `12`, a
    speck at the page's edge as `7` over a head printing no number, and the
    range `12—14 EDWARD III.` by its second number. So 109 acts were dated
    outside their book's printed years, by up to thirty years (read on the
    scans on 2026-11-19, `docs/review/2026-11-19-the-iowa-rows-before-their-
    book.md`). This pass re-dates them as the Tesseract passes re-date
    theirs (`--range`, `regnalmisread --heads`): two printed witnesses,
    each read on a crop of the page PDF (`iowa_heads_seen.csv`), must meet
    in one regnal year. An entry is taken where:

      * it is placed on ONE page of its volume's text by its own margin day
        (`_iowa_place`), and that page was read on its PDF, `confirmed`;
      * the page prints ONE margin year, and not the one the entry carries;
        or two, and the year in force at the entry's own first line, read
        off the page PDF's word boxes and its crop (`iowa_rows_seen.csv`),
        is one of them and not the one the entry carries;
      * the entry carries the number the text layer read in the head in
        force, and still the date that number gives its day;
      * exactly one number the head prints on the scan (`_head_numbers`)
        gives its day the page's year, and where that number is one a
        single head lends (the one before or after it, beside an
        anniversary), `iowa_rows_seen.csv` reads the day the entry carries
        beside its line on the scan.

    The date, the year and the regnal number move; the day, the month, the
    king and the confidence do not. An entry `held` by name
    (`iowa_day_held.csv`: its page prints another day beside it) is
    refused. An entry the text places on no one page is placed where
    `iowa_rows_seen.csv` reads it beside its own day (`_placed_by_reading`;
    `days`, default `read_iowa_row_days`, and none where `rows_seen` is
    given without them). An entry `etl.sequence --only` marked uncertain
    against exactly the date this pass moves has the mark lifted in this
    pass's own ledger (`_lifts_mark`; `marks`, default `marks_held`).
    `text_for(volume_code)` is the volume's Iowa text, or None
    where this machine has none, which leaves its rows unread and keeps
    their ledger rows. `got` is unused."""
    from etl import refile, regnalmisread
    from etl.regnalfromdate import stated_regnal_sql
    seen = read_iowa_heads() if seen is None else seen
    if not seen:
        # Read as "no page", a --write-ledger after a --revert would
        # withdraw every proposed row under a false note.
        raise IowaHeadsUnreadable(
            f"no page read on its PDF at {IOWA_HEADS_SEEN}: nothing can be"
            " judged, and nothing is written or withdrawn")
    held = (regnalmisread.read_iowa_day_held() if held is None else held)
    if days is None:
        days = read_iowa_row_days() if rows_seen is None else {}
    rows_seen = read_iowa_rows() if rows_seen is None else rows_seen
    marks = marks_held(conn) if marks is None else marks
    left: dict = collections.defaultdict(list)
    cells = []
    conn.row_factory = sqlite3.Row
    for code in sorted({c for c, _ in seen}):
        if not code.startswith(IOWA_PREFIX):
            continue
        rows = [dict(e) for e in conn.execute(
            f"SELECT e.id, e.slug, e.raw_date_text, e.entry_date, e.year,"
            f" {stated_regnal_sql(conn)} AS regnal_year,"
            f" m.short_code AS reign, vm.short_code AS vol_reign,"
            f" e.entry_text"
            f" FROM entries e JOIN volumes v ON v.id = e.volume_id"
            f" LEFT JOIN monarchs m ON m.id = e.monarch_id"
            f" LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            f" WHERE v.volume_code = ? AND e.entry_date IS NOT NULL"
            f" AND length(e.entry_date) = 10 AND e.regnal_year IS NOT NULL"
            f" ORDER BY e.id", (code,))]
        text = text_for(code)
        if text is None:
            left[regnalmisread._IOWA_NO_TEXT].extend(e["slug"] for e in rows)
            continue
        placed = _iowa_place(rows, text, regnalmisread._readings(
            conn, [e["id"] for e in rows]))
        on_seen = [placed[e["id"]][0] is not None
                   and (code, placed[e["id"]][0]) in seen for e in rows]
        for i, e in enumerate(rows):
            page, why, hits = placed[e["id"]]
            if page is None:
                page = _placed_by_reading(e, code, rows_seen or {}, days,
                                          seen)
            if page is None:
                # Only a row whose opening stands on a page read on its PDF,
                # or a fragment too short to find whose neighbour in entry
                # order is placed on one, is this pass's to name; the rest
                # of the volume is not asked. So the rows that print no day
                # of their own beside their first line, the fragments
                # (`Od. •`, `—c0wtf.`) and the one opening with the day the
                # reader did not take are refused by name.
                if (any((code, h) in seen for h in hits)
                        or (not hits and any(on_seen[j] for j in (i - 1, i + 1)
                                             if 0 <= j < len(rows)))):
                    left[why].append(e["slug"])
                continue
            status, head, reads, years = seen.get((code, page),
                                                  ("", "", None, ()))
            if status != "confirmed":
                if (code, page) in seen:
                    left[_IOWA_UNSEEN].append(e["slug"])
                continue
            cells.extend(_iowa_cells(e, code, page, head, reads, years,
                                     left, held, rows_seen or {}, marks,
                                     days))
    n = len({c["slug"] for c in cells})
    if n > MAX_IOWA:
        raise TooManyIowa(
            f"{n} dated Iowa rows would be re-dated by a page read on its"
            f" PDF, and the ceiling is {MAX_IOWA}, the rows outside their"
            " book's printed years on the served corpus of 2026-11-19, all"
            " read on their scans. Exceeding it means the seen ledger, the"
            " page reader or reign_year_exact has changed meaning;"
            " re-measure it and move MAX_IOWA deliberately rather than"
            " re-dating the difference in silence.")
    return cells, left


def _iowa_cells(e: dict, code: str, page: int, head: str, reads,
                years: tuple, left: dict, held: frozenset,
                rows_seen: dict | None = None,
                marks: dict | None = None,
                days: dict | None = None) -> list[dict]:
    """The cell-ledger rows of one placed entry, or none and its reason in
    `left`.

    On a page printing two years, the year is the one `iowa_rows_seen.csv`
    reads at the entry's own first line (`_row_year`): a page turns its
    year where the editors print the new one, so the acts above the mark
    are the old year's and those below the new's (`1339.` at the head of
    CPR 1338-40 p.406, `1340.` over `Jan. 20. Ghent.`)."""
    from etl import refile
    if e["slug"] in held:
        left[_IOWA_HELD].append(e["slug"])
        return []
    reign = e["reign"] or e["vol_reign"]
    y, mo, d = (int(x) for x in e["entry_date"].split("-"))
    if not years:
        left[_IOWA_UNSEEN].append(e["slug"])
        return []
    rows_seen = rows_seen or {}
    at = _row_year(e, code, page, years, rows_seen)
    if len(years) > 1 and at is None:
        left[_IOWA_TWO].append(e["slug"])
        return []
    if len(years) > 1 and any(
            re.search(rf"(?<!\d){other}\.(?!\d)", e.get("entry_text") or "")
            for other in years if other != at):
        # The reader joined acts printed below the next year mark to this
        # row (CPR 1258-66 p.473: `Oct. 26.` under `1265.`, then four acts
        # of 1264 with a dash for their day): its first line's year is not
        # theirs.
        left[_IOWA_SPANS_YEARS].append(e["slug"])
        return []
    if len(years) == 1 and e["slug"] in rows_seen:
        # A row read at its line on a page of one year must be read on this
        # page, and at the year it prints.
        status, r_code, r_page, r_year = rows_seen[e["slug"]]
        if status == "confirmed" and ((r_code, r_page) != (code, page)
                                      or r_year != years[0]):
            left[_IOWA_ROW_DISAGREES].append(e["slug"])
            return []
    page_year = at if len(years) > 1 else years[0]
    if page_year == e["year"] and y == e["year"]:
        left[_IOWA_AGREES].append(e["slug"])
        return []
    if reads is None or e["regnal_year"] != reads:
        left[_IOWA_NOT_TEXTS].append(e["slug"])
        return []
    if reigns.reign_year_exact(reign, reads, mo, d) != e["year"] or y != e["year"]:
        left[_IOWA_MOVED].append(e["slug"])
        return []
    numbers = _head_numbers(head, reign, mo, d)
    if not numbers:
        left[_IOWA_NO_HEAD].append(e["slug"])
        return []
    meet = [r for r in numbers
            if reigns.reign_year_exact(reign, r, mo, d) == page_year]
    if len(meet) != 1:
        left[_IOWA_NO_MEET].append(e["slug"])
        return []
    if head.isdigit() and meet[0] != int(head) \
            and (days or {}).get(e["slug"]) != (mo, d):
        # A number a single head does not print is lent only beside an
        # anniversary, the one after on and after it, the one before before
        # it, where a day misread by one glyph changes the regnal year: it
        # is written only for a day read beside the act on the scan (the
        # review of 2026-11-23 for the number after; 2026-11-27 for the
        # number before, whose two rows were read right).
        left[_IOWA_NEXT_UNREAD if meet[0] > int(head)
             else _IOWA_PREV_UNREAD].append(e["slug"])
        return []
    iso = real_date(page_year, mo, d)
    if iso is None:
        left[_IOWA_NO_DAY].append(e["slug"])
        return []
    margin = (f"the page prints {page_year}. in its margin and no other"
              f" year" if len(years) == 1 else
              f"the page prints {' then '.join(f'{x}.' for x in years)} in"
              f" its margin, and the entry's own first line stands under"
              f" {page_year}., read off the page PDF's word boxes and its"
              f" crop (iowa_rows_seen.csv)")
    why = (f"page {page} of {code} is under a head printing {head} {reign},"
           f" read on its PDF (iowa_heads_seen.csv), where the text layer"
           f" read {reads}; {margin}; regnal {meet[0]} gives {iso[5:]} the"
           f" year {page_year}.")
    moves = [("entry_date", e["entry_date"], iso),
             ("year", e["year"], page_year),
             ("regnal_year", e["regnal_year"], meet[0])]
    cells = [dict(refile._row("entries", e["id"], e["slug"], col, old, new,
                              why), proposed_by=IOWA_PROPOSER)
             for col, old, new in moves if old != new]
    return cells + _lifts_mark(e, (marks or {}).get(e["slug"]), cells,
                               proposer=IOWA_PROPOSER)


def apply_iowa(conn: sqlite3.Connection, cells: list[dict],
               path: str | None = None, write: bool = True,
               unread: set | None = None) -> int:
    """Write the re-dated cells, every original on disk first. -> cells
    written. `apply_range`'s contract, with its own ledger."""
    from etl import refile
    path = path or IOWA_LEDGER
    keep = ({r["slug"] for r in refile.read_day_ledger(path)}
            if unread is None else set(unread))
    return refile.write_cells(conn, cells, path,
                              decided_by=IOWA_PROPOSER,
                              withdrawn=IOWA_WITHDRAWN,
                              undo="--iowa --revert", write=write,
                              keep=frozenset(keep), owner=IOWA_PROPOSER)


def iowa_unread_of(left: dict) -> set:
    """The rows left because no text of their volume is on this machine."""
    from etl import regnalmisread
    return set(left.get(regnalmisread._IOWA_NO_TEXT, ()))


def revert_iowa(conn: sqlite3.Connection,
                path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original the Iowa pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or IOWA_LEDGER,
                               owner=IOWA_PROPOSER)


def iowa_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the Iowa ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or IOWA_LEDGER)


# The dated Iowa rows carrying the act above's day (`--iowa-day`,
# 2026-11-28). The Iowa reader gives an act whose margin date it did not
# take the last date it did take above it: the text layer lost `[Aug. 7.`
# (CPR 1258-66 p.187), or read `Dec, 8.` and `March 13,`, which the reader's
# date pattern refuses, or the margin prints a feast. Five such acts were read
# on 150 dpi crops of their page PDFs on 2026-11-27, all canonical, and four
# of them carry a wrong year too, on range pages where the year pass above
# cannot place them (docs/review/2026-11-27-the-iowa-day-above.md). No rule
# over the text can give the day (the text lost it, or the reader refused
# it), so a reading of the act's own line, recorded in IOWA_ROWS_SEEN, is
# the only witness.
IOWA_DAY_LEDGER = os.path.join(ROOT, "data", "aalt", "iowa_own_days.csv")
IOWA_DAY_PROPOSER = "etl.regnalturnover --iowa-day"
IOWA_DAY_WITHDRAWN = ("no longer proposed: the reading of the act's own line"
                      " no longer gives it this date")
# The 39 dated Iowa rows whose reading opens with a day the reader refused
# (32 a month and a day, 7 a feast), four of the five among them, and
# `h3v5-00881`, whose day the text layer lost: counted over all 58,110 Iowa
# rows on 2026-11-27.
MAX_IOWA_DAY = 40


class TooManyIowaDays(RuntimeError):
    """More Iowa rows would be given their own day than the class measured."""


_DAY_NOT_DATED = "the reading names no dated row of its volume by this slug"
_DAY_UNREAD = "the reading's day is no month and day"
_DAY_AGREES = "the day read beside its first line is the day it carries"
_DAY_COUNTED = ("its regnal year was counted from its date or from the rows"
                " either side, not read: a number the head prints would be"
                " written over a mark this pass does not clear")
_DAY_NOT_ABOVE = ("the reading does not record the day the row carries as"
                  " printed above the act's first line, on its page or the"
                  " page before, so that day is not shown to be another"
                  " act's")
_DAY_YEAR_NOT_MARKED = ("the reading's year is not the last of its own year marks"
                        " printed at or above the act's first line (its"
                        " `year_marks` at `line_y`), or no mark stands there,"
                        " the line was not read, or a mark is not four digits"
                        " and a place: on a two-year page a mistyped year"
                        " would be taken")
_DAY_YEAR_NOT_PRINTED = ("the reading's year is not a year its page prints,"
                         " read on its PDF (iowa_heads_seen.csv)")
_DAY_NO_MEET = ("no number the head prints on the scan, or more than one,"
                " gives the day read beside the act the year read at its"
                " line")


def _float(text) -> float | None:
    try:
        return float((text or "").strip())
    except ValueError:
        return None


def _printed_above(text) -> tuple | None:
    """(month, day, page, y) of `Aug. 3.@187:753.7`: where the day a row
    carries is printed, read off the page PDF's word boxes; else None."""
    from etl.aalt.parse_djvu import margin_month_day
    day, at, where = (text or "").strip().rpartition("@")
    page, colon, y = where.partition(":")
    md = margin_month_day(day) if at else None
    if md is None or not page.isdigit() or not colon or _float(y) is None:
        return None
    return md + (int(page), _float(y))


def _marked_year(year_marks, line_y) -> int | None:
    """The year of the last mark in `year_marks` (`1261.@196.6 1262.@900.0`,
    each a margin year and its place on the page PDF) printed at or above
    `line_y`, the act's first line: the year in force there. None where no
    mark stands at or above the line (the year then comes from the page
    before, which a reading does not record), where the line was not read,
    or where any mark cannot be read as four digits and a place."""
    if line_y is None:
        return None
    marks = []
    for tok in (year_marks or "").split():
        text, at, y = tok.rpartition("@")
        digits = re.findall(r"\d+", text)
        if not at or [len(d) for d in digits] != [4] or _float(y) is None:
            return None
        marks.append((_float(y), int(digits[0])))
    above = [year for y, year in sorted(marks) if y <= line_y]
    return above[-1] if above else None


def read_iowa_day_readings(path: str | None = None) -> dict:
    """{slug: reading}, from `iowa_rows_seen.csv`, for every `confirmed` row
    naming a `pdf`, a page and a four-digit `year`: `code`, `page`, `day` (the
    (month, day) `parse_djvu.margin_month_day` reads in its `day`, or None;
    for a feast, the day it gives under the Julian computus), `year` (the
    one in force at the act's first line), `line_y` (that line's place on
    the page PDF), `marked` (`_marked_year`: the year its own `year_marks`
    give at `line_y`, which must be `year`), `above` (`_printed_above` of
    where the day the row
    carries is printed, its page the volume's TEXT page as `page` is, or
    None) and `printed` (the margin's words as the
    page prints them, its `printed`, else its `day`). A slug read twice, two
    ways, gives no reading, and a missing file none at all."""
    from etl.aalt.parse_djvu import margin_month_day
    path = path or IOWA_ROWS_SEEN
    if not os.path.exists(path):
        return {}
    out: dict = {}
    twice: set = set()
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            year = (r.get("year") or "").strip()
            page = (r.get("page") or "").strip()
            if ((r.get("status") or "").strip() != "confirmed"
                    or not (r.get("pdf") or "").strip()
                    or not (year.isdigit() and len(year) == 4)
                    or not page.isdigit()):
                continue
            slug = (r.get("slug") or "").strip()
            line_y = _float(r.get("line_y"))
            row = dict(code=(r.get("volume_code") or "").strip(),
                       page=int(page), day=margin_month_day(r.get("day")),
                       year=int(year), line_y=line_y,
                       marked=_marked_year(r.get("year_marks"), line_y),
                       above=_printed_above(r.get("above")),
                       printed=((r.get("printed") or "").strip()
                                or (r.get("day") or "").strip()))
            if slug in out and out[slug] != row:
                twice.add(slug)
            out[slug] = row
    return {k: v for k, v in out.items() if k not in twice}


def iowa_day_proposals(conn: sqlite3.Connection, got: dict | None = None,
                       text_for=None, seen: dict | None = None,
                       held: frozenset | None = None,
                       readings: dict | None = None,
                       marks: dict | None = None
                       ) -> tuple[list[dict], dict]:
    """-> (the cells `apply_iowa_day` would write, {why not: [slugs]}).

    A dated Iowa row is given the day printed beside its act's first line,
    and the year and regnal year that day takes, where:

      * a confirmed reading of its own line (`iowa_rows_seen.csv`, read off
        the page PDF's word boxes and looked at on a crop) gives a day, and
        not the day the row carries (a feast is written as the day the
        Julian computus gives it, its words as the margin);
      * the reading records the day the row carries as printed above the
        act's first line, on its page (above `line_y`) or the page before:
        the fault's signature, the act above's day;
      * its page is read on its PDF (`iowa_heads_seen.csv`, `confirmed`) and
        prints the reading's year;
      * the day exists that year, and exactly one number the head prints
        (`_head_numbers`) gives it that year;
      * its regnal year is the record's own, not one counted from its date;
      * no hold names it (`iowa_day_held.csv`).

    `raw_date_text`, `entry_date`, `month`, `year` and `regnal_year` move,
    each only where it changes; the king and the confidence do not, but a
    mark `etl.sequence --only` wrote against exactly the date moved is
    lifted in this pass's own ledger (`_lifts_mark`; `marks`, default
    `marks_held`). It reads no page and no text: `got` and `text_for` are
    unused."""
    from etl import regnalmisread
    from etl.regnalfromdate import stated_regnal_sql
    seen = read_iowa_heads() if seen is None else seen
    if not seen:
        raise IowaHeadsUnreadable(
            f"no page read on its PDF at {IOWA_HEADS_SEEN}: nothing can be"
            " judged, and nothing is written or withdrawn")
    held = regnalmisread.read_iowa_day_held() if held is None else held
    readings = read_iowa_day_readings() if readings is None else readings
    marks = marks_held(conn) if marks is None else marks
    left: dict = collections.defaultdict(list)
    cells = []
    conn.row_factory = sqlite3.Row
    for slug in sorted(readings):
        r = readings[slug]
        e = conn.execute(
            f"SELECT e.id, e.slug, e.raw_date_text, e.entry_date, e.month,"
            f" e.year, e.regnal_year, {stated_regnal_sql(conn)} AS stated,"
            f" m.short_code AS reign, vm.short_code AS vol_reign"
            f" FROM entries e JOIN volumes v ON v.id = e.volume_id"
            f" LEFT JOIN monarchs m ON m.id = e.monarch_id"
            f" LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            f" WHERE e.slug = ? AND v.volume_code = ?"
            f" AND length(e.entry_date) = 10", (slug, r["code"])).fetchone()
        if e is None:
            left[_DAY_NOT_DATED].append(slug)
            continue
        cells.extend(_iowa_day_cells(dict(e), r, seen, held, left, marks))
    n = len({c["slug"] for c in cells})
    if n > MAX_IOWA_DAY:
        raise TooManyIowaDays(
            f"{n} dated Iowa rows would be given the day printed beside them,"
            f" and the ceiling is {MAX_IOWA_DAY}, the rows opening with a day"
            " the reader refused and the one whose day the text layer lost,"
            " counted on 2026-11-27. Exceeding it means the reading ledger or"
            " this pass has changed meaning; re-measure it and move"
            " MAX_IOWA_DAY deliberately rather than re-dating the difference"
            " in silence.")
    return cells, left


def _iowa_day_cells(e: dict, r: dict, seen: dict, held: frozenset,
                    left: dict, marks: dict) -> list[dict]:
    """The cell-ledger rows of one read row, or none and its reason in
    `left`."""
    from etl import refile
    slug = e["slug"]
    if r["day"] is None:
        left[_DAY_UNREAD].append(slug)
        return []
    y, mo, d = (int(x) for x in e["entry_date"].split("-"))
    if r["day"] == (mo, d):
        left[_DAY_AGREES].append(slug)
        return []
    if slug in held:
        left[_IOWA_HELD].append(slug)
        return []
    above, page = r["above"], r["page"]
    if (above is None or above[:2] != (mo, d)
            or above[2] not in (page, page - 1)
            or (above[2] == page and not (r["line_y"] is not None
                                          and above[3] < r["line_y"]))):
        left[_DAY_NOT_ABOVE].append(slug)
        return []
    if e["regnal_year"] is not None and e["stated"] is None:
        left[_DAY_COUNTED].append(slug)
        return []
    status, head, _, years = seen.get((r["code"], page), ("", "", None, ()))
    if status != "confirmed":
        left[_IOWA_UNSEEN].append(slug)
        return []
    if r["marked"] != r["year"]:
        left[_DAY_YEAR_NOT_MARKED].append(slug)
        return []
    if r["year"] not in years:
        left[_DAY_YEAR_NOT_PRINTED].append(slug)
        return []
    rmo, rd = r["day"]
    iso = real_date(r["year"], rmo, rd)
    if iso is None:
        left[_IOWA_NO_DAY].append(slug)
        return []
    reign = e["reign"] or e["vol_reign"]
    numbers = _head_numbers(head, reign, rmo, rd)
    if not numbers:
        left[_IOWA_NO_HEAD].append(slug)
        return []
    meet = [n for n in numbers
            if reigns.reign_year_exact(reign, n, rmo, rd) == r["year"]]
    if len(meet) != 1:
        left[_DAY_NO_MEET].append(slug)
        return []
    why = (f"page {page} of {r['code']} prints {r['printed']!r} beside the"
           f" act's first line, read off the page PDF's word boxes and on a"
           f" crop (iowa_rows_seen.csv), under {r['year']}. and a head"
           f" printing {head} {reign} (iowa_heads_seen.csv); the row carried"
           f" {e['entry_date']}, the day printed above it on page {above[2]};"
           f" regnal {meet[0]} gives {iso[5:]} the year {r['year']}.")
    moves = [("raw_date_text", e["raw_date_text"], r["printed"]),
             ("entry_date", e["entry_date"], iso),
             ("month", e["month"], rmo),
             ("year", e["year"], r["year"]),
             ("regnal_year", e["regnal_year"], meet[0])]
    cells = [dict(refile._row("entries", e["id"], slug, col, old, new, why),
                  proposed_by=IOWA_DAY_PROPOSER)
             for col, old, new in moves if old != new]
    return cells + _lifts_mark(e, marks.get(slug), cells,
                               proposer=IOWA_DAY_PROPOSER)


def apply_iowa_day(conn: sqlite3.Connection, cells: list[dict],
                   path: str | None = None, write: bool = True,
                   unread: set | None = None) -> int:
    """Write the cells, every original on disk first. -> cells written.
    `apply_iowa`'s contract, with its own ledger. Nothing is ever unread:
    the witness is the reading on file, not a page on one machine."""
    from etl import refile
    return refile.write_cells(conn, cells, path or IOWA_DAY_LEDGER,
                              decided_by=IOWA_DAY_PROPOSER,
                              withdrawn=IOWA_DAY_WITHDRAWN,
                              undo="--iowa-day --revert", write=write,
                              keep=frozenset(unread or ()),
                              owner=IOWA_DAY_PROPOSER)


def revert_iowa_day(conn: sqlite3.Connection,
                    path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original the day pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or IOWA_DAY_LEDGER,
                               owner=IOWA_DAY_PROPOSER)


def iowa_day_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the day pass's ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or IOWA_DAY_LEDGER)


# ------------------------------------------------------------- --ascension
#
# THE INCIDENT (2026-12-14). John's regnal years ran from one Ascension Day to
# the next, so they are not 365 days long. 16 John, 8 May 1214 to 27 May 1215,
# holds each day from 8 to 27 May twice, and `reign_year_exact` answers with
# the first. The last membrane of that year's close roll is the fortnight the
# barons rose: 33 writs of 8 to 24 May 1215 in Rotuli Litterarum Clausarum I
# ("T. me ipso apud Novum Templum London', viij. die Maii", on a page headed
# A.D. 1215) stood in May 1214, when John was in Poitou, below writs of 6 May
# 1215; his charter of 9 May 1215 offering the barons arbitration stood in
# 1214 too. The page heads could not refuse it: their window there is 1214 to
# 1215. One more, RLC I -02678, is the same feast the other way round: 13 John
# carried past Ascension 1212 dated a writ of 15 May 1212 in 1211.
#
# THE WITNESS is the roll's own order: the nearest rows above and below, in
# the same roll and under the regnal year in question, that are dated by their
# own clause on a day that year holds once. Asked of every such row of John's
# as if its own year were in doubt, it named the year the row holds 9,692 times
# and another 3 times: -02678, which this pass moves; Rotuli Chartarum -01134,
# dated a year late by a misread number; and -01474, a charter its scan prints
# out of order (`docs/review/2026-12-14-a-john-day-that-falls-twice.md`,
# section 3).
#
# THE UNDATED (the same day). 377 acts of the Rotuli Chartarum stood undated,
# most for one letter: the text the corpus was read from has `Jui`, `Jut` or
# `Juh` where the roll prints `Julii`, and no rule can say July or June of it.
# 326 were read on their scans. A reading of an undated act has no stored date
# to contradict a slip of the eye, so the roll is asked for the year of every
# one of them, not only where a day falls twice. It says nothing of the month:
# July or June rests on the reading, checked against the rows either side and
# the king's other acts (`docs/review/2026-12-14-johns-undated-charters-read.md`,
# section 3).
ASCENSION_LEDGER = os.path.join(ROOT, "data", "aalt",
                                "john_ascension_dates.csv")
ASCENSION_PROPOSER = "etl.regnalturnover --ascension"
ASCENSION_WITHDRAWN = ("no longer proposed: the roll's order, the act's twin"
                       " or the reading of its scan no longer gives it this"
                       " date")
# John's acts whose day was read on the scan, because the text the corpus was
# read from misreads it into a date its regnal year never had.
JOHN_DAYS_SEEN = os.path.join(ROOT, "data", "aalt", "john_days_seen.csv")
_JOHN_DAYS_COLS = {"slug", "held", "leaf", "prints", "day", "month",
                   "regnal_year", "status"}
_JOHN = "john"
# A settled row vouches for a year from within a quarter of one.
ORDER_DAYS = 90
# A row this near the date an act holds keeps it there (`_stays`). Not
# ORDER_DAYS: the dorse of 16 John's roll opens in August 1214, 84 days from
# its writs of 24 May 1215 as they were dated.
STAY_DAYS = 45
# The weeks after Ascension in which a carried year may not have been
# restated yet: the only days a stale carry is asked about.
STALE_DAYS = 45
# The share of a fragment's writ, in runs of five letters, its twin must hold.
# The fifteen hold 0.37 to 0.84 and the next best row at most 0.38 of one
# (the same formula to another sheriff), so the best is taken, and the day
# must agree.
TWIN_SHARE = 0.35
TWIN_DAYS = 1
# 35 acts in the first of two years, 1 behind a stale carry, the 15 of RLC
# I's misfiled fragment and 5 charters read on their scans, then 301 undated
# charters read on theirs and -01365: the class as measured over the served
# corpus on 2026-12-14.
MAX_ASCENSION = 358

_ROLL_HEAD_RE = re.compile(r"\bROTULUS\b|\bFragmentum\s+Rotuli\b")
# "[Hoc Fragmentum erronice ad annum duodecimum ascribitur, portio esse
# exemplaris Rotuli anni sextidecimi evidenter apparet.]"
_FRAGMENT_NOTE_RE = re.compile(
    r"portio\s+esse\s+exemplaris\s+Rotuli\s+anni\s+(\w+)[^\]]{0,24}\]?", re.I)

_ASC_AGREES = ("the roll's order, its twin or its reading gives the year it"
               " holds")
_ASC_UNDECIDED = (f"its day falls in two years it could be of, and no settled"
                  f" row of its roll within {ORDER_DAYS} days says which")
_ASC_NOWHERE = ("its regnal year holds its day in no calendar year: the day,"
                " the month or the number is misread, for a reading of its"
                " scan (john_days_seen.csv)")
_ASC_NO_TWIN = ("it stands in a fragment the editors give to another year's"
                " roll, and no writ of that roll is its twin")
_ASC_SEEN_MOVED = ("it was read on its scan against a date this corpus no"
                   " longer holds")
_ASC_SEEN_AGREES = "it holds the date its scan prints"
_ASC_SEEN_NO_YEAR = ("the day and regnal year read on its scan meet in no one"
                     " year")
_ASC_SEEN_ALONE = ("it is undated and was read on its scan, and no settled row"
                   f" of its roll within {ORDER_DAYS} days stands by the year"
                   " read")


class TooManyAscension(RuntimeError):
    """More of John's acts would be dated or re-dated than the class holds."""


class JohnDaysUnreadable(RuntimeError):
    """`john_days_seen.csv` lacks a column, or a confirmed row a number."""


def read_john_days(path: str | None = None) -> dict:
    """{slug: {held, day, month, regnal, leaf, prints}} for every `confirmed`
    row of `john_days_seen.csv`, with `roll` true where its `number` column
    says the clause names no year and the regnal year is its roll's. A slug
    read twice, two ways, is no reading, and a missing file none at all."""
    path = path or JOHN_DAYS_SEEN
    if not os.path.exists(path):
        return {}
    out: dict = {}
    twice: set = set()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rd = csv.DictReader(fh)
        missing = _JOHN_DAYS_COLS - set(rd.fieldnames or ())
        if missing:
            raise JohnDaysUnreadable(
                f"{path} has no column {', '.join(sorted(missing))}: no"
                " reading can be told from no file, so nothing is judged")
        for i, r in enumerate(rd, start=2):
            if (r["status"] or "").strip() != "confirmed":
                continue
            try:
                row = dict(held=r["held"].strip(), leaf=r["leaf"].strip(),
                           prints=r["prints"].strip(), day=int(r["day"]),
                           month=int(r["month"]),
                           regnal=int(r["regnal_year"]),
                           roll=(r.get("number") or "").strip() == "roll")
            except (ValueError, AttributeError) as exc:
                raise JohnDaysUnreadable(f"{path} line {i}: {exc}") from exc
            slug = r["slug"].strip()
            if out.get(slug, row) != row:
                twice.add(slug)
            out[slug] = row
    return {k: v for k, v in out.items() if k not in twice}


def _apart(a: tuple, b: tuple) -> int:
    """Days from `a` to `b`, each (year, month, day), in the Julian count."""
    from etl import jdate
    return jdate.jdn(*b) - jdate.jdn(*a)


def _other_year(n: int, ymd: tuple) -> tuple | None:
    """(the other year, the regnal year it falls in) a day of John's dated
    `ymd` under `n` could be of, or None where `n` leaves no doubt.

    Either `n` holds the day twice, or the day stands in the first weeks of
    `n` and, a year later, in the first weeks of `n + 1`: a number carried
    past the Ascension that ended it dates those weeks a year early."""
    from etl import jdate
    y, month, day = ymd
    here = reigns.years_of_day(_JOHN, n, month, day)
    if len(here) == 2 and y in here:
        return sum(here) - y, n
    if here != [y] or not jdate.is_valid(y + 1, month, day):
        return None
    later = (y + 1, month, day)
    if (_apart(reigns.regnal_start(_JOHN, n), ymd) <= STALE_DAYS
            and 0 <= _apart(reigns.regnal_start(_JOHN, n + 1), later)
            <= STALE_DAYS
            and reigns.regnal_of_day(_JOHN, jdate.iso(*later)) == n + 1):
        return y + 1, n + 1
    return None


def _john_volumes(conn: sqlite3.Connection) -> list[list[dict]]:
    """The rows, in printed order, of every volume where one of John's acts
    holds a regnal year, each with the roll it stands in, the year its day
    could be of instead (`other`) and what it can vouch for (`stands`: the
    date and regnal year of a settled row, one dated by its own clause,
    `inferred`, on a day that year holds once; else None)."""
    from etl.regnalfromdate import FLAG, has_flag, stated_regnal_sql
    conn.row_factory = sqlite3.Row
    mark = f"e.{FLAG}" if has_flag(conn) else "NULL"
    vols = [r[0] for r in conn.execute(
        "SELECT DISTINCT e.volume_id FROM entries e"
        " JOIN monarchs m ON m.id = e.monarch_id"
        " WHERE m.short_code = ? AND e.regnal_year IS NOT NULL"
        " ORDER BY e.volume_id", (_JOHN,))]
    out = []
    for vid in vols:
        rows = [dict(r) for r in conn.execute(
            "SELECT e.id, e.slug, e.raw_date_text AS raw, e.entry_date AS iso,"
            " e.year, e.month, e.regnal_year AS held,"
            f" {stated_regnal_sql(conn)} AS n, {mark} AS mark,"
            " e.date_confidence AS conf, e.entry_text AS text,"
            " m.short_code AS reign FROM entries e"
            " LEFT JOIN monarchs m ON m.id = e.monarch_id"
            " WHERE e.volume_id = ? ORDER BY e.entry_order, e.id", (vid,))]
        roll = 0
        for r in rows:
            roll += bool(_ROLL_HEAD_RE.search(r["text"] or ""))
            r["roll"] = roll
            r["own"] = bool((r["raw"] or "").strip())
            r["ymd"] = (tuple(int(x) for x in r["iso"].split("-"))
                        if r["iso"] and len(r["iso"]) == 10 else None)
            johns = r["reign"] == _JOHN and r["ymd"]
            r["other"] = (_other_year(r["n"], r["ymd"])
                          if johns and r["n"] is not None else None)
            r["stands"] = ((r["ymd"], r["held"]) if (
                johns and r["own"] and r["conf"] == "inferred"
                and r["held"] is not None
                and reigns.years_of_day(_JOHN, r["held"], *r["ymd"][1:])
                == [r["ymd"][0]]) else None)
        out.append(rows)
    return out


def _vouched(rows: list[dict], i: int, options: dict, month: int,
             day: int) -> dict:
    """{year: (days, the row)} for each {year: regnal year} of `options` that
    a settled row of row `i`'s own roll vouches for: the nearest above or
    below that holds THAT regnal year, within ORDER_DAYS of the day.

    Any dated row would not do. The charter roll of 7 John opens with charters
    of 19 to 29 May 1205, and one among them reads `viij. die Marcii`: taken as
    a witness, that 8 March 1206 put three of them in 8 John."""
    out = {}
    for y, n in options.items():
        gaps = []
        for step in (-1, 1):
            j = i + step
            while 0 <= j < len(rows) and rows[j]["roll"] == rows[i]["roll"]:
                stands = rows[j]["stands"]
                if stands and stands[1] == n:
                    gaps.append((abs(_apart(stands[0], (y, month, day))),
                                 step, rows[j]))
                    break
                j += step
        near = min(gaps, key=lambda g: g[:2], default=None)
        if near and near[0] <= ORDER_DAYS:
            out[y] = (near[0], near[2])
    return out


def _stays(rows: list[dict], i: int) -> bool:
    """Whether one of the two settled rows nearest row `i` on either side, in
    its roll and whatever year they hold, stands within STAY_DAYS of the date
    it holds. Then nothing here moves it: one row out of order beside a roll's
    opening, or a roll whose heading was not read, would otherwise do it."""
    for step in (-1, 1):
        j, asked = i + step, 0
        while (0 <= j < len(rows) and asked < 2
               and rows[j]["roll"] == rows[i]["roll"]):
            if rows[j]["stands"]:
                asked += 1
                if (abs(_apart(rows[j]["stands"][0], rows[i]["ymd"]))
                        <= STAY_DAYS):
                    return True
            j += step
    return False


def _stood(w: dict) -> str:
    """The date a settled row stands by, ISO."""
    from etl import jdate
    return jdate.iso(*w["stands"][0])


def _runs(text: str) -> set:
    """Every run of five letters of `text`, case, spaces and marks aside."""
    s = re.sub(r"[^a-z]", "", (text or "").lower())
    return {s[i:i + 5] for i in range(len(s) - 4)}


def _fragments(rows: list[dict]) -> dict:
    """{roll: regnal year} for each stretch the editors head a fragment and
    give, in a note, to the roll of another year."""
    from etl.aalt.parse_diplomatic import _ordinal
    out = {}
    for r in rows:
        m = _FRAGMENT_NOTE_RE.search(r["text"] or "")
        if m:
            # the note has the genitive, "anni sextidecimi"
            word = re.sub(r"i$", "o", m.group(1).lower())
            n = _ordinal(word.replace("tidec", "todec"))
            if n:
                out[r["roll"]] = n
                r["text"] = r["text"][m.end():]
    return out


def ascension_proposals(conn: sqlite3.Connection, got: dict | None = None,
                        pages_for=None, seen: dict | None = None
                        ) -> tuple[list[dict], dict]:
    """-> (the cells `apply_ascension` would write, {why not: [slugs]}).

    Three kinds of John's acts, each `inferred` by its own clause under a
    regnal year the record states (a year counted from the date is no
    witness to it):

      * a day that could be of two years (`_other_year`) takes the one the
        roll's order gives, where a settled row of its roll vouches for the
        other and for this one none does; the acts below it that carry its
        date ("T. ut supra") move with it;
      * a writ in a fragment the editors' own note gives to another year's
        roll takes that roll's year, and the calendar year of its twin there
        as this same run leaves it, its own day kept;
      * an act read on its scan (`john_days_seen.csv`) takes the day, month
        and regnal year its page prints, only where the corpus still holds
        the date it was read against, and the one year they meet in (of two,
        the one the order gives). One the corpus holds no date for is read
        against none (`held` blank) and is dated only where a settled row of
        its roll stands by the year too: one the corpus dates, or one read
        the same way that such a row stands by in its turn.

    An act whose regnal year holds its day in no year is named and left.
    `got` and `pages_for` are unused: it reads no page."""
    seen = read_john_days() if seen is None else seen
    left: dict = collections.defaultdict(list)
    cells: list[dict] = []
    for rows in _john_volumes(conn):
        new: dict = {}
        fragments = _fragments(rows)
        mine = [i for i, r in enumerate(rows)
                if r["roll"] not in fragments and r["reign"] == _JOHN]
        _ask_readings(rows, [i for i in mine if rows[i]["slug"] in seen],
                      seen, new, left)
        for i in mine:
            r = rows[i]
            if (r["slug"] not in seen and r["ymd"] and r["own"]
                    and r["n"] is not None and r["conf"] == "inferred"):
                _ask_order(rows, i, new, left)
        for i in sorted(new):
            _carry_down(rows, i, new)
        for i, r in enumerate(rows):
            if r["roll"] in fragments and r["reign"] == _JOHN and r["ymd"]:
                _ask_twin(rows, i, fragments, seen, new, left)
        for i in sorted(new):
            cells.extend(_ascension_cells(conn, rows[i], new[i], left))
    moved = len({c["slug"] for c in cells})
    if moved > MAX_ASCENSION:
        raise TooManyAscension(
            f"{moved} of John's acts would be given a date and the ceiling is"
            f" {MAX_ASCENSION}, the class measured on 2026-12-14. Exceeding it"
            " means the corpus or this pass has changed meaning; re-measure"
            " it and move MAX_ASCENSION deliberately rather than re-dating"
            " the difference in silence.")
    return cells, left


def _ask_order(rows, i, new, left) -> None:
    """Row `i`'s year, by the roll's order."""
    from etl import jdate
    r = rows[i]
    y, month, day = r["ymd"]
    if r["other"] is None:
        if not reigns.years_of_day(_JOHN, r["n"], month, day):
            left[_ASC_NOWHERE].append(r["slug"])
        return
    other, n = r["other"]
    by = _vouched(rows, i, {y: r["n"], other: n}, month, day)
    if y in by and other not in by:
        left[_ASC_AGREES].append(r["slug"])
    elif len(by) != 1 or _stays(rows, i):
        # A stale carry is doubted only where a row of the next year stands
        # by it, so with none (or both) there is nothing to settle.
        if n == r["n"]:
            left[_ASC_UNDECIDED].append(r["slug"])
    else:
        days, w = by[other]
        start, nxt = (jdate.iso(*reigns.regnal_start(_JOHN, k))
                      for k in (r["n"], r["n"] + 1))
        why = (f"{r['n']} John began at Ascension, {start}, and"
               f" {r['n'] + 1} John at the next, {nxt}, ")
        why += ("so it holds this day twice" if n == r["n"] else
                "and the number was carried past it")
        why += (f"; the roll's order gives {other}: {w['slug']}, dated"
                f" {_stood(w)} by its own clause, stands {days} days away, and"
                f" none of the two settled rows nearest on either side stands"
                f" within {STAY_DAYS} days of {r['iso']}")
        new[i] = dict(ymd=(other, month, day), n=n, why=why,
                      counted=n != r["n"])


def _carry_down(rows, i, new) -> None:
    """The acts below row `i` with no date text of their own, carrying its
    date, take its new one: never its grade, and never over a reading of
    their own. Below an act that held no date there is none to carry."""
    r = rows[i]
    if not r["ymd"]:
        return
    for j in range(i + 1, len(rows)):
        w = rows[j]
        if (j in new or w["own"] or w["roll"] != r["roll"]
                or w["ymd"] != r["ymd"] or w["held"] != r["held"]):
            return
        new[j] = dict(new[i], grade=None, printed=False, why=(
            f"it carries the date of {r['slug']} above (\"T. ut supra\"):"
            f" {new[i]['why']}"))


def _agrees(r: dict, read: dict) -> bool:
    """Whether row `r` holds the date and regnal year of its reading."""
    return bool(r["ymd"]) and r["ymd"][1:] == (read["month"], read["day"]) \
        and r["held"] == read["regnal"] and r["ymd"][0] in reigns.years_of_day(
            _JOHN, read["regnal"], read["month"], read["day"])


def _ask_readings(rows, mine, seen, new, left) -> None:
    """Every row of `mine` read on its scan: first which of them can stand by
    another, then each with the row that stood by it.

    A reading is one eye's, so it stands by none until a settled row stands by
    it: in the first round one the corpus dates, in the next one so read. The
    letters patent of May to October 1200 (Rotuli Chartarum `-00703` to
    `-00721`) had no dated row near the middle. A day that falls in two years
    never stands, nor a row whose date is neither its reading's nor the one it
    was read against. All of it is asked alike before the write and after, so
    a second run judges every act as the first did."""
    reads = {i: seen[rows[i]["slug"]] for i in mine}
    by: dict = {}
    waiting = {}
    for i, q in reads.items():
        rows[i]["stands"] = None
        years = reigns.years_of_day(_JOHN, q["regnal"], q["month"], q["day"])
        if len(years) == 1 and (_agrees(rows[i], q)
                                or (rows[i]["iso"] or "") == q["held"]):
            waiting[i] = years[0]
    while waiting:
        found = {i: w for i, y in waiting.items() if (w := _vouched(
            rows, i, {y: reads[i]["regnal"]}, reads[i]["month"],
            reads[i]["day"]))}
        if not found:
            break
        for i, w in found.items():
            by[i] = w
            rows[i]["stands"] = (
                (waiting.pop(i), reads[i]["month"], reads[i]["day"]),
                reads[i]["regnal"])
            rows[i]["so_read"] = True
    for i in mine:
        _ask_reading(rows, i, reads[i], by.get(i, {}), new, left)


def _ask_reading(rows, i, read, by, new, left) -> None:
    """Row `i`'s date as its scan prints it, `by` the settled row that stands
    by it. A row the corpus holds no date for has none to contradict a slip of
    the eye, so it is dated only where one does."""
    r = rows[i]
    month, day = read["month"], read["day"]
    years = reigns.years_of_day(_JOHN, read["regnal"], month, day)
    if _agrees(r, read):
        left[_ASC_SEEN_AGREES].append(r["slug"])
        return
    if (r["iso"] or "") != read["held"]:
        left[_ASC_SEEN_MOVED].append(r["slug"])
        return
    order = ""
    if len(years) == 2 or (years and not r["ymd"]):
        if len(years) == 2:
            by = _vouched(rows, i, dict.fromkeys(years, read["regnal"]),
                          month, day)
        if not by and not r["ymd"]:
            left[_ASC_SEEN_ALONE].append(r["slug"])
            return
        order = "".join((f"; of its two years the roll's order gives {y}:"
                         if len(years) == 2 else "; on its roll")
                        + f" {w['slug']}"
                        + (", read the same way," if w.get("so_read") else "")
                        + f" is dated {_stood(w)}"
                        for y, (_days, w) in by.items())
        years = list(by)
    if len(years) != 1:
        left[_ASC_SEEN_NO_YEAR].append(r["slug"])
        return
    new[i] = dict(
        ymd=(years[0], month, day), n=read["regnal"], counted=False,
        grade="inferred", printed=True,
        why=(f"leaf {read['leaf']} of its scan prints {read['prints']!r}"
             " (john_days_seen.csv)"
             + (f", which names no year, on {read['regnal']} John's roll"
                if read["roll"] else f", {read['regnal']} John")
             + f", where the corpus read {(r['raw'] or '').strip()!r} "
             + (f"under {r['held']}" if r["ymd"] else "and gave it no date")
             + order))


def _ask_twin(rows, i, fragments, seen, new, left) -> None:
    """The year of a writ in a misfiled fragment, from the same writ on the
    roll the editors' note names."""
    r = rows[i]
    n = fragments[r["roll"]]
    read = seen.get(r["slug"])
    month, day = ((read["month"], read["day"])
                  if read and read["regnal"] == n
                  and r["iso"] == read["held"] else r["ymd"][1:])
    mine = _runs(r["text"])
    best = (0.0, None)
    for j, w in enumerate(rows):
        if (w["roll"] in fragments or w["n"] != n or not w["ymd"]
                or w["reign"] != _JOHN):
            continue
        share = len(mine & _runs(w["text"])) / max(1, len(mine))
        if share > best[0]:
            best = (share, j)
    share, j = best
    to = (new[j]["ymd"] if j in new else rows[j]["ymd"]) if j is not None \
        else None
    if (share < TWIN_SHARE
            or to[0] not in reigns.years_of_day(_JOHN, n, month, day)
            or abs(_apart(to, (to[0], month, day))) > TWIN_DAYS):
        left[_ASC_NO_TWIN].append(r["slug"])
        return
    new[i] = dict(
        ymd=(to[0], month, day), n=n, counted=False,
        why=(f"the editors give this fragment to the roll of {n} John"
             f" (\"portio esse exemplaris Rotuli anni ...\"), and"
             f" {rows[j]['slug']} on that roll is the same writ"
             f" ({share:.0%} of its letters), dated"
             f" {to[0]}-{to[1]:02d}-{to[2]:02d}"
             + (f"; leaf {read['leaf']} prints {read['prints']!r}"
                if read and (month, day) != r["ymd"][1:] else "")))


def _ascension_cells(conn, r: dict, to: dict, left: dict) -> list[dict]:
    """The cells that give row `r` the date `to`, each only where it moves."""
    from etl import jdate, refile
    from etl.regnalfromdate import COUNTED, FLAG, has_flag
    moves = [("entry_date", r["iso"], jdate.iso(*to["ymd"])),
             ("year", r["year"], to["ymd"][0]),
             ("month", r["month"], to["ymd"][1]),
             ("regnal_year", r["held"], to["n"])]
    # a year its own clause prints is neither counted nor its neighbours'
    if has_flag(conn) and (to["n"] != r["held"] or to.get("printed")):
        moves.append((FLAG, r["mark"], COUNTED if to["counted"] else None))
    if to.get("grade"):
        moves.append(("date_confidence", r["conf"], to["grade"]))
    cells = [dict(refile._row("entries", r["id"], r["slug"], col, old, new,
                              to["why"]), proposed_by=ASCENSION_PROPOSER)
             for col, old, new in moves if old != new]
    if not cells:
        left[_ASC_AGREES].append(r["slug"])
    return cells


def apply_ascension(conn: sqlite3.Connection, cells: list[dict],
                    path: str | None = None, write: bool = True,
                    unread: set | None = None) -> int:
    """Write the cells, every original on disk first. -> cells written.
    `apply_iowa_day`'s contract, with its own ledger: no page is read, so
    nothing is ever unread."""
    from etl import refile
    return refile.write_cells(conn, cells, path or ASCENSION_LEDGER,
                              decided_by=ASCENSION_PROPOSER,
                              withdrawn=ASCENSION_WITHDRAWN,
                              undo="--ascension --revert", write=write,
                              keep=frozenset(unread or ()),
                              owner=ASCENSION_PROPOSER)


def revert_ascension(conn: sqlite3.Connection,
                     path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original this pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or ASCENSION_LEDGER,
                               owner=ASCENSION_PROPOSER)


def ascension_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry this pass's ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or ASCENSION_LEDGER)


# ---------------------------------------------------------------------------
# a dorse row dated by the face of its own membrane (2026-12-15)

DORSE_LEDGER = os.path.join(ROOT, "data", "aalt", "dorse_face_dates.csv")
DORSE_PROPOSER = "etl.regnalturnover --dorse"
DORSE_WITHDRAWN = ("no longer proposed: the face of the row's own membrane no"
                   " longer names the year before the one it holds")
# The volumes measured: Rotuli Litterarum Clausarum I, whose rolls print each
# membrane's dorse after the whole face, so a dorse row stands far below the
# face of its own membrane (§9 of docs/review/2026-12-12-the-dorse-runs-
# measured.md). Another volume is named only once it is measured.
DORSE_VOLUMES = ("close/ia_rotuli-litterarum-clausarum-vol-1",)
# A clerk wrote a membrane's dorse in the months he wrote its face. Asked of
# the 44 rows read on their scans a year late and of 36 read right: a face of
# 120 days or less whose middle day stands within 45 days of one of the two
# years names the year before for 26 of the 44 and moves none of the 36.
FACE_SPAN_DAYS = 120
FACE_NEAR_DAYS = 45
MAX_DORSE = 45
# The editors' heading of a roll; the face of a membrane is never sought
# above the roll it stands in.
_DORSE_ROLL_HEAD_RE = re.compile(r"\bROTULUS\b|\bRotulus\b|\bFragmentum\s+Rotuli\b")

_DORSE_NO_FACE = ("no row above it with its membrane number, inside its"
                  " roll, holds a date the corpus stands by (a membrane"
                  " number misread, as `921`, names none)")
_DORSE_WIDE = (f"the dated face of its own membrane spans more than"
               f" {FACE_SPAN_DAYS} days, so it names no season")
_DORSE_FAR = (f"its day stands more than {FACE_NEAR_DAYS} days from the middle"
              f" of its membrane's face in either year")
_DORSE_HOLDS = ("the face of its own membrane names the year it holds")
_DORSE_NO_DAY = "it holds no day: its date text reads no day and month"
_DORSE_NO_YEAR = ("the year the face names gives its day no regnal year of its"
                  " king (or no such day)")
_DORSE_ANNO = ("its own text states an \"anno\" the year its new day gives does"
               " not agree with, so etl.regnalfromdate would not count it")
_DORSE_ON_FACE = ("a reading of its scan puts its dated act on the face, before"
                  " the roll's end note: it is no dorse row")
_DORSE_SEEN_GONE = ("the first or last row of the face its reading names is no"
                    " longer in the volume, or they stand out of order")
_DORSE_SEEN_UNDATED = ("the face of its own membrane, as a reading of its scan"
                       " bounds it, holds no date the corpus stands by")


def _folded(token: str) -> str:
    """A month token with its accents dropped: the scan's `Áug.` is Aug."""
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFKD", token or "")
                   if not unicodedata.combining(ch))


def _own_day(raw: str | None) -> tuple | None:
    """(month, day) the row's own date text reads, its month's accents
    dropped, or None. Only the first dated clause is read."""
    from etl.aalt.parse_diplomatic import DATE_RE, month_of
    from etl.aalt.parse_latin import roman
    m = DATE_RE.search(raw or "")
    if m is None:
        return None
    day, month = roman(m.group(1)), month_of(_folded(m.group(2)))[0]
    if not day or not month:
        return None
    return month, day


MARKS_LEDGER = os.path.join(ROOT, "data", "aalt", "sequence_marks.csv")
_DORSE_WORD_RE = re.compile(r"\bdorses?\b", re.I)


def dorse_readings(path: str | None = None) -> set[str]:
    """The slugs a by-name mark (`etl.sequence --only --read-on-scan`) graded
    `uncertain` on a reading of the scan that names the row's dorse: the 44
    rows of RLC I read a year late on 2026-12-09 to 12. A missing ledger
    reads as none, so the pass then asks nothing."""
    from etl import refile
    path = path or MARKS_LEDGER
    if not os.path.exists(path):
        return set()
    return {r["slug"] for r in refile.read_day_ledger(path)
            if r.get("table") == "entries"
            and r.get("column") == "date_confidence"
            and r.get("new") == "uncertain" and r.get("status") == "acted"
            and (r.get("why") or "").startswith("read on its scan:")
            and _DORSE_WORD_RE.search(r.get("why") or "")}


DORSE_SEEN_LEDGER = os.path.join(ROOT, "data", "aalt",
                                 "dorse_membranes_seen.csv")


def dorse_membranes_seen(path: str | None = None) -> dict[str, dict]:
    """{slug: reading}: the membrane notes read on the scans of the dorse rows
    the face found by the corpus's own membrane numbers left (2026-12-15):
    the number the dorse note over the row's dated act prints (`printed`,
    blank where its act stands on the face), the number the corpus holds
    beside it (`stored`), and the first and last rows of that membrane's face
    as its scan prints them (`face_first`, `face_last`). The corpus holds a
    misread number for the dorse note (`921` for 21) or for the face's note
    (`18` for 13), or the djvu text lost a face note, so the stored number
    finds no face or another roll's. Only a `confirmed` reading is read; a
    missing ledger reads as none."""
    path = path or DORSE_SEEN_LEDGER
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8") as fh:
        return {r["slug"]: r for r in csv.DictReader(fh)
                if (r.get("status") or "").strip() == "confirmed"}


def seen_face(rows: list[dict], reading: dict, at: dict | None = None,
              below: int | None = None) -> list[str] | None:
    """The dates the face a reading names holds: its rows from `face_first`
    to `face_last`, dated and `inferred`, as `membrane_face` takes them; None
    where either is no longer a row of the volume, they stand out of order,
    or the face does not stand above row `below` (a dorse row's face is
    printed before it). `at` is {slug: index} of `rows`, built once by the
    caller. The row holding a membrane's note is that face's first: it also
    holds the end of the membrane before's last act (the same day, or "ut
    supra"), so a face as bounded can run a few days past its own last act."""
    at = at if at is not None else {r["slug"]: k for k, r in enumerate(rows)}
    a, b = at.get(reading.get("face_first")), at.get(reading.get("face_last"))
    if a is None or b is None or a > b or (below is not None and b >= below):
        return None
    return [w["entry_date"] for w in rows[a:b + 1]
            if w["entry_date"] and w["date_confidence"] == "inferred"]


def _volume_rows(conn: sqlite3.Connection, code: str) -> list[dict]:
    """Every row of a volume in its printed order, with the columns the
    dorse and cut-charter passes read."""
    from etl.regnalfromdate import FLAG, has_flag
    flag = f"e.{FLAG}" if has_flag(conn) else "NULL"
    return [dict(r) for r in conn.execute(
        "SELECT e.id, e.slug, e.entry_order, e.membrane, e.entry_date,"
        "       e.year, e.month, e.regnal_year, e.date_confidence,"
        "       e.raw_date_text, e.entry_text, e.is_canonical,"
        f"      {flag} AS mark, rt.code AS series, m.short_code AS king,"
        "       e.volume_id"
        "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
        "  JOIN roll_types rt ON rt.id = e.roll_type_id"
        "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
        " WHERE v.volume_code = ? ORDER BY e.entry_order, e.id", (code,))]


def membrane_face(rows: list[dict], i: int) -> list[str]:
    """The dates the face of row i's own membrane holds: the rows above it,
    back to its roll's heading, with its membrane number, dated and
    `inferred` (the dorse's own rows are graded `uncertain`, so they are no
    witness to themselves). As measured on 2026-12-14."""
    m = (rows[i]["membrane"] or "").strip()
    if not m:
        return []
    j = i - 1
    face = []
    while j >= 0 and not _DORSE_ROLL_HEAD_RE.search(rows[j + 1]["entry_text"]
                                                    or ""):
        w = rows[j]
        if ((w["membrane"] or "").strip() == m and w["entry_date"]
                and w["date_confidence"] == "inferred"):
            face.append(w["entry_date"])
        j -= 1
    return face


def _face_year(face: list[str], month: int, day: int,
               years: tuple) -> tuple[int | None, str | None]:
    """(the year of `years` the face of a membrane names for this day, None)
    or (None, why not)."""
    import statistics
    from etl import jdate
    if not face:
        return None, _DORSE_NO_FACE
    jd = [jdate.jdn(*map(int, d.split("-"))) for d in face]
    if max(jd) - min(jd) > FACE_SPAN_DAYS:
        return None, _DORSE_WIDE
    mid = statistics.median(jd)
    gaps = {y: abs(jdate.jdn(y, month, day) - mid) for y in years
            if jdate.is_valid(y, month, day)}
    if not gaps:
        return None, _DORSE_NO_YEAR
    best = min(gaps, key=lambda y: (gaps[y], y))
    if gaps[best] > FACE_NEAR_DAYS:
        return None, _DORSE_FAR
    return best, None


def dorse_proposals(conn: sqlite3.Connection, got: dict | None = None,
                    pages_for=None, read: set | None = None,
                    seen: dict | None = None
                    ) -> tuple[list[dict], dict]:
    """-> (the cells `apply_dorse` would write, {why not: [slugs]}).

    A row of a named volume (`DORSE_VOLUMES`) that a reading of its scan
    graded `uncertain` as a dorse row (`dorse_readings`), or an undated row
    standing between two such rows, asks the face of its own membrane
    (`membrane_face`). Where
    that face spans `FACE_SPAN_DAYS` or less and its middle day stands within
    `FACE_NEAR_DAYS` of the row's day in the year BEFORE the one it holds,
    the row takes that year: its date, its regnal year counted from it
    (marked counted, as etl.regnalfromdate counts one, which must count the
    same year of it), and the grade `inferred`. An undated row reads its own
    day (its month's accents dropped) and takes the year the face names, by
    the same tests. A row a year late is the one fault measured: the face
    naming the year it holds, or the year after, moves nothing.

    Asked of every row of the volume graded `uncertain` (3,227 on
    2026-12-15), the same tests move 195 rows besides (184 of them undated)
    which no scan has read: so only the rows read as dorse rows are asked.

    Where a reading of the row's scan names its membrane and that
    membrane's face (`seen`, by default `dorse_membranes_seen()`), the face
    is the rows it bounds, not the rows holding the corpus's number: the
    same tests, asked of the face the scan prints. A reading made beside
    another number than the corpus now holds is set aside (the row is asked
    by the corpus's own number, as with none), and one that puts the row's
    dated act on the face leaves it.

    `got` and `pages_for` are unused: it reads no page."""
    from etl import jdate
    from etl import regnalfromdate as rfd
    read = dorse_readings() if read is None else read
    seen = dorse_membranes_seen() if seen is None else seen
    left: dict = collections.defaultdict(list)
    cells: list[dict] = []
    for code in DORSE_VOLUMES:
        rows = _volume_rows(conn, code)
        at = {r["slug"]: k for k, r in enumerate(rows)}
        for i, r in enumerate(rows):
            if r["date_confidence"] != "uncertain" or not r["is_canonical"]:
                continue
            between = (not r["entry_date"] and 0 < i < len(rows) - 1
                       and rows[i - 1]["slug"] in read
                       and rows[i + 1]["slug"] in read)
            if r["slug"] not in read and not between:
                continue
            reading = seen.get(r["slug"])
            if reading is not None and ((reading.get("stored") or "").strip()
                                        != (r["membrane"] or "").strip()):
                reading = None  # made beside another number: set aside
            printed = None
            if reading is None:
                face = membrane_face(rows, i)
            else:
                printed = (reading.get("printed") or "").strip()
                if not printed:
                    left[_DORSE_ON_FACE].append(r["slug"])
                    continue
                face = seen_face(rows, reading, at, below=i)
                if face is None:
                    left[_DORSE_SEEN_GONE].append(r["slug"])
                    continue
                if not face:
                    left[_DORSE_SEEN_UNDATED].append(r["slug"])
                    continue
            if r["entry_date"]:
                y, mo, d = map(int, r["entry_date"].split("-"))
                years = (y - 1, y)
            else:
                own = _own_day(r["raw_date_text"])
                if own is None:
                    left[_DORSE_NO_DAY].append(r["slug"])
                    continue
                mo, d = own
                y = None
                fy = sorted({int(x[:4]) for x in face})
                years = tuple(range(fy[0] - 1, fy[-1] + 2)) if fy else ()
            best, why = _face_year(face, mo, d, years)
            if why:
                left[why].append(r["slug"])
                continue
            if y is not None and best != y - 1:
                left[_DORSE_HOLDS].append(r["slug"])
                continue
            iso = jdate.iso(best, mo, d)
            n = reigns.regnal_of_day(r["king"], iso)
            if n is None:
                left[_DORSE_NO_YEAR].append(r["slug"])
                continue
            asked = dict(r, entry_date=iso, date_confidence="inferred")
            cls, counted = rfd._judged(conn, asked)
            if counted != n:
                left[_DORSE_ANNO].append(r["slug"])
                continue
            cells.extend(_dorse_cells(conn, r, iso, n, mo, face, printed))
    moved = len({c["slug"] for c in cells})
    if moved > MAX_DORSE:
        raise TooManyDorse(
            f"{moved} dorse rows would be re-dated and the ceiling is"
            f" {MAX_DORSE}, the class measured on 2026-12-14 (the 44 read a"
            " year late and -00748). Exceeding it means the corpus or this"
            " pass has changed meaning; re-measure it and move MAX_DORSE"
            " deliberately rather than re-dating the difference in silence.")
    return cells, left


class TooManyDorse(RuntimeError):
    """More dorse rows would move than the class measured on 2026-12-14."""


def _dorse_cells(conn, r: dict, iso: str, n: int, month: int,
                 face: list[str], printed: str | None = None) -> list[dict]:
    """The cells that give dorse row `r` the date `iso` and its counted year
    `n`, each only where it moves. `printed`: the membrane a reading of its
    scan names (`dorse_membranes_seen`), where one does."""
    from etl import refile
    from etl.regnalfromdate import COUNTED, FLAG, has_flag
    if not printed:
        whose = f"(m. {r['membrane']})"
    else:
        held = ("" if printed == (r["membrane"] or "").strip()
                else f" where the corpus holds {r['membrane']}")
        whose = (f"(m. {printed}, read on its scan in the note over its dated"
                 f" act{held}, the face's first and last rows read on its"
                 f" scan too)")
    why = (f"read by the face of its own membrane {whose}:"
           f" {len(face)} dated rows of {min(face)} to {max(face)}, a clerk"
           f" writing a dorse in the months he wrote its face; its day falls"
           f" within {FACE_NEAR_DAYS} days of their middle in {iso[:4]}, and"
           f" its regnal year is counted from that day")
    moves = [("entry_date", r["entry_date"], iso),
             ("year", r["year"], int(iso[:4])),
             ("month", r["month"], month),
             ("regnal_year", r["regnal_year"], n),
             ("date_confidence", r["date_confidence"], "inferred")]
    if has_flag(conn):
        moves.append((FLAG, r["mark"], COUNTED))
    return [dict(refile._row("entries", r["id"], r["slug"], col, old, new,
                             why), proposed_by=DORSE_PROPOSER)
            for col, old, new in moves if old != new]


def apply_dorse(conn: sqlite3.Connection, cells: list[dict],
                path: str | None = None, write: bool = True,
                unread: set | None = None) -> int:
    """Write the cells, every original on disk first. -> cells written.
    `apply_ascension`'s contract, with its own ledger: no page is read, so
    nothing is ever unread."""
    from etl import refile
    return refile.write_cells(conn, cells, path or DORSE_LEDGER,
                              decided_by=DORSE_PROPOSER,
                              withdrawn=DORSE_WITHDRAWN,
                              undo="--dorse --revert", write=write,
                              keep=frozenset(unread or ()),
                              owner=DORSE_PROPOSER)


def revert_dorse(conn: sqlite3.Connection,
                 path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original this pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or DORSE_LEDGER,
                               owner=DORSE_PROPOSER)


def dorse_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry this pass's ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or DORSE_LEDGER)


# ---------------------------------------------------------------------------
# a charter the parser cut in two at a false day, dated by its other half
# (2026-12-15)

CUT_LEDGER = os.path.join(ROOT, "data", "aalt", "cut_charter_dates.csv")
CUT_PROPOSER = "etl.regnalturnover --cut"
CUT_WITHDRAWN = ("no longer proposed: the pass no longer finds the dated"
                 " other half of this charter below it (the row below holds"
                 " another charter's date, or the row no longer ends at a"
                 " false day)")
# The volume measured (§9 of docs/review/2026-12-14-johns-undated-charters-
# read.md): the Rotuli Chartarum, whose every charter opens "J. Dei gratia".
# Asked of RLC I and II, the Excerpta and Oblatis the same tests reach 303
# rows, and of 29 drawn 24 are a writ's own dating clause with June or July
# garbled (`die Jut`), the row below the NEXT writ: another volume is named
# only once it is measured.
CUT_VOLUMES = ("charter/ia_rotulichartarumi00grea",)
# The class measured on 2026-12-15: 45 charters, of which 7 hold another
# charter's date below them (`_CUT_TWO_CHARTERS`); 38 are dated.
MAX_CUT = 45
# The Rotuli Litterarum Clausarum, asked by default since 2026-12-15
# (`--without-writs` is a report asking the Chartarum alone): read on
# 2026-12-15 (§12 of the evidence), the rule as built for charters reached 77
# undated writs there, and two shapes of them it must refuse: a writ's own
# teste close whose month opens the row below (`_CUT_OWN_CLOSE`, 7 of the
# 77), and a row below that opens the next writ, at its head, after the cut
# writ's warrant ("p eund. Rzx Vic de Norf") or at a sentence's start, before
# its date (`_CUT_TWO_WRITS`, 18). The guarded rule proposed 52; the
# independent review of 2026-12-15 read 7 of them as the writ's own teste
# close with its month misread or lost ("ap Westm. xxj. die Áprit."), the row
# below the next writ (`_CUT_PLACE_CLOSE`), and one whose other half is
# itself a year early (held by name): 44 written (§13 of the evidence).
CUT_WRIT_VOLUMES = ("close/ia_rotuli-litterarum-clausarum-vol-1",
                    "close/ia_rotuli-litterarum-clausarum-vol-2")
MAX_CUT_WRITS = 44
# A row whose stored date text is its own dating clause, the month lost on
# the roll (read on 2026-12-15, §9 of the evidence).
CUT_HELD_BY_NAME = {
    "charter-ia_rotulichartarumi00grea-01020":
        "its stored date text (`xxij. die T;c.`) is its own dating clause,"
        " the month lost on the roll, not a false day in its body",
    "close-ia_rotuli-litterarum-clausarum-vol-1-02888":
        "its other half, -02889, holds 5 March 1212 under regnal year 13"
        " where its leaf (190) prints \"anno r. n. xiiij\" and its body counts"
        " to the Thursday after the Circumcision of 14 John: 5 March 1213,"
        " so the date it would copy is a year early (read on its scan by"
        " the review of 2026-12-15)",
}
# Two words that follow "die" in a charter's body and that
# `parse_diplomatic.month_of` reads as a month at their second letter:
# "die sequenti" (the next day; -00349 reads `secjnt`) and "die festi"
# (-01476). Read whole, neither is a month.
_CUT_NOT_A_MONTH_RE = re.compile(r"^(?:se[cq][a-z]*n[a-z]*|fest[a-z]*)$")

_CUT_HELD = "held by name: " + "; ".join(sorted(set(CUT_HELD_BY_NAME.values())))
_CUT_NEXT_OPENS = ("the row below opens a new charter (\"J. Dei gratia\"),"
                   " so no other half of this one follows it")
_CUT_NO_OTHER = ("the row below is undated and no cut of its own, so it is no"
                 " other half that holds a date")
_CUT_TWO_CUTS = "the two rows below are cuts too and neither holds a date"
_CUT_END = "it is the last row of its volume"
_CUT_OTHER_UNSURE = "its other half's date is graded uncertain"
# A dated row whose stored date text its own words do not hold was given
# another row's date (by this pass, a row above a chain of cuts, or by
# another): it holds no dating clause of the act's own. W. de Gray's liberate
# of 28 October 1207 (RLC I -02239 to -02244, one writ cut at each feast-day
# term) is the shape: the rule's first round dates the two rows above its
# close, and a second round would date the rows above those by the dates the
# first wrote (2026-12-15, §13 of the evidence).
_CUT_OTHER_NOT_ITS_OWN = ("its other half's stored date text is not in its"
                          " own words, so that row was given another row's"
                          " date and prints no dating clause of its own")
_CUT_OTHER_NO_YEAR = ("its other half states no regnal year of the record's"
                      " own (none, or one counted or given by the rows either"
                      " side)")
_CUT_TWO_CHARTERS = ("the row below holds another charter's opening (\"Dei"
                     " gratia\") before the date it holds, so that date is"
                     " the other charter's")
# "Dei gratia" as the Chartarum's scan reads it: `Di gfa`, `Di gra`. A row
# that holds it after its opening holds a second charter (the parser joined
# them), and its date is the later charter's: 7 of the first 45 rows this
# pass wrote took another charter's date so (`-00349` its own clause 30
# April 1200, written 26 April, the date of the Buistard charter below it),
# found by the review of 2026-12-15 and put back the same day.
_CUT_HOLDS_TWO = ("it holds two charters' openings (\"Dei gratia\"): the"
                  " first, whose day its own clause lost, heads the row, and"
                  " the date below is the second's")
_CUT_DEI_GRATIA_RE = re.compile(
    r"(?<![A-Za-z])D[eio]{0,2}\W{0,3}\s*g\W{0,2}[fr]?\W{0,2}a(?![A-Za-z])", re.I)
_CUT_OWN_CLOSE = ("its date text is its own teste close (\"T. me ipso apud X,"
                  " N. die\"), whose month the parser put at the head of the"
                  " row below, which is the next writ")
_CUT_PLACE_CLOSE = ("its date text follows \"apud X\", so it is its own dating"
                    " clause (\"T. ... apud X, N. die\") with the month misread"
                    " or lost, not a false day in its body; the row below is"
                    " the next act")
# A stored date text right after "ap/apd/apud/aj" and a place: the writ's own
# teste with its month misread ("Áprit", "Áug", "Kebr") or lost ("D'", "A"),
# or the next writ's "Rex" read into it. Over the 52 the writs' rule first
# proposed it reaches exactly the 7 the review of 2026-12-15 read as own
# closes (3 of them a day off on their scans: -07552 prints "v. die Febr.",
# -00582 "i. die Ap'l.", 2-02087 "xxvij. die Febz."), and none of the 45 cut
# at a false day in the body.
_CUT_AT_A_PLACE_RE = re.compile(
    r"(?<![A-Za-z])(?:ap|apd|apud|aj)\W{0,2}\s+(?:[A-Z][^\s]*\s*){1,3}"
    r"[.,;:]?\s*$")
_CUT_TWO_WRITS = ("the row below opens a writ (\"Rex ...\") before the date"
                  " it holds, so that date is the next writ's")
# A writ's teste close ending its row at the day: "T. me ipo ap Briwton., xx.
# die ." (-02176), "T. H. &c. ap Westm, xxix. die |." (-08237), "xiiii. die
# die." (-00333): read on 2026-12-15, the month printed on the next line.
_CUT_TESTE_END_RE = re.compile(
    r"(?<![A-Za-z])T\W{1,3}\s*\S{0,6}.{0,40}?(?<![A-Za-z])(?:ap|apd|apud)"
    r"(?![A-Za-z]).{0,30}?(?<![A-Za-z])[ivxlj]{1,8}\W{0,3}\s*die"
    r"(?:\s+die)?\W{0,4}$", re.I)
# A writ's opening, at a row's head or a sentence's start ("p Rege &
# Justic. Rex Vic Norhumbland &c."), never "dominus Rex" inside a sentence.
_CUT_WRIT_OPENS_RE = None   # built on first use from regnalfromdate.NEXT_WRIT_RE


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip().rstrip(" .,;:")


def _names_a_month(raw: str | None) -> bool:
    """Whether a stored date text names a month, garbled or not: the word
    after "die" agrees with a month's name for its first two letters
    (`month_of`'s letters confirmed), unless it is a word a charter's body
    puts there. So `Jut`, which `month_of` refuses because the scan lost the
    letter that tells Junii from Julii, still names a month: RLC I's dating
    clauses read so are what the rule must not reach (§9 of the evidence)."""
    from etl.aalt.parse_diplomatic import DATE_RE, MIN_MONTH_LETTERS, month_of
    m = DATE_RE.search(raw or "")
    if m is None or month_of(m.group(2))[2] < MIN_MONTH_LETTERS:
        return False
    letters = re.sub(r"[^A-Za-z]", "", m.group(2)).lower()
    return not _CUT_NOT_A_MONTH_RE.match(letters)


def a_cut(r: dict) -> bool:
    """An undated row that ends at its own stored date text, that text naming
    no month: the parser closed a charter at a day in its body (a weekly
    market's "per j. diem", "scilicet die Lune")."""
    raw = _norm(r["raw_date_text"])
    return (not r["entry_date"] and bool(raw)
            and _norm(r["entry_text"]).endswith(raw)
            and not _names_a_month(r["raw_date_text"]))


def _opens_a_charter(text: str | None) -> bool:
    """Whether a row opens a charter of its own (`J. Dei gratia`, as the
    roll heading pass reads it)."""
    from etl.rollheadingyears import _NEXT_CHARTER
    head = _norm(text)[:30]
    return bool(_NEXT_CHARTER.match(head) or _NEXT_CHARTER.search(head[:12]))


# A cut row's own "Dei gratia" stands after at most the tail of the clause
# before it, which the parser leaves at a row's head (`primo.`, `secudo. -|`):
# 13 to 47 characters in the 36 rows dated on 2026-12-15.
CUT_OPENING_CHARS = 60


def _holds_two_charters(r: dict) -> bool:
    """Whether a cut row holds another charter before its own: two openings
    ("Dei gratia"), as -01032 and -01408 hold a whole charter whose day the
    roll lost and then the one the parser cut (2026-12-15), or its one
    opening past `CUT_OPENING_CHARS`, after another charter's words."""
    found = [m.start() for m in _CUT_DEI_GRATIA_RE.finditer(_norm(r["entry_text"]))]
    return len(found) > 1 or bool(found and found[0] > CUT_OPENING_CHARS)


def _holds_another_charter(q: dict) -> bool:
    """Whether a row holds a charter's opening ("Dei gratia") anywhere before
    the date text it holds (anywhere at all where it holds none)."""
    text = _norm(q["entry_text"])
    raw = _norm(q["raw_date_text"])
    at = text.rfind(raw[:max(4, len(raw) // 2)]) if raw else -1
    return bool(_CUT_DEI_GRATIA_RE.search(text[:at] if at > 0 else text))


def _own_close_month_below(r: dict, below: dict) -> bool:
    """Whether a writ's stored date text is its own teste close cut before
    its month, the month opening the row below ("xx. die" / "Sept."), as
    -02176 and -08237 print on their scans (2026-12-15)."""
    from etl.aalt.parse_diplomatic import MIN_MONTH_LETTERS, month_of
    if not _CUT_TESTE_END_RE.search(_norm(r["entry_text"])[-160:]):
        return False
    m = re.match(r"^\W{0,3}([A-Za-z']{2,8})\W{0,2}[.,]", _norm(below["entry_text"]))
    return bool(m and month_of(m.group(1))[2] >= MIN_MONTH_LETTERS)


def _writ_opens_re() -> re.Pattern:
    global _CUT_WRIT_OPENS_RE
    if _CUT_WRIT_OPENS_RE is None:
        from etl.regnalfromdate import NEXT_WRIT_RE
        _CUT_WRIT_OPENS_RE = re.compile(r"(?:^\W{0,3}|[.;:]\s+|\]\s*)(?:"
                                        + NEXT_WRIT_RE.pattern + r")\s")
    return _CUT_WRIT_OPENS_RE


def _holds_another_writ(q: dict) -> bool:
    """Whether a row opens a writ ("Rex ...", at its head or a sentence's
    start) anywhere before the date text it holds."""
    text = _norm(q["entry_text"])
    raw = _norm(q["raw_date_text"])
    at = text.rfind(raw[:max(4, len(raw) // 2)]) if raw else -1
    return bool(_writ_opens_re().search(text[:at] if at > 0 else text))


def _dated_at_a_place(r: dict) -> bool:
    """Whether a cut row's stored date text stands right after "apud X": the
    act's own dating clause, its month misread, never a false day."""
    text = _norm(r["entry_text"])
    raw = _norm(r["raw_date_text"])
    if not raw or not text.endswith(raw):
        return False
    return bool(_CUT_AT_A_PLACE_RE.search(text[:len(text) - len(raw)]))


def _holds_its_own_date(q: dict) -> bool:
    """Whether a dated row's stored date text stands in its own words: the
    parser read it there. A row this pass (or another) gave another row's
    date and date text does not."""
    raw = _norm(q["raw_date_text"])
    return bool(raw) and raw in _norm(q["entry_text"])


def other_half(rows: list[dict], i: int, writs: bool = False
               ) -> tuple[dict | None, str | None]:
    """(the dated other half of row i's charter, None) or (None, why not):
    the row below, or, where that row is itself a cut, the row after it.
    A row walked that holds another charter's opening before its date
    (`_holds_another_charter`) is no other half: its date is that charter's."""
    for k in (1, 2):
        if i + k >= len(rows):
            return None, _CUT_END
        q = rows[i + k]
        if _opens_a_charter(q["entry_text"]):
            return None, _CUT_NEXT_OPENS
        if _holds_another_charter(q):
            return None, _CUT_TWO_CHARTERS
        if writs and _holds_another_writ(q):
            return None, _CUT_TWO_WRITS
        if q["entry_date"]:
            if not _holds_its_own_date(q):
                return None, _CUT_OTHER_NOT_ITS_OWN
            if q["date_confidence"] != "inferred":
                return None, _CUT_OTHER_UNSURE
            if q["regnal_year"] is None or q["mark"] is not None:
                return None, _CUT_OTHER_NO_YEAR
            return q, None
        if not a_cut(q):
            return None, _CUT_NO_OTHER
    return None, _CUT_TWO_CUTS


# A writ's own teste close the parser cut before its month, dated by its own
# words (2026-12-15; asked by default since it was written that night,
# `--cut --without-own-closes` a report refusing them as before). The
# day ends the row ("T. me ipo apd Windes iij. die"), the month opens the row
# below ("Maij. p Justic. Rex ..."), the next writ: the parser put the line
# the month was printed on into the next row. Read on their scans, -02176
# prints "xx. die" / "Sept." and -08237 "xxix. die" / "Apr'." (§12 of
# docs/review/2026-12-14-johns-undated-charters-read.md). The writs either
# side, dated by their own clauses, are the witness to the month and the
# year: a month they refute ("Aug." among writs of 16 and 19 October 1218,
# -07007) or a running head read as one ("Au./? JogANN.", -01309) is
# refused.
CLOSE_NEAR_DAYS = 45      # the frame's reach, as latinday.NEAR_DAYS
CLOSE_ORDER_DAYS = 7      # a writ enrolled a week out of its day's order
CLOSE_REACH_ROWS = 10     # how far either side a writ dated by its own clause is sought
# "in septimana" (a weekly market): `month_of` reads "septim" as Septembris at
# its second letter (Rotuli Chartarum -00707, "j. die i" / "septim.").
_CLOSE_NOT_A_MONTH_RE = re.compile(r"^septim[a-z]*$")
# the word and its first stop ("Maij. ,p Justic." gives "Maij."): the same
# openings `_own_close_month_below` reads, its stop taken lazily
_CLOSE_MONTH_HEAD_RE = re.compile(r"^\W{0,3}([A-Za-z']{2,8})\W{0,2}?[.,]")
_CUT_CLOSE_NO_FRAME = (f"no writ within {CLOSE_REACH_ROWS} rows on one side"
                       " or the other is dated by its own clause, so nothing"
                       " frames its own day")
_CUT_CLOSE_NOT_FRAMED = ("its own day and the month opening the row below"
                         " fall in no one year that the writs either side,"
                         " dated by their own clauses, frame within"
                         f" {CLOSE_NEAR_DAYS} days")
_CUT_CLOSE_YEAR = ("the regnal year counted from its own day is not the one"
                   " the rows either side give it")
_CUT_CLOSE_ANNO = ("etl.regnalfromdate would count another regnal year from"
                   " its own day")
_CUT_CLOSE_NO_DAY = "its own day words read no day"
_CUT_CLOSE_NO_MONTH = ("the row below opens with no month's name (a running"
                       " head read as one, \"septimana\", \"sequenti\")")
_CUT_CLOSE_TWO_ACTS = ("it holds a second act (a writ's opening, \"Mandatum"
                       " est\", or a membrane note, past its own opening):"
                       " the close is the second act's, and the first, whose"
                       " day the row lost, heads the row")
# A running head at the row below's head ("[AN. 7° JOHANN." read "Au./?
# JogANN.", -01309; "[AN. 2° HEN. III."): no month, whatever `month_of` reads
# at the misread "AN".
_CLOSE_HEAD_KING_RE = re.compile(r"J\w{1,3}ANN|HEN\W{0,3}I")
# A second act inside the row, past its own opening: a writ's ("Rex ..." at a
# sentence start, `_writ_opens_re`), a mandate's ("MAND est", -11671) or the
# editors' membrane note between two acts ("Memb. 5.", -11671). -01384 holds
# a Somerset writ whose teste, "T. G. fil Pet.", prints no day, then the
# Essex writ of 6 December 1205: the charters' `_CUT_HOLDS_TWO` shape, read
# by the review of 2026-12-15 in CATMuS's reading of their pages.
_CLOSE_SECOND_ACT_RE = re.compile(
    r"(?<![A-Za-z])(?:Memb\w*\W{0,3}\s*\d|MAND\w*\W{0,3}\s+est|Mandatum\s+est)")
# The class measured on 2026-12-15 (read-only, the served corpus): 12 own
# closes and closes at a place whose month opens the row below, of which 8
# are dated: the frame refuses -07007, a running head -01309, and a second
# act in the row -01384 and -11671 (the review of 2026-12-15).
MAX_CUT_CLOSES = 8


def _month_below(below: dict) -> tuple[int, str] | None:
    """(month, the word as read) where a row opens with a month's name
    ("Maij.", "Sept.", "Api."), the word `_own_close_month_below` reads;
    None for any other opening, and for "septim(ana)"."""
    from etl.aalt.parse_diplomatic import MIN_MONTH_LETTERS, month_of
    m = _CLOSE_MONTH_HEAD_RE.match(_norm(below["entry_text"]))
    if not m:
        return None
    letters = re.sub(r"[^A-Za-z]", "", m.group(1)).lower()
    if _CLOSE_NOT_A_MONTH_RE.match(letters) or _CUT_NOT_A_MONTH_RE.match(letters):
        return None
    if _CLOSE_HEAD_KING_RE.search(_norm(below["entry_text"])[m.end():m.end() + 40]):
        return None
    mo, _verdict, n, _alive = month_of(m.group(1))
    if mo is None or n < MIN_MONTH_LETTERS:
        return None
    return mo, re.sub(r"^\W+", "", m.group(0)).strip()


def _holds_a_second_act(r: dict) -> bool:
    """Whether a row holds a second act past its own opening
    (`CUT_OPENING_CHARS`): a writ's opening, a mandate's, or a membrane
    note."""
    text = _norm(r["entry_text"])
    return any(m.start() > CUT_OPENING_CHARS
               for rx in (_writ_opens_re(), _CLOSE_SECOND_ACT_RE)
               for m in rx.finditer(text))


def _month_lost_in_row(raw: str | None) -> bool:
    """Whether a stored date text holds a day and no month at all: nothing
    but marks after "die", or "die" read twice ("vj. die die")."""
    from etl.aalt.parse_diplomatic import DATE_RE
    m = DATE_RE.search(raw or "")
    if m is None:
        return False
    letters = re.sub(r"[^A-Za-z]", "", m.group(2)).lower()
    return letters in ("", "die")


def _framing(rows: list[dict], i: int) -> tuple[dict | None, dict | None]:
    """The nearest writ above row i and below it, within CLOSE_REACH_ROWS,
    dated by its own clause: `inferred`, its date text in its own words."""
    def near(steps):
        for j in steps:
            q = rows[j]
            if (q["entry_date"] and q["date_confidence"] == "inferred"
                    and _holds_its_own_date(q)):
                return q
        return None
    return (near(range(i - 1, max(-1, i - 1 - CLOSE_REACH_ROWS), -1)),
            near(range(i + 1, min(len(rows), i + 1 + CLOSE_REACH_ROWS))))


def _own_close_date(conn, rows: list[dict], i: int
                    ) -> tuple[list[dict], str | None]:
    """(cells, None) dating row i by its own day and the month opening the
    row below, or ([], why not)."""
    from etl import jdate
    from etl.aalt import reigns
    from etl.aalt.parse_diplomatic import DATE_RE
    from etl.aalt.parse_latin import roman
    from etl import regnalfromdate as rfd
    r = rows[i]
    head = _month_below(rows[i + 1])
    m = DATE_RE.search(r["raw_date_text"] or "")
    day = roman(m.group(1)) if m else None
    if head is None:
        return [], _CUT_CLOSE_NO_MONTH
    if day is None:
        return [], _CUT_CLOSE_NO_DAY
    if _holds_a_second_act(r):
        return [], _CUT_CLOSE_TWO_ACTS
    month, word = head
    above, after = _framing(rows, i)
    if above is None or after is None:
        return [], _CUT_CLOSE_NO_FRAME
    a = jdate.jdn(*jdate.parse_iso(above["entry_date"]))
    b = jdate.jdn(*jdate.parse_iso(after["entry_date"]))
    framed = []
    for y in sorted({int(above["entry_date"][:4]), int(after["entry_date"][:4])}):
        if not jdate.is_valid(y, month, day):
            continue
        d = jdate.jdn(y, month, day)
        if (abs(d - a) <= CLOSE_NEAR_DAYS and abs(d - b) <= CLOSE_NEAR_DAYS
                and a - CLOSE_ORDER_DAYS <= d <= b + CLOSE_ORDER_DAYS):
            framed.append(y)
    if len(framed) != 1:
        return [], _CUT_CLOSE_NOT_FRAMED
    iso = jdate.iso(framed[0], month, day)
    n = reigns.regnal_of_day(r["king"], iso)
    if n is None or n != r["regnal_year"]:
        return [], _CUT_CLOSE_YEAR
    _cls, counted = rfd._judged(conn, dict(r, entry_date=iso,
                                           date_confidence="inferred"))
    if counted != n:
        return [], _CUT_CLOSE_ANNO
    raw = r["raw_date_text"][:m.start(2)].rstrip() + " " + word
    why = (f"the parser cut this writ's own teste close before its month: its"
           f" row ends at its day ({r['raw_date_text']!r}) and the row below,"
           f" {rows[i + 1]['slug']}, the next writ, opens with the month"
           f" ({word!r}); the writs either side, dated by their own clauses"
           f" ({above['slug']} {above['entry_date']}, {after['slug']}"
           f" {after['entry_date']}), frame {iso} within {CLOSE_NEAR_DAYS}"
           f" days, and its regnal year ({n}) is counted from that day")
    return _close_cells(conn, r, iso, month, n, raw, why), None


def _close_cells(conn, r: dict, iso: str, month: int, n: int, raw: str,
                 why: str) -> list[dict]:
    """The cells that give own close `r` the date `iso`, each only where it
    moves: its regnal year counted from the day (marked counted, as
    etl.regnalfromdate counts one, which must count the same)."""
    from etl import refile
    from etl.regnalfromdate import COUNTED, FLAG, has_flag
    moves = [("entry_date", r["entry_date"], iso),
             ("year", r["year"], int(iso[:4])),
             ("month", r["month"], month),
             ("regnal_year", r["regnal_year"], n),
             ("date_confidence", r["date_confidence"], "inferred"),
             ("raw_date_text", r["raw_date_text"], raw)]
    if has_flag(conn):
        moves.append((FLAG, r["mark"], COUNTED))
    return [dict(refile._row("entries", r["id"], r["slug"], col, old, new,
                             why), proposed_by=CUT_PROPOSER)
            for col, old, new in moves if old != new]


def cut_proposals(conn: sqlite3.Connection, got: dict | None = None,
                  pages_for=None, held: dict | None = None,
                  volumes: tuple | None = None,
                  own_closes: bool = True) -> tuple[list[dict], dict]:
    """-> (the cells `apply_cut` would write, {why not: [slugs]}).

    A row of a named volume (`CUT_VOLUMES`) that is `a_cut` takes the date of
    its charter's other half (`other_half`): the row below, which opens no new
    charter and holds the charter's own dating clause, or for a charter cut
    twice the row below that. It takes that date, its year and month, its
    stated regnal year as its own (the mark the rows either side gave it
    cleared), the grade `inferred`, and the date text its other half prints,
    which is the date as the printed calendar gives it for this charter.
    Measured on 2026-12-15 (§9 and §10 of the evidence): 45 charters, of
    which 38 are dated and 7 refused because the row below holds another
    charter's opening before its date (`_CUT_TWO_CHARTERS`), and `-01020`,
    whose date text is its own clause, held by name.

    `volumes` names the volumes asked (default `CUT_VOLUMES` and
    `CUT_WRIT_VOLUMES`, so the gate and `--apply` ask one set); a volume of
    `CUT_WRIT_VOLUMES` is asked with the writs' two guards too
    (`_CUT_OWN_CLOSE`, `_CUT_TWO_WRITS`).

    `got` and `pages_for` are unused: it reads no page."""
    held = CUT_HELD_BY_NAME if held is None else held
    volumes = (CUT_VOLUMES + CUT_WRIT_VOLUMES if volumes is None
               else volumes)
    left: dict = collections.defaultdict(list)
    cells: list[dict] = []
    closes: set = set()
    for code in volumes:
        writs = code in CUT_WRIT_VOLUMES
        rows = _volume_rows(conn, code)
        for i, r in enumerate(rows):
            if not r["is_canonical"] or not a_cut(r):
                continue
            if r["slug"] in held:
                left[_CUT_HELD].append(r["slug"])
                continue
            if _holds_two_charters(r):
                left[_CUT_HOLDS_TWO].append(r["slug"])
                continue
            own = (writs and i + 1 < len(rows)
                   and _own_close_month_below(r, rows[i + 1]))
            at_a_place = not own and _dated_at_a_place(r)
            if (own_closes and writs and i + 1 < len(rows)
                    and (own or (at_a_place
                                 and _month_lost_in_row(r["raw_date_text"])
                                 and _month_below(rows[i + 1]) is not None))):
                got_cells, why = _own_close_date(conn, rows, i)
                if why:
                    left[why].append(r["slug"])
                else:
                    cells.extend(got_cells)
                    closes.add(r["slug"])
                continue
            if own:
                left[_CUT_OWN_CLOSE].append(r["slug"])
                continue
            if at_a_place:
                left[_CUT_PLACE_CLOSE].append(r["slug"])
                continue
            q, why = other_half(rows, i, writs=writs)
            if why:
                left[why].append(r["slug"])
                continue
            cells.extend(_cut_cells(conn, r, q))
    if len(closes) > MAX_CUT_CLOSES:
        raise TooManyCut(
            f"{len(closes)} writs' own closes would be dated by their own"
            f" words and the ceiling is {MAX_CUT_CLOSES}, the class measured"
            " on 2026-12-15. Re-measure it and move MAX_CUT_CLOSES"
            " deliberately.")
    writ_slugs = {c["slug"] for c in cells if c["slug"].startswith(
        tuple(v.replace("/", "-") + "-" for v in CUT_WRIT_VOLUMES))
        and c["slug"] not in closes}
    if len(writ_slugs) > MAX_CUT_WRITS:
        raise TooManyCut(
            f"{len(writ_slugs)} writs cut in two would be dated and the"
            f" ceiling is {MAX_CUT_WRITS}, the class read on 2026-12-15."
            " Re-measure it and move MAX_CUT_WRITS deliberately.")
    moved = len({c["slug"] for c in cells}) - len(writ_slugs) - len(closes)
    if moved > MAX_CUT:
        raise TooManyCut(
            f"{moved} charters cut in two would be dated and the ceiling is"
            f" {MAX_CUT}, the class measured on 2026-12-15. Exceeding it"
            " means the corpus or this pass has changed meaning; re-measure"
            " it and move MAX_CUT deliberately rather than dating the"
            " difference in silence.")
    return cells, left


class TooManyCut(RuntimeError):
    """More charters cut in two would be dated than the class measured."""


def _cut_cells(conn, r: dict, q: dict) -> list[dict]:
    """The cells that give cut row `r` its other half `q`'s date, each only
    where it moves."""
    from etl import refile
    from etl.regnalfromdate import FLAG, has_flag
    kind = ("writ" if r["slug"].startswith(tuple(
        v.replace("/", "-") + "-" for v in CUT_WRIT_VOLUMES)) else "charter")
    why = (f"the parser cut this {kind} in two at a false day in its body"
           f" ({r['raw_date_text']!r}); {q['slug']}, below it, is its other"
           f" half, opening no new {kind}, and prints the {kind}'s own"
           f" date ({q['raw_date_text']!r}: {q['entry_date']}, regnal year"
           f" {q['regnal_year']} stated)")
    moves = [("entry_date", r["entry_date"], q["entry_date"]),
             ("year", r["year"], q["year"]),
             ("month", r["month"], q["month"]),
             ("regnal_year", r["regnal_year"], q["regnal_year"]),
             ("date_confidence", r["date_confidence"], "inferred"),
             ("raw_date_text", r["raw_date_text"], q["raw_date_text"])]
    if has_flag(conn):
        moves.append((FLAG, r["mark"], None))
    return [dict(refile._row("entries", r["id"], r["slug"], col, old, new,
                             why), proposed_by=CUT_PROPOSER)
            for col, old, new in moves if old != new]


def apply_cut(conn: sqlite3.Connection, cells: list[dict],
              path: str | None = None, write: bool = True,
              unread: set | None = None) -> int:
    """Write the cells, every original on disk first. -> cells written.
    `apply_dorse`'s contract, with its own ledger: no page is read, so
    nothing is ever unread."""
    from etl import refile
    return refile.write_cells(conn, cells, path or CUT_LEDGER,
                              decided_by=CUT_PROPOSER,
                              withdrawn=CUT_WITHDRAWN,
                              undo="--cut --revert", write=write,
                              keep=frozenset(unread or ()),
                              owner=CUT_PROPOSER)


def revert_cut(conn: sqlite3.Connection,
               path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original this pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or CUT_LEDGER, owner=CUT_PROPOSER)


def cut_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry this pass's ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or CUT_LEDGER)


def read_ledger(path: str = LEDGER) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def save_ledger(rows: list[dict], path: str = LEDGER) -> int:
    """Write exactly these rows. For a caller that already holds the file.

    Kept apart from `write_ledger`, and `etl/headrefusal.py` records the bug
    the split fixes: `revert` holds the file's own rows with their status put
    back to `proposed`, and pushing them through the merge made the merge do
    its job -- keep the `acted` row it found on disk -- and throw the reverted
    status away. The next `--revert` would then have reverted rows that were
    already their originals."""
    rows = sorted(rows, key=lambda p: (p["volume_code"], int(p["entry_id"])))
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)
    os.replace(tmp, path)
    return len(rows)


def write_ledger(rows: list[dict], path: str = LEDGER) -> int:
    """Every original, before anything is written to the corpus.

    Merges rather than overwrites where a row is already `acted`: the point of
    the file is that the value it holds is the one the corpus had BEFORE this
    pass, and re-deriving it from a corpus this pass has already changed would
    record the new value as the old one and make the revert a no-op.

    A row nothing proposes any more is `withdrawn` rather than dropped, which
    is decision 6 in the annotation layer: a ledger that only ever adds cannot
    notice that its own verdict has changed."""
    have = {r["slug"]: r for r in read_ledger(path)}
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
                prev["note"] = ("no longer proposed: the rule no longer"
                                " corrects this entry by one year")
            out.append(prev)
    return save_ledger(out, path)


def _recoverable(conn: sqlite3.Connection, rows: list[dict]) -> list[str]:
    """Rows whose recorded original no longer matches the corpus.

    Checked BEFORE the write, not after: a ledger that disagrees with the
    corpus cannot undo the corpus, and that is the whole warrant for writing
    at all."""
    bad = []
    for r in rows:
        got = conn.execute("SELECT entry_date, year FROM entries WHERE id=?",
                           (int(r["entry_id"]),)).fetchone()
        if got is None:
            bad.append(f"{r['slug']}: no such entry")
            continue
        want = (r["old_entry_date"], str(r["old_year"]))
        have = (got[0], str(got[1]))
        if want != have:
            bad.append(f"{r['slug']}: ledger says {want}, corpus has {have}")
    return bad


def apply_turnover(conn: sqlite3.Connection, rows: list[dict],
                   path: str = LEDGER,
                   decided_by: str = PROPOSER) -> int:
    """Re-date the `proposed` rows, and nothing else. Two columns, no more.

    `regnal_year` is deliberately not in the UPDATE: it is the evidence this
    repair stands on, the entry's own printed statement about itself, and a
    pass that rewrote it could not be checked against it afterwards.
    `date_confidence` is not either -- see the module docstring.

    An `acted` row is never re-applied: it is live, and `--revert` is the only
    way out of it."""
    todo = [r for r in rows if r.get("status") == "proposed"]
    if not todo:
        return 0
    bad = _recoverable(conn, todo)
    if bad:
        raise RuntimeError(
            f"{len(bad)} of {len(todo)} rows record an original the corpus no"
            " longer has, so this could not be undone. Refusing to write:\n  "
            + "\n  ".join(bad[:10]))
    for r in todo:
        conn.execute("UPDATE entries SET entry_date=?, year=? WHERE id=?",
                     (r["new_entry_date"], int(r["new_year"]),
                      int(r["entry_id"])))
        r["status"] = "acted"
        r["decided_by"] = decided_by
    conn.commit()
    save_ledger(rows, path)
    return len(todo)


def revert(conn: sqlite3.Connection, rows: list[dict],
           path: str = LEDGER) -> int:
    """Put every `acted` row's original date back. The only way out."""
    todo = [r for r in rows if r.get("status") == "acted"]
    for r in todo:
        conn.execute("UPDATE entries SET entry_date=?, year=? WHERE id=?",
                     (r["old_entry_date"], int(r["old_year"]),
                      int(r["entry_id"])))
        r["status"] = "proposed"
        r["decided_by"] = ""
    conn.commit()
    save_ledger(rows, path)
    return len(todo)


COMPANIONS = """
A date repair alone is what made four volumes advertise a stale span on
2026-09-29. Run these next, in this order:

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
  and re-derive the volume aggregates (etl.db.recount_stored_totals +
  stamp_corpus), because 17,032 moved dates move volume spans with them.
  The bands were missing from this list until 2026-10-01, when rebuilding
  them moved 324 persons' bands (see etl.regnalmisread's COMPANIONS).
"""


def _report(got: dict, rows: list[dict]) -> None:
    """What this run found, and how much of the corpus it saw finding it."""
    seen = got["seen"]
    print("what the rule was asked, and what it said")
    for k in ("volumes walked", "rows offered to the rule", "rule says agree",
              "rule says corrected", "rule says contradicted",
              "rule says refused"):
        print(f"  {seen[k]:>9,}  {k}")
    print(f"\nof the {seen['rule says corrected']:,} the rule would correct,"
          f" this pass acts on {len(rows):,}"
          f" in {got['volumes']} volumes")
    for why, slugs in sorted(got["left"].items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {slugs[0]}")
    if not rows:
        print("\nnothing to re-date: every turnover error already carries the"
              " year its own regnal year implies")
        return
    by_verdict = collections.Counter(r["span_verdict"] for r in rows)
    print("\nwhat the page PDFs' printed years say (etl.printed_spans, which"
          " never reads an entry)")
    for v, n in by_verdict.most_common():
        print(f"  {n:>9,}  {v}")
    by_vol = collections.Counter(r["volume_code"] for r in rows)
    print(f"\nworst volumes of the {len(by_vol)}")
    for v, n in by_vol.most_common(10):
        print(f"  {n:>9,}  {v}")
    conf = collections.Counter(r["date_confidence"] for r in rows)
    print(f"\ndate_confidence, untouched by this pass: "
          + ", ".join(f"{k} {n:,}" for k, n in conf.most_common()))


def _report_reach(conn: sqlite3.Connection, got: dict, cells: list[dict] | None,
                  left: dict) -> None:
    """The reach: what the arithmetic and the reign guard let through, and
    what the pages then said. Every refused entry is printed by NAME, because
    a count alone left the 67 of 2026-10-02 recorded nowhere a later pass
    could read them from."""
    reach = got["reach"]
    print(f"\nthe reach: {_plural(len(reach), 'entry', 'entries')} a year"
          " early at a turnover the walk above could not act on, whose reign"
          " their volume prints")
    for kind, n in collections.Counter(c["kind"] for c in reach).most_common():
        print(f"  {n:>9,}  {kind}")
    by_vol = collections.Counter((c["volume_code"], c["filed"], c["reign"])
                                 for c in reach)
    for (vol, filed, reign), n in by_vol.most_common():
        print(f"  {n:>9,}  {vol}  filed {filed}, arithmetic of {reign}")
    if cells is None:
        print("  no page was read (pass --reach to read them from the cache)")
        return
    reached = {c["slug"] for c in cells}
    pages = {(c["volume_code"], c["slug"]) for c in reach if c["slug"] in reached}
    print(f"\n  their own page prints the year their regnal number gives"
          f" them: {_plural(len(reached), 'entry', 'entries')} in"
          f" {_plural(len({v for v, _ in pages}), 'volume', 'volumes')}"
          f" ({len(cells):,} cells)")
    named = {c["slug"]: c for c in reach}
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        for s in slugs:
            c = named.get(s)
            if c:
                print(f"            {s}  {c['old_entry_date']}  regnal"
                      f" {c['regnal_year']} {c['reign']} (filed {c['filed']})")
    # And the ones the reach's own guards refused before any page was read,
    # by name too: the landing review found the 13 the reign guard refused
    # named nowhere --reach prints, so "364 left, every one by name" was
    # true of 351.
    guarded = [(why, got["left"][why]) for why in _REACH_GUARDS
               if got["left"].get(why)]
    if not guarded:
        return
    held = {}
    for _why, slugs in guarded:
        for i in range(0, len(slugs), 900):
            chunk = slugs[i:i + 900]
            held.update((r[0], r[1:]) for r in conn.execute(
                "SELECT e.slug, e.entry_date, e.regnal_year, m.short_code"
                " FROM entries e LEFT JOIN monarchs m ON m.id = e.monarch_id"
                f" WHERE e.slug IN ({','.join('?' * len(chunk))})", chunk))
    for why, slugs in guarded:
        print(f"  LEFT {len(slugs):>6,}  {why}")
        for s in slugs:
            date, regnal, reign = held.get(s, (None, None, None))
            print(f"            {s}  {date}  regnal {regnal} {reign}"
                  "  (refused before its page was read)")


def _report_misread(conn: sqlite3.Connection, got: dict,
                    cells: list[dict] | None, left: dict) -> None:
    """The reign pass: what the reign guard admitted, by volume, and what the
    pages then said, every refused row printed by NAME."""
    cands = got["reign"]
    print(f"\nthe reign: {_plural(len(cands), 'entry', 'entries')} filed"
          " under the predecessor of their volume's reign after the volume"
          " had printed its own")
    by_vol = collections.Counter((c["volume_code"], c["filed"],
                                  c["vol_reign"]) for c in cands)
    for (vol, filed, reign), n in by_vol.most_common():
        print(f"  {n:>9,}  {vol}  filed {filed}, a calendar of {reign}")
    if cells is None:
        return
    reached = {c["slug"] for c in cells}
    print(f"\n  their own page prints the year their volume's reign gives"
          f" them: {_plural(len(reached), 'entry', 'entries')} in"
          f" {_plural(len({c['volume_code'] for c in cands if c['slug'] in reached}), 'volume', 'volumes')}"
          f" ({len(cells):,} cells)")
    named = {c["slug"]: c for c in cands}
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  LEFT {len(slugs):>6,}  {why}")
        for s in slugs:
            c = named.get(s)
            print(f"            {s}" + (
                f"  {c['old_entry_date']}  regnal {c['regnal_year']}"
                f" (filed {c['filed']}, would be {c['new_entry_date']})"
                if c else ""))


def _report_range(conn: sqlite3.Connection, got: dict,
                  cells: list[dict], left: dict) -> None:
    """What `--range` would re-date, and every act it left, by reason."""
    slugs = sorted({c["slug"] for c in cells})
    print(f"acts under a printed range head that their own page dates by an"
          f" earlier number of it: {len(slugs):,} ({len(cells):,} cells)")
    for slug in slugs[:5]:
        print(f"  {slug}")
    from etl import regnalmisread
    unasked = (regnalmisread._HELD_NO_PAGE, regnalmisread._HELD_NOT_READ)
    for why, rows in sorted(left.items(), key=lambda kv: -len(kv[1])):
        if why not in unasked:
            print(f"  left {len(rows):,}: {why}. First: {rows[0]}")
    for why in unasked:
        if left.get(why):
            print(f"  not asked {len(left[why]):,}: {why}")


def _report_threes(conn: sqlite3.Connection, got: dict,
                   cells: list[dict], left: dict) -> None:
    """What `--threes` would write, by the number read and the number it
    becomes, and every row it left, by reason."""
    slugs = sorted({c["slug"] for c in cells})
    print(f"rows under a single head whose 8s, read as the 3s the book"
          f" prints, give the regnal year the day they carry falls in:"
          f" {len(slugs):,} ({len(cells):,} cells)")
    by = collections.Counter((c["slug"].rsplit("-", 1)[0], c["old"], c["new"])
                             for c in cells)
    for (vol, old, new), n in sorted(by.items()):
        print(f"  {n:5,}  {vol}  {old} -> {new}")
    from etl import regnalmisread
    unasked = (regnalmisread._HELD_NO_PAGE, regnalmisread._HELD_NOT_READ)
    for why, rows in sorted(left.items(), key=lambda kv: -len(kv[1])):
        if why not in unasked:
            print(f"  left {len(rows):,}: {why}. Each: {', '.join(rows)}"
                  if len(rows) <= 12 else
                  f"  left {len(rows):,}: {why}. First: {rows[0]}")
    for why in unasked:
        if left.get(why):
            print(f"  not asked {len(left[why]):,}: {why}. First:"
                  f" {left[why][0]}")


def _report_one_digit(conn: sqlite3.Connection, got: dict,
                      cells: list[dict], left: dict) -> None:
    """What `--one-digit` would write, by the number read and the digit it
    becomes, and every row it left, by reason."""
    slugs = sorted({c["slug"] for c in cells})
    print(f"rows under a head printing one digit the TSV read as two, read"
          f" on its scan (heads_seen.csv), whose day gives that digit:"
          f" {len(slugs):,} ({len(cells):,} cells)")
    by = collections.Counter((c["slug"].rsplit("-", 1)[0], c["old"], c["new"])
                             for c in cells)
    for (vol, old, new), n in sorted(by.items()):
        print(f"  {n:5,}  {vol}  {old} -> {new}")
    from etl import regnalmisread
    unasked = (regnalmisread._HELD_NO_PAGE, regnalmisread._HELD_NOT_READ)
    for why, rows in sorted(left.items(), key=lambda kv: -len(kv[1])):
        if why not in unasked:
            print(f"  left {len(rows):,}: {why}. Each: {', '.join(rows)}"
                  if len(rows) <= 12 else
                  f"  left {len(rows):,}: {why}. First: {rows[0]}")
    for why in unasked:
        if left.get(why):
            print(f"  not asked {len(left[why]):,}: {why}. First:"
                  f" {left[why][0]}")


def _report_iowa(conn: sqlite3.Connection, got: dict,
                 cells: list[dict], left: dict) -> None:
    """What `--iowa` would re-date, and every row it left, by reason."""
    slugs = sorted({c["slug"] for c in cells})
    print(f"dated Iowa rows their own page, read on its PDF, re-dates by the"
          f" number its head prints: {len(slugs):,} ({len(cells):,} cells)")
    for slug in slugs[:5]:
        print(f"  {slug}")
    from etl import regnalmisread
    for why, rows in sorted(left.items(), key=lambda kv: -len(kv[1])):
        if why != regnalmisread._IOWA_NO_TEXT:
            print(f"  left {len(rows):,}: {why}. Each: {', '.join(rows)}"
                  if len(rows) <= 12 else
                  f"  left {len(rows):,}: {why}. First: {rows[0]}")
    if left.get(regnalmisread._IOWA_NO_TEXT):
        print(f"  not asked {len(left[regnalmisread._IOWA_NO_TEXT]):,}:"
              f" {regnalmisread._IOWA_NO_TEXT}")


def _report_iowa_day(conn: sqlite3.Connection, got: dict,
                     cells: list[dict], left: dict) -> None:
    """What `--iowa-day` would give its own day, and every read row it left,
    by reason."""
    slugs = sorted({c["slug"] for c in cells})
    print(f"dated Iowa rows given the day printed beside them, read on the"
          f" scan: {len(slugs):,} ({len(cells):,} cells)")
    for slug in slugs:
        moves = ", ".join(f"{c['column']} {c['old']!r} -> {c['new']!r}"
                          for c in cells if c["slug"] == slug)
        print(f"  {slug}: {moves}")
    for why, rows in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  left {len(rows):,}: {why}. Each: {', '.join(rows)}"
              if len(rows) <= 12 else
              f"  left {len(rows):,}: {why}. First: {rows[0]}")


def _report_ascension(conn: sqlite3.Connection, got: dict,
                      cells: list[dict], left: dict) -> None:
    """What `--ascension` would date, and every act it asked and left."""
    by: dict = collections.defaultdict(list)
    for c in cells:
        by[c["slug"]].append(c)
    asked = len(by) + sum(len(v) for v in left.values())
    undated = sum(any(c["column"] == "entry_date" and not c["old"]
                      for c in cs) for cs in by.values())
    print(f"John's acts asked: {asked:,}; given a date: {undated:,};"
          f" re-dated: {len(by) - undated:,} ({len(cells):,} cells)")
    for slug, cs in sorted(by.items()):
        print(f"  {slug}: " + ", ".join(
            f"{c['column']} {c['old']!r} -> {c['new']!r}" for c in cs))
    for why, rows in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  left {len(rows):,}: {why}. "
              + (f"Each: {', '.join(rows)}" if len(rows) <= 20
                 else f"First: {rows[0]}"))


def _report_dorse(conn: sqlite3.Connection, got: dict,
                  cells: list[dict], left: dict) -> None:
    """What `--dorse` would date, and every row it asked and left."""
    by: dict = collections.defaultdict(list)
    for c in cells:
        by[c["slug"]].append(c)
    asked = len(by) + sum(len(v) for v in left.values())
    undated = sum(any(c["column"] == "entry_date" and not c["old"]
                      for c in cs) for cs in by.values())
    print(f"dorse rows graded uncertain, asked: {asked:,}; given a date:"
          f" {undated:,}; re-dated: {len(by) - undated:,} ({len(cells):,}"
          " cells)")
    for slug, cs in sorted(by.items()):
        print(f"  {slug}: " + ", ".join(
            f"{c['column']} {c['old']!r} -> {c['new']!r}" for c in cs))
    for why, rows in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  left {len(rows):,}: {why}. "
              + (f"Each: {', '.join(rows)}" if len(rows) <= 20
                 else f"First: {rows[0]}"))


def _report_cut(conn: sqlite3.Connection, got: dict,
                cells: list[dict], left: dict) -> None:
    """What `--cut` would date, and every cut it asked and left."""
    by: dict = collections.defaultdict(list)
    for c in cells:
        by[c["slug"]].append(c)
    asked = len(by) + sum(len(v) for v in left.values())
    own = {c["slug"] for c in cells if c["why"].startswith(
        "the parser cut this writ's own teste close")}
    print(f"charters and writs cut in two at a false day, and writs' own"
          f" closes cut before their month, asked: {asked:,}; given their"
          f" other half's date: {len(by) - len(own):,}; dated by their own"
          f" day and the month opening the row below: {len(own):,}"
          f" ({len(cells):,} cells)")
    for slug, cs in sorted(by.items()):
        print(f"  {slug}: " + ", ".join(
            f"{c['column']} {c['old']!r} -> {c['new']!r}" for c in cs))
    for why, rows in sorted(left.items(), key=lambda kv: -len(kv[1])):
        print(f"  left {len(rows):,}: {why}. "
              + (f"Each: {', '.join(rows)}" if len(rows) <= 20
                 else f"First: {rows[0]}"))


def _plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


USAGE = """usage: python3 -m etl.regnalturnover <db> [--write-ledger|--apply|--revert]
       python3 -m etl.regnalturnover <db> --reach [--write-ledger|--apply|--revert] [--cache DIR] [--ledger CSV]
       python3 -m etl.regnalturnover <db> --reign [--write-ledger|--apply|--revert] [--cache DIR] [--ledger CSV]
       python3 -m etl.regnalturnover <db> --range [--write-ledger|--apply|--revert] [--cache DIR] [--ledger CSV] [--volume IDENT ...]
       python3 -m etl.regnalturnover <db> --iowa [--write-ledger|--apply|--revert] [--texts DIR] [--ledger CSV] [--volume CODE ...]
       python3 -m etl.regnalturnover <db> --threes [--write-ledger|--apply|--revert] [--cache DIR] [--ledger CSV] [--volume IDENT ...]
       python3 -m etl.regnalturnover <db> --one-digit [--write-ledger|--apply|--revert] [--cache DIR] [--ledger CSV] [--volume IDENT ...]
       python3 -m etl.regnalturnover <db> --ascension [--write-ledger|--apply|--revert] [--ledger CSV]
       python3 -m etl.regnalturnover <db> --dorse [--write-ledger|--apply|--revert] [--ledger CSV]
       python3 -m etl.regnalturnover <db> --cut [--write-ledger|--apply|--revert] [--ledger CSV] [--without-writs|--without-own-closes]

Re-dates the entries that are exactly one year early at their own regnal
turnover, by calling etl.aalt.reader.settle_regnal_years -- the ingest-time
rule -- on the rows that already exist. With --reach, re-dates the two shapes
of the same fault that walk cannot stand on -- a first year filed under the
predecessor, and a reign its volume prints beside its majority king's --
where the entry's own page, read from the Tesseract cache in --cache, prints
the year the arithmetic gives. With --reign, refiles under its volume's
reign an entry filed under that reign's predecessor after the volume had
printed its own -- a head that misread the reign -- and re-dates it by its
volume's reign, where its own page prints that year. With --range,
re-dates an act its running head dates by the second number of a printed
range (`26—27 HENRY III.`) where its own page prints the year an earlier
number gives it. With --iowa, re-dates a dated Iowa row its running head
misdated (`14` for `44 HENRY III.`, `12—14` read by its second number) where
its own page, read on its PDF (iowa_heads_seen.csv), prints the year the
number its head prints gives it (on a page printing two years, the year in
force at its own first line, iowa_rows_seen.csv). With --threes, gives a
row stating a number its reign never had (`88` for `33 HENRY III.`) the
reading of that number with one or more of its 8s a 3, where its own page
prints one year, the row carries it, and its own day falls in that regnal
year. With --one-digit, gives a row stating a two-figure number its reign
never had (`38` for `3 EDWARD II.`) the one digit its head prints, read on
its scan (heads_seen.csv), where that digit is one of the two read, the
head's box is one digit wide, its own page prints one year the row carries,
and its own day falls in that regnal year. With --ascension, re-dates John's
acts whose day falls in two calendar years of one regnal year (his years ran
Ascension to Ascension, 16 John from 8 May 1214 to 27 May 1215), by the
roll's own order; a fragment the editors give to another year's roll, by the
same writs there; and the acts whose day was read on the scan
(john_days_seen.csv), an undated one only where its roll stands by the year
too. With --dorse, re-dates the dorse rows of Rotuli Litterarum Clausarum I a
reading of their scan graded uncertain a year late (sequence_marks.csv), and
an undated row between two of them, where the dated face of their own
membrane (120 days or less, its middle within 45 days) names the year before:
the grade lifted, the regnal year counted from the new day. Where a confirmed
reading of the scan (dorse_membranes_seen.csv) names the membrane the note over
a row's dated act prints and that membrane's face, it asks that face instead
of the rows holding the corpus's number. With --cut, dates
an undated charter of the Rotuli Chartarum, or writ of Rotuli Litterarum
Clausarum I and II, the parser cut in two at a false day in its body by its
other half, the row below, which opens no new charter or writ and prints its
own date, and a writ's own teste close the parser cut before its month by its
own day and the month opening the row below, where the writs either side
frame the day. Reports and writes nothing unless told to.
"""


def _modes() -> dict:
    """The page-witnessed passes, by their flag: everything that differs
    between them, so one command body serves them all and a fault the review
    of one finds is fixed in the others by the same edit."""
    return {
        "--reach": dict(ledger=REACH_LEDGER, key="reach",
                        revert=revert_reach, proposals=reach_proposals,
                        apply=apply_reach, unread=unread_of,
                        held=reach_held, report=_report_reach,
                        verb="re-dated"),
        "--reign": dict(ledger=MISREAD_LEDGER, key="reign",
                        revert=revert_misread, proposals=misread_proposals,
                        apply=apply_misread, unread=misread_unread_of,
                        held=misread_held, report=_report_misread,
                        verb="refiled and re-dated"),
        "--range": dict(ledger=RANGE_LEDGER, key="range",
                        revert=revert_range, proposals=range_proposals,
                        apply=apply_range, unread=range_unread_of,
                        held=range_held, report=_report_range,
                        verb="re-dated"),
        "--iowa": dict(ledger=IOWA_LEDGER, key="iowa",
                       revert=revert_iowa, proposals=iowa_proposals,
                       apply=apply_iowa, unread=iowa_unread_of,
                       held=iowa_held, report=_report_iowa,
                       verb="re-dated"),
        "--iowa-day": dict(ledger=IOWA_DAY_LEDGER, key="iowa_day",
                           revert=revert_iowa_day,
                           proposals=iowa_day_proposals,
                           apply=apply_iowa_day, unread=lambda left: set(),
                           held=iowa_day_held, report=_report_iowa_day,
                           verb="gave the day printed beside them to",
                           companions=COMPANIONS_IOWA_DAY),
        "--ascension": dict(ledger=ASCENSION_LEDGER, key="ascension",
                            revert=revert_ascension,
                            proposals=ascension_proposals,
                            apply=apply_ascension, unread=lambda left: set(),
                            held=ascension_held, report=_report_ascension,
                            verb="re-dated",
                            companions=COMPANIONS_IOWA_DAY),
        "--dorse": dict(ledger=DORSE_LEDGER, key="dorse",
                        revert=revert_dorse, proposals=dorse_proposals,
                        apply=apply_dorse, unread=lambda left: set(),
                        held=dorse_held, report=_report_dorse,
                        verb="re-dated",
                        companions=COMPANIONS_IOWA_DAY),
        "--cut": dict(ledger=CUT_LEDGER, key="cut",
                      revert=revert_cut, proposals=cut_proposals,
                      apply=apply_cut, unread=lambda left: set(),
                      held=cut_held, report=_report_cut,
                      verb="gave their other half's date, or their own"
                           " close's, to",
                      companions=COMPANIONS_IOWA_DAY),
        "--threes": dict(ledger=THREES_LEDGER, key="threes",
                         revert=revert_threes, proposals=threes_proposals,
                         apply=apply_threes, unread=range_unread_of,
                         held=threes_held, report=_report_threes,
                         verb="gave the regnal year their day falls in to"),
        "--one-digit": dict(ledger=ONE_DIGIT_LEDGER, key="one_digit",
                            revert=revert_one_digit,
                            proposals=one_digit_proposals,
                            apply=apply_one_digit, unread=range_unread_of,
                            held=one_digit_held, report=_report_one_digit,
                            verb="gave the one digit their head prints to"),
    }


def _reach_main(conn: sqlite3.Connection, args, flag: str = "--reach") -> int:
    """`--reach`, `--reign`, `--range`, `--iowa`, `--threes` or
    `--one-digit`. Exit 0 only
    when the command did what it is named for."""
    from etl.aalt import ocr_tesseract
    mode = _modes()[flag]
    path = args.ledger or mode["ledger"]
    if args.revert:
        try:
            n, skipped = mode["revert"](conn, path)
        except (RuntimeError, ValueError) as exc:
            print(f"etl.regnalturnover: {exc}", file=sys.stderr)
            return 1
        print(f"{n:,} originals put back from {path}")
        for line in skipped:
            print(f"  left alone  {line}")
        if n:
            print(mode.get("companions")
                  or (COMPANIONS_THREES if flag in _ONLY_REGNAL
                      else COMPANIONS_REACH))
        if skipped or not n:
            print("etl.regnalturnover: "
                  + (f"{_plural(len(skipped), 'row was', 'rows were')} moved"
                     " by a later pass and left as it wrote them" if skipped
                     else f"nothing to put back: no row of {path} is acted on"
                          " this corpus"), file=sys.stderr)
            return 1
        return 0
    if flag in ("--iowa-day", "--ascension", "--dorse", "--cut"):
        # They read the recorded readings and the corpus, never a page.
        try:
            if getattr(args, "without_writs", False):
                cells, left = mode["proposals"](conn, volumes=CUT_VOLUMES)
            elif getattr(args, "without_own_closes", False):
                cells, left = mode["proposals"](conn, own_closes=False)
            else:
                cells, left = mode["proposals"](conn)
        except (TooManyDorse, TooManyCut) as exc:
            print(f"etl.regnalturnover: {exc}", file=sys.stderr)
            return 1
        except (IowaHeadsUnreadable, JohnDaysUnreadable) as exc:
            print(f"etl.regnalturnover: {exc}", file=sys.stderr)
            return 2
        return _reach_write(conn, args, flag, mode, path, None, cells, left)
    if flag == "--iowa":
        from etl import regnalmisread
        only = set(args.volume or ())
        texts = args.texts or regnalmisread.IOWA_TEXTS
        try:
            cells, left = mode["proposals"](
                conn, None,
                lambda code: (regnalmisread.iowa_text(code, texts)
                              if not only or code in only else None))
        except IowaHeadsUnreadable as exc:
            print(f"etl.regnalturnover: {exc}", file=sys.stderr)
            return 2
        if not cells and left.get(regnalmisread._IOWA_NO_TEXT) and not only:
            print(f"etl.regnalturnover: no Iowa text is at {texts}, so no"
                  f" page can be read and every entry would be left for want"
                  f" of one. Pass --texts <the main checkout's"
                  f" data/aalt/texts/calendar_of_patent_rolls>. Nothing was"
                  f" read or written.", file=sys.stderr)
            return 2
        return _reach_write(conn, args, flag, mode, path, None, cells, left)
    if not _holds_a_page(args.cache):
        # Every worktree is this case: data/aalt/tess_cache is a symlink into
        # the main checkout's ignored tess_cache.nosync, and dangles there.
        print(f"etl.regnalturnover: there is no page in a Tesseract cache at"
              f" {args.cache}, so none can be read and every entry would be"
              f" left for want of one. Pass --cache <the main checkout's"
              f" data/aalt/tess_cache>. Nothing was read or written.",
              file=sys.stderr)
        return 2
    got = (survey(conn) if flag not in ("--range", "--threes", "--one-digit")
           else None)
    if got is not None:
        proposals(conn, got)                # the walk saw the corpus at all
    only = set(args.volume or ())
    # A volume not named is not asked: its rows are left for want of a page
    # (`_HELD_NO_PAGE`), so its ledger rows are kept and never withdrawn.
    extra = {}
    if flag == "--range":
        # The same pages with each word's top and height, for the entries
        # the parser in Tesseract's order does not hold (range_proposals).
        extra["positioned_for"] = lambda ident: (
            ocr_tesseract.cached_pages(ident, args.cache, tops=True)
            if not only or ident in only else None)
    try:
        cells, left = mode["proposals"](
            conn, got,
            lambda ident: (ocr_tesseract.cached_pages(ident, args.cache)
                           if not only or ident in only else None),
            **extra)
    except HeadsSeenUnreadable as exc:
        print(f"etl.regnalturnover: {exc}. Nothing was read or written.",
              file=sys.stderr)
        return 2
    return _reach_write(conn, args, flag, mode, path, got, cells, left)


def _reach_write(conn: sqlite3.Connection, args, flag: str, mode: dict,
                 path: str, got, cells: list[dict], left: dict) -> int:
    """Report, and with --write-ledger or --apply write: the shared tail of
    every page-witnessed pass."""
    mode["report"](conn, got, cells, left)
    if not (args.write_ledger or args.apply):
        return 0
    try:
        n = mode["apply"](conn, cells, path, write=args.apply,
                          unread=mode["unread"](left))
    except (RuntimeError, ValueError) as exc:
        print(f"etl.regnalturnover: {exc}", file=sys.stderr)
        return 1
    if not args.apply:
        print(f"\nledger: every original of"
              f" {_plural(len({c['slug'] for c in cells}), 'entry', 'entries')}"
              f" at {path}; nothing written")
        return 0
    held = mode["held"](conn, path)
    print(f"\n{mode['verb']}"
          f" {_plural(len({c['slug'] for c in cells}), 'entry', 'entries')}"
          f" ({n:,} cells); the ledger at {path} settles"
          f" {held['entries']:,} entries this corpus holds, and it holds"
          f" {len(held['written']):,} of them as written")
    if held["unwritten"] or held["drifted"]:
        # The gate names this command as its repair, so it may not exit 0
        # over a corpus it has left as the gate would fail it.
        print(f"etl.regnalturnover: NOT reached: {len(held['unwritten'])}"
              f" settled entries still carry their old date and"
              f" {len(held['drifted'])} carry a third value; first:"
              f" {(held['unwritten'] + held['drifted'])[0]}. Run it on the"
              f" machine holding its pages, or {flag} --revert"
              " first if a later pass moved them", file=sys.stderr)
        return 1
    if n:
        print(mode.get("companions")
              or (COMPANIONS_THREES if flag in _ONLY_REGNAL
                  else COMPANIONS_REACH))
    return 0


# The passes that move only `regnal_year`, whose companions are the threes'.
_ONLY_REGNAL = ("--threes", "--one-digit")


COMPANIONS_THREES = """
Only regnal_year moved; no date, year or king. Run these next:

    python3 -m etl.refile <db>                  # report: must refile 0
    python3 -m etl.sequence <db>                # report: a refused row whose
                                                # neighbours' misread numbers
                                                # vouched for it may now stand
                                                # out of sequence; read it on
                                                # its scan, then --only by name
    python3 -m etl.precompute <db> --only facets
    python3 -m etl.collapsedday <db> --cache <tess_cache> --workers 2
                                                # report, the day gate: a row
                                                # given its regnal year or date
                                                # may now take the day printed
                                                # beside it (76 acts, 30 Nov
                                                # 2026); read each on its crop
                                                # before --apply
  and etl.db.recount_stored_totals + stamp_corpus.
"""


COMPANIONS_IOWA_DAY = """
Days, months, years and regnal years moved; no king. Run these next:

    python3 -m etl.refile <db>                  # report: must refile 0
    python3 -m etl.sequence <db>                # a REPORT only, never a bare
                                                # --apply: its to-mark set
                                                # holds right rows; compare it
                                                # with the set before
    python3 -m etl.precompute <db> --only facets
    python3 -m etl.personconflation <db> --lives-only   # the lifetime bands
  and etl.db.recount_stored_totals + stamp_corpus.
"""


COMPANIONS_REACH = """
Dates moved and some entries changed king. Run these next, in this order:

    python3 -m etl.refile <db>                  # report: must refile 0
    python3 -m etl.sequence <db> --apply        # dates out of enrolment order
    python3 -m etl.precompute <db>              # the decade and king facets
    python3 -m etl.personconflation <db> --lives-only   # the lifetime bands
    python3 -m etl.collapsedday <db> --cache <tess_cache> --workers 2
                                                # report, the day gate: a row
                                                # given its regnal year or date
                                                # may now take the day printed
                                                # beside it (76 acts, 30 Nov
                                                # 2026); read each on its crop
                                                # before --apply
  and re-derive the volume aggregates (etl.db.recount_stored_totals +
  stamp_corpus): a first year re-dated out of a volume's opening January
  moves the span the volume advertises.
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.regnalturnover", usage=USAGE,
                                 add_help=True)
    ap.add_argument("db", help="the database to read (and, with --apply, write)")
    ap.add_argument("--write-ledger", action="store_true",
                    help="capture every original date before anything is written")
    ap.add_argument("--apply", action="store_true",
                    help="re-date the proposed rows; writes the ledger first")
    ap.add_argument("--revert", action="store_true",
                    help="put every acted row's original date back")
    ap.add_argument("--reach", action="store_true",
                    help="the first years filed under the predecessor and the"
                         " reigns a volume prints beside its majority king's,"
                         " where the entry's own page prints the year")
    ap.add_argument("--reign", action="store_true",
                    help="the entries filed under the predecessor of their"
                         " volume's reign after the volume had printed its"
                         " own, where the entry's own page prints the year"
                         " its volume's reign gives it")
    ap.add_argument("--range", action="store_true",
                    help="the acts a running head printing a range (26-27"
                         " HENRY III.) dates by its second number, where the"
                         " entry's own page prints the year an earlier"
                         " number gives it")
    ap.add_argument("--iowa", action="store_true",
                    help="the dated Iowa rows a misread running head dated,"
                         " where their own page, read on its PDF"
                         " (iowa_heads_seen.csv), prints the year the"
                         " number its head prints gives them")
    ap.add_argument("--iowa-day", action="store_true",
                    help="the dated Iowa rows carrying the act above's day,"
                         " where a reading of the act's own line on its PDF"
                         " (iowa_rows_seen.csv) gives the day printed beside"
                         " it, and its head and margin year the year")
    ap.add_argument("--ascension", action="store_true",
                    help="John's acts whose day falls in two calendar years"
                         " of one regnal year (Ascension to Ascension), by"
                         " the roll's own order; the fragment the editors"
                         " give to another year's roll, by its twins there;"
                         " and the days read on their scans"
                         " (john_days_seen.csv), undated acts among them")
    ap.add_argument("--dorse", action="store_true",
                    help="the dorse rows of Rotuli Litterarum Clausarum I"
                         " graded uncertain, where the dated face of their"
                         " own membrane names the year before the one they"
                         " hold (a clerk wrote a membrane's dorse in the"
                         " months he wrote its face), the face a confirmed"
                         " reading of the scan names where one does"
                         " (dorse_membranes_seen.csv)")
    ap.add_argument("--cut", action="store_true",
                    help="the undated charters of the Rotuli Chartarum and"
                         " writs of Rotuli Litterarum Clausarum I and II the"
                         " parser cut in two at a false day in their body"
                         " (a weekly market's \"per j. diem\", a daily"
                         " allowance \"in die\"), dated by their other half,"
                         " the row below, which opens no new charter or writ"
                         " and prints the act's own date")
    ap.add_argument("--without-writs", action="store_true",
                    help="with --cut, a REPORT that asks the Rotuli Chartarum"
                         " alone (CUT_VOLUMES), as the pass did before the"
                         " writs were written on 2026-12-15; it never writes")
    ap.add_argument("--without-own-closes", action="store_true",
                    help="with --cut, a REPORT that leaves a writ's own teste"
                         " close the parser cut before its month (\"T. me"
                         " ipso apud X, iij. die\" / \"Maij. ...\") refused, as"
                         " the pass did before they were dated by their own"
                         " words on 2026-12-15; it never writes")
    ap.add_argument("--threes", action="store_true",
                    help="the rows stating a regnal number their reign never"
                         " had (88 for 33 HENRY III.), where reading its 8s"
                         " as 3s gives the regnal year their own day falls"
                         " in, on a page printing one year they carry")
    ap.add_argument("--one-digit", action="store_true",
                    help="the rows stating a two-figure regnal number their"
                         " reign never had (38 for 3 EDWARD II.), under a"
                         " head heads_seen.csv reads on its scan as one of"
                         " the two, where that digit is the regnal year their"
                         " own day falls in, on a page printing one year they"
                         " carry")
    ap.add_argument("--texts", default=None,
                    help="the Iowa texts --iowa reads pages from (read,"
                         " never written; default"
                         " data/aalt/texts/calendar_of_patent_rolls)")
    ap.add_argument("--volume", action="append", metavar="IDENT",
                    help="ask only this Archive identifier's pages (with"
                         " --iowa, this volume code's) (repeatable); every"
                         " other volume is left unasked,"
                         " and none of its ledger rows is withdrawn")
    ap.add_argument("--cache", default=CACHE,
                    help="the Tesseract cache --reach and --reign read pages"
                         " from (read, never written)")
    ap.add_argument("--ledger", default=None,
                    help=f"--reach's or --reign's cell ledger (default"
                         f" {REACH_LEDGER} or {MISREAD_LEDGER})")
    args = ap.parse_args(argv)
    if (args.reach + args.reign + args.range + args.iowa + args.threes
            + args.one_digit + args.iowa_day + args.ascension
            + args.dorse + args.cut > 1):
        ap.error("--reach, --reign, --range, --iowa, --threes, --one-digit,"
                 " --iowa-day, --ascension, --dorse and --cut are ten passes"
                 " with ten ledgers; run them one at a time")
    if args.texts and not args.iowa:
        ap.error("--texts is --iowa's")
    if args.without_writs and not args.cut:
        ap.error("--without-writs is --cut's")
    if args.without_own_closes and not args.cut:
        ap.error("--without-own-closes is --cut's")
    if args.without_own_closes and (args.apply or args.write_ledger
                                    or args.revert):
        ap.error("--without-own-closes is a report: a write asks what the"
                 " default asks, so its ledger and the gate ask one set")
    if args.without_writs and (args.apply or args.write_ledger or args.revert):
        ap.error("--without-writs is a report: a write asks every volume the"
                 " pass names, so its ledger and the gate ask one set")
    if (args.iowa_day or args.ascension or args.dorse or args.cut) and args.volume:
        ap.error("--iowa-day, --ascension, --dorse and --cut read no page, so"
                 " --volume would ask nothing; it is not theirs")

    conn = connect(args.db)
    if (args.reach or args.reign or args.range or args.iowa or args.threes
            or args.one_digit or args.iowa_day or args.ascension
            or args.dorse or args.cut):
        try:
            return _reach_main(conn, args,
                               "--iowa-day" if args.iowa_day else
                               "--ascension" if args.ascension else
                               "--dorse" if args.dorse else
                               "--cut" if args.cut else
                               "--reach" if args.reach else
                               "--reign" if args.reign else
                               "--range" if args.range else
                               "--threes" if args.threes else
                               "--one-digit" if args.one_digit else "--iowa")
        finally:
            conn.close()
    if args.volume:
        ap.error("--volume is --reach's, --reign's or --range's")
    if args.ledger:
        ap.error("--ledger is --reach's, --reign's or --range's; the turnover"
                 f" repair's ledger is {LEDGER}")
    if args.revert:
        rows = read_ledger()
        n = revert(conn, rows, LEDGER)
        print(f"reverted {n:,} entries to their original dates")
        return 0

    got = survey(conn)
    rows = proposals(conn, got)
    _report(got, rows)
    _report_reach(conn, got, None, {})

    if args.write_ledger or args.apply:
        n = write_ledger(rows, LEDGER)
        print(f"\nledger: {n:,} rows at {os.path.relpath(LEDGER, ROOT)}")
    if args.apply:
        held = read_ledger(LEDGER)
        n = apply_turnover(conn, held, LEDGER)
        print(f"re-dated {n:,} entries")
        print(COMPANIONS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
