#!/usr/bin/env python3
"""Fold the highest-value n-gram DISCOVERIES into rules_tags.db (incremental
insert). These are phrases the keyword layer missed — esp. homicide pardons
('for the death of X'), 6x the 'homicide/murder' keyword count. Zero AI.

    python3 add_discovered.py <src_db> <rules_db>
"""
from __future__ import annotations
import re, sqlite3, sys
R = lambda p: re.compile(p, re.I)

# facet, tag, kind, primary, require(optional)
NEW = [
 ("offence","homicide-pardon","cooc",
    R(r"for the death of\b"), R(r"\bpardon\w*\b|\bkilled\b|\bslew\b|\bslain\b|\bfeloniously\b")),
 ("tenure","grant-for-life","single", R(r"\bfor life\b"), None),
 ("admin","protection-with-clause","single",
    R(r"\bprotection[s]? with clause\b|\bwith clause (?:volumus|nolumus)\b"), None),
 ("admin","trent-jurisdiction","single",
    R(r"\b(?:this side|beyond)(?: the water of)? Trent\b|\bside Trent\b"), None),
 ("tenure","in-fee","single", R(r"\bin fee (?:simple|tail|and)\b|\bin fee\.\b"), None),
 ("admin","during-pleasure","single", R(r"\bduring (?:the king'?s )?pleasure\b"), None),
]
def ev(t,m):
    a=max(0,m.start()-30); b=min(len(t),m.end()+40); return t[a:b].replace("\n"," ").strip()

def main():
    src, rules = sys.argv[1], sys.argv[2]
    entries=[(r[0],r[1] or "") for r in sqlite3.connect(src).execute("SELECT id,entry_text FROM entries")]
    oc=sqlite3.connect(rules)
    print(f"{'tag':24s} {'entries':>8s}")
    for facet,tag,kind,prim,req in NEW:
        oc.execute("DELETE FROM tags WHERE tag=?", (tag,))
        rows=[]
        for eid,t in entries:
            m=prim.search(t)
            if not m: continue
            if kind=="cooc" and not req.search(t): continue
            rows.append((eid,facet,tag,"specific",0.9 if kind=="cooc" else 1.0,"rule-discovered",ev(t,m)))
        oc.executemany("INSERT INTO tags VALUES (?,?,?,?,?,?,?)",rows)
        print(f"{tag:24s} {len(rows):8d}")
    oc.commit()
    tot=oc.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
    cov=oc.execute("SELECT COUNT(DISTINCT entry_id) FROM tags").fetchone()[0]
    nfac=oc.execute("SELECT COUNT(DISTINCT facet) FROM tags").fetchone()[0]
    ntag=oc.execute("SELECT COUNT(DISTINCT tag) FROM tags").fetchone()[0]
    N=len(entries)
    print(f"\nrules_tags.db now: {tot} tags across {ntag} tags / {nfac} facets; "
          f"{cov} entries tagged ({100*cov/N:.1f}%)")

if __name__ == "__main__":
    main()
