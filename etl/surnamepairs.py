"""Whether two names are one name: an assertion per pair, with its evidence.

This is not a merged list of families. It is a table of claims of the shape
"A and B are one name, BECAUSE <evidence>, per <who>, confidence <how sure>",
which is what lets a page say WHY two spellings are joined, lets the bar move
without a rebuild, and makes a human veto just another row rather than a code
change. ``etl.phonetic.skeleton`` keeps its job of BLOCKING (it is cheap and
high-recall, which is what a candidate generator should be) and loses its job
of DECIDING, which it was never able to do.


A family key in this project is a SOUND (``etl.phonetic.skeleton``), and a
sound is not evidence. On top of it ``etl.people.unify_families_by_index``
welds keys together whenever a printed cross-reference names both and the two
strings look alike, where "look alike" is a difflib ratio at 0.62. That
predicate is not weak, it is ANTI-CORRELATED with the truth:

    Melton   / Milton    0.833   two families (fourteen Miltons, nine Meltons)
    Muleton  / Milton    0.769   two families
    Catton   / Sutton    0.667   two families
    Butiller / Boteler   0.667   ONE family (the Butlers)
    Mareschal/ Marshall  0.900   ONE family

and it has a containment fallback that accepts any qualified compound, because
"langesutton" ends with "utton": Langesutton, Foulesutton and Fennysutton were
each read as a way of spelling Sutton. Union-find then chains what the pairs
propose, and the damage is on the served corpus:

    multn   4,629 entries, 52 spellings  Multon+Milton+Melton+Middelton+Mutina
    sutn    3,692 entries, 24 spellings  Sutton+Catton+Cayton+Caetani+Langston
    hal     3,915 entries, 76 spellings  Hale+Hall+Audeley+Aldithel+Daundely

No string measure separates those, and no count of cross-references does
either: the editors really do print "Melton. See Milton." So the question has
to be put to the evidence that actually knows, and for these names there is
some, because nearly every one of them is a PLACE. A man is "de Sutton"
because he comes from a Sutton, and the editors index the places as carefully
as the people.

The measure
-----------
Of the volumes whose General Index has an opinion about two place-names, what
share SEAT THEM APART (both are headwords, and no county is shared) rather
than TIE THEM TOGETHER (one is filed under the other)?

    Melton    Milton      12 apart    0 tied   1.000   two places
    Middleton Milton      14 apart    2 tied   0.875   two places
    Hale      Hales        8 apart    2 tied   0.800   two places
    Catton    Sutton       4 apart    0 tied   1.000   two places
    Charleton Marshall     2 apart    0 tied   1.000   two names
    Windsor   Wyndesore    2 apart   11 tied   0.154   ONE place
    Multon    Moulton      3 apart   29 tied   0.094   ONE place
    Hotham    Hothum       0 apart   10 tied   0.000   ONE place
    Burgh     Burgo        0 apart    5 tied   0.000   ONE place

Everything one family sits at or below 0.154 and everything two families at or
above 0.800, so the line is a plain majority and nothing turns on exactly where
between them it falls. That is ``etl.placewords.MOST``, taken from there rather
than invented again.

The fourth answer, and the reason this is not a rule about places
----------------------------------------------------------------
Butiller/Boteler, Marshall/Mareschal and Spicer/Especer score 0 apart and 0
tied, because the editors never index them as places at all: they are trades,
not villages. The place question does not arise, and answering it anyway would
refuse a merge on silence. Those pairs get ``not-a-place-name`` and are left
exactly as the person cross-references found them, which is why this pass
takes nothing away from the merges that were already right.

The other direction: the key also splits one family
------------------------------------------------------------------
Tightening alone would make a second fault worse. The skeleton normalises
scribal variation but not the OCR's own mistakes, so it heals one of these and
not the other:

    Twamhull / Twamhulle  -> twamhl  twamhl    one key, correct
    Twamhull / Twambull   -> twamhl  twambl    two keys, an h read as a b

and that family sits in three keys with William and Fina in two of them twice.
A sound cannot fix this, because the sound is what the OCR changed. The SOURCE
can, and it does, in words: 7,006 entries in this corpus write "alias".

    WILLIAM DE TWAMHULL alias DE TWAMHELLE      one name, spelt two ways
    John de Harleston alias Herlaston           one name
    Ulvescroft alias Wolvescroft                one place
    Cauntelowe alias Bray                       one MAN, two names
    Robert alias William                        one man, two forenames

That is the record itself declaring an identity, which under this project's
index-first rule outranks anything measured, so it is taken as exact. But it
has to be read for what it says: an alias between two spellings of a name
("Harleston alias Herlaston") joins the NAMES, while an alias between two
unlike names ("Cauntelowe alias Bray") joins the MAN and says nothing about
his two families. Merging Cauntelowe into Bray on that line would repeat the
error this module exists to stop, so the two are separated by how alike the
names are and recorded as different relations.

The relations, and what each licenses
-------------------------------------
``one-name``      the two are one name; may be joined even across keys
``two-names``     two different names; a merge is refused however alike
``also-known-as`` one person bore both; NEVER a family merge, kept as a fact
``not-said``      the evidence is even, or too thin, and nothing is done

Every row carries the evidence that produced it and a confidence: ``exact``
when the source says it in words, ``inferred`` when it is measured off the
editors' indexes, ``uncertain`` below the volume bar. A missing file asserts
nothing at all, which is the pipeline's behaviour before this module and the
safe failure.

    python3 -m etl.surnamepairs --db data/rolls.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import difflib
import os
import re
import sqlite3
import sys

from etl.db import connect as db_connect
from etl.io import log, upsert_decision_csv
from etl.phonetic import skeleton
from etl.textnorm import fold_name

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "surname_pairs.csv")
COLS = ["a", "b", "relation", "evidence", "confidence", "alias_entries",
        "apart_share", "seated_apart", "tied_together", "counties_a",
        "counties_b", "xref_volumes", "similarity", "proposed_by",
        "status", "decided_by", "note"]

# "More often than not", and not a knob. Taken from etl.placewords, which asks
# the same shape of question of the same corpus; two passes that disagreed
# about where a majority begins would be two ideas of evidence in one pipeline.
try:                                  # pragma: no cover - import shape only
    from etl.placewords import MOST
except Exception:                     # pragma: no cover
    MOST = 0.5

# The relations a row can assert. Two of them license an action: TWO_NAMES
# refuses a merge and ONE_NAME permits one across keys. ALSO_KNOWN_AS licenses
# nothing at all and exists so that a real fact about a man ("Cauntelowe alias
# Bray") is recorded without being mistaken for a fact about his surname.
TWO_NAMES = "two-names"
ONE_NAME = "one-name"
ALSO_KNOWN_AS = "also-known-as"
NOT_SAID = "not-said"
NOT_A_PLACE = "not-a-place-name"
TOO_RARE = "too-rare-to-say"

# How sure the row is, and on whose word.
EXACT = "exact"                # the source wrote it: "A alias B"
INFERRED = "inferred"          # measured off the editors' printed indexes
UNCERTAIN = "uncertain"        # measured, but under the volume bar

# An alias joins two SPELLINGS of one name at or above this ratio, and two
# different names below it. Read off the corpus rather than chosen: the alias
# lines themselves are bimodal, spellings of one word clustering near 1.0
# ("Harleston/Herlaston" 0.89, "Cardmaker/Cardmakere" 0.94, "Twamhull/
# Twamhelle" 0.82) and second names scattering far below ("Cauntelowe/Bray"
# 0.20, "Mawre/Seymour" 0.15). 0.75 sits in the empty space between them.
# Note this is a HIGHER bar than the 0.62 the merge pass used unaided, because
# here it is not deciding anything on its own: the source has already said the
# two belong to one man, and all that is left to decide is whether they are
# one name or two.
ALIAS_ONE_NAME = 0.75

# "X alias Y", as the calendars set it. Both sides are capitalised name words,
# an optional particle is allowed on either (the corpus writes "WILLIAM DE
# TWAMHULL alias DE TWAMHELLE"), and nothing else is admitted: a lower-case
# word after "alias" is the sentence continuing, not a name.
# The particle is matched case-insensitively because the calendars set some
# names in full caps and the corpus really does contain "WILLIAM DE TWAMHULL
# alias DE TWAMHELLE"; the NAME words are not, because a lower-case word after
# "alias" is the sentence continuing rather than a name.
_ALIAS_RE = re.compile(
    r"\b([A-Z][A-Za-z’'\-]{2,})\s+alias\s+"
    r"(?:(?:[Dd][EeIiUu]|[Dd]el|[Ll][EeAa]|[Oo]f)\s+)?([A-Z][A-Za-z’'\-]{2,})\b")


def _volume_bar() -> int:
    """How many volumes make a printed index "the editors speaking".

    ``etl.people.MIN_XREF_VOLUMES`` and the reason is on the record: one
    OCR'd cross-reference printed in a single volume once moved 2,427 Giffard
    entries under Clifford. The same bar governs here because it is the same
    doubt, and it is read from there rather than restated so the two cannot
    drift apart. Imported late: etl.people reaches back into this module."""
    try:
        from etl.people import MIN_XREF_VOLUMES
        return MIN_XREF_VOLUMES
    except Exception:                 # pragma: no cover - import shape only
        return 2


# ---------------------------------------------------------------------------
# What the editors' place index says
# ---------------------------------------------------------------------------
def seated_places(conn) -> dict:
    """name -> {volume: {counties}} for every place the editors head.

    Only headwords carrying a county, because the county IS the evidence: two
    spellings the editors file under different counties are two places, which
    is the rule ``etl.indexnames`` already applies to display names. A headword
    with no county says nothing about which Sutton it is and is skipped rather
    than guessed at."""
    seat: dict = collections.defaultdict(lambda: collections.defaultdict(set))
    try:
        rows = conn.execute("SELECT headword, county, volume_ia_id"
                            " FROM printed_index WHERE entry_type = 'place'")
    except sqlite3.OperationalError:
        return seat                   # no printed indexes: no opinion at all
    for head, county, vol in rows:
        f, c = fold_name(head or ""), (county or "").strip().lower()
        if f and c:
            seat[f][vol].add(c)
    return seat


def tied_places(conn) -> dict:
    """(a, b) -> the volumes whose index files one place under the other.

    Both directions are stored, because a tie is symmetric even though the
    printed line is not: "Wyndesore. See Windsor." and a Windsor headword
    listing Wyndesore among its variants are the same judgement."""
    tied: dict = collections.defaultdict(set)

    def add(x, y, vol):
        a, b = fold_name(x or ""), fold_name(y or "")
        if a and b and a != b:
            tied[(a, b)].add(vol)
            tied[(b, a)].add(vol)

    try:
        for canon, var, vol in conn.execute(
                "SELECT canonical, variant, volume_ia_id"
                " FROM printed_index_variants WHERE kind = 'place'"):
            add(canon, var, vol)
    except sqlite3.OperationalError:
        pass
    try:
        for head, see, vol in conn.execute(
                "SELECT headword, see, volume_ia_id FROM printed_index"
                " WHERE entry_type IN ('place', 'cross_reference')"
                " AND see IS NOT NULL AND TRIM(see) <> ''"):
            add(head, see, vol)
    except sqlite3.OperationalError:
        pass
    return tied


def alias_pairs(conn) -> dict:
    """(a, b) -> how many entries write "A alias B", the source's own identity.

    Read off ``entry_text`` because that is where the clerk said it; there is
    no table for this, and 7,006 entries in this corpus carry the word.

    Two kinds of noise are dropped here rather than downstream. A pair where
    either side is a FORENAME is not about surnames at all ("Robert alias
    William", and the mis-spans that produce "Atferton alias William" when the
    clerk wrote both names in full); ``etl.forenames`` already holds the
    project's lexicon of those, so none are restated. And a side that folds
    to nothing is page damage.

    What survives is kept as written, both directions, because an alias is
    symmetric even though the line is not."""
    from etl.forenames import is_forename
    out: dict = collections.defaultdict(int)
    try:
        rows = conn.execute("SELECT entry_text FROM entries"
                            " WHERE entry_text LIKE '% alias %'")
    except sqlite3.OperationalError:
        return out
    for (text,) in rows:
        for a, b in _ALIAS_RE.findall(text or ""):
            if is_forename(a) or is_forename(b):
                continue              # a man's two forenames, not two surnames
            fa, fb = fold_name(a), fold_name(b)
            if not fa or not fb or fa == fb:
                continue
            out[(a, b)] += 1
    return out


def alias_relation(a: str, b: str) -> str:
    """What an "A alias B" line asserts about the two NAMES.

    The line always asserts something about the man. Whether it asserts
    anything about his name depends on whether the two are the same word:
    "Harleston alias Herlaston" is one name a scribe wrote twice, "Cauntelowe
    alias Bray" is a man who answered to two. Only the first may join two
    families."""
    ratio = difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()
    return ONE_NAME if ratio >= ALIAS_ONE_NAME else ALSO_KNOWN_AS


def person_xrefs(conn) -> dict:
    """(a, b) -> how many index files cross-reference the pair as PEOPLE.

    Carried as evidence and never as the verdict. It is what the merge pass
    acts on today, so a row that refuses a merge has to show what it is
    refusing; and where the place index has no opinion it is all there is."""
    out: dict = collections.defaultdict(int)
    try:
        rows = conn.execute("SELECT source_name, target_name, n_seen"
                            " FROM name_xrefs")
    except sqlite3.OperationalError:
        return out                    # etl.indexrefs has not run
    for src, dst, n in rows:
        a, b = fold_name(src or ""), fold_name(dst or "")
        if a and b and a != b:
            out[(a, b)] = max(out[(a, b)], n or 1)
            out[(b, a)] = max(out[(b, a)], n or 1)
    return out


# ---------------------------------------------------------------------------
# Is a FAMILY held together by anything but sound? -- person names, not
# places, so seated_places/tied_places (county evidence) cannot reach this;
# a byname ("le Especer") or a Latinised compound ("de Insula") has no
# county to be seated apart in.
# ---------------------------------------------------------------------------
#
# "de Insula" is the Lisle family, and the editors themselves tie Isle,
# Lyle, Lisle, Lysle and Idle to it -- 24, 22, 18, 12 and 6 volumes, about as
# unanimous as this project's evidence ever gets. Nothing here disturbs that.
# But "Jussel", "Jocell'" and "Ijaunceliui" sat on the same page too, spelt
# out under "grouped by sound alone" -- and that sentence was literally true
# of them: they skeletonise onto Isle/Insula (`etl.phonetic.skeleton` drops
# interior vowels, and short consonant frames collide) and NOTHING else
# connects them. No xref names them. No printed index lists them as a
# variant of anything. No entry writes them beside an alias. No person
# record attests both an Insula-shaped spelling and one of theirs. The
# skeleton was never a second signal; on these three it was the only one.
#
# The measure, matching `etl.people.unify_families_by_index`'s own standing
# principle ("the group means every name in it, not one delegate"): within
# one family key, do the editors' cross-references, the printed index's own
# attested variants, an "alias" the rolls write, or the base extractor's own
# attachment of two spellings to one man's record, tie every member to the
# rest -- or does the group split into pieces the SKELETON alone welded?

def index_variant_edges(conn, kind: str = "person") -> set:
    """Folded pairs `printed_index_variants` ties together for one `kind`.

    The place half of this table is what `etl.surnamepairs` has read since
    it was written (`seated_places`/`tied_places`); `kind='person'` is the
    other 36,381 rows, never read until now."""
    out: set = set()
    try:
        rows = conn.execute(
            "SELECT canonical, variant FROM printed_index_variants"
            " WHERE kind = ?", (kind,))
    except sqlite3.OperationalError:
        return out
    for canon, var in rows:
        fa, fb = fold_name(canon or ""), fold_name(var or "")
        if fa and fb and fa != fb:
            out.add(frozenset((fa, fb)))
    return out


def person_variant_coattestation_edges(conn) -> set:
    """Folded surname pairs sitting together on ONE person's own variant
    list -- the base extractor's own opinion that two spellings belong to
    one man, read back as a tie between the SURNAMES. Weaker than an
    editor's word (a person merge can itself be wrong), but it is a
    different witness than the skeleton, which is the only bar this measure
    holds anything to."""
    from .people import parse_name  # local: people imports this module first
    by_person: dict = collections.defaultdict(set)
    try:
        rows = conn.execute("SELECT person_id, variant_name FROM person_variants")
    except sqlite3.OperationalError:
        return set()
    for pid, vname in rows:
        sur = parse_name(vname or "").get("surname")
        f = fold_name(sur or "")
        if f:
            by_person[pid].add(f)
    out: set = set()
    for folds in by_person.values():
        if len(folds) < 2:
            continue
        fs = sorted(folds)
        for i in range(len(fs)):
            for j in range(i + 1, len(fs)):
                out.add(frozenset((fs[i], fs[j])))
    return out


def family_evidence_edges(conn, bar: int | None = None) -> set:
    """Every folded surname pair the corpus itself ties together by
    something OTHER than sound: a strong printed cross-reference
    (`name_xrefs`, at least `bar` volumes -- `_volume_bar()` if not given,
    the same doubt every printed pairing in this module is already held to),
    a printed index headword's own attested variant, an "X alias Y" the
    rolls themselves write (`alias_pairs`, already general-purpose), or two
    spellings the base extractor has already attached to one man.

    Four different witnesses, and a pair earns an edge from any single one
    of them -- this is deliberately a UNION, not a vote: `connected_components`
    below is what decides whether a group holds together, and it should see
    every tie the corpus offers, not a pre-filtered subset."""
    bar = _volume_bar() if bar is None else bar
    edges: set = set()
    try:
        for src, dst, n in conn.execute(
                "SELECT source_name, target_name, n_seen FROM name_xrefs"):
            if (n or 0) < bar:
                continue
            fa = fold_name((src or "").split(",")[0].strip())
            fb = fold_name((dst or "").split(",")[0].strip())
            if fa and fb and fa != fb:
                edges.add(frozenset((fa, fb)))
    except sqlite3.OperationalError:
        pass
    edges |= index_variant_edges(conn, "person")
    for a, b in alias_pairs(conn):
        fa, fb = fold_name(a), fold_name(b)
        if fa and fb and fa != fb:
            edges.add(frozenset((fa, fb)))
    edges |= person_variant_coattestation_edges(conn)
    return edges


def connected_components(forms: list, edges: set) -> list:
    """Split `forms` -- [(spelling, weight), ...], everything currently
    sharing one family key -- into the groups `edges` actually ties
    together, heaviest (by summed weight) first.

    Pure and DB-free on purpose: the expensive part is building `edges`
    once for the whole corpus (`family_evidence_edges`), and this is called
    once per family key against that same set, so it has to be cheap and it
    has to be testable without a database."""
    folded: dict = {}
    for s, w in forms:
        f = fold_name(s)
        if not f:
            continue
        if f in folded:
            os_, ow = folded[f]
            folded[f] = (s, w + ow) if w >= ow else (os_, ow + w)
        else:
            folded[f] = (s, w)
    keys = list(folded)
    parent = {k: k for k in keys}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if frozenset((keys[i], keys[j])) in edges:
                ra, rb = find(keys[i]), find(keys[j])
                if ra != rb:
                    parent[ra] = rb
    groups: dict = collections.defaultdict(list)
    for k in keys:
        groups[find(k)].append(folded[k])
    comps = list(groups.values())
    comps.sort(key=lambda c: -sum(w for _, w in c))
    return comps


# ---------------------------------------------------------------------------
# The verdict
# ---------------------------------------------------------------------------
def measure(a: str, b: str, seat: dict, tied: dict) -> tuple:
    """(volumes seating the pair apart, volumes tying it together).

    Apart means a volume heads BOTH names and gives them no county in common.
    An index that files Melton under Leicester and Milton under Kent in the
    same breath has said they are two places, once; saying it in volume after
    volume is the editors, not a scanner."""
    fa, fb = fold_name(a), fold_name(b)
    both = set(seat.get(fa, {})) & set(seat.get(fb, {}))
    apart = sum(1 for v in both if not (seat[fa][v] & seat[fb][v]))
    return apart, len(tied.get((fa, fb), ()))


def classify(apart: int, tied: int, bar: int) -> str:
    """Which of the four a pair is.

    The order matters. Silence from the place index is NOT a refusal: it means
    the names are not places, and a trade-name pair (Butiller/Boteler) must
    fall through to the person cross-references untouched. Only a majority
    kept apart, over enough volumes to be the editors rather than one scan,
    refuses anything."""
    total = apart + tied
    if total == 0:
        return NOT_A_PLACE
    if total < bar:
        return TOO_RARE
    share = apart / total
    if share > MOST:
        return TWO_NAMES
    if share < MOST:
        return ONE_NAME
    return NOT_SAID                   # an even split decides nothing


# ---------------------------------------------------------------------------
# Bridging a key-level merge back to the words it was actually said about
# ---------------------------------------------------------------------------
#
# unify_families_by_index and the family page's own autocombine both act on
# SKELETONS, not on the words the editors wrote, and a skeleton is many words
# folded into one. That is fine when the words really are spellings of each
# other; it is how a bad merge slips PAST every check below when they are not,
# because the pair that licenses the merge and the pair that gets merged are
# different pairs, and only the first one is ever asked about.

def _dominant_seated_headwords(conn) -> dict:
    """skeleton -> the best-attested PLACE headword carrying that sound.

    Keyed by skeleton because that is the grain the merges below act at.
    "Wheston" and "Weston" are different words -- one is a spelling of
    Whetstone (Leicestershire), the other is one of the commonest place-names
    in England -- but they skeletonise identically, the h being silent to it.
    Asking the place index about "Wheston" gets no answer (it is never its
    own headword); asking about the word its skeleton actually belongs to,
    "Weston", does. Only headwords seated with a county in at least
    `_volume_bar()` volumes count, the bar the rest of this module holds a
    printed pairing to, so one scan cannot stand in for the editors here
    either."""
    bar = _volume_bar()
    best: dict = {}
    counts: dict = {}
    try:
        rows = conn.execute(
            "SELECT headword, COUNT(DISTINCT volume_ia_id) AS n"
            " FROM printed_index WHERE entry_type = 'place'"
            " AND county IS NOT NULL AND TRIM(county) <> ''"
            " GROUP BY headword")
    except sqlite3.OperationalError:
        return best
    for head, n in rows:
        h = (head or "").strip()
        if not h or (n or 0) < bar:
            continue
        k = skeleton(h)
        if k and (n or 0) > counts.get(k, -1):
            counts[k], best[k] = n, h
    return best


# Mirrors web.analytics.family_page's OWN bar for silently auto-combining two
# spellings on string shape alone: not `_name_match`'s wider candidacy gate
# (first letter, then a 0.82 ratio OR a bare 3-letter prefix), which only
# decides what is offered as a clickable SUGGESTION and would treat Weston
# and Westbury as one candidate pair at a shared prefix of four, but the
# stricter score -- max(the edit-ratio, the shared prefix over the longer
# word's length) -- gated at 0.88, that the family page requires before it
# folds the two together with no click at all. Bourne/Boure passes it at
# 0.909 and nothing else on the site ever asks whether it should have. Not
# imported from web.analytics: etl must not depend on web, so if that bar
# moves, move this with it.
_NEAR_SPELLING_BAR = 0.88


def _best_possible_score(la: int, lb: int) -> float:
    """The highest score two strings of these lengths could possibly reach.

    difflib's ratio is ``2*matched / (la+lb)`` and matched can never exceed
    the shorter string, so ``2*min(la,lb)/(la+lb)`` bounds it above; the same
    algebra shows it also bounds the shared-prefix score
    (``min(la,lb)/max(la,lb)``) above, so one number covers both halves of
    `_near_spelling`. Two very different lengths can be ruled out for
    pennies, without ever building a SequenceMatcher, which is most of the
    pairs a first-letter bucket full of place-names holds."""
    if la <= 0 or lb <= 0:
        return 0.0
    return 2 * min(la, lb) / (la + lb)


def _near_spelling(a: str, b: str) -> bool:
    fa, fb = fold_name(a), fold_name(b)
    if len(fa) < 3 or len(fb) < 3 or fa == fb or fa[0] != fb[0]:
        return False
    if _best_possible_score(len(fa), len(fb)) < _NEAR_SPELLING_BAR:
        return False
    ratio = difflib.SequenceMatcher(None, fa, fb).ratio()
    shared = 0
    for x, y in zip(fa, fb):
        if x != y:
            break
        shared += 1
    return max(ratio, shared / max(len(fa), len(fb))) >= _NEAR_SPELLING_BAR


def _family_bridge_candidates(conn) -> list:
    """Pairs neither an xref nor a shared key states outright, but that the
    same merges this module exists to gate would otherwise reach unasked.

    Two failures, both found chasing the owner's complaint on the served
    corpus, and both the same shape: a merge is justified about ONE pair of
    words, and carried out on skeletons that reach far past them.

    "Wheston. See Whetstone." is real, printed in three volumes, and
    Wheston truly is a spelling of Whetstone. But its skeleton is Weston's,
    so unify_families_by_index reads it as license to fold Whetstone's whole
    key into Weston's -- the editors never said Weston, a name attested in
    dozens of counties, was Whetstone, a village in one -- and the person
    "Whetstan" (a real man, two entries) is filed as a Weston on the served
    corpus for exactly this reason. So every strong xref pair is resolved to
    each side's skeleton's dominant seated headword (untouched by any of
    this, because it is read off the printed index, not off the persons a
    previous bad merge already renamed) and offered again under that name;
    `derive` below still has to find real apart/tied evidence before it
    writes a row, so a correct xref (Windsor/Wyndesore) costs nothing here.

    "Boure" reached /family/born on nothing but a 0.909 spelling ratio
    against Bourne -- the same test that correctly reunites Middleton's OCR
    damage, wrong here, because the printed index seats Bourne and Boure
    apart, under different counties, three times. Neither shares a key, an
    xref or a person record with the other, so nothing upstream ever asks.
    This runs the family page's own near-spelling test over the place
    index's dominant headwords instead: bucketed by first letter (variants
    overwhelmingly share it) and then by length within the bucket, so the
    inner loop can stop the moment `_best_possible_score` says no length
    past this one could reach the bar either, rather than scoring the full
    cross product. A first attempt with no length bound scored 359,508 pairs
    in five minutes, almost all of them one large place-name cluster
    (Weston, Westbury, Westcott, ...) against another at a shared prefix
    that could never actually reach 0.88; the length bound is what makes the
    ~17,500 dominant headwords tractable (under two minutes) without
    narrowing WHICH pairs get compared.

    Additive only: a pair already reached by one of the other sources is
    deduplicated by the caller, keeping whichever source found it first, and
    a pair with nothing behind it still earns no row (`derive`'s own
    "nothing here would change any decision" guard), so this cannot itself
    flood the file with unevidenced rows -- it only lets evidence answer a
    question that was previously never put to it."""
    bar = _volume_bar()
    dominant = _dominant_seated_headwords(conn)
    out: list = []

    try:
        xref_rows = conn.execute(
            "SELECT source_name, target_name FROM name_xrefs"
            " WHERE n_seen >= ?", (bar,)).fetchall()
    except sqlite3.OperationalError:
        xref_rows = []
    for src, dst in xref_rows:
        hs = dominant.get(skeleton(src or ""))
        hd = dominant.get(skeleton(dst or ""))
        if hs and fold_name(hs) != fold_name(src or ""):
            out.append((hs, dst, "index-xref-family"))
        if hd and fold_name(hd) != fold_name(dst or ""):
            out.append((src, hd, "index-xref-family"))
        if hs and hd and fold_name(hs) != fold_name(hd):
            out.append((hs, hd, "index-xref-family"))

    # First letter first (variants overwhelmingly share it, same as
    # _name_match), then length ascending within that, which is what makes
    # the inner loop below able to stop early rather than run the full cross
    # product: a bucket the size of the whole "W" place-name population
    # timed out at five minutes before this bound existed.
    buckets: dict = collections.defaultdict(list)
    for head in set(dominant.values()):
        f = fold_name(head)
        if f:
            buckets[f[0]].append((head, len(f)))
    for heads in buckets.values():
        heads = sorted(set(heads), key=lambda hl: (hl[1], hl[0]))
        n = len(heads)
        for i in range(n):
            a, la = heads[i]
            for j in range(i + 1, n):
                b, lb = heads[j]
                if _best_possible_score(la, lb) < _NEAR_SPELLING_BAR:
                    break        # only gets worse: everything after is longer
                if _near_spelling(a, b):
                    out.append((a, b, "near-spelling"))
    return out


# ---------------------------------------------------------------------------
# Which pairs to ask about
# ---------------------------------------------------------------------------
def candidates(conn) -> list:
    """The pairs worth a verdict, with what proposed each.

    Five sources, because five layers claim two spellings are one name and
    each of them can be wrong on its own.

    The MERGE pass acts on the printed person cross-references, so every pair
    it can act on needs an answer. The family PAGE shows a key's spellings as
    one name, so every spelling needs an answer against the name the family is
    shown under, which is the spelling with the most entries behind it; asking
    about all 2,850 pairs inside a 76-spelling family would answer a question
    nobody puts. A PERSON record pools the spellings of what it takes to be
    one man: "Thomas Marshall" holds 379 entries spelling the surname
    Cherleton and 53 spelling Charleton, which is the complaint this module
    was written for, and it is not visible at either of the other two levels.

    The last two sources do not come from a layer's own bookkeeping; they
    come from asking what a merge pass's OWN xref pairs and the family page's
    OWN near-spelling test would reach if followed all the way, which is
    usually further than the pair that was actually printed or actually
    scored. `_family_bridge_candidates` is the detail; Weston/Whetstone and
    Bourne/Boure are the two real cases it exists for."""
    seen: dict = {}

    def offer(a: str, b: str, why: str) -> None:
        a, b = (a or "").strip(), (b or "").strip()
        if not a or not b or fold_name(a) == fold_name(b):
            return
        key = tuple(sorted((fold_name(a), fold_name(b))))
        if key not in seen:
            seen[key] = (a, b, why)

    try:
        for src, dst in conn.execute(
                "SELECT source_name, target_name FROM name_xrefs"
                " WHERE n_seen >= ?", (_volume_bar(),)):
            offer(src, dst, "index-xref")
    except sqlite3.OperationalError:
        pass

    fam: dict = collections.defaultdict(list)
    try:
        for key, surname, n in conn.execute(
                "SELECT surname_key, surname, SUM(entry_count) FROM persons"
                " WHERE surname_key IS NOT NULL AND surname_key <> ''"
                " AND surname IS NOT NULL AND TRIM(surname) <> ''"
                " GROUP BY surname_key, surname"):
            fam[key].append((n or 0, surname))
    except sqlite3.OperationalError:
        pass
    for spellings in fam.values():
        if len(spellings) < 2:
            continue
        head = max(spellings)[1]
        for _, other in spellings:
            offer(head, other, "same-family-key")

    for own, variant in _person_record_spellings(conn):
        offer(own, variant, "same-person-record")

    for a, b, bridge_why in _family_bridge_candidates(conn):
        offer(a, b, bridge_why)

    # The source's own aliases come last so that a pair proposed by one of the
    # machine layers keeps the name of what proposed it, but they are offered
    # unconditionally: an alias is the one source here that can name a pair NO
    # key has blocked, which is exactly the Twamhull/Twambull case the sound
    # cannot reach.
    for a, b in alias_pairs(conn):
        offer(a, b, "source-alias")
    return [seen[k] for k in sorted(seen)]


def _person_record_spellings(conn):
    """(the surname a record is filed under, a surname its variants spell).

    The surname is taken off the variant with ``etl.people.parse_name`` rather
    than by splitting on a space, so a particle and a Latin compound land the
    same way here as everywhere else ("de Mortuo Mari" is one surname, not
    two words after "de")."""
    try:
        from etl.people import parse_name
    except Exception:                 # pragma: no cover - import shape only
        return
    try:
        rows = conn.execute(
            "SELECT p.surname, v.variant_name FROM person_variants v"
            " JOIN persons p ON p.id = v.person_id"
            " WHERE p.surname IS NOT NULL AND TRIM(p.surname) <> ''")
    except sqlite3.OperationalError:
        return
    for own, variant in rows:
        other = parse_name(variant or "").get("surname")
        if other and fold_name(other) != fold_name(own):
            yield own, other


def derive(conn) -> list:
    """One assertion per pair some layer treats as one name, with its evidence.

    A pair earns a row by the evidence having said something that CHANGES what
    the pipeline would otherwise do, the way a word earns a row in
    ``etl.latinheads`` by having been seen compounded at least once. That is
    either an alias line, where the source itself speaks, or a volume that
    seated the two apart, which is the editors speaking against a merge. The
    other twenty-odd thousand pairs are the question not arising (Butiller and
    Boteler are a trade, not a village) or the indexes plainly agreeing, and
    listing them would bury the findings a curator is here to rule on. Pairs
    seated apart and merged anyway stay in, because that is the machine
    overruling evidence and a human should be able to see it.

    Where two kinds of evidence bear on one pair, the SOURCE outranks the
    indexes: a clerk who wrote "alias" was looking at the man, and an editor
    compiling a county index six centuries later was not."""
    seat, tied, xref = seated_places(conn), tied_places(conn), person_xrefs(conn)
    alias = {tuple(sorted((fold_name(a), fold_name(b)))): n
             for (a, b), n in alias_pairs(conn).items()}
    bar = _volume_bar()
    out = []
    for a, b, why in candidates(conn):
        apart, together = measure(a, b, seat, tied)
        fa, fb = fold_name(a), fold_name(b)
        total = apart + together
        said = alias.get(tuple(sorted((fa, fb))), 0)
        if said:
            relation = alias_relation(a, b)
            evidence, confidence = f"the rolls write '{a} alias {b}'", EXACT
        elif not apart:
            continue                  # nothing here would change any decision
        else:
            relation = classify(apart, together, bar)
            evidence = (f"the editors seat them apart in {apart} volumes,"
                        f" together in {together}")
            confidence = INFERRED if total >= bar else UNCERTAIN
        out.append({
            "a": a, "b": b, "relation": relation, "evidence": evidence,
            "confidence": confidence, "alias_entries": said,
            "apart_share": round(apart / total, 3) if total else "",
            "seated_apart": apart, "tied_together": together,
            "counties_a": len(set().union(*seat[fa].values())) if fa in seat else 0,
            "counties_b": len(set().union(*seat[fb].values())) if fb in seat else 0,
            "xref_volumes": xref.get((fa, fb), 0),
            "similarity": round(difflib.SequenceMatcher(
                None, a.lower(), b.lower()).ratio(), 3),
            "proposed_by": why,
            "status": "proposed", "decided_by": "etl.surnamepairs", "note": ""})
    # what licenses an action first, and the loudest first inside that: this
    # file is read by a human, top down, and they should meet the findings
    order = {TWO_NAMES: 0, ONE_NAME: 1, ALSO_KNOWN_AS: 2}
    out.sort(key=lambda r: (order.get(r["relation"], 3),
                            -(r["alias_entries"] or 0), -(r["seated_apart"] or 0)))
    return out


# ---------------------------------------------------------------------------
# Reading the verdict back
# ---------------------------------------------------------------------------
_CACHE: dict = {}
# load() projects _CACHE down to one relation; that projection is cached too.
# Cleared with _CACHE, so a rerun that rewrites the file is still seen.
_RELATION_CACHE: dict = {}


def joined_names(path: str = OUT) -> list:
    """The pairs asserted ``one-name``, AS WRITTEN rather than folded.

    A caller that has to re-key the names (the family merge takes a
    ``skeleton`` of each) needs the spelling, which folding has thrown away.
    Kept beside the folded loaders rather than in place of them because most
    callers only ever ask a yes/no question about two names they already
    hold."""
    return [(a, b) for (a, b), (rel, _, _) in assertions(path, named=True).items()
            if rel == ONE_NAME]


def assertions(path: str = OUT, named: bool = False) -> dict:
    """folded pair -> (relation, evidence, confidence), as last derived.

    With ``named``, the key is the pair as the rolls wrote it instead, for the
    callers that have to re-key or display it.

    The whole table, so a page can say WHY two names are joined rather than
    only that they are. Rows a curator has marked ``rejected`` are dropped
    here, once, so no caller has to remember to check: a rejected assertion is
    one the human has withdrawn, and withdrawing it must not merely soften it.
    Editing ``relation`` in the file is how a human asserts something the
    machine missed, and that row is read exactly like a derived one."""
    slot = (path, named)
    if slot in _CACHE:
        return _CACHE[slot]
    out: dict = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                a, b = (r.get("a") or "").strip(), (r.get("b") or "").strip()
                fa, fb = fold_name(a), fold_name(b)
                if (fa and fb and fa != fb
                        and (r.get("status") or "").strip().lower() != "rejected"):
                    out[(a, b) if named else tuple(sorted((fa, fb)))] = (
                        (r.get("relation") or "").strip(),
                        (r.get("evidence") or "").strip(),
                        (r.get("confidence") or "").strip())
    _CACHE[slot] = out
    return out


def load(path: str = OUT, relation: str = TWO_NAMES) -> set:
    """The folded pairs a previous derivation gave this relation.

    Defaults to ``two-names`` because refusing is the commoner need and the
    one every merge pass has. Ask for ``one-name`` to get the joins, which is
    what lets a caller put Twamhull and Twambull together across two sound
    keys. Nothing else licenses an action: ``also-known-as`` is a fact about a
    man and ``not-said`` is the corpus declining to answer.

    A missing file returns an empty set, so nothing is refused and nothing is
    joined, and the pipeline behaves exactly as it did before this module.

    CACHED PER RELATION, because the set was rebuilt on every call and the
    hot caller does not pass one in. web/routes/family.py asks
    `are_two_names(label, s)` and `are_one_name(label, s)` once per spelling,
    with no preloaded set, so a family page showing thirty forms walked this
    file sixty times -- 12,078 rows each -- for an answer that cannot change
    between two lines of one page. `assertions()` was already cached; only
    the projection down to one relation was not."""
    slot = (path, relation)
    hit = _RELATION_CACHE.get(slot)
    if hit is None:
        hit = {pair for pair, (rel, _, _) in assertions(path).items()
               if rel == relation}
        _RELATION_CACHE[slot] = hit
    return hit


def _asserted(a: str, b: str, relation: str, known: set | None) -> bool:
    if known is None:
        known = load(relation=relation)
    if not known:
        return False
    fa, fb = fold_name(a or ""), fold_name(b or "")
    return bool(fa) and bool(fb) and tuple(sorted((fa, fb))) in known


def are_two_names(a: str, b: str, refused: set | None = None) -> bool:
    """Has a previous derivation refused this pair?

    The one question every merge pass asks, so the folding happens here rather
    than at four call sites that could each fold slightly differently."""
    return _asserted(a, b, TWO_NAMES, refused)


def are_one_name(a: str, b: str, joined: set | None = None) -> bool:
    """Has the evidence positively joined this pair?

    True only where something SAID so, which in practice means the rolls wrote
    "A alias B" or a curator wrote the row by hand. Two names no evidence
    mentions are not one name merely because they sound alike, which is the
    whole complaint."""
    return _asserted(a, b, ONE_NAME, joined)


def why(a: str, b: str, path: str = OUT) -> str:
    """The evidence behind whatever is asserted about this pair, for display.

    Empty when nothing is asserted, so a template can print it or not without
    asking a second question."""
    fa, fb = fold_name(a or ""), fold_name(b or "")
    rel, evidence, confidence = assertions(path).get(
        tuple(sorted((fa, fb))), ("", "", ""))
    return f"{evidence} ({confidence})" if evidence else ""


def write(rows: list, path: str = OUT) -> int:
    """Keep a curator's verdict: a rerun must not undo a human."""
    n = upsert_decision_csv(path, COLS, rows, ("a", "b"))
    _CACHE.clear()                 # the file on disk has moved under them
    _RELATION_CACHE.clear()
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.surnamepairs", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    rows = derive(conn)
    conn.close()
    n = write(rows, args.out)
    tally = collections.Counter(r["relation"] for r in rows)
    for relation, count in tally.most_common():
        log(f"  {relation}: {count}", args.quiet)
    for relation, verb in ((TWO_NAMES, "refused"), (ONE_NAME, "joined")):
        for r in [r for r in rows if r["relation"] == relation][:6]:
            log(f"    {verb} {r['a']} = {r['b']}: {r['evidence']}", args.quiet)
    log(f"{len(rows)} pairs asserted, +{n} new -> {args.out}", args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
