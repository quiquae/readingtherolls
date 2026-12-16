"""A person's entries and printed-index pages are views of the person.

SEO audit, 10 December 2026, item 11: /person/x/entries and /person/x/index
were linked from every person page and asked to be indexed, 587,410
addresses beside the people's own pages, outside the sitemap. They now say
noindex, follow; the person's page is the one to index.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest

ROBOTS = re.compile(r'<meta name="robots" content="([^"]*)"')


@pytest.fixture()
def indexed(db_path, tmp_path, monkeypatch):
    """The fixture corpus with one printed-index line for Joan Sackville."""
    from starlette.testclient import TestClient
    from etl.aalt.index_ingest import ensure_schema
    from etl.textnorm import fold_name
    p = tmp_path / "indexed.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    ensure_schema(con)
    vol = con.execute("SELECT volume_code FROM volumes LIMIT 1").fetchone()[0]
    con.execute("INSERT INTO printed_index (volume_ia_id, headword, forename,"
                " entry_type, page_refs, name_fold, confidence)"
                " VALUES (?, 'Sackville', 'Joan', 'person', '[12]', ?, 'high')",
                (vol, fold_name("Joan Sackville")))
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-person-views")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c


def _robots(client, path):
    r = client.get(path)
    assert r.status_code == 200, (path, r.status_code)
    return ROBOTS.search(r.text).group(1)


def test_the_person_is_indexed_and_the_views_are_not(indexed):
    assert _robots(indexed, "/person/joan-sackville") == "index, follow"
    assert _robots(indexed, "/person/joan-sackville/entries") == "noindex, follow"
    assert _robots(indexed, "/person/joan-sackville/index") == "noindex, follow"
