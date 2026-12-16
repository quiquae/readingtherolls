"""Test fixtures: a tiny deterministic corpus DB + a TestClient.

The test DB is built from db/schema_sqlite.sql (the contract) with known rows,
so assertions are exact and independent of the CSV fixture sample.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path

import pytest
from etl.canonical import canonical_sql
from etl.config import MONARCHS

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCHEMA = REPO_ROOT / "db" / "schema_sqlite.sql"

TEST_SECRET = "test-secret-not-for-production"
TEST_ADMIN_TOKEN = "test-admin-token"


def build_test_db(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(SCHEMA.read_text())
    c = conn.cursor()
    for i, code in enumerate(("edw1", "edw3"), start=1):
        m = MONARCHS[code]   # reign dates from the one ETL table, never restated
        c.execute("INSERT INTO monarchs (id, short_code, name, reign_start, reign_end)"
                  " VALUES (?, ?, ?, ?, ?)", (i, code, m.name, m.reign_start, m.reign_end))
    c.execute("INSERT INTO roll_types (id, code, name) VALUES (1, 'patent', 'Patent Rolls')")
    c.execute("INSERT INTO roll_types (id, code, name) VALUES (2, 'close', 'Close Rolls')")
    c.execute("INSERT INTO volumes (id, roll_type_id, monarch_id, volume_code, title)"
              " VALUES (1, 1, 1, 'patent/edw1_vol1',"
              " 'Calendar of Patent Rolls, Edward I, vol. I')")
    c.execute("INSERT INTO volumes (id, roll_type_id, monarch_id, volume_code, title)"
              " VALUES (2, 2, 2, 'close/edw3_vol10',"
              " 'Calendar of Close Rolls, Edward III, vol. X')")
    c.execute("INSERT INTO locations (id, slug, canonical_name, county, latitude,"
              " longitude, geocoding_source, geocoding_confidence, entry_count)"
              " VALUES (1, 'westminster', 'Westminster', 'Middlesex',"
              " 51.4994, -0.127, 'manual', 0.95, 3)")
    c.execute("INSERT INTO locations (id, slug, canonical_name, county, entry_count)"
              " VALUES (2, 'canterbury', 'Canterbury', 'Kent', 1)")
    c.execute("INSERT INTO location_variants (location_id, variant_name, frequency)"
              " VALUES (1, 'Westm''', 12)")

    entries = [
        # (id, slug, vol, roll, monarch, date, conf, loc, feast, text)
        (1, "patent-edw1-vol1-1", 1, 1, 1, "1275-05-03", "exact", 1, "St. Blaise",
         "Grant to Joan Sackville of the manor of Bergham, to hold for life "
         "of the king's gift."),
        (2, "patent-edw1-vol1-2", 1, 1, 1, "1275-06-10", "inferred", 1, None,
         "Pardon to William de Monte for the death of Roger the clerk, as it "
         "appears he killed him in self-defence at Westminster."),
        (3, "patent-edw1-vol1-3", 1, 1, 1, "1276-01-15", "uncertain", 2, None,
         "Protection with clause volumus for one year for the prior of "
         "Canterbury, going beyond seas on pilgrimage."),
        (4, "close-edw3-vol10-1", 2, 2, 2, "1354-02-03", "inferred", 1, "St. Blaise",
         "To John de Wyndesore, escheator in the county of Warwick. Order to "
         "cause Walter son and heir of Isabel to have seisin of the lands."),
        (5, "close-edw3-vol10-2", 2, 2, 2, "1354-02-08", "inferred", None, None,
         "Order to pay the arrears of the ferm of the town to the keeper of "
         "the castle, notwithstanding the late ordinance."),
    ]
    for (eid, slug, vol, roll, mon, d, conf, loc, feast, text) in entries:
        c.execute(
            "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
            " membrane, source, source_url, source_ref, source_proxy_url,"
            " raw_date_text, entry_date,"
            " date_confidence, year, month, regnal_year, feast_day, location_id,"
            " raw_location_text, entry_text, entry_order) VALUES"
            " (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (eid, slug, vol, roll, mon, "12d", "ref",
             f"https://reference.example.org/test/{slug}", None,
             f"https://proxy.example.org/test/{slug}",
             d, d, conf, int(d[:4]), int(d[5:7]), 3, feast, loc,
             "Westminster" if loc == 1 else None, text, eid))

    c.execute("INSERT INTO persons (id, slug, canonical_name, display_name,"
              " status, entry_count) VALUES (1, 'joan-sackville',"
              " 'Joan Sackville', 'Joan Sackville', 'candidate', 1)")
    c.execute("INSERT INTO person_variants (person_id, variant_name, frequency)"
              " VALUES (1, 'Joan de Sackvill', 2)")
    c.execute("INSERT INTO entry_persons (entry_id, person_id, confidence, method)"
              " VALUES (1, 1, 0.6, 'exact_string')")

    c.execute("INSERT INTO meta (key, value) VALUES ('build_date', '2026-06-01')")
    c.execute("INSERT INTO meta (key, value) VALUES ('entry_count', '5')")
    c.execute("INSERT INTO meta (key, value) VALUES ('date_min', '1275-05-03')")
    c.execute("INSERT INTO meta (key, value) VALUES ('date_max', '1354-02-08')")
    c.execute("INSERT INTO meta (key, value) VALUES ('corpus', 'fixture')")
    conn.commit()
    conn.close()
    # Derive item segmentation + vocab + prosopography so the item- and
    # person-level features are exercised against a realistic schema.
    from etl.enrich import enrich
    from etl.people import enrich_people
    ec = sqlite3.connect(str(path))
    ec.row_factory = sqlite3.Row
    enrich(ec, quiet=True)
    enrich_people(ec, overrides=None, quiet=True)
    ec.close()


@pytest.fixture(scope="session")
def db_path(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("db") / "test.db"
    build_test_db(p)
    return p


@pytest.fixture()
def subjects_db(db_path, tmp_path):
    """The fixture corpus with a small subject tree.

    tenure, a theme > landholding > alpha: entries 1 and 2. alpha carries a
    Wikidata description of the wrong concept, as 91 subjects did.
    tenure > beta: entry 4 and entry 5, a second scan of it: one reading.
    fairs, a volume editors' index heading: entries 1 and 3.
    """
    import shutil
    from etl import entrytags, identity, taxonomy
    p = tmp_path / "subjects.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    con.executescript(taxonomy.SCHEMA + entrytags.SCHEMA + identity.SCHEMA)
    con.executemany(
        "INSERT INTO taxonomy (tag_id, parent_id, facet, label, depth, kind)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [("tenure", None, "tenure", "Tenure", 0, "facet"),
         ("landholding", "tenure", "tenure", "Landholding", 1, "branch"),
         ("alpha", "landholding", "tenure", "alpha", 2, "leaf"),
         ("beta", "tenure", "tenure", "beta", 1, "leaf"),
         ("fairs", None, "subject", "Fairs", 0, "leaf")])
    con.execute("UPDATE taxonomy SET wikidata_qid = 'Q1798612', definition ="
                " 'Private university in Macon, Georgia' WHERE tag_id = 'alpha'")
    con.executemany(
        "INSERT INTO taxonomy_closure VALUES (?, ?, ?)",
        [(n, n, 0) for n in ("tenure", "landholding", "alpha", "beta", "fairs")]
        + [("tenure", "landholding", 1), ("tenure", "alpha", 2),
           ("tenure", "beta", 1), ("landholding", "alpha", 1)])
    con.executemany(
        "INSERT INTO entry_tag (item_id, entry_id, facet, tag_id)"
        " VALUES (?, ?, ?, ?)",
        [(1, 1, "tenure", "alpha"), (2, 2, "tenure", "alpha"),
         (4, 4, "tenure", "beta"), (5, 5, "tenure", "beta"),
         (11, 1, "subject", "fairs"), (13, 3, "subject", "fairs")])
    con.executemany("INSERT INTO entry_identity VALUES (?, 'g4', 'pinned', ?, 'f')",
                    [(4, 1), (5, 0)])
    con.commit()
    con.close()
    return p


@pytest.fixture()
def subjects_client(subjects_db, monkeypatch):
    """subjects_db served, at a floor of 2."""
    from starlette.testclient import TestClient
    import web.seo
    monkeypatch.setattr(web.seo, "TAG_INDEX_FLOOR", 2)
    monkeypatch.setenv("ROLLS_DB", str(subjects_db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c


@pytest.fixture()
def client(db_path, monkeypatch):
    from starlette.testclient import TestClient

    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    monkeypatch.setenv("SHOW_CITATIONS", "1")  # exercise the citation feature
    monkeypatch.setenv("ADMIN_TOKEN", TEST_ADMIN_TOKEN)
    from web.app import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture()
def client_no_admin_token(db_path, monkeypatch):
    from starlette.testclient import TestClient

    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    monkeypatch.setenv("SHOW_CITATIONS", "1")  # exercise the citation feature
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    from web.app import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def make_valid_flag_token(age_seconds: int = 5) -> str:
    """Build a flag_token as the app would, but back-dated so the >=2s check passes."""
    import hashlib
    import hmac
    import time
    ts = str(int(time.time()) - age_seconds)
    sig = hmac.new(TEST_SECRET.encode(), f"flag:{ts}".encode(),
                   hashlib.sha256).hexdigest()
    return f"{ts}.{sig}"


# ----------------------------------------------------------------------
# A CORPUS THAT CAN EXPRESS A DUPLICATE READING.
#
# The fixture above cannot: it has no entry_identity table, so
# etl.canonical.canonical_sql degrades to "1=1" and every test about
# second readings passes whatever the code does. That is exactly how the
# sitemap came to offer Google 94,625 duplicate entries and the king
# pages to overstate Edward III by 52,323, with a green suite.
#
# Its own copy of the database, because marking an entry a duplicate
# moves counts that a hundred other tests assert.

@pytest.fixture()
def corpus_with_a_duplicate(db_path, tmp_path, monkeypatch):
    """A copy of the fixture in which one entry is a second reading.

    Marked through `entry_identity`, the table etl.canonical actually
    reads, so this exercises the shipped predicate rather than a
    restatement of it.
    """
    p = tmp_path / "dupes.db"
    shutil.copy(db_path, p)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    # THE REAL SCHEMA, copied from the served corpus. A three-column
    # stand-in made the entry page answer 500, because the page reads
    # stable_id and form; a fixture that is not the shape of the thing
    # tests the wrong thing twice over.
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS entry_identity (
          entry_id    INTEGER PRIMARY KEY REFERENCES entries(id),
          stable_id   TEXT NOT NULL,
          form        TEXT NOT NULL CHECK (form IN ('pinned','unpinned')),
          is_primary  INTEGER NOT NULL DEFAULT 1,
          fingerprint TEXT NOT NULL
        );
    """)
    ids = [r["id"] for r in conn.execute("SELECT id FROM entries ORDER BY id")]
    assert len(ids) >= 2, "need two entries to make one a copy of the other"
    keep, dupe = ids[0], ids[-1]
    conn.execute("INSERT OR REPLACE INTO entry_identity VALUES"
                 " (?, 'grp-1', 'pinned', 1, 'fp-1')", (keep,))
    conn.execute("INSERT OR REPLACE INTO entry_identity VALUES"
                 " (?, 'grp-1', 'pinned', 0, 'fp-1')", (dupe,))
    conn.commit()
    dupe_slug = conn.execute("SELECT slug FROM entries WHERE id = ?",
                             (dupe,)).fetchone()["slug"]
    # the predicate must actually see it, or the test proves nothing
    assert conn.execute(
        f"SELECT COUNT(*) FROM entries e WHERE NOT ({canonical_sql(conn, 'e')})"
    ).fetchone()[0] == 1, "the shared predicate does not see the duplicate"
    conn.close()

    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-not-for-production")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c, dupe_slug
