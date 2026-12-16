"""Slice 5 of GAP 1, use 2 (run 53, opt-in): a Latin writ whose own last
clause is "ut supra" misread one glyph a word ("Teste at supra.",
`etl.twindate.ut_supra_misread`) is read as "ut supra" where the book's OTHER
scan, read again (its cached Tesseract reading), prints "ut supra" and no day
where the writ's own clause opens (`etl.latinday.twin_scan_ut_supra`), and is
then a carry like any other, every carry guard asked (`carry_of`). A volume
with no cache of its own (`closerollsreign00britgoog`) has what lies between
the writ above and the carry read in the other scan, as `etl.twindate`'s
slice 3 reads it. And a row holding a second writ after its clause
(`closerollsreign00britgoog-01642`) is refused: nothing may follow the
clause's "ut supra" but page furniture (`only_furniture`). A report until it
is the default (`--twin-scan`); the default survey is unchanged."""
import pytest

from etl import latinday
from etl.aalt import parse_latin
from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN, _rows, _stream
from etl.tests.test_the_latin_day_spelled_as_a_word import _corpus

MISREAD = BELOW.replace("Teste ut supra.", "Teste at supra.")
# closerollsreign00britgoog-01642: the first writ's clause, the page's head,
# a membrane note, and a second writ cut before its own clause
SECOND_WRIT = (" 286 CLOSE ROLLS. 1236. : [m. 9] Pro Roberto de Cokefeud."
               " Mandatum est Rogero de Essex', escaetori regis, quod Roberto"
               " de Cokefeud plenam seisinam habere faciat.")


def _other(st):
    return lambda r: ("the_other_scan", st)


def _survey(conn, other, **kw):
    """The survey of a volume with no cache of its own (`cache=None`), its
    other scan handed over as `other`."""
    return latinday.survey(conn, printed={}, cache=None, carries={},
                           other_scan_for=_other(other), **kw)


# --- the reading -------------------------------------------------------------

def test_the_other_scans_ut_supra_at_the_writs_opener_is_read():
    assert latinday.twin_scan_ut_supra(MISREAD, _stream(ABOVE, BELOW)) is None


def test_a_day_the_other_scan_prints_at_the_opener_is_refused():
    other = BELOW.replace("Teste ut supra.",
                          "Teste rege apud Westmonasterium, viij die Marcii.")
    assert latinday.twin_scan_ut_supra(MISREAD, _stream(ABOVE, other)) \
        == latinday.TS_NOT_UT_SUPRA


def test_a_day_after_the_other_scans_ut_supra_is_refused():
    # "Teste ut supra, apud Wintoniam, xvij die Aprilis." (10 Latin rows):
    # the witness as above, and a place and day of its own
    other = BELOW.replace("Teste ut supra.",
                          "Teste ut supra, apud Wintoniam, xvij die Aprilis.")
    assert latinday.twin_scan_ut_supra(MISREAD, _stream(ABOVE, other)) \
        == latinday.TS_NOT_UT_SUPRA


def test_a_clause_the_other_scan_does_not_read_ut_supra_is_refused():
    other = BELOW.replace("Teste ut supra.", "Teste rege.")
    assert latinday.twin_scan_ut_supra(MISREAD, _stream(ABOVE, other)) \
        == latinday.TS_NOT_UT_SUPRA


def test_no_stream_is_no_witness():
    assert latinday.twin_scan_ut_supra(MISREAD, None) == latinday.TS_UNSEEN


def test_a_writ_placed_by_too_few_runs_is_refused():
    text = ("Rex camerario suo Londoniensi salutem precipimus tibi."
            " Teste at supra.")
    st = _stream(ABOVE, text.replace("at supra", "ut supra"))
    best, hits = latinday._votes(text, st)
    assert latinday._VOTES <= sum(1 for b, _ in hits if b == best) \
        < latinday.TWIN_SCAN_VOTES                 # placed, but weakly
    assert latinday.twin_scan_ut_supra(text, st) == latinday.TS_UNPLACED


def test_the_votes_counted_are_those_on_the_writs_own_first_word():
    # run 55's review: the calibrated guard counts runs agreeing EXACTLY on
    # where the writ begins; a scan that adds a word every few words leaves
    # many runs near that place and too few on it
    words = BELOW.split(" ")
    other = []
    for i, w in enumerate(words):
        other.append(w)
        if i % 6 == 5 and i < len(words) - 6:
            other.append("et")                         # a word the scan added
    st = _stream(ABOVE, " ".join(other))
    best, hits = latinday._votes(MISREAD, st)
    exact = sum(1 for b, _ in hits if b == best)
    near = sum(1 for b, _ in hits if abs(b - best) <= 40)
    assert exact < latinday.TWIN_SCAN_VOTES <= near
    assert latinday.twin_scan_ut_supra(MISREAD, st) == latinday.TS_UNPLACED


def test_a_day_beside_a_month_no_table_names_is_still_a_day():
    # run 55's review: the other scan's clause read "ut supra" and then a
    # day beside a misread month: ANY_DAY_RE reads it, DATE_RE would not
    clause = "Teste ut supra, apud Wintoniam, xvij die Aprihs."
    assert not parse_latin.DATE_RE.search(clause)
    other = BELOW.replace("Teste ut supra.", clause)
    assert latinday.twin_scan_ut_supra(MISREAD, _stream(ABOVE, other)) \
        == latinday.TS_NOT_UT_SUPRA


def test_ut_supra_in_the_clauses_fourth_word_is_read():
    # "Teste rege ut supra.": the window is four words, not three
    other = BELOW.replace("Teste ut supra.", "Teste rege ut supra.")
    misread = BELOW.replace("Teste ut supra.", "Teste rege at supra.")
    assert latinday.twin_scan_ut_supra(misread, _stream(ABOVE, other)) is None


def test_ut_supra_past_the_clauses_fourth_word_is_not_read():
    # "Teste H. de Burgo ut supra.": not the clause run 52 calibrated
    other = BELOW.replace("Teste ut supra.", "Teste H. de Burgo ut supra.")
    assert latinday.twin_scan_ut_supra(MISREAD, _stream(ABOVE, other)) \
        == latinday.TS_NOT_UT_SUPRA


def test_a_clause_the_other_scan_holds_inside_the_writ_is_refused():
    # another writ merged into the carry there: the clause read after it
    # may be the other's, so the writ is not placed
    words = BELOW.split(" ")
    other = (" ".join(words[:12]) + " Teste rege apud Wintoniam, x die"
             " Marcii. " + " ".join(words[12:]))
    assert latinday.twin_scan_ut_supra(MISREAD, _stream(ABOVE, other)) \
        == latinday.TS_UNPLACED


# --- what may follow the clause ---------------------------------------------

@pytest.mark.parametrize("tail", [                  # after "supra"
    ".",
    ". • Sic in^MS. 62 CLOSE E0LL8. 1235.",              # -00363
    ". 162 CLOSE ROLLS. 1285, [m.",                      # -00930
    ". 448 CLOSE ROLLS. 1237.",                          # -02562
    ". *Oorreot>d from 'houiinibns de Sanoto Milione.' 468 CLOSE ROLLS."
    " 1237.",                                            # -02635
    ", anno eodem.",                                     # lytegoog02-01573
    ", anno nono.",                                      # lytegoog02-03104
    ". 19 HENRY III. 71 1235.",                          # a recto's head
    # the heads and marks as the scan reads them (run 53's 19 refusals)
    ". 19 HENRY m. 199 1285.",                           # -01088
    " d90 CLOSE BOLLS. 1236.",                           # -02149
    " 21 HENRY in. 897 1236.",                           # -02192
    ". 400 GLOBE ROLLS. 1236.",                          # -02213
    ". ai HENRY m. 449 1237.",                           # -02571
    " 21 HENKY III. 488 1237.",                          # -02818
    ". * Slo in MS. t Omitted in MS.",                   # -00017
    ". 20 HENRY III. 217 12S5.",                         # -01195's head
    ". * Substituted for * Waltero de Burgo.' f Substituted for * Bicardo de"
    " Munfichet.* ; Substituted for 'de Wytlewud.* 21 HENRY III. 457 1237.",
    # an editors' footnote after its mark holds an English word no writ does
    # (run 55's review): every one the old pattern took, by its shape
    ". * Sio in MS.",                                    # -00124
    ". * This entry is oonoelled ' quia proximo inferius.'",  # -00824
    ". *qui venerunt de partibus Alemannie et (eancelled).",  # -01827
    ". * Snbstltatod for 'Nevill'.'",                    # -02862
    ". * Auministrationem, MS.",                         # 03grea-01255
    ". * The words between brackets are struck out.",    # 03grea-00277
    ". * altered bom ' Mukton'.",                        # 02grea-00045
    # a mark before a head, a page number, a year or a stop
    ". • .",                                             # 04grea-00205
    ". •20 HENEY III.",                                  # 03grea-01061
    " * 254 CLOSE ROLLS.",                               # 03grea-01384
    " •1247.",                                           # 05grea-03343
])
def test_page_furniture_after_the_clause_is_one_writ(tail):
    for writ in (MISREAD, BELOW):
        assert latinday.only_furniture(latinday.after_ut_supra(writ[:-1] + tail))


@pytest.mark.parametrize("tail", [
    SECOND_WRIT,                                         # -01642
    " De damis datis.",                                  # the next writ's head
    " Mandatum est vicecomiti quod habere faciat.",
    " * Sic in MS. Mandatum est vicecomiti quod habere faciat.",
    # run 53's refusals that stand: a second writ, a writ to the same
    # effect, a rider, the next writ's heading
    ". ]>e (lamU, — Mandatam est Johanni de Nevill' quod faciat habere"
    " Godefrido de Craucumbe unum damum.",               # -02602
    ". ^ Eodem modo mandatum est Petro de Wakering' pro eodem.",  # -02638
    ". £t mandatum est predicto Rogero quod ad hoc sit intendens.",  # -02572
    ". l*ro Hitherto de Scales.",                         # -02575
    ". liejc, De pluribus ornamentis ecclede ad opus refjis.",  # -01436
    # run 55's review: the scan's mark before the next writ's italic heading
    # is no editors' footnote (28 rows the old pattern passed, by shape)
    ". • De fustis datis.",                              # 02grea-00418
    ". * Pro Waleramo Teutonico.",                       # 04grea-02571
    ". • Judei.",                                        # -00261
    ". * Rex, Pro comite Ricardo.",                      # -01169
    ". * Eodem modo scribitur vicecomiti Norf.",         # 05grea-02962
    " * De lieentia mercatorum, — Dominus rex licentiam dedit et"
    " concessit, ad instantiam comitis W.",              # lytegoog03-01249
    ", anno eodem De hmiore de Waliwjeford.",            # sirgoog-00907
    # the patterns' bounds: a heading of two capitalised words is no head,
    # a clause tail runs 40 characters to its stop, and a figure the
    # furniture does not read is left over
    ". Pro Rogero Bigod.",
    ", anno nono, et mandatum est vicecomiti quod habere faciat seisinam"
    " suam de terra sua.",
    ". 12345678",
])
def test_a_second_writ_after_the_clause_is_not_furniture(tail):
    assert not latinday.only_furniture(latinday.after_ut_supra(MISREAD + tail))


def test_what_follows_the_ut_supra_is_read_after_the_misread_pair():
    assert latinday.after_ut_supra(MISREAD + " 448 CLOSE ROLLS. 1237.") \
        == " 448 CLOSE ROLLS. 1237."
    assert latinday.after_ut_supra(
        "Rex vicecomiti. Teste rege, at supra, anno nono.") == " anno nono."
    assert latinday.after_ut_supra("Rex vicecomiti. Teste rege.") is None


# --- the pass ------------------------------------------------------------------

def test_a_misread_ut_supra_takes_the_date_of_the_writ_above(tmp_path):
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD))
    got = _survey(conn, _stream(ABOVE, BELOW), twin_scan=True)
    assert got["slugs"] == ["undated-3"]
    assert got["classes"][latinday.TWIN_SCAN_CARRIED] == 1
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"entry_date": "1217-03-07", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}
    why = got["cells"][0]["why"]
    # read as every carry is read, so the carry gate and a chain below it
    # find its writ above
    assert latinday.carried_from(why) == "dated-2"
    assert "Teste at supra" in why and "the_other_scan" in why


def test_without_the_other_scan_a_misread_ut_supra_is_left(tmp_path):
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD))
    got = _survey(conn, _stream(ABOVE, BELOW), twin_scan=False)
    assert got["slugs"] == [] and got["classes"][latinday.NO_WORD] == 1


def test_what_lies_between_is_read_in_the_other_scan_where_none_is_cached(
        tmp_path):
    conn = _corpus(tmp_path / "c.db", _rows())
    assert _survey(conn, _stream(ABOVE, BELOW), twin_scan=False)["left"][
        "undated-3"] == latinday.CARRY_UNSEEN   # without it: no witness
    got = _survey(conn, _stream(ABOVE, BELOW), twin_scan=True)
    assert got["slugs"] == ["undated-3"]
    assert got["classes"][latinday.TWIN_SCAN_BETWEEN] == 1
    why = got["cells"][0]["why"]
    assert latinday.carried_from(why) == "dated-2" and "the_other_scan" in why


def test_a_writ_the_other_scan_holds_between_them_refuses_the_carry(tmp_path):
    for i, below in enumerate((MISREAD, BELOW)):
        conn = _corpus(tmp_path / f"{i}.db", _rows(below=below))
        got = _survey(conn, _stream(ABOVE, BETWEEN, BELOW), twin_scan=True)
        assert got["slugs"] == []
        assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN


def test_a_second_writ_after_the_clause_refuses_the_carry(tmp_path):
    for i, below in enumerate((MISREAD, BELOW)):
        conn = _corpus(tmp_path / f"{i}.db", _rows(below=below + SECOND_WRIT))
        got = _survey(conn, _stream(ABOVE, BELOW + SECOND_WRIT),
                      twin_scan=True)
        assert got["slugs"] == []
        assert got["left"]["undated-3"] == latinday.TS_TWO_WRITS


def test_a_misread_ut_supra_still_answers_the_carrys_guards(tmp_path):
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD, regnal=2))
    got = _survey(conn, _stream(ABOVE, BELOW), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_REGNAL


def test_a_refusal_of_the_other_scan_is_named(tmp_path):
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD))
    other = BELOW.replace("Teste ut supra.", "Teste rege.")
    got = _survey(conn, _stream(ABOVE, other), twin_scan=True)
    assert got["left"]["undated-3"] == latinday.TS_NOT_UT_SUPRA


def test_the_weak_direction_is_refused(tmp_path):
    # sirgoog's writs read in lytegoog02's scan: a dated clause read there as
    # "ut supra" 6 times of 404 (run 52), where the other directions read it
    # 0 times of 752 and of 685
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD))
    conn.execute("UPDATE volumes SET volume_code ="
                 " 'patent/ia_patentrollsreig00sirgoog' WHERE id = 1")
    got = _survey(conn, _stream(ABOVE, BELOW), twin_scan=True)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.TS_WEAK


def test_a_volumes_own_cache_is_asked_before_the_other_scan(
        tmp_path, monkeypatch):
    # its own reading holds a writ between them; the other scan's holds none
    monkeypatch.setattr(latinday, "page_stream",
                        lambda ident, cache: _stream(ABOVE, BETWEEN, BELOW))
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD))
    got = latinday.survey(conn, printed={}, cache="/nowhere", carries={},
                          twin_scan=True,
                          other_scan_for=_other(_stream(ABOVE, BELOW)))
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN


def test_a_misread_ut_supra_in_a_volume_with_no_other_scan_is_named_so(
        tmp_path):
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD))
    got = latinday.survey(conn, printed={}, cache=None, carries={},
                          twin_scan=True, other_scan_for=lambda r: (None, None))
    assert got["left"]["undated-3"] == latinday.TS_NO_OTHER


def test_a_volume_with_its_own_cache_keeps_the_default_carry_under_the_flag(
        tmp_path, monkeypatch):
    monkeypatch.setattr(latinday, "page_stream",
                        lambda ident, cache: _stream(ABOVE, BELOW))
    conn = _corpus(tmp_path / "c.db", _rows())
    got = latinday.survey(conn, printed={}, cache="/nowhere", carries={},
                          twin_scan=True,
                          other_scan_for=_other(_stream(ABOVE, BELOW)))
    assert got["slugs"] == ["undated-3"]
    assert got["classes"][latinday.CARRIED] == 1
    assert "the_other_scan" not in got["cells"][0]["why"]
