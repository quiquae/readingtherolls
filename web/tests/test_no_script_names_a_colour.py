"""R-01's twin for scripts: a colour a script paints comes from a token.

R-01 has been held in the stylesheets since September by
test_a_hex_only_ever_defines_a_token, and the drawings were outside it. On
2026-11-01 the files under web/static/js named 54 colours of their own
(itinerary.js 25, network_graph.js 8, maps_common.js 6, and six more files)
and the county page's inline script 10, and three things a reader could see
followed from it:

  * /map's key drew a religious house as a vermilion square (`.dot-relig`,
    var(--accent)) over a map that painted every religious house purple
    (#8a5a9a), and an ordinary place as ink-blue over navy;
  * the itinerary's "All rolls" and "Close rolls" were one colour (#7a1f1f),
    so their legend boxes differed only by an 8% wash;
  * the "where government sat" doughnut used thirteen hues where R-02 allows
    two, and every map ring was #fff, which R-11 bans.

web/static/js/palette.js reads the tokens into window.RollsPalette, and it is
now the one script allowed to name a colour, as a fallback that must equal the
token it stands for. A script paints with what the palette hands it, so a
change of token moves every drawing with it.

Two lessons from the same pass are pinned here. The palette has to load
before any script that reads it: every script is deferred and runs in
document order, and /map loads maps_common.js in its head block, ahead of the
footer, where palette.js used to sit. And a count that reads one directory is
a count of one directory: the item's own figure, 54, missed the 10 in
dim_county.html because they are in a template, not a script file.

The same pass found two paints with no literal in any script. Eleven reign
hues reached the two charts on /kings from a table in web/constants.py, in
the data, so Python is scanned too. And a MapLibre heat layer that states no
`heatmap-color` is drawn in the library's own rainbow, which is how the
network map's density toggle came to run from royal blue through lime to
red: nothing names those colours, so what is asserted is that every heat
layer names its own.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
JS = REPO / "web" / "static" / "js"
TEMPLATES = REPO / "web" / "templates"
SITE_CSS = REPO / "web" / "static" / "css" / "site.css"
PALETTE = JS / "palette.js"

# A hex colour not part of an HTML entity (&#8212;), a colour function, or a
# named colour in quotes. Named colours were measured absent (0 in scripts and
# templates, 2026-11-02); the pattern is here so one cannot arrive unseen.
HEX = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b")
FUNC = re.compile(r"\b(?:rgba?|hsla?)\(")
NAMED = re.compile(r"[\"'](?:white|black)[\"']", re.I)
INLINE = re.compile(r"<script\b(?P<attrs>[^>]*)>(?P<body>.*?)</script>", re.S)
# In Python a bare `#` opens a comment, so ask for a quoted colour of any
# length or a six-digit one anywhere: a word like `#fix` is neither.
PY_HEX = re.compile(r"""["']#[0-9a-fA-F]{3,8}["']|(?<![\w&])#[0-9a-fA-F]{6}\b""")


def _code(js: str) -> str:
    """The script with its comments blanked, line numbers kept.

    A `//` comment starts at a line's beginning or after whitespace, so the
    `//` of a URL in a string (`https://`) is left alone."""
    js = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), js,
                flags=re.S)
    return re.sub(r"(^|\s)//[^\n]*", r"\1", js, flags=re.M)


def _colours(js: str):
    """Yield (line, literal) for each colour the code names."""
    code = _code(js)
    for pat in (HEX, FUNC, NAMED):
        for m in pat.finditer(code):
            yield code[: m.start()].count("\n") + 1, m.group(0)


def _scripts():
    """(label, source) for every script file and every inline script."""
    for path in sorted(JS.glob("*.js")):
        if path != PALETTE:
            yield path.name, path.read_text()
    for path in sorted(TEMPLATES.rglob("*.html")):
        text = path.read_text()
        for m in INLINE.finditer(text):
            attrs = m.group("attrs")
            if "src=" in attrs or "application/json" in attrs \
                    or "application/ld+json" in attrs:
                continue
            line = text[: m.start()].count("\n")
            yield f"{path.relative_to(TEMPLATES)}@{line + 1}", m.group("body")


def test_the_detector_finds_a_colour_and_ignores_what_is_not_one():
    """The positive control. A lint that matches nothing reports a pass."""
    found = [lit for _, lit in _colours(
        'a.paint = { "line-color": "#9a7b4f", "fill": "rgba(0,0,0,0)" };\n'
        'b.style.color = "white";\n')]
    assert found == ["#9a7b4f", "rgba(", '"white"'], found
    assert not list(_colours(
        '// was "#9a7b4f"\n/* and #fff */\n'
        'var u = "https://x.org/#top"; var e = "&#8212;";\n'
        'document.querySelector("#sat-toggle a.on");\n'))


def test_the_detector_is_not_reading_a_scriptless_tree():
    """The scan must see the drawings it guards, or it passes on nothing."""
    labels = [label for label, _ in _scripts()]
    for name in ("itinerary.js", "network_graph.js", "maps_common.js",
                 "map_page.js", "journey.js"):
        assert name in labels, name
    assert any(label.startswith("dim_county.html@") for label in labels), labels
    # Measured 2026-11-02: 18 script files and 6 inline scripts. A floor,
    # so adding a script does not fail the build; fewer means a reader lost.
    assert len(labels) >= 24, len(labels)


def test_no_script_names_a_colour_of_its_own():
    offenders = [f"{label}:{line}  {lit}"
                 for label, source in _scripts()
                 for line, lit in _colours(source)]
    assert not offenders, (
        "R-01: paint with window.RollsPalette (web/static/js/palette.js), "
        "which reads the tokens; these name a colour instead:\n  "
        + "\n  ".join(offenders))


def test_no_python_hands_a_drawing_a_colour():
    assert PY_HEX.search('REIGNS = [(1216, "Hen III", "#7C3AED")]')
    assert PY_HEX.search("style='fill:#7C3AED'")
    assert not PY_HEX.search("# fix the case\n#add a row\n")
    sources = [p for p in sorted((REPO / "web").rglob("*.py"))
               if "tests" not in p.parts]
    assert len(sources) >= 50, len(sources)  # measured 2026-11-02
    offenders = [f"{p.relative_to(REPO)}: {m.group(0)}" for p in sources
                 for m in PY_HEX.finditer(p.read_text())]
    assert not offenders, offenders


def _heat_layers(text: str):
    """The source of each heat layer: from its `type` to the next layer."""
    for m in re.finditer(r'type:\s*"heatmap"', text):
        rest = text[m.end():]
        stop = rest.find("addLayer")
        yield rest if stop < 0 else rest[:stop]


def test_every_heat_layer_names_its_own_colours():
    """A heat layer with no `heatmap-color` paints MapLibre's rainbow."""
    bare = list(_heat_layers('addLayer({ type: "heatmap", paint: {} });'))
    assert bare and "heatmap-color" not in bare[0]
    layers = [(p.name, body) for p in sorted(JS.glob("*.js"))
              for body in _heat_layers(p.read_text())]
    assert len(layers) >= 4, len(layers)    # measured 2026-11-02
    missing = [name for name, body in layers if "heatmap-color" not in body]
    assert not missing, missing


def _tokens() -> dict:
    root = re.search(r":root\s*\{(.*?)\n\}", SITE_CSS.read_text(), re.S).group(1)
    live = re.sub(r"/\*.*?\*/", "", root, flags=re.S)
    return {name: value.lower() for name, value in
            re.findall(r"(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\b", live)}


def test_every_fallback_in_the_palette_is_the_token_it_stands_for():
    """palette.js names a hex beside each token for a page whose stylesheet
    did not load. A fallback that drifts from its token is a second palette
    that only shows when something else has already gone wrong."""
    pairs = re.findall(r'tok\("(--[\w-]+)",\s*"(#[0-9a-fA-F]{3,8})"\)',
                       PALETTE.read_text())
    assert len(pairs) >= 8, pairs
    tokens = _tokens()
    wrong = [f"{name}: palette {hexv}, site.css {tokens.get(name)}"
             for name, hexv in pairs if tokens.get(name) != hexv.lower()]
    assert not wrong, wrong


def test_the_palette_loads_before_any_page_can_load_a_drawing():
    """Every script is deferred and deferred scripts run in document order,
    so the palette must come before the page's head block, where /map loads
    maps_common.js, and before every other script the base template loads."""
    base = (TEMPLATES / "base.html").read_text()
    pal = base.index("/static/js/palette.js")
    assert pal < base.index("{% block head %}")
    first_src = re.search(r'<script\b[^>]*\bsrc="([^"]+)"', base)
    assert first_src and "/static/js/palette.js" in first_src.group(1), \
        first_src and first_src.group(1)
    assert base.count("/static/js/palette.js") == 1
    for path in TEMPLATES.rglob("*.html"):
        if path.name != "base.html":
            assert "palette.js" not in path.read_text(), path.name
