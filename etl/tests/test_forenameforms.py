"""Two ways of writing a forename: one name, or two names that look alike."""
import os
import sqlite3
import tempfile

import pytest

from etl import forenameforms
from etl.forenameforms import (A_FORENAME, BOTH, EXACT, INFERRED,
                               NOT_A_FORENAME, TOO_RARE, UNCERTAIN,
                               classify_word, derive, latin_pair, load,
                               one_spelling, write)


@pytest.fixture()
def conn():
    """A corpus with its entries, its printed index and its people: the three
    places the editors left a judgement about a name."""
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_date TEXT, text_hash TEXT, entry_text TEXT DEFAULT '');"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " forename TEXT, entry_type TEXT, raw TEXT, see TEXT);"
        "CREATE TABLE printed_index_variants (volume_ia_id TEXT,"
        " canonical TEXT, variant TEXT, kind TEXT);"
        "CREATE TABLE persons (forename TEXT, surname_key TEXT);")
    return c


def _entries(conn, rows):
    """(slug, date, text) for each entry."""
    conn.executemany("INSERT INTO entries (slug, entry_date, entry_text)"
                     " VALUES (?,?,?)", rows)


def _index(conn, rows):
    """(volume, headword, entry_type, raw) for each printed line."""
    conn.executemany("INSERT INTO printed_index (volume_ia_id, headword,"
                     " entry_type, raw) VALUES (?,?,?,?)", rows)


def _people(conn, rows):
    conn.executemany("INSERT INTO persons (forename, surname_key) VALUES (?,?)",
                     rows)


def _slot(conn, word, n, kind="person"):
    """`n` index lines that put `word` in the forename slot."""
    _index(conn, [(f"v{i}", "Sackville", kind, f"Sackville, {word} de, 1.")
                  for i in range(n)])


def _by_pair(rows):
    return {(r["variant"], r["canonical"]): r for r in rows}


# ---------------------------------------------------------------------------
# what a word does in the editors' columns
# ---------------------------------------------------------------------------
def test_a_word_only_ever_in_the_forename_slot_is_a_forename():
    assert classify_word(1.0, 400) == A_FORENAME


def test_a_word_the_editors_head_their_lines_with_is_not_a_forename():
    """Clifford stands in the forename slot 7 times and heads 158 lines."""
    assert classify_word(7 / 165, 165) == NOT_A_FORENAME


def test_a_word_that_is_a_man_and_a_family_is_honestly_both():
    """Martin, Jordan, Reynold and Vincent all sit here, and forcing them into
    one class or the other would be inventing an answer."""
    assert classify_word(889 / 1036, 1036) == BOTH


def test_a_word_too_rare_to_measure_says_so():
    assert classify_word(1.0, 3) == TOO_RARE


def test_the_forename_slot_is_read_off_person_lines_only(conn):
    """On a place line the word after the comma is a spelling of the place or
    its county, and counting those made this pass propose Middelton=Middleton."""
    _index(conn, [("v1", "Maidstone", "place", "Maidstone, Maydenstan, 4.")])
    fore, _surn, _place = forenameforms.slots(conn)
    assert "Maydenstan" not in fore


def test_a_role_word_in_the_slot_is_stepped_over(conn):
    """The editors put a role in front of the name often enough to matter."""
    _index(conn, [("v1", "Talbot", "person", "Talbot, Sir Gilbert, 4."),
                  ("v1", "Bek", "person", "Bek, Master Thomas, 9."),
                  ("v1", "Maresey", "person",
                   "Maresey, Ermentrude wife of Thomas de, 208.")])
    fore, _surn, _place = forenameforms.slots(conn)
    assert "Sir" not in fore and "Master" not in fore
    assert fore["Gilbert"] == 1 and fore["Thomas"] == 1
    assert fore["Ermentrude"] == 1


def test_one_word_shouted_by_a_scanner_is_still_one_word(conn):
    """A running head gives JOHN and a lower-case line gives john; left apart
    they fill the queue with pairs that say nothing."""
    _people(conn, [("JOHN", "sackville"), ("John", "camoys"),
                   ("john", "burgh")])
    fore, _surn, _place = forenameforms.slots(conn)
    assert fore["John"] == 3
    assert "JOHN" not in fore and "john" not in fore


# ---------------------------------------------------------------------------
# the editors' printed equations
# ---------------------------------------------------------------------------
def test_the_calendars_own_bracket_is_the_editors_saying_it(conn):
    """"Mabel ( Mabilla )" is the editors equating two spellings in one breath,
    about one person, in one writ."""
    _slot(conn, "Mabel", 30)
    _slot(conn, "Mabilla", 30)
    _entries(conn, [("e1", "1275-07-18", "dower to Mabel ( Mabilla ), widow")])
    row = _by_pair(derive(conn))[("Mabilla", "Mabel")]
    assert row["confidence"] == EXACT
    assert row["gloss_writs"] == 1
    assert row["example_entries"] == "e1"


def test_the_calendars_form_stands_outside_the_bracket(conn):
    """The roll's word is what is bracketed, so the fold runs the other way."""
    _slot(conn, "Mabel", 30)
    _slot(conn, "Mabilla", 30)
    _entries(conn, [("e1", "1275-07-18", "to Mabel ( Mabilla ), widow")])
    assert ("Mabilla", "Mabel") in _by_pair(derive(conn))


def test_one_writ_read_twice_is_one_writ(conn):
    """This corpus keeps every reading of a writ it holds and never deletes
    one, so a bracket printed once must not count as two attestations."""
    _slot(conn, "Mabel", 30)
    _slot(conn, "Mabilla", 30)
    _entries(conn, [("ref-1", "1275-07-18", "to Mabel ( Mabilla ), widow"),
                    ("ia-1", "1275-07-18", "to Mabel ( Mabilla ), widow")])
    assert _by_pair(derive(conn))[("Mabilla", "Mabel")]["gloss_writs"] == 1


def test_a_see_between_two_forenames_needs_more_than_one_volume(conn):
    """A See carries every record filed under the headword, which is how one
    OCR'd "Giyfford. See Clifford." moved 2,427 Giffards."""
    _slot(conn, "David", 40)
    _slot(conn, "Davyd", 40)

    def see(vol):
        conn.execute("INSERT INTO printed_index (volume_ia_id, headword,"
                     " entry_type, raw, see) VALUES (?,'Davyd',"
                     "'cross_reference','Davyd. See David.','David')", (vol,))
    see("v1")
    _entries(conn, [("e1", None, "David " * 9 + "Davyd")])
    row = _by_pair(derive(conn))[("Davyd", "David")]
    assert row["confidence"] == INFERRED
    assert row["note"] == "one volume, where two are wanted"
    see("v2")
    assert _by_pair(derive(conn))[("Davyd", "David")]["confidence"] == EXACT


def test_a_see_the_editors_meant_as_an_identification_waits_for_a_reader(conn):
    """"Alianora. See Eleanor." is the Anglo-Norman form of the name and not a
    way of spelling it, and the skeletons say so: alnr against elnr."""
    _slot(conn, "Eleanor", 40)
    _slot(conn, "Alianora", 40)
    for vol in ("v1", "v2"):
        conn.execute("INSERT INTO printed_index (volume_ia_id, headword,"
                     " entry_type, raw, see) VALUES (?,'Alianora',"
                     "'cross_reference','Alianora. See Eleanor.','Eleanor')",
                     (vol,))
    _entries(conn, [("e1", None, "Eleanor " * 5 + "Alianora")])
    assert _by_pair(derive(conn))[("Alianora", "Eleanor")]["confidence"] \
        == UNCERTAIN


def test_a_see_that_points_at_a_surname_is_not_a_spelling(conn):
    """"Alice. See Kirkby" files a woman under her family, and saying it makes
    Alice a spelling of Kirkby is how this pass first proposed 67,913 pairs."""
    _slot(conn, "Alice", 40)
    _index(conn, [("v1", "Kirkby", "person", "Kirkby, Alice de, 4.")] * 40)
    conn.execute("INSERT INTO printed_index (volume_ia_id, headword,"
                 " entry_type, raw, see) VALUES ('v1','Alice','person',"
                 "'Alice. See Kirkby.','Kirkby')")
    conn.execute("INSERT INTO printed_index (volume_ia_id, headword,"
                 " entry_type, raw, see) VALUES ('v2','Alice','person',"
                 "'Alice. See Kirkby.','Kirkby')")
    assert not [r for r in derive(conn) if "Kirkby" in (r["variant"],
                                                        r["canonical"])]


# ---------------------------------------------------------------------------
# what the rolls say and no editor did
# ---------------------------------------------------------------------------
def test_one_stem_under_two_latin_endings_is_one_name_declined_twice():
    assert latin_pair("Ermentruda", "Ermentrude")
    assert latin_pair("Matheum", "Matheus")
    assert not latin_pair("Margaret", "Margery")


def test_the_latin_ending_is_inferred_and_never_exact(conn):
    """The stem says the two forms decline together, not that any editor wrote
    them of one woman. This is the pair the module was written for."""
    _slot(conn, "Ermentrude", 1)
    _slot(conn, "Ermentruda", 1)
    _entries(conn, [("e1", None, "Ermentrude " * 26 + "Ermentruda " * 7)])
    row = _by_pair(derive(conn))[("Ermentruda", "Ermentrude")]
    assert row["confidence"] == INFERRED
    assert row["latin_ending"] == "yes"


def test_the_form_the_calendars_write_more_is_the_name(conn):
    """The index writes each of them in its forename slot once; the calendars
    write Ermentrude 26 times and Ermentruda 7."""
    _slot(conn, "Ermentrude", 1)
    _slot(conn, "Ermentruda", 1)
    _entries(conn, [("e1", None, "Ermentrude " * 26 + "Ermentruda " * 7)])
    assert ("Ermentruda", "Ermentrude") in _by_pair(derive(conn))


def test_one_family_written_both_ways_is_evidence_and_not_a_statement(conn):
    _slot(conn, "Alice", 40)
    _slot(conn, "Alesia", 40)
    _people(conn, [("Alice", "camoys"), ("Alesia", "camoys")])
    _entries(conn, [("e1", None, "Alice " * 30 + "Alesia " * 5)])
    row = _by_pair(derive(conn))[("Alesia", "Alice")]
    assert row["confidence"] == INFERRED
    assert row["same_person"] == 1


# ---------------------------------------------------------------------------
# what nothing on the page settles
# ---------------------------------------------------------------------------
def test_the_shape_test_keeps_apart_what_this_project_keeps_apart():
    """Measured against the refusals etl.forenames has held for years. The
    shallower misreading_of merges three of these five."""
    for a, b in (("Margaret", "Margery"), ("Isabel", "Elizabeth"),
                 ("Gerard", "Gerald"), ("John", "Joan"), ("Alan", "Ellen")):
        assert not one_spelling(a, b), (a, b)
    assert one_spelling("Reynold", "Reynald")
    assert one_spelling("Ermentrude", "Ermentruda")


def test_a_bracket_round_two_different_names_waits_for_a_reader(conn):
    """"Nicholas ( John )" is a correction, "Giles ( Egidio )" a translation,
    "Ermentrude ( Ermetruda )" a letter lost in the printing, and no skeleton
    can tell which."""
    _slot(conn, "Giles", 40)
    _slot(conn, "Egidio", 40)
    _entries(conn, [("e1", None, "to Giles ( Egidio ) de Argentein")])
    row = _by_pair(derive(conn))[("Egidio", "Giles")]
    assert row["confidence"] == UNCERTAIN
    assert "only a reader can say which" in row["note"]


def test_a_printed_equation_cannot_overturn_an_editorial_refusal(conn):
    """A volume that prints one of these as a spelling of the other does not
    get to out-vote a judgement etl.forenames has held for years."""
    _slot(conn, "Margaret", 40)
    _slot(conn, "Margery", 40)
    _entries(conn, [("e1", None, "to Margaret ( Margery ) his wife")])
    row = _by_pair(derive(conn))[("Margery", "Margaret")]
    assert row["confidence"] == UNCERTAIN
    assert "held apart" in row["note"]


def test_folding_into_a_word_no_entry_writes_is_folding_into_nothing(conn):
    """Two index volumes file Cuyk under Cuijk, and Cuijk is a town in
    Brabant that appears in no entry in the corpus."""
    _slot(conn, "Cuyk", 40)
    _slot(conn, "Cuijk", 40)
    for vol in ("v1", "v2"):
        conn.execute("INSERT INTO printed_index (volume_ia_id, headword,"
                     " entry_type, raw, see) VALUES (?,'Cuyk',"
                     "'cross_reference','Cuyk. See Cuijk.','Cuijk')", (vol,))
    _entries(conn, [("e1", None, "Cuyk and Cuyk again")])
    row = _by_pair(derive(conn))[("Cuyk", "Cuijk")]
    assert row["confidence"] == INFERRED
    assert "no entry in this corpus writes the headword" in row["note"]


# ---------------------------------------------------------------------------
# machine proposes, human disposes
# ---------------------------------------------------------------------------
def test_every_row_is_a_proposal_a_human_can_overrule(conn):
    _slot(conn, "Mabel", 30)
    _slot(conn, "Mabilla", 30)
    _entries(conn, [("e1", None, "to Mabel ( Mabilla ), widow")])
    rows = derive(conn)
    assert rows
    for row in rows:
        assert row["status"] == "proposed"
        assert row["decided_by"] == "etl.forenameforms"
        assert row["confidence"] in (EXACT, INFERRED, UNCERTAIN)


def _round_trip(rows, edit=None):
    path = os.path.join(tempfile.mkdtemp(), "forename_forms.csv")
    write(rows, path)
    if edit:
        edit(path)
    return load(path)


def test_only_what_the_editors_settled_folds():
    rows = [{"variant": "Mabilla", "canonical": "Mabel", "confidence": EXACT,
             "status": "proposed"},
            {"variant": "Ermentruda", "canonical": "Ermentrude",
             "confidence": INFERRED, "status": "proposed"},
            {"variant": "Egidio", "canonical": "Giles",
             "confidence": UNCERTAIN, "status": "proposed"}]
    assert _round_trip(rows) == {"mabilla": "Mabel"}


def test_a_curator_moves_it_in_both_directions():
    rows = [{"variant": "Mabilla", "canonical": "Mabel", "confidence": EXACT,
             "status": "rejected"},
            {"variant": "Ermentruda", "canonical": "Ermentrude",
             "confidence": INFERRED, "status": "confirmed"}]
    assert _round_trip(rows) == {"ermentruda": "Ermentrude"}


def test_a_rerun_never_undoes_a_human():
    path = os.path.join(tempfile.mkdtemp(), "forename_forms.csv")
    write([{"variant": "Mabilla", "canonical": "Mabel", "confidence": EXACT,
            "status": "proposed"}], path)
    import csv as _csv
    rows = list(_csv.DictReader(open(path, encoding="utf-8-sig")))
    rows[0]["status"] = "rejected"
    rows[0]["decided_by"] = "creaghfactor"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = _csv.DictWriter(f, fieldnames=forenameforms.COLS)
        w.writeheader()
        w.writerows(rows)
    write([{"variant": "Mabilla", "canonical": "Mabel", "confidence": EXACT,
            "status": "proposed", "decided_by": "etl.forenameforms"}], path)
    again = list(_csv.DictReader(open(path, encoding="utf-8-sig")))
    assert len(again) == 1
    assert again[0]["status"] == "rejected"
    assert again[0]["decided_by"] == "creaghfactor"
    assert load(path) == {}


def test_a_missing_file_folds_nothing():
    assert load("/nonexistent/forename_forms.csv") == {}


# ---------------------------------------------------------------------------
# the fold is reachable, which is the part that keeps going wrong here
# ---------------------------------------------------------------------------
def test_the_key_reads_what_this_pass_wrote(monkeypatch):
    """A derivation nothing calls is a derivation that does not exist."""
    from etl import forenames
    monkeypatch.setattr(forenames, "_DERIVED", {"mabilla": "mabel"})
    assert forenames.forename_key("Mabilla") == "mabel"
    assert forenames.same_forename("Mabilla", "Mabel")


def test_a_derived_pair_cannot_overturn_the_hand_kept_map(monkeypatch):
    """The hand map is asked first, so a file cannot quietly re-file a name
    the project has decided about."""
    from etl import forenames
    monkeypatch.setattr(forenames, "_DERIVED", {"margery": "margaret"})
    assert forenames.forename_key("Margery") == "margery"
    assert not forenames.same_forename("Margery", "Margaret")


def test_the_guard_fails_when_the_fold_stops_reaching_the_key(monkeypatch):
    """etl.verify asks the OUTPUT of forename_key, not whether a file exists,
    because the file has never been the thing that breaks."""
    from etl import verify
    from etl import forenames
    monkeypatch.setattr(forenameforms, "load", lambda *a, **k: {"zzz": "Mabel"})
    monkeypatch.setattr(os.path, "exists", lambda p: True)
    monkeypatch.setattr(forenames, "_DERIVED", {})
    ck = verify.Checks()
    verify.check_forename_forms_still_fold(None, ck)
    assert ck.failed
