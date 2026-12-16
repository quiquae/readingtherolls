"""Entry page: citation with canonical URL, confidence badge, prev/next, API."""


def test_entry_renders_citation_with_canonical_url(client):
    r = client.get("/entry/patent-edw1-vol1-1")
    assert r.status_code == 200
    assert "https://reference.example.org/test/patent-edw1-vol1-1" in r.text
    # the proxy URL must never be rendered
    assert "example.proxy.example.org" not in r.text
    assert "Cite this" in r.text
    assert "BibTeX" in r.text
    assert "urldate" in r.text


def test_entry_confidence_badge_and_tooltip(client):
    r = client.get("/entry/patent-edw1-vol1-1")
    assert "date: exact" in r.text
    r = client.get("/entry/close-edw3-vol10-1")
    assert "date: inferred" in r.text
    assert "reconstructed from regnal year" in r.text  # tooltip text


def test_entry_prev_next_within_volume(client):
    r = client.get("/entry/patent-edw1-vol1-2")
    assert 'href="/entry/patent-edw1-vol1-1"' in r.text
    assert 'href="/entry/patent-edw1-vol1-3"' in r.text
    # prev/next navigation stays within the same volume (cross-volume links may
    # appear elsewhere on the page, e.g. the "also at this place" panel).
    nav = r.text.split('class="prevnext"', 1)[1].split("</nav>", 1)[0]
    assert "close-edw3-vol10" not in nav


def test_entry_person_framing(client):
    r = client.get("/entry/patent-edw1-vol1-1")
    assert "Joan Sackville" in r.text
    # Per-person "unverified" badges were removed to cut noise (essentially
    # every person is a candidate); the global WIP banner carries the caveat.
    # The caveat is still carried once, for the whole page, and has only been
    # reworded: "machine-extracted from the printed calendars and are not
    # verified" says the same thing in plainer words than "auto-extracted and
    # unverified" did. What this test guards is that it is SAID, and that it
    # is not said again on every person.
    assert "machine-extracted" in r.text and "not verified" in r.text
    assert "auto-extracted, unverified" not in r.text      # old per-item badge


def test_entry_links_its_source_quietly(client):
    """The source is provenance, reachable but not the destination: a reader
    came for this edition, so the link is a line rather than a button."""
    r = client.get("/entry/patent-edw1-vol1-1")
    assert "source-line" in r.text
    assert "the reference edition" in r.text
    assert "source-btn" not in r.text


def test_entry_404(client):
    r = client.get("/entry/does-not-exist")
    assert r.status_code == 404
    assert "Page not found" in r.text


def test_api_entry(client):
    r = client.get("/api/entry/patent-edw1-vol1-1")
    assert r.status_code == 200
    data = r.json()
    assert data["source_url"].startswith("https://reference.example.org/")
    assert data["source"] == "ref"
    assert "entry_text" in data and "citation" in data
    assert "source_proxy_url" not in data
    assert data["persons"][0]["status"] == "candidate"


def test_also_at_this_place_appears_only_where_it_means_something(client):
    """'Also at Westminster' is noise: the seal sat there for whole reigns.
    The same list for a village is the whole of what happened there."""
    from web.constants import SAME_PLACE_MAX
    assert SAME_PLACE_MAX <= 50
    r = client.get("/entry/patent-edw1-vol1-1")
    assert r.status_code == 200
    # whichever way this entry's place falls, the old unconditional heading
    # must be gone
    assert "Also at " not in r.text


def test_navigation_links_say_where_they_lead(client):
    """A link labelled only by a date conveys nothing while browsing."""
    r = client.get("/entry/patent-edw1-vol1-1")
    assert r.status_code == 200
    assert 'rel="next"' in r.text or 'rel="prev"' in r.text
    assert "Previous in volume" not in r.text and "Next in volume" not in r.text
