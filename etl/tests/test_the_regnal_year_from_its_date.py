"""The regnal year a confident date falls in: counted, written, marked, and
never read back as a witness (`etl.regnalfromdate`)."""
import datetime
import sqlite3

import pytest

from etl import regnalfromdate as rfd
from etl import sequence, verify
from etl.aalt.reigns import reign_bounds, regnal_of_date, regnal_of_day


# --- the arithmetic ---------------------------------------------------------

def test_a_day_of_johns_may_is_read_whole():
    # Ascension 1203 was 15 May, Ascension 1204 3 June: 18 May 1204 is 5 John,
    # and the inverse cannot say which calendar year "18 May, 5 John" is.
    assert regnal_of_day("john", "1204-05-18") == 5
    assert regnal_of_date("john", 1204, 5, 18) is None
    assert regnal_of_day("john", "1199-05-26") is None     # before Ascension 1199


def test_the_day_and_its_inverse_agree_on_every_other_reign():
    n = 0
    for king in ("hen3", "edw1", "edw2", "edw3", "ric2", "hen4", "hen5",
                 "hen6", "edw4", "ric3", "hen7"):
        lo, hi = (datetime.date.fromisoformat(d) for d in reign_bounds(king))
        day = lo
        while day <= hi:
            iso = day.isoformat()
            if not ("1470-10-03" <= iso <= "1471-04-11"):
                assert regnal_of_day(king, iso) == regnal_of_date(
                    king, day.year, day.month, day.day), (king, iso)
                n += 1
            day += datetime.timedelta(days=11)
    assert n > 9_000


def test_the_readeption_is_henry_vis_49th_year_and_no_one_elses():
    assert regnal_of_day("hen6", "1470-11-01") == 49
    assert regnal_of_day("edw4", "1470-11-01") is None


# --- what is counted and what is left ---------------------------------------

def test_judge_counts_only_a_crown_day_the_corpus_stands_behind():
    assert rfd.judge("close", "hen3", "1222-02-22", "inferred") == (rfd.WRITTEN, 6)
    assert rfd.judge("papal", "edw1", "1300-01-01", "inferred") == (rfd.PAPAL, None)
    assert rfd.judge("close", "hen3", None, "inferred") == (rfd.NO_DATE, None)
    assert rfd.judge("close", "hen3", "1222-02", "inferred") == (rfd.NO_DATE, None)
    assert rfd.judge("close", "hen3", "1222-02-22", "uncertain") == (rfd.UNCERTAIN, None)
    assert rfd.judge("close", "hen3", "1210-02-22", "exact") == (rfd.OUTSIDE, None)


def test_a_dating_clause_with_its_own_anno_is_left_to_the_clerk():
    text = "Teste me ipso apud Merleberg iij. die Julii anno r. n. xvij."
    assert rfd.judge("charter", "john", "1214-07-03", "inferred", text,
                     "iij. die Julii")[0] == rfd.ANNO
    plain = "Teste me ipso apud Merleberg iij. die Julii. Per ipsum regem."
    assert rfd.judge("charter", "john", "1214-07-03", "inferred", plain,
                     "iij. die Julii") == (rfd.WRITTEN, 16)


# --- the corpus -------------------------------------------------------------

def _corpus(path):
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
          regnal_year INTEGER);
        INSERT INTO monarchs VALUES (1, 'hen3');
        INSERT INTO roll_types VALUES (1, 'close'), (2, 'papal');
        INSERT INTO volumes VALUES (1, 'close/v1', 1);
    """)
    rows = []
    # a run printed under 10 Henry III, and inside it one writ the record
    # gives no regnal year, dated 5 January 1236: 20 Henry III by the count
    for i in range(1, 9):
        if i == 5:
            rows.append((i, f"e{i}", 1, 1, 1, i, "1236-01-05", 1236, 1,
                         "inferred", "v. die Jan.", "Rex vicecomiti salutem.",
                         None))
        else:
            rows.append((i, f"e{i}", 1, 1, 1, i, f"1226-03-0{i}", 1226, 3,
                         "exact", None, "Rex vicecomiti salutem.", 10))
    rows += [(9, "p9", 1, 1, 2, 9, "1236-01-05", 1236, 1, "inferred", None,
              "Lateran.", None),
             (10, "u10", 1, 1, 1, 10, "1236-01-06", 1236, 1, "uncertain", None,
              "Rex.", None),
             (11, "n11", 1, 1, 1, 11, None, None, None, "uncertain", None,
              "Rex.", None)]
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     rows)
    conn.commit()
    conn.close()


@pytest.fixture
def corpus(tmp_path):
    path = str(tmp_path / "c.db")
    _corpus(path)
    return path, str(tmp_path / "ledger.csv")


def _null(path):
    with sqlite3.connect(path) as c:
        return c.execute("SELECT COUNT(*) FROM entries"
                         " WHERE regnal_year IS NULL").fetchone()[0]


def test_apply_writes_the_year_and_its_mark_and_again_writes_nothing(corpus):
    path, ledger = corpus
    assert _null(path) == 4
    assert rfd.main([path, "--apply", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        got = c.execute("SELECT slug, regnal_year, regnal_year_from_date"
                        " FROM entries WHERE regnal_year_from_date = 1"
                        ).fetchall()
    assert got == [("e5", 20, 1)]
    assert _null(path) == 3            # the papal, the uncertain, the undated
    conn = rfd.connect(path)
    assert rfd.survey(conn)["cells"] == []
    assert rfd.apply(conn, [], ledger) == 0
    assert rfd.stale(conn) == []


def test_the_stated_column_hides_a_counted_year(corpus):
    path, ledger = corpus
    rfd.main([path, "--apply", "--ledger", ledger])
    conn = rfd.connect(path)
    stated = rfd.stated_regnal_sql(conn, "e")
    got = dict(conn.execute(f"SELECT e.slug, {stated} FROM entries e"))
    assert got["e5"] is None and got["e4"] == 10


def test_the_sequence_reader_does_not_read_a_counted_year(corpus):
    # read as a witness, 20 among a run of 10 would be "contradicted by its
    # head" and its date withdrawn; it is the date restated, so it is not
    path, ledger = corpus
    before = sequence.contradicted_by_head(rfd.connect(path))
    rfd.main([path, "--apply", "--ledger", ledger])
    assert sequence.contradicted_by_head(rfd.connect(path)) == before == []


def test_the_regnal_checks_read_the_corpus_they_read_before(corpus):
    path, ledger = corpus

    def run():
        ck = verify.Checks()
        db = rfd.connect(path, readonly=True)
        verify.check_dates_start_after_their_own_regnal_year(db, ck)
        verify.check_no_date_is_a_year_early_at_its_regnal_turnover(db, ck)
        return ck.results

    before = run()
    rfd.main([path, "--apply", "--ledger", ledger])
    assert run() == before


def test_revert_puts_both_cells_back(corpus):
    path, ledger = corpus
    rfd.main([path, "--apply", "--ledger", ledger])
    assert rfd.main([path, "--revert", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT regnal_year, regnal_year_from_date FROM"
                         " entries WHERE slug='e5'").fetchone() == (None, None)
    assert _null(path) == 4


def test_a_date_moved_after_the_count_is_named_stale(corpus):
    path, ledger = corpus
    rfd.main([path, "--apply", "--ledger", ledger])
    with sqlite3.connect(path) as c:
        c.execute("UPDATE entries SET entry_date='1237-01-05' WHERE slug='e5'")
    conn = rfd.connect(path)
    assert rfd.stale(conn) == [("e5", 20, 21)]
    ck = verify.Checks()
    verify.check_every_regnal_year_counted_from_a_date_still_agrees_with_it(
        conn, ck)
    assert ck.results[0][0] == verify.FAIL and "1 of 1" in ck.results[0][2]


def test_the_report_alone_writes_nothing(corpus):
    path, ledger = corpus
    assert rfd.main([path]) == 0
    with sqlite3.connect(path) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(entries)")}
    assert rfd.FLAG not in cols and _null(path) == 4
    assert rfd.main([path, "--apply", "--revert"]) == 2


# --- an "anno" that reads the counted year (2026-11-10) ----------------------

def test_an_anno_reading_the_counted_year_lets_the_count_be_written():
    # 14 January 1224 is in 8 Henry III, and the clause after the date says so
    text = "Teste rege apud Westm. xiiij. die Jan. anno r. n. viij."
    assert rfd.judge("close", "hen3", "1224-01-14", "inferred", text,
                     "xiiij. die Jan.") == (rfd.ANNO_AGREES, 8)


def test_an_anno_reading_another_year_no_number_or_eodem_is_left():
    for clause in ("anno r. n. vij.", "anno eodem.", "anno regni nfi."):
        text = f"Teste rege apud Westm. xiiij. die Jan. {clause}"
        assert rfd.judge("close", "hen3", "1224-01-14", "inferred", text,
                         "xiiij. die Jan.") == (rfd.ANNO, None), clause


def test_with_its_date_words_only_the_clause_after_them_is_read():
    # a day the writ recites, in another year, is not its dating clause
    text = ("Rex vicecomiti, quod debuit anno r. n. vij. reddere."
            " T. rege xiiij. die Jan. anno r. n. viij.")
    assert rfd.judge("close", "hen3", "1224-01-14", "inferred", text,
                     "xiiij. die Jan.") == (rfd.ANNO_AGREES, 8)


def test_without_date_words_every_anno_in_the_text_must_read_the_count():
    # a writ dated "ut supra" holds the writ above's clause, or a day it recites
    one = "anno r. n. viij. Rex eisdem salutem. Liberate de thesauro. T. ut s."
    assert rfd.judge("close", "hen3", "1224-01-14", "inferred", one,
                     None) == (rfd.ANNO_AGREES, 8)
    two = ("anno r. n. viij. Rex eisdem salutem, quod debuit anno r. n. vij."
           " T. ut s.")
    assert rfd.judge("close", "hen3", "1224-01-14", "inferred", two,
                     None) == (rfd.ANNO, None)
    nine = two.replace("vij.", "ix.")         # 8 and 9: still two years
    assert rfd.judge("close", "hen3", "1224-01-14", "inferred", nine,
                     None) == (rfd.ANNO, None)


def test_an_anno_outside_the_kings_reign_is_still_left():
    for clause in ("anno r. n. viij.", "anno regni nfi."):
        text = f"Teste rege apud Westm. xxij. die Feb. {clause}"
        assert rfd.judge("close", "hen3", "1210-02-22", "inferred", text,
                         "xxij. die Feb.") == (rfd.ANNO, None), clause


def _with_annos(path):
    with sqlite3.connect(path) as c:
        c.executemany(
            "INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(12, "a12", 1, 1, 1, 12, "1224-01-14", 1224, 1, "inferred",
              "xiiij. die Jan.",
              "Rex vicecomiti. T. rege xiiij. die Jan. anno r. n. viij.", None),
             (13, "a13", 1, 1, 1, 13, "1224-01-15", 1224, 1, "inferred",
              "xv. die Jan.",
              "Rex vicecomiti. T. rege xv. die Jan. anno r. n. vij.", None)])


def test_apply_writes_an_anno_that_agrees_and_leaves_one_that_does_not(corpus):
    path, ledger = corpus
    _with_annos(path)
    assert rfd.main([path, "--apply", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        got = dict(c.execute("SELECT slug, regnal_year FROM entries"
                             " WHERE regnal_year_from_date = 1"))
        left = c.execute("SELECT regnal_year, regnal_year_from_date"
                         " FROM entries WHERE slug = 'a13'").fetchone()
    assert got == {"e5": 20, "a12": 8}
    assert left == (None, None)          # its clause says 7, its day 8
    conn = rfd.connect(path)
    assert rfd.survey(conn)["cells"] == []
    assert rfd.stale(conn) == []
    # the clause edited to name another year: the count is named stale
    conn.execute("UPDATE entries SET entry_text = replace(entry_text,"
                 " 'viij.', 'vij.') WHERE slug = 'a12'")
    conn.commit()
    assert rfd.stale(conn) == [("a12", 8, None)]
    conn.close()
    assert rfd.main([path, "--revert", "--ledger", ledger]) == 0
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT COUNT(*) FROM entries"
                         " WHERE regnal_year_from_date = 1").fetchone()[0] == 0
