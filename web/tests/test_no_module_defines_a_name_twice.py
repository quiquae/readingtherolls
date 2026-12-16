"""No module defines the same top-level function or class twice.

The second definition silently replaces the first. On 12 December 2026 a new
`web.spine.subject_counts(conn)` replaced the existing
`subject_counts(series)`, and every family page answered 500; the suite
found it only because one test reached a family page. And
`scripts/walk_the_site.py` held `strip_quoted` twice, pasted, so an edit to
the first would have changed nothing.
"""
from __future__ import annotations

import ast
import collections
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
TREES = ("web", "etl", "scripts", "db")


def _modules():
    for tree in TREES:
        for p in sorted((ROOT / tree).rglob("*.py")):
            if "tests" not in p.parts:
                yield p


def test_no_module_defines_a_name_twice():
    twice, seen = [], 0
    for p in _modules():
        seen += 1
        lines = collections.defaultdict(list)
        for node in ast.parse(p.read_text(encoding="utf-8")).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
                lines[node.name].append(node.lineno)
        twice += [f"{p.relative_to(ROOT)}: {name} at lines {at}"
                  for name, at in lines.items() if len(at) > 1]
    assert seen > 300, f"only {seen} modules found; the walk has stopped matching"
    assert not twice, "a later definition replaces an earlier one:\n  " + "\n  ".join(twice)
