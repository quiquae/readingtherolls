"""The Inquisitions Miscellaneous dateline read again on the Tesseract reading
of the same record (`etl.inqmiscdate --second-reading`): only where the two
readings are one dateline a glyph apart, and only by the pass's own rule."""
import sqlite3

import pytest

from etl import inqmiscdate as Q
from etl import refile, verify
from etl.aalt.ocr_tesseract import tsv_path

# vol. I no. 1428 as the djvu text holds it (16 read as 10) and as Tesseract
# reads it, the editors' [1288.] in both (read on the scan, 2026-12-05)
STORED = ("1428. Writ to the sheriff of Oxford to enquire whether a garden in"
          " Cudelinton is the right of the said Idonia. Witness, Edmund, earl"
          " of Cornwall. Westminster. 23 June 10 Edward 1. [1288.]"
          " Inquisition taken at Cudelinton.")
AGAIN = ("1428. Writ to the sheriff of Oxford to enquire whether a garden in\n"
         "Cudelinton is the right of the said Idonia. Witness, Edmund, earl\n"
         "of Cornwall. Westminster. 23 June 16 Edward I. [1288.]\n"
         "Inquisition taken at Cudelinton.\n"
         "1429. Writ to Robert de Tybetot, justice of West Wales. 5 May 16\n"
         "Edward I. [1288.]\n")
IDENT = "calendarofinquis01lond"


def _row(text=STORED, ref=f"{IDENT} no.1428"):
    return {"entry_text": text, "source_ref": ref}


def _lines(text):
    return Q._lines(Q._window(text))[0]


def test_the_stored_dateline_alone_gives_no_reading():
    # the premise: the first reading leaves the row, 10 Edward I being 1282
    assert Q.dateline(STORED) == (Q.NONE, None)


def test_a_regnal_number_misread_in_one_glyph_is_read_again():
    cls, r = Q.read_again(_row(), {IDENT: AGAIN}.get)
    assert cls == Q.WRITTEN_AGAIN
    assert (r["reign"], r["regnal_year"], r["entry_date"]) == (
        "edw1", 16, "1288-06-23")
    assert r["raw_date_text"] == "23 June 16 Edward I."
    assert r["stored"] == "23 June 10 Edward 1. [1288.]"
    assert r["record"] == f"{IDENT} no.1428"


def test_an_editors_year_misread_in_one_glyph_is_read_again():
    # no. 348: the djvu text reads [1208.] where the scan prints [1268.]
    stored = ("348. Writ to the sheriff of Cambridge to extend the lands of"
              " John son of William de Stowe. Westminster. 9 April 52 Henry"
              " III. [1208.] Extent at Stowe.")
    again = ("348. Writ to the sheriff of Cambridge to extend the lands of John\n"
             "son of William de Stowe. Westminster. 9 April 52 Henry III. [1268.]\n"
             "Extent at Stowe.\n349. Writ to the escheator.\n")
    assert Q.dateline(stored) == (Q.NONE, None)
    cls, r = Q.read_again(_row(stored, f"{IDENT} no.348"), {IDENT: again}.get)
    assert cls == Q.WRITTEN_AGAIN
    assert (r["reign"], r["regnal_year"], r["entry_date"]) == (
        "hen3", 52, "1268-04-09")


@pytest.mark.parametrize("again_line, ok", [
    ("23 June 16 Edward I. [1288.]", True),     # the regnal number, one glyph
    ("23 June 10 Edward I. [1282.]", True),     # the editors' year, one glyph
    ("23 June 26 Edward I. [1288.]", False),    # two glyphs of one number
    ("23 June 16 Edward I. [1298.]", False),    # a glyph of each number
    ("24 June 16 Edward I. [1288.]", False),    # another day
    ("23 July 16 Edward I. [1288.]", False),    # another month
    ("23 June 16 Henry I. [1288.]", False),     # another king
    ("23 June 10 Edward I. [1288.]", False),    # no glyph apart: no misread
    ("23 June 6 Edward I. [1288.]", False),     # a glyph fewer, not another
])
def test_the_two_datelines_must_be_one_misread_in_one_glyph(again_line, ok):
    stored = _lines("Writ. 23 June 10 Edward 1. [1288.] Inquisition.")
    again = Q._lines(Q._window(f"Writ. {again_line} Inquisition."))
    assert bool(again) or not ok
    if again:
        assert Q.one_misreading(stored, again[0]) is ok


def test_a_split_or_lettered_regnal_number_is_compared_as_its_digits():
    stored = _lines("Writ. 23 June IO Edward 1. [1288.] Inquisition.")
    again = _lines("Writ. 23 June 1 6 Edward I. [1288.] Inquisition.")
    assert Q.one_misreading(stored, again)


def test_only_a_row_no_reading_gives_the_editors_year_is_read_again(tmp_path):
    # a row the first reading leaves for another reason stays as it is,
    # whatever the second reading would say: two datelines in its opening
    two = STORED.replace(" Inquisition taken", " Writ. 1 June 16 Edward I."
                         " [1288.] Inquisition taken")
    assert Q.dateline(two)[0] == Q.TWO_LINES
    conn = _corpus(tmp_path / "c.db", [
        ("a", 1, "1427. Writ.", f"{IDENT} no.1427", "1288-01-10", 16, "edw1"),
        ("x", 2, two, f"{IDENT} no.1428", None, None, "hen3"),
        ("b", 3, "1431. Writ.", f"{IDENT} no.1431", "1288-11-01", 16, "edw1")])
    got = Q.survey(conn, {IDENT: AGAIN}.get)
    assert got["classes"] == {Q.TWO_LINES: 1} and got["cells"] == []


def test_an_index_line_with_the_same_number_is_not_the_record():
    index = ("1428. Kingston, Robert de, 1203, 1301.\n"
             "1429. Kinnersley, 88.\n")
    own = Q.opening(STORED)
    assert Q.record_again(index + "\n\n" + AGAIN, 1428, own).startswith(
        "1428. Writ to the sheriff of Oxford")
    assert Q.record_again(index, 1428, own) is None


def test_the_record_runs_to_the_next_heading():
    got = Q.record_again(AGAIN, 1428, Q.opening(STORED))
    assert "1429." not in got and got.rstrip().endswith("taken at Cudelinton.")


def test_two_lines_headed_by_the_record_and_its_opening_are_no_record():
    assert Q.record_again(AGAIN + "\n" + AGAIN, 1428, Q.opening(STORED)) is None


def test_an_opening_must_agree_closely_not_in_a_word_or_two():
    own = Q.opening(STORED)
    other = AGAIN.replace("Writ to the sheriff of Oxford to enquire",
                          "Commission to Master Robert de Ayleston, to")
    assert Q.record_again(other, 1428, own) is None
    # an OCR letter or two apart is the same opening
    near = AGAIN.replace("sheriff of Oxford", "sherif of Oxf0rd")
    assert Q.record_again(near, 1428, own) is not None
    # a formula shared and the rest another's (0.725 of the letters) is not
    touching = AGAIN.replace("to enquire whether a garden in",
                             "touching a garden in")
    assert Q.record_again(touching, 1428, own) is None


@pytest.mark.parametrize("row, texts, cls", [
    (_row(ref=None), {IDENT: AGAIN}, Q.AGAIN_NO_REF),
    (_row(ref="calendarofinquis01lond 1428"), {IDENT: AGAIN}, Q.AGAIN_NO_REF),
    (_row(), {}, Q.AGAIN_UNSEEN),
    (_row(ref=f"{IDENT} no.1427"), {IDENT: AGAIN}, Q.AGAIN_NOT_FOUND),
    (_row(), {IDENT: AGAIN.replace("[1288.]\nInq", "[1290.]\nInq")},
     Q.SECOND + Q.NONE),
    (_row(), {IDENT: AGAIN.replace("16 Edward I. [1288.]\nInq",
                                   "16 Edward I. By the king.\nInq")},
     Q.SECOND + Q.NO_DATELINE),
    (_row(), {IDENT: AGAIN.replace("23 June 16", "24 June 16")},
     Q.AGAIN_OTHER_LINE),
])
def test_each_refusal_of_the_second_reading_is_its_own(row, texts, cls):
    assert Q.read_again(row, texts.get) == (cls, None)


def _corpus(path, rows):
    """rows: (slug, order, text, ref, date, regnal, king)."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          volume_id INTEGER, monarch_id INTEGER, roll_type_id INTEGER,
          entry_order INTEGER, entry_text TEXT, source_ref TEXT,
          entry_date TEXT, year INTEGER, month INTEGER,
          regnal_year INTEGER, raw_date_text TEXT, date_confidence TEXT);
        INSERT INTO monarchs VALUES (1, 'hen3'), (2, 'edw1'), (3, 'edw2');
        INSERT INTO roll_types VALUES (1, 'inq-misc');
    """)
    kings = {"hen3": 1, "edw1": 2, "edw2": 3}
    for slug, order, text, ref, date, regnal, king in rows:
        conn.execute(
            "INSERT INTO entries (slug, volume_id, monarch_id, roll_type_id,"
            " entry_order, entry_text, source_ref, entry_date, year,"
            " regnal_year, date_confidence) VALUES (?,1,?,1,?,?,?,?,?,?,?)",
            (slug, kings[king], order, text, ref, date,
             int(date[:4]) if date else None, regnal,
             "inferred" if date else "uncertain"))
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _volume(path, before="1288-01-10", after="1288-11-01"):
    return _corpus(path, [
        ("a", 1, "1427. Writ.", f"{IDENT} no.1427", before, 16, "edw1"),
        ("x", 2, STORED, f"{IDENT} no.1428", None, None, "hen3"),
        ("b", 3, "1431. Writ.", f"{IDENT} no.1431", after, 16, "edw1")])


def test_the_default_survey_never_reads_again(tmp_path):
    got = Q.survey(_volume(tmp_path / "c.db"))
    assert got["classes"] == {Q.NONE: 1} and got["cells"] == []
    assert got["keep"] == frozenset()


def test_the_second_reading_writes_the_row_and_reverts(tmp_path):
    conn = _volume(tmp_path / "c.db")
    got = Q.survey(conn, {IDENT: AGAIN}.get)
    assert got["classes"] == {Q.WRITTEN_AGAIN: 1} and got["slugs"] == ["x"]
    cols = {c["column"]: c["new"] for c in got["cells"]}
    assert cols == {"entry_date": "1288-06-23", "year": "1288", "month": "6",
                    "regnal_year": "16", "raw_date_text": "23 June 16 Edward I.",
                    "date_confidence": "inferred", "monarch_id": "2"}
    why = got["cells"][0]["why"]
    assert "read again on the Tesseract reading" in why
    assert "'23 June 10 Edward 1. [1288.]'" in why
    ledger = tmp_path / "l.csv"
    assert Q.apply(conn, got, str(ledger)) == 7
    assert tuple(conn.execute(
        "SELECT entry_date, regnal_year, monarch_id FROM entries"
        " WHERE slug = 'x'").fetchone()) == ("1288-06-23", 16, 2)
    assert Q.survey(conn, {IDENT: AGAIN}.get)["cells"] == []
    n, _left = Q.revert(conn, str(ledger))
    assert n == 7
    assert tuple(conn.execute(
        "SELECT entry_date, regnal_year, monarch_id FROM entries"
        " WHERE slug = 'x'").fetchone()) == (None, None, 1)


def test_the_second_readings_year_must_keep_the_books_order(tmp_path):
    conn = _volume(tmp_path / "c.db", before="1300-01-10", after="1301-01-10")
    got = Q.survey(conn, {IDENT: AGAIN}.get)
    assert got["classes"] == {Q.SECOND + Q.OUT_OF_ORDER: 1}
    assert got["cells"] == []


def test_a_row_the_cache_cannot_judge_is_kept_not_withdrawn(tmp_path):
    conn = _volume(tmp_path / "c.db")
    ledger = tmp_path / "l.csv"
    got = Q.survey(conn, {IDENT: AGAIN}.get)
    refile.write_cells(conn, got["cells"], str(ledger), write=False,
                       owner=Q.PROPOSER)
    unseen = Q.survey(conn, {}.get)
    assert unseen["classes"] == {Q.AGAIN_UNSEEN: 1}
    assert unseen["keep"] == frozenset({"x"})
    Q.apply(conn, unseen, str(ledger))
    assert {r["status"] for r in refile.read_day_ledger(str(ledger))} == {
        "proposed"}


def test_the_tesseract_text_is_read_back_from_the_cache(tmp_path):
    head = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft"
            "\ttop\twidth\theight\tconf\ttext")
    words = [("1428.", 1), ("Writ", 1), ("23", 2), ("June", 2)]
    rows = [head] + [f"5\t1\t1\t1\t{ln}\t{i}\t{10 * i}\t{20 * ln}\t9\t9\t95\t{w}"
                     for i, (w, ln) in enumerate(words, 1)]
    open(tsv_path(IDENT, 0, str(tmp_path)), "w").write("\n".join(rows) + "\n")
    assert Q.tesseract_text(IDENT, str(tmp_path)) == "1428. Writ\n23 June"
    assert Q.tesseract_text("nothing", str(tmp_path)) is None


def test_the_command_refuses_what_it_cannot_judge(tmp_path, monkeypatch):
    db = tmp_path / "c.db"
    _volume(db).close()
    ledger = tmp_path / "l.csv"
    monkeypatch.setattr(Q, "LEDGER", str(ledger))
    assert Q.main([str(db), "--cache", str(tmp_path)]) == 2
    assert Q.main([str(db), "--second-reading", "--revert"]) == 2
    assert Q.main([str(db), "--second-reading", "--cache", str(tmp_path),
                   "--apply", "--ledger", str(ledger)]) == 2
    assert not ledger.exists()


@pytest.mark.parametrize("numeral, cls", [
    ("Edward II.", Q.AGAIN_OTHER_LINE),   # another king: two glyphs apart
    ("Edward III.", Q.AGAIN_OTHER_LINE),
    ("Edward?", Q.WRITTEN_AGAIN),         # no numeral printed: any Edward
    ("Edward 1.", Q.WRITTEN_AGAIN),       # the stored row's own reading
])
def test_the_kings_numeral_must_be_one_the_stored_one_can_be(numeral, cls):
    # an independent review's probe (2026-12-05): "10 Edward II." read
    # again as "16 Edward I." passed on the house name alone
    stored = STORED.replace("Edward 1.", numeral)
    assert Q.dateline(stored)[0] == Q.NONE
    assert Q.read_again(_row(stored), {IDENT: AGAIN}.get)[0] == cls


def test_a_dateline_that_opens_a_line_is_no_heading():
    # vol. I no. 1025: the Tesseract text opens a line with "7 February",
    # and only a heading's stop tells a record number from a day
    stored = ("1025. Writ to Thomas de Normanvyll, the king's steward."
              " Merleberge. 7 February 4 Edward I. [1270.] Inquisition before"
              " the king's bailiff.")
    again = ("1025. Writ to Thomas de Normanvyll, the king's steward."
             " Merleberge.\n7 February 4 Edward I. [1276.]\nInquisition before"
             " the king's bailiff.\n1026. Writ to the sheriff of Kent.\n")
    assert Q.dateline(stored) == (Q.NONE, None)
    cls, r = Q.read_again(_row(stored, f"{IDENT} no.1025"), {IDENT: again}.get)
    assert cls == Q.WRITTEN_AGAIN and r["entry_date"] == "1276-02-07"


def test_the_gates_remedy_names_the_second_reading(tmp_path, monkeypatch):
    # a rebuild leaves a row the second reading dated undated again, and
    # --apply alone proposes nothing for it (the review's finding)
    conn = _volume(tmp_path / "c.db")
    ledger = tmp_path / "l.csv"
    assert Q.apply(conn, Q.survey(conn, {IDENT: AGAIN}.get), str(ledger)) == 7
    conn.execute("UPDATE entries SET entry_date = NULL, year = NULL,"
                 " month = NULL, regnal_year = NULL, raw_date_text = NULL,"
                 " date_confidence = 'uncertain', monarch_id = 1"
                 " WHERE slug = 'x'")
    conn.commit()
    monkeypatch.setattr(Q, "LEDGER", str(ledger))
    assert Q.survey(conn)["cells"] == []         # --apply alone: nothing
    ck = verify.Checks()
    verify.check_every_inq_misc_dateline_read_is_still_held(conn, ck)
    assert ck.failed
    (status, _name, msg), = ck.results
    # the witnesses (2026-12-06) judge what the second reading leaves, so
    # the remedy names both
    assert status == "FAIL" and "--second-reading --witnesses --apply" in msg


# vol. II no. 569 (leaf 160, read on its crop 2026-12-06): the page prints
# "8 August 16 Edward II. [1322.]"; the djvu text has 10 for 16, and the
# Tesseract reading reads 16 but ends its line "[1322." with the close lost.
STORED_569 = ("569. Commission to Adam de Hoperton and Thomas DeyviU. Felton."
              " 8 August 10 Edward II. [1322.] Writ of venire facias in"
              " pursuance to the sheriff of York.")
AGAIN_569 = ("568. Writ to the escheator beyond Trent.\n"
             "569. Commission to Adam de Hoperton and Thomas Deyvill. Felton.\n"
             "8 August 16 Edward IT. [1322.\n"
             "Writ of venire facias in pursuance to the sheriff of York.\n"
             "570. Petition to the king and council from Robert Power.\n")
IDENT_2 = "calendarofinqu02grea"


def test_a_bracket_whose_close_the_line_end_lost_is_read_again():
    row = _row(STORED_569, f"{IDENT_2} no.569")
    assert Q.dateline(STORED_569) == (Q.NONE, None)
    cls, r = Q.read_again(row, {IDENT_2: AGAIN_569}.get)
    assert cls == Q.WRITTEN_AGAIN
    assert (r["reign"], r["regnal_year"], r["entry_date"], r["bracket"]) == (
        "edw2", 16, "1322-08-08", 1322)
    assert r["stored"] == "8 August 10 Edward II. [1322.]"


def test_the_lenient_bracket_is_the_second_readings_alone():
    # the text the entries were read from keeps its own rule: an unclosed
    # bracket there gives no dateline, as on main
    unclosed = STORED_569.replace("[1322.] Writ", "[1322. Writ")
    assert Q.dateline(unclosed)[0] == Q.NO_DATELINE
    assert Q.dateline(unclosed, Q._AGAIN_BRACKET_RE)[0] == Q.NONE


@pytest.mark.parametrize("bracket, read", [
    ("[1322.]", True),       # closed, as printed
    ("[1322]", True),        # closed, the stop lost
    ("[1322.\n", True),      # the close lost after the year's stop, at a line end
    ("[1322. ", True),       # the same, the line's words run on after a space
    ("[1322\n", False),      # neither the close nor the stop
    ("[13224.\n", False),    # five figures: no year
    ("[1322,\n", False),     # a comma is no year's stop
    ("[1322.Writ ", False),  # a word glued to the stop: no line ended there
])
def test_the_lenient_bracket_wants_the_close_or_the_years_stop(bracket, read):
    window = Q._window(f"Felton. 8 August 16 Edward II. {bracket}Writ of"
                       " venire facias.")
    assert bool(Q._lines(window, Q._AGAIN_BRACKET_RE)) is read


def test_another_records_heading_misread_to_its_number_is_no_record():
    # the second reading's review's hole (2026-12-05): record 1428's own
    # heading misread, and record 1431's misread "1428." with the same
    # opening. Its neighbours are 1430 and 1432, not 1427 and 1429.
    other = ("1430. Writ to the escheator.\n"
             + AGAIN.split("1429.")[0]
             + "1432. Writ to Robert de Tybetot, justice of West Wales.\n")
    assert Q.record_again(other, 1428, Q.opening(STORED)) is not None
    assert Q.read_again(_row(), {IDENT: other}.get) == (Q.AGAIN_NEIGHBOURS, None)


@pytest.mark.parametrize("before, after, ok", [
    ("1427. Writ to the escheator.\n", "1429. Writ.\n", True),
    ("", "1429. Writ.\n", True),          # the volume's first record
    ("1427. Writ to the escheator.\n", "", True),   # its last
    ("", "", True),
    ("1426. Writ to the escheator.\n", "1429. Writ.\n", False),
    ("1427. Writ to the escheator.\n", "1430. Writ.\n", False),
    ("1429. Writ to the escheator.\n", "1427. Writ.\n", False),  # reversed
    ("1845. Writ to the escheator.\n", "1429. Writ.\n", False),  # a misread neighbour
    # the NEAREST heading either side, not the volume's first or last (the
    # review of 2026-12-06: both of those mutations passed every fixture of
    # one heading a side, and refused all 27 rows on the corpus)
    ("1426. Writ.\n1427. Writ to the escheator.\n",
     "1429. Writ.\n1430. Writ.\n", True),
    ("1427. Writ.\n1426. Writ to the escheator.\n", "1429. Writ.\n", False),
    ("1427. Writ to the escheator.\n", "1430. Writ.\n1429. Writ.\n", False),
    # the editors' year alone on its line, both brackets lost, is no heading
    # (it is one to the rule that bounds a record, whose space runs on)
    ("1427. Writ to the escheator.\n", "1317.\nBe hicition.\n1429. Writ.\n",
     True),
])
def test_the_headings_either_side_are_the_record_numbers_either_side(
        before, after, ok):
    body = ("1428. Writ to the sheriff of Oxford to enquire whether a garden.\n"
            "23 June 16 Edward I. [1288.]\n")
    text = before + body + after
    start = Q.heading_at(text, 1428, Q.opening(STORED))
    assert start == len(before)
    assert Q.heads_either_side(text, start, 1428) is ok


def test_a_heading_the_neighbours_refuse_is_its_own_class_in_the_survey(
        tmp_path):
    other = ("1430. Writ to the escheator.\n"
             + AGAIN.split("1429.")[0]
             + "1432. Writ to Robert de Tybetot, justice of West Wales.\n")
    got = Q.survey(_volume(tmp_path / "c.db"), {IDENT: other}.get)
    assert got["classes"] == {Q.AGAIN_NEIGHBOURS: 1} and got["cells"] == []
