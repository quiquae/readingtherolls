"""Proposed subject tagging, offered to a curator as terms rather than tags.

etl/subjectvocab.py finds the editors' vocabulary and measures where it is used
without having been indexed. Applying it would put roughly 1.9 million tags on
340,000 entries, and nobody can review 1.9 million rows. But the tagging is not
1.9 million independent judgements: it is one judgement per TERM, repeated. Once
a curator accepts that "housbote" is a real editorial subject and that an entry
saying the word is about it, the entries follow deterministically.

So the reviewable unit here is the term, and each row carries the evidence for
it: how many volumes' indexes print it, how many use the word without indexing
it, whether the editors' own page references bear it out, and up to three entry
slugs where a cited page and the word agree, which are the rows to read first.

Same provenance contract as data/aalt/person_splits.csv and place_decisions.csv:
every row is attributed, machine rows land status=proposed, and nothing acts on
a proposal. ``approved_terms`` is the only door to acting, and it opens for
'confirmed' alone. Nothing here writes to the corpus.

Two columns say different things and are easy to confuse. `status` is what a
HUMAN decided (proposed until someone rules). `confidence` is how far the
machine's evidence goes, in the project's three-level language: exact,
inferred, uncertain. Every row starts status=proposed, whatever its confidence.

    python3 -m etl.subjecttags data/rolls_ocr_demo.db
    python3 -m etl.subjecttags data/rolls_ocr_demo.db --show housbote
"""
from __future__ import annotations

import argparse
import csv
import os
import random
import sqlite3
import sys

from etl.db import connect as db_connect
from etl.subjectvocab import (MIN_CORPUS_USES, candidate_entries, confidence,
                              entries_using, evidence_grade, vocabulary)

SUBJECT_TERMS_CSV = "data/aalt/subject_terms.csv"
DECIDED_BY = "claude-opus-5"

TERM_FIELDS = ["term", "confidence", "index_volumes", "index_records",
               "corpus_volumes", "corpus_entries", "matcher_entries",
               "gap_volumes", "gap_entries", "cited_pages", "page_lift",
               "lowercase_share", "corpus_uses", "evidence", "example_entries",
               "status", "decided_by", "note"]


def load_subject_terms(path: str = SUBJECT_TERMS_CSV) -> dict:
    """-> {term (lower-cased): row}. Missing file is an empty vocabulary, not
    an error; the file is created by the proposer."""
    out: dict[str, dict] = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            term = (row.get("term") or "").strip().lower()
            if term:
                out[term] = row
    return out


def approved_terms(path: str = SUBJECT_TERMS_CSV) -> set:
    """The terms a human confirmed, and nothing else.

    The single gate between a proposal and anything that acts on it. A proposed
    tag may be shown as a suggestion; only a confirmed one may become a tag."""
    return {t for t, r in load_subject_terms(path).items()
            if (r.get("status") or "").strip() == "confirmed"}


def tagged_entries(conn: sqlite3.Connection, term: str) -> set:
    """The entries a term would tag: those whose text uses it.

    Deliberately the whole corpus and not just the pages the editors cited. The
    editors' page references are the EVIDENCE that the term is theirs and means
    what we think; they are not the extent of it, because a volume whose index
    omits a term still has entries about it. That is the gap this measures."""
    return entries_using(conn, term)


def _note(row: dict) -> str:
    """What a reviewer needs in one line, cheapest doubt first."""
    if row["contested"]:
        return ("our own extraction reads this as a family name; it is here"
                " because the editors' page references bear the subject out")
    if row["matcher_entries"] > 2 * max(row["corpus_entries"], 1):
        return (f"the site's full-text search reaches"
                f" {row['matcher_entries']:,} entries for this word but only"
                f" {row['corpus_entries']:,} say it, so its stemmer is folding"
                " another word in; check before trusting a search count")
    if row["uses"] < 20:
        return (f"the calendar says the word only {row['uses']} times, so the"
                " lower-case test behind it is thin")
    if row["gap_volumes"]:
        return (f"indexed in {row['index_volumes']} volumes but used in"
                f" {row['corpus_volumes']}, so {row['gap_volumes']} volumes"
                f" carry the word with no tag")
    return (f"indexed in {row['index_volumes']} volumes and used in"
            f" {row['corpus_volumes']}, no volume left out")


def _row(r: dict, matcher: int) -> dict:
    """One proposal, evidence and all."""
    return {
        "term": r["term"],
        "confidence": confidence(r),
        "index_volumes": r["index_volumes"],
        "index_records": r["index_records"],
        "corpus_volumes": r["corpus_volumes"],
        "corpus_entries": r["corpus_entries"],
        "matcher_entries": matcher,
        "gap_volumes": r["gap_volumes"],
        "gap_entries": r["gap_entries"],
        "cited_pages": r["cited_pages"],
        "page_lift": f"{r['page_lift']:.1f}" if r["cited_pages"] else "",
        "lowercase_share": f"{r['lowercase_share']:.2f}",
        "corpus_uses": r["uses"],
        "evidence": evidence_grade(r),
        "example_entries": " ".join(r["example_entries"]),
        "status": "proposed", "decided_by": DECIDED_BY,
        "note": _note(dict(r, matcher_entries=matcher)),
    }


def propose(conn: sqlite3.Connection, csv_path: str = SUBJECT_TERMS_CSV,
            quiet: bool = False, min_uses: int = MIN_CORPUS_USES) -> int:
    """Add proposals for terms the file lacks, and refresh the machine's own
    undecided ones. Returns how many terms are new.

    The machine may correct and withdraw its own un-decided proposals, and may
    not touch anybody else's row. That is the whole rule, and the second half
    of it is the one that matters: a row is left exactly as found the moment
    its status is anything but 'proposed' or its decided_by is not this
    machine. Refreshing is not a nicety. The first pass reported corpus_entries
    from the full-text index, which offers 34,030 entries for "Herrings" where
    451 say the word (see etl/subjectvocab.py), and leaving a curator to judge
    on those numbers is worse than having no file. Withdrawing matters for the
    same reason: a term the machine has stopped proposing would otherwise sit
    in the file forever with the numbers that first put it there."""
    conn.row_factory = sqlite3.Row
    terms, evidence, _rejected = vocabulary(conn, min_uses)
    existing = load_subject_terms(csv_path)
    fresh = {}
    for key in sorted(evidence):
        r = evidence[key]
        fresh[key] = _row(r, len(candidate_entries(conn, r["term"])))
    rows, new, refreshed, withdrawn = [], [], 0, 0
    for key, old in existing.items():
        mine = ((old.get("status") or "").strip() == "proposed"
                and (old.get("decided_by") or "").strip() == DECIDED_BY)
        if not mine:
            rows.append(old)                    # somebody else's row, untouched
        elif key in fresh:
            rows.append(fresh[key])
            refreshed += 1
        else:
            withdrawn += 1                      # the machine stopped proposing it
    for key in sorted(fresh):
        if key not in existing:
            new.append(fresh[key])
    if new or refreshed or withdrawn:
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=TERM_FIELDS)
            w.writeheader()
            for row in rows + new:
                w.writerow({k: row.get(k, "") for k in TERM_FIELDS})
    if not quiet:
        print(f"subjecttags: proposed {len(new)} terms, refreshed {refreshed},"
              f" withdrew {withdrawn} it no longer proposes"
              f" ({len(existing)} already in {csv_path})", file=sys.stderr)
    return len(new)


def _in_context(text: str, term: str, width: int = 150) -> str:
    """The words either side of the term, not the opening of the entry.

    Deciding whether a term means what the editors meant is a question about
    the sentence it sits in, and calendar entries are long enough that their
    first line rarely contains it. The shortened forms are tried because the
    index head is "Deodands" and what the entry says is "deodand"."""
    body = (text or "").lower()
    at = -1
    for needle in (term, term.rstrip("s"), term.split()[0],
                   term.split()[0].rstrip("s")):
        at = body.find(needle.lower())
        if at >= 0:
            break
    if at < 0:
        return (text or "")[:width]
    start = max(0, at - width // 3)
    return ("..." if start else "") + text[start:start + width] + "..."


def sample(conn: sqlite3.Connection, csv_path: str = SUBJECT_TERMS_CSV,
           terms: int = 20, per_term: int = 3, seed: int = 0,
           tier: str = "", out=sys.stdout) -> list:
    """A reproducible sample of what the vocabulary would actually tag, printed
    for a human to score.

    The one question the machine cannot answer about itself: does the entry
    that says the word mean what the editors meant by the head. Nothing here
    decides that. It draws the sample (seeded, so a later run reads the same
    rows and a claimed hit rate can be checked), and prints each entry's own
    words around the term.

    Weighted by nothing: terms are drawn uniformly, not by how many entries
    they reach, because a sample weighted by reach would be all 'king' and
    'lands' and would say nothing about the vocabulary as a whole.

    `tier` narrows to one confidence, which is how a curator would actually
    work: read a dozen of the 'exact' rows, decide whether that grade can be
    trusted in bulk, and only then confirm them in bulk."""
    rows = [r for r in load_subject_terms(csv_path).values()
            if int(r.get("corpus_entries") or 0)
            and (not tier or r.get("confidence") == tier)]
    rng = random.Random(seed)
    picked = rng.sample(rows, min(terms, len(rows)))
    drawn = []
    for r in sorted(picked, key=lambda r: r["term"].lower()):
        ids = sorted(tagged_entries(conn, r["term"]))
        if not ids:
            continue
        print(f"\n{r['term']}  [{r['confidence']}]  {len(ids):,} entries,"
              f" indexed in {r['index_volumes']} volumes,"
              f" {r['evidence']}", file=out)
        for eid in rng.sample(ids, min(per_term, len(ids))):
            row = conn.execute(
                "SELECT e.slug, v.volume_code, e.entry_text FROM entries e"
                " JOIN volumes v ON v.id = e.volume_id WHERE e.id = ?",
                (eid,)).fetchone()
            if row:
                drawn.append((r["term"], row[0]))
                print(f"  {row[0]}", file=out)
                print(f"    {_in_context(row[2] or '', r['term'])}", file=out)
    return drawn


def show(conn: sqlite3.Connection, term: str, limit: int = 10,
         out=sys.stdout) -> int:
    """Read the entries a term would tag, before deciding on it."""
    ids = sorted(tagged_entries(conn, term))
    print(f"{term}: {len(ids):,} entries", file=out)
    for eid in ids[:limit]:
        row = conn.execute(
            "SELECT e.slug, v.volume_code, e.page_number, e.entry_text"
            " FROM entries e JOIN volumes v ON v.id = e.volume_id"
            " WHERE e.id = ?", (eid,)).fetchone()
        if row:
            page = f" p.{row[2]}" if row[2] is not None else ""
            print(f"  {row[0]}  {row[1]}{page}", file=out)
            print(f"    {_in_context(row[3] or '', term)}", file=out)
    return len(ids)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.subjecttags", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--csv", default=SUBJECT_TERMS_CSV)
    ap.add_argument("--show", default=None,
                    help="print the entries one term would tag, and stop")
    ap.add_argument("--sample", type=int, default=0,
                    help="draw this many terms at random and print entries"
                         " they would tag, for a human to score")
    ap.add_argument("--seed", type=int, default=0,
                    help="which sample: the same seed draws the same rows")
    ap.add_argument("--tier", default="",
                    choices=["", "exact", "inferred", "uncertain"],
                    help="sample one confidence only")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    if args.show:
        show(conn, args.show)
    elif args.sample:
        sample(conn, args.csv, args.sample, seed=args.seed, tier=args.tier)
    else:
        propose(conn, args.csv, args.quiet)
        approved = approved_terms(args.csv)
        print(f"  {len(approved)} terms confirmed by a human so far;"
              " nothing is applied until then", file=sys.stderr)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
