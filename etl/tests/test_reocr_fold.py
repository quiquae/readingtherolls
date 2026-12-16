"""The re-OCR fold's recoverable-originals store.

On 2026-09-23 a pass rewrote 12,681 readings in place and left up to 322 with
no original recorded anywhere (docs/DESIGN_REVIEW_2026-09-23.md,
scripts/restore_entry_text.py). The rule this module exists to satisfy: every
original is captured, and PROVEN byte-for-byte recoverable against the live
corpus, before a single `entries.entry_text` is touched. `apply_fold` proves
this itself, on every call, rather than trusting a caller to have run the
check first.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import tempfile

import pytest

from etl.textnorm import text_hash

from scripts.reocr_fold import (
    apply_fold,
    merge_new_candidates,
    prove_roundtrip,
    read_ledger,
    revert_fold,
    sha256_of,
    withdraw_no_longer_proposed,
    write_ledger,
)


def _db(rows):
    """A throwaway corpus with the real entries/entries_fts/entries_trgm
    shape (db/schema_sqlite.sql), so FTS sync is exercised for real rather
    than assumed. `rows` is [(id, slug, entry_text), ...]."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY,
          slug TEXT NOT NULL UNIQUE,
          entry_text TEXT NOT NULL,
          text_hash TEXT
        );
        CREATE VIRTUAL TABLE entries_fts USING fts5(
          entry_text, content='entries', content_rowid='id',
          tokenize='porter unicode61');
        CREATE VIRTUAL TABLE entries_trgm USING fts5(
          entry_text, content='entries', content_rowid='id',
          tokenize='trigram');
        CREATE TRIGGER entries_ai AFTER INSERT ON entries BEGIN
          INSERT INTO entries_fts(rowid, entry_text) VALUES (new.id, new.entry_text);
          INSERT INTO entries_trgm(rowid, entry_text) VALUES (new.id, new.entry_text);
        END;
        CREATE TRIGGER entries_ad AFTER DELETE ON entries BEGIN
          INSERT INTO entries_fts(entries_fts, rowid, entry_text) VALUES('delete', old.id, old.entry_text);
          INSERT INTO entries_trgm(entries_trgm, rowid, entry_text) VALUES('delete', old.id, old.entry_text);
        END;
    """)
    # text_hash is populated for every row of the real corpus (measured
    # 2026-09-28: 0 of 584,660 null, all equal to text_hash(entry_text)), so
    # the fixture populates it too -- a NULL here would let a revert that
    # forgets text_hash pass.
    conn.executemany(
        "INSERT INTO entries (id, slug, entry_text, text_hash) VALUES (?,?,?,?)",
        [(i, slug, text, text_hash(text)) for i, slug, text in rows])
    conn.commit()
    return conn


def _candidate(entry_id, slug, original, new, proven=True, status="proposed"):
    return {
        "entry_id": entry_id, "slug": slug, "volume_code": "v1",
        "original_text": original, "original_sha256": sha256_of(original),
        "new_text": new, "score_before": 0.5, "score_after": 0.9,
        "roundtrip_proven": proven, "status": status,
        "decided_by": "claude-sonnet-5", "created_at": "2026-09-28T00:00:00",
        "note": "test fixture",
    }


# ---------------------------------------------------------------------------
# sha256_of

def test_sha256_of_is_deterministic():
    assert sha256_of("the king") == sha256_of("the king")


def test_sha256_of_changes_on_any_character():
    assert sha256_of("the king") != sha256_of("the kong")


# ---------------------------------------------------------------------------
# ledger round trip (CSV I/O only, no db)

def test_write_then_read_ledger_preserves_text_exactly():
    """Commas, quotes and newlines are all plausible inside a medieval
    entry's transcribed text; CSV quoting must not mangle any of them."""
    tricky = 'He said, "the manor of Roger\'s land,"\nand so it was granted.'
    row = _candidate(1, "e1", tricky, tricky + " (fixed)")
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "ledger.csv")
        write_ledger([row], path)
        back = read_ledger(path)
    assert len(back) == 1
    assert back[0]["original_text"] == tricky
    assert back[0]["new_text"] == tricky + " (fixed)"
    assert back[0]["entry_id"] == 1
    assert back[0]["score_before"] == 0.5


def test_merge_new_candidates_does_not_clobber_an_already_acted_row():
    """The 2026-09-23 audit file was overwritten by a careless second run
    (restore_entry_text.py's own docstring). A re-capture must not repeat
    that: an entry_id already in the ledger keeps its recorded status."""
    acted = _candidate(1, "e1", "old text", "new text", status="acted")
    fresh_same_id = _candidate(1, "e1", "old text", "different proposal",
                               status="proposed")
    fresh_new_id = _candidate(2, "e2", "other old", "other new")
    merged = merge_new_candidates([acted], [fresh_same_id, fresh_new_id])
    by_id = {r["entry_id"]: r for r in merged}
    assert by_id[1]["status"] == "acted"
    assert by_id[1]["new_text"] == "new text"        # untouched by the re-capture
    assert by_id[2]["status"] == "proposed"           # the genuinely new row was added


# ---------------------------------------------------------------------------
# prove_roundtrip

def test_prove_roundtrip_confirms_a_row_matching_the_live_corpus():
    conn = _db([(1, "e1", "the original reading")])
    row = _candidate(1, "e1", "the original reading", "the fixed reading")
    proven, failed = prove_roundtrip(conn, [row])
    assert proven == [row]
    assert failed == []


def test_prove_roundtrip_fails_a_row_whose_live_text_has_since_changed():
    conn = _db([(1, "e1", "someone already edited this")])
    row = _candidate(1, "e1", "the original reading", "the fixed reading")
    proven, failed = prove_roundtrip(conn, [row])
    assert proven == []
    assert failed == [row]


def test_prove_roundtrip_fails_a_row_for_a_slug_no_longer_in_the_corpus():
    conn = _db([(1, "e1", "the original reading")])
    row = _candidate(99, "gone", "the original reading", "the fixed reading")
    proven, failed = prove_roundtrip(conn, [row])
    assert proven == []
    assert failed == [row]


# ---------------------------------------------------------------------------
# apply_fold

def test_apply_fold_writes_the_new_text_and_syncs_search():
    conn = _db([(1, "e1", "the kyng grants the mnaor")])
    row = _candidate(1, "e1", "the kyng grants the mnaor",
                     "the king grants the manor")
    result = apply_fold(conn, [row])
    assert [r["entry_id"] for r in result["applied"]] == [1]
    assert result["refused"] == []
    got = conn.execute("SELECT entry_text FROM entries WHERE id=1").fetchone()
    assert got["entry_text"] == "the king grants the manor"
    # entries_fts/entries_trgm have no AFTER-UPDATE trigger (db/schema_sqlite.sql):
    # an UPDATE that does not also touch them leaves search silently stale.
    hit_new = conn.execute(
        "SELECT rowid FROM entries_fts WHERE entries_fts MATCH 'manor'").fetchall()
    hit_old = conn.execute(
        "SELECT rowid FROM entries_fts WHERE entries_fts MATCH 'mnaor'").fetchall()
    assert [r["rowid"] for r in hit_new] == [1]
    assert hit_old == []


def test_apply_fold_refuses_a_row_that_no_longer_matches_and_leaves_it_untouched():
    conn = _db([(1, "e1", "this has already changed since capture")])
    row = _candidate(1, "e1", "the original reading", "the fixed reading")
    result = apply_fold(conn, [row])
    assert result["applied"] == []
    assert [r["entry_id"] for r in result["refused"]] == [1]
    got = conn.execute("SELECT entry_text FROM entries WHERE id=1").fetchone()
    assert got["entry_text"] == "this has already changed since capture"


def test_apply_fold_only_applies_the_proven_rows_in_a_mixed_batch():
    conn = _db([(1, "e1", "clean original one"),
               (2, "e2", "drifted since capture")])
    good = _candidate(1, "e1", "clean original one", "clean original one fixed")
    bad = _candidate(2, "e2", "clean original two", "clean original two fixed")
    result = apply_fold(conn, [good, bad])
    assert [r["entry_id"] for r in result["applied"]] == [1]
    assert [r["entry_id"] for r in result["refused"]] == [2]
    row2 = conn.execute("SELECT entry_text FROM entries WHERE id=2").fetchone()
    assert row2["entry_text"] == "drifted since capture"


# ---------------------------------------------------------------------------
# revert_fold
#
# The ledger is only a *recoverable* originals store if something can actually
# recover from it. Capturing the original and never exercising the way back is
# what 2026-09-23 already did: scripts/restore_entry_text.py had to be written
# afterwards, against three disagreeing database builds, and still left up to
# 322 readings unrecovered. These tests are the way back, proven before it is
# needed rather than during the incident.

def test_revert_fold_puts_the_captured_original_back_byte_for_byte():
    conn = _db([(1, "e1", "the kyng grants the mnaor")])
    row = _candidate(1, "e1", "the kyng grants the mnaor",
                     "the king grants the manor")
    apply_fold(conn, [row])
    result = revert_fold(conn, [row])
    assert [r["entry_id"] for r in result["reverted"]] == [1]
    assert result["refused"] == []
    got = conn.execute("SELECT entry_text FROM entries WHERE id=1").fetchone()
    assert got["entry_text"] == "the kyng grants the mnaor"


def test_revert_fold_resyncs_search_back_to_the_original():
    """Reverting the text and leaving entries_fts on the folded reading would
    make search answer for a word the corpus no longer holds -- the same
    silent staleness apply_fold exists to avoid, in the other direction."""
    conn = _db([(1, "e1", "the kyng grants the mnaor")])
    row = _candidate(1, "e1", "the kyng grants the mnaor",
                     "the king grants the manor")
    apply_fold(conn, [row])
    revert_fold(conn, [row])
    hit_original = conn.execute(
        "SELECT rowid FROM entries_fts WHERE entries_fts MATCH 'mnaor'").fetchall()
    hit_folded = conn.execute(
        "SELECT rowid FROM entries_fts WHERE entries_fts MATCH 'manor'").fetchall()
    assert [r["rowid"] for r in hit_original] == [1]
    assert hit_folded == []


def test_apply_then_revert_leaves_every_column_exactly_as_it_started():
    """The whole precondition in one assertion: a fold is reversible, so the
    corpus after apply-then-revert is indistinguishable from the corpus
    before -- text_hash included, because a stale hash is how a duplicate
    reading loses its citable coordinate (CLAUDE.md decision 1)."""
    conn = _db([(1, "e1", "the kyng grants the mnaor"),
                (2, "e2", "teste ut supra at Westmynster")])
    before = conn.execute(
        "SELECT id, slug, entry_text, text_hash FROM entries ORDER BY id"
    ).fetchall()
    rows = [_candidate(1, "e1", "the kyng grants the mnaor",
                       "the king grants the manor"),
            _candidate(2, "e2", "teste ut supra at Westmynster",
                       "teste ut supra at Westminster")]
    applied = apply_fold(conn, rows)
    assert len(applied["applied"]) == 2
    reverted = revert_fold(conn, rows)
    assert len(reverted["reverted"]) == 2
    after = conn.execute(
        "SELECT id, slug, entry_text, text_hash FROM entries ORDER BY id"
    ).fetchall()
    assert [tuple(r) for r in after] == [tuple(r) for r in before]


def test_revert_fold_refuses_a_row_a_human_has_edited_since_the_fold():
    """Symmetric to apply_fold's guard. If the live text is not the text this
    ledger wrote, something else owns that reading now, and overwriting it
    with a stale original would destroy an edit nobody recorded."""
    conn = _db([(1, "e1", "the kyng grants the mnaor")])
    row = _candidate(1, "e1", "the kyng grants the mnaor",
                     "the king grants the manor")
    apply_fold(conn, [row])
    conn.execute("UPDATE entries SET entry_text=? WHERE id=1",
                 ("a curator corrected this by hand",))
    conn.commit()
    result = revert_fold(conn, [row])
    assert result["reverted"] == []
    assert [r["entry_id"] for r in result["refused"]] == [1]
    got = conn.execute("SELECT entry_text FROM entries WHERE id=1").fetchone()
    assert got["entry_text"] == "a curator corrected this by hand"


def test_revert_fold_refuses_a_row_that_was_never_applied():
    conn = _db([(1, "e1", "the kyng grants the mnaor")])
    row = _candidate(1, "e1", "the kyng grants the mnaor",
                     "the king grants the manor")
    result = revert_fold(conn, [row])
    assert result["reverted"] == []
    assert [r["entry_id"] for r in result["refused"]] == [1]
    got = conn.execute("SELECT entry_text FROM entries WHERE id=1").fetchone()
    assert got["entry_text"] == "the kyng grants the mnaor"


def test_revert_fold_refuses_a_ledger_row_whose_original_no_longer_hashes():
    """original_sha256 earns its keep here: the CSV is the only copy of the
    original, so a truncated or mangled original_text must refuse to be
    written back rather than restore a corrupted reading over a good one."""
    conn = _db([(1, "e1", "the kyng grants the mnaor")])
    row = _candidate(1, "e1", "the kyng grants the mnaor",
                     "the king grants the manor")
    apply_fold(conn, [row])
    row["original_text"] = "the kyng grants the"       # truncated in the CSV
    result = revert_fold(conn, [row])
    assert result["reverted"] == []
    assert [r["entry_id"] for r in result["refused"]] == [1]
    got = conn.execute("SELECT entry_text FROM entries WHERE id=1").fetchone()
    assert got["entry_text"] == "the king grants the manor"


# ---------------------------------------------------------------------------
# withdraw_no_longer_proposed
#
# The trap this closes, found on 2026-09-28 by re-running the verdict after a
# second guard was added to it: the ledger held 855 rows captured under the
# old verdict, 76 of which the new one refuses as run-ons. merge_new_candidates
# only ever ADDS, so a re-capture left all 76 sitting at status='proposed' and
# nothing said they were no longer proposed by anything. That is CLAUDE.md
# decision 6 in miniature -- a stale layer is invisible, and that is what
# makes it dangerous -- except here the stale layer was the list of readings
# about to be written into the corpus.

def test_a_ledger_row_the_verdict_no_longer_proposes_is_withdrawn():
    stale = _candidate(1, "e1", "old one", "new one")
    kept = _candidate(2, "e2", "old two", "new two")
    withdrawn = withdraw_no_longer_proposed([stale, kept], [kept])
    assert [r["entry_id"] for r in withdrawn] == [1]
    assert stale["status"] == "withdrawn"
    assert kept["status"] == "proposed"


def test_withdrawing_never_touches_a_row_that_has_already_been_applied():
    """An acted row is live in the corpus. Flipping its status to 'withdrawn'
    would make the ledger claim a fold is not applied when it is, and the
    only sanctioned way back out is --revert."""
    acted = _candidate(1, "e1", "old one", "new one", status="acted")
    withdrawn = withdraw_no_longer_proposed([acted], [])
    assert withdrawn == []
    assert acted["status"] == "acted"


def test_withdrawing_nothing_when_the_verdict_is_unchanged():
    kept = _candidate(1, "e1", "old one", "new one")
    assert withdraw_no_longer_proposed([kept], [kept]) == []
    assert kept["status"] == "proposed"
