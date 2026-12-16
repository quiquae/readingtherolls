"""`--help` may not run a pass, and certainly not against the served corpus.

WHAT THIS IS FOR, in the words of the day it happened. Sixteen passes read
their database as

    db = next((a for a in argv if not a.startswith("--")),
              "data/rolls_current.db")

and `data/rolls_current.db` is a symlink to what the public site serves. The
generator skips anything starting with `--`, so `--help` is not an argument,
so there is "no argument", so the default is used -- and the pass RUNS,
WRITING, against production.

`python3 -m etl.taxonomy --help` was typed on 21 September 2026 to read the
module's usage. It rebuilt the live taxonomy from 6,115 nodes to 131 and its
closure from 6,304 rows to 320; /tag/murage and /tag/ireland were 404 within
the second; it printed a summary and exited 0. A guard went on that one
module the same day and the other fifteen kept the same three lines. This
test is the guard on the CLASS, which is what should have gone on first.

Two rules, and the second is the one that bites:

  1. No module resolves its database from argv by hand. `etl.cli.db_from_argv`
     asks for help FIRST, so a help flag can never be read as "nothing was
     given, use production".
  2. Every module that has a `main` taking argv answers a help flag by
     exiting, having opened nothing. Asked of the real modules, by running
     them, because rule 1 can be satisfied by an import that is never called.
"""
import importlib
import pkgutil
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
ETL = ROOT / "etl"

# The idiom itself. `etl/cli.py` quotes it in its own docstring to explain
# what it replaced, and `etl/tests/` may quote it for the same reason.
BY_HAND = re.compile(r"^(?!\s*#).*next\(\(a for a in argv if not a\.startswith",
                     re.M)

ALLOWED_TO_QUOTE_IT = {"cli.py"}


def _modules():
    for p in sorted(ETL.glob("*.py")):
        if p.name.startswith("_"):
            continue
        yield p


def test_no_module_resolves_its_database_by_hand():
    bad = []
    for p in _modules():
        if p.name in ALLOWED_TO_QUOTE_IT:
            continue
        src = p.read_text(errors="replace")
        # a docstring is prose, not code: only look outside triple quotes
        code = re.sub(r'(?s)""".*?"""', "", src)
        if BY_HAND.search(code):
            bad.append(f"etl/{p.name}")
    assert not bad, (
        "these resolve the corpus from argv by hand, so `--help` is read as"
        " 'no argument given, use the served corpus':\n  "
        + "\n  ".join(bad)
        + "\n\nUse etl.cli.db_from_argv(argv, USAGE, default=...), which asks"
          " for help before it resolves anything.")


def _has_argv_main(p: Path) -> bool:
    src = p.read_text(errors="replace")
    return bool(re.search(r"^def main\(argv", src, re.M)) and \
        "__main__" in src


HELP_CALLABLE = [p.stem for p in ETL.glob("*.py")
                 if not p.name.startswith("_") and _has_argv_main(p)]


def test_the_scan_found_the_modules():
    """A list that has gone empty would pass every test below in silence."""
    assert len(HELP_CALLABLE) >= 10, HELP_CALLABLE


@pytest.mark.parametrize("mod", sorted(HELP_CALLABLE))
def test_help_exits_without_touching_a_corpus(mod):
    """Run it for real. An import-time guard that main() never calls is not
    a guard, and this is the only way to tell the difference."""
    r = subprocess.run([sys.executable, "-m", f"etl.{mod}", "--help"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode in (0, 2), (
        f"etl.{mod} --help exited {r.returncode}: it did something other than"
        f" print its usage.\nstdout: {r.stdout[:400]}\nstderr: {r.stderr[:400]}")
    said = (r.stdout + r.stderr).lower()
    assert ("usage" in said or "required" in said or "database" in said), (
        f"etl.{mod} --help printed no usage, so it is not clear it stopped"
        f" rather than ran:\n{(r.stdout + r.stderr)[:400]}")


def test_the_shared_reader_refuses_a_help_flag_before_any_default():
    from etl.cli import HELP_FLAGS, SERVED, db_from_argv
    assert "--help" in HELP_FLAGS and "-h" in HELP_FLAGS
    for flag in ("-h", "--help", "help", "--usage"):
        with pytest.raises(SystemExit) as e:
            db_from_argv([flag], "usage: x", default=SERVED)
        assert e.value.code == 0
    # and a real argument, and a real default, still work
    assert db_from_argv(["data/x.db", "--dry-run"]) == "data/x.db"
    assert db_from_argv(["--dry-run"], default="data/y.db") == "data/y.db"
    with pytest.raises(SystemExit) as e:
        db_from_argv([], required=True)
    assert e.value.code == 2
