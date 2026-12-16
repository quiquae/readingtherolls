#!/usr/bin/env python3
"""Anchor our rules-layer tags to Wikidata authority IDs + definitions via the
REST search API (curl). Zero AI. Writes tag_authority_map.csv.

    python3 wikidata_anchor.py <rules_db> <out.csv>
"""
from __future__ import annotations
import csv, json, subprocess, sys, time, urllib.parse

UA = "rolls-tagging-research/1.0 (mailto:help@readingtherolls.com)"
# better search labels for composite/abbreviated slugs
RELABEL = {
 "oyer-terminer":"oyer and terminer","ad-quod-damnum":"ad quod damnum",
 "homicide-pardon":"pardon","grant-for-life":"life estate","in-fee":"fee simple",
 "during-pleasure":"at pleasure","letters-of-attorney":"power of attorney",
 "overseas-absence":"","trent-jurisdiction":"","latin-entry":"","payment-levy":"",
 "church-presentation":"advowson","election-conge":"congé d'élire",
 "protection-with-clause":"","toll-grant":"toll","men-at-arms":"man-at-arms",
 "admiral-fleet":"admiral","market-fair":"fair","larceny-theft":"larceny",
 "rape-ravishment":"rape","custom-subsidy":"customs","receiving-felons":"receiving stolen goods",
 "jewish-convert":"convert to Christianity","military-orders":"military order",
 "church-fabric-art":"church","alien-denizen":"denizen","prise-purveyance":"purveyance",
 "wardship-minority":"wardship","keepers-of-peace":"keeper of the peace",
 "gaol-delivery":"gaol delivery","safe-conduct":"safe conduct","holy-land":"Holy Land",
}

def search(term):
    if not term: return None
    url = ("https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json"
           "&language=en&limit=1&search=" + urllib.parse.quote(term))
    try:
        out = subprocess.run(["curl","-s","--max-time","20","-H",f"User-Agent: {UA}",url],
                             capture_output=True, text=True, timeout=25).stdout
        js = json.loads(out)
        hits = js.get("search", [])
        if hits:
            h = hits[0]
            return h["id"], h.get("label",""), h.get("description","")
    except Exception:
        pass
    return None

def main():
    rules, out = sys.argv[1], sys.argv[2]
    import sqlite3
    tags = sqlite3.connect(rules).execute(
        "SELECT tag, facet, COUNT(*) FROM tags GROUP BY tag, facet ORDER BY tag").fetchall()
    rows, exact, partial, none = [], 0, 0, 0
    for tag, facet, n in tags:
        label = RELABEL.get(tag, tag.replace("-", " "))
        res = search(label)
        if res:
            qid, wl, desc = res
            ll, tl = wl.lower(), label.lower()
            q = "exact" if ll == tl else "partial" if (tl in ll or ll in tl) else "weak"
        else:
            qid, wl, desc, q = "", "", "", "none"
        if q == "exact": exact += 1
        elif q in ("partial","weak"): partial += 1
        else: none += 1
        rows.append((facet, tag, n, qid, wl, desc, q))
        time.sleep(0.15)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["facet","tag","n_entries","wikidata_qid","wd_label","wd_definition","match"])
        w.writerows(rows)
    print(f"anchored {len(rows)} tags:  exact={exact}  partial/weak={partial}  none={none}\n")
    print("sample anchors (tag -> QID | definition):")
    for facet, tag, n, qid, wl, desc, q in rows:
        if q in ("exact","partial") and desc:
            print(f"   {tag:22s} {qid:11s} {desc[:52]}")
    print("\nUNANCHORED (corpus-specific / composite — need editor definition):")
    print("  " + ", ".join(t for _f,t,_n,_q,_l,_d,m in rows if m=="none"))
    print(f"\ncsv: {out}")

if __name__ == "__main__":
    main()
