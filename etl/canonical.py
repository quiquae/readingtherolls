"""Which records count? One home for the answer.

Three separate facts decide whether an ENTRY belongs in a result list, a
total, or a facet count:

* **Second readings.** 92,327 entries (15.8%) are a second scan of a printed
  writ this corpus already holds. `etl.identity` gives both readings the same
  citable coordinate and marks one primary.
* **Paratext.** 169 entries are the publisher's advertisements, prefaces and
  index columns; `etl.textclass` classes them.
* **Damaged text.** 2,259 entries are OCR wreckage.

Each was discovered separately and each was, at some point, filtered in one
place and not another — which is how a person page came to claim more entries
than the search for that person returned. So the predicate lives here, once,
and every caller imports it. The rule the project already applies to name
folding and particle lists (ARCHITECTURE.md §9), applied to counting.

A fourth fact decides the same thing about a PLACE, and it is in this file
for the same reason rather than in a third one: 46 rows of `locations` are
another row's name misread at the same coordinate, `etl.placefold` marks
them, and the second half of this module is how a page collapses that mark.
See the PLACES section below.

Guarded on table existence throughout, because older corpus builds and the
test fixture have none of these tables and must still work.
"""
from __future__ import annotations

import sqlite3

from .db import table_exists

# Reasons an entry is real but should not be counted. Each is a full SQL
# predicate fragment; `alias` is the entries alias in the calling query.
_EXCLUSIONS = (
    ("entry_identity",
     "{a}.id IN (SELECT entry_id FROM entry_identity WHERE is_primary = 0)"),
    ("entry_text_class",
     "{a}.id IN (SELECT entry_id FROM entry_text_class WHERE text_class <> 'record')"),
)

# Used only when entry_identity is absent: the raw rereadings table says the
# same thing one table earlier in the pipeline.
_FALLBACK = ("entry_rereadings",
             "{a}.id IN (SELECT other_id FROM entry_rereadings)")


COLUMN = "is_canonical"


def _predicate_sql(conn: sqlite3.Connection, alias: str = "e") -> str:
    """The predicate itself, read off the marker tables.

    This is the definition. `canonical_sql` below prefers a materialized
    copy of it where one exists, and `materialize` writes that copy FROM
    HERE, so the two cannot express different rules.
    """
    parts: list[str] = []
    have_identity = table_exists(conn, "entry_identity")
    for table, tmpl in _EXCLUSIONS:
        if table_exists(conn, table):
            parts.append(f"NOT ({tmpl.format(a=alias)})")
    if not have_identity and table_exists(conn, _FALLBACK[0]):
        parts.append(f"NOT ({_FALLBACK[1].format(a=alias)})")
    return " AND ".join(parts) if parts else "1=1"


def materialized(conn: sqlite3.Connection) -> bool:
    """Whether this corpus carries the precomputed verdict per entry."""
    return (table_exists(conn, "entries")
            and COLUMN in {r[1] for r in conn.execute(
                "PRAGMA table_info(entries)")})


def canonical_sql(conn: sqlite3.Connection, alias: str = "e") -> str:
    """A WHERE fragment selecting the entries this site counts.

    Returns `"1=1"` when the corpus carries none of the marker tables, so the
    fragment is always safe to AND into a query.

    WHY THIS IS A COLUMN AND NOT TWO SUBQUERIES ANY MORE.

    The predicate expands to `NOT (e.id IN (SELECT ... FROM entry_identity
    ...)) AND NOT (e.id IN (SELECT ... FROM entry_text_class ...))`, and
    building those lists means scanning entry_identity: 584,660 rows, PER
    STATEMENT. Measured on the served corpus, counting the entries of a
    person who has three:

        with the subqueries   137.8 ms
        with the column         1.9 ms

    That is 72x, and it is paid by every counting query on the site, because
    that is the point of this module - the person page, the search facets,
    the dimension pages and the totals all AND this in. A median person page
    ran 592 ms of SQL and three statements carrying this predicate were 544
    of it.

    The verdict is a pure function of a corpus that is read-only between
    builds, so `materialize` writes it once per build into
    `entries.is_canonical` and this returns a single column test instead.
    Corpora without the column - a fixture, an older build - fall back to
    the predicate and behave exactly as before.

    NO INDEX MAY BE SEARCHED BY is_canonical. An index led by it was tried.
    The column has two values over 490,035 rows, so such an index is one of
    the worst SQLite can be given, and the planner will happily believe in
    it: with `idx_entries_canonical` present the person count INVERTED its
    join, driving from `SEARCH e USING COVERING INDEX idx_entries_canonical
    (is_canonical=?)` through every canonical entry and probing
    entry_persons for each - 501 ms, worse than the subqueries it replaced.
    Unindexed, the column is read off a row the join has already fetched by
    primary key, which is free.

    An index may HOLD the column if it is led by `id` (2026-11-07, the one
    pass's index: etl.precompute.ONE_PASS_INDEX). SQLite searches an index
    by a column only after an equality on every column before it, and an
    equality on `id` is one row, so no search can begin at the flag there;
    skip-scan, the one way round that, needs a leading column with many
    rows per value, and `id` has one. Replayed over 806 statements of 26
    pages, 145 of them carrying this predicate, the one pass's index moved
    one plan, a whole-table count, for the better, and drove no join.
    `searchable_by_the_flag` is the rule; a test and etl.verify hold it.
    """
    if materialized(conn):
        return f"{alias}.{COLUMN} = 1"
    return _predicate_sql(conn, alias)


def _flag_indexes(conn: sqlite3.Connection) -> list[tuple[str, bool]]:
    """(name, refused) for every index on `entries` holding is_canonical.

    An index holds the column if its SQL names it (so an expression or a
    partial index's WHERE counts) or a key column is it (an index a table
    constraint made has no SQL). It is refused unless it is led by `id`,
    the table's INTEGER PRIMARY KEY, and has no WHERE: a partial index on
    the flag is a list of canonical entries the planner can drive a join
    from, whatever leads it. Rows are indexed, never compared whole:
    etl.db.connect hands back sqlite3.Row, which equals no tuple.
    """
    if not table_exists(conn, "entries"):
        return []
    pk = [(r[1], (r[2] or "").upper())
          for r in conn.execute("PRAGMA table_info(entries)") if r[5]]
    rowid = pk[0][0] if len(pk) == 1 and pk[0][1] == "INTEGER" else None
    out = []
    for ix in conn.execute("PRAGMA index_list(entries)").fetchall():
        name, partial = ix[1], ix[4]
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type ="
                           " 'index' AND name = ?", (name,)).fetchone()
        sql = ((row[0] if row else None) or "").lower()
        keys = [r[0] for r in conn.execute(
            "SELECT name FROM pragma_index_xinfo(?) WHERE key = 1"
            " ORDER BY seqno", (name,))]
        if COLUMN not in sql and COLUMN not in [(k or "").lower()
                                                 for k in keys]:
            continue
        out.append((name, bool(partial) or rowid is None
                    or not keys or keys[0] != rowid))
    return sorted(out)


def holding_the_flag(conn: sqlite3.Connection) -> list[str]:
    """Every index on `entries` that holds is_canonical, allowed or not."""
    return [name for name, _refused in _flag_indexes(conn)]


def searchable_by_the_flag(conn: sqlite3.Connection) -> list[str]:
    """The indexes on `entries` that the rule in `canonical_sql` refuses:
    every one holding is_canonical that SQLite could search by it."""
    return [name for name, refused in _flag_indexes(conn) if refused]


def materialize(conn: sqlite3.Connection) -> int:
    """Write the predicate into `entries.is_canonical`; return how many
    entries are canonical.

    Defined BY `_predicate_sql`, deliberately: the column is a cache of that
    expression and not a second opinion about which entries count. Add a new
    exclusion to `_EXCLUSIONS` and the next build's column carries it with no
    further edit here.

    Idempotent, and cheap enough to run unconditionally at the end of a
    build: 33 s to populate 584,660 rows on the served corpus.

    DOES NOT COMMIT. The caller owns the transaction, because the caller that
    matters (etl.precompute.run) deliberately holds ONE around every
    materialized table it builds - a reader arriving between a rebuilt
    facet_counts and a not-yet-rebuilt person_summary would be served two
    corpora at once and have no way to tell. A commit in here would end that
    transaction silently, which is the same trap `ensure_schema` documents
    for executescript.
    """
    if not table_exists(conn, "entries"):
        return 0
    if COLUMN not in {r[1] for r in conn.execute("PRAGMA table_info(entries)")}:
        conn.execute(f"ALTER TABLE entries ADD COLUMN {COLUMN} INTEGER")
    # The table's own name, not an alias: _predicate_sql writes its fragment
    # against an alias and UPDATE cannot take one.
    pred = _predicate_sql(conn, "entries")
    conn.execute(f"UPDATE entries SET {COLUMN} ="
                 f" CASE WHEN {pred} THEN 1 ELSE 0 END")
    return conn.execute(f"SELECT COUNT(*) FROM entries"
                        f" WHERE {COLUMN} = 1").fetchone()[0]


def materialization_disagrees(conn: sqlite3.Connection) -> int:
    """How many entries the column and the predicate disagree about.

    Zero, or the column is stale and every count on the site is wrong by
    however many rows this returns. Cheap to ask and worth asking after a
    build: a materialized verdict that has drifted is the one failure mode
    this optimisation introduces, and it is silent.
    """
    if not materialized(conn):
        return 0
    pred = _predicate_sql(conn, "entries")
    return conn.execute(
        f"SELECT COUNT(*) FROM entries"
        f" WHERE ({COLUMN} = 1) <> ({pred})").fetchone()[0]


def excluded_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """How many entries each reason removes — for the exclusion ledger.

    A results page that quietly drops 15% of the corpus is hiding an editorial
    decision. Stating the number, every time, is what makes it a decision.
    """
    out: dict[str, int] = {}
    if table_exists(conn, "entry_identity"):
        out["second_readings"] = conn.execute(
            "SELECT count(*) FROM entry_identity WHERE is_primary = 0").fetchone()[0]
    elif table_exists(conn, "entry_rereadings"):
        out["second_readings"] = conn.execute(
            "SELECT count(*) FROM entry_rereadings").fetchone()[0]
    if table_exists(conn, "entry_text_class"):
        for row in conn.execute(
                "SELECT text_class, count(*) n FROM entry_text_class"
                " WHERE text_class <> 'record' GROUP BY text_class"):
            out[row["text_class"]] = row["n"]
    return {k: v for k, v in out.items() if v}


def ledger_sentences(counts: dict[str, int]) -> list[str]:
    """The exclusion ledger, in the site's own voice."""
    say = {
        "second_readings": "{n:,} second scans of the same printed pages were "
                           "folded into the rows above.",
        "paratext": "{n:,} pages of the publisher's advertisements, prefaces "
                    "and index columns were left out.",
        "damaged": "{n:,} pages too broken to read were left out.",
    }
    return [say[k].format(n=v) for k, v in counts.items() if k in say and v]


# ---------------------------------------------------------------------------
# PLACES. The same question one dimension over, and the same answer: one home.
# ---------------------------------------------------------------------------
# 37 coordinates in the served corpus are shared by two or more rows of
# `locations`, 46 records are surplus, and 731 entries sit on the smaller
# record of a pair. Westminster has four scanner misreadings at its exact
# coordinate -- Westminister, Wostminster, Wetminster, Wesminster -- each its
# own row, so the county page lists four more places, the map draws four more
# pins on one dot, and 144 entries do not appear when a reader asks
# Westminster for its entries.
#
# `etl.placefold` decides which of those are one place, marks them in
# `location_identity`, and deletes nothing. These four functions are how a
# page collapses the mark, and they are HERE rather than in a third file for
# the reason the module docstring gives: each of the entry exclusions was once
# filtered in one place and not another, and that is how a person page came to
# claim more entries than a search for that person returned. A place fold can
# go wrong the same way, and worse -- a place hidden from a list whose entries
# were not moved to its head is an entry no reader can reach.
#
# NOT MATERIALIZED, unlike `entries.is_canonical`, and the reason is the
# measurement. That column exists because `entry_identity` has 584,660 rows
# and the subquery cost 137.8 ms per statement. `location_identity` has 24.
# Measured on the served corpus with the marks in place: the county place
# list is 14.1 ms folded against 14.5 ms unfolded, the place-page count 72.7
# against 72.9, the county-id list 0.53 against 0.2. All free. A second copy
# of the verdict to keep in step would buy nothing and could drift.

_PLACE_MARKS = "location_identity"


def place_marked(conn: sqlite3.Connection) -> bool:
    """Whether this corpus carries place folds at all."""
    return table_exists(conn, _PLACE_MARKS)


def place_folds(conn: sqlite3.Connection) -> dict:
    """variant location id -> the id it is folded into. `{}` when unmarked."""
    if not place_marked(conn):
        return {}
    return {r[0]: r[1] for r in conn.execute(
        f"SELECT location_id, folded_into FROM {_PLACE_MARKS}")}


def place_canonical_sql(conn: sqlite3.Connection, alias: str = "l") -> str:
    """A WHERE fragment selecting the location rows that are their own place.

    `"1=1"` on a corpus with no marks, so it is always safe to AND in.

    NOT EXISTS rather than `NOT IN`: a single NULL in the subquery makes
    `NOT IN` return no rows at all, which would empty every place list on
    the site and look exactly like a corpus with no places.
    """
    if not place_marked(conn):
        return "1=1"
    return (f"NOT EXISTS (SELECT 1 FROM {_PLACE_MARKS} li"
            f" WHERE li.location_id = {alias}.id)")


def place_entries_sql(conn: sqlite3.Connection, alias: str = "l",
                      entry: str = "e") -> str:
    """A JOIN condition matching the entries that count under this place:
    its own, plus every entry of everything folded into it.

    Written as an `IN` over a two-branch UNION ALL rather than the obvious
    correlated `COALESCE((SELECT folded_into ...), e.location_id) = l.id`,
    because the obvious one evaluates a subquery per ENTRY row. Measured on
    the served corpus, the Middlesex place list: **14.1 ms this way against
    1,652.7 ms that way**, a 117x difference, on a query that was 14.5 ms
    before the fold existed. The difference is which table the subquery is
    correlated to -- 2,902 locations here, 584,660 entries there.
    """
    if not place_marked(conn):
        return f"{entry}.location_id = {alias}.id"
    return (f"{entry}.location_id IN (SELECT {alias}.id UNION ALL"
            f" SELECT location_id FROM {_PLACE_MARKS}"
            f" WHERE folded_into = {alias}.id)")


def place_county_sql(conn: sqlite3.Connection, alias: str = "l") -> str:
    """An expression giving the county a place's entries count under.

    Its head's county, where it has a head. This is not a detail: all four
    Westminster misreadings carry county `Greater London`, created 1965, on
    a corpus that ends in 1509, and that label is carried by those four rows
    and nothing else. `Beading`, a misreading of Reading, carries county
    `Reading`. Reading the head's county instead removes both from
    `/counties` without anyone editing a county.
    """
    if not place_marked(conn):
        return f"{alias}.county"
    return (f"COALESCE((SELECT h.county FROM {_PLACE_MARKS} li"
            f" JOIN locations h ON h.id = li.folded_into"
            f" WHERE li.location_id = {alias}.id), {alias}.county)")


def place_spellings_sql(conn: sqlite3.Connection, alias: str = "l") -> str:
    """An expression yielding the folded names of this place, `'; '`-joined.

    A fold must not cost a reader a way in. `Westminister` is no longer a
    row of its own, so a search for it would find nothing unless the name
    travels with the place it was folded into. It is a spelling of
    Westminster now, and this is how the place search is told so.

    `"''"` on an unmarked corpus.
    """
    if not place_marked(conn):
        return "''"
    return (f"COALESCE((SELECT GROUP_CONCAT(f.canonical_name, '; ')"
            f" FROM {_PLACE_MARKS} li JOIN locations f ON f.id = li.location_id"
            f" WHERE li.folded_into = {alias}.id), '')")


def place_join_sql(conn: sqlite3.Connection, entry: str = "e",
                   loc: str = "l", outer: bool = False) -> str:
    """A JOIN putting each entry at the location row it counts under: its
    own, or the head its reading is folded into.

    For anything that draws or tallies where the seal was. Joined on its own
    row, West Minster (Westminster read with a space, placed by a gazetteer
    in Kent) drew 61 km trips in the court's moves and the year's journey,
    and added to Kent's count on the king pages.
    """
    kind = "LEFT JOIN" if outer else "JOIN"
    if not place_marked(conn):
        return f" {kind} locations {loc} ON {loc}.id = {entry}.location_id"
    return (f" LEFT JOIN {_PLACE_MARKS} {loc}_fold"
            f" ON {loc}_fold.location_id = {entry}.location_id"
            f" {kind} locations {loc}"
            f" ON {loc}.id = COALESCE({loc}_fold.folded_into, {entry}.location_id)")


def fold_group(conn: sqlite3.Connection, location_id: int) -> list:
    """The location ids whose entries belong to this place.

    A head returns itself and its members. A FOLDED place returns only
    itself, deliberately: those pages really do read `Westminister`, the
    reading is not deleted, and its own page shows its own entries with a
    line saying what it is. Fidelity to the rolls governs (decision 1).
    """
    if not place_marked(conn):
        return [int(location_id)]
    return [int(location_id)] + [int(r[0]) for r in conn.execute(
        f"SELECT location_id FROM {_PLACE_MARKS} WHERE folded_into = ?"
        " ORDER BY location_id", (location_id,))]


def folded_county_moves(conn: sqlite3.Connection) -> dict:
    """Counties that only existed because of a folded row -> where they went.

    A county is a string on `locations`, so folding the last row that carried
    one takes its page away with it, and a URL that resolved yesterday 404s.
    Two did on the served corpus: `Greater London`, carried by the four
    scanner misreadings of Westminster and by nothing else, and `Reading`,
    which is not a county at all, carried by the misreading `Beading`.

    Returns only the unambiguous cases -- every row that carried the old
    label is folded, and every one of their heads agrees on a single new
    label. A county with two answers is not answered here; it 404s, honestly.
    """
    if not place_marked(conn):
        return {}
    moves: dict = {}
    for old, in conn.execute(
            "SELECT DISTINCT county FROM locations"
            " WHERE county IS NOT NULL AND county <> ''"):
        rows = conn.execute(
            "SELECT h.county AS newco FROM locations v"
            f" LEFT JOIN {_PLACE_MARKS} li ON li.location_id = v.id"
            " LEFT JOIN locations h ON h.id = li.folded_into"
            " WHERE v.county = ?", (old,)).fetchall()
        # every row carrying the old label must be folded (it has a head)
        if not rows or any(r[0] is None for r in rows):
            continue
        heads = {r[0] for r in rows}
        if len(heads) == 1 and (new := heads.pop()) and new != old:
            moves[old] = new
    return moves


def fold_head(conn: sqlite3.Connection, slug: str) -> dict | None:
    """What a folded place is a reading of, or None if it is its own place.

    The page that prints this sentence is the difference between a fold and
    a merge: `/place/westminister` keeps its URL, keeps its name, keeps its
    entries, and says what it is.
    """
    if not place_marked(conn):
        return None
    row = conn.execute(
        f"SELECT h.id, h.slug, h.canonical_name FROM {_PLACE_MARKS} li"
        " JOIN locations v ON v.id = li.location_id"
        " JOIN locations h ON h.id = li.folded_into"
        " WHERE v.slug = ?", (slug,)).fetchone()
    if not row:
        return None
    return {"id": row[0], "slug": row[1], "name": row[2]}
