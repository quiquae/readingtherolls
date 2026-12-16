"""The frame layer names the part each resolved person plays in its act."""
import sqlite3

from etl.frames import assign, _role_word_norm


def _db(entry_text, item_type, people, facts=()):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
      CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INT,
        char_start INT, item_text TEXT, item_type TEXT);
      CREATE TABLE entry_mention (id INTEGER PRIMARY KEY, entry_id INT, item_id INT,
        char_start INT, char_end INT, kind TEXT, resolved_id INT, role TEXT);
      CREATE TABLE act_quarantine (item_id INTEGER PRIMARY KEY);
      CREATE TABLE entry_fact (id INTEGER PRIMARY KEY, item_id INT,
        subject_ref INT, object_ref INT, predicate TEXT);
    """)
    c.execute("INSERT INTO entry_items VALUES (1, 1, 0, ?, ?)", (entry_text, item_type))
    for mid, pid, surf in people:
        i = entry_text.index(surf)
        c.execute("INSERT INTO entry_mention (id,entry_id,item_id,char_start,char_end,"
                  "kind,resolved_id) VALUES (?,1,1,?,?,'person',?)",
                  (mid, i, i + len(surf), pid))
    for item, sref, oref, pred in facts:
        c.execute("INSERT INTO entry_fact (item_id,subject_ref,object_ref,predicate)"
                  " VALUES (?,?,?,?)", (item, sref, oref, pred))
    return c


def _roles(c):
    return {r["id"]: r["role"] for r in c.execute("SELECT id, role FROM entry_mention")}


def test_the_grantee_is_the_person_the_grant_is_to():
    c = _db("Grant to Ralph de Nevill of the manor.", "grant",
            [(1, 10, "Ralph de Nevill")])
    assign(c)
    assert _roles(c)[1] == "grantee"


def test_a_witness_list_after_the_word_all_take_the_role():
    c = _db("Witnesses: William Gros, John Bromfeld and Hugh Peche.", "grant",
            [(1, 10, "William Gros"), (2, 20, "John Bromfeld"), (3, 30, "Hugh Peche")])
    assign(c)
    assert set(_roles(c).values()) == {"witness"}


def test_the_word_does_not_reach_a_person_it_is_not_beside():
    """'convict the jurors' names people not in the clause -- no adjacency, no
    tag. The defendant John Durnel is not made a juror."""
    c = _db("against John Durnel to convict the jurors.", "order",
            [(1, 8, "John Durnel")])
    assign(c)
    assert _roles(c)[1] is None


def test_a_bound_fact_names_its_partys_role():
    c = _db("Ralph owes to Hugh.", "recognisance", [(1, 5, "Ralph"), (2, 8, "Hugh")],
            facts=[(1, 5, 8, "owes")])
    # subject_ref/object_ref are person ids; use the mention resolved_ids
    c.execute("UPDATE entry_fact SET subject_ref=5, object_ref=8")
    c.execute("UPDATE entry_mention SET resolved_id=5 WHERE id=1")
    c.execute("UPDATE entry_mention SET resolved_id=8 WHERE id=2")
    assign(c)
    r = _roles(c)
    assert r[1] == "debtor" and r[2] == "creditor"


def test_role_word_normalisation_folds_ocr_and_plurals():
    assert _role_word_norm("witnesses") == "witness"
    assert _role_word_norm("witness") == "witness"
    assert _role_word_norm("mainpernors") == "mainpernor"
