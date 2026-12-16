#!/usr/bin/env python3
"""What a confirmation cost, and when: tests on data/aalt/confirmation_prices.csv.

  A. the tariff: the commonest fees
  B. by reign: how many fees are recorded, and what they were
  C. the new king: confirmations crowd into a first regnal year; did they cost more?
  D. usurpers: Henry IV confirming Richard II's grants, Edward IV Henry VI's
  E. who asked, and for what; one regression of log fee
  F. bundles: more charters in one confirmation

Permutation tests by hand (scipy will not load on this Mac). Read-only.

    .venv/bin/python scripts/confirmation_stats.py --db data/rolls_current.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime
import math
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import confirmation_prices as cp  # noqa: E402
from etl.db import connect  # noqa: E402

KINGS = ["hen3", "edw1", "edw2", "edw3", "ric2", "hen4", "hen5", "hen6", "edw4", "ric3"]
RNG = random.Random(1)


def perm_p(a: list, b: list, n: int = 5000) -> float:
    obs, pool, k, hits = abs(statistics.fmean(a) - statistics.fmean(b)), a + b, len(a), 0
    for _ in range(n):
        RNG.shuffle(pool)
        hits += abs(statistics.fmean(pool[:k]) - statistics.fmean(pool[k:])) >= obs
    return (hits + 1) / (n + 1)


def rush(conn, rows: list) -> dict:
    """Confirmations per canonical Patent Roll entry, by king and regnal year:
    {(king, year): (confirmations, entries)}. rows are the counted confirmations."""
    entries = {(k, int(ry)): n for k, ry, n in conn.execute(
        "SELECT m.short_code, e.regnal_year, COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
        " JOIN roll_types rt ON rt.id = e.roll_type_id WHERE e.is_canonical = 1 AND rt.code = 'patent'"
        " AND e.regnal_year IS NOT NULL GROUP BY 1, 2")}
    conf = collections.Counter((r["king"], int(r["regnal_year"])) for r in rows if r["roll"] == "patent" and r["regnal_year"])
    return {key: (conf[key], n) for key, n in entries.items()}


def regnal_years(conn) -> dict:
    """How many regnal years each reign had: the one its last day falls in."""
    return {code: int((datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days / 365.2425) + 1
            for code, a, b in cp.reigns(conn)}


def first_year_rates(per: dict, king: str, years: int) -> tuple:
    """A king's confirmations per 1,000 Patent Roll entries in his first regnal year and in his others, from `rush`;
    None where nothing is entered. A year past his reign is a misread numeral ("88" for "38") and counts in neither."""
    def rate(cells):
        n = sum(n for _, n in cells)
        return 1000 * sum(c for c, _ in cells) / n if n else None
    return (rate([cn for (k, ry), cn in per.items() if k == king and ry == 1]),
            rate([cn for (k, ry), cn in per.items() if k == king and 2 <= ry <= years]))


def show(label: str, v: list) -> str:
    return f"{label} n={len(v)} median {statistics.median(v):.2f} marks" if v else f"{label} n=0"


def main() -> None:
    import numpy as np                    # the regression only; the page needs rush() without it
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    conn = connect(ap.parse_args().db, readonly=True)
    lengths = regnal_years(conn)
    with open(cp.OUT, encoding="utf-8") as fh:
        allrows = list(csv.DictReader(fh))
    rows = [r for r in allrows if r["counted"] == "1"]
    fines = [r for r in rows if r["terms"] == "fine"]
    for r in fines:
        r["m"] = float(r["marks"])
        r["lm"] = math.log(r["m"])

    print("A. The tariff")
    tariff = collections.Counter(round(r["m"], 3) for r in fines)
    print("  ", ", ".join(f"{m:g} marks {100 * k / len(fines):.0f}%" for m, k in tariff.most_common(8)), f"(of {len(fines):,})")

    print("\nB. By reign")
    for k in KINGS:
        all_k = [r for r in rows if r["king"] == k]
        v = [r for r in fines if r["king"] == k]
        if v:
            wy = [float(r["worker_years"]) for r in v if r["worker_years"]]
            print(f"  {k:5s} {len(all_k):5,d} confirmations, a fee recorded in {100 * len(v) / len(all_k):3.0f}%;"
                  f" median {statistics.median(r['m'] for r in v):5.2f} marks, {statistics.median(wy) if wy else 0:.2f} years of pay")

    print("\nC. The new king")
    for k in KINGS:
        rk = [r for r in rows if r["king"] == k and r["regnal_year"]]
        if len(rk) >= 40:
            first = sum(r["first_year"] == "1" for r in rk)
            print(f"  {k:5s} {first:4d} of {len(rk):5,d} in the first regnal year = {100 * first / len(rk):4.1f}%"
                  f" (an even spread over {lengths[k]} years gives {100 / lengths[k]:.1f}%)")
    per = rush(conn, rows)
    print("  per 1,000 canonical Patent Roll entries, the first regnal year against the rest:")
    for k in KINGS:
        ra, rb = first_year_rates(per, k, lengths.get(k, 0))
        if ra is not None and rb is not None:
            print(f"    {k:5s} {ra:6.1f} against {rb:5.1f} (x{ra / rb if rb else 0:.1f})")
    a = [r["lm"] for r in fines if r["first_year"] == "1"]
    b = [r["lm"] for r in fines if r["first_year"] == "0"]
    print(f"  fee in a first year {math.exp(statistics.median(a)):.2f} marks (n={len(a)}) against later {math.exp(statistics.median(b)):.2f}"
          f" (n={len(b)}), p={perm_p(a, b):.3f}")

    print("\nD. Usurpers: the fee for confirming the deposed king's grant")
    for king, deposed in (("hen4", "ric2"), ("edw4", "hen6"), ("hen6", "hen5"), ("hen5", "hen4"), ("ric2", "edw3")):
        latest = [r for r in fines if r["king"] == king and r["cited"].split(";")[-1:] == [deposed]]
        other = [r for r in fines if r["king"] == king and r["cited"] and r["cited"].split(";")[-1] != deposed]
        if len(latest) >= 5 and len(other) >= 5:
            print(f"  {king} confirming {deposed}: {show('', [r['m'] for r in latest])}; older grants{show('', [r['m'] for r in other])};"
                  f" p={perm_p([r['lm'] for r in latest], [r['lm'] for r in other]):.3f}")

    print("\nE. Who asked, and for what")
    for key in ("grantee_type", "what"):
        g = collections.defaultdict(list)
        for r in fines:
            g[r[key]].append(r["m"])
        print("  " + "; ".join(show(k, v) for k, v in sorted(g.items(), key=lambda kv: -len(kv[1]))))
    names, cols = ["const"], [np.ones(len(fines))]
    for var, levels in (("king", [k for k in KINGS if k != "edw3"]), ("grantee_type", ["religious", "town", "guild"]),
                        ("what", ["annuity_or_office"]), ("first_year", ["1"])):
        for lv in levels:
            x = np.array([float(r[var] == lv) for r in fines])
            if x.sum() >= 5:
                names.append(f"{var}={lv}")
                cols.append(x)
    names.append("log(1 + charters quoted)")
    cols.append(np.array([math.log1p(int(r["documents"] or 0)) for r in fines]))
    X, y = np.column_stack(cols), np.array([r["lm"] for r in fines])
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    res = y - X @ beta
    n, k = X.shape
    inv = np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.diag(inv @ (X.T @ (X * (res ** 2)[:, None])) @ inv * n / (n - k)))
    print(f"  regression of log fee, against Edward III, a person, privileges, a later year (n={n},"
          f" R^2={1 - res @ res / ((y - y.mean()) @ (y - y.mean())):.2f}):")
    for nm, b_, s_ in zip(names[1:], beta[1:], se[1:]):
        lo, hi = math.exp(b_ - 1.96 * s_), math.exp(b_ + 1.96 * s_)
        print(f"    {nm:28s} x{math.exp(b_):5.2f} ({lo:4.2f}-{hi:5.2f}){'' if lo <= 1 <= hi else ' *'}")

    print("\nF. Bundles")
    for lo, hi, label in ((0, 0, "no dated charter read"), (1, 1, "one"), (2, 2, "two"), (3, 4, "three or four"), (5, 99, "five or more")):
        v = [r["m"] for r in fines if lo <= int(r["documents"] or 0) <= hi]
        if v:
            print(f"  {label:22s} {show('', v)}")


if __name__ == "__main__":
    main()
