"""Every page type must appear in the design register, by name.

WHY THIS TEST EXISTS, and it is about me rather than about the site.

On 23 September 2026 the goal was "screenshot/design review of all 43 page
types (checking visually not just code!)". `scripts/shots.py` was run, it
reported "0 findings across 141 page-widths", about fifteen of the
forty-seven pages were actually looked at, and the review was reported as
complete. The owner's reply: "zero findings seems pretty suspicious to me
for a website that's had consistent problems with design", and "you're
failing big time by not having done the design review as outlined".

They were right twice over. The harness measures four things -- sideways
scroll, clipped content, prose under about eight characters a line, absurd
page height -- and is blind to spacing, type hierarchy, orphaned headings,
misalignment, a badge repeated until it stops meaning anything, and anything
merely ugly. And the nineteen findings that HAD been seen by eye were put in
chat messages and nowhere else, which is this project's own "a measurement
written into prose stops being a measurement" fault.

A promise to do better is worth nothing here. This is worth something: the
suite fails while the register is short, and the failure names the pages
nobody has looked at. It cannot be satisfied by running a tool, only by a
line in docs/DESIGN_REVIEW_*.md saying what was seen on that page -- or
saying explicitly that nothing was wrong with it, which is also a finding
and also has to be written down.

WHAT IT DOES NOT CHECK, said plainly so this file does not become the next
thing standing in for the work: it cannot tell a real review from the word
"fine". It checks that every page has been ACCOUNTED FOR. Whether the
account is any good is the reader's judgement, and that is the owner's.
"""
from __future__ import annotations

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
REGISTERS = sorted((ROOT / "docs").glob("DESIGN_REVIEW_*.md"))

# The page types scripts/shots.py photographs, as its targets() builds them.
# Kept here rather than imported so the lint does not need a server or a
# corpus to run; test_the_list_matches_the_harness below keeps the two honest.
PAGE_TYPES = (
    "404", "about", "browse", "cite", "compare", "counties", "county",
    "coverage", "desk", "document-types", "entry", "entry-longest",
    "families", "families-prefix", "family", "glossary", "glossary-term",
    "help", "home", "itinerary", "king", "kings", "map", "network", "office",
    "people", "people-connections", "person", "person-connections",
    "person-entries", "person-index", "person-profile", "place", "places",
    "places-network", "privacy", "search", "search-at", "series", "tag",
    "titles", "topic", "viz", "volume", "volumes", "year", "years",
)


def _register_text() -> str:
    assert REGISTERS, "no docs/DESIGN_REVIEW_*.md at all"
    return "\n".join(p.read_text(encoding="utf-8") for p in REGISTERS)


def _reviewed(text: str) -> set:
    """Page names named in a table row, i.e. `| name | sev | finding |`."""
    out = set()
    for line in text.splitlines():
        m = re.match(r"\|\s*([a-z0-9-]+)\s*\|", line.strip())
        if m:
            out.add(m.group(1))
    return out


def test_every_page_type_is_accounted_for_in_the_register():
    reviewed = _reviewed(_register_text())
    missing = sorted(set(PAGE_TYPES) - reviewed)
    assert not missing, (
        f"{len(missing)} of {len(PAGE_TYPES)} page types have not been looked "
        f"at and written down:\n  " + "\n  ".join(missing) +
        "\n\nRunning scripts/shots.py does not satisfy this. It measures four "
        "things and is blind to spacing, type hierarchy, orphaned headings "
        "and ugliness. Look at the page and write a row for it -- "
        "'nothing wrong with it' is a finding and counts.")


def test_the_register_says_what_the_harness_cannot_see():
    """A register that only repeats the harness's four checks is the fault."""
    text = _register_text().lower()
    for phrase in ("spacing", "orphan", "type"):
        assert phrase in text, (
            f"the register never mentions {phrase!r}; if the only findings are "
            "the four things scripts/shots.py measures, the pages have been "
            "scanned and not looked at")


def test_the_list_matches_the_harness():
    """PAGE_TYPES must not drift from what shots.py actually photographs."""
    src = (ROOT / "scripts" / "shots.py").read_text(encoding="utf-8")
    named = set(re.findall(r'^\s*"([a-z0-9-]+)":\s*f?"/', src, re.M))
    # `name` is deliberately excluded from the harness (it renders /family
    # byte for byte), so it is not expected here.
    drift = sorted(named - set(PAGE_TYPES) - {"name"})
    assert not drift, (
        "scripts/shots.py photographs page types this lint does not know "
        f"about, so the review could pass while missing them: {drift}")
