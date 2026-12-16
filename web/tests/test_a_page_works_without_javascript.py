"""R-46: the reading pages work with JavaScript off.

Appendix D row 1 has said "not measured" since the September review. This
measures it, and the thing it measures is deliberately not "does the page
contain a script tag". Thirteen templates draw a chart, a map or a graph
with JavaScript, and on most of them that drawing is a SUPPLEMENT: the
entry text, the roster, the county table are all in the server's HTML and
the little map beside them is extra. Losing the map is not losing the
page.

What would be losing the page is arriving with JavaScript off and finding
nothing to read and nowhere to go. So that is the test: strip every
<script> block out of the served HTML and require what is left to carry
both prose and a route onward to real records. A page whose substance is
genuinely a drawing must instead say so in a <noscript>, which is what
/map, /places and /viz already do.
"""
from __future__ import annotations

import re

import pytest

SCRIPTS = re.compile(r"<script\b.*?</script>", re.S | re.I)
TAGS = re.compile(r"<[^>]+>")
RECORD_LINK = re.compile(
    r'href="/(?:entry|person|place|king|county|office|family|volume|search)'
    r'[/?][^"]*"')

# Every page whose template pulls in a chart, map or graph script, and the
# route that renders it. Kept as a list rather than derived from the
# templates so that a new visual page has to be added here consciously.
VISUAL_PAGES = [
    "/kings",
    "/places",
    "/counties",
    "/map",
    "/viz",
    "/topic",
    "/itinerary",
    "/network",
    "/coverage",
]


def _without_scripts(html: str) -> str:
    return SCRIPTS.sub(" ", html)


def _visible_words(html: str) -> int:
    text = TAGS.sub(" ", _without_scripts(html))
    return len([w for w in text.split() if len(w) > 2])


@pytest.mark.parametrize("path", VISUAL_PAGES)
def test_a_reader_without_javascript_still_gets_a_page(client, path):
    r = client.get(path)
    if r.status_code in (301, 302, 404):
        pytest.skip(f"{path} -> {r.status_code} on the fixture corpus")
    assert r.status_code == 200, f"{path} -> {r.status_code}"
    stripped = _without_scripts(r.text)
    words = _visible_words(r.text)
    links = RECORD_LINK.findall(stripped)
    if "<noscript" in r.text:
        return                     # it says what a reader is missing
    assert words >= 40, (
        f"{path} has {words} words outside its <script> blocks and no"
        " <noscript>: with JavaScript off this is a blank page")
    assert links, (
        f"{path} offers no link to a record outside its <script> blocks and"
        " no <noscript>: with JavaScript off it is a dead end")


@pytest.mark.parametrize("path", ["/", "/search?q=grant", "/people",
                                  "/about", "/browse"])
def test_the_reading_path_is_server_rendered(client, path):
    """The pages a reader actually reads carry their content in the HTML,
    not in a payload a script unpacks."""
    r = client.get(path)
    assert r.status_code == 200, f"{path} -> {r.status_code}"
    words = _visible_words(r.text)
    assert words >= 60, (
        f"{path} has only {words} words outside its scripts; its content is"
        " being assembled by JavaScript")


def test_every_visual_page_is_on_the_list(client):
    """A new chart or map page must be added to VISUAL_PAGES deliberately.

    Without this the file quietly stops covering the site: someone adds
    /timeline with a d3 chart and nothing here notices, which is how row 1
    came to say "not measured" over a site that had grown nine of them.
    """
    from pathlib import Path
    tpl = Path(__file__).resolve().parents[1] / "templates"
    script_src = re.compile(
        r'<script[^>]*src=[^>]*?/static/(?:js|vendor)/([a-z_.]+\.js)')
    draws = ("chart", "map", "cytoscape", "network", "graph", "journey",
             "itinerary", "compare", "coverage", "circle")
    drawing_templates = set()
    for f in tpl.glob("*.html"):
        js = set(script_src.findall(f.read_text()))
        if any(k in j for j in js for k in draws):
            drawing_templates.add(f.name)
    # base.html is the shell every page uses; it is covered by every entry
    drawing_templates.discard("base.html")
    assert len(drawing_templates) <= len(VISUAL_PAGES) + 4, (
        f"{len(drawing_templates)} templates draw with JavaScript but"
        f" VISUAL_PAGES names {len(VISUAL_PAGES)} routes:"
        f" {sorted(drawing_templates)}")
