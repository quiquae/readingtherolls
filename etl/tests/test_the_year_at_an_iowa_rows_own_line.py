"""An undated Iowa row on a page printing two years, dated by its own line.

Every Iowa dating refuses a page whose margin prints two years, because the
year at its head is not every act's: page 315 of CPR 1358-61 prints `1359.`,
`1360.`, `1359.`, `1360.`, `1359.` down its margin as the acts' dates turn
between December and January. The year in force for an act is the one printed
last at or above its own first line. `etl.regnalturnover --iowa` read dated
rows so (`data/aalt/iowa_rows_seen.csv`, one row an entry: the line's place on
the page PDF, the year marks and theirs, looked at on a crop). `--only
iowatwo` reads the undated rows the same way and dates one where that year is
the year its run's head gives its own day.

These are the properties that make the dating safe:

  * two printed witnesses EQUAL, the undated repair's rule: the row's line
    year, read on the page PDF and confirmed, and its run's year;
  * a line not read, read on another page or volume, read under a year the
    page does not print, or under another year than the run's dates nothing;
  * a row whose text holds another of its page's years with words after it
    runs on past a year mark and dates nothing; one that only closes with the
    next act's year mark (and its membrane heading) is one act;
  * a repaired day (`80` for 30) dates nothing until its scan is read;
  * a page of one year is the other datings', so no row is the business of
    two; four columns move, the revert returns the bytes, and the class has a
    ceiling.
"""
from __future__ import annotations

import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread, regnalturnover                    # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    HEN3, _corpus, _ledger, _open)
from etl.tests.test_the_page_year_an_iowa_page_prints import (  # noqa: E402
    OTHER, TEXT, VOL, _page, _state, _text)
from etl.tests.test_the_page_year_read_on_an_iowa_pdf import (  # noqa: E402
    NO_YEAR, _seen)

ROWS_FIELDS = ["volume_code", "page", "pdf", "slug", "day", "line_y",
               "year_marks", "year", "status", "decided_by", "note"]
NO_HOLD = "/nonexistent/iowa_day_held.csv"
NO_SEEN = "/nonexistent/iowa_page_years_seen.csv"
# The row's act line stands under `1251.` at the head of the margin; `1252.`
# is printed lower, over the next act.
TWO = _page("1251.", extra="  1252.  Feb. 2.  The like to the abbot.\n")


def _two_corpus(tmp_path, text=TEXT, raw="Jan. 28"):
    """A run of 35 Henry III, dated, and one undated row under a head read 85,
    which `_held_back` settles on 35: its 28 January is 1251."""
    rows = [(f"n{i}", HEN3, "1251-01-09", 1251, 1, 35, "inferred")
            for i in range(6)]
    rows.append(("held", HEN3, None, None, 1, 85, "uncertain"))
    return _corpus(tmp_path, rows, volume_code=VOL,
                   extra={"held": {"raw_date_text": raw, "entry_text": text}})


def _marks_at(year: str) -> tuple:
    """(line_y, year_marks) whose last mark at or above the line is `year`
    (`regnalturnover._marked_year`), as a reading's must be or it is no
    witness: under `1251.` at 70.0, under `1252.` at 300.0, or under a mark
    of its own for a year the page is not read as printing."""
    if year == "1252":
        return "350.0", "1251.@70.0 1252.@300.0"
    if year.isdigit() and len(year) == 4 and year != "1251":
        return "100.0", f"{year}.@70.0"
    return "100.0", "1251.@70.0 1252.@300.0"


def _rows(tmp_path, *rows, pdf=True) -> str:
    """iowa_rows_seen.csv holding (volume_code, page, slug, year, status)."""
    path = tmp_path / "iowa_rows_seen.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(ROWS_FIELDS)
        for volume_code, page, slug, year, status in rows:
            line_y, marks = _marks_at(year)
            w.writerow([volume_code, page, f"p{page:04d}.pdf" if pdf else "",
                        slug, "Jan. 28.", line_y, marks,
                        year, status, "test", ""])
    return str(path)


def _dating(db, text, rows, seen=NO_SEEN):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return (regnalmisread.iowa_two_proposals(
        conn, got, lambda code: text if code == VOL else None, rows,
        seen_path=seen, held_path=NO_HOLD), got)


def _left(got, words):
    return any("held" in slugs and words in why
               for why, slugs in got["iowa_two_left"].items())


def test_the_year_at_the_rows_own_line_dates_it(tmp_path):
    db = _two_corpus(tmp_path)
    props, _ = _dating(db, _text(TWO),
                       _rows(tmp_path, (VOL, 1, "held", "1251", "confirmed")))
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251
    assert p["page_number"] == 1
    assert "stands under 1251., the last printed above it" in p["note"]


@pytest.mark.parametrize("day, dated", [
    ("Jan. 28.", True),       # the day the row carries
    ("Jan. 2.", False),       # a digit lost: `July 2.` read as `July 12.`
    ("", False),              # no day read
])
def test_a_line_read_beside_another_day_dates_nothing(tmp_path, day, dated):
    """A reading is of the row's own line only where it reads beside it the
    day the row carries (the review of 2026-11-21: a reading keyed to the
    wrong slug, or a day the text misread, would otherwise date it)."""
    db = _two_corpus(tmp_path)
    path = tmp_path / "iowa_rows_seen.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(ROWS_FIELDS)
        w.writerow([VOL, 1, "p0001.pdf", "held", day, "100.0",
                    "1251.@70.0 1252.@300.0", "1251", "confirmed", "test", ""])
    props, got = _dating(db, _text(TWO), str(path))
    assert ([p["slug"] for p in props] == ["held"]) is dated
    if not dated:
        assert _left(got, "another margin day than the one it carries")


def test_every_iowa_dating_refuses_the_page_and_this_one_alone_dates_it(
        tmp_path):
    db = _two_corpus(tmp_path)
    rows = _rows(tmp_path, (VOL, 1, "held", "1251", "confirmed"))
    conn = _open(db)
    got = regnalmisread.survey(conn)
    by_text = lambda code: _text(TWO) if code == VOL else None  # noqa: E731
    assert regnalmisread.iowa_proposals(conn, got, by_text) == []
    assert any("held" in slugs and "more than one year" in why
               for why, slugs in got["iowa_left"].items())
    assert [p["slug"] for p in regnalmisread.iowa_two_proposals(
        conn, got, by_text, rows, seen_path=NO_SEEN,
        held_path=NO_HOLD)] == ["held"]


def test_a_page_of_one_year_is_the_other_datings(tmp_path):
    db = _two_corpus(tmp_path)
    one = _text(_page("1250.", OTHER), _page("1251."))
    props, got = _dating(db, one,
                         _rows(tmp_path, (VOL, 2, "held", "1251",
                                          "confirmed")))
    assert props == []
    assert _left(got, "another Iowa dating judges it")


@pytest.mark.parametrize("rows, words", [
    ((), "has not been read"),
    ((("held", "1251", "proposed"),), "has not been read"),
    ((("held", "1251", "rejected"),), "rejects it as a witness"),
    ((("other", "1251", "confirmed"),), "has not been read"),
    ((("held", "1253", "confirmed"),), "not read as printing"),
    ((("held", "1252", "confirmed"),), "another year above this entry"),
    ((("held", "12?1", "confirmed"),), "rejects it as a witness"),
])
def test_a_line_not_read_under_its_runs_year_dates_nothing(tmp_path, rows,
                                                            words):
    db = _two_corpus(tmp_path)
    props, got = _dating(db, _text(TWO), _rows(
        tmp_path, *((VOL, 1) + r for r in rows)))
    assert props == []
    assert _left(got, words), got["iowa_two_left"]


@pytest.mark.parametrize("volume_code, page", [
    (VOL, 2), ("patent/ia_iowa_h3v8", 1)])
def test_a_line_read_on_another_page_or_volume_is_unread(tmp_path,
                                                         volume_code, page):
    db = _two_corpus(tmp_path)
    props, got = _dating(db, _text(TWO), _rows(
        tmp_path, (volume_code, page, "held", "1251", "confirmed")))
    assert props == []
    assert _left(got, "has not been read")


def test_a_line_read_with_no_pdf_named_is_unread(tmp_path):
    db = _two_corpus(tmp_path)
    props, got = _dating(db, _text(TWO), _rows(
        tmp_path, (VOL, 1, "held", "1251", "confirmed"), pdf=False))
    assert props == []
    assert _left(got, "has not been read")


@pytest.mark.parametrize("tail, dated", [
    ("", True),
    (" 1252.", True),                        # the next act's year mark
    (" 1252. MEMBRANE 4.", True),            # and its membrane heading
    (" 1252. MEMBRANE4.", True),
    (" 1252. Feb. 2. The like to the abbot.", False),   # runs on past it
    (" 1252. NOT.21. Pardon to Edmund.", False),
])
def test_a_row_running_past_a_year_mark_dates_nothing(tmp_path, tail, dated):
    db = _two_corpus(tmp_path, text=TEXT + tail)
    props, got = _dating(db, _text(TWO),
                         _rows(tmp_path, (VOL, 1, "held", "1251",
                                          "confirmed")))
    assert [p["slug"] for p in props] == (["held"] if dated else [])
    if not dated:
        assert _left(got, "runs on past a year mark")


def test_a_repaired_day_dates_nothing(tmp_path):
    """`Jan. 80.` is read as 30 January; the scan must say so first."""
    db = _two_corpus(tmp_path, raw="Jan. 80.")
    props, got = _dating(db, _text(TWO),
                         _rows(tmp_path, (VOL, 1, "held", "1251",
                                          "confirmed")))
    assert props == []
    assert _left(got, "repaired day")


def test_a_page_read_on_its_pdf_as_two_years_is_asked_too(tmp_path):
    db = _two_corpus(tmp_path)
    page = NO_YEAR
    seen = _seen(tmp_path, (VOL, 1, "1250 1251", "rejected"))
    props, _ = _dating(db, _text(page),
                       _rows(tmp_path, (VOL, 1, "held", "1251", "confirmed")),
                       seen)
    assert [p["slug"] for p in props] == ["held"]
    # a year the PDF reading does not give the page dates nothing
    props, got = _dating(db, _text(page),
                         _rows(tmp_path, (VOL, 1, "held", "1252",
                                          "confirmed")), seen)
    assert props == []
    assert _left(got, "not read as printing")


def test_more_than_the_class_is_an_error_not_a_shorter_list(tmp_path,
                                                             monkeypatch):
    db = _two_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_TWO", 0)
    with pytest.raises(regnalmisread.TooManyIowaTwoToDate):
        _dating(db, _text(TWO),
                _rows(tmp_path, (VOL, 1, "held", "1251", "confirmed")))
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_TWO", 1)
    props, _ = _dating(db, _text(TWO),
                       _rows(tmp_path, (VOL, 1, "held", "1251", "confirmed")))
    assert len(props) == 1


def test_four_columns_move_and_the_revert_returns_the_bytes(tmp_path):
    db = _two_corpus(tmp_path)
    rows = _rows(tmp_path, (VOL, 1, "held", "1251", "confirmed"))
    path, spec = _ledger(tmp_path), regnalmisread.IOWA_TWO
    before = _state(_open(db))
    props, _ = _dating(db, _text(TWO), rows)
    regnalmisread.write_ledger(props, path, ledger=spec)
    assert regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(path, ledger=spec), path,
        ledger=spec) == 1
    after = _state(_open(db))
    moved = {k for k in after if after[k] != before[k]}
    assert moved == {"held"}
    changed = [i for i, (a, b) in enumerate(zip(before["held"],
                                                after["held"])) if a != b]
    assert changed == [1, 2, 4, 5]      # entry_date, year, regnal, confidence
    again, _ = _dating(db, _text(TWO), rows)
    assert again == []
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(path, ledger=spec), path,
        ledger=spec) == 1
    assert _state(_open(db)) == before


def test_the_tracked_reading_of_each_line_names_a_year_its_page_prints():
    """Every confirmed row of the tracked iowa_rows_seen.csv names a PDF and
    a four-digit year that is one of its own year marks, read twice the same
    way or not at all."""
    rows = list(csv.DictReader(open(regnalturnover.IOWA_ROWS_SEEN,
                                    newline="", encoding="utf-8")))
    confirmed = [r for r in rows if r["status"] == "confirmed"]
    assert len(confirmed) >= 69
    for r in confirmed:
        assert r["pdf"].startswith("p") and r["pdf"].endswith(".pdf"), r
        marks = {m.split("@")[0].rstrip(".,") for m in r["year_marks"].split()}
        assert r["year"] in marks, r["slug"]
    slugs = [r["slug"] for r in rows]
    assert len(slugs) == len(set(slugs))


def test_the_tracked_ledger_rests_on_a_line_read_on_its_pdf():
    """Every dated row of the tracked ledger has a confirmed reading of its
    own line, on its page, at the year it was dated in."""
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_TWO)
    lines = regnalturnover.read_iowa_rows()
    for r in rows:
        if r.get("status") not in ("proposed", "acted"):
            continue
        status, code, page, year = lines[r["slug"]]
        assert status == "confirmed", r["slug"]
        assert page == int(r["page_number"]), r["slug"]
        assert year == int(r["page_year"]) == int(r["new_entry_date"][:4])


def test_a_row_on_several_pages_is_placed_by_its_own_day(tmp_path):
    """The opening stands on two pages; only page 2's act line opens with the
    row's own `Jan. 28.`, and page 2 prints two years: this dating takes it
    there, as `--only iowaday` places it."""
    from etl.tests.test_the_iowa_row_placed_by_its_own_day import _beside
    db = _two_corpus(tmp_path)
    text = _text(_beside("1250.", "  Feb.  3.   "), TWO)
    props, _ = _dating(db, text,
                       _rows(tmp_path, (VOL, 2, "held", "1251", "confirmed")))
    assert [p["slug"] for p in props] == ["held"]
    assert props[0]["page_number"] == 2


def test_a_page_read_on_its_pdf_as_one_year_is_iowaseens(tmp_path):
    """Only a page the PDF reading REFUSED as two years is asked here; one
    read as one year is `--only iowaseen`'s, and a page with no reading at
    all is refused, not an error."""
    db = _two_corpus(tmp_path)
    rows = _rows(tmp_path, (VOL, 1, "held", "1251", "confirmed"))
    seen = _seen(tmp_path, (VOL, 1, "1251", "confirmed"))
    conn = _open(db)
    got = regnalmisread.survey(conn)
    by_text = lambda code: _text(NO_YEAR) if code == VOL else None  # noqa: E731
    assert regnalmisread.iowa_two_proposals(
        conn, got, by_text, rows, seen_path=seen, held_path=NO_HOLD) == []
    assert _left(got, "no year above this entry")
    assert [p["slug"] for p in regnalmisread.iowa_seen_proposals(
        conn, got, by_text, seen)] == ["held"]
    props, got = _dating(db, _text(NO_YEAR), rows, NO_SEEN)
    assert props == []
    assert _left(got, "no year above this entry")


def test_the_rows_own_year_in_its_text_is_no_second_year(tmp_path):
    """Only ANOTHER of the page's years runs the row past a mark: its own
    year, with words after it (a recital, the next page's head), does not."""
    db = _two_corpus(tmp_path,
                     text=TEXT + " 1251. Grant to the same of the like.")
    props, _ = _dating(db, _text(TWO),
                       _rows(tmp_path, (VOL, 1, "held", "1251", "confirmed")))
    assert [p["slug"] for p in props] == ["held"]
