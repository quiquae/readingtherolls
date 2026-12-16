"""A record whose spellings carry two surnames is holding two men.

The value of this proposer is entirely in what it refuses to propose: a
misreading, a dropped Latin head and a spelling the editors themselves
cross-reference are all one man, and a curator who finds those in the review
file stops trusting the file.
"""
import csv
import sqlite3

import pytest

from etl.personsplit import _one_man_after_all, propose_from_variant_surnames


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " entry_count INTEGER);"
        "CREATE TABLE person_variants (person_id INTEGER, variant_name TEXT,"
        " frequency INTEGER);"
        "CREATE TABLE name_xrefs (source_key TEXT, target_key TEXT,"
        " n_seen INTEGER);")
    return c


def _xref(conn, a, b, n_seen=2):
    from etl.phonetic import skeleton
    conn.execute("INSERT INTO name_xrefs VALUES (?,?,?)",
                 (skeleton(a), skeleton(b), n_seen))


def _person(conn, pid, name, variant, freq, entries=500):
    conn.execute("INSERT INTO persons VALUES (?,?,?)", (pid, name, entries))
    conn.execute("INSERT INTO person_variants VALUES (?,?,?)",
                 (pid, variant, freq))


def _proposed(conn, tmp_path):
    path = tmp_path / "person_splits.csv"
    propose_from_variant_surnames(conn, csv_path=str(path), quiet=True)
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_two_different_surnames_are_proposed(conn, tmp_path):
    _person(conn, 1, "William de Sutton", "William de Bereford", 1211)
    rows = _proposed(conn, tmp_path)
    assert len(rows) == 1
    assert rows[0]["member"] == "William de Bereford"
    assert rows[0]["status"] == "proposed"
    assert "1211" in rows[0]["evidence"]


def test_a_misreading_is_not_a_second_man(conn, tmp_path):
    _person(conn, 1, "John de Wyndesore", "John de Wyndesore'", 300)
    assert _proposed(conn, tmp_path) == []


def test_a_suspended_name_is_not_a_second_man(conn, tmp_path):
    """The clerk wrote Gloucestre short and marked it; the mark is him saying
    it is the same name."""
    _person(conn, 1, "John de Gloucestre", "John de Glouc'", 37)
    assert _proposed(conn, tmp_path) == []


def test_the_mark_is_what_does_the_work(conn, tmp_path):
    """Without it a short word is just a short word, and refusing every
    unmarked prefix would hide real conflations."""
    assert _one_man_after_all("cantebrigge", "cant'", set()) \
        == "the name suspended, and marked as suspended"
    assert _one_man_after_all("cantebrigge", "cant", set()) == ""


def test_a_dropped_latin_head_is_not_a_second_man(conn, tmp_path):
    _person(conn, 1, "Roger de Mari", "Roger de Mortuo Mari", 3429)
    assert _proposed(conn, tmp_path) == []


def test_a_name_the_editors_cross_reference_is_not_a_second_man(conn, tmp_path):
    _xref(conn, "luda", "louth", n_seen=6)
    _person(conn, 1, "William de Louth", "William de Luda", 352)
    assert _proposed(conn, tmp_path) == []


def test_a_reference_only_one_volume_prints_shields_nobody(tmp_path, conn):
    """'Drayton. See Basset.' is printed once in eighty volumes, and it is the
    style of a family ('Basset of Drayton'), not a spelling of one name. The
    indexes are scanned, so once is not the editors speaking."""
    _xref(conn, "drayton", "basset", n_seen=1)
    _person(conn, 1, "Thomas Basset", "Thomas de Drayton", 163)
    rows = _proposed(conn, tmp_path)
    assert len(rows) == 1 and rows[0]["member"] == "Thomas de Drayton"


def test_two_spellings_of_one_name_are_not_a_second_man(conn, tmp_path):
    _person(conn, 1, "Geoffrey le Serop", "Geoffrey le Scrope", 556)
    assert _proposed(conn, tmp_path) == []


def test_one_row_per_surname_however_many_spellings(conn, tmp_path):
    _person(conn, 1, "John de Courtenay", "John de Sutton", 1090)
    conn.executemany("INSERT INTO person_variants VALUES (1,?,?)",
                     [("John de Suttone", 428), ("John de Sutton'", 199)])
    rows = _proposed(conn, tmp_path)
    assert len(rows) == 1 and rows[0]["member"] == "John de Sutton"


def test_a_rare_spelling_is_beneath_notice(conn, tmp_path):
    _person(conn, 1, "William de Sutton", "William de Bereford", 3)
    assert _proposed(conn, tmp_path) == []


def test_the_curators_own_rows_are_never_touched(conn, tmp_path):
    path = tmp_path / "person_splits.csv"
    path.write_text("envelope,member,label,from_year,to_year,evidence,status,"
                    "decided_by,note\n"
                    "William de Sutton,William de Bereford,,,,,confirmed,"
                    "a human,checked\n", encoding="utf-8")
    _person(conn, 1, "William de Sutton", "William de Bereford", 1211)
    propose_from_variant_surnames(conn, csv_path=str(path), quiet=True)
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    assert len(rows) == 1 and rows[0]["status"] == "confirmed"


class TestTheInnocentExplanations:
    def test_each_one_is_named(self):
        assert _one_man_after_all("mari", "mortuo mari", set()) \
            == "the head of a Latin compound, dropped"
        assert _one_man_after_all("serop", "scrope", set()) \
            == "close enough to be one name spelled two ways"
        assert _one_man_after_all("sutton", "sutton", set()) == "same spelling"

    def test_a_real_conflation_has_none(self):
        assert _one_man_after_all("sutton", "bereford", set()) == ""
        assert _one_man_after_all("market", "weston", set()) == ""
