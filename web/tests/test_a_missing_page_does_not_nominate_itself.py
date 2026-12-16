"""A page that is not there must not ask to be indexed as itself.

Every error response on this site carried the same head as a real page:
`<link rel="canonical" href="...the address that does not exist...">` and
`<meta name="robots" content="index, follow">`. So the site invited a crawler
to index each address it does not have, and nominated that address as the
canonical version of itself.

That is not hypothetical here. The register already records Search Console
holding 971,054 of this site's URLs as "Discovered - currently not indexed",
and the access log shows a standing crawl of rotating addresses, so the
supply of bad URLs is continuous.
"""
from __future__ import annotations

import re

import pytest

MISSING = [
    "/no-such-page-at-all",
    "/person/definitely-not-a-person",
    "/entry/nope-12345",
    "/family/not-a-family-key",
    "/place/nowhere-at-all",
]


@pytest.mark.parametrize("path", MISSING)
def test_a_missing_page_is_noindex_and_nominates_nothing(client, path):
    r = client.get(path)
    assert r.status_code == 404, f"{path} answered {r.status_code}"
    assert "noindex" in r.text, f"{path} does not say noindex"
    assert '<link rel="canonical"' not in r.text, (
        f"{path} nominates itself as canonical content")
    assert '<meta property="og:url"' not in r.text, (
        f"{path} offers an og:url for a page that is not there")


def test_a_bad_query_value_is_noindex_too(client):
    """The 400 handler renders the same template. A malformed parameter is a
    page that should not be indexed either, and a crawler will find them:
    every faceted list on this site takes query values."""
    r = client.get("/search?limit=not-a-number")
    if r.status_code not in (400, 422):
        pytest.skip(f"that address answered {r.status_code}, not a bad request")
    assert "noindex" in r.text
    assert '<link rel="canonical"' not in r.text


def test_a_real_page_still_nominates_itself(client):
    """The guard must not have turned the canonical off everywhere. This is
    the failure mode the register calls a fix that breaks its neighbour."""
    r = client.get("/")
    assert r.status_code == 200
    assert '<link rel="canonical"' in r.text
    assert re.search(r'content="index,\s*follow"', r.text), (
        "the home page should still invite indexing")
