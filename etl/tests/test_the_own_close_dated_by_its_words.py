"""A writ's own teste close the parser cut before its month, dated by its own
words: `etl.regnalturnover --cut`, asked by default since 2026-12-15, when
its 10 were written (`--without-own-closes` is a report refusing them).

The cut pass refuses such a row (`_CUT_OWN_CLOSE`, `_CUT_PLACE_CLOSE`): its
stored date text is no false day in the writ's body but the writ's own
"T. me ipso apud X, N. die", the month printed on the next line, which the
parser put at the head of the row below, the next writ. RLC I -02176 reads
"T. me ipo ap Briwtoi., xx. die" and -02177 opens "Sept. Rex Bar..."; its
scan prints "xx. die" / "Sept." (read on 2026-12-15, §12 of
docs/review/2026-12-14-johns-undated-charters-read.md). The day is the
row's, the month the row below's head word, and the year the one in which
the writs either side, dated by their own clauses, frame that day. A month
the frame refutes ("Aug." among writs of 16 and 19 October, -07007) and a
running head read as one ("Au./? JogANN.", -01309) are refused.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import regnalturnover as rt
from etl.regnalfromdate import FLAG

RLC = "close/ia_rotuli-litterarum-clausarum-vol-1"
CHARTERS = "charter/ia_rotulichartarumi00grea"
P = "close-ia_rotuli-litterarum-clausarum-vol-1-"
PC = "charter-ia_rotulichartarumi00grea-"


def _own(text, raw):
    """A writ dated by its own clause: its date text in its own words."""
    return {"raw_date_text": raw, "entry_text": text}


ABOVE = _own("Mandamus vobis quod habere faciatis. T. me ipo apd Windes iij."
             " die Maij.", "iij. die Maij.")
CLOSE = _own("ad respondend nob de valore Tre illius. T. me ipo apd Windes"
             " iij. die", "iij. die .")
BELOW = _own("Maij. p Justic. Rex Willo de Cornhill &c. Mittimus ad te vj."
             " palefridos. T. me ipo apd Windes iij. die Maij.",
             "iij. die Maij.")


def _db(tmp_path, rows, king="john", code=RLC, prefix=P):
    """`rows`: (slug, date, {column: value}) in printed order."""
    path = str(tmp_path / "w.db")
    conn = sqlite3.connect(path)
    conn.executescript(f"""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER, title TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE, volume_id INTEGER,
          roll_type_id INTEGER, monarch_id INTEGER, entry_order INTEGER,
          membrane TEXT, entry_date TEXT, year INTEGER, month INTEGER,
          regnal_year INTEGER, date_confidence TEXT, raw_date_text TEXT,
          entry_text TEXT, is_canonical INTEGER,
          regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (1, '{king}');
        INSERT INTO roll_types VALUES (1, '{code.split("/")[0]}');
        INSERT INTO volumes VALUES (1, '{code}', 1, 'Rolls');
    """)
    for i, (slug, date, more) in enumerate(rows, start=1):
        e = dict(date_confidence="inferred" if date else "uncertain",
                 regnal_year=6, regnal_year_from_date=None if date else 2,
                 monarch_id=1, volume_id=1, roll_type_id=1, entry_order=i,
                 is_canonical=1, membrane="3")
        e.update(more)
        y, m = (int(date[:4]), int(date[5:7])) if date else (None, None)
        cols = dict(id=i, slug=prefix + slug, entry_date=date, year=y,
                    month=m, **e)
        conn.execute(f"INSERT INTO entries ({', '.join(cols)}) VALUES"
                     f" ({', '.join('?' * len(cols))})", list(cols.values()))
    conn.commit()
    conn.close()
    return path


def _open(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _cells(path, **kw):
    """{slug: {column: (old, new)}} as the ledger writes them, and why not."""
    cells, left = rt.cut_proposals(_open(path), held={}, own_closes=True,
                                   **kw)
    by: dict = {}
    for c in cells:
        by.setdefault(c["slug"], {})[c["column"]] = (c["old"], c["new"])
    return by, left


# --- the class ---------------------------------------------------------------

def test_an_own_close_takes_its_day_and_the_month_opening_the_row_below(
        tmp_path):
    # -00703 of RLC I: "T. me ipo apd Windes iij. die" / "Maij. p Justic.",
    # the writs either side of 3 May 1205
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE), ("b", None, CLOSE),
                          ("c", "1205-05-03", BELOW)])
    by, left = _cells(path)
    got = by[P + "b"]
    assert got["entry_date"] == ("", "1205-05-03")
    assert got["year"] == ("", "1205") and got["month"] == ("", "5")
    assert got["date_confidence"] == ("uncertain", "inferred")
    assert got["raw_date_text"] == ("iij. die .", "iij. die Maij.")
    # the regnal year stays the one the rows either side gave it, now
    # counted from the row's own day (as etl.regnalfromdate counts one)
    assert "regnal_year" not in got
    assert got[FLAG] == ("2", "1")
    assert set(by) == {P + "b"} and not left


def test_the_default_dates_the_own_close(tmp_path):
    # the gate and --apply both call the default, so they ask one set
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE), ("b", None, CLOSE),
                          ("c", "1205-05-03", BELOW)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert {c["slug"] for c in cells} == {P + "b"} and not left


def test_without_own_closes_the_own_close_is_refused(tmp_path):
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE), ("b", None, CLOSE),
                          ("c", "1205-05-03", BELOW)])
    cells, left = rt.cut_proposals(_open(path), held={}, own_closes=False)
    assert cells == [] and left[rt._CUT_OWN_CLOSE] == [P + "b"]


def test_a_close_after_apud_whose_month_opens_the_row_below_is_dated(
        tmp_path):
    # -00333: "T. me ipo aj Bristof xiiii. die die" / "Dec. | p Witm de
    # Cantilupo. Rex ...": "aj" is no teste the own-close guard reads, so the
    # place guard refuses it as a cut; its month opens the row below
    close = _own("carriagium & cost. T. me ipo aj Bristof xiiii. die die",
                 "xiiii. die die")
    below = _own("Dec. | p Witm de Cantilupo. Rex S. Vic Linc &c. Precipimus"
                 " tibi. T. me ipo ap Bristoll xiiii. die Dec.",
                 "xiiii. die Dec.")
    above = _own("Mittimus ad te. T. me ipo ap Bristoll xiij. die Dec.",
                 "xiij. die Dec.")
    path = _db(tmp_path, [("a", "1204-12-13", above), ("b", None, close),
                          ("c", "1204-12-14", below)])
    by, left = _cells(path)
    assert by[P + "b"]["entry_date"] == ("", "1204-12-14")
    assert by[P + "b"]["raw_date_text"] == ("xiiii. die die",
                                            "xiiii. die Dec.")


def test_the_year_is_the_one_the_frame_holds_at_the_new_year(tmp_path):
    above = _own("Mittimus. T. me ipo ap Sarr xxx. die Dec.", "xxx. die Dec.")
    close = _own("coput nob ad scacc. T. me ipo ap Sarr ij. die", "ij. die .")
    below = _own("Jan. Rex Vic Wiltes &c. Precipimus tibi. T. me ipo ap Sarr"
                 " iij. die Jan.", "iij. die Jan.")
    path = _db(tmp_path, [("a", "1207-12-30", dict(above, regnal_year=9)),
                          ("b", None, dict(close, regnal_year=9)),
                          ("c", "1208-01-03", dict(below, regnal_year=9))])
    by, _left = _cells(path)
    assert by[P + "b"]["entry_date"] == ("", "1208-01-02")
    assert by[P + "b"]["year"] == ("", "1208")


# --- what stays left ---------------------------------------------------------

def test_a_month_the_writs_either_side_refute_is_refused(tmp_path):
    # -07007: "T. Com ap Walingeford . xix. die" / "Aug. .. . Rex Rico le
    # Dol", among writs of 16 and 19 October 1218
    above = _own("Mandamus vobis. T. Com ap Walingef xvj. die Oct.",
                 "xvj. die Oct.")
    close = _own("illos cent solidos annuos. T. Com ap Walingeford . xix. die",
                 "xix. die .")
    below = _own("Aug. .. . Rex Rico le Dol &c. Sciatis. T. Com ap Westm"
                 " xix. die Octobr.", "xix. die Octobr.")
    path = _db(tmp_path, [("a", "1218-10-16", dict(above, regnal_year=2)),
                          ("b", None, dict(close, regnal_year=2)),
                          ("c", "1218-10-19", dict(below, regnal_year=2))],
               king="hen3")
    by, left = _cells(path)
    assert by == {} and left[rt._CUT_CLOSE_NOT_FRAMED] == [P + "b"]


def test_a_running_head_read_as_a_month_is_refused(tmp_path):
    # -01309: "ij. die [" / "Au./? JogANN. Rex Vic Linc": the running head
    # "[AN. 7° JOHANN." at the row's head, among writs of 3 and 4 November
    above = _own("Mandamus. T. me ipo ap Windesor iij. die Nov.",
                 "iij. die Nov.")
    close = _own("quia Witt Buteri id tenet. T. me ipo ap Windesos. ij. die [",
                 "ij. die [")
    below = _own("Au./? JogANN. Rzx Vie Lint &c. Precipimus tibi.", None)
    after = _own("Mittimus. T. me ipo ap Windesor iiij. die Nov.",
                 "iiij. die Nov.")
    path = _db(tmp_path, [("a", "1205-11-03", dict(above, regnal_year=7)),
                          ("b", None, dict(close, regnal_year=7)),
                          ("c", None, dict(below, regnal_year=7)),
                          ("d", "1205-11-04", dict(after, regnal_year=7))])
    by, left = _cells(path)
    assert by == {} and left[rt._CUT_CLOSE_NO_MONTH] == [P + "b"]
    # among writs of August the frame would admit it: the head refuses it
    above = _own("Mandamus. T. me ipo ap Windesor j. die Aug.", "j. die Aug.")
    after = _own("Mittimus. T. me ipo ap Windesor iij. die Aug.",
                 "iij. die Aug.")
    (tmp_path / "aug").mkdir()
    path = _db(tmp_path / "aug",
               [("a", "1205-08-01", dict(above, regnal_year=7)),
                ("b", None, dict(close, regnal_year=7)),
                ("c", None, dict(below, regnal_year=7)),
                ("d", "1205-08-03", dict(after, regnal_year=7))])
    by, left = _cells(path)
    assert by == {} and left[rt._CUT_CLOSE_NO_MONTH] == [P + "b"]


def test_a_week_is_no_september(tmp_path):
    # Rotuli Chartarum -00707: "j. mercatum ap Cunigeburii j. die i" /
    # "septim." (in septimana, a weekly market): a charter's false day, and
    # "septim" names no month whatever month_of reads at its second letter
    close = _own("concessimus quod habeat j. mercatum apud Cunigeburii j. die"
                 " i", "j. die i")
    below = _own("septim. Et mandatum est Gaufr. T. me ipo ap Rothom v. die"
                 " Juu.", "v. die Juu")
    above = _own("Dedimus. T. me ipo ap Rothom xxiiij. die Maij.",
                 "xxiiij. die Maij.")
    for code, prefix in ((RLC, P), (CHARTERS, PC)):
        where = tmp_path / prefix.rstrip("-")
        where.mkdir()
        path = _db(where, [("a", "1200-05-24", dict(above, regnal_year=2)),
                           ("b", None, dict(close, regnal_year=2)),
                           ("c", "1200-06-05", dict(below, regnal_year=2))],
                   code=code, prefix=prefix)
        by, _left = _cells(path, volumes=(code,))
        assert by == {}, code


def test_no_writ_either_side_dated_by_its_own_clause_dates_nothing(tmp_path):
    # the writ below holds a date text not in its own words: it was given
    # another row's date, so it frames nothing
    given = _own("Maij. Rex &c. Mittimus ad te.", "iij. die Maij.")
    path = _db(tmp_path, [("b", None, CLOSE), ("c", "1205-05-03", given)])
    by, left = _cells(path)
    assert by == {} and left[rt._CUT_CLOSE_NO_FRAME] == [P + "b"]


def test_a_regnal_year_the_count_refutes_is_refused(tmp_path):
    # the rows either side gave it 7, and 3 May 1205 is 6 John
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE),
                          ("b", None, dict(CLOSE, regnal_year=7)),
                          ("c", "1205-05-03", BELOW)])
    by, left = _cells(path)
    assert by == {} and left[rt._CUT_CLOSE_YEAR] == [P + "b"]


def test_a_row_this_pass_dated_frames_no_other(tmp_path):
    # once dated, an own close's date text is not in its own words ("iij.
    # die" ends it, "Maij." opens the row below): no frame for another
    path = _db(tmp_path, [("b", "1205-05-03",
                           dict(CLOSE, raw_date_text="iij. die Maij.",
                                date_confidence="inferred",
                                regnal_year_from_date=1)),
                          ("c", None, _own("Maij. Rex &c. Mittimus ad te. T."
                                           " me ipo apd Windes iiij. die",
                                           "iiij. die .")),
                          ("d", None, _own("Maij. Rex &c. Precipimus.", None))])
    by, left = _cells(path)
    assert by == {}


def test_without_own_closes_is_a_report_of_cut(tmp_path):
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE), ("b", None, CLOSE),
                          ("c", "1205-05-03", BELOW)])
    with pytest.raises(SystemExit):
        rt.main([path, "--without-own-closes"])
    for write in ("--apply", "--write-ledger", "--revert"):
        with pytest.raises(SystemExit):
            rt.main([path, "--cut", "--without-own-closes", write])
    assert rt.main([path, "--cut", "--without-own-closes"]) == 0
    conn = _open(path)
    assert conn.execute("SELECT entry_date FROM entries WHERE slug = ?",
                        (P + "b",)).fetchone()[0] is None


def test_a_close_at_a_place_whose_month_stands_misread_in_it_keeps_it(
        tmp_path):
    # -00206: "T. Dno Cant ap Wigorn xj. die Àug." holds its own month,
    # misread; a month word opening the row below is no month of its own
    close = _own("in aliquo beneficio ecclesiastico. T. Dno Cant ap Wigorn xj."
                 " die Àug.", "xj. die Àug.")
    below = _own("Sept. Rex &c. Precipimus tibi. T. me ipo ap Wigorn xij. die"
                 " Sept.", "xij. die Sept.")
    above = _own("Mittimus. T. me ipo ap Wigorn x. die Sept.", "x. die Sept.")
    path = _db(tmp_path, [("a", "1204-09-10", above), ("b", None, close),
                          ("c", "1204-09-12", below)])
    by, left = _cells(path)
    assert by == {} and left[rt._CUT_PLACE_CLOSE] == [P + "b"]


def test_the_ceiling_is_the_class_measured(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "MAX_CUT_CLOSES", 0)
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE), ("b", None, CLOSE),
                          ("c", "1205-05-03", BELOW)])
    with pytest.raises(rt.TooManyCut):
        _cells(path)


# --- the frame, each bound on its own (the review of 2026-12-15) -------------

def _frame(tmp_path, above_date, below_date, close=CLOSE, below=BELOW,
           above=ABOVE, regnal=6, between=0, name="f"):
    where = tmp_path / name
    where.mkdir()
    rows = []
    if above_date:
        rows.append(("a", above_date, dict(above, regnal_year=regnal)))
    rows += [(f"u{k}", None, _own("Et mandatum est vicecomiti quod habere"
                                  " faciat.", None)) for k in range(between)]
    rows.append(("b", None, dict(close, regnal_year=regnal)))
    rows.append(("c", below_date, dict(below, regnal_year=regnal)))
    if below_date is None:
        rows.append(("d", None, _own("Rex &c. Mittimus ad te.", None)))
    return _cells(_db(where, rows))


def test_a_frame_on_one_side_alone_frames_nothing(tmp_path):
    by, left = _frame(tmp_path, "1205-05-03", None, name="above")
    assert by == {} and left[rt._CUT_CLOSE_NO_FRAME] == [P + "b"]
    by, left = _frame(tmp_path, None, "1205-05-03", name="below")
    assert by == {} and left[rt._CUT_CLOSE_NO_FRAME] == [P + "b"]


@pytest.mark.parametrize("above_date, below_date", [
    ("1205-03-15", "1205-05-03"),   # 49 days after the writ above
    ("1205-05-03", "1205-06-20"),   # 48 days before the writ below
    ("1205-05-14", "1205-05-20"),   # 11 days before the writ above
    ("1205-04-20", "1205-04-24"),   # 9 days after the writ below
])
def test_each_bound_of_the_frame_refuses_alone(tmp_path, above_date,
                                               below_date):
    by, left = _frame(tmp_path, above_date, below_date)
    assert by == {} and left[rt._CUT_CLOSE_NOT_FRAMED] == [P + "b"]


def test_a_week_out_of_order_is_still_framed(tmp_path):
    # -02176: the writ above 20 September, the writ below 19 September
    by, _left = _frame(tmp_path, "1205-05-03", "1205-04-28")
    assert by[P + "b"]["entry_date"] == ("", "1205-05-03")


def test_the_frame_is_sought_ten_rows_and_no_further(tmp_path):
    by, _left = _frame(tmp_path, "1205-05-03", "1205-05-03", between=9,
                       name="ten")
    assert set(by) == {P + "b"}
    by, left = _frame(tmp_path, "1205-05-03", "1205-05-03", between=10,
                      name="eleven")
    assert by == {} and left[rt._CUT_CLOSE_NO_FRAME] == [P + "b"]


def test_a_writ_dated_uncertain_frames_nothing(tmp_path):
    by, left = _frame(tmp_path, "1205-05-03", "1205-05-03",
                      above=dict(ABOVE, date_confidence="uncertain"))
    assert by == {} and left[rt._CUT_CLOSE_NO_FRAME] == [P + "b"]


def test_a_writ_given_another_rows_date_frames_nothing(tmp_path):
    # dated, `inferred`, but its date text is not in its own words: the frame
    # above is a row this pass (or another) gave a date
    given = _own("Maij. Rex &c. Mittimus ad te. T. me ipo apd Windes iij. die",
                 "iij. die Maij.")
    by, left = _frame(tmp_path, "1205-05-03", "1205-05-03", above=given)
    assert by == {} and left[rt._CUT_CLOSE_NO_FRAME] == [P + "b"]


@pytest.mark.parametrize("word", ["septim.", "septima.", "sequenti.",
                                  "secjnt."])
def test_a_body_word_opening_the_row_below_is_no_month(tmp_path, word):
    # among writs of September the frame would admit the day: the word
    # refuses it (Rotuli Chartarum -00707 "j. die i" / "septim.")
    close = _own("concessimus quod habeat j. mercatum. T. me ipo apud"
                 " Cunigeburii j. die .", "j. die .")
    below = _own(f"{word} Et mandatum est Gaufr quod faciat. T. me ipo ap"
                 " Rothom ij. die Sept.", "ij. die Sept.")
    above = _own("Dedimus. T. me ipo ap Rothom xxx. die Aug.",
                 "xxx. die Aug.")
    by, left = _frame(tmp_path, "1200-08-30", "1200-09-02", close=close,
                      below=below, above=above, regnal=2)
    assert by == {} and left[rt._CUT_CLOSE_NO_MONTH] == [P + "b"]


def test_a_charters_close_at_a_place_is_never_dated_so(tmp_path):
    close = _own("concessimus. T. me ipo apud Rothom iij. die .", "iij. die .")
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE), ("b", None, close),
                          ("c", "1205-05-03", BELOW)], code=CHARTERS,
               prefix=PC)
    by, left = _cells(path, volumes=(CHARTERS,))
    assert by == {} and left[rt._CUT_PLACE_CLOSE] == [PC + "b"]


@pytest.mark.parametrize("second", [
    "T. G. fil Pet. Rzx Vic Essex &c. Precipimus tibi quod sine dilacione"
    " facias habere Thome",
    "plena saisina habere faciat. | : | ; Memb. 5. | — .. MAND est Rob de"
    " Monte Sorell quod",
    "plena saisina habere faciat. Memb. 5. Precipimus tibi quod habere"
    " facias Roberto",
])
def test_a_row_holding_a_second_act_is_refused(tmp_path, second):
    # -01384 and -11671 (the review of 2026-12-15): the close is the second
    # act's, and the first heads the row with no day of its own
    close = _own("Rex Vic Sumerset &c. Precipimus tibi quod sine dilacione"
                 f" facias habere Henrico de Sandwic. {second} saisinam de"
                 " terra. T. me ipo apd Windes iij. die", "iij. die .")
    by, left = _frame(tmp_path, "1205-05-03", "1205-05-03", close=close)
    assert by == {} and left[rt._CUT_CLOSE_TWO_ACTS] == [P + "b"]


def test_a_regnal_year_given_by_none_is_refused(tmp_path):
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE),
                          ("b", None, dict(CLOSE, regnal_year=None,
                                           regnal_year_from_date=None)),
                          ("c", "1205-05-03", BELOW)])
    by, left = _cells(path)
    assert by == {} and left[rt._CUT_CLOSE_YEAR] == [P + "b"]


def test_an_anno_its_day_refutes_is_refused(tmp_path):
    # etl.regnalfromdate holds a row whose own "anno" names another year:
    # the count from the new day must be its count too
    close = _own("Precipimus tibi quod debuit anno r. n. vij. T. me ipo apd"
                 " Windes iij. die", "iij. die .")
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE), ("b", None, close),
                          ("c", "1205-05-03", BELOW)])
    by, left = _cells(path)
    assert by == {} and left[rt._CUT_CLOSE_ANNO] == [P + "b"]


def test_the_own_closes_stand_outside_the_writs_ceiling(tmp_path, monkeypatch):
    monkeypatch.setattr(rt, "MAX_CUT_WRITS", 0)
    path = _db(tmp_path, [("a", "1205-05-03", ABOVE), ("b", None, CLOSE),
                          ("c", "1205-05-03", BELOW)])
    by, _left = _cells(path)
    assert set(by) == {P + "b"}
