"""Export the SQLite corpus to CSVs + a psql \\copy script for Postgres
(Supabase / RDS) loading. Does NOT connect to any database.

Usage:
    python3 -m etl.export_postgres data/rolls.db --out data/pg_export

Produces data/pg_export/*.csv and data/pg_export/load.sql. Load later with:
    psql "$DATABASE_URL" -f data/pg_export/load.sql

Note: entries.entry_date is exported twice — as entry_date_julian (the
authoritative Julian ISO string) and as entry_date (left empty for Julian-only
days like 1300-02-29 that Postgres' Gregorian DATE type rejects).
"""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3

from etl.db import connect as db_connect
import sys

from . import jdate

TABLES = {
    "monarchs": "SELECT id, short_code, name, reign_start, reign_end FROM monarchs",
    "roll_types": "SELECT id, code, name FROM roll_types",
    "volumes": ("SELECT id, roll_type_id, monarch_id, volume_code, title, "
                "date_range_start, date_range_end, entry_count FROM volumes"),
    "locations": ("SELECT id, slug, canonical_name, county, latitude, longitude, "
                  "geocoding_source, geocoding_confidence, entry_count FROM locations"),
    "location_variants": "SELECT id, location_id, variant_name, frequency FROM location_variants",
    "entries": ("SELECT id, slug, volume_id, roll_type_id, monarch_id, membrane, "
                "source, source_url, source_ref, source_proxy_url, source_file, "
                "raw_date_text, entry_date, "
                "date_confidence, year, month, regnal_year, feast_day, location_id, "
                "raw_location_text, entry_text, entry_order, text_hash FROM entries"),
    "persons": "SELECT id, slug, canonical_name, display_name, status, notes, entry_count FROM persons",
    "person_variants": "SELECT id, person_id, variant_name, frequency FROM person_variants",
    "entry_persons": "SELECT id, entry_id, person_id, confidence, method FROM entry_persons",
    "meta": "SELECT key, value FROM meta",
}


def _gregorian_safe(julian_iso: str | None) -> str:
    """Return the Julian ISO string if Postgres DATE will accept it,
    else '' (NULL). Postgres rejects Julian-only leap days (1300-02-29)."""
    if not julian_iso:
        return ""
    y, m, d = jdate.parse_iso(julian_iso)
    if m == 2 and d == 29 and y % 100 == 0 and y % 400 != 0:
        return ""
    return julian_iso


def main(argv=None):
    ap = argparse.ArgumentParser(prog="etl.export_postgres")
    ap.add_argument("db_path")
    ap.add_argument("--out", default="data/pg_export")
    args = ap.parse_args(argv)

    db = db_connect(args.db_path)
    os.makedirs(args.out, exist_ok=True)

    for table, query in TABLES.items():
        cur = db.execute(query)
        cols = [c[0] for c in cur.description]
        if table == "entries":
            cols = cols[:11] + ["entry_date_julian"] + cols[11:]
        path = os.path.join(args.out, f"{table}.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for row in cur:
                row = list(row)
                if table == "entries":
                    julian = row[10]
                    row[10] = _gregorian_safe(julian)   # entry_date (DATE)
                    row.insert(11, julian or "")        # entry_date_julian
                w.writerow(["" if v is None else v for v in row])
        print(f"wrote {path}")

    load_sql = os.path.join(args.out, "load.sql")
    with open(load_sql, "w", encoding="utf-8") as f:
        f.write(
            "-- Load the exported corpus into Postgres. Run from the repo root:\n"
            "--   psql \"$DATABASE_URL\" -f data/pg_export/load.sql\n"
            "-- Prereqs: scripts/001_create_ref_schema.sql + db/002_postgres_additions.sql.\n"
            "-- The integer ids exported from SQLite are loaded into staging columns;\n"
            "-- if your Postgres schema uses UUID keys, load into integer-keyed staging\n"
            "-- tables instead (or convert the schema to integer keys, which the web\n"
            "-- app's queries do not depend on).\n\n"
            "\\set ON_ERROR_STOP on\nBEGIN;\n\n"
        )
        for table in TABLES:
            f.write(f"\\copy {table} FROM 'data/pg_export/{table}.csv' "
                    f"WITH (FORMAT csv, HEADER true, NULL '');\n")
        f.write(
            "\nCOMMIT;\n\n"
            "-- Rebuild search vectors (the trigger only fires on INSERT/UPDATE of\n"
            "-- entry_text; \\copy fires it too, so this is a safety no-op check):\n"
            "-- UPDATE entries SET entry_text_search = to_tsvector('english', entry_text)\n"
            "--   WHERE entry_text_search IS NULL;\n"
        )
    print(f"wrote {load_sql}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
