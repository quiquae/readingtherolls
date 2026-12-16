"""The third slice is the default: a bare `--apply` writes the stated rows.

`etl.rollheadingyears`' third slice was built opt-in on 2026-12-10
(`survey(stated=True)`, `--stated`, a report) and written on 2026-12-11. The
roll heading gate (`etl.verify.check_every_year_a_roll_heading_gives_still_
holds`) names `python3 -m etl.rollheadingyears <db> --apply` as its remedy
when a written row loses its year: so the default survey must propose every
cell the ledger holds, the third slice's 468 among them, or the remedy would
leave the gate red. `--stated` is gone; `--without-stated` measures the
earlier slices alone and is a report (exit 2 beside any write).
"""
from __future__ import annotations

import filecmp

import pytest

from etl import rollheadingyears as rhy
from etl.tests.test_the_roll_heading_years import _by, _cells
from etl.tests.test_the_stated_year_the_heading_refutes import (STATED,
                                                                 _stated,
                                                                 _volume)

ROW = ("SELECT entry_date, year, month, regnal_year, date_confidence"
       " FROM entries WHERE id = 2")
WRITTEN = ("1215-06-15", 1215, 6, 17, "inferred")
BEFORE = (None, None, None, 1, "uncertain")


def _db(tmp_path):
    conn = _volume(tmp_path, _stated())
    conn.close()
    return str(tmp_path / "c.db")


def _row(db):
    import sqlite3
    conn = sqlite3.connect(db)
    try:
        return tuple(conn.execute(ROW).fetchone())
    finally:
        conn.close()


def test_the_default_survey_asks_a_stated_year(tmp_path):
    got = rhy.survey(_volume(tmp_path, _stated()))
    assert _by(got)[STATED] == rhy.STATED_DATED
    assert _cells(got, STATED) == {"regnal_year": "17",
                                   "entry_date": "1215-06-15",
                                   "year": "1215", "month": "6",
                                   "date_confidence": "inferred"}


def test_without_stated_the_survey_is_the_earlier_slices(tmp_path):
    got = rhy.survey(_volume(tmp_path, _stated()), stated=False)
    assert _by(got)[STATED] == rhy.UNDATED and not got["cells"]


def test_a_bare_apply_writes_the_stated_row(tmp_path):
    db = _db(tmp_path)
    ledger = str(tmp_path / "l.csv")
    assert rhy.main([db, "--apply", "--ledger", ledger]) == 0
    assert _row(db) == WRITTEN


def test_the_gates_remedy_puts_back_every_written_cell(tmp_path, capsys):
    """Written, reverted, then the gate's remedy (a bare `--apply`): the
    corpus and the ledger are what the first write left, byte for byte."""
    db = _db(tmp_path)
    ledger = str(tmp_path / "l.csv")
    first = str(tmp_path / "first.csv")
    assert rhy.main([db, "--apply", "--ledger", ledger]) == 0
    import shutil
    shutil.copy(ledger, first)
    assert rhy.main([db, "--revert", "--ledger", ledger]) == 0
    assert _row(db) == BEFORE
    assert rhy.main([db, "--apply", "--ledger", ledger]) == 0
    assert _row(db) == WRITTEN
    assert filecmp.cmp(ledger, first, shallow=False)


def test_a_second_apply_writes_nothing(tmp_path, capsys):
    db = _db(tmp_path)
    ledger = str(tmp_path / "l.csv")
    assert rhy.main([db, "--apply", "--ledger", ledger]) == 0
    capsys.readouterr()
    assert rhy.main([db, "--apply", "--ledger", ledger]) == 0
    assert "wrote 0 cells" in capsys.readouterr().out


def test_stated_is_no_flag_any_more(tmp_path):
    with pytest.raises(SystemExit) as e:
        rhy.main([_db(tmp_path), "--stated"])
    assert e.value.code == 2


def test_without_stated_is_a_report_only(tmp_path, capsys):
    db = _db(tmp_path)
    assert rhy.main([db, "--without-stated"]) == 0
    out = capsys.readouterr().out
    assert rhy.STATED_DATED not in out and "cells: 0 over 0 rows" in out
    for mode in ("--apply", "--write-ledger", "--revert"):
        assert rhy.main([db, "--without-stated", mode,
                         "--ledger", str(tmp_path / "l.csv")]) == 2
    assert not (tmp_path / "l.csv").exists()
    assert _row(db) == BEFORE


def test_without_stated_never_reverts_a_written_ledger(tmp_path):
    """Refused before the ledger is read: a written row stays written."""
    db = _db(tmp_path)
    ledger = str(tmp_path / "l.csv")
    assert rhy.main([db, "--apply", "--ledger", ledger]) == 0
    assert rhy.main([db, "--without-stated", "--revert",
                     "--ledger", ledger]) == 2
    assert _row(db) == WRITTEN
