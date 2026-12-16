"""A cross-reference names ONE name, and sometimes names a title instead.

Owner, 2026-08-07, open until 2026-09-26:

    "/family/mortmr: Mortimer also holds Marche, Morte"

Both cross-references behind it are real, and both were misread.

1.  The General Index prints "Mortimer. See Mortuo" -- the Latin
    `de Mortuo Mari`. Families are combined by PHONETIC KEY, so importing
    Mortuo imported everyone under `mort`, including fifteen people named
    Morte, whom the index never mentioned.

2.  The General Index prints "March. See Mortuo Mari", fourteen volumes
    over, because Roger Mortimer was Earl of March. That is a statement
    about a TITLE. Read as a spelling it imported everyone under `markh`,
    including twenty-five people named Marche, mostly of the French county
    and the Welsh march, who are not Mortimers at all.

Measured on the served corpus (rolls_public_demo.db, 2026-09-26):

    key `mort`   Mortuo 15, Morte 15, Mort 8, Moret 5, Mortiio 3
    key `markh`  Marche 25, Marchia 12, March' 2, Marchi 1, Marcha 1
    offices      Earl of March, of_place "March", 15 holders
    the page     "12 were knights, 6 were earls of March"

and the page said, before this: "filed here by the sound of the surname:
Mortimer, Marche, Morte and 24 other forms, in 6,159 entries"; after:
"Mortimer, Mort, Mortymer and 18 other forms, in 5,676 entries".

Nobody is deleted by either fix. A person no longer borrowed onto the
Mortimer page is still whole on their own family's page.

These tests call the shipped functions. They do not restate the rule: a
test that reimplements what it is checking passes when the code is wrong.
"""
from __future__ import annotations

import sqlite3

import pytest

from web.offices import title_explains_name
from web.routes.family import matches_index_name


# ---------------------------------------------------------------- part one
# Which spellings ARE the name the index printed. Each of these was read
# off the served corpus, and the people behind them were looked at.

KEEP = ["Mortuo", "Mortue", "Mortoo", "Morto", "Mort"]
DROP = [
    # "Culpabilis de Morte", "Inquisitio de Morte": Latin *de morte*, "of
    # the death", parsed as a surname. Fifteen of them, and not one is a
    # person. (Same fault as the ACT_WORDS rescue in etl.people.)
    "Morte",
    # "John Moret", "Eustac de Moret": a real family of its own.
    "Moret",
    # Mortuo misread -- "Edmund de Mortiio", "Agatha de Mortiio",
    # "Kdmund de Mortiio" -- and dropped anyway, at a knowable cost. It
    # scores 0.769, and nothing measured here parts it from Moret at
    # 0.727 or Marche at 0.769. Three people read under Mortuo instead of
    # Mortimer is the price of not also borrowing the other two.
    "Mortiio",
]


@pytest.mark.parametrize("surname", KEEP)
def test_a_spelling_of_the_printed_name_is_kept(surname):
    assert matches_index_name(surname, "Mortuo"), (
        f"{surname!r} was dropped from a family the index cross-referenced"
        " to Mortuo, losing real members")


@pytest.mark.parametrize("surname", DROP)
def test_a_name_the_index_never_printed_is_not_borrowed(surname):
    assert not matches_index_name(surname, "Mortuo"), (
        f"{surname!r} was borrowed onto a page that never claimed it")


def test_borrowing_asks_for_more_than_linking_does():
    """The 0.70 to 0.80 band is offered as a link, never merged silently.

    Measured over every strong index bridge in the corpus: 1,697 spellings
    fall in that band, and a sample of sixteen ran about two right to one
    wrong (Goushill/Goussull yes, Pulton/Pultney no). If a later change
    lowers the bar to sweep them in, this fails.
    """
    assert matches_index_name("Goussull", "Goushill") is False
    assert not matches_index_name("Pultney", "Pulton")
    assert matches_index_name("Mortimer", "Mortymer"), (
        "a clear spelling of the same name must still combine")


# ---------------------------------------------------------------- part two
# Whether the index was naming a surname at all.

def _corpus() -> sqlite3.Connection:
    """The Mortimer shape: a family holding an earldom named for a place
    that is also somebody else's surname."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE offices (id INTEGER PRIMARY KEY, slug TEXT,
            canonical_name TEXT, title TEXT, of_place TEXT,
            is_religious INT, holder_count INT, also_known_as TEXT);
        CREATE TABLE persons (id INTEGER PRIMARY KEY, surname_key TEXT,
            surname TEXT, titles TEXT);
        INSERT INTO offices (canonical_name, title, of_place, holder_count)
            VALUES ('Earl of March', 'Earl', 'March', 15),
                   ('Earl of Ulster', 'Earl', 'Ulster', 9);
        INSERT INTO persons (surname_key, surname, titles) VALUES
            ('mortmr', 'Mortuo Mari', 'Earl of March; Lord of Wigmore'),
            ('mortmr', 'Mortimer', NULL),
            ('dispnsr', 'Despenser', 'Chamberlain');
    """)
    return conn


def test_a_title_cross_reference_is_not_a_spelling():
    conn = _corpus()
    assert title_explains_name(conn, "mortmr", "March") == "Earl of March", (
        "the index links March to Mortimer through the earldom, and the"
        " page borrowed everyone whose surname sounds like March")


def test_a_real_name_cross_reference_still_combines():
    """The guard must not refuse ordinary spelling bridges."""
    conn = _corpus()
    assert title_explains_name(conn, "mortmr", "Mortuo") is None
    assert title_explains_name(conn, "dispnsr", "Spencer") is None


def test_a_title_this_family_never_held_explains_nothing():
    """Holding the earldom is the evidence, not the earldom existing."""
    conn = _corpus()
    assert title_explains_name(conn, "dispnsr", "March") is None, (
        "a family that never held the earldom of March had a cross-"
        "reference refused on the strength of somebody else's title")
    assert title_explains_name(conn, "mortmr", "Ulster") is None


def test_the_route_asks_both_questions(client):
    """Both guards reach the page, in the order that matters: the title
    test decides whether to borrow at all, the spelling test decides whom.
    """
    import inspect
    from web.routes import family as fam
    # The sequence is `family_members` since 2026-11-09, module-level, so
    # this reads it alone; reading the whole module matched the import of
    # title_explains_name at its top, and passed whatever the order.
    src = inspect.getsource(fam.family_members)
    assert src.index("title_explains_name(") < src.index(
        "fetch_members(conn, keys, pulled_labels)"), (
        "the title test must run before members are borrowed")
