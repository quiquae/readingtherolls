"""County pages."""
import re


def test_county_page_from_place(client):
    # find a place with a linked county
    pt = client.get("/places").text
    m = re.search(r'/county/([a-z0-9-]+)', pt)
    if not m:
        import pytest
        pytest.skip("no counties in fixture")
    r = client.get(f"/county/{m.group(1)}")
    assert r.status_code == 200
    assert "county-chart" in r.text          # activity-over-time chart
    assert "/place/" in r.text               # lists places


def test_unknown_county_404(client):
    assert client.get("/county/nowhere-xyz").status_code == 404


# ---- the entries themselves
#
# Every other page that gathers entries offers them as a list. This one
# printed a total, drew a chart, and sent the reader to the search to find
# out what it was talking about. Added 13 September 2026, on the shared
# shape (spine.entries_where, macros.ms_entry_list) under the shared
# timebar.

def _slug(client):
    m = re.search(r"/county/([a-z0-9-]+)", client.get("/places").text)
    if not m:
        import pytest
        pytest.skip("no counties in fixture")
    return m.group(1)


def _list_count(html):
    m = re.search(r'<span class="list-count"><b>([\d,]+)</b> ([^<]*)</span>',
                  html)
    assert m, "the page lists no entries"
    return int(m.group(1).replace(",", "")), m.group(2)


def test_the_county_lists_its_entries(client):
    body = client.get(f"/county/{_slug(client)}").text
    n, caption = _list_count(body)
    assert n > 0 and "entries in this" in caption
    assert '<li class="result"' in body, "the list has no rows"


def test_the_list_agrees_with_the_total_the_page_states(client):
    """Three pages once stated three different counts for one person, which
    is why every figure a page prints is the canonical predicate. The list
    is counted with it, so it is the same number as the deck above it."""
    body = client.get(f"/county/{_slug(client)}").text
    deck = re.search(r"and ([\d,]+) entries", body)
    assert deck, "the deck states no total"
    listed, _ = _list_count(body)
    assert listed == int(deck.group(1).replace(",", "")), \
        "the list and the sentence above it disagree about this county"


def test_the_county_carries_the_timebar(client):
    body = client.get(f"/county/{_slug(client)}").text
    assert 'class="timebar"' in body, "the county cannot be narrowed by year"
    assert 'class="timebar-tick"' in body, "the timebar draws no entries"


def test_the_window_narrows_the_list_and_says_so(client):
    slug = _slug(client)
    whole, _ = _list_count(client.get(f"/county/{slug}").text)
    body = client.get(f"/county/{slug}?date_from=1275&date_to=1276").text
    windowed, caption = _list_count(body)
    assert windowed <= whole
    assert "in these years" in caption, \
        "a narrowed list does not say it is narrowed"   # as person and family pages say


def test_the_axis_does_not_shrink_to_the_window(client):
    """The trap the shared macro documents: an axis counted inside its own
    window collapses on every submit, taking the handles with it."""
    slug = _slug(client)
    bounds = lambda b: re.search(  # noqa: E731
        r'name="date_from"[^>]*min="(\d+)" max="(\d+)"', b).groups()
    assert bounds(client.get(f"/county/{slug}").text) == \
        bounds(client.get(f"/county/{slug}?date_from=1275&date_to=1276").text)


def test_the_county_offers_one_route_to_its_entries(client):
    """The standing "N entries in this county" link went when the list
    arrived: it promised the entries the page itself now shows."""
    body = client.get(f"/county/{_slug(client)}").text
    assert "entries in this county →" not in body


def test_a_resort_keeps_the_window(client):
    body = client.get(f"/county/{_slug(client)}?date_from=1275&date_to=1276").text
    sorts = re.findall(r'<a href="\?([^"]*)sort=year-desc"', body)
    assert sorts, "no sort links"
    assert "date_from=1275" in sorts[0], \
        f"re-sorting throws the window away: {sorts[0]!r}"
