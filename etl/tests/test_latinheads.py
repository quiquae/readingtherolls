"""A word that cannot stand alone, told apart from one that can.

The list this replaced was typed, and it was wrong in a way that mattered: it
called "burgo" a compound head, when "de Burgo" is a whole name, de Burgh. A
restorer trusting that list would rewrite people who are correctly named.
"""
import sqlite3

from etl.latinheads import ALWAYS_COMPOUND, NEVER_COMPOUND, classify, derive


def _corpus(pairs):
    """pairs: (variant_name, frequency)."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE person_variants (person_id INT, variant_name TEXT,"
              " frequency INT)")
    c.executemany("INSERT INTO person_variants VALUES (1,?,?)", pairs)
    return c


def _kind(rows, word):
    for r in rows:
        if r["head"] == word:
            return r["kind"]
    return None


def test_a_word_that_needs_a_noun_is_a_compound_head():
    """"de Mortuo" is "of the dead" and says nothing. The rolls write it with
    its noun 97 times in 100, and that proportion is the whole test."""
    rows = derive(_corpus(
        [("Roger de Mortuo Mari", 3506), ("Edmund de Mortuo Mari", 642),
         ("Roger de Mortuo", 102)]))
    assert _kind(rows, "mortuo") == "compound-head"


def test_a_word_that_is_a_name_is_not_a_head():
    """de Burgo is Burgh. It appears compounded now and then and alone almost
    always, and the typed list called it a head anyway."""
    rows = derive(_corpus(
        [("Hubert de Burgo", 3552), ("John de Burgo Novo", 24)]))
    assert _kind(rows, "burgo") == "standalone-name"


def test_a_word_that_is_honestly_both_says_so():
    """de Valle is a surname AND de Valle Torta is a compound. No vocabulary
    separates those, because the word is not the question."""
    rows = derive(_corpus(
        [("John de Valle Torta", 221), ("Adam de Valle", 202)]))
    assert _kind(rows, "valle") == "both"


def test_four_observations_settle_nothing():
    rows = derive(_corpus([("John de Capite Ferrei", 2)]))
    assert _kind(rows, "capite") == "too-rare-to-say"


def test_a_word_never_compounded_is_not_asked_about():
    """Every surname in the corpus stands alone at some point, so judging on
    that alone classified 51,085 words, nearly all of them ordinary English
    names that were never the question."""
    rows = derive(_corpus([("John de Sutton", 900), ("Adam de Percy", 400)]))
    assert [r["head"] for r in rows] == []


def test_the_thresholds_leave_a_middle_on_purpose():
    """A gap between them is what lets 'both' exist. Collapsing it would force
    every ambiguous word into a verdict the rolls do not support."""
    assert NEVER_COMPOUND < ALWAYS_COMPOUND
    assert classify(0.5, 500) == "both"


def test_the_evidence_travels_with_the_verdict():
    rows = derive(_corpus(
        [("Roger de Mortuo Mari", 3506), ("Roger de Mortuo", 102)]))
    row = next(r for r in rows if r["head"] == "mortuo")
    assert row["with_noun"] == 3506 and row["alone"] == 102
    assert "mari" in row["examples"]
    assert row["status"] == "proposed"
