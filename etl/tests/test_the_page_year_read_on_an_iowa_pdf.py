"""The year an Iowa page prints where its text holds none, read on its PDF.

The dating by the Iowa text (`etl.regnalmisread --only iowa`, 2026-11-19)
left 171 undated rows on 37 pages whose text layer holds no margin year: it
reads `1356.` as `1856.`, `1360.` as `I860.`, `1247.` as `1047`, or keeps the
year off a line's start. Each page's head was read on a 300 dpi crop of its
page PDF, and its whole margin column at 80 dpi, into
`data/aalt/iowa_page_years_seen.csv`, as `page_years_seen.csv` holds the
Tesseract leaves. `--only iowaseen` dates by that reading.

These are the properties that make the dating safe:

  * it is the Iowa dating exactly, the same page reader, with only the second
    witness read off the PDF, and only where the text holds no year;
  * a page not read, refused (two years), or read as another year than the
    run gives dates nothing, and a reading is keyed by volume AND page;
  * a page whose text reads a year is `--only iowa`'s, so no row is the
    business of two datings;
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

# A page whose text holds no year at a line's start: the margin read as junk.
NO_YEAR = _page("I8S1.")
FIELDS = ["volume_code", "page", "pdf", "pdf_text_overlap", "read_as",
          "printed", "status", "decided_by", "note"]


def _seen(tmp_path, *rows, pdf=True) -> str:
    path = tmp_path / "iowa_seen.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for volume_code, page, printed, status in rows:
            w.writerow([volume_code, page, f"p{page:04d}.pdf" if pdf else "",
                        "1.00", "", printed, status, "test", ""])
    return str(path)


def _dating(db, text, seen):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return (regnalmisread.iowa_seen_proposals(
        conn, got, lambda code: text if code == VOL else None, seen), got)


def _left(got, words):
    return any("held" in slugs and words in why
               for why, slugs in got["iowa_seen_left"].items())


def test_a_page_read_on_its_pdf_as_its_runs_year_dates_the_row(tmp_path):
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, _ = _dating(db, _text(_page("1250.", OTHER), NO_YEAR), seen)
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert int(p["page_year"]) == 1251
    assert p["page_number"] == 2
    assert "page 2 of the Iowa volume prints 1251." in p["note"]


@pytest.mark.parametrize("rows, words", [
    ((), "has not been read on its page PDF"),
    (((VOL, 1, "1251", "proposed"),), "has not been read on its page PDF"),
    (((VOL, 1, "1251 1252", "rejected"),), "refused there"),
    (((VOL, 1, "1251 1252", "confirmed"),), "refused there"),
    (((VOL, 1, "1252", "confirmed"),), "another year"),
    (((VOL, 1, "1351", "confirmed"),), "another year"),
    # a reading is keyed by volume AND page
    (((VOL, 2, "1251", "confirmed"),), "has not been read on its page PDF"),
    ((("patent/ia_iowa_h3v8", 1, "1251", "confirmed"),),
     "has not been read on its page PDF"),
])
def test_a_page_not_read_as_its_runs_one_year_dates_nothing(tmp_path, rows,
                                                            words):
    db = _iowa_corpus(tmp_path)
    props, got = _dating(db, _text(NO_YEAR), _seen(tmp_path, *rows))
    assert props == []
    assert _left(got, words), got["iowa_seen_left"]


def test_a_reading_that_names_no_pdf_is_unread(tmp_path):
    """The text's page N is not always PDF N (CPR 1422-29's is N+1), so a
    reading must say which PDF it read; one that does not dates nothing."""
    db = _iowa_corpus(tmp_path)
    props, got = _dating(db, _text(NO_YEAR),
                         _seen(tmp_path, (VOL, 1, "1251", "confirmed"),
                               pdf=False))
    assert props == []
    assert _left(got, "has not been read on its page PDF")


def test_a_page_whose_text_reads_a_year_is_the_iowa_datings(tmp_path):
    """Even with a reading on the PDF, a page whose text holds a year is
    judged by `--only iowa`, so no row is the business of two datings."""
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 1, "1251", "confirmed"))
    props, got = _dating(db, _text(_page("1251.")), seen)
    assert props == []
    assert _left(got, "--only iowa")


def test_the_page_readers_other_refusals_stand(tmp_path):
    """An opening on two pages is refused before any reading is asked."""
    db = _iowa_corpus(tmp_path)
    seen = _seen(tmp_path, (VOL, 1, "1251", "confirmed"),
                 (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, _text(NO_YEAR, NO_YEAR), seen)
    assert props == []
    assert _left(got, "more than one page")


def test_more_than_the_class_is_an_error_not_a_shorter_list(tmp_path,
                                                             monkeypatch):
    db = _iowa_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_SEEN", 0)
    with pytest.raises(regnalmisread.TooManyIowaSeenToDate):
        _dating(db, _text(NO_YEAR),
                _seen(tmp_path, (VOL, 1, "1251", "confirmed")))


def _apply(db, path, seen):
    props, _ = _dating(db, _text(NO_YEAR), seen)
    regnalmisread.write_ledger(props, path, ledger=regnalmisread.IOWA_SEEN)
    return regnalmisread.apply_correction(
        _open(db),
        regnalmisread.read_ledger(path, ledger=regnalmisread.IOWA_SEEN),
        path, ledger=regnalmisread.IOWA_SEEN)


def test_four_columns_move_and_the_revert_returns_the_bytes(tmp_path):
    db = _iowa_corpus(tmp_path)
    path = _ledger(tmp_path)
    seen = _seen(tmp_path, (VOL, 1, "1251", "confirmed"))
    before = _state(_open(db))
    assert _apply(db, path, seen) == 1
    after = _state(_open(db))
    assert after["held"] == ("held", "1251-01-28", 1251, 1, 35, "inferred",
                             None, None, "Jan. 28", TEXT)
    assert {k: v for k, v in after.items() if k != "held"} == {
        k: v for k, v in before.items() if k != "held"}
    props, _ = _dating(db, _text(NO_YEAR), seen)
    assert props == []                       # a second run finds nothing
    assert regnalmisread.revert(
        _open(db),
        regnalmisread.read_ledger(path, ledger=regnalmisread.IOWA_SEEN),
        path, ledger=regnalmisread.IOWA_SEEN) == 1
    assert _state(_open(db)) == before


def test_the_command_dates_by_the_reading_and_reverts_alone(tmp_path,
                                                           monkeypatch,
                                                           capsys):
    """`--only iowaseen` writes its own ledger, needs the texts, and its
    revert leaves the Iowa text dating's ledger alone."""
    db = _iowa_corpus(tmp_path)
    ledger = tmp_path / "iowaseen.csv"
    iowa_ledger = tmp_path / "iowa.csv"
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN",
                        dataclasses.replace(regnalmisread.IOWA_SEEN,
                                            path=str(ledger)))
    monkeypatch.setattr(regnalmisread, "IOWA",
                        dataclasses.replace(regnalmisread.IOWA,
                                            path=str(iowa_ledger)))
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN_PAGES",
                        _seen(tmp_path, (VOL, 1, "1251", "confirmed")))
    texts = tmp_path / "texts"
    texts.mkdir()
    assert regnalmisread.main([db, "--only", "iowaseen", "--texts",
                               str(texts), "--apply"]) == 2
    assert not ledger.exists()
    assert "nothing written" in capsys.readouterr().err
    (texts / "iowa_h3v9.txt").write_text(_text(NO_YEAR), encoding="utf-8")
    assert regnalmisread.main([db, "--only", "iowaseen", "--texts",
                               str(texts), "--apply"]) == 0
    assert _state(_open(db))["held"][1] == "1251-01-28"
    assert not iowa_ledger.exists()
    assert regnalmisread.main([db, "--revert", "--only", "iowaseen"]) == 0
    assert _state(_open(db))["held"][1] is None


def test_the_tracked_page_readings_say_what_they_read():
    """Every page of the tracked reading is an Iowa page, read once; a
    confirmed page prints one year, a rejected one two."""
    rows = list(csv.DictReader(open(regnalmisread.IOWA_SEEN_PAGES,
                                    encoding="utf-8")))
    assert rows, "the tracked reading is missing or empty"
    keys = [(r["volume_code"], int(r["page"])) for r in rows]
    assert len(keys) == len(set(keys))
    for r in rows:
        assert r["volume_code"].startswith(regnalmisread.IOWA_PREFIX), r
        years = r["printed"].split()
        assert all(y.isdigit() and len(y) == 4 for y in years), r
        assert len(years) == (1 if r["status"] == "confirmed" else 2), r
        assert r["status"] in ("confirmed", "rejected"), r
        assert r["decided_by"] and r["note"], r
        # the PDF read is the text's page: its own text layer shares most of
        # the page's words (0.95 and over on 2026-11-19; a neighbour 0.29)
        assert r["pdf"].startswith("p") and r["pdf"].endswith(".pdf"), r
        assert float(r["pdf_text_overlap"]) >= 0.9, r


def test_the_tracked_ledger_states_its_own_witness():
    """Every row of the tracked dating names a page the reading confirms as
    printing the year it writes."""
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_SEEN)
    assert rows, "the tracked ledger is missing or empty"
    seen = regnalmisread.read_iowa_page_years()
    for r in rows:
        status, printed = seen[(r["volume_code"], int(r["page_number"]))]
        assert status == "confirmed", r
        assert int(printed) == int(r["page_year"]) == int(r["new_year"]), r
        assert r["new_entry_date"][:4] == r["page_year"], r
