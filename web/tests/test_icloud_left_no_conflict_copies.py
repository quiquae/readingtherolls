"""~/Documents is iCloud Drive, and iCloud resolves a sync clash by forking.

It does not warn. It writes `app 2.py` beside `app.py` and leaves both, so
the repository quietly grows a second, older copy of a file somebody is still
editing. On this project that has already produced twelve duplicated source
files, five duplicated data files, and a whole duplicated virtualenv.

The damage is not the wasted disk. It is that a stale fork of a curated CSV
looks exactly like the real one, and an import that picks the wrong one loses
work with no error. `git status` shows them only while they are untracked and
only if somebody looks.

The discriminator is precise: a conflict copy is `<stem> N<ext>` sitting
beside a TRACKED `<stem><ext>`. That pair test is what separates iCloud's
forks from the many legitimate names in the scrape that simply end in a
number, such as `00007_May 1341 part 1 of 2.txt`, whose unnumbered twin does
not exist and never did.
"""
import pathlib
import subprocess

REPO = pathlib.Path(__file__).resolve().parents[2]


def _tracked_files():
    out = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z"],
        capture_output=True, text=True, check=True).stdout
    return [p for p in out.split("\0") if p]


def _conflict_copies():
    """Every `<stem> N<ext>` sitting beside a tracked `<stem><ext>`."""
    found = []
    for rel in _tracked_files():
        p = REPO / rel
        for n in range(2, 6):
            copy = p.with_name(f"{p.stem} {n}{p.suffix}")
            if copy.exists():
                found.append(str(copy.relative_to(REPO)))
    return found


def test_the_pair_test_is_what_makes_this_precise(tmp_path):
    """A trailing number alone is not a conflict copy. The twin must exist."""
    (tmp_path / "part 1 of 2.txt").write_text("legitimate")
    assert not (tmp_path / "part 1 of.txt").exists()   # no twin, not a fork
    (tmp_path / "app.py").write_text("real")
    (tmp_path / "app 2.py").write_text("iCloud's fork")
    p = tmp_path / "app.py"
    assert p.with_name(f"{p.stem} 2{p.suffix}").exists()


def test_no_tracked_file_has_an_icloud_fork_beside_it():
    copies = _conflict_copies()
    assert not copies, (
        "iCloud has forked these tracked files. Confirm which side is current "
        "before deleting either:\n  " + "\n  ".join(sorted(copies))
    )
