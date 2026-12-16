"""Place helpers: settled spellings and variants, the historic-county boundaries
from the bundled GeoJSON, and the mapped-places query behind the map and the
places API. Moved out of web/app.py unchanged.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

from etl.canonical import place_canonical_sql, place_entries_sql
from etl.geofill import COUNTY_NORMALIZE
from etl.textnorm import fold_name

from . import analytics


@lru_cache(maxsize=8)
def _settled_spellings_at(mtime: float, path: str) -> dict:
    """place name (folded) -> [spellings settled onto it].

    Read off the same decisions file `etl.geofill` merges from, so the page
    and the merge cannot come to disagree about which spellings are settled.
    Only acted and confirmed rows, which is what `load_place_decisions`
    already returns."""
    from etl.geofill import load_place_decisions
    out: dict = {}
    for place, spellings in load_place_decisions(path)[0].items():
        out.setdefault(fold_name(place), []).extend(spellings)
    return out


def settled_spellings(name: str) -> list:
    """The spellings this place has been settled to be written with.

    A rebuild folds them into the place itself; until one runs they are still
    their own rows, so the page names them as spellings and links them. That
    is the conclusion the decision reached, stated once, in place of the panel
    that used to ask a reader to reach it."""
    from etl.placeaudit import DECISIONS_CSV
    try:
        mt = os.path.getmtime(DECISIONS_CSV)
    except OSError:
        return []
    return _settled_spellings_at(mt, DECISIONS_CSV).get(fold_name(name), [])


def _settled_here(conn, name: str) -> list:
    """Settled spellings that the SERVED corpus still holds as their own rows.

    A decision file is written against one build and the site may be serving
    another, so a spelling is named only where the corpus really has it: an
    unchecked link is a 404 dressed as a finding. Once a rebuild folds them the
    rows are gone, this returns nothing, and the spellings appear in the
    ordinary variant list, which is where they belong."""
    out = []
    # A row `etl.placefold` has folded is counted already, and its page and
    # the head's "Readings folded in here" say so; naming it here too would
    # promise a fold that has happened.
    unfolded = place_canonical_sql(conn, "l")
    for spelling in settled_spellings(name):
        row = conn.execute(
            "SELECT l.slug, l.canonical_name, l.entry_count FROM locations l"
            " WHERE l.canonical_name = ? AND l.entry_count > 0 AND " + unfolded,
            (spelling,)).fetchone()
        if row:
            out.append({"slug": row["slug"], "name": row["canonical_name"],
                        "n": row["entry_count"] or 0})
    out.sort(key=lambda d: -d["n"])
    return out


def _variants(conn, table, key, value):
    """Recorded spellings for one person or place, newest schema or oldest.

    `source` says who wrote a spelling down, which is what lets the page mark
    the editors' own; a corpus built before that column simply has no marks.
    Asking and falling back beats refusing to render the page, which is what a
    missing column did."""
    sql = (" FROM %s WHERE %s = ? ORDER BY frequency DESC" % (table, key))
    try:
        return conn.execute("SELECT variant_name, frequency, source" + sql,
                            (value,)).fetchall()
    except sqlite3.OperationalError:
        return conn.execute("SELECT variant_name, frequency, NULL AS source"
                            + sql, (value,)).fetchall()


# Map our gazetteer county labels (a mix of historic + modern) onto the
# historic-county polygons in web/static/geo/historic_counties.geojson
# (Historic County Borders Project). Foreign places and modern Welsh
# unitaries have no historic English/Scots county and fall back to the hull.
# One county-alias map for the whole project (etl.geofill owns it): the same
# normalization the gazetteer uses also picks the boundary polygon here.
_COUNTY_ALIAS = COUNTY_NORMALIZE


_HC_GEOJSON = (Path(__file__).resolve().parent / "static" / "geo"
               / "historic_counties.geojson")


@lru_cache(maxsize=1)
def _hc_text() -> str:
    """The boundary file as text, read once per worker and kept.

    Kept ON PURPOSE, and the first attempt at this got it wrong. Reading
    the file per lookup instead measured WORSE than parsing the whole thing
    had been (45.5 MB against 35.6 MB after twenty county views): a fresh
    3.2 MB string on every request is twenty large allocations the
    allocator never gives back, so the saving was spent on fragmentation.
    One 3.2 MB string, reused, costs 3.2 MB and stays flat.
    """
    try:
        return _HC_GEOJSON.read_text()
    except OSError:
        return ""


@lru_cache(maxsize=1)
def _county_names() -> frozenset:
    """Every county name in the boundary file, without parsing a polygon.

    `properties` holds nothing but `name`, so these 56 matches are the
    file's whole vocabulary. About 2 KB.
    """
    return frozenset(re.findall(r'"name"\s*:\s*"([^"]*)"', _hc_text()))


@lru_cache(maxsize=4)
def _county_geometry(name: str):
    """The GeoJSON geometry for one named county, or None.

    Decoded with the stdlib's `raw_decode`, which reads a single JSON value
    from an offset and stops: no hand-rolled parser, and no sibling county
    ever built. `properties` precedes `geometry` in every feature, so the
    first `"geometry"` after the name belongs to that name.

    Four are kept. Measured over all 56 counties in one process, this whole
    arrangement settles at 6.8 MB where holding the parsed document was
    35.6 MB, and the 56 geometries it hands back are byte-identical to the
    ones the parsed document did.
    """
    txt = _hc_text()
    m = re.search(r'"name"\s*:\s*"%s"' % re.escape(name), txt)
    if not m:
        return None
    b = txt.find("{", txt.find('"geometry"', m.end()) + 10)
    if b < 0:
        return None
    try:
        geom, _end = json.JSONDecoder().raw_decode(txt, b)
    except ValueError:
        return None
    return geom if isinstance(geom, dict) else None


def _county_boundary(label: str):
    """Historic-county GeoJSON feature for our county label, or None.

    The same `{"properties": {"name": ...}, "geometry": ...}` shape the
    callers already read; only the polygon is now fetched on its own
    instead of arriving with 55 others attached.
    """
    names = _county_names()
    name = label if label in names else _COUNTY_ALIAS.get(label)
    if not name and label and (label + "shire") in names:
        name = label + "shire"
    if name not in names:
        return None
    geom = _county_geometry(name)
    return {"properties": {"name": name}, "geometry": geom} if geom else None


def mapped_places(conn):
    """The geocoded places and how many entries each really has.

    One query behind the map and the JSON that backs it, so a pin and the
    API row it came from can never carry different numbers.

    The count is COUNT(e.id), not locations.entry_count: that column is a
    build-time snapshot, and /places and /counties already stopped reading
    it for that reason. It happens to agree on the corpus served today, and
    that is exactly the sort of agreement that stops holding quietly.

    geocoding_certainty is one of the project's three words for how a place
    was matched, written by etl.geofill's restate_certainty; a corpus built
    before that pass has no column and the map falls back to the numeric
    confidence, which the same pass derives FROM the word so the two cannot
    disagree.
    """
    cols = {r[1] for r in conn.execute("PRAGMA table_info(locations)")}
    relig = ("COALESCE(l.is_religious_house,0)"
             if "is_religious_house" in cols else "0")
    certainty = ("l.geocoding_certainty"
                 if "geocoding_certainty" in cols else "NULL")
    rows = conn.execute(
        "SELECT l.slug, l.canonical_name, l.county, l.latitude, l.longitude,"
        " COUNT(e.id) AS entry_count, l.geocoding_confidence,"
        " l.geocoding_source,"
        f" {certainty} AS geocoding_certainty,"
        f" {relig} AS is_religious_house FROM locations l"
        " LEFT JOIN entries e ON " + place_entries_sql(conn) +
        " WHERE l.latitude IS NOT NULL AND l.longitude IS NOT NULL"
        " AND l.geocoding_source IS NOT 'os_gazetteer_disputed'"
        # ONE PLACE, ONE PIN. A folded reading draws no pin of its own: at
        # its head's dot it drew a second pin on one point (Westminster five),
        # and placed elsewhere by a gazetteer (West Minster in Kent) a false
        # one. Its entries count on the head's pin.
        f" AND {place_canonical_sql(conn)}"
        " GROUP BY l.id ORDER BY entry_count DESC").fetchall()
    # Every pin leaves here carrying one of the project's three words. On a
    # corpus that has the column it is the column; on one built before that
    # pass it is derived by the same rule, so the map never has to show a
    # reader a number they cannot check.
    out = []
    for r in rows:
        d = dict(r)
        d["geocoding_certainty"] = analytics.pin_certainty(
            d.get("geocoding_certainty"), d.get("geocoding_confidence"),
            d.get("canonical_name"), d.get("county"),
            d.pop("geocoding_source", None))
        out.append(d)
    return out
