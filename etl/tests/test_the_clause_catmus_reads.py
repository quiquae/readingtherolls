"""A dating clause the stored text misreads, read again in CATMuS's reading of
the same page: where the clause CATMuS prints names the year the entry's day
gives, the count is written as the rest are
(`etl.regnalfromdate.catmus_reads`, 2026-12-08).

The stored texts of these Latin editions are the Archive's djvu reading, which
drops a numeral's minims before its superscript ending ("anno regni nri v."
where the page prints "viijo"), reads "ix°" as "1X?" or "i.", and "xvj" as
"x9vy". CATMuS, a second and independent reading of the same print, was placed
beside each entry on 2026-12-07 (`entry_catmus_pages`). Measured on the served
corpus: where the stored clause and the day already agree and CATMuS's clause
is found by the words before it, CATMuS names the same year 893 times in 917;
among the rows held for an "anno", it names the day's year 160 times and the
years either side 11 and 12."""
import sqlite3

import pytest

from etl import regnalfromdate as rfd


# --- CATMuS's forms of the clerk's number ------------------------------------

@pytest.mark.parametrize("tail,king,year", [
    (" regni nri viijo. p pceptu nr̃m.", "john", 8),      # superscript o
    (" r. ñ. ix°. 9° REX Johi de Ba", "john", 9),          # degree sign
    (" r. ñ. x°vje. Rex Vic", "john", 16),                 # split at its mark
    (" regni nri vije. Libate eisde", "hen3", 7),          # superscript e
    (" T. ñ. vijo. p eunde. 90br. R", "hen3", 7),
    (" regni nri sedo. Confirmato bu", "john", 2),         # a contraction
    (" regni nri primo. Carta Templa", "john", 1),
    (" r. ñ. ij°. P dñm Epm Winton", "hen3", 2),
    (" regni nri ix?", "john", 9),
])
def test_catmus_names_the_clerks_number_in_its_own_forms(tail, king, year):
    assert rfd.catmus_names(tail, king) == year


@pytest.mark.parametrize("tail,king", [
    (" eodem. T. me ipo", "john"),           # "the same year": no number
    (" eod. p eunde", "hen3"),
    (" regni nri. Rex Vic", "john"),         # no number in its three tokens
    (" vj. vij. Rex", "hen3"),               # two numbers: refused
    (" r. ñ. lxxvij. Rex", "hen3"),          # a year Henry III never had
    (" 4° Hen. III. memb. 9.", "hen3"),      # an editors' heading, not a clause
])
def test_catmus_names_nothing_it_cannot_stand_behind(tail, king):
    assert rfd.catmus_names(tail, king) is None


# --- finding the row's own clause on the page --------------------------------

STORED = ("Rex Vic Wiltes salt. Pcipim tibi qd habe fac in festo Pasch"
          " instantis. 'T. me ipo ap Bera. xxviij. die Marc , anno regni ni v.")
RAW = "xxviij. die Marc"
PAGE = ("Rex Baronibz de Scacco salt. Copatate Wiltio de Cantilup anno regni"
        " nri sexto die Venlis pxia pꝯ festu.\n"
        "Rex Vic Wiltes saltm. Pcipim tibi qd habẽ fac in festo Pasch\n"
        "instantis. T. me ipo ap Berã, xxviij. die Marc̃, anno regni\n"
        "nri viijo. p pceptu nĩm.\n")


def _corpus(tmp_path, rows, pages=(), placed=(), catmus=True):
    path = str(tmp_path / "c.db")
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE NOT NULL,
          volume_id INTEGER, monarch_id INTEGER, roll_type_id INTEGER,
          entry_order INTEGER, entry_date TEXT, year INTEGER, month INTEGER,
          date_confidence TEXT, raw_date_text TEXT, entry_text TEXT,
          regnal_year INTEGER, regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (1, 'john');
        INSERT INTO roll_types VALUES (1, 'close');
    """)
    if catmus:
        conn.executescript("""
            CREATE TABLE catmus_pages (volume_id INTEGER, leaf INTEGER,
                                       text TEXT, model TEXT);
            CREATE TABLE entry_catmus_pages (entry_id INTEGER,
                                             volume_id INTEGER,
                                             leaf INTEGER, how TEXT);
        """)
        conn.executemany("INSERT INTO catmus_pages VALUES (?,?,?,'catmus')",
                         pages)
        conn.executemany("INSERT INTO entry_catmus_pages VALUES (?,?,?,"
                         "'anchored')", placed)
    conn.executemany("INSERT INTO entries VALUES (?,?,1,1,1,?,?,?,?,"
                     "'inferred',?,?,NULL,NULL)", rows)
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _row(i=1, slug="writ", order=10, date="1207-03-28", text=STORED, raw=RAW):
    return (i, slug, order, date, int(date[:4]), int(date[5:7]), raw, text)


def test_the_clause_catmus_prints_is_found_by_the_words_before_it(tmp_path):
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, PAGE)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW) == 8
    conn.close()


def test_a_row_whose_date_words_are_not_its_own_is_not_asked(tmp_path):
    # "T. ut supra": the date was carried, so the row has no clause of its
    # own to find on the page
    carried = STORED.replace(RAW, "ut supra")
    conn = _corpus(tmp_path, [_row(text=carried)], pages=[(1, 142, PAGE)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", carried, RAW) is None
    conn.close()


def test_an_entry_placed_on_no_page_is_not_asked(tmp_path):
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, PAGE)], placed=[])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW) is None
    conn.close()


def test_a_corpus_without_catmus_is_not_asked(tmp_path):
    conn = _corpus(tmp_path, [_row()], catmus=False)
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW) is None
    conn.close()


def test_a_page_whose_clauses_match_nothing_gives_nothing(tmp_path):
    other = ("Rex Majori et Ballivis Lond salt. Sciatis qd concessimus.\n"
             "Dat apud Westm vj. die Julii, anno regni nri viijo.\n")
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, other)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW) is None
    conn.close()


def test_two_clauses_as_near_that_read_two_years_give_nothing(tmp_path):
    # the same teste printed twice on the page, once in each year: the words
    # before cannot say which is this row's, so nothing is read
    twice = PAGE + ("instantis. T. me ipo ap Berã, xxviij. die Marc̃, anno"
                    " regni nri ixo. p eunde.\n")
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, twice)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW) is None
    conn.close()


def test_two_clauses_as_near_that_read_one_year_give_it(tmp_path):
    twice = PAGE + ("instantis. T. me ipo ap Berã, xxviij. die Marc̃, anno"
                    " regni nri viijo. p eunde.\n")
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, twice)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW) == 8
    conn.close()


def test_the_clause_may_run_over_the_page_turn(tmp_path):
    # an entry placed across two leaves: both are asked
    first = PAGE.split("instantis.")[0]
    second = "instantis. T. me ipo ap Berã, xxviij. die Marc̃, anno regni nri viijo.\n"
    conn = _corpus(tmp_path, [_row()], pages=[(1, 141, first), (1, 142, second)],
                   placed=[(1, 1, 141), (1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW) == 8
    conn.close()


# --- the survey writes the count where CATMuS names it ------------------------

def test_the_survey_writes_the_count_catmus_names(tmp_path):
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, PAGE)],
                   placed=[(1, 1, 142)])
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_CATMUS] == 1
    assert [(c["slug"], str(c["new"])) for c in got["cells"]] == [
        ("writ", "8"), ("writ", str(rfd.COUNTED))]
    assert all("CATMuS" in c["why"] for c in got["cells"])
    conn.close()


def test_catmus_naming_another_year_than_the_day_leaves_it_held(tmp_path):
    # 28 March 1206 is in 7 John; CATMuS prints 8: two readings of the year
    # disagree, so the row stays held and nothing is written
    conn = _corpus(tmp_path, [_row(date="1206-03-28")], pages=[(1, 142, PAGE)],
                   placed=[(1, 1, 142)])
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_CATMUS] == 0
    assert got["classes"][rfd.ANNO] == 1
    assert got["cells"] == []
    conn.close()


def test_a_written_year_stays_while_catmus_still_gives_it(tmp_path):
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, PAGE)],
                   placed=[(1, 1, 142)])
    conn.execute("UPDATE entries SET regnal_year = 8, regnal_year_from_date = ?",
                 (rfd.COUNTED,))
    conn.commit()
    assert rfd.stale(conn) == []
    # once the page no longer gives it, the counted gate names it
    conn.execute("DELETE FROM entry_catmus_pages")
    conn.commit()
    assert rfd.stale(conn) == [("writ", 8, None)]
    conn.close()


# --- the review's findings (2026-12-08) ---------------------------------------
#
# `-11396` (RLC I, leaf 688) was written from another writ's clause: its own
# clause prints "anno eod.", and CATMuS reads the page's two columns as one
# line, so its own clause's window lost to the Prior of Bath writ's
# "anno viij" at 0.792. A stored clause that says "eodem" is no clause to
# find, and the best match must name the row's own day.

import difflib


def _ratio(a, b):
    return difflib.SequenceMatcher(None, rfd._letters(a), rfd._letters(b)).ratio()


EOD = ("Rex Vic Sumers salt. Pcipim tibi qd habe fac Priori Bathon"
       " T. R. ap Westm, xxv. die Oct, anno eod.")
SIBLING = ("Rex Priori Bathon salt. Mandam vob qd habe fac. T. R. ap Westm,"
           " xxv. die Oct, anno regni nri viijo.\n")


def test_a_stored_clause_that_says_eodem_is_not_asked(tmp_path):
    # the row's own "anno eod." lost its window (the other column read into
    # it), so the only clause the words before it find is the sibling's
    page = SIBLING
    conn = _corpus(tmp_path, [_row(text=EOD, raw="xxv. die Oct",
                                   date="1206-10-25")],
                   pages=[(1, 688, page)], placed=[(1, 1, 688)])
    assert rfd.catmus_reads(conn, 1, "john", EOD, "xxv. die Oct", day=25) is None
    conn.close()


def test_the_best_match_must_name_the_rows_own_day(tmp_path):
    # the page's only near clause is dated the 27th: another writ's
    other = PAGE.replace("xxviij. die Marc̃", "xxvij. die Marc̃")
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, other)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=27) == 8
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=28) is None
    conn.close()


def test_a_date_whose_words_are_not_in_the_text_is_not_asked(tmp_path):
    # the window before the clause still matches the page: only the guard on
    # the printed date words refuses it
    conn = _corpus(tmp_path, [_row(raw="xxviij. die Martii")],
                   pages=[(1, 142, PAGE)], placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=28) == 8
    assert rfd.catmus_reads(conn, 1, "john", STORED, "xxviij. die Martii",
                            day=28) is None
    conn.close()


def test_a_short_window_is_not_matched(tmp_path):
    text = "xij. die Marc anno r. v."
    page = "Rex Vic salt. T. me ipo, xij. die Marc̃, anno regni nri viijo.\n"
    conn = _corpus(tmp_path, [_row(text=text, raw="xij. die Marc")],
                   pages=[(1, 142, page)], placed=[(1, 1, 142)])
    assert len(rfd._letters("xij. die Marc ")) < rfd.CATMUS_LETTERS
    assert rfd.catmus_reads(conn, 1, "john", text, "xij. die Marc",
                            day=12) is None
    conn.close()


def _with_sibling(tmp_path, window, clause):
    page = PAGE + window + "anno " + clause + "\n"
    return _corpus(tmp_path, [_row()], pages=[(1, 142, page)],
                   placed=[(1, 1, 142)])


OWN = "instantis. T. me ipo ap Berã, xxviij. die Marc̃, "
STORED_WINDOW = STORED[STORED.rfind("anno") - rfd.CATMUS_BEFORE:STORED.rfind("anno")]


def _band(page):
    """(best ratio, every ratio) of the page's clauses, as the module sees
    them: the stored window against each CATMuS window."""
    before = rfd._letters(STORED_WINDOW)
    ratios = [difflib.SequenceMatcher(None, before, rfd._letters(w)).ratio()
              for w, _t in rfd._catmus_clauses(page)]
    return max(ratios), ratios


NEAR = "instantis. T. me ipo ap Bera, xxviij. die Marc, "
FAR = "Comiti Sarr salt. T. me ipo ap Wint, xxviij. die Apr, "


def test_a_near_sibling_reading_another_year_refuses(tmp_path):
    # a clause within the near band of the best, reading 9
    page = PAGE + NEAR + "anno regni nri ixo.\n"
    best, ratios = _band(page)
    assert best - rfd.CATMUS_NEAR < ratios[-1] <= best
    conn = _with_sibling(tmp_path, NEAR, "regni nri ixo.")
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=28) is None
    conn.close()


def test_a_far_sibling_reading_another_year_does_not_refuse(tmp_path):
    # a clause well below the best (its window another writ's), reading 9
    page = PAGE + FAR + "anno regni nri ixo.\n"
    best, ratios = _band(page)
    assert rfd.CATMUS_MATCH < ratios[-1] < best - rfd.CATMUS_NEAR
    conn = _with_sibling(tmp_path, FAR, "regni nri ixo.")
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=28) == 8
    conn.close()


def test_a_near_sibling_that_names_nothing_refuses(tmp_path):
    conn = _with_sibling(tmp_path, NEAR, "regni nri. Rex Vic")
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=28) is None
    conn.close()


def test_a_weak_best_match_still_counts(tmp_path):
    # the page's only clause, matched at about 0.7: above CATMUS_MATCH
    page = "Rex Vic salt. T. me ipo apud Beram, xxviij. die Martii, anno regni nri viijo.\n"
    r = _ratio(STORED_WINDOW, "Vic salt. T. me ipo apud Beram, xxviij. die Martii, ")
    assert rfd.CATMUS_MATCH <= r < 0.8, r
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, page)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=28) == 8
    conn.close()


def test_a_poor_best_match_does_not(tmp_path):
    page = "Rex Majori Lond salt. Dat apud Westm xxviij. die Junii, anno regni nri viijo.\n"
    r = _ratio(STORED_WINDOW, "ajori Lond salt. Dat apud Westm xxviij. die Junii, ")
    assert r < rfd.CATMUS_MATCH, r
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, page)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=28) is None
    conn.close()


def test_the_number_must_stand_in_the_clauses_first_three_tokens():
    assert rfd.catmus_names(" regni nri viijo.", "john") == 8
    assert rfd.catmus_names(" de regni nri viijo.", "john") is None


def test_a_catmus_clause_that_says_eodem_names_nothing_even_beside_a_number():
    assert rfd.catmus_names(" eod. ixo. p eunde", "john") is None


def test_a_word_broken_at_a_line_end_is_joined(tmp_path):
    page = PAGE.replace("nri viijo.", "nri vi-\nijo.")
    conn = _corpus(tmp_path, [_row()], pages=[(1, 142, page)],
                   placed=[(1, 1, 142)])
    assert rfd.catmus_reads(conn, 1, "john", STORED, RAW, day=28) == 8
    conn.close()
