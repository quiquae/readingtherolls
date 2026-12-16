"""`etl.enrich --only-unsegmented`: the new rows get their acts, nothing else moves.

On 2026-11-10 the whole pass, run on a clone of the served corpus to give
three new Iowa volumes their act items, gave the 10,831 new rows 15,995 items
and in the same run re-typed 55,911 served entries, renumbered every
`entry_items` row (198,321 ids gone, 214,459 new) and took `word_vocab` from
422,992 words to 378,770, because the served layer was built by older code.
These tests pin the narrow pass: an entry already holding items keeps every
item row (ids included), its type and its count, even where today's code
would type it otherwise; an entry holding none is cut exactly as the whole
pass cuts it; nothing else is written.
"""
import sqlite3

import pytest

from etl import enrich

PARDON = "Pardon to John for the death of Hugh."
THREE_ACTS = ("Grant to William de Kaynesham of the manor of Penbeher."
              " Mandate in pursuance to the sheriff of Somerset."
              " Pardon to Hugh de Strubbi of his trespass.")
LIKE = "The like for the town of Oxford."
ONE_ACT = ("Acknowledgment of the receipt from Llewellin son of Griffith of"
           " 3,000 marks for the Christmas term.")

HELD = [(1, THREE_ACTS, "p1"), (2, PARDON, "p2"), (3, ONE_ACT, "p3")]
NEW = [(4, LIKE, "p3"),            # follows a held entry on its page
       (5, "", "p4"),              # an empty reading: no item
       (6, THREE_ACTS, "p5"),
       (7, LIKE, "p5"),            # follows a new entry on its page
       (8, LIKE, "p6")]            # opens a page: inherits nothing


def _corpus(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " entry_text TEXT, source_file TEXT,"
                 " primary_type TEXT, n_items INTEGER)")
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    conn.executemany("INSERT INTO entries (id, entry_text, source_file)"
                     " VALUES (?, ?, ?)", HELD)
    conn.commit()
    enrich.enrich(conn, quiet=True)
    # the served layer is older than the code: a type today's classifier
    # would not give, which the narrow pass must leave as it stands
    conn.execute("UPDATE entries SET primary_type = 'licence' WHERE id = 3")
    conn.execute("UPDATE entry_items SET item_type = 'licence'"
                 " WHERE entry_id = 3")
    conn.executemany("INSERT INTO entries (id, entry_text, source_file,"
                     " primary_type) VALUES (?, ?, ?, 'other')", NEW)
    conn.commit()
    return conn


def _items(conn, where=""):
    return [tuple(r) for r in conn.execute(
        "SELECT id, entry_id, item_order, item_type, type_source,"
        " char_start, char_end, item_text FROM entry_items " + where +
        " ORDER BY id")]


def _entries(conn):
    return [tuple(r) for r in conn.execute(
        "SELECT id, primary_type, n_items FROM entries ORDER BY id")]


def _snapshot(conn):
    return {
        "items": _items(conn),
        "entries": _entries(conn),
        "vocab": conn.execute(
            "SELECT word, freq, skeleton FROM word_vocab ORDER BY word"
        ).fetchall(),
        "themes": conn.execute(
            "SELECT * FROM entry_themes ORDER BY 1, 2").fetchall(),
        "meta": conn.execute("SELECT * FROM meta ORDER BY key").fetchall(),
    }


def test_the_held_entries_keep_every_item_row_type_and_count():
    conn = _corpus()
    before = _snapshot(conn)
    enrich.enrich(conn, quiet=True, unsegmented_only=True)
    after = _snapshot(conn)
    held = {eid for eid, _, _ in HELD}
    assert [r for r in after["items"] if r[1] in held] == before["items"]
    assert [r for r in after["entries"] if r[0] in held] == \
        [r for r in before["entries"] if r[0] in held]
    # the stale type survives: this pass does not re-type a held entry
    assert dict((r[0], r[1]) for r in after["entries"])[3] == "licence"


def test_nothing_but_the_new_rows_items_is_written():
    conn = _corpus()
    before = _snapshot(conn)
    enrich.enrich(conn, quiet=True, unsegmented_only=True)
    after = _snapshot(conn)
    assert after["vocab"] == before["vocab"]
    assert after["themes"] == before["themes"]
    assert after["meta"] == before["meta"]


def test_the_new_rows_are_cut_and_typed_as_the_whole_pass_cuts_them():
    narrow = _corpus()
    enrich.enrich(narrow, quiet=True, unsegmented_only=True)
    whole = _corpus()
    enrich.build_items(whole, quiet=True)
    # the rows on pages no held entry is on: entry 4 follows a held entry on
    # its page, and the whole pass re-types that entry first (next test)
    new = (5, 6, 7, 8)
    q = f"WHERE entry_id IN ({','.join('?' * len(new))})"

    def cut(conn):
        return [r[1:] for r in conn.execute(
            "SELECT id, entry_id, item_order, item_type, type_source,"
            " char_start, char_end, item_text FROM entry_items " + q +
            " ORDER BY entry_id, item_order", new)]
    assert cut(narrow) == cut(whole)
    assert len(cut(narrow)) == 0 + 3 + 1 + 1    # the empty one: none
    rows = dict((r[0], r[1:]) for r in _entries(narrow))
    assert rows[5] == (None, 0)                  # empty: no type, no items
    assert rows[6] == ("grant", 3)


def test_a_like_after_a_held_entry_inherits_the_type_it_carries():
    conn = _corpus()
    enrich.enrich(conn, quiet=True, unsegmented_only=True)
    types = dict((r[0], r[1]) for r in _entries(conn))
    assert types[4] == "licence"      # the held entry's type, as stored
    assert types[7] == "grant"        # a new entry before it on its page
    assert types[8] != "grant"        # a new page inherits nothing


def test_the_new_items_are_searchable_and_the_index_holds_each_once():
    conn = _corpus()
    enrich.enrich(conn, quiet=True, unsegmented_only=True)
    n_items = conn.execute("SELECT COUNT(*) FROM entry_items").fetchone()[0]
    hits = conn.execute(
        "SELECT rowid FROM items_fts WHERE items_fts MATCH 'oxford'"
        " ORDER BY rowid").fetchall()
    assert len(hits) == 3             # entries 4, 7 and 8, each once
    assert conn.execute(
        "SELECT COUNT(*) FROM items_fts WHERE items_fts MATCH 'kaynesham'"
    ).fetchone()[0] == 2              # the held entry 1 and the new 6
    # the index holds every item once and nothing else: FTS5's own check
    # of an external-content index against the table it indexes
    # (rank 1 asks it to read the table too, SQLite 3.44 and later)
    conn.execute("INSERT INTO items_fts(items_fts, rank)"
                 " VALUES('integrity-check', 1)")
    assert n_items == 5 + 6


def test_a_second_run_writes_nothing():
    conn = _corpus()
    enrich.enrich(conn, quiet=True, unsegmented_only=True)
    once = _snapshot(conn)
    stats = enrich.enrich(conn, quiet=True, unsegmented_only=True)
    assert stats["items"] == 0
    assert _snapshot(conn) == once


def test_the_command_line_takes_the_flag(tmp_path):
    db = tmp_path / "corpus.db"
    conn = _corpus(str(db))
    before = _snapshot(conn)
    conn.close()
    assert enrich.main([str(db), "--quiet", "--only-unsegmented"]) == 0
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    after = _snapshot(conn)
    assert after["vocab"] == before["vocab"]
    assert after["meta"] == before["meta"]
    assert len(after["items"]) == len(before["items"]) + 6


@pytest.mark.parametrize("flag", ["--only-unsegmented"])
def test_the_flag_is_documented(flag):
    assert flag in enrich.__doc__


def test_an_untyped_held_entry_does_not_break_the_chain():
    # the whole pass never resets the "The like" chain on an entry with no
    # type; neither may the narrow one when such an entry is held
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " entry_text TEXT, source_file TEXT,"
                 " primary_type TEXT, n_items INTEGER)")
    conn.executemany("INSERT INTO entries (id, entry_text, source_file)"
                     " VALUES (?, ?, ?)",
                     [(1, PARDON, "p1"), (2, ONE_ACT, "p1")])
    conn.commit()
    enrich.ensure_schema(conn)
    enrich.build_items(conn, quiet=True)
    conn.execute("UPDATE entries SET primary_type = NULL WHERE id = 2")
    conn.execute("INSERT INTO entries (id, entry_text, source_file)"
                 " VALUES (3, ?, 'p1')", (LIKE,))
    conn.commit()
    enrich.build_items(conn, quiet=True, unsegmented_only=True)
    assert conn.execute("SELECT primary_type FROM entries WHERE id = 3"
                        ).fetchone()[0] == "pardon"
