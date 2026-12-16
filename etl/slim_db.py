"""Produce a deploy-sized copy of the corpus DB for free hosting.

The full ``data/rolls.db`` is ~720 MB, but only ~90 MB is actual content — the
bulk is search indexes, dominated by the character-**trigram** fuzzy index
(``entries_trgm``). Free hosts (HF Spaces, Render) sleep when idle and
re-download the whole DB on wake, so a 720 MB file means a 1–3 min cold start
(the thing that made earlier free-hosting attempts feel broken).

This writes a slim COPY that:
  * clears the ``entries_trgm`` index via FTS5 ``'delete-all'`` — the table is
    kept, so the app's fuzzy-search path still executes without error, it simply
    finds nothing. Exact search, stemmed FTS (``entries_fts``), and the phonetic
    "also try" suggestions are all unaffected.
  * ``VACUUM``s to reclaim the freed pages.

The source DB is never modified. The slim DB is read-only in deployment, so the
index stays empty. To restore fuzzy search on the full DB at any time:

    INSERT INTO entries_trgm(entries_trgm) VALUES('rebuild');

Usage:
    python3 -m etl.slim_db data/rolls.db --out data/rolls_slim.db
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3

from etl.db import connect as db_connect, entry_refs
import sys

# External-content FTS5 indexes that are large and non-essential for a public
# demo. Each is cleared with 'delete-all' (rebuildable later) — NOT dropped, so
# the app never hits a missing table.
TRIM_INDEXES = ("entries_trgm",)

# The external-content full-text indexes a strip rebuilds from what it keeps.
# entries_trgm was missing from this list until 2026-12-15, and the public
# build is a strip with --keep-indexes, so the trigram index was never rebuilt
# while entries_fts was: 8,014 served rows stood in it with a text they no
# longer had (docs/review/2026-12-15-the-trigram-index-out-of-step.md). A
# trimmed index is cleared after the strip, so rebuilding it first is wasted
# time on a cold-start host and nothing worse.
REBUILT_AFTER_A_STRIP = ("entries_fts", "entries_trgm", "items_fts")

# The textual sources the public build removes, and therefore the sources no
# reader of readingtherolls.com ever sees. `ref` is the reference edition's
# transcription: the printed volumes behind it are Victorian and Edwardian
# government publications long out of Crown copyright, but somebody's
# transcription of one is theirs, so the public corpus is built without it
# (`etl.slim_db --strip-source ref`, docs/DEPLOYMENT.md, docs/ARCHITECTURE.md).
#
# It is a constant because it is not only a deploy flag: it decides what
# COUNTS. A year this corpus holds in stripped text alone is a year the site
# cannot show, so a coverage measure that counts it reports work that no
# reader can reach — and worse, tells the project to stop looking for a scan.
# `etl.aalt.gapfill.years_held` reads this. Add a source here and the gap
# report follows, rather than the two drifting apart.
PUBLIC_STRIPPED_SOURCES = ("ref",)


def _file_mb(path: str) -> float:
    return os.path.getsize(path) / 1e6


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name=? LIMIT 1", (name,)).fetchone() is not None


def strip_source(conn: sqlite3.Connection, source: str, quiet: bool = False) -> dict:
    """Remove every entry of one textual source and all data derived only from
    it, leaving a corpus that stands on the remaining sources alone (e.g. a
    public-domain-only deployment: ``strip_source(conn, 'ref')``).

    Deterministic and schema-discovered: entry-referencing rows go with their
    entries, volumes empty afterwards go, persons and locations left with no
    entries go (their remaining references purged via the shared person-ref
    walk), external-content FTS indexes are rebuilt, and the ``meta`` counts
    are recomputed so the site never reports the stripped corpus's numbers.
    """
    from etl.people import _person_refs, recount

    log = (lambda *_: None) if quiet else print
    stats = {}
    stats["entries_removed"] = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE source=?", (source,)).fetchone()[0]
    for table, col in entry_refs(conn):
        cur = conn.execute(
            f"DELETE FROM {table} WHERE {col} IN"
            f" (SELECT id FROM entries WHERE source=?)", (source,))
        if cur.rowcount:
            log(f"  {table}: -{cur.rowcount}")
    conn.execute("DELETE FROM entries WHERE source=?", (source,))

    cur = conn.execute("DELETE FROM volumes WHERE id NOT IN"
                       " (SELECT DISTINCT volume_id FROM entries)")
    log(f"  volumes: -{cur.rowcount}")

    # Persons whose every appearance was in the stripped source: recount from
    # the surviving entry_persons, then remove zero-entry rows and every
    # reference to them (schema-discovered, so no table is ever forgotten).
    recount(conn)
    doomed = [r[0] for r in conn.execute(
        "SELECT id FROM persons WHERE entry_count = 0")]
    if doomed:
        conn.execute("CREATE TEMP TABLE doomed_persons (id INTEGER PRIMARY KEY)")
        conn.executemany("INSERT INTO doomed_persons VALUES (?)",
                         [(i,) for i in doomed])
        for table, col in _person_refs(conn):
            conn.execute(f"DELETE FROM {table} WHERE {col} IN"
                         f" (SELECT id FROM doomed_persons)")
        conn.execute("DELETE FROM persons WHERE id IN (SELECT id FROM doomed_persons)")
        conn.execute("DROP TABLE doomed_persons")
    log(f"  persons: -{len(doomed)}")
    stats["persons_removed"] = len(doomed)
    # The persons' folds (etl.precompute.PERSON_FOLDS) are written before the
    # strip, and every delete above withdrew their stamp (its triggers), so
    # the public build would serve a search that folds every candidate:
    # written again from the persons left, as the totals below are.
    if _table_exists(conn, "person_folds"):
        from etl.precompute import write_person_folds
        stats["person_folds"] = write_person_folds(conn)
        log(f"  person folds: {stats['person_folds']:,} written again")
    # And the subjects' counts (etl.precompute.SUBJECT_FACTS), for the same
    # reason: the deletes above withdrew their stamp, and the public build
    # would count every subject live on each worker's first subject page.
    if _table_exists(conn, "subject_facts"):
        from etl.precompute import write_subject_facts
        stats["subject_facts"] = write_subject_facts(conn)
        log(f"  subject counts: {stats['subject_facts']:,} written again")

    cur = conn.execute(
        "DELETE FROM locations WHERE id NOT IN (SELECT location_id FROM entries"
        " WHERE location_id IS NOT NULL) AND id NOT IN"
        " (SELECT location_id FROM entry_places)")
    conn.execute("DELETE FROM location_variants WHERE location_id NOT IN"
                 " (SELECT id FROM locations)")
    log(f"  locations: -{cur.rowcount}")

    for fts in REBUILT_AFTER_A_STRIP:
        if _table_exists(conn, fts):
            conn.execute(f"INSERT INTO {fts}({fts}) VALUES('rebuild')")
            log(f"  rebuilt: {fts}")

    # Every stored total must describe THIS corpus, not the one it was copied
    # from. `recount` above catches persons; volumes and places were missed,
    # so the public build advertised counts that still included the source it
    # had just stripped: Westminster's button offered 215,759 entries and the
    # search behind it returned 180,632, and 1,380 of 2,361 places were out.
    # The full corpus was correct throughout, which is why this survived: it
    # is only wrong in the strip, and only the strip is served.
    from etl.db import recount_stored_totals, stamp_corpus
    recount_stored_totals(conn, quiet=quiet)
    n = int(stamp_corpus(conn)["entry_count"])
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?,?)",
                 ("corpus", f"no-{source}"))
    conn.commit()
    stats["entries_left"] = n
    return stats


def slim(src: str, out: str, indexes=TRIM_INDEXES, quiet: bool = False,
         strip_sources: tuple = ()) -> dict:
    if os.path.abspath(src) == os.path.abspath(out):
        raise SystemExit("--out must differ from the source (the source is never modified)")
    log = (lambda *_: None) if quiet else print

    before = _file_mb(src)
    log(f"copying {src} ({before:.0f} MB) -> {out}")
    shutil.copyfile(src, out)

    conn = db_connect(out)
    try:
        stripped = {}
        for s in strip_sources:
            log(f"stripping source '{s}'…")
            stripped[s] = strip_source(conn, s, quiet=quiet)
        trimmed = []
        for ix in indexes:
            if _table_exists(conn, ix):
                # 'delete-all' resets an external-content/contentless FTS5 index
                conn.execute(f"INSERT INTO {ix}({ix}) VALUES('delete-all')")
                trimmed.append(ix)
                log(f"  cleared index: {ix}")
            else:
                log(f"  (skip, absent: {ix})")
        conn.commit()
        log("VACUUM…")
        conn.execute("VACUUM")
        conn.commit()

        # sanity: core search + a row fetch must still work on the slim DB
        checks = _sanity(conn)
    finally:
        conn.close()

    # The federation layer counts attestations and assertions per person, so it
    # describes whichever corpus it was built against. Stripping a source
    # deletes entries under it and leaves those counts describing the corpus
    # this one came FROM: 1,558,250 attestations against 1,056,482 person
    # links, which is three of etl.verify's checks failing at once. It rebuilds
    # from a path rather than a connection, so it runs here, after the strip
    # has closed the file.
    if strip_sources:
        from etl.federate import build as federate_build
        federate_build(out, quiet=quiet)

    after = _file_mb(out)
    res = {"before_mb": round(before), "after_mb": round(after),
           "saved_mb": round(before - after),
           "pct": round(100 * (before - after) / before) if before else 0,
           "trimmed": trimmed, "stripped": stripped, **checks}
    log(f"\nslim DB: {res['before_mb']} MB -> {res['after_mb']} MB "
        f"(−{res['saved_mb']} MB, −{res['pct']}%)")
    log(f"sanity: {checks}")
    return res


def _sanity(conn: sqlite3.Connection) -> dict:
    """Confirm the slim DB still serves the primary search + entry reads."""
    out = {}
    try:
        out["entries"] = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    except sqlite3.Error as e:
        out["entries"] = f"ERR {e}"
    try:  # stemmed FTS must still return hits (this is the main search path)
        out["fts_hits"] = conn.execute(
            "SELECT COUNT(*) FROM entries_fts WHERE entries_fts MATCH 'king'"
        ).fetchone()[0]
    except sqlite3.Error as e:
        out["fts_hits"] = f"ERR {e}"
    try:  # the trigram table must still be QUERYABLE (just empty)
        out["trgm_hits"] = conn.execute(
            "SELECT COUNT(*) FROM entries_trgm WHERE entries_trgm MATCH 'kyng'"
        ).fetchone()[0]
    except sqlite3.Error as e:
        out["trgm_hits"] = f"ERR {e}"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.slim_db", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", nargs="?", default="data/rolls.db")
    ap.add_argument("--out", default="data/rolls_slim.db")
    ap.add_argument("--strip-source", action="append", default=[],
                    help="remove this textual source and everything derived"
                         " only from it (repeatable; e.g. --strip-source ref"
                         " for a public-domain-only deployment)")
    ap.add_argument("--keep-indexes", action="store_true",
                    help="keep the fuzzy trigram index (serving from a real"
                         " disk, not a cold-start free host)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    res = slim(args.src, args.out, quiet=args.quiet,
               indexes=() if args.keep_indexes else TRIM_INDEXES,
               strip_sources=tuple(args.strip_source))
    if not args.quiet:
        print(f"Done: {res}")
        print(f"Deploy {args.out} as data/rolls.db on the host.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
