"""A Calendarium heading that names the king first gives its rows their year.

Volume III of the Record Commission's Calendarium closes with "Escaet' de
anno Henrici Quarti Undecimo." and three more headings of that shape inside
the rows' own text. `parse_escheat` read "Henrici Quarti" as the year 4,
marked the section suspect, and left 196 rows of the served corpus with no
regnal year, filed under Edward I and cited "Esc. 4" (2026-11-18).
`etl.escheatyears` reads them, by the parser's own rule: a row takes the
last heading before it, and only on a page that prints no heading, because
the scan reads the page's two columns as one (an independent review found
13 Henry IV's proofs of age after the 14 heading in `10623132bsb`).
"""
from __future__ import annotations

import csv
import sqlite3

from etl import escheatyears

TOP = "Escaef de anno Henrici Quarti Undecim."
PAGE = " Calendarium Inquis' post Mortem. 380."     # the running head


def _corpus(path, rows=None):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, volume_id INTEGER,
          roll_type_id INTEGER, monarch_id INTEGER, entry_order INTEGER,
          source_ref TEXT, entry_text TEXT, entry_date TEXT, year INTEGER,
          regnal_year INTEGER, raw_date_text TEXT, date_confidence TEXT,
          is_canonical INTEGER DEFAULT 1, regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (2, 'edw1'), (5, 'ric2'), (6, 'hen4');
        INSERT INTO roll_types VALUES (1, 'ipm');
        INSERT INTO volumes VALUES (1, 'ipm/ia_testvol');
    """)
    dated = ("Anno Decimo Henrici Quarti.", 10, 6, 1408, "inferred",
             "testvol Esc. 10 Henry IV, n. 3")
    left = (None, 2, None, "uncertain")
    # pages: P0 holds the run's heading (row 2), P1 none (rows 3, 4), P2 the
    # 12 heading (row 5), P3 none (rows 7, 8). A row touching P0 or P2 is
    # held; rows 3, 7 and 8 are written.
    rows = rows or [
        (1, "ROBERTUS DE A. Kent'.", *dated),
        (2, "JOH'ES DE B. Essex'." + PAGE, TOP, *left, "testvol Esc. 4, n. 7"),
        (3, "WILL'US C. Kent'.", TOP, *left, "testvol Esc. 4, n. 8"),
        (4, "THOMAS D. Ebor'." + PAGE, TOP, *left, "testvol Esc. 4"),
        (5, "RICARDUS E. Probat' etat'. Escaet' de anno Regis Henrici Quarti"
            " Duodecimo. 4.", TOP, *left, "testvol Esc. 4"),
        (6, "ALICIA F. Probat' etat'." + PAGE, TOP, *left, "testvol Esc. 4"),
        (7, "ISABELLA G. Norf'.", TOP, *left, "testvol Esc. 4"),
        (8, "JOHANNA H. Suff'.", TOP, *left, "testvol Esc. 4, n. 2"),
    ]
    conn.executemany(
        "INSERT INTO entries (id, slug, volume_id, roll_type_id, entry_order,"
        " entry_text, raw_date_text, regnal_year, monarch_id, year,"
        " date_confidence, source_ref)"
        " VALUES (?, 'ipm-' || ?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(i, i, i, *rest) for i, *rest in rows])
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _row(conn, n):
    return conn.execute("SELECT * FROM entries WHERE id = ?", (n,)).fetchone()


def test_a_king_first_heading_is_read_and_a_year_first_one_is_not():
    got = escheatyears.headings_in(TOP)
    assert [(h["reign"], h["regnal"]) for h in got] == [("hen4", 11)]
    assert [(h["reign"], h["regnal"]) for h in escheatyears.headings_in(
        "Escaet' de ano. Regis Henrici Quarti Quartodecimo.")] == [("hen4", 14)]
    # the year first: the parser's own reader takes these, not this pass
    assert escheatyears.headings_in("anno undecimo Regis Ricardi Secundi") == []
    # a death recited inside an entry is no heading
    assert escheatyears.headings_in(
        "JOH'ES qui obiit anno Henrici Quarti Duodecimo") == []


def test_the_year_word_is_read_exactly_or_as_the_one_word_it_begins():
    assert escheatyears.year_word("Tertiodecimo") == 13
    assert escheatyears.year_word("Undecim.") == 11
    assert escheatyears.year_word("Regis") is None
    assert escheatyears.year_word("decim") is None     # too short to stand


def test_a_row_on_a_page_with_no_heading_takes_the_last_heading_before_it(
        tmp_path):
    conn = _corpus(tmp_path / "c.db")
    got = escheatyears.survey(conn)
    new = {(c["slug"], c["column"]): c["new"] for c in got["cells"]}
    assert got["rows"] == 3 and got["on_a_heading_page"] == 4
    assert {s for s, _ in new} == {"ipm-3", "ipm-7", "ipm-8"}
    assert new[("ipm-3", "regnal_year")] == "11"
    assert new[("ipm-7", "regnal_year")] == "12"
    assert new[("ipm-8", "regnal_year")] == "12"
    assert new[("ipm-7", "raw_date_text")] == \
        "anno Regis Henrici Quarti Duodecimo"
    assert ("ipm-3", "raw_date_text") not in new
    assert new[("ipm-3", "monarch_id")] == "6"
    assert new[("ipm-3", "year")] == "1409"
    assert new[("ipm-3", "date_confidence")] == "inferred"
    assert new[("ipm-3", "source_ref")] == "testvol Esc. 11 Henry IV, n. 8"
    assert new[("ipm-7", "source_ref")] == "testvol Esc. 12 Henry IV"


def test_a_row_beside_a_heading_on_its_page_is_held_whatever_its_place(
        tmp_path):
    # row 6 stands after the 12 heading but on its page: the left column's
    # proofs of age of the year before can stand there (10623132bsb-02791)
    conn = _corpus(tmp_path / "c.db")
    got = escheatyears.survey(conn)
    assert not any(c["slug"] in ("ipm-2", "ipm-4", "ipm-5", "ipm-6")
                   for c in got["cells"])


def test_a_lost_running_head_holds_more_never_less(tmp_path):
    rows = [(1, "ROBERTUS DE A. Kent'.", "Anno Decimo Henrici Quarti.", 10,
             6, 1408, "inferred", "testvol Esc. 10 Henry IV")]
    rows += [(n, f"NOMEN {n}.", TOP, None, 2, None, "uncertain",
              "testvol Esc. 4") for n in range(2, 6)]
    conn = _corpus(tmp_path / "c.db", rows)    # no running head at all
    got = escheatyears.survey(conn)
    assert got["cells"] == [] and got["on_a_heading_page"] == 4


def test_a_year_of_two_words_is_their_sum():
    got = escheatyears.headings_in("Escaet' de anno Ricardi Secundi Decimo"
                                   " septimo.")
    assert [(h["reign"], h["regnal"]) for h in got] == [("ric2", 17)]


def test_a_run_the_book_order_does_not_vouch_for_is_refused(tmp_path):
    later = ("Anno Duodecimo Henrici Quarti.", 12, 6, 1410, "inferred",
             "testvol Esc. 12 Henry IV")
    conn = _corpus(tmp_path / "c.db", [
        (1, "ROBERTUS DE A.", *later),
        (2, "JOH'ES DE B.", TOP, None, 2, None, "uncertain", "testvol Esc. 4"),
    ])
    got = escheatyears.survey(conn)
    assert got["cells"] == [] and got["rows"] == 0
    assert "runs forward" in got["refused"][0][3]


def test_a_heading_inside_that_goes_back_refuses_the_run(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        (1, "ROBERTUS DE A.", "Anno Decimo Henrici Quarti.", 10, 6, 1408,
         "inferred", "testvol Esc. 10 Henry IV"),
        (2, "JOH'ES. Escaet' de anno Regis Henrici Quarti Decimo.", TOP,
         None, 2, None, "uncertain", "testvol Esc. 4"),
        (3, "ALICIA D.", TOP, None, 2, None, "uncertain", "testvol Esc. 4"),
    ])
    got = escheatyears.survey(conn)
    assert got["cells"] == []
    assert "after 11 hen4" in got["refused"][0][3]


def test_apply_writes_and_revert_puts_every_original_back(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    ledger = tmp_path / "escheat.csv"
    before = [tuple(r) for r in conn.execute(
        "SELECT * FROM entries ORDER BY id")]
    got = escheatyears.survey(conn)
    assert escheatyears.apply(conn, got["cells"], str(ledger)) == \
        len(got["cells"])
    assert {r["status"] for r in csv.DictReader(open(ledger))} == {"acted"}
    r = _row(conn, 7)
    assert (r["regnal_year"], r["monarch_id"], r["year"]) == (12, 6, 1410)
    assert r["entry_date"] is None              # a regnal year is not a day
    assert r["regnal_year_from_date"] is None   # stated, not counted
    again = escheatyears.survey(conn)
    assert again["cells"] == [] and again["runs"] == []
    n, left = escheatyears.revert(conn, str(ledger))
    assert n == len(got["cells"]) and not left
    assert [tuple(r) for r in conn.execute(
        "SELECT * FROM entries ORDER BY id")] == before


def test_the_gate_fails_when_a_written_year_is_undone(tmp_path, monkeypatch):
    from etl import verify
    conn = _corpus(tmp_path / "c.db")
    ledger = tmp_path / "escheat.csv"
    monkeypatch.setattr(escheatyears, "LEDGER", str(ledger))
    ck = verify.Checks()
    verify.check_every_escheat_year_read_king_first_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.PASS            # no ledger yet
    escheatyears.apply(conn, escheatyears.survey(conn)["cells"], str(ledger))
    verify.check_every_escheat_year_read_king_first_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    assert "all 3 hold" in ck.results[-1][2]
    # a re-ingest of the volume reads the heading as 4 again
    conn.execute("UPDATE entries SET regnal_year = NULL, monarch_id = 2"
                 " WHERE id = 3")
    verify.check_every_escheat_year_read_king_first_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    assert "etl.escheatyears" in ck.results[-1][2]


def test_a_held_row_is_written_by_no_one_and_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(escheatyears, "HELD", {"ipm-3": "the other scan"})
    conn = _corpus(tmp_path / "c.db")
    got = escheatyears.survey(conn)
    assert got["rows"] == 2
    assert not any(c["slug"] == "ipm-3" for c in got["cells"])
    # ipm-3 stands on a page with no heading: only the name holds it
    assert got["held"] == [("ipm-3", "the other scan")]
    new = {(c["slug"], c["column"]): c["new"] for c in got["cells"]}
    assert new[("ipm-7", "regnal_year")] == "12"
    escheatyears.apply(conn, got["cells"], str(tmp_path / "l.csv"))
    again = escheatyears.survey(conn)
    assert again["cells"] == [] and again["refused"] == []
    assert again["held"] == [("ipm-3", "the other scan")]


def test_a_run_holding_a_year_already_is_not_this_pass_s(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET regnal_year = 4 WHERE id = 3")
    got = escheatyears.survey(conn)
    assert got["cells"] == [] and got["refused"] == []


def test_a_heading_inside_naming_another_king_refuses_the_run(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        (1, "ROBERTUS DE A.", "Anno Decimo Henrici Quarti.", 10, 6, 1408,
         "inferred", "testvol Esc. 10 Henry IV"),
        (2, "JOH'ES. Escaet' de anno Regis Ricardi Secundi Duodecimo.", TOP,
         None, 2, None, "uncertain", "testvol Esc. 4"),
        (3, "ALICIA D.", TOP, None, 2, None, "uncertain", "testvol Esc. 4"),
    ])
    got = escheatyears.survey(conn)
    assert got["cells"] == []
    assert "12 ric2 after 11 hen4" in got["refused"][0][3]


def test_a_king_the_book_never_dates_is_refused(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        (1, "ROBERTUS DE A.", "Anno Decimo Ricardi Secundi.", 10, 5, 1386,
         "inferred", "testvol Esc. 10 Richard II"),
        (2, "JOH'ES DE B.", TOP, None, 2, None, "uncertain", "testvol Esc. 4"),
    ])
    got = escheatyears.survey(conn)
    assert got["cells"] == []
    assert "never hold" in got["refused"][0][3]


def test_a_run_followed_by_an_earlier_year_is_refused(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        (1, "ROBERTUS DE A.", "Anno Decimo Henrici Quarti.", 10, 6, 1408,
         "inferred", "testvol Esc. 10 Henry IV"),
        (2, "JOH'ES DE B." + PAGE, TOP, None, 2, None, "uncertain",
         "testvol Esc. 4"),
        (3, "ALICIA D.", TOP, None, 2, None, "uncertain", "testvol Esc. 4"),
        (4, "THOMAS E.", "Anno Nono Henrici Quarti.", 9, 6, 1407, "inferred",
         "testvol Esc. 9 Henry IV"),
    ])
    got = escheatyears.survey(conn)
    assert got["cells"] == []
    assert "dated earlier" in got["refused"][0][3]


def test_rows_held_beside_a_write_stay_held_and_are_not_called_refused(
        tmp_path):
    left = (None, 2, None, "uncertain", "testvol Esc. 4")
    conn = _corpus(tmp_path / "c.db", [
        (1, "ROBERTUS DE A.", "Anno Decimo Henrici Quarti.", 10, 6, 1408,
         "inferred", "testvol Esc. 10 Henry IV"),
        (2, "B." + PAGE, TOP, *left),                      # P0: heading
        (3, "C.", TOP, *left),                             # P1: written 11
        (4, "D." + PAGE, TOP, *left),                      # P1..P2
        (5, "E. Escaet' de anno Regis Henrici Quarti Duodecimo." + PAGE,
         TOP, *left),                                      # P2..P3: heading
        (6, "F.", TOP, *left),                             # P3: written 12
        (7, "G." + PAGE, TOP, *left),                      # P3..P4
        (8, "H. Escaet' de anno Regis Henrici Quarti Tertiodecimo.", TOP,
         *left),                                           # P4: heading
        (9, "I.", TOP, *left),                             # P4
    ])
    got = escheatyears.survey(conn)
    assert {c["slug"] for c in got["cells"]} == {"ipm-3", "ipm-6"}
    escheatyears.apply(conn, got["cells"], str(tmp_path / "l.csv"))
    again = escheatyears.survey(conn)
    assert again["cells"] == [] and again["refused"] == []
    assert again["left_beside_a_write"] == 3              # rows 7, 8, 9
