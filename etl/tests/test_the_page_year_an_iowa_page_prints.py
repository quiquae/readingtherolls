"""The year an Iowa volume's page prints, meeting its run.

The undated repair (`etl.regnalmisread --only undated`) settles 595 undated
rows of the Iowa volumes on the served corpus of 2026-11-19 and refuses every
one, because its page witness reads the Tesseract cache and no Iowa volume is
in it. Their pages are on this machine as text: `pdftotext` of each printed
page, the text `etl.aalt.reader` read them from. The heads of 68 rows of CPR
1334-38 read `0 EDWARD III.` between heads read `9`, and page 83 prints
`9 EDWARD III.` on its scan and `1335.` in its margin.

These are the properties that make the dating safe:

  * it is the undated repair's rule, two printed witnesses EQUAL, with the
    page found in the Iowa text by the entry's own opening letters;
  * a page printing another year, two years, no year, or a year-like token
    near its margin's year dates nothing, and neither does an entry whose
    opening stands on two pages or a volume with no text here;
  * only the Iowa volumes are asked, so no row is the business of two
    datings;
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

VOL = "patent/ia_iowa_h3v9"
TEXT = "Grant for life to Alan Burnel of the custody of the king's forest."
OTHER = "Licence for the abbot of Bury to enclose his wood of Elmswell."


def _iowa_corpus(tmp_path, volume_code=VOL):
    """A run of 35 Henry III, dated, and one undated row under a head read 85.

    35 and 85 are one character apart, so `_held_back` settles the row on 35,
    which gives its 28 January the year 1251."""
    rows = [(f"n{i}", HEN3, "1251-01-09", 1251, 1, 35, "inferred")
            for i in range(6)]
    rows.append(("held", HEN3, None, None, 1, 85, "uncertain"))
    return _corpus(tmp_path, rows, volume_code=volume_code,
                   extra={"held": {"raw_date_text": "Jan. 28",
                                   "entry_text": TEXT}})


def _page(margin: str, body: str = TEXT, extra: str = "") -> str:
    return ("                     35 HENRY III.                          49\n"
            f"\n   {margin}           Membrane 3.\n"
            f"  Jan. 28.   {body[:30]}\n"
            f"              {body[30:]}\n{extra}")


def _text(*pages: str) -> str:
    return "\f\f".join(pages)


def _iowa(db, text):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return (regnalmisread.iowa_proposals(
        conn, got, lambda code: text if code == VOL else None), got)


def _left(got, words):
    return any("held" in slugs and words in why
               for why, slugs in got["iowa_left"].items())


def test_a_page_printing_its_runs_year_dates_the_row(tmp_path):
    db = _iowa_corpus(tmp_path)
    props, _ = _iowa(db, _text(_page("1250.", OTHER), _page("1251.")))
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    # 35 Henry III ran 28 October 1250 to 27 October 1251, so its 28 January
    # is 1251, and page 2 of the text prints `1251.` in its margin.
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251
    assert p["page_number"] == 2
    assert "page 2 of the Iowa text prints 1251." in p["note"]


def test_a_year_alone_on_its_line_is_the_margins_too(tmp_path):
    db = _iowa_corpus(tmp_path)
    page = _page("1251.").replace("1251.           Membrane 3.", "1251.")
    props, _ = _iowa(db, _text(page))
    assert [p["slug"] for p in props] == ["held"]


@pytest.mark.parametrize("margin, words", [
    ("1252.", "another year"),
    ("1351.", "another year"),     # the hundreds digit: no rule here reads it
    ("Membrane", "no year"),
])
def test_a_page_not_printing_its_runs_year_is_left(tmp_path, margin, words):
    db = _iowa_corpus(tmp_path)
    props, got = _iowa(db, _text(_page(margin)))
    assert props == []
    assert _left(got, words), got["iowa_left"]


def test_a_page_printing_two_years_is_left(tmp_path):
    db = _iowa_corpus(tmp_path)
    page = _page("1251.", extra="  1252.  Feb. 2.  The like to the abbot.\n")
    props, got = _iowa(db, _text(page))
    assert props == []
    assert _left(got, "more than one year")


def test_a_year_like_token_near_the_margins_year_refuses_the_page(tmp_path):
    """A second margin year the pattern did not read as one: `1252` in a body
    line it shares with an act. A recited grant of 1104 is far, and passes."""
    db = _iowa_corpus(tmp_path)
    near = _page("1251.", extra="   Jan. 30. Grant made in 1252 to Ralph.\n")
    props, got = _iowa(db, _text(near))
    assert props == []
    assert _left(got, "near the year its margin prints")
    far = _page("1251.", extra="   confirming a charter of 1104.\n")
    props, _ = _iowa(db, _text(far))
    assert [p["slug"] for p in props] == ["held"]


def test_an_opening_on_two_pages_is_left(tmp_path):
    db = _iowa_corpus(tmp_path)
    props, got = _iowa(db, _text(_page("1251."), _page("1251.")))
    assert props == []
    assert _left(got, "more than one page")


def test_an_opening_on_no_page_is_left(tmp_path):
    db = _iowa_corpus(tmp_path)
    props, got = _iowa(db, _text(_page("1251.", OTHER)))
    assert props == []
    assert _left(got, "more than one page")


def test_a_reading_that_opens_with_a_margin_date_is_left(tmp_path):
    """`patent-ia_iowa_e3v3-00685`: page 88 prints `Feb. 3.` beside the
    Heslarton licence, the reader did not take `Eeb, 3.`, and the row carries
    the day of the act above. Its page prints the run's year, so only this
    refusal keeps that day from being written."""
    db = _corpus(tmp_path, [
        *[(f"n{i}", HEN3, "1251-01-09", 1251, 1, 35, "inferred")
          for i in range(6)],
        ("held", HEN3, None, None, 1, 85, "uncertain")],
        volume_code=VOL, extra={"held": {"raw_date_text": "Jan. 28",
                                         "entry_text": "Eeb, 3. " + TEXT}})
    props, got = _iowa(db, _text(_page("1251.", "Eeb, 3. " + TEXT)))
    assert props == []
    assert _left(got, "opens with a margin date")


def test_the_command_writes_nothing_without_the_texts(tmp_path, monkeypatch,
                                                      capsys):
    """A run where no Iowa volume's text is found refuses, rather than
    withdrawing every proposal under a note that its page no longer prints
    the year."""
    db = _iowa_corpus(tmp_path)
    ledger = tmp_path / "iowa.csv"
    monkeypatch.setattr(regnalmisread, "IOWA",
                        dataclasses.replace(regnalmisread.IOWA,
                                            path=str(ledger)))
    empty = tmp_path / "texts"
    empty.mkdir()
    assert regnalmisread.main([db, "--only", "iowa", "--texts", str(empty),
                               "--apply"]) == 2
    assert not ledger.exists()
    assert "nothing written" in capsys.readouterr().err
    (empty / "iowa_h3v9.txt").write_text(_text(_page("1251.")),
                                         encoding="utf-8")
    assert regnalmisread.main([db, "--only", "iowa", "--texts", str(empty),
                               "--apply"]) == 0
    assert _state(_open(db))["held"][1] == "1251-01-28"


def test_a_volume_with_no_text_here_is_left(tmp_path):
    db = _iowa_corpus(tmp_path)
    conn = _open(db)
    got = regnalmisread.survey(conn)
    assert regnalmisread.iowa_proposals(conn, got, lambda code: None) == []
    assert _left(got, "no text of this Iowa volume")


def test_only_the_iowa_volumes_are_asked(tmp_path):
    """An Archive volume's undated row is the Tesseract datings' to judge."""
    db = _iowa_corpus(tmp_path, volume_code="patent/ia_patentrollsreig00test")
    conn = _open(db)
    got = regnalmisread.survey(conn)
    assert [e["slug"] for e, *_ in got["undated"]] == ["held"]
    props = regnalmisread.iowa_proposals(
        conn, got, lambda code: _text(_page("1251.")))
    assert props == []
    assert not any("held" in s for s in got["iowa_left"].values())


def test_the_texts_file_is_found_by_its_volume_code(tmp_path):
    (tmp_path / "iowa_h3v9.txt").write_text(_text(_page("1251.")),
                                            encoding="utf-8")
    assert "1251." in regnalmisread.iowa_text(VOL, str(tmp_path))
    assert regnalmisread.iowa_text("patent/ia_iowa_h3v8", str(tmp_path)) is None


def _state(conn):
    return {r["slug"]: tuple(r) for r in conn.execute(
        "SELECT slug, entry_date, year, month, regnal_year, date_confidence,"
        " leaf, page_number, raw_date_text, entry_text FROM entries")}


def _apply(db, path, text):
    props, _ = _iowa(db, text)
    regnalmisread.write_ledger(props, path, ledger=regnalmisread.IOWA)
    return regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(path, ledger=regnalmisread.IOWA),
        path, ledger=regnalmisread.IOWA)


def test_four_columns_move_and_the_revert_returns_the_bytes(tmp_path):
    db = _iowa_corpus(tmp_path)
    path = _ledger(tmp_path)
    before = _state(_open(db))
    assert _apply(db, path, _text(_page("1251."))) == 1
    after = _state(_open(db))
    assert after["held"] == ("held", "1251-01-28", 1251, 1, 35, "inferred",
                             None, None, "Jan. 28", TEXT)
    assert {k: v for k, v in after.items() if k != "held"} == {
        k: v for k, v in before.items() if k != "held"}
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(path, ledger=regnalmisread.IOWA),
        path, ledger=regnalmisread.IOWA) == 1
    assert _state(_open(db)) == before


def test_a_second_run_finds_nothing_to_do(tmp_path):
    db = _iowa_corpus(tmp_path)
    _apply(db, _ledger(tmp_path), _text(_page("1251.")))
    props, _ = _iowa(db, _text(_page("1251.")))
    assert props == []


def test_more_than_the_class_is_an_error_not_a_shorter_list(tmp_path,
                                                             monkeypatch):
    db = _iowa_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA", 0)
    with pytest.raises(regnalmisread.TooManyIowaToDate):
        _iowa(db, _text(_page("1251.")))


def test_the_tracked_ledger_states_its_own_witness():
    """Every row of the tracked ledger names its page and a year equal to the
    one it writes, so the file says what it rests on."""
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA)
    assert rows, "the tracked ledger is missing or empty"
    for r in rows:
        assert r["volume_code"].startswith(regnalmisread.IOWA_PREFIX), r
        assert str(r["page_number"]).isdigit(), r
        assert int(r["page_year"]) == int(r["new_year"]), r
        assert r["new_entry_date"][:4] == r["page_year"], r
