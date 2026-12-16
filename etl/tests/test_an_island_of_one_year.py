"""An island of one year (`etl.regnalbetween.island_year`, 2026-12-01): a
run of rows stated AND dated in year n between rows dated in one other year
m, every day of the run fitting m between them, is one misread head read
twice. Excerpta e Rotulis Finium vol. 2's pages 71-73 held 37 Henry III and
1253 between rows of 24 January and 17 March 1250 under heads printing 34
Henry III, A.D. 1250, and the between pass wrote 37 into three rows there.
The default since those rows were put back (`survey(islands=False)` measures
what it refuses; `--islands` names the rows, a report)."""
import pytest

from etl import refile
from etl import regnalbetween as rb
from etl.tests.test_the_rows_between_two_years import _corpus, _row


@pytest.fixture(autouse=True)
def small_volumes(monkeypatch):
    monkeypatch.setattr(rb, "MIN_VOLUME_JUDGED", 0)
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())


# Henry III's year 6 runs 28 October 1221 to 27 October 1222, year 9 from
# 28 October 1224. The run "a" to "b" is stated and dated 9 (1225) between
# rows dated 6 (1222) whose dates bracket the run's days placed in 6.
def _island(b_date="1225-02-18", o2=("1222-03-17", 6), o1=True):
    rows = []
    if o1:
        rows.append(_row("o1", 1, "1222-01-24", 6))
    rows += [_row("a", 2, "1225-01-26", 9), _row("s", 3, None, 9),
             _row("x", 4), _row("t", 5, None, 9), _row("b", 6, b_date, 9),
             _row("o2", 7, o2[0], o2[1])]
    return rows


def _rows(conn, islands=True):
    return {r["slug"]: r for r in rb.survey(conn, islands=islands)["rows"]}


def test_a_run_of_one_year_inside_another_is_an_island(tmp_path):
    conn = _corpus(tmp_path / "c.db", _island())
    row = _rows(conn)["x"]
    assert row["regnal_year"] == 9 and row["dated"]
    assert row["island"] == 6
    assert rb.refusal(row) == rb.ISLAND
    assert rb.proposals(rb.survey(conn, islands=True)) == []


def test_the_guard_is_the_default(tmp_path):
    # the default survey, which `--apply`, `stale` and the between gate ask,
    # asks it: the 7 written rows it refuses went back through a cut ledger
    # with this default, so a re-apply cannot write them again
    conn = _corpus(tmp_path / "c.db", _island())
    row = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert row["island"] == 6 and rb.refusal(row) == rb.ISLAND
    assert rb.proposals(rb.survey(conn)) == []


def test_without_the_guard_the_island_is_a_proposal(tmp_path):
    # `survey(islands=False)` is the measurement the guard was built from:
    # the row is no island to it, and the bracket alone writes it
    conn = _corpus(tmp_path / "c.db", _island())
    row = _rows(conn, islands=False)["x"]
    assert "island" not in row and rb.refusal(row) is None
    assert {c["slug"] for c in rb.proposals(rb.survey(conn, islands=False))} \
        == {"x"}


def test_a_written_island_row_is_stale_under_the_default(tmp_path):
    # written before the guard (mark 2, the year the bracket gave), a row
    # the default survey now refuses is named by `stale`, so the between
    # gate fails until it goes back through its cut ledger
    rows = _island()
    conn = _corpus(tmp_path / "c.db", rows)
    conn.execute(f"UPDATE entries SET regnal_year = 9, {rb.rfd.FLAG} = ?"
                 " WHERE slug = 'x'", (rb.MARK,))
    conn.commit()
    assert rb.stale(conn) == [("x", 9, None)]


def test_a_day_of_the_run_outside_the_other_year_is_no_island(tmp_path):
    # 18 August placed in year 6 is 18 August 1222, after 17 March 1222
    conn = _corpus(tmp_path / "c.db", _island(b_date="1225-08-18"))
    row = _rows(conn)["x"]
    assert row["island"] is None and rb.refusal(row) is None


def test_outer_rows_of_two_other_years_are_an_edge_not_an_island(tmp_path):
    # the normal shape: year 9 between 8 and 10
    conn = _corpus(tmp_path / "c.db", _island(o2=("1225-11-17", 10)))
    row = _rows(conn)["x"]
    assert row["island"] is None and rb.refusal(row) is None


def test_a_run_reaching_the_volume_edge_is_no_island(tmp_path):
    conn = _corpus(tmp_path / "c.db", _island(o1=False))
    assert _rows(conn)["x"]["island"] is None


def test_the_run_is_walked_past_every_row_dated_in_its_year(tmp_path):
    # a second row dated 9 beyond "b" keeps the island; its day (1 March)
    # placed in 6 is 1 March 1222, inside the outer rows too
    rows = _island()
    rows.insert(6, _row("c", 6.5, "1225-03-01", 9))
    conn = _corpus(tmp_path / "c.db", rows)
    assert _rows(conn)["x"]["island"] == 6


def test_a_day_of_the_walked_run_outside_the_other_year_breaks_it(tmp_path):
    # the same walk past "b", to a row whose day (1 September), placed in 6,
    # falls after the outer row of 17 March 1222
    rows = _island()
    rows.insert(6, _row("c", 6.5, "1225-09-01", 9))
    conn = _corpus(tmp_path / "c.db", rows)
    assert _rows(conn)["x"]["island"] is None


def test_an_outer_row_of_another_king_is_no_island(tmp_path):
    # Edward I's year 6 (from 20 November 1277), the other year's number
    conn = _corpus(tmp_path / "c.db",
                   _island()[:-1] + [_row("o2", 7, "1278-03-17", 6,
                                          king="edw1")])
    assert _rows(conn)["x"]["island"] is None


def test_the_dated_path_asks_it_too(tmp_path):
    # no row states a year (the run's years are counted from their dates):
    # the dated path finds 9 from "a" and "b", and the island refuses it
    conn = _corpus(tmp_path / "c.db", [
        _row("o1", 1, "1222-01-24", 6, counted=1),
        _row("a", 2, "1225-01-26", 9, counted=1), _row("x", 3),
        _row("b", 4, "1225-02-18", 9, counted=1),
        _row("o2", 5, "1222-03-17", 6, counted=1)])
    row = _rows(conn)["x"]
    assert row["by"] == rb.DATED and row["island"] == 6
    assert rb.refusal(row) == rb.ISLAND


def test_the_report_names_the_rows_and_writes_nothing(tmp_path, capsys):
    path = tmp_path / "c.db"
    _corpus(path, _island()).close()
    assert rb.main([str(path), "--islands"]) == 0
    out = capsys.readouterr().out
    assert "1 rows between rows of one year sit in an island" in out
    assert "x  hen3 9, its run inside 6" in out
    assert rb.main([str(path), "--islands", "--apply"]) == 2
