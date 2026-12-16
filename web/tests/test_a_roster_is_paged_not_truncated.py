"""An office roster is drawn a page at a time, and no holder is lost.

7,739 people are recorded as "clerk" and the page put every one of them in
one response: 2,069,618 bytes of HTML, a two-megabyte download to read one
office. Six other offices hold more than a thousand.

The danger is the fix itself. A truncated list looks exactly like a
complete one, and this template already carries a comment about the last
time its count lied. So the rule these tests hold is: bound what is DRAWN,
never what is COUNTED, and keep every holder reachable.

The shared fixture corpus records no offices, so this builds its own with a
roster two and a half pages long. A test that skips protects nothing.
"""
from __future__ import annotations

import re
import sqlite3

import pytest

from etl import offices as etl_offices
from web.tests.conftest import TEST_SECRET, build_test_db

HOLDERS = 250            # 2.5 pages at the route's 100
SLUG = "clerk-of-the-test"


@pytest.fixture(scope="module")
def roster_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("roster") / "roster.db"
    build_test_db(path)
    c = sqlite3.connect(str(path))
    # the office tables are minted by the ETL, not by db/schema_sqlite.sql,
    # and this asks the one function that mints them rather than restating
    # its DDL the way three other tests in this repo do
    etl_offices.ensure_schema(c)
    c.execute("INSERT INTO offices (id, slug, canonical_name, title,"
              " holder_count) VALUES (900, ?, 'Clerk of the Test',"
              " 'clerk', ?)", (SLUG, HOLDERS))
    for i in range(HOLDERS):
        pid = 9000 + i
        # ordered names so a missing page is a visible gap, not a reshuffle
        c.execute("INSERT INTO persons (id, slug, canonical_name,"
                  " display_name, entry_count) VALUES (?, ?, ?, ?, 1)",
                  (pid, f"holder-{i:04d}", f"Holder {i:04d}",
                   f"Holder {i:04d}"))
        c.execute("INSERT INTO office_holders (office_id, person_id,"
                  " first_date, last_date, entry_count)"
                  " VALUES (900, ?, ?, ?, 1)",
                  (pid, f"{1280 + i % 40}-01-01", f"{1281 + i % 40}-01-01"))
    c.commit()
    c.close()
    return path


@pytest.fixture()
def client(roster_db, monkeypatch):
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(roster_db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _rows(html: str) -> list[str]:
    """The person slugs the roster actually drew."""
    body = html.split('class="roster', 1)[-1].split("</ol>", 1)[0]
    return re.findall(r'<li id="h-([^"]+)"', body)


def _stated_total(html: str) -> int:
    m = re.search(r"([\d,]+) recorded holder", html)
    assert m, "the page no longer states how many holders the office has"
    return int(m.group(1).replace(",", ""))


def test_the_roster_is_drawn_a_page_at_a_time(client):
    r = client.get(f"/office/{SLUG}")
    assert r.status_code == 200
    drawn = len(_rows(r.text))
    assert 0 < drawn < HOLDERS, (
        f"the whole roster of {HOLDERS} was drawn in one response ({drawn}"
        " rows); this is the two-megabyte page")


def test_the_count_describes_the_office_not_the_page(client):
    """`holders | length` is the size of the slice; the sentence is about the
    office. Reading the count off the drawn rows is how "100 recorded
    holders" gets printed over an office held by 7,739."""
    r = client.get(f"/office/{SLUG}")
    assert _stated_total(r.text) == HOLDERS, (
        "the count is being read off the page rather than off the office")


def test_every_holder_is_reachable_by_walking_the_pages(client):
    """The page size is a BOUND, not a drop: what it leaves off page one is
    on page two, and the pages end."""
    seen: list[str] = []
    page = 1
    while page <= 50:                      # a backstop, not the real limit
        r = client.get(f"/office/{SLUG}?page={page}")
        assert r.status_code == 200, f"page {page} of the roster is not served"
        seen.extend(_rows(r.text))
        if 'rel="next"' not in r.text:
            break
        page += 1
    assert len(set(seen)) == len(seen), "a holder is drawn on two pages"
    assert len(seen) == HOLDERS, (
        f"walking every page found {len(seen)} holders of {HOLDERS}:"
        " the roster is truncated, not paged")


def test_the_pager_is_offered_when_there_is_more_to_see(client):
    r = client.get(f"/office/{SLUG}")
    assert 'rel="next"' in r.text, \
        "a roster longer than a page offers no way to the rest of it"


def test_a_page_past_the_end_lands_on_the_last_one(client):
    """Never a 500 and never an empty roster: an out-of-range page is a
    reader mistyping a URL, and the honest answer is the last real page."""
    r = client.get(f"/office/{SLUG}?page=9999")
    assert r.status_code == 200
    assert _rows(r.text), "a page past the end drew an empty roster"


@pytest.mark.parametrize("bad", ["0", "-3"])
def test_a_nonsense_page_is_refused_or_corrected(client, bad):
    r = client.get(f"/office/{SLUG}?page={bad}")
    # 400 is the site's own "Bad request" page; FastAPI's raw 422 JSON
    # no longer reaches a browser (web/app.py validation_exc_handler).
    assert r.status_code in (200, 400), f"page={bad} gave {r.status_code}"
    if r.status_code == 200:
        assert _rows(r.text), f"page={bad} drew an empty roster"


def test_a_short_roster_is_not_paged_at_all(client, roster_db):
    """One office, one page, no pager: the fix must not put furniture on the
    8,494 offices that never had the problem."""
    c = sqlite3.connect(str(roster_db))
    c.execute("INSERT INTO offices (id, slug, canonical_name, title,"
              " holder_count) VALUES (901, 'reeve-of-the-test',"
              " 'Reeve of the Test', 'reeve', 1)")
    c.execute("INSERT INTO office_holders (office_id, person_id, first_date,"
              " last_date, entry_count) VALUES (901, 9000, '1290-01-01',"
              " '1291-01-01', 1)")
    c.commit()
    c.close()
    r = client.get("/office/reeve-of-the-test")
    assert r.status_code == 200
    assert 'rel="next"' not in r.text, "a one-page roster was given a pager"
    assert _stated_total(r.text) == 1
