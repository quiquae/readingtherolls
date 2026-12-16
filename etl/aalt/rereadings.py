"""One printed page read twice: both readings kept, and the pair marked.

`etl.aalt.pickscan --db` found 28 pairs of ingested volumes that are two scans
of one printed book, and proposed retiring the poorer scan of each. Asked on
2026-08-06, the owner refused that and settled the rule this pass carries out:

    "if something is copied twice, we want to have BOTH copies, but when
    viewing maybe we collapse or add link or show they are copies somehow (OK
    to indicate but NOT to fully delete/erase)"

So nothing is deleted. The corpus is a record of what was read, and erasing a
reading makes it a worse record, not a better one: the two scans disagree
word by word, and which of them lost a word is exactly the sort of thing a
reader of a machine-read corpus needs to be able to see. What this pass writes
is the marking that lets a page collapse the pair when it is showing writs and
open it when it is showing readings.

Two things that look alike are being kept apart here, and only one of them is
ours.

* The same printed page read twice by two scanners is an artefact of OUR
  pipeline. It is not a fact about the rolls, so a reader counting acts should
  not be shown it twice. That is what this pass marks.
* The same writ genuinely enrolled twice by the chancery is a fact ABOUT the
  rolls, and showing it is part of why this site exists. `etl.entrylinks`
  judges and publishes those, and this pass must not swallow any: `align`
  spends each counterpart once, so a writ the scan read twice and its twin
  read once leaves one reading unpaired and standing on its own.

Why its own table and not a row in `entry_links`. Three measured reasons, none
of them taste:

1. `entry_links` means "these are two different acts, related". `web/app.py`
   reads every row of it, with no filter on kind, into an entry page's
   "related enrolments" block and into `/api/entry/<slug>`. Ninety thousand
   re-readings in that table would tell readers on tens of thousands of pages
   that a second act exists, which is the exact harm `etl.entrylinks` was
   written to prevent: "worse than no link at all, because they promise a
   second act and deliver the same one".
2. Its `kind` column carries a CHECK naming seven kinds (etl/duplicates.py),
   and none of them is this. Widening it means editing a module this pass does
   not own.
3. `etl.entrylinks.judge_repetitions` takes rows of a repetition kind that it
   judges to be two scans of one book straight back OUT of `entry_links` and
   into its review CSV, on purpose. A row put there would not survive its next
   run.

The column names are not free either: `entry_id` and `other_id` are what
`etl.db.PARENT_OF` knows point at entries, so this table joins the shared
orphan sweep (`etl.db.prune_orphans`) automatically and a rebuild cannot leave
it dangling.

    python3 -m etl.aalt.rereadings data/rolls.db.work --dry-run
    python3 -m etl.aalt.rereadings data/rolls.db.work

Acts only on the rows a human has settled to `connect` in
`data/aalt/scan_duplicates.csv`, and refuses a row still marked `proposed`,
because a machine's own proposal is not a decision. Idempotent: the pass owns
its marks and rebuilds them, and the only DELETE in this module is of those
marks, never of a reading. Work on a copy, as with every pass that writes.
"""
from __future__ import annotations

import argparse
import collections
import os
import sqlite3
import sys

from etl.aalt.pickscan import (STATUS_CONNECT, STATUS_PROPOSED, align,
                               catalogue, read_decisions)
from etl.db import connect as db_connect, table_exists
# The tiers this project already grades an identification with, from the module
# that owns them. A machine pass may write the two below "confirmed" and no
# more, and this one is never more sure than "probable".
from etl.kinship import MACHINE_TIERS

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DECISIONS = os.path.join(ROOT, "data", "aalt", "scan_duplicates.csv")

BUILT_BY = "aalt.rereadings"
METHOD = "rarest_word_alignment"
CONFIDENCE = MACHINE_TIERS[-1]

# entry_id is the reading kept and other_id the alternate, which is the one
# thing this table says that `entry_links` never does: its pairs are unordered
# and stored smallest id first, because there neither entry supersedes the
# other. Here one of them is the fuller reading (`pickscan.choose`), and a page
# that collapses the pair has to know which one to show.
#
# UNIQUE(other_id) is the invariant that keeps counting honest: an alternate
# reading has exactly one primary, so the writs held are the entries that are
# nobody's alternate, and no entry can be subtracted twice.
_SCHEMA = """
    CREATE TABLE IF NOT EXISTS entry_rereadings (
      id           INTEGER PRIMARY KEY,
      entry_id     INTEGER NOT NULL REFERENCES entries(id),  -- reading kept
      other_id     INTEGER NOT NULL REFERENCES entries(id),  -- second reading
      agreement    REAL,      -- pickscan.agreement, 0..1 on distinctive words
      method       TEXT,      -- how the pair was found
      confidence   TEXT,      -- machine tier: possible | probable
      note         TEXT,      -- why this pair is one writ, in a reader's words
      built_by     TEXT NOT NULL,   -- the pass that owns the row
      CHECK (entry_id <> other_id),
      UNIQUE (other_id)
    );
    CREATE INDEX IF NOT EXISTS idx_entry_rereadings_e
      ON entry_rereadings(entry_id);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)


def decided(rows: list) -> tuple:
    """The rows a human settled to connect, and a tally of the rest.

    The machine proposes and the human disposes. A row still marked `proposed`
    is this project's own machinery talking to itself, and acting on it would
    turn the decisions file into a record of a decision nobody took."""
    ready, skipped = [], collections.Counter()
    for r in rows:
        status = (r.get("status") or STATUS_PROPOSED).strip()
        if not (r.get("over") or "").strip():
            skipped["scans nothing was proposed about (they are the keepers)"] += 1
        elif status == STATUS_CONNECT:
            ready.append(r)
        elif status == STATUS_PROPOSED:
            skipped["still proposed, so no human has ruled on them"] += 1
        else:
            skipped[f"settled as '{status}', which is not this pass's to act on"] += 1
    return ready, skipped


def volume_id(conn: sqlite3.Connection, code: str):
    row = conn.execute("SELECT id FROM volumes WHERE volume_code = ?",
                       (code,)).fetchone()
    return row[0] if row else None


def readings_of(conn: sqlite3.Connection, vid: int) -> list:
    """One volume's entries in the shape `align` reads, ordered as the ingest
    wrote them, which is the order of the printed book. Undated entries come
    too: the alignment never asks the date, and a writ whose date one scanner
    lost is still the same writ."""
    return catalogue(conn.execute(
        "SELECT id, entry_text FROM entries WHERE volume_id = ? ORDER BY id",
        (vid,)))


def pair_up(conn: sqlite3.Connection, row: dict) -> dict:
    """One decided row read against the corpus: which writs the two scans both
    hold, and which the alternate holds alone.

    The alternate is spent against the keeper and not the other way round, so
    what is left over is what retiring it would have destroyed. Those entries
    are already where they belong and stay exactly as they are: this pass
    moves nothing."""
    alt_code, kept_code = row["identifier"], row["over"]
    alt, kept = volume_id(conn, alt_code), volume_id(conn, kept_code)
    if alt is None or kept is None:
        missing = alt_code if alt is None else kept_code
        return {"alternate": alt_code, "kept": kept_code, "pairs": [],
                "read": 0, "alone": 0,
                "refused": f"no volume {missing} in this corpus"}
    a, b = readings_of(conn, alt), readings_of(conn, kept)
    pairs = align(a, b)
    return {"alternate": alt_code, "kept": kept_code, "pairs": pairs,
            "read": len(a), "alone": len(a) - len(pairs), "refused": ""}


def plan(conn: sqlite3.Connection, rows: list, quiet: bool = False) -> list:
    """Every decided pair of scans, read against the corpus and reported.

    Reads only. What it returns is what `apply` would write, so `--dry-run` and
    a real run agree by construction rather than by a second implementation."""
    out = []
    for row in rows:
        got = pair_up(conn, row)
        out.append(got)
        if not quiet:
            if got["refused"]:
                print(f"  refused {got['alternate']}: {got['refused']}",
                      file=sys.stderr)
            else:
                print(f"  {got['alternate']}: {len(got['pairs']):,} of"
                      f" {got['read']:,} readings are also in {got['kept']},"
                      f" {got['alone']:,} are held by this scan alone",
                      file=sys.stderr)
    return out


def _note(kept: str, alternate: str) -> str:
    """What a page can say about this pair, in a reader's words. Built once per
    pair of scans and shared by every row of it."""
    return (f"The same printed writ read by two scans of one book:"
            f" {kept} is the fuller reading of it and {alternate} the second."
            f" Both readings are held; neither supersedes the other's text.")


def apply(conn: sqlite3.Connection, plans: list, quiet: bool = False) -> int:
    """Write the marks, replacing this pass's own and nothing else.

    Idempotent by ownership, the way every other pass in this pipeline is: the
    rows carrying `built_by` go and are written again, so a second run marks
    the same writs once. No entry, and no other layer's row, is touched."""
    ensure_schema(conn)
    marks = []
    for got in plans:
        if got["refused"]:
            continue
        note = _note(got["kept"], got["alternate"])
        marks.extend((kept_id, alt_id, round(score, 4), METHOD, CONFIDENCE,
                      note, BUILT_BY)
                     for alt_id, kept_id, score in got["pairs"])
    conn.execute("DELETE FROM entry_rereadings WHERE built_by = ?", (BUILT_BY,))
    conn.executemany(
        "INSERT INTO entry_rereadings (entry_id, other_id, agreement, method,"
        " confidence, note, built_by) VALUES (?,?,?,?,?,?,?)", marks)
    conn.commit()
    if not quiet:
        print(f"[rereadings] {len(marks):,} second readings marked",
              file=sys.stderr)
    return len(marks)


def counts(conn: sqlite3.Connection, source: str | None = None) -> dict:
    """The two numbers this corpus can state, and what each one means.

    `readings` is every row in `entries`: what our scanners read off the
    printed pages, which is what the database is a record of. Nothing has ever
    been subtracted from it here.

    `writs` is the readings that are nobody's second reading. It answers "how
    many acts", which is what a reader means when they ask how large the
    corpus is, and it is the number a view that collapses a marked pair will
    show.

    Neither is wrong and they contradict nothing: one counts readings, the
    other counts what was read. Both are counted live off the corpus rather
    than stamped anywhere, because a stored count outlives the data it was
    taken from, which this project has watched happen.

    `source` narrows both to one textual source, and on this corpus that is
    not a detail. The reference transcription is held deliberately beside our
    own machine reading of the same printed books, and `pickscan` never calls
    two sources a duplicate, because comparing them is the point of holding
    both. So this pass marks nothing across sources, and the whole-corpus
    `writs` still counts a REF reading and an OCR reading of one act as two.
    The public corpus is the REF-stripped one (etl.slim_db), where that does
    not arise: 'ia' is the pair of numbers the site can quote."""
    where = " WHERE e.source = ?" if source else ""
    args = (source,) if source else ()
    readings = conn.execute(
        f"SELECT COUNT(*) FROM entries e{where}", args).fetchone()[0]
    if not table_exists(conn, "entry_rereadings"):
        return {"readings": readings, "writs": readings, "second_readings": 0}
    writs = conn.execute(
        f"SELECT COUNT(*) FROM entries e{where}"
        f"{' AND' if where else ' WHERE'} NOT EXISTS (SELECT 1 FROM"
        f" entry_rereadings r WHERE r.other_id = e.id)", args).fetchone()[0]
    return {"readings": readings, "writs": writs,
            "second_readings": readings - writs}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.aalt.rereadings", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db_path")
    ap.add_argument("--decisions", default=DECISIONS,
                    help="the scan decisions file to read (never written)")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the plan and write nothing")
    ap.add_argument("--source", default="ia",
                    help="which source's numbers to report alongside the whole"
                         " corpus (the public corpus is 'ia')")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if not os.path.exists(args.db_path):
        print(f"DB not found: {args.db_path}", file=sys.stderr)
        return 2

    rows, _extra = read_decisions(args.decisions)
    ready, skipped = decided(rows)
    print(f"[rereadings] {len(ready)} of {len(rows)} rows in"
          f" {os.path.basename(args.decisions)} are a human's instruction to"
          f" connect two scans", file=sys.stderr)
    for why, n in skipped.most_common():
        print(f"             {n:>4}  {why}", file=sys.stderr)
    if not ready:
        print("[rereadings] nothing to act on, and nothing has been written",
              file=sys.stderr)
        return 0

    # Opened read-only for a dry run, so the plan CANNOT write even by
    # accident, and read-write only when there is something to write.
    conn = db_connect(args.db_path, readonly=args.dry_run)
    try:
        before = counts(conn)
        plans = plan(conn, ready, quiet=args.quiet)
        if args.dry_run:
            would = sum(len(p["pairs"]) for p in plans)
            print(f"[rereadings] would mark {would:,} second readings;"
                  f" {before['readings']:,} readings held would stand for"
                  f" {before['readings'] - would:,} distinct writs."
                  f" Nothing was written", file=sys.stderr)
            return 0
        apply(conn, plans, quiet=args.quiet)
        after, public = counts(conn), counts(conn, args.source)
        if after["readings"] != before["readings"]:
            print(f"[rereadings] REFUSED: the corpus changed size,"
                  f" {before['readings']:,} -> {after['readings']:,}",
                  file=sys.stderr)
            return 1
        print(f"[rereadings] whole corpus: {after['readings']:,} readings held,"
              f" {after['writs']:,} distinct writs", file=sys.stderr)
        print(f"[rereadings] source '{args.source}':"
              f" {public['readings']:,} readings held,"
              f" {public['writs']:,} distinct writs", file=sys.stderr)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
