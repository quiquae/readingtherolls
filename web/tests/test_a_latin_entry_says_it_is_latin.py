"""A reader must be able to tell the Latin roll from the English calendar.

The home page promised "the editors' English summaries of the rolls".
`/county/middlesex` opened on "Rex Fulkoni de Brewte, salutem...". Both were
true -- 21 volumes are the Latin originals and 2 are mixed, 75,330 entries of
584,660 -- and nothing on any page distinguished them, because neither
`volumes` nor `entries` recorded a language at all.

Two halves, and the second is the one that matters here:

- the badge appears on the Latin volume's entries and NOT on the English
  ones, because a badge every row wears tells a reader nothing; and
- with the column absent the site still answers 200. The column arrives
  with a corpus and the template with a deploy, this site has two origins
  behind one tunnel, and they are routinely one step apart. A template that
  needs a column the corpus has not got is a 500 on every list on the site.
"""
from __future__ import annotations

import sqlite3

import pytest
from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET

LATIN_ENTRY = "/entry/close-edw3-vol10-1"      # volume 2, made Latin below
ENGLISH_ENTRY = "/entry/patent-edw1-vol1-3"    # volume 1, left English
LATIN_VOLUME = "/volume/close/edw3_vol10"
ENGLISH_VOLUME = "/volume/patent/edw1_vol1"
BADGE = "Latin original"


def _db(tmp_path, language, name="lang.db"):
    """`language` None means a corpus built before etl.volumelanguage."""
    db = tmp_path / name
    build_test_db(db)
    if language is not None:
        conn = sqlite3.connect(str(db))
        conn.execute("ALTER TABLE volumes ADD COLUMN language TEXT")
        conn.execute("UPDATE volumes SET language='english'")
        conn.execute("UPDATE volumes SET language=? WHERE id=2", (language,))
        conn.commit()
        conn.close()
    return db


def _client(db, monkeypatch):
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def test_the_latin_entry_says_so_and_the_english_one_does_not(tmp_path,
                                                              monkeypatch):
    with _client(_db(tmp_path, "latin"), monkeypatch) as c:
        latin = c.get(LATIN_ENTRY)
        english = c.get(ENGLISH_ENTRY)
    assert latin.status_code == 200 and english.status_code == 200
    assert BADGE in latin.text, "the Latin original is presented as a summary"
    assert BADGE not in english.text, (
        "every entry carries the badge, which tells a reader nothing")


def test_the_volume_page_says_it_once(tmp_path, monkeypatch):
    with _client(_db(tmp_path, "latin"), monkeypatch) as c:
        latin = c.get(LATIN_VOLUME)
        english = c.get(ENGLISH_VOLUME)
    assert latin.status_code == 200 and english.status_code == 200
    assert BADGE in latin.text
    assert BADGE not in english.text


def test_a_mixed_volume_is_not_called_latin(tmp_path, monkeypatch):
    """`mixed` is a measured answer, not a near-miss for Latin: nobody has
    checked which entries in those two volumes are which."""
    with _client(_db(tmp_path, "mixed"), monkeypatch) as c:
        r = c.get(LATIN_ENTRY)
    assert r.status_code == 200
    assert "Latin and English" in r.text
    assert BADGE not in r.text


@pytest.mark.parametrize("path", [
    "/", LATIN_ENTRY, ENGLISH_ENTRY, LATIN_VOLUME,
    "/search?q=order", "/search?q=seisin&mode=fuzzy",
])
def test_a_corpus_without_the_column_still_answers(tmp_path, monkeypatch, path):
    """The two-origin case. `etl.db.volume_language_sql` degrades to a
    literal NULL; if it ever stops doing that, this is a 500 on half the
    site's traffic for as long as the corpus lags the deploy."""
    with _client(_db(tmp_path, None), monkeypatch) as c:
        r = c.get(path)
    assert r.status_code == 200, f"{path} answered {r.status_code}"
    assert BADGE not in r.text, (
        "an unknown language was printed as a known one")


def test_the_search_list_marks_only_the_latin_rows(tmp_path, monkeypatch):
    """The complaint that started this: a list that mixes the two kinds and
    distinguishes neither."""
    with _client(_db(tmp_path, "latin"), monkeypatch) as c:
        r = c.get("/search?q=the")
    assert r.status_code == 200
    # every result row links to an entry; count the badges against the rows
    rows = r.text.count('class="result-h"')
    badges = r.text.count(BADGE)
    assert rows > 1, "the fixture must return more than one row to compare"
    assert 0 < badges < rows, (
        f"{badges} badges over {rows} rows: the list marks all or nothing")
