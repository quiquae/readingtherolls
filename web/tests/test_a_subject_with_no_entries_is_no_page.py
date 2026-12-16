"""A subject nothing in the served corpus is filed under is not a page.

391 of 6,121 taxonomy nodes held no entry in the served corpus on 14
December 2026: /tag/language printed "0 entries" over "No entries under
this subject in the served corpus." They now answer 404, and a subject
whose entries a year filter leaves out still answers 200.
"""
from __future__ import annotations

import sqlite3

import pytest

from web.tests.conftest import TEST_SECRET


@pytest.fixture()
def client(subjects_db, monkeypatch):
    from starlette.testclient import TestClient
    con = sqlite3.connect(subjects_db)
    con.execute("INSERT INTO taxonomy (tag_id, parent_id, facet, label, depth, kind)"
                " VALUES ('language', NULL, 'language', 'Language', 0, 'facet')")
    con.execute("INSERT INTO taxonomy_closure VALUES ('language', 'language', 0)")
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(subjects_db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c


def test_an_empty_subject_is_not_found(client):
    assert client.get("/tag/language").status_code == 404


def test_a_subject_with_entries_still_answers(client):
    assert client.get("/tag/tenure").status_code == 200


def test_a_year_filter_that_empties_a_subject_still_answers(client):
    r = client.get("/tag/tenure?year_from=1100&year_to=1101")
    assert r.status_code == 200


def test_a_second_readings_own_subject_is_not_linked(subjects_db, monkeypatch):
    """Entry 5 is the second scan of entry 4. A subject filed against it
    alone has no counted entry and no page, so its page links none: 2,383
    chips and 3,407 "filed under" links on second readings led to a 404."""
    from starlette.testclient import TestClient
    con = sqlite3.connect(subjects_db)
    con.execute("INSERT INTO taxonomy (tag_id, parent_id, facet, label, depth, kind)"
                " VALUES ('only-twin', NULL, 'subject', 'Only twin', 0, 'leaf')")
    con.execute("INSERT INTO taxonomy_closure VALUES ('only-twin', 'only-twin', 0)")
    con.execute("INSERT INTO entry_tag (item_id, entry_id, facet, tag_id)"
                " VALUES (55, 5, 'subject', 'only-twin')")
    # every served row carries a confidence; the page drops NULL with superseded
    con.execute("UPDATE entry_tag SET confidence = 'stated' WHERE entry_id = 5")
    con.execute("CREATE TABLE IF NOT EXISTS entry_subjects (entry_id INTEGER,"
                " subject TEXT, confidence TEXT)")
    con.execute("INSERT INTO entry_subjects (entry_id, subject, confidence)"
                " VALUES (5, 'Only twin', 'inferred')")
    slug = con.execute("SELECT slug FROM entries WHERE id = 5").fetchone()[0]
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(subjects_db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        page = c.get(f"/entry/{slug}")
        assert page.status_code == 200
        assert "/tag/only-twin" not in page.text
        assert "/tag/beta" in page.text          # a counted subject still links
        assert c.get("/tag/only-twin").status_code == 404
