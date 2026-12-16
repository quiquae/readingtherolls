"""A heading cut after a word that needs another is no name to key.

`etl.indexrefs.xref_key` keys a name by its last word, so a heading the
scan or the index cut after "in" ("Wutton in. See Wootton.") was keyed
'in', which is also Joan's key: on the served corpus, 2026-11-08, 293 rows
did that, and a search ending in "Joan" was widened by 266 other keys.
"Milton by" keyed 'bi', and "Bury St", the target's "St." read as its
closing full stop, keyed 'st'. 732 of 98,047 rows in all.

The rule refuses such a name at the END only, beside _STOP_TOKENS's own end
rule. A name ending in "le" or "la" is refused by a rule of its own
(_ARTICLE_TAILS), tested in test_a_name_ends_in_no_article.py.
"""
from __future__ import annotations

import sqlite3
from collections import Counter

import pytest

from etl.indexrefs import (_CUT_TAILS, _clean, harvest_printed_index,
                           write_table, xrefs_in_text)


@pytest.mark.parametrize("name", [
    # read off the served corpus's name_xrefs, one or more per word
    "Wutton in", "Exchequer in", "Templars in", "Peverel in",
    "Milton by", "Bourton by", "Weston by",
    "Bury St", "Holme St", "Plympton St", "Port Ste",
    "Kingston on", "Newcastle on", "Roncevaux at", "Stratford at",
    "John atte", "Thomas atte", "Clifton upon", "Kingston upon",
    "Blakhou near", "Newington next", "Lanton' juxta",
    "Gloucester and", "Envoy to", "Welsh for", "Fosse without",
    "Madoc ap", "John del", "Amanieu del", "William Bernardi du",
    "Rectin des", "Mac da",
    # the index's abbreviation mark after the word: it still needs another
    "Heugh in’", "Heugh in'",
])
def test_a_name_cut_after_a_word_that_needs_another_is_refused(name):
    assert _clean(name) is None, name


@pytest.mark.parametrize("word", sorted(_CUT_TAILS))
def test_every_word_of_the_rule_is_refused_at_the_end(word):
    assert _clean(f"Wootton {word}") is None
    assert _clean(f"Wootton {word.capitalize()}") is None
    assert _clean(f"Wootton {word}.") is None


@pytest.mark.parametrize("name", [
    # the same words at the start or in the middle: these are names
    "St Albans", "St John", "In Insula", "Ap Rhys", "Atte Wode",
    "Kingston upon Hull", "Michaelchurch on Arrow", "Stratford atte Bowe",
    "Bury St Edmunds", "Newington next Sittingbourne", "Ashby de la Zouch",
    "Barton in Fabis", "Weston by Welland", "Stoke by Nayland",
    # an abbreviated last word that is a name, not a word needing another
    "Lanton' Staunford'", "Le Hogh in Staunfordham",
])
def test_the_same_words_inside_a_name_are_kept(name):
    assert _clean(name) == name


def test_the_harvest_takes_no_pair_from_a_cut_heading():
    text = ("Wutton in. See Wootton. Milton by. See Milton. "
            "Benets. See Holme St. Benet's. "
            "Sabrichesworth. See Sawbridgeworth.")
    pairs = list(xrefs_in_text(text))
    assert pairs == [("Sabrichesworth", "Sawbridgeworth")], pairs


def test_the_printed_index_harvest_refuses_them_too():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE printed_index (headword TEXT, see TEXT,"
                 " see_also TEXT)")
    conn.executemany("INSERT INTO printed_index VALUES (?,?,?)", [
        ("Exchequer in", "Dublin", "[]"),
        ("Plumpton", "Plympton St", "[]"),
        ("Boun", "Bohun", '["Bown", "Kingston on"]'),
    ])
    pairs = harvest_printed_index(conn, quiet=True)
    assert pairs == Counter({("Boun", "Bohun"): 1, ("Boun", "Bown"): 1})
    conn.close()


def test_no_row_is_keyed_on_a_word_no_family_carries():
    conn = sqlite3.connect(":memory:")
    text = ("Wutton in. See Wootton. Joane. See Joan. "
            "Weston by. See Weston.")
    write_table(conn, Counter(xrefs_in_text(text)), quiet=True)
    rows = conn.execute("SELECT source_name, target_name, source_key,"
                        " target_key FROM name_xrefs").fetchall()
    assert [(r[0], r[1]) for r in rows] == [("Joane", "Joan")]
    conn.close()
