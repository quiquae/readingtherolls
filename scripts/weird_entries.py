"""What is weird in the corpus, and whether the weirdness is the roll's or ours.

WHAT CAUSED IT. On 10 November 2026 the owner asked: "weird outlier
investigation? what are interestingly weird entries". Read for that, the
corpus holds two kinds of weird and they look alike from a distance. One is
the rolls' own: Henry III's polar bear fishing in the Thames on a cord
(Liberate Rolls, 4 November 1252), his elephant's house at the Tower, forty
feet by twenty (1 March 1255), Richard II's ostriches, licences to turn base
metal into gold. The other is the corpus's: the strangest numbers in it are
mostly our faults, and the itinerary test below finds the ones about places.

THE ITINERARY TEST. The king cannot be in two places at once, and his
chancery travelled with him. So an act placed hundreds of kilometres from
every act of the king's within three days is one of two things: the king
abroad while a regent sealed at Westminster (Bordeaux 1243, Ghent 1340,
real), or a place geocoded to the wrong homonym. Measured on the served
corpus, the second kind is common and the printed index names it at once:
`Kempton` holds 377 canonical acts drawn in Shropshire, and the editors
index it "Kempton, Kenyngton [co. Middlesex]"; `Rising` holds 99 drawn in
Lancashire, and the index says "See Castle Rising" (Norfolk); `Meilhan`
holds 188 acts of Henry III's Gascon campaign of 1254 drawn on the Isle of
Skye. Per act, the same test finds dates: it flags 24 acts placed in
Scotland and at Morpeth in 1273, when Edward I was abroad and not yet
crowned. All 24 are in the Patent Rolls of 1301-07, their regnal year reads
1, and their days follow his itinerary of 1303.

Read-only: the corpus is opened `?mode=ro` and nothing is written. Every
section says how much it read, so a section that matched nothing says so
instead of looking like a quiet corpus.

    python3 scripts/weird_entries.py <db> [--section all|curiosities|itinerary|text] [--top N]

Exit 0 when every section read something, 2 when any section read nothing.
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import math
import pathlib
import sys
from collections import Counter, defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from etl.canonical import canonical_sql  # noqa: E402
from etl.db import connect  # noqa: E402

# The curiosities, as FTS5 queries over entry_text. Each is a theme a reader
# could search for; the counts are canonical entries only (decision 1).
# Chosen by reading what they find, not by guessing: "lion" alone finds
# index pages and OCR junk, so it is asked beside "Tower"; "giant" mostly
# finds "grant" misread, so it is not asked at all.
CURIOSITIES = (
    ("the king's white bear", '"white bear"'),
    ("the king's elephant", "elephant"),
    ("leopards", "leopard*"),
    ("the lion in the Tower", 'lion AND tower'),
    ("ostriches", "ostrich*"),
    ("porpoise meat", "porpoise*"),
    ("alchemy", "alchem*"),
    ("turning metals into gold", "transmut* AND metal*"),
    ("sorcery", "sorcer*"),
    ("necromancy and art magic", "necromancy"),
    ("witchcraft", "witchcraft"),
    ("a game at ball", '"at ball"'),
    ("football", "football"),
    ("a chess board", '"chess board" OR "chess-boards"'),
    ("an earthquake", "earthquake"),
    ("a jester", "jester"),
    ("an anchoress", "anchoress"),
)

# The itinerary test's two numbers. Three days either side is the span a
# writ's teste can sit from the king's own day and still be his; 400 km is
# further than his household rode in that time.
WINDOW_DAYS = 3
FAR_KM = 400
MIN_NEIGHBOURS = 5


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2)
         * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))


def curiosities(conn, canon: str, top: int) -> int:
    """Print each theme's canonical hits; return how many themes matched."""
    print("CURIOSITIES (canonical entries matching each search)")
    found = 0
    for label, query in CURIOSITIES:
        rows = conn.execute(f"""
            SELECT e.slug, e.entry_date, rt.name AS roll,
                   snippet(entries_fts, 0, '[', ']', '...', 14) AS snip
            FROM entries_fts f
            JOIN entries e ON e.id = f.rowid
            JOIN roll_types rt ON rt.id = e.roll_type_id
            WHERE entries_fts MATCH ? AND {canon}
            ORDER BY e.entry_date IS NULL, e.entry_date, e.id""",
                            (query,)).fetchall()
        found += bool(rows)
        print(f"\n  {label}: {len(rows)} ({query})")
        for r in rows[:top]:
            print(f"    {r['entry_date'] or 'undated'}  /entry/{r['slug']}"
                  f"  [{r['roll']}]  {r['snip']}")
    print(f"\n  {found} of {len(CURIOSITIES)} searches matched something.")
    return found


def _placed_acts(conn, canon: str):
    """Every canonical act with a confident day and a place with a point."""
    out = []
    for r in conn.execute(f"""
            SELECT e.slug, e.entry_date, e.volume_id, l.id AS lid,
                   l.canonical_name, l.county, l.latitude, l.longitude
            FROM entries e JOIN locations l ON l.id = e.location_id
            WHERE {canon} AND e.entry_date IS NOT NULL
              AND e.date_confidence != 'uncertain'
              AND l.latitude IS NOT NULL AND l.longitude IS NOT NULL"""):
        try:
            day = dt.date.fromisoformat(r["entry_date"]).toordinal()
        except ValueError:
            continue
        out.append((day, r))
    return out


def _index_counties(conn, name: str) -> str:
    """What the printed General Index says the place is (decision 4).

    Asked by `name_fold`, the one indexed name column: asked by headword it
    read all 902,869 rows a place, and 625 places took minutes."""
    fold = "".join(ch for ch in name.lower() if "a" <= ch <= "z")
    rows = conn.execute("""
        SELECT county, see, entry_type FROM printed_index
        WHERE name_fold = ?
          AND entry_type IN ('place', 'cross_reference')""",
                        (fold,)).fetchall()
    counties = Counter(r["county"] for r in rows
                       if r["entry_type"] == "place" and r["county"])
    sees = Counter(r["see"] for r in rows
                   if r["entry_type"] == "cross_reference" and r["see"])
    parts = [f"{c} x{n}" for c, n in counties.most_common(4)]
    parts += [f"see {s}" for s, _ in sees.most_common(2)]
    return ", ".join(parts) if parts else "index silent"


def itinerary(conn, canon: str, top: int) -> int:
    """Places and acts too far from the rest of the king's itinerary."""
    acts = _placed_acts(conn, canon)
    by_day: dict[int, list] = defaultdict(list)
    for day, r in acts:
        by_day[day].append((r["lid"], r["latitude"], r["longitude"]))
    days = sorted(by_day)
    print("ITINERARY (an act far from every other place within "
          f"{WINDOW_DAYS} days)")
    print(f"  read {len(acts)} canonical acts with a confident day and a "
          f"placed location, on {len(days)} days")

    nearest: dict[int, list] = defaultdict(list)
    meta: dict[int, tuple] = {}
    flagged = Counter()
    flag_slugs: dict[tuple, list] = defaultdict(list)
    judged = 0
    for day, r in acts:
        lid, lat, lon = r["lid"], r["latitude"], r["longitude"]
        meta[lid] = (r["canonical_name"], r["county"])
        best = None
        lats, lons = [], []
        i = bisect.bisect_left(days, day - WINDOW_DAYS)
        while i < len(days) and days[i] <= day + WINDOW_DAYS:
            for lid2, lat2, lon2 in by_day[days[i]]:
                if lid2 == lid:
                    continue
                d = km(lat, lon, lat2, lon2)
                best = d if best is None or d < best else best
                lats.append(lat2)
                lons.append(lon2)
            i += 1
        if best is not None:
            nearest[lid].append(best)
        if len(lats) >= MIN_NEIGHBOURS:
            judged += 1
            lats.sort()
            lons.sort()
            mid = km(lat, lon, lats[len(lats) // 2], lons[len(lons) // 2])
            if mid > FAR_KM:
                key = (lid, r["entry_date"][:4])
                flagged[key] += 1
                flag_slugs[key].append(r["slug"])

    linked = dict(conn.execute(f"""
        SELECT e.location_id, count(*) FROM entries e
        WHERE {canon} AND e.location_id IS NOT NULL
        GROUP BY e.location_id""").fetchall())
    places = []
    for lid, dists in nearest.items():
        if len(dists) >= 3:
            dists.sort()
            places.append((dists[len(dists) // 2], len(dists), lid))
    places.sort(reverse=True)
    print(f"\n  PLACES by the median distance from each of their acts to the"
          f" nearest act at another place ({len(places)} places with 3 or"
          f" more such acts):")
    for median, n, lid in places[:top]:
        name, county = meta[lid]
        print(f"    {median:5.0f} km  {n:4d} of {linked.get(lid, 0):4d} acts"
              f"  #{lid} {name} (stored: {county or 'no county'})  "
              f"index: {_index_counties(conn, name)}")

    print(f"\n  ACTS more than {FAR_KM} km from the middle of the other "
          f"places within {WINDOW_DAYS} days ({judged} acts had "
          f"{MIN_NEIGHBOURS} or more such neighbours; "
          f"{sum(flagged.values())} flagged), by place and year:")
    for (lid, year), n in flagged.most_common(top):
        name, county = meta[lid]
        print(f"    {n:4d}  {year}  #{lid} {name} ({county or 'no county'})"
              f"  e.g. /entry/{flag_slugs[(lid, year)][0]}")
    return len(acts)


def text_outliers(conn, canon: str, top: int) -> int:
    """The longest entries, the most people, and the calendar's odd days."""
    n = conn.execute(f"SELECT count(*) FROM entries e WHERE {canon}"
                     ).fetchone()[0]
    print(f"TEXT (read {n} canonical entries)")
    print("\n  LONGEST (characters): an entry this long is rarely one act")
    for r in conn.execute(f"""
            SELECT e.slug, length(e.entry_text) AS n, e.entry_date
            FROM entries e WHERE {canon}
            ORDER BY length(e.entry_text) DESC LIMIT ?""", (top,)):
        print(f"    {r['n']:7d}  {r['entry_date'] or 'undated'}  "
              f"/entry/{r['slug']}")
    print("\n  MOST PEOPLE linked to one entry")
    for r in conn.execute(f"""
            SELECT e.slug, count(*) AS n, e.entry_date
            FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id
            WHERE {canon} GROUP BY ep.entry_id
            ORDER BY n DESC LIMIT ?""", (top,)):
        print(f"    {r['n']:5d}  {r['entry_date'] or 'undated'}  "
              f"/entry/{r['slug']}")
    christmas = conn.execute(f"""
        SELECT count(*) FROM entries e WHERE {canon}
          AND e.date_confidence != 'uncertain'
          AND substr(e.entry_date, 6, 5) = '12-25'""").fetchone()[0]
    leap = conn.execute(f"""
        SELECT count(*), sum(e.year % 4 != 0) FROM entries e WHERE {canon}
          AND substr(e.entry_date, 6, 5) = '02-29'""").fetchone()
    print(f"\n  CHRISTMAS DAY: {christmas} canonical acts dated 25 December")
    print(f"  29 FEBRUARY: {leap[0]} acts, {leap[1] or 0} of them in a year "
          f"the Julian calendar gives no leap day")
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus to read (opened read-only)")
    ap.add_argument("--section", default="all",
                    choices=("all", "curiosities", "itinerary", "text"))
    ap.add_argument("--top", type=int, default=12,
                    help="rows to print per list (every count is whole)")
    args = ap.parse_args(argv)
    conn = connect(args.db, readonly=True)
    canon = canonical_sql(conn, "e")
    sections = {"curiosities": curiosities, "itinerary": itinerary,
                "text": text_outliers}
    wanted = list(sections) if args.section == "all" else [args.section]
    read_nothing = []
    for name in wanted:
        print()
        if not sections[name](conn, canon, args.top):
            read_nothing.append(name)
    if read_nothing:
        print(f"\nREAD NOTHING in: {', '.join(read_nothing)}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
