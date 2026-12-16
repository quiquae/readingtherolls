"""A regnal year of John's carried past the Ascension that ended it: the year
the row's own confident day falls in, counted and marked (`etl.regnalfromdate`,
2026-12-12).

John's regnal years ran from Ascension Day, a moveable feast, so 6 John began
3 June 1204 and 7 John 19 May 1205. `reigns.reign_year_exact` places a day
before its year's start month and day in the next calendar year and never asks
whether the next regnal year has begun, so "20 May, 6 John" comes out 1205, a
day of 7 John. Today's parser carries a year from the last clause that stated
one, and across Ascension that carry is stale: 60 served rows hold it."""
import sqlite3

import pytest

from etl import regnalfromdate as rfd
from etl.aalt.reigns import regnal_start, reign_year_exact


def test_the_arithmetic_accepts_a_year_that_has_ended():
    # the fault the rule answers, as it stands in `reigns`
    assert regnal_start("john", 6) == (1204, 6, 3)
    assert regnal_start("john", 7) == (1205, 5, 19)
    assert reign_year_exact("john", 6, 5, 20) == 1205        # a day of 7 John


def _corpus(path, rows):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          volume_id INTEGER, monarch_id INTEGER, roll_type_id INTEGER,
          entry_order INTEGER, entry_date TEXT, year INTEGER, month INTEGER,
          date_confidence TEXT, raw_date_text TEXT, entry_text TEXT,
          regnal_year INTEGER, regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (1, 'john'), (2, 'hen3');
        INSERT INTO roll_types VALUES (1, 'close');
        INSERT INTO volumes VALUES (1, 'close/j', 1), (2, 'close/h', 2);
    """)
    conn.executemany(
        "INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


PLAIN = "Rex vicecomiti salutem. Teste me ipso apud Porecestr xx. die Maij."

ROWS = [
    # carried 6 past Ascension 1205: the day is 7 John's
    (1, "past", 1, 1, 1, 1, "1205-05-20", 1205, 5, "inferred", "xx. die Maij",
     PLAIN, 6, None),
    # the clerk's own clause names 6 two days after Ascension: his number
    (2, "clerk", 1, 1, 1, 2, "1205-05-21", 1205, 5, "inferred",
     "xxj. die Maij", "Rex. Dat apud Wigorn xxj. die Maij anno regni nri vj.",
     6, None),
    # the day before Ascension 1205: still 6 John
    (3, "before", 1, 1, 1, 3, "1205-05-18", 1205, 5, "inferred",
     "xviij. die Maij", PLAIN, 6, None),
    # an uncertain date counts nothing
    (4, "unsure", 1, 1, 1, 4, "1205-05-25", 1205, 5, "uncertain",
     "xxv. die Maij", PLAIN, 6, None),
    # two years past: a misread number, not a carry across one Ascension
    (5, "misread", 1, 1, 1, 5, "1205-05-20", 1205, 5, "inferred",
     "xx. die Maij", PLAIN, 5, None),
    # a day of 7 John the arithmetic did not date from 6 (1 July under 6 John
    # is 1204): its year was moved by something else, another pass's fault
    (6, "moved", 1, 1, 1, 6, "1205-07-01", 1205, 7, "inferred",
     "j. die Julii", PLAIN, 6, None),
    # a fixed anniversary: Henry III's years cannot overlap
    (7, "henry", 2, 2, 1, 1, "1222-11-01", 1222, 11, "inferred",
     "j. die Nov", "Rex. Teste me ipso j. die Nov.", 6, None),
    # a year the between pass wrote (mark 2): no stated year
    (8, "between", 1, 1, 1, 8, "1205-05-22", 1205, 5, "uncertain",
     "xxij. die Maij", PLAIN, 6, rfd.BETWEEN),
    # its month misread ("Mai-cii" for Marcii): the rows dated beside it are
    # of March, so its day is no day of May and its stated 6 may stand
    (9, "march", 1, 1, 1, 20, "1205-03-05", 1205, 3, "inferred",
     "v. die Marcii", PLAIN, 6, None),
    (10, "misreadmonth", 1, 1, 1, 21, "1205-05-26", 1205, 5, "inferred",
     "xxvj. die Mai-cii", PLAIN, 6, None),
    (11, "march2", 1, 1, 1, 22, "1205-03-07", 1205, 3, "inferred",
     "vij. die Marcii", PLAIN, 6, None),
]


@pytest.fixture
def corpus(tmp_path):
    path = str(tmp_path / "c.db")
    _corpus(path, ROWS)
    return path, str(tmp_path / "ledger.csv")


def _cells(got):
    return sorted((c["slug"], c["column"], c["old"], c["new"])
                  for c in got["cells"])


def test_only_the_carried_year_past_its_ascension_is_counted(corpus):
    path, _ledger = corpus
    got = rfd.survey(rfd.connect(path, readonly=True))
    assert _cells(got) == [("past", "regnal_year", "6", "7"),
                           ("past", rfd.FLAG, "", "1")]
    assert got["ended"][rfd.ENDED] == 1
    assert got["ended"][rfd.ended_left(rfd.ANNO)] == 1          # the clerk's
    assert got["ended"][rfd.ended_left(rfd.UNCERTAIN)] == 1
    assert got["ended"][rfd.ENDED_APART] == 1                # the misread month
    assert sum(got["ended"].values()) == 4


def test_a_day_no_dated_row_beside_it_comes_near_is_left(corpus):
    # 26 May among writs of 5 and 7 March, 80 days from either: a misread
    # month, so the 6 it carries is not known to have ended (2026-12-12,
    # Rotuli Chartarum `-00778`, "vj. die Mai-cii", between rows of 5 and 6
    # March 1201)
    path, _ledger = corpus
    got = rfd.survey(rfd.connect(path, readonly=True))
    assert "misreadmonth" not in {c["slug"] for c in got["cells"]}
    with sqlite3.connect(path) as c:
        c.execute("UPDATE entries SET entry_date='1205-05-29'"
                  " WHERE slug='march2'")        # a neighbour within 45 days
    got = rfd.survey(rfd.connect(path, readonly=True))
    assert "misreadmonth" in {c["slug"] for c in got["cells"]}


def test_the_why_names_the_ascension_and_the_year_it_held(corpus):
    path, _ledger = corpus
    got = rfd.survey(rfd.connect(path, readonly=True))
    why = {c["why"] for c in got["cells"]}
    assert len(why) == 1
    (why,) = why
    assert "1205-05-19" in why and "regnal year 6" in why and "7" in why


def test_apply_writes_it_marked_and_again_writes_nothing(corpus):
    path, ledger = corpus
    with sqlite3.connect(path) as c:
        nulls = c.execute("SELECT COUNT(*) FROM entries"
                          " WHERE regnal_year IS NULL").fetchone()[0]
    assert rfd.main([path, "--apply", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT regnal_year, regnal_year_from_date FROM"
                         " entries WHERE slug='past'").fetchone() == (7, 1)
        assert c.execute("SELECT COUNT(*) FROM entries"
                         " WHERE regnal_year IS NULL").fetchone()[0] == nulls
        # nothing else moved
        rest = c.execute("SELECT slug, regnal_year, regnal_year_from_date"
                         " FROM entries WHERE slug != 'past' ORDER BY id"
                         ).fetchall()
    assert rest == [(r[1], r[12], r[13]) for r in ROWS if r[1] != "past"]
    conn = rfd.connect(path)
    assert rfd.survey(conn)["cells"] == []
    assert rfd.stale(conn) == []


def test_revert_puts_the_carried_year_back(corpus):
    path, ledger = corpus
    rfd.main([path, "--apply", "--ledger", ledger])
    assert rfd.main([path, "--revert", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT regnal_year, regnal_year_from_date FROM"
                         " entries WHERE slug='past'").fetchone() == (6, None)
    assert _cells(rfd.survey(rfd.connect(path, readonly=True))) == [
        ("past", "regnal_year", "6", "7"), ("past", rfd.FLAG, "", "1")]


def test_a_year_another_ledger_wrote_is_never_written_over(corpus, tmp_path):
    path, _ledger = corpus
    other = tmp_path / "aalt"
    other.mkdir()
    (other / "roll_heading_years.csv").write_text(
        "table,row_id,slug,column,old,new,why,status,proposed_by,"
        "decided_by,note\n"
        "entries,1,past,regnal_year,,6,heading,acted,x,x,\n")
    got = rfd.survey(rfd.connect(path, readonly=True), ledgers=str(other))
    assert got["cells"] == []
    assert got["ended"][rfd.ENDED_HELD] == 1


def test_a_row_held_by_name_is_never_counted(corpus, monkeypatch):
    # RLC I's fragment of 16 John's roll, misfiled under 12 John: its dates
    # are no days of 1209, so no year is counted from them (2026-12-12)
    path, _ledger = corpus
    assert len(rfd.ENDED_HELD_BY_NAME) == 9
    monkeypatch.setitem(rfd.ENDED_HELD_BY_NAME, "past", "a wrong date")
    got = rfd.survey(rfd.connect(path, readonly=True))
    assert got["cells"] == []
    assert got["ended"][rfd.ENDED_NAMED] == 1
