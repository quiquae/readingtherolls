"""Popularity-adjusted association: lift over corpus rate, not raw count."""
import sqlite3
from web.analytics import associated_people


def _db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, location_id INT);"
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT,"
        " canonical_name TEXT, entry_count INT);"
        "CREATE TABLE entry_persons (entry_id INT, person_id INT);")
    # place 1 has 10 entries; corpus has 100
    for i in range(1, 101):
        c.execute("INSERT INTO entries VALUES (?, ?)", (i, 1 if i <= 10 else 2))
    # UBIQUITOUS person: 50 entries corpus-wide, 5 here (lift = .5/.5 = 1)
    c.execute("INSERT INTO persons VALUES (1, 'ubiq', 'Ubiquitous Clerk', 50)")
    for i in range(1, 6):
        c.execute("INSERT INTO entry_persons VALUES (?, 1)", (i,))
    for i in range(11, 56):
        c.execute("INSERT INTO entry_persons VALUES (?, 1)", (i,))
    # LOCAL person: 4 entries corpus-wide, ALL 4 here (lift = .4/.04 = 10)
    c.execute("INSERT INTO persons VALUES (2, 'local', 'Local Man', 4)")
    for i in range(1, 5):
        c.execute("INSERT INTO entry_persons VALUES (?, 2)", (i,))
    # RARE person below min_count: 2 here
    c.execute("INSERT INTO persons VALUES (3, 'rare', 'Rare Name', 2)")
    for i in range(1, 3):
        c.execute("INSERT INTO entry_persons VALUES (?, 3)", (i,))
    return c


def test_local_beats_ubiquitous():
    out = associated_people(_db(), "e.location_id = ?", (1,),
                            scope_n=10, corpus_n=100)
    assert out[0]["slug"] == "local"          # 10x lift beats 1x despite fewer
    assert out[0]["lift"] > out[-1]["lift"] or len(out) == 1


def test_min_count_gate_and_exclusion():
    out = associated_people(_db(), "e.location_id = ?", (1,),
                            scope_n=10, corpus_n=100)
    assert all(a["slug"] != "rare" for a in out)      # below min_count
    out2 = associated_people(_db(), "e.location_id = ?", (1,),
                             scope_n=10, corpus_n=100, exclude_person=2)
    assert all(a["slug"] != "local" for a in out2)


def test_empty_scope_is_safe():
    assert associated_people(_db(), "e.location_id = ?", (1,),
                             scope_n=0, corpus_n=100) == []
