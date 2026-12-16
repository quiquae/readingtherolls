"""`etl.people --link-volumes`: new rows find the people the corpus holds.

On 2026-11-10 `etl.people --reextract`, run on a clone of the served corpus
to give three new Iowa volumes (10,831 entries) their people, re-judged the
whole layer instead: +12,597 persons, 11,188 auto-merges and 887 persons
purged over all 595,491 entries, still running at 59 minutes. These tests pin
the narrow link: the new entries' names are looked up by `fold_name` as the
re-extraction looks them up, a name the corpus holds gets the link and
nothing else, and only a name no record holds mints a person.
"""
import sqlite3

import pytest

from etl import people

HELD_TEXT = "Pardon to John de Sandale for the death of a man."
NEW = [
    (4, "Grant to John de Sandale, clerk, of the manor of Penbeher."),
    (5, "Protection for William Trussel, going beyond seas."),
    (6, "Licence for William Trussel to crenellate his dwelling-house."),
    (7, "Commission to John de Sandale to survey the walls of York."),
]


def _corpus(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
        CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,
                              entry_text TEXT);
        CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,
            canonical_name TEXT NOT NULL, display_name TEXT, status TEXT,
            notes TEXT, entry_count INTEGER DEFAULT 0, forename TEXT,
            surname TEXT, surname_key TEXT, name_inferred INTEGER,
            odnb_url TEXT, wikidata_url TEXT, auto_created INTEGER);
        CREATE TABLE person_variants (id INTEGER PRIMARY KEY,
            person_id INTEGER NOT NULL, variant_name TEXT NOT NULL,
            frequency INTEGER DEFAULT 1, UNIQUE(person_id, variant_name));
        CREATE TABLE entry_persons (id INTEGER PRIMARY KEY,
            entry_id INTEGER NOT NULL, person_id INTEGER NOT NULL,
            confidence REAL, method TEXT, UNIQUE(entry_id, person_id));
        INSERT INTO volumes VALUES (1, 'patent/held'), (2, 'patent/new');
    """)
    conn.execute("INSERT INTO entries VALUES (1, 1, ?)", (HELD_TEXT,))
    conn.executemany("INSERT INTO entries VALUES (?, 2, ?)", NEW)
    # the held record: its count is stale on purpose (1 link, count 10)
    conn.execute(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count, forename, surname, surname_key)"
        " VALUES (7, 'john-de-sandale', 'John de Sandale', 'John de Sandale',"
        " 'confirmed', 10, 'John', 'Sandale', 'sndl')")
    conn.execute("INSERT INTO person_variants (person_id, variant_name,"
                 " frequency) VALUES (7, 'John de Sandale', 1)")
    conn.execute("INSERT INTO entry_persons (entry_id, person_id, confidence,"
                 " method) VALUES (1, 7, 1.0, 'manual')")
    conn.commit()
    return conn


def _rows(conn, table):
    return [tuple(r) for r in conn.execute(f"SELECT * FROM {table} ORDER BY id")]


def test_a_name_the_corpus_holds_gets_the_link_and_nothing_else():
    conn = _corpus()
    before = {t: _rows(conn, t) for t in
              ("persons", "person_variants", "entry_persons")}
    people.link_by_fold(conn, [4, 5, 6, 7], quiet=True)
    held = conn.execute("SELECT * FROM persons WHERE id = 7").fetchone()
    old = dict(zip(held.keys(), before["persons"][0]))
    assert {k: held[k] for k in held.keys() if k != "entry_count"} == \
        {k: v for k, v in old.items() if k != "entry_count"}
    assert held["entry_count"] == 12          # the stale 10, plus two links
    # the new rows spell him twice; his stored variant (frequency 1) stays
    assert [r for r in _rows(conn, "person_variants") if r[1] == 7] == \
        before["person_variants"]
    assert [r for r in _rows(conn, "entry_persons") if r[1] == 1] == \
        before["entry_persons"]
    assert conn.execute("SELECT person_id FROM entry_persons"
                        " WHERE entry_id = 4").fetchall()[0][0] == 7


def test_only_a_name_no_record_holds_mints_a_person():
    conn = _corpus()
    stats = people.link_by_fold(conn, [4, 5, 6, 7], quiet=True)
    names = [r[0] for r in conn.execute(
        "SELECT canonical_name FROM persons WHERE id != 7")]
    assert names == ["William Trussel"]
    assert stats["minted"] == 1 and stats["names_held"] == 1
    assert stats["links_to_held"] == 2 and stats["links_to_minted"] == 2
    tid = conn.execute("SELECT id, entry_count FROM persons"
                       " WHERE canonical_name = 'William Trussel'").fetchone()
    assert tid[1] == 2
    assert [tuple(r) for r in conn.execute(
        "SELECT variant_name, frequency FROM person_variants"
        " WHERE person_id = ?", (tid[0],))] == [("William Trussel", 2)]


def test_entries_not_named_are_not_read():
    conn = _corpus()
    stats = people.link_by_fold(conn, [5], quiet=True)
    assert stats["entries"] == 1
    assert conn.execute("SELECT COUNT(*) FROM entry_persons"
                        " WHERE entry_id IN (4, 6, 7)").fetchone()[0] == 0


def test_a_second_run_writes_nothing():
    conn = _corpus()
    people.link_by_fold(conn, [4, 5, 6, 7], quiet=True)
    once = {t: _rows(conn, t) for t in
            ("persons", "person_variants", "entry_persons")}
    stats = people.link_by_fold(conn, [4, 5, 6, 7], quiet=True)
    assert stats["minted"] == 0
    assert stats["links_to_held"] == stats["links_to_minted"] == 0
    assert {t: _rows(conn, t) for t in once} == once


def test_the_command_line_links_the_named_volumes(tmp_path):
    db = tmp_path / "corpus.db"
    _corpus(str(db)).close()
    assert people.main([str(db), "--quiet", "--link-volumes",
                        "patent/new"]) == 0
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM entry_persons"
                        " WHERE entry_id IN (4, 5, 6, 7)").fetchone()[0] == 4


def test_an_unknown_volume_writes_nothing(tmp_path):
    db = tmp_path / "corpus.db"
    _corpus(str(db)).close()
    before = db.read_bytes()
    assert people.main([str(db), "--quiet", "--link-volumes", "patent/new",
                        "patent/none"]) == 2
    assert db.read_bytes() == before


def test_the_link_is_no_rebuild(tmp_path):
    db = tmp_path / "corpus.db"
    with pytest.raises(SystemExit):
        people.main([str(db), "--reextract", "--link-volumes", "patent/new"])
    assert not db.exists()                 # refused before it is opened


def _with(conn, eid, text, index_heads=()):
    conn.execute("INSERT INTO entries VALUES (?, 2, ?)", (eid, text))
    if index_heads:
        conn.execute("CREATE TABLE printed_index (headword TEXT)")
        conn.executemany("INSERT INTO printed_index VALUES (?)",
                         [(h,) for h in index_heads])
    conn.commit()


def test_a_numeral_read_as_a_surname_mints_no_one():
    # the first name the rehearsal minted was King Edward III, read "IIL";
    # purge_numeral_persons asks no index, so neither does this refusal
    conn = _corpus()
    _with(conn, 8, "Grant to Edward IIL of the manor of Penbeher.",
          index_heads=["IIL"])
    stats = people.link_by_fold(conn, [8], quiet=True)
    assert stats["minted"] == 0 and stats["refused"] == 1
    assert conn.execute("SELECT COUNT(*) FROM entry_persons"
                        " WHERE entry_id = 8").fetchone()[0] == 0


def test_a_damaged_surname_mints_no_one_unless_the_index_prints_it():
    conn = _corpus()
    _with(conn, 8, "Pardon to John Wvght for the death of Hugh.")
    assert people.link_by_fold(conn, [8], quiet=True)["refused"] == 1
    conn = _corpus()
    _with(conn, 8, "Pardon to John Wvght for the death of Hugh.",
          index_heads=["Wvght, John"])
    stats = people.link_by_fold(conn, [8], quiet=True)
    assert stats["minted"] == 1 and stats["refused"] == 0
