"""Deploy-DB slimmer: clears the trigram index, keeps it queryable, shrinks file."""
import os
import sqlite3

from etl import slim_db


def _make_db(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE entries(id INTEGER PRIMARY KEY, entry_text TEXT NOT NULL);
        CREATE VIRTUAL TABLE entries_fts USING fts5(
            entry_text, content='entries', content_rowid='id',
            tokenize='porter unicode61');
        CREATE VIRTUAL TABLE entries_trgm USING fts5(
            entry_text, content='entries', content_rowid='id', tokenize='trigram');
        CREATE TRIGGER entries_ai AFTER INSERT ON entries BEGIN
          INSERT INTO entries_fts(rowid, entry_text) VALUES (new.id, new.entry_text);
          INSERT INTO entries_trgm(rowid, entry_text) VALUES (new.id, new.entry_text);
        END;
    """)
    # enough rows that the trigram index has real content to clear
    for i in range(1, 401):
        conn.execute("INSERT INTO entries(id, entry_text) VALUES (?, ?)",
                     (i, f"Pardon to Robert de Sackville of Kyngeston, entry number {i}."))
    conn.commit()
    conn.close()


def test_slim_clears_trigram_keeps_fts(tmp_path):
    src = str(tmp_path / "full.db")
    out = str(tmp_path / "slim.db")
    _make_db(src)

    res = slim_db.slim(src, out, quiet=True)

    # source untouched; output exists and is no larger
    assert os.path.exists(src) and os.path.exists(out)
    assert res["after_mb"] <= res["before_mb"]
    assert res["trimmed"] == ["entries_trgm"]

    conn = sqlite3.connect(out)
    # stemmed FTS still returns hits (primary search path intact)
    assert conn.execute(
        "SELECT COUNT(*) FROM entries_fts WHERE entries_fts MATCH 'pardon'"
    ).fetchone()[0] > 0
    # trigram table still QUERYABLE but now empty (graceful fuzzy degradation)
    assert conn.execute(
        "SELECT COUNT(*) FROM entries_trgm WHERE entries_trgm MATCH 'kyng'"
    ).fetchone()[0] == 0
    # core content preserved
    assert conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 400
    conn.close()


def test_refuses_to_overwrite_source(tmp_path):
    src = str(tmp_path / "full.db")
    _make_db(src)
    try:
        slim_db.slim(src, src, quiet=True)
        assert False, "should refuse same src/out"
    except SystemExit:
        pass
