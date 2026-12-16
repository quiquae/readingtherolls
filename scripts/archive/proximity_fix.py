#!/usr/bin/env python3
"""Fix #2: recompute co-occurrence tags with PROXIMITY gating (both terms within
WINDOW chars) instead of entry-level co-occurrence, killing false positives like
"cattle on the king's highway". Updates rules_tags.db in place for those tags.

    python3 proximity_fix.py <src_db> <rules_db> [window]
"""
from __future__ import annotations
import re, sqlite3, sys
from collections import Counter

R = lambda p: re.compile(p, re.I)
COOC = [  # facet, tag, primary, require
 ("offence","highway-robbery",R(r"\bhighway\b|\bking'?s? high\s?way\b|\bcommon way\b"),
   R(r"\brobber\w*\b|\brobbed\b|\bassault\w*\b|\bspoil\w*\b|\bdespoil\w*\b|\bbeat\b|\bwounded\b")),
 ("offence","prison-escape",R(r"\bescap\w+\b|\bbroke\b"),R(r"\bgaol\b|\bprison\b")),
 ("offence","receiving-felons",R(r"\breceiv\w+\b|\bharbour\w+\b"),R(r"\bfelons?\b|\boutlaws?\b")),
 ("jewry","jewish-convert",R(r"\bconvert(?:s|ed)?\b"),R(r"\bJew\w*\b|\bJudaism\b|\bbaptism\b|\bbaptiz\w+\b")),
 ("trade","foreign-merchant",R(r"\bmerchants?\b"),
   R(r"\bLucca\b|\bFlorenc\w+\b|\bGenoa\b|\bGenoese\b|\bBayonne\b|\bCahors\w*\b|\bBrabant\b|\bAlmain\b|\bFlem(?:ing|ish)s?\b|\bFlanders\b|\bGascon\w*\b|\bLombard\w*\b|\bBardi\b|\bFre?scobaldi\b|\bPeruzzi\b|\bRiccardi\b|\bBallardi\b|\bBrittany\b|\bstrangers?\b|\baliens?\b")),
 ("university","university",R(r"\bOxford\b|\bCambridge\b|\buniversit\w+\b"),
   R(r"\buniversit\w+\b|\bscholars?\b|\bschools?\b|\bMerton\b|\bBalliol\b|\bOriel\b|\bPeterhouse\b|\bregent\b")),
]

def prox_hit(t, prim, req, w):
    ps = [(m.start(), m.end()) for m in prim.finditer(t)]
    if not ps: return None
    rs = [(m.start(), m.end()) for m in req.finditer(t)]
    if not rs: return None
    best = None
    for a0, a1 in ps:
        for b0, b1 in rs:
            gap = b0 - a1 if b0 >= a1 else a0 - b1
            if gap <= w and (best is None or gap < best[0]):
                lo, hi = min(a0, b0), max(a1, b1)
                best = (gap, lo, hi)
    if best is None: return None
    _, lo, hi = best
    a = max(0, lo-15); b = min(len(t), hi+15)
    return t[a:b].replace("\n", " ").strip()

def main():
    src, rules = sys.argv[1], sys.argv[2]
    w = int(sys.argv[3]) if len(sys.argv) > 3 else 120
    entries = [(r[0], r[1] or "") for r in sqlite3.connect(src).execute(
        "SELECT id, entry_text FROM entries")]
    oc = sqlite3.connect(rules)
    before = dict(oc.execute("SELECT tag, COUNT(*) FROM tags GROUP BY tag").fetchall())
    print(f"proximity window = {w} chars\n{'tag':20s} {'before':>8s} {'after':>8s}")
    for facet, tag, prim, req in COOC:
        oc.execute("DELETE FROM tags WHERE tag=?", (tag,))
        rows, samples = [], []
        for eid, t in entries:
            ev = prox_hit(t, prim, req, w)
            if ev:
                rows.append((eid, facet, tag, "specific", 0.9, "rule", ev))
                if len(samples) < 3: samples.append(ev)
        oc.executemany("INSERT INTO tags VALUES (?,?,?,?,?,?,?)", rows)
        print(f"{tag:20s} {before.get(tag,0):8d} {len(rows):8d}")
        if tag == "highway-robbery":
            for s in samples: print(f"     ✓ …{s}…")
    oc.commit()
    tot = oc.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
    cov = oc.execute("SELECT COUNT(DISTINCT entry_id) FROM tags").fetchone()[0]
    print(f"\nrules_tags.db now: {tot} tags, {cov} entries tagged")

if __name__ == "__main__":
    main()
