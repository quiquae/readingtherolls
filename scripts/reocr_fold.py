"""Fold the re-OCR improvements in -- but write every original somewhere
recoverable FIRST, and prove it round-trips, before a single reading is
touched.

WHY THIS EXISTS. On 2026-09-23 a pass rewrote 12,681 readings of
`entries.entry_text` in place. Putting it back cost a day and, even so, up to
322 of them have no original recorded anywhere -- three other database
builds were compared against the audit trail and all three disagreed with
the served corpus on the same 322 rows (scripts/restore_entry_text.py).
`scripts/reocr_align.py` found 855 re-OCR readings that measurably improve on
the corpus's own text without changing which entries exist, but folding
those in edits the same column the same way. This module is the precondition
that pass did not have: a ledger that holds the original verbatim, keyed by
the slug (survives a rebuild, the same durability rule as `entry_furniture`
and the decision ledgers under data/aalt/), checked byte-for-byte against the
live corpus before anything is written, and checked again immediately after.

THE THREE STEPS, always against an explicit --db (never the default: a pass
that writes must say where):

    python3 scripts/reocr_fold.py --db <path> --write-ledger
    python3 scripts/reocr_fold.py --db <path> --prove-roundtrip
    python3 scripts/reocr_fold.py --db <path> --apply

and the fourth, which is why the other three are worth anything:

    python3 scripts/reocr_fold.py --db <path> --revert

A store of originals nobody can restore from is not a recoverable store.
2026-09-23 had the originals -- in an audit trail -- and recovering from it
still had to be invented after the fact, against three database builds that
disagreed with each other. `--revert` is that path written and tested up
front, so the cost of being wrong about all 855 readings is one command.

`--write-ledger` only ever adds rows for entry_ids not already in the ledger
(data/aalt/reocr_fold.csv): a careless re-run must not repeat 2026-09-23's
other mistake, where a moved audit file caused a second run to overwrite the
first one's record. `--apply` proves the round trip itself, on every call,
for every row it is about to touch -- it does not trust that
`--prove-roundtrip` was run first, or that nothing has changed since.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sqlite3
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl.db import connect                                        # noqa: E402
from etl.db import FULL_TEXT_INDEXES, full_text_kept               # noqa: E402
from etl.textnorm import text_hash                                # noqa: E402
from scripts.ocr_failure_kinds import english_vocab                # noqa: E402
from scripts.reocr_align import BETTER, PROPOSALS, better_pairs    # noqa: E402
from scripts.reocr_is_it_better import proposal as load_proposal   # noqa: E402

LEDGER = os.path.join(ROOT, "data", "aalt", "reocr_fold.csv")
DECIDED_BY = "claude-sonnet-5"
FIELDS = ["entry_id", "slug", "volume_code", "original_text",
          "original_sha256", "new_text", "score_before", "score_after",
          "roundtrip_proven", "status", "decided_by", "created_at", "note"]


def sha256_of(text: str) -> str:
    """Exact-content hash, deliberately not etl.textnorm.text_hash: that one
    lowercases and collapses whitespace for dedupe, so two texts that differ
    only in case or spacing would hash equal. Recoverability means byte for
    byte, and the ledger's own full-text column is the primary proof; this
    is a fast integrity check on top of it (catches CSV mangling, truncation,
    encoding damage) rather than the proof itself."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def capture(conn: sqlite3.Connection, vocab: set, volumes=None) -> list:
    """Every 'better' pair from scripts.reocr_align.better_pairs, as fresh
    ledger rows with status='proposed'. Nothing is written to entries here."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = []
    for v in (volumes if volumes is not None else BETTER):
        path = os.path.join(PROPOSALS, v + ".jsonl")
        if not os.path.exists(path):
            continue
        proposed = load_proposal(path)
        rows = conn.execute(
            "SELECT id, slug, entry_text FROM entries"
            " WHERE source_url LIKE ? ORDER BY entry_order",
            (f"%{v}%",)).fetchall()
        pairs, _counts = better_pairs(rows, proposed, vocab)
        for r in pairs:
            out.append({
                "entry_id": r["entry_id"], "slug": r["slug"],
                "volume_code": v, "original_text": r["original_text"],
                "original_sha256": sha256_of(r["original_text"]),
                "new_text": r["new_text"], "score_before": r["score_before"],
                "score_after": r["score_after"], "roundtrip_proven": False,
                "status": "proposed", "decided_by": DECIDED_BY,
                "created_at": now,
                "note": f"aligned from data/nightly/reocr/{v}.jsonl",
            })
    return out


def merge_new_candidates(existing: list, fresh: list) -> list:
    """Existing rows are never overwritten by a re-capture -- only entry_ids
    genuinely new to the ledger are appended -- so a careless re-run cannot
    demote a row that has already moved past 'proposed'."""
    seen = {r["entry_id"] for r in existing}
    return existing + [r for r in fresh if r["entry_id"] not in seen]


def withdraw_no_longer_proposed(existing: list, fresh: list) -> list:
    """Mark -- and hand back -- every still-`proposed` ledger row the current
    verdict no longer proposes. Mutates in place; returns what it withdrew.

    WHY, measured 2026-09-28. `merge_new_candidates` above only ever ADDS, on
    purpose: a careless re-capture must not demote a row that has moved past
    'proposed'. But that leaves the other half of the job undone. When
    `scripts/reocr_align.py` gained its run-on guard, the verdict fell from
    855 readings to 779, and the 76 it now refuses stayed in this ledger at
    status='proposed' with nothing anywhere saying they were no longer
    proposed by anything. `--apply` would have folded all 76 in, and each one
    duplicates the act its neighbour already holds.

    An `acted` row is never touched, however stale: it is live in the corpus,
    so flipping it to 'withdrawn' would make the ledger claim a fold is not
    applied when it is. Those are reported and left alone -- the only
    sanctioned way back out of an applied row is --revert.
    """
    fresh_ids = {r["entry_id"] for r in fresh}
    withdrawn = []
    for row in existing:
        if row["entry_id"] not in fresh_ids and row["status"] == "proposed":
            row["status"] = "withdrawn"
            withdrawn.append(row)
    return withdrawn


def write_ledger(rows: list, path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def read_ledger(path: str) -> list:
    with open(path, newline="", encoding="utf-8") as fh:
        out = []
        for r in csv.DictReader(fh):
            r["entry_id"] = int(r["entry_id"])
            r["score_before"] = float(r["score_before"]) if r["score_before"] else None
            r["score_after"] = float(r["score_after"]) if r["score_after"] else None
            r["roundtrip_proven"] = str(r.get("roundtrip_proven")).lower() == "true"
            out.append(r)
        return out


def prove_roundtrip(conn: sqlite3.Connection, ledger_rows: list) -> tuple:
    """For every row, the ledger's captured original must equal -- exactly,
    and by hash -- what the live corpus holds RIGHT NOW for that slug. A slug
    that no longer exists, or whose text has moved since capture, fails: no
    row is ever touched on a guess."""
    proven, failed = [], []
    for row in ledger_rows:
        found = conn.execute("SELECT entry_text FROM entries WHERE slug=?",
                             (row["slug"],)).fetchone()
        live = found["entry_text"] if found else None
        if (live is not None and live == row["original_text"]
                and sha256_of(live) == row["original_sha256"]):
            proven.append(row)
        else:
            failed.append(row)
    return proven, failed


def _swapped_by_hand(conn: sqlite3.Connection) -> list:
    """The full-text indexes no UPDATE trigger on `entries` keeps, which a
    rewrite of a text must swap itself (etl.db.full_text_kept)."""
    kept = full_text_kept(conn, "update")
    return [t for t in FULL_TEXT_INDEXES if t not in kept]


def apply_fold(conn: sqlite3.Connection, ledger_rows: list) -> dict:
    """Prove the round trip itself -- every call, every row -- then write
    only the proven rows, inside one transaction, keeping entries_fts and
    entries_trgm in step: by the schema's AFTER UPDATE trigger (`entries_au`)
    where the corpus has it, and by hand for each index it does not keep (a
    corpus without it, as every corpus was until 2026-12-15, is left stale
    by an UPDATE that skips this; one with it would have every token deleted
    twice by a swap by hand as well). Reads every applied row back afterward
    and confirms it holds exactly the proposed text -- the one check
    2026-09-23 did not have."""
    proven, refused = prove_roundtrip(conn, ledger_rows)
    applied = []
    cur = conn.cursor()
    # the write lock before the ask (_swapped_by_hand): a trigger another
    # connection adds after it would swap every row a second time (the
    # review of #563, 2026-12-15)
    cur.execute("BEGIN IMMEDIATE")
    try:
        by_hand = _swapped_by_hand(conn)
        for row in proven:
            new_hash = text_hash(row["new_text"])
            for t in by_hand:
                cur.execute(
                    f"INSERT INTO {t}({t}, rowid, entry_text) VALUES ('delete', ?, ?)",
                    (row["entry_id"], row["original_text"]))
            cur.execute(
                "UPDATE entries SET entry_text=?, text_hash=?"
                " WHERE id=? AND entry_text=?",
                (row["new_text"], new_hash, row["entry_id"], row["original_text"]))
            if cur.rowcount != 1:
                raise RuntimeError(
                    f"entry {row['entry_id']} ({row['slug']}) no longer matched"
                    " its captured original at write time -- aborting the batch"
                    " rather than writing over an unproven row")
            for t in by_hand:
                cur.execute(
                    f"INSERT INTO {t}(rowid, entry_text) VALUES (?, ?)",
                    (row["entry_id"], row["new_text"]))
            applied.append(row)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    for row in applied:
        got = conn.execute("SELECT entry_text FROM entries WHERE id=?",
                           (row["entry_id"],)).fetchone()["entry_text"]
        if got != row["new_text"]:
            raise RuntimeError(
                f"post-write check failed for entry {row['entry_id']}: the"
                " committed row does not read back as the proposed text")
    return {"applied": applied, "refused": refused}


def revert_fold(conn: sqlite3.Connection, ledger_rows: list) -> dict:
    """Put the captured originals back -- the way out, proved before it is
    needed. A ledger of originals nobody can restore from is not a
    recoverable store: on 2026-09-23 the originals existed in an audit trail
    and recovering from it still had to be invented afterwards
    (scripts/restore_entry_text.py), against three database builds that
    disagreed, and still left up to 322 readings unrecovered.

    Mirror image of `apply_fold`, and refuses on the same principle. A row is
    revertible only when the live text is EXACTLY the text this ledger wrote
    (so a reading a curator has corrected since is left alone -- the fold
    does not own it any more) and when the ledger's own `original_text` still
    hashes to its recorded `original_sha256` (so a truncated or CSV-mangled
    original refuses to be written over a good reading rather than
    restoring damage). Search is resynced the same way and for the same
    reason, and every reverted row is read back and re-hashed before this
    returns.
    """
    revertible, refused = [], []
    for row in ledger_rows:
        found = conn.execute("SELECT entry_text FROM entries WHERE id=?",
                             (row["entry_id"],)).fetchone()
        live = found["entry_text"] if found else None
        intact = sha256_of(row["original_text"]) == row["original_sha256"]
        if live is not None and live == row["new_text"] and intact:
            revertible.append(row)
        else:
            refused.append(row)

    reverted = []
    cur = conn.cursor()
    cur.execute("BEGIN IMMEDIATE")        # the write lock before the ask
    try:
        by_hand = _swapped_by_hand(conn)
        for row in revertible:
            old_hash = text_hash(row["original_text"])
            for t in by_hand:
                cur.execute(
                    f"INSERT INTO {t}({t}, rowid, entry_text) VALUES ('delete', ?, ?)",
                    (row["entry_id"], row["new_text"]))
            cur.execute(
                "UPDATE entries SET entry_text=?, text_hash=?"
                " WHERE id=? AND entry_text=?",
                (row["original_text"], old_hash, row["entry_id"], row["new_text"]))
            if cur.rowcount != 1:
                raise RuntimeError(
                    f"entry {row['entry_id']} ({row['slug']}) no longer held the"
                    " folded text at revert time -- aborting the batch rather"
                    " than writing a stale original over it")
            for t in by_hand:
                cur.execute(
                    f"INSERT INTO {t}(rowid, entry_text) VALUES (?, ?)",
                    (row["entry_id"], row["original_text"]))
            reverted.append(row)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    for row in reverted:
        got = conn.execute("SELECT entry_text FROM entries WHERE id=?",
                           (row["entry_id"],)).fetchone()["entry_text"]
        if got != row["original_text"] or sha256_of(got) != row["original_sha256"]:
            raise RuntimeError(
                f"post-revert check failed for entry {row['entry_id']}: the"
                " committed row does not read back as the captured original")
    return {"reverted": reverted, "refused": refused}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--write-ledger", action="store_true")
    ap.add_argument("--prove-roundtrip", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--revert", action="store_true",
                    help="put the captured originals back for every"
                         " acted row -- the way out, tested up front")
    args = ap.parse_args(argv)

    if not (args.write_ledger or args.prove_roundtrip or args.apply
            or args.revert):
        ap.error("one of --write-ledger, --prove-roundtrip, --apply or --revert is required")

    conn = connect(args.db)

    if args.write_ledger:
        vocab = english_vocab(conn)
        fresh = capture(conn, vocab)
        existing = read_ledger(args.ledger) if os.path.exists(args.ledger) else []
        merged = merge_new_candidates(existing, fresh)
        withdrawn = withdraw_no_longer_proposed(merged, fresh)
        stale_acted = [r for r in merged
                       if r["entry_id"] not in {f["entry_id"] for f in fresh}
                       and r["status"] == "acted"]
        write_ledger(merged, args.ledger)
        foldable = [r for r in merged if r["status"] == "proposed"]
        print(f"  ledger rows: {len(existing)} existing, {len(fresh)} captured,"
              f" {len(merged) - len(existing)} genuinely new -> {len(merged)} total")
        print(f"  foldable (status=proposed): {len(foldable)}")
        if withdrawn:
            print(f"  WITHDRAWN {len(withdrawn)}: in the ledger but the current"
                  " verdict no longer proposes them -- --apply will skip these")
        if stale_acted:
            print(f"  ALREADY APPLIED but no longer proposed: {len(stale_acted)}."
                  " Left as 'acted' because they are live in the corpus;"
                  " --revert is the way back out")
        print(f"  -> {args.ledger}")

    if args.prove_roundtrip:
        rows = read_ledger(args.ledger)
        proven, failed = prove_roundtrip(conn, rows)
        for r in proven:
            r["roundtrip_proven"] = True
        for r in failed:
            r["roundtrip_proven"] = False
        write_ledger(rows, args.ledger)
        print(f"  proven recoverable: {len(proven)} of {len(rows)}")
        if failed:
            print(f"  FAILED ({len(failed)}):")
            for r in failed[:20]:
                print(f"    {r['slug']} (entry {r['entry_id']})")
        return 0 if not failed else 1

    if args.apply:
        all_rows = read_ledger(args.ledger)
        # Only 'proposed' is foldable. 'acted' is already in; 'withdrawn' is a
        # row the current verdict refuses (see withdraw_no_longer_proposed),
        # and folding one of those is the run-on bug this ledger exists to
        # have caught.
        pending = [r for r in all_rows if r["status"] == "proposed"]
        untouched = [r for r in all_rows if r["status"] != "proposed"]
        result = apply_fold(conn, pending)
        for r in result["applied"]:
            r["roundtrip_proven"] = True
            r["status"] = "acted"
        for r in result["refused"]:
            r["roundtrip_proven"] = False
        write_ledger(all_rows, args.ledger)
        print(f"  applied: {len(result['applied'])}   refused:"
              f" {len(result['refused'])}   (skipped as not proposed:"
              f" {len(untouched)})")

    if args.revert:
        all_rows = read_ledger(args.ledger)
        acted = [r for r in all_rows if r["status"] == "acted"]
        result = revert_fold(conn, acted)
        # A reverted row is a proposal again -- that is exactly what it now
        # is -- and its note says the round trip was walked, so the ledger
        # never claims a fold is live when it is not.
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for r in result["reverted"]:
            r["status"] = "proposed"
            r["note"] = f"{r['note']} | reverted {now}"
        write_ledger(all_rows, args.ledger)
        print(f"  reverted: {len(result['reverted'])}   refused:"
              f" {len(result['refused'])}   (of {len(acted)} acted rows)")
        if result["refused"]:
            for r in result["refused"][:20]:
                print(f"    refused {r['slug']} (entry {r['entry_id']}):"
                      " live text is not what this ledger wrote")
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
