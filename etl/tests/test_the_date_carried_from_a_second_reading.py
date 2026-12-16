"""A date on the reading the page collapses, carried from its second reading.

`etl.twindate` dates a canonical row its second reading holds a date for, but
only where the row's OWN margin prints the twin's day and its own page the
twin's year, and its regnal number is the twin's or one its reign never had
that is the twin's with a digit added (run 42 measured why a twin's date is
no witness alone: the two readings of a dated pair agree 82.8%). Each guard
is pinned here by a pair that passes every other one. The page is the
parser's reading (`etl.regnalmisread.page_witness`), stubbed: what it reads
off a page is its own module's to test.
"""
from __future__ import annotations

import csv
import os
import sqlite3

import pytest

from etl import collapsedday, refile, regnalmisread, twindate

CANON = "patent-ia_calendarpatentr08offigoog-04869"
TWIN = "patent-ia_calendarpatentr11offigoog-04210"
TEXT = ("Mandate to the sheriff of York to deliver to Walter de Langeton the"
        " lands late of the said bishop in his bailiwick, with the issues"
        " thereof received since the said lands were taken into the king's"
        " hand")


def _corpus(path, **over):
    """One canonical undated row, its dated twin; `over` sets either side's
    columns (`e_<col>` / `t_<col>`)."""
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL, volume_id INTEGER,
          monarch_id INTEGER, entry_text TEXT, entry_date TEXT, year INTEGER,
          month INTEGER, regnal_year INTEGER, raw_date_text TEXT,
          date_confidence TEXT, source_url TEXT, leaf INTEGER,
          is_canonical INTEGER, regnal_year_from_date INTEGER);
        CREATE TABLE entry_identity (entry_id INTEGER, stable_id TEXT,
                                     is_primary INTEGER);
        CREATE TABLE entry_rereadings (entry_id INTEGER, other_id INTEGER);
        INSERT INTO monarchs VALUES (3, 'edw2'), (4, 'edw3');
        INSERT INTO volumes VALUES (1, 'patent/ia_calendarpatentr08offigoog', 3),
                                   (2, 'patent/ia_calendarpatentr11offigoog', 3);
    """)
    e = dict(id=1, slug=CANON, volume_id=1, monarch_id=3, entry_text=TEXT,
             entry_date=None, year=None, month=4, regnal_year=53,
             raw_date_text="April 4", date_confidence="uncertain",
             source_url="https://archive.org/details/calendarpatentr08offigoog",
             leaf=460, is_canonical=1, regnal_year_from_date=None)
    t = dict(id=2, slug=TWIN, volume_id=2, monarch_id=3, entry_text=TEXT,
             entry_date="1312-04-04", year=1312, month=4, regnal_year=5,
             raw_date_text="April 4", date_confidence="inferred",
             source_url="https://archive.org/details/calendarpatentr11offigoog",
             leaf=455, is_canonical=0, regnal_year_from_date=None)
    for k, v in over.items():
        (e if k.startswith("e_") else t)[k[2:]] = v
    for r in (e, t):
        conn.execute(f"INSERT INTO entries ({', '.join(r)}) VALUES"
                     f" ({', '.join('?' * len(r))})", tuple(r.values()))
    conn.executemany("INSERT INTO entry_identity VALUES (?, 'cpr19.1.1', ?)",
                     [(1, 1), (2, 0)])
    conn.execute("INSERT INTO entry_rereadings VALUES (1, 2)")
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture
def page(monkeypatch):
    """Stub the parser's page reading: every row's page prints `page.year`."""
    class P:
        year, why, calls = 1312, None, []
    def witness(conn, undated, pages_for, one_year_pages=False):
        P.calls.append(one_year_pages)
        return {e["id"]: (P.year, P.why) for e, *_ in undated}
    monkeypatch.setattr(regnalmisread, "page_witness", witness)
    return P


def _beside(leaf, text, raw):
    """The day pass's reader, stubbed: the day the row carries is printed
    level with the act. The reader itself is read over real TSV pages by
    the guard-8 tests at the foot of this file."""
    return {"why": collapsedday.OWN_DAY, "level": True, "lost_beside": True}


def _survey(conn, tmp_path, **kw):
    aalt = tmp_path / "aalt"
    aalt.mkdir(exist_ok=True)
    kw.setdefault("seen_days", {})
    kw.setdefault("seen_pages", {})
    kw.setdefault("days_for", lambda ident: _beside)
    return twindate.survey(conn, cache=str(tmp_path), aalt=str(aalt),
                           pages_for=lambda ident: [], **kw)


def _cells(got):
    return {(c["column"], c["old"], c["new"]) for c in got["cells"]}


def test_a_row_whose_own_print_names_the_twins_day_and_year_is_dated(
        tmp_path, page):
    got = _survey(_corpus(tmp_path / "r.db"), tmp_path)
    assert got["slugs"] == [CANON] and got["carried"] == {CANON: TWIN}
    assert _cells(got) == {("entry_date", "", "1312-04-04"),
                           ("year", "", "1312"),
                           ("date_confidence", "uncertain", "inferred"),
                           ("regnal_year", "53", "5")}
    assert page.calls == [True]          # a page printing two years refuses


def test_apply_writes_through_a_ledger_and_revert_puts_it_back(
        tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    ledger = str(tmp_path / "twin_dates.csv")
    got = _survey(conn, tmp_path)
    assert twindate.apply(conn, got, ledger) == 4
    row = conn.execute("SELECT entry_date, year, regnal_year, date_confidence"
                       " FROM entries WHERE slug = ?", (CANON,)).fetchone()
    assert tuple(row) == ("1312-04-04", 1312, 5, "inferred")
    assert _survey(conn, tmp_path)["cells"] == []      # again: nothing
    held = refile.entries_held(conn, ledger, later=())
    assert held["written"] == [CANON]
    assert twindate.twins_moved(conn, ledger) == []
    n, left = twindate.revert(conn, ledger)
    assert n == 4 and not left
    row = conn.execute("SELECT entry_date, year, regnal_year, date_confidence"
                       " FROM entries WHERE slug = ?", (CANON,)).fetchone()
    assert tuple(row) == (None, None, 53, "uncertain")


def test_a_twin_whose_date_moved_since_is_named(tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    ledger = str(tmp_path / "twin_dates.csv")
    twindate.apply(conn, _survey(conn, tmp_path), ledger)
    conn.execute("UPDATE entries SET entry_date = '1312-04-05' WHERE slug = ?",
                 (TWIN,))
    assert twindate.twins_moved(conn, ledger) == [CANON]


@pytest.mark.parametrize("over, why", [
    ({"e_entry_text": TEXT[:60]}, twindate.ONE_WRIT),
    ({"t_date_confidence": "uncertain"}, twindate.TWIN_UNSURE),
    ({"e_raw_date_text": None}, twindate.NO_DAY),
    ({"e_raw_date_text": "April 5"}, twindate.OTHER_DAY),
    ({"t_entry_date": "1312-04-05"}, twindate.OTHER_DAY),
    ({"e_regnal_year": 14}, twindate.REGNAL_OTHER),      # a year it had
    ({"e_regnal_year": 15}, twindate.REGNAL_OTHER),      # 5, digit added, had
    ({"e_regnal_year": 7}, twindate.REGNAL_OTHER),
    ({"e_regnal_year": 64}, twindate.REGNAL_OTHER),      # never had, no 5 in it
    ({"t_regnal_year": 6}, twindate.REGNAL_DAY),
    ({"e_monarch_id": 4}, twindate.REGNAL_DAY),          # another king's year
    ({"t_regnal_year_from_date": 1}, twindate.REGNAL_COUNTED),
    ({"e_regnal_year_from_date": 1}, twindate.REGNAL_OTHER),
])
def test_each_guard_refuses_alone(tmp_path, page, over, why):
    got = _survey(_corpus(tmp_path / "r.db", **over), tmp_path)
    assert got["cells"] == [] and got["classes"] == {why: 1}


def test_a_number_its_reign_never_had_is_the_twins_with_a_digit_added():
    assert twindate.digit_added(53, 5) and twindate.digit_added(57, 7)
    assert not twindate.digit_added(5, 5) and not twindate.digit_added(135, 5)
    assert not twindate.digit_added(52, 6)
    assert twindate.never_had("edw2", 53, 4, 4)
    assert twindate.never_had("edw3", 57, 2, 27)
    assert not twindate.never_had("edw2", 15, 4, 4)
    assert not twindate.never_had("edw3", 51, 2, 27)
    # the readeption: 49 Henry VI gives 1470, though his reign "ends" 1461
    assert not twindate.never_had("hen6", 49, 11, 1)


def test_the_longer_texts_share_decides_one_writ():
    words = " ".join(f"word{chr(97 + i)}" for i in range(10))
    assert twindate.share_of_longer(words, words) == 1
    assert twindate.share_of_longer(words, words + " extra extra") \
        == twindate.Fraction(10, 12)
    assert twindate.share_of_longer(words, words + " extra extra extra") \
        < twindate.SHARE


def test_a_year_from_the_rows_either_side_becomes_the_year_its_date_gives(
        tmp_path, page):
    conn = _corpus(tmp_path / "r.db", e_regnal_year=5,
                   e_regnal_year_from_date=twindate.BETWEEN)
    got = _survey(conn, tmp_path)
    assert ("regnal_year_from_date", "2", "1") in _cells(got)
    assert not any(c["column"] == "regnal_year" for c in got["cells"])


def test_a_day_ending_in_3_or_8_in_two_google_scans_waits_for_its_crop(
        tmp_path, page):
    conn = _corpus(tmp_path / "r.db", e_raw_date_text="April 8",
                   t_raw_date_text="April 8", t_entry_date="1312-04-08")
    assert _survey(conn, tmp_path)["classes"] == {twindate.HELD_38: 1}
    got = _survey(conn, tmp_path, seen_days={CANON: 8})
    assert got["slugs"] == [CANON]
    assert _survey(conn, tmp_path, seen_days={CANON: 3})["slugs"] == []


def test_the_page_must_print_the_twins_year(tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    page.year = 1812                     # a printed 3 read as 8
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [CANON]
    assert "read 1812, its hundreds digit misread" in got["cells"][0]["why"]
    page.year = 1311
    got = _survey(conn, tmp_path)
    assert got["slugs"] == [] and list(got["classes"])[0].startswith(
        twindate.PAGE)


def test_a_page_the_parser_reads_no_year_on_may_be_read_on_its_scan(
        tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    page.year, page.why = None, regnalmisread._HELD_NO_YEAR
    assert _survey(conn, tmp_path)["slugs"] == []
    seen = {("calendarpatentr08offigoog", 460): 1312}
    assert _survey(conn, tmp_path, seen_pages=seen)["slugs"] == [CANON]
    assert _survey(conn, tmp_path, seen_pages={
        ("calendarpatentr08offigoog", 460): 1311})["slugs"] == []
    page.why = regnalmisread._HELD_TWO_YEARS   # never stood in for
    assert _survey(conn, tmp_path, seen_pages=seen)["slugs"] == []


def test_a_row_the_parser_cannot_find_takes_no_page_reading(tmp_path, page):
    """Where the parser no longer reads the row as stored, its stored leaf is
    unproved, so no reading of that leaf stands in (the review, 2026-12-06)."""
    conn = _corpus(tmp_path / "r.db")
    page.year, page.why = None, regnalmisread._HELD_NOT_READ
    seen = {("calendarpatentr08offigoog", 460): 1312}
    assert _survey(conn, tmp_path, seen_pages=seen)["slugs"] == []


def test_a_revert_leaves_a_row_a_later_pass_partly_moved_whole(
        tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    ledger = str(tmp_path / "twin_dates.csv")
    twindate.apply(conn, _survey(conn, tmp_path), ledger)
    conn.execute("UPDATE entries SET entry_date = '1312-04-05' WHERE slug = ?",
                 (CANON,))                # the day pass moved its day
    conn.commit()
    n, left = twindate.revert(conn, ledger)
    assert n == 0 and len(left) == 4 and all(CANON in line for line in left)
    row = conn.execute("SELECT entry_date, year, regnal_year, date_confidence"
                       " FROM entries WHERE slug = ?", (CANON,)).fetchone()
    assert tuple(row) == ("1312-04-05", 1312, 5, "inferred")


def test_a_volume_with_no_cached_page_is_kept_not_withdrawn(tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    page.year, page.why = None, regnalmisread._HELD_NO_PAGE
    got = _survey(conn, tmp_path)
    assert got["unread"] == [CANON] and got["cells"] == []


def _write_csv(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def test_a_date_put_back_or_a_hold_names_the_row_and_refuses_it(
        tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    aalt = tmp_path / "aalt"
    aalt.mkdir()
    _write_csv(aalt / "some_days.csv", [dict(
        table="entries", slug=CANON, column="entry_date", old="",
        new="1312-04-04", status="withdrawn")])
    assert _survey(conn, tmp_path)["classes"] == {twindate.PUT_BACK: 1}
    _write_csv(aalt / "some_days.csv", [dict(   # undated on purpose
        table="entries", slug=CANON, column="entry_date", old="1312-04-04",
        new="", status="acted")])
    assert _survey(conn, tmp_path)["classes"] == {twindate.PUT_BACK: 1}
    os.remove(aalt / "some_days.csv")
    _write_csv(aalt / "a_day_held.csv", [dict(slug=CANON, status="confirmed")])
    assert _survey(conn, tmp_path)["classes"] == {twindate.HELD: 1}
    _write_csv(aalt / "a_day_held.csv", [dict(slug=CANON, status="rejected")])
    assert _survey(conn, tmp_path)["slugs"] == [CANON]


def test_a_pair_that_is_no_rereading_or_has_two_dated_twins_is_refused(
        tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    conn.execute("DELETE FROM entry_rereadings")
    assert _survey(conn, tmp_path)["classes"] == {twindate.NOT_PAIRED: 1}
    conn = _corpus(tmp_path / "s.db")
    conn.execute("INSERT INTO entries (id, slug, volume_id, monarch_id,"
                 " entry_text, entry_date, raw_date_text, date_confidence,"
                 " is_canonical) VALUES (3, 'third', 2, 3, ?, '1312-04-04',"
                 " 'April 4', 'inferred', 0)", (TEXT,))
    conn.execute("INSERT INTO entry_identity VALUES (3, 'cpr19.1.1', 0)")
    assert _survey(conn, tmp_path)["classes"] == {twindate.TWO_TWINS: 2}


def test_a_papal_letter_is_refused(tmp_path, page):
    conn = _corpus(tmp_path / "r.db")
    conn.execute("UPDATE volumes SET volume_code = 'papal/ia_calendarofentrie02lond'"
                 " WHERE id = 1")
    assert _survey(conn, tmp_path)["classes"] == {twindate.PAPAL: 1}


def test_the_command_refuses_both_flags_and_a_missing_cache(tmp_path, capsys):
    db = str(tmp_path / "r.db")
    _corpus(db).close()
    assert twindate.main([db, "--apply", "--revert"]) == 2
    assert twindate.main([db, "--cache", str(tmp_path / "nowhere")]) == 2
    assert "no Tesseract cache" in capsys.readouterr().err


# Guard 8: the day printed beside the act, read by its position on the
# canonical row's own leaf (run 43's review). The page year is still the
# stubbed `page`; the day is the day pass's own reader over a TSV page in
# the cache, margin at x 10, body at x 500, the words 60 px apart.

HEAD = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
        "\twidth\theight\tconf\ttext")
ACT = [(2, 500, 332, "Mandate to the sheriff of York to deliver to Walter"),
       (2, 500, 372, "de Langeton the lands late of the said bishop in his"),
       (2, 500, 412, "bailiwick, with the issues thereof received since"),
       (2, 500, 452, "the said lands were taken into the king's hand.")]
ABOVE = [(2, 500, 132, "Grant to John de Ireland of the keeping of the"),
         (2, 500, 172, "castle of Scarborough during pleasure.")]


def _tsv(lines):
    """lines: (block, x, y, text) -> a Tesseract TSV in the order given."""
    rows, seen = [HEAD], {}
    for block, x, y, text in lines:
        seen[block] = seen.get(block, 0) + 1
        for i, word in enumerate(text.split()):
            rows.append(f"5\t1\t{block}\t1\t{seen[block]}\t{i + 1}"
                        f"\t{x + 60 * i}\t{y}\t50\t30\t95\t{word}")
    return "\n".join(rows) + "\n"


def _leaf(tmp_path, margin, body=ABOVE + ACT):
    """Leaf 460 of the canonical's scan, where `_corpus` files the row."""
    (tmp_path / "calendarpatentr08offigoog_leaf460.tsv").write_text(
        _tsv([(1, 10, 100, "1312.")] + margin + body))


def _read(tmp_path):
    return _survey(_corpus(tmp_path / "r.db"), tmp_path, days_for=None)


def test_the_day_printed_level_with_the_act_carries_it(tmp_path, page):
    """`April 4.` level with the mandate's first line, `York.` printed under
    it: the place under the date is margin text that is no date, and a day
    level with the act stands beside it all the same."""
    _leaf(tmp_path, [(1, 10, 140, "April 4."), (1, 10, 340, "April 4."),
                     (1, 10, 380, "York.")])
    got = _read(tmp_path)
    assert got["slugs"] == [CANON], got["classes"]


def test_a_row_carrying_another_acts_day_is_refused(tmp_path, page):
    """The margin read ahead of the body: the grant above is `April 4.`, the
    mandate is printed beside `April 6.`, and both readings of the mandate
    carry the grant's day. The twin agreeing is no witness."""
    _leaf(tmp_path, [(1, 10, 140, "April 4."), (1, 10, 340, "April 6.")])
    got = _read(tmp_path)
    assert got["slugs"] == [] and got["cells"] == []
    assert got["classes"] == {twindate.DAY + collapsedday.PAGE_DAY: 1}


def test_a_day_from_above_beside_margin_text_that_is_no_date_is_refused(
        tmp_path, page):
    """The mandate prints no day the reader can read, only `Apr1l6:` level
    with it, which may be its own date lost: the day above is not taken."""
    _leaf(tmp_path, [(1, 10, 140, "April 4."), (1, 10, 340, "Apr1l6:")])
    got = _read(tmp_path)
    assert got["slugs"] == []
    assert got["classes"] == {twindate.DAY + twindate.DAY_LOST: 1}


def test_a_day_from_above_with_nothing_beside_the_act_carries_it(
        tmp_path, page):
    """The calendar's convention: an act printing no day of its own is of
    the day above, where nothing else stands in the margin beside it."""
    _leaf(tmp_path, [(1, 10, 140, "April 4.")])
    got = _read(tmp_path)
    assert got["slugs"] == [CANON], got["classes"]


def test_an_act_the_reader_cannot_find_on_its_leaf_is_refused(
        tmp_path, page):
    _leaf(tmp_path, [(1, 10, 140, "April 4.")], body=ABOVE)
    got = _read(tmp_path)
    assert got["slugs"] == []
    assert got["classes"] == {twindate.DAY + collapsedday.NOWHERE: 1}


def test_a_volume_with_no_leaf_in_the_cache_is_refused_by_the_day_too(
        tmp_path, page):
    """The page stub passes, so only guard 8 can refuse: it never takes a
    day it could not read."""
    got = _read(tmp_path)
    assert got["slugs"] == []
    assert got["classes"] == {twindate.DAY + collapsedday.NO_PAGE: 1}
    got = _survey(_corpus(tmp_path / "s.db"), tmp_path,
                  days_for=lambda ident: None)
    assert got["classes"] == {twindate.DAY + collapsedday.NO_PAGE: 1}


def test_the_day_is_asked_of_the_canonical_rows_own_scan_and_leaf(
        tmp_path, page):
    asked = []

    def days_for(ident):
        asked.append(ident)
        return lambda leaf, text, raw: (asked.append((leaf, raw, text[:8]))
                                        or _beside(leaf, text, raw))
    got = _survey(_corpus(tmp_path / "r.db"), tmp_path, days_for=days_for)
    assert got["slugs"] == [CANON]
    assert asked == ["calendarpatentr08offigoog", (460, "April 4", TEXT[:8])]


# Found by the review of guard 8 (2026-12-06): with the margin at x 10 and
# the body at x 500 any split between passed, the next leaf was never asked
# for, and two of the reader's refusals were pinned by nothing.

def test_the_column_split_is_the_one_the_parser_used(tmp_path, page):
    """The parser splits this lone page at x 400 (its fallback): `April 6.`
    at x 320 is margin, the body at x 420. A split of 300 would read the
    date as body and judge the act by the day above."""
    shifted = [(block, 420, y, text) for block, _, y, text in ABOVE + ACT]
    _leaf(tmp_path, [(1, 10, 140, "April 4."), (1, 320, 340, "April 6.")],
          body=shifted)
    got = _read(tmp_path)
    assert got["classes"] == {twindate.DAY + collapsedday.PAGE_DAY: 1}


def _overleaf(tmp_path, year: str):
    (tmp_path / "calendarpatentr08offigoog_leaf460.tsv").write_text(
        _tsv([(1, 10, 100, "1312."), (1, 10, 140, "April 2.")] + ABOVE))
    (tmp_path / "calendarpatentr08offigoog_leaf461.tsv").write_text(
        _tsv([(1, 10, 100, year), (1, 10, 340, "April 4.")] + ACT))


def test_an_act_printed_on_the_next_leaf_under_the_twins_year_carries_it(
        tmp_path, page):
    _overleaf(tmp_path, "1312.")
    got = _read(tmp_path)
    assert got["slugs"] == [CANON], got["classes"]


def test_on_the_next_leaf_under_another_year_it_is_refused(tmp_path, page):
    """Guard 7 read the year of the leaf the row is filed under; overleaf,
    the year above the act is asked here."""
    _overleaf(tmp_path, "1313.")
    got = _read(tmp_path)
    assert got["classes"] == {twindate.DAY + twindate.OVERLEAF: 1}


def test_a_leaf_printing_no_day_near_the_act_is_refused(tmp_path, page):
    _leaf(tmp_path, [])
    got = _read(tmp_path)
    assert got["classes"] == {twindate.DAY + collapsedday.NO_DAY_PRINTED: 1}


def test_an_act_beside_a_date_the_parser_cannot_read_is_refused(
        tmp_path, page):
    """`Apr.6.` wants the space after its point that the parser's margin
    date needs: the act is beside it, not under the `April 4.` above."""
    _leaf(tmp_path, [(1, 10, 140, "April 4."), (1, 10, 340, "Apr.6.")])
    got = _read(tmp_path)
    assert got["classes"] == {twindate.DAY + collapsedday.BESIDE_UNREAD: 1}
