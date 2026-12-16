"""`etl.sequence --only`: a date marked uncertain by name, the original kept.

From 18 November the pass's whole to-mark set was four acts of CPR 1232-47
that the 1242 campaign's repair left behind, and every pass since ran it as a
report: one of the four was believed right, and a bare `--apply` marks all of
them and records nothing. Read on the scans, all four are wrong (three a year
late, one carrying another act's day), so they are marked by name, through
the cell ledger, and can be put back.
"""
import csv
import sqlite3

import pytest

from etl import sequence, verify

DATES = ["1242-06-10", "1242-06-17", "1243-06-16", "1242-06-18",
         "1242-07-01", "1243-06-02", "1242-07-02", "1242-07-05"]
OUT = ["s2", "s5"]                    # a year away from both neighbours


def _db(path):
    c = sqlite3.connect(path)
    c.executescript(
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " roll_type_id INTEGER);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " volume_id INTEGER, entry_order INTEGER, entry_date TEXT,"
        " date_confidence TEXT, regnal_year INTEGER, year INTEGER);"
        "INSERT INTO roll_types (id, code) VALUES (1, 'patent');"
        "INSERT INTO volumes (id, volume_code, roll_type_id)"
        " VALUES (1, 'patent/ia_vol1', 1);")
    for i, d in enumerate(DATES):
        c.execute("INSERT INTO entries (slug, volume_id, entry_order,"
                  " entry_date, date_confidence, year)"
                  " VALUES (?, 1, ?, ?, 'inferred', ?)",
                  (f"s{i}", i, d, int(d[:4])))
    c.commit()
    return c


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    path = str(tmp_path / "c.db")
    _db(path).close()
    ledger = tmp_path / "sequence_marks.csv"
    monkeypatch.setattr(sequence, "LEDGER", str(ledger))
    return path, ledger


def _confidence(path):
    c = sqlite3.connect(path)
    out = dict(c.execute("SELECT slug, date_confidence FROM entries"))
    c.close()
    return out


def test_the_report_names_the_set_by_slug(corpus, capsys):
    path, ledger = corpus
    assert sequence.main([path]) == 0
    out = capsys.readouterr().out
    assert "2 to mark uncertain" in out
    for slug in OUT:
        assert f"    {slug}  " in out
    assert "    s1  " not in out
    assert _confidence(path)["s2"] == "inferred"     # a report writes nothing
    assert not ledger.exists()


def test_only_marks_exactly_the_named_and_records_the_original(corpus):
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "s2",
                          "--because", "the page prints 1242."]) == 0
    held = _confidence(path)
    assert held["s2"] == "uncertain"
    assert held["s5"] == "inferred"                  # in the set, not named
    rows = list(csv.DictReader(open(ledger)))
    assert [(r["slug"], r["column"], r["old"], r["new"], r["status"],
             r["proposed_by"]) for r in rows] == [
        ("s2", "date_confidence", "inferred", "uncertain", "acted",
         "etl.sequence")]
    assert "out of sequence: 1243-06-16" in rows[0]["why"]
    assert rows[0]["why"].endswith("the page prints 1242.")


@pytest.mark.parametrize("named", [["s1"], ["s2", "s1"], ["nobody"]])
def test_a_name_the_pass_does_not_find_is_refused_and_nothing_written(
        corpus, named):
    path, ledger = corpus
    args = [path, "--apply", "--because", "read"]
    for s in named:
        args += ["--only", s]
    assert sequence.main(args) == 2
    assert set(_confidence(path).values()) == {"inferred"}
    assert not ledger.exists()


@pytest.mark.parametrize("args", [
    ["--apply", "--only", "s2"],                      # no reason given
    ["--apply", "--only", "s2", "--because", "  "],
    ["--apply", "--because", "read"],                 # a reason, no name
    ["--revert", "--apply"],
    ["--revert", "--only", "s2"],
    ["--apply", "--ledger", "x.csv"],                 # a bare apply records nothing
])
def test_a_command_that_cannot_mean_what_it_says_does_nothing(corpus, args):
    path, ledger = corpus
    assert sequence.main([path] + args) == 2
    assert set(_confidence(path).values()) == {"inferred"}
    assert not ledger.exists()


@pytest.mark.parametrize("args", [["--revert", "--apply"],
                                  ["--revert", "--only", "s2"]])
def test_a_revert_beside_a_write_puts_nothing_back(corpus, args):
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "s2",
                          "--because", "read"]) == 0
    before = ledger.read_bytes()
    assert sequence.main([path] + args) == 2
    assert _confidence(path)["s2"] == "uncertain"
    assert ledger.read_bytes() == before


def test_again_writes_nothing_and_revert_puts_the_original_back(corpus,
                                                                 capsys):
    path, ledger = corpus
    named = [path, "--apply", "--only", "s2", "--only", "s5",
             "--because", "read on the scan"]
    assert sequence.main(named) == 0
    first = ledger.read_bytes()
    assert sequence.main(named) == 0                 # already uncertain
    assert "already uncertain: s2" in capsys.readouterr().out
    assert ledger.read_bytes() == first
    assert sequence.main([path, "--revert"]) == 0
    assert set(_confidence(path).values()) == {"inferred"}
    assert {r["status"] for r in csv.DictReader(open(ledger))} == {"proposed"}
    assert sequence.main(named) == 0
    assert ledger.read_bytes() == first
    assert sequence.main([path]) == 0
    assert "0 to mark uncertain" in capsys.readouterr().out


def test_a_bare_apply_still_marks_the_whole_set_and_records_nothing(corpus):
    path, ledger = corpus
    assert sequence.main([path, "--apply"]) == 0
    held = _confidence(path)
    assert [s for s, v in sorted(held.items()) if v == "uncertain"] == OUT
    assert not ledger.exists()


def test_the_gate_fails_when_a_mark_is_undone(corpus):
    path, ledger = corpus
    conn = sqlite3.connect(path)
    ck = verify.Checks()
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.PASS          # no ledger yet
    assert sequence.main([path, "--apply", "--only", "s5",
                          "--because", "read"]) == 0
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    conn.execute("UPDATE entries SET date_confidence = 'inferred'"
                 " WHERE slug = 's5'")                # a rebuild re-reads it
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    assert "--only s5" in ck.results[-1][2]
    conn.execute("UPDATE entries SET date_confidence = 'exact'"
                 " WHERE slug = 's5'")                # another pass's value
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.WARN
    conn.close()


def test_a_recorded_mark_the_pass_no_longer_finds_is_marked_again(corpus,
                                                                  capsys):
    """The page-320 case: once a marked row's neighbours are dated, the pass
    stops finding it, but the reading that proved its date wrong still
    stands. A rebuild that re-reads it must be repairable by the gate's own
    remedy."""
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "s2",
                          "--because", "the page prints 1242."]) == 0
    why = list(csv.DictReader(open(ledger)))[0]["why"]
    conn = sqlite3.connect(path)
    conn.execute("UPDATE entries SET entry_date = '1243-06-17', year = 1243"
                 " WHERE slug IN ('s1', 's3')")        # neighbours re-dated
    conn.execute("UPDATE entries SET date_confidence = 'inferred'"
                 " WHERE slug = 's2'")                 # a rebuild re-read it
    conn.commit()
    assert "s2" not in {b["slug"] for b in sequence.to_mark(conn)}
    ck = verify.Checks()
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    capsys.readouterr()
    assert sequence.main([path, "--apply", "--only", "s2",
                          "--because", "the gate's remedy"]) == 0
    assert "marked again from the ledger: s2" in capsys.readouterr().out
    assert _confidence(path)["s2"] == "uncertain"
    rows = list(csv.DictReader(open(ledger)))
    assert [(r["slug"], r["status"], r["why"]) for r in rows] == [
        ("s2", "acted", why)]                         # the reading's reason
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    conn.close()


def test_a_run_naming_others_leaves_a_reverted_mark_asked_for(corpus):
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "s2", "--only", "s5",
                          "--because", "read"]) == 0
    assert sequence.main([path, "--revert"]) == 0
    assert sequence.main([path, "--apply", "--only", "s5",
                          "--because", "read"]) == 0
    status = {r["slug"]: r["status"] for r in csv.DictReader(open(ledger))}
    assert status == {"s2": "proposed", "s5": "acted"}   # s2 not withdrawn
    conn = sqlite3.connect(path)
    ck = verify.Checks()
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.FAIL and "s2" in ck.results[-1][2]
    conn.close()


def test_the_named_ledger_is_the_one_written_and_reverted(corpus, tmp_path):
    path, ledger = corpus                             # ledger: the default
    other = tmp_path / "rehearsal.csv"
    assert sequence.main([path, "--apply", "--ledger", str(other),
                          "--only", "s2", "--because", "read"]) == 0
    assert other.exists() and not ledger.exists()
    assert sequence.main([path, "--revert"]) == 2     # the default: none
    assert _confidence(path)["s2"] == "uncertain"
    assert sequence.main([path, "--revert", "--ledger", str(other)]) == 0
    assert _confidence(path)["s2"] == "inferred"
    assert not ledger.exists()


def test_a_name_without_apply_is_a_report(corpus, capsys):
    path, ledger = corpus
    assert sequence.main([path, "--only", "s2", "--because", "read"]) == 0
    assert "would mark 1 of them by name" in capsys.readouterr().out
    assert set(_confidence(path).values()) == {"inferred"}
    assert not ledger.exists()


def test_a_name_given_twice_is_one_mark(corpus):
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "s2", "--only", "s2",
                          "--because", "read"]) == 0
    assert [r["slug"] for r in csv.DictReader(open(ledger))] == ["s2"]


def test_the_report_opens_the_corpus_read_only(corpus, monkeypatch):
    path, _ = corpus
    seen = []
    real = sequence.db_connect

    def spy(db, readonly=False, **kw):
        seen.append(readonly)
        return real(db, readonly=readonly, **kw)
    monkeypatch.setattr(sequence, "db_connect", spy)
    assert sequence.main([path]) == 0
    assert sequence.main([path, "--only", "s2", "--because", "x"]) == 0
    assert seen == [True, True]


def test_a_clash_with_the_ledger_is_refused_without_a_traceback(corpus,
                                                                capsys):
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "s2",
                          "--because", "read"]) == 0
    conn = sqlite3.connect(path)
    conn.execute("UPDATE entries SET date_confidence = 'exact'"
                 " WHERE slug = 's2'")                 # another pass's value
    conn.commit()
    conn.close()
    before = ledger.read_bytes()
    capsys.readouterr()
    assert sequence.main([path, "--apply", "--only", "s2",
                          "--because", "read"]) == 2
    assert "another original on record" in capsys.readouterr().err
    assert _confidence(path)["s2"] == "exact"
    assert ledger.read_bytes() == before


# ------------------------------------------------- a day read on its scan
# Two acts of CPR 1232-47 the range pass re-dated on 2026-11-21 carry a day
# their scan refutes, and neither is out of sequence: `-03425` is printed
# beside `Sept. 3.` and holds Sept. 8 (the bold 3 read as 8), `-03254`
# beside `July 6. [rectius June 5.]`. `--read-on-scan` marks such a named
# act though the pass does not find it, the reading its only witness.

def test_a_name_read_on_its_scan_is_marked_though_the_pass_finds_it_not(
        corpus):
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "s1", "--read-on-scan",
                          "--because", "the page prints Sept. 3."]) == 0
    held = _confidence(path)
    assert held["s1"] == "uncertain"
    assert [s for s, v in held.items() if v == "uncertain"] == ["s1"]
    (row,) = csv.DictReader(open(ledger))
    assert (row["slug"], row["column"], row["old"], row["new"],
            row["status"]) == ("s1", "date_confidence", "inferred",
                               "uncertain", "acted")
    assert row["why"] == "read on its scan: the page prints Sept. 3."


def test_a_name_read_on_its_scan_reverts_and_the_gate_asks_for_it(corpus):
    path, ledger = corpus
    named = [path, "--apply", "--only", "s1", "--read-on-scan",
             "--because", "the page prints Sept. 3."]
    assert sequence.main(named) == 0
    first = ledger.read_bytes()
    assert sequence.main(named) == 0                 # already uncertain
    assert ledger.read_bytes() == first
    conn = sqlite3.connect(path)
    ck = verify.Checks()
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    conn.close()
    assert sequence.main([path, "--revert"]) == 0
    assert set(_confidence(path).values()) == {"inferred"}
    conn = sqlite3.connect(path)
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    conn.close()


def test_a_name_the_corpus_does_not_hold_is_refused_though_read(corpus):
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "nobody",
                          "--read-on-scan", "--because", "read"]) == 2
    assert set(_confidence(path).values()) == {"inferred"}
    assert not ledger.exists()


@pytest.mark.parametrize("args", [
    ["--apply", "--read-on-scan"],                    # no name
    ["--read-on-scan", "--because", "read"],
    ["--revert", "--read-on-scan"],
])
def test_read_on_scan_without_a_name_does_nothing(corpus, args):
    path, ledger = corpus
    assert sequence.main([path] + args) == 2
    assert set(_confidence(path).values()) == {"inferred"}
    assert not ledger.exists()


def test_a_name_the_pass_finds_keeps_its_finding_though_read(corpus):
    """`--read-on-scan` adds no reason to a mark the pass would make: its
    finding stays the mark's first witness."""
    path, ledger = corpus
    assert sequence.main([path, "--apply", "--only", "s2", "--read-on-scan",
                          "--because", "read"]) == 0
    (row,) = csv.DictReader(open(ledger))
    assert row["why"].startswith("out of sequence: ")
    assert row["why"].endswith("; read on its scan: read")


def test_a_null_confidence_is_refused_though_read(corpus):
    """A row whose confidence is NULL has no original to put back."""
    path, ledger = corpus
    c = sqlite3.connect(path)
    c.execute("UPDATE entries SET date_confidence = NULL WHERE slug = 's1'")
    c.commit()
    c.close()
    assert sequence.main([path, "--apply", "--only", "s1", "--read-on-scan",
                          "--because", "read"]) == 2
    assert _confidence(path)["s1"] is None
    assert not ledger.exists()
