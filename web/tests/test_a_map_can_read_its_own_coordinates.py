"""A map must not be able to throw away every place it was given.

THE FAULT THIS PINS. `/map` said "No geocoded places yet." over a corpus with a
coordinate for all 729 of its located places. `map_page.js` FILTERED on
`p.lat`/`p.lon` and READ `p.lon != null ? p.lon : p.longitude` two lines below
-- so somebody had already met the two spellings and fixed the half they were
looking at. `/api/places.json` sends the long pair, the filter tested the short
pair, and every place was dropped before MapLibre was constructed.

Nothing in the Python suite ran a line of that file, and nothing could see it:
the page returned 200, 174 KB, with a perfectly good 152 KB of JSON behind it.

WHAT IS ASSERTED, and why in this shape:

1. The real `maps_common.js` is EXECUTED, in macOS's JavaScriptCore, against
   the row shape the real API serves. A Python re-implementation of the rule
   would have passed happily while the shipped file stayed broken, which is the
   whole failure being guarded against.
2. No map file may null-test a coordinate under its own local spelling. That is
   the bug CLASS -- one reading in the filter, another in the reader -- and it
   is what makes the first assertion stay true.

Both fail on the code as it stood: (1) because there was no shared reader at
all, (2) because `map_page.js` carried `p.lat != null && p.lon != null`.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
JS = REPO / "web" / "static" / "js"
JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/A"
           "/Helpers/jsc")

# The two dialects the corpus actually speaks. `/api/places.json` serves the
# long pair (verified against the live corpus: 729 of 729 rows carry it); the
# data islands rendered into pages serve the short one.
API_ROW = {"slug": "westminster", "canonical_name": "Westminster",
           "county": "Middlesex", "latitude": 51.50098, "longitude": -0.126143,
           "entry_count": 182931}
ISLAND_ROW = {"slug": "york", "name": "York", "lat": 53.96, "lon": -1.08}
UNGEOCODED_ROW = {"slug": "nowhere", "canonical_name": "Nowhere"}


def _engine() -> str:
    for cand in (JSC, Path(shutil.which("node") or "/nonexistent")):
        if cand.exists():
            return str(cand)
    pytest.skip("no JavaScript engine on this machine")


def _run_coord(rows: list[dict]) -> list:
    """Feed rows through the SHIPPED PRV_COORD and return what it made."""
    src = "\n".join([
        # maps_common.js is written against a browser global; `this` at top
        # level in jsc is the global object, which is all it needs.
        "var window = this;",
        (JS / "maps_common.js").read_text(),
        f"var ROWS = {json.dumps(rows)};",
        "print(JSON.stringify(ROWS.map(function (r) "
        "{ return window.PRV_COORD(r); })));",
    ])
    tmp = Path(os.environ.get("TMPDIR", "/tmp")) / "mapcoord.js"
    tmp.write_text(src)
    out = subprocess.run([_engine(), str(tmp)], capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stderr or out.stdout
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_the_shipped_reader_understands_the_shape_the_api_serves():
    """The exact failure: a row as `/api/places.json` writes it must yield a
    coordinate. Under the old filter this row read as having none."""
    got = _run_coord([API_ROW])
    assert got == [[-0.126143, 51.50098]], (
        "PRV_COORD dropped a place carrying latitude/longitude -- this is the "
        "fault that emptied /map")


def test_both_dialects_read_the_same_and_absent_still_reads_as_absent():
    """Long pair, short pair, and neither. The third row is what keeps the
    reader honest: a permissive reader that never returns null would pass the
    two above and hand MapLibre `[undefined, undefined]` as a real point."""
    assert _run_coord([API_ROW, ISLAND_ROW, UNGEOCODED_ROW]) == [
        [-0.126143, 51.50098], [-1.08, 53.96], None]


# A null-test on a coordinate, written locally: `p.lat != null`, `!p.lon`,
# `p.latitude === undefined`. Matching the TEST rather than the read, because
# reading `p.longitude` to build a point is fine and universal; deciding
# whether a place HAS a coordinate is what has to be shared.
LOCAL_TEST = re.compile(
    r"\.(lat|lon|latitude|longitude)\s*(?:!==?|===?)\s*(?:null|undefined)")

# Every file that draws places from a list. Others (entry_map, uk_map) plot a
# single known point handed to them and never have to decide whether one is
# there; they are named so this list is a decision rather than an oversight.
PLACE_MAPS = ("map_page.js", "places_map.js")


@pytest.mark.parametrize("name", PLACE_MAPS)
def test_no_map_decides_for_itself_whether_a_place_has_a_coordinate(name):
    """The bug class, not the instance. `map_page.js` filtered on one spelling
    while reading two, so the fix is not "add the other spelling there" -- it
    is that no map file gets to answer this question alone."""
    src = (JS / name).read_text()
    stray = LOCAL_TEST.findall(src)
    assert not stray, (
        f"{name} null-tests a coordinate itself ({stray}); use PRV_COORD from "
        f"maps_common.js, or the filter and the reader will disagree again")
    assert "PRV_COORD" in src, f"{name} draws places but never asks PRV_COORD"


def test_the_shared_reader_is_loaded_wherever_a_place_map_runs():
    """PRV_COORD lives in maps_common.js, so a page that loads a place map and
    not maps_common.js would fail at runtime and pass every check above."""
    tpl = REPO / "web" / "templates"
    for name in PLACE_MAPS:
        users = [p for p in tpl.glob("*.html") if name in p.read_text()]
        assert users, f"nothing loads {name}"
        for page in users:
            assert "maps_common.js" in page.read_text(), (
                f"{page.name} loads {name} without maps_common.js, so "
                f"PRV_COORD is undefined and the map draws nothing")
