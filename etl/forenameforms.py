"""Which forename spellings the editors themselves treat as one name.

The question that started this was whether Ermentrada and Ermentrude are the
same woman's name. The honest first answer is that Ermentrada is not in these
rolls at all: 0 of 577,514 entries and 0 of 902,869 printed index lines write
it. What they write is Ermentrude 26 times, Ermentruda 7, Ermentrua 3, and the
editors' own bracketed roll-forms Ermetruda, Ermedruda, Ermetrude. So the
useful question is the general one behind it: for every forename spelling the
corpus holds, which other spellings did the EDITORS file as one name, and how
do we read that off the page instead of guessing it from a similarity score.

Three things the editors did, and the corpus records all three
---------------------------------------------------------------
* **The bracket.** The calendars translate the roll into English and then print
  the roll's own word beside it: "Ermentrude ( Ermetruda ), wife of Thomas de
  Maresey". That is the editors equating two words in one breath, about one
  person, in one writ. 4,504 such pairs, in 6,700 writs.
* **The See.** The General Index files one spelling under another:
  "Alianora. See Eleanor." That is the same judgement made about a HEADWORD,
  and it moves everything filed under it, which is why it is held to the
  project's standing bar of ``etl.people.MIN_XREF_VOLUMES`` volumes. One
  OCR'd See once moved 2,427 Giffards under Clifford.
* **The variant line.** "Talebot, Thalebot, Ermentruda, 495.", spellings
  gathered under one headword, counted in ``printed_index_variants``.

And two things the rolls do, which are evidence but not an editorial statement:
one woman written both ways (Ermentruda de Leydet in the Latin roll is
Ermentrude, late the wife of Walter Ledet, in the English calendar of the same
8 February writ), and a Latin case ending on a shared stem (Ermentrud-a beside
Ermentrud-e).

Why this cannot be read off the `forename` column
-------------------------------------------------
It is circular. ``etl.aalt.index_parser`` picks the forename out of an index
line using ``etl.forenames.ALL_FORENAMES_LC``, so the column can only ever hold
names the list already knew. Ermentrude stands in five printed index lines and
the column holds it zero times. The population here is therefore read from the
line as PRINTED (the first capitalised word after the headword's comma) and
from ``persons.forename``, neither of which asks permission from a list.

What is a forename at all is a PROPORTION, not a list
-----------------------------------------------------
The same shape of question ``etl.latinheads`` asks of Latin heads: what share
of a word's appearances put it in the forename slot rather than in the surname
or place slot the editors also use? Three answers, and the middle one is real:

  Alice      4,324 in the forename slot,    45 as a surname or place  0.990
  John      80,463                       3,905                        0.954
  Jordan       821                         112                        0.880
  Martin       886                         150                        0.855
  Vincent      135                          30                        0.818
  Clifford       8                         158                        0.048

Alice and John are forenames, Clifford is a family, and Jordan, Martin, Reynold
and Vincent sit honestly in the middle: each is a man's name and a family's
name in the same volume, and no vocabulary separates them because the word is
not the question. 33,033 spellings clear 0.90 and are the population here. The
class is carried on the row as evidence; what makes a PAIR is what the editors
printed, not the class.

Where the line is drawn, and why the shape test is the one it is
---------------------------------------------------------------
Two spellings are the same name when the editors printed them as one AND they
still read as one name. That second test is ``etl.phonetic.skeleton``, and it
was chosen by measuring it against the refusals ``etl.forenames`` has held for
years: Margaret/Margery, Isabel/Elizabeth, Gerard/Gerald, John/Joan and
Alan/Ellen are all kept apart by the skeleton, and all but two of them are
merged by the shallower ``misreading_of``. A test that cannot keep John and
Joan apart cannot be let near a name key that groups people.

The tiers are the project's three and no fourth:

  exact      the editors printed the equation and the two are one SPELLING
             (skeletons agree). 22 pairs. The only tier
             ``etl.forenames.forename_key`` folds.
  inferred   the rolls say it and no editor did: a Latin case ending on one
             stem (Ermentrud-a beside Ermentrud-e), one family's records
             written both ways (Alesia beside Alice in 28 families), or one
             volume saying what two are wanted for. 2,364 pairs, proposed and
             not folded.
  uncertain  the editors printed the two words together and they are NOT two
             spellings of one name (Giles/Egidio is a translation,
             "Nicholas ( John )" is a correction, "Ermentrude ( Ermetruda )"
             is a letter lost somewhere between the roll and the scanner), or
             the two merely read alike and nobody printed them together.
             180 pairs, and these are the ones worth a reader's afternoon.

    python3 -m etl.forenameforms --db data/rolls.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

from etl.backrefs import CONFIDENCE
from etl.db import connect as db_connect
from etl.io import log, upsert_decision_csv
from etl.people import MIN_XREF_VOLUMES
from etl.phonetic import skeleton

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "forename_forms.csv")
COLS = ["variant", "canonical", "confidence", "basis", "variant_seen",
        "canonical_seen", "variant_share_forename", "canonical_share_forename",
        "variant_kind", "index_volumes", "gloss_writs", "same_person",
        "latin_ending", "evidence", "example_entries", "status", "decided_by",
        "note"]

# The three the project uses everywhere, imported rather than retyped: a fourth
# word here would be a fourth idea of what evidence is.
EXACT, INFERRED, UNCERTAIN = CONFIDENCE

# Taken from etl.latinheads rather than invented again, exactly as etl.placewords
# took them: the same shape of question about the same corpus, and two passes
# disagreeing about where "nearly always" begins would be two ideas of evidence
# in one pipeline.
try:                                  # pragma: no cover - import shape only
    from etl.latinheads import ALWAYS_COMPOUND, MIN_ATTESTATIONS, NEVER_COMPOUND
except Exception:                     # pragma: no cover
    ALWAYS_COMPOUND, NEVER_COMPOUND, MIN_ATTESTATIONS = 0.90, 0.10, 20

# What a word does in the editors' own columns.
A_FORENAME = "forename"
NOT_A_FORENAME = "not-a-forename"
BOTH = "both"
TOO_RARE = "too-rare-to-say"

# How a pair came to be proposed, in the row, so a curator sees the reason and
# not only the verdict.
BY_BRACKET = "the calendar's own bracket"
BY_SEE = "the index files one under the other"
BY_VARIANT_LINE = "one index headword prints both"
BY_ONE_PERSON = "one person written both ways"
BY_LATIN_ENDING = "a Latin case ending on one stem"
BY_SHAPE = "reads as one name, and nothing the editors did says so"

# The editors print the English form first and the roll's word in brackets:
# "Ermentrude ( Ermetruda )". Both sides capitalised and at least three letters,
# so "Salop ( co )" and a bracketed page number are not names. The spacing is
# the scanner's business and is allowed to be anything.
GLOSS_RE = re.compile(r"\b([A-Z][a-z]{2,})\s*\(\s*([A-Z][a-z]{2,})\s*\)")
# The index line as printed: "Maresey, Ermentrude wife of Thomas de, 208." The
# first capitalised word after the headword's comma is the forename slot.
SLOT_RE = re.compile(r"[A-Z][a-z]{2,}")
# How far past the comma to look for the name. "Talbot, Sir Gilbert" and
# "Bek, Master Thomas" put a role word in front of it; three words is enough
# for "Maresey, Ermentrude wife of Thomas de" and short enough that a line
# whose forename the scanner ate does not donate the surname of the man in its
# description instead.
SLOT_WORDS = 3
# A word set as a name is set with one capital: enough to count how often the
# calendars write a name, without parsing the prose around it.
WORD_RE = re.compile(r"\b[A-Z][a-z]{2,}\b")
# The Latin endings a feminine or masculine forename takes, longest first, as
# etl.forenames writes them. A shared stem under two of these is one name
# declined twice, which is a fact about Latin and not about these rolls.
LATIN_ENDINGS = ("ius", "ium", "us", "um", "io", "ii", "o", "i", "e", "a")
MIN_STEM = 5

# What stands in the forename slot and is not a name: "Talbot, Sir Gilbert",
# "Bek, Master Thomas", "Maresey, Ermentrude wife of Thomas de". Taken from the
# vocabularies etl.relations already keeps, the same way etl.aalt.index_parser
# takes them, so there is one idea in this project of what a role word is.
# "sir" is added because TITLE_WORDS does not carry it and the calendars print
# it constantly; adding it there instead would change how relations are read.
_ROLE_WORDS: frozenset | None = None


def role_words() -> frozenset:
    global _ROLE_WORDS
    if _ROLE_WORDS is None:
        from etl.relations import KIN_WORDS, TITLE_WORDS
        _ROLE_WORDS = frozenset(
            {w.lower() for w in TITLE_WORDS} | {w.lower() for w in KIN_WORDS}
            | {"sir", "dame", "kt", "the", "see", "cont", "late", "his", "her"})
    return _ROLE_WORDS

# Pairs this project has refused for years, and the reason is historical rather
# than orthographic: Margaret and Margery are two names, Isabel is not
# Elizabeth, Gerard is not Gerald. They are held here as KEYS so a printed
# equation cannot quietly overturn an editorial judgement; a pair that meets
# one is written out as `uncertain` with the refusal named, never folded.
# Kept in etl.forenames, beside the map they qualify, and imported.


def refusals() -> frozenset:
    from etl.forenames import NEVER_ONE_NAME
    return NEVER_ONE_NAME


# ---------------------------------------------------------------------------
# what a word does in the editors' columns
# ---------------------------------------------------------------------------
def slots(conn) -> tuple[dict, dict, dict]:
    """(forename slot, surname slot, place slot) counts per spelling.

    The forename slot is read from the line as printed and only falls back to
    the parsed column, because the parser gates that column on the very list
    this derivation exists to enlarge. Read from PERSON lines only: on a place
    line the word after the comma is a spelling of the place or its county
    ("Maidstone, Maydenstan", "Alcester, co. Warwick"), and counting those as
    forenames is what first made this pass propose Middelton = Middleton.

    The surname slot counts a headword the editors put a forename after, which
    is what makes a headword a surname rather than a person with no surname of
    their own."""
    fore: collections.Counter = collections.Counter()
    surn: collections.Counter = collections.Counter()
    place: collections.Counter = collections.Counter()
    try:
        rows = conn.execute("SELECT headword, forename, entry_type, raw"
                            " FROM printed_index")
    except Exception:
        rows = []
    for head, parsed, kind, raw in rows:
        h = (head or "").strip()
        if kind == "place" and h:
            place[h] += 1
            continue
        if kind != "person":
            continue
        word = slot_word(raw) or (parsed or "").strip().split(" ")[0]
        if is_name_shaped(word):
            fore[word] += 1
            if h:
                surn[h] += 1
    try:
        for f, n in conn.execute(
                "SELECT forename, COUNT(*) FROM persons"
                " WHERE forename IS NOT NULL AND forename <> '' GROUP BY 1"):
            f = (f or "").strip()
            if is_name_shaped(f):
                fore[f] += n
    except Exception:
        pass
    return merge_case(fore), merge_case(surn), merge_case(place)


def slot_word(raw: str | None) -> str:
    """The forename an index line prints, read off the line as printed.

    "Maresey, Ermentrude wife of Thomas de, 208." -> Ermentrude. The first
    capitalised word after the headword's comma, except that the editors put a
    role in front of the name often enough to matter ("Talbot, Sir Gilbert"),
    so a role word is stepped over rather than taken."""
    _, sep, rest = (raw or "").partition(",")
    if not sep:
        return ""
    for word in SLOT_RE.findall(rest)[:SLOT_WORDS]:
        if is_name_shaped(word):
            return word
    return ""


def is_name_shaped(word: str | None) -> bool:
    """Could this word be somebody's name at all?"""
    w = (word or "").strip()
    return bool(w) and w.isalpha() and w.lower() not in role_words()


def printed_as_a_name(word: str) -> bool:
    """Is this the way the books set a name: one capital, then lower case?

    Applied after `merge_case` has chosen each word's usual casing, so JOHN and
    JOhn are already John by the time it is asked. What it removes is the token
    that is only ever shouted: a running head or a leader the scanner read as a
    word ("SOR", "FORE"), which has no lower-case life anywhere in the corpus
    and is not a name in any of its appearances."""
    return len(word) > 1 and word[:1].isupper() and word[1:].islower()


def merge_case(counts: collections.Counter) -> collections.Counter:
    """One entry per spelling, with the casing the corpus prints most.

    A scanned running head gives JOHN, JOHn and JOhn, and a lowercase line
    gives john. They are one word written by a scanner having a bad day, not
    four spellings, and left apart they fill the queue with pairs that say
    nothing. Counts are summed onto the commonest casing, and a tie goes to the
    casing the books actually set a name in, then to the alphabet, so that two
    runs over one corpus can never disagree about which form is the word."""
    by_low: dict = collections.defaultdict(collections.Counter)
    for word, n in counts.items():
        by_low[word.lower()][word] += n
    out: collections.Counter = collections.Counter()
    for forms in by_low.values():
        best = max(forms.items(),
                   key=lambda kv: (kv[1], printed_as_a_name(kv[0]), kv[0]))
        out[best[0]] = sum(forms.values())
    return out


def classify_word(share: float, total: int) -> str:
    """Which of the three a word is in the editors' columns, or that they do
    not say. Same thresholds and the same silence-is-a-finding rule as
    etl.latinheads."""
    if total < MIN_ATTESTATIONS:
        return TOO_RARE
    if share >= ALWAYS_COMPOUND:
        return A_FORENAME
    if share <= NEVER_COMPOUND:
        return NOT_A_FORENAME
    return BOTH


# ---------------------------------------------------------------------------
# the editors' printed equations
# ---------------------------------------------------------------------------
def from_the_entries(conn) -> tuple[dict, dict, collections.Counter]:
    """One pass over the calendars: the brackets, where to read one, and how
    often each name is written at all.

    Three answers from one scan because they are three answers about the same
    536,214 entries, and because the scan is the expensive part.

    The brackets are counted by WRIT and not by reading: this corpus keeps
    every reading of a writ it holds and never deletes one, so the Maresey
    bracket is printed once and read twice (REF and the Archive scan). A pair
    attested "twice" by one printed line would be the Giyfford trap in
    miniature. Two readings of one writ share a date and a text, so they
    collapse to one.

    The mentions are what makes the direction of a fold readable: the index
    writes Ermentrude and Ermentruda in its forename slot once each, and the
    calendars write Ermentrude 26 times and Ermentruda 7, which is how one can
    tell which of them the editors were translating into."""
    writs: dict = collections.defaultdict(set)
    where: dict = {}
    said: collections.Counter = collections.Counter()
    try:
        rows = conn.execute("SELECT id, slug, entry_date, text_hash, entry_text"
                            " FROM entries")
    except Exception:
        return {}, {}, said
    for eid, slug, date, thash, text in rows:
        text = text or ""
        for w in WORD_RE.findall(text):
            said[w] += 1
        for m in GLOSS_RE.finditer(text):
            a, b = m.group(1), m.group(2)
            if a.lower() == b.lower():
                continue
            key = (a, b)
            writs[key].add(date or thash or f"e{eid}")
            where.setdefault(key, slug)
    return {k: len(v) for k, v in writs.items()}, where, merge_case(said)


def sees(conn) -> dict:
    """pair -> the volumes whose index files the one under the other.

    "Alianora. See Eleanor." A headword judgement, so it carries the whole
    family filed under it and is held to MIN_XREF_VOLUMES volumes below."""
    out: dict = collections.defaultdict(set)
    try:
        rows = conn.execute(
            "SELECT volume_ia_id, headword, see FROM printed_index"
            " WHERE see IS NOT NULL AND see <> ''")
    except Exception:
        return {}
    for vol, head, see in rows:
        h, s = (head or "").strip(), (see or "").strip()
        if h.isalpha() and s.isalpha() and h.lower() != s.lower():
            out[(h, s)].add(vol)
    return out


def variant_lines(conn) -> dict:
    """pair -> the volumes printing both spellings on one headword line."""
    out: dict = collections.defaultdict(set)
    try:
        rows = conn.execute("SELECT volume_ia_id, canonical, variant"
                            " FROM printed_index_variants WHERE kind = 'person'")
    except Exception:
        return {}
    for vol, canon, var in rows:
        c, v = (canon or "").strip(), (var or "").strip()
        if c.isalpha() and v.isalpha() and c.lower() != v.lower():
            out[(c, v)].add(vol)
    return out


def one_person(conn) -> dict:
    """pair -> how many surnames carry both spellings on one family's records.

    Not an editorial statement: the rolls' own. Two person records under one
    surname key whose forenames read as one name are one person written twice,
    which is what "Alicia de Camoys" and "Alice de Camoys" are. The surname key
    is the project's own, so this cannot come to hold a second opinion about
    when two surnames are one."""
    by_surname: dict = collections.defaultdict(set)
    try:
        rows = conn.execute(
            "SELECT surname_key, forename FROM persons"
            " WHERE surname_key IS NOT NULL AND surname_key <> ''"
            "   AND forename IS NOT NULL AND forename <> ''")
    except Exception:
        return {}
    for key, fore in rows:
        f = (fore or "").strip()
        if f.isalpha():
            by_surname[key].add(f)
    out: collections.Counter = collections.Counter()
    for names in by_surname.values():
        if len(names) < 2:
            continue
        by_shape: dict = collections.defaultdict(list)
        for f in names:
            by_shape[skeleton(f)].append(f)
        for group in by_shape.values():
            for i, a in enumerate(group):
                for b in group[i + 1:]:
                    out[tuple(sorted((a, b)))] += 1
    return out


def latin_pair(a: str, b: str) -> bool:
    """Is one of these the other with a different Latin ending on one stem?

    Ermentrud-a beside Ermentrud-e, Alici-a beside Alic-e. A fact about Latin
    declension, so it is inferred and never exact: the stem being shared says
    the two decline together, not that any editor wrote them of one woman."""
    la, lb = a.lower(), b.lower()
    for x, y in ((la, lb), (lb, la)):
        for e1 in LATIN_ENDINGS:
            if not x.endswith(e1) or len(x) - len(e1) < MIN_STEM:
                continue
            stem = x[: -len(e1)]
            if y == stem:
                return True
            for e2 in LATIN_ENDINGS:
                if y.endswith(e2) and y[: -len(e2)] == stem:
                    return True
    return False


def one_spelling(a: str, b: str) -> bool:
    """Do these two read as one name, or only as two names that look alike?

    ``etl.phonetic.skeleton`` and nothing shallower. Measured against the
    refusals etl.forenames has held for years: Margaret/Margery, Isabel/
    Elizabeth, Gerard/Gerald, John/Joan and Alan/Ellen all have different
    skeletons, and three of the five are merged by ``misreading_of``, which is
    why that shallower test is not used here. A name key that groups people
    cannot be built on a test that cannot keep John and Joan apart."""
    ka, kb = skeleton(a), skeleton(b)
    return bool(ka) and ka == kb


# ---------------------------------------------------------------------------
# the two roads the editors did not print
# ---------------------------------------------------------------------------
# Shape alone is the weakest thing that can be said about two names, so it is
# held to the floor etl.latinheads puts under any proportion: below
# MIN_ATTESTATIONS the corpus is not saying anything, and the 33,033 spellings
# blocked by their skeleton yield 18,832 pairs, nearly all of them one scan's
# damage. At the floor it is 70, which is a queue a person can work.
SHAPE_FLOOR = MIN_ATTESTATIONS
# A Latin ending on a shared stem has no floor under it at all, and the reason
# is the question this module was written to answer. Both sides are already
# gated to the forename class, the stem is identical, and the row folds
# nothing, so a loose floor costs a curator's time and not the corpus. A floor
# of 2 would have been tidier and would have hidden Ermentruda beside
# Ermentrude, because the index writes each of them in the forename slot
# exactly once. Rare is not the same as doubtful.
STEM_FLOOR = 1


def stem_pairs(vocab: list, seen: collections.Counter) -> set:
    """Pairs that are one stem carrying two Latin endings.

    Ermentrud-a beside Ermentrud-e: the road that answers the question this
    module was written for, and no editor ever printed it, because declining a
    Latin noun was not something the editors thought needed saying."""
    by_stem: dict = collections.defaultdict(set)
    for w in vocab:
        if seen[w] < STEM_FLOOR:
            continue
        low = w.lower()
        for end in LATIN_ENDINGS:
            if low.endswith(end) and len(low) - len(end) >= MIN_STEM:
                by_stem[low[: -len(end)]].add(w)
                break
    out = set()
    for forms in by_stem.values():
        forms = sorted(forms)
        for i, a in enumerate(forms):
            for b in forms[i + 1:]:
                out.add((a, b))
    return out


def shape_pairs(vocab: list, seen: collections.Counter) -> set:
    """Pairs that read as one name and that nobody printed together."""
    by_shape: dict = collections.defaultdict(set)
    for w in vocab:
        if seen[w] >= SHAPE_FLOOR:
            by_shape[skeleton(w)].add(w)
    out = set()
    for forms in by_shape.values():
        forms = sorted(forms)
        for i, a in enumerate(forms):
            for b in forms[i + 1:]:
                out.add((a, b))
    return out


# ---------------------------------------------------------------------------
def derive(conn) -> list:
    """Every pair of forename spellings the corpus gives a reason to join."""
    fore, surn, place = slots(conn)
    share: dict = {}
    kind: dict = {}
    for w, n in fore.items():
        other = surn.get(w, 0) + place.get(w, 0)
        share[w] = n / (n + other)
        kind[w] = classify_word(share[w], n + other)
    # The words the editors write as forenames and never as a family or a
    # place. THE gate on every pair below.
    forename_class = {w for w in fore if share[w] >= ALWAYS_COMPOUND
                      and printed_as_a_name(w)}

    # The spelling the corpus prints most for each word, so a pair read out of
    # an entry ("Ermentrude") and a pair read out of the index meet as one key.
    cased = {w.lower(): w for w in fore}

    def known(w: str) -> str:
        return cased.get((w or "").strip().lower(), (w or "").strip())

    gloss, gloss_where, written = from_the_entries(conn)
    see = sees(conn)
    variants = variant_lines(conn)
    persons = one_person(conn)
    never = refusals()

    # Every pair anyone has a reason to look at, and where the reason came
    # from. A pair may arrive by more than one road, so the evidence is
    # gathered per pair before any verdict is reached.
    seen: dict = collections.defaultdict(lambda: {
        "gloss": 0, "gloss_at": "", "see": 0, "variant": 0, "person": 0,
        "direction": None})
    for (a, b), n in gloss.items():
        a, b = known(a), known(b)
        r = seen[tuple(sorted((a, b)))]
        r["gloss"] += n
        r["gloss_at"] = r["gloss_at"] or gloss_where.get((a, b), "")
        # the calendar's own form stands OUTSIDE the bracket
        r["direction"] = r["direction"] or a
    for (a, b), vols in see.items():
        a, b = known(a), known(b)
        r = seen[tuple(sorted((a, b)))]
        r["see"] = max(r["see"], len(vols))
        r["direction"] = r["direction"] or b        # "Alianora. See Eleanor."
    for (a, b), vols in variants.items():
        a, b = known(a), known(b)
        r = seen[tuple(sorted((a, b)))]
        r["variant"] = max(r["variant"], len(vols))
        r["direction"] = r["direction"] or a        # the headword leads the line
    for (a, b), n in persons.items():
        seen[tuple(sorted((known(a), known(b))))]["person"] += n

    # Two roads nobody printed, so they are generated rather than read. Both
    # are drawn only from spellings the editors write as forenames and never as
    # a family or a place, which is what keeps this from being a pass over
    # every word in the corpus.
    vocab = sorted(forename_class)
    for pair in stem_pairs(vocab, fore) | shape_pairs(vocab, fore):
        seen[pair]                                  # evidence stays empty

    out = []
    for (a, b), ev in seen.items():
        # BOTH sides have to be words the editors write as forenames, and the
        # test is the share, not the count. The brackets and the Sees carry
        # every kind of name the calendars print and are overwhelmingly about
        # families: without this gate the pass proposed 67,913 pairs, among
        # them Middelton = Middleton and Luke = Lucca, and every bare-forename
        # index line whose "See" points at the SURNAME the person is filed
        # under ("Alice. See Kirkby") rather than at another spelling of Alice.
        #
        # The share and not the count, because a name is not a Latin particle:
        # the index writes John in its forename slot 80,463 times and
        # Ermentrude once, and both are forenames. What can be said about a
        # rare one is not how often it is written but that the editors never
        # once filed it as a family or a place, which is what a share of
        # 1.000 says.
        if not (a in forename_class and b in forename_class):
            continue
        spelling = one_spelling(a, b)
        if not (spelling or latin_pair(a, b)
                or ev["gloss"] or ev["see"] or ev["variant"]):
            continue                  # neither one name nor printed as one
        # Which of the two is the name and which is the form of it. The
        # editors decide it where they said anything: a See points AT the
        # headword, a bracket holds the roll's word and leaves the calendar's
        # own outside it. Where they said nothing, the calendars' own usage
        # does: Ermentrude is written 26 times and Ermentruda 7, so Ermentruda
        # is the form. The index slot breaks a tie only because it is a second
        # count of a smaller thing, and the alphabet breaks the last one so
        # that two runs over one corpus never disagree.
        canon = ev["direction"] or max(
            (a, b), key=lambda w: (written.get(w, 0), fore.get(w, 0), w))
        variant = b if canon == a else a
        conf, basis, note = _verdict(canon, variant, ev, spelling, never)
        if conf == EXACT and not written.get(canon):
            # Folding a spelling into a form the calendars never write is
            # folding it into nothing. Two index volumes file Cuyk under
            # Cuijk, and Cuijk appears in no entry in this corpus, because it
            # is a town in Brabant and not a forename at all.
            conf, note = INFERRED, ("the editors file it there, but no entry"
                                    " in this corpus writes the headword")
        out.append({
            "variant": variant, "canonical": canon, "confidence": conf,
            "basis": basis,
            "variant_seen": written.get(variant, 0),
            "canonical_seen": written.get(canon, 0),
            "variant_share_forename": round(share.get(variant, 0.0), 3),
            "canonical_share_forename": round(share.get(canon, 0.0), 3),
            "variant_kind": kind.get(variant, TOO_RARE),
            "index_volumes": max(ev["see"], ev["variant"]),
            "gloss_writs": ev["gloss"], "same_person": ev["person"],
            "latin_ending": "yes" if latin_pair(canon, variant) else "",
            "evidence": _evidence(canon, variant, ev, spelling),
            "example_entries": ev["gloss_at"],
            "status": "proposed", "decided_by": "etl.forenameforms",
            "note": note})
    order = {EXACT: 0, INFERRED: 1, UNCERTAIN: 2}
    out.sort(key=lambda r: (order[r["confidence"]], -r["variant_seen"],
                            r["variant"]))
    return out


def _verdict(canon: str, variant: str, ev: dict, spelling: bool,
             never: frozenset) -> tuple:
    """(confidence, basis, note) for one pair.

    The bracket and the See are held to different bars on purpose. A bracket
    is the editors equating two words about ONE person in ONE writ, and being
    wrong about it costs that one woman her spelling. A See is a judgement
    about a headword and carries every record filed under it, which is how a
    single OCR'd "Giyfford. See Clifford." once moved 2,427 entries; so a See
    must clear MIN_XREF_VOLUMES volumes, the bar the rest of this project
    already holds index cross-references to."""
    from etl.forenames import forename_key
    pair = tuple(sorted((forename_key(canon), forename_key(variant))))
    if pair in never:
        return UNCERTAIN, BY_SHAPE, (
            f"{canon} and {variant} are held apart by etl.forenames as"
            f" historically distinct; a printed equation does not overturn that")
    if spelling and ev["gloss"]:
        return EXACT, BY_BRACKET, ""
    if spelling and ev["see"] >= MIN_XREF_VOLUMES:
        return EXACT, BY_SEE, ""
    if spelling and ev["variant"] >= MIN_XREF_VOLUMES:
        return EXACT, BY_VARIANT_LINE, ""
    # Asked before the shape, because a shared stem under two Latin endings is
    # a fact about the language and does not need the skeleton to agree:
    # Matheum and Matheus decline together and skeleton reads them as mathm and
    # maths. It is inferred and never exact all the same, because the stem says
    # the two forms decline together, not that any editor wrote them of one man.
    if latin_pair(canon, variant):
        return INFERRED, BY_LATIN_ENDING, ""
    if spelling and (ev["see"] or ev["variant"]):
        return INFERRED, BY_SEE if ev["see"] else BY_VARIANT_LINE, (
            "one volume, where two are wanted")
    if spelling and ev["person"]:
        return INFERRED, BY_ONE_PERSON, ""
    if not spelling:
        # The editors put the two words in one bracket and they are not two
        # ways of writing one name: "Nicholas ( John )", "Giles ( Egidio )",
        # "Ermentrude ( Ermetruda )". Some are a correction, some are the Latin
        # behind the name rather than a spelling of it, and some are a dropped
        # letter; the difference is not something a skeleton can see. These are
        # the rows worth a reader's afternoon, not the rows to fold quietly.
        printed = ev["gloss"] or ev["see"] or ev["variant"]
        return UNCERTAIN, BY_BRACKET if printed else BY_SHAPE, (
            "the editors printed the two together; they are not two spellings"
            " of one name, so this is a translation, a correction, or a"
            " letter lost in the printing, and only a reader can say which"
            if printed else "")
    return UNCERTAIN, BY_SHAPE, ""


def _evidence(canon: str, variant: str, ev: dict, spelling: bool) -> str:
    """The reason, in the words a curator reads, with its counts."""
    said = []
    if ev["gloss"]:
        said.append(f"the calendar prints \"{canon} ( {variant} )\" in"
                    f" {ev['gloss']} writ" + ("s" if ev["gloss"] > 1 else ""))
    if ev["see"]:
        said.append(f"{ev['see']} index volume"
                    + ("s" if ev["see"] > 1 else "")
                    + f" file {variant} under {canon}")
    if ev["variant"]:
        said.append(f"{ev['variant']} index volume"
                    + ("s" if ev["variant"] > 1 else "")
                    + " print both on one headword line")
    if ev["person"]:
        said.append(f"{ev['person']} famil"
                    + ("ies" if ev["person"] > 1 else "y")
                    + " carry both spellings")
    if latin_pair(canon, variant):
        said.append("one stem, two Latin endings")
    said.append("they read as one name" if spelling
                else "they do not read as one spelling")
    return "; ".join(said)


# ---------------------------------------------------------------------------
# reading the verdict back
# ---------------------------------------------------------------------------
def load(path: str = OUT) -> dict:
    """variant (lowercased) -> the spelling the editors file it under.

    Only what a caller is entitled to: rows the editors settled themselves
    (`exact`), plus any row a human has confirmed, minus any row a human has
    rejected. `inferred` and `uncertain` are proposals and fold nothing.

    Missing file gives an empty map and every spelling then stands as the
    rolls wrote it, which is the safe failure: two spellings left apart are a
    search that misses, two spellings wrongly joined are two people made one.
    """
    out: dict = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            var = (r.get("variant") or "").strip().lower()
            canon = (r.get("canonical") or "").strip()
            status = (r.get("status") or "").strip().lower()
            if not var or not canon or status == "rejected":
                continue
            if (r.get("confidence") or "").strip() == EXACT or status == "confirmed":
                out[var] = canon
    return out


def write(rows: list, path: str = OUT) -> int:
    """Keep a curator's verdict: a rerun must not undo a human."""
    return upsert_decision_csv(path, COLS, rows, ("variant", "canonical"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.forenameforms", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    rows = derive(conn)
    conn.close()
    n = write(rows, args.out)
    for conf in CONFIDENCE:
        named = [r for r in rows if r["confidence"] == conf]
        log(f"  {conf}: {len(named)}  " + ", ".join(
            f"{r['variant']}={r['canonical']}" for r in named[:8]), args.quiet)
    log(f"{len(rows)} pairs, +{n} new -> {args.out}", args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
