"""The person match asks only for persons holding a spelling that can score.

A query whose last word is one letter holds nearly every person as a
candidate (`LOWER(canonical_name) LIKE '%a%'`), and where no six persons hold
the query whole the walk cannot stop: on 7 November `j a` read 213,746
candidates (2.0 to 2.7 s) and folded their 573,988 spellings (1.6 to 2.0 s)
on the served corpus, to list no one. Whether a spelling can reach
PERSON_MIN_SCORE is a fact of its fold alone, so etl.precompute writes every
person's folds with their lengths (person_folds), and the candidate statement
keeps only the persons the walk could list: for `j a`, 10 of 285,423.

These tests hold both halves: the narrowing changes no answer, page or whole
list, including at each edge of the walk's three comparisons and for an
identity whose spellings can pass none of them; and a table written by
another fold, or none, or one the corpus has moved past, is not read.
docs/review/2026-11-07-the-fold-at-build-time.md,
docs/review/2026-11-08-the-folds-stamp-the-corpus.md.
"""
from __future__ import annotations

import random
import re
import shutil
import sqlite3

import pytest

from etl import precompute
from etl.phonetic import skeleton
from web import searchlib

ALL = 10 ** 9

# (canonical name, forename, surname key, entry count, variants). Each of the
# first eight is listed through exactly one of the walk's ways in, which is
# what makes leaving that way out of the narrowing visible.
NAMED = [
    # the whole fold at the window's edge: 'ab c' against 'abx cy' is
    # 2*4/(4+6) = 0.8 by length and by ratio, holds no 'ab c', and its last
    # word scores 0.647
    ("Abx Cy", "", skeleton("cy"), 3, []),
    # holds `jon ab` whole and is far longer than 1.5 times it, and its last
    # word is 11 letters against 2: only `qn in nn` lists it
    ("Jon Abbot of the Westminster", "Jon", skeleton("westminster"), 2, []),
    # a last word of one letter, the whole fold 38 letters: only the last
    # word lists it for `w de a`
    ("Alice daughter of Robert le Taillour a", "Alice", skeleton("a"), 2, []),
    # the identity of `joan ab` (forename and sound), whose every spelling
    # is too long and too unlike to pass a bound, and whose name lacks `ab`:
    # a candidate by its sound alone
    ("Joan de Apethorpe of the county of Northampton widow", "Joan",
     skeleton("ab"), 1, ["Johanna relicta Andree de Abbotesbury"]),
    # a variant holding '; ', which the walk compares as two pieces
    ("Gilbert Quex", "Gilbert", skeleton("quex"), 4, ["J A; Gilbertus Quex"]),
    ("J A", "", skeleton("a"), 1, []),
    ("Ja", "", skeleton("ja"), 1, ["Jo Ab"]),
    ("Despensér", "", skeleton("despenser"), 9, ["Le Despenser"]),
]


def _random_names(rnd, n):
    syll = ["jo", "an", "wil", "li", "am", "de", "la", "po", "le", "ric",
            "hard", "mor", "ti", "mer", "a", "b", "ys", "ab", "atte", "wo"]
    out = []
    for _ in range(n):
        words = ["".join(rnd.choice(syll) for _ in range(rnd.randint(1, 3)))
                 for _ in range(rnd.randint(1, 4))]
        out.append(" ".join(w.capitalize() for w in words))
    return out


@pytest.fixture()
def people(db_path, tmp_path):
    """The test corpus with the named persons above and 600 random ones, some
    sharing sounds, some with a one- or two-letter word, all with variants."""
    p = tmp_path / "people.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    rnd = random.Random(20261107)
    rows, variants = [], []
    for i, (name, fore, key, n, vs) in enumerate(NAMED, start=1):
        rows.append((top + i, f"named-{i}", name, n, fore, key))
        variants += [(top + i, v) for v in vs]
    names = _random_names(rnd, 600)
    for j, name in enumerate(names, start=len(NAMED) + 1):
        last = name.split()[-1]
        rows.append((top + j, f"random-{j}", name, rnd.randint(0, 40),
                     name.split()[0], skeleton(last.lower())))
        for v in rnd.sample(names, rnd.randint(0, 2)):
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


def _connect(path):
    c = sqlite3.connect(str(path))
    c.row_factory = sqlite3.Row
    return c


QUERIES = ["ab c", "jon ab", "w de a", "joan ab", "j a", "ja", "abcd",
           "john atte", "joan sackville",
           "gilbert quex", "despenser", "despensér", "john a", "jo ab",
           "william de la pole", "alice of joan", "le", "a de", "atte wo",
           "richard mortimer", "ab", "zz qq", "jo an wil"]


@pytest.mark.parametrize("limit", [1, 6, ALL])
def test_the_folds_change_no_answer(people, tmp_path, limit):
    rnd = random.Random(7)
    plain = _connect(people)
    folded = _connect(_with_folds(people, tmp_path))
    try:
        assert not precompute.person_folds_usable(plain)
        assert precompute.person_folds_usable(folded)
        names = [r[0] for r in plain.execute(
            "SELECT canonical_name FROM persons")]
        qs = QUERIES + rnd.sample(names, 60) + [
            " ".join(n.split()[:2]) for n in rnd.sample(names, 40)]
        listed = 0
        for q in qs:
            want = searchlib.match_people(plain, q, limit=limit)
            assert searchlib.match_people(folded, q, limit=limit) == want, q
            listed += len(want)
    finally:
        plain.close()
        folded.close()
    assert listed > len(qs) // 2, listed      # say how much was compared


@pytest.mark.parametrize("q, slug, score", [
    ("ab c", "named-1", 0.8),                  # the whole fold, at the edge
    ("jon ab", "named-2", 1.0),                # held whole, nothing else
    ("w de a", "named-3", 0.97),               # the last word alone
    ("joan ab", "named-4", 1.02),              # the identity alone
])
def test_each_way_in_survives_the_narrowing(people, tmp_path, q, slug, score):
    qn = searchlib._search_fold(q)
    # each is a query the narrowing is asked for, or this tests nothing
    assert len(qn) <= searchlib.NARROW_QUERY_LETTERS
    assert len(qn.split()[-1]) <= searchlib.NARROW_LAST_LETTERS
    folded = _connect(_with_folds(people, tmp_path))
    try:
        got = {p["slug"]: p["score"]
               for p in searchlib.match_people(folded, q, limit=ALL)}
    finally:
        folded.close()
    assert got.get(slug) == score, got


def test_the_narrowing_reads_few_candidates(people, tmp_path):
    """`j a` walks every candidate without the table; with it, only persons
    holding a fold of 2 to 4 letters or a last word of one letter, which the
    fixture's syllables (`a`, `b`, `ab`) make commoner than the corpus does:
    10 of 285,423 persons there. Counted in the candidates the statement
    reads, not in folds: since 2026-11-08 the walk reads the folds and folds
    only the query, narrowed or not (the review of 2026-11-08)."""
    class Asked(sqlite3.Connection):
        def execute(self, sql, params=()):
            self.asked.append((sql, tuple(params)))
            return super().execute(sql, params)

    def count(path, q):
        conn = sqlite3.connect(str(path), factory=Asked)
        conn.asked = []
        conn.row_factory = sqlite3.Row
        try:
            out = searchlib.match_people(conn, q, limit=ALL)
            (sql, args), = [a for a in conn.asked if "GROUP BY p.id" in a[0]]
            n = len(conn.execute(sql, args).fetchall())
        finally:
            conn.close()
        return out, n, sql

    want, n_plain, plain_sql = count(people, "j a")
    got, n_folded, folded_sql = count(_with_folds(people, tmp_path), "j a")
    assert got == want
    assert "fold_len IN" not in plain_sql and "fold_len IN" in folded_sql
    assert n_plain > 300, n_plain             # nearly every person read
    assert 0 < n_folded < n_plain // 3, (n_folded, n_plain)


def test_a_table_another_fold_wrote_is_not_read(people, tmp_path):
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    # a table that would refuse everyone, stamped by another fold (the
    # DELETE withdraws the stamp, so it is written again, as another's)
    c.execute("DELETE FROM person_folds")
    c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
              (precompute.PERSON_FOLDS_FOLD, "another fold"))
    c.commit()
    c.close()
    plain, other = _connect(people), _connect(path)
    try:
        assert not precompute.person_folds_usable(other)
        for q in ("john atte", "w de a", "j a", "despenser"):
            assert (searchlib.match_people(other, q, limit=ALL)
                    == searchlib.match_people(plain, q, limit=ALL)), q
    finally:
        plain.close()
        other.close()


def test_a_table_with_no_stamp_is_not_read(people, tmp_path):
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    c.execute("DELETE FROM meta WHERE key = ?", (precompute.PERSON_FOLDS_FOLD,))
    c.commit()
    c.close()
    other = _connect(path)
    try:
        assert not precompute.person_folds_usable(other)
    finally:
        other.close()


def test_the_table_holds_every_spelling_as_the_walk_folds_it(people, tmp_path):
    """One row per distinct fold of the canonical name and of each piece of
    the variants, the pieces split at '; ' as the walk splits them."""
    folded = _connect(_with_folds(people, tmp_path))
    try:
        rows = {tuple(r) for r in folded.execute(
            "SELECT person_id, fold, fold_len, last_len FROM person_folds")}
        want = set()
        for pid, name, vs in folded.execute(
                "SELECT p.id, p.canonical_name,"
                " COALESCE(GROUP_CONCAT(v.variant_name, '; '), '')"
                " FROM persons p LEFT JOIN person_variants v"
                " ON v.person_id = p.id GROUP BY p.id"):
            for nm in [name] + [v for v in vs.split("; ") if v]:
                nn = searchlib._search_fold(nm)
                if nn:
                    want.add((pid, nn, len(nn), len(nn.split()[-1])))
        gilbert = {f for pid, f, *_ in rows
                   if pid == folded.execute("SELECT id FROM persons WHERE"
                                            " slug = 'named-5'").fetchone()[0]}
    finally:
        folded.close()
    assert rows == want and len(rows) > 600
    assert {"j a", "gilbertus quex", "gilbert quex"} <= gilbert, gilbert


def test_writing_again_writes_the_same_rows(people, tmp_path):
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    before = sorted(c.execute("SELECT * FROM person_folds"))
    assert precompute.write_person_folds(c) == len(before)
    after = sorted(c.execute("SELECT * FROM person_folds"))
    c.close()
    assert before == after


def test_only_folds_on_a_corpus_without_persons_says_so(tmp_path, capsys):
    p = tmp_path / "empty.db"
    sqlite3.connect(str(p)).close()
    assert precompute.main([str(p), "--only", "folds", "--quiet"]) == 1
    assert "person_folds was NOT written" in capsys.readouterr().err


def test_only_folds_writes_the_table_and_its_stamp(people, tmp_path):
    p = tmp_path / "only.db"
    shutil.copy(people, p)
    assert precompute.main([str(p), "--only", "folds", "--quiet"]) == 0
    c = sqlite3.connect(str(p))
    try:
        assert precompute.person_folds_usable(c)
        assert c.execute("SELECT COUNT(*) FROM person_folds").fetchone()[0]
    finally:
        c.close()


# ---- etl.verify asks whether the folds are still the corpus's --------------

def _gate(path):
    from etl import verify
    db = sqlite3.connect(str(path))
    try:
        ck = verify.Checks()
        verify.check_the_person_folds_are_current(db, ck)
    finally:
        db.close()
    (status, _name, detail), = ck.results
    return status, detail


def test_the_gate_passes_on_folds_just_written(people, tmp_path):
    status, detail = _gate(_with_folds(people, tmp_path))
    assert status == "PASS", detail
    assert "folds of" in detail                # says how much it saw


def test_the_gate_fails_when_a_spelling_moves_past_the_table(people, tmp_path):
    """A spelling written after the table where nothing withdrew the stamp
    (its triggers away, then put back as they were) is one the search can
    leave out: a wrong answer, so a FAIL."""
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    for name, _sql in precompute.PERSON_FOLDS_TRIGGERS:
        c.execute(f"DROP TRIGGER {name}")
    c.execute("UPDATE persons SET canonical_name = 'Ja Quex' WHERE slug ="
              " 'named-1'")
    for _name, sql in precompute.PERSON_FOLDS_TRIGGERS:
        c.execute(sql)
    c.commit()
    assert precompute.person_folds_usable(c)   # the search would read it
    c.close()
    status, detail = _gate(path)
    assert status == "FAIL" and "moved past it" in detail, detail


def test_the_gate_warns_where_a_write_withdrew_the_stamp(people, tmp_path):
    """The same write made as any pass makes it withdraws the stamp, so the
    search folds every candidate itself: slow and right, a WARN that names
    the withdrawal."""
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    c.execute("UPDATE persons SET canonical_name = 'Ja Quex' WHERE slug ="
              " 'named-1'")
    c.commit()
    c.close()
    status, detail = _gate(path)
    assert status == "WARN" and "withdrawn" in detail, detail


@pytest.mark.parametrize("how", ["absent", "another fold"])
def test_the_gate_warns_where_the_search_does_not_read_the_table(
        people, tmp_path, how):
    path = people if how == "absent" else _with_folds(people, tmp_path)
    if how == "another fold":
        c = sqlite3.connect(str(path))
        c.execute("UPDATE meta SET value = 'x' WHERE key = ?",
                  (precompute.PERSON_FOLDS_FOLD,))
        c.commit()
        c.close()
    status, detail = _gate(path)
    assert status == "WARN", detail


def test_the_narrowed_set_drives_and_keeps_the_spellings_order(people, tmp_path):
    """Read by rowid in ascending id from the narrowed set, the GROUP BY
    needs no sorter, and the candidate tests are asked of each row: no scan
    of persons, no set of every candidate built. Since 2026-11-08 the walk
    reads each person's folds (test_the_walk_reads_the_folds.py), joined
    through person_folds' own key, and the variants a listed person shows
    are read after it in the unique index's order, as they always were."""
    class Asked(sqlite3.Connection):
        def execute(self, sql, params=()):
            self.asked.append((sql, tuple(params)))
            return super().execute(sql, params)

    path = _with_folds(people, tmp_path)
    conn = sqlite3.connect(str(path), factory=Asked)
    conn.asked = []
    conn.row_factory = sqlite3.Row
    try:
        searchlib.match_people(conn, "j a", limit=ALL)
        (sql, args), = [a for a in conn.asked if "GROUP BY p.id" in a[0]]
        plan = [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, args)]
    finally:
        conn.close()
    # the narrowing itself, and not only the folds every statement joins now
    assert "fold_len IN" in sql and "INTERSECT" not in sql, sql
    assert "person_variants" not in sql, sql
    assert any(p.startswith("SEARCH p USING INTEGER PRIMARY KEY") for p in plan), plan
    # this SQLite says "... LEFT-JOIN" after it, an older one nothing
    assert any(p.startswith("SEARCH f USING PRIMARY KEY (person_id=?)")
               for p in plan), plan
    assert not any("GROUP BY" in p for p in plan), plan
    # nothing scanned at all: no person, and no index of every name, read
    assert not any(p.startswith("SCAN") for p in plan), plan


# ---- a table the corpus has moved past is not read (2026-11-08) ------------
#
# The review the tenth pass never read: on four corpora changed after the
# write, the stamp (the fold's alone) still said the table was the corpus's,
# and the narrowed match listed no one where the plain one listed the
# person. Each case below is that change made as a pass would make it, then
# the stamp forced back to show the table really is stale there (so the
# test is about a table that would give a wrong answer, not one that
# happens to agree).

def _add_person(c, slug, name, fore, key, n=3):
    top = c.execute("SELECT MAX(id) FROM persons").fetchone()[0]
    c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
              " entry_count, forename, surname_key) VALUES"
              " (?, ?, ?, 'candidate', ?, ?, ?)",
              (top + 1, slug, name, n, fore, key))
    return top + 1


def _person_added(c):
    _add_person(c, "mab-a", "Mab A", "Mab", skeleton("mab"))   # the review's
    return "j a"


def _variant_added(c):
    pid = c.execute("SELECT id FROM persons WHERE slug = 'hugh-bohun'"
                    ).fetchone()[0]
    c.execute("INSERT INTO person_variants (person_id, variant_name)"
              " VALUES (?, 'Hugh Bo')", (pid,))
    return "hugh bo"


def _ids_reassigned(c):
    """Every person written again with the same names and other ids, as a
    rebuild that numbers them afresh would; the variants keep their ids."""
    cols = "id, slug, canonical_name, status, entry_count, forename, surname_key"
    rows = c.execute(f"SELECT {cols} FROM persons ORDER BY id").fetchall()
    ids = [r[0] for r in rows]
    c.execute("DELETE FROM persons")
    c.executemany(f"INSERT INTO persons ({cols}) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  [(new, *r[1:]) for new, r in zip(reversed(ids), rows)])
    return "j a"


def _ids_moved(c):
    """The same, as an UPDATE of the ids in place."""
    top = c.execute("SELECT MAX(id) FROM persons").fetchone()[0]
    c.execute("UPDATE persons SET id = ? - id", (2 * top + 1,))
    return "j a"


def _rowid_moved(column):
    """The ids moved by the rowid's other names, which UPDATE OF id does not
    see: `persons.id` is the rowid."""
    def change(c):
        top = c.execute("SELECT MAX(id) FROM persons").fetchone()[0]
        c.execute(f"UPDATE persons SET {column} = ? - {column}", (2 * top + 1,))
        return "j a"
    change.__name__ = f"_moved_by_{column}"
    return change


def _hugh(c):
    return c.execute("SELECT id FROM persons WHERE slug = 'hugh-bohun'"
                     ).fetchone()[0]


def _variant_renamed(c):
    c.execute("UPDATE person_variants SET variant_name = 'Hugh Bo' WHERE"
              " person_id = ? AND variant_name = 'Hugh de Boun'", (_hugh(c),))
    return "hugh bo"


def _variant_moved(c):
    """From a person no search for it can list to one it lists at 1.0."""
    c.execute("UPDATE person_variants SET person_id = ? WHERE variant_name ="
              " 'Hugh Bo'", (_hugh(c),))
    return "hugh bo"


def _folds_emptied(c):
    c.execute("DELETE FROM person_folds")
    return "j a"


def _folds_updated(c):
    c.execute("UPDATE person_folds SET fold_len = 99, last_len = 99")
    return "j a"


def _folds_replaced(c):
    c.execute("INSERT OR REPLACE INTO person_folds (person_id, fold, fold_len,"
              " last_len) SELECT person_id, fold, 99, 99 FROM person_folds")
    return "j a"


@pytest.mark.parametrize("change", [
    _person_added, _variant_added, _ids_reassigned, _ids_moved,
    _rowid_moved("rowid"), _rowid_moved("oid"), _rowid_moved("_rowid_"),
    _variant_renamed, _variant_moved,
    _folds_emptied, _folds_updated, _folds_replaced],
    ids=lambda f: f.__name__.strip("_"))
def test_a_corpus_changed_after_the_table_is_not_read(people, tmp_path, change):
    c = sqlite3.connect(str(people))
    hugh = _add_person(c, "hugh-bohun", "Hugh de Bohun", "Hugh",
                       skeleton("bohun"))
    walter = _add_person(c, "walter-langton", "Walter Langton", "Walter",
                         skeleton("langton"))
    # a variant no bound lets `hugh bo` reach, and `Hugh Bo` on a person
    # who is no candidate for it (neither its sound nor `bo` in its name)
    c.executemany("INSERT INTO person_variants (person_id, variant_name)"
                  " VALUES (?, ?)", [(hugh, "Hugh de Boun"),
                                     (walter, "Hugh Bo")])
    c.commit()
    c.close()
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    q = change(c)
    c.commit()
    c.close()
    plain = tmp_path / "plain.db"
    shutil.copy(path, plain)
    p = sqlite3.connect(str(plain))
    p.execute(f"DROP TABLE {precompute.PERSON_FOLDS}")
    p.commit()
    p.close()
    changed, plain = _connect(path), _connect(plain)
    try:
        assert "withdrawn" in precompute.person_folds_refusal(changed)
        want = searchlib.match_people(plain, q, limit=ALL)
        assert want                               # say what is compared
        assert searchlib.match_people(changed, q, limit=ALL) == want
        # the control: the stamp put back, the stale table gives another list
        changed.execute("INSERT INTO meta (key, value) VALUES (?, ?)",
                        (precompute.PERSON_FOLDS_FOLD,
                         precompute.fold_digest()))
        assert precompute.person_folds_usable(changed)
        assert searchlib.match_people(changed, q, limit=ALL) != want
    finally:
        changed.close()
        plain.close()


@pytest.mark.parametrize("write", [
    "UPDATE persons SET entry_count = entry_count + 1",
    "UPDATE persons SET display_name = 'Someone Else'",
    "UPDATE persons SET surname_key = surname_key || ''",
    "UPDATE persons SET status = 'candidate', forename = forename",
    "UPDATE persons SET canonical_name = canonical_name",
    "UPDATE person_variants SET variant_name = variant_name",
])
def test_a_write_that_cannot_change_a_fold_keeps_the_stamp(people, tmp_path,
                                                           write):
    """A recount, a shown name, the sound the identity half reads live: none
    is a spelling, so none refuses the table."""
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    c.execute(write)
    c.commit()
    try:
        assert precompute.person_folds_refusal(c) is None
    finally:
        c.close()


@pytest.mark.parametrize("how", ["one trigger dropped", "persons renamed",
                                 "persons dropped and made again"])
def test_a_table_whose_triggers_are_gone_is_not_read(people, tmp_path, how):
    """A trigger goes with its table, so a `persons` dropped and created
    again, or renamed away, leaves a stamp nothing will withdraw: the search
    asks for every trigger as written."""
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    if how == "one trigger dropped":
        c.execute(f"DROP TRIGGER {precompute.PERSON_FOLDS_TRIGGERS[1][0]}")
    elif how == "persons renamed":
        c.execute("ALTER TABLE persons RENAME TO persons_old")
        c.execute("CREATE TABLE persons AS SELECT * FROM persons_old")
    else:
        c.execute("CREATE TABLE persons_copy AS SELECT * FROM persons")
        c.execute("DROP TABLE persons")
        c.execute("ALTER TABLE persons_copy RENAME TO persons")
    c.commit()
    try:
        assert c.execute("SELECT 1 FROM meta WHERE key = ?",
                         (precompute.PERSON_FOLDS_FOLD,)).fetchone()
        why = precompute.person_folds_refusal(c)
    finally:
        c.close()
    assert why and "triggers" in why, why


def test_a_stamp_left_without_its_table_is_not_read(people, tmp_path):
    """DROP TABLE fires no delete trigger, so the stamp outlives the table;
    the search must take that for no table, not raise."""
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    c.execute(f"DROP TABLE {precompute.PERSON_FOLDS}")
    c.commit()
    c.close()
    gone, plain = _connect(path), _connect(people)
    try:
        assert gone.execute("SELECT 1 FROM meta WHERE key = ?",
                            (precompute.PERSON_FOLDS_FOLD,)).fetchone()
        assert not precompute.person_folds_usable(gone)
        for q in ("j a", "w de a"):
            assert (searchlib.match_people(gone, q, limit=ALL)
                    == searchlib.match_people(plain, q, limit=ALL)), q
    finally:
        gone.close()
        plain.close()


def test_writing_again_puts_the_triggers_and_the_stamp_back(people, tmp_path):
    path = _with_folds(people, tmp_path)
    c = sqlite3.connect(str(path))
    c.execute("UPDATE persons SET canonical_name = 'Ja Quex' WHERE slug ="
              " 'named-1'")
    assert precompute.person_folds_refusal(c)
    precompute.write_person_folds(c)
    c.commit()
    try:
        assert precompute.person_folds_refusal(c) is None
        assert ("ja quex",) in c.execute("SELECT fold FROM person_folds")
    finally:
        c.close()


def test_a_fold_that_reads_a_hyphen_as_a_space_is_another_fold(people, tmp_path,
                                                               monkeypatch):
    """The 15 strings the stamp was made of held no hyphen, so a fold patched
    to read one as a space kept the digest, and `j a` listed no one where
    the plain match listed Johnathan-A. The probes hold every ASCII
    character."""
    from etl import textnorm
    path = _with_folds(people, tmp_path)
    real = textnorm.search_fold
    before = precompute.fold_digest()
    monkeypatch.setattr(textnorm, "search_fold",
                        lambda s: real(s.replace("-", " ")
                                       if isinstance(s, str) else s))
    assert precompute.fold_digest() != before
    c = sqlite3.connect(str(path))
    try:
        assert "another fold" in precompute.person_folds_refusal(c)
    finally:
        c.close()


def test_every_letter_the_fold_transliterates_is_in_the_digest(monkeypatch):
    """The 15 strings held 4 of _TRANSLIT's 10 letters: a change to any of
    the other 6 kept the digest."""
    from etl import textnorm
    real, before = textnorm.search_fold, precompute.fold_digest()
    letters = [chr(c) for c in textnorm._TRANSLIT]
    assert len(letters) == 10
    for ch in letters:
        monkeypatch.setattr(textnorm, "search_fold",
                            lambda s, ch=ch: real(s.replace(ch, "q")
                                                  if isinstance(s, str) else s))
        assert precompute.fold_digest() != before, ch


def test_the_identity_is_asked_by_its_sound_not_its_spelling(people, tmp_path):
    """`ys` sounds `is`: a person found only as the identity of `joan ys`
    (forename and sound; every spelling too long and too unlike to pass a
    bound, and none holding `ys`) must be in the narrowed set, which asks
    the sound, not the last word as typed."""
    assert skeleton("ys") != "ys"
    c = sqlite3.connect(str(people))
    _add_person(c, "joan-islip", "Joan de Islip of the county of Oxford widow",
                "Joan", skeleton("ys"))
    c.commit()
    c.close()
    folded = _connect(_with_folds(people, tmp_path))
    try:
        got = {p["slug"]: p["score"]
               for p in searchlib.match_people(folded, "joan ys", limit=ALL)}
    finally:
        folded.close()
    assert got.get("joan-islip") == 1.02, got


def test_a_connection_that_shadows_the_persons_is_refused(people, tmp_path):
    """A TEMP table of the same name (this project's way of rehearsing a pass
    read-only) is another corpus, and its writes fire none of the file's
    triggers."""
    c = sqlite3.connect(str(_with_folds(people, tmp_path)))
    try:
        assert precompute.person_folds_refusal(c) is None
        c.execute("CREATE TEMP TABLE persons AS SELECT * FROM main.persons")
        c.execute("INSERT INTO temp.persons (id, slug, canonical_name, status,"
                  " entry_count) VALUES (-1, 'mab-a', 'Mab A', 'candidate', 3)")
        why = precompute.person_folds_refusal(c)
    finally:
        c.close()
    assert why and "TEMP" in why, why


def test_the_public_build_keeps_the_folds(people, tmp_path):
    """REBUILD_ORDER runs etl.precompute, then `etl.slim_db --strip-source`,
    which deletes the persons the strip leaves with no entries, and each
    delete withdraws the stamp: so the strip writes the folds again."""
    from etl import slim_db
    from etl.db import connect
    path = _with_folds(people, tmp_path)
    c = connect(str(path))                 # the connection the passes use
    try:
        before = c.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
        stats = slim_db.strip_source(c, "ref", quiet=True)
        after = c.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
        assert stats["persons_removed"] == before - after > 0, stats
        assert precompute.person_folds_refusal(c) is None
        rows = {tuple(r) for r in c.execute(
            "SELECT person_id, fold, fold_len, last_len FROM person_folds")}
        assert rows == precompute.person_fold_rows(c)
    finally:
        c.close()


@pytest.mark.parametrize("edit", [
    lambda s: s.replace(" the ", " "),                  # a word dropped
    lambda s: re.sub(r"(?i)(?<!\S)(?:ii|iii|iv)(?!\S)", "", s),
    lambda s: s.replace("'s ", " "),                    # a possessive
], ids=["the", "regnal numerals", "possessive"])
def test_a_fold_that_changes_words_is_another_fold(monkeypatch, edit):
    """Each keeps every probe's answer (the review of 2026-11-08 found 40,
    38 and 484 served spellings folded otherwise), so the digest asks the
    fold's source too."""
    from etl import textnorm
    real, before = textnorm.search_fold, precompute.fold_digest()
    patched = lambda s: real(edit(s) if isinstance(s, str) else s)  # noqa: E731
    assert all(real(p) == patched(p) for p in precompute.fold_probes())
    monkeypatch.setattr(textnorm, "search_fold", patched)
    assert precompute.fold_digest() != before


@pytest.mark.parametrize("change, pins", [
    (lambda real: lambda f, s: real(f, s).replace("\u2013", " "),
     "a character inside a word, and General Punctuation"),
    (lambda real: lambda f, s: real(f, s).replace(" \u2013 ", " and "),
     "a character between two words"),
    (lambda real: lambda f, s: "q" if s == "\u2013" else real(f, s),
     "a character alone"),
    (lambda real: lambda f, s: real(f, s.replace("\u0323", "x")),
     "the combining marks"),            # as typed, not as a letter's part
    (lambda real: lambda f, s: real(f, s).replace("\u014b", "ng"),
     "Latin Extended-A"),
    (lambda real: lambda f, s: real(f, s.replace("\u1ef3", "q")),
     "Latin Extended Additional"),
], ids=["in a word", "between words", "alone", "combining", "extended-a",
        "extended additional"])
def test_each_probe_sees_a_change_the_source_cannot(monkeypatch, change, pins):
    """The source is the same, and what the fold calls answers otherwise (a
    Python with other Unicode tables): only the probes can see it, each
    probe class pinned by one change no other class sees."""
    import unicodedata
    before = precompute.fold_digest()
    try:
        monkeypatch.setattr(unicodedata, "normalize",
                            change(unicodedata.normalize))
        precompute._digest_of.cache_clear()
        assert precompute.fold_digest() != before, pins
    finally:
        monkeypatch.undo()
        precompute._digest_of.cache_clear()
    assert precompute.fold_digest() == before
