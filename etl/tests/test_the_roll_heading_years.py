"""The year a roll's own heading gives the Rotuli Chartarum's rows.

`etl.rollheadingyears` (2026-12-08). Over the served corpus it reads the
volume's 14 roll headings (five cut between two rows) and, in the four runs
the evidence of 2026-12-07 measured, writes 81 rows, marks `-01439` and
leaves `-00919`. These pin each guard on a volume of a few rows whose texts
are shaped as the stored ones are.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import refile
from etl import regnalfromdate as rfd
from etl import rollheadingyears as rhy

SLUG = "charter-ia_rotulichartarumi00grea-%05d"
H2 = ("ROTULUS Chartarum de anno regni Regis Johannis secundo. [Incepit"
      " annus regni 18 die Maii.] Memb. 35. J. Di gra Rex. Sciatis nos"
      " dedisse.")
H5 = ("ROTULUS Cartarum anno regni Dni Regis Johannis quinto. [Incipit annus"
      " regni 15 die Maii.] Memb. 26. J. Di gra Rex. Sciatis nos dedisse.")
H16 = ("CARTE de anno regni Johannis Reg Angl xvj. Pars Prima. [Incepit"
       " annus regni 8 die Maii.] Memb. 11. J. Dei gra Rex. Sciatis.")
H17 = ("CARTE Inrotulate anno regni Regis xvii. Pars Prima. [Incipit annus"
       " regni 28 die Maii.] Memb. 10. J. Di gfa Rex. Sciatis.")


def _corpus(tmp_path, rows):
    """rows: dicts of text, date, raw, regnal, mark, conf, in entry order."""
    conn = sqlite3.connect(tmp_path / "c.db")
    conn.row_factory = sqlite3.Row
    conn.executescript(f"""
      CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
      CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
      CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
      CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,
        volume_id INTEGER, entry_order INTEGER, entry_text TEXT,
        entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,
        regnal_year_from_date INTEGER, date_confidence TEXT,
        raw_date_text TEXT, roll_type_id INTEGER, monarch_id INTEGER);
      INSERT INTO volumes VALUES (1, '{rhy.VOLUME}');
      INSERT INTO roll_types VALUES (1, 'charter');
      INSERT INTO monarchs VALUES (1, 'john');
    """)
    for i, r in enumerate(rows, 1):
        d = r.get("date")
        conn.execute(
            "INSERT INTO entries VALUES (?,?,1,?,?,?,?,?,?,?,?,?,1,1)",
            (i, SLUG % i, i, r["text"], d, int(d[:4]) if d else None,
             int(d[5:7]) if d else None, r.get("regnal"), r.get("mark"),
             r.get("conf", "inferred"), r.get("raw")))
    conn.commit()
    return conn


def _by(got):
    return {slug: cls for cls, slugs in got["rows"].items() for slug in slugs}


def _cells(got, slug):
    return {c["column"]: c["new"] for c in got["cells"] if c["slug"] == slug}


def _dat(day, month, clause="anno regni nri."):
    return f"Dat p manu S. ap Westm, {day}. die {month}, {clause}"


# --- the headings ------------------------------------------------------------

def test_a_heading_cut_between_two_rows_is_read_whole():
    texts = [_dat("x", "Julii", "anno regni nri primo.")
             + " ROTULUS Chartarum de anno regni Reg.",
             "is Johannis secundo. [Incepit annus regni 18 die Maii.] Memb."
             " 35. " + _dat("xij", "Novembris", "anno regni nri secundo.")]
    heads = rhy.read_headings(texts, ["a", "b"])
    assert [(h["year"], h["row"], h["first"]) for h in heads] == [(2, 1, 1)]
    assert heads[0]["incipit"] == (18, 5) and not heads[0]["refused"]


def test_a_heading_ending_its_row_governs_from_the_next():
    """A row whose last act stands BEFORE the heading keeps the roll before:
    its stored date is its last act's (`-00178` against `-00179`)."""
    texts = [_dat("x", "Julii", "anno regni nri primo.") + " " + H2[:-30],
             _dat("xij", "Novembris", "anno regni nri secundo.")]
    heads = rhy.read_headings(texts, ["a", "b"])
    assert [(h["year"], h["row"], h["first"]) for h in heads] == [(2, 0, 1)]


def test_the_exemplar_governs_nothing():
    text = ("ROTULUS Chartarum de anno regni Regis Johannis sextodecimo. Pars"
            " Secunda. [Exemplar Rotuli praecedentis.] " + H17 + " "
            + _dat("x", "Julii", "anno regni nri decimo septimo."))
    heads = rhy.read_headings([text], ["a"])
    assert [(h["year"], h["exemplar"]) for h in heads] == [(16, True),
                                                          (17, False)]
    assert [h["year"] for h in rhy.governing(heads, 1)] == [17]


def test_an_incipit_day_not_the_reigns_refuses_the_heading():
    bad = H2.replace("18 die Maii", "20 die Maii")
    heads = rhy.read_headings([bad + " " + _dat("x", "Julii")], ["a"])
    assert heads[0]["refused"] and rhy.governing(heads, 1) == [None]
    worded = H2.replace("18 die Maii", "tertio die Junii")
    assert rhy.read_headings([worded], ["a"])[0]["refused"]


def test_a_charter_clause_is_no_heading():
    """"Carta ... anno regni nri quinto" names a year but no roll: no part,
    membrane or Incipit follows it."""
    text = ("Carta abbis. J. Di gra. Sciatis. " + _dat("x", "Julii",
            "anno regni nri quinto.") + " Carta Willelmi. J. Di gra.")
    assert rhy.read_headings([text], ["a"]) == []


def test_a_heading_year_whose_first_letter_the_scan_lost():
    text = ("ROTULUS Chartarum de anno regni Reg. is Johannis ])rimo. Tertia"
            " Pars. (Fragmenta.) Memh. 1. " + _dat("xij", "Novembris"))
    assert [h["year"] for h in rhy.read_headings([text], ["a"])] == [1]


def test_an_exemplar_in_its_own_row_governs_nothing(tmp_path):
    """The copy of the roll before ("Pars Secunda. [Exemplar ...]") names that
    roll's year; the rows after it stay under the heading before."""
    rows = [{"text": H2 + " " + _dat("x", "Julii", "anno regni nri"
                                     " secundo."),
             "date": "1200-07-10", "raw": "x. die Julii", "regnal": 2},
            {"text": "ROTULUS Chartarum de anno regni Regis Johannis quinto."
                     " Pars Secunda. [Exemplar Rotuli praecedentis.] Carta. "
                     + _dat("xij", "Julii", "anno regni nri secundo."),
             "date": "1200-07-12", "raw": "xij. die Julii", "regnal": 2}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 2] == rhy.AGREES and not got["cells"]


def test_a_clause_naming_its_year_beside_carte_is_no_heading():
    """`-01403`'s "Carte iste libate fuerunt ...": a year, but no part,
    membrane or Incipit after it."""
    text = ("Carte iste libate fuerunt magro Roberto anno regni quinto."
            " Dat ap Westm, x. die Junii.")
    assert rhy.read_headings([text], ["a"]) == []


def test_a_heading_with_its_anno_six_words_on_is_read():
    """The 2 John heading: "ROTULUS Chartarum inceptus die Ascensionis Dni
    anno regni Regis Johannis secundo" (`-00437`). Not read, the 1 John
    Fragmenta's heading governed rows 437 to 803 (the review: +285 cells)."""
    text = ("ROTULUS Chartarum inceptus die Ascensionis Dni anno regni Kegis"
            " Joliannis secundo. iZncepit annus regni 18 die Maii.'] Memh. 35."
            " J. Di gra. " + _dat("xx", "Maii", "anno regni nri secundo."))
    assert [h["year"] for h in rhy.read_headings([text], ["a"])] == [2]


@pytest.mark.parametrize("words,year", [("decimo quarto", 14),
                                        ("octavo decimo", 18),
                                        ("septimo decimo", 17)])
def test_a_heading_year_of_two_words(words, year):
    text = (f"ROTULUS Chartarum de anno regni Regis Johannis {words}. Pars"
            " Prima. [Incipit annus regni 3 die Maii.] Memb. 7. J. Dei gfa.")
    assert [h["year"] for h in rhy.read_headings([text], ["a"])] == [year]


# --- the clause, read leniently -----------------------------------------------

@pytest.mark.parametrize("word,years", [
    ("q®rto", {4}), ("q'rto", {4}), ("q'nto", {5}), ("v'to", {5}),
    ("q'to", {4, 5}), ("xvij", {17}), ("xv°", {15}), ("p'mo", {1}),
    ("priira", {1}), ("prim", {1}), ("xinj", {14}), ("x®", {10}),
    ("v", set()), ("i", set()), ("regni", set()), ("nri", set()),
    ("sexto", {6}), ("xxx", set())])
def test_a_clause_word_read_leniently(word, years):
    assert rhy._clause_word(word) == years


def test_a_compound_cut_at_the_rows_end_is_joined():
    got = rhy.clause_numbers(
        _dat("xxviij", "Jan", "anno r. n. septimo d."), "ecimo. J. Di gfa",
        "xxviij. die Jan")
    assert got["numbers"] == {17}


def test_the_clauses_number_as_its_fourth_word():
    """`-00434`: "anno regni iif. i p'mo" (regni nostri, then a mark)."""
    got = rhy.clause_numbers(_dat("xix", "Deceinbf", "anno regni iif."),
                             "i p'mo. dne Er ili Sciatis", "xix. die Deceinbf")
    assert got["numbers"] == {1}


def test_the_clause_continues_in_the_next_row():
    got = rhy.clause_numbers(_dat("ij", "Febr", "").rstrip(", "),
                             "/ ano 'Ic. q'nto. Memb. 13. JOH'S Di gra",
                             "ij. die Febr")
    assert got["numbers"] == {5}


def test_the_clause_read_is_the_one_after_the_rows_own_date():
    """An earlier act's clause in the same row is not this date's."""
    text = (_dat("x", "Julii", "anno regni nri quarto.") + " J. Di gra. "
            + _dat("xij", "Julii", "anno regni nri quinto."))
    assert rhy.clause_numbers(text, None, "xij. die Julii")["numbers"] == {5}


def test_an_incarnation_year_is_not_a_regnal_one():
    """`-01427`, its clause cut into the next row: "anno ab icarna." +
    "coe Dni M.CC.xiij°. regni v°. nri xv°." The A.D. year is
    no regnal year, and "v°" after "regni" is vero, not quinto."""
    got = rhy.clause_numbers(
        "Dat p man magri Rici de Marisc ap Sem Paulu Lond, iij. die Octob,"
        " anno ab icarna.", "coe Dni M.CC.xiij°. regni v°. nri"
        " xv°. J. Di gra", "iij. die Octob")
    assert got["incarnation"] == 1213 and got["numbers"] == {15}


# --- the rows -----------------------------------------------------------------

def _run_volume(tmp_path, extra):
    """The 2 John roll's heading, then rows a year late (the carried year),
    then `extra`."""
    rows = [{"text": H2 + " " + _dat("xx", "Junii", "anno regni nri"
                                     " secundo."),
             "date": "1200-06-20", "raw": "xx. die Junii", "regnal": 2},
            {"text": "Carta. " + _dat("xij", "Novembris"),
             "date": "1201-11-12", "raw": "xij. die Novembris", "regnal": 3},
            # counted on 2026-11-09 from its carried date: no clause of its
            # own after its day, as `-00423` and `-00425` have none
            {"text": "secundo. J. Di gra. Carta. Dat p manu S. ap Pictav,"
                     " iiij. die Decembris.",
             "date": "1201-12-04", "raw": "iiij. die Decembris",
             "regnal": 3, "mark": rfd.COUNTED}]
    return _corpus(tmp_path, rows + extra)


def test_a_run_takes_its_heading_year(tmp_path):
    conn = _run_volume(tmp_path, [])
    got = rhy.survey(conn)
    by = _by(got)
    assert by[SLUG % 1] == rhy.AGREES
    assert by[SLUG % 2] == rhy.WRITTEN
    assert _cells(got, SLUG % 2) == {"entry_date": "1200-11-12",
                                     "year": "1200", "regnal_year": "2"}
    # a counted year from the wrong date loses its mark: the heading states
    assert _cells(got, SLUG % 3) == {"entry_date": "1200-12-04",
                                     "year": "1200", "regnal_year": "2",
                                     rfd.FLAG: ""}
    assert got["taken_over"] == [SLUG % 3]


def test_a_single_row_out_of_year_with_no_clause_is_left(tmp_path):
    """`-00666`: a day inside the act ("incipiens a xxv. die Maii"), between
    rows that hold the year their heading gives them."""
    rows = [{"text": H2 + " " + _dat("x", "Novembris", "anno regni nri"
                                     " secundo."),
             "date": "1200-11-10", "raw": "x. die Novembris", "regnal": 2},
            {"text": "Sciatis qd una feria sit, incipiens a xxv. die Maii.",
             "date": "1201-05-25", "raw": "xxv. die Maii"},
            {"text": "Carta. " + _dat("xij", "Novembris", "anno regni nri"
                                      " secundo."),
             "date": "1200-11-12", "raw": "xij. die Novembris", "regnal": 2}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 2] == rhy.ALONE and not got["cells"]


def test_the_clause_read_leniently_leaves_a_right_date(tmp_path):
    """`-00919`: "anno 'Ic. q(r)to", which no strict reader takes, gives the
    year it holds; the row beside it, "v'to", takes the heading's."""
    rows = [{"text": H5 + " " + _dat("xx", "Maii", "anno regni nri quinto."),
             "date": "1203-05-20", "raw": "xx. die Maii", "regnal": 5},
            {"text": "Carta abbis de Becco. Dal p manu S. ap Scm Ebrulf,"
                     " xxij. die Marc, anno 'Ic. q®rto. notand q.",
             "date": "1203-03-22", "raw": "xxij. die Marc", "regnal": 4},
            {"text": "Carta. Dat apd Lamheth, xxvij. die Januar, ano regni"
                     " nri v'to.",
             "date": "1203-01-27", "raw": "xxvij. die Januar", "regnal": 4}]
    got = rhy.survey(_corpus(tmp_path, rows))
    by = _by(got)
    assert by[SLUG % 2] == rhy.CLAUSE_STORED
    assert by[SLUG % 3] == rhy.WRITTEN
    assert _cells(got, SLUG % 3)["entry_date"] == "1204-01-27"


def test_a_late_enrolment_takes_its_own_clauses_year(tmp_path):
    """`-01473`: "anno regni nri." + "quinto.", 5 May 1204, enrolled in the
    17 John roll."""
    rows = [{"text": H17 + " " + _dat("x", "Junii", "anno regni nri decimo"
                                      " septimo."),
             "date": "1215-06-10", "raw": "x. die Junii", "regnal": 17},
            {"text": "Carta. DaE p manu S. Cicestf elci apud Porcestf, v. die"
                     " Maii, anno regni nri.",
             "date": "1214-05-05", "raw": "v. die Maii"},
            {"text": "quinto. J. Dei gfa Rex. Sciatis. " + _dat(
                "xij", "Junii", "anno regni nri decimo septimo."),
             "date": "1215-06-12", "raw": "xij. die Junii", "regnal": 17}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 2] == rhy.ENROLLED
    assert _cells(got, SLUG % 2) == {"entry_date": "1204-05-05",
                                     "year": "1204", "regnal_year": "5"}


def test_a_compound_the_strict_reader_halves_is_no_late_enrolment(tmp_path):
    """`-01489`: "anno r. n. septimo d." + "ecimo.", 7 to the strict reader,
    17 to the clause read whole: 28 January 1216, not 1206."""
    rows = [{"text": H17 + " " + _dat("x", "Junii", "anno regni nri decimo"
                                      " septimo."),
             "date": "1215-06-10", "raw": "x. die Junii", "regnal": 17},
            {"text": "Carta. Dal p manu R. de Marisc, apd Dunolm, xxviij. die"
                     " Jan, anno r. n. septimo d.",
             "date": "1214-01-28", "raw": "xxviij. die Jan"},
            {"text": "ecimo. J. Di gfa Rex. Sciatis.", "date": None}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 2] == rhy.WRITTEN
    assert _cells(got, SLUG % 2)["entry_date"] == "1216-01-28"


def test_a_contraction_read_two_ways_does_not_refuse_its_heading(tmp_path):
    """"q'to" is quarto or quinto: under 5 John it names no other year for
    certain, so the row inside the run takes the heading's."""
    rows = [{"text": H5 + " " + _dat("xx", "Maii", "anno regni nri quinto."),
             "date": "1203-05-20", "raw": "xx. die Maii", "regnal": 5},
            {"text": "Carta. Dat apd Lamheth, xxvij. die Januar, ano regni"
                     " nri v'to.",
             "date": "1203-01-27", "raw": "xxvij. die Januar", "regnal": 4},
            {"text": "Carta. Dat apd Neuport, ij. die Febr, anno &c. q'to.",
             "date": "1203-02-02", "raw": "ij. die Febr", "regnal": 4}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 3] == rhy.WRITTEN
    assert _cells(got, SLUG % 3)["entry_date"] == "1204-02-02"


def test_a_counted_year_the_counted_pass_would_not_count_is_left(tmp_path):
    """The design's assertion: `regnalfromdate.judge` must count N from the
    new date before the mark is taken over (16 of 16 do on the corpus).
    "priira" is primo to the lenient reader and no year to the counted
    pass's strict readers, so it would hold the clause and count nothing."""
    rows = [{"text": "ROTULUS Chartarum de anno regni Regis Johannis primo."
                     " Tertia Pars. (Fragmenta.) Memb. 1. " + _dat(
                         "xij", "Novembris", "anno regni nri primo."),
             "date": "1200-11-12", "raw": "xij. die Novembris"},
            {"text": "Carta. " + _dat("xix", "Decembris",
                                      "anno regni nri priira."),
             "date": "1200-12-19", "raw": "xix. die Decembris", "regnal": 2,
             "mark": rfd.COUNTED}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 2] == rhy.COUNTED_OTHER
    assert not _cells(got, SLUG % 2)


def _strict_volume(tmp_path, clause, date, raw):
    """The 17 John roll, one agreeing row, then a row whose own clause, cut
    into the next row, names `clause`."""
    rows = [{"text": H17 + " " + _dat("x", "Junii", "anno regni nri decimo"
                                      " septimo."),
             "date": "1215-06-10", "raw": "x. die Junii", "regnal": 17},
            {"text": "Carta. " + _dat(raw.split(".")[0], raw.split()[-1],
                                      "anno regni nri."),
             "date": date, "raw": raw},
            {"text": f"{clause}. J. Dei gfa Rex. Sciatis. " + _dat(
                "xij", "Junii", "anno regni nri decimo septimo."),
             "date": "1215-06-12", "raw": "xij. die Junii", "regnal": 17}]
    return rhy.survey(_corpus(tmp_path, rows))


def test_a_clause_naming_neither_the_heading_nor_the_stored_year_refuses(
        tmp_path):
    """"quar." (quarto, suspended: no strict reader takes it) under the 17
    John heading: 4 John gives 5 May 1203, neither the heading's 1216 nor
    the 1214 held. Left, not moved by the heading."""
    got = _strict_volume(tmp_path, "quar", "1214-05-05", "v. die Maii")
    assert _by(got)[SLUG % 2] == rhy.CLAUSE_OTHER and not got["cells"]


def test_a_late_enrolment_giving_the_year_held_is_left(tmp_path):
    """"quinto" for a 5 May the row holds in 1204 already: right as stored."""
    got = _strict_volume(tmp_path, "quinto", "1204-05-05", "v. die Maii")
    assert _by(got)[SLUG % 2] == rhy.CLAUSE_STORED and not got["cells"]


def test_a_late_enrolment_in_two_years_is_left(tmp_path):
    """"quinto" for 30 May, which falls in 5 John in 1203 and in 1204 (and
    in 17 John once, 1215)."""
    got = _strict_volume(tmp_path, "quinto", "1214-05-30", "xxx. die Maii")
    assert _by(got)[SLUG % 2] == rhy.CLAUSE_TWO and not got["cells"]


def test_a_row_held_by_name_is_left(tmp_path):
    """`-01030`, read on its scan by the review of 2026-12-08."""
    assert "charter-ia_rotulichartarumi00grea-01030" in rhy.HELD
    conn = _run_volume(tmp_path, [])
    rhy.HELD[SLUG % 2] = "a test"
    try:
        got = rhy.survey(conn)
    finally:
        del rhy.HELD[SLUG % 2]
    assert _by(got)[SLUG % 2] == rhy.HELD_BY_NAME
    assert not _cells(got, SLUG % 2)


def test_a_day_in_two_years_is_marked_not_guessed(tmp_path):
    """`-01439`: 23 May falls in 16 John in 1214 and in 1215."""
    rows = [{"text": H16 + " " + _dat("xxiij", "Maii", "anno regni nri."),
             "date": "1212-05-23", "raw": "xxiij. die Maii", "regnal": 14},
            {"text": "sextodecimo. J. Dei gra. " + _dat(
                "x", "Junii", "anno regni nri sextodecimo."),
             "date": "1214-06-10", "raw": "x. die Junii", "regnal": 16}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 1] == rhy.MARKED
    assert _cells(got, SLUG % 1) == {"date_confidence": "uncertain"}
    rows[0]["conf"] = "uncertain"           # graded already: nothing to do
    d = tmp_path / "u"
    d.mkdir()
    again = rhy.survey(_corpus(d, rows))
    assert _by(again)[SLUG % 1] == rhy.UNCERTAIN and not again["cells"]


def test_an_ad_head_naming_another_year_refuses(tmp_path):
    conn = _run_volume(tmp_path, [])
    conn.execute("UPDATE entries SET entry_text = entry_text || ' A. D. 1201.]'"
                 " WHERE id = 2")
    got = rhy.survey(conn)
    assert _by(got)[SLUG % 2] == rhy.HEAD_OTHER


def test_a_verso_head_refuses_only_where_the_clause_names_no_year(tmp_path):
    """`-00434`: a charter turning onto a page headed "[An. 2 Johann.",
    its own clause "primo": the clause is the act's."""
    rows = [{"text": "ROTULUS Chartarum de anno regni Regis Johannis primo."
                     " Tertia Pars. (Fragmenta.) Memb. 1. " + _dat(
                         "xij", "Novembris", "anno regni nri primo."),
             "date": "1200-11-12", "raw": "xij. die Novembris"},
            {"text": "Carta. coces- 64 ROTULI CHARTARUM, [An. 2° JoHANN."
                     " soem. " + _dat("xix", "Decembris",
                                      "anno regni nri p'mo."),
             "date": "1200-12-19", "raw": "xix. die Decembris"}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 2] == rhy.WRITTEN
    rows[1]["text"] = rows[1]["text"].replace("anno regni nri p'mo.", "")
    d = tmp_path / "b"
    d.mkdir()
    again = rhy.survey(_corpus(d, rows))
    assert _by(again)[SLUG % 2] == rhy.HEAD_OTHER


def test_no_heading_no_row_moves(tmp_path):
    rows = [{"text": "Carta. " + _dat("xij", "Novembris"),
             "date": "1201-11-12", "raw": "xij. die Novembris"}]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 1] == rhy.NO_HEADING and not got["cells"]


# --- the write ----------------------------------------------------------------

def test_apply_then_revert_puts_every_cell_back(tmp_path):
    conn = _run_volume(tmp_path, [])
    before = [tuple(r) for r in conn.execute("SELECT * FROM entries")]
    led = str(tmp_path / "ledger.csv")
    got = rhy.survey(conn)
    assert rhy.apply(conn, got, led) == len(got["cells"]) == 7
    r3 = conn.execute("SELECT entry_date, year, regnal_year, "
                      f"{rfd.FLAG} FROM entries WHERE id = 3").fetchone()
    assert tuple(r3) == ("1200-12-04", 1200, 2, None)
    assert rhy.survey(conn)["cells"] == []           # again: nothing
    rows = refile.read_day_ledger(led)
    assert {r["proposed_by"] for r in rows} == {rhy.PROPOSER}
    assert {r["status"] for r in rows} == {"acted"}
    n, left = rhy.revert(conn, led)
    assert n == 7 and not left
    assert [tuple(r) for r in conn.execute("SELECT * FROM entries")] == before


def test_the_ledger_is_a_later_ledger():
    """It writes over regnal years `etl.regnalfromdate` counted from the
    carried dates, so that pass's gate and revert must see it."""
    assert rhy.LEDGER in refile.LATER_LEDGERS


def test_the_command_refuses_two_modes_and_an_absent_volume(tmp_path):
    conn = _corpus(tmp_path, [])
    conn.close()
    db = str(tmp_path / "c.db")
    assert rhy.main([db, "--apply", "--revert"]) == 2
    assert rhy.main([db]) == 2
