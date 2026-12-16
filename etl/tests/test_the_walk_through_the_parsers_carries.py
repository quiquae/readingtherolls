"""GAP 1, run 58: the carry gate and `carries_below` walk the carries the
parser wrote at ingest.

Run 56 (under --twin-scan) dates a writ whose writ above is a carry the
PARSER wrote at ingest, its chain walked through the parser's carries to a
writ dated by its own clause, and its ledger row names that chain. Two
readers of the ledger did not walk it. The carry gate (`carry_chains`) took
the parser's carry as the ROOT, so it counted the row at depth one, asked
nothing above it, and its depth check could not see a chain deeper than
five through the parser's links. And `carries_below` asked the writ above
to hold a date text, so no writ below one of those rows could be dated: run
57's fixpoint left 12 so, refused as "a writ of its chain was dated by a
later pass's ledger". Both walk on through the corpus now (`parser_links`),
each link holding the date as inferred, the depth counted through it. And a
writ below a carry this pass wrote at the parser's own depth, which had been
named PC_NOT_PARSERS, is named CARRY_DEEP: run 57's three such stand below
this pass's own chains of five, with no carry of the parser's above them."""
import sqlite3

import pytest

from etl import latinday, verify
from etl.aalt import parse_latin
from etl.tests.test_the_latin_carry import ABOVE, BELOW, _stream
from etl.tests.test_the_latin_carry_after_its_clause import (_carry_row,
                                                              _ledger)
from etl.tests.test_the_latin_carry_below_the_parsers import (LINKS, _carry,
                                                              _scan)
from etl.tests.test_the_latin_carry_below_the_parsers import _rows as _rows56
from etl.tests.test_the_latin_carry_below_the_parsers import \
    _survey as _survey56
from etl.tests.test_the_latin_day_spelled_as_a_word import (_corpus, _dated,
                                                             _undated)

D = "1217-03-07"
ROOT = ("root-1", D, "vij die Marcii", "inferred")


def _vol(rows):
    """One volume holding `rows` in this order, each (slug, entry_date,
    raw_date_text, date_confidence): what the gate and the levels read."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
                 " volume_id INTEGER, entry_order INTEGER, entry_date TEXT,"
                 " raw_date_text TEXT, date_confidence TEXT)")
    conn.executemany("INSERT INTO entries VALUES (?, ?, 1, ?, ?, ?, ?)",
                     [(i, s, i, d, t, c) for i, (s, d, t, c)
                      in enumerate(rows, start=1)])
    return conn


def _p(i, date=D, conf="inferred"):
    """A carry the parser wrote at ingest: dated, no date text."""
    return (f"p-{i}", date, None, conf)


def _c(i, date=D, conf="inferred"):
    """A carry this pass wrote: dated, no date text."""
    return (f"c-{i}", date, None, conf)


def _parsers_row(slug, above, n, root="root-1", new=D, status="acted"):
    """A ledger row as run 56 writes one: its writ above is a carry the
    parser wrote, one of `n` such going back to `root`."""
    return {"table": "entries", "row_id": "9", "slug": slug,
            "column": "entry_date", "old": "", "new": new, "status": status,
            "why": ("its clause reads 'Teste ut supra'; the writ directly"
                    f" above it, {above}, is dated {new} as a carry the parser"
                    f" wrote at ingest, one of {n} such above it going back to"
                    f" {root}, which is dated by its own clause, the row"
                    f" standing {n + 1} writs below it, and the book's other"
                    " scan, read again (x), holds nothing between them"),
            "proposed_by": "etl.latinday", "decided_by": "etl.latinday",
            "note": ""}


# --- the why the gate reads ----------------------------------------------------

def test_the_why_run_56_writes_names_its_chain(tmp_path):
    rows, _ = _rows56()
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey56(conn, _scan(), twin_scan=True)
    assert latinday.parser_named(got["cells"][0]["why"]) == (1, "dated-2")
    # no other carry's row reads as one
    assert latinday.parser_named(_carry_row("c-2", "root-1", D)["why"]) is None
    assert latinday.parser_named(_parsers_row("c-3", "p-2", 2)["why"]) == (
        2, "root-1")


# --- the gate ------------------------------------------------------------------

def test_a_carry_below_the_parsers_carry_counts_its_links(tmp_path):
    conn = _vol([ROOT, _p(2), _c(3)])
    got = latinday.carry_chains(
        conn, _ledger(tmp_path, [_parsers_row("c-3", "p-2", 1)]))
    assert got["loose"] == []
    assert got["depths"] == {2: 1}        # main's code counted it at depth 1
    assert got["depth_of"] == {"c-3": 2}


def test_a_carry_of_it_counts_through_the_parsers_links(tmp_path):
    conn = _vol([ROOT, _p(2), _p(3), _c(4), _c(5)])
    path = _ledger(tmp_path, [_parsers_row("c-4", "p-3", 2),
                              _carry_row("c-5", "c-4", D)])
    got = latinday.carry_chains(conn, path)
    assert got["loose"] == []
    assert got["depth_of"] == {"c-4": 3, "c-5": 4}


@pytest.mark.parametrize("at", ["p-2", "p-3"])
def test_a_parsers_carry_moved_loosens_every_carry_below_it(tmp_path, at):
    # the carry's own writ above (p-3), or a link above that (p-2), holds
    # another date now: both carries below are loose, by that writ
    rows = [ROOT, _p(2), _p(3), _c(4), _c(5)]
    rows[int(at[-1]) - 1] = (at, "1217-03-08", None, "inferred")
    path = _ledger(tmp_path, [_parsers_row("c-4", "p-3", 2),
                              _carry_row("c-5", "c-4", D)])
    got = latinday.carry_chains(_vol(rows), path)
    assert sorted(x[0] for x in got["loose"]) == ["c-4", "c-5"]
    assert {x[1] for x in got["loose"]} == {at}
    assert got["below_a_break"] == (2 if at == "p-2" else 1)
    assert got["depth_of"] == {}


def test_a_parsers_carry_marked_uncertain_loosens_it(tmp_path):
    conn = _vol([ROOT, _p(2, conf="uncertain"), _p(3), _c(4)])
    got = latinday.carry_chains(
        conn, _ledger(tmp_path, [_parsers_row("c-4", "p-3", 2)]))
    assert got["loose"] == [("c-4", "p-2", D, D, "uncertain")]


def test_an_uncertain_root_loosens_it(tmp_path):
    conn = _vol([("root-1", D, "vij die Marcii", "uncertain"), _p(2), _c(3)])
    got = latinday.carry_chains(
        conn, _ledger(tmp_path, [_parsers_row("c-3", "p-2", 1)]))
    assert got["loose"] == [("c-3", "root-1", D, D, "uncertain")]
    assert got["below_a_break"] == 1


def test_a_root_holding_another_date_loosens_it(tmp_path):
    # its links still hold the date the carry copied; the root does not
    conn = _vol([("root-1", "1217-03-08", "viij die Marcii", "inferred"),
                 _p(2), _c(3)])
    got = latinday.carry_chains(
        conn, _ledger(tmp_path, [_parsers_row("c-3", "p-2", 1)]))
    assert got["loose"] == [("c-3", "root-1", D, "1217-03-08", "inferred")]


def test_the_walk_stops_at_an_undated_writ(tmp_path):
    conn = _vol([("root-1", None, None, "uncertain"), _p(2), _p(3)])
    links, root, stop = latinday.parser_links(conn, "p-3")
    assert [x[0] for x in links] == ["p-3", "p-2"]
    assert root is None
    assert stop == ("root-1", None, "uncertain")
    # a slug the corpus does not hold walks nowhere
    assert latinday.parser_links(conn, "p-9") == ([], None, None)
    links, root, stop = latinday.parser_links(_vol([ROOT, _p(2)]), "p-2")
    assert [x[0] for x in links] == ["p-2"] and stop is None
    assert root == ("root-1", D, "inferred")


def test_a_root_put_back_leaves_the_walk_no_root(tmp_path):
    conn = _vol([("root-1", None, None, "uncertain"), _p(2), _c(3)])
    got = latinday.carry_chains(
        conn, _ledger(tmp_path, [_parsers_row("c-3", "p-2", 1)]))
    assert got["loose"] == [("c-3", "root-1", D, None, "uncertain")]


def test_a_chain_at_the_head_of_its_volume_reaches_no_root(tmp_path):
    conn = _vol([_p(1), _c(2)])
    got = latinday.carry_chains(
        conn, _ledger(tmp_path, [_parsers_row("c-2", "p-1", 1)]))
    assert [x[0] for x in got["loose"]] == ["c-2"]
    assert got["depth_of"] == {}


def test_a_walk_ending_at_another_root_than_written_loosens_it(tmp_path):
    conn = _vol([ROOT, _p(2), _c(3)])
    got = latinday.carry_chains(conn, _ledger(
        tmp_path, [_parsers_row("c-3", "p-2", 1, root="root-9")]))
    assert got["loose"] == [("c-3", "root-1", D, D, "inferred")]


def test_another_number_of_links_than_written_loosens_it(tmp_path):
    conn = _vol([ROOT, _p(2), _c(3)])
    got = latinday.carry_chains(
        conn, _ledger(tmp_path, [_parsers_row("c-3", "p-2", 2)]))
    assert got["loose"] == [("c-3", "root-1", D, D, "inferred")]


def test_a_chain_past_the_parsers_depth_through_its_links_is_too_deep(
        tmp_path):
    deep = parse_latin.MAX_INHERIT_DEPTH + 1
    links = deep - 1
    rows = [ROOT] + [_p(2 + k) for k in range(links)] + [_c(2 + links)]
    path = _ledger(tmp_path, [_parsers_row(f"c-{2 + links}",
                                           f"p-{1 + links}", links)])
    got = latinday.carry_chains(_vol(rows), path)
    assert got["loose"] == []
    assert got["too_deep"] == [(f"c-{2 + links}", deep)]
    # one link fewer stands at the parser's own depth, and passes
    rows = [ROOT] + [_p(2 + k) for k in range(links - 1)] + [_c(1 + links)]
    path = _ledger(tmp_path, [_parsers_row(f"c-{1 + links}", f"p-{links}",
                                           links - 1)])
    got = latinday.carry_chains(_vol(rows), path)
    assert got["too_deep"] == []
    assert got["depth_of"] == {f"c-{1 + links}": deep - 1}


def _gate(conn, path, monkeypatch):
    monkeypatch.setattr(latinday, "LEDGER", path)
    ck = verify.Checks()
    verify.check_every_latin_carry_still_copies_its_writ_above(conn, ck)
    assert len(ck.results) == 1
    return ck.results[0]


def test_the_gate_names_the_depth_through_the_parsers(tmp_path, monkeypatch):
    conn = _vol([ROOT, _p(2), _c(3)])
    got = _gate(conn, _ledger(tmp_path, [_parsers_row("c-3", "p-2", 1)]),
                monkeypatch)
    assert got[0] == verify.PASS
    assert "1 at depth 2" in got[2]


def test_the_gate_fails_a_carry_whose_parsers_chain_broke(tmp_path,
                                                         monkeypatch):
    conn = _vol([ROOT, _p(2, date="1217-03-08"), _p(3), _c(4)])
    got = _gate(conn, _ledger(tmp_path, [_parsers_row("c-4", "p-3", 2)]),
                monkeypatch)
    assert got[0] == verify.FAIL
    assert "1 of 1" in got[2] and "first: c-4 holds" in got[2]


# --- the levels a writ below may be dated from ------------------------------

def test_a_carry_below_the_parsers_is_a_writ_above_at_its_depth(tmp_path):
    conn = _vol([ROOT, _p(2), _c(3), _c(4)])
    path = _ledger(tmp_path, [_parsers_row("c-3", "p-2", 1),
                              _carry_row("c-4", "c-3", D)])
    levels = latinday.carry_levels(conn, path)
    assert levels == {"c-3": ("p-2", 2), "c-4": ("c-3", 3)}
    assert latinday.carries_below(conn, path) == {"c-3": "p-2", "c-4": "c-3"}
    assert latinday.carries_below(conn, path, depth=3) == {"c-3": "p-2"}
    assert latinday.carries_below(conn, path, depth=2) == {}
    assert latinday.too_deep_to_carry(levels) == frozenset()


def test_a_carry_at_the_parsers_own_depth_is_too_deep_to_carry(tmp_path):
    links = parse_latin.MAX_INHERIT_DEPTH - 1           # the carry stands 5
    rows = [ROOT] + [_p(2 + k) for k in range(links)] + [_c(2 + links)]
    slug = f"c-{2 + links}"
    path = _ledger(tmp_path, [_parsers_row(slug, f"p-{1 + links}", links)])
    conn = _vol(rows)
    levels = latinday.carry_levels(conn, path)
    assert levels == {slug: (f"p-{1 + links}", parse_latin.MAX_INHERIT_DEPTH)}
    assert latinday.carries_below(conn, path) == {}
    assert latinday.too_deep_to_carry(levels) == {slug}


def test_no_level_for_a_carry_whose_parsers_chain_broke(tmp_path):
    conn = _vol([("root-1", D, "vij die Marcii", "uncertain"), _p(2), _c(3),
                 _c(4)])
    path = _ledger(tmp_path, [_parsers_row("c-3", "p-2", 1),
                              _carry_row("c-4", "c-3", D)])
    assert latinday.carry_levels(conn, path) == {}


@pytest.mark.parametrize("status", ["withdrawn", "rejected"])
def test_no_level_below_a_withdrawn_carry_of_the_parsers(tmp_path, status):
    conn = _vol([ROOT, _p(2), _c(3), _c(4)])
    path = _ledger(tmp_path, [_parsers_row("c-3", "p-2", 1, status=status),
                              _carry_row("c-4", "c-3", D)])
    assert latinday.carry_levels(conn, path) == {}


def test_a_chain_of_this_pass_alone_keeps_its_levels(tmp_path):
    # the depths before run 58, carries_below's cut the same at every depth
    conn = _vol([ROOT, _c(2), _c(3), _c(4)])
    path = _ledger(tmp_path, [_carry_row("c-2", "root-1", D),
                              _carry_row("c-3", "c-2", D),
                              _carry_row("c-4", "c-3", D)])
    assert latinday.carry_levels(conn, path) == {
        "c-2": ("root-1", 1), "c-3": ("c-2", 2), "c-4": ("c-3", 3)}
    assert latinday.carries_below(conn, path, depth=2) == {"c-2": "root-1"}
    assert latinday.carries_below(conn, path, depth=3) == {
        "c-2": "root-1", "c-3": "c-2"}
    assert len(latinday.carries_below(conn, path)) == 3
    assert latinday.carry_chains(conn, path)["depth_of"] == {
        "c-2": 1, "c-3": 2, "c-4": 3}


# --- the rounds, through the survey -------------------------------------------

WRITS = [
    BELOW,
    ("De robis militum. Rex custodi garderobe sue salutem. Liberes Henrico"
     " de Trubleville quinque ulnas de scarleto ad robam suam. Teste ut"
     " supra."),
    ("Pro Radulfo de Nevill. Mandatum est vicecomiti Lincolnie quod habere"
     " faciat Radulfo de Nevill decem damos de dono regis in parco suo."
     " Teste ut supra."),
]


def _chain(tmp_path, links, writs):
    """dated-1, the root dated-2 (its own clause), `links` carries the
    parser wrote, `writs` undated writs each reading 'Teste ut supra', then
    a writ dated by its own clause; the other scan holds them in order."""
    root = _dated(2, 2, D)
    root = root[:4] + (ABOVE + " 1 HENRY III. 1217.",) + root[5:]
    rows = [_dated(1, 1, "1217-03-05"), root]
    rows += [_carry(3 + k, 3 + k, LINKS[k]) for k in range(links)]
    n = 3 + links
    rows += [_undated(n + k, n + k, WRITS[k]) for k in range(writs)]
    rows.append(_dated(n + writs, n + writs, "1217-03-11"))
    conn = _corpus(tmp_path / "c.db", rows)
    stream = _stream(ABOVE, *LINKS[:links], *WRITS[:writs])
    return conn, [f"undated-{n + k}" for k in range(writs)], stream


def _round(conn, path, stream):
    """One round of the survey under --twin-scan, written through `path`:
    every row this ledger dated is a later pass's to `parser_chain`."""
    got = latinday.survey(
        conn, printed={}, cache=None, ledger=str(path), twin_scan=True,
        other_scan_for=lambda r: ("the_other_scan", stream),
        later_dated=latinday.dated_by_ledgers((str(path),))
        if path.exists() else frozenset())
    if got["cells"]:
        latinday.apply(conn, got["cells"], str(path))
    return got


def _why(got, slug):
    return next(c["why"] for c in got["cells"]
                if c["slug"] == slug and c["column"] == "entry_date")


def test_a_writ_below_a_carry_of_the_parsers_is_dated_in_round_two(tmp_path):
    conn, slugs, stream = _chain(tmp_path, links=1, writs=3)
    path = tmp_path / "ledger.csv"
    first = _round(conn, path, stream)
    assert first["slugs"] == slugs[:1]             # run 56's own
    second = _round(conn, path, stream)
    assert second["slugs"] == slugs[1:2]           # main's code: none
    why = _why(second, slugs[1])
    assert latinday.carried_from(why) == slugs[0]
    assert latinday.parser_named(why) is None
    assert ("as a carry of carry-3, itself a carry the parser wrote at"
            " ingest, its chain of 1 such going back to dated-2") in why
    assert "the row standing 3 writs below it" in why
    third = _round(conn, path, stream)
    assert third["slugs"] == slugs[2:]
    why = _why(third, slugs[2])
    assert (f"as a carry of {slugs[0]}, itself a carry, its chain going back"
            " through 1 carries the parser wrote at ingest to dated-2") in why
    assert "the row standing 4 writs below it" in why
    assert _round(conn, path, stream)["slugs"] == []
    # every row the rounds wrote holds the date, and the gate walks each
    for slug in slugs:
        assert conn.execute("SELECT entry_date FROM entries WHERE slug = ?",
                            (slug,)).fetchone()[0] == D
    chains = latinday.carry_chains(conn, str(path))
    assert chains["loose"] == []
    assert chains["depth_of"] == dict(zip(slugs, (2, 3, 4)))


def test_a_writ_past_the_parsers_depth_is_named_carry_deep(tmp_path):
    # three of the parser's links: run 56's row stands 4 deep, the next 5,
    # and the one below that would stand 6
    conn, slugs, stream = _chain(tmp_path, links=3, writs=3)
    path = tmp_path / "ledger.csv"
    assert _round(conn, path, stream)["slugs"] == slugs[:1]
    assert _round(conn, path, stream)["slugs"] == slugs[1:2]
    last = _round(conn, path, stream)
    assert last["slugs"] == []
    assert last["left"][slugs[2]] == latinday.CARRY_DEEP
    # read without the other scan, it is that survey's refusal, as before
    got = latinday.survey(conn, printed={}, cache=None, ledger=str(path),
                          twin_scan=False)
    assert slugs[2] not in got["left"]
    assert got["classes"][latinday.CARRY_ABOVE] >= 1


def test_a_writ_below_this_passes_own_chain_of_five_is_named_carry_deep(
        tmp_path):
    # run 57's three: no carry of the parser's above them, a chain of this
    # pass's own carries five deep, every one dated by this ledger
    depth = parse_latin.MAX_INHERIT_DEPTH
    root = _dated(2, 2, D)
    root = root[:4] + (ABOVE + " 1 HENRY III. 1217.",) + root[5:]
    rows = [_dated(1, 1, "1217-03-05"), root]
    rows += [_carry(3 + k, 3 + k, LINKS[k]) for k in range(depth)]
    n = 3 + depth
    rows += [_undated(n, n, BELOW), _dated(n + 1, n + 1, "1217-03-11")]
    conn = _corpus(tmp_path / "c.db", rows)
    path = _ledger(tmp_path, [_carry_row(f"carry-{3 + k}",
                                         "dated-2" if k == 0
                                         else f"carry-{2 + k}", D)
                              for k in range(depth)])
    stream = _stream(ABOVE, *LINKS[:depth], BELOW)
    mine = latinday.dated_by_ledgers((path,))
    got = latinday.survey(conn, printed={}, cache=None, ledger=path,
                          twin_scan=True, later_dated=mine,
                          other_scan_for=lambda r: ("the_other_scan", stream))
    assert got["left"][f"undated-{n}"] == latinday.CARRY_DEEP   # was PC_NOT_PARSERS
    assert got["slugs"] == []
