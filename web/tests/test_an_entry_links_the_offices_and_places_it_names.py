"""An entry's reading links the offices and places it names, and no others.

The owner, 10 December 2026: "Concurrent mandate to the prior of Dunstaple"
should link to the prior of Dunstaple's page. web/inline.py places each
office and place the corpus records for the entry in its words, and refuses
a place where the words are a month, a county, a surname, a title, part of a
longer name or the place of issue, or where the record has no county and no
point, or where the text names another county than the record's. One
crafted entry carries each case.
"""
from __future__ import annotations

import html
import re
import shutil
import sqlite3

import pytest

from web.reading import mark_reading

TEXT = ("Concurrent mandate to the prior of Dunstaple and two others named. "
        "Order to the sheriff of Lincoln touching lands in Thorpe, co. Lincoln, "
        "held by Gilbert de Clare, late earl of Arundel, and Simon Canterbury, "
        "at Westminster on 2 March, a house by London Bridge, the said lands at "
        "Lincoln, and others in Essex, the port of Boston, co. Lincoln, and the "
        "manor of Milton, co. Northampton. Promise by the king.")
SLUG = "close-edw3-vol10-1"
READING = re.compile(r'<div class="e2text">(.*?)</div>', re.S)
ANCHOR = re.compile(r'<a href="([^"]+)">([^<]*)</a>')


@pytest.fixture()
def named_client(db_path, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from etl import offices, titlelinks
    p = tmp_path / "named.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    offices.ensure_schema(con)
    titlelinks.ensure_schema(con)
    eid, loc = con.execute("SELECT id, location_id FROM entries WHERE slug=?",
                           (SLUG,)).fetchone()
    assert loc == 1, "the fixture's place of issue moved; this test needs Westminster"
    con.execute("UPDATE entries SET entry_text=? WHERE id=?", (TEXT, eid))
    con.executemany(
        "INSERT INTO locations (id, slug, canonical_name, county, latitude, longitude)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [(10, "dunstaple", "Dunstaple", "Bedfordshire", None, None),
         (11, "lincoln", "Lincoln", "Lincolnshire", 53.23, -0.54),
         (12, "clare", "Clare", "Suffolk", None, None),
         (13, "arundel", "Arundel", "Sussex", None, None),
         (14, "march", "March", "Cambridgeshire", None, None),
         (15, "london", "London", "Middlesex", None, None),
         (16, "essex", "Essex", "Essex", None, None),
         (18, "promise", "Promise", None, None, None),
         (19, "boston", "Boston", "Lincolnshire", None, None),
         (20, "milton", "Milton", "Buckinghamshire", None, None)])
    con.executemany("INSERT INTO entry_places (entry_id, location_id) VALUES (?, ?)",
                    [(eid, lid) for lid in (1, 2, 10, 11, 12, 13, 14, 15, 16, 18, 19, 20)])
    con.executemany(
        "INSERT INTO offices (id, slug, canonical_name, title, of_place)"
        " VALUES (?, ?, ?, ?, ?)",
        [(1, "prior-of-dunstaple", "Prior of Dunstaple", "Prior", "Dunstaple"),
         (2, "sheriff-of-york", "Sheriff of York", "Sheriff", "York"),
         (3, "earl-of-warwick", "Earl of Warwick", "Earl", "Warwick")])
    con.execute("INSERT INTO entry_title_holders (entry_id, title, office_id,"
                " n_candidates, reason, confidence)"
                " VALUES (?, 'prior of Dunstaple', 1, 0, 'no holder', 'exact')", (eid,))
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-entry-links")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c


def _reading(client) -> str:
    r = client.get(f"/entry/{SLUG}")
    assert r.status_code == 200
    m = READING.search(r.text)
    assert m, "the reading block is missing"
    return m.group(1)


def test_the_office_and_the_one_true_place_are_linked(named_client):
    reading = _reading(named_client)
    assert ANCHOR.findall(reading) == [
        ("/office/prior-of-dunstaple", "prior of Dunstaple"),
        ("/place/lincoln", "Lincoln"),
        ("/place/boston", "Boston")], ANCHOR.findall(reading)
    assert 'lands at <a href="/place/lincoln">Lincoln</a>, and others' in reading


def test_the_reading_keeps_every_character(named_client):
    plain = html.unescape(re.sub(r"<[^>]+>", "", _reading(named_client)))
    assert plain == TEXT


def test_no_link_means_the_reading_is_unchanged():
    assert mark_reading(TEXT, [], [], links=[]) == mark_reading(TEXT, [], [])


def test_a_link_must_hold_its_words_and_yield_to_the_printed_page():
    at = TEXT.index("Lincoln")
    stale = dict(start=at, end=at + 7, surface="Lincolm", href="/place/x")
    pf = [dict(span_start=at - 9, span_end=at + 7, span_text=TEXT[at - 9:at + 7])]
    live = dict(start=at, end=at + 7, surface="Lincoln", href="/place/x")
    assert "/place/x" not in mark_reading(TEXT, [], [], links=[stale])
    assert "/place/x" not in mark_reading(TEXT, pf, [], links=[live])
    assert "/place/x" in mark_reading(TEXT, [], [], links=[live])
