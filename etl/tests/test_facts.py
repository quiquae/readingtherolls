"""Every pattern must BIND: the roll's word order ties object to name."""
from etl.facts import PATTERNS
from etl.mentions import whose as _whose

BY = {p[0]: p for p in PATTERNS}


def _match(pred, text):
    rx = BY[pred][5]
    return [m.groups() for m in rx.finditer(text)]


# --- kin: the word follows the name it describes --------------------------

def test_the_kin_word_binds_to_the_name_before_it():
    got = _match("kin-of", "grant to Alice, his aunt, of the manor")
    assert got == [("Alice", "aunt")]


def test_the_kin_words_are_the_ones_person_relationships_never_covered():
    """parent/spouse were already extracted. Uncles, nephews, cousins and
    grandfathers were not, and the rolls name them 1,600 times."""
    for word in ("uncle", "nephew", "niece", "cousin", "grandfather",
                 "kinsman", "godson"):
        assert _match("kin-of", f"to Ralph de Nevill, his {word}, of") == \
            [("Ralph de Nevill", word)]


def test_a_kin_word_with_no_name_in_front_is_not_read():
    assert _match("kin-of", "and to his uncle, of the manor") == []


# --- wardship names the dead man whose heir is in ward --------------------

def test_wardship_names_whose_lands_they_are():
    got = _match("lands-in-ward",
                 "grant of the wardship of the lands late of John de Grey")
    assert got == [("John de Grey",)]


def test_custody_and_keeping_are_the_same_grant():
    for word in ("custody", "keeping"):
        assert _match("lands-in-ward",
                      f"the {word} of the lands of Hugh le Despenser") == \
            [("Hugh le Despenser",)]


# --- lordship: who the land is held OF ------------------------------------

def test_lordship_is_deliberately_not_extracted():
    """"held of the king in chief" names the LORD, never the tenant, and the
    tenant is the inquisition's decedent -- linked reliably only 7.9% of the
    time. Extracting it against everyone else the entry named produced 761,505
    facts recording jurors as tenants-in-chief."""
    assert "holds-of" not in BY


# --- attorney: a chosen tie ------------------------------------------------

def test_nominating_names_the_attorney():
    assert _match("attorney-for",
                  "nominating Ralph de Nevill his attorney in Ireland") == \
        [("Ralph de Nevill",)]


# --- the binding rule itself ----------------------------------------------

def test_a_name_that_matches_nobody_is_discarded_not_reassigned():
    """The failure this guards: a misread name being attached to whoever else
    the entry happens to mention."""
    here = {"alicedelucy": 4, "hughledespenser": 1}
    assert _whose("Alice de Lucy", here) == 4
    assert _whose("Grant to Alice de Lucy", here) == 4     # sentence opener
    assert _whose("Somebody Else Entirely", here) is None


# --- the clerks say things many ways; the patterns must follow ------------

def test_a_wardship_is_of_a_manor_or_castle_as_well_as_lands():
    """Measured on the corpus: after "wardship of" the roll writes "the lands"
    890 times, but "the manor" 586, "the castle" 295, "all the" 696 and "the
    said" 605. Requiring the word "lands" gave 15% recall."""
    for phrase in ("the lands late of", "the manor of Wath late of",
                   "the castle of Dover late of", "all the lands of",
                   "two parts of the lands of"):
        got = _match("lands-in-ward", f"grant of the wardship of {phrase} John de Grey")
        assert got == [("John de Grey",)], phrase


def test_a_wardship_clause_does_not_reach_across_a_full_stop():
    """The bounded gap must not let the name come from the next sentence."""
    assert _match("lands-in-ward",
                  "the wardship of the lands. Grant to John de Grey") == []


def test_the_kings_kinsman_is_read():
    """2,464 occurrences, and the possessive pattern cannot see it because the
    king is not a named person in the entry."""
    assert _match("king's-kin", "to the king's kinsman John de Warenna, of") == \
        [("kinsman", "John de Warenna")]


def test_the_ocr_drops_the_apostrophe_and_the_pattern_must_not_need_it():
    """"the king s kinsman" occurs 1,327 times; "the king's kinsman" 43. A
    pattern requiring the apostrophe reads 3% of the corpus."""
    for form in ("the king's kinsman", "the king s kinsman",
                 "the kings kinsman", "king s kinsman"):
        assert _match("king's-kin", f"to {form} John de Warenna, of") == \
            [("kinsman", "John de Warenna")], form
