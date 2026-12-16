import sqlite3

from etl.refile import MIN_DATED_FOR_VOLUME, monarch_for, refile, reigns

# Two reigns that overlap by three weeks, as the served table's did until
# 2026-10-02 (Richard II from `1377-06-01`, for 22 June). The table now states
# the true days (`etl/tests/test_the_day_a_reign_began.py`), but `monarch_for`
# must still settle an overlap, because two reigns share the day the crown
# passed wherever the new one was dated from the death itself.
REIGNS = [(1, "edw3", "1327-01-25", "1377-06-21"),
          (2, "ric2", "1377-06-01", "1399-12-31")]


def _db(entries, volumes=((1, 1), (2, 1))):
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT,"
        " reign_start TEXT, reign_end TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER,"
        " volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " monarch_id INTEGER, entry_date TEXT, date_confidence TEXT);")
    conn.executemany("INSERT INTO monarchs VALUES (?,?,?,?)", REIGNS)
    conn.executemany("INSERT INTO volumes (id, monarch_id, volume_code)"
                     " VALUES (?,?,'v')", volumes)
    conn.executemany("INSERT INTO entries (id, volume_id, monarch_id,"
                     " entry_date, date_confidence) VALUES (?,?,?,?,?)", entries)
    return conn


def test_the_later_accession_wins_an_overlap():
    rs = [{"id": i, "code": c, "start": s, "end": e} for i, c, s, e in REIGNS]
    assert monarch_for(rs, "1377-06-30") == 2     # Richard II, not his grandfather
    assert monarch_for(rs, "1377-05-30") == 1
    assert monarch_for(rs, "1001-01-01") is None
    assert monarch_for(rs, None) is None


def test_an_entry_is_filed_under_the_king_who_was_reigning():
    conn = _db([(1, 1, 1, "1380-04-01", "exact"),      # Richard II, filed as Edward III
                (2, 1, 1, "1350-04-01", "exact")])
    refile(conn, apply=True, quiet=True)
    assert [r[0] for r in conn.execute(
        "SELECT monarch_id FROM entries ORDER BY id")] == [2, 1]


def test_a_volume_follows_the_majority_of_its_entries():
    n = MIN_DATED_FOR_VOLUME
    entries = [(i, 1, 1, "1380-04-01", "exact") for i in range(1, n + 1)]
    entries.append((n + 1, 1, 1, "1350-04-01", "exact"))
    conn = _db(entries, volumes=((1, 1),))
    refile(conn, apply=True, quiet=True)
    assert conn.execute("SELECT monarch_id FROM volumes").fetchone()[0] == 2


def test_too_few_dated_entries_to_rule_on_a_volume():
    conn = _db([(1, 1, 1, "1380-04-01", "exact")], volumes=((1, 1),))
    refile(conn, apply=True, quiet=True)
    assert conn.execute("SELECT monarch_id FROM volumes").fetchone()[0] == 1


def test_a_date_no_reign_contains_is_marked_uncertain_not_repaired():
    conn = _db([(1, 1, 1, "1001-07-02", "inferred")])
    refile(conn, apply=True, quiet=True)
    row = conn.execute("SELECT entry_date, date_confidence, monarch_id"
                       " FROM entries").fetchone()
    assert row[0] == "1001-07-02"        # still visible, never invented
    assert row[1] == "uncertain"
    assert row[2] == 1                   # attribution unchanged: nothing to say


def test_running_it_twice_changes_nothing_the_second_time():
    conn = _db([(1, 1, 1, "1380-04-01", "exact"), (2, 1, 1, "1001-07-02", "exact")])
    refile(conn, apply=True, quiet=True)
    again = refile(conn, apply=True, quiet=True)
    assert again["n_entries"] == 0 and again["unreigned"] == []


def test_undated_entries_keep_their_volume_s_king():
    conn = _db([(1, 1, 1, None, None)])
    refile(conn, apply=True, quiet=True)
    assert conn.execute("SELECT monarch_id FROM entries").fetchone()[0] == 1


def test_reigns_are_read_in_accession_order():
    conn = _db([])
    assert [m["code"] for m in reigns(conn)] == ["edw3", "ric2"]
