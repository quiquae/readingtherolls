import sqlite3

from etl.likelinks import link_like_entries


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " volume_id INTEGER, entry_order INTEGER, entry_text TEXT)")
    return conn


def _add(conn, vol, order, text):
    return conn.execute(
        "INSERT INTO entries (volume_id, entry_order, entry_text)"
        " VALUES (?,?,?)", (vol, order, text)).lastrowid


def base_of(conn, eid):
    return conn.execute("SELECT like_of_entry_id FROM entries WHERE id=?",
                        (eid,)).fetchone()[0]


def test_run_of_likes_all_resolve_to_the_one_base():
    conn = _db()
    base = _add(conn, 1, 1, "Appointment of John de Foo as searcher in the"
                            " port of London.")
    a = _add(conn, 1, 2, "The like of Thomas de Bar for the city of York.")
    b = _add(conn, 1, 3, "The like of William Byck for Nottingham.")
    after = _add(conn, 1, 4, "Grant to Adam of a market at Ely.")
    c = _add(conn, 1, 5, "The like to Roger, for Lincoln.")
    assert link_like_entries(conn, quiet=True) == 3
    assert base_of(conn, a) == base and base_of(conn, b) == base
    assert base_of(conn, c) == after          # new base resets the run
    assert base_of(conn, base) is None and base_of(conn, after) is None


def test_volume_boundary_and_leading_like_have_no_base():
    conn = _db()
    _add(conn, 1, 1, "Grant to Foo.")
    orphan = _add(conn, 2, 1, "The like of Bar.")   # first in its volume
    assert link_like_entries(conn, quiet=True) == 0
    assert base_of(conn, orphan) is None


def test_idempotent_and_self_cleaning():
    conn = _db()
    base = _add(conn, 1, 1, "Grant to Foo.")
    a = _add(conn, 1, 2, "The like of Bar.")
    link_like_entries(conn, quiet=True)
    conn.execute("UPDATE entries SET entry_text='Grant to Bar.' WHERE id=?",
                 (a,))
    assert link_like_entries(conn, quiet=True) == 0
    assert base_of(conn, a) is None           # no longer a like → link cleared
    assert base_of(conn, base) is None


class TestWiderAnaphora:
    def test_every_shape_that_cannot_be_read_alone_is_linked(self):
        conn = _db()
        base = _add(conn, 1, 1, "Grant to John de Foo of a market at Ely.")
        for i, txt in enumerate((
                "The like of Thomas de Bar.",
                "The same to William de Say.",
                "Licence to the same to crenellate.",
                "Mandate to the same for the like.",
                "In like manner to Roger.",
        ), start=2):
            _add(conn, 1, i, txt)
        assert link_like_entries(conn, quiet=True) == 5
        assert {r[0] for r in conn.execute(
            "SELECT like_of_entry_id FROM entries WHERE id != ?", (base,))} == {base}

    def test_an_ordinary_entry_still_stands_alone(self):
        conn = _db()
        _add(conn, 1, 1, "Grant to John of a market.")
        _add(conn, 1, 2, "The king to his sheriff of Kent.")
        assert link_like_entries(conn, quiet=True) == 0
