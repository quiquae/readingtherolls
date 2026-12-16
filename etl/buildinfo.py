"""Which corpus is this? One machine-readable answer.

Nine corpus databases sit in `data/db.nosync/`, ~37 GB between them, and
until now nothing said which one was real: the app's own default pointed at a
retired build while the site served another. Documents disagreed about the
corpus size six ways, from 77,677 entries to 584,660, because each was written
against whichever database was current that week.

`data/rolls_current.db` is the corpus. `data/BUILD_MANIFEST.json` describes
it, and every document that wants to state a number should read it rather
than restate one.

    python3 -m etl.buildinfo data/rolls_current.db
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .db import connect, table_exists
from .cli import db_from_argv

MANIFEST = Path("data/BUILD_MANIFEST.json")


def _meta(conn: sqlite3.Connection, key: str) -> str | None:
    if not table_exists(conn, "meta"):
        return None
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def _git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5,
                             cwd=Path(__file__).resolve().parent.parent)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _fingerprint(path: Path) -> str:
    """First 64 MiB is enough to tell two builds apart without reading 5 GB."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read(64 * 1024 * 1024))
    return h.hexdigest()[:16]


def _editions_count() -> int | None:
    """Printed books, not photographs of them — see etl.editions."""
    p = Path("data/editions.csv")
    if not p.exists():
        return None
    with open(p) as f:
        return max(0, sum(1 for _ in f) - 1)


def _count(conn: sqlite3.Connection, table: str) -> int | None:
    if not table_exists(conn, table):
        return None
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def build_id(manifest: dict) -> str:
    """The cache key for the whole site. Every page is immutable until this
    changes, which is what lets the CDN answer nearly everything."""
    return f"{manifest.get('build_date') or 'unknown'}.{manifest.get('db_fingerprint') or '0'}"


def write_manifest(db_path: Path, out_path: Path = MANIFEST) -> dict:
    db_path = Path(db_path).resolve()
    conn = connect(str(db_path), readonly=True)
    try:
        entries = _count(conn, "entries") or 0
        primary = entries
        if table_exists(conn, "entry_identity"):
            primary = conn.execute(
                "SELECT count(*) FROM entry_identity WHERE is_primary=1").fetchone()[0]
        manifest = {
            "db_file": db_path.name,
            "db_fingerprint": _fingerprint(db_path),
            "build_date": _meta(conn, "build_date"),
            "pipeline_version": _meta(conn, "pipeline_version"),
            "git_commit": _git_commit(),
            "entries_stored": entries,
            "entries_citable": primary,
            "second_readings": entries - primary,
            "persons": _count(conn, "persons"),
            "places": _count(conn, "locations"),
            "scanned_volumes": _count(conn, "volumes"),
            "editions": _editions_count(),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
    finally:
        conn.close()
    manifest["build_id"] = build_id(manifest)
    Path(out_path).write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def read_manifest(path: Path = MANIFEST) -> dict | None:
    p = Path(path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    m = write_manifest(Path(db))
    print(json.dumps(m, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
