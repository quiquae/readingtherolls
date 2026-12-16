"""The printed index decides the spelling, and the gates that keep it honest."""
from __future__ import annotations

import os
import sqlite3

from etl.indexnames import (heading_case, merge_candidates,
                            merge_one_man_twice_named, standard_spellings,
                            standardize_place_names)


def _conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " entry_type TEXT, county TEXT);"
        "CREATE TABLE printed_index_variants (volume_ia_id TEXT, canonical TEXT,"
        " variant TEXT, kind TEXT);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER, variant_name TEXT, frequency INTEGER DEFAULT 1,"
        " source TEXT, UNIQUE(location_id, variant_name));")
    return c


def _pair(c, canon, variant, kind, volumes, county=None):
    for i in range(volumes):
        vol = f"vol{i}{canon}{variant}"
        c.execute("INSERT INTO printed_index_variants VALUES (?,?,?,?)",
                  (vol, canon, variant, kind))
        c.execute("INSERT INTO printed_index VALUES (?,?,?,?)",
                  (vol, canon, kind, county))


class TestHeadingCase:
    def test_the_first_word_of_a_title_is_capitalised(self):
        assert heading_case("earl of Gloucester") == "Earl of Gloucester"
        assert heading_case("sheriff of Norfolk and Suffolk") == \
            "Sheriff of Norfolk and Suffolk"

    def test_the_inside_of_the_phrase_is_left_alone(self):
        # "Earl Of Gloucester" is what str.title() does to an office, and the
        # editors never write it that way
        assert heading_case("earl of Gloucester") != "Earl Of Gloucester"
        assert heading_case("parson of la Hyde") == "Parson of la Hyde"

    def test_it_can_run_on_every_rebuild(self):
        once = heading_case("earl of Ashbourne")
        assert heading_case(once) == once == "Earl of Ashbourne"

    def test_a_leading_particle_is_not_a_word_to_capitalise(self):
        assert heading_case("de la Pole") == "de la Pole"
        assert heading_case("") == ""


class TestStandardSpellings:
    def test_two_volumes_settle_a_spelling(self):
        c = _conn()
        _pair(c, "Windsor", "Wyndesore", "place", 2)
        got = standard_spellings(c, "place")
        assert got["wyndesore"][1] == "Windsor"

    def test_one_volume_is_a_scanner_not_an_editor(self):
        # the Giyfford/Clifford bar: a pair printed once proves nothing
        c = _conn()
        _pair(c, "Clifford", "Giyfford", "person", 1)
        assert standard_spellings(c, "person") == {}

    def test_a_place_pair_does_not_rename_a_person(self):
        # nine volumes call Ros a spelling of Ross as a PLACE (New Ross);
        # the barons de Ros are not therefore the earls of Ross
        c = _conn()
        _pair(c, "Ross", "Ros", "place", 9)
        assert "ros" in standard_spellings(c, "place")
        assert standard_spellings(c, "person") == {}

    def test_two_shires_are_two_places(self):
        c = _conn()
        _pair(c, "Kempton", "Kennington", "place", 4, county="Middlesex")
        c.executemany("INSERT INTO printed_index VALUES (?,?,?,?)",
                      [(f"s{i}", "Kennington", "place", "Surrey")
                       for i in range(6)])
        assert standard_spellings(c, "place") == {}

    def test_an_identification_is_not_a_spelling(self):
        # the editors are right that Striguil is Chepstow, but neither is a
        # way of spelling the other
        c = _conn()
        _pair(c, "Chepstow", "Striguil", "place", 4, county="Monmouth")
        assert standard_spellings(c, "place") == {}

    def test_the_latin_form_is_a_question_for_another_pass(self):
        c = _conn()
        _pair(c, "Burgo", "Burgh", "person", 6)
        assert standard_spellings(c, "person") == {}

    def test_but_the_vernacular_form_still_wins(self):
        c = _conn()
        _pair(c, "Balliol", "Balliolo", "person", 4)
        assert standard_spellings(c, "person")["balliolo"][1] == "Balliol"

    def test_the_editors_disagreeing_settles_nothing(self):
        c = _conn()
        _pair(c, "Staunford", "Stanford", "person", 6)
        _pair(c, "Stanford", "Staunford", "person", 5)
        assert standard_spellings(c, "person") == {}

    def test_two_headwords_claiming_one_spelling_need_a_winner(self):
        c = _conn()
        _pair(c, "Middleton", "Middelton", "person", 3)
        _pair(c, "Mideltone", "Middelton", "person", 3)
        assert standard_spellings(c, "person") == {}


class TestPlaceDisplayNames:
    def test_a_place_shows_under_the_editors_headword(self):
        c = _conn()
        _pair(c, "Nottingham", "Notingham", "place", 5)
        c.execute("INSERT INTO locations VALUES (1, 'notingham', 'Notingham', 260)")
        assert standardize_place_names(c, quiet=True) == 1
        row = c.execute("SELECT canonical_name, display_name, slug"
                        " FROM locations").fetchone()
        assert row["display_name"] == "Nottingham"
        # display only: nothing a link or an id depends on has moved
        assert row["canonical_name"] == "Notingham"
        assert row["slug"] == "notingham"

    def test_the_spelling_it_replaces_is_kept_where_a_reader_can_see_it(self):
        c = _conn()
        _pair(c, "Nottingham", "Notingham", "place", 5)
        c.execute("INSERT INTO locations VALUES (1, 'notingham', 'Notingham', 260)")
        standardize_place_names(c, quiet=True)
        assert [r[0] for r in c.execute(
            "SELECT variant_name FROM location_variants")] == ["Notingham"]

    def test_a_place_the_indexes_are_silent_about_keeps_its_name(self):
        c = _conn()
        c.execute("INSERT INTO locations VALUES (1, 'kennington', 'Kennington', 5800)")
        assert standardize_place_names(c, quiet=True) == 0
        assert c.execute("SELECT display_name FROM locations").fetchone()[0] \
            == "Kennington"

    def test_running_it_twice_changes_nothing(self):
        c = _conn()
        _pair(c, "Nottingham", "Notingham", "place", 5)
        c.execute("INSERT INTO locations VALUES (1, 'notingham', 'Notingham', 260)")
        standardize_place_names(c, quiet=True)
        standardize_place_names(c, quiet=True)
        assert c.execute("SELECT COUNT(*) FROM location_variants").fetchone()[0] == 1


def _people_conn():
    c = _conn()
    c.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, display_name TEXT, forename TEXT, surname TEXT,"
        " status TEXT DEFAULT 'candidate', entry_count INTEGER DEFAULT 0,"
        " date_min TEXT, date_max TEXT);"
        "CREATE TABLE entry_persons (entry_id INT, person_id INT,"
        " UNIQUE(entry_id, person_id));")
    _pair(c, "Hotham", "Hothum", "person", 7)
    c.executescript(
        "INSERT INTO persons (id, slug, canonical_name, forename, surname,"
        " entry_count) VALUES (1, 'john-de-hothum', 'John de Hothum', 'John',"
        " 'Hothum', 695);"
        "INSERT INTO persons (id, slug, canonical_name, forename, surname,"
        " entry_count) VALUES (2, 'john-de-hotham', 'John de Hotham', 'John',"
        " 'Hotham', 10);")
    return c


class TestOneManTwiceNamed:
    def test_one_man_under_two_spellings_becomes_one_record(self):
        c = _people_conn()
        assert merge_one_man_twice_named(c, quiet=True) == 1
        # the better-attested record survives, so the fewer links break
        assert [r[0] for r in c.execute("SELECT slug FROM persons")] == \
            ["john-de-hothum"]

    def test_several_people_of_one_name_are_left_alone(self):
        # a record is a conflation envelope; folding two of them together
        # buries the question of who is who instead of answering it
        c = _people_conn()
        c.execute("INSERT INTO persons (id, slug, canonical_name, forename,"
                  " surname, entry_count) VALUES (3, 'john-de-hotham-2',"
                  " 'John de Hotham', 'John', 'Hotham', 4)")
        assert merge_candidates(c) == []

    def test_a_confirmed_record_is_never_folded_away(self):
        c = _people_conn()
        c.execute("UPDATE persons SET status='confirmed' WHERE id=2")
        assert merge_candidates(c) == []

    def test_a_generation_apart_is_two_men(self):
        c = _people_conn()
        c.execute("UPDATE persons SET entry_count=40, date_min='1270-01-01',"
                  " date_max='1290-01-01' WHERE id=1")
        c.execute("UPDATE persons SET entry_count=40, date_min='1340-01-01',"
                  " date_max='1360-01-01' WHERE id=2")
        assert merge_candidates(c) == []

    def test_it_can_run_on_every_rebuild(self):
        c = _people_conn()
        merge_one_man_twice_named(c, quiet=True)
        assert merge_one_man_twice_named(c, quiet=True) == 0

    def test_the_survivor_is_shown_under_the_editors_spelling(self):
        # folding him together and then calling him by the form the editors
        # were correcting would be a strange place to stop
        c = _people_conn()
        merge_one_man_twice_named(c, quiet=True)
        row = c.execute("SELECT canonical_name, display_name FROM persons"
                        ).fetchone()
        assert row["display_name"] == "John de Hotham"
        assert row["canonical_name"] == "John de Hothum"


class TestOfficesAreWrittenAsHeadings:
    def test_an_office_is_stored_capitalised(self):
        from etl.offices import build_offices
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        c.executescript(
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT,"
            " entry_date TEXT);"
            "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT);"
            "INSERT INTO persons VALUES (1, 'Gilbert de Clare');"
            "INSERT INTO entries VALUES (1, 'Gilbert de Clare, earl of"
            " Gloucester, has letters.', '1300-01-01');")
        build_offices(c, quiet=True)
        names = [r[0] for r in c.execute("SELECT canonical_name FROM offices")]
        assert "Earl of Gloucester" in names
        assert not any(n[:1].islower() for n in names)


def test_no_dash_characters_in_the_new_module():
    """House rule, and a scanned corpus is full of both dashes already."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "indexnames.py"), encoding="utf-8") as f:
        text = f.read()
    assert "—" not in text and "–" not in text


class TestProvenance:
    def test_a_decision_names_the_volumes_behind_it(self):
        import json
        from etl.indexnames import build_index_names
        c = _conn()
        _pair(c, "Nottingham", "Notingham", "place", 5)
        build_index_names(c, quiet=True)
        row = c.execute("SELECT volumes, editions, evidence_id FROM index_names"
                        " WHERE variant = 'Notingham'").fetchone()
        assert len(json.loads(row["volumes"])) == 5
        assert set(json.loads(row["editions"]).values()) == {None}   # no cache here

    def test_an_unrecoverable_source_is_recorded_as_absent(self):
        # honest silence beats a plausible guess
        from etl.indexnames import build_index_names
        c = _conn()
        _pair(c, "Nottingham", "Notingham", "place", 5)
        c.execute("DELETE FROM printed_index")
        build_index_names(c, quiet=True)
        assert c.execute("SELECT evidence_id FROM index_names").fetchone()[0] is None

    def test_a_merge_records_why_before_it_deletes_the_record(self):
        c = _people_conn()
        merge_one_man_twice_named(c, quiet=True)
        row = c.execute("SELECT merged_name, headword, margin FROM"
                        " person_name_merges").fetchone()
        assert row["merged_name"] == "John de Hotham"
        assert row["margin"] >= 2
