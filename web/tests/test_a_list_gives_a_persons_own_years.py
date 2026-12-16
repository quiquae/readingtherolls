"""A list that names a person gives the years their own page gives.

#508 (SEO audit, 10 December 2026, item 16) gave the person page the years
of its own entries, because persons.date_min and date_max are an envelope
that can reach past every entry. /people and /browse still printed the
envelope. Here Joan Sackville's stored envelope is widened around her one
entry; both lists must give only her entry's year.
"""
from __future__ import annotations

import re
import shutil
import sqlite3

import pytest


@pytest.fixture()
def widened(db_path, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    p = tmp_path / "widened.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    year = con.execute(
        "SELECT e.year FROM entry_persons ep JOIN entries e ON e.id = ep.entry_id"
        " JOIN persons p ON p.id = ep.person_id WHERE p.slug = 'joan-sackville'"
    ).fetchone()[0]
    con.execute("UPDATE persons SET date_min = ?, date_max = ?, entry_count = 9"
                " WHERE slug = 'joan-sackville'",
                (f"{year - 10}-01-01", f"{year + 90}-12-31"))
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-list-years")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c, year


def _around(page: str, start: str, end: str) -> str:
    i = page.index('href="/person/joan-sackville"')
    return page[page.rindex(start, 0, i):page.index(end, i)]


def test_people_gives_her_entrys_year(widened):
    client, year = widened
    row = _around(client.get("/people").text, "<tr", "</tr>")
    assert str(year) in row
    for wrong in (str(year - 10), str(year + 90)):
        assert wrong not in row, wrong


def test_browse_gives_her_entrys_year_and_count(widened):
    client, year = widened
    item = _around(client.get("/browse").text, "<li", "</li>")
    assert re.search(rf"\b1\s+entry,\s+{year}\b", item), item
    for wrong in (str(year - 10), str(year + 90)):
        assert wrong not in item, wrong
