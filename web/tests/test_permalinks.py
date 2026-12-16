"""Old addresses keep answering, and the new ones start answering."""
import sqlite3

from web.permalinks import (STABLE_ENTRY_RE, STABLE_PERSON_RE, resolve)


def _db(tmp_path):
    p = tmp_path / "ids.db"
    conn = sqlite3.connect(p)
    conn.executescript("""
      CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT);
      CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY, stable_id TEXT,
                                   is_primary INTEGER);
      CREATE TABLE persons (id INTEGER PRIMARY KEY, slug TEXT);
      CREATE TABLE person_identity (person_id INTEGER PRIMARY KEY, stable_id TEXT);
      CREATE TABLE name_groups (name_slug TEXT PRIMARY KEY, surname_keys TEXT);
      CREATE TABLE url_redirects (old_path TEXT PRIMARY KEY, new_path TEXT, kind TEXT);
      INSERT INTO entries VALUES (1, 'close-ia_calendarofcloser04grea-02958'),
                                 (2, 'close-ia_other-00001');
      INSERT INTO entry_identity VALUES (1, 'ccr07.532.3', 1), (2, 'ccr07.532.3', 0);
      INSERT INTO persons VALUES (838, 'andrew-de-sackville');
      INSERT INTO person_identity VALUES (838, 'p565');
      INSERT INTO name_groups VALUES ('eure', 'er|eur');
      INSERT INTO url_redirects VALUES
        ('/entry/close-ia_calendarofcloser04grea-02958', '/entry/ccr07.532.3', 'entry'),
        ('/person/andrew-de-sackville', '/person/p565-andrew-de-sackville', 'person'),
        ('/family/er', '/name/eure', 'family');
    """)
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def test_a_coordinate_reaches_the_record_it_names(tmp_path):
    conn = _db(tmp_path)
    assert resolve(conn, "/entry/ccr07.532.3") == (
        "/entry/close-ia_calendarofcloser04grea-02958", 302)


def test_a_coordinate_prefers_the_primary_reading(tmp_path):
    """Two scans share the coordinate; the fuller reading is what it opens."""
    conn = _db(tmp_path)
    dest, _ = resolve(conn, "/entry/ccr07.532.3")
    assert dest.endswith("closer04grea-02958")


def test_a_serial_reaches_its_person_with_or_without_the_slug(tmp_path):
    conn = _db(tmp_path)
    assert resolve(conn, "/person/p565") == ("/person/andrew-de-sackville", 302)
    assert resolve(conn, "/person/p565-anything-at-all") == (
        "/person/andrew-de-sackville", 302)


def test_an_old_address_is_permanently_superseded(tmp_path):
    conn = _db(tmp_path)
    assert resolve(conn, "/entry/close-ia_calendarofcloser04grea-02958") == (
        "/entry/ccr07.532.3", 301)
    assert resolve(conn, "/person/andrew-de-sackville") == (
        "/person/p565-andrew-de-sackville", 301)
    assert resolve(conn, "/family/er") == ("/name/eure", 301)


def test_an_address_that_means_nothing_stays_a_404(tmp_path):
    conn = _db(tmp_path)
    assert resolve(conn, "/entry/no-such-entry") is None
    assert resolve(conn, "/person/p999999") is None
    assert resolve(conn, "/name/nobody") is None


def test_a_corpus_without_the_tables_resolves_nothing(tmp_path):
    conn = sqlite3.connect(tmp_path / "bare.db")
    conn.row_factory = sqlite3.Row
    assert resolve(conn, "/entry/ccr07.532.3") is None
    assert resolve(conn, "/person/p565") is None


def test_the_patterns_do_not_claim_ordinary_slugs():
    assert STABLE_ENTRY_RE.match("ccr07.532.3")
    assert STABLE_ENTRY_RE.match("cchr04.x1533")
    assert not STABLE_ENTRY_RE.match("close-ia_calendarofcloser04grea-02958")
    assert STABLE_PERSON_RE.match("p565")
    assert not STABLE_PERSON_RE.match("andrew-de-sackville")


def test_the_fallback_is_live_on_the_app(client):
    """A 404 under /entry/ must still be a 404 when nothing maps it."""
    assert client.get("/entry/definitely-not-here").status_code == 404
