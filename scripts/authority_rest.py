#!/usr/bin/env python3
"""Re-anchor tags to Wikidata via REST search with a FACET-AWARE relevance picker
(pick the first of the top hits whose definition matches the facet sense), fixing
the disambiguation junk. Plus gap candidates. Zero AI, no SPARQL.

    python3 authority_rest.py <rules_db> <out.csv>
"""
from __future__ import annotations
import csv, json, os, sys, time, urllib.parse, sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl import net                                               # noqa: E402

UA = net.user_agent("authority-research")
FACET_HINTS = {
 "offence":["crime","offence","offense","unlawful","felon","illegal","killing","theft",
            "robber","assault","law","punish","criminal"],
 "office":["official","officer","position","post","magistrate","administrat","royal",
           "medieval","jurisdiction","office","sheriff","crown"],
 "occupation":["occupation","profession","trade","craftsman","maker","dealer","seller",
               "artisan","smith","merchant"],
 "status":["social","rank","status","class","title","gentry","noble","freeman","tenant",
           "person who","feudal","commoner","citizen"],
 "ecclesiastical":["church","ecclesiastic","religious","benefice","clergy","priest",
                   "monastic","papal","christian","parish","bishop","cathedral"],
 "tenure":["land","tenure","feudal","estate","property","legal","inherit","fief","holding","manor"],
 "trade":["trade","commercial","goods","merchant","custom","tax","duty","commodity","wool","wine"],
 "military":["military","army","naval","soldier","war","troops","defence","fleet","arms"],
 "law":["court","legal","judicial","writ","justice","law","assize","plea"],
 "jewry":["jew","jewish","usur","medieval","convert","christian"],
 "pilgrimage":["pilgrim","holy","shrine","crusade","religious","journey"],
 "finance":["tax","payment","financial","debt","money","levy","revenue","exchequer"],
 "admin":["legal","administrat","royal","document","grant","letter","protection"],
 "language":[],
}
def search(term, n=8):
    if not term: return []
    url=("https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json"
         "&language=en&limit=%d&search=%s"%(n,urllib.parse.quote(term)))
    return net.curl_json(url, timeout=15, ua=UA).get("search", [])

def pick(hits, hints):
    for h in hits:
        d=(h.get("description","") or "").lower()
        if any(k in d for k in hints): return h,"typed"
    for h in hits:                                   # else first non-junk
        d=(h.get("description","") or "").lower()
        if not any(j in d for j in ("family name","given name","song","album","video game",
            "municipality","village","commune","film","magazine","footballer","actress")):
            return h,"loose"
    return (hits[0] if hits else None),"weak"

def main():
    rules,out=sys.argv[1],sys.argv[2]
    tags=sqlite3.connect(rules).execute(
        "SELECT tag,facet,COUNT(*) FROM tags GROUP BY tag,facet ORDER BY facet,tag").fetchall()
    RELABEL={"oyer-terminer":"oyer and terminer","ad-quod-damnum":"ad quod damnum",
      "letters-of-attorney":"power of attorney","larceny-theft":"larceny","rape-ravishment":"rape",
      "homicide-pardon":"homicide","receiving-felons":"receiving stolen goods","market-fair":"fair",
      "admiral-fleet":"admiral","men-at-arms":"man-at-arms","toll-grant":"toll","safe-conduct":"safe conduct",
      "wardship-minority":"wardship","church-presentation":"advowson","grant-for-life":"life estate",
      "keepers-of-peace":"keeper of the peace","gaol-delivery":"gaol delivery","jewish-convert":"convert to Christianity",
      "prise-purveyance":"purveyance","alien-denizen":"denizen","church-fabric-art":"church","election-conge":"congé d'élire"}
    rows=[]; typed=loose=none=0
    for tag,facet,n in tags:
        lab=RELABEL.get(tag,tag.replace("-"," "))
        h,q=pick(search(lab),FACET_HINTS.get(facet,[]))
        if h and q=="typed": typed+=1
        elif h: loose+=1
        else: none+=1
        rows.append((facet,tag,n,h["id"] if h else "",h.get("label","") if h else "",
                     (h.get("description","") if h else "") or "",q))
        time.sleep(0.12)
    with open(out,"w",newline="",encoding="utf-8") as fh:
        w=csv.writer(fh); w.writerow(["facet","tag","n_entries","qid","wd_label","wd_definition","match"]); w.writerows(rows)
    print(f"re-anchored {len(rows)}:  typed(sense-correct)={typed}  loose={loose}  none={none}\n")
    print("corrected anchors (were junk before):")
    for facet,tag,n,qid,wl,desc,q in rows:
        if q=="typed" and tag in ("arson","assault","conspiracy","felony","sheriff","knight",
            "constable","coroner","outlawry","treason","extortion","forgery","highway-robbery"):
            print(f"   {tag:16s} {qid:11s} {desc[:50]}")
    # gaps
    print("\nGAP candidates (Wikidata crime-sense present, we don't tag):")
    for c in ["perjury","riot","abduction","poaching","sedition","piracy","coining",
              "bribery","smuggling","champerty","maintenance","adultery","heresy"]:
        h,q=pick(search(c),FACET_HINTS["offence"])
        if h and q=="typed":
            print(f"   {c:12s} {h['id']:11s} {h.get('description','')[:48]}")
        time.sleep(0.1)
    print(f"\ncsv: {out}")

if __name__=="__main__":
    main()
