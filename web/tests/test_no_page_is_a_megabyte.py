"""No page hands a reader the whole corpus in one response.

`/office/clerk` was 2,069,776 bytes: 7,647 holders, every one of them in
one document, because nothing anywhere said a page has a size. It was
found by measuring pages one afternoon, which is not a method -- the next
unbounded list will be added by someone who never measured.

So this is the guard that would have caught it without anyone suspecting
it. It builds a corpus deliberately lopsided -- one office, one person and
one place carrying thousands of rows each -- and asks every page type that
touches them how big it is. A page that draws its list whole fails; a page
that draws a page of it and offers a pager passes.

The budget is in bytes because bytes are what a reader on a phone pays.
BULK is the number of rows in the stress corpus: it has to be high enough
that an unpaged list clears the budget on its own, or the test would pass
over the very fault it exists to catch. The proof that it does not is in
the commit that added it -- removing the office roster's pagination fails
this file.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import offices as etl_offices
from web.tests.conftest import TEST_SECRET, build_test_db

BULK = 3000
BUDGET = 400_000          # bytes of HTML for any one page
BIG_OFFICE = "office-under-test"
BIG_PERSON = "person-under-test"
BIG_PLACE = "place-under-test"


@pytest.fixture(scope="module")
def bulky_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("bulk") / "bulk.db"
    build_test_db(path)
    c = sqlite3.connect(str(path))
    etl_offices.ensure_schema(c)

    c.execute("INSERT INTO offices (id, slug, canonical_name, title,"
              " holder_count) VALUES (800, ?, 'Office Under Test', 'clerk', ?)",
              (BIG_OFFICE, BULK))
    c.execute("INSERT INTO locations (id, slug, canonical_name, county,"
              " entry_count) VALUES (800, ?, 'Place Under Test', 'Middlesex',"
              " ?)", (BIG_PLACE, BULK))
    c.execute("INSERT INTO persons (id, slug, canonical_name, display_name,"
              " entry_count, n_entries) VALUES (800, ?, 'Person Under Test',"
              " 'Person Under Test', ?, ?)", (BIG_PERSON, BULK, BULK))

    text = ("Grant to the abbot and convent of a messuage and two carucates"
            " of land, with the appurtenances, rendering yearly at the"
            " Exchequer the sum of forty shillings. ") * 2
    for i in range(BULK):
        eid = 800000 + i
        c.execute("INSERT INTO entries (id, slug, volume_id, roll_type_id,"
                  " monarch_id, entry_date, year, entry_text, location_id,"
                  " primary_type, source, source_url) VALUES"
                  " (?, ?, 1, 1, 1, ?, ?, ?, 800, 'grant', 'ia', ?)",
                  (eid, f"bulk-entry-{i:05d}", f"{1280 + i % 20}-03-04",
                   1280 + i % 20, f"[{i}] " + text,
                   f"https://example.invalid/{i}"))
        c.execute("INSERT INTO entry_persons (entry_id, person_id)"
                  " VALUES (?, 800)", (eid,))
        pid = 800000 + i
        c.execute("INSERT INTO persons (id, slug, canonical_name,"
                  " display_name, entry_count) VALUES (?, ?, ?, ?, 1)",
                  (pid, f"bulk-holder-{i:05d}", f"Bulk Holder {i:05d}",
                   f"Bulk Holder {i:05d}"))
        c.execute("INSERT INTO office_holders (office_id, person_id,"
                  " first_date, last_date, entry_count) VALUES (800, ?, ?, ?, 1)",
                  (pid, f"{1280 + i % 20}-01-01", f"{1281 + i % 20}-01-01"))
    c.commit()
    c.close()
    return path


@pytest.fixture(scope="module")
def bulky_client(bulky_db):
    import os
    from starlette.testclient import TestClient
    os.environ["ROLLS_DB"] = str(bulky_db)
    os.environ["APP_SECRET"] = TEST_SECRET
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c
    os.environ.pop("ROLLS_DB", None)


PAGES = [
    f"/office/{BIG_OFFICE}",
    f"/person/{BIG_PERSON}",
    f"/person/{BIG_PERSON}/entries",
    f"/place/{BIG_PLACE}",
    "/people",
    "/places",
    "/titles",
    "/kings",
    "/counties",
    "/search?q=carucates",
    "/browse",
]


@pytest.mark.parametrize("path", PAGES)
def test_a_page_stays_within_its_budget(bulky_client, path):
    r = bulky_client.get(path)
    assert r.status_code in (200, 301, 302, 404), f"{path} -> {r.status_code}"
    if r.status_code != 200:
        return
    size = len(r.content)
    assert size <= BUDGET, (
        f"{path} is {size:,} bytes against a {BUDGET:,} budget, on a corpus"
        f" holding {BULK:,} rows. Either it draws its whole list, or the"
        " budget needs raising deliberately and with a reason.")


def test_the_stress_corpus_is_big_enough_to_catch_an_unpaged_list():
    """A budget test on a fixture too small to exceed the budget passes
    whatever the code does. This states the arithmetic that stops that:
    3,000 rows at even 150 bytes of markup each is 450,000, over the
    budget, so a page drawing all of them cannot slip through."""
    assert BULK * 150 > BUDGET, (
        "the stress corpus can no longer blow the budget; raise BULK or"
        " this whole file is decorative")
