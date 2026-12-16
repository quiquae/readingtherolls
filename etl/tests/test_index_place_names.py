"""A manor named after a family is not a member of it.

The printed General Indexes file a manor in exactly the shape they file a
person, and the variant parser reads the line as one man with two spellings:

    Marshall, Charleton, co. Dorset, lands of St. Giles hospital
    Marshal, Storministre, Stormenistre Mareschal, co. Dorset

Those are Charlton Marshall and Sturminster Marshall. Read as people they put
Charleton and Storministre on Thomas Marshall's record as families he belongs
to, and folded the real Thomas de Charleton into him. The editors type every
line themselves, and that typing is the evidence these tests exercise.
"""
import sqlite3


def _index_db():
    """A corpus with one true person pairing and two manor lines."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " surname TEXT, status TEXT DEFAULT 'candidate', forename TEXT,"
        " entry_count INT);"
        "CREATE TABLE person_variants (person_id INT, variant_name TEXT,"
        " frequency INT, source TEXT, UNIQUE(person_id, variant_name));"
        "CREATE TABLE person_relationships (person_id INT, related_person_id INT);"
        "CREATE TABLE entry_persons (entry_id INT, person_id INT,"
        " confidence REAL, method TEXT, UNIQUE(entry_id, person_id));"
        "CREATE TABLE printed_index (volume_ia_id TEXT, headword TEXT,"
        " entry_type TEXT, raw TEXT);"
        "CREATE TABLE printed_index_variants (volume_ia_id TEXT,"
        " canonical TEXT, variant TEXT, kind TEXT);"

        # the manor: the editors call the line a place, and only ever that
        "INSERT INTO printed_index VALUES ('vol1', 'Marshall', 'place',"
        " 'Marshall, Charleton, co. Dorset, lands of St. Giles hospital');"
        "INSERT INTO printed_index VALUES ('vol1', 'Marshall', 'person',"
        " 'Marshall, Thomas, 275.');"
        "INSERT INTO printed_index_variants VALUES"
        " ('vol1', 'Marshall', 'Charleton', 'person');"

        # a true pairing: the editors print the spelling on a person's line
        "INSERT INTO printed_index VALUES ('vol1', 'Burghersh', 'person',"
        " 'Burghersh, Burghers, Robert de, 340.');"
        "INSERT INTO printed_index_variants VALUES"
        " ('vol1', 'Burghersh', 'Burghers', 'person');")
    return conn


def test_a_manor_line_is_not_a_persons_spelling():
    from etl.people import place_names_read_as_people
    conn = _index_db()
    refused = place_names_read_as_people(conn)
    assert ("Marshall", "Charleton") in refused
    assert ("Burghersh", "Burghers") not in refused


def test_a_spelling_printed_on_a_persons_line_is_kept():
    """Silence is not evidence, and one place line is not a verdict: a
    headword that heads places AND people keeps the spellings it prints on a
    person's line (Tracy/Trase, York/Ebor)."""
    from etl.people import place_names_read_as_people
    conn = _index_db()
    conn.executescript(
        "INSERT INTO printed_index VALUES ('vol1', 'Tracy', 'place',"
        " 'Tracy, Trase, co. Gloucester, 495.');"
        "INSERT INTO printed_index VALUES ('vol1', 'Tracy', 'person',"
        " 'Tracy, Trase, Henry, land held of');"
        "INSERT INTO printed_index_variants VALUES"
        " ('vol1', 'Tracy', 'Trase', 'person');"
        # a spelling no line prints verbatim is left alone, not guessed at
        "INSERT INTO printed_index_variants VALUES"
        " ('vol1', 'Burghersh', 'Burgherssh', 'person');")
    refused = place_names_read_as_people(conn)
    assert ("Tracy", "Trase") not in refused
    assert ("Burghersh", "Burgherssh") not in refused


def test_a_word_a_person_line_merely_mentions_is_not_the_editors_speaking():
    """Market Weston, the case the first rule missed.

        Market, Weston, co. Suffolk, 572.        <- the pairing, a place
        sub Edge, Weston undre Egge, co          <- a runover of Weston sub Edge

    The second line is typed 'person' and the word "Weston" is in it, so a test
    for the word ANYWHERE in the raw read it as the editors printing Weston as
    a man's name, and the pairing escaped. It is not that line's headword and
    not one of that line's spellings, so it cannot have printed the pairing.
    """
    from etl.people import place_names_read_as_people
    conn = _index_db()
    conn.executescript(
        "INSERT INTO printed_index VALUES ('vol2', 'Market', 'place',"
        " 'Market, Weston, co. Suffolk, 572.');"
        "INSERT INTO printed_index VALUES ('vol2', 'Market', 'person',"
        " 'sub Edge, Weston undre Egge, co');"
        "INSERT INTO printed_index_variants VALUES"
        " ('vol2', 'Market', 'Weston', 'person');")
    assert ("Market", "Weston") in place_names_read_as_people(conn)


def test_the_line_the_refusal_rests_on_is_quotable():
    from etl.people import place_name_lines
    conn = _index_db()
    lines = place_name_lines(conn)
    vol, etype, raw = lines[("Marshall", "Charleton")][0]
    assert (vol, etype) == ("vol1", "place")
    assert raw.startswith("Marshall, Charleton, co. Dorset")


def test_the_manor_does_not_merge_two_families():
    """Thomas de Charleton stays his own man, and Robert de Burghers still
    folds into Robert de Burghersh."""
    from etl.people import merge_from_index_variants
    conn = _index_db()
    conn.executescript(
        "INSERT INTO persons VALUES (1, 'Thomas Marshall', 'Marshall',"
        " 'candidate', 'Thomas', 695);"
        "INSERT INTO persons VALUES (2, 'Thomas de Charleton', 'Charleton',"
        " 'candidate', 'Thomas', 240);"
        "INSERT INTO persons VALUES (3, 'Robert de Burghersh', 'Burghersh',"
        " 'candidate', 'Robert', 340);"
        "INSERT INTO persons VALUES (4, 'Robert de Burghers', 'Burghers',"
        " 'candidate', 'Robert', 6);")
    merge_from_index_variants(conn, quiet=True)
    left = {r[0] for r in conn.execute("SELECT canonical_name FROM persons")}
    assert "Thomas de Charleton" in left       # the manor merged nobody
    assert "Robert de Burghers" not in left    # the editors' pairing still holds


def test_the_manors_name_comes_off_the_record():
    from etl.people import drop_place_names_from_people
    conn = _index_db()
    conn.executescript(
        "INSERT INTO persons VALUES (1, 'Thomas Marshall', 'Marshall',"
        " 'candidate', 'Thomas', 695);"
        "INSERT INTO person_variants VALUES (1, 'Thomas de Charleton', 1,"
        " 'printed-index');"
        "INSERT INTO person_variants VALUES (1, 'Thomas le Mareschal', 84,"
        " 'printed-index');"
        "INSERT INTO person_variants VALUES (1, 'Thomas de Charlton', 1, NULL);")
    n = drop_place_names_from_people(conn, quiet=True)
    assert n == 1
    left = {r[0] for r in conn.execute(
        "SELECT variant_name FROM person_variants WHERE person_id=1")}
    assert "Thomas de Charleton" not in left   # the manor's name is gone
    assert "Thomas le Mareschal" in left       # his own spelling is untouched
    assert "Thomas de Charlton" in left        # extraction rows are not ours


def test_a_curator_outranks_the_rule(tmp_path):
    """The pairs are proposed, not decided: confirming one re-admits it."""
    from etl.people import index_surname_pairs
    from etl.textnorm import fold_name
    conn = _index_db()
    csv = tmp_path / "index_name_pairs.csv"
    csv.write_text(
        "canonical,variant,volumes,printed_in,status,decided_by,note\n"
        "Marshall,Charleton,1,vol1,confirmed,a-human,it really is his name\n",
        encoding="utf-8")
    admitted, refused = index_surname_pairs(conn, decisions=str(csv))
    assert refused == []
    assert fold_name("Marshall") in admitted[fold_name("Charleton")]


def test_the_refused_pairs_are_written_for_a_human(tmp_path):
    import csv as _csv
    from etl.people import propose_index_name_pairs
    conn = _index_db()
    path = tmp_path / "index_name_pairs.csv"
    added = propose_index_name_pairs(conn, csv_path=str(path), quiet=True)
    assert added == 1
    rows = list(_csv.DictReader(path.open(encoding="utf-8")))
    assert rows[0]["canonical"] == "Marshall"
    assert rows[0]["variant"] == "Charleton"
    assert rows[0]["status"] == "proposed"
    assert rows[0]["decided_by"] == ""
    # a rerun must never undo the human
    rows[0]["status"] = "confirmed"
    rows[0]["decided_by"] = "a-human"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = _csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    assert propose_index_name_pairs(conn, csv_path=str(path), quiet=True) == 0
    again = list(_csv.DictReader(path.open(encoding="utf-8")))
    assert again[0]["status"] == "confirmed"
    assert again[0]["decided_by"] == "a-human"


def test_a_corpus_without_the_printed_indexes_is_unaffected():
    from etl.people import (drop_place_names_from_people,
                            place_names_read_as_people)
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " surname TEXT, status TEXT, entry_count INT);"
        "CREATE TABLE person_variants (person_id INT, variant_name TEXT,"
        " frequency INT, source TEXT);")
    assert place_names_read_as_people(conn) == set()
    assert drop_place_names_from_people(conn, quiet=True) == 0
