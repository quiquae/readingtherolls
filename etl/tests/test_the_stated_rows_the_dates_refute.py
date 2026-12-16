"""Where the rows either side STATE one regnal year and the rows counted from
their own dates between them name another, the stated rows are refuted, and
the row takes the year its rows dated in full either side give, under every
guard of the dated path (`etl.regnalbetween`, 2026-12-07: Rotuli Litterarum
Clausarum I's rows 884 and 885 read the next writ's "Rex Vic." as 6 among
rows dated in June 1205, 7 John)."""
import csv

import pytest

from etl import refile
from etl import regnalbetween as rb
from etl.tests.test_the_rows_between_two_years import _corpus, _row


@pytest.fixture(autouse=True)
def small_volumes(monkeypatch):
    # a fixture volume holds a handful of dated rows, not 100
    monkeypatch.setattr(rb, "MIN_VOLUME_JUDGED", 0)
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())


def _refuted(extra_between=(), a="1222-02-01", b="1222-03-01"):
    """Stated 5 either side; two rows counted in 6 inside, x between them."""
    return [_row("s", 1, None, 5), _row("a", 2, a, 6, counted=1),
            _row("x", 3), *extra_between,
            _row("b", 9, b, 6, counted=1), _row("t", 10, None, 5)]


def _rows(conn, **kw):
    return {r["slug"]: r for r in rb.survey(conn, **kw)["rows"]}


def _texts(conn, texts):
    conn.execute("ALTER TABLE entries ADD COLUMN entry_text TEXT")
    for slug, t in texts.items():
        conn.execute("UPDATE entries SET entry_text = ? WHERE slug = ?",
                     (t, slug))
    conn.commit()


def test_refuted_stated_rows_give_way_to_the_dated_rows(tmp_path):
    conn = _corpus(tmp_path / "c.db", _refuted())
    got = rb.survey(conn)
    assert got["classes"][rb.BETWEEN] == 1
    row = _rows(conn)["x"]
    assert row["by"] == rb.DATED
    assert (row["regnal_year"], row["left"], row["right"]) == (6, "a", "b")
    assert row["refuted"] == ("s", "t", 5)
    # the run is the dated rows' (a to b: x alone), not the stated rows'
    assert row["run"] == 1
    assert rb.refusal(row) is None
    cells = rb.proposals(got)
    assert {(c["slug"], c["column"], c["new"]) for c in cells} == {
        ("x", "regnal_year", "6"),
        ("x", "regnal_year_from_date", str(rb.MARK))}
    why = cells[0]["why"]
    assert "(s and t) both state 5" in why
    assert "between them name another year" in why
    assert "disagree or one side states none" not in why


def test_without_the_fallback_the_row_is_left_as_before(tmp_path):
    conn = _corpus(tmp_path / "c.db", _refuted())
    row = _rows(conn, refuted=False)["x"]
    assert row["by"] == rb.STATED and row["regnal_year"] == 5
    assert row["against"] == [("hen3", 6)]
    assert rb.refusal(row) == rb.COUNTED_AGAINST
    assert rb.proposals(rb.survey(conn, refuted=False)) == []


def test_unrefuted_stated_rows_still_give_their_own_year(tmp_path):
    # the counted rows inside name the stated year: the stated path writes,
    # and nothing is asked of the dated rows
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 6), _row("a", 2, "1222-02-01", 6, counted=1),
        _row("x", 3), _row("b", 4, "1222-03-01", 6, counted=1),
        _row("t", 5, None, 6)])
    row = _rows(conn)["x"]
    assert row["by"] == rb.STATED and "refuted" not in row
    assert rb.refusal(row) is None


def test_dated_rows_naming_the_stated_year_leave_the_refusal(tmp_path):
    # a row counted in 7 out of order inside a run of 6: the nearest dated
    # rows name 6, the stated year, so nothing is refuted and the counted
    # row of 7 refuses x as before
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 6), _row("c", 2, "1222-11-05", 7, counted=1),
        _row("a", 3, "1222-02-12", 6, counted=1), _row("x", 4),
        _row("b", 5, "1222-03-01", 6, counted=1), _row("t", 6, None, 6)])
    row = _rows(conn)["x"]
    assert "refuted" not in row and row["by"] == rb.STATED
    assert rb.refusal(row) == rb.COUNTED_AGAINST


def test_a_row_of_another_year_between_the_dated_rows_gives_nothing(
        tmp_path):
    # a row counted in 7 with no full day between a and b (it carries a
    # year and is dated in none): the dated bracket is not one year. A
    # STATED 7 there would split the stated bracket instead.
    conn = _corpus(tmp_path / "c.db",
                   _refuted((_row("m", 4, "1222-11", 7, counted=1),)))
    row = _rows(conn)["x"]
    assert "refuted" not in row
    assert rb.refusal(row) == rb.COUNTED_AGAINST


def test_dated_rows_of_two_years_give_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 5), _row("a", 2, "1222-02-01", 6, counted=1),
        _row("x", 3), _row("b", 4, "1222-11-01", 7, counted=1),
        _row("t", 5, None, 5)])
    row = _rows(conn)["x"]
    assert "refuted" not in row and rb.refusal(row) == rb.COUNTED_AGAINST


def test_a_page_head_of_another_year_refuses_it(tmp_path):
    conn = _corpus(tmp_path / "c.db", _refuted())
    _texts(conn, {"x": "Mandatum est. 25° Hen. III. A.D. 1241. Memb. 5."})
    row = _rows(conn)["x"]
    assert row["refuted"] and row["heads"] == [1241]
    assert rb.refusal(row) == rb.HEAD_OUTSIDE


def test_dated_rows_out_of_date_order_refuse_it(tmp_path):
    conn = _corpus(tmp_path / "c.db",
                   _refuted(a="1222-03-01", b="1222-02-01"))
    row = _rows(conn)["x"]
    assert row["refuted"] and rb.refusal(row) == rb.DATED_OUT_OF_ORDER


def test_a_volume_whose_dated_rows_do_not_keep_order_refuses_it(
        tmp_path, monkeypatch):
    monkeypatch.setattr(rb, "MIN_VOLUME_JUDGED", 100)
    conn = _corpus(tmp_path / "c.db", _refuted())
    row = _rows(conn)["x"]
    assert rb.refusal(row).startswith(rb.VOLUME_OUT_OF_ORDER)
    assert rb.proposals(rb.survey(conn)) == []


def test_another_ledger_holding_its_year_refuses_it(tmp_path, monkeypatch):
    held = tmp_path / "later.csv"
    with open(held, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["table", "row_id", "slug", "column", "old", "new",
                    "status"])
        w.writerow(["entries", "3", "x", "regnal_year", "6", "", "acted"])
    monkeypatch.setattr(refile, "LATER_LEDGERS", (str(held),))
    conn = _corpus(tmp_path / "c.db", _refuted())
    assert rb.refusal(_rows(conn)["x"]) == rb.HELD_ELSEWHERE


def test_a_written_row_stands_under_the_default_survey(tmp_path):
    conn = _corpus(tmp_path / "c.db", _refuted())
    ledger = str(tmp_path / "ledger.csv")
    cells = rb.proposals(rb.survey(conn))
    assert rb.apply(conn, cells, ledger) == 2
    x = conn.execute("SELECT regnal_year, regnal_year_from_date FROM entries"
                     " WHERE slug = 'x'").fetchone()
    assert tuple(x) == (6, rb.MARK)
    assert rb.stale(conn) == []
    assert rb.proposals(rb.survey(conn)) == []          # again: nothing
    # without the fallback the written year is no longer given: stale
    assert rb.stale(conn, rb.survey(conn, refuted=False)) == [("x", 6, None)]
    rb.revert(conn, ledger)
    x = conn.execute("SELECT regnal_year, regnal_year_from_date FROM entries"
                     " WHERE slug = 'x'").fetchone()
    assert tuple(x) == (None, None)


def test_a_row_held_by_name_is_held_on_this_path_too(tmp_path):
    conn = _corpus(tmp_path / "c.db", _refuted())
    hold = tmp_path / "held.csv"
    hold.write_text("slug,status,decided_by,why\nx,proposed,a reader,read"
                    " on its scan\n", encoding="utf-8")
    got = rb.survey(conn, hold=str(hold))
    row = {r["slug"]: r for r in got["rows"]}["x"]
    assert row["refuted"] and rb.refusal(row) == rb.HELD_BY_NAME
    assert rb.proposals(got) == []


def test_the_heads_are_asked_of_the_year_written(tmp_path):
    # 6 Henry III spans 1221-22: a head of 1223 is a year either side of it,
    # and more than a year outside 5's 1220-21 (the stated rows' year)
    conn = _corpus(tmp_path / "c.db", _refuted())
    _texts(conn, {"x": "Mandatum est. A.D. 1223. Memb. 5."})
    row = _rows(conn)["x"]
    assert row["refuted"] and row["heads"] == []
    assert rb.refusal(row) is None


def test_the_own_day_is_asked_of_the_year_written(tmp_path):
    # its own day, 20 February, falls between a and b in 6 Henry III; placed
    # in 5 (the stated rows' year) it would fall a year before them
    conn = _corpus(tmp_path / "c.db", _refuted())
    conn.execute("ALTER TABLE entries ADD COLUMN raw_date_text TEXT")
    conn.execute("UPDATE entries SET raw_date_text = 'Feb. 20.'"
                 " WHERE slug = 'x'")
    conn.commit()
    row = _rows(conn)["x"]
    assert row["refuted"] and row["own_year"] is None
    assert rb.refusal(row) is None
    assert rb.own_day_year("hen3", 5, "Feb. 20.", "1222-02-01",
                           "1222-03-01") == 6
