"""Relationship extraction — pinned against the user's real example phrasings."""
from etl.relations import relations_in, parse_name


def _find(rels, **kw):
    for r in rels:
        if all(r.get(k) == v for k, v in kw.items()):
            return r
    return None


def test_maiden_surname_not_swapped():
    # the original bug: this produced "Umframvill de Badelesmere"
    rels = relations_in(
        "Licence for Margaret de Umframvill, late the wife of Bartholomew de "
        "Badelesmere, to grant her manors.")
    r = _find(rels, role="wife")
    assert r is not None
    assert r["subject_name"] == "Margaret de Umframvill"   # her own name kept
    assert r["subject_inferred"] is False
    assert r["related_name"] == "Bartholomew de Badelesmere"
    assert r["alt_name"] == "Margaret de Badelesmere"       # married identity noted
    assert r["event"] == "death"                            # 'late' => widow


def test_forename_only_wife_infers_married_surname():
    rels = relations_in("Joan, late the wife of Geoffrey de Lysinaco, has letters.")
    r = _find(rels, role="wife")
    assert r["subject_name"] == "Joan de Lysinaco"
    assert r["subject_inferred"] is True
    assert r["event"] == "death"


def test_his_wife_pattern():
    rels = relations_in("Grant to Gervase Avenel and Joan, his wife, of the manor.")
    r = _find(rels, role="wife")
    assert r["subject_name"] == "Joan Avenel"
    assert r["related_name"] == "Gervase Avenel"
    assert r["event"] == "marriage"


def test_son_of_the_said_is_uncertain():
    rels = relations_in("Douegal de Fyf', son of the said Joan, acknowledges.")
    r = _find(rels, role="son")
    assert r is not None
    assert r["subject_name"].startswith("Douegal")
    assert r["related_name"] == "Joan"
    assert r["uncertain"] is True


def test_son_and_heir_marks_inheritance():
    rels = relations_in("Walter, son and heir of John de Grey, to have seisin.")
    r = _find(rels, role="son")
    assert r["event"] == "inheritance"
    assert r["related_name"] == "John de Grey"


def test_who_has_married():
    rels = relations_in(
        "Roger Normaund of Southampton, who has married Joan late the wife of "
        "John de London of Bordeaux.")
    # the marriage to Joan
    assert _find(rels, role="spouse", related_name="Joan") is not None
    # and Joan as the late wife of John de London (forename-only -> inferred)
    w = _find(rels, role="wife")
    assert w is not None and w["subject_name"] == "Joan de London"
    assert w["event"] == "death"


def test_dower_event_tag():
    rels = relations_in("Assignment of dower to Alice, late the wife of Hugh de "
                        "Veer, of a third part.")
    r = _find(rels, role="wife")
    assert r["event"] in ("death", "dower")  # death wins; dower tag for non-death


def test_parse_name_latin_compound():
    p = parse_name("Roger de Mortuo Mari")
    assert p["forename"] == "Roger" and p["surname"] == "Mortuo Mari"


def test_widow_and_heir_and_kin():
    assert _find(relations_in("Alice, widow of Hugh de Veer, claims dower."),
                 role="wife", event="dower") or _find(
        relations_in("Alice, widow of Hugh de Veer."), role="wife")
    assert _find(relations_in("John, heir of Thomas de Grey, to have seisin."),
                 role="heir", event="inheritance") is not None
    assert _find(relations_in("Richard, nephew of John de Grey, acknowledges."),
                 role="nephew") is not None


# --- "and heir" on every kin word, not just son/daughter --------------------

def test_kin_and_heir_suffix_is_recognised():
    # before this, only the bare "<role> of" shape matched: "cousin and heir
    # of" produced nothing at all, though "cousin of" (no "and heir") did.
    rels = relations_in(
        "Nicholas Monbocher, cousin and heir of Isabel de Chaunse, two mills.")
    r = _find(rels, role="cousin")
    assert r is not None
    assert r["related_name"] == "Isabel de Chaunse"
    assert r["event"] == "inheritance"


def test_kin_and_heir_suffix_covers_every_kin_word():
    for role, text in [
        ("uncle", "John, uncle and heir of Richard de Bohun, has seisin."),
        ("aunt", "Alice, aunt and heir of Richard de Bohun, has seisin."),
        ("kinswoman", "Agnes, kinswoman and heir of William, has seisin."),
        ("kinsman", "Richard, kinsman and heir of Roger de Mortuo Mari, acknowledges."),
        ("nephew", "William, nephew and heir of Thomas de Grey, has letters."),
        ("niece", "Isabel, niece and heir of John de Grey, claims dower."),
        ("brother", "Simon, brother and heir of Walter de Grey, has letters."),
        ("sister", "Joan, sister and heir of Walter de Grey, has letters."),
    ]:
        r = _find(relations_in(text), role=role)
        assert r is not None and r["event"] == "inheritance", (role, text)


def test_kin_and_one_of_the_heirs_is_recognised():
    # partible inheritance among several siblings, each "one of the heirs"
    r = _find(relations_in(
        "Alice, sister and one of the heirs of Hugh de Veer, claims dower."),
        role="sister")
    assert r is not None and r["event"] == "inheritance"


def test_daughter_and_coheir_is_recognised():
    for text in (
        "Elizabeth, daughter and coheir of Roger de Mortuo Mari, has seisin.",
        "Elizabeth, daughter and co-heir of Roger de Mortuo Mari, has seisin.",
    ):
        r = _find(relations_in(text), role="daughter")
        assert r is not None and r["event"] == "inheritance", text


def test_daughter_and_one_of_the_heirs_is_recognised():
    # this exact phrasing (260+ mentions on the served corpus) matched
    # _CHILD_RE not at all -- a whole class of women's property record
    # (partible inheritance among daughters, with no son) was invisible.
    r = _find(relations_in(
        "Alice, daughter and one of the heirs of Hugh de Veer, claims dower."),
        role="daughter")
    assert r is not None and r["event"] == "inheritance"


def test_son_and_heir_still_unaffected_by_the_refactor():
    # _CHILD_RE's role alternation used to bake "and heir" into itself; this
    # pins the original behaviour survives moving it into a shared group.
    rels = relations_in("Walter, son and heir of John de Grey, to have seisin.")
    r = _find(rels, role="son")
    assert r is not None
    assert r["event"] == "inheritance"
    assert r["related_name"] == "John de Grey"


# --- the reversed, plural "one of the daughters/sons and heirs of" shape ----

def test_reversed_one_of_the_daughters_and_heirs():
    # partible inheritance among sisters, subject BEFORE the kin phrase
    rels = relations_in(
        "Order to cause William de Asthorp and Margaret his wife, one of the "
        "daughters and heirs of Oliver de Dynham tenant in chief, to have "
        "seisin of all the lands of her said father.")
    r = _find(rels, role="daughter")
    assert r is not None
    assert r["subject_name"] == "Margaret de Dynham"
    assert r["related_name"] == "Oliver de Dynham"
    assert r["event"] == "inheritance"
    # the wife-relation in the same clause survives too -- one reading must
    # not silently block the other
    w = _find(rels, role="wife")
    assert w is not None and w["related_name"] == "William de Asthorp"


def test_reversed_shape_without_the_wife_appositive():
    rels = relations_in(
        "Order not to trouble John Stryvelyn, who has taken to wife Jacoba "
        "one of the daughters and heirs of Richard de Emeldon tenant in "
        "chief, concerning his homage.")
    r = _find(rels, role="daughter")
    assert r is not None
    assert r["subject_name"] == "Jacoba de Emeldon"
    assert r["related_name"] == "Richard de Emeldon"
    assert r["event"] == "inheritance"


def test_reversed_shape_is_symmetric_for_sons():
    # unattested in the current corpus (a measured 0), but the same
    # construction grammatically, and kept so a future volume that does use
    # it is not silently unread by an asymmetric pattern.
    r = _find(relations_in(
        "Robert, one of the sons and heirs of Roger de Mortuo Mari, has seisin."),
        role="son")
    assert r is not None
    # bare forename infers the father's surname, same as _CHILD_RE elsewhere
    assert r["subject_name"] == "Robert de Mortuo Mari"
    assert r["subject_inferred"] is True
    assert r["related_name"] == "Roger de Mortuo Mari"
    assert r["event"] == "inheritance"


def test_reversed_shape_does_not_fabricate_an_unnamed_wife():
    # "his wife, one of the daughters and heirs of X" where the wife is never
    # personally named anywhere near the clause (real in the corpus): nothing
    # for {NAME} to bind the subject to, so this must not be extracted.
    rels = relations_in(
        "Order to William de Middelton escheator. Henry de Ferar owes at the "
        "exchequer his own debts, those of his wife, one of the daughters "
        "and heirs of Theobald de Verdon, and those of their ancestors.")
    assert _find(rels, role="daughter", related_name="Theobald de Verdon") is None


def test_anaphora_his_son_brother():
    # the Warwick cattle-raid: 'William his son', 'Richard his brother'
    rels = relations_in(
        "Robert de Hugeford, William his son, and Thomas son of Robert le "
        "Spenser, Richard his brother, took his beasts.")
    son = _find(rels, role="son", related_anaphoric=True)
    # the forename-only son now inherits the antecedent's surname
    assert son is not None and son["subject_name"] == "William de Hugeford"
    assert son["subject_inferred"] is True
    assert son["uncertain"] is True
    assert son["related_name"] and "Hugeford" in son["related_name"]
    bro = _find(rels, role="brother", related_anaphoric=True)
    assert bro is not None and bro["subject_name"] == "Richard le Spenser"


def test_multiple_identities_one_entry():
    # the poison pardon: Catherine has TWO surnames across two marriages
    rels = relations_in(
        "Pardon to Catherine, late the wife of Simon le Conestable, for "
        "poisoning John de Danethorp, sometime her husband.")
    cath = _find(rels, role="wife")
    assert cath is not None
    assert cath["subject_name"] in ("Catherine le Conestable",)
    assert cath["event"] == "death"


def test_titles_person_and_institution():
    from etl.relations import titles_in
    ts = titles_in("Grant to William, earl of Surrey, and to the bishop of Lincoln.")
    earl = next((t for t in ts if t["title"] == "earl"), None)
    assert earl and earl["name"].startswith("William") and earl["of"] == "Surrey"
    bish = next((t for t in ts if t["title"] == "bishop"), None)
    assert bish and bish["of"] == "Lincoln" and bish["religious"] is True


def test_nun_religious_tag():
    from etl.relations import titles_in
    ts = titles_in("Avice de London and Sarra de Freingham, nuns of Hegham.")
    assert any(t["title"] == "nun" and t["religious"] for t in ts)


def test_daughter_takes_fathers_surname():
    rels = relations_in("Dionysia daughter of Nicholas de Bramwyth claims land.")
    r = _find(rels, role="daughter")
    assert r is not None
    assert r["subject_name"] == "Dionysia de Bramwyth"   # inferred from father
    assert r["subject_inferred"] is True
    assert r["related_name"] == "Nicholas de Bramwyth"


def test_son_keeps_own_surname_with_alt():
    rels = relations_in("Walter de Veer, son of John de Grey, acknowledges.")
    r = _find(rels, role="son")
    assert r["subject_name"] == "Walter de Veer"
    assert r["subject_inferred"] is False
    assert r["alt_name"] == "Walter de Grey"


def test_roles_complainant_servant_grantee():
    from etl.relations import roles_in
    rs = roles_in("The like to Nicholas de Warrewyk, on complaint by Robert de "
                  "Grendon that others took his beasts.")
    assert any(r["role"] == "complainant" and "Grendon" in r["name"] for r in rs)
    rs2 = roles_in("John de Pulton, steward of Robert de Grendon, accounts.")
    serv = next((r for r in rs2 if r["role"] == "servant"), None)
    assert serv and serv["related_name"] == "Robert de Grendon"
    rs3 = roles_in("Grant to William de Shareshull of the manor of Aston.")
    assert any(r["role"] == "beneficiary" and "Shareshull" in r["name"] for r in rs3)


def test_remarriage_to_marry_pattern():
    # the user's exact case: Ela le Mareschal = Ela le fuiz Payn
    rels = relations_in(
        "Licence for Ela, late the wife of John le Mareschal, tenant in "
        "chief, to marry Robert le fuiz Payn. By K.")
    first = _find(rels, role="wife", event="death")
    assert first is not None and first["subject_name"] == "Ela le Mareschal"
    second = _find(rels, role="wife", event="marriage")
    assert second is not None
    assert second["subject_name"] == "Ela le Mareschal"   # same woman
    assert second["related_name"] == "Robert le fuiz Payn"
    assert second["alt_name"] == "Ela le fuiz Payn"        # new identity


def test_fitz_name_parse():
    p = parse_name("Robert le fuiz Payn")
    assert p["particle"] == "le fuiz" and p["surname"] == "Payn"


# --- anaphoric surname inference (de-buckets "John"/"Joan" forename blobs) -----

def test_his_son_anaphora_infers_kin_surname():
    # "to Joan his wife" / "and William his son" with no explicit "of X": the
    # forename-only subject takes the antecedent's surname instead of collapsing
    # into a giant bare-forename bucket.
    rels = relations_in("Grant to Robert de Grey and William his son of the manor.")
    r = _find(rels, role="son")
    assert r["subject_name"] == "William de Grey"
    assert r["subject_inferred"] is True


def test_to_wife_anaphora_without_and_infers_surname():
    rels = relations_in(
        "Pardon, upon fine made by John de Eston, to Joan his wife, for lands.")
    r = _find(rels, role="wife")
    assert r["subject_name"] == "Joan de Eston"
    assert r["subject_inferred"] is True


def test_husband_anaphora_keeps_own_surname():
    # a man does not take his wife's surname — "John her husband" stays bare
    rels = relations_in("Grant to Joan de Hasting and John her husband of land.")
    r = _find(rels, role="husband")
    assert r is not None and r["subject_name"] == "John"
    assert r["subject_inferred"] is False


def test_wife_anaphora_with_female_antecedent_not_inferred():
    # "his wife" whose nearest antecedent is a woman is a mis-link; don't guess
    rels = relations_in(
        "Grant to Joan de Hasting of the manor, and to Milisent his wife.")
    r = _find(rels, role="wife", subject_name="Milisent")
    assert r is not None and r["subject_inferred"] is False


def test_nonforename_anaphora_subject_not_inferred():
    rels = relations_in("Confirmation to John de Burgh his brother of the land.")
    r = _find(rels, role="brother")
    # "Burgh" is not a forename, so no surname is fabricated
    assert r is None or r["subject_inferred"] is False


def test_same_name_father_son_not_self_referenced():
    rels = relations_in("Grant to Bartholomew de Podio and Bartholomew his son.")
    r = _find(rels, role="son")
    assert r is not None and r["subject_inferred"] is False  # not "of himself"


def test_remarriage_taking_to_wife_dual_surname():
    # Joan, widow of John Tregoz, remarried to Laurence de Hamelden: she should
    # carry BOTH surnames as one identity (Joan Tregoz + Joan de Hamelden).
    rels = relations_in(
        "Pardon to Laurence de Hamelden, for taking to wife Joan, late the wife "
        "of John Tregoz, tenant in chief.")
    dual = [r for r in rels if r.get("alt_name")]
    assert any(r["subject_name"] == "Joan Tregoz"
               and r["alt_name"] == "Joan de Hamelden" for r in dual)


def test_truncated_saint_place_in_title():
    from etl.relations import titles_in
    # "of St." cut at the period must not become a place ("dean of St"); a real
    # dedication ("St. Paul's") is kept whole; a clause period is trimmed.
    a = titles_in("Adam, dean of St.")
    assert all(r["of"] is None for r in a)            # -> bare "dean", no place
    b = titles_in("John, dean of St. Paul's, London.")
    assert any((r["of"] or "") == "St. Paul's" for r in b)
    c = titles_in("Roger, bishop of Lincoln.")
    assert any((r["of"] or "") == "Lincoln" for r in c)   # trailing dot trimmed


def test_period_is_a_hard_stop_in_title_place():
    from etl.relations import titles_in
    # a period after a real place ends it; the next capitalised word is a new
    # clause ("Lincoln. Josceus", "Bordeaux. Letter/Appointment") and must not be
    # swallowed — these all collapse to the bare office.
    for txt, want in [
        ("Josceus, dean of Lincoln. Josceus de Kirmington had letters.", "Lincoln"),
        ("Peter, constable of Bordeaux. Letter to the king.", "Bordeaux"),
        ("Iterius, constable of Bordeaux. Appointment of a deputy.", "Bordeaux"),
    ]:
        ts = titles_in(txt)
        assert ts and all((t["of"] or "") == want for t in ts), (txt, ts)
    # abbreviations that legitimately carry a dot survive
    assert any((t["of"] or "") == "St. Paul's"
               for t in titles_in("John, dean of St. Paul's, London."))
    assert any((t["of"] or "") == "Bury St. Edmunds"
               for t in titles_in("Grant to the abbot of Bury St. Edmunds."))


class TestCompoundJurisdictions:
    def test_an_office_over_two_counties_keeps_both(self):
        from etl.relations import titles_in
        got = {(t["title"], t["of"]) for t in titles_in(
            "John de Bures, sheriff of Norfolk and Suffolk, is ordered.")}
        assert ("sheriff", "Norfolk and Suffolk") in got
        got2 = {t["of"] for t in titles_in(
            "Order to the escheator of Essex and Hertford to deliver.")}
        assert "Essex and Hertford" in got2

    def test_a_person_after_the_join_is_not_swallowed(self):
        from etl.relations import titles_in
        got = {t["of"] for t in titles_in(
            "To the sheriff of Kent and John de Bures, touching a debt.")}
        assert got == {"Kent"}

    def test_a_single_place_is_unchanged(self):
        from etl.relations import titles_in
        assert "Dover Castle" in {t["of"] for t in titles_in(
            "Appointment of Roger, constable of Dover Castle.")}


class TestEveryRelationQuotesItsSource:
    """A relation is a reading of particular words, and it carries them."""

    def test_a_kin_clause_carries_its_own_words(self):
        rels = relations_in(
            "Protection for Walter, son of Geoffrey de Preston, going beyond seas.")
        r = _find(rels, role="son")
        assert r["source_text"] == "Walter, son of Geoffrey de Preston"

    def test_the_quote_is_the_clause_not_the_whole_entry(self):
        text = ("Grant to Margaret de Umframvill, late the wife of Bartholomew de "
                "Badelesmere, of the manors of Chilham and Tonge, to hold in chief.")
        r = _find(relations_in(text), role="wife")
        assert r["source_text"] == ("Margaret de Umframvill, late the wife of "
                                    "Bartholomew de Badelesmere")

    def test_a_hard_wrapped_clause_is_quoted_on_one_line(self):
        # the printed calendars wrap, and a quote must not carry the newline
        r = _find(relations_in("Grant to Walter, son of\nGeoffrey de Preston, of land."),
                  role="son")
        assert r["source_text"] == "Walter, son of Geoffrey de Preston"

    def test_an_anaphoric_relation_quotes_the_pronoun(self):
        # the words are the reader's own warning that the entry named no surname
        r = _find(relations_in("Grant to Robert de Grey and John his son of Codnor."),
                  role="son")
        assert r["source_text"] == "John his son"

    def test_a_remarriage_quote_reaches_back_to_the_bride(self):
        # "to marry X" alone never names her, so the quote starts where she is named
        text = ("Licence for Ela, late the wife of John le Mareschal, to marry "
                "Robert le fuiz Payn.")
        r = [x for x in relations_in(text)
             if x["role"] == "wife" and x["related_name"].startswith("Robert")][0]
        assert r["source_text"].startswith("Ela, late the wife")
        assert r["source_text"].endswith("to marry Robert le fuiz Payn")

    def test_every_relation_and_role_carries_a_quote(self):
        text = ("Commission of oyer and terminer on complaint by Hugh de Test, "
                "steward of Ralph de Monte, that Walter, son of Geoffrey de "
                "Preston, and Joan his wife broke his park.")
        from etl.relations import roles_in
        for r in relations_in(text) + roles_in(text):
            assert r["source_text"], r
            assert r["source_text"] in text
