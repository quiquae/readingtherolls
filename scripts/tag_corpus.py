#!/usr/bin/env python3
"""Tag every entry, in resumable time-boxed slices.

WHY A DRIVER AND NOT JUST THE MODULES

The three passes this runs are 20-40 minutes each on the served corpus, and a
long-running job on this machine is reaped: an earlier entrytags run died at
19 minutes having written nothing, because it did all its work in memory and
committed once at the end. So every stage here keeps its place in a progress
table, writes as it goes, and stops cleanly when its time budget runs out.
Re-invoke and it carries on. Exit 75 means "more to do", 0 means finished.

    python3 scripts/tag_corpus.py --db data/rolls_public_demo.db --seconds 420

Stages, in order:

    acts     etl.entrytags' act-level tags: the segmenter's act type as the
             'form' facet, plus the distinctive phrases, against the 99-leaf
             taxonomy. One pass over entry_items, where the module did two.
    stated   the editors' 6,108 index heads copied beside the machine's
             answers in the sidecar, so the measurement has both.
    scan     etl.indexheads' skeleton matcher over all 584,660 entry texts.
    score    per-tag precision and recall on the held-out index-stated
             entries; writes data/aalt/index_tag_scores.csv.
    apply    head nodes into taxonomy; index-stated then text-inferred rows
             into entry_tag, the latter only for tags that cleared the bar.

The sidecar (data/db.nosync/tagging_scan.db) holds everything provisional, so
the 5.3 GB served corpus is only ever touched by short chunked INSERTs and
never holds a write lock long enough for a reader to time out.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl import indexheads                                          # noqa: E402
from etl.db import connect                                          # noqa: E402
from etl.entrytags import _PHRASE_RE                                # noqa: E402

CHUNK = 20000
STAGES = ("acts", "stated", "confirm", "apply_index", "scan_test", "score",
          "scan_rest", "apply_infer")
# SIX COLUMNS, AND entry_tag HAS SIX (plus the verdict, which is not ours).
#
# This named a seventh, `text_confirmed`, that exists in no CREATE TABLE and
# in no corpus -- so every insert here would have died -- and one of the two
# call sites passed six values to it anyway, which would have died the other
# way. Neither had ever run.
#
# The concept it stood for is alive and better: "does the entry's own text
# say the editor's head" is entry_tag.confidence, written by
# etl.tagconfidence in five words rather than a flag, across the whole table
# at once, AFTER the rows are in. Writing a guess here and re-measuring it
# there would be two answers to one question.
INSERT = ("INSERT OR IGNORE INTO entry_tag"
          " (item_id, entry_id, facet, tag_id, basis, source)"
          " VALUES (?,?,?,?,?,?)")


def side_open(path: str):
    s = connect(path)
    s.executescript(
        "PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;"
        "CREATE TABLE IF NOT EXISTS progress (stage TEXT PRIMARY KEY,"
        " last_id INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0);")
    return s


def mark(side, stage, last_id=None, done=None):
    row = side.execute("SELECT last_id, done FROM progress WHERE stage=?",
                       (stage,)).fetchone()
    cur = (row[0], row[1]) if row else (0, 0)
    side.execute("INSERT OR REPLACE INTO progress (stage, last_id, done)"
                 " VALUES (?,?,?)",
                 (stage, cur[0] if last_id is None else last_id,
                  cur[1] if done is None else done))
    side.commit()


def place(side, stage):
    row = side.execute("SELECT last_id, done FROM progress WHERE stage=?",
                       (stage,)).fetchone()
    return (row[0], bool(row[1])) if row else (0, False)


# --------------------------------------------------------------------------

def stage_acts(conn, side, deadline) -> bool:
    facet_of = {r[0]: r[1] for r in conn.execute(
        "SELECT tag_id, facet FROM taxonomy")}
    last, _ = place(side, "acts")
    while True:
        rows = conn.execute(
            "SELECT id, entry_id, item_type, item_text FROM entry_items"
            " WHERE id > ? ORDER BY id LIMIT ?", (last, CHUNK)).fetchall()
        if not rows:
            return True
        out = []
        for iid, eid, itype, text in rows:
            if itype not in ("other", "order", "note"):
                t = itype.replace("_", "-")
                # A 'form' tag is the segmenter's classification of the act,
                # not a word found in it. etl.tagconfidence reads that off
                # the basis afterwards; it is not asserted here.
                out.append((iid, eid, facet_of.get(t, "form"), t, "form",
                            "text-inferred"))
            if text:
                for tag, rx in _PHRASE_RE.items():
                    if tag in facet_of and rx.search(text):
                        # A phrase tag IS the text saying the word.
                        out.append((iid, eid, facet_of[tag], tag, "phrase",
                                    "text-inferred"))
            last = iid
        conn.executemany(INSERT, out)
        conn.commit()
        mark(side, "acts", last_id=last)
        if time.time() > deadline:
            return False


def stage_stated(conn, side, deadline) -> bool:
    indexheads.copy_stated(conn, side_path)
    return True


def stage_confirm(conn, side, deadline) -> bool:
    """Does each indexed entry's own text say the editor's head word?

    Runs before `apply_index` because that stage needs the answer. What the
    answer is FOR is /tag/<slug> leading with the entries the text
    corroborates instead of everything printed near a page reference, and
    that now lives in entry_tag.confidence, which etl.tagconfidence writes
    over the whole table once the rows are in."""
    tested, confirmed, finished = indexheads.confirm_stated(
        conn, side_path, deadline=deadline)
    print(f"  confirmed {confirmed:,} of {tested:,} pairs tested this slice",
          flush=True)
    return finished


def _scan(conn, side, deadline, stage: str, only_stated: bool) -> bool:
    """The skeleton match over entries, resumable by entry id.

    Split in two so the measurement can run without waiting for the corpus:
    `scan_test` covers only the entries the editors indexed, which IS the
    held-out test set, so scoring can happen on 163,483 entries instead of
    584,660. `scan_rest` then covers the entries no editor ever screened,
    which are the ones the tagging exists for but which no score can be
    computed from."""
    use = indexheads.heads(conn)
    m = indexheads.Matcher(conn, use, indexheads.alias_map())
    side.executescript(
        "CREATE TABLE IF NOT EXISTS scan_hit (entry_id INTEGER NOT NULL,"
        " tag_id TEXT NOT NULL, how TEXT NOT NULL);")
    stated = {r[0] for r in side.execute("SELECT DISTINCT entry_id FROM stated")}
    last, _ = place(side, stage)
    while True:
        rows = conn.execute(
            "SELECT id, entry_text FROM entries WHERE id > ? ORDER BY id"
            " LIMIT ?", (last, CHUNK)).fetchall()
        if not rows:
            side.executescript(
                "CREATE INDEX IF NOT EXISTS idx_scan_tag ON scan_hit(tag_id, entry_id);"
                "CREATE INDEX IF NOT EXISTS idx_scan_entry ON scan_hit(entry_id);"
                "CREATE INDEX IF NOT EXISTS idx_scan_how ON scan_hit(how, tag_id);")
            side.commit()
            return True
        buf = []
        for eid, text in rows:
            last = eid
            if (eid in stated) != only_stated:
                continue
            for tag, how in m.tags(text or "").items():
                buf.append((eid, tag, how))
        if buf:
            side.executemany("INSERT INTO scan_hit VALUES (?,?,?)", buf)
        mark(side, stage, last_id=last)
        if time.time() > deadline:
            return False


def stage_scan_test(conn, side, deadline) -> bool:
    return _scan(conn, side, deadline, "scan_test", True)


def stage_scan_rest(conn, side, deadline) -> bool:
    return _scan(conn, side, deadline, "scan_rest", False)


def stage_score(conn, side, deadline) -> bool:
    scores = indexheads.evaluate(side_path)
    with open(indexheads.SCORES_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(scores[0]))
        w.writeheader()
        w.writerows(scores)
    ok = indexheads.allowed_tags(scores)
    print(f"  scored {len(scores):,} tags, {len(ok):,} clear "
          f"{indexheads.MIN_PRECISION:.2f} precision", flush=True)
    return True


def _head_nodes(conn) -> dict:
    """Every editor head as a taxonomy node; -> {tag_id: facet}.

    A head whose slug is ALREADY a taxonomy leaf (the editors' "Outlawry" and
    the authority map's 'outlawry' are one concept) reuses that node, so the
    tag rolls up its facet instead of standing alone. The rest are facet
    'subject' with no parent: an index is a flat vocabulary, not a tree, and
    inventing a parent for 6,108 heads would also give /tag/subject 6,108
    correlated child counts to compute on one page."""
    existing = {r[0]: r[1] for r in conn.execute(
        "SELECT tag_id, facet FROM taxonomy")}
    added = 0
    for head, n in indexheads.heads(conn).items():
        tag = indexheads.tag_id_for(head)
        if tag in existing:
            continue
        conn.execute(indexheads._TAXO_SQL, (tag, head, n))
        conn.execute("INSERT OR IGNORE INTO taxonomy_closure"
                     " (ancestor, descendant, depth) VALUES (?,?,0)", (tag, tag))
        existing[tag] = "subject"
        added += 1
    conn.commit()
    if added:
        print(f"  {added:,} head nodes added to taxonomy", flush=True)
    return existing


def stage_apply_index(conn, side, deadline) -> bool:
    """The editors' own filings. Authoritative, and gated on nothing."""
    facet = _head_nodes(conn)
    return _write(conn, side, deadline, "apply_index", "stated",
                  "index", "index-stated", facet)


def stage_apply_infer(conn, side, deadline) -> bool:
    """Only tags that cleared MIN_PRECISION, and only on the channel they
    cleared it on."""
    scores = list(csv.DictReader(open(indexheads.SCORES_CSV, encoding="utf-8")))
    side.execute("DROP TABLE IF EXISTS allowed")
    side.execute("CREATE TABLE allowed (tag_id TEXT PRIMARY KEY, channel TEXT)")
    side.executemany("INSERT OR IGNORE INTO allowed VALUES (?,?)",
                     [(r["tag_id"], r["channel"]) for r in scores
                      if r["channel"] in ("both", "literal")])
    side.commit()
    facet = {r[0]: r[1] for r in conn.execute(
        "SELECT tag_id, facet FROM taxonomy")}
    src = ("scan_hit h JOIN allowed a ON a.tag_id=h.tag_id"
           " AND (a.channel='both' OR h.how='literal')")
    return _write(conn, side, deadline, "apply_infer", src,
                  "skeleton", "text-inferred", facet, alias="h.")


def _write(conn, side, deadline, stage: str, source_sql: str, basis: str,
           source: str, facet: dict, alias: str = "") -> bool:
    """Chunked, because the served corpus is 5.3 GB in rollback-journal mode:
    one transaction over a million rows would hold the write lock well past
    the live site's 5-second reader timeout."""
    last, _done = place(side, stage)
    if last == 0:
        conn.execute("DELETE FROM entry_tag WHERE basis=?", (basis,))
        conn.commit()
    col, tcol = f"{alias}entry_id", f"{alias}tag_id"
    while True:
        rows = side.execute(
            f"SELECT DISTINCT {col}, {tcol} FROM {source_sql}"
            f" WHERE {col} > ? ORDER BY {col} LIMIT ?",
            (last, CHUNK)).fetchall()
        if not rows:
            return True
        conn.executemany(INSERT, [
            # A negative item_id says "this tag is on the ENTRY, not on one
            # act of it", and can never collide with a real entry_items row.
            (-e, e, facet.get(t, "subject"), t, basis, source) for e, t in rows])
        conn.commit()
        last = rows[-1][0]
        mark(side, stage, last_id=last)
        if time.time() > deadline:
            return False


RUNNERS = {"acts": stage_acts, "stated": stage_stated,
           "apply_index": stage_apply_index, "scan_test": stage_scan_test,
           "score": stage_score, "scan_rest": stage_scan_rest,
           "apply_infer": stage_apply_infer}


def main(argv=None) -> int:
    global side_path
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/rolls_public_demo.db")
    ap.add_argument("--sidecar", default=indexheads.SCAN_DB)
    ap.add_argument("--seconds", type=int, default=420)
    ap.add_argument("--only", default=None, help="run just this stage")
    ap.add_argument("--reset", default=None, help="forget a stage's progress")
    args = ap.parse_args(argv)
    side_path = args.sidecar

    side = side_open(args.sidecar)
    if args.reset:
        side.execute("DELETE FROM progress WHERE stage=?", (args.reset,))
        side.commit()
        print(f"reset {args.reset}")
    conn = connect(args.db, timeout_ms=900_000)
    deadline = time.time() + args.seconds
    todo = [args.only] if args.only else list(STAGES)
    for stage in todo:
        _last, done = place(side, stage)
        if done:
            continue
        t0 = time.time()
        finished = RUNNERS[stage](conn, side, deadline)
        at, _ = place(side, stage)
        if finished:
            mark(side, stage, done=1)
            print(f"stage {stage}: DONE in {time.time() - t0:.0f}s", flush=True)
        else:
            print(f"stage {stage}: paused at id {at:,}"
                  f" after {time.time() - t0:.0f}s", flush=True)
            conn.close(); side.close()
            return 75
    conn.close(); side.close()
    print("all stages complete", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
