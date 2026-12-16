"""'Entries like this one': matching on what is rare, not on what is common.

A calendar entry is mostly formula. The test corpus below is built so that the
formula words are frequent and the subject words are rare, which is the shape
the real corpus has, and asserts that the rare words are what decide.
"""
import sqlite3

import pytest

from web.searchlib import distinctive_terms, similar_entries

CORPUS = [
    (1, "a", "Grant to the abbot of the manor of Berkhamstead in fee.", "h1"),
    (2, "b", "Grant to the prior of the manor of Berkhamstead for life.", "h2"),
    (3, "c", "Grant to the burgesses of pontage for the town bridge.", "h3"),
    (4, "d", "Grant of pontage for the repair of the bridge at Rochester.", "h4"),
    (5, "e", "Grant to the abbot of Berkhamstead in fee.", "h2"),  # twin of 2
]
# freq as the corpus vocabulary would record it: formula common, subject rare
VOCAB = {"grant": 4000, "manor": 3000, "abbot": 400, "prior": 380,
         "berkhamstead": 20, "pontage": 12, "bridge": 60, "burgesses": 40,
         "rochester": 30, "repair": 90, "life": 2600, "town": 900}


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_date TEXT, primary_type TEXT, text_hash TEXT,"
        " location_id INTEGER, entry_text TEXT);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);"
        "CREATE TABLE word_vocab (word TEXT PRIMARY KEY, freq INTEGER);"
        "CREATE VIRTUAL TABLE entries_fts USING fts5(entry_text);")
    for eid, slug, text, h in CORPUS:
        c.execute("INSERT INTO entries (id, slug, entry_date, primary_type,"
                  " text_hash, entry_text) VALUES (?,?,?,?,?,?)",
                  (eid, slug, "1300-01-01", "grant", h, text))
        c.execute("INSERT INTO entries_fts (rowid, entry_text) VALUES (?,?)",
                  (eid, text))
    c.executemany("INSERT INTO word_vocab (word, freq) VALUES (?,?)",
                  VOCAB.items())
    return c


def test_the_terms_chosen_are_the_rare_ones(conn):
    terms = distinctive_terms(conn, CORPUS[0][2])
    assert "berkhamstead" in terms
    assert "grant" not in terms and "manor" not in terms


def test_neighbours_share_the_subject_not_the_formula(conn):
    rows, terms = similar_entries(conn, 1, CORPUS[0][2], limit=3)
    slugs = [r["slug"] for r in rows]
    assert slugs[0] in ("b", "e")          # the other Berkhamstead grants
    assert "a" not in slugs                # never itself
    assert "berkhamstead" in terms


def test_one_row_per_wording_and_nothing_already_shown(conn):
    rows, _ = similar_entries(conn, 1, CORPUS[0][2], limit=5)
    assert [r["slug"] for r in rows].count("e") + \
        [r["slug"] for r in rows].count("b") == 1   # b and e are one wording
    rows, _ = similar_entries(conn, 1, CORPUS[0][2], limit=5, exclude=[2, 5])
    assert {r["slug"] for r in rows} == {"c", "d"} or not rows


def test_nothing_distinctive_means_no_section(conn):
    rows, terms = similar_entries(conn, 1, "grant manor life")
    assert rows == [] and terms == []


def test_a_corpus_without_a_vocabulary_is_survivable(conn):
    conn.execute("DROP TABLE word_vocab")
    assert similar_entries(conn, 1, CORPUS[0][2]) == ([], [])
