"""The day printed beside an act, read by position from the Archive's djvu
text, written only where a read of the scan confirms it (`etl.ownday`)."""
import csv
import sqlite3

import pytest

from etl import ownday, verify

GRANT_A = ("Grant to Roger le Harpur and his heirs that the four acres in"
           " Wytton in the forest shall be quit of waste and regard for ever")
GRANT_B = ("Grant to Daniel the miller of Kaermerdin that he and his heirs"
           " shall have the mill without the walls rendering five shillings.")
LIKE_C = ("The like to the abbot and convent of Westminster that they shall"
          " have the same liberties in all their lands as the others above.")
GRANT_D = ("Grant to John de Lovetot and his heirs of free warren in all his"
           " demesne lands in Braunford and Dounham in the county of Suffolk.")
GIFT_E = ("Gift to Anketil Mallore and his heirs of the manor of Erdele with"
          " the advowson of the church rendering ten marks yearly therefor.")
ORDER_F = ("Order to pay out of the ferm of their town sixty pounds to"
           " Nicholas de Segrave for the repair of the walls and buildings.")
ADDRESS = "To Walter de Gloucester, escheator beyond Trent."
LIKE_G = ("The like to the sheriffs of the undermentioned counties Kent for"
          " twelve carts each with four horses Surrey and Sussex for twelve.")


def _words(text, x, top, height=40):
    out, at = [], x
    for w in text.split():
        out.append((at, top, at + 18 * len(w), top + height, w))
        at += 18 * len(w) + 20
    return out


def _lines(text, top, per=10):
    ws = text.split()
    return [_words(" ".join(ws[i:i + per]), 500, top + 60 * (i // per))
            for i in range(0, len(ws), per)]


def _xml(pages):
    """An Archive `_djvu.xml` of {leaf: [line]}; a word's coords are left,
    bottom, right, top, as the Archive writes them."""
    out = ["<DjVuXML><BODY>"]
    for n, lines in sorted(pages.items()):
        out.append(f'<OBJECT data="x" usemap="vol_{n:04d}.djvu" width="2000"'
                   ' height="3000"><HIDDENTEXT><PAGECOLUMN><REGION><PARAGRAPH>')
        for line in lines:
            out.append("<LINE>" + "".join(
                f'<WORD coords="{x0},{bottom},{x1},{top}">{t}</WORD>'
                for x0, top, x1, bottom, t in line) + "</LINE>")
        out.append("</PARAGRAPH></REGION></PAGECOLUMN></HIDDENTEXT></OBJECT>")
    out.append("</BODY></DjVuXML>")
    return "\n".join(out)


def _margin(text, top):
    return _words(text, 100, top + 3)


# leaf 10: A beside May 28; B beside May 30; C with no day of its own, under
# May 30; D beside June 4, its row running on into E beside June 24; F
# beside June 29, its row ending with the next writ's address.
# leaf 11: G opens the page with no date beside it.
LEAF_10 = (_lines(GRANT_A, 300) + [_margin("May 28.", 300)]
           + _lines(GRANT_B, 600) + [_margin("May 30.", 600)]
           + _lines(LIKE_C, 900)
           + _lines(GRANT_D, 1200) + [_margin("June 4.", 1200)]
           + _lines(GIFT_E, 1500) + [_margin("June 24.", 1500)]
           + _lines(ORDER_F + " " + ADDRESS, 1800) + [_margin("June 29.", 1800)])
LEAF_11 = _lines(LIKE_G, 300)


@pytest.fixture
def cache(tmp_path):
    d = tmp_path / "gap_cache"
    d.mkdir()
    (d / "testvol_djvu.xml").write_text(_xml({10: LEAF_10, 11: LEAF_11}),
                                        encoding="utf-8")
    return str(d)


ROWS = [
    # slug, text, raw, year, month, regnal
    ("a", GRANT_A, "June 80.", 1233, 6, 17),
    ("b", GRANT_B, "June 80.", 1233, 6, 17),
    ("c", LIKE_C, "June 80.", 1233, 6, 17),
    ("d", GRANT_D + " " + GIFT_E, "June 80.", 1233, 6, 17),
    ("f", ORDER_F + " " + ADDRESS, "June 80.", 1233, 6, 17),
    ("g", LIKE_G, "June 80.", 1233, 6, 17),
    ("other-year", GRANT_B, "June 80.", 1233, 6, 18),
]


def _corpus(path, rows=ROWS, volume="patent/ia_testvol"):
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              title TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          monarch_id INTEGER, volume_id INTEGER, entry_date TEXT,
          year INTEGER, month INTEGER, regnal_year INTEGER,
          raw_date_text TEXT, date_confidence TEXT, entry_text TEXT);
        INSERT INTO monarchs VALUES (1, 'hen3');
    """)
    conn.execute("INSERT INTO volumes VALUES (1, ?, 'Test Rolls (1226-1240)')",
                 (volume,))
    for i, (slug, text, raw, year, month, regnal) in enumerate(rows, 1):
        conn.execute("INSERT INTO entries VALUES (?,?,1,1,NULL,?,?,?,?,"
                     "'uncertain',?)",
                     (i, slug, year, month, regnal, raw, text))
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _seen(path, status="confirmed", printed=None, slugs=None):
    printed = printed or {"a": "May 28.", "b": "May 30.", "c": "May 30.",
                          "d": "June 4.", "f": "June 29.", "g": "June 29.",
                          "other-year": "May 30."}
    rows = [{"slug": s, "volume_code": "patent/ia_testvol", "read_as":
             "June 80.", "printed": printed.get(s, ""), "status": status,
             "decided_by": "test"} for s in (slugs or printed)]
    ownday.write_seen(rows, str(path))
    return ownday.read_seen(str(path))


# --- the reading -------------------------------------------------------------

def test_a_word_keeps_its_top_and_bottom(cache):
    pages = ownday.djvu_pages(f"{cache}/testvol_djvu.xml")
    first = pages[10][0][0]
    assert first[1] == 300 and first[3] == 340      # top above bottom
    assert first[4] == "Grant"


def test_a_margin_date_is_a_short_line_left_of_the_body(cache):
    pages = ownday.djvu_pages(f"{cache}/testvol_djvu.xml")
    got = [t for _top, t in ownday.margin_dates(pages[10])]
    assert got == ["May 28.", "May 30.", "June 4.", "June 24.", "June 29."]
    # a date inside the body is not one
    body = [_words("on May 28 the king granted to the said Roger his", 500, 50)]
    lines = body + _lines(GRANT_A, 300) + [_margin("May 28.", 300)]
    assert ownday.margin_dates(lines) == [(303, "May 28.")]


@pytest.mark.parametrize("text,leaf,date,how", [
    (GRANT_A, 10, "May 28.", "beside"),
    (GRANT_B, 10, "May 30.", "beside"),
    (LIKE_C, 10, "May 30.", "above"),
    (LIKE_G, 10, "June 29.", "page before"),    # the date is leaf 10's
])
def test_an_act_is_under_the_last_date_at_or_above_it(cache, text, leaf,
                                                      date, how):
    pages = ownday.djvu_pages(f"{cache}/testvol_djvu.xml")
    (hit,) = ownday.place(pages, text)
    got = ownday.beside(pages, *hit)
    assert (got["leaf"], got["text"], got["how"]) == (leaf, date, how)


def test_no_date_on_its_page_or_the_page_before_is_none():
    pages = {5: _lines(LIKE_G, 300)}
    (hit,) = ownday.place(pages, LIKE_G)
    assert ownday.beside(pages, *hit) is None


def test_an_opening_held_twice_is_told_apart_by_more_of_it():
    twin = GRANT_A.replace("for ever", "at his manor of Horningdon")
    pages = {1: _lines(GRANT_A, 300), 2: _lines(twin, 300)}
    assert ownday.letters(GRANT_A)[:45] == ownday.letters(twin)[:45]
    assert ownday.place(pages, twin) == [(2, 0, 0)]
    assert ownday.place(pages, GRANT_A) == [(1, 0, 0)]
    # held twice word for word: not placed once
    pages[3] = _lines(GRANT_A, 300)
    assert len(ownday.place(pages, GRANT_A)) == 2


def test_a_short_opening_is_not_looked_for():
    pages = {1: _lines("The like to the same.", 300)}
    assert ownday.place(pages, "The like to the same.") == []


def test_a_trailing_address_is_the_next_writs_and_a_command_is_not():
    assert ownday.own_text(ORDER_F + " " + ADDRESS) == ORDER_F
    whole = ORDER_F + " To the sheriff of York. Order to pay him 10l."
    assert ownday.own_text(whole) == whole
    assert ownday.own_text(ADDRESS) == ADDRESS      # an address alone


# --- the pass ----------------------------------------------------------------

def _survey(tmp_path, cache, **kw):
    name = "-".join(f"{k}{v}" for k, v in sorted(kw.items()) if k == "status")
    conn = _corpus(tmp_path / f"c{name}.db")
    seen = _seen(tmp_path / f"seen{name}.csv", **kw)
    return conn, seen, ownday.survey(conn, seen, ownday.Texts(cache),
                                     printed={})


def test_only_confirmed_single_acts_whose_scan_agrees_are_written(tmp_path,
                                                                  cache):
    _conn, _seen_rows, got = _survey(tmp_path, cache)
    assert sorted(got["written"]) == ["a", "b", "c", "f", "g"]
    assert got["left"] == {"d": ownday.MANY, "other-year": ownday.OTHER_YEAR}
    cells = {(c["slug"], c["column"]): c["new"] for c in got["cells"]}
    assert cells[("a", "entry_date")] == "1233-05-28"
    assert cells[("a", "raw_date_text")] == "May 28."
    assert cells[("a", "month")] == "5"
    assert cells[("a", "date_confidence")] == "inferred"
    assert cells[("g", "entry_date")] == "1233-06-29"
    assert ("g", "month") not in cells               # June stays June
    assert not any(col == "year" for _s, col in cells)


def test_a_proposed_or_rejected_row_writes_nothing(tmp_path, cache):
    _c, _s, got = _survey(tmp_path, cache, status="proposed")
    assert got["cells"] == [] and got["written"] == []
    assert got["left"]["a"] == ownday.UNSEEN
    assert got["read"]["a"]["text"] == "May 28."
    _c, _s, got = _survey(tmp_path, cache, status="rejected")
    assert got["cells"] == [] and got["left"]["a"] == ownday.REJECTED


def test_a_scan_that_prints_another_day_refuses_the_text(tmp_path, cache):
    _c, _s, got = _survey(tmp_path, cache, printed={"c": "May 29."})
    assert got["left"]["c"] == ownday.DISAGREE
    assert got["written"] == []


def test_a_row_dated_or_read_again_since_is_left(tmp_path, cache):
    conn = _corpus(tmp_path / "c.db")
    conn.execute("UPDATE entries SET entry_date = '1233-05-28' WHERE slug='a'")
    conn.execute("UPDATE entries SET raw_date_text = 'May 30.' WHERE slug='b'")
    seen = _seen(tmp_path / "seen.csv")
    got = ownday.survey(conn, seen, ownday.Texts(cache), printed={})
    assert got["left"]["a"] == ownday.DATED
    assert got["left"]["b"] == ownday.MOVED


def test_a_volume_with_no_text_here_is_unread_and_kept(tmp_path, cache):
    conn = _corpus(tmp_path / "c.db", volume="patent/ia_iowa_r2v6")
    seen = _seen(tmp_path / "seen.csv")
    got = ownday.survey(conn, seen, ownday.Texts(cache), printed={})
    assert set(got["left"].values()) == {ownday.UNREAD}
    assert got["unread"] == {s for s, *_ in ROWS}
    assert ownday.identifier_of("patent/ia_iowa_r2v6") is None
    assert ownday.identifier_of("close/ia_X_1307") == "X_1307"


def test_a_day_outside_its_volumes_years_is_left(tmp_path, cache):
    conn = _corpus(tmp_path / "c.db")
    seen = _seen(tmp_path / "seen.csv")
    got = ownday.survey(conn, seen, ownday.Texts(cache),
                        printed={"patent/ia_testvol": (1250, 1260)})
    assert got["written"] == []
    assert got["left"]["a"] == ownday.OUTSIDE


def test_apply_again_and_revert(tmp_path, cache):
    conn = _corpus(tmp_path / "c.db")
    seen = _seen(tmp_path / "seen.csv")
    ledger = str(tmp_path / "own_margin_days.csv")
    texts = ownday.Texts(cache)
    got = ownday.survey(conn, seen, texts, printed={})
    n = ownday.apply(conn, got, ledger)
    assert n == len(got["cells"]) > 0
    row = conn.execute("SELECT entry_date, raw_date_text, month, year,"
                       " date_confidence FROM entries WHERE slug='a'").fetchone()
    assert tuple(row) == ("1233-05-28", "May 28.", 5, 1233, "inferred")
    again = ownday.survey(conn, seen, texts, printed={})
    assert again["written"] == [] and ownday.apply(conn, again, ledger) == 0
    with open(ledger, newline="", encoding="utf-8") as f:
        statuses = {r["status"] for r in csv.DictReader(f)}
    assert statuses == {"acted"}
    put, _left = ownday.revert(conn, ledger)
    assert put == n
    row = conn.execute("SELECT entry_date, raw_date_text, month,"
                       " date_confidence FROM entries WHERE slug='a'").fetchone()
    assert tuple(row) == (None, "June 80.", 6, "uncertain")


def test_the_gate_asks_the_corpus_not_the_ledgers_status(tmp_path, cache,
                                                        monkeypatch):
    conn = _corpus(tmp_path / "c.db")
    seen = _seen(tmp_path / "seen.csv")
    ledger = str(tmp_path / "own_margin_days.csv")
    monkeypatch.setattr(ownday, "LEDGER", ledger)
    ck = verify.Checks()
    verify.check_every_own_margin_day_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.PASS          # nothing written yet
    ownday.apply(conn, ownday.survey(conn, seen, ownday.Texts(cache),
                                     printed={}), ledger)
    ck = verify.Checks()
    verify.check_every_own_margin_day_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    conn.execute("UPDATE entries SET entry_date = NULL WHERE slug = 'a'")
    ck = verify.Checks()
    verify.check_every_own_margin_day_is_still_held(conn, ck)
    assert ck.results[-1][0] == verify.FAIL


def test_the_command_refuses_two_modes_and_no_ledger(tmp_path, cache, capsys):
    db = str(tmp_path / "c.db")
    _corpus(db).close()
    assert ownday.main([db, "--apply", "--revert"]) == 2
    assert ownday.main([db, "--seen", str(tmp_path / "none.csv"),
                        "--cache", cache]) == 2
    seen = tmp_path / "seen.csv"
    _seen(seen, status="proposed")
    assert ownday.main([db, "--seen", str(seen), "--cache",
                        str(tmp_path / "empty")]) == 2
