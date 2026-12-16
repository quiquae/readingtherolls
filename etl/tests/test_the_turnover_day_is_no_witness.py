"""A row whose year was counted from the first day of that year (the
anniversary of the accession) is no witness against the year before.

The table gives the anniversary day the new year; the clerks enrolled it
under either: on 2026-12-10 eight writs of 28 October 1217, counted 2
Henry III from that day, stood among rows stating 1 in Rotuli Litterarum
Clausarum I and held back 14 writs of 1 to 26 October 1217 as
`COUNTED_AGAINST`, and GAP 1's turnover pass kept the clerk's "primo" on
Patent Roll writs of the same day. `survey()` skips such a row when asking
whether a row counted between two stated rows names another year (the
default, landing with the ledger rows of the 12 writs it writes;
`survey(turnover_day=False)` and `--without-turnover-day` measure the rule
before it); a year the clerk stated is never skipped."""
import pytest

from etl import regnalbetween as rb
from etl.tests.test_the_rows_between_two_years import _corpus, _row


def _turn(path, c_date="1222-10-28", c_year=7, c_counted=1):
    # 6 Henry III runs 28 October 1221 to 27 October 1222, 7 from the 28th
    return _corpus(path, [
        _row("a", 1, "1222-10-20", 6),
        _row("x", 2),
        _row("b", 3, "1222-10-22", 6, counted=1),
        _row("c", 4, c_date, c_year, counted=c_counted),
        _row("d", 5, "1222-10-26", 6)])


def _x(got):
    return {r["slug"]: r for r in got["rows"]}["x"]


def test_without_the_turnover_day_it_refuses(tmp_path):
    x = _x(rb.survey(_turn(tmp_path / "c.db"), turnover_day=False))
    assert x["against"] == [("hen3", 7)]
    assert rb.refusal(x) == rb.COUNTED_AGAINST


def test_by_default_the_turnover_day_is_no_witness(tmp_path):
    got = rb.survey(_turn(tmp_path / "c.db"))
    x = _x(got)
    assert x["regnal_year"] == 6 and x["against"] == []
    assert rb.refusal(x) is None
    assert {(c["slug"], c["column"], c["new"]) for c in rb.proposals(got)} == {
        ("x", "regnal_year", "6"),
        ("x", "regnal_year_from_date", str(rb.MARK))}


def test_the_day_after_the_turnover_is_a_witness(tmp_path):
    x = _x(rb.survey(_turn(tmp_path / "c.db", c_date="1222-10-29")))
    assert rb.refusal(x) == rb.COUNTED_AGAINST


def test_the_first_day_of_a_later_year_is_a_witness(tmp_path):
    # 28 October 1223 is the first day of 8 Henry III, not of the year
    # after the bracket's
    x = _x(rb.survey(_turn(tmp_path / "c.db", c_date="1223-10-28",
                           c_year=8)))
    assert x["against"] == [("hen3", 8)]
    assert rb.refusal(x) == rb.COUNTED_AGAINST


def test_another_witness_beside_it_still_refuses(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-10-20", 6), _row("x", 2),
        _row("b", 3, "1222-10-22", 6, counted=1),
        _row("c", 4, "1222-10-28", 7, counted=1),
        _row("e", 5, "1222-11-02", 7, counted=1),
        _row("d", 6, "1222-10-26", 6)])
    x = _x(rb.survey(conn))
    assert x["against"] == [("hen3", 7)]
    assert rb.refusal(x) == rb.COUNTED_AGAINST


@pytest.mark.parametrize("mark, year, date, monarch, expected", [
    (1, 7, "1222-10-28", 1, True),        # counted, the first day of n + 1
    (None, 7, "1222-10-28", 1, False),    # stated: the clerk's own year
    (rb.MARK, 7, "1222-10-28", 1, False),  # the between pass's own year
    (1, 7, "1222-10-29", 1, False),       # the second day
    (1, 7, "1222-10-27", 1, False),       # the day before
    (1, 8, "1223-10-28", 1, False),       # the first day of n + 2
    (1, 7, "1222-10-28", 2, False),       # another king's row
    (1, 7, None, 1, False),               # no date
])
def test_the_predicate(mark, year, date, monarch, expected):
    x = {"mark": mark, "regnal_year": year, "entry_date": date,
         "monarch_id": monarch, "king": "hen3"}
    assert rb.counted_on_its_first_day(x, 1, 6) is expected


def test_without_it_the_command_reports_and_writes_nothing(tmp_path,
                                                         capsys):
    """It names the row the rule frees, and no row writable either way."""
    path = tmp_path / "c.db"
    _corpus(path, [
        _row("a", 1, "1222-10-20", 6), _row("x", 2),
        _row("b", 3, "1222-10-22", 6, counted=1),
        _row("c", 4, "1222-10-28", 7, counted=1),
        _row("d", 5, "1222-10-26", 6),
        _row("a2", 1, "1222-02-01", 6, vol=2), _row("zz", 2, vol=2),
        _row("b2", 3, "1222-03-01", 6, vol=2)]).close()
    assert rb.main([str(path), "--without-turnover-day"]) == 0
    out = capsys.readouterr().out
    assert "  1 row the default writes" in out
    assert "    x  hen3 6 (refused without it: " in out
    assert "zz" not in out
    for flag in ("--apply", "--revert"):
        assert rb.main([str(path), "--without-turnover-day", flag,
                        "--ledger", str(tmp_path / "l.csv")]) == 2
    assert not (tmp_path / "l.csv").exists()


def test_the_old_flag_is_gone(tmp_path):
    path = tmp_path / "c.db"
    _turn(path).close()
    with pytest.raises(SystemExit) as e:
        rb.main([str(path), "--turnover-day"])
    assert e.value.code == 2


def test_apply_writes_the_turnover_days_row_and_again_nothing(tmp_path):
    """--apply asks the default survey, so the row the turnover day frees is
    written; a second apply writes nothing; the gate passes, and fails on
    the written row asked without the rule (why the flip lands with the
    ledger it wrote)."""
    from etl import verify
    path, led = tmp_path / "c.db", tmp_path / "l.csv"
    _turn(path).close()
    assert rb.main([str(path), "--apply", "--ledger", str(led)]) == 0
    from etl.db import connect
    conn = connect(str(path), readonly=True)
    row = conn.execute("SELECT regnal_year, regnal_year_from_date FROM"
                       " entries WHERE slug = 'x'").fetchone()
    assert tuple(row) == (6, rb.MARK)
    assert rb.stale(conn) == []
    assert rb.stale(conn, rb.survey(conn, turnover_day=False)) == [
        ("x", 6, None)]
    conn.close()
    before = led.read_bytes()
    assert rb.main([str(path), "--apply", "--ledger", str(led)]) == 0
    assert led.read_bytes() == before
    old = rb.LEDGER
    rb.LEDGER = str(led)
    try:
        ck = verify.Checks()
        verify.check_every_regnal_year_between_its_rows_still_stands(
            connect(str(path), readonly=True), ck)
    finally:
        rb.LEDGER = old
    assert [r[0] for r in ck.results] == [verify.PASS]
