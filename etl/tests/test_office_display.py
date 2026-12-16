""""Abbot of Ci" is not an institution, and "Earl of Pembroke" is — even
though the gazetteer has never heard of Pembroke.

Numbers in the assertions are measured on the served corpus."""
import sqlite3

from etl import offices


def _db():
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INT, variant_name TEXT);"
        "CREATE TABLE offices (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, title TEXT, of_place TEXT);"
        "CREATE TABLE office_holders (office_id INT, person_id INT);")
    conn.execute("INSERT INTO locations VALUES (1,'Cirencester')")
    conn.execute("INSERT INTO location_variants VALUES (1,1,'Cyrencestre')")
    return conn


def _office(conn, oid, canon, title, of, holders):
    conn.execute("INSERT INTO offices VALUES (?,?,?,?,?)",
                 (oid, canon.lower().replace(" ", "-"), canon, title, of))
    for pid in range(holders):
        conn.execute("INSERT INTO office_holders VALUES (?,?)", (oid, oid * 100 + pid))


def _verdicts(conn):
    return {r["canonical_name"]: r for r in offices.derive_office_display(conn)}


def test_a_truncated_jurisdiction_held_once_is_withheld():
    """The owner's own example. "Ci" is a place name cut short by a scan and
    one garbled reading is not a succession."""
    conn = _db()
    _office(conn, 1, "Abbot of Ci", "Abbot", "Ci", 1)
    got = _verdicts(conn)["Abbot of Ci"]
    assert got["verdict"] == "withhold"
    assert "not a place we can recognise" in got["why"]


def test_the_same_title_spelled_out_is_shown():
    conn = _db()
    _office(conn, 1, "Abbot of Cirencester", "Abbot", "Cirencester", 2)
    assert _verdicts(conn)["Abbot of Cirencester"]["verdict"] == "show"


def test_a_medieval_spelling_of_a_place_still_resolves():
    """location_variants holds 14,582 spellings against 2,902 places, and a
    jurisdiction printed the way the clerk spelled it is still a
    jurisdiction."""
    conn = _db()
    _office(conn, 1, "Abbot of Cyrencestre", "Abbot", "Cyrencestre", 1)
    assert _verdicts(conn)["Abbot of Cyrencestre"]["verdict"] == "show"


def test_several_holders_carry_an_office_the_gazetteer_never_heard_of():
    """The clause that saves the earldoms. Pembroke, Ulster, Ormond, Desmond
    and Buchan are in no gazetteer this corpus holds, and a place test alone
    would withhold the great Irish and Marcher earldoms as scanner noise."""
    conn = _db()
    _office(conn, 1, "Earl of Pembroke", "Earl", "Pembroke", 37)
    got = _verdicts(conn)["Earl of Pembroke"]
    assert got["verdict"] == "show"
    assert got["jurisdiction_resolves"] == 0 and got["held_by_several"] == 1


def test_one_holder_of_a_real_place_is_still_an_office():
    """The other clause doing its own work: "Earl of York" is held once in
    this corpus and York is unmistakably a place."""
    conn = _db()
    conn.execute("INSERT INTO locations VALUES (2,'York')")
    _office(conn, 1, "Earl of York", "Earl", "York", 1)
    assert _verdicts(conn)["Earl of York"]["verdict"] == "show"


def test_a_bare_title_with_no_jurisdiction_and_one_holder_is_withheld():
    conn = _db()
    _office(conn, 1, "Chaplain", "Chaplain", None, 1)
    got = _verdicts(conn)["Chaplain"]
    assert got["verdict"] == "withhold" and "no jurisdiction" in got["why"]


def test_the_boundary_is_more_than_one_person():
    places = {"cirencester"}
    assert offices.judge_office("Nowhere", 2, places)[0] == "show"
    assert offices.judge_office("Nowhere", 1, places)[0] == "withhold"


def test_withheld_is_a_verdict_not_a_deletion():
    """This project marks a reading, it does not erase one. The row survives
    the judgement with its holders and its name intact; only the office LISTS
    are filtered, by `load_withheld`."""
    conn = _db()
    _office(conn, 1, "Abbot of Ci", "Abbot", "Ci", 1)
    rows = offices.derive_office_display(conn)
    assert len(rows) == 1
    assert rows[0]["canonical_name"] == "Abbot of Ci" and rows[0]["holders"] == 1
    assert conn.execute("SELECT COUNT(*) FROM offices").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM office_holders").fetchone()[0] == 1


def test_load_withheld_shows_everything_when_the_file_is_missing():
    assert offices.load_withheld("/nonexistent/office_display.csv") == set()
