"""The year at the head of a page's margin, MISREAD by Tesseract, read on its
scan and meeting its run.

`docs/GAP-DATES.md` carried it as "the 592's other 114: the scan reads them,
the TSV does not". On 2026-11-18 the class was 93 undated rows on 11 leaves
of 5 volumes, each on a page whose TSV reads one year, another than the year
its run's head gives its own day, and not by the hundreds digit alone. The
head of every margin was read on its scan (`data/aalt/page_years_seen.csv`):
9 print the run's year (`1305.` read `1895.`, `1303.` read `1808.`, `1252.`
read `1253.`), and 2 print the year the TSV read.

These are the properties that make the dating safe:

  * it is the seen dating's rule, two printed witnesses EQUAL, asked where
    the TSV reads another year than the run's;
  * a page read on its scan as the TSV's year, as any other year, as two, or
    not read at all, dates nothing;
  * a page whose TSV reads no year, its run's year, or its run's year with
    the hundreds digit misread is left to the repair that judges it, so no
    row is the business of two;
  * four columns move and nothing else, apply and revert return the corpus
    to its bytes, a second run finds nothing, and the class has a ceiling;
  * every row of the tracked ledger stands on a confirmed reading of its
    leaf printing its new year.
"""
from __future__ import annotations

import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.tests.test_the_page_year_read_on_its_scan import (      # noqa: E402
    _reading)
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    _ledger, _open)
from etl.tests.test_the_year_the_parser_held_back import (       # noqa: E402
    TEXT, _held_corpus, _page, _pages_for, _state)


def _misread(db, pages, reading):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return regnalmisread.misread_proposals(conn, got, pages, reading), got


def _left(got, words):
    return any("held" in slugs and words in why
               for why, slugs in got["misread_left"].items())


@pytest.mark.parametrize("tsv", [1253, 1281, 1288, 1352, 1959])
def test_a_page_whose_scan_prints_its_runs_year_is_dated(tmp_path, tsv):
    """The TSV read 1251 as something else, by the units, the decade, the
    two together, the hundreds and the units (53 of the 93), or every digit
    but the first; the scan prints 1251. The hundreds digit alone is the
    hundreds dating's (below)."""
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    props, _ = _misread(db, _pages_for(_page(96, tsv)), reading)
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    # 35 Henry III's 28 January is 1251, and the head of leaf 96's margin,
    # read by the TSV as another year, prints `1251.` on the scan.
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (p["old_year"], int(p["new_year"])) == ("", 1251)
    assert int(p["page_year"]) == 1251
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert "read on its scan" in p["note"]
    assert f"the TSV reads {tsv}" in p["note"]


def test_without_the_scan_it_is_left(tmp_path):
    """The TSV and the run disagree, and that says only that one of them is
    misread: without the scan nothing says which."""
    db = _held_corpus(tmp_path)
    for rows in ([], [(95, "1251", "confirmed")], [(96, "1251", "proposed")]):
        reading = _reading(tmp_path, rows)
        props, got = _misread(db, _pages_for(_page(96, 1253)), reading)
        assert props == []
        assert _left(got, "which of the two is misread")


def test_a_missing_reading_dates_nothing(tmp_path):
    db = _held_corpus(tmp_path)
    props, got = _misread(db, _pages_for(_page(96, 1253)),
                          str(tmp_path / "nowhere.csv"))
    assert props == []
    assert _left(got, "which of the two is misread")


@pytest.mark.parametrize("printed", ["1253", "1252", "1351"])
def test_a_scan_printing_another_year_dates_nothing(tmp_path, printed):
    """`1253`: the TSV read the page right and it is the run that disagrees
    (CPR 1476-85 leaf 364, `1483.` over a run of 1482). Any other year is a
    third opinion, and no two of the three agree."""
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, printed, "confirmed")])
    props, got = _misread(db, _pages_for(_page(96, 1253)), reading)
    assert props == []
    assert _left(got, "another year on its scan")


@pytest.mark.parametrize("printed, status", [
    ("1251 1253", "rejected"),      # two years: no witness to every act
    ("1251", "rejected"),
    ("1251 1253", "confirmed"),     # a confirmed row must name ONE year
    ("125", "confirmed"),
])
def test_a_page_refused_on_its_scan_is_left(tmp_path, printed, status):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, printed, status)])
    props, got = _misread(db, _pages_for(_page(96, 1253)), reading)
    assert props == []
    assert _left(got, "refused there")


@pytest.mark.parametrize("tsv, words, other", [
    (None, "--only seen", "seen_proposals"),
    (1251, "--only undated", "held_proposals"),
    (1351, "--only hundreds", "hundreds_proposals"),
])
def test_the_other_repairs_rows_stay_theirs(tmp_path, tsv, words, other):
    """No row is the business of two repairs: each of the three judges its
    own, with the same reading on disk, and this one leaves it to them."""
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    pages = _pages_for(_page(96, tsv))
    props, got = _misread(db, pages, reading)
    assert props == []
    assert _left(got, words)
    conn = _open(db)
    got = regnalmisread.survey(conn)
    if other == "seen_proposals":
        theirs = regnalmisread.seen_proposals(conn, got, pages, reading)
    else:
        theirs = getattr(regnalmisread, other)(conn, got, pages)
    assert [p["slug"] for p in theirs] == ["held"]


def test_a_misread_page_is_this_repairs_alone(tmp_path):
    """And the row this one dates, none of the other three does."""
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    pages = _pages_for(_page(96, 1253))
    conn = _open(db)
    got = regnalmisread.survey(conn)
    assert regnalmisread.seen_proposals(conn, got, pages, reading) == []
    assert regnalmisread.held_proposals(conn, got, pages) == []
    assert regnalmisread.hundreds_proposals(conn, got, pages) == []
    props, _ = _misread(db, pages, reading)
    assert [p["slug"] for p in props] == ["held"]


def test_a_page_the_tsv_reads_two_years_on_is_left(tmp_path):
    """The year recorded for an entry is the one in force where it BEGINS,
    so on a page printing two years an act split from it can inherit the
    wrong one. Refused before the scan is asked, as the two datings before
    this one refuse it."""
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    lines, pn, leaf = _page(96, 1253)
    lines.insert(1, [(205, "1250.")])
    props, got = _misread(db, _pages_for((lines, pn, leaf)), reading)
    assert props == []
    assert _left(got, "more than one year")


def test_a_volume_with_no_page_is_left(tmp_path):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    props, got = _misread(db, lambda ident: None, reading)
    assert props == []
    assert _left(got, "no page")


def _apply(db, path, pages, reading):
    props, _ = _misread(db, pages, reading)
    regnalmisread.write_ledger(props, path, ledger=regnalmisread.MISREAD)
    return regnalmisread.apply_correction(
        _open(db),
        regnalmisread.read_ledger(path, ledger=regnalmisread.MISREAD),
        path, ledger=regnalmisread.MISREAD)


def test_four_columns_move_and_the_revert_returns_the_bytes(tmp_path):
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    before = _state(_open(db))
    assert _apply(db, path, _pages_for(_page(96, 1253)), reading) == 1
    after = _state(_open(db))
    assert after["held"] == ("held", "1251-01-28", 1251, 1, 35, "inferred",
                             96, "Jan. 28", TEXT)
    assert {k: v for k, v in after.items() if k != "held"} == {
        k: v for k, v in before.items() if k != "held"}
    assert regnalmisread.revert(
        _open(db),
        regnalmisread.read_ledger(path, ledger=regnalmisread.MISREAD),
        path, ledger=regnalmisread.MISREAD) == 1
    assert _state(_open(db)) == before


def test_a_second_run_finds_nothing_to_do(tmp_path):
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    _apply(db, _ledger(tmp_path), _pages_for(_page(96, 1253)), reading)
    props, _ = _misread(db, _pages_for(_page(96, 1253)), reading)
    assert props == []


def test_it_keeps_its_own_ledger():
    """`--revert --only misread` must undo neither the 235, the 469 nor the
    351."""
    others = (regnalmisread.HELD.path, regnalmisread.HUNDREDS.path,
              regnalmisread.SEEN.path)
    assert regnalmisread.MISREAD.path not in others
    assert regnalmisread.MISREAD.moves == regnalmisread.HELD.moves
    assert regnalmisread.MISREAD.rests_on == regnalmisread.HELD.rests_on
    assert "misread" in regnalmisread.DONE


def test_more_than_the_class_is_an_error_not_a_shorter_list(tmp_path,
                                                            monkeypatch):
    monkeypatch.setattr(regnalmisread, "MAX_MISREAD", 0)
    db = _held_corpus(tmp_path)
    reading = _reading(tmp_path, [(96, "1251", "confirmed")])
    with pytest.raises(regnalmisread.TooManyMisreadToDate):
        _misread(db, _pages_for(_page(96, 1253)), reading)


def test_the_command_takes_it(tmp_path, capsys):
    """`--only misread` reaches the repair: a cache holding no page dates
    nothing, says so, and writes nothing."""
    db = _held_corpus(tmp_path)
    before = _state(_open(db))
    assert regnalmisread.main([db, "--only", "misread",
                               "--cache", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "the page year the TSV misread, read on the scan, dates 0" in out
    assert _state(_open(db)) == before


def test_every_row_of_the_tracked_ledger_stands_on_its_reading():
    """Each dated row's leaf was read on its scan, confirmed, printing the
    year the row was given, and the row says what the TSV read instead."""
    path = regnalmisread.MISREAD.path
    if not os.path.exists(path):
        pytest.skip("no misread dating has been written here")
    seen = regnalmisread.read_page_years()
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows
    for r in rows:
        ident = r["volume_code"].split("/ia_", 1)[1]
        status, printed = seen[(ident, int(r["leaf"]))]
        assert status == "confirmed", r["slug"]
        assert printed == r["new_year"] == r["page_year"], r["slug"]
        assert r["new_entry_date"][:4] == printed, r["slug"]
        assert "the TSV reads" in r["note"], r["slug"]
        assert r["status"] in ("proposed", "acted"), r["slug"]
