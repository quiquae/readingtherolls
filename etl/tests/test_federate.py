"""Federation hub: schema, source registry, and attestation generation."""
import sqlite3

from etl import federate


def _mini_db():
    """Minimal native schema (entries / persons / entry_persons / locations)."""
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE locations(id INTEGER PRIMARY KEY, canonical_name TEXT);
        CREATE TABLE persons(id INTEGER PRIMARY KEY, canonical_name TEXT);
        CREATE TABLE entries(id INTEGER PRIMARY KEY, primary_type TEXT,
            entry_date TEXT, year INTEGER, location_id INTEGER, source_url TEXT);
        CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INTEGER,
            person_id INTEGER, confidence REAL, method TEXT);
        INSERT INTO locations VALUES (1,'York');
        INSERT INTO persons VALUES (1,'John de Warenne'),(2,'Joan de Sackville');
        INSERT INTO entries VALUES
            (10,'grant','1330-05-01',1330,1,'https://ref/e10'),
            (11,'protection','1340-02-02',1340,NULL,'https://ref/e11');
        INSERT INTO entry_persons VALUES
            (100,10,1,0.6,'exact_string'),
            (101,11,1,0.6,'exact_string'),
            (102,10,2,0.4,'inferred_wife');
    """)
    conn.commit()
    return conn


def test_schema_and_source_registry():
    conn = _mini_db()
    federate.ensure_schema(conn)
    sid = federate.register_source(conn, federate.PATENT_CLOSE)
    assert sid == conn.execute(
        "SELECT id FROM sources WHERE key='patent-close'").fetchone()[0]
    # upsert is idempotent — same key, no duplicate row
    federate.register_source(conn, federate.PATENT_CLOSE)
    assert conn.execute("SELECT COUNT(*) FROM sources WHERE key='patent-close'"
                        ).fetchone()[0] == 1


def test_generate_attestations_and_assertions():
    conn = _mini_db()
    federate.ensure_schema(conn)
    res = federate.generate_patent_close(conn)
    assert res["attestations"] == 3
    assert res["confirmed"] == 2          # two exact_string links
    assert res["candidate"] == 1          # one inferred_wife link

    # attestation carries source separation + link-back into the native record
    row = conn.execute(
        "SELECT record_domain, native_ref, link_back_uri, role, year "
        "FROM attestations WHERE uri='patent-close:ep100'").fetchone()
    assert row == ("chancery", "10", "https://ref/e10", "grant", 1330)

    # inferred link is a CANDIDATE, contextual — never silently confirmed
    a = conn.execute(
        "SELECT status, method FROM person_assertions pa "
        "JOIN attestations at ON at.id=pa.attestation_id "
        "WHERE at.uri='patent-close:ep102'").fetchone()
    assert a == ("candidate", "contextual")


def test_generation_is_idempotent():
    conn = _mini_db()
    federate.ensure_schema(conn)
    federate.generate_patent_close(conn)
    federate.generate_patent_close(conn)          # re-run must not duplicate
    assert conn.execute("SELECT COUNT(*) FROM attestations").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM person_assertions"
                        ).fetchone()[0] == 3


def test_separation_query_by_domain():
    conn = _mini_db()
    federate.ensure_schema(conn)
    federate.generate_patent_close(conn)
    # "chancery only" is a filter, not a migration
    n = conn.execute(
        "SELECT COUNT(*) FROM attestations WHERE record_domain='chancery'"
    ).fetchone()[0]
    assert n == 3
    assert conn.execute(
        "SELECT COUNT(*) FROM attestations WHERE record_domain='military'"
    ).fetchone()[0] == 0
