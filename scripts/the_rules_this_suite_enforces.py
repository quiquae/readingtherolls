#!/usr/bin/env python3
"""The rules this suite enforces, read off the suite itself.

A lesson learned twice is a lesson that was not written down anywhere a later
session would look. This project's answer is a test that states a repo-wide
invariant and interrogates every future file for it, so the rule is enforced
rather than remembered: `test_caps_are_backstops` refuses an unclassified
numeric cap, `test_one_ia_url_builder` refuses a hand-built Archive URL,
`test_a_name_is_read_not_guessed` refuses a name that could have been read.

Those rules were invisible. Nothing listed them, so a session could only find
one by tripping it -- which is how three of them were found on 24-25 November,
each catching code written minutes earlier in the same session.

This prints them, read from the test files, never hand-maintained: a rule that
is renamed or deleted changes this output the same day. It is the index, not a
second copy.

    python3 scripts/the_rules_this_suite_enforces.py [--all] [--json]

A rule here is a test file whose docstring records the incident that caused it
(`etl/cli.py`'s convention, applied to checks) AND which reads more of the
project than its own fixtures -- it scans files, walks modules, or queries the
corpus. A test that only exercises one function is a test, not a rule.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUITES = ("web/tests", "etl/tests", "etl/aalt/tests")

# A rule reads the project, not just its own fixture.
READS_THE_PROJECT = re.compile(
    r"\bglob\.glob\b|\bos\.walk\b|\brglob\b|\biter_modules\b|\bwalk_packages\b"
    r"|\bProject\b.*\bfiles\b|\bopen\(.*__file__|\bsqlite3\.connect\b"
    r"|\bimportlib\b|\bast\.parse\b|\binspect\.getsource\b")

# A docstring that records an incident carries a measured number or a
# counterfactual, in this project's own idiom.
RECORDS_AN_INCIDENT = re.compile(
    r"\bwould have\b|\bsilently\b|\bmeasured\b|\bexited 0\b|\bread as\b"
    r"|\bnothing (failed|said so)\b|\bthe fault this file exists to catch\b"
    r"|\breported OK\b|\bnobody (had )?(looked|classified)\b", re.I)


def one_line(doc: str) -> str:
    """The rule, as its docstring's first sentence states it."""
    first = doc.strip().split("\n\n")[0]
    first = " ".join(first.split())
    first = re.sub(r"\s+", " ", first)
    if len(first) > 150:
        cut = first[:150].rsplit(" ", 1)[0]
        first = cut + "..."
    return first


def rules(include_all: bool = False) -> list[dict]:
    out = []
    for suite in SUITES:
        d = os.path.join(ROOT, suite)
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            if not (name.startswith("test_") and name.endswith(".py")):
                continue
            path = os.path.join(d, name)
            try:
                src = open(path, encoding="utf-8").read()
                tree = ast.parse(src)
            except (OSError, SyntaxError):
                continue
            doc = ast.get_docstring(tree) or ""
            if not doc:
                continue
            reads = bool(READS_THE_PROJECT.search(src))
            incident = bool(RECORDS_AN_INCIDENT.search(doc))
            if not include_all and not (reads and incident):
                continue
            tests = [n.name for n in ast.walk(tree)
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and n.name.startswith("test_")]
            out.append({
                "file": f"{suite}/{name}",
                "rule": one_line(doc),
                "tests": len(tests),
                "reads_the_project": reads,
                "records_an_incident": incident,
            })
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true",
                    help="every test file with a docstring, not only the rules")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    found = rules(a.all)
    total = sum(len([n for n in os.listdir(os.path.join(ROOT, s))
                     if n.startswith("test_") and n.endswith(".py")])
                for s in SUITES if os.path.isdir(os.path.join(ROOT, s)))
    if a.json:
        print(json.dumps({"total_test_files": total, "rules": found}, indent=2))
        return 0

    for r in found:
        print(f"\n  {r['file']}  ({r['tests']} tests)")
        print(f"      {r['rule']}")
    kind = "test files with a docstring" if a.all else "repo-wide rules"
    print(f"\n  {len(found)} {kind}, of {total} test files")
    if not found:
        print("  NOTHING MATCHED — the patterns have stopped matching, which is"
              " a fault in this script, not an empty suite")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
