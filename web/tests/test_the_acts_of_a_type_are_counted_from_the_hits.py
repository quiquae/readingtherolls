"""A search with an act type chosen counts that type's acts from its own hits.

Measured on the served corpus on 2026-11-04: with `etype=grant`, the count of
acts by type beside `/search?q=abbot` walked every grant act in the corpus by
`idx_items_type`, 40,792 of them, and tested each against the one pass's
table, to count the 1,935 the search holds: 838 ms cold, 129 to 164 ms warm.
Written `+ei.item_type = ?`, the planner probes `idx_items_entry` for the
table's 1,771 ids instead, the same answer in 52 ms cold and 15 to 27 ms warm.
Asked again on 2026-11-06 of searches where the type is most of the hits
(`pardon` 79%, `order` 78%), the two readings take the same time, so the
table's ids are the way in for every search
(docs/review/2026-11-06-the-acts-of-a-type-counted-from-the-hits.md).

The answer itself is guarded elsewhere: test_one_pass_counts_a_search.py
compares every count, the acts by type among them, with the statement per
count it replaced, on searches with an act type chosen.
"""
from __future__ import annotations

from starlette.datastructures import QueryParams

from web import searchlib
from web.db import WHOLE_CORPUS, connect


def _the_type_count(conn, qs: str) -> tuple[str, list[str], dict]:
    """The statement that counts the acts by type for one search, its plan,
    and the search's answer."""
    WHOLE_CORPUS.clear()
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    try:
        r = searchlib.run_search(
            conn, searchlib.parse_params(QueryParams(qs), 400), 20)
    finally:
        conn.set_trace_callback(None)
    counts = [s for s in seen
              if "FROM entry_items ei" in s and "item_type = '" in s]
    assert len(counts) == 1, (
        f"{qs}: {len(counts)} statements count the acts of a type; this test "
        f"was written for one")
    # the trace writes the values in, and the one pass's table is still on
    # the connection, so the statement can be asked for its plan as it ran
    plan = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + counts[0])]
    return counts[0], plan, r


def test_the_acts_of_a_type_are_read_from_the_hits_not_the_corpus(db_path):
    conn = connect(db_path)
    seen = 0
    try:
        for qs in ("q=the&etype=pardon", "q=the&etype=grant",
                   "q=the&roll=close&conf=inferred&etype=order"
                   "&date_from=1300"):
            sql, plan, r = _the_type_count(conn, qs)
            assert "search_matched" in sql, (
                f"{qs}: the count is not read from the one pass's table")
            assert not any("idx_items_type" in step for step in plan), (
                f"{qs}: the count walks every act of the type in the corpus: "
                + " | ".join(plan))
            assert any("idx_items_entry" in step for step in plan), (
                f"{qs}: the count does not probe the hits' own acts: "
                + " | ".join(plan))
            by_type = r["items"]["by_type"]
            seen += bool(by_type and by_type[0]["n"])
    finally:
        conn.close()
    # say how much was seen, so a fixture whose searches stop finding an act
    # of the type cannot pass on counts of nothing
    assert seen >= 2, f"only {seen} searches counted an act of their type"
