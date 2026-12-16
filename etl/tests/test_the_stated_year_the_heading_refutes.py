"""The stated year a roll's heading refutes, where the row's own clause
names the heading's year two ways.

`etl.rollheadingyears`, third slice (designed 2026-12-09, §11 of
`docs/review/2026-12-07-the-roll-headings-the-parser-never-read.md`). 247
undated rows of the Rotuli Chartarum hold a regnal year their roll's heading
refutes, which `parse_diplomatic` kept although its own page heads refused it
("regnal outside page heads"), mostly read from the next charter's "J. Dei
gratia". Where the lenient reader reads exactly the heading's year N in the
row's own clause, AND the strict first-number reader names N on the clause cut
at the next charter's opening, N is written; and where the row's own day falls
in one year of N inside its page heads' window and the dated rows either side
frame it, the date too. Built opt-in (`stated=True`, `--stated`) on
2026-12-10; the default since its write on 2026-12-11
(`test_the_stated_year_by_default.py`).
"""
from __future__ import annotations

import pytest

from etl import refile
from etl import rollheadingyears as rhy
from etl import regnalfromdate as rfd
from etl.tests.test_the_roll_heading_years import (H5, H16, H17, SLUG, _by,
                                                    _cells, _corpus, _dat)

STATED = SLUG % 2


def _stated(clause=", anno regni nri xvij.", regnal=1, raw="xv. die Junii",
            extra=""):
    """An undated row holding a stated regnal year (no mark), its own clause
    `clause` after its date words `raw`."""
    return {"text": (f"Carta Willelmi. Sciatis nos dedisse. {extra}Dat p manu"
                     f" R. de Marisco ap Westm, {raw}{clause}"),
            "raw": raw, "regnal": regnal, "conf": "uncertain"}


def _volume(tmp_path, stated, head=H17, year=17, dates=("06-10", "06-20"),
            heads=("A.D. 1215.] ", "A.D. 1215.] "),
            opening="J. Dei gra Rex. "):
    """A heading of `year`, a dated row of its roll, the stated row, and a
    dated row opening with the next charter's `opening`."""
    numeral = {1: "primo", 5: "quinto", 16: "xvj", 17: "xvij"}[year]
    y = 1198 + year
    rows = [{"text": (head + " " + heads[0]
                      + _dat("x", "Junii", f"anno regni nri {numeral}.")),
             "date": f"{y}-{dates[0]}", "raw": "x. die Junii",
             "regnal": year},
            stated,
            {"text": opening + heads[1] + _dat("xx", "Junii",
                                               "anno r. n. eodem."),
             "date": f"{y}-{dates[1]}", "raw": "xx. die Junii",
             "regnal": year}]
    return _corpus(tmp_path, rows)


def _survey(conn):
    return rhy.survey(conn, stated=True)


def test_two_readers_naming_the_headings_year_give_it_and_its_day(tmp_path):
    got = _survey(_volume(tmp_path, _stated()))
    assert _by(got)[STATED] == rhy.STATED_DATED
    assert _cells(got, STATED) == {"regnal_year": "17",
                                   "entry_date": "1215-06-15",
                                   "year": "1215", "month": "6",
                                   "date_confidence": "inferred"}
    assert STATED in got["slugs"]


def test_a_month_already_held_is_not_written_again(tmp_path):
    conn = _volume(tmp_path, _stated())
    conn.execute("UPDATE entries SET month = 6 WHERE id = 2")
    assert "month" not in _cells(_survey(conn), STATED)


@pytest.mark.parametrize("nxt", ["J. Dei gra Rex Archiepis.",
                                 "Joh's Di gra Rex Archiepis.",
                                 "K'mo dño suo J. Di gra."])
def test_the_strict_reader_reads_the_clause_cut_at_the_next_charter(tmp_path,
                                                                   nxt):
    """The row's text runs on into the next charter's opening: read whole,
    its "J." is a second number after the clause's (`clause_names` refuses
    one), so the clause is cut where the next charter opens."""
    got = _survey(_volume(tmp_path, _stated(", anno regni nri xvij. " + nxt)))
    assert _by(got)[STATED] == rhy.STATED_DATED


def test_the_next_rows_opening_continues_a_clause_that_ends_its_row(tmp_path):
    """"anno regni nri." + "xvij. J. Dei gra": the parser cut the clause, and
    the next row's opening, up to the next charter, completes it."""
    got = _survey(_volume(tmp_path, _stated(", anno regni nri."),
                          opening="xvij. J. Dei gra Rex. "))
    assert _by(got)[STATED] == rhy.STATED_DATED


def test_the_lenient_reader_alone_is_no_witness(tmp_path):
    """A stray mark after the number ("xvij. V."): the lenient reader reads
    17, the strict one a second number after it, and names none."""
    got = _survey(_volume(tmp_path, _stated(", anno regni nri xvij. V. ")))
    assert _by(got)[STATED] == rhy.STATED_ONE_READER
    assert not _cells(got, STATED)


@pytest.mark.parametrize("clause,regnal", [
    (", anno &c. ij°.", 2),          # -01241: its clause prints ij°
    (", anno regni nri sextodecimo.", 1),
    ("", 1),                          # no clause of its own
    (", anno regni nri eodem.", 1)])
def test_a_clause_naming_no_year_or_another_refuses(tmp_path, clause, regnal):
    got = _survey(_volume(tmp_path, _stated(clause, regnal=regnal)))
    assert _by(got)[STATED] == rhy.STATED_CLAUSE
    assert not _cells(got, STATED)


def test_a_roll_heading_after_its_date_refuses(tmp_path):
    """-00178: the "anno" its clause seems to hold is the next roll's
    heading, printed after its teste."""
    got = _survey(_volume(tmp_path, _stated(
        ". ROTULUS Chartarum de anno regni xvij. Pars Secunda.")))
    assert _by(got)[STATED] == rhy.STATED_HEADING
    assert not _cells(got, STATED)


@pytest.mark.parametrize("ad,cls", [(1215, rhy.STATED_DATED),
                                    (1216, rhy.STATED_DATED),
                                    (1213, rhy.STATED_HEAD)])
def test_an_ad_head_in_its_own_text_may_name_either_year_of_n(tmp_path, ad,
                                                              cls):
    got = _survey(_volume(tmp_path, _stated(extra=f"A.D. {ad}.] ")))
    assert _by(got)[STATED] == cls


def test_a_year_of_grace_another_year_refuses(tmp_path):
    got = _survey(_volume(tmp_path, _stated(
        ", anno ab incarnacione Dni M.CC.xiij. regni vero nri xvij.")))
    assert _by(got)[STATED] == rhy.STATED_HEAD


@pytest.mark.parametrize("kw,why", [
    (dict(raw="xx. die Maii", head=H16, year=16), rhy.DAY_TWO),
    (dict(raw="xx. die Maii"), rhy.DAY_NO_YEAR),
    (dict(raw="xxx. die Februarii"), rhy.DAY_IMPOSSIBLE),
    (dict(raw="die Jovis"), rhy.DAY_NONE),
    (dict(heads=("A.D. 1216.] ", "A.D. 1216.] ")), rhy.DAY_OUTSIDE),
    (dict(heads=("", "A.D. 1215.] ")), rhy.DAY_NO_HEADS),
    # the nearest heads, not the volume's first and last
    (dict(heads=("A.D. 1214.] A.D. 1216.] ", "A.D. 1216.] ")),
     rhy.DAY_OUTSIDE),
    (dict(dates=("08-20", "09-01")), rhy.DAY_UNFRAMED),
    # the dated row after it may stand no more than 45 days before it
    (dict(raw="xv. die Septembris", dates=("09-10", "06-20")),
     rhy.DAY_UNFRAMED),
    # the window's upper bound: heads of 1214 either side, its day in 1215
    (dict(heads=("A.D. 1214.] ", "A.D. 1214.] ")), rhy.DAY_OUTSIDE)])
def test_its_year_is_written_and_its_day_left_where_it_cannot_be_dated(
        tmp_path, kw, why):
    raw = kw.pop("raw", "xv. die Junii")
    year = kw.get("year", 17)
    numeral = {16: "xvj", 17: "xvij"}[year]
    got = _survey(_volume(tmp_path, _stated(f", anno regni nri {numeral}.",
                                            raw=raw), **kw))
    assert _by(got)[STATED] == rhy.STATED_YEAR
    assert got["no_date"][STATED] == why
    assert _cells(got, STATED) == {"regnal_year": str(year)}


def test_a_stated_year_held_by_name_is_left(tmp_path, monkeypatch):
    monkeypatch.setattr(rhy, "HELD", {STATED: "read on its scan"})
    got = _survey(_volume(tmp_path, _stated()))
    assert _by(got)[STATED] == rhy.HELD_BY_NAME and not got["cells"]


@pytest.mark.parametrize("regnal", [17, None])
def test_a_stated_year_already_the_headings_or_none_is_not_asked(tmp_path,
                                                                 regnal):
    got = _survey(_volume(tmp_path, _stated(regnal=regnal)))
    assert _by(got)[STATED] == rhy.UNDATED and not got["cells"]


def test_the_cells_go_through_the_ledger_and_come_back(tmp_path):
    conn = _volume(tmp_path, _stated())
    ledger = tmp_path / "ledger.csv"
    got = _survey(conn)
    assert rhy.apply(conn, got, str(ledger)) == 5
    row = conn.execute("SELECT entry_date, year, month, regnal_year,"
                       " date_confidence FROM entries WHERE id = 2").fetchone()
    assert tuple(row) == ("1215-06-15", 1215, 6, 17, "inferred")
    assert not _survey(conn)["cells"]             # again: nothing to write
    n, _left = rhy.revert(conn, str(ledger))
    assert n == 5
    row = conn.execute("SELECT entry_date, year, month, regnal_year,"
                       " date_confidence FROM entries WHERE id = 2").fetchone()
    assert tuple(row) == (None, None, None, 1, "uncertain")


def test_a_lenient_reading_of_two_years_is_no_reading_of_one(tmp_path):
    """"q'to" is quarto or quinto to the lenient reader: under a heading of 5
    it names {4, 5}, not exactly {5}."""
    got = _survey(_volume(tmp_path, _stated(", anno regni nri q'to."),
                          head=H5, year=5))
    assert _by(got)[STATED] == rhy.STATED_CLAUSE


@pytest.mark.parametrize("before,cls", [("07-30", rhy.STATED_DATED),
                                        ("07-31", rhy.STATED_YEAR)])
def test_the_dated_rows_frame_it_within_45_days(tmp_path, before, cls):
    """15 June is 45 days before 30 July and 46 before 31 July."""
    got = _survey(_volume(tmp_path, _stated(), dates=(before, "08-02")))
    assert _by(got)[STATED] == cls


def test_a_year_from_the_entries_either_side_stays_the_second_slices(tmp_path):
    """A marked year (2) is no stated year: `_judge_undated` judges it, with
    `stated` as without."""
    row = dict(_stated(), mark=rfd.BETWEEN, regnal=16)
    got = _survey(_volume(tmp_path, row))
    assert _by(got)[STATED] == rhy.BETWEEN_WRITTEN
    assert _cells(got, STATED) == {"regnal_year": "17", rfd.FLAG: ""}


def test_a_dated_row_on_both_sides_frames_it(tmp_path):
    """No dated row after it: no frame, however near the one before."""
    rows = [{"text": H17 + " A.D. 1215.] " + _dat("x", "Junii",
                                                  "anno regni nri xvij."),
             "date": "1215-06-10", "raw": "x. die Junii", "regnal": 17},
            _stated(),
            {"text": "J. Dei gra Rex. A.D. 1215.] Sciatis nos dedisse."}]
    got = _survey(_corpus(tmp_path, rows))
    assert _by(got)[STATED] == rhy.STATED_YEAR
    assert got["no_date"][STATED] == rhy.DAY_UNFRAMED


def test_the_next_row_is_not_read_where_the_next_charter_opens_in_its_own(
        tmp_path):
    """The row's own text reaches the next charter's "J. Dei gra": its clause
    ends there, and the next row's opening (a stray "V.") is another
    charter's, never read as the clause's second number."""
    got = _survey(_volume(tmp_path, _stated(", anno regni nri xvij. J. Dei"
                                            " gra Rex."),
                          opening="V. J. Dei gra Rex. "))
    assert _by(got)[STATED] == rhy.STATED_DATED


def test_a_dated_row_before_it_is_asked_too(tmp_path):
    """No dated row before it: no frame, however near the one after."""
    rows = [{"text": H17 + " A.D. 1215.] Sciatis nos dedisse."},
            _stated(),
            {"text": "J. Dei gra Rex. A.D. 1215.] " + _dat(
                "xx", "Junii", "anno r. n. eodem."),
             "date": "1215-06-20", "raw": "xx. die Junii", "regnal": 17}]
    got = _survey(_corpus(tmp_path, rows))
    assert _by(got)[STATED] == rhy.STATED_YEAR
    assert got["no_date"][STATED] == rhy.DAY_UNFRAMED


H1 = ("ROTULUS Chartarum de anno regni Regis Johannis primo. Prima Pars."
      " Memb. 40. J. Di gra Rex. Sciatis nos dedisse.")


def test_a_lone_j_both_readers_read_is_no_primo(tmp_path):
    """The review of 2026-12-10: a clause whose number is lost, before the
    next charter garbled past the cut ("J'. Hi gfa"), reads 1 to both
    readers from its "J'"; under a heading of 1 that would be written."""
    got = _survey(_volume(tmp_path, _stated(", anno regni nri. J'. Hi gfa"
                                            " Rex. Sciatis.", regnal=12),
                          head=H1, year=1))
    assert _by(got)[STATED] == rhy.STATED_LONE_LETTER
    assert not _cells(got, STATED)
    (tmp_path / "primo").mkdir()
    got = _survey(_volume(tmp_path / "primo", _stated(
        ", anno regni nri primo.", regnal=12), head=H1, year=1,
        heads=("A.D. 1199.] ", "A.D. 1199.] ")))
    assert _by(got)[STATED] == rhy.STATED_DATED
    assert _cells(got, STATED)["entry_date"] == "1199-06-15"
