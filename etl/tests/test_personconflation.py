"""The guards that make the conflation verdict honest.

Every case here is taken from a real failure measured on the served corpus.
"""
from etl.personconflation import (QUALIFIER_RE, canon, distinct_epithets,
                                  substantive)

FORENAMES = {"henry", "john", "william", "thomas", "richard"}


# --- the editors' distinguishers ------------------------------------------

def test_a_truncated_description_is_not_an_epithet():
    """28.5% of index descriptions lose their object at the preposition.
    "Hugh le Despenser (? son of)" is worse than saying nothing."""
    assert substantive("son of", FORENAMES) is None
    assert substantive("wife of", FORENAMES) is None
    assert substantive("bishop of", FORENAMES) is None
    assert substantive("county of", FORENAMES) is None


def test_a_real_epithet_survives():
    assert substantive("earl of Winchester", FORENAMES) == "earl of winchester"
    assert substantive("of Codnor", FORENAMES) == "of codnor"
    assert substantive("the younger", FORENAMES) == "the younger"
    assert substantive("knight", FORENAMES) == "knight"


def test_the_index_nests_so_a_relative_cannot_label_the_headword():
    """Under "Despenser, Hugh le" the editors also index his family. "his son"
    describes a DIFFERENT man, so it cannot distinguish Hugh from Hugh."""
    assert substantive("his son", FORENAMES) is None
    assert substantive("her husband", FORENAMES) is None
    assert substantive("and Joan his wife", FORENAMES) is None
    assert substantive("widow of Hugh le, the younger", FORENAMES) is None


def test_a_patronym_is_kept_because_it_names_which_man():
    """"son of Ivo, of York" is exactly how the editors tell one John de Gray
    from another — unlike a bare "son of", it names somebody."""
    assert substantive("son of Ivo, of York", FORENAMES) == "son of ivo, of york"


def test_ocr_junk_and_bare_forenames_are_not_epithets():
    assert substantive("$", FORENAMES) is None
    assert substantive("b", FORENAMES) is None
    assert substantive("Huzh le, earl of Winchester—cont", FORENAMES) is None
    assert substantive("john", FORENAMES) is None
    assert substantive("manor", FORENAMES) is None


# --- counting epithets must count MEN, not scans --------------------------

def test_a_doubled_column_is_one_epithet():
    assert canon("earl of surrey, earl of surrey, )") == "earl of surrey"


def test_late_marks_a_dead_man_not_a_different_office():
    assert canon("late earl of Surrey") == canon("earl of Surrey")


def test_the_longest_reading_is_the_label():
    """A reader can use "earl of Surrey"; bare "earl" tells them nothing. The
    two are one man, and the informative form is the one to print."""
    got = distinct_epithets({"earl": 3, "earl of surrey": 1, "clerk": 2})
    assert "earl of surrey" in got and "earl" not in got
    assert "clerk" in got


def test_wreckage_is_dropped_before_it_can_be_counted():
    got = distinct_epithets({"earl of ; wassand": 2, "coroner": 1})
    assert got == ["coroner"]


# --- the clerk's own disambiguation ---------------------------------------

def test_the_clerk_pattern_reads_a_named_man():
    m = QUALIFIER_RE.search("nominating James de Watenhull the elder and "
                            "James de Watenhull the younger as her attorneys")
    assert m and m.group(1) == "James de Watenhull" and m.group(2) == "elder"


def test_the_pattern_reads_a_two_word_name():
    m = QUALIFIER_RE.search("for John Bovy the elder, of Kent")
    assert m and m.group(1) == "John Bovy"


def test_a_bare_forename_matches_the_pattern_and_must_be_guarded_elsewhere():
    """The regex cannot tell "Henry, the elder" from a surname, which is why
    clerk_distinguished() drops single-word names against the forename list.
    Measured: 998 such matches, and the worst sat 384,000 characters apart in
    one index page."""
    m = QUALIFIER_RE.search("to Henry, the elder, of that county")
    assert m and m.group(1) == "Henry"
    assert len(m.group(1).split()) == 1 and m.group(1).lower() in FORENAMES


# --- the gazetteer decides what an epithet IS ------------------------------
from etl.personconflation import epithet_key

PLACES = {"lincoln": 150, "lincoin": 150, "surrey": 142, "warrewyk": 554}


def test_one_office_read_three_ways_is_one_office():
    """`earl of lincoln`, `earl of lincoin` and `earl of lincoln (` diverge in
    the MIDDLE, so no prefix rule joins them. Resolving the place half against
    the gazetteer does. Measured: Henry de Lacy went from six epithets to two."""
    k = epithet_key("earl of lincoln", PLACES)
    assert epithet_key("earl of lincoin", PLACES) == k
    assert epithet_key("earl of lincoln (", PLACES) == k
    assert epithet_key("late earl of lincoln", PLACES) == k


def test_two_different_earldoms_stay_apart():
    assert epithet_key("earl of surrey", PLACES) != \
        epithet_key("earl of warrewyk", PLACES)


def test_an_unreadable_place_is_not_a_new_place():
    """Two places the scanner destroyed must not read as two offices."""
    assert epithet_key("earl of wassand", PLACES) == \
        epithet_key("earl of zzzznotaplace", PLACES)


def test_a_non_office_epithet_keeps_its_own_identity():
    assert epithet_key("knight", PLACES) != epithet_key("clerk", PLACES)
    assert epithet_key("of codnor", PLACES) == ("literal", "of codnor")


def test_an_unreadable_place_does_not_invent_a_second_office():
    """"earl of wassand" beside "earl of Lincoln" is the scanner. But where two
    places BOTH read, the record stays split, because then we cannot tell."""
    from etl.personconflation import distinct_epithets
    one = distinct_epithets({"earl of lincoln": 3, "earl of wassand": 1}, PLACES)
    assert len(one) == 1
    two = distinct_epithets({"earl of lincoln": 3, "earl of surrey": 2,
                             "earl of wassand": 1}, PLACES)
    assert len(two) == 3
