"""Ask the editors where a place is, instead of guessing from its spelling.

Three passes had each decided, on the strength of a spelling alone, that one
place was another. Southwark became a variant of Southwick in Wiltshire;
Stanwell became Barnwell; Tadcaster became Doncaster; four places in France
(La Reole, La Sauve Majeure, La Ferte Alais) were all pinned on
Ashby-de-la-Zouch, because the matcher recognised "la"; the New Temple in
London and the Temple in Paris were both put in Midlothian, because there is a
village in Scotland called Temple.

None of these needed a better string comparison. They needed an authority, and
the corpus already carries one it was not asking: the calendars' own printed
indexes. When the editors set "Southwark, co. Surrey" as a headword, they said
Southwark is a place and said where. That is a statement about the world made
by the people who read the rolls, and it settles what no amount of edit
distance can:

  * "Southwark" and "Southwick" are two letters apart AND two counties apart.
  * "Merton'" and "Merton" are one apostrophe apart and are the same word.

So every verdict below turns on a pair of questions the index can answer and a
spelling cannot: does the editors' index name this spelling as a place, and
does it put it where the other spelling is?

The verdicts are proposals. Each row carries the evidence that produced it
(both index counts, both county lists, the distance, what the file itself
says) beside the verdict, so a curator can overrule any of them and a rerun
will not overwrite the answer. Nothing is deleted anywhere: a refused identity
means two rows stand where one stood, which is what the sources say.

    python3 -m etl.placeaudit --db data/rolls.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import math
import os
import sqlite3
import sys

from etl.db import connect as db_connect
from etl.io import log, upsert_decision_csv
from etl.textnorm import fold_name, misreading_of

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "data", "aalt")
IDENTITY_CSV = os.path.join(OUT_DIR, "place_identity_decisions.csv")
CONFLICT_CSV = os.path.join(OUT_DIR, "place_fold_conflicts.csv")
GEOCODE_CSV = os.path.join(OUT_DIR, "place_geocode_disputes.csv")

# How many times the editors must have set a spelling as a place headword
# before the index is treated as having named it. Below this the "headword" is
# as likely to be a scanning artefact of the index page as a place: the index
# harvest holds 58,531 distinct place folds and 33,535 of them occur exactly
# once, so a floor is not optional. Three is where the evidence stops being a
# single reading of a single line.
MIN_INDEX_SUPPORT = 3

# The same asymmetry placelink already uses for corpus frequency
# (MISREADING_RARITY), applied to the editors' index: a scanner's misreading
# is far rarer in print than the word it misreads, because the index was set
# from the same type and then proofread. A spelling the editors use nearly as
# often as the other one is not a misreading of it; it is their other name for
# somewhere else. Reusing the project's own factor rather than inventing a
# second one keeps a single idea of "far rarer" across the pipeline.
try:                                  # pragma: no cover - import shape only
    from etl.placelink import MISREADING_RARITY
except Exception:                     # pragma: no cover
    MISREADING_RARITY = 5

# Two dots this close are the same place drawn twice, not two places. The
# figure is merge_from_index's own tolerance for "these are one place", so the
# two passes cannot disagree about what near means.
SAME_PLACE_KM = 15.0

# A spelling that no place is CALLED but that this many separate places list
# as a variant of themselves. Two places may honestly share a spelling (there
# are Newtons everywhere); three or more, for a name nothing bears, is the
# printed index's headword inversion harvested as though it were a name.
MANY_CLAIMANTS = 3


# ---------------------------------------------------------------------------
# The authority: what the editors printed
# ---------------------------------------------------------------------------
class IndexAuthority:
    """What the calendars' printed indexes say about place names.

    Keyed by fold, because the index and the corpus disagree about
    apostrophes and spacing and never about which place is meant. Counties are
    kept as the editors abbreviated them AND normalised, since 'Salop',
    'Hants' and 'Southampton' are one county said three ways and a comparison
    that does not know it will call every volume a contradiction.
    """

    def __init__(self, counts: dict, sees: dict | None = None):
        self._counts = counts          # fold -> Counter(normalised county)
        self._sees = sees or {}        # fold -> folds the editors point it at

    def cross_referenced(self, a: str, b: str) -> bool:
        """Did the editors write "Waleden, co. Essex. See Walden."?

        Recorded as EVIDENCE and never as a verdict. The harvested see-column
        is OCR of a running index and carries real noise ("Loes. See Wykke-",
        "Llantrissant. See Aston"), so a pair being cross-referenced is a
        reason for a curator to look, not a licence to merge. The gated pass
        that does act on these is geofill.merge_from_index, which weighs the
        phonetic skeleton, the counties, the distance and the fan-out of the
        reference before folding anything."""
        fa, fb = fold_name(a), fold_name(b)
        return fb in self._sees.get(fa, ()) or fa in self._sees.get(fb, ())

    def support(self, name: str) -> int:
        """How many times the editors set this spelling as a place headword."""
        return sum(self._counts.get(fold_name(name), {}).values())

    def names_a_place(self, name: str) -> bool:
        """Did the editors name this spelling as a place in its own right?"""
        return self.support(name) >= MIN_INDEX_SUPPORT

    def counties(self, name: str) -> set:
        """Every county the editors put this spelling in (they may be several:
        there are Suttons in a dozen shires, and that is a fact about the name,
        not a contradiction)."""
        return {c for c, n in self._counts.get(fold_name(name), {}).items() if c}

    def counties_set(self, name: str) -> set:
        """The counties the editors set this name in as a place in its own
        right, MIN_INDEX_SUPPORT headwords or more in each. The harvested
        index is OCR too, so a county set once is mostly noise: Windsor
        reads 22 Berkshires and one `wirksworth`."""
        return {c for c, n in self._counts.get(fold_name(name), {}).items()
                if c and n >= MIN_INDEX_SUPPORT}

    def __len__(self) -> int:
        return len(self._counts)


def county_key(label: str | None) -> str:
    """One comparable token for a county however the volume abbreviated it.

    The editors print 'co. Hants', 'co. Southampton' and 'co. Hampshire' for
    one county, and the gazetteer says 'Greater London' where the index says
    'Middlesex'. Comparing the raw labels would call every volume a
    contradiction, so this goes through the two functions the project already
    has for the job: etl.counties.resolve expands a printed token to its
    shire, and geofill's grouping folds the historic and modern names of one
    place together. A token neither can place returns '' and refutes
    nothing."""
    from etl import counties
    from etl.geofill import _canon_county, normalize_county
    raw = (label or "").strip()
    if not raw:
        return ""
    name, basis = counties.resolve(raw)
    if (name == "Londonderry" and basis.startswith("prefix")
            and "london".startswith(raw.rstrip(". ").lower())):
        # 'London' and 'Lond.' reach Londonderry by prefix (normalize_county
        # too); the editors mean the City, keyed with Middlesex.
        return _canon_county("London")
    if not name or basis == "unresolved":
        name = normalize_county(raw)
    return _canon_county(name or "")


def index_authority(conn: sqlite3.Connection) -> IndexAuthority:
    """Read the editors' place headwords out of the harvested indexes.

    Falls back to an EMPTY authority when the indexes are not in this
    database, and every caller must cope with that: an empty authority
    refuses nothing and admits nothing, which leaves the old behaviour
    exactly as it was. Silence is not evidence."""
    counts: dict = collections.defaultdict(collections.Counter)
    sees: dict = collections.defaultdict(set)
    try:
        rows = conn.execute("SELECT headword, county, see FROM printed_index"
                            " WHERE entry_type = 'place'")
    except sqlite3.OperationalError:
        try:                  # an index harvest from before the see column
            rows = [(h, c, None) for h, c in conn.execute(
                "SELECT headword, county FROM printed_index"
                " WHERE entry_type = 'place'")]
        except sqlite3.OperationalError:
            return IndexAuthority({})
    for head, county, see in rows:
        f = fold_name(head or "")
        if not f:
            continue
        counts[f][county_key(county)] += 1
        t = fold_name(see or "")
        if t and t != f:
            sees[f].add(t)
    return IndexAuthority(dict(counts), dict(sees))


# ---------------------------------------------------------------------------
# A. Is this spelling a misreading of that one, or another place?
# ---------------------------------------------------------------------------
IDENTITY_COLS = ["spelling", "read_as", "verdict", "written", "index_spelling",
                 "index_read_as", "rarity", "counties_spelling",
                 "counties_read_as", "editors_see_ref", "status", "decided_by",
                 "note"]


def identity_verdict(spelling: str, read_as: str, authority: IndexAuthority):
    """Which of five things a proposed identity is, and why.

    Returns (verdict, evidence). The verdicts, in the order they are decided:

      same-word          the two differ only in punctuation, spacing or case.
                         "Merton'" is "Merton". Fold it.
      index-silent       the editors never set this spelling as a place, so
                         they say nothing and the caller's own evidence stands.
      different-place    the editors put the two spellings in counties that do
                         not overlap. Two places. Never fold.
      misreading         the counties overlap AND the editors use this spelling
                         far more rarely than the other. A misread word. Fold.
      contested          the counties overlap and both spellings are well set.
                         The rolls do not say, so nothing is folded and a human
                         is asked. Refusing costs two rows; accepting costs a
                         place.
    """
    fa, fb = fold_name(spelling), fold_name(read_as)
    sa, sb = authority.support(spelling), authority.support(read_as)
    ca, cb = authority.counties(spelling), authority.counties(read_as)
    ev = {"index_spelling": sa, "index_read_as": sb,
          "rarity": round(sb / sa, 2) if sa else "",
          "counties_spelling": " ".join(sorted(ca)),
          "counties_read_as": " ".join(sorted(cb)),
          # not a verdict: see IndexAuthority.cross_referenced
          "editors_see_ref": "yes" if authority.cross_referenced(
              spelling, read_as) else ""}
    if fa == fb:
        return "same-word", ev
    if sa < MIN_INDEX_SUPPORT:
        return "index-silent", ev
    if ca and cb and not (ca & cb):
        return "different-place", ev
    if sb >= sa * MISREADING_RARITY:
        return "misreading", ev
    return "contested", ev


# Verdicts under which one spelling may be replaced by the other. Everything
# else leaves both rows standing, because the reversible mistake is keeping
# two rows for one place and the irreversible one is losing a place.
FOLDABLE = frozenset({"same-word", "index-silent", "misreading"})


# ---------------------------------------------------------------------------
# C. Which of these the corpus settles on its own
# ---------------------------------------------------------------------------
# Everything above proposes, and 40,361 proposals had accumulated across the
# decision files with not one of them disposed of. Some of that queue is real
# doubt. Much of it is not: the site asked a reader whether Gloucestre is
# Gloucester on 2,542 place pages, and the corpus answers that question four
# separate ways at once, all agreeing.
#
# So this asks a narrower question than `identity_verdict`: not "what is this
# pair" but "does the evidence AGREE well enough that asking a person is
# noise". Every clause below is a way for the answer to be no. The measured
# shape of the served corpus, 580,568 entries:
#
#   2,910 location rows
#     735 GROUNDED: a coordinate, a gazetteer match, a curator, an index xref.
#           Something other than a margin says this place exists.
#   1,585 ungrounded AND carrying no county of their own. These are names that
#           reached the table by being written in a margin and nothing else.
#     139   of them carry a scribal abbreviation mark (Glouc', Dovor'), which
#           is a different pass's question and not answered by edit distance:
#           the true expansion is usually further away than the wrong one.
#     145   have exactly ONE grounded anchor within the allowance placelink
#           already uses (1 letter under 8 characters, 2 at or above).
#     104   of those 145 stop being unambiguous when the bar is loosened by a
#           single letter, and that is the guard that matters, because "one
#           candidate" is only evidence if the candidate set is COMPLETE.
#           Somerset had exactly one neighbour at the allowance, Somerton, and
#           315 entries would have moved from a county to a town. Stanwell had
#           exactly one, Barnwell, which is by name one of the three errors
#           this module was written to stop. Both survive the narrow test and
#           both fail the wider one, so the wider one is the test.
#      41   survive. The index seats 11 of them apart or leaves them contested;
#           7 more are not rare enough beside their anchor to be a misreading
#           of it (MISREADING_RARITY, the factor placelink already uses).
#      23   are settled: one anchor, stable under a looser bar, the editors do
#           not object, and far rarer than the place they misspell.
#
# The rule was calibrated against this project's own hand-judged pairs
# (data/aalt/place_decisions.csv, 78 same and 41 distinct) and fires on none of
# the 41 the curator kept apart. Its one near-miss there, Shirborn/Shirborne,
# is refused by the grounding clause: both are real places in the gazetteer.
#
# A See-ref was tried as a fifth axis and REFUSED on measurement, which is
# worth recording so it is not tried again: of the 11 hand-judged pairs the
# harvested see-column cross-references, 4 are pairs the curator kept apart
# (Beverley/Birdsall, Hadleigh/Hatfield, Sheen/Richmond, Sherburn/Sherborne).
# The column is OCR of a running index and `IndexAuthority.cross_referenced`
# says so; the labelled set agrees with the docstring.
ABBREVIATION_MARKS = ("'", "’")
# How much slack the "is the answer stable" probe adds to the allowance.
# One letter, because that is the smallest amount that can change the answer
# at all, and it already unsettles 104 of 145.
STABILITY_SLACK = 1
SETTLED_COLS = ["spelling", "place", "entries", "reason", "index_verdict"]


def settled_folds(conn: sqlite3.Connection, authority: IndexAuthority,
                  vetoed: set | None = None) -> tuple[list, list]:
    """-> (settled, asked). Which spellings the corpus itself resolves.

    `settled` rows may be acted on without a curator; `asked` rows carry the
    reason they still need one, in words, so the queue says what it is for.

    `vetoed` is the set of folded pairs a curator has kept APART
    (`etl.geofill.load_place_decisions` returns it). Those are never settled
    here however the measures fall: a human refusal outranks a measurement.
    """
    from etl.locations import place_fold
    from etl.placelink import MISREADING_RARITY

    vetoed = vetoed or set()
    # Built as plain dicts rather than read off the cursor, so this does not
    # depend on the caller having set a row_factory: the pipeline connects
    # through etl.db and the tests connect with sqlite3 directly.
    cols = ("name", "county", "latitude", "geocoding_source", "n")
    rows = [dict(zip(cols, r)) for r in conn.execute(
        "SELECT canonical_name, county, latitude, geocoding_source,"
        " entry_count FROM locations")]
    anchors = [r for r in rows if _grounded(r)]
    loose = [r for r in rows if not _grounded(r) and not r["county"]]

    def candidates(name: str, slack: int = 0) -> list:
        fx = fold_name(name)
        allowed = (1 if len(fx) < 8 else 2) + slack
        out = [a for a in anchors
               if fold_name(a["name"]) != fx
               and (place_fold(name) == place_fold(a["name"])
                    or misreading_of(fx, fold_name(a["name"]), allowed))]
        return [a for a in out
                if frozenset((fx, fold_name(a["name"]))) not in vetoed]

    settled, asked = [], []

    def ask(row, why):
        asked.append({"spelling": row["name"], "place": "",
                      "entries": row["n"] or 0, "reason": why,
                      "index_verdict": ""})

    for r in loose:
        name = r["name"]
        if name.rstrip(".,)]}").endswith(ABBREVIATION_MARKS):
            ask(r, "a scribal abbreviation; expanding it is another pass")
            continue
        near = candidates(name)
        if not near:
            continue                      # nothing to be a spelling of
        if len(near) > 1:
            ask(r, f"{len(near)} places fit it equally well")
            continue
        if len(candidates(name, STABILITY_SLACK)) > 1:
            ask(r, "one letter of slack and a second place fits")
            continue
        anchor = near[0]
        verdict, _ = identity_verdict(name, anchor["name"], authority)
        if verdict not in FOLDABLE:
            ask(r, f"the editors' index: {verdict}")
            continue
        if (r["n"] or 0) * MISREADING_RARITY > (anchor["n"] or 0):
            ask(r, f"written too often beside {anchor['name']} to be a slip")
            continue
        mine, theirs = r["n"] or 0, anchor["n"] or 0
        settled.append({
            "spelling": name, "place": anchor["name"],
            "entries": mine, "index_verdict": verdict,
            # The reason a curator reads when deciding whether to overrule.
            # Terse, and every number in it is a real count from this corpus.
            "reason": f"{mine:,} {'time' if mine == 1 else 'times'} against"
                      f" {theirs:,} for {anchor['name']}; the only place it"
                      f" fits, and still the only one at a looser bar;"
                      f" the index does not seat them apart ({verdict})"})
    settled.sort(key=lambda d: -d["entries"])
    asked.sort(key=lambda d: -d["entries"])
    return settled, asked


DECISIONS_CSV = os.path.join(OUT_DIR, "place_decisions.csv")
DECISION_COLS = ["name_a", "name_b", "verdict", "status", "decided_by", "note"]


def curator_vetoes(path: str = DECISIONS_CSV) -> set:
    """The pairs the decisions file keeps APART, at any status.

    Read through `etl.geofill.load_place_decisions` rather than re-parsed, so
    the two passes cannot come to hold different ideas of what a veto is."""
    try:
        from etl.geofill import load_place_decisions
    except Exception:                     # pragma: no cover - import shape
        return set()
    return load_place_decisions(path)[1]


def record_settled(settled: list, path: str = DECISIONS_CSV) -> tuple[int, int]:
    """Write the settled folds into the decisions file; -> (added, promoted).

    Two ways in, because the file already holds proposals for some of these:

      * a pair nobody has written down is appended as `acted`, carrying the
        measurement that settled it;
      * a pair already sitting at `proposed` is PROMOTED, and only then. That
        is the whole safeguard. A proposal is one pass's opinion; promoting it
        means a second and independent measurement of the corpus reached the
        same verdict, which is a different and better thing than a machine
        agreeing with itself. Anything a curator has confirmed or rejected is
        untouched, by `etl.io.act_on_proposals`.
    """
    from etl.io import ACTED, act_on_proposals
    rows = [{"name_a": d["spelling"], "name_b": d["place"], "verdict": "same",
             "status": ACTED, "decided_by": "etl.placeaudit",
             "note": d["reason"]} for d in settled]
    added = upsert_decision_csv(path, DECISION_COLS, rows,
                                ("name_a", "name_b"))
    promoted = act_on_proposals(
        path, ("name_a", "name_b"),
        {(d["spelling"].lower(), d["place"].lower()): d["reason"]
         for d in settled},
        status=ACTED, by="etl.placeaudit")
    return added, promoted


def identity_rows(proposals, authority: IndexAuthority, written=None) -> list:
    """Judge every proposed identity. `proposals` is an iterable of
    (spelling, read_as) pairs; `written` maps a spelling to how many entries
    write it, for a curator who wants to know what a verdict costs."""
    written = written or {}
    out = []
    for spelling, read_as in proposals:
        verdict, ev = identity_verdict(spelling, read_as, authority)
        if verdict in ("same-word", "index-silent"):
            continue                 # the index has nothing to add to these
        out.append({"spelling": spelling, "read_as": read_as,
                    "verdict": verdict,
                    "written": written.get(spelling.lower(), ""),
                    "status": "proposed", "decided_by": "etl.placeaudit",
                    "note": "", **ev})
    out.sort(key=lambda r: (r["verdict"], -(r["written"] or 0)))
    return out


# ---------------------------------------------------------------------------
# B. One fold, several places
# ---------------------------------------------------------------------------
CONFLICT_COLS = ["fold", "claimants", "verdict", "grounded", "named_by_index",
                 "counties", "max_km", "entry_counts", "status", "decided_by",
                 "note"]


def km_between(a, b) -> float:
    """Crow-flying kilometres, the same measure geofill draws on the map."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def _grounded(row) -> bool:
    """Does anything but a margin support this row being a place at all?"""
    src = (row["geocoding_source"] or "").lower()
    return (row["latitude"] is not None
            or src.startswith(("os_gazetteer", "manual", "index_xref",
                               "wikidata:")))


def fold_conflicts(conn: sqlite3.Connection, authority: IndexAuthority) -> list:
    """Every name fold claimed by more than one location row, classified.

    `etl.locations.location_index` drops these folds rather than guess between
    two Newtons, which is right and leaves the reader with nothing: the most
    named religious house in the rolls could not be placed because eight
    scanner copies of Westminster and one real West Minster in Kent all fold
    to the same nine letters. Dropping the fold treats those two situations
    identically, and they are not the same at all, so this says which is which:

      two-places       the claimants are different names (Merton and
                       Merrington both answer to the variant "Meriton"), or
                       they are grounded in different counties or more than
                       SAME_PLACE_KM apart. Westminster and West Minster in
                       Kent fold to the same nine letters and are 61 km and
                       two counties apart.
      scanner-copies   the claimants are one name written several ways and
                       nothing grounded contradicts that. Westminster,
                       "W Estminster", "Wes Tminster", "Westminster.)".
      half-a-headword  one word, claimed by three or more rows. The printed
                       indexes invert a qualifier onto the end of a headword
                       ("Stratford, Bishops" for Bishop's Stratford), and
                       harvesting the inversion files "Bishops" as a spelling
                       of Stratford AND Hatfield AND Auckland AND Lynn AND
                       five more. No vocabulary is needed to see it: a single
                       word that three separate places all answer to is not
                       identifying any of them.
      unsupported      no claimant is grounded. Nothing to choose between.
    """
    conn.row_factory = sqlite3.Row
    rows = {r["id"]: r for r in conn.execute(
        "SELECT id, canonical_name, county, latitude, longitude,"
        " geocoding_source, entry_count FROM locations")}
    owners: dict = collections.defaultdict(set)
    is_a_name: set = set()             # folds some place is actually CALLED
    for lid, r in rows.items():
        f = fold_name(r["canonical_name"])
        if f:
            owners[f].add(lid)
            is_a_name.add(f)
    try:
        for lid, v in conn.execute(
                "SELECT location_id, variant_name FROM location_variants"):
            f = fold_name(v)
            if f and lid in rows:
                owners[f].add(lid)
    except sqlite3.OperationalError:
        pass

    out = []
    for f, ids in owners.items():
        if len(ids) < 2:
            continue
        claim = [rows[i] for i in sorted(ids)]
        grounded = [r for r in claim if _grounded(r)]
        pts = [(r["latitude"], r["longitude"]) for r in grounded
               if r["latitude"] is not None]
        far = max((km_between(a, b) for i, a in enumerate(pts)
                   for b in pts[i + 1:]), default=0.0)
        counties = {county_key(r["county"]) for r in grounded} - {""}
        # Are these one name written several ways, or several names that
        # happen to fold together? Folding strips spacing and punctuation, so
        # it cannot answer for "West Minster"; what is grounded can.
        one_name = len(_clusters(sorted({r["canonical_name"] for r in claim}))) == 1
        contradicted = len(counties) > 1 or far > SAME_PLACE_KM
        if f not in is_a_name and len(ids) >= MANY_CLAIMANTS:
            verdict = "half-a-headword"
        elif not one_name or contradicted:
            verdict = "two-places"
        elif not grounded:
            verdict = "unsupported"
        else:
            verdict = "scanner-copies"
        out.append({
            "fold": f,
            "claimants": " | ".join(r["canonical_name"] for r in claim),
            "verdict": verdict,
            "grounded": " | ".join(r["canonical_name"] for r in grounded),
            "named_by_index": sum(
                1 for r in claim if authority.names_a_place(r["canonical_name"])),
            "counties": " ".join(sorted(counties)),
            "max_km": round(far, 1),
            "entry_counts": " ".join(str(r["entry_count"] or 0) for r in claim),
            "status": "proposed", "decided_by": "etl.placeaudit", "note": ""})
    out.sort(key=lambda r: (r["verdict"], r["fold"]))
    return out


# ---------------------------------------------------------------------------
# C. A dot its own evidence refutes
# ---------------------------------------------------------------------------
GEOCODE_COLS = ["medieval_name", "matched_name", "verdict", "shares_dot_with",
                "dropped_words", "county", "country", "status", "decided_by",
                "note"]


def _words(s: str) -> list:
    return [w for w in "".join(
        ch if ch.isalnum() or ch.isspace() else " " for ch in (s or "").lower()
    ).split() if w]


def _outside_parens(s: str) -> str:
    """The name, without the spelling the editors glossed in brackets.

    This file writes an alternative reading in parentheses or square brackets
    ("Oakham (Ocham)", "Harrow (Herewes)", "Sawley [Sallawe]"): the same place,
    said twice. Anything that treats the gloss as part of the name concludes
    that half the file matched only part of itself.

    Only a CLOSED bracket is a gloss. An unclosed one is a scanning artefact
    that runs to the end of the line ("[Westminster", "La Sauve [Majeure"), and
    deleting from it deletes the name. Nor is a name wholly in brackets a
    gloss: "[Clarendon]" is the editors supplying a dateline they had to
    infer, and it is the only name that row has."""
    import re
    plain = re.sub(r"[\(\[\)\]]", " ", s or "")
    cut = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", s or "")
    cut = re.sub(r"[\(\[\)\]]", " ", cut)
    return cut if any(ch.isalnum() for ch in cut) else plain


def _same_thing(a: str, b: str) -> bool:
    """Are these two written names one name?

    Either they are spellings of each other, or one says in more words what
    the other says in fewer: "Windsor Park" is in Windsor, "Bangor in Snaudon"
    is Bangor, and "Bury St" is half of "Bury St Edmunds" broken over a line.
    Both readings survive; this only asks whether one DOT can serve them."""
    fa, fb = fold_name(a), fold_name(b)
    if fa and fb and misreading_of(fa, fb, 2):
        return True
    wa, wb = set(_words(a)), set(_words(b))
    return bool(wa) and bool(wb) and (wa <= wb or wb <= wa)


def _clusters(names: list) -> list:
    """Group written names into the distinct places they name.

    Plain transitive closure over `_same_thing`: nine spellings of Westminster
    collapse to one, and "The Temple, Paris" and "New Temple, London" do not
    collapse into each other however many Temples they share."""
    parent = {n: n for n in names}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if _same_thing(a, b):
                parent[find(a)] = find(b)
    groups: dict = collections.defaultdict(list)
    for n in names:
        groups[find(n)].append(n)
    return list(groups.values())


def geocode_disputes(gazetteer_csv: str) -> list:
    """Gazetteer rows the gazetteer itself refutes.

    Nothing outside the file is needed for either test, which is what makes
    them safe to apply anywhere the file is read:

      one-dot-many-names  several medieval names that are NOT spellings of one
                          another were given the same matched place and the
                          same coordinate. One dot cannot be four places. This
                          is how twelve dateline fragments ("In camp without
                          Bergerac", "Rhuddlan in Camp") became a field in
                          Gloucestershire, how two regnal years ("37 Henry
                          III") became a village in Durham, and how La Reole,
                          La Sauve Majeure and La Ferte Alais became
                          Ashby-de-la-Zouch.
      dropped-the-place   the match kept part of the name and threw away the
                          rest, and what it threw away is what said where the
                          place was: "New Temple, LONDON" matched "Temple" and
                          landed in Midlothian; "Beaumont sur Oise" landed in
                          Cumberland; "Stratford atte Bow" landed in Cumbria.

    The file's own `confidence` column calls all 504 of these matches "exact",
    which is true of the string it matched and not of the name it was given.
    """
    rows = [r for r in csv.DictReader(
        open(gazetteer_csv, encoding="utf-8-sig", newline=""))]
    by_dot: dict = collections.defaultdict(list)
    for r in rows:
        if r.get("matched_name") and r.get("latitude") and r.get("longitude"):
            by_dot[(r["matched_name"], r["latitude"], r["longitude"])].append(r)

    out = []
    for (matched, _lat, _lon), group in by_dot.items():
        bare = {r["medieval_name"]: _outside_parens(r["medieval_name"])
                for r in group}
        # Does this dot serve one place or several? Cluster what the file
        # wrote, ignoring the glosses.
        many = len(_clusters(sorted(set(bare.values())))) > 1
        target = _words(matched)
        for r in group:
            med = r["medieval_name"]
            # A word the scanner misread is still that word: "Wesminster" and
            # "Glouceter" are not missing from "Westminster" and "Gloucester".
            # ONE letter, not two: two letters is how "Bazas" becomes "Abbas"
            # and "Bordeaux" becomes "Bordean", which is the very mistake this
            # pass exists to catch.
            dropped = [w for w in _words(bare[med])
                       if not any(w == t or misreading_of(w, t, 1)
                                  for t in target)]
            # Inside a contradictory dot, the names that may keep it are the
            # ones that say no MORE than the dot's own name does. "Gloucester"
            # and "Glouceter" are what the dot is called; "Lanthony by
            # Gloucester" is a priory that is merely near it, "New Temple,
            # London" says London where the dot says Midlothian, and "In camp
            # at Loupiac" says the king was camped in the Gironde. Every one
            # of those adds a word the dot cannot answer for.
            speaks_for_itself = (
                not dropped
                or misreading_of(fold_name(bare[med]), fold_name(matched), 2))
            kept = [w for w in _words(bare[med]) if w not in dropped]
            if many and not speaks_for_itself:
                verdict = "one-dot-many-names"
            elif many or not dropped:
                continue
            elif kept or misreading_of(fold_name(bare[med]),
                                       fold_name(matched), 2):
                # part of the name survived: the match kept the place and
                # dropped what qualified it ("Beaumont sur Oise" -> Beaumont),
                # or simply modernised the spelling ("Conisborough" ->
                # Conisbrough). Which of those it is needs an eye.
                verdict = "dropped-the-qualifier"
            else:
                # nothing of the name survived. The matcher found a village
                # that merely looks like the word: Amiens is not Maidens,
                # Bordeaux is not Lower Bordean, Boulogne is not Boulge, and
                # "37 Henry III" is a regnal year, not Hutton Henry.
                verdict = "matched-a-different-word"
            out.append({
                "medieval_name": med, "matched_name": matched,
                "verdict": verdict,
                "shares_dot_with": " | ".join(
                    x["medieval_name"] for x in group
                    if x["medieval_name"] != med),
                "dropped_words": " ".join(dropped),
                "county": r.get("county_unitary") or "",
                "country": r.get("country") or "",
                "status": "proposed", "decided_by": "etl.placeaudit",
                "note": ""})
    out.sort(key=lambda r: (r["verdict"], r["medieval_name"]))
    return out


# Only this verdict withholds a coordinate on its own. One dot cannot be two
# places, so the contradiction needs no outside authority and no judgement:
# whichever name the dot belongs to, it does not belong to the others, and we
# do not know which. `dropped-the-place` is reported and NOT acted on, because
# telling "Newstead-in-Sherwood is Newstead" from "New Temple, London is a
# village in Midlothian" needs to know where London is, and this file does not
# always say.
AUTO_REFUSED = frozenset({"one-dot-many-names"})

# The verdict that argues with a dot without being able to withdraw it. Until
# a pin could say how sure it was there was nothing to do with this but print
# it; now it sets the pin's certainty to `uncertain`, which hides it behind
# the map's own control and leaves the place its page. This is where Bazas
# (matched Abbas Combe in Somerset) and Meilhan (Eilean Iarmain, in the
# Hebrides) are caught.
#
# `dropped-the-qualifier` is deliberately NOT here, though it was tried: the
# verdict covers both "Berwick-on-Tweed dropped ON" and "Amiens dropped
# AMIENS", and downgrading the first would have called the Berwick pin
# uncertain. What separates them is how much of the name the match accounts
# for, and locations.geocode_certainty measures exactly that, so this list
# holds only the verdict that measurement cannot reach.
DISPUTED = frozenset({"matched-a-different-word"})


def refuted_gazetteer_keys(gazetteer_csv: str, path: str = GEOCODE_CSV) -> set:
    """The medieval names whose dot is refuted and not reprieved by a curator.

    Returned as gazetteer match keys so `Gazetteer` can decline them without
    knowing anything about this module's file format. A row a human marked
    `confirmed` is reprieved: the dot is right and the audit was wrong. A row
    marked `rejected` is refused whatever its verdict, so a curator can retire
    a dot this pass did not catch."""
    from etl.locations import location_match_key
    decided = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                decided[(r.get("medieval_name") or "").strip()] = \
                    (r.get("status") or "").strip().lower()
    out = {location_match_key(k) for k, v in decided.items()
           if v == "rejected" and k}
    for r in geocode_disputes(gazetteer_csv):
        if r["verdict"] not in AUTO_REFUSED:
            continue
        if decided.get(r["medieval_name"]) == "confirmed":
            continue                  # a curator says the dot is right
        out.add(location_match_key(r["medieval_name"]))
    return out


def disputed_gazetteer_keys(gazetteer_csv: str, path: str = GEOCODE_CSV) -> set:
    """The medieval names whose dot this audit argues with but keeps.

    Same curator contract as `refuted_gazetteer_keys` and the same return
    type, so `Gazetteer` reads both the same way: `confirmed` reprieves a dot
    the audit doubted, `rejected` doubts one it did not."""
    from etl.locations import location_match_key
    decided = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                decided[(r.get("medieval_name") or "").strip()] = \
                    (r.get("status") or "").strip().lower()
    out = {location_match_key(k) for k, v in decided.items()
           if v == "rejected" and k}
    for r in geocode_disputes(gazetteer_csv):
        if r["verdict"] not in DISPUTED:
            continue
        if decided.get(r["medieval_name"]) == "confirmed":
            continue                  # a curator says the dot is right
        out.add(location_match_key(r["medieval_name"]))
    return out


# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.placeaudit", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--gazetteer", default=None,
                    help="place_name_mapping_os.csv (found beside the db "
                         "when not given)")
    ap.add_argument("--identities", action="store_true",
                    help="also judge the identities the resolution pass would"
                         " make (re-runs etl.placelink in report mode)")
    ap.add_argument("--settle", action="store_true",
                    help="write the folds the corpus settles on its own into"
                         " place_decisions.csv as acted, with their reasons")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    authority = index_authority(conn)
    log(f"editors' index: {len(authority):,} place headword folds", args.quiet)

    settled, asked = settled_folds(conn, authority, vetoed=curator_vetoes())
    log(f"folds the corpus settles: {len(settled)}"
        f" ({sum(d['entries'] for d in settled):,} entries);"
        f" {len(asked)} still need a person", args.quiet)
    if args.settle:
        # Its own job, and it stops here: the audit below writes three other
        # decision files, and a run meant to shrink the queue should not grow
        # one as a side effect.
        added, moved = record_settled(settled)
        log(f"  wrote {added} new acted rows, promoted {moved} already"
            f" proposed -> {os.path.basename(DECISIONS_CSV)}", args.quiet)
        conn.close()
        return 0

    if args.identities:
        # Re-run the resolution pass in report mode rather than reproducing
        # its arithmetic here: the identities judged must be exactly the ones
        # it would act on, or the file describes a pass nobody runs.
        from etl.placelink import gazetteer_for, link_places
        report = link_places(conn, gazetteer_for(args.db), apply=False,
                             quiet=True)
        rows = identity_rows([(a, b) for a, b, _ in report["refused"]],
                             authority)
        n = upsert_decision_csv(IDENTITY_CSV, IDENTITY_COLS, rows,
                                ("spelling", "read_as"))
        tally = collections.Counter(r["verdict"] for r in rows)
        log(f"identities the index refuses: {len(rows)} "
            + ", ".join(f"{k} {v}" for k, v in tally.most_common())
            + f"  (+{n} new -> {os.path.basename(IDENTITY_CSV)})", args.quiet)

    conflicts = fold_conflicts(conn, authority)
    n = upsert_decision_csv(CONFLICT_CSV, CONFLICT_COLS, conflicts, "fold")
    tally = collections.Counter(r["verdict"] for r in conflicts)
    log(f"contested folds: {len(conflicts)} "
        + ", ".join(f"{k} {v}" for k, v in tally.most_common())
        + f"  (+{n} new -> {os.path.basename(CONFLICT_CSV)})", args.quiet)

    gaz = args.gazetteer
    if not gaz:
        from etl.placelink import gazetteer_for
        near = os.path.dirname(os.path.abspath(args.db)) or "."
        for d in (near, os.path.join(near, os.pardir, "REF"),
                  os.path.join(ROOT, "data"), os.path.join(ROOT, "REF")):
            p = os.path.join(d, "place_name_mapping_os.csv")
            if os.path.exists(p):
                gaz = p
                break
    if gaz:
        disputes = geocode_disputes(gaz)
        n = upsert_decision_csv(GEOCODE_CSV, GEOCODE_COLS, disputes,
                                "medieval_name")
        tally = collections.Counter(r["verdict"] for r in disputes)
        log(f"disputed dots: {len(disputes)} "
            + ", ".join(f"{k} {v}" for k, v in tally.most_common())
            + f"  (+{n} new -> {os.path.basename(GEOCODE_CSV)})", args.quiet)
    else:
        log("no gazetteer found; dot audit skipped", args.quiet)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
