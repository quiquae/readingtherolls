"""Resolve a scribe's suspended place-name to the place it abbreviates.

"Glouc'" is not a place. It is Gloucestre with its tail cut and the cut
marked, the standard medieval suspension, and the calendars print it exactly
as the clerk wrote it. `etl.placeaudit.settled_folds` already meets this mark
and steps aside from it by name:

    if name.rstrip(".,)]}").endswith(ABBREVIATION_MARKS):
        ask(r, "a scribal abbreviation; expanding it is another pass")

This is that pass. Measured on the served corpus, 170 location rows end in
the mark, holding 4,846 entries that are filed under a spelling nobody was
ever meant to read as a name:

    511  Windes'      432  Windles'     376  Wind'       all Windsor
    404  Wudestok'    174  Wudest'                       both Woodstock
    191  Noting'                                         Nottingham

`settled_folds` cannot reach these because its instrument is edit distance,
and a suspension is not a misreading: "Windes'" is six letters and "Windsor"
is seven, and nothing about them looks alike letter-for-letter. What they
share is that the first is a PREFIX of the second once the mark is read off,
which is a much tighter claim than similarity -- but not tight enough alone,
because it also prefixes "Windsor Park", so "Wind'" stays open rather than
guessed at.

The evidence, asked in this order because the project's rule is index-first:

1. **The printed General Indexes.** `Bading'` is not a prefix of `Reading` by
   one letter -- the two do not even share a first letter -- and the index
   says it anyway, twice: "Bading. See Reading." across two volumes. That
   beats any string rule outright, which is the point of asking it first. A
   headword that fans out to several unrelated targets is not this kind of
   evidence: "Glouc" cross-references a dozen Gloucestershire villages
   because the index harvest mistook "..., co. Glouc." for a "Glouc. See
   ..." line, and a spelling with that many claimants is answering a
   different question (`etl.placeaudit.MANY_CLAIMANTS`, reused, not
   reinvented, because it is the same shape of noise fold_conflicts already
   names "half-a-headword").
2. **The corpus's own co-occurrence.** A suspended form and its expansion
   written in the same volumes is the chancery's own evidence that they are
   the same dateline habit, not a philologist's guess.
3. **The prefix itself, last, and never alone.** It proposes a candidate; it
   does not choose between two. "Cestr'" prefixes attested spellings of
   Chester, Chesterfield, Cheshunt AND Chichester, and nothing here sorts
   them -- so it stays uncertain, listing all four, rather than guessing the
   nearest or the busiest.

Three verdicts, the ones this project already uses for how sure a map pin is
(`etl.locations.EXACT/INFERRED/UNCERTAIN`), because a reader who has learned
what an inferred pin is has learned what an inferred place-name reading is:

  EXACT      the mark-stripped stem equals or is uniquely prefixed by an
             attested spelling of one trusted place, and something besides
             the string agrees: the index cross-references it in at least
             `etl.people.MIN_XREF_VOLUMES` volumes, or the two share half or
             more of the suspended form's own volumes.
  INFERRED   a unique candidate, but only the prefix (or a single-volume
             index reference) speaks for it. Proposed, not decided.
  UNCERTAIN  no trusted candidate, or more than one and nothing sorts them.

A candidate is never another unexpanded suspension (that only relocates the
problem), never a bare qualifier fragment the index files by inversion
("West", "King's" -- `etl.locations.PLACE_QUALIFIERS`), and never a pair a
curator has already kept apart (`etl.placeaudit.curator_vetoes`, the same
veto `settled_folds` obeys). Where several rows the corpus or the index
offers turn out to be one name spelled several ways (Westminster has seven
scanner copies among the trusted rows), they collapse to the single
best-attested one before a verdict is judged: that is not an ambiguity, it is
one answer counted several times.

EXACT verdicts are acted, not queued: written into `place_decisions.csv` as
`status=acted` (`etl.io.ACTED`, the status `etl.placeaudit.settled_folds`
introduced for exactly this -- a pass that measured a fold settled and took
it, with the measurement in the row for a curator to overrule). Calibrated
the same way that pass was calibrated: fired against this project's own 41
hand-judged `distinct` pairs in `place_decisions.csv`, it settles none of
them. INFERRED and UNCERTAIN stay proposals, in this module's own evidence
file, because a unique prefix or a single-volume reference is not the same
class of fact as an index confirming itself in two.

    python3 -m etl.placesuspensions --db data/rolls.db
    python3 -m etl.placesuspensions --db data/rolls.db --dry-run
"""
from __future__ import annotations

import argparse
import bisect
import collections
import json
import os
import sys

from etl.db import connect as db_connect
from etl.geofill import PLACE_DECISIONS_CSV
from etl.io import ACTED, act_on_proposals, log, upsert_decision_csv
from etl.locations import EXACT, INFERRED, PLACE_QUALIFIERS, UNCERTAIN
from etl.people import MIN_XREF_VOLUMES
from etl.placeaudit import (ABBREVIATION_MARKS, DECISION_COLS, MANY_CLAIMANTS,
                            _grounded, curator_vetoes, index_authority)
from etl.placelink import plausible
from etl.textnorm import fold_name

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "place_suspensions.csv")
DECIDED_BY = "etl.placesuspensions"

COLS = ["suspended", "stem", "entries", "verdict", "tier", "target",
        "equal_match", "index_volumes", "shared_volumes", "total_volumes",
        "candidates", "status", "decided_by", "note"]

# "More often than not, and by a real margin": half or more of the volumes
# the suspended form itself appears in also carry the candidate, and at least
# two of them, so one coincidental shared volume cannot promote a guess.
COOCCURRENCE_SHARE = 0.5
MIN_SHARED_VOLUMES = 2


def is_suspended(name: str | None) -> bool:
    """Does this string end in the clerk's own suspension mark?

    The rstrip mirrors `settled_folds`: a scanned closing bracket or stray
    period after the mark ("Glouc'.]") must not hide it."""
    s = (name or "").rstrip(".,)]}")
    return s.endswith(ABBREVIATION_MARKS)


_MARK_CHARS = "".join(ABBREVIATION_MARKS)


def stem_of(name: str) -> str:
    """The name with its suspension mark, and only that, read off.

    Kept for display; the fold used to MATCH already drops the mark on its
    own (`fold_name` strips all punctuation), so this exists to show a human
    "Glouc" beside "Glouc'" and not to feed the matcher. The same trailing
    scan debris `is_suspended` sees through ("Glouc'.]") is read off here
    too, so the displayed stem is never a mark short of clean."""
    s = (name or "").rstrip(".,)]}")
    while s and s.endswith(ABBREVIATION_MARKS):
        s = s.rstrip(_MARK_CHARS).rstrip(".,)]}")
    return s.strip()


def _is_bare_qualifier(name: str) -> bool:
    """A single word the printed indexes only ever invert onto something
    else's headword ("Lynn, West" harvested as a place called "West").
    `etl.locations.PLACE_QUALIFIERS` is the project's own closed vocabulary
    for this, measured off the indexes once; a second copy is not wanted."""
    words = (name or "").split()
    return len(words) == 1 and fold_name(words[0]) in PLACE_QUALIFIERS


# Punctuation a real place name legitimately carries ("St. Paul's, London",
# "Berwick-upon-Tweed", "New Temple (London)"). Anything else in a canonical
# name is scan wreckage that survived as its own location row -- a stray
# guillemet, a smart quote where a bracket closed badly -- and this pass must
# never propose putting entries under a name nobody wrote.
_NAME_PUNCTUATION = set("'’-.,()&")


def _looks_like_a_name(name: str) -> bool:
    if not name or name.count("(") != name.count(")"):
        return False            # "Langley.)" -- a bracket that never opened
    return all(ch.isalnum() or ch.isspace() or ch in _NAME_PUNCTUATION
              for ch in name)


# ---------------------------------------------------------------------------
# The candidate pool: places this pass is allowed to resolve a stem ONTO
# ---------------------------------------------------------------------------
def _trusted_locations(conn) -> tuple[dict, set, set]:
    """(rows by id, trusted ids, grounded ids).

    Trusted is `etl.placeaudit.settled_folds`'s own bar for an anchor: it is
    grounded (a coordinate, a gazetteer match, a curator, an index
    cross-reference) or the printed indexes themselves name it a place
    (`IndexAuthority.names_a_place`). A bare qualifier passes that second
    test on paper -- the indexes DO set "West" as a place headword 178 times
    -- and is refused anyway, because what is being named there is somebody
    else's headword turned around, not a place. Never trusted is a row that
    is itself suspended (resolving one abbreviation onto another only moves
    the question) or whose own name is scan wreckage ("Langley»"): this
    pass proposes writing the target's name into `place_decisions.csv`, and
    it must be a name, not a fragment of one."""
    rows = conn.execute(
        "SELECT id, canonical_name, entry_count, county, latitude,"
        " geocoding_source FROM locations").fetchall()
    by_id = {r["id"]: dict(r) for r in rows}
    authority = index_authority(conn)
    trusted: set = set()
    grounded: set = set()
    for r in rows:
        if not _looks_like_a_name(r["canonical_name"]):
            continue
        if _grounded(r):
            trusted.add(r["id"])
            grounded.add(r["id"])
        elif authority.names_a_place(r["canonical_name"]) \
                and not _is_bare_qualifier(r["canonical_name"]):
            trusted.add(r["id"])
    trusted = {i for i in trusted if not is_suspended(by_id[i]["canonical_name"])}
    return by_id, trusted, grounded


def _best_of(ids: set, by_id: dict, grounded: set):
    """The single row a fold's several claimants collapse to: grounded
    outranks index-named, and then the better-attested wins. The same
    ordering `etl.placeaudit.fold_conflicts` uses to say which claimant a
    scanner-copy fold belongs to."""
    return max(ids, key=lambda i: (i in grounded, by_id[i]["entry_count"] or 0))


# A location this well attested (Avignon carries 1,619 -- every papal
# register's own spelling of it) is not going to turn out to be a merge
# accident, and clustering that many spellings pairwise is not free. Below the
# cap, coherence is checked; at or above it, attested is enough.
MAX_VARIANTS_TO_CLUSTER = 200


def _coherent_spellings(canonical: str, variants: list, grounded: bool) -> set:
    """The spellings of ONE location that are genuinely spellings of it.

    `location_variants` is meant to hold one place's own OCR and scribal
    noise, and mostly does -- Woodstock's 52 recorded spellings are all
    Woodstock, however mangled. But it can hold a merge accident too: id 4177
    carries "Campden", "Chepyngnorton" AND "Norton" at one apiece, because an
    upstream index line ("Chipping, Norton, Chepyngnorton, co. Oxford") was
    split on its commas as though each fragment were its own headword, and
    something downstream folded the fragments onto one row. A suspended
    "Norton'" would then equal-match "Norton" there and read as Chipping,
    which the corpus never said.

    `etl.placeaudit._clusters` already asks the right question elsewhere
    (does a fold's several claimants share one name, or several): asked HERE,
    of one location's own spellings, it is the same test the other direction.
    Spellings outside the canonical name's own cluster are dropped rather
    than trusted -- Shelton keeps "Selton" (one cluster with "Shelton") and
    loses nothing; Chipping loses "Norton" and keeps its own name.

    Checked only when `grounded` is false. A grounded row's identity is
    independently settled (a coordinate, a gazetteer match, a curator), so an
    off-cluster spelling there is a fact this project already keeps on
    purpose, not a fold conflict: Shrewsbury holds "Salop", which clusters
    with nothing -- it is the Latin/Norman county name, not a scribal
    variant -- and place_decisions.csv already says the two are one place.
    Clustering would silently take that spelling away again."""
    names = {canonical} | set(variants)
    if not grounded and len(names) <= MAX_VARIANTS_TO_CLUSTER:
        from etl.placeaudit import _clusters
        for group in _clusters(sorted(names)):
            if canonical in group:
                return set(group)
    return names


def _fold_maps(conn, by_id: dict, trusted: set, grounded: set) -> tuple[dict, dict]:
    """(fold(attested spelling) -> {location ids}, fold(canonical name) -> the
    one location a curator's or the index's OWN duplicate spellings collapse
    to). The first is searched for a stem's prefix; the second resolves what
    a printed cross-reference's target text names. Both are built once over
    every trusted row's canonical name AND `location_variants` -- a
    suspension prefixes the SPELLING the clerk actually used ("Wudestok'"
    prefixes the attested "Wudestoke", not the modernised "Woodstock") -- so
    searching canonical names alone would miss most of them. Only the
    spellings `_coherent_spellings` keeps for a location are indexed under it."""
    by_location: dict = collections.defaultdict(list)
    for lid, variant in conn.execute(
            "SELECT location_id, variant_name FROM location_variants"):
        if lid in trusted:
            by_location[lid].append(variant)

    spelling_fold: dict = collections.defaultdict(set)
    canon_fold: dict = collections.defaultdict(set)
    for lid in trusted:
        canonical = by_id[lid]["canonical_name"]
        cf = fold_name(canonical)
        if cf:
            canon_fold[cf].add(lid)
        coherent = _coherent_spellings(canonical, by_location.get(lid, []),
                                       lid in grounded)
        for spelling in coherent:
            f = fold_name(spelling)
            if f:
                spelling_fold[f].add(lid)
    fold_to_best = {f: _best_of(ids, by_id, grounded)
                    for f, ids in canon_fold.items()}
    return dict(spelling_fold), fold_to_best


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------
def _prefix_candidates(stem_fold: str, spelling_fold: dict,
                       folds_sorted: list) -> tuple[set, set]:
    """(equal-fold ids, prefix-fold ids): every trusted place with an
    attested spelling that IS the stem, or that the stem is a strict prefix
    of. `folds_sorted` lets this walk only the folds that could match rather
    than test all of them, which matters once there are thousands."""
    equal, prefix = set(), set()
    if not stem_fold:
        return equal, prefix
    i = bisect.bisect_left(folds_sorted, stem_fold)
    for f in folds_sorted[i:]:
        if not f.startswith(stem_fold):
            break
        ids = spelling_fold[f]
        (equal if f == stem_fold else prefix).update(ids)
    return equal, prefix


def _headword_targets(conn) -> dict:
    """fold(headword) -> {fold(a "See" target): {volumes that print the pair}}.

    One pass over the whole printed index (900,000-odd rows) rather than one
    `WHERE LOWER(headword) = ?` scan per suspended form: that query cannot use
    an index (the column is wrapped in `LOWER`), so asking it 170 times took
    longer than reading the table once and keeping what a headword ever
    pointed at."""
    out: dict = collections.defaultdict(lambda: collections.defaultdict(set))
    for headword, see, see_also, vol in conn.execute(
            "SELECT headword, see, see_also, volume_ia_id FROM printed_index"):
        hf = fold_name(headword or "")
        if not hf:
            continue
        targets = [see] if see else []
        try:
            targets += json.loads(see_also or "[]")
        except (TypeError, ValueError):
            pass
        for t in targets:
            if t:
                out[hf][fold_name(t)].add(vol)
    return out


def _index_targets(stem_fold: str, headword_targets: dict,
                   fold_to_best: dict) -> dict:
    """location id -> the distinct printed-index volumes that cross-reference
    this stem to it.

    A headword this pass reads as a place is one whose "See" targets, across
    every volume that prints the headword, name FEW distinct places
    (`MANY_CLAIMANTS`, `etl.placeaudit`'s own bar for when a shared word is
    "half-a-headword" rather than anybody's name). "Glouc" fans out past that
    bar -- a dozen Gloucestershire villages, from the index harvest reading
    ", co. Glouc." as a cross-reference line -- and a stem that fans out is
    not this kind of evidence at all, so its rows are dropped rather than
    weighed."""
    by_target = headword_targets.get(stem_fold, {})
    if len(by_target) >= MANY_CLAIMANTS:
        return {}
    out: dict = collections.defaultdict(set)
    for tf, vols in by_target.items():
        lid = fold_to_best.get(tf)
        if lid is not None:
            out[lid] |= vols
    return {lid: len(vols) for lid, vols in out.items()}


def _volumes_by_location(conn) -> dict:
    """location id -> the set of volumes its entries are dated in. One pass
    over `entries`, reused for every stem's co-occurrence measurement rather
    than re-queried per row."""
    out: dict = collections.defaultdict(set)
    for lid, vid in conn.execute(
            "SELECT location_id, volume_id FROM entries"
            " WHERE location_id IS NOT NULL"):
        out[lid].add(vid)
    return out


# ---------------------------------------------------------------------------
# The verdict
# ---------------------------------------------------------------------------
def _collapse(ids: set, by_id: dict, grounded: set) -> dict:
    """ids -> {fold: winning id}. Several trusted rows sharing one fold are
    scanner copies of one written name (Westminster has seven among the
    trusted rows: "W Estminster", "West Minster", ...), not several
    candidates -- so they count as ONE candidate, the best of them, and an
    ambiguity is only real once it survives this."""
    groups: dict = collections.defaultdict(set)
    for lid in ids:
        groups[fold_name(by_id[lid]["canonical_name"])].add(lid)
    return {f: _best_of(g, by_id, grounded) for f, g in groups.items()}


def _detail(ids: set, by_id: dict, grounded: set, r: dict, eq: set, pre: set,
           idx: dict, vols_by_loc: dict) -> dict:
    out = {}
    for lid in _collapse(ids, by_id, grounded).values():
        out[lid] = {
            "equal": lid in eq, "prefix": lid in pre,
            "entries": by_id[lid]["entry_count"] or 0,
            "index_vols": idx.get(lid, 0),
            "shared_vols": len(vols_by_loc.get(r["id"], set())
                               & vols_by_loc.get(lid, set())),
            "total_vols": len(vols_by_loc.get(r["id"], set())),
            "name": by_id[lid]["canonical_name"]}
    return out


def classify(r: dict, by_id: dict, grounded: set, spelling_fold: dict,
            folds_sorted: list, fold_to_best: dict, vols_by_loc: dict,
            headword_targets: dict, vetoed: set) -> dict:
    """The verdict for one suspended location row, and the evidence for it.

    Returns a dict with `verdict`, `tier` (which evidence decided it: strong
    = an equal spelling or a multi-volume index reference; prefix = the
    stem's own shape, promoted to EXACT only with something else agreeing;
    weak-index = a single volume's cross-reference and nothing else; none =
    nothing found) and `cands`, the candidate detail keyed by location id."""
    stem = stem_of(r["canonical_name"])
    sf = fold_name(stem)
    if not plausible(stem):
        return {"verdict": UNCERTAIN, "tier": "none",
                "reason": "the stem is too short to be a name", "cands": {}}

    def vetoed_out(ids):
        return {i for i in ids
                if frozenset((sf, fold_name(by_id[i]["canonical_name"])))
                not in vetoed}

    eq, pre = _prefix_candidates(sf, spelling_fold, folds_sorted)
    eq = vetoed_out(eq - {r["id"]})
    pre = vetoed_out(pre - {r["id"]} - eq)
    idx = _index_targets(sf, headword_targets, fold_to_best)
    idx = {i: v for i, v in idx.items() if i in vetoed_out({i})}
    idx_strong = {i for i, v in idx.items() if v >= MIN_XREF_VOLUMES}
    idx_weak = {i for i, v in idx.items() if v < MIN_XREF_VOLUMES}

    strong = eq | idx_strong
    if strong:
        d = _detail(strong, by_id, grounded, r, eq, pre, idx, vols_by_loc)
        if len(d) == 1:
            return {"verdict": EXACT, "tier": "strong", "reason": "", "cands": d}
        return {"verdict": UNCERTAIN, "tier": "strong",
                "reason": "the index or the corpus itself disagrees",
                "cands": d}
    if pre:
        d = _detail(pre, by_id, grounded, r, eq, pre, idx, vols_by_loc)
        if len(d) == 1:
            lid = next(iter(d))
            dd = d[lid]
            co_occurs = (dd["total_vols"] > 0
                        and dd["shared_vols"] / dd["total_vols"] >= COOCCURRENCE_SHARE
                        and dd["shared_vols"] >= MIN_SHARED_VOLUMES)
            promoted = co_occurs or dd["index_vols"] >= 1
            return {"verdict": EXACT if promoted else INFERRED, "tier": "prefix",
                    "reason": "", "cands": d}
        return {"verdict": UNCERTAIN, "tier": "prefix",
                "reason": "more than one place's spelling has this prefix",
                "cands": d}
    if idx_weak:
        d = _detail(idx_weak, by_id, grounded, r, eq, pre, idx, vols_by_loc)
        if len(d) == 1:
            return {"verdict": INFERRED, "tier": "weak-index", "reason": "",
                    "cands": d}
        return {"verdict": UNCERTAIN, "tier": "weak-index",
                "reason": "only single-volume index references, and they"
                          " disagree", "cands": d}
    return {"verdict": UNCERTAIN, "tier": "none",
            "reason": "no attested spelling and no index reference names a"
                      " trusted place this could be", "cands": {}}


def _note(verdict: str, tier: str, reason: str, target: str, d: dict,
         suspended_entries: int) -> str:
    """The one-sentence, human-checkable why.

    Leads with the same shape of number `settled_folds`'s own reason does --
    how many entries sit under the suspended spelling against how many under
    the place it names -- so every EXACT/INFERRED note carries a real,
    checkable count. `test_place_identities_live_in_decisions_csv` requires
    that of every acted row; every other row is better for having it too."""
    if verdict == UNCERTAIN:
        if not d:
            return reason
        names = ", ".join(sorted({v["name"] for v in d.values()}))
        return f"{reason}: {names}"
    ev = [f"{suspended_entries:,} against {d.get('entries', 0):,} for {target}"]
    if d.get("equal"):
        ev.append("the stem is an attested spelling of it")
    elif tier == "prefix":
        ev.append("the stem prefixes an attested spelling of it")
    if d.get("index_vols"):
        ev.append(f"the printed index cross-references it in"
                  f" {d['index_vols']} volume{'s' if d['index_vols'] != 1 else ''}")
    if d.get("shared_vols"):
        ev.append(f"they share {d['shared_vols']} of {d['total_vols']}"
                  f" volumes")
    return "; ".join(ev)


# ---------------------------------------------------------------------------
def derive(conn, vetoed: set | None = None) -> list:
    """Every suspended location row, with its verdict and evidence.

    `vetoed` defaults to reading the real `place_decisions.csv` off disk
    (`etl.placeaudit.curator_vetoes`); a caller that wants to hand in its own
    -- a test, mainly -- may pass a set instead, the same injection
    `settled_folds` accepts for the same reason."""
    by_id, trusted, grounded = _trusted_locations(conn)
    spelling_fold, fold_to_best = _fold_maps(conn, by_id, trusted, grounded)
    folds_sorted = sorted(spelling_fold)
    vols_by_loc = _volumes_by_location(conn)
    headword_targets = _headword_targets(conn)
    vetoed = curator_vetoes() if vetoed is None else vetoed

    out = []
    for lid, r in by_id.items():
        if lid in trusted or not is_suspended(r["canonical_name"]):
            continue
        res = classify(r, by_id, grounded, spelling_fold, folds_sorted,
                       fold_to_best, vols_by_loc, headword_targets, vetoed)
        target = next(iter(res["cands"].values()))["name"] \
            if len(res["cands"]) == 1 else ""
        d = next(iter(res["cands"].values())) if len(res["cands"]) == 1 else {}
        out.append({
            "suspended": r["canonical_name"], "stem": stem_of(r["canonical_name"]),
            "entries": r["entry_count"] or 0, "verdict": res["verdict"],
            "tier": res["tier"], "target": target,
            "equal_match": "yes" if d.get("equal") else "no",
            "index_volumes": d.get("index_vols", 0),
            "shared_volumes": d.get("shared_vols", 0),
            "total_volumes": d.get("total_vols", 0),
            "candidates": " | ".join(sorted({v["name"] for v in res["cands"].values()})),
            "status": "proposed", "decided_by": DECIDED_BY,
            "note": _note(res["verdict"], res["tier"], res["reason"], target, d,
                         r["entry_count"] or 0)})
    out.sort(key=lambda x: ({EXACT: 0, INFERRED: 1, UNCERTAIN: 2}[x["verdict"]],
                            -x["entries"]))
    return out


# ---------------------------------------------------------------------------
# Acting: EXACT verdicts go straight into place_decisions.csv as `acted`,
# the same status and the same reasoning `etl.placeaudit.settled_folds`
# introduced `etl.io.ACTED` for. INFERRED and UNCERTAIN are proposals only
# and never reach that file: a unique prefix or a single-volume cross-
# reference is real evidence, worth a curator's five seconds, but it is not
# the "several independent measures agree" bar ACTED exists to mean.
# ---------------------------------------------------------------------------
def record_settled(rows: list, path: str = PLACE_DECISIONS_CSV) -> tuple:
    """-> (new rows added, already-proposed rows promoted to acted)."""
    settled = [r for r in rows if r["verdict"] == EXACT]
    place_rows = [{"name_a": r["suspended"], "name_b": r["target"],
                   "verdict": "same", "status": ACTED, "decided_by": DECIDED_BY,
                   "note": r["note"]} for r in settled]
    added = upsert_decision_csv(path, DECISION_COLS, place_rows,
                                ("name_a", "name_b"))
    promoted = act_on_proposals(
        path, ("name_a", "name_b"),
        {(r["suspended"].lower(), r["target"].lower()): r["note"]
         for r in settled}, status=ACTED, by=DECIDED_BY)
    return added, promoted


def load(path: str = OUT) -> dict:
    """suspended canonical_name -> the place it abbreviates, for EXACT rows
    a curator has not rejected. Only EXACT: an INFERRED or UNCERTAIN row is a
    proposal, and a caller entitled to nothing else must get nothing else, the
    same contract `etl.placewords.load` and `etl.latinheads.load` keep.

    A missing file yields an empty map, which is the safe failure: nothing
    is resolved rather than something guessed."""
    if not os.path.exists(path):
        return {}
    import csv
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["suspended"]: r["target"] for r in csv.DictReader(f)
                if r.get("suspended") and r.get("target")
                and r.get("verdict") == EXACT
                and (r.get("status") or "").strip().lower() != "rejected"}


def write(rows: list, path: str = OUT) -> int:
    return upsert_decision_csv(path, COLS, rows, "suspended")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.placesuspensions", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--dry-run", action="store_true",
                    help="classify and print the tally; write nothing")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    rows = derive(conn)
    conn.close()

    tally = collections.Counter(r["verdict"] for r in rows)
    entries = collections.Counter()
    for r in rows:
        entries[r["verdict"]] += r["entries"]
    log(f"{len(rows)} suspended place-forms "
        + ", ".join(f"{k} {tally[k]} ({entries[k]:,} entries)"
                    for k in (EXACT, INFERRED, UNCERTAIN)), args.quiet)
    if args.dry_run:
        return 0

    n = write(rows, args.out)
    log(f"  +{n} new -> {os.path.basename(args.out)}", args.quiet)
    added, promoted = record_settled(rows)
    log(f"  {os.path.basename(PLACE_DECISIONS_CSV)}: +{added} new acted rows,"
        f" {promoted} promoted from an existing proposal", args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
