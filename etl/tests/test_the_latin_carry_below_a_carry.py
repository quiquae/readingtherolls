"""A Latin writ whose own clause reads "Teste ut supra" directly below a writ
this pass already dated as a carry is dated as that carry (depth two): run
35's report, the default since run 36 (2026-12-01), the survey reading the
carries from the ledger the pass writes.

The same second reading of the page must hold the two in that order with
nothing between them, and the carry above must still copy its own writ
above, which is dated by its own clause: a carry of a carry is no witness
yet (depth three), so a write of depth two proposes nothing again."""
import csv
import sqlite3

from etl import latinday
from etl.tests.test_the_latin_carry import ABOVE, BELOW, BETWEEN, _stream
from etl.tests.test_the_latin_day_spelled_as_a_word import (_corpus, _dated,
                                                             _undated)

LOWER = ("De quercubus. Mandatum est custodi foreste de Essexa quod habere"
         " faciat Radulfo filio Nicholai sex quercus ad edificia sua."
         " Teste ut supra.")
LOWEST = ("Pro priore de Bermundeseye. Mandatum est vicecomiti Surreie quod"
          " permittat priorem habere mercatum suum apud Bermundeseye sicut"
          " habere consuevit. Teste ut supra.")


def _rows(*below):
    """dated-1, the writ above dated by its own clause (dated-2), the
    undated writs `below` in order, and a dated writ after them."""
    above = _dated(2, 2, "1217-03-07")
    above = above[:4] + (ABOVE + " 1 HENRY III. 1217.",) + above[5:]
    rows = [_dated(1, 1, "1217-03-05"), above]
    for i, text in enumerate(below, start=3):
        rows.append(_undated(i, i, text))
    n = 3 + len(below)
    return rows + [_dated(n, n, "1217-03-11")]


def _survey(conn, stream, monkeypatch, **kw):
    monkeypatch.setattr(latinday, "page_stream", lambda ident, cache: stream)
    return latinday.survey(conn, printed={}, cache="/nowhere", **kw)


def _carried_once(tmp_path, monkeypatch, *below, stream=None):
    """The corpus with the first writ below dated as a carry, by the pass
    and its ledger: what run 33 wrote."""
    stream = stream or _stream(ABOVE, BELOW, *below)
    conn = _corpus(tmp_path / "c.db", _rows(BELOW, *below))
    ledger = str(tmp_path / "ledger.csv")
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert got["slugs"] == ["undated-3"]
    assert latinday.apply(conn, got["cells"], ledger) == 4
    return conn, ledger


def test_ut_supra_below_a_carry_is_dated_as_it_by_default(
        tmp_path, monkeypatch):
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    stream = _stream(ABOVE, BELOW, LOWER)
    # asked of writs dated by their own clauses only, a carry is no witness
    got = _survey(conn, stream, monkeypatch, carries={}, twin_scan=False)
    assert got["slugs"] == []
    assert got["classes"][latinday.CARRY_ABOVE] == 1
    carries = latinday.carries_below(conn, ledger)
    assert carries == {"undated-3": "dated-2"}
    # by default the survey reads the carries from the ledger it writes
    got = _survey(conn, stream, monkeypatch, ledger=ledger)
    assert got["slugs"] == ["undated-4"]
    assert _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)["cells"] \
        == got["cells"]
    assert got["classes"][latinday.CARRIED_BELOW_A_CARRY] == 1
    new = {c["column"]: c["new"] for c in got["cells"]}
    assert new == {"entry_date": "1217-03-07", "year": "1217", "month": "3",
                   "date_confidence": "inferred"}
    why = got["cells"][0]["why"]
    # the gate reads it as a carry of the writ directly above it
    assert latinday.carried_from(why) == "undated-3"
    assert "as a carry of dated-2" in why


def test_a_writ_between_the_carry_and_the_writ_below_refuses_it(
        tmp_path, monkeypatch):
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    got = _survey(conn, _stream(ABOVE, BELOW, BETWEEN, LOWER), monkeypatch,
                  carries=latinday.carries_below(conn, ledger), ledger=ledger)
    assert got["slugs"] == []
    assert got["left"]["undated-4"] == latinday.CARRY_BETWEEN


def test_a_carry_no_longer_held_or_copying_is_no_witness(
        tmp_path, monkeypatch):
    stream = _stream(ABOVE, BELOW, LOWER)
    # its writ above moved: the carry is loose
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    conn.execute("UPDATE entries SET entry_date = '1217-03-08' WHERE id = 2")
    assert latinday.carries_below(conn, ledger) == {}
    got = _survey(conn, stream, monkeypatch,
                  carries=latinday.carries_below(conn, ledger), ledger=ledger)
    assert got["slugs"] == []
    # refused by the default too; named so without the other scan (the
    # default names a carry past a report's depth the parser's: TODO.md)
    got = _survey(conn, stream, monkeypatch, twin_scan=False,
                  carries=latinday.carries_below(conn, ledger), ledger=ledger)
    assert got["slugs"] == []
    assert got["classes"][latinday.CARRY_ABOVE] == 1
    # the carry itself holds another date than the one written
    conn.execute("UPDATE entries SET entry_date = '1217-03-07' WHERE id = 2")
    assert latinday.carries_below(conn, ledger) == {"undated-3": "dated-2"}
    conn.execute("UPDATE entries SET entry_date = '1217-03-09' WHERE id = 3")
    assert latinday.carries_below(conn, ledger) == {}
    # no ledger: nothing written, no carry to date from
    assert latinday.carries_below(conn, str(tmp_path / "none.csv")) == {}


def test_a_carry_whose_writ_above_has_no_date_text_is_no_witness(
        tmp_path, monkeypatch):
    # asked at depth two, a carry of a carry is no witness: after the
    # depth-two write that depth proposes nothing again (depth three, the
    # default since run 39, is test_the_latin_carry_at_depth_three's)
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER, LOWEST)
    stream = _stream(ABOVE, BELOW, LOWER, LOWEST)
    got = _survey(conn, stream, monkeypatch,
                  carries=latinday.carries_below(conn, ledger, depth=2),
                  ledger=ledger)
    assert got["slugs"] == ["undated-4"]
    assert latinday.apply(conn, got["cells"], ledger) == 4
    carries = latinday.carries_below(conn, ledger, depth=2)
    assert carries == {"undated-3": "dated-2"}
    again = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger)
    assert again["slugs"] == []
    # refused by the default too; named so without the other scan (the
    # default names a carry past a report's depth the parser's: TODO.md)
    again = _survey(conn, stream, monkeypatch, carries=carries, ledger=ledger,
                    twin_scan=False)
    assert again["slugs"] == []
    assert again["classes"][latinday.CARRY_ABOVE] == 1


def test_the_gate_asks_a_carry_of_a_carry_too(tmp_path, monkeypatch):
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    got = _survey(conn, _stream(ABOVE, BELOW, LOWER), monkeypatch,
                  carries=latinday.carries_below(conn, ledger), ledger=ledger)
    latinday.apply(conn, got["cells"], ledger)
    assert latinday.carries_held(conn, ledger) == {
        "carries": 2, "loose": [], "not_held": [], "absent": 0}
    # the carry above put back: the carry below it copies a date nothing
    # gives now
    conn.execute("UPDATE entries SET entry_date = NULL,"
                 " date_confidence = 'uncertain' WHERE id = 3")
    held = latinday.carries_held(conn, ledger)
    assert held["loose"] == [("undated-4", "undated-3", "1217-03-07", None,
                              "uncertain")]


def test_the_report_dates_below_a_carry_its_ledger_holds_and_writes_nothing(
        tmp_path, monkeypatch, capsys):
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    conn.close()
    db = str(tmp_path / "c.db")
    monkeypatch.setattr(latinday, "spans_by_volume_code", lambda codes: {})
    monkeypatch.setattr(latinday, "page_stream",
                        lambda ident, cache: _stream(ABOVE, BELOW, LOWER))
    assert latinday.main([db, "--cache", "/nowhere", "--ledger", ledger]) == 0
    out = capsys.readouterr().out
    assert "would date 1 entries" in out
    assert "1 carries a writ below may be dated from" in out
    # a ledger that holds no carry gives the writ below nothing to copy
    # (the pass's own ledger, here the one that wrote the carry, is asked
    # too: a ledger naming none of its carries must not walk them as the
    # parser's, run 60's review)
    monkeypatch.setattr(latinday, "LEDGER", ledger)
    assert latinday.main([db, "--cache", "/nowhere", "--ledger",
                          str(tmp_path / "none.csv")]) == 0
    out = capsys.readouterr().out
    assert "would date 0 entries" in out
    assert "0 carries a writ below may be dated from" in out
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT entry_date FROM entries WHERE id = 4"
                         ).fetchone()[0] is None


def _ledger_status(ledger, slug, status):
    with open(ledger, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        if r["slug"] == slug:
            r["status"] = status
    with open(ledger, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def test_a_withdrawn_or_rejected_carry_is_no_witness(tmp_path, monkeypatch):
    # the corpus still holds its date, but the ledger says a person refused
    # it or a put-back withdrew it: a refusal acts at any status (decision
    # 5), so it makes no write below it possible (the run 35 review)
    for status in ("withdrawn", "rejected"):
        sub = tmp_path / status
        sub.mkdir()
        conn, ledger = _carried_once(sub, monkeypatch, LOWER)
        assert latinday.carries_below(conn, ledger) == {"undated-3": "dated-2"}
        _ledger_status(ledger, "undated-3", status)
        assert latinday.carries_below(conn, ledger) == {}, status


def test_a_carry_whose_writ_above_is_no_longer_above_it_is_no_witness(
        tmp_path, monkeypatch):
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    conn.execute("UPDATE entries SET entry_order = 9 WHERE slug = 'dated-2'")
    assert latinday.carries_below(conn, ledger) == {}


def test_a_carry_above_in_doubt_is_no_witness(tmp_path, monkeypatch):
    # marked uncertain after it was written (etl.sequence marks so)
    conn, ledger = _carried_once(tmp_path, monkeypatch, LOWER)
    conn.execute("UPDATE entries SET date_confidence = 'uncertain'"
                 " WHERE slug = 'undated-3'")
    got = _survey(conn, _stream(ABOVE, BELOW, LOWER), monkeypatch,
                  carries=latinday.carries_below(conn, ledger), ledger=ledger)
    assert got["slugs"] == []
    assert got["classes"][latinday.CARRY_ABOVE] == 1


def test_every_guard_of_a_carry_is_asked_at_depth_two(tmp_path, monkeypatch):
    stream = _stream(ABOVE, BELOW, LOWER)
    cases = (
        # another regnal year than the carry above's
        ("UPDATE entries SET regnal_year = 2 WHERE slug = 'undated-4'",
         latinday.CARRY_REGNAL),
        # the writs either side dated by their own clauses no longer frame it
        ("UPDATE entries SET entry_date = '1217-06-11' WHERE slug = 'dated-5'",
         latinday.FAR),
        # the running heads name another year
        ("UPDATE entries SET entry_text = replace(entry_text,"
         " '1 HENRY III. 1217.', '9 HENRY III. 1225.')", latinday.HEADS))
    for i, (sql, cls) in enumerate(cases):
        sub = tmp_path / str(i)
        sub.mkdir()
        conn, ledger = _carried_once(sub, monkeypatch, LOWER)
        conn.execute(sql)
        got = _survey(conn, stream, monkeypatch,
                      carries=latinday.carries_below(conn, ledger), ledger=ledger)
        assert got["slugs"] == [], cls
        assert got["left"]["undated-4"] == cls
    # no second reading of its page: left, and named unseen
    sub = tmp_path / "unseen"
    sub.mkdir()
    conn, ledger = _carried_once(sub, monkeypatch, LOWER)
    got = _survey(conn, None, monkeypatch,
                  carries=latinday.carries_below(conn, ledger))
    assert got["left"]["undated-4"] == latinday.CARRY_UNSEEN
    assert got["unseen"] == ["undated-4"]
