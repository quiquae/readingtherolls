#!/usr/bin/env python3
"""Deterministic 'easy wins' miner: scan all entry_text for high-precision,
specific tag candidates. Zero AI. Reports per-term entry coverage + a sample
context + a specificity flag, and writes a CSV. Also a jewry deep-dive.

    python3 easy_wins.py <db> <out.csv>
"""
from __future__ import annotations
import csv, re, sqlite3, sys
from collections import defaultdict

# category -> {tag: pattern}. Patterns are word-boundaried, case-insensitive.
CATS: dict[str, dict[str, str]] = {
  "jewry": {
    "jews": r"\bJews?\b",
    "jewry": r"\bJewr(?:y|ies)\b",
    "usury": r"\busur(?:y|er|ers|ious)\b",
    "converts (Domus Conversorum)": r"\bconvert(?:s|ed)?\b",
    "chirograph": r"\bchirograph\w*\b",
  },
  "offence": {
    "homicide": r"\bhomicides?\b",
    "murder": r"\bmurder(?:s|ed|er|ers)?\b",
    "robbery": r"\brobber(?:y|ies)\b|\brobbed\b",
    "highway": r"\bhighway\b|\bking'?s? high\s?way\b",
    "burglary": r"\bburglar(?:y|ies|ious)\b",
    "larceny/theft": r"\blarcen\w+\b|\btheft\b|\bstol(?:e|en)\b",
    "arson": r"\barson\b",
    "rape/ravishment": r"\brape\b|\bravish\w+\b",
    "outlawry": r"\boutlaw(?:ry|ed|s)?\b",
    "approver": r"\bapprovers?\b",
    "felony": r"\bfelon(?:y|ies|ious|s)?\b",
    "treason": r"\btreason\w*\b",
    "counterfeit/false money": r"\bcounterfeit\w*\b|\bfalse (?:money|coin\w*)\b|\bclipping\b",
    "prison escape": r"\bbroke\s+(?:the\s+)?(?:gaol|prison)\b|\bbreach of prison\b|\bescape\b",
  },
  "pilgrimage": {
    "pilgrimage": r"\bpilgrim(?:age|ages|s)?\b",
    "holy land": r"\bHoly Land\b",
    "compostela/santiago": r"\bCompostell?a\b|\bSantiago\b|\bSt\.? James (?:of|the)\b",
    "jerusalem": r"\bJerusalem\b",
    "crusade": r"\bcrusade\w*\b|\bcros(?:s|ce)ing?\s+the\s+seas?\b",
    "military orders": r"\bTemplars?\b|\bHospitallers?\b",
  },
  "trade": {
    "wool": r"\bwool(?:s|fell|fells|len)?\b",
    "staple": r"\bstaples?\b",
    "custom/subsidy": r"\bcustoms?\b|\bsubsid(?:y|ies)\b",
    "toll-grants (murage etc)": r"\bmurage\b|\bpontage\b|\bpavage\b|\bpannage\b|\btronage\b|\bpesage\b",
    "wine": r"\bwines?\b",
    "prise/purveyance": r"\bprise\b|\bpurvey(?:ance|ors?|ed)?\b",
    "market/fair": r"\bmarkets?\b|\bfairs?\b",
  },
  "ecclesiastical": {
    "advowson": r"\badvowsons?\b",
    "appropriation": r"\bappropriat\w+\b",
    "chantry": r"\bchantr(?:y|ies)\b",
    "prebend": r"\bprebend\w*\b",
    "vicarage": r"\bvicarages?\b",
    "indulgence": r"\bindulgenc\w+\b",
    "tithe": r"\btithes?\b",
    "mortmain": r"\bmortmain\b",
    "alien priory": r"\balien (?:priory|priories|religious|house)\b",
  },
  "tenure/family": {
    "wardship": r"\bwardships?\b",
    "dower": r"\bdower\b|\bdowager\b",
    "escheat": r"\bescheat\w*\b",
    "seisin": r"\bseisin\b|\bseised\b",
    "ad quod damnum": r"\bad quod damnum\b|\bquod damnum\b",
  },
  "law/justice": {
    "oyer and terminer": r"\boyer\b|\bterminer\b",
    "gaol delivery": r"\bgaol deliver\w*\b",
    "assize": r"\bassizes?\b",
    "eyre": r"\beyre\b",
    "trailbaston": r"\btrail?e?baston\b",
    "keepers of the peace": r"\bkeepers? of the peace\b|\bconservators? of the peace\b",
  },
  "military": {
    "array": r"\barray\b",
    "muster": r"\bmuster\w*\b",
    "garrison": r"\bgarrison\w*\b",
    "admiral/fleet": r"\badmirals?\b|\bfleets?\b",
    "safe-conduct": r"\bsafe[-\s]?conducts?\b",
    "men-at-arms/archers": r"\bmen[-\s]?at[-\s]?arms\b|\bhobelars?\b|\barchers?\b",
  },
  "status": {
    "knight": r"\bknights?\b", "esquire": r"\besquires?\b", "yeoman": r"\byeom[ae]n\b",
    "merchant": r"\bmerchants?\b", "citizen": r"\bcitizens?\b", "burgess": r"\bburgess(?:es)?\b",
    "alien/denizen": r"\baliens?\b|\bdenizens?\b",
  },
  "trades": {
    "skinner": r"\bskinners?\b", "draper": r"\bdrapers?\b", "goldsmith": r"\bgoldsmiths?\b",
    "tailor": r"\btail?[o]?urs?\b", "mercer": r"\bmercers?\b", "vintner": r"\bvintners?\b",
    "fishmonger": r"\bfishmongers?\b", "smith": r"\bsmiths?\b", "baker": r"\bbakers?\b",
  },
  "office": {
    "escheator": r"\bescheators?\b", "sheriff": r"\bsheriffs?\b", "coroner": r"\bcoroners?\b",
    "collector": r"\bcollectors?\b", "keeper": r"\bkeepers?\b", "constable": r"\bconstables?\b",
    "bailiff": r"\bbailiffs?\b", "justice": r"\bjustices?\b",
  },
}


def flag(n: int, pct: float) -> str:
    if pct > 15: return "VERY BROAD"
    if pct > 8:  return "broad"
    if n < 40:   return "rare"
    return "EASY WIN"


def main():
    db, out = sys.argv[1], sys.argv[2]
    conn = sqlite3.connect(db)
    texts = [(r[0], r[1] or "") for r in conn.execute("SELECT id, entry_text FROM entries")]
    N = len(texts)
    print(f"scanning {N} entries\n")

    rows_out = []
    easy = []
    for cat, terms in CATS.items():
        print(f"=== {cat} ===")
        results = []
        for tag, pat in terms.items():
            rx = re.compile(pat, re.I)
            n = 0; sample = ""
            for _id, t in texts:
                m = rx.search(t)
                if m:
                    n += 1
                    if not sample:
                        a = max(0, m.start()-35); b = min(len(t), m.end()+35)
                        sample = t[a:b].replace("\n", " ").strip()
            pct = 100*n/N
            fl = flag(n, pct)
            results.append((tag, n, pct, fl, sample))
            rows_out.append((cat, tag, n, round(pct, 2), fl, sample))
            if fl == "EASY WIN":
                easy.append((cat, tag, n, pct))
        for tag, n, pct, fl, sample in sorted(results, key=lambda x: -x[1]):
            mark = {"EASY WIN": "  ✓", "broad": "  ~", "VERY BROAD": " ~~", "rare": "  ·"}[fl]
            print(f"{mark} {tag:26s} {n:6d} {pct:5.1f}%  {fl:10s} | …{sample[:55]}…")
        print()

    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["category", "tag", "n_entries", "pct", "flag", "sample"])
        w.writerows(rows_out)

    print("=" * 70)
    print(f"TOP EASY WINS (specific, ≥40 entries, ≤8% of corpus) — {len(easy)} terms:")
    for cat, tag, n, pct in sorted(easy, key=lambda x: -x[2]):
        print(f"   {n:6d} {pct:5.1f}%  {cat}/{tag}")
    print(f"\ncsv: {out}")


if __name__ == "__main__":
    main()
