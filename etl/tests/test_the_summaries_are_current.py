"""A place page prints its span from a summary written at build time.

Found 2026-12-15 (the lost pages' item): a full `etl.precompute` on a clone
of the served file moved 1,357 person and 11 place summaries that no new
row could reach. Asked again read-only on the served corpus that afternoon,
after the lost pages' 63 acts and the day's date writes: `place_summary` 18
of 2,904 rows differ from what the corpus sums now (10 a first date, 2 a
last, 7 an entry count), and `person_summary` 1,576 of 293,705, with 36
persons holding no row at all (the lost pages' minted persons). Every date
write's companions run `--only facets`, which wrote neither table, and no
gate asked whether either was still the corpus's: the stale layer of
decision 6. A place page takes its span from `place_summary`
(`web.spine.place_context`); no page reads `person_summary`.

What these tests hold:

* `summary_drift` says what `--only places` and `--only persons` would
  move, and writes nothing;
* a summary just written has none;
* a moved date, a person with no row and a row of nobody are drift;
* etl.verify fails a place summary the corpus has moved past, and warns of a
  person summary's, because no page reads it (a test below keeps that true);
* `--only facets` writes the place summary too, so a date write's
  companions keep a place's span current.
"""
from __future__ import annotations

import pathlib
import re
import sqlite3

from etl import precompute, verify
from etl.db import connect
from etl.tests.test_precompute import _corpus

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _sql(path, *stmts) -> None:
    conn = sqlite3.connect(path)
    for s in stmts:
        conn.execute(s)
    conn.commit()
    conn.close()


def _drift(path, table):
    conn = connect(path, readonly=True)
    try:
        return precompute.summary_drift(conn, table)
    finally:
        conn.close()


def _verdicts(path) -> dict:
    db = connect(path, readonly=True)
    try:
        ck = verify.Checks()
        verify.check_the_summaries_are_current(db, ck)
        return {n: (status, detail) for status, n, detail in ck.results}
    finally:
        db.close()


PLACES = "every place's span and counts, as written, are the corpus's"
PERSONS = "every person's summary, as written, is the corpus's"


def test_a_summary_just_written_has_no_drift(tmp_path):
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    for table in ("place_summary", "person_summary"):
        d = _drift(path, table)
        assert (d["differ"], d["only_stored"], d["only_built"]) == (0, 0, []), d


def test_a_moved_date_is_drift_in_both(tmp_path):
    """Entry 3 (York, Beatrice) is dated 1312; a repair moves it to 1311.
    York's span and Beatrice's last date are the summaries'."""
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    _sql(path, "UPDATE entries SET entry_date = '1311-03-03', year = 1311"
               " WHERE id = 3")
    places = _drift(path, "place_summary")
    assert places["differ"] == 1
    assert places["by_column"]["date_min"] == 1
    assert places["by_column"]["date_max"] == 1
    assert places["sample"] == [2]                     # York
    persons = _drift(path, "person_summary")
    assert persons["differ"] == 1 and persons["sample"] == [2]   # Beatrice
    assert persons["by_column"]["date_max"] == 1


def test_a_person_with_no_row_and_a_row_of_nobody_are_drift(tmp_path):
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    _sql(path, "INSERT INTO persons VALUES (9, 'edith', 'Edith')",
         "INSERT INTO entry_persons (entry_id, person_id) VALUES (3, 9)",
         "INSERT INTO person_summary (person_id) VALUES (77)")
    d = _drift(path, "person_summary")
    assert d["only_built"] == [9]
    assert d["only_stored"] == 1                        # person 77 is nobody
    # Edith shares entry 3 with Beatrice, so Beatrice's companions moved too.
    assert d["differ"] == 1 and d["by_column"]["n_companions"] == 1


def test_the_drift_writes_nothing(tmp_path):
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    _sql(path, "UPDATE entries SET entry_date = '1311-03-03' WHERE id = 3")
    before = pathlib.Path(path).read_bytes()
    conn = connect(path)                                 # read-write, on purpose
    try:
        assert precompute.summary_drift(conn, "place_summary")["differ"] == 1
        assert not conn.in_transaction
        assert conn.execute(
            "SELECT count(*) FROM sqlite_temp_master WHERE name LIKE"
            " '%summary%'").fetchone()[0] == 0
    finally:
        conn.close()
    assert pathlib.Path(path).read_bytes() == before


def test_a_corpus_without_the_table_has_no_drift_to_ask(tmp_path):
    path = _corpus(tmp_path)                            # never precomputed
    assert _drift(path, "place_summary") is None


def test_verify_fails_a_place_summary_the_corpus_has_moved_past(tmp_path):
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    got = _verdicts(path)
    assert got[PLACES][0] == verify.PASS and got[PERSONS][0] == verify.PASS
    _sql(path, "UPDATE entries SET entry_date = '1311-03-03' WHERE id = 3")
    got = _verdicts(path)
    assert got[PLACES][0] == verify.FAIL
    assert "--only places" in got[PLACES][1]
    assert "1 place" in got[PLACES][1]
    # Beatrice's last date moved too; no page reads it, so it is a WARN.
    assert got[PERSONS][0] == verify.WARN
    assert "--only persons" in got[PERSONS][1]
    precompute.run(path, only="places", quiet=True)
    precompute.run(path, only="persons", quiet=True)
    got = _verdicts(path)
    assert got[PLACES][0] == verify.PASS and got[PERSONS][0] == verify.PASS


def test_verify_asks_nothing_of_a_corpus_without_the_tables(tmp_path):
    """A missing table is LAYER_PASSES' to fail; this gate says nothing."""
    path = _corpus(tmp_path)
    assert _verdicts(path) == {}


def test_the_facets_companion_writes_the_place_summary_too(tmp_path):
    """A date write's companions run `--only facets`; a place's span moves
    with the dates, so the same step writes it."""
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    _sql(path, "UPDATE entries SET entry_date = '1311-03-03' WHERE id = 3")
    out = precompute.run(path, only="facets", quiet=True)
    assert out["place_summary"] == 2
    assert _drift(path, "place_summary")["differ"] == 0


def test_no_page_reads_the_person_summary():
    """The person summary's drift is a WARN because no page reads the table
    (2026-12-15: the person page counts live, web/analytics.py). A page that
    starts reading it makes a stale row a wrong number in front of a reader:
    make check_the_summaries_are_current FAIL on it in the same change."""
    reads = [str(p.relative_to(ROOT)) for p in (ROOT / "web").rglob("*.py")
             if "tests" not in p.parts
             and re.search(r"\b(FROM|JOIN)\s+person_summary\b",
                           p.read_text(encoding="utf-8"), re.I)]
    assert reads == []


def test_verify_names_a_person_with_no_row(tmp_path):
    """The lost pages' 36 minted persons had no row, and nothing else of
    theirs differed: a row missing is drift on its own."""
    path = _corpus(tmp_path)
    precompute.run(path, quiet=True)
    _sql(path, "INSERT INTO persons VALUES (9, 'edith', 'Edith')")
    got = _verdicts(path)
    assert got[PLACES][0] == verify.PASS
    assert got[PERSONS][0] == verify.WARN
    assert "1 person has no row" in got[PERSONS][1]
