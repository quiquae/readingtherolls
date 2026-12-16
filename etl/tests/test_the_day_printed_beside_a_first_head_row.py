"""An Iowa row before its volume's first head whose page prints another day
beside its own first line than the text read, dated by the printed day.

`--only iowafirsttwo` refuses a row whose line `iowa_rows_seen.csv` reads
beside another day than the one it carries (`_reads_another_day`, 2026-11-28):
CPR 1408-13 page 2 prints `July 2.` beside Thomas Laton's presentation
(`h4v4-00011`), which the text read `July 12.`, and CPR 1422-29 prints `Dec.
15.` beside `h6v1-00056` and `-00198`, read `Dec. 16.` and `Dec. 18.`.
Taken alone, the line reading would date each by the text's misread day.
`--only iowafirstprinted` dates exactly those rows by the PRINTED day.

These are the properties that make the dating safe:

  * its rows are exactly the ones the two-year dating refuses for reading
    another day, so every other test that dating asks holds first, and a row
    carrying the printed day is that dating's, not this one's;
  * the printed day must be in the month the text reads, and the head's
    number must put it in the year printed above the line;
  * the margin text moves with the date, to the day the page prints, and the
    text's reading stays in the ledger as the original;
  * five columns move and nothing else, apply and revert return the corpus to
    its bytes, a row it dated is no head for any first-head dating, the class
    has a ceiling, and the gate asks the ledger, the day included.
"""
from __future__ import annotations

import dataclasses
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread, regnalturnover                    # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    HEN3, _corpus, _open, _state)
from etl.tests.test_the_page_year_an_iowa_page_prints import (  # noqa: E402
    OTHER, TEXT, VOL)
from etl.tests.test_the_rows_before_a_first_head_on_two_year_pages import (  # noqa: E402,E501
    MODES, NO_HOLD, NO_ROWS, NO_SEEN, ONE_PAGE, _first_corpus, _line_beside)

ALL_MODES = MODES + ("IOWA_FIRST_PRINTED",)


@pytest.fixture(autouse=True)
def _scratch_ledgers(monkeypatch, tmp_path):
    """The repository's ledgers, hold and readings name real slugs and pages;
    these fixtures read none of them unless a test says so."""
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_HELD", NO_HOLD)
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN_PAGES", NO_SEEN)
    monkeypatch.setattr(regnalturnover, "IOWA_ROWS_SEEN", NO_ROWS)
    for name in ALL_MODES:
        spec = getattr(regnalmisread, name)
        monkeypatch.setattr(regnalmisread, name, dataclasses.replace(
            spec, path=str(tmp_path / f"{name.lower()}.csv")))


def _text_for(text):
    return lambda code: text if code == VOL else None


def _printed(db, rows, text=ONE_PAGE):
    got = {}
    return (regnalmisread.iowa_first_printed_proposals(
        _open(db), got, _text_for(text), rows, seen_path=NO_SEEN,
        held_path=NO_HOLD), got)


def _two(db, rows, text=ONE_PAGE):
    got = {}
    return (regnalmisread.iowa_first_two_proposals(
        _open(db), got, _text_for(text), rows, seen_path=NO_SEEN,
        held_path=NO_HOLD), got)


def _left(got, words, slug="early"):
    return any(slug in slugs and words in why
               for why, slugs in got["iowa_first_printed_left"].items())


def _raw(db, slug="early"):
    return _open(db).execute("SELECT raw_date_text FROM entries WHERE slug=?",
                             (slug,)).fetchone()[0]


def test_a_line_read_beside_another_day_is_dated_by_the_printed_day(
        tmp_path):
    """`early` carries `Jan. 28.`; its line is read beside `Jan. 2.` (the
    digit the text gained, as `July 2.` was read `July 12.`)."""
    db = _first_corpus(tmp_path)
    props, got = _printed(db, _line_beside(tmp_path, "Jan. 2."))
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert (p["old_raw_date_text"], p["new_raw_date_text"]) == (
        "Jan. 28.", "Jan. 2.")
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-02")
    assert (p["old_year"], p["new_year"]) == ("", 1251)
    assert (p["old_regnal_year"], int(p["new_regnal_year"])) == (None, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251 and p["page_number"] == 2
    assert ("the Iowa text reads Jan. 28. beside the entry's own first line"
            " on page 2, where the page PDF prints Jan. 2.") in p["note"]
    assert "h1, whose head reads 35, which gives Jan. 2. that year" in (
        p["note"])
    assert got["iowa_first_printed_asked"] == 1


def test_the_day_it_carries_is_the_two_year_datings_not_this_ones(tmp_path):
    """No row is the business of two datings: a line read beside the day the
    row carries is `--only iowafirsttwo`'s, and this dating asks nothing."""
    db = _first_corpus(tmp_path)
    line = _line_beside(tmp_path, "Jan. 28.")
    props, got = _printed(db, line)
    assert props == [] and got["iowa_first_printed_asked"] == 0
    two, _ = _two(db, line)
    assert [p["slug"] for p in two] == ["early"]
    # and the other way: what this dating dates, the two-year one refuses
    line = _line_beside(tmp_path, "Jan. 2.")
    two, got = _two(db, line)
    assert two == []
    assert any("early" in slugs and "another margin day" in why
               for why, slugs in got["iowa_first_two_left"].items())


@pytest.mark.parametrize("day, words", [
    ("Feb. 2.", "another month than its text reads"),
    ("", "reads no margin day"),
])
def test_a_printed_day_it_cannot_take_dates_nothing(tmp_path, day, words):
    db = _first_corpus(tmp_path)
    props, got = _printed(db, _line_beside(tmp_path, day))
    assert props == []
    assert _left(got, words)


def test_a_printed_day_the_head_puts_in_another_year_dates_nothing(tmp_path):
    """35 Henry III began on 28 October 1250. `early` carries `Oct. 2.`,
    1251 under it, and its line stands under `1251.`; a printed `Oct. 28.`
    is 1250 under that number, so the two witnesses disagree."""
    db = _first_corpus(tmp_path, early={"raw_date_text": "Oct. 2."})
    props, got = _printed(db, _line_beside(tmp_path, "Oct. 28."))
    assert props == []
    assert _left(got, "puts the printed day in another year")


def test_apply_moves_five_columns_and_revert_returns_the_bytes(tmp_path):
    db = _first_corpus(tmp_path)
    spec = regnalmisread.IOWA_FIRST_PRINTED
    line = _line_beside(tmp_path, "Jan. 2.")
    conn = _open(db)
    before = {r[0]: tuple(r[1:]) for r in conn.execute(
        "SELECT slug, raw_date_text, entry_date, year, month, regnal_year,"
        " date_confidence, leaf, entry_text FROM entries")}
    props, _ = _printed(db, line)
    regnalmisread.write_ledger(props, ledger=spec)
    assert regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1
    after = {r[0]: tuple(r[1:]) for r in _open(db).execute(
        "SELECT slug, raw_date_text, entry_date, year, month, regnal_year,"
        " date_confidence, leaf, entry_text FROM entries")}
    assert after["early"][:6] == ("Jan. 2.", "1251-01-02", 1251,
                                  before["early"][3], 35, "inferred")
    assert after["early"][6:] == before["early"][6:]
    assert {k: v for k, v in after.items() if k != "early"} == {
        k: v for k, v in before.items() if k != "early"}
    again, _ = _printed(db, line)
    assert again == []                        # dated now: nothing to propose
    rows = regnalmisread.read_ledger(ledger=spec)
    assert [(r["slug"], r["status"]) for r in rows] == [("early", "acted")]
    assert regnalmisread.revert(_open(db), rows, ledger=spec) == 1
    reverted = {r[0]: tuple(r[1:]) for r in _open(db).execute(
        "SELECT slug, raw_date_text, entry_date, year, month, regnal_year,"
        " date_confidence, leaf, entry_text FROM entries")}
    assert reverted == before


def test_a_row_this_pass_dated_is_no_head_for_any_first_head_pass(tmp_path):
    """The row this pass dated holds the head's number, so read as a head it
    would take the row between it and the reader's first head out of every
    first-head class. All five first-head datings read this ledger too."""
    rows = [("early", HEN3, None, None, None, None, "uncertain"),
            ("refused", HEN3, None, None, None, None, "uncertain"),
            ("h1", HEN3, "1251-01-09", 1251, 1, 35, "inferred")]
    db = _corpus(tmp_path, rows, volume_code=VOL, extra={
        "early": {"raw_date_text": "Jan. 28.", "entry_text": TEXT},
        "refused": {"raw_date_text": "Michaelmas.", "entry_text": OTHER}})
    spec = regnalmisread.IOWA_FIRST_PRINTED
    line = _line_beside(tmp_path, "Jan. 2.")
    props, got = _printed(db, line)
    assert [p["slug"] for p in props] == ["early"]
    regnalmisread.write_ledger(props, ledger=spec)
    regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec)
    _, got = _two(db, line)
    assert got["iowa_first_two_asked"] == 1        # `refused`, still asked
    assert got["iowa_first_two_heads"][VOL] == ("h1", 35)
    first_got = {}
    regnalmisread.iowa_first_proposals(_open(db), first_got,
                                       _text_for(ONE_PAGE))
    assert first_got["iowa_first_asked"] == 1
    assert first_got["iowa_first_heads"][VOL] == ("h1", 35)


RUN_ON = " 1252. Grant to the prior of Bath of a tun of wine."


def _line_rejected_beside(tmp_path, day):
    """A REJECTED reading of `early`'s line on page 2, reading `day`."""
    path = tmp_path / "iowa_rows_seen.csv"
    path.write_text(
        "volume_code,page,pdf,slug,day,line_y,year_marks,year,status,"
        "decided_by,note\n"
        f'{VOL},2,p0002.pdf,early,"{day}",100.0,1251.@70.0 1252.@300.0,'
        "1251,rejected,test,\n", encoding="utf-8")
    return str(path)


def test_a_row_running_past_a_year_mark_beside_another_day_is_not_dated(
        tmp_path):
    """`h4v4-00013`'s shape (put back on 2026-11-28): the row holds acts
    past a year mark. Read beside another day, it is still no row to date."""
    db = _first_corpus(tmp_path, early={"entry_text": TEXT + RUN_ON})
    props, _ = _printed(db, _line_beside(tmp_path, "Jan. 2."))
    assert props == []


def test_a_rejected_line_beside_another_day_is_not_dated(tmp_path):
    db = _first_corpus(tmp_path)
    props, _ = _printed(db, _line_rejected_beside(tmp_path, "Jan. 2."))
    assert props == []


def test_this_pass_asks_the_run_on_test_itself(tmp_path, monkeypatch):
    """Safe whatever order the two-year dating asks its tests in (the review
    of 2026-11-28): were it to ask "another day" before "runs past a year
    mark", a row of both would reach this pass, which must refuse it. The
    two-year dating's own call is made to say no here, whatever its order,
    so the row reaches this pass, and only this pass's own call can refuse
    it."""
    real = regnalmisread._runs_past_a_year
    callers = []

    def two_year_dating_says_no(text, year, printed):
        caller = sys._getframe(1).f_code.co_name
        callers.append(caller)
        if caller == "iowa_first_two_proposals":
            return False
        return real(text, year, printed)

    monkeypatch.setattr(regnalmisread, "_runs_past_a_year",
                        two_year_dating_says_no)
    db = _first_corpus(tmp_path, early={"entry_text": TEXT + RUN_ON})
    props, got = _printed(db, _line_beside(tmp_path, "Jan. 2."))
    assert props == []
    assert _left(got, "the line is no witness to a printed day")
    assert "iowa_first_printed_proposals" in callers


def test_a_printed_day_no_calendar_holds_dates_nothing(tmp_path):
    """1251 was no leap year, so `Feb. 29.` read beside a row of 35 Henry
    III (which carries `Feb. 3.`) gives no date."""
    db = _first_corpus(tmp_path, early={"raw_date_text": "Feb. 3."})
    props, got = _printed(db, _line_beside(tmp_path, "Feb. 29."))
    assert props == []
    assert _left(got, "no date the calendar holds")


def test_the_ceiling_admits_exactly_the_class(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_FIRST_PRINTED", 1)
    props, _ = _printed(db, _line_beside(tmp_path, "Jan. 2."))
    assert [p["slug"] for p in props] == ["early"]


def test_the_class_has_a_ceiling(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_FIRST_PRINTED", 0)
    with pytest.raises(regnalmisread.TooManyIowaFirstPrintedToDate):
        _printed(db, _line_beside(tmp_path, "Jan. 2."))


def test_the_ceiling_is_the_class_measured():
    assert regnalmisread.MAX_IOWA_FIRST_PRINTED == 3


def test_the_command_writes_its_own_ledger_and_reverts(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalturnover, "IOWA_ROWS_SEEN",
                        _line_beside(tmp_path, "Jan. 2."))
    texts = tmp_path / "texts"
    texts.mkdir()
    (texts / "iowa_h3v9.txt").write_text(ONE_PAGE, encoding="utf-8")
    before = _state(_open(db))
    assert regnalmisread.main([db, "--only", "iowafirstprinted", "--texts",
                               str(tmp_path / "none")]) == 2
    assert not os.path.exists(regnalmisread.IOWA_FIRST_PRINTED.path)
    assert regnalmisread.main([db, "--only", "iowafirstprinted", "--texts",
                               str(texts), "--apply"]) == 0
    assert _state(_open(db))["early"] == ("1251-01-02", 1251, 35, "inferred")
    assert _raw(db) == "Jan. 2."
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_FIRST_PRINTED)
    assert [(r["slug"], r["status"]) for r in rows] == [("early", "acted")]
    for name in MODES:
        assert not os.path.exists(getattr(regnalmisread, name).path)
    assert regnalmisread.main([db, "--revert", "--only",
                               "iowafirstprinted"]) == 0
    assert _state(_open(db)) == before and _raw(db) == "Jan. 28."


def test_the_gate_asks_this_datings_ledger_and_the_day(tmp_path):
    """`etl.verify`'s gate reads this dating's ledger and fails when a dated
    row has lost its date, or its printed day."""
    from etl import verify
    from etl.db import connect
    db = _first_corpus(tmp_path)
    spec = regnalmisread.IOWA_FIRST_PRINTED
    props, _ = _printed(db, _line_beside(tmp_path, "Jan. 2."))
    regnalmisread.write_ledger(props, ledger=spec)
    assert regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1

    def gate():
        ck = verify.Checks()
        verify.check_no_iowa_first_head_printed_day_dating_has_come_undone(
            connect(db), ck)
        (status, _name, detail), = ck.results
        return status, detail

    status, detail = gate()
    assert status == verify.PASS and "all 1 of the 1" in detail, detail
    conn = _open(db)
    conn.execute("update entries set raw_date_text = 'Jan. 28.'"
                 " where slug = 'early'")
    conn.commit()
    status, detail = gate()
    assert status == verify.FAIL and "early" in detail, detail
    conn.execute("update entries set raw_date_text = 'Jan. 2.',"
                 " entry_date = NULL where slug = 'early'")
    conn.commit()
    status, detail = gate()
    assert status == verify.FAIL and "early" in detail, detail
