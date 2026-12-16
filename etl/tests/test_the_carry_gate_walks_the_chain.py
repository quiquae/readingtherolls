"""The carry gate walks each carry's chain back to the writ dated by its own
clause.

A carry of a carry (depth two, run 35's 89) copies the date of a carry,
which copies a writ dated by its own clause. The gate asked only each
carry's own writ above, so when the root was put back it named the first
carry below it and passed the second, whose own writ above still holds the
date: its count, and the cut its remedy asks for, left out every carry
below a broken link (the run 35 review). `latinday.carry_chains` asks every
link, names the link that broke, and counts each carry at its depth."""
import sqlite3

from etl import latinday, verify
from etl.tests.test_the_latin_carry_after_its_clause import (_carry_row,
                                                              _ledger)

D = "1217-03-07"


def _chain(dates, confs=None):
    """root-1 dated by its own clause, then carry-2, carry-3, ... each
    below the one before, holding `dates` in that order."""
    confs = confs or ["inferred"] * len(dates)
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
                 " entry_date TEXT, date_confidence TEXT)")
    slugs = ["root-1"] + [f"carry-{i}" for i in range(2, len(dates) + 1)]
    conn.executemany("INSERT INTO entries VALUES (?, ?, ?, ?)",
                     [(i, s, d, c) for i, (s, d, c)
                      in enumerate(zip(slugs, dates, confs), start=1)])
    return conn, slugs


def _rows(slugs):
    """The ledger rows that wrote each carry from the writ above it."""
    return [_carry_row(below, above, D)
            for above, below in zip(slugs, slugs[1:])]


def test_an_unbroken_chain_counts_each_carry_at_its_depth(tmp_path):
    conn, slugs = _chain([D, D, D, D])
    got = latinday.carry_chains(conn, _ledger(tmp_path, _rows(slugs)))
    assert got["carries"] == 3
    assert got["loose"] == []
    assert got["depths"] == {1: 1, 2: 1, 3: 1}
    assert got["below_a_break"] == 0


def test_a_carry_below_a_broken_link_is_loose_too(tmp_path):
    # the root put back: the carry directly below it copies nothing now,
    # and so does every carry below that one, though each one's own writ
    # above still holds the date
    conn, slugs = _chain([None, D, D, D], ["uncertain"] + ["inferred"] * 3)
    path = _ledger(tmp_path, _rows(slugs))
    got = latinday.carries_held(conn, path)
    assert got["loose"] == [("carry-2", "root-1", D, None, "uncertain"),
                            ("carry-3", "root-1", D, None, "uncertain"),
                            ("carry-4", "root-1", D, None, "uncertain")]
    chains = latinday.carry_chains(conn, path)
    assert chains["below_a_break"] == 2
    assert chains["depths"] == {}


def test_the_link_that_broke_is_named_not_the_writ_directly_above(tmp_path):
    # a carry in the middle doubted: the carry below it is loose by that
    # link; the doubted carry still copies its own chain's date, and is
    # counted at its depth
    conn, slugs = _chain([D, D, D, D],
                         ["inferred", "inferred", "uncertain", "inferred"])
    got = latinday.carry_chains(conn, _ledger(tmp_path, _rows(slugs)))
    assert got["loose"] == [("carry-4", "carry-3", D, D, "uncertain")]
    assert got["depths"] == {1: 1, 2: 1}
    assert got["below_a_break"] == 0


def test_a_chain_that_returns_to_itself_is_loose(tmp_path):
    # two carries each naming the other as its writ above reach no writ
    # dated by its own clause: neither is a witness, and the walk ends
    conn, _ = _chain([D, D, D])
    rows = [_carry_row("carry-2", "carry-3", D),
            _carry_row("carry-3", "carry-2", D)]
    got = latinday.carry_chains(conn, _ledger(tmp_path, rows))
    assert sorted(x[0] for x in got["loose"]) == ["carry-2", "carry-3"]
    assert got["depths"] == {}


def test_carries_held_keeps_its_keys(tmp_path):
    # carries_below and the earlier tests read carries_held's own keys
    conn, slugs = _chain([D, D])
    got = latinday.carries_held(conn, _ledger(tmp_path, _rows(slugs)))
    assert got == {"carries": 1, "loose": [], "not_held": [], "absent": 0}


def _gate(conn, path, monkeypatch):
    monkeypatch.setattr(latinday, "LEDGER", path)
    ck = verify.Checks()
    verify.check_every_latin_carry_still_copies_its_writ_above(conn, ck)
    assert len(ck.results) == 1
    return ck.results[0]


def test_the_gate_counts_the_carries_below_a_broken_link(tmp_path,
                                                         monkeypatch):
    conn, slugs = _chain([None, D, D], ["uncertain", "inferred", "inferred"])
    got = _gate(conn, _ledger(tmp_path, _rows(slugs)), monkeypatch)
    assert got[0] == verify.FAIL
    assert "2 of 2" in got[2]
    assert "1 of them only because a carry above them no longer does" \
        in got[2]


def test_the_gate_names_each_depth_when_it_passes(tmp_path, monkeypatch):
    conn, slugs = _chain([D, D, D])
    got = _gate(conn, _ledger(tmp_path, _rows(slugs)), monkeypatch)
    assert got[0] == verify.PASS
    assert "all 2 carries" in got[2]
    assert "1 at depth 1, 1 at depth 2" in got[2]


def test_a_carry_past_the_parsers_own_depth_is_too_deep(tmp_path):
    # the parser's own carries are inferred to MAX_INHERIT_DEPTH and
    # uncertain past it (run 39: the write went past depth two)
    from etl.aalt.parse_latin import MAX_INHERIT_DEPTH
    deep = MAX_INHERIT_DEPTH + 1
    conn, slugs = _chain([D] * (deep + 1))
    got = latinday.carry_chains(conn, _ledger(tmp_path, _rows(slugs)))
    assert got["loose"] == []
    assert got["depths"][deep] == 1
    assert got["too_deep"] == [(slugs[-1], deep)]


def test_a_carry_at_the_parsers_own_depth_is_not_too_deep(tmp_path):
    from etl.aalt.parse_latin import MAX_INHERIT_DEPTH
    conn, slugs = _chain([D] * (MAX_INHERIT_DEPTH + 1))
    got = latinday.carry_chains(conn, _ledger(tmp_path, _rows(slugs)))
    assert got["depths"][MAX_INHERIT_DEPTH] == 1
    assert got["too_deep"] == []


def test_a_carry_past_the_depth_the_corpus_calls_uncertain_is_not(tmp_path):
    from etl.aalt.parse_latin import MAX_INHERIT_DEPTH
    deep = MAX_INHERIT_DEPTH + 1
    conn, slugs = _chain([D] * (deep + 1),
                         ["inferred"] * deep + ["uncertain"])
    got = latinday.carry_chains(conn, _ledger(tmp_path, _rows(slugs)))
    assert got["loose"] == []
    assert got["too_deep"] == []


def test_the_gate_fails_a_carry_past_the_parsers_own_depth(tmp_path,
                                                           monkeypatch):
    from etl.aalt.parse_latin import MAX_INHERIT_DEPTH
    deep = MAX_INHERIT_DEPTH + 1
    conn, slugs = _chain([D] * (deep + 1))
    got = _gate(conn, _ledger(tmp_path, _rows(slugs)), monkeypatch)
    assert got[0] == verify.FAIL
    assert f"1 of {deep}" in got[2]
    assert f"{slugs[-1]}, at depth {deep}" in got[2]
    # at the parser's own depth the same chain passes
    conn, slugs = _chain([D] * deep)
    got = _gate(conn, _ledger(tmp_path, _rows(slugs)), monkeypatch)
    assert got[0] == verify.PASS
