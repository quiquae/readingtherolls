"""Recovering a woman's names, pinned against the owner's own real entry.

The clause under test is the one that showed the site was not keeping its
promise. It holds four people, three families, two marriages and an
inheritance, and the extractor read the families out of none of them.
"""
from etl.women import (KIN_HEADS, clauses_in, head_role, head_roles,
                       identities_in, is_heir_phrase)

# The entry, verbatim (fine-ia_calendaroffinero01lond-02783, 28 October 1289).
OWNER = (
    "Order to the escheator on this side Trent to deliver to John de Wheston "
    "and Amice his wife, daughter and heir of Margery le Venur, late the wife "
    "of John de Anesty, tenant in chief, and to Robert Cristofre and Agnes his "
    "wife, like daughter and heir, their several pourparties of the lands late "
    "of the said Margery, taken into the king s hand after the death of the "
    "said John de Anesty who held the same by the courtesy of England.")


def _woman(text, forename):
    for w in identities_in(text):
        if w["forename"] == forename:
            return w
    return None


def _names(woman):
    return {c["name"] for c in woman["claims"] if c["name"]}


def _links(woman):
    return {(c["relationship"], c["related_name"]) for c in woman["claims"]
            if c["relationship"]}


# ---------------------------------------------------------------------------
# The owner's example, end to end
# ---------------------------------------------------------------------------

def test_amice_is_found_under_all_three_families():
    amice = _woman(OWNER, "Amice")
    assert amice is not None
    names = _names(amice)
    assert "Amice de Wheston" in names      # her husband's
    assert "Amice le Venur" in names        # her mother's, the one that was lost
    assert "Amice de Anesty" in names       # her mother's husband's, if he was her father


def test_amice_is_linked_to_her_mother():
    amice = _woman(OWNER, "Amice")
    assert ("daughter", "Margery le Venur") in _links(amice)


def test_the_stepdaughter_question_is_never_answered():
    """The entry does not say whether John de Anesty was her father or her
    stepfather, so both readings must survive and neither may be stated."""
    amice = _woman(OWNER, "Amice")
    anesty = [c for c in amice["claims"]
              if c["related_name"] == "John de Anesty"]
    assert anesty, "the man is not reached at all"
    for c in anesty:
        assert c["alternatives"] == "father or stepfather"
        assert c["tier"] == "possible"
        assert "father or her stepfather" in c["note"]
        # no claim may say flatly that she is his daughter
        assert c["relationship"] != "daughter"


def test_agnes_inherits_the_elided_parent():
    """'Robert Cristofre and Agnes his wife, LIKE daughter and heir' names no
    parent because the clerk has just written it. 'like' means the one before."""
    agnes = _woman(OWNER, "Agnes")
    assert ("daughter", "Margery le Venur") in _links(agnes)
    assert "Agnes le Venur" in _names(agnes)
    assert "Agnes Cristofre" in _names(agnes)


def test_margery_keeps_her_own_name_and_gains_her_husbands():
    margery = _woman(OWNER, "Margery")
    assert "Margery le Venur" in _names(margery)
    assert "Margery de Anesty" in _names(margery)


def test_what_the_extractor_already_reads_is_not_proposed_again():
    """Margery's marriage is read by etl.relations, so it is no finding of
    ours; Amice's parentage is not, so it is."""
    margery = _woman(OWNER, "Margery")
    assert all(c["already_read"] for c in margery["claims"])
    amice = _woman(OWNER, "Amice")
    assert {c["name"] for c in amice["new"] if c["name"]} == {
        "Amice le Venur", "Amice de Anesty"}


def test_every_claim_quotes_the_words_it_was_read_from():
    for w in identities_in(OWNER):
        for c in w["claims"]:
            assert c["source_text"], f"{w['woman']} {c['basis']} has no evidence"
            # the quote has to name the woman, or a reader cannot check it
            assert w["forename"] in c["source_text"]


def test_a_name_is_graded_below_a_statement():
    margery = _woman(OWNER, "Margery")
    stated = [c for c in margery["claims"]
              if c["name"] == "Margery le Venur"][0]
    inferred = [c for c in margery["claims"]
                if c["name"] == "Margery de Anesty"][0]
    assert stated["tier"] == "probable"
    assert inferred["tier"] == "possible"


def test_nothing_is_ever_confirmed_by_the_machine():
    for w in identities_in(OWNER):
        for c in w["claims"]:
            assert c["tier"] in ("possible", "probable")


# ---------------------------------------------------------------------------
# The reading itself
# ---------------------------------------------------------------------------

def test_appositive_subject_is_resolved_to_the_woman_not_the_man():
    """The words in front of 'daughter and heir of' are 'Amice his wife'. The
    subject is Amice; the nearest NAME is her husband, and taking it would file
    a man as somebody's daughter."""
    cl = [c for c in clauses_in(OWNER)
          if c["role"] == "daughter" and c["related_name"] == "Margery le Venur"]
    assert cl, "the appositive clause is not read at all"
    assert cl[0]["subject"]["forename"] == "Amice"
    assert cl[0]["subject"]["kind"] == "possessive"


def test_a_named_subject_still_reads_as_before():
    cl = [c for c in clauses_in(OWNER) if c["subject"]["forename"] == "Margery"]
    assert cl and cl[0]["subject"]["kind"] == "named"
    assert cl[0]["subject"]["surname"] == "le Venur"


def test_inheritance_is_kept():
    cl = [c for c in clauses_in(OWNER) if c["role"] == "daughter"]
    assert cl and all(c["heir"] for c in cl)
    assert is_heir_phrase("one of the daughters and heirs")
    assert is_heir_phrase("sister and co-heiress")
    assert not is_heir_phrase("daughter")


def test_a_place_is_not_a_relationship():
    for phrase in ("manor of Berkhamstead", "death of William de Say",
                   "county of Kent", "custody of the lands"):
        assert not [c for c in clauses_in(f"Grant of the {phrase} to the abbot.")
                    if c["role"] in ("wife", "daughter", "son")]


def test_head_role_reads_the_endings_the_rolls_use():
    assert head_role("daughter and heir") == "daughter"
    assert head_role("daughters and heirs") == "daughter"
    assert head_role("sister and co-heiress") == "sister"
    assert head_role("widow") == "wife"          # a widow is a wife, once
    assert head_role("kinswoman") == "kinsman"
    assert head_role("manor") is None
    assert head_role("death") is None
    assert "kinswoman" in KIN_HEADS


def test_no_name_is_invented_where_the_entry_gives_none():
    """'Joan his wife' with no surname anywhere: nothing may be composed."""
    w = _woman("Grant to Robert and Joan his wife of the manor.", "Joan")
    assert w is None or not _names(w)


def test_a_woman_is_not_made_the_wife_of_a_woman():
    """'Margaret ... Joan her daughter' must not read Joan as Margaret's wife;
    the same guard etl.relations applies to its own anaphora."""
    text = "Grant to Margaret de Ferrers and Joan her wife of the manor."
    assert not [c for c in clauses_in(text) if c["role"] == "wife"]


def test_men_are_not_reported_as_women():
    assert not [w for w in identities_in(
        "Grant to John de Grey, son and heir of Reginald de Grey.")]


def test_a_function_word_is_not_a_husband():
    """'To John Wyardi ... To Joan his wife': the nearest NAME in front of Joan
    is 'To John', which is not a man. etl.relations already rejects a name that
    opens with a function word, and this pass must reject the same ones."""
    text = ("To John Wyardi, of the diocese of Hereford. Indult that his "
            "confessor shall give him plenary absolution. To Joan his wife.")
    for w in identities_in(text):
        for c in w["claims"]:
            assert "To John" not in (c["related_name"] or "")
            assert c["name"] != "Joan John"


def test_who_was_wife_of_is_read():
    """The Close Rolls say 'who was wife of' as often as 'late the wife of',
    and etl.relations reads only the second."""
    text = ("Order to deliver in dower to Mary who was wife of Roger Belers "
            "knight the manor of Cruch.")
    mary = _woman(text, "Mary")
    assert mary is not None
    assert "Mary Belers" in _names(mary)
    assert ("wife", "Roger Belers") in _links(mary)


def test_sister_and_co_heiress_is_read():
    text = ("Walter de Faucumberge, who married Agnes, sister and co-heiress "
            "of Peter de Brus, tenant in chief, puts in his place Thomas.")
    agnes = _woman(text, "Agnes")
    assert ("sister", "Peter de Brus") in _links(agnes)
    assert "Agnes de Brus" in _names(agnes)


def test_an_apposition_after_his_wife_reaches_her_own_family():
    text = ("Order to cause Thomas Bulneys and Joan his wife, kinswoman of "
            "Simon de Sibthorp, to have seisin of the lands.")
    joan = _woman(text, "Joan")
    assert ("kinsman", "Simon de Sibthorp") in _links(joan)


def test_a_woman_is_never_made_somebodys_son():
    """'Amice his wife, son of Henry Knyght': the apposition is about her
    husband. It may be re-anchored on him or dropped, never kept on her."""
    text = ("Pardon to Robert le Fevre and Amice his wife, son of Henry "
            "Knyght, of the trespass.")
    for w in identities_in(text):
        for c in w["claims"]:
            assert c["relationship"] not in ("son", "brother", "father")
            assert c["name"] != "Amice Knyght"


def test_father_and_mother_names_two_people_not_one():
    """'the father and mother of Robert de Harton' is a pair; reading it as the
    first word would make Isabel somebody's father."""
    text = "Pardon to Roger de Harton and Isabel the father and mother of Robert de Harton."
    isabel = _woman(text, "Isabel")
    if isabel is not None:
        for c in isabel["claims"]:
            assert c["relationship"] != "father"
    assert head_roles("father and mother") == ["father", "mother"]
    assert head_roles("daughter and heir") == ["daughter"]
    assert head_roles("brothers and sister") == ["brother", "sister"]
    # "heir of X" on its own is still a relationship in its own right
    assert head_roles("heir") == ["heir"]
    assert head_roles("next heir") == []


def test_her_sisters_are_not_her_fathers_sisters():
    """'Margaret, daughter of John de Crokedayk, and of Ellen and Alice her
    sisters': the nearest name in front of 'her sisters' is the FATHER, and
    taking it would make his daughters his sisters."""
    text = ("to the part of Margaret, daughter of John de Crokedayk, and of "
            "Ellen and Alice her sisters, heirs of that inheritance.")
    for c in clauses_in(text):
        assert c["related_name"] != "John de Crokedayk" or c["role"] != "sister"


def test_a_mangled_regnal_year_is_not_a_husband():
    """'20 Edward IIT ... Margery his wife' would otherwise name her Margery
    IIT. etl.persons.suspicious_surname already knows that shape."""
    text = ("Inquisition taken 20 Edward IIT. The manor held of the "
            "inheritance of Margery his wife, daughter and heir of Robert le "
            "Bray, knight.")
    margery = _woman(text, "Margery")
    assert margery is not None
    assert "Margery le Bray" in _names(margery)
    assert not [n for n in _names(margery) if n.endswith("IIT")]


def test_a_queen_is_not_married_to_the_last_man_named():
    """'at the request of queen Margaret his consort': 'his' is the king's, not
    that of whoever the sentence named last."""
    text = ("Inspeximus of letters of John Abel touching the petition "
            "exhibited before him and the Council, and also at the request of "
            "queen Margaret his consort, as appears by the indorsement.")
    for w in identities_in(text):
        assert w["woman"] != "Margaret Abel"
        assert "Margaret Abel" not in _names(w)


def test_a_referent_the_sentence_left_behind_is_not_a_husband():
    """'John Wake son of Joan one daughter of the same John and of Joan his
    first wife': 'his' is the same John's, not John Wake's."""
    text = ("that the said Margery and Elizabeth daughters of the said John, "
            "and John Wake son of Joan one daughter of the same John and of "
            "Joan his first wife, are heirs.")
    for w in identities_in(text):
        assert "Joan Wake" not in _names(w)


def test_a_title_may_stand_between_a_man_and_his_wife():
    """'Guy de Bello Campo, earl of Warwick, and Alice his wife' still names
    her his wife: a title and its place are not the sentence moving on."""
    text = ("with the consent of Guy de Bello Campo, earl of Warwick, and "
            "Alice his wife, sister and heir of the said Robert de Toeni.")
    alice = _woman(text, "Alice")
    assert alice is not None
    assert ("wife", "Guy de Bello Campo") in _links(alice)
    assert ("sister", "Robert de Toeni") in _links(alice)
