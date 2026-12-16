"""The range pass finds, in printed order, an act whose day was repaired.

Where Tesseract read a page's margin column ahead of its body, the parser in
its order gives every act on the page the last margin date it read, and
`etl.collapsedday` (2026-10-04) moved each such act's `raw_date_text` to the
day printed beside it. `etl.regnalturnover --range` keyed a row on its leaf,
its margin text and its reading in Tesseract's order, so it never asked the
page of any act that pass repaired: 26 acts of CPR 1232-47 (leaves 327, 334
and 342, measured 2026-11-20) still carry 27 Henry III's 1243 under pages
printing `1242.`. Looked up in printed order (`by_position=True`), each is
read as stored, under the head `26-27` and the one year `1242`.

And the two things found beside it: `-03266`, marked uncertain by name by
`etl.sequence --only` because its year was late, has the mark lifted in the
range ledger, which `refile.LATER_LEDGERS` names; and leaf 364's 11, under
no range head on a page printing another year, are named, not skipped.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile, regnalmisread, regnalturnover, verify    # noqa: E402
from etl.aalt import ocr_tesseract                                # noqa: E402
from etl.aalt.parse_djvu import _parse_pages                     # noqa: E402
from etl.tests.test_the_turnover_neither_repair_reached import (  # noqa: E402
    HEN3, IDENT, _cells, _corpus, _open, _page, _pages_for)

TSV_HEAD = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft"
            "\ttop\twidth\theight\tconf\ttext")


def tsv(lines):
    """(block, x, y, text) -> a Tesseract TSV, words 60 px apart, numbered
    in the order given: the order Tesseract reads them in."""
    rows, seen = [TSV_HEAD], {}
    for block, x, y, text in lines:
        seen[block] = seen.get(block, 0) + 1
        for i, word in enumerate(text.split()):
            rows.append(f"5\t1\t{block}\t1\t{seen[block]}\t{i + 1}"
                        f"\t{x + 60 * i}\t{y}\t50\t30\t95\t{word}")
    return "\n".join(rows) + "\n"


GRANT = ("Grant to William de Kelleseye of the custody of the hospital of"
         " Saint Leonard, York.")
PARDON = "Pardon to Robert Aldeby of the king's suit for the death of John Fox."

# Leaf 327's shape: Tesseract reads the head, then the whole margin, then
# the body, so in its order both acts take the foot's `June 16.`; printed,
# the grant stands beside `June 6.`.
LEAF = tsv([(1, 900, 40, "26—27 HENRY III."),
            (2, 10, 100, "1242."), (2, 10, 140, "June 6."),
            (2, 10, 440, "June 16."),
            (3, 500, 140, GRANT), (3, 500, 440, PARDON)])


def _tesseract(page=LEAF, leaf=40):
    return [(ocr_tesseract.tsv_to_page(page), None, leaf)]


def _printed(page=LEAF, leaf=40):
    return [(ocr_tesseract.tsv_to_page(page, tops=True), None, leaf)]


def _texts():
    """Each act's reading as the parser gives it, in printed order."""
    return {r["entry_text"][:5]: r["entry_text"]
            for r in _parse_pages(_printed(), IDENT, "hen3", split=True,
                                  by_position=True)}


def _rows():
    """The corpus as `etl.collapsedday` left it: the grant carries the day
    printed beside it, `June 6`, dated by 27 (1243); the pardon the foot's
    `June 16`, its own."""
    t = _texts()
    return [("grant", HEN3, "1243-06-06", 27, 40, "June 6", t["Grant"]),
            ("pardon", HEN3, "1243-06-16", 27, 40, "June 16", t["Pardo"])]


def _range(db, positioned=True, marks=None, positioned_for=None):
    return regnalturnover.range_proposals(
        _open(db), None, _pages_for(*_tesseract()),
        positioned_for=positioned_for or (
            _pages_for(*_printed()) if positioned else None),
        marks={} if marks is None else marks)


# ------------------------------------------------------------ the fixture

def test_the_fixture_is_the_collapsed_day():
    """In Tesseract's order both acts take the foot's day; in printed order
    each takes its own, under the same head and the same one page year."""
    tess = _parse_pages(_tesseract(), IDENT, "hen3", split=True)
    printed = _parse_pages(_printed(), IDENT, "hen3", split=True,
                           by_position=True)
    assert [(r["raw_date_text"], r["entry_text"][:5]) for r in tess] == [
        ("June 16", "Grant"), ("June 16", "Pardo")]
    assert [(r["raw_date_text"], r["entry_text"][:5]) for r in printed] == [
        ("June 6", "Grant"), ("June 16", "Pardo")]
    assert {(r["regnal_from"], r["regnal_year"], r["page_year"])
            for r in tess + printed} == {(26, 27, 1242)}
    assert {r["entry_text"] for r in tess} == {r["entry_text"]
                                               for r in printed}


# ------------------------------------------------------------ what it takes

def test_without_printed_order_the_repaired_day_is_not_read(tmp_path):
    cells, left = _range(_corpus(tmp_path, _rows(), volume_king=HEN3),
                         positioned=False)
    assert {c["slug"] for c in cells} == {"pardon"}
    assert left[regnalmisread._HELD_NOT_READ] == ["grant"]


def test_in_printed_order_the_repaired_day_is_read_and_dated(tmp_path):
    cells, left = _range(_corpus(tmp_path, _rows(), volume_king=HEN3))
    assert _cells(cells) == {
        ("grant", "entry_date"): ("1243-06-06", "1242-06-06"),
        ("grant", "year"): ("1243", "1242"),
        ("grant", "regnal_year"): ("27", "26"),
        ("pardon", "entry_date"): ("1243-06-16", "1242-06-16"),
        ("pardon", "year"): ("1243", "1242"),
        ("pardon", "regnal_year"): ("27", "26")}
    assert not left.get(regnalmisread._HELD_NOT_READ)


def test_a_cell_says_which_order_found_its_act(tmp_path):
    cells, _ = _range(_corpus(tmp_path, _rows(), volume_king=HEN3))
    printed = {c["slug"] for c in cells
               if c["why"].endswith(regnalturnover._IN_PRINTED_ORDER)}
    assert printed == {"grant"}


def test_printed_order_is_asked_only_where_tesseracts_holds_no_row(tmp_path):
    asked = []

    def spy(ident):
        asked.append(ident)
        return _printed()

    t = _texts()
    rows = [("pardon", HEN3, "1243-06-16", 27, 40, "June 16", t["Pardo"])]
    _range(_corpus(tmp_path, rows, volume_king=HEN3), positioned_for=spy)
    assert asked == []
    _range(_corpus(tmp_path, _rows(), volume_king=HEN3, name="d.db"),
           positioned_for=spy)
    assert asked == [IDENT]


def test_tesseracts_reading_judges_a_row_it_holds(tmp_path):
    """The pardon is held in Tesseract's order and judged there, even where
    printed order would read the page otherwise: no row is judged twice."""
    other = tsv([(1, 900, 40, "26—27 HENRY III."), (2, 10, 100, "1243."),
                 (2, 10, 140, "June 6."), (2, 10, 440, "June 16."),
                 (3, 500, 140, GRANT), (3, 500, 440, PARDON)])
    cells, _ = regnalturnover.range_proposals(
        _open(_corpus(tmp_path, _rows(), volume_king=HEN3)), None,
        _pages_for(*_tesseract()), positioned_for=_pages_for(*_printed(other)),
        marks={})
    # printed order reads `1243.` there, so the grant is the page's second
    # year's; the pardon, held in Tesseract's order, is still dated by 1242
    assert {c["slug"] for c in cells} == {"pardon"}


@pytest.mark.parametrize("year, why", [
    ("1243.", regnalturnover._RANGE_SECOND),     # the page agrees with 27
    ("1249.", regnalturnover._RANGE_ANOTHER),    # a misread margin
])
def test_every_guard_after_the_lookup_still_asks(tmp_path, year, why):
    page = tsv([(1, 900, 40, "26—27 HENRY III."), (2, 10, 100, year),
                (2, 10, 140, "June 6."), (2, 10, 440, "June 16."),
                (3, 500, 140, GRANT), (3, 500, 440, PARDON)])
    cells, left = regnalturnover.range_proposals(
        _open(_corpus(tmp_path, _rows(), volume_king=HEN3)), None,
        _pages_for(*_tesseract(page)), positioned_for=_pages_for(
            *_printed(page)), marks={})
    assert cells == [] and set(left[why]) == {"grant", "pardon"}


# ------------------------------------------------------------ a mark lifted

def _mark(slug, date):
    return dict(refile._row("entries", 1, slug, "date_confidence", "inferred",
                            "uncertain", f"out of sequence: {date} between"
                            " 1242-06-01 and 1242-06-10; read on the scan"),
                status="acted", proposed_by="etl.sequence",
                decided_by="etl.sequence")


def _marked_corpus(tmp_path):
    db = _corpus(tmp_path, _rows(), volume_king=HEN3)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET date_confidence = 'uncertain'"
                 " WHERE slug = 'grant'")
    conn.commit()
    conn.close()
    return db


def _write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=refile.DAY_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in refile.DAY_FIELDS})


def test_a_mark_against_the_date_moved_is_lifted(tmp_path):
    db = _marked_corpus(tmp_path)
    path = str(tmp_path / "marks.csv")
    _write(path, [_mark("grant", "1243-06-06")])
    marks = regnalturnover.marks_held(_open(db), path)
    assert set(marks) == {"grant"}
    cells, _ = _range(db, marks=marks)
    got = _cells(cells)
    assert got[("grant", "date_confidence")] == ("uncertain", "inferred")
    assert ("pardon", "date_confidence") not in got


def test_a_mark_against_another_date_stands(tmp_path):
    db = _marked_corpus(tmp_path)
    path = str(tmp_path / "marks.csv")
    _write(path, [_mark("grant", "1243-06-07")])
    cells, _ = _range(db, marks=regnalturnover.marks_held(_open(db), path))
    assert ("grant", "date_confidence") not in _cells(cells)
    assert ("grant", "entry_date") in _cells(cells)


def test_a_mark_the_corpus_no_longer_holds_is_not_lifted(tmp_path):
    db = _corpus(tmp_path, _rows(), volume_king=HEN3)    # still 'inferred'
    path = str(tmp_path / "marks.csv")
    _write(path, [_mark("grant", "1243-06-06")])
    assert regnalturnover.marks_held(_open(db), path) == {}
    assert regnalturnover.marks_held(_open(db), str(tmp_path / "no.csv")) == {}


def test_a_mark_naming_the_editors_correction_of_the_day_stands(tmp_path):
    """`-03294` and `-03321` were marked for the year and for `June 2.
    [rectius July 2.]`: a pass that moves only the year lifts neither."""
    db = _marked_corpus(tmp_path)
    path = str(tmp_path / "marks.csv")
    mark = _mark("grant", "1243-06-06")
    mark["why"] += ", and June 6. [rectius July 2.] beside the act"
    _write(path, [mark])
    cells, _ = _range(db, marks=regnalturnover.marks_held(_open(db), path))
    assert ("grant", "date_confidence") not in _cells(cells)
    assert ("grant", "entry_date") in _cells(cells)


def test_a_mark_is_not_lifted_where_the_date_does_not_move():
    """`_never_had_cells` moves only the regnal year: no date, no lift."""
    e = {"id": 1, "slug": "grant", "entry_date": "1243-06-06"}
    regnal_only = [dict(refile._row("entries", 1, "grant", "regnal_year",
                                    88, 37, "why"))]
    assert regnalturnover._lifts_mark(e, _mark("grant", "1243-06-06"),
                                      regnal_only) == []


def test_a_withdrawn_mark_or_another_column_is_no_mark(tmp_path):
    db = _marked_corpus(tmp_path)
    path = str(tmp_path / "marks.csv")
    withdrawn = dict(_mark("grant", "1243-06-06"), status="withdrawn")
    _write(path, [withdrawn])
    assert regnalturnover.marks_held(_open(db), path) == {}
    other = dict(_mark("grant", "1243-06-06"), column="year", old="1242",
                 new="1243")
    _write(path, [other])
    assert regnalturnover.marks_held(_open(db), path) == {}


def test_the_range_ledger_is_a_later_ledger():
    assert os.path.abspath(regnalturnover.RANGE_LEDGER) in {
        os.path.abspath(p) for p in refile.LATER_LEDGERS}


def test_a_lifted_mark_reads_as_written_only_through_the_later_ledger(
        tmp_path, monkeypatch):
    db = _marked_corpus(tmp_path)
    marks_path = str(tmp_path / "marks.csv")
    _write(marks_path, [_mark("grant", "1243-06-06")])
    ledger = str(tmp_path / "range.csv")
    cells, left = _range(db, marks=regnalturnover.marks_held(_open(db),
                                                            marks_path))
    conn = _open(db)
    assert regnalturnover.apply_range(conn, cells, ledger,
                                      unread=set()) == len(cells)
    conn.commit()
    assert conn.execute("SELECT date_confidence FROM entries WHERE slug ="
                        " 'grant'").fetchone()[0] == "inferred"
    alone = refile.entries_held(conn, marks_path, later=())
    assert alone["unwritten"] == ["grant"]
    held = refile.entries_held(conn, marks_path, later=(ledger,))
    assert held["written"] == ["grant"] and held["written_over"] == ["grant"]
    # the marks' gate, with this corpus's ledgers, names the lifted mark
    from etl import sequence
    monkeypatch.setattr(sequence, "LEDGER", marks_path)
    monkeypatch.setattr(refile, "LATER_LEDGERS", (ledger,))
    ck = verify.Checks()
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    (status, _, detail), = [r[:3] for r in ck.results]
    assert status == verify.PASS and "lifted" in detail and "grant" in detail
    # and the revert puts the mark back with the date
    n, skipped = regnalturnover.revert_range(conn, ledger)
    conn.commit()
    assert n == len(cells) and skipped == []
    assert tuple(conn.execute("SELECT date_confidence, entry_date FROM"
                              " entries WHERE slug = 'grant'").fetchone()) == (
        "uncertain", "1243-06-06")


# ------------------------------------------------------------ leaf 364

def _no_head_corpus(tmp_path, year=1249, at=41):
    """Leaves 40 and 42 under `26—27`, printing 1242; leaf `at` under `27
    HENRY III.` alone, printing `year` (leaf 364 is page 330 scanned again,
    between leaves read under the range, `1249.` read for `1242.`)."""
    rng = ("26—27", "HENRY", "III.")
    pages = sorted([_page(40, 1242, "June 18.", head=rng),
                    _page(42, 1242, "June 20.", head=rng),
                    _page(at, year, "Oct. 18.", head=("27", "HENRY", "III."))],
                   key=lambda p: p[2])
    t = {r["leaf"]: r["entry_text"]
         for r in _parse_pages(pages, IDENT, "hen3", split=True)}
    rows = [("june", HEN3, "1243-06-18", 27, 40, "June 18", t[40]),
            ("june20", HEN3, "1243-06-20", 27, 42, "June 20", t[42]),
            ("oct", HEN3, "1243-10-18", 27, at, "Oct. 18", t[at])]
    return _corpus(tmp_path, rows, volume_king=HEN3), _pages_for(*pages)


def test_a_row_under_no_range_head_inside_the_run_is_named(tmp_path):
    db, pages = _no_head_corpus(tmp_path)
    cells, left = regnalturnover.range_proposals(_open(db), None, pages,
                                                 marks={})
    assert {c["slug"] for c in cells} == {"june", "june20"}
    assert left[regnalturnover._RANGE_NO_HEAD] == ["oct"]


def test_a_row_under_no_range_head_after_the_run_is_not(tmp_path):
    """The single-head leaves after CPR 1232-47's run, whose margin years
    Tesseract misread (`1342.` for `1242.`), are no business of this pass."""
    db, pages = _no_head_corpus(tmp_path, at=43)
    _, left = regnalturnover.range_proposals(_open(db), None, pages,
                                             marks={})
    assert "oct" not in {s for v in left.values() for s in v}


def test_a_row_under_no_range_head_its_page_agrees_with_is_not(tmp_path):
    db, pages = _no_head_corpus(tmp_path, year=1243)
    _, left = regnalturnover.range_proposals(_open(db), None, pages,
                                             marks={})
    assert "oct" not in {s for v in left.values() for s in v}


def test_the_named_rows_are_no_rows_left_unread(tmp_path):
    """A name is a report: a ledger row of leaf 364 would be withdrawn as
    no longer proposed, not kept as unread."""
    db, pages = _no_head_corpus(tmp_path)
    _, left = regnalturnover.range_proposals(_open(db), None, pages,
                                             marks={})
    assert left[regnalturnover._RANGE_NO_HEAD] == ["oct"]
    assert "oct" not in regnalturnover.range_unread_of(left)


# ------------------------------------------------------------ the command

def test_the_command_hands_the_pass_the_pages_with_their_tops(tmp_path,
                                                              monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{IDENT}_leaf40.tsv").write_text(LEAF)
    seen = {}

    class Asked(Exception):
        pass

    def spy(conn, got, pages_for, **kwargs):
        seen["tess"] = pages_for(IDENT)
        seen["printed"] = kwargs["positioned_for"](IDENT)
        raise Asked

    monkeypatch.setattr(regnalturnover, "range_proposals", spy)
    db = _corpus(tmp_path, _rows(), volume_king=HEN3)
    with pytest.raises(Asked):
        regnalturnover.main([db, "--range", "--cache", str(cache)])
    # cached_pages hands a leaf it does not hold over as an empty page
    printed, = [p for p in seen["printed"] if p[2] == 40]
    tess, = [p for p in seen["tess"] if p[2] == 40]
    assert len(printed[0][0][0]) >= 5 and len(tess[0][0][0]) == 3
