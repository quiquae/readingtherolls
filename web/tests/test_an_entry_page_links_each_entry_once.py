"""An entry page links each other entry once, in one wording.

"Entries like this one" is a sample of entries sharing rare words, found
before the page knew the rest of itself. On 12 December 2026, 10 of 200
random multi-act pages named one entry two ways: a second reading listed
the writ's own other scan under "Not the same act" beside "Read the other
scan", and a small place's "Everything else at" list and the sample named
the same entry by its date and by its opening words. Here entry 5 is a
second scan of entry 4, and the sample is made to offer both.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest

from web.tests.test_one_link_per_destination import two_worded

CARD = re.compile(r"<h2>Entries like this one</h2>(.*?)</section>", re.S)
PLACE = re.compile(r"<h2>Everything else at .*?</h2>(.*?)</section>", re.S)


@pytest.fixture()
def page(db_path, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from etl import identity
    import web.searchlib
    p = tmp_path / "once.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    con.executescript(identity.SCHEMA)
    con.executemany("INSERT INTO entry_identity VALUES (?, 'g4', 'pinned', ?, 'f')",
                    [(4, 1), (5, 0)])
    con.execute("ALTER TABLE entries ADD COLUMN like_of_entry_id INTEGER")
    con.execute("UPDATE entries SET like_of_entry_id = 1 WHERE id = 3")
    con.commit()
    rows = {r["id"]: dict(r) for r in (lambda c: (setattr(c, "row_factory", sqlite3.Row), c)[1])(con).execute(
        "SELECT e.id, e.slug, e.entry_date, e.primary_type, NULL AS location_name,"
        " NULL AS head, NULL AS volume_code, e.location_id FROM entries e")}
    con.close()
    offered = {"ids": []}

    def sample(conn, entry_id, text, limit=5, exclude=()):
        """The real query leaves `exclude` out; so does this."""
        return [rows[i] for i in offered["ids"] if i not in set(exclude)], ["word"]
    monkeypatch.setattr(web.searchlib, "similar_entries", sample)
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-one-link")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c, rows, offered


def test_a_second_reading_does_not_offer_its_own_writ_as_like_it(page):
    client, rows, offered = page
    offered["ids"] = [4, 2]
    html = client.get(f"/entry/{rows[5]['slug']}").text
    card = CARD.search(html).group(1)
    assert f'href="/entry/{rows[4]["slug"]}"' not in card
    assert f'href="/entry/{rows[2]["slug"]}"' in card
    assert not two_worded(html)


def test_an_entry_the_place_list_names_is_not_offered_again(page):
    client, rows, offered = page
    here = rows[1]
    same = [i for i, r in rows.items() if i != 1 and r["location_id"] == here["location_id"]]
    listed = PLACE.search(client.get(f"/entry/{here['slug']}").text)
    assert listed, "the page has no list of the place's other entries"
    named = [i for i in same if f'href="/entry/{rows[i]["slug"]}"' in listed.group(1)]
    assert named, "the place list names none of the place's other entries"
    offered["ids"] = named
    html = client.get(f"/entry/{here['slug']}").text
    card = CARD.search(html)
    assert card is None or f'href="/entry/{rows[named[0]]["slug"]}"' not in card.group(1)
    assert not two_worded(html), two_worded(html)


def test_the_like_is_not_offered_again(page):
    """Entry 3 repeats entry 1's grant: entry 1's page links it under
    "Repeated as the like", so the sample leaves it out."""
    client, rows, offered = page
    offered["ids"] = [3]
    html = client.get(f"/entry/{rows[1]['slug']}").text
    like = re.search(r"Repeated as <em>.the like.</em>(.*?)</p>", html, re.S)
    assert like and f'href="/entry/{rows[3]["slug"]}"' in like.group(1)
    card = CARD.search(html)
    assert card is None or f'href="/entry/{rows[3]["slug"]}"' not in card.group(1)
    assert not two_worded(html), two_worded(html)
