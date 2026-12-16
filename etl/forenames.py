"""Forename equivalence: one key per medieval name across all its forms.

The same person appears as Bartholomew / Bartholomeus / Bartholomeo /
Bartholomeum (Latin case endings), or Ralph / Rafe / Rauf / Radulphus
(vernacular + Latin). ``forename_key()`` maps every such form to one
lowercase canonical key so search and display-time grouping can treat them
as the same name. Built on the extraction-time tables in etl/persons.py,
plus vernacular doublets the chancery uses interchangeably.

Deliberately NOT equated: Margaret/Margery, Isabel-as-Elizabeth, Gerard/
Gerald — historically distinct (or contested) identities stay separate.
"""

from __future__ import annotations

from .persons import FORENAMES, LATIN_FORENAMES

# Vernacular doublets and Latin forms missing from the extraction table.
_EXTRA: dict[str, str] = {
    # Latin case-forms
    "Bartholomeus": "Bartholomew", "Bartholomei": "Bartholomew",
    "Bartholomeo": "Bartholomew", "Bartholomeum": "Bartholomew",
    "Laurencius": "Laurence", "Laurencii": "Laurence",
    "Laurencio": "Laurence", "Laurentius": "Laurence",
    "Mauricius": "Maurice", "Mauricio": "Maurice",
    "Michaelis": "Michael", "Michaele": "Michael",
    "Jacobus": "James", "Jacobi": "James", "Jacobo": "James",
    "Andreas": "Andrew", "Andrea": "Andrew",
    "Davidis": "David",
    "Eustachius": "Eustace", "Eustachio": "Eustace",
    "Gervasius": "Gervase", "Gervasio": "Gervase",
    "Alexandri": "Alexander", "Alexandro": "Alexander",
    "Martinus": "Martin", "Martini": "Martin", "Martino": "Martin",
    "Paulus": "Paul", "Paulo": "Paul",
    "Humfridus": "Humphrey", "Humfrido": "Humphrey",
    "Theobaldus": "Theobald", "Theobaldo": "Theobald",
    "Baldewinus": "Baldwin", "Baldewino": "Baldwin",
    "Bernardus": "Bernard", "Bernardi": "Bernard", "Bernardo": "Bernard",
    "Arnaldus": "Arnold", "Arnaldo": "Arnold",
    # vernacular doublets
    "Rafe": "Ralph", "Rauf": "Ralph", "Ralf": "Ralph", "Raulf": "Ralph",
    "Piers": "Peter", "Peers": "Peter", "Peres": "Peter", "Pers": "Peter",
    "Reynold": "Reginald", "Reynaud": "Reginald", "Reynald": "Reginald",
    "Lawrence": "Laurence",
    "Sampson": "Samson",
    "Randolph": "Ranulph", "Ranulf": "Ranulph", "Randulph": "Ranulph",
    "Payn": "Pain",
    "Denys": "Denis",
    "Geffrey": "Geoffrey", "Jeffrey": "Geoffrey", "Geoffroy": "Geoffrey",
    "Wauter": "Walter",
    "Stephan": "Stephen", "Esteven": "Stephen",
    "Nichol": "Nicholas", "Nicol": "Nicholas",
    "Gillebert": "Gilbert",
    "Will": "William", "Williem": "William", "Guillaume": "William",
    "Johan": "John", "Jon": "John",
    "Henri": "Henry", "Herry": "Henry",
    "Richart": "Richard", "Ricard": "Richard",
    # women
    "Maud": "Matilda", "Mold": "Matilda", "Mahaut": "Matilda",
    "Matillis": "Matilda", "Maude": "Matilda",
    "Isabel": "Isabella", "Ysabel": "Isabella", "Ysabella": "Isabella",
    "Johane": "Joan", "Jone": "Joan", "Johanne (f)": "Joan",
    "Alis": "Alice", "Alys": "Alice",
    "Katerin": "Katherine", "Catherine": "Katherine",
    "Kateryne": "Katherine", "Katharine": "Katherine",
    "Alienor": "Eleanor", "Alianor": "Eleanor", "Elianora": "Eleanor",
    "Cecile": "Cecily", "Sisley": "Cecily",
    "Margerie": "Margery",
    "Emme": "Emma",
    "Avis": "Avice", "Avicia": "Avice",
    "Custance": "Constance", "Constancia": "Constance",
    "Sibilla": "Sibyl", "Sibille": "Sibyl", "Sybil": "Sibyl",
}

EQUIV: dict[str, str] = {}
for _src, _dst in list(LATIN_FORENAMES.items()) + list(_EXTRA.items()):
    EQUIV[_src.lower()] = _dst.lower()

# The refusals above, said once as KEYS so a machine can read them. The
# docstring has kept these apart for years on historical grounds rather than
# orthographic ones, and `etl.forenameforms` derives its pairs from what the
# editors printed, which includes the odd volume that prints one of these as a
# spelling of the other. A derivation must not be able to overturn a judgement
# by out-voting it, so a pair named here is written out as `uncertain` with the
# refusal quoted and is never folded. Ordered pairs, sorted, so a lookup cannot
# depend on which way round the caller asked.
NEVER_ONE_NAME: frozenset = frozenset({
    ("margaret", "margery"),
    ("elizabeth", "isabella"),
    ("gerald", "gerard"),
    # the two the shape test was measured against: not in the docstring, but a
    # name key that grouped these would merge half the men with half the women
    ("joan", "john"),
    ("alan", "ellen"),
})

_CANON_LC = {n.lower() for n in FORENAMES} | set(EQUIV.values())

# Latin endings tried longest-first by the fallback stemmer.
_LATIN_ENDINGS = ("ius", "ium", "us", "um", "io", "ii", "o", "i", "e", "a")

# Consonant skeleton -> canonical, for vowel-swap spellings the explicit maps
# miss (Bartholomew/Bartholemew, Reynold/Reynald). Built only for canonicals
# whose consonant frame is UNIQUE among the set, so distinct names that happen
# to share a frame are never merged. Short frames (<4) are excluded as too
# collision-prone (would merge John/Joan, Alan/Ellen...).
_VOW = set("aeiouy")


def _consk(s: str) -> str:
    out = []
    for ch in s.lower():
        if ch.isalpha() and ch not in _VOW:
            if not out or out[-1] != ch:
                out.append(ch)
    return "".join(out)


_CONSK_CANON: dict[str, str] = {}
_seen_consk: dict[str, int] = {}
for _c in _CANON_LC:
    _k = _consk(_c)
    if len(_k) >= 4:
        _seen_consk[_k] = _seen_consk.get(_k, 0) + 1
for _c in _CANON_LC:
    _k = _consk(_c)
    if len(_k) >= 4 and _seen_consk[_k] == 1:
        _CONSK_CANON[_k] = _c


_DERIVED: dict[str, str] | None = None


def derived_forms() -> dict:
    """The spellings the EDITORS themselves filed as one name.

    Derived by `etl.forenameforms` from the calendars' own brackets
    ("Ermentrude ( Ermetruda )") and the General Indexes' See-references, and
    read from `data/aalt/forename_forms.csv` once, at first use. Only the rows
    the editors settled, so a proposal folds nothing until a human confirms it.

    Read lazily rather than at import because this module is imported by the
    index parser that helps BUILD that file, and a file read at import time is
    a file read before the pass that writes it has run."""
    global _DERIVED
    if _DERIVED is None:
        try:
            from .forenameforms import load
            _DERIVED = {k: v.strip().lower() for k, v in load().items()}
        except Exception:              # pragma: no cover - a checkout without it
            _DERIVED = {}
    return _DERIVED


def forename_key(name: str | None) -> str:
    """Lowercase canonical key for a forename in any of its forms.

    Unknown names fall back to themselves, after one conservative attempt to
    strip a Latin case ending when the stem unambiguously prefixes a single
    known canonical name (Bartholome- -> bartholomew)."""
    if not name:
        return ""
    low = name.strip().lower().rstrip("'’")
    if low in EQUIV:
        return EQUIV[low]
    if low in _CANON_LC:
        return low
    # The editors' own filing, asked after the hand-kept map and the canonical
    # names so that a derivation can add spellings but never overturn a
    # judgement. ONE hop, and the headword it hands back is then settled by the
    # ordinary rules and not by the file again: chaining A to C through B is how
    # 41,857 people once ended up under a key that was not the sound of their
    # name. Settling the headword is not optional. The editors print Milicent
    # and this project's own table spells it Millicent, so a hop that stopped at
    # the headword filed Milisanta under `milicent` and Milicent itself under
    # `millicent`, which is two keys for one woman and the whole point missed.
    got = derived_forms().get(low)
    return _settled_key(got if got and got != low else low)


def _settled_key(low: str) -> str:
    """The key the hand-kept rules give a spelling: the map, the canonical
    names, and the two fallbacks. Everything forename_key did before the
    editors' own file was consulted, and what settles that file's headwords."""
    if low in EQUIV:
        return EQUIV[low]
    if low in _CANON_LC:
        return low
    for end in _LATIN_ENDINGS:
        if low.endswith(end) and len(low) - len(end) >= 5:
            stem = low[: -len(end)]
            hits = [c for c in _CANON_LC
                    if c.startswith(stem) or stem.startswith(c)]
            if len(set(hits)) == 1:
                return hits[0]
            break
    # vowel-swap fallback: same consonant frame as exactly one canonical name
    # (Bartholemew -> bartholomew) without merging distinct names
    ck = _consk(low)
    if ck in _CONSK_CANON:
        return _CONSK_CANON[ck]
    return low


def same_forename(a: str | None, b: str | None) -> bool:
    ka, kb = forename_key(a), forename_key(b)
    return bool(ka) and ka == kb


# Canonical female forenames (after forename_key normalisation), so a married
# woman can be shown under both her natal and married surnames. Conservative:
# only unambiguously female names, since the key drives a name-display change.
FEMALE_FORENAMES = frozenset({
    "margaret", "mary", "isabella", "joan", "alice", "matilda", "katherine",
    "eleanor", "cecily", "margery", "emma", "avice", "constance", "sibyl",
    "elizabeth", "agnes", "juliana", "beatrice", "hawise", "edith", "isolde",
    "christiana", "amice", "lucy", "sarah", "rohese", "ada", "basilia",
    "idonea", "philippa", "eve", "petronilla", "mabel", "clemence", "avelina",
    "gunnora", "denise", "felicia", "nichola", "maud", "amabel", "alianora",
    "isabel", "joanna", "sybil",
})


def is_female_forename(name: str | None) -> bool:
    """True if the forename is recognisably a woman's name (any spelling)."""
    return forename_key(name) in FEMALE_FORENAMES


# Rarer medieval given names the extraction tables miss, so is_forename does not
# misread a bare one as a surname. Lowercased; conservative (only clear forenames).
_EXTRA_GIVEN = frozenset({
    "aymer", "odo", "drogo", "drew", "reyner", "reiner", "rainer", "ingelram",
    "ingram", "engelard", "wymarc", "wymark", "saer", "saher", "fulco", "fulk",
    "wischard", "guichard", "almaric", "amaury", "aumary", "pharamus", "terric",
    "theodoric", "jordan", "brian", "guy", "ivo", "jocelin", "joscelin",
    "jollan", "nigel", "norman", "savaric", "walerand", "wymund", "conan",
    "hamelin", "gerin", "baldric", "roland", "warner", "drewe", "engelram",
    "pagan", "phelip", "anketil", "elias", "ellis", "germayn", "germain",
    "miles", "milo", "fromund", "grimbald", "imbert", "joce", "lucas",
    "marmaduke", "oliver", "osbert", "pateshull", "ralf", "raoul", "warin",
    "fulco", "hamo", "hamon", "herbrand", "isembard", "lievin", "manser",
    "phelip", "raynald", "reynold", "sampson", "sayer", "siward", "wace",
})


# Every recognisable forename, lowercased — canonical + female + rare given
# names. THE membership set for "is this token a forename?" checks; the printed-
# index parser uses it too (it used to carry an independent 178-name list).
ALL_FORENAMES_LC = frozenset(_CANON_LC) | FEMALE_FORENAMES | _EXTRA_GIVEN

# The high-frequency names: a match on one of these is WEAK evidence that two
# records are the same person (half the male population shares them). Used by
# the resolution layer to demand corroboration before proposing a merge.
COMMON_FORENAMES_LC = frozenset({
    "john", "william", "robert", "richard", "thomas", "henry", "walter",
    "roger", "ralph", "hugh", "geoffrey", "nicholas", "adam", "peter",
    "simon", "gilbert", "reginald", "philip", "stephen", "alan", "hamo",
    "james", "edmund", "andrew",
})


def is_forename(name: str | None) -> bool:
    """True if the token is a recognised medieval forename (male or female, in
    any spelling). Used to tell a bare surname ('Stuteville') from a bare
    forename ('John') when a name has only one token."""
    if not name:
        return False
    k = forename_key(name)
    return (k in _CANON_LC or k in FEMALE_FORENAMES or k in _EXTRA_GIVEN
            or name.strip().lower().rstrip("'’") in _EXTRA_GIVEN)
