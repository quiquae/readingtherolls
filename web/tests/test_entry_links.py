"""Related enrolments: two kinds of claim, each said in its own words.

`etl.entrylinks` replaced a table of near-identical text with a table of judged
links, and the entry page has to stop describing them as text. A confirmation
shares about 30% of its wording with the act it confirms, so the old caption
("near-identical text", with a percentage) would have been a false statement
about a true link. What the page shows now is what the module measured: what
the link IS, which way round it reads, where the repetition sits, and the words
it was read from.
"""
from __future__ import annotations

import re
import sqlite3

import pytest
from starlette.testclient import TestClient

from web.tests.conftest import build_test_db, TEST_SECRET

SCHEMA = """
CREATE TABLE entry_links (
  id INTEGER PRIMARY KEY,
  entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  other_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  similarity REAL, shared_rare INTEGER, evidence TEXT,
  editor_attested INTEGER DEFAULT 0, method TEXT,
  scope TEXT, direction TEXT, confidence TEXT, note TEXT, built_by TEXT,
  CHECK (entry_id < other_id), UNIQUE(entry_id, other_id));
"""

# 1 and 3 are NOT adjacent in the fixture volume, so the link is a link.
ROWS = """
INSERT INTO entry_links (entry_id, other_id, kind, similarity, scope,
  confidence, note, built_by, method) VALUES
 (1, 3, 'duplicate', 0.97, 'same_roll', 'probable',
  'Enrolled twice on the same roll. Two dates in one volume.',
  'repetition', 'rare_token_similarity');
INSERT INTO entry_links (entry_id, other_id, kind, similarity, direction,
  confidence, note, built_by, method) VALUES
 (1, 4, 'confirmation', 0.31, 'entry_cites_other', 'probable',
  'Confirms the act this entry cites as "letters patent dated 13 June", enrolled 1275-06-10.',
  'citation', 'regnal_date_citation');
"""


@pytest.fixture()
def linked(tmp_path, monkeypatch):
    db = tmp_path / "links.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(SCHEMA + ROWS)
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def test_no_similarity_figure_and_no_text_caption(linked):
    """A confirmation is a summary of what it confirms, so calling either link
    'near-identical text' describes the ink and not the act, and putting a
    percentage on it puts a number on a claim that was never a number."""
    body = linked.get("/entry/patent-edw1-vol1-1").text
    for gone in ("near-identical text", "closely matching text",
                 "Text similarity"):
        assert gone not in body, gone
    # and no bare percentage smuggled back in beside a link
    assert not re.search(r"\b(9[0-9]|3[0-9])%", body)


def test_the_two_kinds_are_two_sections_and_citations_come_first(linked):
    body = linked.get("/entry/patent-edw1-vol1-1").text
    acts_on = body.index("What this entry acts on")
    repeats = body.index("Related enrolments")
    assert acts_on < repeats, "the act being acted on reads before the repeats"


def test_a_repetition_says_what_it_is_and_where_it_sits(linked):
    body = linked.get("/entry/patent-edw1-vol1-1").text
    assert "Enrolled again, same words" in body
    assert "on the same roll" in body
    assert "probable" in body
    # the reason the module wrote, not a score
    assert "Two dates in one volume." in body


def test_a_citation_reads_forwards_from_the_entry_that_cites(linked):
    body = linked.get("/entry/patent-edw1-vol1-1").text
    assert "Confirms" in body
    assert "Confirmed by" not in body
    assert 'badge-confirmation' in body


def test_the_same_citation_reads_backwards_from_the_entry_cited(linked):
    """One row, two pages. Direction is stored against the row's entry_id,
    which is only whichever id is smaller: read from the other end every word
    turns round, and the note has to turn with the badge or the page argues
    with itself."""
    body = linked.get("/entry/close-edw3-vol10-1").text     # id 4, the cited one
    assert "Confirmed by" in body
    assert re.search(r"Confirmed by the act this entry cites", body), \
        "the note still opens with the verb for the other end"


def test_the_confidence_is_a_word_and_never_a_score(linked):
    body = linked.get("/entry/patent-edw1-vol1-1").text
    assert "probable" in body
    for n in ("0.97", "0.31", "97", "31%"):
        assert f">{n}<" not in body


def test_an_adjacent_repetition_is_named_once_not_linked_twice(tmp_path,
                                                               monkeypatch):
    """The commonest repetition is an act re-entered days later on the same
    roll, which is the entry the prev/next nav already leads to."""
    db = tmp_path / "adj.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(SCHEMA + """
      INSERT INTO entry_links (entry_id, other_id, kind, similarity, scope,
        confidence, note, built_by, method) VALUES
       (1, 2, 'duplicate', 0.97, 'same_roll', 'probable',
        'Enrolled twice on the same roll.', 'repetition', 'x');""")
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        body = c.get("/entry/patent-edw1-vol1-1").text
    assert "next to this one on the roll" in body
    block = body[body.index("Related enrolments"):]
    block = block[:block.index("</section>")]
    assert 'href="/entry/patent-edw1-vol1-2"' not in block


def test_the_json_api_carries_the_judgement_not_just_the_score(linked):
    out = linked.get("/api/entry/patent-edw1-vol1-1").json()
    rel = out["related_enrolments"]
    assert rel, "the API still lists them"
    for key in ("confidence", "scope", "direction", "note", "built_by"):
        assert key in rel[0], key
    assert {r["built_by"] for r in rel} == {"repetition", "citation"}


def test_about_counts_the_links_rather_than_quoting_a_past_run(linked):
    """The judging pass is re-run whenever the corpus changes; a stored figure
    would go on describing the corpus before last."""
    body = linked.get("/about").text
    assert "Repetitions linked after" in body
    assert "that check: <strong>1</strong>." in body   # the count, from this DB
    assert "References matched to an entry:" in body
    low = body.lower()
    assert "probable" in low and "possible" in low   # both words, always named
    assert "confirmed</em> is a person" in low       # and confirmed is not ours
    assert 'id="entry-citations"' in body


def test_a_database_without_the_judging_pass_simply_shows_no_block(
        tmp_path, monkeypatch):
    """The columns arrive with an ETL rebuild, and the site must serve the
    entry page before they do rather than 500 on a missing column."""
    db = tmp_path / "old.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.executescript(          # the pre-judging shape: no built_by, no scope
        "CREATE TABLE entry_links (id INTEGER PRIMARY KEY,"
        " entry_id INTEGER NOT NULL, other_id INTEGER NOT NULL,"
        " kind TEXT NOT NULL, similarity REAL, editor_attested INTEGER);"
        "INSERT INTO entry_links (entry_id, other_id, kind, similarity)"
        " VALUES (1, 3, 'duplicate', 0.97);")
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    monkeypatch.setenv("APP_SECRET", TEST_SECRET)
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        r = c.get("/entry/patent-edw1-vol1-1")
        assert r.status_code == 200
        assert "Related enrolments" not in r.text
        assert c.get("/api/entry/patent-edw1-vol1-1").status_code == 200
        assert c.get("/about").status_code == 200
