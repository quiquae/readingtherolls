"""The two gaps the review of the Latin carries left open (run 33 of GAP 1,
2026-11-30), closed in run 34.

(1) The second reading placed a carry's writ below from the first run of
words it shares with the page, so a run it shares with the writ ABOVE
("quod habere faciat Herefordensi episcopo", closerollsofreig03grea-02594,
placed 4 words into -02593) started its span inside the writ above: the
writ above's clause was counted as the writ below's, and the gap measured
from the wrong word. Where that span also reached the writ below's own
clause it held two, and a right carry was refused: 4 on the served corpus.
The writ below is now placed again from the words after the writ above's
own clause opens. Run 34 asked both placements to hold; since run 36
(2026-12-01), the 4 read on their scans, the second alone is asked.

(2) Nothing re-checked a carry once the date it copied changed: a gate asks
that every carry the corpus holds as written still copies its writ above's
date (`latinday.carries_held`)."""
import csv
import sqlite3

import pytest

from etl import latinday, verify
from etl.tests.test_the_latin_carry import _rows, _stream, _survey
from etl.tests.test_the_latin_day_spelled_as_a_word import _corpus

# The shape of -02593/-02594: the two writs share a run ("quod habere faciat
# Herefordensi episcopo") and a tail ("de dono regis"), and the writ below's
# span, started inside the writ above, reaches its own clause through a note
# after it, so it holds the writ above's clause and its own.
SHARED_ABOVE = ("Mandatum est custodi foreste de Feckenham quod habere faciat"
                " Herefordensi episcopo viginti damas in predicta foresta ad"
                " parcum suum de Prestbir instaurandum de dono regis. Teste"
                " rege apud Wudestok, secundo die Julii.")
SHARED_BELOW = ("Mandatum est constabulario Sancti Breavelli quod habere faciat"
                " Herefordensi episcopo duos cervos in foresta regis de Den de"
                " dono regis. Teste ut supra. Cancellatum quia in rotulo de"
                " liberate.")


def _shared_rows(below=SHARED_BELOW):
    rows = _rows(below=below)
    # its stored date words are its own clause's, as every dated Latin row's
    # are (run 63: 0 of 12,186 store words their text does not print)
    rows[1] = rows[1][:4] + (SHARED_ABOVE + " 1 HENRY III. 1217.",) \
        + rows[1][5:8] + ("secundo die Julii",) + rows[1][9:]
    return rows


def test_a_span_started_inside_the_writ_above_is_placed_after_its_clause():
    stream = _stream(SHARED_ABOVE, SHARED_BELOW)
    # run 33's placement starts inside the writ above, through the shared run
    first = latinday.place(SHARED_BELOW, stream)
    above_teste = stream[1].index("Teste")
    assert first[0] < above_teste
    # placed again from the words after the writ above's own clause opens
    again = latinday.place(SHARED_BELOW, stream, after=above_teste + 1)
    assert again[0] == stream[1].index("Mandatum", above_teste)
    # run 33's placement held both clauses, and refused a right carry; the
    # placement after the writ above's clause holds one, and writes it
    assert latinday.nothing_between(stream, SHARED_ABOVE, SHARED_BELOW) is None


def test_the_default_survey_writes_a_carry_whose_span_began_in_the_writ_above(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _shared_rows())
    got = _survey(conn, _stream(SHARED_ABOVE, SHARED_BELOW), monkeypatch)
    assert got["slugs"] == ["undated-3"]
    assert "undated-3" not in got["left"]


def test_a_writ_above_holding_only_its_clause_is_counted_back_from_the_carry():
    # closerollsofreig06grea-01777 holds only a clause, whose opening words
    # are a formula too common to place, so it is placed after its "Teste";
    # counted forward from there the first opener is the writ below's own
    clause = "Teste rege apud Westmonasterium, tercio die Marcii."
    others = [f"Pro homine {w}. Rex dedit ei unam quercum. Teste rege apud"
              f" Westmonasterium, {d} die Aprilis."
              for w, d in (("alpha", "ij"), ("beta", "iij"), ("gamma", "iv"),
                           ("delta", "v"), ("epsilon", "vj"), ("zeta", "vij"),
                           ("eta", "viij"))]
    below = ("Pro Willelmo filio Roberti. Quia rex accepit per inquisicionem"
             " quod due acre terre extiterunt in manu regis per unum annum,"
             " mandatum est vicecomiti quod plenam seisinam habere faciat."
             " Teste ut supra.")
    stream = _stream(*others, clause, below)
    a = latinday.place(clause, stream)
    assert stream[1][a[0] - 1] == "Teste"     # placed after its own opener
    assert latinday.nothing_between(stream, clause, below) is None


def test_the_gap_is_counted_from_the_end_of_the_writ_above_s_clause():
    def lost(n):
        return " ".join(f"verbum{chr(97 + i % 26)}{chr(97 + i // 26)}"
                        for i in range(n))
    from etl.tests.test_the_latin_carry import ABOVE, BELOW
    # as many words between as a page's head and a note may take
    near = _stream(ABOVE, lost(latinday.CARRY_GAP_WORDS - 1), BELOW)
    assert latinday.nothing_between(near, ABOVE, BELOW) is None
    far = _stream(ABOVE, lost(latinday.CARRY_GAP_WORDS + 1), BELOW)
    assert (latinday.nothing_between(far, ABOVE, BELOW)
            == latinday.CARRY_BETWEEN)


def test_clause_words_counts_from_the_writ_s_own_last_clause():
    assert latinday.clause_words(
        "Rex dedit. Teste rege apud Wudestok, secundo die Julii.") == 7
    # the last clause, and a page's head after it counted with it
    assert latinday.clause_words(
        "Teste rege. Et mandatum. Teste rege apud Merton, xx die Maii."
        " 1 HENRY III.") == 9
    assert latinday.clause_words("Rex dedit ei unam quercum.") == 0


def test_the_two_reports_are_the_default_and_their_flags_are_gone(tmp_path):
    # run 36: the placement after the writ above's clause and depth two are
    # what --apply writes, so neither flag is read any more
    for flag in ("--after-its-clause", "--below-a-carry"):
        with pytest.raises(SystemExit) as e:
            latinday.main([str(tmp_path / "none.db"), flag])
        assert e.value.code == 2


# ---- (2) a carry still copies its writ above's date --------------------


def _ledger(tmp_path, rows):
    path = tmp_path / "ledger.csv"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["table", "row_id", "slug", "column",
                                           "old", "new", "why", "status",
                                           "proposed_by", "decided_by",
                                           "note"])
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return str(path)


def _carry_row(slug, above, new, status="acted", column="entry_date"):
    return {"table": "entries", "row_id": "3", "slug": slug, "column": column,
            "old": "", "new": new, "status": status,
            "why": ("its clause reads 'Teste ut supra'; the writ directly above"
                    f" it, {above}, is dated {new} by its own clause, and the"
                    " Tesseract reading of the page holds nothing between"
                    " them"),
            "proposed_by": "etl.latinday", "decided_by": "etl.latinday",
            "note": ""}


def _two(tmp_path, above_date, carry_date="1217-03-07", above_conf="inferred"):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
                 " entry_date TEXT, date_confidence TEXT)")
    conn.executemany("INSERT INTO entries VALUES (?, ?, ?, ?)",
                     [(2, "above-2", above_date, above_conf),
                      (3, "carry-3", carry_date, "inferred")])
    return conn


def test_a_carry_whose_writ_above_still_holds_its_date_passes(tmp_path):
    path = _ledger(tmp_path, [_carry_row("carry-3", "above-2", "1217-03-07")])
    got = latinday.carries_held(_two(tmp_path, "1217-03-07"), path)
    assert got == {"carries": 1, "loose": [], "not_held": [], "absent": 0}


def test_a_carry_whose_writ_above_was_put_back_moved_or_doubted_fails(
        tmp_path):
    path = _ledger(tmp_path, [_carry_row("carry-3", "above-2", "1217-03-07")])
    for now, conf in ((None, "uncertain"), ("1217-03-08", "inferred"),
                      ("1217-03-07", "uncertain")):
        got = latinday.carries_held(_two(tmp_path, now, above_conf=conf),
                                    path)
        assert got["loose"] == [("carry-3", "above-2", "1217-03-07", now,
                                 conf)], (now, conf)


def test_the_corpus_not_the_status_says_what_a_carry_holds(tmp_path):
    rows = [_carry_row("carry-3", "above-2", "1217-03-07"),
            # another kind of row and another column are not asked
            dict(_carry_row("carry-3", "above-2", "1217-03-07"),
                 why="its clause reads 'nono die Marcii'; in 1 Henry III"),
            _carry_row("carry-3", "above-2", "3", column="month"),
            # a slug this corpus does not hold
            _carry_row("carry-9", "above-2", "1217-03-07")]
    got = latinday.carries_held(_two(tmp_path, "1217-03-07"),
                                _ledger(tmp_path, rows))
    assert got == {"carries": 1, "loose": [], "not_held": [], "absent": 1}
    # a row marked withdrawn whose cell the corpus still holds is asked: its
    # writ above put back, it is loose (the run 34 review)
    withdrawn = [_carry_row("carry-3", "above-2", "1217-03-07",
                            status="withdrawn")]
    got = latinday.carries_held(_two(tmp_path, None),
                                _ledger(tmp_path, withdrawn))
    assert got["loose"] == [("carry-3", "above-2", "1217-03-07", None,
                             "inferred")]
    # the carry itself no longer holds the date written: named, not asked;
    # a withdrawn row the corpus does not hold is not named
    got = latinday.carries_held(_two(tmp_path, None, carry_date=None),
                                _ledger(tmp_path, rows[:1]))
    assert got == {"carries": 0, "loose": [], "not_held": ["carry-3"],
                   "absent": 0}
    got = latinday.carries_held(_two(tmp_path, None, carry_date=None),
                                _ledger(tmp_path, withdrawn))
    assert got == {"carries": 0, "loose": [], "not_held": [], "absent": 0}


def test_the_gate_fails_on_a_loose_carry(tmp_path, monkeypatch):
    path = _ledger(tmp_path, [_carry_row("carry-3", "above-2", "1217-03-07")])
    monkeypatch.setattr(latinday, "LEDGER", path)
    for above, want in (("1217-03-07", verify.PASS), (None, verify.FAIL)):
        ck = verify.Checks()
        verify.check_every_latin_carry_still_copies_its_writ_above(
            _two(tmp_path, above), ck)
        assert [r[0] for r in ck.results] == [want], ck.results
    ck = verify.Checks()
    verify.check_every_latin_carry_still_copies_its_writ_above(
        _two(tmp_path, "1217-03-07", carry_date=None), ck)
    assert [r[0] for r in ck.results] == [verify.WARN]
    monkeypatch.setattr(latinday, "LEDGER", str(tmp_path / "missing.csv"))
    ck = verify.Checks()
    verify.check_every_latin_carry_still_copies_its_writ_above(
        _two(tmp_path, None), ck)
    assert [r[0] for r in ck.results] == [verify.PASS]


# ---- the placement after the writ above's clause ----------------------


def test_the_placement_after_the_clause_refuses_what_both_refused(
        tmp_path, monkeypatch):
    from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN
    lost = " ".join(f"verbum{chr(97 + i % 26)}{chr(97 + i // 26)}"
                    for i in range(latinday.CARRY_GAP_WORDS + 1))
    cases = [(_stream(ABOVE, BETWEEN, BELOW), latinday.CARRY_BETWEEN),
             (_stream(ABOVE, lost, BELOW), latinday.CARRY_BETWEEN),
             (latinday.stream_of([(5, ABOVE.split()), (7, BELOW.split())]),
              latinday.CARRY_UNPLACED),
             (_stream(ABOVE, BELOW.replace("ut supra", "ut snpra")),
              latinday.CARRY_UNPLACED),
             (_stream(BELOW, ABOVE), latinday.CARRY_UNPLACED)]
    for stream, want in cases:
        assert latinday.nothing_between(stream, ABOVE, BELOW) == want
    # and what neither refused
    assert latinday.nothing_between(_stream(ABOVE, BELOW), ABOVE, BELOW) \
        is None


def test_a_lost_writ_below_a_writ_above_that_is_only_a_clause_is_seen():
    # the review's probe: the writ above holds only a clause, placed after
    # its "Teste"; a writ lost between them, its own clause read. Counted
    # back from the writ below's "ut supra", the opener before its own is
    # the lost writ's, and every count from the writ above's first placed
    # word has a clause to spare: placed where the stored text puts it, the
    # writ above's own opener leaves the lost writ's clause between
    clause = "Teste rege apud Westmonasterium, tercio die Marcii."
    others = [f"Pro homine {w}. Rex dedit ei unam quercum. Teste rege apud"
              f" Westmonasterium, {d} die Aprilis."
              for w, d in (("alpha", "ij"), ("beta", "iij"), ("gamma", "iv"),
                           ("delta", "v"), ("epsilon", "vj"), ("zeta", "vij"),
                           ("eta", "viij"))]
    lost = ("Pro abbate de Rading. Rex concessit abbati unum dolium vini de"
            " prisa sua. Teste rege apud Merton, quinto die Marcii.")
    below = ("Pro Willelmo filio Roberti. Quia rex accepit per inquisicionem"
             " quod due acre terre extiterunt in manu regis per unum annum,"
             " mandatum est vicecomiti quod plenam seisinam habere faciat."
             " Teste ut supra.")
    stream = _stream(*others, clause, lost, below)
    assert stream[1][latinday.own_opener(stream, clause)] == "Teste"
    assert stream[1][latinday.own_opener(stream, clause) + 4] == "tercio"
    assert (latinday.nothing_between(stream, clause, below)
            == latinday.CARRY_BETWEEN)
    # with nothing lost between, the same pair is a carry
    stream = _stream(*others, clause, below)
    assert latinday.nothing_between(stream, clause, below) is None


def test_the_writ_above_s_opener_is_found_where_its_text_puts_it():
    from etl.tests.test_the_latin_carry import ABOVE, BELOW
    # the writ before's clause just before the writ above, and the writ
    # above's opener misread by the second reading
    before = "Rex dedit Johanni unam quercum. Teste rege apud Merton, ij die."
    stream = _stream(before, ABOVE, BELOW)
    own = latinday.own_opener(stream, ABOVE)
    assert stream[1][own] == "Teste" and stream[1][own + 3] == "Westmonasterium,"
    misread = _stream(before, ABOVE.replace("Teste", "Tcste"), BELOW)
    own = latinday.own_opener(misread, ABOVE)
    assert misread[1][own] == "Tcste"
    assert latinday.nothing_between(misread, ABOVE, BELOW) is None


def test_the_report_places_the_writ_below_after_the_clause(tmp_path,
                                                            monkeypatch,
                                                            capsys):
    db = tmp_path / "c.db"
    _corpus(db, _shared_rows()).close()
    stream = _stream(SHARED_ABOVE, SHARED_BELOW)
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: stream)
    monkeypatch.setattr(latinday, "spans_by_volume_code", lambda codes: {})
    assert latinday.main([str(db), "--cache", "/nowhere", "--ledger",
                          str(tmp_path / "none.csv")]) == 0
    assert "would date 1 entries" in capsys.readouterr().out
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT entry_date FROM entries WHERE id = 3"
                         ).fetchone()[0] is None


def test_a_clause_between_is_refused_where_the_writ_below_s_own_is_misread():
    # the final count alone would let one clause between stand in for the
    # writ below's own "Teste", read "Tcste" by the second reading
    from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN
    stream = _stream(ABOVE, BETWEEN, BELOW.replace("Teste ut", "Tcste ut"))
    assert (latinday.nothing_between(stream, ABOVE, BELOW)
            == latinday.CARRY_BETWEEN)


def test_a_writ_merged_into_the_carry_is_refused_by_the_second_placement():
    # run 33's case, asked of the placement after the writ above's clause:
    # the writ below's span ends before its own clause, so only the count
    # through its "ut supra" sees the merged writ's
    from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN
    formula = "et hoc de dono regis. Teste ut supra."
    below = BELOW.replace("Teste ut supra.", formula)
    merged = (BETWEEN.replace("Teste", "Tcste").replace("xx die", "xx dic")
              + " " + below)
    others = [f"Pro homine {w}. Rex dedit ei unam quercum, {formula}"
              for w in ("alpha", "beta", "gamma", "delta", "epsilon",
                        "zeta", "eta")]
    stream = _stream(ABOVE, BETWEEN, below, *others)
    assert (latinday.nothing_between(stream, ABOVE, merged)
            == latinday.CARRY_BETWEEN)
    stream = _stream(ABOVE, below, *others)
    assert latinday.nothing_between(stream, ABOVE, below) is None


def test_an_ut_supra_in_the_writ_above_is_not_the_writ_below_s():
    # placed first from inside the writ above, the writ below's "ut supra"
    # is looked for from there, and the writ above's own words can hold one
    above = SHARED_ABOVE.replace("viginti damas",
                                 "viginti damas ut supra dictum est")
    stream = _stream(above, SHARED_BELOW)
    assert latinday.place(SHARED_BELOW, stream)[0] < stream[1].index("ut")
    assert (latinday.nothing_between(stream, above, SHARED_BELOW)
            == latinday.CARRY_UNPLACED)


def test_a_writ_merged_into_the_writ_above_is_refused_as_run_33_refused_it():
    # the stored row above holds two writs, the first's "Teste" misread by
    # the Archive's text ("Tcste"), read by the second reading: a clause
    # inside the writ above beyond what its stored text holds
    from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN
    merged = BETWEEN.replace("Teste", "Tcste") + " " + ABOVE
    stream = _stream(BETWEEN, ABOVE, BELOW)
    assert (latinday.nothing_between(stream, merged, BELOW)
            == latinday.CARRY_BETWEEN)
