"""No "app 2.py" beside app.py.

This working tree lives under ~/Documents, which is an iCloud Drive folder, so
`fileproviderd` has every file in it open. When two writers touch one file, or
a sync lands while a build is writing, iCloud resolves it by keeping both and
naming the loser "app 2.py".

Five of those were sitting in the tree: web/app 2.py, web/analytics 2.py,
etl/network 2.py, etl/aalt/acquire 2.py and a copy of a test. All five were
stale, none was imported, and none was tracked, so nothing was using them. The
harm was to reading: a grep for a function found it twice, in two versions,
and the wrong one looked as real as the right one. That is expensive in a
project whose recurring bug is a fix landing in the copy nothing calls.

They are gitignored, and this fails if any appear, because ignoring them hides
them from git and not from grep.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
# "app 2.py", "map 3.html": a space, digits, extension. Distinct from a real
# name with a number in it, which does not have the space ("etl/aalt/pass2.py").
CONFLICT = re.compile(r" \d+\.(py|html|css|js|md|csv|json)$")
SKIP = {".git", "node_modules", "__pycache__", ".venv", "data"}


def test_no_icloud_conflict_copies_in_the_tree():
    found = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*")
             if p.is_file() and CONFLICT.search(p.name)
             and not SKIP & set(p.parts)]
    assert not found, (
        "iCloud conflict copies in the tree:\n  " + "\n  ".join(found)
        + "\n\nDelete them: the original is authoritative. If one holds work,"
          " diff it first, because the copy is usually the older side.")
