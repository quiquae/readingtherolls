#!/usr/bin/env python3
"""An office whose place stops mid-word is the scan losing the rest of it.

    /person/hugh-le-despenser
      Earl of Winchester   260 entries
      Earl of Wyncestre      1
      Earl of Win            2      <- the same earldom, at a third URL

"1325 to 1463 Earl of Pembroke 351 entries / 1346 to 1347 Earl of Penbruch 4
entries / 1351 Earl of Pem 1 entry" (10 August). Two of the rows already in
data/aalt/title_merges.csv are "earl of pem" and "earl of penbruch" -- the
exact two strings the owner typed. THE EXAMPLE WAS FIXED AND THE RULE WAS
NOT, and a fold that happens only where a curator has already reached cannot
ever catch the next one.

etl/offices.py holds the rule ("a line that broke mid-name") and the served
corpus was built before it, so 8,531 offices still carry the pieces. This
measures them against the corpus that is actually serving and writes the
folds into the file BOTH the build and the page read, so the earldom stops
standing in three pieces today rather than at the next rebuild.

WHAT IT REQUIRES BEFORE IT PROPOSES ANYTHING. A prefix alone is a guess:
"North" prefixes two real counties, and "Ely" is a place in its own right.
So all four of these must hold.

  1. SAME TITLE. "Earl of Win" can only be an earldom.
  2. A STRICT, SHORT PREFIX. The stub is at most MAX_STUB characters and the
     full place is longer. A stub is what a broken line leaves, not an
     abbreviation someone chose.
  3. ONE CANDIDATE. "Countess of War" prefixes Warwick AND Warenne; "Canon
     of Ca" prefixes Cambray AND Cashel. Ambiguous stubs are reported and
     never folded, because picking the bigger one is inventing a reading.
  4. THE SAME MAN HOLDS BOTH, or the stub holds nothing at all. This is the
     corroboration etl/offices.py asks for too: Hugh le Despenser is earl of
     Winchester and "earl of Win" in the same roster, which is what makes it
     one earldom rather than two places that start alike.

WHY THESE ROWS ACT RATHER THAN ASK. etl.io's contract is that a machine
proposes and a human disposes, AND that "a pass measured settled" may act --
which is how data/aalt/title_merges.csv already carries "Sheriff of Notting"
-> "Sheriff of Nottingham and Derby" at `acted`, written by etl.offices on
exactly this evidence. A row left at `proposed` folds nothing
(etl.offices.load_merges reads only etl.io.ACTIONABLE), so proposing here
would have left the earldom in three pieces on the page while the file said
it knew better.

Folding a truncation destroys nothing: no entry moves, no holder is lost, and
setting the row to `rejected` puts the stub back. A curator's verdict is never
overwritten in either direction -- upsert_decision_csv leaves existing rows
exactly as they are, and act_on_proposals moves a row only out of `proposed`.

    python3 scripts/office_truncations.py --db data/rolls_public_demo.db
    python3 scripts/office_truncations.py --db data/rolls_public_demo.db --apply
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.db import connect                                        # noqa: E402
from etl.io import act_on_proposals, upsert_decision_csv          # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                   "data", "aalt", "title_merges.csv")
COLS = ["head", "variant", "title", "head_index_volumes",
        "variant_index_volumes", "shared_holders", "evidence", "status",
        "decided_by", "note"]

# A stub this long or shorter is a broken line. Four would take in "Warw",
# which is an abbreviation a clerk might write; three is where the corpus's
# own examples sit (war, hun, suf, win, bor, dub, mar, wor, dun, cam, sta).
MAX_STUB = 3


def offices(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT o.id, o.canonical_name, o.title, o.of_place,"
        "  (SELECT COUNT(*) FROM office_holder_entries x"
        "     WHERE x.office_id = o.id) AS entries"
        " FROM offices o WHERE o.of_place IS NOT NULL AND o.of_place <> ''"
    ).fetchall()
    return [dict(r) for r in rows]


def holders(conn, office_id: int) -> set:
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT person_id FROM office_holder_entries"
        " WHERE office_id = ?", (office_id,))}


def find(conn) -> tuple[list[dict], list[str]]:
    """(folds to propose, ambiguous stubs to report and not fold)."""
    by_title: dict = {}
    for o in offices(conn):
        by_title.setdefault((o["title"] or "").strip().lower(), []).append(o)

    proposals, ambiguous = [], []
    for title, group in sorted(by_title.items()):
        if len(group) < 2:
            continue
        for stub in group:
            place = (stub["of_place"] or "").strip().lower()
            if not place or len(place) > MAX_STUB:
                continue
            longer = [o for o in group
                      if o["id"] != stub["id"]
                      and len((o["of_place"] or "").strip()) > len(place)
                      and (o["of_place"] or "").strip().lower().startswith(place)]
            if not longer:
                continue
            # THE HOLDER IS THE DISAMBIGUATOR, not a count of entries.
            #
            # "Earl of Win" prefixes Winchester, "Winchester and Constable"
            # AND Windsor, so on the string alone it is three-way ambiguous
            # and this refused to fold it -- while the complaint that named
            # it was about ONE MAN'S roster, where two of the three do not
            # appear at all. Picking the biggest would be inventing a
            # reading. Asking who holds it is evidence: the man who is "earl
            # of Win" is the earl of Winchester, in the same entries, and
            # holds no Windsor.
            #
            # So the candidates are narrowed to those a holder of the stub
            # also holds. One left is a reading; several is still ambiguous
            # and stays unfolded.
            stub_holders = holders(conn, stub["id"])
            witnessed = [o for o in longer
                         if stub_holders & holders(conn, o["id"])]
            if len(witnessed) > 1:
                ambiguous.append(
                    f"{stub['canonical_name']} is held by men who also hold "
                    + ", ".join(sorted(o["canonical_name"] for o in witnessed))
                    + ": not folded")
                continue
            if not witnessed:
                if stub["entries"]:
                    ambiguous.append(
                        f"{stub['canonical_name']} prefixes "
                        + ", ".join(sorted(o["canonical_name"]
                                           for o in longer))
                        + f" and no man holds both"
                        f" ({stub['entries']} entries): not folded")
                    continue
                # A stub with NO entries names nobody, so no holder can
                # witness it. Fold only where the string is unambiguous.
                if len(longer) > 1:
                    ambiguous.append(
                        f"{stub['canonical_name']} holds nothing and could be"
                        f" any of "
                        + ", ".join(sorted(o["canonical_name"]
                                           for o in longer))
                        + ": not folded")
                    continue
                witnessed = longer
            head = witnessed[0]
            shared = stub_holders & holders(conn, head["id"])
            proposals.append({
                "head": head["canonical_name"],
                "variant": stub["canonical_name"],
                "title": (stub["title"] or "").strip(),
                "head_index_volumes": "",
                "variant_index_volumes": "",
                "shared_holders": len(shared),
                "evidence": (
                    f"a line that broke mid-name; '{head['canonical_name']}'"
                    f" carries {head['entries']:,} entries and"
                    f" '{stub['canonical_name']}' {stub['entries']:,};"
                    f" {len(shared)} holders in common"),
                "status": "acted",
                "decided_by": "scripts/office_truncations.py",
                "note": ("the place stops mid-word and one longer place on the"
                         " same title continues it; folded onto the name the"
                         " corpus attests"),
            })
    return proposals, ambiguous


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True, help="corpus database (REQUIRED)")
    ap.add_argument("--apply", action="store_true",
                    help=f"write proposals into {os.path.basename(OUT)}")
    a = ap.parse_args(argv)

    conn = connect(a.db, readonly=True)
    try:
        proposals, ambiguous = find(conn)
    finally:
        conn.close()

    print(f"{len(proposals)} truncations to fold, {len(ambiguous)} left alone")
    for p in proposals[:12]:
        print(f"  {p['variant']:<34} -> {p['head']}   "
              f"({p['shared_holders']} holders in common)")
    if len(proposals) > 12:
        print(f"  ... and {len(proposals) - 12} more")
    for w in ambiguous[:8]:
        print(f"  ~ {w}")
    if len(ambiguous) > 8:
        print(f"  ~ ... and {len(ambiguous) - 8} more")
    if not a.apply:
        print("\nnot written. --apply to write them.")
        return 0
    added = upsert_decision_csv(OUT, COLS, proposals, ("head", "variant"))
    # Any row an earlier run left at `proposed` is moved now, with its
    # grounds. act_on_proposals will not touch a row a curator has confirmed
    # or rejected, so re-running is safe and a veto is permanent.
    moved = act_on_proposals(
        OUT, ("head", "variant"),
        {(p["head"].lower(), p["variant"].lower()): p["evidence"]
         for p in proposals},
        by="scripts/office_truncations.py")
    print(f"\n{added} new rows in {os.path.basename(OUT)}, {moved} moved out"
          f" of proposed; {len(proposals) - added - moved} were already"
          f" decided there.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
