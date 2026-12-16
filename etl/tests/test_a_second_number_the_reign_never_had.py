"""A range head's second number misread as a year the reign never had.

CPR 1247-58 prints the king's roll of his Gascon campaign under `37-38
HENRY III.`, and this book's flat-topped bold 3 reads as an 8: Tesseract
read the head `37-88` on pages 243 and 245 and `87-88` on pages 247 and 293
(both crops print `37-38`, read 2026-11-20). The parser keeps the second
number, so 33 acts of September and October 1253 state a regnal year of 88,
which Henry III never had (he had 57), and carry the date their margin
gives, because 88 gives none (`reign_year_exact` refuses it).

`etl.regnalturnover --range` writes, for such an act, the head's first
number, where:

  * the stated number is the head's second as the parser read it, and the
    reign never had it;
  * the act still carries the year its own page prints, on a page printing
    one year;
  * the head's first number is one the reign had, read by the TSV or, where
    the TSV's is not, on a crop of the scan (`range_heads_seen.csv`) whose
    second number is the one the parser misread, a 3 read as an 8;
  * that number gives the act's own day the year its page prints.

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
    HEN3, IDENT, _bytes, _cells, _corpus, _open, _page, _pages_for)

HEAD_37 = ("37-88", "HENRY", "III.")    # pages 243, 245: the first read right
HEAD_87 = ("87-88", "HENRY", "III.")    # pages 247, 293: both 3s read as 8s

# 37 Henry III runs 28 October 1252 to 27 October 1253, and 38 from 28
# October 1253: so 22 September 1253 is 37, and 5 November 1253 is 38.


def _leaves(head, year=1253, date="Sept. 22.", years=None):
    page = _page(254, year, date, head=head)
    if years:                       # a second margin year on the same page
        page[0].insert(1, [(205, f"{years}.")])
    return [page]


def _row(head, year=1253, date="Sept. 22.", stated=88, held=None,
         years=None):
    """The act as ingest stored it: the parser's own date, raw date and
    reading, so the pass finds it on its page."""
    r = _parse_pages(_leaves(head, year, date, years), IDENT, "hen3",
                     split=True)[0]
    return ("sept", HEN3, held or r["entry_date"], stated, r["leaf"],
            r["raw_date_text"], r["entry_text"])


def _run(tmp_path, head, heads=None, name="c.db", seen_years=None, **kw):
    db = _corpus(tmp_path, [_row(head, **kw)], volume_king=HEN3, name=name)
    pages = _pages_for(*_leaves(head, kw.get("year", 1253),
                                kw.get("date", "Sept. 22."),
                                kw.get("years")))
    return db, regnalturnover.range_proposals(_open(db), None, pages,
                                              years_seen=seen_years or {},
                                              heads_seen=heads or {})


def _seen(printed="37-38", status="confirmed"):
    return {(IDENT, 254): (status, printed)}


# ------------------------------------------------------------ what it takes

@pytest.mark.parametrize("reign, n, month, day, none", [
    ("hen3", 88, 9, 22, True),       # Henry III had 57
    ("hen3", 0, 9, 22, True),
    ("hen3", 37, 9, 22, False),
    ("hen3", 57, 11, 1, False),      # his last, of twenty days
    ("hen6", 49, 11, 10, False),     # the readeption, past reign_bounds' 1461
])
def test_the_branch_asks_whether_the_number_gives_the_day_a_date(
        reign, n, month, day, none):
    assert regnalturnover._gives_no_date(reign, n, month, day) is none


def test_the_first_number_its_day_gives_is_written_and_nothing_else(tmp_path):
    _, (cells, left) = _run(tmp_path, HEAD_37)
    assert _cells(cells) == {("sept", "regnal_year"): ("88", "37")}
    assert {c["proposed_by"] for c in cells} == {regnalturnover.RANGE_PROPOSER}


def test_the_cell_says_what_was_read(tmp_path):
    _, (cells, _) = _run(tmp_path, HEAD_37)
    assert [c["why"] for c in cells] == [
        "the head in force reads 37-88 hen3 in the TSV and the parser read"
        " 88, a regnal year hen3 never had; regnal 37 gives 09-22 the year"
        " 1253, which the entry's own page prints and the entry carries."]


def test_a_first_number_misread_too_is_taken_only_from_its_scan(tmp_path):
    _, (cells, left) = _run(tmp_path, HEAD_87)
    assert cells == [] and left[regnalturnover._NEVER_HAD_FIRST] == ["sept"]
    _, (cells, left) = _run(tmp_path, HEAD_87, heads=_seen(), name="d.db")
    assert _cells(cells) == {("sept", "regnal_year"): ("88", "37")}
    assert [c["why"] for c in cells] == [
        "the head in force prints the range 37-38 hen3, read on its scan"
        " (range_heads_seen.csv) where the TSV reads 87-88, and the parser"
        " read 88, a regnal year hen3 never had; regnal 37 gives 09-22 the"
        " year 1253, which the entry's own page prints and the entry"
        " carries."]


@pytest.mark.parametrize("heads", [
    _seen("37-38", "proposed"),      # not read yet
    _seen("37-39"),                  # 39 is not 88 misread
    _seen("36-37"),                  # nor is 37
    _seen("37-88"),                  # no misreading named: not a reading
    _seen("39-38"),                  # no range: the first is not below
    _seen("73-83"),                  # 83 read as 88, but Henry III had no 73
    _seen("x-38"),
    {(IDENT, 255): ("confirmed", "37-38")},    # another leaf's head
])
def test_a_head_reading_that_does_not_name_the_misread_number_is_refused(
        tmp_path, heads):
    _, (cells, left) = _run(tmp_path, HEAD_87, heads=heads)
    assert cells == [] and left[regnalturnover._NEVER_HAD_FIRST] == ["sept"]


@pytest.mark.parametrize("printed, read, ok", [
    (38, 88, True), (33, 88, True), (83, 88, True),
    (38, 38, False), (37, 88, False), (48, 88, False), (138, 88, False),
    (33, 383, False),
])
def test_only_a_three_read_as_an_eight_is_a_misreading(printed, read, ok):
    assert regnalturnover._three_read_as_eight(printed, read) is ok


def test_the_day_must_give_the_first_number(tmp_path):
    """Leaf 359's acts hold 28 October 1254 under `87-88`: 37 gives that day
    1253, so the crop's first number is no witness to them."""
    _, (cells, left) = _run(tmp_path, HEAD_87, heads=_seen(), year=1254,
                            date="Oct. 28.")
    assert cells == [] and left[regnalturnover._NEVER_HAD_DAY] == ["sept"]
    _, (cells, left) = _run(tmp_path, HEAD_37, name="d.db", date="Nov. 5.")
    assert cells == [] and left[regnalturnover._NEVER_HAD_DAY] == ["sept"]


def test_an_act_that_no_longer_carries_its_pages_year_is_left(tmp_path):
    _, (cells, left) = _run(tmp_path, HEAD_37, held="1252-09-22")
    assert cells == [] and left[regnalturnover._NEVER_HAD_PAGE] == ["sept"]


def test_a_date_whose_year_is_not_its_year_column_is_left(tmp_path):
    """The year column agrees with the page and the date does not: left."""
    db, _ = _run(tmp_path, HEAD_37, held="1252-09-22")
    conn = _open(db)
    conn.execute("UPDATE entries SET year = 1253")
    conn.commit()
    cells, left = regnalturnover.range_proposals(
        conn, None, _pages_for(*_leaves(HEAD_37)), years_seen={},
        heads_seen={})
    assert cells == [] and left[regnalturnover._NEVER_HAD_PAGE] == ["sept"]


def test_a_page_printing_two_years_is_no_witness(tmp_path):
    _, (cells, left) = _run(tmp_path, HEAD_37, years=1254)
    assert cells == [] and left[regnalmisread._HELD_TWO_YEARS] == ["sept"]


@pytest.mark.parametrize("record, why", [
    (("rejected", "1253 1254"), regnalturnover._RANGE_SCAN_REFUSED),
    (("confirmed", "1253 1254"), regnalturnover._RANGE_SCAN_REFUSED),
    (("confirmed", "1252"), regnalturnover._RANGE_SCAN_DISAGREES),
])
def test_a_page_record_that_disagrees_refuses_the_act(tmp_path, record, why):
    """Two readings of one printed year that disagree are no witness, here as
    on the range pass's own path."""
    _, (cells, left) = _run(tmp_path, HEAD_37,
                            seen_years={(IDENT, 254): record})
    assert cells == [] and left[why] == ["sept"]


def test_a_page_record_that_agrees_changes_nothing(tmp_path):
    _, (cells, _) = _run(tmp_path, HEAD_37,
                         seen_years={(IDENT, 254): ("confirmed", "1253")})
    assert _cells(cells) == {("sept", "regnal_year"): ("88", "37")}


def test_a_stated_number_the_reign_had_is_not_this_rule(tmp_path):
    """Under `37-38` read right, an act stating 38 with a 1253 date that 38
    does not give is a moved row, as the range pass has always said."""
    _, (cells, left) = _run(tmp_path, ("37-38", "HENRY", "III."), stated=38,
                            held="1253-09-22")
    assert cells == [] and left[regnalturnover._RANGE_MOVED] == ["sept"]


# ------------------------------------------------------------ the write

def test_apply_then_revert_returns_the_bytes_and_the_gate_holds(tmp_path,
                                                                monkeypatch):
    db, (cells, _) = _run(tmp_path, HEAD_37)
    ledger = str(tmp_path / "ledger.csv")
    monkeypatch.setattr(regnalturnover, "RANGE_LEDGER", ledger)
    conn = _open(db)
    before = _bytes(conn)
    assert regnalturnover.apply_range(conn, cells, ledger) == 1
    assert tuple(conn.execute("SELECT regnal_year, entry_date, year FROM"
                              " entries").fetchone()) == (37, "1253-09-22",
                                                          1253)
    ck = verify.Checks()
    verify.check_no_range_head_its_own_page_settled_is_undone(conn, ck)
    assert ck.results[-1][0] == verify.PASS, ck.results
    again, _ = regnalturnover.range_proposals(
        conn, None, _pages_for(*_leaves(HEAD_37)), years_seen={},
        heads_seen={})
    assert again == []
    n, skipped = regnalturnover.revert_range(conn, ledger)
    assert (n, skipped) == (1, []) and _bytes(conn) == before
