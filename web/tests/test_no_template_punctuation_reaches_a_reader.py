"""A reader must never be shown the punctuation of a template.

On 1 November 2026 the owner spotted a literal `{` printed on /about,
/coverage and /help: one stray brace alone on a line in each of three
templates. All three came in with the redesign of 2 September (2f4fa54b,
44248938), so every reader of those pages saw it for sixty days, and 1,321
web tests passed the whole time. No check read what a page says as words: the
lint tests read CSS, the rendered tests look for what SHOULD be on a page, and
a brace is neither markup nor a missing thing.

Two readings, because each sees what the other cannot:

  THE TEMPLATE, through Jinja's own lexer, so every branch is read whether or
  not the fixture corpus happens to render it. A brace inside `{{ ... }}` or
  `{% ... %}` is template syntax and never reaches this reader; one in the
  text around them is printed.

  THE RENDERED PAGE, because an expression can print a brace no lexer sees.

A brace in a `<script>` or `<style>` is code, and a brace in `<code>` is the
site quoting an address (`GET /api/entry/{slug}` on /about) on purpose, so
those four elements are not words. Everything else is.

Corpus text is deliberately NOT asked here. OCR can read a `{` off a page and
that is a reading, not a fault (decision 1); the fixture corpus holds no such
reading, and `scripts.houserules` takes quoted text out before it asks the
same question of the real pages.
"""
import re
from html.parser import HTMLParser
from pathlib import Path

import jinja2

REPO = Path(__file__).resolve().parents[2]
TEMPLATES = REPO / "web" / "templates"

# What only a template can have left behind.
PUNCTUATION = re.compile(r"[{}]|%\}|-->")

# Pages whose words are the site's own, so anything here is ours. Every one
# of the three that carried a brace is on the list.
OUR_PAGES = ("/", "/about", "/coverage", "/help", "/cite", "/privacy",
             "/browse", "/people", "/places", "/families", "/kings",
             "/glossary", "/desk", "/map", "/viz", "/no-such-page")


class _Words(HTMLParser):
    """Text a reader is shown, with the line it starts on."""

    NOT_WORDS = {"script", "style", "code", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.inside = 0
        self.found = []

    def handle_starttag(self, tag, attrs):
        if tag in self.NOT_WORDS:
            self.inside += 1

    def handle_endtag(self, tag):
        if tag in self.NOT_WORDS and self.inside:
            self.inside -= 1

    def handle_data(self, data):
        if not self.inside and data.strip():
            self.found.append((self.getpos()[0], data))


def words_of(html: str) -> list:
    """(line, text) for everything `html` prints."""
    reader = _Words()
    reader.feed(html)
    reader.close()
    return reader.found


def template_words(source: str) -> list:
    """(line, text) for what a template prints around its own syntax.

    `env.lex` yields the raw token stream, so a `data` token is exactly the
    text Jinja would copy to the page. An expression stands as a NUL: dropped
    outright, `<a href="{{ url }}">` becomes `<a href="">` and that is fine,
    but `{{ a }}{` would read as a brace at the start of a line and `{{ a }} }`
    as nothing odd, and the two must read alike."""
    out = []
    for _line, kind, value in jinja2.Environment().lex(source):
        if kind == "data":
            out.append(value)
        elif kind == "variable_begin":
            out.append("\0")
    return words_of("".join(out))


def stray(words: list) -> list:
    return [(n, t.strip()[:80]) for n, t in words if PUNCTUATION.search(t)]


def _templates():
    return sorted(TEMPLATES.rglob("*.html"))


def test_no_template_prints_its_own_punctuation():
    found = []
    chars = 0
    for path in _templates():
        words = template_words(path.read_text(encoding="utf-8"))
        chars += sum(len(t) for _, t in words)
        found += [f"{path.name}:{n}  {t!r}" for n, t in stray(words)]
    assert not found, ("printed to every reader; a brace outside {{ }} is "
                       "text:\n  " + "\n  ".join(found))
    # A reader that has stopped reading finds nothing, and that reads as a
    # pass. Measured 2026-11-01: 52 templates, 97,157 characters.
    assert len(_templates()) >= 50 and chars >= 80_000, (len(_templates()), chars)


def test_no_page_prints_template_punctuation(client):
    chars = 0
    for path in OUR_PAGES:
        r = client.get(path)
        assert r.status_code in (200, 404), (path, r.status_code)
        words = words_of(r.text)
        chars += sum(len(t) for _, t in words)
        assert not stray(words), (path, stray(words))
    assert chars >= 8_000, chars


# The reader has to be able to fail. Each of these is a shape it must catch or
# a shape it must leave alone, and the first is the fault as it shipped.

def test_the_brace_as_it_shipped_is_caught():
    shipped = "{% block content %}\n<p>Prose.</p>\n{\n<h2>Next</h2>\n{% endblock %}\n"
    assert [t for _, t in stray(template_words(shipped))] == ["{"]


def test_a_closing_brace_after_an_expression_is_caught():
    assert stray(template_words("<p>{{ count }}}</p>"))


def test_a_comment_left_open_is_caught():
    assert stray(template_words("<p>Prose. --></p>"))


def test_template_syntax_is_not_a_stray_brace():
    good = ('{% if x %}<a href="{{ url }}" data-q=\'{"a": 1}\'>{{ name }}</a>'
            "{% endif %}{# a note { #}")
    assert not stray(template_words(good))


def test_code_scripts_and_styles_are_not_words():
    good = ("<style>p { color: red; }</style><script>if (a) { b(); }</script>"
            "<code>GET /api/entry/{slug}</code><pre>{}</pre>")
    assert not stray(template_words(good))


def test_words_after_a_code_element_are_read_again():
    assert stray(words_of("<code>{slug}</code><p>after {</p>"))
