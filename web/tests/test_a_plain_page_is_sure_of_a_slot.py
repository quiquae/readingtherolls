"""When busy, a view of a page waits; the page itself is sure of a slot.

One pool served every request, so in the busy hours of 9 and 10 December
plain pages were refused 90.3 to 94.5% of the time, like the query-string
views around them that made 85.8% of the requests
(docs/review/2026-12-10-what-the-site-sheds.md). Views now hold at most three
quarters of the slots. Here: four slots, three held by views.
"""
from __future__ import annotations

import asyncio
import threading
import time

import pytest
from starlette.testclient import TestClient


@pytest.fixture()
def four_slots(db_path, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", "test-secret-not-for-production")
    monkeypatch.setenv("ROLLS_MAX_CONCURRENCY", "2")     # 2 x 2: four slots
    monkeypatch.setenv("ROLLS_MAX_WAIT_SECONDS", "0.3")
    from web.app import create_app
    app = create_app()

    @app.get("/__hold")
    async def hold():
        await asyncio.sleep(3)
        return {"ok": True}

    with TestClient(app, raise_server_exceptions=False) as c:
        held = [threading.Thread(target=lambda k=k: c.get(f"/__hold?with={k}"))
                for k in range(3)]
        for h in held:
            h.start()
        time.sleep(0.5)
        try:
            yield c
        finally:
            for h in held:
                h.join()


def test_a_fourth_view_waits_its_turn(four_slots):
    assert four_slots.get("/__hold?with=4").status_code == 503


@pytest.mark.parametrize("path", ["/about", "/about?page=2"])
def test_the_page_itself_is_served(four_slots, path):
    assert four_slots.get(path).status_code == 200
