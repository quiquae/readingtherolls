"""Person-candidate extraction — "catch everyone" recall.

Patterns over entry text:
  1. Forename + particle (de / de la / del / atte / le / of) + Surname.
     The particle shape is strong evidence of a personal name, so the
     forename may be ANY plausible capitalized token (act words, months and
     other stop-listed tokens excluded) — this lets uncommon names through
     (Avice, Sarra, Dionysia, Douegal…), not just the whitelist.
  2. Forename + Surname (no particle): the weaker shape keeps the stronger
     filter — forename must be in the whitelist or a known Latin form.
  3. Latin-inflected forenames (Willelmus/Willelmo/Johanni/Ricardo…) are
     normalized to their English heads, so the Latin-heavy volumes finally
     contribute people: "Willelmo de Sakevilla" → "William de Sakevilla",
     which clusters with the Sackville family via the phonetic surname key.

EVERY extracted name becomes a person, including single-mention people (the
one-time pardon recipient, juror, attorney — the bulk of a true directory).
The UI badges single-mention profiles so evidence weight stays visible.
MAX_PERSONS is only a runaway backstop. Takes effect on the next `etl.build`
or `etl.people --reextract`.
"""

from __future__ import annotations

import re

from etl.nameparts import (LATIN_SURNAME_HEADS as NP_LATIN_HEADS,
                           PARTICLE_RE, PARTICLE_TOKENS)
from etl.textnorm import collapse_ws

MIN_ENTRIES = 1            # catch everyone; singletons are badged in the UI
# A runaway backstop, and it must stay a backstop. Persons are sorted by how
# many entries name them and then truncated here, so once the real population
# passes this number the pass stops keeping the people at the BOTTOM of that
# order, which is precisely the single-mention ones the docstring above
# promises to keep: the one-time juror, the pardon recipient.
#
# It was 150,000, described as "far above the expected ~100k". The corpus grew
# to 177,273 people, so the cap had been under water for some time and nobody
# saw it, because a truncated list looks exactly like a complete one. It cost
# a real name: "199. FINA, LATE THE WIFE OF WILLIAM DE TWAMHULL" was read
# correctly, William was extracted correctly, and he was then dropped for
# appearing once. Three of that entry's seven people went the same way.
#
# 1,000,000 is a genuine runaway line: this corpus has 628,434 entries and
# 177,273 people, so more people than entries would mean the extractor had
# started inventing them. etl.verify.check_the_person_cap_is_not_binding
# fails the build before the cap can quietly truncate again.
MAX_PERSONS = 1000000
LINK_CONFIDENCE = 0.6

FORENAMES = {
    "John", "William", "Thomas", "Richard", "Robert", "Henry", "Roger",
    "Walter", "Hugh", "Joan", "Margaret", "Isabel", "Isabella", "Alice",
    "Agnes", "Matilda", "Geoffrey", "Ralph", "Nicholas", "Simon", "Adam",
    "Peter", "Philip", "Edmund", "Stephen", "Gilbert", "Reynold", "Reginald",
    "Maurice", "Bartholomew", "Laurence", "Lawrence", "Andrew", "Michael",
    "James", "David", "Edward", "Eleanor", "Emma", "Cecily", "Katherine",
    "Margery", "Maud", "Ranulph", "Fulk", "Gerard", "Giles", "Godfrey",
    "Hamo", "Herbert", "Ingram", "Jordan", "Luke", "Martin", "Miles",
    "Osbert", "Pain", "Payn", "Ralf", "Randolph", "Rhys", "Saer", "Theobald",
    "Warin", "Alan", "Alexander", "Amaury", "Anselm", "Arnold", "Baldwin",
    "Bernard", "Brian", "Constantine", "Denis", "Elias", "Eustace", "Gervase",
    "Guy", "Hervey", "Humphrey", "Ivo", "Joel", "Lambert", "Nigel", "Oliver",
    "Osmund", "Otto", "Owen", "Pagan", "Patrick", "Paul", "Peers", "Piers",
    "Reynaud", "Sampson", "Samson", "Serlo", "Silvester", "Stephen",
    # absorbed from the printed-index parser's lexicon (etl/aalt/index_parser
    # carried an independent, larger list; one table now feeds both paths)
    "Anthony", "Aylmer", "Aymer", "Benedict", "Cadwallader", "Christopher",
    "Clement", "Cuthbert", "Dennis", "Drew", "Ellis", "Everard", "Francis",
    "George", "Gregory", "Griffith", "Hamon", "Howel", "Hubert", "Joachim",
    "Josce", "Leonard", "Llewelyn", "Manser", "Marmaduke", "Matthew", "Meurig",
    "Morgan", "Nele", "Nicholl", "Norman", "Odo", "Pandulf", "Peres", "Randolf",
    "Rankin", "Rayner", "Rees", "Reyner", "Sander", "Terry", "Vincent", "Wace",
    "Waleran", "Walkelin", "Walran", "Warner", "Wat", "Watkin", "Wymond",
    # women (the index prints them as first-class headwords)
    "Amice", "Avice", "Beatrice", "Catherine", "Cecilia", "Christiana",
    "Christina", "Clarice", "Constance", "Custance", "Denise", "Dionisia",
    "Edith", "Ela", "Elizabeth", "Eva", "Felice", "Gillian", "Gilliana",
    "Gunnora", "Hawise", "Hilary", "Idonea", "Idony", "Iseult", "Isolda",
    "Joanna", "Johanna", "Juliana", "Lettice", "Letitia", "Lucy", "Mabel",
    "Millicent", "Nichola", "Parnel", "Petronilla", "Philippa", "Roesia",
    "Rohese", "Rose", "Sabina", "Sara", "Sarah", "Sibyl", "Sybil", "Thomasin",
}

# Latin-inflected forename forms -> English head. Closed list of the standard
# chancery names; covers nominative/genitive/dative/accusative spellings.
LATIN_FORENAMES = {
    "Willelmus": "William", "Willelmi": "William", "Willelmo": "William",
    "Willelmum": "William", "Wilhelmus": "William",
    "Johannes": "John", "Johannis": "John", "Johanni": "John",
    "Johannem": "John", "Johanne": "John",
    "Ricardus": "Richard", "Ricardi": "Richard", "Ricardo": "Richard",
    "Ricardum": "Richard",
    "Robertus": "Robert", "Roberti": "Robert", "Roberto": "Robert",
    "Robertum": "Robert",
    "Henricus": "Henry", "Henrici": "Henry", "Henrico": "Henry",
    "Henricum": "Henry",
    "Hugo": "Hugh", "Hugonis": "Hugh", "Hugoni": "Hugh", "Hugonem": "Hugh",
    "Rogerus": "Roger", "Rogeri": "Roger", "Rogero": "Roger",
    "Rogerum": "Roger",
    "Thome": "Thomas", "Thomam": "Thomas",
    "Petrus": "Peter", "Petri": "Peter", "Petro": "Peter", "Petrum": "Peter",
    "Walterus": "Walter", "Walteri": "Walter", "Waltero": "Walter",
    "Walterum": "Walter",
    "Galfridus": "Geoffrey", "Galfridi": "Geoffrey", "Galfrido": "Geoffrey",
    "Radulphus": "Ralph", "Radulphi": "Ralph", "Radulpho": "Ralph",
    "Radulfus": "Ralph",
    "Nicholaus": "Nicholas", "Nicholai": "Nicholas", "Nicholao": "Nicholas",
    "Radulfo": "Ralph", "Radulfi": "Ralph", "Radulfum": "Ralph",
    "Reginaldus": "Reginald", "Reginaldi": "Reginald", "Reginaldo": "Reginald",
    "Galfridum": "Geoffrey", "Philippum": "Philip", "Thoma": "Thomas",
    "Hugone": "Hugh", "Alanus": "Alan", "Alano": "Alan",
    "Godefridus": "Godfrey", "Godefrido": "Godfrey",
    "Bertramo": "Bertram", "Andree": "Andrew", "Simone": "Simon",
    "Ernaldus": "Ernald", "Ernaldo": "Ernald",
    "Simonis": "Simon", "Simoni": "Simon", "Simonem": "Simon",
    "Ade": "Adam", "Adae": "Adam",
    "Philippus": "Philip", "Philippi": "Philip", "Philippo": "Philip",
    "Edmundus": "Edmund", "Edmundi": "Edmund", "Edmundo": "Edmund",
    "Stephanus": "Stephen", "Stephani": "Stephen", "Stephano": "Stephen",
    "Gilbertus": "Gilbert", "Gilberti": "Gilbert", "Gilberto": "Gilbert",
    "Edwardus": "Edward", "Edwardi": "Edward", "Edwardo": "Edward",
    "Gerardus": "Gerard",
    # women
    "Johanna": "Joan", "Margareta": "Margaret", "Margarete": "Margaret",
    "Alicia": "Alice", "Alicie": "Alice",
    "Agnete": "Agnes", "Agnetis": "Agnes",
    "Matildis": "Matilda", "Matilde": "Matilda",
    "Cecilia": "Cecily", "Cecilie": "Cecily",
    "Katerina": "Katherine", "Katerine": "Katherine",
    "Isabelle": "Isabella",
    "Alianora": "Eleanor", "Alianore": "Eleanor",
}

# The patronymic tokens are case-insensitive: the calendars capitalise them
# ("William Fiz Waryn", "Robert Fitz Walter") far more often than not, and a
# case-sensitive lowercase-only match dropped the real surname after them,
# stranding fragment-persons like "William Fitz". (le/de/of stay lower-case so
# a sentence-initial "Of"/"Le" can't be mistaken for a particle.)
PARTICLES = PARTICLE_RE

# A mangled roman numeral in surname position ("Edward ITI", "Henry IIT",
# "VIL") is a king cited in the text, not a surname. Valid numerals are a
# different case: SURNAME_STOP blocks I–X below, and a longer valid one is a
# real name ("John XXII" is the pope in the papal registers).
_VALID_ROMAN_RE = re.compile(
    r"M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})")
_ROMANISH_RE = re.compile(r"[IVXLTJl1]{2,6}")


def numeral_garble(token: str) -> bool:
    return bool(_ROMANISH_RE.fullmatch(token)
                and not _VALID_ROMAN_RE.fullmatch(token))


# A king's or a pope's number, I to XXXIX, read by its letters whatever
# their case: the build stores "Edward III" as "Edward Iii", which
# SURNAME_STOP (capitals, asked case-sensitively) and numeral_garble (no
# lower-case i) both let through, so 16 such records hold 794 entries
# (docs/review/2026-11-09-the-king-is-no-joy.md). The pattern is
# etl.indexrefs' refusal at the harvest (#150), so the two agree.
_REGNAL_NUMERAL_RE = re.compile(r"(?=[ivx])x{0,3}(?:ix|iv|v?i{0,4})")


def regnal_numeral(token: str) -> bool:
    """Are this token's letters a king's or a pope's number, I to XXXIX?"""
    letters = re.sub(r"[^a-z]", "", (token or "").lower())
    return bool(_REGNAL_NUMERAL_RE.fullmatch(letters))


# Words that are NEVER surnames in any shape.
SURNAME_STOP = {
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
    "King", "Queen", "Castle",
    "Roll", "Rolls", "Chancery", "Exchequer", "Parliament", "Easter",
    "Christmas", "Michaelmas", "Martinmas", "Candlemas", "Trinity",
    "Pentecost", "Lent", "Advent", "Sunday", "Monday", "Tuesday", "Wednesday",
    "Thursday", "Friday", "Saturday", "Membrane", "Membranes", "Calendar",
    "Patent", "Close", "Saint", "Bishop", "Archbishop",
    "Abbot", "Prior", "Earl", "Count", "Countess", "Duke", "Lord", "Lady",
    "Master", "Sir", "Pope", "God", "Christ", "Mary", "Virgin", "Holy",
    "Great", "Little", "Old", "New", "North", "South", "East", "West",
    "Item", "Vacated", "Memorandum", "Order", "Whereas", "Witness",
    # instruments: "Charter of John" is a document belonging to a man,
    # not a man named Charter, but the "X of Y" shape reads as a
    # toponymic ("John of Gaunt") and slipped through as a person
    "Charter", "Deed", "Indenture", "Bond", "Obligation", "Quitclaim",
    "Release", "Fine", "Recognisance", "Recognizance", "Schedule",
    "Statute", "Ordinance", "Petition", "Bill", "Extract", "Copy",
}

# Big place names: legitimate locative SURNAMES after a particle ("Avice de
# London", "John de York") but rejected in the weak no-particle shape and as
# forenames ("Tower of London" must not yield a person).
PLACE_SURNAMES = {
    "England", "Ireland", "Scotland", "Wales", "France", "Gascony",
    "Aquitaine", "Normandy", "Flanders", "Brittany",
    "Westminster", "London", "York", "Canterbury", "Winchester", "Norwich",
    "Lincoln", "Durham", "Ely", "Bath", "Wells", "Exeter", "Hereford",
    "Worcester", "Carlisle", "Rochester", "Chichester", "Salisbury",
    "Coventry", "Lichfield",
}

# Latin adjective heads that begin two-word surnames — from the one lexicon
# (etl.nameparts), Titlecased to match extraction-time tokens.
LATIN_SURNAME_HEADS = {h.title() for h in NP_LATIN_HEADS}

# Tokens that can open a clause and would otherwise look like a forename in
# the relaxed "X de Y" shape ("Presentation de…", "Grant of…"). Applied in
# the forename position only; SURNAME_STOP still applies to the surname.
FORENAME_STOP = SURNAME_STOP | PLACE_SURNAMES | {
    "Presentation", "Appointment", "Grant", "Pardon", "Licence", "License",
    "Mandate", "Commission", "Protection", "Exemption", "Inspeximus",
    "Confirmation", "Notification", "Ratification", "Association",
    "Signification", "Restitution", "Commitment", "Writ", "Letters", "Letter",
    "Power", "Promise", "Request", "Release", "Quitclaim", "Bond", "Fine",
    "Acknowledgment", "Enrolment", "Acquittance", "Assignment", "Surrender",
    # "by writing of John ..." minted 32 persons named "Writing of X" (175
    # entries served); "Dower" leaked once the same way. Owner-flagged.
    "Writing", "Writings", "Dower", "Pourparty",
    "Demise", "Lease", "Livery", "Petition", "Inquisition", "Safe", "Simple",
    "Conduct", "Aid", "Oath", "Homage", "Fealty", "Respite", "Custody",
    "Keeping", "Wardship", "Marriage", "Presentation", "Provision",
    "The", "To", "By", "In", "At", "Of", "For", "And", "From", "With", "On",
    "After", "Before", "Also", "Like", "This", "That", "These", "Those",
    "Justices", "Justice", "Sheriff", "Sheriffs", "Escheator", "Keeper",
    "Bailiff", "Bailiffs", "Constable", "Mayor", "Citizens", "Burgesses",
    "Men", "Man", "Merchants", "Merchant", "Prior", "Prioress", "Abbess",
    "Convent", "Church", "Hospital", "House", "Manor", "Town", "City",
    "County", "Honor", "Honour", "Isle", "Port", "Ports", "Tower", "Bridge",
    "Teste", "Rex", "Pro", "Item", "Eodem", "Mandatum", "Memorandum",
    # descriptors / Latin titles that precede "de X" but are not forenames
    "Jew", "Jews", "Abbas", "Episcopus", "Comes", "Magister", "Frater",
    "Dominus", "Domina", "Regina", "Soror", "Capellanus", "Clericus",
    # English/French honorifics that precede "de X" but are not forenames
    # ("Dame de Holand", "Frier le Fitz", "Brother de Novo Mercato")
    "Dame", "Frier", "Friar", "Brother", "Sieur", "Sire", "Monsire", "Mons",
    # Latin clause-openers seen capitalized mid-entry
    "Cum", "Quia", "Quod", "Datum", "Salutem", "Nos", "Per", "Ad", "Et",
    "Si", "Sed", "Unde", "Ideo", "Sicut", "Vobis", "Inde", "Postea",
    "Coram", "Sciatis", "Noveritis", "Volumus", "Concessimus",
    # compound place names whose first token mimics a forename
    "Havering", "Stratford", "Barking", "Kingston", "Newcastle",
}

# Relaxed forenames must not look like abstract nouns (Exemplification,
# Attornment…) — generalizes the act-word stoplist to unseen vocabulary.
_NOUNISH_SUFFIXES = ("tion", "ment", "ence", "ance", "ship", "ness", "hood")

# Forename + particle + Surname (optionally a Latin two-word surname)
_PARTICLE_RE = re.compile(
    rf"\b(?P<fore>[A-Z][a-z]+)\s+(?P<part>{PARTICLES})\s+"
    r"(?P<sur>[A-Z][A-Za-z'’-]{2,})(?:\s+(?P<sur2>[A-Z][A-Za-z'’-]{2,}))?"
)
# Plain Forename Surname
_PLAIN_RE = re.compile(
    r"\b(?P<fore>[A-Z][a-z]+)\s+(?P<sur>[A-Z][A-Za-z'’-]{2,})\b"
)

# Sackville / Aubry surname variant patterns (spellings present in
# REF/sackville_entries.csv and REF/aubry_entries.csv).
SACKVILLE_RE = re.compile(
    r"\b(?:(?P<fore>[A-Z][a-z]+)\s+)?de\s+(?P<sur>"
    r"S[aou]u?[ck]+e?[uv][iy]l+[aey]*)\b"
)
AUBRY_RE = re.compile(
    r"\b(?P<fore>[A-Z][a-z]+)\s+(?P<sur>Aubr(?:ey|ay|y|i|ee))\b"
)


def _lower_words(s: str) -> str:
    """Lowercase, drop apostrophes, keep word boundaries — callers tokenize the
    result to strip name particles, so this deliberately does NOT collapse to a
    single key. For comparing one name to another use textnorm.fold_name."""
    return collapse_ws(s).lower().replace("'", "").replace("’", "")


_PARTICLE_TOKENS = PARTICLE_TOKENS


def _person_key(s: str) -> str:
    """Grouping key: fold + drop particles, so 'Margaret Holt' and
    'Margaret de Holt' aggregate as one person (display keeps the particle)."""
    return " ".join(t for t in _lower_words(s).split() if t not in _PARTICLE_TOKENS)


_SAINT_BEFORE_RE = re.compile(r"(?:St\.|Saint|SS\.)\s*$")


def _saint_prefixed(text: str, pos: int) -> bool:
    """True if the name match is preceded by 'St.'/'Saint' (e.g. the
    'hospital of St. John of Jerusalem' — not a person mention)."""
    return bool(_SAINT_BEFORE_RE.search(text, max(0, pos - 8), pos))


def _sentence_start(text: str, pos: int) -> bool:
    j = pos - 1
    while j >= 0 and text[j] in " \n\t":
        j -= 1
    if j < 0:
        return True
    return text[j] in ".;:?!"


def _singular(word: str) -> str:
    """The singular of an English plural, well enough to test a stop list.

    Not morphology, just enough to stop "Writs" where "Writ" is stopped:
    -ies to -y, -sses/-ches/-shes to their stem, a trailing -s otherwise.
    """
    low = word
    if low.endswith("ies") and len(low) > 4:
        return low[:-3] + "y"
    for end in ("sses", "ches", "shes", "xes"):
        if low.endswith(end):
            return low[:-2]
    if low.endswith("s") and not low.endswith("ss"):
        return low[:-1]
    return low


def _resolve_forename(fore: str, strict: bool) -> str | None:
    """English head for a forename token, or None to reject.

    strict=False (strong particle shapes): accept the whitelist, Latin forms
    (normalized), or any plausible capitalized token of 3+ letters that is not
    stop-listed and not noun-shaped. strict=True (plain shape and the weak
    'of' particle): whitelist ∪ Latin only.
    """
    if fore in FORENAMES:
        return fore
    if fore in LATIN_FORENAMES:
        return LATIN_FORENAMES[fore]
    # generic Latin de-inflection: Reginaldo/Bertramus… -> whitelist stem
    for suf in ("us", "um", "o", "i", "e"):
        if fore.endswith(suf) and fore[:-len(suf)] in FORENAMES:
            return fore[:-len(suf)]
    if strict:
        return None
    # The plural of a stopped word is stopped. FORENAME_STOP holds the act
    # words as the calendars print them in the singular, so Writ, Order and
    # Grant were rejected while Writs, Orders and Grants were accepted as
    # forenames: "WRITS DE WARANTIA CARTE" yielded a man called Writs de
    # Warantia. Derived from the list rather than doubling it, so a word added
    # there is stopped in both numbers.
    if len(fore) < 3 or fore in FORENAME_STOP or _singular(fore) in FORENAME_STOP:
        return None
    if fore.endswith(_NOUNISH_SUFFIXES):
        return None
    return fore


# A run of shouted words, which in these volumes is a printed heading. The
# editors set the SUBJECT of an inquisition in capitals and then describe them
# in ordinary case: "199. FINA, LATE THE WIFE OF WILLIAM DE TWAMHULL alias DE
# TWAMHELLE. Writ, 8 April ...". Both patterns below want Titlecase, so the
# one person the document is ABOUT was the one person it never extracted.
# Two letters is enough for the first word, because the particle itself is
# two: "alias DE TWAMHELLE" is the source declaring an alternative surname,
# and requiring three left it shouted and unreadable.
_ROMAN_ONLY = re.compile(r"[IVXLCDM]{1,7}")
_SHOUTED = re.compile(r"\b[A-Z][A-Z'’-]{1,}(?:[ ,]+[A-Z][A-Z'’-]{1,}){1,}")
# Words that must go back to lower case, or the particle pattern cannot see
# them: "WILLIAM DE TWAMHULL" softened naively gives "William De Twamhull",
# and the particle is `de`, not `De`.
_SOFT_LOWER = PARTICLE_TOKENS | {
    "the", "of", "late", "wife", "widow", "son", "daughter", "and", "alias",
    "sometime", "his", "her", "deceased",
}


def soften_shouting(text: str) -> str:
    """Printed capitals back to the case the rest of the entry is written in.

    Only inside a run of two or more shouted words, so an ordinary initial or
    a Roman numeral is untouched. Non-names come out unharmed because they
    still have to pass the name patterns afterwards: ROTULUS PATENTIUM becomes
    "Rotulus Patentium", which is not a forename followed by a surname, and
    JUSTICIARIIS ITINERANTIBUS likewise.
    """
    def one(m):
        # Everything shouted is softened, because the names worth recovering
        # are exactly the uncommon ones a lexicon does not hold: Fina, Avice,
        # Sarra, Dionysia. Gating on a known forename lost Fina, who is the
        # reason this exists. The non-names are refused afterwards by the
        # checks that refuse them in ordinary prose.
        words = m.group(0).split(" ")
        out = []
        for word in words:
            bare = word.strip(",.;:").lower()
            if bare in _SOFT_LOWER:
                out.append(word.lower())
            elif _ROMANISH_RE.fullmatch(word.strip(",.;:")):
                # "EDWARD III" softened naively gives "Edward Iii", a regnal
                # number reading as a surname, and worse: numeral_garble()
                # recognises IIT and not Iit, so capitalising a misread
                # numeral walks it straight past the guard that exists to
                # stop it. Anything numeral-shaped stays shouted, garbled
                # ones included, because those are the ones that matter.
                out.append(word)
            else:
                out.append(word.capitalize())
        return " ".join(out)
    return _SHOUTED.sub(one, text)


def extract_candidates(text: str):
    """Yield (display_name, kind) candidate mentions from one entry text."""
    # Softened first, so a shouted heading is read like any other sentence.
    # 5,079 entries carry one, and they are not spread evenly: 17% of the
    # Liberate Rolls and 10% of the Inquisitions Post Mortem, where the
    # shouted name is the subject of the inquisition.
    text = soften_shouting(text)
    seen_spans = []
    for m in _PARTICLE_RE.finditer(text):
        # 'of' is the weak particle ("Basset of Luffenham", "Bardi of
        # Florence" are lineage/company refs, not forename+surname) — it keeps
        # the strict whitelist; de/de la/del/atte/le get the relaxed rule.
        strict = m.group("part") == "of"
        fore = _resolve_forename(m.group("fore"), strict=strict)
        sur = m.group("sur")
        if fore is None:
            continue
        if sur in SURNAME_STOP or numeral_garble(sur):
            continue
        # a forename-shaped surname is noise after de/le/atte ("John de
        # William") but is the NORM for patronymics: fitz Payn, fitz Walter.
        if sur in FORENAMES and "fitz" not in m.group("part") \
                and "fiz" not in m.group("part") and "fuiz" not in m.group("part"):
            continue
        if _saint_prefixed(text, m.start()):
            continue
        # keep the second token only for Latin compound surnames
        if sur in LATIN_SURNAME_HEADS and m.group("sur2") \
                and m.group("sur2") not in SURNAME_STOP:
            sur = f"{sur} {m.group('sur2')}"
        name = collapse_ws(f"{fore} {m.group('part')} {sur}")
        seen_spans.append((m.start(), m.end()))
        yield name, "particle"
    for m in _PLAIN_RE.finditer(text):
        s, e = m.start(), m.end()
        if any(s < pe and e > ps for ps, pe in seen_spans):
            continue
        fore = _resolve_forename(m.group("fore"), strict=True)
        sur = m.group("sur")
        if fore is None:
            continue
        if sur in SURNAME_STOP or sur in PLACE_SURNAMES \
                or sur in FORENAMES or sur in LATIN_FORENAMES:
            continue
        # particle surnames handled above; reject lowercase-ish or short
        if sur.lower() in {"son", "the", "his", "her"}:
            continue
        if _saint_prefixed(text, s):
            continue
        if _sentence_start(text, s):
            continue
        yield collapse_ws(f"{fore} {sur}"), "plain"


def extract_forced(text: str):
    """Yield (canonical_name, surface_form) for Sackville/Aubry mentions."""
    for m in SACKVILLE_RE.finditer(text):
        fore = m.group("fore")
        if fore and fore not in FORENAMES and fore not in {"Dame", "Monsire"}:
            fore = None
        if not fore:
            # surname-only mention — no person to anchor it to; skip rather
            # than fabricate a "de Sackville (family)" pseudo-person.
            continue
        canon = f"{fore} de Sackville"
        surface = collapse_ws(m.group(0))
        yield canon, surface
    for m in AUBRY_RE.finditer(text):
        fore = m.group("fore")
        if fore not in FORENAMES:
            continue
        canon = f"{fore} Aubry"
        yield canon, collapse_ws(m.group(0))


class PersonAggregator:
    def __init__(self):
        # fold_key -> {display variants -> count}, entry ids
        self.variants: dict[str, dict[str, int]] = {}
        self.entries: dict[str, set[int]] = {}
        self.forced: set[str] = set()

    def _bump(self, key: str, name: str, entry_id: int):
        vmap = self.variants.setdefault(key, {})
        vmap[name] = vmap.get(name, 0) + 1
        self.entries.setdefault(key, set()).add(entry_id)

    def feed(self, entry_id: int, text: str):
        for name, _kind in extract_candidates(text):
            self._bump(_person_key(name), name, entry_id)
        for canon, surface in extract_forced(text):
            key = "forced::" + _person_key(canon)
            self.forced.add(key)
            self._bump(key, surface, entry_id)
            # remember canonical display
            self.variants[key].setdefault("__canon::" + canon, 0)

    def finalize(self):
        """Return list of person dicts: canonical_name, variants, entry_ids."""
        persons = []
        for key, ents in self.entries.items():
            is_forced = key in self.forced
            if not is_forced and len(ents) < MIN_ENTRIES:
                continue
            vmap = self.variants[key]
            canon = None
            surface = {}
            for v, c in vmap.items():
                if v.startswith("__canon::"):
                    canon = v.split("::", 1)[1]
                else:
                    surface[v] = c
            if canon is None:
                canon = max(surface.items(), key=lambda kv: (kv[1], kv[0]))[0]
            persons.append({
                "canonical_name": canon,
                "variants": surface,
                "entry_ids": sorted(ents),
                "forced": is_forced,
            })
        persons.sort(key=lambda p: (-len(p["entry_ids"]), p["canonical_name"]))
        kept, forced_extra = [], []
        for p in persons:
            if len(kept) < MAX_PERSONS:
                kept.append(p)
            elif p["forced"]:
                forced_extra.append(p)
        return kept + forced_extra

_VOWELS = set("aeiouyAEIOUY")


# A lower-case letter followed by TWO or more capitals: the scanner losing
# the case part way through a word. One capital is a real form
# (FitzWalter), two is "BoxxsTED".
_CASE_FLIP_RE = re.compile(r"[a-z][A-Z]{2,}")


def suspicious_surname(surname: str | None) -> bool:
    """Shapes no printed surname takes: a mangled numeral, a one or two letter
    stub ("St" from "St. Albans"), or three-plus letters with no vowel at all
    ("Wvght", "Scct", "THR"). SHAPE ONLY — some real names look like this
    ("Eu", the Norman county), so callers must clear a candidate against the
    printed indexes before acting. Detection, not judgment."""
    s = (surname or "").strip()
    if not s or not s.replace("-", "").replace("'", "").isalpha():
        return False
    if numeral_garble(s):
        return True
    if len(s) <= 2:
        return True
    # A run of capitals AFTER a lower-case letter is the scanner losing the
    # case half way through a word: BoxxsTED, CoTINcHAm, FirzJoHANn. Two or
    # more, because ONE capital after lower case is a real medieval form
    # (FitzWalter, and the Titlecase second half of any compound), and those
    # must survive.
    if _CASE_FLIP_RE.search(s):
        return True
    return not (set(s) & _VOWELS)
