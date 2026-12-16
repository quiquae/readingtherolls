"""An office page lists every entry naming the office, and its search agrees.

An entry's words now link /office/<slug> (web/inline.py), but the office
page listed only the entries tied to a named holder: /office/prior-of-dunstaple
showed 4 of the 51 counted entries naming it. Now it counts them all, shows the
earliest, and links /search?office=<slug>, both counted by
searchlib.office_entries_sql so the two numbers are one.

The fixture: entry 1 names the prior in a title, entry 2 names nothing,
entry 3 is granted the office, entry 4 names it and entry 5 is a second scan
of entry 4.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest


@pytest.fixture()
def office_client(db_path, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from etl import identity, offices, titlelinks
    p = tmp_path / "office.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    offices.ensure_schema(con)
    titlelinks.ensure_schema(con)
    con.executescript(identity.SCHEMA)
    con.execute("INSERT INTO offices (id, slug, canonical_name, title, of_place)"
                " VALUES (1, 'prior-of-dunstaple', 'Prior of Dunstaple', 'Prior',"
                " 'Dunstaple')")
    con.executemany(
        "INSERT INTO entry_title_holders (entry_id, title, office_id,"
        " n_candidates, confidence) VALUES (?, 'prior of Dunstaple', 1, 0, 'exact')",
        [(1,), (4,), (5,)])
    con.execute("INSERT INTO office_grants (entry_id, title, of_place, grantee,"
                " office_id, formula, act_type, evidence, confidence)"
                " VALUES (3, 'prior', 'Dunstaple', 'John', 1, 'grant', 'grant',"
                " 'x', 'exact')")
    con.executemany("INSERT INTO entry_identity VALUES (?, 'g4', 'pinned', ?, 'f')",
                    [(4, 1), (5, 0)])
    slugs = dict(con.execute("SELECT id, slug FROM entries").fetchall())
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-office-list")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c, slugs


def test_the_office_page_counts_and_shows_every_entry_naming_it(office_client):
    client, slugs = office_client
    page = client.get("/office/prior-of-dunstaple").text
    assert "3 entries name" in page
    section = page[page.index('id="named"'):]
    for eid in (1, 3, 4):
        assert f'href="/entry/{slugs[eid]}"' in section, eid
    for eid in (2, 5):
        assert f'href="/entry/{slugs[eid]}"' not in section, eid


def test_the_search_it_links_counts_the_same(office_client):
    client, _ = office_client
    page = client.get("/search?office=prior-of-dunstaple").text
    assert re.search(r'<span class="count-num">3</span>', page), "the search does not say 3"
    assert "naming the prior of Dunstaple" in page
