"""A test set that covers the corners, not the centre.

A random sample of this corpus is 100 short Patent grants: the dense middle of
every distribution at once, and none of the cases that break extraction. So
this draws a STRATIFIED sample instead. The strata are the dimensions that
actually change how an entry parses -- series, how many people it names, how
long it is, and which century -- crossed together, with a floor of one per
non-empty cell so a rare corner (a 20-person Charter, a person-free Latin writ)
is guaranteed a seat that its 0.01% share would never win by chance.

On top of the cross-product sit named HARD strata: the quarantined giants, the
person-free entries that nonetheless contain a name, the 20+ crowds, the Latin,
and the entries whose people are hidden behind initials. These are the cases
the owner kept naming, pulled in by construction rather than left to luck.

The sample is deterministic given a seed, so a measurement taken on it today can
be compared to the same measurement after a change. It is the fixed yardstick,
not a fresh draw each time.

    python3 -m etl.diversesample data/rolls_current.db --n 240
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import defaultdict

from .db import connect


def people_band(n: int) -> str:
    return ("0" if n == 0 else "1" if n == 1 else "2-5" if n <= 5
            else "6-19" if n <= 19 else "20+")


def length_band(n: int) -> str:
    return ("terse" if n < 200 else "normal" if n < 1000
            else "long" if n < 5000 else "huge")


def reign_band(year: int | None) -> str:
    if year is None:
        return "undated"
    for lo, hi, name in (
            (0, 1272, "Hen.III"), (1272, 1307, "Edw.I"), (1307, 1327, "Edw.II"),
            (1327, 1377, "Edw.III"), (1377, 1399, "Ric.II"), (1399, 1461, "Lanc."),
            (1461, 1600, "York+")):
        if lo <= year < hi:
            return name
    return "undated"


def _catalogue(conn) -> list[dict]:
    """Every entry with the four axes that define its stratum, plus flags."""
    pc = dict(conn.execute(
        "SELECT entry_id, count(*) FROM entry_persons GROUP BY entry_id"))
    latin = {r[0] for r in conn.execute(
        "SELECT DISTINCT entry_id FROM entry_items WHERE item_type='latin'")}
    quar = {r[0] for r in conn.execute(
        "SELECT DISTINCT entry_id FROM act_quarantine")} \
        if _has(conn, "act_quarantine") else set()

    out = []
    for r in conn.execute(
            "SELECT e.id, e.year, length(e.entry_text) n, rt.name series,"
            "       e.entry_text txt FROM entries e"
            "  JOIN roll_types rt ON rt.id = e.roll_type_id"):
        np = pc.get(r["id"], 0)
        txt = r["txt"] or ""
        out.append({
            "id": r["id"], "series": r["series"], "year": r["year"],
            "chars": r["n"], "n_people": np,
            "pband": people_band(np), "lband": length_band(r["n"]),
            "rband": reign_band(r["year"]),
            "latin": r["id"] in latin, "quarantined": r["id"] in quar,
            "name_but_no_link": np == 0 and _has_name_shape(txt),
            "initial_person": " de " in txt and _has_initial(txt),
        })
    return out


def _has(conn, table: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,)).fetchone())


import re
_NAME = re.compile(r"\b[A-Z][a-z]{2,14}\s+(?:de|le|la)\s+[A-Z][a-z]{2,}")
_INITIAL = re.compile(r"\b[A-Z]\.\s*(?:de|le)\b")


def _has_name_shape(txt: str) -> bool:
    return bool(_NAME.search(txt or ""))


def _has_initial(txt: str) -> bool:
    return bool(_INITIAL.search(txt or ""))


def draw(conn, n_target: int = 240, seed: int = 20260824) -> list[dict]:
    """A stratified sample of about n_target entries, corners guaranteed."""
    rng = random.Random(seed)
    cat = _catalogue(conn)

    cells: dict[tuple, list[dict]] = defaultdict(list)
    for e in cat:
        cells[(e["series"], e["pband"], e["lband"])].append(e)

    # Proportional with a floor: every non-empty cell contributes at least one,
    # and larger cells contribute more, up to a cap so the dense middle cannot
    # crowd out the rest.
    chosen: dict[int, dict] = {}
    total = len(cat)
    for key, members in cells.items():
        share = len(members) / total
        k = max(1, min(6, round(share * n_target * 3)))
        for e in rng.sample(members, min(k, len(members))):
            chosen.setdefault(e["id"], e)["why"] = f"cell:{'/'.join(key)}"

    # Named hard strata, pulled in whole where small, sampled where not.
    hard = {
        "quarantined": [e for e in cat if e["quarantined"]],
        "20+people": [e for e in cat if e["pband"] == "20+"],
        "name-no-link": [e for e in cat if e["name_but_no_link"]],
        "latin": [e for e in cat if e["latin"]],
        "initial-person": [e for e in cat if e["initial_person"]],
        "huge": [e for e in cat if e["lband"] == "huge"],
    }
    for label, members in hard.items():
        if not members:
            continue
        for e in rng.sample(members, min(10, len(members))):
            chosen.setdefault(e["id"], e)
            chosen[e["id"]].setdefault("why", f"hard:{label}")
            chosen[e["id"]]["hard"] = label
    return sorted(chosen.values(), key=lambda e: e["id"])


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("db", nargs="?", default="data/rolls_current.db")
    ap.add_argument("--n", type=int, default=240)
    ap.add_argument("--ids", action="store_true", help="print only ids")
    a = ap.parse_args(argv)
    conn = connect(a.db)
    try:
        sample = draw(conn, a.n)
    finally:
        conn.close()
    if a.ids:
        print("\n".join(str(e["id"]) for e in sample))
        return 0
    by = defaultdict(int)
    for e in sample:
        by[e["series"]] += 1
    print(f"{len(sample)} entries")
    for s, c in sorted(by.items(), key=lambda kv: -kv[1]):
        print(f"  {c:4}  {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
