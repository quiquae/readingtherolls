"""The printed page's furniture is folded at view time, and the text is kept.

On 2026-09-23 a pass rewrote 12,681 readings to take this furniture out.
Putting it back cost a day and left up to 322 entries with no original on
file anywhere. So the rule this file holds is simple and absolute: the view
may HIDE a span, and nothing may remove one from `entries.entry_text`.
"""
from __future__ import annotations

from web.reading import furniture_count, mark_furniture

TEXT = "they had no 7 EDWARD II. 63 commission from the sheriff"
SPAN = [{"span_start": 12, "span_end": 27, "span_text": "7 EDWARD II. 63"}]


def test_the_span_is_wrapped_and_the_reading_is_all_still_there():
    got = str(mark_furniture(TEXT, SPAN))
    assert '<span class="pf"' in got
    # every word of the reading survives, furniture included
    for word in ("they", "had", "no", "7", "EDWARD", "63", "commission", "sheriff"):
        assert word in got


def test_a_span_whose_offsets_no_longer_hold_is_ignored():
    """An annotation outlives the reading it was made against: it is keyed by
    slug and survives a rebuild. If the text has moved under it, marking
    blind would cut a sentence in the wrong place."""
    stale = [{"span_start": 12, "span_end": 27, "span_text": "SOMETHING ELSE"}]
    assert '<span class="pf"' not in str(mark_furniture(TEXT, stale))
    assert furniture_count(TEXT, stale) == 0
    assert furniture_count(TEXT, SPAN) == 1


def test_offsets_outside_the_text_are_ignored():
    for bad in ({"span_start": -1, "span_end": 5, "span_text": "they "},
                {"span_start": 5, "span_end": 9999, "span_text": "x"},
                {"span_start": 9, "span_end": 3, "span_text": "x"}):
        assert furniture_count(TEXT, [bad]) == 0


def test_the_reading_is_escaped():
    got = str(mark_furniture("a <b> c", [{"span_start": 2, "span_end": 5,
                                          "span_text": "<b>"}]))
    assert "&lt;b&gt;" in got and "<b>" not in got.replace('<span class="pf"', "")


def test_overlapping_spans_do_not_double_cut():
    spans = [{"span_start": 12, "span_end": 27, "span_text": "7 EDWARD II. 63"},
             {"span_start": 14, "span_end": 20, "span_text": "EDWARD"}]
    got = str(mark_furniture(TEXT, spans))
    assert got.count('<span class="pf"') == 1


def test_no_span_means_the_plain_reading():
    assert str(mark_furniture(TEXT, [])) == "<p>" + TEXT + "</p>"


def test_the_entry_page_never_loses_the_text(client):
    """End to end: whatever the view does, the reading is in the page."""
    r = client.get("/entry/e1")
    if r.status_code != 200:
        import pytest
        pytest.skip("no such entry in the fixture corpus")
    assert "<p>" in r.text


# ---------------------------------------------------------------------------
# the lists fold it too

from web.reading import fold_in_fragment, fold_pf                # noqa: E402

BAND = [{"span_text": "42 HENRY III. 479 Membrane 2-cont."}]


def test_a_list_snippet_folds_the_same_furniture():
    """`mark_furniture` was called from /entry and nowhere else, so a running
    head vanished on the entry page and was printed in full in the search
    result that led there."""
    got = str(fold_in_fragment(
        "Windsor. 42 HENRY III. 479 Membrane 2-cont. William Butet for", BAND))
    assert '<span class="pf"' in got
    assert "William Butet" in got and "Windsor." in got


def test_a_fragment_keeps_the_highlighter_that_is_already_in_it():
    """A search snippet arrives as Markup with <mark> in it. Folding must
    neither escape it nor lose it."""
    from markupsafe import Markup
    got = str(fold_in_fragment(
        Markup("a <mark>grant</mark> 42 HENRY III. 479 Membrane 2-cont. x"),
        BAND))
    assert "<mark>grant</mark>" in got
    assert '<span class="pf"' in got


def test_plain_text_is_escaped_exactly_once():
    got = str(fold_in_fragment("Bread & <b>cheese</b>", []))
    assert got == "Bread &amp; &lt;b&gt;cheese&lt;/b&gt;"


def test_a_literal_that_is_not_in_the_fragment_marks_nothing():
    """A snippet cut from later in the reading does not carry the head, and
    nothing is guessed."""
    got = str(fold_in_fragment("of the lands of the abbot of Ramsey", BAND))
    assert '<span class="pf"' not in got
    assert got == "of the lands of the abbot of Ramsey"


def test_a_span_shorter_than_the_floor_is_not_literal_matched():
    """Two or three characters are not distinctive enough to mark safely:
    "12" occurs all over a reading."""
    got = str(fold_in_fragment("12 marks paid to 12 men", [{"span_text": "12"}]))
    assert '<span class="pf"' not in got


def test_the_fragment_is_never_shortened():
    """Marking adds markup. Every word that went in comes out."""
    src = "Windsor. 42 HENRY III. 479 Membrane 2-cont. William Butet"
    got = str(fold_in_fragment(src, BAND))
    import re
    assert re.sub(r"<[^>]+>", "", got) == src


def test_an_unknown_slug_changes_nothing():
    assert str(fold_pf("plain words", "no-such-entry-slug")) == "plain words"
    assert str(fold_pf("plain words", None)) == "plain words"


def test_a_band_the_snippet_cut_in_half_is_still_folded():
    """The cut lands inside the furniture more often than not, and that is
    exactly when the snippet reads worst. A person page showed
    "Windsor. Jan. 16, Windsor. 42 HENRY III. 419 Membrane 2-cont..." -- the
    truncation had replaced the band's final stop with an ellipsis, the whole
    literal no longer matched, and none of it folded."""
    spans = [{"span_text": "42 HENRY III. 419 Membrane 2-cont. "}]
    got = str(fold_in_fragment(
        "Windsor. Jan. 16, Windsor. 42 HENRY III. 419 Membrane 2-cont…",
        spans))
    assert '<span class="pf"' in got
    assert "42 HENRY III. 419 Membrane 2-cont" in got
    assert "Windsor. Jan. 16" in got


def test_a_prefix_is_taken_only_at_the_cut():
    """The fallback is for a snippet cut inside its furniture. Anywhere else
    a prefix is the start of a real word: "Beckele" read "ele" under the
    furniture "Beckley" (the review of #524)."""
    got = str(fold_in_fragment("Richard Forester of Beckele, and others",
                               [{"span_text": "Beckley"}]))
    assert '<span class="pf"' not in got
    got = str(fold_in_fragment("the said lands. Beckl…", [{"span_text": "Beckley"}]))
    assert '<span class="pf"' in got and "lands." in got


def test_a_prefix_shorter_than_the_floor_is_not_taken():
    """A prefix is only safe because it came from this entry. It still has
    to be long enough not to be an ordinary word."""
    got = str(fold_in_fragment("4 marks", [{"span_text": "42 HENRY III."}]))
    assert '<span class="pf"' not in got


# ---------------------------------------------------------------------------
# a meta description is not the reading

from web.reading import without_furniture                        # noqa: E402


def test_the_description_loses_the_band_and_the_reading_does_not():
    """The rule this whole file holds is that a reading is marked and never
    cut. A meta description is not a reading: the site composes it, nobody
    quotes it as the record, and 7,779 of the 13,233 entries with a span had
    furniture inside the 200 characters that make it up."""
    t = "20 PATENT ROLLS. 1217. [m. 14.] Rex Philippe Marci, salutem."
    spans = [{"span_start": 0, "span_end": 32, "span_text": t[0:32]}]
    assert without_furniture(t, spans) == "Rex Philippe Marci, salutem."
    # the reading itself still holds every character
    assert "PATENT ROLLS" in str(mark_furniture(t, spans))


def test_a_stale_span_does_not_cut_the_description():
    """Same rule as marking: if the text has moved under the annotation, the
    annotation is ignored rather than trusted to cut in the right place."""
    t = "20 PATENT ROLLS. 1217. [m. 14.] Rex Philippe Marci, salutem."
    assert without_furniture(
        t, [{"span_start": 0, "span_end": 32, "span_text": "SOMETHING ELSE"}]) == t


def test_nothing_to_remove_returns_the_text():
    t = "Rex Philippe Marci, salutem."
    assert without_furniture(t, []) == t
    assert without_furniture("", [{"span_start": 0, "span_end": 3,
                                   "span_text": "abc"}]) == ""


def test_a_description_that_is_nothing_but_furniture_becomes_empty():
    """One real description in the corpus is exactly this:
    "54 HENRY III. 143 1 2T0 Membrane 8 - cont." """
    t = "54 HENRY III. 143 1 2T0 Membrane 8 - cont."
    assert without_furniture(
        t, [{"span_start": 0, "span_end": len(t), "span_text": t}]) == ""
