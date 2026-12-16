"""Family / biographical / title extraction from calendar prose.

Pure and deterministic (no DB) so the patterns can be pinned against real
phrasings in etl/tests/test_relations.py. Two entry points:

* ``relations_in(text)``  → kinship + marriage + biographical-event relations
* ``titles_in(text)``     → office/title mentions (earl, bishop, nun, steward…)

Each relation dict:
    subject_name    best name for the person the clause is about (None if the
                    subject is anaphoric — "who has married …")
    subject_inferred  True if we supplied a surname the text did not state
    role            wife|husband|son|daughter|child|brother|sister|nephew|niece|
                    uncle|aunt|cousin|kinsman|heir|spouse|parent
    related_name    the other party named in the clause (None if anaphoric)
    related_anaphoric  True when related_name was resolved from "his/her …"
    event           death|marriage|dower|inheritance|None  (biographical)
    uncertain       True for anaphora / "the said" / weak matches
    alt_name        an additional identity for the subject (married surname when
                    she is stated under her maiden/natal name)
    source_text     the exact words the relation was read from, so the claim can
                    be quoted and checked instead of merely asserted. Anaphora
                    quotes the clause that carries the pronoun ("William his
                    son"), which is the reader's own warning that the entry did
                    not name him in full.

Design notes
------------
The earlier extractor captured only the single word before "wife of", so
"Margaret de Umframvill, late the wife of Bartholomew de Badelesmere" became
"Umframvill de Badelesmere". Here the subject is a full NAME, so we keep
"Margaret de Umframvill" and record the marriage (with "Margaret de Badelesmere"
as an alt identity). A woman given by forename alone still yields an inferred
married name. Anaphora ("William his son", "Richard his brother") resolves the
relative to the nearest preceding full name and is flagged uncertain.
"""
from __future__ import annotations
from etl.nameparts import LATIN_SURNAME_HEADS, PARTICLE_RE

import re

from .persons import soften_shouting
from .forenames import is_female_forename, is_forename

PARTICLE = PARTICLE_RE
# Two-word Latin toponymic surnames keep their second word (de Monte Hermerii,
# de Bello Campo, de Sancto Paulo) so the inference doesn't truncate them to a
# generic "Monte"/"Bello"/"Sancto" that over-merges distinct families. Only
# these known roots take a second capitalised word, so an ordinary following
# forename isn't swallowed.
_SURN_ROOT = "|".join(h.title() for h in sorted(LATIN_SURNAME_HEADS))
_SURNAME = (rf"(?:{_SURN_ROOT})\s+[A-Z][A-Za-z'’\-]+|[A-Z][A-Za-z'’\-]+")
# Forename + optional surname (with or without particle); trailing locatives
# ("of Bordeaux") are excluded. 'le fuiz/fitz' is the Anglo-Norman patronymic
# ("Robert le fuiz Payn" = Robert fitzPayn).
NAME = rf"[A-Z][a-z]+(?:\s+(?:{PARTICLE}\s+)?(?:{_SURNAME}))?"

# spouse / widowhood
_WIFE_RE = re.compile(
    rf"(?P<subj>{NAME}),?\s+(?:(?P<late>late|sometime)\s+)?(?:the\s+)?wife\s+of\s+(?P<rel>{NAME})")
_WIDOW_RE = re.compile(rf"(?P<subj>{NAME}),?\s+(?:the\s+)?widow\s+of\s+(?P<rel>{NAME})")
_HUSBAND_RE = re.compile(rf"(?P<subj>{NAME}),?\s+(?:the\s+)?husband\s+of\s+(?P<rel>{NAME})")
_HISWIFE_RE = re.compile(
    rf"(?P<rel>{NAME})\s+and\s+(?P<subj>[A-Z][a-z]+),?\s+(?P<poss>his|her)\s+(?P<kind>wife|husband)")
_MARRIED_RE = re.compile(rf"\bwho\s+(?:has|had|hath)\s+married\s+(?P<rel>{NAME})")
# "…licence for Ela, late the wife of X, to marry <new husband>" — remarriage.
_TOMARRY_RE = re.compile(rf"\bto\s+marry\s+(?P<rel>{NAME})")
# "Pardon to <man>, for taking to wife <woman>…": the woman gains the man's
# surname as a (married) identity, even when she is also named by a prior
# husband ("Joan, late the wife of John Tregoz" -> Joan Tregoz AND Joan Hamelden).
_TOWIFE_RE = re.compile(
    rf"\b(?:taking|taken|took|take|have)\s+to\s+wife\s+(?P<wife>{NAME})")
# parent / child (+ heir)
# "and heir", "and heirs", "and coheir(s)"/"and co-heir(s)", or "and one of
# the heirs" (partible inheritance among several children) -- every way the
# rolls append an inheritance claim onto a stated kinship. A group of its
# own, not baked into the role alternation the way _CHILD_RE used to ("son
# and heir|daughter and heir|son|daughter"), so _CHILD_RE and _KIN_RE
# recognise "son and heir of" and "cousin and heir of" the same way instead
# of two patterns quietly drifting. Measured on the served corpus: "brother
# and heir" 1,384 mentions, "kinsman and heir" 1,615, "cousin and heir" 551,
# "kinswoman and heir" 228, "uncle and heir" 39, "nephew and heir" 98, "aunt
# and heir" 21, "niece and heir" 5 -- none reachable by the bare "<role> of"
# shape _KIN_RE had before this, which is most of why cousin/uncle/kinswoman
# extraction ran so far behind their raw mention counts.
_HEIR_SUFFIX = r"(?P<heir>\s+and\s+(?:one\s+of\s+the\s+heirs|co-?heirs?|heirs?))?"
_CHILD_RE = re.compile(
    rf"(?P<subj>{NAME}),?\s+(?P<role>son|daughter){_HEIR_SUFFIX}"
    rf"\s+of\s+(?:the\s+(?P<said>said)\s+)?(?P<rel>{NAME})")
_HEIR_RE = re.compile(rf"(?P<subj>{NAME}),?\s+(?:the\s+)?(?:next\s+)?heir\s+of\s+(?P<rel>{NAME})")
# "<subject> [his/her wife,]? one of the daughters/sons and heirs of <rel>" --
# the reversed, plural shape partible inheritance produces (346 mentions of
# "one of the daughters and heirs of" on the served corpus, none reached by
# _CHILD_RE, which only recognises the singular "daughter of"). The optional
# "his/her wife" appositive is common ("Alice his wife, one of the daughters
# and heirs of Thomas, earl of Norfolk") and is already read as its own
# wife-relation by _ANAPHOR_RE below; relations_in() gives _COHEIR_RE its own
# taken-span over the "one of the..." tail only, so the two readings of the
# same woman -- wife of one man, daughter of another -- both survive instead
# of whichever pattern runs first silently blocking the other. A subject
# named only as "his wife"/"the deceased" with no personal name of her own
# (real in this corpus: "those of his wife, one of the daughters and heirs
# of Theobald de Verdon") has nothing for {NAME} to bind to and is correctly
# left unextracted rather than guessed.
_COHEIR_RE = re.compile(
    rf"(?P<subj>{NAME})(?:,?\s+(?:his|her)\s+wife)?,?\s+"
    rf"(?P<tail>one\s+of\s+the\s+(?P<role>daughters|sons)\s+and\s+(?:co-?)?heirs?"
    rf"\s+of\s+(?:the\s+(?P<said>said)\s+)?(?P<rel>{NAME}))")
# other kin
_KIN_RE = re.compile(
    rf"(?P<subj>{NAME}),?\s+(?P<role>brother|sister|nephew|niece|uncle|aunt|cousin|"
    rf"kinsman|kinswoman|father|mother|grandson|granddaughter){_HEIR_SUFFIX}\s+of\s+"
    rf"(?:the\s+(?P<said>said)\s+)?(?P<rel>{NAME})")
# anaphora: "William his son", "Richard his brother", "Joan her daughter"
_ANAPHOR_RE = re.compile(
    r"(?P<subj>[A-Z][a-z]+)\s+(?P<poss>his|her)\s+"
    r"(?P<role>son|daughter|brother|sister|wife|husband|nephew|niece|father|mother|heir|kinsman)\b")
# anaphoric roles where a forename-only subject inherits the antecedent's
# surname (child/sibling share the kin name; a wife takes her husband's). A
# *husband* keeps his own surname, and parent/cousin/heir don't reliably share
# one, so they stay forename-only rather than gain a guessed surname.
_ANAPHOR_SURNAME_ROLES = {"son", "daughter", "brother", "sister", "wife"}

_DOWER_RE = re.compile(r"\bdower\b", re.IGNORECASE)
_DEATH_RE = re.compile(
    r"\b(?:deceased|late the|sometime the|on the death of|after the death of|who is dead)\b",
    re.IGNORECASE)
_NAME_SCAN = re.compile(NAME)

# Titles / offices and the religious houses they imply.
TITLE_WORDS = (
    "archbishop", "bishop", "abbot", "abbess", "prior", "prioress", "dean",
    "archdeacon", "chancellor", "treasurer", "chamberlain", "steward",
    "marshal", "constable", "butler", "sheriff", "escheator", "justice",
    "justiciar", "mayor", "bailiff", "coroner", "keeper", "warden", "custos",
    "provost", "receiver", "collector", "controller", "verderer", "porter",
    "usher", "lieutenant",
    "king", "queen", "prince", "princess", "duke", "duchess", "earl",
    "countess", "count", "marquis", "viscount", "baron", "baroness", "lord",
    "lady", "damsel",
    "knight", "esquire", "burgess", "citizen", "yeoman", "sergeant", "serjeant",
    "monk", "nun", "friar", "canon", "chaplain", "clerk", "parson", "rector",
    "vicar", "priest", "hermit", "templar", "cardinal", "prebendary", "master",
    "physician", "merchant", "goldsmith",
)

# Kin/relationship capacities as the printed indexes record them ("widow of",
# "son of"). NOT offices — kept separate so the fasti pages never list "wife"
# as a title, while the index parser can still recognise the capacity.
KIN_WORDS = frozenset({
    "son", "daughter", "brother", "sister", "wife", "widow", "husband",
    "mother", "father", "heir", "kinsman", "nephew", "niece", "servant",
})
# WORDS THAT ARE NOT NAMES AT ALL, standing where a forename should.
#
# TITLE_WORDS above catches "Cardinal de Pel": a real word for a real role,
# mis-parsed into the name slot. This catches the other kind -- a clause
# fragment read as a man. "writing of John" is the DEED of John, and the
# extractor made 32 people called Writing out of it, 268 entries, one of
# whom ("Writing of Johan", 35 relatives) is the third most-connected person
# on the site.
#
# MEASURED, NOT LISTED FROM MEMORY. scripts/act_words.py counts how the
# corpus itself writes each candidate: these calendars capitalise a personal
# name wherever it stands, and leave a common noun in a clause lower case.
# Over 34,380 entries the three below score 0.9122, 0.7719 and 0.6138 lower
# case, and the twenty-two real forenames they were picked out from score
# EXACTLY 0.0000 -- not one lower-case sighting in twenty-one thousand. The
# gap has nothing in it.
#
# The audit trail is data/aalt/act_words.csv and
# etl/tests/test_a_clause_is_not_a_person.py asserts this tuple still agrees
# with it, so the two cannot drift. Frozen here rather than read from the
# file because is_unidentified_name runs over every person in the corpus.
ACT_WORDS = (
    "heir",
    "pourparty",
    "writing",
)

_TITLE_ALT = "|".join(sorted(TITLE_WORDS, key=len, reverse=True))
# Title word matched case-insensitively via a scoped (?i:…) group, while the
# personal NAME and place stay case-sensitive (so "to"/"and" can't be a name).
# "<name>, [the] <title>[s] [of <of>]"  and  "<title>[s] of <of>"
# The place after "of" is one to three CAPITALISED words (plus an optional
# lowercase place-type word like "castle"), never arbitrary prose. This stops
# "sheriff of Suthampton for his expenses in respect of …" from swallowing the
# clause; _trim_of then drops a following forename ("earl of Oxford Roger de
# Graye" -> "Oxford").
_OF_TYPE = r"castle|priory|abbey|manor|honour|forest|hundred|moor|park|marsh|wood"
# each capitalised word may carry a trailing dot, so "St. Paul's" / "St. Albans"
# is captured whole rather than truncated to "St" (then _trim_of drops a bare St)
_ONE_PLACE = (rf"[A-Z][A-Za-z'’\-]+\.?(?:\s+[A-Z][A-Za-z'’\-]+\.?){{0,2}}"
              rf"(?:\s+(?:{_OF_TYPE}))?")
# One office frequently covers two counties, and the record names both:
# "sheriff of Norfolk and Suffolk", "escheator of Essex and Hertford". Stopping
# at the first county records a different, smaller office than the one granted,
# so a joined second place is part of the title. _trim_of drops the join again
# when what follows "and" turns out to be a person rather than a place.
_OF_PLACE = rf"{_ONE_PLACE}(?:\s+and\s+{_ONE_PLACE})?"
# When an "of <place>" is present the title is concrete, so any clean boundary
# ends it; a *bare* title (king, lord, knight) must sit at a clause boundary,
# else common words match mid-sentence ("…to the king granted…").
_TITLE_AFTER_RE = re.compile(
    rf"(?P<name>{NAME}),?\s+(?:the\s+)?(?P<title>(?i:{_TITLE_ALT}))s?\b"
    rf"(?:\s+of\s+(?P<of>{_OF_PLACE}))?"
    rf"(?(of)(?=[\s,.;]|$)|(?=[,.;]|\s+(?:and|who)\b))")
_TITLE_OF_RE = re.compile(
    rf"\b(?P<title>(?i:{_TITLE_ALT}))s?\s+of\s+(?P<of>{_OF_PLACE})")
RELIGIOUS_TITLES = {"abbot", "abbess", "prior", "prioress", "monk", "nun",
                    "friar", "canon", "hermit", "templar", "bishop", "archbishop"}

# Rank / sovereign titles only attach to a person with an explicit "of <place>"
# ("earl of Oxford"). A bare one beside a name is almost always the monarch in a
# stock phrase ("…to John, the king and his heirs…"), not the person's rank.
_NEEDS_OF = {"king", "queen", "prince", "princess", "duke", "duchess", "earl",
             "countess", "count", "marquis", "baron", "baroness", "lord",
             "lady", "emperor"}

# Words that end a place-name: a following forename starts the next person, and
# a few prose words sometimes survive the capitalisation rule (e.g. "St").
from .persons import FORENAMES as _FORENAMES_FOR_OF
_OF_STOP = {f.lower() for f in _FORENAMES_FOR_OF} | {
    "such", "who", "late", "his", "her", "their", "whereas", "the"}
# Abbreviations that legitimately carry a trailing dot mid-place ("St. Paul's",
# "S. Albans"); any other word ending in a period is a clause boundary.
_OF_ABBR = {"st.", "s.", "ss.", "ste."}


def _trim_of(of: str | None) -> str | None:
    """Keep only the place after 'of': stop at a following forename and cap at
    three words, so an over-captured office collapses to its real place."""
    if not of:
        return None
    # "Norfolk and Suffolk" is one jurisdiction; "Kent and John de Bures" is a
    # county followed by a man, so a join is kept only when both sides look
    # like places.
    if " and " in of:
        left, right = of.split(" and ", 1)
        from .forenames import is_forename
        first = right.split()[0].strip(".,;'’") if right.split() else ""
        if first and is_forename(first):
            of = left
    kept: list[str] = []
    for w in of.split():
        if w.lower().strip(".,;'’") in _OF_STOP:
            break
        kept.append(w)
        # a period ends the place: it marks a clause boundary ("Lincoln. Josceus",
        # "Bordeaux. Letter/Appointment") — UNLESS the word is an abbreviation that
        # legitimately carries a dot ("St. Paul's", "S. Albans").
        if w.endswith(".") and w.lower().strip(",;'’") not in _OF_ABBR:
            break
        if len(kept) >= (7 if 'and' in of.lower().split() else 3):
            break
    place = " ".join(kept) or None
    if place:
        place = place.rstrip(".")        # drop a clause-ending period ("Lincoln.")
    # "St"/"Saint" alone is a truncated dedication ("of St. Paul's" cut at the
    # period) — not a real place, so drop the "of <place>" entirely rather than
    # emit nonsense like "dean of St".
    if place and place.lower() in ("st", "saint", "s"):
        return None
    return place or None


# Capitalised words that begin a clause but are never a personal forename, so a
# "name" starting with one is a mis-parse ("To Mary", "Whereas Mary").
_NOISE_FIRST = {
    "to", "whereas", "the", "and", "for", "by", "in", "at", "of", "with",
    "who", "which", "that", "also", "late", "said", "same", "one", "both",
    "all", "any", "as", "but", "now", "then", "this", "these", "those",
    "there", "here", "when", "where", "while", "his", "her", "their", "its",
    "whom", "whose", "upon", "after", "before", "since", "until", "because",
    "although", "notwithstanding", "order", "writ", "mandate", "grant",
    "pardon", "licence", "confirmation", "commission",
}


def _noise_name(name: str | None) -> bool:
    """True if a captured name begins with a word that can't start a forename."""
    if not name:
        return False
    toks = name.strip().split()
    return bool(toks) and toks[0].lower().strip(".,;'’") in _NOISE_FIRST


def parse_name(name: str) -> dict:
    toks = name.strip().strip(",").split()
    if not toks:
        return {"forename": None, "particle": None, "surname": None}
    fore = toks[0]
    part = sur = None
    i = 1
    while i < len(toks):
        two = " ".join(toks[i:i + 2]).lower()
        if two in ("de la", "le fitz", "le fiz", "le fuiz"):
            part, sur = two, " ".join(toks[i + 2:])
            break
        if toks[i].lower() in ("de", "del", "atte", "le", "fitz"):
            part, sur = toks[i].lower(), " ".join(toks[i + 1:])
            break
        i += 1
    if part is None and len(toks) > 1:
        sur = " ".join(toks[1:])
    return {"forename": fore, "particle": part, "surname": sur or None}


def _compose(forename: str, particle: str | None, surname: str) -> str:
    mid = f"{particle} " if particle else ""
    return f"{forename} {mid}{surname}".strip()


def _overlaps(span, taken) -> bool:
    return any(span[0] < e and span[1] > s for s, e in taken)


def _clause(text: str, span) -> str:
    """The exact words a match was read from, whitespace collapsed (the source
    texts hard-wrap, so a clause can straddle a line break)."""
    return re.sub(r"\s+", " ", text[span[0]:span[1]]).strip()


def _antecedent(text: str, pos: int) -> str | None:
    """Nearest full personal NAME ending before `pos` (for 'his son' anaphora)."""
    last = None
    for m in _NAME_SCAN.finditer(text, 0, pos):
        if " " in m.group(0):           # require a surname to be useful
            last = m.group(0)
    return last


def relations_in(text: str) -> list[dict]:
    if not text:
        return []
    # The same softening the name patterns get, from the same function, so a
    # relation stated in a printed heading is read like one stated in the body.
    #
    # NAME below wants Titlecase, exactly as the two patterns in etl.persons
    # do, so "199. FINA, LATE THE WIFE OF WILLIAM DE TWAMHULL" matched nothing
    # while "Margery the wife of Simon de Twamhulle", four lines lower in the
    # same entry, matched fine. The subject of an inquisition is the person
    # whose death occasioned it, and she is named in the heading, so this was
    # losing precisely the woman each of these documents is about. Softening
    # only reached the name patterns because it was added inside
    # etl.persons.extract_candidates; it belongs to both readers, so it is
    # imported rather than repeated.
    text = soften_shouting(text)
    out: list[dict] = []
    taken: list[tuple[int, int]] = []
    has_dower = bool(_DOWER_RE.search(text))

    def add(span, **rel):
        rel.setdefault("related_anaphoric", False)
        rel.setdefault("alt_name", None)
        rel.setdefault("uncertain", False)
        rel.setdefault("event", None)
        rel.setdefault("subject_inferred", False)
        # a relation is a reading of these words, and the reader is owed them
        rel.setdefault("source_text", _clause(text, span))
        # the source texts hard-wrap lines, so a NAME can span a newline —
        # collapse all internal whitespace to single spaces
        for k in ("subject_name", "related_name", "alt_name"):
            if rel.get(k):
                rel[k] = re.sub(r"\s+", " ", rel[k]).strip()
        # drop mis-parses where a function word was captured as a name
        # ("To Mary", "Whereas Mary")
        if _noise_name(rel.get("subject_name")) or \
                _noise_name(rel.get("related_name")):
            return
        out.append(rel)
        taken.append(span)

    wife_subjects: list[tuple[int, str, str]] = []  # (pos, subject_name, forename)

    def emit_spousal(m, role_default, event_default):
        subj = parse_name(m.group("subj"))
        rel = parse_name(m.group("rel"))
        if not rel["surname"]:
            return
        late = bool(m.groupdict().get("late")) or event_default == "death"
        if subj["surname"]:
            name, inferred = m.group("subj").strip(), False
            alt = _compose(subj["forename"], rel["particle"], rel["surname"])
        else:
            name = _compose(subj["forename"], rel["particle"], rel["surname"])
            inferred, alt = True, None
        add(m.span(), subject_name=name, subject_inferred=inferred,
            role=role_default, related_name=m.group("rel").strip(),
            event="death" if late else "marriage", alt_name=alt)
        if role_default == "wife" and subj["forename"]:
            wife_subjects.append((m.start(), name, subj["forename"]))

    for m in _WIFE_RE.finditer(text):
        emit_spousal(m, "wife", "marriage")
    for m in _WIDOW_RE.finditer(text):
        if not _overlaps(m.span(), taken):
            emit_spousal(m, "wife", "death")
    for m in _HUSBAND_RE.finditer(text):
        if not _overlaps(m.span(), taken):
            rel = parse_name(m.group("rel"))
            add(m.span(), subject_name=m.group("subj").strip(),
                subject_inferred=False, role="husband",
                related_name=m.group("rel").strip(), event="marriage")

    for m in _HISWIFE_RE.finditer(text):
        if _overlaps(m.span(), taken):
            continue
        rel = parse_name(m.group("rel"))
        if not rel["surname"]:
            continue
        if m.group("kind") == "wife":
            name = _compose(m.group("subj"), rel["particle"], rel["surname"])
            add(m.span(), subject_name=name, subject_inferred=True, role="wife",
                related_name=m.group("rel").strip(), event="marriage")
        else:
            add(m.span(), subject_name=m.group("subj"), subject_inferred=False,
                role="husband", related_name=m.group("rel").strip(),
                event="marriage")

    for m in _CHILD_RE.finditer(text):
        if _overlaps(m.span(), taken):
            continue
        subj = parse_name(m.group("subj"))
        rel = parse_name(m.group("rel"))
        role_word = m.group("role")
        is_heir = bool(m.group("heir"))
        # a child named only by forename takes the parent's surname (inferred):
        # "Dionysia daughter of Nicholas de Bramwyth" -> Dionysia de Bramwyth
        if not rel["surname"]:
            name, inferred, alt = m.group("subj").strip(), False, None
        elif subj["surname"]:
            name, inferred = m.group("subj").strip(), False
            alt = _compose(subj["forename"], rel["particle"], rel["surname"])
        else:
            name = _compose(subj["forename"], rel["particle"], rel["surname"])
            inferred, alt = True, None
        add(m.span(), subject_name=name, subject_inferred=inferred,
            role=role_word, related_name=m.group("rel").strip(),
            event="inheritance" if is_heir else None,
            uncertain=bool(m.group("said")), alt_name=alt)
    for m in _COHEIR_RE.finditer(text):
        # taken-span is the "one of the..." tail only (not the subject name
        # or the "his/her wife" appositive before it) so this never blocks,
        # or is blocked by, the separate wife-relation _ANAPHOR_RE reads off
        # the same words further down.
        if _overlaps(m.span("tail"), taken):
            continue
        subj = parse_name(m.group("subj"))
        rel = parse_name(m.group("rel"))
        role_word = "daughter" if m.group("role") == "daughters" else "son"
        if not rel["surname"]:
            name, inferred, alt = m.group("subj").strip(), False, None
        elif subj["surname"]:
            name, inferred = m.group("subj").strip(), False
            alt = _compose(subj["forename"], rel["particle"], rel["surname"])
        else:
            name = _compose(subj["forename"], rel["particle"], rel["surname"])
            inferred, alt = True, None
        add(m.span("tail"), subject_name=name, subject_inferred=inferred,
            role=role_word, related_name=m.group("rel").strip(),
            event="inheritance", uncertain=bool(m.group("said")), alt_name=alt,
            source_text=_clause(text, m.span()))
    for m in _HEIR_RE.finditer(text):
        if not _overlaps(m.span(), taken):
            add(m.span(), subject_name=m.group("subj").strip(),
                subject_inferred=False, role="heir",
                related_name=m.group("rel").strip(), event="inheritance")
    for m in _KIN_RE.finditer(text):
        if not _overlaps(m.span(), taken):
            add(m.span(), subject_name=m.group("subj").strip(),
                subject_inferred=False, role=m.group("role").lower(),
                related_name=m.group("rel").strip(),
                event="inheritance" if m.group("heir") else None,
                uncertain=bool(m.group("said")))

    for m in _MARRIED_RE.finditer(text):       # anaphoric subject, not gated
        if _noise_name(m.group("rel").strip()):
            continue
        out.append({"subject_name": None, "subject_inferred": False,
                    "role": "spouse", "related_name": m.group("rel").strip(),
                    "related_anaphoric": False, "event": "marriage",
                    "uncertain": False, "alt_name": None,
                    "source_text": _clause(text, m.span())})

    # Remarriage: "…Ela, late the wife of John le Mareschal, … to marry
    # Robert le fuiz Payn" — the wife-clause subject takes the NEW husband as a
    # second marriage, and his surname becomes an additional identity
    # (Ela le Mareschal = Ela le fuiz Payn).
    for m in _TOMARRY_RE.finditer(text):
        prior = [w for w in wife_subjects if w[0] < m.start()]
        if not prior:
            continue
        _pos, subj_name, subj_fore = prior[-1]
        rel = parse_name(m.group("rel"))
        if not rel["surname"]:
            continue
        if _noise_name(m.group("rel").strip()):
            continue
        alt = _compose(subj_fore, rel["particle"], rel["surname"])
        # the bride is named in the EARLIER wife-clause, so the quotable words
        # run from there to the end of "to marry <new husband>"
        out.append({"subject_name": subj_name, "subject_inferred": False,
                    "role": "wife", "related_name": m.group("rel").strip(),
                    "related_anaphoric": False, "event": "marriage",
                    "uncertain": False, "alt_name": alt,
                    "source_text": _clause(text, (_pos, m.end()))})

    for m in _TOWIFE_RE.finditer(text):        # "<man> … taking to wife <woman>"
        wife_raw = m.group("wife").strip()
        man_raw = _antecedent(text, m.start())  # the nearest full name = husband
        if not man_raw or _noise_name(man_raw) or _noise_name(wife_raw):
            continue
        man, wf = parse_name(man_raw), parse_name(wife_raw)
        if not man["surname"] or not wf["forename"]:
            continue
        # the woman gains the husband's surname as a married identity
        alt = _compose(wf["forename"], man["particle"], man["surname"])
        subject, inferred = wife_raw, bool(not wf["surname"])
        # "taking to wife Joan, late the wife of John Tregoz": the very same
        # clause also names her by a prior husband, captured as a wife_subject at
        # the same spot. Attach to THAT fuller identity so she carries both
        # surnames (Joan Tregoz + Joan de Hamelden) instead of being a bare "Joan".
        if not wf["surname"]:
            ws = m.start("wife")
            following = [w for w in wife_subjects
                         if abs(w[0] - ws) <= 1 and w[2] == wf["forename"]]
            if following:
                subject, inferred = following[0][1], True
        # the husband is the nearest name BEFORE the clause, so the quotable
        # words start at him, not at "taking to wife"
        at = text.rfind(man_raw, 0, m.start())
        out.append({"subject_name": subject, "subject_inferred": inferred,
                    "role": "wife", "related_name": man_raw,
                    "related_anaphoric": False, "event": "marriage",
                    "uncertain": False, "alt_name": alt,
                    "source_text": _clause(
                        text, (at if at >= 0 else m.start(), m.end()))})

    for m in _ANAPHOR_RE.finditer(text):       # "William his son", "Joan his wife"
        if _overlaps(m.span(), taken):
            continue
        ante = _antecedent(text, m.start())
        role = m.group("role").lower()
        subj = parse_name(m.group("subj"))
        name, inferred = m.group("subj").strip(), False
        # A person named only by forename takes the antecedent's surname when the
        # relationship implies a shared name: a child/sibling shares the kin
        # surname, a wife takes her husband's. "John his son" (of Robert de Grey)
        # -> John de Grey; "Joan his wife" (of John de Eston) -> Joan de Eston.
        # This is what stops bare forenames collapsing into one giant "John" /
        # "Joan" bucket. (Not husband/parent/cousin: the surname doesn't transfer
        # that way — "John her husband" must keep his own, unknown, surname.)
        if (role in _ANAPHOR_SURNAME_ROLES and ante and not subj["surname"]
                and subj["forename"] and is_forename(subj["forename"])):
            a = parse_name(ante)
            composed = _compose(subj["forename"], a["particle"], a["surname"]) \
                if a["surname"] else None
            # guard against the noise the anaphora throws up:
            #  • a wife's antecedent must be male ("wife of Joan …" is a mis-link)
            #  • never "X son of X" — a same-name self-reference from a bad
            #    antecedent, which would just merge father and son
            bad_wife = role == "wife" and a["forename"] \
                and is_female_forename(a["forename"])
            if a["surname"] and composed and composed != ante and not bad_wife:
                name, inferred = composed, True
        # subject is the named relative; related is the antecedent (his/her X)
        add(m.span(), subject_name=name, subject_inferred=inferred,
            role=role, related_name=ante, related_anaphoric=True,
            uncertain=True, event=None)

    if has_dower:
        for r in out:
            if r["event"] is None and r["role"] in ("wife", "husband"):
                r["event"] = "dower"
    # safety net for relations appended outside add() ("who has married …")
    for r in out:
        for k in ("subject_name", "related_name", "alt_name"):
            if r.get(k):
                r[k] = re.sub(r"\s+", " ", r[k]).strip()
    return out


_SERVANT_RE = re.compile(
    rf"(?P<who>{NAME}),?\s+(?P<office>steward|bailiff|attorney|valet|clerk|"
    rf"servant|receiver|chaplain|knight)\s+of\s+(?:the\s+)?(?P<of>{NAME})")
_COMPLAINT_RE = re.compile(rf"\bcomplaint\s+(?:by|of)\s+(?P<who>{NAME})")
_GRANTEE_RE = re.compile(
    rf"^\s*(?:Grant|Pardon|Licence|Protection|Gift|Confirmation|Presentation|"
    rf"Exemption|Restitution|Ratification|Grant in fee)\b[^.]{{0,40}}?\bto\s+(?P<who>{NAME})")


def roles_in(text: str) -> list[dict]:
    """Transactional roles (low-confidence): who serves whom, who complains, who
    receives a grant. Returns {name, role, related_name, source_text} dicts.
    related_name is the master for 'servant', else None."""
    out = []
    for m in _SERVANT_RE.finditer(text):
        out.append({"name": re.sub(r"\s+", " ", m.group("who")).strip(),
                    "role": "servant", "office": m.group("office").lower(),
                    "related_name": re.sub(r"\s+", " ", m.group("of")).strip(),
                    "source_text": _clause(text, m.span())})
    for m in _COMPLAINT_RE.finditer(text):
        out.append({"name": re.sub(r"\s+", " ", m.group("who")).strip(),
                    "role": "complainant", "related_name": None,
                    "source_text": _clause(text, m.span())})
    m = _GRANTEE_RE.match(text)
    if m:
        out.append({"name": re.sub(r"\s+", " ", m.group("who")).strip(),
                    "role": "beneficiary", "related_name": None,
                    "source_text": _clause(text, m.span())})
    return out


def title_mentions(text: str) -> list[dict]:
    """Every office/title mention, each with the offsets it was read at.

    Returns {name, title, of, religious, start, end} dicts. `name` is None for
    an office named without a person ("bishop of Lincoln").

    Where the words SIT is what a back-reference needs: "the said earl" points
    at the last earl named before it, and an extractor that reports only which
    titles an entry contains cannot answer that. `titles_in` is this same list
    with repeats folded away, so the two can never drift apart.
    """
    out: list[dict] = []
    for m in _TITLE_AFTER_RE.finditer(text):
        title = m.group("title").lower()
        if _noise_name(m.group("name")):
            continue
        of_raw = (m.group("of") or "").strip() or None
        # A possessive after a rank title ("the king of Almain's merchant", "the
        # earl of Lincoln's men") is a genitive belonging to the FOLLOWING noun,
        # not the preceding name's own rank — so it's never that person's title.
        # (Religious dedications like "St. Mary's" pair with abbot/dean, not with
        # ranks, so gating on _NEEDS_OF leaves them intact.) This kills the last
        # of the "King bug": foreign merchants tagged "king of France".
        if of_raw and title in _NEEDS_OF and re.search(r"['’]s\b", of_raw):
            continue
        of = _trim_of(of_raw)
        if of is None and title in _NEEDS_OF:   # bare rank beside a name = noise
            continue
        out.append({"name": m.group("name").strip(), "title": title, "of": of,
                    "religious": title in RELIGIOUS_TITLES,
                    "start": m.start(), "end": m.end()})
    for m in _TITLE_OF_RE.finditer(text):
        title = m.group("title").lower()
        of_raw = m.group("of").strip()
        # same genitive guard as above: "the king of France's bailiff" is not a
        # real "king of France's" office (no rank title takes a possessive place).
        if title in _NEEDS_OF and re.search(r"['’]s\b", of_raw):
            continue
        of = _trim_of(of_raw)
        if not of:
            continue
        out.append({"name": None, "title": title, "of": of,
                    "religious": title in RELIGIOUS_TITLES,
                    "start": m.start(), "end": m.end()})
    return out


def titles_in(text: str) -> list[dict]:
    """Office/title mentions, one row per distinct (person, title, place).

    The de-duplicated view of `title_mentions`: an entry that names the same
    man's office three times states one office, and the fasti pass counts
    holders, not repetitions.
    """
    out: list[dict] = []
    seen: set[tuple] = set()
    for t in title_mentions(text):
        key = ((t["name"] or "").strip().lower(), t["title"],
               (t["of"] or "").lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out
