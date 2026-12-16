"""The ingest-time regnal arithmetic, applied to the rows that already exist.

`etl.aalt.reader.settle_regnal_years` has repaired the accession-month
turnover since it was written and 119 volumes were ingested without it, so
17,032 entries of the served corpus are dated exactly one year early at their
own regnal turnover -- among them the 27 `patent/ia_iowa_r2v2` June entries
`TODO.md` asked about. `etl.regnalturnover` reaches those dates without
touching a row's identity, and these are the properties that make that safe:

  * the rule is CALLED, not restated, so the ingest and the repair cannot come
    to hold different opinions about one entry;
  * the turnover WINDOW is not the fault's SIGNATURE -- a date that lands in
    the window while being wrong for another reason moves by three years, and
    is refused;
  * only two columns move; `regnal_year` does not, because it is the evidence
    the repair stands on, and `date_confidence` does not either;
  * an original is captured before the write and the write refuses if the
    ledger and the corpus disagree;
  * a full apply/revert cycle returns the corpus to the bytes it started with;
  * a corpus that offers the rule no rows at all is a REFUSAL, not
    "nothing to do".
"""
from __future__ import annotations

import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalturnover                                  # noqa: E402
from etl.aalt import reigns                                     # noqa: E402


# Richard II acceded 22 June 1377, so regnal 4 runs 22 Jun 1380 - 21 Jun 1381
# and a June date before the 22nd under it is 1381. These are the shape of the
# 27 r2v2 entries: the month-only rule gave the whole of June to 1380.
RIC2, EDW3, HEN3 = 5, 4, 1


def _corpus(tmp_path, rows, vol_reign=RIC2, volume_code="patent/test_vol"):
    """The smallest corpus this pass can read: monarchs, volumes, entries.

    `rows` are (slug, monarch_id, entry_date, year, month, regnal_year,
    date_confidence)."""
    os.makedirs(tmp_path, exist_ok=True)
    db = str(tmp_path / "c.db")
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " monarch_id INTEGER, title TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, monarch_id INTEGER, entry_order INTEGER,"
        " entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,"
        " date_confidence TEXT);")
    for mid, code in ((HEN3, "hen3"), (EDW3, "edw3"), (RIC2, "ric2")):
        conn.execute("INSERT INTO monarchs VALUES (?,?)", (mid, code))
    conn.execute("INSERT INTO volumes VALUES (1, ?, ?, 'Test volume')",
                 (volume_code, vol_reign))
    for i, r in enumerate(rows, start=1):
        slug, mon, date, yr, mo, regnal, conf = r
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, monarch_id,"
            " entry_order, entry_date, year, month, regnal_year,"
            " date_confidence) VALUES (?,?,1,?,?,?,?,?,?,?)",
            (i, slug, mon, i, date, yr, mo, regnal, conf))
    conn.commit()
    conn.close()
    return db


def _open(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn


def _dates(conn):
    return {r["slug"]: (r["entry_date"], r["year"], r["regnal_year"],
                        r["date_confidence"])
            for r in conn.execute("SELECT slug, entry_date, year, regnal_year,"
                                  " date_confidence FROM entries")}


# ---------------------------------------------------------------- the reading

def test_the_rule_is_called_and_a_june_turnover_moves_one_year_on(tmp_path):
    """The r2v2 shape: regnal 4 Richard II, June 4, dated 1380, must be 1381."""
    db = _corpus(tmp_path, [
        ("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred"),
    ])
    conn = _open(db)
    rows = regnalturnover.proposals(conn)
    assert len(rows) == 1
    assert rows[0]["old_entry_date"] == "1380-06-04"
    assert rows[0]["new_entry_date"] == "1381-06-04"
    assert rows[0]["regnal_began"] == "1380-06-22"


def test_a_date_on_or_after_the_anniversary_is_left_alone(tmp_path):
    """June 22 onward in regnal 4 really is 1380. The rule must not move it."""
    db = _corpus(tmp_path, [
        ("sound", RIC2, "1380-06-23", 1380, 6, 4, "inferred"),
        ("early", RIC2, "1380-06-04", 1380, 6, 4, "inferred"),
    ])
    rows = regnalturnover.proposals(_open(db))
    assert [r["slug"] for r in rows] == ["early"]


def test_a_move_of_three_years_is_refused_however_well_it_fits_the_window(tmp_path):
    """The window is not the signature, and this is the served corpus's own case.

    `patent-ia_patentrollsreig03lytegoog-01620` is regnal 14 Henry III dated
    1233-10-19. Henry III acceded 28 October, so October days 1-27 are in the
    turnover window -- but regnal 14 began 28 Oct 1229, which makes the exact
    answer 1230 and the move MINUS three years. Correcting it would move a
    date by three years on the strength of a coincidence, and `etl.verify`'s
    own check cannot see it because the date is AFTER its regnal year began.
    """
    db = _corpus(tmp_path, [
        ("coincidence", HEN3, "1233-10-19", 1233, 10, 14, "uncertain"),
    ], vol_reign=HEN3)
    conn = _open(db)
    # the rule itself does want to move it -- that is the point
    assert reigns.reign_year_exact("hen3", 14, 10, 19) == 1230
    got = regnalturnover.survey(conn)
    assert got["act"] == []
    assert any("not +1" in why for why in got["left"])


def test_one_year_early_is_the_signature():
    assert regnalturnover._one_year_early(1380, 1381)
    assert not regnalturnover._one_year_early(1380, 1382)
    assert not regnalturnover._one_year_early(1233, 1230)
    assert not regnalturnover._one_year_early(1380, 1380)


def test_an_entry_whose_reign_is_not_its_volumes_is_left_for_a_human(tmp_path):
    """etl.verify's own analysis: where the two disagree the REIGN is the
    doubtful part, so this pass may not stand on the regnal number."""
    db = _corpus(tmp_path, [
        ("mistagged", RIC2, "1380-06-04", 1380, 6, 4, "inferred"),
    ], vol_reign=EDW3)
    got = regnalturnover.survey(_open(db))
    assert got["act"] == []
    assert any("REIGN is the doubtful part" in why for why in got["left"])


def test_a_regnal_number_outside_the_reign_is_left_undated_by_nobody(tmp_path):
    """The rule would UNDATE it. That destroys, so it waits for a human."""
    db = _corpus(tmp_path, [
        ("impossible", RIC2, "1380-06-04", 1380, 6, 40, "inferred"),
    ])
    conn = _open(db)
    assert reigns.reign_year_exact("ric2", 40, 6, 4) is None
    got = regnalturnover.survey(conn)
    assert got["act"] == []
    assert any("UNDATE" in why for why in got["left"])
    # and the corpus still holds the date it held
    assert _dates(_open(db))["impossible"][0] == "1380-06-04"


def test_a_contradiction_outside_the_window_keeps_its_regnal_claim(tmp_path):
    """The rule would drop `regnal_year` and mark it uncertain. Also destructive."""
    db = _corpus(tmp_path, [
        ("contradicted", RIC2, "1390-03-04", 1390, 3, 4, "inferred"),
    ])
    got = regnalturnover.survey(_open(db))
    assert got["act"] == []
    assert any("drop the regnal claim" in why for why in got["left"])
    assert _dates(_open(db))["contradicted"][2] == 4


def test_the_walk_says_how_much_it_saw(tmp_path):
    db = _corpus(tmp_path, [
        ("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred"),
        ("b", RIC2, "1380-06-23", 1380, 6, 4, "inferred"),
    ])
    got = regnalturnover.survey(_open(db))
    assert got["seen"]["rows offered to the rule"] == 2
    assert got["seen"]["volumes walked"] == 1
    assert got["seen"]["rule says corrected"] == 1
    assert got["seen"]["rule says agree"] == 1


def test_a_corpus_that_offers_no_rows_is_a_refusal_not_nothing_to_do(tmp_path):
    """The failure CLAUDE.md names: a check that matched nothing, read as a pass."""
    db = _corpus(tmp_path, [])
    with pytest.raises(RuntimeError, match="Refusing to report 0 proposals"):
        regnalturnover.proposals(_open(db))


def test_a_corpus_with_nothing_to_correct_is_the_goal_not_an_error(tmp_path):
    """Once repaired, a second run legitimately proposes nothing."""
    db = _corpus(tmp_path, [
        ("already", RIC2, "1381-06-04", 1381, 6, 4, "inferred"),
    ])
    assert regnalturnover.proposals(_open(db)) == []


def test_the_ceiling_is_an_error_and_not_a_shorter_list(tmp_path, monkeypatch):
    db = _corpus(tmp_path, [
        ("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred"),
        ("b", RIC2, "1380-06-05", 1380, 6, 4, "inferred"),
    ])
    monkeypatch.setattr(regnalturnover, "MAX_REDATED", 1)
    with pytest.raises(regnalturnover.TooManyToRedate, match="ceiling is 1"):
        regnalturnover.proposals(_open(db))


# ------------------------------------------------------------------ the write

def test_apply_moves_two_columns_and_leaves_the_evidence_alone(tmp_path):
    """`regnal_year` is what the repair stands on and `date_confidence` is what
    the corpus tells a reader. Neither may move."""
    db = _corpus(tmp_path, [
        ("a", RIC2, "1380-06-04", 1380, 6, 4, "uncertain"),
    ])
    ledger = str(tmp_path / "ledger.csv")
    conn = _open(db)
    rows = regnalturnover.proposals(conn)
    regnalturnover.write_ledger(rows, ledger)
    assert regnalturnover.apply_turnover(conn, regnalturnover.read_ledger(ledger),
                                         ledger) == 1
    got = _dates(_open(db))["a"]
    assert got == ("1381-06-04", 1381, 4, "uncertain")


def test_apply_then_revert_returns_the_corpus_to_the_bytes_it_started_with(tmp_path):
    db = _corpus(tmp_path, [
        ("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred"),
        ("b", RIC2, "1380-06-17", 1380, 6, 4, "uncertain"),
        ("c", RIC2, "1380-06-23", 1380, 6, 4, "inferred"),
    ])
    ledger = str(tmp_path / "ledger.csv")
    before = _dates(_open(db))
    conn = _open(db)
    regnalturnover.write_ledger(regnalturnover.proposals(conn), ledger)
    assert regnalturnover.apply_turnover(conn, regnalturnover.read_ledger(ledger),
                                         ledger) == 2
    assert _dates(_open(db)) != before
    assert regnalturnover.revert(conn, regnalturnover.read_ledger(ledger),
                                 ledger) == 2
    assert _dates(_open(db)) == before


def test_revert_writes_the_reverted_status_and_does_not_keep_acted(tmp_path):
    """The bug `save_ledger` exists to prevent: a revert that left the ledger
    reading `acted` would let the next --revert revert an original."""
    db = _corpus(tmp_path, [("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred")])
    ledger = str(tmp_path / "ledger.csv")
    conn = _open(db)
    regnalturnover.write_ledger(regnalturnover.proposals(conn), ledger)
    regnalturnover.apply_turnover(conn, regnalturnover.read_ledger(ledger), ledger)
    assert [r["status"] for r in regnalturnover.read_ledger(ledger)] == ["acted"]
    regnalturnover.revert(conn, regnalturnover.read_ledger(ledger), ledger)
    assert [r["status"] for r in regnalturnover.read_ledger(ledger)] == ["proposed"]
    # and a second revert moves nothing, because nothing is acted
    assert regnalturnover.revert(conn, regnalturnover.read_ledger(ledger),
                                 ledger) == 0
    assert _dates(_open(db))["a"][0] == "1380-06-04"


def test_the_write_refuses_when_the_ledger_cannot_undo_the_corpus(tmp_path):
    db = _corpus(tmp_path, [("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred")])
    ledger = str(tmp_path / "ledger.csv")
    conn = _open(db)
    regnalturnover.write_ledger(regnalturnover.proposals(conn), ledger)
    conn.execute("UPDATE entries SET entry_date='1379-06-04' WHERE slug='a'")
    conn.commit()
    with pytest.raises(RuntimeError, match="could not be undone"):
        regnalturnover.apply_turnover(conn, regnalturnover.read_ledger(ledger),
                                      ledger)
    assert _dates(_open(db))["a"][0] == "1379-06-04"   # nothing written


def test_an_acted_row_keeps_its_original_when_the_ledger_is_rewritten(tmp_path):
    """Re-deriving an original from a corpus this pass has already changed
    would record the new value as the old one and make the revert a no-op."""
    db = _corpus(tmp_path, [("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred")])
    ledger = str(tmp_path / "ledger.csv")
    conn = _open(db)
    regnalturnover.write_ledger(regnalturnover.proposals(conn), ledger)
    regnalturnover.apply_turnover(conn, regnalturnover.read_ledger(ledger), ledger)
    # a second pass over the changed corpus proposes nothing for this row...
    assert regnalturnover.proposals(_open(db)) == []
    # ...and rewriting the ledger must not lose the original it holds
    regnalturnover.write_ledger([], ledger)
    held = regnalturnover.read_ledger(ledger)
    assert len(held) == 1
    assert held[0]["status"] == "acted"
    assert held[0]["old_entry_date"] == "1380-06-04"


def test_a_row_nothing_proposes_any_more_is_withdrawn_not_dropped(tmp_path):
    """Decision 6 in the annotation layer: a ledger that only ever adds cannot
    notice that its own verdict has changed."""
    db = _corpus(tmp_path, [("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred")])
    ledger = str(tmp_path / "ledger.csv")
    regnalturnover.write_ledger(regnalturnover.proposals(_open(db)), ledger)
    regnalturnover.write_ledger([], ledger)
    held = regnalturnover.read_ledger(ledger)
    assert [r["status"] for r in held] == ["withdrawn"]
    assert "no longer proposed" in held[0]["note"]


def test_the_ledger_carries_every_field_the_recovery_needs(tmp_path):
    db = _corpus(tmp_path, [("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred")])
    ledger = str(tmp_path / "ledger.csv")
    regnalturnover.write_ledger(regnalturnover.proposals(_open(db)), ledger)
    row = regnalturnover.read_ledger(ledger)[0]
    for need in ("entry_id", "slug", "old_entry_date", "old_year",
                 "new_entry_date", "new_year", "status", "proposed_by"):
        assert row[need] != "", need
    assert set(row) == set(regnalturnover.FIELDS)


def test_the_span_verdict_says_which_witness_it_had(tmp_path):
    """A volume with no page-PDF metadata must say so rather than imply the
    book vouched for the move."""
    db = _corpus(tmp_path, [("a", RIC2, "1380-06-04", 1380, 6, 4, "inferred")])
    row = regnalturnover.proposals(_open(db))[0]
    assert row["span_verdict"] == "no printed span for this volume"
    assert row["printed_span"] == ""
