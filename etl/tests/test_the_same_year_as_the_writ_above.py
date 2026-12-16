"""A dating clause that says "anno eodem", the same year as the writ above:
its year is the year the nearest rows above and below it state from clauses
of their own, and where the entry's own day gives that year too, the count is
written (`etl.regnalfromdate.eodem_reads`, 2026-12-08).

`parse_diplomatic` reads "anno eodem" as no number and carries the year the
last clause before it stated, unless the page heads' window refuses it, so a
held "eodem" row is one whose carried year and date may disagree. The first
form of this rule took the year the row above held, counted from its own
day; the independent review found it wrong for RLC II `-03172`, whose row
above was counted from the same misread page head as its own date. A year
counted from a date is no witness here: only a stated one."""
import sqlite3

from etl import regnalfromdate as rfd


EOD = ("Rex E. Thes et F. et W. Camlaf salt. Libate de thesauro nostro Petro"
       " de Orivall. T. H. etc. ap Westm. xxviij die April, anno eode."
       " p eunde.")
RAW = "xxviij die April"


def _corpus(tmp_path, rows):
    """rows: (id, slug, volume_id, order, date, raw, text, year, mark, conf)."""
    path = str(tmp_path / "c.db")
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          volume_id INTEGER, monarch_id INTEGER, roll_type_id INTEGER,
          entry_order INTEGER, entry_date TEXT, year INTEGER, month INTEGER,
          date_confidence TEXT, raw_date_text TEXT, entry_text TEXT,
          regnal_year INTEGER, regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (1, 'hen3');
        INSERT INTO roll_types VALUES (1, 'close');
    """)
    for i, slug, vol, order, date, raw, text, year, mark, conf in rows:
        conn.execute(
            "INSERT INTO entries VALUES (?,?,?,1,1,?,?,?,?,?,?,?,?,?)",
            (i, slug, vol, order, date, int(date[:4]), int(date[5:7]), conf,
             raw, text, year, mark))
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _row(i, slug, order, year, mark=None, date="1223-04-26", vol=1):
    """A writ dated by its own clause (mark None: the year it states), or
    one whose year was counted from its date (mark COUNTED)."""
    return (i, slug, vol, order, date, None, "Rex Vic salt. T. ut supra.",
            year, mark, "inferred")


def _eod(date="1223-04-28", text=EOD, raw=RAW, vol=1, order=10,
         conf="inferred"):
    return (2, "eod", vol, order, date, raw, text, None, None, conf)


def _cells(got, slug="eod"):
    return [(c["slug"], str(c["new"])) for c in got["cells"]
            if c["slug"] == slug]


def test_anno_eodem_takes_the_year_the_rows_either_side_state(tmp_path):
    # 28 April 1223 is in 7 Henry III, and the rows either side state 7
    conn = _corpus(tmp_path, [_row(1, "above", 9, 7), _eod(),
                              _row(3, "below", 11, 7, date="1223-04-30")])
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_EODEM] == 1
    assert _cells(got) == [("eod", "7"), ("eod", str(rfd.COUNTED))]
    assert all("eodem" in c["why"] for c in got["cells"])
    conn.close()


def test_a_year_counted_from_the_row_above_s_own_date_is_no_witness(tmp_path):
    # RLC II -03172's shape: the row above holds a year counted from its own
    # date (11), from the same misread page head as this row's; the rows
    # stating a year either side state 10
    rows = [_row(1, "stated-above", 5, 10, date="1225-12-01"),
            _row(3, "counted-above", 9, 11, mark=rfd.COUNTED,
                 date="1226-12-10"),
            _eod(date="1226-12-14",
                 text=EOD.replace("xxviij die April", "xiiij die Dec"),
                 raw="xiiij die Dec"),
            _row(4, "stated-below", 12, 10, date="1225-12-20")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_EODEM] == 0
    assert _cells(got) == []
    conn.close()


def test_a_counted_row_between_is_passed_over(tmp_path):
    # the rows stating a year either side state 7; a counted row between
    # them and this one is no witness either way
    rows = [_row(1, "stated-above", 7, 7),
            _row(3, "counted", 9, 7, mark=rfd.COUNTED),
            _eod(),
            _row(4, "stated-below", 12, 7, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    assert rfd.survey(conn)["classes"][rfd.ANNO_EODEM] == 1
    conn.close()


def test_a_year_from_the_rows_either_side_is_no_witness(tmp_path):
    # a year `etl.regnalbetween` wrote (mark 2) is the book's order, not a
    # clause: with nothing else stated, nothing is written
    rows = [_row(1, "between-above", 9, 7, mark=rfd.BETWEEN), _eod(),
            _row(3, "between-below", 11, 7, mark=rfd.BETWEEN)]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO] == 1
    assert _cells(got) == []
    conn.close()


def test_the_two_stated_years_must_agree(tmp_path):
    rows = [_row(1, "above", 9, 7), _eod(),
            _row(3, "below", 11, 8, date="1223-11-01")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO] == 1 and _cells(got) == []
    conn.close()


def test_a_row_with_no_stated_row_below_gives_nothing(tmp_path):
    conn = _corpus(tmp_path, [_row(1, "above", 9, 7), _eod()])
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO] == 1 and _cells(got) == []
    conn.close()


def test_rows_stating_another_year_than_the_day_leave_it_held(tmp_path):
    rows = [_row(1, "above", 9, 6), _eod(),
            _row(3, "below", 11, 6, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO] == 1 and _cells(got) == []
    conn.close()


def test_a_day_past_the_anniversary_is_not_the_year_stated(tmp_path):
    # 29 October 1223 is in 8 Henry III; the rows either side state 7
    rows = [_row(1, "above", 9, 7, date="1223-10-26"),
            _eod(date="1223-10-29",
                 text=EOD.replace("xxviij die April", "xxix die Oct"),
                 raw="xxix die Oct"),
            _row(3, "below", 11, 7, date="1223-10-27")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO] == 1 and _cells(got) == []
    conn.close()


def test_eodem_must_open_the_clause(tmp_path):
    # "anno r. n. xv. Eodem modo scribitur": the next writ's words, after a
    # number the day does not give
    text = EOD.replace("anno eode. p eunde.",
                       "anno r. n. xv. Eodem modo scribitur")
    rows = [_row(1, "above", 9, 7), _eod(text=text),
            _row(3, "below", 11, 7, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_EODEM] == 0 and _cells(got) == []
    conn.close()


def test_a_capital_eodem_is_read(tmp_path):
    text = EOD.replace("anno eode.", "anno Eodem.")
    rows = [_row(1, "above", 9, 7), _eod(text=text),
            _row(3, "below", 11, 7, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    assert rfd.survey(conn)["classes"][rfd.ANNO_EODEM] == 1
    conn.close()


def test_date_words_not_in_its_own_text_are_not_asked(tmp_path):
    # a fine whose date words the parser took from elsewhere: its "anno
    # eodem" is a payment term, not its dating clause
    text = ("Ricardus dat x. marc pro habenda saisina, reddendis ad festum"
            " Sci Michis anno eodem. Et mand est vic.")
    rows = [_row(1, "above", 9, 7), _eod(text=text, raw=RAW),
            _row(3, "below", 11, 7, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_EODEM] == 0 and _cells(got) == []
    conn.close()


def test_an_uncertain_date_is_not_asked(tmp_path):
    rows = [_row(1, "above", 9, 7), _eod(conf="uncertain"),
            _row(3, "below", 11, 7, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.UNCERTAIN] == 1
    assert got["classes"][rfd.ANNO_EODEM] == 0 and _cells(got) == []
    conn.close()


def test_the_rows_are_its_own_volume_s(tmp_path):
    # rows stating 7 in another volume, beside the same orders, are no witness
    rows = [_row(1, "elsewhere-above", 9, 7, vol=2), _eod(),
            _row(3, "elsewhere-below", 11, 7, vol=2, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_EODEM] == 0 and _cells(got) == []
    conn.close()


def test_the_nearest_stated_rows_decide(tmp_path):
    # the nearest row stating a year above states 6; one further up states 7
    rows = [_row(1, "far", 5, 7), _row(3, "near", 9, 6), _eod(),
            _row(4, "below", 11, 7, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_EODEM] == 0 and _cells(got) == []
    conn.close()
    # and below: the nearest row stating a year below states 6
    (tmp_path / "b").mkdir()
    rows = [_row(1, "above", 9, 7), _eod(),
            _row(3, "near-below", 11, 6, date="1223-05-01"),
            _row(4, "far-below", 13, 7, date="1223-05-02")]
    conn = _corpus(tmp_path / "b", rows)
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_EODEM] == 0 and _cells(got) == []
    conn.close()


def test_the_counted_gate_names_it_when_a_stated_year_moves(tmp_path):
    rows = [_row(1, "above", 9, 7), _eod(),
            _row(3, "below", 11, 7, date="1223-05-01")]
    conn = _corpus(tmp_path, rows)
    conn.execute("UPDATE entries SET regnal_year = 7, regnal_year_from_date = ?"
                 " WHERE slug = 'eod'", (rfd.COUNTED,))
    conn.commit()
    assert rfd.stale(conn) == []
    conn.execute("UPDATE entries SET regnal_year = 6 WHERE slug = 'above'")
    conn.commit()
    assert rfd.stale(conn) == [("eod", 7, None)]
    conn.close()


def test_eodem_opens_the_clause_in_the_stored_forms():
    assert rfd.EODEM_FIRST_RE.match(" eode. p eunde.")
    assert rfd.EODEM_FIRST_RE.match(" eod&. p eunde.")
    assert rfd.EODEM_FIRST_RE.match(rfd._plain(" eodẽ. p eundẽ."))
    assert not rfd.EODEM_FIRST_RE.match(" r. n. xv. Eodem modo")
    assert not rfd.EODEM_FIRST_RE.match(" T.ü. xv. Eodé m? sc.")
