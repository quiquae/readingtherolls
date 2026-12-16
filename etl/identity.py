"""Stable identity: the one thing a rebuild must never re-derive.

Every URL the site publishes is a promise. Today the site cannot keep it:
entry slugs are named after the scan they were read from, person slugs are
built from a name plus an insertion-order suffix, so `john-de-grey-2` can be a
different human after the next build, and a re-OCR renames the corpus.

This module mints identity ONCE and records it:

* **Entries** get an *edition coordinate* — `ccr07.532.3`, the seventh Close
  Rolls volume, printed page 532, third act on it. It is stable because the
  printed page is stable, and it is citable in a footnote as it stands.
  Entries whose page is not yet recovered get `ccr07.x4821`: the `x` says
  plainly that this one is not page-pinned, and it becomes a pinned id (with a
  recorded redirect) when the page is found.

  Two scans of one printed writ therefore land on ONE id by construction —
  `entry_rereadings` names the fuller reading, and the second reading becomes
  a non-primary witness of the same coordinate rather than a second entry
  double-counted in every total.

* **Persons** get an opaque serial — `p84213` — assigned once and never
  reused. A rebuild MATCHES freshly-extracted people to existing serials by
  the entries they are attested in, never by their name, so renaming
  Saukevill to Sackville moves no URL.

Both maps are written to `curation/` as TSV. **A person's serial is read back
from the corpus's own table, and from the file only where the corpus has
none.** Measured 2026-11-10 on
a clone of the served corpus: the `.tsv` files are git-ignored (only the 22
August `.tsv.gz` are tracked), so a fresh worktree has none, and a re-run from
one gave 121,241 of 285,423 persons a new serial under an unchanged
fingerprint (p66048 -> p3530), each a published `/person/p...` address
(`web/permalinks.py`) broken. Neither saved file would have kept them: the 21
September `.tsv` lacks 101,694 of the served fingerprints and the `.gz` 93,070.
The served `person_identity` was the only record of its own serials. Read
from it, the same run keeps all 285,423 (`served_serials` says why entries
are not read back the same way).

**A served person keeps its serial when it gains attestations.** Measured
2026-11-17 on a clone of the served corpus with three Iowa patent volumes
ingested and linked by `etl.people --link-volumes`: run after that pass,
this module re-minted 13,025 served serials (p943 -> p285424) and exited 0.
A person's fingerprint hashes their first 12 coordinates, so all 5,376
persons with fewer than 12 who gained one had a new fingerprint (none of
the 5,272 with 12 or more did), and 7,649 more had gained nothing: a twin
row sharing one fingerprint took the plain one its partner left. Run before
that pass, the 8,282 persons it minted got no serial. So a served person
whose attestations among the entries the corpus already served still give
the fingerprint it serves keeps its serial by row id (`served_people`), and
is written under its new fingerprint: on the same clone, 0 serials moved
and all 293,705 persons hold one.

    python3 -m etl.identity data/rolls_current.db
"""
from __future__ import annotations

import csv
import hashlib
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from .db import connect, table_exists
from .editions import load_editions
from .cli import db_from_argv

CURATION = Path("curation")
ENTRY_IDS = CURATION / "entry_ids.tsv"
PERSON_IDS = CURATION / "person_ids.tsv"

SCHEMA = """
CREATE TABLE IF NOT EXISTS entry_identity (
  entry_id    INTEGER PRIMARY KEY REFERENCES entries(id),
  stable_id   TEXT NOT NULL,
  form        TEXT NOT NULL CHECK (form IN ('pinned','unpinned')),
  is_primary  INTEGER NOT NULL DEFAULT 1,
  fingerprint TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entry_identity_stable ON entry_identity(stable_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_entry_identity_one_primary
  ON entry_identity(stable_id) WHERE is_primary = 1;

CREATE TABLE IF NOT EXISTS person_identity (
  person_id   INTEGER PRIMARY KEY REFERENCES persons(id),
  stable_id   TEXT NOT NULL UNIQUE,
  fingerprint TEXT NOT NULL
);
"""


def _fingerprint(*parts: object) -> str:
    """A short, stable content hash. Identity survives a rebuild by matching
    on this, never on a row id or a name."""
    joined = "\x1f".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:20]


def _load_map(path: Path, key: str, value: str) -> dict[str, str]:
    p = Path(path)
    if not p.exists():
        return {}
    with open(p, newline="") as f:
        return {r[key]: r[value] for r in csv.DictReader(f, delimiter="\t")}


def served_serials(conn: sqlite3.Connection) -> dict[str, str]:
    """fingerprint -> person serial as this corpus already serves it, or {}.

    Persons only. An entry's coordinate is not read back this way: 1,159 of
    the served entries' fingerprints changed after they were minted (a text
    edited, or the occurrence index a repeated text carries shifted), so an
    old fingerprint can now name ANOTHER entry, which would take that
    entry's coordinate. Read from the served table, 88 coordinates moved and,
    through them, 19 serials; read from no file at all, by page and order,
    0 of 584,660 moved. A person's fingerprint is made of those coordinates,
    so it is unchanged wherever they are.
    """
    if not table_exists(conn, "person_identity"):
        return {}
    return {r[0]: r[1] for r in conn.execute(
        "SELECT fingerprint, stable_id FROM person_identity")}


def served_moves(conn: sqlite3.Connection, entry_rows: list[tuple],
                 person_rows: list[tuple], show: int = 3) -> str | None:
    """Why this run must write nothing, or None: a served address would move.

    Measured 2026-11-10: with the main checkout's 21 September
    `curation/entry_ids.tsv` as its prior, a re-run moved 88 served entry
    coordinates and, through them, 19 person serials, and exited 0. So a
    primary coordinate the corpus already serves may change only from
    unpinned to pinned (its page found, the designed move), and a serial
    never under an unchanged fingerprint. Compared by row id, which a
    re-run on one corpus keeps; a re-ingested volume's rows are new ids,
    so they are minted, not compared.
    """
    msgs: list[str] = []
    if table_exists(conn, "entry_identity"):
        served = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT entry_id, stable_id, form FROM entry_identity WHERE is_primary = 1")}
        bad = [(eid, served[eid][0], sid)
               for eid, sid, form, primary, _fp in entry_rows
               if primary and eid in served and sid != served[eid][0]
               and not (served[eid][1] == "unpinned" and form == "pinned")]
        if bad:
            msgs.append(f"{len(bad):,} served entry coordinate(s) would move ("
                        + "; ".join(f"entry {e} {a} -> {b}" for e, a, b in bad[:show])
                        + ")")
    if table_exists(conn, "person_identity"):
        served_p = {r[0]: (r[1], r[2]) for r in conn.execute(
            "SELECT person_id, stable_id, fingerprint FROM person_identity")}
        bad_p = [(pid, served_p[pid][0], sid) for pid, sid, fp in person_rows
                 if pid in served_p and fp == served_p[pid][1]
                 and sid != served_p[pid][0]]
        if bad_p:
            msgs.append(f"{len(bad_p):,} served person serial(s) would change under an"
                        " unchanged fingerprint ("
                        + "; ".join(f"person {p} {a} -> {b}" for p, a, b in bad_p[:show])
                        + ")")
    if not msgs:
        return None
    return ("etl.identity: nothing written: " + "; ".join(msgs) + ". A published"
            " address is a promise. If curation/entry_ids.tsv is present, it is an"
            " older record of these fingerprints: run where it is absent, and"
            " page and order give every coordinate back.")


def _write_map(path: Path, header: list[str], rows: list[tuple]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(header)
        w.writerows(rows)


# --------------------------------------------------------------- entries


def canonical_readings(conn: sqlite3.Connection) -> dict[int, int]:
    """second-reading entry id -> the kept (fuller) reading's entry id.

    `entry_rereadings` already records which of two scans of one printed writ
    is the fuller reading. Following it here is what makes 92,327 duplicate
    rows collapse onto one citable coordinate instead of being counted twice
    on every person page and in every total.
    """
    if not table_exists(conn, "entry_rereadings"):
        return {}
    return {r["other_id"]: r["entry_id"]
            for r in conn.execute(
                "SELECT entry_id, other_id FROM entry_rereadings")}


def mint_entry_ids(conn: sqlite3.Connection,
                   editions: dict[str, str] | None = None,
                   prior: dict[str, str] | None = None) -> list[tuple]:
    """Assign every entry its edition coordinate.

    Returns rows of (entry_id, stable_id, form, is_primary, fingerprint).
    """
    editions = editions if editions is not None else load_editions()
    prior = prior if prior is not None else _load_map(ENTRY_IDS, "fingerprint", "stable_id")
    secondary = canonical_readings(conn)

    rows = conn.execute(
        "SELECT e.id, e.volume_id, e.page_number, e.entry_order, e.text_hash,"
        "       v.volume_code"
        "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
        " ORDER BY e.volume_id, e.page_number, e.entry_order, e.id"
    ).fetchall()

    edition_of: dict[int, str] = {}
    primaries: list[sqlite3.Row] = []
    for r in rows:
        ed = editions.get(r["volume_code"])
        if ed:
            edition_of[r["id"]] = ed
        if r["id"] not in secondary:
            primaries.append(r)

    # Pinned ids: sequence within (edition, printed page). Sorting is by
    # entry_order then id, so the third act on page 532 is always the third.
    on_page: dict[tuple[str, int], int] = defaultdict(int)
    unpinned_n: dict[str, int] = defaultdict(int)
    assigned: dict[int, tuple[str, str, str]] = {}   # entry_id -> (sid, form, fp)
    # A coordinate identifies ONE record, so a coordinate handed out in this
    # run cannot be handed out again. Two entries of one edition can carry the
    # same text (the clerks repeated themselves, and the scan repeats them),
    # which gives them one fingerprint and would otherwise claim one id.
    taken: set[str] = set()
    # ...and their FINGERPRINTS must differ too, or a re-run reads one
    # remembered id for both and swaps them between the two records. The
    # occurrence index is stable because the ordering above is.
    seen_text: dict[tuple[str, str], int] = defaultdict(int)

    def _free(candidate: str, bump) -> str:
        sid = candidate
        n = 2
        while sid in taken:
            sid = bump(n)
            n += 1
        taken.add(sid)
        return sid

    for r in primaries:
        ed = edition_of.get(r["id"])
        if not ed:
            continue                      # volume outside the bibliography
        seen_text[(ed, r["text_hash"])] += 1
        nth = seen_text[(ed, r["text_hash"])]
        fp = _fingerprint(ed, r["text_hash"], nth if nth > 1 else "")
        remembered = prior.get(fp)
        if r["page_number"] is not None:
            key = (ed, r["page_number"])
            on_page[key] += 1
            page = r["page_number"]
            base = remembered if remembered and remembered not in taken \
                else f"{ed}.{page}.{on_page[key]}"
            sid = _free(base, lambda n: f"{ed}.{page}.{on_page[key]}-{n}")
            form = "pinned"
        else:
            unpinned_n[ed] += 1
            base = remembered if remembered and remembered not in taken \
                else f"{ed}.x{unpinned_n[ed]}"
            sid = _free(base, lambda n: f"{ed}.x{unpinned_n[ed]}-{n}")
            form = "unpinned"
        assigned[r["id"]] = (sid, form, fp)

    out: list[tuple] = [(eid, sid, form, 1, fp)
                        for eid, (sid, form, fp) in assigned.items()]

    # A second reading is a witness of the SAME writ: same coordinate, not
    # primary. Its own text hash keeps its fingerprint distinct.
    for other_id, kept_id in secondary.items():
        if kept_id in assigned:
            sid, form, _ = assigned[kept_id]
            out.append((other_id, sid, form, 0, _fingerprint(sid, "witness", other_id)))
    return out


# --------------------------------------------------------------- persons


def person_fingerprints(conn: sqlite3.Connection,
                        entry_sid: dict[int, str],
                        sample: int = 12) -> dict[int, str]:
    """person id -> a fingerprint of the entries they are attested in.

    Names change; attestations do not. The fingerprint is the first 12
    coordinates, so it holds for a person attested 12 times or more whose new
    coordinates sort after those 12, and moves for everyone else who gains
    one: 5,376 of 10,648 served persons on 2026-11-17. `mint_person_ids`
    keeps such a person's serial by row id (`served_people`).
    """
    per: dict[int, list[str]] = defaultdict(list)
    for r in conn.execute(
            "SELECT person_id, entry_id FROM entry_persons ORDER BY person_id, entry_id"):
        sid = entry_sid.get(r["entry_id"])
        if sid:
            per[r["person_id"]].append(sid)
    return {pid: _fingerprint(*sorted(set(sids))[:sample]) for pid, sids in per.items()}


def served_people(conn: sqlite3.Connection
                  ) -> tuple[dict[int, tuple[str, str]], dict[int, str]]:
    """The served person rows by row id, (serial, fingerprint), and the
    served primary coordinates by entry; ({}, {}) for a corpus that serves
    none. Read before either table is cleared (`mint_person_ids`)."""
    if not (table_exists(conn, "person_identity")
            and table_exists(conn, "entry_identity")):
        return {}, {}
    people = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT person_id, stable_id, fingerprint FROM person_identity")}
    coords = {r[0]: r[1] for r in conn.execute(
        "SELECT entry_id, stable_id FROM entry_identity WHERE is_primary = 1")}
    return (people, coords) if people else ({}, {})


def mint_person_ids(conn: sqlite3.Connection,
                    entry_sid: dict[int, str],
                    prior: dict[str, str] | None = None,
                    served: tuple[dict, dict] | None = None) -> list[tuple]:
    """Assign every person an opaque serial, preserving any already minted.

    With `served` (`served_people`), a served person whose attestations among
    the entries the corpus already served still give the fingerprint it
    serves keeps its serial by row id, whatever it has gained since (module
    docstring), and is written under its new fingerprint."""
    prior = prior if prior is not None else _load_map(PERSON_IDS, "fingerprint", "stable_id")
    fps = person_fingerprints(conn, entry_sid)
    held, held_sid = served if served else ({}, {})

    used = set(prior.values()) | {sid for sid, _fp in held.values()}
    next_n = 1
    def _next() -> str:
        nonlocal next_n
        while f"p{next_n}" in used:
            next_n += 1
        sid = f"p{next_n}"
        used.add(sid)
        return sid

    out: list[tuple] = []
    # Persons with no surviving attestation still need an id, so they keep a
    # URL rather than vanishing; they are minted after the attested ones.
    all_ids = [r["id"] for r in conn.execute("SELECT id FROM persons ORDER BY id")]

    def deduplicated(base_of) -> dict[int, str]:
        # Two people can share a fingerprint: same attestations, different
        # rows — a conflation the corpus has not resolved. They must still get
        # one serial each, or a re-run fails on the unique index and, worse,
        # two humans share a URL.
        seen: dict[str, int] = {}
        fp_of: dict[int, str] = {}
        for pid in all_ids:
            base = base_of.get(pid) or _fingerprint("unattested", pid)
            seen[base] = seen.get(base, 0) + 1
            fp_of[pid] = base if seen[base] == 1 else _fingerprint(base, seen[base])
        return fp_of

    fp_of = deduplicated(fps)
    keep: dict[int, str] = {}
    if held:
        # what each person's attestations among the served entries give:
        # deduplicated in row order, as the served run wrote it, or bare,
        # where a row that shares them now did not share them then
        bare = person_fingerprints(conn, held_sid)
        was = deduplicated(bare)
        keep = {pid: held[pid][0] for pid in all_ids if pid in held
                and held[pid][1] in (was[pid], bare.get(pid)
                                     or _fingerprint("unattested", pid))}
    claimed: set[str] = set(keep.values())
    for pid in all_ids:
        fp = fp_of[pid]
        sid = keep.get(pid)
        if sid is None:
            sid = prior.get(fp)
            if sid is None or sid in claimed:
                sid = _next()
            claimed.add(sid)
        out.append((pid, sid, fp))
    return out


# --------------------------------------------------------------- driver


def run(db_path: str, write_files: bool = True) -> dict[str, int]:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        editions = load_editions()
        if not editions:
            raise SystemExit("data/editions.csv missing — run `python3 -m etl.editions` first")

        # read before the table is cleared; the file only for a corpus that
        # holds no serials yet (module docstring)
        person_prior = (served_serials(conn)
                        or _load_map(PERSON_IDS, "fingerprint", "stable_id"))
        served = served_people(conn)

        entry_rows = mint_entry_ids(conn, editions)
        entry_sid = {eid: sid for eid, sid, _f, primary, _fp in entry_rows if primary}
        person_rows = mint_person_ids(conn, entry_sid, prior=person_prior,
                                      served=served)

        # both checked before either table is cleared (served_moves)
        moved = served_moves(conn, entry_rows, person_rows)
        if moved:
            raise SystemExit(moved)

        conn.execute("DELETE FROM entry_identity")
        conn.executemany(
            "INSERT INTO entry_identity (entry_id, stable_id, form, is_primary, fingerprint)"
            " VALUES (?,?,?,?,?)", entry_rows)
        conn.execute("DELETE FROM person_identity")
        conn.executemany(
            "INSERT INTO person_identity (person_id, stable_id, fingerprint) VALUES (?,?,?)",
            person_rows)
        conn.commit()

        if write_files:
            _write_map(ENTRY_IDS, ["fingerprint", "stable_id", "form"],
                       sorted((fp, sid, form) for _e, sid, form, p, fp in entry_rows if p))
            _write_map(PERSON_IDS, ["fingerprint", "stable_id"],
                       sorted((fp, sid) for _p, sid, fp in person_rows))

        pinned = sum(1 for _e, _s, f, p, _fp in entry_rows if f == "pinned" and p)
        unpinned = sum(1 for _e, _s, f, p, _fp in entry_rows if f == "unpinned" and p)
        witnesses = sum(1 for _e, _s, _f, p, _fp in entry_rows if not p)
        return {"pinned": pinned, "unpinned": unpinned,
                "second_readings_collapsed": witnesses, "persons": len(person_rows)}
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    n = run(db)
    print(f"entries: {n['pinned']:,} page-pinned + {n['unpinned']:,} unpinned; "
          f"{n['second_readings_collapsed']:,} second readings folded onto their twin")
    print(f"persons: {n['persons']:,} serials -> {PERSON_IDS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
