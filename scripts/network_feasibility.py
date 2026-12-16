"""What a people network of this corpus would stand on, measured before building.

On 9 November 2026 the owner asked for "a big network analysis project on
readingtherolls ... with cooccurence etc", then "how would we do that". The
corpus already holds one network: `etl.network` (August 2026) builds a
popularity-adjusted edge set, 123,259 edges over 77,121 people. But its file,
`rolls_network.db`, was on neither the laptop nor the VPS that day, so no
reader has seen an edge; its 39-edge review sample has no verdicts, and its
4,633 family rows are all `proposed`.

Before rebuilding it, or building anything bigger, this asks the corpus what
a network would be made of:

1. how many canonical entries name two or more resolved people, and how much
   of the raw pairing the longest lists give (why `etl.network` weights a
   shared entry by (k-1)^-0.74);
2. which acts and which quarter-centuries the pairs come from;
3. how many of the busiest person records are flagged as more than one man,
   since a conflated record is a false broker;
4. which TYPED layers exist (a stated kinship, a debt, an attorney) that
   would give an edge a direction and a meaning;
5. how often the cue phrases of role layers not yet built occur.

Read-only on every database it opens. Nothing is written.

Usage:
    python3 -m scripts.network_feasibility <served.db> [--full <rebuild.db>] [--json OUT]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict

from etl.canonical import canonical_sql
from etl.db import connect

try:
    from etl.network import SIZE_BANDS, band_label
except ImportError:  # the VPS venv has no numpy, which etl.network imports
    SIZE_BANDS = [(2, 2), (3, 5), (6, 10), (11, 20), (21, 50), (51, 100),
                  (101, 200), (201, 10 ** 9)]

    def band_label(lo: int, hi: int) -> str:
        return f"{lo}-{hi}" if hi < 10 ** 8 else f"{lo}+"

ALPHA = 0.74          # etl.network's measured decay, from its docstring
SPAN_YEARS = 70       # the span queue's threshold (etl.personconflation)

# Cue phrases for role layers, as FTS5 queries (the index is porter-stemmed,
# so a prefix is written on the stem).
CUES = [
    ("at the instance of", '"at the instance of"'),
    ("at the request of", '"at the request of"'),
    ("mainpernors / mainprise", "mainpern* OR mainpris* OR manucapt*"),
    ("attorneys", "attorney*"),   # attorn* also catches attorned, attornment
    ("oyer and terminer", '"oyer and terminer"'),
    ("keepers / justices of the peace", '"of the peace"'),
    ("array", '"of array"'),
]


def pairs(k: int) -> int:
    return k * (k - 1) // 2


def measure(db: str) -> dict:
    conn = connect(db, readonly=True)
    canon = canonical_sql(conn, "e")
    meta = {}
    for eid, year, ptype in conn.execute(
            f"SELECT e.id, e.year, e.primary_type FROM entries e WHERE {canon}"):
        meta[eid] = (year, ptype or "(none)")
    out = {"entries_canonical": len(meta),
           "entries_all": conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]}

    k = Counter()
    for eid, _pid in conn.execute("SELECT entry_id, person_id FROM entry_persons"):
        if eid in meta:
            k[eid] += 1

    # 1. list sizes, raw pairs and weighted pair mass
    band_entries, band_pairs, band_mass = Counter(), Counter(), Counter()
    for eid, n in k.items():
        if n < 2:
            continue
        for lo, hi in SIZE_BANDS:
            if lo <= n <= hi:
                b = band_label(lo, hi)
                break
        band_entries[b] += 1
        band_pairs[b] += pairs(n)
        band_mass[b] += pairs(n) * (n - 1) ** -ALPHA
    tot_pairs, tot_mass = sum(band_pairs.values()), sum(band_mass.values())
    out["entries_with_a_person"] = len(k)
    out["entries_with_2plus"] = sum(band_entries.values())
    out["max_people_in_one_entry"] = max(k.values()) if k else 0
    out["raw_pairs"] = tot_pairs
    out["by_list_size"] = [
        {"people": band_label(lo, hi), "entries": band_entries[band_label(lo, hi)],
         "raw_pairs_share": round(band_pairs[band_label(lo, hi)] / tot_pairs, 4),
         "weighted_share": round(band_mass[band_label(lo, hi)] / tot_mass, 4)}
        for lo, hi in SIZE_BANDS]

    # 2. which acts, which quarter-centuries
    by_type, by_q = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for eid, n in k.items():
        if n < 2:
            continue
        year, ptype = meta[eid]
        q = f"{year // 25 * 25}" if year else "no year"
        for d, key in ((by_type, ptype), (by_q, q)):
            d[key][0] += 1
            d[key][1] += pairs(n)
    out["by_act_type"] = [
        {"type": t, "entries": v[0], "raw_pairs_share": round(v[1] / tot_pairs, 4)}
        for t, v in sorted(by_type.items(), key=lambda kv: -kv[1][1])[:12]]
    out["by_quarter_century"] = [
        {"from": q, "entries": v[0], "raw_pairs": v[1]}
        for q, v in sorted(by_q.items(), key=lambda kv: (kv[0] == "no year", kv[0]))]

    # 3. people, and the records that hold more than one man
    flagged = {}
    for pid, rung in conn.execute("SELECT person_id, rung FROM person_conflation"):
        flagged[pid] = rung
    for pid, lo, hi in conn.execute(
            "SELECT id, date_min, date_max FROM persons"
            " WHERE date_min IS NOT NULL AND date_max IS NOT NULL"):
        try:
            if int(str(hi)[:4]) - int(str(lo)[:4]) > SPAN_YEARS:
                flagged.setdefault(pid, f"span over {SPAN_YEARS}")
        except ValueError:
            pass
    inc, linkable = Counter(), set()
    f_in_entry = Counter()
    for eid, pid in conn.execute("SELECT entry_id, person_id FROM entry_persons"):
        if eid not in meta:
            continue
        inc[pid] += 1
        if k[eid] >= 2:
            linkable.add(pid)
            f_in_entry[eid] += pid in flagged
    out["persons_table"] = conn.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
    out["persons_in_canonical_entries"] = len(inc)
    out["persons_with_a_possible_edge"] = len(linkable)
    out["persons_flagged_more_than_one_man"] = len(flagged)
    out["flagged_by"] = dict(Counter(flagged.values()).most_common())
    touch = sum(pairs(n) - pairs(n - f_in_entry[eid])
                for eid, n in k.items() if n >= 2)
    out["raw_pairs_touching_a_flagged_record"] = round(touch / tot_pairs, 4)
    ranked = [p for p, _ in inc.most_common()]
    out["top_flagged_share"] = {
        str(n): round(sum(p in flagged for p in ranked[:n]) / n, 3)
        for n in (20, 100, 1000, 10000)}
    names = {}
    top = ranked[:20]
    for pid, name, lo, hi in conn.execute(
            f"SELECT id, canonical_name, date_min, date_max FROM persons"
            f" WHERE id IN ({','.join('?' * len(top))})", top):
        names[pid] = (name, lo, hi)
    out["top_20"] = [{"person": names.get(p, ("?",))[0], "entries": inc[p],
                      "span": f"{names.get(p, (0, '', ''))[1]}-{names.get(p, (0, '', ''))[2]}",
                      "flag": flagged.get(p, "")} for p in top]

    # 4. typed layers on this corpus
    rel = conn.execute(
        "SELECT COUNT(*), SUM(related_person_id IS NOT NULL) FROM person_relationships"
    ).fetchone()
    pairs_resolved = conn.execute(
        "SELECT COUNT(*) FROM (SELECT DISTINCT MIN(person_id, related_person_id),"
        " MAX(person_id, related_person_id) FROM person_relationships"
        " WHERE related_person_id IS NOT NULL"
        " AND related_person_id <> person_id)").fetchone()[0]
    out["stated_relationships"] = {"rows": rel[0], "resolved_rows": rel[1],
                                   "resolved_pairs": pairs_resolved}
    out["facts_served"] = [
        {"predicate": p, "role": r, "object": o, "rows": n}
        for p, r, o, n in conn.execute(
            "SELECT predicate, role, object_kind, COUNT(*) FROM person_fact"
            " GROUP BY 1, 2, 3 ORDER BY 4 DESC LIMIT 12")]

    # 5. cue phrases
    cues = []
    for label, q in CUES:
        ids = [r[0] for r in conn.execute(
            "SELECT rowid FROM entries_fts WHERE entries_fts MATCH ?", (q,))]
        cues.append({"cue": label, "fts": q, "entries": len(ids),
                     "canonical": sum(i in meta for i in ids)})
    out["cues"] = cues
    conn.close()
    return out


def measure_full(db: str) -> dict:
    """The fact layer in the unstripped build: which facts name the other end."""
    conn = connect(db, readonly=True)
    rows = [{"predicate": p, "role": r, "rows": n, "names_the_other_person": named}
            for p, r, n, named in conn.execute(
                "SELECT predicate, role, COUNT(*), SUM(object_text NOT IN ('', '(unnamed)'))"
                " FROM person_fact WHERE object_kind = 'person'"
                " GROUP BY 1, 2 ORDER BY 3 DESC LIMIT 20")]
    office = conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT person_id), COUNT(DISTINCT object_text)"
        " FROM person_fact WHERE object_kind = 'office'").fetchone()
    total = conn.execute("SELECT COUNT(*) FROM person_fact").fetchone()[0]
    conn.close()
    return {"facts_total": total, "person_object_facts": rows,
            "office_facts": {"rows": office[0], "persons": office[1],
                             "offices": office[2]}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db", help="the served corpus (read-only)")
    ap.add_argument("--full", help="the unstripped build, for the fact layer")
    ap.add_argument("--json", help="write the measurements here")
    args = ap.parse_args(argv)
    out = {"served": measure(args.db)}
    if args.full:
        out["full"] = measure_full(args.full)
    text = json.dumps(out, indent=1, ensure_ascii=False)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
