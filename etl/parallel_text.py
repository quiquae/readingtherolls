"""The parallel-text authority: the same day's business exists twice.

For overlapping reigns the corpus holds BOTH versions of a calendar — the
REF transcription (human-quality text, ``entries.source='ref'``) and
our public-domain OCR (``source='ia'``). Aligning the two versions of one
date yields equivalence pairs attested by parallel text itself: the OCR's
"Neweastle-on-Tyne" stands where REF prints "Newcastle upon Tyne", so the
pair is evidence, not judgment. No lists, no curation; coverage grows with
every volume OCR'd.

The engine is name-class agnostic: ``aligned_pairs`` takes any extractor
returning {entry_date: names} per source — ``place_names`` today; a person
extractor plugs in the same way. Consumers that MUTATE data live with their
data's owner (``etl.geofill.merge_from_parallel`` for locations); this module
only derives.

From the pairs, ``confusions`` distils the OCR's habitual character errors
(w↔c in Neweastle) as a counted table — learned from evidence, applied
nowhere until a consumer chooses to. Deterministic throughout; no text is
ever generated.
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from etl.phonetic import skeleton
from etl.textnorm import fold_name


def edit_distance(a: str, b: str, cap: int = 2) -> int:
    """Levenshtein with a cap: returns cap+1 as soon as the distance must
    exceed cap, so corpus-scale comparisons stay cheap."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        best = i
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1,
                           prev[j - 1] + (ca != cb)))
            best = min(best, cur[-1])
        if best > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def place_names(conn: sqlite3.Connection, source: str) -> dict[str, set]:
    """entry_date -> the dating-place names that source records for the date."""
    out: dict[str, set] = defaultdict(set)
    for date, name in conn.execute(
            "SELECT e.entry_date, l.canonical_name FROM entries e"
            " JOIN locations l ON l.id = e.location_id"
            " WHERE e.source = ? AND e.entry_date IS NOT NULL", (source,)):
        out[date].add(name)
    return out


def aligned_pairs(conn: sqlite3.Connection, extract=place_names,
                  min_len: int = 5, max_dist: int = 2,
                  a_source: str = "ia", b_source: str = "ref") -> Counter:
    """Cross-source name pairs from shared dates -> Counter[(a_name, b_name)].

    For each date both sources cover: an ``a`` (OCR) name with no fold-equal
    counterpart in ``b`` (REF) pairs with a ``b`` name that shares a phonetic
    skeleton or sits within ``max_dist`` edits — but only when exactly ONE
    such candidate exists on that date (an ambiguous date teaches nothing).
    The count is the number of DATES attesting the pair."""
    a_by_date = extract(conn, a_source)
    b_by_date = extract(conn, b_source)
    pairs: Counter = Counter()
    for date, a_names in a_by_date.items():
        b_names = b_by_date.get(date)
        if not b_names:
            continue
        b_folds = {fold_name(b) for b in b_names}
        for a in a_names:
            fa = fold_name(a)
            if len(fa) < min_len or fa in b_folds:
                continue
            cands = [b for b in b_names
                     if fold_name(b) != fa
                     and (skeleton(fa) == skeleton(fold_name(b))
                          or edit_distance(fa, fold_name(b), max_dist) <= max_dist)]
            if len(cands) == 1:
                pairs[(a, cands[0])] += 1
    return pairs


def dominant_targets(pairs: Counter, min_count: int = 3,
                     min_share: float = 0.9) -> dict[str, tuple[str, int]]:
    """a_name -> (b_name, dates) where one target dominates: attested on at
    least ``min_count`` dates and holding ``min_share`` of a_name's votes."""
    by_a: dict[str, Counter] = defaultdict(Counter)
    for (a, b), n in pairs.items():
        by_a[a][b] += n
    out = {}
    for a, c in by_a.items():
        (b, n), total = c.most_common(1)[0], sum(c.values())
        if n >= min_count and n / total >= min_share:
            out[a] = (b, n)
    return out


def confusions(pairs: Counter) -> Counter:
    """The OCR's habitual character mistakes, learned from the aligned pairs:
    Counter[(wrong_fragment, right_fragment)] over fold-level diffs, weighted
    by the dates attesting each pair. A data artifact for review and for any
    later consumer (spelling-repair proposals, OCR post-correction) — nothing
    applies it here."""
    out: Counter = Counter()
    for (a, b), n in pairs.items():
        fa, fb = fold_name(a), fold_name(b)
        sm = SequenceMatcher(None, fa, fb, autojunk=False)
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op in ("replace", "delete", "insert"):
                out[(fa[i1:i2], fb[j1:j2])] += n
    return out


# ---------------------------------------------------------------------------
# OCR smoothing grounded in the clean text (task list #5). Deterministic and
# conservative: only repairs the parallel text can justify.
# ---------------------------------------------------------------------------

import re as _re

_POSS_SPLIT_RE = _re.compile(r"\b([A-Za-z]{2,}) s\b(?!\.)")
_POSS_ATTESTED_RE = _re.compile(r"\b([A-Za-z]{2,})'s\b")


def possessors(conn: sqlite3.Connection, min_count: int = 20) -> frozenset:
    """Words the CLEAN text (REF, source='ref') frequently prints with "'s" —
    the corpus's own possessor lexicon (king's 28,948; Mary's, earl's,
    bishop's …). Derived from evidence, never declared."""
    c: Counter = Counter()
    for (t,) in conn.execute(
            "SELECT entry_text FROM entries WHERE source = 'ref'"):
        for w in _POSS_ATTESTED_RE.findall(t or ""):
            c[w.lower()] += 1
    return frozenset(w for w, n in c.items() if n >= min_count)


def smooth_possessives(text: str, poss: frozenset) -> str:
    """Repair the OCR's split possessive — "king s clerk" -> "king's clerk" —
    ONLY for words the clean text attests as possessors. Everything else the
    same pattern catches ("attorne s", "s pecified" — word splits, not
    possessives) is left alone: a repair the parallel text cannot ground
    would be fabrication. The replacement swaps a space for an apostrophe,
    so text LENGTH never changes and entry_items offsets stay valid."""
    def _sub(m):
        w = m.group(1)
        return f"{w}'s" if w.lower() in poss else m.group(0)
    return _POSS_SPLIT_RE.sub(_sub, text)


