"""The range pass reads a row with its editors' note, and a head read on
its scan over a page the parser reads under no range.

On 2026-11-21, 17 acts of CPR 1232-47 still held 27 Henry III's 1243 under
pages printing `1242.`, in two shapes the pass could not read:

  * leaves 329 and 331: an act held with the editors' note under it as a row
    of its own (`Vacated because otherwise entered below.`), which the
    parser reads as one entry, so neither row's own words are a reading of
    it; read with the note row after it (`collapsedday.only_a_note`'s join,
    the 25 October class), the act and its note meet the head `26-27` and
    the page's `1242`;
  * leaf 364, page 330 scanned again: a verso, whose running head names no
    reign, filed in the scan after page 341's `27 HENRY III.`, so the parser
    reads no range over it, and its margin's `1242.` read `1249.`. The head
    in force over page 330 is page 329's `26-27 HENRY III.`, read on the
    scan into `range_heads_seen.csv`, and the year into
    `page_years_seen.csv`.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalturnover                                    # noqa: E402
from etl.aalt.parse_djvu import _parse_pages                     # noqa: E402
from etl.tests.test_the_range_reads_in_printed_order import (     # noqa: E402
    _no_head_corpus)
from etl.tests.test_the_turnover_neither_repair_reached import (  # noqa: E402
    HEN3, IDENT, _cells, _corpus, _open, _page, _pages_for)

RANGE = ("26—27", "HENRY", "III.")
ACT = ("Appointment, during pleasure, of John le Flemeng as the king's"
       " provost of the isle of Oleron.")
NOTE = "Vacated because otherwise entered below."
NOT_A_NOTE = "Cancelled, Mandate to him to the above effect. (Foedera.)"


# ------------------------------------------------------------ leaf 364

def _seen(head="26-27", year="1242", head_status="confirmed",
          year_status="confirmed", at=41):
    heads = {(IDENT, at): (head_status, head)} if head else {}
    years = {(IDENT, at): (year_status, year)} if year else {}
    return heads, years


def _no_head(tmp_path, **seen):
    db, pages = _no_head_corpus(tmp_path)
    heads, years = _seen(**seen)
    return regnalturnover.range_proposals(
        _open(db), None, pages, years_seen=years, heads_seen=heads, marks={})


def test_a_head_read_on_its_scan_dates_a_page_read_under_no_range(tmp_path):
    """Leaf 364's shape: no range read over it, `1249.` for `1242.`; the
    head in force and the year, read on the scan, meet in 26."""
    cells, left = _no_head(tmp_path)
    got = _cells(c for c in cells if c["slug"] == "oct")
    assert got == {("oct", "entry_date"): ("1243-10-18", "1242-10-18"),
                   ("oct", "year"): ("1243", "1242"),
                   ("oct", "regnal_year"): ("27", "26")}
    assert "oct" not in {s for v in left.values() for s in v}


def test_the_cells_say_the_parser_read_no_range_there(tmp_path):
    cells, _ = _no_head(tmp_path)
    why = next(c["why"] for c in cells if c["slug"] == "oct")
    assert "read on its scan (range_heads_seen.csv)" in why
    assert "reads no range over it, 27 alone" in why
    assert "None" not in why


def test_a_head_read_alone_dates_nothing_without_the_year(tmp_path):
    """The TSV's `1249.` meets no number of the range: the head alone is
    not the page's year."""
    cells, left = _no_head(tmp_path, year=None)
    assert "oct" not in {c["slug"] for c in cells}
    assert "oct" in left[regnalturnover._RANGE_ANOTHER]


def test_a_year_read_alone_dates_nothing_without_the_head(tmp_path):
    cells, left = _no_head(tmp_path, head=None)
    assert "oct" not in {c["slug"] for c in cells}
    assert left[regnalturnover._RANGE_NO_HEAD] == ["oct"]


def test_a_head_record_not_confirmed_is_no_head(tmp_path):
    cells, left = _no_head(tmp_path, head_status="rejected")
    assert "oct" not in {c["slug"] for c in cells}
    assert left[regnalturnover._RANGE_NO_HEAD] == ["oct"]


def test_a_head_read_closing_in_another_number_is_named(tmp_path):
    """A crop printing `26-28` does not close in the 27 the parser read."""
    cells, left = _no_head(tmp_path, head="26-28")
    assert "oct" not in {c["slug"] for c in cells}
    assert left[regnalturnover._RANGE_HEAD_ANOTHER] == ["oct"]


def test_a_head_read_on_another_leaf_is_not_this_ones(tmp_path):
    db, pages = _no_head_corpus(tmp_path)
    heads, years = _seen(at=40)
    heads.update({(IDENT, 39): ("confirmed", "26-27")})
    cells, left = regnalturnover.range_proposals(
        _open(db), None, pages, years_seen=years, heads_seen=heads, marks={})
    assert "oct" not in {c["slug"] for c in cells}
    assert left[regnalturnover._RANGE_NO_HEAD] == ["oct"]


# ------------------------------------------------------------ the note

def _note_pages(after=NOTE, leaf=40):
    """One page under `26—27` printing `1242.`: an act whose reading the
    parser gives with the line `after` under it, as one entry."""
    return [_page(leaf, 1242, "June 28.", text=f"{ACT} {after}", head=RANGE)]


def _note_corpus(tmp_path, after=NOTE, note_raw="June 28", note_leaf=40,
                 name="c.db"):
    """The corpus holds the act and the line under it as two rows, each
    dated by 27 Henry III's 1243, as CPR 1232-47's leaves 329 and 331 do."""
    pages = _note_pages(after)
    (parsed,) = [r["entry_text"] for r in _parse_pages(
        pages, IDENT, "hen3", split=True)]
    assert parsed == f"{ACT} {after}"
    rows = [("act", HEN3, "1243-06-28", 27, 40, "June 28", ACT),
            ("note", HEN3, "1243-06-28", 27, note_leaf, note_raw, after)]
    return _corpus(tmp_path, rows, volume_king=HEN3, name=name), \
        _pages_for(*pages)


def _note_range(db, pages):
    return regnalturnover.range_proposals(_open(db), None, pages,
                                          years_seen={}, heads_seen={},
                                          marks={})


def test_an_act_and_its_note_row_are_read_as_the_one_entry(tmp_path):
    db, pages = _note_corpus(tmp_path)
    cells, left = _note_range(db, pages)
    assert _cells(cells) == {
        ("act", "entry_date"): ("1243-06-28", "1242-06-28"),
        ("act", "year"): ("1243", "1242"),
        ("act", "regnal_year"): ("27", "26"),
        ("note", "entry_date"): ("1243-06-28", "1242-06-28"),
        ("note", "year"): ("1243", "1242"),
        ("note", "regnal_year"): ("27", "26")}
    assert not any(left.values())


def test_the_cells_say_the_act_was_read_with_its_note(tmp_path):
    db, pages = _note_corpus(tmp_path)
    cells, _ = _note_range(db, pages)
    whys = {c["slug"]: c["why"] for c in cells}
    assert "read with the editors' note row after it" in whys["act"]
    assert "read with the act above it" in whys["note"]


def test_a_row_after_it_that_is_no_note_is_not_joined(tmp_path):
    """A row under the act that opens with no note word is not joined, even
    where the parser reads the two as one entry, so neither row is read.
    Leaf 361's shape, `Cancelled, Mandate to him to the above effect.`, has
    been joined since 2026-11-26: it opens with the note
    (test_the_range_joins_a_row_opening_with_a_note)."""
    db, pages = _note_corpus(
        tmp_path, after="Countermanded, Mandate to him to the above effect."
        " (Foedera.)")
    cells, left = _note_range(db, pages)
    assert not cells
    from etl import regnalmisread
    assert set(left[regnalmisread._HELD_NOT_READ]) == {"act", "note"}


def test_a_note_on_another_leaf_is_not_joined(tmp_path):
    db, pages = _note_corpus(tmp_path, note_leaf=41)
    cells, _ = _note_range(db, pages)
    assert not cells


def test_a_note_row_with_another_margin_text_is_not_joined(tmp_path):
    """The note row inherits its act's margin text; one carrying another is
    not that act's note as the corpus reads it, and only the act is read."""
    db, pages = _note_corpus(tmp_path, note_raw="June 29")
    cells, left = _note_range(db, pages)
    assert {c["slug"] for c in cells} == {"act"}
    from etl import regnalmisread
    assert left[regnalmisread._HELD_NOT_READ] == ["note"]


def test_an_act_read_on_its_own_is_not_read_with_its_note(tmp_path):
    """Where the parser reads the act alone, its own words are its reading
    and the row after it plays no part."""
    pages = [_page(40, 1242, "June 28.", text=ACT, head=RANGE)]
    rows = [("act", HEN3, "1243-06-28", 27, 40, "June 28", ACT),
            ("note", HEN3, "1243-06-28", 27, 40, "June 28", NOTE)]
    db = _corpus(tmp_path, rows, volume_king=HEN3)
    cells, _ = _note_range(db, _pages_for(*pages))
    assert {c["slug"] for c in cells} == {"act"}
    assert "with the editors' note" not in next(c["why"] for c in cells)


def test_a_number_the_reign_never_had_under_no_range_read_takes_the_heads():
    """The never-had path asked of a page read under no range, with a head
    read on its scan: the TSV read no first number, so the crop's is the
    one asked, and the cells say the TSV read the second alone."""
    from collections import defaultdict
    e = {"id": 1, "slug": "s", "entry_date": "1253-10-18", "year": 1253,
         "reign": "hen3", "vol_reign": "hen3", "regnal_year": 88}
    left = defaultdict(list)
    cells = regnalturnover._never_had_cells(
        e, None, 88, 1253, (1253,), left,
        head_seen=("confirmed", "37-38"))
    assert [(c["column"], c["old"], c["new"]) for c in cells] == [
        ("regnal_year", "88", "37")]
    assert "where the TSV reads 88 alone" in cells[0]["why"]
    assert not left


def test_a_mark_read_on_its_scan_is_never_lifted():
    """A mark whose reason says the scan refutes the day stands though the
    range pass re-dates exactly the date it was written against: the pass
    moves the year, and the day stays the one the scan refuted (the
    review of 2026-11-21: a name the pass finds, marked --read-on-scan,
    keeps its finding's `out of sequence:` opening)."""
    e = {"id": 1, "slug": "s", "entry_date": "1243-09-08"}
    mark = {"old": "inferred", "new": "uncertain",
            "why": "out of sequence: 1243-09-08 between its neighbours;"
                   " read on its scan: the page prints Sept. 3."}
    cells = [{"column": "entry_date", "new": "1242-09-08"}]
    assert regnalturnover._lifts_mark(e, mark, cells) == []
    plain = dict(mark, why="out of sequence: 1243-09-08 between them")
    assert regnalturnover._lifts_mark(e, plain, cells)


def test_a_row_of_another_scan_on_the_leaf_neither_makes_nor_breaks_a_pair(
        tmp_path):
    """`_notes_joined` pairs the rows of THIS scan: a row of another
    identifier filed in the same volume on the same leaf, between the act
    and its note, is not the row after the act."""
    import sqlite3
    db, pages = _note_corpus(tmp_path)
    c = sqlite3.connect(db)
    c.execute("UPDATE entries SET entry_order = 3 WHERE slug = 'note'")
    c.execute(
        "INSERT INTO entries (id, slug, volume_id, monarch_id, entry_order,"
        " entry_date, year, month, regnal_year, date_confidence, leaf,"
        " raw_date_text, source_url, entry_text) VALUES (3, 'other', 1, ?,"
        " 2, '1243-06-28', 1243, 6, 27, 'inferred', 40, 'June 28',"
        " 'https://archive.org/details/anotherscan01grea',"
        " 'Grant to Robert of a house in Bordeaux.')", (HEN3,))
    c.commit()
    c.close()
    cells, _ = _note_range(db, pages)
    assert {c["slug"] for c in cells} == {"act", "note"}
