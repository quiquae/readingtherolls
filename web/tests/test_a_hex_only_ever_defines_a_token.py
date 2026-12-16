"""R-01: a literal hex in a stylesheet is a defect.

A colour has to be written down somewhere, so the rule cannot be "no hex".
It is narrower than that: a hex may appear only where a token is DEFINED
(`--ink: #191512`), never where one is used (`color: #000`). A component
that names its own colour is invisible to the palette lints, which is how
every chart on the site went on drawing the retired gold long after the
site had left it.

The September audit (§14) measured 32 literal hex against a target of 0 and
read `site.css` only, saying so in Known gaps 2. `print.css` had ten, all in
rules: `#000`, `#333`, `#444`, `#666`, `#999`, `#fff`. Its intent was sound,
pure black on true white is right for paper, but it had five distinct greys
for four jobs and no way to state which was which. It now re-declares the
same token names inside its own `@media print` block, so print is a theme in
the one vocabulary rather than a second palette nobody can audit.

Comments are stripped before counting, for the reason given at length in
test_palette_is_tokens: the drafted dark token set is parked as a commented
block under the live tokens (§19, 2026-09-13), and a commented declaration
styles nothing. That is 17 of the hex a raw grep finds in `site.css`.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CSS = REPO / "web" / "static" / "css"

HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
DECL = re.compile(r"([-a-zA-Z][-a-zA-Z0-9]*)\s*:\s*([^;{}]*)")


def _strays(css: str):
    """Yield (line, property, value) for each hex used outside a token definition."""
    live = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for m in DECL.finditer(live):
        prop, value = m.group(1), m.group(2)
        if prop.startswith("--") or not HEX.search(value):
            continue
        yield live[: m.start()].count("\n") + 1, prop, value.strip()


def _token_hex_count(css: str) -> int:
    live = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return sum(len(HEX.findall(m.group(2)))
               for m in DECL.finditer(live) if m.group(1).startswith("--"))


def test_the_detector_tells_a_definition_from_a_use():
    """The positive control. A lint that matches nothing reports a pass."""
    assert not list(_strays(":root { --ink: #191512; }"))
    assert not list(_strays("/* .a { color: #ff0000; } */"))
    used = list(_strays(".badge { color: #ff0000; }"))
    assert used, "the lint no longer detects a literal hex in a rule"
    assert used[0][1] == "color"


def test_no_stylesheet_uses_a_hex_outside_a_token_definition():
    offenders = []
    for path in sorted(CSS.glob("*.css")):
        for line, prop, value in _strays(path.read_text()):
            offenders.append(f"{path.name}:{line}  {prop}: {value}")
    assert not offenders, (
        "R-01: these name a colour instead of referencing a token:\n  "
        + "\n  ".join(offenders)
    )


def test_both_stylesheets_define_their_palette_as_tokens():
    """A stylesheet with no token block is one that never got audited.

    Stated as a floor, not an exact count, so adding a token is not a
    failing build. Zero would mean the palette went back to being inline.
    """
    counts = {p.name: _token_hex_count(p.read_text())
              for p in sorted(CSS.glob("*.css"))}
    assert all(n > 0 for n in counts.values()), counts
