"""The three numbers above a result list must describe the SAME entries.

"221 documents, 0 discrete acts, 0 people named" is the shape of a summary
computed over one query and printed over the rows of another. It happened for
real: once the paratext exclusion took the publisher's advertisements out of a
search for "Sackville", the text search matched nothing, the person fallback
answered with 221 entries, and the counts beside them still belonged to the
search that had found none.
"""
import re

from web import searchlib
from web.db import connect

COUNT_CELL = re.compile(
    r'<span class="count-num">([\d,]+)</span>'
    r'<span class="count-label">([^<]*)</span>')


def _counts(body: str) -> dict[str, int]:
    return {label: int(n.replace(",", ""))
            for n, label in COUNT_CELL.findall(body)}


def test_a_search_that_finds_entries_also_counts_acts_and_people(client):
    """Documents, acts and people are all counted, or none of them is."""
    counts = _counts(client.get("/search?q=the").text)
    # each label agrees with its number: "1 Entry", "2 Entries"
    one = lambda a, b: counts.get(a) or counts.get(b) or 0
    assert one("Entries", "Entry"), "no entries matched at all"
    # entry_items and entry_persons both carry rows for this corpus, so a
    # search wide enough to match every entry cannot honestly report zero.
    assert one("Acts", "Act") > 0, counts
    assert one("People named", "Person named") > 0, counts


def test_the_person_fallback_counts_its_own_entries(db_path):
    """The fallback's rows and the fallback's counts come from one query."""
    conn = connect(db_path)
    try:
        pid = conn.execute("SELECT person_id FROM entry_persons LIMIT 1")
        row = pid.fetchone()
        if row is None:
            return                      # a corpus naming nobody proves nothing
        p = searchlib.SearchParams()
        rows, total = searchlib.search_by_people(conn, p, [row["person_id"]], 20)
        items = searchlib.people_item_analytics(conn, p, [row["person_id"]])
        assert total > 0
        # the person is named in those entries, so the people count cannot be 0
        assert items["distinct_people"] > 0, items
    finally:
        conn.close()


def test_no_people_is_not_a_crash(db_path):
    """An empty id list asks nothing and answers zero, rather than raising."""
    conn = connect(db_path)
    try:
        got = searchlib.people_item_analytics(conn, searchlib.SearchParams(), [])
        assert got == {"total_items": 0, "distinct_people": 0, "by_type": []}
    finally:
        conn.close()
