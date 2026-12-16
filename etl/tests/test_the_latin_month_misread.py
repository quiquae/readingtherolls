"""A Latin writ whose own witness clause prints a numeral day beside a month
the scanner misread ("vij. die Aprihs", "xxv die August!") is dated: by the
parser where the misreading names one month
(`etl.aalt.parse_latin.clause_misread_date`), and in place for the rows
already stored (`etl.latinday`), where a form that names two months ("Juhi",
Julii or Junii) is written only where the writs either side frame one."""
from etl import latinday
from etl.aalt import parse_latin
from etl.aalt.parse_latin import (MONTH_MISREADINGS, clause_misread_date,
                                  parse_text, read_entry)
from etl.tests.test_the_latin_day_spelled_as_a_word import (_corpus, _dated,
                                                             _undated)

READING = "Rex vicecomiti salutem. Teste rege apud Rading', vij. die Aprihs."


# --- the parser ---------------------------------------------------------------

def test_a_named_misreading_of_one_month_is_read():
    got, _ = read_entry(READING, "hen3", 19)
    assert got["raw_date_text"] == "vij. die Aprihs"
    assert got["entry_date"] == "1235-04-07"     # 7 April, 19 Henry III
    assert (got["year"], got["month"]) == (1235, 4)
    assert got["date_confidence"] == "inferred"


def test_a_month_split_at_a_line_break_is_read_whole():
    got, _ = read_entry("Teste comite Marscallo, apud Westmonasterium, xxiij"
                        " die Sep- tembris.", "hen3", 1)
    assert got["raw_date_text"] == "xxiij die Sep- tembris"
    assert got["entry_date"] == "1217-09-23"


def test_a_split_month_whose_halves_make_a_named_misreading_is_read():
    # "Decern- bris": Decembris with its m read as rn, broken at the line
    got, _ = read_entry("Teste rege apud Geldeford'. xj. die Decern bris.",
                        "hen3", 22)
    assert got["entry_date"] == "1237-12-11"


def test_a_form_that_names_two_months_is_not_dated_by_the_parser():
    # "Juhi": Julii with li read as h, or Junii: no neighbours here to choose
    assert set(MONTH_MISREADINGS["juhi"]) == {6, 7}
    text = "Teste rege apud Westmonasterium, vij. die Juhi."
    assert clause_misread_date(text).months == MONTH_MISREADINGS["juhi"]
    got, _ = read_entry(text, "hen3", 19)
    assert got["entry_date"] is None and got["raw_date_text"] is None


def test_a_form_no_table_names_is_not_read():
    # "Man": Maii with its ii read as n, or Mar', abbreviated: not named
    assert "man" not in MONTH_MISREADINGS
    assert clause_misread_date("Teste rege apud Theok', xxiiij. die Man.") is None


def test_only_the_first_day_of_the_clause_is_asked():
    # the first "<numeral> die <word>" after the clause opens is the date;
    # a later one is not searched for when the first is not a reading
    text = "Teste rege apud Wudest', xiij. die Man. Et mandatum est, v die Aprihs."
    assert clause_misread_date(text) is None


def test_a_misread_month_before_the_clause_opens_is_not_read():
    text = ("Durent littere usque ad x die Aprihs. Teste rege apud"
            " Westmonasterium.")
    assert clause_misread_date(text) is None
    assert read_entry(text, "hen3", 19)[0]["entry_date"] is None


def test_a_clean_numeral_date_is_read_as_before():
    got, _ = read_entry("Teste rege apud Wintoniam, xx die Marcii.", "hen3", 1)
    assert (got["raw_date_text"], got["entry_date"]) == ("xx die Marcii",
                                                          "1217-03-20")


def test_a_parsed_volume_dates_the_misreading_and_carries_it_ut_supra():
    rows = parse_text(READING + " Abbas habet litteras de proteccione."
                      " Teste ut supra.", reign="hen3")
    # no head and no stated year here: the carried regnal year is unknown
    assert [r["raw_date_text"] for r in rows] == ["vij. die Aprihs", None]


def test_every_named_form_is_no_month_the_parser_already_reads():
    for form, months in MONTH_MISREADINGS.items():
        assert form not in parse_latin.MONTHS, form
        assert months and all(1 <= m <= 12 for m in months), form
        assert len(months) == len(set(months)) <= 2, form


# --- the pass -------------------------------------------------------------------

# The fixture's volume states 1216-1225, so the pass's writs are of 1 Henry
# III (28 October 1216 to 27 October 1217), the regnal year _dated gives.
def _row(i, order, text):
    return _undated(i, order, text, regnal=1)


def test_a_misread_month_between_its_neighbours_is_written(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-04-02"), _row(2, 2, READING),
        _dated(3, 3, "1217-04-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == ["undated-2"]
    cells = {c["column"]: c["new"] for c in got["cells"]}
    assert cells["entry_date"] == "1217-04-07"
    assert cells["raw_date_text"] == "vij. die Aprihs"
    assert cells["date_confidence"] == "inferred"
    assert "misread" in got["cells"][0]["why"]


def test_a_form_naming_two_months_takes_the_one_its_neighbours_frame(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-07-02"),
        _row(2, 2, "Teste rege apud Westmonasterium, vij. die Juhi."),
        _dated(3, 3, "1217-07-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == ["undated-2"]
    assert {c["column"]: c["new"] for c in got["cells"]}["entry_date"] \
        == "1217-07-07"


def test_a_form_naming_two_months_both_framed_is_refused(tmp_path):
    # neighbours of 26 May and 7 July frame 1 June and 1 July alike
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-05-26"),
        _row(2, 2, "Teste rege apud Westmonasterium, j. die Juhi."),
        _dated(3, 3, "1217-07-07")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == []
    assert got["classes"][latinday.TWO_MONTHS] == 1
    assert got["left"]["undated-2"] == latinday.TWO_MONTHS


def test_a_misread_month_its_neighbours_do_not_frame_is_refused(tmp_path):
    # read as April, among writs of July: the month is in doubt
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-07-02"), _row(2, 2, READING),
        _dated(3, 3, "1217-07-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.FAR] == 1


def test_a_misread_month_the_editors_mark_sic_is_refused(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-04-02"), _row(2, 2, READING[:-1] + " (sic)."),
        _dated(3, 3, "1217-04-11")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.EDITORS_SIC] == 1


def test_an_unnamed_form_is_not_this_pass_s(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-05-02"),
        _row(2, 2, "Teste rege apud Theok', xxiiij. die Man."),
        _dated(3, 3, "1217-05-30")])
    # read without the other scan (the default asks it of such a form)
    got = latinday.survey(conn, printed={}, twin_scan=False)
    assert got["slugs"] == [] and got["classes"][latinday.NO_WORD] == 1


def test_a_clean_date_anywhere_leaves_the_misread_reading_unasked():
    # the parser's numeral reading comes first: a writ DATE_RE dates is not
    # read again by its clause's misread month
    text = ("Durent usque ad xx die Marcii. Teste rege apud Rading', vij. die"
            " Aprihs.")
    assert clause_misread_date(text) is None


def test_a_capitalised_word_after_the_month_is_no_broken_off_half():
    # "Sep Tembris" is two words; "Sep- tembris" is one broken at the line
    assert clause_misread_date("Teste rege apud Wintoniam, xx die Sep Tembris.") is None
    assert clause_misread_date("Teste rege apud Wintoniam, xx die Sep- tembris."
                               ).months == (9,)


# --- the editors' running heads (an independent review, 2026-11-30) ------------

def _dated_under(i, order, iso, head):
    y, m, _ = (int(x) for x in iso.split("-"))
    return (i, f"dated-{i}", 1, order, f"{head} Teste rege.", iso, y, m,
            "vij die Marcii", "inferred", 1)


def test_the_heads_are_read_in_both_orders_and_a_title_is_none():
    assert latinday.heads_in("tunicam 16 HENRY III. 1231. [m. 19.] Pro") == [(16, 1231)]
    assert latinday.heads_in("usura. 1242. 27 HENRY III.— Part I. Pro") == [(27, 1242)]
    assert latinday.heads_in("merc 12 HENRY III. 13 1227. [m. 14.]") == [(12, 1227)]
    assert latinday.heads_in("CLOSE ROLLS OF THE REIGN OF HENRY III. PRESERVED") == []


def test_neighbours_sharing_a_stale_regnal_year_are_refuted_by_the_heads(tmp_path):
    # `closerollsofreig03grea-00118`: a recital's "anno regni nostri decimo"
    # carried to the writ and its neighbours alike, under pages headed
    # "19 HENRY III. 1234."
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated_under(1, 1, "1225-11-30", "19 HENRY III. 21 1234."),
        _undated(2, 2, "Teste rege apud Westmonasterium, iij. die Deoembris.",
                 regnal=10),
        _dated_under(3, 3, "1225-12-06", "19 HENRY III. 23 1234.")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["left"] == {"undated-2": latinday.HEADS}


def test_a_volume_that_keeps_no_head_dates_nothing(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated_under(1, 1, "1217-04-02", ""), _row(2, 2, READING),
        _dated_under(3, 3, "1217-04-11", "")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.HEADS] == 1


def test_a_head_on_either_side_may_vouch_for_the_year(tmp_path):
    # the head before is the last page of 1216; the one after names 1217
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated_under(1, 1, "1217-04-02", "1 HENRY III. 1216."),
        _row(2, 2, READING),
        _dated_under(3, 3, "1217-04-11", "1 HENRY III. 1217.")])
    assert latinday.survey(conn, printed={})["slugs"] == ["undated-2"]


def test_a_head_naming_the_year_and_another_regnal_year_does_not_vouch(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated_under(1, 1, "1217-04-02", "2 HENRY III. 1217."),
        _row(2, 2, READING),
        _dated_under(3, 3, "1217-04-11", "2 HENRY III. 1217.")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.HEADS] == 1


def test_a_misread_month_with_no_clause_opener_is_not_read():
    # the tail of the writ above: no witness clause of its own
    assert clause_misread_date("apud Rading', vij. die Aprihs. De conductu.") is None


def test_a_misread_month_on_a_day_no_calendar_holds_is_left(tmp_path):
    # xxxj die Jnnii: 31 June
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-25"),
        _row(2, 2, "Teste rege apud Westmonasterium, xxxj die Jnnii."),
        _dated(3, 3, "1217-07-05")])
    got = latinday.survey(conn, printed={})
    assert got["slugs"] == [] and got["classes"][latinday.NO_DAY] == 1


def test_a_word_day_in_the_clause_is_read_before_a_misread_month(tmp_path):
    # the parser's order: a day spelled as a word, then a misread month
    text = "Teste rege apud Farnham, primo die Julii, et xx die Juhi."
    got, _ = read_entry(text, "hen3", 1)
    assert got["raw_date_text"] == "primo die Julii"
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-27"), _row(2, 2, text), _dated(3, 3, "1217-07-05")])
    got = latinday.survey(conn, printed={})
    assert {c["column"]: c["new"] for c in got["cells"]}["entry_date"] == "1217-07-01"


def test_the_head_before_alone_may_vouch(tmp_path):
    # the head after is the next roll's, at a turn of the regnal year
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated_under(1, 1, "1217-04-02", "1 HENRY III. 1217."),
        _row(2, 2, READING),
        _dated_under(3, 3, "1217-04-11", "2 HENRY III. 1218.")])
    assert latinday.survey(conn, printed={})["slugs"] == ["undated-2"]
