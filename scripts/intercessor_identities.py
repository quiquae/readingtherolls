"""Who the askers were: identity proposals for the commonest intercessors.

Step 2 of the paper in `docs/NETWORK_PAPER_2026-11-09.md`. The 200 commonest
names written after "at the instance of" / "at the request of" in the king's
rolls cover about 47% of all intercessions, so identifying them is a bounded
piece of reading. This proposes, the owner disposes (CLAUDE.md decision 5):

- a queen is proposed from the reign and the words ("queen Isabella" in 1325
  is Isabella of France, in 1397 Isabella of Valois), from the consort table
  below;
- anyone else gets the person records of the same name whose dates overlap
  the years the name asks in, with their conflation flag, and no choice made
  where there is more than one.

Rows go to a decisions CSV at status `proposed`; a rerun never changes a row
a curator has touched (`etl.io.upsert_decision_csv`). `--ties OUT` also
writes every intercession with the beneficiary read from the same sentence.
Read-only on the corpus.

Usage:
    python3 -m scripts.intercessor_identities <served.db> --out <csv> [--top 200] [--ties OUT]
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict

from etl.canonical import canonical_sql
from etl.db import connect
from etl.io import upsert_decision_csv
from scripts.intercessors import _AFTER, FORMULAS, classify, is_woman

DECIDED_BY = "claude-opus-5.5"

# Queens consort, and dowagers the calendars call "the king's mother".
CONSORTS = [
    ("eleanor", 1236, 1272, "Eleanor of Provence, queen of Henry III"),
    ("eleanor", 1272, 1291, "Eleanor of Castile, queen of Edward I (Eleanor of Provence where 'mother')"),
    ("margaret", 1299, 1318, "Margaret of France, queen of Edward I"),
    ("isabel", 1308, 1358, "Isabella of France, queen of Edward II"),
    ("isabel", 1396, 1409, "Isabella of Valois, queen of Richard II"),
    ("philippa", 1328, 1369, "Philippa of Hainaut, queen of Edward III"),
    ("anne", 1382, 1394, "Anne of Bohemia, queen of Richard II"),
    ("joan", 1403, 1437, "Joan of Navarre, queen of Henry IV"),
    ("katherine", 1420, 1437, "Catherine of Valois, queen of Henry V"),
    ("margaret", 1445, 1482, "Margaret of Anjou, queen of Henry VI"),
    ("elizabeth", 1464, 1485, "Elizabeth Woodville, queen of Edward IV"),
    ("elizabeth", 1486, 1503, "Elizabeth of York, queen of Henry VII"),
]
# "The king's mother", who was not always a queen (Joan of Kent, Cecily Neville).
MOTHERS = [
    (1272, 1291, "Eleanor of Provence, the king's mother"),
    (1327, 1358, "Isabella of France, the king's mother"),
    (1377, 1385, "Joan of Kent, the king's mother"),
    (1422, 1437, "Catherine of Valois, the king's mother"),
    (1461, 1495, "Cecily Neville, the king's mother"),
    (1485, 1509, "Margaret Beaufort, the king's mother"),
]
_QUEEN = re.compile(r"\bqueen\b(?!['’]?\s?s\b)|king['’]?\s?s\s+consort", re.I)
_MOTHER = re.compile(r"king['’]?\s?s\s+mother", re.I)

_BEN_AFTER = re.compile(
    r"^\s*,?\s*(?:to|of|for)\s+(?P<b>(?:the\s+(?:abbot|prior|prioress|abbess|master|mayor"
    r"|men|burgesses|citizens|dean|warden|bailiffs)\b[^,;.:]{0,70})|[A-Z][^,;.:]{1,80})")
_BEN_BEFORE = re.compile(r"(?:to|for|of)\s+(?P<b>[A-Z][^,;.:]{1,80}),\s*$")


def consort(phrase: str, year: int | None) -> str:
    """The queen a phrase names in a year, or '' where the words and year do not settle it."""
    low = phrase.lower().replace("isabella", "isabel").replace("catherine", "katherine")
    if not year or "scotland" in low:
        return ""
    if _MOTHER.search(low):
        live = [who for lo, hi, who in MOTHERS if lo <= year <= hi]
        return live[0] if len(live) == 1 else ""
    if not _QUEEN.search(low):
        return ""
    live = [(name, who) for name, lo, hi, who in CONSORTS if lo <= year <= hi]
    named = [who for name, who in live if name in low]
    if len(named) == 1:
        return named[0]
    return live[0][1] if len(live) == 1 else ""


def name_key(phrase: str) -> str:
    """The asker as a reader would list them: a bare forename or 'the ...'
    keeps its title ('Henry, earl of Lancaster'), a full name stands alone."""
    parts = [p.strip() for p in phrase.split(",") if p.strip()]
    if not parts:
        return ""
    if len(parts) > 1 and (len(parts[0].split()) == 1 or parts[0].lower().startswith("the ")):
        return f"{parts[0]}, {parts[1]}"
    return parts[0]


def readings(db: str) -> tuple[list[dict], dict]:
    conn = connect(db, readonly=True)
    canon = canonical_sql(conn, "e")
    reigns = dict(conn.execute("SELECT id, short_code FROM monarchs"))
    rolls = dict(conn.execute("SELECT id, code FROM roll_types"))
    ids = set()
    for _label, fts in FORMULAS:
        ids.update(r[0] for r in conn.execute(
            "SELECT rowid FROM entries_fts WHERE entries_fts MATCH ?", (fts,)))
    ids = sorted(ids)
    rows = []
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        rows += conn.execute(
            f"SELECT e.id, e.slug, e.year, e.monarch_id, e.roll_type_id, e.entry_text,"
            f" ({canon}) FROM entries e WHERE e.id IN ({','.join('?' * len(chunk))})",
            chunk).fetchall()
    persons = defaultdict(list)
    flags = dict(conn.execute("SELECT person_id, rung FROM person_conflation"))
    for pid, slug, name, lo, hi, n in conn.execute(
            "SELECT id, slug, canonical_name, date_min, date_max, n_entries FROM persons"):
        if name:
            persons[" ".join(name.lower().split())].append(
                (slug, (lo or "")[:4], (hi or "")[:4], n or 0, flags.get(pid, "")))
    conn.close()
    out = []
    for eid, slug, year, mid, rid, text, is_c in rows:
        if not is_c or rolls.get(rid) == "papal" or not text:
            continue
        for label, _ in FORMULAS:
            seen = set()
            for m in _AFTER[label].finditer(text):
                phrase = " ".join(m.group(1).split()).strip(" ,")
                if not phrase or phrase.lower() in seen:
                    continue
                seen.add(phrase.lower())
                after = _BEN_AFTER.match(text[m.end():m.end() + 160])
                before = _BEN_BEFORE.search(text[max(0, m.start() - 120):m.start()])
                ben = (after or before)
                out.append({
                    "entry_id": eid, "slug": slug, "year": year or "",
                    "reign": reigns.get(mid, ""), "roll": rolls.get(rid, ""),
                    "formula": label, "phrase": phrase,
                    "asker": name_key(phrase),
                    "kind": classify(phrase), "woman": int(is_woman(phrase)),
                    "queen": consort(phrase, year),
                    "beneficiary": " ".join(ben.group("b").split()) if ben else "",
                })
    return out, persons


FIELDS = ["asker", "intercessions", "years", "reigns", "kind", "woman",
          "commonest_phrase", "examples", "proposal", "candidates",
          "candidate", "candidate_span", "candidate_flag",
          "status", "decided_by", "note"]


def propose(ties: list[dict], persons: dict, top: int) -> list[dict]:
    by = defaultdict(list)
    for t in ties:
        by[t["asker"]].append(t)
    ranked = sorted(by.items(), key=lambda kv: -len(kv[1]))[:top]
    rows = []
    for asker, ts in ranked:
        years = sorted(int(t["year"]) for t in ts if t["year"])
        phrase = Counter(t["phrase"] for t in ts).most_common(1)[0][0]
        queens = Counter(q for q in (consort(t["phrase"], int(t["year"]) if t["year"] else None)
                                     for t in ts) if q)
        who = queens.most_common(1)[0][0] if queens else ""
        cands = []
        # a bare forename or a title is not a name to look a person up by
        lookup = asker.split(",")[0]
        if len(lookup.split()) < 2 or lookup.lower().startswith("the "):
            lookup = ""
        for slug, lo, hi, n, flag in persons.get(" ".join(lookup.lower().split()), []):
            if years and lo.isdigit() and hi.isdigit() and int(lo) <= years[-1] and int(hi) >= years[0]:
                cands.append((n, slug, f"{lo}-{hi}", flag))
        cands.sort(reverse=True)
        best = cands[0] if len(cands) == 1 else None
        rows.append({
            "asker": asker, "intercessions": len(ts),
            "years": f"{years[0]}-{years[-1]}" if years else "",
            "reigns": " ".join(sorted({t["reign"] for t in ts if t["reign"]})),
            "kind": Counter(t["kind"] for t in ts).most_common(1)[0][0],
            "woman": int(any(t["woman"] for t in ts)),
            "commonest_phrase": phrase,
            "examples": " ".join(t["slug"] for t in ts[:3]),
            "proposal": who or (f"person record {best[1]}" if best else ""),
            "candidates": len(cands),
            "candidate": best[1] if best else "",
            "candidate_span": best[2] if best else "",
            "candidate_flag": best[3] if best else "",
            "status": "proposed", "decided_by": DECIDED_BY, "note": "",
        })
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db", help="the served corpus (read-only)")
    ap.add_argument("--out", required=True, help="the decisions CSV to upsert into")
    ap.add_argument("--top", type=int, default=200)
    ap.add_argument("--ties", help="also write every intercession here")
    args = ap.parse_args(argv)
    ties, persons = readings(args.db)
    if args.ties:
        with open(args.ties, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(ties[0]))
            w.writeheader()
            w.writerows(ties)
    rows = propose(ties, persons, args.top)
    added = upsert_decision_csv(args.out, FIELDS, rows, key="asker")
    total = len(ties)
    covered = sum(r["intercessions"] for r in rows)
    print(f"intercessions {total}; with a beneficiary read"
          f" {sum(1 for t in ties if t['beneficiary'])}; top {len(rows)} askers cover"
          f" {covered} ({covered / total:.1%}); proposals: queen"
          f" {sum(1 for r in rows if r['proposal'] and not r['candidate'])},"
          f" one person record {sum(1 for r in rows if r['candidate'])},"
          f" several {sum(1 for r in rows if r['candidates'] > 1)},"
          f" none {sum(1 for r in rows if not r['proposal'] and r['candidates'] == 0)};"
          f" rows added {added}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
