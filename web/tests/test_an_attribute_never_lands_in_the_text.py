"""A closing bracket typed one word too early puts an attribute on the page.

Removing an inline style is a two-part edit: drop the attribute, add the
class. Done in a hurry it produces

    <div> class="chart-box"<canvas id="county-chart"></canvas></div>

which is valid enough that Jinja renders it, the suite stays green, and the
reader gets a bare div with the words `class="chart-box"` printed above the
chart. Seven of these shipped into the working tree in one pass and only one
of them failed a test, because that test happened to match on the attribute
that had been removed. Nothing was watching the markup itself.

So this watches the markup itself: after a tag closes, the text that follows
must be text. Attribute syntax there means a bracket in the wrong place.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TEMPLATES = REPO / "web" / "templates"

# Jinja is stripped first: `{{ 'a=' ~ b }}` is not markup.
JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", re.S)
STRAY_ATTR = re.compile(r">\s*([a-zA-Z-]+=[\"'])")

# The exact shape of the bug, kept as a positive control. A lint that matches
# nothing reports a pass whether or not it still works.
BROKEN = '<div> class="chart-box"<canvas id="c"></canvas></div>'


def _stray_attributes(src):
    """Yield (line number, matched text) for attribute syntax in text content."""
    flat = JINJA.sub(" ", src)
    for m in STRAY_ATTR.finditer(flat):
        yield flat[: m.start()].count("\n") + 1, m.group(1)


def test_the_detector_catches_the_bug_it_is_here_for():
    assert list(_stray_attributes(BROKEN)), "the lint no longer detects anything"
    assert not list(_stray_attributes('<div class="chart-box"><canvas></canvas></div>'))


def test_no_template_prints_an_attribute_as_text():
    offenders = []
    for path in sorted(TEMPLATES.rglob("*.html")):
        for line, text in _stray_attributes(path.read_text()):
            offenders.append(f"{path.relative_to(REPO)}:{line}  {text}")
    assert not offenders, (
        "a '>' is one word too early; the attribute will print on the page:\n  "
        + "\n  ".join(offenders)
    )
