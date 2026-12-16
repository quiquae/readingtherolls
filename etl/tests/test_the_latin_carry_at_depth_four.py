"""A Latin writ whose own clause reads "Teste ut supra" below a carry of a
carry of a carry (depth four) is dated as it: the default from run 40
(`latinday.DEPTH`, 2026-12-05) until run 41 made it five, in the same
commit as the ledger holding depth four's 36, since the date gate asks the default survey and fails on
any row it would write that the ledger does not hold. Each depth is a
round: a carry AT the depth asked is no witness, so a write at four
proposes nothing again, and the writ below a depth-four carry waits for
depth five. The parser carries "ut supra" as `inferred` to
`MAX_INHERIT_DEPTH` (5)."""
import os
import sqlite3

from etl import latinday
from etl.tests.test_the_latin_carry import ABOVE, BELOW, _stream
from etl.tests.test_the_latin_carry_below_a_carry import (LOWER, LOWEST,
                                                          _carried_once,
                                                          _survey)

DEEPER = ("De bosco dato. Mandatum est custodi foreste de Windlesores quod"
          " faciat habere abbati de Radinges decem fusta ad reparacionem"
          " grangie sue, de dono regis. Teste ut supra.")
DEEPEST = ("Pro Ricardo de Clifford. Mandatum est baronibus de Scaccario"
           " quod Ricardum quietum esse faciant de quadraginta solidis quos"
           " regi debuit pro fine suo. Teste ut supra.")


def _carried_three_times(tmp_path, monkeypatch, *more):
    """dated-2 dated by its own clause; undated-3, -4 and -5 its carries in
    turn (depths one to three), written round by round as runs 33, 38 and
    39 wrote them; undated-6 below them, undated (and `more` after it)."""
    below = (LOWER, LOWEST, DEEPER) + more
    conn, ledger = _carried_once(tmp_path, monkeypatch, *below)
    stream = _stream(ABOVE, BELOW, *below)
    for depth, slug in ((2, "undated-4"), (3, "undated-5")):
        carries = latinday.carries_below(conn, ledger, depth=depth)
        got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
        assert got["slugs"] == [slug], (depth, got["slugs"])
        assert latinday.apply(conn, got["cells"], ledger) == 4
    return conn, ledger, stream


def test_depth_four_is_the_default_the_date_gate_asks(tmp_path, monkeypatch):
    conn, ledger, stream = _carried_three_times(tmp_path, monkeypatch)
    assert latinday.DEPTH >= 4
    assert latinday.carries_below(conn, ledger) == {
        "undated-3": "dated-2", "undated-4": "undated-3",
        "undated-5": "undated-4"}
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert got["slugs"] == ["undated-6"]
    assert got["classes"][latinday.CARRIED_BELOW_A_CHAIN] == 1
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"entry_date": "1217-03-07", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}
    why = got["cells"][0]["why"]
    assert latinday.carried_from(why) == "undated-5"
    assert "going back to dated-2" in why


def test_asked_at_depth_three_nothing_below_three_carries_is_dated(
        tmp_path, monkeypatch):
    conn, ledger, stream = _carried_three_times(tmp_path, monkeypatch)
    carries = latinday.carries_below(conn, ledger, depth=3)
    assert carries == {"undated-3": "dated-2", "undated-4": "undated-3"}
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
    assert got["slugs"] == []
    # refused by the default too; named so without the other scan (the
    # default names a carry past a report's depth the parser's: TODO.md)
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger,
                  twin_scan=False)
    assert got["slugs"] == []
    assert got["classes"][latinday.CARRY_ABOVE] == 1


def test_written_depth_four_proposes_nothing_again(tmp_path, monkeypatch):
    conn, ledger, stream = _carried_three_times(tmp_path, monkeypatch,
                                                DEEPEST)
    carries = latinday.carries_below(conn, ledger, depth=4)
    got = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
    assert got["slugs"] == ["undated-6"]
    assert latinday.apply(conn, got["cells"], ledger) == 4
    # the carry gate walks it to its root at depth four
    assert latinday.carry_chains(conn, ledger)["depths"] == {
        1: 1, 2: 1, 3: 1, 4: 1}
    # a carry at depth four is no witness at four: undated-7, below it,
    # waits for depth five, and a write at four proposes nothing again
    carries = latinday.carries_below(conn, ledger, depth=4)
    assert "undated-6" not in carries
    again = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
    assert again["slugs"] == []
    # refused by the default too; named so without the other scan (the
    # default names a carry past a report's depth the parser's: TODO.md)
    again = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger,
                    twin_scan=False)
    assert again["slugs"] == []
    assert again["classes"][latinday.CARRY_ABOVE] == 1
    assert latinday.carries_below(conn, ledger, depth=5)["undated-6"] \
        == "undated-5"


def test_a_link_put_back_breaks_depth_four_below_it(tmp_path, monkeypatch):
    conn, ledger, stream = _carried_three_times(tmp_path, monkeypatch)
    # depth two's carry put back: depth one still stands, nothing below it
    conn.execute("UPDATE entries SET entry_date = NULL, year = NULL,"
                 " month = NULL WHERE slug = 'undated-4'")
    assert latinday.carries_below(conn, ledger) == {"undated-3": "dated-2"}
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert "undated-6" not in got["slugs"]


def test_depth_four_writes_through_the_command(tmp_path, monkeypatch,
                                               capsys):
    conn, ledger, stream = _carried_three_times(tmp_path, monkeypatch)
    db = conn.execute("PRAGMA database_list").fetchone()[2]
    conn.commit()
    conn.close()
    monkeypatch.setattr(latinday, "spans_by_volume_code", lambda codes: {})
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: stream)
    # another depth is a report, writing nothing
    before = open(ledger).read(), os.path.getmtime(db)
    assert latinday.main([db, "--depth", "3", "--apply", "--cache",
                          "/nowhere", "--ledger", ledger]) == 2
    assert (open(ledger).read(), os.path.getmtime(db)) == before
    assert latinday.main([db, "--apply", "--cache", "/nowhere",
                          "--ledger", ledger]) == 0
    assert "wrote 4 cells" in capsys.readouterr().out
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT entry_date FROM entries WHERE slug ="
                         " 'undated-6'").fetchone()[0] == "1217-03-07"
        assert latinday.carry_chains(c, ledger)["depths"] == {
            1: 1, 2: 1, 3: 1, 4: 1}
