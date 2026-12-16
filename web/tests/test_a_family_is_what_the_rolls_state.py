"""A person's family page holds only the ties the calendars state.

Two generations up and two down (web.family): a grandparent is a parent's
stated parent; a record tied to itself (8,661 of the corpus's 51,986 parent
rows) and a bare forename are left out; an uncertain reading says so; each
tie links the entries naming both. The GEDCOM download is the same family,
every link resolving and every family citing an entry.
"""
from __future__ import annotations

import re
import sqlite3

import pytest
from starlette.testclient import TestClient

from web.tests.conftest import TEST_SECRET, build_test_db

PEOPLE = [  # id, slug, name, unidentified
    (70, "warin-de-test", "Warin de Test", 0),
    (71, "william-de-test", "William de Test", 0),
    (72, "hugh-de-test", "Hugh de Test", 0),
    (73, "isabel-de-test", "Isabel de Test", 0),
    (74, "richard-de-test", "Richard de Test", 0),
    (75, "john-de-test", "John de Test", 0),
    (76, "joan", "Joan", 1),
    (77, "alan-de-test", "Alan de Test", 0),
]
# (person, role, related, entry, uncertain): each clause written both ways,
# as etl.people writes it
TIES = [
    (71, "son", 70, 1, 0), (70, "parent", 71, 1, 0),      # William son of Warin
    (72, "son", 71, 2, 0), (71, "parent", 72, 2, 0),      # Hugh son of William
    (72, "husband", 73, 3, 0), (73, "wife", 72, 3, 0),    # Hugh married Isabel
    (74, "son", 72, 4, 1), (72, "parent", 74, 4, 1),      # Richard son of Hugh, doubtful
    (75, "son", 74, 5, 0), (74, "parent", 75, 5, 0),      # John son of Richard
    (76, "daughter", 72, 5, 0), (72, "parent", 76, 5, 0),  # "Joan", a bare forename
    (72, "parent", 72, 1, 0),                             # a record its own father
]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db = tmp_path / "family.db"
    build_test_db(db)
    c = sqlite3.connect(db)
    cols = {r[1] for r in c.execute("PRAGMA table_info(persons)")}
    if "unidentified" not in cols:
        c.execute("ALTER TABLE persons ADD COLUMN unidentified INTEGER DEFAULT 0")
    for pid, slug, name, unid in PEOPLE:
        fore, _, sur = name.partition(" ")
        c.execute("INSERT INTO persons (id, slug, canonical_name, display_name, status,"
                  " entry_count, forename, surname, unidentified)"
                  " VALUES (?,?,?,?,'candidate',1,?,?,?)",
                  (pid, slug, name, name, fore, sur or None, unid))
    rcols = {r[1] for r in c.execute("PRAGMA table_info(person_relationships)")}
    if "inferred" not in rcols:
        c.execute("ALTER TABLE person_relationships ADD COLUMN inferred INTEGER DEFAULT 0")
    for pid, role, rel, eid, unc in TIES:
        # the clause as read (inferred 0); its mirror is etl.people's (1)
        mirror = int(role in ("parent", "wife"))
        c.execute("INSERT INTO person_relationships (person_id, role, related_name,"
                  " related_person_id, entry_id, confidence, uncertain, inferred)"
                  " VALUES (?,?,?,?,?,0.7,?,?)", (pid, role, None, rel, eid, unc, mirror))
    c.commit()
    c.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as tc:
        yield tc


def rows(html: str) -> dict:
    """Row heading -> the names on that row's cards."""
    out = {}
    for head, body in re.findall(
            r'<h2 class="tree-h">(.*?)</h2>\s*<ul class="tree-cards">(.*?)</ul>',
            html, re.S):
        out[head] = re.findall(r'class="tcard-name"[^>]*>([^<]+)</a>', body)
    return out


def test_two_generations_each_way(client):
    got = rows(client.get("/person/hugh-de-test/family").text)
    assert got == {"Grandparents": ["Warin de Test"], "Parents": ["William de Test"],
                   "Married": ["Isabel de Test"], "Children": ["Richard de Test"],
                   "Grandchildren": ["John de Test"]}


def test_a_self_tie_and_a_bare_forename_are_left_out(client):
    page = client.get("/person/hugh-de-test/family").text
    assert "Joan" not in page
    assert page.count('class="tcard-name"') == 5    # Hugh is the page, not a card


def test_a_doubtful_tie_says_so_and_each_tie_reaches_its_entries(client):
    page = client.get("/person/hugh-de-test/family").text
    card = re.search(r'<li class="tcard[^"]*">(?:(?!</li>).)*Richard de Test(?:(?!</li>).)*</li>',
                     page, re.S).group(0)
    assert "badge-uncertain" in card and "is-uncertain" in card
    assert 'href="/person/richard-de-test/entries?with=hugh-de-test"' in card
    assert "married" in page and 'href="/person/hugh-de-test/entries?with=isabel-de-test"' in page


def test_the_count_is_the_cards_shown(client):
    page = client.get("/person/hugh-de-test/family").text
    assert "5 relatives the calendars name" in page    # four relatives and a wife


def test_the_page_is_not_indexed(client):
    page = client.get("/person/hugh-de-test/family").text
    assert '<meta name="robots" content="noindex, follow">' in page
    assert "Disallow: /person/*/family" in client.get("/robots.txt").text


def test_no_family_says_so_and_offers_no_file(client):
    page = client.get("/person/alan-de-test/family")
    assert page.status_code == 200
    assert "state no parent, child or marriage" in page.text
    assert "family.ged" not in page.text
    assert client.get("/person/alan-de-test/family.ged").status_code == 404
    assert client.get("/person/nobody-at-all/family").status_code == 404


def test_the_gedcom_is_the_same_family(client):
    r = client.get("/person/hugh-de-test/family.ged")
    assert r.status_code == 200
    assert 'attachment; filename="hugh-de-test-family.ged"' == r.headers["content-disposition"]
    ged = r.text
    lines = ged.splitlines()
    assert lines[0] == "0 HEAD" and lines[-1] == "0 TRLR"
    assert "2 VERS 5.5.1" in lines and "1 CHAR UTF-8" in lines
    defined = set(re.findall(r"^0 (@[IFS]\d+@) ", ged, re.M))
    used = set(re.findall(r"^\d (?:HUSB|WIFE|CHIL|FAMC|FAMS|SOUR) (@[IFS]\d+@)$", ged, re.M))
    assert used <= defined, used - defined
    names = re.findall(r"^1 NAME (.+)$", ged, re.M)
    assert sorted(names) == sorted(["Warin /de Test/", "William /de Test/", "Hugh /de Test/",
                                    "Isabel /de Test/", "Richard /de Test/", "John /de Test/"])
    fams = re.split(r"^0 @F\d+@ FAM$", ged, flags=re.M)[1:]
    # four parents each with a child, and Hugh's marriage: the rolls do not
    # say Isabel is Richard's mother, so his family is Hugh's alone
    assert len(fams) == 5
    assert all("1 SOUR @S" in f for f in fams)
    assert "2 QUAY 1" in ged and "read with doubt" in ged       # Richard's tie
    assert "Joan" not in ged
    assert "1 SEX M" in ged                                     # "son", as written
