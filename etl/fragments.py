"""Re-join OCR continuation fragments to the entry they belong to.

A printed entry that crosses a page or column can split into two records:
the head keeps the margin date and stops mid-sentence, the tail starts
mid-sentence and is unreadable alone. Where the split is unambiguous — the
earlier entry ends open, the next entry in printed order begins with a
lowercase letter, within two leaves, on the same membrane — the tail's text
is appended back onto the head, every table that references the fragment is
repointed to the head, and the fragment row is removed. Derived and
idempotent: a joined text ends closed, so a re-run finds nothing new.

Usage: python3 -m etl.fragments DB
"""
import argparse
import re
import sqlite3
import sys

from etl.db import FULL_TEXT_INDEXES, full_text_kept
from etl.db import connect as db_connect

_CLOSED = set(".]!?');:’\"")


def _ends_open(text: str | None) -> bool:
    t = (text or "").rstrip()
    return bool(t) and t[-1] not in _CLOSED


def _starts_mid_sentence(text: str | None) -> bool:
    t = (text or "").lstrip()
    return bool(t) and t[0].islower()


def _fts_swap(conn, table: str, rowid: int, old: str | None, new: str | None):
    """Row-targeted maintenance of an external-content FTS5 table: 'delete'
    needs the exact previously-indexed text; a plain INSERT re-indexes."""
    try:
        if old is not None:
            conn.execute(f"INSERT INTO {table}({table}, rowid, entry_text)"
                         " VALUES('delete', ?, ?)", (rowid, old))
        if new is not None:
            conn.execute(f"INSERT INTO {table}(rowid, entry_text)"
                         " VALUES(?, ?)", (rowid, new))
    except sqlite3.OperationalError:
        pass                       # corpus without the FTS table (tests)


# Both external-content full-text indexes of entries.entry_text. This pass
# once swapped a head's text in entries_fts alone, and 8,009 rejoined heads of
# the served corpus stood in entries_trgm with only their first part
# (2026-12-15, docs/review/2026-12-15-the-trigram-index-out-of-step.md); it
# keeps by hand every index no trigger keeps, and only those.
INDEXES = FULL_TEXT_INDEXES


def _deleted_by_trigger(conn) -> set:
    """The indexes an AFTER DELETE trigger on `entries` removes a deleted row
    from (the schema's `entries_ad` names both). Removing a row by hand as
    well deletes its tokens twice, which leaves the index failing its own
    integrity check; so the fragment is removed by hand only from an index no
    trigger removes it from. Read from each trigger's own SQL, not its name
    (`etl.db.full_text_kept`)."""
    return full_text_kept(conn, "delete")


def merge_continuation_fragments(conn: sqlite3.Connection,
                                 quiet: bool = False) -> int:
    from etl.db import entry_refs
    from etl.textnorm import text_hash
    # ASKED INSIDE THE WRITE. Which indexes a trigger keeps is read off the
    # schema, and a pass that read it before its transaction began acted on
    # a schema another connection could change in between: the review of
    # #563 (2026-12-15) added `entries_au` there, and this pass swapped the
    # head by hand while the new trigger swapped it again, every token
    # deleted twice, `merged: 1` printed over two broken indexes. Python's
    # legacy transactions begin only at the first INSERT or UPDATE, so the
    # write lock is taken here, before the ask; a caller's own transaction
    # is kept (etl/tests/test_a_writer_asks_inside_its_transaction.py).
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    refs = entry_refs(conn)
    rows = conn.execute(
        "SELECT id, volume_id, leaf, membrane, entry_text FROM entries"
        " WHERE source='ia' ORDER BY volume_id, entry_order, id").fetchall()
    merged = 0
    by_trigger = _deleted_by_trigger(conn)
    # the schema's `entries_au` moves both indexes with the head's UPDATE;
    # an index it does not keep is swapped by hand before it, as before
    by_update = full_text_kept(conn, "update")
    head = None      # dict for the entry an upcoming fragment would rejoin
    for rid, vol, leaf, mem, text in rows:
        joinable = (
            head is not None and head["vol"] == vol
            and _ends_open(head["text"]) and _starts_mid_sentence(text)
            and (leaf is None or head["leaf"] is None
                 or 0 <= leaf - head["leaf"] <= 2)
            and (mem is None or head["mem"] is None or mem == head["mem"]))
        if not joinable:
            head = {"id": rid, "vol": vol, "leaf": leaf, "mem": mem,
                    "text": text or ""}
            continue
        new_text = head["text"].rstrip() + " " + (text or "").lstrip()
        for t, c in refs:
            conn.execute(f"UPDATE OR IGNORE {t} SET {c} = ? WHERE {c} = ?",
                         (head["id"], rid))
            conn.execute(f"DELETE FROM {t} WHERE {c} = ?", (rid,))
        for t in INDEXES:
            if t not in by_trigger:
                _fts_swap(conn, t, rid, text, None)
        for t in INDEXES:
            if t not in by_update:
                _fts_swap(conn, t, head["id"], head["text"], new_text)
        conn.execute("UPDATE entries SET entry_text = ?, text_hash = ?"
                     " WHERE id = ?", (new_text, text_hash(new_text),
                                       head["id"]))
        try:
            conn.execute(
                "UPDATE entries SET n_items = (SELECT COUNT(*)"
                " FROM entry_items WHERE entry_id = ?) WHERE id = ?",
                (head["id"], head["id"]))
        except sqlite3.OperationalError:
            pass               # corpus without an items table (tests)
        conn.execute("DELETE FROM entries WHERE id = ?", (rid,))
        merged += 1
        # the head grows and its page position advances with the fragment,
        # so a chain (head <- frag <- frag) keeps joining
        head.update(text=new_text, leaf=leaf, mem=mem)
    try:
        from etl.people import recount
        recount(conn)
    except (ImportError, TypeError, sqlite3.OperationalError):
        pass                       # minimal test schema / tuple row factory
    if merged:
        from etl.db import stamp_corpus     # entry count changed: restamp meta
        stamp_corpus(conn)
    conn.commit()
    if not quiet:
        print(f"merge_continuation_fragments: {merged} fragments rejoined",
              file=sys.stderr)
    return merged


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.fragments", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    conn.row_factory = sqlite3.Row       # recount() reads rows by name
    merge_continuation_fragments(conn, quiet=args.quiet)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
