"""The Iowa range rows' leftovers: the anniversary the other way, and the
acts the text places on no one page.

Two rows of CPR 1258-66 were enrolled on the roll of the year before theirs:
p.472 prints `Oct. 28. Canterbury.` under `1265.` beneath `49 HENRY III.`
(`h3v5-02132`, held 28 October 1264, the first day of 49), and p.188 prints
`Oct. 30. Tower of London.]` under `1261.` beneath `45 HENRY III.` and the
editors' heading `JUSTICES OF THE FORTY-SIXTH YEAR.` (`h3v5-00887`, held 30
October 1260). Each is the first days of the year after its head's: 50 and
46 Henry III began on 28 October 1265 and 1261. `_head_numbers` offered the
number before a single head for a day of its accession month before the
anniversary, never the number after it on and after it.

Four whole acts the text could not place on one page, each printed beside
its own day (read on their PDFs 2026-11-23): two mandates to Oliver de
Ingham whose eleven opening words stand on pp. 381 and 382 of CPR 1338-40, a
grant whose line the text opens with a speck (`* Sept. 7.`, p.393), and a
notification beside `Saturday after the Purification` (CPR 1258-66 p.199).
`iowa_rows_seen.csv` now places them, where its reading is confirmed, on a
page read on its PDF, at a year the page prints, beside the day the row
carries. Each was marked uncertain by name on 2026-11-21; the pass that
gives the date its page prints lifts the mark in its own ledger.

Measured over every page read on its PDF on the served corpus: offering the
number after a single head re-dates nothing on the 127 pages read before,
and the two rows once p.472 and p.188 are read.
"""
from __future__ import annotations

import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile, regnalturnover                          # noqa: E402
from etl.tests.test_the_iowa_head_read_on_its_pdf import (       # noqa: E402
    OTHER, VOL, _db, _moves, _named, _open, _page, _seen, _text)


def _rows(tmp_path, day="Feb. 13.", page=2, year="1260",
          status="confirmed", pdf="p0002.pdf", slug="row", code=VOL,
          again=None):
    path = str(tmp_path / "rows.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "volume_code", "page", "pdf", "slug", "day", "line_y",
            "year_marks", "year", "status", "decided_by", "note"])
        w.writeheader()
        for d in [day] + ([again] if again else []):
            w.writerow(dict(volume_code=code, page=page, pdf=pdf, slug=slug,
                            day=d, line_y="600.0",
                            year_marks=f"{year}.@200.0", year=year,
                            status=status, decided_by="test", note=""))
    return path


def _iowa(db, text, seen, rows=None, marks=None, days=None):
    return regnalturnover.iowa_proposals(
        _open(db), None, lambda code: text if code == VOL else None,
        seen=regnalturnover.read_iowa_heads(seen), held=frozenset(),
        rows_seen=regnalturnover.read_iowa_rows(rows) if rows else {},
        days=(regnalturnover.read_iowa_row_days(rows) if rows and days is None
              else days or {}),
        marks=marks or {})


# -- the anniversary the other way ------------------------------------------

def _anniv(tmp_path, date="1264-10-28", raw="Oct. 28.", page_year="1265"):
    db = _db(tmp_path, date=date, year=int(date[:4]), regnal=49, raw=raw)
    text = _text(_page("48 HENRY III.", "1264.", day=raw, body=OTHER),
                 _page("49 HENRY III.", f"{page_year}.", day=raw))
    return db, text, _seen(tmp_path, head="49", reads=49, years=page_year)


def _read28(tmp_path, day="Oct. 28."):
    """The day beside the act's line, read on the scan."""
    return _rows(tmp_path, day=day, year="1265")


def test_the_first_day_of_the_next_year_takes_the_number_after(tmp_path):
    """p.472: `Oct. 28.` under `1265.` beneath `49 HENRY III.`; 49 gives
    1264, 50 gives 1265."""
    db, text, seen = _anniv(tmp_path)
    cells, _ = _iowa(db, text, seen, rows=_read28(tmp_path))
    assert _moves(cells) == {("entry_date", "1264-10-28", "1265-10-28"),
                             ("year", "1264", "1265"),
                             ("regnal_year", "49", "50")}


def test_the_number_after_needs_its_day_read_on_the_scan(tmp_path):
    """A printed `Oct. 23.` read `Oct. 28.` would cross the anniversary: the
    number after the head is taken only for a day read beside the act."""
    db, text, seen = _anniv(tmp_path)
    cells, left = _iowa(db, text, seen)
    assert cells == [] and _named(left, "has not been read on the scan")
    cells, left = _iowa(db, text, seen, rows=_read28(tmp_path, "Oct. 23."))
    assert cells == [] and _named(left, "has not been read on the scan")


def test_the_day_before_the_anniversary_is_not_offered_the_number_after(
        tmp_path):
    """`Oct. 27.` under 49 is 1265 by 49 and 1264 by 48: a page printing
    1266 meets neither, and 50 (which would give 1266) is not offered."""
    db, text, seen = _anniv(tmp_path, date="1265-10-27", raw="Oct. 27.",
                            page_year="1266")
    cells, left = _iowa(db, text, seen)
    assert cells == [] and _named(left, "no number the head prints")


def test_a_day_after_the_accession_month_is_not_offered_the_number_after(
        tmp_path):
    """`Nov. 29.` under 49 is 1264; 50 would give 1265, but the window is
    the accession month only, as the number before's is."""
    db, text, seen = _anniv(tmp_path, date="1264-11-29", raw="Nov. 29.")
    cells, left = _iowa(db, text, seen)
    assert cells == [] and _named(left, "no number the head prints")


def test_the_head_numbers_offered_around_the_anniversary():
    hn = regnalturnover._head_numbers
    assert hn("49", "hen3", 11, 29) == [49]
    assert hn("49", "hen3", 10, 28) == [49, 50]
    assert hn("49", "hen3", 10, 31) == [49, 50]
    assert hn("49", "hen3", 10, 27) == [48, 49]
    assert hn("49", "hen3", 11, 2) == [49]
    assert hn("14", "edw3", 1, 25) == [14, 15]
    assert hn("14", "edw3", 1, 23) == [13, 14]
    assert hn("12-14", "edw3", 1, 25) == [12, 13, 14]


def test_a_row_its_page_dates_by_its_own_number_is_left(tmp_path):
    """`Oct. 28.` under `1264.` beneath 49: the row already carries 1264."""
    db, text, seen = _anniv(tmp_path, page_year="1264")
    cells, left = _iowa(db, text, seen)
    assert cells == [] and _named(left, "already carries")


# -- placed by a reading of its own line -------------------------------------

TWICE = _text(_page("44 HENRY III.", "1260."), _page("44 HENRY III.", "1260."))


def test_an_opening_on_two_pages_is_placed_by_its_reading(tmp_path):
    """The Ingham mandates: the same opening beside its own day on two pages,
    so the text places it on neither; the reading of page 2 places it."""
    db = _db(tmp_path)
    cells, left = _iowa(db, TWICE, _seen(tmp_path), rows=_rows(tmp_path))
    assert _moves(cells) == {("entry_date", "1230-02-13", "1260-02-13"),
                             ("year", "1230", "1260"),
                             ("regnal_year", "14", "44")}


def test_without_a_reading_the_opening_on_two_pages_is_refused(tmp_path):
    cells, left = _iowa(_db(tmp_path), TWICE, _seen(tmp_path))
    assert cells == [] and _named(left, "carries no date of its own")


def test_a_reading_given_without_its_days_places_nothing(tmp_path,
                                                         monkeypatch):
    """`rows_seen` passed alone (as the older tests pass it) reads no day,
    not even the tracked file's, so it places nothing by a reading."""
    db = _db(tmp_path)
    monkeypatch.setattr(regnalturnover, "IOWA_ROWS_SEEN", _rows(tmp_path))
    cells, left = regnalturnover.iowa_proposals(
        _open(db), None, lambda code: TWICE if code == VOL else None,
        seen=regnalturnover.read_iowa_heads(_seen(tmp_path)),
        held=frozenset(), marks={},
        rows_seen=regnalturnover.read_iowa_rows(_rows(tmp_path)))
    assert cells == [] and _named(left, "carries no date of its own")


def test_a_reading_of_another_day_is_another_acts(tmp_path):
    db = _db(tmp_path)
    cells, left = _iowa(db, TWICE, _seen(tmp_path),
                        rows=_rows(tmp_path, day="Feb. 14."))
    assert cells == [] and _named(left, "carries no date of its own")


def test_a_day_read_two_ways_places_nothing(tmp_path):
    db = _db(tmp_path)
    rows = _rows(tmp_path, again="Feb. 14.")
    assert regnalturnover.read_iowa_row_days(rows) == {}
    cells, _ = _iowa(db, TWICE, _seen(tmp_path), rows=rows)
    assert cells == []


def test_a_reading_on_a_page_not_read_on_its_pdf_places_nothing(tmp_path):
    db = _db(tmp_path)
    cells, left = _iowa(db, TWICE, _seen(tmp_path, status="rejected"),
                        rows=_rows(tmp_path))
    assert cells == [] and _named(left, "carries no date of its own")


def test_a_reading_at_a_year_its_page_does_not_print_places_nothing(tmp_path):
    db = _db(tmp_path)
    cells, left = _iowa(db, TWICE, _seen(tmp_path),
                        rows=_rows(tmp_path, year="1261"))
    assert cells == [] and _named(left, "carries no date of its own")


def test_a_refused_reading_places_nothing(tmp_path):
    """`h3v5-00919`: no day beside its line, recorded `rejected`."""
    db = _db(tmp_path)
    cells, left = _iowa(db, TWICE, _seen(tmp_path),
                        rows=_rows(tmp_path, status="rejected"),
                        days={"row": (2, 13)})
    assert cells == [] and _named(left, "carries no date of its own")


def test_a_reading_of_another_volume_places_nothing(tmp_path):
    db = _db(tmp_path)
    cells, left = _iowa(db, TWICE, _seen(tmp_path),
                        rows=_rows(tmp_path, code="patent/ia_iowa_e3v4"))
    assert cells == [] and _named(left, "carries no date of its own")


# -- the by-name mark ---------------------------------------------------------

def _mark(why):
    return {"row": {"table": "entries", "slug": "row", "column":
                    "date_confidence", "old": "inferred", "new": "uncertain",
                    "why": why}}


def test_the_mark_against_the_date_moved_is_lifted(tmp_path):
    db, text, seen = _anniv(tmp_path)
    cells, _ = _iowa(db, text, seen, rows=_read28(tmp_path), marks=_mark(
        "out of sequence: 1264-10-28 between 1265-10-26 and 1265-10-26;"
        " read on its page PDF 2026-11-21 (the range rows)"))
    lift = [c for c in cells if c["column"] == "date_confidence"]
    assert [(c["old"], c["new"]) for c in lift] == [("uncertain", "inferred")]
    assert lift[0]["proposed_by"] == regnalturnover.IOWA_PROPOSER
    assert "the mark is lifted" in lift[0]["why"]


def test_a_mark_against_another_date_stands(tmp_path):
    db, text, seen = _anniv(tmp_path)
    cells, _ = _iowa(db, text, seen, rows=_read28(tmp_path), marks=_mark(
        "out of sequence: 1264-10-29 between 1265-10-26 and 1265-10-26"))
    assert all(c["column"] != "date_confidence" for c in cells)


def test_a_mark_whose_scan_refutes_the_day_stands(tmp_path):
    db, text, seen = _anniv(tmp_path)
    cells, _ = _iowa(db, text, seen, rows=_read28(tmp_path), marks=_mark(
        "out of sequence: 1264-10-28 between x and y; read on its scan:"
        " the page prints another day"))
    assert all(c["column"] != "date_confidence" for c in cells)


def test_the_lift_is_written_and_put_back_with_the_date(tmp_path):
    db, text, seen = _anniv(tmp_path)
    db_open = _open(db)
    db_open.execute("UPDATE entries SET date_confidence = 'uncertain'")
    db_open.commit()
    path = str(tmp_path / "ledger.csv")
    cells, _ = _iowa(db, text, seen, rows=_read28(tmp_path), marks=_mark(
        "out of sequence: 1264-10-28 between a and b"))
    regnalturnover.apply_iowa(_open(db), cells, path)
    got = _open(db).execute("SELECT entry_date, date_confidence FROM"
                            " entries").fetchone()
    assert tuple(got) == ("1265-10-28", "inferred")
    assert regnalturnover.revert_iowa(_open(db), path)[0] == 4
    got = _open(db).execute("SELECT entry_date, date_confidence FROM"
                            " entries").fetchone()
    assert tuple(got) == ("1264-10-28", "uncertain")


def test_the_iowa_ledger_is_a_later_ledger():
    """It lifts `etl.sequence --only`'s marks and writes over
    `etl.julianleap`'s `h3v3-01616`, so both gates must read its write as
    a later pass's, not as their own undone."""
    assert regnalturnover.IOWA_LEDGER in refile.LATER_LEDGERS


def test_the_tracked_readings_of_the_leftovers():
    seen = regnalturnover.read_iowa_heads()
    days = regnalturnover.read_iowa_row_days()
    p = "patent-ia_iowa_"
    assert days[p + "e3v4-02600"] == days[p + "e3v4-02604"] == (4, 27)
    assert days[p + "e3v4-02682"] == (9, 7)
    assert days[p + "h3v5-00952"] == (2, 4)
    assert days[p + "h3v5-02132"] == (10, 28)
    assert days[p + "h3v5-00887"] == (10, 30)
    assert p + "h3v5-00919" not in days
    assert seen[("patent/ia_iowa_h3v5", 471)][1:] == ("49", 49, (1265,))
    assert seen[("patent/ia_iowa_h3v5", 187)][1:] == ("45", 45, (1261,))
