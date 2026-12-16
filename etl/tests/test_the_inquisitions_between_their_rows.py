"""The inquisitions post mortem between two rows of one year: `etl.regnalbetween`
writes them only where the volume's own dated rows keep the book's order, and
`etl.writdate` still reaches a row whose year the rows either side gave."""
import csv
import sqlite3

import pytest

from etl import refile
from etl import regnalbetween as rb
from etl import writdate
from etl.tests.test_the_rows_between_two_years import _corpus, _row
from etl.tests.test_the_writ_read_twice import RECORDS
from etl.tests.test_the_writ_read_twice import _corpus as _writ_corpus
from etl.tests.test_the_writ_read_twice import _read_again


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "between.csv"
    monkeypatch.setattr(rb, "LEDGER", str(path))
    return path


def _ipm_volume(n_dated, odd_every=None):
    """`n_dated` rows dated in regnal year 6 of Henry III (or 7 every
    `odd_every`-th row, a book whose order its own dated rows break), with an
    undated row `x` in the middle."""
    rows = []
    for i in range(n_dated):
        year = 7 if odd_every and i % odd_every == odd_every - 1 else 6
        day = "1222-03-01" if year == 6 else "1223-03-01"
        rows.append(_row(f"d{i}", 2 * i, day, year, ser="ipm"))
    mid = n_dated // 2
    while rows[mid][6] != 6 or rows[mid + 1][6] != 6:
        mid += 1
    rows.append(_row("x", 2 * mid + 1, ser="ipm"))
    return rows


def _apply(path, ledger):
    return rb.main([str(path), "--apply", "--ledger", str(ledger)])


def _year_and_mark(path, slug):
    return sqlite3.connect(path).execute(
        "SELECT regnal_year, regnal_year_from_date FROM entries WHERE slug = ?",
        (slug,)).fetchone()


def test_an_ipm_row_is_written_where_its_volume_keeps_the_order(
        tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _ipm_volume(rb.MIN_VOLUME_JUDGED + 10)).close()
    assert _apply(path, ledger) == 0
    assert _year_and_mark(path, "x") == (6, 2)


def test_an_ipm_volume_whose_dated_rows_break_the_order_is_left(
        tmp_path, ledger):
    # every 10th dated row is a year off its neighbours: 10% disagree
    path = tmp_path / "c.db"
    _corpus(path, _ipm_volume(rb.MIN_VOLUME_JUDGED + 10, odd_every=10)).close()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    # asked without the island guard, which comes first: every dated row
    # of a year here carries one day, so a run between two rows of the
    # odd year is an island of it too; refused by both, named by the
    # island under the default
    got = rb.survey(conn, islands=False)
    x = {r["slug"]: r for r in got["rows"]}["x"]
    assert x["dated"]                     # its own bracket vouches for it
    assert rb.refusal(x).startswith(rb.VOLUME_OUT_OF_ORDER)
    x = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert rb.refusal(x) == rb.ISLAND
    conn.close()
    assert _apply(path, ledger) == 0
    assert _year_and_mark(path, "x") == (None, None)


def test_an_ipm_volume_with_too_few_dated_rows_is_left(tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _ipm_volume(rb.MIN_VOLUME_JUDGED - 10)).close()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    x = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert rb.refusal(x).startswith(rb.VOLUME_OUT_OF_ORDER)
    conn.close()
    assert _apply(path, ledger) == 0
    assert _year_and_mark(path, "x") == (None, None)


def test_the_volume_is_asked_only_of_its_own_dated_rows(tmp_path):
    # a second volume's disorder says nothing of the first's
    rows = _ipm_volume(rb.MIN_VOLUME_JUDGED + 10)
    rows += [(s.replace("d", "v2d"), 2, k, ser, o, d, y, c)
             for (s, _v, k, ser, o, d, y, c)
             in _ipm_volume(rb.MIN_VOLUME_JUDGED + 10, odd_every=10)
             if s != "x"]
    conn = _corpus(tmp_path / "c.db", rows)
    x = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert rb.refusal(x) is None


def test_the_calibration_counts_each_hidden_dated_row():
    rows = [dict(zip(("slug", "monarch_id", "king", "series", "entry_date",
                      "stated", "regnal_year", "mark", "date_confidence"),
                     (f"d{i}", 1, "hen3", "ipm", day, y, y, None, None)))
            for i, (day, y) in enumerate([("1222-03-01", 6)] * 4
                                         + [("1223-03-01", 7)]
                                         + [("1222-03-01", 6)] * 4)]
    agree, disagree = rb.volume_agreement(rows)
    # the 7 is hidden between two 6s: a disagreement; its two neighbours
    # each have the 7 on one side, so they are not judged
    assert (agree, disagree) == (4, 1)


def test_the_writ_pass_reaches_a_row_whose_year_the_rows_either_side_gave(
        tmp_path, monkeypatch):
    conn = _writ_corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET regnal_year = 10, regnal_year_from_date"
                 " = 2 WHERE slug = 'ipm-a'")
    conn.commit()
    _read_again(monkeypatch, RECORDS)
    got = writdate.survey(conn, "unused")
    assert got["slugs"] == ["ipm-a"]
    cells = {c["column"]: (c["old"], c["new"]) for c in got["cells"]}
    # the year read off the writ is the record's own: the mark goes with it
    assert cells[rb.rfd.FLAG] == ("2", "")
    assert "regnal_year" not in cells          # the writ gives the same 10
    ledger = tmp_path / "writ.csv"
    writdate.apply(conn, got, str(ledger))
    r = conn.execute("SELECT regnal_year, regnal_year_from_date, entry_date"
                     " FROM entries WHERE slug = 'ipm-a'").fetchone()
    assert tuple(r) == (10, None, "1317-04-16")
    writdate.revert(conn, str(ledger))
    r = conn.execute("SELECT regnal_year, regnal_year_from_date, entry_date"
                     " FROM entries WHERE slug = 'ipm-a'").fetchone()
    assert tuple(r) == (10, 2, None)


def test_a_writ_year_other_than_the_between_year_moves_both_cells(
        tmp_path, monkeypatch):
    conn = _writ_corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET regnal_year = 9, regnal_year_from_date"
                 " = 2 WHERE slug = 'ipm-a'")
    conn.commit()
    _read_again(monkeypatch, RECORDS)
    cells = {c["column"]: (c["old"], c["new"])
             for c in writdate.survey(conn, "unused")["cells"]}
    assert cells["regnal_year"] == ("9", "10")
    assert cells[rb.rfd.FLAG] == ("2", "")


def test_a_stated_year_still_keeps_a_row_from_the_writ_pass(
        tmp_path, monkeypatch):
    conn = _writ_corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET regnal_year = 10 WHERE slug = 'ipm-a'")
    conn.commit()
    _read_again(monkeypatch, RECORDS)
    assert "ipm-a" not in writdate.survey(conn, "unused")["slugs"]


def test_the_writ_ledger_is_a_later_ledger_of_the_between_ledger():
    # a writ read twice takes over a row the rows either side gave a year:
    # the between gate counts that as written, not as drift
    assert writdate.LEDGER in refile.LATER_LEDGERS


def _with_text(path, slug, text):
    conn = sqlite3.connect(path)
    conn.execute("ALTER TABLE entries ADD COLUMN entry_text TEXT")
    conn.execute("UPDATE entries SET entry_text = ? WHERE slug = ?",
                 (text, slug))
    conn.commit()
    conn.close()


def test_an_inquisition_whose_own_writ_prints_another_year_is_left(
        tmp_path, ledger):
    # CIPM Edward I vol. 3 no. 209: writ 22 Edward I, filed among 23's rows
    path = tmp_path / "c.db"
    _corpus(path, _ipm_volume(rb.MIN_VOLUME_JUDGED + 10)).close()
    _with_text(path, "x", "209. Ralph. Writ, 30 Aug. 7 Hen. III. Lincoln.")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    x = {r["slug"]: r for r in rb.survey(conn)["rows"]}["x"]
    assert rb.refusal(x) == rb.WRIT_SAYS_OTHER
    conn.close()
    assert _apply(path, ledger) == 0
    assert _year_and_mark(path, "x") == (None, None)


def test_an_inquisition_whose_own_writ_prints_the_year_is_written(
        tmp_path, ledger):
    path = tmp_path / "c.db"
    _corpus(path, _ipm_volume(rb.MIN_VOLUME_JUDGED + 10)).close()
    _with_text(path, "x", "209. Ralph. Writ, 30 Aug. 6 Hen. III. Lincoln.")
    assert _apply(path, ledger) == 0
    assert _year_and_mark(path, "x") == (6, 2)


def test_a_volume_judged_enough_but_out_of_order_is_left_by_the_share(
        tmp_path, ledger):
    # judged well past the minimum, so only the share can refuse it
    path = tmp_path / "c.db"
    _corpus(path, _ipm_volume(2 * rb.MIN_VOLUME_JUDGED, odd_every=10)).close()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    # asked without the island guard, which comes first: every dated row
    # of a year here carries one day, so a run between two rows of the
    # odd year is an island of it too; refused by both, named by the
    # island under the default
    x = {r["slug"]: r for r in rb.survey(conn, islands=False)["rows"]}["x"]
    agree, disagree = x["volume"]
    assert agree + disagree >= rb.MIN_VOLUME_JUDGED
    assert rb.refusal(x).startswith(rb.VOLUME_OUT_OF_ORDER)
    conn.close()
    assert _apply(path, ledger) == 0
    assert _year_and_mark(path, "x") == (None, None)


@pytest.mark.parametrize("agree, disagree, keeps", [
    (98, 2, True),       # 2 of 100: the share's edge, and the minimum's
    (97, 2, False),      # 2 of 99: one short of the minimum
    (97, 3, False),      # 3 of 100: over the share
    (147, 3, True), (146, 4, False), (100, 0, True), (99, 0, False)])
def test_the_volume_keeps_its_order_at_two_in_a_hundred(agree, disagree,
                                                        keeps):
    assert rb.keeps_its_order(agree, disagree) is keeps


def test_a_dated_row_of_another_king_between_is_not_judged():
    rows = [dict(zip(("slug", "monarch_id", "king", "series", "entry_date",
                      "stated", "regnal_year", "mark", "date_confidence"),
                     (f"d{i}", k, king, "ipm", day, y, y, None, None)))
            for i, (k, king, day, y) in enumerate(
                [(1, "hen3", "1222-03-01", 6), (2, "edw1", "1275-03-01", 3),
                 (1, "hen3", "1222-03-01", 6)])]
    # the middle row is Edward I's: its neighbours are Henry III's
    assert rb.volume_agreement(rows) == (0, 0)


def test_each_volume_is_asked_of_its_own_order(tmp_path):
    # x2 stands in a volume whose dated rows break the order: the first
    # volume's good order must not be carried over to it
    rows = _ipm_volume(rb.MIN_VOLUME_JUDGED + 10)
    rows += [(s.replace("d", "v2d").replace("x", "x2"), 2, k, ser, o, d, y, c)
             for (s, _v, k, ser, o, d, y, c)
             in _ipm_volume(2 * rb.MIN_VOLUME_JUDGED, odd_every=10)]
    conn = _corpus(tmp_path / "c.db", rows)
    # asked without the island guard, which comes first: every dated row
    # of a year here carries one day, so a run between two rows of the
    # odd year is an island of it too; refused by both, named by the
    # island under the default
    got = {r["slug"]: r for r in rb.survey(conn, islands=False)["rows"]}
    assert rb.refusal(got["x"]) is None
    assert rb.refusal(got["x2"]).startswith(rb.VOLUME_OUT_OF_ORDER)
    got = {r["slug"]: r for r in rb.survey(conn)["rows"]}
    assert rb.refusal(got["x"]) is None   # its volume makes no island


def test_a_revert_leaves_a_row_a_writ_has_dated_since(tmp_path, ledger,
                                                      monkeypatch):
    # the writ pass dates x from its writ (the same year 6) and clears the
    # mark: a revert of the between pass must not strip the writ's year
    path = tmp_path / "c.db"
    _corpus(path, _ipm_volume(rb.MIN_VOLUME_JUDGED + 10)).close()
    assert _apply(path, ledger) == 0
    writ = tmp_path / "writ.csv"
    monkeypatch.setattr(refile, "LATER_LEDGERS", (str(writ),))
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    xid = conn.execute("SELECT id FROM entries WHERE slug = 'x'").fetchone()[0]
    why = "the writ prints 5 March, 6 Henry III in both readings"
    cells = [dict(refile._row("entries", xid, "x", col, old, new, why),
                  proposed_by="etl.writdate")
             for col, old, new in (("entry_date", None, "1222-03-05"),
                                   (rb.rfd.FLAG, 2, None))]
    refile.write_cells(conn, cells, str(writ), decided_by="etl.writdate",
                       withdrawn="no longer proposed", undo="--revert",
                       owner="etl.writdate")
    conn.close()
    assert rb.main([str(path), "--revert", "--ledger", str(ledger)]) == 0
    got = sqlite3.connect(path).execute(
        "SELECT regnal_year, regnal_year_from_date, entry_date FROM entries"
        " WHERE slug = 'x'").fetchone()
    assert got == (6, None, "1222-03-05")
