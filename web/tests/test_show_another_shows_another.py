"""The serendipity button, and the two ways it was broken.

Owner-reported, and reported more than once before it was fixed:

  "why Not counted here. A second scan of a page this site already holds"
  "why does the show another button not work"

**Not counted here.** `/random` and the home page's featured card share a
picker, `_random_readable_entry`, whose gates asked for readable text, a
defensible date and decent OCR -- and never whether the entry was the copy
this site COUNTS. Measured through the domain 2026-09-26: one click in
twelve landed on a non-canonical duplicate, on a page that then tells the
reader it does not count. `etl.canonical.canonical_sql` is the one
predicate the lists, counts and search already use; the picker now uses it
too rather than growing a seventh hand-written gate.

**The button.** The home page is cached at the edge for seven days
(`s-maxage=604800`, measured serving at `age: 3433`, `cf-cache-status:
HIT`), so the card headed "A random entry" was one frozen card for every
reader for up to a week, and the control beside it could not change it.
`/api/random` returns the same card as JSON, `no-store`, and the page swaps
it in place. The plain link is untouched and still works without
JavaScript.

THE TRAP THIS MUST NOT FALL INTO: shortening the home page's TTL. It was
tried, and Search Console measured 982,009 URLs discovered against 6,711
indexed, 0.68%.
"""
from __future__ import annotations

import re

import pytest


def _corpus_with_a_duplicate(tmp_path):
    """A corpus carrying `is_canonical`, with one readable entry marked as
    a second scan. The shipped fixture has no such column at all, so
    `canonical_sql` falls back and the real path is never exercised -- a
    test that skips past the fault it is for is the failure this file
    exists to prevent."""
    import sqlite3
    from web.tests.conftest import build_test_db
    db = tmp_path / "canon.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.execute("ALTER TABLE entries ADD COLUMN is_canonical INTEGER DEFAULT 1")
    # THE DUPLICATE MUST BE AN ENTRY THE PICKER WOULD OTHERWISE SERVE, or
    # the canonical gate is not what excludes it and the test proves
    # nothing. The first version marked id=3, which is 105 characters and
    # fails the >=120 length gate anyway: removing the canonical gate
    # entirely still passed. Chosen by the other gates here, so the fixture
    # cannot drift out from under it.
    eligible = [r[0] for r in conn.execute(
        "SELECT id FROM entries"
        " WHERE entry_text IS NOT NULL AND length(entry_text) >= 120"
        "   AND entry_text NOT LIKE '[m.%' AND entry_text NOT LIKE 'The like%'"
        "   AND entry_date IS NOT NULL"
        "   AND COALESCE(date_confidence,'') <> 'uncertain'"
        " ORDER BY id")]
    assert len(eligible) >= 2, (
        f"the fixture offers {len(eligible)} servable entries; this test"
        " needs one to mark as a duplicate and at least one to serve")
    dupe_id = eligible[0]
    conn.execute("UPDATE entries SET is_canonical = 0 WHERE id = ?", (dupe_id,))
    conn.commit()
    duplicate = conn.execute("SELECT slug FROM entries WHERE id = ?",
                             (dupe_id,)).fetchone()[0]
    keep = [r[0] for r in conn.execute(
        "SELECT slug FROM entries WHERE is_canonical = 1")]
    conn.close()
    return db, duplicate, keep


def _client_on(db, monkeypatch):
    from starlette.testclient import TestClient
    from web.tests.conftest import TEST_SECRET
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def test_the_random_jump_never_lands_on_a_second_scan(tmp_path, monkeypatch):
    """The reported bug, reproduced and then prevented. A non-canonical
    entry greets the reader with "Not counted here. A second scan of a page
    this site already holds", so the serendipity button must never send
    anyone to one."""
    db, duplicate, keep = _corpus_with_a_duplicate(tmp_path)
    with _client_on(db, monkeypatch) as c:
        landed = set()
        for _ in range(40):
            r = c.get("/random", follow_redirects=False)
            if r.status_code == 303:
                landed.add(r.headers["location"].rsplit("/entry/", 1)[-1])
    assert landed, "the picker served nothing at all"
    assert duplicate not in landed, (
        f"/random sent a reader to {duplicate!r}, which the corpus marks as"
        " a second scan of a page it already holds")
    assert landed <= set(keep), f"unexpected destinations: {landed - set(keep)}"


def test_the_featured_card_never_shows_a_second_scan(tmp_path, monkeypatch):
    """Same fault, the other caller: the home page picks with the same
    gates, so a duplicate could head the front page."""
    db, duplicate, _ = _corpus_with_a_duplicate(tmp_path)
    with _client_on(db, monkeypatch) as c:
        for _ in range(30):
            html = c.get("/").text
            assert f'/entry/{duplicate}"' not in html, (
                "the home page featured a second scan of a page it already"
                " holds")


def test_the_picker_asks_the_shared_canonical_question(client):
    """Read the SQL, not the sample. On a small fixture corpus every entry
    may happen to be canonical, so sampling destinations can pass over the
    fault -- the failure mode this project keeps hitting. This asserts the
    predicate is actually in the gate."""
    import inspect
    from web.routes import entry as entry_routes
    src = inspect.getsource(entry_routes)
    gate = src[src.index("def _feature_where"):src.index("_readable_cache")]
    assert "canonical_sql" in gate, (
        "the featured/random picker does not apply the canonical predicate,"
        " so it can serve a duplicate scan the site itself disowns")


def test_api_random_returns_a_card(client):
    r = client.get("/api/random")
    if r.status_code == 404:
        pytest.skip("no entries in this corpus")
    assert r.status_code == 200
    d = r.json()
    for key in ("slug", "title", "note", "entry_date", "place", "random"):
        assert key in d, f"the card has no {key!r}: {sorted(d)}"
    assert d["slug"], "a card with no entry to link to"


def test_api_random_is_never_cached(client):
    """`/random` carries no-store because the CDN rule caches redirects.
    The JSON has exactly the same problem and for exactly the same reason:
    a cached "random" is the bug, not the fix."""
    r = client.get("/api/random")
    if r.status_code == 404:
        pytest.skip("no entries in this corpus")
    assert "no-store" in r.headers.get("cache-control", ""), (
        "/api/random is cacheable, so every reader would share one random"
        f" card: {r.headers.get('cache-control')!r}")


def test_the_card_is_built_in_one_place(client):
    """The page and the button must not drift about what a featured entry
    looks like. Both call web.featured.card."""
    import inspect
    from web.routes import site as site_routes
    from web.routes import entry as entry_routes
    assert "featured_card(" in inspect.getsource(site_routes)
    assert "featured_card(" in inspect.getsource(entry_routes)


def test_the_button_still_works_without_javascript(client):
    """The enhancement must be an enhancement. The plain anchor to /random
    stays, so a reader with no JS still gets a fresh entry."""
    html = client.get("/").text
    if "Show another" not in html:
        pytest.skip("this corpus renders no random card")
    assert re.search(r'<a href="/random"[^>]*>Show another</a>', html), (
        "the plain link is gone, so the control now needs JavaScript")


def test_the_card_carries_the_hooks_the_script_needs(client):
    """If the markup and the script disagree the button silently does
    nothing, which is precisely how this was reported."""
    html = client.get("/").text
    if "Show another" not in html:
        pytest.skip("this corpus renders no random card")
    assert 'id="featured-card"' in html
    assert 'id="show-another"' in html
    for hook in ("link", "note", "place", "when"):
        assert f'data-f="{hook}"' in html, (
            f"the script rewrites [data-f=\"{hook}\"] and the card has no"
            " such element")


def test_the_home_page_stays_cacheable(client):
    """The trap. Making the card fresh by shortening the page's TTL cost
    982,009 URLs discovered against 6,711 indexed. The page is cached; the
    CARD is fetched."""
    r = client.get("/")
    cc = r.headers.get("cache-control", "")
    if "s-maxage" not in cc:
        pytest.skip("no edge TTL set in this configuration")
    m = re.search(r"s-maxage=(\d+)", cc)
    assert int(m.group(1)) >= 3600, (
        f"the home page's edge TTL is {m.group(1)}s. Shortening it is not"
        " how the random card is kept fresh; /api/random is.")
