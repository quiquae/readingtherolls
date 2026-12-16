#!/usr/bin/env python3
"""Phase-0 rules tagger, precomputed. Apply the validated, precision-gated
deterministic extractors over every entry and emit a queryable per-entry tag set
with evidence spans. Zero AI. Writes a SIDE db (never touches the live corpus).

    python3 rules_tagger.py <src_db> <out_db>

Output table  tags(entry_id, facet, tag, specificity, confidence, source, evidence)
"""
from __future__ import annotations
import re, sqlite3, sys
from collections import Counter

R = lambda p: re.compile(p, re.I)

# (facet, tag, kind, spec, primary, require)
#   kind 'single'  -> primary must match
#   kind 'cooc'    -> primary AND require must both match (precision gate)
#   spec: 'specific' | 'broad'  (broad = >8% of corpus; kept but flagged optional)
TAGS = [
 # --- offence -------------------------------------------------------------
 ("offence","homicide","single","specific",R(r"\bhomicides?\b"),None),
 ("offence","murder","single","specific",R(r"\bmurder(?:s|ed|er|ers)?\b"),None),
 ("offence","robbery","single","specific",R(r"\brobber(?:y|ies)\b|\brobbed\b"),None),
 ("offence","highway-robbery","cooc","specific",R(r"\bhighway\b|\bking'?s? high\s?way\b|\bcommon way\b"),R(r"\brobber\w*\b|\brobbed\b|\bassault\w*\b|\bspoil\w*\b")),
 ("offence","burglary","single","specific",R(r"\bburglar(?:y|ies|ious)\b"),None),
 ("offence","larceny-theft","single","specific",R(r"\blarcen\w+\b|\btheft\b|\bstol(?:e|en)\b"),None),
 ("offence","arson","single","specific",R(r"\barson\b|\bburn(?:ing|ed) of\b"),None),
 ("offence","rape-ravishment","single","specific",R(r"\brape\b|\bravish\w+\b"),None),
 ("offence","outlawry","single","specific",R(r"\boutlaw(?:ry|ed|s)?\b"),None),
 ("offence","approver","single","specific",R(r"\bapprovers?\b"),None),
 ("offence","felony","single","specific",R(r"\bfelon(?:y|ies|ious|s)?\b"),None),
 ("offence","treason","single","specific",R(r"\btreason\w*\b"),None),
 ("offence","counterfeiting","single","specific",R(r"\bcounterfeit\w*\b|\bfalse (?:money|coin\w*)\b|\bclipping\b"),None),
 ("offence","prison-escape","cooc","specific",R(r"\bescap\w+\b|\bbroke\b"),R(r"\bgaol\b|\bprison\b")),
 ("offence","receiving-felons","cooc","specific",R(r"\breceiv\w+\b|\bharbour\w+\b"),R(r"\bfelons?\b|\boutlaws?\b")),
 # --- jewry ---------------------------------------------------------------
 ("jewry","jews","single","specific",R(r"\bJews?\b"),None),
 ("jewry","jewry","single","specific",R(r"\bJewr(?:y|ies)\b"),None),
 ("jewry","usury","single","specific",R(r"\busur(?:y|er|ers|ious)\b"),None),
 ("jewry","jewish-convert","cooc","specific",R(r"\bconvert(?:s|ed)?\b"),R(r"\bJew\w*\b|\bJudaism\b|\bbaptism\b|\bbaptiz\w+\b")),
 ("jewry","chirograph","single","specific",R(r"\bchirograph\w*\b"),None),
 # --- pilgrimage ----------------------------------------------------------
 ("pilgrimage","pilgrimage","single","specific",R(r"\bpilgrim(?:age|ages|s)?\b"),None),
 ("pilgrimage","holy-land","single","specific",R(r"\bHoly Land\b"),None),
 ("pilgrimage","compostela","single","specific",R(r"\bCompostell?a\b|\bSantiago\b"),None),
 ("pilgrimage","jerusalem","single","specific",R(r"\bJerusalem\b"),None),
 ("pilgrimage","crusade","single","specific",R(r"\bcrusade\w*\b"),None),
 ("pilgrimage","military-orders","single","specific",R(r"\bTemplars?\b|\bHospitallers?\b"),None),
 # --- trade / economy -----------------------------------------------------
 ("trade","wool","single","specific",R(r"\bwool(?:s|fell|fells|len)?\b"),None),
 ("trade","staple","single","specific",R(r"\bstaples?\b"),None),
 ("trade","custom-subsidy","single","specific",R(r"\bcustoms?\b|\bsubsid(?:y|ies)\b"),None),
 ("trade","toll-grant","single","specific",R(r"\bmurage\b|\bpontage\b|\bpavage\b|\bpannage\b|\btronage\b|\bpesage\b"),None),
 ("trade","wine","single","specific",R(r"\bwines?\b"),None),
 ("trade","prise-purveyance","single","specific",R(r"\bprise\b|\bpurvey(?:ance|ors?|ed)?\b"),None),
 ("trade","market-fair","single","specific",R(r"\bmarkets?\b|\bfairs?\b"),None),
 ("trade","foreign-merchant","cooc","specific",R(r"\bmerchants?\b"),R(r"\bLucca\b|\bFlorenc\w+\b|\bGenoa\b|\bGenoese\b|\bBayonne\b|\bCahors\w*\b|\bBrabant\b|\bAlmain\b|\bFlem(?:ing|ish)s?\b|\bFlanders\b|\bGascon\w*\b|\bLombard\w*\b|\bBardi\b|\bFrescobaldi\b|\bFriscobaldi\b|\bPeruzzi\b|\bRiccardi\b|\bBallardi\b|\bBrittany\b|\bstrangers?\b|\baliens?\b")),
 # --- ecclesiastical ------------------------------------------------------
 ("ecclesiastical","advowson","single","specific",R(r"\badvowsons?\b"),None),
 ("ecclesiastical","appropriation","single","specific",R(r"\bappropriat\w+\b"),None),
 ("ecclesiastical","chantry","single","specific",R(r"\bchantr(?:y|ies)\b"),None),
 ("ecclesiastical","prebend","single","specific",R(r"\bprebend\w*\b"),None),
 ("ecclesiastical","vicarage","single","specific",R(r"\bvicarages?\b"),None),
 ("ecclesiastical","indulgence","single","specific",R(r"\bindulgenc\w+\b"),None),
 ("ecclesiastical","tithe","single","specific",R(r"\btithes?\b"),None),
 ("ecclesiastical","mortmain","single","specific",R(r"\bmortmain\b"),None),
 ("ecclesiastical","alien-priory","single","specific",R(r"\balien (?:priory|priories|religious|house)\b"),None),
 ("ecclesiastical","church-fabric-art","single","specific",R(r"\bfabric of\b|\bretable\b|\breredos\b|\btabernacle\b|\baltarpiece\b|\bornaments? of the (?:church|chapel)\b|\bnew work\b"),None),
 # --- tenure / family -----------------------------------------------------
 ("tenure","seisin","single","specific",R(r"\bseisin\b|\bseised\b"),None),
 ("tenure","dower","single","specific",R(r"\bdower\b|\bdowager\b"),None),
 ("tenure","wardship-minority","single","specific",R(r"\bward(?:ship)?s?\b|\bminorit\w+\b|\bwithin age\b|\bunder age\b|\bnonage\b"),None),
 ("tenure","ad-quod-damnum","single","specific",R(r"\bad quod damnum\b|\bquod damnum\b"),None),
 ("tenure","escheat","single","broad",R(r"\bescheat\w*\b"),None),
 # --- law / justice -------------------------------------------------------
 ("law","oyer-terminer","single","specific",R(r"\boyer\b|\bterminer\b"),None),
 ("law","gaol-delivery","single","specific",R(r"\bgaol deliver\w*\b"),None),
 ("law","assize","single","specific",R(r"\bassizes?\b"),None),
 ("law","eyre","single","specific",R(r"\beyre\b"),None),
 ("law","keepers-of-peace","single","specific",R(r"\bkeepers? of the peace\b|\bconservators? of the peace\b"),None),
 # --- military ------------------------------------------------------------
 ("military","array","single","specific",R(r"\barray\b"),None),
 ("military","muster","single","specific",R(r"\bmuster\w*\b"),None),
 ("military","garrison","single","specific",R(r"\bgarrison\w*\b"),None),
 ("military","admiral-fleet","single","specific",R(r"\badmirals?\b|\bfleets?\b"),None),
 ("military","safe-conduct","single","specific",R(r"\bsafe[-\s]?conducts?\b"),None),
 ("military","men-at-arms","single","specific",R(r"\bmen[-\s]?at[-\s]?arms\b|\bhobelars?\b"),None),
 # --- university ----------------------------------------------------------
 ("university","university","cooc","specific",R(r"\bOxford\b|\bCambridge\b|\buniversit\w+\b"),R(r"\buniversit\w+\b|\bscholars?\b|\bschools?\b|\bMerton\b|\bBalliol\b|\bOriel\b|\bPeterhouse\b|\bregent\b")),
 # --- capacity / status ---------------------------------------------------
 ("status","esquire","single","specific",R(r"\besquires?\b"),None),
 ("status","yeoman","single","specific",R(r"\byeom[ae]n\b"),None),
 ("status","citizen","single","specific",R(r"\bcitizens?\b"),None),
 ("status","burgess","single","specific",R(r"\bburgess(?:es)?\b"),None),
 ("status","alien-denizen","single","specific",R(r"\baliens?\b|\bdenizens?\b"),None),
 ("status","knight","single","broad",R(r"\bknights?\b"),None),
 # --- occupation / trade --------------------------------------------------
 ("occupation","skinner","single","specific",R(r"\bskinners?\b"),None),
 ("occupation","draper","single","specific",R(r"\bdrapers?\b"),None),
 ("occupation","goldsmith","single","specific",R(r"\bgoldsmiths?\b"),None),
 ("occupation","mercer","single","specific",R(r"\bmercers?\b"),None),
 ("occupation","vintner","single","specific",R(r"\bvintners?\b"),None),
 ("occupation","fishmonger","single","specific",R(r"\bfishmongers?\b"),None),
 ("occupation","tailor","single","specific",R(r"\btail?[o]?urs?\b"),None),
 ("occupation","baker","single","specific",R(r"\bbakers?\b"),None),
 ("occupation","smith","single","specific",R(r"\bsmiths?\b"),None),
 # --- office --------------------------------------------------------------
 ("office","coroner","single","specific",R(r"\bcoroners?\b"),None),
 ("office","collector","single","specific",R(r"\bcollectors?\b"),None),
 ("office","constable","single","specific",R(r"\bconstables?\b"),None),
 ("office","sheriff","single","broad",R(r"\bsheriffs?\b"),None),
 ("office","escheator","single","broad",R(r"\bescheators?\b"),None),
 ("office","keeper","single","broad",R(r"\bkeepers?\b"),None),
 ("office","bailiff","single","broad",R(r"\bbailiffs?\b"),None),
]

def evidence(t, m):
    a = max(0, m.start()-35); b = min(len(t), m.end()+40)
    return t[a:b].replace("\n"," ").strip()

def main():
    src, out = sys.argv[1], sys.argv[2]
    sc = sqlite3.connect(src)
    entries = [(r[0], r[1] or "") for r in sc.execute("SELECT id, entry_text FROM entries")]
    N = len(entries)
    oc = sqlite3.connect(out)
    oc.executescript("DROP TABLE IF EXISTS tags;"
        "CREATE TABLE tags(entry_id INT, facet TEXT, tag TEXT, specificity TEXT,"
        " confidence REAL, source TEXT, evidence TEXT);")
    batch = []
    tagged_entries = set()
    per_tag = Counter(); per_facet = Counter()
    for eid, t in entries:
        for facet, tag, kind, spec, prim, req in TAGS:
            m = prim.search(t)
            if not m: continue
            if kind == "cooc" and not req.search(t): continue
            conf = 1.0 if kind == "single" and spec == "specific" else 0.9 if kind=="cooc" else 0.7
            batch.append((eid, facet, tag, spec, conf, "rule", evidence(t, m)))
            per_tag[tag] += 1; per_facet[facet] += 1; tagged_entries.add(eid)
        if len(batch) >= 5000:
            oc.executemany("INSERT INTO tags VALUES (?,?,?,?,?,?,?)", batch); batch=[]
    if batch: oc.executemany("INSERT INTO tags VALUES (?,?,?,?,?,?,?)", batch)
    oc.executescript("CREATE INDEX ix_tag ON tags(tag); CREATE INDEX ix_entry ON tags(entry_id);"
                     "CREATE INDEX ix_facet ON tags(facet);")
    oc.commit()
    total = sum(per_tag.values())
    print(f"entries: {N}   tag rows: {total}   entries with >=1 tag: {len(tagged_entries)} "
          f"({100*len(tagged_entries)/N:.1f}%)")
    print(f"\nper facet:")
    for f,c in per_facet.most_common(): print(f"   {c:7d}  {f}")
    print(f"\ntop 30 tags:")
    for tg,c in per_tag.most_common(30): print(f"   {c:7d}  {tg}")
    print(f"\nout db: {out}   (query e.g.: SELECT COUNT(*) FROM tags WHERE tag='highway-robbery')")

if __name__ == "__main__":
    main()
