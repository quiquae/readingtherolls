"""The year a page prints, misread in its hundreds digit, meeting its run.

`docs/GAP-DATES.md` carried it as class 1 of the undated entries: 592 rows
whose run's head gives their own day a date, on a page printing another
year, "most of them the page's margin misread in its hundreds digit", which
a human with the scans could license as a rule the way the decade rule was.
On 2026-11-10 the 478 whose page year differs in the hundreds digit alone sat
on 48 leaves of 8 volumes, and all 48 margin years were cropped and read: 47
print the run's year (`1254.` read `1954.`) and one, leaf 494 of Close Rolls
1354-60, prints the book's own misprint `1258.` beside acts of 1358.

These are the properties that make the dating safe:

  * the page year differs from the run's in the HUNDREDS digit and nowhere
    else: a units or decade digit is what a turnover or another misreading
    leaves, two digits are no witness, and the equal year is the undated
    repair's of 2026-10-01, left to it;
  * a page printing more than one year is no witness;
  * the undated repair's own refusal of the same row is unchanged;
  * four columns move and nothing else, apply and revert return the corpus
    to its bytes, a second run finds nothing, and the class has a ceiling.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    _ledger, _open)
from etl.tests.test_the_year_the_parser_held_back import (       # noqa: E402
    TEXT, _held_corpus, _page, _pages_for, _state)


def _hundreds(db, pages):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return regnalmisread.hundreds_proposals(conn, got, pages), got


def _left(got, words):
    return any("held" in slugs and words in why
               for why, slugs in got["hundreds_left"].items())


@pytest.mark.parametrize("printed, run, ok", [
    (1954, 1254, True),     # a 2 read as 9, patentrollsreig00offigoog
    (1351, 1251, True),     # a 2 read as 3
    (1802, 1302, True),     # a 3 read as 8
    (1503, 1303, True),     # a 3 read as 5, calendarofclose05grea
    (1258, 1358, True),     # the book's own misprint, calendarofcloser10grea
    (1254, 1254, False),    # the same year: the undated repair's
    (1264, 1254, False),    # the decade digit
    (1255, 1254, False),    # the units digit: a turnover looks the same
    (2254, 1254, False),    # the thousands digit
    (1964, 1254, False),    # two digits
    (954, 1254, False),     # a digit lost
])
def test_the_hundreds_digit_and_no_other(printed, run, ok):
    assert regnalmisread._hundreds_misread(printed, run) is ok


def test_a_page_printing_its_runs_year_hundreds_misread_is_dated(tmp_path):
    db = _held_corpus(tmp_path)
    props, _ = _hundreds(db, _pages_for(_page(96, 1351)))
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    # 35 Henry III's 28 January is 1251, and leaf 96 prints `1251.` read
    # `1351.`: the date is the run's, the page year as READ.
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (p["old_year"], int(p["new_year"])) == ("", 1251)
    assert int(p["page_year"]) == 1351
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert p["note"] == ("the page prints 1351 for 1251: 2 read as 3 in the"
                         " hundreds digit")


def test_the_undated_repair_still_leaves_it(tmp_path):
    """The repair of 2026-10-01 asks for an EQUAL year, and still does."""
    db = _held_corpus(tmp_path)
    conn = _open(db)
    got = regnalmisread.survey(conn)
    assert regnalmisread.held_proposals(
        conn, got, _pages_for(_page(96, 1351))) == []


def test_a_page_printing_its_runs_year_is_left_to_the_undated_repair(tmp_path):
    db = _held_corpus(tmp_path)
    props, got = _hundreds(db, _pages_for(_page(96, 1251)))
    assert props == []
    assert _left(got, "undated repair")


@pytest.mark.parametrize("year", [1261, 1252, 1961])
def test_a_page_another_way_out_is_left(tmp_path, year):
    db = _held_corpus(tmp_path)
    props, got = _hundreds(db, _pages_for(_page(96, year)))
    assert props == []
    assert _left(got, "hundreds digit alone")


def test_a_page_printing_two_years_is_left(tmp_path):
    """The year recorded is the one in force where the entry begins, so a
    page printing two is no witness to any act on it."""
    lines, _, leaf = _page(96, 1351)
    lines.append([(205, "1352.")])
    lines.append([(205, "Feb."), (260, "2."),
                  (430, "Protection for the abbot of Westminster.")])
    db = _held_corpus(tmp_path)
    props, got = _hundreds(db, _pages_for((lines, None, leaf)))
    assert props == []
    assert _left(got, "more than one year")


def test_a_volume_with_no_page_is_left(tmp_path):
    db = _held_corpus(tmp_path)
    props, got = _hundreds(db, lambda ident: None)
    assert props == []
    assert _left(got, "no page")


def _apply(db, path, pages):
    props, _ = _hundreds(db, pages)
    regnalmisread.write_ledger(props, path, ledger=regnalmisread.HUNDREDS)
    return regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(path,
                                             ledger=regnalmisread.HUNDREDS),
        path, ledger=regnalmisread.HUNDREDS)


def test_four_columns_move_and_the_revert_returns_the_bytes(tmp_path):
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    before = _state(_open(db))
    assert _apply(db, path, _pages_for(_page(96, 1351))) == 1
    after = _state(_open(db))
    assert after["held"] == ("held", "1251-01-28", 1251, 1, 35, "inferred",
                             96, "Jan. 28", TEXT)
    assert {k: v for k, v in after.items() if k != "held"} == {
        k: v for k, v in before.items() if k != "held"}
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(path,
                                             ledger=regnalmisread.HUNDREDS),
        path, ledger=regnalmisread.HUNDREDS) == 1
    assert _state(_open(db)) == before


def test_a_second_run_finds_nothing_to_do(tmp_path):
    db = _held_corpus(tmp_path)
    _apply(db, _ledger(tmp_path), _pages_for(_page(96, 1351)))
    props, _ = _hundreds(db, _pages_for(_page(96, 1351)))
    assert props == []


def test_it_keeps_its_own_ledger():
    """`--revert --only hundreds` must not undo the 235 of 2026-10-01."""
    assert regnalmisread.HUNDREDS.path != regnalmisread.HELD.path
    assert regnalmisread.HUNDREDS.moves == regnalmisread.HELD.moves
    assert "hundreds" in regnalmisread.DONE


def test_more_than_the_class_is_an_error_not_a_shorter_list(tmp_path,
                                                            monkeypatch):
    monkeypatch.setattr(regnalmisread, "MAX_HUNDREDS", 0)
    db = _held_corpus(tmp_path)
    with pytest.raises(regnalmisread.TooManyHundredsToDate):
        _hundreds(db, _pages_for(_page(96, 1351)))
