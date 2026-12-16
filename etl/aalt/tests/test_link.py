"""Post-ingest linkage of OCR entries to the place graph."""
import sqlite3

from etl.aalt import link


def _db():
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE locations(id INTEGER PRIMARY KEY, slug TEXT, canonical_name TEXT,"
        " county TEXT, latitude REAL, longitude REAL, geocoding_source TEXT,"
        " geocoding_confidence REAL);"
        "CREATE TABLE location_variants(location_id INT, variant_name TEXT);"
        "CREATE TABLE entries(id INTEGER PRIMARY KEY, raw_location_text TEXT, location_id INT);"
        "INSERT INTO locations(id,slug,canonical_name) VALUES (1,'westminster','Westminster');")
    return c


def test_link_locations_matches_existing_and_skips_garble():
    c = _db()
    for _ in range(3):
        c.execute("INSERT INTO entries(raw_location_text) VALUES ('Westminster')")
    c.execute("INSERT INTO entries(raw_location_text) VALUES ('tminster')")  # 1x garble
    res = link.link_locations(c, min_new_freq=5, quiet=True)
    assert c.execute("SELECT count(*) FROM entries WHERE location_id=1").fetchone()[0] == 3
    # a lone glyph-garbled place is left unlinked, not turned into a location
    assert c.execute("SELECT location_id FROM entries WHERE raw_location_text='tminster'"
                     ).fetchone()[0] is None
    assert res == {"linked": 3, "made": 0}


def test_link_locations_creates_frequent_clean_new_place():
    c = _db()
    for _ in range(6):
        c.execute("INSERT INTO entries(raw_location_text) VALUES ('Berwick-upon-Tweed')")
    res = link.link_locations(c, min_new_freq=5, quiet=True)
    row = c.execute("SELECT canonical_name, geocoding_source FROM locations"
                    " WHERE canonical_name LIKE 'Berwick%'").fetchone()
    assert row and row[1] == "ocr_unverified"      # created, marked unverified
    assert res == {"linked": 6, "made": 1}


def test_link_locations_is_idempotent():
    c = _db()
    for _ in range(3):
        c.execute("INSERT INTO entries(raw_location_text) VALUES ('Westminster')")
    link.link_locations(c, quiet=True)
    again = link.link_locations(c, quiet=True)      # nothing left to link
    assert again == {"linked": 0, "made": 0}


# ---------------------------------------------------------------------------
# A key two canonical names share. Found 2026-10-05 by the place pass:
# `normalize_location('Westminster William')` is `Westminster`, the index
# folded every canonical name through it and the last row the scan returned
# won, so the key `westminster` named location 2456, `Westminster William`
# (1 entry), over location 14, `Westminster` (183,098). Every `Westminster`
# the next ingest brought would have been linked to the one-entry row.


def _locations(c, *rows):
    """rows of (id, canonical_name, linked entries)"""
    for lid, name, n in rows:
        c.execute("INSERT INTO locations(id,slug,canonical_name) VALUES (?,?,?)",
                  (lid, f"loc-{lid}", name))
        for _ in range(n):
            c.execute("INSERT INTO entries(raw_location_text, location_id)"
                      " VALUES (?,?)", (name, lid))


def _bare():
    c = _db()
    c.execute("DELETE FROM locations")
    return c


def _attested(*rows):
    """`locations` as the served corpus has it, with the covering index
    db/schema_sqlite.sql gives it, (entry_count DESC, canonical_name), which
    the planner reads the table through: busiest first, then by name."""
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE locations(id INTEGER PRIMARY KEY, slug TEXT, canonical_name TEXT,"
        " county TEXT, latitude REAL, longitude REAL, geocoding_source TEXT,"
        " geocoding_confidence REAL, entry_count INTEGER DEFAULT 0);"
        "CREATE INDEX idx_locations_attested ON locations(entry_count DESC, canonical_name);"
        "CREATE TABLE location_variants(location_id INT, variant_name TEXT);"
        "CREATE TABLE entries(id INTEGER PRIMARY KEY, raw_location_text TEXT, location_id INT);")
    for lid, name, n in rows:
        c.execute("INSERT INTO locations(id,slug,canonical_name,entry_count)"
                  " VALUES (?,?,?,?)", (lid, f"loc-{lid}", name, n))
        for _ in range(n):
            c.execute("INSERT INTO entries(raw_location_text, location_id)"
                      " VALUES (?,?)", (name, lid))
    return c


def test_a_shared_key_goes_to_the_place_named_it_not_the_last_row_read():
    # the served corpus's three rows, in its own id order
    c = _bare()
    _locations(c, (14, "Westminster", 3), (1829, "Westminster John", 1),
               (2456, "Westminster William", 1))
    assert link._location_index(c)["westminster"] == 14
    c.execute("INSERT INTO entries(raw_location_text) VALUES ('Westminster')")
    link.link_locations(c, quiet=True)
    assert c.execute("SELECT location_id FROM entries WHERE location_id IS NULL"
                     " OR id = (SELECT max(id) FROM entries)").fetchall() == [(14,)]


def test_the_place_named_it_wins_when_it_is_the_later_row_too():
    # first-wins would pass the test above and fail this one
    c = _bare()
    _locations(c, (1, "Westminster William", 0), (2, "Westminster", 0))
    assert link._location_index(c)["westminster"] == 2


def test_the_place_named_it_wins_over_a_busier_folded_name():
    # the name is asked first: a folded name is a damaged copy of the key,
    # however many entries an older linker gave it
    c = _bare()
    _locations(c, (1, "Westminster", 1), (2, "Westminster William", 5))
    assert link._location_index(c)["westminster"] == 1


def test_among_folded_names_the_busiest_wins():
    c = _bare()
    _locations(c, (1, "Westminster John", 1), (2, "Westminster William", 5))
    assert link._location_index(c)["westminster"] == 2


def test_a_tie_goes_to_the_oldest_row_whatever_order_the_rows_come_in():
    # read through the served corpus's index, the three tied rows come 5, 3,
    # 7 (by name), so neither the first row read nor the last is the oldest
    c = _attested((5, "Westminster Henry", 0), (3, "Westminster John", 0),
                  (7, "Westminster William", 0))
    assert [r[0] for r in c.execute("SELECT id, canonical_name FROM locations")] \
        == [5, 3, 7]
    assert link._location_index(c)["westminster"] == 3


def test_among_variants_the_lowest_location_id_wins_never_the_busiest():
    # `West` holds spellings of other places on the served corpus; a count
    # would hand it their keys. The variants are read in location id order,
    # the order the served corpus's own index gives them, so no plan moves it.
    c = _bare()
    _locations(c, (3907, "West", 5), (158, "Thorney", 1), (200, "Malling", 0))
    for lid in (3907, 158, 200):      # first and last read are both wrong
        c.execute("INSERT INTO location_variants VALUES (?, 'Thorneye')", (lid,))
    assert link._location_index(c)["thorneye"] == 158


def test_a_variant_never_takes_a_key_a_canonical_name_holds():
    c = _bare()
    _locations(c, (1, "Westminster", 0), (2, "Weatminster", 4))
    c.execute("INSERT INTO location_variants VALUES (2, 'Westminster')")
    assert link._location_index(c)["westminster"] == 1


def test_the_answer_does_not_depend_on_the_order_the_planner_reads_rows_in():
    # The served corpus's planner reads `locations` through the covering index
    # db/schema_sqlite.sql gives it (entry_count DESC, canonical_name), busiest
    # first, so "the last row wins" was "the least-used row wins". Here the
    # rowid order and that order disagree: the rows were made in the opposite
    # order to their use.
    c = _attested((1, "Westminster William", 1), (2, "Westminster", 3))
    plan = " ".join(r[-1] for r in c.execute(
        "EXPLAIN QUERY PLAN SELECT id, canonical_name FROM locations"))
    assert "idx_locations_attested" in plan       # the order this test is about
    assert link._location_index(c)["westminster"] == 2
