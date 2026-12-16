"""A regnal year the parser's own page heads refused, and kept, is cleared.

`etl.regnalrefused` (2026-12-12). Over the served corpus it clears the 9
refused 10s of Rotuli Litterarum Clausarum II (entry orders 3293 to 3325, a run
of 11 Henry III), and `etl.regnalbetween` then gives the 33 rows of the run 11.
These pin its guards on a corpus of a few rows, with the parse handed to it.
"""
from __future__ import annotations

import csv
import hashlib
import sqlite3

import pytest

from etl import refile
from etl import regnalbetween
from etl import regnalrefused as rr
from etl import wantingrolls
from etl import verify

@pytest.fixture(autouse=True)
def _no_real_ledgers(tmp_path, monkeypatch):
    """The ledger guard reads every cell ledger under `rr.AALT`: here, a
    folder of the test's own."""
    d = tmp_path / "aalt"
    d.mkdir()
    monkeypatch.setattr(rr, "AALT", str(d))
    return d


TEXT = "the volume's text, as measured"
CODE = "close/ia_test"
VOLS = {CODE: ("test", "sub", hashlib.sha256(TEXT.encode()).hexdigest())}


def _corpus(tmp_path, rows):
    conn = sqlite3.connect(tmp_path / "c.db")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
      CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
      CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
      CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
      CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,
        volume_id INTEGER, entry_order INTEGER, entry_text TEXT,
        entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,
        regnal_year_from_date INTEGER, date_confidence TEXT,
        raw_date_text TEXT, roll_type_id INTEGER, monarch_id INTEGER);
      INSERT INTO volumes VALUES (1, 'close/ia_test');
      INSERT INTO roll_types VALUES (1, 'close');
      INSERT INTO monarchs VALUES (1, 'hen3');
    """)
    for i, r in enumerate(rows, 1):
        conn.execute(
            "INSERT INTO entries VALUES (?,?,1,?,?,?,NULL,NULL,?,?,?,NULL,1,1)",
            (i, r["slug"], i, r.get("text", "writ %d" % i), r.get("date"),
             r.get("regnal"), r.get("mark"),
             "inferred" if r.get("date") else "uncertain"))
    conn.commit()
    return conn


def _texts(tmp_path, text=TEXT):
    d = tmp_path / "texts"
    d.mkdir(exist_ok=True)
    (d / "test_djvu.txt").write_text(text, encoding="utf-8")
    return str(d)


def _parse(new):
    """A parse that gives row i the reading new[i]: (regnal, date_source),
    or None for a row the parse dates by its page heads."""
    def parse(text, identifier=None):
        assert text == TEXT and identifier == "test"
        out = []
        for i, n in enumerate(new, 1):
            reg, src, *stated = n if n else (None, "page heads agree")
            out.append({"entry_text": "writ %d" % i, "regnal_year": reg,
                        "date_source": src, "entry_date": None,
                        "regnal_stated": bool(stated and stated[0])})
        return out
    return parse


REFUSED = (10, rr.REFUSED)


def _survey(tmp_path, conn, new, volumes=VOLS, text=TEXT):
    return rr.survey(conn, _texts(tmp_path, text), volumes, parse=_parse(new))


def _year(conn, slug):
    return conn.execute("SELECT regnal_year, regnal_year_from_date,"
                        " entry_date FROM entries WHERE slug = ?",
                        (slug,)).fetchone()


def test_a_refused_number_on_an_undated_row_is_cleared(tmp_path):
    conn = _corpus(tmp_path, [dict(slug="a", regnal=10),
                              dict(slug="b", date="1226-11-21", regnal=11)])
    got = _survey(tmp_path, conn, [REFUSED, None])
    assert got["slugs"] == ["a"] and got["classes"][rr.CLEARED] == 1
    assert [(c["slug"], c["column"], c["old"], c["new"])
            for c in got["cells"]] == [("a", "regnal_year", "10", "")]
    assert got["cells"][0]["proposed_by"] == rr.PROPOSER
    ledger = str(tmp_path / "l.csv")
    assert rr.apply(conn, got, ledger) == 1
    assert tuple(_year(conn, "a")) == (None, None, None)
    assert tuple(_year(conn, "b")) == (11, None, "1226-11-21")
    again = _survey(tmp_path, conn, [REFUSED, None])
    assert again["cells"] == [] and again["slugs"] == ["a"]
    assert rr.apply(conn, again, ledger) == 0
    with open(ledger, newline="", encoding="utf-8") as f:
        assert [r["status"] for r in csv.DictReader(f)] == ["acted"]
    n, left = rr.revert(conn, ledger)
    assert n == 1 and left == [] and _year(conn, "a")[0] == 10


def test_a_number_its_own_clause_states_no_two_readings_name_is_cleared(
        tmp_path):
    """RLC I (2026-12-12, run 39): 31 of its 366 refused rows state the
    number in their own clause, read on past the clerk's own number (row
    `-01421`'s "anno &c. vij. iiij*. milia marc." read 4, its heads allowing
    7). Since 2026-12-14 the clause's year is written where two of three
    readings name it (`test_a_refused_year_its_own_clause_names.py`); a
    stated number whose three readings settle no year (here: no clause, no
    day, no window) is cleared as a carried one is, and says why."""
    conn = _corpus(tmp_path, [dict(slug="a", regnal=4),
                              dict(slug="b", regnal=10)])
    got = _survey(tmp_path, conn, [(4, rr.REFUSED, True), REFUSED])
    assert [c["slug"] for c in got["cells"]] == ["a", "b"]
    assert got["slugs"] == ["a", "b"] and got["left"] == []
    assert "settle no year" in got["cells"][0]["why"]
    assert "settle no year" not in got["cells"][1]["why"]
    ledger = str(tmp_path / "l.csv")
    assert rr.apply(conn, got, ledger) == 2
    assert _year(conn, "a")[0] is None and _year(conn, "b")[0] is None
    assert _survey(tmp_path, conn, [(4, rr.REFUSED, True), REFUSED]
                   )["cells"] == []


def test_a_number_the_parse_does_not_refuse_is_never_touched(tmp_path):
    conn = _corpus(tmp_path, [dict(slug="a", regnal=10), dict(slug="b")])
    for reading in (None, (10, "regnal within page heads"),
                    (None, rr.REFUSED)):
        got = _survey(tmp_path, conn, [reading, reading])
        assert got["cells"] == [] and got["slugs"] == [] and got["left"] == []


def test_a_row_another_pass_dated_or_gave_a_year_is_left_by_name(tmp_path):
    conn = _corpus(tmp_path, [
        dict(slug="dated", date="1225-11-21", regnal=10),
        dict(slug="marked", regnal=10, mark=2),
        dict(slug="other", regnal=11),
        dict(slug="text", regnal=10, text="another reading")])
    got = _survey(tmp_path, conn, [REFUSED] * 4)
    assert got["cells"] == [] and got["slugs"] == []
    assert dict((s, c) for c, s in got["left"]) == {
        "dated": rr.DATED, "marked": rr.MARKED, "other": rr.OTHER,
        "text": rr.TEXT_DIFFERS}


def test_a_text_not_measured_or_not_aligned_judges_nothing(tmp_path):
    conn = _corpus(tmp_path, [dict(slug="a", regnal=10)])
    other = {CODE: ("test", "sub", "0" * 64)}
    got = _survey(tmp_path, conn, [REFUSED], volumes=other)
    assert got["volumes_read"] == 0 and got["unread"] == ["a"]
    assert got["classes"][rr.NO_TEXT] == 1 and got["cells"] == []
    got = _survey(tmp_path, conn, [REFUSED, REFUSED])
    assert got["classes"][rr.NOT_ALIGNED] == 1 and got["cells"] == []
    # an unread volume withdraws nothing a revert left proposed
    ledger = str(tmp_path / "l.csv")
    rr.apply(conn, _survey(tmp_path, conn, [REFUSED]), ledger, write=False)
    rr.apply(conn, _survey(tmp_path, conn, [REFUSED], volumes=other), ledger)
    with open(ledger, newline="", encoding="utf-8") as f:
        assert [r["status"] for r in csv.DictReader(f)] == ["proposed"]


def _between_row(slug, new):
    return dict(refile._row("entries", 1, slug, "regnal_year", None, new,
                            "the rows either side"),
                status="acted", proposed_by=regnalbetween.PROPOSER)


def _gate(conn):
    ck = verify.Checks()
    verify.check_every_refused_regnal_year_is_still_cleared(conn, ck)
    return ck.results[-1]


def test_the_gate_reads_a_cleared_year_and_the_year_given_over_it(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path, [dict(slug="a", regnal=10)])
    ledger = tmp_path / "cleared.csv"
    between = tmp_path / "between.csv"
    monkeypatch.setattr(rr, "LEDGER", str(ledger))
    monkeypatch.setattr(regnalbetween, "LEDGER", str(between))
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())
    assert _gate(conn)[0] == verify.PASS                  # no ledger yet
    rr.apply(conn, _survey(tmp_path, conn, [REFUSED]), str(ledger))
    assert _gate(conn)[0] == verify.PASS
    # the between pass gives the cleared row the year the rows either side
    # state: written over, so still held
    refile.save_day_ledger([_between_row("a", 11)], str(between))
    conn.execute("UPDATE entries SET regnal_year = 11,"
                 " regnal_year_from_date = 2 WHERE slug = 'a'")
    status, _name, detail = _gate(conn)
    assert status == verify.PASS and "given the year" in detail
    # a re-ingest puts the refused number back
    conn.execute("UPDATE entries SET regnal_year = 10,"
                 " regnal_year_from_date = NULL WHERE slug = 'a'")
    assert _gate(conn)[0] == verify.FAIL
    # another pass's value, which no ledger records
    conn.execute("UPDATE entries SET regnal_year = 12 WHERE slug = 'a'")
    assert _gate(conn)[0] == verify.WARN


def test_the_between_ledger_is_no_later_ledger_of_the_whole_corpus():
    # held_elsewhere reads refile.LATER_LEDGERS: with the between pass's own
    # ledger in it, the between pass would refuse every row it wrote
    assert regnalbetween.LEDGER not in refile.LATER_LEDGERS
    assert rr.LEDGER not in refile.LATER_LEDGERS
    assert rr.later_ledgers()[-1] == regnalbetween.LEDGER


def test_the_command_refuses_two_modes_and_a_revert_with_no_ledger(tmp_path):
    db = str(tmp_path / "c.db")
    _corpus(tmp_path, [dict(slug="a", regnal=10)]).close()
    assert rr.main([db, "--apply", "--revert"]) == 2
    assert rr.main([db, "--revert", "--ledger", str(tmp_path / "no.csv")]) == 2
    assert rr.main([db, "--texts", str(tmp_path / "none")]) == 2


# Each volume named, with the text its rows were read in (2026-12-12: the
# acquire manifests' SHA-256, and the copies the measurements parsed)
NAMED = {
    "close/ia_rotuli-litterarum-clausarum-vol-2": (
        "rotuli-litterarum-clausarum-vol-2", "close_rolls_latin_edition",
        "84084cf1b2a7fd132b01daa66f66073bcafc42fdcba1f1ffef17a398d8d4e8ef"),
    "fine/ia_india.history.resource.90772": (
        "india.history.resource.90772",
        "excerpta_e_rotulis_finium_record_commission",
        "9bcad8d52cfcf06a031253121ca60aeea9638f4fce554c2ee49a16d5f8581422"),
    "fine/ia_india.history.resource.90774": (
        "india.history.resource.90774",
        "excerpta_e_rotulis_finium_record_commission",
        "b7418bc8deed905ed84c2c8ebfa4acc88788fec52d6402cbdb7213f9d7411aa4"),
    "fine/ia_india.history.resource.90775": (
        "india.history.resource.90775",
        "rotuli_de_oblatis_et_finibus_record_commission",
        "cedbbb221d4998ca770b49f1942d677fbf36af038a666bf185e8cf6de93a84b9"),
    "close/ia_rotuli-litterarum-clausarum-vol-1": (
        "rotuli-litterarum-clausarum-vol-1", "close_rolls_latin_edition",
        "fb9c7f3f659de05510d70815890532b13da06b56dde653dd442ec2141b170fdf"),
    "charter/ia_rotulichartarumi00grea": (
        "rotulichartarumi00grea", "rotuli_chartarum_record_commission",
        "641fe122fc2c4e6cd50352f06989c37c12987819dc203650d5bb6f14e6b24202"),
}


def test_the_volumes_named_are_the_ones_read_and_measured():
    """Named only once read: RLC II (2026-12-12, run 36), then both Excerpta
    volumes and Rotuli de Oblatis, whose refused rows' own clauses name no
    year (2026-12-12), then RLC I (run 39: 335 carried and cleared, 31 stated
    in their own clause and left), then Rotuli Chartarum (2026-12-15: 17
    carried and cleared, `-01241`'s own clause read on its scan and kept)."""
    assert rr.VOLUMES == NAMED


def test_the_wanting_rolls_volumes_are_read_in_the_same_text():
    """Two of them are `etl.wantingrolls`' volumes, which re-dated their
    rows from the same text: one copy, one SHA-256, so the two passes can
    never read two readings of one book."""
    for code, spec in wantingrolls.VOLUMES.items():
        assert rr.VOLUMES[code] == spec


def test_a_refusal_whose_parse_keeps_no_number_is_not_judged(tmp_path):
    """A parser fixed to keep no refused number says nothing of the corpus's:
    after a revert, an apply must keep the ledger row, not withdraw it under
    a note saying the refusal is gone (the review of 2026-12-12)."""
    conn = _corpus(tmp_path, [dict(slug="a", regnal=10)])
    ledger = str(tmp_path / "l.csv")
    rr.apply(conn, _survey(tmp_path, conn, [REFUSED]), ledger)
    rr.revert(conn, ledger)
    got = _survey(tmp_path, conn, [(None, rr.REFUSED)])
    assert got["classes"][rr.NOT_JUDGED] == 1 and got["unread"] == ["a"]
    assert got["cells"] == [] and got["slugs"] == [] and got["left"] == []
    rr.apply(conn, got, ledger)
    with open(ledger, newline="", encoding="utf-8") as f:
        assert [r["status"] for r in csv.DictReader(f)] != ["withdrawn"]
    assert _year(conn, "a")[0] == 10


def _ledger_row(slug, new):
    return dict(refile._row("entries", 1, slug, "regnal_year", None, new,
                            "another pass"), status="acted",
                proposed_by="etl.another")


def test_a_number_another_pass_wrote_is_left(tmp_path, _no_real_ledgers):
    conn = _corpus(tmp_path, [dict(slug="a", regnal=10),
                              dict(slug="b", regnal=10),
                              dict(slug="c", regnal=10)])
    refile.save_day_ledger([_ledger_row("a", 10), _ledger_row("b", 11),
                            dict(_ledger_row("c", 10), status="withdrawn")],
                           str(_no_real_ledgers / "another.csv"))
    got = _survey(tmp_path, conn, [REFUSED, REFUSED, REFUSED])
    # a ledger wrote a's 10: that pass's year; b's ledger wrote another
    # value (a pass that wrote over a cleared cell, then reverted); c's row
    # was withdrawn, never written
    assert got["left"] == [(rr.HELD, "a")] and got["slugs"] == ["b", "c"]
    assert rr.held_in_ledgers(root=str(_no_real_ledgers)) == {
        "a": {"10"}, "b": {"11"}}
    # this pass's own ledger is never another pass's
    own = str(_no_real_ledgers / "own.csv")
    refile.save_day_ledger([_ledger_row("b", 10)], own)
    assert rr.held_in_ledgers(own=own, root=str(_no_real_ledgers))["b"] == {
        "11"}


def test_the_command_saves_the_ledger_then_writes(tmp_path, monkeypatch):
    db = str(tmp_path / "c.db")
    _corpus(tmp_path, [dict(slug="a", regnal=10)]).close()
    texts = _texts(tmp_path)
    monkeypatch.setattr(rr, "VOLUMES", VOLS)
    monkeypatch.setattr(rr.parse_diplomatic, "parse_text",
                        _parse([REFUSED]))
    ledger = str(tmp_path / "l.csv")
    args = [db, "--texts", texts, "--ledger", ledger]
    assert rr.main(args + ["--write-ledger", "--apply"]) == 2
    assert rr.main(args + ["--write-ledger"]) == 0
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT regnal_year FROM entries").fetchone()[0] == 10
    with open(ledger, newline="", encoding="utf-8") as f:
        assert [r["status"] for r in csv.DictReader(f)] == ["proposed"]
    assert rr.main(args + ["--apply"]) == 0
    assert conn.execute("SELECT regnal_year FROM entries").fetchone()[0] is None
    with open(ledger, newline="", encoding="utf-8") as f:
        assert [r["status"] for r in csv.DictReader(f)] == ["acted"]
    assert rr.main([db, "--revert", "--ledger", ledger]) == 0
    assert conn.execute("SELECT regnal_year FROM entries").fetchone()[0] == 10


def test_the_command_says_why_nothing_was_judged(tmp_path, monkeypatch,
                                                 capsys):
    db = str(tmp_path / "c.db")
    _corpus(tmp_path, [dict(slug="a", regnal=10)]).close()
    monkeypatch.setattr(rr, "VOLUMES", VOLS)
    monkeypatch.setattr(rr.parse_diplomatic, "parse_text",
                        _parse([REFUSED, REFUSED]))
    assert rr.main([db, "--texts", _texts(tmp_path)]) == 2
    assert "number of rows" in capsys.readouterr().err
    monkeypatch.setattr(rr, "VOLUMES", {"close/ia_other": VOLS[CODE]})
    assert rr.main([db, "--texts", _texts(tmp_path)]) == 2
    assert "no row of a named volume" in capsys.readouterr().err


def _seen(regnal, roll=False):
    return {"held": "", "leaf": "1", "prints": "anno &c. ijo.", "day": 28,
            "month": 11, "regnal": regnal, "roll": roll}


def test_a_number_its_own_clause_prints_on_its_scan_is_kept(tmp_path):
    """2026-12-15: the Chartarum's `-01241` holds 2, refused by its page
    heads (the roll of 7 John), and its own clause on its scan prints "anno
    &c. ijo." (confirmed in john_days_seen.csv): an act of 2 John enrolled
    on a later roll, its year the owner's call. A reading of the roll's year,
    of another number, or none at all leaves the number to be cleared."""
    rows = [dict(slug="a", regnal=2), dict(slug="b", regnal=2),
            dict(slug="c", regnal=2), dict(slug="d", regnal=2)]
    conn = _corpus(tmp_path, rows)
    seen = {"a": _seen(2), "b": _seen(2, roll=True), "c": _seen(7)}
    got = rr.survey(conn, _texts(tmp_path), VOLS,
                    parse=_parse([(2, rr.REFUSED)] * 4), readings=seen)
    assert got["left"] == [(rr.SEEN_OWN, "a")]
    assert got["slugs"] == ["b", "c", "d"]
    assert sorted(c["slug"] for c in got["cells"]) == ["b", "c", "d"]
    plain = rr.survey(conn, _texts(tmp_path), VOLS,
                      parse=_parse([(2, rr.REFUSED)] * 4), readings={})
    assert plain["slugs"] == ["a", "b", "c", "d"]


def test_the_readings_are_read_from_the_folder_the_pass_reads(
        tmp_path, _no_real_ledgers):
    """`seen_readings` reads john_days_seen.csv under `AALT` (here the
    test's own folder): none there, no reading; a confirmed row, read."""
    assert rr.seen_readings() == {}
    with open(_no_real_ledgers / "john_days_seen.csv", "w", newline="",
              encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["slug", "held", "leaf", "prints", "tesseract", "day",
                    "month", "regnal_year", "number", "status",
                    "decided_by", "note"])
        w.writerow(["a", "", "218", "anno &c. ijo.", "", "28", "11", "2",
                    "clause", "confirmed", "x", ""])
        w.writerow(["b", "", "218", "xix. die Sept.", "", "19", "9", "7",
                    "roll", "proposed", "x", ""])
    got = rr.seen_readings()
    assert set(got) == {"a"} and got["a"]["regnal"] == 2
    assert not got["a"]["roll"]


def test_a_clause_its_scan_reads_as_its_rolls_year_is_written(tmp_path):
    """2026-12-15: the Chartarum's `-01402` held a carried 1, refused by its
    page heads, and its own clause on its scan prints "anno r. dni Reg'
    xiiijmo" (confirmed in john_days_seen.csv), the year its roll's heading
    names (14 John). Two witnesses, the clerk's clause and the editors'
    heading, name one year: that year is written, unmarked, not cleared.
    A clause naming another year than its roll's (an earlier act enrolled
    later, Blocked 17), a reading of the roll's year alone, or no roll
    heading leaves the number to be cleared."""
    rows = [dict(slug=s, regnal=1) for s in "abcd"]
    conn = _corpus(tmp_path, rows)
    seen = {"a": _seen(14), "b": _seen(13), "c": _seen(14, roll=True),
            "d": _seen(14)}
    rolls = {"a": 14, "b": 14, "c": 14}
    parse = _parse([(1, rr.REFUSED)] * 4)
    got = rr.survey(conn, _texts(tmp_path), VOLS, parse=parse,
                    readings=seen, rolls=rolls)
    assert [(c["slug"], c["column"], c["old"], c["new"])
            for c in got["cells"]] == [("a", "regnal_year", "1", "14"),
                                       ("b", "regnal_year", "1", ""),
                                       ("c", "regnal_year", "1", ""),
                                       ("d", "regnal_year", "1", "")]
    assert got["classes"] == {rr.SEEN_CLAUSE: 1, rr.CLEARED: 3}
    assert got["slugs"] == ["a", "b", "c", "d"]
    assert _seen(14)["prints"] in got["cells"][0]["why"]   # what was read
    assert "its roll's heading" in got["cells"][0]["why"]
    ledger = str(tmp_path / "l.csv")
    assert rr.apply(conn, got, ledger) == 4
    assert tuple(_year(conn, "a")) == (14, None, None)
    assert tuple(_year(conn, "b")) == (None, None, None)
    # asked again: the written year is done, nothing more to write
    again = rr.survey(conn, _texts(tmp_path), VOLS, parse=parse,
                      readings=seen, rolls=rolls)
    assert again["cells"] == []
    assert again["classes"] == {rr.SEEN_CLAUSE: 1, rr.CLEARED: 3}
    assert rr.apply(conn, again, ledger) == 0
    # without the reading, the same row is the parser's number, cleared
    plain = rr.survey(conn, _texts(tmp_path), VOLS, parse=parse,
                      readings={}, rolls=rolls)
    assert plain["classes"][rr.OTHER] == 1
    n, left = rr.revert(conn, ledger)
    assert n == 4 and left == []
    assert tuple(_year(conn, "a")) == (1, None, None)


def test_a_seen_clause_on_a_dated_or_marked_row_is_left(tmp_path):
    """The rule reads only an undated row with no mark: a row another pass
    dated or marked keeps what it holds."""
    rows = [dict(slug="a", regnal=1, date="1212-05-27"),
            dict(slug="b", regnal=1, mark=2)]
    conn = _corpus(tmp_path, rows)
    got = rr.survey(conn, _texts(tmp_path), VOLS,
                    parse=_parse([(1, rr.REFUSED)] * 2),
                    readings={"a": _seen(14), "b": _seen(14)},
                    rolls={"a": 14, "b": 14})
    assert got["cells"] == []
    assert got["left"] == [(rr.DATED, "a"), (rr.MARKED, "b")]


def test_the_roll_years_are_read_from_the_chartarum_headings(tmp_path):
    """`roll_years` asks `etl.rollheadingyears` for the heading governing
    each row of its volume; a corpus holding none of that volume, none."""
    conn = _corpus(tmp_path, [dict(slug="a", regnal=1)])
    assert rr.roll_years(conn) == {}


def test_a_year_another_pass_wrote_is_that_passs_not_this_ones(tmp_path):
    """The Chartarum's `-01230` and `-01392` hold the year their scans print,
    written by GAP 1's `etl.regnalturnover --ascension`: this pass leaves
    them as it found them ("another regnal year than the one refused"),
    rather than counting another pass's write among its own."""
    conn = _corpus(tmp_path, [dict(slug="a", regnal=14)])
    got = rr.survey(conn, _texts(tmp_path), VOLS,
                    parse=_parse([(1, rr.REFUSED)]), readings={"a": _seen(14)},
                    rolls={"a": 14}, held={"a": {"14"}})
    assert got["cells"] == [] and got["left"] == [(rr.OTHER, "a")]
    mine = rr.survey(conn, _texts(tmp_path), VOLS,
                     parse=_parse([(1, rr.REFUSED)]), readings={"a": _seen(14)},
                     rolls={"a": 14}, held={})
    assert mine["cells"] == [] and mine["classes"] == {rr.SEEN_CLAUSE: 1}
