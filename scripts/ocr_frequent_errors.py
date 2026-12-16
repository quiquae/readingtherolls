#!/usr/bin/env python3
"""Find the systematic OCR errors that are too FREQUENT for ocr_suspects.py to see.

`scripts/ocr_suspects.py` defines a suspect token as one occurring <= 2 times in
its volume (`_suspect_tokens`), and its substitution pass additionally skips any
token occurring >= 12 times corpus-wide. Both rules are there for good reason --
they stop `wessex`->`essex` -- but together they make the scorer blind to the
single largest defect in this corpus: `Rex` is read as `Rzx` 3,296 times and
`Rrx` 3,284 times. Those tokens occur in the THOUSANDS, so they are never rare,
never suspect, and never proposed. Correcting all 7,413 of them moves the mean
suspect score of their volume by 0.00002 and reflags nothing.

This script inverts the rarity test. A misreading that a scanner repeats
mechanically is frequent in the volume it damages and absent everywhere else,
while real vocabulary is spread across volumes. So we look for a token that is

  * frequent INSIDE one volume (>= --min-vol occurrences), and
  * concentrated there (>= --concentration of its corpus occurrences), and
  * one edit from a word that is frequent ACROSS the corpus, and
  * itself not frequent across the corpus outside that volume.

Output is a proposal table: `decided_by` this script, `status` proposed. Nothing
is applied. A reading is marked and superseded by a human, never deleted.

    python3 scripts/ocr_frequent_errors.py --db data/rolls_public_demo.db \
        --out data/nightly/ocr_frequent_errors.csv
"""
from __future__ import annotations
import argparse, collections, csv, re, sqlite3, sys

WORD = re.compile(r"[A-Za-z][A-Za-z']{2,}")


def _deletion_index(words):
    """Index words by their single-deletion variants (same trick as ocr_suspects)."""
    idx = {}
    for w in words:
        idx.setdefault(w, set()).add(w)
        for i in range(len(w)):
            idx.setdefault(w[:i] + w[i + 1:], set()).add(w)
    return idx


def _edit1(a: str, b: str) -> bool:
    """True if a and b differ by one substitution, insertion or deletion."""
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(1 for x, y in zip(a, b) if x != y) == 1
    if la > lb:
        a, b, la, lb = b, a, lb, la
    i = 0
    while i < la and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/rolls_public_demo.db")
    ap.add_argument("--out", default="data/nightly/ocr_frequent_errors.csv")
    ap.add_argument("--min-vol", type=int, default=25,
                    help="occurrences inside one volume to count as systematic")
    ap.add_argument("--concentration", type=float, default=0.90,
                    help="share of a token's corpus uses that must sit in the"
                         " volumes where it is systematic")
    ap.add_argument("--target-min", type=int, default=500,
                    help="corpus occurrences that make the candidate correction a real word")
    ap.add_argument("--target-vols", type=int, default=20,
                    help="volumes a candidate correction must appear in. Real"
                         " vocabulary is spread across the corpus; a garbled"
                         " form that happens to be frequent is not, and without"
                         " this the table proposes garble->garble (coih->coi).")
    a = ap.parse_args(argv)

    conn = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    q = ("select coalesce(v.volume_code,''), e.entry_text from entries e "
         "left join volumes v on v.id = e.volume_id where e.entry_text is not null")
    print("pass 1: per-volume and corpus vocabularies", file=sys.stderr)
    freqs: dict = collections.defaultdict(collections.Counter)
    corpus = collections.Counter()
    for vol, text in conn.execute(q):
        ws = [w.lower() for w in WORD.findall(text)]
        freqs[vol].update(ws)
        corpus.update(ws)

    # How many volumes each token appears in. Real vocabulary is spread; a
    # scanner's mechanical misreading is confined to the volumes it damaged.
    spread = collections.Counter()
    for f in freqs.values():
        spread.update(f.keys())

    # The correction targets: words frequent across the corpus AND spread across
    # it. Frequency alone is not enough -- in the Record Commission Latin
    # volumes the garbled abbreviations are themselves frequent, so a
    # frequency-only target list proposed coih->coi and bedibs->bedib.
    targets = {w for w, k in corpus.items()
               if k >= a.target_min and spread[w] >= a.target_vols}
    idx = _deletion_index(targets)
    print(f"  {len(freqs)} volumes, {len(targets):,} frequent+spread corpus words",
          file=sys.stderr)

    # Where is each token systematic? A scanning error often spans the volumes
    # of one series: `rrx` for `rex` is 2,324 in Rotuli Litterarum Clausarum
    # vol 1 and 956 in vol 2, so a per-volume concentration test scores it 0.71
    # and discards the largest defect in the corpus. Concentration is therefore
    # measured over ALL the volumes where the token is systematic.
    systematic_total = collections.Counter()
    for vol, f in freqs.items():
        for w, k in f.items():
            if k >= a.min_vol:
                systematic_total[w] += k

    rows = []
    for vol, f in freqs.items():
        for w, k in f.items():
            if k < a.min_vol or w in targets:
                continue
            if corpus[w] and systematic_total[w] / corpus[w] < a.concentration:
                continue
            cand = set(idx.get(w, ()))
            for i in range(len(w)):
                cand |= set(idx.get(w[:i] + w[i + 1:], ()))
            cand = {c for c in cand if c != w and _edit1(w, c)}
            if len(cand) != 1:
                continue                      # ambiguous: leave it for a human
            good = cand.pop()
            rows.append({
                "misread": w, "should_be": good, "volume": vol,
                "occurrences_in_volume": k, "occurrences_in_corpus": corpus[w],
                "target_corpus_freq": corpus[good],
                "target_volumes": spread[good],
                "concentration": round(systematic_total[w] / max(corpus[w], 1), 3),
                "decided_by": "scripts.ocr_frequent_errors", "status": "proposed",
            })
    rows.sort(key=lambda r: -r["occurrences_in_volume"])
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else
                           ["misread", "should_be", "volume",
                            "occurrences_in_volume", "occurrences_in_corpus",
                            "target_corpus_freq", "target_volumes",
                            "concentration", "decided_by", "status"])
        w.writeheader(); w.writerows(rows)
    tot = sum(r["occurrences_in_volume"] for r in rows)
    print(f"{len(rows):,} frequent systematic errors proposed "
          f"({tot:,} token occurrences) -> {a.out}")
    for r in rows[:25]:
        print(f"  {r['occurrences_in_volume']:6d}  {r['misread']:16s} -> "
              f"{r['should_be']:16s} {r['volume']}")

    # A detector that misses the case it was built for is not a detector. The
    # Rex confusion is the largest known defect in this corpus; if a threshold
    # change ever hides it again, say so here rather than reporting a clean run.
    found = {r["misread"] for r in rows}
    missing = [w for w in ("rrx", "rzx", "rxx") if w not in found]
    if missing:
        print(f"\nSELF-CHECK FAILED: the known Rex misreadings {missing} were "
              f"not proposed. Thresholds are hiding the corpus's largest "
              f"systematic error.", file=sys.stderr)
        return 1
    print("\nself-check: the known Rex misreadings (rrx, rzx, rxx) are proposed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
