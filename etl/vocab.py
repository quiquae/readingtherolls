"""Anything you can search by, you can cite.

Names got stable identity first (`etl/identity.py`), because a person is the
hardest case. But a reader narrowing to *sheriff of Kent*, or to the printed
index's *Exchequer* heading, is making the same kind of claim and needs the
same kind of address: one that survives a rebuild, and that a footnote can
carry.

Four vocabularies, one rule. Each term gets an opaque serial minted once and
matched thereafter on a fingerprint of what it *is*, never on its row id or
its spelling:

| kind      | serial | address                     | fingerprint            |
|-----------|--------|-----------------------------|------------------------|
| `office`  | `o123` | `/office/sheriff-of-kent`   | role + jurisdiction    |
| `subject` | `s456` | `/subject/exchequer`        | the folded heading     |
| `theme`   | `t7`   | `/theme/land`               | the theme code         |
| `place`   | `l89`  | `/place/westminster`        | name + county          |

The office numbers say why this matters. There are 8,523 office rows built
from **73 distinct role words** and 6,456 raw place strings, and 70% of them
have exactly one holder: that is not a vocabulary, it is a string dump, and
"Serjeant of Th" is not an office anyone should be able to cite. Minting
identity per (role, jurisdiction) is the first step to collapsing it, because
it names what the office *is* separately from how one clerk spelled it.

    python3 -m etl.vocab data/rolls_current.db
"""
from __future__ import annotations

import hashlib
import sqlite3
import sys

from .db import connect, table_exists
from .textnorm import fold_name, slugify
from .cli import db_from_argv

KINDS = ("office", "subject", "theme", "place")

SCHEMA = """
CREATE TABLE IF NOT EXISTS term_identity (
  kind        TEXT NOT NULL CHECK (kind IN ('office','subject','theme','place')),
  ref         TEXT NOT NULL,
  stable_id   TEXT NOT NULL,
  slug        TEXT NOT NULL,
  label       TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  PRIMARY KEY (kind, ref)
);
-- NOT unique: two rows naming one office share its serial, which is the
-- duplication this layer exists to make visible. (kind, ref) is the key.
CREATE INDEX IF NOT EXISTS idx_term_identity_serial
  ON term_identity(stable_id);
CREATE INDEX IF NOT EXISTS idx_term_identity_slug ON term_identity(kind, slug);
"""

PREFIX = {"office": "o", "subject": "s", "theme": "t", "place": "l"}


def _fp(*parts: object) -> str:
    joined = "\x1f".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:20]


def collect(conn: sqlite3.Connection) -> list[tuple[str, str, str, str]]:
    """(kind, ref, label, fingerprint) for every term the site can filter by."""
    out: list[tuple[str, str, str, str]] = []

    if table_exists(conn, "offices"):
        for r in conn.execute(
                "SELECT id, canonical_name, title, of_place FROM offices"):
            role, place = (r["title"] or "").strip(), (r["of_place"] or "").strip()
            label = (r["canonical_name"] or role or "").strip()
            if not label:
                continue
            # The fingerprint is what the office IS, so two spellings of one
            # jurisdiction can later be folded without the serial moving.
            out.append(("office", str(r["id"]), label,
                        _fp("office", fold_name(role), fold_name(place))))

    if table_exists(conn, "entry_subjects"):
        for r in conn.execute(
                "SELECT subject, count(*) n FROM entry_subjects"
                " WHERE subject IS NOT NULL AND subject <> ''"
                " GROUP BY subject"):
            out.append(("subject", r["subject"], r["subject"],
                        _fp("subject", fold_name(r["subject"]))))

    if table_exists(conn, "entry_themes"):
        for r in conn.execute(
                "SELECT theme, count(*) n FROM entry_themes"
                " WHERE theme IS NOT NULL AND theme <> '' GROUP BY theme"):
            out.append(("theme", r["theme"], r["theme"],
                        _fp("theme", r["theme"])))

    if table_exists(conn, "locations"):
        for r in conn.execute(
                "SELECT id, slug, canonical_name, county FROM locations"):
            label = (r["canonical_name"] or r["slug"] or "").strip()
            if not label:
                continue
            out.append(("place", str(r["id"]), label,
                        _fp("place", fold_name(label), fold_name(r["county"] or ""))))
    return out


def mint(rows, prior: dict[str, str] | None = None) -> list[tuple]:
    """Assign serials, preserving any already recorded.

    Two terms can share a fingerprint — two office rows for one real office is
    exactly the duplication this layer exists to expose — so they share a
    SERIAL and differ by their ref. That is the honest answer: one office, two
    rows, one citable address.
    """
    prior = prior or {}
    used = set(prior.values())
    counters = {k: 0 for k in KINDS}
    by_fp: dict[str, str] = {}
    out: list[tuple] = []

    for kind, ref, label, fp in rows:
        sid = prior.get(fp) or by_fp.get(fp)
        if sid is None:
            pre = PREFIX[kind]
            counters[kind] += 1
            while f"{pre}{counters[kind]}" in used:
                counters[kind] += 1
            sid = f"{pre}{counters[kind]}"
            used.add(sid)
        by_fp[fp] = sid
        out.append((kind, ref, sid, slugify(label) or sid, label, fp))
    return out


def run(db_path: str) -> dict[str, int]:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        prior = {r["fingerprint"]: r["stable_id"]
                 for r in conn.execute(
                     "SELECT fingerprint, stable_id FROM term_identity")}
        rows = mint(collect(conn), prior)
        conn.execute("DELETE FROM term_identity")
        conn.executemany(
            "INSERT INTO term_identity (kind, ref, stable_id, slug, label,"
            " fingerprint) VALUES (?,?,?,?,?,?)", rows)
        conn.commit()
        counts = {k: 0 for k in KINDS}
        serials = {k: set() for k in KINDS}
        for kind, _ref, sid, *_ in rows:
            counts[kind] += 1
            serials[kind].add(sid)
        return {"rows": dict(counts),
                "terms": {k: len(v) for k, v in serials.items()}}
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    for k in KINDS:
        rows, terms = n["rows"][k], n["terms"][k]
        folded = f"  ({rows - terms:,} duplicate rows share a serial)" if rows != terms else ""
        print(f"{k:8s} {terms:6,} citable terms from {rows:6,} rows{folded}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
