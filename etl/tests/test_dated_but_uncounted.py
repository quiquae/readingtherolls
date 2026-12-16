"""A dated entry that no measure can count, and a year no reader can reach.

Two ways this corpus has reported a hole where there is none, or a fill where
there is nothing, and neither is about a date being WRONG:

* A row can hold `entry_date` and a NULL `year`. Every year measure here reads
  the column, not the string, so the writ is dated on its own page and absent
  from every count. `etl.aalt.parse_latin` carried a date through a "Teste ut
  supra" clause without the year, and the served corpus holds 12,488 rows like
  that, 8,185 of them dated better than uncertain, mostly in the Latin Close
  Roll volumes of Henry III.
* A year can be held only in a source the public build strips. The served
  corpus is the REF-stripped one, so those years show a reader nothing, while
  the gap report called them done and no scan was ever sought: thirteen Patent
  Roll years, 8,535 entries.

The first is repaired, the second is measured differently, and both are asked
of a finished build so neither can come back quietly.
"""
import sqlite3

import pytest

from etl.aalt.gapfill import years_held
from etl.db import repair_missing_year_month
from etl.slim_db import PUBLIC_STRIPPED_SOURCES
from etl.verify import FAIL, PASS, Checks, check_dated_entries_carry_their_year


@pytest.fixture()
def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " roll_type_id INTEGER, source TEXT, entry_date TEXT, year INTEGER,"
        " month INTEGER, date_confidence TEXT);"
        "INSERT INTO volumes (id, volume_code) VALUES (1, 'close/ia_vol6');"
        "INSERT INTO roll_types (id, code) VALUES (1, 'close'), (2, 'patent');")
    return c


def _add(db, **kw):
    kw.setdefault("volume_id", 1)
    kw.setdefault("roll_type_id", 1)
    kw.setdefault("source", "ia")
    cols = ", ".join(kw)
    db.execute(f"INSERT INTO entries ({cols}) VALUES"
               f" ({', '.join('?' * len(kw))})", tuple(kw.values()))
    db.commit()


def _status(db, check):
    ck = Checks()
    check(db, ck)
    return ck.results[0][0]


# ---------------------------------------------------------------------------
# the repair
# ---------------------------------------------------------------------------

def test_a_dated_row_gets_the_year_of_its_own_date(db):
    """Nothing is inferred: the year is read off the date already stored."""
    _add(db, entry_date="1251-05-11", date_confidence="inferred")
    assert repair_missing_year_month(db, quiet=True) == 1
    r = db.execute("SELECT year, month, entry_date, date_confidence"
                   " FROM entries").fetchone()
    assert (r["year"], r["month"]) == (1251, 5)
    assert r["entry_date"] == "1251-05-11"      # the day is not touched
    assert r["date_confidence"] == "inferred"   # nor is the confidence


def test_the_repair_never_overwrites_a_year_already_there(db):
    """A stored year is somebody's reading; this pass only fills a blank."""
    _add(db, entry_date="1251-05-11", year=1251, month=5,
         date_confidence="exact")
    assert repair_missing_year_month(db, quiet=True) == 0


def test_an_undated_row_is_left_undated(db):
    """The whole point is that no date is invented. A row with no date has no
    year to recover, and `repair_impossible_dates` may have just taken the day
    off it on purpose."""
    _add(db, entry_date=None, year=1273, month=5, date_confidence="uncertain")
    assert repair_missing_year_month(db, quiet=True) == 0
    assert db.execute("SELECT entry_date FROM entries").fetchone()[0] is None


def test_an_uncertain_date_still_gets_its_year(db):
    """Uncertain is a claim about the DAY, not about whether the row exists;
    the year measures filter on the confidence themselves."""
    _add(db, entry_date="1251-05-11", date_confidence="uncertain")
    assert repair_missing_year_month(db, quiet=True) == 1
    assert db.execute("SELECT year FROM entries").fetchone()[0] == 1251


# ---------------------------------------------------------------------------
# the guard
# ---------------------------------------------------------------------------

def test_a_build_fails_while_a_dated_row_cannot_be_counted(db):
    _add(db, entry_date="1251-05-11", date_confidence="inferred")
    assert _status(db, check_dated_entries_carry_their_year) == FAIL


def test_the_guard_passes_once_the_repair_has_run(db):
    _add(db, entry_date="1251-05-11", date_confidence="inferred")
    repair_missing_year_month(db, quiet=True)
    assert _status(db, check_dated_entries_carry_their_year) == PASS


def test_the_guard_names_the_volume_and_the_command(db):
    """A failure a reader cannot act on is a failure they walk past."""
    _add(db, entry_date="1251-05-11", date_confidence="inferred")
    ck = Checks()
    check_dated_entries_carry_their_year(db, ck)
    detail = ck.results[0][2]
    assert "close/ia_vol6" in detail
    assert "repair_missing_year_month" in detail


# ---------------------------------------------------------------------------
# the measure
# ---------------------------------------------------------------------------

def test_a_year_only_the_stripped_source_holds_is_not_held(db):
    """1266 Patent: 8,535 entries stood behind thirteen years like this one and
    readingtherolls.com showed none of them, because the public build strips
    the source they came from."""
    _add(db, roll_type_id=2, source="ref", entry_date="1266-06-01", year=1266,
         month=6, date_confidence="exact")
    assert 1266 not in years_held(db, "patent")


def test_a_year_the_public_corpus_carries_is_held(db):
    _add(db, roll_type_id=2, source="ia", entry_date="1266-06-01", year=1266,
         month=6, date_confidence="inferred")
    assert 1266 in years_held(db, "patent")


def test_one_public_entry_is_enough_beside_a_stripped_one(db):
    """The test is whether ANY reachable entry dates the year, not a majority."""
    _add(db, roll_type_id=2, source="ref", entry_date="1266-06-01", year=1266,
         month=6, date_confidence="exact")
    _add(db, roll_type_id=2, source="ia", entry_date="1266-07-02", year=1266,
         month=7, date_confidence="inferred")
    assert 1266 in years_held(db, "patent")


def test_an_uncertain_date_is_still_not_coverage(db):
    """The older of the two rules, unchanged: a misread numeral must not make
    a year look done."""
    _add(db, source="ia", entry_date="1300-01-01", year=1300, month=1,
         date_confidence="uncertain")
    assert 1300 not in years_held(db, "close")


def test_the_measure_and_the_deploy_read_one_list():
    """If these ever drift, the gap report describes a corpus nobody ships.
    `etl.slim_db` owns the list; `years_held` imports it rather than restating
    it, and this is the assertion that keeps it that way."""
    import inspect

    from etl.aalt import gapfill
    src = inspect.getsource(gapfill.years_held)
    assert "PUBLIC_STRIPPED_SOURCES" in src
    assert "ref" in PUBLIC_STRIPPED_SOURCES
