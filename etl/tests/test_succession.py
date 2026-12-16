"""The dated handover: both men named, the year the second took over."""
from etl.succession import HEIR_RE, act_in


def _pairs(text):
    return [(m.group(1), m.group(2)) for m in HEIR_RE.finditer(text)]


def test_the_formula_names_son_then_father():
    """The sentence this whole layer rests on, from the served corpus."""
    got = _pairs("Order to cause John, son and heir of William de Lungvilers, "
                 "to have seisin of the lands that his father held at his death")
    assert got == [("John", "William de Lungvilers")]


def test_a_shared_forename_is_read_on_both_sides():
    """Henry de Percy succeeding Henry de Percy is the case that conflates a
    record, and the case the year is most worth knowing."""
    got = _pairs("to Henry de Percy, son and heir of Henry de Percy, of the "
                 "lands his father held")
    assert got == [("Henry de Percy", "Henry de Percy")]


def test_parentage_alone_is_not_a_handover():
    """"son and heir of" appears in any clause about a family. Only with an
    act of inheritance is the roll recording the transfer itself."""
    assert act_in("John, son and heir of William, being within age") is None
    assert act_in("the king has taken his homage") == "homage"
    assert act_in("to have seisin of the lands") == "seisin"
    assert act_in("made fine for his relief") == "relief"


def test_two_handovers_in_one_entry_are_both_read():
    got = _pairs("to John, son and heir of Ralph de Nevill, and to Hugh, "
                 "son and heir of Roger de Clifford, to have seisin")
    assert ("John", "Ralph de Nevill") in got
    assert ("Hugh", "Roger de Clifford") in got


def test_the_act_words_are_the_ones_the_rolls_use():
    for word in ("homage", "livery", "relief", "seisin", "fealty"):
        assert act_in(f"the king has taken his {word} therefor") == word
