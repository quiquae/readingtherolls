"""Ingest OCR-parsed entries (etl.aalt.build_ia JSONL) into a corpus DB as a
public-domain second source, alongside the REF entries.

Each ingested entry carries ``source='ia'`` and a link to its Internet Archive
volume, so it is always distinguishable from the REF text and can be
filtered or removed. FTS is maintained automatically by the DB's insert trigger.
Idempotent per volume: an existing IA volume of the same code is replaced.

    python3 -m etl.aalt.ingest data/rolls_ocr_demo.db work/ia/calendarofpatent01grea.jsonl \\
        --volume-code patent/edw1_ia --monarch edw1 --roll patent \\
        --title "Calendar of Patent Rolls, Edward I — OCR (Internet Archive)"

NEVER point this at the live data/rolls.db — ingest into a copy (the entries are
auto-extracted diplomatic OCR, not yet curated).
"""
from __future__ import annotations

import argparse
import json
import re
import os
import sqlite3

from etl.db import connect as db_connect
import sys

from etl.textnorm import text_hash


def _load(jsonl_paths):
    for path in jsonl_paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    yield json.loads(line)


def _ensure_ocr_columns(conn):
    """The OCR layer carries two signals the base REF schema has no column for:
    a per-entry mean OCR confidence (the certainty-triage signal — low => route to
    a second pass / human review) and the printed page number (honest citation).
    Add them on demand so an OCR ingest is self-contained on a DB copy."""
    have = {r["name"] for r in conn.execute("PRAGMA table_info(entries)")}
    for col in ("ocr_confidence", "page_number", "leaf"):
        if col not in have:
            conn.execute(f"ALTER TABLE entries ADD COLUMN {col} INTEGER")
    # The papal series prints NO page number across all 51,751 of its entries
    # (`etl.aalt.folios`): the folio of the Vatican register is its only
    # pointer back at the manuscript, and it is text, not a number, because
    # the leaf can be a verso ("26d"), a spread ("117, 118d") or a numeral
    # OCR destroyed. Kept exactly as the book prints it.
    if "folio" not in have:
        conn.execute("ALTER TABLE entries ADD COLUMN folio TEXT")


def _ensure_roll_type(conn, roll_code):
    """Seed a standard roll type (Fine, Charter, Liberate, IPM…) on demand, so the OCR
    corpus can widen beyond Patent + Close without a full rebuild. Name comes from the
    canonical config list; an unknown code stays unknown (caller errors)."""
    row = conn.execute("SELECT id FROM roll_types WHERE code=?", (roll_code,)).fetchone()
    if row:
        return row
    try:
        from etl.config import ROLL_TYPES
    except Exception:
        ROLL_TYPES = {}
    if roll_code in ROLL_TYPES:
        conn.execute("INSERT INTO roll_types(code, name) VALUES (?,?)",
                     (roll_code, ROLL_TYPES[roll_code]))
        return conn.execute("SELECT id FROM roll_types WHERE code=?", (roll_code,)).fetchone()
    return None


def ingest(db_path, jsonl_paths, volume_code, title, monarch_code, roll_code):
    conn = db_connect(db_path)
    _ensure_ocr_columns(conn)
    mon = conn.execute("SELECT id FROM monarchs WHERE short_code=?", (monarch_code,)).fetchone()
    roll = _ensure_roll_type(conn, roll_code)
    if not mon or not roll:
        raise SystemExit(f"unknown monarch/roll: {monarch_code}/{roll_code}")
    mon_id, roll_id = mon["id"], roll["id"]
    # per-entry monarch: a multi-reign volume (e.g. Edw IV -> Edw V -> Ric III) tags
    # each entry with the reign the parser resolved from its running head, falling
    # back to the volume's declared monarch when absent/unknown.
    _mon_cache = {}
    def _entry_mon_id(reign):
        if not reign or reign == monarch_code:
            return mon_id
        if reign not in _mon_cache:
            r = conn.execute("SELECT id FROM monarchs WHERE short_code=?", (reign,)).fetchone()
            _mon_cache[reign] = r["id"] if r else mon_id
        return _mon_cache[reign]

    # replace any prior ingest of this volume (entries cascade via FK / explicit)
    old = conn.execute("SELECT id FROM volumes WHERE volume_code=?", (volume_code,)).fetchone()
    if old:
        conn.execute("DELETE FROM entries WHERE volume_id=?", (old["id"],))
        conn.execute("DELETE FROM volumes WHERE id=?", (old["id"],))

    entries = list(_load(jsonl_paths))
    dates = sorted(e["entry_date"] for e in entries if e.get("entry_date"))
    cur = conn.execute(
        "INSERT INTO volumes (roll_type_id, monarch_id, volume_code, title,"
        " date_range_start, date_range_end, entry_count) VALUES (?,?,?,?,?,?,?)",
        (roll_id, mon_id, volume_code, title,
         dates[0] if dates else None, dates[-1] if dates else None, len(entries)))
    vol_id = cur.lastrowid

    slug_base = volume_code.replace("/", "-")
    seen_slugs = set()
    n = 0
    for i, e in enumerate(entries, 1):
        slug = f"{slug_base}-{i:05d}"
        while slug in seen_slugs:                       # defensive uniqueness
            slug += "x"
        seen_slugs.add(slug)
        conn.execute(
            "INSERT INTO entries (slug, volume_id, roll_type_id, monarch_id, membrane,"
            " source, source_url, source_ref, raw_date_text, entry_date, date_confidence,"
            " year, month, regnal_year, raw_location_text, entry_text, entry_order,"
            " text_hash, primary_type, n_items, ocr_confidence, page_number, leaf,"
            " folio)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (slug, vol_id, roll_id, _entry_mon_id(e.get("reign")), e.get("membrane"),
             "ia", e.get("source_url"), e.get("source_ref"), e.get("raw_date_text"),
             e.get("entry_date"), e.get("date_confidence"), e.get("year"), e.get("month"),
             e.get("regnal_year"), e.get("raw_location_text"), e.get("entry_text"), i,
             text_hash(e.get("entry_text") or ""), e.get("primary_type"), 1,
             e.get("ocr_confidence"), e.get("page_number"), e.get("leaf"),
             e.get("folio")))
        n += 1
    conn.commit()
    apply_title_rule(conn, vol_id)      # stored title/order follow THE one rule
    conn.close()
    return {"volume_code": volume_code, "volume_id": vol_id, "entries": n,
            "date_range": [dates[0] if dates else None, dates[-1] if dates else None]}


def apply_title_rule(conn, volume_id: int) -> None:
    """(Re)build this volume's stored title and sort key by THE rule
    (etl.config.volume_title/volume_ord) from what the DB actually holds."""
    from etl.config import volume_title, volume_ord
    try:
        return _apply_title_rule(conn, volume_id, volume_title, volume_ord)
    except sqlite3.OperationalError:
        return None                      # minimal/legacy schema: keep the given title


def _apply_title_rule(conn, volume_id, volume_title, volume_ord):
    from etl import itemtypes
    cols = {r[1] for r in conn.execute("PRAGMA table_info(volumes)")}
    if "ord" not in cols:
        conn.execute("ALTER TABLE volumes ADD COLUMN ord INTEGER")
    r = conn.execute(
        "SELECT v.volume_code, rt.code AS rc, rt.name AS rn, m.name AS king,"
        " m.reign_start FROM volumes v"
        " JOIN roll_types rt ON rt.id = v.roll_type_id"
        " LEFT JOIN monarchs m ON m.id = v.monarch_id WHERE v.id = ?",
        (volume_id,)).fetchone()
    if not r:
        return
    m = re.search(r"_vol\.?\s*(\d+)", r["volume_code"] or "")
    vol_no = int(m.group(1)) if m else None
    # A volume titled "(1025–1597)" is advertising two misread numerals. The
    # span comes from the dates we trust; only if the volume has none at all
    # does it fall back to every date it holds.
    yy = conn.execute(
        "SELECT MIN(year), MAX(year) FROM entries WHERE volume_id=?"
        " AND COALESCE(date_confidence,'') <> 'uncertain'", (volume_id,)).fetchone()
    if yy[0] is None:
        yy = conn.execute("SELECT MIN(year), MAX(year) FROM entries"
                          " WHERE volume_id=?", (volume_id,)).fetchone()
    reign_y = int(r["reign_start"][:4]) if r["reign_start"] else None
    conn.execute("UPDATE volumes SET title=?, ord=? WHERE id=?",
                 (volume_title(r["rn"], r["king"], vol_no, yy[0], yy[1],
                               crown=itemtypes.issued_by_crown(r["rc"])),
                  volume_ord(r["rc"], reign_y, vol_no), volume_id))
    conn.commit()


def reclassify(conn, quiet: bool = False) -> int:
    """Re-type the OCR entries with the current shared classifier.

    Idempotent repair pass: the OCR path once used a private lead-word list that
    could not see (e.g.) the Fine Rolls' 'Commitment…' formula, so a third of
    its typed rows sat at 'other'. Walks each volume in entry order, threading
    prev_type so 'The like…' inherits, and updates only rows whose type
    changes. Run once after a classifier improvement; safe to re-run."""
    from etl.aalt.parse_calendar import classify_type
    changed = 0
    vols = [r[0] for r in conn.execute(
        "SELECT DISTINCT volume_id FROM entries WHERE source='ia'")]
    for vid in vols:
        prev = None
        updates = []
        for eid, text, cur in conn.execute(
                "SELECT id, entry_text, primary_type FROM entries"
                " WHERE volume_id=? AND source='ia' ORDER BY entry_order", (vid,)):
            code = classify_type(text or "", prev)
            prev = code
            if code != cur:
                updates.append((code, eid))
        if updates:
            conn.executemany("UPDATE entries SET primary_type=? WHERE id=?", updates)
            conn.commit()
            changed += len(updates)
    if not quiet:
        print(f"  reclassified {changed:,} OCR entries across {len(vols)} volumes")
    return changed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.ingest", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db")
    ap.add_argument("jsonl", nargs="*")
    ap.add_argument("--volume-code")
    ap.add_argument("--title")
    ap.add_argument("--monarch", help="short_code, e.g. edw1")
    ap.add_argument("--roll", default="patent")
    ap.add_argument("--reclassify", action="store_true",
                    help="maintenance: re-type stored OCR entries with the current classifier")
    ap.add_argument("--retitle", action="store_true",
                    help="maintenance: rebuild every volume's title and sort key"
                         " from what the DB now holds")
    args = ap.parse_args(argv)
    if args.retitle:
        conn = db_connect(args.db)
        ids = [r[0] for r in conn.execute("SELECT id FROM volumes")]
        for vid in ids:
            apply_title_rule(conn, vid)
        print(f"retitled {len(ids)} volumes")
        conn.close()
        return 0
    if args.reclassify:
        conn = db_connect(args.db)
        reclassify(conn)
        conn.close()
        return 0
    if not (args.jsonl and args.volume_code and args.title and args.monarch):
        ap.error("ingest needs jsonl + --volume-code + --title + --monarch")
    if not os.path.exists(args.db):
        print(f"DB not found: {args.db}", file=sys.stderr)
        return 2
    if os.path.basename(args.db) == "rolls.db":
        print("refusing to ingest into the live rolls.db — use a copy", file=sys.stderr)
        return 2
    r = ingest(args.db, args.jsonl, args.volume_code, args.title, args.monarch, args.roll)
    print(f"ingested {r['entries']} entries as volume '{r['volume_code']}' "
          f"(id {r['volume_id']}), {r['date_range'][0]}..{r['date_range'][1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
