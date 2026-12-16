"""A single running head whose 3s the TSV read as 8s.

CPR 1247-58 prints `33 HENRY III.` over leaves 45 to 64 in its flat-topped
bold 3, and Tesseract read it `88` (crops of leaves 49, 50 and 53 read
2026-11-21: `33 HENRY III.` over `1249.`). Henry III never had an 88th
year, so the parser dated those acts by their page's margin year and kept
the 88. `etl.regnalturnover --threes` gives such a row the reading of its
number with one or more 8s a 3 (`threes_for_eights`) where:

  * its own page holds one reading of it, under a single head (a range is
    `--range`'s) reading the number it states;
  * that page prints one year, and the row carries it;
  * its own day falls in that reading's regnal year, and in no other's.

Only `regnal_year` moves.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread, regnalturnover, verify            # noqa: E402
from etl.aalt.parse_djvu import _parse_pages                     # noqa: E402
from etl.tests.test_the_turnover_neither_repair_reached import (  # noqa: E402
    HEN3, IDENT, RIC3, _bytes, _cells, _corpus, _open, _page, _pages_for)

HEAD_88 = ("88", "HENRY", "III.")       # `33 HENRY III.`, both 3s read as 8s

# 33 Henry III runs 28 October 1248 to 27 October 1249, 34 from 28 October
# 1249; 38 runs 28 October 1253 to 27 October 1254.


def _leaves(head=HEAD_88, year=1249, date="March 26.", years=None):
    page = _page(49, year, date, head=head)
    if years:                       # a second margin year on the same page
        page[0].insert(1, [(205, f"{years}.")])
    return [page]


def _row(head=HEAD_88, year=1249, date="March 26.", stated=88, held=None,
         years=None):
    """The act as ingest stored it: the parser's own date, raw date and
    reading, so the pass finds it on its page."""
    r = _parse_pages(_leaves(head, year, date, years), IDENT, "hen3",
                     split=True)[0]
    return ("act", HEN3, held or r["entry_date"], stated, r["leaf"],
            r["raw_date_text"], r["entry_text"])


def _run(tmp_path, head=HEAD_88, name="c.db", **kw):
    db = _corpus(tmp_path, [_row(head, **kw)], volume_king=HEN3, name=name)
    pages = _pages_for(*_leaves(head, kw.get("year", 1249),
                                kw.get("date", "March 26."),
                                kw.get("years")))
    return db, regnalturnover.threes_proposals(_open(db), None, pages)


# ------------------------------------------------------------ the reading

@pytest.mark.parametrize("n, readings", [
    (88, [33, 38, 83]), (86, [36]), (8, [3]), (28, [23]), (89, [39]),
    (37, []), (188, [133, 138, 183]),
])
def test_only_threes_for_eights_are_read(n, readings):
    assert regnalturnover.threes_for_eights(n) == readings
    for m in readings:
        assert regnalturnover._three_read_as_eight(m, n)


# ------------------------------------------------------------ what it takes

def test_the_reading_its_day_falls_in_is_written_and_nothing_else(tmp_path):
    _, (cells, left) = _run(tmp_path)
    assert _cells(cells) == {("act", "regnal_year"): ("88", "33")}
    assert {c["proposed_by"] for c in cells} == {
        regnalturnover.THREES_PROPOSER}
    assert not left


def test_the_cell_says_what_was_read(tmp_path):
    _, (cells, _) = _run(tmp_path)
    assert [c["why"] for c in cells] == [
        "the head in force over its page reads 88 hen3 in the TSV, a regnal"
        " year hen3 never had for this day; with its 8s read as the 3s the"
        " book prints flat-topped it is 33, the regnal year the day it"
        " carries, 03-26 1249, falls in, and 1249 is the year its own page"
        " prints and the entry carries."]


def test_one_eight_is_read_as_one_three(tmp_path):
    """86 is 36 and nothing else: 36 Henry III holds 26 March 1252."""
    _, (cells, _) = _run(tmp_path, head=("86", "HENRY", "III."), year=1252,
                         stated=86)
    assert _cells(cells) == {("act", "regnal_year"): ("86", "36")}


@pytest.mark.parametrize("year, date", [
    (1249, "Nov. 5."),      # 34, after the anniversary: no reading of 88
    (1253, "March 26."),    # 37: no reading of 88 either
])
def test_a_day_no_reading_gives_is_left(tmp_path, year, date):
    _, (cells, left) = _run(tmp_path, year=year, date=date)
    assert cells == [] and left[regnalturnover._THREES_DAY] == ["act"]


def test_the_other_reading_is_taken_where_the_day_falls_in_it(tmp_path):
    """38 Henry III holds 26 March 1254: 88 read so is 38, not 33."""
    _, (cells, _) = _run(tmp_path, year=1254)
    assert _cells(cells) == {("act", "regnal_year"): ("88", "38")}


def test_a_range_head_is_the_range_passes(tmp_path):
    _, (cells, left) = _run(tmp_path, head=("37-88", "HENRY", "III."),
                            year=1253, date="Sept. 22.")
    assert cells == [] and left[regnalturnover._THREES_RANGE] == ["act"]


def test_a_page_printing_two_years_is_no_witness(tmp_path):
    _, (cells, left) = _run(tmp_path, years=1250)
    assert cells == [] and left[regnalmisread._HELD_TWO_YEARS] == ["act"]


def test_a_row_that_does_not_carry_its_pages_year_is_left(tmp_path):
    _, (cells, left) = _run(tmp_path, held="1248-11-26")
    assert cells == [] and left[regnalturnover._THREES_PAGE] == ["act"]


def test_a_number_the_page_does_not_read_over_it_is_left(tmp_path):
    """The row states 98, its page's head reads 88: not the head's misread."""
    _, (cells, left) = _run(tmp_path, stated=98)
    assert cells == [] and left[regnalturnover._THREES_NOT_STATED] == ["act"]


@pytest.mark.parametrize("stated", [33, 57, 59])
def test_a_number_with_no_eight_or_one_the_reign_had_is_not_asked(
        tmp_path, stated):
    _, (cells, left) = _run(tmp_path, stated=stated)
    assert cells == [] and not left


def test_a_volume_with_no_page_cached_is_named_and_not_asked(tmp_path):
    db = _corpus(tmp_path, [_row()], volume_king=HEN3)
    cells, left = regnalturnover.threes_proposals(_open(db), None,
                                                  lambda ident: None)
    assert cells == [] and left[regnalmisread._HELD_NO_PAGE] == ["act"]


def test_more_than_the_measured_class_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(regnalturnover, "MAX_THREES", 0)
    with pytest.raises(regnalturnover.TooManyThrees):
        _run(tmp_path)


# ------------------------------------------------------------ the write

def test_apply_then_revert_returns_the_bytes_and_the_gate_holds(tmp_path,
                                                                monkeypatch):
    db, (cells, _) = _run(tmp_path)
    ledger = str(tmp_path / "ledger.csv")
    monkeypatch.setattr(regnalturnover, "THREES_LEDGER", ledger)
    conn = _open(db)
    before = _bytes(conn)
    assert regnalturnover.apply_threes(conn, cells, ledger) == 1
    assert tuple(conn.execute("SELECT regnal_year, entry_date, year FROM"
                              " entries").fetchone()) == (33, "1249-03-26",
                                                          1249)
    ck = verify.Checks()
    verify.check_no_head_read_with_its_threes_as_eights_has_come_undone(
        conn, ck)
    assert ck.results[-1][0] == verify.PASS, ck.results
    again, _ = regnalturnover.threes_proposals(
        conn, None, _pages_for(*_leaves()))
    assert again == []
    n, skipped = regnalturnover.revert_threes(conn, ledger)
    assert (n, skipped) == (1, []) and _bytes(conn) == before
    ck = verify.Checks()
    verify.check_no_head_read_with_its_threes_as_eights_has_come_undone(
        conn, ck)
    assert ck.results[-1][0] == verify.FAIL, ck.results


def test_the_gate_passes_with_no_ledger(tmp_path, monkeypatch):
    db, _ = _run(tmp_path)
    monkeypatch.setattr(regnalturnover, "THREES_LEDGER",
                        str(tmp_path / "none.csv"))
    ck = verify.Checks()
    verify.check_no_head_read_with_its_threes_as_eights_has_come_undone(
        _open(db), ck)
    assert ck.results[-1][0] == verify.PASS


def test_the_threes_pass_runs_alone():
    with pytest.raises(SystemExit) as e:
        regnalturnover.main(["x.db", "--threes", "--range"])
    assert e.value.code == 2


def test_the_threes_ledger_is_its_own():
    assert regnalturnover._modes()["--threes"]["ledger"] == (
        regnalturnover.THREES_LEDGER)
    modes = regnalturnover._modes()
    # Ten passes since --cut (2026-12-15), each its own ledger.
    assert len({m["ledger"] for m in modes.values()}) == len(modes) == 10


# ------------------------------------------------------------ the review's

def _ric3(tmp_path, date, name="r.db"):
    """`3 RICHARD III.` read `8`, over `1485.`: Richard III's third year ran
    from 26 June 1485 to his death on 22 August."""
    head = ("8", "RICHARD", "III.")
    page = _page(562, 1485, date, head=head)
    r = _parse_pages([page], IDENT, "ric3", split=True)[0]
    db = _corpus(tmp_path, [("act", RIC3, r["entry_date"], 8, r["leaf"],
                             r["raw_date_text"], r["entry_text"])],
                 volume_king=RIC3, name=name)
    return regnalturnover.threes_proposals(_open(db), None, _pages_for(page))


def test_a_day_inside_the_reign_takes_its_reading(tmp_path):
    cells, _ = _ric3(tmp_path, "Aug. 8.")
    assert _cells(cells) == {("act", "regnal_year"): ("8", "3")}


def test_a_day_after_the_kings_death_is_no_regnal_year(tmp_path):
    """`regnal_of_date` keeps counting past 22 August 1485 and would give
    3 to 1 September; `regnal_of_day` stops at the reign's last day."""
    cells, left = _ric3(tmp_path, "Sept. 1.")
    assert cells == [] and left[regnalturnover._THREES_DAY] == ["act"]


def test_a_date_whose_year_is_not_its_year_column_is_left(tmp_path):
    """The year column agrees with the page and the date does not: left."""
    db, _ = _run(tmp_path, held="1248-03-26")
    conn = _open(db)
    conn.execute("UPDATE entries SET year = 1249")
    conn.commit()
    cells, left = regnalturnover.threes_proposals(
        conn, None, _pages_for(*_leaves()))
    assert cells == [] and left[regnalturnover._THREES_PAGE] == ["act"]


def test_a_run_with_no_page_after_a_revert_withdraws_nothing(tmp_path):
    """After `--threes --revert` the rows state 88 again; a run on a machine
    without the cache reads no page, so it must leave their ledger rows as
    they are and never withdraw them (`range_unread_of`: the 2026-10-03
    fault, where such a run left the corpus impossible to put back)."""
    from etl import refile
    db, (cells, _) = _run(tmp_path)
    ledger = str(tmp_path / "ledger.csv")
    conn = _open(db)
    assert regnalturnover.apply_threes(conn, cells, ledger) == 1
    assert regnalturnover.revert_threes(conn, ledger) == (1, [])
    again, left = regnalturnover.threes_proposals(conn, None,
                                                  lambda ident: None)
    assert again == [] and left[regnalmisread._HELD_NO_PAGE] == ["act"]
    mode = regnalturnover._modes()["--threes"]
    mode["apply"](conn, again, ledger, write=True,
                  unread=mode["unread"](left))
    assert [r["status"] for r in refile.read_day_ledger(ledger)] != [
        "withdrawn"]
    cells, _ = regnalturnover.threes_proposals(conn, None,
                                               _pages_for(*_leaves()))
    assert regnalturnover.apply_threes(conn, cells, ledger) == 1
