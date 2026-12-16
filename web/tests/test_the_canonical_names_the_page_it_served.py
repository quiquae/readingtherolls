"""A page number in a canonical must be a page the route actually served.

Two faults, one rule. A route that paginates CLAMPS what it was asked for to
the range that exists, so /people?page=99999 answers with the last page; the
canonical used to be built from the query string instead, so that answer
called ?page=99999 its own original, and so did ?page=100000, without end.
And 26 of the site's 46 page types do not paginate at all (the home page,
/about, /privacy, /help, /cite, /map, /browse, /counties, /glossary, /kings,
/years and the rest) yet accepted ?page=N just as happily and minted a
self-canonical address for each one. Measured 2026-09-23 against the served
corpus with `scripts/shots.py states`: 52 findings over 26 page types, on a
site whose indexing rate is 0.68%.

So the canonical takes its page ONLY from the route (`ctx["page"]`, read in
web/context.py). This holds every page here to the consequence, at whatever
size the fixture corpus happens to be: a page that offers a pager must name
the page it is on, and a page that offers none must name no page at all.
"""
from __future__ import annotations

import re

import pytest

# Bare index and profile addresses. A path the fixture corpus does not have
# is skipped rather than asserted, so this file does not quietly become a
# test of what is in conftest.
PATHS = [
    "/people", "/families", "/places", "/counties", "/glossary",
    "/document-types", "/titles", "/kings", "/years", "/browse",
    "/search?q=grant", "/person/1", "/place/westminster",
]

ASKED = ["2", "99999", "-1", "abc"]


def _path_and_page(html: str) -> tuple[str, int]:
    """The canonical's path, and the page number it claims (1 when bare)."""
    href = re.search(r'rel="canonical" href="([^"]*)"', html).group(1)
    tail = href.split("://", 1)[-1]
    tail = tail[tail.index("/"):] if "/" in tail else "/"
    if "?" not in tail:
        return tail, 1
    path, qs = tail.split("?", 1)
    m = re.search(r"(?:^|&)page=(\d+)", qs)
    return path, int(m.group(1)) if m else 1


def _served_page(html: str) -> int | None:
    """The page the body says it is on, or None when it offers no pager."""
    m = re.search(r"page ([\d,]+) of ([\d,]+)", html)
    if m:
        return int(m.group(1).replace(",", ""))
    if re.search(r'rel="next"|rel="prev"', html):
        return None      # a pager with no spoken page number: nothing to check
    return 0             # no pager at all


@pytest.mark.parametrize("path", PATHS)
def test_the_canonical_names_the_page_the_body_is_on(client, path):
    sep = "&" if "?" in path else "?"
    bare = client.get(path)
    if bare.status_code != 200:
        pytest.skip(f"{path} is not in the fixture corpus")

    for asked in ASKED:
        url = f"{path}{sep}page={asked}"
        r = client.get(url)
        # Refusing a value outright is a fair answer (/search validates its
        # own params and returns 400), but it must be the site's page and not
        # a machine's: FastAPI's default int_parsing JSON used to reach the
        # browser on every route typing `page: int`.
        if r.status_code in (400, 404):
            assert "text/html" in r.headers.get("content-type", ""), (
                f"{url} answered {r.status_code} as "
                f"{r.headers.get('content-type')}, not as a page")
            assert "Reading the Rolls" in r.text, f"{url} is not a site page"
            continue
        assert r.status_code == 200, f"{url} answered {r.status_code}"
        canon_path, canon_page = _path_and_page(r.text)
        assert canon_path == path.split("?")[0], (
            f"{url} canonicalises to another path, {canon_path}")

        says = _served_page(r.text)
        if says is None:
            continue
        if says == 0:
            assert canon_page == 1, (
                f"{path} offers no pager, so ?page={asked} must not mint "
                f"a new address; it named page {canon_page}")
        else:
            assert canon_page == says, (
                f"{url} shows page {says} and calls itself page {canon_page}")


@pytest.mark.parametrize("path", PATHS)
def test_a_page_past_the_end_is_the_last_page_not_an_empty_one(client, path):
    """Asking past the end lands on the last page that exists, never on a
    blank list under a heading that still counts the whole set."""
    sep = "&" if "?" in path else "?"
    first = client.get(path)
    if first.status_code != 200:
        pytest.skip(f"{path} is not in the fixture corpus")
    m = re.search(r"page [\d,]+ of ([\d,]+)", first.text)
    if not m:
        pytest.skip(f"{path} does not paginate in the fixture corpus")
    last = int(m.group(1).replace(",", ""))

    far = client.get(f"{path}{sep}page=99999")
    assert far.status_code == 200
    shown = re.search(r"page ([\d,]+) of ([\d,]+)", far.text)
    assert shown, f"{path}?page=99999 lost its pager"
    assert int(shown.group(1).replace(",", "")) == last, (
        f"{path}?page=99999 says it is on page {shown.group(1)} of {last}")
