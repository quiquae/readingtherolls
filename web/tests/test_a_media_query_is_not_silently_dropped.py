"""A media condition may not contain a custom property, and other silent drops.

Found 13 September 2026. Two blocks in `site.css` opened with

    @media (max-width: var(--s-16)) {

A `var()` is not allowed in a media CONDITION. It parses as invalid and the
browser throws the entire block away without a word: no console error, no
visual glitch on a desktop, nothing a test that renders HTML would notice.
What those two blocks contained was the phone navigation (`.nav-toggle` and
the `.main-nav` dropdown) and the horizontal scroll treatment for narrow
tables. Neither had ever applied, on any phone, since the September port.

The pre-port stylesheet reads `52rem` in both places, so this was damage done
by the port's token substitution. It is the third instance of that damage:
`var(1.1)` and `var(--paper)-space` were the first two, and both were caught
by eye. This one was not, because a media query that never matches looks
exactly like a media query whose condition is not met.

The rule a browser follows: custom properties are substituted at computed-value
time, which is long after media conditions are evaluated. So a var() in a
condition can never work, no matter how it is written.
"""
from __future__ import annotations

import pathlib
import re

CSS_DIR = pathlib.Path(__file__).resolve().parents[2] / "web" / "static" / "css"

# the condition part of every @media rule, comments stripped first
MEDIA = re.compile(r"@media([^{]*)\{")


def _sheets():
    return sorted(CSS_DIR.glob("*.css"))


def _conditions(css: str):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [m.group(1).strip() for m in MEDIA.finditer(css)]


def test_no_media_condition_uses_a_custom_property():
    bad = []
    for sheet in _sheets():
        for cond in _conditions(sheet.read_text()):
            if "var(" in cond:
                bad.append(f"{sheet.name}: @media {cond}")
    assert not bad, (
        "a var() in a media condition is invalid, so the browser discards the "
        "WHOLE block and says nothing: " + "; ".join(bad))


def test_every_media_condition_names_a_real_unit():
    """The companion failure: a bare number where a length belongs.

    `max-width: 640` is invalid for the same reason and fails the same way.
    Only unitless values are rejected; keywords, ratios and feature queries
    such as `prefers-reduced-motion: reduce` or `(min-resolution: 2dppx)` are
    left alone.
    """
    bad = []
    for sheet in _sheets():
        for cond in _conditions(sheet.read_text()):
            for m in re.finditer(r"(min-width|max-width|width)\s*:\s*([^)]+)",
                                 cond):
                value = m.group(2).strip()
                if re.fullmatch(r"\d+(\.\d+)?", value):
                    bad.append(f"{sheet.name}: {m.group(1)}: {value}")
    assert not bad, (
        "a width in a media condition needs a unit, or the block is "
        "discarded: " + "; ".join(bad))


def test_no_var_is_handed_something_that_is_not_a_custom_property():
    """`var(ease-out)` is malformed, and malformed is not harmless.

    A var() takes a custom property name, which must begin with two hyphens.
    Given anything else the declaration is invalid at computed-value time and
    the browser drops it whole. `.reveal { animation: fadeUp 0.7s
    var(ease-out) both; }` therefore had no animation at all, silently, since
    the port. Found by grepping for this pattern after the media-query bug
    showed the damage was a class rather than an incident.
    """
    bad = []
    for sheet in _sheets():
        css = re.sub(r"/\*.*?\*/", "", sheet.read_text(), flags=re.S)
        for m in re.finditer(r"var\(\s*([^,)\s]+)", css):
            if not m.group(1).startswith("--"):
                bad.append(f"{sheet.name}: var({m.group(1)})")
    assert not bad, (
        "var() takes a custom property name; anything else invalidates the "
        "whole declaration: " + "; ".join(bad))


def test_every_custom_property_used_is_defined_somewhere():
    """The other half of the same failure: `var(--ease)` against a token the
    port dropped is just as dead as `var(ease-out)`, and looks correct."""
    css = "\n".join(re.sub(r"/\*.*?\*/", "", s.read_text(), flags=re.S)
                    for s in _sheets())
    defined = set(re.findall(r"(--[\w-]+)\s*:", css))
    used = set(re.findall(r"var\(\s*(--[\w-]+)", css))
    # a var() with a fallback still renders, so those are not failures
    with_fallback = set(re.findall(r"var\(\s*(--[\w-]+)\s*,", css))
    missing = sorted(used - defined - with_fallback)
    assert not missing, (
        "these custom properties are used but never defined, so every "
        "declaration using them is dropped: " + ", ".join(missing))


def test_the_phone_navigation_block_still_applies():
    """The specific casualty, named, so it cannot quietly go again.

    `.nav-toggle` is `display: none` at full width and is turned back on
    inside this block. If the block is dropped, the only way into the
    navigation on a phone is dropped with it.
    """
    css = (CSS_DIR / "site.css").read_text()
    css_nc = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    blocks = [m for m in re.finditer(r"@media([^{]*)\{", css_nc)]
    holder = None
    at = css_nc.find(".nav-toggle { display: inline-flex")
    if at == -1:
        at = css_nc.find(".nav-toggle {\n    display: inline-flex")
    assert at != -1, "the phone navigation rule for .nav-toggle is gone"
    for m in blocks:
        if m.end() < at:
            holder = m.group(1).strip()
    assert holder and "var(" not in holder, (
        f"the phone navigation sits in an unusable media condition: {holder!r}")
