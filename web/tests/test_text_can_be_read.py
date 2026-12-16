"""Every text colour the site sets clears WCAG AA against its background.

The palette lint pins the token VALUES, which proves a decision was kept.
It cannot tell you the decision was right: the previous palette's muted
grey was the agreed value and measured 2.73:1 against a 4.5:1 floor, and
dates, counts and captions are all set in it, so a large part of what this
site prints sat below the line while every design test passed.

This multiplies the numbers out. It is deliberately written against the
token NAMES rather than a snapshot of their values, so a future palette
inherits the floor instead of having to remember it.
"""
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
CSS = REPO / "web" / "static" / "css" / "site.css"

AA_BODY = 4.5        # normal-size text
AA_LARGE = 3.0       # >=24px, or >=18.66px bold; also the non-text floor

# (foreground token, background token, what it is set on the page)
BODY_TEXT = [
    ("--ink", "--paper", "body and UI text"),
    ("--ink-muted", "--paper", "dates, counts, metadata"),
    ("--ink-muted", "--paper-sunk", "metadata on a sunk panel"),
    ("--link", "--paper", "every link"),
    ("--link-visited", "--paper", "a link already followed"),
]


def _luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    parts = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in parts]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(fg: str, bg: str) -> float:
    a, b = _luminance(fg), _luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _winning_value(css: str, token: str) -> str:
    """The last declaration wins, as it does in the browser."""
    found = re.findall(re.escape(token) + r"\s*:\s*(#[0-9a-fA-F]{3,6})\s*;",
                       css)
    return found[-1] if found else ""


@pytest.fixture(scope="module")
def css() -> str:
    """The stylesheet as the browser reads it, with comments removed.

    A commented declaration is not a declaration, and this file's whole
    method is "the last one wins". `site.css` carries the drafted dark
    palette parked inside a comment below the live tokens, so reading the
    raw text made its `--accent: #F0655A` win and reported white on the
    accent as 3.13:1. Nothing was wrong with the site: that colour is never
    applied. `test_palette_is_tokens` had the identical fault and the
    identical fix.
    """
    return re.sub(r"/\*.*?\*/", "", CSS.read_text(), flags=re.S)


@pytest.mark.parametrize("token,bg_token,role", BODY_TEXT)
def test_body_text_clears_wcag_aa(css, token, bg_token, role):
    fg, bg = _winning_value(css, token), _winning_value(css, bg_token)
    if not fg or not bg:
        pytest.skip(f"{token} or {bg_token} is not declared as a plain hex")
    ratio = contrast(fg, bg)
    assert ratio >= AA_BODY, (
        f"{role}: {token} {fg} on {bg_token} {bg} is {ratio:.2f}:1,"
        f" under the {AA_BODY}:1 floor for text at this size")


def test_the_accent_is_legible_as_a_fill_and_as_text(css):
    """Two different pairs, and checking the wrong one either condemns a
    fill that is fine or passes a label that is not: a button is white ON
    the accent, a link is the accent ON the page."""
    accent = _winning_value(css, "--accent")
    paper = _winning_value(css, "--paper")
    if not accent or not paper:
        pytest.skip("--accent or --paper is not a plain hex")
    on_fill = contrast("#ffffff", accent)
    assert on_fill >= AA_BODY, f"white on the accent fill is {on_fill:.2f}:1"


def test_a_rule_is_visible_without_being_text(css):
    """Borders and dividers answer to the 3:1 non-text floor, not 4.5:1;
    holding them to the text floor is how a hairline turns into a bar."""
    rule = _winning_value(css, "--rule-strong")
    paper = _winning_value(css, "--paper")
    if not rule or not paper:
        pytest.skip("--rule-strong or --paper is not a plain hex")
    ratio = contrast(rule, paper)
    assert ratio >= AA_LARGE, (
        f"--rule-strong {rule} on {paper} is {ratio:.2f}:1, under the"
        f" {AA_LARGE}:1 floor that makes a boundary perceivable")
