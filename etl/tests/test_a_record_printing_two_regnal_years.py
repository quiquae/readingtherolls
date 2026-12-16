"""An inquisition that prints two regnal years is vouched by either.

A record of the Calendars of Inquisitions Post Mortem is dated by its writ
(`etl.aalt.parse_djvu._parse_pages_ipm`) and printed among the records of the
year its inquisition, proof of age or assignment of dower came back. So
`Writ 10 February, 14 Henry VII ; proof of age, 28 October, 15 Henry VII`
sits among records of 15 Henry VII, a year before them, and is right.

After the writ write of 11 November (PR #220), `etl.sequence --apply` would
have marked two such dates uncertain, because its guard asked only the
regnal year the record is dated by: `ipm-ia_calendarofinquis02grea-00245`
(the proof of age above, beside records of 15) and `-00628` (`Writ 17 June,
17 Henry VII` and `Assignment of dower ... 1 September, 18 Henry VJI`,
between two records of 18). The texts below are theirs, cut short.
"""
import sqlite3

from etl.sequence import flag_out_of_sequence, out_of_sequence

PROOF = ("254. Eleanor one of the daughters and heirs of Robert Roos, knight."
         " Writ 10 February, 14 Henry VII ; proof of age, 28 October, 15 Henry"
         " VII. York. She was born at Bryghton and baptized in the parish"
         " church of Bubwyth the last day of September, 12 Henry VI.")
DOWER = ("676. Margaret late the wife of Edward Trussell, one of the cousins"
         " and heirs of William Burley, Writ 17 June, 17 Henry VII, directing"
         " the escheator to assign her dower of the land, &c. of the said"
         " Edward, which are in the king's hand. Assignment of dower (as"
         " under) 1 September, 18 Henry VJI, viz. a third part of the moiety.")


def _record(year):
    return (f"Writ 26 January, inquisition 29 April, {year} Henry VII."
            " He was seised of the under-mentioned manor.")


def _db(rows, series="ipm"):
    """rows: (entry_date, regnal_year, entry_text), in printed order."""
    c = sqlite3.connect(":memory:")
    c.executescript(
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " roll_type_id INTEGER);"
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " monarch_id INTEGER, entry_order INTEGER, entry_date TEXT,"
        " date_confidence TEXT, regnal_year INTEGER, year INTEGER,"
        " entry_text TEXT);"
        "INSERT INTO roll_types (id, code) VALUES (1, 'ipm'), (2, 'close');"
        "INSERT INTO monarchs (id, short_code) VALUES (12, 'hen7');")
    c.execute("INSERT INTO volumes (id, volume_code, roll_type_id)"
              " VALUES (1, 'ipm/ia_vol2', ?)", (1 if series == "ipm" else 2,))
    for i, (d, ry, text) in enumerate(rows):
        c.execute(
            "INSERT INTO entries (volume_id, monarch_id, entry_order,"
            " entry_date, date_confidence, regnal_year, year, entry_text)"
            " VALUES (1, 12, ?, ?, 'inferred', ?, ?, ?)",
            (i, d, ry, int(d[:4]), text))
    return c


def _between_records_of_15(middle_year, text):
    return _db([("1500-06-25", 15, _record(15)),
                ("1499-02-10", middle_year, text),
                ("1500-07-11", 15, _record(15))])


def test_a_writ_filed_among_its_proof_of_ages_year_is_not_out_of_order():
    """`-00245`: the proof's year is the year it is printed among."""
    assert out_of_sequence(_between_records_of_15(14, PROOF)) == []


def test_a_writ_filed_among_its_assignment_of_dowers_year_is_not_either():
    """`-00628`, with the OCR's `VJI` for the assignment's VII."""
    c = _db([("1503-07-07", 18, _record(18)),
             ("1502-06-17", 17, DOWER),
             ("1503-07-07", 18, _record(18))])
    assert out_of_sequence(c) == []
    assert flag_out_of_sequence(c, apply=True, quiet=True) == 0


def test_the_same_words_in_a_close_roll_vouch_for_nothing():
    """Only an inquisition is dated by one proceeding and filed by another;
    a close roll that recites one is dated by its own writ."""
    c = _db([("1500-06-25", 15, _record(15)),
             ("1499-02-10", 14, PROOF),
             ("1500-07-11", 15, _record(15))], series="close")
    assert [b["date"] for b in out_of_sequence(c)] == ["1499-02-10"]


def test_a_record_printing_only_its_writs_year_is_still_out_of_order():
    text = "Writ 10 February, 14 Henry VII. York. He held nothing."
    assert [b["date"] for b in
            out_of_sequence(_between_records_of_15(14, text))] == ["1499-02-10"]


def test_a_record_must_print_the_year_it_is_dated_by():
    """Stored 13 where the record prints 14 and 15: the date's own year has
    no witness in the text, so the second year vouches for nothing."""
    assert [b["date"] for b in
            out_of_sequence(_between_records_of_15(13, PROOF))] == ["1499-02-10"]


def test_a_death_is_not_a_proceeding():
    """`W7-it, wanting ; inquisition ...` is a real shape: the year after
    `He died` is the finding's, not the inquisition's."""
    text = ("Writ 10 February, 14 Henry VII ; inquisition wanting. He died"
            " 28 October, 15 Henry VII.")
    assert [b["date"] for b in
            out_of_sequence(_between_records_of_15(14, text))] == ["1499-02-10"]


def test_another_kings_year_is_not_the_records():
    """`ROMAN_ORDINALS` stops at vii, so `reign_named` would hand
    `15 Henry VIII` to the filed Henry VII by its fallback."""
    text = ("Writ 10 February, 14 Henry VII ; proof of age, 28 October,"
            " 15 Henry VIII.")
    assert [b["date"] for b in
            out_of_sequence(_between_records_of_15(14, text))] == ["1499-02-10"]


def test_a_day_after_another_day_is_not_the_proceedings():
    """A digit between the proceeding's word and the date is another day's."""
    text = "Writ 10 February, 14 Henry VII, 28 October, 15 Henry VII."
    assert [b["date"] for b in
            out_of_sequence(_between_records_of_15(14, text))] == ["1499-02-10"]


def test_a_second_year_dated_before_the_writ_is_a_misreading():
    """A 3 read as 8 makes a second year out of the first. Of the 45 rows a
    rule without the chronology stopped finding, 8 printed such a pair:
    `ipm-ia_cu31924011387804-00140` reads `8 Edw. I` twice and `3 Edw. I`
    three times, in a volume of 3 Edward I. A return never precedes its writ."""
    c = _db([("1275-11-12", 3, "Writ 12 November, 3 Edward I. Inq. wanting."),
             ("1280-11-06", 8, "Writ 6 November, 8 Edward I. Inq. 10 November,"
                              " 3 Edward I."),
             ("1275-11-20", 3, "Writ 20 November, 3 Edward I. Inq. wanting.")])
    c.execute("INSERT INTO monarchs (id, short_code) VALUES (2, 'edw1')")
    c.execute("UPDATE entries SET monarch_id = 2")
    assert [b["date"] for b in out_of_sequence(c)] == ["1280-11-06"]


def test_a_return_more_than_a_year_after_its_writ_vouches_for_nothing():
    """8 of those 45 print a later year's day more than a year after the
    writ: a late inquisition or a misread writ, and the page cannot say
    which, so the pass judges them as it did."""
    text = ("Writ 9 November, 13 Henry VII ; inquisition 24 January,"
            " 14 Henry VII. York.")
    c = _db([("1499-02-01", 14, _record(14)),
             ("1497-11-09", 13, text),
             ("1499-02-10", 14, _record(14))])
    assert [b["date"] for b in out_of_sequence(c)] == ["1497-11-09"]


def test_the_days_a_record_prints_are_its_proceedings():
    from etl.sequence import proceedings_days
    assert proceedings_days(PROOF, "hen7") == [(14, "1499-02-10"),
                                               (15, "1499-10-28")]
    assert proceedings_days(DOWER, "hen7") == [(17, "1502-06-17"),
                                               (18, "1502-09-01")]
    assert proceedings_days(PROOF, "edw4") == []
    assert proceedings_days(None, "hen7") == []
