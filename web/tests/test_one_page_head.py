"""Every page opens the same way, and says so in sentence case.

Measured 2026-11-01 in a browser over all 47 page types: the h1 had three sets
of margins. Thirty pages took `.page-head`'s; twelve took none, most from a
bare `<header>`, so on /document-types the first sentence stood against the
tabs; and five carried `.county2 h1 { margin: .1em 0 .12em }` and its copies,
off the spacing scale, each pasted in by the September port.

The kickers said "The record", "people · connections" and "the enrolled record
· entries" on neighbouring pages, in a face where small caps hide the
difference until the first letter of each is compared. R-87 asks for sentence
case on every heading, button and label.

The interpunct is §19's, 2026-09-09: "A comma. The interpunct survives only in
the kicker". That was logged and not held: 44 runs of template text still
carried one, and the owner's name for the shape, in `_macros.html`, is "super
ugly".
"""
import re
from html.parser import HTMLParser
from pathlib import Path

import jinja2
import pytest

REPO = Path(__file__).resolve().parents[2]
TEMPLATES = REPO / "web" / "templates"
JS = REPO / "web" / "static" / "js"


def _templates():
    return sorted(TEMPLATES.rglob("*.html"))


def _printed(source: str) -> str:
    """The template without its Jinja comments, tags and expressions, which is
    where this repository keeps its history and its quotations of the fault."""
    out = []
    for _line, kind, value in jinja2.Environment().lex(source):
        if kind == "data":
            out.append(value)
        elif kind == "variable_begin":
            out.append("\0")
    return "".join(out)


class _NotKicker(HTMLParser):
    """Text outside a kicker, a <title>, a script and a style."""

    SKIP = {"title", "script", "style"}
    VOID = {"meta", "link", "img", "input", "br", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open = []
        self.found = []

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            return
        cls = dict(attrs).get("class") or ""
        self.open.append(tag in self.SKIP or "kicker" in cls.split())

    def handle_endtag(self, tag):
        if tag not in self.VOID and self.open:
            self.open.pop()

    def handle_data(self, data):
        if not any(self.open):
            self.found.append(data)


def interpuncts(html: str) -> list:
    reader = _NotKicker()
    reader.feed(html)
    reader.close()
    return [t.strip()[:60] for t in reader.found if "·" in t]


def test_no_template_separates_a_list_with_an_interpunct():
    found = [f"{p.name}: {t!r}" for p in _templates()
             for t in interpuncts(_printed(p.read_text(encoding="utf-8")))]
    assert not found, "a comma (§19, 2026-09-09):\n  " + "\n  ".join(found)


def test_no_script_builds_a_line_with_an_interpunct():
    """desk.js SPLITS on one, to read a page's name off its <title>, and the
    title keeps it. A visible character in a script string is the fault."""
    found = []
    for path in sorted(JS.glob("*.js")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("//")[0]
            if re.search(r"·|\\u00b7", code) and ".split(" not in code:
                found.append(f"{path.name}:{n}  {line.strip()[:80]}")
    assert not found, found


def test_the_interpunct_reader_can_fail():
    assert interpuncts("<p>Lord of Lydel · Grant</p>")
    assert not interpuncts('<div class="kicker">People · connections</div><p>ok</p>')
    assert interpuncts('<div class="kicker">ok</div><p>a · b</p>')


@pytest.mark.parametrize("path", [p for p in _templates()
                                  if "<h1" in _printed(p.read_text(encoding="utf-8"))],
                         ids=lambda p: p.name)
def test_every_title_stands_in_the_page_head(path):
    source = _printed(path.read_text(encoding="utf-8"))
    before = source[:source.index("<h1")]
    head = before.rfind('class="page-head')
    shut = before.rfind("</header>")
    assert head != -1 and shut < head, (
        f"{path.name}: an h1 outside <header class=\"page-head\">, so it takes "
        "another page's margins")


def test_no_page_sets_its_own_title_margin():
    css = (TEMPLATES.parent / "static" / "css" / "site.css").read_text(encoding="utf-8")
    assert not re.search(r"\.[a-z]+2 h1\s*\{", css)


@pytest.mark.parametrize("cls", ["kicker", "figure-label", "lab"])
def test_labels_are_in_sentence_case(cls):
    """R-87. Only literal text is asked: a kicker that opens on an expression
    is printing a name or a status, and those carry their own case."""
    found = []
    for path in _templates():
        source = _printed(path.read_text(encoding="utf-8"))
        for m in re.finditer(r'<[a-z]+ [^>]*class="[^"]*\b' + cls + r'\b[^"]*"[^>]*>([a-z][^<]*)',
                             source):
            found.append(f"{path.name}: {m.group(1).strip()[:50]!r}")
    assert not found, found


def test_the_case_reader_can_fail():
    assert re.search(r'class="[^"]*\bkicker\b[^"]*"[^>]*>([a-z][^<]*)',
                     '<div class="kicker">people · connections</div>')
