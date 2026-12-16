"""Carry a confirmed head repair through to the tag a reader sees.

`etl.indexheads` proposes repairs to the printed-index heads and writes them to
data/aalt/index_head_repairs.csv with a status column. Its own rule is that a
proposal only widens what a head MATCHES -- a recall device, reversible -- and
that "the tag keeps the editor's printed spelling until someone confirms
otherwise."

Nothing ever read the confirmation. The only status the code tests is
`rejected`. So after the owner confirmed 203 repairs on 20 September the tag
was still called `treland`, on 2,727 entries, and `ireland` held none.

This is the pass that makes a confirmation mean something. For every repair
marked `confirmed`:

  * if the corrected head already exists as a tag, the rows move onto it and
    the misread node is dropped;
  * if it does not, the node is renamed in place.

INSERT OR IGNORE, then DELETE, so an entry already carrying both ends up with
one row rather than a duplicate or a loss. Counted before and after: the number
of DISTINCT (entry, tag) pairs may fall, because that is what merging two
spellings of one head means, but no entry may lose its only tag.

Reversible: the repairs file holds both spellings, so setting a row back to
`proposed` and rebuilding restores it.

    python3 -m etl.foldheads data/rolls_public_demo.db --dry-run
    python3 -m etl.foldheads data/rolls_public_demo.db
"""
from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import sys
from pathlib import Path

from .db import connect

REPO = Path(__file__).resolve().parent.parent
REPAIRS = REPO / "data" / "aalt" / "index_head_repairs.csv"


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def confirmed_pairs(path: Path) -> list[tuple[str, str, str]]:
    """(old_tag, new_tag, proposal label) for every confirmed repair."""
    out = []
    with path.open() as fh:
        for r in csv.DictReader(fh):
            if (r.get("status") or "").strip().lower() != "confirmed":
                continue
            old, new = slug(r.get("head", "")), slug(r.get("proposal", ""))
            if old and new and old != new:
                out.append((old, new, (r.get("proposal") or "").strip()))
    return out


def ensure_confidence(conn) -> None:
    """entry_tag.confidence, on a corpus built before the schema carried it.
    Both this and etl.tagconfidence write the column, and whichever runs
    first has to be able to."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(entry_tag)")}
    if "confidence" not in cols:
        conn.execute("ALTER TABLE entry_tag ADD COLUMN confidence TEXT")
        conn.commit()


def fold(conn: sqlite3.Connection, pairs, apply: bool) -> dict:
    cur = conn.cursor()
    moved = merged = renamed = skipped = 0
    before_pairs = cur.execute(
        "SELECT COUNT(*) FROM (SELECT DISTINCT entry_id, tag_id FROM entry_tag)"
    ).fetchone()[0]
    before_entries = cur.execute(
        "SELECT COUNT(DISTINCT entry_id) FROM entry_tag").fetchone()[0]

    for old, new, label in pairs:
        n = cur.execute("SELECT COUNT(*) FROM entry_tag WHERE tag_id = ?",
                        (old,)).fetchone()[0]
        if not n:
            skipped += 1
            continue
        target = cur.execute("SELECT tag_id FROM taxonomy WHERE tag_id = ?",
                             (new,)).fetchone()
        if not apply:
            moved += n
            merged += 1 if target else 0
            renamed += 0 if target else 1
            continue
        if target:
            # the corrected head is already a node: move the rows onto it
            cur.execute(
                "INSERT OR IGNORE INTO entry_tag"
                " (item_id, entry_id, facet, tag_id, basis, source, confidence)"
                " SELECT item_id, entry_id, facet, ?, basis, source, confidence"
                "   FROM entry_tag WHERE tag_id = ?", (new, old))
            cur.execute("DELETE FROM entry_tag WHERE tag_id = ?", (old,))
            cur.execute("DELETE FROM taxonomy WHERE tag_id = ?", (old,))
            merged += 1
        else:
            # nothing to merge onto: the node simply had the wrong spelling
            cur.execute("UPDATE OR IGNORE entry_tag SET tag_id = ? WHERE tag_id = ?",
                        (new, old))
            cur.execute("DELETE FROM entry_tag WHERE tag_id = ?", (old,))
            cur.execute("UPDATE OR IGNORE taxonomy SET tag_id = ?, label = ?"
                        " WHERE tag_id = ?", (new, label or new, old))
            cur.execute("DELETE FROM taxonomy WHERE tag_id = ?", (old,))
            renamed += 1
        moved += n

    # THE CLOSURE IS PART OF THE TAG. /tag/<id> reaches its entries through
    # taxonomy_closure, not through entry_tag directly, so renaming a node and
    # leaving the closure alone produces a page that says "0 entries" over
    # 2,727 of them. That is what the first run of this pass did to
    # /tag/ireland. Repaired for every node, not just the ones touched here,
    # because a closure row without a node and a node without a self-row are
    # the same fault whatever left them behind.
    # This used to be twenty lines of closure-walking here, a third copy of
    # the same loop. etl.taxonomy.rebuild_closure is now the only one.
    if apply:
        from . import taxonomy
        taxonomy.rebuild_closure(conn, commit=False)

    after_pairs = cur.execute(
        "SELECT COUNT(*) FROM (SELECT DISTINCT entry_id, tag_id FROM entry_tag)"
    ).fetchone()[0] if apply else before_pairs
    after_entries = cur.execute(
        "SELECT COUNT(DISTINCT entry_id) FROM entry_tag").fetchone()[0] \
        if apply else before_entries
    return dict(pairs=len(pairs), moved=moved, merged=merged, renamed=renamed,
                skipped=skipped, before_pairs=before_pairs,
                after_pairs=after_pairs, before_entries=before_entries,
                after_entries=after_entries)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    pairs = confirmed_pairs(REPAIRS)
    print(f"{len(pairs)} confirmed repairs in {REPAIRS.name}")
    if not pairs:
        return 0
    conn = connect(a.db)
    if not a.dry_run:
        ensure_confidence(conn)
    r = fold(conn, pairs, apply=not a.dry_run)
    if a.dry_run:
        conn.close()
        print(f"  would move {r['moved']:,} tag rows: "
              f"{r['merged']} merged onto an existing head, {r['renamed']} renamed, "
              f"{r['skipped']} heads carry no rows")
        print("--dry-run: nothing written.")
        return 0

    # NO ENTRY MAY LOSE ITS LAST TAG. Distinct (entry, tag) pairs SHOULD fall,
    # because merging two spellings of one head is the point; the number of
    # entries carrying any tag at all must not.
    if r["after_entries"] < r["before_entries"]:
        conn.rollback(); conn.close()
        print(f"REFUSED: entries carrying a tag fell from {r['before_entries']:,}"
              f" to {r['after_entries']:,}. Rolled back.")
        return 1
    conn.commit()
    conn.close()
    print(f"  moved {r['moved']:,} tag rows: {r['merged']} merged onto an"
          f" existing head, {r['renamed']} renamed, {r['skipped']} carried none")
    print(f"  distinct (entry, tag) pairs {r['before_pairs']:,} ->"
          f" {r['after_pairs']:,}  (merging spellings is meant to reduce this)")
    print(f"  entries carrying any tag    {r['before_entries']:,} ->"
          f" {r['after_entries']:,}")

    # The verdicts were measured against the OLD spelling. /tag/ireland came
    # out of the first fold saying 13 of its 2,727 entries say "ireland",
    # because etl.tagconfidence had matched the word `treland` when it ran.
    # Renaming a head changes what its entries can be said to state, so the
    # measurement has to follow the rename. Chained here for the same reason
    # it is chained onto indexheads --apply: nobody should have to remember.
    from . import tagconfidence
    print("\nre-measuring entry_tag.confidence against the repaired heads:")
    return tagconfidence.main([a.db])


if __name__ == "__main__":
    sys.exit(main())
