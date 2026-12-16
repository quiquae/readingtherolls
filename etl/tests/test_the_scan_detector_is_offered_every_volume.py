"""A duplicate-scan detector that has never seen a volume cannot mark it.

On 11 October 2026 three scans of one papal book were each counted in
full while a fourth scan of the SAME series was collapsed at 77.7%. That
read as a detector misjudging near-identical evidence. It was not: the
three had never been compared with anything, because
`data/aalt/scan_duplicates.csv` -- the list of volume pairs
`etl.aalt.pickscan` nominates and `etl.aalt.rereadings` works from --
named 121 of 183 volumes. 62 volumes and 173,630 entries, 29.7% of the
corpus, had never been examined; charter and liberate had never been
looked at once.

Both directions are pinned. A check that can only ever fail is not a
check, and this one must go green the moment pickscan is re-run.
"""
from __future__ import annotations

import sqlite3

from etl.verify import (Checks, FAIL, PASS, WARN,
                        check_every_volume_was_offered_to_the_scan_detector)


def _corpus(codes):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY,"
               " volume_code TEXT)")
    for c in codes:
        db.execute("INSERT INTO volumes (volume_code) VALUES (?)", (c,))
    db.commit()
    return db


def _csv(tmp_path, idents):
    f = tmp_path / "scan_duplicates.csv"
    f.write_text("roll,volume,identifier,status\n" + "".join(
        f"x,x,{i},proposed\n" for i in idents))
    return f


def _run(db, nominations):
    ck = Checks()
    check_every_volume_was_offered_to_the_scan_detector(
        db, ck, nominations=nominations)
    return ck.results


def test_a_volume_the_detector_never_saw_fails(tmp_path):
    db = _corpus(["papal/a", "papal/b", "papal/c"])
    res = _run(db, _csv(tmp_path, ["papal/a"]))
    assert res and res[0][0] == FAIL
    assert "2 of 3" in res[0][2]


def test_full_coverage_passes(tmp_path):
    """THE LOAD-BEARING DIRECTION. Re-running pickscan must be able to
    clear this, or it is a permanent red line and nobody will read it."""
    db = _corpus(["papal/a", "papal/b"])
    res = _run(db, _csv(tmp_path, ["papal/a", "papal/b"]))
    assert res and res[0][0] == PASS
    assert "all 2 volumes" in res[0][2]


def test_the_failure_names_every_affected_series(tmp_path):
    """Seven series were affected and a reader of the line needs to know
    which, not just how many."""
    db = _corpus(["papal/a", "charter/b", "liberate/c", "close/d"])
    res = _run(db, _csv(tmp_path, ["close/d"]))
    detail = res[0][2]
    for roll in ("papal", "charter", "liberate"):
        assert roll in detail
    assert "close" not in detail.split("—")[0]


def test_the_failure_names_its_repair(tmp_path):
    db = _corpus(["papal/a"])
    res = _run(db, _csv(tmp_path, []))
    assert "pickscan" in res[0][2]


def test_a_missing_nominations_file_warns_rather_than_passing(tmp_path):
    """Absent evidence is not a clean bill of health. If the file is gone
    the check must say it cannot judge, never PASS."""
    db = _corpus(["papal/a"])
    res = _run(db, tmp_path / "not-here.csv")
    assert res and res[0][0] == WARN


def test_a_corpus_with_no_volumes_warns_rather_than_passing(tmp_path):
    """Zero missing out of zero volumes is the shape this repository has
    shipped before as a pass over nothing."""
    db = _corpus([])
    res = _run(db, _csv(tmp_path, ["papal/a"]))
    assert res and res[0][0] == WARN
