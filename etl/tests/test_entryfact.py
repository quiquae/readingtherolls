"""entry_fact is the one fact table; person_fact is its person-subject view.

The guarantees: the move from etl.facts did not change what a person fact says
(only added the act it sits in), and the projection back to person_fact is
faithful, so the one reader downstream sees no difference.
"""
import sqlite3

from etl.entryfact import build, SCHEMA
from etl.facts import PATTERNS


def _mini():
    """A tiny corpus: two people, one act, one kin statement."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE entries (id INTEGER PRIMARY KEY, year INT, entry_text TEXT);
      CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INT,
        item_order INT, char_start INT, char_end INT, item_text TEXT);
      CREATE TABLE entry_persons (id INTEGER PRIMARY KEY, entry_id INT, person_id INT);
      CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT);
      -- the debt predicate reads the mention layer; empty here (this fixture
      -- tests the person rules), so the tables exist but carry no rows.
      CREATE TABLE entry_mention (id INTEGER PRIMARY KEY, entry_id INT,
        char_start INT, char_end INT, kind TEXT, resolved_id INT, surface TEXT);
      CREATE TABLE act_quarantine (item_id INTEGER PRIMARY KEY);
    """)
    # king's-kin is still a TEXT predicate (kin-of is now ingested, not scanned).
    txt = "Grant to the king's kinsman Ralph de Nevill, of the manor."
    c.execute("INSERT INTO entries VALUES (1, 1300, ?)", (txt,))
    c.execute("INSERT INTO entry_items VALUES (10, 1, 1, 0, ?, ?)", (len(txt), txt))
    c.executemany("INSERT INTO persons VALUES (?,?)",
                  [(1, "Ralph de Nevill")])
    c.executemany("INSERT INTO entry_persons (entry_id, person_id) VALUES (1, ?)",
                  [(1,)])
    return c


def test_a_person_fact_carries_the_act_it_sits_in():
    c = _mini()
    build(c)
    row = c.execute("SELECT * FROM entry_fact WHERE predicate=\"king's-kin\"").fetchone()
    assert row is not None
    assert row["subject_kind"] == "person"
    assert row["subject_ref"] == 1          # Ralph is the king's kinsman
    assert row["qualifier"] == "kinsman"
    assert row["item_id"] == 10             # bound to the one act
    assert row["source"] == "text"


def test_person_fact_is_a_faithful_projection():
    c = _mini()
    build(c)
    pf = c.execute("SELECT person_id, predicate, role FROM person_fact").fetchone()
    ef = c.execute("SELECT subject_ref, predicate, qualifier FROM entry_fact"
                   " WHERE subject_kind='person'").fetchone()
    assert (pf["person_id"], pf["predicate"], pf["role"]) == \
           (ef["subject_ref"], ef["predicate"], ef["qualifier"])


def test_the_rules_are_imported_not_copied():
    """entryfact must reuse etl.facts.PATTERNS, so the binding rule has one
    home. A copy would drift and re-earn the 761,505-fact bug."""
    import etl.entryfact as ef
    assert ef.PATTERNS is PATTERNS
