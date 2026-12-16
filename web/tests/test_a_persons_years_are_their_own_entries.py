"""A person's years are the years of the entries their page lists.

SEO audit, 10 December 2026, item 16: the title, description and JSON-LD
read persons.date_min/date_max, an envelope that can reach past every entry:
/person/alice-de-warenna said "named 1265 to 1365" over one entry of 23
October 1365. Here Joan Sackville's stored envelope is widened around her
one entry; the page must give only her entry's year.
"""
from __future__ import annotations

import json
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
    con.execute("UPDATE persons SET date_min = ?, date_max = ? WHERE slug = 'joan-sackville'",
                (f"{year - 10}-01-01", f"{year + 90}-12-31"))
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-years")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c, year


def test_the_title_description_and_record_give_the_entrys_year(widened):
    client, year = widened
    page = client.get("/person/joan-sackville").text
    head = page[:page.index("</head>")]
    assert str(year) in head
    for wrong in (str(year - 10), str(year + 90)):
        assert wrong not in head, wrong
    records = []
    for m in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>',
                        page, re.S):
        j = json.loads(m)
        records += j if isinstance(j, list) else [j]
    person = [r for r in records if r.get("@type") == "Person"]
    assert person, "no Person record on the page"
    assert str(year - 10) not in json.dumps(person[0])
