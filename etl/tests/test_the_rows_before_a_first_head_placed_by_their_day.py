"""An Iowa row before its volume's first head, placed by its own margin day.

`--only iowafirst` (2026-11-23) dates an undated Iowa row standing before its
volume's first row that states a regnal year, where the number of that head
gives the row's own margin day the one year its page prints. It finds the
page by the row's opening letters, and 111 of the rows it asks have an
opening standing on several pages of the text (`h6v1` 69: the council's
grants open alike), so it refuses them. `--only iowafirstday` places such a
row as `--only iowaday` places one: on the ONE page where the line its
opening begins on opens with its own margin day (`iowa_day_witness`).

These are the properties that make the dating safe:

  * it is `--only iowafirst`'s rule and rows exactly, from one builder
    (`_iowa_first_candidates`), with `--only iowaday`'s placement: two
    printed witnesses EQUAL, the head's number and the placed page's year;
  * a row whose opening stands on one page is `--only iowafirst`'s, so no
    row is the business of two datings;
  * its own day on two pages, a placed page printing another year, two years
    or none dates nothing;
  * a row either pass dated is no head, so the class is the same after the
    write as before it;
  * four columns move and nothing else, apply and revert return the corpus
    to its bytes, and the class has a ceiling.
"""
from __future__ import annotations

import dataclasses
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    HEN3, _corpus, _open, _state)
from etl.tests.test_the_page_year_an_iowa_page_prints import (  # noqa: E402
    OTHER, TEXT, VOL, _page, _text)
from etl.tests.test_the_iowa_row_placed_by_its_own_day import (  # noqa: E402
    _beside)
from etl.tests.test_the_rows_before_a_volumes_first_head import (  # noqa: E402
    _first, _first_corpus)

NO_HOLD = "/nonexistent/iowa_day_held.csv"
# `early` carries `Jan. 28.`: on this page its opening stands beside another
# act's day, so only the other page's act line opens with its own.
ANOTHER_DAY = "  Feb.  3.   "


@pytest.fixture(autouse=True)
def _scratch_ledgers(monkeypatch, tmp_path):
    """The repository's ledgers and hold name real slugs; these fixtures read
    none of them unless a test says so."""
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_HELD", NO_HOLD)
    for name in ("IOWA_FIRST", "IOWA_FIRST_DAY"):
        spec = getattr(regnalmisread, name)
        monkeypatch.setattr(regnalmisread, name, dataclasses.replace(
            spec, path=str(tmp_path / f"{name.lower()}.csv")))


def _day(db, text):
    conn = _open(db)
    got = {}
    return (regnalmisread.iowa_first_day_proposals(
        conn, got, lambda code: text if code == VOL else None,
        held_path=NO_HOLD), got)


def _left(got, words, slug="early"):
    return any(slug in slugs and words in why
               for why, slugs in got["iowa_first_day_left"].items())


def test_a_row_on_two_pages_is_placed_by_its_own_day_and_dated(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _day(db, _text(_beside("1250.", ANOTHER_DAY),
                                _page("1251.")))
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (p["old_regnal_year"], int(p["new_regnal_year"])) == (None, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251 and p["page_number"] == 2
    assert "only on page 2 does the line it begins on open with its own" in (
        p["note"])
    assert "first row stating a regnal year, h1, whose head reads 35" in (
        p["note"])
    assert got["iowa_first_day_asked"] == 1   # `late` is after the head


def test_a_row_on_one_page_is_the_other_datings_not_this_ones(tmp_path):
    db = _first_corpus(tmp_path)
    text = _text(_page("1251."), _page("1251.", OTHER))
    props, got = _day(db, text)
    assert props == []
    assert _left(got, "opening stands on one page"), got
    first, _ = _first(db, text)
    assert [p["slug"] for p in first] == ["early"]


def test_a_row_the_other_dating_refuses_for_its_pages_is_this_ones(tmp_path):
    db = _first_corpus(tmp_path)
    text = _text(_beside("1250.", ANOTHER_DAY), _page("1251."))
    first, got = _first(db, text)
    assert first == []
    assert any("early" in slugs and "more than one page" in why
               for why, slugs in got["iowa_first_left"].items())
    props, _ = _day(db, text)
    assert [p["slug"] for p in props] == ["early"]


def test_its_own_day_on_two_pages_places_nothing(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _day(db, _text(_page("1251."), _page("1251.")))
    assert props == []
    assert _left(got, "more than one"), got["iowa_first_day_left"]


@pytest.mark.parametrize("placed, words", [
    (_page("1250."), "another year"),     # the head gives 1251: they disagree
    (_page("1251.", extra="  1252.  Feb. 2.  The like to the abbot.\n"),
     "more than one year"),
    (_page("Membrane"), "no year"),
])
def test_the_placed_page_must_print_the_heads_year(tmp_path, placed, words):
    db = _first_corpus(tmp_path)
    props, got = _day(db, _text(_beside("1251.", ANOTHER_DAY), placed))
    assert props == []
    assert _left(got, words), got["iowa_first_day_left"]


def test_a_held_row_is_left(tmp_path):
    held = tmp_path / "held.csv"
    held.write_text("slug,status\nearly,confirmed\n", encoding="utf-8")
    db = _first_corpus(tmp_path)
    conn = _open(db)
    got = {}
    props = regnalmisread.iowa_first_day_proposals(
        conn, got, lambda code: _text(_beside("1250.", ANOTHER_DAY),
                                      _page("1251.")),
        held_path=str(held))
    assert props == []
    assert _left(got, "prints another margin day")


def test_the_class_has_a_ceiling(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_FIRST_DAY", 0)
    with pytest.raises(regnalmisread.TooManyIowaFirstDayToDate):
        _day(db, _text(_beside("1250.", ANOTHER_DAY), _page("1251.")))


def test_the_ceiling_is_the_class_measured():
    assert regnalmisread.MAX_IOWA_FIRST_DAY == 111


def test_apply_moves_four_columns_and_revert_returns_the_bytes(tmp_path):
    db = _first_corpus(tmp_path)
    spec = regnalmisread.IOWA_FIRST_DAY
    text = _text(_beside("1250.", ANOTHER_DAY), _page("1251."))
    before = _state(_open(db))
    props, _ = _day(db, text)
    regnalmisread.write_ledger(props, ledger=spec)
    n = regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec)
    assert n == 1
    after = _state(_open(db))
    assert after["early"] == ("1251-01-28", 1251, 35, "inferred")
    assert {k: v for k, v in after.items() if k != "early"} == {
        k: v for k, v in before.items() if k != "early"}
    again, _ = _day(db, text)
    assert again == []                        # dated now: nothing to propose
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1
    assert _state(_open(db)) == before


def test_a_row_this_pass_dated_is_no_head_for_either_pass(tmp_path):
    """The row this pass dated holds the head's number, so read as a head it
    would take the row between it and the reader's first head out of BOTH
    classes. `--only iowafirst` must skip it too: it reads both ledgers."""
    rows = [("early", HEN3, None, None, None, None, "uncertain"),
            ("refused", HEN3, None, None, None, None, "uncertain"),
            ("h1", HEN3, "1251-01-09", 1251, 1, 35, "inferred")]
    db = _corpus(tmp_path, rows, volume_code=VOL, extra={
        "early": {"raw_date_text": "Jan. 28.", "entry_text": TEXT},
        "refused": {"raw_date_text": "Michaelmas.", "entry_text": OTHER}})
    spec = regnalmisread.IOWA_FIRST_DAY
    text = _text(_beside("1250.", ANOTHER_DAY), _page("1251."))
    props, got = _day(db, text)
    assert [p["slug"] for p in props] == ["early"]
    assert got["iowa_first_day_asked"] == 2
    regnalmisread.write_ledger(props, ledger=spec)
    regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec)
    again, got = _day(db, text)
    assert again == []
    assert got["iowa_first_day_asked"] == 1        # `refused`, still asked
    assert got["iowa_first_day_heads"][VOL] == ("h1", 35)
    assert _left(got, "no margin month and day", slug="refused")
    _, first = _first(db, text)
    assert first["iowa_first_asked"] == 1
    assert first["iowa_first_heads"][VOL] == ("h1", 35)


def test_the_command_writes_its_own_ledger_and_reverts(tmp_path):
    db = _first_corpus(tmp_path)
    texts = tmp_path / "texts"
    texts.mkdir()
    (texts / "iowa_h3v9.txt").write_text(
        _text(_beside("1250.", ANOTHER_DAY), _page("1251.")),
        encoding="utf-8")
    before = _state(_open(db))
    assert regnalmisread.main([db, "--only", "iowafirstday", "--texts",
                               str(tmp_path / "none")]) == 2
    assert not os.path.exists(regnalmisread.IOWA_FIRST_DAY.path)
    assert regnalmisread.main([db, "--only", "iowafirstday", "--texts",
                               str(texts), "--apply"]) == 0
    assert _state(_open(db))["early"] == ("1251-01-28", 1251, 35, "inferred")
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_FIRST_DAY)
    assert [(r["slug"], r["status"]) for r in rows] == [("early", "acted")]
    assert not os.path.exists(regnalmisread.IOWA_FIRST.path)
    assert regnalmisread.main([db, "--revert", "--only", "iowafirstday"]) == 0
    assert _state(_open(db)) == before


def _two_before_the_head(tmp_path):
    """`early`, which a page can date, and `mended`, whose margin day is a
    repair (`Jan. 80.`), refused before any page is read."""
    rows = [("early", HEN3, None, None, None, None, "uncertain"),
            ("mended", HEN3, None, None, None, None, "uncertain"),
            ("h1", HEN3, "1251-01-09", 1251, 1, 35, "inferred")]
    return _corpus(tmp_path, rows, volume_code=VOL, extra={
        "early": {"raw_date_text": "Jan. 28.", "entry_text": TEXT},
        "mended": {"raw_date_text": "Jan. 80.", "entry_text": OTHER}})


@pytest.mark.parametrize("mode, name", [("iowafirstday", "IOWA_FIRST_DAY"),
                                        ("iowafirst", "IOWA_FIRST")])
def test_no_texts_writes_nothing_beside_a_row_refused_before_any_page(
        tmp_path, mode, name):
    """A row refused before any page is read is asked but never reaches the
    page reader, so the guard counts the rows that did: compared with every
    row asked (343 of 345 on the served corpus, the review of 2026-11-26) it
    never fired, and a run with no texts withdrew every proposal."""
    db = _two_before_the_head(tmp_path)
    ledger = getattr(regnalmisread, name).path
    assert regnalmisread.main([db, "--only", mode, "--texts",
                               str(tmp_path / "none"), "--write-ledger"]) == 2
    assert not os.path.exists(ledger)


@pytest.mark.parametrize("name, check, dating", [
    ("IOWA_FIRST_DAY", "check_no_iowa_first_head_day_dating_has_come_undone",
     "_day"),
    ("IOWA_FIRST", "check_no_iowa_first_head_dating_has_come_undone",
     "_first")])
def test_each_gate_asks_its_own_datings_ledger(tmp_path, name, check, dating):
    """`etl.verify`'s gate reads its own dating's ledger, not the other's,
    and fails when a dated row has lost its date."""
    from etl import verify
    from etl.db import connect
    db = _first_corpus(tmp_path)
    spec = getattr(regnalmisread, name)
    text = (_text(_beside("1250.", ANOTHER_DAY), _page("1251."))
            if dating == "_day" else _text(_page("1251.")))
    props, _ = (_day if dating == "_day" else _first)(db, text)
    assert [p["slug"] for p in props] == ["early"]
    regnalmisread.write_ledger(props, ledger=spec)
    assert regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1

    def gate():
        ck = verify.Checks()
        getattr(verify, check)(connect(db), ck)
        (status, _name, detail), = ck.results
        return status, detail

    status, detail = gate()
    assert status == verify.PASS and "all 1 of the 1" in detail, detail
    conn = _open(db)
    conn.execute("update entries set entry_date = NULL where slug = 'early'")
    conn.commit()
    status, detail = gate()
    assert status == verify.FAIL and "early" in detail, detail
