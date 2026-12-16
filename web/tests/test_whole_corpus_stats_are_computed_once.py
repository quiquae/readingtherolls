"""The unfiltered /viz and /topic aggregate is one answer, computed once.

run_stats issues a dozen aggregations, and with no filter each one groups
over every entry. /viz and /topic with no query are the same page for every
visitor, so paying that bill per request bought nothing: 19.2s and 17.2s
warm, measured on the served corpus.

Four things have to hold for the cache to be safe rather than merely fast:
it must not answer a filtered question with the unfiltered answer, it must
not survive a corpus swap, it must not be poisoned by a caller mutating what
it got back, and the cached answer must equal the computed one.
"""
from __future__ import annotations

import os
import sqlite3

import pytest

from web import searchlib
from web.db import WHOLE_CORPUS, WHOLE_CORPUS_AT, connect
from web.searchlib import SearchParams


@pytest.fixture()
def conn(db_path):
    WHOLE_CORPUS.clear()
    c = connect(db_path)
    yield c
    c.close()
    WHOLE_CORPUS.clear()


def _trace(conn: sqlite3.Connection) -> list[str]:
    """Every statement the connection runs from here on."""
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    return seen


def _aggregations(seen: list[str]) -> list[str]:
    """The statements that group over the corpus: the expensive ones.

    Counting ALL statements would fail on the handful of metadata lookups
    the preamble makes before the key can be built -- note_tables asks which
    tables this corpus has, plan_query asks which FTS index to use -- and
    those are the cost of keying correctly, not the cost the cache exists to
    remove.
    """
    return [s for s in seen if "GROUP BY" in s.upper()]


def test_the_unfiltered_aggregate_is_computed_once(conn):
    first = searchlib.run_stats(conn, SearchParams())
    seen = _trace(conn)
    second = searchlib.run_stats(conn, SearchParams())
    conn.set_trace_callback(None)
    assert second == first
    again = _aggregations(seen)
    assert not again, (
        f"the second unfiltered run_stats re-ran {len(again)} corpus-wide"
        f" aggregations; the first is {again[0][:90]}")


def test_a_filtered_question_is_never_answered_from_the_cache(conn):
    whole = searchlib.run_stats(conn, SearchParams())
    seen = _trace(conn)
    filtered = searchlib.run_stats(conn, SearchParams(kings=["edw1"]))
    conn.set_trace_callback(None)
    assert _aggregations(seen), \
        "a filtered query was served without touching the corpus"
    assert filtered["total"] <= whole["total"]
    # and asking for the whole corpus again still gets the whole corpus
    again = searchlib.run_stats(conn, SearchParams())
    assert again["total"] == whole["total"]


def test_a_caller_cannot_poison_the_next_reader(conn):
    first = searchlib.run_stats(conn, SearchParams())
    first["total"] = -1
    first["per_year"].append({"year": 9999, "n": 999})
    first["coverage"]["tampered"] = True
    second = searchlib.run_stats(conn, SearchParams())
    assert second["total"] != -1
    assert {"year": 9999, "n": 999} not in second["per_year"]
    assert "tampered" not in second["coverage"]


def test_replacing_the_corpus_retires_the_answer(conn, db_path):
    """Swapping the database file IS how this site deploys, so the memo is
    stamped with the file's mtime and a swap has to invalidate it by itself.

    Asserted by behaviour rather than by counting keys: what matters is that
    the aggregations run again, not how many entries the dict happens to
    hold."""
    searchlib.run_stats(conn, SearchParams())
    assert WHOLE_CORPUS, "nothing was memoised at all"
    stamp_before = WHOLE_CORPUS_AT[0]
    held_before = len(WHOLE_CORPUS)

    stamp = os.stat(db_path).st_mtime_ns
    os.utime(db_path, ns=(stamp + 10**9, stamp + 10**9))

    seen = _trace(conn)
    searchlib.run_stats(conn, SearchParams())
    conn.set_trace_callback(None)
    assert _aggregations(seen), \
        "a corpus swap was answered from the previous corpus's numbers"
    assert WHOLE_CORPUS_AT[0] != stamp_before
    assert len(WHOLE_CORPUS) <= held_before, \
        "the old corpus's entries were kept; the memo grows without bound"


def test_the_item_counts_are_memoised_too(conn):
    """The two counts behind 'N documents · M acts · K people' cost 2.7s and
    2.8s on the served corpus and are the same for every unfiltered reader."""
    searchlib.run_search(conn, SearchParams(), 20, with_facets=False)
    seen = _trace(conn)
    searchlib.run_search(conn, SearchParams(), 20, with_facets=False)
    conn.set_trace_callback(None)
    items = [s for s in seen if "entry_items" in s or "entry_persons" in s]
    assert not items, (
        f"the item analytics were recounted: {items[0][:100]}")


def test_each_granularity_is_its_own_answer(conn):
    by_year = searchlib.run_stats(conn, SearchParams(gran="year"))
    by_reign = searchlib.run_stats(conn, SearchParams(gran="reign"))
    assert by_year["gran"] == "year"
    assert by_reign["gran"] == "reign", \
        "the year answer was served for the reign question"


def test_the_cached_answer_equals_the_computed_one(conn):
    """Belt and braces: compute it with the cache disabled and compare."""
    cached = searchlib.run_stats(conn, SearchParams())
    WHOLE_CORPUS.clear()
    fresh = searchlib.run_stats(conn, SearchParams())
    assert cached == fresh


def test_the_about_page_reads_its_figures_from_the_memo(client):
    """/about quotes five corpus-wide figures, one of them a LIKE over the
    text of every entry. The page is identical for every reader, and its
    own comment says the numbers are measured so the prose cannot go out of
    date -- which the corpus-file stamp keeps just as well, without paying
    for a full-text scan per visitor.

    Proved by poisoning rather than by counting queries. A first draft
    wrapped web.db.connect to watch for the scan and passed with the memo
    taken out, because the app binds connect at import time and never saw
    the wrapper. Putting an impossible number INTO the memo and finding it
    on the page cannot pass that way: if the route recomputed, the real
    number would be there instead.
    """
    import json as _json
    WHOLE_CORPUS.clear()
    WHOLE_CORPUS_AT[0] = None

    first = client.get("/about")
    assert first.status_code == 200
    assert ("about",) in WHOLE_CORPUS, \
        "/about never put its figures in the memo; it recounts every request"

    held = _json.loads(WHOLE_CORPUS[("about",)])
    assert str(held["facts"]["people"]) in first.text or \
        f'{held["facts"]["people"]:,}' in first.text, \
        "the memo holds a people count the page does not show"

    held["facts"]["people"] = 424242
    WHOLE_CORPUS[("about",)] = _json.dumps(held)
    again = client.get("/about")
    assert "424242" in again.text or "424,242" in again.text, \
        "/about recomputed instead of reading the memo it had just filled"


def _poison(client, path, key, patch):
    """Put an impossible number in the memo and see whether the page shows
    it. If the route recomputes, the real number arrives instead, so this
    cannot pass by accident the way a query-counting test can."""
    import json as _json
    WHOLE_CORPUS.clear()
    WHOLE_CORPUS_AT[0] = None
    first = client.get(path)
    assert first.status_code == 200
    assert key in WHOLE_CORPUS, \
        f"{path} never filled the memo; it recomputes on every request"
    held = _json.loads(WHOLE_CORPUS[key])
    patch(held)
    WHOLE_CORPUS[key] = _json.dumps(held)
    again = client.get(path)
    assert again.status_code == 200
    assert "424242" in again.text or "424,242" in again.text, \
        f"{path} recomputed instead of reading the memo it had just filled"


def test_the_kings_page_reads_its_counts_from_the_memo(client):
    """Three GROUP BYs over every entry, for a page that is the same for
    every reader: 3.3s warm on the served corpus."""
    def patch(held):
        assert held["rows"], "no reigns in the memo at all"
        held["rows"][0]["n"] = 424242
    _poison(client, "/kings", ("kings",), patch)


def test_the_document_types_page_reads_its_counts_from_the_memo(client):
    """Same shape, 3.6s warm, including a GROUP BY that reads entry_text to
    pick one example per type."""
    def patch(held):
        assert held["types"], "no act types in the memo at all"
        held["types"][0]["n"] = 424242
    _poison(client, "/document-types", ("doctypes",), patch)


def test_the_unfiltered_facets_are_memoised(conn):
    """The counts beside every filter are, with no query, the whole corpus
    again: on the served corpus the confidence facet took 1.31s, the place
    facet 1.10s and the county facet 0.91s, per visit to a bare /search."""
    searchlib.run_search(conn, SearchParams(), 20, with_facets=True)
    seen = _trace(conn)
    searchlib.run_search(conn, SearchParams(), 20, with_facets=True)
    conn.set_trace_callback(None)
    again = _aggregations(seen)
    assert not again, (
        f"a bare /search re-ran {len(again)} facet aggregations; the first"
        f" is {again[0][:100]}")


def test_a_searched_query_still_counts_its_own_facets(conn):
    """The memo must never hand one reader's facet counts to a different
    search. A query carries bound parameters, so it is refused by
    construction; this states it out loud."""
    searchlib.run_search(conn, SearchParams(), 20, with_facets=True)
    seen = _trace(conn)
    searchlib.run_search(conn, SearchParams(q="westminster"), 20,
                         with_facets=True)
    conn.set_trace_callback(None)
    assert _aggregations(seen), \
        "a query was given the unfiltered facet counts"
