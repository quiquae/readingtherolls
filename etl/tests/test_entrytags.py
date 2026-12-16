"""entry_tag tags an ACT against the SKOS taxonomy, and rolls up through it."""
import sqlite3

from etl.entrytags import build


def _db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INT,
        item_type TEXT, item_text TEXT);
      CREATE TABLE entry_fact (id INTEGER PRIMARY KEY, entry_id INT, item_id INT,
        predicate TEXT, qualifier TEXT);
      CREATE TABLE act_quarantine (item_id INTEGER PRIMARY KEY);
      CREATE TABLE taxonomy (tag_id TEXT PRIMARY KEY, facet TEXT);
    """)
    # a minimal taxonomy so the tags resolve to a facet
    c.executemany("INSERT INTO taxonomy VALUES (?,?)",
                  [("advowson", "ecclesiastical"), ("knight", "status"),
                   ("murder", "offence"), ("dower", "tenure")])
    return c


def test_a_distinctive_phrase_tags_its_act_with_the_taxonomy_facet():
    c = _db()
    c.execute("INSERT INTO entry_items VALUES (1, 9, 'presentation', "
              "'Presentation ... void, the advowson being the king''s.')")
    build(c)
    row = c.execute("SELECT facet, tag_id, basis FROM entry_tag WHERE tag_id='advowson'").fetchone()
    assert row and row["facet"] == "ecclesiastical" and row["basis"] == "phrase"


def test_a_capacity_fact_tags_its_act():
    c = _db()
    c.execute("INSERT INTO entry_items VALUES (5, 3, 'grant', 'Grant to a knight.')")
    c.execute("INSERT INTO entry_fact (entry_id, item_id, predicate, qualifier)"
              " VALUES (3, 5, 'capacity', 'knight')")
    build(c)
    row = c.execute("SELECT facet, basis FROM entry_tag WHERE tag_id='knight'").fetchone()
    assert row and row["facet"] == "status" and row["basis"] == "fact"


def test_a_tag_not_in_the_taxonomy_is_only_kept_as_a_form_tag():
    """A phrase whose tag is not a taxonomy node is dropped (no orphan tags);
    an act-type form tag is kept even though it is not in the subject tree."""
    c = _db()
    c.execute("INSERT INTO entry_items VALUES (7, 1, 'pardon', 'Pardon for larceny.')")
    build(c)
    tags = {r["tag_id"]: r["facet"] for r in c.execute("SELECT tag_id, facet FROM entry_tag")}
    assert tags.get("pardon") == "form"          # form tag kept
    assert "larceny-theft" not in tags           # not in this mini taxonomy -> dropped


def test_a_quarantined_act_is_never_tagged():
    c = _db()
    c.execute("INSERT INTO entry_items VALUES (9, 1, 'grant', 'Grant of dower.')")
    c.execute("INSERT INTO act_quarantine VALUES (9)")
    build(c)
    assert c.execute("SELECT count(*) FROM entry_tag").fetchone()[0] == 0
