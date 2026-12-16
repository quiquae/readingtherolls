"""The year at the head of a page's margin, read on its scan, meeting its run.

`docs/GAP-DATES.md` carried it as "the 382 whose page prints a year
Tesseract mangled: the scan reads them, the TSV does not". On 2026-11-17 the
375 of them on a page the TSV reads no second year on sat on 48 leaves of 12
volumes, and the head of every margin was cropped and read: Tesseract had
read `1443.` as `14438`, `1253.` as `12538.`, or nothing. 44 print one year
and 4 print two (`data/aalt/page_years_seen.csv`).

These are the properties that make the dating safe:

  * it is the undated repair's rule, two printed witnesses EQUAL, with the
    page's year read on the scan where the TSV reads none;
  * a page read as another year, as two years, or not read, dates nothing;
  * a page whose TSV reads a year is left to the repairs that judge it;
  * four columns move and nothing else, apply and revert return the corpus
    to its bytes, a second run finds nothing, and the class has a ceiling;
  * the tracked reading says what it read: one four-digit year a confirmed
    page, two a rejected one.
"""
from __future__ import annotations

import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    _ledger, _open)
from etl.tests.test_the_year_the_parser_held_back import (       # noqa: E402
    IDENT, TEXT, _held_corpus, _page, _pages_for, _state)


def _reading(tmp_path, rows):
    """A page_years_seen.csv of (leaf, printed, status) rows for IDENT."""
    path = str(tmp_path / "page_years_seen.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["identifier", "leaf", "read_as", "printed", "status",
                    "decided_by", "note"])
        for leaf, printed, status in rows:
            w.writerow([IDENT, leaf, "12538.", printed, status, "a test", ""])
    return path


def _seen(db, pages, reading):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return regnalmisread.seen_proposals(conn, got, pages, reading), got


def _left(got, words):
    return any("held" in slugs and words in why
               for why, slugs in got["seen_left"].items())


def test_a_page_whose_scan_prints_its_runs_year_is_dated(tmp_path):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    props, _ = _seen(db, _pages_for(_page(96)), reading)
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    # 35 Henry III's 28 January is 1251, and the head of leaf 96's margin,
    # unread by the TSV, prints `1251.` on the scan.
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (p["old_year"], int(p["new_year"])) == ("", 1251)
    assert int(p["page_year"]) == 1251
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert "read on its scan" in p["note"]


def test_the_undated_repair_still_leaves_it(tmp_path):
    """Without the scan there is one witness, and the repair of 2026-10-01
    still says so."""
    db = _held_corpus(tmp_path)
    conn = _open(db)
    got = regnalmisread.survey(conn)
    assert regnalmisread.held_proposals(conn, got,
                                        _pages_for(_page(96))) == []


def test_a_leaf_not_read_is_left(tmp_path):
    db = _held_corpus(tmp_path)
    for rows in ([], [(95, "1251", "confirmed")], [(96, "1251", "proposed")]):
        reading = _reading(tmp_path, rows)
        props, got = _seen(db, _pages_for(_page(96)), reading)
        assert props == []
        assert _left(got, "has not been read")


def test_a_missing_reading_dates_nothing(tmp_path):
    db = _held_corpus(tmp_path)
    props, got = _seen(db, _pages_for(_page(96)),
                       str(tmp_path / "nowhere.csv"))
    assert props == []
    assert _left(got, "has not been read")


@pytest.mark.parametrize("printed", ["1252", "1250", "1351"])
def test_a_page_read_as_another_year_is_left(tmp_path, printed):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, printed, "confirmed")])
    props, got = _seen(db, _pages_for(_page(96)), reading)
    assert props == []
    assert _left(got, "another year on its scan")


@pytest.mark.parametrize("printed, status", [
    ("1251 1252", "rejected"),      # two years: no witness to every act
    ("1251", "rejected"),
    ("1251 1252", "confirmed"),     # a confirmed row must name ONE year
    ("125", "confirmed"),
])
def test_a_page_refused_on_its_scan_is_left(tmp_path, printed, status):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, printed, status)])
    props, got = _seen(db, _pages_for(_page(96)), reading)
    assert props == []
    assert _left(got, "refused there")


def test_a_page_whose_tsv_reads_a_year_is_left_to_the_other_repairs(tmp_path):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    for year in (1251, 1351):
        props, got = _seen(db, _pages_for(_page(96, year)), reading)
        assert props == []
        assert _left(got, "TSV reads a year")


def test_a_volume_with_no_page_is_left(tmp_path):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    props, got = _seen(db, lambda ident: None, reading)
    assert props == []
    assert _left(got, "no page")


def _apply(db, path, pages, reading):
    props, _ = _seen(db, pages, reading)
    regnalmisread.write_ledger(props, path, ledger=regnalmisread.SEEN)
    return regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(path, ledger=regnalmisread.SEEN),
        path, ledger=regnalmisread.SEEN)


def test_four_columns_move_and_the_revert_returns_the_bytes(tmp_path):
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    before = _state(_open(db))
    assert _apply(db, path, _pages_for(_page(96)), reading) == 1
    after = _state(_open(db))
    assert after["held"] == ("held", "1251-01-28", 1251, 1, 35, "inferred",
                             96, "Jan. 28", TEXT)
    assert {k: v for k, v in after.items() if k != "held"} == {
        k: v for k, v in before.items() if k != "held"}
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(path, ledger=regnalmisread.SEEN),
        path, ledger=regnalmisread.SEEN) == 1
    assert _state(_open(db)) == before


def test_a_second_run_finds_nothing_to_do(tmp_path):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    _apply(db, _ledger(tmp_path), _pages_for(_page(96)), reading)
    props, _ = _seen(db, _pages_for(_page(96)), reading)
    assert props == []


def test_it_keeps_its_own_ledger():
    """`--revert --only seen` must undo neither the 235 nor the 469."""
    assert regnalmisread.SEEN.path not in (regnalmisread.HELD.path,
                                           regnalmisread.HUNDREDS.path)
    assert regnalmisread.SEEN.moves == regnalmisread.HELD.moves
    assert "seen" in regnalmisread.DONE


def test_more_than_the_class_is_an_error_not_a_shorter_list(tmp_path,
                                                            monkeypatch):
    monkeypatch.setattr(regnalmisread, "MAX_SEEN", 0)
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    with pytest.raises(regnalmisread.TooManySeenToDate):
        _seen(db, _pages_for(_page(96)), reading)


def test_the_tracked_reading_says_what_it_read():
    """Every confirmed leaf names one four-digit year and every rejected
    one names the two it prints: a row that names neither was not read."""
    with open(regnalmisread.SEEN_PAGES, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows, "the reading of 2026-11-17 is tracked"
    keys = [(r["identifier"], r["leaf"]) for r in rows]
    assert len(keys) == len(set(keys)), "one row a leaf"
    for r in rows:
        years = r["printed"].split()
        assert all(y.isdigit() and len(y) == 4 for y in years), r
        assert r["decided_by"], r
        if r["status"] == "confirmed":
            assert len(years) == 1, r
        else:
            assert r["status"] == "rejected" and len(years) == 2, r
