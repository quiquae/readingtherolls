"""Religious houses as things, not as somebody's surname.

The calendars name a house on every other page: "the abbot of Reading", "the
prior and convent of Christ Church, Canterbury", "the master and brethren of
the hospital of St. Leonard, York". The corpus currently reads all of
that as a person with an odd name. This pass makes the house itself a first
class object: a name, a kind (abbey / priory / hospital / friary / ...), a
county, the place it stands at, the entries that mention it, and its order
WHERE THE TEXT SAYS SO.

Three sources, in the project's order of trust:

1. **The printed General Index is the first authority.** Where the editors
   filed a house under its own headword ("Lenton priory, co. Notts";
   "Godstow nunnery [co. Oxford]") that headword owns the spelling, the kind
   and the county, and this pass never overrules it.
2. **The entry text** supplies the rest: every "<office|institution> of
   <Name>" mention, counted over the whole corpus, which is the only measure
   of how much a house actually matters in these rolls.
3. **The locations table** ties a house to a place. A house name resolves
   through the SAME fold index the place linker uses (etl.locations
   .location_index), so "Abyndon" reaches Abingdon by a variant the corpus
   already records and nothing new is invented here.

The order is attached only when an order word stands in the same sentence as
the mention. The orders are a closed historical set (the religious orders in
England between 1216 and 1509 are finite and known), so enumerating the words
the calendars use for them is legitimate; what is NOT legitimate is inferring
Cistercian from a house's name or its neighbours, and this pass never does. A
house with no order word beside it in any entry gets no order, and says so.

Output is a PROPOSAL, never an application: ``data/aalt/religious_houses.csv``
with status/decided_by columns, machine rows at status=proposed, and every
existing row preserved value for value. Nothing here writes to the corpus.

Usage:
    python3 -m etl.houses data/rolls_ocr_demo.db             # measure + propose
    python3 -m etl.houses data/rolls_ocr_demo.db --verify 40 # read the evidence
"""

from __future__ import annotations

import argparse
import re
import sqlite3
from collections import Counter, defaultdict

from etl import counties
from etl.db import connect as db_connect
from etl.forenames import ALL_FORENAMES_LC
from etl.io import log, upsert_decision_csv
from etl.locations import location_index
from etl.phonetic import skeleton
from etl.textnorm import collapse_ws, fold_name, slugify

HOUSES_CSV = "data/aalt/religious_houses.csv"
DECIDED_BY = "claude-opus-5"

# `key` is the row's identity and the first column: two houses can share a
# printed headword ("St. Augustine's abbey" is both Canterbury and Bristol),
# so the name alone cannot key the file.
FIELDS = ["key", "name", "index_name", "kind", "order", "county", "place",
          "place_slug", "place_confidence", "mentions", "entries",
          "first_year", "last_year",
          "titles", "index_volumes", "confidence", "evidence",
          "example_entries", "spellings", "status", "decided_by", "note"]


# ---------------------------------------------------------------------------
# The grammar of a house mention
# ---------------------------------------------------------------------------
# A house is named after the office that heads it ("abbot of X") or after the
# building itself ("abbey of X"). Both forms name the SAME house, so both are
# collected and the kind is settled afterwards from what the corpus prefers.
HEAD_OFFICE = ("abbot", "abbess", "prior", "prioress")
HEAD_INSTITUTION = ("abbey", "priory", "monastery", "nunnery", "minster",
                    "preceptory", "commandery", "hospital", "friary")
# "the abbot AND CONVENT of", "the master and brethren of the hospital of":
# the corporate formulae that sit between the office and the name.
_CORPORATE = ("convent", "monks", "nuns", "canons", "canonesses", "brethren",
              "sisters", "chapter", "community", "brothers")

# The mendicant houses are named by their order, not by a superior ("the
# Friars Preachers of Oxford"), so they need their own head words.
_FRIAR_KINDS = (r"friars?\s+preachers?", r"friars?\s+minors?",
                r"friars?\s+hermits?", r"friars?\s+of\s+the\s+sack",
                r"carmelite\s+friars?", r"austin\s+friars?",
                r"black\s+friars?", r"grey\s+friars?", r"white\s+friars?",
                r"crutched\s+friars?", r"preaching\s+friars?", r"minoresses")

# One capitalised token. The trailing dot lets "St." and initials through;
# the brackets let the editors' own completions through, because the corpus
# prints "Eling[ham]" and "Totton[ess]" and cutting at the bracket loses the
# name the editors were supplying.
_TOK = r"[A-Z][A-Za-z'‘’ʼ\-\[\]]*\.?"
# Connectors allowed INSIDE a name. Each must be followed by a capitalised
# token, which is what keeps "Seleburn by service" and "Wircestre and the"
# out: the words after those connectors are lowercase.
_CONN = r"(?:of|on|upon|under|super|juxta|by|next|in|le|la|de|du|des|sur|the|and)"
NAME_PATTERN = (r"(?:St\.?\s+|SS\.?\s+|Saint\s+)?" + _TOK +
                r"(?:\s+(?:" + _CONN + r"\s+)?" + _TOK + r"){0,4}")
# etl.groups reads the same names out of the same prose, so the grammar and
# its cleaner have ONE owner here rather than a second copy over there.
_NAME = NAME_PATTERN
# "St. Mary's WITHOUT THE WALLS, Dublin": a closed locative bridge, so the
# place after it is still reachable as the comma tail.
_BRIDGE = (r"(?:\s*['‘’ʼ]s|\s+s)?"            # "St. Mary's" split by the scanner
           r"(?:\s+(?:without|within|outside|near|by|juxta|extra|beyond)"
           r"(?:\s+the)?(?:\s+(?:walls?|gates?|bar|bridge))?(?:\s+of)?)?")
_TAIL = r"(?P<tail>,\s+(?:the\s+)?" + _NAME + r")?"

# NOT case-insensitive as a whole: a name is recognised BY its capitals, and
# an IGNORECASE flag over the whole pattern quietly turns [A-Z] into [A-Za-z]
# and swallows the clause after the name ("Reading of a fair"). Only the head
# words and the connectors are case-folded, with scoped (?i:) groups.
_HEAD_RE = r"(?i:" + "|".join(HEAD_OFFICE + HEAD_INSTITUTION) + r")"
_CORP_RE = r"(?:\s+(?i:and)\s+(?:(?i:the)\s+)?(?i:" + "|".join(_CORPORATE) + r")\b)?"

MENTION_RE = re.compile(
    r"\b(?P<head>" + _HEAD_RE + r")(?P<plural>s)?\b" + _CORP_RE +
    r"\s+(?i:of)\s+(?P<name>" + _NAME + r")" + _BRIDGE + _TAIL)

FRIAR_RE = re.compile(
    r"\b(?P<head>(?i:" + "|".join(_FRIAR_KINDS) + r"))(?P<plural>)\s+"
    r"(?i:of|at|in)\s+(?P<name>" + _NAME + r")" + _BRIDGE + _TAIL)
# Where one house's clause ends and the next begins: an order word after the
# next head word belongs to that house, not to this one.
_NEXT_HEAD_RE = re.compile(
    r"\b(?i:" + "|".join(HEAD_OFFICE + HEAD_INSTITUTION) + r")s?\b")
# A third name after the tail means the commas were a list, not a qualifier.
_LIST_CONTINUES_RE = re.compile(r",\s+(?:the\s+)?[A-Z]")

# The head word decides the kind of thing; an office implies its institution.
KIND_OF_HEAD = {
    "abbot": "abbey", "abbess": "abbey", "abbey": "abbey",
    "prior": "priory", "prioress": "priory", "priory": "priory",
    "monastery": "abbey", "nunnery": "abbey", "minster": "minster",
    "preceptory": "preceptory", "commandery": "preceptory",
    "hospital": "hospital", "friary": "friary",
}

# Words that can never BEGIN a house name: articles, deictics, the order
# adjectives (an order is not a place) and bare human titles.
_STOP_HEAD = frozenset({
    "the", "a", "an", "that", "this", "his", "her", "their", "its", "said",
    "same", "which", "whom", "our", "aforesaid", "other", "such",
    "one", "two", "certain", "divers", "any", "no", "every", "each", "both",
    # NOT "all": the only capitalised "All" a house name can start with is a
    # dedication, and stripping it turned "the prior of All Saints without
    # the walls of Dublin" into a house called Saints.
    "cistercian", "benedictine", "augustinian", "cluniac", "carthusian",
    "premonstratensian", "gilbertine", "carmelite", "dominican",
    "franciscan", "trinitarian", "order", "orders", "house", "houses",
    "religion", "religious", "king", "queen", "pope", "brother", "sir",
    "master", "dom", "dame", "lady", "lord", "late", "new", "old", "of",
}) | frozenset(HEAD_INSTITUTION)   # "prior of the Hospital of St. John"
# Tokens that END a name wherever they stand: an order adjective or a roll
# formula after the name is the next clause, not part of the house.
_CUT_TOKENS = frozenset({
    "cistercian", "benedictine", "augustinian", "cluniac", "carthusian",
    "premonstratensian", "gilbertine", "carmelite", "dominican",
    "franciscan", "trinitarian", "order", "mandate", "request", "like",
    "grant", "licence", "license", "pardon", "protection", "presentation",
    "vacated", "memorandum", "witness", "witnesses", "brother", "brethren",
    "dated", "commission", "appointment", "inspeximus", "similar", "writ",
    "notification", "confirmation", "exemplification", "signification",
})
# A saint marker: the only thing that lets a forename stand inside a house
# name. Without it "Shaftebury, William Grendewell" reads as one house.
_SAINT_MARKERS = frozenset({"st", "ss", "s", "saint", "sancti", "sanctae",
                            "holy", "christ"})
_SENTENCE_CUT = re.compile(r"(?<!St)(?<!SS)(?<!Ss)(?<![A-Z])\.\s+(?=[A-Z])")
_POSSESSIVE = re.compile(r"['‘’ʼ]s\b|\s+s\b")


def clean_name(raw: str) -> str:
    """A matched run -> the house name, or "" if nothing survives.

    Cuts at the first sentence break, at the first forename that is not a
    dedication (a grantor, not a house) and at the first roll formula; then
    drops leading articles and trailing scanner debris."""
    s = collapse_ws((raw or "").replace("[", "").replace("]", "")
                    ).strip(" ,.;:")
    s = _SENTENCE_CUT.split(s)[0]
    out: list[str] = []
    prev = ""
    toks = s.split()
    for i, tok in enumerate(toks):
        low = tok.lower().strip(".,;:'‘’ʼ")
        if low in _CUT_TOKENS:
            break
        # "the abbeys of Oseneye and Seleby" is two houses. An "and" joins one
        # name only inside a dedication ("SS. Peter and Paul"), so it ends the
        # name unless a saint marker follows it.
        if low == "and" and (i + 1 >= len(toks) or
                             toks[i + 1].lower().rstrip(".")
                             not in _SAINT_MARKERS):
            break
        # A forename ends the name unless a saint marker introduces it. The
        # dedications share every name in the corpus, so "St. Mary" must
        # survive while "abbess of Shaftebury, William Grendewell" and "abbot
        # of Barlynges and Simon de Baumburgh" must not: the difference is
        # the "St." in front, and nothing else.
        if low in ALL_FORENAMES_LC and prev not in _SAINT_MARKERS:
            break
        out.append(tok)
        prev = low
    while out and out[-1].lower().rstrip(".") in {
            "of", "on", "in", "the", "and", "de", "le", "la", "by", "at",
            "st", "ss", "saint", "upon", "under", "next", "sur", "du", "des"}:
        out.pop()
    while out and out[0].lower().rstrip(".") in _STOP_HEAD:
        out.pop(0)
    # "of" belongs to a DEDICATION ("St. John of Jerusalem") and to the Isle
    # of Wight; in a place name it is the roll's own grammar running on ("the
    # bailiffs of the abbot of Hyde of Aulton" is Hyde Abbey's manor at
    # Alton, not a house called Hyde of Aulton).
    if out and out[0].lower().rstrip(".") not in _SAINT_MARKERS:
        for i, tok in enumerate(out):
            if tok.lower() == "of" and (i == 0 or out[i - 1].lower() != "isle"):
                out = out[:i]
                break
    while out and len(out[-1].strip(".'‘’ʼ")) <= 2 and \
            out[-1].lower().rstrip(".") not in ("st", "ss"):
        out.pop()
    # "The prior of Hereford Hereford." is a two-column list whose county
    # heading ran into the entry. No house is named X X.
    if len(out) == 2 and fold_name(out[0]) == fold_name(out[1]):
        out = out[:1]
    name = " ".join(out).strip(" ,.;:")
    if not re.search(r"[aeiouyAEIOUY]", name) or len(fold_name(name)) < 3:
        return ""
    if name.lower().rstrip(".") in _STOP_HEAD:
        return ""
    return name


def house_key(name: str) -> str:
    """The identity key for a house name: folded, possessives dropped.

    "St. Mary's, York", "St. Mary s, York" and "St Mary, York" are one house
    however the scanner set the apostrophe."""
    return fold_name(_POSSESSIVE.sub("", name or ""))


# ---------------------------------------------------------------------------
# Orders: attached only where the text names one
# ---------------------------------------------------------------------------
# A closed historical set. These are the religious orders present in England
# between 1216 and 1509 and the words the calendars use for them. The list is
# legitimate BECAUSE the set is closed and finite, and it is used only to
# recognise a word the editors printed, never to supply one they did not.
ORDER_WORDS = {
    "cistercian": "Cistercian", "citeaux": "Cistercian",
    "cisteaux": "Cistercian", "white monks": "Cistercian",
    "benedictine": "Benedictine", "st. benedict": "Benedictine",
    "st benedict": "Benedictine", "black monks": "Benedictine",
    "augustinian": "Augustinian", "st. augustine": "Augustinian",
    "st augustine": "Augustinian", "austin canons": "Augustinian",
    "black canons": "Augustinian",
    "cluniac": "Cluniac", "cluny": "Cluniac",
    "premonstratensian": "Premonstratensian",
    "premontre": "Premonstratensian", "white canons": "Premonstratensian",
    "carthusian": "Carthusian", "chartreuse": "Carthusian",
    # the scanner's spellings of Sempringham, all of them printed forms of
    # the one Gilbertine mother house
    "gilbertine": "Gilbertine", "sempringham": "Gilbertine",
    "sempyngham": "Gilbertine", "sempingham": "Gilbertine",
    "sempynghan": "Gilbertine", "sempyngeham": "Gilbertine",
    "grandmont": "Grandmontine", "grandimont": "Grandmontine",
    "tironensian": "Tironensian", "savigny": "Savigniac",
    "savignac": "Savigniac", "fontevrault": "Fontevraud",
    "fontevraud": "Fontevraud",
    "friars preachers": "Dominican", "friars preacher": "Dominican",
    "friar preachers": "Dominican", "preaching friars": "Dominican",
    "dominican": "Dominican", "black friars": "Dominican",
    "friars minors": "Franciscan", "friars minor": "Franciscan",
    "friar minor": "Franciscan", "franciscan": "Franciscan",
    "grey friars": "Franciscan",
    "minoresses": "Franciscan (Minoresses)",
    "st. clare": "Franciscan (Minoresses)",
    "carmelite": "Carmelite", "mount carmel": "Carmelite",
    "white friars": "Carmelite",
    "friars hermits": "Augustinian friars",
    "austin friars": "Augustinian friars",
    "trinitarian": "Trinitarian", "crutched friars": "Crutched friars",
    "friars of the sack": "Friars of the Sack",
    "templars": "Knights Templar", "templar": "Knights Templar",
    "knights templars": "Knights Templar",
    "hospitallers": "Knights Hospitaller",
    "hospitaller": "Knights Hospitaller",
    "st. john of jerusalem": "Knights Hospitaller",
    "st john of jerusalem": "Knights Hospitaller",
    "bonhommes": "Bonhommes", "bethlemite": "Bethlemite",
}
# What kind of house an order can possibly have run. An abbey is never
# Dominican and a friary is never Cistercian: the orders' own rules make this
# a hard historical constraint, not a heuristic, and it is what stops "the
# Friars Minors of Worcester" in the next clause from turning the Benedictine
# cathedral priory of Worcester Franciscan.
ORDER_KINDS = {
    "Dominican": {"friary"}, "Franciscan": {"friary"},
    "Franciscan (Minoresses)": {"friary", "abbey", "priory"},
    "Carmelite": {"friary"}, "Augustinian friars": {"friary"},
    "Crutched friars": {"friary"}, "Friars of the Sack": {"friary"},
    "Trinitarian": {"friary", "hospital", "priory"},
    "Knights Templar": {"preceptory", "hospital"},
    "Knights Hospitaller": {"preceptory", "hospital"},
    "Bethlemite": {"hospital", "friary"},
}
MONASTIC_KINDS = frozenset({"abbey", "priory", "minster", "hospital"})
# An order is asserted only on repeated, agreeing evidence. A plurality of
# three scattered words is how Westminster came out Dominican.
ORDER_MIN_OBSERVATIONS = 3
ORDER_MIN_SHARE = 2 / 3


def order_for(kind: str, observed: Counter) -> tuple:
    """-> (order, why). The order a house may be given, or "" with a reason.

    Three gates, all of them evidential: the order must be possible for this
    kind of house, it must have been seen at least ORDER_MIN_OBSERVATIONS
    times, and it must hold at least ORDER_MIN_SHARE of everything seen."""
    fit = Counter({o: n for o, n in observed.items()
                   if kind in ORDER_KINDS.get(o, MONASTIC_KINDS)})
    if not fit:
        return "", ("no order word beside this house anywhere" if not observed
                    else "the only order words beside it name orders that never"
                         " ran this kind of house")
    top, n = fit.most_common(1)[0]
    total = sum(fit.values())
    if n < ORDER_MIN_OBSERVATIONS:
        return "", f"{top} named beside it only {n} time(s), too few to assert"
    if n / total < ORDER_MIN_SHARE:
        return "", (f"the order words beside it disagree ("
                    + ", ".join(f"{o} x{c}" for o, c in fit.most_common(3))
                    + ")")
    return top, f"{top} named beside it {n} of {total} times"
_ORDER_RE = re.compile(
    r"(?<![A-Za-z])(" + "|".join(sorted((re.escape(w) for w in ORDER_WORDS),
                                        key=len, reverse=True)) +
    r")(?![A-Za-z])", re.IGNORECASE)
# The calendars put the order AFTER the house ("the abbot of Furness of the
# Cistercian order") or immediately before it ("the Cistercian abbey of X"),
# so the two windows are deliberately lopsided: a long look forward, a short
# look back that stops at the previous comma. A wide backward window makes
# every house in a list inherit the first one's order.
_ORDER_WINDOW = 160
_ORDER_LOOKBACK = 40


def order_near(text: str, start: int, end: int) -> str | None:
    """The order named in the same sentence as a mention, or None.

    The window is clipped at the nearest sentence boundary AND at the nearest
    other house on each side, so neither the next sentence nor the next abbey
    in the same list can colour this one. Two different orders still standing
    in the window name neither."""
    before = text[max(0, start - _ORDER_LOOKBACK):start]
    cut = max(before.rfind(". "), before.rfind("; "), before.rfind(", "))
    if cut >= 0:
        before = before[cut + 1:]
    prev = None
    for prev in _NEXT_HEAD_RE.finditer(before):
        pass
    if prev:
        before = before[prev.end():]
    after = text[end:min(len(text), end + _ORDER_WINDOW)]
    stops = [p for p in (after.find(". "), after.find("; ")) if p >= 0]
    nxt = _NEXT_HEAD_RE.search(after)
    if nxt:
        stops.append(nxt.start())
    window = before + text[start:end] + after[:min(stops) if stops else len(after)]
    found = [ORDER_WORDS[collapse_ws(m.group(1)).lower()]
             for m in _ORDER_RE.finditer(window)]
    if not found:
        return None
    top = Counter(found).most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return None
    return top[0][0]


def house_mentions(text: str) -> list[dict]:
    """Every religious house named in one entry's text.

    Returns dicts of name / tail / head / kind / order / span. Pure: no
    database and no state, so the rules can be tested one string at a time."""
    out: list[dict] = []
    if not text:
        return out
    for rx, friars in ((MENTION_RE, False), (FRIAR_RE, True)):
        for m in rx.finditer(text):
            name = clean_name(m.group("name"))
            if not name:
                continue
            head = collapse_ws(m.group("head")).lower()
            # "priors of Holy Trinity York, Tickford, Durham" lists three
            # houses; after a plural head the comma opens the next house, not
            # a place qualifier, so the tail is not part of this name. A
            # SINGULAR head does the same in the roll's list formula ("the
            # prior of Horkeleye, Pritwell, Horton, Neuton Longevile"), and
            # the tell is that the commas keep coming: a real place qualifier
            # is followed by ordinary lower-case prose.
            tail = None if m.group("plural") else m.group("tail")
            if tail and _LIST_CONTINUES_RE.match(text, m.end()):
                tail = None
            out.append({
                "name": name,
                "tail": clean_name(tail.lstrip(", ")) if tail else "",
                "head": head,
                "kind": "friary" if friars else KIND_OF_HEAD[head],
                "order": ORDER_WORDS.get(head) if friars
                else order_near(text, m.start(), m.end()),
                "start": m.start(), "end": m.end(),
            })
    return out


def full_name(mention: dict) -> str:
    """The house's name including its place tail, as the text gives it."""
    return (mention["name"] + ", " + mention["tail"]) if mention["tail"] \
        else mention["name"]


# ---------------------------------------------------------------------------
# The printed index: first authority for a house's name, kind and county
# ---------------------------------------------------------------------------
_INDEX_HOUSE_RE = re.compile(
    r"\b(abbey|priory|monastery|nunnery|minster|preceptory|commandery|"
    r"hospital|friary)\b", re.IGNORECASE)


def index_houses(conn: sqlite3.Connection) -> dict:
    """-> {house_key: {name, kind, county, volumes}} from printed_index.

    Only headwords the editors themselves filed as a house count, and the
    county is the index's own qualifier, never a guess. The key drops the
    kind word so the index's "Lenton priory" meets the corpus's "prior of
    Lenton"."""
    out: dict[str, dict] = {}
    vols: dict[str, set] = defaultdict(set)
    for headword, county, volume in conn.execute(
            "SELECT headword, county, volume_ia_id FROM printed_index"
            " WHERE headword IS NOT NULL"):
        m = _INDEX_HOUSE_RE.search(headword)
        if not m:
            continue
        name = collapse_ws(re.sub(r"[\[\]()]", " ", headword)).strip(" ,.;:")
        # "Godstow nunnery [co. Oxford]" and "Boulton in Craven priory [parish
        # of Skipton]": the editors' locating apparatus, not part of the name.
        name = collapse_ws(re.sub(r"(\bparish\b|,?\s*\bco\.?\s+[A-Z]\w*).*$",
                                  "", name)).strip(" ,.;:")
        bare = collapse_ws(_INDEX_HOUSE_RE.sub(" ", name)).strip(" ,.;:")
        key = house_key(bare)
        if len(key) < 3:
            continue
        rec = out.setdefault(key, {
            "name": name, "kind": KIND_OF_HEAD.get(m.group(1).lower(),
                                                   m.group(1).lower()),
            "county": None, "volumes": 0})
        if county and not rec["county"]:
            rec["county"] = collapse_ws(county).strip(" .,")
        vols[key].add(volume)
    for key, seen in vols.items():
        out[key]["volumes"] = len(seen)
    return out


# ---------------------------------------------------------------------------
# Corpus scan
# ---------------------------------------------------------------------------
class House:
    """What the corpus knows about one house name. Counts only."""

    __slots__ = ("key", "spellings", "kinds", "heads", "orders", "entries",
                 "mentions", "years", "examples")

    def __init__(self, key: str):
        self.key = key
        self.spellings: Counter = Counter()
        self.kinds: Counter = Counter()
        self.heads: Counter = Counter()
        self.orders: Counter = Counter()
        self.entries: set = set()
        self.mentions = 0
        self.years: list = []
        self.examples: list = []


def scan_corpus(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Every house the entry text names, counted over the WHOLE corpus."""
    houses: dict[str, House] = {}
    n_entries = n_mentions = n_hit = 0
    for eid, slug, year, text in conn.execute(
            "SELECT id, slug, year, entry_text FROM entries"):
        n_entries += 1
        hits = house_mentions(text)
        if hits:
            n_hit += 1
        for h in hits:
            name = full_name(h)
            key = house_key(name)
            if len(key) < 3:
                continue
            rec = houses.get(key)
            if rec is None:
                rec = houses[key] = House(key)
            rec.spellings[name] += 1
            rec.kinds[h["kind"]] += 1
            rec.heads[h["head"]] += 1
            if h["order"]:
                rec.orders[h["order"]] += 1
            rec.entries.add(eid)
            rec.mentions += 1
            n_mentions += 1
            if year:
                rec.years.append(year)
            if len(rec.examples) < 3 and slug not in rec.examples:
                rec.examples.append(slug)
        if n_entries % 100000 == 0:
            log(f"houses: scanned {n_entries:,} entries", quiet)
    log(f"houses: {n_mentions:,} mentions in {n_hit:,} of {n_entries:,}"
        f" entries, {len(houses):,} distinct names", quiet)
    return houses


# ---------------------------------------------------------------------------
# Where the house stands
# ---------------------------------------------------------------------------
_DEDICATION_RE = re.compile(
    r"^(?:st\.?|ss\.?|saint|holy|christ|god|our\s+lady|all\s+saints?)\b",
    re.IGNORECASE)

# The project's three-level uncertainty vocabulary, the same words the corpus
# already uses for its dates and its subject terms. Words, not scores.
CONF_EXACT = "exact"           # the editors say so themselves
CONF_INFERRED = "inferred"     # the corpus says so repeatedly and consistently
CONF_UNCERTAIN = "uncertain"   # thin evidence, or nothing it can be tied to


def is_bare_dedication(name: str) -> bool:
    """True for "St. Mary" / "Holy Trinity" with no place after them.

    These name a different house in every county, and the corpus uses them
    constantly. They are counted and reported, never resolved: there is no
    honest way to tell which St. Mary's an entry means."""
    return bool(_DEDICATION_RE.match(name or "")) and "," not in (name or "")


def link_places(conn: sqlite3.Connection, houses: dict,
                quiet: bool = False) -> dict:
    """-> {house_key: (location_id, name, county, slug)}.

    Uses the SAME fold index the place linker uses, so a house reaches its
    place through variants the corpus already records and this pass invents
    none. A name that no location carries stays unplaced, and says so."""
    idx = location_index(conn)
    names = {lid: (nm, county, slug, n) for lid, nm, county, slug, n in
             conn.execute("SELECT id, canonical_name, county, slug,"
                          " COALESCE(entry_count,0) FROM locations")}
    # location_index drops a fold that two location rows claim, and refuses to
    # guess between two Newtons. In this corpus 459 of 9,269 folds are claimed
    # twice, nearly all of them scanner debris of ONE place ("Westminster",
    # "W Estminster", "‘Westminster", "Westminster.)"), so the strict index
    # leaves the single most-mentioned house in the rolls with no place at
    # all. Second pass, clearly labelled: when every row sharing a fold agrees
    # on its county, they are one place spelled several ways and the busiest
    # row stands for them; when the counties disagree they are left apart.
    # An EXACT canonical name is unambiguous even when its fold is not: only
    # one location row is spelled "Westminster", however many "W Estminster"
    # and "West Minster" rows fold onto it, and one of those really is another
    # place (Minster in Sheppey). Tried first, so the fold index never has to
    # choose between a place and the scanner's copies of it.
    exact_name: dict[str, set] = defaultdict(set)
    canon_fold: dict[str, set] = defaultdict(set)
    for lid, (nm, county, slug, n) in names.items():
        exact_name[collapse_ws(nm).strip(" .,").lower()].add(lid)
        canon_fold[fold_name(nm)].add(lid)
    duplicates: dict[str, int] = {}
    for fold, lids in canon_fold.items():
        if len(lids) < 2 or fold in idx:
            continue
        seen = {names[i][1] for i in lids if names[i][1]}
        if len(seen) <= 1:
            duplicates[fold] = max(lids, key=lambda i: names[i][3])
    exact_name = {k: next(iter(v)) for k, v in exact_name.items() if len(v) == 1}
    canon_fold = {k: next(iter(v)) for k, v in canon_fold.items() if len(v) == 1}
    out: dict[str, tuple] = {}
    for key, rec in houses.items():
        spelling = rec.spellings.most_common(1)[0][0]
        cands = []
        if "," in spelling:
            cands.append(spelling.rsplit(",", 1)[-1].strip())   # the place tail
        cands.append(spelling)
        bare = _POSSESSIVE.sub("", spelling)
        if bare != spelling:
            cands.append(bare)
        for cand in cands:
            fold = fold_name(cand)
            flat = collapse_ws(cand).strip(" .,").lower()
            # Matching the location's own canonical name is the strong case.
            # Reaching it through a recorded spelling variant is weaker and is
            # labelled so: the corpus files "Southwark" as a variant of
            # Southwick in Wiltshire, which is wrong, and a house at Southwark
            # must not inherit that as if it were settled.
            lid = exact_name.get(flat) or canon_fold.get(fold)
            how = CONF_EXACT
            if lid is None:
                lid, how = idx.get(fold), CONF_INFERRED
            if lid is None:
                lid, how = duplicates.get(fold), CONF_INFERRED
            if lid in names:
                out[key] = (lid, *names[lid][:3], how)
                break
    strict = sum(1 for v in out.values() if v[4] == CONF_EXACT)
    log(f"houses: {len(out):,} of {len(houses):,} names resolve to a place"
        f" the corpus already holds ({strict:,} by the place's own canonical"
        f" name, {len(out) - strict:,} through a recorded spelling variant)",
        quiet)
    return out


# ---------------------------------------------------------------------------
# Rows
# ---------------------------------------------------------------------------
MIN_MENTIONS = 3


def build_rows(houses: dict, index: dict, places: dict,
               min_mentions: int = MIN_MENTIONS) -> list[dict]:
    """One row per house: index first, corpus second, nothing invented."""
    rows = []
    for key, rec in sorted(houses.items(),
                           key=lambda kv: (-kv[1].mentions, kv[0])):
        if rec.mentions < min_mentions:
            continue
        spelling = rec.spellings.most_common(1)[0][0]
        if is_bare_dedication(spelling):
            continue
        idx = index.get(key)
        if idx is None:
            # a name may reach the index without its place tail, but a BARE
            # dedication must not: "St. Mary's priory" is the headword of a
            # dozen houses in a dozen counties, and letting "St. Mary, York"
            # match it hands York the kind and county of whichever one the
            # index printed first.
            head = spelling.split(",")[0]
            if not is_bare_dedication(head):
                idx = index.get(house_key(head))
        place = places.get(key)
        kind = idx["kind"] if idx else rec.kinds.most_common(1)[0][0]
        # The index owns the spelling, EXCEPT where its headword is a bare
        # dedication and the corpus names the place: "St. Mary's priory" is
        # the headword of a dozen different houses, and taking it would blur
        # them into one. The editors' form is kept beside it either way.
        name = spelling
        if idx and not (is_bare_dedication(idx["name"].split(",")[0])
                        and "," in spelling):
            name = idx["name"]
        county, how = counties.resolve((idx or {}).get("county"))
        if not county:
            county = place[2] if place else None
        order, why = order_for(kind, rec.orders)
        years = sorted(y for y in rec.years if y)
        evidence = []
        if idx:
            evidence.append(f"the printed index files this house in"
                            f" {idx['volumes']} volume(s)")
        evidence.append(f"{rec.mentions} mentions in {len(rec.entries)} entries")
        evidence.append(why)
        evidence.append(
            f"place resolved to {place[1]}"
            + (" through a recorded spelling variant, not its own name"
               if place[4] == CONF_INFERRED else "")
            if place else "no place in the corpus carries this name")
        note = ""
        abbatial = rec.heads["abbot"] + rec.heads["abbess"]
        prioral = rec.heads["prior"] + rec.heads["prioress"]
        if min(abbatial, prioral) >= 5 and \
                min(abbatial, prioral) / (abbatial + prioral) >= 0.2:
            note = ("the corpus calls this house's head both abbot and prior;"
                    " that is either one abbey with a claustral prior or two"
                    " houses at one place, and only a reader can tell which")
        rows.append({
            "key": key, "name": name, "index_name": idx["name"] if idx else "",
            "kind": kind, "order": order, "county": county or "",
            "place": place[1] if place else "",
            "place_slug": place[3] if place else "",
            "mentions": rec.mentions, "entries": len(rec.entries),
            "first_year": years[0] if years else "",
            "last_year": years[-1] if years else "",
            "titles": " ".join(f"{h}:{n}" for h, n in rec.heads.most_common()),
            "index_volumes": idx["volumes"] if idx else 0,
            "confidence": (CONF_EXACT if idx else
                           CONF_INFERRED if rec.mentions >= 10 and place else
                           CONF_UNCERTAIN),
            "place_confidence": place[4] if place else "",
            "evidence": "; ".join(evidence),
            "example_entries": " ".join(rec.examples),
            "status": "proposed", "decided_by": DECIDED_BY, "note": note,
        })
    return rows


INSTITUTION_HEADS = {"abbey", "priory", "hospital", "monastery",
                     "preceptory", "minster"}
OFFICE_HEADS = {"abbot", "prior", "abbess", "prioress"}
NAMED_MENTIONS = 5      # how often the rolls must name a house to assert it


def _heads_of(row: dict) -> set:
    """The words the rolls put in front of this house's name."""
    return {p.rsplit(":", 1)[0] for p in (row.get("titles") or "").split()
            if ":" in p}


def merge_spellings(rows: list, quiet: bool = False) -> list:
    """One house, one row, however many ways the clerks spelled it.

    Rameseye, Ramesey, Rammeseye, Ramese, Ramseye and Rammeseie are one
    abbey, and proposing six rows for it asks a curator to make the same
    decision six times. Rows join when their KIND matches and every word of
    the name shares a phonetic skeleton, so "St. Mary, York" never joins
    "St. Mary, Winchester" -- the place tail is part of the name, and two
    houses with one dedication are two houses.

    The printed index names the survivor wherever it filed one, as it does
    for families; otherwise the spelling the rolls use most does. Every
    spelling absorbed is written to `spellings`: nothing here deletes a
    reading, it collapses the display of one.

    A row a human has already decided on is never merged away silently: its
    status travels to the survivor and the merge is noted.
    """
    def key(row: dict) -> tuple:
        words = [w for w in row["name"].replace(",", " ").split() if w]
        return (row["kind"],) + tuple(sorted(skeleton(w) for w in words))

    clusters: dict = {}
    for row in rows:
        clusters.setdefault(key(row), []).append(row)

    out, merged = [], 0
    for group in clusters.values():
        group.sort(key=lambda r: -int(r["mentions"] or 0))
        if len(group) == 1:
            row = dict(group[0])
            row["spellings"] = row["name"]
            out.append(row)
            continue
        merged += len(group) - 1
        filed = next((r for r in group if (r["index_name"] or "").strip()), None)
        row = dict(filed or group[0])
        if filed:
            row["name"] = filed["index_name"]
        row["mentions"] = sum(int(r["mentions"] or 0) for r in group)
        row["entries"] = sum(int(r["entries"] or 0) for r in group)
        years = [r[f] for r in group for f in ("first_year", "last_year")
                 if str(r[f]).strip()]
        row["first_year"] = min(years) if years else ""
        row["last_year"] = max(years) if years else ""
        heads: dict = {}
        for r in group:
            for part in (r["titles"] or "").split():
                if ":" in part:
                    head, n = part.rsplit(":", 1)
                    heads[head] = heads.get(head, 0) + int(n)
        row["titles"] = " ".join(f"{h}:{n}" for h, n in
                                 sorted(heads.items(), key=lambda kv: -kv[1]))
        row["spellings"] = " | ".join(dict.fromkeys(r["name"] for r in group))
        decided = [r for r in group
                   if (r.get("status") or "proposed").strip() != "proposed"]
        if decided:
            row["status"] = decided[0]["status"]
            row["decided_by"] = decided[0]["decided_by"]
        row["evidence"] = (f"{row['mentions']} mentions in {row['entries']}"
                           f" entries under {len(group)} spellings; "
                           + row["evidence"].split("; ", 1)[-1])
        note = f"{len(group)} spellings joined as one house"
        row["note"] = f"{row['note']}; {note}" if row["note"] else note
        out.append(row)

    for row in out:
        named = _heads_of(row) & (INSTITUTION_HEADS | OFFICE_HEADS)
        row["confidence"] = (
            CONF_EXACT if (row["index_name"] or "").strip() else
            CONF_INFERRED if named and int(row["mentions"]) >= NAMED_MENTIONS
            else CONF_UNCERTAIN)
    log(f"houses: {len(rows)} spellings joined into {len(out)} houses"
        f" ({merged} rows absorbed, every spelling kept)", quiet)
    return out


def house_slug(row: dict) -> str:
    """A stable public id for a house: its name plus its kind."""
    return slugify(f"{row['name']} {row['kind']}")


# ---------------------------------------------------------------------------
# Optional materialisation. Never run against the read-only corpus.
# ---------------------------------------------------------------------------
def ensure_schema(conn: sqlite3.Connection) -> None:
    """Two additive tables; nothing existing is touched, so a mistake here is
    undone by dropping them."""
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS religious_houses ("
        " id INTEGER PRIMARY KEY, slug TEXT UNIQUE, name TEXT NOT NULL,"
        " kind TEXT, house_order TEXT, county TEXT, location_id INTEGER,"
        " mention_count INTEGER DEFAULT 0, entry_count INTEGER DEFAULT 0,"
        " first_year INTEGER, last_year INTEGER, confidence TEXT,"
        " evidence TEXT, status TEXT DEFAULT 'proposed');"
        "CREATE INDEX IF NOT EXISTS ix_houses_location"
        " ON religious_houses(location_id);"
        "CREATE TABLE IF NOT EXISTS house_entries ("
        " house_id INTEGER NOT NULL, entry_id INTEGER NOT NULL,"
        " PRIMARY KEY (house_id, entry_id));")


def write_tables(conn: sqlite3.Connection, rows: list, quiet: bool = False) -> int:
    """Materialise the CONFIRMED rows only.

    A machine proposal never reaches the corpus; a curator's confirmation
    does. Same asymmetric-trust contract as the place decisions."""
    ensure_schema(conn)
    keep = [r for r in rows if (r.get("status") or "").strip() == "confirmed"]
    conn.execute("DELETE FROM religious_houses")
    for r in keep:
        conn.execute(
            "INSERT OR REPLACE INTO religious_houses (slug, name, kind,"
            " house_order, county, location_id, mention_count, entry_count,"
            " first_year, last_year, confidence, evidence, status)"
            " VALUES (?,?,?,?,?,(SELECT id FROM locations WHERE slug=?),"
            " ?,?,?,?,?,?,'confirmed')",
            (house_slug(r), r["name"], r["kind"], r.get("order") or None,
             r.get("county") or None, r.get("place_slug") or None,
             int(r.get("mentions") or 0), int(r.get("entries") or 0),
             r.get("first_year") or None, r.get("last_year") or None,
             r.get("confidence"), r.get("evidence")))
    conn.commit()
    log(f"houses: wrote {len(keep)} confirmed houses"
        f" ({len(rows) - len(keep)} proposals waiting in the CSV)", quiet)
    return len(keep)


# ---------------------------------------------------------------------------
# Verification: read the entries behind the results
# ---------------------------------------------------------------------------
def verify_sample(conn: sqlite3.Connection, rows: list, n: int = 40,
                  seed: int = 20260806) -> list:
    """A random sample of proposals with the text that produced each one, for
    a human to mark. No score is computed here: the hit rate is whatever a
    reader counts."""
    import random
    picked = random.Random(seed).sample(rows, min(n, len(rows)))
    out = []
    for r in picked:
        slug = (r["example_entries"].split() or [""])[0]
        got = conn.execute("SELECT entry_text FROM entries WHERE slug=?",
                           (slug,)).fetchone()
        text = got[0] if got else ""
        context = ""
        for m in house_mentions(text):
            if house_key(full_name(m)) == house_key(r["name"]):
                context = collapse_ws(text[max(0, m["start"] - 70):m["end"] + 70])
                break
        out.append({**r, "entry_slug": slug,
                    "context": context or collapse_ws(text[:220])})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db")
    ap.add_argument("--csv", default=HOUSES_CSV)
    ap.add_argument("--min-mentions", type=int, default=MIN_MENTIONS,
                    help="a name must be used this often to earn a row")
    ap.add_argument("--verify", type=int, metavar="N", default=0,
                    help="print N random proposals with their entry text")
    ap.add_argument("--seed", type=int, default=20260806,
                    help="which random sample --verify draws")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    try:
        index = index_houses(conn)
        log(f"houses: the printed index files {len(index):,} distinct houses",
            args.quiet)
        houses = scan_corpus(conn, args.quiet)
        bare = sum(h.mentions for h in houses.values()
                   if is_bare_dedication(h.spellings.most_common(1)[0][0]))
        log(f"houses: {bare:,} mentions name a dedication with no place"
            f" ('St. Mary', 'Holy Trinity') and stay unresolved", args.quiet)
        places = link_places(conn, houses, args.quiet)
        rows = build_rows(houses, index, places, args.min_mentions)
        rows = merge_spellings(rows, args.quiet)
        placed = sum(1 for r in rows if r["place_slug"])
        ordered = sum(1 for r in rows if r["order"])
        indexed = sum(1 for r in rows if r["index_volumes"])
        log(f"houses: {len(rows):,} houses proposed"
            f" (>= {args.min_mentions} mentions); {placed:,} sit at a known"
            f" place, {indexed:,} are filed by the printed index,"
            f" {ordered:,} have an order the text names", args.quiet)
        added = upsert_decision_csv(args.csv, FIELDS, rows, key="key")
        log(f"houses: {added} new rows written to {args.csv}", args.quiet)
        for r in (verify_sample(conn, rows, args.verify, args.seed)
                  if args.verify else []):
            print(f"\n{r['name']} [{r['kind']}] order={r['order'] or '-'}"
                  f" county={r['county'] or '-'} place={r['place'] or '-'}"
                  f" mentions={r['mentions']} conf={r['confidence']}")
            print(f"  {r['entry_slug']}: ...{r['context']}...")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
