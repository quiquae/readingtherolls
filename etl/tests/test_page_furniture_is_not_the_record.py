"""What may be cut out of an entry, and what may never be.

Every case here is a real string from the served corpus, or the narrowest
change to one that turns it from furniture into record. The module's whole
claim is that CAPITALS separate a running head from a date, and these hold it
to that: a date, a regnal year in a sentence, and a sum of money all have to
come through untouched, because cutting one of them damages a reading and
this project's first rule is fidelity to the rolls.
"""
from __future__ import annotations

import pytest

from etl.pagefurniture import bands, page_in, strip


# ---------------------------------------------------------------- it must cut

CUTS = [
    # the mid-sentence case: an entry that ran onto the next page
    ("notwithstanding that they had no 7 EDWARD II. 63 commission from the sheriff",
     "notwithstanding that they had no commission from the sheriff"),
    # the head-of-entry case: the entry starts a page
    ("Westminster. 95 HENRY III. 7 Membrane 22—cont. William Butet for Michaelmas",
     "Westminster. William Butet for Michaelmas"),
    # year, head, page, then the Latin rubric of the entry
    ("Teste ut supra. 1246. 30 HENRY III. 427 De capis faciendis.",
     "Teste ut supra. De capis faciendis."),
    # the Patent Rolls print a part number in the head
    ("for his life. By p.s, 28 EDWARD III.—PART II. 107 1354. Membrane 6—cont. and so",
     "for his life. By p.s, and so"),
    # the head alone, no page number beside it
    ("nominating John son of William de Saundeby his attorney for two years. EDWARD I.",
     "nominating John son of William de Saundeby his attorney for two years."),
    # OCR mangles "cont." in a dozen ways and it is still furniture
    ("and cancelled. EDWARD I. 261 co7it. Pardon to Simon de Eve",
     "and cancelled. Pardon to Simon de Eve"),
]


@pytest.mark.parametrize("before,after", CUTS)
def test_the_furniture_comes_out_and_the_sentence_closes_up(before, after):
    got, cut = strip(before)
    assert cut, f"nothing was cut from {before!r}"
    assert got == after


# ------------------------------------------------------------ it must NOT cut

KEEPS = [
    # THE CASE THE WHOLE MODULE TURNS ON. A date is written "4 Edward I.",
    # a running head "4 EDWARD I.". Lower case means it is the record.
    "On Monday, 20 January, 4 Edward I. at Winchester, having had a view of account",
    "Whereas on 13 November, 7 Edward I. the king granted to Robert son of John",
    "for a year from Wednesday after Hilary, 1 Edward I. in accordance with a form",
    # a sum of money directly after a head that HAS already been cut: an
    # earlier version ate this, turning "600 marks" into nothing
    "he paid the king 600 marks for the issues of the new custom",
    # ordinary prose with numbers in it
    "to the value of 50l. yearly out of wards or escheats, and 24 marks for 400 fowls",
    # a place name in ordinary English, which the margin rule must not touch
    "for the abbot of Westminster, going beyond seas on the king's service",
]


@pytest.mark.parametrize("text", KEEPS)
def test_a_reading_is_never_cut(text):
    got, cut = strip(text)
    assert cut == [], f"cut {cut!r} out of a reading"
    assert got == text


def test_a_lower_case_reign_and_an_upper_case_one_are_told_apart():
    """The same words, the only difference being the capitals."""
    date = "granted on 3 February, 12 Edward III. to the burgesses"
    head = "granted on 3 February, 12 EDWARD III. to the burgesses"
    assert strip(date)[1] == []
    assert strip(head)[1] != []


# ------------------------------------------------------- reading the band

def test_the_page_is_the_number_after_the_reign_not_the_regnal_year():
    """In "7 EDWARD II. 63" the 7 is the regnal year and 63 is the page. A
    first version read them the other way round and scored 1.1% against the
    stored page_number."""
    assert page_in("7 EDWARD II. 63") == 63
    assert page_in("95 HENRY III. 7") == 7
    assert page_in("28 EDWARD III.—PART II. 107") == 107
    assert page_in("EDWARD I.") is None


def test_an_entry_that_is_nothing_but_a_band_empties_rather_than_half_survives():
    """These are reported and left alone, never deleted, but the stripper
    must recognise that nothing of the record is left."""
    got, cut = strip("35 HENRY III. 327 Membrane 15—cont.")
    assert cut and got == ""


def test_two_bands_in_one_entry_are_both_found():
    t = ("first part of the entry 3 EDWARD I. 129 and the middle of it "
         "4 EDWARD I. 130 and the end")
    got, cut = strip(t)
    assert len(cut) == 2
    assert got == "first part of the entry and the middle of it and the end"


def test_bands_reports_spans_inside_the_text():
    t = "abc 7 EDWARD II. 63 def"
    (s, e, got), = bands(t)
    assert t[s:e].strip() == "7 EDWARD II. 63"
    assert got.strip() == "7 EDWARD II. 63"


# ---------------------------------------------------------------------------
# the leading page number, checked against what the corpus already recorded

from etl.pagefurniture import leading_page                       # noqa: E402


def test_a_reading_that_opens_with_its_own_page_number():
    """The case that found this: /entry/close-...-01071 opened ". 231 To
    Lambert de Trikingham" while its citation read "m. 22, p. 231"."""
    t = ". 231 To Lambert de Trikingham and John Biroun, guardians"
    got = leading_page(t, "231")
    assert got is not None
    assert t[got[0]:got[1]] == ". 231 "
    assert t[got[1]:].startswith("To Lambert")


def test_a_number_that_is_not_the_page_is_left_alone():
    """This rule checks; it does not guess. A reading opening on some other
    number is not furniture as far as this is concerned."""
    assert leading_page(". 47 The like to the bishop", "231") is None


def test_only_the_leading_number_is_taken():
    """"147" appears twice and only the first is the page: the second is
    money."""
    t = ". 147 castle about the Nativity of St. Mary, and 147. 6s. 8d. expended"
    got = leading_page(t, "147")
    assert got is not None and got[1] < t.index("6s.")
    assert "6s." in t[got[1]:]


def test_no_page_number_recorded_means_no_proposal():
    assert leading_page(". 231 To Lambert", None) is None
    assert leading_page(". 231 To Lambert", "") is None


def test_leading_zeros_do_not_defeat_the_match():
    assert leading_page("0231 To Lambert", "231") is not None
    assert leading_page("231 To Lambert", "0231") is not None


def test_a_number_that_is_the_whole_reading_is_not_touched():
    """The regex needs something after the number, so a reading that is only
    a number is left for a human rather than blanked."""
    assert leading_page("231", "231") is None
    assert leading_page(". 231 ", "231") is None


def test_the_reading_is_never_shortened_by_this():
    """The span is an annotation. Nothing here returns text."""
    t = ". 231 To Lambert"
    got = leading_page(t, "231")
    assert t[got[0]:got[1]] + t[got[1]:] == t


# ---------------------------------------------------------------------------
# the other running head: the series, not the reign

from etl.pagefurniture import series_band                         # noqa: E402


def test_a_series_running_head_is_furniture():
    """/place/westminster opened several readings on one of these. `bands()`
    anchors on a reign in capitals and never saw it."""
    t = "20 PATENT ROLLS. 1217. [m. 14.] Rex Philippe Marci, salutem."
    got = series_band(t)
    assert got is not None
    assert t[got[0]:got[1]] == "20 PATENT ROLLS. 1217. [m. 14.] "
    assert t[got[1]:].startswith("Rex Philippe")


def test_the_page_number_is_optional_in_the_band():
    t = "PATENT ROLLS. 1216. [m. 16.] j^ex Philippo Marci"
    got = series_band(t)
    assert got is not None and t[got[1]:].startswith("j^ex")


def test_the_whole_band_is_required():
    """`page_number` is NULL for every one of these, so the cross-check
    `leading_page` relies on is not available and the pattern carries the
    proof alone. Matching "PATENT ROLLS" by itself finds 110 and would be an
    inference; the full band finds 64 and is a reading of the page."""
    for partial in ("PATENT ROLLS. Rex Philippe Marci, salutem.",
                    "20 PATENT ROLLS. 1217. Rex Philippe Marci",
                    "PATENT ROLLS 1217 m 14 Rex Philippe"):
        assert series_band(partial) is None, partial


def test_prose_about_the_rolls_is_not_a_band():
    """Lower case is prose. The signal here, as everywhere in this file, is
    capitals."""
    assert series_band("The patent rolls of 1217 record that...") is None
    assert series_band("Rex Philippe Marci, vicecomiti Notingehamie") is None


def test_a_band_that_is_the_whole_entry_is_left_alone():
    """The house rule: an entry that is nothing but furniture is reported,
    never blanked. Marking the whole of it would leave an empty reading."""
    assert series_band("20 PATENT ROLLS. 1217. [m. 14.] ") is None


def test_the_reading_keeps_every_character():
    t = "82 PATENT ROLLS. 1217. [m. 12.] Rex omnibus presentes inspecturis"
    a, b, _ = series_band(t)
    assert t[:a] + t[a:b] + t[b:] == t
