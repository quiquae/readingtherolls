"""Launch-hardening: fail-fast secret checks, expensive-endpoint throttling,
copyright-safe production defaults, reversible feature switches."""
import pytest

from web import config


# --- production fail-fast --------------------------------------------------

def test_production_refuses_without_app_secret(monkeypatch):
    monkeypatch.setenv("PRODUCTION", "1")
    monkeypatch.delenv("APP_SECRET", raising=False)
    monkeypatch.setenv("ADMIN_TOKEN", "x")
    with pytest.raises(RuntimeError, match="APP_SECRET"):
        config.Settings().validate()


def test_production_refuses_without_admin_gate(monkeypatch):
    monkeypatch.setenv("PRODUCTION", "1")
    monkeypatch.setenv("APP_SECRET", "s")
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="ADMIN_TOKEN"):
        config.Settings().validate()


def test_production_ok_with_secret_and_admin(monkeypatch):
    monkeypatch.setenv("PRODUCTION", "1")
    monkeypatch.setenv("APP_SECRET", "s")
    monkeypatch.setenv("ADMIN_TOKEN", "t")
    config.Settings().validate()          # must not raise


def test_dev_never_fails_fast(monkeypatch):
    monkeypatch.delenv("PRODUCTION", raising=False)
    monkeypatch.setenv("SITE_BASE_URL", "http://127.0.0.1:8000")
    monkeypatch.delenv("APP_SECRET", raising=False)
    config.Settings().validate()          # dev is permissive


# --- copyright-safe defaults, reversible switches --------------------------

def test_text_restricted_defaults_on_in_production(monkeypatch):
    monkeypatch.setenv("PRODUCTION", "1")
    monkeypatch.delenv("TEXT_RESTRICTED", raising=False)
    assert config.Settings().text_restricted is True
    monkeypatch.setenv("TEXT_RESTRICTED", "0")           # reversible with permission
    assert config.Settings().text_restricted is False


def test_text_unrestricted_by_default_in_dev(monkeypatch):
    monkeypatch.delenv("PRODUCTION", raising=False)
    monkeypatch.setenv("SITE_BASE_URL", "http://127.0.0.1:8000")
    monkeypatch.delenv("TEXT_RESTRICTED", raising=False)
    assert config.Settings().text_restricted is False


def test_show_citations_is_reversible(monkeypatch):
    """On by default, and still switchable off.

    They were once hidden. That is gone: every entry now comes from public-domain
    Internet Archive scans, and a site whose stated purpose is citability must
    show a citation. The switch stays, for a source that ever needs it again.
    """
    monkeypatch.delenv("SHOW_CITATIONS", raising=False)
    assert config.Settings().show_citations is True      # on, by default
    monkeypatch.setenv("SHOW_CITATIONS", "0")
    assert config.Settings().show_citations is False     # off, if ever needed


def test_https_base_url_infers_production(monkeypatch):
    monkeypatch.delenv("PRODUCTION", raising=False)
    monkeypatch.setenv("SITE_BASE_URL", "https://patentrolls.org")
    assert config.is_production() is True


# --- DoS throttling on expensive endpoints ---------------------------------

def test_expensive_endpoint_is_throttled(client):
    # /viz is compute-heavy; the expensive bucket is 20/min/IP.
    codes = [client.get("/viz").status_code for _ in range(25)]
    assert 429 in codes                       # the throttle fires
    assert 200 in codes                       # but not before the budget is spent
    assert codes.index(429) >= 20             # ~20 allowed before the first 429


def test_cheap_endpoint_is_not_throttled(client):
    # a light page must not be caught by the expensive throttle
    codes = [client.get("/about").status_code for _ in range(25)]
    assert codes.count(200) == 25
    assert 429 not in codes


def test_security_headers_present(client):
    h = client.get("/").headers
    assert h.get("X-Content-Type-Options") == "nosniff"
    assert h.get("X-Frame-Options") == "DENY"
    assert "Permissions-Policy" in h
    assert "Content-Security-Policy" in h
