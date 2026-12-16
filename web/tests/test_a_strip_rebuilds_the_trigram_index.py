"""The public strip rebuilds every full-text index of entries.entry_text.

2026-12-15: the served corpus held 8,014 rows whose trigram index stood with a
text they no longer had. The strip (`etl.slim_db --keep-indexes`) rebuilt
entries_fts and items_fts after deleting a source and left entries_trgm as it
found it, so whatever a pass had rewritten without its trigger stayed wrong in
the one index the public build kept unrebuilt."""
import shutil
import sqlite3

from etl import slim_db
from etl.db import connect

WORD = "xylophonewords"


def _holds_its_text(c, table):
    try:
        c.execute(f"INSERT INTO {table}({table}, rank)"
                  " VALUES('integrity-check', 1)")
        return True
    except sqlite3.DatabaseError:
        return False
    finally:
        c.rollback()


def _stale_corpus(db_path, tmp_path):
    p = tmp_path / "stale.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(p)
    # the fixture corpus is all one source: a reading the strip keeps,
    # inserted through the insert trigger as every ingest inserts
    cols = [r[1] for r in c.execute("PRAGMA table_info(entries)")
            if r[1] not in ("id", "slug", "source")]
    rid = c.execute(
        f"INSERT INTO entries (slug, source, {', '.join(cols)})"
        f" SELECT slug || '-kept', 'ia', {', '.join(cols)} FROM entries"
        " ORDER BY id LIMIT 1").lastrowid
    # a rewrite with no trigger, as etl.fragments made 8,009 of them: the
    # served corpus had no UPDATE trigger then, and a fixture built from the
    # schema has one now (entries_au), which would keep the index in step
    c.execute("DROP TRIGGER IF EXISTS entries_au")
    c.execute("UPDATE entries SET entry_text = entry_text || ? WHERE id = ?",
              (f" {WORD}", rid))
    c.commit()
    c.close()
    return p, rid


def test_the_fixture_is_stale_before_the_strip(db_path, tmp_path):
    p, rid = _stale_corpus(db_path, tmp_path)
    c = sqlite3.connect(p)
    assert not _holds_its_text(c, "entries_trgm")
    assert c.execute("SELECT COUNT(*) FROM entries_trgm WHERE entries_trgm"
                     " MATCH ?", (f'"{WORD}"',)).fetchone()[0] == 0


def test_a_strip_leaves_the_trigram_index_holding_its_text(db_path, tmp_path):
    p, rid = _stale_corpus(db_path, tmp_path)
    c = connect(str(p))
    try:
        slim_db.strip_source(c, "ref", quiet=True)
        c.commit()
        assert _holds_its_text(c, "entries_trgm")
        assert _holds_its_text(c, "entries_fts")
        found = {r[0] for r in c.execute(
            "SELECT rowid FROM entries_trgm WHERE entries_trgm MATCH ?",
            (f'"{WORD}"',))}
        assert found == {rid}
    finally:
        c.close()


def test_the_list_names_both_indexes_of_the_text():
    assert {"entries_fts", "entries_trgm"} <= set(slim_db.REBUILT_AFTER_A_STRIP)
