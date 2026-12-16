"""Two facts this project relies on that nothing was asking.

Both were measured true on 25 November, and neither is true by construction --
each holds because of how the data happens to be shaped, so each can stop
being true without anything failing. That is the whole category: not a bug, but
a belief with no check under it.

1. `cached_pages` spans a GAP in the cached leaves. Five passes read pages
   through it as WITNESSES (`etl.regnalturnover`, `etl.collapsedday`,
   `etl.writdate`, `etl.membranes`, `etl.regnalmisread`) and it is named in 16
   files. It globs the leaves and walks `range(max + 1)`, so a hole is an empty
   page rather than a stop -- unlike `retry_low_conf`, which walks until the
   first missing TSV and would stop dead at one. Measured over the 130,827
   cached TSVs, 3 of 150 volumes in the `eng` cache HAVE such a hole:
   `descriptivecatal02grea`'s first is at leaf 2 with 443 cached pages after
   it, `calendarofentrie11grea`'s at leaf 477 with 264 after, and
   `bwb_KU-435-818`'s at leaf 815 with 170 after. So a reader that stopped at
   the gap would lose 443 pages of a volume this corpus holds, and nothing
   would say so.

2. A volume's entries AGREE on `source` and `source_url`. `etl.provenance`
   takes both from one arbitrary entry (`SELECT e.source ... WHERE
   e.volume_id = v.id LIMIT 1`, four times, with no ORDER BY), which is right
   only while every entry of a volume carries the same two values. Measured on
   the served corpus: 0 volumes disagree. An ingest that mixed two scans of one
   book into one volume would make that `LIMIT 1` report whichever row SQLite
   reached first.
"""
from __future__ import annotations

import os
import sqlite3

import pytest

from etl.aalt import ocr_tesseract as ot


def test_cached_pages_sees_the_pages_after_a_gap(tmp_path):
    """A hole in the cached leaves must be an empty page, never a stop."""
    cache = tmp_path / "cache"
    cache.mkdir()
    ident = "gapped_volume"
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"

    def write(leaf: int, word: str):
        p = ot.tsv_path(ident, leaf, str(cache), ot.LANG)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(header)
            fh.write(f"5\t1\t1\t1\t1\t1\t10\t10\t50\t20\t96\t{word}\n")

    # leaf 0, then a HOLE at 1 and 2, then leaves 3 and 4
    write(0, "first")
    write(3, "after")
    write(4, "last")

    pages = ot.cached_pages(ident, str(cache))
    assert pages is not None, "a cache holding leaves read as holding none"
    assert len(pages) == 5, (
        f"cached_pages returned {len(pages)} pages for leaves 0,3,4: it stopped"
        " at the gap instead of spanning it. `descriptivecatal02grea` has its"
        " first gap at leaf 2 with 443 cached pages after it.")
    assert [p[2] for p in pages] == [0, 1, 2, 3, 4]
    assert pages[0][0], "leaf 0 came back empty"
    assert not pages[1][0] and not pages[2][0], "the gap should be empty pages"
    assert pages[3][0] and pages[4][0], (
        "the pages AFTER the gap came back empty: they are the 443 that a"
        " walking reader loses")


def test_the_walking_reader_is_the_one_that_stops():
    """`retry_low_conf` walks until a gap; keep that fact visible.

    It is safe only because nothing in the pipeline calls it -- named in one
    other file, its own test. If it is ever wired into a pass, the 3 volumes
    with holes lose every page after the first one.
    """
    import ast
    src = open(ot.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    lines = src.split("\n")
    walkers = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.FunctionDef):
            continue
        body = "\n".join(lines[n.lineno - 1:(n.end_lineno or n.lineno)])
        if "while True" in body and "break" in body and "_leaf" in body:
            walkers.append(n.name)
    assert walkers == ["retry_low_conf"], (
        "the set of functions that walk the cache until a gap has changed:"
        f" {walkers}. Each one stops dead at a hole, and 3 of 150 volumes in"
        " the eng cache have one. `cached_pages` globs instead, which is why"
        " the 16 files that read pages through it are safe.")


def _served():
    """The served corpus by this project's own convention, not the cwd.

    `data/` is not code and a worktree does not carry the databases, so a
    cwd-relative path skips silently from anywhere but the main checkout --
    which is a check that never runs. Resolved from this file, as
    `test_a_latin_volume_says_so.py` does, plus `ROLLS_DB` when set.
    """
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    for p in (os.environ.get("ROLLS_DB") or "",
              os.path.join(root, "data", "db.nosync", "rolls_public_demo.db"),
              os.path.join(root, "data", "rolls_current.db")):
        if p and os.path.exists(p) and os.path.getsize(p) > 1_000_000:
            return p
    return None


def test_a_volumes_entries_agree_on_their_source():
    """`etl.provenance` reads both from one arbitrary row, four times.

    Measured on the served corpus 25 November: 0 volumes disagree.
    """
    db = _served()
    if not db:
        pytest.skip("the served corpus is not on this machine")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = conn.execute("""
        select v.volume_code, count(distinct e.source) ns,
               count(distinct e.source_url) nu, count(*) n
          from entries e join volumes v on v.id = e.volume_id
         group by e.volume_id having ns > 1 or nu > 1
         order by nu desc""").fetchall()
    assert not rows, (
        "volumes whose entries disagree on source or source_url:\n  "
        + "\n  ".join(f"{vc}: {ns} sources, {nu} urls over {n:,} entries"
                      for vc, ns, nu, n in rows[:10])
        + "\n\n`etl.provenance` takes a volume's source and source_url from"
          " one row with `LIMIT 1` and no ORDER BY, so for these volumes it"
          " reports whichever row SQLite reaches first. Either the ingest"
          " mixed two scans of one book, or provenance needs to say which"
          " source it means.")
