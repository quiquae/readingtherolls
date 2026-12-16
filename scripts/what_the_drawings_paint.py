#!/usr/bin/env python3
"""What every map, chart and graph on the site actually kept, asked in Chrome.

On 2026-11-02 the itinerary's journey map had never drawn the leg being read.
Its one layer took a data expression for `line-dasharray`, which the vendored
MapLibre 3.6.2 refuses by logging an error and RETURNING: no exception, so
every line after it ran, the page returned 200, 4,460 tests passed, and the
layer was simply not there. The same pass found /map's key drawing a religious
house as a vermilion square over a map that painted every one purple, and the
network map's density toggle in MapLibre's own rainbow, a colour no script
names. None of the three can be seen by reading a source file, and curl does
not run JavaScript.

So ask the page. A shim injected through CDP before any page script runs traps
`maplibregl` and `cytoscape` as the vendor scripts define them, and records
each layer a script asks for and whether `getLayer` finds it afterwards, every
Marker's colour and every graph. Chart.js is read with `Chart.getChart`. Each
colour is compared with the page's own computed custom properties, so
palette.js does not get to judge palette.js.

It FAILS, exit 1, on:
  - an error in the browser's console;
  - a layer MapLibre did not keep;
  - /map's key disagreeing with what the map paints;
  - a heat layer with no colours of its own;
  - a page that drew less than it must, so a selector that has stopped
    matching says so instead of passing quietly;
  - a word a chart sets on its canvas under 14px (R-15), read off every
    `fillText` with the scale the context was under: 9, 10, 11 and 12px
    words were set on every plate until 2026-11-02, and no source read
    found the 12, a library default;
  - a legend standing above a plate that carries coverage marks, which is
    where the marks print their labels ("Close ends 1395" over "Liberate
    Rolls" on /itinerary);
  - an axis of words that names fewer than it holds: Chart.js thins a crowded
    axis and says nothing, which is fine for years and a silent truncation
    for words (/kings' act types, 2 of 8 at 390, in this check's own pass);
  - a graph node that moves after it is first laid out (R-86: the network
    used to ease every node into place over 550ms on load);
  - a place name on a map set over another: the network map's names are
    markers, which MapLibre's collision test never sees, and at 390 the
    south-east's printed over each other until 2026-11-03;
  - a word the graph draws under 14px, or a graph that opens with no name
    drawn at all: until 2026-11-03 a phone opened /network on 15 dots, and a
    desktop on names at 9px. Asked of Cytoscape itself (each label's size
    times the zoom, and its own test of whether it draws it), because it sets
    labels into a texture cache at a power-of-two scale that `fillText`
    cannot see;
  - a MapLibre popup or zoom control in pure white or under a shadow, a popup
    whose close cross is the colour of the ground it sits on (it was: the
    site's `button` rule set it in the paper), or the fold's triangle on the
    attribution, which is a <details>.
Words on any other canvas (MapLibre's glyph atlas) are counted and NOT judged.

Every page is asked at each `--width`, 1280 and 390 unless told otherwise,
through CDP emulation as `shots.py` does: most of what the UI cleanup's step
2b fixed shows only on a phone (the key that ate a plate, a thinned axis),
and until 2026-11-03 this asked at 1280 alone.
It PRINTS, and does not fail on, a colour that is no token, because a mix of
two tokens is meant to be one (`P.series`, `P.mix`).

    ~/.venvs/rolls-outside-icloud/bin/python \\
        scripts/what_the_drawings_paint.py --base http://127.0.0.1:8011

`--base` has no default, deliberately: scripts/complaints.py defaulted to the
public site and was once run at it by accident. Selenium cannot be imported
from .venv (iCloud EDEADLK), hence that interpreter. Exit 2 means nothing
could be asked: no Chrome, or nothing answering at --base.

Budget four minutes a width against a local server. Never judge a WebGL canvas by its pixels: this counts
what MapLibre built.
"""
from __future__ import annotations

import argparse
import re
import sys
import time

SHIM = r"""
(function () {
  window.__layers = []; window.__markers = []; window.__cys = [];
  var ml;
  Object.defineProperty(window, "maplibregl", { configurable: true,
    get: function () { return ml; },
    set: function (v) {
      ml = v;
      var add = v.Map.prototype.addLayer;
      v.Map.prototype.addLayer = function (layer) {
        window.__maps = window.__maps || [];
        if (window.__maps.indexOf(this) < 0) window.__maps.push(this);
        var rec = { id: layer.id, type: layer.type,
          paint: JSON.parse(JSON.stringify(layer.paint || {})) };
        window.__layers.push(rec);
        var out = add.apply(this, arguments);
        rec.kept = !!this.getLayer(layer.id);
        return out;
      };
      var M = v.Marker;
      v.Marker = function (opts) { window.__markers.push(opts || {}); return new M(opts); };
      v.Marker.prototype = M.prototype;
    } });
  var cy;
  Object.defineProperty(window, "cytoscape", { configurable: true,
    get: function () { return cy; },
    set: function (f) {
      cy = function () {
        var c = f.apply(this, arguments); window.__cys.push(c);
        // every time a node is put somewhere: once where the layout sets it,
        // and once a frame while an animation eases it there
        c.__moves = {};
        c.on("position", "node", function (e) {
          var id = e.target.id(); c.__moves[id] = (c.__moves[id] || 0) + 1; });
        return c; };
      for (var k in f) cy[k] = f[k];
    } });
  // every word set on a canvas, at the size a reader sees: the font's px times
  // the scale the context is under, less the device's own ratio
  window.__words = [];
  var fill = CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText = function (text) {
    var m = this.getTransform(), size = /([0-9.]+)px/.exec(this.font);
    window.__words.push({ canvas: this.canvas, text: String(text).slice(0, 30),
      px: (size ? parseFloat(size[1]) : 0)
          * Math.sqrt(m.a * m.a + m.b * m.b) / (window.devicePixelRatio || 1) });
    return fill.apply(this, arguments);
  };
})();
"""

# The words a chart set, the legends that stand on a marked plate's shelf,
# and how often each graph node was moved.
WORDS = """
var on = typeof Chart !== 'undefined';
var words = (window.__words || []).filter(function (w) {
  return on && Chart.getChart(w.canvas); });
var small = words.filter(function (w) { return w.px < 13.5; })
  .map(function (w) { return w.text + ' ' + w.px.toFixed(1) + 'px'; });
var graphWords = (window.__words || []).filter(function (w) {
  return !(on && Chart.getChart(w.canvas)); }).length;
return { words: words.length, small: small.slice(0, 8), nSmall: small.length,
         other: graphWords };
"""

# Asked of the labels actually SET, not of the options: Chart.js resolves an
# unconfigured plugin's options to {}, which is how every year plate came to
# draw the marks, and a check reading the options would be fooled the same way.
SHELF = """
if (typeof Chart === 'undefined') return [];
var marked = new Set((window.__words || []).filter(function (w) {
  return /^(Patent|Close) (ends|begins) \\d{4}$/.test(w.text); })
  .map(function (w) { return w.canvas; }));
var out = [];
marked.forEach(function (c) {
  var ch = Chart.getChart(c); if (!ch) return;
  var lg = ch.legend;
  if (lg && lg.options.display && lg.top < ch.chartArea.top)
    out.push(c.id || '(a chart)');
});
return out;
"""

# An axis whose labels are words, and how many of them it printed. A year axis
# is left to thin itself: every label parses as a number.
AXES = """
if (typeof Chart === 'undefined') return [];
var out = [];
Array.prototype.forEach.call(document.querySelectorAll('canvas'), function (c) {
  var ch = Chart.getChart(c); if (!ch) return;
  ['x', 'y'].forEach(function (k) {
    var s = ch.scales[k]; if (!s || s.type !== 'category') return;
    var held = ch.data.labels || [];
    if (!held.some(function (l) { return isNaN(parseInt(l, 10)); })) return;
    var named = s.ticks.filter(function (t) { return String(t.label || '').length; }).length;
    out.push({ id: c.id || '(a chart)', named: named, held: held.length });
  }); });
return out;
"""

# Every word a graph draws, at the size a reader sees it: Cytoscape sets a
# label at its font-size times the zoom, and draws it only where its own test
# (eleTextBiggerThanMin) and its opacity let it.
GRAPHWORDS = """
var out = { drawn: 0, names: 0, under: [] };
(window.__cys || []).forEach(function (c) {
  var z = c.zoom(), r = c.renderer();
  c.elements().forEach(function (e) {
    var lab = e.pstyle('label').value;
    if (lab === undefined || lab === null || String(lab) === '') return;
    if (e.pstyle('text-opacity').value === 0 || e.pstyle('opacity').value === 0) return;
    if (r && r.eleTextBiggerThanMin && !r.eleTextBiggerThanMin(e)) return;
    var px = e.pstyle('font-size').pfValue * z;
    out.drawn++; if (e.isNode()) out.names++;
    if (px < 13.5) out.under.push(String(lab).split('\\n')[0].slice(0, 20)
                                  + ' ' + px.toFixed(1) + 'px');
  }); });
return out;
"""

# The network map's names that a reader can see, and every pair that touch.
CLASH = """
var all = document.querySelectorAll('.net-label');
var els = Array.prototype.filter.call(all, function (e) {
  return getComputedStyle(e).visibility !== 'hidden'; });
var rs = els.map(function (e) { return e.getBoundingClientRect(); }), out = [];
for (var i = 0; i < rs.length; i++) for (var j = i + 1; j < rs.length; j++) {
  var a = rs[i], b = rs[j];
  if (a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom)
    out.push(els[i].textContent + ' / ' + els[j].textContent); }
return { total: all.length, shown: els.length, clashes: out };
"""

MOVES = """
return (window.__cys || []).map(function (c) {
  var n = Object.keys(c.__moves || {}).map(function (k) { return c.__moves[k]; });
  return n.filter(function (x) { return x > 2; }).length; })
  .reduce(function (a, b) { return a + b; }, 0);
"""

POPUP = """
var m = window.__maps && window.__maps[0];
if (!m || typeof maplibregl === 'undefined') return null;
var div = document.createElement('div'); div.textContent = 'Westminster';
new maplibregl.Popup().setLngLat(m.getCenter()).setDOMContent(div).addTo(m);
var box = document.querySelector('.maplibregl-popup-content');
var x = document.querySelector('.maplibregl-popup-close-button');
if (!box || !x) return null;
var bg = getComputedStyle(box).backgroundColor;
var group = document.querySelector('.maplibregl-ctrl-group:not(:empty)');
var fold = document.querySelector('.maplibregl-ctrl-attrib-button');
return { ground: bg, cross: getComputedStyle(x).color,
         triangle: fold ? getComputedStyle(fold, '::before').content : 'none',
         shadow: getComputedStyle(box).boxShadow,
         buttons: group ? getComputedStyle(group).boxShadow : 'none',
         buttonsGround: group ? getComputedStyle(group).backgroundColor : null };
"""

TOKENS = """
var cs = getComputedStyle(document.documentElement), t = {};
["--ink","--ink-muted","--link","--accent","--rule","--rule-strong","--paper",
 "--evidence-inferred"].forEach(function (n) {
   t[n] = cs.getPropertyValue(n).trim().toLowerCase(); });
return t;
"""

CHARTS = """
if (typeof Chart === 'undefined') return [];
return Array.prototype.map.call(document.querySelectorAll('canvas'), function (c) {
  var ch = Chart.getChart(c); if (!ch) return null;
  return { id: c.id, sets: ch.data.datasets.map(function (s) {
    return [s.borderColor, s.backgroundColor]; }) };
}).filter(Boolean);
"""

GRAPH = """
return (window.__cys || []).reduce(function (n, c) { return n + c.nodes().length; }, 0);
"""

# path, what the page must have drawn, and the prefix of its overlay switches.
# Floors, measured 2026-11-02, so adding a layer does not fail the check.
PAGES = [
    ("/map", {"layers": 3}, "mv"),
    ("/places", {"layers": 2}, "pl"),
    ("/county/kent", {"layers": 3, "charts": 2}, "cov"),
    ("/itinerary", {"layers": 12, "charts": 5}, None),
    ("/network", {"graph": 1}, None),
    ("/kings", {"charts": 2}, None),
    ("/king/edw3", {"charts": 1}, None),
    ("/viz", {"layers": 1, "charts": 4}, None),
]
# A map builds when its data and tiles arrive, which under load was 4 of the
# itinerary's 12 layers at ten seconds. So wait for the floor, up to this long.
PATIENCE = 90


def colours(value, out):
    if isinstance(value, str):
        if value.startswith(("#", "rgb")):
            out.append(value.lower())
    elif isinstance(value, list):
        for item in value:
            colours(item, out)
    elif isinstance(value, dict):
        for item in value.values():
            colours(item, out)
    return out


def named(colour: str, tokens: dict) -> str | None:
    """The token this colour is, at any strength, or None."""
    by_hex = {v: k for k, v in tokens.items()}
    if colour in by_hex:
        return by_hex[colour]
    m = re.match(r"rgba?\((\d+),\s*(\d+),\s*(\d+)", colour)
    if m:
        return by_hex.get("#%02x%02x%02x" % tuple(int(x) for x in m.groups()))
    return None


def counted(d) -> dict:
    return {"layers": d.execute_script("return (window.__layers || []).length;"),
            "charts": len(d.execute_script(CHARTS)),
            "graph": d.execute_script(GRAPH)}


def settle(d, floor: dict) -> None:
    """Wait until the page has drawn what it must, and a little more."""
    end = time.time() + PATIENCE
    while time.time() < end:
        have = counted(d)
        if all(have[k] >= v for k, v in floor.items()):
            break
        time.sleep(1)
    time.sleep(3)


def press_overlays(d, prefix: str) -> int:
    """Tick a page's four reference layers: they load only when asked for."""
    n = 0
    for key in ("roads", "rivers", "bridges", "monastic"):
        n += d.execute_script(
            "var e = document.getElementById(arguments[0]);"
            "if (e && !e.checked) { e.click(); return 1; } return 0;",
            f"{prefix}-{key}")
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", required=True, help="e.g. http://127.0.0.1:8011")
    ap.add_argument("--width", default="1280,390",
                    help="viewport widths to ask each page at, comma-separated")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    try:
        widths = [int(w) for w in args.width.split(",") if w.strip()]
    except ValueError:
        print(f"--width takes whole pixels, comma-separated: {args.width!r}")
        return 2
    if not widths or any(w < 200 for w in widths):
        print(f"--width needs at least one width of 200px or more: {args.width!r}")
        return 2
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
    except ImportError as exc:
        print(f"selenium cannot be imported ({exc}): run this with "
              "~/.venvs/rolls-outside-icloud/bin/python")
        return 2

    opts = Options()
    for arg in ("--headless=new", "--no-sandbox", "--disable-gpu",
                "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                "--window-size=1280,1000"):
        opts.add_argument(arg)
    opts.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    try:
        d = webdriver.Chrome(options=opts)
    except Exception as exc:                  # noqa: BLE001: any way Chrome fails
        print(f"no Chrome: {exc}")
        return 2
    d.set_page_load_timeout(240)
    d.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": SHIM})

    failures, seen = [], 0
    try:
        for width in widths:
            d.execute_cdp_cmd("Emulation.setDeviceMetricsOverride",
                              {"width": width, "height": 1000,
                               "deviceScaleFactor": 1, "mobile": width <= 600})
            print(f"\nat {width}px:")
            for path, floor, prefix in PAGES:
                try:
                    d.get(base + path)
                except Exception as exc:          # noqa: BLE001: a refused connection
                    print(f"nothing answered at {base}{path}: {exc}")
                    return 2
                settle(d, floor)
                pressed = press_overlays(d, prefix) if prefix else 0
                if pressed:
                    settle(d, {"layers": counted(d)["layers"] + pressed})
                tokens = d.execute_script(TOKENS)
                layers = d.execute_script("return window.__layers || [];")
                charts = d.execute_script(CHARTS)
                graph = d.execute_script(GRAPH)
                markers = d.execute_script(
                    "return (window.__markers || []).map(function (m) { return m.color || null; });")
                console = [e["message"][:200] for e in d.get_log("browser")
                           if e["level"] == "SEVERE"]

                painted = colours([x["paint"] for x in layers], [])
                painted += colours([c["sets"] for c in charts], [])
                painted += colours(markers, [])
                strays = sorted({c for c in painted if named(c, tokens) is None})
                # not `is False`: a layer whose addLayer THREW never had `kept`
                # set at all, and is as missing as one MapLibre refused
                dropped = [x["id"] for x in layers if not x.get("kept")]
                bare = [x["id"] for x in layers if x.get("type") == "heatmap"
                        and "heatmap-color" not in x["paint"]]
                have = {"layers": len(layers), "charts": len(charts), "graph": graph}
                short = {k: (have[k], v) for k, v in floor.items() if have[k] < v}
                seen += len(layers) + len(charts) + graph + len(markers)

                print(f"{path}: {len(layers)} layers, {len(charts)} charts, "
                      f"{graph} graph nodes, {len(markers)} markers, "
                      f"{pressed} overlays pressed; {len(painted)} colours read, "
                      f"{len(strays)} no token")
                if strays:
                    print(f"    not a token (a mix of two is meant to be): {strays}")
                words = d.execute_script(WORDS)
                shelf = d.execute_script(SHELF)
                moved = d.execute_script(MOVES)
                gw = d.execute_script(GRAPHWORDS)
                clash = d.execute_script(CLASH)
                axes = d.execute_script(AXES)
                thinned = [f"{a['id']} {a['named']} of {a['held']}" for a in axes
                           if a["named"] < a["held"]]
                print(f"    {words['words']} words set on its charts, "
                      f"{words['nSmall']} under 14px; {words['other']} on other "
                      f"canvases, not judged; {moved} graph nodes moved after load; "
                      f"{len(axes)} axes of words, {len(thinned)} thinned; "
                      f"{gw['drawn']} graph words drawn ({gw['names']} names), "
                      f"{len(gw['under'])} under 14px; {clash['shown']} of "
                      f"{clash['total']} map names shown, "
                      f"{len(clash['clashes'])} set over another")
                for what, found in (("console", console), ("not kept", dropped),
                                    ("heat with no colours", bare),
                                    ("drew less than it must", short),
                                    ("chart words under 14px", words["small"]),
                                    ("a legend on a marked plate's shelf", shelf),
                                    ("an axis of words that dropped names", thinned),
                                    ("graph nodes moved after load", moved),
                                    ("graph words under 14px", gw["under"][:8]),
                                    ("a graph that opened with no name drawn",
                                     "graph" in floor and not gw["names"]),
                                    ("map names set over each other",
                                     clash["clashes"][:6]),
                                    ("a map with names that showed none",
                                     clash["total"] and not clash["shown"])):
                    if found:
                        failures.append(f"{width}px {path} {what}: {found}")

                if path == "/map":
                    pop = d.execute_script(POPUP)
                    print(f"    a popup opened by hand: {pop}")
                    if not pop:
                        failures.append(f"{width}px /map: no popup could be opened to read")
                    elif ("255, 255, 255" in pop["ground"]
                          or "255, 255, 255" in str(pop["buttonsGround"])
                          or pop["cross"] == pop["ground"]
                          or pop["triangle"] not in ("none", "normal")
                          or pop["shadow"] != "none" or pop["buttons"] != "none"):
                        failures.append(f"{width}px /map's popup is not on the system: {pop}")
                    key = d.execute_script(
                        "return ['.dot-place', '.dot-relig'].map(function (s) {"
                        " var e = document.querySelector(s);"
                        " return e ? getComputedStyle(e).backgroundColor : null; });")
                    drawn = {x["id"]: x["paint"].get("circle-color") for x in layers}
                    for dot, layer in zip(key, ("mv-place", "mv-relig")):
                        said = named(dot or "", tokens)
                        if said is None or said != named(
                                str(drawn.get(layer)).lower(), tokens):
                            failures.append(f"{width}px /map's key {dot} is not {layer}'s "
                                            f"{drawn.get(layer)}")
    finally:
        d.quit()

    print(f"\n{len(PAGES)} pages asked at {len(widths)} widths "
          f"({', '.join(str(w) for w in widths)}px), {seen} drawn things read.")
    if not seen:
        print("Nothing was drawn at all: that is no pass.")
        return 1
    if failures:
        print(f"{len(failures)} FAILED:")
        for line in failures:
            print(f"  {line}")
        return 1
    print("every layer kept, no console error, the key agrees with the map.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
