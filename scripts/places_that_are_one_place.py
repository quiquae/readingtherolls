#!/usr/bin/env python3
"""Places the corpus lists more than once under variants of their own name.

WHY THIS EXISTS

The register had carried "one place listed several times under OCR variants
of its own name, visible at the foot of /county/kent" as a known fault with
no number against it. This puts a number on it, using a test that needs no
judgement: **identical coordinates**.

If the geocoder resolved two records to the same point to six decimal
places, it already decided they are the same place. The duplicate is not a
geography question, it is a bookkeeping one, and the evidence is in the
corpus rather than in anybody's opinion about medieval spelling.

Measured 2026-09-26 on the served corpus and unchanged on 2026-09-28: 736
geocoded places, **37 coordinates shared by two or more records, 46 surplus
records, 731 entries sitting on the smaller record of a pair**. Westminster
is the worst:

    Westminster   182,931 entries   Middlesex
      Westminister     82           Greater London
      Wostminster      53           Greater London
      Wetminster        5           Greater London
      Wesminster        4           Greater London

Four OCR misreadings, all at 51.50098,-0.126143 -- byte-identical to the
real record's coordinates -- and the county on all four reads **Greater
London**, an administrative unit created in 1965, on a corpus that ends in
1509. That is where the register's "counties that did not exist" line comes
from: it is not a county problem at all, it is this.

WHAT THIS DOES, AND WHAT ANSWERS IT

It reports. It merges nothing and marks nothing. NEVER DELETE A READING: a
place named four ways in four entries is four readings of the rolls, and
this project's answer to a duplicate has always been to MARK it and
collapse at view time, the way duplicate scans are handled.

The pass that does the marking is `etl.placefold`, and this report now
states **how much of the fault it has answered**. Three numbers, because
each can move on its own:

  * the surplus, against a CEILING, so the fault cannot grow quietly;
  * how many of the surplus are MARKED, against a FLOOR, so a rule that has
    stopped firing says so instead of passing quietly -- this project has
    shipped a check that matched nothing and read as a pass;
  * how many are left, named, because those are the questions for a person.

The finder, the name threshold and the verdicts are imported from
`etl.placefold` rather than restated here, so the report and the fold cannot
come to disagree about which clusters are one name.

    python3 scripts/places_that_are_one_place.py --db data/rolls_current.db

Read-only. Exits 1 if the surplus exceeds the ceiling or the marked share
falls under the floor.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl.canonical import place_marked                     # noqa: E402
from etl.db import connect                                 # noqa: E402
from etl.placefold import (NEAR, EmptyEvidence,            # noqa: E402
                           coordinate_clusters, fold_verdicts, marks,
                           name_fold, similarity)

#: Surplus records allowed before this fails. 46 measured on 2026-09-26;
#: the ceiling is the measurement plus a little air, NOT a round number, so
#: that a rebuild which doubles the fault is caught rather than tolerated.
CEILING = 55

#: The share of the surplus that must be MARKED once the marking pass has
#: run at all. 24 of 46 is 52.2% and the other 22 are refusals that need a
#: person, so this is the measurement minus a little air. A corpus with no
#: `location_identity` table has not run the pass and is not judged; one
#: that has run it and then stopped marking is the silent failure this
#: floor exists to catch.
MARKED_FLOOR = 0.50

# Kept for callers and tests that learned these names here before the rule
# moved into etl.placefold. One definition, two spellings of its name.
_fold = name_fold
_NEAR = NEAR


def clusters(conn):
    """Kept as the old name; the rule itself is `etl.placefold`'s."""
    return coordinate_clusters(conn)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="places_that_are_one_place",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--ceiling", type=int, default=CEILING)
    ap.add_argument("--floor", type=float, default=MARKED_FLOOR)
    a = ap.parse_args(argv)

    conn = connect(a.db, readonly=True)
    try:
        total, cl = coordinate_clusters(conn)
        folded = marks(conn)
        ran = place_marked(conn)
        try:
            _, refused = fold_verdicts(conn)
            # this report is the coordinate finder's; the spelling finder's
            # refusals are in the ledger with their own reasons
            refused = [r for r in refused if r.get("rule") == "coordinate"]
        except EmptyEvidence as exc:
            refused, evidence = [], str(exc)
        else:
            evidence = ""
    finally:
        conn.close()

    surplus = sum(len(c["records"]) - 1 for c in cl)
    adrift = sum(c["adrift"] for c in cl)
    same = [c for c in cl if c["one_name"]]
    other = [c for c in cl if not c["one_name"]]
    marked = sum(1 for c in cl for r in c["records"][1:]
                 if r["slug"] in folded)
    still = sum(r["n"] for c in cl for r in c["records"][1:]
                if r["slug"] not in folded)

    print(f"geocoded places              {total:,}")
    print(f"coordinates shared by 2+     {len(cl):,}")
    print(f"surplus records              {surplus:,}   (ceiling {a.ceiling})")
    print(f"entries on the smaller record {adrift:,}")
    print(f"  marked and folded at view time  {marked:,}"
          f"   ({marked / surplus:.1%} of the surplus, floor {a.floor:.0%})"
          if surplus else "  nothing surplus")
    print(f"  still their own place           {surplus - marked:,}"
          f"   carrying {still:,} entries")
    if evidence:
        print(f"  the fold cannot run here: {evidence}")
    print()
    print(f"-- {len(same)} clusters whose names reduce to ONE name --")
    for c in same[:12]:
        head = c["records"][0]
        print(f"  {head['canonical_name']!r} ({head['n']:,}, {head['county']})"
              f"  +{c['adrift']:,} on {len(c['records'])-1}")
        for r in c["records"][1:]:
            mark = "folded" if r["slug"] in folded else "OPEN  "
            print(f"    {mark}  {r['n']:6,}  {r['canonical_name']!r:<22}"
                  f" county={r['county']!r}")
    if other:
        print()
        print(f"-- {len(other)} clusters that may be DIFFERENT places sharing a"
              " rounded coordinate; these need an eye, not a rule --")
        for c in other[:8]:
            names = ", ".join(
                f"{r['canonical_name']!r}"
                f" ({similarity(c['records'][0]['canonical_name'], r['canonical_name']):.2f})"
                if i else repr(r["canonical_name"])
                for i, r in enumerate(c["records"]))
            print(f"  {c['xy']}  {names}")
    if refused:
        print()
        print(f"-- {len(refused)} surplus records the fold REFUSED, and why --")
        for r in sorted(refused, key=lambda x: -x["variant_entries"])[:12]:
            why = ("two names at one coordinate" if not r["one_name"]
                   else f"the editors' index says {r['verdict']}")
            print(f"  {r['variant_name']!r:<24} -> {r['head_name']!r:<20}"
                  f" {r['variant_entries']:>5,}  {why}")

    bad = False
    if surplus > a.ceiling:
        print(f"\nOVER THE CEILING: {surplus} surplus records against"
              f" {a.ceiling}. Something has made this worse.", file=sys.stderr)
        bad = True
    if ran and surplus and marked / surplus < a.floor:
        print(f"\nUNDER THE FLOOR: {marked} of {surplus} surplus records are"
              f" marked, {marked / surplus:.1%} against {a.floor:.0%}."
              " The fold has run here before and is no longer firing.",
              file=sys.stderr)
        bad = True
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
