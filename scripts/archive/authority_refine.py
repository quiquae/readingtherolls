#!/usr/bin/env python3
"""Refine the Wikidata anchoring: (1) flag junk-sense first-hits, (2) sense-filter
the OFFENCE tags against the actual crime taxonomy (subclasses of Q83267) for
correct QIDs + gap-finding. Zero AI.

    python3 authority_refine.py <rules_db> <authority_csv>
"""
from __future__ import annotations
import csv, json, subprocess, sys, sqlite3

UA = "rolls-tagging-research/1.0 (mailto:help@readingtherolls.com)"
JUNK = ("family name","surname","given name","video game","song by","studio album",
        " album","magazine","municipality","village","commune","fictional","radio series",
        "film","protein","footballer","actress","actor"," band","novel","tv series",
        "1933","1988","1989","1983","2008 edition","given name")

def sparql(q):
    url = "https://query.wikidata.org/sparql?format=json"
    out = subprocess.run(["curl","-sG","--max-time","40","--retry","4","--retry-delay","3",
        "--retry-all-errors","-H",f"User-Agent: {UA}","--data-urlencode",f"query={q}",url],
        capture_output=True, text=True, timeout=70).stdout
    return json.loads(out)["results"]["bindings"]

CRIME_Q = """SELECT ?item ?itemLabel ?d WHERE {
  ?item wdt:P279* wd:Q83267 .
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
  OPTIONAL { ?item schema:description ?d FILTER(lang(?d)="en") }
} LIMIT 2000"""

def main():
    rules, acsv = sys.argv[1], sys.argv[2]
    # (1) reliability filter on existing anchors
    rows = list(csv.DictReader(open(acsv)))
    reliable = [r for r in rows if r["wikidata_qid"] and r["match"] in ("exact","partial")
                and not any(j in (r["wd_definition"] or "").lower() for j in JUNK)]
    junk = [r for r in rows if r["wikidata_qid"] and not any(
        r is x for x in reliable) and any(j in (r["wd_definition"] or "").lower() for j in JUNK)]
    print(f"authority map: {len(rows)} tags | reliable anchors: {len(reliable)} | "
          f"junk-sense first-hits (need type filter): {len(junk)}")
    print("junk-sense examples:", ", ".join(f"{r['tag']}→{r['wd_definition'][:18]}" for r in junk[:8]))

    # (2) sense-filtered crime taxonomy
    print("\nfetching Wikidata crime taxonomy (subclasses of crime)…")
    crimes = {}
    for b in sparql(CRIME_Q):
        lab = b["itemLabel"]["value"].lower()
        crimes[lab] = (b["item"]["value"].rsplit("/",1)[-1], b.get("d",{}).get("value",""))
    print(f"  Wikidata has {len(crimes)} crime concepts.")

    our_off = [r[0] for r in sqlite3.connect(rules).execute(
        "SELECT DISTINCT tag FROM tags WHERE facet='offence'")]
    RELABEL = {"larceny-theft":"larceny","rape-ravishment":"rape","homicide-pardon":"homicide",
               "receiving-felons":"receiving stolen goods","counterfeiting":"counterfeit",
               "highway-robbery":"highway robbery","prison-escape":"prison escape"}
    print("\nOUR offence tags → correct Wikidata crime QID:")
    for t in sorted(our_off):
        lab = RELABEL.get(t, t.replace("-", " "))
        hit = crimes.get(lab) or crimes.get(lab+"s")
        print(f"   {t:20s} {'Q?' if not hit else hit[0]:12s} {(hit[1][:46] if hit else 'no crime-sense match')}")

    CAND = ["perjury","riot","abduction","kidnapping","poaching","sedition","piracy",
            "coining","embezzlement","bribery","smuggling","adultery","heresy","witchcraft",
            "vagrancy","desertion","mayhem","champerty","maintenance","escape"]
    gaps = [(c, crimes[c]) for c in CAND if c in crimes]
    print("\nGAPS — Wikidata crime concepts we DON'T tag (medieval-plausible candidates):")
    for c, (q, d) in gaps:
        print(f"   {c:14s} {q:11s} {d[:50]}")

if __name__ == "__main__":
    main()
