"""A pass that swaps the full-text indexes by hand asks which indexes a
trigger keeps INSIDE its own write transaction.

The independent review of #563 (2026-12-15) raced it: a second connection
added the schema's update trigger (`entries_au`) between `etl.fragments`'
ask (`etl.db.full_text_kept`) and its first write, and the pass printed
`merged: 1` and left both indexes `database disk image is malformed`,
silently: it swapped the head by hand AND the new trigger swapped it again,
deleting every token twice. Each writer asked before its transaction began
(`etl.fragments` had none until its first UPDATE; the two scripts asked
before a plain, deferred `BEGIN`). Asked inside `BEGIN IMMEDIATE`, the other
connection cannot add a trigger until the pass has committed, so the answer
it acts on is the corpus it writes.

Each test races the writer the same way: the wrapper calls the real
`full_text_kept`, and after the update ask another connection tries to add
`entries_au` with a short timeout.
"""
import sqlite3

from etl import db as etl_db
from etl import fragments
from etl.tests.test_an_update_keeps_the_full_text_indexes import _found, _holds
from etl.textnorm import text_hash
from scripts import reocr_fold
from scripts import restore_entry_text


def _file_corpus(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
              " entry_text TEXT, text_hash TEXT, volume_id INTEGER,"
              " entry_order INTEGER, leaf INTEGER, membrane TEXT,"
              " source TEXT DEFAULT 'ia', year INTEGER)")
    for n in ("entries_fts", "entries_trgm", "entries_ai", "entries_ad"):
        c.execute(etl_db.schema_statement(n))
    c.commit()
    return c


def _racing(real, path, outcome):
    def ask(conn, event):
        got = real(conn, event)
        if event == "update":
            other = sqlite3.connect(path, timeout=0.2)
            try:
                other.execute(etl_db.schema_statement("entries_au"))
                other.commit()
                outcome.append("added")
            except sqlite3.OperationalError:
                outcome.append("refused")
            finally:
                other.close()
        return got
    return ask


def test_a_rejoined_head_cannot_be_raced_by_a_new_trigger(tmp_path,
                                                          monkeypatch):
    path = str(tmp_path / "c.db")
    c = _file_corpus(path)
    for rid, text, order, leaf in (
            (1, "Grant to the abbot of Meaux of the manor of", 0, 10),
            (2, "kyngeston in fee simple.", 1, 10),
            (3, "Pardon to John Smith.", 2, 11)):
        c.execute("INSERT INTO entries (id, slug, entry_text, volume_id,"
                  " entry_order, leaf) VALUES (?, ?, ?, 1, ?, ?)",
                  (rid, f"e{rid}", text, order, leaf))
    c.commit()
    outcome = []
    monkeypatch.setattr(fragments, "full_text_kept",
                        _racing(fragments.full_text_kept, path, outcome))
    assert fragments.merge_continuation_fragments(c, quiet=True) == 1
    assert outcome == ["refused"]
    assert _found(c, "entries_fts", "kyngeston") == {1}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


def _one_reading(c, text):
    c.execute("INSERT INTO entries (id, slug, entry_text, text_hash)"
              " VALUES (1, 'e1', ?, ?)", (text, text_hash(text)))
    c.commit()


def test_a_fold_cannot_be_raced_by_a_new_trigger(tmp_path, monkeypatch):
    path = str(tmp_path / "c.db")
    c = _file_corpus(path)
    old, new = "the kyng grants the mnaor", "the king grants the manor"
    _one_reading(c, old)
    row = {"entry_id": 1, "slug": "e1", "volume_code": "v1",
           "original_text": old, "original_sha256": reocr_fold.sha256_of(old),
           "new_text": new, "status": "proposed"}
    outcome = []
    monkeypatch.setattr(reocr_fold, "full_text_kept",
                        _racing(reocr_fold.full_text_kept, path, outcome))
    assert [r["entry_id"] for r in reocr_fold.apply_fold(c, [row])["applied"]] == [1]
    assert outcome == ["refused"]
    assert _found(c, "entries_fts", "manor") == {1}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


def test_a_folds_revert_cannot_be_raced_by_a_new_trigger(tmp_path,
                                                         monkeypatch):
    path = str(tmp_path / "c.db")
    c = _file_corpus(path)
    old, new = "the kyng grants the mnaor", "the king grants the manor"
    _one_reading(c, old)
    row = {"entry_id": 1, "slug": "e1", "volume_code": "v1",
           "original_text": old, "original_sha256": reocr_fold.sha256_of(old),
           "new_text": new, "status": "proposed"}
    reocr_fold.apply_fold(c, [row])
    outcome = []
    monkeypatch.setattr(reocr_fold, "full_text_kept",
                        _racing(reocr_fold.full_text_kept, path, outcome))
    assert [r["entry_id"] for r in reocr_fold.revert_fold(c, [row])["reverted"]] == [1]
    assert outcome == ["refused"]
    assert _found(c, "entries_fts", "mnaor") == {1}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


def test_a_restoration_cannot_be_raced_by_a_new_trigger(tmp_path,
                                                        monkeypatch):
    path = str(tmp_path / "c.db")
    c = _file_corpus(path)
    now, want = "Grant to the abbot of", "Grant to the abbot of Meaux"
    _one_reading(c, now)
    outcome = []
    monkeypatch.setattr(restore_entry_text, "full_text_kept",
                        _racing(restore_entry_text.full_text_kept, path,
                                outcome))
    assert restore_entry_text.write_restorations(
        c, [(1, "e1", now, want, "audit")]) == 1
    assert outcome == ["refused"]
    assert _found(c, "entries_fts", "Meaux") == {1}
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


def test_a_writer_inside_its_callers_transaction_does_not_begin_another(
        tmp_path):
    """A caller that already holds a transaction keeps it: the pass asks
    inside it rather than failing on a nested BEGIN."""
    path = str(tmp_path / "c.db")
    c = _file_corpus(path)
    c.execute("INSERT INTO entries (id, slug, entry_text, volume_id,"
              " entry_order, leaf) VALUES (1, 'e1', 'Grant to the abbot of',"
              " 1, 0, 10), (2, 'e2', 'kyngeston in fee.', 1, 1, 10)")
    assert c.in_transaction
    assert fragments.merge_continuation_fragments(c, quiet=True) == 1
    assert not c.in_transaction
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")


# --- the migration asks both indexes, by FTS5's own check, before adding ---
#
# The review of #563 found `python3 -m etl.migrate_multisource <db>
# --update-trigger` (the remedy the schema comment and etl.verify's WARN
# name) adding the trigger and exiting 0 over indexes already out of step,
# because it asked only whether each trigram row's size matched its text's
# length: a text rewritten to the same length, or entries_fts alone out of
# step, passed. The trigger deletes the text a row holds now, so over a stale
# index it deletes tokens the index never held.

def _command_corpus(path, text):
    c = _file_corpus(path)
    c.execute("INSERT INTO entries (id, slug, entry_text) VALUES (1, 'e1', ?)",
              (text,))
    c.commit()
    return c


def _kept_after(path):
    c = sqlite3.connect(path)
    try:
        return etl_db.full_text_kept(c, "update")
    finally:
        c.close()


def test_the_migration_refuses_a_text_rewritten_to_the_same_length(tmp_path):
    from etl import migrate_multisource
    p = str(tmp_path / "c.db")
    c = _command_corpus(p, "Grant to Meaux and Hull")
    c.execute("UPDATE entries SET entry_text = 'Grant to Meaux and Bath'")
    c.commit()
    c.close()
    assert migrate_multisource.main([p, "--update-trigger"]) == 1
    assert _kept_after(p) == set()


def test_the_migration_refuses_entries_fts_alone_out_of_step(tmp_path):
    from etl import migrate_multisource
    p = str(tmp_path / "c.db")
    c = _command_corpus(p, "Grant to Meaux and Hull")
    c.execute("INSERT INTO entries_fts(entries_fts, rowid, entry_text)"
              " VALUES('delete', 1, 'Grant to Meaux and Hull')")
    c.commit()
    c.close()
    assert migrate_multisource.main([p, "--update-trigger"]) == 1
    assert _kept_after(p) == set()


def test_the_migration_adds_the_trigger_over_indexes_in_step(tmp_path):
    from etl import migrate_multisource
    p = str(tmp_path / "c.db")
    _command_corpus(p, "Grant to Meaux and Hull").close()
    assert migrate_multisource.main([p, "--update-trigger"]) == 0
    assert _kept_after(p) == {"entries_fts", "entries_trgm"}


def test_the_migration_refuses_a_corpus_that_is_not_there(tmp_path):
    from etl import migrate_multisource
    p = tmp_path / "mistyped.db"
    assert migrate_multisource.main([str(p), "--update-trigger"]) == 1
    assert not p.exists()


def test_the_migration_refuses_an_empty_index(tmp_path):
    """A trimmed index (etl.slim_db empties one for a cold-start host) is
    only a WARN to the gate; under the trigger every rewrite would delete
    tokens it never held, so the migration refuses it. entries_fts, because
    the size test the migration asked before reads only the trigram index
    (an empty one fails it)."""
    from etl import migrate_multisource
    p = str(tmp_path / "c.db")
    c = _command_corpus(p, "Grant to Meaux and Hull")
    c.execute("INSERT INTO entries_fts(entries_fts) VALUES('delete-all')")
    c.commit()
    c.close()
    assert migrate_multisource.main([p, "--update-trigger"]) == 1
    assert _kept_after(p) == set()


def test_no_writer_moves_a_row_between_the_check_and_the_trigger(
        tmp_path, monkeypatch):
    """The check and the CREATE share one write lock: another connection's
    rewrite after the check (which would leave the index stale under the new
    trigger) is refused until the migration has committed."""
    from etl import migrate_multisource, verify
    p = str(tmp_path / "c.db")
    _command_corpus(p, "Grant to Meaux and Hull").close()
    real = verify.check_the_full_text_indexes_hold_their_text
    outcome = []

    def checked_then_raced(db, ck):
        real(db, ck)
        other = sqlite3.connect(p, timeout=0.2)
        try:
            other.execute("UPDATE entries SET entry_text = 'Grant to Bath'")
            other.commit()
            outcome.append("rewritten")
        except sqlite3.OperationalError:
            outcome.append("refused")
        finally:
            other.close()

    monkeypatch.setattr(verify, "check_the_full_text_indexes_hold_their_text",
                        checked_then_raced)
    assert migrate_multisource.main([p, "--update-trigger"]) == 0
    assert outcome == ["refused"]
    c = sqlite3.connect(p)
    assert _holds(c, "entries_fts") and _holds(c, "entries_trgm")
