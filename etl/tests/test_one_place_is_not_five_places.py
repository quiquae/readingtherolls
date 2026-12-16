"""A place the rolls spell five ways is one place, and the corpus says so.

`scripts/places_that_are_one_place.py` finds them by a test that needs no
judgement about medieval spelling: **identical coordinates**. If the
geocoder resolved two records to the same point to six decimal places it
has already decided they are the same place; the duplicate is bookkeeping,
not geography.

Westminster is the case that matters. Four OCR misreadings --
Westminister, Wostminster, Wetminster, Wesminster -- all sit at
51.50098,-0.126143, byte-identical to the real record's coordinates, and
carry 144 entries that belong with its 182,931. All four are filed under
county "Greater London", created 1965, on a corpus that ends in 1509;
the register's "counties that did not exist" line is this fault wearing a
different label.

What is guarded here is the SORTING, because that is what went wrong when
the script was written and the failure was silent: the report put its own
worst example in the "probably fine" bucket.
"""
from __future__ import annotations

import difflib
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "places_one", os.path.join(ROOT, "scripts", "places_that_are_one_place.py"))
PL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PL)


def ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, PL._fold(a), PL._fold(b)).ratio()


ONE_NAME = [
    ("Westminster", "Westminister"), ("Westminster", "Wostminster"),
    ("Westminster", "Wetminster"), ("Westminster", "Wesminster"),
    ("Canterbury", "Centerbury"), ("Reading", "Heading"),
    ("Reading", "Beading"), ("Odiham", "Odibam"),
    ("Bridgnorth", "Bridgenorth"), ("Dunstable", "Dunstaple"),
]
TWO_NAMES = [
    ("Stratford", "Stony Stratford"), ("Windsor", "Windsor Park"),
    ("Newstead", "Newstead-in- Sherwood"), ("Battle", "Basingstoke"),
    ("Bristol", "Barton"),
]


@pytest.mark.parametrize("a,b", ONE_NAME)
def test_a_misreading_is_recognised_as_the_same_name(a, b):
    assert ratio(a, b) >= PL._NEAR, (
        f"{a!r}/{b!r} scores {ratio(a, b):.3f}, under the {PL._NEAR}"
        " threshold, so a plain OCR misreading would be filed as a"
        " different place needing human attention")


@pytest.mark.parametrize("a,b", TWO_NAMES)
def test_a_different_name_is_not_folded_in(a, b):
    """Below the line on purpose. `Battle`/`Basingstoke` are seventy miles
    apart and share a coordinate, which is a geocoding fault worth seeing;
    `Newstead-in-Sherwood` may well be the same place but it is a different
    NAME, and that is a judgement, not a misreading."""
    assert ratio(a, b) < PL._NEAR, (
        f"{a!r}/{b!r} scores {ratio(a, b):.3f} and would be folded in"
        " silently")


def test_the_two_populations_do_not_touch():
    """The claim the threshold rests on. If a later corpus closes this gap
    the rule needs rethinking, and this says so rather than letting a
    number quietly decide."""
    lo = min(ratio(a, b) for a, b in ONE_NAME)
    hi = max(ratio(a, b) for a, b in TWO_NAMES)
    assert hi < PL._NEAR <= lo, (
        f"the populations overlap: quietest misreading {lo:.3f},"
        f" loudest different name {hi:.3f}, threshold {PL._NEAR}")


def test_vowels_are_not_stripped():
    """The regression. Stripping vowels to make OCR noise fall away
    destroyed short names instead: Odiham/Odibam became `dhm` vs `dbm`,
    scored 0.67, and was filed as two places."""
    assert PL._fold("Odiham") == "odiham"
    assert ratio("Odiham", "Odibam") >= PL._NEAR


def test_punctuation_does_not_make_a_second_place():
    """Two King's Cliffe records differ only by a curly apostrophe, and
    carry two different counties -- one of them North Northamptonshire,
    created 2021."""
    assert PL._fold("King’s Cliffe") == PL._fold("King's Cliffe")


def test_the_ceiling_is_the_measurement_and_not_a_round_number():
    """46 surplus records measured 2026-09-26. A ceiling far above the
    measurement tolerates a doubling; one at exactly the measurement fails
    on noise."""
    assert 46 <= PL.CEILING <= 60, (
        f"CEILING is {PL.CEILING} against 46 measured; it should sit just"
        " above the measurement so a real regression is caught")
