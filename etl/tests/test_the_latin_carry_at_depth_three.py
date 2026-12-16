"""A Latin writ whose own clause reads "Teste ut supra" below a carry of a
carry (depth three) is dated as it: run 38's report (`--depth 3`), the
default from run 39 (`latinday.DEPTH`), in the same commit as the ledger
holding depth three's 63, since the date gate asks the default survey and
fails on any row it would write that the ledger does not hold; since run 40
the default is four, which reaches depth three too. Each depth
is a round: a carry AT the depth asked is no witness. The parser carries
"ut supra" as `inferred` to `MAX_INHERIT_DEPTH` (5)."""
import os
import sqlite3

from etl import latinday
from etl.tests.test_the_latin_carry import ABOVE, BELOW, _stream
from etl.tests.test_the_latin_carry_below_a_carry import (LOWER, LOWEST,
                                                          _carried_once,
                                                          _survey)


def _carried_twice(tmp_path, monkeypatch):
    """dated-2 dated by its own clause, undated-3 its carry (depth one),
    undated-4 a carry of that (depth two), undated-5 below it, undated."""
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER, LOWEST)
    stream = _stream(ABOVE, BELOW, LOWER, LOWEST)
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert got["slugs"] == ["undated-4"]
    assert latinday.apply(conn, got["cells"], ledger) == 4
    return conn, ledger, stream


def test_the_default_depth_is_within_the_parsers_own(tmp_path):
    # a carry past MAX_INHERIT_DEPTH is uncertain to the parser, and the
    # carry gate fails one that says inferred: raising DEPTH past it would
    # write rows the gate fails only after the write (the run 39 review)
    from etl.aalt.parse_latin import MAX_INHERIT_DEPTH
    assert 2 <= latinday.DEPTH <= MAX_INHERIT_DEPTH


def test_the_default_depth_the_date_gate_asks_reaches_depth_three(
        tmp_path, monkeypatch):
    conn, ledger, stream = _carried_twice(tmp_path, monkeypatch)
    assert latinday.DEPTH >= 3
    assert latinday.carries_below(conn, ledger) == {
        "undated-3": "dated-2", "undated-4": "undated-3"}
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert got["slugs"] == ["undated-5"]
    assert got["classes"][latinday.CARRIED_BELOW_A_CHAIN] == 1


def test_asked_at_depth_two_nothing_below_two_carries_is_dated(
        tmp_path, monkeypatch):
    conn, ledger, stream = _carried_twice(tmp_path, monkeypatch)
    carries = latinday.carries_below(conn, ledger, depth=2)
    assert carries == {"undated-3": "dated-2"}
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
    assert got["slugs"] == []
    # refused by the default too; named so without the other scan (the
    # default names a carry past a report's depth the parser's: TODO.md)
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger,
                  twin_scan=False)
    assert got["slugs"] == []
    assert got["classes"][latinday.CARRY_ABOVE] == 1


def test_depth_three_dates_the_writ_below_a_carry_of_a_carry(
        tmp_path, monkeypatch):
    conn, ledger, stream = _carried_twice(tmp_path, monkeypatch)
    carries = latinday.carries_below(conn, ledger, depth=3)
    assert carries == {"undated-3": "dated-2", "undated-4": "undated-3"}
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
    assert got["slugs"] == ["undated-5"]
    assert got["classes"][latinday.CARRIED_BELOW_A_CHAIN] == 1
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"entry_date": "1217-03-07", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}
    why = got["cells"][0]["why"]
    assert latinday.carried_from(why) == "undated-4"
    assert "itself a carry" in why and "going back to dated-2" in why
    # written, the carry gate walks it to its root at depth three
    assert latinday.apply(conn, got["cells"], ledger) == 4
    assert latinday.carry_chains(conn, ledger)["depths"] == {1: 1, 2: 1, 3: 1}
    # and depth three proposes nothing again: a carry at depth three is
    # no witness at depth three, only at four
    again = latinday.carries_below(conn, ledger, depth=3)
    assert again == {"undated-3": "dated-2", "undated-4": "undated-3"}
    assert latinday.carries_below(conn, ledger, depth=4)["undated-5"] \
        == "undated-4"
    assert _survey(conn, stream, monkeypatch, carries=again, ledger=ledger)["slugs"] == []


def test_a_chain_broken_at_its_root_is_no_witness_at_any_depth(
        tmp_path, monkeypatch):
    conn, ledger, _ = _carried_twice(tmp_path, monkeypatch)
    conn.execute("UPDATE entries SET entry_date = '1217-03-08'"
                 " WHERE slug = 'dated-2'")
    assert latinday.carries_below(conn, ledger, depth=3) == {}
    assert latinday.carries_below(conn, ledger, depth=5) == {}


def test_a_link_no_longer_directly_above_breaks_the_chain_below_it(
        tmp_path, monkeypatch):
    conn, ledger, _ = _carried_twice(tmp_path, monkeypatch)
    # undated-4 moved away from under undated-3: depth one still stands
    conn.execute("UPDATE entries SET entry_order = 40 WHERE slug = 'undated-4'")
    assert latinday.carries_below(conn, ledger, depth=3) == {
        "undated-3": "dated-2"}


def test_a_depth_other_than_the_default_is_a_report(tmp_path, monkeypatch):
    conn, ledger, _ = _carried_twice(tmp_path, monkeypatch)
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    conn.commit()
    before = open(ledger).read(), os.path.getmtime(db)
    assert latinday.DEPTH not in (2, 3, 4, 6)
    for argv in ([db, "--depth", "2", "--apply", "--ledger", ledger],
                 [db, "--depth", "3", "--apply", "--ledger", ledger],
                 [db, "--depth", "4", "--apply", "--ledger", ledger],
                 [db, "--depth", "6", "--apply", "--ledger", ledger],
                 [db, "--depth", "2", "--revert", "--ledger", ledger],
                 [db, "--depth", "1", "--ledger", ledger]):
        assert latinday.main(argv) == 2, argv
    assert (open(ledger).read(), os.path.getmtime(db)) == before


def test_the_default_depth_writes_through_the_command(tmp_path, monkeypatch,
                                                      capsys):
    conn, ledger, stream = _carried_twice(tmp_path, monkeypatch)
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    conn.commit()
    conn.close()
    monkeypatch.setattr(latinday, "spans_by_volume_code", lambda codes: {})
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: stream)
    assert latinday.main([db, "--apply", "--cache", "/nowhere",
                          "--ledger", ledger]) == 0
    assert "wrote 4 cells" in capsys.readouterr().out
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT entry_date FROM entries WHERE slug ="
                         " 'undated-5'").fetchone()[0] == "1217-03-07"
    # written, the gate walks it to its root at depth three (that depth
    # three then proposes nothing again is the test above's)
    with sqlite3.connect(db) as c:
        assert latinday.carry_chains(c, ledger)["depths"] == {1: 1, 2: 1,
                                                              3: 1}
