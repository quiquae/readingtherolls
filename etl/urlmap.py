"""Every URL the site has ever published keeps working.

Identity moved (see `etl.identity`): entries are now cited by printed-page
coordinate and persons by minted serial. That is only safe if the old
addresses still resolve, so this module writes the map from every historical
path to its successor, and the web layer answers those paths with a permanent
redirect rather than a 404.

It also replaces the family key. `/family/sakvl` was a phonetic skeleton —
an *algorithm's* output in a URL — and the algorithm is wrong in both
directions: `er` gathered Eyre, Eure, Henry and the common noun "heir" into
one page; `burg` merged the de Burgh lineage with anyone living by a bridge.
The replacement is `/name/eure`: the headword the printed General Index
itself prints. A name page asserts nothing about kinship, so re-clustering
spellings changes what it shows without ever moving where it lives.

    python3 -m etl.urlmap data/rolls_current.db
"""
from __future__ import annotations

import sys

from .db import connect, table_exists
from .textnorm import slugify
from .cli import db_from_argv

SCHEMA = """
CREATE TABLE IF NOT EXISTS url_redirects (
  old_path TEXT PRIMARY KEY,
  new_path TEXT NOT NULL,
  kind     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_url_redirects_kind ON url_redirects(kind);

CREATE TABLE IF NOT EXISTS name_groups (
  name_slug    TEXT PRIMARY KEY,
  label        TEXT NOT NULL,
  surname_keys TEXT NOT NULL,   -- '|'-joined; several keys can share a name
  n_people     INTEGER NOT NULL DEFAULT 0,
  n_entries    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_name_groups_label ON name_groups(label);
"""


def person_path(stable_id: str, slug: str | None) -> str:
    """`/person/p565-andrew-de-sackville` — serial authoritative, slug cosmetic."""
    return f"/person/{stable_id}-{slug}" if slug else f"/person/{stable_id}"


def build_name_groups(conn) -> int:
    """Group surname keys under the headword the printed index gives them.

    Two keys that print the same headword become ONE page; that is correct,
    because the page is about the name, not about the clustering algorithm.
    """
    if not table_exists(conn, "family_labels"):
        return 0
    groups: dict[str, dict] = {}
    for r in conn.execute(
            "SELECT fl.surname_key, fl.label,"
            "       COUNT(p.id) AS n_people,"
            "       COALESCE(SUM(p.entry_count), 0) AS n_entries"
            "  FROM family_labels fl"
            "  LEFT JOIN persons p ON p.surname_key = fl.surname_key"
            " GROUP BY fl.surname_key, fl.label"):
        slug = slugify(r["label"] or "")
        if not slug:
            continue
        g = groups.setdefault(slug, {"label": r["label"], "keys": [],
                                     "n_people": 0, "n_entries": 0})
        g["keys"].append(r["surname_key"])
        g["n_people"] += r["n_people"] or 0
        g["n_entries"] += r["n_entries"] or 0

    conn.execute("DELETE FROM name_groups")
    conn.executemany(
        "INSERT INTO name_groups (name_slug, label, surname_keys, n_people, n_entries)"
        " VALUES (?,?,?,?,?)",
        [(slug, g["label"], "|".join(sorted(g["keys"])), g["n_people"], g["n_entries"])
         for slug, g in groups.items()])
    return len(groups)


def build_redirects(conn) -> dict[str, int]:
    """Map every historical path to where that thing lives now."""
    counts = {"entry": 0, "person": 0, "family": 0}
    conn.execute("DELETE FROM url_redirects")

    if table_exists(conn, "entry_identity"):
        rows = conn.execute(
            "SELECT e.slug, ei.stable_id FROM entries e"
            "  JOIN entry_identity ei ON ei.entry_id = e.id"
            " WHERE e.slug IS NOT NULL AND e.slug <> ''").fetchall()
        conn.executemany(
            "INSERT OR IGNORE INTO url_redirects (old_path, new_path, kind) VALUES (?,?,?)",
            [(f"/entry/{r['slug']}", f"/entry/{r['stable_id']}", "entry") for r in rows])
        counts["entry"] = len(rows)

    if table_exists(conn, "person_identity"):
        rows = conn.execute(
            "SELECT p.slug, pi.stable_id FROM persons p"
            "  JOIN person_identity pi ON pi.person_id = p.id"
            " WHERE p.slug IS NOT NULL AND p.slug <> ''").fetchall()
        conn.executemany(
            "INSERT OR IGNORE INTO url_redirects (old_path, new_path, kind) VALUES (?,?,?)",
            [(f"/person/{r['slug']}", person_path(r["stable_id"], r["slug"]), "person")
             for r in rows])
        counts["person"] = len(rows)

    if table_exists(conn, "name_groups"):
        rows = conn.execute("SELECT name_slug, surname_keys FROM name_groups").fetchall()
        pairs = [(f"/family/{key}", f"/name/{r['name_slug']}", "family")
                 for r in rows for key in r["surname_keys"].split("|") if key]
        conn.executemany(
            "INSERT OR IGNORE INTO url_redirects (old_path, new_path, kind) VALUES (?,?,?)",
            pairs)
        counts["family"] = len(pairs)

    return counts


def run(db_path: str) -> dict[str, int]:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        n_names = build_name_groups(conn)
        counts = build_redirects(conn)
        conn.commit()
        counts["name_groups"] = n_names
        return counts
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    c = run(db)
    print(f"name groups: {c['name_groups']:,}")
    print(f"redirects: {c['entry']:,} entry + {c['person']:,} person "
          f"+ {c['family']:,} family = {c['entry']+c['person']+c['family']:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
