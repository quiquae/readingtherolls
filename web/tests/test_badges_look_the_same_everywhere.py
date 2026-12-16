"""A badge is self-contained: every inheritable text property is pinned.

"when we have the same tag (eg. uncertain reading) it should LOOK THE SAME
across the entire website. NO font changes" (owner, 2026-08-16). Contexts
kept leaking into badges (uppercased lists, `*` child selectors); the .badge
rule now pins family, size, weight, style, transform, caps and spacing, and
this test fails the moment any of those pins is dropped.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PINS = ("font-family", "font-size", "font-weight", "font-style",
        "letter-spacing", "text-transform", "font-variant-caps",
        "line-height", "white-space")


def test_the_badge_rule_pins_every_inheritable_text_property():
    css = (REPO / "web" / "static" / "css" / "site.css").read_text()
    m = re.search(r"\.badge[^{]*\{([^}]*)\}", css)
    assert m, "no .badge rule"
    body = m.group(1)
    missing = [p for p in PINS if p + ":" not in body]
    assert not missing, f"badge no longer pins: {missing}"
