#!/usr/bin/env python3
"""Discovery #1: mine distinctive multiword phrases (bi/trigrams) from entry_text
to surface NEW candidate tags. Flags phrases NOT already covered by the rules
layer. Zero AI.

    python3 ngram_discovery.py <src_db> <rules_db> <out.csv>
"""
from __future__ import annotations
import csv, re, sqlite3, sys
from collections import Counter

STOP = set("the of a an to and for in on by with at from his her their its he she they "
  "him them that which who whom whose this these those as be is are was were been being "
  "have has had do does did not no or but if so than then there here all any some such "
  "same other one first said aforesaid like also viz etc per co cos upon until during "
  "before after into within without against between above below over under thereof therein "
  "whereof wherein made make given give king kings queen whereas he her out now day year "
  "years two three four five six seven eight nine ten late lately certain divers".split())
MONTHS = set("january february march april may june july august september october november "
  "december michaelmas easter christmas whitsun candlemas pentecost".split())
FORENAMES = set("john william thomas robert richard henry walter roger ralph nicholas hugh "
  "peter simon adam stephen geoffrey joan alice agnes margaret matilda maud isabel edmund "
  "edward gilbert philip andrew reginald reynold nigel eustace hamon warin baldwin".split())
BAD = STOP | MONTHS | FORENAMES

TOK = re.compile(r"[a-z]+")

def usable(gram):
    toks = gram.split()
    if any(t in FORENAMES or t in MONTHS for t in toks): return False
    if all(t in STOP for t in toks): return False
    if any(len(t) < 3 for t in toks): return False
    return True

def main():
    src, rules, out = sys.argv[1], sys.argv[2], sys.argv[3]
    covered = set()
    for (tag,) in sqlite3.connect(rules).execute("SELECT DISTINCT tag FROM tags"):
        covered.update(tag.split("-"))
    covered |= {"escheator","sheriff","bailiff","keeper"}

    bi, tri = Counter(), Counter()
    for (t,) in sqlite3.connect(src).execute("SELECT entry_text FROM entries"):
        toks = TOK.findall((t or "").lower())
        for i in range(len(toks)-1):
            bi[toks[i]+" "+toks[i+1]] += 1
        for i in range(len(toks)-2):
            tri[toks[i]+" "+toks[i+1]+" "+toks[i+2]] += 1

    def top(counter, k, novel_only=False):
        res = []
        for g, c in counter.most_common():
            if c < 8 or not usable(g): continue
            toks = set(g.split()) - STOP
            is_novel = toks.isdisjoint(covered)
            if novel_only and not is_novel: continue
            res.append((g, c, "NOVEL" if is_novel else "known"))
            if len(res) >= k: break
        return res

    rows = []
    print("=== TOP BIGRAMS (filtered) ===")
    for g, c, nv in top(bi, 45):
        print(f"  {c:6d} {nv:5s}  {g}"); rows.append(("bigram", g, c, nv))
    print("\n=== TOP TRIGRAMS (filtered) ===")
    for g, c, nv in top(tri, 35):
        print(f"  {c:6d} {nv:5s}  {g}"); rows.append(("trigram", g, c, nv))
    print("\n=== TOP *NOVEL* CANDIDATE PHRASES (not in rules layer) ===")
    for g, c, nv in top(bi, 35, novel_only=True) + top(tri, 25, novel_only=True):
        print(f"  {c:6d}  {g}"); rows.append(("novel", g, c, nv))

    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["kind","phrase","count","novelty"]); w.writerows(rows)
    print(f"\ncsv: {out}")

if __name__ == "__main__":
    main()
