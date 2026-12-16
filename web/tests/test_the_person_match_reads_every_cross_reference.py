"""The person match widens its sound set by every cross-reference the
editors printed for the query's surname, read from two indexes.

Measured on the served corpus on 2026-11-07: the statement was `WHERE ? IN
(source_key, target_key) LIMIT 12`. The OR across two columns planned as
`SCAN name_xrefs`, all 98,047 rows on every search, and with no ORDER BY the
12 rows it kept were the first in rowid order, so for the 2,443 of 49,326
keys that stand in more than 12 rows (`ihn`, which `john` folds to, in
215) a search was widened by whichever cross-references the index pages
happened to be harvested first. A cut list looks exactly like a whole one.
docs/review/2026-11-07-the-person-match-reads-every-cross-reference.md.
"""
from __future__ import annotations

import itertools
import shutil
import sqlite3
from collections import Counter

import pytest

from etl.indexrefs import write_table
from etl.phonetic import skeleton
from web import searchlib

Q = "zqvarn"
KEY = skeleton(Q)
# More cross-references for the query's key than the old cut kept, and more
# than the 365 rows of the largest key in the served corpus, each to a key of
# its own (the editors' "Zqvarn. See Hwbdforlek." and its kind), so a cut of
# up to 400 rows, in SQL or in Python, loses some. Written as (source,
# target) so the query's key is the SOURCE of the first half and the TARGET
# of the second, and both halves of the lookup are needed. The phonetic key
# folds vowels, so the surnames differ in their consonants.
OTHERS = [f"Hw{a}{b}{c}orlek"
          for a, b, c in itertools.product("bdfglmnprt", repeat=3)
          if len({a, b, c}) == 3][:400]
WIDE = 400
assert len(OTHERS) == WIDE and WIDE > 365


class Asked(sqlite3.Connection):
    """A connection that remembers every statement and its arguments."""

    def execute(self, sql, params=()):
        self.asked.append((sql, tuple(params)))
        return super().execute(sql, params)


def _pairs():
    pairs = Counter()
    for n, other in enumerate(OTHERS):
        if n < WIDE // 2:
            pairs[("Zqvarn", other)] = 1      # the query's key is the source
        else:
            pairs[(other, "Zqvarn")] = 1      # and here the target
    return pairs


@pytest.fixture()
def corpus(db_path, tmp_path):
    """The fixture corpus, with 400 cross-references for the query's key and
    one person behind each, reachable ONLY through it: the canonical name
    does not hold the query's last word, the surname key is the other
    spelling's, and a variant spelling holds the query whole (score 1.0)."""
    p = tmp_path / "xrefs.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    keys = {skeleton(o) for o in OTHERS}
    assert len(keys) == WIDE and KEY not in keys, "the keys must be distinct"
    write_table(c, _pairs(), quiet=True)
    top = c.execute("SELECT COALESCE(MAX(id), 0) FROM persons").fetchone()[0]
    slugs = []
    for n, other in enumerate(OTHERS, start=1):
        slug = f"xr-{n}"
        slugs.append(slug)
        c.execute("INSERT INTO persons (id, slug, canonical_name, status,"
                  " entry_count, surname_key) VALUES (?, ?, ?, 'candidate',"
                  " ?, ?)", (top + n, slug, f"Adam {other}", 1, skeleton(other)))
        c.execute("INSERT INTO person_variants (person_id, variant_name)"
                  " VALUES (?, ?)", (top + n, "Adam Zqvarn"))
    c.commit()
    c.close()
    return p, slugs


def _ask(path, q=Q, limit=10 ** 6):
    conn = sqlite3.connect(str(path), factory=Asked)
    conn.asked = []
    conn.row_factory = sqlite3.Row
    try:
        got = searchlib.match_people(conn, q, limit=limit)
        xref = [a for a in conn.asked if "name_xrefs" in a[0]]
        plans = [[r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, args)]
                 for sql, args in xref]
    finally:
        conn.close()
    return got, xref, plans


def test_every_cross_reference_widens_the_search(corpus):
    path, slugs = corpus
    got, _xref, _plans = _ask(path)
    found = {p["slug"] for p in got}
    # say how much was seen: all 400, not the first twelve by id
    assert set(slugs) <= found, sorted(set(slugs) - found)
    for p in got:
        if p["slug"] in slugs:
            assert p["score"] == 1.0, p


def test_a_cross_reference_counts_from_either_side(corpus):
    path, slugs = corpus
    got, _xref, _plans = _ask(path)
    found = {p["slug"] for p in got}
    as_source, as_target = slugs[:WIDE // 2], slugs[WIDE // 2:]
    assert set(as_source) <= found, "rows naming the key as source were lost"
    assert set(as_target) <= found, "rows naming the key as target were lost"


def test_the_cross_references_are_read_from_their_indexes(corpus):
    path, _slugs = corpus
    _got, xref, plans = _ask(path)
    assert len(xref) == 1, f"{len(xref)} statements read name_xrefs"
    plan = plans[0]
    joined = " | ".join(plan)
    assert not any(step.startswith("SCAN name_xrefs") for step in plan), joined
    assert any("USING INDEX idx_xrefs_source (source_key=?)" in s
               for s in plan), joined
    assert any("USING INDEX idx_xrefs_target (target_key=?)" in s
               for s in plan), joined
    sql = xref[0][0].upper()
    assert "LIMIT" not in sql, xref[0][0]


def test_the_page_of_six_still_comes_from_the_whole_list(corpus):
    """The early stop of 2026-11-07 (seventh pass) still gives the whole
    list's first six when the list is widened through 400 cross-references.
    It guards that stop, not the lookup: no change to the cross-reference
    statement alone turns it red (the review of 2026-11-07)."""
    path, slugs = corpus
    page, _x, _p = _ask(path, limit=6)
    whole, _x, _p = _ask(path)
    assert len(page) == 6
    assert page == whole[:6]
