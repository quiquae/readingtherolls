"""Join freshly-OCR'd entries to the existing person and place graph — the same
connections the REF build makes, run as a post-ingest step so the OCR volumes stop
being islands. Two passes:

* places  — `entries.raw_location_text` -> `locations` (exact canonical/variant
            match; a *frequent, clean* unmatched place becomes a new location so the
            post-1343 towns that REF never held still resolve, while one-off OCR
            garble like "tminster" is left unlinked).
* persons — reuse `etl.people.reextract_persons`, which pattern-extracts names from
            every entry's text and links them (`exact_string`), creating candidate
            person profiles for names not already known.

Deterministic and idempotent: re-running only fills gaps. No text is generated.
"""
from __future__ import annotations

import re
import sqlite3

from etl.db import connect as db_connect
import sys

try:                                             # normalize_location lives in one of these
    from etl.locations import normalize_location
except Exception:                                # pragma: no cover - layout fallback
    from etl.build import normalize_location

from etl.textnorm import slugify

# a clean place name: starts capital, letters/space/hyphen/apostrophe/period, no digits
_PLACE_OK = re.compile(r"[A-Z][A-Za-z'’.\- ]{2,40}$")


def _looks_like_place(canon: str) -> bool:
    return bool(_PLACE_OK.match(canon)) and any(c.isalpha() for c in canon)


def _location_index(conn: sqlite3.Connection) -> dict:
    """canonical/variant name (normalised, folded) -> location id.

    `Westminster William` is a location of 1 entry, made by an older
    normaliser from a margin that caught the next entry's forename. Since
    2026-08-07 (`3c268ffe`) `normalize_location` takes that forename off, so
    its key is `westminster`, the key of location 14, `Westminster`, which
    holds 183,098 entries. This loop let the last row read of a shared key
    win, and in both orders the rows have come in that was the one-entry
    row: in id order the newest, 2456; and since 2026-09-14 (`aa89acfb`) the
    planner reads `locations` through a covering index on `(entry_count
    DESC, canonical_name)`, busiest first, where the last row is the
    least-used, 2456 again. Measured on a clone of the served corpus, a
    re-link of every entry would have moved 183,034 of Westminster's entries
    to `Westminster William`, and the next ingest would have linked every new
    `Westminster` there (found 2026-10-05 by the place pass). The index did
    move the other shared key: `kilworth`, held by `Kilworth -` and
    `Kilworth` (1 entry each), went from the newer row to the later name.

    A shared key now goes to the row whose own name IS the key, then to the
    row with the most entries linked to it, then to the oldest, as a rank,
    so no read order can change it. The name is asked first because a folded
    name is a damaged copy of the key however many entries an older linker
    gave it, and because the answer must not rest on counts: a re-link of
    every entry starts from none. `etl.geofill.recanonicalize_locations`,
    which folds a shared key's rows into one, keeps the busiest and renames
    it; this index renames nothing, so it asks first which row already
    carries the name. Both shared keys' answers move (`westminster` 2456 ->
    14, `kilworth` 4335 -> 4336), and a re-link then gives every entry of
    both the location the served corpus gives it.

    A variant spelling never takes a key a canonical name holds, and among
    variants the lowest location id wins: the order the served corpus's
    planner already read them in (through the variants table's own index),
    written down so that no plan can change it. A count is the wrong judge
    there: location `West` (369 entries, 87 variants) holds spellings of
    other places, and a busiest rule would hand it 14 variant keys of 11 of
    them, `Thorneye` and `Tillebury` among them. Whether the lowest id is
    right is a question for the editors' index (`Rothelan`, which is
    Rhuddlan, goes to 315 `Rothwell`)."""
    linked = dict(conn.execute(
        "SELECT location_id, count(*) FROM entries"
        " WHERE location_id IS NOT NULL GROUP BY location_id"))
    best: dict[str, tuple] = {}
    for lid, name in conn.execute("SELECT id, canonical_name FROM locations"):
        key = normalize_location(name).lower()
        rank = (name.strip().lower() == key, linked.get(lid, 0), -lid)
        if key not in best or rank > best[key]:
            best[key] = rank
    idx: dict[str, int] = {key: -rank[2] for key, rank in best.items()}
    for r in conn.execute("SELECT location_id, variant_name FROM location_variants"
                          " ORDER BY location_id"):
        idx.setdefault(normalize_location(r[1]).lower(), r[0])
    return idx


def link_locations(conn: sqlite3.Connection, min_new_freq: int = 5,
                   quiet: bool = False) -> dict:
    """Set `location_id` on every entry that has a place but no link yet."""
    idx = _location_index(conn)
    used_slugs = {r[0] for r in conn.execute("SELECT slug FROM locations")}
    freq: dict[str, int] = {}
    for r in conn.execute("SELECT raw_location_text FROM entries "
                          "WHERE location_id IS NULL AND raw_location_text IS NOT NULL"):
        freq[r[0]] = freq.get(r[0], 0) + 1

    raw_to_lid: dict[str, int] = {}
    made = 0
    for raw, n in freq.items():
        canon = normalize_location(raw)
        key = canon.lower()
        lid = idx.get(key)
        if lid is None and n >= min_new_freq and _looks_like_place(canon):
            base = slugify(canon) or "place"
            slug, k = base, 2
            while slug in used_slugs:
                slug = f"{base}-{k}"; k += 1
            used_slugs.add(slug)
            cur = conn.execute(
                "INSERT INTO locations (slug, canonical_name, county, latitude,"
                " longitude, geocoding_source, geocoding_confidence)"
                " VALUES (?,?,?,?,?,?,?)",
                (slug, canon, None, None, None, "ocr_unverified", 0.0))
            lid = cur.lastrowid
            idx[key] = lid
            made += 1
        if lid is not None:
            raw_to_lid[raw] = lid

    linked = 0
    for raw, lid in raw_to_lid.items():
        cur = conn.execute("UPDATE entries SET location_id=? WHERE location_id IS NULL"
                           " AND raw_location_text=?", (lid, raw))
        linked += cur.rowcount
    conn.commit()
    if not quiet:
        print(f"link_locations: +{linked} entry links, +{made} new locations",
              file=sys.stderr)
    return {"linked": linked, "made": made}


def refresh_person_counts(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Recompute persons.entry_count / n_entries / date_min / date_max from the ACTUAL
    entry_persons links. reextract_persons adds links but leaves these denormalised
    columns stale, so a freshly OCR-linked person shows '0 entries · undated' on its
    page though it has entries — the accuracy bug this fixes. One aggregation pass over
    entry_persons, then a keyed update; safe to re-run."""
    conn.execute("DROP TABLE IF EXISTS _pcount")
    conn.execute(
        "CREATE TEMP TABLE _pcount AS"
        " SELECT ep.person_id AS pid, count(*) AS ec,"
        "        count(DISTINCT ep.entry_id) AS ne,"
        "        min(e.entry_date) AS dmin, max(e.entry_date) AS dmax"
        " FROM entry_persons ep LEFT JOIN entries e ON e.id = ep.entry_id"
        " GROUP BY ep.person_id")
    conn.execute("CREATE INDEX _pcount_pid ON _pcount(pid)")
    n = conn.execute("SELECT count(*) FROM _pcount").fetchone()[0]
    conn.execute(
        "UPDATE persons SET"
        " entry_count = (SELECT ec   FROM _pcount WHERE _pcount.pid = persons.id),"
        " n_entries   = (SELECT ne   FROM _pcount WHERE _pcount.pid = persons.id),"
        " date_min    = (SELECT dmin FROM _pcount WHERE _pcount.pid = persons.id),"
        " date_max    = (SELECT dmax FROM _pcount WHERE _pcount.pid = persons.id)"
        " WHERE persons.id IN (SELECT pid FROM _pcount)")
    conn.execute("DROP TABLE IF EXISTS _pcount")
    conn.commit()
    if not quiet:
        print(f"refresh_person_counts: {n} persons recomputed from actual links",
              file=sys.stderr)
    return n


def link_ocr(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Full post-ingest linkage: places, then persons, then refresh the denormalised
    person counts/dates so pages reflect the newly-linked entries accurately."""
    conn.row_factory = sqlite3.Row      # reextract_persons reads rows by column name
    loc = link_locations(conn, quiet=quiet)
    from etl.people import reextract_persons
    persons_made = reextract_persons(conn, quiet=quiet)
    refreshed = refresh_person_counts(conn, quiet=quiet)
    # the printed-index authority: attach the editors' variant spellings to the
    # people just linked (indexes themselves are stored by etl.aalt.index_ingest,
    # per volume, from the OCR cache)
    try:
        from etl.aalt.index_ingest import (enrich_locations,
                                           enrich_person_variants,
                                           ensure_schema, link_index_refs,
                                           link_place_refs)
        ensure_schema(conn)
        index_variants = enrich_person_variants(conn, quiet=quiet)
        enrich_locations(conn, quiet=quiet)
        index_links = link_index_refs(conn, quiet=quiet)
        link_place_refs(conn, quiet=quiet)
        if index_links:
            refreshed = refresh_person_counts(conn, quiet=quiet)
    except Exception:
        index_variants = 0            # never let the authority pass break linkage
    return {"locations_linked": loc["linked"], "locations_made": loc["made"],
            "persons_made": persons_made, "persons_refreshed": refreshed,
            "index_variants": index_variants}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="etl.aalt.link", description=__doc__)
    ap.add_argument("--db", default="data/rolls_ocr_demo.db")
    ap.add_argument("--places-only", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)          # Row + busy_timeout (shared)
    if args.places_only:
        print(link_locations(conn))
    else:
        print(link_ocr(conn))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
