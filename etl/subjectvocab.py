"""The editors' own subject vocabulary, extracted and measured.

Every printed volume carries a General Index the original editors compiled, and
beside the people and places it files thematic heads: murage, mortmain, hanaper,
pilgrimage, corrodies, scutage. Those are the words the editors themselves chose
for what an entry is ABOUT, which is a better vocabulary than any we could
invent (compare the eleven hand-written keyword themes in etl/themes.py).

Four things had to be established before any of it could be used, and all four
are measurements rather than assumptions:

1. ``printed_index.entry_type`` cannot be trusted to find them. Of the fifteen
   index records whose headword contains "pilgrim", twelve are filed as
   entry_type='person' and one as 'subject'. Conversely the heads filed as
   'subject' are led by "John" (1,746 records), "William" (1,173) and "Thomas"
   (911). So this module reads EVERY index record and decides for itself, which
   is why it finds 590 terms that entry_subjects has never carried.

2. The test that a head is a subject and not a person or a place is the
   CALENDAR'S OWN CASE. A place or a surname is printed capitalised wherever it
   occurs in the entry text (London 0% lower-case, Kent 0%, York 0%); a subject
   is a common noun and is printed lower-case (pilgrimage 99%, wool 100%,
   escheator 99%). Nothing else separates "Forest" the head of a family from
   "forest" the thing an entry is about.

3. A subject term has to be matched LITERALLY, not through the corpus
   full-text index. entries_fts stems with porter, and porter folds "Alien"
   into "alienation": both heads came back with the same 15,370 entries, where
   the words themselves are in 5,053 and 9,048. The over-reach runs much wider
   than that on rarer words, because a rare word's stem catches a common one:
   "Herrings" is offered 34,030 entries and is said in 451, "Treasure" 39,915
   and 708. 93 of the 923 terms are offered at least twice the entries that
   say them. Every reach figure this module reports is therefore counted by
   ``corpus_reach``, which walks the entries once and matches whole words with
   a plural fold and nothing else. The stemmer's figure is kept beside it as
   `matcher_entries`, because it is what the site's own search box will return
   and a curator should see both.

4. Our own surname list is a strong prior, not a verdict. It swallows
   "Pardon", "Butler", "Coroner", "Bailiff", "Frank" and with them the
   editorial heads Quo warranto, Novel disseisin, Frank pledge, Burgage and
   Canon law, because those words are also families. A head it refuses is
   admitted back only on the editors' OWN evidence: their page references have
   to bear it out (see ``evidence_grade``). 84 heads clear that bar; the rest
   stay refused with the reason named.

The consequence of test 2 is a real and deliberate limit: PROPER-NOUN subjects
(Cinque Ports, Holy Land, Jews, the Bench) fail it, because the calendar
capitalises them too. Trying to keep them by falling back on entry_type left a
list half made of foreign places (Cologne, Guines, Picardy, Bayeux) that no
available signal separated from them, so this module does not propose them at
all. They remain the business of link_subject_refs in etl/aalt/index_ingest.py,
which reaches them at page precision. Said plainly: what follows is the
common-noun half of the editors' vocabulary, measured; the proper-noun half is
known to exist and is not solved here.

WHAT THE UNEVENNESS IS, AND WHAT WOULD SETTLE IT

132 volumes carry a printed index and no two editors indexed alike: the median
volume files 35 distinct subject heads and one files 327. That spread is not a
statement about the entries, it is a statement about the editor, and it is why
a subject search behaves differently from volume to volume today. The corpus
records no editor, so a volume and its series are the only proxies available
and this module reports at volume level (``volume_unevenness``).

The consistent treatment is the one thing a machine can honestly offer here:
take the heads the editors AGREE on, meaning heads several volumes' indexes
print, and apply that one shared vocabulary to every volume by the same
literal test, whichever editor did or did not file it. That levels the
volumes up to the most thorough editor instead of down to the thinnest, and
it never invents a head no editor wrote.

Reports and proposes only; it never edits the corpus.

    python3 -m etl.subjectvocab data/rolls_ocr_demo.db
    python3 -m etl.subjectvocab data/rolls_ocr_demo.db --terms 40
    python3 -m etl.subjectvocab data/rolls_ocr_demo.db --volumes 30
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sqlite3
import statistics
import sys

from etl.db import connect as db_connect, table_exists
from etl.textnorm import fold_name

# A head must be printed by more than one volume to count as real. The indexes
# are OCR'd too, and a misreading is a singleton where a term is a habit: 31,513
# of the 37,726 heads the parser typed 'subject' appear in exactly one volume.
MIN_VOLUMES = 2

# Below this the calendar has not said the word often enough for its case to
# mean anything at all. It is deliberately near the floor: at 20 the gate was
# dropping 172 heads whose only fault was being rare, among them portmote,
# blodwyte, greywork, cordwainers and riotous assemblies, which are exactly the
# specific heads a subject search is wanted for. Below 3 the survivors were
# almost entirely scan debris ('seceecees', 'sisal', 'honk'), so 3 is where the
# evidence stops meaning anything.
MIN_CORPUS_USES = 3

# Where the case evidence stops being thin. Between MIN_CORPUS_USES and this,
# a term is proposed but graded 'uncertain': a word the calendar says four
# times, lower-case every time, is a fair guess and not a finding.
MIN_SURE_USES = 20

# What it takes for the editors' own page references to count as having borne a
# term out: enough cited pages to test, and the cited pages carrying the word
# far more often than the same volumes' other pages do.
MIN_CITED_PAGES = 5
MIN_LIFT = 3.0

# Share of a word's calendar occurrences that must be lower-case. The gap
# either side of it is wide (Kent 0%, Cinque 0%, Jews 0% | staple 94%,
# pilgrimage 99%, escheator 99%), so the exact figure is not delicate.
MIN_LOWERCASE_SHARE = 0.8

# English closed-class words, listed rather than derived because the class is
# closed. They are never subjects on their own, and at either end of a head they
# mark a fragment the index parser tore off a longer printed line: "Chancery,
# writs dated at" came through as the head "chancery at", and a wrapped line
# gave "Such", "Those" and "Hers" volume spreads wide enough to look real.
GRAMMAR_WORDS = frozenset(
    "a about after against all an and any as at before between but by de del"
    " during each every for from he her hers him his how if in into is it its"
    " la le no nor not of on or other our ours out over per she so some such"
    " than that the their theirs them then there these they this those through"
    " to under upon via was were what when where which who whom whose why with"
    " within without you your yours".split())

_HONORIFICS = ("master ", "sir ", "dame ", "brother ", "friar ")
_LEADING_JUNK = re.compile(r"^[^A-Za-z]+")
_WS = re.compile(r"\s+")
_CLEAN = re.compile(r"[a-z][a-z' -]+[a-z]")
_TRIPLE = re.compile(r"(.)\1\1")
# 'y' counts here because the test is only "does this look like a word":
# cry, dry and fry are words, 'ss' and 'pe' are scan debris.
_VOWELS = set("aeiouy")
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]+")
# A capital that opens a sentence says nothing about the word.
_SENTENCE_END = re.compile(r"[.!?;:]\s*$")


def singular(word: str) -> str:
    """A word with an English plural taken off, and nothing else taken off.

    The editors print their heads plural ("Deodands", "Kiddles", "Abbeys") and
    the entries say the singular, so a literal match has to fold one onto the
    other. This is a plural fold and pointedly NOT a stemmer: porter, which the
    corpus full-text index uses, folds "Alien" and "Alienations" onto one stem
    and offers the same 15,370 entries for both, where the words themselves are
    in 5,053 and 9,048."""
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"                       # quarries -> quarry
    if len(w) > 4 and w.endswith(("sses", "ches", "shes", "xes", "zes")):
        return w[:-2]                             # churches -> church
    # 'ss' is not a plural, and -us/-is are the Latin the calendar quotes.
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def term_tokens(head: str) -> tuple:
    """A head as the token sequence a literal match looks for.

    Grammar words are KEPT here, unlike in the case test: "hue and cry" is
    three consecutive words in an entry, and dropping the "and" would look for
    an adjacency the calendar never prints."""
    return tuple(singular(w) for w in _WORD.findall(head.lower()))


def normalize_head(headword: str) -> str:
    """An index headword reduced to its comparable form.

    Scanned index lines carry the run-on marks the printers used for a repeated
    head, and the OCR reads them as text (", >, +, . and a guillemet all occur).
    Stripping them is what lets the same head in two volumes be seen as one."""
    h = _LEADING_JUNK.sub("", (headword or "").strip())
    return _WS.sub(" ", h.strip(" .,;:'\"[]()"))


def head_shape_reason(head: str) -> str | None:
    """Why this string cannot be a subject term, judged on the string alone.

    Returns None if nothing in its shape rules it out. Kept separate from the
    corpus tests so a rejection can always be named to a reviewer."""
    from etl.forenames import ALL_FORENAMES_LC
    k = head.lower()
    words = k.split()
    if not words:
        return "empty"
    if len(k) < 4 or not _CLEAN.fullmatch(k):
        return "not a clean string"
    # Shape before debris, so a rejection names the interesting reason: "John de
    # Warenne" is a person, not a string with a short word in it.
    if words[0] in ALL_FORENAMES_LC:
        return "person shaped"
    if k.startswith(_HONORIFICS) or k.endswith((" son of", " fitz", " atte")):
        return "person shaped"
    if words[0] in GRAMMAR_WORDS or words[-1] in GRAMMAR_WORDS:
        return "torn fragment"
    for w in words:
        if len(w) < 3 or not _VOWELS & set(w) or _TRIPLE.search(w):
            return "not a clean string"   # 'ee eae', 'pe ee', 'ss'
    return None


def display_form(forms: collections.Counter) -> str | None:
    """The spelling to show a reader: the one the volumes print most often,
    ignoring the ones the scan shouted.

    A head is often read twice, once cleanly and once from a bad column
    ("Accounts" and "ACcOUNtS", "Furs" and "FURS"), and the shouted reading is
    debris either way. Returns None when EVERY reading is shouted, which is
    itself the finding: 'ALAS' is printed twice and never once as a word."""
    ranked = sorted(forms.items(), key=lambda kv: (-kv[1], kv[0]))
    for form, _n in ranked:
        # A capital anywhere but the first letter of a word: 'ALAS', but also
        # the half-shouted 'ACcOUNtS' a slipping column produces.
        if not any(c.isupper() for w in form.split() for c in w[1:]):
            return form
    return None


def index_heads(conn: sqlite3.Connection) -> dict:
    """Every printed-index headword, normalized, with what the indexes say
    about it: which volumes print it, how many records, how it is spelled, how
    often the editors qualified it with a COUNTY (which is their own way of
    saying "this is a place"), and its page references."""
    heads: dict[str, dict] = {}
    for vol, head, county, refs in conn.execute(
            "SELECT volume_ia_id, headword, county, page_refs FROM printed_index"):
        surface = normalize_head(head)
        k = surface.lower()
        if not k:
            continue
        h = heads.get(k)
        if h is None:
            h = heads[k] = {"forms": collections.Counter(), "volumes": set(),
                            "records": 0, "county_records": 0, "refs": []}
        h["forms"][surface] += 1
        h["volumes"].add(vol)
        h["records"] += 1
        if (county or "").strip():
            h["county_records"] += 1
        if refs and refs not in ("[]",):
            h["refs"].append((vol, refs))
    return heads


def _excluded_names(conn: sqlite3.Connection) -> tuple[set, set, set, set]:
    """The four things a head can be instead of a subject, taken from the
    corpus rather than from a list we wrote: a surname our own extraction
    already recognised, a place in the gazetteer, a county the editors named,
    or a forename the index parser split out."""
    surnames = {(r[0] or "").strip().lower() for r in conn.execute(
        "SELECT surname FROM persons WHERE COALESCE(surname,'') <> ''")}
    places = {fold_name(r[0]) for r in conn.execute(
        "SELECT canonical_name FROM locations")}
    if table_exists(conn, "location_variants"):
        places |= {fold_name(r[0]) for r in conn.execute(
            "SELECT variant_name FROM location_variants")}
    counties = {(r[0] or "").strip().lower() for r in conn.execute(
        "SELECT DISTINCT county FROM printed_index"
        " WHERE COALESCE(county,'') <> ''")}
    forenames = collections.Counter(
        (r[0] or "").strip().lower() for r in conn.execute(
            "SELECT forename FROM printed_index"
            " WHERE COALESCE(forename,'') <> ''"))
    # Once is a misparse; three times is how the editors spell a given name.
    return surnames, places, counties, {f for f, n in forenames.items() if n >= 3}


def case_counts(conn: sqlite3.Connection, words: set) -> dict:
    """For each requested word, how often the calendar prints it lower-case and
    how often capitalised mid-sentence.

    One pass over every entry, which is the expensive part of this module (about
    a minute on the full corpus) and the reason the caller narrows `words` to
    the heads it is actually asking about."""
    wanted = {w for w in words if w}
    low: collections.Counter = collections.Counter()
    cap: collections.Counter = collections.Counter()
    for (text,) in conn.execute("SELECT entry_text FROM entries"):
        if not text:
            continue
        for m in _WORD.finditer(text):
            w = m.group(0)
            key = w.lower()
            if key not in wanted:
                continue
            if w[0].islower():
                low[key] += 1
            elif not (m.start() == 0
                      or _SENTENCE_END.search(text[max(0, m.start() - 2):m.start()])):
                cap[key] += 1
    return {w: (low[w], cap[w]) for w in wanted}


def lowercase_share(counts: tuple[int, int]) -> tuple[float | None, int]:
    """(share printed lower-case, total occurrences). None when never seen."""
    low, cap = counts
    total = low + cap
    return (low / total if total else None), total


def extract_terms(conn: sqlite3.Connection, min_uses: int = MIN_CORPUS_USES
                  ) -> tuple[dict, dict, collections.Counter]:
    """(settled terms, contested terms, why heads were refused).

    Every gate is a named test a reviewer can check by hand, applied cheapest
    first so the one costly pass (case_counts) runs over the survivors only.

    CONTESTED is the surname collision and only that: a head our own extraction
    reads as a family name, which passed every other test including the
    calendar's case. Those are not returned as vocabulary, because the caller
    has to weigh them against the editors' page references first; see
    ``vocabulary``, which is the door most callers want.

    `min_uses` is how often the calendar must say a word before its case is
    evidence of anything; a slice of the corpus needs a smaller figure than
    the whole."""
    heads = index_heads(conn)
    surnames, places, counties, forenames = _excluded_names(conn)
    rejected: collections.Counter = collections.Counter()
    shortlist: dict[str, dict] = {}
    disputed: dict[str, dict] = {}
    for k, h in heads.items():
        if len(h["volumes"]) < MIN_VOLUMES:
            rejected["printed by one volume only"] += 1
            continue
        shape = head_shape_reason(k)
        if shape:
            rejected[shape] += 1
            continue
        if h["county_records"]:
            rejected["the editors gave it a county"] += 1
            continue
        if fold_name(k) in places:
            rejected["in the gazetteer"] += 1
            continue
        if k in counties:
            rejected["a county name"] += 1
            continue
        if k in forenames:
            rejected["a forename the index splits out"] += 1
            continue
        term = display_form(h["forms"])
        if term is None:
            rejected["every reading of it is shouted"] += 1
            continue
        # The surname collision goes last, so a head refused for it has already
        # passed every cheaper test and is worth putting to the editors.
        row = dict(h, term=term)
        if k in surnames or k.split()[0] in surnames:
            disputed[k] = row
        else:
            shortlist[k] = row
    both = dict(shortlist)
    both.update(disputed)
    content = {w for k in both for w in k.split() if w not in GRAMMAR_WORDS}
    counts = case_counts(conn, content)
    terms, contested = {}, {}
    for k, h in both.items():
        words = [w for w in k.split() if w not in GRAMMAR_WORDS]
        shares = [lowercase_share(counts.get(w, (0, 0))) for w in words]
        if not shares or any(s is None or n < min_uses for s, n in shares):
            rejected["the calendar rarely says the word"] += 1
            continue
        share = min(s for s, _ in shares)
        if share < MIN_LOWERCASE_SHARE:
            rejected["the calendar capitalises it, so it names something"] += 1
            continue
        # `uses` is the thinnest evidence any word of the head rests on, which
        # is what decides whether the case test here means much (see
        # MIN_SURE_USES and ``confidence``).
        settled = terms if k in shortlist else contested
        settled[k] = dict(h, lowercase_share=share,
                          uses=min(n for _, n in shares))
    return terms, contested, rejected


# ---------------------------------------------------------------------------
# Evidence: what the editors' page references say about a term, and where the
# corpus uses the word in volumes whose index never did.
# ---------------------------------------------------------------------------

def candidate_entries(conn: sqlite3.Connection, term: str) -> set:
    """Entry ids the full-text index offers for a term. CANDIDATES only.

    Its porter stemmer reaches past the word asked for, which is useful as a
    net and useless as an answer: "Herrings" comes back with 34,030 entries
    here and 451 of them say the word. Always sieve the result through
    ``says_term``; ``entries_using`` does both."""
    if table_exists(conn, "entries_fts"):
        try:
            return {r[0] for r in conn.execute(
                "SELECT rowid FROM entries_fts WHERE entries_fts MATCH ?",
                ('"' + term.replace('"', "") + '"',))}
        except sqlite3.OperationalError:
            pass                          # a phrase FTS5 will not parse
    return {r[0] for r in conn.execute(
        "SELECT id FROM entries WHERE lower(entry_text) LIKE ?",
        (f"%{term.lower()}%",))}


def says_term(text: str, tokens: tuple) -> bool:
    """Whether an entry says the term: those words, in that order, whole, with
    a plural folded either way and nothing else forgiven."""
    words = [singular(w) for w in _WORD.findall((text or "").lower())]
    n = len(tokens)
    return any(tuple(words[i:i + n]) == tokens
               for i in range(len(words) - n + 1)) if n else False


def entries_using(conn: sqlite3.Connection, term: str) -> set:
    """Entry ids that actually say the term: the full-text index for reach,
    then the literal test for truth. The single-term door; ``corpus_reach``
    is the same test done once for a whole vocabulary."""
    tokens = term_tokens(term)
    if not tokens:
        return set()
    ids = sorted(candidate_entries(conn, term))
    out = set()
    for start in range(0, len(ids), 900):        # SQLite's parameter ceiling
        chunk = ids[start:start + 900]
        marks = ",".join("?" * len(chunk))
        for eid, text in conn.execute(
                f"SELECT id, entry_text FROM entries WHERE id IN ({marks})",
                chunk):
            if says_term(text, tokens):
                out.add(eid)
    return out


def corpus_reach(conn: sqlite3.Connection, terms: dict, cited: dict | None = None,
                 examples: int = 3, collect: set | None = None,
                 keep_entries=()) -> dict:
    """Which entries actually say each term, counted once over the corpus.

    One pass, because the alternative is one query per term and the full-text
    index cannot answer the question anyway (see ``candidate_entries``). Per
    term it returns the entries that say it, the scanned volumes that say it
    with their entry counts, the pages they sit on, and up to `examples` entry
    ids taken from the pages the editors themselves cited, which are the rows
    a reviewer should read first.

    `cited` is {term key -> {volume -> pages the index cites}}; without it the
    examples are simply the first entries found. `collect`, if given, is filled
    with every entry any term reaches. `keep_entries` names the terms whose
    full entry-id set to hold on to, for callers comparing terms against each
    other; holding all of them costs hundreds of megabytes, so it is asked for
    and not assumed."""
    by_tokens: dict[tuple, list] = {}
    for key in terms:
        toks = term_tokens(key)
        if toks:
            by_tokens.setdefault(toks, []).append(key)
    singles = {t[0]: keys for t, keys in by_tokens.items() if len(t) == 1}
    phrases = {t: keys for t, keys in by_tokens.items() if len(t) > 1}
    sizes = sorted({len(t) for t in phrases})
    hold = set(keep_entries)
    reach = {k: {"entries": 0, "volumes": collections.Counter(),
                 "pages": {}, "examples": [],
                 "entry_ids": set() if k in hold else None} for k in terms}
    fold: dict[str, str] = {}                    # a token folded once, not 36M
    for eid, text, code, page in conn.execute(
            "SELECT e.id, e.entry_text, v.volume_code, e.page_number"
            " FROM entries e JOIN volumes v ON v.id = e.volume_id"):
        if not text:
            continue
        words = []
        for m in _WORD.finditer(text):
            w = m.group(0).lower()
            s = fold.get(w)
            if s is None:
                s = fold[w] = singular(w)
            words.append(s)
        hit: set = set()
        for w in words:
            keys = singles.get(w)
            if keys:
                hit.update(keys)
        for n in sizes:
            for i in range(len(words) - n + 1):
                keys = phrases.get(tuple(words[i:i + n]))
                if keys:
                    hit.update(keys)
        if not hit:
            continue
        if collect is not None:
            collect.add(eid)
        vol = code.split("/ia_", 1)[1] if "/ia_" in code else code
        for k in hit:
            r = reach[k]
            r["entries"] += 1
            r["volumes"][vol] += 1
            if page is not None:
                r["pages"].setdefault(vol, set()).add(page)
            if r["entry_ids"] is not None:
                r["entry_ids"].add(eid)
            if len(r["examples"]) < examples and (
                    cited is None
                    or page in cited.get(k, {}).get(vol, ())):
                r["examples"].append(eid)
    return reach


def volume_pages(conn: sqlite3.Connection) -> tuple[dict, dict]:
    """(volume ia id -> printed page -> [entry ids], entry id -> (volume, page)).

    Only volumes whose entries came from a scan carry an ia id, and only those
    can be lined up with a printed index."""
    pages: dict[str, dict] = {}
    where: dict[int, tuple] = {}
    for code, eid, page in conn.execute(
            "SELECT v.volume_code, e.id, e.page_number FROM entries e"
            " JOIN volumes v ON v.id = e.volume_id"
            " WHERE v.volume_code LIKE '%/ia_%'"):
        ia = code.split("/ia_", 1)[1]
        where[eid] = (ia, page)
        if page is not None:
            pages.setdefault(ia, {}).setdefault(page, []).append(eid)
    return pages, where


def cited_pages(conn: sqlite3.Connection, terms: dict, pages: dict | None = None
                ) -> dict:
    """{term -> volume -> the printed pages that volume's index cites for it}.

    Only pages we actually hold entries for: an index citing p.412 of a volume
    whose scan stopped at p.400 is telling us nothing we can check."""
    if pages is None:
        pages, _where = volume_pages(conn)
    out: dict[str, dict] = {}
    for term, facts in terms.items():
        cited: dict[str, set] = {}
        for vol, refs in facts["refs"]:
            try:
                cited.setdefault(vol, set()).update(
                    p for p in json.loads(refs or "[]") if p in pages.get(vol, {}))
            except (ValueError, TypeError):
                continue                  # a page-ref list the scan mangled
        out[term] = cited
    return out


def term_evidence(conn: sqlite3.Connection, terms: dict, examples: int = 3,
                  collect: set | None = None, reach: dict | None = None) -> dict:
    """Per term: whether the pages the editors cited bear it out, and which
    volumes use the word without ever having indexed it.

    The corroboration is a lift, not a raw hit rate, and it has to be. A
    printed page holds about seven entries, so a page reference can never
    pin one; and a word as common as 'manors' is on most pages anyway. What
    distinguishes a real term is that the CITED pages carry it far more often
    than the same volumes' other pages do. 'fifteenth' scores 73x, 'mortmain'
    15x, OCR debris like 'harrow' scores 0.

    Lift is low for ubiquitous words by construction, so a low score is not a
    verdict that the term is unreal. It is reported, never used to discard.

    `collect`, if given, is filled with every entry id any term reaches, so a
    caller wanting that total does not pay for a second pass. `reach` lets a
    caller that has already scanned the corpus hand the result in."""
    pages, _where = volume_pages(conn)
    cited_by_term = cited_pages(conn, terms, pages)
    if reach is None:
        reach = corpus_reach(conn, terms, cited=cited_by_term,
                             examples=examples, collect=collect)
    elif collect is not None:
        raise ValueError("collect needs the scan; pass reach or collect, not both")
    slugs = {}
    out = {}
    for term, facts in terms.items():
        r = reach[term]
        cited = cited_by_term[term]
        # The volume comparison can only run where there is a printed index to
        # compare against, so it is confined to the scanned volumes; the entry
        # count is the whole corpus, because that is what a tag would reach.
        used_in = {v: n for v, n in r["volumes"].items() if v in pages}
        hit_pages = r["pages"]
        n_cited = sum(len(p) for p in cited.values())
        agree = sum(len(cited[v] & hit_pages.get(v, set())) for v in cited)
        pool = sum(len(pages[v]) for v in cited if v in pages)
        baseline = (sum(len(hit_pages.get(v, set()) & set(pages[v]))
                        for v in cited if v in pages) / pool) if pool else 0.0
        precision = (agree / n_cited) if n_cited else 0.0
        gap_volumes = set(used_in) - set(facts["volumes"])
        for eid in r["examples"]:
            slugs.setdefault(eid, None)
        out[term] = {
            "term": facts["term"], "index_volumes": len(facts["volumes"]),
            "index_records": facts["records"],
            "lowercase_share": facts["lowercase_share"],
            "uses": facts.get("uses", 0),
            "contested": bool(facts.get("contested")),
            "cited_pages": n_cited, "cited_pages_agreeing": agree,
            "page_precision": precision, "page_baseline": baseline,
            "page_lift": (precision / baseline) if baseline else 0.0,
            "corpus_entries": r["entries"],
            "indexed_volume_entries": sum(used_in.values()),
            "corpus_volumes": len(used_in),
            "gap_volumes": len(gap_volumes),
            "gap_entries": sum(used_in[v] for v in gap_volumes),
            "example_entry_ids": list(r["examples"]),
        }
    if slugs:
        marks = ",".join("?" * len(slugs))
        for eid, slug in conn.execute(
                f"SELECT id, slug FROM entries WHERE id IN ({marks})",
                tuple(slugs)):
            slugs[eid] = slug
    for row in out.values():
        row["example_entries"] = [slugs.get(e) or str(e)
                                  for e in row.pop("example_entry_ids")]
    return out


# How far the page references can be trusted for a given term, in the
# reviewer's words rather than a number.
def evidence_grade(row: dict, min_pages: int = MIN_CITED_PAGES,
                   min_lift: float = MIN_LIFT) -> str:
    if not row["cited_pages"]:
        return "no page refs survived the index scan"
    if row["cited_pages"] < min_pages:
        return "too few cited pages to test"
    if row["page_lift"] >= min_lift:
        return "cited pages bear it out"
    if row["page_lift"] < 1:
        return "cited pages contradict it"
    return "the word is too common for the page refs to single it out"


def confidence(row: dict) -> str:
    """How far the evidence for a term goes, in the three-level evidence
    language this project speaks everywhere else (docs/DESIGN_DIRECTION.md,
    and the same words the schema puts on entries.date_confidence):

      exact       stated in the source. The editors' own page references bear
                  the term out, which is the strongest thing available short of
                  a human reading it.
      inferred    machine-matched with evidence, unconfirmed. The calendar says
                  the word often and says it lower-case, but the page refs
                  cannot single it out (usually because the word is common).
      uncertain   flagged, needs a human. Either the cited pages contradict the
                  term, or the case test rests on fewer than MIN_SURE_USES
                  occurrences, which is a fair guess and not a finding.

    Separate from `status` in the decision files, which records what a HUMAN
    decided. A row can be, and at first every row is, status=proposed with a
    confidence of exact: strong evidence nobody has ruled on yet."""
    grade = evidence_grade(row)
    if grade == "cited pages bear it out":
        return "exact"
    if grade == "cited pages contradict it":
        return "uncertain"
    if row.get("uses", 0) < MIN_SURE_USES or not row["corpus_entries"]:
        return "uncertain"
    return "inferred"


def vocabulary(conn: sqlite3.Connection, min_uses: int = MIN_CORPUS_USES,
               examples: int = 3, keep_entries: bool = False
               ) -> tuple[dict, dict, collections.Counter]:
    """(terms, their evidence, why heads were refused). The whole gate.

    Two stages, because one of the gates can only be settled by evidence the
    corpus scan produces. Stage one is ``extract_terms``; stage two puts the
    heads our surname list refused, and only those, to the editors' own page
    references, and admits the ones they bear out. Both stages share the single
    corpus pass, so a contested head costs nothing extra to test.

    This is the door: a caller wanting the vocabulary should ask here rather
    than for ``extract_terms``, which hands back an unsettled middle. Each
    term's `reach` is attached, so a caller counting entries does not scan
    twice."""
    terms, contested, rejected = extract_terms(conn, min_uses)
    both = {k: dict(v, contested=k in contested)
            for d in (terms, contested) for k, v in d.items()}
    reach = corpus_reach(conn, both, cited=cited_pages(conn, both),
                         examples=examples,
                         keep_entries=both if keep_entries else ())
    evidence = term_evidence(conn, both, examples=examples, reach=reach)
    kept = {}
    for k, facts in both.items():
        if k in contested and evidence_grade(evidence[k]) != "cited pages bear it out":
            rejected["our own extraction reads it as a surname"] += 1
            continue
        kept[k] = dict(facts, reach=reach[k])
    return kept, {k: evidence[k] for k in kept}, rejected


# ---------------------------------------------------------------------------
# Unevenness: the same vocabulary held up against each volume's own index
# ---------------------------------------------------------------------------

def volume_unevenness(conn: sqlite3.Connection, terms: dict) -> list:
    """Per scanned volume: how much of the shared vocabulary its entries use,
    how much of that its own editor filed, and what the difference costs.

    This is the measurement behind the module's claim that the unevenness is
    not about the entries. A volume whose entries discuss 517 of the shared
    terms and whose index files 7 of them is not a volume about fewer things,
    and its readers pay for that in every subject search.

    What it does NOT establish is WHOSE thinness it is. Two Patent Rolls
    volumes sit at 7 and 51 filed terms, and this cannot tell an editor who
    indexed lightly from an index whose pages our own scan read badly. Both
    produce the same row. The remedy is the same either way, which is why the
    distinction is reported rather than resolved: apply the shared vocabulary
    to every volume alike.

    `terms` must carry a `reach` (from ``vocabulary``), because the counts are
    per volume and only the corpus scan has them."""
    rows = []
    sizes = {}
    for code, n in conn.execute(
            "SELECT v.volume_code, COUNT(*) FROM entries e"
            " JOIN volumes v ON v.id = e.volume_id GROUP BY v.volume_code"):
        sizes[code.split("/ia_", 1)[1] if "/ia_" in code else code] = n
    indexed: dict[str, set] = {}
    used: dict[str, set] = {}
    used_entries: dict[str, collections.Counter] = {}
    for key, facts in terms.items():
        for vol in facts["volumes"]:
            indexed.setdefault(vol, set()).add(key)
        for vol, n in facts["reach"]["volumes"].items():
            used.setdefault(vol, set()).add(key)
            used_entries.setdefault(vol, collections.Counter())[key] = n
    for vol in sorted(set(indexed) | set(used)):
        u, i = used.get(vol, set()), indexed.get(vol, set())
        gap = u - i
        counts = used_entries.get(vol, {})
        rows.append({
            "volume": vol, "entries": sizes.get(vol, 0),
            "has_printed_index": bool(i),
            "terms_used": len(u), "terms_indexed": len(i & u),
            "terms_indexed_all": len(i), "terms_in_gap": len(gap),
            # Tags, not entries: an entry using three gap terms counts three
            # times here, because the per-term counts are all the scan keeps.
            # It ranks volumes correctly and must not be read as a headcount.
            "tags_in_gap": sum(counts[k] for k in gap if k in counts),
            "share_indexed": (len(i & u) / len(u)) if u else 0.0,
        })
    return rows


def index_depth(row: dict, median_share: float) -> str:
    """What a volume's index does with the vocabulary its entries use, in
    words. Measured against the corpus median rather than an ideal, because
    no volume indexes everything and the question is only whether THIS editor
    was as thorough as the rest."""
    if not row["has_printed_index"]:
        return "no printed index in the corpus"
    if not row["terms_used"]:
        return "its entries use none of the shared vocabulary"
    if row["share_indexed"] >= median_share:
        return "its index keeps pace with the corpus"
    if row["share_indexed"] >= median_share / 2:
        return "its index files less than the corpus habit"
    return "its index files almost none of what its entries discuss"


# ---------------------------------------------------------------------------
# The measurement report
# ---------------------------------------------------------------------------

def measure(conn: sqlite3.Connection, min_uses: int = MIN_CORPUS_USES) -> dict:
    """Everything the report prints, as data, so it can be asserted on."""
    conn.row_factory = sqlite3.Row
    heads = index_heads(conn)
    by_type = {r[0]: r[1] for r in conn.execute(
        "SELECT entry_type, COUNT(*) FROM printed_index GROUP BY entry_type")}
    pages, _where = volume_pages(conn)
    per_page = [len(e) for vol in pages.values() for e in vol.values()]
    current = conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT subject), COUNT(DISTINCT entry_id)"
        " FROM entry_subjects").fetchone() if table_exists(
            conn, "entry_subjects") else (0, 0, 0)
    per_volume = [r[0] for r in conn.execute(
        "SELECT COUNT(DISTINCT s.subject) FROM entry_subjects s"
        " JOIN entries e ON e.id = s.entry_id GROUP BY e.volume_id")] \
        if table_exists(conn, "entry_subjects") else []
    terms, evidence, rejected = vocabulary(conn, min_uses, keep_entries=True)
    tagged: set = set()
    for facts in terms.values():
        tagged |= facts["reach"]["entry_ids"]
    grades: collections.Counter = collections.Counter(
        evidence_grade(r) for r in evidence.values())
    tiers: collections.Counter = collections.Counter(
        confidence(r) for r in evidence.values())
    uneven = volume_unevenness(conn, terms)
    with_index = [r for r in uneven if r["has_printed_index"] and r["terms_used"]]
    median_share = (statistics.median(r["share_indexed"] for r in with_index)
                    if with_index else 0.0)
    for r in uneven:
        r["depth"] = index_depth(r, median_share)
    known = {(r[0] or "").strip().lower() for r in conn.execute(
        "SELECT DISTINCT subject FROM entry_subjects")} if table_exists(
            conn, "entry_subjects") else set()
    unclassified = _unclassified(conn)
    return {
        "index_records": sum(by_type.values()),
        "index_types": by_type,
        "index_volumes": len({v for h in heads.values() for v in h["volumes"]}),
        "distinct_heads": len(heads),
        "heads_in_two_volumes": sum(1 for h in heads.values()
                                    if len(h["volumes"]) >= MIN_VOLUMES),
        "entries_per_printed_page": (statistics.median(per_page)
                                     if per_page else 0),
        "current_pairs": current[0], "current_subjects": current[1],
        "current_entries": current[2],
        "current_subjects_per_volume": (statistics.median(per_volume)
                                        if per_volume else 0),
        "current_subjects_per_volume_max": max(per_volume) if per_volume else 0,
        "terms": len(terms),
        "terms_new": len({t for t in terms} - known),
        "terms_contested": sum(1 for f in terms.values() if f.get("contested")),
        "rejected": rejected,
        "grades": grades,
        "tiers": tiers,
        "gap_volume_terms": sum(r["gap_volumes"] for r in evidence.values()),
        "gap_entries": sum(r["gap_entries"] for r in evidence.values()),
        "tagged_entries": len(tagged),
        "unclassified_reached": len(tagged & unclassified),
        "unclassified": len(unclassified),
        "median_share_indexed": median_share,
        "unevenness": uneven,
        "evidence": evidence,
    }


def _unclassified(conn: sqlite3.Connection) -> set:
    """The entries whose act type could not be read from a formula.

    A different axis from a subject tag, and named here rather than conflated
    with it: primary_type='other' means etl/itemtypes.py found no act formula,
    not that the entry is about nothing. It is reported because it is the
    population a subject vocabulary is most wanted for."""
    if "primary_type" not in {r[1] for r in conn.execute(
            "PRAGMA table_info(entries)")}:
        return set()
    return {r[0] for r in conn.execute(
        "SELECT id FROM entries WHERE primary_type = 'other'")}


def print_report(m: dict, show: int = 25, out=sys.stdout) -> None:
    p = lambda *a: print(*a, file=out)                              # noqa: E731
    p(f"printed index: {m['index_records']:,} records across"
      f" {m['index_volumes']} volumes")
    p("  the parser's own entry_type: "
      + ", ".join(f"{k} {v:,}" for k, v in sorted(m["index_types"].items(),
                                                  key=lambda kv: -kv[1])))
    p(f"  distinct headwords: {m['distinct_heads']:,};"
      f" printed by 2+ volumes: {m['heads_in_two_volumes']:,}")
    p("")
    p("what entry_subjects carries today")
    p(f"  {m['current_pairs']:,} tags, {m['current_subjects']:,} distinct"
      f" subjects, {m['current_entries']:,} entries")
    p(f"  per volume: median {m['current_subjects_per_volume']:.0f} distinct"
      f" subjects, most in one volume {m['current_subjects_per_volume_max']:,}")
    p(f"  a printed page holds a median of {m['entries_per_printed_page']:.0f}"
      " entries, so a page-level tag is right for about one in that many")
    p("")
    p(f"gated subject vocabulary: {m['terms']:,} terms"
      f" ({m['terms_new']:,} of them absent from entry_subjects today,"
      f" {m['terms_contested']:,} of them heads our surname list refused and"
      " the editors' page refs put back)")
    for why, n in m["rejected"].most_common():
        p(f"  refused {n:>8,}  {why}")
    p("  page evidence:")
    for grade, n in m["grades"].most_common():
        p(f"    {n:>5,}  {grade}")
    p("  how far the evidence goes:")
    for tier in ("exact", "inferred", "uncertain"):
        p(f"    {m['tiers'][tier]:>5,}  {tier}")
    p("")
    p("unevenness (the editors indexed a term in some volumes and not others)")
    p(f"  {m['gap_volume_terms']:,} volume/term pairs where a volume's entries"
      " use a term its own index never files")
    p(f"  {m['gap_entries']:,} entries sit in those gaps")
    p(f"  applying every term by text match would tag"
      f" {m['tagged_entries']:,} entries, against {m['current_entries']:,} now")
    p(f"  of the {m['unclassified']:,} entries whose act type could not be read"
      f" from a formula, {m['unclassified_reached']:,} would gain a subject")
    uneven = m["unevenness"]
    if uneven:
        by_depth: collections.Counter = collections.Counter(
            r["depth"] for r in uneven)
        p("")
        p(f"  a volume's index files a median"
          f" {m['median_share_indexed'] * 100:.0f}% of the shared terms its own"
          " entries use. Per volume:")
        for depth, n in by_depth.most_common():
            p(f"    {n:>5}  {depth}")
    if show:
        head = (f"  {'term':<26}{'idx vols':>9}{'uses':>6}{'gap':>5}"
                f"{'entries':>9}{'cited':>7}{'lift':>7}")
        line = lambda r: (                                          # noqa: E731
            f"  {r['term'][:25]:<26}{r['index_volumes']:>9}"
            f"{r['corpus_volumes']:>6}{r['gap_volumes']:>5}"
            f"{r['gap_entries']:>9,}{r['cited_pages']:>7}"
            + (f"{r['page_lift']:>7.1f}" if r["cited_pages"] else f"{'-':>7}"))
        rows = list(m["evidence"].values())
        p("")
        p(f"widest gaps, top {show}")
        p(head)
        for r in sorted(rows, key=lambda r: -r["gap_entries"])[:show]:
            p(line(r))
        p("")
        p(f"best corroborated by the editors' own page refs, top {show}")
        p(head)
        for r in sorted((r for r in rows if r["cited_pages"] >= MIN_CITED_PAGES),
                        key=lambda r: -r["page_lift"])[:show]:
            p(line(r))


def print_unevenness(m: dict, show: int = 25, out=sys.stdout) -> None:
    """The volumes whose readers lose most to their own editor's habits.

    Ranked by what is at stake and not by the thinnest share, because the
    thinnest shares belong to volumes whose index we hold and whose entries we
    do not: nothing can be done for them and they are not the work."""
    p = lambda *a: print(*a, file=out)                               # noqa: E731
    rows = [r for r in m["unevenness"]
            if r["has_printed_index"] and r["tags_in_gap"]]
    p(f"{len(rows)} volumes have both a printed index and entries using the"
      " shared vocabulary. Most left out by their own index first:")
    p(f"  {'volume':<40}{'entries':>9}{'used':>7}{'filed':>7}{'gap':>7}"
      f"{'tags':>9}   {'what its index does'}")
    for r in sorted(rows, key=lambda r: -r["tags_in_gap"])[:show]:
        p(f"  {r['volume'][:39]:<40}{r['entries']:>9,}{r['terms_used']:>7}"
          f"{r['terms_indexed']:>7}{r['terms_in_gap']:>7}"
          f"{r['tags_in_gap']:>9,}   {r['depth']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.subjectvocab", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--terms", type=int, default=25,
                    help="how many of the widest gaps to list")
    ap.add_argument("--volumes", type=int, default=0,
                    help="list the thinnest-indexed volumes, worst first")
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    m = measure(conn)
    print_report(m, args.terms)
    if args.volumes:
        print("")
        print_unevenness(m, args.volumes)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
