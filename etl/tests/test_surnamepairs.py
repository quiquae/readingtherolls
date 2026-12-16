"""Two names told apart, and one name in two spellings put back together.

The complaint these answer, repeated over days: "we are STILL having surname
combining problems!!!!! ... it's still often confusing and seemingly
contradictory". On the served corpus one family key held Sutton with Catton
and Caetani, another held Multon with Milton, Melton and Middelton, and a
third held Hale with Audeley and Aldithel. Every one of them arrived through a
string-similarity guess, and the guess runs the wrong way on these names:
Melton/Milton score 0.833 and are two families, Butiller/Boteler score 0.667
and are one.

So the tests are about EVIDENCE, not about strings. They check that the
editors' place index can refuse a merge, that the rolls' own "alias" can make
one, and above all that neither is allowed to act where the corpus is silent.
"""
import sqlite3

from etl.surnamepairs import (ALSO_KNOWN_AS, ONE_NAME, TWO_NAMES,
                              alias_pairs, alias_relation, classify, derive,
                              measure, seated_places, tied_places)


def _corpus(index=(), variants=(), entries=(), persons=()):
    """A tiny corpus with only the tables this module reads.

    ``index``: (headword, entry_type, county, see, volume). ``variants``:
    (canonical, variant, kind, volume). ``entries``: entry_text.
    ``persons``: (surname_key, surname, entry_count).
    """
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE printed_index (headword TEXT, entry_type TEXT,"
              " county TEXT, see TEXT, volume_ia_id TEXT)")
    c.executemany("INSERT INTO printed_index VALUES (?,?,?,?,?)", index)
    c.execute("CREATE TABLE printed_index_variants (canonical TEXT,"
              " variant TEXT, kind TEXT, volume_ia_id TEXT)")
    c.executemany("INSERT INTO printed_index_variants VALUES (?,?,?,?)",
                  variants)
    c.execute("CREATE TABLE entries (entry_text TEXT)")
    c.executemany("INSERT INTO entries VALUES (?)", [(e,) for e in entries])
    c.execute("CREATE TABLE persons (surname_key TEXT, surname TEXT,"
              " entry_count INT)")
    c.executemany("INSERT INTO persons VALUES (?,?,?)", persons)
    c.execute("CREATE TABLE name_xrefs (source_name TEXT, target_name TEXT,"
              " source_key TEXT, target_key TEXT, n_seen INT)")
    return c


def _seated(name, county, volumes):
    return [(name, "place", county, None, v) for v in volumes]


def _relation(rows, a, b):
    want = {a.lower(), b.lower()}
    for r in rows:
        if {r["a"].lower(), r["b"].lower()} == want:
            return r["relation"]
    return None


# --------------------------------------------------------------- the measure

def test_two_villages_seated_under_different_counties_are_two_names():
    """Melton is in Leicester and Milton is in Kent, and the editors say so
    volume after volume. No resemblance between the words outranks that."""
    c = _corpus(index=_seated("Melton", "leicester", "v1 v2 v3".split())
                + _seated("Milton", "kent", "v1 v2 v3".split()),
                persons=[("miltn", "Milton", 900), ("miltn", "Melton", 800)])
    assert _relation(derive(c), "Milton", "Melton") == TWO_NAMES


def test_one_village_the_editors_file_together_is_one_name():
    """Wyndesore is filed under Windsor, so the pair is not refused, however
    many volumes happen to head both."""
    c = _corpus(index=_seated("Windsor", "berks", "v1 v2 v3".split())
                + _seated("Wyndesore", "surrey", ["v1"]),
                variants=[("Windsor", "Wyndesore", "place", v)
                          for v in "v1 v2 v3 v4".split()],
                persons=[("windsr", "Windsor", 900),
                         ("windsr", "Wyndesore", 40)])
    assert _relation(derive(c), "Windsor", "Wyndesore") != TWO_NAMES


def test_a_trade_name_is_not_a_place_and_is_left_alone():
    """Butiller and Boteler are one family and neither is a village. The place
    index has no opinion, and answering anyway would refuse a good merge on
    silence, so the pair earns no row at all."""
    c = _corpus(persons=[("botlr", "Botiller", 2446), ("botlr", "Boteler", 57)])
    assert _relation(derive(c), "Botiller", "Boteler") is None


def test_one_volume_saying_it_is_a_scan_not_the_editors():
    """The bar is etl.people.MIN_XREF_VOLUMES and the reason is on the record:
    a single OCR'd cross-reference once moved 2,427 Giffard entries."""
    assert classify(apart=1, tied=0, bar=2) != TWO_NAMES
    assert classify(apart=2, tied=0, bar=2) == TWO_NAMES


def test_an_even_split_decides_nothing():
    assert classify(apart=3, tied=3, bar=2) not in (TWO_NAMES, ONE_NAME)


def test_a_shared_county_is_not_seating_them_apart():
    """Two headwords in one volume under the SAME county are the same place
    written twice, which is evidence for the pair and not against it."""
    c = _corpus(index=_seated("Hotham", "york", ["v1", "v2"])
                + _seated("Hothum", "york", ["v1", "v2"]))
    assert measure("Hotham", "Hothum", seated_places(c), tied_places(c)) == (0, 0)


# ----------------------------------------------------------- the rolls' word

def test_the_rolls_own_alias_joins_two_spellings():
    """"WILLIAM DE TWAMHULL alias DE TWAMHELLE". The sound key cannot reach
    this, because what differs is what the scanner did to the word."""
    c = _corpus(entries=["WILLIAM DE TWAMHULL alias DE TWAMHELLE of Kent"],
                persons=[("twamhl", "Twamhull", 9), ("twamhl", "Twamhelle", 2)])
    assert _relation(derive(c), "TWAMHULL", "TWAMHELLE") == ONE_NAME


def test_an_alias_between_unlike_names_is_a_man_not_a_name():
    """"Cauntelowe alias Bray" is one man who answered to two surnames.
    Merging the Cauntelowe and Bray families on that line would repeat the
    error this module exists to stop."""
    c = _corpus(entries=["John Cauntelowe alias Bray, knight"])
    assert _relation(derive(c), "Cauntelowe", "Bray") == ALSO_KNOWN_AS
    assert alias_relation("Cauntelowe", "Bray") == ALSO_KNOWN_AS
    assert alias_relation("Harleston", "Herlaston") == ONE_NAME


def test_two_forenames_are_not_two_surnames():
    """"Robert alias William" is a man's other Christian name, and the same
    span appears when a clerk writes both names out in full. etl.forenames
    already knows which words those are, so none are restated here."""
    assert alias_pairs(_corpus(entries=["Robert alias William, of Kent"])) == {}


def test_a_lower_case_word_after_alias_is_the_sentence_continuing():
    assert alias_pairs(_corpus(entries=["Held alias by the said John"])) == {}


# ----------------------------------------------------- what a caller may act on

def test_only_a_refusal_and_a_join_are_loaded(tmp_path):
    """also-known-as is a fact about a man and must license nothing."""
    from etl import surnamepairs
    path = str(tmp_path / "pairs.csv")
    surnamepairs.write([
        {"a": "Melton", "b": "Milton", "relation": TWO_NAMES},
        {"a": "Twamhull", "b": "Twamhelle", "relation": ONE_NAME},
        {"a": "Cauntelowe", "b": "Bray", "relation": ALSO_KNOWN_AS},
    ], path)
    surnamepairs._CACHE.clear()
    assert surnamepairs.are_two_names("Melton", "Milton", surnamepairs.load(path))
    assert surnamepairs.are_one_name(
        "Twamhull", "Twamhelle", surnamepairs.load(path, relation=ONE_NAME))
    assert not surnamepairs.are_two_names(
        "Cauntelowe", "Bray", surnamepairs.load(path))
    assert not surnamepairs.are_one_name(
        "Cauntelowe", "Bray", surnamepairs.load(path, relation=ONE_NAME))
    surnamepairs._CACHE.clear()


def test_a_curator_rejecting_a_row_withdraws_it(tmp_path):
    """Machine proposes, human disposes: a rejected refusal stops refusing."""
    from etl import surnamepairs
    path = str(tmp_path / "pairs.csv")
    surnamepairs.write([{"a": "Melton", "b": "Milton", "relation": TWO_NAMES,
                         "status": "rejected"}], path)
    surnamepairs._CACHE.clear()
    assert not surnamepairs.are_two_names("Melton", "Milton",
                                          surnamepairs.load(path))
    surnamepairs._CACHE.clear()


def test_a_missing_file_asserts_nothing(tmp_path):
    """The safe failure: no file, no refusals, no joins, and the pipeline
    behaves exactly as it did before this module existed."""
    from etl import surnamepairs
    path = str(tmp_path / "absent.csv")
    surnamepairs._CACHE.clear()
    assert surnamepairs.load(path) == set()
    assert surnamepairs.load(path, relation=ONE_NAME) == set()
    assert surnamepairs.why("Melton", "Milton", path) == ""
    surnamepairs._CACHE.clear()


def test_a_rerun_never_overwrites_a_human(tmp_path):
    from etl import surnamepairs
    path = str(tmp_path / "pairs.csv")
    surnamepairs.write([{"a": "Melton", "b": "Milton", "relation": TWO_NAMES,
                         "status": "confirmed", "note": "checked in v12"}], path)
    surnamepairs.write([{"a": "Melton", "b": "Milton", "relation": ONE_NAME,
                         "status": "proposed", "note": ""}], path)
    surnamepairs._CACHE.clear()
    rel, _, _ = surnamepairs.assertions(path)[("melton", "milton")]
    assert rel == TWO_NAMES
    surnamepairs._CACHE.clear()


# ---------------------------------------------------- bridging a key back to
# ---------------------------------------------------- the words it was about
#
# unify_families_by_index and the family page's autocombine both act on
# etl.phonetic.skeleton, which is many words folded into one. A merge can be
# justified about ONE pair of words and then carried out on skeletons that
# reach two families no one ever compared. These are the two real cases found
# chasing the owner's complaint on the served corpus: "Wheston. See
# Whetstone." (real, three volumes) skeletonises onto Weston (unrelated, a
# name attested in dozens of counties) and drags Whetstone's whole family
# in; "Boure" reached Bourne's page on a bare 0.909 spelling score with
# neither a shared key nor an xref to answer for it. Both are place-index
# questions surnamepairs can actually answer, once asked.

def test_dominant_seated_headword_prefers_the_better_attested_spelling():
    """Of everything sharing Weston's skeleton, "Weston" is what the index
    overwhelmingly seats; a name that is only ever a bare cross-reference
    target, never its own headword, must not win by being asked about
    first."""
    from etl.surnamepairs import _dominant_seated_headwords
    from etl.phonetic import skeleton
    c = _corpus(index=_seated("Weston", "bucks", ["v1", "v2", "v3"])
                + _seated("Whetstone", "leicester", ["v1", "v2"]))
    dom = _dominant_seated_headwords(c)
    assert dom[skeleton("Weston")] == "Weston"
    assert dom[skeleton("Whetstone")] == "Whetstone"


def test_dominant_seated_headword_needs_the_same_volume_bar_as_everything_else():
    """A headword seated in only one volume is a scan, not the editors, on
    the same reasoning MIN_XREF_VOLUMES already rests on, so it must not
    stand in as anyone's "dominant" spelling."""
    from etl.surnamepairs import _dominant_seated_headwords
    c = _corpus(index=_seated("Solo", "kent", ["v1"]))
    assert _dominant_seated_headwords(c) == {}


def test_near_spelling_is_the_auto_combine_bar_not_the_wider_suggestion_one():
    """Bourne/Boure (0.909) is what the family page silently combines with no
    click at all; Weston/Westbury share a four-letter prefix and would be
    OFFERED as a suggestion by web.analytics._name_match, but their combined
    score never reaches the stricter 0.88 the page requires before acting on
    its own, so this must say no to it -- that wider gate is answered by the
    xref-bridge path instead, not by this one."""
    from etl.surnamepairs import _near_spelling
    assert _near_spelling("Bourne", "Boure")
    assert not _near_spelling("Weston", "Westbury")
    assert not _near_spelling("Weston", "Whetstone")
    assert not _near_spelling("Weston", "Weston")           # nothing to ask


def test_family_bridge_resolves_an_xref_pair_to_its_skeletons_dominant_place():
    """The exact served-corpus case: the editors only ever wrote "Wheston.
    See Whetstone.", but skeleton("Wheston") is skeleton("Weston"), so the
    pair worth asking about is Weston/Whetstone, not Wheston/Whetstone (which
    the place index has no opinion on: Wheston is never its own headword)."""
    from etl.surnamepairs import _family_bridge_candidates
    c = _corpus(index=_seated("Weston", "bucks", ["v1", "v2", "v3", "v4"])
                + _seated("Whetstone", "leicester", ["v1", "v2"]))
    c.execute("INSERT INTO name_xrefs (source_name, target_name, n_seen)"
              " VALUES ('Wheston', 'Whetstone', 3)")
    pairs = {tuple(sorted((a.lower(), b.lower())))
             for a, b, _why in _family_bridge_candidates(c)}
    assert ("weston", "whetstone") in pairs


def test_family_bridge_finds_boure_against_bourne_with_no_xref_at_all():
    """Boure and Bourne share no key, no xref and no person record -- the
    only thing that ever put them on one page was a spelling score -- so the
    near-spelling half of the bridge has to find this pair with nothing but
    both being well-seated place headwords."""
    from etl.surnamepairs import _family_bridge_candidates
    c = _corpus(index=_seated("Bourne", "lincoln", ["v1", "v2", "v3"])
                + _seated("Boure", "dorset", ["v1", "v2"]))
    pairs = {tuple(sorted((a.lower(), b.lower())))
             for a, b, _why in _family_bridge_candidates(c)}
    assert ("boure", "bourne") in pairs


def test_family_bridge_costs_nothing_on_a_correct_xref():
    """Windsor/Wyndesore is the ONE_NAME case this module was built to get
    right; resolving it through the bridge must not manufacture a refusal
    where the index actually ties the two together."""
    c = _corpus(index=_seated("Windsor", "berks", ["v1", "v2", "v3"])
                + _seated("Wyndesore", "berks", ["v1", "v2", "v3"]),
                variants=[("Windsor", "Wyndesore", "place", v)
                          for v in "v1 v2 v3 v4".split()])
    c.execute("INSERT INTO name_xrefs (source_name, target_name, n_seen)"
              " VALUES ('Windsor', 'Wyndesore', 3)")
    assert _relation(derive(c), "Windsor", "Wyndesore") != TWO_NAMES


def test_derive_reaches_a_two_names_verdict_for_weston_and_whetstone():
    """End to end: the bridge candidate is worthless if `derive` cannot turn
    it into a verdict. The index has to seat the pair apart for this to
    fire, so the fixture gives Weston a county in every volume that also
    seats Whetstone, and none of them agree."""
    c = _corpus(index=_seated("Weston", "bucks", ["v1", "v2"])
                + _seated("Weston", "hereford", ["v3"])
                + _seated("Weston", "warwick", ["v4"])
                + _seated("Whetstone", "leicester", ["v1", "v2", "v3", "v4"]))
    c.execute("INSERT INTO name_xrefs (source_name, target_name, n_seen)"
              " VALUES ('Wheston', 'Whetstone', 3)")
    assert _relation(derive(c), "Weston", "Whetstone") == TWO_NAMES


def test_derive_reaches_a_two_names_verdict_for_bourne_and_boure():
    c = _corpus(index=_seated("Bourne", "lincoln", ["v1", "v2", "v3"])
                + _seated("Boure", "dorset", ["v1", "v2", "v3"]))
    assert _relation(derive(c), "Bourne", "Boure") == TWO_NAMES


# ------------------------------------------------ is a family held by sound
# ------------------------------------------------ alone, or by something else?
#
# "de Insula" (Lisle) held 25 forms on the served corpus, several of them
# ("Jussel", "Jocell'", "Ijaunceliui") with nothing tying them to Insula but
# a skeleton collision. These tests are that finding, made permanent.

def _persons_and_variants(c, person_variant_rows=()):
    """Add the tables `family_evidence_edges` reads that `_corpus` does not
    carry: `persons.id` (person_variant_coattestation_edges resolves a
    surname through `etl.people.parse_name`, keyed by person id) and
    `person_variants` itself. `person_variant_rows`: (person_id, full_name)."""
    c.execute("CREATE TABLE person_variants (person_id INT, variant_name TEXT)")
    c.executemany("INSERT INTO person_variants VALUES (?,?)", person_variant_rows)


class TestConnectedComponents:
    def test_an_unconnected_form_is_its_own_component(self):
        from etl.surnamepairs import connected_components
        forms = [("Insula", 100), ("Insala", 4), ("Ijaunceliui", 1)]
        edges = {frozenset(("insula", "insala"))}
        comps = connected_components(forms, edges)
        assert comps[0] == [("Insula", 100), ("Insala", 4)]
        assert comps[1] == [("Ijaunceliui", 1)]

    def test_a_fully_tied_group_is_one_component(self):
        from etl.surnamepairs import connected_components
        forms = [("Isle", 5), ("Lisle", 18), ("Lyle", 22)]
        edges = {frozenset(("isle", "lisle")), frozenset(("lisle", "lyle"))}
        assert len(connected_components(forms, edges)) == 1

    def test_the_heaviest_component_sorts_first(self):
        from etl.surnamepairs import connected_components
        forms = [("Rare", 1), ("Common", 900), ("RareToo", 1)]
        comps = connected_components(forms, {frozenset(("rare", "raretoo"))})
        assert comps[0] == [("Common", 900)]
        assert comps[1] == [("Rare", 1), ("RareToo", 1)]


class TestFamilyEvidenceEdges:
    def test_a_strong_xref_is_an_edge_a_weak_one_is_not(self):
        """The same MIN_XREF_VOLUMES doubt this whole module already holds
        every printed pairing to: one volume is a scan, not the editors."""
        from etl.surnamepairs import family_evidence_edges
        from etl.textnorm import fold_name
        c = _corpus()
        c.execute("INSERT INTO name_xrefs (source_name, target_name, n_seen)"
                  " VALUES ('Isle','Insula',24)")
        c.execute("INSERT INTO name_xrefs (source_name, target_name, n_seen)"
                  " VALUES ('Giyfford','Clifford',1)")
        edges = family_evidence_edges(c)
        assert frozenset((fold_name("Isle"), fold_name("Insula"))) in edges
        assert frozenset((fold_name("Giyfford"), fold_name("Clifford"))) not in edges

    def test_an_index_person_variant_is_an_edge(self):
        from etl.surnamepairs import family_evidence_edges
        from etl.textnorm import fold_name
        c = _corpus(variants=[("Especer", "Spicer", "person", "v1")])
        edges = family_evidence_edges(c)
        assert frozenset((fold_name("Especer"), fold_name("Spicer"))) in edges

    def test_a_place_variant_does_not_leak_into_the_person_edges(self):
        from etl.surnamepairs import family_evidence_edges
        from etl.textnorm import fold_name
        c = _corpus(variants=[("Windsor", "Wyndesore", "place", "v1")])
        edges = family_evidence_edges(c)
        assert frozenset((fold_name("Windsor"), fold_name("Wyndesore"))) not in edges

    def test_an_alias_is_an_edge(self):
        from etl.surnamepairs import family_evidence_edges
        from etl.textnorm import fold_name
        c = _corpus(entries=["William de Twamhull alias de Twamhelle, knight"])
        edges = family_evidence_edges(c)
        assert frozenset((fold_name("Twamhull"), fold_name("Twamhelle"))) in edges

    def test_two_spellings_on_one_persons_own_variant_list_are_an_edge(self):
        """The base extractor's own opinion that these are one man's
        spellings -- weaker than an editor's word, but a different witness
        than the skeleton that put them in the same key to begin with."""
        from etl.surnamepairs import family_evidence_edges
        from etl.textnorm import fold_name
        c = _corpus()
        _persons_and_variants(c, [(1, "Robert Jocell"), (1, "Robert Isle")])
        edges = family_evidence_edges(c)
        assert frozenset((fold_name("Jocell"), fold_name("Isle"))) in edges

    def test_two_forms_on_different_persons_records_are_not_an_edge(self):
        """The base-extractor signal is per PERSON, not per surname pool --
        two different men attested under two different spellings say
        nothing about whether the spellings are the same name."""
        from etl.surnamepairs import family_evidence_edges
        from etl.textnorm import fold_name
        c = _corpus()
        _persons_and_variants(c, [(1, "Robert Jocell"), (2, "Walter Jussel")])
        edges = family_evidence_edges(c)
        assert frozenset((fold_name("Jocell"), fold_name("Jussel"))) not in edges

    def test_insula_and_jussel_end_up_in_different_components(self):
        """The served-corpus finding, reproduced end to end: Isle is tied to
        Insula by a strong xref; Jussel, Jocell' and Ijaunceliui are tied to
        nothing at all, and must not merely be flagged -- they must actually
        fall out of Insula's component."""
        from etl.surnamepairs import family_evidence_edges, connected_components
        c = _corpus()
        c.execute("INSERT INTO name_xrefs (source_name, target_name, n_seen)"
                  " VALUES ('Isle','Insula',24)")
        _persons_and_variants(c, [])
        edges = family_evidence_edges(c)
        forms = [("Insula", 3722), ("Isle", 11), ("Jussel", 3),
                 ("Jocell'", 4), ("Ijaunceliui", 1)]
        comps = connected_components(forms, edges)
        core = {s for s, _ in comps[0]}
        assert core == {"Insula", "Isle"}
        orphaned = {s for c_ in comps[1:] for s, _ in c_}
        assert orphaned == {"Jussel", "Jocell'", "Ijaunceliui"}
