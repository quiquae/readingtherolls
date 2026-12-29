#!/usr/bin/env python3
"""Build a development fixture DB (data/fixture.db).

The source CSV is not part of this repository. Without it this writes the
five entries the tests are built on (web/tests/conftest.py), which is
enough to start the site and open its pages. With it, this loads ~3,000 real
entries sampled evenly across REF/patent_rolls_database2.csv into the schema
defined by db/schema_sqlite.sql, with:
  - proxy hosts rewritten to reference.example.org (proxy kept only in
    source_proxy_url, which the app never renders);
  - rows with king='NaT' skipped;
  - synthesized slugs; date_confidence='inferred';
  - minimal monarchs/roll_types/volumes/locations reference rows;
  - a few auto-extracted candidate persons + entry_persons + sample flags so
    every page type has data;
  - meta rows (build_date, entry_count, date range, corpus=fixture,
    data_report) for provenance display.

Usage:  python3 -m web.scripts.make_fixture_db [--csv PATH] [--out PATH] [--target 3000]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import sqlite3

from etl.textnorm import slugify
from etl.config import MONARCHS as CFG_MONARCHS, ROLL_TYPES as CFG_ROLL_TYPES
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCHEMA = REPO_ROOT / "db" / "schema_sqlite.sql"

PROXY_HOST = "proxy.example.org"
CANON_HOST = "reference.example.org"

# Reign dates and series names come from the ETL config — the fixture must never
# restate them (it once carried Edward I's accession three days early).
MONARCHS = {m.name: (code, m.reign_start, m.reign_end)
            for code, m in CFG_MONARCHS.items()}
ROLL_TYPES = {k: CFG_ROLL_TYPES[k] for k in ("patent", "close")}

# Small gazetteer for the most frequent places of issue, so maps and county
# facets have data in the fixture. Coordinates WGS84.
KNOWN_PLACES = {
    "westminster": ("Westminster", "Middlesex", 51.4994, -0.1270),
    "windsor": ("Windsor", "Berkshire", 51.4839, -0.6044),
    "the tower of london": ("Tower of London", "Middlesex", 51.5081, -0.0759),
    "tower of london": ("Tower of London", "Middlesex", 51.5081, -0.0759),
    "york": ("York", "Yorkshire", 53.9590, -1.0815),
    "canterbury": ("Canterbury", "Kent", 51.2802, 1.0789),
    "dover": ("Dover", "Kent", 51.1279, 1.3134),
    "colchester": ("Colchester", "Essex", 51.8892, 0.9042),
    "winchester": ("Winchester", "Hampshire", 51.0632, -1.3080),
    "gloucester": ("Gloucester", "Gloucestershire", 51.8642, -2.2382),
    "nottingham": ("Nottingham", "Nottinghamshire", 52.9548, -1.1581),
    "lincoln": ("Lincoln", "Lincolnshire", 53.2307, -0.5406),
    "woodstock": ("Woodstock", "Oxfordshire", 51.8470, -1.3518),
    "clarendon": ("Clarendon", "Wiltshire", 51.0608, -1.7178),
    "reading": ("Reading", "Berkshire", 51.4543, -0.9781),
    "marlborough": ("Marlborough", "Wiltshire", 51.4198, -1.7297),
    "northampton": ("Northampton", "Northamptonshire", 52.2405, -0.9027),
    "berwick-on-tweed": ("Berwick-upon-Tweed", "Northumberland", 55.7710, -2.0072),
    "langley": ("Langley", "Hertfordshire", 51.7187, -0.4541),
    "kennington": ("Kennington", "Surrey", 51.4880, -0.1100),
}

FEAST_RE = re.compile(
    r"^(St\.|SS\.|Sts\.|Easter|Christmas|Trinity|Michaelmas|Candlemas|Epiphany|"
    r"Ascension|Whitsun|Pentecost|All Saints|All Souls|Lady Day|Annunciation|"
    r"Purification|Nativity|Conversion|Translation|Invention|Exaltation|"
    r"Decollation|Assumption|Circumcision|Palm|Good Friday|Holy|Lent|Advent|"
    r"Corpus Christi|Lammas|Martinmas|Hock)", re.IGNORECASE)
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PERSON_RE = re.compile(r"\b([A-Z][a-z]{2,12} de [A-Z][a-z]{3,14})\b")

LINK_RE = re.compile(
    r"^https://[^/]+/"
    r"(?:(cal-pat-rolls|cal-close-rolls)/([a-z0-9]+)/(vol\d+)"
    r"|series/(calendar-of-[a-z-]+?)-((?:edward|henry|richard)-[ivx]+)/(vol\d+))"
    r"(/[^?#]*)?")


def parse_link(url: str):
    """Returns (roll_code, king_code, vol) or None."""
    m = LINK_RE.match(url or "")
    if not m:
        return None
    if m.group(1):
        roll = "patent" if m.group(1) == "cal-pat-rolls" else "close"
        return roll, m.group(2), m.group(3)
    series, king_words, vol = m.group(4), m.group(5), m.group(6)
    roll = "close" if "close" in series else "patent"
    king_map = {"henry-iii": "hen3", "edward-i": "edw1",
                "edward-ii": "edw2", "edward-iii": "edw3"}
    king = king_map.get(king_words)
    if not king:
        return None
    return roll, king, vol


def clean_feast(h: str | None) -> str | None:
    if not h:
        return None
    h = h.strip()
    if not h or len(h) > 60 or "\n" in h or "\r" in h:
        return None  # column-bleed fragment, not a feast
    return h if FEAST_RE.match(h) else None


def build_sample(out_path: Path) -> int:
    """The tests' own five entries, for a checkout with no source CSV."""
    from etl.enrich import enrich
    from web.tests.conftest import build_test_db
    with tempfile.TemporaryDirectory(prefix="rolls_fixture_") as tmp:
        tmp_db = Path(tmp) / "fixture.db"
        build_test_db(tmp_db)
        conn = sqlite3.connect(str(tmp_db))
        conn.row_factory = sqlite3.Row
        enrich(conn, quiet=True)
        n = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.execute("PRAGMA journal_mode = DELETE")  # single portable file
        conn.close()
        shutil.copyfile(str(tmp_db), str(out_path))
    print(f"sample built: {out_path} ({n} entries from the tests; the source"
          " CSV is not part of this repository)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--csv", help="default: REF/patent_rolls_database2.csv")
    ap.add_argument("--out", default=str(REPO_ROOT / "data" / "fixture.db"))
    ap.add_argument("--target", type=int, default=3000)
    args = ap.parse_args()

    csv_path = Path(args.csv or REPO_ROOT / "REF" / "patent_rolls_database2.csv")
    out_path = Path(args.out)
    if args.csv and not csv_path.exists():
        ap.error(f"no such file: {csv_path}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not csv_path.exists():
        return build_sample(out_path)

    # Build in a local temp dir (WAL needs shared-memory files, which some
    # mounted filesystems lack), then move into place.
    tmp_dir = Path(tempfile.mkdtemp(prefix="rolls_fixture_"))
    tmp_db = tmp_dir / "fixture.db"
    conn = sqlite3.connect(str(tmp_db))
    conn.executescript(SCHEMA.read_text())

    # reference rows
    monarch_ids = {}
    for name, (code, start, end) in MONARCHS.items():
        cur = conn.execute(
            "INSERT INTO monarchs (short_code, name, reign_start, reign_end)"
            " VALUES (?, ?, ?, ?)", (code, name, start, end))
        monarch_ids[code] = cur.lastrowid
    roll_ids = {}
    for code, name in ROLL_TYPES.items():
        cur = conn.execute("INSERT INTO roll_types (code, name) VALUES (?, ?)",
                           (code, name))
        roll_ids[code] = cur.lastrowid

    king_name_by_code = {v[0]: k for k, v in MONARCHS.items()}
    roman = {"vol1": "I", "vol2": "II", "vol3": "III", "vol4": "IV", "vol5": "V",
             "vol6": "VI", "vol7": "VII", "vol8": "VIII", "vol9": "IX",
             "vol10": "X", "vol11": "XI", "vol12": "XII", "vol13": "XIII",
             "vol14": "XIV", "vol15": "XV", "vol16": "XVI"}

    volume_ids: dict[str, int] = {}
    location_ids: dict[str, int] = {}
    vol_counters: Counter = Counter()

    rows_read = rows_valid = skipped_nat = skipped_link = 0

    # Pass 1: count valid rows so we can stride-sample evenly across the corpus.
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows_read += 1
            if (row.get("king") or "").strip() == "NaT":
                continue
            if not parse_link(row.get("ref_link") or ""):
                continue
            if not (row.get("text") or "").strip():
                continue
            rows_valid += 1
    stride = max(1, rows_valid // args.target)

    loaded = 0
    valid_idx = 0
    name_hits: Counter = Counter()
    entry_texts: list[tuple[int, str]] = []

    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            king_raw = (row.get("king") or "").strip()
            if king_raw == "NaT":
                skipped_nat += 1
                continue
            parsed = parse_link(row.get("ref_link") or "")
            text = (row.get("text") or "").strip()
            if not parsed:
                skipped_link += 1
                continue
            if not text:
                continue
            valid_idx += 1
            if (valid_idx - 1) % stride != 0 or loaded >= args.target:
                continue

            roll, king, vol = parsed
            proxy_url = row["ref_link"].strip()
            ref_url = proxy_url.replace(PROXY_HOST, CANON_HOST)

            vol_code = f"{roll}/{king}_{vol}"
            if vol_code not in volume_ids:
                title = (f"Calendar of {ROLL_TYPES[roll]}, "
                         f"{king_name_by_code[king]}, vol. {roman.get(vol, vol)}")
                cur = conn.execute(
                    "INSERT INTO volumes (roll_type_id, monarch_id, volume_code,"
                    " title) VALUES (?, ?, ?, ?)",
                    (roll_ids[roll], monarch_ids[king], vol_code, title))
                volume_ids[vol_code] = cur.lastrowid

            loc_id = None
            raw_loc = (row.get("location") or "").strip()
            if raw_loc and len(raw_loc) < 60 and "\n" not in raw_loc:
                key = raw_loc.lower().rstrip(".'’")
                known = KNOWN_PLACES.get(key)
                canon = known[0] if known else raw_loc.title()
                ckey = slugify(canon)  # key by slug so near-identical spellings merge
                if ckey not in location_ids:
                    cur = conn.execute(
                        "INSERT INTO locations (slug, canonical_name, county,"
                        " latitude, longitude, geocoding_source,"
                        " geocoding_confidence) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (ckey, canon,
                         known[1] if known else None,
                         known[2] if known else None,
                         known[3] if known else None,
                         "manual" if known else "none",
                         0.9 if known else None))
                    location_ids[ckey] = cur.lastrowid
                loc_id = location_ids[ckey]
                conn.execute(
                    "INSERT INTO location_variants (location_id, variant_name)"
                    " VALUES (?, ?) ON CONFLICT(location_id, variant_name)"
                    " DO UPDATE SET frequency = frequency + 1", (loc_id, raw_loc))

            iso = (row.get("iso-date") or "").strip()
            entry_date = iso if ISO_RE.match(iso) else None
            year = int(entry_date[:4]) if entry_date else (
                int(row["year"]) if (row.get("year") or "").strip().isdigit() else None)
            month = int(entry_date[5:7]) if entry_date else None

            vol_counters[vol_code] += 1
            slug = f"{roll}-{king}-{vol}-{vol_counters[vol_code]}"
            raw_date_text = " ".join(
                x for x in [(row.get("day") or "").strip(),
                            (row.get("year") or "").strip()] if x) or None
            membrane = (row.get("membrane") or "").strip() or None
            text_hash = hashlib.sha1(
                re.sub(r"\s+", " ", text.lower()).encode()).hexdigest()

            cur = conn.execute(
                "INSERT INTO entries (slug, volume_id, roll_type_id, monarch_id,"
                " membrane, source, source_url, source_ref, source_proxy_url,"
                " source_file, raw_date_text,"
                " entry_date, date_confidence, year, month, regnal_year, feast_day,"
                " location_id, raw_location_text, entry_text, entry_order,"
                " text_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
                " ?, ?, ?, ?, ?, ?)",
                (slug, volume_ids[vol_code], roll_ids[roll], monarch_ids[king],
                 membrane, "ref", ref_url, None, proxy_url,
                 (row.get("volume") or "").strip() or None,
                 raw_date_text, entry_date, "inferred", year, month, None,
                 clean_feast(row.get("holiday")), loc_id, raw_loc or None,
                 text, vol_counters[vol_code], text_hash))
            entry_id = cur.lastrowid
            loaded += 1
            entry_texts.append((entry_id, text))
            for mname in PERSON_RE.findall(text):
                name_hits[mname] += 1

    # Candidate persons: top recurring "Forename de Place" strings, linked by
    # exact string match. Clearly labeled candidate/unverified in the app.
    persons_made = 0
    for name, freq in name_hits.most_common(3):
        if freq < 2:
            continue
        pslug = slugify(name)
        cur = conn.execute(
            "INSERT INTO persons (slug, canonical_name, display_name, status,"
            " notes) VALUES (?, ?, ?, 'candidate', ?)",
            (pslug, name, name,
             "Auto-extracted by exact string match in the fixture build; "
             "not human-verified."))
        pid = cur.lastrowid
        conn.execute(
            "INSERT INTO person_variants (person_id, variant_name, frequency)"
            " VALUES (?, ?, ?)", (pid, name, freq))
        short = name.split(" de ")[0] + " de " + name.split(" de ")[1][:4] + "'"
        conn.execute(
            "INSERT INTO person_variants (person_id, variant_name, frequency)"
            " VALUES (?, ?, 1)", (pid, short))
        n_links = 0
        for eid, text in entry_texts:
            if name in text:
                conn.execute(
                    "INSERT OR IGNORE INTO entry_persons (entry_id, person_id,"
                    " confidence, method) VALUES (?, ?, 0.6, 'exact_string')",
                    (eid, pid))
                n_links += 1
        conn.execute("UPDATE persons SET entry_count = ? WHERE id = ?",
                     (n_links, pid))
        persons_made += 1

    # A couple of sample flags so /admin/flags has content.
    first_two = conn.execute("SELECT id FROM entries ORDER BY id LIMIT 2").fetchall()
    if len(first_two) == 2:
        conn.execute(
            "INSERT INTO entry_flags (entry_id, issue_type, note, status, ip_hash)"
            " VALUES (?, 'wrong_date', 'Fixture sample: the feast day given does"
            " not match the ISO date.', 'open', 'fixture-sample')",
            (first_two[0][0],))
        conn.execute(
            "INSERT INTO entry_flags (entry_id, issue_type, note, status, ip_hash)"
            " VALUES (?, 'text_error', 'Fixture sample: possible OCR artifact in"
            " entry text.', 'open', 'fixture-sample')", (first_two[1][0],))

    # entry_count rollups
    conn.execute("UPDATE volumes SET entry_count = (SELECT COUNT(*) FROM entries"
                 " WHERE entries.volume_id = volumes.id)")
    conn.execute("UPDATE locations SET entry_count = (SELECT COUNT(*) FROM"
                 " entries WHERE entries.location_id = locations.id)")

    dmin = conn.execute("SELECT MIN(entry_date) FROM entries"
                        " WHERE entry_date IS NOT NULL").fetchone()[0]
    dmax = conn.execute("SELECT MAX(entry_date) FROM entries").fetchone()[0]
    n_loc = conn.execute("SELECT COUNT(*) FROM locations").fetchone()[0]

    report = {
        "source_csv": csv_path.name,
        "rows_read": rows_read,
        "rows_valid": rows_valid,
        "rows_loaded": loaded,
        "sample_stride": stride,
        "skipped_king_NaT": skipped_nat,
        "skipped_bad_link": skipped_link,
        "distinct_locations": n_loc,
        "candidate_persons": persons_made,
        "note": "Development fixture: evenly-strided sample of the real corpus;"
                " all dates marked 'inferred'.",
    }
    meta = {
        "build_date": date.today().isoformat(),
        "entry_count": str(loaded),
        "date_min": dmin or "",
        "date_max": dmax or "",
        "corpus": "fixture",
        "data_report": json.dumps(report),
    }
    for k, v in meta.items():
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                     (k, v))

    conn.commit()
    # Item segmentation + classification + vocab (same pass the full build runs).
    try:
        from etl.enrich import enrich
        conn.row_factory = sqlite3.Row
        estats = enrich(conn, quiet=True)
        report["items"] = estats["items"]
        report["vocab_words"] = estats["vocab"]
        from etl.people import enrich_people
        pstats = enrich_people(conn, overrides=None, quiet=True)
        report["inferred_people"] = pstats["inferred_persons"]
    except Exception as exc:  # never fail the fixture build on enrichment
        print(f"WARNING: enrichment skipped: {exc}", file=sys.stderr)
    # sanity: FTS triggers populated the indexes
    nfts = conn.execute("SELECT COUNT(*) FROM entries_fts").fetchone()[0]
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute("PRAGMA journal_mode = DELETE")  # single portable file
    conn.close()
    # copyfile (not move) so we can overwrite an existing file even on mounts
    # that forbid unlink/rename.
    shutil.copyfile(str(tmp_db), str(out_path))
    shutil.rmtree(tmp_dir, ignore_errors=True)
    print(f"fixture built: {out_path}")
    print(json.dumps(report, indent=2))
    if nfts != loaded:
        print(f"WARNING: FTS index has {nfts} rows but {loaded} entries", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
