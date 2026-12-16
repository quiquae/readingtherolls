import sqlite3

from etl.fragments import merge_continuation_fragments
from etl.textnorm import text_hash


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " volume_id INTEGER, entry_order INTEGER, leaf INTEGER,"
                 " membrane TEXT, entry_text TEXT, text_hash TEXT,"
                 " n_items INTEGER DEFAULT 1, source TEXT DEFAULT 'ia')")
    conn.execute("CREATE TABLE entry_persons (entry_id INTEGER,"
                 " person_id INTEGER, UNIQUE(entry_id, person_id))")
    return conn


def _add(conn, vol, order, leaf, mem, text):
    return conn.execute(
        "INSERT INTO entries (volume_id, entry_order, leaf, membrane,"
        " entry_text, text_hash) VALUES (?,?,?,?,?,?)",
        (vol, order, leaf, mem, text, text_hash(text))).lastrowid


def text_of(conn, eid):
    r = conn.execute("SELECT entry_text FROM entries WHERE id=?",
                     (eid,)).fetchone()
    return r[0] if r else None


def test_fragment_rejoins_and_links_move():
    conn = _db()
    head = _add(conn, 1, 1, 10, "27", "Grant to the abbot of Meaux of a"
                                      " whole tenth, and")
    frag = _add(conn, 1, 2, 11, "27", "before the feast of Easter next"
                                      " following.")
    conn.execute("INSERT INTO entry_persons VALUES (?, 5)", (head,))
    conn.execute("INSERT INTO entry_persons VALUES (?, 5)", (frag,))
    conn.execute("INSERT INTO entry_persons VALUES (?, 9)", (frag,))
    assert merge_continuation_fragments(conn, quiet=True) == 1
    assert text_of(conn, frag) is None
    assert text_of(conn, head).endswith("Easter next following.")
    who = {r[0] for r in conn.execute(
        "SELECT person_id FROM entry_persons WHERE entry_id=?", (head,))}
    assert who == {5, 9}
    assert conn.execute("SELECT COUNT(*) FROM entry_persons"
                        " WHERE entry_id=?", (frag,)).fetchone()[0] == 0


def test_chain_of_fragments_joins_the_one_head():
    conn = _db()
    head = _add(conn, 1, 1, 10, "3", "Commission to John to survey the")
    _add(conn, 1, 2, 11, "3", "walls and ditches of the marsh, and")
    _add(conn, 1, 3, 12, "3", "to distrain all landholders there.")
    assert merge_continuation_fragments(conn, quiet=True) == 2
    assert text_of(conn, head).endswith("landholders there.")


def test_closed_head_membrane_change_and_volume_boundary_block_the_join():
    conn = _db()
    _add(conn, 1, 1, 10, "3", "Grant to Foo of the manor of Bar.")
    a = _add(conn, 1, 2, 10, "3", "with all its appurtenances forever.")
    _add(conn, 1, 3, 11, "3", "Licence for Baz to crenellate, and")
    b = _add(conn, 1, 4, 11, "4", "other liberties on another membrane.")
    _add(conn, 2, 1, 1, "1", "Pardon to Quux of his outlawry, and")
    c = _add(conn, 3, 1, 2, "1", "a fragment opening some other volume.")
    assert merge_continuation_fragments(conn, quiet=True) == 0
    for eid in (a, b, c):
        assert text_of(conn, eid) is not None


def test_idempotent():
    conn = _db()
    _add(conn, 1, 1, 10, "3", "Commission to John to survey the")
    _add(conn, 1, 2, 11, "3", "walls of the town.")
    assert merge_continuation_fragments(conn, quiet=True) == 1
    assert merge_continuation_fragments(conn, quiet=True) == 0


# --- the full-text indexes ---------------------------------------------------
# 2026-12-15: on the served corpus 8,009 of the 8,014 rows whose trigram index
# was out of step with their text were heads this pass had rejoined. It swapped
# a head's text in entries_fts and never in entries_trgm, so a fuzzy search
# could not find a word of a rejoined tail; and it deleted the fragment from
# entries_fts by hand before the DELETE whose trigger deletes it again, so
# entries_fts failed its own integrity check until the public strip rebuilt it.

def _index_ddl():
    """The two full-text indexes and their triggers, as db/schema_sqlite.sql
    writes them, so a test of this pass is a test of the served shape."""
    from pathlib import Path
    schema = (Path(__file__).resolve().parents[2] / "db"
              / "schema_sqlite.sql").read_text()
    stmts, buf = [], ""
    for line in schema.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            stmts.append(buf.strip())
            buf = ""
    want = ("entries_fts USING", "entries_trgm USING", "TRIGGER IF NOT EXISTS"
            " entries_ai ", "TRIGGER IF NOT EXISTS entries_ad ")
    picked = [s for s in stmts if any(w in s for w in want)]
    assert len(picked) == 4, picked
    return picked


def _db_with_indexes(triggers=True):
    conn = _db()
    for s in _index_ddl():
        if triggers or "TRIGGER" not in s:
            conn.execute(s)
    return conn


def _index_holds_the_text(conn, table):
    """FTS5's own check of an external-content index against its content
    table: rank 1 compares every token, rank 0 only the index's own shape."""
    try:
        conn.execute(f"INSERT INTO {table}({table}, rank)"
                     " VALUES('integrity-check', 1)")
        return True
    except sqlite3.DatabaseError:
        return False


def _found(conn, table, query):
    return {r[0] for r in conn.execute(
        f"SELECT rowid FROM {table} WHERE {table} MATCH ?", (query,))}


def test_a_rejoined_head_is_in_step_in_both_indexes():
    conn = _db_with_indexes()
    head = _add(conn, 1, 1, 10, "27", "Grant to the abbot of Meaux of a"
                                      " whole tenth, and")
    frag = _add(conn, 1, 2, 11, "27", "before the feast of Easter next"
                                      " following.")
    other = _add(conn, 1, 3, 12, "27", "Pardon to John Smith.")
    assert merge_continuation_fragments(conn, quiet=True) == 1
    assert _index_holds_the_text(conn, "entries_fts")
    assert _index_holds_the_text(conn, "entries_trgm")
    assert _found(conn, "entries_trgm", '"Easter"') == {head}
    assert _found(conn, "entries_fts", "easter") == {head}
    assert _found(conn, "entries_trgm", '"Smith"') == {other}
    assert frag not in _found(conn, "entries_trgm", '"feast"')


def test_a_chain_rejoined_stays_in_step_in_both_indexes():
    conn = _db_with_indexes()
    head = _add(conn, 1, 1, 10, "3", "Commission to John to survey the")
    _add(conn, 1, 2, 11, "3", "walls and ditches of the marsh, and")
    _add(conn, 1, 3, 12, "3", "to distrain all landholders there.")
    assert merge_continuation_fragments(conn, quiet=True) == 2
    assert _index_holds_the_text(conn, "entries_fts")
    assert _index_holds_the_text(conn, "entries_trgm")
    assert _found(conn, "entries_trgm", '"ditches"') == {head}
    assert _found(conn, "entries_trgm", '"landholders"') == {head}


def test_a_corpus_without_the_delete_trigger_still_loses_the_fragment():
    """A build stage with the triggers dropped: the fragment's tokens must go
    from both indexes by hand, as nothing else removes them."""
    conn = _db_with_indexes(triggers=False)
    for i, t in enumerate(["Grant to the abbot of Meaux of a whole tenth, and",
                           "before the feast of Easter next following."]):
        rid = _add(conn, 1, i + 1, 10 + i, "27", t)
        for ix in ("entries_fts", "entries_trgm"):
            conn.execute(f"INSERT INTO {ix}(rowid, entry_text) VALUES (?, ?)",
                         (rid, t))
    assert merge_continuation_fragments(conn, quiet=True) == 1
    assert _index_holds_the_text(conn, "entries_fts")
    assert _index_holds_the_text(conn, "entries_trgm")


def test_a_delete_trigger_for_one_index_leaves_the_other_to_the_pass():
    """A trigger named entries_ad that keeps only entries_fts: the fragment
    must still leave entries_trgm, by hand (the review's case)."""
    conn = _db_with_indexes(triggers=False)
    for s in _index_ddl():
        if "entries_ai" in s:
            conn.execute(s)
    conn.execute("CREATE TRIGGER entries_ad AFTER DELETE ON entries BEGIN"
                 " INSERT INTO entries_fts(entries_fts, rowid, entry_text)"
                 " VALUES('delete', old.id, old.entry_text); END")
    _add(conn, 1, 1, 10, "27", "Grant to the abbot of Meaux of a whole tenth, and")
    _add(conn, 1, 2, 11, "27", "before the feast of Easter next following.")
    assert merge_continuation_fragments(conn, quiet=True) == 1
    assert _index_holds_the_text(conn, "entries_fts")
    assert _index_holds_the_text(conn, "entries_trgm")


def test_only_a_delete_trigger_takes_the_fragment_out():
    """An update trigger that names the trigram index's 'delete' is no
    delete trigger: the fragment must still leave entries_trgm by hand."""
    conn = _db_with_indexes(triggers=False)
    for s in _index_ddl():
        if "entries_ai" in s:
            conn.execute(s)
    conn.execute("CREATE TRIGGER entries_ad AFTER DELETE ON entries BEGIN"
                 " INSERT INTO entries_fts(entries_fts, rowid, entry_text)"
                 " VALUES('delete', old.id, old.entry_text); END")
    conn.execute("CREATE TRIGGER entries_membrane AFTER UPDATE OF membrane"
                 " ON entries BEGIN"
                 " INSERT INTO entries_trgm(entries_trgm, rowid, entry_text)"
                 " VALUES('delete', old.id, old.entry_text);"
                 " INSERT INTO entries_trgm(rowid, entry_text)"
                 " VALUES (new.id, new.entry_text); END")
    _add(conn, 1, 1, 10, "27", "Grant to the abbot of Meaux of a whole tenth, and")
    _add(conn, 1, 2, 11, "27", "before the feast of Easter next following.")
    assert merge_continuation_fragments(conn, quiet=True) == 1
    assert _index_holds_the_text(conn, "entries_trgm")


def test_a_before_delete_trigger_takes_the_fragment_out_once():
    conn = _db_with_indexes(triggers=False)
    for s in _index_ddl():
        if "entries_ai" in s:
            conn.execute(s)
    conn.execute("CREATE TRIGGER entries_bd BEFORE DELETE ON entries BEGIN"
                 " INSERT INTO entries_fts(entries_fts, rowid, entry_text)"
                 " VALUES('delete', old.id, old.entry_text);"
                 " INSERT INTO entries_trgm(entries_trgm, rowid, entry_text)"
                 " VALUES('delete', old.id, old.entry_text); END")
    _add(conn, 1, 1, 10, "27", "Grant to the abbot of Meaux of a whole tenth, and")
    _add(conn, 1, 2, 11, "27", "before the feast of Easter next following.")
    assert merge_continuation_fragments(conn, quiet=True) == 1
    assert _index_holds_the_text(conn, "entries_fts")
    assert _index_holds_the_text(conn, "entries_trgm")
