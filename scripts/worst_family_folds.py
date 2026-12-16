#!/usr/bin/env python3
"""Which surname folds a reader actually meets, worst first.

WHY. "we're still having surname combining problems!!!!!" is the owner's
most-repeated complaint, and the machinery for it works: of 25,643 split
candidates, etl.people has already acted on 24,076 -- every one that was a
single spelling, ten entries or fewer, with nothing else tying it to the
family. What it will not do is undo an established identity, because that is
a human's call, and 1,567 of those are left.

1,567 is not a list anybody works. It is spread over 1,162 families and the
hundred worst hold only 21% of it, so there is no small subset to attack by
COUNT. There is by HARM: a fold on a family with 990 entries is met by
readers every day and a fold on one with four is met by nobody. This ranks
the queue the way a reader meets it.

WHAT A ROW MEANS. `old_key` is a surname_key that gathers spellings the
skeleton judged to be one name. Each proposed row says "these forms are not
that name". Deciding is editing data/aalt/family_key_splits.csv: `confirmed`
to split them off, `rejected` to keep them. etl.io never overwrites a human
decision, so a rerun of the pipeline preserves whatever is set here.

    python3 scripts/worst_family_folds.py
    python3 scripts/worst_family_folds.py --top 40 --csv out.csv

Nothing here writes to the corpus or to the decisions file.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl.db import connect                                        # noqa: E402

SPLITS = os.path.join(ROOT, "data", "aalt", "family_key_splits.csv")


def load(path: str) -> list:
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [r for r in csv.DictReader(fh) if r.get("status") == "proposed"]


def rank(rows: list, conn) -> list:
    """One row per family, with what it costs a reader to leave it folded."""
    fams: dict = {}
    for r in rows:
        f = fams.setdefault(r["old_key"], {
            "key": r["old_key"], "core": r["core_label"],
            "core_entries": int(r["core_entries"] or 0), "splits": [],
            "entries": 0})
        f["splits"].append(r["forms"])
        f["entries"] += int(r["entries"] or 0)
    for key, f in fams.items():
        row = conn.execute(
            "SELECT count(*) people, count(DISTINCT surname) spellings"
            "  FROM persons WHERE surname_key = ?", (key,)).fetchone()
        f["people"] = row["people"]
        f["spellings"] = row["spellings"]
        # HOW MANY READERS MEET IT. The entries under the disputed forms are
        # the wrong ones a reader is shown; the family's own size is how
        # often the page is opened at all. Neither alone ranks it: a huge
        # family with one small bad fold is less wrong than a middling one
        # welded to three other names.
        f["harm"] = f["entries"] * len(f["splits"])
    return sorted(fams.values(), key=lambda f: -f["harm"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--splits", default=SPLITS)
    ap.add_argument("--db", default=os.path.join(ROOT, "data",
                                                 "rolls_public_demo.db"))
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--csv", default="")
    a = ap.parse_args(argv)

    rows = load(a.splits)
    conn = connect(a.db, readonly=True)
    try:
        fams = rank(rows, conn)
    finally:
        conn.close()

    total = sum(f["entries"] for f in fams)
    print(f"{len(rows):,} proposed splits over {len(fams):,} families,"
          f" {total:,} entries under a disputed spelling\n")
    print(f"the {a.top} worst, by entries x how many separate names are"
          " welded on:\n")
    for f in fams[:a.top]:
        print(f"  /family/{f['key']:<10} {f['core']:<16}"
              f" {f['people']:>5,} people, {f['spellings']:>3} spellings")
        print(f"      {len(f['splits'])} disputed groups,"
              f" {f['entries']:,} entries under them:")
        for s in f["splits"][:6]:
            print(f"        {s[:96]}")
        if len(f["splits"]) > 6:
            print(f"        ... and {len(f['splits']) - 6} more")
    print(f"\n  decide in {a.splits}:")
    print("    status=confirmed  split these forms off")
    print("    status=rejected   they belong where they are")
    print("  A human decision is never overwritten by a rerun.")
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["family_key", "core_label", "people", "spellings",
                        "disputed_groups", "entries_under_them", "forms"])
            for f in fams:
                w.writerow([f["key"], f["core"], f["people"], f["spellings"],
                            len(f["splits"]), f["entries"],
                            " | ".join(f["splits"])])
        print(f"\n-> {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
