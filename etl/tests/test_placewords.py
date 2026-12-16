"""A word beside a place: part of its name, or the entry leaning on the margin."""
import os
import sqlite3

import pytest

from etl import placewords
from etl.locations import attested_spelling, clean_raw_location
from etl.placewords import (BLEED, BOTH, PART_OF_THE_NAME, TOO_RARE, classify,
                            derive, load, strip_bleed, write)


@pytest.fixture()
def conn():
    """A corpus with no bodies to read, which is the shape the forename
    question was asked in before the bodies were consulted: the derivation
    must still answer it."""
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, raw_location_text TEXT);"
        "CREATE TABLE printed_index (headword TEXT, entry_type TEXT);")
    return c


@pytest.fixture()
def bodied():
    """A corpus that has its entries as well as its margins."""
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, raw_location_text TEXT,"
        " entry_text TEXT DEFAULT '');"
        "CREATE TABLE printed_index (headword TEXT, entry_type TEXT);")
    return c


def _write(conn, places):
    conn.executemany("INSERT INTO entries (raw_location_text) VALUES (?)",
                     [(p,) for p in places])


def _entries(conn, rows):
    conn.executemany("INSERT INTO entries (raw_location_text, entry_text)"
                     " VALUES (?,?)", rows)


def _kinds(rows):
    return {(r["side"], r["word"]): r["kind"] for r in rows}


# ---------------------------------------------------------------------------
# what the corpus says
# ---------------------------------------------------------------------------
def test_a_forename_the_place_is_usually_written_without_is_bleed(conn):
    _write(conn, ["John Westminster"] * 6 + ["Westminster"] * 200)
    assert _kinds(derive(conn))[("before", "john")] == BLEED


def test_a_forename_the_place_is_never_written_without_is_part_of_its_name(conn):
    """Rose Castle is a castle in Cumberland, not a castle called Castle."""
    _write(conn, ["Rose Castle"] * 30)
    assert _kinds(derive(conn))[("before", "rose")] == PART_OF_THE_NAME


def test_the_other_end_is_asked_the_same_question(conn):
    """"Westminster John" is the margin read forward into the entry; "Castrum
    Matildis" is Painscastle, and Matilda's name is the place's."""
    _write(conn, ["Westminster John"] * 6 + ["Westminster"] * 200
           + ["Castrum Matildis"] * 30)
    kinds = _kinds(derive(conn))
    assert kinds[("after", "john")] == BLEED
    assert kinds[("after", "matildis")] == PART_OF_THE_NAME


def test_a_place_written_both_ways_is_reported_as_both_and_not_forced(conn):
    _write(conn, ["Barnard Castle"] * 30 + ["Castle"] * 20)
    rows = derive(conn)
    assert _kinds(rows)[("before", "barnard")] == BOTH
    assert load_from(rows) == set()          # nothing is stripped on a maybe


def test_too_little_evidence_says_so_rather_than_guessing(conn):
    _write(conn, ["Randolf Lenche"] * 4)
    assert _kinds(derive(conn))[("before", "randolf")] == TOO_RARE


def test_a_word_with_no_other_job_in_the_corpus_is_not_asked(conn):
    """"King's" stands at 0.989 in the real corpus and opens no entry.
    Judging every word the way forenames are judged would take King's Cliffe
    to Cliffe."""
    _write(conn, ["King's Cliffe"] * 30 + ["Cliffe"] * 300)
    assert not [r for r in derive(conn) if r["word"] == "king's"]


def test_classify_reports_the_middle_rather_than_rounding_it_away():
    assert classify(0.99, 500) == BLEED
    assert classify(0.01, 500) == PART_OF_THE_NAME
    assert classify(0.50, 500) == BOTH
    assert classify(0.99, 3) == TOO_RARE
    # dispensable in the place column and vouched for by nothing else
    assert classify(0.99, 500, licensed=False) == BOTH


# ---------------------------------------------------------------------------
# the act at the head of the entry, and the body that shows it left
# ---------------------------------------------------------------------------
def test_the_word_an_entry_opens_with_is_asked_too(bodied):
    """A place called Commitment, with 8,095 mentions, is what the margin does
    with the first word of a body."""
    _entries(bodied, [("Commitment Westminster", "during pleasure to Thomas Kemp")] * 30
             + [("Westminster", "Grant to the abbot of Reading")] * 300
             + [("Westminster", "Commitment to William, prior of Bodmyn")] * 30)
    assert _kinds(derive(bodied))[("before", "commitment")] == BLEED


def test_a_word_whose_bodies_are_whole_did_not_come_out_of_one(bodied):
    """"London" is dispensable in the place column, because Windsor and
    Westminster stand alone, and 3,131 place strings end in it. The bodies
    beside it are intact, so nothing left one, and the Tower keeps London."""
    _entries(bodied, [("Windsor London", "Grant to the constable")] * 30
             + [("Windsor", "Grant to the abbot")] * 400
             + [("Westminster", "London and the parts adjoining are quit")] * 40)
    assert _kinds(derive(bodied))[("after", "london")] == BOTH


def test_a_word_the_margin_writes_as_a_place_of_its_own_is_not_bleed(bodied):
    """The place column writes Northampton as a place thousands of times and
    beside another place thirteen. A word that is mostly a place is a place."""
    _entries(bodied, [("John Northampton", "de Bello Monte acknowledges")] * 25
             + [("Northampton", "Grant to the burgesses")] * 400
             + [("Northampton", "northampton opens a body")] * 25)
    assert _kinds(derive(bodied))[("after", "northampton")] != BLEED


def test_headless_is_the_body_beginning_in_the_middle_of_itself():
    from etl.placewords import headless
    assert headless("during pleasure to Thomas Kemp")
    assert headless("de Clynton, earl of Huntyngdon, acknowledges")
    assert not headless("Commitment during pleasure to Thomas Kemp")
    assert not headless("")


def test_the_evidence_is_carried_on_the_row_for_a_reader_to_check(bodied):
    _entries(bodied, [("Commitment Westminster", "during pleasure to Thomas")] * 30
             + [("Westminster", "Grant to the abbot")] * 300
             + [("Westminster", "Commitment to William")] * 30)
    row = [r for r in derive(bodied)
           if (r["word"], r["side"]) == ("commitment", "before")][0]
    assert row["opens_bodies"] == 30           # counted out of entry_text
    assert row["headless_beside"] == 1.0
    assert row["headless_elsewhere"] == 0.0
    assert row["written_as_a_place"] == 0


def test_the_editors_index_is_carried_as_evidence_and_not_as_the_verdict(conn):
    """The rolls hold people surnamed Westminster AND a Westminster the king
    wrote from. The index says both; the place column decides."""
    _write(conn, ["John Westminster"] * 6 + ["Westminster"] * 200)
    conn.executemany("INSERT INTO printed_index (headword, entry_type) VALUES (?,?)",
                     [("John", "person")] * 40 + [("John", "place")] * 2)
    row = [r for r in derive(conn) if r["word"] == "john"][0]
    assert (row["index_person"], row["index_place"]) == (40, 2)
    assert row["kind"] == BLEED


def test_every_row_is_a_proposal_a_human_can_overrule(conn):
    _write(conn, ["John Westminster"] * 6 + ["Westminster"] * 200)
    for row in derive(conn):
        assert row["status"] == "proposed"
        assert row["decided_by"] == "etl.placewords"


# ---------------------------------------------------------------------------
# reading the verdict back
# ---------------------------------------------------------------------------
def load_from(rows, tmp=None):
    """Round-trip `rows` through the decisions file and read the bleed set."""
    import tempfile
    path = tmp or os.path.join(tempfile.mkdtemp(), "words.csv")
    write(rows, path)
    got = load(path)
    return got["before"] | got["after"]


def test_a_curator_can_withdraw_a_proposal(conn, tmp_path):
    _write(conn, ["John Westminster"] * 6 + ["Westminster"] * 200)
    rows = derive(conn)
    path = str(tmp_path / "words.csv")
    assert "john" in load_from(rows, path)
    for r in rows:
        r["status"] = "rejected"
    os.remove(path)
    assert "john" not in load_from(rows, path)


def test_a_missing_file_strips_nothing(tmp_path):
    assert load(str(tmp_path / "absent.csv")) == {"before": set(), "after": set()}
    assert strip_bleed("John Westminster",
                       load(str(tmp_path / "absent.csv"))) == ("John Westminster", [])


def test_the_shipped_derivation_knows_the_forename_that_bled():
    """The rule the pipeline actually runs on, asserted rather than assumed."""
    bleed = load()
    assert "john" in bleed["before"] and "john" in bleed["after"]
    assert "rose" not in bleed["before"] and "matildis" not in bleed["after"]


# ---------------------------------------------------------------------------
# stripping
# ---------------------------------------------------------------------------
BLED = {"before": {"john", "alice"}, "after": {"john"}}


def test_a_bleed_word_comes_off_either_end():
    assert strip_bleed("John Westminster", BLED) == ("Westminster", ["John"])
    assert strip_bleed("Westminster John", BLED) == ("Westminster", ["John"])
    assert strip_bleed("John Westminster John", BLED)[0] == "Westminster"


def test_punctuation_and_case_do_not_hide_a_bleed_word():
    assert strip_bleed("john, Westminster", BLED)[0] == "Westminster"


def test_a_place_is_never_stripped_down_to_nothing():
    assert strip_bleed("John", BLED) == ("John", [])       # the only word there is
    assert strip_bleed("John Ea", BLED) == ("John Ea", []) # two letters is not a place
    assert strip_bleed("Alice Ely", BLED) == ("Ely", ["Alice"])   # three letters is


def test_a_word_no_derivation_names_stays_put():
    assert strip_bleed("Rose Castle", BLED) == ("Rose Castle", [])


def test_an_abbreviation_keeps_the_word_it_governs():
    """Bures St Mary is a village in Suffolk. "Bures St" is half its name, and
    the corpus already holds a "Bury St" a hundred miles away for it to fold
    into."""
    mary = {"before": set(), "after": {"mary"}}
    assert strip_bleed("Bures St Mary", mary) == ("Bures St Mary", [])
    assert strip_bleed("Bures Mary", mary) == ("Bures", ["Mary"])
    # only the end that lost its noun is protected: "Richard Bury St" is the
    # addressee in front of a place that already ended that way
    assert strip_bleed("Richard Bury St", {"before": {"richard"}, "after": set()}) \
        == ("Bury St", ["Richard"])


# ---------------------------------------------------------------------------
# what the place layer does with it
# ---------------------------------------------------------------------------
def test_the_cleaner_can_be_asked_for_the_string_the_rule_has_not_touched():
    assert clean_raw_location("John Westminster", drop_bleed=False) \
        == "John Westminster"
    assert clean_raw_location("John Westminster") == "Westminster"


def test_a_variant_is_a_spelling_of_the_place_and_not_the_addressee():
    assert attested_spelling("Alice Westminster") == "Westminster"
    assert attested_spelling("Westminster John") == "Westminster"


def test_a_real_spelling_reaches_the_variant_list_exactly_as_written():
    for name in ("Westmonasterium", "Westminster.)", "W Estminster",
                 "Rose Castle"):
        assert attested_spelling(name) == name
