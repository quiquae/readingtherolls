"""A Latin writ whose own clause reads "Teste ut supra" is dated as the writ
above it, where that writ is dated by its own clause and a second reading of
the page (the Tesseract cache of the same scan) holds the two in that order
with nothing between them (`etl.latinday`, run 33 of GAP 1).

The stored text is no witness that the writ above is the writ above: the
Archive's text can lose a writ, or the "Teste" that split two. Each refusal
below is a way the second reading says so."""
from etl import latinday
from etl.tests.test_the_latin_day_spelled_as_a_word import (_corpus, _dated,
                                                             _undated)

ABOVE = ("Pro abbate de Bello. Mandatum est vicecomiti Sussexie quod habere"
         " faciat abbati de Bello quadraginta quercus in foresta de Asshedon"
         " ad fabricam ecclesie sue. Teste rege apud Westmonasterium, vij die"
         " Marcii.")
BELOW = ("De vino regis. Rex camerario suo Londoniensi salutem. Precipimus"
         " tibi quod de vinis nostris que sunt in custodia tua liberari facias"
         " Willelmo de Haverhull' duo dolia vini. Teste ut supra.")
BETWEEN = ("Pro Johanne de Burgo. Mandatum est constabulario castri Dovorie"
           " quod liberet Johanni de Burgo arma sua que retinuit. Teste rege"
           " apud Gloucestriam, xx die Marcii.")


def _rows(below=BELOW, regnal=1, above_dated=True):
    above = (_dated(2, 2, "1217-03-07") if above_dated
             else _undated(2, 2, ABOVE))
    if above_dated:
        above = above[:4] + (ABOVE + " 1 HENRY III. 1217.",) + above[5:]
    return [_dated(1, 1, "1217-03-05"), above,
            _undated(3, 3, below, regnal=regnal), _dated(4, 4, "1217-03-11")]


def _stream(*texts, leaf=5):
    return latinday.stream_of([(leaf, " ".join(texts).split())])


def _survey(conn, stream, monkeypatch, **kw):
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: stream)
    return latinday.survey(conn, printed={}, cache="/nowhere", **kw)


def test_ut_supra_below_a_writ_dated_by_its_clause_takes_its_date(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, BELOW), monkeypatch)
    assert got["slugs"] == ["undated-3"]
    new = {c["column"]: c["new"] for c in got["cells"]}
    # the date, year and month of the writ above; the carry keeps its empty
    # date text, as the parser's own carries do
    assert new == {"entry_date": "1217-03-07", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}
    assert got["classes"][latinday.CARRIED] == 1
    assert "dated-2" in got["cells"][0]["why"]


def test_a_writ_the_second_reading_holds_between_them_refuses_the_carry(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, BETWEEN, BELOW), monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN


def test_a_writ_merged_into_the_carry_refuses_it(tmp_path, monkeypatch):
    # the stored row holds a writ whose "Teste" the Archive's text misread
    # ("Tcste"), so its "ut supra" follows that writ, not the one above;
    # the second reading reads the clause
    merged = BETWEEN.replace("Teste", "Tcste") + " " + BELOW
    conn = _corpus(tmp_path / "c.db", _rows(below=merged))
    got = _survey(conn, _stream(ABOVE, BETWEEN, BELOW), monkeypatch)
    # its date is read, so the row is a numeral date's, never a carry
    assert got["slugs"] == []
    assert got["classes"][latinday.NUMERAL] == 1
    # its date misread too: only the second reading's clause says so
    merged = merged.replace("xx die Marcii", "xx dic Marcii")
    conn = _corpus(tmp_path / "d.db", _rows(below=merged))
    got = _survey(conn, _stream(ABOVE, BETWEEN, BELOW), monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN


def test_words_between_them_beyond_a_page_head_refuse_the_carry(
        tmp_path, monkeypatch):
    # counted from the end of the writ above's clause as its stored text
    # holds it (run 36: the placement after that clause is the default), and
    # the stored writ above here ends with a page's head this stream lacks
    held = latinday.clause_words(ABOVE + " 1 HENRY III. 1217.")
    extra = held - latinday.clause_words(ABOVE)
    assert extra == 2
    lost = " ".join(f"verbum{chr(97 + i % 26)}{chr(97 + i // 26)}"
                    for i in range(latinday.CARRY_GAP_WORDS + 1 + extra))
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, lost, BELOW), monkeypatch)
    assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN
    # a page's head between them is not a writ
    got = _survey(conn, _stream(ABOVE, "14 CLOSE ROLLS. 1217. [m. 6.]", BELOW),
                  monkeypatch)
    assert got["slugs"] == ["undated-3"]


def test_out_of_order_or_unplaced_refuses_the_carry(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(BELOW, ABOVE), monkeypatch)
    assert got["left"]["undated-3"] == latinday.CARRY_UNPLACED
    got = _survey(conn, _stream(ABOVE), monkeypatch)
    assert got["left"]["undated-3"] == latinday.CARRY_UNPLACED


def test_leaves_apart_refuse_the_carry(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    stream = latinday.stream_of([(5, ABOVE.split()), (7, BELOW.split())])
    got = _survey(conn, stream, monkeypatch)
    assert got["left"]["undated-3"] == latinday.CARRY_UNPLACED
    stream = latinday.stream_of([(5, ABOVE.split()), (6, BELOW.split())])
    assert _survey(conn, stream, monkeypatch)["slugs"] == ["undated-3"]


def test_no_second_reading_leaves_the_carry_and_names_it_unseen(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, None, monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_UNSEEN
    assert got["unseen"] == ["undated-3"]
    # no cache at all is the same
    got = latinday.survey(conn, printed={}, cache=None)
    assert got["unseen"] == ["undated-3"]


def test_a_writ_above_not_dated_by_its_own_clause_is_not_this_pass(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows(above_dated=False))
    got = _survey(conn, _stream(ABOVE, BELOW), monkeypatch)
    assert got["classes"][latinday.CARRY_ABOVE] == 1
    assert "undated-3" not in got["left"]


def test_another_regnal_year_than_the_writ_above_refuses_the_carry(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows(regnal=2))
    got = _survey(conn, _stream(ABOVE, BELOW), monkeypatch)
    assert got["left"]["undated-3"] == latinday.CARRY_REGNAL


def test_a_carry_is_written_and_reverted_with_the_pass(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, BELOW), monkeypatch)
    ledger = str(tmp_path / "ledger.csv")
    assert latinday.apply(conn, got["cells"], ledger) == 4
    assert conn.execute("SELECT entry_date FROM entries WHERE id = 3"
                        ).fetchone()[0] == "1217-03-07"
    again = _survey(conn, _stream(ABOVE, BELOW), monkeypatch)
    assert again["slugs"] == []
    n, _left = latinday.revert(conn, ledger)
    assert n == 4
    assert conn.execute("SELECT entry_date, date_confidence FROM entries"
                        " WHERE id = 3").fetchone()[:] == (None, "uncertain")


def test_a_writ_above_dated_only_by_a_carry_or_in_doubt_is_not_this_pass(
        tmp_path, monkeypatch):
    # dated, but with no date text of its own (a carry itself), or uncertain
    for raw, conf in (("", "inferred"), (None, "inferred"),
                      ("vij die Marcii", "uncertain")):
        rows = _rows()
        rows[1] = rows[1][:8] + (raw, conf) + rows[1][10:]
        conn = _corpus(tmp_path / f"c{conf}{raw}.db", rows)
        # read without the other scan: a writ above dated by no clause of
        # its own is asked as the parser's carry under it (run 56)
        got = _survey(conn, _stream(ABOVE, BELOW), monkeypatch,
                      twin_scan=False)
        assert got["slugs"] == [], (raw, conf)
        assert got["classes"][latinday.CARRY_ABOVE] == 1, (raw, conf)


def test_a_dated_writ_merged_before_an_unplaced_clause_refuses_the_carry(
        tmp_path, monkeypatch):
    # the review's case: the carry's own "... de dono regis. Teste ut supra."
    # is a formula too common to place, so its span ends before its clause,
    # and a writ merged into the stored row ("Tcste", its date unread) holds
    # the one clause the span can see
    formula = "et hoc de dono regis. Teste ut supra."
    below = BELOW.replace("Teste ut supra.", formula)
    merged = (BETWEEN.replace("Teste", "Tcste").replace("xx die", "xx dic")
              + " " + below)
    others = [f"Pro homine {w}. Rex dedit ei unam quercum, {formula}"
              for w in ("alpha", "beta", "gamma", "delta", "epsilon",
                        "zeta", "eta")]
    conn = _corpus(tmp_path / "c.db", _rows(below=merged))
    got = _survey(conn, _stream(ABOVE, BETWEEN, below, *others), monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN
    # the same carry with nothing merged is written
    conn = _corpus(tmp_path / "d.db", _rows(below=below))
    got = _survey(conn, _stream(ABOVE, below, *others), monkeypatch)
    assert got["slugs"] == ["undated-3"]


def test_no_ut_supra_in_the_second_reading_leaves_the_carry_unplaced(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, BELOW.replace("ut supra", "ut snpra")),
                  monkeypatch)
    assert got["left"]["undated-3"] == latinday.CARRY_UNPLACED
