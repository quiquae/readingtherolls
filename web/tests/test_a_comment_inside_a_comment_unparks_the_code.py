"""A `/*` written inside a comment does not nest: its `*/` ends the outer one.

The dark palette is parked under the live tokens, commented out, with a note
listing what has to be measured before it ships. On 2026-09-23 I added a
second note INSIDE that block, to tell whoever ships it that the visited link
needs a luminance step. CSS comments do not nest, so my `*/` closed the
parking comment where it stood, and everything after it -- the six evidence
colours of the dark palette -- went live for every reader on a light screen.

`test_palette_is_tokens` caught it, but only because the values it pins
happened to be among the un-parked lines. A note added two lines later would
have un-parked layout rules instead and nothing would have said a word. This
checks the shape of the fault rather than one of its consequences.
"""
from __future__ import annotations

import pathlib

CSS = pathlib.Path(__file__).resolve().parents[1] / "static" / "css" / "site.css"


def _comment_spans(text: str):
    """Every (start, end) a browser reads as comment, scanning left to right.

    `/*` opens ONLY when outside a comment; `*/` always closes. That
    asymmetry is the whole bug, and counting the two tokens cannot see it:
    a nested note contributes one of each and leaves the totals untouched.
    """
    spans, i, start = [], 0, None
    while i < len(text):
        if start is None and text.startswith("/*", i):
            start = i
            i += 2
            continue
        if start is not None and text.startswith("*/", i):
            spans.append((start, i + 2))
            start = None
            i += 2
            continue
        i += 1
    if start is not None:
        spans.append((start, len(text)))
    return spans


def test_no_comment_is_opened_inside_another_comment():
    text = CSS.read_text()
    offenders = []
    for start, end in _comment_spans(text):
        inner = text.find("/*", start + 2)
        if start + 2 <= inner < end:
            line = text.count("\n", 0, inner) + 1
            offenders.append((line, text[inner:inner + 60].replace("\n", " ")))
    assert not offenders, (
        "a comment is opened inside a comment, so its */ will end the outer "
        "one early and whatever followed becomes live CSS: "
        + "; ".join(f"line {n}: {s!r}" for n, s in offenders))


def test_the_parked_dark_palette_is_entirely_parked():
    """Every line of the dark block stays inside one comment, from the
    @media down to the brace that closes it."""
    text = CSS.read_text()
    spans = _comment_spans(text)
    start = text.index("@media (prefers-color-scheme: dark)")
    # the block's own closing brace: the tokens sit in one nested :root
    end = text.index("\n}", text.index("--evidence-uncertain-bg", start)) + 2
    holding = [(a, b) for a, b in spans if a < start and b >= end]
    assert holding, (
        "the parked dark palette is not wholly inside one comment, so part "
        "of it is live CSS on every light screen")


def test_the_stylesheet_does_not_end_mid_comment():
    text = CSS.read_text()
    spans = _comment_spans(text)
    assert not spans or spans[-1][1] <= len(text), "unreachable"
    opens = [a for a, b in spans if b == len(text) and not text.rstrip().endswith("*/")]
    assert not opens, (
        f"the stylesheet ends inside a comment opened at character {opens[0]}, "
        "so everything after it was silently dropped")
