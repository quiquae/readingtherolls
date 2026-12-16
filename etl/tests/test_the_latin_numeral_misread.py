"""A Latin writ whose own witness clause prints its day as a numeral the
scanner misread ("xzvj die Julii", "yij die Januarii", "xv] die Februarii":
z for x, y for v, ] for the final j) is dated: by the parser where
`etl.aalt.parse_latin.NUMERAL_MISREADINGS` names the form
(`clause_misread_numeral`), and in place for the rows already stored
(`etl.latinday`), by the same guards as every other reading of the pass."""
from etl import latinday
from etl.aalt import parse_latin
from etl.aalt.parse_latin import (NUMERAL_MISREADINGS, clause_misread_numeral,
                                  parse_text, read_entry, roman)
from etl.tests.test_the_latin_day_spelled_as_a_word import (_corpus, _dated,
                                                             _undated)

READING = "Rex vicecomiti salutem. Teste rege apud Hereford, xyj die Augusti."


# --- the parser ---------------------------------------------------------------

def test_a_named_misreading_of_a_numeral_is_read():
    got, _ = read_entry(READING, "hen3", 19)
    assert got["raw_date_text"] == "xyj die Augusti"      # as the scan reads
    assert got["entry_date"] == "1235-08-16"              # 16 August, 19 Hen III
    assert (got["year"], got["month"]) == (1235, 8)
    assert got["date_confidence"] == "inferred"


def test_each_of_the_three_misreadings_is_read():
    for text, iso in (("Teste rege apud Wudestok, yij die Januarii.",
                       "1235-01-07"),               # y for v
                      ("Teste rege, apud Heoham, xzvj die Julii.",
                       "1235-07-26"),               # z for x
                      ("Teste rege, apud Windlesor, XV] die Februarii.",
                       "1235-02-16"),               # ] for the final j
                      ("Teste rege apud Wodestok' ii]. die Maii.",
                       "1235-05-03")):              # ] after a stop
        assert read_entry(text, "hen3", 19)[0]["entry_date"] == iso, text


def test_a_final_y_is_not_named():
    # a final y is a v ("xxy" printed xxv) or a j ("viy" for vij): two days
    # a few apart that the writs either side cannot choose between
    for form in ("xy", "xxy", "y", "viy"):
        assert form not in NUMERAL_MISREADINGS
    assert clause_misread_numeral("Teste rege, apud Bay, XY die Maii.") is None
    assert read_entry("Teste rege, apud Bay, XY die Maii.", "hen3",
                      19)[0]["entry_date"] is None


def test_a_form_held_once_is_not_named():
    # "zxij" (xxij) stood once on the served corpus of 30 November 2026
    assert "zxij" not in NUMERAL_MISREADINGS
    assert clause_misread_numeral("Teste rege, apud London, zxij die Julii.") \
        is None


def test_a_misread_numeral_beside_a_misread_month_is_not_read():
    # one misreading in a date, never two: "Aprihs" is a named month form,
    # but beside a misread numeral the date is left
    assert clause_misread_numeral("Teste rege, apud London, ziij die Aprihs.") \
        is None


def test_a_month_the_scan_lost_or_parted_is_not_read():
    for text in ("Teste rege, apud London, ziij die 8eptembris.",
                 "Teste rege, apud London, ziij die - Septembris.",
                 "Teste rege, apud London, ziij die."):
        assert clause_misread_numeral(text) is None, text


def test_only_the_first_numeral_shaped_day_of_the_clause_is_asked():
    # the first "<numeral> die" after the clause opens is the date; a named
    # form after it is not searched for when the first is not a reading
    text = "Teste rege apud Wudest', xij die 8eptembris, et ziij die Julii."
    assert clause_misread_numeral(text) is None


def test_inside_the_editors_bracket_a_closing_bracket_is_no_j():
    # "xiij [or xv] die Augusti": the ] closes the editors' doubt
    assert clause_misread_numeral(
        "Teste rege apud Westmonasterium, xiij [or xv] die Augusti.") is None


def test_a_numeral_split_at_a_space_is_not_read_by_its_last_part():
    # "xx yj die Marcii" is 26, not 6: an independent review's probe
    for text in ("Teste rege apud Westmonasterium, xx yj die Marcii.",
                 "Teste rege apud Westmonasterium, xz yij die Marcii."):
        assert clause_misread_numeral(text) is None, text
        assert read_entry(text, "hen3", 19)[0]["entry_date"] is None, text
    # the place before the day is no numeral, even where the scan read its
    # comma as y ("Rading'y": stamgoog-00516 prints "xxx die Marcii")
    assert clause_misread_numeral(
        "Teste rege apud Wind', yj die Marcii.").day == "vj"
    assert clause_misread_numeral(
        "Teste me ipso, apud Rading'y zzz die Marcii.").day == "xxx"


def test_a_misread_numeral_before_the_clause_opens_is_not_read():
    text = ("Durent littere usque ad xzvj die Julii. Teste rege apud"
            " Westmonasterium.")
    assert clause_misread_numeral(text) is None
    assert read_entry(text, "hen3", 19)[0]["entry_date"] is None


def test_a_clean_numeral_date_anywhere_wins():
    for text in ("Teste rege apud Wintoniam, xx die Marcii, et ziij die Julii.",
                 "Teste rege apud Wintoniam, ziij die Julii, et xx die Marcii."):
        assert clause_misread_numeral(text) is None, text
        assert read_entry(text, "hen3", 1)[0]["entry_date"] == "1217-03-20"


def test_a_parsed_volume_reads_the_misreading_and_carries_it_ut_supra():
    rows = parse_text("19 HENRY III. 1235. " + READING
                      + " Abbas habet litteras de proteccione."
                      " Teste ut supra.", reign="hen3")
    assert [r["entry_date"] for r in rows] == ["1235-08-16", "1235-08-16"]
    assert rows[1]["date_carried_from"] == 1


def test_every_named_form_reads_as_a_day_and_is_no_plain_numeral():
    for form, numeral in NUMERAL_MISREADINGS.items():
        assert any(c in form for c in "zy]"), form           # a misreading
        assert not form.endswith("y"), form                   # never a final y
        assert "]" not in form[:-1], form                     # ] only final
        assert numeral.translate(str.maketrans("", "", "ivxj")) == "", form
        assert 1 <= roman(numeral) <= 31, form
        # the form is the numeral with z read for x, y for v, ] for the j
        assert form.translate(str.maketrans({"z": "x", "y": "v", "]": "j"})) \
            == numeral, form


# --- the pass -------------------------------------------------------------------

# The fixture's volume states 1216-1225, so the pass's writs are of 1 Henry
# III (28 October 1216 to 27 October 1217), the regnal year _dated gives.
def _row(i, order, text):
    return _undated(i, order, text, regnal=1)


def test_a_misread_numeral_between_its_neighbours_is_written(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-08-12"), _row(2, 2, READING),
        _dated(3, 3, "1217-08-20")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == ["undated-2"]
    cells = {c["column"]: c["new"] for c in got["cells"]}
    assert cells["entry_date"] == "1217-08-16"
    assert cells["raw_date_text"] == "xyj die Augusti"
    assert cells["date_confidence"] == "inferred"
    assert "numeral" in got["cells"][0]["why"]
    assert got["classes"][latinday.NUMERAL_MISREAD] == 1


def test_a_misread_numeral_its_neighbours_do_not_frame_is_left(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-03-02"), _row(2, 2, READING),
        _dated(3, 3, "1217-03-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == []
    assert got["left"] == {"undated-2": latinday.FAR}


def test_a_misread_numeral_its_heads_do_not_vouch_for_is_left(tmp_path):
    # the neighbours frame 16 August 1217, but the running heads either side
    # print 3 Henry III and 1219: the regnal year carried to it is in doubt
    conn = _corpus(str(tmp_path / "c.db"), [
        (1, "dated-1", 1, 1, "3 HENRY III. 1219. Teste rege.", "1217-08-12",
         1217, 8, "xij die Augusti", "inferred", 1),
        _row(2, 2, READING),
        (3, "dated-3", 1, 3, "3 HENRY III. 1219. Teste rege.", "1217-08-20",
         1217, 8, "xx die Augusti", "inferred", 1)])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == []
    assert got["left"] == {"undated-2": latinday.HEADS}


def test_a_misread_numeral_the_editors_mark_sic_is_left(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-08-12"),
        _row(2, 2, "Teste rege apud Hereford, xyj die Augusti (sic)."),
        _dated(3, 3, "1217-08-20")])
    got = latinday.survey(conn, printed={})
    assert got["left"] == {"undated-2": latinday.EDITORS_SIC}
