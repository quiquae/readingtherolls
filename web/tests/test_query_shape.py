"""The joins a statement does not name are not paid for, and dropping them
changes nothing.

`_assemble` used to bolt volumes, monarchs, roll_types and locations onto every
statement it built, including the ones that read none of them. That is what
made the unfiltered /topic take 19 seconds: SQLite cannot answer "entries per
year" from the year index while four other tables are attached, so it fetched
all 407,594 entry rows and probed four tables for columns nothing selected, and
every facet, every stats aggregate and every COUNT paid it again.

Trimming is safe by the schema rather than by luck, and these tests hold that
reasoning in place:

* volume_id, roll_type_id and monarch_id are NOT NULL REFERENCES, so each inner
  join matches exactly one row and can drop none.
* locations is a LEFT JOIN, which drops none either.

So the trimmed statement and the fully joined one must return the same rows. If
a future filter reaches a joined table by some route the alias test cannot see,
the counts move and these fail.
"""
from __future__ import annotations

import sqlite3

from web import searchlib
from web.tests.conftest import build_test_db

# Every distinct statement shape _assemble is asked for, as (select, tail).
SHAPES = [
    ("SELECT COUNT(*) AS n", ""),
    ("SELECT e.id", ""),
    ("SELECT e.year AS year, COUNT(*) AS n",
     "GROUP BY e.year HAVING e.year IS NOT NULL ORDER BY e.year"),
    ("SELECT e.month AS month, COUNT(*) AS n",
     "GROUP BY e.month HAVING e.month IS NOT NULL ORDER BY e.month"),
    ("SELECT e.date_confidence AS code, COUNT(*) AS n",
     "GROUP BY e.date_confidence ORDER BY n DESC"),
    ("SELECT e.feast_day AS feast, COUNT(*) AS n",
     "GROUP BY e.feast_day HAVING e.feast_day IS NOT NULL ORDER BY n DESC"),
    ("SELECT m.short_code AS code, m.name AS label, COUNT(*) AS n",
     "GROUP BY m.short_code, m.name ORDER BY n DESC"),
    ("SELECT rt.code AS code, rt.name AS label, COUNT(*) AS n",
     "GROUP BY rt.code, rt.name ORDER BY n DESC"),
    ("SELECT l.county AS label, COUNT(*) AS n",
     "GROUP BY l.county ORDER BY n DESC"),
    ("SELECT l.slug AS code, l.canonical_name AS label, COUNT(*) AS n",
     "GROUP BY l.slug, l.canonical_name ORDER BY n DESC"),
    ("SELECT e.year AS year, rt.code AS roll, COUNT(*) AS n",
     "GROUP BY e.year, rt.code HAVING e.year IS NOT NULL ORDER BY e.year"),
    (searchlib._SELECT_COLS,
     "ORDER BY e.entry_date IS NULL, e.entry_date, e.id"),
]

# One per filter that names a joined table, plus the unfiltered case.
FILTERS = ["", "king=edw1", "roll=patent", "county=Middlesex",
           "location=westminster", "volume=patent/edw1_vol1",
           "king=edw1&roll=patent&county=Middlesex"]


def _full(select: str, where: list[str], tail: str) -> str:
    """What _assemble used to build: always all four joins."""
    sql = select + " FROM entries e" + searchlib._JOINS
    if where:
        sql += " WHERE " + " AND ".join(where)
    return sql + " " + tail


def _params(qs: str):
    from starlette.datastructures import QueryParams
    return searchlib.parse_params(QueryParams(qs), 200)


def test_trimming_the_unnamed_joins_returns_the_same_rows(db_path):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        for qs in FILTERS:
            where, args = searchlib.build_filters(conn, _params(qs))
            for select, tail in SHAPES:
                trimmed = searchlib._assemble(select, where, tail)
                full = _full(select, where, tail)
                got = [tuple(r) for r in conn.execute(trimmed, args)]
                want = [tuple(r) for r in conn.execute(full, args)]
                assert got == want, f"{qs or '(no filter)'}: {select[:40]}"
    finally:
        conn.close()


def test_a_statement_carries_only_the_joins_it_names():
    """The point of the exercise: a year count must not drag in four tables."""
    bare = searchlib._assemble("SELECT e.year, COUNT(*)", [], "GROUP BY e.year")
    assert "JOIN" not in bare, bare
    # ... while anything that names one still gets it
    assert "JOIN monarchs" in searchlib._assemble(
        "SELECT m.name, COUNT(*)", [], "GROUP BY m.name")
    assert "JOIN roll_types" in searchlib._assemble(
        "SELECT COUNT(*)", ["rt.code = ?"], "")
    assert "LEFT JOIN locations" in searchlib._assemble(
        "SELECT COUNT(*)", [], "GROUP BY l.county")
    # the full result row reads all four, and must keep all four
    every = searchlib._assemble(searchlib._SELECT_COLS, [], "")
    for table in ("volumes", "monarchs", "roll_types", "locations"):
        assert table in every


def test_a_subquery_alias_is_not_mistaken_for_a_joined_table():
    """build_filters uses ep, l2 and pe inside subqueries. None of those is
    l, m or v, and a word boundary is what keeps them apart."""
    where, _args = searchlib.build_filters(
        sqlite3.connect(":memory:"), _params("mentions=canterbury"))
    sql = searchlib._assemble("SELECT COUNT(*)", where, "")
    assert "LEFT JOIN locations l ON" not in sql, sql
    where, _args = searchlib.build_filters(
        sqlite3.connect(":memory:"), _params("person=joan-sackville"))
    sql = searchlib._assemble("SELECT COUNT(*)", where, "")
    assert "JOIN monarchs" not in sql, sql


def test_the_whole_corpus_counts_its_acts_without_asking_a_null_question(
        tmp_path):
    """Unfiltered, "entry_id IN (every entry id)" is a tautology the foreign
    key already promises. Dropping it must not move either number."""
    db = tmp_path / "items.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        p = _params("")
        where, args = searchlib.build_filters(conn, p)
        unscoped = searchlib._item_analytics(conn, where, args, "", False, None)
        # the same question with the tautology written out in full
        ids = searchlib._assemble("SELECT e.id", where, "")
        scoped_types = conn.execute(
            f"SELECT ei.item_type AS t, COUNT(*) AS n,"
            f" COUNT(DISTINCT ei.entry_id) AS entries FROM entry_items ei"
            f" WHERE ei.entry_id IN ({ids})"
            f" GROUP BY ei.item_type ORDER BY n DESC").fetchall()
        scoped_people = conn.execute(
            f"SELECT COUNT(DISTINCT ep.person_id) AS n FROM entry_persons ep"
            f" WHERE ep.entry_id IN ({ids})").fetchone()["n"]
        assert unscoped["total_items"] == sum(r["n"] for r in scoped_types)
        assert unscoped["distinct_people"] == scoped_people
        # sorted by name: two types with the same count come back in whichever
        # order SQLite reached them, which it never promised either way and
        # which is not what this test is about
        assert sorted((r["type"], r["n"], r["entries"])
                      for r in unscoped["by_type"]) \
            == sorted((r["t"], r["n"], r["entries"]) for r in scoped_types)
    finally:
        conn.close()


def test_a_filtered_page_still_scopes_its_acts(tmp_path):
    """The tautology only holds for the whole corpus. With a filter on, the
    subquery is doing real work and must still be there."""
    db = tmp_path / "items2.db"
    build_test_db(db)
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        whole = searchlib._item_analytics(
            conn, *searchlib.build_filters(conn, _params("")), "", False, None)
        one_reign = searchlib._item_analytics(
            conn, *searchlib.build_filters(conn, _params("king=edw1")), "", False, None)
        assert one_reign["total_items"] < whole["total_items"]
    finally:
        conn.close()
