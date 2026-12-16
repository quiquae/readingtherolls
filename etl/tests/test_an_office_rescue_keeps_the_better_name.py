"""An office rescue must not undo a repair the display name already carries.

`flag_unidentified_names` spares a bare-named record where exactly one
office identifies it, and renames the record for that office. It built the
new name from `canonical_name`, which on the served corpus is sometimes the
WORSE of the two: one record reads canonical "William del Le" -- a sheared
particle -- against display "William del Lee". Rebuilding from canonical put
the shear back into the one field a reader sees.

The second fault is that the rename is written on every rebuild. Building
from `display_name` without a suffix test would stack ", Knight, Knight" one
office per rebuild, and nothing downstream would notice.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl.people import _named_for_office, flag_unidentified_names


def test_the_better_of_the_two_names_is_kept():
    assert _named_for_office("William del Lee", "William del Le",
                             "Knight") == "William del Lee, Knight"


def test_canonical_is_used_when_there_is_no_display_name():
    for empty in (None, "", "   "):
        assert _named_for_office(empty, "John Fitz", "Goldsmith of London") == (
            "John Fitz, Goldsmith of London")


def test_a_second_rebuild_does_not_stack_the_office():
    once = _named_for_office("John Fitz", "John Fitz", "Goldsmith of London")
    twice = _named_for_office(once, "John Fitz", "Goldsmith of London")
    assert twice == once == "John Fitz, Goldsmith of London"


def _db(rows):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, forename TEXT,"
                 " surname TEXT, canonical_name TEXT, display_name TEXT,"
                 " titles TEXT, unidentified INTEGER DEFAULT 0)")
    conn.executemany("INSERT INTO persons (id, forename, surname,"
                     " canonical_name, display_name, titles)"
                     " VALUES (?,?,?,?,?,?)", rows)
    return conn


def test_running_it_twice_over_a_corpus_changes_nothing_the_second_time():
    """The regression guard that would have caught both faults: the whole
    function, run twice, over a record shaped like the real one."""
    conn = _db([(1, "William", "Le", "William del Le", "William del Lee",
                 "Knight")])
    flag_unidentified_names(conn, quiet=True)
    after_one = conn.execute("SELECT display_name, unidentified FROM persons"
                             " WHERE id=1").fetchone()
    assert after_one["display_name"] == "William del Lee, Knight"
    assert after_one["unidentified"] == 0, "one office identifies the record"

    flag_unidentified_names(conn, quiet=True)
    after_two = conn.execute("SELECT display_name FROM persons"
                             " WHERE id=1").fetchone()
    assert after_two["display_name"] == after_one["display_name"], (
        "a second rebuild stacked the office onto the name")


def test_a_title_word_in_the_forename_is_never_rescued():
    """"Cardinal de Pel" is a mis-parse, not a person missing a
    distinguisher. No amount of title evidence should name it."""
    conn = _db([(1, "Cardinal", "Pel", "Cardinal de Pel", "Cardinal de Pel",
                 "Knight")])
    flag_unidentified_names(conn, quiet=True)
    r = conn.execute("SELECT display_name, unidentified FROM persons"
                     " WHERE id=1").fetchone()
    assert r["unidentified"] == 1
    assert r["display_name"] == "Cardinal de Pel", "a mis-parse was renamed"
