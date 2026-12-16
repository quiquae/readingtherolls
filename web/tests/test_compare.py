"""Standalone compare-people tool + people-directory picker."""
import re


def test_people_directory_has_compare_picker(client):
    t = client.get("/people").text
    assert 'class="cmp-pick"' in t            # per-row checkboxes
    assert 'id="compare-go"' in t             # compare button


def test_compare_two_people(client):
    # grab two person slugs from the directory
    slugs = re.findall(r'/person/([a-z0-9-]+)', client.get("/people").text)
    slugs = list(dict.fromkeys(slugs))[:2]
    if len(slugs) < 2:
        import pytest
        pytest.skip("fixture has <2 people")
    r = client.get("/compare", params=[("people", s) for s in slugs])
    assert r.status_code == 200
    assert "Compare people" in r.text
    for s in slugs:
        assert s in r.text


def test_compare_empty_state(client):
    t = client.get("/compare").text
    assert "People directory" in t            # points users to where to pick
