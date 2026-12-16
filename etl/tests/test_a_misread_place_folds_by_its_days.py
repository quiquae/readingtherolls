"""A misread place folds into the place the king was at on its days.

"Westuinster" is neither at Westminster's dot nor its letters, so the first
two finders of etl.placefold miss it. A writ is dated where the king was, so
a reading no gazetteer placed folds into a near name that issued on most of
its dated days, and only where the editors' index does not set the two in
different counties. Shenley is not Henley; Norhampt' is not Norham.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import verify
from etl.placefold import fold_verdicts, write_marks

DAYS = [f"1290-03-{d:02d}" for d in range(1, 29)]


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT NOT NULL, county TEXT, latitude REAL,"
        " longitude REAL, entry_count INTEGER DEFAULT 0, county_source TEXT);"
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY, headword TEXT,"
        " entry_type TEXT, county TEXT, see TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INTEGER,"
        " entry_date TEXT, date_confidence TEXT DEFAULT 'exact',"
        " is_canonical INTEGER DEFAULT 1);")
    places = [  # slug, name, county, lat, lon
        ("westminster", "Westminster", "Middlesex", 51.50098, -0.126143),
        ("westuinster", "Westuinster", None, None, None),
        ("henley", "Henley", "Oxford", 51.54, -0.90),
        ("shenley", "Shenley", None, None, None),
        ("norham", "Norham", "Northumberland", 55.72, -2.16),
        ("norhampt", "Norhampt'", None, None, None),
        ("wodestoke", "Wodestoke", "Oxford", 51.85, -1.35),
        ("woodestok", "Woodestok", "Oxford", 51.86, -1.36),
        ("wodestok", "Wodestok", None, None, None),
        ("grantham", "Grantham", "Lincoln", 52.91, -0.64),
        ("graham", "Graham", None, None, None),
        ("york", "York", "Yorkshire", 53.96, -1.08),
        ("yorke", "Yorke", "Yorkshire", 53.96, -1.08),
        ("granthem", "Granthem", None, None, None),
        ("westmynster", "Westmynster", "Middlesex", 51.49, -0.14),  # placed apart
        ("westminstr", "Westminstr", None, None, None),
    ]
    c.executemany("INSERT INTO locations (slug, canonical_name, county, latitude,"
                  " longitude) VALUES (?,?,?,?,?)", places)
    ids = {r["slug"]: r["id"] for r in c.execute("SELECT id, slug FROM locations")}
    issued = {
        "westminster": DAYS[0:8], "westuinster": DAYS[0:5],   # 5 of 5 days
        "henley": DAYS[8:10], "shenley": DAYS[8:10],          # days agree, index does not
        "norham": DAYS[10:12], "norhampt": DAYS[10:14],       # 2 of 4: half is not most
        "wodestoke": DAYS[14:16], "woodestok": DAYS[14:16],   # two heads alike
        "wodestok": DAYS[14:16],
        "grantham": DAYS[16:19], "graham": DAYS[20:22],       # no shared day
        "granthem": DAYS[16:19] + DAYS[26:28],                # 3 of 5: most
        "york": DAYS[22:26],
        "westmynster": DAYS[5:8],                             # placed, on Westminster's days
    }
    c.executemany("INSERT INTO entries (location_id, entry_date) VALUES (?,?)",
                  [(ids[s], d) for s, ds in issued.items() for d in ds])
    # read on Westminster's days, but every date of it uncertain (decision 3)
    c.executemany("INSERT INTO entries (location_id, entry_date, date_confidence)"
                  " VALUES (?,?,'uncertain')", [(ids["westminstr"], d) for d in DAYS[0:3]])
    c.execute("UPDATE locations SET entry_count = (SELECT COUNT(*) FROM entries"
              " WHERE location_id = locations.id)")
    c.executemany("INSERT INTO printed_index (headword, entry_type, county)"
                  " VALUES (?,'place',?)",
                  [("Westminster", "Middlesex")] * 12 + [("Shenley", "Hertford")] * 6
                  + [("Henley", "Oxford")] * 6 + [("Norham", "Northumberland")] * 4
                  + [("York", "Yorkshire")] * 9 + [("Grantham", "Lincoln")] * 3)
    c.commit()
    return c


def near(conn, **kw):
    folds, refused = fold_verdicts(conn, named=[], **kw)
    return ({f["variant_slug"]: f["head_slug"] for f in folds if f["rule"] == "near"},
            {r["variant_slug"]: r["why"] for r in refused if r["rule"] == "near"})


def test_a_misreading_on_the_heads_days_folds(conn):
    assert near(conn)[0] == {"westuinster": "westminster", "granthem": "grantham"}


def test_the_index_keeps_two_places_apart(conn):
    assert near(conn)[1]["shenley"] == "the editors' index says different-place"


def test_half_its_days_is_not_most_and_three_of_five_is(conn):
    folds, why = near(conn)
    assert why["norhampt"] == "the head issued on 2 of its 4 dated days, not most"
    assert folds["granthem"] == "grantham"


def test_an_uncertain_date_is_no_day(conn):
    folds, why = near(conn)
    assert "westminstr" not in folds and "westminstr" not in why


def test_a_placed_record_is_not_a_reading(conn):
    folds, refused = near(conn)
    # Westmynster stands apart from Westminster's dot, on all its days
    assert "westmynster" not in folds and "westmynster" not in refused


def test_a_veto_refuses_it(conn):
    assert "westuinster" not in near(conn, vetoed={("westuinster", "westminster")})[0]


def test_the_mark_gives_its_days(conn):
    folds, _ = fold_verdicts(conn, named=[])
    write_marks(conn, folds)
    basis = conn.execute("SELECT li.basis FROM location_identity li JOIN locations v"
                         " ON v.id = li.location_id WHERE v.slug = 'westuinster'"
                         ).fetchone()[0]
    assert "the head issued on 5 of its 5 dated days" in basis


@pytest.fixture()
def gate(conn, monkeypatch):
    from etl import placefold
    monkeypatch.setattr(placefold, "named_decisions", lambda path=None: [])
    write_marks(conn, fold_verdicts(conn, named=[])[0])

    def ask():
        ck = verify.Checks()
        verify.check_a_folded_place_still_points_at_a_place(conn, ck)
        return ck.results[-1][0]
    return ask


def test_the_gate_holds_a_fold_the_rules_still_make(gate):
    assert gate() == verify.PASS


def test_the_gate_fails_it_when_its_days_move(conn, gate):
    wid = conn.execute("SELECT id FROM locations WHERE slug='westuinster'").fetchone()[0]
    conn.executemany("INSERT INTO entries (location_id, entry_date) VALUES (?,?)",
                     [(wid, d) for d in DAYS[22:28]])   # now mostly York's days
    assert gate() == verify.FAIL


def test_the_gate_fails_it_on_a_tie_or_a_head_unplaced(conn, gate):
    conn.execute("INSERT INTO locations (slug, canonical_name, county, latitude, longitude)"
                 " VALUES ('westuynster', 'Westuynster', 'Kent', 51.2, 0.5)")
    tid = conn.execute("SELECT id FROM locations WHERE slug='westuynster'").fetchone()[0]
    conn.executemany("INSERT INTO entries (location_id, entry_date) VALUES (?,?)",
                     [(tid, d) for d in DAYS[0:5]])
    assert gate() == verify.FAIL
    conn.execute("DELETE FROM entries WHERE location_id = ?", (tid,))
    assert gate() == verify.PASS
    conn.execute("UPDATE locations SET county = NULL, latitude = NULL, longitude = NULL"
                 " WHERE slug = 'westminster'")
    assert gate() == verify.FAIL
