"""goes-abroad binds the traveller, stepping over a genitive father."""
import sqlite3

from etl.travel import travel_facts, _errand


def _db(txt, people):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE entries (id INTEGER PRIMARY KEY, year INT, entry_text TEXT);
      CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INT,
        char_start INT, char_end INT);
      CREATE TABLE entry_mention (id INTEGER PRIMARY KEY, entry_id INT,
        char_start INT, char_end INT, kind TEXT, resolved_id INT, surface TEXT);
      CREATE TABLE act_quarantine (item_id INTEGER PRIMARY KEY);
    """)
    c.execute("INSERT INTO entries VALUES (1, 1300, ?)", (txt,))
    c.execute("INSERT INTO entry_items VALUES (1, 1, 0, ?)", (len(txt),))
    for pid, surf in people:
        i = txt.index(surf)
        c.execute("INSERT INTO entry_mention (entry_id,char_start,char_end,kind,"
                  "resolved_id,surface) VALUES (1,?,?,'person',?,?)",
                  (i, i + len(surf), pid, surf))
    return c


def test_the_traveller_is_the_person_before_the_phrase():
    c = _db("Protection for Bogo de Clare, going beyond seas.",
            [(5, "Bogo de Clare")])
    facts = travel_facts(c)
    assert len(facts) == 1 and facts[0][3] == 5 and facts[0][5] == "goes-abroad"


def test_a_genitive_father_is_not_the_traveller():
    """'Robert de Melton, son of Richard de Waltham, going beyond seas' -- the
    father is nearest, but Robert is the one leaving."""
    c = _db("For Robert de Melton, son of Richard de Waltham, going beyond seas.",
            [(4, "Robert de Melton"), (7, "Richard de Waltham")])
    facts = travel_facts(c)
    assert facts and facts[0][3] == 4        # Robert, not Richard


def test_the_errand_is_read_from_the_context():
    assert _errand("going beyond seas on pilgrimage", 0, 40) == "pilgrimage"
    assert _errand("going beyond seas on the king's service", 0, 40) == "king's service"
    assert _errand("going beyond seas.", 0, 40) == "passage"
