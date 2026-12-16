#!/usr/bin/env python3
"""Probe the 'can we tag EVERYTHING' themes the user named: plague, university
life, church art/building, foreign merchants, minority/child-death. Deterministic
footholds only (the semantic remainder needs AI). Counts + sample contexts, and a
plague-by-year breakdown. Zero AI.

    python3 thematic_probe.py <db>
"""
from __future__ import annotations
import re, sqlite3, sys
from collections import Counter

def rx(p): return re.compile(p, re.I)

# (name, primary regex, optional co-occurrence regex (both must hit))
PROBES = [
  ("plague / pestilence", rx(r"\bpestilenc\w+\b|\bplague\b|\bepidemi\w+\b|\bmortalit\w+\b"), None),
  ("university life",
     rx(r"\bOxford\b|\bCambridge\b|\buniversit\w+\b"),
     rx(r"\buniversit\w+\b|\bscholars?\b|\bschools?\b|\bstud(?:y|ying|ent|ies)\b|"
        r"\bMerton\b|\bBalliol\b|\bOriel\b|\bPeterhouse\b|\bregent\b|\bchancellor of the univ\w+\b")),
  ("church art / fabric",
     rx(r"\bfabric of\b|\bimages?\b|\bretable\b|\breredos\b|\btabernacle\b|\baltarpiece\b|"
        r"\bchalice\b|\bvestments?\b|\bornaments? of the (?:church|chapel)\b|\bnew work\b|"
        r"\bpaint\w+\b|\bglass\b"), None),
  ("foreign merchants",
     rx(r"\bmerchants?\b"),
     rx(r"\bLucca\b|\bFlorenc\w+\b|\bGenoa\b|\bGenoese\b|\bBayonne\b|\bCahors\w*\b|\bBrabant\b|"
        r"\bAlmain\b|\bFlemings?\b|\bFlemish\b|\bFlanders\b|\bGascon\w*\b|\bLombard\w*\b|"
        r"\bBardi\b|\bFrescobaldi\b|\bPeruzzi\b|\bRiccardi\b|\bBallardi\b|\bstrangers?\b|\baliens?\b")),
  ("minority / wardship (child heir)",
     rx(r"\bminor\b|\bminorit\w+\b|\bwithin age\b|\bunder age\b|\bfull age\b|\btender age\b|"
        r"\bnonage\b|\binfant\w*\b|\bward(?:ship)?\b"), None),
]

def main():
    conn = sqlite3.connect(sys.argv[1])
    rows = [(r[0], r[1] or "") for r in conn.execute("SELECT year, entry_text FROM entries")]
    N = len(rows)
    print(f"scanning {N} entries\n")
    plague_years = Counter()
    for name, prim, co in PROBES:
        n = 0; samples = []
        for yr, t in rows:
            if prim.search(t) and (co is None or co.search(t)):
                n += 1
                if name.startswith("plague") and yr: plague_years[yr] += 1
                if len(samples) < 4:
                    m = prim.search(t); a=max(0,m.start()-40); b=min(len(t),m.end()+45)
                    samples.append(t[a:b].replace("\n"," ").strip())
        print(f"### {name}: {n} entries ({100*n/N:.2f}%)")
        for s in samples: print(f"     …{s}…")
        print()
    print("=== plague/pestilence entries by year (nonzero) ===")
    for yr in sorted(plague_years):
        bar = "#" * min(60, plague_years[yr])
        print(f"  {yr}: {plague_years[yr]:4d} {bar}")

if __name__ == "__main__":
    main()
