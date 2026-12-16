"""Every named thing in an act, at its offset, resolved where we can resolve it.

An entry is a scene, not a subject. 61% of entries name more than one person
and 13.8% name six or more, so the question a reader has is never "who is this
entry about" but "who is in it, and doing what to whom". That question needs
the position of each name, and until now nothing recorded it.

WHAT WENT WRONG WITHOUT OFFSETS. Three extractors written on 23 August each
had to guess which of an entry's people a captured phrase referred to, and one
guessed by broadcasting: an object-side pattern attached its fact to everyone
the entry named, so a single inquisition naming six jurors and reading "held of
the king" recorded five jurors as tenants-in-chief. Corpus-wide, 761,505 false
facts. With offsets the question stops being a guess and becomes arithmetic.

WHAT A MENTION IS. One row per thing named, keyed to the ACT it sits in
(`entry_items.id`) rather than the entry. The act is the event node: twenty
jurors in one inquisition are twenty rows sharing an item_id, and reading that
scene costs one GROUP BY. `kind` is deliberately wider than persons, because
168,048 entries (28.7%) have no person link at all and are not thereby empty --
"Safe-conduct, until Easter, for the men of the prior and convent of Waltham,
bringing herring and fish from the city of Norwich" names no person and carries
a house, two places, a commodity and a season.

WHAT THIS MODULE DOES NOT DO. It assigns no roles. A role is a reading of the
frame the mention sits in, and frames are the next layer; `role` is written
NULL here and filled by the frame pass. Keeping the two apart is what makes
this module testable without a rule set: it is positional and referential only.

    python3 -m etl.mentions data/rolls_current.db

See docs/FINDINGS.md for the measurements every threshold here comes from.
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict

from .db import connect
from .itemtypes import BOUNDARY_RE
from .persons import LATIN_FORENAMES
from .textnorm import fold_name
from .cli import db_from_argv

# The clerk who wrote a Latin writ inflected the forename -- "Johanni de
# Nevill'", "Roberto Blundello" -- while the person's canonical name is the
# English nominative "John de Nevill'". etl.persons already keeps the closed
# map of Latin forms to English heads; inverting it lets a mention search for
# the forms the roll actually used. Reused, not re-derived: this is the same
# lexicon that let etl.people link these people in the first place. Measured to
# place 56,000 links a literal search misses (docs/FINDINGS.md).
_ENGLISH_TO_LATIN: dict[str, set[str]] = defaultdict(set)
for _lat, _eng in LATIN_FORENAMES.items():
    _ENGLISH_TO_LATIN[_eng].add(_lat)

SCHEMA = """
CREATE TABLE IF NOT EXISTS entry_mention (
  id          INTEGER PRIMARY KEY,
  entry_id    INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  item_id     INTEGER NOT NULL REFERENCES entry_items(id) ON DELETE CASCADE,
  seq         INTEGER NOT NULL,          -- order within the act
  kind        TEXT    NOT NULL,          -- person|place|sum|date
  surface     TEXT    NOT NULL,          -- as the clerk wrote it
  char_start  INTEGER NOT NULL,          -- offsets into entries.entry_text
  char_end    INTEGER NOT NULL,
  resolved_id INTEGER,                   -- persons.id / locations.id, or NULL
  role        TEXT,                      -- filled by the frame pass, not here
  basis       TEXT    NOT NULL DEFAULT 'text'
);
CREATE INDEX IF NOT EXISTS idx_mention_item ON entry_mention(item_id, seq);
CREATE INDEX IF NOT EXISTS idx_mention_entry ON entry_mention(entry_id);
CREATE INDEX IF NOT EXISTS idx_mention_res
  ON entry_mention(kind, resolved_id, entry_id);

CREATE TABLE IF NOT EXISTS act_quarantine (
  item_id  INTEGER PRIMARY KEY REFERENCES entry_items(id) ON DELETE CASCADE,
  entry_id INTEGER NOT NULL,
  reason   TEXT    NOT NULL,             -- oversize|fused|index
  chars    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quarantine_entry ON act_quarantine(entry_id);

-- A person the corpus links to an entry whose name is nowhere to be found in
-- that entry's text. This is not noise to discard: it is either a link that
-- rests on evidence outside the text (an index cross-reference), a Latin
-- surname declension the forename map does not reach, or OCR damage to the
-- name. Stored so the count is queryable and the cases are a work queue, never
-- silently dropped.
CREATE TABLE IF NOT EXISTS unplaced_person_link (
  entry_id  INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
  reason    TEXT    NOT NULL,            -- quarantined|not-in-text
  PRIMARY KEY (entry_id, person_id)
);
CREATE INDEX IF NOT EXISTS idx_unplaced_person ON unplaced_person_link(person_id);
"""


# ---------------------------------------------------------------------------
# Quarantine: what must not be mined, and why.
#
# 286 entries exceed 20,000 characters and between them hold 5.8% of all corpus
# text and 39,190 person links -- 137 people each. They are not long entries.
# They are a printed volume's back-of-book index ingested as one record, or a
# segmentation runaway where an unrecognised heading fused hundreds of real
# entries. Mining either binds names that never stood in the same document.
#
# Nothing is deleted and nothing is hidden: a quarantined act keeps its text,
# its page image and its place on every list. It is excluded from RULES only,
# and the table it lands in is the queue for fixing the segmenter.
# ---------------------------------------------------------------------------

# An act longer than this is not an act. The 99.9th percentile of act length is
# 9,501 characters, so this sits at nearly three times the longest ordinary act
# and the largest thing it excludes is 516,665 characters of fused records.
# Reaching it means the segmenter failed, never that one grant was this long.
OVERSIZE_ACT_CHARS = 25_000

# Below this an act is too short to be a fusion of several, so the two
# expensive tests below are skipped. It is a speed gate, not a judgement: the
# smallest act any test has ever flagged is over 8,000 characters.
_WORTH_TESTING_CHARS = 4_000

# How many act-opening formulae may appear inside one act. Its own opening is
# one; a second is common in resumptive prose ("...and the like grant to..."),
# so the line sits well clear at five. 145 acts reach it, median length 42,529
# characters. The vocabulary is BOUNDARY_RE -- the same openings the segmenter
# cuts on -- so this cannot drift away from what segmentation believes.
MAX_OPENINGS_IN_ACT = 5

# A back-of-book index is a dense list of "headword, page, page." Measured as
# page-references per 100 words: ordinary prose runs under 4, and the index
# pages ingested as entries run 8 to 14.
_PAGEREF_RE = re.compile(r"[a-zA-Z\.'\-]{2,},?\s+\d{1,4}\s*[,.]")
MAX_PAGEREF_DENSITY = 8.0


def unminable(text: str) -> str | None:
    """Why this act cannot be mined, or None if it can.

    Three named reasons rather than one threshold, because the faults are
    different and the fix for each is different: `fused` and `index` are
    segmentation and ingest bugs with addresses, while `oversize` is the
    backstop for whatever those two miss.
    """
    n = len(text or "")
    if n > OVERSIZE_ACT_CHARS:
        return "oversize"
    if n < _WORTH_TESTING_CHARS:
        return None
    if len(BOUNDARY_RE.findall(text)) >= MAX_OPENINGS_IN_ACT:
        return "fused"
    words = max(1, len(text.split()))
    if len(_PAGEREF_RE.findall(text)) / words * 100 > MAX_PAGEREF_DENSITY:
        return "index"
    return None


# ---------------------------------------------------------------------------
# Locating a known surface in the text.
# ---------------------------------------------------------------------------

def locate(text: str, surfaces: list[tuple[str, int]]) -> list[tuple[int, int, str, int]]:
    """Where each surface stands in the text, longest first, without overlap.

    `surfaces` is (string, resolved_id). Longest-first is what keeps "John de
    Grey" from being read as the person "John": once the longer name has taken
    its characters, the shorter one cannot claim them. Ties broken by string so
    the result does not depend on dict ordering.

    Matching is case-insensitive, because a fifth of the corpus writes a name
    in a rubric heading in full capitals ("ADAM DE ASSHEFORD"), and a
    case-sensitive search reads none of them. Offsets are preserved because
    lower-casing does not change string length for this alphabet.

    Returns (start, end, surface, resolved_id) in document order.
    """
    low = text.lower()
    taken: list[tuple[int, int]] = []
    out: list[tuple[int, int, str, int]] = []
    for s, ref in sorted(surfaces, key=lambda x: (-len(x[0]), x[0])):
        if len(s) < 3:
            continue
        needle = s.lower()
        start = 0
        while True:
            i = low.find(needle, start)
            if i < 0:
                break
            j = i + len(s)
            start = j
            # A name must not begin or end mid-word: "Ely" may not match inside
            # "Elyot". The clerks' own punctuation is the boundary.
            if i and (text[i - 1].isalnum() or text[i - 1] == "'"):
                continue
            if j < len(text) and (text[j].isalnum() or text[j] == "'"):
                continue
            if any(i < b and a < j for a, b in taken):
                continue
            taken.append((i, j))
            out.append((i, j, text[i:j], ref))
    out.sort()
    return out


# ---------------------------------------------------------------------------
# Kinds that need no authority: the clerk writes them out in full.
# ---------------------------------------------------------------------------

# "40 marks", "100l.", "10/.", "6/8". Money is the kind most spread across the
# corpus -- its commonest act type is `other` at exactly the base rate -- so it
# can never be found by looking in the right sort of act. Three shapes:
#   * the spelled-out unit, which needs a word boundary after it;
#   * the abbreviations l./s./d. (librae, solidi, denarii), which end in the
#     period itself, so a trailing \b would reject them;
#   * the SLASH notation -- "10/." for ten shillings, "6/8" for six-and-eight,
#     "5,10/." for five pounds ten. Measured at 29,543 for "N/." alone, so a
#     pattern without it misses the commonest written form of a shilling sum.
# `]` and `}` are the scanner's usual misreads of the abbreviation `l.` after a
# figure ("122]." for 122 pounds), safe to admit here because a digit followed
# by a bracket and a period is money and not punctuation anywhere in the rolls.
_SUM_RE = re.compile(
    r"\b\d[\d,]*\s*(?:marks?|marcs?|pounds?|shillings?|pence)\b"
    r"|\b\d[\d,]*\s*[lsd\]}]\."
    r"|\b\d[\d,]*/(?:[.\-]|\d+[lsd]?)", re.I)

# A calendar dates by feast far more often than by day of the month -- but a
# saint's name is a date ONLY inside a temporal frame. "St. Mary" is a church
# 10,010 times and "the feast of St. Mary" is a date; a bare-saint pattern
# reads 38% false, calling every St. Mary's and St. Omer a date. Measured: the
# word before "St. X" is `church` 10,010, `hospital` 5,039, `parish` 2,437 --
# and `feast` 6,665, `morrow` 2,400, `eve` 940. So the frame is the signal.
_FIXED_FEAST = (r"Easter|Christmas|Michaelmas|Midsummer|Whitsun(?:tide)?|Lammas|"
                r"Candlemas|Hock?day|Martinmas|All Saints|Ascension|Trinity|"
                r"Pentecost|Epiphany|Lady Day|Ash Wednesday|Corpus Christi")
# The words that turn a saint into a day. Kept together with the saint so the
# whole date phrase is the span, not the bare name.
_FEAST_FRAME = (r"(?:feast|morrow|eve|vigil|octave|utas|quinzaine|close|day|"
                r"nativity|translation|exaltation|purification|assumption|"
                r"invention|conversion|decollation|beheading|feasts?)"
                r"(?:\s+\w+){0,3}?\s+of\s+St\.?\s+[A-Z][a-z]+")
_DATE_RE = re.compile(
    r"\b(?:" + _FIXED_FEAST + r")\b"
    r"|" + _FEAST_FRAME +
    r"|\bSt\.?\s+[A-Z][a-z]+\s+(?:next|last)\b"     # "St. Hilary next"
    r"|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z.]*",
)


def _unresolved(text: str, rx: re.Pattern, kind: str) -> list[tuple[int, int, str, int, str]]:
    return [(m.start(), m.end(), m.group(0), None, kind) for m in rx.finditer(text)]


# ---------------------------------------------------------------------------
# The two authorities that already exist.
# ---------------------------------------------------------------------------

def _person_surfaces(conn) -> dict[int, list[str]]:
    """Every written form of each person, from the variants already collected.

    Reusing `person_variants` rather than re-deriving names is the whole reason
    this pass is cheap: the hard work of deciding that "Hugh le Despenser" and
    "Hugh de Despenser" are one man was done by `etl.people`, and repeating it
    here would be a second opinion nobody asked for.
    """
    out: dict[int, list[str]] = defaultdict(list)
    for r in conn.execute("SELECT person_id, variant_name FROM person_variants"
                          " WHERE variant_name IS NOT NULL"):
        out[r["person_id"]].append(r["variant_name"])
    for r in conn.execute("SELECT id, canonical_name FROM persons"
                          " WHERE canonical_name IS NOT NULL"):
        if r["canonical_name"] not in out[r["id"]]:
            out[r["id"]].append(r["canonical_name"])
    # Add the Latin-inflected forms of each name's forename, so a Latin writ's
    # "Johanni de Nevill'" resolves to the same person as "John de Nevill'".
    # The surname is left as written; where it too is declined the mention
    # stays unplaced and is recorded as such rather than guessed at.
    for pid, forms in list(out.items()):
        extra: set[str] = set()
        for s in forms:
            head, _, rest = s.partition(" ")
            if rest and head in _ENGLISH_TO_LATIN:
                for lat in _ENGLISH_TO_LATIN[head]:
                    extra.add(f"{lat} {rest}")
        out[pid].extend(extra)
    return out


def _place_surfaces(conn) -> dict[int, list[str]]:
    out: dict[int, list[str]] = defaultdict(list)
    for r in conn.execute("SELECT location_id, variant_name FROM location_variants"
                          " WHERE variant_name IS NOT NULL"):
        out[r["location_id"]].append(r["variant_name"])
    for r in conn.execute("SELECT id, canonical_name AS name FROM locations WHERE canonical_name IS NOT NULL"):
        if r["name"] not in out[r["id"]]:
            out[r["id"]].append(r["name"])
    return out


def _links(conn, table: str, col: str) -> dict[int, list[int]]:
    out: dict[int, list[int]] = defaultdict(list)
    for r in conn.execute(f"SELECT entry_id, {col} FROM {table}"):
        out[r["entry_id"]].append(r[col])
    return out


# ---------------------------------------------------------------------------
# The build.
# ---------------------------------------------------------------------------

def build(conn) -> dict:
    """One pass. Quarantine first, then locate, then assign each hit to its act."""
    conn.executescript(SCHEMA)
    conn.execute("DELETE FROM entry_mention")
    conn.execute("DELETE FROM act_quarantine")

    acts: dict[int, list[tuple]] = defaultdict(list)
    quarantined: set[int] = set()
    has_dead_act: set[int] = set()      # entries with at least one quarantined act
    quar_rows: list[tuple] = []
    for r in conn.execute("SELECT id, entry_id, char_start, char_end, item_text"
                          " FROM entry_items ORDER BY entry_id, item_order"):
        why = unminable(r["item_text"] or "")
        if why:
            quarantined.add(r["id"])
            has_dead_act.add(r["entry_id"])
            quar_rows.append((r["id"], r["entry_id"], why, len(r["item_text"] or "")))
            continue
        acts[r["entry_id"]].append((r["char_start"], r["char_end"], r["id"]))
    conn.execute("DELETE FROM unplaced_person_link")
    conn.executemany("INSERT INTO act_quarantine (item_id, entry_id, reason, chars)"
                     " VALUES (?,?,?,?)", quar_rows)

    people, places = _person_surfaces(conn), _place_surfaces(conn)
    by_person = _links(conn, "entry_persons", "person_id")
    by_place = _links(conn, "entry_places", "location_id")

    rows: list[tuple] = []
    unplaced: list[tuple] = []     # links whose name is nowhere in their own text
    for e in conn.execute("SELECT id, entry_text FROM entries"):
        spans = acts.get(e["id"])
        linked = by_person.get(e["id"], ())
        if not spans:
            # Every act in this entry is quarantined, so nothing can be placed.
            unplaced += [(e["id"], pid, "quarantined") for pid in set(linked)]
            continue
        text = e["entry_text"] or ""
        surfaces = [(s, pid) for pid in linked for s in people.get(pid, ())]
        found = [(a, b, s, ref, "person") for a, b, s, ref in locate(text, surfaces)]

        psurf = [(s, lid) for lid in by_place.get(e["id"], ())
                 for s in places.get(lid, ())]
        found += [(a, b, s, ref, "place") for a, b, s, ref in locate(text, psurf)
                  if not any(a < y and x < b for x, y, _, _, _ in found)]
        found += _unresolved(text, _SUM_RE, "sum")
        found += _unresolved(text, _DATE_RE, "date")
        found.sort(key=lambda t: (t[0], t[1]))

        # Assign each hit to its act. A hit that lands in a quarantined act has
        # no live span and is dropped -- so "placed" must mean "placed in a live
        # act", counted here, NOT "matched somewhere in the entry text". Getting
        # this wrong once leaked 1,019 people of a 58k fused act into limbo:
        # found by locate in the dead half, and thereby neither placed nor
        # recorded as unplaced.
        seq: dict[int, int] = defaultdict(int)
        placed_here: set[int] = set()
        for a, b, s, ref, kind in found:
            item = next((i for lo, hi, i in spans if lo <= a < hi), None)
            if item is None:
                continue
            seq[item] += 1
            rows.append((e["id"], item, seq[item], kind, s[:120], a, b, ref))
            if kind == "person":
                placed_here.add(ref)

        # A link with no mention in any LIVE act is unplaced. If the entry has a
        # quarantined act the name is most likely in it -- charge the quarantine,
        # so 'not-in-text' stays a true count of names the layer could not read.
        reason = "quarantined" if e["id"] in has_dead_act else "not-in-text"
        unplaced += [(e["id"], pid, reason)
                     for pid in set(linked) - placed_here]
        if len(rows) > 200_000:
            _flush(conn, rows)
            rows = []
    _flush(conn, rows)
    conn.executemany("INSERT OR IGNORE INTO unplaced_person_link"
                     " (entry_id, person_id, reason) VALUES (?,?,?)", unplaced)
    conn.commit()

    n, kinds = conn.execute("SELECT count(*), count(DISTINCT kind) FROM entry_mention").fetchone()
    placed_links = conn.execute(
        "SELECT count(*) FROM (SELECT DISTINCT entry_id, resolved_id"
        "  FROM entry_mention WHERE kind='person' AND resolved_id IS NOT NULL)"
    ).fetchone()[0]
    total_links = conn.execute("SELECT count(*) FROM entry_persons").fetchone()[0]

    # Every linked person is placed in a live act or recorded as unplaced,
    # never neither. This equality is the guard on that: when it last failed,
    # 1,019 people fell into the gap between "found in a dead act" and "recorded
    # as missing" and no count moved. A leak that changes no visible number is
    # exactly the kind this project has been bitten by, so it fails the build.
    if placed_links + len(unplaced) != total_links:
        raise AssertionError(
            f"person links unaccounted: placed {placed_links:,} + unplaced "
            f"{len(unplaced):,} != {total_links:,} linked "
            f"({total_links - placed_links - len(unplaced):+,})")

    return {"mentions": n, "kinds": kinds, "quarantined": len(quarantined),
            "placed_links": placed_links, "total_links": total_links,
            "unplaced_links": len(unplaced),
            "by_reason": dict(conn.execute(
                "SELECT reason, count(*) FROM unplaced_person_link GROUP BY 1").fetchall()),
            "by_kind": dict(conn.execute(
                "SELECT kind, count(*) FROM entry_mention GROUP BY 1").fetchall())}


def _flush(conn, rows: list[tuple]) -> None:
    conn.executemany(
        "INSERT INTO entry_mention (entry_id, item_id, seq, kind, surface,"
        " char_start, char_end, resolved_id) VALUES (?,?,?,?,?,?,?,?)", rows)


# ---------------------------------------------------------------------------
# Binding: which mention a captured phrase is about.
#
# Kept here beside the mentions it reads. Three modules wrote this
# independently on 23 August and all three needed the same two things.
# ---------------------------------------------------------------------------

def by_entry(conn) -> dict[int, dict[str, int]]:
    """entry id -> {folded name: person id}, for every person the entry names.

    Nothing may be attached to a person an entry does not already name. This
    map is the whole of that guarantee, so extractors take it rather than
    querying `entry_persons` themselves.
    """
    out: dict[int, dict[str, int]] = defaultdict(dict)
    for r in conn.execute(
            "SELECT ep.entry_id, ep.person_id, p.canonical_name"
            "  FROM entry_persons ep JOIN persons p ON p.id = ep.person_id"
            " WHERE p.canonical_name IS NOT NULL"):
        folded = fold_name(r["canonical_name"])
        if folded:
            out[r["entry_id"]].setdefault(folded, r["person_id"])
    return out


def whose(captured: str, in_entry: dict[str, int]) -> int | None:
    """The person a captured phrase names, or None.

    A sentence opens with a capital, so a scanner reading the words before an
    appellation returns "Presentation of Adam de Brome" where the name is "Adam
    de Brome". Leading words are dropped one at a time until one folds onto
    somebody the entry actually names.

    Precision is unaffected by the widening: every candidate must still match a
    person in THIS entry, so a misreading matches nobody and is discarded
    rather than attached to whoever else is present.
    """
    words = (captured or "").split()
    for i in range(len(words)):
        person = in_entry.get(fold_name(" ".join(words[i:])))
        if person is not None:
            return person
    return None


def run(db_path: str) -> dict:
    conn = connect(db_path)
    try:
        return build(conn)
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    kinds = ", ".join(f"{v:,} {k}" for k, v in sorted(
        n["by_kind"].items(), key=lambda kv: -kv[1]))
    pct = 100 * n["placed_links"] / n["total_links"]
    print(f"{n['mentions']:,} mentions ({kinds})")
    print(f"person links placed: {n['placed_links']:,} of {n['total_links']:,} "
          f"({pct:.1f}%)")
    reasons = ", ".join(f"{v:,} {k}" for k, v in n["by_reason"].items())
    print(f"{n['quarantined']:,} acts quarantined; "
          f"{n['unplaced_links']:,} links unplaced ({reasons})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
