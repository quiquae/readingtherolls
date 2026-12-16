"""The places drawn at a homonym, and the place the editors' index gives.

WHAT CAUSED IT. On 10 November 2026 `scripts/weird_entries.py --section
itinerary` asked where each act's place sits against every other act the
king sealed within three days, and 18 locations holding 1,286 canonical acts
sat hundreds of kilometres from all of them: Kempton drawn in Shropshire
(377 acts; the printed index says co. Middlesex), Meilhan on the Isle of
Skye (188 acts of Henry III's Gascon campaign of 1254), Newburgh in Fife
(139; the index says co. York), Rising in Lancashire (99; "See Castle
Rising"). 16 of the 18 are `os_gazetteer` first hits, an Ordnance Survey
name that never asked the printed General Index (decision 4); Walton and
Kingscliffe are Wikidata items of the same name.

THE PLACES THE ITINERARY CANNOT SEE. On 11 November 2026 the same file took
the other kind: a place abroad drawn in England while the king was abroad.
The regent sealed at Westminster and Windsor in the same weeks, so an act
drawn in Somerset sits beside the regent's and looks English: Bazas (192
canonical acts of Henry III's Gascon campaigns) is drawn in Somerset,
Benauge in Norfolk, La Sauve Majeure in Leicestershire, Boulogne and
Wissant in Suffolk. `--absences` finds them by the kings' known absences
abroad (`ABSENCES`): a location drawn in Britain whose dated crown acts fall
inside one at least half the time. That only chooses which to ask; the
index decides each, and the regent's own seats (Kennington, Berkhamsted,
Andover) are asked and left, because the index prints them in England.

This proposes, one row per location, the place to draw it at, into
`data/aalt/homonym_places.csv` at status `proposed` (decision 5). Nothing in
the corpus is written, and nothing reads the file yet: a ledgered write of
`locations.county`, `latitude` and `longitude`, with a revert, is the next
item. `etl.placelink --place` cannot be that write as it stands, because it
refuses a location another pass placed.

Each row carries three things from three places:

1. **What the index says**, read here from `printed_index`: every row whose
   headword begins with the location's name, in the volumes its canonical
   acts are filed in first, then in every volume, and a cross-reference from
   the name followed once ("Rising. See Castle Rising."). A county is the
   row's own, or a `co.` or a bracket in its headword or description
   ("Buckden. co. Huntingdon", "Cognac ... Connak [Charente]").
2. **The point** (`PROPOSED`): a Wikidata item's P625, read with curl on
   2026-11-10 and entered as read, with its id. Where the corpus already
   holds a row for the place (`same_as`: Castle Rising, King's Cliffe) the
   row says so, because a fold may be the remedy rather than a new point. A
   proposal whose county the index contradicts is refused (`REFUSED`), and
   a place the index does not settle is proposed with no point
   (`UNSETTLED`).
3. **The itinerary, a witness the proposal never reads**: for each act with
   a confident day, the distance to the nearest act at another place within
   three days (none of these 18), from the stored point and from the
   proposed one. An act nearer the stored point and out of a household's
   reach of the proposed one is reported, not hidden: another place shares
   the row (`Rome` holds two Close Roll acts whose place reads `From`).
   Inside a king's known absence the test can confirm a point abroad and
   cannot refute it: the acts beside it may be the regent's at home, so an
   act there nearer the stored point is counted apart, not judged (Bazas:
   109 of its 112 acts sit nearer Somerset, because the regent's are the
   only acts placed that week).

Read-only: the corpus is opened `?mode=ro`. Usage:

    python3 scripts/homonym_places.py <db>                 # the report
    python3 scripts/homonym_places.py <db> --write-ledger  # and the CSV
    python3 scripts/homonym_places.py <db> --absences      # who to ask next

A rerun adds only rows the file lacks and never touches a row a person has
decided (`etl.io.upsert_decision_csv`). Exit 0, or 2 when a location named
here is missing from the corpus or the itinerary judged none of its acts
for a reason other than a king's absence; `--absences` exits 2 when it read
no dated crown act.
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import os
import pathlib
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from etl.canonical import canonical_sql  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.io import upsert_decision_csv  # noqa: E402
from etl.itemtypes import issued_by_crown  # noqa: E402
from scripts.weird_entries import FAR_KM, WINDOW_DAYS, km  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
LEDGER = os.path.join(ROOT, "data", "aalt", "homonym_places.csv")
PROPOSER = "scripts/homonym_places.py"

PROPOSED_VERDICT = "proposed"
UNSETTLED = "unsettled"
REFUSED = "refused: the index says another county"


@dataclass(frozen=True)
class Point:
    """A place to draw a location at, as an authority gives it."""
    county: str        # the corpus's own label for the county or country
    lat: float
    lon: float
    source: str        # wikidata:Q<id>
    authority: str     # the item's label and description, as read
    same_as: int | None = None   # a location row the corpus has for it
    basis: str = ""    # what places it, where the index does not


# Read from Wikidata with curl on 2026-11-10 (wbsearchentities, then P625 by
# SPARQL); the label and description are Wikidata's. The county is the
# corpus's existing label: Bordeaux's "Gascony" for the duchy, Paris's and
# Pontoise's "France" for the rest of France, "Italy" for Rome.
PROPOSED: dict[int, Point] = {
    240: Point("Middlesex", 51.418, -0.405, "wikidata:Q6387153",
               "Kempton Park, manor in the United Kingdom"),
    1475: Point("Gascony", 44.521388888, 0.033611111, "wikidata:Q674907",
                "Meilhan-sur-Garonne, commune in Lot-et-Garonne, France"),
    99: Point("Yorkshire", 54.1812, -1.16984, "wikidata:Q7017185",
              "Newburgh Priory, Grade I listed country house in North"
              " Yorkshire, England, UK"),
    721: Point("Huntingdonshire", 52.293446, -0.252419, "wikidata:Q1951638",
               "Buckden, village and civil parish in Cambridgeshire, UK"),
    3659: Point("Norfolk", 52.7945, 0.4694, "wikidata:Q4218940",
                "Castle Rising, village and civil parish in Norfolk, England",
                same_as=758),
    767: Point("Middlesex", 51.5132, -0.1104, "wikidata:Q1429312",
               "Temple Church, London, 12th-century church in London built"
               " for and by the Knights Templar",
               basis="the index is silent; the name says London, and London"
                     " carries Middlesex in this corpus"),
    616: Point("Northamptonshire", 52.566, -0.519, "wikidata:Q6412879",
               "King's Cliffe, village and civil parish in"
               " Northamptonshire, England", same_as=619),
    814: Point("Flintshire", 53.244, -3.132, "wikidata:Q1428848",
               "Flint, town in Wales, United Kingdom"),
    959: Point("Italy", 41.893055555, 12.482777777, "wikidata:Q220",
               "Rome, capital and largest city of Italy",
               basis="the index is silent; the acts are papal letters,"
                     " which the king's itinerary cannot judge"),
    1433: Point("Gascony", 45.1271231, -0.6635964, "wikidata:Q202562",
                "Blaye, commune in Gironde, France"),
    1405: Point("Essex", 51.8768, 0.5142, "wikidata:Q2261341",
                "Rayne, village and civil parish in Essex, UK"),
    3878: Point("France", 49.1425, 2.286388888, "wikidata:Q243212",
                "Beaumont-sur-Oise, commune in Val-d'Oise, France"),
    974: Point("Northamptonshire", 52.6352, -0.359144, "wikidata:Q17641099",
               "Torpel's Manor, castle and manor house in Bainton,"
               " Peterborough, Cambridgeshire, England, UK"),
    1482: Point("France", 45.695833333, -0.329166666, "wikidata:Q285",
                "Cognac, commune in Charente, New Aquitaine, France"),
    837: Point("France", 49.891944444, 2.297777777, "wikidata:Q41604",
               "Amiens, commune in Somme, France"),
    # Read the same way on 2026-11-11: places abroad drawn in Britain, found
    # by the kings' absences (`--absences`), and one English homonym the
    # same list found (Southwick, drawn in Wiltshire). Saintonge takes
    # "France", as Cognac does: the index prints it Charente Inférieure.
    1442: Point("Gascony", 44.431111111, -0.211666666, "wikidata:Q208427",
                "Bazas, commune in Gironde, France"),
    1430: Point("France", 45.745277777, -0.634444444, "wikidata:Q191126",
                "Saintes, commune in Charente-Maritime, France"),
    1429: Point("France", 45.580277777, -0.548055555, "wikidata:Q741626",
                "Pons, commune in Charente-Maritime, France"),
    1474: Point("Gascony", 44.6646, -0.267835, "wikidata:Q15940040",
                "Château de Benauge, château fort français, in Arbis"),
    1446: Point("Gascony", 44.4975, -0.79, "wikidata:Q243891",
                "Belin-Béliet, commune in Gironde, France"),
    1473: Point("Gascony", 44.663611111, -0.352222222, "wikidata:Q578525",
                "Rions, commune in Gironde, France"),
    1436: Point("Gascony", 44.768677777, -0.311780555, "wikidata:Q333984",
                "Grande-Sauve Abbey, abbey located in Gironde, in France",
                basis="the index files it under Sauve Majeure, without the"
                      " article: \"Sauve Majeure, la (Gironde. France],"
                      " abbey\", and \"Silva Major. See Sauve Majeure.\""),
    144: Point("France", 50.725555555, 1.613888888, "wikidata:Q81997",
               "Boulogne-sur-Mer, French commune in Pas-de-Calais,"
               " Hauts-de-France"),
    1491: Point("France", 50.885277777, 1.662777777, "wikidata:Q316447",
                "Wissant, commune in Pas-de-Calais, France"),
    3653: Point("France", 50.885277777, 1.662777777, "wikidata:Q316447",
                "Wissant, commune in Pas-de-Calais, France", same_as=1491,
                basis="the index files no Whitsand of its own: \"Whitsand."
                      " See Wissant.\" in eight volumes, and Wissant's rows"
                      " print [Pas de Calais]"),
    170: Point("France", 49.434166666, 2.0875, "wikidata:Q174257",
               "Beauvais, French commune in Oise"),
    1219: Point("Hampshire", 50.8717, -1.10711, "wikidata:Q7571472",
                "Southwick Priory, Grade I listed priory in Southwick,"
                " Hampshire, England, UK"),
}

# Proposed with no point: the index does not settle which place of the name
# the acts were sealed at, and a guess would be a fabricated place.
OPEN: dict[int, str] = {
    134: "the acts' own volumes' indexes are silent and the index names"
         " Waltons in several counties; July 1338 is Edward III at the mouth"
         " of the Orwell before sailing, where Walton (Suffolk, by"
         " Felixstowe) and Walton-on-the-Naze (Essex, wikidata:Q1818988) lie"
         " about 15 km apart, too near for the itinerary to tell apart",
    605: "the acts' own volumes' indexes name a Kingston in Cambridgeshire"
         " (fine roll, 1299) and one in Somerset (close roll, 1329), and the"
         " corpus holds Kingston on Thames (#960), Kingston Lacy (#1342) and"
         " Kingston-on- Hull (#3795): the row holds acts at more than one"
         " Kingston, and splitting it is a relink, not a point",
    1431: "the index is silent; Tonnay-Charente (wikidata:Q390905) and"
          " Tonnay-Boutonne (wikidata:Q666557) are both in Saintonge, about"
          " 15 km apart, too near for the itinerary to tell apart",
}

LOCATIONS = tuple(sorted(set(PROPOSED) | set(OPEN)))

# The kings' known absences abroad: `etl.aalt.reigns.ABSENCES`, where
# `etl.inqmiscdate --witnesses` reads them too.
from etl.aalt.reigns import ABSENCES  # noqa: E402

# Half or more of a location's dated crown acts inside an absence. The
# regent's seats come in too (Kennington 2,145 of 2,310): the index sends
# them home, so the bar only has to keep a place sealed at all seasons out.
ABSENT_SHARE = 0.5


def in_britain(lat: float, lon: float) -> bool:
    """A point in Great Britain, by a crude outline: Ireland, the Channel
    Islands and the French coast from Normandy to Calais are left out."""
    if not (49.85 <= lat <= 61.0 and -8.8 <= lon <= 1.9):
        return False
    if lon < -5.5 and lat < 55.2:       # Ireland
        return False
    if lon > 1.45 and lat < 51.1:       # Boulogne, Wissant, Calais
        return False
    return not (lon > 0.3 and lat < 50.8)   # Dieppe, Normandy, Picardy

# An index county, folded to letters, as this corpus labels it. Only words
# the editors print are here; anything else is compared as printed.
_COUNTY_WORDS = {
    "york": "Yorkshire", "hunting": "Huntingdonshire",
    "huntingdon": "Huntingdonshire", "hunts": "Huntingdonshire",
    "hunt": "Huntingdonshire", "norf": "Norfolk", "northants":
    "Northamptonshire", "northampton": "Northamptonshire", "flint":
    "Flintshire", "flynt": "Flintshire", "exsex": "Essex", "middx":
    "Middlesex", "cumb": "Cumberland", "derby": "Derbyshire",
    "gironde": "Gascony", "gascony": "Gascony", "lotetgaronne": "Gascony",
    "charente": "France", "charenteinf": "France",
    "charenteinfrieure": "France", "charenteinferieure": "France",
    "pasdecalais": "France",
    "oise": "France", "somme": "France", "france": "France",
    "southampton": "Hampshire", "hants": "Hampshire",
}

# `co.` as the editors print it, and as Tesseract reads it ("oo.", "eo.").
_CO = re.compile(r"\b(?:co|oo|eo|CO)\.\s*([A-Z][A-Za-z]+)")
_BRACKET = re.compile(r"[\[(]\s*(?:co\.\s*)?([A-Z][^\]\[(),;}]*)")
_NAME_END = re.compile(r"[\[(.,;:]| (?:co|oo|eo)\. ")


def fold(text: str | None) -> str:
    """Letters only, lower case: `printed_index.name_fold`'s rule."""
    return "".join(ch for ch in (text or "").lower() if "a" <= ch <= "z")


def head_name(headword: str) -> str:
    """The place name a headword begins with: "Buckden. oo. Huntingdon"
    -> "Buckden", "Beaumont sur Oise [Oise]" -> "Beaumont sur Oise"."""
    return _NAME_END.split(headword or "", 1)[0].strip(" ‘'_")


def county_printed(row: dict) -> str:
    """The county or region an index row prints, or ""."""
    if (row.get("county") or "").strip():
        return row["county"].strip()
    for text in (row.get("headword") or "", row.get("description") or ""):
        m = _CO.search(text) or _BRACKET.search(text)
        if m:
            return m.group(1)
    return ""


def as_label(county: str) -> str:
    """An index county as this corpus labels it ("Hunting" ->
    "Huntingdonshire"); a word not known here comes back as printed."""
    return _COUNTY_WORDS.get(fold(county), county.strip())


def index_rows(conn, name: str, volumes: set[str] | None) -> list[dict]:
    """Index rows whose headword begins with `name`, in `volumes` (None:
    every volume). Asked by `name_fold` as a range, so the index is used."""
    f = fold(name)
    sql = ("SELECT volume_ia_id, headword, entry_type, county, description,"
           " see, leaf FROM printed_index WHERE name_fold >= ? AND"
           " name_fold < ?")
    rows = [dict(r) for r in conn.execute(sql, (f, f + "{"))]
    return [r for r in rows if fold(head_name(r["headword"])) == f
            and (volumes is None or r["volume_ia_id"] in volumes)]


def index_says(conn, name: str, volumes: dict[str, int]) -> dict:
    """What the printed index says the place is: the counties its rows
    print in the acts' own volumes (each counted by the acts filed in that
    volume, since a volume's index speaks for its own acts) and in every
    volume (by rows), and where each was read.

    A cross-reference from the name is followed once, and only to a fuller
    name ("Rising. See Castle Rising."): "Kingscliffe. See Cliffe." sends to
    every Cliffe, and Cliffe in Kent is not King's Cliffe."""
    out = {"own": Counter(), "all": Counter(), "see": Counter(),
           "where": []}
    f = fold(name)
    for scope, vols in (("own", set(volumes)), ("all", None)):
        for r in index_rows(conn, name, vols):
            weight = volumes.get(r["volume_ia_id"], 0) if scope == "own" else 1
            if r["entry_type"] == "cross_reference" and r.get("see"):
                target = r["see"].strip()
                out["see"][target] += 1
                if f not in fold(target) or fold(target) == f:
                    continue
                for t in index_rows(conn, target, {r["volume_ia_id"]}):
                    c = county_printed(t)
                    if c and t["entry_type"] != "cross_reference":
                        out[scope][as_label(c)] += weight
                continue
            c = county_printed(r)
            if c:
                out[scope][as_label(c)] += weight
                if scope == "own":
                    out["where"].append(
                        f"{r['headword'].strip()} [{c}], leaf {r['leaf']} of"
                        f" {r['volume_ia_id']}")
    return out


def index_county(said: dict) -> tuple[str, str]:
    """-> (the index's county, where it comes from); ("", "index silent")
    when no row of the name prints one."""
    for scope, label in (("own", "index: the acts' own volumes"),
                         ("all", "index: other volumes")):
        if said[scope]:
            (county, n), = said[scope].most_common(1)
            return county, label
    return "", "index silent"


def summary(said: dict) -> str:
    """The index's evidence, in one cell."""
    parts = []
    for scope, label, unit in (("own", "the acts' own volumes", "acts"),
                               ("all", "every volume", "rows")):
        if said[scope]:
            parts.append(label + ": " + ", ".join(
                f"{c} {n} {unit}" for c, n in said[scope].most_common(5)))
    if said["see"]:
        parts.append("see " + ", ".join(sorted(said["see"])))
    if said["where"]:
        parts.append("read at " + "; ".join(said["where"][:4]))
    return "; ".join(parts) or "silent"


def witness(conn, canon: str, points: dict[int, tuple | None],
            exclude: set[int]) -> dict[int, dict]:
    """For each location in `points`, each act with a confident day: the
    nearest act within `WINDOW_DAYS` at a place not in `exclude`, from the
    stored point and from the proposed one (None: stored only).

    An act inside a king's known absence, for a proposed point abroad, is
    judged only where it sits nearer the proposed point; otherwise it is
    counted in `away` and not judged, because the acts beside it may be the
    regent's at home, which put any place abroad far from every act."""
    acts = crown_acts(conn, canon)
    others: dict[int, list] = defaultdict(list)
    mine: dict[int, list] = defaultdict(list)
    stored: dict[int, tuple] = {}
    for day, r in acts:
        if r["lid"] in points:
            mine[r["lid"]].append(day)
            stored[r["lid"]] = (r["latitude"], r["longitude"])
        elif r["lid"] not in exclude:
            others[day].append((r["latitude"], r["longitude"]))
    days = sorted(others)
    spans = absence_spans()
    out = {}
    for lid, proposed in points.items():
        near_s, near_p, nearer, farther, beyond = [], [], 0, 0, 0
        away = 0
        abroad = bool(proposed) and not in_britain(*proposed)
        for day in mine.get(lid, ()):
            best_s = best_p = None
            i = bisect.bisect_left(days, day - WINDOW_DAYS)
            while i < len(days) and days[i] <= day + WINDOW_DAYS:
                for lat, lon in others[days[i]]:
                    d = km(*stored[lid], lat, lon)
                    best_s = d if best_s is None or d < best_s else best_s
                    if proposed:
                        d = km(*proposed, lat, lon)
                        best_p = d if best_p is None or d < best_p else best_p
                i += 1
            if abroad and absence_of(day, spans) and not (
                    best_s is not None and best_p < best_s):
                away += 1
                continue
            if best_s is None:
                continue
            near_s.append(best_s)
            if proposed:
                near_p.append(best_p)
                nearer += best_p < best_s
                farther += best_p > best_s
                # out of the household's reach from the proposed point and
                # nearer the stored one: this act is not at the proposed place
                beyond += best_p > best_s and best_p > FAR_KM
        out[lid] = {"judged": len(near_s), "stored_km": _median(near_s),
                    "proposed_km": _median(near_p) if proposed else None,
                    "nearer": nearer, "farther": farther, "beyond": beyond,
                    "away": away}
    return out


def crown_acts(conn, canon: str) -> list[tuple[int, dict]]:
    """-> (day, row) for every canonical act of the crown with a confident
    day at a placed location. A papal letter is no act of the king's
    itinerary (`etl.itemtypes.issued_by_crown`): measured against the
    king's acts, Rome's letters sit nearer Frome than Rome."""
    out = []
    for r in conn.execute(f"""
            SELECT e.entry_date, rt.code AS roll, l.id AS lid,
                   l.latitude, l.longitude
            FROM entries e JOIN locations l ON l.id = e.location_id
            JOIN roll_types rt ON rt.id = e.roll_type_id
            WHERE {canon} AND e.entry_date IS NOT NULL
              AND e.date_confidence != 'uncertain'
              AND l.latitude IS NOT NULL AND l.longitude IS NOT NULL"""):
        if not issued_by_crown(r["roll"]):
            continue
        try:
            day = dt.date.fromisoformat(r["entry_date"]).toordinal()
        except ValueError:
            continue
        out.append((day, r))
    return out


def absence_spans() -> list[tuple[int, int, str]]:
    """`ABSENCES` as (first day, last day, "king year"), by first day."""
    return sorted((dt.date.fromisoformat(a).toordinal(),
                   dt.date.fromisoformat(b).toordinal(), f"{king} {a[:4]}")
                  for king, _where, a, b in ABSENCES)


def absence_of(day: int, spans: list[tuple[int, int, str]]) -> str | None:
    """The absence a day (an ordinal) falls in, or None. The spans do not
    overlap, so the one that began last before the day is the only one."""
    i = bisect.bisect_right([s[0] for s in spans], day) - 1
    return spans[i][2] if i >= 0 and day <= spans[i][1] else None


def absent_abroad(conn, canon: str,
                  share: float = ABSENT_SHARE) -> tuple[int, list[dict]]:
    """-> (dated crown acts read, one row per location drawn in Britain
    whose dated crown acts fall inside a known absence at least `share` of
    the time, most such acts first). The itinerary test cannot see these:
    the regent's acts at home sit beside them."""
    spans = absence_spans()
    seen: dict[int, list] = defaultdict(lambda: [0, 0, Counter()])
    acts = crown_acts(conn, canon)
    for day, r in acts:
        if not in_britain(r["latitude"], r["longitude"]):
            continue
        tally = seen[r["lid"]]
        tally[0] += 1
        absence = absence_of(day, spans)
        if absence:
            tally[1] += 1
            tally[2][absence] += 1
    out = [{"location_id": lid, "dated": n, "inside": k,
            "absences": ", ".join(f"{a} ({m})" for a, m in by.most_common(3))}
           for lid, (n, k, by) in seen.items() if k and k / n >= share]
    out.sort(key=lambda r: (-r["inside"], r["location_id"]))
    return len(acts), out


def volumes_of(conn, canon: str, lid: int) -> dict[str, int]:
    """The volumes a location's canonical acts are filed in, by count."""
    return {code.split("/ia_", 1)[-1]: n for code, n in conn.execute(
        f"SELECT v.volume_code, count(*) FROM entries e JOIN volumes v"
        f" ON v.id = e.volume_id WHERE e.location_id = ? AND {canon}"
        f" GROUP BY v.volume_code", (lid,))}


def report_absences(conn, canon: str) -> int:
    """Print `absent_abroad` with what the index says of each. Exit 2 when
    no dated crown act was read, 0 otherwise."""
    read, rows = absent_abroad(conn, canon)
    print(f"{len(rows)} locations drawn in Britain hold half or more of"
          f" their dated crown acts inside a king's known absence abroad"
          f" ({read} dated crown acts at placed locations read)")
    for r in rows:
        lid = r["location_id"]
        loc = conn.execute("SELECT canonical_name, county FROM locations"
                           " WHERE id=?", (lid,)).fetchone()
        county, county_from = index_county(index_says(
            conn, loc["canonical_name"], volumes_of(conn, canon, lid)))
        print(f"  #{lid:>5} {loc['canonical_name'][:24]:24} {r['inside']:>4}"
              f" of {r['dated']:<4} drawn {loc['county'] or '-':16} index"
              f" {county or 'silent'} ({county_from});"
              f" {'in' if lid in LOCATIONS else 'NOT in'} the ledger;"
              f" {r['absences']}")
    return 0 if read else 2


def _median(xs: list[float]) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return xs[len(xs) // 2]


def itinerary_says(w: dict, proposed: bool) -> str:
    """What the itinerary witness shows for one row, in words."""
    away = w.get("away", 0)
    falls = "falls" if away == 1 else "fall"
    if not w["judged"]:
        if away:
            return (f"cannot judge: {'its one act' if away == 1 else f'its {away} acts'}"
                    f" {falls} inside a king's absence abroad, none nearer"
                    f" the proposed point than the stored one, where the acts"
                    f" beside {'it' if away == 1 else 'them'} may be the"
                    f" regent's at home")
        return "judged none of its acts"
    said = _itinerary_judged(w, proposed)
    if away:
        said += (f"; {away} more {falls} inside a king's absence abroad"
                 f" nearer the stored point, where the acts beside them may"
                 f" be the regent's at home, and are not judged")
    return said


def _itinerary_judged(w: dict, proposed: bool) -> str:
    stored, prop = w["stored_km"], w["proposed_km"]
    if not proposed:
        return (f"the stored point is a median {stored:.0f} km from the"
                f" nearest act of the king's within {WINDOW_DAYS} days"
                f" ({w['judged']} acts)")
    if stored > FAR_KM and prop > FAR_KM:
        return (f"cannot judge: the king's other acts within {WINDOW_DAYS}"
                f" days are over {FAR_KM} km from both points (median"
                f" {stored:.0f} and {prop:.0f} km), the king abroad while the"
                f" regent sealed at home")
    out = (f"the proposed point is nearer the king's other acts for"
           f" {w['nearer']} of {w['judged']} acts (median {prop:.0f} km,"
           f" stored {stored:.0f} km)")
    if w["beyond"]:
        out += (f"; {w['beyond']} sit nearer the stored point and over"
                f" {FAR_KM} km from the proposed one: they are not at the"
                f" proposed place, another place shares the row")
    elif w["farther"]:
        out += (f"; {w['farther']} sit nearer the stored point, every one"
                f" within {FAR_KM} km of the proposed one, a day or three's"
                f" ride")
    return out


def _km(x: float | None) -> str:
    return "" if x is None else f"{x:.0f}"


FIELDS = ["location_id", "slug", "name", "canonical_acts", "stored_county",
          "stored_point", "stored_source", "index_says", "county_from",
          "index_county", "county", "latitude", "longitude", "source",
          "authority", "same_as", "acts_judged", "nearest_km_stored",
          "nearest_km_proposed", "acts_nearer", "acts_farther",
          "acts_beyond_reach",
          "itinerary_says", "verdict",
          "why", "status", "proposed_by", "decided_by", "note"]


def proposals(conn, canon: str) -> tuple[list[dict], list[int]]:
    """-> (one row per location, the ids missing from this corpus)."""
    rows, missing, places = [], [], {}
    for lid in LOCATIONS:
        loc = conn.execute("SELECT * FROM locations WHERE id=?",
                           (lid,)).fetchone()
        if loc is None:
            missing.append(lid)
            continue
        vols = volumes_of(conn, canon, lid)
        acts = conn.execute(f"SELECT count(*) FROM entries e WHERE"
                            f" e.location_id = ? AND {canon}",
                            (lid,)).fetchone()[0]
        said = index_says(conn, loc["canonical_name"], vols)
        county, county_from = index_county(said)
        point = PROPOSED.get(lid)
        if point is None:
            verdict, why = UNSETTLED, OPEN[lid]
        elif county and county != point.county:
            verdict = REFUSED
            why = (f"the index prints {county} ({county_from}), the"
                   f" authority's place is in {point.county}")
            point = None
        else:
            verdict = PROPOSED_VERDICT
            why = (f"the index prints {county} ({county_from})" if county
                   else point.basis)
        places[lid] = (point.lat, point.lon) if point else None
        rows.append({
            "location_id": str(lid), "slug": loc["slug"],
            "name": loc["canonical_name"], "canonical_acts": str(acts),
            "stored_county": loc["county"] or "",
            "stored_point": (f"{loc['latitude']:.4f}, {loc['longitude']:.4f}"
                             if loc["latitude"] is not None else ""),
            "stored_source": loc["geocoding_source"] or "",
            "index_says": summary(said), "county_from": county_from,
            "index_county": county,
            "county": point.county if point else "",
            "latitude": f"{point.lat}" if point else "",
            "longitude": f"{point.lon}" if point else "",
            "source": point.source if point else "",
            "authority": point.authority if point else "",
            "same_as": str(point.same_as) if point and point.same_as else "",
            "verdict": verdict, "why": why, "status": "proposed",
            "proposed_by": PROPOSER, "decided_by": "", "note": ""})
    seen = witness(conn, canon, places, exclude=set(LOCATIONS))
    for row in rows:
        w = seen[int(row["location_id"])]
        row.update({"acts_judged": str(w["judged"]),
                    "nearest_km_stored": _km(w["stored_km"]),
                    "nearest_km_proposed": _km(w["proposed_km"]),
                    "acts_nearer": str(w["nearer"]) if places[
                        int(row["location_id"])] else "",
                    "acts_farther": str(w["farther"]) if places[
                        int(row["location_id"])] else "",
                    "acts_beyond_reach": str(w["beyond"]) if places[
                        int(row["location_id"])] else "",
                    "itinerary_says": itinerary_says(
                        w, bool(places[int(row["location_id"])]))})
    return rows, missing


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus to read (opened read-only)")
    ap.add_argument("--write-ledger", action="store_true",
                    help=f"add the rows the ledger lacks ({LEDGER})")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--absences", action="store_true",
                    help="list the locations drawn in Britain whose dated"
                         " crown acts fall mostly inside a king's known"
                         " absence abroad, with what the index says")
    args = ap.parse_args(argv)
    conn = connect(args.db, readonly=True)
    canon = canonical_sql(conn, "e")
    if args.absences:
        return report_absences(conn, canon)
    rows, missing = proposals(conn, canon)
    print(f"{len(rows)} of {len(LOCATIONS)} locations read; "
          f"{sum(int(r['canonical_acts']) for r in rows)} canonical acts")
    for r in rows:
        print(f"  #{r['location_id']:>4} {r['name'][:20]:20} "
              f"{r['canonical_acts']:>4} acts  {r['stored_county'] or '-':14}"
              f" -> {r['county'] or '-':16} {r['verdict']:9}  "
              f"itinerary {r['nearest_km_stored'] or '-'} km -> "
              f"{r['nearest_km_proposed'] or '-'} km "
              f"({r['acts_nearer'] or '-'} nearer, "
              f"{r['acts_farther'] or '-'} farther, of "
              f"{r['acts_judged']})")
        print(f"         {r['county_from']}: {r['index_says'][:150]}")
        print(f"         itinerary: {r['itinerary_says']}")
    if args.write_ledger:
        added = upsert_decision_csv(args.ledger, FIELDS, rows, ("slug",))
        print(f"{added} rows added to {args.ledger}")
    if missing:
        print(f"MISSING from this corpus: {missing}")
    # A row whose every act fell inside a king's absence says so ("cannot
    # judge"): the witness's known blind spot, not a check that read nothing.
    unjudged = [r["location_id"] for r in rows if r["acts_judged"] == "0"
                and not r["itinerary_says"].startswith("cannot judge")]
    if unjudged:
        print(f"THE ITINERARY JUDGED NONE of the acts of {unjudged}")
    return 2 if missing or unjudged else 0


if __name__ == "__main__":
    sys.exit(main())
