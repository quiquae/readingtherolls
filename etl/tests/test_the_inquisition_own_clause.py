"""An inquisition's own dating clause: the one regnal year it prints.

The Henry VII calendar dates a record "Writ 26 October, inquisition the last
day of October, 15 Henry VII." The IPM parser reads a date only as a day and
a month beside the year, so such a record is left with no date and no regnal
year, though its clause states the year. `etl.writdate --own-clause` writes
that year, unmarked and with no date, where the clause prints one year of
its king and the nearest dated row on one side states the same year."""
import csv
import sqlite3

from etl import writdate

OWN = ("Writ 26 October, inquisition the last day of October, 15 Henry VII."
       " He died seised of the manor below.")


def _db(path, rows, king="hen7"):
    """rows: (number, clause, entry_date, regnal_year, mark, king); entry_order
    is the list's order."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, volume_id INTEGER,
          monarch_id INTEGER, source_ref TEXT, entry_text TEXT,
          entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,
          raw_date_text TEXT, date_confidence TEXT, entry_order INTEGER,
          is_canonical INTEGER DEFAULT 1, regnal_year_from_date INTEGER);
    """)
    conn.execute("INSERT INTO monarchs VALUES (1, ?)", (king,))
    conn.execute("INSERT INTO monarchs VALUES (2, 'edw4')")
    conn.execute("INSERT INTO volumes VALUES (1, 'ipm/ia_testvol', 1)")
    for i, (n, clause, date, ry, mark, k) in enumerate(rows):
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, monarch_id, source_ref,"
            " entry_text, entry_date, regnal_year, date_confidence,"
            " entry_order, regnal_year_from_date)"
            " VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)",
            (i + 1, f"ipm-{n}", 2 if k == "edw4" else 1,
             f"testvol no.{n} p.{n}", f"{n}. Somebody. {clause}", date, ry,
             "inferred" if date else "uncertain", i, mark))
    conn.commit()
    return conn


def _dated(n, ry, date="1500-01-10"):
    return (n, f"Writ 2 January, inquisition 10 January, {ry} Henry VII.",
            date, ry, None, "hen7")


def _row(n, clause=OWN, ry=None, mark=None, king="hen7"):
    return (n, clause, None, ry, mark, king)


def _survey(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return writdate.own_clause_survey(conn)


def _classes(got):
    return {s: c for c, slugs in got["by_class"].items() for s in slugs}


def _cell(path, slug):
    return sqlite3.connect(path).execute(
        "SELECT regnal_year, regnal_year_from_date, entry_date FROM entries"
        " WHERE slug = ?", (slug,)).fetchone()


# --- what the record's own clause says ---------------------------------------

def test_the_clause_states_one_year():
    y = writdate.own_clause_year
    assert y("1. A. " + OWN) == (None, 15)
    # feasts, a supplied year, the scan's readings of the king
    assert y("2. B. Inquisition, virtute officii, Saturday after All Hallows,"
             " 14 Henry VII.") == (None, 14)
    assert y("3. C. Writ wanting ; inquisition 26 October, [14 Henry VII].") \
        == (None, 14)
    assert y("4. D. Writ, missing ; inquisition 31 May, 23 Hemy VII.") \
        == (None, 23)
    # a writ and an inquisition of one year, the year printed once
    assert y("5. E. Writ 3 May, inquisition 5 June, 16 Henry VII.") == (None, 16)


def test_two_years_are_refused():
    assert writdate.own_clause_year(
        "6. F. Commission 1 June, 20 Henry VII ; inquisition 30 September,"
        " 21 Henry VII.") == (writdate.OC_TWO_YEARS, None)


def test_a_king_beside_no_number_read_is_refused():
    # the commission's VII read VI: its number is no year of Henry VII read,
    # so the clause prints two years and only one is counted
    assert writdate.own_clause_year(
        "7. G. Commission of concealments &c, 4 July, 20 Henry VI ;"
        " inquisition 2 July, 21 Henry VII.")[0] == writdate.OC_UNREAD
    # another king's date in the clause
    assert writdate.own_clause_year(
        "8. H. Writ 22 January, inquisition 3 March, 19 Henry VII, by charter"
        " dated 3 May, 21 Edward IV")[0] == writdate.OC_UNREAD


def test_a_number_the_scan_split_is_refused():
    assert writdate.own_clause_year(
        "9. I. Inquisition, virtute officii, 30 September, 1 1 Henry VII.") \
        == (writdate.OC_SPLIT, None)
    assert writdate.own_clause_year(
        "10. J. Writ 13 October, inquisition 29 November, 2-4 Henry VII.") \
        == (writdate.OC_SPLIT, None)


def test_a_year_the_editors_doubt_is_refused():
    assert writdate.own_clause_year(
        "11. K. Inquisition , [? 18 Henry VII].") == (writdate.OC_DOUBT, None)


def test_a_year_the_king_never_had_is_refused():
    assert writdate.own_clause_year(
        "12. L. Writ 3 May, inquisition 5 June, 25 Henry VII.") \
        == (writdate.OC_NOT_HAD, None)
    assert writdate.own_clause_year(
        "12. L. Writ 3 May, inquisition 5 June, 24 Henry VII.") == (None, 24)


def test_no_year_and_no_clause():
    assert writdate.own_clause_year(
        "13. M. Inquisition, virtute officii, Friday in Easter week.") \
        == (writdate.OC_NO_YEAR, None)
    assert writdate.own_clause_year("14. N. He died seised of a manor.") \
        == (writdate.OC_NO_CLAUSE, None)


# --- the pass -------------------------------------------------------------

def test_a_year_a_dated_neighbour_states_is_written(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15), _row(2), _dated(3, 16)]).close()
    got = _survey(path)
    assert got["slugs"] == ["ipm-2"]
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    assert writdate.own_clause_apply(conn, got, str(tmp_path / "l.csv")) == 1
    conn.close()
    # unmarked, and no date
    assert _cell(path, "ipm-2") == (15, None, None)


def test_a_year_neither_neighbour_states_is_refused(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 14), _row(2), _dated(3, 16)]).close()
    # 15 lies between 14 and 16 and names neither
    assert _classes(_survey(path))["ipm-2"] == writdate.OC_OUTSIDE
    _db(tmp_path / "d.db", [_dated(1, 13), _row(2), _dated(3, 13)]).close()
    assert _classes(_survey(tmp_path / "d.db"))["ipm-2"] == writdate.OC_OUTSIDE


def test_a_neighbour_on_one_side_only_is_refused(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15), _row(2)]).close()
    assert _classes(_survey(path))["ipm-2"] == writdate.OC_ONE_SIDE
    _db(tmp_path / "d.db", [_row(2), _dated(3, 15)]).close()
    assert _classes(_survey(tmp_path / "d.db"))["ipm-2"] == writdate.OC_ONE_SIDE


def test_only_a_dated_row_is_a_neighbour(tmp_path):
    # an undated row stating 15 (another record's year, read by reference)
    # stands between: the nearest DATED rows state 14 and 14
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 14), _row(2, clause="Inquisition, as above.", ry=15),
               _row(3), _dated(4, 14)]).close()
    assert _classes(_survey(path))["ipm-3"] == writdate.OC_OUTSIDE


def test_a_written_row_is_no_neighbour_and_again_writes_nothing(tmp_path):
    path = tmp_path / "c.db"
    led = tmp_path / "l.csv"
    _db(path, [_dated(1, 15), _row(2), _row(3), _dated(4, 15)]).close()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    assert writdate.own_clause_apply(conn, _survey(path), str(led)) == 2
    first = led.read_text()
    again = writdate.own_clause_survey(conn)
    assert again["cells"] == []
    assert writdate.own_clause_apply(conn, again, str(led)) == 0
    assert led.read_text() == first
    n, left = writdate.own_clause_revert(conn, str(led))
    conn.close()
    assert (n, left) == (2, [])
    assert _cell(path, "ipm-2") == (None, None, None)


def test_as_above_is_not_asked(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15),
               _row(2, clause="Commission and inquisition, as above."),
               _dated(3, 15)]).close()
    assert _classes(_survey(path))["ipm-2"] == writdate.OC_AS_ABOVE


def test_a_row_filed_under_another_king_is_not_read(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15), _row(2, king="edw4"), _dated(3, 15)]).close()
    got = _survey(path)
    assert got["seen"] == 0 and got["cells"] == []


def test_a_year_from_the_rows_either_side_is_replaced_and_its_mark_cleared(
        tmp_path):
    path = tmp_path / "c.db"
    led = tmp_path / "l.csv"
    _db(path, [_dated(1, 15), _row(2, ry=16, mark=2), _dated(3, 15)]).close()
    got = _survey(path)
    cols = sorted(c["column"] for c in got["cells"])
    assert cols == ["regnal_year", "regnal_year_from_date"]
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    writdate.own_clause_apply(conn, got, str(led))
    conn.close()
    assert _cell(path, "ipm-2") == (15, None, None)
    rows = list(csv.DictReader(open(led)))
    assert {r["status"] for r in rows} == {"acted"}


def test_the_two_modes_are_not_asked_together(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15)]).close()
    assert writdate.main([str(path), "--as-above", "--own-clause"]) == 2


def test_the_command_reports_and_writes_nothing(tmp_path, capsys):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15), _row(2), _dated(3, 15)]).close()
    assert writdate.main([str(path), "--own-clause"]) == 0
    assert "1 cells over 1 entries to write" in capsys.readouterr().out
    assert _cell(path, "ipm-2") == (None, None, None)


def test_the_nearest_dated_rows_are_asked_not_the_farthest(tmp_path):
    # the dated rows nearest it state 15 and 16; farther out 13 and 17
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 13), _dated(2, 15), _row(3), _dated(4, 16),
               _dated(5, 17)]).close()
    assert _survey(path)["slugs"] == ["ipm-3"]
    # and the nearest state 14 and 16, the farther 15 and 15: refused
    _db(tmp_path / "d.db", [_dated(1, 15), _dated(2, 14), _row(3),
                            _dated(4, 16), _dated(5, 15)]).close()
    assert _classes(_survey(tmp_path / "d.db"))["ipm-3"] == writdate.OC_OUTSIDE


# --- the independent review of 2026-12-15 ----------------------------------

def test_a_second_year_hidden_by_the_kings_name_is_refused():
    # "Henry'" hides its year from both readers; the numeral is still there
    assert writdate.own_clause_year(
        "355. A. Writ 20 May, 15 Henry VII ; inquisition Monday the"
        " Commemoration of Souls, 16 Henry' VII.")[0] == writdate.OC_UNREAD


def test_a_clause_cut_at_an_abbreviation_is_refused():
    assert writdate.own_clause_year(
        "361. B. Writ of Devenerunt, 14 July, 15 Henry VII ; inquisition"
        " Monday after St. Luke, the Evangelist, 16 Henry VII.")[0] \
        == writdate.OC_CUT


def test_days_out_of_order_within_the_year_printed_are_refused():
    # a Henry VII year begins 22 August: 4 November of 23 comes before 15 May
    # of 23, so the inquisition is of 24
    assert writdate.own_clause_year(
        "543. C. Writ 15 May, inquisition 4 November, 23 Hemy VII.")[0] \
        == writdate.OC_ORDER
    # November before June is in order within one year
    assert writdate.own_clause_year(
        "544. D. Writ 3 November, inquisition 5 June, 16 Henry VII.") \
        == (None, 16)
    # a day recited as past is no date of the clause's own
    assert writdate.own_clause_year(
        "655. E. Writ to the escheator to enquire as to the lands held on 4"
        " June last by the said Thomas ; 17 May, 3 Henry VII.") == (None, 3)


def test_another_spelling_of_the_king_beside_no_year_is_refused():
    assert writdate.own_clause_year(
        "20. F. Commission 4 July, 20 Hen VI ; inquisition 2 July, 21 Henry"
        " VII.")[0] == writdate.OC_UNREAD
    # "Hen." with its stop ends the clause before any year is read
    assert writdate.own_clause_year(
        "20. F. Commission 4 July, 20 Hen. VI ; inquisition 2 July, 21 Henry"
        " VII.")[0] == writdate.OC_NO_YEAR


def test_year_nought_is_no_year():
    assert writdate.own_clause_year(
        "21. G. Writ 3 May, inquisition 5 June, 0 Henry VII.") \
        == (writdate.OC_NOT_HAD, None)


def test_every_year_is_asked_for_a_split_and_a_doubt():
    assert writdate.own_clause_year(
        "22. H. Writ 3 May, 1 Henry VII ; inquisition 5 June, 1 1 Henry VII.") \
        == (writdate.OC_SPLIT, None)
    assert writdate.own_clause_year(
        "23. I. Inquisition, ? [18 Henry VII].") == (writdate.OC_DOUBT, None)


def test_a_dated_row_is_never_asked_even_with_a_counted_year(tmp_path):
    # its year counted from its date (mark 1): stated NULL, but it is dated
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15), (2, OWN, "1500-01-10", 15, 1, "hen7"),
               _dated(3, 15)]).close()
    got = _survey(path)
    assert got["seen"] == 0 and got["cells"] == []


def test_a_dated_row_stating_no_year_is_no_neighbour(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15), (2, "Writ wanting.", "1500-02-01", None, None,
                               "hen7"), _row(3), _dated(4, 16)]).close()
    assert _survey(path)["slugs"] == ["ipm-3"]


def test_a_year_the_editors_supply_says_so(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_dated(1, 15),
               _row(2, clause="Writ wanting ; inquisition 26 October,"
                              " [15 Henry VII]."),
               _dated(3, 15)]).close()
    (cell,) = _survey(path)["cells"]
    assert "supplied by the editors" in cell["why"]
    _db(tmp_path / "d.db", [_dated(1, 15), _row(2), _dated(3, 15)]).close()
    (cell,) = _survey(tmp_path / "d.db")["cells"]
    assert "supplied" not in cell["why"]
