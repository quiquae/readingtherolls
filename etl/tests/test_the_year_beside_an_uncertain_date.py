"""A row whose full date the corpus grades `uncertain` is asked by the
between pass as a row with no date is: the counted pass refuses an uncertain
date (decision 3), so before 2026-12-10 no pass asked it at all (358 crown
rows on the served corpus). Its year is the bracket's, never its date's."""
import sqlite3

from etl import regnalbetween as rb
from etl.tests.test_the_rows_between_two_years import _corpus, _row


def _uncertain(conn, *slugs):
    conn.executemany("UPDATE entries SET date_confidence = 'uncertain'"
                     " WHERE slug = ?", [(s,) for s in slugs])
    conn.commit()


def _corpus_with_x_uncertain(path, date="1223-12-01"):
    # x's own date would give 8 Henry III; a and b, dated in full, give 6
    conn = _corpus(path, [_row("a", 1, "1222-02-01", 6), _row("x", 2, date),
                          _row("y", 3), _row("b", 4, "1222-03-01", 6)])
    # y has no date at all: graded uncertain as 36,886 undated rows of the
    # served corpus are, it is still an undated row, not an uncertain date
    _uncertain(conn, "x", "y")
    return conn


def _by_slug(got):
    return {r["slug"]: r for r in got["rows"]}


def test_a_row_with_an_uncertain_date_takes_the_brackets_year(tmp_path):
    conn = _corpus_with_x_uncertain(tmp_path / "c.db")
    got = rb.survey(conn)
    rows = _by_slug(got)
    assert rows["x"]["regnal_year"] == 6 and rows["x"]["uncertain"] is True
    assert rows["y"]["uncertain"] is False
    assert rb.refusal(rows["x"]) is None
    assert {(c["slug"], c["column"], c["new"]) for c in rb.proposals(got)
            if c["slug"] == "x"} == {("x", "regnal_year", "6"),
                                     ("x", "regnal_year_from_date", str(rb.MARK))}


def test_without_it_the_row_is_not_asked(tmp_path):
    conn = _corpus_with_x_uncertain(tmp_path / "c.db")
    got = rb.survey(conn, uncertain=False)
    assert "x" not in _by_slug(got) and "y" in _by_slug(got)
    assert got["seen"] == rb.survey(conn)["seen"] - 1


def test_a_confident_date_is_still_the_counted_passes(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-02-01", 6), _row("x", 2, "1222-02-10"),
        _row("b", 3, "1222-03-01", 6)])
    conn.execute("UPDATE entries SET date_confidence = 'inferred'"
                 " WHERE slug = 'x'")
    got = rb.survey(conn)
    assert got["seen"] == 0 and got["rows"] == []


def test_an_uncertain_row_another_pass_holds_is_that_passes(tmp_path,
                                                            monkeypatch):
    monkeypatch.setattr(rb, "held_elsewhere", lambda later=None: {"x", "y"})
    conn = _corpus_with_x_uncertain(tmp_path / "c.db")
    rows = _by_slug(rb.survey(conn))
    assert rb.refusal(rows["x"]) == rb.HELD_ELSEWHERE
    # a row with no date at all keeps the stated path's verdict, as before
    assert rows["y"]["elsewhere"] is False
    assert rb.refusal(rows["y"]) is None


def test_the_write_moves_the_year_and_the_mark_and_nothing_else(tmp_path):
    path = tmp_path / "c.db"
    _corpus_with_x_uncertain(path).close()
    ledger = tmp_path / "between.csv"
    assert rb.main([str(path), "--apply", "--ledger", str(ledger)]) == 0
    got = sqlite3.connect(path).execute(
        "SELECT entry_date, date_confidence, regnal_year,"
        " regnal_year_from_date FROM entries WHERE slug = 'x'").fetchone()
    assert got == ("1223-12-01", "uncertain", 6, rb.MARK)
    assert rb.main([str(path), "--revert", "--ledger", str(ledger)]) == 0
    got = sqlite3.connect(path).execute(
        "SELECT regnal_year, regnal_year_from_date FROM entries"
        " WHERE slug = 'x'").fetchone()
    assert got == (None, None)


def test_a_date_made_confident_since_leaves_the_year_stale(tmp_path):
    path = tmp_path / "c.db"
    _corpus_with_x_uncertain(path).close()
    rb.main([str(path), "--apply", "--ledger", str(tmp_path / "b.csv")])
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    assert rb.stale(conn) == []
    # another pass grades the date confident: the counted pass's now
    conn.execute("UPDATE entries SET date_confidence = 'inferred'"
                 " WHERE slug = 'x'")
    assert rb.stale(conn) == [("x", 6, None)]


def test_the_dated_bracket_asks_an_uncertain_date_too(tmp_path, monkeypatch):
    # the stated rows either side disagree (5 and 7): the rows dated in full
    # either side, both of 6, give the year (50 of the 192 on 2026-12-10)
    from etl import refile
    monkeypatch.setattr(rb, "MIN_VOLUME_JUDGED", 0)
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 5), _row("a", 2, "1222-02-01", 6, counted=1),
        _row("x", 3, "1223-12-01"), _row("b", 9, "1222-03-01", 6, counted=1),
        _row("t", 10, None, 7)])
    _uncertain(conn, "x")
    row = _by_slug(rb.survey(conn))["x"]
    assert (row["by"], row["regnal_year"], row["uncertain"]) == (rb.DATED, 6,
                                                                 True)
    assert rb.refusal(row) is None
    assert "x" not in _by_slug(rb.survey(conn, uncertain=False))
