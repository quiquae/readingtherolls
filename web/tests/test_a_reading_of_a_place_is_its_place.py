"""A folded reading of a place is that place, on every page that reads it.

/place/west-minster, 10 December 2026: Westminster read with a space, which a
gazetteer put in Kent. Its page printed "County Kent" under a line saying it
was Westminster, the court's moves drew trips of 61 km to and from
Westminster, and Westminster's page promised to fold in, "at the next
rebuild", spellings already folded. Each test runs on a copy of the fixture
with the fold and on one without it, so each can fail.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest

from etl.placefold import SCHEMA


def _corpus(db_path, tmp_path, monkeypatch, fold: bool):
    p = tmp_path / ("folded.db" if fold else "unfolded.db")
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    c.execute("INSERT INTO locations (id, slug, canonical_name, county,"
              " latitude, longitude, geocoding_source, geocoding_confidence,"
              " entry_count) VALUES (3, 'west-minster', 'West Minster', 'Kent',"
              " 51.43, 0.752, 'os_gazetteer', 0.9, 1)")
    c.execute("INSERT INTO locations (id, slug, canonical_name, entry_count)"
              " VALUES (4, 'w-estminster', 'W Estminster', 2)")
    # 1275-06-10, between Westminster's 1275-05-03 and nothing within 60
    # days after: one move to West Minster where the fold is absent.
    c.execute("UPDATE entries SET location_id = 3 WHERE id = 2")
    if fold:
        c.executescript(SCHEMA)
        c.executemany("INSERT INTO location_identity VALUES (?, 1, 'same-word',"
                      " 'one name once spaces and punctuation are gone',"
                      " 'etl.placefold')", [(3,), (4,)])
    c.commit()
    c.close()
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-not-for-production")
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


@pytest.fixture(params=[True, False], ids=["folded", "control"])
def site(request, db_path, tmp_path, monkeypatch):
    with _corpus(db_path, tmp_path, monkeypatch, request.param) as c:
        yield request.param, c


def test_a_folded_reading_makes_no_journey(site):
    fold, c = site
    moves = c.get("/api/itinerary.json").json()["place_moves"]
    assert ("west-minster" in moves) is not fold
    out = [m.get("slug") for m in moves.get("westminster", {}).get("out", [])]
    assert ("west-minster" in out) is not fold


def test_a_folded_page_says_where_its_head_is(site):
    fold, c = site
    r = c.get("/place/west-minster")
    assert r.status_code == 200
    if fold:
        assert "is <a href=\"/place/westminster\">Westminster</a> as read" in r.text
        assert "Kent" not in r.text and "Middlesex" in r.text
    else:
        assert "Kent" in r.text


def test_a_folded_spelling_is_not_promised_to_a_rebuild(site, monkeypatch):
    fold, c = site
    import web.places
    monkeypatch.setattr(web.places, "settled_spellings",
                        lambda name: ["W Estminster"] if name == "Westminster" else [])
    text = c.get("/place/westminster").text
    assert ("to be folded in at the next rebuild" in text) is not fold


def test_the_years_journey_has_no_stop_at_a_folded_reading(site):
    """/api/journey.json drew West Minster as a stop in Kent with two legs of
    61 km after the moves were mended (the code review of #477)."""
    fold, c = site
    j = c.get("/api/journey.json?year=1275").json()
    assert ("west-minster" in str(j)) is not fold


def test_the_king_page_counts_a_folded_reading_in_its_heads_county(site):
    """Edward I's counties: West Minster's entry is Westminster's, Middlesex."""
    fold, c = site
    text = c.get("/king/edw1").text
    kent = re.search(r'href="/county/kent">Kent</a>\s*<span class="facet-n">(\d+)', text)
    assert int(kent.group(1)) == (1 if fold else 2)
