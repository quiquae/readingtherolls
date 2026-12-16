#!/usr/bin/env python3
"""Spike: route every printed-index 'subject' row into a disposition so nothing
is silently dropped, and size the TRUE topical vocabulary.

Read-only. Writes a ledger CSV + prints a reconciliation that must sum to the
total subject-row count. Zero AI. stdlib only.

    python3 subject_ledger.py <db> <religious_houses.csv> <out.csv>
"""
from __future__ import annotations
import csv, re, sqlite3, sys
from collections import Counter, defaultdict

FORENAMES = {
    # male
    "john","william","thomas","robert","richard","henry","walter","roger","ralph",
    "nicholas","hugh","peter","simon","geoffrey","adam","stephen","gilbert","alan",
    "reginald","reynold","philip","edmund","edward","andrew","bartholomew","warin",
    "baldwin","osbert","godfrey","maurice","michael","laurence","lawrence","martin",
    "elias","eustace","fulk","herbert","humphrey","ivo","jordan","miles","payn",
    "ranulf","roland","theobald","gervase","hamon","nigel","otto","piers","raymond",
    "aymer","james","david","griffith","llewelyn","rees","owen","patrick",
    # female
    "joan","alice","agnes","margaret","matilda","maud","isabel","isabella","eleanor",
    "cecily","cicely","emma","beatrice","juliana","katherine","catherine","margery",
    "amice","avice","christina","denise","edith","ela","idonea","lucy","mabel",
    "petronilla","rohese","sarah","sibyl","joanna","alianora","constance","hawise",
}
PARTICLES = {"de","le","la","du","del","of","fitz","ap","son","the"}

# description clauses that mean the 'subject' is really a PERSON
PERSON_CLAUSE = re.compile(
    r"\b(son|daughter|wife|widow|husband|father|mother|sister|brother|kinsman|"
    r"kinswoman|nephew|niece|cousin|heir|heiress|abbot|abbess|prior|prioress|"
    r"bishop|archbishop|dean|archdeacon|earl|countess|count|duke|duchess|king|"
    r"queen|lord|lady|parson|vicar|rector|chaplain|canon|master|clerk|knight|"
    r"citizen|burgess|mayor|sheriff|escheator|bailiff|constable|steward|keeper|"
    r"chancellor|treasurer|justice|marshal|butler|chamberlain|servant|attorney|"
    r"merchant|clerk|monk|nun|friar|hermit|widow)\b\s+(of\b|$)", re.I)
FORENAME_START = re.compile(r"^\s*([A-Z][a-z']+)\b")

# place / institution signals
PLACE_KW = re.compile(
    r"\b(abbey|priory|nunnery|friary|cathedral|minster|church|chapel|castle|"
    r"manor|hospital|honour|hundred|forest|park|moor|marsh|wood|bridge|mill|"
    r"grange|rectory|vicarage|county|shire|island|hamlet|borough|vill|"
    r"deanery|archdeaconry|diocese|province)\b", re.I)
COUNTY_TAIL = re.compile(r"\bco(s)?\.\s", re.I)

# topical vocabulary signals (offences, admin, economy, church-topics) — a SEED
# list only, used to CLASSIFY a row as topical; not the final vocabulary.
TOPIC_KW = re.compile(
    r"\b(robber(y|ies)|felon(y|ies|s)?|murder|homicide|manslaughter|trespass|"
    r"outlaw(ry|ed|s)?|larceny|burglary|arson|rape|ravishment|abduction|assault|"
    r"pardon(s|ed)?|indict(ed|ment)|approver|gaol|prison|escape|"
    r"wool|woollen|cloth|custom(s)?|subsid(y|ies)|staple|market|fair|toll|"
    r"tronage|pesage|murage|pontage|pavage|prise|purveyance|wine|cargo|ship|"
    r"merchandise|export|smuggl|forestall|"
    r"advowson|appropriat|benefice|prebend|chantr(y|ies)|vicarage|rectory|"
    r"indulgence|pilgrimage|crusade|tithe|pension|portion|ordination|"
    r"wardship|marriage|dower|dowry|escheat|seisin|reversion|remainder|"
    r"inquisition|ad quod damnum|alienation|mortmain|fine|feoffment|"
    r"array|muster|garrison|siege|admiral|fleet|hobelar|archer|"
    r"oyer|terminer|eyre|assize|plea|writ|recognizance|debt|arrears|"
    r"safe.conduct|protection|passage|letters of attorney|"
    r"charter|liberties|franchise|fair|market|weir|fishery|"
    r"jew(s|ry)?|alien|denizen|hostage|ransom|truce|rebellion|conspiracy)\b",
    re.I)

# obvious OCR garble: a token with a 4+ consonant run or no vowel at all
GARBLE = re.compile(r"[bcdfghjklmnpqrstvwxz]{4,}", re.I)


def looks_person(headword: str, desc: str) -> bool:
    hw = (headword or "").strip()
    d = (desc or "").strip()
    if PERSON_CLAUSE.search(d):
        return True
    m = FORENAME_START.match(hw)
    if m and m.group(1).lower() in FORENAMES:
        # a bare forename or forename + particle/patronymic
        rest = hw[m.end():].strip().lower().split()
        if not rest or rest[0] in PARTICLES or (len(hw.split()) <= 4):
            return True
    return False


def looks_place(headword: str, desc: str, gazetteer: set, houses: set) -> bool:
    hw = (headword or "").strip().lower()
    d = (desc or "")
    if hw in gazetteer or hw in houses:
        return True
    if PLACE_KW.search(hw) or PLACE_KW.search(d):
        return True
    if COUNTY_TAIL.search(d):
        return True
    return False


def is_garble(headword: str) -> bool:
    hw = re.sub(r"[^A-Za-z]", "", headword or "")
    if len(hw) < 3:
        return True
    if not re.search(r"[aeiouy]", hw, re.I):
        return True
    return bool(GARBLE.search(hw))


def norm_topic(headword: str, desc: str) -> str:
    """Cheap canonicalizer: lower, drop punctuation, sort significant tokens."""
    s = f"{headword} {desc}".lower()
    s = re.sub(r"[^a-z\s]", " ", s)
    toks = [t for t in s.split() if t not in PARTICLES and len(t) > 2]
    # collapse simple plurals
    toks = [re.sub(r"(ies|s)$", "", t) for t in toks]
    return " ".join(sorted(set(toks)))[:60]


def main():
    db, houses_csv, out_csv = sys.argv[1], sys.argv[2], sys.argv[3]
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row

    gazetteer = {r[0].strip().lower() for r in
                 conn.execute("SELECT canonical_name FROM locations WHERE canonical_name IS NOT NULL")}
    houses = set()
    try:
        with open(houses_csv, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                for k in ("name", "index_name", "place"):
                    v = (row.get(k) or "").strip().lower()
                    if v:
                        houses.add(v)
    except OSError:
        pass

    rows = conn.execute(
        "SELECT headword, description, page_refs FROM printed_index WHERE entry_type='subject'")
    disp = Counter()
    topic_clusters = Counter()
    topic_pagerefs = Counter()
    ledger = []
    for r in rows:
        hw, desc = r["headword"] or "", r["description"] or ""
        n_pages = 0
        try:
            import json
            n_pages = len(json.loads(r["page_refs"] or "[]"))
        except Exception:
            pass
        if looks_person(hw, desc):
            d, reason = "person", "kinship/role clause or forename-headword"
        elif looks_place(hw, desc, gazetteer, houses):
            d, reason = "place_institution", "gazetteer/house match or place keyword"
        elif TOPIC_KW.search(f"{hw} {desc}"):
            d, reason = "topic", "topical keyword"
            key = norm_topic(hw, desc)
            topic_clusters[key] += 1
            topic_pagerefs[key] += n_pages
        elif is_garble(hw):
            d, reason = "unresolved_ocr", "garbled headword"
        else:
            d, reason = "unresolved_other", "no signal"
        disp[d] += 1
        ledger.append((hw, desc, d, reason))

    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["headword", "description", "disposition", "reason"])
        w.writerows(ledger)

    total = sum(disp.values())
    print(f"\n=== RECONCILIATION (total subject rows = {total}) ===")
    for d, n in disp.most_common():
        print(f"  {d:20s} {n:7d}  ({100*n/total:5.1f}%)")
    assert total == len(ledger)
    print(f"\n=== TRUE TOPICAL vocabulary: {len(topic_clusters)} distinct clusters "
          f"from {disp['topic']} rows ===")
    print("top 50 topic clusters (freq | pagerefs | cluster-key):")
    for key, n in topic_clusters.most_common(50):
        print(f"  {n:5d} | {topic_pagerefs[key]:6d} | {key}")
    print(f"\nledger written: {out_csv}")


if __name__ == "__main__":
    main()
