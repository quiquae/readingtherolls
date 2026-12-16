"""The head-stripped reading, step 2: the default and the write (TODO.md,
the item under "Found 2026-11-28: the day gate's survey proposes 10 cells",
2026-12-06).

Step 1 (`test_the_head_stripped_reading.py`) built `--heads`, a report. Here
the survey reads a row without the running head's tail it opens with BY
DEFAULT, because `etl.verify`'s day gate asks the default survey and the
write and the gate must ask one survey; `--without-heads` is the report of
the survey as it was. And the write lifts a mark: `-03070`, the licence on
leaf 322 of `calendarpatentr00offigoog`, was marked uncertain by name on
2026-12-06 because its scan prints `Jan. 5.` beside it where it carried the
foot's Jan. 15 (`sequence_marks.csv`, `etl.sequence --only --read-on-scan`).
Given that day, it keeps `uncertain` unless a pass lifts the mark, and no
pass lifted a `read on its scan:` mark until this one: the day pass writes
the lift in its own ledger (`collapsed_day_dates.csv`, which
`refile.LATER_LEDGERS` names), only where the mark's own reading says the
page prints the day this pass writes, and never where the reading names the
editors' correction of that day (`[rectius ...]`)."""
import csv
import os
import sqlite3

import pytest

from etl import collapsedday as cd
from etl import refile, sequence, verify
from etl.tests.test_the_head_stripped_reading import (
    cache_of, cells_of, corpus, digest, leaf322)


@pytest.fixture(autouse=True)
def no_ledgers(tmp_path, monkeypatch):
    """No tracked ledger is a fact about a fixture: the place pass's and the
    by-name marks' point at files of this test's (the held ledger stays the
    tracked one, whose slugs no fixture holds)."""
    monkeypatch.setattr(cd, "PLACE_LEDGER", str(tmp_path / "no_places.csv"))
    monkeypatch.setattr(sequence, "LEDGER", str(tmp_path / "no_marks.csv"))


def survey(tmp_path, **kw):
    text = leaf322()
    db = corpus(tmp_path, text)
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1, **kw)
    return conn, got


# --- the default ---------------------------------------------------------------

def test_the_default_survey_reads_a_row_without_its_head(tmp_path):
    conn, got = survey(tmp_path)
    assert got["heads"] is True
    assert got["results"][0]["headed"] == ["a"]
    cells, left = cd.proposals(conn, got)
    assert cells_of(cells)[("a", "entry_date")] == ("1305-01-15",
                                                    "1305-01-05")


def test_without_heads_is_the_survey_as_it_was(tmp_path):
    conn, got = survey(tmp_path, heads=False)
    assert got["heads"] is False
    assert got["results"][0]["headed"] == []
    cells, left = cd.proposals(conn, got)
    assert ("a", "entry_date") not in cells_of(cells)
    assert "a" in left[cd.MOVES_NOT]


@pytest.mark.parametrize("mode", [["--apply"], ["--write-ledger"],
                                  ["--revert"], ["--places"]])
def test_without_heads_is_a_report_beside_any_write(tmp_path, mode, capsys):
    text = leaf322()
    db = corpus(tmp_path, text)
    before = digest(db)
    ledger = tmp_path / "ledger.csv"
    rc = cd.main([db, "--cache", cache_of(tmp_path, text), "--workers", "1",
                  "--ledger", str(ledger), "--without-heads", *mode])
    assert rc == 2
    assert digest(db) == before and not ledger.exists()
    assert "--without-heads is a report" in capsys.readouterr().err


def test_without_heads_alone_reports_and_writes_nothing(tmp_path, capsys):
    text = leaf322()
    db = corpus(tmp_path, text)
    before = digest(db)
    rc = cd.main([db, "--cache", cache_of(tmp_path, text), "--workers", "1",
                  "--without-heads"])
    assert rc == 0 and digest(db) == before
    out = capsys.readouterr().out
    assert "read without a running head's words" not in out


def test_the_day_pass_s_opt_in_flag_is_gone(tmp_path, capsys):
    """The day pass reads the heads by default and has no opt-in. Since
    step 3a `--heads` is the place pass's report (`--places --heads`), so
    asked of the day pass it is refused, and nothing is written."""
    text = leaf322()
    db = corpus(tmp_path, text)
    before = digest(db)
    assert cd.main([db, "--cache", cache_of(tmp_path, text), "--heads"]) == 2
    assert digest(db) == before
    assert "the day pass reads the heads already" in capsys.readouterr().err


def test_apply_writes_the_day_read_without_the_head_and_again_writes_none(
        tmp_path):
    text = leaf322()
    db = corpus(tmp_path, text)
    cache = cache_of(tmp_path, text)
    ledger = tmp_path / "ledger.csv"
    args = [db, "--cache", cache, "--workers", "1", "--ledger", str(ledger)]
    assert cd.main([*args, "--apply"]) == 0
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT raw_date_text, entry_date FROM entries"
                        " WHERE slug = 'a'").fetchone() == ("Jan. 5",
                                                            "1305-01-05")
    conn.close()
    first = ledger.read_bytes()
    assert cd.main([*args, "--apply"]) == 0          # again: nothing more
    assert ledger.read_bytes() == first
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache, workers=1)
    cells, _ = cd.proposals(conn, got)
    assert cells == []
    held = cd.held(conn, str(ledger))
    # the presentation after it takes its own Jan. 12 by the default too
    assert held["written"] == ["a", "b"] and held["unwritten"] == []


# --- the mark a write lifts -------------------------------------------------------

LEAF322_READ = (
    "read on its scan: leaf 322 (page 309) of calendarpatentr00offigoog"
    " prints Jan. 5. Lincoln. beside this licence for the alienation in"
    " mortmain by Master Richard de Morpath, the first act on the page"
    " (under the margin year 1305.); it carries Jan. 15. Navenby., the"
    " page's foot, which Tesseract read ahead of the body.")
HEADER = ["table", "row_id", "slug", "column", "old", "new", "why", "status",
          "proposed_by", "decided_by", "note"]


def marked(tmp_path, why: str = LEAF322_READ, status: str = "acted",
           holds: str = "uncertain") -> tuple[str, str]:
    """A corpus whose licence is marked uncertain by name, and the marks
    ledger that marked it, as `etl.sequence --only --read-on-scan` writes
    one."""
    text = leaf322()
    db = corpus(tmp_path, text)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET date_confidence = ? WHERE slug = 'a'",
                 (holds,))
    conn.commit()
    conn.close()
    marks = str(tmp_path / "marks.csv")
    with open(marks, "w", newline="") as f:
        w = csv.DictWriter(f, HEADER)
        w.writeheader()
        w.writerow({"table": "entries", "row_id": 1, "slug": "a",
                    "column": "date_confidence", "old": "inferred",
                    "new": "uncertain", "why": why, "status": status,
                    "proposed_by": "etl.sequence",
                    "decided_by": "etl.sequence", "note": ""})
    return db, marks


def proposed(tmp_path, db, marks):
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, leaf322()), workers=1)
    return cd.proposals(conn, got, marks=marks)


def test_a_mark_whose_scan_prints_the_day_written_is_lifted(tmp_path):
    db, marks = marked(tmp_path)
    cells, _ = proposed(tmp_path, db, marks)
    got = cells_of(cells)
    assert got[("a", "date_confidence")] == ("uncertain", "inferred")
    assert got[("a", "entry_date")] == ("1305-01-15", "1305-01-05")
    lift, = [c for c in cells if c["column"] == "date_confidence"]
    assert lift["proposed_by"] == cd.PROPOSER
    assert "sequence_marks.csv" in lift["why"]


def test_the_default_marks_ledger_is_the_sequence_pass_s(tmp_path,
                                                         monkeypatch):
    db, marks = marked(tmp_path)
    monkeypatch.setattr(sequence, "LEDGER", marks)
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, leaf322()), workers=1)
    cells, _ = cd.proposals(conn, got)
    assert ("a", "date_confidence") in cells_of(cells)


@pytest.mark.parametrize("why", [
    # another day printed: the mark's reading is not the day written
    LEAF322_READ.replace("prints Jan. 5.", "prints Jan. 15."),
    LEAF322_READ.replace("prints Jan. 5.", "prints Jan. 50."),
    # the editors correct the day the page prints: the day written is not
    # the right one either (`-03254`, `July 5. [rectius June 5.]`)
    LEAF322_READ.replace("prints Jan. 5.", "prints Jan. 5. [rectius Jan. 6.]"),
    # no margin date beside it (`-03071`, held by name)
    LEAF322_READ.replace("prints Jan. 5. Lincoln. beside",
                         "prints no margin date beside"),
    # a mark against the order, not read on the scan: another pass's to lift
    "out of sequence: 1305-01-15 between 1305-01-12 and 1305-01-16",
    # the scan read the YEAR wrong: a day written leaves the year doubtful
    LEAF322_READ.replace("prints Jan. 5. Lincoln.",
                         "prints 1304. over Jan. 5. Lincoln."),
])
def test_a_mark_whose_reading_is_not_the_day_written_stands(tmp_path, why):
    db, marks = marked(tmp_path, why=why)
    cells, _ = proposed(tmp_path, db, marks)
    assert ("a", "entry_date") in cells_of(cells)
    assert ("a", "date_confidence") not in cells_of(cells)


@pytest.mark.parametrize("status, holds", [("withdrawn", "uncertain"),
                                           ("acted", "inferred")])
def test_a_mark_no_longer_held_is_not_lifted(tmp_path, status, holds):
    db, marks = marked(tmp_path, status=status, holds=holds)
    cells, _ = proposed(tmp_path, db, marks)
    assert ("a", "entry_date") in cells_of(cells)
    assert ("a", "date_confidence") not in cells_of(cells)


def test_a_missing_marks_ledger_lifts_nothing(tmp_path):
    db, _ = marked(tmp_path)
    cells, _ = proposed(tmp_path, db, str(tmp_path / "absent.csv"))
    assert ("a", "date_confidence") not in cells_of(cells)


def test_the_marks_gate_reads_the_lift_and_the_revert_puts_it_back(
        tmp_path, monkeypatch):
    db, marks = marked(tmp_path)
    ledger = str(tmp_path / "days.csv")
    monkeypatch.setattr(sequence, "LEDGER", marks)
    monkeypatch.setattr(refile, "LATER_LEDGERS", (ledger,))
    args = [db, "--cache", cache_of(tmp_path, leaf322()), "--workers", "1",
            "--ledger", ledger]
    conn = sqlite3.connect(db)
    ck = verify.Checks()
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.PASS           # marked, before

    assert cd.main([*args, "--apply"]) == 0
    assert conn.execute("SELECT date_confidence, entry_date FROM entries"
                        " WHERE slug = 'a'").fetchone() == ("inferred",
                                                            "1305-01-05")
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    status, _, detail = ck.results[-1]
    assert status == verify.PASS and "lifted" in detail and "a" in detail
    # without the day ledger as a later one, the mark reads as undone
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    monkeypatch.setattr(refile, "LATER_LEDGERS", (ledger,))

    assert cd.main([db, "--ledger", ledger, "--revert"]) == 0
    assert conn.execute("SELECT date_confidence, entry_date FROM entries"
                        " WHERE slug = 'a'").fetchone() == ("uncertain",
                                                            "1305-01-15")
    verify.check_every_entry_marked_by_name_is_still_marked(conn, ck)
    assert ck.results[-1][0] == verify.PASS           # marked again
    conn.close()


def test_the_day_ledger_is_a_later_ledger():
    assert os.path.abspath(cd.LEDGER) in {
        os.path.abspath(p) for p in refile.LATER_LEDGERS}


def test_the_report_counts_the_marks_lifted(tmp_path, capsys):
    db, marks = marked(tmp_path)
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, leaf322()), workers=1)
    cells, left = cd.proposals(conn, got, marks=marks)
    cd.report(got, cells, left)
    assert "1  of them marked uncertain by name, the mark lifted" in \
        capsys.readouterr().out


# --- the review's pins (2026-12-06): each guard alone, by a case only it stops

ORDER_MARK = ("out of sequence: 1305-01-15 between 1305-01-12 and 1305-01-16;"
              " the page prints Jan. 5. Lincoln. beside it")
FIRST_NAMES_NO_DAY = (
    "read on its scan: leaf 322 prints no margin date beside this"
    " memorandum, which sits under the licence above it; the licence"
    " prints Jan. 5. Lincoln. beside it")


def test_a_mark_not_read_on_the_scan_is_never_asked(tmp_path):
    """25 of the 38 `out of sequence:` marks in the ledger say what their
    page prints (`iowa_h3v5-00887`: `prints Oct. 30`): such a mark is
    another pass's to lift, so `scan_marks` does not hand it on, whatever
    day the write gives."""
    db, marks = marked(tmp_path, why=ORDER_MARK)
    assert cd.scan_marks(sqlite3.connect(db), {"a"}, marks) == {}
    cells, _ = proposed(tmp_path, db, marks)
    assert ("a", "date_confidence") not in cells_of(cells)


def test_lifts_scan_mark_asks_the_reason_itself():
    """The second copy of the guard: `lifts_scan_mark` refuses a reason not
    read on the scan though its `prints` names the day written."""
    assert not cd.lifts_scan_mark({"why": ORDER_MARK}, "1305-01-05")
    assert cd.lifts_scan_mark({"why": LEAF322_READ}, "1305-01-05")


def test_only_the_first_prints_is_the_reading(tmp_path):
    """`-03071`'s shape: the reading says no date is printed beside the act,
    and names the day printed beside ANOTHER act later on. That day written
    by convention is no answer to the mark."""
    assert not cd.lifts_scan_mark({"why": FIRST_NAMES_NO_DAY}, "1305-01-05")
    db, marks = marked(tmp_path, why=FIRST_NAMES_NO_DAY)
    cells, _ = proposed(tmp_path, db, marks)
    assert ("a", "entry_date") in cells_of(cells)
    assert ("a", "date_confidence") not in cells_of(cells)


def test_a_mark_of_another_column_is_never_asked(tmp_path):
    db, marks = marked(tmp_path)
    rows = list(csv.DictReader(open(marks, newline="")))
    rows[0]["column"] = "entry_date"
    rows[0]["old"], rows[0]["new"] = "1305-01-05", "1305-01-15"
    with open(marks, "w", newline="") as f:
        w = csv.DictWriter(f, HEADER)
        w.writeheader()
        w.writerows(rows)
    assert cd.scan_marks(sqlite3.connect(db), {"a"}, marks) == {}
