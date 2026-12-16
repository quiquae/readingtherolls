"""A pass may withdraw its own un-ruled rows, and nothing else.

THE GAP THIS FILLS. `upsert_decision_csv` refuses to overwrite a human and
`act_on_proposals` refuses to overwrite any verdict, and between them a pass
could not correct its own un-disposed work: a row it wrote as
`one-name, proposed` stayed that way for ever, even after the pass learned
to settle it. On 21 September two passes wrote 766 proposals and were then
taught to decide 588 of them, and the file still held the questions.

The danger is obvious and is what every assertion here is about: a
retraction that reaches one row too far deletes a curator's work.
"""
import csv

from etl.io import (PROPOSED, retract_own_proposals, status_of,
                    upsert_decision_csv)

COLS = ["a", "b", "relation", "proposed_by", "status", "decided_by", "note"]
MINE = "scripts/mine.py"


def _rows(path):
    return list(csv.DictReader(open(path, encoding="utf-8-sig")))


def _write(path, rows):
    upsert_decision_csv(str(path), COLS, rows, ("a", "b"))


def test_it_withdraws_the_rows_this_pass_wrote_and_nobody_ruled(tmp_path):
    f = tmp_path / "d.csv"
    _write(f, [{"a": "x", "b": "y", "relation": "one-name",
                "proposed_by": MINE, "status": PROPOSED, "decided_by": "",
                "note": ""}])
    assert retract_own_proposals(str(f), MINE) == 1
    assert _rows(f) == []


def test_a_humans_verdict_survives(tmp_path):
    """Confirmed, rejected, and anything with somebody's name on it."""
    f = tmp_path / "d.csv"
    _write(f, [
        {"a": "a1", "b": "b1", "relation": "one-name", "proposed_by": MINE,
         "status": "confirmed", "decided_by": "creagh", "note": ""},
        {"a": "a2", "b": "b2", "relation": "one-name", "proposed_by": MINE,
         "status": "rejected", "decided_by": "creagh", "note": ""},
        # still `proposed`, but somebody has put their name to it
        {"a": "a3", "b": "b3", "relation": "one-name", "proposed_by": MINE,
         "status": PROPOSED, "decided_by": "creagh", "note": "looking at it"},
    ])
    assert retract_own_proposals(str(f), MINE) == 0
    assert len(_rows(f)) == 3


def test_an_earlier_acted_verdict_survives(tmp_path):
    f = tmp_path / "d.csv"
    _write(f, [{"a": "x", "b": "y", "relation": "two-names",
                "proposed_by": MINE, "status": "acted",
                "decided_by": MINE, "note": ""}])
    assert retract_own_proposals(str(f), MINE) == 0
    assert len(_rows(f)) == 1


def test_another_passs_rows_survive(tmp_path):
    f = tmp_path / "d.csv"
    _write(f, [{"a": "x", "b": "y", "relation": "one-name",
                "proposed_by": "scripts/somebody_else.py",
                "status": PROPOSED, "decided_by": "", "note": ""}])
    assert retract_own_proposals(str(f), MINE) == 0
    assert len(_rows(f)) == 1


def test_a_file_without_proposed_by_is_left_alone(tmp_path):
    """An older, narrower decisions file cannot say who wrote a row, so
    nothing in it can be claimed."""
    f = tmp_path / "d.csv"
    upsert_decision_csv(str(f), ["a", "b", "status"],
                        [{"a": "x", "b": "y", "status": PROPOSED}], ("a", "b"))
    assert retract_own_proposals(str(f), MINE) == 0
    assert len(_rows(f)) == 1


def test_a_missing_file_and_an_empty_proposer_do_nothing(tmp_path):
    assert retract_own_proposals(str(tmp_path / "nope.csv"), MINE) == 0
    f = tmp_path / "d.csv"
    _write(f, [{"a": "x", "b": "y", "relation": "one-name",
                "proposed_by": MINE, "status": PROPOSED, "decided_by": "",
                "note": ""}])
    assert retract_own_proposals(str(f), "") == 0
    assert len(_rows(f)) == 1


def test_the_round_trip_converges(tmp_path):
    """Withdraw then rewrite: the second verdict replaces the first, and the
    file does not grow."""
    f = tmp_path / "d.csv"
    ask = {"a": "x", "b": "y", "relation": "one-name", "proposed_by": MINE,
           "status": PROPOSED, "decided_by": "", "note": "is it?"}
    _write(f, [ask])
    retract_own_proposals(str(f), MINE)
    settled = dict(ask, relation="two-names", status="acted",
                   decided_by=MINE, note="a forename, not a surname")
    _write(f, [settled])
    got = _rows(f)
    assert len(got) == 1
    assert got[0]["relation"] == "two-names"
    assert status_of(got[0]) == "acted"
