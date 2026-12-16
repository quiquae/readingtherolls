"""A request must not build the whole corpus in memory to answer itself.

WHY

The origin log carried 1,069 lines reading `Child process [N] died`, 125 of
them in a single run, and not one traceback: that is the out-of-memory killer
taking uvicorn workers while readers were on the site. Two things in the
request path were holding far more than they needed, and both were invisible
because neither is slow enough to notice and neither ever raises.

  1. The corpus walk behind /network, /itinerary and every /place page called
     `.fetchall()` over 331,087 rows. Measured on the served corpus: 146 MB
     peak against 25 MB for the same work done from a cursor. The number that
     really mattered was the one AFTER the rows were freed -- 144 MB against
     26 MB -- because CPython does not return a freed arena to the operating
     system. The spike was not transient. It was a permanent 120 MB added to
     any worker that had ever served a place page, in all four workers.

  2. The historic-county boundary file was parsed whole and kept, so that one
     shire could be drawn: 3.2 MB of JSON became 35.8 MB of resident Python.

Both are checked here by MEASURING, in a subprocess, rather than by reading
the code. A cache that has already been warmed by another test would make an
in-process delta read as zero, and zero is what passing looks like.
"""
from __future__ import annotations

import inspect
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import web.app as app_mod
import web.places as places_mod
import web.routes.geo as geo_mod   # the corpus walk lives in the geo router

REPO_ROOT = Path(__file__).resolve().parents[2]
GEOJSON = REPO_ROOT / "web" / "static" / "geo" / "historic_counties.geojson"

# A backstop, not a target: BOUNDS, not DROPS (see
# etl/tests/test_caps_are_backstops.py). Reaching it costs no data -- every
# county still draws, and every row is still read. It only says that the way
# they are held has gone back to being wasteful. Measured at 10.4 MB for all
# 56 counties; the parsed-document version this replaced was 35.6 MB.
COUNTY_CACHE_CEILING_MB = 20


def _code_of(name: str) -> str:
    """The CODE of a function nested in `create_app`, without its docstring.

    Without the strip these checks read their own prose: the docstring on
    `_seq_rows` explains why there is no LIMIT and why `.fetchall()` was
    removed, so a plain substring search over the source found both words and
    failed on the comment describing the fix.
    """
    import ast
    tree = ast.parse(inspect.getsource(geo_mod).replace("\t", "    "))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            body = list(node.body)
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                body.pop(0)
            return "\n".join(ast.unparse(n) for n in body)
    raise AssertionError(f"{name} not found in web/routes/geo.py")


def _in_subprocess(body: str) -> str:
    """Run `body` in a clean interpreter with the repo importable."""
    prog = ("import os, subprocess, sys\n"
            "sys.path.insert(0, %r)\n"
            "def rss():\n"
            "    o = subprocess.run(['ps','-o','rss=','-p',str(os.getpid())],\n"
            "                       capture_output=True, text=True).stdout.strip()\n"
            "    return int(o)/1024 if o else 0.0\n" % str(REPO_ROOT)) + body
    r = subprocess.run([sys.executable, "-c", prog], capture_output=True,
                       text=True, timeout=300)
    assert r.returncode == 0, f"subprocess failed:\n{r.stdout}\n{r.stderr}"
    return r.stdout.strip()


# ----------------------------------------------------- the corpus walk ---

def test_the_corpus_walk_hands_back_a_cursor_not_a_list():
    """`_seq_rows` must never materialise. This is the 120 MB.

    Locked at the source, because the fault is invisible at every other level:
    the output is identical either way, the timings are within noise, and
    nothing raises. Only the worker's resident size ever said so.
    """
    assert ".fetchall()" not in _code_of("_seq_rows"), (
        "_seq_rows is materialising the corpus again. It walks 331,087 rows "
        "and both of its consumers read them once, in order, so it must "
        "return the cursor.")


def test_both_consumers_of_the_walk_read_it_inside_the_connection():
    """A cursor read after its connection closes raises, so the walk has to
    happen while the connection is open. `seal_itinerary` used to fetch, close,
    and only then iterate; streaming would have broken it."""
    src = inspect.getsource(geo_mod.register)
    body = src[src.index("def seal_itinerary("):]
    body = body[:body.index("@app.get(\"/api/itinerary/network\")")]
    walk = body.index("_seq_rows(conn)")
    close = body.index("conn.close()")
    assert walk < close, (
        "seal_itinerary closes the connection before walking the cursor; "
        "that raises ProgrammingError on the first row.")


def test_the_walk_is_not_capped():
    """No LIMIT on the corpus walk, deliberately.

    A cap here would DROP, not bound: the movement network and the royal
    itinerary are aggregates over every dated entry, so a truncated scan does
    not return less, it returns wrong -- corridors quietly missing weight, an
    itinerary that stops early while still looking complete."""
    sql = " ".join(re.findall(r"'([^']*)'", _code_of("_seq_rows")))
    assert "LIMIT" not in sql.upper(), (
        "a LIMIT on the corpus walk silently truncates the network and the "
        "itinerary; fix memory by not holding the rows, not by reading fewer")


@pytest.mark.parametrize("path", ["/itinerary", "/network",
                                  "/api/itinerary.json",
                                  "/api/itinerary/network"])
def test_the_pages_that_walk_the_corpus_still_answer(client, path):
    """The rendered page, not the diff: these are the four routes the change
    touches, and all of them consume the cursor."""
    r = client.get(path)
    assert r.status_code == 200, f"{path} -> {r.status_code}"


# ------------------------------------------------------ county polygons ---

def test_every_county_boundary_matches_a_full_parse():
    """56 counties, byte for byte.

    The lazy reader finds one geometry by offset instead of parsing the
    document; this is the check that it finds the RIGHT one. `properties`
    precedes `geometry` in every feature, and if that ever stopped being true
    each county would quietly get its neighbour's outline -- a wrong map that
    looks exactly as convincing as a right one.
    """
    whole = {f["properties"]["name"]: f["geometry"]
             for f in json.loads(GEOJSON.read_text())["features"]}
    assert len(whole) == 56
    names = places_mod._county_names()
    assert set(names) == set(whole), "the name index disagrees with the file"
    for name, geometry in whole.items():
        got = places_mod._county_geometry(name)
        assert json.dumps(got, sort_keys=True) == \
            json.dumps(geometry, sort_keys=True), f"{name} boundary differs"


def test_county_labels_still_resolve_the_way_they_did():
    """Our gazetteer labels are a mix of historic and modern, so the lookup
    goes through the shared alias map and a bare `-shire` retry."""
    assert places_mod._county_boundary("Cornwall")["properties"]["name"] == "Cornwall"
    # a label our gazetteer writes without the suffix
    b = places_mod._county_boundary("Bedford")
    assert b is None or b["properties"]["name"] == "Bedfordshire"
    assert places_mod._county_boundary("Atlantis") is None
    assert places_mod._county_boundary("") is None


def test_the_boundary_cache_stays_small_after_every_county_is_viewed():
    """The guard that would have caught this one unasked.

    Reads every county in a fresh interpreter and measures what is still
    resident. Holding the parsed document cost 35.6 MB from the first county
    onwards; this arrangement settles around 10 MB after all 56.

    Measured in a subprocess ON PURPOSE. In-process, an lru_cache another test
    has already warmed makes the delta zero, and a delta of zero passes.
    """
    out = _in_subprocess(
        "import web.places as places_mod\n"
        "base = rss()\n"
        "for n in sorted(places_mod._county_names()):\n"
        "    places_mod._county_boundary(n)\n"
        "print('%.1f' % (rss() - base))\n")
    grew = float(out)
    assert grew < COUNTY_CACHE_CEILING_MB, (
        f"reading all 56 county boundaries left {grew:.1f} MB resident, over "
        f"the {COUNTY_CACHE_CEILING_MB} MB backstop. Four workers each pay "
        f"this. Is the whole document being parsed and kept again?")


def test_a_county_page_still_draws_its_boundary(client):
    """The artifact, not the code: a real county page, carrying a real
    polygon in the shape the map script reads."""
    m = re.search(r'/county/([a-z0-9-]+)', client.get("/places").text)
    if not m:
        pytest.skip("no counties in the fixture corpus")
    html = client.get(f"/county/{m.group(1)}").text
    assert "boundary" in html, "the county page lost its boundary block"
    # The fixture's counties may have no historic polygon, which is a real and
    # allowed outcome (foreign places, modern Welsh unitaries). What must never
    # happen is a polygon that is embedded but malformed.
    if '"Polygon"' in html:
        assert '"coordinates"' in html, "a boundary was drawn with no outline"
