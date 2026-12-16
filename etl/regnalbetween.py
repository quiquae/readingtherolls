"""The regnal year a row's neighbours state, where it states none: a report.

On 2026-11-21 the served corpus held 67,991 entries with no regnal year and
the sum from the date (`etl.regnalfromdate`) could reach none of them, as on
every run since 10 November: 58,738 papal letters, 8,451 crown entries with
no full date, 481 held for an "anno", 321 with an uncertain date. No pass
read the 8,451 at all. Read in printed order, 5,285 of them (5,272
canonical) stand between the nearest rows on either side that STATE a
regnal year, and both of those rows state the same year of the same king,
the king the row is filed under too: close 3,162 (mostly Rotuli Litterarum
Clausarum, whose month the diplomatic reader refuses where only "Ju"
survives), ipm 1,418, fine 305, inq-misc 272, charter 128.

The books are printed in regnal-year order, so a row between two rows of
year N of one king was printed in year N. How often that holds is measured,
not assumed (`calibrate`): asked of every crown row that states its own
year, with the bracket taken from the nearest stated rows at least `g` rows
away on each side (to stand in for a run of rows with no year), the bracket
names another year than the row's own 0.173% of the time at g=1 (884 of
511,482), 0.479% at g=5, 1.312% at g=25 and 1.411% at g=50, and not evenly:
at g=1 inq-misc disagrees 166 of 2,398 times and fine 0 of 42,731. A disagreement is the
row's own year misread or the book out of order there, so the figure is an
upper bound on the rule's error.

A year the book's order gives is neither stated nor counted from a date, so
it has a mark of its own: `regnal_year_from_date = 2` (`etl.regnalfromdate.
BETWEEN`). `stated_regnal_sql` hides it as it hides a counted year, so no
repair pass reads the neighbours' year back as the row's own statement, and
a written row never brackets another. The entry page says "from the entries
either side".

Written in close, fine and charter (`SERIES`; 3,595 rows on 2026-11-23),
where the calibration's upper bound is lowest, and since 2026-11-26 in the
inquisitions post mortem, where it is not low everywhere: hidden one at a
time, the rows dated in full of the three Henry VII volumes disagree with
the dated rows either side of them 7.0 to 12.8% of the time, those of the
nineteen volumes of Henry III to Edward III 0 to 1.8%. So an ipm row
(`BY_VOLUME`) is written only where its own volume's dated rows, asked the
same way (`volume_agreement`), disagree at most `MAX_VOLUME_DISAGREE` of the
time over at least `MIN_VOLUME_JUDGED` of them. `etl.writdate`, which dates
an inquisition from its writ, chose its rows by a bare `regnal_year IS
NULL`, so a year written here would have taken them out of its reach; it
chooses them by the stated year now, and clears the mark where it writes
the writ's year. `etl.escheatyears` reads only the Calendarium (`Esc.`),
whose rows none of these are. Left by name: inq-misc (its one volume's
dated rows disagree 34 of 1,102 times), and patent (the undated Iowa rows
GAP 1's passes date and give a year of their own; their brackets rest on
`etl.regnalmisread --only iowafirst`'s years).

Since 2026-11-30 a row the stated bracket leaves (the rows either side that
state a year name different years, or one side states none) takes the year
the rows DATED IN FULL either side give (`_dated_bracket`): both of its own
king and year n, every row carrying a year between them n too. That is
`volume_agreement`'s own test, asked of a row with no year, so the dated
rows are the only witness, and four guards stand for the stated rows: the
volume's dated rows must keep its order as an ipm volume's must (on the
served corpus the six volumes it reaches disagree 11 times in 14,727, at
most 2 in 179); the two dated rows must themselves be in date order (an
independent review found 14 writs of 9 John, 3 to 11 June 1207, printed
between year-8 writs of 30 and 21 May and given 8); no A.D. page head
printed between the dated rows may name a year outside the regnal year they
give (`heads_outside`: rows dated by a year that stopped advancing agree
among themselves, as 525 of the Excerpta e Rotulis Finium did under heads
of 1238 to 1246 until 2026-11-30; a year either side is allowed, so a
turnover's one-year error is no head's to see); and no other pass's ledger
may hold the row's regnal year (`held_elsewhere`: 29 rows `etl.wantingrolls`
undated because their text gives their day two years). 291 rows, all
canonical (Rotuli Litterarum Clausarum I 135, the Excerpta e Rotulis Finium
102 and 6, Rotuli Chartarum 36, Rotuli de Oblatis 8, Close Rolls Richard II
vol. 2 4), where the fourteenth run (2026-11-28) measured 351 and refused
the rule because 113 of them sat in the two runs whose year had stopped.

Since 2026-11-30 (late) every row judged is also asked its own day
(`own_day_year`): read from its stored date text, with June and July both
where the scan leaves only "Ju", and placed in the year the bracket gives
and the years either side, it refuses the row where the year before or
after puts it more than half a year nearer its two rows dated in full. It
is asked last, and on the served corpus it refused none of the 4,075 rows
written and 466 others, every one refused already (the 14 June 1207 writs
among them). And a page head misread only in its hundreds digit (`1957`
for `1257`) names the year its last two digits give: the 13 rows the head
guard refused for that alone are proposals (26 cells). Evidence:
`docs/review/2026-11-30-the-dated-brackets-leftovers.md`.

On 2026-12-01 the 4,075 written rows were asked what the stated path never
asks: the A.D. heads printed between their rows dated in full (90 name a
year outside; read on the stored texts, 82 are running heads of the right
year with digits misread and 5 recitals in proofs of age), and whether
those dated rows are an island (`island_year`: a run of year n between rows
dated in one other year m, every day of the run fitting m between them).
**7 written rows are wrong** (3 of Excerpta e Rotulis Finium vol. 2 written
37 Henry III under pages printing 34, 2 of CIPM Edward I vol. 2 written 18
for 13, 2 of CIPM Edward II vol. 5 written 8 for 3): each bracket's stated
year and date came from one misread head, so they vouched for each other.
On the served corpus it refused exactly those 7 and no proposal. The guard
is the default (`survey(islands=False)` asks without it, to measure what it
refuses): `stale` and the between gate ask the default survey, so it lands
with the put-back of the 7 through a ledger cut to their 14 cells, their
ledger rows withdrawn, as the wanting rolls' put-back was. `--islands`
names the rows it refuses (a report). Evidence:
`docs/review/2026-12-01-the-written-years-an-island-refutes.md`.

On 2026-12-01 the 30 written rows whose own day fits no year were read on
their scans: 29 right, and Calendar of Close Rolls 1307-13 `-01048`, the
order to the sheriff of York on membrane 22's schedule, printed under `May
5. Westminster.` on a page headed `1309.`, is 2 Edward II where the rows
either side state 3. No guard here can see it (six rows of its page carry
the same stored day and are right), so a put-back would be written again.
`data/aalt/regnal_between_held.csv` holds a row back by name
(`held_by_name`, `HELD_BY_NAME`, asked last), read as `etl.collapsedday`
reads its own held ledger: any status but rejected or withdrawn, and a file
missing or naming no slug or status is an error, never empty. A written row
held by name is stale until it is put back, so its row lands with the
put-back. Evidence: `docs/review/2026-12-01-the-thirty-own-days-read.md`.
On 2026-12-09, once `etl.rollheadingyears` had given the Rotuli Chartarum's
16 to 18 John rows their roll's year, the stated bracket reached 5 undated
rows there, and one is no act of the roll's year: `-01463`, Innocent III's
letter enrolled on the dorse of the 16 John roll, dates itself 14 April
1214 ("xviij. die kal. Maii, pontificatus nostri anno septimodecimo", its
last word cut into the next row), 15 John, between rows of 16. Which year a
regnal year means for an enrolled letter, the act's or the roll's, is the
owner's, so it is held by name, read in its own text; the other 4 were
written, their own texts (or, for `-01476`, its act's end in the next row)
printing 17 and 18. Evidence: §10 of
`docs/review/2026-12-07-the-roll-headings-the-parser-never-read.md`.

On 2026-12-07 (the twenty-seventh run) the stated path learned to fall
back. Where the rows either side STATE one year n and the rows counted
from their own dates between them name another (`COUNTED_AGAINST`), the
stated bracket is refuted (its rows misread, or right for themselves and
out of place), and the row was left; the dated bracket was asked
only where the stated rows gave no year. It is asked there too now
(`survey(refuted=True)`, the default), under every guard the dated path
has, and the row is written with the year the rows dated in full either
side give. In Rotuli Litterarum Clausarum I the stated rows read the next
writ's "Rex Vic." as 6 (rows 884 and 885, dated 28 and 29 May 1205, 7
John), so 300 rows between them stood refuted among rows dated in June
1205; 137 rows of 18 John stood between two rows stating 10, under the
roll's own "HIC Incipit Annus Regni D'ni Regis Joh'is Octavus Decimus" and
running heads "[AN. 18 JOHANN.". **482 rows, all canonical** (Rotuli
Litterarum Clausarum I 270, the Excerpta e Rotulis Finium 131 and 80,
Rotuli Chartarum 1); the order guard refused 15 more and the heads guard
11. Only where the dated rows name ANOTHER year (m != n): where they name
n too, the rows counted otherwise are out of order inside a run of n, and
the row is refused as before (the first form, asking any m, wrote 3 such
rows of 1 Henry III). Read against witnesses the rule never asks: the 188
of them with an A.D. head printed between their dated rows have every head
inside the year written (`31° Hen. III. A.D. 1247.`, its 3 read as 8 at
times, the A.D. year right), and the 270 of RLC I stand under the roll
heading of their year (7 John's, 18 John's) or between rows dated either
side of Henry III's turnover of 28 October 1217 on their own side; an
independent review read 28 in context and 3 on their scans, all right. A
stated row so overridden is not always a misread: 163 of the 482 are
between stated rows right for themselves and out of place (a membrane
bound out of place, a charter enrolled late), so the `why` says the rows
between them name another year, not that they refute it. Where the two
years are one apart (134 rows), only the dates decide. Evidence:
`docs/review/2026-12-07-the-stated-rows-the-dates-refute.md`.

On 2026-12-10 (the thirty-second run) the pass learned to ask a row whose
full date the corpus grades `uncertain`. Decision 3 excludes such a date
from every confident claim, so `etl.regnalfromdate` counts no year from it,
and this pass, asking only rows with no full date, never asked them either:
358 crown rows stood in neither pass (close 220, patent 107, fine 28,
charter 3). The bracket never reads the row's date (only the own-day guard
does, and it only refuses), so such a row is asked as a row with no date
is (`survey(uncertain=True)`, the default; False is main's survey before,
row for row on the served corpus). It reaches 318 and writes 192, all
canonical (close 169, fine 21, charter 2; 142 by the stated bracket, 50 by
the dated). 134 of them have an uncertain date in the year written. The
other 58 hold a date in another year, and 43 of those stand in classes
read on their scans before this pass asked them, where the bracket gives
the year the scan prints: RLC II's dorse of 10 Henry III dated a year late
(17), the rows holding or carrying a false 1 December read from "j. die
de" (a year and a day) or "i die de" (25 of the 28 so dated; RLC I
`-00504`, RLC II `-00912` and `-02868` were not read), and Rotuli de
Oblatis `-00236` (26 December 1215 on its scan, stored 1208). The other 15
(those 3, 9 writs of John and 3 of Henry III stored a year off the rows
either side) had been read on no scan before this pass asked them. A row so
asked whose year another
pass's ledger holds is refused on either path (`HELD_ELSEWHERE`; none on
2026-12-10). Evidence:
`docs/review/2026-12-10-the-year-beside-an-uncertain-date.md`.

On 2026-12-10 (GAP 2's thirty-third run) 14 of the 52 rows refused as
`COUNTED_AGAINST` were held back only by eight writs of Rotuli Litterarum
Clausarum I (`-06447` to `-06454`) dated 28 October 1217 and counted 2
Henry III from that day, the first of the year, among rows stating 1: page
334 prints them under its head "[An. 1° Hen. III." ("Apud Lond' xxviij.
die Octobr."), so the editors, like the clerks, put that day in year 1.
`survey()` asks no such row as a witness (`counted_on_its_first_day`: a
COUNTED year, never a stated one, of the year after the bracket's, from its
first day). On the served corpus it frees exactly 12 rows, writs of 1 to 26
October 1217; the other 2 are refused by the dated rows either side. It is
the default, and the default lands with the ledger rows that hold the 12:
asked without the rule, the 12 would read as stale.
`survey(turnover_day=False)` and `--without-turnover-day`, a report,
measure the rule before it.
Evidence: `docs/review/2026-12-10-what-holds-back-the-between-pass.md`.

Every cell goes through `etl.refile.write_cells` with its original (NULL)
in `data/aalt/regnal_years_between_their_rows.csv`, two cells a row: the
year and the mark. `--revert` puts both back. A later pass that moves a
neighbour's stated year, or dates the row, leaves it stale, and
`etl.verify`'s `check_every_regnal_year_between_its_rows_still_stands`
says so.

    python3 -m etl.regnalbetween <db>               # the rows, by class
    python3 -m etl.regnalbetween <db> --calibrate   # and the rule's error
    python3 -m etl.regnalbetween <db> --apply       # write (ledger first)
    python3 -m etl.regnalbetween <db> --revert      # put the originals back
    python3 -m etl.regnalbetween <db> --islands     # the islands (a report)
    python3 -m etl.regnalbetween <db> --without-turnover-day  # a report
"""
from __future__ import annotations

import argparse
import bisect
import collections
import csv
import os
import re
import sqlite3
import sys

from etl import jdate
from etl import refile
from etl import regnalfromdate as rfd
from etl.aalt.parse_diplomatic import AD_HEAD_RE, DATE_RE, month_of
from etl.aalt.parse_djvu import margin_month_day
from etl.aalt.parse_latin import roman
from etl.aalt.reigns import (regnal_of_day, regnal_start, reign_year,
                             reign_year_exact)
from etl.db import connect
from etl.itemtypes import issued_by_crown
from etl.regnalfromdate import stated_regnal_sql

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt",
                      "regnal_years_between_their_rows.csv")
PROPOSER = "etl.regnalbetween"
MARK = rfd.BETWEEN
SERIES = ("close", "fine", "charter", "ipm")
# Series written only where the volume's own dated rows keep the book's
# order: hidden one at a time, at most MAX_VOLUME_DISAGREE of at least
# MIN_VOLUME_JUDGED of them disagree with the dated rows either side. On
# 2026-11-26 the ipm volumes of Henry III to Edward III disagree 0 to 1.8%
# (the worst 6 of 343 and 8 of 509), the three of Henry VII 7.0 to 12.8%.
BY_VOLUME = ("ipm",)
MIN_VOLUME_JUDGED = 100
MAX_VOLUME_DISAGREE = 0.02
WITHDRAWN = ("no longer proposed: the rows either side no longer state one"
             " year of its own king, or it has a date or a year of its own")

BETWEEN = "between two rows stating one year of its own king"
SPLIT = "between two rows stating different years or kings"
ONE_SIDE = "no row on one side states a year"
OTHER_KING = "both sides state one year, of a king it is not filed under"
IMPOSSIBLE = "both sides state a number the reign never had"

GAPS = (1, 2, 5, 10, 25, 50)
# The longest run of rows a year is written across: the calibration's upper
# bound on the rule's error in close stays under 2% to g=250 (1,411 of
# 73,397 on 2026-11-23), a run of 499 rows. The longest run among the rows
# between is 424; among the rows written (after the dated test) 114.
MAX_RUN = 499
LONG_RUN = f"its run of rows stating no year is longer than {MAX_RUN}"
COUNTED_AGAINST = ("a row printed between the same two rows counts another"
                   " year (or king) from its own date")
NOT_DATED = ("the nearest rows dated in full on either side, and every row"
             " carrying a year between them, do not all name that year")
VOLUME_OUT_OF_ORDER = ("its volume's own dated rows do not keep the book's"
                       " order")
WRIT_SAYS_OTHER = ("its own text prints a writ of another regnal year"
                   " (an inquisition filed in the year after its writ's)")

# How a row's year was found: the rows either side that STATE a year, or,
# where those disagree or one side states none, the rows either side DATED
# IN FULL (2026-11-30). The second is `volume_agreement`'s own test, asked
# of a row with no year instead of a hidden dated one.
STATED = "the rows either side that state a year"
DATED = "the rows either side dated in full"
HELD_ELSEWHERE = ("another pass's ledger holds its regnal year (a year that"
                  " pass wrote or cleared): that pass's to give")
HEAD_OUTSIDE = ("a page head printed between the rows dated in full either"
                " side names a year outside the regnal year they give")
OWN_DAY_OTHER_YEAR = ("its own day, placed in the year the rows either side"
                      " give, falls more than half a year further from the"
                      " rows dated in full either side than placed in the"
                      " year before or after: a turnover's one-year error")
# how much nearer the year before or after must put a row's own day: a
# one-year error moves it a year, and a bracket wide enough for both years
# to come near (the dated rows of a charter roll out of date order) is no
# year's signature
HALF_YEAR = 182
DATED_OUT_OF_ORDER = ("the rows dated in full either side are printed out of"
                      " date order (the left is later than the right): no"
                      " witness to the book's order there")
ISLAND = ("the rows dated in full around it are a run of its year between"
          " rows dated in one other year, and every day of that run, placed"
          " in the other year, falls between them: one misread head read"
          " twice, into the stated year and the date")
HELD = os.path.join(ROOT, "data", "aalt", "regnal_between_held.csv")
HELD_BY_NAME = ("its own day, read on its scan or in its own text, gives"
                " another year than the rows either side state, and"
                " `data/aalt/regnal_between_held.csv` holds it back by name")


def run_band(n: int) -> str:
    """The run of rows with no stated year that a row stands in."""
    return ("1" if n == 1 else "2-5" if n <= 5 else "6-20" if n <= 20
            else "21-100" if n <= 100 else "over 100")


def _volumes(conn: sqlite3.Connection) -> dict:
    """Crown rows by volume, in printed order, each with its stated year."""
    stated = stated_regnal_sql(conn, "e")
    mark = f"e.{rfd.FLAG}" if rfd.has_flag(conn) else "NULL"
    raw = ("e.raw_date_text" if _has_column(conn, "raw_date_text")
           else "NULL")
    out: dict = collections.defaultdict(list)
    for r in conn.execute(
            "SELECT e.id, e.slug, e.volume_id, rt.code AS series,"
            "       e.monarch_id, m.short_code AS king, e.entry_date,"
            f"      {stated} AS stated, e.regnal_year, e.is_canonical,"
            f"      {mark} AS mark, e.date_confidence,"
            f"      {raw} AS raw_date_text"
            "  FROM entries e"
            "  JOIN roll_types rt ON rt.id = e.roll_type_id"
            "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
            " ORDER BY e.volume_id, e.entry_order, e.id"):
        if issued_by_crown(r["series"]):
            out[r["volume_id"]].append(r)
    return out


def _undated(r) -> bool:
    """A full date the corpus stands behind: none, or one it grades
    `uncertain` (decision 3: excluded from every confident claim, so
    `etl.regnalfromdate` counts no year from it)."""
    d = r["entry_date"]
    return not (d and len(d) >= 10) or r["date_confidence"] == "uncertain"


def _wanting(r, uncertain: bool = True) -> bool:
    """No regnal year of its own, none counted from a date, and no full
    date to count one from: none at all, or (`uncertain`, the default since
    2026-12-10) one the corpus grades uncertain. A row this pass wrote is
    judged again, so a re-run finds the same rows and a neighbour moved
    since finds it stale."""
    d = r["entry_date"]
    return (r["stated"] is None and r["mark"] in (None, MARK)
            and (_undated(r) if uncertain else not (d and len(d) >= 10)))


def dated_in(r) -> int | None:
    """The regnal year a row's own confident full day falls in, where its
    regnal year (stated, or counted from that day) is that year; else None.

    The witness the bracket alone lacks. On 2026-11-23 the Excerpta e
    Rotulis Finium's rows `90772-00087` and `-00168` both state regnal year
    1 of Henry III with no date (`date: uncertain`), and every row dated in
    full between them falls in 3 Henry III: a year carried from a misread
    head, which stated rows agree on among themselves (the calibration
    cannot see it). A row whose day and year agree is two printed things."""
    d = r["entry_date"]
    if (not d or len(d) < 10 or r["date_confidence"] == "uncertain"
            or r["regnal_year"] is None or r["mark"] == MARK):
        return None
    n = regnal_of_day(r["king"], d)
    return n if n == r["regnal_year"] else None


def volume_agreement(rs) -> tuple[int, int]:
    """(agree, disagree): a volume's rows dated in full, each hidden in turn
    and asked the rule `survey` asks of a row with no year.

    The nearest OTHER dated rows on either side must both name one year of
    the row's king, and every row carrying a year between them (but the row)
    that year too; a row they leave unjudged counts neither way. Where the
    year they name is not the row's own, the book is out of order there or
    the row's own year is misread: either way the rule would be wrong for an
    undated row standing there, so this is an upper bound on its error."""
    dt = [i for i, r in enumerate(rs) if dated_in(r) is not None]
    yr = [i for i, r in enumerate(rs)
          if r["stated"] is not None or r["mark"] == rfd.COUNTED]
    agree = disagree = 0
    for k, i in enumerate(dt):
        if k == 0 or k == len(dt) - 1:
            continue
        r, left, right = rs[i], rs[dt[k - 1]], rs[dt[k + 1]]
        n = dated_in(left)
        if not (left["monarch_id"] == right["monarch_id"] == r["monarch_id"]
                and n == dated_in(right)):
            continue
        if any((rs[j]["monarch_id"], rs[j]["regnal_year"])
               != (r["monarch_id"], n)
               for j in yr[bisect.bisect_right(yr, dt[k - 1]):
                           bisect.bisect_left(yr, dt[k + 1])] if j != i):
            continue
        if n == dated_in(r):
            agree += 1
        else:
            disagree += 1
    return agree, disagree


def keeps_its_order(agree: int, disagree: int) -> bool:
    """Whether a volume's dated rows, so asked, vouch for its order."""
    judged = agree + disagree
    return (judged >= MIN_VOLUME_JUDGED
            and disagree <= MAX_VOLUME_DISAGREE * judged)


def counted_on_its_first_day(x, monarch_id, n: int) -> bool:
    """A row whose regnal year n + 1 was COUNTED from its own day, that day
    the first of year n + 1 (the anniversary of the accession; Ascension
    Day for John). The table gives such a day the new year and the clerks
    enrolled it under either: on 2026-12-10 eight writs of 28 October 1217,
    counted 2 Henry III, stood among rows stating 1 in Rotuli Litterarum
    Clausarum I, and GAP 1's turnover pass kept the clerk's "primo" on
    Patent Roll writs of that day. So it is no witness against year n. A
    year the clerk stated is his own, and always a witness."""
    if (x["mark"] != rfd.COUNTED or x["monarch_id"] != monarch_id
            or x["regnal_year"] != n + 1):
        return False
    d = x["entry_date"]
    st = regnal_start(x["king"], x["regnal_year"])
    return bool(d and st and d[:10] == "%04d-%02d-%02d" % st)


def judge(row, left, right) -> tuple[str, int | None]:
    """(class, regnal year or None) for a row and its nearest stated rows."""
    if left is None or right is None:
        return ONE_SIDE, None
    if (left["stated"] != right["stated"]
            or left["monarch_id"] != right["monarch_id"]):
        return SPLIT, None
    if row["monarch_id"] != left["monarch_id"]:
        return OTHER_KING, None
    n = left["stated"]
    if reign_year(left["king"], n, None) is None:
        return IMPOSSIBLE, None
    return BETWEEN, n


def _dated_bracket(rs, dt: list, yr: list, i: int, r):
    """(n, left index, right index) where the nearest rows dated in full on
    either side of row i (`dated_in`) both name regnal year n of its own
    king, and every row carrying a year between them (stated or counted)
    names n too; else None. Rows this pass wrote are neither dated nor
    carrying a year here, so a written row brackets nothing."""
    da = bisect.bisect_left(dt, i) - 1
    db = bisect.bisect_right(dt, i)
    if da < 0 or db >= len(dt):
        return None
    left, right = rs[dt[da]], rs[dt[db]]
    n = dated_in(left)
    if (n is None or n != dated_in(right)
            or not left["monarch_id"] == right["monarch_id"]
            == r["monarch_id"]
            or reign_year(r["king"], n, None) is None):
        return None
    if any((rs[k]["monarch_id"], rs[k]["regnal_year"])
           != (r["monarch_id"], n)
           for k in yr[bisect.bisect_right(yr, dt[da]):
                       bisect.bisect_left(yr, dt[db])]):
        return None
    return n, dt[da], dt[db]


def _has_column(conn: sqlite3.Connection, name: str) -> bool:
    return name in {c[1] for c in conn.execute("PRAGMA table_info(entries)")}


def _has_text(conn: sqlite3.Connection) -> bool:
    return _has_column(conn, "entry_text")


def own_days(raw: str | None) -> list[tuple[int, int]]:
    """[(month, day)] a row's stored date text states: a Latin day and month
    (`parse_diplomatic.DATE_RE`, the month by `month_of`), or June and July
    both where only "Ju" survives the scan ("Jui.", "Juti.", "Jufi.", which
    the month walk rightly refuses: without the pair 3,781 of the 4,075 rows
    this pass had written on 2026-11-30 read no day, and none of the 14 June
    1207 writs; with it 2,732); else an English margin date
    (`margin_month_day`)."""
    if not raw:
        return []
    m = DATE_RE.search(raw)
    if m:
        day = roman(m.group(1))
        if not day or not 1 <= day <= 31:
            return []
        month = month_of(m.group(2))[0]
        if month:
            return [(month, day)]
        if re.sub(r"[^A-Za-z]", "", m.group(2)).lower().startswith("ju"):
            return [(6, day), (7, day)]
        return []
    md = margin_month_day(raw)
    return [md] if md else []


def own_day_year(king: str, n: int, raw: str | None, left: str | None,
                 right: str | None) -> int | None:
    """n - 1 or n + 1 where the row's own day (`own_days`), placed in that
    regnal year, falls more than `HALF_YEAR` days nearer the span of its two
    rows dated in full (`left`, `right`, either order) than placed in n;
    else None.

    The witness the review of 2026-11-30 asked for: the bracket's year
    placed against the row's own day, which neither bracket reads. The 14
    writs of 9 John, 3 to 11 June 1207, placed in the 8 the year-8 writs
    either side gave, fall 294 to 322 days before them, and in 9 four to 21
    days after. Asked of all 4,075 rows this pass had written, it refused
    none: their largest margin is 154 days, the smallest among the rows it
    flags 260 (`docs/review/2026-11-30-the-dated-brackets-leftovers.md`)."""
    days = own_days(raw)
    if not days or not left or not right or len(left) < 10 \
            or len(right) < 10:
        return None
    lo, hi = sorted(jdate.jdn(*jdate.parse_iso(d[:10])) for d in (left, right))

    def off(k: int) -> int | None:
        if k < 1:
            return None
        got = []
        for month, day in days:
            y = reign_year_exact(king, k, month, day)
            if y is None or not jdate.is_valid(y, month, day):
                continue
            j = jdate.jdn(y, month, day)
            got.append(0 if lo <= j <= hi else min(abs(j - lo), abs(j - hi)))
        return min(got) if got else None

    at = off(n)
    if at is None:
        return None
    for k in (n - 1, n + 1):
        o = off(k)
        if o is not None and at - o > HALF_YEAR:
            return k
    return None


def heads_outside(conn: sqlite3.Connection, rs, a: int, b: int,
                  king: str, n: int) -> list[int]:
    """The A.D. years printed as page heads (`parse_diplomatic.AD_HEAD_RE`)
    in the stored texts of rows a to b, in printed order, that fall more
    than a year outside the calendar years regnal year n of the king spans.

    The witness the dated rows cannot give of themselves. Rows dated by a
    year that stopped advancing agree among themselves, and
    `volume_agreement` with them: on 2026-11-28 525 rows of the Excerpta e
    Rotulis Finium were dated 1236 under page heads printing 1238 to 1246.
    A head misread in its hundreds digit alone names the year its last two
    digits give (`1957` for `1257`): the 13 rows the guard refused on
    2026-11-30 stood under three such heads (a 2 read as 9), each with one
    year in the span by its last two digits; `AD_HEAD_RE` reads only years of 1000 to 1999. A
    head misread in another digit (`1241` for `1221`) still refuses: the
    safe direction."""
    if not _has_text(conn):
        return []
    s, e = regnal_start(king, n), regnal_start(king, n + 1)
    if s is None:
        return []
    lo, hi = s[0] - 1, (e[0] if e else s[0] + 1) + 1
    tails = {y % 100 for y in range(lo, hi + 1)}
    out = []
    for r in rs[a:b + 1]:
        t = conn.execute("SELECT entry_text FROM entries WHERE id = ?",
                         (r["id"],)).fetchone()[0] or ""
        out += [y for y in (int(m.group(1)) for m in AD_HEAD_RE.finditer(t))
                if not lo <= y <= hi and y % 100 not in tails]
    return out


def held_elsewhere(later: tuple | None = None) -> set:
    """Slugs whose `regnal_year` cell a later pass's ledger
    (`refile.LATER_LEDGERS`) holds, at any status but withdrawn.

    On 2026-11-30 29 of the rows the dated bracket reaches are rows
    `etl.wantingrolls` undated, clearing the year the 9 November write had
    counted from their stuck date, because the text read again gives their
    day two years. A year from the rows either side would choose between
    the two the reading could not, over another ledger's cell."""
    out = set()
    for path in (refile.LATER_LEDGERS if later is None else later):
        if not os.path.exists(path):
            continue
        with open(path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if (row.get("column") == "regnal_year"
                        and row.get("status") != "withdrawn"):
                    out.add(row.get("slug"))
    return out


def held_by_name(path: str | None = None) -> dict:
    """{slug: why} for every row `HELD` (or `path`) holds back from this
    pass. The day pass's reader (`etl.collapsedday.scan_refuted`): any
    status but rejected or withdrawn, because a row only holds a write
    back; `HeldUnreadable` where the file is missing or names no slug or
    status, never read as holding nothing."""
    from etl.collapsedday import scan_refuted
    return scan_refuted(path or HELD)


def _writ_year(conn: sqlite3.Connection, r) -> int | None:
    """The regnal number an inquisition's own stored text prints for its
    writ (`etl.writdate.writ_date`), or None. On 2026-11-26, 147 of the 1,213
    ipm rows the book's order would give a year print one: 141 the year
    given, 4 another where the figure is misread (`2[3]`, or the
    inquisition's date read for the writ's), and 2 another truly: no. 209 of
    CIPM Edward I vol. 3, a writ of 22 Edward I filed among 23's, and a writ
    of 20 Edward II at the head of 1 Edward III."""
    from etl.writdate import writ_date
    if "entry_text" not in {c[1] for c in conn.execute(
            "PRAGMA table_info(entries)")}:
        return None
    t = conn.execute("SELECT entry_text FROM entries WHERE id = ?",
                     (r["id"],)).fetchone()[0]
    w = writ_date(t)
    return w[2] if w else None


def island_year(rs, dt: list, dtn: list, p: int, q: int, n: int,
                king: str) -> int | None:
    """The one other regnal year m the run of rows dated in full in year n,
    from dt[p] to dt[q] and on outwards, sits inside, where every day of the
    run, its month and day placed in m, falls between the nearest rows
    dated in m either side; else None. dtn[k] is `dated_in(rs[dt[k]])`.

    The witness the bracket cannot give of itself: a stated year and a date
    read from one misread head agree with each other, so `dated_in` vouches
    for both. Asked of the 4,075 written rows on 2026-12-01 it found 7, every
    one wrong: Excerpta e Rotulis Finium vol. 2's pages 71-73 (rows -00273
    to -00288 stated 37 Henry III and dated 26 January to 15 March 1253,
    between rows of 24 January and 17 March 1250, under heads printing
    `34° Hen. HI. A.D. 1250.`, `84° Hen. III. A.D. 1250.` and `34° Hen.
    TEE. A.D. 1256.`); CIPM Edward I vol. 2's 18 for 13 (the editors'
    footnote: "1 June fell on Friday in 13 Edw. I", and it did in 1285);
    CIPM Edward II vol. 5's 8 for 3 (the rows' own "3 Edw, II.")."""
    if dtn[p] != n or dtn[q] != n:
        return None
    mon = rs[dt[p]]["monarch_id"]
    if rs[dt[q]]["monarch_id"] != mon:
        return None

    def of_n(k: int) -> bool:
        return dtn[k] == n and rs[dt[k]]["monarch_id"] == mon

    ka, kb = p, q
    while ka >= 0 and of_n(ka):
        ka -= 1
    while kb < len(dt) and of_n(kb):
        kb += 1
    if ka < 0 or kb >= len(dt):
        return None
    oa, ob = rs[dt[ka]], rs[dt[kb]]
    m = dtn[ka]
    if (oa["monarch_id"] != mon or ob["monarch_id"] != mon or m is None
            or m == n or dtn[kb] != m):
        return None
    lo, hi = sorted(jdate.jdn(*jdate.parse_iso(x["entry_date"][:10]))
                    for x in (oa, ob))
    for k in range(ka + 1, kb):
        _, mo, d = jdate.parse_iso(rs[dt[k]]["entry_date"][:10])
        y = reign_year_exact(king, m, mo, d)
        if (y is None or not jdate.is_valid(y, mo, d)
                or not lo <= jdate.jdn(y, mo, d) <= hi):
            return None
    return m


def survey(conn: sqlite3.Connection, islands: bool = True,
           hold: str | None = None, refuted: bool = True,
           uncertain: bool = True, turnover_day: bool = True) -> dict:
    """Every crown row with no regnal year and no full date it stands
    behind (none, or one graded uncertain), judged.

    uncertain: also judge a row whose full date the corpus grades
    `uncertain` (the default, 2026-12-10; False measures what it adds). Its
    year is the bracket's alone, as for a row with no date: the date is
    never read but by the own-day guard, which only refuses. Such a row
    carries "uncertain": True, and is refused where another pass's ledger
    holds its regnal year (`HELD_ELSEWHERE`), on either path.

    hold: the ledger of rows held back by name (`held_by_name`, default
    `HELD`).

    turnover_day: a row counted between the two stated rows from the first
    day of the year after theirs is no witness against it
    (`counted_on_its_first_day`; the default, landing with the ledger rows
    of the 12 it writes; False measures the rule before it).

    islands: also ask `island_year` of every row with a bracket (the
    default; False measures what the guard refuses, as the eighteenth run of
    2026-12-01 asked before it was one).

    refuted: where the stated rows either side give year n and the rows
    counted from their own dates between them name another, ask the dated
    bracket (`_dated_bracket`) as for a row with no stated year (the
    default, 2026-12-07; False measures what it adds). Such a row carries
    "refuted": (left stated slug, right stated slug, n) and is judged by
    every guard of the dated path.

    -> {"seen", "classes": Counter, "series": {class: Counter},
        "runs": Counter, "canonical": int, "rows": [dict]}"""
    classes: collections.Counter = collections.Counter()
    series: dict = collections.defaultdict(collections.Counter)
    runs: collections.Counter = collections.Counter()
    rows: list[dict] = []
    seen = canonical = 0
    held = held_elsewhere()
    named = held_by_name(hold)
    for rs in _volumes(conn).values():
        st = [i for i, r in enumerate(rs) if r["stated"] is not None]
        # rows whose year `etl.regnalfromdate` counted from their own date:
        # a second witness to the year a run between two stated rows is in
        cn = [i for i, r in enumerate(rs)
              if r["mark"] == rfd.COUNTED and r["regnal_year"] is not None]
        # rows dated in full in the year they carry, stated or counted
        dt = [i for i, r in enumerate(rs) if dated_in(r) is not None]
        # rows carrying a year of their own, stated or counted
        yr = [i for i, r in enumerate(rs)
              if r["stated"] is not None or r["mark"] == rfd.COUNTED]
        cal = None                       # the volume's own order, if asked
        # the year each row dated in full is dated in, and each bracket's
        # island, asked only where `islands` is (one answer a bracket)
        dtn = [dated_in(rs[k]) for k in dt] if islands else []
        isl: dict = {}
        for i, r in enumerate(rs):
            if not _wanting(r, uncertain):
                continue
            seen += 1
            # a full date, so wanting only because it is graded uncertain
            unc = bool(r["entry_date"] and len(r["entry_date"]) >= 10)
            a = bisect.bisect_left(st, i) - 1
            b = bisect.bisect_right(st, i)
            left = rs[st[a]] if a >= 0 else None
            right = rs[st[b]] if b < len(st) else None
            cls, n = judge(r, left, right)
            classes[cls] += 1
            series[cls][r["series"]] += 1
            if n is None:
                hit = (_dated_bracket(rs, dt, yr, i, r)
                       if cls in (SPLIT, ONE_SIDE) else None)
                if hit is None:
                    continue
                n, a, b = hit
                if cal is None:
                    cal = volume_agreement(rs)
                rows.append({"id": r["id"], "slug": r["slug"],
                             "series": r["series"], "king": r["king"],
                             "regnal_year": n, "by": DATED,
                             "left": rs[a]["slug"], "right": rs[b]["slug"],
                             "run": b - a - 1, "mark": r["mark"],
                             "held": r["regnal_year"], "counted_inside": 0,
                             "against": [], "dated": True,
                             "writ": (_writ_year(conn, r)
                                      if r["series"] in BY_VOLUME else None),
                             "volume": cal,
                             "heads": heads_outside(conn, rs, a, b,
                                                    r["king"], n),
                             "elsewhere": r["slug"] in held,
                             "by_name": r["slug"] in named,
                             "in_order": (rs[a]["entry_date"]
                                          <= rs[b]["entry_date"]),
                             "own_year": own_day_year(
                                 r["king"], n, r["raw_date_text"],
                                 rs[a]["entry_date"], rs[b]["entry_date"]),
                             "canonical": bool(r["is_canonical"]),
                             "uncertain": unc})
                if islands:
                    key = (bisect.bisect_left(dt, a),
                           bisect.bisect_left(dt, b), n)
                    if key not in isl:
                        isl[key] = island_year(rs, dt, dtn, *key, r["king"])
                    rows[-1]["island"] = isl[key]
                continue
            run = st[b] - st[a] - 1
            runs[run_band(run)] += 1
            canonical += bool(r["is_canonical"])
            inside = [rs[k] for k in cn[bisect.bisect_right(cn, st[a]):
                                        bisect.bisect_left(cn, st[b])]]
            against = sorted({(x["king"], x["regnal_year"]) for x in inside
                              if (x["monarch_id"], x["regnal_year"])
                              != (r["monarch_id"], n)
                              and not (turnover_day
                                       and counted_on_its_first_day(
                                           x, r["monarch_id"], n))},
                             key=str)
            if refuted and against:
                # only where the dated rows name ANOTHER year: where they
                # name n too, the counted rows of another year are rows out
                # of order inside a run of n, and refuse it as before
                hit = _dated_bracket(rs, dt, yr, i, r)
                if hit is not None and hit[0] != n:
                    m, da2, db2 = hit
                    if cal is None:
                        cal = volume_agreement(rs)
                    rows.append({"id": r["id"], "slug": r["slug"],
                                 "series": r["series"], "king": r["king"],
                                 "regnal_year": m, "by": DATED,
                                 "left": rs[da2]["slug"],
                                 "right": rs[db2]["slug"],
                                 "run": db2 - da2 - 1, "mark": r["mark"],
                                 "held": r["regnal_year"],
                                 "counted_inside": 0, "against": [],
                                 "dated": True,
                                 "refuted": (left["slug"], right["slug"], n),
                                 "writ": (_writ_year(conn, r)
                                          if r["series"] in BY_VOLUME
                                          else None),
                                 "volume": cal,
                                 "heads": heads_outside(conn, rs, da2, db2,
                                                        r["king"], m),
                                 "elsewhere": r["slug"] in held,
                                 "by_name": r["slug"] in named,
                                 "in_order": (rs[da2]["entry_date"]
                                              <= rs[db2]["entry_date"]),
                                 "own_year": own_day_year(
                                     r["king"], m, r["raw_date_text"],
                                     rs[da2]["entry_date"],
                                     rs[db2]["entry_date"]),
                                 "canonical": bool(r["is_canonical"]),
                                 "uncertain": unc})
                    if islands:
                        key = (bisect.bisect_left(dt, da2),
                               bisect.bisect_left(dt, db2), m)
                        if key not in isl:
                            isl[key] = island_year(rs, dt, dtn, *key,
                                                   r["king"])
                        rows[-1]["island"] = isl[key]
                    continue
            # the nearest rows dated in full on either side, and every row
            # carrying a year between them, must name year n of its king
            da = bisect.bisect_left(dt, i) - 1
            db = bisect.bisect_right(dt, i)
            dated = (da >= 0 and db < len(dt)
                     and all((rs[dt[k]]["monarch_id"], dated_in(rs[dt[k]]))
                             == (r["monarch_id"], n) for k in (da, db))
                     and all((rs[k]["monarch_id"], rs[k]["regnal_year"])
                             == (r["monarch_id"], n)
                             for k in yr[bisect.bisect_right(yr, dt[da]):
                                         bisect.bisect_left(yr, dt[db])]))
            if r["series"] in BY_VOLUME and cal is None:
                cal = volume_agreement(rs)
            writ = _writ_year(conn, r) if r["series"] in BY_VOLUME else None
            own = (own_day_year(r["king"], n, r["raw_date_text"],
                                rs[dt[da]]["entry_date"],
                                rs[dt[db]]["entry_date"])
                   if da >= 0 and db < len(dt) else None)
            rows.append({"id": r["id"], "slug": r["slug"],
                         "series": r["series"], "king": r["king"],
                         "regnal_year": n, "by": STATED, "left": left["slug"],
                         "right": right["slug"], "run": run,
                         "mark": r["mark"], "held": r["regnal_year"],
                         "counted_inside": len(inside), "against": against,
                         "dated": dated, "writ": writ, "own_year": own,
                         "by_name": r["slug"] in named,
                         "uncertain": unc,
                         "elsewhere": unc and r["slug"] in held,
                         "volume": (cal if r["series"] in BY_VOLUME
                                    else None)})
            if islands:
                rows[-1]["island"] = None
                if dated:
                    key = (da, db, n)
                    if key not in isl:
                        isl[key] = island_year(rs, dt, dtn, *key, r["king"])
                    rows[-1]["island"] = isl[key]
    return {"seen": seen, "classes": classes, "series": series,
            "runs": runs, "canonical": canonical, "rows": rows}


def calibrate(conn: sqlite3.Connection, gaps=GAPS) -> dict:
    """The rule asked of every crown row that states its own year.

    For each `g`, the bracket is the nearest stated rows at least `g` rows
    away on each side, so g=1 is the rule as `survey` asks it and a larger
    `g` stands in for a row inside a run of `2g - 1` rows with no year.
    -> {g: {"agree", "disagree", "split", "none", "series": Counter}}"""
    out = {g: {"agree": 0, "disagree": 0, "split": 0, "none": 0,
               "series": collections.Counter()} for g in gaps}
    for rs in _volumes(conn).values():
        st = [i for i, r in enumerate(rs) if r["stated"] is not None]
        for i in st:
            r = rs[i]
            for g in gaps:
                a = bisect.bisect_right(st, i - g) - 1
                b = bisect.bisect_left(st, i + g)
                tally = out[g]
                if a < 0 or b >= len(st):
                    tally["none"] += 1
                    continue
                cls, n = judge(r, rs[st[a]], rs[st[b]])
                if cls != BETWEEN:
                    tally["split"] += 1
                    continue
                ok = n == r["stated"]
                tally["agree" if ok else "disagree"] += 1
                tally["series"][(r["series"], ok)] += 1
    return out


def refusal(r: dict) -> str | None:
    """Why a row the survey finds between two rows of one year is not
    written, or None."""
    if r["series"] not in SERIES:
        return f"not written in {r['series']}"
    if r.get("uncertain") and r.get("elsewhere"):
        # a row whose date is graded uncertain, whose year another pass's
        # ledger wrote or cleared: that pass's to give (no row on
        # 2026-12-10; the dated path asks it of every row, below)
        return HELD_ELSEWHERE
    if r.get("island") is not None:
        # the dated rows that vouch for the year are themselves the misread
        # (asked by the default survey; `survey(islands=False)` skips it)
        return ISLAND
    if r.get("by") == DATED:
        # the dated rows are the only witness here, so every volume must
        # vouch for them as an ipm volume must, and its page heads too
        if r["elsewhere"]:
            return HELD_ELSEWHERE
        if not r["in_order"]:
            # Rotuli Litterarum Clausarum I, 3 to 11 June 1207: writs of 9
            # John (from Ascension, 31 May) printed between year-8 writs of
            # 30 May and 21 May, under "ROTULUS ... Anno Regni Regis Nono"
            # (the review of 2026-11-30: 14 rows given 8)
            return DATED_OUT_OF_ORDER
        if not keeps_its_order(*r["volume"]):
            agree, disagree = r["volume"]
            return (f"{VOLUME_OUT_OF_ORDER} ({disagree:,} of"
                    f" {agree + disagree:,} hidden disagree; it writes where"
                    f" at most {MAX_VOLUME_DISAGREE:.0%} of at least"
                    f" {MIN_VOLUME_JUDGED} do)")
        if r["heads"]:
            return HEAD_OUTSIDE
    if r["series"] in BY_VOLUME and not keeps_its_order(*r["volume"]):
        agree, disagree = r["volume"]
        return (f"{VOLUME_OUT_OF_ORDER} ({disagree:,} of {agree + disagree:,}"
                f" hidden disagree; it writes where at most"
                f" {MAX_VOLUME_DISAGREE:.0%} of at least {MIN_VOLUME_JUDGED}"
                " do)")
    if r.get("writ") is not None and r["writ"] != r["regnal_year"]:
        return WRIT_SAYS_OTHER
    if r["run"] > MAX_RUN:
        return LONG_RUN
    if r["against"]:
        return COUNTED_AGAINST
    if not r["dated"]:
        return NOT_DATED
    if r.get("own_year") is not None:
        # asked last, so every reason the corpus already gives stands: on
        # 2026-11-30 it refused no row the other guards let through
        return OWN_DAY_OTHER_YEAR
    if r.get("by_name"):
        # last of all, as `etl.collapsedday` asks its own: a row its scan
        # refutes and no rule here can see (2026-12-01: `-01048`)
        return HELD_BY_NAME
    return None


def writable(got: dict) -> list[dict]:
    """The survey's between rows this pass writes, in order."""
    return [r for r in got["rows"] if refusal(r) is None]


def proposals(got: dict) -> list[dict]:
    """Two cells a row (the year, the mark) for every row of `SERIES` the
    survey finds between two rows stating one year of its own king, and
    not already written with that year."""
    cells: list[dict] = []
    for r in writable(got):
        if r["mark"] == MARK:
            continue                     # written; `stale` judges it
        n = r["regnal_year"]
        agree = (f"; the {r['counted_inside']} row(s) between them dated in"
                 f" full all fall in that year" if r["counted_inside"] else "")
        why = (f"between {r['left']} and {r['right']}, which both state"
               f" regnal year {n} of {r['king']}, its own king, with"
               f" {r['run']} row(s) stating none between them{agree}; the"
               " calendar is printed in regnal-year order, so this is that"
               " year")
        if r.get("by") == DATED:
            where = ("where the rows either side that state a year disagree"
                     " or one side states none")
            if r.get("refuted"):
                sl, sr, sn = r["refuted"]
                where = (f"where the rows either side that state a year"
                         f" ({sl} and {sr}) both state {sn} and the rows"
                         " counted from their own dates between them name"
                         " another year")
            why = (f"between {r['left']} and {r['right']}, both dated in full"
                   f" in regnal year {n} of {r['king']}, its own king, with"
                   f" {r['run']} row(s) between them and every one carrying"
                   f" a year in that year too, {where}; the calendar is"
                   " printed in regnal-year order, so this is that year")
        for col, new in (("regnal_year", n), (rfd.FLAG, MARK)):
            cells.append(dict(refile._row("entries", r["id"], r["slug"], col,
                                          None, new, why),
                              proposed_by=PROPOSER))
    return cells


def stale(conn: sqlite3.Connection, got: dict | None = None) -> list[tuple]:
    """Years this pass wrote that the rows either side no longer give:
    [(slug, held, now)], now None where the row is no longer between two
    rows of one year (a neighbour moved, or the row was dated since)."""
    if not rfd.has_flag(conn):
        return []
    got = got or survey(conn)
    now = {r["slug"]: r["regnal_year"] for r in writable(got)}
    out = []
    for r in conn.execute(
            "SELECT slug, regnal_year FROM entries"
            f" WHERE {rfd.FLAG} = {MARK} ORDER BY id"):
        if now.get(r["slug"]) != r["regnal_year"]:
            out.append((r["slug"], r["regnal_year"], now.get(r["slug"])))
    return out


def apply(conn: sqlite3.Connection, cells: list[dict],
          path: str | None = None) -> int:
    """Write the years and their marks, every original on disk first."""
    return refile.write_cells(conn, cells, path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo="python3 -m etl.regnalbetween <db> --revert",
                              owner=PROPOSER)


def taken_over(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """{("entries", slug): why} for every row whose mark a later pass
    (`refile.LATER_LEDGERS`) wrote over, where the corpus still holds what
    it wrote: `etl.writdate` dating the inquisition from its writ, whose
    year is then the record's own. Leaving a row is the safe direction, so
    any such write leaves it, whatever the later pass found there.

    A revert must leave such a row whole. Where the writ gives the same
    year, the writ pass writes no `regnal_year` cell, so this ledger's is
    the only one holding it, and putting its NULL back would leave a row
    dated by its writ with no regnal year, both gates green (the review of
    2026-11-26)."""
    path = path or LEDGER
    rows = [r for r in refile.read_day_ledger(path)
            if r.get("status") != "withdrawn"]
    over = refile._written_over(conn, path,
                                keys={refile._key(r) for r in rows})
    out = {}
    for r in rows:
        o = over.get(refile._key(r))
        if r["column"] == rfd.FLAG and o is not None:
            out[(r["table"], r["slug"])] = (
                f"{o.get('proposed_by') or 'a later pass'} has since written"
                " over its mark: the year is that pass's reading now")
    return out


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    """Put back every original this corpus still holds, but a row a later
    pass took over (`taken_over`), which is left whole and named."""
    path = path or LEDGER
    return refile.revert_cells(conn, path, owner=PROPOSER,
                               leave=taken_over(conn, path))


def report(conn: sqlite3.Connection, got: dict) -> None:
    null = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE regnal_year IS NULL").fetchone()[0]
    print(f"  regnal_year IS NULL: {null:,}")
    print(f"  crown rows with no full date (or one graded uncertain) and no"
          " stated or counted regnal"
          f" year: {got['seen']:,}")
    for cls, n in got["classes"].most_common():
        parts = ", ".join(f"{k} {v:,}" for k, v in
                          got["series"][cls].most_common())
        print(f"    {n:7,}  {cls}\n             {parts}")
    print(f"  of those between, canonical: {got['canonical']:,}; by the run"
          " of rows with no stated year they stand in: " +
          ", ".join(f"{k} {got['runs'][k]:,}" for k in
                    ("1", "2-5", "6-20", "21-100", "over 100")))
    ok = writable(got)
    written = sum(1 for r in ok if r["mark"] == MARK)
    print(f"  written ({', '.join(SERIES)}): {written:,}; to write:"
          f" {len(ok) - written:,}; of those, with rows between their two"
          f" stated rows whose own dates give the same year:"
          f" {sum(1 for r in ok if r['counted_inside']):,}")
    by = collections.Counter(r.get("by") for r in ok)
    canon = sum(1 for r in ok if r.get("by") == DATED and r["canonical"])
    refuted = sum(1 for r in ok if r.get("refuted"))
    print(f"  by {STATED}: {by[STATED]:,}; by {DATED}, where those"
          f" disagree or one side states none: {by[DATED] - refuted:,}, or"
          f" state one year the rows counted between them do not:"
          f" {refuted:,} ({canon:,} of the {by[DATED]:,} by {DATED}"
          " canonical)")
    held = collections.Counter(refusal(r) for r in got["rows"]
                               if refusal(r) is not None)
    for why, n in held.most_common():
        print(f"    left: {n:,}  {why}")


def report_calibration(cal: dict) -> None:
    print("  the rule asked of rows that state a year (bracket >= g away):")
    for g, t in cal.items():
        judged = t["agree"] + t["disagree"]
        pct = 100 * t["disagree"] / judged if judged else 0.0
        print(f"    g={g:<3} agree {t['agree']:,}, disagree {t['disagree']:,}"
              f" ({pct:.3f}%); split {t['split']:,}, one side {t['none']:,}")
        by: dict = collections.defaultdict(lambda: [0, 0])
        for (s, ok), n in t["series"].items():
            by[s][0 if ok else 1] += n
        print("          " + ", ".join(
            f"{s} {v[1]:,} of {v[0] + v[1]:,}" for s, v in sorted(by.items())))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.regnalbetween",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: --apply and"
                               " --revert write it)")
    ap.add_argument("--calibrate", action="store_true",
                    help="also ask the rule of every row that states a year")
    ap.add_argument("--apply", action="store_true",
                    help="write the years and their marks (ledger first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--islands", action="store_true",
                    help="a report: name the rows `island_year` refuses"
                         " (writes nothing)")
    ap.add_argument("--without-turnover-day", action="store_true",
                    help="a report: the rows the default writes that a year"
                         " counted from the first day of the next year"
                         " alone would refuse without the rule (writes"
                         " nothing)")
    args = ap.parse_args(argv)
    if args.apply and args.revert:
        print("  --apply and --revert together: nothing done", file=sys.stderr)
        return 2
    if args.islands and (args.apply or args.revert):
        print("  --islands is a report: nothing written", file=sys.stderr)
        return 2
    if args.without_turnover_day and (args.apply or args.revert):
        print("  --without-turnover-day is a report: nothing written",
              file=sys.stderr)
        return 2
    if not args.revert:
        from etl.collapsedday import HeldUnreadable
        try:
            held_by_name()
        except HeldUnreadable as e:
            print(f"  {e}", file=sys.stderr)
            return 2
    if args.without_turnover_day:
        conn = connect(args.db, readonly=True)
        plain = {r["slug"]: refusal(r)
                 for r in survey(conn, turnover_day=False)["rows"]}
        got = survey(conn)
        freed = [r for r in got["rows"] if refusal(r) is None
                 and plain.get(r["slug"]) is not None]
        print(f"  {len(freed):,} row{'' if len(freed) == 1 else 's'} the"
              " default writes (or holds) that a year counted from the"
              " first day of the next year alone would refuse without the"
              " rule:")
        for r in freed:
            print(f"    {r['slug']}  {r['king']} {r['regnal_year']}"
                  f" (refused without it: {plain[r['slug']][:60]})")
        return 0
    if args.islands:
        conn = connect(args.db, readonly=True)
        got = survey(conn, islands=True)
        hit = [r for r in got["rows"] if refusal(r) == ISLAND]
        written = [r for r in hit if r["mark"] == MARK]
        alone = [r for r in hit if r["mark"] != MARK
                 and refusal(dict(r, island=None)) is None]
        print(f"  {len(hit):,} rows between rows of one year sit in an"
              f" island of it: {len(written):,} written (put back through a"
              f" ledger cut to their cells), {len(hit) - len(written):,} not"
              f" ({len(alone):,} of them refused by this guard alone)")
        for r in hit:
            print(f"    {r['slug']}  {r['king']} {r['regnal_year']}, its run"
                  f" inside {r['island']}"
                  f"{'  (written)' if r['mark'] == MARK else ''}")
        return 0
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
    if args.apply and rfd.ensure_flag(conn):
        print(f"  added entries.{rfd.FLAG}")
    got = survey(conn)
    if not got["seen"] and not conn.execute(
            "SELECT COUNT(*) FROM entries").fetchone()[0]:
        print("  no entry was read: is this the corpus?", file=sys.stderr)
        return 2
    report(conn, got)
    bad = stale(conn, got)
    if bad:
        print(f"  STALE: {len(bad):,} written years the rows either side no"
              f" longer give (first: {bad[0]}); --revert, then --apply")
    if args.calibrate:
        report_calibration(calibrate(conn))
    if args.apply:
        n = apply(conn, proposals(got), args.ledger)
        print(f"\n  wrote {n:,} cells ({n // 2:,} rows) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        report(conn, survey(conn))
        print("  companions: etl.db.stamp_corpus; no date moved, so no"
              " refile, sequence, facet or lifetime-band pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
