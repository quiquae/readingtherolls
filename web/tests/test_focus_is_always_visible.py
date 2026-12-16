"""R-72: a keyboard user can always see where they are.

The stylesheet sets a proper ring once, `:focus-visible { outline: 3px
solid var(--link) }`, and two rules cancelled it: the coverage segments
replaced it with `filter: brightness(1.35)`, which is the same signal as
hover (so focus and hover became indistinguishable) and is not a
contrast-measurable indicator; the curate row relied on a class JavaScript
puts on the CURRENT row, which is not the focused one.

`outline: none` is allowed only where the same selector, or a
`:focus-visible` rule beside it, puts a visible indicator back.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CSS = REPO / "web" / "static" / "css" / "site.css"


def _rules(css: str):
    """(selector, body) for every rule, comments stripped."""
    body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return re.findall(r"([^{}]+)\{([^{}]*)\}", body)


def test_nothing_removes_the_focus_ring_without_replacing_it():
    css = CSS.read_text()
    rules = _rules(css)
    # selectors that put an outline back, anywhere in the file
    restores = {sel.strip() for sel, decl in rules
                if re.search(r"outline:\s*(?!none)[^;]+", decl)}
    offenders = []
    for sel, decl in rules:
        if not re.search(r"outline:\s*none", decl):
            continue
        selector = sel.strip()
        base = selector.split(":")[0].strip()
        # a ring restored on the same element's focus-visible state counts
        if any(r.startswith(base) and "focus-visible" in r and r != selector
               for r in restores):
            continue
        if "focus" not in selector:      # not a focus rule at all
            continue
        offenders.append(selector)
    assert not offenders, (
        "focus ring removed with nothing put back: " + "; ".join(offenders))


def test_the_one_ring_is_declared_and_is_visible():
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(), flags=re.S)
    m = re.search(r":focus-visible\s*\{([^}]*)\}", css)
    assert m, "no global :focus-visible rule"
    assert re.search(r"outline:\s*[23]px", m.group(1)), m.group(1)


def test_focus_is_not_signalled_by_brightness_alone():
    """A filter is not an indicator: it cannot be measured for contrast and
    it reads identically to hover."""
    offenders = []
    for sel, decl in _rules(CSS.read_text()):
        if "focus-visible" not in sel:
            continue
        has_ring = re.search(r"outline:\s*(?!none)[^;]+", decl)
        if "filter:" in decl and not has_ring:
            offenders.append(sel.strip())
    assert not offenders, offenders
