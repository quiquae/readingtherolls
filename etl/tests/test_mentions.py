"""The mention layer's guarantees, held without a corpus.

These are the invariants that, when broken before, produced 761,505 false
facts and a corpus in which 38% of "dates" were churches. Each is checkable on
a handful of strings, which is the point: the expensive properties are pinned
by cheap tests.
"""
from etl.mentions import (locate, unminable, whose, _DATE_RE, _SUM_RE,
                          OVERSIZE_ACT_CHARS)


# --- locate: the offset is the truth, and it never lies about position -------

def test_longest_name_wins_over_its_own_forename():
    """'John de Grey' must not be read as the person 'John'. The longer surface
    claims its characters first, so the shorter cannot."""
    got = locate("grant to John de Grey", [("John de Grey", 1), ("John", 2)])
    assert got == [(9, 21, "John de Grey", 1)]


def test_a_name_is_not_matched_inside_a_longer_word():
    assert locate("Robert Elyot of Ely", [("Ely", 9)]) == [(16, 19, "Ely", 9)]


def test_matching_is_case_insensitive_but_the_surface_keeps_its_case():
    """A fifth of the corpus writes names in full-capital rubric headings."""
    got = locate("ADAM DE ASSHEFORD, knight", [("Adam de Assheford", 7)])
    assert got == [(0, 17, "ADAM DE ASSHEFORD", 7)]


def test_every_offset_points_at_the_reported_surface():
    text = "to Hugh and to Hugh le Despenser the younger"
    for start, end, surface, _ in locate(text, [("Hugh le Despenser", 5), ("Hugh", 6)]):
        assert text[start:end] == surface


# --- unminable: the giants are caught, ordinary long entries are not ---------

def test_an_oversize_act_is_quarantined():
    assert unminable("x" * (OVERSIZE_ACT_CHARS + 1)) == "oversize"


def test_a_normal_entry_is_never_quarantined():
    assert unminable("Grant to John de Grey of the manor of Wath.") is None


def test_a_fused_runaway_is_caught_by_its_many_openings():
    fused = " ".join(["Pardon to John. Grant to William. Mandate to the sheriff."] * 90)
    assert len(fused) > 4000 and unminable(fused) == "fused"


# --- dates: a saint is a date only inside a temporal frame -------------------

def test_a_fixed_feast_is_a_date():
    assert _DATE_RE.search("at Michaelmas next")


def test_a_framed_saint_is_a_date():
    assert _DATE_RE.search("the feast of St. Peter")
    assert _DATE_RE.search("the morrow of St. Hilary")


def test_a_bare_saint_place_is_not_a_date():
    """St. Mary is a church 10,010 times; the bare name must not read as a day."""
    for church in ("church of St. Mary", "hospital of St. John",
                   "parish of St. Clement", "St. Omer"):
        assert not _DATE_RE.search(church), church


# --- sums --------------------------------------------------------------------

def test_a_sum_is_found_however_the_clerk_abbreviates_it():
    for money in ("40 marks", "100l.", "20s.", "8d.", "1,000 pounds"):
        assert _SUM_RE.search(money), money


# --- whose: binding widens without ever attaching to the wrong person --------

def test_binding_drops_leading_words_until_a_name_folds():
    here = {"adamdebrome": 42}  # keys are fold_name output: no spaces
    assert whose("Presentation of Adam de Brome", here) == 42


def test_binding_returns_none_when_no_word_names_anyone_here():
    """A misreading matches nobody in the entry and is discarded, never
    attached to whoever else is present. This is the 761,505-fact guard."""
    here = {"johndegrey": 7}
    assert whose("William de Wath", here) is None
