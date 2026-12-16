"""The person match beside a search finds its candidates in two indexes and
reads only those persons, and they come out as they did off the scan.

Measured on 2026-11-07, on the VPS with search step 3 swapped in, the person
match was 300 to 700 ms of the 2.2 to 3.0 s a warm /search still spent in
SQL (docs/review/2026-11-07-what-holds-a-search-on-the-vps.md). Its one
statement asked `surname_key IN (...) OR LOWER(canonical_name) LIKE ?`, and
an OR across two columns is `SCAN p`: all 285,423 persons read off a
23-column table, every search. Each half alone is a narrow lookup, the key
in idx_persons_surname_key and the name in idx_persons_attested, so the
candidates are now their UNION, and `p.id IN (...)` reads those persons by
rowid in ascending id. Two orders rode on the scan and nobody wrote either
down: equal entry counts came out by id, and each person's spellings were
joined in the order UNIQUE(person_id, variant_name) gives them. The first is
stated now; the second still holds because reading by rowid in id order
leaves the GROUP BY nothing to sort, which the plan test pins. The same rows
in the same order for 150 searches on the served corpus and 60 on the VPS's.
"""
from __future__ import annotations

import shutil
import sqlite3

import pytest

from etl.phonetic import skeleton
from web import searchlib

Q = "zqvarn"
KEY = skeleton(Q)

# THE STATEMENT AS IT WAS, kept as the reference the rewrite must agree
# with, the way test_query_shape keeps searchlib._JOINS.
SCANNED = (
    "SELECT p.id, p.slug, p.canonical_name, p.display_name, p.status,"
    " p.entry_count, p.forename, p.surname_key,"
    " COALESCE(GROUP_CONCAT(v.variant_name, '; '), '') AS variants"
    " FROM persons p LEFT JOIN person_variants v ON v.person_id = p.id"
    " WHERE p.surname_key IN ({marks}) OR LOWER(p.canonical_name) LIKE ?"
    " GROUP BY p.id ORDER BY p.entry_count DESC LIMIT 3000")

# (canonical_name, surname_key, entry_count), one row per way a person can
# meet, or fail to meet, the two halves of the old OR.
PEOPLE = [
    ("Adam Otherwise", KEY, 9),           # the key alone
    ("Bartholomew Zqvarnesby", "brtlm", 8),   # the name alone
    ("Cecily Zqvarn", KEY, 5),            # both
    ("David Elsewhere", "lswr", 50),      # neither
    ("Edith Zqvarn", None, 4),            # the name, and no key at all
    ("Felice Zqvarn", "", 2),             # the name, and an empty key
]
# four that tie on entries, met by the key, written in the REVERSE of their
# ids so the table's own order and theirs disagree
TIED = 4
SPELLINGS = ("Zqvarne", "Qvarn", "Cvarn")   # Cecily's, in reverse name order


class Asked(sqlite3.Connection):
    """A connection that remembers every statement and its arguments."""

    def execute(self, sql, params=()):
        self.asked.append((sql, tuple(params)))
        return super().execute(sql, params)


@pytest.fixture()
def corpus(db_path, tmp_path):
    p = tmp_path / "people.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    ids = {}
    for n, (name, key, count) in enumerate(PEOPLE, start=1):
        ids[name] = top + n
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, surname_key) VALUES (?, ?, ?, 'candidate', ?, ?)",
                  (top + n, f"zq-{n}", name, count, key))
    base = top + len(PEOPLE)
    for n in reversed(range(TIED)):
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, surname_key) VALUES (?, ?, ?, 'candidate', 7, ?)",
                  (base + 1 + n, f"zq-tie-{n}", f"Tied Person {n}", KEY))
    for s in SPELLINGS:
        c.execute("INSERT INTO person_variants (person_id, variant_name)"
                  " VALUES (?, ?)", (ids["Cecily Zqvarn"], s))
    c.commit()
    c.close()
    return p, ids, base


def _asked(path):
    """match_people's candidate statement as it ran, its arguments, its rows
    and its plan."""
    conn = sqlite3.connect(str(path), factory=Asked)
    conn.asked = []
    conn.row_factory = sqlite3.Row
    try:
        searchlib.match_people(conn, Q)
        cands = [a for a in conn.asked if "person_variants" in a[0]]
        assert len(cands) == 1, f"{len(cands)} statements read the candidates"
        sql, args = cands[0]
        rows = [tuple(r) for r in conn.execute(sql, args)]
        plan = [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, args)]
        marks = ",".join("?" * (len(args) - 1))
        scanned = [tuple(r) for r in conn.execute(
            SCANNED.format(marks=marks), args)]
    finally:
        conn.close()
    return rows, plan, scanned


def test_the_candidates_are_read_by_rowid_not_scanned(corpus):
    path, _ids, _base = corpus
    _rows, plan, _scanned = _asked(path)
    joined = " | ".join(plan)
    assert "SEARCH p USING INTEGER PRIMARY KEY (rowid=?)" in plan, joined
    assert "SCAN p" not in plan, joined
    # the name half reads the index that holds the name, not the table
    assert "SCAN persons USING COVERING INDEX idx_persons_attested" in plan, joined
    # nothing to sort before grouping, so the spellings keep the index's order
    assert "USE TEMP B-TREE FOR GROUP BY" not in plan, joined


def test_the_candidates_are_the_rows_the_or_was_true_of(corpus):
    path, ids, base = corpus
    rows, _plan, scanned = _asked(path)
    assert rows == scanned
    got = {r[0] for r in rows}
    # say how much was seen: every shape that meets either half, and the ties
    met = {ids[n] for n in ("Adam Otherwise", "Bartholomew Zqvarnesby",
                            "Cecily Zqvarn", "Edith Zqvarn", "Felice Zqvarn")}
    met |= {base + 1 + n for n in range(TIED)}
    assert got >= met, sorted(met - got)
    assert ids["David Elsewhere"] not in got


def test_equal_counts_come_out_by_id(corpus):
    path, _ids, base = corpus
    rows, _plan, _scanned = _asked(path)
    tied = [r[0] for r in rows if r[5] == 7]
    assert tied == [base + 1 + n for n in range(TIED)], tied


def test_a_persons_spellings_are_joined_in_name_order(corpus):
    path, ids, _base = corpus
    rows, _plan, scanned = _asked(path)
    cecily = [r for r in rows if r[0] == ids["Cecily Zqvarn"]]
    assert len(cecily) == 1, cecily
    assert cecily[0][-1] == "; ".join(sorted(SPELLINGS)), cecily[0][-1]
    assert cecily == [r for r in scanned if r[0] == ids["Cecily Zqvarn"]]
