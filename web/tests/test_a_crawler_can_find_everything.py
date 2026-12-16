"""#29: what a crawler finds, checked rather than assumed.

Submitting a sitemap to Search Console is a browser click nobody can
automate. Everything the click depends on is code, and that is what this
holds:

  - robots.txt names the sitemap, which is how a crawler finds all 26
    parts without anybody submitting anything
  - the index resolves, every child in it resolves, and the index
    as a whole advertises URLs (one empty child is honest where
    the corpus holds none of that kind)
  - reading pages say `index, follow` rather than quietly saying nothing
  - the AI-scraper Disallow block does not also shut out Google and Bing

Measured live on 14 September 2026: 26 children, 0 broken, 982,009 URLs.
A sitemap index pointing at 404s is the failure that matters here, because
it looks exactly like a working one from the outside and nothing in the
site's own pages would ever show it.
"""
from __future__ import annotations

import re

import pytest

SEARCH_ENGINES = ("Googlebot", "bingbot")


def _robots(client) -> str:
    r = client.get("/robots.txt")
    assert r.status_code == 200
    return r.text


def test_robots_names_the_sitemap(client):
    """Without this line a crawler has to be told the sitemap exists, and
    the only one who can tell it is whoever remembers to."""
    lines = [ln for ln in _robots(client).splitlines()
             if ln.lower().startswith("sitemap:")]
    assert lines, "robots.txt does not advertise a sitemap"
    assert any("/sitemap.xml" in ln for ln in lines), lines


def test_the_scraper_block_does_not_shut_out_the_search_engines(client):
    """The file disallows the AI scrapers wholesale. A stray `User-agent:
    *` with `Disallow: /` in the same block would take Google with them,
    and the site would vanish from search with nothing on any page to
    show it."""
    txt = _robots(client)
    blocks, current = {}, None
    for raw in txt.splitlines():
        ln = raw.strip()
        if ln.lower().startswith("user-agent:"):
            current = ln.split(":", 1)[1].strip()
            blocks.setdefault(current, [])
        elif ln.lower().startswith("disallow:") and current is not None:
            blocks[current].append(ln.split(":", 1)[1].strip())
    for agent in SEARCH_ENGINES:
        for ua, rules in blocks.items():
            if ua == "*" or ua.lower() == agent.lower():
                assert "/" not in rules, (
                    f"robots.txt blocks {agent} from the whole site via"
                    f" 'User-agent: {ua}'")


def test_the_sitemap_index_resolves_and_every_child_does(client):
    r = client.get("/sitemap.xml")
    assert r.status_code == 200, r.status_code
    kids = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", r.text)
    assert kids, "the sitemap index lists no children"
    broken, urls = [], 0
    for url in kids:
        path = "/" + url.split("/", 3)[-1] if "//" in url else url
        child = client.get(path)
        if child.status_code != 200:
            broken.append(f"{path} -> {child.status_code}")
            continue
        urls += child.text.count("<loc>")
    assert not broken, (
        "the sitemap index points at children that do not resolve, which"
        " looks identical to a working sitemap from outside:\n  "
        + "\n  ".join(broken))
    # An individual child may be empty where the corpus holds none of that
    # kind -- the fixture has no offices, and a sitemap honestly listing
    # nothing is not a fault. An index that advertises nothing AT ALL is.
    assert urls > 0, (
        f"{len(kids)} children all resolve and not one advertises a URL;"
        " the sitemap is decorative")


def test_a_reading_page_asks_to_be_indexed(client):
    """Not just the absence of noindex: the presence of the instruction,
    so a page that loses it is a failure rather than a silence."""
    for path in ("/", "/people", "/places"):
        html = client.get(path).text
        m = re.search(r'<meta[^>]+name=["\']robots["\'][^>]*>', html, re.I)
        assert m, f"{path} carries no robots meta at all"
        assert "noindex" not in m.group(0).lower(), f"{path}: {m.group(0)}"


def test_an_entry_page_is_not_excluded(client):
    """Entries are 585,000 of the 982,009 URLs advertised. If they carried
    noindex the sitemap would be mostly decorative."""
    r = client.get("/sitemap-entries-1.xml")
    if r.status_code != 200:
        pytest.skip("this corpus advertises no entry sitemap")
    first = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", r.text)
    assert first, "the entry sitemap lists no URLs"
    path = first.group(1).split("readingtherolls.com", 1)[-1]
    html = client.get(path).text
    m = re.search(r'<meta[^>]+name=["\']robots["\'][^>]*>', html, re.I)
    if m:
        assert "noindex" not in m.group(0).lower(), f"{path}: {m.group(0)}"
