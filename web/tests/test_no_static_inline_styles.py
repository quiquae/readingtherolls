"""The stylesheet is the only place a static rule lives (DESIGN-RULES §15).

An inline `style=` attribute is a rule that no lint can see, no theme can
override and no reader can find. Every one of them was removed from the
templates except a small residue that cannot live in a stylesheet at all:
a timebar segment's `left`, a lifebar segment's `width`, a coverage bar's
`flex`. Those are not styling decisions, they are a datum rendered as a
length, and there is one per row.

So the rule is not "no inline styles". It is:

  an inline style MUST be computed from data, and MUST declare nothing but
  the geometry properties below.

Anything static, and anything reaching for colour, type, border or spacing,
belongs in `site.css` where the rest of the system can be checked against it.

If a future case needs a property that is not here, the escape hatch is a
custom property set inline (`style="--seg-w: 40%"`) and consumed by a class
in the stylesheet: the rule stays visible, only the number comes from data.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPLATES = REPO / "web" / "templates"

# Properties whose value is a datum, not a design decision.
# `height` joined the set on 2026-09-17 with the cluster rail, whose ticks
# are one per year with the YEAR'S COUNT as their height -- the same kind of
# thing as a lifebar segment's `width` or a coverage bar's `flex`, which is a
# datum rendered as a length and cannot live in a stylesheet.
GEOMETRY = {"left", "width", "height", "opacity", "flex"}

STYLE_ATTR = re.compile(r'style="([^"]*)"')


def _inline_styles():
    """Yield (path, line number, attribute value) for every inline style."""
    for path in sorted(TEMPLATES.rglob("*.html")):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            for value in STYLE_ATTR.findall(line):
                yield path.relative_to(REPO), n, value


def test_no_static_inline_styles():
    """A hardcoded inline style is a rule hiding from the stylesheet."""
    static = [
        f"{p}:{n}  {v}"
        for p, n, v in _inline_styles()
        if "{{" not in v and "{%" not in v
    ]
    assert not static, (
        "inline styles with no data in them; move these to site.css:\n  "
        + "\n  ".join(static)
    )


def test_data_driven_inline_styles_are_geometry_only():
    """Even a computed inline style may only carry a length or an opacity."""
    offenders = []
    for p, n, value in _inline_styles():
        # Split on the declaration separator, ignoring ';' inside {{ ... }}.
        flat = re.sub(r"\{\{.*?\}\}", "", value)
        props = {d.split(":", 1)[0].strip() for d in flat.split(";") if ":" in d}
        stray = props - GEOMETRY
        if stray:
            offenders.append(f"{p}:{n}  {sorted(stray)} in {value!r}")
    assert not offenders, (
        "inline styles declaring something other than "
        f"{sorted(GEOMETRY)}:\n  " + "\n  ".join(offenders)
    )


def test_templates_carry_no_style_blocks():
    """A <style> block is a second stylesheet nobody lints."""
    found = [
        str(p.relative_to(REPO))
        for p in sorted(TEMPLATES.rglob("*.html"))
        if "<style" in p.read_text()
    ]
    assert not found, found
