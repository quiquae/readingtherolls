"""An Iowa row before its volume's first head, on a page printing two years,
dated by the year in force at its own first line.

`--only iowafirst`, `iowafirstday` and `iowafirstseen` (2026-11-23 and 26)
date an undated Iowa row standing before its volume's first row that states a
regnal year, where the head's number gives the row's own margin day the one
year its page prints. They refuse a page printing two years, because the year
at its head is not every act's: CPR 1422-29's opening pages turn between
`1422.` and `1423.` up to six times a page inside 1 Henry VI. 117 rows stood
on such pages on 2026-11-27. `--only iowafirsttwo` asks the reading `--only
iowatwo` asks for the rows that have a run: the year printed last at or above
the row's own first line, read off the page PDF's word boxes and looked at on
crops (`data/aalt/iowa_rows_seen.csv`).

These are the properties that make the dating safe:

  * it is `--only iowafirst`'s rows and rule (`_iowa_first_candidates`), with
    either placement, and the year at the row's own line as the second
    witness, EQUAL to the year the head gives;
  * a page of one year is the other first-head datings', so no row is the
    business of two;
  * a line not read, read on another page, read under a year the page does
    not print, or under the page's other year dates nothing;
  * a row whose own text runs on past another of its page's year marks dates
    nothing; one that only closes with the next act's year is one act;
  * a row any first-head pass dated is no head for any of them;
  * four columns move and nothing else, apply and revert return the corpus
    to its bytes, the class has a ceiling, and the gate asks the ledger.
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
    OTHER, TEXT, VOL, _page, _text)
from etl.tests.test_the_iowa_row_placed_by_its_own_day import (  # noqa: E402
    _beside)
from etl.tests.test_the_year_at_an_iowa_rows_own_line import (  # noqa: E402
    _rows)
from etl.tests.test_the_rows_before_a_volumes_first_head import (  # noqa: E402
    _first, _first_corpus)

NO_HOLD = "/nonexistent/iowa_day_held.csv"
NO_SEEN = "/nonexistent/iowa_page_years_seen.csv"
NO_ROWS = "/nonexistent/iowa_rows_seen.csv"
ANOTHER_DAY = "  Feb.  3.   "
# The row's act line stands under `1251.` at the head of the margin; `1252.`
# is printed lower, over the next act.
TWO = _page("1251.", extra="  1252.  Feb. 2.  The like to the abbot.\n")
# Page 1 holds another act; page 2 holds `early` and prints two years.
ONE_PAGE = _text(_page("1250.", OTHER), TWO)
# `early`'s opening on both pages; only page 2's act line opens with its day.
TWO_PAGES = _text(_beside("1250.", ANOTHER_DAY), TWO)
MODES = ("IOWA_FIRST", "IOWA_FIRST_DAY", "IOWA_FIRST_SEEN", "IOWA_FIRST_TWO")


@pytest.fixture(autouse=True)
def _scratch_ledgers(monkeypatch, tmp_path):
    """The repository's ledgers, hold and readings name real slugs and pages;
    these fixtures read none of them unless a test says so."""
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_HELD", NO_HOLD)
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN_PAGES", NO_SEEN)
    monkeypatch.setattr(regnalturnover, "IOWA_ROWS_SEEN", NO_ROWS)
    for name in MODES:
        spec = getattr(regnalmisread, name)
        monkeypatch.setattr(regnalmisread, name, dataclasses.replace(
            spec, path=str(tmp_path / f"{name.lower()}.csv")))


def _line(tmp_path, page=2, year="1251", status="confirmed", pdf=True,
          slug="early"):
    return _rows(tmp_path, (VOL, page, slug, year, status), pdf=pdf)


def _dating(db, text, rows, held=NO_HOLD):
    conn = _open(db)
    got = {}
    return (regnalmisread.iowa_first_two_proposals(
        conn, got, lambda code: text if code == VOL else None, rows,
        seen_path=NO_SEEN, held_path=held), got)


def _left(got, words, slug="early"):
    return any(slug in slugs and words in why
               for why, slugs in got["iowa_first_two_left"].items())


def test_a_row_on_a_two_year_page_is_dated_by_the_year_at_its_line(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE, _line(tmp_path))
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (p["old_regnal_year"], int(p["new_regnal_year"])) == (None, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251 and p["page_number"] == 2
    assert "page 2 of the Iowa text holds its opening" in p["note"]
    assert "stands under 1251., the last printed above it" in p["note"]
    assert "first row stating a regnal year, h1, whose head reads 35" in (
        p["note"])
    assert got["iowa_first_two_asked"] == 1     # `late` is after the head


def test_a_row_on_two_pages_placed_by_its_own_day_is_dated_by_its_line(
        tmp_path):
    db = _first_corpus(tmp_path)
    props, _ = _dating(db, TWO_PAGES, _line(tmp_path))
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert p["new_entry_date"] == "1251-01-28" and p["page_number"] == 2
    assert "only on page 2 does the line it begins on open with its own" in (
        p["note"])


@pytest.mark.parametrize("text", [ONE_PAGE, TWO_PAGES])
def test_the_other_first_head_datings_refuse_the_two_year_page(
        tmp_path, text):
    """No row is the business of two datings: on the pages that date it
    here, `--only iowafirst`, `iowafirstday` and `iowafirstseen` refuse."""
    db = _first_corpus(tmp_path)
    first, _ = _first(db, text)
    assert first == []
    conn = _open(db)
    by_text = lambda code: text if code == VOL else None  # noqa: E731
    assert regnalmisread.iowa_first_day_proposals(
        conn, {}, by_text, held_path=NO_HOLD) == []
    assert regnalmisread.iowa_first_seen_proposals(
        conn, {}, by_text, NO_SEEN, held_path=NO_HOLD) == []
    props, _ = _dating(db, text, _line(tmp_path))
    assert [p["slug"] for p in props] == ["early"]


def test_a_page_of_one_year_is_the_other_datings(tmp_path):
    db = _first_corpus(tmp_path)
    one_year = _text(_page("1250.", OTHER), _page("1251."))
    props, got = _dating(db, one_year, _line(tmp_path))
    assert props == []
    assert _left(got, "another first-head dating judges it")
    first, _ = _first(db, one_year)
    assert [p["slug"] for p in first] == ["early"]


@pytest.mark.parametrize("kw", [
    {"page": 1},                       # read on another page
    {"status": "proposed"},            # not confirmed
    {"pdf": False},                    # names no PDF
    {"slug": "late"},                  # another row's reading
])
def test_a_line_not_read_on_its_page_dates_nothing(tmp_path, kw):
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE, _line(tmp_path, **kw))
    assert props == []
    assert _left(got, "has not been read on the page PDF")


def test_no_reading_dates_nothing(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE, NO_ROWS)
    assert props == []
    assert _left(got, "has not been read on the page PDF")


def test_a_line_under_a_year_the_page_does_not_print_dates_nothing(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE, _line(tmp_path, year="1253"))
    assert props == []
    assert _left(got, "a year its page is not read as printing")


def test_a_line_under_the_pages_other_year_dates_nothing(tmp_path):
    """The page prints 1252 too, but 35 Henry III gives 28 January 1251: the
    two witnesses disagree, so nothing is written."""
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE, _line(tmp_path, year="1252"))
    assert props == []
    assert any("early" in slugs for slugs in got["iowa_first_two_left"].values())


@pytest.mark.parametrize("tail, dated", [
    (" 1252. Grant to the prior of Bath of a tun of wine.", False),
    (" 1252.", True),                  # the next act's year mark closes it
    (" 1252. MEMBRANE 4.", True),
])
def test_a_row_running_past_a_year_mark_dates_nothing(tmp_path, tail, dated):
    db = _first_corpus(tmp_path, early={"entry_text": TEXT + tail})
    props, got = _dating(db, ONE_PAGE, _line(tmp_path))
    assert ([p["slug"] for p in props] == ["early"]) is dated
    if not dated:
        assert _left(got, "runs on past a year mark")


def _line_beside(tmp_path, day):
    """A confirmed reading of `early`'s line on page 2, reading `day`
    beside it."""
    path = tmp_path / "iowa_rows_seen.csv"
    path.write_text(
        "volume_code,page,pdf,slug,day,line_y,year_marks,year,status,"
        "decided_by,note\n"
        f'{VOL},2,p0002.pdf,early,"{day}",100.0,1251.@70.0 1252.@300.0,'
        "1251,confirmed,test,\n", encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("day, dated", [
    ("Jan. 28.", True),       # the day the row carries
    ("Jan. 2.", False),       # a digit lost: `July 2.` read as `July 12.`
    ("Feb. 28.", False),      # another month
    ("", False),              # no day read
])
def test_a_line_read_beside_another_day_dates_nothing(tmp_path, day, dated):
    """A reading is of the entry's own line only where it reads beside it the
    day the entry carries. CPR 1408-13 page 2 prints `July 2.` beside Thomas
    Laton's presentation (`h4v4-00011`), which the text reads `July 12.`, so
    a reading of its line taken alone would date it 12 July 1409
    (2026-11-28)."""
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE, _line_beside(tmp_path, day))
    assert ([p["slug"] for p in props] == ["early"]) is dated
    if not dated:
        assert _left(got, "another margin day than the one it carries")


def test_a_line_read_and_rejected_as_the_rows_witness_dates_nothing(tmp_path):
    """A line can be read right and still be no witness to its row: CPR
    1408-13's `h4v4-00013` and CPR 1422-29's `h6v1-00190` run on past a
    year mark the text layer lost or garbled (2026-11-28), so their readings
    stand `rejected`, and the refusal says so rather than calling the line
    unread."""
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE, _line(tmp_path, status="rejected"))
    assert props == []
    assert _left(got, "rejects it as a witness to the row")


def test_a_held_row_is_left(tmp_path):
    held = tmp_path / "held.csv"
    held.write_text("slug,status\nearly,confirmed\n", encoding="utf-8")
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE, _line(tmp_path), held=str(held))
    assert props == []
    assert _left(got, "prints another margin day")


def test_the_class_has_a_ceiling(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_FIRST_TWO", 0)
    with pytest.raises(regnalmisread.TooManyIowaFirstTwoToDate):
        _dating(db, ONE_PAGE, _line(tmp_path))


def test_the_ceiling_is_the_class_measured():
    assert regnalmisread.MAX_IOWA_FIRST_TWO == 117


def test_apply_moves_four_columns_and_revert_returns_the_bytes(tmp_path):
    db = _first_corpus(tmp_path)
    spec = regnalmisread.IOWA_FIRST_TWO
    line = _line(tmp_path)
    before = _state(_open(db))
    props, _ = _dating(db, ONE_PAGE, line)
    regnalmisread.write_ledger(props, ledger=spec)
    n = regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec)
    assert n == 1
    after = _state(_open(db))
    assert after["early"] == ("1251-01-28", 1251, 35, "inferred")
    assert {k: v for k, v in after.items() if k != "early"} == {
        k: v for k, v in before.items() if k != "early"}
    again, _ = _dating(db, ONE_PAGE, line)
    assert again == []                        # dated now: nothing to propose
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1
    assert _state(_open(db)) == before


def test_a_row_this_pass_dated_is_no_head_for_any_first_head_pass(tmp_path):
    """The row this pass dated holds the head's number, so read as a head it
    would take the row between it and the reader's first head out of every
    first-head class. All four passes read all four ledgers."""
    rows = [("early", HEN3, None, None, None, None, "uncertain"),
            ("refused", HEN3, None, None, None, None, "uncertain"),
            ("h1", HEN3, "1251-01-09", 1251, 1, 35, "inferred")]
    db = _corpus(tmp_path, rows, volume_code=VOL, extra={
        "early": {"raw_date_text": "Jan. 28.", "entry_text": TEXT},
        "refused": {"raw_date_text": "Michaelmas.", "entry_text": OTHER}})
    spec = regnalmisread.IOWA_FIRST_TWO
    line = _line(tmp_path)
    props, got = _dating(db, ONE_PAGE, line)
    assert [p["slug"] for p in props] == ["early"]
    assert got["iowa_first_two_asked"] == 2
    regnalmisread.write_ledger(props, ledger=spec)
    regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec)
    again, got = _dating(db, ONE_PAGE, line)
    assert again == []
    assert got["iowa_first_two_asked"] == 1        # `refused`, still asked
    assert got["iowa_first_two_heads"][VOL] == ("h1", 35)
    assert _left(got, "no margin month and day", slug="refused")
    _, first = _first(db, ONE_PAGE)
    assert first["iowa_first_asked"] == 1
    assert first["iowa_first_heads"][VOL] == ("h1", 35)
    seen_got = {}
    regnalmisread.iowa_first_seen_proposals(
        _open(db), seen_got, lambda code: ONE_PAGE if code == VOL else None,
        NO_SEEN, held_path=NO_HOLD)
    assert seen_got["iowa_first_seen_asked"] == 1


def test_the_command_writes_its_own_ledger_and_reverts(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalturnover, "IOWA_ROWS_SEEN", _line(tmp_path))
    texts = tmp_path / "texts"
    texts.mkdir()
    (texts / "iowa_h3v9.txt").write_text(ONE_PAGE, encoding="utf-8")
    before = _state(_open(db))
    assert regnalmisread.main([db, "--only", "iowafirsttwo", "--texts",
                               str(tmp_path / "none")]) == 2
    assert not os.path.exists(regnalmisread.IOWA_FIRST_TWO.path)
    assert regnalmisread.main([db, "--only", "iowafirsttwo", "--texts",
                               str(texts), "--apply"]) == 0
    assert _state(_open(db))["early"] == ("1251-01-28", 1251, 35, "inferred")
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_FIRST_TWO)
    assert [(r["slug"], r["status"]) for r in rows] == [("early", "acted")]
    for name in ("IOWA_FIRST", "IOWA_FIRST_DAY", "IOWA_FIRST_SEEN"):
        assert not os.path.exists(getattr(regnalmisread, name).path)
    assert regnalmisread.main([db, "--revert", "--only",
                               "iowafirsttwo"]) == 0
    assert _state(_open(db)) == before


def test_the_gate_asks_this_datings_ledger(tmp_path):
    """`etl.verify`'s gate reads this dating's ledger and fails when a dated
    row has lost its date."""
    from etl import verify
    from etl.db import connect
    db = _first_corpus(tmp_path)
    spec = regnalmisread.IOWA_FIRST_TWO
    props, _ = _dating(db, ONE_PAGE, _line(tmp_path))
    assert [p["slug"] for p in props] == ["early"]
    regnalmisread.write_ledger(props, ledger=spec)
    assert regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1

    def gate():
        ck = verify.Checks()
        verify.check_no_iowa_first_head_two_year_dating_has_come_undone(
            connect(db), ck)
        (status, _name, detail), = ck.results
        return status, detail

    status, detail = gate()
    assert status == verify.PASS and "all 1 of the 1" in detail, detail
    conn = _open(db)
    conn.execute("update entries set entry_date = NULL where slug = 'early'")
    conn.commit()
    status, detail = gate()
    assert status == verify.FAIL and "early" in detail, detail


# The page PDF's reading GOVERNS the text's margin years (2026-11-27): CPR
# 1408-13's text page 2 reads `1408.` and `1400.` where the page prints
# `1408.` and `1409.`, so its rows read under `1409.` (h4v4-00003 to -00008)
# were refused as under a year the page does not print.
from etl.tests.test_the_page_year_read_on_an_iowa_pdf import (  # noqa: E402
    _seen)

TEXT_MISREADS = _text(_page("1250.", OTHER), _page(
    "1261.", extra="  1252.  Feb. 2.  The like to the abbot.\n"))


def _governed(db, text, rows, seen):
    conn = _open(db)
    got = {}
    return (regnalmisread.iowa_first_two_proposals(
        conn, got, lambda code: text if code == VOL else None, rows,
        seen_path=seen, held_path=NO_HOLD), got)


def test_a_two_year_page_takes_its_years_from_its_reading(tmp_path):
    db = _first_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251 1252", "rejected"))
    props, got = _governed(db, TEXT_MISREADS, _line(tmp_path), seen)
    assert [p["slug"] for p in props] == ["early"], got["iowa_first_two_left"]
    assert props[0]["new_entry_date"] == "1251-01-28"


def test_without_its_reading_the_text_years_still_refuse_it(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _governed(db, TEXT_MISREADS, _line(tmp_path), NO_SEEN)
    assert props == []
    assert _left(got, "not read as printing")


def test_a_two_year_text_read_as_one_year_takes_that_year(tmp_path):
    """CPR 1364-67's page 15 (`e3v13-00082`): its text reads the body's
    `120l.` as a second margin year; its PDF prints only `1364.`. The row
    stays this dating's, so a revert of it re-proposes its own rows."""
    db = _first_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _governed(db, ONE_PAGE, _line(tmp_path), seen)
    assert [p["slug"] for p in props] == ["early"], got["iowa_first_two_left"]
    assert ("that page prints 1251. in its margin, read on its page PDF"
            " (iowa_page_years_seen.csv), where the text reads 1251. and"
            " 1252., and the entry's own first line stands under 1251."
            ) in props[0]["note"], props[0]["note"]


def test_a_one_year_text_read_as_another_year_is_not_this_datings(tmp_path):
    db = _first_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    text = _text(_page("1250.", OTHER), _page("1252."))
    props, got = _governed(db, text, _line(tmp_path), seen)
    assert props == []
    assert _left(got, "does not print two years")


def test_a_one_year_text_read_as_two_years_is_this_datings(tmp_path):
    db = _first_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251 1252", "rejected"))
    text = _text(_page("1250.", OTHER), _page("1252."))
    props, got = _governed(db, text, _line(tmp_path), seen)
    assert [p["slug"] for p in props] == ["early"], got["iowa_first_two_left"]
    assert "where the text reads 1252." in props[0]["note"]
