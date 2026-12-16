"""A reader must be told when the text in front of them is not the English
calendar.

The home page promises "the editors' English summaries of the rolls".
21 volumes are the Latin originals and 2 are mixed -- 75,330 entries, 12.9%
of the corpus -- and before `volumes.language` nothing in the schema
recorded which was which, so no page could say.

The measurement is not retested here: `test_a_latin_volume_is_never_re_ocrd`
owns the rate-of-"the" and the committed CSV. What this file guards is the
LOAD -- that the corpus ends up carrying the answer, with no hole, and that
a hole is refused loudly rather than left to read as English.
"""
from __future__ import annotations

import csv
import os
import sqlite3

import pytest

from etl.volumelanguage import DEFAULT_CSV, LANGUAGES, load, read_answer


def _db(codes):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY,"
                 " volume_code TEXT, title TEXT, entry_count INTEGER)")
    conn.executemany("INSERT INTO volumes (volume_code, entry_count)"
                     " VALUES (?, ?)", [(c, 10) for c in codes])
    return conn


def _two_real_codes():
    answer = read_answer()
    latin = next(c for c, l in answer.items() if l == "latin")
    english = next(c for c, l in answer.items() if l == "english")
    return latin, english


def test_the_column_carries_the_measured_answer():
    latin, english = _two_real_codes()
    conn = _db([latin, english])
    load(conn, quiet=True)
    got = dict(conn.execute("SELECT volume_code, language FROM volumes"))
    assert got == {latin: "latin", english: "english"}


def test_loading_twice_changes_nothing():
    latin, english = _two_real_codes()
    conn = _db([latin, english])
    load(conn, quiet=True)
    first = sorted(conn.execute("SELECT volume_code, language FROM volumes"))
    load(conn, quiet=True)
    assert sorted(conn.execute(
        "SELECT volume_code, language FROM volumes")) == first


def test_a_volume_with_no_measured_language_is_refused():
    """A NULL here reads as English to any template that tests for the
    exception, so it must not be possible to get one by accident."""
    latin, _ = _two_real_codes()
    conn = _db([latin, "some/volume-nobody-measured"])
    with pytest.raises(ValueError, match="no measured"):
        load(conn, quiet=True)
    # and it must name the volume, not just count it
    try:
        load(conn, quiet=True)
    except ValueError as e:
        assert "some/volume-nobody-measured" in str(e)


def test_an_unknown_language_word_is_refused(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("volume_code,language\nx/y,Latin\n")
    with pytest.raises(ValueError, match="not one of"):
        read_answer(str(p))


def test_the_committed_answer_covers_every_volume_in_the_served_corpus():
    """The one that matters: the CSV and the corpus must not have drifted
    apart. `load` refuses on a gap, so a drift here is a failed ship, not a
    silent hole -- this catches it at test time instead."""
    db = os.path.join(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))),
        "data", "db.nosync", "rolls_public_demo.db")
    if not os.path.exists(db):
        pytest.skip("the served corpus is not on this machine")
    answer = read_answer()
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    codes = [r[0] for r in conn.execute("SELECT volume_code FROM volumes")]
    conn.close()
    missing = [c for c in codes if c not in answer]
    assert not missing, (
        f"{len(missing)} of {len(codes)} volumes were never measured;"
        f" re-run scripts/volume_language.py: {missing[:5]}")


def test_every_language_in_the_committed_answer_is_in_the_vocabulary():
    assert set(read_answer().values()) <= set(LANGUAGES)
