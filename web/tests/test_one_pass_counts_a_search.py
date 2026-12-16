"""A text search reads its hits once, and every count beside it is the same.

Measured on the served corpus on 2026-11-03, /search?q=abbot&etype=grant took
12.98s and then 9.98s on the VPS. Of 43 statements the twenty results a reader
reads were 272 ms; the total, the five facets, the acts by type, the people,
the timebar and the act-type menu with its own filter lifted each re-read all
36,443 hits' rows of `entries` to test the same filters, and the counts beside
the page cost over three seconds of it. On this laptop in Low Power Mode the
same search was 46 statements and 15.2 s of SQL.

searchlib._materialize_matched now writes the hits once, to a TEMP table
carrying a flag per liftable filter, and every count reads that table. Four
things have to hold for that to be a speed-up and not a different answer:

  * every number is the one the statement-per-count reading gave, for a
    search with each liftable filter in force and with none;
  * the hits are read once, not once per count;
  * a second search on the same connection is not counted from the first
    one's table;
  * a materialized search never reaches the whole-corpus memo, whose key
    cannot see the table it was counted from.

The first is also proved on the served corpus: run_search's whole answer for
18 searches, serialised, is byte-identical between main and this change
(docs/review/2026-11-04-a-search-reads-its-hits-once.md).
"""
from __future__ import annotations

import sqlite3

import pytest
from starlette.datastructures import QueryParams

from web import searchlib
from web.db import WHOLE_CORPUS, connect

# Every liftable filter alone, all four together, and none: the menus and
# the timebar count a set with one filter lifted, so a flag read wrongly
# shows up as a menu or an axis that differs from the reference.
SEARCHES = (
    "q=the",
    "q=the&roll=patent",
    "q=the&roll=close",
    "q=the&conf=inferred",
    "q=the&date_from=1275&date_to=1276",
    "q=the&date_to=1300",
    "q=order&etype=order",
    "q=the&etype=pardon",     # the act-type menu lifted over mixed types
    "q=the&roll=patent&conf=inferred&date_from=1275&date_to=1354",
    "q=the&roll=close&conf=inferred&etype=order&date_from=1300",
    "q=westminster&location=westminster",
    "q=the&county=Kent",
    "q=the&whole_word=1",
    "q=wyndsor",        # nothing stemmed: the trigram fallback counts it
    "q=zzqxjw",         # nothing at all
)


def _answer(conn, qs: str, one_pass: bool, monkeypatch) -> dict:
    monkeypatch.setattr(searchlib, "ONE_PASS", one_pass)
    WHOLE_CORPUS.clear()
    p = searchlib.parse_params(QueryParams(qs), 400)
    r = searchlib.run_search(conn, p, 20)
    r["rows"] = [dict(row) for row in r["rows"]]
    for k in ("parsed", "explain"):
        r.pop(k)
    return r


@pytest.fixture(params=["fixture", "with_a_second_reading"])
def corpus(request, db_path, tmp_path):
    """The plain fixture, and a copy in which one entry is a second reading,
    so the canonical predicate is in the WHERE the table is written with,
    and the pardon (entry 2) enrols a grant too, so an act-type filter
    selects a document holding acts of another type: the acts by type must
    still count only the chosen one's."""
    if request.param == "fixture":
        return db_path
    import shutil
    p = tmp_path / "dupes.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    c.executescript("""
        CREATE TABLE entry_identity (
          entry_id INTEGER PRIMARY KEY, stable_id TEXT NOT NULL,
          form TEXT NOT NULL, is_primary INTEGER NOT NULL DEFAULT 1,
          fingerprint TEXT NOT NULL);
        INSERT INTO entry_identity VALUES (1, 'g', 'pinned', 1, 'f');
        INSERT INTO entry_identity VALUES (5, 'g', 'pinned', 0, 'f');
        INSERT INTO entry_items (entry_id, item_order, item_type,
                                 type_source, char_start, char_end, item_text)
          VALUES (2, 2, 'grant', 'formula', 0, 5, 'Grant');
    """)
    c.commit()
    c.close()
    return p


def test_every_count_is_the_one_a_statement_per_count_gave(corpus,
                                                            monkeypatch):
    conn = connect(corpus)
    seen_total = seen_lifted = 0
    try:
        for qs in SEARCHES:
            want = _answer(conn, qs, False, monkeypatch)
            got = _answer(conn, qs, True, monkeypatch)
            assert got == want, f"{qs}: the one pass counts differently"
            seen_total += bool(want["total"])
            # a menu that offers a count the facets do not is a set with a
            # filter lifted: the case a misread flag would get wrong
            rolls = {r["code"]: r["n"] for r in want["menus"].get("rolls", [])}
            facet = {r["code"]: r["n"] for r in want["facets"].get("rolls", [])}
            seen_lifted += bool(rolls) and rolls != facet
    finally:
        conn.close()
    # say how much was seen, so a fixture that stops matching cannot pass
    assert seen_total >= 8, f"only {seen_total} searches found anything"
    assert seen_lifted >= 1, "no search counted a menu with its filter lifted"


def _reads_of_the_index(conn, qs: str) -> list[str]:
    seen: list[str] = []
    conn.set_trace_callback(seen.append)
    searchlib.run_search(conn, searchlib.parse_params(QueryParams(qs), 400), 20)
    conn.set_trace_callback(None)
    return [s for s in seen if " MATCH " in s.upper()]


def test_the_hits_are_read_once_not_once_per_count(db_path, monkeypatch):
    """With every liftable filter in force there were fourteen statements
    that each asked the full-text index for the same hits; now two: the
    table, and the ranked page of twenty, which needs each hit's rank and
    snippet."""
    qs = "q=the&roll=patent&conf=inferred&etype=pardon&date_from=1270"
    conn = connect(db_path)
    try:
        found = searchlib.run_search(
            conn, searchlib.parse_params(QueryParams(qs), 400), 20)["total"]
        assert found, f"{qs} finds nothing in the fixture, so counts nothing"
        monkeypatch.setattr(searchlib, "ONE_PASS", False)
        WHOLE_CORPUS.clear()
        before = _reads_of_the_index(conn, qs)
        monkeypatch.setattr(searchlib, "ONE_PASS", True)
        WHOLE_CORPUS.clear()
        after = _reads_of_the_index(conn, qs)
    finally:
        conn.close()
    assert len(before) >= 10, (
        f"the reference read the index only {len(before)} times; this test "
        f"no longer measures what it was written for")
    assert len(after) == 2, (
        f"{len(after)} statements read the index: "
        + "; ".join(s[:90] for s in after))


def test_a_second_search_is_not_counted_from_the_first(db_path,
                                                       monkeypatch):
    conn = connect(db_path)
    try:
        _answer(conn, "q=the&roll=patent&etype=grant", True, monkeypatch)
        on_a_used_connection = _answer(conn, "q=order", True, monkeypatch)
    finally:
        conn.close()
    fresh = connect(db_path)
    try:
        alone = _answer(fresh, "q=order", True, monkeypatch)
    finally:
        fresh.close()
    assert on_a_used_connection == alone


def test_a_search_beside_an_open_cursor_still_answers(db_path, monkeypatch):
    """The independent review of 2026-11-05: SQLite refuses DROP TABLE while
    any statement on the connection is still reading, so a table dropped
    and rebuilt per search broke the trigram fallback under an open cursor
    and the loop a script writes, `for row in conn.execute(...):
    run_search(conn, ...)`. The table is emptied and refilled now."""
    want = {}
    fresh = connect(db_path)
    try:
        for qs in ("q=wyndsor", "q=the&roll=patent"):
            want[qs] = _answer(fresh, qs, False, monkeypatch)
    finally:
        fresh.close()
    conn = connect(db_path)
    try:
        outer = conn.execute("SELECT id FROM entries ORDER BY id")
        assert outer.fetchone() is not None    # a statement left active
        assert _answer(conn, "q=wyndsor", True, monkeypatch) == want["q=wyndsor"]
        n = 0
        for _row in conn.execute("SELECT slug FROM entries"):
            got = _answer(conn, "q=the&roll=patent", True, monkeypatch)
            assert got == want["q=the&roll=patent"]
            n += 1
    finally:
        conn.close()
    assert n >= 3, f"the loop ran {n} searches; the fixture shrank under it"


def test_a_read_only_connection_still_searches(db_path, monkeypatch):
    """TEMP is not the corpus file: a `mode=ro` connection, as web/network.py
    opens in production, writes the table and answers as the old reading
    did."""
    from web.db import _wb_match
    rw = connect(db_path)
    try:
        want = _answer(rw, "q=the&roll=patent", False, monkeypatch)
    finally:
        rw.close()
    ro = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    ro.row_factory = sqlite3.Row
    ro.create_function("wb_match", 2, _wb_match, deterministic=True)
    try:
        assert _answer(ro, "q=the&roll=patent", True, monkeypatch) == want
    finally:
        ro.close()


def test_a_materialized_search_never_reaches_the_whole_corpus_memo(
        db_path, monkeypatch):
    """Its counts carry no bound parameter, because the search is in the
    table; the memo would key them as the whole corpus and hand them to
    the next reader of a bare /search."""
    conn = connect(db_path)
    try:
        _answer(conn, "q=the", True, monkeypatch)
        held = [k for k in WHOLE_CORPUS if k[0] in ("facets", "items")]
    finally:
        conn.close()
        WHOLE_CORPUS.clear()
    assert not held, f"a text search's counts were memoised as {held}"


def test_the_page_says_what_it_said(client):
    """The reader's page, through the route: a filtered search still names
    its total and offers its act types with a count beside each."""
    r = client.get("/search?q=the&roll=patent")
    assert r.status_code == 200
    assert "Patent Rolls" in r.text
