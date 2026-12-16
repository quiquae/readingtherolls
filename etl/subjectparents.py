"""Give the biggest printed-index heads a place in the tree.

THE TWO VOCABULARIES

This corpus is tagged twice over. `etl/taxonomy.py` builds a hand-shaped tree
of 108 nodes in twelve facets, assigned from the entry text: `sheriff`,
`assize`, `mortmain`, `skinner`. `etl/indexheads.py` imports the 6,000 subject
heads the Victorian editors printed in their own General Indexes: `pardon`,
`coroners`, `skinners`, `murage`. The second is the better vocabulary --
people who had READ the rolls made it -- and every one of its heads arrives
with `parent_id` NULL, at depth 0, a root of nothing.

So `/tag/coroner` and `/tag/coroners` are two pages for one concept, neither
knowing about the other, and `/tag/pardon` -- 22,831 entries, the largest tag
in the corpus -- has no breadcrumb, no siblings and nowhere to go.

WHY ONLY THE TOP FIFTY

Measured in docs/WORK_LEDGER.md section H: the top 20 heads carry 45.7% of all
tag assignments and the top 50 carry 66.4%, while 2,419 of 6,183 heads touch
fewer than ten entries. Shaping the whole 6,000 would be a nineteenth-century
index rewritten by a machine. Shaping the top fifty is about twenty real
judgments and reaches two thirds of the tagging.

WHAT A REFUSAL MEANS, AND WHY THERE ARE THIRTEEN

Thirteen of the fifty-two get NO parent, and the file says why for each. Most
are places (Gascony, Ireland, Cloyne) or families (Badelesmere, Albemarle):
this project's rule is that the site draws one picture of a thing once, and
`/place/` and `/person/` already draw those. One (`judicio`) is a fragment of
a Latin formula the index printed as a head. Leaving a head flat with a
recorded reason is a decision; forcing it under a facet to make the file look
finished is not.

THE FILE IS THE DECISION

data/aalt/subject_parent_decisions.csv, the same contract as
place_decisions.csv and county_decisions.csv: status + decided_by + note.
Set a row's status to `rejected` and re-run and that parent is gone.

Unlike a place merge, this pass is ADDITIVE AND REVERSIBLE -- it sets
`parent_id` where it is NULL and never touches `entry_tag` -- so it applies
rows at `proposed` as well as `confirmed`. Nothing is deleted, and putting a
row back to `rejected` puts the head back where it was.

    python3 -m etl.subjectparents data/rolls_public_demo.db --dry-run
    python3 -m etl.subjectparents data/rolls_public_demo.db
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

from .db import connect

REPO = Path(__file__).resolve().parent.parent
DECISIONS = REPO / "data" / "aalt" / "subject_parent_decisions.csv"

# `rejected` is the owner's veto. Everything else applies, because this pass
# only ever adds a parent link and can be undone by editing one cell.
SKIP_STATUS = {"rejected"}


def decisions(path: Path = DECISIONS) -> list[dict]:
    if not path.exists():
        return []
    return [r for r in csv.DictReader(open(path, encoding="utf-8"))
            if (r.get("status") or "").strip().lower() not in SKIP_STATUS]


def plan(conn, rows: list[dict]) -> dict:
    """What this would do, without doing it. Every refusal is named."""
    have = {r[0]: (r[1], r[2]) for r in
            conn.execute("SELECT tag_id, parent_id, facet FROM taxonomy")}

    creates, moves, absent, already, refused = [], [], [], [], []
    # structural rows first: a branch may be the parent of a leaf below it
    for r in rows:
        tag, kind = r["tag_id"].strip(), (r["kind"] or "").strip()
        if r["verdict"] != "create":
            continue
        if tag in have:
            already.append(tag)
            continue
        parent = (r["parent_id"] or "").strip() or None
        facet = tag if kind == "facet" else (have.get(parent, (None, None))[1]
                                             or parent or tag)
        creates.append(dict(tag_id=tag, parent_id=parent, facet=facet,
                            label=r["label"].strip(), kind=kind))
        have[tag] = (parent, facet)

    for r in rows:
        tag = r["tag_id"].strip()
        if r["verdict"] == "create":
            continue
        if tag not in have:
            # a smaller corpus need not hold every head; not an error
            absent.append(tag)
            continue
        if r["verdict"] == "no-parent":
            refused.append(tag)
            continue
        parent = (r["parent_id"] or "").strip()
        if parent not in have:
            raise SystemExit(f"{tag}: parent {parent!r} is in no row of"
                             f" {DECISIONS.name} and no row of taxonomy")
        if have[tag][0] == parent:
            already.append(tag)
            continue
        moves.append((parent, have[parent][1], tag))

    return dict(creates=creates, moves=moves, absent=absent,
                already=already, refused=refused)


def apply(conn, p: dict) -> dict:
    for c in p["creates"]:
        conn.execute(
            "INSERT INTO taxonomy (tag_id, parent_id, facet, label, depth,"
            " n_entries, kind) VALUES (?,?,?,?,0,0,?)",
            (c["tag_id"], c["parent_id"], c["facet"], c["label"], c["kind"]))
    # A head keeps its own facet label in `facet` today ('subject'). Moving it
    # under a facet node without moving the column leaves /tag/<id> claiming a
    # facet its ancestors do not share, so the column follows the parent.
    for parent, facet, tag in p["moves"]:
        conn.execute("UPDATE taxonomy SET parent_id = ?, facet = ?"
                     " WHERE tag_id = ?", (parent, facet, tag))
    from . import taxonomy
    # NOT committed here: main() still has to prove entry_tag is untouched
    # and that every node can find itself, and a commit would put this pass
    # beyond its own rollback.
    return taxonomy.rebuild_closure(conn, commit=False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db", help="corpus database (REQUIRED, no default)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    rows = decisions()
    if not rows:
        print(f"no rows in {DECISIONS.name}")
        return 0
    conn = connect(a.db)
    # THIS PASS MUST NOT TOUCH A SINGLE TAG ROW. Counted, not asserted in a
    # comment: taxonomy.rebuild_closure rewrites the whole closure table, and
    # a closure that lost a self-row would silently empty a tag page.
    before_tags = conn.execute("SELECT count(*) FROM entry_tag").fetchone()[0]
    before_tagged = conn.execute(
        "SELECT count(DISTINCT entry_id) FROM entry_tag").fetchone()[0]

    p = plan(conn, rows)
    print(f"{len(rows):,} decisions in {DECISIONS.name}")
    print(f"  create   {len(p['creates']):>3}  new facet and branch nodes")
    print(f"  parent   {len(p['moves']):>3}  heads onto an existing node")
    print(f"  refuse   {len(p['refused']):>3}  heads left flat, each with a reason")
    print(f"  settled  {len(p['already']):>3}  already where the file wants them")
    if p["absent"]:
        print(f"  absent   {len(p['absent']):>3}  heads this corpus does not hold"
              f" ({', '.join(p['absent'][:6])}"
              f"{', ...' if len(p['absent']) > 6 else ''})")
    if a.dry_run:
        conn.close()
        print("--dry-run: nothing written.")
        return 0
    if not p["creates"] and not p["moves"]:
        conn.close()
        print("nothing to do.")
        return 0

    clo = apply(conn, p)
    after_tags = conn.execute("SELECT count(*) FROM entry_tag").fetchone()[0]
    after_tagged = conn.execute(
        "SELECT count(DISTINCT entry_id) FROM entry_tag").fetchone()[0]
    missing_self = conn.execute(
        "SELECT count(*) FROM taxonomy t WHERE NOT EXISTS (SELECT 1 FROM"
        " taxonomy_closure c WHERE c.ancestor=t.tag_id AND c.descendant=t.tag_id"
        ")").fetchone()[0]
    if (after_tags, after_tagged) != (before_tags, before_tagged) or missing_self:
        conn.rollback(); conn.close()
        print(f"REFUSED: entry_tag {before_tags:,} -> {after_tags:,},"
              f" entries tagged {before_tagged:,} -> {after_tagged:,},"
              f" nodes with no self-row {missing_self}. Rolled back.")
        return 1
    print(f"  taxonomy nodes {clo['nodes']:,}, closure {clo['closure']:,} rows,"
          f" deepest path {clo['max_depth']}")
    if clo["orphans"]:
        print(f"  WARNING: {len(clo['orphans'])} nodes name a parent that does"
              f" not exist: {', '.join(clo['orphans'][:8])}")
    conn.commit()
    print(f"  entry_tag untouched at {after_tags:,} rows over"
          f" {after_tagged:,} entries")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
