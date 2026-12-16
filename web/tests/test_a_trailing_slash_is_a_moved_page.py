"""/about/ moves to /about for good (301), and no other redirect changes.

SEO audit, 10 December 2026, item 23: the router answered /about/ and
/entry/x/ with 307, a temporary move, so a crawler keeps asking the slashed
address. /aalt/ is a page of its own and stays one.
"""
from __future__ import annotations

import pytest


@pytest.mark.parametrize("asked, lands", [
    ("/about/", "/about"),
    ("/entry/patent-edw1-vol1-1/?q=grant", "/entry/patent-edw1-vol1-1?q=grant"),
])
def test_a_slashed_address_moves_for_good(client, asked, lands):
    r = client.get(asked, follow_redirects=False)
    assert r.status_code == 301, r.status_code
    assert r.headers["location"].endswith(lands), r.headers["location"]


def test_a_page_at_a_slashed_address_is_not_moved(client):
    assert client.get("/aalt/", follow_redirects=False).status_code != 301


def test_another_temporary_redirect_stays_temporary(db_path, monkeypatch):
    from fastapi.responses import RedirectResponse
    from starlette.testclient import TestClient
    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", "test-secret-not-for-production")
    from web.app import create_app
    app = create_app()

    @app.get("/__away")
    def away():
        return RedirectResponse("/about")             # a 307 of its own

    with TestClient(app) as c:
        assert c.get("/__away", follow_redirects=False).status_code == 307
