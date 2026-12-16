""""Show another" has to be able to show another.

The home page carried `<a href="/">Show another</a>` under the heading "A
random entry". The home page is cached at the edge for an hour
(s-maxage=3600), so following that link returned the same cached page with
the same entry on it. Measured on the live site: five fetches, one entry,
`cf-cache-status: HIT` every time. The one control on the site whose whole
job is to change something could not.

/random is the route that exists for this, and it already carries
`Cache-Control: no-store` with a comment in web/routes/entry.py saying
exactly why: the CDN rule caches redirects, and without it every reader
shares one "random" entry for an hour. The home page fell into the trap
its own codebase had already documented.

So the rule: a control offering a NEW one of something must point at a
path the caches cannot answer from. That is checkable, because the app
decides its own Cache-Control in one middleware.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"

# Link text that promises a change. Anything matching has to lead somewhere
# uncacheable, or the promise is empty.
PROMISES = re.compile(
    r"show another|another one|try another|surprise me|random", re.I)

# Paths the middleware serves `no-store`, plus the redirect routes: a
# response that is not 200 gets no-store, and /random is a 303.
UNCACHEABLE = ("/random",)


def _links(html: str):
    for m in re.finditer(r'<a\b[^>]*href="([^"]*)"[^>]*>(.*?)</a>', html,
                         re.S | re.I):
        yield m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()


@pytest.mark.parametrize("tpl", sorted(p.name for p in TEMPLATES.glob("*.html")))
def test_a_link_promising_another_goes_somewhere_uncacheable(tpl):
    offenders = []
    for href, text in _links((TEMPLATES / tpl).read_text()):
        if not PROMISES.search(text):
            continue
        if href.split("?")[0] not in UNCACHEABLE:
            offenders.append(f'"{text}" -> {href}')
    assert not offenders, (
        f"{tpl}: these offer a reader a different one but point at a path"
        " the edge caches, so the reader gets the same one back:\n  "
        + "\n  ".join(offenders))


def test_the_home_page_offers_the_uncacheable_route(client):
    """The artifact, not the template: what the rendered page actually
    tells a browser to fetch."""
    html = client.get("/").text
    if "Show another" not in html:
        pytest.skip("this corpus did not feature a random entry")
    hrefs = [h for h, t in _links(html) if PROMISES.search(t)]
    assert hrefs, "the control is present but is not a link"
    assert "/random" in hrefs, (
        f"'Show another' points at {hrefs}, not /random; on a page the edge"
        " holds for an hour that control does nothing")


def test_random_still_refuses_to_be_cached(client):
    """The property the fix depends on. If /random ever became cacheable
    the button would break again, silently, and only at the edge."""
    r = client.get("/random", follow_redirects=False)
    assert r.status_code in (303, 307, 302), r.status_code
    assert "no-store" in r.headers.get("cache-control", ""), (
        "/random is no longer no-store; the CDN caches redirects, so every"
        " reader would again share one random entry for an hour")
