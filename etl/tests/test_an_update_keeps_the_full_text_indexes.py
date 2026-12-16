"""An UPDATE of an entry's text moves both full-text indexes with it
(db/schema_sqlite.sql's `entries_au`, 2026-12-15), and the passes that swapped
the indexes by hand swap only an index no trigger keeps, so a corpus with the
trigger and one without both stay in step (until then the trigram index held
8,014 served rows with a text they no longer had)."""
import re
import sqlite3
from pathlib import Path

import pytest

from etl import db as etl_db
from etl import verify
from etl.fragments import merge_continuation_fragments
from etl.textnorm import text_hash
from scripts import reocr_fold

ROOT = Path(__file__).resolve().parents[2]
BOTH = set(etl_db.FULL_TEXT_INDEXES)


def _corpus(update_trigger=True, extra_cols=""):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
              " entry_text TEXT, text_hash TEXT, volume_id INTEGER,"
              " entry_order INTEGER, leaf INTEGER, membrane TEXT,"
              " source TEXT DEFAULT 'ia', year INTEGER" + extra_cols + ")")
    names = ["entries_fts", "entries_trgm", "entries_ai", "entries_ad"]
    if update_trigger:
        names.append("entries_au")
    for n in names:
        c.execute(etl_db.schema_statement(n))
    return c


def _holds(c, table):
    """FTS5's rank-1 check of an external-content index against `entries`
    (every token, every row's size, the totals). It writes nothing; its
    implicit transaction is rolled back so a caller's BEGIN can follow."""
    try:
        c.execute(f"INSERT INTO {table}({table}, rank)"
                  " VALUES('integrity-check', 1)")
        return True
    except sqlite3.DatabaseError:
        return False
    finally:
        c.rollback()


def _found(c, table, query):
    return {r[0] for r in c.execute(
        f"SELECT rowid FROM {table} WHERE {table} MATCH ?", (query,))}


def _data_rows(c):
    return [tuple(r) for t in etl_db.FULL_TEXT_INDEXES for r in
            c.execute(f"SELECT id, block FROM {t}_data ORDER BY id")]


def test_the_schema_keeps_both_indexes_on_every_event():
    c = _corpus()
    for event in ("insert", "delete", "update"):
        assert etl_db.full_text_kept(c, event) == BOTH, event
    assert etl_db.full_text_kept(_corpus(False), "update") == set()


def test_a_rewritten_text_is_found_by_its_new_words_and_not_its_old():
    c = _corpus()
    c.execute("INSERT INTO entries (id, entry_text) VALUES"
              " (1, 'Grant to the abbot of Meaux')")
    c.execute("UPDATE entries SET entry_text = 'Pardon to John Smith of"
              " Kyngeston' WHERE id = 1")
    c.commit()
    assert _found(c, "entries_fts", "Kyngeston") == {1}
    assert _found(c, "entries_trgm", "ngest") == {1}
    assert _found(c, "entries_fts", "Meaux") == set()
    assert _found(c, "entries_trgm", "eaux") == set()
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


def test_without_the_trigger_the_same_rewrite_leaves_both_stale():
    """The fault the trigger closes, as every corpus stood until 2026-12-15."""
    c = _corpus(update_trigger=False)
    c.execute("INSERT INTO entries (id, entry_text) VALUES"
              " (1, 'Grant to the abbot of Meaux')")
    c.execute("UPDATE entries SET entry_text = 'Pardon to John Smith' WHERE id = 1")
    c.commit()
    assert not _holds(c, "entries_fts") and not _holds(c, "entries_trgm")


@pytest.mark.parametrize("key", ["id", "rowid", "oid", "_rowid_"])
def test_an_id_moved_by_any_of_its_names_moves_the_indexes(key):
    """`UPDATE OF id` would not see `SET rowid`: the trigger asks values."""
    c = _corpus()
    c.execute("INSERT INTO entries (id, entry_text) VALUES (1, 'Grant to Meaux')")
    c.execute(f"UPDATE entries SET {key} = 7 WHERE id = 1")
    c.commit()
    assert _found(c, "entries_fts", "Meaux") == {7}
    assert _found(c, "entries_trgm", "eaux") == {7}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


def test_an_update_of_another_column_leaves_the_indexes_untouched():
    """A date write moves no index: the trigger fires only on a text or an id
    that changed (its WHEN), so the indexes' own data does not move."""
    c = _corpus()
    c.execute("INSERT INTO entries (id, entry_text, year) VALUES"
              " (1, 'Grant to Meaux', 1300)")
    c.commit()
    before = _data_rows(c)
    c.execute("UPDATE entries SET year = 1301, entry_text = entry_text"
              " WHERE id = 1")
    c.commit()
    assert _data_rows(c) == before
    c.execute("UPDATE entries SET entry_text = 'Grant to Meaux.' WHERE id = 1")
    c.commit()
    assert _data_rows(c) != before


def test_a_null_text_written_and_rewritten_stays_in_step():
    c = _corpus()
    c.execute("INSERT INTO entries (id, entry_text) VALUES (1, NULL)")
    c.execute("UPDATE entries SET entry_text = 'Grant to Meaux' WHERE id = 1")
    c.execute("UPDATE entries SET entry_text = NULL WHERE id = 1")
    c.commit()
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


def _fragment_corpus(update_trigger):
    c = _corpus(update_trigger)
    rows = [(1, "Grant to the abbot of Meaux of the manor of", 1, 0, 10),
            (2, "kyngeston in fee simple.", 1, 1, 10),
            (3, "Pardon to John Smith.", 1, 2, 11)]
    for rid, text, vol, order, leaf in rows:
        c.execute("INSERT INTO entries (id, slug, entry_text, volume_id,"
                  " entry_order, leaf) VALUES (?, ?, ?, ?, ?, ?)",
                  (rid, f"e{rid}", text, vol, order, leaf))
    c.commit()
    return c


@pytest.mark.parametrize("update_trigger", [True, False])
def test_a_rejoined_head_is_in_step_with_the_trigger_and_without(update_trigger):
    c = _fragment_corpus(update_trigger)
    assert merge_continuation_fragments(c, quiet=True) == 1
    assert _found(c, "entries_fts", "kyngeston") == {1}
    assert _found(c, "entries_trgm", "ngesto") == {1}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


@pytest.mark.parametrize("update_trigger", [True, False])
def test_a_fold_and_its_revert_are_in_step_with_the_trigger_and_without(
        update_trigger):
    c = _corpus(update_trigger)
    old, new = "the kyng grants the mnaor", "the king grants the manor"
    c.execute("INSERT INTO entries (id, slug, entry_text, text_hash)"
              " VALUES (1, 'e1', ?, ?)", (old, text_hash(old)))
    c.commit()
    row = {"entry_id": 1, "slug": "e1", "volume_code": "v1",
           "original_text": old, "original_sha256": reocr_fold.sha256_of(old),
           "new_text": new, "status": "proposed"}
    assert [r["entry_id"] for r in reocr_fold.apply_fold(c, [row])["applied"]] == [1]
    assert _found(c, "entries_fts", "manor") == {1}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")
    assert [r["entry_id"] for r in reocr_fold.revert_fold(c, [row])["reverted"]] == [1]
    assert _found(c, "entries_fts", "mnaor") == {1}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


def test_every_swap_by_hand_asks_the_triggers_first():
    """A pass that writes an FTS5 'delete' into entries_fts or entries_trgm
    by hand must ask which indexes a trigger already keeps, or with the
    trigger it deletes every token twice. Pinned by file: a new pass that
    swaps by hand is read here before it lands."""
    offenders, seen = [], 0
    for path in sorted([*ROOT.glob("etl/**/*.py"), *ROOT.glob("scripts/**/*.py")]):
        if "/tests/" in str(path):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"VALUES\s*\(\s*'delete'", text, re.I):
            continue
        if not any(t in text for t in ("entries_fts", "entries_trgm",
                                       "FULL_TEXT_INDEXES", "INDEXES")):
            continue
        seen += 1
        if "full_text_kept" not in text and "_fts_over" not in text:
            offenders.append(str(path.relative_to(ROOT)))
    assert seen >= 3, seen
    assert offenders == [], offenders


def test_the_migration_adds_the_schemas_trigger_once():
    c = _corpus(update_trigger=False)
    assert etl_db.ensure_full_text_update_trigger(c) == "added"
    assert etl_db.ensure_full_text_update_trigger(c) == "already"
    assert etl_db.full_text_kept(c, "update") == BOTH
    sql = c.execute("SELECT sql FROM sqlite_master WHERE name = 'entries_au'"
                    ).fetchone()[0]
    assert etl_db._flat(sql) == etl_db._flat(etl_db.schema_statement("entries_au"))


def test_the_migration_refuses_a_trigger_of_that_name_with_other_sql():
    c = _corpus(update_trigger=False)
    c.execute("CREATE TRIGGER entries_au AFTER UPDATE ON entries BEGIN"
              " SELECT 1; END")
    with pytest.raises(ValueError):
        etl_db.ensure_full_text_update_trigger(c)


def test_the_command_refuses_an_index_out_of_step_and_writes_nothing(tmp_path):
    from etl import migrate_multisource
    p = tmp_path / "c.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_text TEXT)")
    for n in ("entries_fts", "entries_trgm", "entries_ai", "entries_ad"):
        c.execute(etl_db.schema_statement(n))
    c.execute("INSERT INTO entries (id, entry_text) VALUES (1, 'Grant to Meaux')")
    c.execute("UPDATE entries SET entry_text = 'Grant to Meaux and Hull' WHERE id = 1")
    c.commit()
    c.close()
    assert migrate_multisource.main([str(p), "--update-trigger"]) == 1
    c = sqlite3.connect(p)
    assert etl_db.full_text_kept(c, "update") == set()
    c.execute("INSERT INTO entries_trgm(entries_trgm) VALUES('rebuild')")
    c.execute("INSERT INTO entries_fts(entries_fts) VALUES('rebuild')")
    c.commit()
    c.close()
    assert migrate_multisource.main([str(p), "--update-trigger"]) == 0
    c = sqlite3.connect(p)
    assert etl_db.full_text_kept(c, "update") == BOTH


def test_the_command_names_its_corpus():
    from etl import migrate_multisource
    with pytest.raises(SystemExit) as e:
        migrate_multisource.main(["--update-trigger"])
    assert e.value.code == 2


def _gate(c):
    ck = verify.Checks()
    verify.check_an_update_moves_the_full_text_indexes(c, ck)
    return ck.results


def test_the_gate_warns_without_the_trigger_and_passes_with_it():
    (status, _name, detail), = _gate(_corpus(update_trigger=False))
    assert status == verify.WARN and "--update-trigger" in detail
    (status, _name, _detail), = _gate(_corpus())
    assert status == verify.PASS


def test_an_update_trigger_that_only_deletes_keeps_nothing():
    """An index counts as kept on update only where the trigger both deletes
    the old text and indexes the new; a half trigger leaves the swap by hand
    with the pass (its delete then runs twice, which the integrity check
    would name, but no index is skipped on its word)."""
    c = _corpus(update_trigger=False)
    c.execute("CREATE TRIGGER half AFTER UPDATE ON entries BEGIN"
              " INSERT INTO entries_fts(entries_fts, rowid, entry_text)"
              " VALUES('delete', old.id, old.entry_text); END")
    assert etl_db.full_text_kept(c, "update") == set()
    c.execute("CREATE TRIGGER other_half AFTER UPDATE OF entry_text ON entries"
              " BEGIN INSERT INTO \"entries_trgm\" (rowid, entry_text)"
              " VALUES (new.id, new.entry_text); INSERT INTO entries_trgm"
              " ( entries_trgm , rowid, entry_text ) VALUES ( 'delete',"
              " old.id, old.entry_text); END")
    assert etl_db.full_text_kept(c, "update") == {"entries_trgm"}
    assert etl_db.full_text_kept(c, "insert") == BOTH


@pytest.mark.parametrize("ddl, kept", [
    # the schema's own form, and the same with the columns named
    ("AFTER UPDATE ON entries WHEN old.id IS NOT new.id OR old.entry_text IS"
     " NOT new.entry_text", BOTH),
    ("AFTER UPDATE OF entry_text, membrane ON entries", BOTH),
    ("BEFORE UPDATE ON entries", BOTH),
    ("AFTER UPDATE ON entries WHEN new.entry_text IS NOT old.entry_text", BOTH),
    # a trigger a text rewrite can pass without firing keeps nothing
    ("AFTER UPDATE OF membrane ON entries", set()),
    ("AFTER UPDATE OF entry_texts ON entries", set()),
    ("AFTER UPDATE ON entries WHEN old.id IS NOT new.id", set()),
    ("AFTER UPDATE ON entries WHEN new.year > 1300", set()),
    ("AFTER UPDATE ON entries WHEN old.entry_text IS NOT new.entry_text"
     " AND new.year > 1300", set()),
    ("AFTER UPDATE ON entries WHEN (old.entry_text IS NOT new.entry_text)"
     " = 0", set()),
    ("AFTER UPDATE ON entries WHEN old.entry_text <> new.entry_text", set()),
    # AND binds tighter than OR: this fires on every rewrite, and NOT around
    # a parenthesis hides the OR it holds
    ("AFTER UPDATE ON entries WHEN new.year > 1300 AND new.id > 0 OR"
     " old.entry_text IS NOT new.entry_text", BOTH),
    ("AFTER UPDATE ON entries WHEN NOT (new.year > 1300 OR old.entry_text IS"
     " NOT new.entry_text OR new.id > 0)", set()),
])
def test_an_update_trigger_keeps_an_index_only_if_every_rewrite_fires_it(
        ddl, kept):
    c = _corpus(update_trigger=False)
    c.execute(f"CREATE TRIGGER t_upd {ddl} BEGIN " + " ".join(
        f"INSERT INTO {t}({t}, rowid, entry_text) VALUES('delete', old.id,"
        f" old.entry_text); INSERT INTO {t}(rowid, entry_text) VALUES"
        " (new.id, new.entry_text);" for t in sorted(BOTH)) + " END")
    assert etl_db.full_text_kept(c, "update") == kept


def test_a_statement_the_schema_does_not_hold_once_is_refused():
    with pytest.raises(LookupError):
        etl_db.schema_statement("entries_no_such_trigger")
    assert etl_db.schema_statement("entries").startswith(
        "CREATE TABLE IF NOT EXISTS entries (")


@pytest.mark.parametrize("update_trigger", [True, False])
def test_a_restored_reading_is_in_step_with_the_trigger_and_without(
        update_trigger):
    from scripts.restore_entry_text import write_restorations
    c = _corpus(update_trigger)
    now, want = "Grant to the abbot of", "Grant to the abbot of Meaux"
    c.execute("INSERT INTO entries (id, entry_text) VALUES (1, ?)", (now,))
    c.commit()
    assert write_restorations(c, [(1, "e1", now, want, "audit")]) == 1
    assert _found(c, "entries_fts", "Meaux") == {1}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")
