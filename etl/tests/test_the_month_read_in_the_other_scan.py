"""Slice 5 of GAP 1 (run 52, opt-in): a Latin writ whose own witness clause
prints a numeral day beside a month form no table names ("xxix. die Juoii")
takes the month the book's OTHER scan, read again, prints beside the same day
(`etl.latinday.twin_scan_month`), and only where every guard the misread
month already answers to holds (`etl.latinday.judge`). A report until it is
the default (`--twin-scan`); the default survey is unchanged."""
import collections

import pytest

from etl import latinday
from etl.aalt import parse_latin
from etl.tests.test_the_latin_day_spelled_as_a_word import (_corpus, _dated,
                                                             _undated)

BODY = ("Mandatum est vicecomiti Gloucestrie quod habere faciat Willelmo de"
        " Bello Campo septem quercus in foresta de Dene ad maeremium inde"
        " faciendum ad grangiam suam reparandam de dono regis sine dilatione"
        " et inquirat diligenter")
WRIT = BODY + ". Teste rege apud Bristoll', xxix. die Juoii."
OTHER = BODY + ". Teste rege apud Bristoll', xxix. die Junii."
BEFORE = ("Rex vicecomiti Wiltesire salutem precipimus tibi quod sine dilatione"
          " habere facias abbati de Stanlegh' unam marcam. Teste rege apud"
          " Merleberge, xxv. die Junii.")
AFTER = "De Henrico de Trubleville. Rex concessit Henrico de Trubleville terram."


def stream(text):
    """The other scan's reading of a page holding the writ: a writ before it
    and the next writ's heading after, as `page_stream` hands it over."""
    return latinday.stream_of([(7, (BEFORE + " " + text + " " + AFTER).split())])


# --- the reading --------------------------------------------------------------

def test_the_month_the_other_scan_prints_beside_the_same_day_is_read():
    got, why = latinday.twin_scan_month(WRIT, stream(OTHER))
    assert why is None
    assert got.months == (6,)                      # Junii
    assert parse_latin.roman(got.day) == 29
    assert got.printed == "xxix. die Juoii"        # the row's own clause


def test_a_form_a_table_names_is_another_readers():
    text = BODY + ". Teste rege apud Bristoll', xxix. die Aprihs."
    assert latinday.twin_scan_month(text, stream(OTHER)) \
        == (None, latinday.TS_TABLED)


def test_no_stream_is_no_witness():
    assert latinday.twin_scan_month(WRIT, None) == (None, latinday.TS_UNSEEN)


def test_a_minim_count_the_two_readings_disagree_on_is_refused():
    # run 50: the other scan's Tesseract reading drops minims (ij for iiij),
    # and the stored minims were right 3 times of 3 on the scan
    text = BODY + ". Teste rege apud Bristoll', iiij. die Juoii."
    other = BODY + ". Teste rege apud Bristoll', ij. die Junii."
    assert latinday.twin_scan_month(text, stream(other)) \
        == (None, latinday.TS_OTHER_DAY)


def test_a_month_the_form_is_not_nearest_to_is_refused():
    text = BODY + ". Teste rege apud Bristoll', xxix. die Aphlis."
    assert latinday.twin_scan_month(text, stream(OTHER)) \
        == (None, latinday.TS_NOT_NEAREST)


def test_a_clause_the_other_scan_prints_with_no_date_is_refused():
    other = BODY + ". Teste rege ut supra."
    assert latinday.twin_scan_month(WRIT, stream(other)) \
        == (None, latinday.TS_NO_DATE)


def test_a_clause_the_editors_mark_cancelled_is_refused():
    # closerollsreign00britgoog-02051: the editors' footnote quoting a
    # cancelled clause, read on the other scan's leaf 383
    text = (BODY + ". * In MS. the words 'Teste rege apud Brist', xxx. die"
            " Janii,' are cancelled here")
    other = (BODY + ". * In MS. the words 'Teste rege apud Brist', xxx. die"
             " Junii,' are cancelled here")
    assert latinday.twin_scan_month(text, stream(other)) \
        == (None, latinday.TS_CANCELLED)


def test_a_clause_the_editors_mark_cancelled_after_it_is_refused():
    # "[Cancelled.]" after the clause, no quotation: the cancel test alone
    text = BODY + ". Teste rege apud Brist', xxx. die Janii. [Cancelled.]"
    other = BODY + ". Teste rege apud Brist', xxx. die Junii. [Cancelled.]"
    assert latinday.twin_scan_month(text, stream(other)) \
        == (None, latinday.TS_CANCELLED)


def test_a_clause_the_editors_quote_is_refused_with_no_word_of_cancelling():
    text = BODY + ". the words ‘Teste rege apud Brist', xxx. die Janii"
    other = BODY + ". the words ‘Teste rege apud Brist', xxx. die Junii"
    assert latinday.twin_scan_month(text, stream(other)) \
        == (None, latinday.TS_CANCELLED)


def test_a_writ_placed_by_too_few_runs_is_refused():
    text = "Mandatum est. Teste rege apud Bristoll', xxix. die Juoii."
    other = "Mandatum est. Teste rege apud Bristoll', xxix. die Junii."
    st = stream(other)
    best, hits = latinday._votes(text, st)
    assert latinday._VOTES <= sum(1 for b, _ in hits if b == best) \
        < latinday.TWIN_SCAN_VOTES                 # placed, but weakly
    assert latinday.twin_scan_month(text, st) \
        == (None, latinday.TS_UNPLACED)


def test_a_clause_the_other_scan_holds_that_the_stored_writ_lacks_is_refused():
    # the other scan holds a witness clause inside the writ: another writ
    # merged into it there, so the clause read after it may be the other's
    half = BODY.split(" ")
    other = (" ".join(half[:20]) + ". Teste rege apud Wigorn', xxix. die"
             " Julii. " + " ".join(half[20:]) + ". Teste rege apud Bristoll',"
             " xxix. die Junii.")
    assert latinday.twin_scan_month(WRIT, stream(other)) \
        == (None, latinday.TS_UNPLACED)


def test_a_row_with_no_numeral_day_in_its_clause_is_not_asked():
    text = BODY + ". Teste rege apud Bristoll'."
    assert latinday.twin_scan_month(text, stream(OTHER)) \
        == (None, latinday.TS_NO_DAY)


# --- the pass ---------------------------------------------------------------------

def _pages(st):
    return lambda r: ("the_other_scan", st)


def test_the_survey_without_the_other_scan_does_not_ask_it(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-27"), _undated(2, 2, WRIT),
        _dated(3, 3, "1217-07-01")])
    got = latinday.survey(conn, printed={}, twin_scan=False,
                          other_scan_for=_pages(stream(OTHER)))
    assert got["slugs"] == [] and got["classes"][latinday.NO_WORD] == 1


def test_the_default_survey_asks_the_other_scan(tmp_path):
    # run 60: slice 5 is the default, so --apply and the date gate, which
    # asks latinday.survey(db), read one survey
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-27"), _undated(2, 2, WRIT),
        _dated(3, 3, "1217-07-01")])
    got = latinday.survey(conn, printed={},
                          other_scan_for=_pages(stream(OTHER)))
    assert got["slugs"] == ["undated-2"]
    assert got["cells"] == latinday.survey(
        conn, printed={}, twin_scan=True,
        other_scan_for=_pages(stream(OTHER)))["cells"]


def test_the_writ_is_dated_by_its_day_and_the_other_scans_month(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-27"), _undated(2, 2, WRIT),
        _dated(3, 3, "1217-07-01")])
    got = latinday.survey(conn, printed={}, twin_scan=True,
                          other_scan_for=_pages(stream(OTHER)))
    assert got["slugs"] == ["undated-2"]
    assert got["classes"][latinday.TWIN_SCAN] == 1
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"raw_date_text": "xxix. die Juoii",
                   "entry_date": "1217-06-29", "year": "1217", "month": "6",
                   "date_confidence": "inferred"}
    why = got["cells"][0]["why"]
    assert "the_other_scan" in why and "June" in why


def test_the_other_scans_month_its_neighbours_do_not_frame_is_refused(tmp_path):
    # the other scan prints June, the writs either side are of August
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-08-20"), _undated(2, 2, WRIT),
        _dated(3, 3, "1217-08-24")])
    got = latinday.survey(conn, printed={}, twin_scan=True,
                          other_scan_for=_pages(stream(OTHER)))
    assert got["slugs"] == [] and got["classes"][latinday.FAR] == 1


def test_a_refusal_is_named_in_the_report(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-27"), _undated(2, 2, WRIT),
        _dated(3, 3, "1217-07-01")])
    got = latinday.survey(conn, printed={}, twin_scan=True,
                          other_scan_for=lambda r: ("the_other_scan", None))
    assert got["left"]["undated-2"] == latinday.TS_UNSEEN


def test_a_row_whose_other_scan_is_not_cached_is_counted_not_judged(tmp_path):
    # run 55's review: the date gate counts what it could not see, and a
    # run without the cache withdraws nothing (`apply`'s keep); a row with
    # no other scan at all is judged (named), not unseen
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-27"), _undated(2, 2, WRIT),
        _dated(3, 3, "1217-07-01")])
    uncached = latinday.survey(conn, printed={}, twin_scan=True,
                               other_scan_for=lambda r: ("the_other_scan", None))
    assert uncached["unseen"] == ["undated-2"]
    none = latinday.survey(conn, printed={}, twin_scan=True,
                           other_scan_for=lambda r: (None, None))
    assert none["unseen"] == [] and none["left"]["undated-2"] \
        == latinday.TS_NO_OTHER
    assert latinday.survey(conn, printed={})["unseen"] == []   # the default


def test_twin_scans_needs_the_rereadings(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [_undated(1, 1, WRIT)])
    assert latinday.twin_scans(conn) == {}


def test_twin_scans_pairs_no_volume_with_itself(tmp_path):
    # run 55's review: a writ read twice inside one volume is no other scan;
    # counted, a volume would read its own cache as its witness
    conn = _corpus(str(tmp_path / "c.db"), [
        _undated(1, 1, WRIT), _undated(2, 2, WRIT), _undated(3, 3, WRIT, vol=2)])
    conn.execute("CREATE TABLE entry_rereadings (entry_id INTEGER,"
                 " other_id INTEGER)")
    conn.execute("INSERT INTO entry_rereadings VALUES (1, 2)")
    assert latinday.twin_scans(conn) == {}
    conn.execute("INSERT INTO entry_rereadings VALUES (1, 3)")  # the control
    assert latinday.twin_scans(conn) == {1: "english"}


# --- the function's own contract (run 55's review: each lived a mutation) ---

def test_the_day_is_read_in_the_writs_own_last_clause():
    # a day the writ recites before its clause is not its date
    recital = BODY + " ad terminum xij die Maii"
    got, why = latinday.twin_scan_month(
        recital + ". Teste rege apud Bristoll', xxix. die Juoii.",
        stream(recital + ". Teste rege apud Bristoll', xxix. die Junii."))
    assert why is None and got.months == (6,)


def test_a_month_the_parser_reads_is_the_parsers():
    text = BODY + ". Teste rege apud Bristoll', xxix. die Junii."
    assert latinday.twin_scan_month(text, stream(OTHER)) \
        == (None, latinday.TS_TABLED)


def test_the_report_flag_refuses_a_write(tmp_path, capsys):
    conn = _corpus(str(tmp_path / "c.db"), [_undated(1, 1, WRIT)])
    conn.close()
    for flag in ("--apply", "--revert"):
        assert latinday.main([str(tmp_path / "c.db"), "--without-twin-scan",
                              flag]) == 2
    assert "nothing done" in capsys.readouterr().err
    # the opt-in flag is gone: the other scan is the default
    with pytest.raises(SystemExit) as gone:
        latinday.main([str(tmp_path / "c.db"), "--twin-scan"])
    assert gone.value.code == 2


def test_the_command_asks_the_survey_of_the_ledger_it_writes(
        tmp_path, monkeypatch):
    # run 60: the command's survey reads the slugs a ledger dated from the
    # ledger it writes through, so a rehearsal's scratch ledger names the
    # rows an earlier round dated (else they read as the parser's carries)
    conn = _corpus(str(tmp_path / "c.db"), [_undated(1, 1, WRIT)])
    conn.close()
    ledger = str(tmp_path / "scratch.csv")
    asked = []

    def spy(conn, **kw):
        asked.append(kw)
        return {"seen": 1, "classes": collections.Counter(), "cells": [],
                "slugs": [], "far": [], "left": {}, "unseen": []}
    monkeypatch.setattr(latinday, "survey", spy)
    assert latinday.main([str(tmp_path / "c.db"), "--ledger", ledger]) == 0
    assert asked[0]["ledger"] == ledger and asked[0]["twin_scan"] is True
    asked.clear()
    assert latinday.main([str(tmp_path / "c.db"), "--ledger", ledger,
                          "--without-twin-scan"]) == 0
    assert asked[0]["ledger"] == ledger and asked[0]["twin_scan"] is False


def test_a_clause_printing_its_own_day_is_read_before_any_carry(tmp_path):
    # patentrollsreig02lytegoog-00479: "xxiiij die Jiinii, anno ut supra",
    # the year as above and its own day: no carry of the writ above's day
    writ = BODY + ". Teste comite, apud Stanwell, xxiiij die Jiinii, anno ut supra."
    other = BODY + ". Teste comite, apud Stanwell, xxiiij die Junii, anno ut supra."
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-20"), _undated(2, 2, writ),
        _dated(3, 3, "1217-06-27")])
    got = latinday.survey(conn, printed={}, twin_scan=True, carries={},
                          other_scan_for=_pages(stream(other)))
    assert got["slugs"] == ["undated-2"]
    assert {c["column"]: c["new"] for c in got["cells"]}["entry_date"] \
        == "1217-06-24"


def test_a_volume_with_no_other_scan_is_named_so(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-27"), _undated(2, 2, WRIT),
        _dated(3, 3, "1217-07-01")])
    got = latinday.survey(conn, printed={}, twin_scan=True,
                          other_scan_for=lambda r: (None, None))
    assert got["left"]["undated-2"] == latinday.TS_NO_OTHER


def test_a_clause_with_no_numeral_day_stays_unread_under_the_flag(tmp_path):
    conn = _corpus(str(tmp_path / "c.db"), [
        _dated(1, 1, "1217-06-27"),
        _undated(2, 2, BODY + ". Teste rege apud Bristoll'."),
        _dated(3, 3, "1217-07-01")])
    got = latinday.survey(conn, printed={}, twin_scan=True,
                          other_scan_for=_pages(stream(OTHER)))
    assert got["classes"][latinday.NO_WORD] == 1 and not got["left"]
