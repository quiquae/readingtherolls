"""A row before its volume's first head, placed on its page by the reading of
its own first line, where its day opens the act's line on several pages.

`--only iowafirstday`, `iowafirstseen` and `iowafirsttwo` place a row whose
opening stands on several pages on the ONE page whose act line opens with its
own margin day (`iowa_day_witness`). CPR 1422-29's first pages print the
council's inspeximus and "The like of letters patent, dated 12 June, 1 Henry
V" beside `Dec. 15.` on up to eight pages each, so 36 rows stood refused on
2026-11-28 (`_IOWA_DAY_NOT_ONE`). Each act names its grantee (Hampstede,
Socurman, Bolron), and 35 were found on their page PDFs by it and read
there: `data/aalt/iowa_rows_seen.csv`.

These are the properties that make the placement safe:

  * only a CONFIRMED reading places a row, and only where it names this
    volume and one of the pages the row's opening stands on;
  * the reading must read the row's own margin day (a misread day is
    `--only iowafirstprinted`'s), and name a page whose act line opens with
    that day where the text has any;
  * the page it names must be the ONE page whose occurrence of the opening
    runs on with the row's whole reading longest, so text and scan agree;
  * the datings of rows with a run do not ask it, so a reading moves none of
    them, and a placed row is still the business of one dating only.
"""
from __future__ import annotations

import csv
import dataclasses
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread, regnalturnover                    # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    _open)
from etl.tests.test_the_page_year_an_iowa_page_prints import (  # noqa: E402
    TEXT, VOL, _page, _text)
from etl.tests.test_the_year_at_an_iowa_rows_own_line import (  # noqa: E402
    ROWS_FIELDS)
from etl.tests.test_the_rows_before_a_volumes_first_head import (  # noqa: E402
    _first_corpus)

NO_HOLD = "/nonexistent/iowa_day_held.csv"
NO_SEEN = "/nonexistent/iowa_page_years_seen.csv"
NO_ROWS = "/nonexistent/iowa_rows_seen.csv"
MODES = ("IOWA_FIRST", "IOWA_FIRST_DAY", "IOWA_FIRST_SEEN", "IOWA_FIRST_TWO",
         "IOWA_FIRST_PRINTED")
# Another grant to the same man: its first 46 letters are the row's, so its
# opening stands on page 1 too, beside the same day; it names a park.
VARIANT = "Grant for life to Alan Burnel of the custody of the king's park."
# The row's own page prints two years: `1251.` over its act, `1252.` lower.
TWO = _page("1251.", extra="  1252.  Feb. 2.  The like to the abbot.\n")
ON_TWO_YEARS = _text(_page("1251.", VARIANT), TWO)
ON_ONE_YEAR = _text(_page("1251.", VARIANT), _page("1251."))
# Both pages hold the row's whole reading beside its day: no page is its own.
TWICE = _text(_page("1251."), _page("1251."))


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


def _reading(tmp_path, page=2, day="Jan. 28.", status="confirmed",
             year="1251", slug="early", volume_code=VOL, twice=None):
    """iowa_rows_seen.csv holding one reading of `slug`'s own first line."""
    path = tmp_path / "iowa_rows_seen.csv"
    rows = [(volume_code, page, slug, day, year, status)]
    if twice:
        rows.append(twice)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(ROWS_FIELDS)
        for code, pg, sl, dy, yr, st in rows:
            w.writerow([code, pg, f"p{pg:04d}.pdf", sl, dy, "100.0",
                        "1251.@70.0 1252.@300.0", yr, st, "test", ""])
    return str(path)


def _by(text):
    return lambda code: text if code == VOL else None


def _two(db, text, rows):
    got = {}
    return (regnalmisread.iowa_first_two_proposals(
        _open(db), got, _by(text), rows, seen_path=NO_SEEN,
        held_path=NO_HOLD), got)


def _day(db, text, rows):
    got = {}
    return (regnalmisread.iowa_first_day_proposals(
        _open(db), got, _by(text), held_path=NO_HOLD, seen_path=NO_SEEN,
        rows_path=rows), got)


def _seen(db, text, rows):
    got = {}
    return (regnalmisread.iowa_first_seen_proposals(
        _open(db), got, _by(text), NO_SEEN, held_path=NO_HOLD,
        rows_path=rows), got)


def _left(got, key, words, slug="early"):
    return any(slug in slugs and words in why
               for why, slugs in got[key].items())


NOT_ONE = "opens with its own margin day on more than one of the pages"


def test_without_a_reading_the_day_places_it_nowhere(tmp_path):
    """The class: the row's opening stands on both pages and its own day
    opens the act's line on both, so every first-head dating refuses it."""
    db = _first_corpus(tmp_path)
    props, got = _two(db, ON_TWO_YEARS, NO_ROWS)
    assert props == [] and _left(got, "iowa_first_two_left", NOT_ONE)
    props, got = _day(db, ON_ONE_YEAR, NO_ROWS)
    assert props == [] and _left(got, "iowa_first_day_left", NOT_ONE)
    assert got["iowa_first_day_by_reading"] == 0


def test_a_reading_places_it_on_its_two_year_page(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _two(db, ON_TWO_YEARS, _reading(tmp_path))
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert int(p["new_regnal_year"]) == 35 and p["page_number"] == 2
    assert "found by a name in it (iowa_rows_seen.csv)" in p["note"]
    assert "page 2 is the one whose text runs on with its whole reading" in (
        p["note"])
    assert got["iowa_first_two_by_reading"] == 1


def test_a_reading_places_it_where_its_day_opens_no_line(tmp_path):
    """The text sets the day past the day test's indent on both pages (the
    review of 2026-11-28 found 4 of the 32 so: `e3v10-00018`, `e3v7-00007`,
    `h5v1-00003`, `h6v1-00118`), so it opens no line; the reading of the
    one page whose text runs on with the whole act places it."""
    db = _first_corpus(tmp_path)
    deep = " " * 20 + "Jan. 28."
    text = _text(_page("1251.", VARIANT).replace("  Jan. 28.", deep),
                 TWO.replace("  Jan. 28.", deep))
    props, got = _two(db, text, NO_ROWS)
    assert props == [] and _left(got, "iowa_first_two_left", NOT_ONE)
    props, got = _two(db, text, _reading(tmp_path))
    assert [p["slug"] for p in props] == ["early"]
    assert props[0]["new_entry_date"] == "1251-01-28"
    assert got["iowa_first_two_by_reading"] == 1


def test_a_reading_places_it_on_its_one_year_page(tmp_path):
    db = _first_corpus(tmp_path)
    props, got = _day(db, ON_ONE_YEAR, _reading(tmp_path))
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert p["new_entry_date"] == "1251-01-28" and p["page_number"] == 2
    assert "found by a name in it" in p["note"]
    assert got["iowa_first_day_by_reading"] == 1


@pytest.mark.parametrize("text", [ON_TWO_YEARS, ON_ONE_YEAR])
def test_a_placed_row_is_the_business_of_one_dating(tmp_path, text):
    db = _first_corpus(tmp_path)
    rows = _reading(tmp_path)
    dated = [len(_two(db, text, rows)[0]), len(_day(db, text, rows)[0]),
             len(_seen(db, text, rows)[0])]
    assert sorted(dated) == [0, 0, 1]


@pytest.mark.parametrize("kw", [
    {"status": "proposed"},             # not confirmed
    {"status": "rejected"},
    {"page": 3},                         # a page its opening is not on
    {"page": 1},                         # the page whose run is shorter
    {"day": "Jan. 27."},                 # another day than its own
    {"volume_code": "patent/ia_iowa_h3v8"},
])
def test_a_reading_that_cannot_witness_the_page_places_nothing(tmp_path, kw):
    db = _first_corpus(tmp_path)
    props, got = _two(db, ON_TWO_YEARS, _reading(tmp_path, **kw))
    assert props == [] and _left(got, "iowa_first_two_left", NOT_ONE)
    assert got["iowa_first_two_by_reading"] == 0


def test_a_reading_of_a_page_whose_line_opens_with_another_day_is_refused(
        tmp_path):
    """Page 1 holds the row's whole reading beside another day; pages 2 and
    3 hold the variant beside the row's own day. A reading naming page 1
    contradicts the text's day there, so it places nothing."""
    db = _first_corpus(tmp_path)
    text = _text(_page("1251.").replace("Jan. 28.", "Jan. 27."),
                 _page("1251.", VARIANT), _page("1251.", VARIANT))
    props, got = _day(db, text, _reading(tmp_path, page=1))
    assert props == [] and _left(got, "iowa_first_day_left", NOT_ONE)


def test_a_reading_cannot_choose_between_two_pages_holding_the_whole_act(
        tmp_path):
    """Both pages hold the row's whole reading beside its day: the text gives
    no one page the run, so the reading is not taken."""
    db = _first_corpus(tmp_path)
    props, got = _day(db, TWICE, _reading(tmp_path))
    assert props == [] and _left(got, "iowa_first_day_left", NOT_ONE)


def test_a_row_read_twice_two_ways_places_nothing(tmp_path):
    db = _first_corpus(tmp_path)
    rows = _reading(tmp_path, twice=(VOL, 1, "early", "Jan. 28.", "1251",
                                     "confirmed"))
    props, got = _two(db, ON_TWO_YEARS, rows)
    assert props == [] and _left(got, "iowa_first_two_left", NOT_ONE)


def test_a_reading_later_rejected_on_the_same_page_places_nothing(tmp_path):
    """Read confirmed, then rejected as a witness to the row (it runs on past
    a year mark the text lost, as `h4v4-00013` did on 2026-11-28): the slug
    is read two ways, so it is rejected, and the day it once read places
    nothing."""
    db = _first_corpus(tmp_path)
    rows = _reading(tmp_path, twice=(VOL, 2, "early", "Jan. 28.", "1251",
                                     "rejected"))
    props, got = _two(db, ON_TWO_YEARS, rows)
    assert props == [] and _left(got, "iowa_first_two_left", NOT_ONE)
    assert regnalmisread.iowa_rows_read(rows) == {}


def test_iowa_rows_read_keeps_only_confirmed_readings_with_a_day(tmp_path):
    rows = _reading(tmp_path, twice=(VOL, 4, "other", "Jan. 9.", "1251",
                                     "proposed"))
    assert regnalmisread.iowa_rows_read(rows) == {
        "early": (VOL, 2, (1, 28))}
    assert regnalmisread.iowa_rows_read(NO_ROWS) == {}


def test_the_datings_of_rows_with_a_run_do_not_ask_the_reading():
    """Only the three first-head datings pass `read` to the day witness."""
    import inspect
    src = inspect.getsource(regnalmisread)
    calls = [line for line in src.splitlines()
             if "iowa_day_witness(conn" in line and "def " not in line]
    assert len(calls) == 6
    for name, asks in (("iowa_day_proposals", False),
                       ("iowa_day_seen_proposals", False),
                       ("iowa_two_proposals", False),
                       ("iowa_first_day_proposals", True),
                       ("iowa_first_seen_proposals", True),
                       ("iowa_first_two_proposals", True)):
        body = inspect.getsource(getattr(regnalmisread, name))
        assert ("read=iowa_rows_read(" in body) == asks, name
