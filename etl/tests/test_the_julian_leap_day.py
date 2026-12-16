"""29 February 1300, 1400 and 1500 are days: the parser's builder, the passes
that count days, and the in-place dating of what the old test left undated
(`etl.julianleap`)."""
import csv
import sqlite3

from etl import julianleap, verify
from etl.aalt.parse_djvu import real_date
from etl.collapsedday import days_from_page, move_days


# --- the builder ------------------------------------------------------------

def test_the_builder_holds_the_julian_leap_days_of_the_centuries():
    assert real_date(1300, 2, 29) == "1300-02-29"
    assert real_date(1400, 2, 29) == "1400-02-29"
    assert real_date(1500, 2, 29) == "1500-02-29"
    assert real_date(1324, 2, 29) == "1324-02-29"


def test_the_builder_still_refuses_what_no_calendar_holds():
    assert real_date(1301, 2, 29) is None
    assert real_date(1300, 2, 30) is None
    assert real_date(1354, 12, 80) is None      # "Dec. 80." for "Dec. 30."
    assert real_date(1354, 13, 1) is None
    assert real_date(None, 2, 29) is None
    assert real_date(1300, 2, None) is None


def test_the_day_counts_cross_a_julian_leap_day():
    # 28 February to 1 March is two days in 1300 and one in 1301, and a
    # stored 1300-02-29 no longer raises where datetime.date did.
    assert move_days("1300-02-28", "1300-03-01") == 2
    assert move_days("1301-02-28", "1301-03-01") == 1
    assert move_days("1300-02-29", "1300-02-29") == 0
    page = {"printed_day": (2, 29), "above": 1300}
    assert days_from_page(page, "1300-03-01") == 1
    assert days_from_page(page, "1300-02-29") == 0
    assert days_from_page({"printed_day": (2, 29), "above": 1301},
                          "1301-03-01") is None


# --- the pass ---------------------------------------------------------------

def _corpus(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          monarch_id INTEGER, entry_date TEXT, year INTEGER, month INTEGER,
          date_confidence TEXT, raw_date_text TEXT, regnal_year INTEGER);
        INSERT INTO monarchs VALUES (2, 'edw1'), (6, 'hen4'), (3, 'edw2');
        INSERT INTO entries VALUES
          (1, 'close-1300', 2, NULL, 1300, 2, 'uncertain', 'Feb. 29', 28),
          (2, 'patent-1400', 6, NULL, 1400, 2, 'uncertain', 'Feb. 29', 1),
          (3, 'misread-1325', 3, NULL, 1325, 2, 'uncertain', 'Feb. 29', 18),
          (4, 'other-year', 6, NULL, 1400, 2, 'uncertain', 'Feb. 29', 2),
          (5, 'no-day', 6, NULL, 1400, NULL, 'uncertain', 'Ibid.', 1),
          (6, 'dated', 6, '1400-02-23', 1400, 2, 'inferred', 'Feb. 23', 1),
          (7, 'no-regnal', 6, NULL, 1400, 2, 'uncertain', 'Feb. 29', NULL),
          (8, 'empty', 2, '', 1300, 2, 'uncertain', 'Feb. 29', 28),
          (9, 'routine', 6, NULL, 1400, 2, 'uncertain', 'Feb. 23', 1),
          (10, 'repaired-seen', 6, NULL, 1400, 4, 'uncertain', 'April 80.', 1),
          (11, 'repaired-unseen', 6, NULL, 1400, 4, 'uncertain', 'April 80.', 1),
          (12, 'ipm-31-dec', 3, NULL, 1309, 12, 'uncertain', '81 Dec. 3 Edw', 3);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              title TEXT);
        INSERT INTO volumes VALUES (1, 'patent/ia_test', 'Test Rolls (1290-1410)');
        ALTER TABLE entries ADD COLUMN volume_id INTEGER;
        UPDATE entries SET volume_id = 1;
    """)
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def test_the_survey_dates_only_what_the_gregorian_test_alone_refused(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    got = julianleap.survey(conn, seen=frozenset())
    assert got["slugs"] == ["close-1300", "patent-1400", "empty"]
    assert got["classes"][julianleap.BOTH_REFUSE] == 1          # 1325
    assert got["classes"][julianleap.OTHER_YEAR] == 1    # 2 Henry IV is 1401
    assert got["classes"][julianleap.NO_DAY] == 1
    assert got["classes"][julianleap.NO_YEAR] == 1
    # undated though both calendars hold its day: another pass's question,
    # and the IPM's "81 Dec. 3 Edw" (day 31 of 3 Edward II) is one of them
    assert got["classes"][julianleap.ROUTINE] == 2
    assert got["classes"][julianleap.UNSEEN] == 2
    assert got["day_cells"] == []
    new = {(c["slug"], c["column"]): c["new"] for c in got["cells"]}
    assert new[("close-1300", "entry_date")] == "1300-02-29"
    assert new[("patent-1400", "entry_date")] == "1400-02-29"
    assert new[("close-1300", "date_confidence")] == "inferred"
    assert len(got["cells"]) == 6


def test_apply_writes_the_ledger_first_and_revert_puts_it_back(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    ledger = tmp_path / "julian.csv"
    n = julianleap.apply(conn, julianleap.survey(conn, frozenset())["cells"],
                         str(ledger))
    assert n == 6
    rows = list(csv.DictReader(open(ledger)))
    assert {r["status"] for r in rows} == {"acted"}
    assert {r["old"] for r in rows if r["column"] == "entry_date"} == {""}
    got = {r["slug"]: (r["entry_date"], r["date_confidence"])
           for r in conn.execute("SELECT * FROM entries")}
    assert got["close-1300"] == ("1300-02-29", "inferred")
    assert got["empty"] == ("1300-02-29", "inferred")
    assert got["misread-1325"] == (None, "uncertain")
    assert julianleap.survey(conn, frozenset())["cells"] == []  # again: nothing
    n, left = julianleap.revert(conn, str(ledger))
    assert n == 6 and not left
    back = {r["slug"]: (r["entry_date"], r["date_confidence"])
            for r in conn.execute("SELECT * FROM entries")}
    assert back["close-1300"] == (None, "uncertain")
    # The cell ledger writes NULL and '' alike, so an empty date comes back
    # NULL: undated either way, which is all the count asks.
    assert back["empty"] == (None, "uncertain")
    assert back["patent-1400"] == (None, "uncertain")


def test_the_gate_fails_until_the_days_are_written(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    ck = verify.Checks()
    verify.check_no_julian_leap_day_is_left_undated(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    julianleap.apply(conn, julianleap.survey(conn)["cells"],
                     str(tmp_path / "julian.csv"))
    ck = verify.Checks()
    verify.check_no_julian_leap_day_is_left_undated(conn, ck)
    assert ck.results[-1][0] == verify.PASS


def test_a_repaired_day_is_written_only_where_its_page_was_read(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    got = julianleap.survey(conn, seen=frozenset({"repaired-seen"}))
    assert got["day_slugs"] == ["repaired-seen"]
    assert got["classes"][julianleap.UNSEEN] == 1
    new = {(c["slug"], c["column"]): c["new"] for c in got["day_cells"]}
    assert new[("repaired-seen", "entry_date")] == "1400-04-30"
    days = tmp_path / "days.csv"
    assert julianleap.apply_days(conn, got["day_cells"], str(days)) == 2
    held = {r["slug"]: r["entry_date"] for r in conn.execute("SELECT * FROM entries")}
    assert held["repaired-seen"] == "1400-04-30"
    assert held["repaired-unseen"] is None
    assert held["ipm-31-dec"] is None
    n, left = julianleap.revert(conn, str(days))
    assert n == 2 and not left
    assert conn.execute("SELECT entry_date FROM entries WHERE slug ="
                        " 'repaired-seen'").fetchone()[0] is None


def test_only_a_confirmed_thirty_or_thirty_one_counts_as_seen(tmp_path):
    p = tmp_path / "seen.csv"
    p.write_text("slug,printed,status\n"
                 "a,30,confirmed\nb,31,confirmed\nc,,proposed\n"
                 "d,20,confirmed\ne,30,rejected\n")
    assert julianleap.read_seen(str(p)) == {"a", "b"}
    assert julianleap.read_seen(str(tmp_path / "none.csv")) == frozenset()


def test_a_page_read_and_refused_is_named_apart_from_one_nobody_read(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    got = julianleap.survey(conn, seen=frozenset({"repaired-seen"}),
                            refused=frozenset({"repaired-unseen"}))
    assert got["classes"][julianleap.REFUSED] == 1
    assert got["classes"][julianleap.UNSEEN] == 0
    assert got["day_slugs"] == ["repaired-seen"]
    # a refusal never dates the row, whatever its stored day repairs to
    assert {c["slug"] for c in got["day_cells"]} == {"repaired-seen"}


def test_only_a_rejected_row_counts_as_refused(tmp_path):
    p = tmp_path / "seen.csv"
    p.write_text("slug,printed,status\n"
                 "a,30,confirmed\nc,,proposed\ne,,rejected\nf,30,withdrawn\n")
    assert julianleap.read_refused(str(p)) == {"e"}
    assert julianleap.read_refused(str(tmp_path / "none.csv")) == frozenset()


def test_the_tracked_ledger_confirms_only_a_day_it_was_seen_to_print():
    """A refused row states no printed day, so changing its status alone can
    never confirm it: the 2026-11-10 refusals include acts printed beside
    May 30 whose stored text says June, which a bare `30` would date wrong."""
    rows = list(csv.DictReader(open(julianleap.SEEN, newline="",
                                    encoding="utf-8")))
    slugs = [r["slug"] for r in rows]
    assert len(slugs) == len(set(slugs))            # one row per act
    for r in rows:
        if r["status"] == "confirmed":
            assert r["printed"] in ("30", "31") and r["decided_by"], r["slug"]
        if r["status"] == "rejected":
            assert r["printed"] == "" and r["note"], r["slug"]


# --- the years the volume states --------------------------------------------

E3V15 = "Patent Rolls, Edward III (1370–1374)"


def _add_rows_outside(conn, title):
    """Two rows the pass would date, in a volume of 1370 to 1374: the
    `e3v15` shape (a head's 46 read as 40, so the stored year 1366 and the
    regnal year 40 agree with each other and not with the page, which prints
    1372), and a 29 February 1400."""
    conn.execute("INSERT INTO monarchs VALUES (4, 'edw3')")
    conn.execute("INSERT INTO volumes VALUES (2, 'patent/ia_iowa_e3v15', ?)",
                 (title,))
    conn.executemany(
        "INSERT INTO entries (id, slug, monarch_id, entry_date, year, month,"
        " date_confidence, raw_date_text, regnal_year, volume_id)"
        " VALUES (?, ?, ?, NULL, ?, ?, 'uncertain', ?, ?, 2)",
        [(20, "e3v15-01444", 4, 1366, 12, "Dec. 80.", 40),
         (21, "leap-outside", 6, 1400, 2, "Feb. 29", 1)])
    conn.commit()


def test_a_day_outside_the_years_its_volume_states_is_refused(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    _add_rows_outside(conn, E3V15)
    got = julianleap.survey(conn, seen=frozenset({"e3v15-01444",
                                                  "repaired-seen"}))
    assert got["day_slugs"] == ["repaired-seen"]
    assert got["slugs"] == ["close-1300", "patent-1400", "empty"]
    assert got["classes"][julianleap.OUTSIDE] == 2
    assert got["outside"] == ["e3v15-01444", "leap-outside"]
    written = {c["slug"] for c in got["cells"] + got["day_cells"]}
    assert not written & {"e3v15-01444", "leap-outside"}
    assert got["unspanned"] == 0


def test_the_years_the_book_prints_beat_a_stale_title(tmp_path):
    # the ingest's title rule restates a title from its own entries, so a
    # misdated run can stretch it back to 1366; the book still says 1370
    conn = _corpus(tmp_path / "c.db")
    _add_rows_outside(conn, "Patent Rolls, Edward III (1366–1374)")
    got = julianleap.survey(conn, seen=frozenset({"e3v15-01444"}),
                            printed={"patent/ia_iowa_e3v15": (1370, 1374)})
    assert got["day_slugs"] == []
    assert got["outside"] == ["e3v15-01444", "leap-outside"]
    # with no book, the title is the witness, and this one lets 1366 through
    got = julianleap.survey(conn, seen=frozenset({"e3v15-01444"}), printed={})
    assert got["day_slugs"] == ["e3v15-01444"]
    assert got["outside"] == ["leap-outside"]


def test_a_volume_that_states_no_years_is_counted_not_guessed(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    conn.execute("UPDATE volumes SET title = 'Test Rolls'")
    got = julianleap.survey(conn, seen=frozenset(), printed={})
    assert got["slugs"] == ["close-1300", "patent-1400", "empty"]
    assert got["unspanned"] == 3


def test_a_title_states_its_first_and_last_year():
    from etl.printed_spans import title_years
    assert title_years(E3V15) == (1370, 1374)
    assert title_years("Close Rolls, Edward II (1307 to 1313)") == (1307, 1313)
    assert title_years("Close Rolls (1399)") is None
    assert title_years("") is None and title_years(None) is None


def test_a_day_in_the_first_or_last_year_its_volume_states_is_inside(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    conn.execute("UPDATE volumes SET title = 'Test Rolls (1300-1400)'")
    got = julianleap.survey(conn, seen=frozenset(), printed={})
    assert got["slugs"] == ["close-1300", "patent-1400", "empty"]
    assert got["outside"] == []
