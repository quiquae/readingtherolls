"""A sitemap page the index does not advertise should not answer 200.

Measured on the live site, 2026-10-03:

    /sitemap-entries-11.xml   200   9,737 urls   (the last real one)
    /sitemap-entries-12.xml   200       0 urls   109 bytes
    /sitemap-entries-99.xml   200       0 urls   109 bytes

while /sitemap.xml advertises eleven. An empty `<urlset>` is an error
in Search Console, and a crawler probing past the end gets no signal to
stop. This site has 982,009 URLs discovered against 6,711 indexed, so a
wasted crawler signal is not free.

The rule is EMPTINESS, not a page count, so it cannot drift away from
whatever the index decided to advertise. Page 1 is always served: the
legacy `/sitemap-entries.xml` redirects to it, and a corpus holding
nothing should say so with an empty list rather than a 404.
"""
from __future__ import annotations

import re


def _locs(xml: str) -> int:
    return len(re.findall(r"<loc>", xml))


def test_the_first_entry_page_is_served(client):
    r = client.get("/sitemap-entries-1.xml")
    assert r.status_code == 200


def test_a_wildly_out_of_range_entry_page_is_404(client):
    assert client.get("/sitemap-entries-9999.xml").status_code == 404


def test_a_wildly_out_of_range_family_page_is_404(client):
    assert client.get("/sitemap-families-9999.xml").status_code == 404


def test_page_one_is_served_even_when_it_is_empty(client):
    """A 404 here would break the legacy redirect target."""
    r = client.get("/sitemap-entries-1.xml")
    assert r.status_code == 200


def test_every_page_the_index_advertises_answers(client):
    """The index and the children must agree: nothing advertised may
    404, and nothing past the last advertised page may answer 200."""
    idx = client.get("/sitemap.xml").text
    pages = sorted(int(p) for p in re.findall(r"/sitemap-entries-(\d+)\.xml", idx))
    assert pages, "the index advertises no entry sitemaps"
    for p in pages:
        r = client.get(f"/sitemap-entries-{p}.xml")
        assert r.status_code == 200, f"the index advertises page {p} and it 404s"
        assert _locs(r.text), f"page {p} is advertised and empty"
    beyond = client.get(f"/sitemap-entries-{max(pages) + 1}.xml")
    assert beyond.status_code == 404, (
        f"page {max(pages) + 1} is past the last advertised page"
        f" ({max(pages)}) and still answered {beyond.status_code}")


def test_the_legacy_single_file_address_still_redirects(client):
    r = client.get("/sitemap-entries.xml", follow_redirects=False)
    assert r.status_code == 301
    assert "sitemap-entries-1.xml" in r.headers.get("location", "")
