#!/usr/bin/env python3
"""Review: characterize the UNTAGGED entries (no rules-layer tag) to surface
MISSING tag categories. Zero AI.

    python3 untagged_review.py <live_db> <rules_db>
"""
from __future__ import annotations
import re, sqlite3, sys
from collections import Counter

STOP = set("the of a an to and for in on by with at from his her their its he she they him "
  "them that which who whom whose this these those as be is are was were been being have has "
  "had do does did not no or but if so than then there all any some such same other one said "
  "aforesaid like also viz per co upon until during before after into within without against "
  "between king made make given give grant granted letters day year years late certain divers "
  "same whom under out now two three said patent same p.s".split())
TOK = re.compile(r"[a-z]+")

def main():
    live, rules = sys.argv[1], sys.argv[2]
    tagged = {r[0] for r in sqlite3.connect(rules).execute("SELECT DISTINCT entry_id FROM tags")}
    sc = sqlite3.connect(live)
    rows = sc.execute("SELECT id, primary_type, entry_text FROM entries").fetchall()
    N = len(rows)
    unt = [(i, pt, t or "") for i, pt, t in rows if i not in tagged]
    print(f"total entries: {N}   tagged: {len(tagged)}   UNTAGGED: {len(unt)} ({100*len(unt)/N:.1f}%)\n")

    # act-type distribution: untagged vs overall
    all_pt = Counter(pt for _, pt, _ in rows)
    unt_pt = Counter(pt for _, pt, _ in unt)
    print("act-type (primary_type): untagged share of each type")
    for pt, tot in all_pt.most_common(14):
        u = unt_pt.get(pt, 0)
        print(f"   {pt or '(none)':16s} untagged {u:6d} / {tot:6d}  ({100*u/tot:4.0f}% untagged)")

    # content words distinctive to untagged (surface missing categories)
    wc = Counter()
    for _, _, t in unt:
        for w in set(TOK.findall(t.lower())):
            if w not in STOP and len(w) > 3:
                wc[w] += 1
    print(f"\ntop content words in UNTAGGED entries (candidate missing categories):")
    for w, c in wc.most_common(45):
        print(f"   {c:6d} ({100*c/len(unt):4.1f}%)  {w}")

    print(f"\n12 sample untagged entries:")
    for i, pt, t in unt[:12]:
        print(f"   [{pt}] {t[:120].strip()}…")

if __name__ == "__main__":
    main()
