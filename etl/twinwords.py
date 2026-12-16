"""Where two readings of one writ disagree, the twin is the label.

92,327 entries are a second scan of a writ this corpus already holds, and
68.6% of those pairs differ in their text (29,012 are byte-identical,
measured over every pair on 2026-11-06). The owner found the shape on
`/entry/papal-ia_calendarofentrie02lond-02797`: the canonical reading has
"CJoyne" and the right "in commendam", its twin the right "Cloyne" and the
wrong "comimendam". Neither reading is wholly right and together they are.

This pass proposes nothing to the corpus. It writes one row per aligned
disagreement where one side's word is seen nowhere else and the other's is
ordinary, at `status=proposed`, for a human to dispose of (decision 5).
Rare is not wrong -- a real name is rare too -- so the frequency of both
words is on the row and the judgement stays a person's.

The same rows are the label set for OCR training: 97% of the pairs have a
Tesseract cache on both sides, so the wrong word's own box can be cropped
from its own scan and paired with the right word.
"""
from __future__ import annotations

import collections
import re
from difflib import SequenceMatcher

from etl.db import connect
from etl.io import upsert_decision_csv

LEDGER = "data/aalt/rereading_word_corrections.csv"
FIELDS = ["entry_slug", "wrong", "right", "wrong_seen", "right_seen",
          "twin_slug", "side", "status", "decided_by", "note"]
KEY = ("entry_slug", "wrong", "right")

#: a word seen at most this often in the whole corpus is a candidate slip.
RARE = 3
#: and its counterpart must be at least this ordinary to be the correction.
ORDINARY = 50

_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]+")


def vocabulary(conn) -> collections.Counter:
    """How often each word is read anywhere in the corpus."""
    freq: collections.Counter = collections.Counter()
    for (text,) in conn.execute(
            "SELECT entry_text FROM entries WHERE entry_text IS NOT NULL"):
        freq.update(w.lower() for w in _WORD.findall(text))
    return freq


def align(text_a: str, text_b: str):
    """The two readings' words, and SequenceMatcher's opcodes over them.

    The one alignment both the ledger and the entry page read, so the two
    cannot name different words. It is NOT symmetric: aligned the other way
    round, 85 of the 92,327 pairs give other words, so every caller passes
    the primary reading first.
    """
    wa, wb = _WORD.findall(text_a), _WORD.findall(text_b)
    sm = SequenceMatcher(a=[w.lower() for w in wa], b=[w.lower() for w in wb],
                         autojunk=False)
    return wa, wb, sm.get_opcodes()


def one_for_one(op) -> bool:
    tag, i1, i2, j1, j2 = op
    return tag == "replace" and (i2 - i1) == 1 and (j2 - j1) == 1


def disagreements(text_a: str, text_b: str):
    """Aligned one-for-one word substitutions between two readings.

    SequenceMatcher rather than a set difference: a set says "CJoyne is only
    in A" and cannot say what it should be. Only 1:1 replacements are taken,
    so a dropped or added word is left alone.
    """
    wa, wb, ops = align(text_a, text_b)
    for op in ops:
        if one_for_one(op):
            yield wa[op[1]], wb[op[3]]


def propose(conn, freq: collections.Counter, limit: int = 0) -> list:
    """One row per decidable disagreement, both frequencies stated."""
    sql = """SELECT a.slug sa, b.slug sb, a.entry_text ta, b.entry_text tb
               FROM entry_rereadings r
               JOIN entries a ON a.id = r.entry_id
               JOIN entries b ON b.id = r.other_id
              WHERE a.entry_text IS NOT NULL AND b.entry_text IS NOT NULL"""
    if limit:
        sql += f" LIMIT {int(limit)}"
    rows, seen = [], set()
    for rec in conn.execute(sql):
        for wa, wb in disagreements(rec["ta"], rec["tb"]):
            fa, fb = freq[wa.lower()], freq[wb.lower()]
            if fa <= RARE and fb >= ORDINARY:
                row = _row(rec["sa"], wa, wb, fa, fb, rec["sb"], "canonical")
            elif fb <= RARE and fa >= ORDINARY:
                row = _row(rec["sb"], wb, wa, fb, fa, rec["sa"], "second")
            else:
                continue
            # ONE ROW PER DECISION. A slip read twice in one writ
            # (`gorf` for `corf` in `close-ia_closerollsreign00britgoog-00124`)
            # is one key, and `upsert_decision_csv` dedupes against the file,
            # not within a batch: the first ledger held 19 keys twice.
            key = tuple(row[k] for k in KEY)
            if key not in seen:
                seen.add(key)
                rows.append(row)
    return rows


def _row(slug, wrong, right, seen_wrong, seen_right, twin, side) -> dict:
    return {"entry_slug": slug, "wrong": wrong, "right": right,
            "wrong_seen": seen_wrong, "right_seen": seen_right,
            "twin_slug": twin, "side": side, "status": "proposed",
            "decided_by": "", "note": "the other reading of this writ"}


def main(argv=None) -> int:
    import argparse
    import sys
    from etl.cli import db_from_argv
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("db", nargs="?")
    p.add_argument("--ledger", default=LEDGER)
    p.add_argument("--limit", type=int, default=0,
                   help="pairs to read, for a look; 0 reads every pair."
                        " Refused beside --write-ledger")
    p.add_argument("--write-ledger", action="store_true",
                   help="merge the proposals into the ledger")
    args = p.parse_args(argv)
    # The positional argparse already read, not the first bare word of argv:
    # `--ledger x.csv db` would otherwise open the ledger as the corpus.
    db = db_from_argv([args.db] if args.db else [], usage=__doc__,
                      required=True)
    # A SAMPLE IS NOT A LEDGER. A ledger written from the first N pairs reads
    # exactly like one written from all 92,327, and the counts printed beside
    # it would be the sample's under the corpus's name.
    if args.limit and args.write_ledger:
        print("--limit reads a sample; a ledger is written from every pair."
              " Nothing written.", file=sys.stderr)
        return 2

    with connect(db, readonly=True) as conn:
        freq = vocabulary(conn)
        print(f"vocabulary: {len(freq):,} words")
        rows = propose(conn, freq, args.limit)

    by_side = collections.Counter(r["side"] for r in rows)
    if args.limit:
        print(f"read the first {args.limit:,} pairs only: every count below"
              " is that sample's, not the corpus's")
    print(f"decidable disagreements: {len(rows):,}")
    for side, n in by_side.most_common():
        print(f"   in the {side} reading: {n:,}")
    if args.write_ledger:
        added = upsert_decision_csv(args.ledger, FIELDS, rows, KEY)
        print(f"ledger {args.ledger}: {added:,} new rows")
    else:
        print("nothing written (pass --write-ledger)")
        print(f"the first {min(8, len(rows))} of {len(rows):,}:")
        for r in rows[:8]:
            print(f"   {r['wrong']!r} ({r['wrong_seen']}x) -> "
                  f"{r['right']!r} ({r['right_seen']}x)  {r['entry_slug']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
