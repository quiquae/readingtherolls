"""The day a reign began, as the table states it and as the dates count it.

The served corpus's `monarchs` table gave every reign from Richard II to Henry
VII the FIRST of its accession month and the 31 December of its last year --
Richard II `1377-06-01` to `1399-12-31` for 22 June 1377 to 29 September
1399 -- while `etl.aalt.reigns._ACCESSION`, which every date in the corpus is
counted from, held the true day. `etl.refile` files a record by the table, so
307 entries sat under a king before his accession: 179 of Edward III's last
three weeks under Richard II, and so on down the century. And the king pages
print the table: "Reigned 1 June 1377 to 31 December 1399".

These are the properties that make correcting the table safe:

  * the first day the table states is the day the reign's regnal years are
    counted from (`reigns.regnal_start`), for every reign the project knows,
    and all thirteen reigns' days are pinned here, not only derived;
  * a reign ends where its successor begins, with gaps only where the record
    has one, and the day it ends agrees with the end YEAR the regnal guard
    uses everywhere except Henry VI, whose readeption is that guard's reason;
  * refiling by the true day moves an act of a king's last weeks back to him;
  * BUT an entry whose own regnal number puts its day exactly one year after
    its date, in the turnover window of the king it is filed under, keeps
    that king: its DATE is the month-only rule's mistake
    (`etl.regnalturnover`), and refiling by a wrong date would make the king
    wrong too. 67 entries of 1 Richard II and 1 Richard III are that shape;
    the wrong table had been cancelling it;
  * the refile writes exactly what its survey decided, and nothing else;
  * every original -- table day, entry, volume -- is on disk before the
    corpus is written; what a ledger row's status says is checked against
    the corpus and never trusted from the file, so a ledger acted on one copy
    of the corpus still corrects another, and a correction whose ledger write
    failed can still be reverted; a second run finds nothing to do, and the
    revert returns the corpus to its bytes and leaves a later pass's work
    alone;
  * the gate fails while the table rounds a reign's day, says how many
    reigns it compared, and does not pass a reign it could not judge.

The second half of that list is what an independent review of the first
commit found missing, and each test that came from it says so.
"""
from __future__ import annotations

import datetime
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile                                          # noqa: E402
from etl import verify                                          # noqa: E402
from etl.aalt import reigns                                     # noqa: E402

EDW3, RIC2, HEN4 = 4, 5, 6

# The served corpus's own rows on 2026-10-02, ids and all.
ROUNDED = [(EDW3, "edw3", "Edward III", "1327-01-25", "1377-06-21"),
           (RIC2, "ric2", "Richard II", "1377-06-01", "1399-12-31"),
           (HEN4, "hen4", "Henry IV", "1399-09-01", "1413-12-31")]

TRUE = [(EDW3, "edw3", "Edward III", "1327-01-25", "1377-06-21"),
        (RIC2, "ric2", "Richard II", "1377-06-22", "1399-09-29"),
        (HEN4, "hen4", "Henry IV", "1399-09-30", "1413-03-20")]

# (slug, monarch_id, entry_date, regnal_year), one of each shape the served
# corpus holds among the 307.
SHAPES = [
    # 51 Edward III, 12 June 1377: Edward III's act, filed under Richard II
    ("e51", RIC2, "1377-06-12", 51),
    # 1 Richard II, "June 8": 8 June 1378, dated a year early by the
    # month-only rule; the wrong table filed it under the right king
    ("turn", RIC2, "1377-06-08", 1),
    # 23 Richard II, 16 September 1399: Richard's, filed under Henry IV
    ("r23", HEN4, "1399-09-16", 23),
    # a papal letter of 1 September 1399: no regnal year, the date alone
    ("papal", HEN4, "1399-09-01", None),
    # 2 Richard II, 20 July 1378: right already
    ("sound", RIC2, "1378-07-20", 2),
]


def _corpus(tmp_path, monarchs=ROUNDED, rows=SHAPES, volume_king=RIC2,
            name="c.db"):
    os.makedirs(tmp_path, exist_ok=True)
    db = str(tmp_path / name)
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT,"
        " name TEXT, reign_start TEXT, reign_end TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER,"
        " volume_code TEXT, title TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, monarch_id INTEGER, entry_date TEXT,"
        " date_confidence TEXT, regnal_year INTEGER);")
    conn.executemany("INSERT INTO monarchs VALUES (?,?,?,?,?)", monarchs)
    conn.execute("INSERT INTO volumes VALUES (1, ?, 'charter/test_vol',"
                 " 'Test volume')", (volume_king,))
    conn.executemany(
        "INSERT INTO entries (slug, volume_id, monarch_id, entry_date,"
        " date_confidence, regnal_year) VALUES (?, 1, ?, ?, 'inferred', ?)",
        rows)
    conn.commit()
    conn.close()
    return db


def _open(db):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn


def _kings(conn):
    return {r["slug"]: r["monarch_id"]
            for r in conn.execute("SELECT slug, monarch_id FROM entries")}


def _bytes(conn):
    return ([tuple(r) for r in conn.execute(
                "SELECT * FROM monarchs ORDER BY id")],
            [tuple(r) for r in conn.execute(
                "SELECT * FROM volumes ORDER BY id")],
            [tuple(r) for r in conn.execute(
                "SELECT * FROM entries ORDER BY id")])


def _correct(conn, path):
    """What `--correct-days` does: this corpus's proposals, into the ledger."""
    return refile.correct_days(conn, refile.day_proposals(conn), path)


def _rs(rows=TRUE):
    return [{"id": i, "code": c, "start": s, "end": e}
            for i, c, _n, s, e in rows]


# ------------------------------------------------------------- the facts

def _iso(t):
    return f"{t[0]:04d}-{t[1]:02d}-{t[2]:02d}"


def test_every_reign_begins_on_the_day_its_regnal_years_are_counted_from():
    """The whole point: one day, stated once, read by the dates and the table.

    Swept over every reign the project knows, so a reign added later without
    its day fails here rather than on a king page."""
    seen = 0
    for reign in sorted(reigns.KNOWN_REIGNS):
        start, end = reigns.reign_bounds(reign)
        assert start == _iso(reigns.regnal_start(reign, 1)), reign
        assert start < end, reign
        seen += 1
    assert seen == 13


def test_every_reigns_first_and_last_day_is_pinned():
    """The test above compares `_ACCESSION` with itself for eight reigns, and
    the gate compares the table with these same constants, so a wrong day
    here would be vouched for by both. The review moved Henry V's end to 1
    September, Henry VI's to 3 March, Edward IV's to 8 April and John's to
    any day up to 26 October, and nothing failed. So every day is stated a
    second time, here, from the standard regnal table."""
    assert {r: reigns.reign_bounds(r) for r in reigns.REIGN_ORDER} == {
        "john": ("1199-05-27", "1216-10-19"),
        "hen3": ("1216-10-28", "1272-11-16"),
        "edw1": ("1272-11-20", "1307-07-07"),
        "edw2": ("1307-07-08", "1327-01-25"),
        "edw3": ("1327-01-25", "1377-06-21"),
        "ric2": ("1377-06-22", "1399-09-29"),
        "hen4": ("1399-09-30", "1413-03-20"),
        "hen5": ("1413-03-21", "1422-08-31"),
        "hen6": ("1422-09-01", "1461-03-04"),
        "edw4": ("1461-03-04", "1483-04-09"),
        "edw5": ("1483-04-09", "1483-06-25"),
        "ric3": ("1483-06-26", "1485-08-22"),
        "hen7": ("1485-08-22", "1509-04-21"),
    }
    assert reigns.reign_bounds("nobody") is None


def test_a_reign_ends_where_its_successor_begins():
    """No two reigns share more than the day the crown passed, and the only
    days no reign holds are the two the record leaves empty: Henry III was
    crowned nine days after John died, and Edward I's reign was dated from
    20 November 1272, four days after his father's death."""
    gaps = []
    for a, b in zip(reigns.REIGN_ORDER, reigns.REIGN_ORDER[1:]):
        a_end = reigns.reign_bounds(a)[1]
        b_start = reigns.reign_bounds(b)[0]
        assert a_end <= b_start, (a, b)
        y, m, d = (int(x) for x in a_end.split("-"))
        next_day = (datetime.date(y, m, d) + datetime.timedelta(days=1))
        if next_day.isoformat() < b_start:
            gaps.append((a, b))
    assert gaps == [("john", "hen3"), ("hen3", "edw1")]


def test_the_end_day_and_the_end_year_agree_except_for_the_readeption():
    """`_REIGN_END` is the year the regnal-number guard allows, and for Henry
    VI it is 1471, because his clerks counted his restoration of 1470-71 as
    his 49th year. A one-row table cannot state a reign in two parts, so the
    table states the first, and this is the only place the two are allowed
    to differ."""
    differ = {}
    for reign, (y, _m, _d) in reigns._ENDED.items():
        if reigns._REIGN_END[reign] != y:
            differ[reign] = (reigns._REIGN_END[reign], y)
    assert differ == {"hen6": (1471, 1461)}


# ----------------------------------------------------------- the refiling

def test_an_act_of_a_kings_last_weeks_is_filed_under_him(tmp_path):
    conn = _open(_corpus(tmp_path, monarchs=TRUE))
    refile.refile(conn, apply=True, quiet=True)
    got = _kings(conn)
    assert got["e51"] == EDW3       # 12 June 1377: Edward III died the 21st
    assert got["r23"] == RIC2       # 16 Sept 1399: Richard was deposed the 29th
    assert got["papal"] == RIC2     # no regnal year: the date alone decides
    assert got["sound"] == RIC2


def test_a_date_a_year_early_at_its_turnover_does_not_move_its_king(tmp_path):
    """1 Richard II began on 22 June 1377, so "June 8" under it is 1378, and
    the entry's date of 1377 is the month-only rule's mistake. Refiled by
    that date it would go to Edward III and carry "regnal year 1" of a king
    who acceded fifty years before -- both of its numbers wrong instead of
    one. So it stays, and the survey says it stayed and why."""
    conn = _open(_corpus(tmp_path, monarchs=TRUE))
    got = refile.survey(conn)
    kept = {conn.execute("SELECT slug FROM entries WHERE id=?", (i,))
            .fetchone()[0] for i in got["kept"]}
    assert kept == {"turn"}
    refile.refile(conn, apply=True, quiet=True)
    assert _kings(conn)["turn"] == RIC2


def test_the_guard_is_the_turnover_window_and_its_one_year_signature():
    """Both halves, each with the case that needs it.

    The first commit tested the one-year signature alone, and the review
    showed what that lets through: a September day a year before the regnal
    year it carries. One year out is also what an ordinary misread looks
    like, and of the 91 such rows a printed text could judge, 55 had the date
    right. Only inside the accession month, before the accession day, is one
    year early the month-only rule's own mistake."""
    rs = _rs()
    kept = refile.kept_by_its_regnal_year
    # the shape of the 67: a year early, in the window, inside his reign
    assert kept("ric2", 1, "1377-06-08", rs)
    assert kept("ric2", 1, "1377-06-21", rs)
    assert kept("ric2", "1", "1377-06-08", rs)       # a number kept as text
    # its own year: nothing is wrong with the date, so nothing to keep
    assert not kept("ric2", 1, "1377-06-22", rs)
    # ONE YEAR EARLY BUT OUTSIDE THE WINDOW: not the turnover's mistake
    assert reigns.reign_year_exact("ric2", 1, 9, 10) == 1377
    assert not kept("ric2", 1, "1376-09-10", rs)
    # a figure the king never had says nothing for him
    assert not kept("ric2", 51, "1377-06-12", rs)
    # no regnal year is no witness
    assert not kept("ric2", None, "1377-06-08", rs)
    # two years out is not the turnover's signature
    assert not kept("ric2", 2, "1377-06-08", rs)
    # the year after, but outside his reign: 23 Richard II began on 22 June
    # 1399, so its "June 1" would be 1400, and Richard was deposed in 1399
    assert reigns.reign_year_exact("ric2", 23, 6, 1) == 1400
    assert not kept("ric2", 23, "1399-06-01", rs)
    # a reign the code does not know cannot vouch for anything
    assert not kept("xyz", 1, "1377-06-08", rs)
    # nor can a number or a date that is not one, and neither may stop the walk
    assert not kept("ric2", "1a", "1377-06-08", rs)
    assert not kept("ric2", 1, "1377-06", rs)
    assert not kept("ric2", 1, "1377-06-00", rs)


def test_the_new_kings_own_number_would_have_confirmed_the_wrong_move():
    """Why the guard asks the king the record is FILED under.

    The obvious rule -- move only where the new king's regnal number agrees
    with the date -- confirms the wrong move for all 32 of 1 Richard III:
    Edward V's first and only year contains June 1483, so "1" and 9 June
    1483 agree perfectly under him. Under Richard III, 1 began on 26 June
    1483, so "June 9" is 9 June 1484."""
    rs = _rs([(9, "edw4", "Edward IV", "1461-03-04", "1483-04-09"),
              (10, "edw5", "Edward V", "1483-04-09", "1483-06-25"),
              (11, "ric3", "Richard III", "1483-06-26", "1485-08-22")])
    assert refile.monarch_for(rs, "1483-06-09") == 10      # by date, Edward V
    assert reigns.reign_year_exact("edw5", 1, 6, 9) == 1483   # and he "agrees"
    assert reigns.reign_year_exact("ric3", 1, 6, 9) == 1484
    assert refile.kept_by_its_regnal_year("ric3", 1, "1483-06-09", rs)
    # 28 is the stale `23 EDWARD IV` figure on Edward V's own patents: those
    # are filed by their date, to Edward V
    assert not refile.kept_by_its_regnal_year("ric3", 28, "1483-06-09", rs)


def test_apply_writes_exactly_what_the_survey_decided(tmp_path):
    """The apply used to be its own SQL statement beside the survey's walk,
    so the two could disagree; it now writes the survey's decisions."""
    conn = _open(_corpus(tmp_path, monarchs=TRUE))
    before = _kings(conn)
    decided = refile.survey(conn)["moves"]
    refile.refile(conn, apply=True, quiet=True)
    after = _kings(conn)
    slug = {r["id"]: r["slug"] for r in conn.execute(
        "SELECT id, slug FROM entries")}
    moved = {slug[i]: to for i, (_frm, to) in decided.items()}
    assert {s: k for s, k in after.items() if before[s] != k} == moved
    assert moved == {"e51": EDW3, "r23": RIC2, "papal": RIC2}


def test_a_corpus_without_regnal_years_is_filed_by_its_dates_alone(tmp_path):
    """The fixtures of `etl/tests/test_refile.py` have no regnal column; the
    guard has nothing to read there and must not stop the refiling."""
    db = str(tmp_path / "bare.db")
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT,"
        " reign_start TEXT, reign_end TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER,"
        " volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " monarch_id INTEGER, entry_date TEXT, date_confidence TEXT);"
        "INSERT INTO monarchs VALUES (4,'edw3','1327-01-25','1377-06-21'),"
        " (5,'ric2','1377-06-22','1399-09-29');"
        "INSERT INTO volumes VALUES (1, 5, 'v');"
        "INSERT INTO entries VALUES (1, 1, 5, '1377-06-08', 'inferred');")
    refile.refile(conn, apply=True, quiet=True)
    assert conn.execute("SELECT monarch_id FROM entries").fetchone()[0] == 4


def test_kept_entries_still_vote_for_their_volumes_king(tmp_path):
    """A volume follows the majority of its dated entries. A kept entry's
    DATE says the old king, and that date is the wrong part, so it votes for
    the king it is kept under. Shown with a volume filed under Edward III
    that holds twenty kept entries of 1 Richard II: it follows them to
    Richard II. Voting by their dates would leave it with Edward III, and so
    would not voting at all, which a first version of this test could not
    tell from the right answer."""
    n = refile.MIN_DATED_FOR_VOLUME
    rows = [(f"k{i}", RIC2, "1377-06-08", 1) for i in range(n)]
    conn = _open(_corpus(tmp_path, monarchs=TRUE, rows=rows,
                         volume_king=EDW3))
    got = refile.survey(conn)
    assert len(got["kept"]) == n and got["n_entries"] == 0
    assert [(v["from"], v["to"], v["n"], v["of"]) for v in got["volumes"]] \
        == [(EDW3, RIC2, n, n)]
    refile.refile(conn, apply=True, quiet=True)
    assert conn.execute("SELECT monarch_id FROM volumes").fetchone()[0] == RIC2


def test_a_reign_with_no_first_day_holds_no_date():
    """A NULL start used to raise inside the walk; a reign that does not say
    when it began cannot be said to hold a day."""
    rs = [{"id": 1, "code": "edw3", "start": "1327-01-25", "end": "1377-06-21"},
          {"id": 2, "code": "ric2", "start": None, "end": "1399-09-29"}]
    assert refile.monarch_for(rs, "1350-01-01") == 1
    assert refile.monarch_for(rs, "1380-01-01") is None


# -------------------------------------------------------- the table's days

def test_the_survey_of_days_names_every_day_the_table_rounds(tmp_path):
    got = refile.stated_days(_open(_corpus(tmp_path)))
    assert got["compared"] == 3 and got["unknown"] == []
    assert sorted((d["code"], d["column"], d["stated"], d["true"])
                  for d in got["differ"]) == [
        ("hen4", "reign_end", "1413-12-31", "1413-03-20"),
        ("hen4", "reign_start", "1399-09-01", "1399-09-30"),
        ("ric2", "reign_end", "1399-12-31", "1399-09-29"),
        ("ric2", "reign_start", "1377-06-01", "1377-06-22"),
    ]
    assert refile.stated_days(_open(_corpus(tmp_path / "t", monarchs=TRUE))
                              )["differ"] == []


def test_a_day_the_table_leaves_empty_is_a_day_it_states_wrongly(tmp_path):
    rows = [TRUE[0], (RIC2, "ric2", "Richard II", "1377-06-22", None), TRUE[2]]
    got = refile.stated_days(_open(_corpus(tmp_path, monarchs=rows)))
    assert [(d["code"], d["column"], d["stated"], d["true"])
            for d in got["differ"]] == [
        ("ric2", "reign_end", None, "1399-09-29")]


def test_a_reign_the_code_does_not_know_is_counted_not_passed(tmp_path):
    rows = ROUNDED + [(99, "hen8", "Henry VIII", "1509-04-22", "1547-01-28")]
    got = refile.stated_days(_open(_corpus(tmp_path, monarchs=rows)))
    assert got["compared"] == 3 and got["unknown"] == ["hen8"]


# ------------------------------------------------------------- the ledger

def test_correcting_the_days_moves_the_table_and_the_entries_it_misfiled(
        tmp_path):
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    assert _correct(conn, path) == 7
    assert [tuple(r) for r in conn.execute(
        "SELECT id, short_code, name, reign_start, reign_end FROM monarchs"
        " ORDER BY id")] == TRUE
    got = _kings(conn)
    assert (got["e51"], got["r23"], got["papal"]) == (EDW3, RIC2, RIC2)
    assert got["turn"] == RIC2                  # kept, and not in the ledger
    led = refile.read_day_ledger(path)
    assert {r["status"] for r in led} == {"acted"}
    assert sorted((r["table"], r["column"]) for r in led) == sorted(
        [("monarchs", "reign_start")] * 2 + [("monarchs", "reign_end")] * 2
        + [("entries", "monarch_id")] * 3)
    assert "turn" not in {r["slug"] for r in led}
    # and by the corrected table there is nothing left to refile
    assert refile.survey(conn)["n_entries"] == 0


def test_a_volume_that_follows_its_entries_is_in_the_ledger_too(tmp_path):
    n = refile.MIN_DATED_FOR_VOLUME
    rows = [(f"x{i}", RIC2, "1377-06-12", 51) for i in range(n)]
    db = _corpus(tmp_path, rows=rows, volume_king=RIC2)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    _correct(conn, path)
    assert conn.execute("SELECT monarch_id FROM volumes").fetchone()[0] == EDW3
    vol = [r for r in refile.read_day_ledger(path) if r["table"] == "volumes"]
    assert [(r["slug"], r["old"], r["new"]) for r in vol] == [
        ("charter/test_vol", str(RIC2), str(EDW3))]


def test_an_end_day_that_leaves_a_date_in_no_reign_is_in_the_ledger(tmp_path):
    """The table's 31 December covered days the reign never had. A crown
    record dated in them, with no successor in the table to take it, is the
    shape `refile` marks uncertain; the correction must record that too, or
    the next companion run would mark it with no original kept."""
    rows = SHAPES + [("late", HEN4, "1413-06-01", 14)]
    db = _corpus(tmp_path, rows=rows)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    marked = [r for r in refile.day_proposals(conn)
              if r["column"] == "date_confidence"]
    assert [(r["slug"], r["old"], r["new"]) for r in marked] == [
        ("late", "inferred", "uncertain")]
    _correct(conn, path)
    assert conn.execute("SELECT date_confidence FROM entries WHERE"
                        " slug='late'").fetchone()[0] == "uncertain"
    refile.revert_days(conn, path)
    assert conn.execute("SELECT date_confidence FROM entries WHERE"
                        " slug='late'").fetchone()[0] == "inferred"


def test_a_ledger_row_naming_another_table_is_refused(tmp_path):
    """A ledger is a CSV a person can edit. It is never trusted to name a
    table, and it is read whole before anything is written."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    rows = refile.day_proposals(conn)
    rows[0] = dict(rows[0], table="persons")
    refile.save_day_ledger(rows, path)
    before = _bytes(conn)
    with pytest.raises(ValueError, match="not a column this correction"):
        _correct(conn, path)
    with pytest.raises(ValueError, match="not a column this correction"):
        refile.revert_days(conn, path)
    assert _bytes(conn) == before


def test_a_ledger_row_with_no_row_id_is_refused_before_anything_is_written(
        tmp_path):
    """Found by the review: a line of commas in the file made the revert
    commit to the corpus and THEN fail sorting the ledger, so the ledger
    still said `acted` over a corpus that had been put back, and the next
    revert refused it all as drift. A row is checked when it is read."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    _correct(conn, path)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(",,,,,,,,,,\n")
    before = _bytes(conn)
    with pytest.raises(ValueError, match="row_id"):
        refile.revert_days(conn, path)
    assert _bytes(conn) == before


def test_a_rerounded_table_never_overwrites_the_original_in_the_ledger(
        tmp_path):
    """An acted row's `old` is the only record of what the corpus held
    before. If the table is rounded again later, to something else, a second
    correction through the same file would have to forget one original or
    the other, so it refuses and says how to keep both."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    _correct(conn, path)
    conn.execute("UPDATE monarchs SET reign_start='1377-06-02' WHERE id=?",
                 (RIC2,))
    conn.commit()
    before = _bytes(conn)
    with pytest.raises(RuntimeError, match="another original"):
        _correct(conn, path)
    assert _bytes(conn) == before
    ric2 = [r for r in refile.read_day_ledger(path) if r["slug"] == "ric2"
            and r["column"] == "reign_start"]
    assert [(r["old"], r["new"], r["status"]) for r in ric2] == [
        ("1377-06-01", "1377-06-22", "acted")]
    # a ledger of its own takes the second correction, and keeps both
    other = str(tmp_path / "second.csv")
    assert _correct(conn, other) == 1
    assert [(r["old"], r["new"]) for r in refile.read_day_ledger(other)] == [
        ("1377-06-02", "1377-06-22")]


def test_correct_then_revert_returns_the_corpus_to_its_bytes(tmp_path):
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    before = _bytes(conn)
    _correct(conn, path)
    assert _bytes(conn) != before
    assert refile.revert_days(conn, path) == (7, [])
    assert _bytes(_open(db)) == before
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"proposed"}


def test_a_second_correction_finds_nothing_and_keeps_the_originals(tmp_path):
    """The ledger's value is that it holds what the corpus had BEFORE. A
    second run re-derives from a corrected corpus, proposes nothing, and must
    leave the first run's acted rows -- and their originals -- alone."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    _correct(conn, path)
    first = refile.read_day_ledger(path)
    assert refile.day_proposals(conn) == []
    assert _correct(conn, path) == 0
    assert refile.read_day_ledger(path) == first
    ric2 = [r for r in first if r["slug"] == "ric2"
            and r["column"] == "reign_start"][0]
    assert (ric2["old"], ric2["new"]) == ("1377-06-01", "1377-06-22")


def test_proposals_the_corpus_has_moved_away_from_refuse_to_write(tmp_path):
    """The warrant for writing at all is that the ledger can undo it, so a
    proposal whose original the corpus no longer holds is not written, and
    neither is anything beside it."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    stale = refile.day_proposals(conn)
    conn.execute("UPDATE monarchs SET reign_start='1377-06-02' WHERE id=?",
                 (RIC2,))
    conn.commit()
    before = _bytes(conn)
    with pytest.raises(RuntimeError, match="could not be undone"):
        refile.correct_days(conn, stale, path)
    assert _bytes(conn) == before
    assert not os.path.exists(path)


def test_a_ledger_acted_on_another_corpus_still_corrects_this_one(tmp_path):
    """Found by the review, and it is the trap `TODO.md` records for a
    rehearsal that shares a ledger with its target. The repository's own
    ledger says `acted` for every row, because the served corpus was
    corrected. Pointed at any OTHER copy of the corpus -- a snapshot, the
    origin's -- the first version kept those `acted` rows in place of the
    fresh proposals, wrote nothing, and exited 0, while the gate that failed
    on that copy named this very command as its repair. What a row's status
    says is a fact about a corpus, so it is read off the corpus."""
    path = str(tmp_path / "days.csv")
    a = _open(_corpus(tmp_path / "a"))
    assert _correct(a, path) == 7
    b = _open(_corpus(tmp_path / "b"))
    before = _bytes(b)
    assert _correct(b, path) == 7
    assert _bytes(b) == _bytes(a)
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"acted"}
    assert len(refile.read_day_ledger(path)) == 7      # the same seven cells
    assert refile.revert_days(b, path) == (7, [])
    assert _bytes(b) == before


def test_the_originals_are_on_disk_before_the_corpus_is_written(
        tmp_path, monkeypatch):
    """A correction whose originals exist only in memory when the corpus is
    written is one crash from being unrecoverable."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    before = _bytes(conn)
    seen = {}

    def write(conn_, rows, side):
        seen["ledger"] = [(r["slug"], r["column"], r["old"], r["new"])
                          for r in refile.read_day_ledger(path)]
        raise OSError(11, "Resource deadlock avoided")

    monkeypatch.setattr(refile, "_write", write)
    with pytest.raises(OSError):
        _correct(conn, path)
    assert len(seen["ledger"]) == 7
    assert ("ric2", "reign_start", "1377-06-01", "1377-06-22") in seen["ledger"]
    assert _bytes(_open(db)) == before


def test_a_correction_whose_ledger_write_failed_can_still_be_reverted(
        tmp_path, monkeypatch):
    """Found by the review. The corpus commit and the ledger's `acted` are
    two writes, and this checkout lives where a write can fail with EDEADLK.
    If the second fails the file still says `proposed` over a corrected
    corpus; the first version then marked every row `withdrawn` on the next
    run and reverted nothing. The corpus is asked instead."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    before = _bytes(conn)
    real, calls = refile.save_day_ledger, []

    def save(rows, path=None):
        calls.append(1)
        if len(calls) == 2:              # the save that would say `acted`
            raise OSError(11, "Resource deadlock avoided")
        return real(rows, path)

    monkeypatch.setattr(refile, "save_day_ledger", save)
    with pytest.raises(OSError):
        _correct(conn, path)
    monkeypatch.setattr(refile, "save_day_ledger", real)
    assert _bytes(conn) != before                      # the corpus was written
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"proposed"}
    # a second correction sees what the corpus holds and withdraws nothing
    assert _correct(conn, path) == 0
    assert {r["status"] for r in refile.read_day_ledger(path)} == {"acted"}
    assert refile.revert_days(conn, path) == (7, [])
    assert _bytes(_open(db)) == before


def test_a_proposal_nothing_makes_any_more_is_withdrawn(tmp_path):
    """A row that was proposed, never written, and is proposed no longer is
    `withdrawn`, not dropped: a ledger that only ever adds cannot notice
    that its own verdict changed."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    stale = refile._row("entries", 5, "sound", "monarch_id", RIC2, EDW3,
                        "a proposal from a rule since changed")
    refile.save_day_ledger([stale], path)
    _correct(conn, path)
    row = [r for r in refile.read_day_ledger(path) if r["slug"] == "sound"]
    assert [(r["status"], r["note"]) for r in row] == [
        ("withdrawn", refile.WITHDRAWN)]
    assert _kings(conn)["sound"] == RIC2
    # and a withdrawn row is never reverted, even when another pass has since
    # put the corpus where that old proposal pointed: it is not ours to undo
    conn.execute("UPDATE entries SET monarch_id=? WHERE slug='sound'", (EDW3,))
    conn.commit()
    assert refile.revert_days(conn, path) == (7, [])
    assert _kings(conn)["sound"] == EDW3


def test_a_revert_leaves_a_later_passes_work_alone_and_says_so(
        tmp_path, capsys):
    """Between the correction and a revert, another repair may refile one of
    these entries. Writing the original over that would be a second fault;
    refusing the whole revert, as the first version did, left the table's
    days impossible to put back through the tool at all. So the moved row is
    skipped and NAMED, the rest go back, and the command does not call that
    a success."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    before = _bytes(conn)
    _correct(conn, path)
    conn.execute("UPDATE entries SET monarch_id=? WHERE slug='e51'", (HEN4,))
    conn.commit()
    conn.close()
    capsys.readouterr()
    assert refile.main([db, "--revert-days", "--ledger", path]) == 1
    err = capsys.readouterr().err
    assert "6 originals put back" in err
    assert "left alone  entries e51 monarch_id" in err
    conn = _open(db)
    assert _kings(conn)["e51"] == HEN4              # the later pass's value
    assert _bytes(conn)[0] == before[0]             # the table's days are back
    was = {r[1]: r[3] for r in before[2]}
    assert {s: k for s, k in _kings(conn).items() if s != "e51"} == {
        s: k for s, k in was.items() if s != "e51"}
    left = [r for r in refile.read_day_ledger(path) if r["slug"] == "e51"]
    assert [r["status"] for r in left] == ["acted"]
    assert "not put back" in left[0]["note"]
    # and asked of the functions: nothing more to restore, the row still named
    n, skipped = refile.revert_days(conn, path)
    assert n == 0 and len(skipped) == 1 and "e51" in skipped[0]


def test_a_revert_finds_its_rows_by_slug_when_ids_were_reminted(tmp_path):
    """A re-ingest mints new ids and keeps the slugs, so the slug is what
    names a row. The first version matched by id alone, and one re-minted
    entry made it refuse every row, the table's days included."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    conn = _open(db)
    _correct(conn, path)
    conn.execute("UPDATE entries SET id = id + 1000 WHERE slug='r23'")
    conn.commit()
    assert refile.revert_days(conn, path) == (7, [])
    assert _kings(conn)["r23"] == HEN4


def test_a_revert_with_no_ledger_fails_and_creates_nothing(tmp_path, capsys):
    db = _corpus(tmp_path)
    path = str(tmp_path / "absent.csv")
    assert refile.main([db, "--revert-days", "--ledger", path]) == 1
    assert "no ledger" in capsys.readouterr().err
    assert not os.path.exists(path)


def test_the_command_corrects_and_reverts(tmp_path, capsys):
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    before = _bytes(_open(db))
    assert refile.main([db, "--correct-days", "--ledger", path]) == 0
    err = capsys.readouterr().err
    assert "4 reign days corrected" in err
    assert "3 entries refiled" in err
    assert "1 entry kept" in err
    assert "kept  turn  1377-06-08  regnal 1 ric2" in err     # named, not counted
    assert refile.main([db, "--correct-days", "--ledger", path]) == 0
    assert "0 reign days corrected" in capsys.readouterr().err
    assert refile.main([db, "--revert-days", "--ledger", path]) == 0
    assert "7 originals put back" in capsys.readouterr().err
    assert _bytes(_open(db)) == before
    # nothing is acted on this corpus now, and saying so is not a success
    assert refile.main([db, "--revert-days", "--ledger", path]) == 1


def test_the_command_fails_when_it_cannot_correct(tmp_path, capsys):
    """The gate names `--correct-days` as its repair, so a run that leaves a
    day rounded must not exit 0."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    assert refile.main([db, "--correct-days", "--ledger", path]) == 0
    conn = _open(db)
    conn.execute("UPDATE monarchs SET reign_start='1377-06-02' WHERE id=?",
                 (RIC2,))
    conn.commit()
    conn.close()
    capsys.readouterr()
    assert refile.main([db, "--correct-days", "--ledger", path]) == 1
    assert "another original" in capsys.readouterr().err
    assert refile.stated_days(_open(db))["differ"]


def test_the_command_checks_the_table_after_it_and_not_its_own_count(
        tmp_path, capsys, monkeypatch):
    """The first version returned 0 whatever it had done. The exit code is
    now read off the corpus AFTER the run: here the write is made to do
    nothing, as it did when the shared ledger swallowed every proposal."""
    db = _corpus(tmp_path)
    path = str(tmp_path / "days.csv")
    monkeypatch.setattr(refile, "correct_days", lambda *a, **k: 0)
    assert refile.main([db, "--correct-days", "--ledger", path]) == 1
    err = capsys.readouterr().err
    assert "NOT corrected" in err and "4 reign days still" in err


def test_the_report_warns_of_rounded_days_and_writes_nothing(tmp_path, capsys):
    db = _corpus(tmp_path)
    before = _bytes(_open(db))
    assert refile.main([db]) == 0
    err = capsys.readouterr().err
    assert "WARNING" in err and "4 reign days" in err
    assert "ric2 reign_start 1377-06-01, not 1377-06-22" in err
    assert "0 entries would be refiled" in err
    assert _bytes(_open(db)) == before


def test_apply_from_the_command_refiles_and_names_what_it_kept(
        tmp_path, capsys):
    db = _corpus(tmp_path, monarchs=TRUE)
    assert refile.main([db, "--apply"]) == 0
    err = capsys.readouterr().err
    assert "WARNING" not in err
    assert "3 entries refiled" in err
    assert "kept  turn  1377-06-08  regnal 1 ric2" in err
    got = _kings(_open(db))
    assert (got["e51"], got["r23"], got["turn"]) == (EDW3, RIC2, RIC2)


# --------------------------------------------------------------- the gate

def _gate(db):
    ck = verify.Checks()
    verify.check_every_reign_begins_on_the_day_its_years_count_from(
        _open(db), ck)
    return ck.results


def test_the_gate_fails_while_the_table_rounds_a_reigns_day(tmp_path):
    (status, name, detail), = _gate(_corpus(tmp_path))
    assert status == verify.FAIL
    assert "4 of 6 days" in detail and "3 reigns" in detail
    assert "ric2 reign_start 1377-06-01" in detail


def test_the_gate_passes_on_the_true_days_and_says_how_much_it_saw(tmp_path):
    (status, name, detail), = _gate(_corpus(tmp_path, monarchs=TRUE))
    assert status == verify.PASS
    assert "3 reigns" in detail


def test_the_gate_warns_when_there_is_nothing_to_compare(tmp_path):
    db = str(tmp_path / "bare.db")
    conn = sqlite3.connect(db)
    conn.executescript("CREATE TABLE monarchs (id INTEGER PRIMARY KEY,"
                       " short_code TEXT);"
                       "INSERT INTO monarchs VALUES (1, 'edw3');")
    conn.close()
    (status, _name, detail), = _gate(db)
    assert status == verify.WARN


def test_the_gate_does_not_pass_a_reign_it_could_not_judge(tmp_path):
    """Found by the review: a row whose code the tables do not know -- `RIC2`
    for `ric2` -- was counted as unknown and the check PASSED beside it,
    while `refile` went on filing by its rounded days."""
    rows = [TRUE[0], (RIC2, "RIC2", "Richard II", "1377-06-01", "1399-12-31")]
    (status, _name, detail), = _gate(_corpus(tmp_path, monarchs=rows))
    assert status == verify.WARN
    assert "RIC2" in detail and "1 reigns compared" in detail
