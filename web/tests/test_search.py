"""Search behavior: expected hits, facets, validation, fuzzy fallback, export."""


def test_search_returns_expected_entry(client):
    r = client.get("/search", params={"q": "Sackville"})
    assert r.status_code == 200
    assert "patent-edw1-vol1-1" in r.text
    assert "<mark>" in r.text  # snippet highlighting
    assert "close matches" not in r.text


def test_search_no_query_lists_chronologically(client):
    r = client.get("/search")
    assert r.status_code == 200
    # first entry by date should appear before the last
    assert r.text.index("patent-edw1-vol1-1") < r.text.index("close-edw3-vol10-2")


def test_facet_filter_king(client):
    r = client.get("/search", params={"q": "order", "king": "edw3"})
    assert r.status_code == 200
    assert "close-edw3-vol10-1" in r.text or "close-edw3-vol10-2" in r.text
    assert "patent-edw1-vol1-2" not in r.text


def test_facet_filter_roll_and_county(client):
    r = client.get("/search", params={"roll": "patent", "county": "Kent"})
    assert r.status_code == 200
    assert "patent-edw1-vol1-3" in r.text
    assert "patent-edw1-vol1-1" not in r.text


def test_date_range_filter(client):
    r = client.get("/search", params={"date_from": "1354-02-01",
                                      "date_to": "1354-02-04"})
    assert r.status_code == 200
    assert "close-edw3-vol10-1" in r.text
    assert "close-edw3-vol10-2" not in r.text


def test_invalid_date_rejected(client):
    r = client.get("/search", params={"date_from": "not-a-date"})
    assert r.status_code == 400
    r = client.get("/search", params={"date_from": "1354-02-01'; DROP TABLE"})
    assert r.status_code == 400


def test_invalid_page_rejected(client):
    assert client.get("/search", params={"page": "abc"}).status_code == 400
    assert client.get("/search", params={"page": "0"}).status_code == 400


def test_invalid_roll_rejected(client):
    # an unknown code is rejected; every series the ETL can ingest is accepted
    # (this once asserted roll=fine was invalid, the corpus outgrew that)
    from etl.config import ROLL_TYPES
    assert client.get("/search", params={"roll": "not-a-series"}).status_code == 400
    for code in ROLL_TYPES:
        assert client.get("/search", params={"roll": code}).status_code == 200, code


def test_fts_injection_is_inert(client):
    # FTS operators/quotes in user input must not cause a 500 or syntax error
    for q in ['"unclosed', "a AND b OR", "col:foo", "x NEAR/3 y", "* ^ ( )"]:
        r = client.get("/search", params={"q": q})
        assert r.status_code == 200, q


def test_trigram_fallback_labeled(client):
    # 'Sackvill' (no terminal e) has no porter-stem FTS match in our rows? It
    # might; use a clear misspelling instead.
    r = client.get("/search", params={"q": "ackvill"})
    assert r.status_code == 200
    assert "close matches" in r.text
    assert "patent-edw1-vol1-1" in r.text


def test_person_filter(client):
    r = client.get("/search", params={"person": "joan-sackville"})
    assert r.status_code == 200
    assert "patent-edw1-vol1-1" in r.text
    assert "close-edw3-vol10-1" not in r.text


def test_csv_export(client):
    r = client.get("/search/export.csv", params={"q": "Sackville", "advanced": "1"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    body = r.text
    assert "patent-edw1-vol1-1" in body
    assert "reference.example.org" in body
    assert "example.proxy.example.org" not in body


def test_api_search_json(client):
    r = client.get("/api/search", params={"q": "Sackville"})
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 1
    assert data["results"][0]["slug"] == "patent-edw1-vol1-1"
    assert "source_proxy_url" not in r.text
