"""A Latin writ is not an unidentified act; the English rules never applied.

`etl.itemtypes`' rules are English calendar formulas matched
case-sensitively -- "Pardon to", "Grant to", "Mandate to". A Latin
original cannot match one, so it fell through to "other" and the site
printed **Unclassified** over it. That word claims the edition looked and
could not tell. It never looked: the vocabulary was the wrong language.

Measured on the served corpus 2026-10-24: **55,819 of the 73,304 entries
in Latin volumes (76.1%) were typed "other"**, 35% of every unclassified
entry in the corpus, and "other" is the largest act type on /viz. The one
Latin rule in the taxonomy catches only `De|Pro|Rex|Quia|Cum|Sciatis`.

The load-bearing direction is the second test: the language must only ever
decide a FALL-THROUGH. If it could override a rule that matched, every
Latin volume's English-formula acts would lose their real type.
"""
from __future__ import annotations

import pytest

from etl.itemtypes import TYPE_LABELS, classify


LATIN_FALLTHROUGH = "Henricus dei gratia rex Anglie ballivis suis salutem."


def test_a_latin_volumes_fallthrough_is_latin():
    code, source = classify(LATIN_FALLTHROUGH, None, language="latin")
    assert code == "latin"
    assert source == "volume-language"


def test_language_never_overrides_a_rule_that_matched():
    """THE LOAD-BEARING ONE. A Latin volume still prints English-formula
    acts, and they must keep the type the formula gives them. If this ever
    returns 'latin' the change has stopped being a fall-through and become
    a blanket relabel of 73,304 entries."""
    code, source = classify("Pardon to John de Bray for the death of...",
                            None, language="latin")
    assert code == "pardon", f"a matched formula was overridden: {code}"
    assert source != "volume-language"


def test_an_english_volume_still_falls_through_to_other():
    code, source = classify(LATIN_FALLTHROUGH, None, language="english")
    assert (code, source) == ("other", "default")


def test_a_mixed_volume_is_deliberately_left_alone():
    """A mixed volume holds both languages, so failing the English rules
    there is weak evidence. Its 1,856 fall-throughs stay 'other' until
    something reads the entry itself."""
    code, source = classify(LATIN_FALLTHROUGH, None, language="mixed")
    assert (code, source) == ("other", "default")


@pytest.mark.parametrize("lang", [None, "", "Unknown"])
def test_an_unknown_language_changes_nothing(lang):
    """Backwards compatibility: every existing caller passes no language
    and must get exactly what it got before."""
    assert classify(LATIN_FALLTHROUGH, None, language=lang) == ("other", "default")


def test_the_old_callers_two_argument_form_still_works():
    assert classify(LATIN_FALLTHROUGH, None) == ("other", "default")


def test_the_case_is_folded_so_LATIN_counts():
    assert classify(LATIN_FALLTHROUGH, None, language="LATIN")[0] == "latin"


def test_the_six_word_rule_still_answers_first_and_says_formula():
    """`Sciatis quod...` was already typed by the line-initial rule. It must
    keep source 'formula', or the two mechanisms have been conflated and
    the measurement of what the new one reaches is wrong."""
    code, source = classify("Sciatis quod dedimus et concessimus...", None,
                            language="latin")
    assert code == "latin"
    assert source == "formula"


def test_the_type_code_is_one_the_taxonomy_already_publishes():
    """Not a new code: 'latin' already has a label, so every page, facet
    and etype= filter already knows how to show it."""
    assert TYPE_LABELS["latin"] == "Latin act"


def test_inheritance_still_outranks_the_language():
    """'The like' inherits its antecedent even in a Latin volume."""
    code, source = classify("The like to the same for...", "grant",
                            language="latin")
    assert (code, source) == ("grant", "inherited")
