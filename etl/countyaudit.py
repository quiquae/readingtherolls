"""Measure the county field, and propose a correction wherever it is wrong.

Read-only on the corpus unless asked twice. The audit writes proposals to
data/aalt/county_decisions.csv with status and decided_by, the same contract as
data/aalt/place_decisions.csv, and a human disposes of them:

    python3 -m etl.countyaudit data/rolls_ocr_demo.db          # propose
    python3 -m etl.countyaudit data/rolls_ocr_demo.db --apply --dry-run
    python3 -m etl.countyaudit data/rolls_ocr_demo.db --apply  # carry out

`--apply` acts on nothing but the rows a human has set to status=confirmed.

Five questions, in order:

1. WHAT IS THERE. Every distinct county value, how many places and entries it
   covers, and what it actually is: a historic county (etl.counties), a
   country or region, a modern administrative area, an index abbreviation, or
   a token that means nothing.
2. WHERE IT CAME FROM, AND WHETHER THE VOLUMES AGREE. Which counties the
   printed index gave us and which some other pass did, and for how many
   places the volumes name more than one county between them.
3. WHAT THE BOUNDARIES CAN DRAW. Which counties the polygon file actually
   holds (every dot test is silent for the ones it does not), and which of the
   drawn counties were not shires yet when the rolls were written.
4. WHAT CANNOT BE RIGHT. A place abroad carrying an English shire; a place
   whose county the index contradicts; a place whose dot falls inside a
   different county's boundary; a place abroad whose dot falls in England (the
   Saintes case, where the label was right and the geocode was the lie).
5. WHAT IT SHOULD SAY. Evidence, in the project's order of trust: the printed
   General Indexes first ("Saham, co. Norfolk" is the editors' judgment and
   beats any modern gazetteer), then the historic-county boundaries, then the
   curated foreign-place registry. Where two channels agree the proposal is
   marked confident; where they conflict the row says review and proposes
   nothing, because a guessed shire is worse than an empty field.

The index is silent about abroad, and that silence is the evidence
--------------------------------------------------------------------
The index parser types a headword 'place' only where it read "co. X", so
`entry_type='place'` cannot, by construction, contain a single foreign place:
Bordeaux, Genoa and Avignon are all typed 'person'. No amount of harvesting
that column will ever discover that Bordeaux is in Gascony.

What the index does say about a foreign place is nothing, over and over. An
English place is qualified by its county almost every time it is printed (98%
of the county tokens in this corpus resolve to a shire); a place named across
ten volumes and never once given a county is not shire ground. That is the
general rule this module uses to FIND places abroad, and it needs no list of
foreign names: `index_silence` counts, per headword, how many volumes name it
and how many of those give it a county. Two exclusions keep it honest, both
derived and not listed: a name that is itself a county's printed form is a
shire town, which the index never qualifies (counties.shire_town_of), and a
place whose county the index does name is not in question at all.

Naming WHICH region a silent place belongs to is a different job, and the
machine cannot do it: the index glosses only a handful ("Bruges, Brugge,
Flanders"), and read loosely those glosses put York in England-the-country and
Brill in Zeeland. So the machine proposes the FINDING ("no county is
supportable for this place") and a human writes the region.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict

from etl import counties, geofill
from etl.db import connect as db_connect
from etl.textnorm import fold_name

DECISIONS_CSV = "data/aalt/county_decisions.csv"
FIELDS = ["place", "slug", "entries", "recorded", "proposed", "kind",
          "verdict", "basis", "status", "decided_by", "note"]
DECIDED_BY = "claude-opus-5"

# The index must say a county at least this often, and this consistently, for
# its verdict to stand alone. Place-names repeat across England ('Walton' is
# printed with Norfolk, Bucks and Surrey), so a bare majority is not evidence.
MIN_INDEX_VOTES = 3
MIN_INDEX_SHARE = 0.8
# A dot this far outside its county's drawn edge is not a border village or a
# simplified polygon. Same threshold geofill.validate_counties uses.
EDGE_TOLERANCE_KM = 10.0
# How many VOLUMES must name a place without ever giving it a county before
# that silence counts as evidence. Volumes, not rows: one volume repeating a
# headword in twenty cross-references is one editor's practice, not agreement
# between editors. At five, the residue is almost pure (Bordeaux, Bazas,
# Boulogne, Amiens, Blaye, Beauvais, Wissant, Pons); below three it fills with
# places the index simply happens not to have qualified yet.
MIN_SILENT_VOLUMES = 5

# The editors locate a foreign place by its modern country and department
# ("Avignon, France (Vaucluse)"), which is where it is now, not whose it was.
# Avignon in these rolls is in the county of Provence and after 1348 the
# pope's own; the gloss is still the best evidence we have of the region, and
# the curator is told what kind of evidence it is.
MODERN_GLOSS = ("the index's gloss is modern; check it against the polity of"
                " the period before confirming")

# Region words in an index description are evidence of a foreign place only in
# these shapes. "count of Flanders" and "king of Scotland" are titles held by
# people, not places abroad, and they outnumber the real attributions.
_REGION_SHAPES = (r"[\[\(]\s*{r}\b", r"\bin\s+(?:north\s+|south\s+)?{r}\b",
                  r"^\s*{r}\b", r",\s*{r}\b")


def _region_patterns() -> list[tuple[str, re.Pattern]]:
    """(region name, matcher) for every non-county value the field may hold."""
    out = []
    for name, reg in counties.REGIONS.items():
        if reg.kind == "county" or name == "Papal court":
            continue
        alt = re.escape(name)
        pat = "|".join(s.format(r=alt) for s in _REGION_SHAPES)
        out.append((name, re.compile(pat, re.I | re.M)))
    return out


def index_counties(conn: sqlite3.Connection) -> dict[str, Counter]:
    """place-name fold -> votes per historic county, from the printed indexes.

    The indexes' own abbreviations are expanded by counties.resolve, which is
    why this sees ten times what a literal reading would: 'Linc', 'Line',
    'Lino' and 'Lince' are all Lincolnshire, and 'North' is nothing at all."""
    votes: dict[str, Counter] = defaultdict(Counter)
    rows = conn.execute(
        "SELECT headword, county FROM printed_index WHERE entry_type='place'"
        " AND county IS NOT NULL AND TRIM(county) <> ''").fetchall()
    for head, token in rows:
        name, _basis = counties.resolve(token)
        if name:
            votes[fold_name(head)][name] += 1
    return votes


def index_counties_by_volume(conn: sqlite3.Connection) -> dict[str, Counter]:
    """place-name fold -> county -> how many VOLUMES print that county for it.

    The same harvest as index_counties, counted per volume instead of per
    line, which is the only unit in which "the volumes disagree" is a question
    that can be asked. One volume printing 'Walton, co. Norfolk' in twenty
    cross-references is one editor saying one thing twenty times."""
    seen: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for head, token, vol in conn.execute(
            "SELECT headword, county, volume_ia_id FROM printed_index"
            " WHERE entry_type='place' AND county IS NOT NULL"
            " AND TRIM(county) <> ''"):
        name, _basis = counties.resolve(token)
        if name:
            seen[fold_name(head)][name].add(vol)
    return {f: Counter({c: len(v) for c, v in d.items()})
            for f, d in seen.items()}


def index_silence(conn: sqlite3.Connection) -> dict[str, tuple[int, int]]:
    """place-name fold -> (volumes naming it, volumes giving it a county).

    Read over EVERY index row, whatever the parser typed it, because the thing
    being counted is what the editors did NOT write. A headword the parser
    called 'person' because it carried no "co. X" is exactly the evidence
    wanted here.

    Both halves are counts of volumes, so the answer is agreement between
    editors rather than one editor's habit repeated."""
    named: dict[str, set] = defaultdict(set)
    qualified: dict[str, set] = defaultdict(set)
    for head, token, vol in conn.execute(
            "SELECT headword, county, volume_ia_id FROM printed_index"):
        fold = fold_name(head)
        if not fold:
            continue
        named[fold].add(vol)
        if token and token.strip() and counties.resolve(token)[0]:
            qualified[fold].add(vol)
    return {f: (len(v), len(qualified.get(f, ()))) for f, v in named.items()}


def spellings_the_editors_join(conn: sqlite3.Connection) -> dict[str, set]:
    """variant fold -> the headword folds the editors print it under.

    The index's own "Rayleigh, Raylegh" equivalences, which is how a medieval
    spelling reaches the modern headword that carries the county. Used ONLY to
    withhold a claim, never to make one: read as an authority it maps London
    to Yorkshire and Rome to Somerset (the parser's variant extraction is not
    clean enough to be a place authority), but as a veto its errors can only
    ever cost us a finding, which is the safe direction. Same asymmetry as
    geofill's 'distinct' place decisions."""
    out: dict[str, set] = defaultdict(set)
    for canon, var in conn.execute(
            "SELECT canonical, variant FROM printed_index_variants"
            " WHERE kind='place'"):
        out[fold_name(var)].add(fold_name(canon))
    return out


def not_shire_ground(silence: dict, joined: dict, name: str) -> tuple[bool, str]:
    """Does the index's silence say this place sat in no shire? -> (yes, why).

    The reason is returned whether the answer is yes or no, because a caller
    writing a proposal has to be able to print the evidence against it."""
    fold = fold_name(name)
    named, qualified = silence.get(fold, (0, 0))
    town = counties.shire_town_of(name)
    if town:
        return False, f"the name is the printed form of co. {town}"
    if qualified:
        return False, f"the index gives it a county in {qualified} volume(s)"
    under = [h for h in joined.get(fold, ()) if silence.get(h, (0, 0))[1]]
    if under:
        # 'Raylegh' is silent because the editors file it under 'Rayleigh',
        # and it is 'Rayleigh' that carries co. Essex.
        return False, ("the editors print this spelling under a headword that"
                       " does carry a county")
    if named < MIN_SILENT_VOLUMES:
        return False, (f"the index names it in only {named} volume(s),"
                       " too few for silence to mean anything")
    return True, (f"{named} volumes name this place and not one of them gives"
                  " it a county")


def index_regions(conn: sqlite3.Connection) -> dict[str, Counter]:
    """place-name fold -> votes per country/region, from index descriptions.

    The editors bracket a foreign place with where it is ('Bourg (Burgo)
    [Gascony]', 'Genoa, Janua [Italy]', 'Durdraght [Holland'). That is the
    same authority as the county note, in the one column they had for it."""
    pats = _region_patterns()
    votes: dict[str, Counter] = defaultdict(Counter)
    for head, desc in conn.execute(
            "SELECT headword, description FROM printed_index"
            " WHERE description IS NOT NULL AND description <> ''"):
        for name, pat in pats:
            if pat.search(desc):
                votes[fold_name(head)][name] += 1
    return votes


def _index_verdict(votes: Counter | None) -> tuple[str | None, str]:
    """The index's answer for one place, or None with the reason it abstains."""
    if not votes:
        return None, "index-silent"
    top, n = votes.most_common(1)[0]
    total = sum(votes.values())
    if n >= MIN_INDEX_VOTES and n / total >= MIN_INDEX_SHARE:
        return top, f"printed-index {n}/{total}"
    return None, f"index-split {n}/{total} for {top}"


def _plurality(votes: Counter | None) -> str | None:
    """The county the index names most often, however thin the margin. Below
    the confidence bar this is not an answer, but it is still a witness, and a
    witness that contradicts the map has to be heard before anything is
    applied."""
    return votes.most_common(1)[0][0] if votes else None


def _loose_region(votes: Counter | None, share: float = 0.7) -> str | None:
    """The region the index glosses a place with, on a low bar. Only safe once
    something else has established that the place is abroad."""
    if not votes:
        return None
    top, n = votes.most_common(1)[0]
    return top if n / sum(votes.values()) >= share else None


def _contested(votes: Counter | None) -> str | None:
    """Realms the index cannot choose between for this place, or None.

    Berwick-on-Tweed is printed 'co. Berwick' twice and 'co. Northumberland'
    once, which is not an OCR problem: the town changed hands thirteen times
    and the editors were reading different volumes. No expansion of the label
    is safe while that is true."""
    if not votes:
        return None
    total = sum(votes.values())
    realms = {counties.realm_of(c) for c, n in votes.items()
              if n / total >= 0.2 and counties.realm_of(c)}
    return ", ".join(sorted(realms)) if len(realms) > 1 else None


def canonical_label(label: str | None) -> tuple[str | None, str]:
    """What a stored county value really names -> (canonical name, how).

    Three layers, narrowest first: the shared vocabulary itself, then
    geofill's policy map for modern administrative areas, then the printed
    forms (so 'Salop' and 'Yor' reach their shire). `how` names the layer, and
    'unknown' means the value is not a place-label we can account for."""
    text = (label or "").strip()
    if not text:
        return None, "empty"
    reg = counties.classify(text)
    if reg:
        return reg.name, "vocabulary"
    policy = counties.classify(geofill.normalize_county(text))
    if policy:
        return policy.name, "modern-label"
    name, basis = counties.resolve(text)
    if name:
        return name, f"printed-form ({basis})"
    return None, "unknown"


def foreign_region_of(name: str) -> str | None:
    """The curated registry's region for a place name, if it has one."""
    return geofill.FOREIGN_REGION.get(re.sub(r"[^a-z]", "", (name or "").lower()))


def _containing(polys: dict, lat, lon) -> str | None:
    if lat is None or lon is None:
        return None
    return next((n for n, g in polys.items() if geofill._in_geom(lon, lat, g)),
                None)


def measure(conn: sqlite3.Connection, geojson: str | None = None) -> dict:
    """The numbers, before any opinion about them."""
    polys = geofill._load_polygons(geojson) if geojson and os.path.exists(geojson) else {}
    locs = conn.execute(
        "SELECT id, slug, canonical_name, county, county_source, latitude,"
        " longitude, geocoding_source, entry_count FROM locations").fetchall()
    idx_c = index_counties(conn)
    idx_r = index_regions(conn)
    idx_v = index_counties_by_volume(conn)
    silence = index_silence(conn)
    joined = spellings_the_editors_join(conn)

    by_label: dict[str, dict] = {}
    for r in locs:
        label = (r["county"] or "").strip()
        b = by_label.setdefault(label, {"places": 0, "entries": 0})
        b["places"] += 1
        b["entries"] += r["entry_count"] or 0
    for label, b in by_label.items():
        canon, how = canonical_label(label)
        b["canonical"], b["how"] = canon, how
        b["kind"] = counties.kind_of(canon) if canon else ""
        b["realm"] = counties.realm_of(canon) if canon else ""

    # One verdict per place, worst first: a place whose label is unreadable is
    # not also reported for having a dubious dot. Rerun after the label rows
    # are disposed of and the next layer surfaces.
    problems: dict[str, list] = defaultdict(list)
    anachronisms: list[dict] = []
    for r in locs:
        label = (r["county"] or "").strip()
        canon, how = canonical_label(label)
        lat, lon = r["latitude"], r["longitude"]
        # The registry answers first, but 'Papal court' is not a territory, so
        # for those places the index's own gloss is the only real answer.
        cand = [foreign_region_of(r["canonical_name"]),
                _index_verdict(idx_r.get(fold_name(r["canonical_name"])))[0]]
        region = next((x for x in cand if x and counties.kind_of(x) != "institution"),
                      next((x for x in cand if x), None))
        idx, why_idx = _index_verdict(idx_c.get(fold_name(r["canonical_name"])))
        silent, why_silent = not_shire_ground(silence, joined,
                                              r["canonical_name"])
        row = {"loc": r, "canonical": canon, "how": how, "region": region,
               "in_poly": _containing(polys, lat, lon), "index": idx,
               "why_index": why_idx, "silent": silent, "why_silent": why_silent}
        kind = counties.kind_of(canon)
        # A county the editors project backwards is a caveat on a place, not a
        # defect in it, so it is collected apart and never spends the one
        # verdict the place gets below.
        when, why_when = counties.shire_ground(canon)
        if when in ("part", "after"):
            anachronisms.append({**row, "when": when, "why_when": why_when})
        if not label:
            problems["missing"].append(row)
        elif canon is None:
            problems["unrecognised-label"].append(row)
        elif kind == "institution":
            problems["not-a-territory"].append(row)
        elif kind == "county" and region and _clash(canon, region):
            # Stirling under Stirlingshire is right; the registry saying
            # "Scotland" and the field saying a Scottish shire agree. Only a
            # county from the WRONG realm is the Bordeaux-in-Hampshire error.
            problems["county-from-wrong-realm"].append(row)
        elif kind == "county" and silent:
            # The general form of the same error, found without a list of
            # foreign names: the editors never put this place in any shire.
            problems["not-shire-ground"].append(row)
        elif how != "vocabulary":
            problems["label-needs-expanding"].append(row)
        elif kind == "county" and idx and idx != canon:
            # The index is the authority, and it names a different shire. That
            # is either a wrong label or one row holding two places; the
            # proposal stage decides which, and says so.
            problems["county-refuted-by-index"].append(row)
        elif kind != "county" and row["in_poly"] and _clash(row["in_poly"], canon):
            # the label says abroad, the dot says England: the label has the
            # better provenance, so the dot is what is wrong
            problems["label-abroad-dot-in-england"].append(row)
        elif kind != "county" and row["in_poly"]:
            problems["country-label-could-be-county"].append(row)
        elif kind == "county" and lat is not None and canon in polys \
                and not geofill._in_geom(lon, lat, polys[canon]):
            km = geofill._km_to_geom(lat, lon, polys[canon])
            if km > EDGE_TOLERANCE_KM:
                row["km_out"] = km
                problems["dot-outside-county"].append(row)
    return {"locations": locs, "by_label": by_label, "problems": problems,
            "idx_counties": idx_c, "idx_regions": idx_r, "polys": polys,
            "idx_volumes": idx_v, "silence": silence,
            "anachronisms": anachronisms}


def _clash(a: str | None, b: str | None) -> bool:
    """Do two labels put a place in different realms? Unknown realms never
    clash: silence is not disagreement."""
    ra, rb = counties.realm_of(a), counties.realm_of(b)
    return bool(ra) and bool(rb) and ra != rb


def _note(*parts: str) -> str:
    return "; ".join(p for p in parts if p)


def _group(rows: list[dict], key: str) -> dict:
    out: dict = defaultdict(list)
    for r in rows:
        out[r[key]].append(r)
    return out


def propose(m: dict) -> list[dict]:
    """One proposal row per place whose county is wrong or missing.

    Never invents: a row either cites a channel that named the county, or it
    carries verdict 'review' and proposes nothing."""
    idx_c, idx_r, polys = m["idx_counties"], m["idx_regions"], m["polys"]
    out: list[dict] = []

    def add(r, proposed, verdict, basis, note):
        loc = r["loc"]
        out.append({"place": loc["canonical_name"], "slug": loc["slug"],
                    "entries": loc["entry_count"] or 0,
                    "recorded": (loc["county"] or ""), "proposed": proposed or "",
                    "kind": counties.kind_of(proposed) if proposed else "",
                    "verdict": verdict, "basis": basis, "status": "proposed",
                    "decided_by": DECIDED_BY, "note": note})

    P = m["problems"]

    for r in P["missing"]:
        loc = r["loc"]
        votes = idx_c.get(fold_name(loc["canonical_name"]))
        idx, why = _index_verdict(votes)
        plur, poly, region = _plurality(votes), r["in_poly"], r["region"]
        if r["silent"] and not idx:
            # The dot is the only thing offering a county, and the editors
            # have refused to give this place one across many volumes. A dot
            # from a British gazetteer is not evidence that a place is in
            # Britain; it is evidence that a British name resembled it.
            add(r, None, "review", "index-silent-across-volumes",
                _note(r["why_silent"],
                      f"the dot falls inside {poly}" if poly else "it has no dot",
                      f"geocode source {loc['geocoding_source']}",
                      "a county cannot be proposed; a human names the region"))
        elif idx and region and _clash(idx, region):
            add(r, None, "review", "conflict",
                _note(f"index says co. {idx}", f"but the place reads as {region}",
                      "two authorities in different realms"))
        elif plur and poly and plur != poly:
            # The Rothwell class: one location row is really several places of
            # the same name, so the editors' plurality and the geocoder's dot
            # point at different shires. Splitting the row is the real fix and
            # it is not a county decision.
            add(r, None, "review", "conflict",
                _note(f"index leans {plur} ({why})", f"dot falls in {poly}",
                      "likely two places sharing one name and one row"))
        elif idx:
            basis = "printed-index+boundary" if poly == idx else "printed-index"
            add(r, idx, "set-county", basis,
                _note(why, f"dot falls in {poly}" if poly else
                      "no coordinates to corroborate"))
        elif plur and poly == plur:
            add(r, poly, "set-county", "boundary+index-plurality",
                _note(f"dot falls inside {poly}",
                      f"{why}, which points the same way"))
        elif poly and geofill.geocode_identifies_a_place(loc["geocoding_source"]):
            add(r, poly, "set-county", "boundary",
                _note(f"dot falls inside {poly}", why,
                      f"geocode source {loc['geocoding_source']}"))
        elif poly:
            # Nothing but a dot, and the dot is only a name match. This is the
            # class that put 'Rhuddlan in Camp' in Yorkshire.
            add(r, None, "review", "boundary-from-a-name-match",
                _note(f"dot falls inside {poly}", why,
                      f"but geocode source {loc['geocoding_source']} matched a"
                      " name, not a place, and no other channel agrees"))
        elif region:
            add(r, region, "set-region", _region_basis(r, idx_r),
                _note("the place is not in England, so it has no shire",
                      "a county here would be a category error", MODERN_GLOSS))
        # else: nothing to say. Counted in the report, not written as a row.

    for r in P["unrecognised-label"]:
        add(r, None, "review", "label-unknown",
            _note(f"county field holds {r['loc']['county']!r}",
                  "which is neither a historic county nor a region we know,"
                  " and no printed form of any county reaches it"))

    for r in P["label-needs-expanding"]:
        split = _contested(idx_c.get(fold_name(r["loc"]["canonical_name"])))
        if split:
            add(r, None, "review", "contested-realm",
                _note(f"{r['loc']['county']!r} would expand to {r['canonical']}",
                      f"but the indexes put this place in {split}",
                      "the label cannot be expanded until that is settled"))
        else:
            add(r, r["canonical"],
                "set-county" if counties.is_county(r["canonical"]) else "set-region",
                r["how"],
                _note(f"{r['loc']['county']!r} is not the name of a county",
                      f"it reaches {r['canonical']} by {r['how']}"))

    for r in P["county-from-wrong-realm"]:
        add(r, r["region"], "set-region", _region_basis(r, idx_r),
            _note(f"{r['loc']['canonical_name']} reads as {r['region']}",
                  f"but the field says {r['loc']['county']},"
                  f" a county of {counties.realm_of(r['canonical'])}",
                  "a county is a category error for a place abroad"))
        if r["in_poly"] and _clash(r["in_poly"], r["region"]):
            # The county came from a gazetteer that matched the name to an
            # English village, so the dot is that village. Correcting the
            # label alone would leave Rome on the map in Somerset.
            add(r, None, "drop-coordinates", "boundary-contradicts-region",
                _note(f"the same match put the dot inside {r['in_poly']}",
                      f"which is not in {r['region']}",
                      f"geocode source {r['loc']['geocoding_source']}"))

    for r in P["not-shire-ground"]:
        # Two authorities, and the field agrees with neither: the editors put
        # this place in no shire at all, so whatever named the county was not
        # the index. Where the registry or a gloss knows the region, offer it;
        # otherwise say only what is certain, which is that the county is
        # unsupported.
        if r["region"]:
            add(r, r["region"], "set-region", _region_basis(r, idx_r),
                _note(r["why_silent"],
                      f"the field says {r['loc']['county']},"
                      " a shire the editors never gave it",
                      f"the place reads as {r['region']}", MODERN_GLOSS))
        else:
            add(r, None, "review", "index-silent-across-volumes",
                _note(r["why_silent"],
                      f"the field says {r['loc']['county']},"
                      " a shire the editors never gave it",
                      f"the dot falls in {r['in_poly']}" if r["in_poly"]
                      else "it has no dot",
                      "no channel names a region, so a human must"))
        if r["in_poly"] and counties.is_county(r["canonical"]):
            add(r, None, "drop-coordinates", "index-silent-across-volumes",
                _note(f"the dot sits inside {r['in_poly']}",
                      "which is the county the editors never give this place",
                      f"geocode source {r['loc']['geocoding_source']}",
                      "the gazetteer matched a British name, not this place"))

    for r in P["county-refuted-by-index"]:
        loc, idx, poly = r["loc"], r["index"], r["in_poly"]
        votes = idx_c.get(fold_name(loc["canonical_name"]))
        for_field = (votes or {}).get(r["canonical"], 0)
        if for_field:
            # The editors print BOTH shires for this name. One row is standing
            # in for two places, and splitting it is a place decision, not a
            # county one: county_decisions cannot express "there are two
            # Rothwells", so it must not pretend to.
            add(r, None, "review", "index-names-both",
                _note(f"the index says {idx} ({r['why_index']})",
                      f"but also {r['canonical']} {for_field} time(s)",
                      "one row is probably two places of the same name"))
        else:
            # The dot agreeing with the field is NOT a second witness: one
            # gazetteer match produced both, so they can only ever agree with
            # each other. Against them stand the editors, in every volume that
            # names the place, and the index outranks a modern gazetteer.
            add(r, idx, "set-county",
                "printed-index+boundary" if poly == idx else "printed-index",
                _note(r["why_index"],
                      f"the field says {r['canonical']},"
                      " which the index never says for this place",
                      f"the dot falls in {poly}, which is the field's county"
                      " and came from the same match" if poly == r["canonical"]
                      else f"the dot falls in {poly}" if poly
                      else "no coordinates to corroborate"))
            km = (geofill._km_to_geom(loc["latitude"], loc["longitude"],
                                      polys[idx])
                  if loc["latitude"] is not None and idx in polys else None)
            if km is not None and km > EDGE_TOLERANCE_KM:
                add(r, None, "drop-coordinates", "printed-index+boundary",
                    _note(f"the dot is {km:.0f} km from {idx}",
                          "too far to be a border village or an exclave, so"
                          " the gazetteer matched a different place",
                          f"geocode source {loc['geocoding_source']}"))
            elif km is not None:
                # Blockley is 3.4 km outside Worcestershire because it WAS a
                # detached part of it until 1931, and the boundary file draws
                # Worcestershire as one piece. The dot is right; only the
                # county field was wrong.
                add(r, None, "review", "boundary-file-has-no-exclaves",
                    _note(f"the dot is only {km:.0f} km from {idx}",
                          "so this is a border place, an exclave, or ground"
                          " that has changed county since",
                          "the dot is kept; a human should say which"))

    for r in P["not-a-territory"]:
        # The registry has already established that these places are abroad,
        # so the index only has to say WHICH region, and a two-row gloss
        # ("Avignon, France (Vaucluse)") is enough for that. It would not be
        # enough to accuse a place of being abroad in the first place: read
        # that loosely, the descriptions put London in Scotland and Bath in
        # Ireland.
        region = _loose_region(idx_r.get(fold_name(r["loc"]["canonical_name"])))
        add(r, region, "set-region" if region else "review",
            "index-description" if region else "no-region-evidence",
            _note("'Papal court' is where the pope was, not a territory",
                  f"the index glosses this place {region}" if region else
                  "no channel names a region for this place",
                  MODERN_GLOSS if region else ""))

    for r in P["label-abroad-dot-in-england"]:
        add(r, None, "drop-coordinates", "boundary-contradicts-label",
            _note(f"the field says {r['loc']['county']}",
                  f"but the coordinates fall inside {r['in_poly']}",
                  f"geocode source {r['loc']['geocoding_source']}",
                  "the label has the better provenance, so the dot is the error"))

    for r in P["country-label-could-be-county"]:
        add(r, r["in_poly"], "set-county", "boundary",
            _note(f"the field says {r['loc']['county']}, which is a country",
                  f"the dot falls inside {r['in_poly']}, which is its county",
                  "a shire is the more precise true answer"))

    for r in P["dot-outside-county"]:
        loc = r["loc"]
        idx, why = _index_verdict(idx_c.get(fold_name(loc["canonical_name"])))
        km = f"{r['km_out']:.0f} km outside {r['canonical']}"
        if idx and idx == r["canonical"]:
            add(r, None, "drop-coordinates", "printed-index+boundary",
                _note(f"the index and the field agree on {r['canonical']}",
                      km, "so the dot is the error, not the county"))
        elif r["in_poly"] and idx == r["in_poly"]:
            add(r, r["in_poly"], "set-county", "printed-index+boundary",
                _note(km, f"the index also says {idx}"))
        else:
            add(r, None, "review", "unresolved-conflict",
                _note(km, f"dot falls in {r['in_poly'] or 'no county'}", why))
    return out


def _region_basis(r: dict, idx_r: dict) -> str:
    fold = fold_name(r["loc"]["canonical_name"])
    curated = foreign_region_of(r["loc"]["canonical_name"])
    if idx_r.get(fold) and curated:
        return "index-description+registry"
    return "index-description" if idx_r.get(fold) else "foreign-place-registry"


def write_decisions(rows: list[dict], path: str) -> int:
    """Rewrite the proposals file, keeping every human verdict already in it.

    A curator's decision outlives any rerun: rows whose status is no longer
    'proposed', and rows attributed to anyone but this pass, are preserved
    exactly and are never re-proposed."""
    kept: list[dict] = []
    seen: set[tuple[str, str]] = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            for old in csv.DictReader(f):
                human = ((old.get("status") or "proposed").strip() != "proposed"
                         or (old.get("decided_by") or "") != DECIDED_BY)
                if human:
                    kept.append(old)
                    seen.add((old.get("slug", ""), old.get("verdict", "")))
    fresh = [r for r in rows if (r["slug"], r["verdict"]) not in seen]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in kept + sorted(fresh, key=lambda x: (-int(x["entries"] or 0),
                                                     x["place"])):
            w.writerow({k: r.get(k, "") for k in FIELDS})
    return len(fresh)


def apply_decisions(conn: sqlite3.Connection, path: str = DECISIONS_CSV,
                    write: bool = False) -> dict:
    """Carry out the decisions A HUMAN CONFIRMED. Nothing else, ever.

    Until now county_decisions.csv had no applier at all, so a confirmed row
    was one person's instruction to another. This closes that loop under the
    project's standing rule: the machine proposes at status='proposed', which
    this function ignores, and only a row a human has set to 'confirmed' does
    anything. A 'review' row is not an instruction and never acts.

    Three refusals, because a decision is about a state of the world that may
    have moved since it was written:

    * the place must still be there, found by slug, which is stable;
    * its county must still be the one the row recorded, or the row was
      answering a question nobody is asking any more;
    * a proposed county must be in the shared vocabulary, so a typo in the
      spreadsheet cannot invent a shire.

    `write` is off by default: the caller sees the plan before the database
    changes."""
    plan: dict[str, list] = defaultdict(list)
    if not os.path.exists(path):
        return plan
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        status = (row.get("status") or "proposed").strip().lower()
        verdict = (row.get("verdict") or "").strip()
        if status != "confirmed" or verdict == "review":
            plan["not confirmed by a human, so left alone"].append(row)
            continue
        loc = conn.execute(
            "SELECT id, canonical_name, county, latitude FROM locations"
            " WHERE slug=?", ((row.get("slug") or "").strip(),)).fetchone()
        if loc is None:
            plan["refused: no place with that slug"].append(row)
            continue
        if (loc["county"] or "").strip() != (row.get("recorded") or "").strip():
            plan["refused: the county has changed since the row was written"
                 ].append(row)
            continue
        proposed = (row.get("proposed") or "").strip()
        if verdict in ("set-county", "set-region"):
            if not counties.classify(proposed):
                plan["refused: proposes something the vocabulary does not know"
                     ].append(row)
                continue
            plan["set the county"].append(row)
            if write:
                conn.execute(
                    "UPDATE locations SET county=?, county_source=? WHERE id=?",
                    (proposed, f"confirmed: {row.get('basis') or 'decision'}",
                     loc["id"]))
        elif verdict == "drop-coordinates":
            if loc["latitude"] is None:
                plan["refused: the dot is already gone"].append(row)
                continue
            plan["dropped the coordinates"].append(row)
            if write:
                conn.execute(
                    "UPDATE locations SET latitude=NULL, longitude=NULL,"
                    " geocoding_source='dropped_county_decision',"
                    " geocoding_confidence=NULL WHERE id=?", (loc["id"],))
        else:
            plan[f"refused: no rule for verdict {verdict!r}"].append(row)
    if write:
        conn.commit()
    return plan


def report(m: dict, rows: list[dict], out=sys.stdout) -> None:
    """The numbers, printed. Counts of places and of entries both: a wrong
    county on Westminster is not the same size of problem as a wrong county on
    a hapax."""
    p = lambda s="": print(s, file=out)
    locs = m["locations"]
    total_e = sum(r["entry_count"] or 0 for r in locs)
    top = max(locs, key=lambda r: r["entry_count"] or 0)
    p(f"COUNTY AUDIT: {len(locs):,} places, {total_e:,} entries "
      f"(locations.entry_count, the figure the site quotes)")
    p(f"   {top['canonical_name']} alone is {top['entry_count']:,} of them"
      f" ({(top['entry_count'] or 0) / max(total_e, 1):.0%}), so read every"
      " entry count below")
    p("   as 'how much of the site this touches', not 'how much history'.")
    p()

    p("1. WHAT THE COUNTY FIELD HOLDS")
    buckets: dict[str, dict] = defaultdict(lambda: {"labels": 0, "places": 0,
                                                    "entries": 0})
    for label, b in m["by_label"].items():
        if not label:
            key = "no county at all"
        elif b["how"] == "vocabulary" and b["kind"] == "county":
            key = f"historic county of {b['realm']}"
        elif b["how"] == "vocabulary":
            key = f"{b['kind']} (correct for a place abroad, not for one in England)"
        elif b["how"] == "modern-label":
            key = "modern administrative area, not a historic county"
        elif b["how"].startswith("printed-form"):
            key = "an index abbreviation or a scan misreading, not a county name"
        else:
            key = "not a place-label we can account for"
        t = buckets[key]
        t["labels"] += 1
        t["places"] += b["places"]
        t["entries"] += b["entries"]
    p(f"   {len(m['by_label'])} distinct values in use:")
    for key, t in sorted(buckets.items(), key=lambda kv: -kv[1]["places"]):
        p(f"   {t['labels']:4d} values  {t['places']:5d} places"
          f"  {t['entries']:8,d} entries   {key}")
    p()
    p("   Values that are not historic counties, in full:")
    for label, b in sorted(m["by_label"].items(),
                           key=lambda kv: -kv[1]["places"]):
        if not label or (b["how"] == "vocabulary" and b["kind"] == "county"):
            continue
        says = (f"-> {b['canonical']} ({b['how']})" if b["canonical"]
                else "-> nothing we recognise")
        p(f"     {label:34s} {b['places']:4d} places {b['entries']:7,d} entries"
          f"  {says}")
    p()
    p("   Coverage of the historic counties. Read it knowing what these places"
      " are: the")
    p("   gazetteer is where entries were ISSUED, so it is overwhelmingly"
      " English, and a")
    p("   county with no place is usually one the crown never dated a writ"
      " from rather")
    p("   than a missing label. The index column is what the editors could"
      " tell us.")
    in_use = {b["canonical"] for b in m["by_label"].values() if b["canonical"]}
    in_index = {c for votes in m["idx_counties"].values() for c in votes}
    for realm, table in (("England", counties.ENGLAND), ("Wales", counties.WALES),
                         ("Scotland", counties.SCOTLAND),
                         ("Ireland", counties.IRELAND)):
        held = [n for n in table if n in in_use]
        printed = [n for n in table if n in in_index]
        p(f"     {realm:9s} {len(held):2d}/{len(table):2d} reachable from the"
          f" county field (abbreviations expanded),"
          f" {len(printed):2d}/{len(table):2d} named by the printed indexes")
    p()

    p("2. WHERE THE COUNTY CAME FROM, AND WHETHER THE VOLUMES AGREE")
    held = [r for r in locs if (r["county"] or "").strip()]
    p(f"   {len(held)} of {len(locs)} places carry a county"
      f" ({sum(r['entry_count'] or 0 for r in held):,} entries).")
    src = Counter((r["county_source"] or "not recorded") for r in held)
    for name, n in src.most_common():
        p(f"     {n:5d} places   county_source = {name}")
    p("   'not recorded' is not a synonym for 'guessed': it is every pass that"
      " wrote a county")
    p("   before the column existed. The index can still be asked about them,"
      " and is, below.")
    p()
    byvol = m["idx_volumes"]
    ours = [r for r in locs if fold_name(r["canonical_name"]) in byvol]
    agree = split = 0
    worst: list = []
    for r in ours:
        v = byvol[fold_name(r["canonical_name"])]
        if len(v) == 1:
            agree += 1
            continue
        split += 1
        top, n = v.most_common(1)[0]
        worst.append((sum(v.values()), r, v))
    p(f"   the printed indexes name a county for {len(ours)} of our places:")
    p(f"     {agree:5d} places   every volume that qualifies the name gives the"
      " SAME county")
    p(f"     {split:5d} places   the volumes give more than one county for the"
      " name")
    p("   A split is not necessarily an error. 'Walton' is a real place in"
      " Norfolk AND in")
    p("   Buckinghamshire, so the volumes are right and our single row for the"
      " name is the")
    p("   thing that is wrong. Splitting one row into two places is a place"
      " decision, not")
    p("   a county one, so this audit reports those and proposes nothing for"
      " them.")
    worst.sort(key=lambda x: -x[0])
    for _tot, r, v in worst[:8]:
        parts = ", ".join(f"{c} in {n}" for c, n in v.most_common(4))
        p(f"     {r['canonical_name'][:22]:22s} field={str(r['county'])[:14]:14s}"
          f" volumes say {parts}")
    p()

    p("3. WHAT THE BOUNDARY FILE CAN HONESTLY DRAW")
    polys = m["polys"]
    for realm, table in (("England", counties.ENGLAND), ("Wales", counties.WALES),
                         ("Scotland", counties.SCOTLAND),
                         ("Ireland", counties.IRELAND)):
        miss = [n for n in table if n not in polys]
        p(f"     {realm:9s} {len(table) - len(miss):2d}/{len(table):2d} counties"
          f" drawn" + (f"; NOT drawn: {', '.join(miss[:6])}"
                       f"{' and %d more' % (len(miss) - 6) if len(miss) > 6 else ''}"
                       if miss else ""))
    p("   Every dot test in this audit is silent for a county with no polygon,"
      " so a")
    p("   wrong county in Scotland or Ireland cannot be caught that way at all.")
    p()
    an = m["anachronisms"]
    if an:
        p("   And these counties are IN USE in the county field although they"
          " were not shires")
        p("   for all of the period. Nothing here is a data error: it is what"
          " the editors")
        p("   printed, and the audit says so rather than letting a map imply"
          " otherwise.")
        # Grouped by the reason, not the county, because one Act made five
        # shires and printing its wording five times reads like five findings.
        for why, group in sorted(_group(an, "why_when").items(),
                                 key=lambda kv: -len(kv[1])):
            named = sorted({r["canonical"] for r in group})
            ent = sum(r["loc"]["entry_count"] or 0 for r in group)
            p(f"     {len(group)} places, {ent:,} entries: "
              + ", ".join(named))
            p(f"       {why}")
    p()

    p("4. WHAT CANNOT BE RIGHT")
    P = m["problems"]
    def sz(k):
        rs = P[k]
        return len(rs), sum(r["loc"]["entry_count"] or 0 for r in rs)
    for key, label in (
            ("county-from-wrong-realm",
             "places abroad carrying a county of another realm"),
            ("not-shire-ground",
             "places carrying a shire the editors never once give them"),
            ("county-refuted-by-index",
             "places whose county the printed index contradicts"),
            ("label-abroad-dot-in-england",
             "places abroad whose coordinates land inside an English county"),
            ("dot-outside-county",
             f"places whose dot is >{EDGE_TOLERANCE_KM:.0f} km outside its"
             " stated county"),
            ("not-a-territory", "places filed under an institution, not a place"),
            ("unrecognised-label", "places whose county value names nothing"),
            ("label-needs-expanding",
             "places whose county value is an abbreviation, a misreading or a"
             " modern authority"),
            ("country-label-could-be-county",
             "places under a country label whose shire the boundaries name"),
            ("missing", "places with no county at all")):
        n, e = sz(key)
        p(f"   {n:5d} places {e:8,d} entries   {label}")
    p()
    for key, title in (("county-from-wrong-realm", "abroad, county of another realm"),
                       ("not-shire-ground",
                        "shire the editors never give (the general rule, no list"
                        " of foreign names)"),
                       ("label-abroad-dot-in-england", "abroad, English dot")):
        if not P[key]:
            continue
        p(f"   {title}, worst first:")
        for r in sorted(P[key], key=lambda x: -(x["loc"]["entry_count"] or 0))[:12]:
            loc = r["loc"]
            where = r["in_poly"] or "no polygon"
            p(f"     {loc['canonical_name'][:28]:28s} {loc['entry_count']:6d} entries"
              f"  field={str(loc['county'])[:14]:14s} region={r['region']}"
              f"  dot in {where}")
        p()
    if P["county-refuted-by-index"]:
        p("   the index contradicts the county field, worst first:")
        for r in sorted(P["county-refuted-by-index"],
                        key=lambda x: -(x["loc"]["entry_count"] or 0))[:12]:
            loc = r["loc"]
            p(f"     {loc['canonical_name'][:28]:28s} {loc['entry_count']:6d} entries"
              f"  field={str(loc['county'])[:16]:16s} index={r['index']}"
              f"  ({r['why_index']})")
        p()

    p("5. WHAT THE EVIDENCE CAN SETTLE")
    idx_c = m["idx_counties"]
    miss = P["missing"]
    have = [r for r in miss if idx_c.get(fold_name(r["loc"]["canonical_name"]))]
    settled = [r for r in have
               if _index_verdict(idx_c.get(fold_name(r["loc"]["canonical_name"])))[0]]
    p(f"   printed index carries a county for {len(have)} of the {len(miss)}"
      f" county-less places; {len(settled)} of them clear the"
      f" {MIN_INDEX_VOTES}-vote / {MIN_INDEX_SHARE:.0%} bar")
    p(f"   {len([r for r in miss if r['in_poly']])} county-less places have a dot"
      " inside a historic county polygon")
    p(f"   {len([r for r in miss if r['region']])} county-less places are abroad"
      " (registry or index description)")
    silent = [r for r in miss if not idx_c.get(fold_name(r["loc"]["canonical_name"]))
              and not r["in_poly"] and not r["region"]]
    p(f"   {len(silent)} county-less places have NO evidence in any channel"
      f" ({sum(r['loc']['entry_count'] or 0 for r in silent):,} entries):"
      " no proposal is made for them")
    p()
    v = Counter(r["verdict"] for r in rows)
    b = Counter(r["basis"] for r in rows)
    p(f"   {len(rows)} proposals: " + ", ".join(f"{k} {n}" for k, n in v.most_common()))
    p("   by evidence: " + ", ".join(f"{k} {n}" for k, n in b.most_common()))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.countyaudit",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("db")
    ap.add_argument("--geojson",
                    default="web/static/geo/historic_counties.geojson")
    ap.add_argument("--out", default=DECISIONS_CSV)
    ap.add_argument("--no-write", action="store_true",
                    help="measure and report only; touch no file")
    ap.add_argument("--apply", action="store_true",
                    help="carry out the rows a human set to status=confirmed"
                         " (opens the database for writing)")
    ap.add_argument("--dry-run", action="store_true",
                    help="with --apply, print the plan and change nothing")
    args = ap.parse_args(argv)
    if args.apply:
        conn = db_connect(args.db, readonly=bool(args.dry_run))
        try:
            plan = apply_decisions(conn, args.out, write=not args.dry_run)
            verb = "would" if args.dry_run else "did"
            for what, rs in sorted(plan.items(), key=lambda kv: -len(kv[1])):
                print(f"   {len(rs):5d}  {verb}: {what}")
                for r in rs[:8] if what.startswith("refused") else []:
                    print(f"          {r['place']}: {r['verdict']}"
                          f" -> {r['proposed'] or '(nothing)'}")
        finally:
            conn.close()
        return 0
    conn = db_connect(args.db, readonly=True)
    try:
        m = measure(conn, args.geojson)
        rows = propose(m)
        report(m, rows)
        if not args.no_write:
            n = write_decisions(rows, args.out)
            print(f"\n   wrote {n} new proposals -> {args.out}"
                  " (status=proposed; nothing in the corpus was changed)")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
