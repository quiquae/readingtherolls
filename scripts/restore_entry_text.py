"""Put back the entry text that etl.pagefurniture rewrote, and PROVE each one.

On 2026-09-23 I rewrote 12,681 readings in the served corpus in place: 7,632
head bands, then 5,049 marginal places. Two things were wrong with that. The
rules were validated by sampling, which cannot tell you which hundred of
12,681 heterogeneous readings it got wrong; and this project's rule is that a
reading is MARKED and collapsed at view time, never edited. Then I moved the
first audit file and pointed the tool's default at the same path, so the
second run overwrote it: 5,049 of the changes have a before/after on file and
7,632 do not.

No database on disk holds the originals exactly. Three builds
(rolls_ocr_demo, rolls_public_demo_new, rolls_rebuild) agree with the known
originals on 4,727 of 5,049, 93.6%, and all three differ on the same 322. So
restoring from any of them would leave hundreds of readings differing from
what they were, which is the uneven database this is meant to avoid.

THE RESTORE THEREFORE PROVES ITSELF. For a candidate original O taken from
another build, apply the SAME cleaning that was applied to the served text.
If the result equals what the served corpus holds now, then O is what the
served corpus held before, and it can be put back with certainty. If it does
not, O is a different reading and is refused. Nothing is restored on a guess.

THE PROOF HAS AN EXPIRY DATE, ADDED 2026-09-28. It works by replaying the
SAME cleaning that was applied on 2026-09-23, which means it is only a proof
for as long as `etl.pagefurniture` cleans the same way. It no longer does:
ARTICLED grew by 25 words that day and `place_pattern` now also drops bare
forenames, so `strip_margin` leaves 232 marginal places in place that the
2026-09-23 pass took out. The restoration this script exists for is long
finished (commit 51488c6, 12,359 readings put back). If it is ever run
again it will refuse candidates it would once have accepted -- it will not
accept a wrong one, which is the direction that matters, but it is no
longer the tool it was.

    python3 scripts/restore_entry_text.py --dry-run
    python3 scripts/restore_entry_text.py --apply
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import sys

sys.path.insert(0, ".")

from etl.pagefurniture import (place_pattern, strip, strip_leading_place,
                               strip_margin)
from etl.db import FULL_TEXT_INDEXES, full_text_kept
from etl.textnorm import text_hash

SERVED = "data/rolls_public_demo.db"
AUDIT = "data/db.nosync/audit/page_furniture_removed.csv"
# in the order they will be tried; all three were measured at 93.6%
CANDIDATES = ["data/db.nosync/rolls_ocr_demo.db",
              "data/db.nosync/rolls_public_demo_new.db",
              "data/db.nosync/rolls_rebuild.db"]


def clean_like_the_pass_did(text: str, pat, place: str | None) -> str:
    """Exactly what was done to the served text, so the check is faithful."""
    out, _ = strip(text)
    out, _ = strip_margin(out, pat)
    out, _ = strip_leading_place(out, place)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--report", default="data/aalt/entry_text_restored.csv")
    args = ap.parse_args(argv)

    served = sqlite3.connect(SERVED)
    served.row_factory = sqlite3.Row
    pat = place_pattern(
        p[0] for p in served.execute("SELECT canonical_name FROM locations"))
    places = {r["id"]: r["canonical_name"]
              for r in served.execute("SELECT id, canonical_name FROM locations")}

    csv.field_size_limit(10 ** 8)
    exact = {r["slug"]: r["before"] for r in csv.DictReader(open(AUDIT))}

    cands = []
    for p in CANDIDATES:
        try:
            c = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
            c.row_factory = sqlite3.Row
            c.execute("SELECT 1 FROM entries LIMIT 1")
            cands.append((p, c))
        except sqlite3.Error:
            pass

    # AN EDITED ENTRY CANNOT BE RECOGNISED FROM THE SERVED TEXT. After the
    # pass it reads exactly like one that never carried furniture, so there
    # is nothing in it to key on. Come at it from the other side: ask each
    # candidate build for the rows where its text DIFFERS from the served
    # one, and keep those where cleaning the candidate reproduces the served
    # text exactly. That implication is the proof -- cleaning only ever
    # removes furniture, so if clean(candidate) == served then the candidate
    # is the served text plus the furniture that was taken out of it.
    plan, refused, seen = [], [], set()

    # the audit first: it is a record of the change itself, not an inference
    for r in served.execute("SELECT id, slug, entry_text, location_id FROM entries"
                            " WHERE entry_text IS NOT NULL"):
        want = exact.get(r["slug"])
        if want is not None and want != r["entry_text"]:
            plan.append((r["id"], r["slug"], r["entry_text"], want, "audit"))
            seen.add(r["slug"])

    for path, c in cands:
        c.close()
        served.execute("ATTACH DATABASE ? AS cand", (path,))
        rows = served.execute(
            "SELECT e.id, e.slug, e.entry_text AS now, e.location_id,"
            "       x.entry_text AS cand_text"
            "  FROM entries e JOIN cand.entries x ON x.slug = e.slug"
            " WHERE e.entry_text IS NOT NULL AND x.entry_text IS NOT NULL"
            "   AND x.entry_text <> e.entry_text").fetchall()
        for r in rows:
            if r["slug"] in seen:
                continue
            place = places.get(r["location_id"])
            if clean_like_the_pass_did(r["cand_text"], pat, place) == r["now"]:
                plan.append((r["id"], r["slug"], r["now"], r["cand_text"], path))
                seen.add(r["slug"])
        served.execute("DETACH DATABASE cand")
        print(f"    {path.split('/')[-1]:<30} {len(rows):>7,} rows differ,"
              f" {sum(1 for p in plan if p[4] == path):>6,} proven")

    print(f"  restorable and PROVEN : {len(plan):,}")
    print(f"    from the audit      : {sum(1 for p in plan if p[4] == 'audit'):,}")
    for path, _ in cands:
        n = sum(1 for p in plan if p[4] == path)
        if n:
            print(f"    proven against {path.split('/')[-1]:<28}: {n:,}")
    print(f"  refused, left untouched and listed: {len(refused):,}")

    with open(args.report, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["entry_id", "slug", "source_of_original", "status"])
        for i, slug, _now, _want, src in plan:
            w.writerow([i, slug, src, "restored" if args.apply else "restorable"])
        for i, slug in refused:
            w.writerow([i, slug, "", "no proven original"])
    print(f"  written: {args.report}")

    if not args.apply:
        return 0

    write_restorations(served, plan)
    print(f"  restored {len(plan):,} readings")
    return 0


def write_restorations(served, plan) -> int:
    """Write each proven original over the reading it replaced, in one
    transaction. The schema's AFTER UPDATE trigger (`entries_au`) moves an
    index it keeps; one it does not keep is swapped by hand, and only that
    one, or every token is deleted twice (etl.db.full_text_kept). `plan` is
    [(id, slug, text now, original, source)]."""
    cur = served.cursor()
    # the write lock before the ask: a trigger another connection adds after
    # it would swap every row a second time (the review of #563, 2026-12-15)
    cur.execute("BEGIN IMMEDIATE")
    try:
        kept = full_text_kept(served, "update")
        by_hand = [t for t in FULL_TEXT_INDEXES if t not in kept]
        for i, _slug, now, want, _src in plan:
            for t in by_hand:
                cur.execute(f"INSERT INTO {t}({t}, rowid, entry_text)"
                            " VALUES ('delete', ?, ?)", (i, now))
            cur.execute("UPDATE entries SET entry_text=?, text_hash=? WHERE id=?",
                        (want, text_hash(want), i))
            for t in by_hand:
                cur.execute(f"INSERT INTO {t}(rowid, entry_text) VALUES (?,?)",
                            (i, want))
        served.commit()
    except Exception:
        served.rollback()
        raise
    return len(plan)


if __name__ == "__main__":
    raise SystemExit(main())
