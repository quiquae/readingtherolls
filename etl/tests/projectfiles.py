"""The .py files this project owns, pruned at the directory level.

Shared because the pruning is the whole point and it is easy to get wrong:
`Path.rglob("*.py")` walks into `scripts/ref/.venv`, reads 1,874 vendored
files including a 2.2 MB generated Thrift module, and a source-scanning test
that should take a second takes over ten minutes. Pruning the DIRECTORY is
what makes it fast; filtering the results afterwards does not, because the
walk has already happened.
"""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent

SKIP = {".git", "node_modules", "__pycache__", ".claude", "REF", "work",
        ".venv", "venv", "site-packages", ".mypy_cache", ".pytest_cache"}


def project_py(root: pathlib.Path | None = None):
    """Every .py file under `root` (default: the repo) that we wrote."""
    for dirpath, dirnames, filenames in os.walk(root or ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP]
        for name in filenames:
            if name.endswith(".py"):
                yield pathlib.Path(dirpath) / name
