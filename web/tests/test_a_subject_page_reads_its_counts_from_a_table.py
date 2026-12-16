"""A subject page reads its counts from a table written at build time.

On 12 December 2026 a cold /tag/murage took 84.6 s on the VPS: each worker
counted all 5,730 subjects on its first subject page (13.6 s there at nice
19, 1.85 s on the laptop), and /tag/admin counted its own 68,158 entries on
every request (2.1 s on the laptop for the total, 0.66 s for the tiers).
etl.precompute now writes each subject's count, years and tiers
(`subject_facts`), and the web reads them back.

What these tests hold:

* the table gives each subject the count its page gives when asked one
  subject at a time, a second scan left out;
* the page prints the table's count, and counts nothing, where it is;
* a year range is the reader's own, and is counted live;
* a write to anything it counts withdraws it, and the page counts live
  (the review of #521: a fold of heads left /tag/gamma printing "0 entries");
* the strip writes it again from the entries it leaves;
* `--only facets` writes it too, so a date write's companions keep it current;
* a full build writes it after the canonical flag it counts by;
* etl.verify fails a table the corpus has moved past.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import precompute, verify
from etl.canonical import canonical_sql
from etl.db import connect

# conftest's subjects_db: entry 5 is a second scan of entry 4.
EXPECTED = {"tenure": 3, "landholding": 2, "alpha": 2, "beta": 1, "fairs": 2}


def _one_at_a_time(path) -> dict:
    """Each subject's count asked alone, as the page asks it for a year range."""
    conn = connect(str(path), readonly=True)
    try:
        return {tag: conn.execute(
            "SELECT count(DISTINCT e.id) FROM entry_tag et"
            " JOIN taxonomy_closure cl ON cl.descendant = et.tag_id"
            " JOIN entries e ON e.id = et.entry_id"
            " WHERE cl.ancestor = ? AND " + canonical_sql(conn, "e"),
            (tag,)).fetchone()[0] for tag in EXPECTED}
    finally:
        conn.close()


def _written(path):
    conn = connect(str(path), readonly=True)
    try:
        return precompute.read_subject_facts(conn)
    finally:
        conn.close()


def _live(path):
    conn = connect(str(path), readonly=True)
    try:
        return precompute.subject_facts_live(conn)
    finally:
        conn.close()


def _sql(path, *statements):
    conn = sqlite3.connect(str(path))
    for s in statements:
        conn.execute(s)
    conn.commit()
    conn.close()


def _restamp(path):
    """Tampering with the table withdraws its stamp (its own triggers); put
    it back, so the page is asked whether it reads the table at all."""
    conn = sqlite3.connect(str(path))
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                 (precompute.SUBJECT_FACTS_STAMP, precompute.subject_facts_digest(conn)))
    conn.commit()
    conn.close()


def _refusal(path):
    conn = connect(str(path), readonly=True)
    try:
        return precompute.subject_facts_refusal(conn)
    finally:
        conn.close()


def _get(path, monkeypatch, url):
    from starlette.testclient import TestClient
    from web.app import create_app
    monkeypatch.setenv("ROLLS_DB", str(path))
    monkeypatch.setenv("APP_SECRET", "test-secret-for-the-subject-counts")
    with TestClient(create_app(), raise_server_exceptions=True) as c:
        return c.get(url)


def test_the_table_counts_each_subject_as_its_page_does(subjects_db):
    assert _one_at_a_time(subjects_db) == EXPECTED
    out = precompute.run(str(subjects_db), only="subjects", quiet=True)
    assert out["subject_facts"] == len(EXPECTED)
    written = _written(subjects_db)
    assert written["n"] == EXPECTED
    assert written == _live(subjects_db)


def test_the_tiers_keep_a_confidence_never_written(subjects_db):
    """A tag etl.tagconfidence never reached has a NULL confidence; the page's
    own count groups it apart, and so must the table."""
    _sql(subjects_db, "UPDATE entry_tag SET confidence = 'stated' WHERE item_id = 1")
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    tiers = _written(subjects_db)["tiers"]
    assert tiers["tenure"] == {"stated": 1, None: 2}
    assert tiers["beta"] == {None: 1}


def test_the_page_prints_the_tables_count_and_counts_nothing(subjects_db, monkeypatch):
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    _sql(subjects_db, "UPDATE subject_facts SET n = 4242 WHERE tag_id = 'tenure'")
    _restamp(subjects_db)
    import web.spine

    def no_count(*a, **k):
        raise AssertionError("the page counted every subject with the table there")
    monkeypatch.setattr(web.spine, "subject_facts_live", no_count)
    page = _get(subjects_db, monkeypatch, "/tag/tenure").text
    assert "4,242" in page


def test_the_page_prints_the_tables_tiers(subjects_db, monkeypatch):
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    _sql(subjects_db, "UPDATE subject_facts SET tiers ="
                      " '[[\"stated\", 1], [\"page-only\", 2]]' WHERE tag_id = 'tenure'")
    _restamp(subjects_db)
    page = _get(subjects_db, monkeypatch, "/tag/tenure").text
    assert '<span class="mono">2</span> are on a page' in page


def test_a_year_range_is_counted_live(subjects_db, monkeypatch):
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    _sql(subjects_db, "UPDATE subject_facts SET n = 4242 WHERE tag_id = 'tenure'")
    _restamp(subjects_db)
    page = _get(subjects_db, monkeypatch, "/tag/tenure?year_from=1&year_to=2000").text
    assert "4,242" not in page


def test_without_the_table_the_page_counts_live(subjects_db, monkeypatch):
    page = _get(subjects_db, monkeypatch, "/tag/tenure").text
    assert '<span class="mono">3</span> entries' in page


def test_the_facets_companion_writes_the_subjects_too(subjects_db):
    """A date write's companions run `--only facets`; the subjects' years
    move with the dates, so they are written by the same step."""
    out = precompute.run(str(subjects_db), only="facets", quiet=True)
    assert out["subject_facts"] == len(EXPECTED)
    assert _written(subjects_db)["n"] == EXPECTED


def test_a_full_build_writes_them(subjects_db):
    precompute.run(str(subjects_db), quiet=True)
    assert _written(subjects_db)["n"] == EXPECTED


def test_verify_fails_a_table_the_corpus_has_moved_past(subjects_db):
    name = "the subjects' counts are the corpus's"
    details = []

    def verdict():
        db = connect(str(subjects_db), readonly=True)
        try:
            ck = verify.Checks()
            verify.check_the_subject_counts_are_current(db, ck)
            got = {n: (status, detail) for status, n, detail in ck.results}[name]
            details.append(got[1])
            return got[0]
        finally:
            db.close()

    assert verdict() == verify.WARN                  # not written yet
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    assert verdict() == verify.PASS
    _sql(subjects_db, "INSERT INTO entry_tag (item_id, entry_id, facet, tag_id)"
                      " VALUES (23, 3, 'tenure', 'beta')")
    assert verdict() == verify.WARN                  # withdrawn: counted live
    assert "unstamped" in details[-1], details[-1]
    _restamp(subjects_db)                            # stamped, and wrong
    assert verdict() == verify.FAIL
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    assert verdict() == verify.PASS


@pytest.mark.parametrize("write", [
    "UPDATE entry_tag SET tag_id = 'alpha' WHERE item_id = 4",
    "INSERT INTO entry_tag (item_id, entry_id, facet, tag_id) VALUES (23, 3, 'tenure', 'beta')",
    "DELETE FROM taxonomy_closure WHERE ancestor = 'tenure' AND descendant = 'beta'",
    "UPDATE entries SET year = year + 1 WHERE id = 1",
    "UPDATE entries SET date_confidence = 'uncertain' WHERE id = 1",
    "UPDATE subject_facts SET n = 1 WHERE tag_id = 'beta'",
])
def test_a_write_to_what_it_counts_withdraws_it(subjects_db, write):
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    assert _refusal(subjects_db) is None
    _sql(subjects_db, write)
    assert _refusal(subjects_db).startswith("unstamped")
    assert _written(subjects_db) is None


def test_a_write_that_moves_no_count_keeps_it(subjects_db):
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    _sql(subjects_db, "UPDATE entries SET entry_text = entry_text || ' ' WHERE id = 1")
    assert _refusal(subjects_db) is None


def test_a_table_made_again_without_its_triggers_is_refused(subjects_db):
    """A table dropped and created again loses its triggers, so a later
    write would leave the stamp standing."""
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    conn = sqlite3.connect(str(subjects_db))
    rows = conn.execute("SELECT * FROM taxonomy_closure").fetchall()
    conn.execute("DROP TABLE taxonomy_closure")
    conn.execute("CREATE TABLE taxonomy_closure (ancestor TEXT, descendant TEXT, depth INTEGER)")
    conn.executemany("INSERT INTO taxonomy_closure VALUES (?, ?, ?)", rows)
    conn.commit()
    conn.close()
    assert "triggers" in _refusal(subjects_db)


def test_a_table_another_rule_counted_is_refused(subjects_db):
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    _sql(subjects_db, "UPDATE meta SET value = 'another' WHERE key = 'subject_facts_stamp'")
    assert _refusal(subjects_db).startswith("stamped by other")


def test_after_a_tag_pass_the_page_counts_live(subjects_db, monkeypatch):
    """beta's two readings refiled under alpha: alpha's page counts three."""
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    _sql(subjects_db, "UPDATE entry_tag SET tag_id = 'alpha' WHERE item_id IN (4, 5)")
    page = _get(subjects_db, monkeypatch, "/tag/alpha").text
    assert '<span class="mono">3</span> entries' in page


def test_the_table_agrees_with_the_pages_own_count(subjects_db):
    """Asked through entries_by_tag's own query: a year range wide enough
    for every entry is counted live, by `w`."""
    import web.spine
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    written = _written(subjects_db)
    conn = connect(str(subjects_db), readonly=True)
    try:
        assert not conn.execute("SELECT count(*) FROM entry_tag et JOIN entries e"
                                " ON e.id = et.entry_id WHERE e.year IS NULL").fetchone()[0]
        for tag in EXPECTED:
            live = web.spine.entries_by_tag(conn, tag, "1", "9999")
            assert live["total"] == written["n"][tag], tag
            assert live["tiers"] == written["tiers"].get(tag, {}), tag
    finally:
        conn.close()


def test_the_strip_writes_it_again(subjects_db):
    """The public build strips the reference source after precompute; its
    tagged entries go, and so must their counts (the review of #521)."""
    from etl import slim_db
    _sql(subjects_db, "UPDATE entries SET source = 'ia',"
                      " source_url = 'https://archive.org/x' WHERE id IN (1, 2)")
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    conn = connect(str(subjects_db))
    try:
        slim_db.strip_source(conn, "ref", quiet=True)
        conn.commit()
    finally:
        conn.close()
    written = _written(subjects_db)
    assert written is not None and written == _live(subjects_db)
    assert written["n"]["fairs"] == 1


def test_a_tier_never_judged_survives_the_memo(subjects_db):
    """The memo keeps JSON, which turned a None key into "null" from the
    second request on (the review of #521)."""
    import web.spine
    precompute.run(str(subjects_db), only="subjects", quiet=True)
    conn = connect(str(subjects_db), readonly=True)
    try:
        first = web.spine.entries_by_tag(conn, "beta")["tiers"]
        second = web.spine.entries_by_tag(conn, "beta")["tiers"]
    finally:
        conn.close()
    assert first == second == {None: 1}
