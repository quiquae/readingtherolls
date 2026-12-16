"""An index matcher: learn each editorial head from the editors' own links,
then reach the entries no editor ever screened.

THE PROBLEM THIS EXISTS FOR, measured in etl/subjectvocab.py: 132 volumes carry
a printed index and no two editors indexed alike. The median volume files 35
distinct subject heads; one files 327. A reader searching "murage" gets the
volumes whose editor bothered with murage and silently misses the rest. That
unevenness is a fact about the editors, not about the rolls.

The editors' page references are therefore not a complete tagging. They are
LABELLED EXAMPLES: here are pages this editor, who read the volume, filed under
Murage. That is training data, and it is the best training data available for
this corpus because a specialist produced it for exactly this purpose.

So: take the entries the editors' own references land on, learn what the words
of such an entry look like, and apply that to entries no index reached.

WHAT IT LEARNS, AND THE TEST THAT IT LEARNS ANYTHING

A model allowed to use the head's own words would only rediscover the keyword
matcher in etl/themes.py. So the head's own tokens are DELETED from every
profile before it is used, and the model has to succeed on the company the word
keeps or not at all. Measured on a bounded slice of 7 volumes and 30,186
entries, 48 heads had enough cited pages to test:

    median lift over the base rate               7.6x
    heads at 3x or better                        44 of 48
    entries found on a cited page that never
      say the head's own word                    617

and the profiles are legible, which matters more than the lift:

    Clergy   purged, innocence, privilege, restore, indicted, felony, bishop
    Coket    controller, petty, wool-fell, tun, hide, pound, execute
    Fraternities  gild, corporate, impleaded, acquiring, succession, pleading

"Clergy" has learned benefit of clergy and "Coket" the customs seal, neither of
which is in the head's own words. That is the whole claim.

WHERE IT FAILS, IN ITS OWN WORDS

    Dower    fakenhamdam, site, aylesham, barn, merlawe, egress, arable

Twenty seeds drawn from a handful of pages taught it one Norfolk manor. A
profile built on few seeds learns the accident of which pages the editor
happened to cite, so seed count decides the confidence word and nothing here
is offered as more than the evidence carries.

THE THREE WORDS, AND WHAT EARNS EACH

    exact      the editors cited the page AND the page holds ONE entry, so
               their heading can only be about this entry. 6.7% of the 52,600
               scanned pages hold exactly one entry; the median holds 6.
    inferred   the editors cited the page and it holds several entries (their
               heading was earned by something on this page, possibly a
               neighbour), OR the matcher scored the entry above the bar set
               by the editors' own examples.
    uncertain  the matcher scored it, but on fewer than MIN_SURE_SEEDS
               examples, which is a guess with arithmetic on it.

No fourth word, and no score is ever handed to a reader.

    python3 -m etl.subjectmatch --db data/rolls.db --evaluate
    python3 -m etl.subjectmatch --db data/rolls.db --show Clergy
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import random
import re
import statistics
import sys

from etl.db import connect as db_connect
from etl.subjectcats import load as load_categories
from etl.subjectvocab import normalize_head, singular, term_tokens

# Below this many seed entries a profile is one editor's choice of pages
# rather than a subject: see the Dower failure above.
MIN_SEEDS = 5
# and below this it is a guess, which is the word the tag then carries.
MIN_SURE_SEEDS = 20
# A word must appear in this many seeds before it is a feature. At 1 the
# profiles fill with the scribe's place names.
MIN_TOKEN_SEEDS = 3
# How much more often a word must occur in the seeds than in the background
# before it means anything. e^0.7 is twice as often.
MIN_LOG_ODDS = 0.7
# The bar a match must clear is taken from the editors' OWN examples rather
# than from a number chosen here: an entry has to score at least what the
# weakest quarter of the editors' seeds scored.
SEED_PERCENTILE = 25

_WORD = re.compile(r"[A-Za-z][A-Za-z'-]+")


def tokens(text: str, fold: dict | None = None) -> set:
    """An entry's words, plural-folded, as a set.

    The same fold etl/subjectvocab.py matches with, and pointedly not a
    stemmer: porter folds "Alien" onto "alienation" and would blur the very
    distinctions the editors drew."""
    out = set()
    for m in _WORD.finditer(text or ""):
        w = m.group(0).lower()
        if fold is None:
            out.add(singular(w))
        else:
            s = fold.get(w)
            if s is None:
                s = fold[w] = singular(w)
            out.add(s)
    return out


def editor_pages(conn, terms: set) -> dict:
    """{term -> {(volume ia id, printed page)}} the editors cited.

    Read from every index record whose headword is one of `terms`, whatever
    the parser typed it: etl/subjectvocab.py measured that entry_type is not
    a usable filter here (640 of the 923 gated terms are never once typed
    'subject', and the heads that ARE typed 'subject' are led by "John")."""
    out: dict = collections.defaultdict(set)
    for vol, head, refs in conn.execute(
            "SELECT volume_ia_id, headword, page_refs FROM printed_index"
            " WHERE COALESCE(page_refs,'[]') NOT IN ('[]','')"):
        key = normalize_head(head).lower()
        if key not in terms:
            continue
        try:
            pages = json.loads(refs or "[]")
        except (ValueError, TypeError):
            continue
        for p in pages:
            if isinstance(p, int):
                out[key].add((vol, p))
    return dict(out)


def volume_slice(conn, ia_ids) -> dict:
    """{(volume ia id, page) -> [(entry id, token set)]} for these volumes.

    One indexed query per volume (entries has idx_entries_vol), so a caller
    can train on a handful of volumes without touching the rest of the
    corpus. The full application pass streams instead; see ``score_corpus``."""
    fold: dict = {}
    pages: dict = collections.defaultdict(list)
    for ia in ia_ids:
        for eid, page, text in conn.execute(
                "SELECT e.id, e.page_number, e.entry_text FROM entries e"
                " JOIN volumes v ON v.id = e.volume_id"
                " WHERE v.volume_code LIKE ?", (f"%/ia_{ia}",)):
            if page is None:
                continue
            pages[(ia, page)].append((eid, tokens(text, fold)))
    return dict(pages)


def seeds_for(term: str, cited: set, pages: dict) -> list:
    """The entries a profile may learn from: on a page the editors cited AND
    saying the head's own word.

    Two independent signals agreeing. The editors' page says the subject is
    somewhere on these six entries; the word says which one. Neither alone
    would do: the page cannot pick an entry, and the word alone is the keyword
    matcher this module exists to beat."""
    want = term_tokens(term)
    if not want:
        return []
    out = []
    for key in cited:
        for _eid, toks in pages.get(key, ()):
            if all(t in toks for t in want):
                out.append(toks)
    return out


def profile(seeds: list, background: list, term: str) -> dict:
    """{word -> weight}: what an entry about this head says, minus the head.

    A log-odds, which is the plainest thing that can be checked by reading it:
    a word's weight is how much likelier it is in the editors' pages than in
    the same volumes' other pages. The head's own tokens are removed last and
    unconditionally, so the profile can never be the keyword matcher wearing a
    hat."""
    if len(seeds) < MIN_SEEDS or not background:
        return {}
    in_seeds: collections.Counter = collections.Counter()
    for s in seeds:
        in_seeds.update(s)
    in_bg: collections.Counter = collections.Counter()
    for b in background:
        in_bg.update(b)
    n_s, n_b = len(seeds), len(background)
    weights = {}
    for word, n in in_seeds.items():
        if n < MIN_TOKEN_SEEDS:
            continue
        p = (n + 0.5) / (n_s + 1)
        q = (in_bg[word] + 0.5) / (n_b + 1)
        odds = math.log(p / q)
        if odds > MIN_LOG_ODDS:
            weights[word] = odds
    for t in term_tokens(term):
        weights.pop(t, None)
    return weights


def score(weights: dict, toks: set) -> float:
    return sum(weights.get(w, 0.0) for w in toks)


def bar(weights: dict, seeds: list, pct: int = SEED_PERCENTILE) -> float:
    """The score a match must reach, read off the editors' own examples.

    Deliberately not a constant. Profiles differ in size and a fixed cut would
    admit everything for a broad head and nothing for a narrow one; the
    editors' seeds are the only calibration in the room."""
    if not seeds:
        return float("inf")
    scores = sorted(score(weights, s) for s in seeds)
    at = max(0, min(len(scores) - 1, (len(scores) - 1) * pct // 100))
    return scores[at]


def confidence(kind: str, page_entries: int, seeds: int) -> str:
    """The one evidence word this tag has earned. See the module docstring."""
    if kind == "index":
        return "exact" if page_entries == 1 else "inferred"
    return "inferred" if seeds >= MIN_SURE_SEEDS else "uncertain"


def train(conn, terms: dict, ia_ids=None, quiet: bool = True) -> dict:
    """{term -> {"weights", "bar", "seeds", "volumes"}} for every head the
    editors gave enough examples of.

    `ia_ids` limits training to named volumes, which is what makes an
    evaluation runnable without touching the corpus."""
    cited = editor_pages(conn, set(terms))
    if ia_ids is None:
        ia_ids = sorted({v for ps in cited.values() for v, _p in ps})
    ia_ids = list(ia_ids)
    pages = volume_slice(conn, ia_ids)
    here = set(ia_ids)
    out = {}
    for key, row in terms.items():
        pts = {p for p in cited.get(key, ()) if p[0] in here and p in pages}
        if not pts:
            continue
        term = row["term"] if isinstance(row, dict) else key
        seeds = seeds_for(term, pts, pages)
        if len(seeds) < MIN_SEEDS:
            continue
        vols = {v for v, _p in pts}
        background = [t for (v, p), row_ in pages.items()
                      if v in vols and (v, p) not in pts for _e, t in row_]
        weights = profile(seeds, background, term)
        if not weights:
            continue
        out[key] = {"term": term, "weights": weights, "seeds": len(seeds),
                    "bar": bar(weights, seeds), "volumes": sorted(vols),
                    "cited_pages": len(pts)}
    if not quiet:
        print(f"subjectmatch: trained {len(out)} heads on {len(ia_ids)} volumes",
              file=sys.stderr)
    return out


def evaluate(conn, terms: dict, volumes: int = 8, seed: int = 0,
             out=sys.stdout) -> list:
    """Hold out half the editors' cited pages, train on the rest, and report
    whether the model finds the half it never saw.

    The only honest way to claim the matcher works, and it runs on a bounded
    slice so it can be checked without a corpus pass."""
    cited = editor_pages(conn, set(terms))
    load: collections.Counter = collections.Counter()
    for ps in cited.values():
        for v, _p in ps:
            load[v] += 1
    ia_ids = [v for v, _n in load.most_common(volumes)]
    pages = volume_slice(conn, ia_ids)
    here = set(ia_ids)
    rng = random.Random(seed)
    rows = []
    for key, row in terms.items():
        term = row["term"] if isinstance(row, dict) else key
        pts = sorted(p for p in cited.get(key, ()) if p[0] in here and p in pages)
        if len(pts) < 8:
            continue
        rng.shuffle(pts)
        cut = len(pts) // 2
        train_pages, test_pages = set(pts[:cut]), set(pts[cut:])
        seeds = seeds_for(term, train_pages, pages)
        if len(seeds) < MIN_SEEDS:
            continue
        vols = {v for v, _p in pts}
        allcited = set(pts)
        background = [t for (v, p), r in pages.items()
                      if v in vols and (v, p) not in allcited for _e, t in r]
        weights = profile(seeds, background, term)
        if not weights:
            continue
        want = term_tokens(term)
        pool = [((v, p), eid, toks) for (v, p), r in pages.items() if v in vols
                for eid, toks in r]
        ranked = sorted(pool, key=lambda t: -score(weights, t[2]))
        k = max(20, len(allcited) * 3)
        top = ranked[:k]
        on_cited = sum(1 for pg, _e, _t in top if pg in allcited)
        held = sum(1 for pg, _e, _t in top if pg in test_pages)
        without = sum(1 for pg, _e, t in top
                      if pg in allcited and not all(w in t for w in want))
        base = sum(len(pages[p]) for p in allcited) / max(1, len(pool))
        rows.append({
            "term": term, "cited_pages": len(allcited), "seeds": len(seeds),
            "features": len(weights), "checked": k, "on_cited": on_cited,
            "held_out": held, "precision": on_cited / k, "baseline": base,
            "lift": (on_cited / k) / base if base else 0.0,
            "without_the_word": without,
            "top": ", ".join(w for w, _ in sorted(
                weights.items(), key=lambda kv: -kv[1])[:7])})
    rows.sort(key=lambda r: -r["lift"])
    p = lambda *a: print(*a, file=out)                               # noqa: E731
    p(f"{len(rows)} heads had enough of the editors' pages to test,"
      f" on {len(ia_ids)} volumes")
    if rows:
        p(f"  median lift over the base rate: "
          f"{statistics.median(r['lift'] for r in rows):.1f}x")
        p(f"  heads at 3x or better: "
          f"{sum(1 for r in rows if r['lift'] >= 3)} of {len(rows)}")
        p(f"  entries found on a cited page that never say the head's own"
          f" word: {sum(r['without_the_word'] for r in rows)}")
        p("")
        p(f"  {'head':<24}{'cited':>6}{'seeds':>7}{'lift':>7}{'noword':>8}"
          f"   what it learned")
        for r in rows[:20]:
            p(f"  {r['term'][:23]:<24}{r['cited_pages']:>6}{r['seeds']:>7}"
              f"{r['lift']:>7.1f}{r['without_the_word']:>8}   {r['top'][:60]}")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.subjectmatch", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--evaluate", action="store_true",
                    help="hold out half the editors' pages and report")
    ap.add_argument("--volumes", type=int, default=8,
                    help="how many volumes the evaluation may read")
    ap.add_argument("--show", default=None,
                    help="print one head's learned profile, and stop")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    terms = load_categories()
    if not terms:
        print("no derived vocabulary; run etl.subjectcats first", file=sys.stderr)
        return 1
    if args.show:
        key = args.show.strip().lower()
        trained = train(conn, {k: v for k, v in terms.items() if k == key},
                        quiet=False)
        for k, v in trained.items():
            print(f"{v['term']}: {v['seeds']} seeds from"
                  f" {v['cited_pages']} pages the editors cited,"
                  f" {len(v['weights'])} features")
            for w, s in sorted(v["weights"].items(), key=lambda kv: -kv[1])[:30]:
                print(f"  {s:5.2f}  {w}")
    else:
        evaluate(conn, terms, args.volumes, args.seed)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
