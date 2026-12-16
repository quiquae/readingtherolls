"""Run 64 of GAP 1 (2026-12-09; the survey's default since run 65,
`--without-weak-between` a report): a carry's
between test is asked of the book's other scan where the row's own reading
places the writ or the writ above only WEAKLY, not only where it places one
nowhere (`etl.latinday.placed_weakly`, `between_in_either(weak=True)`).

`latinday.place` takes a writ's start where three runs of four words agree,
and runs overlap, so three agreeing runs can be ONE phrase of six words.
`patentrollsreig02lytegoog`'s cache holds the Internet Archive's outage page
for 315 of its 768 leaves, so a writ whose page it lacks is "placed" on any
page sharing a six-word formula (`-00231` at leaf 505), the pair reads out
of order, and the other scan, which places both, was never asked. A
placement resting on one non-overlapping run lands off its neighbours' 439
times in 480 there. A strong placement keeps its own reading's word.

Run 65 made it the default (`survey(weak_between=True)`), in one commit with
the 13 writs it dates on the served corpus, since the date gate
(`etl.verify.check_no_latin_word_day_is_left_undated`) asks the default
survey."""
import pytest

from etl import latinday
from etl.tests.test_the_between_read_in_the_other_scan import ELSEWHERE, _survey
from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN, _rows, _stream
from etl.tests.test_the_latin_day_spelled_as_a_word import _corpus

# six words of the writ above, standing on a page that is not its own
PHRASE = "quadraginta quercus in foresta de Asshedon"
assert PHRASE in ABOVE


def _weak_own():
    """An own reading that lacks the pair's page: the writ below on leaf 5,
    and on leaf 9 another writ holding a six-word phrase of the writ above."""
    return latinday.stream_of([(5, BELOW.split()),
                               (9, (ELSEWHERE + " " + PHRASE).split())])


# --- the count ----------------------------------------------------------------

def test_three_overlapping_runs_are_one_run():
    own = _weak_own()
    # the trap: `place` takes the phrase for the writ
    assert latinday.place(ABOVE, own) is not None
    assert latinday.independent_runs(ABOVE, own) == 1
    assert latinday.independent_runs(ABOVE, _stream(ABOVE)) >= latinday.WEAK_RUNS
    assert latinday.independent_runs(ABOVE, _stream(ELSEWHERE)) == 0


def test_weak_is_fewer_than_the_votes_place_asks():
    assert latinday.WEAK_RUNS == latinday._VOTES


@pytest.mark.parametrize("own, weak", [
    (_stream(ABOVE, BELOW), False),
    (_weak_own(), True),
    (_stream(ABOVE, BELOW.replace("ut supra", "nt supra")), True),
], ids=["both placed whole", "a phrase", "no 'ut supra' read"])
def test_placed_weakly(own, weak):
    assert latinday.placed_weakly(own, ABOVE, BELOW) is weak


# --- the test, one pair -------------------------------------------------------

def test_by_default_a_weak_placement_is_the_own_readings_word():
    assert latinday.between_in_either(_weak_own(), _stream(ABOVE, BELOW),
                                      ABOVE, BELOW) \
        == (latinday.CARRY_UNPLACED, False)


def test_a_weak_placement_is_read_in_the_other_scan():
    assert latinday.between_in_either(_weak_own(), _stream(ABOVE, BELOW),
                                      ABOVE, BELOW, weak=True) == (None, True)


def test_no_ut_supra_read_in_its_own_span_is_read_in_the_other_scan():
    own = _stream(ABOVE, BELOW.replace("ut supra", "nt supra"))
    assert latinday.between_in_either(own, _stream(ABOVE, BELOW), ABOVE,
                                      BELOW) == (latinday.CARRY_UNPLACED, False)
    assert latinday.between_in_either(own, _stream(ABOVE, BELOW), ABOVE,
                                      BELOW, weak=True) == (None, True)


def test_a_strong_placement_out_of_order_stands():
    own = _stream(BELOW, ABOVE)
    assert not latinday.placed_weakly(own, ABOVE, BELOW)
    assert latinday.between_in_either(own, _stream(ABOVE, BELOW), ABOVE,
                                      BELOW, weak=True) \
        == (latinday.CARRY_UNPLACED, False)


def test_a_writ_between_in_the_own_reading_stands():
    assert latinday.between_in_either(_stream(ABOVE, BETWEEN, BELOW),
                                      _stream(ABOVE, BELOW), ABOVE, BELOW,
                                      weak=True) \
        == (latinday.CARRY_BETWEEN, False)


def test_with_no_other_scan_a_weak_placement_stays_unplaced():
    assert latinday.between_in_either(_weak_own(), None, ABOVE, BELOW,
                                      weak=True) \
        == (latinday.CARRY_UNPLACED, False)


def test_the_other_scans_refusal_stands():
    assert latinday.between_in_either(_weak_own(),
                                      _stream(ABOVE, BETWEEN, BELOW),
                                      ABOVE, BELOW, weak=True) \
        == (latinday.CARRY_BETWEEN, True)


# --- the survey ---------------------------------------------------------------

def test_the_report_without_it_does_not_ask_it(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _weak_own(), _stream(ABOVE, BELOW), monkeypatch,
                  weak_between=False)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_UNPLACED


def test_the_default_survey_dates_it_and_says_why(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _weak_own(), _stream(ABOVE, BELOW), monkeypatch)
    assert got["slugs"] == ["undated-3"]
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new["entry_date"] == "1217-03-07"
    why = got["cells"][0]["why"]
    assert latinday.carried_from(why) == "dated-2"
    assert "the_other_scan" in why and "only by a phrase" in why
    assert "nowhere" not in why


def test_a_writ_placed_nowhere_still_says_so(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    got = _survey(conn, _stream(ABOVE, ELSEWHERE), _stream(ABOVE, BELOW),
                  monkeypatch)
    why = got["cells"][0]["why"]
    assert "places one of them nowhere" in why and "phrase" not in why


def test_every_other_guard_of_the_carry_is_still_asked(tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows(regnal=2))
    got = _survey(conn, _weak_own(), _stream(ABOVE, BELOW), monkeypatch)
    assert got["slugs"] == []
    assert got["left"]["undated-3"] == latinday.CARRY_REGNAL


# --- the command ----------------------------------------------------------------

@pytest.mark.parametrize("flag", ["--apply", "--revert"])
def test_the_report_without_it_writes_nothing(flag, tmp_path):
    conn = _corpus(tmp_path / "c.db", _rows())
    conn.close()
    assert latinday.main([str(tmp_path / "c.db"), "--without-weak-between",
                          flag, "--ledger", str(tmp_path / "l.csv")]) == 2
    assert not (tmp_path / "l.csv").exists()


def test_the_opt_in_flag_is_gone(tmp_path):
    with pytest.raises(SystemExit) as e:
        latinday.main([str(tmp_path / "c.db"), "--weak-between"])
    assert e.value.code == 2


@pytest.mark.parametrize("argv, asked", [([], True), (["--apply"], True),
                                         (["--without-weak-between"], False)],
                         ids=["the report", "the write", "without it"])
def test_the_command_asks_it_unless_told_not_to(argv, asked, tmp_path,
                                                monkeypatch):
    conn = _corpus(tmp_path / "c.db", _rows())
    conn.close()
    seen = []
    real = latinday.survey

    def fake(conn, **kw):
        seen.append(kw.get("weak_between", "the default"))
        return real(conn, printed={}, cache=None, carries={},
                    weak_between=kw.get("weak_between", True))
    monkeypatch.setattr(latinday, "survey", fake)
    assert latinday.main([str(tmp_path / "c.db"),
                          "--ledger", str(tmp_path / "l.csv")] + argv) == 0
    # the survey that writes (or reports) names it; the report after a write
    # takes the default, which asks it
    assert seen[0] is asked
    assert all(w in (True, "the default") for w in seen[1:])


# --- the independent review's pins (run 65) ----------------------------------
# The survey hands `weak_between` to `twin_scan_carry` and to every pair of a
# parser chain; a fixture of the plain carry alone left both hand-offs
# unpinned (each set to False, the other tests stayed green). `-03104`, whose
# clause the scan misread "at supra", is dated only through the first.

def test_a_misread_ut_supra_placed_weakly_is_read_in_the_other_scan(
        tmp_path, monkeypatch):
    from etl.tests.test_the_ut_supra_read_in_the_other_scan import MISREAD
    conn = _corpus(tmp_path / "c.db", _rows(below=MISREAD))
    own = latinday.stream_of([(5, MISREAD.split()),
                              (9, (ELSEWHERE + " " + PHRASE).split())])
    other = _stream(ABOVE, BELOW)
    assert _survey(conn, own, other, monkeypatch,
                   weak_between=False)["slugs"] == []
    got = _survey(conn, own, other, monkeypatch)
    assert got["slugs"] == ["undated-3"]
    assert got["classes"][latinday.TWIN_SCAN_CARRIED] == 1
    assert "only by a phrase" in got["cells"][0]["why"]


def test_a_parser_chain_pair_placed_weakly_is_read_in_the_other_scan(
        tmp_path, monkeypatch):
    from etl.tests.test_the_latin_carry_below_the_parsers import LINKS
    from etl.tests.test_the_latin_carry_below_the_parsers import (
        _rows as chain_rows)
    rows, slug = chain_rows(below=BELOW, links=2)
    conn = _corpus(tmp_path / "c.db", rows)
    # the row and the writ above it placed whole on leaf 5; the chain's first
    # link only by six of its words inside another writ on leaf 9
    phrase = "constabulario Turris Londonie quod liberet priori"
    assert phrase in LINKS[0]
    own = latinday.stream_of([(4, ABOVE.split()),
                              (5, (LINKS[1] + " " + BELOW).split()),
                              (9, (ELSEWHERE + " " + phrase).split())])
    assert latinday.independent_runs(LINKS[0], own) == 1
    other = _stream(ABOVE, LINKS[0], LINKS[1], BELOW)
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: own)
    kw = dict(printed={}, cache="/nowhere", carries={},
              other_scan_for=lambda r: ("the_other_scan", other),
              later_dated=frozenset())
    assert latinday.survey(conn, weak_between=False, **kw)["left"][slug] \
        .startswith(latinday.PC_BETWEEN)
    got = latinday.survey(conn, **kw)
    assert got["slugs"] == [slug]
    why = got["cells"][0]["why"]
    # the row's own pair was read in its own scan, the chain's in the other
    assert "the Tesseract reading of the page holds nothing between them" \
        in why
    assert "the book's other scan, read again (the_other_scan), holds" \
        " nothing between the writs of its chain" in why
