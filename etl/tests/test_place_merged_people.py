"""Unpicking the people a printed PLACE line welded together.

    Market, Weston, co. Suffolk, 572.

is the Suffolk village Market Weston, filed under an inverted headword. Read
as a man it put 1,059 attestations of John de Weston onto a record displayed as
John Market, which the rolls write once. Refusing the pairing stops the merge
on the next build; it cannot un-merge what it did not prevent, and that is what
these tests are about.

The sweep is worth only what it refuses. A place line also prints plain
spelling lists ("Hatton, Hoton, co. Essex"), a man's office line can be typed
as a place when its county wraps onto the runover ("Power, Arnald, the king's
steward of co."), and a manor and a family really do share a word. Each of
those has a test here.
"""
import csv
import sqlite3

import pytest


def _corpus():
    """A record holding two men, the printed line that welded them, and the
    entries that name each of them."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, display_name TEXT, status TEXT DEFAULT"
        " 'candidate', notes TEXT, forename TEXT, surname TEXT,"
        " surname_key TEXT, entry_count INTEGER, name_inferred INT,"
        " auto_created INT, odnb_url TEXT, wikidata_url TEXT);"
        "CREATE TABLE person_variants (person_id INT, variant_name TEXT,"
        " frequency INT, source TEXT, UNIQUE(person_id, variant_name));"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT);"
        "CREATE TABLE entry_persons (entry_id INT, person_id INT,"
        " confidence REAL, method TEXT, UNIQUE(entry_id, person_id));"
        "CREATE TABLE name_xrefs (source_name TEXT, target_name TEXT,"
        " source_key TEXT, target_key TEXT, n_seen INT);"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " entry_type TEXT, name_fold TEXT, raw TEXT);"
        "CREATE TABLE printed_index_variants (volume_ia_id TEXT,"
        " canonical TEXT, variant TEXT, kind TEXT);"

        "INSERT INTO persons (id, canonical_name, surname, forename,"
        " entry_count) VALUES (1, 'John Market', 'Market', 'John', 4);"
        "INSERT INTO person_variants VALUES (1, 'John de Weston', 300, NULL);"
        "INSERT INTO person_variants VALUES (1, 'John Market', 1, NULL);"

        "INSERT INTO entries VALUES (1, 'Protection for John de Weston, clerk.');"
        "INSERT INTO entries VALUES (2, 'Grant to John de Weston of a market.');"
        "INSERT INTO entries VALUES (3, 'Pardon to John Market of Norwich.');"
        "INSERT INTO entries VALUES (4, 'Licence for John Market and John de"
        " Weston to enfeoff.');"
        "INSERT INTO entry_persons SELECT id, 1, 1.0, 'exact_string' FROM entries;"

        # the pairing, and the line the editors filed as a place
        "INSERT INTO printed_index_variants VALUES"
        " ('vol1', 'Market', 'Weston', 'person');"
        "INSERT INTO printed_index VALUES ('vol1', 'Market', 'place', NULL,"
        " 'Market, Weston, co. Suffolk, 572.');"
        "INSERT INTO printed_index VALUES ('vol1', 'Weston', 'person',"
        " 'johndeweston', 'Weston, John de, 512.');"
        "INSERT INTO printed_index VALUES ('vol2', 'Weston', 'person',"
        " 'johndeweston', 'Weston, John de, 44.');")
    return c


def test_the_sweep_finds_the_record_and_quotes_the_line():
    from etl.personsplit import place_merged_records
    found = place_merged_records(_corpus())
    assert len(found) == 1
    f = found[0]
    assert (f["envelope"], f["member"]) == ("John Market", "John de Weston")
    assert f["frequency"] == 300
    _mine, _theirs, printed, how = f["printed"]
    assert how == "exact"
    assert printed[0][1] == "place"
    assert "Market, Weston, co. Suffolk" in printed[0][2]


def test_a_spelling_printed_once_is_not_a_second_man():
    """One attestation is a line of type. The same cut the volume counts use."""
    from etl.personsplit import place_merged_records
    c = _corpus()
    c.execute("UPDATE person_variants SET frequency=1"
              " WHERE variant_name='John de Weston'")
    assert place_merged_records(c) == []


def test_a_spelling_list_on_a_place_line_is_not_an_inverted_headword():
    """'Hatton, Hoton, co. Essex' is one place spelt twice, not two words of
    one name, and two spellings can no more prove a conflation than a family."""
    from etl.personsplit import place_merged_records
    c = _corpus()
    c.executescript(
        "INSERT INTO persons (id, canonical_name, surname, forename,"
        " entry_count) VALUES (2, 'John de Hatton', 'Hatton', 'John', 9);"
        "INSERT INTO person_variants VALUES (2, 'John de Hoton', 90, NULL);"
        "INSERT INTO printed_index_variants VALUES"
        " ('vol1', 'Hatton', 'Hoton', 'person');"
        "INSERT INTO printed_index VALUES ('vol1', 'Hatton', 'place', NULL,"
        " 'Hatton, Hoton, co. Essex, 158.');")
    assert [f["person_id"] for f in place_merged_records(c)] == [1]


def test_a_mans_office_is_not_a_place_however_the_line_is_typed():
    """'Power, Arnald, the king's steward of co.' is Arnald Power: the county
    wrapped onto the runover and the parser filed the line as a place."""
    from etl.people import place_names_read_as_people
    c = _corpus()
    c.executescript(
        "INSERT INTO printed_index_variants VALUES"
        " ('vol1', 'Power', 'Arnald', 'person');"
        "INSERT INTO printed_index VALUES ('vol1', 'Power', 'place', NULL,"
        " 'Power, Arnald, the king’s steward of co.');")
    refused = place_names_read_as_people(c)
    assert ("Market", "Weston") in refused
    assert ("Power", "Arnald") not in refused


def test_the_entries_partition_on_what_the_rolls_wrote():
    from etl.personsplit import split_plan
    plan = split_plan(_corpus(), 1, "John de Weston")
    assert plan["member_entries"] == [1, 2]     # only Weston is named
    assert plan["kept"] == [3]                  # only Market is named
    assert plan["shared"] == [4]                # both men are named
    assert plan["unnamed"] == []


def _queue(tmp_path, status, decided_by):
    path = tmp_path / "person_splits.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[
            "envelope", "member", "label", "from_year", "to_year", "evidence",
            "status", "decided_by", "note"])
        w.writeheader()
        w.writerow({"envelope": "johnmarket", "member": "John de Weston",
                    "label": "John de Weston", "status": status,
                    "decided_by": decided_by, "evidence": "the printed line"})
    return str(path)


def test_a_machine_proposal_is_never_acted_on(tmp_path):
    from etl.personsplit import apply_confirmed_splits
    c = _corpus()
    out = apply_confirmed_splits(c, _queue(tmp_path, "proposed", "etl.personsplit"),
                                 quiet=True)
    assert out["entries"] == 0
    assert c.execute("SELECT COUNT(*) FROM persons").fetchone()[0] == 1


def test_a_machine_cannot_confirm_its_own_proposal(tmp_path):
    from etl.personsplit import apply_confirmed_splits
    c = _corpus()
    out = apply_confirmed_splits(c, _queue(tmp_path, "confirmed",
                                           "etl.personsplit"), quiet=True)
    assert out["entries"] == 0 and out["skipped"] == 1


def test_a_human_confirmation_splits_the_record(tmp_path):
    from etl.personsplit import apply_confirmed_splits
    c = _corpus()
    out = apply_confirmed_splits(c, _queue(tmp_path, "confirmed", "a-human"),
                                 quiet=True)
    assert out["entries"] == 2 and out["people"] == 1
    new = c.execute("SELECT id FROM persons WHERE canonical_name='John de Weston'"
                    ).fetchone()[0]
    theirs = {r[0] for r in c.execute(
        "SELECT entry_id FROM entry_persons WHERE person_id=?", (new,))}
    mine = {r[0] for r in c.execute(
        "SELECT entry_id FROM entry_persons WHERE person_id=1")}
    assert theirs == {1, 2, 4}          # his own, and the one naming both
    assert mine == {3, 4}               # the entry naming both keeps both links
    # no entry lost its attribution
    assert c.execute("SELECT COUNT(DISTINCT entry_id) FROM entry_persons"
                     ).fetchone()[0] == 4
    # the spelling moved with the man
    assert c.execute("SELECT person_id FROM person_variants"
                     " WHERE variant_name='John de Weston'").fetchone()[0] == new


def test_applying_twice_changes_nothing_more(tmp_path):
    from etl.personsplit import apply_confirmed_splits
    c = _corpus()
    path = _queue(tmp_path, "confirmed", "a-human")
    apply_confirmed_splits(c, path, quiet=True)
    before = c.execute("SELECT COUNT(*) FROM entry_persons").fetchone()[0]
    again = apply_confirmed_splits(c, path, quiet=True)
    assert again["entries"] == 0
    assert c.execute("SELECT COUNT(*) FROM entry_persons").fetchone()[0] == before


def test_the_proposal_carries_the_printed_line(tmp_path):
    from etl.personsplit import propose_from_place_lines
    path = tmp_path / "person_splits.csv"
    assert propose_from_place_lines(_corpus(), str(path), quiet=True) == 1
    row = list(csv.DictReader(open(path, encoding="utf-8")))[0]
    assert row["envelope"] == "johnmarket"     # the key every reader uses
    assert row["status"] == "proposed"
    assert "Market, Weston, co. Suffolk" in row["evidence"]
    assert "two words of one place name" in row["note"]


def test_a_corpus_without_the_printed_indexes_proposes_nothing():
    from etl.personsplit import place_merged_records
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " entry_count INT);"
        "CREATE TABLE person_variants (person_id INT, variant_name TEXT,"
        " frequency INT);")
    assert place_merged_records(c) == []


class TestTheNameTheRollsUse:
    def test_the_record_moves_to_the_name_its_entries_use(self):
        from etl.people import show_the_name_the_rolls_use
        c = _corpus()
        assert show_the_name_the_rolls_use(c, quiet=True) == 1
        assert c.execute("SELECT display_name FROM persons WHERE id=1"
                         ).fetchone()[0] == "John de Weston"

    def test_a_name_no_two_volumes_head_is_not_a_name(self):
        """The standing test for the scanned indexes: printed once is a
        reading. 'Pakeman of Kerby' must not become 'Pakeman Pakeman'."""
        from etl.people import show_the_name_the_rolls_use
        c = _corpus()
        c.execute("DELETE FROM printed_index WHERE volume_ia_id='vol2'")
        assert show_the_name_the_rolls_use(c, quiet=True) == 0

    def test_a_name_the_editors_cross_reference_stays_put(self):
        """They print 'Vallibus. See Vaux', so John de Vaux keeps his name
        however often the clerks wrote Vallibus."""
        from etl.people import show_the_name_the_rolls_use
        from etl.phonetic import skeleton
        c = _corpus()
        c.execute("INSERT INTO name_xrefs VALUES ('Weston','Market',?,?,1)",
                  (skeleton("weston"), skeleton("market")))
        assert show_the_name_the_rolls_use(c, quiet=True) == 0

    def test_two_spellings_of_one_name_are_not_a_rival_name(self):
        from etl.people import show_the_name_the_rolls_use
        c = _corpus()
        c.executescript(
            "INSERT INTO persons (id, canonical_name, surname, forename,"
            " entry_count) VALUES (2, 'Geoffrey le Serop', 'Serop',"
            " 'Geoffrey', 9);"
            "INSERT INTO person_variants VALUES (2,'Geoffrey le Scrope',556,NULL);"
            "INSERT INTO printed_index VALUES ('vol1','Scrope','person',"
            " 'geoffreylescrope','Scrope, Geoffrey le, 1.');"
            "INSERT INTO printed_index VALUES ('vol2','Scrope','person',"
            " 'geoffreylescrope','Scrope, Geoffrey le, 2.');")
        show_the_name_the_rolls_use(c, quiet=True)
        assert c.execute("SELECT display_name FROM persons WHERE id=2"
                         ).fetchone()[0] is None

    def test_it_is_display_only(self):
        from etl.people import show_the_name_the_rolls_use
        c = _corpus()
        show_the_name_the_rolls_use(c, quiet=True)
        r = c.execute("SELECT canonical_name, surname FROM persons WHERE id=1"
                      ).fetchone()
        assert (r[0], r[1]) == ("John Market", "Market")
