"""Two scans of one book, connected and never retired: that the pass acts only
on a human's word, marks the second reading of each writ, leaves a writ the
chancery really did enrol twice alone, and takes nothing out of the corpus.

The corpus fixtures are the scan picker's own, because the pass under test is
the one that carries out the scan picker's proposals: two tests reading two
different corpora would not be testing the same judgement.
"""
import csv
import sqlite3

import pytest

from etl.aalt import pickscan as ps
from etl.aalt import rereadings as rr
from etl.aalt.tests.test_pickscan import _corpus, _writs
from etl.db import connect


def _decisions(path, rows):
    """A decisions file of the shape pickscan writes."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ps.COLS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in ps.COLS})


def _two_scans(tmp_path, alternate=None):
    """One book scanned twice: the fuller reading, and a poorer one of the
    same 52 writs with a letter astray in each."""
    good = _writs(60)
    again = alternate if alternate is not None else [
        (d, t.replace("Bradewell", "Bradewetl")) for d, t in good[:52]]
    db = str(tmp_path / "corpus.db")
    _corpus(db, [("patent/ia_scan_a", "ia", good),
                 ("patent/ia_scan_b", "ia", again)])
    return db


def _row(status):
    return {"identifier": "patent/ia_scan_b", "over": "patent/ia_scan_a",
            "chosen": "", "status": status, "decided_by": "etl.aalt.pickscan"}


def _entries(conn):
    return conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]


def _marks(conn):
    return conn.execute(
        "SELECT entry_id, other_id FROM entry_rereadings"
        " ORDER BY entry_id").fetchall()


def test_a_machine_s_own_proposal_is_not_a_decision(tmp_path):
    """The applier refuses a row nobody has ruled on. Every row in the file
    ships as `proposed`, so without this the pass would act on its own say-so
    the first time anyone ran it."""
    ready, skipped = rr.decided([_row(ps.STATUS_PROPOSED)])
    assert ready == []
    assert sum(skipped.values()) == 1
    db = _two_scans(tmp_path)
    path = str(tmp_path / "scan_duplicates.csv")
    _decisions(path, [_row(ps.STATUS_PROPOSED)])
    assert rr.main([db, "--decisions", path, "--quiet"]) == 0
    conn = connect(db)
    # Not merely empty: the table was never created, because nothing was done.
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("SELECT COUNT(*) FROM entry_rereadings").fetchone()
    assert _entries(conn) == 112
    conn.close()


def test_a_status_this_pass_does_not_own_is_left_alone():
    """`confirmed` on this file used to mean 'retire the scan'. This pass acts
    on the owner's word `connect` and on no other, so it can never be the pass
    that carries out a decision that was withdrawn."""
    ready, skipped = rr.decided([_row("confirmed"), _row("rejected")])
    assert ready == []
    assert sum(skipped.values()) == 2


def test_the_owners_decision_marks_the_second_reading(tmp_path):
    db = _two_scans(tmp_path)
    path = str(tmp_path / "scan_duplicates.csv")
    _decisions(path, [_row(ps.STATUS_CONNECT)])
    assert rr.main([db, "--decisions", path, "--quiet"]) == 0

    conn = connect(db)
    marks = _marks(conn)
    assert len(marks) == 52                       # every writ the poorer scan read
    kept = {r[0] for r in conn.execute(
        "SELECT id FROM entries WHERE volume_id = 1")}
    second = {r[0] for r in conn.execute(
        "SELECT id FROM entries WHERE volume_id = 2")}
    # The fuller scan is the reading kept, and the poorer one the alternate.
    assert {m["entry_id"] for m in marks} <= kept
    assert {m["other_id"] for m in marks} == second
    # Both readings are still there, with their own text.
    assert _entries(conn) == 112
    assert conn.execute("SELECT COUNT(*) FROM entries WHERE volume_id = 2"
                        ).fetchone()[0] == 52
    row = conn.execute("SELECT * FROM entry_rereadings LIMIT 1").fetchone()
    assert row["confidence"] in ("possible", "probable")
    assert row["agreement"] >= ps.ENTRY_MATCH
    assert "patent/ia_scan_a" in row["note"]
    conn.close()


def test_nothing_is_deleted_and_the_pass_says_so(tmp_path):
    """The one invariant the owner asked for in as many words: the corpus
    handed back holds the rows it started with."""
    db = _two_scans(tmp_path)
    path = str(tmp_path / "scan_duplicates.csv")
    _decisions(path, [_row(ps.STATUS_CONNECT)])
    conn = connect(db)
    before = [tuple(r) for r in conn.execute(
        "SELECT id, volume_id, entry_date, entry_text FROM entries"
        " ORDER BY id")]
    conn.close()
    rr.main([db, "--decisions", path, "--quiet"])
    conn = connect(db)
    after = [tuple(r) for r in conn.execute(
        "SELECT id, volume_id, entry_date, entry_text FROM entries"
        " ORDER BY id")]
    # Same rows, same volumes, same text: the marking is beside the entries,
    # not in them. Nothing moved either, so every entry still carries the
    # source it was read from.
    assert after == before
    conn.close()


def test_a_writ_the_chancery_enrolled_twice_keeps_both(tmp_path):
    """A writ enrolled twice stands twice in the printed book. If the fuller
    scan read that page once, the second enrolment is not a re-reading of the
    first, and calling it one would hide an act the rolls really carry."""
    good = _writs(60)
    twice = [(d, t.replace("Bradewell", "Bradewetl")) for d, t in good[:52]]
    twice.append(("1321-03-05", good[0][1].replace("Bradewell", "Bradewel1")))
    db = _two_scans(tmp_path, alternate=twice)
    path = str(tmp_path / "scan_duplicates.csv")
    _decisions(path, [_row(ps.STATUS_CONNECT)])
    rr.main([db, "--decisions", path, "--quiet"])
    conn = connect(db)
    assert len(_marks(conn)) == 52                # 53 read, one of them unpaired
    assert _entries(conn) == 113
    # The unpaired second enrolment is still a writ in its own right.
    assert rr.counts(conn) == {"readings": 113, "writs": 61,
                               "second_readings": 52}
    conn.close()


def test_the_two_counts_answer_different_questions(tmp_path):
    db = _two_scans(tmp_path)
    path = str(tmp_path / "scan_duplicates.csv")
    _decisions(path, [_row(ps.STATUS_CONNECT)])
    conn = connect(db)
    assert rr.counts(conn) == {"readings": 112, "writs": 112,
                               "second_readings": 0}
    conn.close()
    rr.main([db, "--decisions", path, "--quiet"])
    conn = connect(db)
    # 112 readings of 60 writs: 52 of them were read twice. Neither number is
    # wrong, and the corpus still holds every row it did before.
    assert rr.counts(conn) == {"readings": 112, "writs": 60,
                               "second_readings": 52}
    assert rr.counts(conn, "ia")["readings"] == 112
    assert rr.counts(conn, "ref") == {"readings": 0, "writs": 0,
                                      "second_readings": 0}
    conn.close()


def test_running_it_twice_marks_the_same_writs_once(tmp_path):
    db = _two_scans(tmp_path)
    path = str(tmp_path / "scan_duplicates.csv")
    _decisions(path, [_row(ps.STATUS_CONNECT)])
    rr.main([db, "--decisions", path, "--quiet"])
    conn = connect(db)
    once = _marks(conn)
    conn.close()
    rr.main([db, "--decisions", path, "--quiet"])
    conn = connect(db)
    assert [tuple(r) for r in _marks(conn)] == [tuple(r) for r in once]
    assert _entries(conn) == 112
    conn.close()


def test_a_dry_run_writes_nothing(tmp_path):
    db = _two_scans(tmp_path)
    path = str(tmp_path / "scan_duplicates.csv")
    _decisions(path, [_row(ps.STATUS_CONNECT)])
    assert rr.main([db, "--decisions", path, "--dry-run", "--quiet"]) == 0
    conn = connect(db)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("SELECT COUNT(*) FROM entry_rereadings").fetchone()
    assert _entries(conn) == 112
    conn.close()


def test_a_scan_the_corpus_no_longer_holds_is_refused_not_guessed(tmp_path):
    db = _two_scans(tmp_path)
    path = str(tmp_path / "scan_duplicates.csv")
    row = _row(ps.STATUS_CONNECT)
    row["over"] = "patent/ia_scan_gone"
    _decisions(path, [row])
    assert rr.main([db, "--decisions", path, "--quiet"]) == 0
    conn = connect(db)
    assert _marks(conn) == []
    assert _entries(conn) == 112
    conn.close()
