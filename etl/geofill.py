"""Backfill location geocodes and counties from gazetteers and the indexes.

The OS gazetteer CSV covers only ~550 names and misses the most-used dating
places (Tower of London, the Scottish burghs, royal manors like Kennington
and Eltham). Three additive passes over an existing database:

A. **Curated supplement** (``data/gazetteer_supplement.csv``): hand-checked
   WGS84 coordinates for high-traffic places; only fills rows that have no
   coordinates yet (``geocoding_source`` becomes ``manual``).
B. **Index cross-references**: an ungeocoded spelling inherits coordinates
   from its cross-referenced target when that target is geocoded
   ("Salopbirs. See Shrewsbury." -> Shrewsbury's coordinates, source
   ``index_xref``, reduced confidence).
C. **County backfill**: the printed indexes qualify places with their county
   ("Saham, co. Norfolk"). Harvest those pairs and fill empty ``county``
   fields when the indexes agree on a single county for the name.

Usage:
    python -m etl.geofill data/rolls.db [--supplement data/gazetteer_supplement.csv]
                                        [--indexes REF/indexes] [--quiet]

Safe on the live database: UPDATE-only, never overwrites existing data.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sqlite3

from etl.db import connect as db_connect
import sys
from collections import Counter, defaultdict

from . import counties
from .io import ACTIONABLE
from .locations import location_match_key

_WS_RE = re.compile(r"\s+")

# "Saham , co. Norfolk" in the flattened index text. The county token is a
# proper name; a few are two words (e.g. "co. Southampton" stays one token
# anyway in these indexes).
_CO_RE = re.compile(
    r"\b(?P<name>[A-Z][A-Za-z'’-]+(?:\s+[A-Za-z'’-]+){0,3})\s*,\s*"
    r"co\.\s*(?P<county>[A-Z][A-Za-z]+)\b")


def fill_from_supplement(conn: sqlite3.Connection, csv_path: str,
                         quiet: bool = False) -> int:
    """Pass A: hand-curated coordinates for rows with none."""
    if not os.path.exists(csv_path):
        if not quiet:
            print(f"geofill: no supplement at {csv_path}", file=sys.stderr)
        return 0
    by_key: dict[str, dict] = {}
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = location_match_key(row["name"])
            if key:
                by_key.setdefault(key, row)
    n = 0
    rows = conn.execute("SELECT id, canonical_name, latitude FROM locations"
                        ).fetchall()
    for loc_id, name, lat in rows:
        hit = by_key.get(location_match_key(name))
        if not hit:
            continue
        forced = (hit.get("force") or "").strip() == "1"
        # force=1 rows overwrite a known-bad gazetteer geocode; everything
        # else fills empty rows only
        if lat is not None and not forced:
            continue
        if forced:
            # a forced correction owns the county too (Bordeaux was wrongly
            # 'Hampshire'); a blank curated county clears the bad one
            conn.execute(
                "UPDATE locations SET latitude=?, longitude=?,"
                " geocoding_source='manual', geocoding_confidence=0.85,"
                " county=? WHERE id=?",
                (float(hit["latitude"]), float(hit["longitude"]),
                 (hit["county"] or "").strip() or None, loc_id))
        else:
            conn.execute(
                "UPDATE locations SET latitude=?, longitude=?,"
                " geocoding_source='manual', geocoding_confidence=0.85,"
                " county=COALESCE(NULLIF(county,''), ?) WHERE id=?",
                (float(hit["latitude"]), float(hit["longitude"]),
                 hit["county"] or None, loc_id))
        n += 1
    conn.commit()
    if not quiet:
        print(f"geofill: supplement geocoded {n} locations", file=sys.stderr)
    return n


def fill_from_xrefs(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Pass B: inherit coordinates through 'X. See Y.' index cross-refs.

    Strict on purpose. A headword with several cross-references is a county
    sub-entry ("Bedford. See Eaton Bray; Harold; ..."), not a spelling
    variant, so the source must have exactly ONE target overall; spelling
    variants share their first letter (Wolvesey/Winchester both W,
    Clypston/Clipston both C), which drops the remaining topic refs."""
    try:
        xrefs = conn.execute(
            "SELECT source_name, target_name FROM name_xrefs").fetchall()
    except sqlite3.OperationalError:
        if not quiet:
            print("geofill: no name_xrefs table (run etl.indexrefs first);"
                  " skipping xref pass", file=sys.stderr)
        return 0
    target_by_source: dict[str, set] = defaultdict(set)
    for src, dst in xrefs:
        sk, dk = location_match_key(src), location_match_key(dst)
        if sk and dk and sk != dk:
            target_by_source[sk].add(dk)

    geocoded: dict[str, tuple] = {}
    for name, lat, lon, county in conn.execute(
            "SELECT canonical_name, latitude, longitude, county FROM locations"
            " WHERE latitude IS NOT NULL AND geocoding_confidence >= 0.7"):
        geocoded.setdefault(location_match_key(name), (lat, lon, county))

    n = 0
    for loc_id, name in conn.execute(
            "SELECT id, canonical_name FROM locations"
            " WHERE latitude IS NULL").fetchall():
        if re.search(r"\b[IVX]+$", name):
            continue                 # junk row named like a monarch
        skey = location_match_key(name)
        targets = target_by_source.get(skey) or set()
        if len(targets) != 1:        # multi-target = county/topic sub-entry
            continue
        tkey = next(iter(targets))
        if tkey not in geocoded:
            continue
        if not skey or not tkey or skey[0] != tkey[0]:
            continue                 # spelling variants share letter 1
        lat, lon, county = geocoded[tkey]
        conn.execute(
            "UPDATE locations SET latitude=?, longitude=?,"
            " geocoding_source='index_xref', geocoding_confidence=0.6,"
            " county=COALESCE(NULLIF(county,''), ?)"
            " WHERE id=?", (lat, lon, county, loc_id))
        n += 1
    conn.commit()
    if not quiet:
        print(f"geofill: xrefs geocoded {n} locations", file=sys.stderr)
    return n


def harvest_counties(indexes_dir: str) -> dict[str, str]:
    """Pass C harvest: place -> county where the indexes agree (>=80%)."""
    votes: dict[str, Counter] = defaultdict(Counter)
    for root, _dirs, files in os.walk(indexes_dir):
        for fn in files:
            if not fn.endswith(".txt"):
                continue
            try:
                with open(os.path.join(root, fn), encoding="utf-8",
                          errors="replace") as fh:
                    flat = _WS_RE.sub(" ", fh.read())
            except OSError:
                continue
            for m in _CO_RE.finditer(flat):
                key = location_match_key(m.group("name"))
                if key:
                    votes[key][m.group("county")] += 1
    out = {}
    for key, c in votes.items():
        county, n = c.most_common(1)[0]
        if n / sum(c.values()) >= 0.8:
            out[key] = county
    return out


# The geocoding gazetteer labels places with *modern* administrative counties
# (Greater London, North Yorkshire, City of Bristol, the bilingual Welsh "Sir X
# - Y" forms…). Fold those onto the historic county a medieval place sat in, so
# county pages consolidate and match the historic-county boundary polygons.
# Genuinely ambiguous modern areas (Highland, Scottish Borders, Powys) are left
# alone; foreign realms keep their pseudo-county.
COUNTY_NORMALIZE = {
    # England: modern unitary / ceremonial -> historic county
    "Greater London": "Middlesex", "City of London": "Middlesex",
    "Windsor and Maidenhead": "Berkshire", "Reading": "Berkshire",
    "West Berkshire": "Berkshire", "Wokingham": "Berkshire",
    # Tyne and Wear straddles the historic Tyne boundary; Newcastle, the place
    # that actually appears in the rolls, lay in Northumberland, so that wins.
    "Tyne and Wear": "Northumberland", "County Durham": "Durham",
    "Darlington": "Durham", "North Yorkshire": "Yorkshire",
    "East Riding of Yorkshire": "Yorkshire", "York": "Yorkshire",
    "South Yorkshire": "Yorkshire", "West Yorkshire": "Yorkshire",
    "Cumbria": "Cumberland", "County of Herefordshire": "Herefordshire",
    "West Northamptonshire": "Northamptonshire",
    "North Northamptonshire": "Northamptonshire",
    "City of Peterborough": "Northamptonshire", "City of Portsmouth": "Hampshire",
    "City of Southampton": "Hampshire", "Isle of Wight": "Hampshire",
    "Halton": "Cheshire",
    "Cheshire West and Chester": "Cheshire", "Cheshire East": "Cheshire",
    "City of Bristol": "Gloucestershire", "City of Stoke-on-Trent": "Staffordshire",
    "City of Nottingham": "Nottinghamshire", "Medway": "Kent",
    "Luton": "Bedfordshire", "Central Bedfordshire": "Bedfordshire",
    "Bedford": "Bedfordshire", "Milton Keynes": "Buckinghamshire",
    "Telford and Wrekin": "Shropshire", "Thurrock": "Essex", "Torbay": "Devon",
    "Bournemouth, Christchurch and Poole": "Dorset",
    "East Sussex": "Sussex", "West Sussex": "Sussex",
    # Scotland
    "City of Edinburgh": "Midlothian", "Moray": "Morayshire",
    "Stirling": "Stirlingshire", "South Ayrshire": "Ayrshire",
    # Wales: bilingual "Sir X - Y" / modern principal areas -> historic county
    "Sir Ddinbych - Denbighshire": "Denbighshire",
    "Sir Fynwy - Monmouthshire": "Monmouthshire",
    "Sir Gaerfyrddin - Carmarthenshire": "Carmarthenshire",
    "Sir Ynys Mon - Isle of Anglesey": "Anglesey",
    "Caerdydd - Cardiff": "Glamorgan", "Conwy - Conwy": "Caernarfonshire",
    "Conwy": "Caernarfonshire", "Gwynedd - Gwynedd": "Caernarfonshire",
    # bilingual duplicate with no polygon to learn from
    "Powys - Powys": "Powys",
    # foreign: merge obvious duplicates onto the realm name
    "Gascony, France": "Gascony", "Flanders, Belgium": "Flanders",
    "Zeeland, Netherlands": "Zeeland", "Brabant, Belgium": "Brabant",
    "Rhineland, Germany": "Rhineland",
}

_NORMALIZE_LC = {k.lower(): v for k, v in COUNTY_NORMALIZE.items()}
# county-label aliases LEARNED from the data by derive_county_aliases(),
# never hand-written; empty until that pass runs against a database
_DERIVED_LC: dict[str, str] = {}


def _cut_off_county(low: str) -> str | None:
    """A county label a scan cut short -> the county, when only one fits.

    "Northumber" is Northumberland with the last four letters lost off the end
    of a line, and until this it was a DIFFERENT county from Northumberland,
    which is how 580 Newcastle entries were kept out of the Newcastle pin: the
    merge guard compares county labels and read a truncation as a
    disagreement. The same for "Middle", "Nottingham" and "North umber".

    Safe because it is measured, not assumed: no historic county name is a
    strict prefix of another (asserted in etl/tests/test_geofill.py), so a
    prefix that fits exactly one county fits no other. "North" fits four and
    is left alone; a label that already IS a county is never touched; and four
    letters is the floor, because three is an initialism and not a truncation
    ("Ess" could be set out by an editor who meant something else)."""
    if len(low) < 4 or not low.isalpha():
        return None
    fits = {c for c in _KNOWN_COUNTIES if c.lower().startswith(low)}
    return next(iter(fits)) if len(fits) == 1 else None


def normalize_county(label: str | None) -> str:
    """THE county-label normalizer -> the historic shire as displayed and
    drawn on the map.  Three layers: a small hand-policy map (judgment calls
    the evidence cannot settle, e.g. Tyne and Wear straddles the historic
    Tyne), the aliases derive_county_aliases() LEARNS from the data (the
    editors' 'co. Salop' style, printers' abbreviations) and the general
    truncation rule below. Case-insensitive; unknown labels pass through
    unchanged."""
    c = (label or "").strip()
    low = c.lower()
    hit = _NORMALIZE_LC.get(low) or _DERIVED_LC.get(low)
    if hit:
        return hit
    if c in _KNOWN_COUNTIES:
        return c
    return _cut_off_county(low) or c


# Group historic + modern names so a county comparison doesn't false-flag
# (Westminster's index 'Middlesex' must agree with the OS 'Greater London').
_GROUP = {
    "middlesex": "london", "greater london": "london", "london": "london",
    "city of london": "london",
    "yorkshire": "york", "york": "york", "north yorkshire": "york",
    "west yorkshire": "york", "south yorkshire": "york",
    "east riding of yorkshire": "york", "city of york": "york",
    "cumberland": "cumbria", "westmorland": "cumbria", "cumbria": "cumbria",
    "durham": "durham", "county durham": "durham", "tyne and wear": "durham",
    "berkshire": "berkshire", "windsor and maidenhead": "berkshire",
    "gloucestershire": "gloucestershire",
    "south gloucestershire": "gloucestershire",
    "city of bristol": "gloucestershire",
    "nottinghamshire": "nottinghamshire", "city of nottingham": "nottinghamshire",
    "northamptonshire": "northamptonshire",
    "west northamptonshire": "northamptonshire",
    "north northamptonshire": "northamptonshire",
    "somerset": "somerset", "bath and north east somerset": "somerset",
    "north somerset": "somerset",
}


# What we will accept as a county value: the historic counties (etl.counties,
# the one list), plus the realm labels the policy map above folds foreign
# places onto. The index occasionally emits an odd token ('Linc', a stray
# word); we only override when the expanded value is a real county, so we
# never write junk like 'Linc' into the data.
#
# This used to be a hand-kept set that had never listed Lincolnshire,
# Wiltshire, Oxfordshire, Lancashire, Leicestershire, Warwickshire,
# Worcestershire, Cambridgeshire, Derbyshire, Hertfordshire or
# Huntingdonshire, so for eleven English counties the printed index, which is
# our primary authority, was being read and then thrown away.
_KNOWN_COUNTIES = set(counties.COUNTY_NAMES) | set(COUNTY_NORMALIZE.values())


def _canon_county(c: str) -> str:
    """A grouping token so historic and modern names of one place compare
    equal; returns '' for unknown/foreign so they never trigger a flag."""
    low = (c or "").strip().lower()
    if not low:
        return ""
    if low in _GROUP:
        return _GROUP[low]
    low = re.sub(r"^(city|county|borough) of ", "", low)
    low = low.replace("shire", "").strip()
    return _GROUP.get(low, low)


def apply_index_counties(conn: sqlite3.Connection, indexes_dir: str,
                         quiet: bool = False) -> tuple[int, int]:
    """Make the printed index the PRIMARY county authority: where the index
    gives a place's county, use it (expanded to the full historic shire),
    overriding a modern gazetteer label, except author-curated ('manual')
    geocodes, which are left alone. Also FLAG (not move) os_gazetteer coords
    whose region clearly disagrees with the index county (the Leeds/Bordeaux
    class of mis-match) by dropping their confidence."""
    if not os.path.isdir(indexes_dir):
        if not quiet:
            print("geofill: no index dir; skipping index-county pass",
                  file=sys.stderr)
        return (0, 0)
    counties = harvest_counties(indexes_dir)
    set_n = flag_n = 0
    for loc_id, name, cur, src, lat in conn.execute(
            "SELECT id, canonical_name, county, geocoding_source, latitude"
            " FROM locations").fetchall():
        idx = counties.get(location_match_key(name))
        if not idx:
            continue
        exp = normalize_county(idx)
        if exp not in _KNOWN_COUNTIES:
            continue            # never write a stray index token as a county
        # author-curated coords keep their curated county (foreign places,
        # forced corrections), never overwritten by the index
        if src == "manual":
            continue
        # the index is primary for the displayed (historic) county
        if (cur or "") != exp:
            conn.execute("UPDATE locations SET county=? WHERE id=?",
                         (exp, loc_id))
            set_n += 1
        # coord sanity: flag (don't move) an os_gazetteer point ONLY when both
        # counties are known historic shires that are confidently different:
        # the Leeds class of wrong match. Modern unitary labels (whose canon we
        # may not know) are skipped to avoid false flags.
        cc, ec = _canon_county(cur), _canon_county(exp)
        if (lat is not None and src == "os_gazetteer"
                and (cur or "").strip() in _KNOWN_COUNTIES
                and cc and ec and cc != ec):
            conn.execute(
                "UPDATE locations SET geocoding_confidence=0.35,"
                " geocoding_source='os_gazetteer_disputed' WHERE id=?",
                (loc_id,))
            flag_n += 1
    conn.commit()
    if not quiet:
        print(f"geofill: index counties set {set_n}, flagged {flag_n} suspect"
              " geocodes", file=sys.stderr)
    return (set_n, flag_n)


# Foreign and Celtic places handled like a "county" (their realm/region), so
# they group on the county pages instead of sitting county-less. Keyed by a
# lowercased, space-stripped form of the place name; only fills an EMPTY county.
#
# This list is ANSWERS, not a method, and it must never be mistaken for one.
# It does not FIND places abroad and it never could: there are far too many of
# them, and a list only ever holds the ones somebody already thought of.
# Finding them is countyaudit.not_shire_ground, which reads the editors' own
# silence across volumes and needs no foreign name written down anywhere; it
# turned up Lyons, Perugia, Poitiers, Naples, Nantes, Milan, Constance,
# Fontevrault and Pons, none of which is below. What a list IS good for is
# recording which region a human decided a place belongs to, and the place for
# that is now data/aalt/county_decisions.csv, which carries who decided and
# when. Grow that file, not this one.
FOREIGN_REGION: dict[str, str] = {}
for _region, _places in {
    "Scotland": ["Dundee", "Aberdeen", "Berwick", "Edinburgh", "Stirling",
                 "Perth", "Roxburgh", "Lanark", "Dunbar", "Montrose", "Forfar",
                 "Banff", "Elgin", "Inverness", "Linlithgow", "Haddington",
                 "Selkirk", "Jedburgh", "Kelso", "Melrose", "Scone"],
    "Wales": ["Llanfaes", "Cardiff", "Carmarthen", "Caernarvon", "Conway",
              "Beaumaris", "Aberystwyth", "Cardigan", "Builth", "Montgomery",
              "Flint", "Rhuddlan", "Harlech", "Criccieth", "Bere", "Dolwyddelan"],
    "Ireland": ["Dublin", "Drogheda", "Waterford", "Cork", "Limerick",
                "Kilkenny", "Wexford", "Trim", "Athlone", "Youghal", "Ross",
                "Dyvelyn", "Donewych"],
    "Gascony": ["St. Macaire", "Saint-Macaire", "Bayonne", "Bazas", "Dax",
                "La Reole", "La Réole", "Bourg", "Blaye", "Libourne", "Agen",
                "Perigueux", "St. Sever", "Marmande", "Sauveterre",
                "Burdegala", "Bordeaux", "Saintes", "Penne"],
    "Low Countries": ["Antwerp", "Bruges", "Ghent", "Ypres", "Mechlin",
                      "Brussels", "Dordrecht", "Louvain", "Sluys", "Malines"],
    "France": ["Paris", "Calais", "Boulogne", "Wissant", "Amiens", "Montreuil",
               "Rouen", "Pontoise", "Compiegne", "Abbeville"],
    "Italy": ["Rome", "Bologna", "Florence", "Genoa", "Venice", "Lucca"],
    "Papal court": ["Avignon", "Viterbo", "Anagni"],
}.items():
    for _p in _places:
        FOREIGN_REGION[re.sub(r"[^a-z]", "", _p.lower())] = _region


def fill_foreign_regions(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Group foreign / Scottish / Welsh / Irish places under their realm as a
    pseudo-county, filling only locations whose county is currently empty."""
    n = 0
    for loc_id, name in conn.execute(
            "SELECT id, canonical_name FROM locations"
            " WHERE county IS NULL OR county = ''").fetchall():
        region = FOREIGN_REGION.get(re.sub(r"[^a-z]", "", (name or "").lower()))
        if region:
            conn.execute("UPDATE locations SET county = ? WHERE id = ?",
                         (region, loc_id))
            n += 1
    conn.commit()
    if not quiet:
        print(f"geofill: +{n} foreign-region counties", file=sys.stderr)
    return n


def normalize_counties(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Fold every observed county label onto its canonical historic form:
    the policy map plus whatever derive_county_aliases() learned this run."""
    n = 0
    for (label,) in conn.execute("SELECT DISTINCT county FROM locations"
                                 " WHERE county IS NOT NULL").fetchall():
        canon = normalize_county(label)
        if canon != label:
            n += conn.execute("UPDATE locations SET county = ? WHERE county = ?",
                              (canon, label)).rowcount
    conn.commit()
    if not quiet:
        print(f"geofill: normalized {n} locations to historic counties",
              file=sys.stderr)
    return n


# Curated place-identity decisions live in DATA, not code: one editable CSV
# (name_a, name_b, verdict same|distinct, note) whose rows each cite their
# evidence: the editors' See-refs that surfaced the pair, the eye that
# verified it. merge_locations applies the 'same' rows; merge_from_index
# suppresses the 'distinct' ones so known containment refs ('the Tower is in
# London') are never re-proposed. Update the CSV, rerun geofill: no code edit.
PLACE_DECISIONS_CSV = "data/aalt/place_decisions.csv"


def load_place_decisions(path: str = PLACE_DECISIONS_CSV):
    """-> (same: canonical -> [spellings], distinct: {frozenset(fold pairs)}).

    Provenance contract (asymmetric trust): every row records who decided
    (decided_by) and a status. A 'distinct' row acts at ANY status: it only
    PREVENTS a merge, the conservative, reversible direction, so a machine
    proposal may veto. A 'same' row is destructive (a row folds, its entries
    move) and needs more than one pass's opinion: status=confirmed, a human
    agreeing, or status=acted, which `etl.placeaudit.settled_folds` writes only
    where four independent measures of the corpus agree and the pair is not
    vetoed. A bare status=proposed still does nothing, which is what keeps the
    queue meaningful: it now holds the pairs the corpus genuinely does not
    settle rather than every pair anything ever suggested."""
    from etl.textnorm import fold_name
    same: dict[str, list] = {}
    distinct: set[frozenset] = set()
    if not os.path.exists(path):
        return same, distinct
    with open(path, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            a, b = (row.get("name_a") or "").strip(), (row.get("name_b") or "").strip()
            v = (row.get("verdict") or "").strip().lower()
            status = (row.get("status") or "proposed").strip().lower()
            if not a or not b:
                continue
            if v == "same" and status in ACTIONABLE:
                same.setdefault(b, []).append(a)
            elif v == "distinct":
                distinct.add(frozenset((fold_name(a), fold_name(b))))
    return same, distinct


def name_folds(name: str) -> tuple:
    """Both keys under which a written place name claims to be one name.

    `fold_name` drops case, spacing, punctuation and accents, which catches a
    lost space ("KingstononThames") and a split capital ("T Ower of London").
    `place_fold` also drops the joints of the name, which catches on/upon and
    a lost "of". Neither contains the other -- fold_name alone leaves
    "Berwick-on- Tweed" 1,915 entries away from Berwick-upon-Tweed, and
    place_fold alone would put "Towerof London" back out of the Tower -- so a
    row claims both and rows that share EITHER are one name."""
    from etl.locations import place_fold
    from etl.textnorm import fold_name
    return tuple(k for k in (fold_name(name), place_fold(name)) if k)


def fold_groups(conn: sqlite3.Connection) -> list:
    """Location rows grouped into the written names they share, biggest first.

    A row may fold two ways (see `name_folds`), so the groups are the
    connected components over both keys and not the buckets of either: that is
    what puts "Tower of London", "Towerof London" and "Tower London" in one
    group when no single key holds all three. Each group is returned with the
    row that should survive it first: the row that has been LOCATED, and only
    then the busiest, because on entry count alone the group comes out named
    "Tower" -- the scan writes the bare word twice as often as it writes Tower
    of London."""
    parent: dict = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent.setdefault(a, a), parent.setdefault(b, b)
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    rows_by_id: dict = {}
    for r in conn.execute("SELECT id, canonical_name, county, latitude,"
                          " longitude, entry_count FROM locations").fetchall():
        keys = name_folds(r["canonical_name"])
        if not keys:
            continue
        rows_by_id[r["id"]] = r
        parent.setdefault(("id", r["id"]), ("id", r["id"]))
        for k in keys:
            union(("id", r["id"]), ("fold", k))
    groups: dict = {}
    for rid, r in rows_by_id.items():
        groups.setdefault(find(("id", rid)), []).append(r)
    out = []
    for rows in groups.values():
        rows.sort(key=lambda r: (r["latitude"] is not None,
                                 (r["entry_count"] or 0)), reverse=True)
        out.append(rows)
    out.sort(key=lambda g: -sum((r["entry_count"] or 0) for r in g))
    return out


def _km(a, b) -> float:
    import math
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(h))


def _fold_objection(r, keep) -> str:
    """Why these two rows of one written name must not be merged by rule, or ''.

    Two objections, both the module's own long-standing gates: the counties
    disagree (the Clipstone lesson -- one spelling, two places), or the dots
    are further apart than one place can be."""
    rc, kc = normalize_county(r["county"]), normalize_county(keep["county"])
    if kc and rc and kc != rc:
        return f"county {rc} vs {kc}"
    if r["latitude"] is not None and keep["latitude"] is not None and \
            _km((r["latitude"], r["longitude"]),
                (keep["latitude"], keep["longitude"])) > 15:
        return "dots more than 15 km apart"
    return ""


def merge_fold_duplicates(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """The GENERAL duplicate rule, no curation, no lists: rows whose names
    fold together are the same written name. That is what scan-break hyphens
    ('Berwick-on- Tweed'), lost spaces ('KingstononThames'), split capitals
    ('T Ower of London'), curly apostrophes, and the joints of a name
    (Berwick ON versus UPON Tweed, the Tower OF London) produce. Merged
    automatically when the members' normalized counties do not conflict and
    their geocodes sit within 15 km of the survivor's; a same-fold row that
    REALLY conflicts stays apart, is reported, and is written out as a
    proposal for a human by `propose_fold_decisions`."""
    merged = kept_apart = 0
    for rows in fold_groups(conn):
        if len(rows) < 2:
            continue
        keep = rows[0]
        for r in rows[1:]:
            why = _fold_objection(r, keep)
            if why:
                kept_apart += 1
                if not quiet:
                    print(f"geofill: fold-dup kept apart ({why}):"
                          f" {r['canonical_name']!r} vs"
                          f" {keep['canonical_name']!r}", file=sys.stderr)
                continue
            _fold_location(conn, keep["id"], r["id"], r["canonical_name"])
            merged += 1
    if merged:
        conn.execute(
            "UPDATE locations SET entry_count = (SELECT COUNT(*) FROM entries"
            " WHERE location_id = locations.id)")
    conn.commit()
    if not quiet:
        print(f"geofill: fold-duplicates merged {merged} rows"
              f" ({kept_apart} same-fold rows kept apart)", file=sys.stderr)
    return merged


# ---------------------------------------------------------------------------
# What the fold rule cannot decide, written down for a human
# ---------------------------------------------------------------------------
DECISION_COLS = ["name_a", "name_b", "verdict", "status", "decided_by", "note"]


def _words_of(name: str) -> frozenset:
    from etl.locations import _JOINTS
    from etl.textnorm import fold_name
    return frozenset(w for w in (fold_name(t) for t in (name or "").split())
                     if w and w not in _JOINTS)


def propose_fold_decisions(conn: sqlite3.Connection,
                           path: str = PLACE_DECISIONS_CSV,
                           min_entries: int = 20, quiet: bool = False) -> int:
    """Write the folds a rule must not make on its own, with their evidence.

    Two kinds, and neither is applied here: `merge_locations` acts on a `same`
    row only once a human has set status=confirmed, so every row this writes
    is inert until then.

    OBJECTED. The names fold together and something in the rows says no. That
    is the whole of the Berwick fault: "Berwick-on- Tweed" and
    "Berwick-upon-Tweed" are one name and one town, and 1,680 entries sit off
    the pin because one row was labelled county Berwick and the other
    Northumberland. Nobody should merge two counties by rule, so the pair is
    written out with both labels on it.

    SAID SHORTER. One name is the other with words missing: "Tower" is "Tower
    of London" without "of London", and 6,379 entries stand on it. This is NOT
    a rule -- "Newport" is not "Newport Pagnell" -- which is exactly why it is
    a proposal, and why the row carries what is for it (the longer name is
    pinned, the shorter is not, the shorter has no county of its own to
    contradict it) and what is against it (how many OTHER pinned places the
    short name also fits, which is 1 for Tower and 3 for Newton).

    Only the shorter side is ever proposed for folding, and only when the
    corpus stands it beside nothing else: a name that fits several pinned
    places is reported with its count and left to be read, never merged."""
    from etl.io import upsert_decision_csv
    rows = [r for r in conn.execute(
        "SELECT id, canonical_name, county, latitude, longitude, entry_count"
        " FROM locations").fetchall()]
    pinned = [r for r in rows if r["latitude"] is not None]
    by_words: dict = defaultdict(list)
    for r in pinned:
        by_words[_words_of(r["canonical_name"])].append(r)

    out: list[dict] = []
    for group in fold_groups(conn):
        keep = group[0]
        for r in group[1:]:
            why = _fold_objection(r, keep)
            if why and (r["entry_count"] or 0) >= min_entries:
                out.append({
                    "name_a": r["canonical_name"], "name_b": keep["canonical_name"],
                    "verdict": "same", "status": "proposed",
                    "decided_by": "etl.geofill",
                    "note": f"one written name, {r['entry_count']} entries held"
                            f" off it by: {why}"})

    for r in rows:
        if r["latitude"] is not None or (r["entry_count"] or 0) < min_entries:
            continue
        w = _words_of(r["canonical_name"])
        if not w:
            continue
        fits = [p for ws, ps in by_words.items() if w < ws for p in ps]
        if len(fits) != 1:
            continue
        p = fits[0]
        if normalize_county(r["county"]) and \
                normalize_county(r["county"]) != normalize_county(p["county"]):
            continue
        out.append({
            "name_a": r["canonical_name"], "name_b": p["canonical_name"],
            "verdict": "same", "status": "proposed", "decided_by": "etl.geofill",
            "note": f"{r['canonical_name']!r} is {p['canonical_name']!r} with"
                    f" words missing and fits no other pinned place;"
                    f" {r['entry_count']} entries, unpinned, no county of its own"})

    n = upsert_decision_csv(path, DECISION_COLS, out, ("name_a", "name_b"))
    if not quiet:
        print(f"geofill: {len(out)} fold proposals ({n} new) -> {path}",
              file=sys.stderr)
    return n


def merge_from_parallel(conn: sqlite3.Connection, apply: bool = False,
                        quiet: bool = False, review_csv: str | None = None,
                        confusions_csv: str | None = None) -> dict:
    """Fold OCR place spellings onto the parallel REF transcription's form.

    The same day's business exists in both texts (etl.parallel_text): an OCR
    spelling that aligns with exactly one REF name on >=3 shared dates, with
    >=90% of its votes on that name, is that place as a human transcribed it.
    The REF-named row always survives (it is the clean form, the replacement
    direction the corpus should move in). Usual safety gates: both names
    resolve to distinct rows, normalized counties do not conflict, geocodes
    within 15 km. The full pair dictionary and the learned character-confusion
    table are written as evidence CSVs either way."""
    import math
    from etl.parallel_text import aligned_pairs, confusions, dominant_targets

    def km(a, b):
        la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
        h = (math.sin((la2 - la1) / 2) ** 2
             + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
        return 6371 * 2 * math.asin(math.sqrt(h))

    pairs = aligned_pairs(conn)
    dom = dominant_targets(pairs)
    by_name = {r["canonical_name"]: r for r in conn.execute(
        "SELECT id, canonical_name, county, latitude, longitude FROM locations")}
    report = {"merged": [], "review": [], "pairs": len(dom)}
    for a, (b, n) in sorted(dom.items()):
        A, B = by_name.get(a), by_name.get(b)
        row = {"ocr_spelling": a, "ref_form": b, "dates": n}
        if A is None or B is None or A["id"] == B["id"]:
            continue                     # already folded, or renamed since
        ca, cb = normalize_county(A["county"]), normalize_county(B["county"])
        if ca and cb and ca != cb:
            report["review"].append({**row, "why": "county-conflict"})
            continue
        if A["latitude"] is not None and B["latitude"] is not None and                 km((A["latitude"], A["longitude"]),
                   (B["latitude"], B["longitude"])) > 15:
            report["review"].append({**row, "why": "distance>15km"})
            continue
        report["merged"].append(row)
        if apply:
            _fold_location(conn, B["id"], A["id"], A["canonical_name"])
    if apply:
        conn.commit()
    _write_review(review_csv,
                  [{**r, "applied": "yes"} for r in report["merged"]]
                  + [{**r, "applied": ""} for r in report["review"]],
                  ["ocr_spelling", "ref_form", "dates", "why", "applied"])
    conf = confusions(pairs)
    _write_review(confusions_csv,
                  [{"wrong": w, "right": r, "n": n}
                   for (w, r), n in conf.most_common()],
                  ["wrong", "right", "n"])
    if not quiet:
        print(f"geofill: parallel-text folded {len(report['merged'])} OCR"
              f" spellings onto their REF form ({len(report['review'])} for"
              f" review; {len(conf)} learned confusions)", file=sys.stderr)
    return report


def merge_locations(conn: sqlite3.Connection, quiet: bool = False,
                    decisions_csv: str = PLACE_DECISIONS_CSV) -> int:
    """Apply the curated 'same' decisions: reassign the spelling row's entries
    to the canonical place, keep the spelling as a variant, drop the dup row."""
    merged = 0
    aliases, _ = load_place_decisions(decisions_csv)
    for canon, variants in aliases.items():
        crow = conn.execute("SELECT id FROM locations WHERE canonical_name = ?",
                            (canon,)).fetchone()
        if not crow:
            continue
        cid = crow[0]
        for v in variants:
            vrow = conn.execute(
                "SELECT id, entry_count FROM locations WHERE canonical_name = ?",
                (v,)).fetchone()
            if not vrow or vrow[0] == cid:
                continue
            vid, vcount = vrow[0], vrow[1] or 0
            conn.execute("UPDATE entries SET location_id = ? WHERE location_id = ?",
                         (cid, vid))
            conn.execute("INSERT OR IGNORE INTO location_variants"
                         " (location_id, variant_name, frequency) VALUES (?,?,?)",
                         (cid, v, vcount or 1))
            conn.execute("UPDATE OR IGNORE location_variants SET location_id = ?"
                         " WHERE location_id = ?", (cid, vid))
            conn.execute("DELETE FROM location_variants WHERE location_id = ?", (vid,))
            conn.execute("DELETE FROM locations WHERE id = ?", (vid,))
            merged += 1
    if merged:
        conn.execute("UPDATE locations SET entry_count ="
                     " (SELECT COUNT(*) FROM entries WHERE location_id = locations.id)")
    conn.commit()
    if not quiet:
        print(f"geofill: merged {merged} duplicate-spelling locations",
              file=sys.stderr)
    return merged


def _fold_location(conn: sqlite3.Connection, cid: int, vid: int,
                   variant_name: str) -> None:
    """Reassign vid's entries to cid, record the spelling as a variant, drop vid.
    A geocode-bearing victim donates its coordinates if the survivor has none."""
    if cid == vid:
        return
    vcount = conn.execute("SELECT entry_count FROM locations WHERE id=?",
                          (vid,)).fetchone()
    vcount = (vcount[0] if vcount else 0) or 0
    # survivor inherits a geocode/county only if it is missing one
    vc = conn.execute("SELECT latitude, longitude, county, geocoding_source,"
                      " geocoding_confidence FROM locations WHERE id=?",
                      (vid,)).fetchone()
    cc = conn.execute("SELECT latitude, county FROM locations WHERE id=?",
                      (cid,)).fetchone()
    if vc and cc:
        if cc[0] is None and vc[0] is not None:
            conn.execute("UPDATE locations SET latitude=?, longitude=?,"
                         " geocoding_source=?, geocoding_confidence=? WHERE id=?",
                         (vc[0], vc[1], vc[3], vc[4], cid))
        if (cc[1] is None or cc[1] == "") and vc[2]:
            conn.execute("UPDATE locations SET county=? WHERE id=?", (vc[2], cid))
    conn.execute("UPDATE entries SET location_id=? WHERE location_id=?", (cid, vid))
    conn.execute("INSERT OR IGNORE INTO location_variants"
                 " (location_id, variant_name, frequency) VALUES (?,?,?)",
                 (cid, variant_name, vcount or 1))
    conn.execute("UPDATE OR IGNORE location_variants SET location_id=?"
                 " WHERE location_id=?", (cid, vid))
    conn.execute("DELETE FROM location_variants WHERE location_id=?", (vid,))
    conn.execute("DELETE FROM locations WHERE id=?", (vid,))


def recanonicalize_locations(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Re-run the name normaliser over existing rows so a place that picked up a
    regnal year or stray date ("Westminster. 11 Edw. II", "York, 1334") collapses
    onto its clean form: renamed in place when unique, folded into the existing
    clean row on collision. Safe: only changes names that the normaliser itself
    rewrites."""
    from .locations import normalize_location
    rows = conn.execute(
        "SELECT id, canonical_name, entry_count FROM locations").fetchall()
    newname = {lid: normalize_location(name) for lid, name, _ in rows}
    # owner of each clean key = the row with the most entries (ties: lowest id)
    owner: dict[str, tuple] = {}
    for lid, name, cnt in rows:
        k = newname[lid].lower()
        c = cnt or 0
        if k not in owner or c > owner[k][1]:
            owner[k] = (lid, c)
    renamed = folded = 0
    for lid, name, cnt in rows:
        new, k = newname[lid], newname[lid].lower()
        own = owner[k][0]
        if own == lid:
            if new != name:
                conn.execute("UPDATE locations SET canonical_name=? WHERE id=?",
                             (new, lid))
                conn.execute("INSERT OR IGNORE INTO location_variants"
                             " (location_id, variant_name, frequency) VALUES (?,?,?)",
                             (lid, name, (cnt or 0) or 1))
                renamed += 1
        else:
            _fold_location(conn, own, lid, name)
            folded += 1
    if renamed or folded:
        conn.execute("UPDATE locations SET entry_count ="
                     " (SELECT COUNT(*) FROM entries WHERE location_id=locations.id)")
    conn.commit()
    if not quiet:
        print(f"geofill: recanonicalized {renamed} names, folded {folded} dated "
              "duplicates", file=sys.stderr)
    return renamed + folded


def _edit_le1(a: str, b: str) -> bool:
    """True if a and b are within Levenshtein distance 1 (one ins/del/sub)."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(1 for x, y in zip(a, b) if x != y) == 1
    if la > lb:
        a, b, la, lb = b, a, lb, la
    i = j = diff = 0
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1; j += 1
        else:
            diff += 1; j += 1
            if diff > 1:
                return False
    return True


def suggest_location_merges(conn: sqlite3.Connection, min_len: int = 7,
                            max_small: int = 4, ratio: int = 8,
                            apply: bool = False) -> list:
    """Edit-distance-1 fold of a rare spelling into a well-attested place.

    NON-DESTRUCTIVE by default: returns/prints candidate (victim -> anchor) pairs
    for human review, because pure string similarity cannot tell a scribal typo
    ("Westmiuster" -> Westminster) from two genuinely different places one edit
    apart ("Stafford" vs Stamford, "Langton" vs Langdon). Verified pairs become
    'same' rows in the place-decisions CSV; reliable automation needs the index
    headword list as a real-place authority. Pass apply=True only after review."""
    rows = conn.execute("SELECT id, canonical_name, county, entry_count"
                        " FROM locations").fetchall()
    locs = [{"id": r[0], "name": r[1], "key": location_match_key(r[1]),
             "county": r[2], "cnt": r[3] or 0} for r in rows]
    anchors = sorted((L for L in locs if L["cnt"] >= 20
                      and len(L["key"]) >= min_len), key=lambda x: -x["cnt"])
    out, gone = [], set()
    for S in sorted(locs, key=lambda x: x["cnt"]):
        if S["cnt"] > max_small or len(S["key"]) < min_len or S["id"] in gone:
            continue
        for A in anchors:
            if A["id"] == S["id"] or A["id"] in gone or A["cnt"] < S["cnt"] * ratio:
                continue
            if abs(len(A["key"]) - len(S["key"])) > 1:
                continue
            if S["county"] and A["county"] and S["county"] != A["county"]:
                continue
            if _edit_le1(S["key"], A["key"]):
                out.append((S, A))
                if apply:
                    _fold_location(conn, A["id"], S["id"], S["name"])
                    gone.add(S["id"])
                break
    if apply and out:
        conn.execute("UPDATE locations SET entry_count ="
                     " (SELECT COUNT(*) FROM entries WHERE location_id=locations.id)")
        conn.commit()
    return out


# ---------------------------------------------------------------------------
# How sure the pin is, said in the words the rest of the site uses
# ---------------------------------------------------------------------------
# The realms this project files places under that no British gazetteer covers.
# A dot from the OS gazetteer is in Great Britain by construction, so a place
# the corpus itself puts in one of these and a dot from that gazetteer cannot
# both be right. Scotland and Wales are deliberately absent: the gazetteer
# covers them, and Melrose really is where it says.
_NOT_IN_BRITAIN = frozenset({"Gascony", "France", "Italy", "Low Countries",
                             "Papal court"})


def restate_certainty(conn: sqlite3.Connection, gazetteer_csv: str | None = None,
                      quiet: bool = False) -> dict:
    """Say how each pin was made, in one word, and write it beside the pin.

    `geocoding_confidence` was a constant: every one of the 380 os_gazetteer
    rows in the served database carried 0.9, so the map's "hide low-confidence
    pins" control could not hide a single pin, and Saintes sat in Birmingham
    at the same confidence as Westminster sat in Westminster. Part of that was
    staleness (the database predates `locations.geocode_certainty`) and part
    was that a number has nothing to say: 0.6 does not tell a reader what
    happened, and nobody can check it.

    So the word is derived from what the source actually DID, and the number
    is derived from the word rather than the other way round:

      exact      something named the place -- a hand, a Wikidata item -- or
                 the gazetteer matched the very name it was asked about.
      inferred   the name matched more or fewer words of itself, or the
                 coordinate came through the editors' cross-reference, which
                 says which neighbourhood and not which point.
      uncertain  the gazetteer matched a different word, or the corpus puts
                 the place in a realm the dot is not in.
      none       no coordinate; the place keeps its page and has no pin.

    Additive and re-runnable: it writes two columns and moves no entry."""
    from etl.locations import (CERTAINTY_SCORE, EXACT, INFERRED, UNCERTAIN,
                               UNPLACED, Gazetteer)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(locations)")}
    if "geocoding_certainty" not in cols:
        conn.execute("ALTER TABLE locations ADD COLUMN geocoding_certainty TEXT")
    gaz = (Gazetteer(gazetteer_csv)
           if gazetteer_csv and os.path.exists(gazetteer_csv) else None)

    def graded(score) -> str:
        """A recorded number read back as the word it stood for."""
        return (EXACT if (score or 0) >= 0.9
                else INFERRED if (score or 0) >= 0.6 else UNCERTAIN)

    spellings: dict = defaultdict(list)
    try:
        for lid, v in conn.execute("SELECT location_id, variant_name"
                                   " FROM location_variants"):
            spellings[lid].append(v)
    except sqlite3.OperationalError:
        pass

    tally: Counter = Counter()
    for r in conn.execute("SELECT id, canonical_name, county, latitude,"
                          " geocoding_source, geocoding_confidence"
                          " FROM locations").fetchall():
        src = (r[4] or "none").strip().lower()
        if r[3] is None:
            word = UNPLACED
        elif src.startswith("wikidata:"):
            # the reconciler graded its own match; this is that grade in words
            word = graded(r[5])
        elif src == "manual":
            word = EXACT                  # a hand put this dot here
        elif src == "index_xref":
            word = INFERRED               # the editors' See-ref, not a point
        else:
            # The row is named as the site displays it and the gazetteer is
            # keyed by the medieval spelling that matched, so ask under every
            # spelling this place has. When none of them is in the file the
            # dot did not come from any row this pass can see, and its own
            # recorded grade stands: a pass that cannot re-derive an answer
            # must not replace it with a worse one. That is what kept
            # Berwick-upon-Tweed, whose dot is right and whose gazetteer row
            # is filed under "Berwick", from being called uncertain.
            hit = None
            if gaz is not None:
                for name in [r[1]] + spellings.get(r[0], []):
                    hit = gaz.by_key.get(location_match_key(name or ""))
                    if hit:
                        break
            word = hit["certainty"] if hit else graded(r[5])
            if word == UNPLACED:
                # the gazetteer row this name matches carries no coordinate
                # (its own audit refused the dot) and yet the place has one,
                # from a build this pass cannot see. A dot that exists is not
                # "no dot": it is one nothing here can vouch for.
                word = UNCERTAIN
        # The corpus's own record of where the place is, asked of the NAME and
        # not only of the county column: Rome's county says Somerset, because
        # the county was read off the very dot in question, and the foreign
        # register that knows Rome is in Italy declined to correct it because
        # the field was already full. Asking the name catches it.
        region = FOREIGN_REGION.get(re.sub(r"[^a-z]", "", (r[1] or "").lower())) \
            or normalize_county(r[2])
        if word != UNPLACED and region in _NOT_IN_BRITAIN \
                and not geocode_identifies_a_place(r[4]):
            word = UNCERTAIN              # abroad, pinned by a British gazetteer
        tally[word] += 1
        conn.execute("UPDATE locations SET geocoding_certainty = ?,"
                     " geocoding_confidence = ? WHERE id = ?",
                     (word, CERTAINTY_SCORE[word], r[0]))
    conn.commit()
    if not quiet:
        print("geofill: pin certainty " + ", ".join(
            f"{k} {v}" for k, v in tally.most_common()), file=sys.stderr)
    return dict(tally)


# Geocode sources that name a PARTICULAR place, against ones that only matched
# a string. A Wikidata id, a hand-placed dot and a dot inherited through the
# editors' own cross-reference each assert "this is that place"; the OS
# gazetteer and the unverified OCR pass assert only "something is spelled like
# this". Anything resting entirely on a dot (a county read off a boundary
# polygon, say) is only as good as that difference.
_NAME_MATCH_ONLY = ("os_gazetteer", "ocr_unverified", "none")


def geocode_identifies_a_place(source: str | None) -> bool:
    """Does this geocode assert WHICH place it is, or only that a name matched?

    Measured, not assumed: of 26 counties this corpus could read off a dot
    alone, every one from a Wikidata id was right (Melrose in Roxburghshire,
    Cardiff in Glamorgan, Scone in Perthshire) and the gazetteer ones included
    'Rhuddlan in Camp' placed in Yorkshire, which is a dateline fragment and
    not a place at all."""
    src = (source or "none").strip().lower()
    return not (src.startswith(_NAME_MATCH_ONLY) or src.startswith("dropped_"))


def drop_far_geocodes(conn: sqlite3.Connection, max_km: float = 200.0,
                      quiet: bool = False) -> int:
    """Null the coordinates of a place that sits implausibly far from the rest
    of its county: a wrong-match geocode (e.g. Newminster, Northumberland,
    pinned in Dorset). The county label (from the index) is trusted and kept;
    only the bad pin is removed, so the place still lists under its county but
    stops showing in the wrong place on maps. Foreign pseudo-counties are skipped
    (they're sprawling and small-sampled). 200 km is well beyond any English
    county, so this only catches genuine errors."""
    import math
    foreign = set(FOREIGN_REGION.values()) | {"Scotland", "Wales", "Ireland"}
    by_county: dict[str, list] = defaultdict(list)
    for r in conn.execute(
            "SELECT id, county, latitude, longitude FROM locations"
            " WHERE latitude IS NOT NULL AND county IS NOT NULL AND county <> ''"):
        by_county[r[1]].append((r[0], r[2], r[3]))

    def median(xs):
        xs = sorted(xs)
        return xs[len(xs) // 2]

    def hav(la1, lo1, la2, lo2):
        r = 6371.0
        p1, p2 = math.radians(la1), math.radians(la2)
        dp, dl = math.radians(la2 - la1), math.radians(lo2 - lo1)
        a = (math.sin(dp / 2) ** 2
             + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2)
        return 2 * r * math.asin(math.sqrt(a))

    dropped = 0
    for county, places in by_county.items():
        if county in foreign or len(places) < 5:
            continue                      # need a robust centroid; skip foreign
        mlat = median([p[1] for p in places])
        mlon = median([p[2] for p in places])
        for pid, lat, lon in places:
            if hav(mlat, mlon, lat, lon) > max_km:
                conn.execute(
                    "UPDATE locations SET latitude = NULL, longitude = NULL,"
                    " geocoding_source = 'dropped_far_from_county',"
                    " geocoding_confidence = 0 WHERE id = ?", (pid,))
                dropped += 1
    conn.commit()
    if not quiet:
        print(f"geofill: dropped {dropped} geocodes >{max_km:.0f}km from county",
              file=sys.stderr)
    return dropped


# ---------------------------------------------------------------------------
# D. Which places are NEAR one another
#
# A medieval reader's "near" is a day's ride, and rivers, roads and the coast
# decide it. We cannot compute that, and this pass does not pretend to.
#
# What was checked, and why the honest answer is a straight line:
#
#   * A travel-time model needs a routable network with the places ON it. The
#     one free offline medieval road dataset is the Gough Map GIS (455 lines,
#     4,566 km, 88.6% of it in one connected component). Measured against
#     this corpus: the MEDIAN distance from a geocoded place to the nearest
#     point on that network is 9.6 km, and only 23% of places are within 2 km
#     of it. Routing between two such places would be two invented off-road
#     legs with a fragment of real road in between, and the invented part
#     would dominate the answer.
#   * The Gough Map is c.1355-1360 and schematic: 4,566 km is a skeleton of
#     the main itineraries, not the road network England actually had, so
#     distances along it would exaggerate every detour.
#   * No free offline dataset gives medieval road speed, surface or season, so
#     any "day's ride" figure would be a constant chosen here, not evidence.
#   * And 1,746 of this corpus's 2,517 places have no coordinates at all.
#
# So the distance below IS the crow-flying distance and is named that
# everywhere. The one refinement free offline data does support is a warning
# rather than a number: whether the straight line leaves the land. That is
# exactly where crow-flies misleads a reader most (Bristol and Cardiff are
# 18 km apart across the Severn), and it is testable against the historic
# county polygons already used for the county alignment check. It is coarse:
# the simplified coastline closes the Solent, so a Southampton-to-Isle-of-
# Wight line reads as dry land. Estuaries the size of the Severn, the Wash,
# the Humber and the Thames are caught.
# ---------------------------------------------------------------------------
NEIGHBOUR_MAX_KM = 40.0     # about a day's ride at a medieval pace, as a RADIUS
NEIGHBOUR_LIMIT = 10


def km_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle km. Straight-line, never travel time."""
    import math
    la1, lo1, la2, lo2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 6371 * 2 * math.asin(math.sqrt(h))


class LandMask:
    """Is this point on land? The historic-county polygons, reused.

    The county file is the project's only offline land coverage, so it is
    also its coastline. It covers England, Wales and the Scottish counties in
    the file and nothing else, which means a point in Ireland or France reads
    as sea; `covered` says so rather than letting the caller mistake absence
    for water."""

    def __init__(self, geojson_path: str):
        self.geoms = list(_load_polygons(geojson_path).values())
        self.boxes = []
        for g in self.geoms:
            polys = (g["coordinates"] if g["type"] == "MultiPolygon"
                     else [g["coordinates"]])
            xs = [x for poly in polys for x, y in poly[0]]
            ys = [y for poly in polys for x, y in poly[0]]
            self.boxes.append((min(xs), min(ys), max(xs), max(ys)))

    def on_land(self, lon: float, lat: float) -> bool:
        for (x0, y0, x1, y1), geom in zip(self.boxes, self.geoms):
            if x0 <= lon <= x1 and y0 <= lat <= y1 and _in_geom(lon, lat, geom):
                return True
        return False

    def crosses_water(self, lat1: float, lon1: float, lat2: float, lon2: float,
                      step_km: float = 3.0, min_run: int = 2) -> bool | None:
        """True if the straight line between two points leaves the land.

        None when either end is outside the polygons' coverage: an unknown
        answer is not a negative one.

        `min_run` samples must fall in the water together before this says
        yes. The county polygons are simplified, so neighbouring shires do
        not meet exactly and a hairline gap opens along every boundary river:
        without the run, Berwick-upon-Tweed and Tweedmouth, 0.8 km apart over
        a bridge, read as a sea crossing. Two consecutive misses at 3 km
        spacing means about 6 km of open water, which the Severn, the Humber,
        the Mersey, the Wash and the Solent all clear and a seam does not."""
        if not (self.on_land(lon1, lat1) and self.on_land(lon2, lat2)):
            return None
        steps = max(2, int(km_between(lat1, lon1, lat2, lon2) / step_km))
        run = 0
        for i in range(1, steps):
            f = i / steps
            if self.on_land(lon1 + (lon2 - lon1) * f,
                            lat1 + (lat2 - lat1) * f):
                run = 0
            else:
                run += 1
                if run >= min_run:
                    return True
        return False


def neighbours(places, max_km: float = NEIGHBOUR_MAX_KM,
               limit: int = NEIGHBOUR_LIMIT, mask: "LandMask | None" = None):
    """-> [{place, other, km, water}] for every geocoded place.

    `places` is an iterable of (slug, name, lat, lon). `km` is straight-line
    and is labelled so at every layer above this one. `water` is "" when no
    mask was given, "yes"/"no" when the line was testable, and "unknown" when
    a place lies outside the mask's coverage."""
    pts = [(s, n, la, lo) for s, n, la, lo in places
           if la is not None and lo is not None]
    # A degree of latitude is ~111 km; bucket by whole degrees so a 40 km
    # radius only ever compares a few bands, not every place against every
    # other. The reach is derived from max_km rather than assumed, or a
    # caller asking for a wide radius would silently get a clipped answer.
    import math
    reach = int(math.ceil(max_km / 111.0))
    bands: dict[int, list] = defaultdict(list)
    for p in pts:
        bands[int(p[2])].append(p)
    out = []
    for slug, name, lat, lon in pts:
        near = []
        for b in range(int(lat) - reach, int(lat) + reach + 1):
            for oslug, oname, olat, olon in bands.get(b, ()):
                if oslug == slug:
                    continue
                d = km_between(lat, lon, olat, olon)
                if d <= max_km:
                    near.append((d, oslug, oname, olat, olon))
        near.sort()
        for d, oslug, oname, olat, olon in near[:limit]:
            water = ""
            if mask is not None:
                got = mask.crosses_water(lat, lon, olat, olon)
                water = "unknown" if got is None else ("yes" if got else "no")
            out.append({"place": slug, "other": oslug, "other_name": oname,
                        "km": round(d, 1), "water": water})
    return out


def ensure_neighbours(conn: sqlite3.Connection) -> None:
    """One additive table. Dropping it undoes this entirely."""
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS place_neighbours ("
        " location_id INTEGER NOT NULL, other_id INTEGER NOT NULL,"
        " straight_line_km REAL NOT NULL, crosses_water TEXT,"
        " PRIMARY KEY (location_id, other_id));"
        "CREATE INDEX IF NOT EXISTS ix_place_neighbours_loc"
        " ON place_neighbours(location_id, straight_line_km);")


def write_neighbours(conn: sqlite3.Connection, geojson_path: str | None = None,
                     max_km: float = NEIGHBOUR_MAX_KM,
                     limit: int = NEIGHBOUR_LIMIT, quiet: bool = False) -> int:
    """Rebuild place_neighbours from the geocoded locations. Additive."""
    ensure_neighbours(conn)
    ids = {}
    rows = []
    for lid, slug, name, lat, lon in conn.execute(
            "SELECT id, slug, canonical_name, latitude, longitude FROM locations"
            " WHERE latitude IS NOT NULL AND longitude IS NOT NULL"
            " AND COALESCE(geocoding_source,'') <> 'os_gazetteer_disputed'"):
        ids[slug] = lid
        rows.append((slug, name, lat, lon))
    mask = (LandMask(geojson_path)
            if geojson_path and os.path.exists(geojson_path) else None)
    got = neighbours(rows, max_km, limit, mask)
    conn.execute("DELETE FROM place_neighbours")
    conn.executemany(
        "INSERT OR REPLACE INTO place_neighbours (location_id, other_id,"
        " straight_line_km, crosses_water) VALUES (?,?,?,?)",
        [(ids[r["place"]], ids[r["other"]], r["km"], r["water"] or None)
         for r in got])
    conn.commit()
    wet = sum(1 for r in got if r["water"] == "yes")
    if not quiet:
        print(f"geofill: {len(got):,} straight-line neighbour pairs within"
              f" {max_km:g} km for {len(rows):,} geocoded places"
              f" ({wet:,} of them cross water)", file=sys.stderr)
    return len(got)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("db")
    ap.add_argument("--neighbours", action="store_true",
                    help="rebuild the straight-line place_neighbours table")
    ap.add_argument("--supplement", default="data/gazetteer_supplement.csv")
    ap.add_argument("--gazetteer", default="REF/place_name_mapping_os.csv",
                    help="the OS name-match file, read to say how sure each"
                         " pin is (etl.geofill.restate_certainty)")
    ap.add_argument("--indexes", default="REF/indexes")
    ap.add_argument("--suggest-merges", action="store_true",
                    help="print fuzzy location-merge candidates for review")
    ap.add_argument("--apply-fuzzy-merges", action="store_true",
                    help="actually apply the fuzzy merges (only after review)")
    ap.add_argument("--geojson", default="web/static/geo/historic_counties.geojson",
                    help="historic-county polygons for the alignment check")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    review_dir = os.path.join(os.path.dirname(args.db) or ".", "aalt")
    conn = db_connect(args.db)
    try:
        if args.neighbours:
            # on its own, because it depends on the geocodes the rest of this
            # module fixes: run it after, not during
            write_neighbours(conn, args.geojson, quiet=args.quiet)
            return 0
        a = fill_from_supplement(conn, args.supplement, quiet=args.quiet)
        b = fill_from_xrefs(conn, quiet=args.quiet)
        c, fl = apply_index_counties(conn, args.indexes, quiet=args.quiet)
        fr = fill_foreign_regions(conn, quiet=args.quiet)
        if os.path.exists(args.geojson):
            derive_county_aliases(conn, args.geojson, quiet=args.quiet,
                                  evidence_csv=os.path.join(
                                      review_dir, "county_alias_evidence.csv"))
        normalize_counties(conn, quiet=args.quiet)
        recanonicalize_locations(conn, quiet=args.quiet)   # strip dates from names
        merge_fold_duplicates(conn, quiet=args.quiet)      # general rule, no lists
        merge_from_parallel(conn, apply=True, quiet=args.quiet,  # REF parallel text
                            review_csv=os.path.join(review_dir,
                                                    "ref_place_pairs.csv"),
                            confusions_csv=os.path.join(review_dir,
                                                        "ocr_confusions.csv"))
        merge_locations(conn, quiet=args.quiet)            # confirmed decisions
        propose_fold_decisions(conn, quiet=args.quiet)     # what a human must judge
        merge_from_index(conn, apply=True, quiet=args.quiet,   # editor-attested
                         review_csv=os.path.join(review_dir,
                                                 "place_merge_review.csv"))
        if os.path.exists(args.geojson):
            validate_counties(conn, args.geojson, apply=True, quiet=args.quiet,
                              review_csv=os.path.join(
                                  review_dir, "county_alignment_review.csv"))
        if args.suggest_merges or args.apply_fuzzy_merges:
            sug = suggest_location_merges(conn, apply=args.apply_fuzzy_merges)
            for S, A in sug:
                print(f"geofill: {'merged' if args.apply_fuzzy_merges else 'SUGGEST'}"
                      f" {S['name']!r} ({S['cnt']}) -> {A['name']!r} ({A['cnt']})",
                      file=sys.stderr)
            print(f"geofill: {len(sug)} fuzzy location-merge "
                  f"{'applications' if args.apply_fuzzy_merges else 'suggestions'}"
                  " (review before trusting)", file=sys.stderr)
        drop_far_geocodes(conn, quiet=args.quiet)
        # last, so it reads the dots the passes above have finished moving
        restate_certainty(conn, args.gazetteer, quiet=args.quiet)
        got = conn.execute("SELECT COUNT(*), SUM(latitude IS NOT NULL)"
                           " FROM locations").fetchone()
        if not args.quiet:
            print(f"geofill: done (+{a} manual, +{b} xref, {c} index-county,"
                  f" +{fr} foreign, {fl} flagged); {got[1]}/{got[0]} geocoded",
                  file=sys.stderr)
    finally:
        conn.close()
    return 0


# ---------------------------------------------------------------------------
# County alignment: the displayed boundary must contain the point.

def _pip(lon: float, lat: float, ring) -> bool:
    """Ray-cast point-in-ring."""
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def _in_geom(lon: float, lat: float, geom: dict) -> bool:
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    return any(_pip(lon, lat, poly[0]) and not any(_pip(lon, lat, h) for h in poly[1:])
               for poly in polys)


def _km_to_geom(lat: float, lon: float, geom: dict | None) -> float:
    """Approximate km from a point to a polygon's nearest VERTEX: coarse, but
    only used to tell 'just across a border river' from 'a county away'."""
    import math
    if not geom:
        return float("inf")
    best = float("inf")
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    la1, lo1 = math.radians(lat), math.radians(lon)
    for poly in polys:
        for x, y in poly[0]:
            la2, lo2 = math.radians(y), math.radians(x)
            h = (math.sin((la2 - la1) / 2) ** 2
                 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
            best = min(best, 6371 * 2 * math.asin(math.sqrt(h)))
    return best


def _load_polygons(geojson_path: str) -> dict:
    """display name -> geometry from the historic-county file. The file's
    names ARE the canonical county vocabulary; nothing re-declares them."""
    import json as _json
    gj = _json.load(open(geojson_path, encoding="utf-8"))
    out = {}
    for f in gj["features"]:
        nm = (f["properties"].get("name") or f["properties"].get("NAME") or "").strip()
        if nm:
            out[nm] = f["geometry"]
    return out


def derive_county_aliases(conn, geojson_path: str, min_places: int = 3,
                          min_share: float = 0.9, evidence_csv: str | None = None,
                          quiet: bool = False) -> dict:
    """LEARN county-label equivalences from the data instead of declaring them.

    The polygon file names the counties we can draw: the canonical display
    vocabulary. Every other observed label (the editors' 'co. Salop' style, a
    printers' abbreviation, a modern authority name, an OCR truncation) is an
    alias of the polygon county its places actually sit in: for each geocoded
    location, the recorded label and the printed-index county labels for that
    place each vote once for the polygon containing its point. A label maps
    when >= min_share of its votes agree across >= min_places distinct places;
    everything else is reported in evidence_csv for review, never guessed.
    New volumes teach new labels automatically; no code change."""
    from etl.textnorm import fold_name
    polys = _load_polygons(geojson_path)
    canonical_lc = {n.lower() for n in polys}
    idx_labels: dict[str, set] = {}
    try:
        for head, county in conn.execute(
                "SELECT headword, county FROM printed_index"
                " WHERE entry_type='place' AND county IS NOT NULL"):
            idx_labels.setdefault(fold_name(head), set()).add(county.strip())
    except sqlite3.OperationalError:
        pass
    votes: dict[str, Counter] = defaultdict(Counter)
    display: dict[str, str] = {}
    for r in conn.execute("SELECT canonical_name, county, latitude, longitude"
                          " FROM locations WHERE latitude IS NOT NULL").fetchall():
        P = next((nm for nm, g in polys.items()
                  if _in_geom(r["longitude"], r["latitude"], g)), None)
        if P is None:
            continue
        # the index channel votes only when its labels for this name are
        # UNANIMOUS: homonym folds ('Newton') otherwise pour every county
        # they were ever printed with into every geocoded namesake's polygon
        labels = set()
        idx = idx_labels.get(fold_name(r["canonical_name"]), set())
        if len(idx) == 1:
            labels.add(next(iter(idx)))
        if r["county"]:
            labels.add(r["county"].strip())
        for label in labels:
            low = label.lower()
            if not label or low in canonical_lc or low in _NORMALIZE_LC:
                continue            # already canonical / policy-mapped
            votes[low][P] += 1
            display.setdefault(low, label)
    _DERIVED_LC.clear()
    # free derivation from the canonical vocabulary itself: a label that
    # PREFIXES exactly one polygon name is that county truncated in print or
    # by the scan ('Hertford', 'Northum', 'Buckingham'). No votes needed.
    names = sorted(polys)
    seen_labels = {display.get(low, low) for low in votes}
    for label in {r["county"].strip() for r in
                  conn.execute("SELECT DISTINCT county FROM locations"
                               " WHERE county IS NOT NULL").fetchall()
                  if r["county"]} | seen_labels:
        low = label.lower()
        if len(low) < 4 or low in canonical_lc or low in _NORMALIZE_LC:
            continue
        hits = [n for n in names if n.lower().startswith(low)]
        if len(hits) == 1:
            _DERIVED_LC[low] = hits[0]
    rows = []
    for low, c in sorted(votes.items()):
        top, n = c.most_common(1)[0]
        total = sum(c.values())
        ok = n >= min_places and n / total >= min_share
        if ok:
            _DERIVED_LC[low] = top
        status = ("learned" if ok else
                  "learned-prefix" if low in _DERIVED_LC else "unresolved")
        rows.append({"label": display[low],
                     "maps_to": _DERIVED_LC.get(low, ""),
                     "places_agreeing": n, "places_total": total,
                     "status": status})
    _write_review(evidence_csv, rows,
                  ["label", "maps_to", "places_agreeing", "places_total", "status"])
    if not quiet:
        print(f"geofill: learned {len(_DERIVED_LC)} county aliases from the data"
              f" ({sum(1 for r in rows if r['status'] == 'unresolved')} unresolved"
              " -> evidence csv)", file=sys.stderr)
    return dict(_DERIVED_LC)


def _write_review(path: str | None, rows: list[dict], fields: list[str]) -> None:
    """Persist a review queue as CSV (regenerated on every run) so gated-out
    cases are always visible to a human, never only in a terminal scrollback."""
    if not path:
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in fields})


def validate_counties(conn, geojson_path: str, apply: bool = False,
                      quiet: bool = False, review_csv: str | None = None) -> dict:
    """Check every geocoded location against its county's polygon; adjudicate
    disagreements with the printed indexes.

    For a point OUTSIDE its recorded county: find the polygon that CONTAINS it,
    and the editors' county for that place name (printed_index). When both agree
    on the same county, the label is wrong and the fix is safe, applied (with
    county_source='boundary+printed-index') only when apply=True. Everything
    else lands in the returned report for human review; a point is never moved
    and a county never guessed from one signal alone."""
    from etl.textnorm import fold_name
    by_name = {n.lower(): g for n, g in _load_polygons(geojson_path).items()}
    # the editors' county per place-name fold (unanimous only)
    index_county: dict[str, str] = {}
    try:
        seen: dict[str, set] = {}
        for head, county in conn.execute(
                "SELECT headword, county FROM printed_index"
                " WHERE entry_type='place' AND county IS NOT NULL"):
            seen.setdefault(fold_name(head), set()).add(
                normalize_county(county))
        index_county = {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}
    except Exception:
        pass
    report = {"checked": 0, "inside": 0, "fixed": [], "review": [], "dropped": []}
    for r in conn.execute(
            "SELECT id, canonical_name, county, latitude, longitude FROM locations"
            " WHERE latitude IS NOT NULL AND county IS NOT NULL"):
        c = normalize_county(r["county"])
        g = by_name.get((c or "").lower())
        if g is None:
            continue
        report["checked"] += 1
        if _in_geom(r["longitude"], r["latitude"], g):
            report["inside"] += 1
            continue
        containing = next((nm for nm, geom in by_name.items()
                           if _in_geom(r["longitude"], r["latitude"], geom)), None)
        idx = index_county.get(fold_name(r["canonical_name"]))
        idx_n = (normalize_county(idx) or "").lower() if idx else None
        row = {"id": r["id"], "name": r["canonical_name"], "recorded": r["county"],
               "point_in": containing, "index_says": idx}
        if idx_n == c.lower() and containing and containing != c.lower()                 and _km_to_geom(r["latitude"], r["longitude"],
                                by_name.get(c.lower())) > 10:
            # POINT-REFUTED: the recorded county and the printed index AGREE,
            # the dot sits far inside a different county: two independent
            # authorities against one geocode. Drop the dot, keep the county.
            # (A dot within 10 km of its county's edge survives: river-border
            # towns like Yarm, and simplified polygons, are not wrong dots.
            # True exclaves (Crayke, Durham-in-Yorkshire) lose their dot
            # too; the review CSV records the drop for a curator to restore.)
            row["basis"] = "point-refuted"
            report["dropped"].append(row)
            if apply:
                conn.execute(
                    "UPDATE locations SET latitude=NULL, longitude=NULL,"
                    " geocoding_source='dropped_county_conflict',"
                    " geocoding_confidence=NULL WHERE id=?", (r["id"],))
            continue
        if containing and idx_n == containing:
            row["basis"] = "boundary+printed-index"     # both signals agree
        elif containing and idx is None:
            row["basis"] = "boundary"                    # index silent, polygon
        else:                                            # decides (it IS what we
            report["review"].append(row)                 # display); contradiction
            continue                                     # or no polygon -> human
        report["fixed"].append(row)
        if apply:
            conn.execute(
                "UPDATE locations SET county=?, county_source=? WHERE id=?",
                (containing.title(), row["basis"], r["id"]))
    if apply:
        conn.commit()
    _write_review(review_csv,
                  [{**r, "outcome": r.get("basis", "review")} for r in
                   report["review"] + report["dropped"]],
                  ["id", "name", "recorded", "point_in", "index_says", "outcome"])
    if not quiet:
        print(f"county alignment: {report['inside']}/{report['checked']} inside;"
              f" {len(report['fixed'])} label fixes (boundary+index agree);"
              f" {len(report['dropped'])} refuted dots dropped;"
              f" {len(report['review'])} for review")
    return report


def merge_from_index(conn, apply: bool = False, quiet: bool = False,
                     review_csv: str | None = None,
                     decisions_csv: str = PLACE_DECISIONS_CSV) -> dict:
    """Fold duplicate location records the EDITORS assert are one place.

    Two evidence channels, each with the ambiguity test in ITS direction: a
    name_xrefs pair is variant -> canonical ("Notingham. See Nottingham."), so
    the suspect case is one variant citing several targets (a county sub-entry
    or topical ref); a printed_index_variants pair is canonical -> variant (one
    headword listing several spellings is normal), so the suspect case is one
    variant claimed by several headwords.  Gates (the Clipstone/Clipston
    lesson: same spelling, different counties, different places):

    * both folds (>= 4 letters) resolve to exactly one, distinct location row;
    * the pair is not decided 'distinct' in the decisions CSV (containment
      refs, rejected by eye);
    * phonetic skeletons agree: spelling variants sound alike; unlike-sounding
      but real identities (Strugoil = Chepstow) are 'same' rows there instead;
    * counties agree after normalization (at most one side has one);
    * two geocoded sides sit within 15 km;
    * an ambiguous-direction pair additionally needs POSITIVE corroboration,
      not the mere absence of conflict: both counties present and equal, or
      both points geocoded and near ("Freford = Freeford", both Staffordshire,
      merges even though Freford also cites Lichfield topically).

    Survivor = the richer row (entries, then geocode).  Everything humanly
    interesting that a gate stopped lands in the review report (and
    review_csv): unlike-sounding editor pairs, county conflicts and far-apart
    points: the last two are wrong-geocode/wrong-county leads for the
    alignment pass.
    """
    import math
    from etl.textnorm import fold_name
    from .phonetic import skeleton

    def km(a, b):
        la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
        h = (math.sin((la2 - la1) / 2) ** 2
             + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
        return 6371 * 2 * math.asin(math.sqrt(h))

    rows = conn.execute("SELECT id, canonical_name, county, latitude, longitude,"
                        " entry_count FROM locations").fetchall()
    by_id = {r["id"]: r for r in rows}
    loc: dict[str, set] = {}
    for r in rows:
        loc.setdefault(fold_name(r["canonical_name"]), set()).add(r["id"])
    for r in conn.execute("SELECT location_id, variant_name FROM location_variants"):
        if r["location_id"] in by_id:
            loc.setdefault(fold_name(r["variant_name"]), set()).add(r["location_id"])

    channel_pairs: list[tuple[str, str, str]] = []
    try:
        channel_pairs += [("xref", a, b) for a, b in conn.execute(
            "SELECT source_name, target_name FROM name_xrefs")]
    except sqlite3.OperationalError:
        pass
    try:
        channel_pairs += [("pvar", a, b) for a, b in conn.execute(
            "SELECT canonical, variant FROM printed_index_variants")]
    except sqlite3.OperationalError:
        pass

    fan_fwd: dict[str, set] = {}    # xref: how many targets a variant cites
    fan_rev: dict[str, set] = {}    # pvar: how many headwords claim a variant
    for ch, a, b in channel_pairs:
        if ch == "xref":
            fan_fwd.setdefault(fold_name(a), set()).add(fold_name(b))
        else:
            fan_rev.setdefault(fold_name(b), set()).add(fold_name(a))

    _, not_same = load_place_decisions(decisions_csv)
    seen: set[tuple[str, str]] = set()
    done: set[int] = set()
    report = {"merged": [], "review": []}
    for ch, a, b in channel_pairs:
        fa, fb = fold_name(a), fold_name(b)
        if len(fa) < 4 or len(fb) < 4 or fa == fb:
            continue
        key = (min(fa, fb), max(fa, fb))
        if key in seen or frozenset(key) in not_same:
            continue
        seen.add(key)
        la, lb = loc.get(fa, set()), loc.get(fb, set())
        if len(la) != 1 or len(lb) != 1 or la == lb:
            continue                    # unresolvable or already one row
        ia, ib = next(iter(la)), next(iter(lb))
        if ia in done or ib in done:
            continue
        A, B = by_id[ia], by_id[ib]
        ca = normalize_county(A["county"])
        cb = normalize_county(B["county"])
        row = {"a": A["canonical_name"], "b": B["canonical_name"],
               "county_a": A["county"], "county_b": B["county"], "channel": ch}
        fan = fan_fwd.get(fa, {1}) if ch == "xref" else fan_rev.get(fb, {1})
        skel_ok = skeleton(fa) == skeleton(fb)
        if not skel_ok:
            if len(fan) == 1:
                # a single, deliberate editor equivalence that just does not
                # sound alike: eye-verify, then a same/distinct decisions row
                report["review"].append({**row, "why": "unlike-spelling"})
            continue
        if ca and cb and ca != cb:
            report["review"].append({**row, "why": "county-conflict"})
            continue
        both_geo = A["latitude"] is not None and B["latitude"] is not None
        d = km((A["latitude"], A["longitude"]),
               (B["latitude"], B["longitude"])) if both_geo else None
        if d is not None and d > 15:
            report["review"].append({**row, "why": f"distance {d:.0f}km"})
            continue
        corroborated = (ca and cb and ca == cb) or (d is not None and d <= 15)
        if len(fan) > 1 and not corroborated:
            report["review"].append({**row, "why": "ambiguous-ref uncorroborated"})
            continue
        keep, drop = ((A, B) if ((A["entry_count"] or 0), A["latitude"] is not None)
                      >= ((B["entry_count"] or 0), B["latitude"] is not None) else (B, A))
        report["merged"].append({**row, "survivor": keep["canonical_name"]})
        if apply:
            _fold_location(conn, keep["id"], drop["id"], drop["canonical_name"])
        done.update((ia, ib))
    if apply:
        conn.commit()
    _write_review(review_csv, report["review"],
                  ["a", "b", "county_a", "county_b", "channel", "why"])
    if not quiet:
        print(f"index merges: {len(report['merged'])} folded,"
              f" {len(report['review'])} for review", file=sys.stderr)
    return report


if __name__ == "__main__":
    raise SystemExit(main())
