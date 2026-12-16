"""The editors' subject vocabulary: what gets in, what is refused, and why."""
import sqlite3

from etl.subjectvocab import (confidence, corpus_reach, entries_using,
                              evidence_grade, extract_terms, head_shape_reason,
                              index_depth, measure, normalize_head, says_term,
                              singular, term_evidence, term_tokens, vocabulary,
                              volume_unevenness)


def _db():
    """Two scanned volumes with a printed index apiece. Volume A's index files
    'Pilgrimage'; volume B uses the word but never indexed it, which is the
    whole shape of the problem this module measures."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, page_number INTEGER, entry_text TEXT);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, surname TEXT);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " forename TEXT, county TEXT, entry_type TEXT, page_refs TEXT);"
        "INSERT INTO volumes VALUES (1,'patent/ia_volA'),(2,'patent/ia_volB');"
        "INSERT INTO persons VALUES (1,'Peverel'),(2,'Pardon'),(3,'Chace');"
        "INSERT INTO locations VALUES (1,'Kirkeby');")
    text = [
        (1, 1, 5, "Licence for John to go on pilgrimage to Compostella."),
        (2, 1, 5, "Grant of a messuage in Kirkeby to Peverel."),
        (3, 1, 6, "Pardon of the murage of the town."),
        (4, 2, 5, "Protection for pilgrims setting out on pilgrimage."),
        (5, 2, 6, "Grant of pontage for three years."),
    ]
    # Two heads our own persons table also reads as families, which is the
    # contested case. 'Pardon' sits on six pages the editors cite out of a
    # volume of thirty-eight, which is what makes their citation evidence;
    # 'Chace' is printed just as often and cited nowhere.
    text += [(100 + i, 1, 10 + i, "The king grants a pardon to him.")
             for i in range(6)]
    text += [(200 + i, 1, 20 + i, "Grant of land in the chace to the abbot.")
             for i in range(30)]
    c.executemany("INSERT INTO entries VALUES (?,?,?,?,?)",
                  [(i, f"e{i}", v, p, t) for i, v, p, t in text])
    idx = [
        # Volume A indexes pilgrimage and murage; both volumes print pontage.
        ("volA", "Pilgrimage", "", "", "person", "[5]"),
        ("volB", "Pilgrimage", "", "", "subject", "[]"),
        ("volA", "Murage", "", "", "subject", "[6]"),
        ("volB", "Murage", "", "", "subject", "[]"),
        ("volA", "Pontage", "", "", "subject", "[]"),
        ("volB", "Pontage", "", "", "subject", "[6]"),
        # things that must never become subject terms
        ("volA", "Peverel", "John", "", "person", "[5]"),
        ("volB", "Peverel", "Hugh", "", "person", "[5]"),
        ("volA", "Kirkeby", "", "", "place", "[5]"),
        ("volB", "Kirkeby", "", "", "place", "[5]"),
        ("volA", "Compostella", "", "", "place", "[5]"),
        ("volB", "Compostella", "", "", "subject", "[5]"),
        ("volA", "Hereford", "", "Hereford", "subject", "[5]"),
        ("volB", "Hereford", "", "Hereford", "subject", "[5]"),
        ("volA", "Such", "", "", "subject", "[5]"),
        ("volB", "Such", "", "", "subject", "[5]"),
        ("volA", "eee ae", "", "", "subject", "[5]"),
        ("volB", "eee ae", "", "", "subject", "[5]"),
        ("volA", "Wardship", "", "", "subject", "[5]"),   # one volume only
        # the contested pair: a family name to us, a subject to the editors
        ("volA", "Pardon", "", "", "subject", "[10,11,12,13,14,15]"),
        ("volB", "Pardon", "", "", "person", "[]"),
        ("volA", "Chace", "", "", "subject", "[]"),
        ("volB", "Chace", "", "", "subject", "[]"),
    ]
    c.executemany("INSERT INTO printed_index VALUES (?,?,?,?,?,?)", idx)
    c.commit()
    return c


def test_run_on_marks_do_not_split_a_head_in_two():
    """The printers' repeat marks are read as text, so the same head arrives
    spelled several ways and would look like several one-volume heads."""
    for raw in ("» Pilgrimage,", "  Pilgrimage.", ">Pilgrimage", "+ Pilgrimage"):
        assert normalize_head(raw) == "Pilgrimage", raw


def test_a_refused_head_can_always_be_named():
    assert head_shape_reason("pilgrimage") is None
    assert head_shape_reason("hue and cry") is None
    assert head_shape_reason("john de warenne") == "person shaped"
    assert head_shape_reason("master robert") == "person shaped"
    assert head_shape_reason("chancery at") == "torn fragment"
    assert head_shape_reason("of ireland") == "torn fragment"
    assert head_shape_reason("such") == "torn fragment"
    for junk in ("eee ae", "pe ee", "sss", "ee"):
        assert head_shape_reason(junk) == "not a clean string", junk


def test_the_calendars_own_case_is_what_separates_a_subject_from_a_name():
    """A place or surname is capitalised wherever the calendar prints it; a
    subject is a common noun. Nothing else tells Forest the family from
    forest the thing."""
    terms, contested, rejected = extract_terms(_db(), min_uses=1)
    assert set(terms) == {"pilgrimage", "murage", "pontage"}
    assert rejected["in the gazetteer"] >= 1
    assert rejected["the editors gave it a county"] >= 1
    assert rejected["printed by one volume only"] >= 1
    assert rejected["the calendar capitalises it, so it names something"] >= 1
    # 'Peverel' is capitalised wherever the calendar prints it, so the case
    # test settles it and the surname list is never asked. The heads the
    # calendar prints lower-case are the ones held back for the editors.
    assert "peverel" not in contested and "peverel" not in terms
    assert set(contested) == {"pardon", "chace"}


def test_a_head_our_surname_list_claims_needs_the_editors_to_free_it():
    """"Pardon", "Butler" and "Coroner" are families as well as subjects, so
    the surname list cannot have the last word. It gets the first: a head it
    claims is admitted only where the editors' own page references bear the
    subject out. Both are printed lower-case just as often; only one is cited."""
    conn = _db()
    terms, evidence, rejected = vocabulary(conn, min_uses=1)
    assert "pardon" in terms, "the editors cited six pages for it"
    assert terms["pardon"]["contested"] is True
    assert "chace" not in terms, "printed as often, cited nowhere"
    assert rejected["our own extraction reads it as a surname"] == 1
    assert set(terms) == {"pilgrimage", "murage", "pontage", "pardon"}


def test_a_head_one_volume_prints_is_not_yet_a_term():
    """More than one volume printing it is the general test that an index
    string is real rather than an OCR misreading."""
    terms, _c, _r = extract_terms(_db(), min_uses=1)
    assert "wardship" not in terms


def test_evidence_names_the_volumes_that_use_a_term_but_never_indexed_it():
    conn = _db()
    terms, _c, _r = extract_terms(conn, min_uses=1)
    ev = term_evidence(conn, terms)
    p = ev["pilgrimage"]
    assert p["index_volumes"] == 2 and p["corpus_volumes"] == 2
    m = ev["murage"]
    assert m["index_volumes"] == 2, "both volumes print the head"
    # volB uses 'pontage' and indexes it; volA neither. No gap either way.
    assert ev["pontage"]["gap_volumes"] == 0
    # the reviewer's evidence is an entry the editors cited AND that says it
    assert p["example_entries"] == ["e1"]


def test_page_refs_that_were_never_read_are_reported_as_such():
    """A term whose page references the index scan lost is not thereby
    refuted, and must not be scored as if it had been tested."""
    assert evidence_grade({"cited_pages": 0, "page_lift": 0.0}) \
        == "no page refs survived the index scan"
    assert evidence_grade({"cited_pages": 2, "page_lift": 9.0}) \
        == "too few cited pages to test"
    assert evidence_grade({"cited_pages": 40, "page_lift": 9.0}) \
        == "cited pages bear it out"
    assert evidence_grade({"cited_pages": 40, "page_lift": 1.4}) \
        == "the word is too common for the page refs to single it out"
    assert evidence_grade({"cited_pages": 40, "page_lift": 0.2}) \
        == "cited pages contradict it"


def test_the_measurement_counts_what_the_report_quotes():
    m = measure(_db(), min_uses=1)
    assert m["index_records"] == 23
    assert m["terms"] == 4
    assert m["entries_per_printed_page"] == 1     # one page holds two entries
    # e1 e3 e4 e5 and the six pardons. e2 mentions no term, and the thirty
    # 'chace' entries do not count: the term they use was refused.
    assert m["tagged_entries"] == 10
    assert sum(m["grades"].values()) == m["terms"]
    assert sum(m["tiers"].values()) == m["terms"]


# ---------------------------------------------------------------------------
# The matcher: what an entry has to say before a term may claim it
# ---------------------------------------------------------------------------

def test_a_plural_is_folded_and_a_stem_is_not():
    """The whole reason this is a plural fold and not a stemmer. Porter, which
    the corpus full-text index uses, folds "Alien" and "Alienations" together
    and offered the same 15,370 entries for both, where the words themselves
    are in 5,053 and 9,048."""
    assert singular("deodands") == "deodand"
    assert singular("abbeys") == "abbey"
    assert singular("quarries") == "quarry"
    assert singular("churches") == "church"
    assert singular("alienations") == "alienation"
    assert singular("alien") == "alien"
    assert singular("alienations") != singular("aliens")
    # not plurals: an -ss word, and the Latin the calendar quotes
    for kept in ("mass", "prius", "assisis"):
        assert singular(kept) == kept, kept


def test_a_term_is_matched_whole_and_in_order():
    assert says_term("Pardon of the murage of the town.", ("murage",))
    assert says_term("Grant of pontages for life.", ("pontage",))
    assert not says_term("Grant of demurage rights.", ("murage",))
    # a phrase keeps its grammar word, because the calendar prints it
    assert says_term("Writ of hue and cry issued.", term_tokens("hue and cry"))
    assert not says_term("Hue was raised, and cry followed.",
                         term_tokens("hue and cry"))


def test_the_one_pass_scan_and_the_single_term_lookup_agree():
    """corpus_reach does for a vocabulary what entries_using does for one term,
    and a disagreement between them would be a silent wrong count."""
    conn = _db()
    terms, _c, _r = extract_terms(conn, min_uses=1)
    reach = corpus_reach(conn, terms, keep_entries=terms)
    for key in terms:
        assert reach[key]["entry_ids"] == entries_using(conn, key), key
    assert reach["pilgrimage"]["entries"] == 2       # e1 and e4
    assert reach["murage"]["entries"] == 1


def test_thin_evidence_is_called_uncertain_and_never_hidden():
    """The project's three-level evidence language, not a score."""
    borne_out = {"cited_pages": 40, "page_lift": 9.0, "uses": 900,
                 "corpus_entries": 40}
    assert confidence(borne_out) == "exact"
    assert confidence(dict(borne_out, page_lift=1.4)) == "inferred"
    assert confidence(dict(borne_out, page_lift=0.2)) == "uncertain"
    # said four times by the whole calendar: a fair guess, not a finding
    assert confidence(dict(borne_out, page_lift=1.4, uses=4)) == "uncertain"
    assert confidence(dict(borne_out, page_lift=1.4, corpus_entries=0)) \
        == "uncertain"


# ---------------------------------------------------------------------------
# Unevenness: the same vocabulary held against each volume's own index
# ---------------------------------------------------------------------------

def test_unevenness_is_measured_against_the_volume_that_indexed_the_term():
    """Volume B's entries say 'pilgrimage' and its index files the head, so it
    has no gap there; volume A files 'murage' and B does not, and B never uses
    the word either, so B is not charged with a gap it does not have."""
    conn = _db()
    terms, _ev, _r = vocabulary(conn, min_uses=1)
    rows = {r["volume"]: r for r in volume_unevenness(conn, terms)}
    assert rows["volA"]["terms_used"] == 3     # pilgrimage, murage, pardon
    assert rows["volA"]["terms_indexed"] == 3
    assert rows["volA"]["terms_in_gap"] == 0
    assert rows["volB"]["terms_used"] == 2          # pilgrimage, pontage
    assert rows["volB"]["terms_in_gap"] == 0
    assert all(r["has_printed_index"] for r in rows.values())


def test_a_volume_index_is_judged_against_the_corpus_not_an_ideal():
    """No editor indexes everything, so the question is only whether this one
    was as thorough as the rest."""
    median = 0.5
    keeping_pace = {"has_printed_index": True, "terms_used": 100,
                    "share_indexed": 0.6}
    assert index_depth(keeping_pace, median) \
        == "its index keeps pace with the corpus"
    assert index_depth(dict(keeping_pace, share_indexed=0.3), median) \
        == "its index files less than the corpus habit"
    assert index_depth(dict(keeping_pace, share_indexed=0.01), median) \
        == "its index files almost none of what its entries discuss"
    assert index_depth(dict(keeping_pace, has_printed_index=False), median) \
        == "no printed index in the corpus"
