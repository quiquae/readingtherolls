"""Person-aware search: modern spellings must reach medieval variants via
persons/person_variants (e.g. 'Sakevill' query or variant spellings)."""


def test_match_people_modern_spelling(client):
    # Fixture person is 'Joan Sackville' with variant 'Joan de Sackvill'.
    r = client.get("/api/search?q=Sackvile")  # misspelled, no text match
    assert r.status_code == 200
    d = r.json()
    names = [p["canonical_name"] for p in d["people"]]
    assert "Joan Sackville" in names


def test_people_fallback_returns_linked_entries(client):
    # 'Joanna Sackvile' matches no entry text (porter cannot bridge it) but
    # fuzzy-matches the person, so the fallback must surface their entries.
    r = client.get("/api/search?q=Joanna+Sackvile")
    d = r.json()
    assert d["people"], "person should fuzzy-match"
    assert d["total"] > 0, "expected people fallback to produce results"
    assert d["people_fallback"] is True
    assert d["results"], "fallback should list the person's entries"


def test_people_fallback_does_not_hijack_text_hits(client):
    # 'Westminster' has real text hits; people_fallback must stay False.
    r = client.get("/api/search?q=westminster")
    d = r.json()
    assert d["total"] > 0
    assert d["people_fallback"] is False


def test_html_search_shows_people_panel(client):
    r = client.get("/search?q=Sackvile")
    assert r.status_code == 200
    assert "People matching" in r.text


def test_api_result_urls_are_relative(client):
    r = client.get("/api/search?q=westminster")
    d = r.json()
    assert d["results"][0]["url"].startswith("/entry/")
