"""Are these two surnames one family? Where the family page's rules
live now, not the only place that asks the question.

WHY THIS MODULE EXISTS. The question was answered in four files and
eight places with five different numeric thresholds, and nothing graded
the evidence: a four-letter shared prefix merged exactly as hard as a
cross-reference the printed index repeats fourteen times. Gathering
web/routes/family.py's rules here does not make any of them righter.
It makes them visible beside each other, which is the precondition for
ever reordering them on measurement rather than on somebody's reading
of a dozen examples.

NOT GATHERED HERE. etl/surnamepairs.py keeps its own bar for a
different question, `_NEAR_SPELLING_BAR = 0.88`, the score the family
page requires before it folds two spellings together with no click at
all; web/analytics.py:342 keeps a third, `pre >= 3 or ratio >= 0.82`.
Neither routes through this module, and phase 1 does not move them.

PHASE 1 CHANGES NO VERDICT. The order below reproduces exactly what
web/routes/family.py did before this module existed, including the
asymmetry that an index candidate is judged on three tests while a
near-spelling candidate is judged on its score alone. See
docs/superpowers/specs/2026-09-26-surname-combining-design.md, and in
particular the section headed WITHDRAWN, for why the obvious tidying up
is not being done yet: three attempts to measure which of these rules
is the good one all failed on their negative control.

No import of `web/`: the office test arrives as a callable.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass

from etl.textnorm import fold_name

#: an index cross-reference repeated in this many volumes merges
INDEX_VOLUMES = 3
#: two spellings this similar are one name
SAME_SPELLING = 0.82
#: this many shared leading letters merge. THE WEAK ONE: 1,247 of the
#: corpus's 6,380 merges rest on this alone and a read of twelve of them
#: ran about one right in two (Scalariis/Scales yes, Templecomb/Templo
#: no). Kept until phase 2 produces ground truth to set it by.
SHARED_LETTERS = 4
#: a candidate found by spelling alone needs this much to merge.
#: etl/surnamepairs.py keeps its own copy of this bar for a different
#: question, `_NEAR_SPELLING_BAR`; moving one does not move the other.
NEAR_SPELLING = 0.88

#: every value `Verdict.source` can take, so a caller can exhaust them
SOURCES = ("ledger", "title", "index", "spelling", "prefix", "index-weak",
           "none")


@dataclass(frozen=True)
class Verdict:
    """What to do about a candidate, and why.

    `short` is for the page, a few words at most. `reason` is one line
    for a tooltip. `source` names the rule that decided, for tests and
    for telling later which rule carried which decision.
    """
    action: str          # "refuse" | "merge" | "offer"
    short: str
    reason: str
    source: str


def shared_prefix(a: str, b: str) -> int:
    """How many leading characters two ALREADY FOLDED names share."""
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def verdict(base_label: str, cand: dict, *, two_names=None,
            title=None) -> Verdict:
    """The verdict on combining `cand` into the family called `base_label`.

    `cand` is a candidate from `web.analytics.similar_families`: it
    carries `label` (the commonest surname in the other bucket),
    `index_name` (the name the printed index actually used, which is not
    the same thing: for the key `markh` the commonest surname is Marche
    and the index named March), `via`, `n_seen` and `score`.

    `two_names(a, b)` returns a refusal sentence, or None.
    `title(name)` returns the name of an office that explains the link,
    or None.
    """
    label = cand.get("label") or ""
    named = cand.get("index_name") or label

    if two_names is not None:
        why = two_names(base_label, label)
        if why is not None:
            # why == "" is possible: surnamepairs.why() returns it when
            # a pair's evidence column is empty even though the ledger
            # still relates them. Refuse because the ledger answered,
            # not because the answer happens to be non-empty text.
            return Verdict("refuse", "filed apart",
                           why or "the ledger keeps these apart", "ledger")

    if title is not None:
        office = title(named)
        if office:
            return Verdict(
                "refuse", "a title",
                f"Linked by the {office}, a title this family held, not a"
                " spelling of its name", "title")

    nb, nc = fold_name(base_label), fold_name(label)
    if cand.get("via") == "index":
        n = cand.get("n_seen") or 1
        if n >= INDEX_VOLUMES:
            return Verdict("merge", f"index x{n}",
                           "the printed index cross-references these in"
                           f" {n} volumes", "index")
        if _ratio(nb, nc) >= SAME_SPELLING:
            return Verdict("merge", "one spelling",
                           "one name, spelt two ways", "spelling")
        if shared_prefix(nb, nc) >= SHARED_LETTERS:
            return Verdict("merge", "same first letters",
                           "the same first four letters", "prefix")
        return Verdict("offer", "index x1",
                       "the printed index cross-references these once,"
                       " which is not enough to combine them", "index-weak")

    if (cand.get("score") or 0) >= NEAR_SPELLING:
        return Verdict("merge", "one spelling",
                       "one name, spelt two ways", "spelling")
    return Verdict("offer", "a near spelling",
                   "the spelling is close, and nothing else links them",
                   "none")
