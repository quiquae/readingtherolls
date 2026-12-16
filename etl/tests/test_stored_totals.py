"""A stored count is a promise about where a button leads.

The site puts these numbers on links: "215,759 issued here" is an anchor, and
when the number is stale the anchor lies about its own destination. Two ways
they went stale, both fixed at the cause and both pinned here.
"""
import sqlite3

from etl.db import recount_stored_totals


def _corpus():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_count INTEGER);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " entry_count INTEGER);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INT,"
        " volume_id INT, source TEXT);"
        "INSERT INTO locations VALUES (1,'westminster',999);"
        "INSERT INTO volumes VALUES (1,'patent/one',999);")
    c.executemany("INSERT INTO entries(location_id, volume_id, source)"
                  " VALUES (1,1,?)", [("ref",), ("ia",), ("ia",)])
    return c


def test_a_stale_count_is_corrected_and_reported():
    conn = _corpus()
    moved = recount_stored_totals(conn, quiet=True)
    assert moved == {"volumes": 1, "locations": 1}
    assert conn.execute("SELECT entry_count FROM locations").fetchone()[0] == 3
    assert conn.execute("SELECT entry_count FROM volumes").fetchone()[0] == 3


def test_a_count_already_right_is_reported_as_untouched():
    conn = _corpus()
    recount_stored_totals(conn, quiet=True)
    assert recount_stored_totals(conn, quiet=True) == \
        {"volumes": 0, "locations": 0}


def test_a_place_left_with_no_entries_says_none_rather_than_its_old_total():
    """The failure that reached the public site. Stripping a source deletes
    entries; a place that kept its old total then advertised entries the
    corpus no longer holds."""
    conn = _corpus()
    recount_stored_totals(conn, quiet=True)
    conn.execute("DELETE FROM entries WHERE source = 'ref'")
    recount_stored_totals(conn, quiet=True)
    assert conn.execute("SELECT entry_count FROM locations").fetchone()[0] == 2


def test_a_corpus_without_those_tables_is_not_an_error():
    conn = sqlite3.connect(":memory:")
    conn.executescript("CREATE TABLE entries (id INTEGER PRIMARY KEY);")
    assert recount_stored_totals(conn, quiet=True) == {}
