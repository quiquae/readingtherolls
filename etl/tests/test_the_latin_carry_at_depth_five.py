"""A Latin writ whose own clause reads "Teste ut supra" below a carry four
links from its root (depth five) is dated as it: the default since run 41
(`latinday.DEPTH`, 2026-12-05), in the same commit as the ledger holding
depth five's 22, since the date gate asks the default survey and fails on
any row it would write that the ledger does not hold.

Five is the last round. It is `parse_latin.MAX_INHERIT_DEPTH`: the parser's
own carries are `inferred` to it and `uncertain` past it, and the carry
gate fails an `inferred` carry deeper than it. So a writ below a depth-five
carry is never dated by default; asking for it is a report."""
import os
import sqlite3

from etl import latinday
from etl.aalt.parse_latin import MAX_INHERIT_DEPTH
from etl.tests.test_the_latin_carry_at_depth_four import (DEEPEST,
                                                          _carried_three_times)
from etl.tests.test_the_latin_carry_below_a_carry import _survey

PAST = ("Pro Galfrido de Lucy. Mandatum est vicecomiti Suthamptonie quod"
        " permittat Galfridum de Lucy habere mercatum suum apud Stokes sicut"
        " habere consuevit. Teste ut supra.")


def _carried_four_times(tmp_path, monkeypatch, *more):
    """dated-2 dated by its own clause; undated-3 to -6 its carries in turn
    (depths one to four), written round by round as runs 33, 38, 39 and 40
    wrote them; undated-7 below them, undated (and `more` after it)."""
    conn, ledger, stream = _carried_three_times(tmp_path, monkeypatch,
                                                DEEPEST, *more)
    carries = latinday.carries_below(conn, ledger, depth=4)
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
    assert got["slugs"] == ["undated-6"], got["slugs"]
    assert latinday.apply(conn, got["cells"], ledger) == 4
    return conn, ledger, stream


def test_depth_five_is_the_default_the_date_gate_asks(tmp_path, monkeypatch):
    conn, ledger, stream = _carried_four_times(tmp_path, monkeypatch)
    assert latinday.DEPTH == 5 == MAX_INHERIT_DEPTH
    assert latinday.carries_below(conn, ledger) == {
        "undated-3": "dated-2", "undated-4": "undated-3",
        "undated-5": "undated-4", "undated-6": "undated-5"}
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert got["slugs"] == ["undated-7"]
    assert got["classes"][latinday.CARRIED_BELOW_A_CHAIN] == 1
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"entry_date": "1217-03-07", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}
    why = got["cells"][0]["why"]
    assert latinday.carried_from(why) == "undated-6"
    assert "going back to dated-2" in why


def test_asked_at_depth_four_nothing_below_four_carries_is_dated(
        tmp_path, monkeypatch):
    conn, ledger, stream = _carried_four_times(tmp_path, monkeypatch)
    carries = latinday.carries_below(conn, ledger, depth=4)
    assert "undated-6" not in carries
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
    assert got["slugs"] == []
    # refused by the default too; named so without the other scan (the
    # default names a carry past a report's depth the parser's: TODO.md)
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger,
                  twin_scan=False)
    assert got["slugs"] == []
    assert got["classes"][latinday.CARRY_ABOVE] == 1


def test_written_depth_five_proposes_nothing_again_and_six_never(
        tmp_path, monkeypatch):
    conn, ledger, stream = _carried_four_times(tmp_path, monkeypatch, PAST)
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert got["slugs"] == ["undated-7"]
    assert latinday.apply(conn, got["cells"], ledger) == 4
    # the carry gate walks it to its root at depth five, the parser's own
    # last `inferred` depth, so it is not too deep
    chains = latinday.carry_chains(conn, ledger)
    assert chains["depths"] == {1: 1, 2: 1, 3: 1, 4: 1, 5: 1}
    assert chains["too_deep"] == []
    # a carry at depth five is no witness by default: undated-8, below it,
    # would be depth six, past the parser's own carry, and the default
    # proposes nothing again
    assert "undated-7" not in latinday.carries_below(conn, ledger)
    again = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert again["slugs"] == []
    # the default (with the other scan, run 58) names it past the depth
    assert again["classes"][latinday.CARRY_DEEP] == 1
    again = _survey(conn, stream, monkeypatch, ledger=ledger, twin_scan=False)
    assert again["slugs"] == []
    assert again["classes"][latinday.CARRY_ABOVE] == 1
    # only a report may ask past it
    assert latinday.carries_below(conn, ledger, depth=6)["undated-7"] \
        == "undated-6"


def test_a_link_put_back_breaks_depth_five_below_it(tmp_path, monkeypatch):
    conn, ledger, stream = _carried_four_times(tmp_path, monkeypatch)
    # depth three's carry put back: depths one and two still stand
    conn.execute("UPDATE entries SET entry_date = NULL, year = NULL,"
                 " month = NULL WHERE slug = 'undated-5'")
    assert latinday.carries_below(conn, ledger) == {
        "undated-3": "dated-2", "undated-4": "undated-3"}
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert "undated-7" not in got["slugs"]


def test_depth_five_writes_through_the_command(tmp_path, monkeypatch,
                                               capsys):
    conn, ledger, stream = _carried_four_times(tmp_path, monkeypatch)
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    conn.commit()
    conn.close()
    monkeypatch.setattr(latinday, "spans_by_volume_code", lambda codes: {})
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: stream)
    # a depth below the default, or past the parser's own, is a report
    before = open(ledger).read(), os.path.getmtime(db)
    for depth in ("4", "6"):
        assert latinday.main([db, "--depth", depth, "--apply", "--cache",
                              "/nowhere", "--ledger", ledger]) == 2, depth
    assert (open(ledger).read(), os.path.getmtime(db)) == before
    assert latinday.main([db, "--apply", "--cache", "/nowhere",
                          "--ledger", ledger]) == 0
    assert "wrote 4 cells" in capsys.readouterr().out
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT entry_date FROM entries WHERE slug ="
                         " 'undated-7'").fetchone()[0] == "1217-03-07"
        assert latinday.carry_chains(c, ledger)["depths"] == {
            1: 1, 2: 1, 3: 1, 4: 1, 5: 1}
