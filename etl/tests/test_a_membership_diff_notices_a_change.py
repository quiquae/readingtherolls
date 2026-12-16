"""A diff that cannot see a change proves nothing about a refactor.

Phase 1 of the surname-combining work claims to change no family's
membership. That claim is worth exactly as much as the tool that checks
it, so the tool is tested first, on a planted difference.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
TOOL = REPO / "scripts" / "family_membership_diff.py"


def _diff(tmp_path, a, b):
    pa, pb = tmp_path / "a.json", tmp_path / "b.json"
    pa.write_text(json.dumps(a))
    pb.write_text(json.dumps(b))
    return subprocess.run([sys.executable, str(TOOL), "diff", str(pa), str(pb)],
                          capture_output=True, text=True)


def test_identical_snapshots_pass(tmp_path):
    r = _diff(tmp_path, {"mortmr": ["a", "b"]}, {"mortmr": ["a", "b"]})
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_gained_member_is_reported(tmp_path):
    r = _diff(tmp_path, {"mortmr": ["a"]}, {"mortmr": ["a", "b"]})
    assert r.returncode == 1
    assert "mortmr" in r.stdout and "+b" in r.stdout


def test_a_lost_member_is_reported(tmp_path):
    r = _diff(tmp_path, {"mortmr": ["a", "b"]}, {"mortmr": ["a"]})
    assert r.returncode == 1
    assert "-b" in r.stdout


def test_a_whole_family_appearing_or_vanishing_is_reported(tmp_path):
    r = _diff(tmp_path, {"a": ["x"]}, {"b": ["x"]})
    assert r.returncode == 1
    assert "a" in r.stdout and "b" in r.stdout
