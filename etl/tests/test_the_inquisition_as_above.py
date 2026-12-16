"""An inquisition dated "as above": the regnal year of the record it refers to.

The Henry VII calendar of inquisitions post mortem prints a run of records
taken under one commission as "Commission and inquisition, as above." The
IPM parser reads no date there, so each is left with no date and no regnal
year. `etl.writdate --as-above` gives such a record the regnal year the
record it refers to prints in its own dating clause, only along an unbroken
run of records numbered one apart, each the row before the next."""
import csv
import sqlite3

import pytest

from etl import writdate

ROOT = ("Commission of concealments, 10 February, 20 Henry VII ; inquisition"
        " 1 June, 20 Henry VII. He died seised of the manor below.")
# its commission of one regnal year, its inquisition of the next
ROOT_TWO = ("Commission of concealments, 1 June, 20 Henry VII ; inquisition 30"
            " September, 21 Henry VII. He died seised of the manor below.")
BOTH = "Commission and inquisition, as above. He died seised of land in Kent."


def _db(path, rows, king="hen7"):
    """rows: (number, clause, entry_date, regnal_year, raw_date_text,
    date_confidence, mark); entry_order is the list's order."""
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
    conn.execute("INSERT INTO volumes VALUES (1, 'ipm/ia_testvol', 1)")
    for i, (n, clause, date, ry, raw, conf, mark) in enumerate(rows):
        conn.execute(
            "INSERT INTO entries (id, slug, volume_id, monarch_id, source_ref,"
            " entry_text, entry_date, regnal_year, raw_date_text,"
            " date_confidence, entry_order, regnal_year_from_date)"
            " VALUES (?, ?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?)",
            (i + 1, f"ipm-{n}", f"testvol no.{n} p.{n}",
             f"{n}. Somebody. {clause}", date, ry, raw, conf, i, mark))
    conn.commit()
    return conn


def _root(n=10, clause=ROOT, date="1505-02-10", ry=20,
          raw="10 February, 20 Henry VII", conf="inferred"):
    return (n, clause, date, ry, raw, conf, None)


def _child(n, clause=BOTH, mark=None, ry=None):
    return (n, clause, None, ry, None, "uncertain", mark)


def _survey(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return writdate.as_above_survey(conn)


def _year(path, slug):
    return sqlite3.connect(path).execute(
        "SELECT regnal_year, regnal_year_from_date, entry_date FROM entries"
        " WHERE slug = ?", (slug,)).fetchone()


def _classes(got):
    return {s: c for c, slugs in got["by_class"].items() for s in slugs}


# --- what the record's own clause says ---------------------------------------

def test_the_clause_says_which_parts_are_as_above():
    k = writdate.as_above_kind
    assert k("5. Robert. Commission and inquisition, as above. He died") == "both"
    assert k("8. Ralph. Comm,ission and inqvisition, as above. He") == "both"
    assert k("9. John. Writ and inquisition, as above. He died") == "both"
    assert k("764. John Heede, idiot. Inquisition, as above. He is") == "inq"
    # its commission as above, its inquisition its own
    assert k("951. Margaret. Commission as above ; inquisition 24 November,"
             " 20 Henry VII. One William") == "other"
    # 'as above' in a body is no dating clause
    assert k("7. Ann. Writ 3 May, 20 Henry VII. Held of the abbot as above."
             ) is None
    assert k("12. Hugh. Inquisition, virtute officii, 5 October, 12 Henry"
             " VII.") is None


def test_the_years_a_dating_clause_prints():
    assert writdate.clause_years(writdate.dating_clause(
        "4. James. Commission of concealments, felonies, &c, 1 June, 20 Henry"
        " VII ; inquisition, Tuesday the last day of September, 21 Henry VII."
        " [Note: Another inquisition] He died 8 November, 4 Henry VII")) \
        == [20, 21]
    # the scan's readings of the king's name
    assert writdate.clause_years(writdate.dating_clause(
        "762. Nicholas. Inquisition, virtute officii, 2 December, 19 Henry"
        " Vll. He died 10 February, 13 Henry VII.")) == [19]
    assert writdate.clause_years(writdate.dating_clause(
        "554. Nicholas. Commission wanting ; inquisition 13 November, 24"
        " Henrv VII. William")) == [24]
    # a death in the body is not the clause's
    assert writdate.clause_years(writdate.dating_clause(
        "812. John. Commission and inquisition, as above. He died 8 August,"
        " 4 Henry VII, seised")) == []


# --- the pass -------------------------------------------------------------

def test_a_run_as_above_takes_the_year_its_record_prints(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_root(10), _child(11), _child(12)]).close()
    got = _survey(path)
    assert sorted(got["slugs"]) == ["ipm-11", "ipm-12"]
    cells = {(c["slug"], c["column"]): c["new"] for c in got["cells"]}
    # the regnal year alone: no date is carried
    assert cells == {("ipm-11", "regnal_year"): "20",
                     ("ipm-12", "regnal_year"): "20"}


def test_a_record_lost_between_breaks_the_run(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_root(10), _child(11), _child(13)]).close()
    got = _survey(path)
    assert got["slugs"] == ["ipm-11"]
    assert _classes(got)["ipm-13"] == writdate.AA_NUMBER


def test_the_record_one_less_must_be_the_row_before(tmp_path):
    path = tmp_path / "c.db"
    # no.11 stands after no.12 in the stored order: something was moved
    _db(path, [_root(10), _child(12), _child(11)]).close()
    got = _survey(path)
    assert _classes(got)["ipm-12"] == writdate.AA_NOT_BEFORE
    assert _classes(got)["ipm-11"] == writdate.AA_NOT_BEFORE


def test_a_link_dated_from_its_body_is_walked_past(tmp_path):
    path = tmp_path / "c.db"
    # no.11 says as above and holds a death date the parser took: a link
    dated_link = (11, BOTH + " He died 8 August, 4 Henry VII.", "1489-08-08",
                  4, "8 August, 4 Henry VII", "inferred", None)
    _db(path, [_root(10), dated_link, _child(12)]).close()
    got = _survey(path)
    assert got["slugs"] == ["ipm-12"]
    assert [c["new"] for c in got["cells"]] == ["20"]


def test_a_record_dated_otherwise_than_its_own_clause_is_no_root(tmp_path):
    path = tmp_path / "c.db"
    body = ("Commission wanting ; inquisition taken at Exeter. He died 3 May,"
            " 11 Henry VII.")
    _db(path, [_root(10, clause=body, date="1496-05-03", ry=11,
                     raw="3 May, 11 Henry VII"), _child(11)]).close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_ROOT_CLAUSE


def test_a_root_whose_stored_year_is_not_its_clauses_is_refused(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_root(10, ry=19), _child(11)]).close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_ROOT_CLAUSE


def test_a_root_marked_uncertain_vouches_for_nothing(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_root(10, conf="uncertain"), _child(11)]).close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_ROOT_UNCERTAIN


def test_a_root_whose_year_was_given_from_its_rows_states_none(tmp_path):
    path = tmp_path / "c.db"
    root = (10, ROOT, None, 20, None, "uncertain", 2)
    _db(path, [root, _child(11)]).close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_ROOT_NO_YEAR


def test_a_record_as_above_another_way_stops_the_walk(tmp_path):
    path = tmp_path / "c.db"
    other = (11, "Commission as above ; inquisition 24 November, 20 Henry"
             " VII.", None, None, None, "uncertain", None)
    _db(path, [_root(10), other, _child(12)]).close()
    assert _classes(_survey(path))["ipm-12"] == writdate.AA_OTHER


def test_an_inquisition_as_above_under_two_years_is_left(tmp_path):
    path = tmp_path / "c.db"
    two = _root(10, clause=ROOT_TWO, date="1505-06-01",
                raw="1 June, 20 Henry VII")
    _db(path, [two, _child(11, clause="Inquisition, as above.")]).close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_TWO_YEARS


def test_a_commission_as_above_under_two_years_is_left_too(tmp_path):
    # the corpus dates the record itself by its commission (20) and the book
    # files it by its inquisition (21): which year the run is of is a
    # convention, so the run is left (calendarofinquis03great-01091's)
    path = tmp_path / "c.db"
    two = _root(10, clause=ROOT_TWO, date="1505-06-01",
                raw="1 June, 20 Henry VII")
    _db(path, [two, _child(11), _child(12)]).close()
    got = _survey(path)
    assert got["cells"] == []
    assert _classes(got)["ipm-11"] == writdate.AA_TWO_YEARS


def test_an_inquisition_as_above_under_one_year_is_written(tmp_path):
    path = tmp_path / "c.db"
    root = _root(10, clause="Inquisition, virtute officii, 5 October, 12"
                 " Henry VII. He died", date="1496-10-05", ry=12,
                 raw="5 October, 12 Henry VII")
    _db(path, [root, _child(11, clause="Inquisition, as above.")]).close()
    got = _survey(path)
    assert [(c["slug"], c["new"]) for c in got["cells"]] == [("ipm-11", "12")]


def test_a_commission_as_above_under_an_inquisition_alone_is_left(tmp_path):
    path = tmp_path / "c.db"
    root = _root(10, clause="Inquisition, virtute officii, 5 October, 12"
                 " Henry VII.", date="1496-10-05", ry=12,
                 raw="5 October, 12 Henry VII")
    _db(path, [root, _child(11, clause="Inquisition, as above."),
               _child(12)]).close()
    assert _classes(_survey(path))["ipm-12"] == writdate.AA_NO_COMMISSION


def test_a_row_given_the_rows_either_sides_year_is_asked_and_unmarked(
        tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_root(10), _child(11, mark=2, ry=19)]).close()
    cells = {(c["slug"], c["column"]): c["new"]
             for c in _survey(path)["cells"]}
    assert cells == {("ipm-11", "regnal_year"): "20",
                     ("ipm-11", "regnal_year_from_date"): ""}


def test_another_kings_volume_is_not_asked(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_root(10), _child(11)], king="edw3").close()
    got = _survey(path)
    assert got["seen"] == 0 and got["cells"] == []


def test_apply_again_and_revert(tmp_path):
    path = tmp_path / "c.db"
    ledger = tmp_path / "as_above.csv"
    _db(path, [_root(10), _child(11), _child(12)]).close()
    assert writdate.main([str(path), "--as-above", "--apply",
                          "--ledger", str(ledger)]) == 0
    assert _year(path, "ipm-11") == (20, None, None)
    assert _year(path, "ipm-12") == (20, None, None)
    rows = list(csv.DictReader(open(ledger)))
    assert {r["status"] for r in rows} == {"acted"}
    assert {r["proposed_by"] for r in rows} == {writdate.AS_ABOVE_PROPOSER}
    before = open(ledger).read()
    assert writdate.main([str(path), "--as-above", "--apply",
                          "--ledger", str(ledger)]) == 0
    assert open(ledger).read() == before
    assert writdate.main([str(path), "--as-above", "--revert",
                          "--ledger", str(ledger)]) == 0
    assert _year(path, "ipm-11") == (None, None, None)


def test_the_writs_own_ledger_is_refused_as_this_ones(tmp_path):
    path = tmp_path / "c.db"
    _db(path, [_root(10), _child(11)]).close()
    other = tmp_path / "writ.csv"
    other.write_text(
        "table,row_id,slug,column,old,new,why,status,proposed_by,"
        "decided_by,note\nentries,1,x,regnal_year,,3,w,acted,"
        f"{writdate.PROPOSER},{writdate.PROPOSER},\n")
    with pytest.raises(RuntimeError):
        writdate.main([str(path), "--as-above", "--apply",
                       "--ledger", str(other)])


def test_the_gate_fails_when_a_written_year_is_gone(tmp_path, monkeypatch):
    from etl import verify
    path = tmp_path / "c.db"
    ledger = tmp_path / "as_above.csv"
    _db(path, [_root(10), _child(11)]).close()
    monkeypatch.setattr(writdate, "AS_ABOVE_LEDGER", str(ledger))
    assert writdate.main([str(path), "--as-above", "--apply"]) == 0
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    ck = verify.Checks()
    verify.check_every_ipm_year_as_above_is_still_held(conn, ck)
    assert [r[0] for r in ck.results] == [verify.PASS]
    conn.execute("UPDATE entries SET regnal_year = NULL WHERE slug = 'ipm-11'")
    ck = verify.Checks()
    verify.check_every_ipm_year_as_above_is_still_held(conn, ck)
    assert [r[0] for r in ck.results] == [verify.FAIL]


# --- the independent review of 2026-12-15 ------------------------------------

def test_a_year_of_the_clause_the_text_misread_refuses_the_record(tmp_path):
    # calendarofinquis03great no.47: "inquisition 3 November, 2i Henry VII"
    # (21 on its scan): read as one year, its run took the commission's 20
    assert writdate.clause_years(writdate.dating_clause(
        "47. Richard. Commission of concealments, 26 February, 20 Henry VII ;"
        " inquisition 3 November, 2i Henry VII. Cornwall.")) == [20]
    path = tmp_path / "c.db"
    root = _root(10, clause="Commission of concealments, 26 February, 20"
                 " Henry VII ; inquisition 3 November, 2i Henry VII.",
                 date="1505-02-26", raw="26 February, 20 Henry VII")
    _db(path, [root, _child(11)]).close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_ROOT_UNREAD


def test_a_capital_l_in_the_kings_numeral_is_read():
    assert writdate.clause_years(writdate.dating_clause(
        "5. John. Commission 24 March, 19 Henry VIL ; inquisition 25"
        " November, 20 Henry VII. He")) == [19, 20]


def test_a_number_held_twice_breaks_the_run(tmp_path):
    path = tmp_path / "c.db"
    conn = _db(path, [_root(9), _root(10), _child(11)])
    # a second row read under no.10, earlier in the volume
    conn.execute("UPDATE entries SET source_ref = 'testvol no.10 p.9'"
                 " WHERE slug = 'ipm-9'")
    conn.commit()
    conn.close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_NUMBER


def test_a_root_dated_by_body_words_its_clause_also_prints_is_refused(
        tmp_path):
    # the clause prints 20 first and the row states 20, but its stored date
    # text is a death in the body, so the record is not dated by its clause
    path = tmp_path / "c.db"
    _db(path, [_root(10, raw="3 May, 20 Henry VII"), _child(11)]).close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_ROOT_CLAUSE


def test_a_commission_as_above_directly_under_an_inquisition_alone(tmp_path):
    path = tmp_path / "c.db"
    root = _root(10, clause="Inquisition, virtute officii, 5 October, 12"
                 " Henry VII.", date="1496-10-05", ry=12,
                 raw="5 October, 12 Henry VII")
    _db(path, [root, _child(11)]).close()
    assert _classes(_survey(path))["ipm-11"] == writdate.AA_NO_COMMISSION


def test_a_row_filed_under_another_king_than_its_volume_is_not_asked(
        tmp_path):
    path = tmp_path / "c.db"
    conn = _db(path, [_root(10), _child(11)])
    conn.execute("INSERT INTO monarchs VALUES (2, 'edw4')")
    conn.execute("UPDATE entries SET monarch_id = 2 WHERE slug = 'ipm-11'")
    conn.commit()
    conn.close()
    got = _survey(path)
    assert got["seen"] == 0 and got["cells"] == []


def test_a_row_with_a_date_or_a_stated_year_is_not_asked(tmp_path):
    path = tmp_path / "c.db"
    dated = (11, BOTH, "1505-03-01", None, "1 March", "inferred", None)
    stated = (12, BOTH, None, 19, None, "uncertain", None)
    _db(path, [_root(10), dated, stated]).close()
    got = _survey(path)
    assert got["seen"] == 0 and got["cells"] == []


def test_as_above_in_the_body_or_after_a_dated_commission_is_no_link():
    k = writdate.as_above_kind
    # a commission dated, then "inquisition, as above": in part only
    assert k("9. John. Commission 3 May, 20 Henry VII ; inquisition, as"
             " above. He died") == "other"
    # "as above" past the clause's own sentence is the body's
    assert k("9. John. Inquisition, virtute officii, 5 October, 12 Henry VII."
             " The manor held as above.") is None
