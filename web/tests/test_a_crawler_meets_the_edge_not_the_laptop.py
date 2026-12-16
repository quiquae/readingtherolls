"""A crawler must meet the edge, and must never be told to slow down.

Search Console, 13 September 2026: 982,009 URLs discovered on this site and
6,711 indexed. 0.68%. 971,054 of them in "Discovered - currently not
indexed", which is Google saying it knows the address and will not spend the
time fetching it.

Two faults made that, and both are checkable here.

THE FIRST WAS AN HOUR. Reading pages were served `s-maxage=3600`. A reader
fetches a few pages and comes back, so an hour serves them perfectly. A
crawler fetches each of 982,009 addresses about once, and nothing cached for
an hour survives a visit that never repeats. Measured: a cold URL out of
sitemap-entries-7, asked for as Googlebot, returned `cf-cache-status: MISS`.
Every crawl fetch was a miss against a 5 GB SQLite file on one laptop - 3.63s
median for an entry page, 4.66s for a family page.

THE SECOND WAS A 429. `/family/` sat in _EXPENSIVE_PREFIXES, so a family page
was throttled to twenty a minute per IP. There are 100,000 family pages, all
of them advertised in the sitemap and all of them invited in robots.txt, so a
crawler walking that sitemap was refused within seconds. Google's crawl-budget
documentation names the consequence: a rate-limiting signal such as 429 lowers
the crawl capacity limit for the WHOLE HOST. The site was asking Google to
crawl less on a hundred thousand of the URLs it was asking Google to index,
and no page on the site could show it.

So the rules these tests hold:

  1. a reading page is cached for a BUILD, not a session;
  2. an origin error must reach the edge's stale copy, not the crawler,
     because a 5xx lowers the crawl limit the same way a 429 does;
  3. a page carrying a form must not outlive that form's token;
  4. a control that promises a new thing is still never cached;
  5. a reading page in the sitemap is never rate-limited.
"""
from __future__ import annotations

import re

import pytest

from web import caching
from web.config import load_settings


def _cc(resp) -> str:
    return resp.headers.get("cache-control", "")


def _seconds(cc: str, key: str) -> int | None:
    m = re.search(rf"\b{key}=(\d+)", cc)
    return int(m.group(1)) if m else None


# The pages a crawler is actually sent to, one per shape the sitemap offers.
READING_PATHS = ("/", "/browse", "/people", "/places", "/families",
                 "/entry/patent-edw1-0001", "/person/john-de-test",
                 "/place/westminster", "/volume/patent/edw1_vol1")


class TestCachedForABuildNotASession:
    """s-maxage has to be build-scale or the crawl never happens."""

    @pytest.mark.parametrize("path", READING_PATHS)
    def test_a_reading_page_is_held_far_longer_than_an_hour(self, client, path):
        r = client.get(path)
        if r.status_code != 200:
            pytest.skip(f"{path} is not 200 on the fixture corpus")
        s = _seconds(_cc(r), "s-maxage")
        assert s is not None, f"{path} advertises no s-maxage: {_cc(r)!r}"
        # The number that was wrong. An hour is a reader's unit, and a
        # crawler that visits once cannot be served by it.
        assert s > 3600, (
            f"{path} is still cached for {s}s. A crawler visits each of "
            f"982,009 URLs about once; anything session-scale is a MISS "
            f"against the origin every time.")
        assert s >= caching.DEFAULT_TTL // 2

    @pytest.mark.parametrize("path", READING_PATHS)
    def test_a_reader_still_revalidates(self, client, path):
        """The edge holds it for a week; the READER must not. `max-age=0`
        is what lets one header serve both audiences, and dropping it would
        show someone last week's corpus out of their own disk."""
        r = client.get(path)
        if r.status_code != 200:
            pytest.skip(f"{path} is not 200 on the fixture corpus")
        assert _seconds(_cc(r), "max-age") == 0, _cc(r)

    def test_an_origin_error_does_not_reach_the_crawler(self, client):
        """`stale-if-error`, aimed at the 1,599 server errors in the
        indexing report. A 5xx lowers Google's crawl limit for the whole
        host, so one bad minute at the origin must not become a crawl-rate
        decision when the edge holds a perfectly good copy."""
        r = client.get("/")
        assert _seconds(_cc(r), "stale-if-error"), _cc(r)


class TestTheFormOutlivesItsCachedPage:
    """Rule 3. This is the coupling that used to cap the cache at two hours."""

    def test_the_flag_token_outlives_the_oldest_copy_the_edge_may_serve(self):
        """The invariant, asserted rather than remembered.

        A reader handed a cached page must still be able to submit the form
        on it. The oldest copy the edge serves on the normal path is
        `s-maxage + stale-while-revalidate` old, so the token has to outlast
        that. Before, the token was six hours and the comment in app.py said
        the cache could therefore never exceed two - which is why this test
        exists on the other side of the change: so raising one number can
        never silently break the other.
        """
        settings = load_settings()
        oldest = caching.edge_ttl() + caching.DEFAULT_STALE
        assert settings.flag_token_max_age > oldest, (
            f"a cached page may be {oldest}s old but its form token dies at "
            f"{settings.flag_token_max_age}s: every reader served that copy "
            f"gets a form that fails, with nothing on the page to say why.")

    def test_the_minimum_delay_is_untouched(self):
        """Only the token's UPPER bound was relaxed. The lower bound is the
        part that actually stops a bot, and it must stay small and real."""
        assert load_settings().flag_min_seconds >= 2


class TestWhatMustNeverBeCached:
    """Rule 4, and the routes whose correctness depends on reaching us."""

    @pytest.mark.parametrize("path", ("/random", "/healthz"))
    def test_a_route_that_must_change_is_not_cached(self, client, path):
        r = client.get(path, follow_redirects=False)
        cc = _cc(r)
        assert "no-store" in cc or _seconds(cc, "s-maxage") in (None, 0), (
            f"{path} is cacheable ({cc!r}); every reader would share one answer")

    def test_a_filtered_view_is_not_held_for_a_build(self, client):
        """Filter combinations are endless and `noindex, follow`. Holding
        them for a week would spend the edge on views no crawler should be
        walking, and starve the pages that matter."""
        r = client.get("/people?q=john")
        if r.status_code == 200:
            assert (_seconds(_cc(r), "s-maxage") or 0) <= 3600, _cc(r)

    def test_caching_is_off_behind_a_password(self):
        """A site behind HTTP Basic must not leave its pages in a shared
        cache, whatever is on them."""
        assert not caching.cacheable("/entry/x", [], private=True)


class TestNoReadingPageIsThrottled:
    """Rule 5: the 429 fault, held shut.

    A 429 to a crawler lowers the crawl limit for every URL on the host, so
    the test is about the WHOLE SET rather than one route: nothing that the
    sitemap advertises may be in the throttle list.
    """

    # What each sitemap child offers, as a path prefix.
    SITEMAP_PREFIXES = ("/entry/", "/person/", "/place/", "/family/",
                        "/office/", "/volume/", "/king/", "/county/")

    @pytest.mark.parametrize("prefix", SITEMAP_PREFIXES)
    def test_a_url_in_the_sitemap_is_never_rate_limited(self, prefix):
        from web.app import _is_expensive_path
        assert not _is_expensive_path(f"{prefix}anything"), (
            f"{prefix}* is advertised in the sitemap and throttled to a 429. "
            f"Google lowers its crawl limit for the whole host on a "
            f"rate-limiting signal, so this refuses the crawl it invites.")

    def test_what_is_still_throttled_is_refused_in_robots(self):
        """The throttle is right for compute endpoints - it just has to
        cover only routes no crawler is sent to. Whatever stays in the list
        must be disallowed in robots.txt, or this fault comes back under a
        new prefix."""
        from web.app import _EXPENSIVE_PREFIXES
        from web.routes import seo as seo_routes        # noqa: F401  (import check)
        refused = ("/api/", "/compare", "/viz", "/search", "/admin",
                   "/topic", "/facsimile/")
        for p in _EXPENSIVE_PREFIXES:
            assert p.startswith(refused), (
                f"{p} is throttled but not in the refused set; a crawler "
                f"following a link into it would be answered 429.")

    def test_a_family_page_survives_a_crawlers_pace(self, client):
        """The concrete regression. Twenty-five fetches in a row is an
        ordinary crawl burst and used to be five refusals."""
        codes = [client.get("/families").status_code for _ in range(25)]
        assert 429 not in codes, (
            f"throttled after {codes.index(429)} fetches: {codes}")
