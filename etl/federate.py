"""Layer-2 federation hub — the factoid/assertion layer above native sources.

See docs/FEDERATION.md. The principle (after PASE / PoMS): we do not store
"facts about people". We store that **a source makes a statement about a
person-reference** (an *attestation*), and, *separately*, that the reference
**probably refers to** a given person (a *person_assertion*, with confidence,
method and status). Identity is a contestable claim, not a fact.

This module owns four hub tables and never touches the native source tables:

    sources            registry of every integrated corpus (+ its terms)
    attestations       one row per person-mention, pointing BACK into a
                       native record (entries.id, a CP40 membrane, a soldier
                       row hash, ...) plus a link out to the original scan
    person_assertions  "attestation R refers to person P" — separable and
                       contestable, so the pipeline and curators can disagree
    person_same_as     SNAP-style links to OTHER projects' person URIs

The separation guarantee is structural: because every attestation carries
``source_id`` + ``record_domain``, "patent/calendar-roll only" is a filter,
never a migration. Native tables are only ever *indexed alongside*, not merged.

Generators read a native table and emit attestations + assertions for it. The
first is patent/close, derived from the existing ``entry_persons`` mention layer
(170k exact-string links -> confirmed; inferred wife/relation links -> candidate).

Projecting only the links that hold no attestation (`--only-unattested`): on
2026-11-17, rehearsing the ingest of three Iowa patent volumes end to end,
`etl.verify` failed the hub's three 1:1 gates, each short by exactly the
34,947 links `etl.people --link-volumes` had written
(docs/review/2026-11-17-the-write-rehearsed-end-to-end.md). The whole pass
clears the source and copies every entry's date, place and act type again,
which on that clone rewrote 247,692 served attestations whose entries had
changed since. With the flag it clears nothing, projects only the links that
hold no attestation and asserts only the attestations that hold no
assertion: there, 34,947 of each, the whole pass's rows exactly, and 0
served rows changed.

Usage
-----
    python3 -m etl.federate data/rolls.db              # (re)build the hub
    python3 -m etl.federate data/rolls.db --schema-only
    python3 -m etl.federate data/rolls.db --only-unattested
"""
from __future__ import annotations

import argparse
import sqlite3

from etl.db import columns, connect as db_connect
import sys

# Native-source registry rows. native_table is the Layer-1 table holding the
# rich records; record_domain is what makes cross-source separation queryable.
PATENT_CLOSE = {
    "key": "patent-close",
    "name": "Reading the Rolls",
    "record_domain": "chancery",
    "native_table": "entries",
    "period_start": 1216, "period_end": 1509,
    "provenance": "our own OCR + structured extraction of the printed calendars",
    "license": "Crown copyright text (public domain); our transcription CC-BY",
    "terms_notes": "public-domain source text; link back to the source page per entry",
    "source_url": "https://readingtherolls.com/",
}

# PARKED — Phase 5, not integrated yet (see docs/FEDERATION.md §9). The scraper
# exists (etl/soldiers.py) and data is cached, but this source is deliberately
# NOT registered into the live hub until its phase arrives. Kept here only as the
# spec for that future loader.
SOLDIER = {
    "key": "soldier",
    "name": "The Soldier in Later Medieval England",
    "record_domain": "military",
    "native_table": "soldier_records",
    "period_start": 1369, "period_end": 1453,
    "provenance": "scraped from medievalsoldier.org (prefix-chunked, throttled)",
    "license": "AHRC project; compiled third-party data",
    "terms_notes": "ASK FIRST / verify reuse terms; link back, do not rehost",
    "source_url": "https://www.medievalsoldier.org/database/",
}


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS sources (
        id            INTEGER PRIMARY KEY,
        key           TEXT UNIQUE NOT NULL,
        name          TEXT NOT NULL,
        record_domain TEXT NOT NULL,
        native_table  TEXT,
        period_start  INTEGER,
        period_end    INTEGER,
        provenance    TEXT,
        license       TEXT,
        terms_notes   TEXT,
        source_url    TEXT
    );

    CREATE TABLE IF NOT EXISTS attestations (
        id              INTEGER PRIMARY KEY,
        uri             TEXT UNIQUE NOT NULL,     -- stable, citable
        source_id       INTEGER NOT NULL REFERENCES sources(id),
        record_domain   TEXT NOT NULL,            -- denormalized for fast filtering
        native_ref      TEXT NOT NULL,            -- id/citation INTO the native table
        raw_person_form TEXT,                     -- the name as it appears
        role            TEXT,                     -- grantee | litigant | soldier | ...
        date_start      TEXT,
        date_end        TEXT,
        year            INTEGER,
        place_id        INTEGER REFERENCES locations(id),
        link_back_uri   TEXT,                     -- source page / scan / membrane
        confidence      REAL                      -- confidence in the MENTION itself
    );
    CREATE INDEX IF NOT EXISTS idx_att_source ON attestations(source_id);
    CREATE INDEX IF NOT EXISTS idx_att_domain ON attestations(record_domain);
    CREATE INDEX IF NOT EXISTS idx_att_native ON attestations(source_id, native_ref);

    CREATE TABLE IF NOT EXISTS person_assertions (
        id             INTEGER PRIMARY KEY,
        attestation_id INTEGER NOT NULL REFERENCES attestations(id),
        person_id      INTEGER NOT NULL REFERENCES persons(id),
        confidence     REAL,
        method         TEXT,   -- exact | contextual | manual | external_id
        status         TEXT,   -- candidate | confirmed | rejected
        asserted_by    TEXT    -- pipeline | curator | partner
    );
    CREATE INDEX IF NOT EXISTS idx_pa_person ON person_assertions(person_id);
    CREATE INDEX IF NOT EXISTS idx_pa_att ON person_assertions(attestation_id);
    CREATE INDEX IF NOT EXISTS idx_pa_status ON person_assertions(status);

    CREATE TABLE IF NOT EXISTS person_same_as (
        id           INTEGER PRIMARY KEY,
        person_id    INTEGER NOT NULL REFERENCES persons(id),
        external_uri TEXT NOT NULL,
        relation     TEXT,    -- sameAs | probableSameAs
        confidence   REAL,
        UNIQUE(person_id, external_uri)
    );
    CREATE INDEX IF NOT EXISTS idx_sameas_person ON person_same_as(person_id);

    -- What a Wikidata id actually names. Without it every authority link on
    -- the site reads "Wikidata", which tells a reader nothing and makes three
    -- competing candidates indistinguishable. Filled offline from the
    -- reconciliation cache (etl.reconcile --labels), shared by people and
    -- places alike.
    CREATE TABLE IF NOT EXISTS wikidata_labels (
        qid         TEXT PRIMARY KEY,
        label       TEXT,
        description TEXT,
        birth_year  INTEGER,
        death_year  INTEGER
    );
    """)
    # a database made before the lifespan mattered keeps its rows and gains
    # the columns
    have = columns(conn, "wikidata_labels")
    for col in ("birth_year", "death_year"):
        if col not in have:
            conn.execute(f"ALTER TABLE wikidata_labels ADD COLUMN {col} INTEGER")
    conn.commit()


def register_source(conn: sqlite3.Connection, src: dict) -> int:
    """Upsert a source by its stable key; return its id."""
    cols = ("key", "name", "record_domain", "native_table", "period_start",
            "period_end", "provenance", "license", "terms_notes", "source_url")
    vals = [src.get(c) for c in cols]
    conn.execute(
        f"INSERT INTO sources ({','.join(cols)}) VALUES ({','.join('?'*len(cols))}) "
        "ON CONFLICT(key) DO UPDATE SET "
        + ", ".join(f"{c}=excluded.{c}" for c in cols[1:]),
        vals)
    conn.commit()
    return conn.execute("SELECT id FROM sources WHERE key=?",
                        (src["key"],)).fetchone()[0]


def _clear_source(conn: sqlite3.Connection, source_id: int) -> None:
    """Drop a source's hub rows so generation is idempotent."""
    conn.execute(
        "DELETE FROM person_assertions WHERE attestation_id IN "
        "(SELECT id FROM attestations WHERE source_id=?)", (source_id,))
    conn.execute("DELETE FROM attestations WHERE source_id=?", (source_id,))


def generate_patent_close(conn: sqlite3.Connection,
                          unattested_only: bool = False) -> dict:
    """Project the existing entry_persons mention layer into the hub.

    Each (entry, person) link becomes an attestation anchored to the entry (with
    a REF link-back) and a person_assertion carrying the link's confidence and
    method. exact_string links are 'confirmed'; inferred wife/relation links are
    'candidate' — surfaced as probable, never silently merged (FEDERATION.md §5).

    With `unattested_only` nothing is cleared: only the links that hold no
    attestation are projected, and only the attestations that hold no
    assertion are asserted (module docstring).
    """
    sid = register_source(conn, PATENT_CLOSE)
    if not unattested_only:
        _clear_source(conn, sid)
    before = conn.execute("SELECT COUNT(*) FROM attestations WHERE source_id=?",
                          (sid,)).fetchone()[0]
    new_links = (" WHERE NOT EXISTS (SELECT 1 FROM attestations x"
                 " WHERE x.uri = 'patent-close:ep' || ep.id)"
                 if unattested_only else "")
    new_atts = (" WHERE NOT EXISTS (SELECT 1 FROM person_assertions y"
                " WHERE y.attestation_id = a.id)" if unattested_only else "")

    # attestation per mention; uri encodes the entry_persons row for a stable,
    # collision-free citable id and an indexed join below.
    conn.execute("""
        INSERT INTO attestations
          (uri, source_id, record_domain, native_ref, raw_person_form,
           role, date_start, year, place_id, link_back_uri, confidence)
        SELECT 'patent-close:ep' || ep.id, ?, 'chancery',
               CAST(e.id AS TEXT), p.canonical_name,
               e.primary_type, e.entry_date, e.year, e.location_id,
               e.source_url, 1.0
        FROM entry_persons ep
        JOIN entries e ON e.id = ep.entry_id
        JOIN persons p ON p.id = ep.person_id
    """ + new_links, (sid,))

    # identity claim per mention; indexed uri join keeps this fast at ~188k rows.
    conn.execute("""
        INSERT INTO person_assertions
          (attestation_id, person_id, confidence, method, status, asserted_by)
        SELECT a.id, ep.person_id, ep.confidence,
               CASE ep.method WHEN 'exact_string' THEN 'exact'
                              ELSE 'contextual' END,
               CASE ep.method WHEN 'exact_string' THEN 'confirmed'
                              ELSE 'candidate' END,
               'pipeline'
        FROM entry_persons ep
        JOIN attestations a ON a.uri = 'patent-close:ep' || ep.id
    """ + new_atts)
    conn.commit()

    n_att = conn.execute("SELECT COUNT(*) FROM attestations WHERE source_id=?",
                         (sid,)).fetchone()[0]
    n_conf = conn.execute(
        "SELECT COUNT(*) FROM person_assertions WHERE status='confirmed'"
    ).fetchone()[0]
    n_cand = conn.execute(
        "SELECT COUNT(*) FROM person_assertions WHERE status='candidate'"
    ).fetchone()[0]
    return {"attestations": n_att, "confirmed": n_conf, "candidate": n_cand,
            "added": n_att - before}


def build(db_path: str, schema_only: bool = False, quiet: bool = False,
          unattested_only: bool = False) -> dict:
    conn = db_connect(db_path)
    try:
        ensure_schema(conn)
        # Only sources actually integrated are registered. Soldier (Phase 5) is
        # intentionally NOT registered yet — see the SOLDIER note above.
        if schema_only:
            return {"schema": "ensured"}
        res = generate_patent_close(conn, unattested_only=unattested_only)
        if not quiet and unattested_only:
            print(f"patent-close -> {res['added']} attestations added for links"
                  f" that held none, {res['attestations']} in all, "
                  f"{res['confirmed']} confirmed + {res['candidate']} candidate"
                  " assertions; nothing cleared")
        elif not quiet:
            print(f"patent-close -> {res['attestations']} attestations, "
                  f"{res['confirmed']} confirmed + {res['candidate']} candidate "
                  "assertions")
        return res
    finally:
        conn.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.federate", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db", nargs="?", default="data/rolls.db")
    ap.add_argument("--schema-only", action="store_true",
                    help="create the hub tables + register sources, no generation")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument(
        "--only-unattested", action="store_true",
        help="project only the entry_persons links that hold no attestation,"
             " clearing nothing; every other attestation and assertion is"
             " left as it is")
    args = ap.parse_args(argv)
    res = build(args.db, schema_only=args.schema_only, quiet=args.quiet,
                unattested_only=args.only_unattested)
    if not args.quiet:
        print(f"Done: {res}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
