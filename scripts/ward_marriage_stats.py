#!/usr/bin/env python3
"""What moves the price of a ward: tests on the sales in ward_marriage_prices.csv.

The owner, 10 November 2026: "any other interesting statistic analysis?" Five
questions, each printed with its count and its test:

  A. the fall after 1349, inside one calendar volume (not an editor's seam)
  B. "and so from heir to heir": the buyer insured against the ward's death
  C. one regression of log price on what was sold, period, buyer, rank, sex, roll
  D. how prices were set: marks or pounds, round or odd
  E. who bought, by half-century

Permutation tests and bootstrap intervals by hand (scipy will not load on
this Mac). Read-only.

    .venv/bin/python scripts/ward_marriage_stats.py --db data/rolls_current.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import math
import random
import re
import statistics
import sys
import os

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ward_marriage_prices as wmp  # noqa: E402
from etl.db import connect  # noqa: E402

INSURED = wmp.INSURED
RNG = random.Random(1)


def boot_ci(v: list, n: int = 2000) -> tuple:
    meds = sorted(statistics.median(RNG.choices(v, k=len(v))) for _ in range(n))
    return meds[int(.025 * n)], meds[int(.975 * n)]


def perm_p(a: list, b: list, n: int = 5000) -> float:
    """Two-sided permutation p for a difference in mean log price."""
    obs, pool, k, hits = abs(statistics.fmean(a) - statistics.fmean(b)), a + b, len(a), 0
    for _ in range(n):
        RNG.shuffle(pool)
        hits += abs(statistics.fmean(pool[:k]) - statistics.fmean(pool[k:])) >= obs
    return (hits + 1) / (n + 1)


def load(conn) -> list:
    with open(wmp.OUT, encoding="utf-8") as fh:
        sales = [r for r in csv.DictReader(fh) if wmp.in_series(r) and r["counted"] == "1"]
    for r in sales:
        r["y"], r["m"] = int(r["year"]), float(r["marks"])
        r["lm"] = math.log(r["m"])
        r["t"] = " ".join(conn.execute("SELECT entry_text FROM entries WHERE slug = ?", (r["slug"],)).fetchone()[0].split())
        r["insured"] = bool(INSURED.search(r["t"]))
        r["half"] = str(r["y"] // 50 * 50)
    return sales


def fall(sales: list) -> None:
    print("A. The fall after 1349")
    by_vol = collections.defaultdict(list)
    for r in sales:
        by_vol[r["slug"].rsplit("-", 1)[0]].append(r)
    for vol, rs in sorted(by_vol.items()):
        before = [r["lm"] for r in rs if r["y"] <= 1348]
        after = [r["lm"] for r in rs if r["y"] >= 1350]
        if len(before) >= 4 and len(after) >= 4:
            print(f"  one volume, {vol}: median {math.exp(statistics.median(before)):.0f} marks to 1348 (n={len(before)}), "
                  f"{math.exp(statistics.median(after)):.0f} from 1350 (n={len(after)}), p={perm_p(before, after):.3f}")
    a = [r["lm"] for r in sales if 1340 <= r["y"] <= 1348]
    b = [r["lm"] for r in sales if 1350 <= r["y"] <= 1358]
    print(f"  all rolls, 1340-48 against 1350-58: prices x{math.exp(statistics.fmean(b) - statistics.fmean(a)):.2f}, p={perm_p(a, b):.4f}")
    for d in range(1300, 1460, 10):
        v = [r["m"] for r in sales if d <= r["y"] < d + 10]
        if len(v) >= 8:
            lo, hi = boot_ci(v)
            print(f"    {d}s n={len(v):3d} median {statistics.median(v):6.1f} (95% interval {lo:.0f}-{hi:.0f})")


def insured(sales: list) -> None:
    print("\nB. Insured against the ward's death ('and so from heir to heir')")
    for lo in range(1250, 1500, 25):
        rs = [r for r in sales if lo <= r["y"] < lo + 25]
        if len(rs) >= 10:
            k = sum(r["insured"] for r in rs)
            print(f"  {lo}-{lo + 24}: {k:3d} of {len(rs):3d} ({100 * k / len(rs):.0f}%)")


def regression(sales: list) -> None:
    print("\nC. What moves a price: log price, against marriage alone, 1300-49, another buyer, rank not stated, a son, Fine Roll")
    levels = {"what": ["both", "wardship"], "half": ["1200", "1250", "1350", "1400", "1450"],
              "grantee": ["mother", "ward", "widow", "royal", "crown_servant", "kin", "unknown"],
              "family_rank": ["magnate", "knight", "esquire"], "ward": ["daughter", "unknown"], "roll": ["patent", "close"]}
    names, cols = ["const"], [np.ones(len(sales))]
    for var, lvs in levels.items():
        for lv in lvs:
            x = np.array([float(r[var] == lv) for r in sales])
            if x.sum() >= 5:
                names.append(f"{var}={lv}")
                cols.append(x)
    names.append("insured")
    cols.append(np.array([float(r["insured"]) for r in sales]))
    X, y = np.column_stack(cols), np.array([r["lm"] for r in sales])
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    res = y - X @ beta
    n, k = X.shape
    inv = np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.diag(inv @ (X.T @ (X * (res ** 2)[:, None])) @ inv * n / (n - k)))
    print(f"  n={n}, R^2={1 - res @ res / ((y - y.mean()) @ (y - y.mean())):.2f}; price ratio and 95% interval, * where it excludes 1")
    for nm, b_, s_ in zip(names[1:], beta[1:], se[1:]):
        lo, hi = math.exp(b_ - 1.96 * s_), math.exp(b_ + 1.96 * s_)
        print(f"    {nm:24s} x{math.exp(b_):5.2f} ({lo:4.2f}-{hi:5.2f}){'' if lo <= 1 <= hi else ' *'}")


def setting(sales: list) -> None:
    print("\nD. How prices were set")
    for r in sales:
        m = re.search(r"(\d[\d,]*)\s*(marks?|l\.|/\.|li\.|pounds?)", wmp.ocr_money(r["words"] or ""), re.I)
        r["unit"] = ("mark" if m.group(2).lower().startswith("mark") else "pound") if m else ""
        r["num"] = int(m.group(1).replace(",", "")) if m else None
    for lo in range(1250, 1500, 50):
        rs = [r for r in sales if lo <= r["y"] < lo + 50 and r["unit"]]
        if len(rs) >= 10:
            print(f"  {lo}-{lo + 49}: in marks {100 * sum(r['unit'] == 'mark' for r in rs) / len(rs):.0f}% of {len(rs)};"
                  f" a multiple of ten {100 * sum(1 for r in rs if r['num'] % 10 == 0) / len(rs):.0f}%")
    top = collections.Counter((r["num"], r["unit"]) for r in sales if r["num"])
    print("  commonest:", ", ".join(f"{n} {u}s ({k})" for (n, u), k in top.most_common(8)))


def buyers(sales: list) -> None:
    print("\nE. Who bought, share of sales")
    for lo in range(1250, 1500, 50):
        rs = [r for r in sales if lo <= r["y"] < lo + 50]
        if len(rs) >= 20:
            cnt = collections.Counter(r["grantee"] for r in rs)
            print(f"  {lo}-{lo + 49} n={len(rs):3d}: " + ", ".join(f"{g} {100 * k / len(rs):.0f}%" for g, k in cnt.most_common())
                  + f"; a woman {100 * sum(r['grantee_sex'] == 'woman' for r in rs) / len(rs):.0f}%")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    sales = load(connect(ap.parse_args().db, readonly=True))
    for step in (fall, insured, regression, setting, buyers):
        step(sales)


if __name__ == "__main__":
    main()
