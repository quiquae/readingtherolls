"""A pass that takes `--cache DIR` must not open DIR as the corpus.

THE SECOND SHAPE OF THE 21 SEPTEMBER ACCIDENT. `db_from_argv` takes the
first bare word in argv as the database. A pass that grows its own
value-taking flag puts a bare word in argv that is NOT the database, so

    python3 -m etl.reflines --cache data/aalt/tess_cache.nosync corpus.db

opened the cache directory. `etl.twinlines` had it first and was fixed in
place; `etl.reflines` was written from the same pattern a day later and had
it again. So the helper lives in `etl.cli` beside `db_from_argv`, and this
test looks for the NEXT module to grow a flag rather than for these two.

WHAT THIS PINS:

  EVERY PASS THAT READS A FLAG'S VALUE FILTERS ARGV FIRST. Found by reading
  the source, so a module nobody has written yet is covered the day it is.

  THE FILTER DROPS THE VALUE AND NOTHING ELSE, including when the flag is
  last, absent, or repeated.
"""
from __future__ import annotations

import pathlib
import re

import pytest

from etl.cli import db_from_argv, without_flag_values

ETL = pathlib.Path(__file__).resolve().parents[1]
# How a pass in this package reads a flag's value: argv[argv.index(x) + 1].
READS_A_FLAG_VALUE = re.compile(r"argv\.index\([^)]*\)\s*\+\s*1")
# A value the pass immediately casts to a number can only be a number, and
# `db_from_argv(skip_digits=True)` steps over a bare digit already -- which
# is what etl.namefold does and why etl/cli.py has the parameter. A value
# NOT cast is a word, and a word is what db_from_argv reads as the corpus.
READS_A_NUMBER = re.compile(r"int\(\s*argv\[argv\.index\([^)]*\)\s*\+\s*1\s*\]")
FILTERS = ("without_flag_values", "corpus_arg")


def _passes_that_read_a_flag_value():
    """Passes reading a flag value that is not a number: the ones at risk."""
    out = []
    for p in sorted(ETL.glob("*.py")):
        src = p.read_text()
        if "db_from_argv" not in src:
            continue
        reads = len(READS_A_FLAG_VALUE.findall(src))
        numbers = len(READS_A_NUMBER.findall(src))
        if reads > numbers:
            out.append((p.name, src))
    return out


def test_this_check_found_some_passes_to_check():
    """A check that matched nothing would pass in silence."""
    got = _passes_that_read_a_flag_value()
    print(f"passes reading a flag's value: {[n for n, _ in got]}")
    assert got, "no pass reads a flag's value: this test has stopped matching"


@pytest.mark.parametrize("name,src", _passes_that_read_a_flag_value(),
                         ids=lambda v: v if isinstance(v, str) and
                         v.endswith(".py") else "")
def test_a_pass_with_flags_filters_argv_before_reading_the_corpus(name, src):
    assert any(f in src for f in FILTERS), (
        f"{name} reads a flag's VALUE and hands raw argv to db_from_argv, so"
        f" `--cache DIR corpus.db` opens DIR as the corpus")


# ------------------------------------------------- the filter itself ---

FLAGS = ("--cache", "--out", "--limit")


def test_the_value_is_dropped_and_the_database_kept():
    argv = ["--cache", "data/x", "corpus.db", "--limit", "5"]
    assert without_flag_values(argv, FLAGS) == ["--cache", "corpus.db",
                                                "--limit"]
    assert db_from_argv(without_flag_values(argv, FLAGS),
                        required=True) == "corpus.db"


def test_the_database_first_still_works():
    argv = ["corpus.db", "--cache", "data/x"]
    assert db_from_argv(without_flag_values(argv, FLAGS),
                        required=True) == "corpus.db"


def test_a_flag_with_no_value_drops_nothing_after_it():
    assert without_flag_values(["corpus.db", "--out"], FLAGS) == \
        ["corpus.db", "--out"]


def test_a_repeated_flag_drops_both_values():
    argv = ["--out", "a", "--out", "b", "corpus.db"]
    assert db_from_argv(without_flag_values(argv, FLAGS),
                        required=True) == "corpus.db"


def test_an_unknown_flags_value_is_left_alone():
    """Only the flags a pass declares; anything else is still a bare word."""
    assert without_flag_values(["--other", "thing"], FLAGS) == \
        ["--other", "thing"]
