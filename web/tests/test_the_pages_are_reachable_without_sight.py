"""The WCAG basics that need no browser, on the pages a reader actually uses.

DESIGN-RULES section 10 says WCAG 2.1 AA is the floor. Nothing tested the
static half of it, so these do: one h1 per page, no skipped heading level,
an alt on every image, an accessible name on every form control, a lang on
the document, and no link whose text is invisible to a screen reader.

The browser half (320px, phone width, 200% zoom, focus visibility) lives in
`scripts/narrow.py` and `scripts/zoom.py`, because it needs a real renderer.
These are the checks a parser can make, and they are the ones that regress
quietly: a new template with a second h1 or an unlabelled filter breaks
nothing visible.

Written against the test fixture, so it runs in the normal suite.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

PAGES = [
    "/", "/search?q=order", "/browse", "/people", "/places", "/counties",
    "/kings", "/help", "/about", "/cite", "/coverage",
]

SELF_CLOSING = {"img", "input", "br", "hr", "meta", "link", "source"}


class Page(HTMLParser):
    """Just enough of the document to ask the questions below."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.headings: list[tuple[int, str]] = []
        self.images: list[dict] = []
        self.controls: list[dict] = []
        self.links: list[dict] = []
        self.lang: str | None = None
        self.labels_for: set[str] = set()
        self._stack: list[str] = []
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang")
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.headings.append((int(tag[1]), ""))
            self._text = []
        if tag == "img":
            self.images.append(a)
        if tag in ("input", "select", "textarea"):
            # A control WRAPPED in a label is named by it, with no `for` and
            # no id. That is valid HTML and valid WCAG, and checking only
            # `for=` reported the whole-word checkbox and six map-overlay
            # toggles as unnamed when every one of them sits inside its
            # label.
            self.controls.append(
                dict(a, _tag=tag, _in_label="label" in self._stack))
        if tag == "label" and a.get("for"):
            self.labels_for.add(a["for"])
        if tag == "a":
            self.links.append(dict(a, _text="", _has_img_alt=False))
            self._text = []
        if tag not in SELF_CLOSING:
            self._stack.append(tag)
        if tag == "img" and self._stack and self._stack[-1] == "a" \
                and self.links:
            self.links[-1]["_has_img_alt"] = bool((a.get("alt") or "").strip())

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6") and self.headings:
            level, _ = self.headings[-1]
            self.headings[-1] = (level, "".join(self._text).strip()[:60])
            self._text = []
        if tag == "a" and self.links:
            self.links[-1]["_text"] = "".join(self._text).strip()
            self._text = []
        while self._stack:
            popped = self._stack.pop()
            if popped == tag:
                break

    def handle_data(self, data):
        self._text.append(data)


def _parse(html: str) -> Page:
    p = Page()
    p.feed(html)
    return p


def _named(control: dict, labels_for: set[str]) -> bool:
    """Does this control have something a screen reader can announce?"""
    if control.get("type") in ("hidden", "submit", "reset", "button", "image"):
        return True          # a submit carries its own value as its name
    if control.get("_in_label"):
        return True          # named by the label it sits inside
    for key in ("aria-label", "aria-labelledby", "title", "placeholder"):
        if (control.get(key) or "").strip():
            return True
    cid = control.get("id")
    return bool(cid and cid in labels_for)


def test_every_page_declares_its_language(client):
    """WCAG 3.1.1. Without it a screen reader guesses, and guesses wrong on
    a page full of Latin place names."""
    bad = []
    for path in PAGES:
        r = client.get(path)
        if r.status_code != 200:
            continue
        if not _parse(r.text).lang:
            bad.append(path)
    assert not bad, f"no lang on the html element: {bad}"


def test_each_page_has_exactly_one_h1(client):
    """The h1 is the page's name. Two of them is two answers to "where am
    I", and none leaves the question unanswered."""
    wrong = {}
    for path in PAGES:
        r = client.get(path)
        if r.status_code != 200:
            continue
        n = sum(1 for level, _ in _parse(r.text).headings if level == 1)
        if n != 1:
            wrong[path] = n
    assert not wrong, f"pages whose h1 count is not 1: {wrong}"


def test_no_heading_level_is_skipped(client):
    """WCAG 1.3.1. Headings are the document outline a screen-reader user
    navigates by, and a jump from h2 to h4 reads as a missing section."""
    bad = {}
    for path in PAGES:
        r = client.get(path)
        if r.status_code != 200:
            continue
        levels = [lv for lv, _ in _parse(r.text).headings]
        for prev, nxt in zip(levels, levels[1:]):
            if nxt > prev + 1:
                bad.setdefault(path, []).append(f"h{prev} then h{nxt}")
    assert not bad, f"skipped heading levels: {bad}"


def test_every_image_carries_an_alt_attribute(client):
    """WCAG 1.1.1. An empty alt is correct for decoration; a MISSING one
    makes a screen reader read the file name out."""
    bad = {}
    for path in PAGES:
        r = client.get(path)
        if r.status_code != 200:
            continue
        for img in _parse(r.text).images:
            if "alt" not in img:
                bad.setdefault(path, []).append(img.get("src", "?")[:60])
    assert not bad, f"images with no alt attribute at all: {bad}"


def test_every_form_control_has_an_accessible_name(client):
    """WCAG 1.3.1 and 4.1.2. An unlabelled input is announced as "edit
    text", which is no help on a page of six filters."""
    bad = {}
    for path in PAGES:
        r = client.get(path)
        if r.status_code != 200:
            continue
        page = _parse(r.text)
        for c in page.controls:
            if not _named(c, page.labels_for):
                bad.setdefault(path, []).append(
                    f"{c['_tag']}[name={c.get('name', '?')}]")
    assert not bad, f"form controls with no accessible name: {bad}"


def test_no_link_is_announced_as_nothing(client):
    """WCAG 2.4.4. A link whose whole content is an icon, with no alt and no
    aria-label, is read out as its URL."""
    bad = {}
    for path in PAGES:
        r = client.get(path)
        if r.status_code != 200:
            continue
        for a in _parse(r.text).links:
            if not a.get("href"):
                continue
            text = re.sub(r"\s+", " ", a["_text"]).strip()
            named = (text or a["_has_img_alt"]
                     or (a.get("aria-label") or "").strip()
                     or (a.get("title") or "").strip())
            if not named:
                bad.setdefault(path, []).append(a["href"][:60])
    assert not bad, f"links with nothing to announce: {bad}"
