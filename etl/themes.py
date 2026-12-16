"""Subject/theme tagging of entries (pilgrimage, trade, crime, …).

Idempotent pass (like etl/enrich.py). Run standalone or via etl.build:

    python3 -m etl.themes data/rolls.db

A theme is assigned when the entry text contains any of its keywords (whole
word, case-insensitive). Themes are intentionally overlapping — one entry can be
both 'crime' and 'church'. This is keyword-based for now; when the volume
*indexes* are re-collected, their subject headings (which archivists already
curated) drop straight into the same ``entry_themes`` table as a higher-trust
``source='index'`` row, with no schema change.

Tagging only the named volumes (`--only-volumes CODE...`): on 2026-11-17, on
a clone of the served corpus with three Iowa patent volumes ingested, the
whole pass gave the 10,831 new rows their 18,773 tags and in the same run
re-tagged 160 served entries (179 tags added, 19 taken away), whose stored
tags are no longer what today's keywords give their text
(docs/review/2026-11-17-the-new-rows-tagged.md).
A companion of an ingest cannot do that. With the flag the pass deletes
nothing: it tags, with the same keywords, only the named volumes' entries,
and a keyword tag one of them already holds that today's keywords would not
give is counted and left. On that clone it wrote exactly the whole pass's
18,773 tags for those entries in 2 s, and no page of any other table or
index in the file moved.
"""
from __future__ import annotations

import argparse
import re
import sqlite3

from etl.db import connect as db_connect
import sys

# code -> (label, [keywords]).  Keywords are matched whole-word, case-insensitive.
THEMES: dict[str, tuple[str, list[str]]] = {
    "pilgrimage": ("Pilgrimage & crusade", [
        "pilgrim", "pilgrimage", "pilgrims", "crusade", "Holy Land", "Compostella",
        "Santiago", "Jerusalem", "beyond seas", "peregrination", "Templar"]),
    "trade": ("Trade & commerce", [
        "merchant", "merchants", "market", "fair", "staple", "wool", "wine",
        "custom", "customs", "toll", "ship", "export", "cargo", "burgess"]),
    "war": ("War & military", [
        "array", "muster", "hauberk", "men-at-arms", "soldiers", "garrison",
        "siege", "war", "arms", "fleet", "admiral", "Scotland", "Gascony", "Wales"]),
    "crime": ("Crime & violence", [
        "felony", "trespass", "robbery", "homicide", "murder", "theft", "gaol",
        "outlaw", "outlawry", "poison", "assault", "indicted", "rape", "burglary"]),
    "church": ("Church & religion", [
        "advowson", "rectory", "vicarage", "chantry", "prebend", "benefice",
        "abbey", "priory", "nunnery", "chapel", "pope", "indulgence", "abbot",
        "prior", "bishop", "monk", "nun", "friar"]),
    "land": ("Land & property", [
        "manor", "messuage", "tenement", "acres", "demesne", "seisin", "escheat",
        "dower", "lands", "rent", "advowson"]),
    "family": ("Family & marriage", [
        "wife", "widow", "daughter", "marriage", "heir", "husband", "dower"]),
    "office": ("Office & administration", [
        "escheator", "sheriff", "bailiff", "keeper", "justice", "constable",
        "coroner", "collector", "steward", "commission", "warden"]),
    "law": ("Law & justice", [
        "oyer", "terminer", "eyre", "assize", "plea", "court", "justices",
        "pardon", "outlawry"]),
    "finance": ("Debt & finance", [
        "debt", "ferm", "exchequer", "tenth", "fifteenth", "subsidy", "loan",
        "recognizance", "tax", "arrears"]),
    "travel": ("Travel & protection", [
        "safe-conduct", "safe conduct", "passage", "letters of attorney",
        "beyond seas", "protection"]),
}

_COMPILED = {code: re.compile(
    "|".join(r"\b" + re.escape(k) + r"\b" for k in kws), re.IGNORECASE)
    for code, (_lbl, kws) in THEMES.items()}
THEME_LABELS = {c: lbl for c, (lbl, _k) in THEMES.items()}
BATCH = 3000


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS entry_themes ("
        " entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,"
        " theme TEXT NOT NULL,"
        " source TEXT NOT NULL DEFAULT 'keyword',"  # 'keyword' | 'index'
        " PRIMARY KEY (entry_id, theme, source));"
        "CREATE INDEX IF NOT EXISTS idx_entry_themes_theme ON entry_themes(theme);")
    conn.commit()


def tag_themes(conn: sqlite3.Connection, quiet: bool = False,
               volume_ids=None) -> dict:
    """Tag every entry, replacing every keyword tag; or with `volume_ids`
    tag only those volumes' entries, deleting nothing (module docstring)."""
    ensure_schema(conn)
    narrow = volume_ids is not None
    ids = sorted(set(volume_ids or ()))
    if narrow and not ids:
        return {"theme_tags": 0, "themed_entries": 0, "entries_read": 0,
                "written": 0, "left": 0}
    if not narrow:
        conn.execute("DELETE FROM entry_themes WHERE source='keyword'")
    only = (f" AND volume_id IN ({','.join('?' * len(ids))})"
            if narrow else "")
    last_id, n_rows, n_entries, n_read, n_written = 0, 0, 0, 0, 0
    while True:
        rows = conn.execute(
            "SELECT id, entry_text FROM entries WHERE id > ?" + only +
            " ORDER BY id LIMIT ?", (last_id, *ids, BATCH)).fetchall()
        if not rows:
            break
        batch = []
        for r in rows:
            text = r["entry_text"] or ""
            hit = False
            for code, rx in _COMPILED.items():
                if rx.search(text):
                    batch.append((r["id"], code))
                    hit = True
            n_entries += 1 if hit else 0
            last_id = r["id"]
        n_read += len(rows)
        cur = conn.executemany(
            "INSERT OR IGNORE INTO entry_themes (entry_id, theme, source)"
            " VALUES (?, ?, 'keyword')", batch)
        n_rows += len(batch)
        n_written += cur.rowcount
        conn.commit()
    stats = {"theme_tags": n_rows, "themed_entries": n_entries}
    if narrow:
        # a keyword tag these entries held that today's code does not give
        # is left as it stands and counted, never deleted
        held = conn.execute(
            "SELECT COUNT(*) FROM entry_themes t JOIN entries e"
            " ON e.id = t.entry_id WHERE t.source = 'keyword'"
            f" AND e.volume_id IN ({','.join('?' * len(ids))})",
            ids).fetchone()[0]
        stats.update(entries_read=n_read, written=n_written,
                     left=held - n_rows)
    if not quiet:
        print(f"themes: {n_rows} tags across {n_entries} entries", file=sys.stderr)
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.themes", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument(
        "--only-volumes", nargs="+", metavar="VOLUME_CODE",
        help="tag only these volumes' entries, deleting nothing; every other"
             " entry's tags are left as they are")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    conn.row_factory = sqlite3.Row
    if args.only_volumes is None:
        tag_themes(conn, args.quiet)
        conn.close()
        return 0
    codes = list(dict.fromkeys(args.only_volumes))
    found = {r[0]: r[1] for r in conn.execute(
        "SELECT volume_code, id FROM volumes WHERE volume_code IN"
        f" ({','.join('?' * len(codes))})", codes)}
    missing = [c for c in codes if c not in found]
    if missing:
        print(f"no such volume: {', '.join(missing)}; nothing written",
              file=sys.stderr)
        conn.close()
        return 2
    ids = list(found.values())
    if not conn.execute(
            "SELECT 1 FROM entries WHERE volume_id IN"
            f" ({','.join('?' * len(ids))}) LIMIT 1", ids).fetchone():
        print(f"the {len(codes)} volume(s) hold no entries; nothing written",
              file=sys.stderr)
        conn.close()
        return 2
    stats = tag_themes(conn, quiet=True, volume_ids=ids)
    conn.close()
    if not args.quiet:
        print(f"themes: read {stats['entries_read']} entries of"
              f" {len(codes)} volume(s), {stats['theme_tags']} tags across"
              f" {stats['themed_entries']} entries: {stats['written']}"
              f" written, {stats['theme_tags'] - stats['written']} already"
              f" held; {stats['left']} held tag(s) today's code would not"
              " give, left as they stand; nothing else written",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
