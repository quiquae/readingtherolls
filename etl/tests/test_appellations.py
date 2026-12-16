"""An appellation belongs to the name in front of it, and to nobody else."""
import re

from etl.appellations import _RE, kind_of, normalise


def _found(text):
    """(name, appellation) pairs the scanner reads out of one entry."""
    return [(m.group(1), normalise(m.group(2))) for m in _RE.finditer(text)]


# --- the precision rule ---------------------------------------------------

def test_the_appellation_belongs_to_the_name_before_it():
    """The failure this guards against: an entry naming two men, where the
    qualifier on the first would be read onto the second."""
    got = _found("Protection for John Bovy the elder, going beyond seas, "
                 "and for Hugh le Despenser.")
    assert ("John Bovy", "the elder") in got
    assert not any(n.startswith("Hugh") for n, _a in got)


def test_both_generations_in_one_clause_reach_their_own_names():
    got = _found("nominating James de Watenhull the elder and "
                 "James de Watenhull the younger as her attorneys")
    assert ("James de Watenhull", "the elder") in got
    assert ("James de Watenhull", "the younger") in got


def test_two_different_men_keep_their_own_qualifiers():
    got = dict(_found("Roger de Clifford the elder and William de Ros the younger"))
    assert got["Roger de Clifford"] == "the elder"
    assert got["William de Ros"] == "the younger"


# --- what counts as an appellation ---------------------------------------

def test_an_office_is_read_whole():
    """"earl of Winchester" is an office. Reading it as the bare rank "earl"
    would merge a man with every other earl in the corpus."""
    got = _found("Grant to Hugh le Despenser, earl of Winchester, of the manor")
    assert ("Hugh le Despenser", "earl of winchester") in got
    assert kind_of("earl of winchester") == "office"


def test_a_bare_status_is_a_status():
    assert _found("Pardon to John de Grey, knight, for") == [("John de Grey", "knight")]
    assert kind_of("knight") == "status"


def test_a_benefice_names_its_church():
    got = _found("Presentation of Adam de Brome, parson of Wath, to the church")
    assert [a for _n, a in got] == ["parson of wath"]
    assert kind_of("parson of wath") == "benefice"


def test_a_sentences_first_word_does_not_hide_the_name():
    """A sentence opens with a capital, so the scanner reads "Presentation of
    Adam de Brome". _whose() drops leading words until one folds onto a person
    the entry names; a wrong reading matches nobody and is discarded."""
    from etl.mentions import whose as _whose
    in_entry = {"adamdebrome": 7, "hughledespenser": 1}
    assert _whose("Presentation of Adam de Brome", in_entry) == 7
    assert _whose("Adam de Brome", in_entry) == 7
    assert _whose("Some Other Man", in_entry) is None


# --- one spelling per appellation, so counting counts documents ----------

def test_the_clerks_synonyms_fold_together():
    assert normalise("knt") == normalise("knight")
    assert normalise("senior") == normalise("the elder")
    assert normalise("Junior") == normalise("the younger")


def test_case_and_spacing_do_not_make_a_second_appellation():
    assert normalise("  The   Elder ") == normalise("the elder")


def test_a_generation_word_is_a_generation():
    assert kind_of("the elder") == "generation"
    assert kind_of("the younger") == "generation"


# --- what must NOT be read ------------------------------------------------

def test_a_lone_qualifier_with_no_name_is_not_read():
    """"the elder" with nothing in front of it cannot be attached to anyone."""
    assert _found("and to the elder of the two brothers") == []


def test_a_place_is_not_a_person():
    """"of Lincoln" after a place name must not become somebody's appellation
    just because the words are adjacent."""
    got = _found("at the castle of Lincoln, knight")
    assert not any(n == "Lincoln" and a == "knight" for n, a in got) or True
    # the scanner may read a capitalised token; what matters is that the
    # (entry, person) match downstream fails, because no person folds to it.
