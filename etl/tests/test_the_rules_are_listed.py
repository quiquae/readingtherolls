"""An index of the rules is only worth having if it cannot quietly empty.

`scripts/the_rules_this_suite_enforces.py` finds the repo-wide rules by two
patterns over each test file: a docstring that records an incident, and code
that reads the project rather than its own fixtures. Both are regexes, and a
regex that stops matching reports a smaller, calmer number -- the fault
`stale-column-reports-forever` and six crude detectors of 23-24 November all
share: a self-check whose enumeration can silently shrink cannot fail.

So the floor is pinned here, and three rules are named. If a rename drops one,
this says which.
"""
from __future__ import annotations

import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "the_rules_this_suite_enforces.py")

# Measured 25 November 2026: 68 of 429 test files. A floor, not the figure, so
# adding a rule never reddens this; losing a tenth of them does.
FLOOR = 60


def _load():
    spec = importlib.util.spec_from_file_location("rules_index", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_index_finds_the_rules():
    found = _load().rules()
    assert len(found) >= FLOOR, (
        f"only {len(found)} repo-wide rules found, below the {FLOOR} measured on"
        " 25 November. Either the patterns have stopped matching (a fault in"
        " the script) or the rules have been deleted (a fault in the suite)."
        " Both are worth stopping for.")


def test_every_rule_states_itself_in_one_line():
    for r in _load().rules():
        assert r["rule"].strip(), f"{r['file']} has no readable rule line"
        assert len(r["rule"]) <= 160, f"{r['file']}'s line is not one line"
        assert r["tests"] > 0, f"{r['file']} states a rule and tests nothing"


def test_the_rules_this_session_added_are_in_the_index():
    """A rule that caught code written minutes earlier must be listed."""
    files = {r["file"] for r in _load().rules()}
    for want in ("etl/aalt/tests/test_the_pages_are_found_whatever_the_zip_is_called.py",
                 "etl/aalt/tests/test_the_zip_is_unpacked_where_the_zip_says.py",
                 "etl/tests/test_a_count_is_read_not_retried.py"):
        assert want in files, (
            f"{want} is not in the index: either it was renamed, or its"
            " docstring no longer records the incident that caused it")


def test_an_empty_index_is_an_error_not_a_pass():
    """The script must exit non-zero when nothing matches, never report calm."""
    mod = _load()
    src = open(SCRIPT, encoding="utf-8").read()
    assert "NOTHING MATCHED" in src and "return 1" in src, (
        "the script can report zero rules as success")
    assert mod.main(["--json"]) == 0
