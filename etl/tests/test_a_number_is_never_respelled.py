"""A king's or a pope's number is never respelled into a family's name.

The people layer read "19 Edward III." as a man called Edward surnamed
"Iii", and `shown_as` gave him his key's label, because skeleton("iii") is
skeleton("joy"): over HTTP `/people?q=edward+iii` listed King Edward III as
"Edward Joy", and Benedict XIII was "Benedict Xie". 16 records, 794
entries, measured in docs/review/2026-11-09-the-king-is-no-joy.md.
"""
import sqlite3

import pytest

from etl.people import shown_as, standardize_display_names
from etl.persons import regnal_numeral


@pytest.mark.parametrize("token", [
    "I", "II", "III", "Iii", "IIi", "iii", "IIII", "IV", "I'V", "III-",
    "VI", "Vi", "VII", "IX", "X", "XII", "XIII", "XXII", "XXIX", "XXXIX",
])
def test_a_kings_or_a_popes_number_is_read_by_its_letters(token):
    assert regnal_numeral(token)


@pytest.mark.parametrize("token", [
    "", "Joy", "Ive", "Vie", "Xie", "Til", "Lii", "LII", "Cli", "CCC", "XL",
    "IIE", "IUI", "Vill", "Ivo", "Viel", "IIIII",
])
def test_a_word_or_a_misread_number_is_not(token):
    assert not regnal_numeral(token)


@pytest.mark.parametrize("canonical, surname, label, shown", [
    # the measured records: the king, the pope, the kin a date was read as
    ("Edward Iii", "Iii", "Joy", "Edward III"),
    ("Henry Iii", "Iii", "Joy", "Henry III"),
    ("Maud IIi", "IIi", "Joy", "Maud III"),
    ("Nicholas Ii", "Ii", "Joy", "Nicholas II"),
    ("William III-", "III-", "Joy", "William III-"),
    ("Benedict XIII", "XIII", "Xie", "Benedict XIII"),
    ("Gregory XII", "XII", "Xie", "Gregory XII"),
    ("Elizabeth Vi", "Vi", "Vie", "Elizabeth VI"),
    ("Henry I'V", "I'V", "Ive", "Henry I'V"),
    # with no label at all, the number is still printed as the rolls print it
    ("John XXII", "XXII", "", "John XXII"),
    ("George Iii", "Iii", "", "George III"),
])
def test_a_number_is_printed_as_read(canonical, surname, label, shown):
    assert shown_as(canonical, surname, label) == shown


@pytest.mark.parametrize("canonical, surname, label, shown", [
    # a particle before it: a reading of a surname, the rule as before
    ("Ric de Vii", "Vii", "Vie", "Ric de Vie"),
    ("Matheus de Cli", "Cli", "Clie", "Matheus de Clie"),
    # a misread number is not read as one here: that needs a second witness
    ("Edward Til", "Til", "Tilly", "Edward Tilly"),
    ("Edward LII", "LII", "Lye", "Edward Lye"),
    # surnames keep the family's spelling
    ("John de Nevill'", "Nevill'", "Nevill", "John de Nevill"),
    ("John Joye", "Joye", "Joy", "John Joy"),
    ("John Ive", "Ive", "Ive", "John Ive"),
    # a number inside a longer name is no surname this rule reads
    ("Edward Iii Ive", "Iii", "Joy", "Edward Iii Ive"),
])
def test_everything_else_keeps_the_family_rule(canonical, surname, label, shown):
    assert shown_as(canonical, surname, label) == shown


def _corpus():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE persons(id INTEGER PRIMARY KEY, canonical_name TEXT,"
        " display_name TEXT, surname TEXT, entry_count INT, surname_key TEXT);"
        "CREATE TABLE family_labels(surname_key TEXT PRIMARY KEY, label TEXT,"
        " votes INT, source TEXT);"
        "CREATE TABLE person_variants(id INTEGER PRIMARY KEY, person_id INT,"
        " variant_name TEXT, frequency INT, source TEXT,"
        " UNIQUE(person_id, variant_name));")
    conn.executemany(
        "INSERT INTO persons VALUES (?,?,?,?,?,?)", [
            (1, "Edward Iii", "Edward Joy", "Iii", 156, "i"),
            (2, "Maud IIi", "Maud Joy", "IIi", 37, "i"),
            (3, "John Joye", "John Joye", "Joye", 85, "i"),
            (4, "Benedict XIII", "Benedict Xie", "XIII", 58, "ksi"),
            (5, "Robert Xie", "Robert Xie", "Xie", 3, "ksi"),
        ])
    conn.executemany("INSERT INTO family_labels VALUES (?,?,?,?)",
                     [("i", "Joy", 9, "index"), ("ksi", "Xie", 1, "index")])
    return conn


def test_the_pass_shows_the_king_as_the_king_and_the_family_as_the_family():
    conn = _corpus()
    standardize_display_names(conn, quiet=True)
    shown = dict(conn.execute("SELECT id, display_name FROM persons"))
    assert shown == {1: "Edward III", 2: "Maud III", 3: "John Joy",
                     4: "Benedict XIII", 5: "Robert Xie"}


def test_running_the_pass_again_changes_nothing():
    conn = _corpus()
    standardize_display_names(conn, quiet=True)
    assert standardize_display_names(conn, quiet=True) == 0
