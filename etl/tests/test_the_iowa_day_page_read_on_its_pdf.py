"""An Iowa row placed by its own day on a page whose text holds no year.

`--only iowaday` (2026-11-20) places an undated Iowa row whose opening stands
on more than one page on the ONE page where the line its opening begins on
opens with its own margin day, and dates it where that page's text prints one
year, its run's. Of the rows it placed, 12 sit on a page whose text holds no
margin year at all (`1856.` for `1356.`, or the year off a line's start), and
all 12 pages had been read on their PDFs on 2026-11-19 for `--only iowaseen`
(`data/aalt/iowa_page_years_seen.csv`). `--only iowadayseen` asks that reading
of them: 11 dated, and `e3v10-02188` refused, its page printing two years.

These are the properties that make the dating safe:

  * it is the two datings exactly, `iowaday`'s placement and `iowaseen`'s
    reading, asked only where the placed page's text holds no year;
  * a page not read, refused, read as junk or as another year than the run
    gives dates nothing, and a reading is keyed by volume AND page;
  * a placed page whose text reads a year is `iowaday`'s and a row on one
    page `iowa`'s or `iowaseen`'s, so no row is the business of two datings;
  * the hold still holds, and a reading that names no PDF is unread;
  * four columns move and nothing else, apply and revert return the corpus
    to its bytes, a second run finds nothing, and the class has a ceiling.
"""
from __future__ import annotations

import csv
import dataclasses
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    _ledger, _open)
from etl.tests.test_the_page_year_an_iowa_page_prints import (  # noqa: E402
    OTHER, TEXT, VOL, _iowa_corpus, _page, _state, _text)
from etl.tests.test_the_iowa_row_placed_by_its_own_day import (  # noqa: E402
    _beside, _held)
from etl.tests.test_the_page_year_read_on_an_iowa_pdf import (  # noqa: E402
    FIELDS, NO_YEAR, _seen)

# The held row's opening stands on both pages; only page 2's act line opens
# with its own `Jan. 28.`, and page 2's text holds no year at a line's start.
ELSEWHERE = _beside("1250.", "  Feb.  3.   ")
NO_HOLD = "/nonexistent/iowa_day_held.csv"


def _dating(db, text, seen, held=None):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return (regnalmisread.iowa_day_seen_proposals(
        conn, got, lambda code: text if code == VOL else None, seen,
        held_path=held or NO_HOLD), got)


def _left(got, words):
    return any("held" in slugs and words in why
               for why, slugs in got["iowa_day_seen_left"].items())


def _two_pages():
    return _text(ELSEWHERE, NO_YEAR)


def test_the_placed_page_read_on_its_pdf_as_its_runs_year_dates_it(tmp_path):
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, _ = _dating(db, _two_pages(), seen)
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251
    assert p["page_number"] == 2
    assert "only on page 2 of the text does the line it begins on" in p["note"]
    assert "read on its page PDF" in p["note"]


def test_no_row_is_the_business_of_two_datings(tmp_path):
    """On the page pair that dates it here, `--only iowaday` refuses it for
    want of a year and `--only iowaseen` for an opening on two pages."""
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    text = _two_pages()
    conn = _open(db)
    got = regnalmisread.survey(conn)
    by_text = lambda code: text if code == VOL else None      # noqa: E731
    assert regnalmisread.iowa_day_proposals(conn, got, by_text,
                                            held_path=NO_HOLD) == []
    assert any("held" in slugs and "no year" in why
               for why, slugs in got["iowa_day_left"].items())
    assert regnalmisread.iowa_seen_proposals(conn, got, by_text, seen) == []
    assert any("held" in slugs and "more than one page" in why
               for why, slugs in got["iowa_seen_left"].items())
    assert [p["slug"] for p in regnalmisread.iowa_day_seen_proposals(
        conn, got, by_text, seen, held_path=NO_HOLD)] == ["held"]


@pytest.mark.parametrize("rows, words", [
    ((), "has not been read"),
    (((VOL, 2, "1252", "confirmed"),), "another year"),
    (((VOL, 2, "1251", "rejected"),), "more than one year"),
    # a reading nobody has confirmed is no reading
    (((VOL, 2, "1251", "proposed"),), "has not been read"),
    (((VOL, 2, "125?", "confirmed"),), "more than one year"),
    # read, but for another page or another volume
    (((VOL, 1, "1251", "confirmed"),), "has not been read"),
    ((("patent/ia_iowa_h3v8", 2, "1251", "confirmed"),), "has not been read"),
])
def test_a_page_not_read_as_its_runs_one_year_dates_nothing(tmp_path, rows,
                                                            words):
    db = _iowa_corpus(tmp_path)
    props, got = _dating(db, _two_pages(), _seen(tmp_path, *rows))
    assert props == []
    assert _left(got, words), got["iowa_day_seen_left"]


def test_a_reading_that_names_no_pdf_is_unread(tmp_path):
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"), pdf=False)
    props, got = _dating(db, _two_pages(), seen)
    assert props == []
    assert _left(got, "has not been read")


@pytest.mark.parametrize("extra, words", [
    # the placed page's TEXT prints two margin years
    ("   1250.           Membrane 4.\n", "more than one year"),
    # or a year-like token near the one it prints
    ("              to hold from 1260 for life.\n", "year-like token"),
])
def test_only_a_page_whose_text_holds_no_year_is_asked(tmp_path, extra,
                                                       words):
    """The PDF reading answers for a page whose text reads NO year, and for
    no other refusal of the page: a confirmed reading of the run's year does
    not overrule a text that prints two years, or a near year-like token."""
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, _text(ELSEWHERE, _page("1251.", extra=extra)),
                         seen)
    assert props == []
    assert _left(got, words), got["iowa_day_seen_left"]


def test_a_reading_is_keyed_by_the_texts_page_not_the_pdfs_number(tmp_path):
    """In CPR 1422-29 the text's page N is PDF p(N+1). Here the reading of
    text page 2 names p0003.pdf and a reading of text page 3 names
    p0002.pdf: asked by the PDF's number, the row would take page 3's
    year."""
    db = _iowa_corpus(tmp_path)
    path = tmp_path / "shifted.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerow([VOL, 2, "p0003.pdf", "1.00", "", "1251", "confirmed",
                    "test", ""])
        w.writerow([VOL, 3, "p0002.pdf", "1.00", "", "1252", "confirmed",
                    "test", ""])
    props, _ = _dating(db, _two_pages(), str(path))
    assert [(p["slug"], int(p["page_year"])) for p in props] == [
        ("held", 1251)]


def test_a_placed_page_whose_text_reads_a_year_is_iowadays(tmp_path):
    """Its text prints `1251.`: `--only iowaday` dates it, not this dating,
    whatever the PDF reading says."""
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, _text(ELSEWHERE, _page("1251.")), seen)
    assert props == []
    assert _left(got, "(--only iowaday) judges it")


def test_a_row_on_one_page_is_the_other_iowa_datings(tmp_path):
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 1, "1251", "confirmed"))
    props, got = _dating(db, _text(NO_YEAR, _page("1251.", OTHER)), seen)
    assert props == []
    assert _left(got, "--only iowa or iowaseen")


def test_a_day_on_no_one_act_line_places_nothing(tmp_path):
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 1, "1251", "confirmed"),
                 (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, _text(NO_YEAR, NO_YEAR), seen)
    assert props == []
    assert _left(got, "on more than one of the pages its opening stands on")


@pytest.mark.parametrize("status, holds", [
    ("confirmed", True), ("proposed", True),
    ("rejected", False), ("withdrawn", False)])
def test_the_hold_still_holds(tmp_path, status, holds):
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, _two_pages(), seen,
                         held=_held(tmp_path, ("held", status)))
    assert bool(props) is not holds
    assert _left(got, "iowa_day_held.csv") is holds


def test_more_than_the_class_is_an_error_not_a_shorter_list(tmp_path,
                                                             monkeypatch):
    db = _iowa_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_DAY_SEEN", 0)
    with pytest.raises(regnalmisread.TooManyIowaDaySeenToDate):
        _dating(db, _two_pages(),
                _seen(tmp_path, (VOL, 2, "1251", "confirmed")))


def test_reaching_the_ceiling_is_no_error(tmp_path, monkeypatch):
    """The ceiling is the class: as many proposals as the class holds is
    allowed, one more is the error above."""
    db = _iowa_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_DAY_SEEN", 1)
    props, _ = _dating(db, _two_pages(),
                       _seen(tmp_path, (VOL, 2, "1251", "confirmed")))
    assert len(props) == 1


def test_the_gate_asks_this_datings_own_ledger(tmp_path, monkeypatch):
    """`etl.verify`'s gate reads this dating's ledger, not `iowaday`'s, and
    fails when a dated row has lost its date."""
    from etl import verify
    from etl.db import connect
    db = _iowa_corpus(tmp_path)
    path = str(tmp_path / "iowadayseen.csv")
    spec = dataclasses.replace(regnalmisread.IOWA_DAY_SEEN, path=path)
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_SEEN", spec)
    monkeypatch.setattr(regnalmisread, "IOWA_DAY", dataclasses.replace(
        regnalmisread.IOWA_DAY, path=str(tmp_path / "no_iowaday.csv")))
    props, _ = _dating(db, _two_pages(),
                       _seen(tmp_path, (VOL, 2, "1251", "confirmed")))
    regnalmisread.write_ledger(props, path, ledger=spec)
    assert regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(path, ledger=spec), path,
        ledger=spec) == 1

    def gate():
        ck = verify.Checks()
        verify.check_no_iowa_day_placed_seen_dating_has_come_undone(
            connect(db), ck)
        (status, _name, detail), = ck.results
        return status, detail

    status, detail = gate()
    assert status == verify.PASS and "all 1 of the 1" in detail, detail
    conn = _open(db)
    conn.execute("update entries set entry_date = NULL where slug = 'held'")
    conn.commit()
    status, detail = gate()
    assert status == verify.FAIL and "held" in detail, detail


def test_four_columns_move_and_the_revert_returns_the_bytes(tmp_path):
    db = _iowa_corpus(tmp_path)
    path = _ledger(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    before = _state(_open(db))
    props, _ = _dating(db, _two_pages(), seen)
    spec = regnalmisread.IOWA_DAY_SEEN
    regnalmisread.write_ledger(props, path, ledger=spec)
    assert regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(path, ledger=spec), path,
        ledger=spec) == 1
    after = _state(_open(db))
    assert after["held"] == ("held", "1251-01-28", 1251, 1, 35, "inferred",
                             None, None, "Jan. 28", TEXT)
    assert {k: v for k, v in after.items() if k != "held"} == {
        k: v for k, v in before.items() if k != "held"}
    props, _ = _dating(db, _two_pages(), seen)
    assert props == []                       # a second run finds nothing
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(path, ledger=spec), path,
        ledger=spec) == 1
    assert _state(_open(db)) == before


def test_the_command_dates_by_the_pdf_and_reverts_alone(tmp_path,
                                                       monkeypatch, capsys):
    """`--only iowadayseen` writes its own ledger, needs the texts, reads the
    PDF reading, and its revert leaves the other Iowa datings' ledgers
    alone."""
    db = _iowa_corpus(tmp_path)
    ledger = tmp_path / "iowadayseen.csv"
    # Not `iowa_seen.csv`: that is the name `_seen` gives the PDF reading.
    others = {name: tmp_path / f"ledger_{name.lower()}.csv"
              for name in ("IOWA", "IOWA_SEEN", "IOWA_DAY")}
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_SEEN",
                        dataclasses.replace(regnalmisread.IOWA_DAY_SEEN,
                                            path=str(ledger)))
    for name, path in others.items():
        monkeypatch.setattr(regnalmisread, name,
                            dataclasses.replace(getattr(regnalmisread, name),
                                                path=str(path)))
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN_PAGES",
                        _seen(tmp_path, (VOL, 2, "1251", "confirmed")))
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_HELD", NO_HOLD)
    texts = tmp_path / "texts"
    texts.mkdir()
    assert regnalmisread.main([db, "--only", "iowadayseen", "--texts",
                               str(texts), "--apply"]) == 2
    assert not ledger.exists()
    assert "nothing written" in capsys.readouterr().err
    (texts / "iowa_h3v9.txt").write_text(_two_pages(), encoding="utf-8")
    assert regnalmisread.main([db, "--only", "iowadayseen", "--texts",
                               str(texts), "--apply"]) == 0
    assert _state(_open(db))["held"][1] == "1251-01-28"
    assert not any(path.exists() for path in others.values())
    assert regnalmisread.main([db, "--revert", "--only", "iowadayseen"]) == 0
    assert _state(_open(db))["held"][1] is None


def test_the_tracked_ledger_rests_on_a_page_read_on_its_pdf():
    """Every row the tracked ledger has dated names a page the PDF reading
    holds `confirmed`, printing the one year the row was given: the file
    says what it rests on, and the reading answers for it."""
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_DAY_SEEN)
    assert rows, "the tracked ledger is missing or empty"
    seen = regnalmisread.read_iowa_page_years()
    dated = [r for r in rows if r["status"] in ("proposed", "acted")]
    assert dated, "the tracked ledger dates no row"
    for r in dated:
        assert r["volume_code"].startswith(regnalmisread.IOWA_PREFIX), r
        status, printed = seen[(r["volume_code"], int(r["page_number"]))]
        assert status == "confirmed", r
        assert printed == r["page_year"] == r["new_year"], r
        assert r["new_entry_date"][:4] == r["page_year"], r
    assert len(dated) <= regnalmisread.MAX_IOWA_DAY_SEEN
