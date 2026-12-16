"""Query language: parse a search box string into a structured, explainable plan.

Supports the precision controls researchers asked for, in a syntax that is
forgiving when unused:

    pardon westminster        two required words (implicit AND)
    "safe conduct"            an exact phrase
    pardon -marks             exclude the word 'marks'  (also: NOT marks)
    pilgrim*                  prefix wildcard
    mark + whole-word toggle  matches 'mark', never 'marks'

The parser is deliberately small and total (never raises): anything it does not
recognize becomes a plain term. The result feeds both the FTS match string and
a plain-English explanation rendered under the search box ("Searching for…"),
so the user can always see exactly what will be counted.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_PHRASE_RE = re.compile(r'"([^"]+)"')
# A token is a run of letters/digits with optional internal apostrophe/hyphen
# and an optional trailing * (wildcard). A leading - or "NOT " marks exclusion.
_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9][A-Za-zÀ-ÿ0-9'\-]*\*?")
_FTS_SPECIAL = re.compile(r"[\^\(\):{}\"]")

#: How many words an OR search may union. AND is an intersection and gets
#: cheaper with every word; OR is a union and gets DEARER, so this is the
#: only term count on this site that bounds anything.
#:
#: Measured 2026-09-25: a scrape drove both origins down asking for
#: "/search?q=lenti+OR+jusuc+OR+colo+OR+bali+OR+ries+OR+navib" by the
#: thousand -- six full-text lookups over 584,660 entries, unioned and
#: ranked, timed at 5 to 7 seconds WARM in the deploy log. It was the cost
#: of one request, not the number of requests, that did the damage.
#:
#: Four is well past what a reader writes and well short of what made the
#: site fall over. The extra words are DROPPED AND DECLARED, not refused:
#: this parser's contract is that it is total and never raises, and a
#: search that quietly returns fewer results than asked for would be worse
#: than one that says what it did.
OR_TERM_CAP = 4

MODES = ("auto", "exact", "terms", "fuzzy", "phonetic")
MODE_LABELS = {
    "auto": "Smart (recommended)",
    "exact": "Exact phrase",
    "terms": "All words",
    "fuzzy": "Fuzzy / close spelling",
    "phonetic": "Sounds-like (spelling variants)",
}


@dataclass
class Term:
    text: str
    wildcard: bool = False


@dataclass
class ParsedQuery:
    raw: str = ""
    phrases: list[str] = field(default_factory=list)
    terms: list[Term] = field(default_factory=list)
    excludes: list[str] = field(default_factory=list)
    or_join: bool = False   # join positive terms with OR (set by an 'OR' token)
    or_trimmed: int = 0     # terms dropped by OR_TERM_CAP, for the explanation

    def is_empty(self) -> bool:
        return not (self.phrases or self.terms or self.excludes)

    def positive_words(self) -> list[str]:
        """Plain words (no wildcard marker), for vocab/whole-word handling."""
        out = [t.text for t in self.terms]
        for ph in self.phrases:
            out.extend(ph.split())
        return out


def _clean(tok: str) -> str:
    return _FTS_SPECIAL.sub("", tok).strip()


def parse(q: str) -> ParsedQuery:
    q = (q or "").strip()[:300]
    pq = ParsedQuery(raw=q)
    if not q:
        return pq
    # 1) pull out quoted phrases
    rest = q
    for m in _PHRASE_RE.finditer(q):
        ph = _clean(m.group(1))
        if ph:
            pq.phrases.append(ph)
    rest = _PHRASE_RE.sub(" ", q)
    # 2) walk remaining whitespace-separated chunks, honoring - / NOT
    chunks = rest.split()
    negate_next = False
    for ch in chunks:
        if ch.upper() == "NOT":
            negate_next = True
            continue
        if ch.upper() == "OR" or ch == "|":
            pq.or_join = True       # broaden: any of the words may match
            continue
        neg = negate_next
        negate_next = False
        if ch.startswith("-") and len(ch) > 1:
            neg = True
            ch = ch[1:]
        for tok in _TOKEN_RE.findall(ch):
            wild = tok.endswith("*")
            word = _clean(tok[:-1] if wild else tok)
            if not word:
                continue
            if neg:
                pq.excludes.append(word)
            else:
                pq.terms.append(Term(word, wild))
    # THE ONLY BOUND ON WHAT ONE SEARCH CAN COST. Applied here, at the end
    # of parsing, so fts_match() and explain() both see the same query and
    # cannot disagree about what was searched for -- the alternative was a
    # slice at the call site, which is the shape of bug this codebase keeps
    # finding (one concept, two implementations).
    if pq.or_join and len(pq.terms) > OR_TERM_CAP:
        pq.or_trimmed = len(pq.terms) - OR_TERM_CAP
        pq.terms = pq.terms[:OR_TERM_CAP]
    return pq


def fts_match(pq: ParsedQuery, *, prefix_all: bool = False) -> str | None:
    """Build an FTS5 MATCH string. Operators are emitted by us; user text only
    ever appears double-quoted, so FTS5 syntax in the input stays inert."""
    parts: list[str] = []
    for ph in pq.phrases:
        parts.append('"{}"'.format(ph))
    for t in pq.terms:
        if t.wildcard or prefix_all:
            parts.append('"{}" *'.format(t.text))
        else:
            parts.append('"{}"'.format(t.text))
    if not parts:
        return None
    joiner = " OR " if pq.or_join else " AND "
    match = joiner.join(parts)
    if pq.excludes:
        neg = " OR ".join('"{}"'.format(w) for w in pq.excludes)
        match = f"({match}) NOT ({neg})"
    return match


def explain(pq: ParsedQuery, *, mode: str, whole_word: bool) -> list[str]:
    """Human-readable bullets for the 'what's being searched' panel."""
    bits: list[str] = []
    for ph in pq.phrases:
        bits.append(f'the exact phrase “{ph}”')
    words = [t.text + ("…" if t.wildcard else "") for t in pq.terms]
    if words:
        joiner = " or " if (mode == "fuzzy" or pq.or_join) else " and "
        qualifier = "the whole word " if whole_word else ""
        if len(words) == 1:
            bits.append(f"{qualifier}“{words[0]}”")
        else:
            bits.append(qualifier + joiner.join(f"“{w}”" for w in words))
    # SHORT. These bits are joined with commas into one sentence under the
    # box ("Searching for X, Y, Z."), so an explanation of WHY the cap
    # exists belongs in the code and the docs, not in the reader's way.
    if pq.or_trimmed:
        bits.append(f"the first {OR_TERM_CAP} words only "
                    f"({pq.or_trimmed} left out)")
    if pq.excludes:
        bits.append("but not " + ", ".join(f"“{w}”" for w in pq.excludes))
    return bits
