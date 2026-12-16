"""Which of the editors' subject terms belong together, and on what grounds.

Three separate tests, never blended into one number, because a curator merging
two terms has to know WHICH of them fired:

  the editors cross-reference them   "Tallage. See Taxation", "Coinage, see
      Mint", "Counterfeit money, see Crockards". The editors' own semantic
      links, and the only channel here that is authority rather than inference.
      There are few of them (39 pairs) and they are worth more than the rest.

  one spelling, two readings         Housbote/Housebote, Infangenethef/
      Infangenthef, Kiddles/Kidels, Hobblers/Hobelers. Found by the project's
      own phonetic skeleton (etl/phonetic.py), then held to a couple of letters
      by misreading_of, which is the shared test behind every other
      "these are one thing" decision made about scanned text here.

  the same entries                   How far two terms' entries overlap, as a
      Jaccard with the three raw counts printed beside it so it can be checked
      by eye.

A row can fire on more than one, and does: Housbote/Housebote is both a spelling
and an overlap. Every row records all the channels that fired.

One caution the numbers do not carry on their own. A Jaccard of exactly 1.00
does NOT mean two terms are synonyms; it means the full-text matcher cannot
separate them, because its porter stemmer folds them together. It is right about
Debt/Debts and wrong about Alien/Alienations, which are different things the
stemmer both reduces to "alien". So the note on those rows says what the number
really shows, and the curator settles it.

Proposals only; nothing is merged, and nothing is written to the corpus.

    python3 -m etl.subjectsim data/rolls_ocr_demo.db
    python3 -m etl.subjectsim data/rolls_ocr_demo.db --min-jaccard 0.5
"""
from __future__ import annotations

import argparse
import collections
import csv
import itertools
import json
import os
import sqlite3
import sys

from etl.db import connect as db_connect
from etl.phonetic import skeleton
from etl.subjectvocab import corpus_reach, normalize_head
from etl.subjecttags import DECIDED_BY, SUBJECT_TERMS_CSV, load_subject_terms
from etl.textnorm import fold_name, misreading_of

SUBJECT_SIMILAR_CSV = "data/aalt/subject_similar.csv"
SIMILAR_FIELDS = ["term_a", "term_b", "channels", "entries_a", "entries_b",
                  "entries_both", "jaccard", "evidence", "status",
                  "decided_by", "note"]

# Two terms may sit on most of the same pages simply by both being common
# (King and Lands share 78,574 entries at a Jaccard of 0.27 and mean nothing to
# each other), so the overlap channel only speaks well above that.
MIN_JACCARD = 0.3
MIN_SHARED = 10
# How many letters two readings of one word may differ by. At 1 the pair
# Kiddles/Kidels is lost; at 2 Heirs/Heresy is admitted. Kept at 2 and left
# for the curator, since the entry overlap on the same row exposes the false
# ones (Heirs and Heresy share almost no entries).
MAX_MISREADING = 2


def editor_crossrefs(conn: sqlite3.Connection, terms: dict) -> collections.Counter:
    """Pairs of vocabulary terms the printed indexes join with 'see' or
    'see also', counted by how many index records say so."""
    out: collections.Counter = collections.Counter()
    for head, see, see_also in conn.execute(
            "SELECT headword, see, see_also FROM printed_index"):
        a = normalize_head(head).lower()
        if a not in terms:
            continue
        targets = [see] if (see or "").strip() else []
        try:
            targets += [t for t in json.loads(see_also or "[]")
                        if isinstance(t, str)]
        except (ValueError, TypeError):
            pass
        for target in targets:
            b = normalize_head(target).lower()
            if b in terms and b != a:
                out[tuple(sorted((a, b)))] += 1
    return out


def spelling_variants(terms: dict) -> dict:
    """Pairs that are one word read two ways -> the skeleton they share.

    The skeleton groups candidates (it is deliberately loose, so Lepers and
    Leprosy land together); misreading_of then insists they are only a couple
    of letters apart."""
    by_skeleton: dict[str, list] = {}
    for term in terms:
        by_skeleton.setdefault(skeleton(term.replace(" ", "")), []).append(term)
    out = {}
    for key, group in by_skeleton.items():
        if len(group) < 2 or not key:
            continue
        for a, b in itertools.combinations(sorted(group), 2):
            if misreading_of(fold_name(a), fold_name(b), MAX_MISREADING):
                out[(a, b)] = key
    return out


def entry_overlap(conn: sqlite3.Connection, terms: dict
                  ) -> tuple[dict, collections.Counter]:
    """(term -> how many entries use it, pair -> how many use both).

    Counted through an entry-to-terms index rather than by intersecting every
    pair of sets: 659 terms are 217,000 pairs, but only 132,000 of them ever
    share an entry.

    The sets come from one literal pass over the corpus. They used to come from
    the full-text index, whose stemmer answered "Alien" and "Alienations" with
    the same 15,370 entries and so reported a Jaccard of 1.00 between two
    different things. Counted literally they are 5,053 and 9,048."""
    reach = corpus_reach(conn, terms, keep_entries=terms)
    sets = {t: reach[t]["entry_ids"] for t in terms}
    on_entry: dict[int, list] = {}
    for term, entries in sets.items():
        for eid in entries:
            on_entry.setdefault(eid, []).append(term)
    shared: collections.Counter = collections.Counter()
    for present in on_entry.values():
        if len(present) > 1:
            present.sort()
            for pair in itertools.combinations(present, 2):
                shared[pair] += 1
    return {t: len(s) for t, s in sets.items()}, shared


def similar_pairs(conn: sqlite3.Connection, terms: dict,
                  min_jaccard: float = MIN_JACCARD,
                  min_shared: int = MIN_SHARED) -> list:
    """Every pair any channel fires on, with all three channels' evidence."""
    xrefs = editor_crossrefs(conn, terms)
    variants = spelling_variants(terms)
    sizes, shared = entry_overlap(conn, terms)
    rows = []
    for pair in sorted(set(xrefs) | set(variants) | set(shared)):
        a, b = pair
        both = shared.get(pair, 0)
        union = sizes.get(a, 0) + sizes.get(b, 0) - both
        jaccard = (both / union) if union else 0.0
        overlaps = both >= min_shared and jaccard >= min_jaccard
        channels, evidence = [], []
        if pair in xrefs:
            n = xrefs[pair]
            channels.append("the editors cross-reference them")
            evidence.append(f"{n} index record{'' if n == 1 else 's'} print"
                            f"{'s' if n == 1 else ''} 'see' between them")
        if pair in variants:
            channels.append("one spelling, two readings")
            evidence.append(f"one phonetic skeleton '{variants[pair]}'")
        if overlaps:
            channels.append("the same entries")
            evidence.append(f"{both:,} entries use both")
        if not channels:
            continue
        rows.append({
            "term_a": terms[a], "term_b": terms[b],
            "channels": "; ".join(channels),
            "entries_a": sizes.get(a, 0), "entries_b": sizes.get(b, 0),
            "entries_both": both, "jaccard": f"{jaccard:.2f}",
            "evidence": "; ".join(evidence),
            "status": "proposed", "decided_by": DECIDED_BY,
            "note": _note(jaccard, both, channels),
        })
    return rows


def _note(jaccard: float, both: int, channels: list) -> str:
    if both and jaccard >= 0.999:
        return ("identical entry sets, which shows the text matcher cannot"
                " separate them (its stemmer folds them), not that they mean"
                " the same thing")
    if channels[0].startswith("the editors"):
        return "the editors' own cross reference, the strongest ground here"
    if not both and "one spelling, two readings" in channels:
        return ("no entry uses both, which is what two spellings of one word"
                " do; judge the word, not the overlap")
    if not both:
        return "no entry uses both, so the resemblance may be coincidence"
    return f"proposed on {len(channels)} of the three tests"


def groups(rows: list) -> list:
    """Connected components over the proposed pairs, which is what a curator
    is really deciding: a cluster to keep apart or fold into one tag."""
    parent: dict[str, str] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for r in rows:
        a, b = find(r["term_a"]), find(r["term_b"])
        if a != b:
            parent[a] = b
    out: dict[str, list] = {}
    for term in parent:
        out.setdefault(find(term), []).append(term)
    return sorted((sorted(g) for g in out.values() if len(g) > 1),
                  key=lambda g: (-len(g), g[0]))


def load_similar(path: str = SUBJECT_SIMILAR_CSV) -> dict:
    """-> {(term_a lower, term_b lower): row}."""
    out: dict[tuple, dict] = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            key = ((row.get("term_a") or "").strip().lower(),
                   (row.get("term_b") or "").strip().lower())
            if all(key):
                out[key] = row
    return out


def propose(conn: sqlite3.Connection, terms_csv: str = SUBJECT_TERMS_CSV,
            csv_path: str = SUBJECT_SIMILAR_CSV, quiet: bool = False,
            min_jaccard: float = MIN_JACCARD) -> list:
    """Add pairs the file lacks, and refresh the machine's own undecided ones.

    The same rule as etl/subjecttags.propose, and here for the same reason: the
    overlap counts on these rows used to come from the full-text index, and a
    Jaccard computed from it said 1.00 for pairs that are not one thing. A row
    a human has touched is left exactly as found; the machine's own are
    recomputed, and WITHDRAWN where the machine no longer proposes them.

    The withdrawal is not tidiness. Fixing the matcher stopped 16 pairs firing
    at all, Alien/Alienations among them, and a refresh that only rewrites what
    still fires would have left that row in the file still claiming the two are
    one thing. An undecided proposal the machine has stopped making is not a
    finding anyone should be asked to rule on."""
    terms = {t: r["term"] for t, r in load_subject_terms(terms_csv).items()}
    if not terms:
        raise SystemExit(f"{terms_csv} is empty; run etl.subjecttags first")
    rows = similar_pairs(conn, terms, min_jaccard)
    existing = load_similar(csv_path)
    fresh = {(r["term_a"].lower(), r["term_b"].lower()): r for r in rows}
    kept, refreshed, withdrawn = [], 0, 0
    for key, old in existing.items():
        mine = ((old.get("status") or "").strip() == "proposed"
                and (old.get("decided_by") or "").strip() == DECIDED_BY)
        if not mine:
            kept.append(old)                    # somebody else's row, untouched
        elif key in fresh:
            kept.append(fresh[key])
            refreshed += 1
        else:
            withdrawn += 1
    new = [r for key, r in fresh.items() if key not in existing]
    if new or refreshed or withdrawn:
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SIMILAR_FIELDS)
            w.writeheader()
            for row in kept + new:
                w.writerow({k: row.get(k, "") for k in SIMILAR_FIELDS})
    if not quiet:
        print(f"subjectsim: proposed {len(new)} pairs, refreshed {refreshed},"
              f" withdrew {withdrawn} it no longer proposes"
              f" ({len(existing)} already in {csv_path})", file=sys.stderr)
    return rows


def print_report(rows: list, show: int = 20, out=sys.stdout) -> None:
    p = lambda *a: print(*a, file=out)                               # noqa: E731
    fired: collections.Counter = collections.Counter()
    for r in rows:
        for c in r["channels"].split("; "):
            fired[c] += 1
    p(f"{len(rows)} proposed pairs")
    for channel, n in fired.most_common():
        p(f"  {n:>5}  {channel}")
    editorial = [r for r in rows
                 if "the editors cross-reference them" in r["channels"]]
    p("")
    p(f"the editors' own cross references ({len(editorial)})")
    for r in sorted(editorial, key=lambda r: -r["entries_both"])[:show]:
        p(f"  {r['term_a']} | {r['term_b']}"
          f"   ({r['entries_both']:,} entries use both)")
    p("")
    clusters = groups(rows)
    p(f"{len(clusters)} clusters, largest first")
    for g in clusters[:show]:
        p("  " + ", ".join(g))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.subjectsim", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--terms-csv", default=SUBJECT_TERMS_CSV)
    ap.add_argument("--csv", default=SUBJECT_SIMILAR_CSV)
    ap.add_argument("--min-jaccard", type=float, default=MIN_JACCARD)
    ap.add_argument("--show", type=int, default=20)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    rows = propose(conn, args.terms_csv, args.csv, args.quiet, args.min_jaccard)
    print_report(rows, args.show)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
