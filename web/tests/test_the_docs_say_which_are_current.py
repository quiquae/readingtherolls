"""Every document in docs/ is filed as live reference or as a dated record.

A measured sweep on 13 September 2026 found 83 references in docs/ to files
that no longer exist. Every one was in a dated record and none was in a live
reference document, which is the right outcome: an audit written on 6 August
that names `dim_person.html` is correct, because the file existed when it was
written. Editing the record to name today's template would make it a worse
record.

What was missing was the label. With 38 documents and no index, a reader had
no way to tell a description of the site now from a snapshot of the site then,
and the only way to find out was to notice that a filename was wrong.

`docs/README.md` is that index. This keeps it honest: a document nobody filed
is invisible in exactly the way the whole problem was invisible, so adding a
document without adding its row fails here.

When this fails, add the row. If you cannot say which list it belongs in, it
is a dated record: put the date in its first line and file it below.
"""
from __future__ import annotations

import pathlib

DOCS = pathlib.Path(__file__).resolve().parents[2] / "docs"
INDEX = DOCS / "README.md"


def test_the_index_exists():
    assert INDEX.exists(), "docs/README.md is the index of docs/"


def test_every_document_is_filed():
    text = INDEX.read_text()
    missing = sorted(
        p.name for p in DOCS.glob("*.md")
        if p.name != "README.md" and p.name not in text)
    assert not missing, (
        f"{len(missing)} document(s) in docs/ are in no list in "
        f"docs/README.md, so nothing says whether they are still true: "
        f"{missing}")


def test_the_index_names_nothing_that_is_gone():
    """The other direction. A row for a deleted document sends a reader
    looking for a file that is not there, which is the same fault wearing
    the opposite coat."""
    text = INDEX.read_text()
    named = {line.split("`")[1] for line in text.splitlines()
             if line.startswith("| `") and "`" in line[3:]}
    gone = sorted(n for n in named
                  if n.endswith(".md") and not (DOCS / n).exists())
    assert not gone, f"docs/README.md lists documents that do not exist: {gone}"


def test_both_lists_are_populated():
    """A guard on the guard: if the headings are ever renamed, the two tests
    above still pass over an index that files everything under one heading,
    which would quietly lose the distinction they exist to keep."""
    text = INDEX.read_text()
    for heading in ("## Live reference", "## Dated records"):
        assert heading in text, f"docs/README.md has lost its {heading!r} list"
    live, _, dated = text.partition("## Dated records")
    live = live.partition("## Live reference")[2]
    assert live.count("| `") >= 5, "the live reference list is empty"
    assert dated.count("| `") >= 5, "the dated records list is empty"
