"""A head misread as a year its reign DID have, refuted by its run and its page.

`TODO.md` carried "336 entries of Close Rolls Edward III vol. 9 are dated
five years late": leaves 13-168 are headed `23 EDWARD III.` over `1349.`, and
Tesseract read most of those heads `28`, a year Edward III had, so the parser
dated their entries by it -- 1354 and 1355 -- and the date and the regnal
number agreed with each other. No impossible-figure test can see it. The
class is the whole corpus's: 9,778 entries in 45 volumes, `13` read `18`,
`23` read `28` and `3` read `8` above all, measured on 2026-10-03.

These are the properties that make re-dating them safe:

  * a candidate is a run of one figure whose nearest SOUND neighbours on BOTH
    sides carry one other number, a character from it and two or more years
    from it, because a calendar prints its rolls in order;
  * the bracket is a reason to ask the page, never an answer: where heads
    read 23 and 28 by turns, every sound run of 23 is bracketed by misread
    28s, and its page prints its own head's year (8,732 rows);
  * the entry's own page must print EXACTLY the year the bracketing number
    gives its day; a margin misread by a decade beside a sound head is
    refused by the bracket, which carries the head's own number there;
  * one year off is a new roll or a turnover and is left; two characters
    off admit every candidate and are left;
  * the date, the year and the regnal number move together through
    `etl.refile`'s cell ledger, whose status is read off the corpus; a page
    this machine does not hold withdraws nothing; the revert returns bytes.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile, regnalmisread, regnalturnover, verify   # noqa: E402
from etl.aalt import reigns                                     # noqa: E402

EDW2, EDW3, EDW4 = 3, 4, 9
CODES = {1: "hen3", 2: "edw1", EDW2: "edw2", EDW3: "edw3", EDW4: "edw4"}
IDENT = "calendaroftestclose09grea"
TEXT = "To the sheriff of Kent. Order to deliver the lands of the late earl."


def _corpus(tmp_path, rows, name="c.db", volume_king=EDW3):
    """monarchs, volumes, entries: the columns the walk and the witness read.

    `rows` are (slug, entry_date, regnal_year), optionally followed by (leaf,
    raw_date_text) for an entry whose page is read, and by a monarch id."""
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
                 (f"close/ia_{IDENT}", volume_king))
    for i, r in enumerate(rows, start=1):
        slug, date, regnal, *rest = r
        leaf, raw = rest[:2] if len(rest) >= 2 else (None, None)
        mon = rest[2] if len(rest) >= 3 else volume_king
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, monarch_id, entry_order,"
            " entry_date, year, month, regnal_year, date_confidence, leaf,"
            " raw_date_text, source_url, entry_text)"
            " VALUES (?,?,1,?,?,?,?,?,?,'inferred',?,?,?,?)",
            (i, slug, mon, i, date, int(date[:4]) if date else None,
             int(date[5:7]) if date else None, regnal, leaf, raw,
             f"https://archive.org/details/{IDENT}", TEXT if leaf else None))
    conn.commit()
    conn.close()
    return db


def _open(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn


def _bytes(conn):
    return [tuple(r) for r in conn.execute("SELECT * FROM entries ORDER BY id")]


def _page(leaf, year=None, date="May 10.", head="28", king=("EDWARD", "III.")):
    """One leaf as `ocr_tesseract.tsv_to_page` hands it to the parser: the
    running head, the margin year if the page prints one, and one dated
    entry, margin at x 205 and the body as ONE token at x 430 (see
    test_the_year_the_parser_held_back for why)."""
    lines = [[(1500, head), (1600, king[0]), (1750, king[1])]]
    if year:
        lines.append([(205, f"{year}.")])
    month, day = date.split()
    lines.append([(205, month), (260, day), (430, TEXT)])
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


# 23 Edward III ran 25 January 1349 to 24 January 1350, and 28 Edward III
# 1354-55, so "May 10" under a head read 28 is 1354 and under 23 is 1349.
SOUND_23 = [("a1", "1349-03-05", 23), ("a2", "1349-04-02", 23)]
SOUND_23_AFTER = [("b1", "1349-06-01", 23), ("b2", "1349-07-11", 23)]
MISREAD = ("m", "1354-05-10", 28, 20, "May 10")


def _misread_corpus(tmp_path, name="c.db"):
    return _corpus(tmp_path, SOUND_23 + [MISREAD] + SOUND_23_AFTER, name=name)


def _heads(db, pages):
    conn = _open(db)
    return regnalmisread.head_proposals(conn, regnalmisread.survey(conn),
                                        pages)


def _cells(cells):
    return {(c["slug"], c["column"]): (c["old"], c["new"]) for c in cells}


def _left(left, slug):
    return [w for w, slugs in left.items() if slug in slugs]


# ------------------------------------------------------- the repair itself

def test_the_arithmetic_this_file_rests_on():
    assert reigns.reign_year_exact("edw3", 23, 5, 10) == 1349
    assert reigns.reign_year_exact("edw3", 28, 5, 10) == 1354
    assert reigns.reign_year_exact("edw3", 23, 1, 10) == 1350


def test_a_head_read_28_between_runs_of_23_is_redated_where_its_page_prints_1349(
        tmp_path):
    db = _misread_corpus(tmp_path)
    cells, left = _heads(db, _pages_for(_page(20, 1349)))
    assert _cells(cells) == {
        ("m", "entry_date"): ("1354-05-10", "1349-05-10"),
        ("m", "year"): ("1354", "1349"),
        ("m", "regnal_year"): ("28", "23"),
    }
    assert {c["proposed_by"] for c in cells} == {regnalmisread.HEADS_PROPOSER}
    assert all("prints 1349" in c["why"] for c in cells)


def test_a_january_moves_to_the_next_calendar_year_of_its_true_regnal_year(
        tmp_path):
    """10 January in 28 Edward III is 1355; in 23 Edward III, 1350."""
    db = _corpus(tmp_path, SOUND_23 + [("m", "1355-01-10", 28, 20, "Jan. 10")]
                 + SOUND_23_AFTER)
    cells, _ = _heads(db, _pages_for(_page(20, 1350, "Jan. 10.")))
    assert _cells(cells)[("m", "entry_date")] == ("1355-01-10", "1350-01-10")


# ------------------------------------------------- what the bracket refuses

def test_a_sound_run_between_misread_ones_is_refused_by_its_own_page(tmp_path):
    """The mirror: where heads read 23 and 28 by turns, the run of 23 is
    bracketed by 28s, and its page prints the year its own head gives."""
    db = _corpus(tmp_path, [
        ("x1", "1354-03-05", 28), ("x2", "1354-04-02", 28),
        ("s", "1349-05-10", 23, 20, "May 10"),
        ("y1", "1354-06-01", 28), ("y2", "1354-07-11", 28)])
    cells, left = _heads(db, _pages_for(_page(20, 1349, head="23")))
    assert cells == []
    assert _left(left, "s") == [regnalmisread._HEADS_OWN]


def test_a_margin_misread_by_a_decade_beside_a_sound_head_is_not_reached(
        tmp_path):
    """`1361.` for `1351.` above a sound 25 implies 35, one character from
    25 -- the page alone would move it ten years. The run around it carries
    the head's own number, so it is never a candidate."""
    db = _corpus(tmp_path, [
        ("a1", "1351-03-05", 25), ("a2", "1351-04-02", 25),
        ("m", "1351-05-10", 25, 20, "May 10"),
        ("b1", "1351-06-01", 25)])
    got = regnalmisread.survey(_open(db))
    assert got["heads"] == []


def test_one_year_from_the_run_is_a_new_roll_and_is_left(tmp_path):
    db = _corpus(tmp_path, SOUND_23 + [("m", "1350-05-10", 24, 20, "May 10")]
                 + SOUND_23_AFTER)
    got = regnalmisread.survey(_open(db))
    assert got["heads"] == []
    assert got["seen"]["bracketed by the next or the last regnal year"] == 1


def test_two_characters_from_the_run_is_left_and_named(tmp_path):
    """Close vol. 9 leaves 149-150: heads read 48 for 23, dated 1374."""
    db = _corpus(tmp_path, SOUND_23 + [("m", "1374-05-10", 48, 20, "May 10")]
                 + SOUND_23_AFTER)
    got = regnalmisread.survey(_open(db))
    assert got["heads"] == []
    assert _left(got["heads_left"], "m") == [regnalmisread._HEADS_FAR]


def test_both_sides_must_carry_the_number(tmp_path):
    db = _corpus(tmp_path, SOUND_23 + [MISREAD] + [
        ("b1", "1350-06-01", 24), ("b2", "1350-07-11", 24)])
    assert regnalmisread.survey(_open(db))["heads"] == []


def test_a_row_whose_date_is_not_its_heads_is_not_this_fault(tmp_path):
    """A 28 dated 1349 got its date from the margin, not from the head."""
    db = _corpus(tmp_path, SOUND_23 + [("m", "1349-05-10", 28, 20, "May 10")]
                 + SOUND_23_AFTER)
    assert regnalmisread.survey(_open(db))["heads"] == []


def test_another_reigns_entry_is_not_reached(tmp_path):
    """Its reign is the doubtful part; the Edward II blocks are their own
    item. 18 Edward II is 1325 and 13 Edward II 1320, both real, so only
    the reign guard stands between this row and a re-dating under the
    wrong king: the `EDWARD II.` heads of Close Edward III vol. 4."""
    assert reigns.reign_year_exact("edw2", 18, 5, 10) == 1325
    assert reigns.reign_year_exact("edw2", 13, 5, 10) == 1320
    db = _corpus(tmp_path, [
        ("a1", "1339-03-05", 13), ("a2", "1339-04-02", 13),
        ("m", "1325-05-10", 18, 20, "May 10", EDW2),
        ("b1", "1339-06-01", 13)])
    assert regnalmisread.survey(_open(db))["heads"] == []


def test_an_impossible_figure_between_is_not_a_neighbour(tmp_path):
    """Close vol. 9 interleaves its 23s and misread 28s with heads read 98,
    a figure no reign had, dated from the margin. They are not sound, so
    the bracket looks past them to the 23s."""
    db = _corpus(tmp_path, SOUND_23 + [("i", "1349-04-20", 98), MISREAD,
                                       ("j", "1349-05-20", 98)]
                 + SOUND_23_AFTER)
    got = regnalmisread.survey(_open(db))
    assert [(c["entry"]["slug"], c["number"]) for c in got["heads"]] == [
        ("m", 23)]


def test_a_day_the_true_year_does_not_hold_is_left(tmp_path):
    """29 February 1352 under a head read 26 between runs of 21: 21 Edward
    III's February is 1347's, which has no 29th."""
    db = _corpus(tmp_path, [
        ("a1", "1347-03-05", 21), ("m", "1352-02-29", 26, 20, "Feb. 29"),
        ("b1", "1347-06-01", 21)])
    got = regnalmisread.survey(_open(db))
    assert got["heads"] == []
    assert _left(got["heads_left"], "m") == [regnalmisread._HEADS_NO_DAY]


# ----------------------------------------------------------- the page decides

@pytest.mark.parametrize("page_year, why", [
    (1354, regnalmisread._HEADS_OWN),          # the page agrees with the head
    (1849, regnalmisread._HEADS_ANOTHER),      # a misread margin, leaf 26
    (None, regnalmisread._HELD_NO_YEAR),       # no year above it
])
def test_the_page_must_print_the_year_the_run_gives(tmp_path, page_year, why):
    db = _misread_corpus(tmp_path)
    cells, left = _heads(db, _pages_for(_page(20, page_year)))
    assert cells == []
    assert _left(left, "m") == [why]


def test_a_volume_with_no_page_here_is_left_and_named(tmp_path):
    db = _misread_corpus(tmp_path)
    cells, left = _heads(db, lambda name: None)
    assert cells == []
    assert regnalmisread.unread_of(left) == {"m"}


# ------------------------------------------------------------- the ledger

def test_apply_then_revert_returns_the_bytes_and_a_second_apply_is_nothing(
        tmp_path):
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "heads.csv")
    before = _bytes(_open(db))
    pages = _pages_for(_page(20, 1349))
    cells, left = _heads(db, pages)
    conn = _open(db)
    assert regnalmisread.apply_heads(conn, cells, path,
                                     unread=regnalmisread.unread_of(left)) == 3
    assert tuple(conn.execute("SELECT entry_date, year, regnal_year FROM"
                              " entries WHERE slug='m'").fetchone()) == (
        "1349-05-10", 1349, 23)
    again, _ = _heads(db, pages)
    assert again == []                       # it may be run twice
    assert regnalmisread.heads_held(conn, path)["written"] == ["m"]
    n, skipped = regnalmisread.revert_heads(conn, path)
    assert (n, skipped) == (3, [])
    assert _bytes(_open(db)) == before


def test_a_page_this_machine_lacks_withdraws_nothing_after_a_revert(tmp_path):
    """The reach's 2026-10-03 fault, which this repair must not repeat: after
    a revert, a run with no cache would otherwise withdraw every row under a
    note saying the page no longer prints the year, and since a revert never
    restores a withdrawn row, nothing could put the corpus back."""
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "heads.csv")
    cells, left = _heads(db, _pages_for(_page(20, 1349)))
    conn = _open(db)
    regnalmisread.apply_heads(conn, cells, path,
                              unread=regnalmisread.unread_of(left))
    regnalmisread.revert_heads(conn, path)
    none, left = _heads(db, lambda name: None)
    assert regnalmisread.apply_heads(conn, none, path,
                                     unread=regnalmisread.unread_of(left)) == 0
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"proposed"}


def test_another_passes_ledger_is_refused(tmp_path):
    """One writer serves the reign days, the reach and this; a ledger is
    undone by the pass that wrote it."""
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    row = dict(refile._row("entries", 3, "m", "entry_date", "1354-05-10",
                           "1349-05-10", "x"), proposed_by="etl.regnalturnover")
    refile.save_day_ledger([row], path)
    with pytest.raises(RuntimeError, match="not etl.regnalmisread --heads"):
        regnalmisread.revert_heads(_open(db), path)
    with pytest.raises(RuntimeError, match="not etl.regnalturnover"):
        regnalturnover.revert_reach(_open(db), _heads_ledger(tmp_path, db))


def _heads_ledger(tmp_path, db):
    path = str(tmp_path / "heads_owned.csv")
    cells, _ = _heads(db, _pages_for(_page(20, 1349)))
    regnalmisread.apply_heads(_open(db), cells, path, write=False)
    return path


def test_the_regnal_number_is_a_column_the_cell_ledger_writes():
    assert refile._WRITABLE[("entries", "regnal_year")] is int


def test_the_ceiling_is_an_error_not_a_shorter_list(tmp_path, monkeypatch):
    db = _misread_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_HEADS", 0)
    with pytest.raises(regnalmisread.TooManyHeads):
        _heads(db, _pages_for(_page(20, 1349)))


# --------------------------------------------------------------- the gate

def _gate(db, path, monkeypatch):
    monkeypatch.setattr(regnalmisread, "HEADS_LEDGER", path)
    ck = verify.Checks()
    verify.check_no_head_its_run_and_page_refute_is_undone(_open(db), ck)
    assert len(ck.results) == 1
    return ck.results[0]


def test_the_gate_fails_with_no_ledger_passes_once_applied_and_fails_after_a_revert(
        tmp_path, monkeypatch):
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "heads.csv")
    status, _, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL and "1 entries" in detail
    cells, left = _heads(db, _pages_for(_page(20, 1349)))
    regnalmisread.apply_heads(_open(db), cells, path,
                              unread=regnalmisread.unread_of(left))
    status, _, detail = _gate(db, path, monkeypatch)
    assert status == verify.PASS and "all 1 entries" in detail
    regnalmisread.revert_heads(_open(db), path)
    status, _, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL and "1 of the 1" in detail


# ------------------------------------------------------------ the command

def test_the_command_reads_the_cache_applies_and_reverts(tmp_path):
    db = _misread_corpus(tmp_path)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{IDENT}_leaf20.tsv").write_text(_tsv(_page(20, 1349)))
    path = str(tmp_path / "heads.csv")
    before = _bytes(_open(db))
    assert regnalmisread.main([db, "--heads", "--apply", "--cache",
                               str(cache), "--ledger", path]) == 0
    assert _open(db).execute("SELECT entry_date FROM entries WHERE"
                             " slug='m'").fetchone()[0] == "1349-05-10"
    with open(path, newline="") as fh:
        assert {r["status"] for r in csv.DictReader(fh)} == {"acted"}
    assert regnalmisread.main([db, "--heads", "--revert",
                               "--ledger", path]) == 0
    assert _bytes(_open(db)) == before
    # nothing left to put back is a non-zero exit, not a quiet success
    assert regnalmisread.main([db, "--heads", "--revert",
                               "--ledger", path]) == 1


def test_the_command_refuses_a_cache_with_no_page_in_it(tmp_path):
    db = _misread_corpus(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    before = _bytes(_open(db))
    assert regnalmisread.main([db, "--heads", "--apply", "--cache",
                               str(empty), "--ledger",
                               str(tmp_path / "h.csv")]) == 2
    assert _bytes(_open(db)) == before
    assert not os.path.exists(tmp_path / "h.csv")


# ------------------------------------------ what the review of 681a9e2e found

def test_one_misreading_that_explains_the_head_and_the_page_is_refused(
        tmp_path):
    """Edward IV's years begin 4 March 1461, so 3 Edward IV is 1463 and 8 is
    1468: the head's units digit IS the margin's. Leaf 296 of
    `calendarpatentr14offigoog` prints `3 EDWARD IV.` over `1463.`, both
    right; its neighbours' heads were misread 8, and its margin `1468.` by
    the same 3/8. The page is then no second witness."""
    assert reigns.reign_year_exact("edw4", 3, 7, 5) == 1463
    assert reigns.reign_year_exact("edw4", 8, 7, 5) == 1468
    db = _corpus(tmp_path, [
        ("a1", "1468-04-02", 8), ("a2", "1468-05-11", 8),
        ("m", "1463-07-05", 3, 20, "July 5"),
        ("b1", "1468-08-01", 8)], volume_king=EDW4)
    cells, left = _heads(db, _pages_for(_page(20, 1468, "July 5.", head="3",
                                              king=("EDWARD", "IV."))))
    assert cells == []
    assert _left(left, "m") == [regnalmisread._HEADS_ONE_MISREADING]


def test_a_page_missing_from_a_partial_cache_withdraws_nothing(tmp_path):
    """`cached_pages` hands a missing leaf over as an empty page, so the
    entry reads "not read", not "no page": the review withdrew 19 entries
    that way. Both are this machine's ignorance, and neither is a verdict."""
    db = _corpus(tmp_path, SOUND_23 + [MISREAD, ("n", "1354-05-12", 28, 21,
                                                 "May 12")] + SOUND_23_AFTER)
    path = str(tmp_path / "heads.csv")
    both = _pages_for(_page(20, 1349), _page(21, 1349, "May 12."))
    cells, left = _heads(db, both)
    conn = _open(db)
    assert regnalmisread.apply_heads(conn, cells, path,
                                     unread=regnalmisread.unread_of(left)) == 6
    regnalmisread.revert_heads(conn, path)
    cells, left = _heads(db, _pages_for(_page(20, 1349), (([], None, 21))))
    assert regnalmisread.unread_of(left) == {"n"}
    assert regnalmisread.apply_heads(conn, cells, path,
                                     unread=regnalmisread.unread_of(left)) == 3
    status = {r["slug"]: r["status"] for r in refile.read_day_ledger(path)}
    assert status == {"m": "acted", "n": "proposed"}


def test_the_command_exits_1_while_a_settled_entry_is_unwritten(tmp_path):
    """The gate names `--heads --apply` as its repair, so the command may not
    exit 0 over a corpus the gate would fail."""
    db = _corpus(tmp_path, SOUND_23 + [MISREAD, ("n", "1354-05-12", 28, 21,
                                                 "May 12")] + SOUND_23_AFTER)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{IDENT}_leaf20.tsv").write_text(_tsv(_page(20, 1349)))
    (cache / f"{IDENT}_leaf21.tsv").write_text(_tsv(_page(21, 1349, "May 12.")))
    path = str(tmp_path / "heads.csv")
    args = [db, "--heads", "--apply", "--cache", str(cache), "--ledger", path]
    assert regnalmisread.main(args) == 0
    assert regnalmisread.main([db, "--heads", "--revert", "--ledger", path]) == 0
    (cache / f"{IDENT}_leaf21.tsv").unlink()
    assert regnalmisread.main(args) == 1          # n is kept, and still old


def test_the_gate_fails_when_a_settled_entry_has_drifted(tmp_path,
                                                        monkeypatch):
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "heads.csv")
    cells, left = _heads(db, _pages_for(_page(20, 1349)))
    conn = _open(db)
    regnalmisread.apply_heads(conn, cells, path,
                              unread=regnalmisread.unread_of(left))
    conn.execute("UPDATE entries SET entry_date='1349-05-11' WHERE slug='m'")
    conn.commit()
    assert regnalmisread.heads_held(conn, path)["drifted"] == ["m"]
    status, _, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL and "1 a third" in detail


def test_a_caller_that_names_no_unread_pages_withdraws_nothing(tmp_path):
    db = _misread_corpus(tmp_path)
    path = str(tmp_path / "heads.csv")
    cells, _ = _heads(db, _pages_for(_page(20, 1349)))
    regnalmisread.apply_heads(_open(db), cells, path, write=False)
    assert regnalmisread.apply_heads(_open(db), [], path) == 0
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"proposed"}


def test_the_ceiling_is_the_class_and_not_one_less(tmp_path, monkeypatch):
    db = _misread_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_HEADS", 1)
    cells, _ = _heads(db, _pages_for(_page(20, 1349)))
    assert len({c["slug"] for c in cells}) == 1


def test_only_and_heads_are_not_one_command(tmp_path):
    db = _misread_corpus(tmp_path)
    with pytest.raises(SystemExit) as exc:
        regnalmisread.main([db, "--heads", "--only", "dates"])
    assert exc.value.code == 2
