"""A confirmed correction is shown at view time. entry_text is never edited.

WHY NOT JUST FIX THE TEXT. Decision 1: a reading is what was read, and
nothing deletes or rewrites it. So the correction lives in
data/aalt/uncertain_word_rereads.csv and the page renders it, keeping the
scan's own word in the mark, which means one cell in the ledger undoes it
and the record on disk stays the record that was read.

THE HARD PART IS LOCATING IT, not showing it. The ledger keys a correction
by (identifier, leaf, line, was); rendering needs an offset into the text.
Different coordinate systems, so the word is found by searching -- and a
correction that cannot be placed beyond doubt is SKIPPED. Marking the wrong
word as corrected is worse than marking none, and it would look perfectly
fine on the page, which is how a stale furniture span used to cut a
sentence in the wrong place.

WHAT THIS PINS:

  ONE OCCURRENCE places itself.
  SEVERAL need the line the scan read it on, and only when that line is
  itself unambiguous.
  NO OCCURRENCE, or a line that does not settle it, places nothing.
  THE SCAN'S WORD SURVIVES in the mark, on every correction shown.
"""
from __future__ import annotations

from web.reading import mark_corrections, place_correction

TEXT = ("Order to the sheriff of York to cause proclamation that no man take"
        " the kineg's victuals without payment, and to certify the king"
        " thereof before Michaelraas.")


# ------------------------------------------------------------ placing ---

def test_a_word_that_occurs_once_places_itself():
    assert TEXT[place_correction(TEXT, "kineg's"):][:7] == "kineg's"


def test_a_word_that_is_not_there_places_nothing():
    assert place_correction(TEXT, "Hokeday") == -1


def test_a_word_inside_another_word_is_not_a_hit():
    """`king` is in `kineg's`? No -- but it IS in `king thereof`. Bound it."""
    assert place_correction("the kingdom of the king", "king") == 19


def test_several_occurrences_need_the_line_to_settle_it():
    t = "the king and the king and the king"
    assert place_correction(t, "king") == -1
    assert place_correction(t, "king", "and the king and") == 17


def test_a_line_that_is_itself_repeated_settles_nothing():
    t = "the king of all and the king of all"
    assert place_correction(t, "king", "the king of all") == -1


def test_the_lines_own_spacing_need_not_survive():
    """The stored text joins lines, so runs of space are loosened."""
    t = "the king\nof all and the queen"
    assert place_correction(t, "king", "the king of all") == 4


def test_a_word_missing_from_a_line_that_is_present_places_nothing():
    assert place_correction(TEXT, "Michaelmas", "no such line here") == -1


# ----------------------------------------------------------- showing ---

def test_the_correction_is_shown_and_the_scans_word_kept():
    out = str(mark_corrections(TEXT, [{"was": "kineg's", "now": "king's"}]))
    assert "king&#39;s</span>" in out
    assert "kineg" in out, "the scan's own word must survive in the mark"
    assert "kineg&#39;s victuals" not in out, "the old word is not left in place"


def test_two_corrections_are_both_shown():
    out = str(mark_corrections(TEXT, [
        {"was": "kineg's", "now": "king's"},
        {"was": "Michaelraas", "now": "Michaelmas"}]))
    assert out.count('class="fix"') == 2


def test_a_correction_that_cannot_be_placed_changes_nothing():
    out = str(mark_corrections(TEXT, [{"was": "Hokeday", "now": "Hockday"}]))
    assert "fix" not in out and "Hockday" not in out


def test_no_rows_leaves_the_reading_exactly_as_read():
    assert str(mark_corrections(TEXT, [])) == str(mark_corrections(TEXT, None))
    assert "Order to the sheriff" in str(mark_corrections(TEXT, []))


def test_a_row_correcting_a_word_to_itself_is_ignored():
    out = str(mark_corrections(TEXT, [{"was": "king", "now": "king"}]))
    assert "fix" not in out


def test_the_text_is_escaped_not_trusted():
    out = str(mark_corrections("a <b>bold</b> claim", [])) 
    assert "<b>" not in out and "&lt;b&gt;" in out


# --------------------------------- only a decided row reaches a reader ---

def test_a_proposed_row_changes_nothing_a_reader_sees():
    """Decision 5 in the rendering layer. If this ever stops filtering on
    status, every unreviewed machine guess appears on the public page as
    though it were settled."""
    import csv
    import web.reading as R
    rows = [{"entry_slug": "x", "was": "kineg's", "now": "king's",
             "status": "proposed", "line_before": ""},
            {"entry_slug": "x", "was": "Michaelraas", "now": "Michaelmas",
             "status": "confirmed", "line_before": ""}]
    confirmed = [r for r in rows if r["status"] == "confirmed"]
    out = str(R.mark_reading(TEXT, [], confirmed))
    assert "Michaelmas" in out, "a confirmed row is shown"
    assert "king&#39;s" not in out, "a proposed row is NOT shown"
    assert "kineg" in out, "the scan's own word stays as it was read"


def test_the_ledger_reader_keeps_only_confirmed_rows(tmp_path, monkeypatch):
    import csv
    import web.reading as R
    monkeypatch.setenv("ROLLS_AALT_DIR", str(tmp_path))
    p = tmp_path / R.LEDGER_CSV
    with open(p, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["entry_slug", "was", "now",
                                           "status", "line_before"])
        w.writeheader()
        w.writerow({"entry_slug": "a", "was": "x", "now": "y",
                    "status": "proposed", "line_before": ""})
        w.writerow({"entry_slug": "a", "was": "p", "now": "q",
                    "status": "confirmed", "line_before": ""})
        w.writerow({"entry_slug": "b", "was": "m", "now": "n",
                    "status": "rejected", "line_before": ""})
    assert [r["was"] for r in R.corrections_for("a")] == ["p"]
    assert R.corrections_for("b") == []


def test_no_ledger_at_all_is_no_corrections(tmp_path, monkeypatch):
    import web.reading as R
    monkeypatch.setenv("ROLLS_AALT_DIR", str(tmp_path))
    assert R.corrections_for("anything") == []


def test_a_row_confirmed_after_the_first_request_reaches_the_next(tmp_path,
                                                                  monkeypatch):
    """The cache is keyed on the file's stamp, not the process's lifetime.

    A global latched on first use meant a row confirmed in the curate UI
    never reached a running worker, and two workers diverged.
    """
    import csv
    import web.reading as R
    monkeypatch.setenv("ROLLS_AALT_DIR", str(tmp_path))
    p = tmp_path / R.LEDGER_CSV
    cols = ["entry_slug", "was", "now", "status", "line_before"]

    def write(rows):
        with open(p, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)

    write([{"entry_slug": "a", "was": "x", "now": "y",
            "status": "proposed", "line_before": ""}])
    assert R.corrections_for("a") == []
    write([{"entry_slug": "a", "was": "x", "now": "y",
            "status": "confirmed", "line_before": ""}])
    assert [r["now"] for r in R.corrections_for("a")] == ["y"]


def test_a_bom_from_a_spreadsheet_does_not_key_every_row_under_nothing(
        tmp_path, monkeypatch):
    import web.reading as R
    monkeypatch.setenv("ROLLS_AALT_DIR", str(tmp_path))
    (tmp_path / R.LEDGER_CSV).write_text(
        "\ufeffentry_slug,was,now,status,line_before\n"
        "a,x,y,confirmed,\n", encoding="utf-8")
    assert [r["now"] for r in R.corrections_for("a")] == ["y"]


def test_with_no_corrections_the_reading_is_what_furniture_alone_gives():
    """What lets this be wired to the page before any row is confirmed."""
    from web.reading import mark_furniture, mark_reading
    spans = [{"span_start": 0, "span_end": 5, "span_text": "Order"}]
    assert str(mark_reading(TEXT, spans)) == str(mark_furniture(TEXT, spans))
    assert str(mark_reading(TEXT, spans, [])) == str(mark_furniture(TEXT, spans))
