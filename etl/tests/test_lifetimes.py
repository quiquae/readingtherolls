"""One record, cut into the lives it can hold.

A pooled record used to be one thing with a warning on it: "the entries here
span 258 years, so this stands for several men". True, and no use. The rolls
state what separates them, and these tests hold the machine to what the rolls
actually say:

  * a man whose wife is called his widow is DEAD by that entry's date, and the
    row that says so is the one whose ROLE is 'husband' -- the other row of the
    same clause is the widow, and she is alive;
  * a man of that name named alive afterwards, WITH ANOTHER WIFE, is a second
    man; with the SAME wife it is his estate, written in the present tense, and
    cuts nothing;
  * the bands are a partition, so they add up to the record.
"""
import sqlite3

import pytest

from etl.life_events import death_boundaries, death_years, lifetimes


SCHEMA = """
CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT, entry_date TEXT);
CREATE TABLE entry_persons (entry_id INTEGER, person_id INTEGER);
CREATE TABLE persons (id INTEGER PRIMARY KEY, canonical_name TEXT, forename TEXT);
CREATE TABLE person_relationships (
  person_id INTEGER, role TEXT, related_name TEXT, related_person_id INTEGER,
  entry_id INTEGER, event_type TEXT);
"""


def corpus(clauses, entry_years=None, forename="Joan"):
    """A tiny corpus: `clauses` are (date, role, related_name, event_type) for
    person 1, and every date is also an entry that names them."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO persons (id, canonical_name, forename)"
                 " VALUES (1, ?, ?)", (f"{forename} Sackville", forename))
    dates = sorted({c[0] for c in clauses} | set(entry_years or ()))
    for i, d in enumerate(dates, start=1):
        conn.execute("INSERT INTO entries (id, slug, entry_date) VALUES (?,?,?)",
                     (i, f"e-{d}", d))
        conn.execute("INSERT INTO entry_persons (entry_id, person_id)"
                     " VALUES (?, 1)", (i,))
    at = {d: i for i, d in enumerate(dates, start=1)}
    for d, role, name, ev in clauses:
        conn.execute("INSERT INTO person_relationships (person_id, role,"
                     " related_name, entry_id, event_type) VALUES (1,?,?,?,?)",
                     (role, name, at[d], ev))
    conn.commit()
    return conn


def test_the_widows_husband_is_the_one_who_is_dead():
    """"Isabel, late the wife of Hugh" is stored twice, for him and for her.

    Only the row whose role is 'husband' says a death; reading the other one
    would bury the widow, who is standing in the entry taking a grant."""
    conn = corpus([("1296-05-30", "husband", "Isabel", "death")])
    assert death_boundaries(conn) == {1: "1296-05-30"}
    assert death_years(conn) == {1: {1296}}
    conn = corpus([("1296-05-30", "wife", "Hugh", "death")])
    assert death_boundaries(conn) == {}, "the widow was buried instead of him"


def test_a_life_after_a_death_with_another_wife_is_a_second_man():
    conn = corpus([("1296-05-30", "husband", "Isabel", "death"),
                   ("1314-07-10", "husband", "Eleanor", "marriage"),
                   ("1326-12-06", "husband", "Eleanor", "death")])
    lives = lifetimes(conn, 1)
    assert lives["cuts"] == 1
    assert [b["death"] for b in lives["bands"]] == ["1296-05-30", "1326-12-06"]
    assert [b["certainty"] for b in lives["bands"]] == ["exact", "exact"]


def test_the_same_wife_after_the_death_is_his_estate_not_a_second_man():
    """"the manor which Gilbert and Isabel his wife held", two days after
    Isabel is called his widow. One man, and no cut."""
    conn = corpus([("1307-06-01", "husband", "Isabel", "death"),
                   ("1307-06-03", "husband", "Isabel", "marriage")])
    lives = lifetimes(conn, 1)
    assert lives["cuts"] == 0
    assert len(lives["bands"]) == 1


def test_a_death_restated_does_not_cut_the_record_twice():
    """Estate business runs for years: the same man's death enrolled again in
    1306 is not a second man buried."""
    conn = corpus([("1296-05-30", "husband", "Isabel", "death"),
                   ("1306-07-16", "husband", "Isabel", "death"),
                   ("1314-07-10", "husband", "Eleanor", "marriage")])
    lives = lifetimes(conn, 1)
    assert lives["cuts"] == 1
    # the band closes at the death a later life contradicted, not at the
    # restatement inside it
    assert lives["bands"][0]["death"] == "1296-05-30"


def test_an_heir_is_inferred_and_never_cuts():
    """"X, son and heir of Y" normally follows Y's death and sometimes does
    not, so it is evidence and not a knife."""
    conn = corpus([("1245-11-12", "father", "Henry", "inheritance"),
                   ("1250-01-01", "husband", "Ada", "marriage")])
    lives = lifetimes(conn, 1)
    assert lives["cuts"] == 0
    band = lives["bands"][0]
    assert band["death"] is None and band["heir"] == "1245-11-12"
    assert band["certainty"] == "inferred"


def test_a_band_the_rolls_anchor_at_neither_end_says_uncertain():
    conn = corpus([("1300-01-01", "husband", "Ada", "marriage")])
    assert lifetimes(conn, 1)["bands"][0]["certainty"] == "uncertain"


def test_the_bands_add_up_to_the_record():
    """A reader who adds the rows up has to get the number at the top of the
    page, so every dated entry falls in exactly one band."""
    conn = corpus([("1296-05-30", "husband", "Isabel", "death"),
                   ("1314-07-10", "husband", "Eleanor", "marriage"),
                   ("1326-12-06", "husband", "Eleanor", "death")],
                  entry_years=["1240-01-01", "1300-01-01", "1350-01-01"])
    conn.execute("INSERT INTO entries (id, slug, entry_date)"
                 " VALUES (99, 'undated', NULL)")
    conn.execute("INSERT INTO entry_persons (entry_id, person_id) VALUES (99, 1)")
    lives = lifetimes(conn, 1)
    assert lives["undated"] == 1
    assert sum(b["n"] for b in lives["bands"]) + lives["undated"] == lives["total"]


def test_a_bands_years_are_the_entries_in_it_and_reach_them():
    conn = corpus([("1296-05-30", "husband", "Isabel", "death"),
                   ("1314-07-10", "husband", "Eleanor", "marriage")],
                  entry_years=["1250-01-01", "1330-01-01"])
    first, second = lifetimes(conn, 1)["bands"]
    assert (first["y0"], first["y1"]) == ("1250", "1296")
    assert (second["y0"], second["y1"]) == ("1314", "1330")
    # the window a reader is handed selects the band and nothing else
    for b in (first, second):
        n = conn.execute(
            "SELECT COUNT(*) FROM entry_persons ep JOIN entries e"
            " ON e.id = ep.entry_id WHERE ep.person_id = 1"
            " AND e.entry_date >= ? AND e.entry_date <= ?",
            (b["date_from"], b["date_to"])).fetchone()[0]
        assert n == b["n"]


def test_entries_after_the_last_death_are_counted_and_named():
    conn = corpus([("1348-01-12", "husband", "Agnes", "death")],
                  entry_years=["1400-01-01", "1463-01-01"])
    band = lifetimes(conn, 1)["bands"][-1]
    assert band["after"] == 2, "the estate, or the next man, has to be counted"


def test_a_woman_named_only_through_a_husband_gets_her_one_fixed_point():
    """"Isabella, late the wife of John de Vesey" is the whole of some women's
    records. It is not a bound on her life: it is a date she was alive on and
    he was not, and it is what her page exists to say."""
    conn = corpus([("1289-06-12", "wife", "John de Vesey", "death")])
    band = lifetimes(conn, 1)["bands"][0]
    assert band["widowed"] == "1289-06-12"
    assert band["widowed_by"] == "John de Vesey"
    assert band["death"] is None, "the widow was not the one who died"
    assert band["certainty"] == "exact"


def test_a_widow_clause_on_a_mans_record_is_a_misparse_and_is_not_shown():
    """The parser reads the wrong side of the clause on conflated records, and
    "Widowed by 1440" on Henry le Scrope is a claim about a man. Asked of the
    project's own forename lexicon, not of a list written here."""
    conn = corpus([("1440-07-16", "wife", "Wodevyll", "death")],
                  forename="Henry")
    assert lifetimes(conn, 1)["bands"][0]["widowed"] is None


def test_a_corpus_without_the_relationship_table_reads_as_no_lives():
    conn = sqlite3.connect(":memory:")
    conn.executescript("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                       " slug TEXT, entry_date TEXT);"
                       "CREATE TABLE entry_persons (entry_id INTEGER,"
                       " person_id INTEGER);")
    lives = lifetimes(conn, 1)
    assert lives["cuts"] == 0 and lives["total"] == 0
    assert death_boundaries(conn) == {} and death_years(conn) == {}


@pytest.mark.parametrize("spellings", [
    ("John de Hastynges", "John de Hastinges", "John de Hastings"),
])
def test_one_relative_spelled_three_ways_is_one_relative(spellings):
    """Counting spellings and calling them people would put a number on the
    page that reads as a count of men and is a count of the scanner."""
    conn = corpus([(f"132{i}-01-01", "son", nm, None)
                   for i, nm in enumerate(spellings)])
    assert len(lifetimes(conn, 1)["bands"][0]["parents"]) == 1
