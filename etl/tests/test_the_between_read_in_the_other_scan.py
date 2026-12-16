"""Run 63 of GAP 1 (2026-12-09, the default; `--without-other-scan-between`
is a report): a carry's between test, which asks a writ's own
scan's Tesseract reading whether anything lies between the writ and the writ
above it (`etl.latinday.nothing_between`), is asked of the book's OTHER scan
where the row's own reading places the writ or the writ above nowhere, as a
page its cache holds no words of does (`between_in_either`).
`patentrollsreig02lytegoog`'s cache holds words on 439 of its 768 leaves, so
its "ut proximo supra" writs were refused as CARRY_UNPLACED that
`patentrollsreig00sirgoog`'s reading of the same print places. A placement
out of order or leaves apart is the own reading's word and stands, and the
other scan's own verdict is the one asked, every refusal of it standing."""
import pytest

from etl import latinday
from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN, _rows, _stream
from etl.tests.test_the_latin_day_spelled_as_a_word import _corpus
from etl.tests.test_the_ut_supra_read_in_the_other_scan import MISREAD

# the words a page holds where it does not hold the writ below: another writ
ELSEWHERE = ("Pro priore de Bermundeseia. Rex vicecomiti Surreie salutem."
             " Precipimus tibi quod priori de Bermundeseia habere facias"
             " decem summas bladi. Teste rege apud Merton', x die Aprilis.")


def _survey(conn, own, other, monkeypatch, **kw):
    """The survey of a volume WITH a cache of its own (`own`, the reading
    `page_stream` hands over), its other scan handed over as `other`."""
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: own)
    return latinday.survey(conn, printed={}, cache="/nowhere", carries={},
                           other_scan_for=lambda r: ("the_other_scan", other),
                           **kw)


# --- the test, one pair -------------------------------------------------------

def test_a_pair_the_own_reading_places_is_the_own_readings_to_judge():
    # its own reading holds a writ between; the other scan holds none
    got = latinday.between_in_either(_stream(ABOVE, BETWEEN, BELOW),
                                     _stream(ABOVE, BELOW), ABOVE, BELOW)
    assert got == (latinday.CARRY_BETWEEN, False)
    assert latinday.between_in_either(_stream(ABOVE, BELOW), None,
                                      ABOVE, BELOW) == (None, False)


@pytest.mark.parametrize("own", [(ABOVE, ELSEWHERE), (ELSEWHERE, BELOW)],
                         ids=["the writ below nowhere", "the writ above nowhere"])
def test_a_writ_its_own_reading_places_nowhere_is_read_in_the_other_scan(own):
    assert latinday.between_in_either(_stream(*own), _stream(ABOVE, BELOW),
                                      ABOVE, BELOW) == (None, True)


def test_the_other_scans_refusal_stands():
    got = latinday.between_in_either(_stream(ABOVE, ELSEWHERE),
                                     _stream(ABOVE, BETWEEN, BELOW),
                                     ABOVE, BELOW)
    assert got == (latinday.CARRY_BETWEEN, True)


def test_out_of_order_in_its_own_reading_is_no_writ_placed_nowhere():
    # both placed, the writ below first: the own reading's word stands
    got = latinday.between_in_either(_stream(BELOW, ABOVE),
                                     _stream(ABOVE, BELOW), ABOVE, BELOW)
    assert got == (latinday.CARRY_UNPLACED, False)


def test_leaves_apart_in_its_own_reading_is_no_writ_placed_nowhere():
    own = latinday.stream_of([(5, ABOVE.split()), (6, ELSEWHERE.split()),
                              (7, ELSEWHERE.split()), (9, BELOW.split())])
    assert latinday.place(ABOVE, own) and latinday.place(BELOW, own)
    got = latinday.between_in_either(own, _stream(ABOVE, BELOW), ABOVE, BELOW)
    assert got == (latinday.CARRY_UNPLACED, False)


def test_with_no_other_scan_a_writ_placed_nowhere_stays_unplaced():
    assert latinday.between_in_either(_stream(ABOVE, ELSEWHERE), None,
                                      ABOVE, BELOW) \
        == (latinday.CARRY_UNPLACED, False)


# --- the survey ---------------------------------------------------------------

def test_without_it_the_survey_asks_no_other_scan(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, ELSEWHERE), _stream(ABOVE, BELOW),
                  monkeypatch, other_between=False)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_UNPLACED


def test_the_default_survey_reads_the_between_in_the_other_scan(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, ELSEWHERE), _stream(ABOVE, BELOW),
                  monkeypatch)
    assert got["slugs"] == ["undated-3"]
    assert got["classes"][latinday.CARRIED] == 1
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new["entry_date"] == "1217-03-07"
    why = got["cells"][0]["why"]
    assert latinday.carried_from(why) == "dated-2"
    assert "the_other_scan" in why and "places one of them nowhere" in why


def test_it_needs_the_twin_scan(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, ELSEWHERE), _stream(ABOVE, BELOW),
                  monkeypatch, twin_scan=False)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_UNPLACED


def test_a_writ_its_own_reading_places_keeps_its_own_verdict(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, BETWEEN, BELOW), _stream(ABOVE, BELOW),
                  monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN


def test_the_other_scan_holding_a_writ_between_refuses(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, ELSEWHERE),
                  _stream(ABOVE, BETWEEN, BELOW), monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_BETWEEN


def test_every_other_guard_of_the_carry_is_still_asked(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows(regnal=2))
    got = _survey(conn, _stream(ABOVE, ELSEWHERE), _stream(ABOVE, BELOW),
                  monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_REGNAL


def test_a_misread_ut_supra_names_the_scan_that_read_the_between(
        tmp_path, monkeypatch):
    # use 2 (run 53) in a volume WITH a cache of its own: the other scan
    # prints "ut supra" at the opener, and reads what lies between where
    # the own reading places the writ nowhere
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD))
    got = _survey(conn, _stream(ABOVE, ELSEWHERE), _stream(ABOVE, BELOW),
                  monkeypatch)
    assert got["slugs"] == ["undated-3"]
    assert got["classes"][latinday.TWIN_SCAN_CARRIED] == 1
    why = got["cells"][0]["why"]
    assert "places one of them nowhere" in why
    assert "the_other_scan" in why.split("holds nothing between")[0]


# --- the command ----------------------------------------------------------------

@pytest.mark.parametrize("flag", ["--apply", "--revert"])
def test_the_report_without_it_writes_nothing(flag, tmp_path):
    conn = _corpus(tmp_path / "c.db", _rows())
    conn.close()
    assert latinday.main([str(tmp_path / "c.db"),
                          "--without-other-scan-between", flag,
                          "--ledger", str(tmp_path / "l.csv")]) == 2
    assert not (tmp_path / "l.csv").exists()


# --- the writ above's own date (run 63) -------------------------------------
# patentrollsreig02lytegoog-01711: the row opens with the end of the writ
# above it ("apud Norwicum, xxiij die Septembris, anno regni nostri vj") and
# is stored 23 September 1222, while its own writ's clause, "Teste H. de
# Burgo etc. apud Westmonasterium, xxiij die Aprilis", runs on into -01712.
FIRST = ("etc. apud Norwicum, xxiij die Septembris, anno regni nostri vj. Per"
         " eundem. Dominus rex attornavit Thomam de Muleton' et Simonem de"
         " Seis ad capiendam assisam ultime presentacionis. Teste H.")


@pytest.mark.parametrize("text, raw, held", [
    (ABOVE, "vij die Marcii", True),          # its own last clause
    (FIRST, "xxiij  die  Septembris", False),  # an earlier writ's clause
    (FIRST, None, True),                       # no words: a carry's
    ("apud Castrum Godrich, iiij die Julii.", "iiij die Julii", False),
])
def test_a_writs_date_words_are_asked_in_its_own_last_clause(text, raw, held):
    assert latinday.dated_by_its_last_clause(text, raw) is held


def test_a_writ_above_holding_an_earlier_writs_date_is_not_carried(
        tmp_path, monkeypatch):
    rows = _rows()
    rows[1] = rows[1][:4] + (FIRST,) + rows[1][5:8] \
        + ("xxiij die Septembris",) + rows[1][9:]
    conn = _corpus(tmp_path / "c.db", rows)
    got = _survey(conn, _stream(FIRST, BELOW), _stream(FIRST, BELOW),
                  monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_ABOVE_FIRST


# --- the independent review's pins (run 63) ------------------------------------

@pytest.mark.parametrize("text, raw, held", [
    # stored words are double-spaced on the served corpus; the clause is not
    (ABOVE, "vij  die  Marcii", True),
    # a day is a word: "vij" does not stand inside "xvij"
    ("Teste rege apud Westmonasterium, xvij die Februarii.",
     "vij die Februarii", False),
    ("Teste rege apud Westmonasterium, iiij die Julii.", "ij die Julii",
     False),
    # the LAST clause: dated in the first, "ut supra" in the last
    ("Teste rege apud Westmonasterium, vij die Marcii. Et mandatum est"
     " vicecomiti quod idem faciat. Teste ut supra.", "vij die Marcii",
     False),
])
def test_the_guard_asks_words_in_the_last_clause(text, raw, held):
    assert latinday.dated_by_its_last_clause(text, raw) is held


def test_a_parser_chain_pair_placed_nowhere_is_read_in_the_other_scan(
        tmp_path, monkeypatch):
    from etl.tests.test_the_latin_carry_below_the_parsers import LINKS
    from etl.tests.test_the_latin_carry_below_the_parsers import (
        _rows as chain_rows)
    rows, slug = chain_rows(below=BELOW, links=2)
    conn = _corpus(tmp_path / "c.db", rows)
    # its own reading holds the row and the writ above it, and no reading
    # of the chain's root and first link: the chain's pair is placed nowhere
    own = _stream(ELSEWHERE, LINKS[1], BELOW)
    other = _stream(ABOVE, LINKS[0], LINKS[1], BELOW)
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: own)
    kw = dict(printed={}, cache="/nowhere", carries={},
              other_scan_for=lambda r: ("the_other_scan", other),
              later_dated=frozenset())
    assert latinday.survey(conn, other_between=False, **kw)["left"][slug] \
        .startswith(latinday.PC_BETWEEN)
    got = latinday.survey(conn, **kw)
    assert got["slugs"] == [slug]
    why = got["cells"][0]["why"]
    # the row's own pair was read in its own scan, the chain's in the other
    assert "the Tesseract reading of the page holds nothing between them" \
        in why
    assert "the book's other scan, read again (the_other_scan), holds" \
        " nothing between the writs of its chain" in why
    # a writ between two of the chain's writs in the other scan refuses
    other = _stream(ABOVE, BETWEEN, LINKS[0], LINKS[1], BELOW)
    kw["other_scan_for"] = lambda r: ("the_other_scan", other)
    got = latinday.survey(conn, **kw)
    assert got["slugs"] == [] and got["left"][slug].startswith(
        latinday.PC_BETWEEN)


@pytest.mark.parametrize("argv, asked", [([], True),
                                         (["--without-other-scan-between"],
                                          False)])
def test_the_command_asks_the_other_scan_unless_told_not_to(
        argv, asked, tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    conn.close()
    seen = {}
    real = latinday.survey

    def fake(conn, **kw):
        seen.update(kw)
        return real(conn, printed={}, cache=None, carries={},
                    other_between=kw["other_between"])
    monkeypatch.setattr(latinday, "survey", fake)
    assert latinday.main([str(tmp_path / "c.db"),
                          "--ledger", str(tmp_path / "l.csv")] + argv) == 0
    assert seen["other_between"] is asked
