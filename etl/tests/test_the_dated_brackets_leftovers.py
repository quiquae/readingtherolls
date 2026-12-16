"""The dated bracket's leftovers (`etl.regnalbetween`, 2026-11-30, late):
a row's own day, read from its stored date text, refuses a year it falls a
year away from (the review's own-day test), and a page head misread only in
its hundreds digit (`1957` for `1257`) names the year its last two digits
give."""
import sqlite3

import pytest

from etl import refile
from etl import regnalbetween as rb
from etl.tests.test_the_rows_between_two_years import _corpus, _row


@pytest.fixture(autouse=True)
def small_volumes(monkeypatch):
    monkeypatch.setattr(rb, "MIN_VOLUME_JUDGED", 0)
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())


def _days(conn, days):
    conn.execute("ALTER TABLE entries ADD COLUMN raw_date_text TEXT")
    for slug, t in days.items():
        conn.execute("UPDATE entries SET raw_date_text = ? WHERE slug = ?",
                     (t, slug))
    conn.commit()


def _texts(conn, texts):
    conn.execute("ALTER TABLE entries ADD COLUMN entry_text TEXT")
    for slug, t in texts.items():
        conn.execute("UPDATE entries SET entry_text = ? WHERE slug = ?",
                     (t, slug))
    conn.commit()


def _rows(conn):
    return {r["slug"]: r for r in rb.survey(conn)["rows"]}


def _stated(day, a="1222-10-20", b="1222-10-26"):
    """6 Henry III (28 October 1221 to 27 October 1222) either side."""
    return [_row("a", 1, a, 6), _row("x", 2), _row("b", 3, b, 6)]


# -- reading the row's own day ------------------------------------------------

def test_a_latin_day_and_month_are_read():
    assert rb.own_days("xxvii. die NoVv.") == [(11, 27)]
    assert rb.own_days("xxiv. die Novembris") == [(11, 24)]


def test_a_month_of_which_only_ju_survives_is_june_or_july():
    # Rotuli Litterarum Clausarum I prints Junii and Julii; the scan leaves
    # "Jui.", "Juti.", "Jufi.", which the month walk rightly refuses
    assert rb.own_days("iij. die Jui.") == [(6, 3), (7, 3)]
    assert rb.own_days("xj. die Jufi") == [(6, 11), (7, 11)]


def test_an_english_margin_is_read():
    assert rb.own_days("Oct. 30.") == [(10, 30)]


def test_no_day_is_no_day():
    assert rb.own_days(None) == []
    assert rb.own_days("T. ut supra.") == []
    assert rb.own_days("Teste rege apud Westm.") == []


# -- the own-day guard -----------------------------------------------------------

def test_a_row_whose_own_day_falls_a_year_from_its_bracket_is_refused(
        tmp_path):
    # 30 October in 6 Henry III is 30 October 1221, 355 days before its
    # neighbours of 20 and 26 October 1222; in 7 it is four days after them
    conn = _corpus(tmp_path / "c.db", _stated("Oct. 30."))
    _days(conn, {"x": "Oct. 30."})
    row = _rows(conn)["x"]
    assert row["own_year"] == 7
    assert rb.refusal(row) == rb.OWN_DAY_OTHER_YEAR
    assert rb.proposals(rb.survey(conn)) == []


def test_the_dated_path_asks_it_too(tmp_path):
    # the June 1207 writs' shape: stated 5 and 7 either side, rows dated in
    # 6 around a row whose own day is a year after them
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 5), _row("a", 2, "1222-10-20", 6, counted=1),
        _row("x", 3), _row("b", 4, "1222-10-26", 6, counted=1),
        _row("t", 5, None, 7)])
    _days(conn, {"x": "Oct. 30."})
    row = _rows(conn)["x"]
    assert row["by"] == rb.DATED
    assert rb.refusal(row) == rb.OWN_DAY_OTHER_YEAR


def test_the_year_before_refuses_as_the_year_after_does(tmp_path):
    # 26 October in 6 Henry III is 26 October 1222, a year after neighbours
    # of 1 and 5 November 1221; in 5 it is a week before them
    conn = _corpus(tmp_path / "c.db",
                   _stated(None, a="1221-11-01", b="1221-11-05"))
    _days(conn, {"x": "Oct. 26."})
    row = _rows(conn)["x"]
    assert row["own_year"] == 5
    assert rb.refusal(row) == rb.OWN_DAY_OTHER_YEAR


def test_a_row_whose_own_day_falls_inside_its_bracket_is_written(tmp_path):
    conn = _corpus(tmp_path / "c.db", _stated("Oct. 22."))
    _days(conn, {"x": "Oct. 22."})
    row = _rows(conn)["x"]
    assert row["own_year"] is None and rb.refusal(row) is None


def test_a_day_nearer_the_next_year_by_less_than_half_a_year_is_left(
        tmp_path):
    # 29 October: in 6, 184 days before neighbours of 1 May and 1 October
    # 1222; in 7, 28 days after them. A wide bracket: no year's signature
    conn = _corpus(tmp_path / "c.db",
                   _stated(None, a="1222-05-01", b="1222-10-01"))
    _days(conn, {"x": "Oct. 29."})
    row = _rows(conn)["x"]
    assert row["own_year"] is None and rb.refusal(row) is None


def test_a_day_far_from_every_year_is_left_to_a_reading(tmp_path):
    # 5 May is 168 days before neighbours of 20 and 26 October 1222 in 6,
    # 191 after them in 7: the day is no one-year error, and no rule's
    conn = _corpus(tmp_path / "c.db", _stated("May 5."))
    _days(conn, {"x": "May 5."})
    row = _rows(conn)["x"]
    assert row["own_year"] is None and rb.refusal(row) is None


def test_a_row_with_no_day_of_its_own_is_left(tmp_path):
    conn = _corpus(tmp_path / "c.db", _stated(None))
    _days(conn, {"x": "T. ut supra."})
    assert rb.refusal(_rows(conn)["x"]) is None


def test_a_corpus_with_no_date_text_reads_no_day(tmp_path):
    conn = _corpus(tmp_path / "c.db", _stated(None))
    row = _rows(conn)["x"]
    assert row["own_year"] is None and rb.refusal(row) is None


def test_a_written_row_its_own_day_refutes_is_stale(tmp_path):
    path = tmp_path / "c.db"
    ledger = tmp_path / "between.csv"
    conn = _corpus(path, _stated(None))
    _days(conn, {"x": "Oct. 22."})
    conn.close()
    assert rb.main([str(path), "--apply", "--ledger", str(ledger)]) == 0
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    assert rb.stale(conn) == []
    conn.execute("UPDATE entries SET raw_date_text = 'Oct. 30.'"
                 " WHERE slug = 'x'")
    conn.commit()
    assert rb.stale(conn) == [("x", 6, None)]


# -- a page head misread in its hundreds digit -----------------------------------

def _split():
    return [_row("s", 1, None, 5), _row("a", 2, "1222-02-01", 6, counted=1),
            _row("x", 3), _row("b", 9, "1222-03-01", 6, counted=1),
            _row("t", 10, None, 7)]


def test_a_head_misread_in_its_hundreds_digit_names_its_year(tmp_path):
    # Excerpta e Rotulis Finium vol. 2: "41° Hen. III. A.D. 1957." over
    # writs of 41 Henry III (1256-57)
    conn = _corpus(tmp_path / "c.db", _split())
    _texts(conn, {"x": "Mandatum est. 6° Hen. III. A.D. 1922. Memb. 5."})
    row = _rows(conn)["x"]
    assert row["heads"] == [] and rb.refusal(row) is None


def test_a_head_whose_last_two_digits_fall_outside_still_refuses(tmp_path):
    conn = _corpus(tmp_path / "c.db", _split())
    _texts(conn, {"x": "A.D. 1941. Memb. 5."})
    row = _rows(conn)["x"]
    assert row["heads"] == [1941]
    assert rb.refusal(row) == rb.HEAD_OUTSIDE



def test_a_head_misread_for_the_year_either_side_names_it_too(tmp_path):
    # 6 Henry III spans 1221 and 1222; a head of 1220 or 1223 is let in for
    # a text running onto the next page, and so is its hundreds misread
    conn = _corpus(tmp_path / "c.db", _split())
    _texts(conn, {"x": "A.D. 1923. Memb. 5.", "a": "A.D. 1920."})
    assert _rows(conn)["x"]["heads"] == []


# -- the review's pins (2026-11-30) ----------------------------------------------

def test_the_margin_is_half_a_year(tmp_path):
    # 30 October: in 6, 250 days before neighbours of 7 July and 10
    # September 1222, in 7 fifty days after them (200 nearer): refused; with
    # neighbours of 22 June and 26 August, 235 and 65 days (170): left. On
    # the served corpus the written rows' largest margin is 154 days and
    # the smallest the guard flags 260 (the review of 2026-11-30)
    conn = _corpus(tmp_path / "c.db",
                   _stated(None, a="1222-07-07", b="1222-09-10"))
    _days(conn, {"x": "Oct. 30."})
    assert _rows(conn)["x"]["own_year"] == 7
    conn = _corpus(tmp_path / "d.db",
                   _stated(None, a="1222-06-22", b="1222-08-26"))
    _days(conn, {"x": "Oct. 30."})
    assert _rows(conn)["x"]["own_year"] is None


def test_the_june_1207_writs(tmp_path):
    # Rotuli Litterarum Clausarum I, -02001: "iij. die Juti." between
    # year-8 writs of 21 and 30 May 1207; 9 John begins at Ascension, 31 May
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1207-05-21", 8), _row("x", 2),
        _row("b", 3, "1207-05-30", 8)])
    conn.execute("INSERT INTO monarchs VALUES (3, 'john')")
    conn.execute("UPDATE entries SET monarch_id = 3")
    conn.commit()
    _days(conn, {"x": "iij. die Juti."})
    row = _rows(conn)["x"]
    assert row["own_year"] == 9
    assert rb.refusal(row) == rb.OWN_DAY_OTHER_YEAR


def test_die_jovis_is_a_thursday_not_a_month():
    assert rb.own_days("xij. die Jovis") == []


def test_the_stated_path_measures_from_its_rows_dated_in_full(tmp_path):
    # the stated rows either side carry no date; the rows dated in full
    # (their years counted) stand between them
    conn = _corpus(tmp_path / "c.db", [
        _row("s", 1, None, 6), _row("a", 2, "1222-10-20", 6, counted=1),
        _row("x", 3), _row("b", 4, "1222-10-26", 6, counted=1),
        _row("t", 5, None, 6)])
    _days(conn, {"x": "Oct. 30."})
    row = _rows(conn)["x"]
    assert row["by"] == rb.STATED and row["own_year"] == 7
    assert rb.refusal(row) == rb.OWN_DAY_OTHER_YEAR


def test_another_guards_reason_comes_first(tmp_path):
    # x's own day says 7, and a row between its stated rows counts 7: the
    # corpus's reason stands, the own day is asked last
    conn = _corpus(tmp_path / "c.db", [
        _row("a", 1, "1222-10-20", 6), _row("x", 2),
        _row("m", 3, "1222-11-05", 7, counted=1),
        _row("b", 4, "1222-10-26", 6)])
    _days(conn, {"x": "Oct. 30."})
    row = _rows(conn)["x"]
    assert row["own_year"] == 7
    assert rb.refusal(row) == rb.COUNTED_AGAINST
