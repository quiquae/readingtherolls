"""Once the person match holds a page, a comparison must beat its last score.

Since 2026-11-07 (seventh pass) match_people scores every candidate, and
stops once `limit` persons hold 1.0, since no later one can outrank them. A
query no name holds whole never gets there: `john atte wode a` fills its
page at 0.875 to 0.933 and walks all 213,746 candidates, a matcher built for
every spelling whose bounds reach PERSON_MIN_SCORE. But once `limit` persons
are listed, a person still to come reaches the page only by scoring ABOVE
the score now `limit`-th, because the candidates arrive by entries, most
first, and the list's sort is stable. So that score is the floor for every
comparison after it, and the page is the one scoring every comparison gives.
docs/review/2026-11-07-a-page-held-raises-the-floor.md.

These tests hold both halves: the page is the whole list's head at every
limit, and a page held builds fewer matchers than the whole list. And the
one exception: a NULL count sorts last in the statement but counts as 0 in
the list, above a negative count met before it, so it is held to
PERSON_MIN_SCORE alone.
"""
from __future__ import annotations

import difflib
import random
import shutil
import sqlite3

import pytest

from etl.phonetic import skeleton
from web import searchlib

KEY = skeleton("zqvarnesby")
ALL = 10 ** 9
QUERY = "walter atte zqvarnesbi"


def _connect(path):
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def _mutate(rnd, word):
    letters = "abcdefghijklmnopqrstuvwxyz"
    w = list(word)
    for _ in range(rnd.randint(1, 3)):
        i = rnd.randrange(len(w))
        op = rnd.choice("sid")
        if op == "s":
            w[i] = rnd.choice(letters)
        elif op == "i":
            w.insert(i, rnd.choice(letters))
        elif len(w) > 2:
            del w[i]
    return "".join(w)


@pytest.fixture()
def partial(db_path, tmp_path):
    """500 persons of the query's surname-sound whose names are a few edits
    from it, none holding it whole, with spellings of their own: a page of
    partial scores, held long before the last candidate."""
    rnd = random.Random(20261107)
    p = tmp_path / "partial.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    # forenames other than the query's, so that no person is its identity
    # (1.02), whose score would let the walk stop
    fores = ["Water", "Adam", "Hugh", "Roger", "W."]
    for n in range(1, 501):
        fore = rnd.choice(fores)
        name = f"{fore} atte {_mutate(rnd, 'zqvarnesby')}"
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, forename, surname_key) VALUES"
                  " (?, ?, ?, 'candidate', ?, ?, ?)",
                  (top + n, f"partial-{n}", name, rnd.randint(0, 60), fore,
                   KEY))
        for _ in range(rnd.randint(0, 3)):
            c.execute("INSERT OR IGNORE INTO person_variants (person_id,"
                      " variant_name) VALUES (?, ?)",
                      (top + n, f"{fore} atte {_mutate(rnd, 'zqvarnesby')}"))
    c.commit()
    c.close()
    return p


def _built(monkeypatch):
    built = []
    real = difflib.SequenceMatcher

    class Counting(real):
        def __init__(self, *a, **k):
            built.append(1)
            super().__init__(*a, **k)

    monkeypatch.setattr(difflib, "SequenceMatcher", Counting)
    return built


@pytest.mark.parametrize("limit", [1, 3, 6, 10])
def test_a_page_held_is_the_whole_lists_head_and_asks_less(partial, limit,
                                                           monkeypatch):
    built = _built(monkeypatch)
    conn = _connect(partial)
    try:
        whole = searchlib.match_people(conn, QUERY, limit=ALL)
        for_whole = len(built)
        built.clear()
        page = searchlib.match_people(conn, QUERY, limit=limit)
    finally:
        conn.close()
    assert page == whole[:limit]
    # say how much was seen: a page of partial scores, so the walk cannot
    # stop early and only the floor can save it work
    assert len(page) == limit and all(p["score"] < 1.0 for p in page), page
    assert len(whole) >= 100, len(whole)
    # Measured on this fixture: 21 to 103 matchers of the whole list's 595,
    # at limits 1 to 10. A floor that stays at the first page held, never
    # rising as better persons are met, builds about 400.
    assert len(built) < 0.3 * for_whole, (len(built), for_whole)


def test_a_count_of_none_is_held_to_the_floor_alone(db_path, tmp_path):
    """The statement sorts a NULL count after a negative one, and the list
    counts NULL as 0, above -1. With the page held at the negative person's
    score, the NULL person, scoring the same, must still take its place."""
    p = tmp_path / "none.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    for n, (slug, name, count) in enumerate([
            ("zqvarnby-five", "Adam Zqvarnby", 5),
            ("zqvarnbe-negative", "Adam Zqvarnbe", -1),
            ("zqvarnbe-none", "Adam Zqvarnbe", None)], start=1):
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, forename, surname_key) VALUES"
                  " (?, ?, ?, 'candidate', ?, 'Adam', ?)",
                  (top + n, slug, name, count, skeleton("zqvarnby")))
    c.commit()
    c.close()
    conn = _connect(p)
    try:
        whole = searchlib.match_people(conn, "zqvarnby", limit=ALL)
        got = searchlib.match_people(conn, "zqvarnby", limit=2)
    finally:
        conn.close()
    # the two Zqvarnbes score alike, below the whole name
    assert [(x["slug"], x["score"]) for x in whole] == [
        ("zqvarnby-five", 1.0), ("zqvarnbe-none", 0.849),
        ("zqvarnbe-negative", 0.849)]
    assert got == whole[:2]


def test_a_page_of_identities_asks_no_namesake(db_path, tmp_path,
                                              monkeypatch):
    """Six identities of the query (1.02) arrive first, 300 partial
    namesakes after them, and one more identity last, so the walk cannot
    stop until it meets her. Once the six are held no spelling can beat
    their 1.02, so no namesake is asked: no matcher is built at all."""
    rnd = random.Random(20261107)
    p = tmp_path / "identities.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    rows = [(f"walter-{n}", "Walter Zqvarnesby", 500 - n, "Walter")
            for n in range(6)]
    rows += [(f"adam-{n}", f"Adam {_mutate(rnd, 'zqvarnesby')}", 300 - n,
              "Adam") for n in range(300)]
    rows += [("walter-last", "Walter Zqvarnesby", 0, "Walter")]
    for n, (slug, name, count, fore) in enumerate(rows, start=1):
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, forename, surname_key) VALUES"
                  " (?, ?, ?, 'candidate', ?, ?, ?)",
                  (top + n, slug, name, count, fore, KEY))
    c.commit()
    c.close()
    built = _built(monkeypatch)
    conn = _connect(p)
    try:
        got = searchlib.match_people(conn, "walter zqvarnesby")
        for_page = len(built)
        whole = searchlib.match_people(conn, "walter zqvarnesby", limit=ALL)
    finally:
        conn.close()
    assert got == whole[:6]
    assert [x["slug"] for x in got] == [f"walter-{n}" for n in range(6)]
    # say how much was seen: the whole list asks the namesakes, and lists some
    assert len(built) > for_page == 0, (for_page, len(built))
    assert sum(1 for x in whole if x["slug"].startswith("adam-")) >= 10


@pytest.mark.parametrize("empty", ["", b""])
def test_a_count_stored_as_text_is_not_held(db_path, tmp_path, empty):
    """An INTEGER column keeps '' as text, and SQLite sorts text (and a
    blob) above every number, while the list counts '' as 0. So a person
    whose count is '' arrives first; held, it would raise the floor, and a
    later person scoring the same with 5 entries, whom the list puts first,
    would be refused (the review of 2026-11-07, read-only). Only a count
    that is a number is held."""
    p = tmp_path / "text.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    for n, (slug, count) in enumerate([("text-count", empty), ("five", 5)],
                                      start=1):
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, forename, surname_key) VALUES"
                  " (?, ?, 'Adam Zqvarnbe', 'candidate', ?, 'Adam', ?)",
                  (top + n, slug, count, skeleton("zqvarnby")))
    c.commit()
    order = [r[0] for r in c.execute(
        "SELECT slug FROM persons WHERE slug IN ('text-count', 'five')"
        " ORDER BY entry_count DESC, id")]
    c.close()
    conn = _connect(p)
    try:
        whole = searchlib.match_people(conn, "zqvarnby", limit=ALL)
        got = searchlib.match_people(conn, "zqvarnby", limit=1)
    finally:
        conn.close()
    # say how much was seen: the text count really does arrive first
    assert order == ["text-count", "five"], order
    assert [x["slug"] for x in whole] == ["five", "text-count"]
    assert got == whole[:1]
