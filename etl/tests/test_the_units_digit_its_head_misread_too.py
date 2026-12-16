"""A margin year misread in its units digit, by the misreading its head carries.

`etl.regnalmisread`'s number repair refused 1,336 entries because their head
figure is more than one character from the number their own date implies. For
124 of them that is because BOTH of the numbers it compared were misread, by
one misreading: leaf 202 of `patentrollsreig00offigoog` prints `37 HENRY III.`
over `1253.`, and Tesseract read `87` and `1258.` -- a 3 taken for an 8 twice.
Their run, read off other pages, settles on 37, which gives each entry's own
day the year the page prints. All 12 pages were checked against their scans.

These are the properties that make re-dating the 124 safe and leave the rest:

  * the new year is the one the run's head gives for the entry's OWN month
    and day (`reigns.reign_year_exact`), so it is never a choice;
  * it must differ from the margin year in the UNITS digit and nowhere else;
  * by TWO OR MORE years, because a one-year disagreement is also what a
    regnal turnover produces, and 55 of the 91 one-year rows the reference
    text could judge print the margin year: `blacgoog` leaf 52 prints `1442.`
    in plain type beside acts the run would date 1441;
  * by the SAME substitution that turns the run's number into the head figure,
    because otherwise the run may be the misread number: in
    `close/ia_calendarofcloser09grea` the run's 28 is the 23 the page prints;
  * the row's date, year and regnal number move together, and nothing else;
  * after the repair the entry is a sound member of its run and a second run
    of the pass finds nothing to do;
  * the four ledgers never name the same entry, and `--only units` undoes this
    repair without undoing the others;
  * an original is captured before the write, the write refuses if ledger and
    corpus disagree, and apply/revert returns the corpus to its bytes.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.aalt import reigns                                     # noqa: E402
from etl.tests.test_the_margin_year_its_run_refutes import (    # noqa: E402
    _ledgers_in, _misread_page)
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    EDW3, HEN3, _corpus, _ledger, _open, _state)

U = regnalmisread.UNITS


def _head_and_margin_page(majority=6, odd=1, leaf=202):
    """The shape of leaf 202 of `patentrollsreig00offigoog`.

    The run's pages print 37 Henry III and most read it correctly, so their
    rows are dated by the figure: May 1253. One page read its head as 87 and
    its margin as `1258.`, a 3 taken for an 8 in both; its rows got their year
    from that margin, and May 1258 is 42 Henry III, two characters from 87.
    That is why the number repair could only refuse them."""
    rows = [(f"s{i}", HEN3, "1253-05-01", 1253, 5, 37, "inferred", leaf - 1)
            for i in range(majority)]
    rows += [(f"far{i}", HEN3, "1258-05-10", 1258, 5, 87, "inferred", leaf)
             for i in range(odd)]
    return rows


def test_the_fixture_is_the_shape_it_claims():
    assert reigns.reign_year_exact("hen3", 37, 5, 1) == 1253
    assert reigns.reign_year_exact("hen3", 87, 5, 10) is None
    assert reigns.regnal_of_date("hen3", 1258, 5, 10) == 42
    assert not regnalmisread._one_digit_misread(87, 42)


# ------------------------------------------------------------ the digit test

def test_a_units_misread_is_the_heads_own_misreading_two_or_more_years_out():
    um = regnalmisread._units_misread
    assert um(1258, 1253, 87, 37)        # leaf 202: a 3 read as 8, twice
    assert um(1249, 1242, 96, 26)        # lytegoog 301: a 2 read as 9, twice
    assert um(1449, 1442, 90, 20)        # blacgoog 28: the same, Henry VI
    assert um(1257, 1255, 75, 55)        # two years out: the boundary admits
    # closer09: five years out, but the figure's misreading is not the
    # margin's, and there it is the run that is misread
    assert not um(1350, 1355, 98, 28)
    # blacgoog 77: the same printed 2, read as 8 in one place and 9 in the other
    assert not um(1449, 1442, 80, 20)
    # one year out by the same substitution: a turnover looks exactly alike
    assert not um(1256, 1255, 65, 55)
    assert not um(1261, 1251, 85, 35)    # the decade digit: the other repair's
    assert not um(1258, 1253, 88, 37)    # the figure is two characters away
    assert not um(1253, 1253, 87, 37)    # nothing to correct
    assert not um(258, 253, 87, 37)      # a digit lost is a different fault


# ---------------------------------------------------------------- the survey

def test_a_margin_year_misread_like_its_head_is_redated_to_its_runs_year(
        tmp_path):
    db = _corpus(tmp_path, _head_and_margin_page())
    got = regnalmisread.survey(_open(db))
    assert [p["slug"] for p in got["units"]] == ["far0"]
    p = got["units"][0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("1258-05-10",
                                                          "1253-05-10")
    assert (int(p["old_year"]), int(p["new_year"])) == (1258, 1253)
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (87, 37)
    assert p["misread"] == "3 read as 8"
    assert int(p["leaf"]) == 202
    # it was the number repair's refusal before it was this repair's proposal
    assert got["act"] == [] and got["redate"] == []


def test_the_new_date_is_inside_the_regnal_year_the_row_will_record(tmp_path):
    db = _corpus(tmp_path, _head_and_margin_page(odd=3))
    proposals = regnalmisread.units_proposals(_open(db))
    assert len(proposals) == 3
    for p in proposals:
        iso = p["new_entry_date"]
        y, mo, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        assert reigns.reign_year_exact(p["reign"], int(p["new_regnal_year"]),
                                       mo, d) == y


def test_where_the_figure_and_margin_carry_two_misreadings_the_run_is_doubted(
        tmp_path):
    """`close/ia_calendarofcloser09grea` leaves 139-145, rebuilt.

    The pages print `23 EDWARD III.--Part 2.` over `1349.` and `1350.`. Most
    heads were read 28, a 3 taken for an 8 and a year Edward III had, so the
    run settles on 28 and dates January 1355. One page's head was read 98; its
    margin `1350.` was read correctly and dated its rows. The run's year is
    five years from the margin, but the figure's misreading (2 read as 9) is
    not the margin's (5 read as 0), and the scan shows the run is the
    misread number."""
    assert reigns.reign_year_exact("edw3", 28, 1, 20) == 1355
    assert reigns.regnal_of_date("edw3", 1350, 1, 20) == 23
    rows = [(f"s{i}", EDW3, "1355-01-12", 1355, 1, 28, "inferred", 141)
            for i in range(6)]
    rows.append(("page143", EDW3, "1350-01-20", 1350, 1, 98, "inferred", 143))
    db = _corpus(tmp_path, rows, vol_reign=EDW3)
    got = regnalmisread.survey(_open(db))
    assert got["units"] == []
    assert any("no single misreading" in why and "page143" in slugs
               for why, slugs in got["units_left"].items()), got["units_left"]


def test_one_year_out_is_left_because_a_turnover_looks_alike(tmp_path):
    """Leaf 173 of `patentrollsreig00offigoog`, rebuilt: the first page of the
    37 Henry III roll, still under the 36 head of the page before, dated
    29 October 1252 -- one day into 37. Its margin is right; the run's year
    for its day is 1251, one year off, and a turnover produces exactly that."""
    assert reigns.reign_year_exact("hen3", 36, 10, 29) == 1251
    rows = [(f"s{i}", HEN3, "1252-04-01", 1252, 4, 36, "inferred", 172)
            for i in range(6)]
    rows.append(("newroll", HEN3, "1252-10-29", 1252, 10, 86, "inferred", 173))
    db = _corpus(tmp_path, rows)
    got = regnalmisread.survey(_open(db))
    assert got["units"] == []
    assert any("turnover" in why and "newroll" in slugs
               for why, slugs in got["units_left"].items()), got["units_left"]


def test_a_run_with_no_figure_its_reign_had_offers_nothing_to_redate_by(
        tmp_path):
    rows = [(f"far{i}", HEN3, "1258-05-10", 1258, 5, 87, "inferred", 202)
            for i in range(3)]
    db = _corpus(tmp_path, rows)
    got = regnalmisread.survey(_open(db))
    assert got["units"] == [] and got["far"] == []
    assert sum(len(s) for s in got["units_left"].values()) == 3


def test_the_refusals_before_the_page_are_each_their_own_reason():
    """The branches `_runs` cannot reach on its own, driven directly: a run
    whose number cannot hold the day, a date the run already agrees with, and
    a disagreement in a digit other than the units."""
    def row(slug, iso, figure, reign="hen3"):
        return {"slug": slug, "entry_date": iso, "regnal_year": figure,
                "reign": reign}
    assert reigns.reign_year_exact("hen3", 60, 5, 10) is None
    acted, left = regnalmisread._units([
        (row("noyear", "1258-05-10", 87), 60),    # Henry III had no 60th year
        (row("agree", "1253-05-10", 98), 37),
        (row("decade", "1263-05-10", 87), 37),
    ])
    assert acted == []
    by = {s: why for why, slugs in left.items() for s in slugs}
    assert by["noyear"] == regnalmisread._UNITS_NO_YEAR
    assert by["agree"] == regnalmisread._UNITS_AGREE
    assert by["decade"] == regnalmisread._UNITS_ELSEWHERE


# ------------------------------------------------- the write, and the way out

def test_the_repair_moves_the_date_the_year_and_the_number_and_nothing_else(
        tmp_path):
    db = _corpus(tmp_path, _head_and_margin_page())
    path = _ledger(tmp_path)
    conn = _open(db)
    before = _state(conn)
    regnalmisread.write_ledger(regnalmisread.units_proposals(conn), path,
                               ledger=U)
    n = regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path, ledger=U), path, ledger=U)
    assert n == 1
    after = _state(_open(db))
    assert after["far0"] == ("1253-05-10", 1253, 37, "inferred")
    assert {k: v for k, v in after.items() if k != "far0"} == \
        {k: v for k, v in before.items() if k != "far0"}


def test_a_repaired_entry_joins_its_run_and_nothing_is_left_to_do(tmp_path):
    db = _corpus(tmp_path, _head_and_margin_page(odd=3))
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.units_proposals(conn), path,
                               ledger=U)
    regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path, ledger=U), path, ledger=U)
    got = regnalmisread.survey(_open(db))
    assert got["units"] == [] and got["far"] == []
    assert got["seen"]["impossible regnal number"] == 0


def test_apply_then_revert_returns_the_corpus_to_its_bytes(tmp_path):
    db = _corpus(tmp_path, _head_and_margin_page(odd=3))
    path = _ledger(tmp_path)
    conn = _open(db)
    before = _state(conn)
    regnalmisread.write_ledger(regnalmisread.units_proposals(conn), path,
                               ledger=U)
    assert regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path, ledger=U), path, ledger=U) == 3
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(path, ledger=U), path,
        ledger=U) == 3
    assert _state(_open(db)) == before
    assert {r["status"] for r in regnalmisread.read_ledger(path, ledger=U)} \
        == {"proposed"}


def test_the_write_refuses_when_the_ledger_and_the_corpus_disagree(tmp_path):
    db = _corpus(tmp_path, _head_and_margin_page())
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.units_proposals(conn), path,
                               ledger=U)
    conn.execute("UPDATE entries SET entry_date='1258-05-11' WHERE slug='far0'")
    conn.commit()
    with pytest.raises(RuntimeError, match="could not be undone"):
        regnalmisread.apply_correction(
            conn, regnalmisread.read_ledger(path, ledger=U), path, ledger=U)


def test_a_redating_nothing_proposes_any_more_is_withdrawn_with_its_own_note(
        tmp_path):
    db = _corpus(tmp_path, _head_and_margin_page())
    path = _ledger(tmp_path)
    regnalmisread.write_ledger(regnalmisread.units_proposals(_open(db)), path,
                               ledger=U)
    regnalmisread.write_ledger([], path, ledger=U)
    held = regnalmisread.read_ledger(path, ledger=U)
    assert [r["status"] for r in held] == ["withdrawn"]
    assert "units digit" in held[0]["note"]


def test_the_units_cap_is_an_error_and_not_a_shorter_list(tmp_path,
                                                         monkeypatch):
    db = _corpus(tmp_path, _head_and_margin_page())
    monkeypatch.setattr(regnalmisread, "MAX_UNITS", 0)
    with pytest.raises(regnalmisread.TooManyUnitsToRedate):
        regnalmisread.units_proposals(_open(db))


# ------------------------------------------------------------ the command

def _both_pages():
    """A decade misread and a units misread in one corpus, each in its own
    run: leaf 95's shape, then leaf 202's, two hundred entries apart."""
    rows = _misread_page(odd=2)
    rows += _head_and_margin_page(odd=2)
    return rows


def test_the_three_dated_ledgers_never_name_the_same_entry(tmp_path):
    """Numbers, decade dates and units dates in one corpus. The fourth
    ledger, the undated repair's, holds only rows with no date at all, which
    none of these three can touch."""
    db = _corpus(tmp_path, _both_pages())
    got = regnalmisread.survey(_open(db))
    numbers = {p["slug"] for p in got["act"]}
    dates = {p["slug"] for p in got["redate"]}
    units = {p["slug"] for p in got["units"]}
    assert numbers and dates and units
    assert not numbers & dates and not numbers & units and not dates & units


def test_only_units_undoes_the_units_redating_and_keeps_the_others(
        tmp_path, monkeypatch):
    db = _corpus(tmp_path, _both_pages())
    _ledgers_in(tmp_path, monkeypatch)
    before = _state(_open(db))
    assert regnalmisread.main([db, "--apply"]) == 0
    applied = _state(_open(db))
    assert applied["far0"][:3] == ("1253-05-10", 1253, 37)
    assert applied["odd0"][:2] == ("1251-01-12", 1251)
    assert regnalmisread.main([db, "--revert", "--only", "units"]) == 0
    after = _state(_open(db))
    assert {k: v for k, v in after.items() if k.startswith("far")} == \
        {k: v for k, v in before.items() if k.startswith("far")}
    # the decade repair of the day before is untouched
    assert after["odd0"] == applied["odd0"]


def test_one_apply_makes_every_repair_and_a_second_finds_nothing(
        tmp_path, monkeypatch, capsys):
    db = _corpus(tmp_path, _both_pages())
    _ledgers_in(tmp_path, monkeypatch)
    assert regnalmisread.main([db, "--apply"]) == 0
    out = capsys.readouterr().out
    assert "re-dated by the units digit 2 " in out
    assert regnalmisread.main([db, "--apply"]) == 0
    out = capsys.readouterr().out
    assert "re-dated by the units digit 0 " in out
    assert "nothing was written" in out


def test_the_report_names_the_pages_a_human_would_open(tmp_path, capsys):
    db = _corpus(tmp_path, _head_and_margin_page(odd=3))
    conn = _open(db)
    got = regnalmisread.survey(conn)
    regnalmisread._report(got, regnalmisread.proposals(conn, got),
                          regnalmisread.redate_proposals(conn, got),
                          units=regnalmisread.units_proposals(conn, got))
    out = capsys.readouterr().out
    assert "re-dates 3 entries on 1 page in 1 volume" in out
    assert "3 read as 8, in the units digit of the margin year" in out


# ------------------------------------------------- the gate says so in words

def _gate(db):
    from etl import verify
    ck = verify.Checks()
    verify.check_no_margin_year_is_a_units_misread_its_head_repeats(_open(db),
                                                                    ck)
    [(status, name, detail)] = ck.results
    return status, detail


def test_the_gate_fails_on_a_units_misread_and_names_the_repair(tmp_path):
    from etl import verify
    db = _corpus(tmp_path, _head_and_margin_page())
    status, detail = _gate(db)
    assert status == verify.FAIL
    assert "far0" in detail and "1253-05-10" in detail
    assert "--apply --only units" in detail


def test_the_gate_passes_once_repaired_and_counts_what_it_left_apart(
        tmp_path):
    """A run that cannot settle never reaches the units test, so the gate
    reports it apart from the rows the test refused -- an earlier draft
    listed 921 unsettled rows as though they were among the 291 settled."""
    from etl import verify
    rows = _head_and_margin_page()
    rows.append(("newroll", HEN3, "1253-10-29", 1253, 10, 87, "inferred", 210))
    # a run that cannot settle: two far rows under a head no member reads as
    # a year the reign had, and nothing between them votes
    rows.append(("gap", HEN3, "1260-01-01", 1260, 1, 30, "inferred", 400))
    rows += [(f"alone{i}", HEN3, "1258-05-10", 1258, 5, 77, "inferred", 401)
             for i in range(2)]
    db = _corpus(tmp_path, rows)
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.units_proposals(conn), path,
                               ledger=U)
    regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path, ledger=U), path, ledger=U)
    status, detail = _gate(db)
    assert status == verify.PASS
    assert "of the 1 in runs that do, 1 because the margin year is one year" \
        in detail, detail
    assert "2 in runs that cannot settle are left" in detail, detail


# ------------------------------------------- a day the run's year does not hold

def test_a_29_february_the_runs_year_lacks_is_refused_by_the_units_repair(
        tmp_path):
    """Found by review, 2026-10-01: `reign_year_exact` never asks whether the
    day exists, so 29 February 1256, re-dated by a run settling on 37 Henry
    III, would have become 29 February 1253. The glyphs agree -- 67 for 37
    and 1256 for 1253, a 3 read as 6 twice -- so only the calendar refuses."""
    assert reigns.reign_year_exact("hen3", 37, 2, 29) == 1253
    rows = [(f"s{i}", HEN3, "1253-05-01", 1253, 5, 37, "inferred", 201)
            for i in range(6)]
    rows.append(("leap", HEN3, "1256-02-29", 1256, 2, 67, "inferred", 202))
    db = _corpus(tmp_path, rows)
    got = regnalmisread.survey(_open(db))
    assert got["units"] == []
    assert "leap" in got["units_left"][regnalmisread._NO_SUCH_DAY]


def test_a_29_february_ten_years_on_is_refused_by_the_decade_repair(tmp_path):
    """The decade repair shares the builder, and there it is worse: ten years
    always changes a leap year into a common one. 29 February 1264, its figure
    88 one character from both the run's 38 and the 48 its own date implies,
    would have become 29 February 1254."""
    assert reigns.reign_year_exact("hen3", 38, 2, 29) == 1254
    assert reigns.regnal_of_date("hen3", 1264, 2, 29) == 48
    rows = [(f"s{i}", HEN3, "1254-05-01", 1254, 5, 38, "inferred", 301)
            for i in range(6)]
    rows.append(("leap", HEN3, "1264-02-29", 1264, 2, 88, "inferred", 302))
    db = _corpus(tmp_path, rows)
    got = regnalmisread.survey(_open(db))
    assert [e["slug"] for e, _, _ in got["outvoted"]] == ["leap"]
    assert got["redate"] == []
    assert "leap" in got["redate_left"][regnalmisread._NO_SUCH_DAY]


def test_an_evenly_split_run_leaves_its_far_rows_under_its_own_reason(
        tmp_path):
    """Two members vote 37 and two vote 47 -- each one character from the 87
    they all read -- so the run cannot say what its head printed, and the far
    row among them is left as EVEN, not as a row nobody voted on."""
    rows = [(f"a{i}", HEN3, "1253-05-01", 1253, 5, 87, "inferred", 500)
            for i in range(2)]
    rows += [(f"b{i}", HEN3, "1263-05-01", 1263, 5, 87, "inferred", 500)
             for i in range(2)]
    rows.append(("far", HEN3, "1258-05-10", 1258, 5, 87, "inferred", 500))
    db = _corpus(tmp_path, rows)
    got = regnalmisread.survey(_open(db))
    assert got["far"] == [] and got["units"] == []
    assert got["units_left"][regnalmisread.EVEN] == ["far"]
