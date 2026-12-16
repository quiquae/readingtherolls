"""Does anything independent vouch for this spelling? The guard against
"correcting" a word that was already right.

WHY THIS EXISTS

Every OCR-repair pass in this project has, at least once, proposed replacing a
correct word with a commoner one that looks like it: `wessex -> essex`,
`orford -> oxford`, `Season -> Reason`, `Hermits -> Permit`. The mechanism is
always the same and it is not a bug in the arithmetic. A repair pass asks "what
common word is this rare string one letter away from", and for any short string
the answer is always yes, because English is dense. Frequency is evidence about
SCANNING, and the pass reads it as evidence about MEANING.

`Season` is a word. `Wessex` is a kingdom. No frequency ratio makes them
misreadings, and a pass that cannot say so will keep destroying correct text
while its output looks cleaner every run.

THE TEST, AND WHY IT IS FOUR TESTS

A proposal is refused if ANY independent authority vouches for the spelling we
already have. Independent is the load-bearing word: an authority derived from
the same scanned text cannot clear it, which is why `persons` and
`location_variants` are NOT used here -- both are full of the OCR damage this
guard exists to detect, so they would vouch for the errors.

    dictionary  the token is an English word (/usr/share/dict/words, 235,976
                entries, which knows `scutage`, `murage` and `advowson` and
                does not know `seutage`). Refuses Season, Hermits, Victuals,
                Treasure, Santee.
    gazetteer   the token is a place this project GEOCODED -- resolved against
                an external service, so not our own reading of the page.
                Refuses Orford, Essex, Ireland.
    forename    the token is in the curated given-name list, which is a hand
                list and not a corpus count. Refuses Richard, Isabel, Edmund.
    shape       the difference is not a glyph substitution. OCR confuses one
                letter for another; it does not invent or swallow a whole
                letter at the start of a word. `Essex -> Wessex` would need a
                hallucinated W, so the pair is refused however wide the
                frequency gap. Every genuine case measured here is
                equal-length: Ireland/Treland, Richard/Bichard, Isabel/Tsabel,
                Scutage/Seutage, Chancellor/Chanceller, Norton/Noiton.

A fifth vouch, `corpus` -- the token is simply frequent -- is deliberately
WEAKER than the others and can be overridden by a wide enough frequency gap.
It has to be: `treland` occurs 379 times and is still an error. That is the
blind spot the coordinator named -- a systematic misreading repeated often
enough looks frequent, `rrx` occurs 3,281 times -- so corpus frequency alone
never settles anything on its own.

    from etl.vouch import Vouchers
    v = Vouchers(conn)
    v.refuses("season", "reason")     -> "dictionary"   (do not propose)
    v.refuses("treland", "ireland")   -> None           (propose it)
"""
from __future__ import annotations

import os

DICT_PATHS = ("/usr/share/dict/words", "/usr/dict/words")

# A token the corpus says at least this often is vouched for by the corpus
# alone -- the weakest vouch, and the only one a frequency gap may override.
CORPUS_VOUCH = 250
# How much commoner a neighbour must be before it overrides a corpus vouch.
WIDE_GAP = 80


def load_lexicon(paths=DICT_PATHS) -> set:
    """The system English word list, lower-cased. Empty set if absent, which
    makes the dictionary test a no-op rather than an error: a missing word
    list must not silently turn the guard OFF while looking like it passed,
    so callers check `Vouchers.has_lexicon`."""
    for p in paths:
        if os.path.exists(p):
            with open(p, encoding="utf-8", errors="ignore") as f:
                return {w.strip().lower() for w in f if len(w.strip()) > 1}
    return set()


class Vouchers:
    """The authorities, loaded once, that can say a spelling is real."""

    def __init__(self, conn=None, freq: dict | None = None):
        self.lexicon = load_lexicon()
        self.has_lexicon = bool(self.lexicon)
        self.gazetteer: set = set()
        self.forenames: set = set()
        self.freq: dict = freq or {}
        if conn is not None:
            self.gazetteer = {
                r[0].lower() for r in conn.execute(
                    "SELECT canonical_name FROM locations"
                    " WHERE canonical_name IS NOT NULL")}
            self.gazetteer |= {
                r[0].lower() for r in conn.execute(
                    "SELECT DISTINCT county FROM locations"
                    " WHERE county IS NOT NULL")}
            if not self.freq:
                self.freq = {r[0]: r[1] for r in conn.execute(
                    "SELECT word, freq FROM word_vocab")}
        try:
            from etl.forenames import ALL_FORENAMES_LC
            self.forenames = set(ALL_FORENAMES_LC)
        except ImportError:
            pass

    # -- the individual authorities ----------------------------------------

    def vouch(self, token: str) -> str | None:
        """Which authority says this spelling is real, or None.

        Returns the authority's NAME so a refusal can always be explained to
        the reviewer rather than arriving as a silent drop."""
        t = (token or "").lower()
        if not t:
            return None
        if t in self.lexicon:
            return "dictionary"
        if t in self.gazetteer:
            return "gazetteer"
        if t in self.forenames:
            return "forename"
        if self.freq.get(t, 0) >= CORPUS_VOUCH:
            return "corpus"
        return None

    @staticmethod
    def same_shape(token: str, rival: str) -> bool:
        """Is the difference a glyph substitution rather than an invented or
        swallowed letter? See the `shape` test in the module docstring."""
        return len(token or "") == len(rival or "")

    # -- the decision ------------------------------------------------------

    def refuses(self, token: str, rival: str) -> str | None:
        """The authority refusing to replace `token` with `rival`, or None to
        allow the proposal.

        `corpus` is overridden by a wide frequency gap; the other three are
        not, because no frequency ratio makes `Season` a misreading."""
        t, r = (token or "").lower(), (rival or "").lower()
        if not t or not r or t == r:
            return "identical"
        if not self.same_shape(t, r):
            return "shape"
        who = self.vouch(t)
        if who in ("dictionary", "gazetteer", "forename"):
            return who
        if who == "corpus":
            ft, fr = self.freq.get(t, 0), self.freq.get(r, 0)
            if fr < WIDE_GAP * max(ft, 1):
                return "corpus"
        return None
