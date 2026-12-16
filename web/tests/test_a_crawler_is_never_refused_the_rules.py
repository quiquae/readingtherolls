"""robots.txt is never refused, and a crawler's files outlast an error.

The SEO audit of 10 December 2026: in its hour the origin refused 87.5% of
144,339 requests with "The site is busy", and robots.txt went through the
same queue though it opens no corpus. Google stops crawling a site for twelve
hours when robots.txt answers 5xx, and the edge's copy expires hourly.
"""
from __future__ import annotations

import threading
import time

import pytest
from starlette.testclient import TestClient


@pytest.fixture()
def one_slot(db_path, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", "test-secret-not-for-production")
    monkeypatch.setenv("ROLLS_MAX_CONCURRENCY", "1")     # 2 x 1: two slots
    monkeypatch.setenv("ROLLS_MAX_WAIT_SECONDS", "0.2")
    from web.app import create_app
    app = create_app()

    @app.get("/__hold")
    def hold():
        time.sleep(2)
        return {"ok": True}

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_robots_answers_while_every_slot_is_taken(one_slot):
    held = [threading.Thread(target=lambda: one_slot.get("/__hold"))
            for _ in range(2)]
    for h in held:
        h.start()
    time.sleep(0.3)
    try:
        page = one_slot.get("/about")
        robots = one_slot.get("/robots.txt")
    finally:
        for h in held:
            h.join()
    assert page.status_code == 503, "the slot was not taken, so this proves nothing"
    assert robots.status_code == 200 and "User-agent" in robots.text


@pytest.mark.parametrize("path", ["/robots.txt", "/sitemap.xml"])
def test_a_crawlers_file_is_served_stale_rather_than_as_an_error(client, path):
    r = client.get(path)
    assert r.status_code == 200
    assert "stale-if-error=" in r.headers["cache-control"], r.headers["cache-control"]
