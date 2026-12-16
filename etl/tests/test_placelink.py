"""Every entry's written place, resolved to a place, without inventing any."""
import sqlite3

import pytest

from etl import placelink
from etl.placelink import link_places, plausible


@pytest.fixture(autouse=True)
def no_tracked_ledger(tmp_path, monkeypatch):
    """The pass reads the relink and place ledgers, which default to the
    tracked files under `data/aalt/`, so a test that leaves them there reads
    the repository's own judgements. Once the tracked relink ledger held its
    first entries linked from nowhere (`Pont Ste`, written 2026-10-10), the
    pin asked this fixture's entries for a `slug` they do not have and all 9
    tests that run the pass failed. These tests are about the pass."""
    monkeypatch.setattr(placelink, "RELINK_LEDGER",
                        str(tmp_path / "relinks.csv"))
    monkeypatch.setattr(placelink, "PLACE_LEDGER",
                        str(tmp_path / "places.csv"))
    # and the ledger of entries a relink left nowhere, whose rows ask
    # `entries.slug` too (2026-10-25)
    monkeypatch.setattr(placelink, "LEFT_LEDGER",
                        str(tmp_path / "left.csv"))
    # and the ledger of locations `--place` placed, whose rows the pass asks
    # before it folds a spelling (2026-10-25)
    monkeypatch.setattr(placelink, "PLACED_LEDGER",
                        str(tmp_path / "placed.csv"))


class FakeGazetteer:
    def __init__(self, names):
        self.by_key = {n: {"county": "Kent", "lat": 51.0, "lon": 1.0,
                           "confidence": "high"} for n in names}

    def lookup(self, canonical_name, raw=None):
        return self.by_key.get((canonical_name or "").lower())


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, raw_location_text TEXT,"
        " location_id INTEGER);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT, county TEXT, latitude REAL, longitude REAL,"
        " geocoding_source TEXT, geocoding_confidence REAL,"
        " entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE location_variants (id INTEGER PRIMARY KEY,"
        " location_id INTEGER, variant_name TEXT, frequency INTEGER,"
        " UNIQUE(location_id, variant_name));")
    return c


def _write(conn, places):
    conn.executemany("INSERT INTO entries (raw_location_text) VALUES (?)",
                     [(p,) for p in places])


def _names(conn):
    return {n: e for n, e in conn.execute(
        "SELECT canonical_name, entry_count FROM locations")}


def test_a_written_place_becomes_a_linked_place(conn):
    _write(conn, ["Westminster"] * 10)
    link_places(conn, FakeGazetteer(["westminster"]), apply=True, quiet=True)
    assert _names(conn) == {"Westminster": 10}
    assert conn.execute("SELECT COUNT(*) FROM entries WHERE location_id IS NULL"
                        ).fetchone()[0] == 0


def test_a_misreading_joins_what_it_misreads(conn):
    _write(conn, ["Westminster"] * 100 + ["Weatminster"] * 3)
    link_places(conn, FakeGazetteer(["westminster"]), apply=True, quiet=True)
    assert _names(conn) == {"Westminster": 103}


def test_a_well_attested_name_the_gazetteer_lacks_is_still_a_place(conn):
    """Kennington is not a misreading of Quenington: an authority that does
    not list a place is not evidence that the place is a mistake."""
    _write(conn, ["Kennington"] * 40 + ["Quenington"] * 40)
    link_places(conn, FakeGazetteer(["quenington"]), apply=True, quiet=True)
    assert _names(conn) == {"Kennington": 40, "Quenington": 40}


def test_scanner_debris_is_not_a_place(conn):
    _write(conn, ["F"] * 30 + ["SS"] * 20 + ["Westminster"] * 5)
    link_places(conn, FakeGazetteer(["westminster"]), apply=True, quiet=True)
    assert _names(conn) == {"Westminster": 5}
    assert plausible("F") is False and plausible("Rye") is True


def test_a_forename_that_bled_into_the_margin_is_dropped(conn):
    _write(conn, ["John Westminster"] * 6 + ["Westminster"] * 6)
    link_places(conn, FakeGazetteer(["westminster"]), apply=True, quiet=True)
    assert _names(conn) == {"Westminster": 12}


def test_a_name_written_once_is_not_admitted_alone(conn):
    _write(conn, ["Westminster"] * 20 + ["Zzzqqxxvv"])
    link_places(conn, FakeGazetteer(["westminster"]), apply=True, quiet=True)
    assert _names(conn) == {"Westminster": 20}


def test_the_spelling_kept_is_the_place_not_the_misreading(conn):
    _write(conn, ["Windsor"] * 100 + ["Windeor"] * 2)
    link_places(conn, FakeGazetteer(["windsor"]), apply=True, quiet=True)
    assert list(_names(conn)) == ["Windsor"]


def test_running_it_twice_changes_nothing(conn):
    _write(conn, ["Westminster"] * 12 + ["Weatminster"] * 2)
    g = FakeGazetteer(["westminster"])
    link_places(conn, g, apply=True, quiet=True)
    again = link_places(conn, g, apply=True, quiet=True)
    assert again["linked"] == 0
    assert _names(conn) == {"Westminster": 14}


def test_an_entry_with_no_written_place_is_left_alone(conn):
    conn.execute("INSERT INTO entries (raw_location_text) VALUES (NULL)")
    _write(conn, ["Westminster"] * 9)
    link_places(conn, FakeGazetteer(["westminster"]), apply=True, quiet=True)
    assert conn.execute("SELECT COUNT(*) FROM entries WHERE location_id IS NULL"
                        ).fetchone()[0] == 1
