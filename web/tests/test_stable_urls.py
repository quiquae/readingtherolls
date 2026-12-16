"""The new addresses answer, and the old ones are not taken away.

Identity was re-founded on 2026-08-22: entries are cited by printed-page
coordinate, persons by minted serial, and the phonetic family key became the
printed-index headword. These drive the ROUTES, where `test_permalinks` drives
the resolver underneath them.

The corpus this suite builds carries none of the identity tables, so each one
is created here over the fixture's own rows. Everything the site does with
them is guarded on their existence, which is what lets the plain fixture pass.
"""
import shutil
import sqlite3

import pytest
from starlette.testclient import TestClient

from web.tests.conftest import TEST_SECRET

IDENTITY_SCHEMA = """
CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY, stable_id TEXT,
                             form TEXT, is_primary INTEGER, fingerprint TEXT);
CREATE TABLE person_identity (person_id INTEGER PRIMARY KEY, stable_id TEXT,
                              fingerprint TEXT);
CREATE TABLE name_groups (name_slug TEXT PRIMARY KEY, label TEXT,
                          surname_keys TEXT, n_people INTEGER, n_entries INTEGER);
CREATE TABLE url_redirects (old_path TEXT PRIMARY KEY, new_path TEXT, kind TEXT);
CREATE TABLE entry_text_class (entry_id INTEGER PRIMARY KEY, text_class TEXT);
"""


@pytest.fixture(scope="module")
def ident(tmp_path_factory, request):
    """The fixture corpus, with an identity layer minted over its own rows."""
    src = request.getfixturevalue("db_path")
    p = tmp_path_factory.mktemp("ident") / "ident.db"
    shutil.copy(src, p)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.executescript(IDENTITY_SCHEMA)

    entries = conn.execute(
        "SELECT id, slug FROM entries ORDER BY id").fetchall()
    person = conn.execute(
        "SELECT id, slug FROM persons ORDER BY id LIMIT 1").fetchone()
    assert len(entries) >= 3 and person, "fixture too small to mint identity"

    # entry 1 is the reading we keep; entry 2 is a second scan of it, so both
    # carry one coordinate and only one is primary. Entry 3 is paratext.
    conn.execute("INSERT INTO entry_identity VALUES (?,?,?,?,?)",
                 (entries[0]["id"], "cpr01.7.1", "pinned", 1, "f1"))
    conn.execute("INSERT INTO entry_identity VALUES (?,?,?,?,?)",
                 (entries[1]["id"], "cpr01.7.1", "pinned", 0, "f1"))
    conn.execute("INSERT INTO entry_identity VALUES (?,?,?,?,?)",
                 (entries[2]["id"], "cpr01.x9", "unpinned", 1, "f2"))
    conn.execute("INSERT INTO entry_text_class VALUES (?, 'paratext')",
                 (entries[2]["id"],))
    conn.execute("INSERT INTO person_identity VALUES (?, 'p565', 'g1')",
                 (person["id"],))
    key = conn.execute("SELECT surname_key FROM persons WHERE id = ?",
                       (person["id"],)).fetchone()["surname_key"] or "x"
    conn.execute("INSERT INTO name_groups VALUES ('eure', 'Eure', ?, 1, 1)",
                 (key,))
    conn.execute("INSERT INTO url_redirects VALUES"
                 " ('/entry/a-slug-that-is-gone', '/entry/cpr01.7.1', 'entry')")
    conn.commit()
    out = {"path": p,
           "kept": entries[0]["slug"], "second": entries[1]["slug"],
           "paratext": entries[2]["slug"], "person": person["slug"]}
    conn.close()
    return out


@pytest.fixture()
def c(ident, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(ident["path"]))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as cl:
        yield cl


# --- entries ---------------------------------------------------------------

def test_a_printed_page_coordinate_reaches_its_entry(c, ident):
    """`cpr01.7.1` is the citable address; it lands on the kept reading."""
    r = c.get("/entry/cpr01.7.1", follow_redirects=False)
    assert r.status_code in (301, 302), r.status_code
    assert r.headers["location"].endswith(f"/entry/{ident['kept']}")


def test_an_unpinned_coordinate_resolves_too(c, ident):
    """Not every entry could be pinned to a printed page; those still cite."""
    r = c.get("/entry/cpr01.x9", follow_redirects=False)
    assert r.status_code in (301, 302), r.status_code
    assert r.headers["location"].endswith(f"/entry/{ident['paratext']}")


def test_an_entry_the_site_does_not_count_still_answers(c, ident):
    """A citation must not break because the corpus reclassified the page."""
    r = c.get(f"/entry/{ident['paratext']}")
    assert r.status_code == 200
    assert "Not counted here" in r.text
    assert "publisher" in r.text


def test_a_second_scan_says_so_and_offers_the_reading_that_counts(c, ident):
    r = c.get(f"/entry/{ident['second']}")
    assert r.status_code == 200
    assert "Not counted here" in r.text
    assert f"/entry/{ident['kept']}" in r.text


# --- persons ---------------------------------------------------------------

def test_a_bare_serial_is_sent_to_the_name_it_goes_by(c, ident):
    """The serial is the claim; the name beside it is written on for the
    reader, so the address without one is permanently the address with one."""
    r = c.get("/person/p565", follow_redirects=False)
    assert r.status_code == 301, r.status_code
    assert r.headers["location"] == f"/person/p565-{ident['person']}"


def test_the_canonical_person_address_renders(c, ident):
    r = c.get(f"/person/p565-{ident['person']}")
    assert r.status_code == 200


def test_a_stale_name_on_a_good_serial_is_corrected(c, ident):
    """A re-reading may rename a person. The serial still decides who it is."""
    r = c.get("/person/p565-a-name-he-no-longer-goes-by",
              follow_redirects=False)
    assert r.status_code == 301, r.status_code
    assert r.headers["location"] == f"/person/p565-{ident['person']}"


def test_the_serial_works_on_a_sub_page_too(c, ident):
    r = c.get("/person/p565/entries", follow_redirects=False)
    assert r.status_code == 301, r.status_code
    assert r.headers["location"] == f"/person/p565-{ident['person']}/entries"


# --- names -----------------------------------------------------------------

def test_a_name_group_has_a_page_of_its_own(c):
    """/name/eure is the headword the printed index files these spellings at."""
    assert c.get("/name/eure").status_code == 200


def test_an_unknown_name_is_a_404_not_a_500(c):
    assert c.get("/name/no-such-headword").status_code == 404


# --- the redirect layer ----------------------------------------------------

def test_a_path_that_is_gone_is_permanently_somewhere_else(c, ident):
    """927,839 old paths are recorded. One that no longer resolves says 301."""
    r = c.get("/entry/a-slug-that-is-gone", follow_redirects=False)
    assert r.status_code == 301, r.status_code
    assert r.headers["location"] == "/entry/cpr01.7.1"


def test_an_old_address_that_still_works_is_left_alone(c, ident):
    """New addresses are served BESIDE the old ones, not instead of them:
    the public canonical is flipped deliberately, not by this layer."""
    assert c.get(f"/entry/{ident['kept']}").status_code == 200
    assert c.get(f"/person/{ident['person']}").status_code == 200


# --- and none of it is required --------------------------------------------

def test_a_corpus_without_any_of_these_tables_is_unharmed(client, ident):
    """The plain fixture carries no identity layer and must not notice."""
    assert client.get("/search?q=the").status_code == 200
    assert client.get("/name/eure").status_code == 404
    assert client.get("/person/p565").status_code == 404
