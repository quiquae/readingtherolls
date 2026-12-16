"""The narrow-screen table shade must survive every later rule.

WHAT HAPPENED. `web/static/css/site.css` paints a shaded right edge on any
table that scrolls sideways on a phone, and says so in its own comment: "the
table scrolls sideways instead, with the right edge shaded so it is clear
there is more of it". Measured 2026-09-22, the rightmost 24px of /people at
390px was flat paper, 252 252 252. The shade had never rendered, on any page,
at any width, since the day it was written.

THREE RULES ERASED IT, all by writing `background:` where they meant
`background-color:`. The shorthand resets EVERY background property it does
not mention, including background-image:

    .data-table { ... background: var(--paper); ... }
    .peoplelist2 .data-table { background: var(--paper-sunk); ... }   (x5)
    .data-table, .peoplelist2 .data-table, table { background: transparent; }

The first outranks `table` on specificity (0,1,0 against 0,0,1) whatever the
order. The third names `table` itself and sits after the media query, so it
would have won even alone -- correcting the other two changed nothing, which
is how it was found.

WHY A TEST AND NOT A LOOK. The damage is invisible in the stylesheet: each
of those rules is correct in isolation and none of them mentions the shade.
It is invisible on the page too, because a table that cannot be seen to
scroll looks exactly like a table that ends there. The only visible symptom
was in the pixels.

So: a selector that can match a table may not use the `background` shorthand.
Writing `background-color` costs nothing and says what was meant.
"""
from __future__ import annotations

import pathlib
import re

CSS = (pathlib.Path(__file__).resolve().parents[2]
       / "web" / "static" / "css" / "site.css")

# Selectors that reach a table element. A rule that sets `background:` on one
# of these is the fault; a rule that sets it on a CELL or a ROW is not, since
# the shade is painted on the table box itself.
REACHES_A_TABLE = re.compile(r"(^|[\s,>+~])(table|\.data-table|\.fam-table|"
                             r"\.help-table)\s*(,|\{|$)")
SHORTHAND = re.compile(r"(?:^|[;{])\s*background\s*:", re.M)


def _rules(css: str):
    """(selector, body) for every rule, comments stripped."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        yield m.group(1).strip(), m.group(2)


def test_no_shorthand_background_on_anything_that_is_a_table():
    css = CSS.read_text(encoding="utf-8")
    bad = []
    for selector, body in _rules(css):
        if not SHORTHAND.search(body):
            continue
        for part in selector.split(","):
            part = part.strip()
            if not part or part.startswith("@"):
                continue
            # the LAST simple selector is what the rule applies to
            last = part.split()[-1] if part.split() else part
            if last in ("table", ".data-table", ".fam-table", ".help-table") \
                    or last.startswith("table."):
                bad.append(f"{part} {{ {body.strip()[:70]} }}")
                break
    assert not bad, (
        "`background:` is a shorthand and erases the narrow-screen scroll "
        "shade painted on `table`. Write `background-color:`:\n  "
        + "\n  ".join(bad))


def test_the_shade_is_still_declared():
    """The rule the test above protects has to exist to be worth protecting.

    LOOKS FOR THE INK, NOT FOR A GRADIENT. This asserted the literal string
    "background-image: linear-gradient(to left", which was wrong twice over.
    It broke on 2026-09-25 when the declaration gained a second layer and the
    first gradient moved to the next line -- the shade was still there and the
    test said it was gone. And it would have PASSED on the cover layer alone,
    `linear-gradient(to left, var(--paper), var(--paper))`, which is paper on
    paper: the shade could have been deleted outright and this would not have
    noticed. So it looks for the darkened ink that IS the shade.
    """
    css = CSS.read_text(encoding="utf-8")
    # `[^;]{0,200}` rather than a balanced-paren match: `color-mix(in srgb,
    # var(--ink) 24%, transparent)` nests a `)` inside `var(--ink)`, and the
    # obvious `[^)]*` stops there. What matters is that a left-going gradient
    # somewhere in the same declaration is painted in INK.
    shade = re.search(r"linear-gradient\(\s*to left[^;]{0,200}--ink", css, re.S)
    assert shade, (
        "the horizontal-scroll shade is gone from site.css: no "
        "`linear-gradient(to left, color-mix(... --ink ...), transparent)` "
        "remains. If it was removed on purpose, this test and its sibling go "
        "with it")
