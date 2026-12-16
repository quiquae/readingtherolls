"""An inquisition's writ, read twice: a date and a stated regnal year are
written only where the stored reading and the reading again print the same
writ day, month and number, and today's parser dates the record by them
(`etl.writdate`)."""
import csv
import sqlite3

from etl import writdate
from etl.writdate import writ_date


# --- the writ's date, and only the writ's -----------------------------------

def test_the_writ_is_read_whatever_its_king_reads_as():
    # the stored reading misreads the name; the date is the writ's, not the
    # inquisition's two days later
    assert writ_date("26. William de Sancto Georgio. Writ, 16 April, 10"
                     " P]dward II. Sussex. Inq. 18 April, 10 Edward II."
                     ) == (16, 4, 10)
    assert writ_date("Writ, 11 May,.4 Edw. I. Devon.") == (11, 5, 4)
    assert writ_date("Writ 23 March. 17 Henry VII ; inquisition 30 October,"
                     " 18 Henry VII.") == (23, 3, 17)


def test_a_writ_that_prints_no_year_of_its_own_has_no_date_here():
    # the year belongs to the inquisition's date after it; it never stands
    # in for the writ's
    assert writ_date("Writ 22 October, inquisition 4 November, 13 Henry"
                     " VII.") is None
    assert writ_date("Writ of Devenerunt 9 October, inquisition 26 October,"
                     " 18 Henry VII.") is None


def test_a_writ_day_misread_is_not_replaced_by_the_inquisitions():
    assert writ_date("Writ, G March, 17 Edward II. Somerset. Inq. 28 May, 17"
                     " Edward II. Trente.") is None
    assert writ_date("Writ wanting ; proof of age, 23 May, 18 Henry VII.") is None
    assert writ_date("Writ (missing) [*31 July, 25 Edw. I]. Devon.") is None
    assert writ_date("Writ 20 January, proof of age 3 April, 18 Henry VII.") is None
    assert writ_date("Inq. 3 June, 13 Edward II. Sutton.") is None
    assert writ_date(None) is None


# --- the judgement ------------------------------------------------------------

ROW = {"king": "edw2",
       "entry_text": "26. William. Writ, 16 April, 10 P]dward II. Sussex."
                     " Inq. 18 April, 10 Edward II."}
AGAIN = {"entry_date": "1317-04-16", "month": 4, "regnal_year": 10,
         "reign": "edw2", "raw_date_text": "16 April, 10 Edward II",
         "entry_text": "26. WitiiaM. Writ, 16 April, 10 Edward II. Sussex."
                       " Ing. 18 April, 10 Edward II."}


def test_both_readings_and_the_parser_agree_so_it_is_written():
    assert writdate.judge(ROW, [AGAIN], 1) == (writdate.WRITTEN, AGAIN)


def test_the_parser_dating_by_the_inquisition_is_refused():
    by_inq = dict(AGAIN, entry_date="1317-04-18",
                  raw_date_text="18 April, 10 Edward II")
    assert writdate.judge(ROW, [by_inq], 1)[0] == writdate.DIFFER


def test_what_cannot_be_matched_or_judged_is_left_by_name():
    assert writdate.judge(ROW, [], 1)[0] == writdate.NONE_AGAIN
    assert writdate.judge(ROW, [AGAIN, AGAIN], 1)[0] == writdate.TWICE
    assert writdate.judge(ROW, [AGAIN], 2)[0] == writdate.TWICE
    assert writdate.judge(ROW, [dict(AGAIN, entry_date=None)], 1)[0] \
        == writdate.UNDATED
    assert writdate.judge(ROW, [dict(AGAIN, reign="edw3")], 1)[0] \
        == writdate.OTHER_KING
    no_writ = dict(ROW, entry_text="26. William. Inq. 18 April, 10 Edward II.")
    assert writdate.judge(no_writ, [AGAIN], 1)[0] == writdate.NO_WRIT
    # the reading again prints another day than the stored one: no date
    # is taken from one OCR's digits
    other = dict(AGAIN, entry_text="Writ, 15 April, 10 Edward II.")
    assert writdate.judge(ROW, [other], 1)[0] == writdate.DIFFER


# --- the pass ---------------------------------------------------------------

def _corpus(path):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, volume_id INTEGER,
          monarch_id INTEGER, source_ref TEXT, entry_text TEXT,
          entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,
          raw_date_text TEXT, date_confidence TEXT,
          regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (3, 'edw2');
        INSERT INTO volumes VALUES (1, 'ipm/ia_testvol', 3),
                                   (2, 'ipm/ia_uncached', 3),
                                   (3, 'patent/ia_testvol', 3);
    """)
    rows = [
        (1, "ipm-a", 1, "testvol no.26 p.8",
         "26. William. Writ, 16 April, 10 P]dward II. Sussex. Inq. 18 April,"
         " 10 Edward II."),
        (2, "ipm-b", 1, "testvol no.27 p.8",
         "27. John. Writ, G March, 10 Edward II. Kent. Inq. 28 May, 10"
         " Edward II."),
        (3, "ipm-c", 2, "uncached no.5 p.2",
         "5. Hugh. Writ, 2 May, 1 Edw. II. Devon."),
        (4, "patent-d", 3, "testvol m.4",
         "Writ, 16 April, 10 Edward II."),
    ]
    conn.executemany(
        "INSERT INTO entries (id, slug, volume_id, monarch_id, source_ref,"
        " entry_text, date_confidence) VALUES (?, ?, ?, 3, ?, ?, 'uncertain')",
        rows)
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _read_again(monkeypatch, records):
    def pages(ident, cache):
        return [([], None, 0)] if ident == "testvol" else None
    monkeypatch.setattr(writdate, "cached_pages", pages)
    monkeypatch.setattr(writdate, "_parse_pages_ipm",
                        lambda pages, ident, reign: records)


def _again(num, date, regnal, raw, text):
    return {"source_ref": f"testvol no.{num} p.8", "entry_date": date,
            "year": int(date[:4]) if date else None,
            "month": int(date[5:7]) if date else None, "regnal_year": regnal,
            "reign": "edw2", "raw_date_text": raw, "entry_text": text,
            "date_confidence": "inferred" if date else "uncertain"}


RECORDS = [
    _again(26, "1317-04-16", 10, "16 April, 10 Edward II",
           "26. WitiiaM. Writ, 16 April, 10 Edward II. Sussex. Ing. 18 April,"
           " 10 Edward II."),
    _again(27, "1317-03-06", 10, "6 March, 10 Edward II",
           "27. JOHN. Writ, 6 March, 10 Edward II. Kent. Ing. 28 May, 10"
           " Edward II."),
]


def test_the_survey_writes_only_where_both_readings_print_the_writ(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db")
    _read_again(monkeypatch, RECORDS)
    got = writdate.survey(conn, "unused")
    assert got["slugs"] == ["ipm-a"]
    assert got["classes"][writdate.WRITTEN] == 1
    assert got["classes"][writdate.NO_WRIT] == 1          # `G March`
    assert got["classes"][writdate.NO_PAGES] == 1
    assert got["unread"] == ["ipm-c"]
    assert got["seen"] == 3                     # the patent row is no IPM's
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"entry_date": "1317-04-16", "year": "1317", "month": "4",
                   "regnal_year": "10",
                   "raw_date_text": "16 April, 10 Edward II",
                   "date_confidence": "inferred"}


def test_apply_writes_the_stated_year_unmarked_and_revert_puts_it_back(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db")
    _read_again(monkeypatch, RECORDS)
    ledger = tmp_path / "writ.csv"
    got = writdate.survey(conn, "unused")
    assert writdate.apply(conn, got, str(ledger)) == 6
    assert {r["status"] for r in csv.DictReader(open(ledger))} == {"acted"}
    r = conn.execute("SELECT * FROM entries WHERE slug = 'ipm-a'").fetchone()
    assert (r["entry_date"], r["regnal_year"], r["date_confidence"]) == \
        ("1317-04-16", 10, "inferred")
    assert r["regnal_year_from_date"] is None     # stated, not counted
    again = writdate.survey(conn, "unused")
    assert again["cells"] == [] and again["seen"] == 2
    n, left = writdate.revert(conn, str(ledger))
    assert n == 6 and not left
    r = conn.execute("SELECT * FROM entries WHERE slug = 'ipm-a'").fetchone()
    assert (r["entry_date"], r["regnal_year"], r["date_confidence"]) == \
        (None, None, "uncertain")


def test_no_cached_page_anywhere_is_refused(tmp_path, monkeypatch):
    path = tmp_path / "c.db"
    _corpus(path).close()
    monkeypatch.setattr(writdate, "cached_pages", lambda ident, cache: None)
    assert writdate.main([str(path), "--cache", str(tmp_path)]) == 2


def test_the_gate_fails_when_a_written_writ_date_is_undone(
        tmp_path, monkeypatch):
    from etl import verify
    conn = _corpus(tmp_path / "c.db")
    _read_again(monkeypatch, RECORDS)
    ledger = tmp_path / "writ.csv"
    monkeypatch.setattr(writdate, "LEDGER", str(ledger))
    ck = verify.Checks()
    verify.check_every_writ_date_read_twice_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.PASS            # no ledger yet
    writdate.apply(conn, writdate.survey(conn, "unused"), str(ledger))
    verify.check_every_writ_date_read_twice_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    assert "all 1 hold" in ck.results[-1][2]
    # a re-ingest reads the Archive's text again and leaves it undated
    conn.execute("UPDATE entries SET entry_date = NULL, regnal_year = NULL"
                 " WHERE slug = 'ipm-a'")
    verify.check_every_writ_date_read_twice_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    assert "etl.writdate" in ck.results[-1][2]
