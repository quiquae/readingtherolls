"""Religious houses on the place page: web/houses.py and its wiring into
dim_place.html.

Two layers, tested separately. houses_at_place() is pure (no HTTP, no DB): it
groups data/aalt/religious_houses.csv's spelling-variant rows into one line
per real house and attaches the strongest citable data/aalt/vch_house_links.csv
match, and that grouping is exactly what a spelling-noisy corpus needs
checked on its own. The HTTP tests then check the one thing a unit test
cannot: that the route actually wires the function's output into the page a
reader gets.
"""
from __future__ import annotations

import csv

import pytest

from web import curate, houses as houseslib

HOUSE_HEAD = ["key", "name", "index_name", "kind", "order", "county", "place",
              "place_slug", "place_confidence", "mentions", "entries",
              "first_year", "last_year", "titles", "index_volumes",
              "confidence", "evidence", "example_entries", "status",
              "decided_by", "note"]
# Three spellings of one Westminster abbey (same dedication, same kind: they
# must merge into one house), and a second, real, different house at the same
# place (a different dedication AND a different kind: it must not).
HOUSES = [
    ["stpeterwestm", "St. Peter, Westm'", "", "abbey", "", "", "Westminster",
     "westminster", "inferred", "12", "10", "1250", "1300", "abbot:12", "0",
     "inferred", "12 mentions in 10 entries", "", "proposed",
     "claude-opus-5", ""],
    ["stpeterwestminstre", "St. Peter, Westminstre", "", "abbey", "", "",
     "Westminster", "westminster", "inferred", "8", "7", "1200", "1240",
     "abbot:8", "0", "inferred", "8 mentions in 7 entries", "", "proposed",
     "claude-opus-5", ""],
    ["stpeterwestminster", "St. Peter, Westminster", "St. Peter, Westminster",
     "abbey", "Benedictine", "Middlesex", "Westminster", "westminster",
     "exact", "40", "35", "1210", "1350", "abbot:40", "1", "exact",
     "the printed index names it in 1 volume(s); 40 mentions in 35 entries",
     "", "proposed", "claude-opus-5", ""],
    ["stjameshospwestm", "St. James, Westminster", "", "hospital", "", "",
     "Westminster", "westminster", "uncertain", "5", "5", "", "", "hosp:5",
     "0", "uncertain", "5 mentions in 5 entries", "", "proposed",
     "claude-opus-5", ""],
    ["stgregcant", "St. Gregory, Canterbury", "", "priory", "", "",
     "Canterbury", "canterbury", "uncertain", "6", "6", "", "", "prior:6",
     "0", "uncertain", "6 mentions in 6 entries", "", "proposed",
     "claude-opus-5", ""],
]
LINK_HEAD = ["key", "house_key", "house_name", "house_county", "house_kind",
            "house_mentions", "vch_key", "vch_name", "vch_county",
            "vch_kind", "vch_order", "vch_founded", "vch_dissolved",
            "confidence", "matched_on", "evidence", "rivals",
            "proposed_order", "vch_volume", "vch_page", "vch_page_url",
            "status", "decided_by", "note"]
LINKS = [
    ["stpeterwestminster|mdx-1", "stpeterwestminster", "St. Peter, Westminster",
     "Middlesex", "abbey", "40", "mdx-1", "Westminster", "Middlesex", "abbey",
     "Benedictine", "", "", "confirmed", "stpeterwestminster",
     "agrees on name, county, kind", "1", "Benedictine",
     "Middlesex volume 1", "leaf 12",
     "https://archive.org/details/vchmdx1/page/n12", "proposed",
     "claude-opus-5", ""],
    # A 'possible' match, the weakest tier: etl.aalt.vch_link's own docstring
    # says this is often two different houses, so it must never reach a
    # reader as a source, and must never hand the hospital an order.
    ["stjameshospwestm|mdx-2", "stjameshospwestm", "St. James, Westminster",
     "Middlesex", "hospital", "5", "mdx-2", "St. James (uncertain)",
     "Middlesex", "hospital", "Augustinian", "", "", "possible",
     "stjameshospwestm", "agrees on kind", "1", "Augustinian",
     "Middlesex volume 1", "leaf 40",
     "https://archive.org/details/vchmdx1/page/n40", "proposed",
     "claude-opus-5", ""],
]


@pytest.fixture()
def aalt(tmp_path, monkeypatch):
    """A decisions directory of our own, so a test never depends on (or
    writes into) the real data/aalt on disk."""
    d = tmp_path / "aalt"
    d.mkdir()
    with open(d / "religious_houses.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HOUSE_HEAD)
        w.writerows(HOUSES)
    with open(d / "vch_house_links.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(LINK_HEAD)
        w.writerows(LINKS)
    monkeypatch.setenv("ROLLS_AALT_DIR", str(d))
    curate._read_cached.cache_clear()
    yield d
    curate._read_cached.cache_clear()


# --------------------------------------------------------- houses_at_place ---

def test_spelling_variants_of_one_house_merge(aalt):
    got = houseslib.houses_at_place("westminster")
    abbey = next(h for h in got if h["kind"] == "abbey")
    assert abbey["name"] == "St. Peter, Westminster"      # the exact-tier spelling
    assert abbey["n_spellings"] == 3
    assert abbey["mentions"] == 12 + 8 + 40
    assert sorted(abbey["alt_spellings"]) == ["St. Peter, Westm'",
                                              "St. Peter, Westminstre"]


def test_a_different_house_at_the_same_place_does_not_merge(aalt):
    got = houseslib.houses_at_place("westminster")
    assert len(got) == 2
    kinds = {h["kind"] for h in got}
    assert kinds == {"abbey", "hospital"}
    hospital = next(h for h in got if h["kind"] == "hospital")
    assert hospital["name"] == "St. James, Westminster"
    assert hospital["n_spellings"] == 1


def test_ranked_by_how_often_the_rolls_name_it(aalt):
    got = houseslib.houses_at_place("westminster")
    assert [h["kind"] for h in got] == ["abbey", "hospital"]   # 60 before 5


def test_order_the_rolls_themselves_state_is_not_relabelled(aalt):
    got = houseslib.houses_at_place("westminster")
    abbey = next(h for h in got if h["kind"] == "abbey")
    assert abbey["order"] == "Benedictine"
    assert abbey["order_source"] == "rolls"


def test_confirmed_link_is_cited(aalt):
    got = houseslib.houses_at_place("westminster")
    abbey = next(h for h in got if h["kind"] == "abbey")
    assert abbey["source"]["volume"] == "Middlesex volume 1"
    assert abbey["source"]["url"] == \
        "https://archive.org/details/vchmdx1/page/n12"


def test_possible_link_is_never_a_source_or_an_order(aalt):
    got = houseslib.houses_at_place("westminster")
    hospital = next(h for h in got if h["kind"] == "hospital")
    assert hospital["source"] is None
    assert hospital["order"] == ""
    assert hospital["order_source"] == ""


def test_other_places_do_not_leak_in(aalt):
    got = houseslib.houses_at_place("canterbury")
    assert len(got) == 1
    assert got[0]["name"] == "St. Gregory, Canterbury"
    assert not any(h["name"].endswith("Westminster") for h in got)


def test_unknown_or_empty_place_is_empty(aalt):
    assert houseslib.houses_at_place("nowhere-at-all") == []
    assert houseslib.houses_at_place("") == []


def test_missing_files_are_empty_not_a_crash(tmp_path, monkeypatch):
    monkeypatch.setenv("ROLLS_AALT_DIR", str(tmp_path / "does-not-exist"))
    curate._read_cached.cache_clear()
    assert houseslib.houses_at_place("westminster") == []
    curate._read_cached.cache_clear()


# ------------------------------------------------------------- the page ---

def test_place_page_shows_the_merged_house(client, aalt):
    r = client.get("/place/westminster")
    assert r.status_code == 200
    assert "Religious houses" in r.text
    assert "St. Peter, Westminster" in r.text
    assert "Benedictine" in r.text
    # the two other spellings are named, not silently dropped
    assert "Westm" in r.text and "Westminstre" in r.text
    assert "St. James, Westminster" in r.text


def test_place_page_confidence_is_the_three_word_vocabulary(client, aalt):
    r = client.get("/place/westminster")
    assert "house: exact" in r.text                # the abbey's best spelling
    assert "house: uncertain" in r.text             # the hospital
    assert "house: inferred" not in r.text          # neither group's best row


def test_place_page_links_the_county_history_with_a_source(client, aalt):
    r = client.get("/place/westminster")
    assert 'href="https://archive.org/details/vchmdx1/page/n12"' in r.text
    assert 'rel="nofollow noopener"' in r.text
    assert "Middlesex volume 1" in r.text


def test_place_page_never_cites_a_possible_match(client, aalt):
    r = client.get("/place/westminster")
    assert "vchmdx1/page/n40" not in r.text
    assert "St. James (uncertain)" not in r.text


def test_place_page_houses_do_not_cross_places(client, aalt):
    westminster = client.get("/place/westminster").text
    canterbury = client.get("/place/canterbury").text
    assert "St. Gregory, Canterbury" not in westminster
    assert "St. Peter, Westminster" not in canterbury
    assert "St. Gregory, Canterbury" in canterbury


def test_place_page_with_no_houses_has_no_section(client, tmp_path, monkeypatch):
    d = tmp_path / "aalt-empty"
    d.mkdir()
    monkeypatch.setenv("ROLLS_AALT_DIR", str(d))
    curate._read_cached.cache_clear()
    r = client.get("/place/canterbury")
    assert r.status_code == 200
    assert "Religious houses" not in r.text
    curate._read_cached.cache_clear()
