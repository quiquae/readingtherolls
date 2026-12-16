"""A page's BreadcrumbList is the trail its crumbs draw, word for word.

SEO audit, 10 December 2026, item 20: subject, family, office, reign and
county pages carried no JSON-LD, so a search result could not show where
the page sits. Each now does, and this holds the record to the crumbs the
reader sees, so the two cannot drift apart.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sqlite3

import pytest

NAV = re.compile(r'<nav class="crumbs"[^>]*>(.*?)</nav>', re.S)
LD = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


def _crumbs(page: str) -> list[str]:
    nav = NAV.search(page)
    assert nav, "no crumbs on the page"
    text = html.unescape(re.sub(r"<[^>]+>", "", nav.group(1)))
    return [" ".join(p.split()) for p in text.split("›") if p.strip()]


def _trail(page: str) -> list[str]:
    for block in LD.findall(page):
        data = json.loads(block)
        for record in (data if isinstance(data, list) else [data]):
            if record.get("@type") == "BreadcrumbList":
                return [i["name"] for i in record["itemListElement"]]
    raise AssertionError("no BreadcrumbList on the page")


@pytest.fixture()
def office_client(db_path, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from etl import offices
    p = tmp_path / "office.db"
    shutil.copy(db_path, p)
    con = sqlite3.connect(p)
    offices.ensure_schema(con)
    con.execute("INSERT INTO offices (id, slug, canonical_name, title, of_place)"
                " VALUES (1, 'prior-of-dunstaple', 'Prior of Dunstaple', 'Prior',"
                " 'Dunstaple')")
    con.commit()
    con.close()
    monkeypatch.setenv("ROLLS_DB", str(p))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-trails")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        yield c


@pytest.mark.parametrize("path", ["/king/edw1", "/county/kent", "/family/sakvl"])
def test_a_page_and_its_record_name_one_trail(client, path):
    page = client.get(path).text
    assert _trail(page) == _crumbs(page)


def test_an_office_names_its_trail(office_client):
    page = office_client.get("/office/prior-of-dunstaple").text
    assert _trail(page) == _crumbs(page) == [
        "People", "Titles and offices", "Prior of Dunstaple"]


def test_a_subject_names_its_trail_from_the_subjects(subjects_client):
    page = subjects_client.get("/tag/alpha").text
    assert _trail(page) == _crumbs(page) == [
        "Subjects", "Tenure", "Landholding", "Alpha"]
