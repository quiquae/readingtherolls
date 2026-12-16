"""A reading the edition does not count does not ask to be indexed.

SEO audit, 10 December 2026: every one of the 92,327 second readings named
itself the original (self-canonical, `index, follow`), the same writ offered
to a search engine twice; the damaged readings and the publisher's matter
asked to be indexed too. Here entry 5 is a second scan of entry 4, and
damaged too; entry 3 is a damaged reading with no other.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest

CANONICAL = re.compile(r'<link rel="canonical" href="([^"]+)"')
ROBOTS = re.compile(r'<meta name="robots" content="([^"]*)"')


@pytest.fixture()
def readings(db_path, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from etl import identity, textclass
    p = tmp_path / "readings.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    con.executescript(identity.SCHEMA + textclass.SCHEMA)
    con.executemany("INSERT INTO entry_identity VALUES (?, 'g4', 'pinned', ?, 'f')",
                    [(4, 1), (5, 0)])
    con.executemany("INSERT INTO entry_text_class (entry_id, text_class, markers)"
                    " VALUES (?, 'damaged', 'test')", [(3,), (5,)])
    slugs = dict(con.execute("SELECT id, slug FROM entries").fetchall())
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-readings")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c, slugs


def _head(client, slug):
    page = client.get(f"/entry/{slug}").text
    return CANONICAL.search(page).group(1), ROBOTS.search(page).group(1)


def test_a_second_reading_names_the_counted_one(readings):
    client, slugs = readings
    canonical, robots = _head(client, slugs[5])
    assert canonical.endswith(f"/entry/{slugs[4]}"), canonical
    assert robots == "index, follow"


def test_the_counted_reading_names_itself(readings):
    client, slugs = readings
    canonical, robots = _head(client, slugs[4])
    assert canonical.endswith(f"/entry/{slugs[4]}") and robots == "index, follow"


def test_a_damaged_reading_is_not_offered(readings):
    client, slugs = readings
    canonical, robots = _head(client, slugs[3])
    assert canonical.endswith(f"/entry/{slugs[3]}")
    assert robots == "noindex, follow"
