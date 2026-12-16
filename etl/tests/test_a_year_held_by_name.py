"""A regnal year held back by name (`etl.regnalbetween.held_by_name`,
2026-12-01). Calendar of Close Rolls 1307-13 `-01048`, the order to the
sheriff of York on membrane 22's schedule, printed under `May 5.
Westminster.` on a page headed `1309.`, is 2 Edward II, and the rows either
side state 3; six rows of its page carry the same stored day and are right,
so no rule here can refuse it, and a put-back alone would be written again.
`data/aalt/regnal_between_held.csv` holds such a row back, read as
`etl.collapsedday` reads its own held ledger."""
import pytest

from etl import collapsedday
from etl import refile
from etl import regnalbetween as rb
from etl.tests.test_the_rows_between_two_years import _corpus, _row


@pytest.fixture(autouse=True)
def no_later_ledgers(monkeypatch):
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())


def _hold(path, *rows):
    path.write_text("slug,status,decided_by,why\n" + "".join(
        f"{slug},{status},a reader,read on its scan\n"
        for slug, status in rows), encoding="utf-8")
    return str(path)


def _between(counted=None):
    # "x" sits between two rows stating 6 Henry III and dated in full in it
    return [_row("a", 1, "1222-02-01", 6),
            _row("x", 2, None, 6 if counted else None, counted),
            _row("b", 3, "1222-03-01", 6)]


def _x(got):
    return {r["slug"]: r for r in got["rows"]}["x"]


def test_a_row_held_by_name_is_not_written(tmp_path):
    conn = _corpus(tmp_path / "c.db", _between())
    hold = _hold(tmp_path / "held.csv", ("x", "proposed"))
    got = rb.survey(conn, hold=hold)
    assert rb.refusal(_x(got)) == rb.HELD_BY_NAME
    assert rb.proposals(got) == []
    # the same corpus with nothing held writes it
    empty = _hold(tmp_path / "empty.csv")
    assert {c["slug"] for c in rb.proposals(rb.survey(conn, hold=empty))} \
        == {"x"}


@pytest.mark.parametrize("status", ["rejected", "withdrawn"])
def test_a_rejected_or_withdrawn_row_releases_it(tmp_path, status):
    conn = _corpus(tmp_path / "c.db", _between())
    hold = _hold(tmp_path / "held.csv", ("x", status))
    got = rb.survey(conn, hold=hold)
    assert rb.refusal(_x(got)) is None
    assert {c["slug"] for c in rb.proposals(got)} == {"x"}


def test_the_hold_is_asked_last(tmp_path):
    # undated rows either side: refused as not dated, whatever is held
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, None, 6), _row("x", 2), _row("b", 3, None, 6)])
    hold = _hold(tmp_path / "held.csv", ("x", "proposed"))
    assert rb.refusal(_x(rb.survey(conn, hold=hold))) == rb.NOT_DATED


def test_an_unreadable_hold_is_an_error_not_empty(tmp_path):
    conn = _corpus(tmp_path / "c.db", _between())
    with pytest.raises(collapsedday.HeldUnreadable):
        rb.survey(conn, hold=str(tmp_path / "missing.csv"))
    nostatus = tmp_path / "nostatus.csv"
    nostatus.write_text("slug,why\nx,read\n", encoding="utf-8")
    with pytest.raises(collapsedday.HeldUnreadable):
        rb.survey(conn, hold=str(nostatus))


def test_a_written_row_held_by_name_is_stale_until_put_back(tmp_path):
    # held and still written, the between gate names it, which is why its
    # row lands with the put-back and not before
    conn = _corpus(tmp_path / "c.db", _between(counted=rb.MARK))
    empty = _hold(tmp_path / "empty.csv")
    assert rb.stale(conn, rb.survey(conn, hold=empty)) == []
    hold = _hold(tmp_path / "held.csv", ("x", "proposed"))
    assert rb.stale(conn, rb.survey(conn, hold=hold)) == [("x", 6, None)]


def test_main_refuses_an_unreadable_hold(tmp_path, monkeypatch, capsys):
    _corpus(tmp_path / "c.db", _between()).close()
    monkeypatch.setattr(rb, "HELD", str(tmp_path / "missing.csv"))
    assert rb.main([str(tmp_path / "c.db")]) == 2
    assert "no held ledger" in capsys.readouterr().err


def test_a_row_the_dated_rows_give_is_held_too(tmp_path, monkeypatch):
    # one side states nothing ("b" counted from its date), so the rows dated
    # in full either side give the year: the hold refuses that path as well
    monkeypatch.setattr(rb, "MIN_VOLUME_JUDGED", 0)
    rows = [_row("a", 1, "1222-02-01", 6), _row("x", 2),
            _row("b", 3, "1222-03-01", 6, 1)]
    conn = _corpus(tmp_path / "c.db", rows)
    empty = _hold(tmp_path / "empty.csv")
    assert _x(rb.survey(conn, hold=empty))["by"] == rb.DATED
    assert rb.refusal(_x(rb.survey(conn, hold=empty))) is None
    hold = _hold(tmp_path / "held.csv", ("x", "proposed"))
    assert rb.refusal(_x(rb.survey(conn, hold=hold))) == rb.HELD_BY_NAME


def test_the_tracked_hold_holds_the_enrolled_papal_letter():
    # 2026-12-09: Innocent III's letter of 14 April 1214 (15 John), enrolled
    # on the dorse of the 16 John roll, stands between rows of 16 once the
    # roll headings were written; without its row the pass writes it the
    # roll's year, not the act's (the owner's call, TODO.md Blocked 17)
    held = rb.held_by_name()
    assert "charter-ia_rotulichartarumi00grea-01463" in held
    assert "14 April 1214" in held["charter-ia_rotulichartarumi00grea-01463"]
    assert "close-ia_CalendarOfCloseRolls_1307-1313-01048" in held


def test_the_tracked_hold_holds_the_confirmation_dated_in_the_first_year():
    # 2026-12-15: a confirmation enrolled among charters of November 1200 on
    # the roll of 2 John, whose own clause, read on its scan (leaf 131,
    # john_days_seen.csv), prints 20 June 1199, 1 John; once GAP 1 dated
    # John's undated charters, the rows either side state 2, and without its
    # row the pass writes it the roll's year, not the act's (Blocked 17)
    held = rb.held_by_name()
    slug = "charter-ia_rotulichartarumi00grea-00569"
    assert slug in held
    assert "20 June 1199, 1 John" in held[slug]


def test_the_tracked_hold_holds_the_charter_dated_in_the_thirteenth_year():
    # 2026-12-15: a charter of 19 April 1212 (13 John, its own clause on its
    # scan, leaf 241) enrolled among charters of November 1212 on the roll of
    # 14 John; once etl.regnalrefused clears its carried 1, the rows either
    # side state 14, and without its row the pass writes the roll's year
    held = rb.held_by_name()
    slug = "charter-ia_rotulichartarumi00grea-01388"
    assert slug in held
    assert "19 April 1212, 13 John" in held[slug]
