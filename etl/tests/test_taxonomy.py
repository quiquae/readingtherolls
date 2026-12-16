"""The SKOS tree builds, rolls up, and never cycles."""
import sqlite3

from etl.taxonomy import build, BRANCHES, LEAF_PARENT


def _built():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    return c, build(c)


def test_the_tree_builds_without_orphans_or_cycles():
    c, n = _built()
    assert n["orphans"] == []
    assert n["max_depth"] >= 3          # offence > violent > homicide > murder
    # no node is its own parent
    assert c.execute("SELECT count(*) FROM taxonomy WHERE tag_id=parent_id").fetchone()[0] == 0


def test_a_search_for_a_branch_rolls_up_its_descendants():
    c, _ = _built()
    # theft-grp must reach highway-robbery (two levels down)
    got = {r["descendant"] for r in c.execute(
        "SELECT descendant FROM taxonomy_closure WHERE ancestor='theft-grp'")}
    assert {"robbery", "highway-robbery", "larceny-theft", "burglary"} <= got


def test_the_offence_facet_reaches_murder_at_depth_three():
    c, _ = _built()
    d = c.execute("SELECT depth FROM taxonomy WHERE tag_id='murder'").fetchone()["depth"]
    assert d == 3
    # and murder rolls all the way up to the offence facet
    anc = {r["ancestor"] for r in c.execute(
        "SELECT ancestor FROM taxonomy_closure WHERE descendant='murder'")}
    assert {"murder", "homicide-grp", "violent-offence", "offence"} <= anc


def test_a_leaf_that_shares_its_facets_name_does_not_self_parent():
    """pilgrimage, jewry, university are both a facet and a leaf label."""
    c, _ = _built()
    for tid in ("pilgrimage", "jewry", "university"):
        row = c.execute("SELECT parent_id FROM taxonomy WHERE tag_id=?", (tid,)).fetchone()
        assert row and row["parent_id"] != tid
