"""A running head printing ONE digit that the TSV read as two.

CPR 1307-13 prints `3 EDWARD II.` over leaves 204 to 250, and Tesseract read
it `38`: a regnal year Edward II never had, so the parser dated those acts by
their page's margin year and kept the 38. Every head over the class was read
on its scan into `data/aalt/heads_seen.csv` (2026-11-23). The TSV's box says
the head prints one digit and not which (`3` read `38` keeps the first, `9`
read `59` the second), so `etl.regnalturnover --one-digit` gives a row the
digit read on the scan where:

  * its own page holds one reading of it, under a single head reading the
    number it states, read from one leaf (`regnal_leaf`);
  * `heads_seen.csv` confirms that leaf's head prints one digit, one of the
    two the TSV read, the TSV's reading being the parser's;
  * the head's box is one digit wide (a check);
  * its page prints one year and the row carries it;
  * its own day falls in the digit's regnal year (a check). Leaf 480 of CPR
    1307-13 prints `5 EDWARD II.` (read `56`) over 3 acts the corpus holds
    in February 1313, which 6 gives: refused. The page prints `1312.`, read
    `1313.`, so their date is the misread number there.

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
    EDW2, IDENT, _bytes, _cells, _corpus, _open, _page, _pages_for)

HEAD_38 = ("38", "EDWARD", "II.")       # `3 EDWARD II.`, the 3 read as 38

# Edward II acceded 8 July 1307: 3 runs 8 July 1309 to 7 July 1310, 5 from
# 8 July 1311, 6 from 8 July 1312, 9 from 8 July 1315.


def _seen(printed="3", read=38, glyphs=0.96, leaf=49, status="confirmed"):
    return {(IDENT, leaf): {"status": status, "read": read,
                            "printed": printed, "glyphs": glyphs}}


def _leaves(head=HEAD_38, year=1310, date="March 26.", years=None):
    page = _page(49, year, date, head=head)
    if years:                       # a second margin year on the same page
        page[0].insert(1, [(205, f"{years}.")])
    return [page]


def _row(head=HEAD_38, year=1310, date="March 26.", stated=38, held=None,
         years=None):
    """The act as ingest stored it: the parser's own date, raw date and
    reading, so the pass finds it on its page."""
    r = _parse_pages(_leaves(head, year, date, years), IDENT, "edw2",
                     split=True)[0]
    return ("act", EDW2, held or r["entry_date"], stated, r["leaf"],
            r["raw_date_text"], r["entry_text"])


def _run(tmp_path, head=HEAD_38, name="c.db", seen=None, **kw):
    db = _corpus(tmp_path, [_row(head, **kw)], volume_king=EDW2, name=name)
    pages = _pages_for(*_leaves(head, kw.get("year", 1310),
                                kw.get("date", "March 26."),
                                kw.get("years")))
    return db, regnalturnover.one_digit_proposals(
        _open(db), None, pages, seen=_seen() if seen is None else seen)


# ------------------------------------------------------------ what it takes

def test_the_digit_the_scan_prints_is_written_and_nothing_else(tmp_path):
    _, (cells, left) = _run(tmp_path)
    assert _cells(cells) == {("act", "regnal_year"): ("38", "3")}
    assert {c["proposed_by"] for c in cells} == {
        regnalturnover.ONE_DIGIT_PROPOSER}
    assert not left


def test_the_cell_says_what_was_read(tmp_path):
    _, (cells, _) = _run(tmp_path)
    assert [c["why"] for c in cells] == [
        "the head in force over its page, read from leaf 49, reads 38 edw2"
        " in the TSV, a regnal year edw2 never had for this day; read on its"
        " scan it prints 3 (heads_seen.csv), one digit 0.96 digits wide by"
        " its line's page number, and 3 is the regnal year the day it"
        " carries, 03-26 1310, falls in, and 1310 is the year its own page"
        " prints and the entry carries."]


def test_the_second_figure_is_taken_where_the_scan_prints_it(tmp_path):
    """`9 EDWARD II.` read `59`: 9 holds 26 March 1316."""
    _, (cells, _) = _run(tmp_path, head=("59", "EDWARD", "II."), year=1316,
                         stated=59, seen=_seen(printed="9", read=59))
    assert _cells(cells) == {("act", "regnal_year"): ("59", "9")}


def test_leaf_480s_rows_of_february_1313_are_refused(tmp_path):
    """`5 EDWARD II.` read `56` over an act held 20 February 1313, which 6
    gives: the scan prints 5, the day gives the other figure, and neither is
    written. (The page prints `1312.`, read `1313.`: the date is misread, and
    the day refuses what the head alone would write.)"""
    seen = _seen(printed="5", read=56, glyphs=1.0)
    _, (cells, left) = _run(tmp_path, head=("56", "EDWARD", "II."),
                            year=1313, date="Feb. 20.", stated=56, seen=seen)
    assert cells == [] and left[regnalturnover._ONE_DAY] == ["act"]
    _, (cells, _) = _run(tmp_path, head=("56", "EDWARD", "II."), year=1312,
                         date="Feb. 20.", stated=56, seen=seen, name="d.db")
    assert _cells(cells) == {("act", "regnal_year"): ("56", "5")}


def test_the_head_is_the_one_the_parser_read_and_from_its_own_leaf(tmp_path):
    """The act sits on leaf 50, which prints no head: the head in force is
    leaf 49's, and only a reading of leaf 49 is its witness."""
    head = [[(1500, "38"), (1600, "EDWARD"), (1750, "II.")]]
    lines50 = [[(205, "1310.")], [(205, "March"), (260, "26."),
                                  (430, "To the sheriff of Kent. Order to"
                                        " deliver the lands of the late"
                                        " earl.")]]
    pages = [(head + [[(205, "1310.")]], None, 49), (lines50, None, 50)]
    parsed = _parse_pages(pages, IDENT, "edw2", split=True)
    assert [r["regnal_leaf"] for r in parsed] == [49]
    r = parsed[0]
    db = _corpus(tmp_path, [("act", EDW2, r["entry_date"], 38, r["leaf"],
                             r["raw_date_text"], r["entry_text"])],
                 volume_king=EDW2)
    cells, _ = regnalturnover.one_digit_proposals(
        _open(db), None, _pages_for(*pages), seen=_seen(leaf=49))
    assert _cells(cells) == {("act", "regnal_year"): ("38", "3")}
    cells, left = regnalturnover.one_digit_proposals(
        _open(db), None, _pages_for(*pages), seen=_seen(leaf=50))
    assert cells == [] and left[regnalturnover._ONE_UNSEEN] == ["act"]


def test_the_parser_names_the_leaf_of_the_head_in_force():
    """A later head replaces the leaf; a page with none keeps it."""
    def page(leaf, head=None, day="5."):
        lines = [[(1500, h) for h in head]] if head else []
        lines += [[(205, "1310.")],
                  [(205, "Jan."), (260, day),
                   (430, "To the sheriff of Kent. Order to deliver the lands"
                         " of the late earl.")]]
        return (lines, None, leaf)
    pages = [page(10, ("3", "EDWARD", "II.")), page(11, day="6."),
             page(12, ("4", "EDWARD", "II."), day="7.")]
    parsed = _parse_pages(pages, IDENT, "edw2", split=True)
    assert [(r["leaf"], r["regnal_year"], r["regnal_leaf"])
            for r in parsed] == [(10, 3, 10), (11, 3, 10), (12, 4, 12)]


# ------------------------------------------------------------ what it refuses

@pytest.mark.parametrize("seen, why", [
    (_seen(printed=""), regnalturnover._ONE_NOT_ONE),
    ({}, regnalturnover._ONE_UNSEEN),
    (_seen(status="proposed"), regnalturnover._ONE_UNSEEN),
    (_seen(printed="33"), regnalturnover._ONE_NOT_ONE),
    (_seen(printed="0"), regnalturnover._ONE_NOT_ONE),
    (_seen(read=53), regnalturnover._ONE_READ_ANOTHER),
    (_seen(printed="5"), regnalturnover._ONE_NOT_IN_READING),
    (_seen(glyphs=1.86), regnalturnover._ONE_BOX),
    (_seen(glyphs=None), regnalturnover._ONE_BOX),
])
def test_a_head_the_ledger_does_not_read_as_this_fault_is_refused(
        tmp_path, seen, why):
    _, (cells, left) = _run(tmp_path, seen=seen)
    assert cells == [] and left[why] == ["act"]


def test_a_day_past_the_reigns_end_is_refused(tmp_path):
    """`3 RICHARD III.` read `38` over an act held 10 September 1485, after
    Richard III's death: `reign_year_exact` would still count 3 to it, the
    reign's own days do not."""
    from etl.tests.test_the_turnover_neither_repair_reached import RIC3
    head = ("38", "RICHARD", "III.")
    pages = [_page(49, 1485, "Sept. 10.", head=head)]
    r = _parse_pages(pages, IDENT, "ric3", split=True)[0]
    db = _corpus(tmp_path, [("act", RIC3, r["entry_date"], 38, r["leaf"],
                             r["raw_date_text"], r["entry_text"])],
                 volume_king=RIC3)
    cells, left = regnalturnover.one_digit_proposals(
        _open(db), None, _pages_for(*pages), seen=_seen())
    assert cells == [] and left[regnalturnover._ONE_DAY] == ["act"]
    pages = [_page(49, 1485, "Aug. 10.", head=head)]    # before his death
    r = _parse_pages(pages, IDENT, "ric3", split=True)[0]
    db = _corpus(tmp_path, [("act", RIC3, r["entry_date"], 38, r["leaf"],
                             r["raw_date_text"], r["entry_text"])],
                 volume_king=RIC3, name="d.db")
    cells, _ = regnalturnover.one_digit_proposals(
        _open(db), None, _pages_for(*pages), seen=_seen())
    assert _cells(cells) == {("act", "regnal_year"): ("38", "3")}


def test_two_readings_under_two_heads_are_refused(tmp_path, monkeypatch):
    """One act read twice on its page, under heads read from two leaves, is
    ambiguous: the head's leaf is part of the reading."""
    from etl.aalt import parse_djvu
    r = _parse_pages(_leaves(), IDENT, "edw2", split=True)[0]
    twice = [r, dict(r, regnal_leaf=48)]
    assert len(regnalturnover._read_by_key(twice)[(
        r["leaf"], r["raw_date_text"], r["entry_text"])]) == 1
    monkeypatch.setattr(parse_djvu, "_parse_pages", lambda *a, **k: twice)
    db = _corpus(tmp_path, [_row()], volume_king=EDW2)
    cells, left = regnalturnover.one_digit_proposals(
        _open(db), None, _pages_for(*_leaves()), seen=_seen())
    assert cells == [] and left[regnalmisread._HELD_AMBIGUOUS] == ["act"]


def test_a_row_not_read_here_keeps_its_proposed_ledger_row(tmp_path):
    """A run that cannot read a page withdraws nothing it could not judge."""
    from etl import refile
    db, (cells, _) = _run(tmp_path)
    ledger = str(tmp_path / "ledger.csv")
    conn = _open(db)
    regnalturnover.apply_one_digit(conn, cells, ledger, write=False)
    none, left = regnalturnover.one_digit_proposals(
        conn, None, lambda ident: None, seen=_seen())
    assert none == [] and left[regnalmisread._HELD_NO_PAGE] == ["act"]
    mode = regnalturnover._modes()["--one-digit"]    # as the command asks it
    mode["apply"](conn, none, ledger, write=False, unread=mode["unread"](left))
    assert [r["status"] for r in refile.read_day_ledger(ledger)] == [
        "proposed"]


def test_a_box_just_under_two_digits_is_still_one(tmp_path):
    _, (cells, _) = _run(tmp_path, seen=_seen(glyphs=1.49))
    assert _cells(cells) == {("act", "regnal_year"): ("38", "3")}
    _, (cells, left) = _run(tmp_path, seen=_seen(glyphs=1.5), name="d.db")
    assert cells == [] and left[regnalturnover._ONE_BOX] == ["act"]


def test_a_range_head_is_the_range_passes(tmp_path):
    _, (cells, left) = _run(tmp_path, head=("2-38", "EDWARD", "II."))
    assert cells == [] and left[regnalturnover._ONE_RANGE] == ["act"]


def test_a_page_printing_two_years_is_no_witness(tmp_path):
    _, (cells, left) = _run(tmp_path, years=1309)
    assert cells == [] and left[regnalmisread._HELD_TWO_YEARS] == ["act"]


def test_a_row_that_does_not_carry_its_pages_year_is_left(tmp_path):
    _, (cells, left) = _run(tmp_path, held="1309-11-26")
    assert cells == [] and left[regnalturnover._ONE_PAGE] == ["act"]


def test_a_number_the_page_does_not_read_over_it_is_left(tmp_path):
    """The row states 39, its page's head reads 38: not the head's misread."""
    _, (cells, left) = _run(tmp_path, stated=39)
    assert cells == [] and left[regnalturnover._ONE_NOT_STATED] == ["act"]


@pytest.mark.parametrize("stated", [3, 15])
def test_a_number_the_reign_had_is_not_asked(tmp_path, stated):
    _, (cells, left) = _run(tmp_path, stated=stated)
    assert cells == [] and not left


def test_only_a_two_figure_number_the_reign_never_had_is_asked():
    row = dict(regnal_year=8, reign="ric3", vol_reign="ric3",
               entry_date="1484-03-26")
    assert not regnalturnover._one_digit_candidate(row)     # one figure
    assert regnalturnover._one_digit_candidate(dict(row, regnal_year=28))
    assert not regnalturnover._one_digit_candidate(dict(row, regnal_year="28"))
    assert not regnalturnover._one_digit_candidate(dict(row, regnal_year=128))


def test_threes_never_gives_a_one_figure_number():
    """So `--threes` and `--one-digit` can never both take a row: each takes
    only the number the row's own day gives, and theirs differ in length."""
    for n in range(10, 100):
        assert all(m >= 10 for m in regnalturnover.threes_for_eights(n))


def test_a_volume_with_no_page_cached_is_named_and_not_asked(tmp_path):
    db = _corpus(tmp_path, [_row()], volume_king=EDW2)
    cells, left = regnalturnover.one_digit_proposals(
        _open(db), None, lambda ident: None, seen=_seen())
    assert cells == [] and left[regnalmisread._HELD_NO_PAGE] == ["act"]


def test_more_than_the_measured_class_stops(tmp_path, monkeypatch):
    monkeypatch.setattr(regnalturnover, "MAX_ONE_DIGIT", 0)
    with pytest.raises(regnalturnover.TooManyOneDigit):
        _run(tmp_path)


# ------------------------------------------------------------ the witness file

def test_the_tracked_reading_of_leaf_480_is_one_digit_read_as_two():
    seen = regnalturnover.read_heads_seen()
    assert seen[("calendarpatentr08offigoog", 480)] == {
        "status": "confirmed", "read": 56, "printed": "5", "glyphs": 1.0}
    assert seen[("calendarofpatent06grea", 313)]["read"] == 29   # "“29"


@pytest.mark.parametrize("text", [
    "identifier,leaf,read_as,printed,glyphs,status\nx,one,38,3,1,c\n",
    "identifier,leaf,read_as,printed,glyphs,status\nx,1,38,3,wide,c\n",
    None,                                                   # no file
    "",                                                     # empty
    "identifier,leaf,printed,status\nx,1,3,confirmed\n",    # columns short
    "﻿identifier,leaf,read_as,printed,glyphs,status\nx,1,38,3,1,c\n",
])
def test_a_witness_file_that_cannot_be_read_is_an_error(tmp_path, text):
    path = tmp_path / "heads.csv"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    with pytest.raises(regnalturnover.HeadsSeenUnreadable):
        regnalturnover.read_heads_seen(str(path))


def test_the_command_refuses_a_witness_it_cannot_read(tmp_path, monkeypatch,
                                                      capsys):
    db = _corpus(tmp_path, [_row()], volume_king=EDW2)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{IDENT}_leaf49.tsv").write_text("level\n", encoding="utf-8")
    monkeypatch.setattr(regnalturnover, "HEADS_SEEN",
                        str(tmp_path / "none.csv"))
    assert regnalturnover.main([db, "--one-digit", "--cache", str(cache),
                                "--apply"]) == 2
    assert "Nothing was read or written" in capsys.readouterr().err


# ------------------------------------------------------------ the write

def test_apply_then_revert_returns_the_bytes_and_the_gate_holds(tmp_path,
                                                                monkeypatch):
    db, (cells, _) = _run(tmp_path)
    ledger = str(tmp_path / "ledger.csv")
    monkeypatch.setattr(regnalturnover, "ONE_DIGIT_LEDGER", ledger)
    conn = _open(db)
    before = _bytes(conn)
    assert regnalturnover.apply_one_digit(conn, cells, ledger) == 1
    assert tuple(conn.execute("SELECT regnal_year, entry_date, year FROM"
                              " entries").fetchone()) == (3, "1310-03-26",
                                                          1310)
    ck = verify.Checks()
    verify.check_no_one_digit_head_reading_has_come_undone(conn, ck)
    assert ck.results[-1][0] == verify.PASS, ck.results
    again, _ = regnalturnover.one_digit_proposals(
        conn, None, _pages_for(*_leaves()), seen=_seen())
    assert again == []
    n, skipped = regnalturnover.revert_one_digit(conn, ledger)
    assert (n, skipped) == (1, []) and _bytes(conn) == before
    ck = verify.Checks()
    verify.check_no_one_digit_head_reading_has_come_undone(conn, ck)
    assert ck.results[-1][0] == verify.FAIL, ck.results


def test_the_gate_passes_with_no_ledger(tmp_path, monkeypatch):
    db, _ = _run(tmp_path)
    monkeypatch.setattr(regnalturnover, "ONE_DIGIT_LEDGER",
                        str(tmp_path / "none.csv"))
    ck = verify.Checks()
    verify.check_no_one_digit_head_reading_has_come_undone(_open(db), ck)
    assert ck.results[-1][0] == verify.PASS


def test_the_one_digit_ledger_is_its_own():
    assert regnalturnover._modes()["--one-digit"]["ledger"] == (
        regnalturnover.ONE_DIGIT_LEDGER)
    assert regnalturnover._modes()["--one-digit"]["proposals"] is (
        regnalturnover.one_digit_proposals)


def test_the_one_digit_pass_runs_alone():
    with pytest.raises(SystemExit) as e:
        regnalturnover.main(["x.db", "--one-digit", "--threes"])
    assert e.value.code == 2
