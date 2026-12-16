"""A cross-referenced name that ends in "le" or "la" is no name to key.

`etl.indexrefs.xref_key` keys a name by its last word, so "William le. See
Butiller." (a heading cut after the article) and "Annicensis. See Puy le."
(Le Puy, printed inverted) were both keyed on the article. On the served
corpus, 2026-11-08, 157 rows did that ("le" 92, "la" 65), and the article's
key is a surname's: skeleton("le") is Lee's, Lea's and Ley's, skeleton("la")
Lay's, so a search for Lee was widened from 58 sound keys to 142.

Keyed on the word before the article instead, the cuts key on a forename and
the inversions mostly join a place to a surname ("Pole la. See Welshpool."),
so both kinds are refused, at the END only: "Le Puy", "La Pole" and "Newton
le Willows" are names.
"""
from __future__ import annotations

import sqlite3
from collections import Counter

import pytest

from etl.indexrefs import (_ARTICLE_TAILS, _clean, harvest_printed_index,
                           write_table, xref_key, xrefs_in_text)
from etl.phonetic import skeleton


@pytest.mark.parametrize("name", [
    # read off the served corpus's name_xrefs, 2026-11-08
    # a heading cut after the article, a forename or a particle before it
    "William le", "John le", "Hugh le", "Ralph’ le", "Theobuld le",
    "Isabel wife of Robert le", "Robert de la", "Ashby de la",
    "Laughton en le", "Henry fil le", "William called le",
    # a forename the forename tables do not know, before it
    "Jacob le", "Salomon le", "Pieres le",
    # a place cut after the article
    "Newton le", "Kirkby la", "Stainton le", "Thorp le",
    # a whole name printed inverted
    "Puy le", "Hounce la", "Boys Suz le", "Warre la", "Engleis le",
    "Mare la", "Pole la", "Rochelle la",
    # the full stop or the capital the index printed
    "Bataille. La", "Herthall. le", "Neilond La", "Ruan Le", "La Le",
])
def test_a_name_ending_in_an_article_is_refused(name):
    assert _clean(name) is None, name


@pytest.mark.parametrize("word", sorted(_ARTICLE_TAILS))
def test_every_article_is_refused_at_the_end(word):
    assert _clean(f"Wootton {word}") is None
    assert _clean(f"Wootton {word.capitalize()}") is None
    assert _clean(f"Wootton {word}.") is None
    assert _clean(f"Wootton {word}’") is None


@pytest.mark.parametrize("name", [
    # the article at the start or in the middle: these are names, and the
    # first kind is how an inversion reads the right way round
    "Le Puy", "La Pole", "La Warre", "Le Hogh", "La Rochelle",
    "Newton le Willows", "Kirkby la Thorpe", "Ashby de la Zouch",
    "Layer de la Haye", "Laughton en le Morthen", "Thorpe le Soken",
    # and names ending in letters that only look like the article
    "Lisle", "Pole", "Hale", "Bella", "Atte Lee",
])
def test_the_article_inside_a_name_is_kept(name):
    assert _clean(name) == name


def test_the_article_alone_is_left_to_the_length_test():
    """A one-word "Le" or "La" was refused by the length test before, and
    still is; the rule asks a name of two words or more."""
    assert _clean("Le") is None
    assert _clean("La") is None
    assert _clean("Lee") == "Lee"


def test_the_articles_key_is_a_surnames():
    """Why the rule exists: keyed by its last word, a name ending in the
    article lands on Lee's or Lay's key."""
    assert xref_key("William le") == skeleton("Lee") == skeleton("Ley")
    assert xref_key("Hounce la") == skeleton("Lay")


def test_the_harvest_takes_no_pair_from_a_name_ending_in_an_article():
    text = ("William le. See Butiller. Annicensis. See Puy le. "
            "Lawarre. See Warre la. Leye. See Lee. "
            "Sabrichesworth. See Sawbridgeworth.")
    pairs = list(xrefs_in_text(text))
    assert pairs == [("Leye", "Lee"),
                     ("Sabrichesworth", "Sawbridgeworth")], pairs


def test_the_printed_index_harvest_refuses_them_too():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE printed_index (headword TEXT, see TEXT,"
                 " see_also TEXT)")
    conn.executemany("INSERT INTO printed_index VALUES (?,?,?)", [
        ("John le", "Foghel", "[]"),
        ("Kyrkeby", "Kirkby la", "[]"),
        ("Leye", "Lee", '["Ley", "Newton le"]'),
    ])
    pairs = harvest_printed_index(conn, quiet=True)
    assert pairs == Counter({("Leye", "Lee"): 1, ("Leye", "Ley"): 1})
    conn.close()


def test_a_search_for_lee_is_widened_by_no_heading_cut_after_the_article():
    """The table written from both kinds keeps only Lee's own spellings under
    Lee's key."""
    conn = sqlite3.connect(":memory:")
    text = ("William le. See Butiller. John le. See Foghel. "
            "Annicensis. See Puy le. Leye. See Lee. Lea. See Leigh.")
    write_table(conn, Counter(xrefs_in_text(text)), quiet=True)
    key = skeleton("Lee")
    rows = conn.execute(
        "SELECT source_name, target_name FROM name_xrefs"
        " WHERE source_key = ? OR target_key = ? ORDER BY id",
        (key, key)).fetchall()
    assert [tuple(r) for r in rows] == [("Leye", "Lee"), ("Lea", "Leigh")]
    conn.close()
