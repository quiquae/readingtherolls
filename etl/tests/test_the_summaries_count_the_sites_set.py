"""The summaries count the entries the site counts.

Found 2026-12-15: `etl.precompute.canonical_entries` read out second
readings (`entry_identity`, `entry_rereadings`) but not the text classes
`etl.canonical` also excludes, so the stored summaries counted 2,353 entries
the site does not (2,129 `damaged`, 224 `paratext`: 503,227 against
500,874 on the served corpus, 0 the other way). A place page prints
`place_summary`'s span and `n_people` beside its own live count: Clarendon's
summary said 2,449 entries where its page counted 2,443. Over the site's
set 158 of 2,904 places and 3,476 of 293,741 persons read otherwise.

So the set is asked of the one home, `etl.canonical.canonical_sql` (the
flag `entries.is_canonical` where the corpus carries it, the predicate it is
written from otherwise), and a full run writes the flag BEFORE the
summaries, so they never read the flag of the build before.

The fixture is test_precompute's (entry 5 a second reading of entry 1),
with entry 2 classed `damaged` and entry 3 `paratext`, so the site counts
entries 1 and 4 only:

  entry 1  Edward I   London  Adam, Beatrice      counted
  entry 2  Edward I   London  Adam, Cecily        damaged
  entry 3  Edward II  York    Beatrice            paratext
  entry 4  Edward II  --      --                  counted (undated)
  entry 5  Edward I   London  Adam, Dionisia      a second reading of 1
"""
from __future__ import annotations

import sqlite3

from etl import canonical, precompute
from etl.db import connect
from etl.tests.test_precompute import _corpus, _facets, _person, _place

_CLASSES = """
CREATE TABLE entry_text_class (
  entry_id INTEGER PRIMARY KEY, text_class TEXT NOT NULL, markers TEXT NOT NULL
  DEFAULT '', built_by TEXT NOT NULL DEFAULT 'test');
INSERT INTO entry_text_class (entry_id, text_class) VALUES
  (1, 'record'), (2, 'damaged'), (3, 'paratext'), (4, 'record'),
  (5, 'record');
"""


def _classed(tmp_path, mode: str = "identity") -> str:
    path = _corpus(tmp_path, mode)
    conn = sqlite3.connect(path)
    conn.executescript(_CLASSES)
    conn.commit()
    conn.close()
    return path


def _sql(path, *stmts) -> None:
    conn = sqlite3.connect(path)
    for s in stmts:
        conn.execute(s)
    conn.commit()
    conn.close()


def _live_place(conn, lid: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM entries e WHERE e.location_id = ? AND "
        + canonical.canonical_sql(conn, "e"), (lid,)).fetchone()[0]


def _live_person(conn, pid: int) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM entries e JOIN entry_persons ep"
        " ON ep.entry_id = e.id WHERE ep.person_id = ? AND "
        + canonical.canonical_sql(conn, "e"), (pid,)).fetchone()[0]


def test_a_damaged_or_paratext_entry_is_counted_by_no_summary(tmp_path):
    path = _classed(tmp_path)
    precompute.run(path, quiet=True)
    conn = connect(path)
    assert _facets(conn)["monarch"] == {"edw1": 1, "edw2": 1}
    assert _facets(conn)["item_type"] == {"pardon": 1}
    assert _place(conn, 1)["n_entries"] == 1           # London: entry 1
    assert _place(conn, 1)["n_people"] == 2            # Adam, Beatrice
    assert _place(conn, 2)["n_entries"] == 0           # York: paratext only
    assert _person(conn, 1)["n_entries"] == 1          # Adam: entry 1
    assert _person(conn, 2)["n_entries"] == 1          # Beatrice: entry 1
    assert _person(conn, 3)["n_entries"] == 0          # Cecily: damaged only


def test_every_summary_count_is_the_sites_live_count(tmp_path):
    """The property, not the numbers: what a page counts live and what the
    summary beside it says are one count."""
    for mode in ("identity", "rereadings", "identity_overrides", "bare"):
        path = _classed(tmp_path, mode)
        precompute.run(path, quiet=True)
        conn = connect(path)
        for lid in (1, 2):
            assert _place(conn, lid)["n_entries"] == _live_place(conn, lid), \
                (mode, lid)
        for pid in (1, 2, 3, 4):
            assert _person(conn, pid)["n_entries"] == _live_person(conn, pid), \
                (mode, pid)
        conn.close()


def test_a_full_run_writes_the_flag_before_the_summaries(tmp_path):
    """After a build, a pass reclasses entry 1 as damaged; the flag still
    says it counts. A full run must count by the flag IT writes, not the
    flag of the build before."""
    path = _classed(tmp_path)
    precompute.run(path, quiet=True)
    _sql(path, "UPDATE entry_text_class SET text_class = 'damaged'"
               " WHERE entry_id = 1")
    conn = connect(path)
    assert conn.execute("SELECT is_canonical FROM entries WHERE id = 1"
                        ).fetchone()[0] == 1           # the flag is stale
    conn.close()
    precompute.run(path, quiet=True)
    conn = connect(path)
    assert conn.execute("SELECT is_canonical FROM entries WHERE id = 1"
                        ).fetchone()[0] == 0
    assert _place(conn, 1)["n_entries"] == 0
    assert _person(conn, 1)["n_entries"] == 0
    assert _facets(conn)["monarch"] == {"edw2": 1}


def test_only_places_counts_by_the_flag_the_site_reads(tmp_path):
    """`--only places` writes no flag, so it counts by the one the site's
    pages read: the summary and the page's live count stay one count even
    where the flag is behind its predicate (etl.verify's canonical-flag gate
    names that)."""
    path = _classed(tmp_path)
    precompute.run(path, quiet=True)
    _sql(path, "UPDATE entry_text_class SET text_class = 'damaged'"
               " WHERE entry_id = 1")
    precompute.run(path, only="places", quiet=True)
    conn = connect(path)
    assert _place(conn, 1)["n_entries"] == _live_place(conn, 1) == 1


def test_the_set_is_asked_of_the_one_home(tmp_path, monkeypatch):
    """Whatever etl.canonical says counts is what the summaries count."""
    path = _classed(tmp_path)
    monkeypatch.setattr(canonical, "canonical_sql",
                        lambda conn, alias="e": f"{alias}.id IN (2, 3)")
    conn = connect(path)
    assert precompute.canonical_entries(conn) == 2
    got = {r[0] for r in conn.execute(
        f"SELECT entry_id FROM temp.{precompute.CANON}")}
    assert got == {2, 3}


def test_the_pairs_still_remove_a_reading_identity_is_silent_on(tmp_path):
    """The one rule the summaries keep beside the site's: where
    entry_identity has no row for an entry and entry_rereadings names it a
    second reading, it is not counted. It can only remove, and it reaches no
    entry of the served corpus (every entry has an identity row, measured
    2026-12-15)."""
    path = _classed(tmp_path, "identity_silent")
    precompute.run(path, quiet=True)
    conn = connect(path)
    assert _facets(conn)["monarch"] == {"edw1": 1, "edw2": 1}
    assert _person(conn, 4)["n_entries"] == 0          # Dionisia: entry 5 only
