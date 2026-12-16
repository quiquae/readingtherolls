"""Which words in the place column belong to the place, and which fell into it.

The calendars print the place in a narrow margin beside the entry, and a scan
that reads the two together brings the first word of the entry back with the
place: "John Westminster", "Alice Westminster", "Commitment Westminster". Read
the other way round it brings the last word forward: "Westminster John".

That much was known, and `etl.locations` dropped a leading word whenever
`is_forename` recognised it. Being a forename is the wrong question. It answers
yes for Rose and Barnard, and Rose Castle and Barnard Castle are places: 382
entries were filed under a place called "Castle" because two real castles had
their names taken off them. It answers yes for Merton (one vowel from Martin),
so Merton Priory became "Priory". And it says nothing at all about the other
end of the string, which is how "Westminster John" became a place with 18
entries of its own.

The right question is not what a word IS but what it DOES, and the place column
answers it. If the place is written on its own nearly every time, the extra word
is not part of its name:

  john      746 entries write "John <place>",  308,928 write those places alone
  william   334                                289,625
  alice       3                                210,292

If it is hardly ever written without the extra word, the extra word IS the name:

  rose      215 entries write "Rose <place>",       13 write those places alone
  matildis   82 entries write "<place> Matildis",    0   (Castrum Matildis)
  thames     37 entries write "<place> Thames",      0   (Pomfret-on-Thames)

And in between the rolls do not settle it, so nothing is stripped and the row
says so. Barnard sits at 0.100 and Constance at 0.179; a rule that forced them
into one class or the other would be inventing an answer the corpus has not
given.

A surname and a place name genuinely can be the same word: there were people
called Westminster, and Westminster is where the king was. The editors' own
printed index says both things at once, so both counts are carried on every row
as evidence, and neither decides the verdict. What decides it is whether the
place is written without the word.

The margin catches the entry at both ends and the entry has two ends too. A
forename is what stands at the START of a body when the body is a bond
("John Hamound and John de Hasshefold acknowledge that they owe..."), and that
is the bleed this began with. But most bodies do not open with a person. They
open with the ACT -- Grant, Pardon, Commitment, Safe-conduct, Inspeximus -- and
those words bleed into the margin exactly the same way, which is how the
gazetteer came to hold a place called Commitment and eight spellings of a place
called Inspeximus.

Being an act name is no more the verdict than being a forename was, and the
words are dangerous to judge on the place column alone: "London" ends 3,131
place strings and is dispensable in nearly all of them, because "Windsor" and
"Westminster" stand alone, and a rule that reasoned only from that would take
London off the Tower of London.

So the widened question is asked of the BODY, which is where the word came
from. A calendar entry is set with its first word capitalised: 98.4% of the
536,214 in this corpus are. An entry whose head has been lifted into the margin
begins in the middle of itself, in lower case, and the corpus says so out loud:

  place column          bodies beginning headless
  Commitment <place>    77.2%      <place> alone   1.0%
  Safe-conduct <place>  86.7%
  Simple <place>        77.8%
  New <place>            0.0%      (New Temple: nothing left a body)
  King's <place>         0.0%      (King's Cliffe)
  <place> London         0.6%      (Tower of London)
  In <place>             8.2%      (In camp before Bergerac -- a real dateline)

    python3 -m etl.placewords --db data/rolls.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sys

from etl.db import connect as db_connect
from etl.forenames import is_forename
from etl.io import log, upsert_decision_csv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "place_column_words.csv")
COLS = ["word", "side", "kind", "share_without", "written_with",
        "written_without", "places", "places_written_without", "examples",
        "index_place", "index_person", "opens_bodies", "headless_beside",
        "headless_elsewhere", "written_as_a_place", "status", "decided_by",
        "note"]

# The two ends a stray word can arrive at. "before" is the entry's first word
# carried back with the margin, "after" is the margin carried forward into the
# entry; they are counted separately because a word may be bleed at one end and
# part of a name at the other ("Thames" never opens a dateline and closes 37).
SIDES = ("before", "after")

# "Nearly always" and "nearly never", and the floor under which a proportion is
# noise. Taken from etl.latinheads rather than invented again: it asks the same
# shape of question of the same corpus (what share of this word's appearances
# behave one way), and two passes that disagree about where nearly-always
# begins would be two ideas of evidence in one pipeline.
try:                                  # pragma: no cover - import shape only
    from etl.latinheads import ALWAYS_COMPOUND, MIN_ATTESTATIONS, NEVER_COMPOUND
except Exception:                     # pragma: no cover
    ALWAYS_COMPOUND, NEVER_COMPOUND, MIN_ATTESTATIONS = 0.90, 0.10, 20
NEARLY_ALWAYS = ALWAYS_COMPOUND
NEARLY_NEVER = NEVER_COMPOUND

# "More often than not". A plain majority, and not a knob: the corpus leaves
# 1.6% of its bodies headless by itself, so a word beside which most bodies
# are headless is thirty times clear of the noise and nothing turns on where
# exactly between the two the line is drawn. It is the honest reading of the
# question, which is whether the bodies beside this word are, more often than
# not, missing the word.
MOST = 0.5

# Verdicts. Only `BLEED` licenses removing a word; every other verdict leaves
# the string as the rolls wrote it, because putting a word back is easy and
# recovering a place name nobody kept is not.
BLEED = "bleed"
PART_OF_THE_NAME = "part-of-the-name"
BOTH = "both"
TOO_RARE = "too-rare-to-say"


def tokens(name: str | None) -> list:
    """The place column split into comparable words.

    Case and edge punctuation are dropped because "Westminster." and
    "‘Westminster" are the same word written by a scanner having a bad day;
    nothing inside a word is touched, so "Berwick-on-" stays one token."""
    out = []
    for t in (name or "").replace("[", " ").replace("]", " ").split():
        t = t.strip(".,;:'’\"").lower()
        if t:
            out.append(t)
    return out


# ---------------------------------------------------------------------------
# What the corpus writes in the place column
# ---------------------------------------------------------------------------
def headless(text: str | None) -> bool:
    """Does this body begin in the middle of itself?

    The calendars set an entry's first word capitalised, and 98.4% of this
    corpus's bodies are. A body that opens lower case has lost its first word,
    and when the place column beside it holds an extra word, that is where the
    word went."""
    first = (text or "").split(None, 1)
    return bool(first) and first[0].strip(".,;:")[:1].islower()


def written_places(conn, bodies: bool = False):
    """Every string the corpus writes as a place, and how many entries write it.

    Read from `raw_location_text`, which is the margin as scanned, and cleaned
    the way the resolution pass cleans it EXCEPT for the rule being derived:
    the counts have to be of the strings the rule will actually be handed, or
    the evidence is about a different corpus from the one it governs.

    `bodies=True` also counts, per string, how many of those entries begin
    headless, in the same pass and from the same rows: the two numbers have to
    be of the same entries or the share between them means nothing."""
    from etl.locations import clean_raw_location      # circular at module level
    counts: collections.Counter = collections.Counter()
    lost: collections.Counter = collections.Counter()
    if not bodies:
        for raw, n in conn.execute(
                "SELECT raw_location_text, COUNT(*) FROM entries"
                " WHERE raw_location_text IS NOT NULL AND raw_location_text <> ''"
                " GROUP BY 1"):
            key = " ".join(tokens(clean_raw_location(raw, drop_bleed=False)))
            if key:
                counts[key] += n
        return counts
    try:
        rows = conn.execute(
            "SELECT raw_location_text, entry_text FROM entries"
            " WHERE raw_location_text IS NOT NULL AND raw_location_text <> ''")
    except Exception:
        # no bodies to read: the derivation asks only the forename question,
        # which is the question it asked before the bodies were consulted
        return written_places(conn), lost
    for raw, text in rows:
        key = " ".join(tokens(clean_raw_location(raw, drop_bleed=False)))
        if key:
            counts[key] += 1
            lost[key] += 1 if headless(text) else 0
    return counts, lost


def opening_words(conn) -> collections.Counter:
    """The words this corpus opens an entry with, and how often.

    The candidates for the widened question, and read off the corpus rather
    than listed: an act name is whatever word the calendars actually put at
    the head of a body. It is a candidate list and never a verdict -- "John"
    opens 13,181 bodies and "Westminster" opens 1,977, and neither fact by
    itself takes a word out of a place name.

    A missing `entry_text` yields nothing, and the derivation then asks only
    the forename question, which is exactly what it asked before."""
    counts: collections.Counter = collections.Counter()
    try:
        rows = conn.execute("SELECT entry_text FROM entries")
    except Exception:
        return counts
    for (text,) in rows:
        first = (text or "").split(None, 1)
        if first:
            counts[first[0].strip(".,;:").lower()] += 1
    return counts


def observed(written: collections.Counter,
             lost: collections.Counter | None = None) -> dict:
    """(side, word) -> Counter of the rest of the string it was attached to.

    With `lost`, a second dict of the same shape counting the headless bodies
    among them, so every count the verdict uses is drawn from one reading of
    one set of entries."""
    seen: dict = {s: collections.defaultdict(collections.Counter) for s in SIDES}
    gone: dict = {s: collections.defaultdict(collections.Counter) for s in SIDES}
    for key, n in written.items():
        parts = key.split()
        if len(parts) < 2:
            continue
        h = (lost or {}).get(key, 0)
        seen["before"][parts[0]][" ".join(parts[1:])] += n
        seen["after"][parts[-1]][" ".join(parts[:-1])] += n
        gone["before"][parts[0]][" ".join(parts[1:])] += h
        gone["after"][parts[-1]][" ".join(parts[:-1])] += h
    return seen if lost is None else (seen, gone)


def classify(share_without: float, total: int, licensed: bool = True) -> str:
    """Which of the three a word is at this end, or that the rolls do not say.

    `licensed` is whether anything besides the place column vouches for taking
    this word off. It is True for a forename, which `etl.forenames` has
    already found to be a person's name, and for a word the bodies show
    leaving one. It is False for a word that merely LOOKS dispensable, and
    then the answer is BOTH: the place column dispenses with it and no body
    lost it, so the rolls have not settled which it is and nothing is
    stripped. "London" after a place name sits exactly there."""
    if total < MIN_ATTESTATIONS:
        return TOO_RARE
    if share_without >= NEARLY_ALWAYS:
        return BLEED if licensed else BOTH
    if share_without <= NEARLY_NEVER:
        return PART_OF_THE_NAME
    return BOTH


# ---------------------------------------------------------------------------
# The editors' index, carried as evidence and never as the verdict
# ---------------------------------------------------------------------------
def index_support(conn, words: set) -> dict:
    """word -> (times set as a place headword, times set as a person headword).

    A word can be both, and the interesting ones are: the rolls hold people
    surnamed Westminster and a Westminster the king wrote from. That is why
    this is printed beside the verdict and does not make it. Missing indexes
    give every word (0, 0), which says nothing and refutes nothing."""
    from etl.textnorm import fold_name
    want = {fold_name(w): w for w in words}
    place: collections.Counter = collections.Counter()
    person: collections.Counter = collections.Counter()
    try:
        rows = conn.execute("SELECT headword, entry_type FROM printed_index"
                            " WHERE entry_type IN ('place','person')")
    except Exception:
        return {w: (0, 0) for w in words}
    for head, kind in rows:
        f = fold_name(head or "")
        w = want.get(f)
        if w is None:
            continue
        (place if kind == "place" else person)[w] += 1
    return {w: (place[w], person[w]) for w in words}


# ---------------------------------------------------------------------------
def derive(conn) -> list:
    """Every word the place column carries at one of its ends that has a job
    somewhere else in the corpus, with what that word does here.

    Two candidate classes, both read off the corpus and neither of them a
    verdict. A FORENAME is what the margin catches at the head of a bond, and
    `etl.forenames` is the corpus's own record of which words those are. An
    OPENING WORD is what the margin catches at the head of an act, and
    `opening_words` counts them straight out of `entry_text`. Widening past
    the two was measured and refused: "king's" stands at 0.989 in the place
    column and "new" at 0.914, and neither opens a body, so a rule that asked
    every word would take King's Cliffe to Cliffe and the New Temple to the
    Temple, which is the mistake the place layer exists to undo.

    What licenses taking a word off differs between the classes, because what
    is known about them differs. A forename is licensed by being one, exactly
    as before. An opening word has to be shown leaving a body: MOST of the
    bodies beside it begin headless, more of them than beside the same places
    written plainly, and the place column writes the word beside a place more
    often than it writes it as one. That last is what keeps Northampton,
    Durham and Chertsey off the list; the headless test is what keeps London
    on the Tower of London and "in" on "In camp before Bergerac"."""
    written, lost = written_places(conn, bodies=True)
    seen, gone = observed(written, lost)
    opens = opening_words(conn)

    def candidate(w: str) -> bool:
        return is_forename(w) or opens.get(w, 0) >= MIN_ATTESTATIONS

    words = {w for side in SIDES for w in seen[side] if candidate(w)}
    support = index_support(conn, words)

    out = []
    for side in SIDES:
        for word, places in seen[side].items():
            if not candidate(word):
                continue
            with_word = sum(places.values())
            with_lost = sum(gone[side][word].values())
            without = sum(written.get(p, 0) for p in places)
            without_lost = sum(lost.get(p, 0) for p in places)
            total = with_word + without
            share = without / total if total else 0.0
            beside = with_lost / with_word if with_word else 0.0
            elsewhere = without_lost / without if without else 0.0
            alone = written.get(word, 0)
            out.append({
                "word": word, "side": side,
                "kind": classify(share, total, licensed=is_forename(word) or (
                    beside >= MOST and beside > elsewhere and alone < with_word)),
                "share_without": round(share, 3),
                "written_with": with_word, "written_without": without,
                "places": len(places),
                "places_written_without": sum(
                    1 for p in places if written.get(p, 0)),
                "examples": " | ".join(p for p, _ in places.most_common(4)),
                "index_place": support.get(word, (0, 0))[0],
                "index_person": support.get(word, (0, 0))[1],
                "opens_bodies": opens.get(word, 0),
                "headless_beside": round(beside, 3),
                "headless_elsewhere": round(elsewhere, 3),
                "written_as_a_place": alone,
                "status": "proposed", "decided_by": "etl.placewords",
                "note": ""})
    out.sort(key=lambda r: (r["side"], r["kind"], -r["written_with"]))
    return out


# ---------------------------------------------------------------------------
# Reading the verdict back
# ---------------------------------------------------------------------------
def load(path: str = OUT) -> dict:
    """The words a previous derivation found to be bleed, by side.

    Only `bleed` is returned: it is the one verdict that licenses removing a
    word, and a caller is entitled to nothing else. A curator's row wins, in
    both directions -- `rejected` withdraws a proposal, and editing `kind` to
    `bleed` adds one the corpus was too quiet to settle.

    Missing file gives empty sets and the strip then does nothing, which is the
    safe failure: the place stands as the rolls wrote it. Falling back to a
    guess about which words are names is what this replaced."""
    out = {s: set() for s in SIDES}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            side, word = (r.get("side") or "").strip(), (r.get("word") or "").strip()
            if (side in out and word and r.get("kind") == BLEED
                    and (r.get("status") or "").strip().lower() != "rejected"):
                out[side].add(word.lower())
    return out


_ABBR: frozenset | None = None


def _governs_the_next_word() -> frozenset:
    """Words that cannot end a place name because they take one.

    "St" is followed by the saint, "co." by the shire; take that word away and
    the abbreviation is left governing nothing, which is half a name rather
    than a shorter one. It is the same fact `etl.latinheads` measures about
    "de Sancto", said about English abbreviations, and `etl.locations` already
    keeps the list for the clause cutter, so it is read from there rather than
    typed again. Imported late because locations imports this module."""
    global _ABBR
    if _ABBR is None:
        from etl.locations import _LOC_ABBR
        _ABBR = frozenset(_LOC_ABBR)
    return _ABBR


def strip_bleed(name: str, bleed: dict | None = None) -> tuple:
    """(the place, the words that were not part of it).

    Takes a word off either end while the derivation says that end bleeds, and
    stops as soon as it would leave nothing worth calling a place: a name must
    keep a word, and a word of three letters, so Ely and Rye survive a
    neighbour that does not, and it must not be left ending in an abbreviation
    whose noun has just been removed (Bures St Mary is not Bures St, which in
    this corpus is Bury St Edmunds and 100 miles away)."""
    if bleed is None:
        bleed = _cached()
    parts = name.split()
    dropped: list = []
    changed = True
    while changed and len(parts) >= 2:
        changed = False
        for side, idx in (("before", 0), ("after", -1)):
            if len(parts) < 2:
                break
            word = parts[idx].strip(".,;:'’\"").lower()
            if word not in bleed[side]:
                continue
            rest = parts[1:] if idx == 0 else parts[:-1]
            if len(" ".join(rest)) < 3:
                continue
            if idx == -1 and rest[-1].strip(".,;:'’\"").lower() \
                    in _governs_the_next_word():
                continue
            dropped.append(parts[idx])
            parts = rest
            changed = True
    return " ".join(parts), dropped


_CACHE: dict | None = None


def _cached() -> dict:
    global _CACHE
    if _CACHE is None:
        _CACHE = load()
    return _CACHE


def write(rows: list, path: str = OUT) -> int:
    """Keep a curator's verdict: a rerun must not undo a human."""
    return upsert_decision_csv(path, COLS, rows, ("word", "side"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.placewords", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    rows = derive(conn)
    conn.close()
    n = write(rows, args.out)
    for side in SIDES:
        tally = collections.Counter(r["kind"] for r in rows if r["side"] == side)
        log(f"  {side}: " + ", ".join(f"{k} {v}" for k, v in tally.most_common()),
            args.quiet)
        for kind in (PART_OF_THE_NAME, BOTH):
            named = [r["word"] for r in rows
                     if r["side"] == side and r["kind"] == kind]
            if named:
                log(f"    {kind}: " + ", ".join(sorted(named)[:12]), args.quiet)
    log(f"{len(rows)} words classified, +{n} new -> {args.out}", args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
