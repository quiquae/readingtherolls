"""Mine the textual signature of each index head, as evidence for a model to read.

WHY THIS SHAPE. The index head WORD is usually absent from the text: homicide
appears in 958 entries and no editor ever used it as a head, while "for the
death of" appears in 10,270. But a citation still carries an editor's
judgement that a PAGE is about H, and although that is diluted about six to
one, the dilution is random while a formula is systematic. Scoring n-grams
from the cited pages against the corpus baseline recovers the signature:
Jews yields "the chirographers" and "the chest of the" -- the archa in which
Jewish debt bonds were kept -- at lift 365 and 686, with the word "Jews"
nowhere in it.

WHY NOT SHIP THE N-GRAMS. Murage alone yields 1,012 high-lift grams, 50 of
them containing "murage", and they are one template shattered by length and by
slot: "murage for seven years by", "murage for seven years", "murage for
seven", "murage for five years", "murage for one year". The truth is
`murage for N years`. Multiply 1,012 by 6,108 heads and n-grams are not a
representation anyone can use.

So this script produces EVIDENCE, not answers: a small bundle per head for a
model to read and abstract into one template. The model does the linguistic
generalisation it is good at, over pre-mined and inspectable evidence; the
template it writes is then applied deterministically to all 584,660 entries,
free and idempotent, and re-run for nothing whenever the OCR improves.

    python scripts/head_evidence.py [--min-cites 5] [--top 40]
"""
from __future__ import annotations
import argparse, collections, json, re, sqlite3, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORD = re.compile(r"[a-z][a-z']+")
HEAD = 200          # chars of the operative head; the calendar states the act there
LO, HI = 2, 5
PRUNE_EVERY = 60_000


def grams(text):
    w = WORD.findall(text[:HEAD])
    for n in range(LO, HI + 1):
        for i in range(len(w) - n + 1):
            yield " ".join(w[i:i + n])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(REPO / "data" / "rolls_public_demo.db"))
    ap.add_argument("--out", default=str(REPO / "data" / "aalt" / "head_evidence.jsonl"))
    ap.add_argument("--min-cites", type=int, default=5)
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--min-lift", type=float, default=8.0)
    a = ap.parse_args()
    conn = sqlite3.connect(a.db)

    # Names are high-lift BY CONSTRUCTION: rare corpus-wide, repeated inside one
    # document. "th de hakeford" scored lift 225 on Murage and is a man who
    # happened to sit on a few cited pages. Drop any gram containing one.
    names = {w.lower() for (n,) in conn.execute(
                "select canonical_name from locations where canonical_name is not null")
             for w in WORD.findall(n.lower()) if len(w) > 3}
    print(f"{len(names):,} place-name words to filter", file=sys.stderr)

    print("pass 1: corpus baseline", file=sys.stderr)
    base = collections.Counter(); N = 0
    for (t,) in conn.execute("select lower(entry_text) from entries where entry_text is not null"):
        N += 1; base.update(set(grams(t)))
        if N % PRUNE_EVERY == 0:
            # A gram seen once cannot be a formula, and keeping the long tail
            # is what would exhaust memory on this machine.
            base = collections.Counter({g: c for g, c in base.items() if c > 1})
            print(f"  {N:,} entries, {len(base):,} grams kept", file=sys.stderr)
    base = collections.Counter({g: c for g, c in base.items() if c > 2})
    print(f"baseline: {N:,} entries, {len(base):,} grams seen 3+ times", file=sys.stderr)

    heads = [h for (h, n) in conn.execute(
        "select subject, count(*) from entry_subjects group by 1 having count(*) >= ?",
        (a.min_cites,))]
    print(f"pass 2: {len(heads):,} heads with >= {a.min_cites} citations", file=sys.stderr)

    written = 0
    with open(a.out, "w") as fh:
        for i, head in enumerate(heads):
            ents = [t for (t,) in conn.execute(
                "select lower(e.entry_text) from entries e"
                " join entry_subjects s on s.entry_id = e.id"
                " where s.subject = ? and e.entry_text is not null", (head,))]
            if len(ents) < a.min_cites:
                continue
            loc = collections.Counter()
            for t in ents:
                loc.update(set(grams(t)))
            cands = []
            for g, n in loc.items():
                if n < 5 or g not in base:
                    continue
                if any(w in names for w in g.split()):
                    continue
                lift = (n / len(ents)) / (base[g] / N)
                if lift >= a.min_lift:
                    cands.append((round(lift, 1), n, g))
            if not cands:
                continue
            cands.sort(reverse=True)
            fh.write(json.dumps({
                "head": head, "cited_entries": len(ents),
                "evidence": [{"gram": g, "n": n, "lift": l} for l, n, g in cands[:a.top]],
            }, ensure_ascii=False) + "\n")
            written += 1
            if i % 400 == 0:
                print(f"  {i}/{len(heads)}  written={written}", file=sys.stderr)
    print(f"{written:,} head bundles -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
