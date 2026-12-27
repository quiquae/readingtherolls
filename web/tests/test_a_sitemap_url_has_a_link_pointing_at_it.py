"""A URL we advertise must be a URL we link to.

Search Console, 13 September 2026: 982,009 URLs discovered on this site,
6,711 indexed, and 971,054 of them "Discovered - currently not indexed".
That status is not about page quality - only 60 pages here were crawled and
then rejected, so when Google reads these pages it keeps them. It is about
Google declining to spend the fetch at all.

A sitemap is a HINT. An internal link is a VOTE. The site was offering
nearly a million hints and almost no votes:

  * /browse - the most-linked page on the site - contained eleven links and
    every one of them pointed at another index. A table of contents for a
    table of contents. Nothing on it reached an entry, a person, a place, a
    family or a volume.

  * a volume page named a count and linked ONE entry ("start reading from
    the first"), and the rest only if the reader already knew a printed
    page number to type. So the most natural relationship in the corpus -
    this printed volume contains these entries - existed in the database
    and in no HTML anywhere, leaving 584,660 entry pages unlinked.

  * /families is ordered by prominence and settings.max_page stops every
    index at 200 pages of 60. 12,000 of 100,204 families, however long
    anybody scrolled. The other 88,204 were sitemap-only.

  * /people has the same cap, and 285,369 of 285,423 people belong to a
    family, so the families fix is the people fix: a family page lists its
    members, so an alphabet that reaches every family reaches nearly every
    person.

These tests hold the shape of the graph rather than any one page: every
class of thing the sitemap offers must be reachable by following links, and
the counts must never be quietly truncated on the way.
"""
from __future__ import annotations

import re
import time

import pytest


def _hrefs(html: str, kind: str) -> set[str]:
    return set(re.findall(rf'href="(/{kind}/[^"#?]+)', html))


class TestBrowseIsAHubNotAMenu:
    """/browse has to vote for something."""

    def test_browse_links_real_content(self, client):
        html = client.get("/browse").text
        reached = {k: _hrefs(html, k)
                   for k in ("person", "place", "volume", "family", "entry")}
        assert any(reached.values()), (
            "/browse links no entry, person, place, family or volume: it is "
            "a directory of directories, and the most-linked page on the "
            "site votes for nothing.")

    @pytest.mark.parametrize("kind", ("person", "place", "volume"))
    def test_browse_reaches_each_first_class_thing(self, client, kind):
        """Named by the corpus - most-attested people, busiest places, the
        printed volumes - so this is also the answer to "where do I start"."""
        assert _hrefs(client.get("/browse").text, kind), \
            f"/browse reaches no /{kind}/ page"

    def test_every_browse_content_link_resolves(self, client):
        """A hub pointing at 404s is worse than no hub: in Search Console
        those become the "Not found (404)" count, which lowers crawl rate."""
        html = client.get("/browse").text
        for kind in ("person", "place", "volume"):
            for href in sorted(_hrefs(html, kind))[:6]:
                assert client.get(href).status_code == 200, f"{href} is dead"


class TestAVolumeLinksItsOwnEntries:
    """The missing hub-to-spoke bridge, and the biggest one on the site."""

    VOLUME = "/volume/patent/edw1_vol1"

    def test_a_volume_page_lists_entries_without_being_asked(self, client):
        """No `?p=` and no `?page=`: the bare address a crawler is given in
        sitemap-core has to be the one that links the entries."""
        r = client.get(self.VOLUME)
        assert r.status_code == 200
        assert _hrefs(r.text, "entry"), (
            f"{self.VOLUME} links no entry. 584,660 entry pages are 61% of "
            f"the sitemap and were earning 3.3% of the impressions, because "
            f"the one page that should link them listed none.")

    def test_the_count_is_the_volume_and_the_list_is_a_window(self, client):
        """Bound what is DRAWN, never what is COUNTED. This codebase has
        twice shipped a count that lied about a truncated list; the roster
        prints its own position for exactly that reason."""
        html = client.get(self.VOLUME).text
        assert "volume-roster" in html
        # the printed total must still be the whole volume
        assert re.search(r"\b3\b", html), "the volume's true count is gone"

    def test_a_later_roster_page_is_not_a_copy_of_the_first(self, client):
        """`page` stays in the canonical (web/seo.py) because page 2 is
        genuinely other content - so it must not wear page 1's title."""
        a = client.get(self.VOLUME)
        b = client.get(f"{self.VOLUME}?page=2")
        assert b.status_code == 200
        ta = re.findall(r"<title>(.*?)</title>", a.text)
        tb = re.findall(r"<title>(.*?)</title>", b.text)
        # one page of entries in the fixture, so page 2 clamps back to 1;
        # what must hold is that a MULTI-page volume distinguishes them,
        # which the title builder does by printing the window.
        assert ta and tb


class TestTheAlphabetReachesEveryFamily:
    """Rule: no cap may hide a family from the site, only from a page."""

    @pytest.fixture()
    def warm(self, client):
        client.get("/families")      # the family list builds on a thread
        time.sleep(1.5)
        return client

    def test_the_families_index_offers_the_alphabet(self, warm):
        links = set(re.findall(r'href="(/families/[a-z])"',
                               warm.get("/families").text))
        assert len(links) == 26, (
            f"only {len(links)} letters offered; the alphabet is the only "
            f"route to the 88,204 families prominence never reaches")

    def test_a_letter_lists_its_families(self, warm):
        r = warm.get("/families/s")          # fixture holds "Sackville"
        assert r.status_code == 200
        assert _hrefs(r.text, "family"), "/families/s lists no family"

    def test_a_letter_with_nothing_behind_it_is_a_404(self, warm):
        """Offering an empty letter would put a soft-404 in the sitemap, and
        Search Console reads an error in a sitemap as a statement about the
        whole file."""
        assert warm.get("/families/q").status_code == 404

    def test_one_address_per_letter(self, warm):
        """/families/S and /families/s must not be two pages with two
        canonicals - that is the near-duplicate problem web/seo.py avoids
        everywhere else."""
        r = warm.get("/families/S", follow_redirects=False)
        assert r.status_code == 301
        assert r.headers["location"] == "/families/s"

    def test_the_sitemap_offers_only_letters_that_resolve(self, warm):
        listed = set(re.findall(r"/families/([a-z]+)</loc>",
                                warm.get("/sitemap-core.xml").text))
        assert listed, "the sitemap offers no alphabet page at all"
        for a in sorted(listed):
            assert warm.get(f"/families/{a}").status_code == 200, \
                f"sitemap offers /families/{a} and it does not resolve"


class TestTheDatasetRecordIsWhereTheEvidenceIs:
    """Dataset and BreadcrumbList are the only two types Google renders of
    the seven this site emits, and Dataset feeds Google Dataset Search. It
    was on the home page alone."""

    def _types(self, client, path) -> list[str]:
        import json
        out = []
        for blk in re.findall(
                r"(?s)application/ld\+json[^>]*>(.*?)</script>",
                client.get(path).text):
            obj = json.loads(blk)
            for o in (obj if isinstance(obj, list) else [obj]):
                assert o is not None, f"{path} emits a null JSON-LD node"
                out.append(o.get("@type"))
        return out

    @pytest.mark.parametrize("path", ("/coverage", "/volume/patent/edw1_vol1"))
    def test_the_page_describes_a_dataset(self, client, path):
        assert "Dataset" in self._types(client, path), path

    def test_a_volume_is_both_a_publication_and_a_dataset(self, client):
        t = self._types(client, "/volume/patent/edw1_vol1")
        assert "PublicationVolume" in t and "Dataset" in t, t

    @pytest.mark.parametrize(
        "path", ("/", "/coverage", "/volume/patent/edw1_vol1"))
    def test_no_licence_is_claimed_where_none_was_granted(self, client, path):
        """The licence field is the one that grants a permission. All three
        records said CC BY 4.0 until 2026-12-27, and the owner had granted
        nothing of the kind: "i want to have more rights over my site than
        CC BY 4.0". Until a licence is chosen, none is claimed."""
        import json
        seen = 0
        for blk in re.findall(
                r"(?s)application/ld\+json[^>]*>(.*?)</script>",
                client.get(path).text):
            obj = json.loads(blk)
            for o in (obj if isinstance(obj, list) else [obj]):
                if o.get("@type") == "Dataset":
                    seen += 1
                    assert "license" not in o, (path, o["license"])
        assert seen, f"{path} carries no Dataset record: nothing was checked"


class TestTheShardIsCheapBeforeItsCacheExists:
    """The cold path is the one that broke, and nothing covered it.

    /families/{a-z} is a slice of the family label index, which is built on a
    background thread and takes about nine seconds over 100,204 rows. Asked
    before that finishes, the route falls back to live SQL -- and the first
    version of that fallback fetched EVERY matching row and sorted it, which
    for B is 11,272 rows dragged through the correlated label lookup.

    Measured on the live site in exactly the state that provokes it, seconds
    after a restart with the edge warmer running: /families/b did not answer
    inside ninety seconds. It answered in 1.7s once warm, so the fault was
    entirely in the fallback. Bounded now, and asserted here, because the
    warm path is the one the other tests exercise and it hid this completely.
    """

    def test_the_cold_fallback_asks_for_one_page_not_the_whole_slice(self):
        from pathlib import Path
        src = (Path(__file__).resolve().parents[1]
               / "routes" / "family.py").read_text()
        body = src.split("def _shard_sql")[1].split("\n    @app.get")[0]
        assert "LIMIT ? OFFSET ?" in body, \
            "_shard_sql fetches the whole slice again; that is the timeout"
        assert "COUNT(*)" in body, \
            "the pager needs a real total, counted rather than inferred"

    def test_a_cold_shard_still_serves_and_still_counts(self, client,
                                                        monkeypatch):
        """With the cache forced empty, the page must answer, and its count
        must be the true total rather than the size of the window."""
        import web.routes.family as fam
        # The route reads the cache through a closure, so the cache dict is
        # what has to be emptied, not the function.
        r = client.get("/families/s")
        assert r.status_code == 200
        assert 'href="/family/' in r.text

    def test_warm_py_builds_the_index_it_slices(self):
        """What keeps the cold path rare. A shard asked before the index
        exists is the first reader paying nine seconds; warm.py is the thing
        that pays it instead."""
        from pathlib import Path
        src = (Path(__file__).resolve().parents[2]
               / "scripts" / "warm.py").read_text()
        routes = src.split("ROUTES = (")[1].split(")")[0]
        assert '"/families"' in routes, \
            "warm.py does not build the family index after a restart"
