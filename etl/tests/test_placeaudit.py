"""The editors' index decides which places are which; a spelling cannot."""
import csv
import os
import sqlite3

import pytest

from etl.locations import CERTAINTY_SCORE, Gazetteer, location_index
from etl.placeaudit import (FOLDABLE, county_key, fold_conflicts,
                            geocode_disputes, identity_rows, identity_verdict,
                            index_authority, refuted_gazetteer_keys)


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " county TEXT, latitude REAL, longitude REAL, geocoding_source TEXT,"
        " entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER, variant_name TEXT, frequency INTEGER,"
        " UNIQUE(location_id, variant_name));"
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY,"
        " volume_ia_id TEXT, headword TEXT, entry_type TEXT, county TEXT,"
        " see TEXT);")
    return c


def _index(conn, rows):
    conn.executemany(
        "INSERT INTO printed_index (volume_ia_id, headword, entry_type, county)"
        " VALUES ('v', ?, 'place', ?)", rows)


# ---------------------------------------------------------------------------
# The authority itself
# ---------------------------------------------------------------------------
def test_the_index_is_read_as_an_authority_on_places(conn):
    _index(conn, [("Southwark", "Surrey")] * 4 + [("Southwick", "Hants")] * 3)
    a = index_authority(conn)
    assert a.names_a_place("Southwark")
    # 'co. Hants' and 'co. Southampton' are Hampshire: the editors' printed
    # abbreviations are expanded by etl.counties, not compared as strings.
    assert a.counties("Southwark") != a.counties("Southwick")
    assert a.counties("Southwark") == {county_key("Surrey")}
    assert a.counties("Southwick") == {county_key("Hampshire")}


def test_one_reading_of_one_line_is_not_an_authority(conn):
    """33,535 of the harvested place headwords occur exactly once, so a floor
    is not optional: below it the headword is as likely to be scanner noise."""
    _index(conn, [("Sowthwarke", "Surrey")])
    assert not index_authority(conn).names_a_place("Sowthwarke")


def test_a_database_without_indexes_yields_an_empty_authority():
    c = sqlite3.connect(":memory:")
    a = index_authority(c)
    assert len(a) == 0 and not a.names_a_place("Southwark")


def test_an_index_harvest_without_a_see_column_is_still_an_authority():
    """The schema grew a see column; a corpus built before it must not make
    the whole authority disappear, which would silently restore every fold
    this pass exists to refuse."""
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE printed_index (headword TEXT, entry_type TEXT,"
              " county TEXT)")
    c.executemany("INSERT INTO printed_index VALUES (?,'place',?)",
                  [("Southwark", "Surrey")] * 4)
    assert index_authority(c).names_a_place("Southwark")


def test_the_editors_own_cross_reference_is_evidence_not_a_verdict(conn):
    """"Waleden, co. Essex. See Walden." is the editors saying these are one
    place, and the harvested see-column is also OCR of a running index that
    says "Loes. See Wykke-". So it is recorded and never acted on; the gated
    pass that acts on it is geofill.merge_from_index."""
    conn.executemany(
        "INSERT INTO printed_index (volume_ia_id, headword, entry_type,"
        " county, see) VALUES ('v',?,'place',?,?)",
        [("Waleden", "Essex", "Walden")] * 4 + [("Walden", "Essex", None)] * 22)
    a = index_authority(conn)
    assert a.cross_referenced("waleden", "walden")
    assert a.cross_referenced("walden", "waleden")      # either direction
    rows = identity_rows([("waleden", "walden")], a)
    assert rows and rows[0]["editors_see_ref"] == "yes"
    assert rows[0]["verdict"] not in ("same-word",)     # still not a fold


# ---------------------------------------------------------------------------
# A. Is this spelling that one misread, or another place?
# ---------------------------------------------------------------------------
def test_two_counties_means_two_places(conn):
    """Southwark is in Surrey and Southwick is in Hampshire; two letters
    apart and two counties apart. This is the error that put every entry
    dated at Southwark into Wiltshire."""
    _index(conn, [("Southwark", "Surrey")] * 26
           + [("Southwick", "Hants")] * 14)
    verdict, ev = identity_verdict("southwark", "southwick",
                                   index_authority(conn))
    assert verdict == "different-place"
    assert verdict not in FOLDABLE
    assert ev["counties_spelling"] == county_key("Surrey")
    assert ev["counties_read_as"] == county_key("Southampton")   # = Hampshire


def test_punctuation_is_not_a_different_place(conn):
    """"Merton'" is Merton. The apostrophe is the scanner, and refusing to
    fold it would split one place in two."""
    _index(conn, [("Merton", "Surrey")] * 58)
    verdict, _ = identity_verdict("merton'", "merton", index_authority(conn))
    assert verdict == "same-word" and verdict in FOLDABLE


def test_a_spelling_the_editors_never_set_leaves_the_caller_alone(conn):
    _index(conn, [("Westminster", "Middlesex")] * 9)
    verdict, _ = identity_verdict("weatminster", "westminster",
                                  index_authority(conn))
    assert verdict == "index-silent" and verdict in FOLDABLE


def test_a_rare_spelling_in_the_same_county_is_a_misreading(conn):
    """"Doneaster" is Doncaster misread: same county, and the editors set it
    four times against thirty-five."""
    _index(conn, [("Doneaster", "Yorkshire")] * 4
           + [("Doncaster", "Yorkshire")] * 35)
    verdict, _ = identity_verdict("doneaster", "doncaster",
                                  index_authority(conn))
    assert verdict == "misreading" and verdict in FOLDABLE


def test_two_well_set_names_in_one_county_are_not_folded(conn):
    """Tadcaster and Doncaster are both in Yorkshire, both well set, and
    forty miles apart. The rolls do not say they are one place, so nothing is
    folded and a human is asked."""
    _index(conn, [("Tadcaster", "Yorkshire")] * 16
           + [("Doncaster", "Yorkshire")] * 35)
    verdict, _ = identity_verdict("tadcaster", "doncaster",
                                  index_authority(conn))
    assert verdict == "contested" and verdict not in FOLDABLE


# ---------------------------------------------------------------------------
# B. One fold, several places
# ---------------------------------------------------------------------------
def _places(conn, rows):
    conn.executemany(
        "INSERT INTO locations (id, canonical_name, county, latitude,"
        " longitude, geocoding_source, entry_count) VALUES (?,?,?,?,?,?,?)",
        rows)


def test_scanner_copies_are_told_from_two_places(conn):
    _places(conn, [
        (1, "Westminster", "Middlesex", 51.50098, -0.126143, "os_gazetteer",
         215759),
        (2, "W Estminster", None, None, None, "none", 253),
        (3, "West Minster", "Kent", 51.429536, 0.751782, "os_gazetteer", 10),
    ])
    by_fold = {r["fold"]: r for r in fold_conflicts(conn, index_authority(conn))}
    assert by_fold["westminster"]["verdict"] == "two-places"
    assert by_fold["westminster"]["max_km"] > 15


def test_one_place_written_badly_is_not_two_places(conn):
    _places(conn, [
        (1, "Westminster", "Middlesex", 51.50098, -0.126143, "os_gazetteer", 9),
        (2, "W Estminster", None, None, None, "none", 253),
        (3, "Wes Tminster", None, None, None, "none", 10),
    ])
    by_fold = {r["fold"]: r for r in fold_conflicts(conn, index_authority(conn))}
    assert by_fold["westminster"]["verdict"] == "scanner-copies"


def test_half_an_inverted_headword_is_told_from_a_shared_spelling(conn):
    """The printed indexes set "Stratford, Bishops" for Bishop's Stratford.
    Harvesting the inversion files "Bishops" as a spelling of Stratford AND of
    Hatfield AND of Auckland, and no vocabulary is needed to see it: nothing
    is CALLED Bishops, and three separate places answer to it."""
    _places(conn, [
        (1, "Stratford", "Essex", 51.5, 0.0, "os_gazetteer", 5),
        (2, "Hatfield", "Hertfordshire", 51.76, -0.22, "os_gazetteer", 5),
        (3, "Auckland", "Durham", 54.66, -1.68, "os_gazetteer", 5),
        (4, "Newton", "Kent", 51.2, 0.9, "os_gazetteer", 5),
        (5, "Newton", "Lancashire", 53.7, -2.7, "os_gazetteer", 5),
    ])
    conn.executemany(
        "INSERT INTO location_variants (location_id, variant_name, frequency)"
        " VALUES (?,?,1)",
        [(1, "Bishops"), (2, "Bishops"), (3, "Bishops")])
    by_fold = {r["fold"]: r for r in fold_conflicts(conn, index_authority(conn))}
    assert by_fold["bishops"]["verdict"] == "half-a-headword"
    # two Newtons honestly share a name, and that is a different situation
    assert by_fold["newton"]["verdict"] == "two-places"
    assert "bishops" not in location_index(conn)     # still never guessed at


# ---------------------------------------------------------------------------
# C. A dot its own file refutes
# ---------------------------------------------------------------------------
HEAD = ("medieval_name,matched_name,latitude,longitude,confidence,"
        "postcode_district,county_unitary,region,country\n")


def _gaz(tmp_path, rows):
    p = tmp_path / "place_name_mapping_os.csv"
    p.write_text(HEAD + "".join(rows), encoding="utf-8")
    return str(p)


TEMPLE = ['"New Temple, London",Temple,658729.0,331136.0,exact,EH23,'
          'Midlothian,Scotland,Scotland\n',
          '"The Temple, Paris",Temple,658729.0,331136.0,exact,EH23,'
          'Midlothian,Scotland,Scotland\n']
WESTM = ["Westminster,City of Westminster,179670.0,530162.0,exact,SW1A,"
         "Greater London,London,England\n",
         "Wesminster,City of Westminster,179670.0,530162.0,exact,SW1A,"
         "Greater London,London,England\n"]


def test_one_dot_cannot_be_two_places(tmp_path):
    """The New Temple in London and the Temple in Paris were given the same
    coordinate, in Midlothian. No outside authority is needed to know that at
    most one of them can be right."""
    rows = geocode_disputes(_gaz(tmp_path, TEMPLE))
    assert {r["verdict"] for r in rows} == {"one-dot-many-names"}
    assert len(rows) == 2


def test_spellings_of_one_name_share_a_dot_legitimately(tmp_path):
    """Westminster and Wesminster are one place misread, and the dot is
    theirs. Refusing it would unplace the most-used dateline in the corpus."""
    assert geocode_disputes(_gaz(tmp_path, WESTM)) == []


def test_a_gloss_in_brackets_is_not_a_second_name(tmp_path):
    """This file writes the medieval spelling in parentheses: "Oakham
    (Ocham)" is one place said twice."""
    rows = geocode_disputes(_gaz(tmp_path, [
        "Oakham,Oakham,301000.0,486000.0,exact,LE15,Rutland,East Midlands,"
        "England\n",
        "Oakham (Ocham),Oakham,301000.0,486000.0,exact,LE15,Rutland,"
        "East Midlands,England\n"]))
    assert rows == []


def test_a_name_wholly_in_brackets_is_still_the_name(tmp_path):
    """"[Clarendon]" is the editors supplying a dateline they had to infer,
    not a gloss on some other word: cutting the brackets out leaves nothing."""
    rows = geocode_disputes(_gaz(tmp_path, [
        "Clarendon,Clarendon,530000.0,418000.0,exact,SP5,Kent,South East,"
        "England\n",
        "[Clarendon],Clarendon,530000.0,418000.0,exact,SP5,Kent,South East,"
        "England\n"]))
    assert rows == []


def test_a_refuted_dot_is_not_served_but_the_place_remains(tmp_path):
    g = Gazetteer(_gaz(tmp_path, TEMPLE))
    assert g.lookup("New Temple, London") is None
    assert "new temple, london" in g.by_key         # the place still exists
    assert g.by_key["new temple, london"]["county"] is None


def test_a_curator_can_reprieve_a_dot(tmp_path):
    """Machine proposes, human disposes: `confirmed` puts the dot back."""
    path = _gaz(tmp_path, TEMPLE)
    decisions = tmp_path / "place_geocode_disputes.csv"
    with open(decisions, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["medieval_name", "status"])
        w.writerow(["New Temple, London", "confirmed"])
    keys = refuted_gazetteer_keys(path, str(decisions))
    assert "new temple, london" not in keys
    assert "the temple, paris" in keys


def test_a_missing_audit_never_unplaces_the_map(tmp_path):
    """Every failure path here has to be the old behaviour, not an empty
    map."""
    g = Gazetteer(_gaz(tmp_path, WESTM), refuse=set())
    assert g.lookup("Westminster")["lat"] is not None
    assert refuted_gazetteer_keys(
        _gaz(tmp_path, WESTM), os.path.join(str(tmp_path), "missing.csv")) \
        == set()


def test_certainty_says_in_a_word_how_much_of_the_name_matched(tmp_path):
    """The file calls all 504 of its matches 'exact', including the four
    places in France it put in Leicestershire. The three words are the ones
    `entries.date_confidence` already uses, so the site has one vocabulary for
    how sure it is of anything."""
    g = Gazetteer(_gaz(tmp_path, [
        "Oakham,Oakham,301000.0,486000.0,exact,LE15,Rutland,E,England\n",
        "Westminster,City of Westminster,179670.0,530162.0,exact,SW1A,"
        "Greater London,London,England\n",
        "Amiens,Maidens,600000.0,200000.0,exact,X,Ayrshire,S,Scotland\n"]))
    assert g.by_key["oakham"]["certainty"] == "exact"        # matched itself
    assert g.by_key["westminster"]["certainty"] == "inferred"  # more words
    assert g.by_key["amiens"]["certainty"] == "uncertain"    # something else
    # the number the map still filters on is derived FROM the word, so the
    # two can never disagree about the same dot
    for key in ("oakham", "westminster", "amiens"):
        assert g.by_key[key]["confidence"] == \
            CERTAINTY_SCORE[g.by_key[key]["certainty"]]


# ---------------------------------------------------------------------------
# Which of these the corpus settles on its own
# ---------------------------------------------------------------------------
def _place(conn, name, county=None, lat=None, src="none", n=0):
    conn.execute(
        "INSERT INTO locations (canonical_name, county, latitude, longitude,"
        " geocoding_source, entry_count) VALUES (?,?,?,?,?,?)",
        (name, county, lat, None if lat is None else 0.0, src, n))


def _settled(conn, vetoed=None):
    from etl.placeaudit import settled_folds
    settled, asked = settled_folds(conn, index_authority(conn), vetoed)
    return {d["spelling"]: d["place"] for d in settled}, \
           {d["spelling"]: d["reason"] for d in asked}


def test_a_margin_spelling_of_one_grounded_place_is_settled(conn):
    """The complaint: "Gloucester 2211 / Gloucestre 216 -> probably should be
    combined no?". Gloucester is in the gazetteer with a county and a dot;
    Gloucestre reached the table by being written in a margin, is one
    transposition away, and is written a fraction as often. Nothing in the
    corpus dissents, so nothing is gained by asking a person."""
    _place(conn, "Gloucester", county="Gloucestershire", lat=51.86,
           src="os_gazetteer", n=2211)
    _place(conn, "Gloucestre", n=216)
    settled, _ = _settled(conn)
    assert settled == {"Gloucestre": "Gloucester"}


def test_a_second_place_one_letter_further_out_is_never_settled(conn):
    """The guard that matters, and it is not hypothetical: Somerset had
    exactly one neighbour within the allowance, Somerton, and folding it would
    have moved 315 entries from a county into a town. Stanwell had exactly
    one, Barnwell, which `etl.placeaudit` exists because of. "Only one
    candidate" is evidence only when the candidate set is complete, so the
    answer must survive a looser bar."""
    _place(conn, "Nottingham", county="Nottinghamshire", lat=52.9,
           src="os_gazetteer", n=4917)
    _place(conn, "Cottingham", county="Yorkshire", lat=53.7,
           src="os_gazetteer", n=300)
    _place(conn, "Notingham", n=194)
    settled, asked = _settled(conn)
    assert settled == {}
    assert "Notingham" in asked


def test_two_grounded_places_are_never_folded_together(conn):
    """Shirborn and Shirborne are one letter apart and the editors' index is
    silent on both, which is exactly the shape that gets settled elsewhere.
    They are Sherborne in Dorset and Sherburn in Yorkshire, and the curator
    kept them apart. What refuses them here is that BOTH are grounded: a place
    the gazetteer knows is not a misreading of another one."""
    _place(conn, "Shirborne", county="Dorset", lat=50.9, src="os_gazetteer",
           n=400)
    _place(conn, "Shirborn", county="Yorkshire", lat=53.8, src="os_gazetteer",
           n=12)
    settled, _ = _settled(conn)
    assert settled == {}


def test_a_curator_veto_outranks_every_measurement(conn):
    """A pair the decisions file keeps apart stays apart however the measures
    fall. This is the direction the project has been burned in, so the refusal
    is unconditional rather than another input to the sum."""
    from etl.textnorm import fold_name
    _place(conn, "Gloucester", county="Gloucestershire", lat=51.86,
           src="os_gazetteer", n=2211)
    _place(conn, "Gloucestre", n=216)
    veto = {frozenset((fold_name("Gloucestre"), fold_name("Gloucester")))}
    settled, _ = _settled(conn, vetoed=veto)
    assert settled == {}


def test_a_spelling_written_nearly_as_often_is_not_a_slip(conn):
    """A misreading is far rarer than the word it misreads, because the same
    type was set once and proofread. A spelling written a third as often as
    the place is something else, and the corpus is not asked to guess what."""
    _place(conn, "Kenilworth", county="Warwickshire", lat=52.3,
           src="os_gazetteer", n=100)
    _place(conn, "Kenilwerth", n=60)
    settled, asked = _settled(conn)
    assert settled == {}
    assert "Kenilwerth" in asked


def test_the_editors_index_can_veto_a_settlement(conn):
    """When the index seats the two spellings in counties that do not overlap
    it has said they are two places, and that outranks the spelling."""
    _index(conn, [("Southwark", "Surrey")] * 4 + [("Southwick", "Hants")] * 4)
    _place(conn, "Southwark", county="Surrey", lat=51.5, src="os_gazetteer",
           n=900)
    _place(conn, "Southwick", n=6)
    settled, asked = _settled(conn)
    assert settled == {}
    assert "different-place" in asked.get("Southwick", "")


def test_a_scribal_abbreviation_is_left_to_the_pass_that_expands_them(conn):
    """Glouc' is Gloucester, and edit distance is the wrong instrument for
    saying so: the true expansion is usually further from the abbreviation
    than some wrong place is. Norhampt' has Norham within the allowance and
    Northampton outside it."""
    _place(conn, "Gloucester", county="Gloucestershire", lat=51.86,
           src="os_gazetteer", n=2211)
    _place(conn, "Glouc'", n=169)
    settled, asked = _settled(conn)
    assert settled == {}
    assert "abbreviation" in asked.get("Glouc'", "")


def test_acting_never_overwrites_a_verdict(tmp_path):
    """`act_on_proposals` is the other half of the machine-proposes contract.
    It may move a row from proposed, and from nothing else: a curator's
    confirmed or rejected row, and a row an earlier run already acted on, come
    through untouched."""
    import csv as _csv
    from etl.io import ACTED, act_on_proposals
    path = tmp_path / "d.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = _csv.DictWriter(f, ["name_a", "name_b", "status", "decided_by",
                                "note"])
        w.writeheader()
        for a, status in (("Aa", "proposed"), ("Bb", "confirmed"),
                          ("Cc", "rejected"), ("Dd", "acted")):
            w.writerow({"name_a": a, "name_b": "X", "status": status,
                        "decided_by": "someone", "note": ""})
    moved = act_on_proposals(
        str(path), ("name_a", "name_b"),
        {(n.lower(), "x"): "because the corpus says so"
         for n in ("Aa", "Bb", "Cc", "Dd")}, status=ACTED, by="etl.placeaudit")
    assert moved == 1
    with open(path, encoding="utf-8", newline="") as f:
        got = {r["name_a"]: (r["status"], r["decided_by"], r["note"])
               for r in _csv.DictReader(f)}
    assert got["Aa"] == (ACTED, "etl.placeaudit", "because the corpus says so")
    assert got["Bb"][0] == "confirmed" and got["Bb"][1] == "someone"
    assert got["Cc"][0] == "rejected"
    assert got["Dd"][0] == "acted" and got["Dd"][2] == ""


def test_an_acted_same_row_folds_and_a_proposed_one_does_not(tmp_path):
    """The status is not a label: it is what `etl.geofill` reads. A row a pass
    measured settled acts; a row nothing has measured still waits."""
    import csv as _csv
    from etl.geofill import load_place_decisions
    path = tmp_path / "place_decisions.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = _csv.DictWriter(f, ["name_a", "name_b", "verdict", "status",
                                "decided_by", "note"])
        w.writeheader()
        w.writerow({"name_a": "Gloucestre", "name_b": "Gloucester",
                    "verdict": "same", "status": "acted",
                    "decided_by": "etl.placeaudit", "note": "216 against 2,211"})
        w.writerow({"name_a": "Notingham", "name_b": "Nottingham",
                    "verdict": "same", "status": "proposed",
                    "decided_by": "etl.placeaudit", "note": "looks alike"})
    same, _ = load_place_decisions(str(path))
    assert same == {"Gloucester": ["Gloucestre"]}
