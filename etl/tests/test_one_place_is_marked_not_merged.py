"""A place listed twice is marked, not merged — and the index says which.

The candidate finder is identical coordinates and the arbiter is the
editors' printed index, and neither works alone. What is guarded here is
the three cases that prove it, because each of them would be got wrong by
a rule made of the other two tests:

  * `Westminister` at Westminster's exact coordinate, a spelling the
    editors never set as a headword. Folded.
  * `Elham` at Eltham's exact coordinate. Two real villages in Kent about
    fifty miles apart that the geocoder put on one dot; the names score
    0.909, so a coordinate-plus-string rule publishes the claim that one
    is a misreading of the other, on 34 entries. The index names both.
    Refused.
  * `Windsor Park` at Windsor's exact coordinate, a name the editors never
    set either — so the index is silent, and silence is foldable. The name
    test is the only thing between it and a fold.

And the refusal the pass makes about itself: an empty index makes every
pair `index-silent`, which is foldable, so a corpus without a harvested
index folds NOTHING rather than folding everything.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl.io import ACTED, PROPOSED
from etl.placefold import (EmptyEvidence, coordinate_clusters, fold_verdicts,
                           ledger_rows, marks, name_fold, write_marks)

WESTMINSTER = (51.50098, -0.126143)
ELTHAM = (51.45, 0.052)
WINDSOR = (51.479834, -0.610484)
BATTLE = (50.916667, 0.483333)


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript(
        "CREATE TABLE locations (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " canonical_name TEXT NOT NULL, county TEXT, latitude REAL,"
        " longitude REAL, entry_count INTEGER DEFAULT 0);"
        "CREATE TABLE printed_index (id INTEGER PRIMARY KEY, headword TEXT,"
        " entry_type TEXT, county TEXT, see TEXT);")
    places = [
        ("westminster", "Westminster", "Middlesex", *WESTMINSTER, 182931),
        ("westminister", "Westminister", "Greater London", *WESTMINSTER, 82),
        ("eltham", "Eltham", "Kent", *ELTHAM, 2505),
        ("elham", "Elham", "Kent", *ELTHAM, 34),
        ("windsor", "Windsor", "Berkshire", *WINDSOR, 11369),
        ("windsor-park", "Windsor Park", "Berkshire", *WINDSOR, 24),
        ("battle", "Battle", "Sussex", *BATTLE, 21),
        ("basingstoke", "Basingstoke", "Sussex", *BATTLE, 7),
        ("york", "York", "Yorkshire", 53.96, -1.08, 4000),
    ]
    c.executemany("INSERT INTO locations (slug, canonical_name, county,"
                  " latitude, longitude, entry_count) VALUES (?,?,?,?,?,?)",
                  places)
    # The editors' own headwords. Westminister and Windsor Park are absent
    # from it on purpose: the editors never set either as a place.
    heads = ([("Westminster", "Middlesex")] * 12
             + [("Eltham", "Kent")] * 42 + [("Elham", "Kent")] * 24
             + [("Windsor", "Berkshire")] * 27
             + [("Battle", "Sussex")] * 22
             + [("Basingstoke", "Hants")] * 17)
    c.executemany("INSERT INTO printed_index (headword, entry_type, county)"
                  " VALUES (?,'place',?)", heads)
    c.commit()
    return c


def folded_slugs(conn, **kw):
    folds, _ = fold_verdicts(conn, **kw)
    return {f["variant_slug"]: f["head_slug"] for f in folds}


# ---------------------------------------------------------------------------
# The candidate finder
# ---------------------------------------------------------------------------
def test_the_finder_sees_every_shared_coordinate_and_says_how_many(conn):
    total, cl = coordinate_clusters(conn)
    assert total == 9, "a finder that stopped seeing the corpus must say so"
    assert len(cl) == 4
    # largest record first, so the head is the attested one; clusters
    # ordered by how many entries are adrift on the smaller records
    assert [c["records"][0]["canonical_name"] for c in cl] == [
        "Westminster", "Eltham", "Windsor", "Battle"]


def test_a_place_on_its_own_dot_is_not_a_candidate(conn):
    _, cl = coordinate_clusters(conn)
    assert "york" not in {r["slug"] for c in cl for r in c["records"]}


# ---------------------------------------------------------------------------
# The three tests, each refusing what the others admit
# ---------------------------------------------------------------------------
def test_a_spelling_the_editors_never_set_is_folded(conn):
    assert folded_slugs(conn)["westminister"] == "westminster"


def test_two_real_villages_on_one_dot_are_not_folded(conn):
    """Elham is not a misreading of Eltham. The coordinate says one place and
    the names score 0.909; only the index knows the editors set both."""
    assert "elham" not in folded_slugs(conn)
    _, refused = fold_verdicts(conn)
    r = next(x for x in refused if x["variant_slug"] == "elham")
    assert r["verdict"] == "contested"


def test_a_longer_name_at_the_same_dot_is_not_folded(conn):
    """The index is silent about Windsor Park, and silence is foldable. The
    name test is what stands between it and a fold."""
    assert "windsor-park" not in folded_slugs(conn)
    _, refused = fold_verdicts(conn)
    r = next(x for x in refused if x["variant_slug"] == "windsor-park")
    assert r["one_name"] is False and r["verdict"] == "index-silent"


def test_two_different_names_on_one_dot_are_not_folded(conn):
    assert "basingstoke" not in folded_slugs(conn)


def test_a_curators_veto_refuses_a_fold_the_rules_make(conn):
    """The preventing direction acts at any status (decision 5)."""
    assert "westminister" in folded_slugs(conn)
    assert "westminister" not in folded_slugs(
        conn, vetoed={("westminister", "westminster")})


# ---------------------------------------------------------------------------
# What the pass refuses to do to itself
# ---------------------------------------------------------------------------
def test_a_corpus_with_no_printed_index_folds_nothing(conn):
    """An empty authority answers `index-silent` to everything, and
    index-silent is foldable. So the whole rule stops."""
    conn.execute("DELETE FROM printed_index")
    with pytest.raises(EmptyEvidence, match="index"):
        fold_verdicts(conn)


def test_a_corpus_with_no_coordinates_folds_nothing(conn):
    conn.execute("UPDATE locations SET latitude=NULL, longitude=NULL")
    with pytest.raises(EmptyEvidence, match="geocoded"):
        fold_verdicts(conn)


# ---------------------------------------------------------------------------
# The mark
# ---------------------------------------------------------------------------
def test_the_mark_is_written_and_nothing_is_deleted(conn):
    before = conn.execute("SELECT COUNT(*) FROM locations").fetchone()[0]
    folds, _ = fold_verdicts(conn)
    written, removed = write_marks(conn, folds)
    assert (written, removed) == (1, 0)
    assert conn.execute("SELECT COUNT(*) FROM locations").fetchone()[0] == before
    row = conn.execute("SELECT * FROM location_identity").fetchone()
    assert row["verdict"] == "index-silent"
    assert conn.execute("SELECT slug FROM locations WHERE id=?",
                        (row["folded_into"],)).fetchone()[0] == "westminster"


def test_re_running_writes_the_same_marks_and_no_more(conn):
    folds, _ = fold_verdicts(conn)
    write_marks(conn, folds)
    assert write_marks(conn, folds) == (0, 0)
    assert conn.execute("SELECT COUNT(*) FROM location_identity").fetchone()[0] == 1


def test_a_mark_the_rules_no_longer_make_is_removed(conn):
    """The gap `withdraw_no_longer_proposed` and `veto_no_longer_proposed`
    each closed in a different layer, closed here before it can open: the
    marks are made EQUAL to the verdict, not added to."""
    folds, _ = fold_verdicts(conn)
    write_marks(conn, folds)
    assert write_marks(conn, []) == (0, 1)
    assert conn.execute("SELECT COUNT(*) FROM location_identity").fetchone()[0] == 0


def test_marks_reads_the_fold_group_off_the_table(conn):
    write_marks(conn, fold_verdicts(conn)[0])
    assert marks(conn) == {"westminister": "westminster"}


# ---------------------------------------------------------------------------
# The ledger
# ---------------------------------------------------------------------------
def test_every_pair_considered_reaches_the_ledger_with_its_evidence(conn):
    folds, refused = fold_verdicts(conn)
    rows = ledger_rows(folds, refused)
    assert len(rows) == 4, "one row per surplus record, folded or not"
    by = {r["variant_slug"]: r for r in rows}
    assert by["westminister"]["status"] == ACTED
    assert by["elham"]["status"] == PROPOSED
    assert by["windsor-park"]["status"] == PROPOSED
    # the measurement travels with the verdict, or the row is not reviewable
    assert by["westminister"]["coordinate"] == "51.50098,-0.126143"
    assert by["westminister"]["variant_entries"] == 82
    assert by["elham"]["index_variant"] == 24 and by["elham"]["index_head"] == 42


def test_name_fold_keeps_its_vowels(conn):
    """An earlier version stripped them and scored Odiham/Odibam 0.67."""
    assert name_fold("King’s Cliffe") == name_fold("King's Cliffe")
    assert name_fold("Odiham") == "odiham"
