"""Phonetic / orthographic skeleton keys for medieval spelling variants.

The Calendar text romanizes names inconsistently across centuries and editors:
Sackville / Sakeville / Saukevill / Sakevyll all denote one family. A single
deterministic ``skeleton`` collapses the orthographic noise so variants cluster
in ``word_vocab`` (see etl/enrich.py) and the search "phonetic" mode can offer
"also try" suggestions.

This is intentionally simple and reproducible (no external deps): a folded
consonant skeleton tuned for Anglo-Norman / Middle English scribal variation,
not a general Soundex. Tested in etl/tests/test_phonetic.py.
"""
from __future__ import annotations

import re
from functools import lru_cache

_NON_ALPHA = re.compile(r"[^a-z]")
_VOWELS = set("aeiou")

# Ordered digraph / equivalence folds applied before the consonant skeleton.
# Each maps a scribal-variant spelling onto a canonical token.
_FOLDS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"ck"), "k"),
    (re.compile(r"qu"), "kw"),
    (re.compile(r"ph"), "f"),
    (re.compile(r"wh"), "w"),
    (re.compile(r"gh"), "g"),
    (re.compile(r"sch"), "sh"),
    (re.compile(r"cz"), "s"),
    (re.compile(r"tz"), "s"),
    (re.compile(r"x"), "ks"),
    # y/i interchange (Wygeton/Wigeton), BUT a word-initial 'y' before a vowel
    # is a consonant (Yong/Young, Yarwell) and must stay distinct from a leading
    # vowel i (Inge), so it is left as 'y'. Initial y before a consonant is the
    # vowel i (Ysabel = Isabel) and is folded.
    (re.compile(r"(?<=[a-z])y|^y(?![aeiou])"), "i"),
    (re.compile(r"j"), "i"),    # i/j interchange (Iohn/John)
    # NB: 'v' and 'w' are kept as CONSONANTS. Folding v->u (the old rule) made
    # the consonant vanish under the interior-vowel drop, so Nevill collapsed
    # to 'nel' == Neel. Initial U/V interchange (Uincent==Vincent) is handled
    # in normalize_token instead, without erasing medial v.
]

# c before e/i sounds like s; otherwise like k. Applied positionally.
_C_SOFT = re.compile(r"c(?=[eiy])")
_C_HARD = re.compile(r"c")


# BOTH OF THESE ARE PURE FUNCTIONS OF A STRING, and until now neither
# remembered an answer. A single /search asked for 34,458 of them and
# wanted only 9,645 distinct ones; five different searches wanted 9,728
# distinct between them, an 80% overlap, because what gets folded is the
# corpus's own place and person names and those do not change with the
# query. Underneath, that was 294,764 regex substitutions per request, and
# together match_places, match_people and match_families accounted for
# 6.2s of a 6.4s search -- more than run_search itself.
#
# 16,384 holds the whole working set of the served corpus with room over.
# An ETL pass walks far more distinct names than that and will evict, which
# is the right behaviour there: bounded memory, and the fold is cheap
# enough that a miss costs only what it always did.
_FOLD_CACHE = 16384


@lru_cache(maxsize=_FOLD_CACHE)
def normalize_token(word: str) -> str:
    """Lowercased, alpha-only, digraph-folded form (vowels preserved)."""
    w = _NON_ALPHA.sub("", (word or "").lower())
    if not w:
        return ""
    # initial U/V interchange: a word-initial 'u' before a vowel is a
    # consonantal V (Uincent = Vincent), so canonicalize it to 'v'. An initial
    # 'u' before a consonant is a real vowel (Ufford, Umfrey) and is left
    # alone. Medial v stays a consonant (so Nevill != Neel).
    if len(w) > 1 and w[0] == "u" and w[1] in _VOWELS:
        w = "v" + w[1:]
    w = _C_SOFT.sub("s", w)
    w = _C_HARD.sub("k", w)
    for rx, repl in _FOLDS:
        w = rx.sub(repl, w)
    # collapse runs of the same letter (Sakke -> Sake)
    w = re.sub(r"(.)\1+", r"\1", w)
    # drop a silent trailing e
    if len(w) > 2 and w.endswith("e"):
        w = w[:-1]
    return w


@lru_cache(maxsize=_FOLD_CACHE)
def skeleton(word: str) -> str:
    """Family-grouping key: head + the FIRST vowel + the consonant frame.

    A bare consonant frame (all vowels dropped) over-merges badly: Barton,
    Berton, Birton, Burton, Breton and even Britannia all collapse to 'brtn',
    and short names are worse still (Lacy/Lucy/Lewes -> 'ls'). The first vowel
    is the cheapest signal that separates these families, so we always keep the
    leading vowel of the first vowel run and drop only the *interior* vowels
    (the real scribal noise: Sackville/Sakeville/Saukevill all keep 'a' and
    still cluster). Keeping that vowel also pins non-adjacent repeated
    consonants apart, so Brereton -> 'brertn' survives the run-collapse.

    Examples: Barton -> 'bartn', Burton -> 'burtn', Breton -> 'bretn',
    Brereton -> 'brertn'; Lacy/Lascy -> 'las' vs Lucy -> 'lus'.

    We bias toward splitting over merging: variants this key separates are
    still surfaced as "also try" spelling suggestions and the editor indexes
    re-link genuine variants the key splits, whereas an over-merge silently
    fuses distinct families with no way back.

    A doubled consonant that becomes adjacent only because the vowel between
    it was dropped is KEPT, not collapsed: 'Perers' -> 'perrs' stays apart
    from 'Percy' -> 'pers'. (Genuine doubled letters in the original spelling
    were already collapsed in normalize_token, so leaving this uncollapsed
    only preserves the vowel-drop signal — a higher bar against over-merging.)
    """
    n = normalize_token(word)
    if not n:
        return ""
    head = n[0]
    out = [head]
    seen_vowel = head in _VOWELS
    for ch in n[1:]:
        if ch in _VOWELS:
            if not seen_vowel:        # keep only the first vowel run's head
                out.append(ch)
                seen_vowel = True
        else:
            out.append(ch)
    return "".join(out)


def edit1(a: str, b: str) -> bool:
    """True if a and b are within one edit (insert/delete/replace).

    Shared by the location audit and name resolution (they used to carry
    byte-identical private copies)."""
    if a == b:
        return False
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = diff = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1; j += 1
        else:
            diff += 1
            if diff > 1:
                return False
            if len(a) == len(b):
                i += 1
            j += 1
    return True
