#!/usr/bin/env python3
"""Columns that merely RESTATE another, and so carry nothing of their own.

WHY THIS EXISTS. `persons.odnb_url` and `persons.wikidata_url` were filled
for all 293,705 persons, and almost every value was a search box with the
name typed into it -- `oxforddnb.com/search?q=Hugh+le+Despenser`. Every
person page offered a reader "Oxford DNB" as though a record existed. The
link always resolved and never answered.

NO OTHER CHECK IN THIS FAMILY CAN SEE IT, and that is the point:

  a data contract (Great Expectations, pandera, Soda, dbt) expresses
  completeness, validity and uniqueness, and structurally cannot express
  accuracy. That column was 100% complete and 100% valid URLs.

  a drift test cannot either. A wrong-but-consistent column has a perfectly
  stable distribution, and a baseline captured while the bug was live
  certifies the bug on every run.

WHAT THIS ASKS INSTEAD: can the value be RECONSTRUCTED from a neighbour by
a simple transform -- lowercasing, URL-encoding, joining on + or -? If so
it is a restatement, not a fact, however well-formed it looks.

Measured 23 November: odnb_url restates canonical_name in 98.8% of rows,
wikidata_url in 98.7%. The rows that DO NOT restate it are exactly the 37
ODNB records and 42 Wikidata items that are real, so the same pass separates
the fabricated values from the genuine ones.

Functional dependency is NOT the test and was tried first: id, slug and
canonical_name all determine each other and all carry real identity, which
gave 117 meaningless "dependencies" in one table.

    python3 scripts/a_column_that_says_nothing.py <db> [--min-share 0.90]
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
import urllib.parse

SKIP = {"id", "slug"}          # an identifier restating a name is by design


def encodings(v: str) -> set:
    """The shapes a value takes when a template puts it in a URL or a slug."""
    v = str(v)
    return {v, v.lower(), v.replace(" ", "+"), v.replace(" ", "_"),
            v.replace(" ", "-"), urllib.parse.quote(v),
            urllib.parse.quote_plus(v),
            re.sub(r"[^a-z0-9]+", "-", v.lower()).strip("-")}


def _share(rows, i: int, j: int) -> tuple:
    """How often column j's value can be read out of column i's."""
    n = ok = 0
    for r in rows:
        va, vb = r[i], r[j]
        if not va or not vb or len(str(vb)) < 4:
            continue
        n += 1
        if any(e and e in str(va) for e in encodings(vb)):
            ok += 1
    return (n, ok)


def restatements(conn, table: str, screen: int = 3000, floor: float = 0.90) -> list:
    """Pairs where one column restates another, measured over the WHOLE table.

    Two passes, because the comparison is Python and a corpus-wide pair loop is
    not: a RANDOM sample proposes candidate pairs, then every candidate is
    counted over every row. `screen` therefore bounds the search and never the
    answer -- each share printed is exact. It was `limit 3000` with no ORDER BY,
    which is not a sample but the first 3,000 rows in insertion order, so a
    column restating another only in the volumes ingested first would have read
    as a corpus-wide restatement, and the one row that differs at position
    400,000 was invisible.
    """
    cols = [r[1] for r in conn.execute(f"pragma table_info({table})")]
    if not cols:
        return []
    q = ", ".join(f'"{c}"' for c in cols)          # a column may be named `from`
    total = conn.execute(f"select count(*) from {table}").fetchone()[0]
    sample = conn.execute(
        f"select {q} from {table} order by random() limit {screen}").fetchall()

    pairs = []
    for i, a in enumerate(cols):
        if a in SKIP:
            continue
        for j, b in enumerate(cols):
            if i == j or b in SKIP:
                continue
            n, ok = _share(sample, i, j)
            if n > 200 and ok / n >= floor:
                pairs.append((i, j, a, b))

    if not pairs:
        return []
    rows = (sample if total <= screen
            else conn.execute(f"select {q} from {table}").fetchall())
    out = []
    for i, j, a, b in pairs:
        n, ok = _share(rows, i, j)
        if n and ok / n >= floor:
            out.append((a, b, ok / n, n))
    return sorted(out, key=lambda t: -t[2])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--min-share", type=float, default=0.90)
    ap.add_argument("--table", action="append")
    a = ap.parse_args(argv)
    conn = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    tables = a.table or [r[0] for r in conn.execute(
        "select name from sqlite_master where type='table'")]
    seen = found = 0
    for t in tables:
        try:
            hits = restatements(conn, t, floor=a.min_share)
        except sqlite3.Error:
            continue
        seen += 1
        for col, of, share, n in hits:
            found += 1
            print(f"  {t}.{col:<20} restates {t}.{of:<20}"
                  f" {share*100:5.1f}% of {n:,}")
    print(f"\n  {seen} tables read, {found} restatements at or above"
          f" {a.min_share*100:.0f}%")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
