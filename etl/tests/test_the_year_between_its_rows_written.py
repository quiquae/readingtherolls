"""The regnal year `etl.regnalbetween` writes for a row with no date, from
the rows printed either side of it: marked 2, hidden from every pass that
reads the column as a witness, written only where rows dated in full on both
sides vouch for the year, and put back by --revert."""
import csv
import sqlite3

import pytest

from etl import regnalbetween as rb
from etl import regnalfromdate as rfd
from etl import verify
from etl.tests.test_the_rows_between_two_years import _corpus, _row


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "between.csv"
    monkeypatch.setattr(rb, "LEDGER", str(path))
    return path


def _rows(conn):
    return {slug: (year, mark) for slug, year, mark in conn.execute(
        "SELECT slug, regnal_year, regnal_year_from_date FROM entries")}


def _apply(path, ledger):
    return rb.main([str(path), "--apply", "--ledger", str(ledger)])


def _two_dated_rows_of_6(ser="close", extra=()):
    return [_row("a", 1, "1222-02-01", 6, ser=ser), _row("x", 2, ser=ser),
            _row("y", 3, ser=ser), *extra,
            _row("b", 9, "1222-03-01", 6, ser=ser)]


def test_the_stated_year_hides_the_between_mark(tmp_path):
    conn = _corpus(tmp_path / "c.db", [_row("x", 1, None, 6, counted=2)])
    sql = rfd.stated_regnal_sql(conn, "e")
    assert conn.execute(f"SELECT {sql} FROM entries e").fetchone()[0] is None


def test_apply_writes_the_year_and_the_mark(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    assert _apply(path, ledger) == 0
    got = _rows(sqlite3.connect(path))
    assert got["x"] == (6, 2) and got["y"] == (6, 2)
    assert got["a"] == (6, None)
    rows = list(csv.DictReader(open(ledger)))
    assert {(r["slug"], r["column"], r["old"], r["new"]) for r in rows} == {
        ("x", "regnal_year", "", "6"), ("x", "regnal_year_from_date", "", "2"),
        ("y", "regnal_year", "", "6"), ("y", "regnal_year_from_date", "", "2")}


def test_a_second_apply_writes_nothing_and_keeps_the_ledger(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    _apply(path, ledger)
    before = ledger.read_bytes()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    assert rb.proposals(rb.survey(conn)) == []
    conn.close()
    assert _apply(path, ledger) == 0
    assert ledger.read_bytes() == before


def test_revert_puts_both_cells_back(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    _apply(path, ledger)
    assert rb.main([str(path), "--revert", "--ledger", str(ledger)]) == 0
    got = _rows(sqlite3.connect(path))
    assert got["x"] == (None, None) and got["y"] == (None, None)


@pytest.mark.parametrize("ser", ["ipm", "papal"])
def test_papal_is_never_written_and_ipm_not_without_its_volumes_order(tmp_path, ledger, ser):
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6(ser=ser)).close()
    assert _apply(path, ledger) == 0
    got = _rows(sqlite3.connect(path))
    assert got["x"] == (None, None)


def test_a_written_row_brackets_nothing(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    _apply(path, ledger)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    rows = {r["slug"]: r for r in rb.survey(conn)["rows"]}
    assert (rows["y"]["left"], rows["y"]["right"]) == ("a", "b")


def test_a_bracket_with_no_date_is_no_witness(tmp_path, ledger):
    # the Excerpta e Rotulis Finium: two rows read "1" with no date
    path = tmp_path / "c.db"
    _corpus(path, [_row("a", 1, None, 1), _row("x", 2),
                   _row("b", 3, None, 1)]).close()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    got = rb.survey(conn)
    assert got["classes"] == {rb.BETWEEN: 1}
    assert rb.refusal(got["rows"][0]) == rb.NOT_DATED
    assert rb.proposals(got) == []


def test_a_row_dated_between_in_another_year_refuses(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, [_row("a", 1, None, 1), _row("c", 2, "1219-01-06", 3,
                                               counted=1),
                   _row("x", 3), _row("b", 4, None, 1)]).close()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    row = rb.survey(conn)["rows"][0]
    assert rb.refusal(row) == rb.COUNTED_AGAINST


def test_an_uncertain_date_vouches_for_nothing(tmp_path, ledger):
    path = tmp_path / "c.db"
    conn = _corpus(path, _two_dated_rows_of_6())
    conn.execute("UPDATE entries SET date_confidence = 'uncertain'"
                 " WHERE slug = 'b'")
    conn.commit()
    row = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert rb.refusal(row) == rb.NOT_DATED


def test_a_row_carrying_another_year_between_the_dated_rows_refuses(tmp_path):
    # a stated 9 between two rows dated in 6: the run is not one year
    path = tmp_path / "c.db"
    conn = _corpus(path, [_row("a", 1, "1222-02-01", 6), _row("x", 2),
                          _row("s", 3, None, 6), _row("m", 4, None, 9),
                          _row("t", 5, None, 6), _row("b", 6, "1222-03-01", 6)])
    row = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert row["regnal_year"] == 6 and rb.refusal(row) == rb.NOT_DATED


def test_a_long_run_is_left(tmp_path, ledger, monkeypatch):
    monkeypatch.setattr(rb, "MAX_RUN", 1)
    conn = _corpus(tmp_path / "c.db", _two_dated_rows_of_6())
    rows = rb.survey(conn)["rows"]
    assert {rb.refusal(r) for r in rows} == {rb.LONG_RUN}


def test_a_row_dated_since_is_stale_and_the_gate_fails(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    _apply(path, ledger)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    ck = verify.Checks()
    verify.check_every_regnal_year_between_its_rows_still_stands(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    conn.execute("UPDATE entries SET entry_date = '1222-02-10'"
                 " WHERE slug = 'x'")
    conn.commit()
    assert [s for s, _h, _n in rb.stale(conn)] == ["x"]
    ck = verify.Checks()
    verify.check_every_regnal_year_between_its_rows_still_stands(conn, ck)
    assert ck.results[-1][0] == verify.FAIL


def test_a_neighbour_moved_is_stale(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    _apply(path, ledger)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("UPDATE entries SET entry_date = '1222-11-01',"
                 " regnal_year = 7 WHERE slug = 'b'")
    conn.commit()
    assert {s for s, _h, _n in rb.stale(conn)} == {"x", "y"}


def test_the_gate_passes_with_no_ledger(tmp_path, ledger):
    conn = _corpus(tmp_path / "c.db", _two_dated_rows_of_6())
    ck = verify.Checks()
    verify.check_every_regnal_year_between_its_rows_still_stands(conn, ck)
    assert ck.results[-1][0] == verify.PASS


def test_the_count_from_the_date_never_writes_over_it(tmp_path, ledger):
    # a written row dated since: etl.regnalfromdate leaves it by name
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    _apply(path, ledger)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        ALTER TABLE entries ADD COLUMN entry_text TEXT;
        ALTER TABLE entries ADD COLUMN raw_date_text TEXT;
        UPDATE entries SET entry_date = '1222-02-10' WHERE slug = 'x';""")
    got = rfd.survey(conn)
    assert got["classes"][rfd.BETWEEN_HELD] == 2     # x, dated since, and y
    assert not any(c["slug"] == "x" for c in got["cells"])


def test_a_counted_year_inside_the_stated_bracket_refuses_alone(tmp_path):
    # e, dated in 6, is x's nearest dated row, so the dated rows vouch; but c,
    # between the same two stated rows, counts 7 from its own date
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6),
        _row("c", 2, "1222-11-05", 7, counted=1),
        _row("e", 3, "1222-02-12", 6, counted=1), _row("x", 4),
        _row("b", 5, "1222-03-01", 6)])
    row = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert row["dated"] is True
    assert rb.refusal(row) == rb.COUNTED_AGAINST


def test_a_written_row_vouches_for_nothing_even_dated_since(tmp_path):
    # x holds a year this pass wrote, and a date given since: it is no dated
    # bracket for y, whose left side then has no row dated in full
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, None, 6), _row("x", 2, "1222-02-10", 6, counted=2),
        _row("y", 3), _row("b", 4, "1222-03-01", 6)])
    row = {r["slug"]: r for r in rb.survey(conn)["rows"]}["y"]
    assert row["regnal_year"] == 6
    assert rb.refusal(row) == rb.NOT_DATED


def test_the_dated_row_on_the_right_must_name_the_year_too(tmp_path):
    # the review's RLC I case, -02910 to -02916: the left dated row names 13
    # John, the right 14; the stated rows carry 13 from an old head
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("x", 2), _row("b", 3, None, 6),
        _row("c", 4, "1222-11-05", 7)])
    row = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert row["regnal_year"] == 6
    assert rb.refusal(row) == rb.NOT_DATED


def test_a_run_whose_year_moved_whole_is_stale(tmp_path, ledger):
    # a head repair moves both brackets and the dated rows: x is still
    # writable, but in another year than the one it holds
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    _apply(path, ledger)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("UPDATE entries SET regnal_year = 7, entry_date ="
                 " CASE slug WHEN 'a' THEN '1222-11-05' ELSE '1222-12-01' END"
                 " WHERE slug IN ('a', 'b')")
    conn.commit()
    assert sorted(rb.stale(conn)) == [("x", 6, 7), ("y", 6, 7)]


def test_the_gate_on_a_corpus_with_no_mark_column(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _two_dated_rows_of_6()).close()
    _apply(path, ledger)
    other = tmp_path / "other.db"
    conn = sqlite3.connect(other)
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT)")
    conn.commit()
    ck = verify.Checks()
    verify.check_every_regnal_year_between_its_rows_still_stands(conn, ck)
    assert ck.results[-1][0] == verify.PASS          # none of its rows here
    conn.execute("INSERT INTO entries (slug) VALUES ('x')")
    conn.commit()
    ck = verify.Checks()
    verify.check_every_regnal_year_between_its_rows_still_stands(conn, ck)
    assert ck.results[-1][0] == verify.FAIL          # x is here, unmarked

