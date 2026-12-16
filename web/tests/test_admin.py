"""Admin guard: token required, CSRF on POST, localhost fallback messaging."""
from .conftest import TEST_ADMIN_TOKEN


def test_admin_requires_token(client):
    assert client.get("/admin/flags").status_code == 403
    assert client.get("/admin/flags", params={"token": "wrong"}).status_code == 403


def test_admin_with_token(client):
    r = client.get("/admin/flags", params={"token": TEST_ADMIN_TOKEN})
    assert r.status_code == 200
    assert "Flagged data issues" in r.text


def test_admin_with_header(client):
    r = client.get("/admin/flags", headers={"X-Admin-Token": TEST_ADMIN_TOKEN})
    assert r.status_code == 200


def test_admin_post_requires_csrf(client, db_path):
    import pathlib as _p
    import sqlite3
    # reader input is a separate database from the corpus, by design
    conn = sqlite3.connect(str(_p.Path(db_path).parent / "reports.db"))
    conn.execute("INSERT INTO flags (kind, target_slug, issue_type, note,"
                 " status) VALUES ('entry', 'patent-edw1-vol1-1', 'other',"
                 " 'csrf test', 'open')")
    conn.commit()
    flag_id = conn.execute("SELECT MAX(id) FROM flags").fetchone()[0]
    conn.close()

    # missing/bad CSRF -> 403 even with a valid admin token
    r = client.post(f"/admin/flags/{flag_id}",
                    data={"action": "resolve", "csrf": "bad",
                          "token": TEST_ADMIN_TOKEN})
    assert r.status_code == 403

    # fetch the page to learn the CSRF token, then resolve
    page = client.get("/admin/flags", params={"token": TEST_ADMIN_TOKEN}).text
    import re
    m = re.search(r'name="csrf" value="([0-9a-f]{64})"', page)
    assert m, "csrf token not found in admin page"
    r = client.post(f"/admin/flags/{flag_id}",
                    data={"action": "resolve", "csrf": m.group(1),
                          "token": TEST_ADMIN_TOKEN},
                    follow_redirects=False)
    assert r.status_code == 303

    conn = sqlite3.connect(str(_p.Path(db_path).parent / "reports.db"))
    status = conn.execute("SELECT status FROM flags WHERE id = ?",
                          (flag_id,)).fetchone()[0]
    conn.close()
    assert status == "resolved"


def test_admin_localhost_mode_blocks_remote(client_no_admin_token):
    # TestClient's synthetic client IP is 'testclient', not 127.0.0.1, so the
    # loopback-only guard must reject it.
    r = client_no_admin_token.get("/admin/flags")
    assert r.status_code == 403
    assert "127.0.0.1" in r.text


def test_admin_localhost_mode_blocks_proxied(client_no_admin_token):
    # Behind a tunnel every visitor arrives as 127.0.0.1, so a proxy-injected
    # forwarding header must fail closed even if the client IP looks local.
    for hdr in ("X-Forwarded-For", "CF-Connecting-IP", "Ngrok-Trace-Id"):
        r = client_no_admin_token.get("/admin/flags", headers={hdr: "203.0.113.7"})
        assert r.status_code == 403, f"{hdr} should be blocked without a token"
