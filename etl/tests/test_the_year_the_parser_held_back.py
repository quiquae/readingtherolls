"""The year a page prints, which the parser held back, meeting its run's head.

`TODO.md` carried "117 entries on 12 pages are undated because the misread
above made the parser refuse their own page's year". `etl.aalt.parse_djvu`
lets a year head run up to thirty years AHEAD unconfirmed, so a margin
`1261.` misread for `1251.` is taken on sight; the correct `1251.` on the
next page is then a jump of minus ten, held back as `pending_year`, and that
page's entries have no same-page year. Wherever their head figure was
impossible too -- 85 Henry III -- they got no date at all.

Two printed things still say when they were enrolled, and they are
different printed things: the regnal year their RUN's head settled on, which
gives each entry's own month and day exactly one year, and the AD year their
OWN page prints in its margin, which the parser read and refused. Where the
two are the same year, the entry is dated. These are the properties that
make that safe:

  * the parser records the year a page prints even where its window refuses
    it, and still refuses to date by it -- the window's verdict stands;
  * the page is re-read strictly from the Tesseract cache: no OCR, no crop,
    no network, so a witness is never manufactured while it is consulted;
  * the two years must be EQUAL. A page year one glyph away is a misread
    witness, and 597 of the class print exactly that (1251 read 1351);
  * the day must be one the calendar holds -- "March 38" is a misread day;
  * a run with no single majority offers no head to date by;
  * the date, year, regnal number and confidence move together, nothing
    else does, apply/revert returns the corpus to its bytes, and a second
    run finds nothing to do;
  * a dating that a rebuild undoes is reported, not lost in silence.
"""
from __future__ import annotations

import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.aalt import ocr_tesseract                              # noqa: E402
from etl.aalt.parse_djvu import _parse_pages                    # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    EDW1, HEN3, _corpus, _ledger, _open)

IDENT = "patentrollsreig00testgoog"
URL = f"https://archive.org/details/{IDENT}"
TEXT = "Grant for life to Alan Burnel of the custody of the king's forest."


# ------------------------------------------------------------- the pages

def _page(leaf, year=None, date="Jan. 28.", text=TEXT, head="85"):
    """One leaf in the shape `etl.aalt.ocr_tesseract.tsv_to_page` hands the
    parser: lines of (x, word). The margin sits at x 205, the body at 430,
    and the body is one token so that a volume of these stays under the 50
    words below which `_volume_threshold` stops measuring and splits at 400.
    Above it the fixture's own geometry would set the gutter, at 205, and
    every margin word would read as body. The odd-page running head carries
    the regnal figure, read here as Tesseract read 35 Henry III: 85."""
    lines = [[(1500, head), (1600, "HENRY"), (1750, "III.")]]
    if year:
        lines.append([(205, f"{year}.")])
    if date:
        month, day = date.split()
        lines.append([(205, month), (260, day), (430, text)])
    return (lines, None, leaf)


def _misread_run():
    """Leaves 94-97 of `patentrollsreig00offigoog`, as the parser met them.

    94 prints `1251.` and is accepted. 95's `1251.` was read `1261.`, ten
    years ahead and inside the window, so it is accepted too. 96 prints
    `1251.` again -- correctly -- and is now ten years BEHIND, so it is held
    back. 97 prints no year at all."""
    return [_page(94, 1251, "Jan. 9.", "Pardon to Hugh the Carpenter of Owelton."),
            _page(95, 1261, "Jan. 12.", "Mandate to the sheriff of York to deliver."),
            _page(96, 1251, "Jan. 28."),
            _page(97, None, "Feb. 2.", "Protection for the abbot of Westminster.")]


# --------------------------------------------- the parser keeps what it read

def test_the_parser_reports_a_page_year_its_window_refused():
    recs = {r["leaf"]: r for r in _parse_pages(_misread_run(), IDENT, "hen3",
                                               split=False)}
    assert recs[96]["page_year"] == 1251
    assert recs[95]["page_year"] == 1261


def test_the_refused_year_still_dates_nothing():
    """The window's verdict stands: recording the year is not trusting it."""
    recs = {r["leaf"]: r for r in _parse_pages(_misread_run(), IDENT, "hen3",
                                               split=False)}
    assert recs[94]["entry_date"] == "1251-01-09"
    assert recs[95]["entry_date"] == "1261-01-12"
    assert recs[96]["entry_date"] is None
    assert recs[96]["date_confidence"] == "uncertain"


def test_a_page_year_is_the_pages_own_and_not_carried():
    recs = {r["leaf"]: r for r in _parse_pages(_misread_run(), IDENT, "hen3",
                                               split=False)}
    assert recs[97]["page_year"] is None


# ------------------------------------------- the cache, read and only read

def _tsv(words):
    """A Tesseract TSV holding these (x, word) pairs, one line each."""
    rows = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft"
            "\ttop\twidth\theight\tconf\ttext"]
    for i, (x, w) in enumerate(words, 1):
        rows.append(f"5\t1\t1\t1\t{i}\t1\t{x}\t{40 * i}\t50\t30\t95\t{w}")
    return "\n".join(rows) + "\n"


def test_the_cache_is_read_without_reading_a_page_again(tmp_path):
    """A leaf with no TSV is an empty page, not a reason to run Tesseract.

    `ocr_volume`'s own loader falls through to OCR, a border crop or a fetch
    when a leaf is thin or missing; a witness consulted that way could be
    manufactured while it was being consulted."""
    (tmp_path / f"{IDENT}_leaf0.tsv").write_text(_tsv([(205, "1251.")]))
    (tmp_path / f"{IDENT}_leaf2.tsv").write_text(_tsv([(430, "Grant")]))
    (tmp_path / f"{IDENT}_leaf1.jpg").write_bytes(b"\xff\xd8\xff" + b"0" * 600)
    before = sorted(os.listdir(tmp_path))
    pages = ocr_tesseract.cached_pages(IDENT, str(tmp_path))
    assert [leaf for _, _, leaf in pages] == [0, 1, 2]
    assert pages[0][0] == [[(205, "1251.", 95.0)]]
    assert pages[1][0] == []
    assert sorted(os.listdir(tmp_path)) == before


def test_a_volume_with_no_cache_has_no_pages(tmp_path):
    assert ocr_tesseract.cached_pages(IDENT, str(tmp_path)) is None


# ----------------------------------------------------------- the corpus

def _held_corpus(tmp_path, held=None, majority=6, vol_reign=HEN3,
                 held_reign=HEN3):
    """A run of 35 Henry III and one entry on the page the parser held back.

    The majority records 35 -- the head read right -- and is dated 1251.
    `held` is the leaf-96 entry: no date, figure 85, its day only in the
    margin text the parser stored."""
    rows = [(f"n{i}", HEN3, "1251-01-09", 1251, 1, 35, "inferred", 94)
            for i in range(majority)]
    rows.append(("held", held_reign, None, None, 1, 85, "uncertain", 96))
    extra = {"held": {"raw_date_text": "Jan. 28", "source_url": URL,
                      "entry_text": TEXT, **(held or {})}}
    return _corpus(tmp_path, rows, vol_reign=vol_reign,
                   volume_code=f"patent/ia_{IDENT}", extra=extra)


def _pages_for(*pages):
    """The page provider the repair reads its witness through."""
    return lambda ident: list(pages) if ident == IDENT else None


def _proposals(db, pages):
    conn = _open(db)
    got = regnalmisread.survey(conn)
    return regnalmisread.held_proposals(conn, got, pages), got


def test_an_entry_whose_page_and_run_agree_is_dated(tmp_path):
    db = _held_corpus(tmp_path)
    props, _ = _proposals(db, _pages_for(_page(96, 1251)))
    assert [p["slug"] for p in props] == ["held"]
    p = props[0]
    # 35 Henry III ran 28 October 1250 to 27 October 1251, so its 28 January
    # is 1251 -- and leaf 96 prints `1251.`.
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (p["old_year"], int(p["new_year"])) == ("", 1251)
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251
    assert p["misread"] == "3 read as 8"


def test_a_page_printing_another_year_is_left(tmp_path):
    """1251 read 1351: the hundreds digit, which 178 of the class carry."""
    db = _held_corpus(tmp_path)
    props, got = _proposals(db, _pages_for(_page(96, 1351)))
    assert props == []
    assert any("held" in s and "another year" in why
               for why, s in got["held_left"].items()), got["held_left"]


def test_a_page_printing_no_year_is_left(tmp_path):
    db = _held_corpus(tmp_path)
    props, got = _proposals(db, _pages_for(_page(96, None)))
    assert props == []
    assert any("held" in s and "no year" in why
               for why, s in got["held_left"].items()), got["held_left"]


def test_a_volume_with_no_page_to_consult_is_left(tmp_path):
    db = _held_corpus(tmp_path)
    props, got = _proposals(db, lambda ident: None)
    assert props == []
    assert any("held" in s for s in got["held_left"].values())


def test_an_entry_the_page_does_not_hold_is_left(tmp_path):
    """The witness is the page's own reading of THIS entry, found by its text:
    a reading that has changed since cannot be matched, and is not guessed."""
    db = _held_corpus(tmp_path, held={"entry_text": TEXT + " Vacated."})
    props, _ = _proposals(db, _pages_for(_page(96, 1251)))
    assert props == []


def test_two_readings_the_page_cannot_tell_apart_are_left(tmp_path):
    """Two identical entries under two different printed years: no witness."""
    db = _held_corpus(tmp_path)
    lines = (_page(96, 1251)[0] + [[(205, "1252.")]]
             + _page(96, None)[0][1:])
    props, _ = _proposals(db, _pages_for((lines, None, 96)))
    assert props == []


@pytest.mark.parametrize("raw, month", [("March 38", 3), ("Feb. 30", 2)])
def test_a_day_the_calendar_cannot_hold_dates_nothing(tmp_path, raw, month):
    """"March 38" is a misread day. The parser left it undated, and so does
    the repair: a year is no use without a day the calendar holds. The month
    column agrees with the margin here, so that it is the DAY that refuses."""
    db = _held_corpus(tmp_path, held={"raw_date_text": raw, "month": month})
    got = regnalmisread.survey(_open(db))
    assert got["undated"] == []
    assert any("held" in s and "calendar holds" in why
               for why, s in got["undated_left"].items()), got["undated_left"]


def test_a_margin_with_no_day_is_not_this_fault(tmp_path):
    db = _held_corpus(tmp_path, held={"raw_date_text": "Jan."})
    got = regnalmisread.survey(_open(db))
    assert got["undated"] == []
    assert not any("held" in s for s in got["undated_left"].values())


def _reason(db, slug="held"):
    got = regnalmisread.survey(_open(db))
    assert not any(e["slug"] == slug for e, *_ in got["undated"])
    return next(why for why, s in got["undated_left"].items() if slug in s)


def test_a_month_the_margin_does_not_state_is_left(tmp_path):
    """The parser sets `month` and `raw_date_text` from one match; where they
    disagree something else has written one of them, and the date would
    carry a month its own column contradicts."""
    db = _held_corpus(tmp_path, held={"month": 2})
    assert "month" in _reason(db)


def test_a_row_carrying_a_year_without_a_date_is_left(tmp_path):
    """Its page year was ACCEPTED and its day refused, or a pass withdrew its
    date on purpose; neither is a year the parser held back."""
    db = _held_corpus(tmp_path, held={"year": 1251})
    assert "year but no date" in _reason(db)


def test_a_figure_far_from_its_runs_number_is_left(tmp_path):
    """A run can hold two sound figures bridged by a misread one -- 12, 92,
    52 -- because a run is grouped pair by pair. The leaf-96 entry here reads
    58: one character from the 52 beside it, a year Henry III never had, and
    two characters from the 12 the run settles on. Two substitutions admit
    every two-digit number, so the run is no evidence of what it was."""
    rows = [(f"s{i}", HEN3, "1228-01-09", 1228, 1, 12, "inferred", 94)
            for i in range(3)]
    rows += [("b", HEN3, "1228-01-10", 1228, 1, 92, "inferred", 94),
             ("g", HEN3, "1268-01-09", 1268, 1, 52, "inferred", 95),
             ("held", HEN3, None, None, 1, 58, "uncertain", 96)]
    db = _corpus(tmp_path, rows, volume_code=f"patent/ia_{IDENT}",
                 extra={"held": {"raw_date_text": "Jan. 28",
                                 "source_url": URL, "entry_text": TEXT}})
    assert "more than one character" in _reason(db)


def test_an_evenly_split_run_offers_no_head(tmp_path):
    """One head read 85 throughout; one page's dates imply 35 and the other's
    45, each one character from 85. Nothing says which the head printed."""
    rows = [("a", HEN3, "1251-01-09", 1251, 1, 85, "inferred", 94),
            ("b", HEN3, "1261-01-12", 1261, 1, 85, "inferred", 95),
            ("held", HEN3, None, None, 1, 85, "uncertain", 96)]
    db = _corpus(tmp_path, rows, volume_code=f"patent/ia_{IDENT}",
                 extra={"held": {"raw_date_text": "Jan. 28",
                                 "source_url": URL, "entry_text": TEXT}})
    got = regnalmisread.survey(_open(db))
    assert got["undated"] == []
    assert any("held" in s and "evenly split" in why
               for why, s in got["undated_left"].items()), got["undated_left"]


def test_a_figure_the_reign_has_is_not_this_fault(tmp_path):
    """An undated entry under a figure Henry III really had is undated for
    some other reason, and this repair has no evidence about it."""
    db = _held_corpus(tmp_path)
    conn = _open(db)
    conn.execute("UPDATE entries SET regnal_year = 35 WHERE slug = 'held'")
    conn.commit()
    got = regnalmisread.survey(conn)
    assert got["undated"] == []
    assert not any("held" in s for s in got["undated_left"].values())


def test_an_entry_of_another_reign_than_its_volume_is_left(tmp_path):
    db = _held_corpus(tmp_path, held_reign=EDW1)
    conn = _open(db)
    assert regnalmisread.survey(conn)["undated"] == []


# ------------------------------------------------- the write, and the way out

def _state(conn):
    return {r["slug"]: tuple(r) for r in conn.execute(
        "SELECT slug, entry_date, year, month, regnal_year, date_confidence,"
        " leaf, raw_date_text, entry_text FROM entries ORDER BY id")}


def _apply(db, path, pages):
    conn = _open(db)
    props, _ = _proposals(db, pages)
    regnalmisread.write_ledger(props, path, ledger=regnalmisread.HELD)
    return regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path, ledger=regnalmisread.HELD),
        path, ledger=regnalmisread.HELD)


def test_the_repair_moves_four_columns_and_nothing_else(tmp_path):
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    before = _state(_open(db))
    assert _apply(db, path, _pages_for(_page(96, 1251))) == 1
    after = _state(_open(db))
    assert after["held"] == ("held", "1251-01-28", 1251, 1, 35, "inferred",
                             96, "Jan. 28", TEXT)
    assert {k: v for k, v in after.items() if k != "held"} == {
        k: v for k, v in before.items() if k != "held"}


def test_apply_then_revert_returns_the_corpus_to_its_bytes(tmp_path):
    """The originals are NULLs, which a CSV writes as nothing: the revert
    has to put back a NULL and not an empty string."""
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    before = _state(_open(db))
    _apply(db, path, _pages_for(_page(96, 1251)))
    back = regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(path, ledger=regnalmisread.HELD),
        path, ledger=regnalmisread.HELD)
    assert back == 1
    assert _state(_open(db)) == before
    row = _open(db).execute("SELECT entry_date, year FROM entries"
                            " WHERE slug='held'").fetchone()
    assert tuple(row) == (None, None)


def test_a_second_run_finds_nothing_to_do(tmp_path):
    db = _held_corpus(tmp_path)
    _apply(db, _ledger(tmp_path), _pages_for(_page(96, 1251)))
    props, _ = _proposals(db, _pages_for(_page(96, 1251)))
    assert props == []


def test_the_write_refuses_if_the_reading_it_rests_on_has_changed(tmp_path):
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    props, _ = _proposals(db, _pages_for(_page(96, 1251)))
    regnalmisread.write_ledger(props, path, ledger=regnalmisread.HELD)
    conn = _open(db)
    conn.execute("UPDATE entries SET raw_date_text = 'Jan. 23'"
                 " WHERE slug = 'held'")
    conn.commit()
    with pytest.raises(RuntimeError, match="could not be undone"):
        regnalmisread.apply_correction(
            conn, regnalmisread.read_ledger(path, ledger=regnalmisread.HELD),
            path, ledger=regnalmisread.HELD)


def test_no_entry_is_in_two_ledgers(tmp_path):
    """The number and margin repairs act on DATED rows; this one on undated
    ones, so the three can never name the same entry."""
    db = _held_corpus(tmp_path)
    conn = _open(db)
    got = regnalmisread.survey(conn)
    held = {p["slug"] for p in regnalmisread.held_proposals(
        conn, got, _pages_for(_page(96, 1251)))}
    others = ({p["slug"] for p in regnalmisread.proposals(conn, got)}
              | {p["slug"] for p in regnalmisread.redate_proposals(conn, got)})
    assert held == {"held"}
    assert not held & others


def test_more_than_the_class_holds_is_an_error_not_a_shorter_list(
        tmp_path, monkeypatch):
    db = _held_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_HELD", 0)
    conn = _open(db)
    with pytest.raises(regnalmisread.TooManyToDate):
        regnalmisread.held_proposals(conn, regnalmisread.survey(conn),
                                     _pages_for(_page(96, 1251)))


# ------------------------------------------ a dating a rebuild undoes is seen

def test_a_dating_that_has_come_undone_is_reported(tmp_path):
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    _apply(db, path, _pages_for(_page(96, 1251)))
    rows = regnalmisread.read_ledger(path, ledger=regnalmisread.HELD)
    assert regnalmisread.undone(_open(db), rows) == (1, [])
    conn = _open(db)
    conn.execute("UPDATE entries SET entry_date = NULL, year = NULL,"
                 " regnal_year = 85, date_confidence = 'uncertain'"
                 " WHERE slug = 'held'")
    conn.commit()
    seen, drifted = regnalmisread.undone(_open(db), rows)
    assert seen == 1
    assert [r["slug"] for r in drifted] == ["held"]


def test_a_ledger_of_another_corpus_is_not_drift(tmp_path):
    """A fixture holds none of the served corpus's slugs: it has not undone
    anything, it was never the corpus the ledger was written against."""
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    _apply(db, path, _pages_for(_page(96, 1251)))
    rows = regnalmisread.read_ledger(path, ledger=regnalmisread.HELD)
    other = _corpus(tmp_path / "other", [
        ("x", HEN3, "1251-01-09", 1251, 1, 35, "inferred", 94)])
    assert regnalmisread.undone(_open(other), rows) == (0, [])


# ------------------------------------------------- the gate says so in words

def _verdict(db, path, monkeypatch):
    from etl import verify
    import dataclasses
    monkeypatch.setattr(regnalmisread, "HELD", dataclasses.replace(
        regnalmisread.HELD, path=path))
    ck = verify.Checks()
    verify.check_no_held_back_year_has_come_undone(_open(db), ck)
    [(status, name, detail)] = ck.results
    return status, detail


def test_the_gate_passes_while_every_dating_holds(tmp_path, monkeypatch):
    from etl import verify
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    _apply(db, path, _pages_for(_page(96, 1251)))
    status, detail = _verdict(db, path, monkeypatch)
    assert status == verify.PASS
    assert "all 1 of the 1" in detail


def test_the_gate_fails_when_a_rebuild_undates_them_again(tmp_path,
                                                          monkeypatch):
    from etl import verify
    db = _held_corpus(tmp_path)
    path = _ledger(tmp_path)
    _apply(db, path, _pages_for(_page(96, 1251)))
    conn = _open(db)
    conn.execute("UPDATE entries SET entry_date = NULL, year = NULL"
                 " WHERE slug = 'held'")
    conn.commit()
    status, detail = _verdict(db, path, monkeypatch)
    assert status == verify.FAIL
    assert "held" in detail and "1251" in detail
