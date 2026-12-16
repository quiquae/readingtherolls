import sqlite3

from etl.canonical import canonical_sql, excluded_counts, ledger_sentences


def _db(*, identity=None, textclass=None, rereadings=None):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("CREATE TABLE entries (id INTEGER PRIMARY KEY);")
    conn.executemany("INSERT INTO entries (id) VALUES (?)", [(i,) for i in range(1, 8)])
    if identity is not None:
        conn.executescript("CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY,"
                           " is_primary INTEGER);")
        conn.executemany("INSERT INTO entry_identity VALUES (?,?)", identity)
    if textclass is not None:
        conn.executescript("CREATE TABLE entry_text_class (entry_id INTEGER PRIMARY KEY,"
                           " text_class TEXT);")
        conn.executemany("INSERT INTO entry_text_class VALUES (?,?)", textclass)
    if rereadings is not None:
        conn.executescript("CREATE TABLE entry_rereadings (entry_id INTEGER,"
                           " other_id INTEGER);")
        conn.executemany("INSERT INTO entry_rereadings VALUES (?,?)", rereadings)
    conn.commit()
    return conn


def _kept(conn):
    sql = f"SELECT e.id FROM entries e WHERE {canonical_sql(conn)} ORDER BY e.id"
    return [r[0] for r in conn.execute(sql)]


def test_a_corpus_with_no_markers_keeps_everything():
    conn = _db()
    assert canonical_sql(conn) == "1=1"
    assert _kept(conn) == [1, 2, 3, 4, 5, 6, 7]


def test_second_readings_drop_out():
    conn = _db(identity=[(i, 1) for i in (1, 2, 3, 4, 5)] + [(6, 0), (7, 0)])
    assert _kept(conn) == [1, 2, 3, 4, 5]


def test_paratext_and_damaged_drop_out():
    conn = _db(textclass=[(1, "record"), (2, "paratext"), (3, "damaged")])
    assert _kept(conn) == [1, 4, 5, 6, 7]   # 4-7 have no row, so they are records


def test_both_reasons_compose():
    conn = _db(identity=[(1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (6, 0), (7, 1)],
               textclass=[(2, "paratext"), (7, "damaged")])
    assert _kept(conn) == [1, 3, 4, 5]


def test_rereadings_are_used_when_identity_is_absent():
    """Older builds have the raw table but not the minted identity."""
    conn = _db(rereadings=[(1, 6), (2, 7)])
    assert _kept(conn) == [1, 2, 3, 4, 5]


def test_identity_wins_over_the_raw_table():
    """Both present: identity is the later, authoritative pass — not both."""
    conn = _db(identity=[(i, 1) for i in range(1, 8)],
               rereadings=[(1, 6)])
    assert _kept(conn) == [1, 2, 3, 4, 5, 6, 7]


def test_the_ledger_counts_and_speaks():
    conn = _db(identity=[(1, 1), (2, 0), (3, 0)],
               textclass=[(4, "paratext"), (5, "damaged"), (6, "damaged")])
    counts = excluded_counts(conn)
    assert counts == {"second_readings": 2, "paratext": 1, "damaged": 2}
    said = ledger_sentences(counts)
    assert any("2 second scans" in s for s in said)
    assert any("1 pages of the publisher" in s for s in said)


def test_the_ledger_is_silent_when_nothing_was_excluded():
    assert ledger_sentences(excluded_counts(_db())) == []


# ---------------------------------------------------------------------------
# Places. Same idea one dimension over: a location that is another location's
# name misread is marked, and collapsed wherever places are listed.
# ---------------------------------------------------------------------------
from etl.canonical import (fold_group, fold_head, folded_county_moves,   # noqa: E402
                           place_canonical_sql, place_county_sql,
                           place_entries_sql, place_folds)


def _places(*, folds=None):
    """Westminster and its scanner misreading, plus a place on its own dot."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, county TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INTEGER);")
    conn.executemany("INSERT INTO locations VALUES (?,?,?,?)", [
        (1, "westminster", "Westminster", "Middlesex"),
        (2, "westminister", "Westminister", "Greater London"),
        (3, "york", "York", "Yorkshire")])
    conn.executemany("INSERT INTO entries VALUES (?,?)",
                     [(10, 1), (11, 1), (12, 2), (13, 3)])
    if folds is not None:
        conn.executescript(
            "CREATE TABLE location_identity (location_id INTEGER PRIMARY KEY,"
            " folded_into INTEGER, verdict TEXT, basis TEXT, decided_by TEXT);")
        conn.executemany("INSERT INTO location_identity VALUES (?,?,?,?,?)",
                         [(v, h, "index-silent", "b", "t") for v, h in folds])
    conn.commit()
    return conn


def _listed(conn):
    return [r[0] for r in conn.execute(
        f"SELECT l.slug FROM locations l WHERE {place_canonical_sql(conn)}"
        " ORDER BY l.id")]


def _counted(conn):
    """What a list of places would print beside each one."""
    return {r[0]: r[1] for r in conn.execute(
        "SELECT l.slug, COUNT(e.id) FROM locations l LEFT JOIN entries e ON "
        + place_entries_sql(conn)
        + f" WHERE {place_canonical_sql(conn)} GROUP BY l.id")}


def test_a_corpus_with_no_marks_lists_every_place_and_counts_as_before():
    conn = _places()
    assert place_canonical_sql(conn) == "1=1"
    assert _listed(conn) == ["westminster", "westminister", "york"]
    assert _counted(conn) == {"westminster": 2, "westminister": 1, "york": 1}


def test_an_empty_marks_table_changes_nothing():
    """A pass that has run and folded nothing must not be a pass that hid
    every place. The table exists; it says nothing."""
    conn = _places(folds=[])
    assert _listed(conn) == ["westminster", "westminister", "york"]
    assert _counted(conn) == {"westminster": 2, "westminister": 1, "york": 1}


def test_a_folded_place_leaves_the_list_and_its_entries_join_the_head():
    conn = _places(folds=[(2, 1)])
    assert _listed(conn) == ["westminster", "york"]
    assert _counted(conn) == {"westminster": 3, "york": 1}


def test_no_entry_becomes_unreachable():
    """The whole safety condition in one line: every entry is still counted
    under exactly one listed place."""
    conn = _places(folds=[(2, 1)])
    assert sum(_counted(conn).values()) == conn.execute(
        "SELECT COUNT(*) FROM entries").fetchone()[0]


def test_a_place_counts_under_its_head_county():
    """Westminister carries 'Greater London', created 1965. Its entries are
    Westminster's and belong to Middlesex."""
    conn = _places(folds=[(2, 1)])
    counties = {r[0] for r in conn.execute(
        f"SELECT DISTINCT {place_county_sql(conn)} FROM locations l"
        f" WHERE {place_canonical_sql(conn)}")}
    assert counties == {"Middlesex", "Yorkshire"}
    assert [r[0] for r in conn.execute(
        f"SELECT l.slug FROM locations l WHERE {place_county_sql(conn)} = ?"
        " ORDER BY l.id", ("Middlesex",))] == ["westminster", "westminister"]


def test_the_fold_group_is_what_a_place_page_asks_for():
    conn = _places(folds=[(2, 1)])
    assert fold_group(conn, 1) == [1, 2]
    assert fold_group(conn, 3) == [3]
    # A folded place still answers for its OWN reading: those 82 pages really
    # do say Westminister, and the page that shows them is not a lie.
    assert fold_group(conn, 2) == [2]


def test_a_folded_place_says_what_it_is_a_reading_of():
    conn = _places(folds=[(2, 1)])
    assert fold_head(conn, "westminister") == {
        "slug": "westminster", "name": "Westminster", "id": 1}
    assert fold_head(conn, "westminster") is None
    assert fold_head(conn, "no-such-place") is None


def test_the_fold_map_is_read_once():
    conn = _places(folds=[(2, 1)])
    assert place_folds(conn) == {2: 1}
    assert place_folds(_places()) == {}


def test_a_county_the_fold_took_away_says_where_it_went():
    """`Greater London`, created 1965, existed on this site only because four
    scanner misreadings of Westminster carried it. Folding them takes its
    page with it, and a URL that resolved yesterday must not simply 404."""
    from etl.canonical import folded_county_moves
    conn = _places(folds=[(2, 1)])
    assert folded_county_moves(conn) == {"Greater London": "Middlesex"}


def test_a_county_with_an_unfolded_place_in_it_has_not_moved():
    conn = _places(folds=[(2, 1)])
    assert "Yorkshire" not in folded_county_moves(conn)
    assert "Middlesex" not in folded_county_moves(conn)


def test_a_corpus_with_no_marks_moves_no_county():
    assert folded_county_moves(_places()) == {}
