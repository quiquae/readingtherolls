"""The four rules that stopped the site scrolling sideways on a phone.

Measured 13 September 2026 with `scripts/narrow.py`, which drives Chrome at
320 and 375 CSS pixels. Nine page-and-width combinations scrolled sideways.
All nine are fixed, and these pin the fixes.

Static assertions, deliberately. The real check needs a browser and a
running server, so it lives in `scripts/narrow.py` and is run by hand after
a layout change. What a unit test can do cheaply is notice if one of these
four declarations is deleted, which is how the bugs would come back.

The measurement, worst first:

    entry      320  +154px    a citation that would not wrap
    entry      375   +98px    the same
    itinerary  320   +53px    a tooltip centred on an icon near the margin
    itinerary  375   +16px    the same
    search     320   +15px    a pager that would not wrap
    county     320   +15px    the same
    person     320   +14px    knock-on: an ancestor already too wide
    map        320    +2px    a search box that refused to shrink
    network    320    +2px    the same
"""
from __future__ import annotations

import pathlib
import re

CSS = (pathlib.Path(__file__).resolve().parents[2]
       / "web" / "static" / "css" / "site.css")


def _rule(name: str) -> str:
    """Every declaration that applies to this exact selector, joined.

    Collecting all of them, not the first match, because a selector appears
    in several rules and the first is rarely the interesting one: `.cite-code`
    is set once beside `.citation-text` for its place in the panel and again
    on its own for its overflow, and matching the first found only the place.
    Selector lists are split on commas so `.citation-text, .cite-code` counts
    as a declaration of `.cite-code` and `.cite-codeish` does not.
    """
    css = re.sub(r"/\*.*?\*/", "", CSS.read_text(), flags=re.S)
    found = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        selectors = [s.strip() for s in m.group(1).split(",")]
        if any(s == name or s.endswith(" " + name) for s in selectors):
            found.append(m.group(2))
    assert found, f"the rule {name} is gone"
    return " ".join(found)


def test_a_citation_wraps():
    """It ends in a URL, one unbreakable word, and it took the whole entry
    page 154px sideways with it."""
    assert "overflow-wrap" in _rule(".citation-text"), \
        "the citation no longer wraps, so the entry page scrolls sideways"


def test_the_code_formats_scroll_themselves_instead_of_the_page():
    """The other half of that pair. BibTeX, RIS and CSL-JSON must not be
    re-wrapped to be copied, so they get a scrollbar rather than a break."""
    assert "overflow-x: auto" in _rule(".cite-code"), \
        "the BibTeX panel now widens the page instead of scrolling itself"


def test_the_pager_wraps():
    assert "flex-wrap: wrap" in _rule(".pagination .page-numbers"), \
        "a pager that cannot wrap decides how narrow the site may be"


def test_the_search_box_may_shrink():
    """A flex item will not go below its content's minimum unless told."""
    assert "min-width: 0" in _rule(".mast-search"), \
        "the masthead search holds the page wider than a 320px screen"


def test_the_honeypot_is_clipped_not_flung_offscreen():
    """left:-9999px is still part of the scrollable area. Clipping hides it
    from a reader and a screen reader without moving the page."""
    body = _rule(".hp-field")
    assert "-9999px" not in body, \
        "the honeypot is off-screen again, which drags the page sideways"
    assert "clip-path" in body or "clip" in body, \
        "the honeypot is no longer clipped, so it may become visible"
