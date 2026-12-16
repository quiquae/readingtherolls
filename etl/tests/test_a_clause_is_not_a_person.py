"""A clause fragment read as a man: "Writing of John" is the deed of John.

`is_unidentified_name` tested the SHAPE of a name and never whether the
words were a name at all, so the extractor's 32 people called Writing --
268 entries, and "Writing of Johan" the third most-connected PERSON on the
site with 35 relatives -- passed every guard there was.

TWO THINGS ARE GUARDED HERE, and the second is the one that rots.

1. The rule itself: an act word in the forename slot is not a person, and
   the ordinary patronymics it sits next to still are.

2. `etl.relations.ACT_WORDS` is frozen in code for speed, and its evidence
   lives in `data/aalt/act_words.csv`. Nothing but a test stops those two
   drifting, and a hand-edited word list that no longer matches its own
   measurement is how a closed vocabulary becomes folklore.

THE RULE THAT WAS TRIED FIRST AND IS WRONG is recorded below as a test, so
nobody rebuilds it: "the surname is a known forename and the first word is
not" condemns 520 records on the served corpus, most of them real people.
"""
from __future__ import annotations

import csv
import os

import pytest

from etl.people import is_unidentified_name
from etl.relations import ACT_WORDS, TITLE_WORDS

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CSV_PATH = os.path.join(ROOT, "data", "aalt", "act_words.csv")


@pytest.mark.parametrize("fore,sur", [
    ("Writing", "John"), ("Writing", "Johan"), ("writing", "Thomas"),
    ("Heir", "Agnes"), ("Pourparty", "Joan"),
])
def test_an_act_word_is_not_a_person(fore, sur):
    assert is_unidentified_name(fore, sur), (
        f"{fore} {sur} is presented as an individual")


@pytest.mark.parametrize("fore,sur", [
    ("Joan", "William"),      # a real patronymic surname
    ("Margaret", "John"),
    ("Maurice", "Thomas"),    # Maurice fitz Thomas, Earl of Desmond
    ("Elizabeth", "William"),
    ("Roger", "Mortimer"),
])
def test_an_ordinary_name_survives_it(fore, sur):
    """These are exactly the records the FIRST attempt at this rule
    condemned. If this fails, the vocabulary has swallowed real people."""
    assert not is_unidentified_name(fore, sur), (
        f"{fore} {sur} is a person and was flagged")


def test_the_frozen_list_still_matches_its_own_measurement():
    """ACT_WORDS is frozen in etl/relations.py because
    `is_unidentified_name` runs over every person in the corpus. The
    measurement it came from is committed beside it. They must agree."""
    if not os.path.exists(CSV_PATH):
        pytest.skip("the measurement has not been run on this checkout")
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    measured = {r["word"].strip().lower()
                for r in rows if r["verdict"] == "not-a-forename"}
    assert measured == set(ACT_WORDS), (
        "etl.relations.ACT_WORDS and data/aalt/act_words.csv disagree.\n"
        f"  only in the code: {sorted(set(ACT_WORDS) - measured)}\n"
        f"  only in the file: {sorted(measured - set(ACT_WORDS))}\n"
        "Re-run scripts/act_words.py, or correct the tuple.")


def test_the_measurement_separates_the_two_populations():
    """The claim the rule rests on: act words and real forenames do not
    overlap on the lower-case share, so no threshold has to be argued. If a
    later corpus closes that gap, the rule needs rethinking and this says
    so rather than letting a threshold quietly decide."""
    if not os.path.exists(CSV_PATH):
        pytest.skip("the measurement has not been run on this checkout")
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f)
                if r["verdict"] in ("not-a-forename", "forename")
                and r["lower_share"]]
    acts = [float(r["lower_share"]) for r in rows
            if r["verdict"] == "not-a-forename"]
    names = [float(r["lower_share"]) for r in rows if r["verdict"] == "forename"]
    assert acts and names, "the measurement found only one of the two kinds"
    assert min(acts) > max(names), (
        f"the populations overlap: the quietest act word is {min(acts)} and"
        f" the loudest forename is {max(names)}. The rule is a threshold"
        " argument now, not a separation.")


def test_the_two_vocabularies_do_not_overlap():
    """A word cannot be both an office and a clause fragment; if one turns
    up in both lists, one of them is wrong."""
    assert not (set(ACT_WORDS) & set(TITLE_WORDS)), (
        f"in both ACT_WORDS and TITLE_WORDS: "
        f"{sorted(set(ACT_WORDS) & set(TITLE_WORDS))}")


def test_the_rule_that_was_tried_first_is_not_the_rule():
    """Recorded so it is not rebuilt. "surname is a confirmed forename and
    the first word is not" reads Maurice fitz Thomas, Margaret John and
    Joan William as clause fragments, because forename_forms.csv confirms
    only ~320 words and marks 4,968 too-rare-to-say: outside that list
    means UNKNOWN, never "not a name"."""
    path = os.path.join(ROOT, "data", "aalt", "forename_forms.csv")
    if not os.path.exists(path):
        pytest.skip("the forename vocabulary is not on this checkout")
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    confirmed = {r["variant"].strip().lower() for r in rows
                 if r["variant_kind"] == "forename"}
    for name in ("maurice", "margaret", "joan", "roger", "eleanor"):
        if name not in confirmed:
            break
    else:
        pytest.fail("every name tried is now confirmed; re-examine the"
                    " rejected rule, it may have become viable")
    # and the rule this file DOES use leaves them alone
    assert not is_unidentified_name("Maurice", "Thomas")


def test_an_office_cannot_rescue_a_clause_fragment():
    """`flag_unidentified_names` spares a bare-named record that carries
    exactly one office, and names it for that office. A clause fragment must
    not be eligible: an office attached to "Writing of John" names nothing,
    and the corpus would have grown a "Writing of John, Knight"."""
    import sqlite3
    from etl.people import flag_unidentified_names
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY, forename TEXT,"
                 " surname TEXT, canonical_name TEXT, display_name TEXT,"
                 " titles TEXT, unidentified INTEGER DEFAULT 0)")
    conn.executemany(
        "INSERT INTO persons (id, forename, surname, canonical_name,"
        " display_name, titles) VALUES (?,?,?,?,?,?)",
        [(1, "Writing", "John", "Writing of John", "Writing of John",
          "Knight"),
         # the control: a real bare name with one office IS still rescued
         (2, "John", "", "John Fitz", "John Fitz", "Goldsmith of London")])
    flag_unidentified_names(conn, quiet=True)
    frag = conn.execute("SELECT display_name, unidentified FROM persons"
                        " WHERE id=1").fetchone()
    assert frag["unidentified"] == 1, "a clause fragment was spared"
    assert frag["display_name"] == "Writing of John", (
        f"a clause fragment was named for an office: {frag['display_name']!r}")
    real = conn.execute("SELECT display_name, unidentified FROM persons"
                        " WHERE id=2").fetchone()
    assert real["unidentified"] == 0, (
        "the rescue is switched off entirely, not just for clause fragments")
    assert real["display_name"] == "John Fitz, Goldsmith of London"
