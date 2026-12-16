"""An entry page links what the corpus knows about it.

The owner, 10 December 2026: "make sure everything we have is actually
linked from entry pages". Measured that day on 600 rendered entry pages:
the Subjects section and the page's own closing tags sat inside
`{% if persons %}`, so 54,757 entries naming no person showed no subjects
and rendered the page foot inside the entry body; the printed index's
"filed under" headings linked a search robots.txt refuses (120,465 counted
entries); and 0 of 226 entry pages linked their act's glossary page, their
year or their king.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest


@pytest.fixture()
def site(db_path, tmp_path, monkeypatch):
    p = tmp_path / "subjects.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    c.executescript("""
        CREATE TABLE IF NOT EXISTS taxonomy (tag_id TEXT PRIMARY KEY,
          parent_id TEXT, facet TEXT NOT NULL, label TEXT NOT NULL,
          depth INTEGER NOT NULL DEFAULT 0, wikidata_qid TEXT, aat_id TEXT,
          definition TEXT, n_entries INTEGER, kind TEXT NOT NULL DEFAULT 'subject');
        CREATE TABLE IF NOT EXISTS entry_tag (item_id INTEGER NOT NULL DEFAULT 0,
          entry_id INTEGER NOT NULL, facet TEXT NOT NULL, tag_id TEXT NOT NULL,
          basis TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '',
          confidence TEXT);
        CREATE TABLE IF NOT EXISTS entry_subjects (id INTEGER PRIMARY KEY,
          entry_id INTEGER NOT NULL, subject TEXT NOT NULL, source TEXT,
          confidence TEXT);
    """)
    c.execute("INSERT INTO taxonomy (tag_id, facet, label) VALUES"
              " ('pilgrimage', 'subject', 'pilgrimage')")
    # entry 3 names no person; entry 1 names Joan Sackville
    for eid in (1, 3):
        c.execute("INSERT INTO entry_tag (entry_id, facet, tag_id, basis,"
                  " source, confidence) VALUES (?, 'subject', 'pilgrimage',"
                  " 'text', 'test', 'textual')", (eid,))
        c.execute("INSERT INTO entry_subjects (entry_id, subject, confidence)"
                  " VALUES (?, 'Pilgrimage', 'exact')", (eid,))
        c.execute("INSERT INTO entry_subjects (entry_id, subject, confidence)"
                  " VALUES (?, 'Wreck of sea', 'inferred')", (eid,))
    c.commit()
    slugs = dict(c.execute("SELECT id, slug FROM entries WHERE id IN (1, 3)"))
    c.close()
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-not-for-production")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as client:
        yield client, slugs


def body(html: str) -> str:
    m = re.search(r'<div class="entry__body">(.*)', html, re.S)
    return m.group(1) if m else ""


@pytest.mark.parametrize("eid", [1, 3], ids=["names a person", "names none"])
def test_an_entrys_subjects_show_whether_or_not_it_names_a_person(site, eid):
    client, slugs = site
    html = client.get(f"/entry/{slugs[eid]}").text
    assert "<h2>Subjects</h2>" in html
    assert 'href="/tag/pilgrimage"' in html


def test_the_page_foot_is_not_inside_the_entry_body(site):
    """Without a person the two closing tags were never written, so the
    citation and the report form rendered inside the entry's own text."""
    client, slugs = site
    html = client.get(f"/entry/{slugs[3]}").text
    assert html.count("<div") - html.count("</div") == 0


def test_a_filed_under_heading_links_its_subject_page(site):
    client, slugs = site
    html = client.get(f"/entry/{slugs[3]}").text
    filed = re.search(r'<div class="filed".*?</div>', html, re.S).group(0)
    assert 'href="/tag/pilgrimage"' in filed
    # a heading with no subject page of its own keeps the search
    assert 'href="/search?tag=Wreck%20of%20sea"' in filed


def test_the_deck_links_the_act_the_reign_and_the_margin_its_year(site):
    client, slugs = site
    html = client.get(f"/entry/{slugs[1]}").text
    deck = re.search(r'<p class="deck">.*?</p>', html, re.S).group(0)
    assert 'href="/glossary/grant"' in deck
    assert 'href="/king/edw1"' in deck
    assert 'href="/year/1275"' in html
