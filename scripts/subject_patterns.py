"""Find the PHRASE that carries a subject, not the word that names it.

WHY. The corpus does not use subject-words. Measured over all 584,660 entries:
"for the death of" appears in 10,270 and "homicide" in 958, an 11x ratio, and
62% of the `homicide` hits are enumerated ("touching homicides, robberies and
other felonies") rather than about a killing. A vocabulary of single words
cannot express that, and `scripts/subject_vocab_mine.py` mined words.

METHOD. For each leaf, take the entries where its term sits in OPERATIVE
POSITION -- the first 120 characters, where the calendar states the act -- and
find the n-grams (2 to 5 words) most over-represented there against the corpus
baseline. An n-gram that is 20x commoner in the operative set than at large is
a candidate pattern for that subject.

This gives each leaf a detection rule expressed in the corpus's own language,
which is the thing the draft vocabulary lacks.
"""
from __future__ import annotations
import argparse, collections, csv, re, sqlite3, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WORD = re.compile(r"[a-z][a-z']+")
OPERATIVE = 120          # chars; the calendar states the act at the head


def grams(words, lo=2, hi=5):
    for n in range(lo, hi + 1):
        for i in range(len(words) - n + 1):
            yield " ".join(words[i:i + n])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(REPO / "data" / "rolls_public_demo.db"))
    ap.add_argument("--vocab", default=str(REPO / "data" / "aalt" / "subject_vocabulary_draft.csv"))
    ap.add_argument("--out", default=str(REPO / "data" / "aalt" / "subject_patterns.csv"))
    ap.add_argument("--min-lift", type=float, default=20.0)
    ap.add_argument("--top", type=int, default=6, help="patterns kept per leaf")
    a = ap.parse_args()

    conn = sqlite3.connect(a.db)
    rows = [(s, t) for (s, t) in conn.execute(
        "select slug, lower(entry_text) from entries where entry_text is not null")]
    print(f"{len(rows):,} entries", file=sys.stderr)

    # corpus baseline: how often does each n-gram appear ANYWHERE
    base = collections.Counter()
    for _, t in rows:
        base.update(set(grams(WORD.findall(t[:400]))))
    total = len(rows)
    print(f"baseline: {len(base):,} distinct n-grams", file=sys.stderr)

    vocab = list(csv.DictReader(open(a.vocab)))
    out = []
    for i, leaf in enumerate(vocab):
        term = leaf["term"].replace("-", " ")
        head = term.split()[0]
        op = [t for _, t in rows if head in t[:OPERATIVE]]
        if len(op) < 5:
            continue
        loc = collections.Counter()
        for t in op:
            loc.update(set(grams(WORD.findall(t[:OPERATIVE]))))
        cands = []
        for g, n in loc.items():
            if n < 5 or g not in base:
                continue
            lift = (n / len(op)) / max(base[g] / total, 1e-9)
            if lift >= a.min_lift:
                cands.append((round(lift, 1), n, base[g], g))
        cands.sort(reverse=True)
        for lift, n, b, g in cands[:a.top]:
            out.append(dict(facet=leaf["facet"], parent=leaf["parent"], term=leaf["term"],
                            pattern=g, in_operative=n, corpus_total=b, lift=lift))
        if i % 60 == 0:
            print(f"  {i}/{len(vocab)}", file=sys.stderr)

    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["facet", "parent", "term", "pattern",
                                           "in_operative", "corpus_total", "lift"])
        w.writeheader(); w.writerows(out)
    print(f"{len(out):,} patterns for {len({r['term'] for r in out}):,} leaves -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
