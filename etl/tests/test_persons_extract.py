"""Catch-everyone extraction: relaxed particle shape, Latin forms, stoplists."""
from etl.persons import (FORENAME_STOP, LATIN_FORENAMES, MIN_ENTRIES,
                         PersonAggregator, extract_candidates, extract_forced)


def _names(text):
    return [n for n, _k in extract_candidates(text)]


def test_palmere_attorney_case_extracts_both():
    text = ("The prior of Little Malverne, staying in England, has letters "
            "nominating John de Molyns and Richard le Palmere his attorneys "
            "in Ireland for two years.")
    names = _names(text)
    assert "John de Molyns" in names
    assert "Richard le Palmere" in names


def test_relaxed_particle_accepts_uncommon_forenames():
    # not in the whitelist, but the particle shape is strong evidence
    assert "Avice de London" in _names("Grant to Avice de London of a messuage.")
    assert "Douegal de Fyf'" in _names("Whereas Douegal de Fyf' acknowledges.")
    assert "Dionysia de Bramwyth" in _names(
        "Licence for Dionysia de Bramwyth to grant her land.")


def test_act_words_never_become_people():
    junk = ("Presentation of Roger to the church. Grant of murage. "
            "Appointment of keepers. Licence for the prior. Mandate to them. "
            "Protection with clause volumus. Letters for Thomas.")
    for n in _names(junk):
        first = n.split()[0]
        assert first not in FORENAME_STOP, n


def test_latin_forenames_normalize_to_english():
    names = _names("Rex concessit Willelmo de Sakevilla manerium suum.")
    assert "William de Sakevilla" in names
    names2 = _names("Mandatum est Johanni de Grey quod permittat.")
    assert "John de Grey" in names2


def test_plain_shape_stays_strict():
    # no particle + unknown forename -> still rejected (weak evidence)
    assert _names("Whereas Zouche Tatersale holds the manor.") == []


def test_singletons_kept_by_aggregator():
    assert MIN_ENTRIES == 1
    agg = PersonAggregator()
    agg.feed(1, "Pardon to Avice de London for the death.")
    out = agg.finalize()
    assert any(p["canonical_name"] == "Avice de London" for p in out)


def test_no_family_pseudo_person():
    # surname-only Sackville mentions no longer fabricate a '(family)' person
    forced = list(extract_forced("Grant of the manor late of de Sakevill."))
    assert all("(family)" not in canon for canon, _s in forced)


def test_latin_map_is_self_consistent():
    # every mapped head should itself be a plausible English forename
    for head in set(LATIN_FORENAMES.values()):
        assert head[0].isupper() and head.isalpha()


def test_fitz_particle_names():
    assert "Robert le fuiz Payn" in _names(
        "Licence for Ela to marry Robert le fuiz Payn.")
    from etl.persons import _person_key
    # particle-insensitive person key: Holt == de Holt; fitz forms fold too
    assert _person_key("Margaret de Holt") == _person_key("Margaret Holt")
    assert _person_key("Robert le fuiz Payn") == _person_key("Robert fitz Payn")


def test_descriptor_and_latin_clause_junk_blocked():
    assert _names("The Jew of London owes ten marks.") == []
    assert _names("Abbas de Ponte holds the mill.") == []
    assert _names("Cum de consilio nostro provisum sit.") == []
    assert _names("Havering atte Bower is reserved to the queen.") == []


def test_of_particle_stays_strict():
    # lineage/company refs must not become people via weak 'of'
    assert _names("Basset of Luffenham holds one fee.") == []
    assert _names("The society of the Bardi of Florence.") == []
    # but whitelisted forename + of still works
    assert "John of Gaunt" in _names("Grant to John of Gaunt of the honor.")


def test_generic_latin_deinflection():
    names = _names("Reginaldo de Grey mandamus quod.")
    assert "Reginald de Grey" in names
    names2 = _names("Bertramo de Crioll salutem.")
    assert "Bertram de Crioll" in names2


def test_nounish_suffix_rejected():
    assert _names("Exemplification de Veer made at Westminster.") == []


def test_an_instrument_is_not_a_person():
    """'Charter of John' is a document belonging to a man. It reads like a
    toponymic ('John of Gaunt') and slipped through as a person."""
    from etl.persons import FORENAME_STOP
    for word in ("Charter", "Deed", "Indenture", "Bond", "Quitclaim",
                 "Petition", "Statute"):
        assert word in FORENAME_STOP, word
    for real in ("John", "Margaret", "Bernard", "Payn"):
        assert real not in FORENAME_STOP, real
