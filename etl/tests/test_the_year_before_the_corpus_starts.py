"""The corpus deleted the evidence that would have moved its own floor.

126 entries in the served corpus carry `year = 1198` and no date at all. Read
as "a year before the corpus starts" they look like misread numerals. They are
not. They are the opening letters of Innocent III, elected 8 January 1198, and
the Calendar of Entries in the Papal Registers prints its own span on its own
title page as "A.D. 1198-1304" -- which `etl.aalt.parse_papal.title_range`
already reads and `etl/tests/test_parse_papal.py` already asserts.

WHAT TOOK THEM. `etl.db._outside_the_reigns` measures the corpus's floor from
the `monarchs` table, and the earliest king this corpus enumerates is John,
acceded 1199. So `repair_impossible_dates` withdrew every 1198 date as a
fabrication, keeping the year and month and dropping the day. The floor then
measured itself from what was left and reported 1199, which is how a guard
comes to delete the evidence that would have moved it.

THE CONTROL THAT PROVES IT, measured on the served corpus. Of the 126 papal
entries dated 1198 with no `entry_date`, **112 hold a Roman-calendar day in
`raw_date_text` that recomputes exactly** ("12 Kal. Dec." + 1198) and 14 print
no day at all ("n.d."). Of the 558 papal entries with no `entry_date` whose
year is INSIDE 1199-1509 -- the same series, the same parser, the same
columns -- **0 recompute**. The two groups differ in one variable, the year,
and that variable is the only thing `_outside_the_reigns` looks at.

WHY THE GUARD STILL HAS TO EXIST. 113 entries really were dated 1001, 1019 and
1025 from a margin that printed "November 3" and no year: a year supplied from
nothing. The fix is not to lower the floor but to notice that the floor is the
reigns of the English crown, and one series in this corpus was not issued by
it. `etl.itemtypes.NON_CROWN_SERIES` already says so -- a papal letter "falls
inside a reign without being an act of it" -- so it is that list, not a new
one, that decides which rows the reigns may bound.
"""
import sqlite3

import pytest

from etl.db import (NON_CROWN_FLOOR, repair_dates_below_the_reigns,
                    repair_impossible_dates)
from etl.itemtypes import NON_CROWN_SERIES


@pytest.fixture()
def db():
    """A corpus shaped like the served one: reigns from John, two series."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT,"
        " reign_start TEXT, reign_end TEXT);"
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, roll_type_id INTEGER,"
        " raw_date_text TEXT, entry_date TEXT, date_confidence TEXT,"
        " year INTEGER, month INTEGER);"
        "INSERT INTO monarchs VALUES (1,'john','1199-05-27','1216-10-19'),"
        " (2,'hen7','1485-08-01','1509-12-31');"
        "INSERT INTO roll_types VALUES (1,'papal'), (2,'patent');")
    return c


PAPAL, PATENT = 1, 2


def _add(db, **kw):
    kw.setdefault("roll_type_id", PAPAL)
    cols = ", ".join(kw)
    db.execute(f"INSERT INTO entries ({cols})"
               f" VALUES ({', '.join('?' * len(kw))})", tuple(kw.values()))
    db.commit()
    return db.execute("SELECT last_insert_rowid()").fetchone()[0]


def _row(db, eid):
    return db.execute("SELECT * FROM entries WHERE id = ?", (eid,)).fetchone()


# ---------------------------------------------------------------------------
# the floor: whose reigns bound whose records
# ---------------------------------------------------------------------------

def test_a_papal_letter_of_1198_keeps_its_date(db):
    """The one the corpus lost 126 times. Innocent III, before John."""
    eid = _add(db, roll_type_id=PAPAL, entry_date="1198-11-20",
               date_confidence="inferred", year=1198, month=11)
    assert repair_impossible_dates(db, quiet=True) == 0
    assert _row(db, eid)["entry_date"] == "1198-11-20"
    assert _row(db, eid)["date_confidence"] == "inferred"


def test_a_patent_roll_of_1198_still_loses_its_date(db):
    """The crown's own records ARE bounded by the crown's own reigns.

    There was no chancery enrolment in 1198 that this corpus holds: John
    acceded in 1199 and the Patent Rolls begin with him. A patent entry dated
    1198 is a misread numeral, and the same row in the same year is refused
    for the patent series and kept for the papal one -- which is the whole
    claim this change makes, asserted in one pair."""
    eid = _add(db, roll_type_id=PATENT, entry_date="1198-11-20",
               date_confidence="inferred", year=1198, month=11)
    assert repair_impossible_dates(db, quiet=True) == 1
    assert _row(db, eid)["entry_date"] is None
    assert _row(db, eid)["date_confidence"] == "uncertain"
    assert _row(db, eid)["year"] == 1198          # the evidence is kept
    assert _row(db, eid)["month"] == 11


def test_a_papal_letter_of_1001_is_still_a_fabrication(db):
    """Lowering the floor for one series is not removing it.

    1001 is the year the inquisition margins produced out of nothing. Nothing
    in the Papal Registers reaches before the pontificate this series opens
    with, so the non-crown floor refuses it exactly as the reign floor did."""
    eid = _add(db, roll_type_id=PAPAL, entry_date="1001-11-03",
               date_confidence="inferred", year=1001, month=11)
    assert repair_impossible_dates(db, quiet=True) == 1
    assert _row(db, eid)["entry_date"] is None


def test_the_ceiling_is_unchanged_for_every_series(db):
    """Only the floor moves. A date after the last king is still refused."""
    a = _add(db, roll_type_id=PAPAL, entry_date="1594-02-18", year=1594)
    b = _add(db, roll_type_id=PATENT, entry_date="1594-02-18", year=1594)
    assert repair_impossible_dates(db, quiet=True) == 2
    assert _row(db, a)["entry_date"] is None and _row(db, b)["entry_date"] is None


def test_an_impossible_day_is_still_withdrawn(db):
    """"May 0" is not a date whatever series printed it."""
    eid = _add(db, roll_type_id=PAPAL, entry_date="1273-05-00", year=1273,
               month=5)
    assert repair_impossible_dates(db, quiet=True) == 1
    assert _row(db, eid)["entry_date"] is None


def test_the_floor_holds_without_a_roll_types_table():
    """A fixture with no series column must not crash the build's own repair.

    `etl.db` is imported by every pass here and several minimal fixtures have
    no `roll_types`. The guard degrades to the reign floor for everything
    rather than raising, which is the conservative direction: it withdraws
    more, never less."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT,"
        " reign_start TEXT, reign_end TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_date TEXT,"
        " date_confidence TEXT, year INTEGER, month INTEGER);"
        "INSERT INTO monarchs VALUES (1,'john','1199-05-27','1216-10-19');"
        "INSERT INTO entries (entry_date, year) VALUES ('1198-11-20', 1198);")
    assert repair_impossible_dates(c, quiet=True) == 1


def test_the_non_crown_floor_is_the_series_own_printed_span():
    """The number is the book's, not a guess, and it is read from the book.

    `etl.aalt.parse_papal.title_range` reads "A.D. 1198-1304." off the title
    page of Calendar of Entries in the Papal Registers vol. I, and
    `etl/tests/test_parse_papal.py::title_range` already asserts that pair.
    This ties the floor to it, so a session that changes one has to change the
    other."""
    from etl.aalt.parse_papal import title_range
    from etl.tests.test_parse_papal import VOLUME
    printed = title_range(VOLUME)         # the very fixture that test asserts
    assert printed == (1198, 1304)
    assert NON_CROWN_FLOOR == printed[0]
    assert NON_CROWN_SERIES == {"papal"}          # the floor covers this list


# ---------------------------------------------------------------------------
# the repair: giving back the day the floor took
# ---------------------------------------------------------------------------

def test_the_day_comes_back_from_the_words_the_book_printed(db):
    """12 Kal. Dec. 1198 is 20 November 1198, by the same arithmetic that
    dated the entry on the next page."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="12 Kal. Dec.",
               entry_date=None, date_confidence="uncertain", year=1198,
               month=11)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["restored"] == 1
    assert _row(db, eid)["entry_date"] == "1198-11-20"
    assert _row(db, eid)["month"] == 11


def test_a_day_counting_back_into_the_year_before_is_refused(db):
    """The Roman calendar counts backwards, so a head of 1198 can print a day
    that falls in 1197 -- "4 Kal. Jan." is 29 December.

    Writing it would put a date below the floor that `repair_impossible_dates`
    then withdraws on the next rebuild, and the two passes would fight over
    the row for ever. None of the 126 does this, measured; the guard is here
    because the arithmetic allows it and a silent drop would hide it."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="4 Kal. Jan.",
               date_confidence="uncertain", year=1198, month=12)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["below_the_floor"] == 1 and got["restored"] == 0
    assert _row(db, eid)["entry_date"] is None


def test_a_bare_kalends_of_january_is_refused(db):
    """The one refusal about the reading rather than the arithmetic.

    "Kal. Jan." resolves to 1 January, the first day of the year the running
    head states, so it becomes the corpus's own advertised floor -- and a
    numeral the scan lost looks exactly like a numeral the book never
    printed. Three of the served corpus's 112 read this way, and a third scan
    of the same Vatican folio (f.126d) prints "16 KaL Jan." for the same act.
    A bare Kalends of any OTHER month is kept: it is an ordinary form and it
    cannot move a floor."""
    jan = _add(db, roll_type_id=PAPAL, raw_date_text="Kal. Jan.",
               date_confidence="uncertain", year=1198, month=1)
    may = _add(db, roll_type_id=PAPAL, raw_date_text="Kal. May.",
               date_confidence="uncertain", year=1198, month=5)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["bare_kalends_of_january"] == 1 and got["restored"] == 1
    assert _row(db, jan)["entry_date"] is None
    assert _row(db, may)["entry_date"] == "1198-05-01"


def test_a_numbered_kalends_of_january_is_refused_by_the_other_guard(db):
    """And the two refusals meet on the same form, which is worth seeing.

    "16 Kal. Jan." is the reading the third scan of f.126d preserves. It
    states its own day, so the bare-Kalends rule does not apply — but the
    Kalends of January are counted back from 1 January, and `roman_day`
    counts from 1 January of the year it is GIVEN, so under a head of 1198 it
    resolves to 17 December 1197. Whether the register means December 1197 or
    December 1198 is `etl.aalt.parse_papal`'s question and not this pass's,
    and until it is answered the date is ambiguous. The floor guard refuses
    it, so nothing is written either way."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="16 Kal. Jan.",
               date_confidence="uncertain", year=1198, month=12)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["below_the_floor"] == 1 and got["restored"] == 0
    assert _row(db, eid)["entry_date"] is None


def test_it_does_not_touch_the_month(db):
    """The withdrawal kept the month and it is already the resolved one, 112
    of 112 on the served corpus. `repair_missing_year_month` owns that
    column; this pass writes `entry_date` and `date_confidence` and nothing
    else, which is what makes "what changed" answerable in one query."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="8 Kal. May.",
               date_confidence="uncertain", year=1198, month=4)
    before = dict(_row(db, eid))
    repair_dates_below_the_reigns(db, quiet=True)
    after = dict(_row(db, eid))
    assert after["entry_date"] == "1198-04-24"
    assert {k for k in before if before[k] != after[k]} == {
        "entry_date", "date_confidence"}


def test_a_restored_date_is_graded_inferred_not_exact(db):
    """The same grade `parse_papal._build_row` gives a date it computes, so a
    restored row is indistinguishable from one the parser never lost. It is
    not `exact`: the day is arithmetic on a Roman numeral, not a stated day."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="3 Non. June.",
               date_confidence="uncertain", year=1198, month=6)
    repair_dates_below_the_reigns(db, quiet=True)
    assert _row(db, eid)["date_confidence"] == "inferred"
    assert _row(db, eid)["entry_date"] == "1198-06-03"


def test_an_entry_the_book_left_undated_stays_undated(db):
    """"n.d." is the editors saying the letter carries no date. Decision 3:
    no printed day yields no ISO date, and the year it does have survives."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="n.d.",
               date_confidence="uncertain", year=1198)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["no_printed_day"] == 1 and got["restored"] == 0
    assert _row(db, eid)["entry_date"] is None
    assert _row(db, eid)["year"] == 1198


def test_it_never_overwrites_a_date_the_corpus_already_holds(db):
    """It only ever adds. A row that is already dated is not a candidate,
    however wrong its date looks, because correcting one is a different
    judgement from restoring one that was withdrawn."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="12 Kal. Dec.",
               entry_date="1198-01-01", date_confidence="exact", year=1198)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["restored"] == 0
    assert _row(db, eid)["entry_date"] == "1198-01-01"
    assert _row(db, eid)["date_confidence"] == "exact"


def test_it_leaves_the_crown_series_alone(db):
    """A patent roll dated 1198 is a misreading, and this pass is not the
    place to decide otherwise. Same words, same year, other series."""
    eid = _add(db, roll_type_id=PATENT, raw_date_text="12 Kal. Dec.",
               date_confidence="uncertain", year=1198, month=11)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["restored"] == 0
    assert _row(db, eid)["entry_date"] is None


def test_it_leaves_rows_inside_the_reigns_alone(db):
    """The 558 undated papal rows inside 1199-1509 are undated for their own
    reasons -- measured, 0 of them recompute -- and this pass is about the
    floor, not about dating whatever it can."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="12 Kal. Dec.",
               date_confidence="uncertain", year=1250, month=11)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["restored"] == 0 and got["examined"] == 0
    assert _row(db, eid)["entry_date"] is None


def test_it_refuses_a_year_below_the_series_own_floor(db):
    """A papal row dated 1001 is the fabrication the guard exists for. It is
    not a withdrawal to undo, so it is never a candidate."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="12 Kal. Dec.",
               date_confidence="uncertain", year=1001, month=11)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["restored"] == 0 and got["examined"] == 0
    assert _row(db, eid)["entry_date"] is None


def test_it_says_how_much_it_saw(db):
    """This project has shipped a check that matched nothing and read as a
    pass. Every row considered is counted, so a selector that stops matching
    reports zero examined instead of zero to do."""
    _add(db, roll_type_id=PAPAL, raw_date_text="12 Kal. Dec.",
         date_confidence="uncertain", year=1198, month=11)
    _add(db, roll_type_id=PAPAL, raw_date_text="n.d.",
         date_confidence="uncertain", year=1198)
    _add(db, roll_type_id=PAPAL, raw_date_text="47 Kal. Dec.",
         date_confidence="uncertain", year=1198, month=11)
    _add(db, roll_type_id=PAPAL, raw_date_text="4 Kal. Jan.",
         date_confidence="uncertain", year=1198, month=12)
    _add(db, roll_type_id=PAPAL, raw_date_text="Kal. Jan.",
         date_confidence="uncertain", year=1198, month=1)
    got = repair_dates_below_the_reigns(db, quiet=True)
    assert got["examined"] == 5
    assert got["restored"] == 1
    assert got["no_printed_day"] == 1
    assert got["unreadable"] == 1
    assert got["below_the_floor"] == 1
    assert got["bare_kalends_of_january"] == 1
    # every row landed in exactly one bucket, and the buckets add up
    assert got["examined"] == sum(v for k, v in got.items() if k != "examined")


def test_an_unreadable_roman_numeral_yields_no_date(db):
    """"47 Kal. Dec." is not a day in any month. Decision 3: no fabrication,
    and the row keeps the year it has evidence for."""
    eid = _add(db, roll_type_id=PAPAL, raw_date_text="47 Kal. Dec.",
               date_confidence="uncertain", year=1198, month=11)
    repair_dates_below_the_reigns(db, quiet=True)
    assert _row(db, eid)["entry_date"] is None
    assert _row(db, eid)["year"] == 1198


def test_the_repair_survives_a_corpus_with_no_roll_types():
    """Same fixtures as the floor test. It finds nothing and says so."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT,"
        " reign_start TEXT, reign_end TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, raw_date_text TEXT,"
        " entry_date TEXT, date_confidence TEXT, year INTEGER, month INTEGER);"
        "INSERT INTO monarchs VALUES (1,'john','1199-05-27','1216-10-19');")
    assert repair_dates_below_the_reigns(c, quiet=True)["examined"] == 0


# ---------------------------------------------------------------------------
# the other two places that held the same wrong assumption
# ---------------------------------------------------------------------------

def _gate_db():
    """A corpus the correctness gate can read: reigns, series, entries."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT,"
        " reign_start TEXT, reign_end TEXT);"
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, monarch_id INTEGER,"
        " volume_id INTEGER, roll_type_id INTEGER, entry_date TEXT,"
        " date_confidence TEXT, year INTEGER, month INTEGER);"
        "INSERT INTO monarchs VALUES (1,'edw1','1272-11-20','1307-07-07'),"
        " (2,'hen7','1485-08-01','1509-12-31');"
        "INSERT INTO roll_types VALUES (1,'papal'), (2,'patent');"
        "INSERT INTO volumes VALUES (1, 1);")
    return c


def _results(db, check):
    from etl.verify import Checks
    ck = Checks()
    check(db, ck)
    return ck.results


def test_the_gate_stops_asking_a_papal_letter_about_a_kings_reign():
    """The 112 are filed under Edward I because that is where the volume's
    undated entries go, and Edward I was born in 1239. Judged by his reign
    they all fail; judged by the corpus's own span they are all right, which
    is the question worth asking of a record the crown did not issue."""
    from etl.verify import FAIL, PASS, check_reign_bounds
    db = _gate_db()
    db.execute("INSERT INTO entries (monarch_id, volume_id, roll_type_id,"
               " entry_date, date_confidence) VALUES (1,1,1,'1198-11-20',"
               " 'inferred')")
    got = _results(db, check_reign_bounds)
    assert got[0][0] == PASS                  # not judged by Edward I's reign
    assert got[1][0] == PASS                  # inside the corpus's own span
    assert "1 dated papal records, all inside" in got[1][2]

    db.execute("INSERT INTO entries (monarch_id, volume_id, roll_type_id,"
               " entry_date, date_confidence) VALUES (1,1,2,'1198-11-20',"
               " 'inferred')")
    assert _results(db, check_reign_bounds)[0][0] == FAIL   # a patent roll is


def test_the_gate_still_refuses_a_papal_date_outside_the_corpus():
    """Not judged by a reign is not unjudged. 1001 fails, and the failure
    says how many rows it looked at."""
    from etl.verify import FAIL, check_reign_bounds
    db = _gate_db()
    db.execute("INSERT INTO entries (monarch_id, volume_id, roll_type_id,"
               " entry_date, date_confidence) VALUES (1,1,1,'1001-11-03',"
               " 'inferred'), (1,1,1,'1198-11-20','inferred')")
    got = _results(db, check_reign_bounds)
    assert got[1][0] == FAIL
    assert "1 of 2" in got[1][2]


def test_the_gate_degrades_on_a_fixture_with_no_series():
    """Several fixtures have no `roll_types`. The old question is asked of
    everything and the new one is not asked at all, rather than raising."""
    from etl.verify import FAIL, check_reign_bounds
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, monarch_id INTEGER,"
        " entry_date TEXT, date_confidence TEXT);"
        "INSERT INTO monarchs (id, short_code) VALUES (1, 'edw1');"
        "INSERT INTO entries (monarch_id, entry_date, date_confidence)"
        " VALUES (1, '1198-11-20', 'inferred');")
    got = _results(c, check_reign_bounds)
    assert len(got) == 1 and got[0][0] == FAIL


def test_refile_does_not_mark_a_papal_date_uncertain():
    """`etl.refile` marks a date no reign contains `uncertain`, and would
    have undone this repair on the next run: 112 restored dates, then one
    `--apply` and all 112 doubtful again. A record the crown did not issue
    keeps its date and its grade, and is counted separately so the number
    stays visible."""
    from etl.refile import refile
    db = _gate_db()
    db.execute("INSERT INTO entries (monarch_id, volume_id, roll_type_id,"
               " entry_date, date_confidence) VALUES"
               " (1,1,1,'1198-11-20','inferred'),"      # Innocent III
               " (1,1,2,'1198-11-20','inferred')")      # a patent roll
    s = refile(db, apply=True, quiet=True)
    assert len(s["outside_no_fault"]) == 1
    assert len(s["unreigned"]) == 1
    rows = dict(db.execute("SELECT roll_type_id, date_confidence FROM entries"
                           " ORDER BY roll_type_id").fetchall())
    assert rows[1] == "inferred"              # papal: kept
    assert rows[2] == "uncertain"             # crown: still marked


def test_the_two_passes_agree(db):
    """The repair must restore exactly what the guard would no longer take.

    Run the restore, then run the guard over the result: a date the guard
    withdraws again is one the restore should never have written, and the
    pair of them would loop on every rebuild."""
    _add(db, roll_type_id=PAPAL, raw_date_text="12 Kal. Dec.",
         date_confidence="uncertain", year=1198, month=11)
    _add(db, roll_type_id=PAPAL, raw_date_text="Kal. May.",
         date_confidence="uncertain", year=1198, month=5)
    assert repair_dates_below_the_reigns(db, quiet=True)["restored"] == 2
    assert repair_impossible_dates(db, quiet=True) == 0
