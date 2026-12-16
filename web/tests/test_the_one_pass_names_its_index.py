"""The one pass reads its hits through the index built for it, where there is one.

Measured on 2026-11-07 (docs/review/2026-11-07-the-one-pass-read-cold.md):
cold, `_materialize_matched`'s statement is the search, 1.7 to 4.1 s as the
first statement on a fresh clone of the served corpus against 0.5 to 1.1 s
warm, because each hit's few columns sit on a row page of its own. An index
holding every column the pass reads, led by `id`, made the cold pass 2.6 to
4.5 times faster with the same rows in the same order, but only when the
statement named it: the planner keeps the rowid lookup with it present.

So four things have to hold:

  * with the index, the pass names it, and SQLite reads through it;
  * with the index, every number and row is the one the plain plan gave;
  * without it (a fixture, an older build), the pass names nothing, since
    INDEXED BY an index that does not exist raises "no such index";
  * the index holds every column the pass reads, and the page's length key
    is the expression the index holds, so a column added to the pass is a
    column added to the index.

The second is also proved on the served corpus: run_search's whole answer
for 18 searches, serialised, byte-identical with and without the index on a
clone (docs/review/2026-11-07-the-one-pass-index-rehearsed.md).
"""
from __future__ import annotations

import shutil
import sqlite3

import pytest
from starlette.datastructures import QueryParams

from etl import canonical, precompute
from web import searchlib
from web.db import WHOLE_CORPUS, connect
from web.tests.test_one_pass_counts_a_search import SEARCHES

INSERT = f"INSERT INTO {searchlib.MATCHED}"


def _flagged(db_path, tmp_path, name: str, index: bool):
    """A copy of the fixture with the flag written, and the index or not."""
    p = tmp_path / name
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    canonical.materialize(c)
    if index:
        assert precompute.write_one_pass_index(c) == 1
    c.commit()
    c.close()
    return p


def _answer(conn, qs: str) -> tuple[dict, list[str]]:
    WHOLE_CORPUS.clear()
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    try:
        r = searchlib.run_search(conn, searchlib.parse_params(
            QueryParams(qs), 400), 20)
    finally:
        conn.set_trace_callback(None)
    r["rows"] = [dict(row) for row in r["rows"]]
    for k in ("parsed", "explain"):
        r.pop(k)
    return r, [s for s in seen if INSERT in s]


@pytest.fixture()
def plain(db_path, tmp_path):
    return _flagged(db_path, tmp_path, "plain.db", index=False)


@pytest.fixture()
def indexed(db_path, tmp_path):
    return _flagged(db_path, tmp_path, "indexed.db", index=True)


NAMED = f" INDEXED BY {precompute.ONE_PASS_INDEX}"


def test_with_the_index_every_answer_is_the_plain_plans(plain, indexed):
    a, b = connect(plain), connect(indexed)
    named = found = 0
    unnamed: set[str] = set()
    try:
        for qs in SEARCHES + ("q=the&feast=Easter",):
            want, plain_inserts = _answer(a, qs)
            got, inserts = _answer(b, qs)
            assert got == want, f"{qs}: the index changed the answer"
            assert plain_inserts and not any("INDEXED BY" in s
                                             for s in plain_inserts), qs
            for s in inserts:
                # named exactly where the index holds all the pass reads
                holds = searchlib._index_holds_all_of(s.replace(NAMED, ""))
                assert (NAMED in s) == holds, (qs, s)
                named += holds
                if not holds:
                    unnamed.add(qs)
            found += bool(want["total"])
    finally:
        a.close()
        b.close()
    # say how much was seen, so a fixture that stops matching cannot pass
    assert found >= 8, f"only {found} searches found anything"
    assert named >= 8, f"the pass named the index in only {named} statements"
    # the whole word's text and the feast day: the two reads it lacks (the
    # feast search, finding nothing stemmed, is read twice: the fallback)
    assert unnamed == {"q=the&whole_word=1", "q=the&feast=Easter"}, unnamed


@pytest.mark.parametrize("qs", ["q=the&whole_word=1", "q=the&feast=Easter"])
def test_a_search_reading_what_the_index_lacks_does_not_name_it(indexed, qs):
    """Through the index SQLite reads every column off it and never fetches
    the row; a whole word's text or a feast day makes it fetch the row, and
    the index read is then only extra."""
    conn = connect(indexed)
    try:
        _, inserts = _answer(conn, qs)
    finally:
        conn.close()
    assert inserts and not any("INDEXED BY" in s for s in inserts), inserts


def test_what_the_index_holds_is_read_off_the_statement():
    holds = searchlib._index_holds_all_of
    assert holds("SELECT e.id, e.is_canonical, (length(e.entry_text) > 5000)"
                 " FROM hits h JOIN entries e ON e.id = h.hid"
                 " LEFT JOIN entry_text_class tc ON tc.entry_id = e.id"
                 " WHERE e.id IN (SELECT ep.entry_id FROM entry_persons ep)")
    assert not holds("SELECT e.id FROM hits h JOIN entries e ON e.id = h.hid"
                     " WHERE wb_match(e.entry_text, ?)")
    assert not holds("SELECT e.id, length(e.entry_text) FROM entries e")
    assert not holds("SELECT e.id FROM entries e WHERE e.feast_day = ?")


def test_through_the_index_sqlite_reads_it(indexed):
    conn = connect(indexed)
    try:
        _, inserts = _answer(conn, "q=the&roll=patent")
        [ins] = inserts
        # the traced text is the statement with its values bound in:
        # `WITH hits AS (...) INSERT INTO <table> SELECT ...`; plan the
        # WITH and the SELECT without the INSERT
        prefix, body = ins.split(INSERT, 1)
        plan = [r[3] for r in conn.execute("EXPLAIN QUERY PLAN "
                                           + prefix + body)]
    finally:
        conn.close()
    assert any(f"USING INDEX {precompute.ONE_PASS_INDEX} (id=?)" in step
               or f"USING COVERING INDEX {precompute.ONE_PASS_INDEX} (id=?)"
               in step for step in plan), plan


@pytest.mark.parametrize("ddl", [
    "CREATE INDEX idx_entries_one_pass ON entries(volume_id)",
    "CREATE INDEX idx_entries_one_pass ON entries(id, volume_id)"
    " WHERE year > 1300",
    "CREATE INDEX idx_entries_one_pass ON entries(id, volume_id)",
])
def test_an_index_of_its_name_defined_otherwise_is_not_named(plain, ddl):
    """Led by another column it walks the table; partial, INDEXED BY raises
    "no query solution"; an older build's lacks a column the pass reads.
    Only the definition etl.precompute writes is named."""
    c = sqlite3.connect(str(plain))
    c.execute(ddl)
    c.commit()
    c.close()
    conn = connect(plain)
    try:
        assert not searchlib._has_one_pass_index(conn)
        r, inserts = _answer(conn, "q=the&roll=patent")
    finally:
        conn.close()
    assert r["total"] and inserts
    assert not any("INDEXED BY" in s for s in inserts)


def test_a_corpus_without_the_index_names_none(db_path):
    """The fixture as built: no flag, no index, and the search still runs."""
    conn = connect(db_path)
    try:
        assert not searchlib._has_one_pass_index(conn)
        r, inserts = _answer(conn, "q=the")
    finally:
        conn.close()
    assert r["total"] and inserts
    assert not any("INDEXED BY" in s for s in inserts)


def test_the_index_holds_every_column_the_pass_reads(indexed):
    c = sqlite3.connect(str(indexed))
    try:
        cols = [r[2] for r in c.execute(
            "SELECT * FROM pragma_index_xinfo(?)",
            (precompute.ONE_PASS_INDEX,)) if r[5]]
        sql = c.execute("SELECT sql FROM sqlite_master WHERE name = ?",
                        (precompute.ONE_PASS_INDEX,)).fetchone()[0]
    finally:
        c.close()
    read = [c.split(".", 1)[1] for c in searchlib._MATCHED_COLS]
    assert cols[:len(read)] == read
    assert cols[len(read):] == [canonical.COLUMN, None]
    # the page's length key, without its alias, is the expression held
    p = searchlib.parse_params(QueryParams("q=the"), 400)
    [length] = [k for k in searchlib._rank_keys(p) if "length(" in k]
    assert sql.endswith(", " + length.replace("e.entry_text", "entry_text")
                        + ")"), (sql, length)


def test_a_precompute_run_writes_it_and_the_pass_names_it(db_path, tmp_path):
    """The build's path, not the function alone: `run` writes the flag and
    then the index in its one transaction, and `--only index` alone writes
    the index on a corpus whose flag is written."""
    p = tmp_path / "built.db"
    shutil.copy(db_path, p)
    out = precompute.run(str(p), quiet=True)
    assert out["canonical_entries"] and out["one_pass_index"] == 1
    c = sqlite3.connect(str(p))
    c.execute(f"DROP INDEX {precompute.ONE_PASS_INDEX}")
    c.execute("UPDATE meta SET value = 'then' WHERE key ="
              " 'precompute_built_at'")
    c.commit()
    c.close()
    assert precompute.run(str(p), only="index", quiet=True) == {
        "one_pass_index": 1}
    # an index is no materialized count, so the stamp of the counts stays
    c = sqlite3.connect(str(p))
    assert c.execute("SELECT value FROM meta WHERE key ="
                     " 'precompute_built_at'").fetchone() == ("then",)
    c.close()
    conn = connect(p)
    try:
        _, inserts = _answer(conn, "q=the")
    finally:
        conn.close()
    assert inserts and all(f"INDEXED BY {precompute.ONE_PASS_INDEX}" in s
                           for s in inserts)

