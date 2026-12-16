"""An "anno" that is no clause of the clerk's: the editors' heading of the
next roll, printed after a writ's teste in the Excerpta e Rotulis Finium
("... xxiiij. die Oct. Anno 4° Hen. III. memb. 9."), names the year after the
writ's own, and a writ printed before it is the last of its roll
(`etl.regnalfromdate.anno_heads_the_next_roll`, 2026-12-07: 11 writs held
for an "anno" since 2026-11-09, dated 2 to 7 days before 28 October)."""
import sqlite3

import pytest

from etl import regnalfromdate as rfd


def _judge(date, clause, raw="xxiij die Oct.", king="hen3", conf="inferred"):
    text = f"T. H. de Burg Justic ap Novum Templum Lond {raw} {clause}"
    return rfd.judge("fine", king, date, conf, text, raw)


# --- the class: the eleven, each as the corpus holds its heading -------------

@pytest.mark.parametrize("date,raw,heading,year", [
    ("1219-10-23", "xxiij die Oct.", "Anno 4° Hen. ILL. memb. 9.", 3),
    ("1222-10-21", "xxj. die Oct.", "Dorset. Anno 7° Hen. III. memb. 10.", 6),
    ("1225-10-24", "xxiiij. die Oct.", "Anno 10° Hen. III. memb. 9. Rex Vié.", 9),
    ("1234-10-21", "xxj. die Oct.", "p W. de Fera? Com Derb. Anno 19° Hen.", 18),
    ("1243-10-25", "xxv. die Octobi.", "Anno 28° Hen. ITF. memb. 11. D.", 27),
    ("1247-10-25", "xxv. die Octobr.",
     "22 32° Hen. HI. A.D. 1247. Anno 32° Hen.", 31),
    ("1249-10-26", "xxvj. die Oct.", "p Pris Mir. P. de Sabaudia. Anno 34° H.", 33),
    ("1250-10-26", "xxvj. die Oct.", "Anno 35° Hen. III. memb. 1. Rex cepi.", 34),
    ("1266-10-26", "xxvj. die Oct.", "Anno 51° Hen. III. memb.9. B.", 50),
    ("1269-10-26", "xxvj. die Octobr.", "Anno 54° Hen. III. memb. 17. No fe DE.", 53),
    ("1271-10-26", "xxvj. die Octobr.", 'Norff". Anno 56° Hen. III. memb. 20. [a.', 55),
])
def test_the_next_rolls_heading_after_a_writ_is_no_clause_of_it(date, raw,
                                                                heading, year):
    text = f"T. R. apud Westm {raw} {heading}"
    assert rfd.anno_heads_the_next_roll(text, raw, "hen3", date) == year
    assert rfd.judge("fine", "hen3", date, "inferred", text, raw) == (
        rfd.ANNO_HEADING, year)


def test_why_they_were_held():
    # the reader reads the king's "III" as the year (here 3), and no reader
    # before this one finds the clerk's number, there being none
    raw = "xxj. die Oct."
    text = f"T. R. apud Westm {raw} Dorset. Anno 7° Hen. III. memb. 10."
    assert rfd.anno_reads(text, raw) != 6
    assert rfd.anno_names(text, raw, "hen3") is None
    assert rfd.anno_reads_to_the_next_writ(text, raw) != 6
    assert rfd.anno_reads_past_its_number(text, raw, "hen3") is None


# --- what the heading is -----------------------------------------------------

@pytest.mark.parametrize("tail,year", [
    (" 4° Hen. III. memb. 9.", 4),
    (" 34° H.", 34),
    (" 4o Hen. III.", 4),          # the scan's degree mark
    (" 4* Hen. III.", 4),
    (" 4^ Hen. III.", 4),
    (" 19° Hen.", 19),
])
def test_a_heading_is_arabic_figures_and_the_king(tail, year):
    assert rfd.is_a_heading(tail, "hen3") == year


@pytest.mark.parametrize("tail", [
    " r. n. iiij. Teste",          # the clerk's own clause
    " 1C. viij. X Sarf Epi.",      # the scan's "r." read "1C."
    " 3€. v. peundeé",
    " 1&, xxxiij\". et ad",
    " xxxiiij. xxv. maré",
    " Hen. III. 4°",               # the king before the number
])
def test_the_clerks_clause_is_no_heading(tail):
    assert rfd.is_a_heading(tail, "hen3") is None


def test_another_kings_heading_is_read_by_nobody():
    assert rfd.is_a_heading(" 4° Edw. I. memb. 9.", "hen3") is None
    assert rfd.is_a_heading(" 4° Hen. III. memb. 9.", "edw1") is None
    assert rfd.is_a_heading(" 4° Hen. III. memb. 9.", "john") is None
    text = "T. R. apud Westm xxiij die Oct. Anno 4° Edw. I. memb. 9."
    assert rfd.anno_heads_the_next_roll(
        text, "xxiij die Oct.", "edw1", "1275-11-16") is None


# --- what stays left ---------------------------------------------------------

def test_a_heading_of_the_writs_own_year_is_left():
    # "Anno 26° Hen. III. P." after a writ of 6 May 1242: a part's heading, or
    # the next roll's after a writ dated a year late; nothing says which
    assert _judge("1242-05-06", "Anno 26° Hen. IIT. P.", raw="vj. die Maii."
                  ) == (rfd.ANNO, None)
    # and a writ dated past the turnover, under its own roll's heading
    assert _judge("1219-10-29", "Anno 4° Hen. III. memb. 9.",
                  raw="xxix. die Oct.") == (rfd.ANNO, None)


def test_a_heading_two_years_on_is_left():
    assert _judge("1219-10-23", "Anno 5° Hen. III. memb. 9.") == (rfd.ANNO, None)


def test_a_heading_of_a_year_before_is_left():
    assert _judge("1219-10-23", "Anno 3° Hen. III. memb. 9.") == (rfd.ANNO, None)


def test_the_writ_must_stand_within_a_fortnight_of_the_next_year():
    # 28 October 1219 begins 4 Henry III
    assert _judge("1219-10-14", "Anno 4° Hen. III. memb. 9.",
                  raw="xiiij. die Oct.") == (rfd.ANNO_HEADING, 3)
    assert _judge("1219-10-13", "Anno 4° Hen. III. memb. 9.",
                  raw="xiij. die Oct.") == (rfd.ANNO, None)
    assert _judge("1219-05-23", "Anno 4° Hen. III. memb. 9.",
                  raw="xxiij. die Maii.") == (rfd.ANNO, None)


def test_every_anno_must_be_a_heading():
    # with no date words in its text every "anno" is the writ's to read, and
    # the clerk's "anno r. n. iij." beside the heading is one the reader
    # stands behind only where it reads the count
    text = "T. H. apud Westm. anno r. n. vj. Anno 4° Hen. III. memb. 9."
    assert rfd.anno_heads_the_next_roll(text, None, "hen3", "1219-10-23") is None
    assert rfd.judge("fine", "hen3", "1219-10-23", "inferred", text, None) == (
        rfd.ANNO, None)


def test_an_uncertain_date_is_not_counted():
    assert _judge("1219-10-23", "Anno 4° Hen. III. memb. 9.",
                  conf="uncertain") == (rfd.UNCERTAIN, None)


def test_no_date_no_count():
    assert rfd.anno_heads_the_next_roll(
        "x Anno 4° Hen. III.", None, "hen3", None) is None
    assert rfd.anno_heads_the_next_roll(
        "x Anno 4° Hen. III.", None, "hen3", "1219-10") is None


# --- the order: no counted entry moves class ---------------------------------

def test_a_clause_an_earlier_reader_takes_keeps_its_class():
    assert _judge("1220-11-22", "anno r. n. v. Teste", raw="xxij. die Nov."
                  ) == (rfd.ANNO_AGREES, 5)


# --- the ledger --------------------------------------------------------------

def test_the_ledger_says_the_anno_was_the_next_rolls_heading(tmp_path):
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
        INSERT INTO monarchs VALUES (1, 'hen3');
        INSERT INTO roll_types VALUES (1, 'fine');
    """)
    conn.execute(
        "INSERT INTO entries VALUES (1,'head',1,1,1,1,'1222-10-21',1222,10,"
        "'inferred','xxj. die Oct.','T. R. apud Westm xxj. die Oct. Dorset."
        " Anno 7° Hen. III. memb. 10.',NULL,NULL)")
    conn.commit()
    conn.row_factory = sqlite3.Row
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_HEADING] == 1
    assert [str(c["new"]) for c in got["cells"]] == ["6", str(rfd.COUNTED)]
    assert all("heading of the next roll" in c["why"] for c in got["cells"])
    conn.close()


# --- the guard: no reader of the clerk's clause reads the heading's king ------

@pytest.mark.parametrize("clause", [
    "Anno 4° Hen. III. memb. 9.",              # the heading alone
    "anno r. n. iij. Anno 4° Hen. III.",       # a clause run on into it
])
def test_no_reader_of_the_clerks_clause_reads_the_headings_king(clause):
    # a writ of 3 Henry III, where "III" read as the year would be the count
    raw = "xxiij die Oct."
    text = f"T. R. apud Westm {raw} {clause}"
    assert rfd.anno_reads(text, raw) is None
    assert rfd.anno_names(text, raw, "hen3") is None
    assert rfd.anno_reads_to_the_next_writ(text, raw) is None
    assert rfd.anno_reads_past_its_number(text, raw, "hen3") is None


def test_a_clerks_clause_beside_a_separate_heading_is_left():
    # two "anno"s, the clerk's ending before the heading begins: the heading
    # is the next roll's, but the clerk's own clause is still unread
    text = ("T. H. apud Westm. anno r. n. vj. per breve de privato sigillo"
            " Anno 4° Hen. III. memb. 9.")
    annos = rfd._annos(text, None)
    assert len(annos) == 2 and rfd.is_a_heading(annos[1].group(1), "hen3") == 4
    assert rfd.anno_heads_the_next_roll(text, None, "hen3", "1219-10-23") is None
    assert rfd.judge("fine", "hen3", "1219-10-23", "inferred", text, None) == (
        rfd.ANNO, None)


def test_the_first_number_reader_refuses_a_heading_too():
    # the review's mutation: without its guard `anno_names` reads the
    # heading's "III" as a first number, 3, a year-3 writ's count
    raw = "xxiij die Oct."
    text = f"T. R. apud Westm {raw} Anno 4° Hen. III. memb. 9. D."
    assert rfd.anno_names(text, raw, "hen3") is None
    assert rfd.judge("fine", "hen3", "1219-10-23", "inferred", text, raw) == (
        rfd.ANNO_HEADING, 3)


@pytest.mark.parametrize("date,raw,heading,year", [
    ("1232-10-27", "xxvij. die Oct.", "Anno 17° He.", 16),      # -00936
    ("1245-10-15", "xv. die Octobr.", "Anno 30° He.", 29),      # -01628
    ("1270-10-25", "xxv. die Octobi.",
     "Salloj. Anno 55? Hen. ITT. memb. 15.", 54),               # 90774-01383
])
def test_a_king_cut_to_he_and_a_degree_read_as_a_query_are_read(date, raw,
                                                                 heading, year):
    # read on their scans (2026-12-07, GAP 2's twenty-sixth run): each prints
    # the writ's teste, a rule, then "Anno 17° Hen. III. memb. 10." (and
    # 30°, 55°); the row's text cuts "Hen." to "He." or reads "°" as "?"
    text = f"T. R. apud Westm {raw} {heading}"
    assert rfd.is_a_heading(rfd._annos(text, raw)[0].group(1), "hen3") == year + 1
    assert rfd.judge("fine", "hen3", date, "inferred", text, raw) == (
        rfd.ANNO_HEADING, year)


@pytest.mark.parametrize("tail", [
    " r. n. xvij. He",            # the clerk's Roman numerals
    " 17° Hereford.",             # a word that begins "He"
    " 17? Herb",
    " 17? Hu.",                   # another word after a degree read "?"
])
def test_he_is_the_king_only_as_a_word_after_figures(tail):
    assert rfd.is_a_heading(tail, "hen3") is None


def test_the_degree_mark_stays_optional():
    # as for "Hen" before (" 19° Hen." and " 34° H." both read), the mark may
    # be lost, so " 17 He." is a heading too; the year after, within a
    # fortnight, is still what a writ must meet to be written
    assert rfd.is_a_heading(" 17 He.", "hen3") == 17


def test_he_is_no_king_for_another_reign():
    raw = "xxv. die Octobr."
    text = f"T. R. apud Westm {raw} Anno 3° He."
    assert rfd.is_a_heading(rfd._annos(text, raw)[0].group(1), "edw1") is None
    assert rfd.judge("fine", "edw1", "1274-11-15", "inferred", text, raw) == (
        rfd.ANNO, None)


@pytest.mark.parametrize("clause", [
    "anno r. n. iij. Anno 4° He.",     # a clause run on into a heading cut
    "anno r. n. iij. Anno 4? Hen.",    # and one whose degree mark is "?"
])
def test_the_guard_sees_the_cut_heading_too(clause):
    raw = "xxiij die Oct."
    text = f"T. R. apud Westm {raw} {clause}"
    assert rfd.anno_reads(text, raw) is None
    assert rfd.anno_names(text, raw, "hen3") is None
