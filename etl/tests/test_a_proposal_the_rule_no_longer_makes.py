"""`propose` only ever adds, so the table cannot notice its own verdict changed.

This is decision 6 in the annotation layer. `etl.pagefurniture.propose`
writes with INSERT OR IGNORE, on purpose: a curator's `confirmed` or
`vetoed` must survive the next run. The cost is that when the RULE changes
its mind -- because the reading was re-OCR'd, or because a word came off the
gazetteer -- the row it used to propose just sits there at
`status='proposed'` with nothing saying it is no longer proposed by
anything, and `web.reading` goes on folding it away in front of readers.

It is the same gap `withdraw_no_longer_proposed` closed in
`scripts/reocr_fold.py` on 2026-09-28, one layer down, and it is closed the
same way and with the same asymmetry:

  * a `proposed` row the rule has dropped becomes `vetoed`
  * a `confirmed` row is NEVER touched, however stale: a human said that
    span is furniture and only a human may unsay it
  * nothing is deleted -- *grade, never delete* -- so the row stays as the
    record of what was once proposed, and one UPDATE puts it back

Vetoing is the reversible direction, which is why a machine may do it
unattended (decision 5). A veto only ever RESTORES words to the reading;
it cannot hide any.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl.db import ensure_entry_furniture
from etl.pagefurniture import proposed_spans, veto_no_longer_proposed


SPLICE = "Order to take the Westminster. fealty of Thomas son of John"
CLEAN = "Order to take the fealty of Thomas son of John de Hynton, knight"
# the office the shipped rule was cutting out of the record
OFFICE = "received as a loan by the hands of J. bishop of Ely, the Treasurer, and of the chamberlains"


def _db(entries, spans=(), places=("Westminster", "Treasurer")):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_text TEXT, location_id INT, page_number INT);"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, canonical_name TEXT);")
    ensure_entry_furniture(conn)
    conn.executemany("INSERT INTO entries (slug, entry_text) VALUES (?,?)",
                     entries)
    conn.executemany("INSERT INTO locations (canonical_name) VALUES (?)",
                     [(p,) for p in places])
    for slug, a, b, txt, status in spans:
        conn.execute(
            "INSERT INTO entry_furniture (entry_slug, span_start, span_end,"
            " kind, span_text, status) VALUES (?,?,?,'margin',?,?)",
            (slug, a, b, txt, status))
    conn.commit()
    return conn


def _rows(conn):
    return {(r["entry_slug"], r["span_start"], r["status"], r["decided_by"])
            for r in conn.execute(
                "SELECT entry_slug, span_start, status, decided_by"
                "  FROM entry_furniture")}


def test_a_span_the_rule_still_proposes_is_left_alone():
    conn = _db([("a", SPLICE)], [("a", 18, 29, "Westminster", "proposed")])
    got = veto_no_longer_proposed(conn)
    assert got["vetoed"] == 0
    assert _rows(conn) == {("a", 18, "proposed", None)}


def test_a_span_the_rule_has_dropped_is_vetoed_not_deleted():
    """The reading was re-OCR'd and the splice is gone from it."""
    conn = _db([("a", CLEAN)], [("a", 18, 29, "Westminster", "proposed")])
    got = veto_no_longer_proposed(conn)
    assert got["vetoed"] == 1
    assert conn.execute("SELECT COUNT(*) FROM entry_furniture").fetchone()[0] == 1, (
        "grade, never delete: the row is the record of what was once"
        " proposed")
    row = conn.execute("SELECT status, decided_by, note FROM entry_furniture"
                       ).fetchone()
    assert row["status"] == "vetoed"
    assert row["decided_by"] == "etl.pagefurniture"
    assert row["note"], "a veto must say why it happened"


def test_a_word_that_came_off_the_gazetteer_is_vetoed():
    """'the Treasurer, and of the chamberlains of the Exchequer' is the
    record. The shipped rule cut it because `Treasurer` was in `locations`;
    ARTICLED now holds it, so the proposal must be withdrawn from the 18
    readings it was already folding."""
    conn = _db([("a", OFFICE)], [("a", 63, 72, "Treasurer", "proposed")])
    assert conn.execute("SELECT span_text FROM entry_furniture"
                        ).fetchone()[0] == "Treasurer"
    got = veto_no_longer_proposed(conn)
    assert got["vetoed"] == 1


def test_a_curators_confirmation_is_never_undone_by_the_machine():
    conn = _db([("a", CLEAN)], [("a", 18, 29, "Westminster", "confirmed")])
    got = veto_no_longer_proposed(conn)
    assert got["vetoed"] == 0
    assert got["confirmed_but_stale"] == 1, (
        "it must be reported -- a confirmed span the rule has dropped is"
        " exactly the row a human needs to look at")
    assert _rows(conn) == {("a", 18, "confirmed", None)}


def test_an_already_vetoed_row_is_not_vetoed_again():
    conn = _db([("a", CLEAN)], [("a", 18, 29, "Westminster", "vetoed")])
    assert veto_no_longer_proposed(conn)["vetoed"] == 0


def test_it_reports_how_much_it_saw():
    conn = _db([("a", SPLICE), ("b", CLEAN)],
               [("a", 18, 29, "Westminster", "proposed"),
                ("b", 18, 29, "Westminster", "proposed")])
    got = veto_no_longer_proposed(conn)
    assert got["rows"] == 2 and got["still_proposed"] == 1
    assert got["vetoed"] == 1


def test_proposed_spans_is_the_one_place_the_rule_is_run():
    """propose() and veto_no_longer_proposed() must read the same verdict.
    Two copies of the rule is how a table comes to disagree with itself."""
    conn = _db([("a", SPLICE)])
    spans = proposed_spans(conn)
    assert ("a", 18, 29, "margin", "Westminster") in spans


def test_nothing_is_vetoed_when_the_gazetteer_has_gone_missing():
    """place_pattern returns None on an empty `locations`, so every margin
    proposal would look dropped. Vetoing 5,116 readings' worth of correct
    annotation because a table failed to load is the failure this guard
    exists to prevent."""
    conn = _db([("a", SPLICE)], [("a", 18, 29, "Westminster", "proposed")],
               places=())
    with pytest.raises(RuntimeError, match="gazetteer"):
        veto_no_longer_proposed(conn)
