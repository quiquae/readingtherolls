"""The /titles index: every office it prints names the people it counts.

The page listed 1,551 offices and fetched holders for the first sixty. The
other 1,491 printed as a bare title over a holder count with nobody under it,
which reads as a title from somewhere other than the rolls, and there was no
next page to reach them by.
"""
import re
import sqlite3

from starlette.testclient import TestClient

from etl.offices import ensure_schema
from web.tests.conftest import build_test_db, TEST_SECRET

ROW_RE = re.compile(r'<li class="keep">.*?</li>', re.S)
PERSON_RE = re.compile(r'href="/person/')


def _client_with_many_offices(tmp_path, monkeypatch, n=130):
    """n offices with a real holder, plus one that claims a holder the corpus
    does not record. 224 offices in the served corpus are like that last one,
    and 633 more overstate how many holders they have."""
    db = tmp_path / "titles.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count) VALUES (50,'roger-de-say','Roger de Say','Roger de Say',"
        " 'candidate', 4)")
    for i in range(1, n + 1):
        conn.execute(
            "INSERT INTO offices (id, slug, canonical_name, title, of_place,"
            " is_religious, holder_count) VALUES (?, ?, ?, 'sheriff', ?, 0, 1)",
            (i, f"sheriff-of-shire{i:03d}", f"sheriff of Shire{i:03d}",
             f"Shire{i:03d}"))
        conn.execute("INSERT INTO office_holders VALUES (?, 50, NULL, NULL, 4)",
                     (i,))
    conn.execute(
        "INSERT INTO offices (id, slug, canonical_name, title, of_place,"
        " is_religious, holder_count) VALUES (?, 'abbot-of-nowhere',"
        " 'abbot of Nowhere', 'abbot', 'Nowhere', 1, 3)", (n + 1,))
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def test_every_office_printed_names_who_held_it(tmp_path, monkeypatch):
    with _client_with_many_offices(tmp_path, monkeypatch) as c:
        rows = ROW_RE.findall(c.get("/titles").text)
        assert rows
        silent = [r for r in rows if not PERSON_RE.search(r)]
        assert not silent, f"{len(silent)} offices printed with nobody under them"


def test_an_office_whose_holders_are_not_recorded_is_not_listed(
        tmp_path, monkeypatch):
    """Its stored holder_count says three. The corpus records none of them, so
    the page cannot show a reader where the claim comes from."""
    with _client_with_many_offices(tmp_path, monkeypatch) as c:
        body = c.get("/titles").text
        assert "abbot of Nowhere" not in body
        assert "130 offices" in body           # and it is not in the count


def test_the_count_is_the_whole_list_and_the_rest_is_reachable(
        tmp_path, monkeypatch):
    with _client_with_many_offices(tmp_path, monkeypatch) as c:
        body = c.get("/titles").text
        assert "130 offices" in body            # counted, not the page length
        assert "showing 1 to 60" in body
        assert 'href="/titles?page=3"' in body
        last = c.get("/titles?page=3").text
        assert "showing 121 to 130" in last
        assert not [r for r in ROW_RE.findall(last) if not PERSON_RE.search(r)]


def test_a_search_within_the_offices_keeps_its_pages(tmp_path, monkeypatch):
    with _client_with_many_offices(tmp_path, monkeypatch) as c:
        body = c.get("/titles?q=sheriff").text
        assert "130 offices matching" in body
        nav = re.search(r'href="(/titles\?q=sheriff[^"]*page=2)"', body)
        assert nav, "the next page would drop the query"
        assert "showing 61 to 120" in c.get(
            nav.group(1).replace("&amp;", "&")).text
