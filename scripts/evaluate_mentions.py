"""How well does the mention layer read the corpus? Measured per stratum.

An aggregate placement rate hides the thing worth knowing. The layer may read
95% of short English Patent grants and 40% of Latin Close writs, and one
average number reports neither. So this evaluates on the stratified sample from
etl.diversesample -- the corners, not the dense middle -- and breaks every
figure down by series, by length, by crowd size and by the named hard cases.

It measures three things, none of which needs a hand-labelled gold set:

  placement -- of the person LINKS the corpus already asserts for an entry, how
    many did the layer locate at an offset in that entry's text. A link it
    cannot place is real information (Latin declension, OCR damage, an index
    cross-reference), and the rate is honest because the denominator is fixed
    by etl.people, not by this layer.

  self-consistency -- every placed person mention should fold onto the name of
    the person it resolves to. This catches a locate bug that put an offset on
    the wrong span. It cannot catch a name that is wrong in entry_persons.

  a hand-audit dump -- for a small stratified subset, each mention with the
    surrounding text, written to a file a person can read in ten minutes. The
    machine cannot certify precision; this is what makes it checkable.

    python3 scripts/evaluate_mentions.py <db> [--audit N]
"""
from __future__ import annotations

import argparse
import sys
from collections import defaultdict

sys.path.insert(0, ".")
from etl.db import connect
from etl.diversesample import draw
from etl.textnorm import fold_name


def evaluate(conn, sample: list[dict]) -> dict:
    ids = [e["id"] for e in sample]
    by_id = {e["id"]: e for e in sample}
    qmark = ",".join("?" * len(ids))

    links = defaultdict(set)
    for r in conn.execute(
            f"SELECT entry_id, person_id FROM entry_persons WHERE entry_id IN ({qmark})", ids):
        links[r["entry_id"]].add(r["person_id"])

    # A link the builder charged to the quarantine (its name is in a dead act)
    # measures the quarantine, not this layer. Held out of the placement rate
    # and reported on its own line. Read straight from the residue table the
    # builder writes, so the two never disagree.
    held_out = defaultdict(set)
    for r in conn.execute(
            "SELECT entry_id, person_id FROM unplaced_person_link"
            f" WHERE reason='quarantined' AND entry_id IN ({qmark})", ids):
        held_out[r["entry_id"]].add(r["person_id"])

    placed = defaultdict(set)
    mentions = defaultdict(list)
    for r in conn.execute(
            "SELECT entry_id, resolved_id, surface, char_start FROM entry_mention"
            f" WHERE kind='person' AND entry_id IN ({qmark})", ids):
        if r["resolved_id"] is not None:
            placed[r["entry_id"]].add(r["resolved_id"])
        mentions[r["entry_id"]].append(r)

    canon = {r["id"]: r["canonical_name"] for r in conn.execute(
        f"SELECT id, canonical_name FROM persons")}

    # per-stratum placement, and a self-consistency count
    strata: dict[str, list[int]] = defaultdict(lambda: [0, 0])   # placed, total
    quar_links = 0
    mism = 0
    mism_examples = []
    for eid in ids:
        held = held_out.get(eid, set())
        quar_links += len(held)
        want = links[eid] - held           # only links we actually tried to place
        if not want:
            continue
        got = placed[eid] & want
        for axis in ("series", "lband", "pband", "rband"):
            k = f"{axis}={by_id[eid][axis]}"
            strata[k][0] += len(got)
            strata[k][1] += len(want)
        if by_id[eid].get("hard"):
            k = f"hard={by_id[eid]['hard']}"
            strata[k][0] += len(got)
            strata[k][1] += len(want)
        for m in mentions[eid]:
            cn = canon.get(m["resolved_id"]) or ""
            fs, fc = fold_name(m["surface"]), fold_name(cn)
            # surface should share a token with the canonical fold; Latin forms
            # fold apart on the forename but share the surname
            if fc and fs and not (set(fs.split()) & set(fc.split())):
                mism += 1
                if len(mism_examples) < 12:
                    mism_examples.append((eid, m["surface"], cn))

    total_placed = sum(v[0] for k, v in strata.items() if k.startswith("series="))
    total_want = sum(v[1] for k, v in strata.items() if k.startswith("series="))
    return {"strata": strata, "mismatch": mism, "mism_examples": mism_examples,
            "total_placed": total_placed, "total_want": total_want,
            "quar_links": quar_links, "n_entries": len(ids)}


def audit_dump(conn, sample: list[dict], path: str, n: int = 30) -> None:
    picks = [e for e in sample if e.get("hard")][:n // 2]
    picks += [e for e in sample if not e.get("hard")][:n - len(picks)]
    ids = [e["id"] for e in picks]
    qmark = ",".join("?" * len(ids))
    text = {r["id"]: r["entry_text"] for r in conn.execute(
        f"SELECT id, entry_text FROM entries WHERE id IN ({qmark})", ids)}
    canon = {r["id"]: r["canonical_name"] for r in conn.execute(
        "SELECT id, canonical_name FROM persons")}
    loc = {r["id"]: r["canonical_name"] for r in conn.execute(
        "SELECT id, canonical_name FROM locations")}
    ment = defaultdict(list)
    for r in conn.execute(
            "SELECT entry_id, kind, surface, char_start, char_end, resolved_id"
            f" FROM entry_mention WHERE entry_id IN ({qmark}) ORDER BY entry_id, char_start", ids):
        ment[r["entry_id"]].append(r)
    with open(path, "w") as f:
        for e in picks:
            eid = e["id"]
            t = text.get(eid) or ""
            f.write(f"\n{'='*78}\nentry {eid}  [{e['series']} · {e['pband']} people · "
                    f"{e['lband']} · {e.get('why','')}]\n")
            f.write(f"TEXT: {t[:600]}\n\n")
            for m in ment[eid]:
                table = loc if m["kind"] == "place" else canon
                who = table.get(m["resolved_id"]) or "-"
                ctx = t[max(0, m["char_start"]-25):m["char_end"]+25].replace("\n", " ")
                flag = ""
                if m["kind"] == "person":
                    fs, fc = fold_name(m["surface"]), fold_name(who)
                    if fc and not (set(fs.split()) & set(fc.split())):
                        flag = "  <-- CHECK"
                f.write(f"  [{m['kind']:6}] {m['surface'][:24]:24} -> {who[:26]:26}"
                        f" | …{ctx}…{flag}\n")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--n", type=int, default=240)
    ap.add_argument("--audit", type=int, default=30)
    ap.add_argument("--auditfile", default="/tmp/mention_audit.txt")
    a = ap.parse_args(argv)
    conn = connect(a.db)
    try:
        sample = draw(conn, a.n)
        res = evaluate(conn, sample)
        audit_dump(conn, sample, a.auditfile, a.audit)
    finally:
        conn.close()

    print(f"sample: {res['n_entries']} entries "
          f"({res['quar_links']} links held out as quarantined)")
    print(f"OVERALL placement among minable links: {res['total_placed']:,} / "
          f"{res['total_want']:,} = "
          f"{100*res['total_placed']/max(1,res['total_want']):.1f}%\n")
    for axis in ("series", "lband", "pband", "rband", "hard"):
        keys = sorted(k for k in res["strata"] if k.startswith(axis + "="))
        if not keys:
            continue
        print(f"--- by {axis} ---")
        for k in keys:
            p, t = res["strata"][k]
            bar = "#" * int(30 * p / t) if t else ""
            print(f"  {k:26} {p:6,}/{t:6,}  {100*p/t if t else 0:5.1f}%  {bar}")
        print()
    print(f"self-consistency: {res['mismatch']} placed mentions fold apart from "
          f"their resolved name")
    for eid, surf, cn in res["mism_examples"]:
        print(f"    entry {eid}: {surf!r} -> {cn!r}")
    print(f"\nhand-audit written to {a.auditfile}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
