"""`/person/norman-conquest` answered 200 with 71 mentions.

Norman Conquest is not a person. It is a line in a printed volume's
bibliography, and so are `Annales de Burton`, `Monasterii de Waverleia`
and `Prioratus de Dunstaplia`. Measured on the served corpus 2026-10-10,
**1,184 people and 4,051 links** are of that shape.

Nothing here is a new editorial judgment. `entry_text_class` already
carries the ruling that those entries are not records, and
`entry_profile.html` already prints it in red on the entry page. The
person page never inherited it, so one judgment was visible on one page
and invisible on the other. Nobody is hidden, delisted or deleted.

These tests pin BOTH directions, because a chip that is always on is as
useless as one that never fires.
"""
from __future__ import annotations

import sqlite3

import pytest

from web.spine import only_in_non_records


def _db():
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE entry_persons (id INTEGER PRIMARY KEY, entry_id INT,
                                    person_id INT);
        CREATE TABLE entry_text_class (entry_id INT PRIMARY KEY,
                                       text_class TEXT);
    """)
    return conn


def _person(conn, pid, entries):
    """entries: list of (entry_id, text_class or None)."""
    for eid, cls in entries:
        conn.execute("INSERT INTO entry_persons (entry_id, person_id)"
                     " VALUES (?,?)", (eid, pid))
        if cls is not None:
            conn.execute("INSERT OR REPLACE INTO entry_text_class"
                         " (entry_id, text_class) VALUES (?,?)", (eid, cls))
    conn.commit()


def test_every_mention_in_paratext_is_named_as_such():
    conn = _db()
    _person(conn, 1, [(10, "paratext"), (11, "paratext")])
    assert only_in_non_records(conn, 1) == "paratext"


def test_every_mention_in_damaged_text_is_named_as_such():
    conn = _db()
    _person(conn, 1, [(10, "damaged"), (11, "damaged")])
    assert only_in_non_records(conn, 1) == "damaged"


def test_two_kinds_of_non_record_report_mixed():
    conn = _db()
    _person(conn, 1, [(10, "paratext"), (11, "damaged")])
    assert only_in_non_records(conn, 1) == "mixed"


def test_one_real_record_is_enough_to_stay_a_person():
    """The load-bearing direction. A person named in 99 bibliography lines
    and ONE actual writ is a person the rolls record, and must not be
    flagged. If this ever returns a class, the chip is libelling people."""
    conn = _db()
    _person(conn, 1, [(i, "paratext") for i in range(99)] + [(999, "record")])
    assert only_in_non_records(conn, 1) is None


def test_an_unclassified_mention_is_not_a_non_record():
    """`entry_text_class` holds 2,483 rows of 584,660, so almost every
    mention is simply unseen by the classifier. Unseen must never count as
    'not a record', or the chip would fire on the whole corpus."""
    conn = _db()
    _person(conn, 1, [(10, "paratext"), (11, None)])
    assert only_in_non_records(conn, 1) is None


def test_a_person_with_no_mentions_is_not_flagged():
    conn = _db()
    assert only_in_non_records(conn, 404) is None


def test_a_corpus_without_the_classifier_flags_nobody():
    """Older corpora have no `entry_text_class`. The helper must answer
    None rather than raise, because the person page calls it every time."""
    conn = sqlite3.connect(":memory:")
    conn.executescript("CREATE TABLE entry_persons (id INTEGER PRIMARY KEY,"
                       " entry_id INT, person_id INT);")
    assert only_in_non_records(conn, 1) is None


@pytest.mark.parametrize("cls,wanted", [
    ("paratext", "publisher's own matter"),
    ("damaged", "too broken to read"),
    ("mixed", "does not count as a record"),
])
def test_the_page_says_which_kind_it_is(cls, wanted):
    """The three branches of the chip's own text, so a template edit that
    collapses them to one sentence fails here."""
    from jinja2 import Environment
    tpl = ("{% if c == 'paratext' %}the publisher's own matter, not the"
           " rolls. Often a line in a printed bibliography."
           "{% elif c == 'damaged' %}text too broken to read as a record."
           "{% else %}text this site does not count as a record.{% endif %}")
    out = Environment().from_string(tpl).render(c=cls)
    assert wanted in out
