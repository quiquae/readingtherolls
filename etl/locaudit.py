"""Cross-check locations: coordinates, duplicates, coverage.

Read-only audit; writes data/location_audit.md. Run any time:

    python3 -m etl.locaudit data/rolls.db

Checks:
  1. Coordinates outside the plausible box for this corpus (Britain/Ireland
     plus the near continent — Gascony/Flanders appear in the rolls).
  2. Probable duplicate places: pairs whose names are near-identical
     (Notingham/Nottingham) or where one's recorded variant equals the
     other's canonical name. Suggestions only — nothing is merged.
  3. Coverage: how many entries resolve to a geocoded place.
"""
from __future__ import annotations

from etl.phonetic import edit1 as _edit1

import argparse
import sqlite3

from etl.db import connect as db_connect
import sys

from .phonetic import normalize_token

# generous box: Ireland to the Rhineland, Pyrenees to northern Scotland
LAT_MIN, LAT_MAX = 42.0, 61.0
LON_MIN, LON_MAX = -11.0, 8.0




def audit(conn: sqlite3.Connection) -> dict:
    locs = conn.execute(
        "SELECT id, slug, canonical_name, county, latitude, longitude,"
        " entry_count FROM locations").fetchall()

    out_of_box = [l for l in locs
                  if l["latitude"] is not None and not (
                      LAT_MIN <= l["latitude"] <= LAT_MAX
                      and LON_MIN <= l["longitude"] <= LON_MAX)]

    # near-duplicate names: same normalized form, or within one edit of it
    by_norm: dict[str, list] = {}
    for l in locs:
        by_norm.setdefault(normalize_token(l["canonical_name"]), []).append(l)
    dupes = [grp for grp in by_norm.values() if len(grp) > 1]
    norms = sorted(by_norm.keys())
    near = []
    for i, a in enumerate(norms):
        for b in norms[i + 1:]:
            if not b.startswith(a[:1]):
                break
            if _edit1(a, b):
                near.append((by_norm[a][0], by_norm[b][0]))

    # a variant of one place equal to the canonical name of another
    cross = conn.execute(
        "SELECT l1.slug AS a, l2.slug AS b, v.variant_name AS via"
        " FROM location_variants v"
        " JOIN locations l1 ON l1.id = v.location_id"
        " JOIN locations l2 ON LOWER(l2.canonical_name) = LOWER(v.variant_name)"
        " AND l2.id <> l1.id LIMIT 50").fetchall()

    cov = conn.execute(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN location_id IS NOT NULL THEN 1 ELSE 0 END) AS located"
        " FROM entries").fetchone()
    geo = conn.execute(
        "SELECT COUNT(*) AS n FROM entries e JOIN locations l"
        " ON l.id = e.location_id WHERE l.latitude IS NOT NULL").fetchone()["n"]

    return {"locations": len(locs), "out_of_box": out_of_box,
            "same_norm": dupes, "near_pairs": near, "cross_variant": cross,
            "entries": cov["total"], "located": cov["located"] or 0,
            "geocoded": geo}


def write_report(r: dict, path: str = "data/location_audit.md") -> None:
    L = ["# Location cross-check", ""]
    L.append(f"- {r['locations']} places; {r['located']}/{r['entries']} entries"
             f" have a place; {r['geocoded']} entries have coordinates.")
    L.append(f"- {len(r['out_of_box'])} places with coordinates outside the"
             " plausible box (bad geocodes):")
    for l in r["out_of_box"][:25]:
        L.append(f"  - [ ] {l['canonical_name']} ({l['latitude']},"
                 f" {l['longitude']}) — /place/{l['slug']}")
    L.append(f"- {len(r['same_norm'])} groups share a normalized name and"
             f" {len(r['near_pairs'])} pairs are within one edit — probable"
             " duplicates (Notingham/Nottingham), suggested only:")
    for grp in r["same_norm"][:20]:
        L.append("  - [ ] " + "  =?  ".join(
            f"{l['canonical_name']} (/place/{l['slug']}, {l['entry_count']})"
            for l in grp))
    for a, b in r["near_pairs"][:25]:
        L.append(f"  - [ ] {a['canonical_name']} (/place/{a['slug']})  =?"
                 f"  {b['canonical_name']} (/place/{b['slug']})")
    if r["cross_variant"]:
        L.append(f"- {len(r['cross_variant'])} places whose recorded variant"
                 " equals another place's canonical name:")
        for c in r["cross_variant"][:20]:
            L.append(f"  - [ ] /place/{c['a']} ↔ /place/{c['b']} via “{c['via']}”")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.locaudit", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--out", default="data/location_audit.md")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    conn.row_factory = sqlite3.Row
    r = audit(conn)
    write_report(r, args.out)
    print(f"location audit -> {args.out}: {r['locations']} places,"
          f" {len(r['out_of_box'])} bad geocodes,"
          f" {len(r['same_norm']) + len(r['near_pairs'])} duplicate suggestions",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
