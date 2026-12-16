""""Hugh his son" is Hugh le Despenser, and the page should say so.

The rolls name a father in full and then use the possessive: "to Hugh le
Despenser the elder and to Hugh his son the hundred of Angre". The
relationship was recorded but printed as a bare "Hugh", which loses what
the sentence says and puts a second line on the page for a man already
listed there under his full name.

These test the rule itself rather than a rendered page: two earlier
versions of this file read the page with a pattern that matched nothing,
so they passed with the rule switched off, which is no test at all.
"""
from etl.kinwords import FAMILY, OTHER, load as load_roles
from web.people import kin_display_name


def test_a_son_named_only_by_forename_takes_his_fathers_surname():
    assert kin_display_name("Hugh", None, "parent", "le Despenser") == \
        ("Hugh le Despenser", "le Despenser")


def test_a_servant_is_not_given_his_masters_surname():
    """kin_roles.csv files servant as `other`; the fill is family only."""
    assert kin_display_name("Adam", None, "servant", "le Despenser") == \
        ("Adam", "")


def test_the_vocabulary_is_what_decides_it():
    """The guard is only as good as the curator's own file, so this is the
    row that matters: were servant ever filed as family, every servant in
    the corpus would be handed his master's name."""
    roles = load_roles()
    assert roles["servant"]["kind"] == OTHER
    for word in ("parent", "child", "sibling", "son", "daughter", "father"):
        assert roles[word]["kind"] == FAMILY, word


def test_the_surname_is_never_doubled():
    """Found on the real corpus, not in this file: the clause sometimes
    leaves the FAMILY name rather than a forename, and appending to it
    printed "Despenser le Despenser" on Hugh le Despenser's own page."""
    assert kin_display_name("Despenser", None, "parent", "le Despenser") == \
        ("Despenser", "")
    assert kin_display_name("Despensere", None, "parent", "le Despenser") == \
        ("Despensere", "")


def test_a_name_the_clause_resolved_is_left_alone():
    """That person's own record names them; this is for the unresolved."""
    assert kin_display_name("Hugh", 4321, "parent", "le Despenser") == \
        ("Hugh", "")


def test_a_full_name_is_left_alone():
    assert kin_display_name("Philip le Despenser", None, "parent",
                            "le Despenser") == ("Philip le Despenser", "")


def test_a_father_with_no_surname_supplies_nothing():
    assert kin_display_name("Hugh", None, "parent", "") == ("Hugh", "")
    assert kin_display_name("Hugh", None, "parent", None) == ("Hugh", "")


def test_the_family_list_reads_the_rule(tmp_path):
    """The rule where the page reads it: the spine's family list prints the
    son with his father's surname, marks the surname inferred (it is ours, not
    the record's), and does not mistake him for the father himself now that the
    two names match."""
    import sqlite3
    from web import spine
    from web.tests.conftest import build_test_db
    db = tmp_path / "kin.db"
    build_test_db(str(db))
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    pid = conn.execute("SELECT id FROM persons ORDER BY id LIMIT 1").fetchone()["id"]
    eid = conn.execute("SELECT id FROM entries ORDER BY id LIMIT 1").fetchone()["id"]
    conn.execute("UPDATE persons SET canonical_name='Hugh le Despenser',"
                 " surname='le Despenser' WHERE id=?", (pid,))
    for role, who in (("parent", "Hugh"), ("servant", "Adam")):
        conn.execute("INSERT INTO person_relationships (person_id, role, related_name,"
                     " related_person_id, entry_id, inferred, uncertain)"
                     " VALUES (?, ?, ?, NULL, ?, 0, 0)", (pid, role, who, eid))
    conn.commit()
    fam = {b["key"]: b["people"] for b in spine._family(conn, pid)}
    son = fam["children"]
    assert [p["name"] for p in son] == ["Hugh le Despenser"], son
    assert son[0]["inferred"] is True
    adam = next(p for p in fam["ties"] if p["name"] == "Adam")   # a servant keeps his own name
    assert adam["inferred"] is False
