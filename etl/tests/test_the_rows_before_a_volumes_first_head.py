"""An Iowa row that stands before its volume's first head.

`etl.aalt.reader` gives an Iowa row a regnal year only once it has read a
running head with a number, and on the opening pages of 18 Iowa volumes it
read none: CPR 1364-67's text page 1 prints `38 EDWARD III.??? PART II.`, its
next pages `111.—FART II.` and `III.—PABT 11.`, the number lost. 576 rows of
the served corpus of 2026-11-23 stand before their volume's first row stating
a regnal year, undated, and `survey` walks only rows that state one, so no
other dating asks them. `--only iowafirst` dates such a row where the number
of the volume's first sound head gives its own margin day the year its page
prints, and that year is the only one the page prints.

These are the properties that make the dating safe:

  * it is the undated repair's rule, two printed witnesses EQUAL: the head's
    number and the page's one margin year, the page found in the Iowa text
    by the row's own opening letters;
  * only rows BEFORE the volume's first row stating a regnal year are asked,
    and only where that row is a sound head, so no row is the business of
    two datings;
  * a page printing another year or none, a stored month or year, a repaired
    day, another reign or a held row dates nothing;
  * four columns move and nothing else, apply and revert return the corpus
    to its bytes, a second run finds nothing, and the class has a ceiling.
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
    EDW3, HEN3, _corpus, _open, _state)
from etl.tests.test_the_page_year_an_iowa_page_prints import (  # noqa: E402
    OTHER, TEXT, VOL, _page, _text)

NO_HOLD = "/nonexistent/iowa_day_held.csv"


@pytest.fixture(autouse=True)
def _no_hold(monkeypatch):
    """The repository's own hold file names real slugs; these fixtures hold
    nothing unless a test says so."""
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_HELD", NO_HOLD)


def _first_corpus(tmp_path, early=None, head=("1251-01-09", 1251, 1, 35),
                  head_reign=HEN3, early_reign=HEN3):
    """Two undated rows before the volume's first head, two dated rows of 35
    Henry III, and one undated row after them.

    35 Henry III ran 28 October 1250 to 27 October 1251, so `early`'s 28
    January is 1251 under it."""
    iso, year, month, regnal = head
    rows = [("early", early_reign, None, None, None, None, "uncertain"),
            ("h1", head_reign, iso, year, month, regnal, "inferred"),
            ("h2", HEN3, "1251-01-10", 1251, 1, 35, "inferred"),
            ("late", HEN3, None, None, None, None, "uncertain")]
    cols = {"early": {"raw_date_text": "Jan. 28.", "entry_text": TEXT},
            "late": {"raw_date_text": "Feb. 2.", "entry_text": OTHER}}
    cols["early"].update(early or {})
    return _corpus(tmp_path, rows, volume_code=VOL, extra=cols)


def _first(db, text):
    conn = _open(db)
    got = {}
    return (regnalmisread.iowa_first_proposals(
        conn, got, lambda code: text if code == VOL else None), got)


def _left(got, words, slug="early"):
    return any(slug in slugs and words in why
               for why, slugs in got["iowa_first_left"].items())


def test_a_row_before_the_first_head_is_dated_by_it_and_its_page(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _first(db, _text(_page("1250.", OTHER), _page("1251.")))
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (p["old_regnal_year"], int(p["new_regnal_year"])) == (None, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251 and p["page_number"] == 2
    assert "page 2 of the Iowa text prints 1251." in p["note"]
    assert "first row stating a regnal year, h1, whose head reads 35" in (
        p["note"])
    assert got["iowa_first_asked"] == 1       # `late` is after the head


def test_no_row_is_the_business_of_two_datings(tmp_path):
    """`survey` walks only rows that state a regnal year, so the row before
    the first head is in none of its classes; and a row after the head,
    undated with no number, is not asked here."""
    db = _first_corpus(tmp_path)
    got = regnalmisread.survey(_open(db))
    assert not any(e["slug"] == "early" for e, *_ in got["undated"])
    props, got = _first(db, _text(_page("1251."), _page("1251.", OTHER)))
    assert [p["slug"] for p in props] == ["early"]
    assert not any("late" in slugs for slugs in got["iowa_first_left"].values())


@pytest.mark.parametrize("margin, words", [
    ("1250.", "another year"),        # the head gives 1251: they disagree
    ("1252.", "another year"),
    ("Membrane", "no year"),
])
def test_a_page_not_printing_the_heads_year_is_left(tmp_path, margin, words):
    db = _first_corpus(tmp_path)
    props, got = _first(db, _text(_page(margin)))
    assert props == []
    assert _left(got, words), got["iowa_first_left"]


def test_a_page_printing_two_years_is_left(tmp_path):
    db = _first_corpus(tmp_path)
    page = _page("1251.", extra="  1252.  Feb. 2.  The like to the abbot.\n")
    props, got = _first(db, _text(page))
    assert props == []
    assert _left(got, "more than one year")


def test_an_opening_on_two_pages_is_left(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _first(db, _text(_page("1251."), _page("1251.")))
    assert props == []
    assert _left(got, "more than one page")


@pytest.mark.parametrize("head", [
    ("1251-01-09", 1251, 1, 85),      # a figure Henry III never had
    ("1251-01-09", 1251, 1, 34),      # a number that gives its day 1250
    (None, None, None, 35),           # a number with no date to check it by
])
def test_an_unsound_first_head_dates_nothing(tmp_path, head):
    db = _first_corpus(tmp_path, head=head)
    props, got = _first(db, _text(_page("1251.")))
    assert props == []
    assert _left(got, "no sound head"), got["iowa_first_left"]


def test_a_first_head_of_another_reign_dates_nothing(tmp_path):
    """35 Edward III gives 9 January 1362 its own year, so only the reign
    test refuses it: carried to a Henry III row, 35 would date it 1251."""
    db = _first_corpus(tmp_path, head=("1362-01-09", 1362, 1, 35),
                       head_reign=EDW3)
    props, got = _first(db, _text(_page("1251.")))
    assert props == []
    assert _left(got, "no sound head")


def test_a_row_of_another_reign_than_its_volume_is_left(tmp_path):
    db = _first_corpus(tmp_path, early_reign=EDW3)
    props, got = _first(db, _text(_page("1251.")))
    assert props == []
    assert _left(got, "reign is not the reign its volume")


@pytest.mark.parametrize("early, words", [
    ({"month": 2}, "month"),                     # the margin says January
    ({"year": 1251}, "carries a year"),          # a date once withdrawn
    ({"raw_date_text": "Jan. 80."}, "repaired"), # the bold 3 read as 8
    ({"raw_date_text": "Michaelmas."}, "no margin month and day"),
])
def test_what_the_row_holds_can_refuse_it(tmp_path, early, words):
    db = _first_corpus(tmp_path, early=early)
    props, got = _first(db, _text(_page("1251.")))
    assert props == []
    assert _left(got, words), got["iowa_first_left"]


def test_a_held_row_is_left(tmp_path, monkeypatch):
    held = tmp_path / "held.csv"
    held.write_text("slug,status\nearly,confirmed\n", encoding="utf-8")
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_HELD", str(held))
    db = _first_corpus(tmp_path)
    props, got = _first(db, _text(_page("1251.")))
    assert props == []
    assert _left(got, "prints another margin day")


def test_a_volume_with_no_text_here_is_left(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _first(db, None)
    assert props == []
    assert _left(got, "no text of this Iowa volume")


def test_the_class_has_a_ceiling(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_FIRST", 0)
    with pytest.raises(regnalmisread.TooManyIowaFirstToDate):
        _first(db, _text(_page("1251.")))


def test_apply_moves_four_columns_and_revert_returns_the_bytes(
        tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    spec = dataclasses.replace(regnalmisread.IOWA_FIRST,
                               path=str(tmp_path / "first.csv"))
    monkeypatch.setattr(regnalmisread, "IOWA_FIRST", spec)
    conn = _open(db)
    before = _state(conn)
    props, _ = _first(db, _text(_page("1251.")))
    regnalmisread.write_ledger(props, ledger=spec)
    n = regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(ledger=spec), ledger=spec)
    assert n == 1
    after = _state(_open(db))
    assert after["early"] == ("1251-01-28", 1251, 35, "inferred")
    assert {k: v for k, v in after.items() if k != "early"} == {
        k: v for k, v in before.items() if k != "early"}
    again, _ = _first(db, _text(_page("1251.")))
    assert again == []                        # dated now: nothing to propose
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1
    assert _state(_open(db)) == before


def test_the_class_is_the_same_after_the_write(tmp_path, monkeypatch):
    """A row this pass dated holds the number it carried back, and is no head:
    the refused row between it and the reader's first head is still asked,
    and refused for its own reason, after the write as before it."""
    rows = [("early", HEN3, None, None, None, None, "uncertain"),
            ("refused", HEN3, None, None, None, None, "uncertain"),
            ("h1", HEN3, "1251-01-09", 1251, 1, 35, "inferred")]
    db = _corpus(tmp_path, rows, volume_code=VOL, extra={
        "early": {"raw_date_text": "Jan. 28.", "entry_text": TEXT},
        "refused": {"raw_date_text": "Michaelmas.", "entry_text": OTHER}})
    spec = dataclasses.replace(regnalmisread.IOWA_FIRST,
                               path=str(tmp_path / "first.csv"))
    monkeypatch.setattr(regnalmisread, "IOWA_FIRST", spec)
    text = _text(_page("1251."))
    props, got = _first(db, text)
    assert [p["slug"] for p in props] == ["early"]
    assert got["iowa_first_asked"] == 2
    regnalmisread.write_ledger(props, ledger=spec)
    regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec)
    again, got = _first(db, text)
    assert again == []
    assert got["iowa_first_asked"] == 1             # `refused`, still asked
    assert got["iowa_first_heads"][VOL] == ("h1", 35)
    assert _left(got, "no margin month and day", slug="refused")


def test_the_command_writes_its_own_ledger_and_reverts(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    texts = tmp_path / "texts"
    texts.mkdir()
    (texts / "iowa_h3v9.txt").write_text(_text(_page("1251.")),
                                         encoding="utf-8")
    ledger = tmp_path / "first.csv"
    monkeypatch.setattr(regnalmisread, "IOWA_FIRST",
                        dataclasses.replace(regnalmisread.IOWA_FIRST,
                                            path=str(ledger)))
    before = _state(_open(db))
    assert regnalmisread.main([db, "--only", "iowafirst", "--texts",
                               str(tmp_path / "none")]) == 2
    assert not ledger.exists()
    assert regnalmisread.main([db, "--only", "iowafirst", "--texts",
                               str(texts), "--apply"]) == 0
    assert _state(_open(db))["early"] == ("1251-01-28", 1251, 35, "inferred")
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_FIRST)
    assert [(r["slug"], r["status"]) for r in rows] == [("early", "acted")]
    assert regnalmisread.main([db, "--revert", "--only", "iowafirst"]) == 0
    assert _state(_open(db)) == before


def test_the_ceiling_is_the_class_measured():
    assert regnalmisread.MAX_IOWA_FIRST == 576
