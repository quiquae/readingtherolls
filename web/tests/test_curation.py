"""People search page, similarity quality, spelling/place curation, admin review."""
from web import analytics


def test_name_match_accepts_real_variants():
    assert analytics._name_match("Molis", "Molyns") is not None
    assert analytics._name_match("Warenna", "Warenne") is not None
    assert analytics._name_match("Notingham", "Nottingham") is not None
    assert analytics._name_match("Conestable", "Constable") is not None


def test_name_match_rejects_junk():
    # the bad suggestions the old skeleton-distance produced for "Molis"
    for junk in ("Lacy", "Waleys", "Elys", "Malorre", "ms", "Alice", "Maurice"):
        assert analytics._name_match("Molis", junk) is None, junk
    # different families that merely look alike at the skeleton level
    assert analytics._name_match("Clare", "Claver") is None or \
        analytics._name_match("Clare", "Claver") < 0.9  # never a confident match


def test_people_search_page(client):
    r = client.get("/people", params={"q": "Sackville"})
    assert r.status_code == 200
    assert "Joan Sackville" in r.text
    # empty directory page also works
    assert client.get("/people").status_code == 200
    assert client.get("/people", params={"page": "2"}).status_code == 200


def test_people_search_medieval_spelling(client):
    r = client.get("/people", params={"q": "Sackvill"})
    assert r.status_code == 200  # fuzzy panel may or may not match; no error


def test_spelling_merge_request(client):
    r = client.post("/merge-request", data={
        "kind": "spelling", "subject": "Grey (gr)", "target": "Gra",
        "note": "Gra is a Grey abbreviation", "website": ""})
    assert r.status_code == 200


def test_location_merge_request(client):
    r = client.post("/merge-request", data={
        "kind": "location", "subject": "Notingham", "target": "Nottingham",
        "website": ""})
    assert r.status_code == 200


def test_place_page_has_similar_section_or_not(client):
    # renders fine with or without suggestions
    assert client.get("/place/westminster").status_code == 200


def test_admin_family_suggestions(client):
    r = client.get("/admin/family-suggestions",
                   params={"token": "test-admin-token"})
    assert r.status_code == 200
    assert "Family merge suggestions" in r.text


def test_family_pseudo_person_purged(client):
    # '(family)' rows are removed by the people pass; directory shouldn't show them
    r = client.get("/people", params={"q": "(family)"})
    assert "(family)" not in r.text or "0 people" in r.text


def test_a_person_reaches_their_family_and_it_lists_the_members(client):
    """The forename grouping this used to assert went in the Stage 4 redesign,
    which replaced it with the sortable list the owner asked for ("i like the
    sortable list (by every column)"). What the test was really guarding is
    still true and is what is checked now: a person page reaches its family,
    and the family page sets out its members with a count that says what it
    counted.
    """
    import re
    pr = client.get("/person/joan-sackville").text
    m = re.search(r'href="(/family/[a-z0-9]+)"', pr)
    assert m, "a person page no longer reaches its family"
    r = client.get(m.group(1))
    assert r.status_code == 200
    assert re.search(r"\d+ (people|person)", r.text), \
        "the family page states no count of its members"
    assert re.search(r'href="/person/[a-z0-9-]+"', r.text), \
        "the family page lists no member a reader can open"


def test_large_family_singles_toggle(client):
    # fixture families are small, so the toggle line should NOT appear...
    import re
    pr = client.get("/person/joan-sackville").text
    fam = re.search(r'href="(/family/[a-z0-9]+)"', pr).group(1)
    r = client.get(fam)
    assert "single-mention people hidden" not in r.text
    # ...and ?all=1 must be harmless on any size
    assert client.get(fam, params={"all": "1"}).status_code == 200
