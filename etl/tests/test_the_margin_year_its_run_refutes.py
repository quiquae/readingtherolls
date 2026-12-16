"""A margin year misread in its decade digit, refuted by the entry's own run.

`etl.regnalmisread` refused 123 entries because their date implied a regnal
number their whole run disagreed with, and said the margin year was the
misread part. For 121 of them that is right and the scans prove it: all 17
pages print `125x.` or `135x.` and Tesseract read `126x.` or `136x.` -- a 5
read as a 6 in the decade digit, which `etl.aalt.parse_djvu`'s year window
(`year - 3 <= cand <= year + 30`) accepts without a second look. The other 2
are a new roll whose date is RIGHT: `23 EDWARD IV`, Membrane 1, `1483.`.

These are the properties that make re-dating the 121 safe and leave the 2:

  * the new year is the one the run's head gives for the entry's OWN month
    and day (`reigns.reign_year_exact`), so it is never a choice;
  * it must differ from the margin year by exactly one character, and that
    character must be the DECADE digit. A one-year disagreement is what a new
    roll or a regnal turnover also produces, so it cannot say which number is
    misread; a decade cannot be a turnover, because one head governs one
    regnal year;
  * a run with no single majority offers nothing to re-date by;
  * the row's date, year and regnal number move together, and nothing else:
    here BOTH of the row's own numbers were misread and the evidence is the
    run, so neither of them is left standing as evidence;
  * after the repair the entry agrees with its run and a second run of the
    pass finds nothing to do;
  * the date ledger and the number ledger never name the same entry;
  * an original is captured before the write, the write refuses if ledger
    and corpus disagree, and apply/revert returns the corpus to its bytes.
"""
from __future__ import annotations

import dataclasses
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.aalt import reigns                                     # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    HEN3, _corpus, _ledger, _open, _state)


def _misread_page(majority=6, odd=1, leaf=95):
    """The shape of leaf 95 of `patentrollsreig00offigoog`, the first of the 17.

    The head prints 35 Henry III and every page in the run read it as 85 -- a
    3 taken for an 8. Most pages' margins read `1251.` correctly, so their
    dates imply 35 and the run settles on 35. One page's margin read `1261.`,
    so its entries imply 45, one character from 85 as well: that is why the
    number repair alone could not tell them apart and had to refuse them."""
    rows = [(f"n{i}", HEN3, "1251-01-09", 1251, 1, 85, "inferred", leaf - 1)
            for i in range(majority)]
    rows += [(f"odd{i}", HEN3, "1261-01-12", 1261, 1, 85, "inferred", leaf)
             for i in range(odd)]
    return rows


# ------------------------------------------------------------ the digit test

def test_a_decade_misread_is_one_substitution_in_the_third_place():
    dec = regnalmisread._decade_misread
    assert dec(1261, 1251)            # the 17 pages: a 5 read as a 6
    assert dec(1362, 1352)
    assert not dec(1483, 1482)        # the units digit: a new roll looks alike
    assert not dec(1309, 1299)        # two digits: not one misread glyph
    assert not dec(1251, 1251)        # nothing to correct
    assert not dec(1261, 251)         # a digit lost is a different fault


# ---------------------------------------------------------------- the survey

def test_a_margin_year_misread_by_a_decade_is_redated_to_its_runs_year(
        tmp_path):
    db = _corpus(tmp_path, _misread_page())
    got = regnalmisread.survey(_open(db))
    assert [p["slug"] for p in got["redate"]] == ["odd0"]
    p = got["redate"][0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("1261-01-12",
                                                          "1251-01-12")
    assert (int(p["old_year"]), int(p["new_year"])) == (1261, 1251)
    assert (int(p["old_regnal_year"]), int(p["new_regnal_year"])) == (85, 35)
    assert p["misread"] == "5 read as 6"
    assert int(p["leaf"]) == 95


def test_the_new_date_is_inside_the_regnal_year_the_row_will_record(tmp_path):
    """Self-verification: the corrected row satisfies the check that flagged
    its neighbours, because its year was computed from that regnal year."""
    db = _corpus(tmp_path, _misread_page())
    for p in regnalmisread.redate_proposals(_open(db)):
        iso = p["new_entry_date"]
        y, mo, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        assert reigns.reign_year_exact(p["reign"], int(p["new_regnal_year"]),
                                       mo, d) == y


def test_a_units_digit_disagreement_is_left_because_a_new_roll_looks_alike(
        tmp_path):
    """The two Edward IV rows, rebuilt inside Henry III's reign.

    `calendarpatentr12offigoog` leaf 360 is Membrane 1 of the 23 Edward IV
    roll and prints `1483.`; its head `23` was read as `28`, one character
    from 22 as well as 23, so the run swallowed it into the 22 before it and
    outvoted it. Its margin year is right. Here 58 plays 28: one character
    from both 52 and 53, and a year Henry III never had."""
    assert reigns.reign_year_exact("hen3", 58, 3, 1) is None
    rows = [(f"s{i}", HEN3, "1268-03-01", 1268, 3, 52, "inferred")
            for i in range(6)]
    rows.append(("roll", HEN3, "1269-03-01", 1269, 3, 58, "inferred"))
    db = _corpus(tmp_path, rows)
    got = regnalmisread.survey(_open(db))
    assert [e["slug"] for e, _, _ in got["outvoted"]] == ["roll"]
    assert got["redate"] == []
    assert any("new roll" in why and "roll" in slugs
               for why, slugs in got["redate_left"].items()), got["redate_left"]


def test_an_evenly_split_run_offers_no_majority_to_redate_by(tmp_path):
    db = _corpus(tmp_path, _misread_page(majority=1, odd=1))
    got = regnalmisread.survey(_open(db))
    assert got["outvoted"] == []
    assert got["redate"] == []


# ------------------------------------------------- the write, and the way out

def test_the_repair_moves_the_date_the_year_and_the_number_and_nothing_else(
        tmp_path):
    db = _corpus(tmp_path, _misread_page())
    path = _ledger(tmp_path)
    conn = _open(db)
    before = _state(conn)
    regnalmisread.write_ledger(regnalmisread.redate_proposals(conn), path,
                               ledger=regnalmisread.DATES)
    n = regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path, ledger=regnalmisread.DATES),
        path, ledger=regnalmisread.DATES)
    assert n == 1
    after = _state(_open(db))
    assert after["odd0"] == ("1251-01-12", 1251, 35, "inferred")
    assert {k: v for k, v in after.items() if k != "odd0"} == \
        {k: v for k, v in before.items() if k != "odd0"}


def test_a_repaired_entry_agrees_with_its_run_and_nothing_is_left_to_do(
        tmp_path):
    db = _corpus(tmp_path, _misread_page(odd=2))
    path = _ledger(tmp_path)
    conn = _open(db)
    regnalmisread.write_ledger(regnalmisread.redate_proposals(conn), path,
                               ledger=regnalmisread.DATES)
    regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path, ledger=regnalmisread.DATES),
        path, ledger=regnalmisread.DATES)
    got = regnalmisread.survey(_open(db))
    assert got["outvoted"] == [] and got["redate"] == []
    # the majority's own misread figures are still the number repair's to make
    assert {p["slug"] for p in got["act"]} == {f"n{i}" for i in range(6)}


def test_the_two_ledgers_never_name_the_same_entry(tmp_path):
    """Both repairs, one corpus: the majority's figures go through one ledger
    and the outvoted page's date through the other, so either can be undone
    without disturbing what the other did."""
    db = _corpus(tmp_path, _misread_page())
    got = regnalmisread.survey(_open(db))
    numbers = {p["slug"] for p in got["act"]}
    dates = {p["slug"] for p in got["redate"]}
    assert numbers and dates and not numbers & dates


def test_apply_then_revert_returns_the_corpus_to_its_bytes(tmp_path):
    db = _corpus(tmp_path, _misread_page(odd=3))
    path = _ledger(tmp_path)
    conn = _open(db)
    before = _state(conn)
    D = regnalmisread.DATES
    regnalmisread.write_ledger(regnalmisread.redate_proposals(conn), path,
                               ledger=D)
    assert regnalmisread.apply_correction(
        conn, regnalmisread.read_ledger(path, ledger=D), path, ledger=D) == 3
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(path, ledger=D), path,
        ledger=D) == 3
    assert _state(_open(db)) == before
    assert {r["status"] for r in regnalmisread.read_ledger(path, ledger=D)} \
        == {"proposed"}


def test_the_write_refuses_when_the_date_ledger_and_the_corpus_disagree(
        tmp_path):
    db = _corpus(tmp_path, _misread_page())
    path = _ledger(tmp_path)
    conn = _open(db)
    D = regnalmisread.DATES
    regnalmisread.write_ledger(regnalmisread.redate_proposals(conn), path,
                               ledger=D)
    conn.execute("UPDATE entries SET entry_date='1261-01-13' WHERE slug='odd0'")
    conn.commit()
    with pytest.raises(RuntimeError, match="could not be undone"):
        regnalmisread.apply_correction(
            conn, regnalmisread.read_ledger(path, ledger=D), path, ledger=D)


def test_a_redating_nothing_proposes_any_more_is_withdrawn_with_its_own_note(
        tmp_path):
    db = _corpus(tmp_path, _misread_page())
    path = _ledger(tmp_path)
    D = regnalmisread.DATES
    regnalmisread.write_ledger(regnalmisread.redate_proposals(_open(db)), path,
                               ledger=D)
    regnalmisread.write_ledger([], path, ledger=D)
    held = regnalmisread.read_ledger(path, ledger=D)
    assert [r["status"] for r in held] == ["withdrawn"]
    assert "margin year" in held[0]["note"]


def test_the_redating_cap_is_an_error_and_not_a_shorter_list(tmp_path,
                                                            monkeypatch):
    db = _corpus(tmp_path, _misread_page())
    monkeypatch.setattr(regnalmisread, "MAX_REDATED", 0)
    with pytest.raises(regnalmisread.TooManyToRedate):
        regnalmisread.redate_proposals(_open(db))


# ------------------------------------------------------------ the command

def _ledgers_in(tmp_path, monkeypatch):
    """Point EVERY ledger the command writes at the test's own directory.

    `main` writes every repair's ledger unless told `--only`, and a test that
    redirected two of them wrote the third into the repository's own
    `data/aalt/` -- which is how this helper came to exist. So it finds the
    ledgers by their type rather than by a list of names: a fourth was added
    on 2026-10-01, and a list would have gone on naming three."""
    found = 0
    for name, spec in list(vars(regnalmisread).items()):
        if isinstance(spec, regnalmisread.Ledger):
            monkeypatch.setattr(regnalmisread, name, dataclasses.replace(
                spec, path=str(tmp_path / os.path.basename(spec.path))))
            found += 1
    assert found >= 4, f"only {found} ledgers found to redirect"


def test_one_apply_makes_both_repairs_and_one_revert_undoes_both(
        tmp_path, monkeypatch, capsys):
    db = _corpus(tmp_path, _misread_page(odd=2))
    _ledgers_in(tmp_path, monkeypatch)
    before = _state(_open(db))
    assert regnalmisread.main([db, "--apply"]) == 0
    out = capsys.readouterr().out
    assert "corrected 6 " in out and "re-dated 2 " in out
    after = _state(_open(db))
    assert {v[2] for v in after.values()} == {35}
    assert after["odd1"][:2] == ("1251-01-12", 1251)
    # a second apply finds nothing, because each repair left its rows settled
    assert regnalmisread.main([db, "--apply"]) == 0
    out = capsys.readouterr().out
    assert "corrected 0 " in out and "re-dated 0 " in out
    assert regnalmisread.main([db, "--revert"]) == 0
    assert _state(_open(db)) == before


def test_only_dates_undoes_the_redating_and_keeps_the_numbers(
        tmp_path, monkeypatch):
    """The two repairs landed a day apart -- 4,833 numbers on 2026-09-29, 121
    dates on 2026-09-30 -- so undoing one must not undo the other. A bare
    `--revert` is the whole module's way out; `--only dates` is today's."""
    db = _corpus(tmp_path, _misread_page(odd=2))
    _ledgers_in(tmp_path, monkeypatch)
    before = _state(_open(db))
    assert regnalmisread.main([db, "--apply"]) == 0
    assert regnalmisread.main([db, "--revert", "--only", "dates"]) == 0
    after = _state(_open(db))
    assert {k: v for k, v in after.items() if k.startswith("odd")} == \
        {k: v for k, v in before.items() if k.startswith("odd")}
    assert {after[f"n{i}"][2] for i in range(6)} == {35}


def test_the_report_names_the_pages_a_human_would_open(tmp_path, capsys):
    db = _corpus(tmp_path, _misread_page(odd=3))
    conn = _open(db)
    got = regnalmisread.survey(conn)
    regnalmisread._report(got, regnalmisread.proposals(conn, got),
                          regnalmisread.redate_proposals(conn, got))
    out = capsys.readouterr().out
    assert "re-dates 3 entries on 1 page" in out
    assert "5 read as 6" in out
