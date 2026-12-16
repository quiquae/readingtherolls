"""Corpus outlier report: the standing hunt for defects wearing normal shapes.

The "ITI family" was found by noticing a family whose members were all
misread numerals. The lesson generalises: a defect that survives review
usually looks ordinary in the aggregate and impossible only in the tails. So
this measures the tails and names what it finds, on demand, after every
reparse rather than once.

It only ever REPORTS. Nothing here edits the corpus; the repairs it points
at live in etl.people (person purges), etl.aalt.parse_djvu (page geometry)
and the curated decision files.

    python3 -m etl.quality data/rolls.db            # human-readable
    python3 -m etl.quality data/rolls.db --json     # for a dashboard
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from etl.db import connect as db_connect, table_exists

# A life longer than this is not a life: the record gathers several people.
IMPOSSIBLE_SPAN_YEARS = 90
# Britain, Ireland and the near Continent, generously bounded.
LAT_RANGE, LON_RANGE = (35.0, 62.0), (-12.0, 25.0)


def _scalar(conn, sql, args=()):
    try:
        row = conn.execute(sql, args).fetchone()
        return row[0] if row else 0
    except sqlite3.OperationalError:
        return None                 # a corpus without that table


def person_outliers(conn) -> dict:
    from etl.persons import suspicious_surname
    frag = [r[1] for r in conn.execute(
        "SELECT id, surname FROM persons WHERE surname IS NOT NULL")
        if suspicious_surname(r[1])]
    return {
        "total": _scalar(conn, "SELECT COUNT(*) FROM persons"),
        "single_mention": _scalar(
            conn, "SELECT COUNT(*) FROM persons WHERE entry_count < 2"),
        "impossible_span": _scalar(
            conn, "SELECT COUNT(*) FROM persons WHERE date_min IS NOT NULL"
            " AND date_max IS NOT NULL AND CAST(substr(date_max,1,4) AS INT)"
            " - CAST(substr(date_min,1,4) AS INT) > ?",
            (IMPOSSIBLE_SPAN_YEARS,)),
        "fragment_shaped": len(frag),
        "fragment_examples": sorted(set(frag))[:10],
    }


def place_outliers(conn) -> dict:
    return {
        "total": _scalar(conn, "SELECT COUNT(*) FROM locations"),
        "mapped": _scalar(
            conn, "SELECT COUNT(*) FROM locations WHERE latitude IS NOT NULL"),
        "off_map": _scalar(
            conn, "SELECT COUNT(*) FROM locations WHERE latitude IS NOT NULL"
            " AND (latitude < ? OR latitude > ? OR longitude < ? OR"
            " longitude > ?)", (*LAT_RANGE, *LON_RANGE)),
        "no_county": _scalar(
            conn, "SELECT COUNT(*) FROM locations WHERE county IS NULL"
            " OR county = ''"),
    }


def entry_outliers(conn) -> dict:
    """Per-year counts, and the years that stand furthest from their
    neighbours: a parser artifact shows up as a year unlike the years either
    side of it, where a real archival gap is broad and smooth."""
    years = [(r[0], r[1]) for r in conn.execute(
        "SELECT CAST(substr(entry_date,1,4) AS INT) y, COUNT(*) n FROM entries"
        " WHERE entry_date IS NOT NULL GROUP BY y ORDER BY y")]
    spikes = []
    for i in range(1, len(years) - 1):
        (_, prev), (y, n), (_, nxt) = years[i - 1], years[i], years[i + 1]
        neighbours = (prev + nxt) / 2 or 1
        if n > neighbours * 4 or (neighbours > 200 and n < neighbours * 0.15):
            spikes.append({"year": y, "n": n,
                           "neighbours": round(neighbours)})
    total = _scalar(conn, "SELECT COUNT(*) FROM entries")
    return {
        "total": total,
        "undated": _scalar(
            conn, "SELECT COUNT(*) FROM entries WHERE entry_date IS NULL"),
        "stop_short": _scalar(
            conn, "SELECT COUNT(*) FROM entries WHERE source='ia' AND"
            " substr(rtrim(entry_text),-1) NOT IN"
            " ('.',']','!','?','''','\"',')',';',':')"),
        "unclassified": _scalar(
            conn, "SELECT COUNT(*) FROM entries WHERE primary_type IS NULL"
            " OR primary_type = 'other'"),
        "year_anomalies": spikes[:12],
    }


def volume_outliers(conn) -> dict:
    """Volumes whose dating or classification is far worse than the corpus,
    which is how a single mis-parsed volume hides inside a healthy average."""
    rows = []
    try:
        for r in conn.execute(
                "SELECT v.volume_code AS code, COUNT(*) AS n,"
                " SUM(e.entry_date IS NOT NULL) AS dated,"
                " SUM(e.primary_type IN ('other')) AS unclassified"
                " FROM entries e JOIN volumes v ON v.id = e.volume_id"
                " GROUP BY v.id HAVING n > 50"):
            pct = 100 * (r["dated"] or 0) // r["n"]
            unc = 100 * (r["unclassified"] or 0) // r["n"]
            if pct < 70 or unc > 60:
                rows.append({"volume": r["code"], "entries": r["n"],
                             "dated_pct": pct, "unclassified_pct": unc})
    except sqlite3.OperationalError:
        pass
    return {"weak_volumes": sorted(rows, key=lambda d: d["dated_pct"])[:12]}


def report(conn) -> dict:
    conn.row_factory = sqlite3.Row
    return {"people": person_outliers(conn), "places": place_outliers(conn),
            "entries": entry_outliers(conn), "volumes": volume_outliers(conn)}


def _print(rep: dict) -> None:
    p, pl, e, v = rep["people"], rep["places"], rep["entries"], rep["volumes"]
    print(f"people: {p['total']:,} | single-mention {p['single_mention']:,}"
          f" | spans over {IMPOSSIBLE_SPAN_YEARS}y {p['impossible_span']:,}"
          f" | fragment-shaped surnames {p['fragment_shaped']:,}")
    if p["fragment_examples"]:
        print("  fragment examples:", ", ".join(p["fragment_examples"]))
    print(f"places: {pl['total']:,} | mapped {pl['mapped']:,}"
          f" | outside the map's bounds {pl['off_map']:,}"
          f" | no county {pl['no_county']:,}")
    print(f"entries: {e['total']:,} | undated {e['undated']:,}"
          f" | stopping mid-sentence {e['stop_short']:,}"
          f" | unclassified {e['unclassified']:,}")
    for a in e["year_anomalies"]:
        print(f"  year {a['year']}: {a['n']:,} entries against"
              f" ~{a['neighbours']:,} either side")
    for w in v["weak_volumes"]:
        print(f"  weak volume {w['volume']}: {w['entries']:,} entries,"
              f" {w['dated_pct']}% dated, {w['unclassified_pct']}% unclassified")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.quality", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    rep = report(conn)
    conn.close()
    print(json.dumps(rep, indent=2)) if args.json else _print(rep)
    return 0


if __name__ == "__main__":
    sys.exit(main())
