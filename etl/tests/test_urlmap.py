import sqlite3

from etl.urlmap import (SCHEMA, build_name_groups, build_redirects,
                        person_path)


def _db(persons=(), entries=(), labels=()):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT);"
        "CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY, stable_id TEXT);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT, surname_key TEXT,"
        " entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE person_identity (person_id INTEGER PRIMARY KEY, stable_id TEXT);"
        "CREATE TABLE family_labels (surname_key TEXT PRIMARY KEY, label TEXT,"
        " votes INTEGER, source TEXT);"
    )
    conn.executescript(SCHEMA)
    for eid, slug, sid in entries:
        conn.execute("INSERT INTO entries (id, slug) VALUES (?,?)", (eid, slug))
        conn.execute("INSERT INTO entry_identity (entry_id, stable_id) VALUES (?,?)",
                     (eid, sid))
    for pid, slug, sid, skey, n in persons:
        conn.execute("INSERT INTO persons (id, slug, surname_key, entry_count)"
                     " VALUES (?,?,?,?)", (pid, slug, skey, n))
        conn.execute("INSERT INTO person_identity (person_id, stable_id) VALUES (?,?)",
                     (pid, sid))
    for key, label in labels:
        conn.execute("INSERT INTO family_labels (surname_key, label, votes, source)"
                     " VALUES (?,?,1,'printed-index')", (key, label))
    conn.commit()
    return conn


def test_person_path_puts_the_serial_first():
    assert person_path("p565", "andrew-de-sackville") == "/person/p565-andrew-de-sackville"
    assert person_path("p565", None) == "/person/p565"


def test_the_phonetic_key_is_replaced_by_the_printed_headword():
    conn = _db(labels=[("er", "Eure"), ("burg", "Burgh")],
               persons=[(1, "john-de-eure", "p1", "er", 3)])
    assert build_name_groups(conn) == 2
    rows = {r["name_slug"]: r["label"]
            for r in conn.execute("SELECT name_slug, label FROM name_groups")}
    assert rows == {"eure": "Eure", "burgh": "Burgh"}


def test_two_keys_printing_one_headword_share_one_page():
    """Same name, same page — that is the point of a name group."""
    conn = _db(labels=[("sakvl", "Sackville"), ("skvl", "Sackville")],
               persons=[(1, "a", "p1", "sakvl", 2), (2, "b", "p2", "skvl", 5)])
    assert build_name_groups(conn) == 1
    row = conn.execute("SELECT * FROM name_groups").fetchone()
    assert row["name_slug"] == "sackville"
    assert row["surname_keys"] == "sakvl|skvl"
    assert row["n_people"] == 2 and row["n_entries"] == 7


def test_every_old_path_resolves_somewhere():
    conn = _db(
        entries=[(1, "close-ia_calendarofcloser04grea-02958", "ccr07.532.3")],
        persons=[(838, "andrew-de-sackville", "p565", "sakvl", 151)],
        labels=[("sakvl", "Sackville")])
    build_name_groups(conn)
    counts = build_redirects(conn)
    assert counts == {"entry": 1, "person": 1, "family": 1}
    got = {r["old_path"]: r["new_path"]
           for r in conn.execute("SELECT old_path, new_path FROM url_redirects")}
    assert got["/entry/close-ia_calendarofcloser04grea-02958"] == "/entry/ccr07.532.3"
    assert got["/person/andrew-de-sackville"] == "/person/p565-andrew-de-sackville"
    assert got["/family/sakvl"] == "/name/sackville"


def test_rebuilding_is_idempotent():
    conn = _db(entries=[(1, "old-slug", "ccr07.1.1")],
               persons=[(1, "p-slug", "p1", "k", 1)],
               labels=[("k", "Key")])
    build_name_groups(conn); build_redirects(conn)
    build_name_groups(conn); build_redirects(conn)
    n = conn.execute("SELECT count(*) FROM url_redirects").fetchone()[0]
    assert n == 3


def test_missing_tables_are_survivable():
    """Older databases lack the identity tables; this must not explode."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    assert build_name_groups(conn) == 0
    assert build_redirects(conn) == {"entry": 0, "person": 0, "family": 0}
