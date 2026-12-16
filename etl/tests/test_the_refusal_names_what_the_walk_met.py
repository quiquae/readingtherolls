"""GAP 1, run 62 (run 60's review): a refusal names the writ the walk met.

Since run 60 the default survey walks a carry the parser wrote at ingest up
to its root (`parser_chain`). Where the writ DIRECTLY above a "ut supra" row
was dated by a later pass's ledger, the walk refused it as PC_NOT_PARSERS,
"left, a carry the parser wrote above it: a writ of its chain was dated by
a later pass's ledger": false of the writ it met, which is no carry of the
parser's. On the served corpus of 9 December 2026 that name reached 4 rows
(`closerollsreign00britgoog-01241`, `-01641`, `-01736`, `-02152`), each
below a carry `etl.twindate` wrote; and it would reach any row below a
carry this pass wrote that the walk does not take (past a report's
`--depth`, its chain broken, its date moved or marked since, its row
rejected or withdrawn). Now the writ directly above is named by whose
ledger dated it: this pass's (CARRY_NOT_WALKED) or another pass's
(CARRY_LATER). PC_NOT_PARSERS keeps the case it is true of: the writ above
IS the parser's carry, and one further up its chain was dated by a later
pass. Names only: no cell moves, and the date gate reads none of them."""
import pytest

from etl import latinday, twindate
from etl.tests.test_the_latin_carry import BELOW
from etl.tests.test_the_latin_carry_below_the_parsers import (
    LINKS, _carry, _rows as _parser_rows, _scan)
from etl.tests.test_the_latin_day_spelled_as_a_word import _corpus

HEADER = ("table,row_id,slug,column,old,new,why,status,proposed_by,"
          "decided_by,note\n")


def _rows(**kw):
    """Run 56's rows with a clause reading "ut supra" as printed, so the
    plain carry reaches the walk without the other scan too."""
    return _parser_rows(below=BELOW, **kw)


def _ledger(path, slug, status="acted"):
    """A day ledger holding one `entry_date` row for `slug`."""
    path.write_text(
        HEADER + f"entries,9,{slug},entry_date,,1217-03-07,"
        f"\"its clause reads 'Teste ut supra'\",{status},etl.latinday,,\n",
        encoding="utf-8")
    return str(path)


def _survey(conn, stream, other=True, **kw):
    """`carries={}`: no carry of this pass's is walked, so a slug a ledger
    dated stands above the row as a carry the walk does not take. With
    `other`, the volume has no cache of its own and its other scan is
    handed over (the use-2 path, `twin_scan_carry`); without it, the
    plain carry (`carry_of`)."""
    return latinday.survey(
        conn, printed={}, cache=None, carries={},
        other_scan_for=(lambda r: ("the_other_scan", stream)) if other
        else (lambda r: (None, None)), **kw)


@pytest.mark.parametrize("other", [True, False])
def test_a_carry_another_pass_dated_is_named_as_such(tmp_path, other):
    rows, slug = _rows(links=1)                    # carry-3 directly above
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), other, later_dated={"carry-3"},
                  own_dated=frozenset())
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.CARRY_LATER
    assert got["left"][slug] != latinday.PC_NOT_PARSERS


@pytest.mark.parametrize("other", [True, False])
def test_a_carry_this_pass_wrote_and_the_walk_does_not_take_is_named(
        tmp_path, other):
    rows, slug = _rows(links=1)
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), other, later_dated={"carry-3"},
                  own_dated={"carry-3"})
    assert got["slugs"] == []
    assert got["left"][slug] == latinday.CARRY_NOT_WALKED


def test_a_link_further_up_a_later_pass_dated_keeps_the_parsers_name(
        tmp_path):
    # the writ directly above IS the parser's carry (carry-4); carry-3,
    # one further up, a later pass's ledger dated: the old name is true
    rows, slug = _rows(links=2)
    conn = _corpus(tmp_path / "c.db", rows)
    for own in (frozenset(), {"carry-3"}):
        got = _survey(conn, _scan(links=2), later_dated={"carry-3"},
                      own_dated=own)
        assert got["left"][slug] == latinday.PC_NOT_PARSERS


@pytest.mark.parametrize("own, want", [
    ({"carry-3"}, "CARRY_NOT_WALKED"),
    (frozenset(), "CARRY_LATER"),
])
def test_a_carry_marked_uncertain_since_is_named_by_its_ledger(
        tmp_path, own, want):
    # not inferred: the walk's other branch, which named it PC_NOT_PARSERS
    rows, slug = _rows(carries=[_carry(3, 3, LINKS[0], conf="uncertain")])
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), later_dated={"carry-3"}, own_dated=own)
    assert got["left"][slug] == getattr(latinday, want)


def test_a_parsers_carry_marked_uncertain_keeps_its_name(tmp_path):
    # no ledger dated it: the parser's own carry, refused as before
    rows, slug = _rows(carries=[_carry(3, 3, LINKS[0], conf="uncertain")])
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), later_dated=frozenset(),
                  own_dated=frozenset())
    assert got["left"][slug] == latinday.PC_UNSURE


def test_too_deep_is_asked_before_whose_ledger(tmp_path):
    rows, slug = _rows(links=1)
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), later_dated={"carry-3"},
                  own_dated={"carry-3"}, deep={"carry-3"})
    assert got["left"][slug] == latinday.CARRY_DEEP


def test_without_the_twin_scan_nothing_is_walked_or_named(tmp_path):
    rows, slug = _rows(links=1)
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _scan(), twin_scan=False, later_dated={"carry-3"},
                  own_dated={"carry-3"})
    assert got["slugs"] == []
    assert slug not in got["left"]          # CARRY_ABOVE, not listed
    assert got["classes"][latinday.CARRY_ABOVE] == 1


def test_by_default_this_passs_own_ledger_names_its_carry(tmp_path):
    # no sets handed over: read off the ledgers, as the CLI and the gate
    # read them; a withdrawn row is no witness, and still this pass's
    rows, slug = _rows(links=1)
    conn = _corpus(tmp_path / "c.db", rows)
    ledger = _ledger(tmp_path / "mine.csv", "carry-3", status="withdrawn")
    got = latinday.survey(
        conn, printed={}, cache=None, carries={}, ledger=ledger,
        other_scan_for=lambda r: ("the_other_scan", _scan()))
    assert got["left"][slug] == latinday.CARRY_NOT_WALKED


def test_by_default_the_twin_passs_ledger_names_its_carry(tmp_path,
                                                         monkeypatch):
    rows, slug = _rows(links=1)
    conn = _corpus(tmp_path / "c.db", rows)
    monkeypatch.setattr(twindate, "LEDGER",
                        _ledger(tmp_path / "twin.csv", "carry-3"))
    got = latinday.survey(
        conn, printed={}, cache=None, carries={},
        ledger=str(tmp_path / "none.csv"),
        other_scan_for=lambda r: ("the_other_scan", _scan()))
    assert got["left"][slug] == latinday.CARRY_LATER


def test_the_new_names_say_whose_carry_and_not_the_parsers():
    for name in (latinday.CARRY_NOT_WALKED, latinday.CARRY_LATER):
        assert name.startswith("left: its clause reads 'ut supra'")
        assert "the parser wrote" not in name
    assert "this pass wrote" in latinday.CARRY_NOT_WALKED
    assert "another pass's ledger" in latinday.CARRY_LATER
    assert "further up its chain" in latinday.PC_NOT_PARSERS
