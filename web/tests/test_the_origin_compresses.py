"""The origin compresses what it sends, and says so.

WHAT IT WAS. Measured 2026-09-22, the origin ignored Accept-Encoding
completely. A client asking for gzip got the same bytes as one that did not:

    /people        58,785 bytes
    /browse        30,275
    site.css      160,463   (before its comments were stripped)

Only Cloudflare compressed anything. So every edge MISS pulled full-size
bytes through a cloudflared tunnel off a laptop -- and an edge MISS is
exactly what a crawler produces, 982,009 times, which is the cost the
seven-day TTL exists to stop paying twice. It was being paid once at full
price and nothing said so.

    /people        58,570 -> 8,601   86% less
    /browse        30,198 -> 5,904   81%
    site.css       91,385 -> 15,799  83%

WHAT THIS ASKS. Not "is there a middleware" -- that is a fact about the
source, and this project has been caught twice this week by code that was
present, correct, and not reaching the page. It asks whether a client that
offers gzip is sent fewer bytes than one that does not, which is the thing
the reader experiences.

VARY IS PART OF IT. A shared cache in front of this origin has to key on
Accept-Encoding or it will hand a gzipped body to a client that cannot read
it. Cloudflare does the right thing on its own; the header is still the
origin's job to send, and a missing Vary is the kind of fault that only
shows up as a corrupted page for somebody else.
"""
from __future__ import annotations

import pytest

GZIP = {"Accept-Encoding": "gzip"}
PLAIN = {"Accept-Encoding": "identity"}

# Big enough to be worth compressing, and one of each kind: a page built from
# the corpus, a page of prose, a stylesheet.
PATHS = ("/people", "/browse", "/about", "/static/css/site.css")


@pytest.mark.parametrize("path", PATHS)
def test_a_client_that_asks_for_gzip_gets_fewer_bytes(client, path):
    plain = client.get(path, headers=PLAIN)
    gz = client.get(path, headers=GZIP)
    assert plain.status_code == gz.status_code == 200, path
    # httpx decodes for us, so the wire size is read off the header.
    sent = int(gz.headers.get("content-length") or 0)
    raw = len(plain.content)
    if raw < 1024:
        pytest.skip(f"{path} is {raw} bytes, under the minimum_size floor")
    assert gz.headers.get("content-encoding") == "gzip", (
        f"{path} was not compressed; the origin sent {raw:,} bytes to a "
        "client that asked for gzip")
    if sent:
        assert sent < raw * 0.6, (
            f"{path} compressed to {sent:,} from {raw:,}, which is barely "
            "worth the CPU -- check compresslevel")


@pytest.mark.parametrize("path", PATHS)
def test_it_varies_on_accept_encoding(client, path):
    """Or a shared cache hands a gzipped body to a client that cannot read it."""
    r = client.get(path, headers=GZIP)
    vary = (r.headers.get("vary") or "").lower()
    assert "accept-encoding" in vary, (
        f"{path} compresses but does not Vary on Accept-Encoding; a cache in "
        f"front of it will serve the wrong body. Vary was {vary!r}")


def test_a_small_reply_is_left_alone():
    """The floor earns its place: a gzip header is most of a tiny payload."""
    from web.app import app
    for m in app.user_middleware:
        if "GZip" in str(m):
            assert m.kwargs.get("minimum_size", 0) >= 500, (
                "compressing everything wastes CPU on replies smaller than "
                "the gzip header")
            return
    pytest.fail("no GZip middleware on the app at all")
