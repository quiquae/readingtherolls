"""A line's dash pattern must be a constant: MapLibre 3.6.2 draws no other.

THE FAULT THIS PINS. The itinerary's journey map drew "the one leg being
read" as one layer whose `line-dasharray` was a `case` expression, dashed
when either end was an uncertain pin. The vendored MapLibre (3.6.2) does not
support a data expression there: it logged "layers.j-leg-l.paint.
line-dasharray: data expressions not supported" and never added the layer, so
on every journey, certain or not, the leg being read was not drawn. The page
returned 200 and every Python test passed. It was found on 2026-11-02 by
reading the browser's console on /itinerary, on main as on the branch.

A dashed and a solid line are now two layers filtered on the feature's
property. This asserts the shape that cannot be drawn appears nowhere: a
dasharray whose value opens with an operator name rather than a number.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SOURCES = sorted((REPO / "web" / "static" / "js").glob("*.js")) + \
    sorted((REPO / "web" / "templates").rglob("*.html"))

EXPRESSION_DASH = re.compile(r"""["']line-dasharray["']\s*:\s*\[\s*["']""")
CONSTANT_DASH = re.compile(r"""["']line-dasharray["']\s*:\s*\[\s*[0-9.]""")


def test_the_detector_tells_an_expression_from_a_constant():
    expr = '"line-dasharray": ["case", ["==", ["get", "dash"], 1], ["literal", [2, 1.6]]]'
    const = '"line-dasharray": [2, 1.6]'
    assert EXPRESSION_DASH.search(expr) and not EXPRESSION_DASH.search(const)
    assert CONSTANT_DASH.search(const)


def test_the_scan_still_reads_the_dashes_it_guards():
    """Three constant dash patterns were measured on 2026-11-02 (the route's
    alternatives, a county hull, the uncertain leg). Fewer means the scan has
    stopped reading the files that draw them."""
    found = sum(len(CONSTANT_DASH.findall(p.read_text())) for p in SOURCES)
    assert found >= 3, found


def test_no_dash_pattern_is_a_data_expression():
    offenders = [f"{p.relative_to(REPO)}:{p.read_text()[:m.start()].count(chr(10)) + 1}"
                 for p in SOURCES for m in EXPRESSION_DASH.finditer(p.read_text())]
    assert not offenders, (
        "MapLibre 3.6.2 refuses a line-dasharray expression and drops the "
        "whole layer; split it into a dashed and a solid layer with filters:\n  "
        + "\n  ".join(offenders))
