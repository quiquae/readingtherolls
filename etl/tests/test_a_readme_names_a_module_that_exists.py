"""A README under data/ that tells a person to run a module names one that exists.

`data/aalt/incoming_pdfs/README.txt` said, from July to 9 November 2026: drop
HathiTrust PDFs here, then run `python3 -m etl.aalt.hathi_ingest`. That
module was deleted on 16 August as deadweight, and the README stayed, so the
one instruction for adding a walled volume pointed at nothing. Of the four
tracked files under data/ that name a module, it was the only dead one.

Asked of tracked files only: docs/ is partly append-only and may name a
module as it was, but a README beside the data is an instruction for today.
"""
import os
import re
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_RUN = re.compile(r"python3? -m (etl(?:\.\w+)+)")


def _instructions():
    po = subprocess.run(["git", "ls-files", "data"], cwd=ROOT, capture_output=True, text=True)
    if po.returncode != 0:
        pytest.skip("not a git checkout")
    for path in po.stdout.split():
        name = os.path.basename(path)
        if name.upper().startswith("README") or name.endswith(".md"):
            yield path


def _exists(module: str) -> bool:
    base = os.path.join(ROOT, *module.split("."))
    return os.path.exists(base + ".py") or os.path.exists(os.path.join(base, "__init__.py"))


def test_every_module_a_data_readme_names_exists():
    named, dead = 0, []
    for path in _instructions():
        with open(os.path.join(ROOT, path), encoding="utf-8", errors="replace") as f:
            for module in set(_RUN.findall(f.read())):
                named += 1
                if not _exists(module):
                    dead.append(f"{path}: {module}")
    assert named >= 4, f"only {named} module names found: has the pattern stopped matching?"
    assert not dead, "instructions naming a module that does not exist:\n" + "\n".join(dead)
