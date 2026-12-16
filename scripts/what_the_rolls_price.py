#!/usr/bin/env python3
"""What else the rolls put a price on: every priced grant, sorted by what was bought.

The owner, 10 November 2026, after the price of a ward: "could we do this on
other prices". This is the measure before choosing: a FIRST PASS, rules
only, nothing read by hand yet. Each kind is a candidate for its own reader,
built the way scripts/ward_marriage_prices.py was (hand checks, repeats
counted once, real values). It reuses that reader's money rules.

    python3 scripts/what_the_rolls_price.py --db data/rolls_current.db
"""
from __future__ import annotations

import argparse
import collections
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ward_marriage_prices as wmp  # noqa: E402
from etl.db import connect  # noqa: E402

QUERY = 'fine OR fines OR paying OR hanaper OR "for which" OR sold OR bought OR price'
# Ordered: the first that the entry's opening words match wins.
KINDS = [(k, re.compile(p, re.I)) for k, p in (
    ("ward's marriage or lands", r"\bmarriage of\b[^.;]{0,120}\bheir|\bwardship of\b|custody of the lands?[^.;]{0,80}\bheir"
                                 r"|keeping of [^.;]{0,120}minority"),
    ("widow's licence to marry", r"late the wife of[^.;]{0,160}to marry|marr(?:ied|ying) without (?:the king.s )?licence"),
    ("mortmain licence", r"mortmain|frankalmoign|free alms"),
    ("pardon: land acquired without licence", r"pardon[^.;]{0,200}?(?:acquir|enter|alienat|enfeoff|purchas)[^.;]{0,160}?without licence"),
    ("licence to alienate land held in chief", r"licence[^.;]{0,200}?to (?:enfeoff|grant|alienate|demise|give)"),
    ("pardon: homicide or felony", r"pardon[^.;]{0,240}?(?:death of|homicide|felon|robber|rape|murder|slaying|killing)"),
    ("pardon: outlawry", r"pardon[^.;]{0,200}?outlawry"),
    ("pardon: other", r"^\W*pardon"),
    ("market, fair or free warren", r"\bmarket\b|\bfair\b|free warren"),
    ("licence to crenellate", r"crenellat|embattle"),
    ("licence to export goods", r"licence[^.;]{0,160}?(?:ship|export|take|carry)[^.;]{0,100}?(?:wool|corn|cloth|grain|wine|wheat)"),
    ("exemption", r"exemption|\bexempt"),
    ("confirmation of a charter", r"^\W*(?:inspeximus|confirmation|ratification)"),
    ("custody or farm of lands", r"^\W*(?:commitment|grant)[^.;]{0,160}?(?:keeping|custody|farm)\b"),
)]


def price(t: str) -> tuple:
    """(pence, yearly) of the first sum a price word leads into."""
    for s in wmp.SUM.finditer(t):
        before = t[max(0, s.start() - 40):s.start()]
        if wmp.NOT_A_PRICE.search(before) or wmp.NOT_A_PRICE_AFTER.match(t[s.end():s.end() + 30]):
            continue
        if not (wmp.PRICE_CUE.search(before) or re.match(r"\s*(?:paid|to\s+be\s+paid|in\s+hand)", t[s.end():s.end() + 20], re.I)):
            continue
        p = wmp.pence(s.group(0))
        if p and p >= wmp.FLOOR_PENCE:
            after = t[s.end():s.end() + 60]
            return p, bool((wmp.YEARLY.search(after) or re.search(r"render(?:ing)?[^;]{0,40}$", before, re.I))
                           and not wmp.OVER_YEARS.match(after))
    return None, False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    conn = connect(ap.parse_args().db, readonly=True)
    rows = conn.execute(
        "SELECT e.year, e.entry_text FROM entries_fts f JOIN entries e ON e.id = f.rowid"
        " JOIN roll_types rt ON rt.id = e.roll_type_id WHERE entries_fts MATCH ? AND e.is_canonical = 1"
        " AND rt.code IN ('patent', 'close', 'fine', 'charter')", (QUERY,)).fetchall()
    got = collections.defaultdict(list)
    for y, text in rows:
        t = wmp.ocr_money(" ".join(text.split()))
        kind = next((k for k, rx in KINDS if rx.search(t[:420])), "not yet sorted")
        got[kind].append((y, *price(t)))
    print(f"{len(rows):,} canonical entries on the Patent, Close, Fine and Charter Rolls use a price word.\n")
    print(f"{'what was bought':40s} {'entries':>8s} {'one sum':>8s} {'median, marks':>14s} {'middle half':>12s}  years")
    for kind in sorted(got, key=lambda k: -sum(1 for x in got[k] if x[1] and not x[2])):
        lumps = [p / 160 for _, p, yearly in got[kind] if p and not yearly]
        ys = [y for y, *_ in got[kind] if y]
        if len(lumps) > 3:
            q = statistics.quantiles(lumps, n=4)
            print(f"{kind:40s} {len(got[kind]):8,d} {len(lumps):8,d} {statistics.median(lumps):14.1f} {q[0]:5.1f}-{q[2]:<6.1f}"
                  f" {min(ys)}-{max(ys)}")


if __name__ == "__main__":
    main()
