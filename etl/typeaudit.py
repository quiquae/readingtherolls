"""Act-type audit: what the classifier gets wrong, and why.

A quarter of the corpus is typed `other` ("Unclassified" on the site). Some of
that is a real act the classifier has no formula for, some is a scan the OCR
mangled past recognition, and some is a fragment of a neighbouring entry. Those
three want three different repairs, and only the first one lives in
etl/itemtypes.py, so the audit's first job is to tell them apart and count them.

It only ever REPORTS, and it opens the corpus read-only. Nothing here writes.

    python3 -m etl.typeaudit data/rolls.db              # what is in `other`
    python3 -m etl.typeaudit data/rolls.db --diff       # stored vs current code
    python3 -m etl.typeaudit data/rolls.db --type order # audit a named type

--diff re-runs the LIVE classifier over every entry and compares it with the
type stored in the DB. Run it before and after a rule change and the effect of
that change is the whole report: no rebuild, no mutation, nothing to undo.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict

from etl import itemtypes
from etl.db import connect as db_connect
from etl.enrich import segment_entry

# How an `other` entry is diagnosed. First matching probe wins, so the order is
# the order of certainty: a leading scan artefact is visible evidence of OCR
# damage, a lowercase opening is visible evidence of a cut in the wrong place,
# and an act noun in the calendar's own formula shape is visible evidence of a
# real act. Anything left is prose that names no act at all.
_PROBES: tuple[tuple[str, str, str], ...] = (
    ("ocr",
     "opens with scan furniture: printed rules, brackets, stray marks",
     r"[\s_\[\]|'`~-]"),
    ("ocr",
     "the opening word is a known formula the scan mangled",
     r"[A-Za-z]{1,4}sp[a-z]{2,6}[mn]us\b|[A-Za-z]{0,3}(?:embrane|EMBRA)\b"),
    ("fragment",
     "opens mid-sentence, in lower case",
     r"[a-z]"),
    ("fragment",
     "a bare list row: a name and a county, no act",
     r"[A-Z][^;]{2,60};\s*[A-Z][a-z]+[^.]{0,40}\.?\s*$"),
    ("act",
     "an act noun at the head of the entry",
     r"[A-Z][a-z]{3,15}\s+(?:to|of|for|that|in favour of)\b"),
    ("act",
     "an act noun after the addressee",
     r"(?:To\s+)?[A-Z][^.]{2,140}\.\s+[A-Z][a-z]{3,15}\s+(?:to|of|for|that)\b"),
    ("act",
     "a recurring calendar formula that names no act noun",
     r"[^.]{0,160}\backnowledges?\b[^.]{0,160}\bowes?\b"
     r"|[A-Z][^.]{0,140}\b(?:came before the king|sought to replevy"
     r"|is sent to the (?:abbot|prior|abbess|master|dean)|has letters)\b"),
    ("elliptical",
     "elliptical: inherits from an antecedent that is itself unclassified",
     itemtypes.INHERIT_RE.pattern[1:]),
    ("fragment",
     "a run-on list of names and quantities, not a whole act",
     r"[A-Z][^.]{2,90},\s*\d{1,3}\b"),
    ("fragment",
     "a bare name or heading, too short to hold an act",
     r".{0,45}$"),
    ("prose",
     "an addressee, but no act word anywhere after it",
     r"To\s+[A-Z]"),
    ("prose",
     "a recital: the entry opens with the story, not the act",
     r"(?:Whereas|Although|Forasmuch)\b"),
)
# every probe is anchored: a diagnosis is about how the entry OPENS, which is
# the only thing the classifier reads
PROBES = tuple((bucket, why, re.compile(rx)) for bucket, why, rx in _PROBES)
# What a bucket means. They describe the SHAPE of the opening, so they read the
# same for any act type; only under `other` does "act" also mean a missing rule.
BUCKET_NOTE = {
    "act": "opens with a calendar act formula",
    "ocr": "the scan is damaged where the formula should be",
    "fragment": "not a whole act: the text was cut in the wrong place",
    "elliptical": "an act, but only its antecedent can say which",
    "prose": "readable, but names no act in any calendar formula",
}
# Words that carry a period without ending a sentence, so the head word after
# them is a county or a saint's name and not the act ("co. Kent. Order to…").
# Single letters cover the initials the registers abbreviate names to.
_NOT_SENTENCE_END = re.compile(r"\b(?:co|St|Sts|Ste|no|viz|cf|ib|Wt|[A-Za-z])\.$")


def _flat(text: str) -> str:
    return " ".join((text or "").split())


def diagnose(text: str) -> tuple[str, str]:
    """(bucket, why) for one unclassified entry."""
    h = _flat(text)
    for bucket, why, rx in PROBES:
        if rx.match(h):
            return bucket, why
    return "prose", BUCKET_NOTE["prose"]


def head_word(text: str) -> str:
    """The word that SHOULD have carried the act type: the first word, or the
    first word of the sentence after the addressee when the entry opens with
    one. This is the shape the classifier reads, so clustering on it groups
    entries by the rule they are missing."""
    h = _flat(text)
    if h.startswith("To "):           # only an explicit address defers the act
        for m in re.finditer(r"\.\s+([A-Z][a-z]{2,})", h[:220]):
            if m.start() > 3 and not _NOT_SENTENCE_END.search(h[:m.start() + 1]):
                return m.group(1)
    w = h.split()
    return w[0] if w else "<empty>"


def walk(conn):
    """Yield (entry_text, stored_type, current_type) for the whole corpus.

    Repeats etl.enrich's walk exactly (segment, classify, carry the previous
    entry's type across the page so a "The like…" inherits), so a difference
    between the two types is a difference in the RULES and nothing else. The
    one walk behind both the delta table and the "what is left" breakdown.
    """
    prev_type = prev_file = None
    for r in conn.execute("SELECT entry_text, source_file, primary_type"
                          " FROM entries ORDER BY id"):
        prev = prev_type if r["source_file"] == prev_file else None
        primary = None
        for i, (_cs, _ce, item) in enumerate(
                segment_entry(r["entry_text"] or "")):
            code, _src = itemtypes.classify(item, prev)
            prev = code
            if i == 0:
                primary = code
        if primary is None:
            continue
        prev_type, prev_file = primary, r["source_file"]
        yield r["entry_text"], r["primary_type"], primary


def audit_other(conn, type_code: str = "other", top: int = 25,
                current: bool = False) -> dict:
    """Cluster one act type by opening words and diagnose each cluster.

    `current` takes the type from the LIVE classifier instead of the DB, which
    is how you see what a rule change has left behind before rebuilding.
    """
    buckets: Counter = Counter()
    by_head: Counter = Counter()
    head_bucket: defaultdict = defaultdict(Counter)
    examples: dict = {}
    reasons: Counter = Counter()
    total = 0
    if current:
        texts = (t for t, _was, now in walk(conn) if now == type_code)
    else:
        texts = (r["entry_text"] for r in conn.execute(
            "SELECT entry_text FROM entries WHERE primary_type = ?",
            (type_code,)))
    for text in texts:
        total += 1
        bucket, why = diagnose(text)
        buckets[bucket] += 1
        reasons[(bucket, why)] += 1
        hw = head_word(text)
        by_head[hw] += 1
        head_bucket[hw][bucket] += 1
        examples.setdefault(hw, _flat(text)[:170])
    return {
        "type": type_code, "total": total,
        "buckets": dict(buckets.most_common()),
        "reasons": [{"bucket": b, "why": w, "n": n}
                    for (b, w), n in reasons.most_common()],
        "heads": [{"head": h, "n": n,
                   "bucket": head_bucket[h].most_common(1)[0][0],
                   "example": examples[h]}
                  for h, n in by_head.most_common(top)],
    }


def reclassify(conn) -> dict:
    """Type histogram as stored against the one the current rules produce."""
    stored: Counter = Counter()
    fresh: Counter = Counter()
    moves: Counter = Counter()
    examples: dict = {}
    for text, was, now in walk(conn):
        stored[was] += 1
        fresh[now] += 1
        if was != now:
            moves[(was, now)] += 1
            examples.setdefault((was, now), _flat(text)[:150])
    return {
        "stored": dict(stored), "current": dict(fresh),
        "moved": sum(moves.values()),
        "moves": [{"from": a, "to": b, "n": n, "example": examples[(a, b)]}
                  for (a, b), n in moves.most_common()],
    }


def _print_audit(rep: dict) -> None:
    total = rep["total"] or 1
    print(f"{rep['type']}: {rep['total']:,} entries")
    if rep["type"] == "other":
        print("  (unclassified, so an `act` here is a rule the classifier"
              " is missing)")
    for bucket, n in rep["buckets"].items():
        print(f"  {n:7,} {100 * n / total:5.1f}%  {bucket:9s}"
              f" {BUCKET_NOTE[bucket]}")
    print("\n  why:")
    for r in rep["reasons"]:
        print(f"  {r['n']:7,}  [{r['bucket']}] {r['why']}")
    print("\n  biggest recurring shapes (the word that should have typed it):")
    for h in rep["heads"]:
        print(f"  {h['n']:7,}  {h['head'][:22]:24s} [{h['bucket']}]")
        print(f"           {h['example'][:110]}")


def _print_diff(rep: dict) -> None:
    codes = sorted(set(rep["stored"]) | set(rep["current"]),
                   key=lambda c: -rep["current"].get(c, 0))
    print(f"{'type':18s} {'stored':>9s} {'current':>9s} {'delta':>9s}")
    for c in codes:
        was, now = rep["stored"].get(c, 0), rep["current"].get(c, 0)
        flag = "" if was == now else "  <-"
        print(f"{str(c):18s} {was:9,} {now:9,} {now - was:+9,}{flag}")
    print(f"\n{rep['moved']:,} entries change type. Biggest movements:")
    for m in rep["moves"][:20]:
        print(f"  {m['n']:7,}  {m['from']} -> {m['to']}")
        print(f"           {m['example'][:110]}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.typeaudit", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--type", default="other",
                    help="act type to break down (default: other)")
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--diff", action="store_true",
                    help="re-classify with the current rules and show the delta")
    ap.add_argument("--current", action="store_true",
                    help="break down what the CURRENT rules leave in the type")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    rep = reclassify(conn) if args.diff else \
        audit_other(conn, args.type, args.top, args.current)
    conn.close()
    if args.json:
        print(json.dumps(rep, indent=2))
    elif args.diff:
        _print_diff(rep)
    else:
        _print_audit(rep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
