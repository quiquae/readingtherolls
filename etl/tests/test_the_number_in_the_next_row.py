"""A dating clause the parser cut in two: the row ends "anno regni nostri"
with no number, and the clerk's number opens the next row ("primo. Johannes
Dei gratia ...", "ctavo. p Pli de Lucy."). Where that number is the year the
writ's day gives, the count is written as the rest are
(`etl.regnalfromdate.anno_continues_in_the_next_row`, 2026-12-07: 31 entries
held for an "anno", Rotuli Chartarum 20, Rotuli Litterarum Clausarum I 11)."""
import sqlite3

import pytest

from etl import regnalfromdate as rfd


def _text(clause, raw="xiiij die Julii"):
    return f"Dat' p manü H. Cant Archiepi apud Rothomag {raw} anno {clause}"


def _judge(date, clause, following, king="john", raw="xiiij die Julii"):
    return rfd.judge("charter", king, date, "inferred", _text(clause, raw), raw,
                     following=following)


# --- the class: the shapes the corpus holds ----------------------------------

@pytest.mark.parametrize("date,king,clause,following,year", [
    # Rotuli Chartarum: the number alone opens the next row
    ("1199-07-14", "john", "regni nfi.", "primo. }Joh’s Di gfa Ic. Sciatis", 1),
    ("1200-05-30", "john", "regni nfi.", "sedo. Carr burgnsia K gf", 2),
    ("1200-06-05", "john", "regni nfi.", "secundo. Jorfs Bi gfa 75. Sciatis", 2),
    ("1214-09-13", "john", "regni nri.", "sextodecimo. Jn cedula. J. Dei", 16),
    # two ordinal words that make one
    ("1214-11-22", "john", "regni nfi.", "sexto decimo. MemI). 6. continuat.", 16),
    # Rotuli Litterarum Clausarum I: a cut word joined to the next row's first
    ("1206-05-22", "john", "regni nii o.", "ctavo. p Pli de Lucy. Rrx Daniet", 8),
    ("1217-03-15", "hen3", "regii nti p.", "mo. | p düm Wintoü Epm. Rzx", 1),
    ("1217-04-25", "hen3", "regni nfi p.", "imo. Rxx Majori * Batlis suis", 1),
    ("1217-10-29", "hen3", "regni nfi s.", "cdo. cótrab?e. Rrzx Msjori", 2),
    # a Roman numeral
    ("1207-04-05", "john", "regni nfi.", "viij?. Rrx Baf de Scacco 416.", 8),
    ("1207-10-27", "john", "7. fi.", "ix*. p Ric de Marisco. Rzx Baf", 9),
    ("1207-05-06", "john", "regni nii.", "Octavo. p Justic. Rrzx W.'Thaurt", 8),
])
def test_the_number_the_next_row_opens_with_is_the_clause_s(date, king, clause,
                                                            following, year):
    assert rfd.anno_continues_in_the_next_row(
        _text(clause), "xiiij die Julii", king, following) == year
    assert _judge(date, clause, following, king=king) == (rfd.ANNO_NEXT_ROW,
                                                          year)


def test_without_the_next_row_it_stays_held():
    assert _judge("1199-07-14", "regni nfi.", None) == (rfd.ANNO, None)


# --- what is no continuation -------------------------------------------------

def test_another_year_opening_the_next_row_is_left():
    # the charters of November 1200 whose next row reads "primo": their day
    # gives 2, so the date is the doubtful part, never written over
    assert _judge("1200-11-12", "regni nfi.", "primo. _ _ Joti ES Di gra") == (
        rfd.ANNO, None)


@pytest.mark.parametrize("following", [
    "qui ad R. ptinét de catallis",      # a suspension: "qui" is no quinto
    "Joh’s Di gfa Rex",                  # a charter's own opening
    "Sexaginta capones",                 # a number no year of the reign
    "Et mand est Vic Ebor.",
    "",
])
def test_a_word_that_is_no_ordinal_reads_nothing(following):
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john", following) is None


def test_two_numbers_that_make_none_are_refused():
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john", "primo secundo.") is None


@pytest.mark.parametrize("following", [
    "x. vj. Rex Vic",                    # a numeral split at its superscript
    "sexto. xvj. Rex",                   # a word and a numeral
])
def test_a_numeral_beside_a_number_is_refused(following):
    # each would read 16, a year-16 date's count, if joined
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john", following) is None
    assert _judge("1214-11-22", "regni nfi.", following) == (rfd.ANNO, None)


def test_an_ordinal_word_no_reign_had_is_no_continuation():
    # John had 17 years: "vicesimo" is none of them
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john", "vicesimo. Rex") is None


@pytest.mark.parametrize("following,number", [
    ("xv. J. Dei gfa Rex Angt", 15),
    ("xviij®. J. Di gfa Rex T,c. Sciatis", 18),   # charter -01492's next row
])
def test_the_next_charters_initial_is_no_number(following, number):
    # "J." is John's initial, a letter alone, never a Roman 1: the first
    # version joined "xviij" and "J" into 19, and "xv" and "J" into 16, a
    # year-16 day's count. Read alone, the clause's own number stands, and
    # a year-16 day holds the entry
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john", following) == number
    assert _judge("1214-11-22", "regni nfi.", following) == (rfd.ANNO, None)


@pytest.mark.parametrize("date,following", [
    ("1199-07-14", "J. Dei gratia Rex"),          # 1 John: an initial
    ("1199-07-14", "i prim Carta Templariorum"),   # a stray letter
    ("1203-07-14", "v. Rex Vic Ebor"),            # 5 John: a letter alone
    ("1199-07-14", "Pro civibus London"),         # "pro" a contraction of primo
    ("1202-07-14", "quo warranto"),               # "quo" of quarto
    ("1210-07-14", "duo tonelli vini"),           # "duo" of duodecimo
    ("1200-07-14", "Sco Edmundo"),                # "Sco" of secundo
    ("1207-11-14", "no. Rex"),                    # two letters: no contraction
    ("1208-11-14", "do. Rex"),
])
def test_an_initial_or_a_word_that_runs_on_is_no_number(date, following):
    # the review's probes (2026-12-07): each the day's year, each read as
    # it by the first version
    assert _judge(date, "regni nfi.", following) == (rfd.ANNO, None)


def test_a_suspension_is_no_number_even_at_a_stop():
    # "qui." is a suspension of quinto; at a row's opening it is no number
    assert _judge("1203-07-14", "regni nfi.", "qui. Rex Vic") == (rfd.ANNO, None)


def test_two_roman_numerals_are_no_compound():
    # "xv. ij." joined as numerals would be xvij, 17, a year-17 day's count
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john", "xv. ij. Rex") is None
    assert _judge("1215-07-14", "regni nfi.", "xv. ij. Rex") == (rfd.ANNO, None)


def test_a_number_standing_alone_closes_at_a_full_stop():
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john",
        "primo Joh’s Di gfa") is None
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john", "ix*. p Ric") == 9


def test_a_cut_word_of_two_letters_is_joined():
    # "anno r. n. oc" + "tavo": `ANNO_RE` keeps 12 characters before a
    # stop, so a cut word of two letters ends the shorter formula
    assert rfd.anno_continues_in_the_next_row(
        _text("r. n. oc."), "xiiij die Julii", "john",
        "tavo. Et sciend") == 8


def test_a_join_and_a_standalone_reading_that_differ_refuse():
    # "u" + "ndecimo" is undecimo (11); "ndecimo" alone is a contraction of
    # nonodecimo (19), a year Henry III had: two readings, none taken
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi u."), "xiiij die Julii", "hen3",
        "ndecimo. Rex Vic") is None
    assert _judge("1226-11-15", "regni nfi u.", "ndecimo. Rex Vic",
                  king="hen3") == (rfd.ANNO, None)


def test_two_ordinal_words_in_either_order():
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfi."), "xiiij die Julii", "john",
        "decimo sexto. Rex") == 16


def test_a_tail_ending_in_a_number_no_reign_had_holds_a_number():
    # "D" reads 500 to `regnal_in`: a number, so the clause is no cut one
    assert rfd.clause_ends_its_row(_text("regni nri D."), "xiiij die Julii",
                                   "john") is None


def test_a_word_longer_than_a_fragment_is_not_joined():
    # "nfis" + "epto" (nri s|epto, septimo) is left: four letters is no cut
    # word, and "epto" alone is no contraction of anything
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nfis."), "xiiij die Julii", "hen3", "epto. p eunde.") is None


@pytest.mark.parametrize("clause", [
    "regni nri. Teste me ipso",          # the clause does not end the row
    "regni nri v.",                      # it holds a number of its own
    "regni nri eodem.",
    "regni domini regis nostri.",        # more of the formula than measured
])
def test_the_row_must_end_with_the_formula_alone(clause):
    assert rfd.clause_ends_its_row(_text(clause), "xiiij die Julii",
                                   "john") is None
    assert rfd.anno_continues_in_the_next_row(
        _text(clause), "xiiij die Julii", "john", "primo. Joh’s") is None


def test_a_clause_the_row_runs_on_past_is_no_cut():
    # "anno regni nfi" with no number, and the row goes on: `ANNO_RE` takes
    # 12 characters ("regni nfi S") and the text after it is the writ's own,
    # so the clerk's number is not in the next row
    text = ("Dat' apud Rothomag xiiij die Julii anno regni nfi Sciatis nos"
            " dedisse Willo de Braosa")
    assert rfd.clause_ends_its_row(text, "xiiij die Julii", "john") is None
    assert rfd.anno_continues_in_the_next_row(
        text, "xiiij die Julii", "john", "primo. Joh’s Di gfa") is None


def test_more_of_the_formula_than_measured_is_refused():
    # every clause measured holds at most three tokens after "anno" ("regni
    # nfi o"); four letters of abbreviation and a cut word are no shape of it
    text = "Dat' apud Rothomag xiiij die Julii anno r. n. f. s."
    assert rfd.clause_ends_its_row(text, "xiiij die Julii", "john") is None
    assert rfd.anno_continues_in_the_next_row(
        text, "xiiij die Julii", "john", "cdo. Joh’s Di gfa") is None


def test_two_annos_are_refused():
    text = ("habeat respectum usq, ad festum Sci Mich anno r. n. ij. Dat' apud"
            " Rothomag xiiij die Julii anno regni nfi.")
    assert rfd.clause_ends_its_row(text, None, "john") is None


def test_a_heading_ends_no_clause():
    text = "T. R. apud Westm xxvij. die Oct. Anno 17° He."
    assert rfd.clause_ends_its_row(text, "xxvij. die Oct.", "hen3") is None


def test_a_number_no_reign_had_is_no_continuation():
    # Henry III had no 77th year
    assert rfd.anno_continues_in_the_next_row(
        _text("regni nri."), "xiiij die Julii", "hen3", "lxxvij. Rex") is None


# --- the survey reads the next row of the volume ------------------------------

def _corpus(tmp_path, rows):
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
        INSERT INTO roll_types VALUES (1, 'charter');
    """)
    conn.executemany("INSERT INTO entries VALUES (?,?,?,1,1,?,?,?,?,"
                     "'inferred',?,?,?,NULL)", rows)
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def test_the_survey_reads_the_next_row_of_the_same_volume(tmp_path):
    conn = _corpus(tmp_path, [
        (1, "cut", 1, 10, "1200-05-30", 1200, 5, "xxx die Maii",
         "Dat' apud Rothomag xxx die Maii anno regni nfi.", None),
        # the next row by entry_order is ANOTHER volume's, opening with
        # another year: not this row's continuation, so not read
        (2, "other", 2, 11, "1200-05-30", 1200, 5, None, "primo. Joh’s", 2),
        (3, "next", 1, 12, "1200-05-31", 1200, 5, None,
         "sedo. Joh’s Di gfa Rex Sciatis nos dedisse", 2),
    ])
    got = rfd.survey(conn)
    assert got["classes"][rfd.ANNO_NEXT_ROW] == 1
    assert [(c["slug"], str(c["new"])) for c in got["cells"]] == [
        ("cut", "2"), ("cut", str(rfd.COUNTED))]
    assert all("next row opens with the clerk's number" in c["why"]
               for c in got["cells"])
    conn.close()


def test_the_next_row_is_the_next_entry_order_not_the_next_id(tmp_path):
    conn = _corpus(tmp_path, [
        (1, "cut", 1, 10, "1200-05-30", 1200, 5, "xxx die Maii",
         "Dat' apud Rothomag xxx die Maii anno regni nfi.", None),
        (2, "later", 1, 30, "1200-06-01", 1200, 6, None, "sedo. Joh’s", 2),
        (3, "next", 1, 11, "1200-05-31", 1200, 5, None, "primo. Joh’s", 2),
    ])
    got = rfd.survey(conn)
    # entry_order 11 opens "primo", another year: held
    assert got["classes"][rfd.ANNO_NEXT_ROW] == 0
    assert got["classes"][rfd.ANNO] == 1
    conn.close()


def test_a_written_year_stays_while_its_next_row_still_gives_it(tmp_path):
    conn = _corpus(tmp_path, [
        (1, "cut", 1, 10, "1200-05-30", 1200, 5, "xxx die Maii",
         "Dat' apud Rothomag xxx die Maii anno regni nfi.", None),
        (3, "next", 1, 12, "1200-05-31", 1200, 5, None, "sedo. Joh’s", 2),
    ])
    conn.execute("UPDATE entries SET regnal_year = 2, regnal_year_from_date = ?"
                 " WHERE slug = 'cut'", (rfd.COUNTED,))
    conn.commit()
    assert rfd.stale(conn) == []
    # and once the next row no longer gives it, the gate names it
    conn.execute("UPDATE entries SET entry_text = 'Et mand est Vic.'"
                 " WHERE slug = 'next'")
    conn.commit()
    assert rfd.stale(conn) == [("cut", 2, None)]
    conn.close()
