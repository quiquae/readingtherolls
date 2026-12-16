"""A cross-referenced name ending in a king's number, or in one letter, keys
nothing.

`etl.indexrefs.xref_key` keys a name by its last word, and `skeleton` keys a
word by its letters alone, so "Henry III. See Monte Forti." and "Harthill j=
j= = J. See Hertill." were both keyed 'i', which is Joye's, Jay's and Joy's
key: on the served corpus, 2026-11-09, 131 rows of name_xrefs were keyed
'i', and 100 of them by a numeral, a lone letter or a letter in OCR marks.
Across the table 79 names end in a regnal numeral (keyed 'i', 'iv', 'vi',
'ksi', ...) and 187 in a word of one letter, the elided article "l'" among
them: 263 rows.

A one-word spelling of Joy ("Joye. See Joie.") keeps its key: it is the
editors' own equivalence, and both ends are Joy's.
"""
from __future__ import annotations

import sqlite3
from collections import Counter

import pytest

from etl.indexrefs import (_clean, harvest_printed_index, write_table,
                           xref_key, xrefs_in_text)
from etl.phonetic import skeleton


@pytest.mark.parametrize("name", [
    # read off the served corpus's name_xrefs, 2026-11-09
    # a king's or a pope's number
    "Edward I", "Henry III", "Edward II", "Richard II", "Philip II",
    "Honorius III", "King Edward I", "Huntsman to king Edward II",
    "Henry IV", "Alexander IV", "Gregory IX", "Gregory XI", "Henry V",
    "Henry VI", "Clement VII", "Boniface VIII", "John XXII", "III. and IV",
    # and as OCR or a scribe may write it
    "Henry iii", "Edward Iii", "Henry IIII", "Benedict XIII", "John XXXIX",
])
def test_a_name_ending_in_a_regnal_numeral_is_refused(name):
    assert _clean(name) is None, name


@pytest.mark.parametrize("name", [
    # a word of one letter at the end: column marks, a word broken before its
    # last letter, a lone initial
    "West Stour J", "Harthill j= j= = J", "Brigge 4} }4£ J", "Peverel j=",
    "Barrington? = $%j", "Cobeldyk 222222 J]", "Alphington J}", "Beste i",
    "Pen y", "Lombardy y", "Reynors 9) = i)", "West ue “i", "Grimsby:) = =i",
    "Woubour n", "Goldsboroug s", "Gorecom e", "Lej h", "Le A", "Frylan d",
    "Sou Belo b",
    # the elided article, which the article rule cannot see
    "Aigle l'", "Eustace de l'", "Aigle l’",
    # one word whose letters are one letter: past the length test by its marks
    "|i)", 's+"',
])
def test_a_name_whose_last_word_is_one_letter_is_refused(name):
    assert _clean(name) is None, name


@pytest.mark.parametrize("name", [
    # one-word spellings of Joy: the editors' own, and keyed alike
    "Joye", "Joie", "Jeye", "Jay", "Joy", "Jey", "Joia", "Jaye", "Jeu",
    # a numeral or a letter at the start or in the middle is a name
    "Ive", "Ivo", "Ivry", "Vivian", "Dixon", "Ixworth", "Vic", "Iver",
    "John Joy", "Henry Joye", "William le Jay", "Ely", "Eye", "John de Eye",
    "Robert de Eu", "Hugh de Ey", "Agnes Ay", "Ivo de Vere", "I Watkin",
    "La Ville", "St Ives", "Pen y Bont", "Aigle l'Abbaye",
])
def test_a_name_that_only_holds_a_numeral_or_a_letter_is_kept(name):
    assert _clean(name) == name


def test_a_numeral_alone_is_no_name_either():
    """A one-word "I" or "II" was refused by the length test before, and a
    one-word "III" or "XII" passed it; none is a name (the served table held
    none, 2026-11-09)."""
    for name in ("I", "II", "III", "IV", "XII", "xiii"):
        assert _clean(name) is None, name
    assert _clean("Vic") == "Vic"
    assert _clean("Ivo") == "Ivo"


def test_the_numerals_key_is_joys():
    """Why the rule exists: keyed by its last word, a king's name lands on
    Joy's key, and Henry IV on Ive's."""
    assert xref_key("Henry III") == xref_key("Edward I") == skeleton("Joye")
    assert xref_key("Harthill j= j= = J") == skeleton("Jay") == skeleton("Joy")
    assert xref_key("Henry IV") == skeleton("Ive")


def test_the_harvest_takes_no_pair_from_a_numeral_or_a_letter():
    text = ("Edward I. See Plantagenet. Henry III. See Monte Forti. "
            "Joye. See Joie. West Stour J. See Westovere. "
            "Eustace de l'. See Aqua. Sabrichesworth. See Sawbridgeworth.")
    pairs = list(xrefs_in_text(text))
    assert pairs == [("Joye", "Joie"),
                     ("Sabrichesworth", "Sawbridgeworth")], pairs


def test_the_printed_index_harvest_refuses_them_too():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE printed_index (headword TEXT, see TEXT,"
                 " see_also TEXT)")
    conn.executemany("INSERT INTO printed_index VALUES (?,?,?)", [
        ("Gregory IX", "Pope", "[]"),
        ("Westovere", "West Stour J", "[]"),
        ("Jeye", "Jay", '["Joye", "Peverel j=", "|i)"]'),
    ])
    pairs = harvest_printed_index(conn, quiet=True)
    assert pairs == Counter({("Jeye", "Jay"): 1, ("Jeye", "Joye"): 1})
    conn.close()


def test_a_search_for_joy_is_widened_by_no_king_and_no_lone_letter():
    """The table written from all three keeps only Joy's own spellings under
    Joy's key."""
    conn = sqlite3.connect(":memory:")
    text = ("Edward I. See Plantagenet. Henry III. See Crown. "
            "Philip II. See France. Harthill j= j= = J. See Hertill. "
            "Joye. See Joie. Jeye. See Jay. Joia. See Abraham son of Duce.")
    write_table(conn, Counter(xrefs_in_text(text)), quiet=True)
    key = skeleton("Joy")
    rows = conn.execute(
        "SELECT source_name, target_name FROM name_xrefs"
        " WHERE source_key = ? OR target_key = ? ORDER BY id",
        (key, key)).fetchall()
    assert [tuple(r) for r in rows] == [("Joye", "Joie"), ("Jeye", "Jay"),
                                        ("Joia", "Abraham son of Duce")]
    conn.close()
