"""R-81: CSS + JS on a reading page MUST be under 60 KB compressed.

R-82 says the heavy vendored libraries load only on the routes that use them,
never from `base.html`, and that was true: MapLibre, Cytoscape and Chart.js
were each in their own page templates. It was not enough. `entry_profile.html`
is a reading page AND a route that draws a map, so it satisfied R-82 while
serving 256.9 KB, four times the budget, because a `<script defer>` in a
page template is still eager. R-118 is the sharper statement of the same
thing: the network panel on an entry page shows no MapLibre.

Measured, before and after moving the library behind `maps_lazy.js`:

    entry (with a map)   256.9 KB  ->  52.6 KB
    search                47.5 KB  ->  47.5 KB
    browse                46.9 KB  ->  46.9 KB

The budget was never the problem. One library loaded at the wrong moment was.

§14's method is that a measurement becomes a lint, so the numbers above are
this file rather than a paragraph in a document. Both halves are checked: the
static half cannot be dodged by a fixture that happens to render no map, and
the rendered half counts what a reader is actually sent.
"""
import gzip
import re
from pathlib import Path

from web import staticmin

REPO = Path(__file__).resolve().parents[2]
STATIC = REPO / "web" / "static"
TEMPLATES = REPO / "web" / "templates"

BUDGET = 60 * 1024

# The reading pages R-81 names, and the template each renders through.
READING_TEMPLATES = ("entry_profile.html", "browse.html", "search.html")

# R-82's list, by the filename each is vendored under.
HEAVY = ("maplibre-gl.js", "cytoscape.min.js", "chart.umd.js")

ASSET_IN_HTML = re.compile(r'(?:href|src)="([^"]*?/static/[^"]+\.(?:css|js))(?:\?[^"]*)?"')
# In a template the URL is wrapped in asset(). The ATTRIBUTE it sits in is the
# whole point: `src="{{ asset('...maplibre...') }}"` is an eager request, while
# `data-maplibre-js="{{ asset('...') }}"` is the lazy loader being handed a URL
# to fetch later. Matching asset() alone cannot tell them apart, and a first
# draft of this lint duly failed on the fix it exists to protect.
ASSET_REQUEST_IN_TEMPLATE = re.compile(
    r"""(?:^|\s)(?:src|href)=["']\{\{\s*asset\(\s*['"](/static/[^'"]+\.(?:css|js))['"]""",
    re.M)


def _gzipped(path: str) -> int:
    """Compressed bytes of a /static/... path, which is how it goes over the wire.

    THROUGH staticmin.served, because that is what a reader is sent and this
    file read the bytes on disk instead. Since a stylesheet now goes out with
    its comments stripped -- 43% of site.css, 65% of its compressed size --
    reading the source would weigh 29 KB of commentary against a budget that
    exists to describe a reader's download. The two answers differed by half
    the file and the test would have gone on reporting the larger one.
    """
    f = STATIC / path.split("/static/", 1)[1]
    return len(gzip.compress(staticmin.served(f), 9)) if f.is_file() else 0


def _weigh(html: str):
    """(total compressed bytes, {path: bytes}) for every asset the HTML requests."""
    seen = {}
    for path in ASSET_IN_HTML.findall(html):
        if path not in seen:
            seen[path] = _gzipped(path)
    return sum(seen.values()), seen


def test_the_scale_is_reading_real_bytes():
    """The positive control. A budget check that weighs nothing always passes."""
    total, seen = _weigh('<link href="/static/css/site.css"><script src="/static/js/site.js">')
    assert seen, "the asset pattern has stopped matching"
    assert total > 10 * 1024, f"site.css and site.js cannot weigh {total} bytes"
    assert _weigh('<script src="/static/js/does-not-exist.js">')[0] == 0
    # A hashed URL is the same asset.
    assert _weigh('<link href="/static/css/site.css?v=abc123">')[0] == \
        _weigh('<link href="/static/css/site.css">')[0]


def test_no_reading_page_template_loads_a_heavy_library_eagerly():
    """R-82 and R-118, stated where a fixture cannot render it away.

    `maps_lazy.js` fetches MapLibre from a data attribute on the map
    container, so the library's name still appears in these templates. What
    must not appear is a <script src> or <link href> that asks for it up
    front, which is exactly what this looks for.
    """
    offenders = []
    for name in READING_TEMPLATES:
        src = (TEMPLATES / name).read_text()
        for path in ASSET_REQUEST_IN_TEMPLATE.findall(src):
            if any(lib in path for lib in HEAVY):
                offenders.append(f"{name} loads {path} up front")
    assert not offenders, "\n  ".join([""] + offenders)


def test_a_reading_page_sends_less_than_sixty_kilobytes(client):
    """The rendered half: what the reader is actually sent."""
    over = []
    for path in ("/browse", "/search?q=a", "/"):
        r = client.get(path)
        assert r.status_code == 200, (path, r.status_code)
        total, seen = _weigh(r.text)
        if total > BUDGET:
            worst = sorted(seen.items(), key=lambda kv: -kv[1])[:4]
            over.append(f"{path}: {total/1024:.1f} KB, heaviest "
                        + ", ".join(f"{k.split('/static/')[1]} {v/1024:.1f}KB"
                                    for k, v in worst))
    assert not over, "\n  ".join([""] + over)


def test_the_eager_pattern_still_catches_the_shape_it_was_written_for():
    """The control on the control.

    Narrowing this regex to src= and href= is what stopped it firing on the
    lazy loader's data attribute. Narrowing a pattern until it matches nothing
    is the other way to make a lint pass, so the two shapes are asserted
    directly: the one that shipped the defect, and the one that fixed it.
    """
    eager = """<script src="{{ asset('/static/vendor/maplibre-gl.js') }}" defer></script>"""
    lazy = """<div id="entry-map" data-maplibre-js="{{ asset('/static/vendor/maplibre-gl.js') }}">"""
    assert ASSET_REQUEST_IN_TEMPLATE.findall(eager) == ["/static/vendor/maplibre-gl.js"]
    assert ASSET_REQUEST_IN_TEMPLATE.findall(lazy) == []
    stylesheet = """<link rel="stylesheet" href="{{ asset('/static/vendor/maplibre-gl.css') }}">"""
    assert ASSET_REQUEST_IN_TEMPLATE.findall(stylesheet) == ["/static/vendor/maplibre-gl.css"]


def test_the_map_container_hands_over_the_library(client):
    """A reading page that draws no map must not mention the library at all."""
    body = client.get("/browse").text.lower()
    assert "maplibre" not in body, \
        "the browse page has acquired a reference to MapLibre"
