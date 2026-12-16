"""Which relationship words the rolls use, and where each one puts a person.

`person_relationships` holds 20 role words over 252,581 rows, and a page that
draws a person's circle has to know two things about each of them that the
column itself does not say: whether it is a MARRIAGE, a FAMILY tie or neither,
and whether the other party stands above, beside or below. Both are derived
here, from the corpus, and written to a decisions file a curator can overrule.

Three measurements answer it, and each is carried on the row as evidence.

1. THE EVENT MIX SEPARATES MARRIAGE FROM DESCENT. 40.6% of `wife` and
   `husband` rows carry `marriage` or `dower` and none carry `inheritance`;
   13.6% of `father` rows and 15.4% of `son` rows carry `inheritance` and none
   carry marriage. The two families of words never overlap, so the event the
   clause was read from names the kind without anybody typing a list.

2. THE ROW ON THE OTHER END NAMES THE COUNTERPART. Asked of the same pair in
   the same entry, `father` meets `son` 51,072 times and `daughter` 4,247;
   `wife` meets `husband` 46,313. 99.6% of the 89,550 directed pairs carry a
   row in both directions, which is why the website reads the counterpart's own
   word rather than reversing one, and why this file's `other_is` is only the
   0.4% fallback.

   IT IS NOT ALWAYS A MEASUREMENT. `etl.people` writes the reciprocal row with
   `_RECIP.get(role, role)`, so a role that map does not carry ("mother",
   "uncle", "nephew", "heir") gets ITSELF copied onto the other end: `mother`
   meets `mother` 584 times, which is the writer's default and not something
   the rolls say. Those rows are marked `unrecorded` and propose no counterpart
   at all, because proposing "mother" as the word for a mother's child would be
   a plain falsehood dressed as a measurement.

3. THE ATTESTED YEARS SAY WHICH WAY A GENERATION RUNS. Comparing the first year
   each end of a pair is attested in, the other party of a `daughter` row is
   earlier in 2,661 pairs against 235 (mean 39.4 years earlier: a parent), and
   of a `father` row later on average by 4.3 years (a child). Where the split
   is even the corpus is not answering, and the row says `level` and says why.

Nothing is written to the corpus. The file is
``data/aalt/kin_roles.csv`` in the project's machine-proposes / human-disposes
format: a rerun never touches a row a person has already ruled on, and
``load()`` prefers the curator's column every time.

Usage:
    python3 -m etl.kinwords --db data/rolls_public_demo.db
"""
from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys

from etl.db import connect as db_connect
from etl.io import log, upsert_decision_csv
# The map that WROTE the reciprocal rows. Imported rather than copied so this
# pass can tell a measured counterpart from the writer's own default; a second
# copy here would drift and the distinction would quietly stop working.
from etl.people import _RECIP as WRITER_RECIPROCAL

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "data", "aalt", "kin_roles.csv")
DECIDED_BY = "claude-opus-5"

COLS = ["role", "rows", "linked", "people", "kind", "side", "other_is",
        "other_is_basis", "with_marriage", "with_inheritance", "no_event",
        "years_other_minus_self", "other_later", "other_earlier",
        "status", "decided_by", "note"]

# The three kinds the owner asked the page to keep apart.
MARRIAGE = "marriage"     # the clause is a marriage or a dower settlement
FAMILY = "family"         # blood or a stated kinship
OTHER = "other"           # a tie the rolls state that is neither of those

# Where the counterpart is drawn, relative to the person whose page it is.
# Named SIDE_* because OUT is already this module's output path, and the two
# collided silently: the pass wrote its file to ./out.
SIDE_UP, SIDE_LEVEL, SIDE_DOWN, SIDE_OUT = "up", "level", "down", "out"

# How lopsided the attested years must be before they are read as a generation.
# The descent words split 92%/8% (daughter), 56%/44% (father) and 47%/53%
# (son); the words that really are symmetric split exactly 50/50,
# because every one of their rows has a mirror row. Two thirds is the gap
# between the two behaviours.
GENERATION_SPLIT = 0.60
# Below this many measurable pairs a split is noise. `cousin` has 4.
MIN_PAIRS = 20


def derive(conn: sqlite3.Connection) -> list[dict]:
    """One row per role word the corpus actually uses, with its verdicts."""
    counts = {r["role"]: dict(r) for r in conn.execute(
        "SELECT role, COUNT(*) AS rows_all,"
        " SUM(CASE WHEN related_person_id IS NOT NULL THEN 1 ELSE 0 END) AS linked,"
        " COUNT(DISTINCT CASE WHEN related_person_id IS NOT NULL"
        "   THEN person_id END) AS people,"
        " SUM(CASE WHEN event_type IN ('marriage','dower') THEN 1 ELSE 0 END) AS marr,"
        " SUM(CASE WHEN event_type = 'inheritance' THEN 1 ELSE 0 END) AS inh,"
        " SUM(CASE WHEN event_type IS NULL THEN 1 ELSE 0 END) AS none_ev"
        " FROM person_relationships GROUP BY role")}
    recip = _counterparts(conn)
    years = _year_gaps(conn)

    out = []
    for role in sorted(counts, key=lambda r: -counts[r]["rows_all"]):
        c = counts[role]
        linked = c["linked"] or 0
        n = c["rows_all"] or 1
        marr_share = c["marr"] / n
        inh_share = c["inh"] / n
        # 1. The kind, from the event the clause was read out of.
        if marr_share:
            kind = MARRIAGE
        elif inh_share or role in WRITER_RECIPROCAL or recip.get(role):
            kind = FAMILY
        else:
            kind = OTHER
        # 2. The counterpart's word, and whether it was measured or defaulted.
        top, basis = recip.get(role, (None, "none"))
        # 3. Which way the generation runs, from the attested years.
        y = years.get(role) or {"later": 0, "earlier": 0, "mean": None}
        side, note = _side(kind, linked, y, basis)
        out.append({
            "_counterpart": top,
            "role": role, "rows": c["rows_all"], "linked": linked,
            "people": c["people"] or 0, "kind": kind, "side": side,
            "other_is": top or "", "other_is_basis": basis,
            "with_marriage": f"{100 * marr_share:.1f}",
            "with_inheritance": f"{100 * inh_share:.1f}",
            "no_event": f"{100 * c['none_ev'] / n:.1f}",
            "years_other_minus_self": ("" if y["mean"] is None
                                       else f"{y['mean']:.1f}"),
            "other_later": y["later"], "other_earlier": y["earlier"],
            "status": "proposed", "decided_by": DECIDED_BY, "note": note})
    _carry_across_counterparts(out)
    for r in out:
        r.pop("_counterpart", None)
    return out


def _carry_across_counterparts(rows: list[dict]) -> None:
    """A decided generation decides its counterpart's, the other way up.

    Only ONE descent word has years lopsided enough to read on its own:
    `daughter`, whose other party is earlier in 2,661 dated pairs against 235.
    `father` splits 18,204/14,096 and `son` 13,677/15,359, which is a father
    and his son turning up in the same business, not a generation. But the
    corpus states that `daughter` meets `father` 4,247 times and `father` meets
    `son` 51,072, and if the party at the far end of a daughter's row is above
    her, then the party at the far end of her father's row is below him. So the
    one decisive measurement carries along the counterparts the corpus itself
    recorded, two hops, and `father` and `son` are placed by it rather than by
    a word this file typed.
    """
    flip = {SIDE_UP: SIDE_DOWN, SIDE_DOWN: SIDE_UP}
    by_role = {r["role"]: r for r in rows}
    settled = {r["role"] for r in rows if r["side"] in flip}
    while True:
        spread = False
        for r in list(rows):
            if r["role"] not in settled:
                continue
            other = by_role.get(r["_counterpart"] or "")
            if (other is None or other["side"] != SIDE_LEVEL
                    or other["other_is_basis"] != "measured"
                    # A marriage is the same generation whatever else points at
                    # it. Without this, one entry that states a marriage and a
                    # parentage together makes `wife` the counterpart of
                    # `father` and stands the marriage on its end.
                    or other["kind"] == MARRIAGE):
                continue
            other["side"] = flip[r["side"]]
            other["note"] = (f"the counterpart of {r['role']}, which the years"
                             f" place {r['side']}")
            settled.add(other["role"])
            spread = True
        if not spread:
            return


def _side(kind: str, linked: int, y: dict, basis: str) -> tuple[str, str]:
    """Where to draw the counterpart, and the sentence that justifies it."""
    if not linked:
        return SIDE_OUT, "no row of this role names a person record"
    if kind == MARRIAGE:
        return SIDE_LEVEL, "married, so the same generation"
    if kind == OTHER:
        return SIDE_OUT, "not a kinship"
    seen = y["later"] + y["earlier"]
    if seen < MIN_PAIRS:
        return SIDE_LEVEL, f"only {seen} pairs carry dates on both ends"
    if y["later"] / seen >= GENERATION_SPLIT:
        return SIDE_DOWN, (f"the other party is attested later in {y['later']} of"
                      f" {seen} dated pairs")
    if y["earlier"] / seen >= GENERATION_SPLIT:
        return SIDE_UP, (f"the other party is attested earlier in {y['earlier']} of"
                    f" {seen} dated pairs")
    if basis == "unrecorded":
        return SIDE_LEVEL, (f"the years split {y['later']}/{y['earlier']} and the"
                       f" reciprocal row was defaulted, so neither says which"
                       f" way this runs")
    return SIDE_LEVEL, f"the years split {y['later']}/{y['earlier']}"


def _counterparts(conn: sqlite3.Connection) -> dict:
    """role -> (the commonest word on the other end, how it got there).

    `measured` where the rolls put a different word there; `unrecorded` where
    the only thing on the other end is this same word and `etl.people` has no
    reciprocal for it, which is that writer copying the role rather than the
    corpus stating anything.
    """
    seen: dict[str, dict[str, int]] = {}
    for r in conn.execute(
            "SELECT a.role AS here, b.role AS there, COUNT(*) AS n"
            " FROM person_relationships a"
            " JOIN person_relationships b ON b.entry_id = a.entry_id"
            "  AND b.person_id = a.related_person_id"
            "  AND b.related_person_id = a.person_id"
            " WHERE a.related_person_id IS NOT NULL GROUP BY 1, 2"):
        seen.setdefault(r["here"], {})[r["there"]] = r["n"]
    out = {}
    for role, tally in seen.items():
        top = max(tally, key=lambda k: (tally[k], k))
        if top == role and role not in WRITER_RECIPROCAL:
            out[role] = (None, "unrecorded")
        else:
            out[role] = (top, "measured")
    return out


def _year_gaps(conn: sqlite3.Connection) -> dict:
    """role -> how the two ends' first attested years compare.

    Taken from the entries themselves rather than `persons.date_min`, which is
    text of varying length and not populated for every record here.
    """
    return {r["role"]: {"later": r["later"] or 0, "earlier": r["earlier"] or 0,
                        "mean": r["mean_gap"]}
            for r in conn.execute(
        "WITH firsts AS (SELECT ep.person_id AS pid,"
        "   MIN(CAST(substr(e.entry_date, 1, 4) AS INTEGER)) AS y"
        "   FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
        "   WHERE e.entry_date IS NOT NULL AND length(e.entry_date) >= 4"
        "   GROUP BY ep.person_id)"
        " SELECT pr.role AS role, AVG(fb.y - fa.y) AS mean_gap,"
        "  SUM(CASE WHEN fb.y > fa.y THEN 1 ELSE 0 END) AS later,"
        "  SUM(CASE WHEN fb.y < fa.y THEN 1 ELSE 0 END) AS earlier"
        " FROM person_relationships pr"
        " JOIN firsts fa ON fa.pid = pr.person_id"
        " JOIN firsts fb ON fb.pid = pr.related_person_id"
        " WHERE pr.related_person_id IS NOT NULL GROUP BY pr.role")}


def write(rows: list[dict], path: str = OUT) -> int:
    return upsert_decision_csv(path, COLS, rows, ("role",))


_CACHE: tuple | None = None


def load(path: str = OUT) -> dict:
    """role -> {kind, side, other_is}, the curator's file winning.

    A role the file does not carry is not an error: the website falls back to
    OTHER/OUT, which draws the person on the outside and still prints the word
    the rolls used. Cached against the file's mtime, because every person page
    asks for it and the file is 20 rows.
    """
    global _CACHE
    try:
        stamp = os.path.getmtime(path)
    except OSError:
        return {}
    if _CACHE and _CACHE[0] == (path, stamp):
        return _CACHE[1]
    out: dict[str, dict] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            role = (r.get("role") or "").strip().lower()
            if not role or (r.get("status") or "").strip().lower() == "rejected":
                continue
            out[role] = {"kind": (r.get("kind") or OTHER).strip(),
                         "side": (r.get("side") or SIDE_OUT).strip(),
                         "other_is": (r.get("other_is") or "").strip()}
    _CACHE = ((path, stamp), out)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.kinwords", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    try:
        rows = derive(conn)
    finally:
        conn.close()
    added = write(rows, args.out)
    for kind in (MARRIAGE, FAMILY, OTHER):
        words = [r["role"] for r in rows if r["kind"] == kind]
        log(f"  {kind}: {', '.join(words)}", args.quiet)
    log(f"{len(rows)} role words, +{added} new -> {args.out}", args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
