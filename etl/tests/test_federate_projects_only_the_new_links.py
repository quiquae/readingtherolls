"""`etl.federate --only-unattested`: the new links get their attestations,
nothing else moves.

On 2026-11-17, rehearsing the Iowa write end to end, `etl.verify` failed
three hub gates on the clone, each short by exactly the 34,947 links
`etl.people --link-volumes` had written, because nothing projected them into
`attestations` and `person_assertions`. The whole pass clears the source and
re-copies every entry's date, place and act type, which there would have
rewritten 247,692 served attestations. With the flag it projects only the
links that hold no attestation: on that clone 34,947 rows each, the whole
pass's rows exactly, and 0 served rows changed.
"""
import sqlite3

from etl import federate


def _hub():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE locations(id INTEGER PRIMARY KEY, canonical_name TEXT);
        CREATE TABLE persons(id INTEGER PRIMARY KEY, canonical_name TEXT);
        CREATE TABLE entries(id INTEGER PRIMARY KEY, primary_type TEXT,
            entry_date TEXT, year INTEGER, location_id INTEGER, source_url TEXT);
        CREATE TABLE entry_persons(id INTEGER PRIMARY KEY, entry_id INTEGER,
            person_id INTEGER, confidence REAL, method TEXT);
        INSERT INTO persons VALUES (1,'John de Warenne'),(2,'Joan de Sackville');
        INSERT INTO entries VALUES
            (10,'grant','1330-05-01',1330,1,'https://ref/e10'),
            (11,'protection','1340-02-02',1340,NULL,'https://ref/e11');
        INSERT INTO entry_persons VALUES
            (100,10,1,0.6,'exact_string'),
            (102,10,2,0.4,'inferred_wife');
    """)
    federate.ensure_schema(conn)
    federate.generate_patent_close(conn)
    # the served hub is older than the entries: a date repaired since
    conn.execute("UPDATE entries SET entry_date='1331-05-01', year=1331"
                 " WHERE id=10")
    # and new links since, one on an entry that already had one
    conn.executemany("INSERT INTO entry_persons VALUES (?,?,?,?,?)",
                     [(103, 11, 1, 0.6, "exact_string"),
                      (104, 10, 1, 0.4, "inferred_relation")])
    conn.commit()
    return conn


def _rows(conn, table):
    return conn.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()


A = ("uri, source_id, record_domain, native_ref, raw_person_form, role,"
     " date_start, year, place_id, link_back_uri, confidence")


def test_the_served_rows_are_left_as_they_stand():
    conn = _hub()
    att, ass = _rows(conn, "attestations"), _rows(conn, "person_assertions")
    federate.generate_patent_close(conn, unattested_only=True)
    assert _rows(conn, "attestations")[:len(att)] == att
    assert _rows(conn, "person_assertions")[:len(ass)] == ass
    # the stale copy stays stale: this pass re-judges nothing
    assert conn.execute("SELECT date_start FROM attestations"
                        " WHERE uri='patent-close:ep100'").fetchone() == ("1330-05-01",)


def test_the_new_links_get_exactly_the_whole_pass_rows():
    narrow = _hub()
    res = federate.generate_patent_close(narrow, unattested_only=True)
    whole = _hub()
    federate.generate_patent_close(whole)
    new = ("patent-close:ep103", "patent-close:ep104")

    def att(conn):
        return conn.execute(f"SELECT {A} FROM attestations WHERE uri IN (?,?)"
                            " ORDER BY uri", new).fetchall()

    def ass(conn):
        return conn.execute(
            "SELECT a.uri, p.person_id, p.confidence, p.method, p.status,"
            " p.asserted_by FROM person_assertions p JOIN attestations a"
            " ON a.id = p.attestation_id WHERE a.uri IN (?,?) ORDER BY a.uri",
            new).fetchall()
    assert att(narrow) == att(whole) and len(att(narrow)) == 2
    assert ass(narrow) == ass(whole)
    assert res["added"] == 2
    assert res["attestations"] == res["confirmed"] + res["candidate"] == 4


def test_again_adds_nothing():
    conn = _hub()
    federate.generate_patent_close(conn, unattested_only=True)
    att, ass = _rows(conn, "attestations"), _rows(conn, "person_assertions")
    res = federate.generate_patent_close(conn, unattested_only=True)
    assert res["added"] == 0
    assert _rows(conn, "attestations") == att
    assert _rows(conn, "person_assertions") == ass


def test_an_attestation_without_its_assertion_gets_one():
    conn = _hub()
    conn.execute("DELETE FROM person_assertions WHERE attestation_id ="
                 " (SELECT id FROM attestations WHERE uri='patent-close:ep102')")
    conn.commit()
    federate.generate_patent_close(conn, unattested_only=True)
    n = conn.execute("SELECT COUNT(*) FROM person_assertions p JOIN attestations a"
                     " ON a.id = p.attestation_id WHERE a.uri='patent-close:ep102'"
                     ).fetchone()[0]
    assert n == 1
    assert conn.execute("SELECT COUNT(*) FROM person_assertions").fetchone()[0] == 4


def test_the_command_says_it_cleared_nothing(tmp_path, capsys):
    path = tmp_path / "hub.db"
    src = _hub()
    src.backup(dst := sqlite3.connect(path))
    dst.close()
    assert federate.main([str(path), "--only-unattested"]) == 0
    out = capsys.readouterr().out
    assert "2 attestations added" in out and "nothing cleared" in out
