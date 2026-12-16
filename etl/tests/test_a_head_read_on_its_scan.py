"""A head misread more than one character from its run, read on its scan.

`TODO.md` carried "leaf 410 of `calendarpatentr02offigoog` (page 401) is dated
four years early": the scan prints `11 RICHARD II.—PART II.` over `1388.`,
Tesseract read the head `‘7 RICHARD I1.—Parr II.`, and the parser dated its
14 acts by 7, February 1384, between leaves dated 1388 under 11. 7 is a year
the reign had, so no impossible-figure test sees it, and it is two characters
from 11, so `etl.regnalmisread --heads` refuses it before its page is asked
(`_HEADS_FAR`): one substitution is the heads pass's conservatism filter, and
a length change or a second glyph admits every candidate.

The far class, measured on the served corpus of 2026-12-14 (920 rows in 79
runs), is mostly ONE digit lost or gained (`31` read `1`, `3` read `38`) and
four runs two characters apart; 251 of its rows sit on pages printing the
year the run's number gives. A head read on its scan is the witness that
lets them move, as it is for `etl.regnalturnover --one-digit`:

  * `heads_seen.csv` holds a `confirmed` reading of the head the parser read
    over the entry (`regnal_leaf`), printing the run's number, and recording
    the figure the TSV read there (so it is the record of that line);
  * the run around it is bracketed by sound rows of that one number, two or
    more years from the figure (the heads pass's own bracket);
  * its own page prints ONE year, exactly the year the number gives its day;
  * the date, the year and the regnal number move together through
    `etl.refile`'s cell ledger, a ledger of their own.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile, regnalmisread, verify          # noqa: E402
from etl.aalt import reigns                             # noqa: E402

RIC2 = 7
CODES = {1: "hen3", 2: "edw1", 3: "edw2", 4: "edw3", RIC2: "ric2"}
IDENT = "calendartestpatent02offigoog"
TEXT = "Ratification of the estate of Nicholas de Wykeham as master."

# 11 Richard II ran 22 June 1387 to 21 June 1388, 7 Richard II 1383-84.
SOUND_BEFORE = [("a1", "1388-01-30", 11), ("a2", "1388-02-04", 11)]
SOUND_AFTER = [("b1", "1388-02-13", 11), ("b2", "1388-02-18", 11)]
MISREAD = ("m", "1384-02-05", 7, 410, "Feb. 5")
SEEN_410 = {(IDENT, 410): {"status": "confirmed", "read": 7, "printed": "11",
                           "glyphs": 1.85}}


def _corpus(tmp_path, rows, name="c.db"):
    os.makedirs(tmp_path, exist_ok=True)
    db = str(tmp_path / name)
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " monarch_id INTEGER, title TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " volume_id INTEGER, monarch_id INTEGER, entry_order INTEGER,"
        " entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,"
        " date_confidence TEXT, leaf INTEGER, page_number INTEGER,"
        " raw_date_text TEXT, source_url TEXT, entry_text TEXT);")
    conn.executemany("INSERT INTO monarchs VALUES (?,?)", CODES.items())
    conn.execute("INSERT INTO volumes VALUES (1, ?, ?, 'Test volume')",
                 (f"patent/ia_{IDENT}", RIC2))
    for i, r in enumerate(rows, start=1):
        slug, date, regnal, *rest = r
        leaf, raw = rest[:2] if len(rest) >= 2 else (None, None)
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, monarch_id, entry_order,"
            " entry_date, year, month, regnal_year, date_confidence, leaf,"
            " raw_date_text, source_url, entry_text)"
            " VALUES (?,?,1,?,?,?,?,?,?,'inferred',?,?,?,?)",
            (i, slug, RIC2, i, date, int(date[:4]), int(date[5:7]), regnal,
             leaf, raw, f"https://archive.org/details/{IDENT}",
             TEXT if leaf else None))
    conn.commit()
    conn.close()
    return db


def _open(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn


def _bytes(conn):
    return [tuple(r) for r in conn.execute("SELECT * FROM entries ORDER BY id")]


def _page(leaf, years=(1388,), date="Feb. 5.", head="7",
          king=("RICHARD", "II.")):
    """One leaf as `ocr_tesseract.tsv_to_page` hands it to the parser: the
    running head, the margin year(s) the page prints, and one dated entry
    (a second year, if any, printed after it above a second entry)."""
    lines = [[(1500, head), (1600, king[0]), (1750, king[1])]]
    if years:
        lines.append([(205, f"{years[0]}.")])
    month, day = date.split()
    lines.append([(205, month), (260, day), (430, TEXT)])
    for y in years[1:]:
        lines.append([(205, f"{y}.")])
        lines.append([(205, "Feb."), (260, "20."),
                      (430, "Grant to John Smyth of the keeping of a park.")])
    return (lines, None, leaf)


def _pages_for(*pages):
    return lambda name: list(pages) if name == IDENT else None


def _tsv(page):
    rows = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft"
            "\ttop\twidth\theight\tconf\ttext"]
    for li, line in enumerate(page[0], 1):
        for wi, (x, word) in enumerate(line, 1):
            rows.append(f"5\t1\t1\t1\t{li}\t{wi}\t{x}\t{60 * li}\t50\t30\t95"
                        f"\t{word}")
    return "\n".join(rows) + "\n"


def _misread_corpus(tmp_path, name="c.db"):
    return _corpus(tmp_path, SOUND_BEFORE + [MISREAD] + SOUND_AFTER, name=name)


def _proposals(db, pages, seen=SEEN_410):
    conn = _open(db)
    return regnalmisread.head_seen_proposals(
        conn, regnalmisread.survey(conn), pages, seen=seen)


def _cells(cells):
    return {(c["slug"], c["column"]): (c["old"], c["new"]) for c in cells}


def _left(left, slug):
    return [w for w, slugs in left.items() if slug in slugs]


# ------------------------------------------------------- the repair itself

def test_the_arithmetic_this_file_rests_on():
    assert reigns.reign_year_exact("ric2", 11, 2, 5) == 1388
    assert reigns.reign_year_exact("ric2", 7, 2, 5) == 1384


def test_the_heads_pass_still_refuses_it_before_its_page(tmp_path):
    """The heads pass is unchanged: two characters is its far class."""
    got = regnalmisread.survey(_open(_misread_corpus(tmp_path)))
    assert got["heads"] == []
    assert _left(got["heads_left"], "m") == [regnalmisread._HEADS_FAR]
    assert [(c["entry"]["slug"], c["figure"], c["number"])
            for c in got["heads_far"]] == [("m", 7, 11)]


def test_a_head_read_7_between_runs_of_11_moves_where_its_scan_prints_11(
        tmp_path):
    db = _misread_corpus(tmp_path)
    cells, left = _proposals(db, _pages_for(_page(410)))
    assert _cells(cells) == {
        ("m", "entry_date"): ("1384-02-05", "1388-02-05"),
        ("m", "year"): ("1384", "1388"),
        ("m", "regnal_year"): ("7", "11"),
    }
    assert {c["proposed_by"] for c in cells} == {
        regnalmisread.HEADS_SEEN_PROPOSER}
    assert all("read on its scan" in c["why"] and "prints 1388" in c["why"]
               for c in cells)


# ------------------------------------------------ what the scan must say

def test_a_head_not_read_on_its_scan_is_left(tmp_path):
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410)), seen={})
    assert cells == []
    assert _left(left, "m") == [regnalmisread._SEEN_UNSEEN]


def test_a_reading_not_confirmed_is_not_a_witness(tmp_path):
    seen = {(IDENT, 410): dict(SEEN_410[(IDENT, 410)], status="proposed")}
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410)), seen=seen)
    assert cells == []
    assert _left(left, "m") == [regnalmisread._SEEN_UNSEEN]


def test_a_scan_printing_another_number_than_the_run_is_left(tmp_path):
    """The scan prints the head's own 7: the head is right, and the run
    around it is the doubtful part (a roll printed out of its order)."""
    seen = {(IDENT, 410): dict(SEEN_410[(IDENT, 410)], printed="7")}
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410)), seen=seen)
    assert cells == []
    assert _left(left, "m") == [regnalmisread._SEEN_PRINTS_ANOTHER]


def test_a_reading_of_another_line_is_not_this_heads(tmp_path):
    """The record says the TSV read 9 there, and the parser read 7: it is
    the record of another line, or of another reading of the page."""
    seen = {(IDENT, 410): dict(SEEN_410[(IDENT, 410)], read=9)}
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410)), seen=seen)
    assert cells == []
    assert _left(left, "m") == [regnalmisread._SEEN_READ_ANOTHER]


def test_the_reading_must_be_of_the_leaf_the_head_was_read_from(tmp_path):
    seen = {(IDENT, 409): SEEN_410[(IDENT, 410)]}
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410)), seen=seen)
    assert cells == []
    assert _left(left, "m") == [regnalmisread._SEEN_UNSEEN]


# ------------------------------------------------- the page decides too

@pytest.mark.parametrize("years, why", [
    ((1384,), regnalmisread._HEADS_OWN),         # the page agrees with the head
    ((1888,), regnalmisread._HEADS_ANOTHER),     # a misread margin
    ((), regnalmisread._HELD_NO_YEAR),           # no year above it
])
def test_the_page_must_print_the_year_the_run_gives(tmp_path, years, why):
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410, years)))
    assert cells == []
    assert _left(left, "m") == [why]


def test_a_page_printing_two_years_is_left(tmp_path):
    """The year recorded is the one in force where the entry begins, and a
    page printing two can hand an act another act's (leaf 86 of CPR
    1340-43, `etl.regnalturnover --reign`'s review)."""
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410, (1388, 1387))))
    assert cells == []
    assert _left(left, "m") == [regnalmisread._HELD_TWO_YEARS]


def test_a_volume_with_no_page_here_is_left_and_named(tmp_path):
    cells, left = _proposals(_misread_corpus(tmp_path), lambda name: None)
    assert cells == []
    assert regnalmisread.unread_of(left) == {"m"}


def test_one_year_from_the_run_is_not_reached(tmp_path):
    """A head read 10 between runs of 11 is one year: a new roll or a
    turnover, which the head cannot tell apart from a misread."""
    db = _corpus(tmp_path, SOUND_BEFORE + [("m", "1387-02-05", 10, 410,
                                            "Feb. 5")] + SOUND_AFTER)
    got = regnalmisread.survey(_open(db))
    assert got["heads_far"] == []


def test_both_sides_must_carry_the_number(tmp_path):
    db = _corpus(tmp_path, SOUND_BEFORE + [MISREAD] + [
        ("b1", "1389-02-13", 12), ("b2", "1389-02-18", 12)])
    assert regnalmisread.survey(_open(db))["heads_far"] == []


# ------------------------------------------------------------- the ledger

def test_apply_then_revert_returns_the_bytes_and_a_second_apply_is_nothing(
        tmp_path):
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "seen.csv")
    before = _bytes(_open(db))
    pages = _pages_for(_page(410))
    cells, left = _proposals(db, pages)
    conn = _open(db)
    assert regnalmisread.apply_heads_seen(
        conn, cells, path, unread=regnalmisread.unread_of(left)) == 3
    assert tuple(conn.execute("SELECT entry_date, year, regnal_year FROM"
                              " entries WHERE slug='m'").fetchone()) == (
        "1388-02-05", 1388, 11)
    again, _ = _proposals(db, pages)
    assert again == []                       # it may be run twice
    assert regnalmisread.heads_seen_held(conn, path)["written"] == ["m"]
    assert regnalmisread.revert_heads_seen(conn, path) == (3, [])
    assert _bytes(_open(db)) == before


def test_its_ledger_is_its_own(tmp_path):
    """The heads pass's revert does not undo this pass's rows, nor this
    pass's the heads pass's: a ledger is undone by the pass that wrote it."""
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "seen.csv")
    cells, _ = _proposals(db, _pages_for(_page(410)))
    regnalmisread.apply_heads_seen(_open(db), cells, path, write=False)
    with pytest.raises(RuntimeError, match="not etl.regnalmisread --heads\\b"):
        regnalmisread.revert_heads(_open(db), path)


def test_the_ceiling_is_an_error_not_a_shorter_list(tmp_path, monkeypatch):
    db = _misread_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_HEADS_SEEN", 0)
    with pytest.raises(regnalmisread.TooManyHeadsSeen):
        _proposals(db, _pages_for(_page(410)))


# --------------------------------------------------------------- the gate

def _gate(db, path, monkeypatch):
    monkeypatch.setattr(regnalmisread, "HEADS_SEEN_LEDGER", path)
    ck = verify.Checks()
    verify.check_no_head_read_on_its_scan_is_undone(_open(db), ck)
    assert len(ck.results) == 1
    return ck.results[0]


def test_the_gate_passes_once_applied_and_fails_after_a_revert(
        tmp_path, monkeypatch):
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "seen.csv")
    cells, left = _proposals(db, _pages_for(_page(410)))
    regnalmisread.apply_heads_seen(_open(db), cells, path,
                                   unread=regnalmisread.unread_of(left))
    status, _, detail = _gate(db, path, monkeypatch)
    assert status == verify.PASS and "all 1 entries" in detail
    regnalmisread.revert_heads_seen(_open(db), path)
    status, _, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL and "1 of the 1" in detail


# ------------------------------------------------------------ the command

def _seen_csv(tmp_path, printed="11"):
    path = tmp_path / "heads_seen.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["identifier", "leaf", "read_as", "printed", "glyphs",
                    "status", "decided_by", "note"])
        w.writerow([IDENT, 410, "‘7 RICHARD I1.—Parr II. 401", printed,
                    "1.85", "confirmed", "test", "test"])
    return str(path)


def test_the_command_reads_the_cache_applies_and_reverts(tmp_path,
                                                         monkeypatch):
    from etl import regnalturnover
    monkeypatch.setattr(regnalturnover, "HEADS_SEEN", _seen_csv(tmp_path))
    db = _misread_corpus(tmp_path)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{IDENT}_leaf410.tsv").write_text(_tsv(_page(410)))
    path = str(tmp_path / "seen_dates.csv")
    before = _bytes(_open(db))
    assert regnalmisread.main([db, "--heads-seen", "--apply", "--cache",
                               str(cache), "--ledger", path]) == 0
    assert _open(db).execute("SELECT entry_date FROM entries WHERE"
                             " slug='m'").fetchone()[0] == "1388-02-05"
    with open(path, newline="") as fh:
        assert {r["status"] for r in csv.DictReader(fh)} == {"acted"}
    assert regnalmisread.main([db, "--heads-seen", "--revert",
                               "--ledger", path]) == 0
    assert _bytes(_open(db)) == before
    assert regnalmisread.main([db, "--heads-seen", "--revert",
                               "--ledger", path]) == 1


def test_the_command_refuses_a_cache_with_no_page_in_it(tmp_path):
    db = _misread_corpus(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    before = _bytes(_open(db))
    assert regnalmisread.main([db, "--heads-seen", "--apply", "--cache",
                               str(empty), "--ledger",
                               str(tmp_path / "h.csv")]) == 2
    assert _bytes(_open(db)) == before
    assert not os.path.exists(tmp_path / "h.csv")


def test_heads_and_heads_seen_are_not_one_command(tmp_path):
    db = _misread_corpus(tmp_path)
    with pytest.raises(SystemExit) as exc:
        regnalmisread.main([db, "--heads", "--heads-seen"])
    assert exc.value.code == 2


# ------------------------------------------ what the review of 90484aa3 found

def test_a_length_change_one_year_from_the_run_is_not_reached(tmp_path):
    """10 read between runs of 9 is two characters and ONE year: a new roll
    or a turnover, which no head tells from a misread. The heads pass's own
    one-year test uses a one-character pair, which never reaches the far
    branch, so this one pins the far branch's."""
    assert reigns.reign_year_exact("ric2", 9, 2, 5) == 1386
    db = _corpus(tmp_path, [
        ("a1", "1386-01-30", 9), ("a2", "1386-02-04", 9),
        ("m", "1387-02-05", 10, 410, "Feb. 5"),
        ("b1", "1386-02-13", 9), ("b2", "1386-02-18", 9)])
    got = regnalmisread.survey(_open(db))
    assert _left(got["heads_left"], "m") == [regnalmisread._HEADS_FAR]
    assert got["heads_far"] == []


def test_an_act_on_a_verso_is_read_under_the_recto_head_before_it(tmp_path):
    """A verso prints no regnal head; its acts take the recto's before it, so
    the reading asked is the head's leaf (`regnal_leaf`), not the act's: 127
    of the 235 written on 2026-12-14 sit on a verso."""
    db = _corpus(tmp_path, SOUND_BEFORE
                 + [("m", "1384-02-05", 7, 411, "Feb. 5")] + SOUND_AFTER)
    recto = ([[(1500, "7"), (1600, "RICHARD"), (1750, "II.")],
              [(205, "1388.")],
              [(205, "Feb."), (260, "4."),
               (430, "Grant to John Smyth of the keeping of a park.")]],
             None, 410)
    verso = ([[(205, "1388.")], [(205, "Feb."), (260, "5."), (430, TEXT)]],
             None, 411)
    cells, left = _proposals(db, _pages_for(recto, verso))
    assert {c["slug"] for c in cells} == {"m"}, dict(left)
    assert all("leaf 410" in c["why"] for c in cells)


def test_a_range_head_is_left_to_the_range_pass(tmp_path):
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410, head="6-7")))
    assert cells == []
    assert _left(left, "m") == [regnalmisread._SEEN_RANGE]


def test_a_page_reading_another_number_than_the_row_states_is_left(tmp_path):
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410, head="9")))
    assert cells == []
    assert _left(left, "m") == [regnalmisread._SEEN_NOT_STATED]


def test_two_readings_of_one_entry_are_left(tmp_path):
    cells, left = _proposals(_misread_corpus(tmp_path),
                             _pages_for(_page(410), _page(410, (1387,))))
    assert cells == []
    assert _left(left, "m") == [regnalmisread._HELD_AMBIGUOUS]


def test_its_writer_keeps_its_own_ledger_and_refuses_the_heads_ledger(
        tmp_path):
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "seen.csv")
    cells, left = _proposals(db, _pages_for(_page(410)))
    conn = _open(db)
    assert regnalmisread.apply_heads_seen(
        conn, cells, path, unread=regnalmisread.unread_of(left)) == 3
    assert regnalmisread.apply_heads_seen(conn, [], path) == 0   # its own
    with pytest.raises(RuntimeError, match="not etl.regnalmisread --heads\\b"):
        regnalmisread.apply_heads(conn, [], path)
    heads = str(tmp_path / "heads.csv")
    row = dict(refile._row("entries", 3, "m", "entry_date", "x", "y", "z"),
               proposed_by=regnalmisread.HEADS_PROPOSER)
    refile.save_day_ledger([row], heads)
    with pytest.raises(RuntimeError, match="not etl.regnalmisread --heads-seen"):
        regnalmisread.apply_heads_seen(conn, [], heads)


def test_the_gate_fails_when_a_settled_entry_has_drifted(tmp_path,
                                                        monkeypatch):
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "seen.csv")
    cells, left = _proposals(db, _pages_for(_page(410)))
    conn = _open(db)
    regnalmisread.apply_heads_seen(conn, cells, path,
                                   unread=regnalmisread.unread_of(left))
    conn.execute("UPDATE entries SET entry_date='1388-02-06' WHERE slug='m'")
    conn.commit()
    status, _, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL and "1 a third" in detail


def test_an_unreadable_record_of_heads_is_an_exit_not_a_traceback(
        tmp_path, monkeypatch, capsys):
    from etl import regnalturnover
    bad = tmp_path / "heads_seen.csv"
    bad.write_text("identifier,leaf\n")
    monkeypatch.setattr(regnalturnover, "HEADS_SEEN", str(bad))
    db = _misread_corpus(tmp_path)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{IDENT}_leaf410.tsv").write_text(_tsv(_page(410)))
    before = _bytes(_open(db))
    assert regnalmisread.main([db, "--heads-seen", "--cache", str(cache),
                               "--ledger", str(tmp_path / "s.csv")]) == 1
    assert "refusing to read it as no heads read" in capsys.readouterr().err
    assert _bytes(_open(db)) == before


def test_its_companions_never_name_a_bare_sequence_apply(tmp_path,
                                                         monkeypatch, capsys):
    """Written in part, a run leaves rows under the misread head beside rows
    written right, and `etl.sequence --apply` would mark the right ones
    uncertain: 2 of the 5 it named on 2026-12-14. Its companions say report."""
    from etl import regnalturnover
    monkeypatch.setattr(regnalturnover, "HEADS_SEEN", _seen_csv(tmp_path))
    db = _misread_corpus(tmp_path)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{IDENT}_leaf410.tsv").write_text(_tsv(_page(410)))
    assert regnalmisread.main([db, "--heads-seen", "--apply", "--cache",
                               str(cache), "--ledger",
                               str(tmp_path / "s.csv")]) == 0
    out = capsys.readouterr().out
    assert "etl.sequence" in out
    assert "etl.sequence <db> --apply" not in out
