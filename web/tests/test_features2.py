"""Themes filter, connection-graph API, family merge preview + merge requests."""


def test_theme_filter_survives_as_a_filter_only(client):
    """The eight keyword buckets were ours, not a source's, so they stopped
    being offered as what an entry is about. They are still a coarse net a
    reader can sweep with, and that is all they ever were."""
    # fixture entry 3 mentions pilgrimage / going beyond seas
    r = client.get("/search", params={"theme": "pilgrimage"})
    assert r.status_code == 200
    assert "patent-edw1-vol1-3" in r.text
    # and the entry itself no longer wears one
    e = client.get("/entry/patent-edw1-vol1-3")
    assert "/search?theme=" not in e.text


def test_bad_theme_rejected(client):
    assert client.get("/search", params={"theme": "zzz"}).status_code == 400


def test_person_network_api(client):
    r = client.get("/api/person/joan-sackville/network")
    assert r.status_code == 200
    data = r.json()
    assert "nodes" in data and "edges" in data
    assert any(n["center"] for n in data["nodes"])


def test_family_network_api_and_preview(client):
    # find joan-sackville's family key from her page
    import re
    pr = client.get("/person/joan-sackville").text
    m = re.search(r"/family/([a-z0-9]+)", pr)
    assert m
    key = m.group(1)
    assert client.get(f"/api/family/{key}/network").status_code == 200
    # merge preview (read-only) accepts a ?with= param without error
    assert client.get(f"/family/{key}", params={"with": "zzz"}).status_code == 200


def test_merge_request_submission(client):
    r = client.post("/merge-request", data={
        "kind": "family", "subject": "Sackville (skl)", "target": "Sakvyle",
        "note": "same family", "contact": "", "website": ""})
    assert r.status_code == 200
    assert "queued for review" in r.text


def test_merge_request_honeypot_silent(client):
    # bots fill 'website', accepted but nothing stored
    r = client.post("/merge-request", data={
        "kind": "family", "subject": "x", "website": "spam"})
    assert r.status_code == 200


def test_admin_merge_requests(client):
    r = client.get("/admin/merge-requests",
                   params={"token": "test-admin-token"})
    assert r.status_code == 200
    assert "Merge requests" in r.text


def test_demo_password_gate(db_path, monkeypatch):
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", "x")
    monkeypatch.setenv("DEMO_PASSWORD", "letmein")
    from web.app import create_app
    c = TestClient(create_app(), raise_server_exceptions=False)
    assert c.get("/").status_code == 401                      # locked
    assert c.get("/healthz").status_code == 200               # host checks open
    import base64
    hdr = {"Authorization": "Basic " + base64.b64encode(b"rolls:letmein").decode()}
    assert c.get("/", headers=hdr).status_code == 200          # password works
    bad = {"Authorization": "Basic " + base64.b64encode(b"rolls:wrong").decode()}
    assert c.get("/", headers=bad).status_code == 401


def test_an_index_tag_can_be_searched_for_by_name(client):
    """A tag a reader can see and cannot search for is half a feature. 6,106
    heads is too many for a dropdown, so the field is typed and the commonest
    are offered beside it."""
    page = client.get("/search", params={"advanced": "1"}).text
    assert "Filed under, in the printed index" in page
    assert 'name="tag"' in page and 'list="tag-options"' in page


def test_searching_a_tag_says_whose_word_it_is(client):
    """The filter chip has to name the editors, because the whole point of
    the tag layer is that the word is theirs and not ours."""
    r = client.get("/search", params={"tag": "Pilgrimage"})
    assert r.status_code == 200
    assert "filed by the editors under" in r.text
