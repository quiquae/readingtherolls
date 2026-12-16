"""The top-fifty heads get a parent, and nothing else moves.

The fault this guards is the one etl.foldheads found the hard way: a pass
changes taxonomy and leaves taxonomy_closure behind, so /tag/ireland reports
"0 entries" over 2,727 of them. Every assertion here is about the closure and
about entry_tag being untouched, not about the parents being tasteful.
"""
import csv
import sqlite3

import pytest

from etl import subjectparents
from etl.taxonomy import build, rebuild_closure


def _corpus():
    """The real hand-built tree, plus the flat index heads the file names."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    build(c)
    c.executescript(
        "CREATE TABLE IF NOT EXISTS entry_tag (entry_id INTEGER, tag_id TEXT,"
        " basis TEXT, source TEXT, confidence TEXT);")
    rows = subjectparents.decisions()
    heads = [r for r in rows if r["verdict"] != "create"]
    for i, r in enumerate(heads):
        c.execute("INSERT INTO taxonomy (tag_id, parent_id, facet, label,"
                  " depth, n_entries, kind) VALUES (?,NULL,'subject',?,0,?,'leaf')",
                  (r["tag_id"], r["label"], int(r["entries"] or 0)))
        c.execute("INSERT INTO entry_tag (entry_id, tag_id, basis, source,"
                  " confidence) VALUES (?,?,'index','index-stated','stated')",
                  (1000 + i, r["tag_id"]))
    rebuild_closure(c)
    return c, heads


def test_every_named_parent_exists_so_no_head_is_left_dangling():
    c, _ = _corpus()
    p = subjectparents.plan(c, subjectparents.decisions())
    assert p["absent"] == []
    assert len(p["moves"]) + len(p["refused"]) + len(p["already"]) == 52
    subjectparents.apply(c, p)
    orphans = c.execute(
        "SELECT tag_id FROM taxonomy t WHERE t.parent_id IS NOT NULL AND"
        " NOT EXISTS (SELECT 1 FROM taxonomy p WHERE p.tag_id=t.parent_id)"
    ).fetchall()
    assert [r["tag_id"] for r in orphans] == []


def test_a_parented_head_still_reaches_its_own_entries():
    """The foldheads fault: the node moves, the closure does not, the page empties."""
    c, _ = _corpus()
    before = c.execute(
        "SELECT count(DISTINCT et.entry_id) FROM entry_tag et JOIN"
        " taxonomy_closure cl ON cl.descendant=et.tag_id WHERE cl.ancestor='pardon'"
    ).fetchone()[0]
    subjectparents.apply(c, subjectparents.plan(c, subjectparents.decisions()))
    after = c.execute(
        "SELECT count(DISTINCT et.entry_id) FROM entry_tag et JOIN"
        " taxonomy_closure cl ON cl.descendant=et.tag_id WHERE cl.ancestor='pardon'"
    ).fetchone()[0]
    assert before == after == 1


def test_the_new_parent_now_gathers_what_it_was_given():
    c, _ = _corpus()
    subjectparents.apply(c, subjectparents.plan(c, subjectparents.decisions()))
    kids = {r["tag_id"] for r in c.execute(
        "SELECT descendant AS tag_id FROM taxonomy_closure"
        " WHERE ancestor='chancery-instrument' AND depth>0")}
    assert {"pardon", "writ", "letters", "privy-seal"} <= kids
    # and it rolls up to its facet, so /tag/admin reaches the pardons
    assert c.execute(
        "SELECT count(*) FROM taxonomy_closure WHERE ancestor='admin'"
        " AND descendant='pardon'").fetchone()[0] == 1


def test_a_refused_head_keeps_its_place_at_the_top():
    """13 heads are deliberately left flat. A refusal is a decision, not a gap."""
    c, _ = _corpus()
    subjectparents.apply(c, subjectparents.plan(c, subjectparents.decisions()))
    for tid in ("gascony", "ireland", "badelesmere", "judicio", "marriage"):
        row = c.execute("SELECT parent_id, depth FROM taxonomy WHERE tag_id=?",
                        (tid,)).fetchone()
        assert row["parent_id"] is None and row["depth"] == 0, tid


def test_every_refusal_says_why():
    for r in subjectparents.decisions():
        if r["verdict"] == "no-parent":
            assert len(r["note"].strip()) > 12, r["tag_id"]


def test_nothing_in_the_file_makes_a_cycle():
    c, _ = _corpus()
    subjectparents.apply(c, subjectparents.plan(c, subjectparents.decisions()))
    assert c.execute("SELECT count(*) FROM taxonomy WHERE tag_id=parent_id"
                     ).fetchone()[0] == 0
    # depth is finite and small: facet > branch > head is three
    assert c.execute("SELECT max(depth) FROM taxonomy").fetchone()[0] <= 4


def test_the_pass_never_touches_a_tag_row():
    c, _ = _corpus()
    before = c.execute("SELECT count(*) FROM entry_tag").fetchone()[0]
    subjectparents.apply(c, subjectparents.plan(c, subjectparents.decisions()))
    assert c.execute("SELECT count(*) FROM entry_tag").fetchone()[0] == before


def test_running_it_twice_changes_nothing_the_second_time():
    c, _ = _corpus()
    subjectparents.apply(c, subjectparents.plan(c, subjectparents.decisions()))
    p2 = subjectparents.plan(c, subjectparents.decisions())
    assert p2["creates"] == [] and p2["moves"] == []


def test_a_rejected_row_is_not_applied():
    rows = subjectparents.decisions()
    n_all = len(list(csv.DictReader(open(subjectparents.DECISIONS, encoding="utf-8"))))
    assert len(rows) == n_all       # nothing is rejected today
    c, _ = _corpus()
    veto = [dict(r, status="rejected") if r["tag_id"] == "pardon" else r
            for r in rows]
    kept = [r for r in veto
            if (r.get("status") or "").lower() not in subjectparents.SKIP_STATUS]
    p = subjectparents.plan(c, kept)
    assert "pardon" not in [m[2] for m in p["moves"]]


def test_every_node_can_still_find_itself():
    """A closure rebuild that loses a self-row empties every tag page at once."""
    c, _ = _corpus()
    subjectparents.apply(c, subjectparents.plan(c, subjectparents.decisions()))
    assert c.execute(
        "SELECT count(*) FROM taxonomy t WHERE NOT EXISTS (SELECT 1 FROM"
        " taxonomy_closure cl WHERE cl.ancestor=t.tag_id AND"
        " cl.descendant=t.tag_id)").fetchone()[0] == 0
