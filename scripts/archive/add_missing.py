#!/usr/bin/env python3
"""Close the coverage gap: add the categories the untagged-review + Old Bailey
comparison revealed as missing. Incremental insert into rules_tags.db. Zero AI.

    python3 add_missing.py <src_db> <rules_db>
"""
from __future__ import annotations
import re, sqlite3, sys
R = lambda p: re.compile(p, re.I)

# facet, tag, kind, primary, require(optional)
NEW = [
 # the big untagged formulae
 ("admin","letters-of-attorney","cooc",
   R(r"\bletters\b|\bnominating\b"), R(r"\battorney\w*\b")),
 ("status","overseas-absence","single",
   R(r"\bbeyond (?:the )?seas\b|\bstaying in (?:Ireland|England|Gascony|Scotland|Wales)\b|\bgoing beyond\b|\bin foreign parts\b"), None),
 ("ecclesiastical","church-presentation","single",
   R(r"\bpresentation of\b|\bpresented? to the (?:church|vicarage|prebend|chapel|rectory)\b"), None),
 ("ecclesiastical","election-conge","single",
   R(r"\bcong[eé] d'?[eé]lire\b|\blicence to elect\b|\bassent to the election\b|\bbringing news of the death\b|\belection of\b.{0,40}\b(?:abbot|prior|bishop|abbess|prioress)\b"), None),
 ("language","latin-entry","single",
   R(r"\bmandatum est\b|\bteste rege\b|\bvobis mandamus\b|\bsciatis quod\b|\bdono regis\b|\bper ipsum regem\b|\bsalutem\.? Sciatis\b"), None),
 ("finance","payment-levy","single",
   R(r"\bpayment of\b|\blevied\b|\bin part payment\b|\barrears\b|\bin discharge of\b|\brespite of\b.{0,10}debt"), None),
 # Old-Bailey-inspired offence additions
 ("offence","assault","single", R(r"\bassault\w*\b|\baffray\b|\bbeat(?:en)? and wounded\b|\bmayhem\b"), None),
 ("offence","forgery","single", R(r"\bforg(?:e|ed|ery|ing)\b|\bfalse (?:charter|deed|seal|writing)\b|\bcounterfeit\w* the (?:seal|great seal)\b"), None),
 ("offence","conspiracy","single", R(r"\bconspirac\w+\b|\bconfederac\w+\b|\bconfederat\w+\b"), None),
 ("offence","extortion","single", R(r"\bextortion\w*\b|\boppress(?:ion|ing|ed)\b|\bmaintenance\b"), None),
]
def ev(t,m):
    a=max(0,m.start()-30); b=min(len(t),m.end()+40); return t[a:b].replace("\n"," ").strip()

def main():
    src, rules = sys.argv[1], sys.argv[2]
    entries=[(r[0],r[1] or "") for r in sqlite3.connect(src).execute("SELECT id,entry_text FROM entries")]
    N=len(entries); oc=sqlite3.connect(rules)
    before=oc.execute("SELECT COUNT(DISTINCT entry_id) FROM tags").fetchone()[0]
    print(f"{'tag':24s} {'entries':>8s}")
    for facet,tag,kind,prim,req in NEW:
        oc.execute("DELETE FROM tags WHERE tag=?", (tag,))
        rows=[]
        for eid,t in entries:
            m=prim.search(t)
            if not m: continue
            if kind=="cooc" and not req.search(t): continue
            rows.append((eid,facet,tag,"specific",0.9 if kind=="cooc" else 1.0,"rule-review",ev(t,m)))
        oc.executemany("INSERT INTO tags VALUES (?,?,?,?,?,?,?)",rows)
        print(f"{tag:24s} {len(rows):8d}")
    oc.commit()
    after=oc.execute("SELECT COUNT(DISTINCT entry_id) FROM tags").fetchone()[0]
    tot=oc.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
    ntag=oc.execute("SELECT COUNT(DISTINCT tag) FROM tags").fetchone()[0]
    nfac=oc.execute("SELECT COUNT(DISTINCT facet) FROM tags").fetchone()[0]
    print(f"\ncoverage: {before} -> {after} entries tagged "
          f"({100*before/N:.1f}% -> {100*after/N:.1f}%)")
    print(f"rules_tags.db: {tot} tags, {ntag} tags, {nfac} facets")

if __name__ == "__main__":
    main()
