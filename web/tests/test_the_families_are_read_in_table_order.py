"""The family matches beside a search read the persons in table order, and
families of equal size come out by their key.

Measured on the served corpus on 2026-11-06: `match_families` asks every
person's surname (`LIKE '%x%'` can use no index), and given `surname_key IS
NOT NULL` the planner walked idx_persons_surname_key and fetched each of the
285,423 rows by rowid in key order, 892 to 2,571 ms a search warm. Read in
rowid order (`NOT INDEXED`) the same statement is 3.3 times faster over 39
searches. The walk handed the groups over in key order, and families with
equal entries kept it; a scan grouped by a sorter does not promise that, and
unstated, 20 of the 39 searches swapped two such families. So the order is
stated, and on the served corpus the answer is the walk's for every search
asked (docs/review/2026-11-06-the-acts-of-a-type-counted-from-the-hits.md).
"""
from __future__ import annotations

import shutil
import sqlite3

import pytest

from web import searchlib
from web.db import connect

N = 30          # families of one person each, every one matching the search


@pytest.fixture()
def corpus(db_path, tmp_path):
    """The fixture with N families that tie on entries, written in the
    REVERSE of their keys' order, so the table's order and the key's
    disagree and only a stated order can put them right."""
    p = tmp_path / "families.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    for n in range(N):
        k = N - 1 - n
        c.execute(
            "INSERT INTO persons (id, slug, canonical_name, status,"
            " entry_count, forename, surname, surname_key)"
            " VALUES (?, ?, ?, 'candidate', 1, 'John', ?, ?)",
            (top + 1 + n, f"zqfam-{k:02d}", f"John Zqfam{k:02d}",
             f"Zqfam{k:02d}", f"zqfm{k:02d}"))
    c.commit()
    c.close()
    return p


def _the_statement(conn, q: str):
    """The rows match_families's statement gives, in order, and its plan."""
    seen: list[str] = []
    rows: list[tuple] = []
    factory = conn.row_factory

    def keep(cur, row):
        rows.append(tuple(row))
        return factory(cur, row)

    conn.row_factory = keep
    conn.set_trace_callback(seen.append)
    try:
        searchlib.match_families(conn, q, 12)
    finally:
        conn.set_trace_callback(None)
        conn.row_factory = factory
    asked = [s for s in seen if "GROUP BY surname_key" in s]
    assert len(asked) == 1, f"{len(asked)} statements group the families"
    plan = [r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + asked[0])]
    return rows, plan


def test_the_persons_are_read_in_table_order_not_key_order(corpus):
    conn = connect(corpus)
    try:
        _rows, plan = _the_statement(conn, "zqfam")
    finally:
        conn.close()
    # the outer statement scans the table; the label's subquery still finds
    # one family's persons by the key, which is what that index is for
    assert "SCAN p" in plan, " | ".join(plan)
    assert not any(step.startswith(("SEARCH p USING", "SCAN p USING"))
                   for step in plan), " | ".join(plan)


def test_families_of_equal_size_come_out_by_their_key(corpus):
    conn = connect(corpus)
    try:
        rows, _plan = _the_statement(conn, "zqfam")
    finally:
        conn.close()
    keys = [r[0] for r in rows]
    # say how much was seen: twelve rows, every one a tie on entries
    assert len(rows) == 12, rows
    assert {r[3] for r in rows} == {1}, rows
    assert keys == [f"zqfm{k:02d}" for k in range(12)], keys
