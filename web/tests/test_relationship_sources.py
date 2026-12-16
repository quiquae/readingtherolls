"""EVERY STATED RELATIONSHIP LINKS THE ENTRY IT WAS READ FROM, and from
2026-09-17 the page it is asked of is /connections: Stage 4 moved the life
chart there, because every row on it is a relationship. The profile keeps the
closest kin in its one generated sentence and the non-kinship ties in a fold.

Relationships and roles on a person page cite the entry they were read from."""
import re
import sqlite3

from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET

# (role, related_name, entry_id): fixture entry 1 is 1275-05-03, 2 is
# 1275-06-10, 3 is 1276-01-15; entry 6 is added below without a date.
RELATIONSHIPS = [
    ("wife", "Isabel de Test", 1),
    # one identity under two spellings, and entry 2 names both of them: the
    # phonetic merge must count that entry once, not once per spelling
    ("father", "Ewell", 3),
    ("father", "Ewell", 2),
    ("father", "Ewell'", 2),
    # attested by an undated entry and a dated one, the dated one is earliest
    ("beneficiary", None, 6),
    ("beneficiary", None, 4),
    # attested by nothing but an undated entry
    ("servant", "Adam Undated", 6),
]


def _client_with_relationships(tmp_path, monkeypatch):
    db = tmp_path / "rels.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.execute(
        "INSERT INTO entries (id, slug, volume_id, roll_type_id, monarch_id,"
        " source_url, entry_text, entry_order) VALUES (6, 'close-edw3-vol10-3',"
        " 2, 2, 2, 'https://example.test/6', 'An order of no stated date.', 6)")
    conn.execute(
        "INSERT INTO persons (id, slug, canonical_name, display_name, status,"
        " entry_count) VALUES (60, 'hugh-de-test', 'Hugh de Test',"
        " 'Hugh de Test', 'candidate', 4)")
    for role, name, eid in RELATIONSHIPS:
        conn.execute(
            "INSERT INTO person_relationships (person_id, role, related_name,"
            " entry_id, confidence, uncertain) VALUES (60, ?, ?, ?, 0.5, 0)",
            (role, name, eid))
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    return TestClient(create_app(), raise_server_exceptions=False)


def _rel_line(body, word):
    """The one list item naming `word`, so an assertion cannot drift to another."""
    for li in re.findall(r"<li>.*?</li>", body, re.S):
        if word in li:
            return li
    raise AssertionError(f"no relationship line mentioning {word!r}")


def test_a_relationship_links_the_entry_it_came_from(tmp_path, monkeypatch):
    with _client_with_relationships(tmp_path, monkeypatch) as c:
        li = _rel_line(c.get("/person/hugh-de-test/connections").text,
                       "Isabel de Test")
        assert '/entry/patent-edw1-vol1-1' in li
        assert "1275-05-03" in li
        assert "entries" not in li          # a single source states no count


def test_several_attesting_entries_link_the_earliest_and_say_how_many(
        tmp_path, monkeypatch):
    with _client_with_relationships(tmp_path, monkeypatch) as c:
        li = _rel_line(c.get("/person/hugh-de-test/connections").text, "Ewell")
        assert "/entry/patent-edw1-vol1-2" in li     # 1275-06-10, not 1276
        assert "1275-06-10" in li
        # entry 2 attests two spellings of the one name, so the honest count of
        # entries is 2, never the 3 that summing the spellings would give
        assert "2 entries" in li and "3 entries" not in li


def test_an_undated_entry_never_outranks_a_dated_one(tmp_path, monkeypatch):
    with _client_with_relationships(tmp_path, monkeypatch) as c:
        li = _rel_line(c.get("/person/hugh-de-test").text, "beneficiary")
        assert "/entry/close-edw3-vol10-1" in li     # the dated one
        # R-89: chrome prints "3 February 1354", ISO belongs in attributes.
        # This asserted the ISO string, so it passed only while the date was
        # rendered raw; what it is actually guarding is the ORDER, and that is
        # unchanged.
        assert "3 February 1354" in li


def test_a_claim_with_only_an_undated_source_still_links_it(tmp_path, monkeypatch):
    with _client_with_relationships(tmp_path, monkeypatch) as c:
        li = _rel_line(c.get("/person/hugh-de-test").text, "Adam Undated")
        assert "/entry/close-edw3-vol10-3" in li
        assert "Undated" in li
