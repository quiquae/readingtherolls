"""Which Latin words open a compound surname, derived from the rolls.

"de Mortuo Mari" is Mortimer and "de Monte Acuto" is Montagu. When a scan or a
clerk drops one end, the person record is built from the fragment that
survived, and the site files the most-recorded man of his generation under
"Mortuo", which is not a name: the Latin is "of the Dead Sea", and "of the
dead" alone says nothing.

Knowing which words behave this way used to be a list somebody typed. The
corpus can be asked instead, and the question is not "is this word Latin" but
"can it stand on its own". That is a PROPORTION, not a count: what share of
this word's appearances are followed by a noun?

Asked that way the rolls give three answers, not two, and the middle one is
the reason a simple list was never going to work.

  sancto   12,569 with a noun,   167 alone   98.7%  cannot stand alone
  mortuo    6,055 with a noun,   149 alone   97.6%  cannot stand alone
  burgo        24 with a noun, 3,552 alone    0.7%  a complete name, de Burgh
  turri         0 with a noun,   909 alone    0.0%  a complete name
  valle       221 with a noun,   202 alone   52.2%  BOTH, and truly so

"de Valle" is a surname and "de Valle Torta" is a compound; both are correct,
and no vocabulary can separate them because the word itself is not the
question. So this reports which of the three a word is, and lets each caller
decide what it may safely do. Restoring a dropped tail is only safe for the
first group. Treating a word as Latin at all is true of the first two.

Within the first group the head is never a key on its own, which is what keeps
"de Sancto Johanne" and "de Sancto Amando" apart: they share a head and are
different families, so only the whole compound identifies either.

    python3 -m etl.latinheads --db data/rolls.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sqlite3
import sys

from etl.db import connect as db_connect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "latin_heads.csv")
COLS = ["head", "kind", "share_compound", "with_noun", "alone",
        "distinct_tails", "examples", "status", "decided_by", "note"]
# Above this share of its appearances carrying a noun, a word cannot stand
# alone and a bare occurrence of it is a truncation. The four clear heads sit
# at 97.5% and above; nothing legitimate falls between them and the middle.
ALWAYS_COMPOUND = 0.90
# Below this it is a name in its own right, and calling it a head invites the
# restorer to rewrite people who are correctly named. `burgo` sits at 0.7%
# with 3,552 attestations standing alone: that is de Burgh.
NEVER_COMPOUND = 0.10
# Under this many attestations the proportion is noise either way, and saying
# so beats sorting on four observations.
MIN_ATTESTATIONS = 20
# The compound has to be written as one: a particle, then two capitalised
# words. Anything looser catches a surname followed by a place or a title.
COMPOUND_RE = re.compile(r"\b(?:de|del|di|du)\s+([A-Z][a-z]+)\s+([A-Z][a-z]+)\b")
# The same particle with nothing after the word: the word standing on its own.
ALONE_RE = re.compile(r"\b(?:de|del|di|du)\s+([A-Z][a-z]+)\s*$")


def observed(conn):
    """How each word behaves: attested with a noun after it, and alone.

    Read from the attested spellings rather than from display names, because
    the display name is the thing this derivation exists to correct."""
    with_noun: collections.Counter = collections.Counter()
    alone: collections.Counter = collections.Counter()
    tails: dict = collections.defaultdict(set)
    for name, freq in conn.execute(
            "SELECT variant_name, frequency FROM person_variants"):
        text, n = (name or "").strip(), freq or 1
        m = COMPOUND_RE.search(text)
        if m:
            with_noun[m.group(1).lower()] += n
            tails[m.group(1).lower()].add(m.group(2).lower())
            continue
        a = ALONE_RE.search(text)
        if a:
            alone[a.group(1).lower()] += n
    return with_noun, alone, tails


def classify(share: float, total: int) -> str:
    """Which of the three a word is, or that the rolls do not say."""
    if total < MIN_ATTESTATIONS:
        return "too-rare-to-say"
    if share >= ALWAYS_COMPOUND:
        return "compound-head"
    if share <= NEVER_COMPOUND:
        return "standalone-name"
    return "both"


def derive(conn) -> list:
    """Every word the rolls write after a particle, with what it does."""
    with_noun, alone, tails = observed(conn)
    out = []
    # Only words the rolls ever compound. Every surname in the corpus stands
    # alone at some point, so the union of both counters is 51,085 words and
    # almost all of them are ordinary English names that were never the
    # question. A word earns a verdict by having been seen compounded at
    # least once; what the verdict SAYS is then decided by the proportion.
    for word in sorted(with_noun):
        t, a = with_noun[word], alone[word]
        total = t + a
        share = t / total if total else 0.0
        kind = classify(share, total)
        if kind == "too-rare-to-say" and total < MIN_ATTESTATIONS:
            # keep it, with its verdict: silence is a finding, and a later
            # volume may settle it
            pass
        out.append({
            "head": word, "kind": kind, "share_compound": round(share, 3),
            "with_noun": t, "alone": a, "distinct_tails": len(tails[word]),
            "examples": " ".join(sorted(tails[word])[:6]),
            "status": "proposed", "decided_by": "etl.latinheads", "note": ""})
    out.sort(key=lambda r: (r["kind"], -r["with_noun"] - r["alone"]))
    return out


def load(path: str = OUT, kinds=("compound-head",)) -> set:
    """The words a previous derivation put in these classes.

    Ask for what you are entitled to. `compound-head` alone is what makes it
    safe to restore a dropped tail. Adding `standalone-name` gives every word
    the rolls write in Latin after a particle, which is the right set for
    deciding whether a spelling is a Latin form at all: `de Burgo` is Latin
    AND a whole name, and those are different questions.

    Returns an empty set when the file is missing, and the caller must cope:
    that makes the compound restorer do nothing, which is the safe failure.
    Guessing a vocabulary is what this replaced."""
    if not os.path.exists(path):
        return set()
    with open(path, newline="", encoding="utf-8") as f:
        return {r["head"].strip().lower() for r in csv.DictReader(f)
                if r.get("head") and r.get("status") != "rejected"
                and r.get("kind") in kinds}


def whole_names(conn, heads=None) -> dict:
    """Every person and family the corpus files under half a Latin compound.

    The computation web.people.whole_names has always made, moved here
    unchanged (2026-11-07) so that etl.precompute can write its answer at
    build time and etl.verify can ask whether the written answer is still
    the corpus's: etl must not depend on web. Its reasoning is in
    web.people.whole_names's docstring, beside the cache that serves it.

    `heads` is the list of words that open a compound, which is
    etl.nameparts.LATIN_SURNAME_HEADS unless a caller says otherwise. It is
    read from data/aalt/latin_heads.csv, not from the corpus, so it is an
    input of this answer in its own right: a table written from other heads
    is not this answer (etl.precompute.read_whole_names).

    `conn` must hand back sqlite3.Row rows, as etl.db.connect does.

    Returns {"people": {person_id: name}, "families": {key: label},
    "names": {shown: better}}.
    """
    from etl.phonetic import skeleton
    if heads is None:
        from etl.nameparts import LATIN_SURNAME_HEADS as heads
    heads = frozenset(heads)
    people: dict[int, str] = {}
    families: dict[str, str] = {}
    want: dict = {}
    try:
        ordered = sorted(heads)
        ph = ",".join("?" for _ in ordered)
        # Every way a Latin compound reaches the page: the bare head the parser
        # kept as a surname, the bare head a family label put in a display name
        # ("Geoffrey Mouryate" was shown as "Geoffrey Mortuo", his phonetic key
        # having landed him in a family the index had named in Latin), and the
        # whole compound, which is what etl.people's restorer leaves behind and
        # what the owner has asked about three times.
        likes = " OR ".join("LOWER(display_name) LIKE ? OR"
                            " LOWER(display_name) LIKE ?" for _ in ordered)
        args = list(ordered)
        for h in ordered:
            args += [f"% {h}", f"% {h} %"]
        rows = conn.execute(
            f"SELECT id, canonical_name, display_name, surname, surname_key"
            f" FROM persons WHERE LOWER(surname) IN ({ph}) OR {likes}",
            args).fetchall()
        want = {r["id"]: r for r in rows}
        variants: dict[int, list] = {}
        if want:
            ids = ",".join(str(int(i)) for i in want)
            for v in conn.execute(
                    f"SELECT person_id, variant_name, frequency"
                    f" FROM person_variants WHERE person_id IN ({ids})"
                    f" ORDER BY frequency DESC"):
                variants.setdefault(v["person_id"], []).append(v["variant_name"])
        votes: dict[str, dict[str, int]] = {}
        restored: set[int] = set()
        for pid, r in want.items():
            shown = r["display_name"] or r["canonical_name"] or ""
            enrolled = r["canonical_name"] or ""
            toks_shown = shown.split()
            head = toks_shown[-1] if toks_shown else ""
            if len(toks_shown) >= 2 \
                    and toks_shown[-2].lower() in heads:
                # already the WHOLE compound, "Roger de Mortuo Mari", which is
                # what etl.people's restorer leaves behind and what the owner
                # has asked about three times. The compound keys where the
                # vernacular keys, so the family's own name is available and
                # the two words are not the last word on it.
                whole = " ".join(toks_shown[-2:])
                head = whole
                people[pid] = shown
                restored.add(pid)
                votes.setdefault(r["surname_key"] or "", {})[skeleton(whole)] = \
                    votes.get(r["surname_key"] or "", {}).get(
                        skeleton(whole), 0) + 1
                continue
            if head.lower() not in heads:
                continue        # what the page prints is already a whole name
            whole = ""
            for vn in variants.get(pid, []):
                toks = (vn or "").split()
                for i, t in enumerate(toks[:-1]):
                    if t.lower() == head.lower() and toks[i + 1][:1].isupper():
                        whole = f"{t} {toks[i + 1]}"
                        break
                if whole:
                    break
            if not whole:
                # his own spellings never write the compound, so the head came
                # from a family he has no part in: show him as enrolled, unless
                # that is a bare head too and there is nothing better to say
                if enrolled and enrolled.split()[-1].lower() \
                        not in heads:
                    people[pid] = enrolled
                continue
            people[pid] = shown[: len(shown) - len(head)] + whole
            restored.add(pid)
            fam = skeleton(whole)
            src_key = r["surname_key"] or ""
            votes.setdefault(src_key, {})[fam] = \
                votes.get(src_key, {}).get(fam, 0) + 1
        # the family each half-named key really belongs to, and its own name
        wanted_keys = {f for v in votes.values() for f in v}
        labels: dict[str, str] = {}
        if wanted_keys:
            ph = ",".join("?" for _ in wanted_keys)
            try:
                for r in conn.execute(
                        f"SELECT surname_key, label FROM family_labels"
                        f" WHERE surname_key IN ({ph})", sorted(wanted_keys)):
                    labels[r["surname_key"]] = r["label"]
            except sqlite3.OperationalError:
                pass                     # corpus built before family_labels
        for src, counts in votes.items():
            best = max(counts, key=lambda f: (counts[f], f))
            if labels.get(best) and skeleton(labels[best]) == best:
                families[src] = labels[best]
        # and the men whose own spellings put them in that family take its
        # name. Only those: a man who never wrote the compound keeps the name
        # the rolls enrolled him under, whatever his phonetic key says.
        for pid in restored:
            r = want[pid]
            fam_label = families.get(r["surname_key"] or "")
            if not fam_label:
                continue
            shown = people.get(pid) or r["display_name"] or r["canonical_name"] or ""
            toks_shown = shown.split()
            tail = ""
            if len(toks_shown) >= 2 \
                    and toks_shown[-2].lower() in heads:
                tail = " ".join(toks_shown[-2:])
            elif toks_shown and toks_shown[-1].lower() in heads:
                tail = toks_shown[-1]
            if tail and tail != fam_label:
                people[pid] = shown[: len(shown) - len(tail)] + fam_label
    except sqlite3.OperationalError:
        pass                             # a corpus without person_variants
    # Keyed by the string the page would have printed, so any list that shows
    # a name without carrying its id can be put right by the same map. Two
    # different men shown identically and restored differently are dropped:
    # a substitution has to be unambiguous to be safe.
    by_name: dict[str, str | None] = {}
    for pid, better in people.items():
        r = want.get(pid)
        shown = (r["display_name"] or r["canonical_name"]) if r else None
        if not shown or shown == better:
            continue
        by_name[shown] = None if shown in by_name and by_name[shown] != better \
            else better
    out = {"people": people, "families": families,
           "names": {k: v for k, v in by_name.items() if v}}
    return out


def write(rows: list, path: str = OUT) -> int:
    """Keep a curator's verdict: a human who marked a row `rejected` or
    `confirmed` has said something the next derivation must not overwrite."""
    from etl.io import upsert_decision_csv
    return upsert_decision_csv(path, COLS, rows, "head")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.latinheads", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)

    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    rows = derive(conn)
    conn.close()
    n = write(rows, args.out)
    if not args.quiet:
        for kind in ("compound-head", "standalone-name", "both"):
            named = [r for r in rows if r["kind"] == kind]
            print(f"  {kind}: {len(named)}  "
                  + ", ".join(r["head"] for r in named[:8]), file=sys.stderr)
    print(f"{len(rows)} words classified -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
