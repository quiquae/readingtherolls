"""The year-early turnovers that neither repair could reach.

`etl.regnalturnover` re-dated 17,032 entries dated one year early at their
own regnal turnover -- the accession month given wholly to the earlier year --
and left two shapes of the same fault where it could not stand on the reign:

  * 240 whose reign is not their volume's majority king. Most sit in volumes
    that really do calendar two reigns (Charter Rolls vol. 2 and 5, Patent
    Rolls 1476-85), but 13 sit inside a block of an EDWARD II misread in an
    Edward III volume: Tesseract dropped the third I from thirteen running
    heads in a row, so the reign itself is wrong and the arithmetic with it.
  * 366 entries of a king's FIRST regnal year that `etl.refile` had already
    filed under his predecessor, because the year-early date fell before the
    accession. Under the wrong king "regnal year 1" is decades before their
    date, so no gate saw them.

These are the properties that make reaching them safe:

  * the ingest-time rule is CALLED, under the reign that actually governs the
    arithmetic -- for a first-year entry, the successor's -- and not restated;
  * a reign is believed only where its volume prints it at that point: the
    volume holds sound entries of it, and has not already printed a sound
    entry of a LATER reign, because a calendar prints its rolls in order;
  * the entry's own page must print the year the arithmetic gives, EXACTLY.
    A whole run can share one misread head -- Charter vol. 5's `11-13 RICHARD
    II` spread was read as 13, and "correcting" its June rows would have
    moved them from one year wrong to two -- so the run cannot vouch for
    itself, and a margin read one glyph off is not a witness yet;
  * an entry whose number its predecessor's reign holds is not this fault:
    1 Edward V really does contain June 1483;
  * the date, the year and -- for a first-year entry -- the king move
    together, through `etl.refile`'s cell ledger, whose status is read off
    the corpus; nothing else moves, and the revert returns the bytes.
"""
from __future__ import annotations

import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile, regnalturnover, verify                  # noqa: E402
from etl.aalt import reigns                                     # noqa: E402

# The served corpus's own monarch ids.
HEN3, EDW1, EDW2, EDW3, RIC2, EDW4, EDW5, RIC3 = 1, 2, 3, 4, 5, 9, 10, 11
CODES = {HEN3: "hen3", EDW1: "edw1", EDW2: "edw2", EDW3: "edw3",
         RIC2: "ric2", EDW4: "edw4", EDW5: "edw5", RIC3: "ric3"}

IDENT = "calendaroftestclose01grea"
URL = f"https://archive.org/details/{IDENT}"
TEXT = "To the sheriff of Kent. Order to deliver the lands of the late earl."


def _corpus(tmp_path, rows, volume_king=EDW3, ident=IDENT, name="c.db"):
    """monarchs, volumes, entries: the columns the walk and the witness read.

    `rows` are (slug, monarch_id, entry_date, regnal_year), optionally followed
    by (leaf, raw_date_text, entry_text) for an entry whose page is read."""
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
        " date_confidence TEXT, leaf INTEGER, raw_date_text TEXT,"
        " source_url TEXT, entry_text TEXT);")
    conn.executemany("INSERT INTO monarchs VALUES (?,?)", CODES.items())
    conn.execute("INSERT INTO volumes VALUES (1, ?, ?, 'Test volume')",
                 (f"close/ia_{ident}", volume_king))
    for i, r in enumerate(rows, start=1):
        slug, mon, date, regnal, *page = r
        leaf, raw, text = page if page else (None, None, None)
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, monarch_id, entry_order,"
            " entry_date, year, month, regnal_year, date_confidence, leaf,"
            " raw_date_text, source_url, entry_text)"
            " VALUES (?,?,1,?,?,?,?,?,?,'inferred',?,?,?,?)",
            (i, slug, mon, i, date, int(date[:4]) if date else None,
             int(date[5:7]) if date else None, regnal, leaf, raw,
             f"https://archive.org/details/{ident}", text))
    conn.commit()
    conn.close()
    return db


def _open(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn


def _bytes(conn):
    return [tuple(r) for r in conn.execute("SELECT * FROM entries ORDER BY id")]


def _page(leaf, year=None, date="Jan. 5.", text=TEXT, head=("1", "EDWARD",
                                                             "III.")):
    """One leaf in the shape `ocr_tesseract.tsv_to_page` hands the parser:
    the running head, the margin year if the page prints one, and one dated
    entry, margin at x 205 and the body as ONE token at x 430 so that a
    fixture volume stays under the 50 words below which the parser stops
    measuring its gutter (see test_the_year_the_parser_held_back)."""
    lines = [[(1500, head[0]), (1600, head[1]), (1750, head[2])]]
    if year:
        lines.append([(205, f"{year}.")])
    month, day = date.split()
    lines.append([(205, month), (260, day), (430, text)])
    return (lines, None, leaf)


def _pages_for(*pages, ident=IDENT):
    return lambda name: list(pages) if name == ident else None


# Edward III's first regnal year began 25 January 1327, so 5 January in it is
# 1328. The month-only rule gave the whole of January to 1327, which is
# before the accession, so `etl.refile` filed the entry under Edward II.
SOUND_EDW3 = [("s1", EDW3, "1327-03-05", 1), ("s2", EDW3, "1327-05-10", 1),
              ("s3", EDW3, "1327-09-01", 1), ("s4", EDW3, "1327-12-20", 1)]
FIRST_YEAR = ("jan", EDW2, "1327-01-05", 1, 20, "Jan. 5", TEXT)


def _first_year_corpus(tmp_path, name="c.db"):
    return _corpus(tmp_path, SOUND_EDW3 + [FIRST_YEAR], name=name)


def _reach(db, pages):
    conn = _open(db)
    return regnalturnover.reach_proposals(conn, regnalturnover.survey(conn),
                                          pages)


def _cells(cells):
    return {(c["slug"], c["column"]): (c["old"], c["new"]) for c in cells}


# --------------------------------------------- a first year under the old king

def test_a_first_year_entry_under_its_predecessor_is_redated_and_refiled(
        tmp_path):
    db = _first_year_corpus(tmp_path)
    cells, left = _reach(db, _pages_for(_page(20, 1328)))
    assert _cells(cells) == {
        ("jan", "entry_date"): ("1327-01-05", "1328-01-05"),
        ("jan", "year"): ("1327", "1328"),
        ("jan", "monarch_id"): (str(EDW2), str(EDW3)),
    }
    assert {c["table"] for c in cells} == {"entries"}
    assert {c["proposed_by"] for c in cells} == {"etl.regnalturnover"}


def test_the_rule_is_called_under_the_successor_and_says_so(tmp_path):
    """Under Edward II "regnal 1" is 1307-08, so the rule there can only
    contradict the date; under Edward III it corrects it by exactly a year."""
    db = _first_year_corpus(tmp_path)
    got = regnalturnover.survey(_open(db))
    assert [(c["slug"], c["kind"], c["filed"], c["reign"])
            for c in got["reach"]] == [
        ("jan", regnalturnover.FIRST_YEAR, "edw2", "edw3")]
    assert got["reach"][0]["new_entry_date"] == "1328-01-05"
    assert reigns.reign_year_exact("edw3", 1, 1, 5) == 1328
    # and the first repair still acts on nothing here
    assert got["act"] == []


def test_a_first_year_its_predecessor_also_had_is_not_this_fault(tmp_path):
    """1 Edward V ran 9 April to 25 June 1483, so "June 10" in it IS 1483.
    Richard III's turnover window would happily call it a year early."""
    assert reigns.reign_year_exact("ric3", 1, 6, 10) == 1484
    db = _corpus(tmp_path, [
        ("r1", RIC3, "1483-07-10", 1), ("r2", RIC3, "1483-10-02", 1),
        ("edw5", EDW5, "1483-06-10", 1, 20, "June 10", TEXT),
    ], volume_king=RIC3)
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []


# ------------------------------------------------- another reign's volume

def _richard_iii_corpus(tmp_path, page_year=1484, name="c.db"):
    """Patent Rolls 1476-85: Edward IV's majority, then Richard III. 1 Richard
    III began 26 June 1483, so "June 10" under it is 10 June 1484."""
    rows = [("e1", EDW4, "1482-05-01", 22), ("e2", EDW4, "1482-08-10", 22),
            ("e3", EDW4, "1482-11-20", 22), ("e4", EDW4, "1483-01-15", 22),
            ("e5", EDW4, "1483-02-15", 22),
            ("r1", RIC3, "1483-07-10", 1), ("r2", RIC3, "1483-10-02", 1),
            ("r3", RIC3, "1484-02-14", 1), ("r4", RIC3, "1484-05-20", 1),
            ("june", RIC3, "1483-06-10", 1, 30, "June 10", TEXT)]
    db = _corpus(tmp_path, rows, volume_king=EDW4, name=name)
    return db, _pages_for(_page(30, page_year, "June 10.",
                                head=("1", "RICHARD", "III.")))


def test_another_reigns_volume_is_reached_where_it_prints_that_reign(tmp_path):
    db, pages = _richard_iii_corpus(tmp_path)
    cells, _ = _reach(db, pages)
    assert _cells(cells) == {
        ("june", "entry_date"): ("1483-06-10", "1484-06-10"),
        ("june", "year"): ("1483", "1484"),
    }


def test_a_reign_printed_after_a_later_one_is_a_misread(tmp_path):
    """Close Rolls Edward III vol. 4, leaves 521-546: thirteen heads in a row
    read `12 EDWARD II.` for `12 EDWARD III.`, so 174 acts of 1338 were dated
    under Edward II in 1318. A calendar prints its rolls in order, and this
    one had already printed Edward III. Re-dating 1318 to 1319 would move a
    date that is twenty years wrong by one more year. The block sits between
    sound pages of the right reign, so it is the FIRST sound Edward III entry
    that refuses it: the last one comes after it."""
    db = _corpus(tmp_path, [
        ("s1", EDW3, "1338-02-10", 12), ("s2", EDW3, "1338-04-01", 12),
        ("s3", EDW3, "1338-05-20", 12),
        ("b1", EDW2, "1318-08-01", 12), ("b2", EDW2, "1318-10-01", 12),
        ("b3", EDW2, "1319-03-01", 12),
        ("misread", EDW2, "1318-07-03", 12, 40, "July 3", TEXT),
        ("s4", EDW3, "1338-09-01", 12),
    ], volume_king=EDW3)
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []
    why = [w for w, slugs in got["left"].items() if "misread" in slugs]
    assert len(why) == 1 and "REIGN is the doubtful part" in why[0]
    assert "later reign" in why[0]


def test_a_reign_its_volume_hardly_prints_is_not_believed(tmp_path):
    """One stray Richard II entry in an Edward III volume is not a volume
    that calendars Richard II."""
    db = _corpus(tmp_path, [
        ("s1", EDW3, "1376-03-05", 50), ("s2", EDW3, "1376-05-10", 50),
        ("stray", RIC2, "1380-06-04", 4, 40, "June 4", TEXT),
    ], volume_king=EDW3)
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []
    assert any("REIGN is the doubtful part" in w and "stray" in slugs
               for w, slugs in got["left"].items())


# ----------------------------------------------------------- the page decides

@pytest.mark.parametrize("page_year, why", [
    (1327, "already carries"),       # the page agrees with the old date
    (1330, "another year"),          # a misread figure: 1311 on CPR p. 359
    (1828, "another year"),          # a misread margin is not a witness yet
    (None, "no year"),               # the page prints none above it
])
def test_the_page_must_print_the_corrected_year(tmp_path, page_year, why):
    db = _first_year_corpus(tmp_path)
    cells, left = _reach(db, _pages_for(_page(20, page_year)))
    assert cells == []
    assert any(why in w and "jan" in slugs for w, slugs in left.items()), left


def test_a_volume_with_no_page_on_this_machine_is_left(tmp_path):
    db = _first_year_corpus(tmp_path)
    cells, left = _reach(db, lambda name: None)
    assert cells == []
    assert any("Tesseract cache" in w for w in left)


def test_the_survey_alone_writes_nothing_and_reads_no_page(tmp_path):
    db = _first_year_corpus(tmp_path)
    conn = _open(db)
    before = _bytes(conn)
    got = regnalturnover.survey(conn)
    assert len(got["reach"]) == 1
    assert _bytes(_open(db)) == before


# ------------------------------------------------------------------ the write

def test_apply_moves_the_date_the_year_and_the_king_and_nothing_else(tmp_path):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    conn = _open(db)
    before = {r["slug"]: dict(r) for r in conn.execute("SELECT * FROM entries")}
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    assert regnalturnover.apply_reach(conn, cells, path) == 3
    after = {r["slug"]: dict(r) for r in _open(db).execute(
        "SELECT * FROM entries")}
    moved = {(s, k) for s in before for k in before[s]
             if before[s][k] != after[s][k]}
    assert moved == {("jan", "entry_date"), ("jan", "year"),
                     ("jan", "monarch_id")}
    assert after["jan"]["regnal_year"] == 1           # the evidence stays
    assert after["jan"]["date_confidence"] == "inferred"
    assert after["jan"]["monarch_id"] == EDW3


def test_apply_then_revert_returns_the_bytes(tmp_path):
    db, pages = _richard_iii_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    conn = _open(db)
    before = _bytes(conn)
    cells, _ = _reach(db, pages)
    assert regnalturnover.apply_reach(conn, cells, path) == 2
    assert _bytes(_open(db)) != before
    n, skipped = regnalturnover.revert_reach(conn, path)
    assert (n, skipped) == (2, [])
    assert _bytes(_open(db)) == before


def test_a_second_run_finds_nothing_to_reach(tmp_path):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    pages = _pages_for(_page(20, 1328))
    cells, _ = _reach(db, pages)
    regnalturnover.apply_reach(_open(db), cells, path)
    assert regnalturnover.survey(_open(db))["reach"] == []
    again, _ = _reach(db, pages)
    assert again == []
    assert regnalturnover.apply_reach(_open(db), again, path) == 0


def test_the_originals_are_on_disk_before_the_corpus_is_written(tmp_path):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    assert regnalturnover.apply_reach(_open(db), cells, path,
                                      write=False) == 0
    held = refile.read_day_ledger(path)
    assert {(r["column"], r["old"], r["status"]) for r in held} == {
        ("entry_date", "1327-01-05", "proposed"), ("year", "1327", "proposed"),
        ("monarch_id", str(EDW2), "proposed")}
    assert _open(db).execute("SELECT entry_date FROM entries WHERE"
                             " slug='jan'").fetchone()[0] == "1327-01-05"


def test_a_ledger_acted_on_one_copy_still_corrects_another(tmp_path):
    """The trap 2026-10-02's review found in refile: a ledger's status is a
    fact about one corpus. The repository's file will say `acted`; a second
    copy of the corpus must still be corrected through it."""
    a = _first_year_corpus(tmp_path, name="a.db")
    b = _first_year_corpus(tmp_path, name="b.db")
    path = str(tmp_path / "reach.csv")
    pages = _pages_for(_page(20, 1328))
    cells, _ = _reach(a, pages)
    regnalturnover.apply_reach(_open(a), cells, path)
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"acted"}
    cells, _ = _reach(b, pages)
    assert regnalturnover.apply_reach(_open(b), cells, path) == 3
    assert tuple(_open(b).execute("SELECT entry_date, monarch_id FROM entries"
                                  " WHERE slug='jan'").fetchone()) == (
        "1328-01-05", EDW3)


def test_the_ceiling_is_an_error_and_not_a_shorter_list(tmp_path,
                                                        monkeypatch):
    db = _first_year_corpus(tmp_path)
    monkeypatch.setattr(regnalturnover, "MAX_REACHED", 0)
    with pytest.raises(regnalturnover.TooManyToReach, match="ceiling is 0"):
        _reach(db, _pages_for(_page(20, 1328)))


def test_the_cell_ledger_may_carry_a_date_and_a_year():
    assert ("entries", "entry_date") in refile._WRITABLE
    assert refile._WRITABLE[("entries", "year")] is int


# ----------------------------------------------------------------- the gate

def _gate(db, path, monkeypatch):
    monkeypatch.setattr(regnalturnover, "REACH_LEDGER", path)
    ck = verify.Checks()
    verify.check_no_turnover_its_own_page_settles_is_undone(_open(db), ck)
    assert len(ck.results) == 1
    return ck.results[0]


def test_the_gate_fails_while_a_settled_turnover_is_not_in_the_corpus(
        tmp_path, monkeypatch):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    regnalturnover.apply_reach(_open(db), cells, path, write=False)
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL
    assert "1 of the 1" in detail and "--reach --apply" in detail


def test_the_gate_passes_once_it_is_and_says_what_is_left(tmp_path,
                                                         monkeypatch):
    db = _corpus(tmp_path, SOUND_EDW3 + [
        FIRST_YEAR, ("feb", EDW2, "1327-01-09", 1, 21, "Jan. 9", TEXT)])
    path = str(tmp_path / "reach.csv")
    # leaf 21 prints no year, so "feb" is left; "jan" is reached
    cells, _ = _reach(db, _pages_for(_page(20, 1328),
                                     _page(21, None, "Jan. 9.")))
    regnalturnover.apply_reach(_open(db), cells, path)
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.PASS
    assert "all 1 entries" in detail
    assert "1 more" in detail


def test_the_gate_says_when_the_ledger_names_another_corpus(tmp_path,
                                                           monkeypatch):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    regnalturnover.apply_reach(_open(db), cells, path)
    other = _corpus(tmp_path, SOUND_EDW3, name="other.db")
    status, _name, detail = _gate(other, path, monkeypatch)
    assert status == verify.PASS
    assert "slug this corpus does not hold" in detail


# ------------------------------------------------------------- the command

def _tsv(page):
    """The page above as the Tesseract TSV the cache would hold."""
    rows = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft"
            "\ttop\twidth\theight\tconf\ttext"]
    for li, line in enumerate(page[0], 1):
        for wi, (x, word) in enumerate(line, 1):
            rows.append(f"5\t1\t1\t1\t{li}\t{wi}\t{x}\t{60 * li}\t50\t30\t95"
                        f"\t{word}")
    return "\n".join(rows) + "\n"


def test_the_command_reaches_through_the_cache_and_reverts(tmp_path):
    db = _first_year_corpus(tmp_path)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / f"{IDENT}_leaf20.tsv").write_text(_tsv(_page(20, 1328)))
    path = str(tmp_path / "reach.csv")
    before = _bytes(_open(db))
    assert regnalturnover.main([db, "--reach", "--apply", "--cache",
                                str(cache), "--ledger", path]) == 0
    assert _open(db).execute("SELECT entry_date FROM entries WHERE"
                             " slug='jan'").fetchone()[0] == "1328-01-05"
    assert regnalturnover.main([db, "--reach", "--revert",
                                "--ledger", path]) == 0
    assert _bytes(_open(db)) == before
    # nothing left to put back is a non-zero exit, not a quiet success
    assert regnalturnover.main([db, "--reach", "--revert",
                                "--ledger", path]) == 1


# ----------------------------------------------- what the first commit lacked

def test_a_successor_whose_reign_ended_within_the_year_is_not_reached(tmp_path):
    """1 Edward V began 9 April 1483, so "April 5" in it would be 1484, and
    Edward V was deposed on 25 June 1483: the arithmetic lands outside the
    reign it is the arithmetic of. Refiling by that date would move the
    entry to Richard III with an Edward V number, so it is not reached."""
    assert reigns.reign_year_exact("edw5", 1, 4, 5) == 1484
    db = _corpus(tmp_path, [
        ("e1", EDW4, "1482-05-01", 22), ("e2", EDW4, "1483-02-15", 22),
        ("v1", EDW5, "1483-05-01", 1),
        ("april", EDW4, "1483-04-05", 1, 30, "April 5", TEXT),
    ], volume_king=EDW4)
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []
    assert any("drop the regnal claim" in w and "april" in s
               for w, s in got["left"].items())


def test_a_successor_printed_after_a_later_reign_is_not_believed(tmp_path):
    """The reign guard asks the same question of a first year's SUCCESSOR
    as of any other reign: had the volume already printed a later one?"""
    db = _corpus(tmp_path, [
        ("r1", RIC2, "1380-07-10", 4), ("r2", RIC2, "1380-08-01", 4),
    ] + SOUND_EDW3 + [FIRST_YEAR], volume_king=EDW3)
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []
    why = [w for w, slugs in got["left"].items() if "jan" in slugs]
    assert len(why) == 1 and "later reign" in why[0] \
        and "successor" in why[0]


def test_the_walk_counts_what_one_batch_call_of_the_rule_would(tmp_path):
    """The rule is called one row at a time so that each verdict is its own
    word. That must not change what it says: the counts are a batch call's."""
    from etl.aalt import reader
    rows = SOUND_EDW3 + [FIRST_YEAR, ("x", EDW3, "1330-03-01", 90),
                         ("y", EDW3, "1340-01-10", 14)]
    db = _corpus(tmp_path, rows)
    got = regnalturnover.survey(_open(db))
    batch = [dict(r, reign=CODES[r["monarch_id"]]) for r in map(dict, _open(
        db).execute("SELECT id, slug, entry_date, year, month, regnal_year,"
                    " monarch_id, date_confidence FROM entries"))]
    want = reader.settle_regnal_years(batch, (None, None))
    assert {k: got["seen"][f"rule says {k}"] for k in want} == want
    assert sum(want.values()) == len(rows)


def test_the_gate_with_no_ledger_fails_while_the_survey_still_reaches(
        tmp_path, monkeypatch):
    db = _first_year_corpus(tmp_path)
    status, _name, detail = _gate(db, str(tmp_path / "none.csv"), monkeypatch)
    assert status == verify.FAIL
    assert "1 entries" in detail and "--reach --write-ledger" in detail
    sound = _corpus(tmp_path, SOUND_EDW3, name="sound.db")
    status, _name, detail = _gate(sound, str(tmp_path / "none.csv"),
                                  monkeypatch)
    assert status == verify.PASS and "no ledger" in detail


def test_the_gate_fails_when_a_reached_entry_has_drifted(tmp_path,
                                                         monkeypatch):
    """A third value -- a later pass, a rebuild -- is not the reached date."""
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    regnalturnover.apply_reach(_open(db), cells, path)
    conn = _open(db)
    conn.execute("UPDATE entries SET entry_date='1329-01-05' WHERE slug='jan'")
    conn.commit()
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL
    assert "0 still hold the old value, 1 a third" in detail


def test_apply_exits_non_zero_where_it_cannot_reach_what_the_ledger_settles(
        tmp_path):
    """The gate names `--reach --apply` as its repair, so the command may not
    exit 0 over a corpus the gate would still fail: here a second copy, on a
    machine with no page of the volume cached."""
    a = _first_year_corpus(tmp_path, name="a.db")
    b = _first_year_corpus(tmp_path, name="b.db")
    path = str(tmp_path / "reach.csv")
    cells, _ = _reach(a, _pages_for(_page(20, 1328)))
    regnalturnover.apply_reach(_open(a), cells, path)
    elsewhere = _cache_with(tmp_path, "elsewhere", _page(20, 1328),
                            ident="someothervolume00grea")
    assert regnalturnover.main([b, "--reach", "--apply", "--cache",
                                elsewhere, "--ledger", path]) == 1
    assert _open(b).execute("SELECT entry_date FROM entries WHERE"
                            " slug='jan'").fetchone()[0] == "1327-01-05"


def _cache_with(tmp_path, name, *pages, ident=IDENT):
    """A Tesseract cache directory holding these leaves of one volume."""
    cache = tmp_path / name
    cache.mkdir()
    for page in pages:
        (cache / f"{ident}_leaf{page[2]}.tsv").write_text(_tsv(page))
    return str(cache)


def _elsewhere(tmp_path, name="elsewhere"):
    """A cache that is real and read, and holds no page of the test volume:
    a machine that has some volumes and not this one."""
    return _cache_with(tmp_path, name, _page(20, 1328),
                       ident="someothervolume00grea")


def test_a_cell_its_page_now_refutes_is_withdrawn_with_its_own_note(
        tmp_path, monkeypatch):
    """Withdrawn on the page's word: read again, leaf 20 prints the year the
    entry already carries, so the page no longer settles it -- and the gate,
    which counts only the rows still proposed or acted, passes."""
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    settles = _cache_with(tmp_path, "settles", _page(20, 1328))
    refutes = _cache_with(tmp_path, "refutes", _page(20, 1327))
    assert regnalturnover.main([db, "--reach", "--write-ledger", "--cache",
                                settles, "--ledger", path]) == 0
    assert regnalturnover.main([db, "--reach", "--apply", "--cache",
                                refutes, "--ledger", path]) == 0
    held = refile.read_day_ledger(path)
    assert {(r["status"], r["note"]) for r in held} == {
        ("withdrawn", regnalturnover.REACH_WITHDRAWN)}
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.PASS and "all 0 entries" in detail


def test_a_page_this_machine_does_not_hold_is_no_verdict(tmp_path,
                                                         monkeypatch):
    """The documented undo, then the documented repair from a machine that
    holds no page of the volume. It reached nothing, and it used to WITHDRAW
    every row the revert had left `proposed`, say "the entry's own page no
    longer prints the year", exit 0, and turn the gate green over a corpus
    holding the year-early dates again -- after which no command could put
    the corpus back, because a revert never restores a withdrawn row. A page
    nobody could read is not the page saying no."""
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    settles = _cache_with(tmp_path, "settles", _page(20, 1328))
    assert regnalturnover.main([db, "--reach", "--apply", "--cache",
                                settles, "--ledger", path]) == 0
    assert regnalturnover.main([db, "--reach", "--revert",
                                "--ledger", path]) == 0
    before = _bytes(_open(db))
    for mode in ("--write-ledger", "--apply"):
        assert regnalturnover.main([db, "--reach", mode, "--cache",
                                    _elsewhere(tmp_path, "else" + mode),
                                    "--ledger",
                                    path]) == (1 if mode == "--apply" else 0)
        assert {r["status"] for r in refile.read_day_ledger(path)} == {
            "proposed"}
    assert _bytes(_open(db)) == before
    status, _name, detail = _gate(db, path, monkeypatch)
    assert status == verify.FAIL and "1 still hold the old value" in detail
    # and the machine that holds the page still reaches it
    assert regnalturnover.main([db, "--reach", "--apply", "--cache",
                                settles, "--ledger", path]) == 0
    assert _open(db).execute("SELECT entry_date FROM entries WHERE"
                             " slug='jan'").fetchone()[0] == "1328-01-05"


def test_a_caller_that_does_not_say_which_pages_it_read_withdraws_nothing(
        tmp_path):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    regnalturnover.apply_reach(_open(db), cells, path, write=False)
    again, left = _reach(db, lambda name: None)
    assert again == [] and regnalturnover.unread_of(left) == {"jan"}
    assert regnalturnover.apply_reach(_open(db), again, path) == 0
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"proposed"}


@pytest.mark.parametrize("cache", ["missing", "empty"])
@pytest.mark.parametrize("mode", [[], ["--write-ledger"], ["--apply"]])
def test_a_cache_that_holds_no_page_is_an_error_not_an_empty_reading(
        tmp_path, capsys, mode, cache):
    """A --cache that is not there -- a worktree's dangling symlink -- or
    holds no page at all reads nothing, so every candidate would be reported
    as left for want of one. That is a mistaken path, not a finding, and it
    is said once, before anything is read or written."""
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    where = (str(tmp_path / "no-such-cache") if cache == "missing"
             else _cache_with(tmp_path, "empty"))
    before = _bytes(_open(db))
    assert regnalturnover.main([db, "--reach", *mode, "--cache", where,
                                "--ledger", path]) == 2
    assert "--cache" in capsys.readouterr().err
    assert not os.path.exists(path)
    assert _bytes(_open(db)) == before


# ------------------------------------- what the review of the landing found

def _drift(db, value="1329-01-05"):
    """A later pass moved the reached date to a third value."""
    conn = _open(db)
    conn.execute("UPDATE entries SET entry_date=? WHERE slug='jan'", (value,))
    conn.commit()


def test_apply_exits_non_zero_while_a_settled_entry_has_drifted(tmp_path):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    settles = _cache_with(tmp_path, "settles", _page(20, 1328))
    assert regnalturnover.main([db, "--reach", "--apply", "--cache",
                                settles, "--ledger", path]) == 0
    _drift(db)
    assert regnalturnover.main([db, "--reach", "--apply", "--cache",
                                settles, "--ledger", path]) == 1


def test_a_revert_that_leaves_a_moved_row_alone_says_so_and_fails(
        tmp_path, capsys):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    settles = _cache_with(tmp_path, "settles", _page(20, 1328))
    assert regnalturnover.main([db, "--reach", "--apply", "--cache",
                                settles, "--ledger", path]) == 0
    _drift(db)
    capsys.readouterr()
    assert regnalturnover.main([db, "--reach", "--revert",
                                "--ledger", path]) == 1
    out = capsys.readouterr()
    assert "left alone" in out.out and "jan" in out.out
    # the cells the later pass did not touch are put back all the same
    assert tuple(_open(db).execute("SELECT year, monarch_id FROM entries"
                                   " WHERE slug='jan'").fetchone()) == (
        1327, EDW2)


def test_the_reach_reverts_from_its_own_ledger_by_default(tmp_path,
                                                          monkeypatch):
    """Not the day correction's: `revert_cells` defaults to that one."""
    monkeypatch.setattr(regnalturnover, "REACH_LEDGER",
                        str(tmp_path / "reach.csv"))
    monkeypatch.setattr(refile, "DAY_LEDGER", str(tmp_path / "days.csv"))
    db = _first_year_corpus(tmp_path)
    before = _bytes(_open(db))
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    assert regnalturnover.apply_reach(_open(db), cells) == 3
    assert regnalturnover.revert_reach(_open(db)) == (3, [])
    assert _bytes(_open(db)) == before


def test_a_first_year_its_volumes_printed_span_excludes_is_left(
        tmp_path, monkeypatch):
    """The successor's trial is held to the volume's printed span, as the
    ingest rule holds every correction: a book printed 1320-1327 cannot hold
    a year of 1328, so the first year is not re-dated into it."""
    volume = f"close/ia_{IDENT}"
    monkeypatch.setattr(regnalturnover, "spans_by_volume_code",
                        lambda codes: {volume: (1320, 1327)})
    db = _first_year_corpus(tmp_path)
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []
    assert "jan" in got["left"][regnalturnover._DROP]


def _day_ledger_row(slug, column, old, new, status="acted"):
    """One row of the reign-day correction's ledger, as etl.refile writes it."""
    return dict(refile._row("entries", 5, slug, column, old, new,
                            "the reign-day correction"),
                proposed_by=refile.PROPOSER, status=status,
                decided_by=refile.PROPOSER)


def test_the_reach_will_not_revert_another_passes_ledger(tmp_path, capsys):
    """`--reach --revert --ledger data/aalt/reign_days.csv` put the reign
    days back to their rounded months (measured on a clone, 255 cells, exit
    0). A ledger is undone by the pass that wrote it."""
    db = _first_year_corpus(tmp_path)
    days = str(tmp_path / "days.csv")
    conn = _open(db)
    conn.execute("UPDATE entries SET monarch_id=? WHERE slug='s1'", (EDW2,))
    conn.commit()
    refile.save_day_ledger([_day_ledger_row("s1", "monarch_id", EDW3, EDW2)],
                           days)
    before = _bytes(_open(db))
    assert regnalturnover.main([db, "--reach", "--revert",
                                "--ledger", days]) == 1
    assert "etl.refile" in capsys.readouterr().err
    assert _bytes(_open(db)) == before


def test_the_day_correction_will_not_revert_the_reachs_ledger(tmp_path):
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    regnalturnover.apply_reach(_open(db), cells, path)
    after = _bytes(_open(db))
    with pytest.raises(RuntimeError, match="etl.regnalturnover"):
        refile.revert_days(_open(db), path)
    assert _bytes(_open(db)) == after


def test_the_reach_will_not_write_into_another_passes_ledger(tmp_path):
    db = _first_year_corpus(tmp_path)
    days = str(tmp_path / "days.csv")
    refile.save_day_ledger(
        [_day_ledger_row("elsewhere", "monarch_id", EDW3, EDW2)], days)
    on_disk = open(days).read()
    cells, _ = _reach(db, _pages_for(_page(20, 1328)))
    before = _bytes(_open(db))
    with pytest.raises(RuntimeError, match="etl.refile"):
        regnalturnover.apply_reach(_open(db), cells, days)
    assert open(days).read() == on_disk
    assert _bytes(_open(db)) == before


def test_the_reach_names_every_entry_its_reign_guard_left(tmp_path, capsys):
    """'364 left, every one by name' was true of the 351 the pages refused
    and not of the 13 the reign guard refused, which only the plain report
    mentioned, and only the first of them."""
    db = _corpus(tmp_path, [
        ("s1", EDW3, "1338-02-10", 12), ("s2", EDW3, "1338-04-01", 12),
        ("b1", EDW2, "1318-08-01", 12),
        ("misread", EDW2, "1318-07-03", 12, 40, "July 3", TEXT),
        ("misread2", EDW2, "1318-07-05", 12, 40, "July 5", TEXT),
    ], volume_king=EDW3)
    assert regnalturnover.main([db, "--reach", "--cache",
                                _elsewhere(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "misread " in out and "misread2" in out
    assert out.count("later reign") >= 1


def test_a_revert_names_the_passes_that_follow_it(tmp_path, capsys):
    """A revert moves the same dates and kings back, so the same derived
    layers go stale: 4 volume spans on a clone of the served corpus."""
    db = _first_year_corpus(tmp_path)
    path = str(tmp_path / "reach.csv")
    settles = _cache_with(tmp_path, "settles", _page(20, 1328))
    assert regnalturnover.main([db, "--reach", "--apply", "--cache",
                                settles, "--ledger", path]) == 0
    capsys.readouterr()
    assert regnalturnover.main([db, "--reach", "--revert",
                                "--ledger", path]) == 0
    assert "python3 -m etl.precompute" in capsys.readouterr().out


def test_a_reached_cell_says_what_its_page_printed():
    """The ledger states its own evidence, one sentence per cell."""
    c = {"entry_id": 9, "slug": "jan", "kind": regnalturnover.FIRST_YEAR,
         "volume_code": "close/ia_x", "vol_reign": "edw3", "filed": "edw2",
         "monarch_id": EDW2, "reign": "edw3", "new_monarch_id": EDW3,
         "regnal_year": 1, "old_entry_date": "1327-01-05", "old_year": 1327,
         "new_entry_date": "1328-01-05", "new_year": 1328}
    cells = regnalturnover._cells(c, 1328)
    assert [r["column"] for r in cells] == ["entry_date", "year",
                                            "monarch_id"]
    assert all("began 1327-01-25" in r["why"] and "prints 1328" in r["why"]
               and "filed under edw2" in r["why"] for r in cells)


def test_a_first_year_the_successor_moves_by_more_than_a_year_is_left(tmp_path):
    """The window is not the signature here either: 5 January in 1 Edward III
    is 1328, which is three years from a date of 1325."""
    db = _corpus(tmp_path, SOUND_EDW3 + [
        ("far", EDW2, "1325-01-05", 1, 20, "Jan. 5", TEXT)])
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []
    assert any("far" in s for s in got["left"].values())


def test_only_a_first_year_is_read_by_its_successor(tmp_path):
    """Regnal 2 under Edward II with a January 1328 day would be a year early
    in 2 Edward III, but a second year is no shape of this fault: the
    month-only rule put it under no predecessor."""
    assert reigns.reign_year_exact("edw3", 2, 1, 5) == 1329
    db = _corpus(tmp_path, SOUND_EDW3 + [
        ("two", EDW2, "1328-01-05", 2, 20, "Jan. 5", TEXT)])
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []


def test_a_reign_whose_own_number_carries_it_past_its_end_is_left(tmp_path):
    """3 Richard III began 26 June 1485 and he died on 22 August, so "June 10"
    in it would be 1486: the number and the reign cannot both be right."""
    db = _corpus(tmp_path, [
        ("e1", EDW4, "1482-05-01", 22), ("e2", EDW4, "1482-08-10", 22),
        ("r1", RIC3, "1483-07-10", 1), ("r2", RIC3, "1484-07-10", 2),
        ("late", RIC3, "1485-06-10", 3, 30, "June 10", TEXT),
    ], volume_king=EDW4)
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []
    assert got["left"][regnalturnover._OUTSIDE] == ["late"]


def test_a_successor_the_corpus_has_no_row_for_is_left(tmp_path):
    """Henry VII is not in this fixture's monarchs table, so a first year of
    his under Richard III has no king to be filed under."""
    db = _corpus(tmp_path, [
        ("r1", RIC3, "1484-07-10", 2), ("r2", RIC3, "1484-10-10", 2),
        ("bosworth", RIC3, "1485-08-10", 1, 30, "Aug. 10", TEXT),
    ], volume_king=RIC3)
    got = regnalturnover.survey(_open(db))
    assert got["reach"] == []
    assert got["left"][regnalturnover._UNKNOWN_KING] == ["bosworth"]
