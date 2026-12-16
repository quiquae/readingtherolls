"""A row with no date and no regnal year, between two rows stating one year of
its king: what `etl.regnalbetween` reads, and that it writes nothing."""
import os
import sqlite3
import subprocess
import sys

import pytest

from etl import regnalbetween as rb

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _corpus(path, rows):
    """rows: (slug, volume, king, series, order, date, regnal, counted)."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          volume_id INTEGER, monarch_id INTEGER, roll_type_id INTEGER,
          entry_order INTEGER, entry_date TEXT, regnal_year INTEGER,
          regnal_year_from_date INTEGER, is_canonical INTEGER DEFAULT 1,
          date_confidence TEXT);
        INSERT INTO monarchs VALUES (1, 'hen3'), (2, 'edw1');
        INSERT INTO roll_types VALUES (1, 'close'), (2, 'papal'), (3, 'ipm');
    """)
    kings = {"hen3": 1, "edw1": 2}
    series = {"close": 1, "papal": 2, "ipm": 3}
    for slug, vol, king, ser, order, date, regnal, counted in rows:
        conn.execute(
            "INSERT INTO entries (slug, volume_id, monarch_id, roll_type_id,"
            " entry_order, entry_date, regnal_year, regnal_year_from_date)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (slug, vol, kings[king], series[ser], order, date, regnal, counted))
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _row(slug, order, date=None, regnal=None, counted=None, vol=1,
         king="hen3", ser="close"):
    return (slug, vol, king, ser, order, date, regnal, counted)


def _by_slug(got):
    return {r["slug"]: r for r in got["rows"]}


def test_a_row_between_two_rows_of_one_year_is_that_year(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("x", 2), _row("y", 3),
        _row("b", 4, "1222-03-01", 6)])
    got = rb.survey(conn)
    assert got["classes"][rb.BETWEEN] == 2
    assert _by_slug(got)["x"]["regnal_year"] == 6
    assert _by_slug(got)["x"]["left"] == "a"
    assert _by_slug(got)["x"]["right"] == "b"
    assert _by_slug(got)["y"]["run"] == 2


def test_two_years_either_side_say_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-10-20", 6), _row("x", 2),
        _row("b", 3, "1222-11-01", 7)])
    got = rb.survey(conn)
    assert got["classes"] == {rb.SPLIT: 1}
    assert got["rows"] == []


def test_a_counted_year_is_not_a_statement(tmp_path):
    # the neighbours' years were counted from their dates: no witness
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6, counted=1), _row("x", 2),
        _row("b", 3, "1222-03-01", 6, counted=1)])
    got = rb.survey(conn)
    assert got["classes"] == {rb.ONE_SIDE: 1}


def test_the_nearest_statement_is_taken_past_counted_rows(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("c", 2, "1222-02-02", 6, counted=1),
        _row("x", 3), _row("b", 4, "1222-03-01", 7)])
    assert rb.survey(conn)["classes"] == {rb.SPLIT: 1}


def test_a_dated_row_or_a_row_with_a_year_is_not_asked(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("d", 2, "1222-02-05"),
        _row("r", 3, None, 88), _row("b", 4, "1222-03-01", 6)])
    assert rb.survey(conn)["seen"] == 0


def test_a_papal_letter_is_neither_asked_nor_a_witness(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("p", 2, ser="papal"),
        _row("q", 3, "1222-02-03", 6, ser="papal"), _row("x", 4),
        _row("b", 5, "1222-03-01", 6)])
    got = rb.survey(conn)
    assert got["seen"] == 1
    assert _by_slug(got)["x"]["run"] == 1     # the papal rows are not counted


def test_another_volume_never_brackets(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("x", 2),
        _row("b", 1, "1222-03-01", 6, vol=2)])
    assert rb.survey(conn)["classes"] == {rb.ONE_SIDE: 1}


def test_a_row_filed_under_another_king_is_left(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1272-02-01", 56), _row("x", 2, king="edw1"),
        _row("b", 3, "1272-03-01", 56)])
    assert rb.survey(conn)["classes"] == {rb.OTHER_KING: 1}


def test_two_kings_either_side_say_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1272-02-01", 1), _row("x", 2),
        _row("b", 3, "1274-03-01", 1, king="edw1")])
    assert rb.survey(conn)["classes"] == {rb.SPLIT: 1}


def test_a_number_the_reign_never_had_is_no_year(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1253-09-01", 88), _row("x", 2),
        _row("b", 3, "1253-10-01", 88)])
    got = rb.survey(conn)
    assert got["classes"] == {rb.IMPOSSIBLE: 1}
    assert got["rows"] == []


def test_the_calibration_counts_a_row_its_bracket_contradicts(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("m", 2, "1222-02-02", 9),
        _row("b", 3, "1222-03-01", 6)])
    cal = rb.calibrate(conn, gaps=(1, 2))
    assert cal[1]["disagree"] == 1          # m: its own 9 inside a 6...6
    assert cal[1]["none"] == 2              # a and b have one side only
    assert cal[1]["series"][("close", False)] == 1
    assert cal[2] == {"agree": 0, "disagree": 0, "split": 0, "none": 3,
                      "series": cal[2]["series"]}


def test_the_calibration_takes_the_bracket_g_rows_away(tmp_path):
    rows = [_row(f"r{i}", i, "1222-02-01", 6) for i in range(1, 8)]
    rows[3] = _row("r4", 4, "1222-02-01", 9)        # a misread in the middle
    conn = _corpus(tmp_path / "c.db", rows)
    cal = rb.calibrate(conn, gaps=(1, 3))
    assert cal[1]["agree"] == 2 and cal[1]["disagree"] == 1   # r2, r6; r4
    assert cal[1]["split"] == 2       # r3 and r5 have the 9 on one side
    assert cal[1]["none"] == 2        # r1 and r7
    assert cal[3]["agree"] == 0 and cal[3]["disagree"] == 1


def test_the_report_writes_nothing(tmp_path):
    path = tmp_path / "c.db"
    _corpus(path, [_row("a", 1, "1222-02-01", 6), _row("x", 2),
                   _row("b", 3, "1222-03-01", 6)]).close()
    before = path.read_bytes()
    assert rb.main([str(path), "--calibrate"]) == 0
    assert path.read_bytes() == before


def test_help_opens_no_corpus(tmp_path):
    out = subprocess.run([sys.executable, "-m", "etl.regnalbetween", "--help"],
                         cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0
    assert "usage: etl.regnalbetween" in out.stdout


def test_an_empty_corpus_says_so(tmp_path):
    path = tmp_path / "c.db"
    _corpus(path, []).close()
    assert rb.main([str(path)]) == 2


@pytest.mark.parametrize("n,band", [(1, "1"), (2, "2-5"), (5, "2-5"),
                                    (6, "6-20"), (20, "6-20"), (21, "21-100"),
                                    (100, "21-100"), (101, "over 100")])
def test_the_run_bands(n, band):
    assert rb.run_band(n) == band
