"""A sitemap offers documents, and 94,625 of these were the same document.

Measured on the served corpus, 2026-09-26:

    entries      584,660
    canonical    490,035
    duplicates    94,625   (16.2%)

A duplicate here is a second reading of a page this edition already
holds: the same writ enrolled twice, or two scans of one membrane. They
are KEPT and they are shown, because fidelity to the rolls is the point
of the edition and a second reading is evidence. Offering them to a
search engine as separate documents is a different thing: it asks the
crawler to index the same text twice, and Search Console already reports
982,009 URLs discovered against 6,711 indexed.

WHY NOTHING CAUGHT IT. Two meanings of "canonical", and the guards were
watching the other one. `test_a_sitemap_url_has_a_link_pointing_at_it`
checks the HTML <link rel="canonical"> tag, and every duplicate page
carries a correct one. `entries.is_canonical` asks which reading this
edition COUNTS, and nothing compared the sitemap to it. The existing
test was green throughout and still is.

The corpus's own size is untouched: the site still says it holds 584,660
readings, which is true. This is only about what it advertises.

Built on its own copy of the fixture rather than the shared one, because
marking an entry a duplicate changes counts that a hundred other tests
assert, and because the fixture as shipped CANNOT express this fault --
which is precisely how the fault survived.
"""
from __future__ import annotations

import re


def _slugs(xml: str) -> list[str]:
    return re.findall(r"<loc>[^<]*/entry/([^<]+)</loc>", xml)


def test_the_sitemap_offers_no_second_reading(corpus_with_a_duplicate):
    client, dupe_slug = corpus_with_a_duplicate
    offered = _slugs(client.get("/sitemap-entries-1.xml").text)
    assert offered, "the entries sitemap offered nothing at all"
    assert dupe_slug not in offered, (
        f"the sitemap offers {dupe_slug!r}, a second reading of a page this"
        " edition already holds, as a document of its own")


def test_a_second_reading_is_dropped_from_the_sitemap_not_from_the_site(
        corpus_with_a_duplicate):
    """Not advertised is not deleted. Never delete a reading: it stays
    readable for anyone who has its URL or follows a link to it."""
    client, dupe_slug = corpus_with_a_duplicate
    r = client.get(f"/entry/{dupe_slug}")
    assert r.status_code == 200, (
        "a second reading stopped being readable; it must be kept and shown,"
        " only not offered to crawlers as a separate document")


def test_the_index_does_not_advertise_a_page_the_children_cannot_fill(
        corpus_with_a_duplicate):
    """If the index still counts every row while the children offer only
    the canonical ones, the last file or two are empty fetches."""
    client, _ = corpus_with_a_duplicate
    idx = client.get("/sitemap.xml").text
    pages = [int(p) for p in re.findall(r"/sitemap-entries-(\d+)\.xml", idx)]
    assert pages, "the index offers no entry sitemaps"
    last = client.get(f"/sitemap-entries-{max(pages)}.xml")
    assert _slugs(last.text), (
        "the last entry sitemap the index advertises is empty, so the index"
        " counts rows the children do not offer")
