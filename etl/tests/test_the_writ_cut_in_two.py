"""A writ of the Rotuli Litterarum Clausarum the parser cut at a false day,
asked by `etl.regnalturnover --cut` by default since 2026-12-15, when its 52
were written (`--without-writs` is a report asking the Chartarum alone).

The cut rule was built for the Rotuli Chartarum (§10 of
docs/review/2026-12-14-johns-undated-charters-read.md). Asked of RLC I and
II it would date 77 undated rows; read (§12), 63 are a false day in a writ's
body and two shapes are not: a writ's own teste close whose month the parser
put at the next row's head ("T. me ipso ap' Briwton', xx. die" / "Sept."),
where the row below is the next writ, and an other half that opens the next
writ ("Rex ...") before the date it holds. Both are refused by name here.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import regnalturnover as rt

RLC = "close/ia_rotuli-litterarum-clausarum-vol-1"
P = "close-ia_rotuli-litterarum-clausarum-vol-1-"

CUT = {"raw_date_text": "c die Sci",
       "entry_text": "Mandamus vob q inveniatis x. Monachis de Sco Albano"
                     " equos & necessaria ad veniend ad nos h'c die Sci."}
OTHER = {"raw_date_text": "xviij. die Nov.",
         "entry_text": "Edmundi usque Novum Templum Lond. T. me ipso ap"
                       " Novum Templum London. xviij. die Nov."}
OWN_CLOSE = {"raw_date_text": "xx. die .",
             "entry_text": "et ideo vobis mandamus qd illum inde quietum esse"
                           " faciatis. T. me ipo ap Briwton., xx. die ."}
NEXT_WRIT_WITH_MONTH = {"raw_date_text": "xix. die Sept",
                        "entry_text": "Sept. Rex Baronibus &c. Computate"
                                      " Falkesio. T. me ipo ap Briwton. xix."
                                      " die Sept."}


def _db(tmp_path, rows):
    """`rows`: (slug, date, {column: value}), all of RLC I."""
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
        INSERT INTO monarchs VALUES (1, 'john');
        INSERT INTO roll_types VALUES (1, 'close');
        INSERT INTO volumes VALUES (1, '{RLC}', 1, 'Close Rolls');
    """)
    for i, (slug, date, more) in enumerate(rows, start=1):
        e = dict(date_confidence="inferred" if date else "uncertain",
                 regnal_year=16, regnal_year_from_date=None if date else 2,
                 monarch_id=1, volume_id=1, roll_type_id=1, entry_order=i,
                 is_canonical=1, membrane="3")
        e.update(more)
        y, m = (int(date[:4]), int(date[5:7])) if date else (None, None)
        cols = dict(id=i, slug=P + slug, entry_date=date, year=y, month=m, **e)
        conn.execute(f"INSERT INTO entries ({', '.join(cols)}) VALUES"
                     f" ({', '.join('?' * len(cols))})", list(cols.values()))
    conn.commit()
    conn.close()
    return path


def _open(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def test_the_writ_volumes_are_named_apart_from_the_charters():
    assert set(rt.CUT_WRIT_VOLUMES) == {
        "close/ia_rotuli-litterarum-clausarum-vol-1",
        "close/ia_rotuli-litterarum-clausarum-vol-2"}
    assert not set(rt.CUT_WRIT_VOLUMES) & set(rt.CUT_VOLUMES)


def test_the_default_asks_the_writ_volumes(tmp_path):
    # the gate and --apply both call the default, so they ask one set
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", OTHER)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert {c["slug"] for c in cells} == {P + "a"} and not left


def test_the_charters_alone_do_not_ask_the_writ_volumes(tmp_path):
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", OTHER)])
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_VOLUMES)
    assert cells == [] and not left


def test_a_writ_cut_at_a_false_day_takes_its_other_halfs_date(tmp_path):
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", OTHER)])
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_WRIT_VOLUMES)
    dated = {c["slug"]: c["new"] for c in cells if c["column"] == "entry_date"}
    assert dated == {P + "a": "1214-11-18"} and not left


@pytest.mark.parametrize("own", [
    OWN_CLOSE,
    {"raw_date_text": "xiiii. die die",
     "entry_text": "carriagium & cost. T. me ipo ap Bristoll xiiii. die die."},
    {"raw_date_text": "xxix. die |",
     "entry_text": "salvo jure nro & heredum ipius Edeline. T. H. &c. ap"
                   " Westm, xxix. die |."},
])
def test_a_writs_own_close_whose_month_opens_the_row_below_is_left(tmp_path,
                                                                   own):
    # -02176 (2026-12-15, read on its scan): "T. me ipso ap' Briwton', xx.
    # die" / "Sept."; the row below is the next writ, dated 19 September
    path = _db(tmp_path, [("a", None, own),
                          ("b", "1207-09-19", NEXT_WRIT_WITH_MONTH)])
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_WRIT_VOLUMES,
                                   own_closes=False)
    assert cells == [] and left[rt._CUT_OWN_CLOSE] == [P + "a"]
    # asked by default since 2026-12-15, it is dated by its own words where
    # the writs either side frame its day; here none stands above it
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_WRIT_VOLUMES)
    assert cells == [] and left[rt._CUT_CLOSE_NO_FRAME] == [P + "a"]


def test_a_teste_close_with_no_month_below_is_its_own_close_at_a_place(
        tmp_path):
    # Its date text follows "ap Briwton.,": the writ's own close, the month
    # lost, whatever the row below opens with. The review of 2026-12-15 read
    # 7 of the 52 first proposed so on their scans (-07552 prints "v. die
    # Febr." and was to take the next writ's 6 February).
    path = _db(tmp_path, [("a", None, OWN_CLOSE), ("b", "1214-11-18", OTHER)])
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_WRIT_VOLUMES)
    assert cells == [] and left[rt._CUT_PLACE_CLOSE] == [P + "a"]
    assert rt._CUT_OWN_CLOSE not in left


@pytest.mark.parametrize("own", [
    {"raw_date_text": "xxj. die Áprit.",
     "entry_text": "liberacionem illam eidem Rico hre faciatis. T. H. &c. ap"
                   " Westm. xxj. die Áprit."},
    {"raw_date_text": "i. die p",
     "entry_text": "q's ei dedimus in manerio nostro de M'edefi. T. W. Bri$ ap"
                   " Lutegat i. die p."},
    {"raw_date_text": "xiij. die D'",
     "entry_text": "ponendos in parco suo de Kelewedon T. Hy. ap Westm ,"
                   " xiij. die D'"},
    {"raw_date_text": "xix. die A",
     "entry_text": "illud tenat hre faciatis. 'T. dio Linc Epo ap M'leberg,"
                   " xix. die A."},
])
def test_a_close_after_apud_and_a_place_is_never_a_cut(tmp_path, own):
    path = _db(tmp_path, [("a", None, own), ("b", "1214-11-18", OTHER)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert cells == [] and left[rt._CUT_PLACE_CLOSE] == [P + "a"]


def test_a_false_day_after_a_place_named_in_the_body_is_still_a_cut(tmp_path):
    # "ad veniendum apud Westm hac die Sci" is the body, not a dating clause
    body = {"raw_date_text": "c die Sci",
            "entry_text": "Mandamus vobis qd faciatis eum venire apud Westm"
                          " h'c die Sci."}
    path = _db(tmp_path, [("a", None, body), ("b", "1214-11-18", OTHER)])
    cells, left = rt.cut_proposals(_open(path), held={})
    assert {c["slug"] for c in cells} == {P + "a"} and not left


def test_the_month_below_names_the_own_close_before_the_place_does(tmp_path):
    # a row below opening with a word that is no month leaves the teste to
    # the place test: the month test is asked of the word, not any word
    no_month = {"raw_date_text": "xx. die Julii",
                "entry_text": "Sciatis, qd Rex concessit. T. me ipo ap Ebor,"
                              " xx. die Julii."}
    path = _db(tmp_path, [("a", None, OWN_CLOSE), ("b", "1214-07-20",
                                                    no_month)])
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_WRIT_VOLUMES)
    assert cells == [] and left[rt._CUT_PLACE_CLOSE] == [P + "a"]
    assert rt._CUT_OWN_CLOSE not in left


def test_the_row_whose_other_half_is_a_year_early_is_held_by_name():
    # 1-02889 holds 5 March 1212 under 13 John; leaf 190 prints "anno r. n.
    # xiiij" (the review of 2026-12-15)
    assert P + "02888" in rt.CUT_HELD_BY_NAME
    assert "a year early" in rt.CUT_HELD_BY_NAME[P + "02888"]


def test_a_writs_cells_say_writ(tmp_path):
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", OTHER)])
    cells, _ = rt.cut_proposals(_open(path), held={})
    assert cells and all("cut this writ in two" in c["why"]
                         and "no new writ" in c["why"] for c in cells)


def test_an_other_half_opening_another_writ_before_its_date_dates_nothing(
        tmp_path):
    two = {"raw_date_text": "xx. die Julii",
           "entry_text": "Edmundi usque Novum Templum. p Rege & Justic. Rex"
                         " Vic Norhumbland &c. Precipimus tibi. T. me ipo ap"
                         " Ebor, xx. die Julii."}
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-07-20", two)])
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_WRIT_VOLUMES)
    assert cells == [] and left[rt._CUT_TWO_WRITS] == [P + "a"]


def test_a_row_below_opening_a_new_writ_is_no_other_half(tmp_path):
    new = {"raw_date_text": "xx. die Julii",
           "entry_text": "Rex Vic Linc &c. Scias qd commisimus. T. me ipo ap"
                         " Ebor, xx. die Julii."}
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-07-20", new)])
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_WRIT_VOLUMES)
    assert cells == [] and left[rt._CUT_TWO_WRITS] == [P + "a"]


def test_rex_inside_a_sentence_is_no_writs_opening(tmp_path):
    # "dominus Rex ei mittit" is the body, not the next writ
    body = {"raw_date_text": "xviij. die Nov.",
            "entry_text": "Edmundi usque Novum Templum, sicut dominus Rex ei"
                          " mittit. T. me ipso ap Novum Templum London."
                          " xviij. die Nov."}
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", body)])
    cells, left = rt.cut_proposals(_open(path), held={},
                                   volumes=rt.CUT_WRIT_VOLUMES)
    assert {c["slug"] for c in cells} == {P + "a"}


def test_the_charters_alone_are_a_report_never_a_write(tmp_path, capsys):
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", OTHER)])
    for flag in ("--apply", "--write-ledger", "--revert"):
        with pytest.raises(SystemExit):
            rt.main([path, "--cut", "--without-writs", flag])
    with pytest.raises(SystemExit):
        rt.main([path, "--without-writs"])
    with pytest.raises(SystemExit):       # the opt-in of 2026-12-15 is gone
        rt.main([path, "--cut", "--with-writs"])
    capsys.readouterr()
    assert rt.main([path, "--cut", "--without-writs"]) == 0
    assert "given their other half's date: 0" in capsys.readouterr().out
    assert rt.main([path, "--cut"]) == 0
    assert "given their other half's date: 1" in capsys.readouterr().out
    conn = _open(path)
    assert conn.execute("SELECT entry_date FROM entries WHERE slug = ?",
                        (P + "a",)).fetchone()[0] is None


def test_the_gate_asks_the_writs(tmp_path, monkeypatch):
    from etl import verify
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", OTHER)])
    led = str(tmp_path / "cut.csv")
    monkeypatch.setattr(rt, "CUT_LEDGER", led)
    conn = _open(path)
    gate = verify.check_no_charter_cut_in_two_stands_undated_beside_its_other_half
    ck = verify.Checks()
    gate(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    cells, _ = rt.cut_proposals(conn, held={})
    assert rt.apply_cut(conn, cells, led) == len(cells) > 0
    ck = verify.Checks()
    gate(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    conn.execute("UPDATE entries SET entry_date = NULL WHERE slug = ?",
                 (P + "a",))
    ck = verify.Checks()
    gate(conn, ck)
    assert ck.results[-1][0] == verify.FAIL


def test_more_writs_than_the_class_read_refuses(tmp_path, monkeypatch):
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", OTHER)])
    monkeypatch.setattr(rt, "MAX_CUT_WRITS", 0)
    with pytest.raises(rt.TooManyCut):
        rt.cut_proposals(_open(path), held={}, volumes=rt.CUT_WRIT_VOLUMES)


def test_a_row_given_its_date_by_this_pass_is_no_other_half(tmp_path):
    # W. de Gray's liberate of 28 October 1207 (RLC I -02239 to -02244): one
    # writ cut at each feast-day term. The first round dates the two rows
    # above its close (the row below, and two below through a cut); the row
    # above those must not then take the date the first round wrote, which
    # its other half prints in no words of its own (2026-12-15).
    path = _db(tmp_path, [("a", None, CUT), ("b", None, CUT),
                          ("c", None, CUT), ("d", "1214-11-18", OTHER)])
    led = str(tmp_path / "cut.csv")
    conn = _open(path)
    cells, left = rt.cut_proposals(conn, held={})
    assert {c["slug"] for c in cells} == {P + "b", P + "c"}
    assert left[rt._CUT_TWO_CUTS] == [P + "a"]
    rt.apply_cut(conn, cells, led)
    cells, left = rt.cut_proposals(conn, held={})
    assert cells == [] and left[rt._CUT_OTHER_NOT_ITS_OWN] == [P + "a"]


def test_an_other_half_holding_its_date_in_its_own_words_is_taken(tmp_path):
    # the guard asks the words, not the grade: a parser-dated other half
    # whose clause stands in its text is still taken
    path = _db(tmp_path, [("a", None, CUT), ("b", "1214-11-18", OTHER)])
    assert rt._holds_its_own_date(dict(raw_date_text=OTHER["raw_date_text"],
                                       entry_text=OTHER["entry_text"]))
    assert not rt._holds_its_own_date(dict(raw_date_text="xxviij. die Octobr.",
                                           entry_text=CUT["entry_text"]))
    assert not rt._holds_its_own_date(dict(raw_date_text="",
                                           entry_text=OTHER["entry_text"]))
    cells, _ = rt.cut_proposals(_open(path), held={})
    assert {c["slug"] for c in cells} == {P + "a"}
