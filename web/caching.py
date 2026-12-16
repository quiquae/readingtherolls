"""How long the edge may hold a page, and which pages it may hold at all.

WHY THIS EXISTS. Search Console reports 982,009 URLs discovered here and
6,711 indexed: 0.68%. 971,054 of them sit in "Discovered - currently not
indexed", which is Google saying it knows the address and has decided not
to spend the time fetching it. Google documents what moves that decision:

    "If the site responds consistently and its response times (including
    latency and Time-to-First-Byte) remain stable or improve, the limit
    goes up. If the site slows down or responds with server errors (5xx
    HTTP status codes) or rate-limiting signals (such as HTTP 429), the
    limit goes down."

Measured here as Googlebot, sampling the sitemap: entry pages 3.63s median
TTFB, family pages 4.66s (6.26s at the top of the sample). Those two are
70% of the sitemap.

The edge was already caching, and it was not helping, for a reason worth
stating because it looks solved from the outside: the rule was
`s-maxage=3600`. A READER fetches a handful of pages and comes back, so an
hour serves them. A CRAWLER fetches each of 982,009 addresses about once,
and no hour-long cache can survive a visit that never repeats. Pulling a
cold URL out of sitemap-entries-7 and asking for it as Googlebot returned
`cf-cache-status: MISS` - every crawl fetch was a miss against the origin.
An hour of cache protects the readers and nobody else.

So the TTL here is build-scale rather than session-scale.

WHY SEVEN DAYS AND NOT THIRTY. A corpus swap cannot change a page's URL -
that is the point of the URL - so nothing in a request tells the edge that
the answer went stale. The honest options are a long TTL plus a purge on
deploy, or a TTL short enough to heal itself. This takes the second: seven
days is 168 times the hour it replaces, and a deploy whose purge step was
forgotten is wrong for a week rather than forever. Set PAGE_EDGE_TTL to
raise it once a purge is wired into the deploy.

`stale-if-error` is the other half, and it is aimed straight at the 1,599
server errors in the indexing report. Without it, one bad minute at the
origin hands Google a 5xx and Google lowers its crawl limit for the whole
host. With it, the edge answers from what it already has and the error
never becomes a crawl-rate decision.

WHAT THIS COSTS. A cached page carries the CSP nonce it was built with, so
every reader served that copy shares one nonce. That was already true of
the hour-long rule; this lengthens the window rather than opening it. The
nonce still does its job - there is no user-submitted content on these
pages for an attacker to inject script into - but the durable fix is
hashes, or a nonce minted per build rather than per request, and that is a
CSP change and not a caching one. Noted here so it is not discovered later.
"""
from __future__ import annotations

import os

# Pages that are a pure function of the corpus file. Every one of these is
# regenerated wholesale when the database is replaced and cannot differ
# between two readers asking at the same moment.
_READING_PREFIXES = (
    "/entry/", "/person/", "/place/", "/family/", "/volume/", "/king/",
    "/county/", "/office/", "/tag/", "/people/", "/places/", "/families/",
    # The glossary is WRITTEN rather than generated, which makes it the most
    # static thing on the site, not the least: it changes when somebody
    # edits a sentence, and the counts beside it change only when the corpus
    # is rebuilt. Both are build-scale events.
    "/glossary/",
    # A year is a slice of the corpus: it changes when the corpus does.
    "/year/",
    # A record series: a written description over counted evidence.
    "/series/",
)

# Whole-page addresses, not prefixes: the indexes, the apparatus and the
# written pages. Listed exactly so a new route is opted IN deliberately
# rather than inheriting a week of caching by accident.
_READING_EXACT = frozenset((
    "/", "/browse", "/people", "/places", "/families", "/counties",
    "/kings", "/titles", "/document-types", "/coverage", "/map",
    "/itinerary", "/network", "/viz", "/about", "/help", "/cite",
    "/privacy", "/glossary", "/years",
))

# Never cached, and each for its own reason:
#   /random      must answer differently every time; that is the whole route
#   /search      a query endpoint with no bottom, and robots.txt refuses it
#   /topic       the same view of /search under another name
#   /compare     combinatorial, and refused in robots.txt
#   /api/        programs, with their own cache story
#   /admin       never public, never cached
#   /report /flag  carry a signed form token per render
#   /healthz     the host's liveness check must reach the origin
#   /facsimile/  an image proxy that sets its own long immutable headers
#   /aalt        the owner's private AALT reader: AALT's images, password only
_NEVER = (
    "/random", "/search", "/topic", "/compare", "/api/", "/admin",
    "/report", "/flag", "/healthz", "/facsimile/", "/static/", "/aalt",
)

# `page` is the one query key that addresses other content rather than
# another view of the same content (web/seo.py states that rule for
# canonicals; this keeps the two agreeing). Everything else - a filter, a
# sort, a merge preview - is `noindex, follow` and endless, and caching it
# would spend the edge on combinations no crawler should be walking.
_CACHEABLE_QUERY_KEYS = frozenset(("page",))

DEFAULT_TTL = 604800            # 7 days: a build, not a session
# Kept SHORT on purpose. Its job is to spare one reader the latency of a
# revalidation, not to extend the life of the copy, and every second here is
# a second a served page may be older than its TTL - which the report form's
# signed timestamp has to outlive (see config.flag_token_max_age).
DEFAULT_STALE = 86400           # 1 day
# Kept LONG on purpose, and aimed at the 1,599 server errors in the indexing
# report. A stale page is strictly better than a 5xx here: Google lowers its
# crawl limit for the whole host on server errors, so an origin having a bad
# minute would otherwise cost the site crawl rate on every other URL.
DEFAULT_ERROR_GRACE = 604800    # 7 days


def edge_ttl() -> int:
    """Seconds the edge may serve a reading page. 0 disables the whole
    mechanism, which is what a deploy wanting the old behaviour sets."""
    try:
        return max(0, int(os.environ.get("PAGE_EDGE_TTL", DEFAULT_TTL)))
    except ValueError:
        return DEFAULT_TTL


def is_reading_page(path: str) -> bool:
    """Is this address a page whose content the corpus alone decides?"""
    if path.startswith(_NEVER):
        return False
    if path in _READING_EXACT:
        return True
    return path.startswith(_READING_PREFIXES)


def plain(query_keys) -> bool:
    """An address with no query key but `page`: the page itself, not a view
    of it. The edge holds these for a build (`cacheable`) and the origin
    keeps slots for them when busy (web/app.py `shed_rather_than_queue`)."""
    return all(k in _CACHEABLE_QUERY_KEYS for k in query_keys)


def cacheable(path: str, query_keys=(), *, private: bool = False) -> bool:
    """Whether a 200 HTML GET at `path` may be held by the edge.

    `private` is the demo-password posture: a site behind HTTP Basic must
    not have its pages sitting in a shared cache, whatever they contain.
    """
    if private or not edge_ttl():
        return False
    if not is_reading_page(path):
        return False
    return plain(query_keys)


def cache_control(ttl: int | None = None) -> str:
    """The header itself.

    `max-age=0` deliberately: a READER revalidates on every visit and is
    never shown last week's corpus from their own disk, while the edge -
    which is the only client a crawl budget cares about - keeps it for
    `s-maxage`. The two audiences want opposite things and this is the one
    header that can give both.
    """
    t = edge_ttl() if ttl is None else ttl
    return (f"public, max-age=0, s-maxage={t}, "
            f"stale-while-revalidate={DEFAULT_STALE}, "
            f"stale-if-error={DEFAULT_ERROR_GRACE}")


def no_store() -> str:
    """For the pages that must always be asked of the origin.

    MEASURE WITH A GET. `web/app.py` excludes any non-GET from the caching
    policy, so `curl -I` -- which sends HEAD -- gets `no-store` for every page
    on the site and reads as though edge caching were switched off. It is not;
    it is the exclusion working. Use `curl -sD - -o /dev/null <url>`.
    Diagnosed and undiagnosed again 2026-09-22, an hour apart."""
    return "no-store"
