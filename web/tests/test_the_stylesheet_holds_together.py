"""No prose outside a comment in the stylesheet.

On 11 August the lifetime bar stopped being a bar. Nothing in a template
changed and no test failed: a paragraph was added to the comment above
`.lifebar` AFTER that comment had already been closed, so twelve lines of
English became a selector, the CSS parser swallowed the rule that followed as
part of it, and `.lifebar { position: relative }` was silently discarded. Its
segments then positioned themselves against `main`, which is the next
positioned ancestor, and drew as full-page-height stripes.

The comments in this project are long and deliberately so, which is exactly
why this is worth a test: the more prose a stylesheet carries, the likelier
one line of it lands outside a comment, and a browser will never say so.
"""
import pathlib
import re

CSS = pathlib.Path(__file__).resolve().parents[2] / "web" / "static" / "css" / "site.css"


def _top_level_preludes(css: str):
    """Every selector list in the file, as the parser would read it."""
    stripped = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    depth, buf, out = 0, [], []
    for ch in stripped:
        if ch == "{":
            if depth == 0:
                out.append(" ".join("".join(buf).split()))
                buf = []
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                buf = []
        elif depth == 0:
            buf.append(ch)
    return out


def test_no_sentence_is_being_read_as_a_selector():
    prose = [p for p in _top_level_preludes(CSS.read_text())
             # A selector has no sentences in it: no full stop followed by a
             # space, no exclamation or question mark, and no bare English
             # article. Attribute selectors carry quotes and colons, so those
             # are not evidence and are not looked for.
             if re.search(r"\.\s|[!?]|\bthe\b", p)]
    assert not prose, (
        f"{len(prose)} run(s) of prose are being parsed as selectors, and "
        f"each one eats the rule after it: {prose[:2]}")


def test_the_lifetime_bar_still_gets_its_own_positioning():
    """The specific casualty, named. Every mark inside the bar is absolutely
    positioned, so without this the bar is not a container and they escape
    it."""
    css = CSS.read_text()
    m = re.search(r"(?<![\w-])\.lifebar\s*\{([^}]*position\s*:\s*relative[^}]*)\}",
                  css)
    assert m, "the lifetime bar is not a positioned container"
    # and the rule must not be sitting behind a broken comment
    before = css[:m.start()]
    assert before.count("/*") == before.count("*/"), \
        "the .lifebar rule is inside an unclosed comment"
