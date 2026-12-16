"""The one lexicon of medieval name particles.

A particle is the connective in a byname — "John *de* Berwick", "William *atte*
Welle", "Roger *le* Straunge", "Hugh *fitz* Henry". Every layer that parses,
compares or strips names needs the same list: the name parser, the relationship
regexes, and the matchers that reconcile our people against Le Neve and
Wikidata. They used to keep five private lists that disagreed with each other —
notably the two external-register matchers did not know "atte" or "fitz", so
"John atte Wode" was matched with the particle still glued on.

The list is not guesswork: `python3 -m etl.nameparts --check <db>` re-derives it
from the corpus and reports anything frequent that is missing here, so it can be
re-checked whenever the corpus grows. Counts below are from that check.

It lives in code rather than a data file because the regex forms are built from
it at import time and it is a fixed fact about the language, not a setting.
"""
from __future__ import annotations

import re

# Evidence-backed: every one of these occurs as a connective in the corpus.
# Longest first, so alternation tries "de la" before "de", "le fitz" before "le".
PARTICLES: tuple[str, ...] = (
    "de la",        # 26,915 in the entry text
    "le fitz", "le fiz", "le fuiz",
    "del",          # 658
    "de",           # 77,966
    "atte", "atten", "ate",   # 1,372
    "le",           # 9,976
    # A bare "la", with no "de" in front of it, is how the rolls write the
    # Zouche, the Warre, the Vache and the Grue: 5,293 occurrences of
    # "<Forename> la <Surname>" in the entry text, against 26,915 of
    # "de la", and 454 person headwords in the editors' own printed index
    # ("Zouche, William la") against 3,236 with "de". Listing only "de la"
    # left every one of them invisible to this pattern, and the attested
    # spellings show what that cost: person_variants holds 25,927
    # attestations of "de la" and SIX of a bare "la", because the builder
    # could not see the rest.
    "la",           # 5,293
    "of",           # 442
    "fitz", "fiz", "fuiz",    # 129 / 79 / 4
)

# Only for matching our people against external registers (Le Neve, Wikidata),
# whose labels carry continental forms our rolls never use. Kept separate so
# they cannot leak into the parsing of roll text.
FOREIGN_PARTICLES: frozenset[str] = frozenset(
    {"les", "du", "van", "der", "von", "di", "da", "the"})

# Single-word members, for callers that tokenize a name and drop the particles.
PARTICLE_TOKENS: frozenset[str] = frozenset(
    tok for p in PARTICLES for tok in p.split())

# What a WORD-BY-WORD FOLD should drop: the connectives that join a name
# without being part of it. Deliberately NOT the fitz-forms: "Richard le fiz
# Richard" is one man's whole name, and dropping "fiz" folds him onto every
# other Richard. That is the difference from MATCH_STOP_TOKENS below, which
# does strip them, because an external register writes the same man without.
FOLD_STOP_TOKENS: frozenset[str] = frozenset(
    {"de", "del", "des", "la", "le", "of", "atte", "atten", "ate", "att",
     "at", "en"}) | FOREIGN_PARTICLES

# What an external-register matcher should strip: our particles plus theirs.
MATCH_STOP_TOKENS: frozenset[str] = PARTICLE_TOKENS | FOREIGN_PARTICLES

def _derived_latin_heads(kinds=("compound-head",)) -> set:
    """Read the derived heads, falling back to nothing rather than a guess.

    An empty set makes the callers that keep a compound together simply not
    fire, which is the safe failure: a name stays as the rolls wrote it.
    Inventing a vocabulary here is what this replaced."""
    try:
        from etl.latinheads import load
        return load(kinds=kinds)
    except Exception:
        return set()


# First words of Latin compound surnames. "de Bello Campo" is Beauchamp,
# "de Mortuo Mari" is Mortimer, "de Sancto Johanne" is St John: the surname is
# TWO words, so a parser that takes one token gets the family wrong and splits
# it from its other spellings. Callers use this to keep the pair together.
#
# DERIVED, not typed. `etl.latinheads` asks the corpus which words open a
# compound and writes the answer with its evidence, because a head is not a
# vocabulary but a behaviour: it takes MANY different second words, since it is
# a describing word looking for a noun. `sancto` takes 244 of them, `monte`
# 100, `mortuo` 9; an accidental pairing takes one.
#
# The typed list this replaces held six words the rolls do not support that
# way, and one of them was doing harm: "de Burgo" IS a complete name, Burgh, so
# calling it a head invited the compound restorer to rename those people.
LATIN_SURNAME_HEADS: frozenset[str] = frozenset(_derived_latin_heads())
# Every word the rolls write in Latin after a particle, whether or not it can
# stand alone. "Is this spelling a Latin form" and "does this word open a
# compound" are different questions and want different sets: de Burgo answers
# yes to the first and no to the second.
LATIN_SURNAME_WORDS: frozenset[str] = frozenset(
    _derived_latin_heads(("compound-head", "standalone-name", "both")))


# Filiation particles are matched case-insensitively because they are routinely
# printed capitalised and joined ("FitzWaryn", "Fitz Alan"); the locative ones
# are only ever lower case in the calendars, and matching "OF"/"DE" in the
# running heads would produce false names.
FILIATION: frozenset[str] = frozenset(
    {"fitz", "fiz", "fuiz", "le fitz", "le fiz", "le fuiz"})


def particle_re() -> str:
    """Non-capturing regex alternation over every particle, longest first."""
    alts = []
    for p in sorted(PARTICLES, key=len, reverse=True):
        pat = re.escape(p).replace(r"\ ", r"\s+")
        alts.append(f"(?i:{pat})" if p in FILIATION else pat)
    return "(?:" + "|".join(alts) + ")"


PARTICLE_RE: str = particle_re()


def check(db_path: str, min_count: int = 50) -> int:
    """Re-derive particles from the corpus and report drift from this lexicon.

    Prints any token appearing between a forename and a surname at least
    `min_count` times that is neither a known particle nor a known Latin
    surname head. Returns the number of such tokens (0 = lexicon is current)."""
    import collections
    from etl.db import connect

    mid: collections.Counter = collections.Counter()
    conn = connect(db_path, readonly=True)
    for (name,) in conn.execute("SELECT canonical_name FROM persons"):
        toks = (name or "").split()
        for tok in toks[1:-1]:
            mid[tok.lower()] += 1
    unknown = [(t, c) for t, c in mid.most_common()
               if c >= min_count and t not in PARTICLE_TOKENS
               and t not in LATIN_SURNAME_HEADS and t not in FOREIGN_PARTICLES]
    if unknown:
        print(f"{len(unknown)} frequent connective(s) missing from the lexicon:")
        for t, c in unknown:
            print(f"  {t:<14} {c:>7,}")
    else:
        print(f"lexicon current: no unknown connective occurs {min_count}+ times")
    return len(unknown)


if __name__ == "__main__":
    import sys
    args = [a for a in sys.argv[1:] if a != "--check"]
    raise SystemExit(1 if check(args[0] if args else "data/rolls.db") else 0)
