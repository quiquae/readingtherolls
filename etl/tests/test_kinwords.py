"""The relationship vocabulary is derived, and a curator can overrule it.

`etl.kinwords` reads 20 role words out of the corpus and decides two things
about each: whether it is a marriage, a family tie or neither, and where the
other party stands. Both are measurements, and the tests below are on the
measurements rather than on the words, because a hard-coded list is the thing
this module exists instead of.
"""
from __future__ import annotations

import sqlite3

from etl import kinwords


def corpus(tmp_path):
    """A corpus with the three behaviours the derivation reads.

    Marriage clauses that carry a marriage event; descent clauses that carry an
    inheritance event and put the daughter's counterpart earlier in time; and a
    role with no kin event and no counterpart at all.
    """
    p = tmp_path / "c.db"
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row     # what etl.db.connect gives every caller
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, entry_date TEXT);"
        "CREATE TABLE entry_persons (entry_id INTEGER, person_id INTEGER);"
        "CREATE TABLE person_relationships (id INTEGER PRIMARY KEY,"
        " person_id INTEGER, role TEXT, related_name TEXT,"
        " related_person_id INTEGER, entry_id INTEGER, event_type TEXT,"
        " confidence REAL, uncertain INTEGER, inferred INTEGER);")
    # 30 parents attested from 1300, 30 children from 1340: the years say which
    # way the generation runs, and only through `daughter`, as in the corpus.
    # Each clause gets its OWN pair, which is what a clause is. Stacking three
    # roles on one pair made `wife` the counterpart of `father`.
    for i in range(30):
        parent, child, spouse, master = 1000 + i, 2000 + i, 3000 + i, 4000 + i
        for pid, eid, year in ((parent, i + 1, "1300-01-01"),
                               (child, i + 101, "1340-01-01"),
                               (spouse, i + 201, "1340-01-01"),
                               (master, i + 301, "1300-01-01")):
            conn.execute("INSERT INTO entries VALUES (?, ?)", (eid, year))
            conn.execute("INSERT INTO entry_persons VALUES (?, ?)", (eid, pid))
        for pid, role, other, ev, eid in (
                (child, "daughter", parent, "inheritance", i + 1),
                (parent, "father", child, "inheritance", i + 1),
                (child, "wife", spouse, "marriage", i + 201),
                (spouse, "husband", child, "marriage", i + 201),
                (child, "servant", master, None, i + 301)):
            conn.execute("INSERT INTO person_relationships (person_id, role,"
                         " related_person_id, entry_id, event_type, confidence,"
                         " uncertain, inferred) VALUES (?,?,?,?,?,0.6,0,0)",
                         (pid, role, other, eid, ev))
    conn.commit()
    return conn


def by_role(rows):
    return {r["role"]: r for r in rows}


def test_the_event_on_the_clause_says_which_kind_it_is(tmp_path):
    rows = by_role(kinwords.derive(corpus(tmp_path)))
    assert rows["wife"]["kind"] == kinwords.MARRIAGE
    assert rows["husband"]["kind"] == kinwords.MARRIAGE
    assert rows["daughter"]["kind"] == kinwords.FAMILY
    assert rows["servant"]["kind"] == kinwords.OTHER, \
        "no kin event, no counterpart: not a kinship"


def test_the_attested_years_place_a_generation(tmp_path):
    rows = by_role(kinwords.derive(corpus(tmp_path)))
    assert rows["daughter"]["side"] == kinwords.SIDE_UP
    assert rows["father"]["side"] == kinwords.SIDE_DOWN, \
        "carried across from daughter, whose years are the decisive ones"
    assert rows["wife"]["side"] == kinwords.SIDE_LEVEL


def test_a_defaulted_counterpart_is_not_reported_as_a_measurement(tmp_path):
    """`etl.people` mirrors a clause with _RECIP.get(role, role), so a role
    that map does not carry gets ITSELF written on the other end. Reporting
    that as the corpus's word is how "mother" becomes the word for a mother's
    child."""
    conn = corpus(tmp_path)
    conn.execute("INSERT INTO person_relationships (person_id, role,"
                 " related_person_id, entry_id, confidence, uncertain, inferred)"
                 " VALUES (2000, 'mother', 1000, 1, 0.5, 0, 0)")
    conn.execute("INSERT INTO person_relationships (person_id, role,"
                 " related_person_id, entry_id, confidence, uncertain, inferred)"
                 " VALUES (1000, 'mother', 2000, 1, 0.5, 0, 0)")
    row = by_role(kinwords.derive(conn))["mother"]
    assert row["other_is_basis"] == "unrecorded"
    assert row["other_is"] == "", "no word beats a wrong one"


def test_every_row_is_a_proposal_a_person_can_overrule(tmp_path):
    rows = kinwords.derive(corpus(tmp_path))
    assert {r["status"] for r in rows} == {"proposed"}
    assert all(r["decided_by"] for r in rows)
    assert all(r["note"] for r in rows), "each verdict states its evidence"


def test_a_rejected_row_is_not_read_back(tmp_path):
    path = str(tmp_path / "kin_roles.csv")
    rows = kinwords.derive(corpus(tmp_path))
    kinwords.write(rows, path)
    kinwords._CACHE = None
    assert "wife" in kinwords.load(path)
    text = open(path).read().replace(",proposed,", ",rejected,")
    open(path, "w").write(text)
    kinwords._CACHE = None
    assert kinwords.load(path) == {}, "a curator's refusal wins"
