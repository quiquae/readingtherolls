"""The Inquisitions Miscellaneous dateline a scan misread, read against the
editors' year beside it (`etl.inqmiscdate`)."""
from etl import inqmiscdate as Q


def _read(text):
    return Q.dateline(text)


def test_a_kings_numeral_read_as_digits_is_read_by_the_editors_year():
    cls, r = _read("19. Writ to the sheriffs of London. Eltham. 18 February 1"
                   " Edward 11. [1308.] Inquisition : — Friday after St.")
    assert cls == Q.WRITTEN
    assert (r["reign"], r["regnal_year"], r["entry_date"]) == (
        "edw2", 1, "1308-02-18")
    assert r["raw_date_text"] == "18 February 1 Edward 11."


def test_a_regnal_number_read_as_letters_or_split_is_one_number():
    cls, r = _read("1524. Writ to the sheriff of Buckingham. Norhampton. 23"
                   " August IS Edward 1. [1290.] Inquisition in the full county.")
    assert cls == Q.WRITTEN and (r["reign"], r["regnal_year"]) == ("edw1", 18)
    cls, r = _read("573. Writ to the sheriff of Gloucester. York. 24 November"
                   " 1 6 Edward II. [1322.] Inquisition : — Gloucester.")
    assert cls == Q.WRITTEN and (r["reign"], r["regnal_year"]) == ("edw2", 16)
    assert r["entry_date"] == "1322-11-24"


def test_a_numeral_the_scan_dropped_is_named_by_the_year_alone():
    cls, r = _read("678. Commission to Henry de Cobeham. 26 May 17 Edward?"
                   " [1324.] Inquisition.")
    assert cls == Q.WRITTEN and r["reign"] == "edw2"


def test_a_bracket_that_no_reading_gives_leaves_the_row():
    # the parser's own case: 38 Edward III is 1364, and 1254 is 38 HENRY III
    cls, r = _read("205. Writ to Gilbert Talebot. 2 May 38 Edward III. [1254.]"
                   " Inquisition.")
    assert (cls, r) == (Q.NONE, None)


def test_no_bracket_is_no_dateline():
    cls, r = _read("19. Writ to the sheriffs of London. Eltham. 18 February 1"
                   " Edward 11. Inquisition : — Friday after St. Matthias.")
    assert (cls, r) == (Q.NO_DATELINE, None)


def test_two_datelines_leave_the_row():
    cls, _ = _read("402. Writ to Richard. 8 October 14 Edward II. [1320.]"
                   " Inquisition. Another writ. 1 June 14 Edward II. [1321.]")
    assert cls == Q.TWO_LINES
    # the same dateline printed twice is one dateline
    cls, r = _read("143. Writ. 3 July 36 Henry III. [1252.] Inquisition."
                   " Writ. 3 July 36 Henry III. [1252.] Inquisition.")
    assert cls == Q.WRITTEN and r["entry_date"] == "1252-07-03"


def test_a_record_run_into_the_row_is_not_its_dateline():
    # row 1315 holds record 1316 too; its own dateline the scan misread
    cls, r = _read("1315. Writ to the sheriff of Northumberland. Bere. 3"
                   " November 12 EdAvard I. [1284.] Inquisition. 1316 Writ to"
                   " Reynold de Grey. Karnarvan. 21 October 12 Edward I."
                   " [1284.] Inquisition.")
    assert (cls, r) == (Q.NOT_FIRST, None)


def test_a_numeral_of_no_one_stroke_a_glyph_reads_nothing():
    assert Q.numeral_readings("IV") == set()
    assert Q.numeral_readings("1111") == set()
    assert Q.numeral_readings("11") == {2} and Q.numeral_readings("TI") == {2}
    assert Q.numeral_readings(None) == {1, 2, 3}
    assert Q.regnal_readings("1 6") == {16} and Q.regnal_readings("IS") == {18}
    assert Q.regnal_readings("Xy") == set() and Q.regnal_readings("00") == set()


def test_the_king_must_be_one_its_volume_holds_and_its_year_in_order():
    row = {"entry_order": 10}
    reading = {"reign": "edw2", "year": 1310}
    dated = [(5, 1309, "edw2"), (15, 1311, "edw2")]
    assert Q.judge(row, reading, dated) is None
    assert Q.judge(row, {"reign": "edw3", "year": 1310}, dated) == Q.OTHER_KING
    assert Q.judge(row, {"reign": "edw2", "year": 1313}, dated) == Q.OUT_OF_ORDER
    assert Q.judge(row, {"reign": "edw2", "year": 1312}, dated) is None
    assert Q.judge(row, reading, dated[:1]) == Q.NO_NEIGHBOURS
    assert Q.judge(row, reading, dated[1:]) == Q.NO_NEIGHBOURS


def test_an_editors_year_before_the_dateline_leaves_the_row():
    # vol. II no. 1152: a first commission whose month the scan broke
    cls, r = _read("1152. Two petitions of the prior of Wirkesop. Commission"
                   " to William de Denum. Westminster. 8 JFebruary 1 Edward II."
                   " [1303.] By petition of the Council. Commission to Robert"
                   " de Pirpount. Westminster. 16 December 4 Edward III."
                   " [1330.] By petition of the Council.")
    assert (cls, r) == (Q.NOT_FIRST, None)


def test_the_editors_year_must_be_exactly_the_readings():
    # 13 Edward II is 8 July 1319 to 7 July 1320: June is 1320, never 1321
    cls, r = _read("402. Writ to Richard de Rodeney. Thunderle. 10 June 13"
                   " Edward 11. [1321.] Inquisition : — Canterbury.")
    assert (cls, r) == (Q.NONE, None)
    cls, r = _read("402. Writ to Richard de Rodeney. Thunderle. 10 June 13"
                   " Edward 11. [1320.] Inquisition : — Canterbury.")
    assert cls == Q.WRITTEN and r["entry_date"] == "1320-06-10"


def test_the_editors_year_must_stand_right_after_the_dateline():
    cls, r = _read("402. Writ to Richard de Rodeney. Thunderle. 10 June 13"
                   " Edward 11. By the king. [1320.] Inquisition.")
    assert (cls, r) == (Q.NO_DATELINE, None)


def test_a_day_the_month_cannot_hold_is_no_date():
    # 31 June is no day; the editors' year cannot make it one
    cls, r = _read("9. Writ. 31 June 13 Edward 11. [1320.] Inquisition.")
    assert (cls, r) == (Q.NONE, None)


def test_a_day_and_month_before_the_dateline_leave_the_row():
    # no editors' year stands before it: the day and month alone refuse it
    cls, r = _read("1315. Writ to the sheriff of Northumberland. Bere. 3"
                   " November 12 EdAvard I. Inquisition. 1316 Writ to Reynold"
                   " de Grey. Karnarvan. 21 October 12 Edward I. [1284.]"
                   " Inquisition.")
    assert (cls, r) == (Q.NOT_FIRST, None)
