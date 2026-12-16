"""What the drawn layers still did wrong after their colours were tokens.

The UI cleanup's step 2b, 2 November 2026, measured in Chrome against main:

  - every word a chart set on its canvas was under the 14px floor (R-15):
    Chart.js's default was 12, the itinerary's legends asked for 11, the
    imprint 10, and the war bands 9, turned on their side;
  - a map popup's meta line was .85em, an inline style no sheet could see;
  - the network graph eased all 15 of its nodes into place over 550ms each
    time the page opened (R-86);
  - on /itinerary the coverage marks printed "Close ends 1395" over the
    output plate's legend, and the marks' own guard could not refuse a
    plate that never asked for them, so the wartime plate drew them on its
    legend's line too;
  - MapLibre's popups and controls were the vendor's pure white over black
    shadows, in 12px Helvetica, and the site's own `button` rule set the
    popup's close cross in the paper it sits on.

A source read finds the literal sizes, which is what this file does; it
cannot see what a library defaults to or where a legend lands, which is why
`scripts/what_the_drawings_paint.py` asks the browser the same questions.
Run that before trusting any of this.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
JS = REPO / "web" / "static" / "js"
TEMPLATES = REPO / "web" / "templates"
FLOOR = 14


def _scripts():
    """Every script a page runs that is ours: the files, and inline blocks."""
    for path in sorted(JS.glob("*.js")):
        yield path.name, path.read_text(encoding="utf-8")
    for path in sorted(TEMPLATES.glob("*.html")):
        for i, block in enumerate(re.findall(
                r"<script\b[^>]*>(.*?)</script>",
                path.read_text(encoding="utf-8"), re.S)):
            yield f"{path.name}#{i}", block


def _canvas_sizes(text):
    """(size, what) for each literal size a canvas or a chart is told."""
    out = []
    for m in re.finditer(r"""\.font\s*=\s*["'](\d+(?:\.\d+)?)px""", text):
        out.append((float(m.group(1)), m.group(0)))
    for m in re.finditer(r"font\s*:\s*\{[^}]*\bsize\s*:\s*(\d+(?:\.\d+)?)", text):
        out.append((float(m.group(1)), m.group(0)))
    for m in re.finditer(r"Chart\.defaults\.font\.size\s*=\s*(\d+(?:\.\d+)?)", text):
        out.append((float(m.group(1)), m.group(0)))
    # watermark.js names its size once and builds the font from it
    for m in re.finditer(r"\bvar SIZE = (\d+)", text):
        out.append((float(m.group(1)), m.group(0)))
    return out


def test_no_chart_or_canvas_word_is_set_under_the_floor():
    """Until 2026-11-03 the export in charts.js was the one size this allowed:
    a credit at 12 canvas pixels on a downloaded PNG, 6px of a picture taken
    on a 2x screen. It is set in the canvas's own pixels now (below)."""
    under = []
    seen = 0
    for name, text in _scripts():
        for size, what in _canvas_sizes(text):
            seen += 1
            if size < FLOOR:
                under.append(f"{name}: {what.strip()}")
    # 2: the chart default and the imprint's SIZE. The export's credit was a
    # third until 2026-11-03, when it stopped being a literal.
    assert seen >= 2, (
        f"only {seen} canvas sizes found: the patterns have stopped matching,"
        " so this would pass on anything")
    assert not under, "set under 14px (R-15): " + "; ".join(under)


def test_a_downloaded_plate_sets_its_credit_in_the_canvas_pixels():
    text = (JS / "charts.js").read_text(encoding="utf-8")
    export = text[text.index("PNG export"):]
    assert "var size = 14 * k" in export and "c.currentDevicePixelRatio" in export
    assert 'g.font = size + "px "' in export
    assert not re.search(r"""g\.font\s*=\s*["']\d""", export)


def test_the_chart_default_is_the_floor():
    text = (JS / "coverage.js").read_text(encoding="utf-8")
    m = re.search(r"Chart\.defaults\.font\.size\s*=\s*(\d+)", text)
    assert m and int(m.group(1)) >= FLOOR, (
        "every plate takes its size from this default, so it is the floor")


def test_no_script_sizes_a_word_with_an_inline_style():
    """`meta.style.fontSize = ".85em"` set a popup's meta line at 11.9px,
    where no stylesheet and no audit could see it. A size is a class."""
    found = [f"{name}: {m.group(0)}" for name, text in _scripts()
             for m in re.finditer(r"style\.fontSize\s*=\s*[^;]+", text)]
    assert not found, "; ".join(found)


def test_no_label_is_turned_on_its_side_on_a_plate():
    """The war bands were set up their left edge, rotated a quarter turn, at
    9px; and Chart.js turns a crowded year axis up to 50 degrees unless told
    not to. Both are the one thing coverage.js says the house style forbids."""
    itin = (JS / "itinerary.js").read_text(encoding="utf-8")
    assert "ctx.rotate(" not in itin
    cov = (JS / "coverage.js").read_text(encoding="utf-8")
    assert re.search(r"Chart\.defaults\.scale\.ticks\.maxRotation\s*=\s*0", cov)


def test_an_axis_of_words_lies_on_its_side_and_names_them_all():
    """With nothing turned, Chart.js thins a crowded axis without a word. A
    year can go; /kings' act types went too, 4 of 8 at 1280 and 2 at 390.
    `what_the_drawings_paint.py` counts the names on every page; this pins the
    one chart that stood up."""
    page = (TEMPLATES / "dim_kings.html").read_text(encoding="utf-8")
    acts = page[page.index('getElementById("cmp-acts")'):]
    assert 'indexAxis: "y"' in acts
    assert re.search(r"y:\s*\{\s*ticks:\s*\{\s*autoSkip:\s*false", acts)
    assert "c.parsed.x" in acts and "c.parsed.y" not in acts, (
        "on its side the value is on x, so the tooltip would read the category")
    assert 'class="chart-box long"><canvas id="cmp-acts"' in page


def test_every_chart_of_act_types_names_every_type():
    """/king's act chart was safe by luck: its list is the ten commonest types
    and ten fit at 14px. Told not to thin, it cannot drop one silently."""
    page = (TEMPLATES / "dim_king.html").read_text(encoding="utf-8")
    acts = page[page.index('getElementById("king-acts")'):]
    assert re.search(r"y:\s*\{\s*ticks:\s*\{\s*autoSkip:\s*false", acts)


def test_a_stacked_cell_stands_on_the_line_it_shares():
    """A cell gone inline still obeys `.data-table td`'s vertical-align: top,
    and `.n` sets line-height: 1, so "Attested: 15" sat above its neighbours."""
    rule = re.search(r"\.index-stack td\[data-label\] \{([^}]*)\}", CSS)
    assert rule and "vertical-align: baseline" in rule.group(1)
    assert "line-height: inherit" in rule.group(1)


def test_a_war_band_is_named_in_words_from_the_list_that_draws_it():
    itin = (JS / "itinerary.js").read_text(encoding="utf-8")
    assert "tooltip.callbacks.afterTitle" in itin
    assert 'getElementById("war-key")' in itin
    page = (TEMPLATES / "itinerary.html").read_text(encoding="utf-8")
    assert 'id="war-key"' in page, "the key has nowhere to be written"


def test_a_plate_that_states_no_legend_is_asked_too():
    """Chart.js shows a legend at the top if nothing is said, so a marked plate
    with no `legend` key is the case the guard is for, not one to skip."""
    cov = (JS / "coverage.js").read_text(encoding="utf-8")
    assert "o.plugins.legend || {}" in cov


def test_the_marks_are_drawn_only_where_a_plate_asks_for_them():
    """`if (!opts) return;` never returned: Chart.js resolves a registered
    plugin's options to {} for a chart that never named it."""
    cov = (JS / "coverage.js").read_text(encoding="utf-8")
    draw = cov[cov.index("afterDatasetsDraw"):]
    assert re.search(r"chart\.config\.options", draw[:900]), (
        "the guard must read the chart's own options, not the resolved ones")
    assert not re.search(r"if \(!opts\) return;", draw[:900])


def test_a_marked_plate_puts_a_top_legend_at_its_foot():
    """The marks print upward from the top of the plot, which is where a
    legend at the top (the default) is laid out."""
    cov = (JS / "coverage.js").read_text(encoding="utf-8")
    init = cov[cov.index("beforeInit"):cov.index("afterDatasetsDraw")]
    assert re.search(r'position:\s*"bottom"', init)
    assert "Object.assign({}, lg" in init, (
        "copy the legend's options: itinerary.js shares one object between"
        " a plate with marks and plates without")


def test_the_network_is_set_where_it_lands():
    """R-86: the first layout is not animated; only one the reader asked for
    eases, and not even that under prefers-reduced-motion."""
    net = (JS / "network_graph.js").read_text(encoding="utf-8")
    layout = re.search(r"var LAYOUT = \{(.*?)\};", net, re.S)
    assert layout and re.search(r"animate:\s*false", layout.group(1))
    assert "prefers-reduced-motion" in net
    assert re.search(r"laidOut\s*&&\s*!STILL", net), (
        "the first relayout must not ease, whatever the reader prefers")


def _net():
    return (JS / "network_graph.js").read_text(encoding="utf-8")


def _const(net, name):
    m = re.search(r"\b%s = (\d+)" % name, net)
    assert m, f"network_graph.js no longer names {name}"
    return int(m.group(1))


def test_a_graph_word_is_set_at_the_floor_or_not_at_all():
    """Step 2c, 2026-11-03: a node's name was 10 units, 9px at the zoom /network
    opened at on a desktop and hidden on a phone, which showed 15 dots. A name
    is 14 units now, and legible() hides every word whose size times the zoom
    is under 14, names and journey counts alike."""
    net = _net()
    floor, name, count = (_const(net, k) for k in ("FLOOR", "NAME", "COUNT"))
    assert floor >= FLOOR and name >= FLOOR
    node = net[net.index('selector: "node"'):net.index('selector: "node[role')]
    edge = net[net.index('selector: "edge"'):net.index('selector: "edge.hl"')]
    assert '"font-size": NAME' in node and '"font-size": COUNT' in edge
    keep = net[net.index("function legible()"):]
    keep = keep[:keep.index("\n  }\n")]
    assert 'toggleClass("unnamed", NAME * z < FLOOR)' in keep
    assert 'toggleClass("uncounted", COUNT * z < FLOOR)' in keep
    assert re.search(r'cy\.on\("zoom", legible\)', net)
    assert re.search(r'"node\.unnamed", style: \{ "text-opacity": 0', net)
    assert re.search(r'"edge\.uncounted", style: \{ "text-opacity": 0', net)
    assert count < floor, "a count is 8 units: it surfaces only as you zoom in"


def test_no_graph_word_leans_on_min_zoomed_font_size():
    """Cytoscape compares `min-zoomed-font-size` with the zoom rounded UP to a
    power of two, so "min 14" drew the journey counts at 8.8px from zoom 1.1.
    A style that states it reads as a floor and is not one."""
    assert "min-zoomed-font-size\":" not in _net()


def test_the_web_never_opens_past_the_zoom_its_names_are_read_at():
    net = _net()
    assert re.search(r"READ = FLOOR / NAME", net)
    layout = re.search(r"var LAYOUT = \{(.*?)\};", net, re.S).group(1)
    assert re.search(r"fit:\s*false", layout), (
        "fit: true zooms out as far as the web needs and loses the names")
    assert "nodeDimensionsIncludeLabels: true" in layout
    frame = net[net.index("function frame(eased)"):]
    frame = frame[:frame.index("\n  }\n")]
    assert "getFitViewport" in frame and "vp.zoom < READ" in frame
    assert "zoom: READ" in frame and "legible();" in frame
    assert re.search(r'run\.one\("layoutstop", function \(\) \{ frame\(eased\); \}\)', net)


def test_no_graph_word_is_turned_along_its_edge():
    """`text-rotation: autorotate` set each journey count at its edge's angle,
    the one way the house style forbids setting a word."""
    assert not re.search(r'"text-rotation":\s*"autorotate"', _net())


def test_no_name_on_the_network_map_is_set_over_another():
    """The network map's names are HTML markers, so MapLibre's collision test
    never reaches them: at 390 the south-east's printed over each other."""
    itin = (JS / "itinerary.js").read_text(encoding="utf-8")
    clutter = itin[itin.index("function declutter()"):]
    clutter = clutter[:clutter.index("\n      }\n")]
    assert "b.rank - a.rank" in clutter, "the busiest place is named first"
    assert 'classList.toggle("is-crowded", clash)' in clutter
    assert re.search(r'nmap\.on\("moveend", declutter\)', itin)
    assert "declutter();" in itin[itin.index("function renderLabels()"):
                                  itin.index("function declutter()")]
    assert re.search(r"\.net-label\.is-crowded \{ visibility: hidden; \}", CSS)
    page = (TEMPLATES / "itinerary.html").read_text(encoding="utf-8")
    assert "the busier\n  place is named and the other waits" in page, (
        "a name held back is said on the page, not dropped silently")


def test_the_imprint_leaves_a_maps_attribution_its_corner():
    """At 390 the attribution runs the whole foot of a map in two lines."""
    rule = re.search(r"\.maplibregl-map \+ \.map-watermark \{([^}]*)\}", CSS)
    assert rule and "top: var(--s-3)" in rule.group(1) and "bottom: auto" in rule.group(1)


CSS = (REPO / "web" / "static" / "css" / "site.css").read_text(encoding="utf-8")


@pytest.mark.parametrize("part", [
    "maplibregl-map", "maplibregl-popup-content", "maplibregl-popup-close-button",
    "maplibregl-ctrl-group", "maplibregl-ctrl-attrib", "maplibregl-ctrl-scale"])
def test_maplibres_parts_are_dressed_by_the_system(part):
    """Each rule is `html .maplibregl-...`, one element stronger than the
    vendor's, because the vendor sheet loads after site.css."""
    assert re.search(r"html \.%s\b[^{]*\{" % re.escape(part), CSS), (
        f".{part} keeps the vendor's pure white and 12px Helvetica")


def test_the_popup_cross_is_not_the_colour_of_its_ground():
    rule = re.search(r"html \.maplibregl-popup-close-button \{([^}]*)\}", CSS)
    assert rule and "color: var(--ink-muted)" in rule.group(1)
    assert "min-height: 44px" in rule.group(1), (
        "the cross was a 45 by 44px target on main; drawing it is no reason"
        " to make it harder to hit")


def test_the_attribution_is_no_fold():
    """MapLibre's attribution is a <details>, so `details > summary::before`
    set the site's vermilion triangle under its "i"."""
    assert re.search(r"html \.maplibregl-ctrl-attrib \.maplibregl-ctrl-attrib-button::before"
                     r" \{ content: none; \}", CSS), (
        "two classes: `details[open] > summary::before` is (0,1,3)")


def test_removing_a_shadow_is_not_depth():
    """R-96 bans depth; `box-shadow: none` is the vendor's shadow taken
    away, and the audit counted it as one."""
    from scripts.design_audit import shadows
    assert shadows(".x { box-shadow: none; }") == ([], [])
    assert shadows(".x { box-shadow: 0 1px 2px var(--ink); }")[0]


def test_shot1_sets_the_viewport_not_the_window():
    """headless Chrome on macOS will not make a window under ~500px, so a
    390 picture taken with set_window_size was a narrow desktop."""
    text = (REPO / "scripts" / "shot1.py").read_text(encoding="utf-8")
    assert "d.set_window_size(" not in text
    assert "Emulation.setDeviceMetricsOverride" in text
