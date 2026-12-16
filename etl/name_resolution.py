"""Smart names + places: an entity-resolution PROPOSAL layer (task #9).

The inverse-and-complement of the conflation problem. Two jobs, one discipline:

  * **Place merges** — distinct location records that are ONE place under
    scribal / Latin / abbreviation / OCR variation (Notingham/Nottingham,
    Topclif/Toppeclyf, "St. Paul's"/"St. Paul's, London"). Phonetic skeleton
    (reused from ``etl.phonetic``) + edit distance, GATED by county agreement so
    two genuinely different places that share a name are FLAGGED, not merged
    (Clipstone, Notts  vs  Clipston, Northants).

  * **Person merges** — SEPARATE person records that are likely one individual.
    The careful inverse of splitting: a strong name-variant match (forename
    equivalence + surname skeleton/ratio, or a Latin↔vernacular bridge) AND
    compatible floruit dates AND a corroborating signal (a shared specific
    office, or a distinctive surname with nothing contradicting it). A bare-name
    coincidence is NOT a merge — it is flagged.

Like ``etl.personsplit`` this NEVER mutates the graph: it emits a reviewable
proposal set (``name_resolution_proposals.json``) with per-item evidence and an
honest confidence tier, plus a note on how a merge interacts with an
outstanding split. A curator (or a later richer pass) works the queue.

Deterministic, idempotent, no text generated — every ``evidence`` field is a
structured record of the signals, never prose. Runs off the read-only JSON
snapshots so it never touches the live DB.

    python3 -m etl.name_resolution \
        --persons persons_sample.json \
        --variants person_variants_sample.json \
        --locations locations_sample.json \
        --out name_resolution_proposals.json

Reuses the single sources of truth: ``etl.phonetic`` (skeleton/normalize_token/
edit1), ``etl.forenames`` (forename_key/is_female_forename), ``etl.reconcile``
(_DELATIN, the curated Latin<->vernacular surname map), ``etl.dates.year_of``.
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys

# Unconditional same-package imports. These used to sit behind try/except
# fallbacks carrying DEGRADED private copies (a phonetic key with no u/v fold,
# an 11-entry _DELATIN vs the real 18) — unreachable in practice, but silently
# wrong name clustering if ever hit. If an import fails, we want the crash.
from .dates import year_of
from .phonetic import edit1, skeleton, normalize_token
from .forenames import (COMMON_FORENAMES_LC, forename_key,
                        is_female_forename)
from .reconcile import _DELATIN
from .relations import TITLE_WORDS


# ---------------------------------------------------------------------------
# Shared small vocab
# ---------------------------------------------------------------------------
# place-name connectors / particles that carry no distinguishing content
_PLACE_PARTS = {"of", "on", "upon", "le", "la", "the", "next", "under", "by",
                "cum", "super", "sub", "en", "juxta", "sur", "in", "at", "co",
                "and", "de", "near"}
_SAINT = {"st", "ste", "s", "ss", "sancto", "sancta", "sanctae", "saint"}

# person title vocab (see etl/reconcile.py _TITLE_STOP for the sibling list)
# Generic (non-locative) capacities = the shared title vocabulary minus the
# ranked dignities below; one source, no drift.
_GENERIC_TITLE = set(TITLE_WORDS) - {
    "king", "queen", "prince", "princess", "duke", "duchess", "marquis",
    "archbishop", "earl", "count", "countess", "bishop", "viscount",
    "abbot", "abbess", "prior", "prioress", "dean", "baron", "baroness",
    "lord", "lady"}
# dignity ordinal — used only to detect a gross rank CONFLICT (king vs knight)
_DIGNITY_RANK = {
    "king": 6, "queen": 6, "prince": 6, "princess": 6,
    "duke": 5, "duchess": 5, "marquis": 5, "archbishop": 5,
    "earl": 4, "count": 4, "countess": 4, "bishop": 4, "viscount": 4,
    "abbot": 3, "abbess": 3, "prior": 3, "prioress": 3, "dean": 3,
    "baron": 3, "baroness": 3, "lord": 2, "lady": 2,
    "knight": 1, "clerk": 1, "chaplain": 1, "esquire": 1, "burgess": 1,
}
_OFFICE_HEAD = set(_DIGNITY_RANK) | set(TITLE_WORDS)

_COMMON_FORENAME = COMMON_FORENAMES_LC   # shared (etl.forenames)

_year = year_of   # shared parser (etl.dates)


def _ratio(a: str, b: str) -> float:
    return round(difflib.SequenceMatcher(None, a, b).ratio(), 3)


def _rank(t: str) -> int:
    """position of a confidence label for stable sorting (lower = better)."""
    order = {"high": 0, "medium": 1, "low": 2, "flag": 3, "ambiguous": 3}
    return order.get(t, 9)


# ===========================================================================
# PLACES
# ===========================================================================
_APOS = re.compile(r"[’']")
_BRACKETS = re.compile(r"[\[\]()]")


def place_tokens(name: str) -> list[str]:
    """Content tokens of a place name: lowercased, de-possessive'd, saint-folded,
    particles dropped. 'St. Paul's, London' -> ['saint','paul','london']."""
    s = _APOS.sub("", _BRACKETS.sub(" ", (name or "").lower()))
    s = re.sub(r"[^a-z ]", " ", s)
    toks = []
    for t in s.split():
        if not t or t in _PLACE_PARTS:
            continue
        toks.append("saint" if t in _SAINT else t)
    return toks


def place_skeleton(name: str) -> str:
    """Multi-token orthographic key (skeleton per content token)."""
    return " ".join(skeleton(t) for t in place_tokens(name) if skeleton(t))


_edit1 = edit1   # shared implementation (etl.phonetic)


def _place_canonical(members: list[dict]) -> dict:
    """richest record wins: coords > county > entries > shortest clean name."""
    return sorted(members, key=lambda l: (
        l.get("latitude") is not None, bool(l.get("county")),
        l.get("entry_count") or 0, -len(l.get("canonical_name") or "")),
        reverse=True)[0]


def resolve_places(locations: list[dict]) -> list[dict]:
    """Return place proposals (place_merge + place_ambiguous)."""
    props: list[dict] = []
    buckets: dict[str, list[dict]] = {}
    for l in locations:
        k = place_skeleton(l["canonical_name"])
        if k:
            buckets.setdefault(k, []).append(l)

    # ---- pass A: exact multi-token skeleton, county-gated -----------------
    handled: set[int] = set()
    for key in sorted(buckets):
        members = buckets[key]
        if len(members) < 2:
            continue
        counties = {m["county"] for m in members if m.get("county")}
        no_county = [m for m in members if not m.get("county")]

        if len(counties) <= 1:
            # one (or zero) known county -> a single real place
            canon = _place_canonical(members)
            ratios = [_ratio(normalize_token("".join(place_tokens(canon["canonical_name"]))),
                             normalize_token("".join(place_tokens(m["canonical_name"]))))
                      for m in members if m["id"] != canon["id"]]
            anchored = (canon.get("latitude") is not None or bool(counties)
                        or (ratios and min(ratios) >= 0.9))
            conf = "high" if anchored else "medium"
            if not counties and len(key.replace(" ", "")) <= 4:
                conf = "medium"          # short skeletons over-merge (see phonetic.py)
            props.append(_place_prop(members, canon, key, conf,
                                     county_state="agree" if counties else "none"))
            handled.update(m["id"] for m in members)
        else:
            # >=2 distinct counties sharing a skeleton -> AMBIGUOUS.
            # same-county sub-clusters are still safe to merge.
            by_county: dict[str, list[dict]] = {}
            for m in members:
                if m.get("county"):
                    by_county.setdefault(m["county"], []).append(m)
            for county, grp in sorted(by_county.items()):
                if len(grp) >= 2:
                    canon = _place_canonical(grp)
                    props.append(_place_prop(grp, canon, key, "high",
                                             county_state="agree"))
                    handled.update(m["id"] for m in grp)
            props.append({
                "type": "place_ambiguous", "recommend": False,
                "confidence": "ambiguous",
                "ids": sorted(m["id"] for m in members),
                "canonical": None,
                "evidence": {
                    "shared_skeleton": key,
                    "distinct_counties": sorted(counties),
                    "members": [{"id": m["id"], "name": m["canonical_name"],
                                 "county": m.get("county"),
                                 "entries": m.get("entry_count")} for m in
                                sorted(members, key=lambda x: x["id"])],
                    "no_county_unassignable": sorted(m["id"] for m in no_county),
                    "reason": "same phonetic key but >=2 distinct counties -> "
                              "likely two real places; do NOT merge across county",
                }})
            handled.update(m["id"] for m in members)

    # ---- pass B: OCR-garble fold — a small county-less bucket sitting one
    #      skeleton-edit from a DOMINANT anchored bucket (Westminster garbles).
    dominant = {}
    for key, members in buckets.items():
        tot = sum(m.get("entry_count") or 0 for m in members)
        if tot >= 50 and any(m.get("latitude") is not None or m.get("county")
                             for m in members):
            dominant[key] = (tot, members)
    dom_keys = sorted(dominant)
    for key in sorted(buckets):
        members = buckets[key]
        if key in dominant:
            continue
        src_tot = sum(m.get("entry_count") or 0 for m in members)
        if any(m.get("county") for m in members):
            continue                      # county-bearing -> not blind OCR noise
        for dk in dom_keys:
            if key[:4] != dk[:4] or not _edit1(key.replace(" ", ""),
                                               dk.replace(" ", "")):
                continue
            dtot, dmembers = dominant[dk]
            if dtot < 10 * max(src_tot, 1):
                continue
            canon = _place_canonical(dmembers)
            cn = normalize_token("".join(place_tokens(canon["canonical_name"])))
            if not all(normalize_token("".join(place_tokens(m["canonical_name"])))
                       [:4] == cn[:4] for m in members):
                continue
            props.append({
                "type": "place_merge", "recommend": True, "confidence": "medium",
                "ids": sorted(m["id"] for m in members + [canon]),
                "canonical": {"id": canon["id"], "name": canon["canonical_name"],
                              "county": canon.get("county")},
                "evidence": {
                    "match": "ocr_garble_neighbour",
                    "skeleton_src": key, "skeleton_target": dk,
                    "skeleton_edit_distance": 1,
                    "target_entry_count": dtot,
                    "variants": [m["canonical_name"] for m in
                                 sorted(members, key=lambda x: x["id"])],
                    "county_state": "target_only",
                }})
            handled.update(m["id"] for m in members)
            break
    return props


def _place_prop(members, canon, key, conf, county_state) -> dict:
    others = sorted((m for m in members), key=lambda x: x["id"])
    return {
        "type": "place_merge", "recommend": True, "confidence": conf,
        "ids": sorted(m["id"] for m in members),
        "canonical": {"id": canon["id"], "name": canon["canonical_name"],
                      "county": canon.get("county"),
                      "latitude": canon.get("latitude"),
                      "longitude": canon.get("longitude")},
        "evidence": {
            "match": "phonetic_skeleton_exact",
            "shared_skeleton": key,
            "county_state": county_state,
            "n_records": len(members),
            "variants": [{"id": m["id"], "name": m["canonical_name"],
                          "county": m.get("county"),
                          "entries": m.get("entry_count")} for m in others],
        },
    }


# ===========================================================================
# PERSONS
# ===========================================================================
def _surname_norm(surname: str | None) -> str:
    return "".join(normalize_token(t) for t in (surname or "").split())


def _surname_skel(surname: str | None) -> str:
    toks = (surname or "").split()
    return skeleton(toks[-1]) if toks else ""


def _parse_titles(titles: str | None):
    """-> (specific_offices set[(head, skeleton(obj))], generic set, max_rank)."""
    spec, gen, rank = set(), set(), 0
    for raw in (titles or "").split(";"):
        toks = [t for t in re.sub(r"[^a-z ]", " ", raw.lower()).split() if t]
        if not toks:
            continue
        head = toks[0]
        if head in _DIGNITY_RANK:
            rank = max(rank, _DIGNITY_RANK[head])
        if head in _GENERIC_TITLE and len(toks) == 1:
            gen.add(head)
        if head in _OFFICE_HEAD:
            obj = [t for t in toks[1:] if t not in _PLACE_PARTS]
            if obj:
                spec.add((head, skeleton(obj[-1])))
            elif head not in _GENERIC_TITLE:
                gen.add(head)
    return spec, gen, rank


def _person_index(persons, variants):
    """Attach derived keys + a per-person set of surname skeletons (canonical +
    every recorded variant), so a merge can fire on a shared VARIANT spelling."""
    var_by_pid: dict[int, list[str]] = {}
    for v in variants or []:
        var_by_pid.setdefault(v["person_id"], []).append(v["variant_name"])
    idx = {}
    for p in persons:
        surns = {_surname_skel(p.get("surname"))}
        for vn in var_by_pid.get(p["id"], []):
            toks = vn.split()
            if len(toks) >= 2:
                surns.add(skeleton(toks[-1]))
        spec, gen, rank = _parse_titles(p.get("titles"))
        y0, y1 = _year(p.get("date_min")), _year(p.get("date_max"))
        idx[p["id"]] = {
            "p": p, "fkey": forename_key(p.get("forename")),
            "surn_norm": _surname_norm(p.get("surname")),
            "surn_main": _surname_skel(p.get("surname")),   # deterministic freq key
            "surn_skels": {s for s in surns if s},
            "spec": spec, "gen": gen, "rank": rank,
            "y0": y0, "y1": y1,
            "female": is_female_forename(p.get("forename")),
            "religious": bool(p.get("is_religious")),
        }
    return idx


def _date_relation(a, b):
    """overlap | adjacent(<=15) | near(<=40) | generations(>40) | unknown."""
    if None in (a["y0"], a["y1"], b["y0"], b["y1"]):
        return "unknown", None
    lo, hi = (a, b) if a["y0"] <= b["y0"] else (b, a)
    if hi["y0"] <= lo["y1"]:
        return "overlap", 0
    gap = hi["y0"] - lo["y1"]
    if gap <= 15:
        return "adjacent", gap
    if gap <= 40:
        return "near", gap
    return "generations", gap


def _verified_delatin(A, B) -> bool:
    """A curated Latin ablative surname (``etl.reconcile._DELATIN``) in one
    record maps to the OTHER record's vernacular surname — a precise family
    bridge (Mortuo Mari->Mortimer), not the broad ``de_latinize`` output which
    also mints generic forms that produce false friends (de la Mare/Mortimer)."""
    na = (A["p"].get("surname") or "").lower()
    nb = (B["p"].get("surname") or "").lower()
    for src, dst in _DELATIN.items():
        dn = normalize_token(dst.replace(" ", ""))
        # match the WHOLE vernacular surname (dn), never a single token skeleton:
        # "sancto johanne"->"St John" must not fire on any record carrying a
        # John-patronymic (skeleton('John') is a corpus-wide token).
        if src in na and _ratio(dn, B["surn_norm"]) >= 0.85:
            return True
        if src in nb and _ratio(dn, A["surn_norm"]) >= 0.85:
            return True
    return False


def _score_pair(A, B, surname_freq):
    """Classify a candidate person pair -> (confidence, evidence) or None.

    The pair already shares a (forename_key, surname-skeleton) bucket, so a
    skeleton match is the CANDIDATE GENERATOR, never evidence of strength —
    strength must come from real surname-string similarity or a curated
    Latin<->vernacular bridge, both corroborated by dates + a shared signal."""
    pa, pb = A["p"], B["p"]
    sr = _ratio(A["surn_norm"], B["surn_norm"])
    bridge = _verified_delatin(A, B)
    name_strong = sr >= 0.80
    # reject: a mere skeleton collision (dissimilar surnames, no curated bridge)
    if not name_strong and not bridge:
        return None
    if A["female"] != B["female"]:               # sex gate (mirrors people.py)
        return None

    date_rel, gap = _date_relation(A, B)
    y0d = abs((A["y0"] or 0) - (B["y0"] or 0)) if None not in (A["y0"], B["y0"]) else 999
    y1d = abs((A["y1"] or 0) - (B["y1"] or 0)) if None not in (A["y1"], B["y1"]) else 999
    # envelope OVERLAP is not contemporaneity (a 100-yr envelope overlaps
    # everything): require the start/end years to sit in the same lifetime window
    date_tight = date_rel in ("overlap", "adjacent") and y0d <= 40 and y1d <= 45

    shared_spec = sorted("{} of {}".format(h, o) for (h, o) in (A["spec"] & B["spec"]))
    shared_gen = sorted(A["gen"] & B["gen"])
    rel_conflict = (A["religious"] != B["religious"]) and bool(pa.get("titles")) \
        and bool(pb.get("titles"))
    hi, lo = max(A["rank"], B["rank"]), min(A["rank"], B["rank"])
    rank_conflict = hi >= 4 and lo == 1 and not shared_spec   # magnate vs commoner
    dignity_asym = hi >= 3 and lo < 3 and not shared_spec     # one prelate/peer only

    common_fore = A["fkey"] in _COMMON_FORENAME
    surn_common = max(surname_freq.get(A["surn_main"], 0),
                      surname_freq.get(B["surn_main"], 0)) >= 6
    distinctive = not common_fore or not surn_common

    ev = {
        "match": "latin_vernacular_bridge" if bridge and not name_strong
                 else "surname_variant",
        "names": [pa.get("canonical_name"), pb.get("canonical_name")],
        "forename_key": A["fkey"],
        "surname_ratio": sr, "verified_latin_bridge": bridge,
        "bucketed_on_skeleton": sorted(A["surn_skels"] & B["surn_skels"]),
        "dates": {"a": [A["y0"], A["y1"]], "b": [B["y0"], B["y1"]],
                  "relation": date_rel, "gap_years": gap, "date_tight": date_tight},
        "shared_specific_office": shared_spec,
        "shared_generic_title": shared_gen,
        "distinctive_name": distinctive,
    }

    # ---- flags (surface, do NOT merge) ----
    reasons = []
    if date_rel == "generations":
        reasons.append("floruit gap >40y (disjoint) — likely father/son, not one man")
    if rel_conflict:
        reasons.append("religious/secular status conflict")
    if rank_conflict:
        reasons.append("incompatible dignities (magnate/prelate vs commoner), no shared office")
    if common_fore and surn_common and not shared_spec:
        reasons.append("common forename + common surname skeleton, no shared office — bare-name coincidence")
    if bridge and not name_strong and not shared_spec:
        reasons.append("Latin-vernacular bridge is family-level; no individual corroboration (shared office)")
    if reasons:
        ev["flag_reasons"] = reasons
        return "flag", ev

    # ---- positive tiers ----
    date_ok = date_rel in ("overlap", "adjacent")
    conf = "flag"
    if name_strong and date_ok:
        if shared_spec:                                  # a shared office pins it
            conf = "high"
        elif date_tight and shared_gen and distinctive:  # same craft, same window
            conf = "high"
        elif distinctive:                                # variant, no office to confirm
            conf = "medium"
    elif (name_strong or bridge) and date_rel in ("overlap", "adjacent", "near") \
            and distinctive:
        conf = "medium"

    if dignity_asym:                         # a named dignity on one side only
        ev["dignity_asymmetry"] = True
        if conf == "high":
            conf = "medium"
    if conf == "flag":
        ev.setdefault("flag_reasons", []).append("weak corroboration for a merge")
    return conf, ev


def resolve_persons(persons, variants):
    idx = _person_index(persons, variants)
    # commonness of each surname skeleton across the whole sample
    surname_freq: dict[str, int] = {}
    for rec in idx.values():
        for s in rec["surn_skels"]:
            surname_freq[s] = surname_freq.get(s, 0) + 1

    # candidate generation: bucket on (forename_key, surname skeleton) —
    # every shared skeleton, canonical or variant (mirrors people.py grouping)
    buckets: dict[tuple, set] = {}
    for pid, rec in idx.items():
        for s in rec["surn_skels"]:
            buckets.setdefault((rec["fkey"], s), set()).add(pid)

    seen_pairs: set = set()
    props: list[dict] = []
    for key in sorted(buckets, key=lambda k: (k[0], k[1])):
        ids = sorted(buckets[key])
        if len(ids) < 2:
            continue
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = ids[i], ids[j]
                if (a, b) in seen_pairs:
                    continue
                seen_pairs.add((a, b))
                res = _score_pair(idx[a], idx[b], surname_freq)
                if res is None:
                    continue
                conf, ev = res
                # split-vs-merge interaction
                splits = [pid for pid in (a, b)
                          if _is_split_candidate(idx[pid])]
                ev["split_candidate_ids"] = splits
                ev["sequence"] = (
                    "apply: safe — neither record is a conflation envelope"
                    if not splits else
                    "hold: at least one side is a split candidate — resolve the "
                    "split FIRST, then attach the other record to the matching "
                    "sub-person (merging into an envelope enlarges the conflation)")
                props.append({
                    "type": "person_ambiguous" if conf == "flag" else "person_merge",
                    "recommend": conf != "flag",
                    "confidence": conf, "ids": [a, b],
                    "canonical": _person_canonical(idx[a], idx[b]),
                    "evidence": ev,
                })
    return props


def _is_split_candidate(rec, min_span=70) -> bool:
    """mirror etl.personsplit: dated span beyond a plausible lifetime."""
    if None in (rec["y0"], rec["y1"]):
        return False
    return (rec["y1"] - rec["y0"]) > min_span and (rec["p"].get("entry_count") or 0) >= 8


def _person_canonical(A, B):
    """the fuller record (more entries) is the natural merge target."""
    a, b = A["p"], B["p"]
    keep = a if (a.get("entry_count") or 0) >= (b.get("entry_count") or 0) else b
    return {"id": keep["id"], "name": keep.get("canonical_name"),
            "entries": keep.get("entry_count")}


# ===========================================================================
# driver
# ===========================================================================
def build(persons, variants, locations) -> list[dict]:
    props = resolve_places(locations) + resolve_persons(persons, variants)
    props.sort(key=lambda p: (p["type"], _rank(p["confidence"]),
                              [str(x) for x in p["ids"]]))
    return props


def summarize(props) -> dict:
    counts: dict[str, int] = {}
    for p in props:
        counts[f"{p['type']}/{p['confidence']}"] = \
            counts.get(f"{p['type']}/{p['confidence']}", 0) + 1
    return dict(sorted(counts.items()))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.name_resolution", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--persons", required=True)
    ap.add_argument("--variants", required=True)
    ap.add_argument("--locations", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    persons = json.load(open(args.persons, encoding="utf-8"))
    variants = json.load(open(args.variants, encoding="utf-8"))
    locations = json.load(open(args.locations, encoding="utf-8"))

    props = build(persons, variants, locations)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(props, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    summary = summarize(props)
    print(json.dumps({"proposals": len(props), "by_type_confidence": summary},
                     ensure_ascii=False), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
