"""`etl.pipeline --stale` answered "never run" for 22 of 27 layers of the
served corpus, and that is the one place CLAUDE.md tells every session not to
guess.

Measured 2026-09-29 on two real databases, which is the negative control that
settles the cause:

    rolls_rebuild.db      built BY etl.pipeline      26/27 ledger rows
    rolls_public_demo.db  built by ~30 hand-run passes  5/27 ledger rows  <- SERVED

`pipeline_runs` is written only by `run_stage`, so it records what the pipeline
ran and nothing else. One variable between the two databases, and it is the
only one the old `staleness()` read.

The damage was not the useless words, it was the `continue` after them. A
stage with no ledger row never reached the "writes nothing" test, so on the
served corpus `mentions` (all three output tables ABSENT -- the parsed spine)
and `people` (1,473,868 rows) were reported in the same three words. The words
for "nothing is built" and the words for "everything is built, by hand" were
identical.

So the corpus is asked first, and a stage nobody can vouch for is reported as
UNKNOWN rather than as either neighbour.
"""
from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

from etl.pipeline import (
    FRESH,
    STAGES,
    STALE,
    UNLEDGERED,
    Stage,
    evidence,
    staleness,
    unledgered,
)

ROOT = Path(__file__).resolve().parents[2]


def _db(path=":memory:", tables=(), runs=()):
    """A throwaway corpus. `tables` is [(name, row_count), ...] and `runs` is
    [(stage, ran_at), ...]; a table named with a row count of None is left out
    altogether, which is how an absent layer is spelled."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    for name, n in tables:
        if n is None:
            continue
        conn.execute(f"CREATE TABLE {name} (id INTEGER PRIMARY KEY)")
        conn.executemany(f"INSERT INTO {name} (id) VALUES (?)",
                         [(i,) for i in range(1, n + 1)])
    if runs:
        conn.execute("CREATE TABLE pipeline_runs (stage TEXT PRIMARY KEY,"
                     " ran_at TEXT NOT NULL, seconds REAL, status TEXT,"
                     " rows_after INTEGER)")
        conn.executemany("INSERT INTO pipeline_runs (stage, ran_at, status)"
                         " VALUES (?, ?, 'ok')", list(runs))
    conn.commit()
    return conn


def _verdict(conn, stages, name):
    got = [(cls, why) for s, cls, why in evidence(conn, stages) if s.name == name]
    assert len(got) == 1, f"{name} classified {len(got)} times, want exactly 1"
    return got[0]


UPSTREAM = Stage("upstream", "etl.upstream", (), ("entries",))
DOWNSTREAM = Stage("downstream", "etl.downstream", ("entries",), ("derived",))
NO_TABLE = Stage("gate", "etl.verify", ("entries",), ())
PAIR = (UPSTREAM, DOWNSTREAM)


# --- what the corpus says, with no ledger at all --------------------------

def test_an_absent_output_is_stale_even_with_no_ledger_row():
    """THE REGRESSION. `mentions` writes entry_mention, act_quarantine and
    unplaced_person_link, all three absent from the served corpus, and the old
    code's `continue` meant it said only "never run"."""
    conn = _db(tables=[("entries", 5), ("derived", None)])
    cls, why = _verdict(conn, PAIR, "downstream")
    assert cls == STALE, why
    assert "derived" in why and "no" in why, why


def test_an_empty_output_is_stale_even_with_no_ledger_row():
    conn = _db(tables=[("entries", 5), ("derived", 0)])
    cls, why = _verdict(conn, PAIR, "downstream")
    assert cls == STALE, why
    assert "derived" in why and "empty" in why, why


def test_a_populated_output_with_no_ledger_row_is_unknown_not_stale():
    """The 18 layers of the served corpus that plainly ran. Not stale by any
    evidence available -- and not vouched for either, so it says so."""
    conn = _db(tables=[("entries", 5), ("derived", 400)])
    cls, why = _verdict(conn, PAIR, "downstream")
    assert cls == UNLEDGERED, why
    assert "400" in why, f"must report how much it saw, got {why!r}"
    assert "no run recorded" in why, why


def test_the_unknown_class_is_not_in_the_run_list():
    """What --run rebuilds. Including these would rebuild 18 populated layers
    of the served corpus, three of them --apply passes."""
    conn = _db(tables=[("entries", 5), ("derived", 400)])
    assert [s.name for s, _ in staleness(conn, PAIR)] == []
    assert [s.name for s, _ in unledgered(conn, PAIR)] == ["upstream", "downstream"]


def test_a_stage_that_writes_no_table_has_only_the_ledger_to_go_on():
    """`editions`, `buildinfo` and `verify` write nothing this tool can count,
    so ledger silence is the whole of the evidence and "never run" is true."""
    conn = _db(tables=[("entries", 5)])
    cls, why = _verdict(conn, (UPSTREAM, NO_TABLE), "gate")
    assert cls == STALE, why
    assert "never run" in why and "no table" in why, why


# --- what the ledger says -------------------------------------------------

def test_an_input_rebuilt_after_the_stage_ran_is_stale():
    conn = _db(tables=[("entries", 5), ("derived", 400)],
               runs=[("downstream", "2026-09-01 00:00:00"),
                     ("upstream", "2026-09-02 00:00:00")])
    cls, why = _verdict(conn, PAIR, "downstream")
    assert cls == STALE, why
    assert "upstream rebuilt since" in why, why


def test_a_table_two_stages_write_answers_to_either():
    """entry_tag is written by entrytags and by indexheads. A map of one
    writer kept the last stage named, so an entrytags run after precompute
    left precompute fresh (the review of #521)."""
    first = Stage("first", "etl.first", (), ("entries",))
    second = Stage("second", "etl.second", (), ("entries",))
    stages = (first, second, DOWNSTREAM)
    conn = _db(tables=[("entries", 5), ("derived", 400)],
               runs=[("second", "2026-12-01 00:00:00"),
                     ("downstream", "2026-12-05 00:00:00"),
                     ("first", "2026-12-10 00:00:00")])
    cls, why = _verdict(conn, stages, "downstream")
    assert cls == STALE, why
    assert "first rebuilt since" in why, why


def test_a_ledgered_stage_with_nothing_newer_upstream_is_fresh():
    conn = _db(tables=[("entries", 5), ("derived", 400)],
               runs=[("upstream", "2026-09-01 00:00:00"),
                     ("downstream", "2026-09-02 00:00:00")])
    cls, why = _verdict(conn, PAIR, "downstream")
    assert cls == FRESH, why
    assert "2026-09-02" in why, why


def test_the_corpus_outranks_the_ledger_when_the_two_disagree():
    """A ledger row saying "ok" over an empty table is the ledger being wrong,
    so the empty table wins. This is the one case the old code got right and
    it must not regress."""
    conn = _db(tables=[("entries", 5), ("derived", 0)],
               runs=[("upstream", "2026-09-01 00:00:00"),
                     ("downstream", "2026-09-02 00:00:00")])
    cls, why = _verdict(conn, PAIR, "downstream")
    assert cls == STALE, why
    assert "empty" in why, why


# --- the whole registry, and how much it saw ------------------------------

def test_every_real_stage_is_classified_exactly_once():
    """A partition, so a stage cannot fall through all three tests and be
    reported by none -- which is how a check comes to match nothing and read
    as a pass."""
    conn = _db(tables=[("entries", 1)])
    got = evidence(conn, STAGES)
    assert len(got) == len(STAGES)
    assert [s.name for s, _, _ in got] == [s.name for s in STAGES]
    assert {cls for _, cls, _ in got} <= {STALE, UNLEDGERED, FRESH}


def test_staleness_and_unledgered_are_disjoint_subsets_of_evidence():
    conn = _db(tables=[("entries", 5), ("derived", 400)])
    ev = {s.name for s, _, _ in evidence(conn, PAIR)}
    a = {s.name for s, _ in staleness(conn, PAIR)}
    b = {s.name for s, _ in unledgered(conn, PAIR)}
    assert not (a & b)
    assert (a | b) <= ev


# --- the machine-readable path --------------------------------------------

def test_stale_names_prints_only_stage_names(tmp_path):
    """`scripts/prepare_rebuild.sh` builds its run list from this. It used to
    `awk '{print $1}'` the human report, so any prose line added to --stale
    became a stage name and the script died on "unknown stage"."""
    db = tmp_path / "t.db"
    _db(str(db), tables=[("entries", 5)]).close()
    names = subprocess.run(
        [sys.executable, "-m", "etl.pipeline", "--db", str(db), "--stale-names"],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert names, "printed nothing, so the caller would run nothing"
    assert set(names) <= {s.name for s in STAGES}, names
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    assert names == [s.name for s, _ in staleness(conn)]


def test_prepare_rebuild_reads_the_machine_flag_not_the_human_report():
    sh = (ROOT / "scripts" / "prepare_rebuild.sh").read_text()
    assert "--stale-names" in sh, "the script must not parse the human report"
    assert "--stale |" not in sh and "--stale | awk" not in sh, sh


def test_the_human_report_says_how_much_it_saw(tmp_path):
    db = tmp_path / "t.db"
    _db(str(db), tables=[("entries", 5)]).close()
    out = subprocess.run(
        [sys.executable, "-m", "etl.pipeline", "--db", str(db), "--stale"],
        cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert f"{len(STAGES)} stages" in out, out


def _cli(db, *args):
    return subprocess.run([sys.executable, "-m", "etl.pipeline", "--db", str(db), *args],
                          cwd=ROOT, capture_output=True, text=True, check=True)


def test_run_with_no_names_rebuilds_the_stale_and_says_what_it_left_alone(tmp_path):
    """On the served corpus the old list was 22 stages, including
    `people --reextract`, `indexheads --apply` and `placefold --apply`. A
    rebuild of the live corpus is not what "run only what needs running"
    means, and the 18 it now leaves alone are named rather than dropped."""
    db = tmp_path / "t.db"
    _db(str(db), tables=[("entries", 5), ("entry_items", 3), ("word_vocab", 3)]).close()
    r = _cli(db, "--run", "--dry-run")
    ran = [ln.split()[1].rstrip(":") for ln in r.stdout.splitlines() if ln.startswith("→")]
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    assert ran == [s.name for s, _ in staleness(conn)]
    left = [s.name for s, _ in unledgered(conn)]
    assert left, "fixture must produce at least one unjudgeable stage"
    assert not (set(ran) & set(left))
    assert "NOT in this run" in r.stderr, r.stderr
    for name in left:
        assert name in r.stderr, f"{name} left alone without saying so"


def test_run_all_still_names_every_stage(tmp_path):
    db = tmp_path / "t.db"
    _db(str(db), tables=[("entries", 5)]).close()
    r = _cli(db, "--run", "--all", "--dry-run")
    ran = [ln.split()[1].rstrip(":") for ln in r.stdout.splitlines() if ln.startswith("→")]
    assert ran == [s.name for s in STAGES]
