"""Phase 0 migration: make the corpus source-agnostic.

Until now every entry was assumed to come from the reference edition, encoded
as a NOT-NULL ``entries.ref_url``. To add public-domain OCR sources (archive.org
calendars filling the post-1343 Patent Rolls gap, etc.) the schema must carry,
per entry:

    source       'ref' | 'ia' | 'uiowa' | 'hathitrust'   (where the text came from)
    source_url    the canonical, public, citable URL for ANY source
    source_ref    a human citation ref (volume + page/membrane), nullable

This renames the *concept* ``ref_url`` -> ``source_url`` (the column keeps its
NOT-NULL canonical-URL role, it's just no longer REF-specific) and adds
``source`` + ``source_ref``. Existing rows are all REF, so ``source`` defaults
to 'ref' and ``source_url`` inherits the old ``ref_url`` value unchanged — no
public URL, slug, or citation changes for any existing entry.

Atomic and idempotent: re-running is a no-op once migrated. SQLite >= 3.25
(RENAME COLUMN). Run against a copy first; etl.verify is the gate.

    python3 -m etl.migrate_multisource data/rolls.db

Two later migrations of a built corpus live here too: `--widen-sources` (a
fourth source in the entries CHECK, 2026-11-09) and `--update-trigger` (the
UPDATE trigger for both full-text indexes, 2026-12-15), which names its corpus.
"""
from __future__ import annotations

import argparse
import re
import sqlite3

from etl.db import connect as db_connect
import sys

VALID_SOURCES = ("ref", "ia", "uiowa", "hathitrust")

# The served corpus's entries table was built with CHECK (source IN
# ('ref','ia','uiowa')). On 9 November 2026 HathiTrust became the only open
# home of 59 volumes this corpus lacks, and a volume read from one of them can
# only be credited truthfully under a fourth value. SQLite cannot ALTER a
# CHECK; its documented procedure for a change that touches no stored row
# (lang_altertable.html, "make other kinds of table schema changes") is to
# rewrite the table's schema text under writable_schema, bump schema_version
# and run integrity_check. Only ever to WIDEN: a value is never dropped.
_SOURCE_CHECK = re.compile(r"CHECK\s*\(\s*source\s+IN\s*\(([^)]*)\)\s*\)", re.I)


def widen_source_check(conn: sqlite3.Connection, sources=VALID_SOURCES) -> dict:
    """Make the entries table's CHECK on `source` admit every value in `sources`.

    -> {"status": "widened" | "already" | "no-check", "was": [...], "now": [...]}.
    A table with no such CHECK (one built by `migrate` above, which adds the
    column without one) is left exactly as it is."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table'"
                       " AND name='entries'").fetchone()
    if not sql:
        raise SystemExit("no entries table — not a corpus DB")
    sql = sql[0]
    m = _SOURCE_CHECK.search(sql)
    if not m:
        return {"status": "no-check", "was": [], "now": []}
    was = [v.strip().strip("'\"") for v in m.group(1).split(",") if v.strip()]
    now = was + [s for s in sources if s not in was]
    if now == was:
        return {"status": "already", "was": was, "now": now}
    new_sql = (sql[:m.start(1)] + ",".join(f"'{v}'" for v in now) + sql[m.end(1):])
    level = conn.isolation_level
    conn.isolation_level = None          # the transaction below is ours to run
    try:
        conn.execute("BEGIN IMMEDIATE")
        version = conn.execute("PRAGMA schema_version").fetchone()[0]
        conn.execute("PRAGMA writable_schema=ON")
        conn.execute("UPDATE sqlite_master SET sql=? WHERE type='table'"
                     " AND name='entries'", (new_sql,))
        conn.execute(f"PRAGMA schema_version={int(version) + 1}")
        conn.execute("PRAGMA writable_schema=OFF")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.isolation_level = level
    ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
    if ok != "ok":
        raise SystemExit(f"integrity_check after widening the source CHECK: {ok}")
    return {"status": "widened", "was": was, "now": now}


def _cols(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def is_migrated(conn: sqlite3.Connection) -> bool:
    cols = _cols(conn, "entries")
    return {"source", "source_url", "source_ref"} <= cols


def migrate(conn: sqlite3.Connection) -> dict:
    cols = _cols(conn, "entries")
    if "entries" not in {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}:
        raise SystemExit("no entries table — not a corpus DB")
    if is_migrated(conn):
        return {"status": "already-migrated", "entries": _count(conn)}
    if "ref_url" not in cols and "source_url" not in cols:
        raise SystemExit("entries has neither ref_url nor source_url — unexpected schema")

    # SQLite runs each ALTER in the implicit txn; wrap explicitly so a failure
    # leaves the DB untouched.
    conn.execute("BEGIN")
    try:
        cols = _cols(conn, "entries")
        if "source_url" not in cols:                 # rename the concept
            conn.execute("ALTER TABLE entries RENAME COLUMN ref_url TO source_url")
        if "source" not in cols:
            conn.execute(
                "ALTER TABLE entries ADD COLUMN source TEXT NOT NULL DEFAULT 'ref'")
        if "source_ref" not in cols:
            conn.execute("ALTER TABLE entries ADD COLUMN source_ref TEXT")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    # index for per-source filtering ("chancery only", "this source only")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_source ON entries(source)")
    conn.commit()
    return {"status": "migrated", "entries": _count(conn),
            "ref": conn.execute("SELECT COUNT(*) FROM entries WHERE source='ref'"
                                ).fetchone()[0]}


def _count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.migrate_multisource", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db", nargs="?", default=None)
    ap.add_argument("--widen-sources", action="store_true",
                    help="let entries.source admit every VALID_SOURCES value")
    ap.add_argument("--update-trigger", action="store_true",
                    help="give the corpus db/schema_sqlite.sql's UPDATE"
                         " trigger for both full-text indexes (entries_au);"
                         " refused where either index fails FTS5's rank-1"
                         " check")
    args = ap.parse_args(argv)
    if args.update_trigger:
        if args.db is None or args.widen_sources:
            ap.error("--update-trigger writes the corpus it is given, alone:"
                     " name the corpus and no other mode")
        return add_update_trigger(args.db)
    db = args.db or "data/rolls.db"
    conn = db_connect(db)
    try:
        res = widen_source_check(conn) if args.widen_sources else migrate(conn)
    finally:
        conn.close()
    print(f"{db}: {res}")
    return 0


def add_update_trigger(path: str) -> int:
    """Write the schema's `entries_au` into a corpus built before it: one
    CREATE TRIGGER. Refused (exit 1, nothing written) where either full-text
    index is not in step with `entries`: the trigger deletes the text a row
    holds now, so a stale row would lose tokens it never had (rebuild the
    index first, as etl.verify says). The revert is `DROP TRIGGER
    entries_au`, which no stored row notices.

    The review of #563 (2026-12-15) found this asking only whether each
    trigram row's size matched its text's length, and adding the trigger,
    exit 0, over a text rewritten to the same length (Hull to Bath) and over
    entries_fts alone out of step. So both indexes are asked by FTS5's own
    rank-1 check (`etl.verify.check_the_full_text_indexes_hold_their_text`:
    every token, every row's size, the totals; about 2 minutes on the served
    corpus), the cheap size test first; an empty (trimmed) index, which the
    gate only warns of, refuses too. All of it inside ONE `BEGIN IMMEDIATE`
    with the CREATE, so no writer can move a row between the check and the
    trigger; a corpus path that is not there is refused before SQLite would
    create an empty file there."""
    import os

    from etl.db import ensure_full_text_update_trigger
    from etl.verify import (PASS, Checks,
                            check_the_full_text_indexes_hold_their_text,
                            trigram_rows_out_of_step)
    if not os.path.exists(path):
        print(f"{path}: refused, no such corpus; nothing written",
              file=sys.stderr)
        return 1
    conn = db_connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        n, stale = trigram_rows_out_of_step(conn)
        if stale:
            conn.rollback()
            print(f"{path}: refused, {len(stale):,} of {n:,} entries_trgm rows"
                  f" hold another length (first: id {stale[0]}); nothing"
                  " written", file=sys.stderr)
            return 1
        ck = Checks()
        check_the_full_text_indexes_hold_their_text(conn, ck)
        bad = [(name, detail) for status, name, detail in ck.results
               if status != PASS]
        if bad:
            conn.rollback()
            print(f"{path}: refused, not every index is in step"
                  f" ({bad[0][0]}: {bad[0][1]}); nothing written",
                  file=sys.stderr)
            return 1
        res = ensure_full_text_update_trigger(conn)
        conn.commit()
    except ValueError as e:
        conn.rollback()
        print(f"{path}: refused, {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    print(f"{path}: entries_au {res} (both indexes in step by FTS5's rank-1"
          f" check; {n:,} trigram rows read)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
