"""Search suggestions: spelling variants and concept expansions.

Two complementary sources, both designed so the user *accepts or rejects*
suggestions before they affect a search (the UI shows them as toggle chips):

1. Spelling variants, words in the corpus that share a phonetic skeleton with
   a query word (etl/phonetic.py). This surfaces the medieval orthographic
   spread ("pilgrimage" → "pilgrymage", "Sackville" → "Sakeville") *from the
   actual corpus*, so every suggestion is guaranteed to return hits.

2. Concept expansions, a small, curated, auditable thesaurus mapping research
   concepts to related terms and Latin equivalents. Kept deliberately short and
   transparent (shown to the user, never applied silently).
"""
from __future__ import annotations

import functools
import sqlite3

from etl.phonetic import skeleton

# Curated, transparent concept thesaurus. Each concept lists related English
# terms and (separately) Latin equivalents that occur in the calendars. These
# are shown as opt-in chips; nothing here is applied without the user's click.
CONCEPTS: dict[str, dict[str, list[str]]] = {
    "pilgrimage": {
        "related": ["pilgrim", "pilgrims", "crusade", "Holy Land", "Compostella",
                    "Santiago", "Rome", "Jerusalem", "beyond seas"],
        "latin": ["peregrinatio", "peregrinus"],
    },
    "pardon": {
        "related": ["remission", "grace", "forgiveness", "amnesty", "outlawry"],
        "latin": ["perdonavit", "perdonacio"],
    },
    "land": {
        "related": ["tenement", "manor", "messuage", "acres", "demesne",
                    "holding", "fee"],
        "latin": ["terra", "tenementum"],
    },
    "marriage": {
        "related": ["dower", "dowry", "espousal", "wife", "widow"],
        "latin": ["matrimonium", "maritagium"],
    },
    "church": {
        "related": ["advowson", "rectory", "vicarage", "chantry", "prebend",
                    "benefice", "presentation"],
        "latin": ["ecclesia", "capella"],
    },
    "trade": {
        "related": ["merchant", "market", "fair", "staple", "custom", "wool",
                    "wine", "toll"],
        "latin": ["mercator", "mercatum"],
    },
    "war": {
        "related": ["array", "muster", "soldiers", "men-at-arms", "hauberk",
                    "garrison", "siege", "Scotland", "Gascony"],
        "latin": ["guerra", "exercitus"],
    },
    "crime": {
        "related": ["felony", "trespass", "robbery", "homicide", "gaol",
                    "oyer", "terminer", "outlaw"],
        "latin": ["felonia", "transgressio"],
    },
    "office": {
        "related": ["escheator", "sheriff", "bailiff", "keeper", "justice",
                    "constable", "coroner", "collector"],
        "latin": ["officium", "ballivus"],
    },
    "safe conduct": {
        "related": ["protection", "safe-conduct", "passage", "letters of"],
        "latin": ["salvus conductus"],
    },
}


# A variant this much rarer than the best one is not a spelling a reader
# should be offered, it is what the scanner did to the best one. Searching for
# "mortuo" offered morte 4,329, mort 192 ... and then moretoii 12: three
# useful alternatives followed by debris, in a box that says "also try".
FAINTEST_WORTH_OFFERING = 0.01

# A character carrying less than this share of the corpus's letters is not
# part of its orthography. Measured rather than listed, because the debris an
# OCR engine invents is not knowable in advance: this corpus throws up mortuü
# and morté, and the next volume will throw up something else.
RARE_CHARACTER = 0.0005


@functools.lru_cache(maxsize=4)
def _scanner_characters(db_path: str) -> frozenset:
    """Characters so rare in the corpus that a word holding one is a misread.

    Asked of word_vocab weighted by frequency, so a letter that appears in one
    freakish word does not earn its place by that word alone.

    The count is read from the census etl.precompute writes (`--only
    characters`) where the corpus holds one: counted here it is every row of
    word_vocab, 1.0 to 2.1 s on the VPS, paid by the first search each worker
    served after every restart. Where the corpus has none it is counted here
    as before, by the same function (etl.precompute.character_census).
    """
    from etl import precompute
    from etl.db import connect
    conn = connect(db_path, readonly=True)
    try:
        try:
            counts = precompute.read_vocab_characters(conn)
        except sqlite3.Error:
            counts = None    # unreadable is no census; "none rare" is wrong
        if counts is None:
            counts = precompute.character_census(conn)
    except sqlite3.Error:
        return frozenset()
    finally:
        conn.close()
    total = sum(counts.values()) or 1
    return frozenset(ch for ch, n in counts.items()
                     if n / total < RARE_CHARACTER)


def spelling_variants(conn: sqlite3.Connection, word: str,
                      limit: int = 8) -> list[dict]:
    """Corpus words sharing a phonetic skeleton with ``word`` (excluding the
    word itself). Ordered by corpus frequency so the strongest variants lead.

    Two filters, because a box headed "also try" is a recommendation and
    should not recommend the scanner's mistakes: a variant far rarer than the
    best one is dropped, and so is one spelt with a character the corpus
    barely uses.
    """
    word = (word or "").strip()
    if len(word) < 3:
        return []
    skel = skeleton(word)
    if not skel:
        return []
    rows = conn.execute(
        "SELECT word, freq FROM word_vocab WHERE skeleton = ? AND word <> ?"
        " ORDER BY freq DESC LIMIT ?", (skel, word.lower(), limit * 3)
    ).fetchall()
    if not rows:
        return []
    noise = _scanner_characters(_db_path_of(conn))
    floor = (rows[0]["freq"] or 0) * FAINTEST_WORTH_OFFERING
    out = [{"word": r["word"], "freq": r["freq"]} for r in rows
           if (r["freq"] or 0) >= floor
           and not (noise & set(r["word"] or ""))]
    return out[:limit]


def _db_path_of(conn: sqlite3.Connection) -> str:
    """The file behind an open connection, for the cached character census.

    Asked of SQLite rather than threaded down from the caller, so every route
    that already has a connection can use this without changing its signature.
    """
    try:
        for _, name, path in conn.execute("PRAGMA database_list"):
            if name == "main" and path:
                return path
    except sqlite3.Error:
        pass
    return ""


def concept_expansions(query: str) -> dict | None:
    """If the query names a known concept, return its related + Latin terms."""
    q = (query or "").strip().lower()
    if q in CONCEPTS:
        return {"concept": q, **CONCEPTS[q]}
    # also match a single-word query against multi-word concept keys' first word
    for key, val in CONCEPTS.items():
        if q == key.split()[0]:
            return {"concept": key, **val}
    return None


def suggestions_for(conn: sqlite3.Connection, query: str,
                    words: list[str]) -> dict:
    """Bundle spelling + concept suggestions for the search-box helper."""
    spelling: list[dict] = []
    seen = set()
    for w in words[:3]:
        for v in spelling_variants(conn, w):
            if v["word"] not in seen:
                seen.add(v["word"])
                spelling.append(v)
    return {
        "spelling": spelling[:10],
        "concept": concept_expansions(query),
    }
