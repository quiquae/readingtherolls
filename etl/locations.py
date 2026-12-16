"""Location normalization + OS gazetteer geocoding (OSGB36 -> WGS84)."""

from __future__ import annotations

import csv
import re
import sys

from .osgb import osgb_to_wgs84
from .placewords import strip_bleed

# Medieval/abbreviated spelling -> canonical modern name (keys lowercase,
# no trailing punctuation). Mined from scripts/ref/ref/processing/locations.py
# and extended with abbreviations seen in the corpus.
VARIANT_MAP: dict[str, str] = {
    "westminster": "Westminster",
    "westm": "Westminster",
    "westm'": "Westminster",
    "westmon": "Westminster",
    "westmonasterium": "Westminster",
    "city of westminster": "Westminster",
    "london": "London",
    "lond": "London",
    "lond'": "London",
    "londonia": "London",
    "the tower of london": "Tower of London",
    "tower of london": "Tower of London",
    "the tower": "Tower of London",
    "york": "York",
    "ebor": "York",
    "ebor'": "York",
    "eboracum": "York",
    "canterbury": "Canterbury",
    "cantuar": "Canterbury",
    "cantuar'": "Canterbury",
    "windsor": "Windsor",
    "wyndesore": "Windsor",
    "windesore": "Windsor",
    "windesor": "Windsor",
    "windsor castle": "Windsor",
    "woodstock": "Woodstock",
    "wodestok": "Woodstock",
    "clarendon": "Clarendon",
    "sheen": "Sheen",
    "shene": "Sheen",
    "eltham": "Eltham",
    "kenilworth": "Kenilworth",
    "kenillworth": "Kenilworth",
    "nottingham": "Nottingham",
    "northampton": "Northampton",
    "gloucester": "Gloucester",
    "lincoln": "Lincoln",
    "stamford": "Stamford",
    "reading": "Reading",
    "sonning": "Sonning",
    "marlborough": "Marlborough",
    "merleberg": "Marlborough",
    "mortlake": "Mortlake",
    "kings langley": "Kings Langley",
    "king's langley": "Kings Langley",
    "langley": "Kings Langley",
    "odiham": "Odiham",
    "guildford": "Guildford",
    "guldeford": "Guildford",
    "winchester": "Winchester",
    "wynton": "Winchester",
    "wyntonia": "Winchester",
    "salisbury": "Salisbury",
    "sarisberie": "Salisbury",
    "sarum": "Salisbury",
    "new sarum": "Salisbury",
    "colchester": "Colchester",
    "berwick": "Berwick-upon-Tweed",
    "berwick upon tweed": "Berwick-upon-Tweed",
    "berwick-upon-tweed": "Berwick-upon-Tweed",
    "berwick-on-tweed": "Berwick-upon-Tweed",
    "newcastle": "Newcastle upon Tyne",
    "newcastle upon tyne": "Newcastle upon Tyne",
    "newcastle-upon-tyne": "Newcastle upon Tyne",
    "newcastle-on-tyne": "Newcastle upon Tyne",
    "bristol": "Bristol",
    "cambridge": "Cambridge",
    "oxford": "Oxford",
    "oxonia": "Oxford",
    "norwich": "Norwich",
    "coventry": "Coventry",
    "leicester": "Leicester",
    "warwick": "Warwick",
    "hereford": "Hereford",
    "worcester": "Worcester",
    "chester": "Chester",
    "dublin": "Dublin",
    "calais": "Calais",
    "king's cliffe": "King's Cliffe",
    "kings cliffe": "King's Cliffe",
    "clive": "King's Cliffe",
    "st. albans": "St Albans",
    "st albans": "St Albans",
    "waltham holy cross": "Waltham Holy Cross",
    "waltham": "Waltham Holy Cross",
    "new temple": "New Temple, London",
    "new temple, london": "New Temple, London",
    "the new temple": "New Temple, London",
    # lordship/title places whose spelling varies in the rolls (hand-verified),
    # so "lord of Glammorgan/Glaumorgan" collapses to "lord of Glamorgan"
    "glamorgan": "Glamorgan",
    "glammorgan": "Glamorgan",
    "glaumorgan": "Glamorgan",
    "glomorgan": "Glamorgan",
}

_PAREN_RE = re.compile(r"\s*\([^)]*\)\s*")
_WS_RE = re.compile(r"\s+")
# A trailing regnal year wrongly appended to a dating place ("Westminster. 11
# Edw. II", "Westminster, 10 Edward II"): a separator, a number, a monarch, and
# an optional roman/ordinal. The leading number disambiguates from real names.
_REGNAL_RE = re.compile(
    r"[\s,.;]+\d{1,3}\s+"
    r"(?:Edw(?:ard)?|Hen(?:ry)?|Ric(?:hard)?|Joh(?:n)?|Steph(?:en)?|Will(?:iam)?|Hy)"
    r"\.?(?:\s+(?:[IVXivx]{1,4}|[1-8]))?\.?\s*$", re.IGNORECASE)
# A trailing AD year in the corpus range, e.g. "Westminster, 1334".
_TRAIL_YEAR_RE = re.compile(r"[\s,.;]+1[23]\d{2}\.?\s*$")


# Hyphen words that signal a *real* compound place-name, not a scan line-break.
_HYPHEN_CONNECTORS = {"on", "upon", "le", "la", "en", "cum", "super", "sub",
                      "by", "in", "next", "under", "juxta", "the", "sur"}

# The same words again, read as what they are: the joints of a place name, not
# words in it. "of" belongs with them here and not above, because a hyphen
# never spells it but a name constantly does.
_JOINTS = _HYPHEN_CONNECTORS | {"of"}


def _dehyphenate(s: str) -> str:
    """Join a word split across a scanned line by a hyphen ('Berkhamp-stead' ->
    'Berkhampstead') while preserving genuine compounds (Stoke-on-Trent,
    Chapel-en-le-Frith)."""
    if "-" not in s:
        return s
    parts = re.split(r"-\s*", s)
    if len(parts) < 2:
        return s
    if any(p.strip().lower() in _HYPHEN_CONNECTORS for p in parts):
        return s
    if all(re.fullmatch(r"[A-Za-z'’]+", p.strip() or "x") for p in parts):
        return "".join(p.strip() for p in parts)
    return s


# Abbreviations that legitimately carry a dot mid-name, so a period after them is
# NOT a clause boundary ("St. Albans", "Bury St. Edmunds", "co. Norfolk").
_LOC_ABBR = {"st", "s", "ss", "ste", "co", "cap"}


def _cut_at_clause(s: str) -> str:
    """Drop a clause that runs on past the place after a sentence period:
    "Westminster. Alexander de Uneney" -> "Westminster". A period only ends the
    name when it is not an abbreviation and a capitalised word follows."""
    toks = s.split()
    out: list[str] = []
    for i, t in enumerate(toks):
        out.append(t)
        if (t.endswith(".") and t[:-1].lower().strip(",;'’") not in _LOC_ABBR
                and i + 1 < len(toks) and toks[i + 1][:1].isupper()):
            break
    return " ".join(out)


def clean_raw_location(raw: str, drop_bleed: bool = True) -> str:
    """Light cleanup of a raw header place string (keeps spelling).

    `drop_bleed=False` returns the string with everything else cleaned but the
    words the margin caught still on it. That is what `etl.placewords` counts,
    because it is deriving the rule the default applies."""
    s = raw.strip()
    # drop editorial square brackets but keep the word inside them, so an
    # unclosed "La Sauve [Majeure" reads "La Sauve Majeure"
    s = s.replace("[", " ").replace("]", " ")
    # a regnal/AD year accidentally appended to the place is not part of its name
    for _ in range(2):                       # both "…, 1334. 8 Edw. III" forms
        s2 = _REGNAL_RE.sub("", s)
        s2 = _TRAIL_YEAR_RE.sub("", s2)
        if s2 == s:
            break
        s = s2.strip()
    s = _cut_at_clause(s)                     # "Westminster. Alexander…" -> Westminster
    s = s.rstrip(".,;:")
    s = _WS_RE.sub(" ", s)
    s = _dehyphenate(s.strip())
    if drop_bleed:
        # "John Westminster" is not a place, and neither is "Westminster John".
        # The margin holds the place; when a line breaks badly it comes back
        # with the first word of the entry beside it, or goes forward with the
        # last. WHICH words those are is not a fact about forenames but about
        # this corpus, so etl.placewords asks it: a word is taken off only
        # where the rolls write the place without it. That is what keeps Rose
        # Castle, Barnard Castle, Merton Priory and Castrum Matildis whole,
        # every one of which the old "is it a forename" test took apart.
        s = strip_bleed(s)[0]
    return s.strip()


def attested_spelling(raw: str) -> str:
    """The spelling of the PLACE that this raw marginal string attests.

    A location variant is a way the place is written. When the margin also
    caught a word that is not part of the name, the spelling attested is the
    place without it: the rolls do not write Westminster "Alice Westminster",
    they write Westminster next to a woman called Alice. Recording the whole
    string files the addressee under the place's spellings, which is how the
    Westminster page came to list "Alice Westminster x2, Benedict Westminster
    x2, Christopher Westminster x2, Elias Westminster x2, Guy Westminster x2".

    Only the words the margin caught are taken off. Everything else the raw
    string holds is left exactly as the volume set it, so "Westmonasterium",
    "Westininster" and "Westminster.)" keep their own spelling, punctuation and
    casing: whether a bracket belongs in a variant list is a different question
    from whether a person's forename does, and this one has an answer."""
    kept, dropped = strip_bleed((raw or "").strip())
    return kept if dropped else (raw or "").strip()


def normalize_location(raw: str) -> str:
    """Raw header string -> canonical display name (expansion + casing)."""
    s = clean_raw_location(raw)
    no_paren = _PAREN_RE.sub(" ", s).strip().rstrip(".,")
    for cand in (s, no_paren):
        key = cand.lower().rstrip("'.")
        hit = VARIANT_MAP.get(cand.lower()) or VARIANT_MAP.get(key)
        if hit:
            return hit
    # Title-case fallback preserving small words
    words = no_paren.split() if no_paren else s.split()
    # "and" joins the two counties of a shared shrievalty ("Norfolk and
    # Suffolk"); capitalised it reads as a place name of its own.
    small = {"upon", "on", "the", "de", "la", "le", "of", "by", "next",
             "under", "in", "at", "and"}
    out = []
    for i, w in enumerate(words):
        if i > 0 and w.lower() in small:
            out.append(w.lower())
        elif w.isupper() and len(w) > 3:
            out.append(w.capitalize())
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out) if out else s


def place_fold(name: str) -> str:
    """The key for asking whether two written place names are one name.

    `fold_name` already ignores case, spacing, punctuation and accents, which
    is what a person's name needs. A place name has one more kind of noise in
    it, and the corpus is loud about it: the joint. Berwick is written
    "Berwick-upon-Tweed", "Berwick-on- Tweed" and "BerwickonTweed"; the Tower
    is written "Tower of London", "Tower London" and "Towerof London". On/upon
    and a lost "of" are not two places, and the whole difference between the
    pinned Berwick and the 1,915 entries filed away from it is the two letters
    in "upon".

    So the joints come out of the key. The vocabulary is the one this module
    already keeps for telling a compound name from a scan-break hyphen, which
    is the same fact asked the other way round, plus "of", which no hyphen
    spells and every third name uses.

    Two guards, both from things that went wrong when they were missing:

      * a word the printed indexes use to QUALIFY a place is never a joint.
        "Upper" is one letter from "super" and Upper Lambourn is not Lambourn.
      * only the FIRST word may be a misread joint. That is where the article
        stands, and "Tho Tower", "Fhe Tower" and "He Tower" are all "The
        Tower" with one letter wrong; a misread joint in the middle of a name
        was measured and refused ("Win Ter" is not "Win").

    It never returns nothing: a name made only of joints keeps its own fold,
    because "The Grove" folding to the empty string would put it with every
    other name that did."""
    from .textnorm import fold_name, misreading_of
    toks = [t for t in re.split(r"[\s\-]+", (name or "").strip()) if t]
    kept: list[str] = []
    for i, t in enumerate(toks):
        w = fold_name(t)
        if not w:
            continue
        if w in PLACE_QUALIFIERS:
            kept.append(w)
            continue
        if w in _JOINTS or (i == 0 and misreading_of(w, "the", 1)):
            continue
        kept.append(w)
    return "".join(kept) or fold_name(name or "")


def location_match_key(name: str) -> str:
    """Key used to match against the gazetteer."""
    s = name.lower().strip()
    s = s.strip("[]'\" ")
    s = s.rstrip(".,")
    s = s.replace("’", "'")
    s = _WS_RE.sub(" ", s)
    return s


class Gazetteer:
    """place_name_mapping_os.csv wrapper.

    NOTE: the file's 'latitude' column is the OSGB36 NORTHING and its
    'longitude' column is the EASTING (both metres); we convert to WGS84.

    The file's own `confidence` column says 'exact' for all 504 of its
    matches, which is true of the string the matcher found and not of the name
    it was given: 'New Temple, London' is matched 'exact' to a village called
    Temple in Midlothian. So a match is only called exact here when the name
    it matched IS the name it was asked about, and a dot whose own file
    contradicts it (etl.placeaudit) is not served at all. A refused row keeps
    its place and loses only its coordinate, so the place still has a page and
    stops appearing 500 km from itself on the map.
    """

    def __init__(self, csv_path: str, refuse: set | None = None,
                 dispute: set | None = None):
        self.by_key: dict[str, dict] = {}
        if refuse is None:
            refuse = _refused_dots(csv_path)
        self.refused: set = set(refuse)
        self.disputed: set = set(_disputed_dots(csv_path)
                                 if dispute is None else dispute)
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                med = (row.get("medieval_name") or "").strip()
                if not med:
                    continue
                key = location_match_key(med)
                if not key or key in self.by_key:
                    continue
                matched = (row.get("matched_name") or "").strip()
                northing = (row.get("latitude") or "").strip()
                easting = (row.get("longitude") or "").strip()
                lat = lon = None
                if matched and northing and easting and key not in self.refused:
                    try:
                        lat, lon = osgb_to_wgs84(float(easting), float(northing))
                    except (ValueError, OverflowError):
                        lat = lon = None
                certainty = geocode_certainty(med, matched, lat is not None,
                                              key in self.disputed)
                self.by_key[key] = {
                    "matched_name": matched or None,
                    "lat": lat,
                    "lon": lon,
                    "certainty": certainty,
                    "confidence": CERTAINTY_SCORE[certainty],
                    # a county read off a refuted dot is as wrong as the dot
                    "county": (None if lat is None
                               else (row.get("county_unitary") or "").strip()
                               or None),
                }

    def lookup(self, canonical_name: str, raw: str | None = None) -> dict | None:
        for cand in filter(None, [canonical_name, raw]):
            for key in (location_match_key(cand),
                        location_match_key(_PAREN_RE.sub(" ", cand))):
                hit = self.by_key.get(key)
                if hit and hit["lat"] is not None:
                    return hit
        return None


def _refused_dots(csv_path: str) -> set:
    """Match keys whose coordinate the gazetteer's own rows contradict.

    Derived by etl.placeaudit and overridable there by a curator. Any failure
    to work it out yields an empty set, which is the old behaviour exactly:
    an audit that cannot run must not silently unplace the map."""
    try:
        from etl.placeaudit import refuted_gazetteer_keys
        return refuted_gazetteer_keys(csv_path)
    except Exception:
        return set()


def _disputed_dots(csv_path: str) -> set:
    """Match keys whose dot the same audit ARGUES with but does not withhold.

    "Saintes" matched All Saints in Birmingham and "Rome" matched Frome in
    Somerset. Both are plainly wrong and neither is safe to unplace by rule,
    because the same shape of match is right for Newstead-in-Sherwood. So the
    dot stands and says it is uncertain, which is the one thing it was never
    able to say. Failure yields an empty set: no dot is downgraded by an audit
    that could not run."""
    try:
        from etl.placeaudit import disputed_gazetteer_keys
        return disputed_gazetteer_keys(csv_path)
    except Exception:
        return set()


# How sure the pin is, in the three words this project already uses for how
# sure a date is (`entries.date_confidence`). One vocabulary for one idea:
# a reader who has learned what an inferred date is has learned what an
# inferred pin is, and neither has to be told what 0.6 means.
#
#   exact      the coordinate is for the place the corpus named. Either
#              something IDENTIFIED it (a hand, a Wikidata item, the editors'
#              own cross-reference) or the gazetteer matched the very name it
#              was asked about.
#   inferred   the coordinate is for a name that says more or less than the
#              one asked about: "Windsor Park" matched Windsor. Right
#              neighbourhood, not necessarily the right point.
#   uncertain  something contradicts it. The gazetteer matched a different
#              word (Saintes matched All Saints in Birmingham, Rome matched
#              Frome in Somerset, Cognac matched Coynach in Aberdeenshire), or
#              the corpus itself puts the place somewhere the dot is not.
#   (none)     no coordinate at all; the place has a page and no pin.
EXACT, INFERRED, UNCERTAIN, UNPLACED = ("exact", "inferred", "uncertain", "none")
CERTAINTY = (EXACT, INFERRED, UNCERTAIN, UNPLACED)

# The numeric mirror, kept only because the map filters on a number today.
# It is derived FROM the word and never the other way round, so the two can
# never drift; when the map reads the word this can go.
CERTAINTY_SCORE = {EXACT: 0.9, INFERRED: 0.6, UNCERTAIN: 0.3, UNPLACED: 0.0}


def _name_words(s: str) -> list:
    """The words of a place name, joints and punctuation gone.

    "Berwick-upon-Tweed" and "Berwick-on- Tweed" are the same two words, and
    an earlier version of this that split on whitespace alone said they were
    two different one-word names and called the dot uncertain."""
    from .textnorm import fold_name
    parts = "".join(ch if ch.isalnum() else " " for ch in (s or "")).split()
    return [w for w in (fold_name(p) for p in parts) if w and w not in _JOINTS]


def _unaccounted(a: list, b: list) -> list:
    """The words of `a` that nothing in `b` answers for.

    A word a scanner misread is still that word, so one letter out counts as
    answered: "Asheridge" accounts for "Ashridge" and "Westminister" for
    "Westminster". ONE letter and not two, which is the rule etl.placeaudit
    arrived at on the same file: two letters is how Bazas becomes Abbas and
    Bordeaux becomes Bordean."""
    from .textnorm import misreading_of
    return [w for w in a
            if not any(w == t or misreading_of(w, t, 1) for t in b)]


def geocode_certainty(medieval: str, matched: str, has_coords: bool,
                      disputed: bool = False) -> str:
    """How much of the name the match actually accounts for, in one word.

    The file's own confidence column is not consulted: it says 'exact' 504
    times, including for the four places in France it put in Leicestershire.
    What can be measured is how much of the name survived the match, and the
    three answers are: all of it either way (exact), all of one side and not
    the other, so one name says more than the other (inferred), or each name
    holds something the other cannot answer for (uncertain).

    `disputed` is etl.placeaudit's verdict on this row carried in: a dot that
    the gazetteer's own contents argue with is uncertain however well the
    string matched. That pass already withholds the dot when one dot is
    claimed by several names; the milder verdicts it reports and does not act
    on have had nowhere to go until now, and this is where they go."""
    if not has_coords:
        return UNPLACED
    if disputed:
        return UNCERTAIN
    med = _name_words(_PAREN_RE.sub(" ", medieval or ""))
    got = _name_words(matched or "")
    if not med or not got:
        return UNCERTAIN
    over, under = _unaccounted(med, got), _unaccounted(got, med)
    if not over and not under:
        return EXACT                     # the name matched itself
    if not over or not under:
        return INFERRED                  # one says it in more or fewer words
    return UNCERTAIN                     # each says what the other cannot


def location_owners(conn) -> dict:
    """fold -> the set of location rows that claim it.

    Split out of `location_index` so the contested folds can be examined
    rather than only discarded: which of them are one place spelled several
    ways and which are two places sharing nine letters is exactly what
    etl.placeaudit asks, and it cannot ask if the collisions are thrown away
    inside a dict comprehension."""
    import sqlite3
    from etl.textnorm import fold_name
    owners: dict[str, set] = {}
    for lid, name in conn.execute("SELECT id, canonical_name FROM locations"):
        f = fold_name(name)
        if f:
            owners.setdefault(f, set()).add(lid)
    try:
        for lid, v in conn.execute(
                "SELECT location_id, variant_name FROM location_variants"):
            f = fold_name(v)
            if f:
                owners.setdefault(f, set()).add(lid)
    except sqlite3.OperationalError:
        pass
    return owners


def location_index(conn) -> dict:
    """THE fold -> location_id lookup (canonical names + variants), mirroring
    etl.people.person_index. A fold claimed by more than one location row is
    ambiguous and dropped: a page-ref linker must never guess between two
    Newtons."""
    return {f: next(iter(s)) for f, s in location_owners(conn).items()
            if len(s) == 1}


# The printed indexes invert place qualifiers ("Sandal, Great" for Great
# Sandal; "Bricett, Great"; "Rising, Castle"). THE closed qualifier
# vocabulary, measured in printed_index (2026-07-21: Great 384, West 247,
# Little 243, East 233, North 218, South 146, Long 65, High 43, Old 40 …).
# Used to REJOIN inverted headwords, never to invent variants.
PLACE_QUALIFIERS = frozenset({
    "great", "little", "much", "long", "east", "west", "north", "south",
    "over", "nether", "upper", "lower", "high", "low", "old", "new",
    "magna", "parva", "market", "castle", "steeple", "monk", "kings",
    "king's",
})


def fold_bled_variants(conn, quiet: bool = False) -> int:
    """Fold a spelling that carried a bled word into the spelling it attests.

    For corpora already built. `etl.build` now records
    `attested_spelling(raw)` rather than the raw margin, but a corpus written
    before that still lists "John Westminster" x580 among Westminster's
    spellings in the source, and rebuilding five gigabytes to correct a
    display string is not the proportionate answer.

    Nothing is deleted. The place really was Westminster in all 580, and only
    the leading forename was margin bleed, so the count is added to the
    correct spelling rather than dropped: the evidence keeps its weight and
    stops claiming the scribe wrote the place that way.
    """
    rows = conn.execute(
        "SELECT v.location_id, v.variant_name, v.frequency, l.canonical_name"
        " FROM location_variants v JOIN locations l ON l.id = v.location_id"
    ).fetchall()
    from .forenames import is_forename
    from .placewords import load, strip_bleed
    bleed = load()
    folded: dict[tuple, int] = {}
    n = 0
    for lid, name, freq, canon in rows:
        clean, taken = strip_bleed(name, bleed)
        if not taken or not clean:
            # A word the OCR mangled is not in any measured vocabulary:
            # "Ed{mund] York" tokenises to "ed{mund", which matches nothing,
            # so the measured pass cannot see it. Fold it only on the strict
            # shape, where what remains after a forename is EXACTLY the
            # place's own name. That cannot take a word off a real place
            # name, because the whole name has to already be there.
            head, _, rest = name.partition(" ")
            if rest and rest == canon and is_forename(head):
                clean, taken = rest, [head]
            else:
                continue
        folded[(lid, clean)] = folded.get((lid, clean), 0) + (freq or 0)
        conn.execute("DELETE FROM location_variants WHERE location_id = ?"
                     " AND variant_name = ?", (lid, name))
        n += 1
    for (lid, clean), freq in folded.items():
        cur = conn.execute("SELECT frequency FROM location_variants"
                           " WHERE location_id = ? AND variant_name = ?",
                           (lid, clean)).fetchone()
        if cur:
            conn.execute("UPDATE location_variants SET frequency = ?"
                         " WHERE location_id = ? AND variant_name = ?",
                         ((cur[0] or 0) + freq, lid, clean))
        else:
            conn.execute("INSERT INTO location_variants(location_id,"
                         " variant_name, frequency) VALUES (?,?,?)",
                         (lid, clean, freq))
    conn.commit()
    if not quiet:
        print(f"  {n} place spellings folded into the spelling they attest",
              file=sys.stderr)
    return n
