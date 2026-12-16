"""Item-level enrichment: segment, classify, and index a built corpus.

Run on any DB produced by etl.build (or the fixture). Idempotent — it clears
and rebuilds the derived tables each time, so it is safe to re-run after a
schema change or a re-collection:

    python3 -m etl.enrich data/rolls.db

What it produces (schema: db/schema_sqlite.sql):
  * entry_items   — each entry split into its discrete recorded acts, each
                    classified by act type (etl/itemtypes.py). This is what
                    powers per-act counts, the act-type filter, and the entry
                    "focus mode" that shows only the relevant sentence(s).
  * items_fts     — FTS index over item_text for item-scoped search.
  * entries.primary_type / n_items — denormalized for fast facets and badges.
  * word_vocab    — corpus words + frequency + phonetic skeleton, for the
                    search box's spelling-variant suggestions (web/suggest.py).

Segmentation strategy (conservative, explainable): an item boundary is a
recognized calendar formula ("Pardon to…", "Mandate to…") or an inheritance
marker ("The like…") opening a new SENTENCE. Entries with no internal formula
stay as a single item. We never invent boundaries inside prose. The rule lives
in etl/itemtypes.py::split_spans, beside the vocabulary it cuts on and shared
with the OCR-side parser, so the two sources cannot segment differently.

Segmenting only the entries that hold no items (`--only-unsegmented`): on
2026-11-10, rehearsing the ingest of three Iowa patent volumes on a clone of
the served corpus, this pass gave the 10,831 new rows their 15,995 act items
and in the same run re-typed 55,911 served entries, changed 98 served item
counts, renumbered every `entry_items` row (198,321 ids gone, 214,459 new)
and took `word_vocab` from 422,992 words to 378,770, because the served
layer was built by older code (docs/review/2026-11-10-the-iowa-companions-rest.md).
A companion of an ingest cannot do that. With the flag the pass deletes
nothing: it segments, with the same code, only the entries that hold no
`entry_items` row, adds their items to `items_fts`, and leaves every other
entry, item, `word_vocab`, the themes and `meta` as they are. A "The like"
that follows an entry already holding items reads that entry's act type as
stored, the type a reader sees.
"""
from __future__ import annotations

import argparse
import re
import sqlite3

from etl.db import connect as db_connect
import sys
import time
from collections import Counter

from . import itemtypes
from .phonetic import skeleton
from .db import columns, table_exists

_WORD_RE = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'-]{1,}")
# Stop-ish words that add noise to spelling suggestions (kept short on purpose).
_VOCAB_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "have", "has", "had",
    "his", "her", "him", "their", "them", "they", "was", "were", "are", "not",
    "all", "any", "who", "which", "what", "when", "where", "shall", "will",
    "said", "same", "like", "unto", "upon", "into", "out", "per", "que", "qui",
}
BATCH = 2000


def segment_entry(text: str) -> list[tuple[int, int, str]]:
    """Split entry text into (char_start, char_end, item_text) spans.

    The cutting is itemtypes.split_spans, the ONE segmenter, shared with the
    OCR-side parser so both sources cut the same sentence the same way. This
    used to be a second, line-based splitter, which was dead code on this
    corpus: no stored entry contains a newline, so it returned the whole entry
    as one act 536,214 times out of 536,214.

    The offsets index the stored entry_text exactly (text[start:end] ==
    item_text) and the spans cover it with no gaps, so the entry page can show
    the acts INSTEAD of the raw text without losing a word of it.
    """
    return [(s, e, text[s:e]) for s, e in itemtypes.split_spans(text or "")]


def _iter_entries(conn: sqlite3.Connection, last_id: int,
                  unsegmented_only: bool = False):
    # source_file lets a "The like…" entry inherit the act type of the previous
    # entry on the SAME calendar page. id order == (source_file, entry_order)
    # order in the corpus, so iterating by id walks each page in sequence.
    # `language` is the VOLUME's, and it is here because every rule in
    # etl.itemtypes is an English calendar formula: a Latin original can
    # match none of them and fell through to "other", which the site prints
    # as "Unclassified". 55,819 of the 73,304 entries in Latin volumes
    # (76.1%) were typed that way, measured 2026-10-24. LEFT JOIN, not JOIN:
    # an entry whose volume row is missing must still be classified, not
    # silently dropped from the pass.
    # A corpus without a `volumes` table must still be enriched -- several
    # fixtures build only `entries` -- so the join is asked for only when
    # the table is there, and classify() already treats a missing language
    # as "say nothing". The same for a `volumes` table without the column:
    # `db/schema_sqlite.sql` declares none, so every corpus built from the
    # schema raised "no such column: v.language", and the web suite went
    # red with this join (measured 2026-10-24, second pass).
    # `unsegmented_only` asks only for the entries that hold no item yet:
    # every other entry is left exactly as an earlier run wrote it.
    only = (" AND NOT EXISTS (SELECT 1 FROM entry_items i"
            " WHERE i.entry_id = e.id)") if unsegmented_only else ""
    if table_exists(conn, "volumes") and "language" in columns(conn,
                                                                "volumes"):
        return conn.execute(
            "SELECT e.id, e.entry_text, e.source_file, v.language"
            "  FROM entries e LEFT JOIN volumes v ON v.id = e.volume_id"
            " WHERE e.id > ?" + only + " ORDER BY e.id LIMIT ?",
            (last_id, BATCH))
    return conn.execute(
        "SELECT e.id, e.entry_text, e.source_file, NULL AS language"
        "  FROM entries e WHERE e.id > ?" + only + " ORDER BY e.id LIMIT ?",
        (last_id, BATCH))


def _held_before(conn: sqlite3.Connection, lo: int, hi: int):
    """The stored act type and page of the last entry strictly between `lo`
    and `hi` that carries a type, or None.

    Used only by the unsegmented-only pass, where every entry between two
    entries it segments already holds its items and is not read again: a
    "The like" after such an entry inherits the type that entry carries,
    as the full pass would have carried it through the chain.
    """
    row = conn.execute(
        "SELECT primary_type, source_file FROM entries"
        " WHERE id > ? AND id < ? AND primary_type IS NOT NULL"
        " ORDER BY id DESC LIMIT 1", (lo, hi)).fetchone()
    return None if row is None else (row[0], row[1])


def build_items(conn: sqlite3.Connection, quiet: bool = False,
                unsegmented_only: bool = False) -> dict:
    """Cut every entry into its acts, or with `unsegmented_only` only the
    entries that hold no `entry_items` row, deleting nothing (module
    docstring)."""
    if not unsegmented_only:
        conn.execute("DELETE FROM entry_items")
        try:
            conn.execute(
                "INSERT INTO items_fts(items_fts) VALUES('delete-all')")
        except sqlite3.OperationalError:
            pass  # table empty / first run
        conn.commit()

    type_counter: Counter = Counter()
    n_entries = n_items = n_split = 0
    last_id = 0
    # Carry the previous entry's primary type across entries (and batches) so a
    # "The like…" entry inherits the act it elaborates; reset at a page boundary.
    prev_primary: str | None = None
    prev_file: str | None = None
    t0 = time.time()
    while True:
        rows = _iter_entries(conn, last_id, unsegmented_only).fetchall()
        if not rows:
            break
        item_rows = []
        entry_updates = []
        for r in rows:
            eid = r["id"]
            if unsegmented_only and eid > last_id + 1:
                # entries between the last one segmented here and this one
                # hold their items already: the chain runs through them
                held = _held_before(conn, last_id, eid)
                if held is not None:
                    prev_primary, prev_file = held
            spans = segment_entry(r["entry_text"] or "")
            # the antecedent for item 1 is the previous entry on the same page;
            # across pages we start fresh so a "The like" can't cross a boundary.
            prev_type = prev_primary if r["source_file"] == prev_file else None
            primary = None
            for order, (cs, ce, itext) in enumerate(spans, start=1):
                code, source = itemtypes.classify(
                    itext, prev_type, language=r["language"])
                prev_type = code
                if order == 1:
                    primary = code
                item_rows.append((eid, order, code, source, cs, ce, itext))
                type_counter[code] += 1
            entry_updates.append((primary, len(spans), eid))
            if primary is not None:        # empty entries don't reset the chain
                prev_primary, prev_file = primary, r["source_file"]
            n_entries += 1
            n_items += len(spans)
            n_split += len(spans) > 1
            last_id = eid
        if unsegmented_only:
            first_new = conn.execute(
                "SELECT COALESCE(MAX(id), 0) FROM entry_items").fetchone()[0]
        conn.executemany(
            "INSERT INTO entry_items (entry_id, item_order, item_type,"
            " type_source, char_start, char_end, item_text)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)", item_rows)
        conn.executemany(
            "UPDATE entries SET primary_type = ?, n_items = ? WHERE id = ?",
            entry_updates)
        if unsegmented_only:
            # indexed batch by batch, so a run stopped part way leaves no
            # item outside the index (a re-run would not read it again)
            conn.execute(
                "INSERT INTO items_fts(rowid, item_text) SELECT id, item_text"
                " FROM entry_items WHERE id > ?", (first_new,))
        conn.commit()
        if not quiet:
            log(f"  items: {n_entries} entries, {n_items} items "
                f"({time.time() - t0:.0f}s)")
    if not unsegmented_only:
        # Populate the items FTS index from the freshly written table.
        conn.execute(
            "INSERT INTO items_fts(rowid, item_text) SELECT id, item_text"
            " FROM entry_items")
        conn.commit()
    return {"entries": n_entries, "items": n_items, "split_entries": n_split,
            "by_type": dict(type_counter)}


def build_vocab(conn: sqlite3.Connection, quiet: bool = False,
                min_freq: int = 2) -> int:
    """Build word_vocab from entry text (frequency + phonetic skeleton)."""
    conn.execute("DELETE FROM word_vocab")
    freq: Counter = Counter()
    last_id = 0
    while True:
        rows = conn.execute(
            "SELECT id, entry_text FROM entries WHERE id > ? ORDER BY id LIMIT ?",
            (last_id, BATCH)).fetchall()
        if not rows:
            break
        for r in rows:
            for w in _WORD_RE.findall(r["entry_text"] or ""):
                lw = w.lower()
                if len(lw) < 3 or lw in _VOCAB_STOP or lw.isdigit():
                    continue
                freq[lw] += 1
            last_id = r["id"]
    rows = [(w, n, skeleton(w)) for w, n in freq.items() if n >= min_freq]
    conn.executemany(
        "INSERT INTO word_vocab (word, freq, skeleton) VALUES (?, ?, ?)", rows)
    conn.commit()
    if not quiet:
        log(f"  vocab: {len(rows)} distinct words (freq>={min_freq})")
    return len(rows)


def enrich(conn: sqlite3.Connection, quiet: bool = False,
           unsegmented_only: bool = False) -> dict:
    """Run the full enrichment pass on an open connection, or with
    `unsegmented_only` segment only the entries that hold no items and write
    nothing else: no vocabulary, no themes, no `meta`, no PRAGMA optimize
    (which can write `sqlite_stat1`, and the planner reads that)."""
    ensure_schema(conn)
    if unsegmented_only:
        return build_items(conn, quiet, unsegmented_only=True)
    items = build_items(conn, quiet)
    vocab_n = build_vocab(conn, quiet)
    from .themes import tag_themes
    themes = tag_themes(conn, quiet)
    # items_built is the ACT count. It read as the entry count for as long as
    # the splitter was dead, which made a number that measured nothing; the
    # site quotes it, so entries_split ships beside it and lets any claim about
    # separated acts be stated as the count that supports it.
    conn.executemany(
        "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
        [("items_built", str(items["items"])),
         ("entries_split", str(items["split_entries"]))])
    conn.execute("PRAGMA optimize")
    conn.commit()
    return {**items, "vocab": vocab_n, **themes}


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create the enrichment tables/columns if an older DB lacks them."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(entries)")}
    if "primary_type" not in cols:
        conn.execute("ALTER TABLE entries ADD COLUMN primary_type TEXT")
    if "n_items" not in cols:
        conn.execute("ALTER TABLE entries ADD COLUMN n_items INTEGER")
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS entry_items ("
        " id INTEGER PRIMARY KEY,"
        " entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,"
        " item_order INTEGER NOT NULL, item_type TEXT NOT NULL,"
        " type_source TEXT NOT NULL, char_start INTEGER NOT NULL,"
        " char_end INTEGER NOT NULL, item_text TEXT NOT NULL,"
        " UNIQUE(entry_id, item_order));"
        "CREATE INDEX IF NOT EXISTS idx_items_entry ON entry_items(entry_id);"
        "CREATE INDEX IF NOT EXISTS idx_items_type ON entry_items(item_type);"
        "CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5("
        " item_text, content='entry_items', content_rowid='id',"
        " tokenize='porter unicode61');"
        "CREATE TABLE IF NOT EXISTS word_vocab ("
        " word TEXT PRIMARY KEY, freq INTEGER NOT NULL, skeleton TEXT NOT NULL);"
        "CREATE INDEX IF NOT EXISTS idx_vocab_skel ON word_vocab(skeleton);")
    conn.commit()


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.enrich", description=__doc__)
    ap.add_argument("db", help="path to a built corpus DB")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument(
        "--only-unsegmented", action="store_true",
        help="segment only the entries that hold no entry_items, deleting "
             "nothing; word_vocab, themes and meta are left as they are")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    conn.row_factory = sqlite3.Row
    t0 = time.time()
    stats = enrich(conn, args.quiet, unsegmented_only=args.only_unsegmented)
    conn.close()
    if not args.quiet and args.only_unsegmented:
        top = sorted(stats["by_type"].items(), key=lambda kv: -kv[1])[:8]
        log(f"Segmented {stats['entries']} entries that held no items in "
            f"{args.db} in {time.time() - t0:.0f}s: {stats['items']} items "
            f"({stats['split_entries']} entries hold more than one act); "
            "nothing else written")
        log("Top act types: " + ", ".join(f"{k}={v}" for k, v in top))
    elif not args.quiet:
        top = sorted(stats["by_type"].items(), key=lambda kv: -kv[1])[:8]
        log(f"Enriched {args.db} in {time.time() - t0:.0f}s: "
            f"{stats['entries']} entries -> {stats['items']} items "
            f"({stats['split_entries']} entries hold more than one act), "
            f"{stats['vocab']} vocab words")
        log("Top act types: " + ", ".join(f"{k}={v}" for k, v in top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
