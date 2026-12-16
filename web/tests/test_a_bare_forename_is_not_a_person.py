"""A record holding every unnamed Joan is not a woman.

    "we can't show 1 name people !! 'joan' is not enough for a person"

112 records of 285,428 are a forename and nothing else. Between them they hold
1,454 entries -- real readings of real writs -- and the relationship extractor
read 5,848 rows off them, touching more than 1,400 distinct real people. "Joan"
alone carries 861 of those rows and 153 invented relatives, drawn as a family.

TWO RULES, AND THEY PULL OPPOSITE WAYS. The entries stay: this project does not
delete a reading, and every one of them is somebody's evidence. The apparatus
goes: the kin, the circle and the family were all read off the assumption that
one record is one woman, and none of them is true.

`persons.unidentified` is etl.people's own verdict, written at build time. The
column does not exist on a corpus built before it, and the site has to keep
working on one, so both states are pinned here.
"""
import re
import sqlite3

from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET


def _db(tmp_path, unidentified, name="bare.db"):
    db = tmp_path / name
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS person_relationships ("
        " id INTEGER PRIMARY KEY, person_id INTEGER, role TEXT,"
        " related_name TEXT, related_person_id INTEGER, entry_id INTEGER,"
        " event_type TEXT, confidence REAL, uncertain INTEGER DEFAULT 0,"
        " inferred INTEGER DEFAULT 1);")
    conn.execute("INSERT INTO person_relationships (person_id, role,"
                 " related_name, entry_id, confidence)"
                 " VALUES (1, 'daughter', 'Richard de Invented', 1, 0.7)")
    if unidentified:
        conn.execute("UPDATE persons SET unidentified = 1, surname = ''"
                     " WHERE id = 1")
    conn.commit()
    conn.close()
    return db


def _client(db, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def test_the_entries_are_kept_and_stay_reachable(tmp_path, monkeypatch):
    """The one thing that must not happen. A duplicate scan or a bucket record
    is marked and collapsed at view time, never deleted."""
    with _client(_db(tmp_path, True), monkeypatch) as c:
        r = c.get("/person/joan-sackville")
        assert r.status_code == 200, "the record was removed, not marked"
        assert "/entry/" in r.text, "the entries behind it are unreachable"


def test_the_page_says_what_the_record_is(tmp_path, monkeypatch):
    with _client(_db(tmp_path, True), monkeypatch) as c:
        body = " ".join(c.get("/person/joan-sackville").text.split())
        assert "do not further identify" in body, \
            "a bucket of people presented as a person, with nothing said"


def test_the_invented_apparatus_is_suppressed(tmp_path, monkeypatch):
    with _client(_db(tmp_path, True), monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert "Richard de Invented" not in body, "a fabricated relative"
        assert "/family/" not in body, "a family read off a forename"
        assert c.get("/person/joan-sackville/connections").status_code == 200


def test_it_is_kept_out_of_the_directory(tmp_path, monkeypatch):
    with _client(_db(tmp_path, True), monkeypatch) as c:
        assert "joan-sackville" not in c.get("/people").text


def test_a_named_person_is_untouched(tmp_path, monkeypatch):
    """The other half of the rule, and the one a guard like this usually
    breaks: everybody else keeps everything."""
    with _client(_db(tmp_path, False, "named.db"), monkeypatch) as c:
        body = c.get("/person/joan-sackville").text
        assert "Richard de Invented" in body
        assert "do not further identify" not in body
        assert "joan-sackville" in c.get("/people").text


def test_the_site_works_on_a_corpus_built_before_the_column(tmp_path, monkeypatch):
    """`unidentified` rides a rebuild that has not swapped yet. Absent, the
    pages behave as they do today rather than excluding everybody -- a guard
    that hid the whole directory would be worse than the gap it closes."""
    db = _db(tmp_path, False, "old.db")
    conn = sqlite3.connect(str(db))
    cols = [r[1] for r in conn.execute("PRAGMA table_info(persons)")]
    keep = [c for c in cols if c != "unidentified"]
    conn.execute(f"CREATE TABLE p2 AS SELECT {', '.join(keep)} FROM persons")
    conn.execute("DROP TABLE persons")
    conn.execute("ALTER TABLE p2 RENAME TO persons")
    conn.commit()
    conn.close()
    with _client(db, monkeypatch) as c:
        for path in ("/person/joan-sackville", "/people",
                     "/person/joan-sackville/connections"):
            assert c.get(path).status_code == 200, path
        assert "joan-sackville" in c.get("/people").text
