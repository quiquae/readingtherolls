"""The volume's own reign, read in its running heads as its predecessor's.

Leaf 521 of Close Rolls Edward III vol. 4 prints `12 EDWARD III.--PART II.`
over `1338.`, and Tesseract read `12 EDWARD II.--Parr IL.`: a dropped I. So
every act under that head was filed under Edward II and dated by HIS
arithmetic with a figure he really had -- 1318 for 1338 -- and no
impossible-figure test could see it. `etl.regnalturnover --reign` takes the
shape where three printed things name one king and one year:

  * the row is filed under the PREDECESSOR of its volume's reign, printed
    after the volume's first sound entry of its own -- a calendar prints its
    rolls in order, so the old king's come first or not at all;
  * its regnal number is kept, and the volume's reign gives it and the row's
    own day a real date inside that reign;
  * the entry's own page prints that year, EXACTLY.

The date, the year and the king move together through `etl.refile`'s cell
ledger; the regnal number never moves; the revert returns the bytes.
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile, regnalmisread, regnalturnover, verify    # noqa: E402
from etl.tests.test_the_turnover_neither_repair_reached import (  # noqa: E402
    EDW1, EDW2, EDW3, IDENT, RIC2, TEXT, _bytes, _cache_with, _cells,
    _corpus, _elsewhere, _open, _page, _pages_for, _tsv)

HEAD = ("12", "EDWARD", "II.")          # what Tesseract read on leaf 521

# Sound pages of 12 Edward III, then the block whose head dropped an I. 12
# Edward III began 25 January 1338, 12 Edward II on 8 July 1318: so 1 August
# moves twenty years and 1 March, inside the turnover, nineteen.
SOUND = [("s1", EDW3, "1338-02-10", 12), ("s2", EDW3, "1338-04-01", 12),
         ("s3", EDW3, "1338-05-20", 12)]
AUG = ("aug", EDW2, "1318-08-01", 12, 40, "Aug. 1", TEXT)
MAR = ("mar", EDW2, "1319-03-01", 12, 41, "Mar. 1", TEXT)
AFTER = [("s4", EDW3, "1338-09-01", 12)]


def _block_corpus(tmp_path, rows=None, name="c.db"):
    return _corpus(tmp_path, rows or SOUND + [AUG, MAR] + AFTER,
                   volume_king=EDW3, name=name)


def _block_pages(aug=1338, mar=1338):
    return _pages_for(_page(40, aug, "Aug. 1.", head=HEAD),
                      _page(41, mar, "Mar. 1.", head=HEAD))


def _misread(db, pages):
    conn = _open(db)
    return regnalturnover.misread_proposals(
        conn, regnalturnover.survey(conn), pages)


# ------------------------------------------------------------ what it takes

def test_a_block_read_as_the_predecessor_is_refiled_and_redated(tmp_path):
    db = _block_corpus(tmp_path)
    cells, left = _misread(db, _block_pages())
    assert _cells(cells) == {
        ("aug", "entry_date"): ("1318-08-01", "1338-08-01"),
        ("aug", "year"): ("1318", "1338"),
        ("aug", "monarch_id"): (str(EDW2), str(EDW3)),
        ("mar", "entry_date"): ("1319-03-01", "1338-03-01"),
        ("mar", "year"): ("1319", "1338"),
        ("mar", "monarch_id"): (str(EDW2), str(EDW3)),
    }
    assert not any(left.values()), left


def test_the_regnal_number_is_never_written(tmp_path):
    """It is the figure the head printed; only the reign beside it dropped
    a letter. Under Edward IV the page's units digit IS the figure's, so the
    page vouches for the reign there and not for the figure: changing the
    figure would be acting on a witness that is not one."""
    db = _block_corpus(tmp_path)
    cells, _ = _misread(db, _block_pages())
    assert {c["column"] for c in cells} == {"entry_date", "year",
                                            "monarch_id"}


def test_each_cell_says_what_was_read():
    c = {"entry_id": 9, "slug": "aug", "kind": regnalturnover.MISREAD_REIGN,
         "volume_code": "close/ia_x", "vol_reign": "edw3", "filed": "edw2",
         "monarch_id": EDW2, "reign": "edw3", "new_monarch_id": EDW3,
         "regnal_year": 12, "old_entry_date": "1318-08-01",
         "old_year": 1318, "new_entry_date": "1338-08-01", "new_year": 1338}
    cells = regnalturnover._misread_cells(c, 1338)
    assert len(cells) == 3
    assert all(x["proposed_by"] == regnalturnover.MISREAD_PROPOSER
               for x in cells)
    why = cells[0]["why"]
    assert "filed under edw2" in why and "regnal 12 edw3" in why
    assert "page prints 1338" in why


# ------------------------------------------------------ what it leaves alone

def test_the_predecessors_rows_before_the_volumes_own_are_ordinary(tmp_path):
    """A volume that opens with the old king's last roll prints it first."""
    db = _corpus(tmp_path, [AUG, MAR] + SOUND + AFTER, volume_king=EDW3)
    got = regnalturnover.survey(_open(db))
    assert got["reign"] == []
    assert not any(got["reign_left"].values())


@pytest.mark.parametrize("filed", [RIC2, EDW1])
def test_only_the_volumes_predecessor_is_this_fault(tmp_path, filed):
    """A successor printed early, or a king two reigns back, is some other
    fault; a dropped I in a head names the king just before."""
    db = _corpus(tmp_path, SOUND + [
        ("odd", filed, "1318-08-01", 12, 40, "Aug. 1", TEXT)] + AFTER,
        volume_king=EDW3)
    assert regnalturnover.survey(_open(db))["reign"] == []


def test_a_number_the_volumes_reign_never_had_is_left(tmp_path):
    """Edward II reigned twenty years, so a 30 under Edward I in a calendar
    of Edward II is no misread reign: the reign it is filed under may be
    right, and the page is never asked."""
    db = _corpus(tmp_path, [
        ("e1", EDW2, "1310-02-10", 3), ("e2", EDW2, "1310-04-01", 3),
        ("thirty", EDW1, "1302-01-05", 30, 40, "Jan. 5", TEXT),
    ], volume_king=EDW2)
    got = regnalturnover.survey(_open(db))
    assert got["reign"] == []
    assert got["reign_left"][regnalturnover._MISREAD_NO_DAY] == ["thirty"]


def test_a_day_after_the_volumes_king_died_is_left(tmp_path):
    """51 Edward III began 25 January 1377 and he died on 21 June: an August
    in it is a real day of no reign of his, so the number and the reign
    cannot both be right, and this pass takes neither."""
    db = _corpus(tmp_path, SOUND + [
        ("late", EDW2, "1357-08-01", 51, 40, "Aug. 1", TEXT)],
        volume_king=EDW3)
    got = regnalturnover.survey(_open(db))
    assert got["reign"] == []
    assert got["reign_left"][regnalturnover._MISREAD_NO_DAY] == ["late"]


@pytest.mark.parametrize("page_year, why", [
    (1318, regnalturnover._MISREAD_OLD),     # the page agrees with the old
    (1838, regnalturnover._ANOTHER),         # a misread margin: not yet
    (1339, regnalturnover._ANOTHER),         # one year off is not exact
    (None, regnalmisread._HELD_NO_YEAR),     # no year printed above it
])
def test_the_page_must_print_the_volumes_year(tmp_path, page_year, why):
    db = _block_corpus(tmp_path, SOUND + [AUG] + AFTER)
    cells, left = _misread(db, _pages_for(_page(40, page_year, "Aug. 1.",
                                                head=HEAD)))
    assert cells == []
    assert left[why] == ["aug"], left


def test_a_volume_with_no_page_here_is_left_and_named(tmp_path):
    db = _block_corpus(tmp_path)
    cells, left = _misread(db, lambda ident: None)
    assert cells == []
    assert sorted(left[regnalmisread._HELD_NO_PAGE]) == ["aug", "mar"]
    assert regnalturnover.misread_unread_of(left) == {"aug", "mar"}


def test_the_reach_still_refuses_what_this_pass_takes(tmp_path):
    """The 13 the reach's reign guard refused are a year early at Edward
    II's turnover; this pass re-dates them by Edward III's arithmetic, and
    the reach goes on refusing them -- two passes never write one row."""
    db = _block_corpus(tmp_path, SOUND + [
        ("july", EDW2, "1318-07-03", 12, 40, "July 3", TEXT)] + AFTER)
    conn = _open(db)
    got = regnalturnover.survey(conn)
    assert got["reach"] == []
    cells, _ = regnalturnover.misread_proposals(
        conn, got, _pages_for(_page(40, 1338, "July 3.", head=HEAD)))
    assert _cells(cells)[("july", "entry_date")] == ("1318-07-03",
                                                     "1338-07-03")


def test_the_ceiling_is_an_error_and_not_a_shorter_list(tmp_path,
                                                       monkeypatch):
    db = _block_corpus(tmp_path)
    monkeypatch.setattr(regnalturnover, "MAX_MISREAD", 1)
    with pytest.raises(regnalturnover.TooManyMisread):
        _misread(db, _block_pages())


# --------------------------------------------------------- write and undo

def test_apply_moves_the_date_the_year_and_the_king_and_nothing_else(
        tmp_path):
    db = _block_corpus(tmp_path)
    before = {r[1]: r for r in _bytes(_open(db))}
    cells, _ = _misread(db, _block_pages())
    path = str(tmp_path / "reign.csv")
    assert regnalturnover.apply_misread(_open(db), cells, path) == 6
    after = {r[1]: r for r in _bytes(_open(db))}
    cols = [d[1] for d in _open(db).execute("PRAGMA table_info(entries)")]
    moved = {(s, cols[i]) for s in before for i in range(len(cols))
             if before[s][i] != after[s][i]}
    assert moved == {(s, c) for s in ("aug", "mar")
                     for c in ("entry_date", "year", "monarch_id")}


def test_apply_then_revert_returns_the_bytes(tmp_path):
    db = _block_corpus(tmp_path)
    before = _bytes(_open(db))
    cells, _ = _misread(db, _block_pages())
    path = str(tmp_path / "reign.csv")
    regnalturnover.apply_misread(_open(db), cells, path)
    n, skipped = regnalturnover.revert_misread(_open(db), path)
    assert (n, skipped) == (6, [])
    assert _bytes(_open(db)) == before


def test_a_second_run_finds_nothing_to_refile(tmp_path):
    db = _block_corpus(tmp_path)
    cells, _ = _misread(db, _block_pages())
    regnalturnover.apply_misread(_open(db), cells, str(tmp_path / "r.csv"))
    got = regnalturnover.survey(_open(db))
    assert got["reign"] == [] and got["reach"] == []
    assert got["act"] == []        # Edward III's own arithmetic agrees now


def test_a_page_this_run_could_not_read_withdraws_nothing(tmp_path):
    """Applied, reverted, then run where the cache lacks the leaf: the rows
    stay `proposed` -- no verdict was reached on them -- rather than being
    withdrawn under a note saying their page no longer prints the year."""
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    cells, _ = _misread(db, _block_pages())
    regnalturnover.apply_misread(_open(db), cells, path)
    regnalturnover.revert_misread(_open(db), path)
    partial = _pages_for(_page(40, 1338, "Aug. 1.", head=HEAD))  # no 41
    cells, left = _misread(db, partial)
    regnalturnover.apply_misread(_open(db), cells, path,
                                 unread=regnalturnover.misread_unread_of(left))
    status = {(r["slug"], r["column"]): r["status"]
              for r in refile.read_day_ledger(path)}
    assert status[("mar", "entry_date")] == "proposed"
    assert status[("aug", "entry_date")] == "acted"


def test_the_two_passes_will_not_undo_each_others_ledgers(tmp_path):
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    cells, _ = _misread(db, _block_pages())
    regnalturnover.apply_misread(_open(db), cells, path)
    with pytest.raises(RuntimeError, match="a ledger is written and undone"):
        regnalturnover.revert_reach(_open(db), path)
    assert regnalturnover.main([db, "--reach", "--revert",
                                "--ledger", path]) == 1


# ----------------------------------------------------------- the command

def test_the_command_refiles_through_the_cache_and_reverts(tmp_path):
    db = _block_corpus(tmp_path)
    cache = _cache_with(tmp_path, "cache",
                        _page(40, 1338, "Aug. 1.", head=HEAD),
                        _page(41, 1338, "Mar. 1.", head=HEAD))
    path = str(tmp_path / "reign.csv")
    before = _bytes(_open(db))
    assert regnalturnover.main([db, "--reign", "--apply", "--cache", cache,
                                "--ledger", path]) == 0
    row = _open(db).execute("SELECT entry_date, monarch_id, regnal_year FROM"
                            " entries WHERE slug='aug'").fetchone()
    assert tuple(row) == ("1338-08-01", EDW3, 12)
    assert regnalturnover.main([db, "--reign", "--revert",
                                "--ledger", path]) == 0
    assert _bytes(_open(db)) == before
    assert regnalturnover.main([db, "--reign", "--revert",
                                "--ledger", path]) == 1


def test_a_cache_with_no_page_is_an_error_before_anything_is_read(tmp_path):
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    assert regnalturnover.main([db, "--reign", "--apply", "--cache",
                                str(tmp_path / "nowhere"), "--ledger",
                                path]) == 2
    assert not os.path.exists(path)


def test_a_cache_that_lacks_this_volume_withdraws_nothing(tmp_path):
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    cells, _ = _misread(db, _block_pages())
    regnalturnover.apply_misread(_open(db), cells, path, write=False)
    assert regnalturnover.main([db, "--reign", "--apply", "--cache",
                                _elsewhere(tmp_path), "--ledger",
                                path]) == 1      # settled, and not reached
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"proposed"}


def test_the_two_flags_together_are_refused(tmp_path):
    db = _block_corpus(tmp_path)
    with pytest.raises(SystemExit):
        regnalturnover.main([db, "--reach", "--reign"])


def test_the_report_names_every_row_it_left(tmp_path, capsys):
    db = _block_corpus(tmp_path)
    cache = _cache_with(tmp_path, "cache",
                        _page(40, 1838, "Aug. 1.", head=HEAD),
                        _page(41, 1338, "Mar. 1.", head=HEAD))
    assert regnalturnover.main([db, "--reign", "--cache", cache]) == 0
    out = capsys.readouterr().out
    assert "1 entry in 1 volume (3 cells)" in out
    assert "aug  1318-08-01  regnal 12 (filed edw2, would be 1338-08-01)" \
        in out


# -------------------------------------------------------------- the gate

def _gate(db, path, monkeypatch):
    monkeypatch.setattr(regnalturnover, "MISREAD_LEDGER", path)
    ck = verify.Checks()
    verify.check_no_misread_reign_its_own_page_settles_is_undone(_open(db),
                                                                 ck)
    assert len(ck.results) == 1
    return ck.results[0]


def test_the_gate_fails_with_no_ledger_while_the_class_is_there(
        tmp_path, monkeypatch):
    db = _block_corpus(tmp_path)
    status, _name, detail = _gate(db, str(tmp_path / "none.csv"),
                                  monkeypatch)
    assert status == verify.FAIL and "2 entries" in detail
    assert "--reign --write-ledger" in detail


def test_the_gate_fails_while_a_settled_row_is_not_in_the_corpus(
        tmp_path, monkeypatch):
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    cells, _ = _misread(db, _block_pages())
    regnalturnover.apply_misread(_open(db), cells, path, write=False)
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL
    assert "2 of the 2" in detail and "--reign --apply" in detail


def test_the_gate_passes_once_it_is_and_counts_what_is_left(tmp_path,
                                                          monkeypatch):
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    cells, _ = _misread(db, _block_pages(mar=1838))    # mar is left
    regnalturnover.apply_misread(_open(db), cells, path)
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.PASS
    assert "all 1 entries" in detail and "1 more" in detail


def test_the_ledger_is_a_record_and_not_a_queue():
    from web import curate
    assert "regnal_reign_misread.csv" in curate.NOT_DECISIONS
    assert os.path.basename(regnalturnover.MISREAD_LEDGER) \
        == "regnal_reign_misread.csv"


def test_the_ceiling_is_the_class_measured():
    """1,124 on the served corpus of 2026-10-03; a breach is an error."""
    assert regnalturnover.MAX_MISREAD == 1124


# ------------------------------------- what the review of the first commit found

def _two_year_page(leaf, year_first, year_then, date="Jan. 4.", text=TEXT):
    """A leaf printing two years: the first margin year, then the second
    above the entry, as leaf 86 of CPR 1340-43 prints `1340.` and `1341.`."""
    lines, _, _ = _page(leaf, year_first, date, text=text, head=HEAD)
    lines = lines[:2] + [[(205, f"{year_then}.")]] + lines[2:]
    return (lines, None, leaf)


def test_a_page_that_prints_two_years_is_refused(tmp_path):
    """Leaf 86 of CPR 1340-43 prints `1340.`, `1341.` and `1340.`, and all 13
    acts on it came out carrying `Jan. 4` under 1341: 27 acts of December
    1340 on eight such leaves would have been dated January 1341. The year
    in force where an entry begins is no witness to the acts joined to it."""
    jan = ("jan4", EDW2, "1321-01-04", 14, 40, "Jan. 4", TEXT)
    db = _corpus(tmp_path, [("s1", EDW3, "1340-02-10", 14),
                            ("s2", EDW3, "1340-04-01", 14), jan],
                 volume_king=EDW3)
    cells, left = _misread(db, _pages_for(_two_year_page(40, 1340, 1341)))
    assert cells == []
    assert left[regnalmisread._HELD_TWO_YEARS] == ["jan4"]


def test_the_other_passes_keep_their_reading_of_a_two_year_page(tmp_path):
    """The refusal is asked for, not imposed: `--reach` and `--heads` read
    the year in force as they always have (their exposure is a TODO item)."""
    jan = ("jan4", EDW2, "1321-01-04", 14, 40, "Jan. 4", TEXT)
    db = _corpus(tmp_path, [jan], volume_king=EDW3)
    conn = _open(db)
    rows = [dict(r, reign="edw2", vol_reign="edw3") for r in conn.execute(
        "SELECT id, slug, source_url, leaf, raw_date_text FROM entries")]
    page = _pages_for(_two_year_page(40, 1340, 1341))
    assert regnalmisread.page_witness(conn, [(e,) for e in rows], page) \
        == {1: (1341, None)}


def test_the_reachs_first_years_stay_the_reachs(tmp_path):
    """After `--reach --revert` the 202 first years it put back under the
    predecessor are both passes' shape; they are the reach's, so neither the
    ceiling nor the two ledgers can be made to fight over them."""
    db = _corpus(tmp_path, [
        ("s1", EDW3, "1327-03-05", 1), ("s2", EDW3, "1327-05-10", 1),
        ("jan", EDW2, "1327-01-05", 1, 20, "Jan. 5", TEXT),
        ("s3", EDW3, "1327-09-01", 1)], volume_king=EDW3)
    got = regnalturnover.survey(_open(db))
    assert [c["slug"] for c in got["reach"]] == ["jan"]
    assert got["reign"] == []
    assert not any("jan" in v for v in got["reign_left"].values())


def test_a_january_before_the_accession_day_is_the_next_year(tmp_path):
    """12 Edward III began on 25 January 1338, so 10 January in it is 1339:
    the month-only rule would give the whole of January to 1338."""
    db = _block_corpus(tmp_path, SOUND + [
        ("jan", EDW2, "1319-01-10", 12, 40, "Jan. 10", TEXT)] + AFTER)
    cells, _ = _misread(db, _pages_for(_page(40, 1339, "Jan. 10.",
                                             head=HEAD)))
    assert _cells(cells)[("jan", "entry_date")] == ("1319-01-10",
                                                    "1339-01-10")


def test_a_day_the_new_year_does_not_have_is_left(tmp_path):
    """29 February 1320 is a day of 13 Edward II; 13 Edward III puts it in
    1339, which had none."""
    db = _corpus(tmp_path, [
        ("s1", EDW3, "1339-03-05", 13), ("s2", EDW3, "1339-05-10", 13),
        ("leap", EDW2, "1320-02-29", 13, 40, "Feb. 29", TEXT)],
        volume_king=EDW3)
    got = regnalturnover.survey(_open(db))
    assert got["reign"] == []
    assert got["reign_left"][regnalturnover._MISREAD_NO_DAY] == ["leap"]


def test_the_ceiling_is_not_reached_by_the_class_itself(tmp_path,
                                                       monkeypatch):
    db = _block_corpus(tmp_path)
    monkeypatch.setattr(regnalturnover, "MAX_MISREAD", 2)   # exactly 2 rows
    cells, _ = _misread(db, _block_pages())
    assert len(cells) == 6


def test_a_caller_that_does_not_say_which_pages_it_read_withdraws_nothing(
        tmp_path):
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    cells, _ = _misread(db, _block_pages())
    regnalturnover.apply_misread(_open(db), cells, path, write=False)
    regnalturnover.apply_misread(_open(db), [], path)    # unread=None
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"proposed"}


def test_the_refusals_before_the_page_are_named_with_the_rest(tmp_path):
    db = _corpus(tmp_path, SOUND + [AUG, MAR] + AFTER + [
        ("late", EDW2, "1357-08-01", 51, 42, "Aug. 1", TEXT)],
        volume_king=EDW3)
    _cells_, left = _misread(db, _block_pages())
    assert left[regnalturnover._MISREAD_NO_DAY] == ["late"]


def test_the_gate_passes_with_no_ledger_when_there_is_nothing_to_settle(
        tmp_path, monkeypatch):
    db = _corpus(tmp_path, SOUND, volume_king=EDW3)
    status, _name, detail = _gate(db, str(tmp_path / "none.csv"),
                                  monkeypatch)
    assert status == verify.PASS and "no entry is filed under" in detail


def test_a_settled_row_moved_to_a_third_value_is_a_warning(tmp_path,
                                                          monkeypatch):
    """Not the old fault come back, and `--reign --apply` could never propose
    it again, so the gate may not name that command as its remedy."""
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    cells, _ = _misread(db, _block_pages())
    regnalturnover.apply_misread(_open(db), cells, path)
    conn = _open(db)
    conn.execute("UPDATE entries SET entry_date='1338-08-02' WHERE slug='aug'")
    conn.commit()
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.WARN
    assert "third value" in detail and "--reign --apply" not in detail


def test_a_settled_row_back_under_the_old_king_fails(tmp_path, monkeypatch):
    db = _block_corpus(tmp_path)
    path = str(tmp_path / "reign.csv")
    cells, _ = _misread(db, _block_pages())
    regnalturnover.apply_misread(_open(db), cells, path)
    regnalturnover.revert_misread(_open(db), path)
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL and "--reign --apply" in detail
