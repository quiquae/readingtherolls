"""A year centuries outside the reign is a misread, whatever its flag."""
import sqlite3

import pytest

from etl.verify import (A_LIFETIME, FAIL, PASS, Checks,
                        check_dates_belong_to_their_reign, check_reign_bounds)


@pytest.fixture()
def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, monarch_id INTEGER,"
        " entry_date TEXT, date_confidence TEXT);"
        "INSERT INTO monarchs (id, short_code) VALUES (1, 'edw3');")
    return c


def _entries(db, rows):
    db.executemany("INSERT INTO entries (monarch_id, entry_date,"
                   " date_confidence) VALUES (1,?,?)", rows)


def _status(db, check):
    ck = Checks()
    check(db, ck)
    return ck.results[0][0]


def test_a_date_inside_the_reign_passes(db):
    _entries(db, [("1340-05-01", "exact"), ("1355-11-30", "inferred")])
    assert _status(db, check_dates_belong_to_their_reign) == PASS


def test_uncertain_does_not_excuse_a_year_four_reigns_early(db):
    """"November 3" became 1001-11-03: the raw text carries no year at all,
    and something supplied one. Flagging it `uncertain` is what let it past
    the reign check, and `uncertain` was meant to say the DAY is doubtful."""
    _entries(db, [("1001-11-03", "uncertain")])
    assert _status(db, check_reign_bounds) == PASS          # the old gate
    assert _status(db, check_dates_belong_to_their_reign) == FAIL


def test_ordinary_uncertainty_is_still_excused(db):
    """A dateline read a regnal year early is ordinary, and flagging it is the
    honest answer. Only a whole lifetime out is a fabricated year: asked how
    far outside its reign each dated entry falls, the corpus answers in two
    groups with nothing between them."""
    _entries(db, [("1326-01-01", "uncertain"), ("1379-01-01", "uncertain")])
    assert _status(db, check_dates_belong_to_their_reign) == PASS


def test_the_line_is_where_the_corpus_puts_it(db):
    _entries(db, [(f"{1326 - A_LIFETIME + 1:04d}-01-01", "uncertain")])
    assert _status(db, check_dates_belong_to_their_reign) == PASS
    _entries(db, [(f"{1326 - A_LIFETIME - 2:04d}-01-01", "uncertain")])
    assert _status(db, check_dates_belong_to_their_reign) == FAIL


def test_an_undated_entry_is_not_a_wrong_date(db):
    _entries(db, [(None, "uncertain")])
    assert _status(db, check_dates_belong_to_their_reign) == PASS
