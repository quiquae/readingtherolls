"""etl.membranes: the membrane a Latin writ is given, and every refusal.

Synthetic pages and words: the corpus measurement is in
docs/review/2026-10-27-the-missing-membranes.md."""
from etl import membranes as M


def _note(n, at, d=False, line_words=8):
    return {"n": n, "d": d, "at": at, "line_words": line_words,
            "leaf": 1, "read": f"[m. {n}{'d' if d else ''}.]"}


def test_a_stretch_is_closed_by_the_same_membrane_or_the_next_one_down():
    assert M.follows((18, False), (17, False))
    assert M.follows((18, False), (18, False))        # printed again
    assert M.follows((18, True), (17, True))
    assert not M.follows((18, False), (16, False))    # 17 was not read
    assert not M.follows((18, False), (13, False))    # 18 read as 13
    assert not M.follows((1, False), (18, True))      # a new side
    assert not M.follows((17, False), (18, False))


def test_a_writ_takes_the_note_in_force_where_it_begins():
    notes = [_note(18, 100), _note(17, 200), _note(16, 300)]
    got = M.assign([150, 199, 200, 250], notes)
    assert [g[0] for g in got] == ["18", "18", "17", "17"]


def test_nothing_before_the_first_note_and_nothing_after_the_last():
    notes = [_note(18, 100), _note(17, 200)]
    got = M.assign([50, 250], notes)
    assert got[0][:2] == (None, M.REFUSED_BEFORE)
    assert got[1][:2] == (None, M.REFUSED_UNCLOSED)    # 17 is never closed


def test_a_skipped_membrane_leaves_the_stretch_before_it_unjudged():
    notes = [_note(18, 100), _note(16, 200), _note(15, 300)]
    got = M.assign([150, 250], notes)
    assert got[0][:2] == (None, M.REFUSED_UNCLOSED)
    assert got[1][0] == "16"


def test_a_note_read_but_not_placed_closes_nothing():
    """The stretch ends at the next note READ. Closing it at the next note
    PLACED would give a writ past an unplaced [m. 17.] the membrane 18."""
    notes = [_note(18, 100), _note(17, None), _note(17, 300), _note(16, 400)]
    got = M.assign([150, 250, 350], notes)
    assert got[0][:2] == (None, M.REFUSED_UNCLOSED)
    assert got[1][:2] == (None, M.REFUSED_UNCLOSED)
    assert got[2][0] == "17"


def test_a_writ_beginning_inside_the_line_of_the_note_is_refused():
    notes = [_note(18, 100, line_words=8), _note(17, 200, line_words=8),
             _note(16, 300)]
    got = M.assign([200, 203, 208], notes)
    assert got[0][0] == "17"                           # at the line's start
    assert got[1][:2] == (None, M.REFUSED_ON_LINE)
    assert got[2][0] == "17"


def test_the_dorse_is_its_own_label():
    notes = [_note(18, 100, d=True), _note(17, 200, d=True)]
    assert M.assign([150], notes)[0][0] == "18d"


def _line(top, *words, left=200):
    return [(left + 60 * i, w, 95.0, top, 40) for i, w in enumerate(words)]


def test_notes_are_read_in_the_margin_and_not_inside_the_text():
    body = ("Pro Ricardo de Grey et Bartholomeo de Waudevill'.—Rex"
            " perdonavit").split()
    lines = [_line(100, "32", "HENRY", "III.", "47"),
             _line(300, "[m.", "18.]", *body),
             _line(360, "Ricardo", "de", "Grey", "transgressionem", "m.", "9.]"),
             _line(420, "[m.", "17d.]")]
    notes = M.notes_on([(lines, None, 11)])
    assert [(n["n"], n["d"]) for n in notes] == [(18, False), (17, True)]
    words, _lines = M.printed_order([(lines, None, 11)])
    assert notes[0]["how"] == "its own line"
    assert words[notes[0]["p"]:notes[0]["p"] + 8] == [
        "pro", "ricardo", "de", "grey", "et", "bartholomeo", "de", "waudevill"]
    assert notes[0]["line_words"] == 10
    assert notes[1]["p"] is None          # nothing printed level with it


def test_a_note_alone_in_the_margin_is_at_the_line_level_with_it():
    """Tesseract reads `[m. 18.]` as a line of its own; the change is at the
    body line printed level with it, and never the line below (the first
    placement's fallback, a line late: `-00046` of vol. 2)."""
    lines = [_line(300, "Rex", "vicecomiti", "Ebor", "salutem", left=300),
             _line(305, "[m.", "18.]", left=40),
             _line(360, "Mandatum", "est", "vicecomiti", "Essex", left=300)]
    words, at = M.printed_order([(lines, None, 4)])
    (note,) = M.notes_on([(lines, None, 4)])
    assert note["how"] == "the line level with it"
    assert words[note["p"]] == "rex" and note["line_words"] == 4
    lines[0] = _line(200, "Rex", "vicecomiti", "Ebor", "salutem", left=300)
    (note,) = M.notes_on([(lines, None, 4)])
    assert note["p"] is None              # no line beside it: not placed


def test_anchors_pair_only_runs_each_side_holds_once():
    """A passage the text holds twice (vol. 6 holds `-02081` to `-02086`
    again as `-02096` to `-02101`) anchors nothing, and a run either side
    repeats is no anchor: so the copy the scan does not hold is not given
    the scan's note."""
    a = "alpha beta gamma delta epsilon zeta".split()
    b = "pro ricardo de grey et bartholomeo".split()
    c = "rex omnibus salutem sciatis quod concessimus".split()
    scan = a + b + c
    text = a + b + b + c
    at_scan, at_text = M.anchors(scan, text)
    assert all(scan[s] == text[t] for s, t in zip(at_scan, at_text))
    assert at_text == sorted(set(at_text))
    # the runs across each junction pair, so where the two copies meet the
    # scan's 1 word between anchors is the text's 7: no writ there is placed
    assert at_text[8:10] == [8, 15]
    assert not any(M.anchored(t, at_text, at_scan) for t in range(9, 15))
    assert M.anchored(20, at_text, at_scan)


def test_a_note_is_placed_where_its_line_begins_in_the_text():
    scan = "alpha beta gamma delta pro ricardo de grey et bartholomeo".split()
    text = "alpha beta gamma delta pro ricardo de grey et bartholomeo".split()
    at_scan, at_text = M.anchors(scan, text)
    note = {"p": 4, "n": 18, "d": False, "line_words": 6}
    M.place([note], at_scan, at_text, starts=[0, 4])
    assert note["at"] == 4


def test_a_note_between_unequal_anchors_takes_the_one_writ_between_them():
    """The scan reads `De tradendis` where the text has `X)e tradendis`, so
    the line's first word may be either of two text words; one writ begins
    there, and a writ begins a paragraph."""
    scan = ("unus duo tres quattuor de tradendis per ballium mandatum est"
            " godefrido de lyston quod si johannes").split()
    text = ("unus duo tres quattuor tradendis per ballium mandatum est"
            " godefrido de lyston quod si johannes").split()
    at_scan, at_text = M.anchors(scan, text)
    note = {"p": 4, "n": 16, "d": False, "line_words": 8}
    M.place([note], at_scan, at_text, starts=[0, 4])
    assert note["at"] == 4
    note = {"p": 4, "n": 16, "d": False, "line_words": 8}
    M.place([note], at_scan, at_text, starts=[0, 3, 4])
    assert note["at"] is None and "more than one" in note["why"]
    note = {"p": 4, "n": 16, "d": False, "line_words": 8}
    M.place([note], at_scan, at_text, starts=[0, 9])
    assert note["at"] == 4                # no writ between: the later word


def test_a_note_where_scan_and_text_differ_is_not_placed():
    scan = ("alpha beta gamma delta " + "one " * 30 +
            "pro ricardo de grey et bartholomeo").split()
    text = ("alpha beta gamma delta " + "two " * 5 +
            "pro ricardo de grey et bartholomeo").split()
    at_scan, at_text = M.anchors(scan, text)
    note = {"p": 20, "n": 18, "d": False, "line_words": 6}
    M.place([note], at_scan, at_text, starts=[0])
    assert note["at"] is None
    assert note["why"] == "its line lies where the scan and the text differ"


def test_a_note_far_from_any_anchor_is_not_placed_however_alike_the_gaps():
    scan = ("alpha beta gamma delta " + "one " * 30 +
            "pro ricardo de grey et bartholomeo").split()
    text = ("alpha beta gamma delta " + "two " * 30 +
            "pro ricardo de grey et bartholomeo").split()
    at_scan, at_text = M.anchors(scan, text)
    note = {"p": 20, "n": 18, "d": False, "line_words": 6}
    M.place([note], at_scan, at_text, starts=[0])
    assert note["at"] is None


def test_a_note_behind_the_one_before_is_not_placed():
    scan = "alpha beta gamma delta epsilon zeta eta theta".split()
    at = list(range(len(scan)))
    a = {"p": 6, "n": 18, "d": False, "line_words": 2}
    b = {"p": 2, "n": 17, "d": False, "line_words": 2}
    M.place([a, b], at, at, starts=[0])
    assert a["at"] == 6 and b["at"] is None


def test_the_text_agrees_where_the_scan_prints_the_note_within_a_page():
    """The text may set a note at the head of its page (`[m. 5d.]`, 52 words
    above where vol. 6 prints it): it agrees, and only a writ beginning
    between the two places is in doubt."""
    notes = [_note(6, 100), _note(5, 152), _note(4, 400)]
    agrees, refutes, doubted, refused = M.witnessed(
        [90, 120, 152, 300], notes, [(100, "6"),
                                                          (100, "5")])
    assert agrees == [(100, "6"), (100, "5")] and refutes == []
    assert doubted == {1} and refused == set()


def test_the_scan_printing_the_note_pages_away_is_no_agreement():
    notes = [_note(6, 100), _note(5, 100 + M.WITNESS_WORDS + 1), _note(4, 2000)]
    agrees, refutes, doubted, refused = M.witnessed(
        [90, 120], notes, [(100, "5")])
    assert agrees == [] and refutes == [(100, "5")]


def test_a_membrane_holding_no_writ_start_is_not_a_refutation():
    """Vol. 6's `[m. 2d.]` is 107 words inside `-00822`, and the next writ
    begins on 16: the next writ is not the note's, and the scan agrees."""
    notes = [_note(3, 0, d=True), _note(2, 893, d=True), _note(16, 1000)]
    agrees, refutes, doubted, refused = M.witnessed(
        [0, 850, 1000], notes, [(893, "2d"), (1000, "16")])
    assert refutes == [] and doubted == set() and refused == set()


def test_a_note_the_scan_does_not_place_refuses_the_stretches_either_side():
    """The text of vol. 4 prints `[m. 6.]` where the scan reads `[m. 5.]`:
    one of them misread the figure, so the stretch it opens and the one
    before it are in doubt, and nothing else."""
    notes = [_note(8, 0), _note(7, 100), _note(5, 200), _note(4, 300),
             _note(3, 400)]
    agrees, refutes, doubted, refused = M.witnessed(
        [0, 100, 250, 350], notes, [(200, "6")])
    assert refutes == [(200, "6")] and agrees == []
    assert refused == {id(notes[2]), id(notes[3])}


def test_a_note_needs_a_bracket():
    """An unbracketed `m. 9.` opening a line is text (the foot of leaf 76 of
    closerollsofreig02grea), not the margin's note."""
    lines = [_line(300, "m.", "9.", "Pro", "Ricardo", "de", "Grey", "et",
                   "Bartholomeo", "de", "Waudevill")]
    assert M.notes_on([(lines, None, 76)]) == []


# -- the write, the revert and the gate (2026-10-27, step 2) ----------------

import collections
import sqlite3

import pytest

from etl import refile, verify


def _corpus(path):
    conn = sqlite3.connect(str(path))
    conn.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, entry_order INTEGER, entry_text TEXT,"
        " membrane TEXT);"
        "INSERT INTO volumes VALUES (1, 'close/ia_closerollsofreig02grea'),"
        " (2, 'close/ia_closerollsofreig04grea');")
    conn.executemany(
        "INSERT INTO entries VALUES (?, ?, ?, ?, 'Rex', NULL)",
        [(10, "close-ia_closerollsofreig02grea-00001", 1, 1),
         (11, "close-ia_closerollsofreig02grea-00002", 1, 2),
         (12, "close-ia_closerollsofreig02grea-00003", 1, 3),
         (20, "close-ia_closerollsofreig04grea-00001", 2, 1)])
    conn.commit()
    return conn


def _cells(*pairs):
    out = []
    for eid, slug, label in pairs:
        c = refile._row("entries", eid, slug, "membrane", None, label,
                        f"leaf 10 prints '[m. {label}.]' beside it")
        c["proposed_by"] = M.PROPOSER
        out.append(c)
    return out


A = (10, "close-ia_closerollsofreig02grea-00001", "19")
B = (11, "close-ia_closerollsofreig02grea-00002", "19")
C = (20, "close-ia_closerollsofreig04grea-00001", "6d")


@pytest.fixture(autouse=True)
def _no_later_ledgers(monkeypatch):
    # the tracked ledgers of later passes are not this fixture's to read
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())


def _membranes(conn):
    return dict(conn.execute("SELECT slug, membrane FROM entries"))


def test_apply_writes_every_original_first_and_again_writes_nothing(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    assert M.apply(conn, _cells(A, B, C), path=ledger) == 3
    got = _membranes(conn)
    assert got[A[1]] == "19" and got[B[1]] == "19" and got[C[1]] == "6d"
    assert got["close-ia_closerollsofreig02grea-00003"] is None
    rows = refile.read_day_ledger(ledger)
    assert {r["status"] for r in rows} == {"acted"}
    assert {r["old"] for r in rows} == {""}
    before = open(ledger, encoding="utf-8").read()
    # a second run proposes nothing: every writ now holds a membrane
    assert M.apply(conn, [], path=ledger) == 0
    assert open(ledger, encoding="utf-8").read() == before


def test_revert_puts_back_null_and_not_an_empty_string(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    M.apply(conn, _cells(A, B, C), path=ledger)
    n, left = M.revert(conn, ledger)
    assert (n, left) == (3, [])
    assert conn.execute("SELECT COUNT(*) FROM entries WHERE membrane IS"
                        " NULL").fetchone()[0] == 4
    assert {r["status"] for r in refile.read_day_ledger(ledger)} == {"proposed"}
    assert M.apply(conn, _cells(A, B, C), path=ledger) == 3   # and back again


def test_revert_leaves_a_membrane_a_later_hand_changed_and_names_it(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    M.apply(conn, _cells(A, B), path=ledger)
    conn.execute("UPDATE entries SET membrane='18' WHERE id=10")
    conn.commit()
    n, left = M.revert(conn, ledger)
    assert n == 1 and len(left) == 1 and A[1] in left[0] and "'18'" in left[0]
    assert _membranes(conn)[A[1]] == "18"


def test_a_volume_the_run_could_not_judge_withdraws_nothing(tmp_path):
    """A run that read no page of vol 4 has not refused its writs. Without
    `keep`, the `proposed` row of vol 4 would be withdrawn under a note
    saying the scan no longer settles it (the reach's fault of 2026-10-03)."""
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    M.apply(conn, _cells(A, C), path=ledger, write=False)
    reps = [{"unjudged": "", "slugs": [A[1], B[1]]},
            {"unjudged": "no page cached", "slugs": [C[1]]}]
    assert M.unjudged_slugs(reps) == frozenset({C[1]})
    M.apply(conn, _cells(A), M.unjudged_slugs(reps), path=ledger)
    status = {r["slug"]: r["status"] for r in refile.read_day_ledger(ledger)}
    assert status == {A[1]: "acted", C[1]: "proposed"}
    # judged, and proposed no more: withdrawn, not deleted
    M.apply(conn, [], frozenset(), path=ledger)
    rows = {r["slug"]: r for r in refile.read_day_ledger(ledger)}
    assert rows[C[1]]["status"] == "withdrawn"
    assert rows[C[1]]["note"] == M.WITHDRAWN
    assert rows[A[1]]["status"] == "acted"


def test_write_ledger_merges_and_never_drops_an_original(tmp_path):
    """`--write-ledger` once saved exactly the proposals over the file. After
    a write the survey proposes nothing (each writ holds a membrane), so that
    save would have emptied the ledger of every original."""
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    M.apply(conn, _cells(A, B), path=ledger)
    assert M.apply(conn, [], path=ledger, write=False) == 0
    rows = refile.read_day_ledger(ledger)
    assert sorted(r["slug"] for r in rows) == sorted([A[1], B[1]])
    assert {r["status"] for r in rows} == {"acted"}
    assert M.revert(conn, ledger)[0] == 2


def test_another_passs_ledger_is_refused_both_ways(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    foreign = _cells(A)
    foreign[0]["proposed_by"] = "etl.collapsedday"
    refile.save_day_ledger(foreign, ledger)
    with pytest.raises(RuntimeError, match="not etl.membranes"):
        M.apply(conn, _cells(B), path=ledger)
    with pytest.raises(RuntimeError, match="not etl.membranes"):
        M.revert(conn, ledger)
    assert set(_membranes(conn).values()) == {None}


def _verdict(conn):
    ck = verify.Checks()
    verify.check_every_membrane_the_scan_prints_is_still_held(conn, ck)
    (status, _name, detail), = ck.results
    return status, detail


def test_the_gate_passes_held_warns_on_a_third_value_fails_on_none(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    monkeypatch.setattr(M, "LEDGER", ledger)
    assert _verdict(conn)[0] == verify.PASS            # no ledger: nothing
    M.apply(conn, _cells(A, B, C), path=ledger)
    status, detail = _verdict(conn)
    assert status == verify.PASS and "all 3 writs" in detail
    conn.execute("UPDATE entries SET membrane='7' WHERE id=11")
    status, detail = _verdict(conn)
    assert status == verify.WARN and B[1] in detail
    # a re-ingest: the writs come back with no membrane
    conn.execute("UPDATE entries SET membrane=NULL")
    status, detail = _verdict(conn)
    assert status == verify.FAIL
    assert "3 of the 3" in detail and "etl.membranes" in detail
    assert "--apply" in detail


def test_the_gate_counts_apart_a_writ_this_corpus_does_not_hold(
        tmp_path, monkeypatch):
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    monkeypatch.setattr(M, "LEDGER", ledger)
    M.apply(conn, _cells(A, B), path=ledger)
    conn.execute("DELETE FROM entries WHERE id=11")
    status, detail = _verdict(conn)
    assert status == verify.PASS and "all 1 writs" in detail
    assert "1 name rows this corpus does not hold" in detail


def _fake_survey(reports):
    def survey(conn, cache, *a, **k):
        return [dict(r, refused=collections.Counter(), entries=1, notes=1,
                     placed=1) for r in reports]
    return survey



def test_the_command_needs_a_cache_except_to_revert(tmp_path, capsys):
    conn = _corpus(tmp_path / "c.db")
    conn.close()
    db = str(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    assert M.main([db, "--apply", "--ledger", ledger]) == 2
    assert M.main([db, "--write-ledger", "--ledger", ledger]) == 2
    assert M.main([db, "--apply", "--cache", str(tmp_path / "nowhere"),
                   "--ledger", ledger]) == 2
    assert M.main([db, "--revert", "--ledger", ledger]) == 2   # no ledger
    assert not (tmp_path / "m.csv").exists()
    with pytest.raises(SystemExit):
        M.main([db, "--apply", "--revert", "--ledger", ledger])
    with pytest.raises(SystemExit):
        M.main([db, "--apply", "--write-ledger", "--ledger", ledger])


def test_the_command_applies_judged_volumes_and_keeps_the_rest(
        tmp_path, monkeypatch, capsys):
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    M.apply(conn, _cells(C), path=ledger, write=False)   # vol 4 proposed
    conn.close()
    db = str(tmp_path / "c.db")
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(M, "survey", _fake_survey([
        {"volume": "closerollsofreig02grea", "unjudged": "",
         "proposed": _cells(A, B), "slugs": [A[1], B[1]]},
        {"volume": "closerollsofreig04grea", "unjudged": "no page cached",
         "proposed": [], "slugs": [C[1]]}]))
    assert M.main([db, "--cache", str(cache), "--apply", "--ledger",
                   ledger]) == 2                         # not all judged
    out = capsys.readouterr().out
    assert "wrote 2 membranes" in out and "1 entries of an unjudged" in out
    conn = sqlite3.connect(db)
    got = _membranes(conn)
    assert got[A[1]] == "19" and got[B[1]] == "19" and got[C[1]] is None
    status = {r["slug"]: r["status"] for r in refile.read_day_ledger(ledger)}
    assert status == {A[1]: "acted", B[1]: "acted", C[1]: "proposed"}
    conn.close()
    assert M.main([db, "--revert", "--ledger", ledger]) == 0
    assert "put back 2 membranes" in capsys.readouterr().out
    conn = sqlite3.connect(db)
    assert set(_membranes(conn).values()) == {None}


def test_the_ledger_may_name_the_membrane_column():
    assert refile._WRITABLE[("entries", "membrane")] is str


def test_write_ledger_from_the_command_saves_and_writes_no_cell(
        tmp_path, monkeypatch, capsys):
    conn = _corpus(tmp_path / "c.db")
    conn.close()
    db = str(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(M, "survey", _fake_survey([
        {"volume": "closerollsofreig02grea", "unjudged": "",
         "proposed": _cells(A, B), "slugs": [A[1], B[1]]}]))
    assert M.main([db, "--cache", str(cache), "--write-ledger", "--ledger",
                   ledger]) == 0
    assert "the corpus is not written" in capsys.readouterr().out
    assert {r["status"] for r in refile.read_day_ledger(ledger)} == {"proposed"}
    conn = sqlite3.connect(db)
    assert set(_membranes(conn).values()) == {None}


def test_a_volume_with_no_text_is_unjudged_and_names_every_writ(tmp_path):
    conn = _corpus(tmp_path / "c.db")
    rep = M.survey_volume(conn, "closerollsofreig02grea", str(tmp_path),
                          text_dir=str(tmp_path))
    assert rep["unjudged"].startswith("no text at")
    assert rep["proposed"] == []
    assert M.unjudged_slugs([rep]) == frozenset(
        "close-ia_closerollsofreig02grea-0000%d" % i for i in (1, 2, 3))


def test_the_gate_asks_only_what_was_written(tmp_path, monkeypatch):
    """7,087 proposals sat in the tracked ledger on 2026-10-27, and half were
    wrong. A gate counting them FAILed on every corpus with `--apply` as its
    remedy, which would have written them."""
    conn = _corpus(tmp_path / "c.db")
    ledger = str(tmp_path / "m.csv")
    monkeypatch.setattr(M, "LEDGER", ledger)
    M.apply(conn, _cells(A, B, C), path=ledger, write=False)
    status, detail = _verdict(conn)
    assert status == verify.PASS
    assert "no membrane written" in detail and "3 proposed" in detail
    M.apply(conn, [], path=ledger, write=False)        # all withdrawn
    status, detail = _verdict(conn)
    assert status == verify.PASS and "proposed" not in detail


def test_a_writ_opening_with_a_note_prints_its_membrane():
    assert M.printed_in_text("[m. 18.] Pro Ricardo") == "18"
    assert M.printed_in_text(" [m.18d.] Rex") == "18d"
    assert M.printed_in_text("[m. 7 ] De quercubus") == "7"
    assert M.printed_in_text("Pro Ricardo [m. 18.] de Grey") is None
    assert M.printed_in_text(None) is None


_TEXT = ("[m. 18.] Pro Ricardo de Grey et Bartholomeo de Waudevill rex"
         " perdonavit\n{second} Mandatum est vicecomiti Essex quod habere"
         " faciat Johanni terram\n[m. 16.] Rex omnibus salutem sciatis quod"
         " concessimus Willelmo de Ferrariis manerium")


def _one_volume(tmp_path, monkeypatch, second):
    text = _TEXT.format(second=second)
    chunks, at = [], 0
    for part in text.split("\n"):
        chunks.append((at, part))
        at += len(part) + 1
    (tmp_path / "closerollsofreig02grea.txt").write_text(text, "utf-8")
    conn = sqlite3.connect(str(tmp_path / "c.db"))
    conn.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, entry_order INTEGER, entry_text TEXT,"
        " membrane TEXT);"
        "INSERT INTO volumes VALUES (1, 'close/ia_closerollsofreig02grea');")
    conn.executemany("INSERT INTO entries VALUES (?, ?, 1, ?, ?, NULL)",
                     [(10 + i, f"close-ia_closerollsofreig02grea-0000{i}", i,
                       " ".join(ch.split())) for i, (_s, ch) in
                      enumerate(chunks)])
    lines = [_line(100 + 100 * i, *ch.replace(second, "[m. 17.]").split())
             for i, (_s, ch) in enumerate(chunks)]
    monkeypatch.setattr(M.parse_latin, "split_entries", lambda t: chunks)
    monkeypatch.setattr(M.ocr_tesseract, "cached_pages",
                        lambda vol, cache, tops=True: [(lines, None, 9)])
    return M.survey_volume(conn, "closerollsofreig02grea", str(tmp_path),
                           text_dir=str(tmp_path))


def test_a_volume_whose_text_agrees_is_proposed(tmp_path, monkeypatch):
    rep = _one_volume(tmp_path, monkeypatch, "[m. 17.]")
    assert [p["new"] for p in rep["proposed"]] == ["18", "17"]
    assert len(rep["text_agrees"]) == 3 and rep["text_refutes"] == []


def test_a_volume_whose_text_refutes_the_placement_writes_nothing(
        tmp_path, monkeypatch):
    """The scan reads `[m. 17.]` beside the second writ and the text opens it
    with `[m. 12.]`: one of them misread the figure, so the stretches either
    side of the note are refused. The first writ began before the note,
    where both agree the membrane is 18, so it is still proposed (on
    2026-10-27, before the placement was bounded, a whole volume was)."""
    rep = _one_volume(tmp_path, monkeypatch, "[m. 12.]")
    assert [p["new"] for p in rep["proposed"]] == ["18"]
    assert rep["text_refutes"] == [(10, "12")]
    assert rep["refused"][M.REFUSED_BY_TEXT] == 1
    assert sum(rep["refused"].values()) + 1 == rep["entries"]


def test_a_writ_the_scan_and_the_text_cannot_align_is_refused(
        tmp_path, monkeypatch):
    """The second writ's opening the scan reads as other words: it lies in
    the stretch of `[m. 18.]`, and nothing says where it begins, so it is
    refused and its neighbours are not."""
    text = ("[m. 18.] Pro Ricardo de Grey et Bartholomeo de Waudevill rex"
            " perdonavit\nEodem modo mandatum est Hugoni de Nevill custodi"
            " foreste\n[m. 17.] Mandatum est vicecomiti Essex quod habere"
            " faciat Johanni terram\n[m. 16.] Rex omnibus salutem sciatis"
            " quod concessimus Willelmo de Ferrariis manerium")
    chunks, at = [], 0
    for part in text.split("\n"):
        chunks.append((at, part))
        at += len(part) + 1
    (tmp_path / "closerollsofreig02grea.txt").write_text(text, "utf-8")
    conn = sqlite3.connect(str(tmp_path / "c.db"))
    conn.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, entry_order INTEGER, entry_text TEXT,"
        " membrane TEXT);"
        "INSERT INTO volumes VALUES (1, 'close/ia_closerollsofreig02grea');")
    conn.executemany("INSERT INTO entries VALUES (?, ?, 1, ?, ?, NULL)",
                     [(10 + i, f"close-ia_closerollsofreig02grea-0000{i}", i,
                       " ".join(ch.split())) for i, (_s, ch) in
                      enumerate(chunks)])
    read = [ch for _s, ch in chunks]
    read[1] = ("Ecdcm mcdo rnandatnm cst Hngcni dc Ncvill cnstcdi foreste"
               " qnod ita sit")
    lines = [_line(100 + 100 * i, *ch.split()) for i, ch in enumerate(read)]
    monkeypatch.setattr(M.parse_latin, "split_entries", lambda t: chunks)
    monkeypatch.setattr(M.ocr_tesseract, "cached_pages",
                        lambda vol, cache, tops=True: [(lines, None, 9)])
    rep = M.survey_volume(conn, "closerollsofreig02grea", str(tmp_path),
                          text_dir=str(tmp_path))
    assert [(p["slug"][-1], p["new"]) for p in rep["proposed"]] == [
        ("0", "18"), ("2", "17")]
    assert rep["refused"][M.REFUSED_UNALIGNED] == 1


def _survey(tmp_path, monkeypatch, texts, scan):
    """Survey one volume whose chunks are `texts`, the scan reading `scan`:
    a list of lines, each a string of words (one line a printed line)."""
    text = "\n".join(texts)
    chunks, at = [], 0
    for part in texts:
        chunks.append((at, part))
        at += len(part) + 1
    (tmp_path / "closerollsofreig02grea.txt").write_text(text, "utf-8")
    conn = sqlite3.connect(str(tmp_path / "c.db"))
    conn.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " volume_id INTEGER, entry_order INTEGER, entry_text TEXT,"
        " membrane TEXT);"
        "INSERT INTO volumes VALUES (1, 'close/ia_closerollsofreig02grea');")
    conn.executemany("INSERT INTO entries VALUES (?, ?, 1, ?, ?, NULL)",
                     [(10 + i, f"close-ia_closerollsofreig02grea-0000{i}", i,
                       " ".join(ch.split())) for i, (_s, ch) in
                      enumerate(chunks)])
    lines = [_line(100 + 100 * i, *ln.split()) for i, ln in enumerate(scan)]
    monkeypatch.setattr(M.parse_latin, "split_entries", lambda t: chunks)
    monkeypatch.setattr(M.ocr_tesseract, "cached_pages",
                        lambda vol, cache, tops=True: [(lines, None, 9)])
    return M.survey_volume(conn, "closerollsofreig02grea", str(tmp_path),
                           text_dir=str(tmp_path))


_A = "Pro Ricardo de Grey et Bartholomeo de Waudevill rex perdonavit"
_B = "Mandatum est vicecomiti Essex quod habere faciat Johanni terram"
_C = "Rex omnibus salutem sciatis quod concessimus Willelmo de Ferrariis"
_D = "De quercubus datis mandatum est Hugoni de Nevill custodi foreste"


def test_an_entry_a_note_falls_inside_is_refused(tmp_path, monkeypatch):
    """The chunk opens with the act before's warrant, `Per ipsum regem.`, and
    the scan prints `[m. 17.]` beside the act's own first line: placed three
    words inside the entry, the note would give it the membrane before
    (`-03494` of vol. 6, proposed 4 where its page prints `[m. 3.]`)."""
    rep = _survey(tmp_path, monkeypatch,
                  [_A, "Per ipsum regem. " + _B, _C, _D],
                  ["[m. 18.] " + _A, "Per ipsum regem.", "[m. 17.] " + _B,
                   _C, "[m. 16.] " + _D])
    assert [(p["slug"][-1], p["new"]) for p in rep["proposed"]] == [
        ("0", "18"), ("2", "17")]
    assert rep["refused"][M.REFUSED_INSIDE] == 1


def test_a_writ_on_a_schedule_is_refused(tmp_path, monkeypatch):
    rep = _survey(tmp_path, monkeypatch,
                  [_A, _B + " [Schedule.]", _C, _D],
                  ["[m. 18.] " + _A, _B + " [Schedule.]", "[m. 17.] " + _C,
                   "[m. 16.] " + _D])
    assert [(p["slug"][-1], p["new"]) for p in rep["proposed"]] == [
        ("0", "18"), ("2", "17")]
    assert rep["refused"][M.REFUSED_SCHEDULE] == 1
