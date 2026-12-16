"""The place page's view-model (web.spine.place_context), on a small fixture.

The person page's structural twin: identity + span from place_summary, the
entries-over-time series for the timebar, and one filterable page of the entries
issued here. A filter narrows and never hides; undated entries stay reachable.
"""
import sqlite3

import pytest

from web import spine


def _db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE locations(id INTEGER PRIMARY KEY, slug TEXT, canonical_name TEXT,
      display_name TEXT, county TEXT, latitude REAL, longitude REAL,
      geocoding_source TEXT, geocoding_confidence REAL, is_religious_house INT);
    CREATE TABLE entries(id INTEGER PRIMARY KEY, slug TEXT, year INT,
      entry_date TEXT, entry_text TEXT, location_id INT, primary_type TEXT);
    CREATE TABLE place_summary(location_id INT, n_entries INT, date_min TEXT,
      date_max TEXT, n_people INT);
    """)
    c.execute("INSERT INTO locations VALUES"
              "(14,'westminster','Westminster','Westminster','Middlesex',"
              " 51.5,-0.12,'os_gazetteer',0.9,0)")
    # eight entries issued here: three dated 1300, two 1216, one 1217, one 1400,
    # and one undated -- so the histogram, the window and the undated tail can
    # each be asserted.
    yrs = [1216, 1216, 1217, 1300, 1300, 1300, 1400, None]
    for i, y in enumerate(yrs):
        c.execute("INSERT INTO entries(id,slug,year,entry_date,entry_text,location_id)"
                  " VALUES(?,?,?,?,?,14)",
                  (i + 1, f"e{i+1}", y, (f"{y}-01-01" if y else None),
                   f"business number {i+1} done at Westminster"))
    c.execute("INSERT INTO place_summary VALUES(14,8,'1216-10-05','1400-06-01',5)")
    c.commit()
    return c


def test_identity_from_place_summary():
    ctx = spine.place_context(_db(), "westminster")
    assert ctx is not None
    idd = ctx["id"]
    assert idd["name"] == "Westminster"
    assert idd["county"] == "Middlesex"
    assert (idd["y0"], idd["y1"]) == (1216, 1400)  # span off place_summary
    assert idd["n_entries"] == 8
    assert idd["lat"] == 51.5 and idd["lon"] == -0.12
    assert ctx["page_title"] == "Westminster, Middlesex"


def test_series_counts_by_year_and_drops_undated():
    ctx = spine.place_context(_db(), "westminster")
    series = {s["key"]: s["n"] for s in ctx["series"]}
    assert series[1300] == 3 and series[1216] == 2 and series[1400] == 1
    assert None not in series  # the histogram is dated years only


def test_unfiltered_list_keeps_every_entry_undated_last():
    ctx = spine.place_context(_db(), "westminster")
    ents = ctx["entries"]
    assert ents["total"] == 8  # all issued here, including the undated one
    assert ents["entries"][0]["year"] == 1216  # dated first, year-sorted
    assert ents["entries"][-1]["year"] is None  # undated at the tail


def test_year_window_narrows_the_whole_set():
    ctx = spine.place_context(_db(), "westminster", date_from="1300", date_to="1300")
    assert ctx["windowed"] is True
    assert ctx["entries"]["total"] == 3
    assert all(e["year"] == 1300 for e in ctx["entries"]["entries"])


def test_backwards_window_is_the_same_window():
    ctx = spine.place_context(_db(), "westminster", date_from="1300", date_to="1216")
    assert ctx["q"]["date_from"] == "1216" and ctx["q"]["date_to"] == "1300"
    assert ctx["entries"]["total"] == 6  # 1216..1300 inclusive


def test_unknown_slug_returns_none():
    assert spine.place_context(_db(), "nowhere") is None
