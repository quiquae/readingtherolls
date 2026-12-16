"""Retired with the SVG ring, 2026-08-15.

This file RAN circle.js in JavaScriptCore against the ring the server drew.
The connections page is a server-rendered card tree now -- the ground-up
redesign the owner asked for -- so there is no circle.js and nothing for a
canvas to drift from. What survives of this suite's job is one guard: the
page must stay whole with no script, because that is the property that made
every clipping and drift fault impossible at once.
"""
import os
import pathlib
import sqlite3

from starlette.testclient import TestClient

from web.tests.conftest import TEST_SECRET
from web.tests.test_person_circle import build_corpus

REPO = pathlib.Path(__file__).resolve().parents[2]


def test_the_connections_page_loads_no_page_script(tmp_path, monkeypatch):
    db = tmp_path / "c.db"
    build_corpus(db)
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        body = c.get("/person/hugh-le-despenser/connections").text
    for gone in ("circle.js", "cytoscape", "netcore.js", "<svg"):
        assert gone not in body, f"{gone} is back on the connections page"
    assert not (REPO / "web" / "static" / "js" / "circle.js").exists(), \
        "circle.js exists again with nothing loading it"
