"""The range pass reads an act with the next row on its leaf that OPENS with
the editors' note, whatever follows it: leaf 361 of CPR 1232-47.

`patent-ia_patentrollsreig01lytegoog-03573` (the memorandum that the king
commanded Amalvin de Varreis to St. Emilion) and `-03574` (`Cancelled,
Mandate to him to the above effect.`) held 13 October 1243, 27 Henry III,
under page 339's `1242.`. The parser reads the two rows as one entry, under
the head `26-27`. `collapsedday.only_a_note` refuses the second row (a bare
`Cancelled` is no note to `_MARGINALIA_RE`, and the row holds a second act),
so `_notes_joined` paired nothing and the range pass read neither row
(measured 2026-11-23, docs/review/2026-11-23-what-the-43-leave.md).

The range pass's own join takes the next row that opens with a note word
(`_MARGINALIA_RE`'s, or a bare `Cancelled`), whatever follows; the parser
holding the joined words as one entry is the guard. `only_a_note` stays as it
is: the day and place passes share it, and both gates survey with it.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import collapsedday, regnalmisread, regnalturnover        # noqa: E402
from etl.aalt.parse_djvu import _parse_pages                     # noqa: E402
from etl.tests.test_the_range_reads_a_note_and_a_head_seen import (  # noqa: E402
    ACT, NOT_A_NOTE, NOTE, RANGE, _note_corpus, _note_pages, _note_range)
from etl.tests.test_the_turnover_neither_repair_reached import (  # noqa: E402
    HEN3, IDENT, _cells, _corpus, _page, _pages_for)

# A row opening with `_MARGINALIA_RE`'s note word and holding more than a
# note: `only_a_note` refuses it by length (204 letters), the parser reads it
# with the act as one entry.
VACATED_AND_MORE = (
    "Vacated because surrendered; and afterwards the king granted the same"
    " office to William de Brewes for life, to hold as John held it,"
    " rendering yearly at the exchequer the farm due therefrom, and so"
    " forth.")

SIX_CELLS = {
    ("act", "entry_date"): ("1243-06-28", "1242-06-28"),
    ("act", "year"): ("1243", "1242"),
    ("act", "regnal_year"): ("27", "26"),
    ("note", "entry_date"): ("1243-06-28", "1242-06-28"),
    ("note", "year"): ("1243", "1242"),
    ("note", "regnal_year"): ("27", "26")}


def _not_read(left):
    return set(left[regnalmisread._HELD_NOT_READ])


# ------------------------------------------------------------ joined

def test_leaf_361s_pair_is_read_as_the_one_entry(tmp_path):
    db, pages = _note_corpus(tmp_path, after=NOT_A_NOTE)
    cells, left = _note_range(db, pages)
    assert _cells(cells) == SIX_CELLS
    assert not any(left.values())


def test_a_note_word_holding_more_than_a_note_is_joined(tmp_path):
    """`_MARGINALIA_RE`'s own opening, past what `only_a_note` takes."""
    assert not collapsedday.only_a_note(VACATED_AND_MORE)
    db, pages = _note_corpus(tmp_path, after=VACATED_AND_MORE)
    cells, left = _note_range(db, pages)
    assert _cells(cells) == SIX_CELLS
    assert not any(left.values())


def test_the_cells_say_the_row_after_opens_with_the_note(tmp_path):
    db, pages = _note_corpus(tmp_path, after=NOT_A_NOTE)
    cells, _ = _note_range(db, pages)
    whys = {c["slug"]: c["why"] for c in cells}
    assert regnalturnover._OPENS_WITH_ITS_NOTE in whys["act"]
    assert regnalturnover._OPENS_THE_NOTE_ON_ITS_ACT in whys["note"]
    # The 21 November words name only_a_note's join, which this is not.
    assert regnalturnover._WITH_ITS_NOTE not in whys["act"]
    assert regnalturnover._WITH_ITS_ACT not in whys["note"]


def test_a_note_and_only_a_note_keeps_the_words_it_was_written_with(
        tmp_path):
    """The 12 acted cells of leaves 329 and 331 were written with
    `_WITH_ITS_NOTE` and `_WITH_ITS_ACT`: a pair `only_a_note` takes keeps
    them, so re-proposing those cells leaves the ledger byte-identical (all
    1,121 acted cells of the range ledger re-propose byte-identically,
    measured by the independent review of 2026-11-26)."""
    db, pages = _note_corpus(tmp_path, after=NOTE)
    cells, _ = _note_range(db, pages)
    whys = {c["slug"]: c["why"] for c in cells}
    assert whys["act"].endswith(regnalturnover._WITH_ITS_NOTE)
    assert whys["note"].endswith(regnalturnover._WITH_ITS_ACT)
    assert regnalturnover._OPENS_WITH_ITS_NOTE not in whys["act"]


def test_the_row_is_read_without_the_space_around_it(tmp_path):
    """The note row's words are stripped before they are joined, as
    `notes_after` strips a note's."""
    pages = _note_pages(NOT_A_NOTE)
    rows = [("act", HEN3, "1243-06-28", 27, 40, "June 28", ACT),
            ("note", HEN3, "1243-06-28", 27, 40, "June 28",
             f"  {NOT_A_NOTE}  ")]
    db = _corpus(tmp_path, rows, volume_king=HEN3)
    cells, left = _note_range(db, _pages_for(*pages))
    assert _cells(cells) == SIX_CELLS
    assert not any(left.values())


def test_a_note_row_keeps_its_act_when_a_row_opening_with_a_note_follows(
        tmp_path):
    """A note row `only_a_note` pairs with the act above keeps that join
    where the row after it opens with a note word too: the range pass's own
    pairs give a row a join only where the first gave it none."""
    pages = [([[(1500, RANGE[0]), (1600, RANGE[1]), (1750, RANGE[2])],
               [(205, "1242.")],
               [(205, "June"), (260, "28."), (430, f"{ACT} {NOTE}")],
               [(205, "June"), (260, "30."), (430, NOT_A_NOTE)]], None, 40)]
    assert [(r["raw_date_text"], r["entry_text"]) for r in _parse_pages(
        pages, IDENT, "hen3", split=True)] == [
            ("June 28", f"{ACT} {NOTE}"), ("June 30", NOT_A_NOTE)]
    rows = [("act", HEN3, "1243-06-28", 27, 40, "June 28", ACT),
            ("note", HEN3, "1243-06-28", 27, 40, "June 28", NOTE),
            ("next", HEN3, "1243-06-30", 27, 40, "June 30", NOT_A_NOTE)]
    db = _corpus(tmp_path, rows, volume_king=HEN3)
    cells, left = _note_range(db, _pages_for(*pages))
    whys = {c["slug"]: c["why"] for c in cells}
    assert set(whys) == {"act", "note", "next"}
    assert whys["note"].endswith(regnalturnover._WITH_ITS_ACT)
    assert not any(left.values())


def test_an_act_with_only_a_note_under_it_keeps_that_join(tmp_path):
    """A row opening with `Cancelled` that `only_a_note`'s pairing already
    reads as an act, with only a note under it, keeps that join although it
    is also the row after another act."""
    pages = [([[(1500, RANGE[0]), (1600, RANGE[1]), (1750, RANGE[2])],
               [(205, "1242.")],
               [(205, "June"), (260, "28."), (430, ACT)],
               [(205, "June"), (260, "30."), (430, f"{NOT_A_NOTE} {NOTE}")]],
              None, 40)]
    assert [(r["raw_date_text"], r["entry_text"]) for r in _parse_pages(
        pages, IDENT, "hen3", split=True)] == [
            ("June 28", ACT), ("June 30", f"{NOT_A_NOTE} {NOTE}")]
    rows = [("act", HEN3, "1243-06-28", 27, 40, "June 28", ACT),
            ("mid", HEN3, "1243-06-30", 27, 40, "June 30", NOT_A_NOTE),
            ("note", HEN3, "1243-06-30", 27, 40, "June 30", NOTE)]
    db = _corpus(tmp_path, rows, volume_king=HEN3)
    cells, left = _note_range(db, _pages_for(*pages))
    whys = {c["slug"]: c["why"] for c in cells}
    assert set(whys) == {"act", "mid", "note"}
    assert whys["mid"].endswith(regnalturnover._WITH_ITS_NOTE)
    assert not any(left.values())


# ------------------------------------------------------------ not joined

def test_cancelled_inside_a_row_does_not_open_it(tmp_path):
    """The parser reads the act and this row as one entry, but the row does
    not open with the note: no join, and neither row is read."""
    db, pages = _note_corpus(
        tmp_path, after="Afterwards cancelled, mandate to him to the above"
        " effect.")
    cells, left = _note_range(db, pages)
    assert not cells
    assert _not_read(left) == {"act", "note"}


def test_a_word_that_only_begins_as_cancelled_is_no_note(tmp_path):
    db, pages = _note_corpus(
        tmp_path, after="Cancellation, Mandate to him to the above effect.")
    cells, left = _note_range(db, pages)
    assert not cells
    assert _not_read(left) == {"act", "note"}


def test_a_second_act_the_parser_reads_apart_leaves_both_rows_unread(
        tmp_path):
    """The guard: the row opens with a note word, but the parser reads the
    note with the act and the next act as an entry of its own, so the
    joined words are no reading of the page."""
    after = ("Vacated because otherwise entered below. Mandate to the sheriff"
             " of Kent to the same effect.")
    pages = _note_pages(after)
    parsed = [r["entry_text"] for r in _parse_pages(
        pages, IDENT, "hen3", split=True)]
    assert len(parsed) == 2 and f"{ACT} {after}" not in parsed
    rows = [("act", HEN3, "1243-06-28", 27, 40, "June 28", ACT),
            ("note", HEN3, "1243-06-28", 27, 40, "June 28", after)]
    db = _corpus(tmp_path, rows, volume_king=HEN3)
    cells, left = _note_range(db, _pages_for(*pages))
    assert not cells
    assert _not_read(left) == {"act", "note"}


def test_an_act_the_parser_reads_alone_is_not_read_with_the_row_after(
        tmp_path):
    """Where the page holds the act alone, the act is read by its own words
    and the row opening with `Cancelled` is read by nothing."""
    pages = [_page(40, 1242, "June 28.", text=ACT, head=RANGE)]
    rows = [("act", HEN3, "1243-06-28", 27, 40, "June 28", ACT),
            ("note", HEN3, "1243-06-28", 27, 40, "June 28", NOT_A_NOTE)]
    db = _corpus(tmp_path, rows, volume_king=HEN3)
    cells, left = _note_range(db, _pages_for(*pages))
    assert {c["slug"] for c in cells} == {"act"}
    assert regnalturnover._OPENS_WITH_ITS_NOTE not in cells[0]["why"]
    assert _not_read(left) == {"note"}


# ------------------------------------------------- the day pass's note

def test_the_day_and_place_passes_keep_only_a_note():
    """`only_a_note` is not widened: the day and place passes pair with it,
    and both gates survey the corpus with it."""
    assert not collapsedday.only_a_note(NOT_A_NOTE)
    rows = [{"slug": "act", "leaf": 40, "entry_order": 1, "entry_text": ACT},
            {"slug": "note", "leaf": 40, "entry_order": 2,
             "entry_text": NOT_A_NOTE}]
    assert collapsedday.notes_after(rows) == {}
    rows[1]["entry_text"] = NOTE
    assert collapsedday.notes_after(rows) == {"act": NOTE}


def test_what_opens_with_a_note():
    opens = regnalturnover._opens_with_a_note
    for text in (NOT_A_NOTE, NOTE, VACATED_AND_MORE, "(Cancelled.)",
                 "  Cancelled, Mandate to him.", "Canceled, Mandate to him.",
                 # more space than `\W{0,4}` takes: the row is stripped
                 "     Cancelled, Mandate to him.",
                 "Cancelled on payment of 40s. Mandate to him."):
        assert opens(text), text
    for text in ("Mandate to him to the above effect.",
                 "Afterwards cancelled, mandate to him.",
                 "Cancellation, Mandate to him.", "", "   ", None):
        assert not opens(text), text
