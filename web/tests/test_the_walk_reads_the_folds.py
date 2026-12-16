"""The walk reads each candidate's folds from person_folds, and folds nothing.

match_people folded every spelling of every candidate it read: `john atte
wode a` read 213,746 candidates and folded their 573,988 spellings, about
1.6 to 2.0 s of its walk on the laptop (2026-11-07). etl.precompute writes
every person's distinct folds (person_folds), and since 2026-11-08 their
stamp names the corpus as well as the fold, so where the table is usable the
candidate statement joins it in place of person_variants and the walk reads
the folds. These tests hold that it reads them and folds only the query,
that no answer moves (the whole list and every page a route asks for), that
a table the corpus has moved past is not read, and that the variants a
listed person shows are still its own, read only for the persons listed.
docs/review/2026-11-08-the-walk-reads-the-folds.md.
"""
from __future__ import annotations

import random
import shutil
import sqlite3

import pytest

from etl import precompute
from etl.phonetic import skeleton
from etl.textnorm import search_fold
from web import searchlib

ALL = 10 ** 9

# (canonical name, forename, surname key, entry count, variants)
NAMED = [
    # a long query's person (not narrowed: 14 letters), its variants
    # inserted out of their index's order
    ("Johannes atte Wode", "Johannes", skeleton("wode"), 5,
     ["Jon atte Wodde", "John atte Wode", "Johan atte Wode"]),
    # an identity of `joan sackville`, by forename and sound
    ("Joan de Sakeville", "Joan", skeleton("sackville"), 2,
     ["Johanna de Sakevill"]),
    # a variant holding '; ', which the walk compares as two pieces
    ("Gilbert Quex", "Gilbert", skeleton("quex"), 4, ["J A; Gilbertus Quex"]),
    # the identity of `joan zqx` (forename and sound) whose every spelling
    # folds to nothing, so it has no row in person_folds: only a LEFT JOIN
    # keeps it a candidate (the review of 2026-11-08)
    ("1327", "Joan", skeleton("zqx"), 3, []),
    # a candidate of `joan zqx` by its sound, not its identity, with no row
    # either: the join hands the walk no folds at all
    ("1328", "", skeleton("zqx"), 2, []),
    ("Walter Zqvarne", "Walter", skeleton("zqvarne"), 6,
     ["Zqvarne Walter", "Walterus Zqvarn", "Walter de Zqvarne"]),
    # no variants at all: the page shows '' for them, never None
    ("Walter Zqvarnesby", "Walter", skeleton("zqvarnesby"), 1, []),
]

QUERIES = ["john atte wode", "johannes atte wode", "joan sackville",
           "gilbert quex", "gilbertus quex", "joan zqx", "walter zqvarne",
           "zqvarne", "walter atte wode", "j a", "jo ab", "w de a",
           "john a", "william de la pole", "richard mortimer", "le",
           "a de", "atte wo", "despenser", "thomas de la more a"]


def _random_names(rnd, n):
    syll = ["jo", "an", "wil", "li", "am", "de", "la", "po", "le", "ric",
            "hard", "mor", "ti", "mer", "a", "b", "ys", "ab", "atte", "wo",
            "de", "wode", "tho", "mas"]
    out = []
    for _ in range(n):
        words = ["".join(rnd.choice(syll) for _ in range(rnd.randint(1, 3)))
                 for _ in range(rnd.randint(1, 4))]
        out.append(" ".join(w.capitalize() for w in words))
    return out


@pytest.fixture()
def corpus(db_path, tmp_path):
    """The test corpus with the named persons above and 500 random ones,
    each with up to three variants inserted in no order."""
    p = tmp_path / "people.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    rnd = random.Random(20261108)
    rows, variants = [], []
    for i, (name, fore, key, n, vs) in enumerate(NAMED, start=1):
        rows.append((top + i, f"named-{i}", name, n, fore, key))
        variants += [(top + i, v) for v in vs]
    names = _random_names(rnd, 500)
    for j, name in enumerate(names, start=len(NAMED) + 1):
        last = name.split()[-1]
        rows.append((top + j, f"random-{j}", name, rnd.randint(0, 40),
                     name.split()[0], skeleton(last.lower())))
        for v in rnd.sample(names, rnd.randint(0, 3)):
            variants.append((top + j, v))
    c.executemany("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, forename, surname_key) VALUES"
                  " (?, ?, ?, 'candidate', ?, ?, ?)", rows)
    c.executemany("INSERT OR IGNORE INTO person_variants (person_id,"
                  " variant_name) VALUES (?, ?)", variants)
    c.commit()
    c.close()
    return p


def _with_folds(path, tmp_path, name="folds.db"):
    q = tmp_path / name
    shutil.copy(path, q)
    c = sqlite3.connect(str(q))
    precompute.write_person_folds(c)
    c.commit()
    c.close()
    return q


class Asked(sqlite3.Connection):
    def execute(self, sql, params=()):
        self.asked.append((sql, tuple(params)))
        return super().execute(sql, params)


def _connect(path, asked=False):
    c = sqlite3.connect(str(path), factory=Asked if asked else sqlite3.Connection)
    if asked:
        c.asked = []
    c.row_factory = sqlite3.Row
    return c


def _queries(path):
    rnd = random.Random(8)
    c = _connect(path)
    try:
        names = [r[0] for r in c.execute("SELECT canonical_name FROM persons"
                                         " WHERE slug LIKE 'random-%'")]
    finally:
        c.close()
    return QUERIES + rnd.sample(names, 50) + [
        " ".join(n.split()[:2]) for n in rnd.sample(names, 30)]


@pytest.mark.parametrize("limit", [5, 6, 8, ALL])
def test_reading_the_folds_changes_no_answer(corpus, tmp_path, limit):
    """The routes ask 5, 6 and 8; ALL is the whole scored list."""
    plain = _connect(corpus)
    folded = _connect(_with_folds(corpus, tmp_path))
    listed = long_listed = with_variants = 0
    try:
        assert not precompute.person_folds_usable(plain)
        assert precompute.person_folds_usable(folded)
        for q in _queries(corpus):
            want = searchlib.match_people(plain, q, limit=limit)
            assert searchlib.match_people(folded, q, limit=limit) == want, q
            listed += len(want)
            with_variants += sum(1 for p in want if p["variants"])
            if len(search_fold(q)) > searchlib.NARROW_QUERY_LETTERS:
                long_listed += len(want)
    finally:
        plain.close()
        folded.close()
    # say how much was compared: persons listed, persons showing variants,
    # and persons listed by queries the narrowing is not asked for, which
    # only this change reads the folds for
    assert listed > 100, listed
    assert with_variants > 50, with_variants
    assert long_listed > 20, long_listed


def test_the_walk_folds_only_the_query_where_it_reads_the_table(corpus, tmp_path):
    calls = []
    real = searchlib._search_fold
    plain = _connect(corpus)
    folded = _connect(_with_folds(corpus, tmp_path))
    counts = {}
    try:
        searchlib._search_fold = lambda s: calls.append(s) or real(s)
        for label, conn in (("plain", plain), ("folded", folded)):
            for q in ("john atte wode", "j a", "walter zqvarne"):
                calls.clear()
                searchlib.match_people(conn, q, limit=ALL)
                counts[(label, q)] = len(calls)
    finally:
        searchlib._search_fold = real
        plain.close()
        folded.close()
    for q in ("john atte wode", "j a", "walter zqvarne"):
        assert counts[("folded", q)] == 1, counts       # the query, no more
    # every spelling of every candidate, where the walk cannot stop early
    # (`walter zqvarne` stops at once: its identity, and a name holding it)
    assert counts[("plain", "john atte wode")] > 50, counts
    assert counts[("plain", "j a")] > 50, counts
    assert counts[("plain", "walter zqvarne")] >= 2, counts


def test_no_fold_holds_what_the_folds_are_joined_by():
    assert len(searchlib.FOLD_JOIN) == 1
    assert search_fold(f"a{searchlib.FOLD_JOIN}b") == "ab"
    probes = precompute.fold_probes()
    assert len(probes) > 2000, len(probes)
    for p in probes:
        assert searchlib.FOLD_JOIN not in search_fold(p), repr(p)


def test_a_table_the_corpus_has_moved_past_is_not_read_by_the_walk(corpus, tmp_path):
    """A spelling added after the table: the walk folds live and lists the
    person at 1.0; with the stamp forced back, reading the stale folds would
    not, which is what the refusal keeps from a reader. The query is longer
    than the narrowing asks, so only the walk's read is tested."""
    q = "thomas de la more zqvar"
    assert len(search_fold(q)) > searchlib.NARROW_QUERY_LETTERS
    path = _with_folds(corpus, tmp_path)
    c = sqlite3.connect(str(path))
    pid = c.execute("SELECT id FROM persons WHERE slug = 'random-40'").fetchone()[0]
    c.execute("UPDATE persons SET surname_key = ? WHERE id = ?",
              (skeleton("zqvar"), pid))          # a candidate by its sound
    c.execute("INSERT INTO person_variants (person_id, variant_name)"
              " VALUES (?, 'Thomas de la More Zqvar')", (pid,))
    c.commit()
    c.close()
    live = _connect(path)
    try:
        assert not precompute.person_folds_usable(live)
        got = {p["id"]: p["score"]
               for p in searchlib.match_people(live, q, limit=ALL)}
    finally:
        live.close()
    assert got.get(pid) == 1.0, got
    c = sqlite3.connect(str(path))
    c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
              (precompute.PERSON_FOLDS_FOLD, precompute.fold_digest()))
    c.commit()
    c.close()
    forced = _connect(path)
    try:
        assert precompute.person_folds_usable(forced)
        stale = {p["id"]: p["score"]
                 for p in searchlib.match_people(forced, q, limit=ALL)}
    finally:
        forced.close()
    assert stale.get(pid) != 1.0, stale


def test_a_long_querys_statement_reads_the_folds_by_their_key(corpus, tmp_path):
    """Not narrowed, the candidates are the two index lookups as before, read
    by rowid in ascending id; each person's folds are joined through
    person_folds' own key, so the GROUP BY needs no sorter."""
    conn = _connect(_with_folds(corpus, tmp_path), asked=True)
    try:
        searchlib.match_people(conn, "johannes atte wode", limit=ALL)
        (sql, args), = [a for a in conn.asked if "GROUP BY p.id" in a[0]]
        plan = [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, args)]
    finally:
        conn.close()
    assert "person_folds f" in sql and "person_variants" not in sql, sql
    assert "SEARCH p USING INTEGER PRIMARY KEY (rowid=?)" in plan, plan
    assert any(p.startswith("SEARCH f USING PRIMARY KEY (person_id=?)")
               for p in plan), plan
    assert not any("GROUP BY" in p for p in plan), plan
    assert "SCAN p" not in plan, plan
    # the name half reads the index that holds the name, as before
    assert "SCAN persons USING COVERING INDEX idx_persons_attested" in plan, plan


def test_only_the_persons_listed_have_their_variants_read(corpus, tmp_path):
    conn = _connect(_with_folds(corpus, tmp_path), asked=True)
    try:
        out = searchlib.match_people(conn, "walter zqvarne", limit=6)
        reads = [a for a in conn.asked
                 if "FROM person_variants v WHERE v.person_id" in a[0]]
    finally:
        conn.close()
    assert 2 <= len(out) <= 6, out
    assert [a[1] for a in reads] == [(p["id"],) for p in out]
    shown = {p["slug"]: p["variants"] for p in out}
    # in the unique index's order, not the order they were inserted in
    assert shown["named-6"] == "Walter de Zqvarne; Walterus Zqvarn; Zqvarne Walter"
    assert shown["named-7"] == ""


def test_an_identity_with_no_folds_is_still_listed(corpus, tmp_path):
    """A person whose every spelling folds to nothing has no row in
    person_folds; an identity needs none of its spellings, so it is listed
    at 1.02 whether the walk reads the folds or folds them, and a person
    with no row who is no identity is walked over and scores nothing."""
    for path in (corpus, _with_folds(corpus, tmp_path)):
        c = _connect(path)
        try:
            got = {p["slug"]: p["score"]
                   for p in searchlib.match_people(c, "joan zqx", limit=6)}
        finally:
            c.close()
        assert got.get("named-4") == 1.02, got
        assert "named-5" not in got, got
