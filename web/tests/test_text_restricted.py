"""TEXT_RESTRICTED mode: the inference layer stays, the full REF text is held."""
import re
import pytest
from starlette.testclient import TestClient
from web.tests.conftest import TEST_SECRET


@pytest.fixture()
def restricted_client(db_path, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db_path))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    monkeypatch.setenv("TEXT_RESTRICTED", "1")
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def _an_entry_slug(client):
    m = re.search(r'/entry/([a-z0-9-]+)', client.get("/search?q=the").text)
    return m.group(1) if m else None


def test_entry_page_withholds_full_text(restricted_client, client):
    slug = _an_entry_slug(client)
    if not slug:
        pytest.skip("no entry in fixture")
    full = client.get(f"/entry/{slug}").text
    restricted = restricted_client.get(f"/entry/{slug}").text
    # the restricted page must explain the policy and still link to REF
    assert "not reproduced on this site" in restricted
    assert "the reference edition" in restricted
    # ...and it must be shorter than the unrestricted page (full body removed).
    # Only meaningful for an entry longer than the 200-character snippet that
    # restricted mode does publish: on a shorter one the snippet IS the whole
    # text, and the pages can come out the same size while the restriction is
    # working exactly as designed.
    import sqlite3
    conn = sqlite3.connect(client.app.state.settings.db_path)
    body = conn.execute("SELECT entry_text FROM entries WHERE slug=?",
                        (slug,)).fetchone()[0] or ""
    conn.close()
    if len(body) <= 200:
        pytest.skip("entry is shorter than the snippet restricted mode publishes")
    assert len(restricted) < len(full)


def test_restricted_hides_sequential_nav(restricted_client, client):
    slug = _an_entry_slug(client)
    if not slug:
        pytest.skip("no entry in fixture")
    # restricted mode must never offer the prev/next-in-volume walk, so the
    # corpus can't be read end-to-end
    assert "prevnext" not in restricted_client.get(f"/entry/{slug}").text


def test_csv_export_drops_text_column(restricted_client):
    r = restricted_client.get("/search/export.csv?q=the")
    assert r.status_code == 200
    header = r.text.splitlines()[0]
    assert "entry_text" not in header
    assert "source_url" in header   # metadata + source link kept, text dropped


def test_api_entry_no_full_text(restricted_client, client):
    slug = _an_entry_slug(client)
    if not slug:
        pytest.skip("no entry in fixture")
    d = restricted_client.get(f"/api/entry/{slug}").json()
    assert "entry_text" not in d
    assert d.get("text_restricted") is True


def test_default_mode_still_serves_text(client):
    slug = _an_entry_slug(client)
    if slug:
        d = client.get(f"/api/entry/{slug}").json()
        assert "entry_text" in d   # unrestricted default unchanged
