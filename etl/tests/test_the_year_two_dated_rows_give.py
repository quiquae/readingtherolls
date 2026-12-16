"""The regnal year two rows dated in full give a row between them, where the
rows either side that STATE a year disagree or one side states none
(`etl.regnalbetween`, 2026-11-30): written as the stated bracket's years
are (marked 2), but only where the volume's own dated rows keep the book's
order, no page head printed between them names another year, and no other
pass's ledger holds the row's regnal year."""
import csv
import sqlite3

import pytest

from etl import refile
from etl import regnalbetween as rb
from etl.tests.test_the_rows_between_two_years import _corpus, _row


@pytest.fixture(autouse=True)
def small_volumes(monkeypatch):
    # a fixture volume holds a handful of dated rows, not 100
    monkeypatch.setattr(rb, "MIN_VOLUME_JUDGED", 0)
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())


def _split(extra_between=()):
    """Stated 5 and 7 either side; two rows dated in 6 (counted) inside."""
    return [_row("s", 1, None, 5), _row("a", 2, "1222-02-01", 6, counted=1),
            _row("x", 3), *extra_between,
            _row("b", 9, "1222-03-01", 6, counted=1), _row("t", 10, None, 7)]


def _rows(conn):
    return {r["slug"]: r for r in rb.survey(conn)["rows"]}


def _texts(conn, texts):
    conn.execute("ALTER TABLE entries ADD COLUMN entry_text TEXT")
    for slug, t in texts.items():
        conn.execute("UPDATE entries SET entry_text = ? WHERE slug = ?",
                     (t, slug))
    conn.commit()


def test_two_dated_rows_give_the_year_the_stated_rows_cannot(tmp_path):
    conn = _corpus(tmp_path / "c.db", _split())
    assert rb.survey(conn)["classes"][rb.SPLIT] == 1
    row = _rows(conn)["x"]
    assert row["by"] == rb.DATED
    assert (row["regnal_year"], row["left"], row["right"]) == (6, "a", "b")
    assert rb.refusal(row) is None
    cells = rb.proposals(rb.survey(conn))
    assert {(c["slug"], c["column"], c["new"]) for c in cells} == {
        ("x", "regnal_year", "6"),
        ("x", "regnal_year_from_date", str(rb.MARK))}
    assert "dated in full" in cells[0]["why"]


def test_a_row_with_no_stated_row_on_one_side_takes_its_dated_rows_year(
        tmp_path):
    conn = _corpus(tmp_path / "c.db", _split()[1:])
    assert rb.survey(conn)["classes"][rb.ONE_SIDE] == 1
    assert _rows(conn)["x"]["regnal_year"] == 6


def test_dated_rows_of_two_years_give_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 5), _row("a", 2, "1222-02-01", 6, counted=1),
        _row("x", 3), _row("b", 4, "1222-11-01", 7, counted=1),
        _row("t", 5, None, 7)])
    assert "x" not in _rows(conn)


def test_a_row_carrying_another_year_between_them_gives_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db",
                   _split((_row("m", 4, "1223-02-01", 7, counted=1),)))
    # m is dated in 7 itself: the nearest dated rows are a and m
    assert "x" not in _rows(conn)
    conn = _corpus(tmp_path / "d.db", _split((_row("m", 4, None, 9),)))
    # a stated 9 between the rows dated in 6: x sits between 5 and 9
    assert "x" not in _rows(conn)


def test_dated_rows_of_another_king_give_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 5), _row("a", 2, "1222-02-01", 6, counted=1),
        _row("x", 3, king="edw1"), _row("b", 4, "1222-03-01", 6, counted=1),
        _row("t", 5, None, 7)])
    assert "x" not in _rows(conn)


def test_a_volume_whose_dated_rows_do_not_keep_order_is_refused(
        tmp_path, monkeypatch):
    monkeypatch.setattr(rb, "MIN_VOLUME_JUDGED", 100)
    conn = _corpus(tmp_path / "c.db", _split())
    assert rb.refusal(_rows(conn)["x"]).startswith(rb.VOLUME_OUT_OF_ORDER)
    assert rb.proposals(rb.survey(conn)) == []


def test_a_page_head_of_another_year_between_them_refuses(tmp_path):
    conn = _corpus(tmp_path / "c.db", _split())
    _texts(conn, {"x": "Mandatum est. 25° Hen. III. A.D. 1241. Memb. 5."})
    row = _rows(conn)["x"]
    assert row["heads"] == [1241]
    assert rb.refusal(row) == rb.HEAD_OUTSIDE


def test_a_page_head_of_the_year_itself_does_not(tmp_path):
    # 6 Henry III runs 28 October 1221 to 27 October 1222
    conn = _corpus(tmp_path / "c.db", _split())
    _texts(conn, {"a": "6° Hen. III. A.D. 1222.", "x": "A.D. 1221. ..."})
    row = _rows(conn)["x"]
    assert row["heads"] == [] and rb.refusal(row) is None


def test_a_row_another_ledger_holds_a_year_for_is_left(tmp_path,
                                                        monkeypatch):
    held = tmp_path / "later.csv"
    with open(held, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["table", "row_id", "slug", "column", "old", "new",
                    "status"])
        w.writerow(["entries", "3", "x", "regnal_year", "6", "", "acted"])
    monkeypatch.setattr(refile, "LATER_LEDGERS", (str(held),))
    conn = _corpus(tmp_path / "c.db", _split())
    assert rb.refusal(_rows(conn)["x"]) == rb.HELD_ELSEWHERE


def test_a_withdrawn_row_of_another_ledger_holds_nothing(tmp_path,
                                                         monkeypatch):
    held = tmp_path / "later.csv"
    with open(held, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["table", "row_id", "slug", "column", "old", "new",
                    "status"])
        w.writerow(["entries", "3", "x", "regnal_year", "6", "",
                    "withdrawn"])
        w.writerow(["entries", "3", "x", "entry_date", "", "", "acted"])
    monkeypatch.setattr(refile, "LATER_LEDGERS", (str(held),))
    conn = _corpus(tmp_path / "c.db", _split())
    assert rb.refusal(_rows(conn)["x"]) is None


def test_the_stated_bracket_still_decides_where_it_names_one_year(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("x", 2),
        _row("b", 3, "1222-03-01", 6)])
    row = _rows(conn)["x"]
    assert row["by"] == rb.STATED and rb.refusal(row) is None


def test_apply_writes_it_once_and_the_written_row_stands(tmp_path):
    path = tmp_path / "c.db"
    ledger = tmp_path / "between.csv"
    _corpus(path, _split()).close()
    assert rb.main([str(path), "--apply", "--ledger", str(ledger)]) == 0
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    assert tuple(conn.execute("SELECT regnal_year, regnal_year_from_date"
                              " FROM entries WHERE slug = 'x'").fetchone()
                 ) == (6, 2)
    before = ledger.read_bytes()
    assert rb.proposals(rb.survey(conn)) == []
    assert rb.stale(conn) == []
    conn.close()
    assert rb.main([str(path), "--apply", "--ledger", str(ledger)]) == 0
    assert ledger.read_bytes() == before
    assert rb.main([str(path), "--revert", "--ledger", str(ledger)]) == 0
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT regnal_year, regnal_year_from_date FROM"
                        " entries WHERE slug = 'x'").fetchone() == (None,
                                                                     None)


def test_dated_rows_printed_out_of_date_order_are_no_witness(tmp_path):
    # Rotuli Litterarum Clausarum I: writs of 9 John printed between year-8
    # writs of 30 May and 21 May 1207 (the review of 2026-11-30)
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 5), _row("a", 2, "1222-03-01", 6, counted=1),
        _row("x", 3), _row("b", 4, "1222-02-01", 6, counted=1),
        _row("t", 5, None, 7)])
    row = _rows(conn)["x"]
    assert rb.refusal(row) == rb.DATED_OUT_OF_ORDER
    assert rb.proposals(rb.survey(conn)) == []


@pytest.mark.parametrize("stated", [
    # both sides state a number Henry III never had
    [("s", 99, "hen3"), ("t", 99, "hen3")],
    # both sides state one year of another king
    [("s", 6, "edw1"), ("t", 6, "edw1")]])
def test_only_a_split_or_one_sided_bracket_is_asked_of_the_dated_rows(
        tmp_path, stated):
    (s, ns, ks), (t, nt, kt) = stated
    conn = _corpus(tmp_path / "c.db", [
        _row(s, 1, None, ns, king=ks),
        _row("a", 2, "1222-02-01", 6, counted=1), _row("x", 3),
        _row("b", 4, "1222-03-01", 6, counted=1),
        _row(t, 5, None, nt, king=kt)])
    assert "x" not in _rows(conn)


def test_the_right_dated_row_must_be_of_its_king_too(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 5), _row("a", 2, "1222-02-01", 6, counted=1),
        _row("x", 3),
        _row("b", 4, "1278-03-01", 6, counted=1, king="edw1"),
        _row("t", 5, None, 7)])
    assert "x" not in _rows(conn)


def test_another_kings_same_year_between_them_refuses(tmp_path):
    conn = _corpus(tmp_path / "c.db",
                   _split((_row("m", 4, None, 6, king="edw1"),)))
    assert "x" not in _rows(conn)


def test_a_head_printed_in_another_row_of_the_bracket_refuses(tmp_path):
    conn = _corpus(tmp_path / "c.db", _split())
    _texts(conn, {"b": "26° Hen. III. A.D. 1241. Memb. 2."})
    row = _rows(conn)["x"]
    assert row["heads"] == [1241] and rb.refusal(row) == rb.HEAD_OUTSIDE


@pytest.mark.parametrize("head,outside", [(1220, False), (1223, False),
                                          (1219, True), (1224, True)])
def test_a_head_may_stand_a_year_either_side_of_the_span(tmp_path, head,
                                                         outside):
    # 6 Henry III runs 28 October 1221 to 27 October 1222
    conn = _corpus(tmp_path / "c.db", _split())
    _texts(conn, {"x": f"A.D. {head}."})
    assert bool(_rows(conn)["x"]["heads"]) is outside
