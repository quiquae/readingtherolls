"""A HEAD must answer like the GET it shadows, on every route.

WHAT HAPPENED. Measured 2026-09-22: `curl -I http://127.0.0.1:8010/` returned
405 Method Not Allowed, and so did every other one of the 83 routes --
/about, /browse, /robots.txt, /sitemap.xml, /healthz. Starlette's own Route
adds HEAD to any route declaring GET; FastAPI's APIRoute does not, and this
app is built on FastAPI.

WHY IT SURVIVED SO LONG. The edge hides it. Cloudflare answers a HEAD out of
its own cache, so the public address returned 200 while the origin behind it
returned 405 -- the fault was only visible on a path the edge never caches,
and /healthz is the one route deliberately marked no-store.

WHAT IT COSTS. Link checkers, uptime monitors and unfurlers ask with HEAD, as
does the `cf-cache-status` spot check in this project's own deploy notes. A
crawler that probes with HEAD before fetching reads 405 as gone.

THE TWO HALVES, both asserted here because fixing one alone is worse than
fixing neither:

  THE ROUTE answers, and answers with no body but the content-length a GET
  would have reported. That is what RFC 9110 asks for and it is the only
  reason to send a HEAD at all.

  THE CACHE HEADER agrees with the GET's. It did not: the caching middleware
  tested `request.method != "GET"` and gave every HEAD `no-store`, so
  `curl -I` described a page that is held for a week as one that is never
  held. That discrepancy nearly had edge caching reported as broken on this
  project.
"""
from __future__ import annotations

import pytest

# The routes worth asking about: the front door, the two biggest indexes, the
# two files crawlers fetch before anything else, and the liveness check that
# is the one page the edge never caches.
PATHS = ("/", "/about", "/browse", "/robots.txt", "/sitemap.xml", "/healthz")


@pytest.mark.parametrize("path", PATHS)
def test_head_is_not_refused(client, path):
    r = client.head(path)
    assert r.status_code != 405, (
        f"HEAD {path} is Method Not Allowed. FastAPI does not add HEAD to a "
        "GET route; web/app.py widens every route's methods at the end of "
        "create_app.")
    assert r.status_code == client.get(path).status_code


@pytest.mark.parametrize("path", PATHS)
def test_head_reports_the_length_of_the_get_without_sending_it(client, path):
    """No body, and the length a GET would have returned.

    ASKED OF A PAGE THAT ANSWERS THE SAME WAY TWICE, and stability is
    decided on the BYTES. The home page carries a randomly chosen sample
    entry and a fresh CSP nonce, so a HEAD and a GET of it legitimately
    differ; comparing them is meaningless there and the check has to know
    which kind of page it is looking at.

    Two earlier versions of this got that wrong. The first compared HEAD /
    against GET / outright and failed by fourteen bytes, blaming the app for
    being right. The second inferred stability from two GETs having the same
    LENGTH -- and a page whose random entry changes can easily produce two
    different bodies of identical length, so it passed most runs and failed
    one in some. Equal length is not sameness. Identical bytes are, and a
    per-request nonce guarantees the varying pages never look identical, so
    this branches the same way every time.

    ASKED WITHOUT COMPRESSION, deliberately. Since the origin started
    gzipping (2026-09-22) a compressed response is chunked and carries no
    content-length at all -- which is what nginx does too, and is fine -- so
    this check quietly skipped six of its eight cases the day that landed.
    A guarantee that skips itself is not a guarantee. `identity` asks for
    the form where a length exists, and test_head_survives_compression below
    covers the other form.
    """
    plain = {"Accept-Encoding": "identity"}
    h = client.head(path, headers=plain)
    assert h.content == b"", f"HEAD {path} sent a body of {len(h.content)}"
    a, b = client.get(path, headers=plain), client.get(path, headers=plain)
    if "content-length" not in a.headers:
        pytest.skip(f"{path} is sent without a content-length")
    if a.content != b.content:
        assert h.headers.get("content-length"), (
            f"{path} renders differently each time, so its length cannot be "
            "compared; a HEAD must still report one")
        return
    assert h.headers.get("content-length") == a.headers["content-length"], (
        f"HEAD {path} promises {h.headers.get('content-length')} bytes "
        f"and a GET returns {a.headers['content-length']}; a HEAD exists "
        "to be asked that question instead of fetching the page")


@pytest.mark.parametrize("path", PATHS)
def test_head_describes_the_same_freshness_as_get(client, path):
    h, g = client.head(path), client.get(path)
    assert h.headers.get("cache-control") == g.headers.get("cache-control"), (
        f"HEAD {path} says cache-control={h.headers.get('cache-control')!r} "
        f"and GET says {g.headers.get('cache-control')!r}. They are the same "
        "resource with the same freshness, and `curl -I` is how this project "
        "checks it.")


def test_every_get_route_takes_head():
    """Not a sample: the widening is over app.routes, so assert it there."""
    from web.app import app
    missing = sorted(
        getattr(r, "path", str(r))
        for r in app.routes
        if getattr(r, "methods", None)
        and "GET" in r.methods and "HEAD" not in r.methods)
    assert not missing, (
        f"{len(missing)} GET routes refuse HEAD: {missing[:8]}")


@pytest.mark.parametrize("path", PATHS)
def test_head_survives_compression(client, path):
    """The gzipped form: still 200, still no body, and it says it is gzipped.

    The origin compresses since 2026-09-22 and a compressed response has no
    content-length, so the sibling check above asks for `identity`. This is
    the other half, so neither form goes unwatched: a HEAD that 500s or
    leaks a body only when the client offers gzip would otherwise be
    invisible to this file, and every real client offers gzip.
    """
    r = client.head(path, headers={"Accept-Encoding": "gzip"})
    assert r.status_code == client.get(path).status_code
    assert r.content == b"", f"gzipped HEAD {path} sent a body"
    g = client.get(path, headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == g.headers.get("content-encoding"), (
        f"HEAD {path} and GET {path} disagree about the encoding: "
        f"{r.headers.get('content-encoding')!r} against "
        f"{g.headers.get('content-encoding')!r}")
