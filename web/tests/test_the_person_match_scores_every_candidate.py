"""The person match beside a search scores every candidate it finds.

Until 2026-11-07 match_people's candidate statement ended `LIMIT 3000`, and
the candidates arrive best attested first, so past 3,000 the least attested
were never scored however well their name matched, and nothing on the page
said so: a cut list looks exactly like a whole one. 8 of 150 searches on the
served corpus reached it (`john` has 35,302 candidates, `william` 25,340) and
7 of 60 on the VPS's (docs/review/2026-11-07-what-holds-a-search-on-the-vps.md
§6); a last word of one letter (`j a`) has 212,981.

Scoring them all is affordable because difflib bounds its own answer without
doing the work: ratio() <= quick_ratio() <= 2*min(len)/(len+len). A
comparison whose bound cannot reach PERSON_MIN_SCORE, or the best the person
already has, cannot change whether that person is listed or their score, so
it is skipped, as match_places has skipped them since September. These tests
hold both halves: a rare name past the old cut is found, and every score
listed is the one scoring every comparison in full gives.
"""
from __future__ import annotations

import difflib
import random
import shutil
import sqlite3

import pytest

from etl.forenames import forename_key
from etl.phonetic import skeleton
from web import searchlib

KEY = skeleton("zqvarn")
NAMESAKES = 3005            # past the old cut of 3,000
ALL = 10 ** 9               # the whole scored list, not a page's six


class Asked(sqlite3.Connection):
    """A connection that remembers every statement and its arguments."""

    def execute(self, sql, params=()):
        self.asked.append((sql, tuple(params)))
        return super().execute(sql, params)


def _connect(path):
    conn = sqlite3.connect(str(path), factory=Asked)
    conn.asked = []
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture()
def crowded(db_path, tmp_path):
    """3,005 better-attested persons who share the query's surname-sound, so
    are candidates, and whose names do not score; and one rare person whose
    name does, attested once, so last in the candidates' order."""
    p = tmp_path / "crowded.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    c.executemany(
        "INSERT INTO persons (id, slug, canonical_name, status, entry_count,"
        " forename, surname_key) VALUES (?, ?, 'Adam Elsewhere', 'candidate',"
        " 10, 'Adam', ?)",
        [(top + n, f"adam-elsewhere-{n}", KEY)
         for n in range(1, NAMESAKES + 1)])
    rare = top + NAMESAKES + 1
    c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
              " entry_count, forename, surname_key) VALUES"
              " (?, 'cecily-zqvarn', 'Cecily Zqvarn', 'candidate', 1,"
              " 'Cecily', ?)", (rare, KEY))
    c.commit()
    c.close()
    return p


def _candidate_statements(conn):
    return [a for a in conn.asked if "person_variants" in a[0]]


@pytest.mark.parametrize("q", ["zqvarn", "cecily zqvarn"])
def test_a_rare_name_past_three_thousand_namesakes_is_found(crowded, q):
    conn = _connect(crowded)
    try:
        got = searchlib.match_people(conn, q)
        (sql, args), = _candidate_statements(conn)
        candidates = conn.execute(sql, args).fetchall()
    finally:
        conn.close()
    # say how much was seen: the rare person really is past the old cut
    assert len(candidates) > 3000, len(candidates)
    assert [r["slug"] for r in candidates].index("cecily-zqvarn") >= 3000
    assert [p["slug"] for p in got] == ["cecily-zqvarn"], got
    # by spelling it is the whole name; by identity it outranks any spelling
    assert got[0]["score"] == (1.0 if q == "zqvarn" else 1.02)


def test_the_candidate_statement_carries_no_limit(crowded):
    conn = _connect(crowded)
    try:
        searchlib.match_people(conn, "cecily zqvarn")
        (sql, _args), = _candidate_statements(conn)
    finally:
        conn.close()
    assert "LIMIT" not in sql.upper(), sql


# ---- every score listed is the one a full scoring gives --------------------

def _reference(rows, q):
    """match_people's scoring as it was written before the bounds, every
    comparison made, applied to the same candidate rows."""
    qn = searchlib._search_fold(q)
    qtokens = qn.split()
    qlast = qtokens[-1]
    qfore_key = forename_key(qtokens[0]) if len(qtokens) >= 2 else ""
    skel = skeleton(qlast)
    scored = []
    for r in rows:
        if not (r["surname_key"] or "").strip():
            continue
        names = [r["canonical_name"]] + [
            v for v in (r["variants"] or "").split("; ") if v]
        best = 0.0
        for nm in names:
            nn = searchlib._search_fold(nm)
            if not nn:
                continue
            full = difflib.SequenceMatcher(None, qn, nn).ratio()
            nlast = nn.split()[-1]
            last = difflib.SequenceMatcher(None, qlast, nlast).ratio() * 0.97
            sub = 1.0 if len(qn) >= 4 and qn in nn else 0.0
            best = max(best, full, last, sub)
        if (qfore_key and r["surname_key"] == skel
                and forename_key(r["forename"]) == qfore_key):
            best = max(best, 1.02)
        if best >= 0.8:
            scored.append((best, r["entry_count"] or 0, r))
    scored.sort(key=lambda t: (-t[0], -t[1]))
    return [(r["slug"], round(s, 3)) for s, _, r in scored]


def _mutate(rnd, word):
    letters = "abcdefghijklmnopqrstuvwxyz"
    w = list(word)
    for _ in range(rnd.randint(0, 4)):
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
def near(db_path, tmp_path):
    """Persons whose names are a few edits from the queries' words, some by
    the queries' surname-sound and some by containing its letters, with
    spellings of their own: names on both sides of every bound."""
    rnd = random.Random(20261107)
    p = tmp_path / "near.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    fores = ["Joan", "Johanna", "Adam", "Cecily", "Walter", "W.", ""]
    words = ["zqvarnesby", "zqvarn", "zqvarneby"]
    for n in range(1, 601):
        fore = rnd.choice(fores)
        sur = _mutate(rnd, rnd.choice(words))
        if rnd.random() < 0.2:
            sur = "de " + sur
        name = f"{fore} {sur}".strip()
        key = skeleton(rnd.choice(words + [sur.split()[-1]]))
        if rnd.random() < 0.05:
            key = ""                      # a bare-forename bucket
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, forename, surname_key) VALUES"
                  " (?, ?, ?, 'candidate', ?, ?, ?)",
                  (top + n, f"near-{n}", name, rnd.randint(0, 40),
                   fore or None, key))
        for _ in range(rnd.randint(0, 3)):
            c.execute("INSERT OR IGNORE INTO person_variants (person_id,"
                      " variant_name) VALUES (?, ?)",
                      (top + n, f"{fore} {_mutate(rnd, sur)}".strip()))
    c.commit()
    c.close()
    return p


QUERIES = ["zqvarnesby", "joan zqvarnesby", "johanna de zqvarneby", "zqvarn",
           "zqv", "adam zqv", "zqvarnesbyy", "walter de la zqvarnesby",
           "cecily zqvarnes", "w zqvarn"]


@pytest.mark.parametrize("q", QUERIES)
def test_every_score_listed_is_what_scoring_every_comparison_gives(near, q):
    conn = _connect(near)
    try:
        got = searchlib.match_people(conn, q, limit=ALL)
        (sql, args), = _candidate_statements(conn)
        rows = conn.execute(sql, args).fetchall()
    finally:
        conn.close()
    want = _reference(rows, q)
    assert [(p["slug"], p["score"]) for p in got] == want
    # say how much was seen: candidates, and some listed below a whole name,
    # where a bound decides
    assert len(rows) >= 50, len(rows)
    assert any(0.8 <= s < 1.0 for _, s in want), want


def test_the_bounds_are_tested_where_they_bite(near):
    """Across the queries, persons listed by a partial match and persons a
    bound refused both occur, so the equality above is not vacuous."""
    listed_partial = refused = 0
    conn = _connect(near)
    try:
        for q in QUERIES:
            conn.asked = []
            searchlib.match_people(conn, q, limit=ALL)
            (sql, args), = _candidate_statements(conn)
            rows = conn.execute(sql, args).fetchall()
            want = _reference(rows, q)
            listed_partial += sum(1 for _, s in want if 0.8 <= s < 1.0)
            refused += len(rows) - len(want)
    finally:
        conn.close()
    assert listed_partial >= 30, listed_partial
    assert refused >= 300, refused


# Every letter of "joan de zqvarnesby" matched, in order, inside a longer
# name: the whole-name ratio is then EQUAL to its own length bound, so these
# are listed only if the bound is exact and compared with >=. The second is
# 36/45, the floor itself.
EDGE = [("Joan del Zqvarnesby attes", 0.837),
        ("Joan del Zqvarnesby attesxy", 0.8)]


def test_a_person_scored_at_the_bound_itself_is_listed(db_path, tmp_path):
    p = tmp_path / "edge.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    for n, (name, _score) in enumerate(EDGE, start=1):
        # no forename and another surname-sound: found by its letters, and
        # scored by the whole name alone (its last word is nothing like it)
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, surname_key) VALUES (?, ?, ?, 'candidate',"
                  " ?, ?)", (top + n, f"edge-{n}", name, 3 - n,
                             skeleton("attes")))
    c.commit()
    c.close()
    q = "joan de zqvarnesby"
    conn = _connect(p)
    try:
        got = searchlib.match_people(conn, q, limit=ALL)
        (sql, args), = _candidate_statements(conn)
        rows = conn.execute(sql, args).fetchall()
    finally:
        conn.close()
    edge = [(f"edge-{n}", s) for n, (_name, s) in enumerate(EDGE, start=1)]
    assert [x for x in _reference(rows, q) if x[0].startswith("edge-")] == edge
    assert [(p["slug"], p["score"]) for p in got
            if p["slug"].startswith("edge-")] == edge


# ---- stopping early changes nothing ----------------------------------------

@pytest.mark.parametrize("q", QUERIES)
@pytest.mark.parametrize("limit", [1, 2, 5, 6, 8])
def test_a_page_of_matches_is_the_head_of_the_whole_list(near, q, limit):
    conn = _connect(near)
    try:
        whole = searchlib.match_people(conn, q, limit=ALL)
        assert searchlib.match_people(conn, q, limit=limit) == whole[:limit]
    finally:
        conn.close()


def test_the_walk_stops_once_the_page_is_settled(near, monkeypatch):
    """`zqvarn` is inside most of the fixture's names, so six persons hold
    1.0 long before the last candidate: the walk folds fewer spellings for
    a page of six than for the whole list, and gives the same six."""
    calls = []
    real = searchlib._search_fold
    monkeypatch.setattr(searchlib, "_search_fold",
                        lambda s: calls.append(s) or real(s))
    conn = _connect(near)
    try:
        page = searchlib.match_people(conn, "zqvarn")
        for_page = len(calls)
        calls.clear()
        whole = searchlib.match_people(conn, "zqvarn", limit=ALL)
    finally:
        conn.close()
    assert page == whole[:6] and len(page) == 6
    assert all(p["score"] >= 1.0 for p in page)
    assert 0 < for_page < len(calls) / 4, (for_page, len(calls))


def _people(db_path, tmp_path, rows):
    p = tmp_path / "few.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    for n, (slug, name, count, fore, key) in enumerate(rows, start=1):
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, forename, surname_key) VALUES"
                  " (?, ?, ?, 'candidate', ?, ?, ?)",
                  (top + n, slug, name, count, fore, key))
    c.commit()
    c.close()
    return p


def test_an_identity_met_last_still_heads_the_page(db_path, tmp_path):
    """Three better-attested persons hold 1.0 before the one identity, who
    has one entry: their name holds the whole query, but their surname is
    filed under another sound, so they are not the query's identity. A walk
    that stopped at two perfect scores would never meet the person the page
    must put first."""
    p = _people(db_path, tmp_path, [
        (f"joan-zqvarnes-{n}", "Joan Zqvarnes", 10, "Joan",
         skeleton("zqvarnes")) for n in range(3)] + [
        ("joan-zqvarne", "Joan Zqvarne", 1, "Joan", KEY)])
    conn = _connect(p)
    try:
        got = searchlib.match_people(conn, "joan zqvarn", limit=2)
    finally:
        conn.close()
    assert skeleton("zqvarnes") != KEY
    assert [x["slug"] for x in got] == ["joan-zqvarne", "joan-zqvarnes-0"]
    assert [x["score"] for x in got] == [1.02, 1.0]


def test_a_count_of_none_after_a_negative_one_is_not_cut(db_path, tmp_path):
    """The statement sorts a NULL count last and a negative one before it,
    but the list counts NULL as 0, above -1. Two perfect scores in hand
    after the negative row must not end the walk before the NULL one."""
    p = _people(db_path, tmp_path, [
        ("zqvarnby-five", "Adam Zqvarnby", 5, "Adam", KEY),
        ("zqvarnby-negative", "Adam Zqvarnby", -1, "Adam", KEY),
        ("zqvarnby-none", "Adam Zqvarnby", None, "Adam", KEY)])
    conn = _connect(p)
    try:
        got = searchlib.match_people(conn, "zqvarnby", limit=2)
    finally:
        conn.close()
    assert [x["slug"] for x in got] == ["zqvarnby-five", "zqvarnby-none"]


# ---- the fold's ASCII road is the long road --------------------------------

def _long_fold(s):
    import re

    from etl.textnorm import ascii_fold
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]+", "", ascii_fold(s))).strip()


def test_an_ascii_name_folds_as_it_did():
    rnd = random.Random(20261107)
    alphabet = [chr(c) for c in range(128)]
    tricky = ["", " ", "\t\n", "John  de\tSackvill'", "W.  de  la  Pole",
              "ABBOT of St. Albans", "  x  ", "\x0b\x0c\x1c\x1f", "a\x7fb",
              "Ralph fitz-Nicholas", "1327", "O'Brien"]
    samples = tricky + ["".join(rnd.choice(alphabet)
                                for _ in range(rnd.randint(0, 30)))
                        for _ in range(5000)]
    for s in samples:
        assert searchlib._search_fold(s) == _long_fold(s), repr(s)
    # and the long road is still taken where it must be
    for s in ["Despensér", "Æthelred", "Þomas", "Ð", "œuvre"]:
        assert searchlib._search_fold(s) == _long_fold(s), repr(s)


# ---- the letters' bound needs no matcher -----------------------------------

def test_the_shared_letters_are_difflibs_own_quick_ratio():
    """quick_ratio() is 2 * (letters shared, with repeats) / (len+len). The
    count is made without a SequenceMatcher, and must give difflib's float
    exactly, or the bound would refuse what difflib lets through."""
    rnd = random.Random(20261107)
    alphabet = "abcdeilnorsz "
    for _ in range(4000):
        a = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(1, 18)))
        b = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(1, 30)))
        ours = 2.0 * searchlib._shared_letters(searchlib._letters(a), b) \
            / (len(a) + len(b))
        assert ours == difflib.SequenceMatcher(None, a, b).quick_ratio(), (a, b)


def test_a_limit_that_is_no_count_slices_the_whole_list(near):
    conn = _connect(near)
    try:
        whole = searchlib.match_people(conn, "zqvarn", limit=ALL)
        assert searchlib.match_people(conn, "zqvarn", limit=None) == whole
        assert searchlib.match_people(conn, "zqvarn", limit=-2) == whole[:-2]
    finally:
        conn.close()


def test_no_matcher_is_built_where_the_letters_refuse(near, monkeypatch):
    """The review of 2026-11-07 timed `john atte wode a` at 27.15 s: no name
    held it whole, so the walk could not stop, and a SequenceMatcher was
    built for every spelling only to ask its quick_ratio(). Now one is built
    only where both bounds already pass at the floor."""
    q = "walter atte zqvarnesbi"
    real = difflib.SequenceMatcher
    qn = searchlib._search_fold(q)
    qlast = qn.split()[-1]
    conn = _connect(near)
    try:
        searchlib.match_people(conn, q, limit=ALL)
        (sql, args), = _candidate_statements(conn)
        rows = conn.execute(sql, args).fetchall()
        # an upper bound on the matchers the walk may build: every pair of
        # (spelling, query or last word) whose bounds pass at the floor
        passing = pairs = 0
        for r in rows:
            for nm in [r["canonical_name"]] + [
                    v for v in (r["variants"] or "").split("; ") if v]:
                nn = searchlib._search_fold(nm)
                if not nn:
                    continue
                for a, b, w in ((qn, nn, 1.0), (qlast, nn.split()[-1], 0.97)):
                    pairs += 1
                    m = real(None, a, b)
                    passing += (m.real_quick_ratio() * w >= 0.8
                                and m.quick_ratio() * w >= 0.8)
        built = []

        class Counting(real):
            def __init__(self, *a, **k):
                built.append(1)
                super().__init__(*a, **k)

        monkeypatch.setattr(difflib, "SequenceMatcher", Counting)
        searchlib.match_people(conn, q, limit=ALL)
    finally:
        conn.close()
    assert len(built) <= passing < pairs / 4, (len(built), passing, pairs)
