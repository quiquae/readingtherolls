"""An Iowa row whose opening stands on more than one page, placed by its day.

The Iowa datings (`--only iowa`, `--only iowaseen`) find an undated row's
page by the first letters of its reading, and refuse it where they stand on
more than one page: 79 rows on the served corpus of 2026-11-20, on 2 to 57
pages each (a formula opening, `To the escheator ...`, stands on many). The
calendar prints an act's margin date level with its first line, and
`pdftotext -layout` keeps the two on one line, so `--only iowaday` places such
a row on the ONE page where the line its opening begins on opens with its own
margin day, then dates it by the Iowa dating's rule: 55 are placed, 33 dated.

These are the properties that make the dating safe:

  * the day must stand on the act's own line: the same day elsewhere on a
    page does not place the row there, and `Jan. 2.` is not `Jan. 28.`;
  * two pages, or none, carrying the day on the act's line date nothing;
  * a row whose opening stands on one page is the other Iowa datings', so no
    row is the business of two;
  * the placed page must print one year, its run's, as the Iowa dating asks;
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
    HEN3, _corpus, _ledger, _open)
from etl.tests.test_the_page_year_an_iowa_page_prints import (  # noqa: E402
    OTHER, TEXT, VOL, _iowa_corpus, _page, _state, _text)

# The held row's reading opens TEXT and carries `Jan. 28`; `_page` prints TEXT
# on a line opening `Jan. 28.`.
DAY = "  Jan. 28.   "


def _beside(margin: str, day: str, extra: str = "") -> str:
    """A page carrying the row's opening on a line opening with `day`."""
    return _page(margin, extra=extra).replace(DAY, day)


def _dating(db, text, held=None):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return (regnalmisread.iowa_day_proposals(
        conn, got, lambda code: text if code == VOL else None,
        held_path=held or "/nonexistent/iowa_day_held.csv"), got)


def _left(got, words):
    return any("held" in slugs and words in why
               for why, slugs in got["iowa_day_left"].items())


def test_the_one_page_whose_act_line_carries_its_day_dates_the_row(tmp_path):
    db = _iowa_corpus(tmp_path)
    props, _ = _dating(db, _text(_beside("1250.", "  Feb.  3.   "),
                                 _page("1251.")))
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251
    assert p["page_number"] == 2
    assert "only on page 2 of the text does the line it begins on" in p["note"]


def test_another_months_same_day_does_not_place_it(tmp_path):
    """`Feb. 28.` on the act's line of one page is not the row's `Jan. 28`."""
    db = _iowa_corpus(tmp_path)
    props, _ = _dating(db, _text(_beside("1250.", "  Feb. 28.   "),
                                 _page("1251.")))
    assert [(p["slug"], p["page_number"]) for p in props] == [("held", 2)]


@pytest.mark.parametrize("pages", [
    # the day on the act's line of both pages
    (_page("1251."), _page("1251.")),
    # on neither
    (_beside("1251.", "  Feb.  3.   "), _beside("1251.", "             ")),
    # on neither act line, though one page prints the day on ANOTHER line:
    # the page-wide test of 2026-11-19 would have placed it there
    (_beside("1251.", "  Feb.  3.   ",
             extra=f"  Jan. 28.   {OTHER}\n"),
     _beside("1251.", "  March 4.   ")),
    # `Jan. 2.` is not `Jan. 28.`, nor `Jan. 280.`
    (_beside("1251.", "  Jan. 2.    "), _beside("1251.", "  Jan. 280.  ")),
])
def test_a_day_not_on_one_act_line_places_nothing(tmp_path, pages):
    db = _iowa_corpus(tmp_path)
    props, got = _dating(db, _text(*pages))
    assert props == []
    assert _left(got, "on more than one of the pages its opening stands on,"
                      " or on none")


def test_a_row_on_one_page_is_the_other_iowa_datings(tmp_path):
    """Its day on its line, its page its run's year: still not this dating's,
    because `--only iowa` (or `iowaseen`) judges a row on one page."""
    db = _iowa_corpus(tmp_path)
    props, got = _dating(db, _text(_page("1251."), _page("1251.", OTHER)))
    assert props == []
    assert _left(got, "--only iowa or iowaseen")


def test_an_opening_on_no_page_is_refused(tmp_path):
    db = _iowa_corpus(tmp_path)
    props, got = _dating(db, _text(_page("1251.", OTHER)))
    assert props == []
    assert _left(got, "stand on no page")


def _held_reading(tmp_path, reading):
    """The fixture's corpus, its undated row reading `reading`."""
    return _corpus(tmp_path, [
        *[(f"n{i}", HEN3, "1251-01-09", 1251, 1, 35, "inferred")
          for i in range(6)],
        ("held", HEN3, None, None, 1, 85, "uncertain")],
        volume_code=VOL, extra={"held": {"raw_date_text": "Jan. 28",
                                         "entry_text": reading}})


def test_a_reading_that_opens_with_its_own_margin_date_is_refused(tmp_path):
    """The Iowa dating's refusal stands here too: the reader did not take
    `Eeb, 3.`, so the day the row carries is the act above's."""
    db = _held_reading(tmp_path, "Eeb, 3. " + TEXT)
    body = "Eeb, 3. " + TEXT
    props, got = _dating(db, _text(_page("1250.", body).replace(
        DAY, "  Feb.  3.   "), _page("1251.", body)))
    assert props == []
    assert _left(got, "opens with a margin date")


def test_a_reading_too_short_to_find_is_refused(tmp_path):
    db = _held_reading(tmp_path, "Grant to Alan.")
    props, got = _dating(db, _text(_page("1251.", "Grant to Alan."),
                                   _page("1251.", "Grant to Alan.")))
    assert props == []
    assert _left(got, "too short")


@pytest.mark.parametrize("margin, words", [
    ("1252.", "another year"),
    ("Membrane", "no year"),
])
def test_the_placed_page_must_print_its_runs_one_year(tmp_path, margin,
                                                      words):
    db = _iowa_corpus(tmp_path)
    props, got = _dating(db, _text(_beside("1251.", "  Feb.  3.   "),
                                   _page(margin)))
    assert props == []
    assert _left(got, words), got["iowa_day_left"]


def test_a_placed_page_printing_two_years_dates_nothing(tmp_path):
    db = _iowa_corpus(tmp_path)
    two = _page("1251.", extra="   1252.           Membrane 4.\n")
    props, got = _dating(db, _text(_beside("1251.", "  Feb.  3.   "), two))
    assert props == []
    assert _left(got, "more than one year")


def test_more_than_the_class_is_an_error_not_a_shorter_list(tmp_path,
                                                             monkeypatch):
    db = _iowa_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_DAY", 0)
    with pytest.raises(regnalmisread.TooManyIowaDayToDate):
        _dating(db, _text(_beside("1250.", "  Feb.  3.   "), _page("1251.")))


def _two_pages():
    return _text(_beside("1250.", "  Feb.  3.   "), _page("1251."))


def test_four_columns_move_and_the_revert_returns_the_bytes(tmp_path):
    db = _iowa_corpus(tmp_path)
    path = _ledger(tmp_path)
    before = _state(_open(db))
    props, _ = _dating(db, _two_pages())
    regnalmisread.write_ledger(props, path, ledger=regnalmisread.IOWA_DAY)
    assert regnalmisread.apply_correction(
        _open(db),
        regnalmisread.read_ledger(path, ledger=regnalmisread.IOWA_DAY),
        path, ledger=regnalmisread.IOWA_DAY) == 1
    after = _state(_open(db))
    assert after["held"] == ("held", "1251-01-28", 1251, 1, 35, "inferred",
                             None, None, "Jan. 28", TEXT)
    assert {k: v for k, v in after.items() if k != "held"} == {
        k: v for k, v in before.items() if k != "held"}
    props, _ = _dating(db, _two_pages())
    assert props == []                       # a second run finds nothing
    assert regnalmisread.revert(
        _open(db),
        regnalmisread.read_ledger(path, ledger=regnalmisread.IOWA_DAY),
        path, ledger=regnalmisread.IOWA_DAY) == 1
    assert _state(_open(db)) == before


def test_the_command_dates_by_the_day_and_reverts_alone(tmp_path,
                                                       monkeypatch, capsys):
    """`--only iowaday` writes its own ledger, needs the texts, and its revert
    leaves the other Iowa datings' ledgers alone."""
    db = _iowa_corpus(tmp_path)
    ledger = tmp_path / "iowaday.csv"
    others = {name: tmp_path / f"{name.lower()}.csv"
              for name in ("IOWA", "IOWA_SEEN")}
    monkeypatch.setattr(regnalmisread, "IOWA_DAY",
                        dataclasses.replace(regnalmisread.IOWA_DAY,
                                            path=str(ledger)))
    for name, path in others.items():
        monkeypatch.setattr(regnalmisread, name,
                            dataclasses.replace(getattr(regnalmisread, name),
                                                path=str(path)))
    texts = tmp_path / "texts"
    texts.mkdir()
    assert regnalmisread.main([db, "--only", "iowaday", "--texts",
                               str(texts), "--apply"]) == 2
    assert not ledger.exists()
    assert "nothing written" in capsys.readouterr().err
    (texts / "iowa_h3v9.txt").write_text(_two_pages(), encoding="utf-8")
    assert regnalmisread.main([db, "--only", "iowaday", "--texts",
                               str(texts), "--apply"]) == 0
    assert _state(_open(db))["held"][1] == "1251-01-28"
    assert not any(path.exists() for path in others.values())
    assert regnalmisread.main([db, "--revert", "--only", "iowaday"]) == 0
    assert _state(_open(db))["held"][1] is None


def _held(tmp_path, *rows, header="slug,status,decided_by,note"):
    path = tmp_path / "held.csv"
    path.write_text(header + "\n" + "".join(
        f"{slug},{status},test,read on the scan\n" for slug, status in rows),
        encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("status, holds", [
    ("confirmed", True), ("proposed", True),
    ("rejected", False), ("withdrawn", False)])
def test_a_row_the_scan_refutes_is_held_back(tmp_path, status, holds):
    """The day test reads the same text as the date, so a misread day (the
    scan's `Sept. 5.` read `Sept. 6.`) is refused only by a hold the
    proposer reads."""
    db = _iowa_corpus(tmp_path)
    props, got = _dating(db, _two_pages(),
                         held=_held(tmp_path, ("held", status)))
    assert bool(props) is not holds
    assert _left(got, "iowa_day_held.csv") is holds


@pytest.mark.parametrize("header", ["\ufeffslug,status,decided_by,note",
                                    "Slug,Status,decided_by,note"])
def test_a_hold_file_it_cannot_read_is_refused(tmp_path, header):
    db = _iowa_corpus(tmp_path)
    with pytest.raises(regnalmisread.IowaDayHeldUnreadable):
        _dating(db, _two_pages(),
                held=_held(tmp_path, ("held", "confirmed"), header=header))


def test_the_tracked_hold_names_the_misread_day():
    held = regnalmisread.read_iowa_day_held()
    assert "patent-ia_iowa_r2v6-04193" in held


def test_another_page_wins_only_where_the_reading_runs_on_longest(tmp_path):
    """The act's own page indents its date past the line test, and another
    page holds a same-day act with the same opening: the other page's text
    stops agreeing with the reading sooner, so the row is refused rather
    than placed there (`e3v10-00352`'s shape). The guard only refuses: it
    never places a row the day test alone would not."""
    db = _iowa_corpus(tmp_path)
    deep = _page("1251.").replace(DAY, " " * 16 + "Jan. 28. ")
    formula = _page("1251.", "Grant for life to Alan Burnel of the custody"
                             " of the manor of Kew.")
    props, got = _dating(db, _text(deep, formula))
    assert props == []
    assert _left(got, "is not where its reading runs on longest")
