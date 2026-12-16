"""The family key a printed cross-reference is filed under.

"Mortimer. See Mortuo Mari." is the editors saying two spellings are one
family. The key has to agree with them, and it has to agree with the person
parser, or the site widens a search for one family into another.
"""
from __future__ import annotations

import sqlite3
from collections import Counter

from etl.indexrefs import _clean, write_table, xref_key
from etl.phonetic import skeleton


def test_latin_compound_keys_on_the_whole_compound():
    # skeleton("Mortuo Mari") is skeleton("Mortimer"): the compound and the
    # vernacular ARE one key, which is the editors' whole point.
    assert xref_key("Mortuo Mari") == xref_key("Mortimer") == skeleton("Mortimer")
    assert xref_key("Bello Campo") == skeleton("Bello Campo")
    assert xref_key("Sancto Johanne") == skeleton("Sancto Johanne")


def test_ordinary_name_still_keys_on_its_last_word():
    assert xref_key("Sabrichesworth") == skeleton("Sabrichesworth")
    # a place with a family name attached keys on the family, as before
    assert xref_key("Woodham Mortimer") == skeleton("Mortimer")


def test_a_name_cut_mid_phrase_is_dropped():
    """The key comes off the END, so a trailing particle is not a name."""
    for junk in ("Bello Campo of", "John Giffard of", "Edmund de",
                 "Sheriffs of", "Mortimer of"):
        assert _clean(junk) is None, junk
    assert _clean("Mortuo Mari") == "Mortuo Mari"


def test_written_rows_carry_the_compound_key():
    conn = sqlite3.connect(":memory:")
    write_table(conn, Counter({("Mortimer", "Mortuo Mari"): 23}), quiet=True)
    row = conn.execute("SELECT source_key, target_key FROM name_xrefs").fetchone()
    assert row[0] == row[1], "the editors' own equivalence must be one family"
    conn.close()
