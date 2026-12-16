"""A Latin writ whose own witness clause spells its day as a word ("nono die
Marcii") is dated: by the parser (`etl.aalt.parse_latin.clause_word_date`),
and in place for the rows already stored (`etl.latinday`)."""
import csv
import sqlite3

from etl import latinday, verify
from etl.aalt.parse_latin import clause_word_date, parse_text, read_entry

FARNHAM = ("Johannes de Thornhulle habet litteras domini regis patentes de"
           " protectione sine termino. Teste comite, apud Farnham, nono die"
           " Marcii, anno regni domini regis primo.")


# --- the parser ---------------------------------------------------------------

def test_a_day_spelled_in_the_writs_own_clause_is_read():
    got, regnal = read_entry(FARNHAM, "hen3", 1)
    assert got["raw_date_text"] == "nono die Marcii"
    assert got["entry_date"] == "1217-03-09"     # 9 March, 1 Henry III
    assert (got["year"], got["month"], regnal) == (1217, 3, 1)
    assert got["date_confidence"] == "inferred"


def test_a_numeral_date_is_read_as_before():
    got, _ = read_entry("Rex vicecomiti salutem. Teste rege apud Wintoniam,"
                        " xx die Marcii.", "hen3", 1)
    assert (got["raw_date_text"], got["entry_date"]) == ("xx die Marcii",
                                                          "1217-03-20")


def test_a_term_the_writ_recites_before_its_clause_is_no_date():
    # "from the first day of May": a term, before the clause opens
    text = ("Durent littere a primo die Maii usque ad festum Sancti Michaelis."
            " Teste rege apud Westmonasterium.")
    assert clause_word_date(text) is None
    assert read_entry(text, "hen3", 1)[0]["entry_date"] is None


def test_a_writ_with_no_clause_opener_reads_no_word_date():
    # the tail of the writ above: "etc. apud Ware, primo die Julii."
    text = "etc. apud Ware, primo die Julii. De conductu, Robertus habet litteras."
    assert clause_word_date(text) is None


def test_the_clause_read_is_the_last_one_in_the_chunk():
    text = ("Teste rege, apud Oxoniam, secundo die Junii. Rex vicecomiti."
            " Teste rege, apud Bedeford, primo die Julii.")
    assert clause_word_date(text).group(0) == "primo die Julii"


def test_a_parsed_volume_dates_the_word_and_carries_it_ut_supra():
    rows = parse_text(FARNHAM.replace("domini regis", "nostri") + " Abbas habet litteras de proteccione."
                      " Teste ut supra.", reign="hen3")
    assert [r["entry_date"] for r in rows] == ["1217-03-09", "1217-03-09"]
    assert rows[1]["date_carried_from"] == 1


# --- the pass -------------------------------------------------------------------

def _corpus(path, rows):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        INSERT INTO monarchs VALUES (1, 'hen3');
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              title TEXT, language TEXT);
        INSERT INTO volumes VALUES
          (1, 'patent/ia_test', 'Patent Rolls, Henry III (1216–1225)', 'latin'),
          (2, 'close/ia_english', 'Close Rolls (1216–1225)', 'english');
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, volume_id INTEGER,
          monarch_id INTEGER, entry_order INTEGER, entry_text TEXT,
          entry_date TEXT, year INTEGER, month INTEGER, raw_date_text TEXT,
          date_confidence TEXT, regnal_year INTEGER);
    """)
    conn.executemany("INSERT INTO entries VALUES (?,?,?,1,?,?,?,?,?,?,?,?)",
                     rows)
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _dated(i, order, iso, vol=1):
    y, m, d = (int(x) for x in iso.split("-"))
    # the editors' running head over its page, as a stored text keeps it:
    # Henry III's regnal year n runs from 28 October 1215 + n
    n = y - 1216 + (1 if (m, d) >= (10, 28) else 0)
    return (i, f"dated-{i}", vol, order, f"{n} HENRY III. {y}. Teste rege.",
            iso, y, m, "vij die Marcii", "inferred", 1)


def _undated(i, order, text, regnal=1, vol=1):
    return (i, f"undated-{i}", vol, order, text, None, None, None, None,
            "uncertain", regnal)


def test_a_word_day_between_its_neighbours_is_written(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, FARNHAM),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == ["undated-2"]
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"raw_date_text": "nono die Marcii",
                   "entry_date": "1217-03-09", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}


def test_a_carried_regnal_year_its_neighbours_refute_is_left(tmp_path):
    # held under 2 Henry III, the clause's 9 March is 1218: a year from both
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"),
        _undated(2, 2, FARNHAM.replace(", anno regni domini regis primo", ""),
                 regnal=2),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == []
    assert got["classes"][latinday.FAR] == 1


def test_neighbours_a_year_apart_name_no_one_year(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, FARNHAM),
        _dated(3, 3, "1218-03-10")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == []
    assert got["classes"][latinday.FAR] == 1


def test_a_clause_stating_another_regnal_year_is_left(tmp_path):
    text = FARNHAM.replace("primo.", "secundo.")
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, text, regnal=1),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == []
    assert got["classes"][latinday.OTHER_REGNAL] == 1


def test_a_date_outside_its_volumes_years_is_left(tmp_path):
    text = FARNHAM.replace("anno regni domini regis primo",
                           "anno regni domini regis decimo")
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1226-03-07"), _undated(2, 2, text, regnal=10),
        _dated(3, 3, "1226-03-11")])
    got = latinday.survey(conn, printed={})      # the title says 1216-1225
    assert got["slugs"] == []
    assert got["classes"][latinday.OUTSIDE] == 1


def test_no_neighbour_dated_by_its_own_clause_dates_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db", [_undated(2, 2, FARNHAM)])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.ALONE] == 1


def test_a_body_term_and_an_english_volume_are_not_this_passs(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"),
        _undated(2, 2, "Durent a primo die Maii. Teste rege apud Windesor."),
        _undated(4, 4, FARNHAM, vol=2),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == []
    assert got["seen"] == 1                      # the English row is not read
    assert got["classes"][latinday.NO_WORD] == 1


def test_apply_writes_the_ledger_first_and_revert_puts_it_back(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, FARNHAM),
        _dated(3, 3, "1217-03-11")])
    ledger = tmp_path / "latin.csv"
    assert latinday.apply(conn, latinday.survey(conn, printed={})["cells"],
                          str(ledger)) == 5
    rows = list(csv.DictReader(open(ledger)))
    assert {r["status"] for r in rows} == {"acted"}
    r = conn.execute("SELECT * FROM entries WHERE id = 2").fetchone()
    assert (r["entry_date"], r["year"], r["month"], r["raw_date_text"],
            r["date_confidence"]) == ("1217-03-09", 1217, 3,
                                      "nono die Marcii", "inferred")
    assert latinday.survey(conn, printed={})["cells"] == []   # again: none
    n, left = latinday.revert(conn, str(ledger))
    assert n == 5 and not left
    r = conn.execute("SELECT * FROM entries WHERE id = 2").fetchone()
    assert (r["entry_date"], r["year"], r["raw_date_text"],
            r["date_confidence"]) == (None, None, None, "uncertain")


def test_the_gate_fails_until_the_day_is_written(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, FARNHAM),
        _dated(3, 3, "1217-03-11")])
    ck = verify.Checks()
    verify.check_no_latin_word_day_is_left_undated(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    latinday.apply(conn, latinday.survey(conn)["cells"],
                   str(tmp_path / "latin.csv"))
    ck = verify.Checks()
    verify.check_no_latin_word_day_is_left_undated(conn, ck)
    assert ck.results[-1][0] == verify.PASS


def test_a_neighbour_dated_only_by_carrying_ut_supra_is_no_witness(tmp_path):
    carried = [(1, "carried-1", 1, 1, "Teste ut supra.", "1217-03-07", 1217, 3,
                None, "uncertain", 1),
               (3, "carried-3", 1, 3, "Teste ut supra.", "1217-03-11", 1217, 3,
                None, "inferred", 1)]
    conn = _corpus(tmp_path / "c.db", carried + [_undated(2, 2, FARNHAM)])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.ALONE] == 1


def test_a_neighbour_marked_uncertain_is_no_witness(tmp_path):
    # its date text is its own, but a pass has marked the date doubtful
    doubted = [(1, "doubted-1", 1, 1, "Teste rege.", "1217-03-07", 1217, 3,
                "vij die Marcii", "uncertain", 1)]
    conn = _corpus(tmp_path / "c.db", doubted + [_undated(2, 2, FARNHAM)])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.ALONE] == 1


def test_a_numeral_day_is_not_this_passs_to_write(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"),
        _undated(2, 2, "Teste rege apud Farnham, ix die Marcii."),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.NUMERAL] == 1


# --- the review's classes (2026-11-30) ------------------------------------------

def test_a_compound_day_is_not_read_by_its_last_word():
    # "vicesimo octavo" is 28; read by its last word it would be 8
    assert clause_word_date("Teste rege apud Westmonasterium, vicesimo octavo"
                            " die Aprilis.") is None
    assert clause_word_date("Teste rege, apud X, octavo decimo die Maii.") is None
    assert clause_word_date("Teste rege, apud X, octavo die Maii.") is not None


def test_one_neighbour_near_and_one_a_year_away_dates_nothing(tmp_path):
    # the writ after carries the same stale regnal year (`-00511`, `-00512`)
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1218-03-07"), _undated(2, 2, FARNHAM),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.FAR] == 1


def test_a_day_outside_its_neighbours_is_a_month_in_doubt(tmp_path):
    # "primo die Junii" printed between acts of 30 June and 3 July
    text = FARNHAM.replace("nono die Marcii", "primo die Junii")
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-06-30"), _undated(2, 2, text),
        _dated(3, 3, "1217-07-03")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["left"] == {"undated-2": latinday.FAR}


def test_neighbours_both_two_months_away_date_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-01-08"), _undated(2, 2, FARNHAM),
        _dated(3, 3, "1217-05-08")])
    assert latinday.survey(conn, printed={})["slugs"] == []


def test_a_neighbour_only_on_one_side_dates_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, FARNHAM)])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.ALONE] == 1


def test_a_day_the_editors_mark_sic_is_left(tmp_path):
    text = FARNHAM.replace("nono die Marcii,", "nono die Marcii (sic),")
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, text),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.EDITORS_SIC] == 1


def test_a_body_recital_of_another_regnal_year_is_left(tmp_path):
    # read_entry reads the body's "anno regni nostri secundo"; the clause
    # states none, so only the parser's own reading tells it apart
    text = ("Rex concessit quod anno regni nostri secundo habeat. Teste comite,"
            " apud Farnham, nono die Marcii.")
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, text, regnal=1),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.OTHER_REGNAL] == 1


def _identity(conn, pairs):
    conn.execute("CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY,"
                 " stable_id TEXT, form TEXT, is_primary INTEGER,"
                 " fingerprint TEXT)")
    conn.executemany("INSERT INTO entry_identity VALUES (?,?,'pinned',1,'')",
                     pairs)
    conn.commit()


def test_a_writ_whose_other_reading_holds_another_date_is_left(tmp_path):
    twin = (9, "twin-9", 1, 9, "Other reading.", "1221-03-09", 1221, 3,
            "nono die Marcii", "inferred", 5)
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, FARNHAM),
        _dated(3, 3, "1217-03-11"), twin])
    _identity(conn, [(2, "cpr.x2"), (9, "cpr.x2")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["left"] == {
        "undated-2": latinday.TWIN_DIFFERS}


def test_one_writ_scanned_twice_and_given_two_years_is_left(tmp_path):
    # the same page twice in the scan, each copy under its own carried year
    conn = _corpus(tmp_path / "c.db", [
        _dated(1, 1, "1217-03-07"), _undated(2, 2, FARNHAM),
        _dated(3, 3, "1217-03-11"),
        _dated(4, 41, "1218-03-07"),
        _undated(5, 42, FARNHAM.replace(", anno regni domini regis primo", ""),
                 regnal=2),
        _dated(6, 43, "1218-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == []
    assert got["left"] == {"undated-2": latinday.TWIN_DIFFERS,
                           "undated-5": latinday.TWIN_DIFFERS}
