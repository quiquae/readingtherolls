"""Text normalization helpers (dedupe hashing and benchmark matching)."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from functools import lru_cache

_WS_RE = re.compile(r"\s+")
_NONALNUM_RE = re.compile(r"[^a-z0-9 ]+")
_NONALNUM_STRIP_RE = re.compile(r"[^a-z0-9]")

# Letters NFKD cannot decompose. Without them, ASCII-folding silently DELETES the
# character ("Æthelred" -> "thelred", "Þomas" -> "omas"), which matters in a corpus
# full of medieval and Latin spellings.
_TRANSLIT = str.maketrans({
    "æ": "ae", "œ": "oe", "ø": "o", "þ": "th", "ð": "d",
    "ß": "ss", "ł": "l", "đ": "d", "ħ": "h", "ı": "i",
})


def ascii_fold(text: str) -> str:
    """Lowercase and reduce to ASCII: accents are stripped back to their base
    letter (É -> e) and the letters NFKD cannot decompose are transliterated
    (Æ -> ae, þ -> th) instead of being dropped.

    The single definition of ASCII folding, every other helper here builds on
    it, so all of them treat accents and medieval letters identically.

    Accepts whatever SQLite hands back rather than only str. A name column is
    declared TEXT but SQLite stores what it is given, and a page number read
    as a name puts an int in there; the whole person rebuild died on one such
    row. Folding is the wrong place to police that, so it coerces and lets the
    layer that cares about names reject it."""
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    t = unicodedata.normalize("NFKD", text).lower().translate(_TRANSLIT)
    return t.encode("ascii", "ignore").decode("ascii")


_NAME_FOLD_RE = re.compile(r"[^a-z ]+")
# Every ASCII character but a-z and the space, for str.translate to delete.
_NAME_FOLD_DROP = str.maketrans("", "", "".join(
    chr(c) for c in range(128) if not ("a" <= chr(c) <= "z" or c == 32)))


def search_fold(s: str) -> str:
    """Fold a search query / candidate name for fuzzy person matching: ASCII-fold
    (Despensér matches Despenser), lowercase, letters+spaces only. Keeps word
    boundaries because the matcher scores per-token, for whole-name identity
    keys use fold_name instead.

    Here, not in web.searchlib, since 2026-11-07: etl.precompute writes every
    person's spellings folded by it (person_folds), and etl does not import
    web. web.searchlib reads it as `_search_fold`.

    An ASCII name takes a shorter road to the same answer. NFKD leaves ASCII
    as it is and the transliterations above are all of letters outside it, so
    ascii_fold of an ASCII string is its lower case; what is left is keeping
    a-z and the space and closing up the spaces. match_people folds every
    spelling of every candidate, 571,003 for a last word of one letter, 99.4%
    of them ASCII, and folding was 16 us a name on the laptop in Low Power
    Mode (2026-11-07). Over the 610,471 distinct names and spellings of
    persons and places in the served corpus the two roads gave 0 different
    folds, in 4.4 s against 9.7 s; the hard cases and 5,000 random ASCII
    strings are pinned in
    web/tests/test_the_person_match_scores_every_candidate.py."""
    if isinstance(s, str) and s.isascii():
        return " ".join(s.lower().translate(_NAME_FOLD_DROP).split())
    return re.sub(r"\s+", " ", _NAME_FOLD_RE.sub("", ascii_fold(s))).strip()


def normalize_ws(text: str) -> str:
    """Collapse all whitespace runs to single spaces, strip, lowercase."""
    return _WS_RE.sub(" ", text).strip().lower()


def collapse_ws(text: str) -> str:
    """Collapse whitespace runs to single spaces and strip, preserving case.

    The calendar source text carries hard line breaks mid-sentence
    (e.g. "Joan, late the wife of\nAndrew de Sakeville,"). Flattening them
    gives clean reading prose and contiguous text for name/relation
    extraction, without changing any words."""
    if not text:
        return text
    return _WS_RE.sub(" ", text).strip()


_LINE_BREAK_HYPHEN_RE = re.compile(r"(\w)-\s+(\w)")


def dehyphenate(text: str) -> str:
    """Rejoin words the printer broke across a line ("Swan- nington",
    "No- vember").

    The Archive's flattened OCR keeps the hyphen and the line break. Only a
    hyphen followed by whitespace is joined, so real compounds
    ("Newton-le-Willows") survive."""
    return _LINE_BREAK_HYPHEN_RE.sub(r"\1\2", text)


def text_hash(text: str) -> str:
    """sha1 of whitespace-collapsed lowercase text (dedupe key)."""
    return hashlib.sha1(normalize_ws(text).encode("utf-8")).hexdigest()


def normalize_for_match(text: str) -> str:
    """Aggressive fold for benchmark matching: lowercase, ASCII-fold,
    strip punctuation, collapse whitespace. Punctuation differences
    (e.g. '[22320.]' vs '22320.') must not break matches."""
    return _WS_RE.sub(" ", _NONALNUM_RE.sub(" ", ascii_fold(text))).strip()


@lru_cache(maxsize=131072)
def fold_name(text: str) -> str:
    """The canonical key for comparing one name to another: ASCII-folded,
    alphanumerics only. Spacing, punctuation and accents are all dropped, so
    OCR noise cannot split one person in two — "Hugh le Despenser",
    "Hughle Despens er" and "Hugh le Despensér" all fold to "hughledespenser".

    Every name-to-name comparison in the project goes through this one
    function, so people, offices, life events and the surname counts on the
    site can never disagree about whether two names are the same.

    Cached: a family/place "similar spellings" pass folds the same small,
    repeating vocabulary (tens of thousands of surnames, a few thousand
    place-names) against a fixed target on every request. On /family/nevl
    this one function accounted for most of similar_families' cost — 75,048
    calls, many of them re-folding the identical target string once per
    candidate row. Pure function of its input, so caching is exact, not an
    approximation, and it costs nothing across a corpus swap: the mapping
    from a spelling to its fold is fixed by the alphabet, never by the
    corpus."""
    return _NONALNUM_STRIP_RE.sub("", ascii_fold(text))


def slugify(text: str, sep: str = "-") -> str:
    """URL/identifier slug. `sep` is the joining character ("-" for web slugs,
    "_" for the OCR volume codes)."""
    t = re.sub(r"[^a-z0-9]+", sep, ascii_fold(text)).strip(sep)
    return t or "x"


def misreading_of(a: str, b: str, max_diff: int = 2) -> bool:
    """Is `a` the same string as `b` with at most a couple of letters misread?

    The shared test behind every "these are one thing" decision made about
    scanned text: one office spelled two ways, one place spelled four. It is
    deliberately shallow — it says nothing about whether either string is real,
    which is why every caller pairs it with a list of things it knows to exist.
    """
    import difflib
    if not a or not b or abs(len(a) - len(b)) > max_diff:
        return False
    matched = sum(bl.size for bl in
                  difflib.SequenceMatcher(None, a, b).get_matching_blocks())
    return (len(a) - matched) <= max_diff and (len(b) - matched) <= max_diff

# ------------------------------------------- placing a correction ---
# Pure text logic, and it lives HERE and not in web/reading.py because
# OCR re-reading needs it too: web imports etl throughout this project
# and never the other way, so a pass that asks "can this correction be
# shown?" cannot reach into the web layer for the answer.
import re as _re_place


def place_correction(text: str, was: str, line_before: str = "") -> int:
    """Where `was` sits in `text`, or -1 when that cannot be settled.

    Unambiguous if the word occurs once. If it occurs more than once the
    line it was read on decides, when that line can itself be found once.
    """
    if not text or not was:
        return -1
    hits = [m.start() for m in _re_place.finditer(r"(?<!\w)" + _re_place.escape(was)
                                            + r"(?!\w)", text)]
    if len(hits) == 1:
        return hits[0]
    if not hits or not line_before:
        return -1
    # The line as the scan read it, with its runs of spaces loosened: the
    # stored text joins lines, so the line's own spacing need not survive.
    pattern = r"\s+".join(_re_place.escape(w) for w in line_before.split() if w)
    spans = [m.span() for m in _re_place.finditer(pattern, text)]
    if len(spans) != 1:
        return -1
    a, b = spans[0]
    inside = [h for h in hits if a <= h < b]
    return inside[0] if len(inside) == 1 else -1
