"""Search, facet, suggestion and stats queries.

Every query is parameterized. SQL strings are assembled only from fixed,
hard-coded fragments selected by validated/whitelisted parameters; user input
travels exclusively through bound parameters (and the wb_match() SQL function).

Search supports five modes (web/querylex.py defines the box syntax):
  auto     stemmed FTS, then trigram fuzzy, then person-variant fallback
  exact    the whole query as a phrase
  terms    every word required (AND)
  fuzzy    trigram substring recall (close spellings)
  phonetic expand each word to its corpus spelling-variants and OR them

Plus precision controls usable in any mode: a whole-word toggle, quoted
phrases, and -word / NOT exclusions. Results carry item-level analytics
(acts by type, distinct people) so the UI can report "N documents · M acts ·
K people" rather than a single ambiguous count.
"""
from __future__ import annotations

import heapq
import re
import sqlite3
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlencode

from web.db import memo_peek, memo_whole_corpus
from etl import itemtypes
from etl.canonical import (COLUMN as CANONICAL_COLUMN, canonical_sql,
                           place_canonical_sql, place_county_sql,
                           place_spellings_sql)
from etl.db import table_exists, volume_language_sql
from etl.precompute import (LONG_TEXT_CHARS, ONE_PASS_INDEX, ONE_PASS_READS,
                            person_folds_usable,
                            one_pass_index_sql)
from etl.config import ROLL_TYPES
from etl.textnorm import ascii_fold, search_fold
from etl.phonetic import skeleton
from etl.themes import THEMES, THEME_LABELS

from . import querylex

# Markers used in FTS snippet() output; substituted with <mark> after escaping.
SNIP_OPEN = "\x02"
SNIP_CLOSE = "\x03"

ISO_DATE_RE = re.compile(r"^\d{4}(-\d{2})?(-\d{2})?$")
CODE_RE = re.compile(r"^[a-z0-9_\-./]{1,64}$")
ROLL_CODES = tuple(ROLL_TYPES)   # every ingestable series is filterable
CONF_CODES = ("exact", "inferred", "uncertain")
GRAN_CODES = ("year", "decade", "reign", "month")
ITEM_TYPES = tuple(itemtypes.TYPE_LABELS.keys())
THEME_CODES = tuple(THEMES.keys())


class SearchParamError(ValueError):
    """Raised for invalid user-supplied search parameters (rendered as 400)."""


def trigram_query(tokens: list[str]) -> str | None:
    phrase = " ".join(tokens)
    if len(phrase) < 3:
        return None
    return '"{}"'.format(phrase)


def pad_date(value: str, end: bool) -> str:
    """A bare year is a WINDOW, not a day.

    "1349" as an upper bound compares as the string "1349", and
    "1349-06-01" sorts after it, so a reader asking for the 1340s was
    given 1340-01-01 to 1348-12-31 and told nothing. Measured on the
    served corpus: 49,859 entries returned where 54,790 fall in the
    decade, one whole year dropped out of every decade on the site.
    """
    parts = value.split("-")
    if len(parts) == 1:
        return f"{value}-12-31" if end else f"{value}-01-01"
    if len(parts) == 2:
        return f"{value}-31" if end else f"{value}-01"
    return value


@dataclass
class SearchParams:
    q: str = ""
    kings: list[str] = field(default_factory=list)
    roll: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    location: str | None = None    # issued AT this place
    mentions: str | None = None    # NAMED in the text, wherever issued
    county: str | None = None
    feast: str | None = None
    person: str | None = None
    volume: str | None = None
    etype: str | None = None          # act-type filter (entry_items.item_type)
    theme: str | None = None          # subject/theme filter (entry_themes.theme)
    tag: str | None = None            # editors' printed-index subject (entry_subjects)
    office: str | None = None         # an office the entry names (office_entries_sql)
    # Whether this corpus holds the editors' filing at all. A corpus built
    # before the index was linked has no entry_subjects, and naming a missing
    # table is an OperationalError the reader meets as a 500. Set by
    # ``note_tables`` wherever a connection is in hand; True is right for
    # every complete corpus.
    has_subjects: bool = True
    has_offices: bool = True
    has_text_class: bool = False
    # Which entries this corpus counts: second scans of a printed page it
    # already holds, the publisher's advertisements and OCR wreckage are real
    # rows that must not appear in a result list or a total. etl.canonical
    # owns the rule; ``note_tables`` asks it, because only a connection knows
    # which marker tables this build carries. "1=1" on a corpus with none.
    canonical_where: str = "1=1"
    conf: str | None = None           # date_confidence filter
    mode: str = "auto"                # querylex.MODES
    whole_word: bool = False          # 'mark' not 'marks'
    gran: str = "year"                # stats granularity
    page: int = 1
    advanced: bool = False

    def has_filters(self) -> bool:
        return bool(
            self.kings or self.roll or self.date_from or self.date_to
            or self.mentions
            or self.location or self.county or self.feast or self.person
            or self.volume or self.etype or self.conf or self.theme
            or self.tag or self.office
        )


def parse_params(qp, max_page: int) -> SearchParams:
    """Validate request query params. Raises SearchParamError on bad input."""
    p = SearchParams()
    p.q = (qp.get("q") or "").strip()[:300]
    p.advanced = qp.get("advanced") in ("1", "true", "on")
    p.whole_word = qp.get("whole_word") in ("1", "true", "on")

    mode = (qp.get("mode") or "auto").strip().lower()
    if mode not in querylex.MODES:
        raise SearchParamError("Unknown search mode.")
    p.mode = mode

    for k in qp.getlist("king"):
        k = k.strip().lower()
        if k:
            if not CODE_RE.match(k):
                raise SearchParamError("Invalid king code.")
            if k not in p.kings:
                p.kings.append(k)

    roll = (qp.get("roll") or "").strip().lower()
    if roll:
        if roll not in ROLL_CODES:
            raise SearchParamError("Roll type must be 'patent' or 'close'.")
        p.roll = roll

    etype = (qp.get("etype") or "").strip().lower()
    if etype:
        if etype not in ITEM_TYPES:
            raise SearchParamError("Unknown act type.")
        p.etype = etype

    conf = (qp.get("conf") or "").strip().lower()
    if conf:
        if conf not in CONF_CODES:
            raise SearchParamError("Unknown date confidence.")
        p.conf = conf

    theme = (qp.get("theme") or "").strip().lower()
    if theme:
        if theme not in THEME_CODES:
            raise SearchParamError("Unknown theme.")
        p.theme = theme

    gran = (qp.get("gran") or "year").strip().lower()
    if gran not in GRAN_CODES:
        raise SearchParamError("Unknown granularity.")
    p.gran = gran

    for name in ("date_from", "date_to"):
        v = (qp.get(name) or "").strip()
        if v:
            if not ISO_DATE_RE.match(v):
                raise SearchParamError(
                    f"{name} must be an ISO date (YYYY, YYYY-MM or YYYY-MM-DD).")
            setattr(p, name, v)

    for name in ("location", "mentions", "county", "feast", "person",
                 "volume", "tag", "office"):
        v = (qp.get(name) or "").strip()
        if v:
            if len(v) > 120:
                raise SearchParamError(f"{name} value too long.")
            setattr(p, name, v)

    raw_page = qp.get("page") or "1"
    try:
        page = int(raw_page)
    except (TypeError, ValueError):
        raise SearchParamError("page must be an integer.")
    if page < 1:
        raise SearchParamError("page must be >= 1.")
    p.page = min(page, max_page)
    return p


# Fixed FROM clauses; never altered by user input. Each join is paired with the
# alias that is the only way a query can reach it, so _assemble can tell which
# ones a given statement actually reads.
_JOIN_PARTS = (
    ("v", " JOIN volumes v   ON v.id  = e.volume_id"),
    ("m", " JOIN monarchs m  ON m.id  = e.monarch_id"),
    ("rt", " JOIN roll_types rt ON rt.id = e.roll_type_id"),
    ("l", " LEFT JOIN locations l ON l.id = e.location_id"),
)
# NOT one of the four. entry_text_class is written by a later pass and a corpus
# can be served without it, so no statement may assume it the way it assumes a
# volume or a monarch; note_tables asks each corpus and sets p.has_text_class.
_OPTIONAL_JOIN_PARTS = (
    ("tc", " LEFT JOIN entry_text_class tc ON tc.entry_id = e.id"),
)
_ALL_JOIN_PARTS = _JOIN_PARTS + _OPTIONAL_JOIN_PARTS
# "reads this table" is exactly "writes alias." somewhere in the statement.
# The subquery aliases in build_filters (ep, l2, pe) cannot collide: a word
# boundary before the alias stops l2. and pe. from counting as l. and m.
_ALIAS_USED = {a: re.compile(r"\b" + a + r"\.") for a, _j in _ALL_JOIN_PARTS}
# The four joins every statement used to carry unconditionally. Nothing in
# web/ builds SQL from it now; test_query_shape uses it as the reference
# shape it compares a trimmed statement against, which is the whole point
# of the exercise, so deleting it as "unused" deletes the proof.
_JOINS = "".join(j for _a, j in _JOIN_PARTS)

_SELECT_COLS = (
    "SELECT e.id, e.slug, e.entry_date, e.date_confidence, e.regnal_year,"
    " e.feast_day, e.membrane, e.entry_text, e.source, e.source_url, e.primary_type, e.n_items,"
    " e.volume_id, e.text_hash,"
    " l.canonical_name AS location_name, l.slug AS location_slug, l.county,"
    " m.name AS king_name, m.short_code AS king_code,"
    " rt.code AS roll_code, rt.name AS roll_name,"
    " v.volume_code, v.title AS volume_title"
)


def _select_cols(conn: sqlite3.Connection) -> str:
    """`_SELECT_COLS` plus the one column whose presence depends on
    the corpus rather than the code. See etl.db.volume_language_sql:
    the column ships with a corpus, the template ships with a deploy,
    and this site has two origins that can be one step apart."""
    return _SELECT_COLS + ", " + volume_language_sql(conn)


def note_tables(conn: sqlite3.Connection, p: SearchParams) -> None:
    """Tell the params what this corpus can answer. Call once, with a
    connection, before any filter is built."""
    if p.tag:
        p.has_subjects = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table'"
            " AND name='entry_subjects'").fetchone() is not None
    if p.office:
        p.has_offices = all(table_exists(conn, t) for t in (
            "offices", "entry_title_holders", "office_grants"))
    p.has_text_class = table_exists(conn, "entry_text_class")
    p.canonical_where = canonical_sql(conn, "e")


def office_entries_sql() -> str:
    """The entries that name an office, by its slug (two parameters): in a
    title the entry gives (entry_title_holders) or as the office it grants
    (office_grants), the records web.inline links an entry's words from.
    One fragment, so an office page's count and the search it links are one
    count: /office/prior-of-dunstaple listed 4 of the 51 counted entries
    naming it."""
    return ("SELECT x.entry_id FROM entry_title_holders x"
            " WHERE x.office_id = (SELECT id FROM offices WHERE slug = ?)"
            " UNION SELECT g.entry_id FROM office_grants g"
            " WHERE g.office_id = (SELECT id FROM offices WHERE slug = ?)")


def build_filters(conn: sqlite3.Connection, p: SearchParams,
                  skip: str | None = None) -> tuple[list[str], list]:
    """Non-text filters shared by search, facets and stats.

    Takes the connection because one filter is no longer a fact about the
    entry's own row: a county is now the county of the place's HEAD, and
    only the corpus knows which places have one. Passed rather than made
    optional, so a caller cannot quietly get the unfolded answer.

    `skip` names one filter to leave out, which is how a single-choice group
    counts its own alternatives. "date" leaves out the pair, date_from and
    date_to together, which is what the timebar's axis is counted over: an
    axis taken from inside the window it is drawing rescales itself on every
    submit and shrinks to nothing at one year, taking with it the handles
    that were the way back out.
    """
    where: list[str] = []
    args: list = []
    for name, sql, part_args in _filter_parts(conn, p):
        if name == skip and name in LIFTABLE:
            continue
        where.append(sql)
        args.extend(part_args)
    return where, args


# The filters a count may be asked with one of them left out: a single-choice
# menu counts its own alternatives with its own filter lifted, and the timebar
# counts its axis with the date pair lifted. `build_filters(skip=)` honours no
# other name, and `_materialize_matched` keeps a flag for each of these four.
LIFTABLE = ("roll", "date", "conf", "etype")


def _filter_parts(conn: sqlite3.Connection, p: SearchParams
                  ) -> list[tuple[str, str, list]]:
    """Every non-text filter in force, as (name, SQL fragment, bound args),
    in the order `build_filters` has always ANDed them.

    Named, so that one search can be counted many ways from one pass over
    its hits (`_materialize_matched`): a liftable filter becomes a flag
    column there instead of a WHERE condition. The two date bounds share the
    name "date" because the timebar lifts them together.
    """
    parts: list[tuple[str, str, list]] = []

    def add(name: str, sql: str, args: list) -> None:
        parts.append((name, sql, args))

    if p.kings:
        placeholders = ",".join("?" for _ in p.kings)
        add("kings", f"m.short_code IN ({placeholders})", list(p.kings))
    if p.roll:
        add("roll", "rt.code = ?", [p.roll])
    if p.date_from:
        add("date", "e.entry_date >= ?", [pad_date(p.date_from, end=False)])
    if p.date_to:
        add("date", "e.entry_date <= ?", [pad_date(p.date_to, end=True)])
    if p.location:
        # A FOLDED SLUG ANSWERS FOR ITS OWN READING, which is what its page
        # shows and what `etl.canonical.fold_group` says it should: those
        # pages really do read `Westminister`. The head's own page is where
        # the folded entries are counted together.
        add("location", "l.slug = ?", [p.location])
    if p.mentions:
        # named in the entry's text, whatever place it was issued at: the
        # other half of "what happened at X", and the honest destination for
        # a place page's mention list
        add("mentions", "e.id IN (SELECT ep.entry_id FROM entry_places ep"
            " JOIN locations l2 ON l2.id = ep.location_id"
            " WHERE l2.slug = ?)", [p.mentions])
    if p.county:
        # THROUGH THE FOLD, and as an id list rather than an expression on
        # the entry's own row. A county page's total now counts the entries
        # of the readings folded into its places -- Westminister's 82 are
        # Middlesex's -- so the search this page links to has to return the
        # same set or DESIGN-RULES §19 is broken by two numbers on one
        # screen. Measured on the served corpus: 6.4 ms this way against
        # 5.9 ms before, and 121.2 ms as `<head county expression> = ?`,
        # which evaluates a subquery per candidate ENTRY instead of per
        # location.
        add("county", "e.location_id IN (SELECT l2.id FROM locations l2"
            " WHERE " + place_county_sql(conn, "l2")
            + " = ? COLLATE NOCASE)", [p.county])
    if p.feast:
        add("feast", "e.feast_day = ? COLLATE NOCASE", [p.feast])
    if p.conf:
        add("conf", "e.date_confidence = ?", [p.conf])
    if p.etype:
        add("etype", "e.id IN (SELECT entry_id FROM entry_items"
            " WHERE item_type = ?)", [p.etype])
    if p.theme:
        add("theme", "e.id IN (SELECT entry_id FROM entry_themes"
            " WHERE theme = ?)", [p.theme])
    if p.tag:
        # The honest answer to "which entries did the editors file under this"
        # on a corpus holding none of their filing is none, so the filter
        # stands, names itself in the chip, and matches nothing.
        if p.has_subjects:
            add("tag", "e.id IN (SELECT entry_id FROM entry_subjects"
                " WHERE subject = ? COLLATE NOCASE)", [p.tag])
        else:
            add("tag", "0", [])
    if p.office:
        if p.has_offices:
            add("office", f"e.id IN ({office_entries_sql()})",
                [p.office, p.office])
        else:
            add("office", "0", [])
    if p.person:
        add("person", "e.id IN (SELECT ep.entry_id FROM entry_persons ep"
            " JOIN persons pe ON pe.id = ep.person_id WHERE pe.slug = ?)",
            [p.person])
    if p.volume:
        add("volume", "v.volume_code = ?", [p.volume])
    # Last, and unconditional: a result list, a facet count and a stats
    # aggregate must all be over the same entries, or the page contradicts
    # itself. Defaults to "1=1", so a corpus without the marker tables is
    # unaffected.
    if p.canonical_where and p.canonical_where != "1=1":
        add("canonical", p.canonical_where, [])
    return parts


def _assemble(select: str, where: list[str], tail: str = "", fts: bool = False,
              matched: bool = False, indexed_by: str | None = None) -> str:
    """One statement over `entries`, carrying only the joins it names.

    The four joined tables are always available, but a statement that mentions
    none of them must not pay for them. "Entries per year" is answerable from
    the year index alone and takes 0.04s; with volumes, monarchs, roll_types
    and locations bolted on, SQLite can no longer use that index as a covering
    one, so it fetches all 407,594 entry rows and probes four more tables for
    columns nothing selected, and the same answer takes 0.70s. Every facet,
    every stats aggregate and every COUNT is built here, so the unfiltered
    /topic paid that toll fifteen times over.

    Dropping a join the statement never names is safe by the schema, not by
    luck: volume_id, roll_type_id and monarch_id are NOT NULL REFERENCES, so
    each inner join matches exactly one row and can drop none, and locations
    is a LEFT JOIN, which drops none either. The rows are identical; only the
    work is gone. A count stays a real count.
    """
    body = " ".join([select, *where, tail])
    if matched:
        # one search's matched entries, already filtered: see
        # _materialize_matched. Aliased `e` so the joins below read it as
        # they read entries; it carries every column they join on.
        sql = select + f" FROM {MATCHED} e"
    else:
        by = f" INDEXED BY {indexed_by}" if indexed_by else ""
        sql = select + (f" FROM hits h JOIN entries e{by} ON e.id = h.hid"
                        if fts else f" FROM entries e{by}")
    sql += "".join(j for a, j in _ALL_JOIN_PARTS if _ALIAS_USED[a].search(body))
    if where:
        sql += " WHERE " + " AND ".join(where)
    return sql + " " + tail


# ONE PASS OVER THE HITS, COUNTED MANY WAYS. A text search's sidebar asked
# the same question of the corpus a dozen times: the total, five facets, the
# acts by type, the people, the timebar, and each menu with its own filter
# lifted, every one of them re-reading every hit's row of `entries` to test
# the same filters. Measured on the served corpus for /search?q=abbot&etype=
# grant, 46 statements and 15.2 s of SQL on this laptop in Low Power Mode,
# against 9.98 s for the whole page on the VPS, where the rows are colder:
# `is_canonical` is the last of entries' 31 columns, after entry_text, so
# testing it reads the text's overflow pages, and the facets paid that ten
# times over for 36,443 hits.
#
# So the hits are read ONCE, into a TEMP table (per connection, and so per
# request; never the corpus file), holding the columns every count groups or
# joins on, and one flag for each liftable filter in force. Every count is
# then a GROUP BY over that table: the base set is the rows whose flags all
# hold, and a menu's set is the rows whose flags but its own hold. A flag is
# the filter's own SQL, so it is NULL exactly where the WHERE condition would
# have dropped the row, and `WHERE flag` drops it again: the counts are the
# same numbers, by construction and by the proof in
# web/tests/test_one_pass_counts_a_search.py.
#
# Only for a text search. Its hits bound the table, and every statement
# already read all of them. A search with filters and no words could be the
# whole corpus, and the bare page is memoised instead (memo_whole_corpus).
#
# ONE SHAPE, EMPTIED AND REFILLED, NEVER DROPPED. Every search writes all
# four flags, `1` for a filter not in force, so the table is created once per
# connection and a second search only deletes and inserts rows. Dropping it
# instead failed with "database table is locked" whenever another statement
# on the connection was still reading -- `for row in conn.execute(...):
# run_search(conn, ...)`, or the trigram fallback under an open cursor --
# because SQLite refuses DROP TABLE while any statement is active. The
# independent review of 2026-11-05 reproduced it; no route did it yet.
#
# And it writes, if only to TEMP: a connection opened `mode=ro` answers
# (web/network.py makes a TEMP table on one in production), but one under
# `PRAGMA query_only = ON` refuses every text search.
MATCHED = "temp.search_matched"
# The reading the one pass replaced, a statement per count, kept as the
# reference web/tests/test_one_pass_counts_a_search.py compares it with,
# exactly as `_JOINS` is kept for test_query_shape. Nothing else sets it.
ONE_PASS = True
# The columns are etl.precompute's ONE_PASS_READS, which the one pass's
# index holds with the flag and the length key below: a column added here is
# a column added to the index (see ONE PASS'S INDEX, in _materialize_matched).
_MATCHED_COLS = tuple(f"e.{c}" for c in ONE_PASS_READS)
# THE PAGE OF TWENTY IS CHOSEN FROM THE SAME TABLE. Its ORDER BY read every
# hit's rank, `length(entry_text)` and text-class row, and computed snippet()
# for every hit before the sort kept twenty: 0.7 to 2.6 s of the 7.8 s a warm
# /search?q=abbot&etype=grant still spent in SQL after the counts were one
# pass (2026-11-04, served corpus, Low Power Mode). The one pass already
# reads each hit's row, so it keeps the three keys _rank_keys names beside
# the counts' columns, and `_ranked_page` takes the twenty ids from the table
# and asks the index for those twenty rows and snippets alone.
_RANK_COLS = ("sort_sink", "sort_long", "sort_rank")
_MATCHED_DDL = (
    "CREATE TEMP TABLE IF NOT EXISTS search_matched ("
    + ", ".join(c.split(".", 1)[1] for c in _MATCHED_COLS)
    + "".join(f", {c}" for c in _RANK_COLS)
    + "".join(f", ok_{n}" for n in LIFTABLE) + ")")
# Every key of the page's ORDER BY after _rank_keys's, the same on the hits
# and on the table, since both carry entry_date and id; e.id is unique, so
# the order is total and twenty ids taken from the table are the twenty the
# hits would have given.
_ORDER_TAIL = ("e.entry_date IS NULL", "e.entry_date", "e.id")


def _rank_keys(p: SearchParams) -> list[str]:
    """The ranked page's first sort keys, over `hits h JOIN entries e`.

    ONE definition, read twice: as the reference reading's ORDER BY, and by
    `_materialize_matched`, which keeps each key's value per hit so the page
    can be chosen without reading the hits again. Why these keys, in this
    order, is the NON-RECORDS SINK in run_search."""
    sink = ["(tc.entry_id IS NOT NULL)"] if p.has_text_class else []
    return sink + [_LONG_KEY, "h.r"]


# The page's length key, which the one pass's index holds as an expression,
# and the columns of the row it holds: a statement reading any other column
# of `entries` (a whole word's text, a feast day) fetches every hit's row
# whatever it is given, and through the index would read the index as well.
_LONG_KEY = f"(length(e.entry_text) > {LONG_TEXT_CHARS})"
_INDEX_HOLDS = frozenset(ONE_PASS_READS) | {CANONICAL_COLUMN}
_ENTRIES_COLUMN = re.compile(r"\be\.(\w+)")


def _index_holds_all_of(sql: str) -> bool:
    """Whether the one pass's index holds every column of `entries` (alias
    `e`) that `sql` reads, the length key read as the expression it is."""
    return set(_ENTRIES_COLUMN.findall(sql.replace(_LONG_KEY, ""))) \
        <= _INDEX_HOLDS


def _has_one_pass_index(conn: sqlite3.Connection) -> bool:
    """Whether this corpus carries etl.precompute's one pass's index, AS
    DEFINED. An index of the name defined otherwise is not named: one led
    by another column walks the table, a partial one raises "no query
    solution", and an older build's, after a deploy changed the columns
    (deploy.sh ships code, not data/), lacks a column the pass now reads."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = ?"
        " AND tbl_name = 'entries'", (ONE_PASS_INDEX,)).fetchone()
    return row is not None and row[0] == one_pass_index_sql()


def _materialize_matched(conn: sqlite3.Connection, p: SearchParams,
                         prefix: str, head: str,
                         whole_words: list[str]) -> list[str]:
    """Write this search's hits, with the non-liftable filters applied and a
    flag per liftable one, to MATCHED. Returns the liftable filters it kept a
    flag for, which is what `_matched_where` needs to read the table back."""
    parts = _filter_parts(conn, p)
    flags = [n for n in LIFTABLE if any(name == n for name, _, _ in parts)]
    select, select_args = list(_MATCHED_COLS), []
    # the page's sort keys, sort_sink a constant where no row can sink, so
    # the table keeps one shape and the order is the reference's either way
    keys = _rank_keys(p)
    select += (["0"] if len(keys) < len(_RANK_COLS) else []) + keys
    for name in LIFTABLE:
        conds = [(sql, a) for nm, sql, a in parts if nm == name]
        if not conds:
            select.append("1")         # not in force: every row passes it
            continue
        select.append("(" + " AND ".join(f"({c})" for c, _ in conds) + ")")
        for _c, a in conds:
            select_args.extend(a)
    where, where_args = [], []
    for name, sql, a in parts:
        if name not in flags:
            where.append(sql)
            where_args.extend(a)
    for w in whole_words:
        where.append("wb_match(e.entry_text, ?)")
        where_args.append(w)
    # ONE PASS'S INDEX. Cold, this statement is the search: each hit's
    # columns sit on a row page of its own, 1.7 to 4.1 s as the first
    # statement on a fresh clone of the served corpus against 0.5 to 1.1 s
    # warm (2026-11-07). etl.precompute writes an index holding every column
    # read here, led by `id`, and through it the cold pass is 2.6 to 4.5
    # times faster with the same rows in the same order. The planner keeps
    # the rowid lookup with the index present, so the statement names it;
    # and only where the corpus has it, because INDEXED BY an index that does
    # not exist raises, and a fixture or an older build has none. And only
    # where it holds every column the statement reads: through the index
    # SQLite defers the row's seek and reads each column off the index, the
    # length key too, so the row is never fetched (EXPLAIN shows a
    # DeferredSeek and no Column on the table), but a whole word's text or a
    # feast day makes the seek happen, and the index read is then extra.
    body = _assemble("SELECT " + ", ".join(select), where, fts=True)
    if _has_one_pass_index(conn) and _index_holds_all_of(body):
        body = _assemble("SELECT " + ", ".join(select), where, fts=True,
                         indexed_by=ONE_PASS_INDEX)
    conn.execute(_MATCHED_DDL)
    conn.execute(f"DELETE FROM {MATCHED}")
    conn.execute(f"{prefix} INSERT INTO {MATCHED} {body}",
                 [head] + select_args + where_args)
    return flags


def _matched_where(flags: list[str], skip: str | None = None) -> list[str]:
    """The rows of MATCHED a count is over: every flag but `skip`'s."""
    return [f"e.ok_{n}" for n in flags if n != skip]


# ---- query planning ---------------------------------------------------------

def _phonetic_variants(conn: sqlite3.Connection, word: str,
                       cap: int = 12) -> list[str]:
    skel = skeleton(word)
    if not skel:
        return [word]
    rows = conn.execute(
        "SELECT word FROM word_vocab WHERE skeleton = ? ORDER BY freq DESC"
        " LIMIT ?", (skel, cap)).fetchall()
    words = [r["word"] for r in rows] or [word]
    if word.lower() not in [w.lower() for w in words]:
        words.append(word)
    return words


def plan_query(conn: sqlite3.Connection, p: SearchParams):
    """Return (fts_table, match_string, whole_words, parsed, effective_mode).

    match_string is None when there is no text query. whole_words is the list
    of plain words to enforce with wb_match() when the whole-word toggle is on.
    """
    pq = querylex.parse(p.q)
    if pq.is_empty():
        return None, None, [], pq, p.mode
    mode = p.mode
    if mode == "exact":
        # whole query as one phrase
        phrase = " ".join(pq.positive_words()) or p.q.strip()
        return "entries_fts", '"{}"'.format(phrase.replace('"', "")), \
            ([phrase] if p.whole_word else []), pq, "exact"
    if mode == "fuzzy":
        tq = trigram_query(pq.positive_words())
        return "entries_trgm", tq, [], pq, "fuzzy"
    if mode == "phonetic":
        # OR together corpus spelling-variants of each query word
        groups = []
        for w in pq.positive_words():
            variants = _phonetic_variants(conn, w)
            groups.append("(" + " OR ".join('"{}"'.format(v) for v in variants) + ")")
        if not groups:
            return None, None, [], pq, "phonetic"
        match = " AND ".join(groups)
        if pq.excludes:
            match += " NOT (" + " OR ".join('"{}"'.format(w) for w in pq.excludes) + ")"
        return "entries_fts", match, [], pq, "phonetic"
    # auto / terms
    match = querylex.fts_match(pq)
    ww = pq.positive_words() if p.whole_word else []
    return "entries_fts", match, ww, pq, mode


def run_search(
    conn: sqlite3.Connection,
    p: SearchParams,
    page_size: int,
    with_facets: bool = True,
    limit_override: int | None = None,
    with_items: bool = True,
):
    """Returns dict with results, total, facets, fuzzy flag, item analytics."""
    note_tables(conn, p)
    where, args = build_filters(conn, p)
    fts_table, match, whole_words, pq, eff_mode = plan_query(conn, p)
    fuzzy = False

    # whole-word enforcement (only over FTS-narrowed rows)
    ww_where = list(where)
    ww_args = list(args)
    for w in whole_words:
        ww_where.append("wb_match(e.entry_text, ?)")
        ww_args.append(w)

    def _query_with_fts(fts_tab: str, m: str, w: list[str], a: list):
        # Two shapes of the same hit set. The page of twenty needs each hit's
        # rank and its highlighted snippet. Everything that only COUNTS hits
        # takes the lean one, and takes it MATERIALIZED: left to itself the
        # planner answers "pardon in the Patent Rolls" by walking all 187,298
        # patent entries and asking the FTS index about each, which is 23
        # seconds of work to count 16,189 rows the index could hand over in a
        # tenth of one. Materializing pins the hits as the outer loop.
        hits = (
            f"WITH hits AS (SELECT rowid AS hid, rank AS r,"
            f" snippet({fts_tab}, 0, ?, ?, ' … ', 32) AS snip"
            f" FROM {fts_tab} WHERE {fts_tab} MATCH ?)")
        counted = (f"WITH hits AS MATERIALIZED (SELECT rowid AS hid"
                   f" FROM {fts_tab} WHERE {fts_tab} MATCH ?)")
        # the lean one with each hit's rank, for the one pass, which keeps it
        # to choose the page by (_RANK_COLS); no count reads it
        ranked = (f"WITH hits AS MATERIALIZED (SELECT rowid AS hid, rank AS r"
                  f" FROM {fts_tab} WHERE {fts_tab} MATCH ?)")
        # NON-RECORDS SINK. bm25 rewards term density, so the furniture of a
        # printed book outranks the records it surrounds. All ten top hits for
        # `Sackville` are a publisher's advertisements and a bookplate, and the
        # first hit for `york` -- the likeliest search on this site -- was
        # "York, March 2, | York. March 4, York. March 5, York.", the left-hand
        # date column of a Calendar page, scooped up as an entry.
        #
        # etl.textclass and scripts/margin_columns.py decide what is not a
        # record. This ORDER BY is the ONLY place that reads their verdict:
        # until it did, all 2,479 classified rows changed nothing on the site
        # and the Sackville case the classifier was written for was still the
        # first thing a reader saw.
        #
        # The length key is a second, coarser fault and not a spare copy of the
        # first: entries that are a whole printed index, or dozens of real
        # writs fused into one 199,175-character row. It is a backstop for the
        # giants nothing has classified yet. It does NOT catch margin columns,
        # which are ~50 characters long -- reaching for it there is what sent
        # an earlier attempt at this after the wrong tail of the distribution.
        #
        # DEMOTED, never excluded: a reading is not hidden, it only stops
        # outranking real records.
        order = "ORDER BY " + ", ".join(_rank_keys(p) + list(_ORDER_TAIL))
        sel = _select_cols(conn) + ", h.snip AS snip"
        sql = hits + " " + _assemble(sel, w, order + " LIMIT ? OFFSET ?", fts=True)
        count_sql = counted + " " + _assemble("SELECT COUNT(*) AS n", w, fts=True)
        def page_sql(kept: list[str]) -> str:
            """The page, once the one pass has chosen its ids from its table
            by the same keys and the same flags every count reads: the same
            columns and joins and ORDER BY as `sql`, over those ids alone,
            so the same rows in the same order, with a snippet written for
            each row on the page instead of for every hit. Its filters are
            not asked again; every id passed them to be in the table and
            its flags. Bound: the page's LIMIT and OFFSET, then `pre`'s
            first three, the snippet's marks and the match.

            ONE SCAN OF THE HITS, NOT A LOOKUP PER ROW, and the rank the
            table kept. Joined to the page by rowid, FTS5 seeks each row in
            every phrase's doclist, and the seek walks a long doclist from
            its start: the page of `westminster` took 2,012 ms that way and
            71 ms as one scan that writes snippets only where the id is on
            the page, and an export asks for 5,000 rows. And bm25 re-reads
            every phrase's doclist at each seek, so asking the index for
            the rank made the page of /search?q=chalice&mode=fuzzy, a
            trigram search of many phrases, 7.6 s. The unary plus keeps the
            id test out of the index's hands, so it filters the one scan."""
            chosen = _assemble(
                "SELECT e.id AS pid, e.sort_rank AS r", _matched_where(kept),
                "ORDER BY " + ", ".join([f"e.{c}" for c in _RANK_COLS]
                                        + list(_ORDER_TAIL))
                + " LIMIT ? OFFSET ?", matched=True)
            return (f"WITH page AS MATERIALIZED ({chosen}),"
                    f" hits AS (SELECT {fts_tab}.rowid AS hid,"
                    f" (SELECT pg.r FROM page pg"
                    f" WHERE pg.pid = {fts_tab}.rowid) AS r,"
                    f" snippet({fts_tab}, 0, ?, ?, ' … ', 32) AS snip"
                    f" FROM {fts_tab} WHERE {fts_tab} MATCH ?"
                    f" AND +{fts_tab}.rowid IN (SELECT pid FROM page)) "
                    + _assemble(sel, [], order, fts=True))
        return (counted, ranked, sql, count_sql, page_sql,
                [SNIP_OPEN, SNIP_CLOSE, m] + a)

    limit = limit_override if limit_override is not None else page_size
    offset = 0 if limit_override is not None else (p.page - 1) * page_size
    flags = None               # set once a text search has been materialized

    rows: list[sqlite3.Row] = []
    total = 0
    facet_args: list = list(ww_args)
    facet_prefix = ""
    facet_fts = False
    matched_prefix = ""        # CTE prefix for analytics over matched entries
    matched_args: list = list(ww_args)
    matched_where = list(ww_where)
    matched_fts = False

    if match:
        hits_cte, ranked_cte, sql, count_sql, page_sql, pre = _query_with_fts(
            fts_table, match, ww_where, ww_args)
        # hits_cte is the lean CTE: one bound parameter, the match string
        eff_match = match

        def counted(cte, csql, m):
            """The total, and the flags of the table it was counted from."""
            if not ONE_PASS:
                return None, conn.execute(csql, [m] + ww_args).fetchone()["n"]
            kept = _materialize_matched(conn, p, cte, m, whole_words)
            return kept, _count_matched(conn, kept)

        flags, total = counted(ranked_cte, count_sql, eff_match)
        # auto mode: fall back to trigram fuzzy if exact stemmed found nothing
        if total == 0 and eff_mode == "auto":
            tq = trigram_query(pq.positive_words())
            if tq:
                (hits_cte, ranked_cte, sql, count_sql, page_sql,
                 pre) = _query_with_fts("entries_trgm", tq, ww_where, ww_args)
                eff_match = tq
                flags, total = counted(ranked_cte, count_sql, eff_match)
                fuzzy = total > 0
        elif eff_mode == "fuzzy":
            fuzzy = total > 0
        if total and flags is not None:
            # the page chosen from the one pass's table (_RANK_COLS)
            rows = conn.execute(page_sql(flags),
                                [limit, offset] + pre[:3]).fetchall()
        elif total:
            rows = conn.execute(sql, pre + [limit, offset]).fetchall()
        facet_args = [eff_match] + ww_args
        facet_prefix = hits_cte
        facet_fts = True
        matched_prefix = hits_cte
        matched_args = [eff_match] + ww_args
        matched_where = ww_where
        matched_fts = True
    else:
        order = "ORDER BY e.entry_date IS NULL, e.entry_date, e.id"
        sql = _assemble(_select_cols(conn) + ", NULL AS snip", ww_where,
                        order + " LIMIT ? OFFSET ?")
        count_sql = _assemble("SELECT COUNT(*) AS n", ww_where)
        total = conn.execute(count_sql, ww_args).fetchone()["n"]
        rows = conn.execute(sql, ww_args + [limit, offset]).fetchall()

    facets = {}
    if with_facets and total:
        facets = (_facet_counts(conn, _matched_where(flags), [], "", False,
                                matched=True) if flags is not None
                  else _facets(conn, ww_where, facet_args, facet_prefix,
                               facet_fts))

    # The timebar's surface, counted even where this window holds nothing.
    # The facets above are skipped on a zero total because there is nothing
    # to narrow, but a query that returns nothing BETWEEN THESE YEARS still
    # has answers somewhere, and the handles that reach them are drawn on
    # this series. Skipping it would strand the reader on an empty page whose
    # only way out was the address bar.
    #
    # Not computed for the bare page. With no query and no filter this is
    # the whole corpus grouped by year, and the page does not draw a timebar
    # over "everything" any more than it lists every entry: the condition
    # here is the same one search.html renders under, so the aggregate is
    # paid for exactly when it is shown.
    year_series = []
    if with_facets and (p.q or p.has_filters()):
        year_series = _year_series(conn, p, whole_words, facet_prefix,
                                   facet_fts,
                                   facet_args[:1] if facet_fts else [],
                                   flags=flags)

    items = {}
    if with_items and total:
        items = _item_analytics(conn, matched_where, matched_args,
                                matched_prefix, matched_fts, p.etype,
                                flags=flags)

    menus = {}
    if with_facets and total:
        menus = _menu_choices(conn, p, whole_words, facets, items,
                              facet_prefix, facet_fts,
                              facet_args[:1] if facet_fts else [],
                              flags=flags)

    return {
        "rows": rows,
        "total": total,
        "facets": facets,
        "year_series": year_series,
        "menus": menus,
        "fuzzy": fuzzy,
        "tokens": pq.positive_words(),
        "parsed": pq,
        "effective_mode": eff_mode,
        "items": items,
        "explain": querylex.explain(pq, mode=eff_mode, whole_word=p.whole_word),
    }


def _count_matched(conn, flags) -> int:
    """The results total, from the table `_materialize_matched` wrote."""
    sql = _assemble("SELECT COUNT(*) AS n", _matched_where(flags), matched=True)
    return conn.execute(sql).fetchone()["n"]


def _facets(conn, where, facet_args, facet_prefix, facet_fts):
    """The counts beside every filter, over the matched set.

    With no bound parameters this is the whole corpus as every reader sees
    it, and it is not cheap: on the served corpus the confidence facet
    alone took 1.31s, the place facet 1.10s and the county facet 0.91s,
    each one grouping over every entry, on every visit to a bare /search.
    Memoised on the same corpus-file stamp as the rest.
    """
    if not facet_args:
        return memo_whole_corpus(
            conn, ("facets", tuple(where), facet_prefix or "", bool(facet_fts)),
            lambda: _facet_counts(conn, where, facet_args, facet_prefix,
                                  facet_fts))
    return _facet_counts(conn, where, facet_args, facet_prefix, facet_fts)


def _facet_counts(conn, where, facet_args, facet_prefix, facet_fts,
                  matched: bool = False):
    def fquery(group_sel: str, group_by: str, extra: str = ""):
        body = _assemble(group_sel, where, f"GROUP BY {group_by} {extra}",
                         fts=facet_fts, matched=matched)
        fsql = (facet_prefix + " " + body) if facet_prefix else body
        # plain dicts, not sqlite3.Row: the memo above stores JSON, and a
        # dict reads the same way to both _menu_choices and Jinja
        return [dict(r) for r in conn.execute(fsql, facet_args).fetchall()]

    facets = {}
    facets["kings"] = fquery(
        "SELECT m.short_code AS code, m.name AS label, COUNT(*) AS n",
        "m.short_code, m.name", "ORDER BY n DESC")
    facets["rolls"] = fquery(
        "SELECT rt.code AS code, rt.name AS label, COUNT(*) AS n",
        "rt.code, rt.name", "ORDER BY n DESC")
    facets["confs"] = fquery(
        "SELECT e.date_confidence AS code, e.date_confidence AS label,"
        " COUNT(*) AS n", "e.date_confidence", "ORDER BY n DESC")
    facets["counties"] = [
        r for r in fquery("SELECT l.county AS label, COUNT(*) AS n",
                          "l.county", "ORDER BY n DESC LIMIT 11")
        if r["label"]][:10]
    facets["locations"] = [
        r for r in fquery(
            "SELECT l.slug AS code, l.canonical_name AS label, COUNT(*) AS n",
            "l.slug, l.canonical_name", "ORDER BY n DESC LIMIT 11")
        if r["code"]][:10]
    return facets


def _year_series(conn, p, whole_words, prefix, fts, head_args, flags=None):
    """This search's entries counted by year, IGNORING the year filter.

    The surface the timebar draws, in the shape the shared `entry_filter`
    macro reads: [{key, n}], one element per year that holds anything. Every
    other page with a list of entries hands it a histogram over the whole
    record; this is search's.

    Counted with the date pair skipped, for the reason `build_filters` gives:
    a distribution counted inside its own window is a single bar, and the
    handles that would widen it again are drawn on the axis it just collapsed.
    So the plot shows where the answers to THIS query are across all the
    years the query can reach, and the window is the part of it in force.

    One aggregate, and a cheap one. It names no joined table of its own, so
    `_assemble` hands it the query without volumes, monarchs, roll types or
    locations bolted on unless a filter already wanted them, and the year
    index covers it. The unfiltered case is the whole corpus grouped by year,
    which is the 0.04s query that docstring measures.

    With `flags`, the search was materialized and the date pair is a flag
    there, so the axis is read back from it with that flag lifted.
    """
    if flags is not None:
        sql = _assemble("SELECT e.year AS key, COUNT(*) AS n",
                        _matched_where(flags, skip="date"),
                        "GROUP BY e.year HAVING e.year IS NOT NULL"
                        " ORDER BY e.year", matched=True)
        return [{"key": r["key"], "n": r["n"]} for r in conn.execute(sql)]
    where, args = build_filters(conn, p, skip="date")
    for w in whole_words:
        where.append("wb_match(e.entry_text, ?)")
        args.append(w)
    body = _assemble("SELECT e.year AS key, COUNT(*) AS n", where,
                     "GROUP BY e.year HAVING e.year IS NOT NULL"
                     " ORDER BY e.year", fts=fts)
    sql = (prefix + " " + body) if prefix else body
    rows = conn.execute(sql, list(head_args) + args).fetchall()
    return [{"key": r["key"], "n": r["n"]} for r in rows]


def _item_analytics(conn, where, args, prefix, fts, etype, flags=None):
    """Counts that distinguish documents from acts from people, over the matched
    entry set. This is what powers 'N documents · M acts · K people'.

    Each type carries both numbers because they answer different questions and
    are not interchangeable: `n` acts of this kind were enrolled, across
    `entries` documents. Filtering on a type selects documents, so a count
    offered beside that filter must be the second one.
    """
    if flags is not None:
        # a materialized search: its ids are a table, and the counts carry
        # no bound parameter but the act type, so they must not reach the
        # whole-corpus memo below, whose key cannot see the table
        matched = _assemble("SELECT e.id", _matched_where(flags), matched=True)
        scoped, scope_args = [f"ei.entry_id IN ({matched})"], []
        if etype:
            # `+` KEEPS THE TYPE OUT OF THE INDEX'S HANDS. Written plainly
            # the planner walked every act of the type in the corpus by
            # idx_items_type and tested each against the table: all 40,792
            # grant acts, to count the 1,935 an `abbot` search holds (838 ms
            # cold, 129 to 164 ms warm, on the served corpus, 2026-11-04).
            # With `+` it probes idx_items_entry for the table's ids instead
            # (52 ms cold, 15 to 27 ms warm). Asked again on 2026-11-06 of
            # searches where the type is most of the hits (pardon 79%, order
            # 78%), the two take the same time and give the same answer, so
            # the table's ids are never the dearer way in.
            scoped.append("+ei.item_type = ?")
            scope_args.append(etype)
        return _item_counts(conn, " WHERE " + " AND ".join(scoped),
                            scope_args, matched, False, [])
    sel_ids = _assemble("SELECT e.id", where, "", fts=fts)
    matched = (prefix + " " + sel_ids) if prefix else sel_ids
    # An unfiltered page asks for every entry, and then "entry_id IN (every
    # entry id)" is a question with no question in it: entry_items.entry_id and
    # entry_persons.entry_id are both NOT NULL REFERENCES entries(id), so the
    # foreign key already promises every row passes. SQLite does not know that
    # and re-checked it once per row, which cost 1.1s on the items and 1.0s on
    # the people count to exclude nothing. Asked plainly, the same two numbers
    # come back identical.
    whole_corpus = not where and not prefix and not fts
    scoped = [] if whole_corpus else [f"ei.entry_id IN ({matched})"]
    scope_args = [] if whole_corpus else list(args)
    if etype:                # restrict items by etype too, if the user filtered
        scoped.append("ei.item_type = ?")
        scope_args.append(etype)
    item_where = (" WHERE " + " AND ".join(scoped)) if scoped else ""
    # No bound parameters means this is the whole corpus as every reader sees
    # it. The fast path above cannot fire on a corpus that collapses repeated
    # readings, because `where` then always carries the canonical clause that
    # hides them and the foreign key no longer promises every row belongs to a
    # shown entry -- counting over all of entry_items would double-count a
    # writ enrolled twice. So the filter stands and the ANSWER is memoised
    # instead: 2.7s on the items and 2.8s on the people, on every unfiltered
    # /search and /topic.
    if not scope_args and not args:
        return memo_whole_corpus(
            conn, ("items", tuple(where), prefix, fts, etype or ""),
            lambda: _item_counts(conn, item_where, scope_args, matched,
                                 whole_corpus, args))
    return _item_counts(conn, item_where, scope_args, matched,
                        whole_corpus, args)


def _item_counts(conn, item_where, scope_args, matched, whole_corpus, args):
    """The two counts themselves, so the memo above has one thing to call."""
    by_type = conn.execute(
        f"SELECT ei.item_type AS t, COUNT(*) AS n,"
        f" COUNT(DISTINCT ei.entry_id) AS entries FROM entry_items ei"
        f"{item_where}"
        f" GROUP BY ei.item_type ORDER BY n DESC", scope_args).fetchall()
    total_items = sum(r["n"] for r in by_type)
    people = conn.execute(
        "SELECT COUNT(DISTINCT ep.person_id) AS n FROM entry_persons ep"
        + ("" if whole_corpus else f" WHERE ep.entry_id IN ({matched})"),
        [] if whole_corpus else args).fetchone()["n"]
    return {
        "total_items": total_items,
        "distinct_people": people,
        "by_type": [
            {"type": r["t"], "label": itemtypes.TYPE_LABELS.get(r["t"], r["t"]),
             "n": r["n"], "entries": r["entries"]} for r in by_type],
    }


def _menu_choices(conn, p, whole_words, facets, items, prefix, fts, pre_head,
                  flags=None):
    """What each single-choice filter menu may offer, and the entry count that
    choosing it returns.

    A menu whose value is already set cannot be counted like the sidebar is.
    The sidebar lists what is in the current results, so once a roll type is
    chosen the only roll type left in them is that one, and the menu would be
    reduced to the choice already made. Counting a group with its own filter
    lifted keeps every alternative on offer and keeps the number beside it
    true, because choosing one of them replaces the current choice rather than
    adding to it. Costs one query per group, and only for a group the reader
    has actually filtered on.
    """
    def lifted(field):
        where, args = build_filters(conn, p, skip=field)
        for w in whole_words:
            where.append("wb_match(e.entry_text, ?)")
            args.append(w)
        return where, args

    def regrouped(field, select, group):
        if flags is not None:
            sql = _assemble(select, _matched_where(flags, skip=field),
                            f"GROUP BY {group} ORDER BY n DESC", matched=True)
            return [{"code": r["code"], "label": r["label"], "n": r["n"]}
                    for r in conn.execute(sql)]
        where, args = lifted(field)
        body = _assemble(select, where, f"GROUP BY {group} ORDER BY n DESC",
                         fts=fts)
        sql = (prefix + " " + body) if prefix else body
        return [{"code": r["code"], "label": r["label"], "n": r["n"]}
                for r in conn.execute(sql, pre_head + args)]

    def rows_of(key):
        return [{"code": r["code"], "label": r["label"], "n": r["n"]}
                for r in facets.get(key, [])]

    rolls = regrouped(
        "roll", "SELECT rt.code AS code, rt.name AS label, COUNT(*) AS n",
        "rt.code, rt.name") if p.roll else rows_of("rolls")
    confs = regrouped(
        "conf", "SELECT e.date_confidence AS code, e.date_confidence AS label,"
        " COUNT(*) AS n", "e.date_confidence") if p.conf else rows_of("confs")

    if p.etype:
        if flags is not None:
            matched = _assemble("SELECT e.id",
                                _matched_where(flags, skip="etype"),
                                matched=True)
            pre_head, args = [], []
        else:
            where, args = lifted("etype")
            ids = _assemble("SELECT e.id", where, "", fts=fts)
            matched = (prefix + " " + ids) if prefix else ids
        etypes = [
            {"code": r["code"],
             "label": itemtypes.TYPE_LABELS.get(r["code"], r["code"]),
             "n": r["n"]}
            for r in conn.execute(
                f"SELECT ei.item_type AS code, COUNT(DISTINCT ei.entry_id) AS n"
                f" FROM entry_items ei WHERE ei.entry_id IN ({matched})"
                f" GROUP BY ei.item_type ORDER BY n DESC", pre_head + args)]
    else:
        etypes = [{"code": b["type"], "label": b["label"], "n": b["entries"]}
                  for b in items.get("by_type", [])]

    return {
        "rolls": [r for r in rolls if r["code"]],
        "etypes": [r for r in etypes if r["code"] in itemtypes.TYPE_LABELS],
        "confs": [r for r in confs if r["code"]],
    }


def item_snippets(conn: sqlite3.Connection, entry_ids: list[int],
                  p: SearchParams) -> dict[int, str]:
    """Best matching *item* per entry, for focus mode. Returns {entry_id: snip}
    with SNIP markers. Empty when no text query or no item index."""
    if not entry_ids:
        return {}
    _, match, _, pq, mode = plan_query(conn, p)
    if not match or mode == "fuzzy":
        return {}
    ph = ",".join("?" for _ in entry_ids)
    try:
        rows = conn.execute(
            f"WITH ihits AS (SELECT rowid AS iid, rank AS r,"
            f" snippet(items_fts, 0, ?, ?, ' … ', 40) AS snip"
            f" FROM items_fts WHERE items_fts MATCH ?)"
            f" SELECT ei.entry_id AS eid, ih.snip AS snip, ih.r AS r"
            f" FROM ihits ih JOIN entry_items ei ON ei.id = ih.iid"
            f" WHERE ei.entry_id IN ({ph}) ORDER BY ih.r",
            [SNIP_OPEN, SNIP_CLOSE, match] + entry_ids).fetchall()
    except sqlite3.OperationalError:
        return {}
    best: dict[int, str] = {}
    for r in rows:
        if r["eid"] not in best:
            best[r["eid"]] = r["snip"]
    return best


# ---- more like this ---------------------------------------------------------
#
# What makes an entry findable is not its formula but its unusual words. A
# calendar entry is nine tenths boilerplate ("the king, to all whom", "grant",
# "Westminster"), so matching on shared common wording returns the whole
# corpus. Matching on the words that are rare across the corpus, and are in
# this entry anyway, returns entries about the same sort of matter. A word read
# only once or twice is usually an OCR accident, so those are skipped too.
SIMILAR_MIN_DF = 3          # below this, a word is more likely a misreading
SIMILAR_MAX_DF = 2500       # above this, a word describes too much to narrow
SIMILAR_TERMS = 6

_CONTENT_WORD_RE = re.compile(r"[a-z]{4,}")


def distinctive_terms(conn: sqlite3.Connection, text: str,
                      k: int = SIMILAR_TERMS) -> list[str]:
    """The rarest corpus words this text contains, rarest first."""
    words = {w for w in _CONTENT_WORD_RE.findall(ascii_fold(text).lower())}
    if not words:
        return []
    ph = ",".join("?" for _ in words)
    try:
        return [r[0] for r in conn.execute(
            f"SELECT word FROM word_vocab WHERE word IN ({ph})"
            f" AND freq BETWEEN ? AND ? ORDER BY freq LIMIT ?",
            (*words, SIMILAR_MIN_DF, SIMILAR_MAX_DF, k))]
    except sqlite3.OperationalError:
        return []                      # corpus built without a word vocabulary


def similar_entries(conn: sqlite3.Connection, entry_id: int, text: str,
                    limit: int = 5, exclude=()) -> tuple[list, list[str]]:
    """Entries whose wording is closest to this one, and the words that link
    them. Returns ([], []) when nothing distinctive can be matched, so the
    caller shows nothing rather than a section of near-random entries."""
    terms = distinctive_terms(conn, text)
    if not terms:
        return [], []
    skip = {entry_id, *exclude}
    ph = ",".join("?" for _ in skip)
    # The volume comes along because act, place and date are not enough to tell
    # two of these apart when the roll enrolled one act twice, or when two scans
    # of one printed page were both read: the entry page adds it where a label
    # would otherwise repeat, and neither reading is dropped to avoid the
    # collision. It is the volume as the breadcrumb names it, not the internal
    # code, because "Patent Rolls, Edward II (1313 to 1317)" tells them apart
    # and "patent/ia_calendarpatentr11offigoog" tells only a machine apart.
    # A corpus with no volumes table still answers, with no volume: the
    # disambiguator is a nicety and the neighbours are the point.
    vol_col, vol_join = \
        "COALESCE(v.title, v.volume_code) AS volume_code", \
        " LEFT JOIN volumes v ON v.id = e.volume_id"
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                        " AND name='volumes'").fetchone():
        vol_col, vol_join = "NULL AS volume_code", ""
    try:
        rows = conn.execute(
            f"SELECT e.slug, e.entry_date, e.primary_type, e.text_hash,"
            # An untyped, unplaced, undated entry has nothing left to put
            # in a link, and rendered as the bare word "Entry" -- a row in
            # "Entries like this one" that named nothing and went nowhere a
            # reader could predict. Its opening words are the one thing it
            # always has.
            f" substr(e.entry_text, 1, 90) AS head,"
            f" {vol_col},"
            f" l.canonical_name AS location_name"
            f" FROM entries_fts f JOIN entries e ON e.id = f.rowid"
            f"{vol_join}"
            f" LEFT JOIN locations l ON l.id = e.location_id"
            f" WHERE entries_fts MATCH ? AND e.id NOT IN ({ph})"
            f" ORDER BY bm25(entries_fts) LIMIT ?",
            (" OR ".join(f'"{t}"' for t in terms), *skip, limit * 4)).fetchall()
    except sqlite3.OperationalError:
        return [], []
    out: list = []
    seen: set = set()
    for r in rows:                     # one row per wording: twins say nothing
        key = r["text_hash"] or r["slug"]
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
        if len(out) >= limit:
            break
    return out, terms


# ---- people (unchanged behavior) -------------------------------------------

# The fold every spelling is compared in. It lives in etl.textnorm, because
# etl.precompute writes each person's spellings folded by it (person_folds,
# read below); the name is kept, since the tests count its calls.
_search_fold = search_fold


def _letters(s: str) -> list:
    """Each letter of `s` and how often it occurs, for _shared_letters."""
    return [(c, s.count(c)) for c in set(s)]


def _shared_letters(letters: list, s: str) -> int:
    """How many letters `s` shares with the string `letters` was counted
    from, repeats included: the count difflib's quick_ratio() is made of
    (2.0 * this / (len(a) + len(b))), without building a SequenceMatcher."""
    return sum(min(k, s.count(c)) for c, k in letters)


# How close a name has to be before a person is offered as a match at all.
# Not a cap on how many are compared: every candidate is scored (match_people).
PERSON_MIN_SCORE = 0.8


# Where the narrowing below is asked (_persons_who_can_score says why): plan
# choices, measured, and no cap on any answer.
NARROW_QUERY_LETTERS = 9
NARROW_LAST_LETTERS = 3


def _persons_who_can_score(conn, qn: str, qlast: str, qfore_key: str,
                           skel: str, usable: bool | None = None
                           ) -> tuple[str, tuple] | None:
    """A compound SELECT of the persons match_people can list, and its
    arguments: those holding a spelling one of the walk's comparisons can
    pass at PERSON_MIN_SCORE, and those it could find the query's identity
    in. None where the corpus holds no folds written by this code's fold
    (etl.precompute.person_folds_usable, or `usable` where the caller has
    asked it already), or where they would not narrow (below): every
    candidate is then walked, as before.

    A WALK IT REFUSES IS A WALK THIS REFUSES. The walk compares a fold `nn`
    in three ways, each behind a bound that costs nothing, at a floor of at
    least PERSON_MIN_SCORE: it holds the query whole (`qn in nn`, for a
    query of 4 letters or more), or the whole fold's length passes
    `2 * min / (len + len)`, or its last word's passes the same times 0.97.
    The lengths are asked here in the walk's own expressions, every length
    that can pass listed (none past twice the query's: there the bound is
    under 2/3), so a person this leaves out has no spelling the walk would
    compare, scores 0, and cannot be listed; nor can it be an identity,
    since every person whose surname is the query's sound is kept. Leaving
    out a person the walk would score nothing changes neither the page nor
    where the walk stops (docs/review/2026-11-07-the-fold-at-build-time.md).
    For `j a` it keeps 10 persons of 285,423, where the walk read 213,746.

    ASKED ONLY WHERE IT NARROWS. Building the set costs a scan of the folds
    in each window, so where the windows hold most folds it costs more than
    it saves: `william`'s statement took 2,040 ms with it against 1,205
    without, `john atte wode a` 5,866 against 4,369. On the served corpus a
    whole-fold window holds 0.0% of the 498,243 folds for a query of up to 5
    letters, 1.1% at 6, 14.6% at 8, 23.9% at 9, then 47.0% at 10; a last
    word's window holds 272 persons for 2 letters, 30,893 for 3 and about
    74,000 for 4. So the set is asked for a query of NARROW_QUERY_LETTERS or
    fewer whose last word has NARROW_LAST_LETTERS or fewer, which is where a
    `LIKE '%x%'` holds nearly every person. Either way the answer is the
    same; this chooses a plan, it cuts nothing.

    THE SET DRIVES. match_people reads these persons by rowid and asks each
    whether it is a candidate (its key in the sound set, or its name holding
    the last word), the same two tests on the same row as the UNION of the
    two index lookups it reads otherwise, so the same rows; by rowid in
    ascending id, so the GROUP BY needs no sorter and each person's
    spellings join in the order they always have. An INTERSECT of the two
    sets gave the same rows and paid for building the candidates' set
    whole: the statement alone, on a clone, on battery, `j a` 4,184 ms
    plain, 815 by INTERSECT, 1 driving; `john a` 3,879, 992, 263; `edward
    i` 3,255, 1,485, 843."""
    lq, llast = len(qn), len(qlast)
    if lq > NARROW_QUERY_LETTERS or llast > NARROW_LAST_LETTERS:
        return None
    if not (person_folds_usable(conn) if usable is None else usable):
        return None
    full = [n for n in range(1, 2 * lq + 2)
            if 2.0 * min(lq, n) / (lq + n) >= PERSON_MIN_SCORE]
    last = [n for n in range(1, 2 * llast + 2)
            if 2.0 * min(llast, n) / (llast + n) * 0.97 >= PERSON_MIN_SCORE]
    parts, params = [], []
    if full:
        parts.append("SELECT person_id FROM person_folds WHERE fold_len IN"
                     f" ({','.join('?' * len(full))})")
        params += full
    if last:
        parts.append("SELECT person_id FROM person_folds WHERE last_len IN"
                     f" ({','.join('?' * len(last))})")
        params += last
    if lq >= 4:
        parts.append("SELECT person_id FROM person_folds"
                     " WHERE instr(fold, ?) > 0")
        params.append(qn)
    if qfore_key:
        parts.append("SELECT id FROM persons WHERE surname_key = ?")
        params.append(skel)
    if not parts:
        parts.append("SELECT person_id FROM person_folds WHERE 0")
    return " UNION ".join(parts), tuple(params)


# What a candidate's folds are joined by where the walk reads them. The fold
# keeps a-z and single spaces and nothing else (etl.textnorm.search_fold), so
# no fold holds it and the split gives back each fold whole; a test asks the
# fold of every one of etl.precompute.fold_probes().
FOLD_JOIN = "|"


def _variants_of(conn, person_id) -> str:
    """A listed person's variants as the candidate statement joined them
    before it read the folds: GROUP_CONCAT over the person's rows, asked by
    the same equality on person_id, so through the same index and in its
    order (UNIQUE(person_id, variant_name) on every corpus this project
    builds)."""
    return conn.execute(
        "SELECT COALESCE(GROUP_CONCAT(v.variant_name, '; '), '')"
        " FROM person_variants v WHERE v.person_id = ?",
        (person_id,)).fetchone()[0]


def match_people(conn: sqlite3.Connection, q: str, limit: int = 6) -> list[dict]:
    import difflib
    from etl.forenames import forename_key
    qn = _search_fold(q)
    if len(qn) < 3:
        return []
    qtokens = qn.split()
    qlast = qtokens[-1]
    qfore_key = forename_key(qtokens[0]) if len(qtokens) >= 2 else ""
    # SQL prefilter keeps this fast at tens of thousands of persons: only score
    # candidates sharing the query's surname-sound or containing the last token.
    # The surname-sound set is EXPANDED through the editors' printed cross-
    # references (name_xrefs: "Hastang. See Hastynges."), so a spelling the
    # phonetic key cannot bridge still finds its family, for every person of
    # that surname, not just the ones an index page happened to cite.
    #
    # EVERY CROSS-REFERENCE IS READ, FROM TWO INDEXES. Until 2026-11-07 this
    # was `WHERE ? IN (source_key, target_key) LIMIT 12`. The OR across two
    # columns planned as `SCAN name_xrefs` (98,047 rows) although
    # idx_xrefs_source and idx_xrefs_target exist: about 30 ms a search on
    # the served corpus for a key in 12 rows or fewer, where the two lookups
    # take 0.03 to 1.2 ms. And with no ORDER BY the 12 rows it kept were the
    # first in rowid order, the order the index pages were harvested in:
    # 2,443 of the 49,326 keys stand in more than 12 rows (`in` 365, `york`
    # 256, `ihn`, which `john` folds to, 215). So "de la pole" never reached
    # the person who holds "William de la Pole" 1,506 times, filed under
    # Keynes by "Pole. See Poole Keynes", the 50th of its key's 70 rows, and
    # no reader could see that the list was cut.
    #
    # WHAT IT COSTS IS THE HEAVY KEYS' CANDIDATES. The statement below sorts
    # every candidate before its first row, so a wider sound set is paid for
    # even when the walk stops early: `alice of joan` 557 to 1,599 ms,
    # `richard of york` 145 to 401 (the review of 2026-11-07). Most of it is
    # index headings the harvest cut after a preposition: 293 of `in`'s 365
    # rows are names like "Wutton in", keyed `in` by their last word, and
    # they bring 265 of its 321 other keys. That is the harvest's to refuse
    # (etl/indexrefs.py _STOP_TOKENS), not this statement's to cut. The
    # sound set binds at most 366 keys (322 measured, for `in`), far inside
    # SQLite's limit on host parameters, which raises rather than truncates.
    # docs/review/2026-11-07-the-person-match-reads-every-cross-reference.md.
    skel = skeleton(qlast)
    skels = {skel}
    try:
        for r in conn.execute(
                "SELECT source_key, target_key FROM name_xrefs"
                " WHERE source_key = ?"
                " UNION ALL SELECT source_key, target_key FROM name_xrefs"
                " WHERE target_key = ?", (skel, skel)):
            skels.update((r[0], r[1]))
    except sqlite3.OperationalError:
        pass                              # corpus without a name_xrefs table
    qmarks = ",".join("?" * len(skels))
    # THE CANDIDATES ARE FOUND IN TWO INDEXES, NOT IN THE TABLE. Written as
    # one WHERE, `surname_key IN (...) OR LOWER(canonical_name) LIKE ?` was
    # `SCAN p`: every one of 285,423 persons read off a 23-column table on
    # every search, 253 to 531 ms warm on the served corpus and 300 to 600 on
    # the VPS (2026-11-06 and -07). Each half alone is a narrow lookup: the
    # key in idx_persons_surname_key, the name in idx_persons_attested,
    # which holds canonical_name. Their UNION is exactly the rows the OR is
    # true of, and `p.id IN (...)` reads those persons by rowid in ascending
    # id, so the GROUP BY needs no sorter and each person's spellings still
    # arrive through UNIQUE(person_id, variant_name) in that index's order,
    # the order GROUP_CONCAT joined them in before. Equal entry counts came
    # out in id order off the scan; that order is now stated. The same rows
    # in the same order for every search asked: 150 on the served corpus
    # (59.3 s against 39.4 s) and 60 on the VPS's (33.0 s against 16.4 s),
    # docs/review/2026-11-07-what-holds-a-search-on-the-vps.md.
    #
    # EVERY CANDIDATE IS SCORED. This statement ended `LIMIT 3000` until
    # 2026-11-07, and the candidates arrive best attested first, so past
    # 3,000 the least attested were never scored however well their name
    # matched: 8 of 150 searches on the served corpus reached it (`john`
    # 35,302 candidates, `william` 25,340), and a one-letter last word
    # reaches 212,981. A cut list looks exactly like a whole one.
    lq, llast = len(qn), len(qlast)
    # THE WALK READS THE FOLDS WHERE THE CORPUS HOLDS THEM. Each candidate's
    # distinct folds come from person_folds (etl.precompute writes them from
    # the very spellings the walk compares, person_spellings) in place of its
    # variants, so no spelling is folded here: `john atte wode a` read
    # 213,746 candidates and folded their 573,988 spellings, about 1.6 to
    # 2.0 s of its walk on the laptop (2026-11-07). The score is the max over
    # a person's comparisons, and no bound below can skip one that would
    # raise it, so neither the folds' order (the table's key) nor a fold
    # twice (two spellings folding alike) moves a score, a page or where the
    # walk stops. Only where the table is usable, which since 2026-11-08 asks
    # the corpus as well as the fold (etl.precompute.person_folds_refusal):
    # a stale table read this way would give wrong scores, not only a
    # missing person. The variants a listed person shows are read after the
    # walk, as the statement joined them (_variants_of).
    # docs/review/2026-11-08-the-walk-reads-the-folds.md.
    folds = person_folds_usable(conn)
    # Where the corpus holds the persons' folds, only those who can be listed
    # are read, and each is asked the same two candidate tests on its own row
    # (_persons_who_can_score says why the answer cannot move).
    narrow = _persons_who_can_score(conn, qn, qlast, qfore_key, skel, folds)
    if narrow is None:
        where = (" WHERE p.id IN ("
                 f"SELECT id FROM persons WHERE surname_key IN ({qmarks})"
                 " UNION SELECT id FROM persons WHERE LOWER(canonical_name)"
                 " LIKE ?)")
        params = (*skels, f"%{qlast}%")
    else:
        where = (f" WHERE p.id IN ({narrow[0]})"
                 f" AND (p.surname_key IN ({qmarks})"
                 " OR LOWER(p.canonical_name) LIKE ?)")
        params = (*narrow[1], *skels, f"%{qlast}%")
    if folds:
        spelt = (f" COALESCE(GROUP_CONCAT(f.fold, '{FOLD_JOIN}'), '') AS folds"
                 " FROM persons p LEFT JOIN person_folds f"
                 " ON f.person_id = p.id")
    else:
        spelt = (" COALESCE(GROUP_CONCAT(v.variant_name, '; '), '') AS variants"
                 " FROM persons p LEFT JOIN person_variants v"
                 " ON v.person_id = p.id")
    rows = conn.execute(
        "SELECT p.id, p.slug, p.canonical_name, p.display_name, p.status,"
        " p.entry_count, p.forename, p.surname_key,"
        f"{spelt}{where}"
        " GROUP BY p.id ORDER BY p.entry_count DESC, p.id", params)
    # Each letter of the query and of its last word, counted once: the
    # letters a spelling shares with them bound difflib's ratio as its own
    # quick_ratio() does, without building a matcher for every spelling.
    qletters, lastletters = _letters(qn), _letters(qlast)
    # STOPPING EARLY CHANGES NOTHING. The list is sorted by score and then
    # entries, and the candidates arrive by entries, most first. No spelling
    # scores above 1.0, so once `limit` persons hold 1.0 or more, no person
    # still to come can be placed above any of them: a later one scores no
    # more, has no more entries, and comes later in a stable sort. The one
    # score above 1.0 is an identity's (1.02, below), so the persons who can
    # earn it are counted first, and the walk stops only when every one of
    # them has been met. And it stops only after a row with a count of
    # entries, at least 0: NULL sorts last but counts as 0, so after a
    # negative count a NULL one could otherwise come out higher. A limit
    # that is no count (None, or below 0) slices the whole list, as before.
    settle = limit if isinstance(limit, int) and limit >= 0 else None
    # A PAGE HELD RAISES THE FLOOR. Once `limit` persons are listed, a person
    # still to come reaches the page only by scoring ABOVE the score now
    # `limit`-th: it has no more entries than any of them (they arrive by
    # entries, most first), and an equal score keeps the earlier person
    # first in the stable sort. So a comparison that cannot reach that score
    # is skipped as one that cannot reach PERSON_MIN_SCORE is, and a person
    # who cannot beat it is not listed: the page is the page scoring every
    # comparison gives, for every `limit`. Only a count that is a number is
    # held or held to the floor. The list counts NULL as 0, above a negative
    # count the statement puts before it, and SQLite sorts text above every
    # number while the list counts '' as 0 (an INTEGER column keeps '' as
    # text; the review of 2026-11-07). `john atte wode a` fills its page at
    # 0.875 to 0.933 and its walk cannot stop, since no name holds it whole.
    # A page never held (`j a` lists no one) is not helped.
    # docs/review/2026-11-07-a-page-held-raises-the-floor.md.
    held = [] if settle else None      # the `limit` best scores, a min-heap
    floor_held = PERSON_MIN_SCORE      # the lowest of them, once all are held

    def hold(score):
        nonlocal floor_held
        if len(held) < settle:
            heapq.heappush(held, score)
        elif held[0] < score:
            heapq.heapreplace(held, score)
        if len(held) == settle and held[0] > floor_held:
            floor_held = held[0]

    pending = set()
    if qfore_key and skel.strip():
        pending = {r[0] for r in conn.execute(
            "SELECT id, forename FROM persons WHERE surname_key = ?", (skel,))
            if forename_key(r[1]) == qfore_key}
    perfect = 0
    last_count = None
    scored = []
    try:
        for r in rows:
            if (settle is not None and perfect >= settle and not pending
                    and last_count is not None and last_count >= 0):
                break
            last_count = r["entry_count"]
            # skip bare-forename buckets (no surname): they lump unrelated
            # people together and shouldn't surface as a "person" match
            if not (r["surname_key"] or "").strip():
                continue
            # Exact identity: the query's forename is the same name as the
            # person's (in any Latin/vernacular form) AND the surname-sound
            # matches. Must outrank every partial namesake, so "joan
            # sackville" puts Joan de Sakeville (2 entries, inferred) above
            # the better-attested Sackville men. No spelling scores above
            # 1.0, so an identity's 1.02 is its score and its spellings need
            # no asking.
            if (qfore_key and r["surname_key"] == skel
                    and forename_key(r["forename"]) == qfore_key):
                scored.append((1.02, r["entry_count"] or 0, r))
                if held is not None and isinstance(last_count, (int, float)):
                    hold(1.02)
                pending.discard(r["id"])
                perfect += 1
                continue
            counted = isinstance(last_count, (int, float))
            floor = floor_held if counted else PERSON_MIN_SCORE
            if folds:
                spellings = (r["folds"] or "").split(FOLD_JOIN)
            else:                      # folded one by one, as they are asked
                spellings = (_search_fold(nm) for nm in [r["canonical_name"]]
                             + [v for v in (r["variants"] or "").split("; ")
                                if v])
            best = 0.0
            for nn in spellings:
                if not nn:
                    continue
                # The highest score a spelling can earn, and the cheapest.
                if lq >= 4 and qn in nn:
                    best = 1.0
                    break
                # Scoring every candidate is affordable because difflib's
                # ratio has bounds that cost almost nothing: ratio() <=
                # quick_ratio() <= 2*min(len)/(len+len), quick_ratio being
                # 2 * (the letters the two share, counted with repeats) /
                # (len+len). Both are computed here as difflib computes them,
                # the same floats, and a matcher is built only for ratio().
                # A comparison whose bound is under both the floor (at least
                # PERSON_MIN_SCORE, above) and the best this person already
                # has cannot change whether it is listed or its score, so it
                # is skipped; the score of every person listed is exactly
                # what scoring them all in full gives. The review of
                # 2026-11-07 timed a long query no name holds whole (`john
                # atte wode a`) at 27.15 s, 555,040 matchers built only to
                # ask quick_ratio().
                bound = best if best > floor else floor
                ln = len(nn)
                if (2.0 * min(lq, ln) / (lq + ln) >= bound
                        and 2.0 * _shared_letters(qletters, nn) / (lq + ln)
                        >= bound):
                    best = max(best,
                               difflib.SequenceMatcher(None, qn, nn).ratio())
                    if best > bound:
                        bound = best
                nlast = nn.split()[-1]
                ll = len(nlast)
                if (2.0 * min(llast, ll) / (llast + ll) * 0.97 >= bound
                        and 2.0 * _shared_letters(lastletters, nlast)
                        / (llast + ll) * 0.97 >= bound):
                    best = max(best, difflib.SequenceMatcher(
                        None, qlast, nlast).ratio() * 0.97)
            if best >= PERSON_MIN_SCORE:
                perfect += best >= 1.0
                if best > floor or floor == PERSON_MIN_SCORE:
                    scored.append((best, r["entry_count"] or 0, r))
                    if held is not None and counted:
                        hold(best)
    finally:
        rows.close()                   # a walk stopped early leaves it open
    scored.sort(key=lambda t: (-t[0], -t[1]))
    out = []
    for s, _, r in scored[:limit]:
        out.append({
            "id": r["id"], "slug": r["slug"],
            "canonical_name": r["display_name"] or r["canonical_name"],
            "status": r["status"],
            "entry_count": r["entry_count"],
            "variants": _variants_of(conn, r["id"]) if folds else r["variants"],
            "score": round(s, 3)})
    return out


# How close a spelling has to be before a place is offered as a match at all.
# Not a cap on how many are compared: every place and every recorded spelling
# is still scored (see match_places).
PLACE_MIN_SCORE = 0.66


def match_places(conn: sqlite3.Connection, q: str, limit: int = 60) -> list:
    """Fuzzy place search by modern or medieval spelling. The place table is
    small (~2k rows), so we score every place by edit-similarity against its
    canonical name and every recorded source spelling, plus a phonetic-key
    match, so 'Burdeux' finds Bordeaux and 'Notingham' finds Nottingham."""
    import difflib
    qn = _search_fold(q)
    if len(qn) < 2:
        return []
    qskel = skeleton(qn.split()[-1])
    rows = conn.execute(
        "SELECT l.id, l.slug, l.canonical_name, l.county, l.entry_count,"
        " l.latitude,"
        " COALESCE(GROUP_CONCAT(v.variant_name, '; '), '')"
        # A FOLD MUST NOT COST A WAY IN. `Westminister` is no longer offered
        # as a place of its own, so unless its name travels with Westminster
        # a reader who types it finds nothing. It is one of Westminster's
        # spellings now, and it is scored below like any other.
        f" || CASE WHEN {place_spellings_sql(conn)} = '' THEN ''"
        f"    ELSE '; ' || {place_spellings_sql(conn)} END AS variants"
        " FROM locations l"
        " LEFT JOIN location_variants v ON v.location_id = l.id"
        f" WHERE {place_canonical_sql(conn)}"
        " GROUP BY l.id").fetchall()
    scored = []
    for r in rows:
        names = [r["canonical_name"]] + [
            v for v in (r["variants"] or "").split("; ") if v]
        best = 0.0
        for nm in names:
            nn = _search_fold(nm)
            if not nn:
                continue
            # Cheapest test first, and it is the highest score available: a
            # name that CONTAINS the query cannot be beaten, so nothing else
            # about this place needs asking.
            if len(qn) >= 3 and qn in nn:
                best = 1.0
                break
            if qskel and skeleton(nn.split()[-1]) == qskel:
                best = max(best, 0.83)
            # Edit-similarity is the expensive one, and most of the corpus's
            # 17,466 place spellings cannot possibly reach the score that
            # would matter. difflib's own bounds say so without doing the
            # work: ratio() <= 2*min(len)/(len+len) <= quick_ratio(). Only a
            # ratio that could beat both the score this place already has and
            # the floor for being listed at all can change the answer, so the
            # rest are skipped. Measured on the served corpus: 90-98% of the
            # 17,466 comparisons skipped, every score >= PLACE_MIN_SCORE
            # identical, and match_places 1.0s -> 0.1s on /search?q=pardon.
            bound = best if best > PLACE_MIN_SCORE else PLACE_MIN_SCORE
            lq, ln = len(qn), len(nn)
            if 2.0 * min(lq, ln) / (lq + ln) < bound:
                continue
            sm = difflib.SequenceMatcher(None, qn, nn)
            if sm.quick_ratio() < bound:
                continue
            best = max(best, sm.ratio())
        if best >= PLACE_MIN_SCORE:
            scored.append((best, r["entry_count"] or 0, r))
    scored.sort(key=lambda t: (-t[0], -t[1]))
    hits = [r for _, _, r in scored[:limit]]
    # The number beside a place is the number of entries that place has, so it
    # is counted from the entries. locations.entry_count is stale for 1,380 of
    # the 2,361 rows in the served corpus, and this list sits right beside the
    # search that would contradict it. Counted only for the places returned, so
    # the search page still pays for three rows, not for two thousand.
    live: dict[int, int] = {}
    if hits:
        ph = ",".join("?" * len(hits))
        live = {r["lid"]: r["n"] for r in conn.execute(
            f"SELECT location_id AS lid, COUNT(*) AS n FROM entries"
            f" WHERE location_id IN ({ph}) GROUP BY location_id",
            [r["id"] for r in hits])}
    return [{"slug": r["slug"], "canonical_name": r["canonical_name"],
             "county": r["county"], "entry_count": live.get(r["id"], 0),
             "latitude": r["latitude"], "score": round(s, 3)}
            for (s, _, r) in scored[:limit]]


def match_families(conn: sqlite3.Connection, q: str, limit: int = 3) -> list:
    """Strong family (surname-group) matches for a query, the most-attested
    families whose surname spelling or sound matches, for the search top hits.
    Conservative: only confident matches (exact sound, or close spelling)."""
    import difflib
    qn = _search_fold(q)
    if len(qn) < 3:
        return []
    qlast = qn.split()[-1]
    skel = skeleton(qlast)
    # READ IN THE TABLE'S ORDER, NOT THE KEY'S. `LIKE '%x%'` must ask every
    # person's surname, and given `surname_key IS NOT NULL` the planner chose
    # to walk idx_persons_surname_key and fetch each row by rowid in key
    # order: 285,423 persons read at random, 892 to 2,571 ms warm a search
    # on the served corpus (2026-11-06). NOT INDEXED reads them in rowid
    # order instead, 3.3 times faster over 39 searches (48.6 s against
    # 14.7 s). The walk handed the groups over in key order, so families
    # with equal entries came out by surname_key; that order is now stated,
    # since a scan grouped by a sorter does not promise it: unstated, 20 of
    # the 39 swapped two such families.
    rows = conn.execute(
        "SELECT surname_key,"
        " (SELECT surname FROM persons p2 WHERE p2.surname_key = p.surname_key"
        "  AND surname IS NOT NULL AND surname <> '' GROUP BY surname"
        "  ORDER BY (CASE WHEN surname LIKE '%''' THEN 1 ELSE 0 END),"
        "  SUM(entry_count) DESC LIMIT 1) AS label,"
        " COUNT(*) AS members, SUM(entry_count) AS entries"
        " FROM persons p NOT INDEXED"
        " WHERE surname_key IS NOT NULL AND surname_key <> ''"
        " AND (surname_key = ? OR LOWER(surname) LIKE ?)"
        " GROUP BY surname_key ORDER BY entries DESC, surname_key LIMIT 12",
        (skel, f"%{qlast}%")).fetchall()
    out = []
    for r in rows:
        label = (r["label"] or "").rstrip(" '.,")
        if not label:
            continue
        ln = _search_fold(label)
        score = 1.0 if r["surname_key"] == skel else \
            difflib.SequenceMatcher(None, qlast, ln.split()[-1]).ratio()
        if score >= 0.8 or (len(qlast) >= 4 and qlast in ln):
            out.append({"key": r["surname_key"], "label": label,
                        "members": r["members"], "entries": r["entries"] or 0,
                        "score": round(score, 3)})
    out.sort(key=lambda x: (-x["score"], -x["entries"]))
    return out[:limit]


def search_by_people(conn, p, people_ids, page_size, page=1):
    if not people_ids:
        return [], 0
    note_tables(conn, p)
    where, args = build_filters(conn, p)
    ph = ",".join("?" for _ in people_ids)
    where = [f"e.id IN (SELECT entry_id FROM entry_persons"
             f" WHERE person_id IN ({ph}))"] + where
    args = list(people_ids) + args
    order = "ORDER BY e.entry_date IS NULL, e.entry_date, e.id"
    total = conn.execute(_assemble("SELECT COUNT(*) AS n", where),
                         args).fetchone()["n"]
    rows = conn.execute(
        _assemble(_select_cols(conn) + ", NULL AS snip", where,
                  order + " LIMIT ? OFFSET ?"),
        args + [page_size, (page - 1) * page_size]).fetchall()
    return rows, total


def people_item_analytics(conn, p, people_ids) -> dict:
    """The acts/people counts over the person-fallback's OWN entry set.

    When a text search finds nothing and the person fallback answers instead,
    the rows on the page come from a different query than the one whose counts
    sit above them. Recomputing here is what keeps the summary from reading
    "221 documents, 0 acts, 0 people": the same where-clause the fallback
    selected its rows with, so the three numbers describe one set of entries.
    """
    if not people_ids:
        return {"total_items": 0, "distinct_people": 0, "by_type": []}
    note_tables(conn, p)
    where, args = build_filters(conn, p)
    ph = ",".join("?" for _ in people_ids)
    where = [f"e.id IN (SELECT entry_id FROM entry_persons"
             f" WHERE person_id IN ({ph}))"] + where
    args = list(people_ids) + args
    return _item_analytics(conn, where, args, "", False, p.etype)


# ---- stats (granular + geographic) -----------------------------------------

_PERIOD_EXPR = {
    # SQL expression producing the period label/key from an entry row
    "year": "e.year",
    "decade": "(e.year/10)*10",
    "month": "e.month",
}


def roll_coverage(conn: sqlite3.Connection) -> dict:
    """First and last year each series actually covers, for chart markers.

    Computed unfiltered by any search, and only from dates the corpus can
    defend: a single misread numeral would otherwise draw an Inquisitions line
    running from 1001 to 1597. The Patent series stops around 1489 in this
    corpus, so a combined line that halves after that is a scanning artifact,
    not history, and the markers say so on the chart.
    """
    try:
        return {r["roll"]: {"min": r["lo"], "max": r["hi"]} for r in conn.execute(
            "SELECT rt.code AS roll, MIN(e.year) AS lo, MAX(e.year) AS hi"
            " FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id"
            " WHERE e.year IS NOT NULL"
            " AND COALESCE(e.date_confidence,'') <> 'uncertain'"
            " GROUP BY rt.code")}
    except sqlite3.OperationalError:
        return {}


def run_stats(conn: sqlite3.Connection, p: SearchParams,
              items: dict | None = None) -> dict:
    """Aggregates for /viz, /topic and /api/stats, honoring search filters.

    `items` takes the act/people analytics a caller has ALREADY computed for
    these same params, because /topic runs a search and these stats over one
    query and would otherwise count the acts and the people twice, identically,
    in one request. It is not a cache: nothing is kept between requests, and a
    caller without them still gets them computed here.

    gran controls the temporal axis: year (default), decade, reign, or
    month. The month is the calendar month of `entries.entry_date`, 1 to
    12, and the chart above it said "liturgical month" for it -- which is
    jargon for something this does not do. The medieval year began on 25
    March and nothing here reorders to it; the plate is January first. Also returns geographic aggregates (per-county and
    per-place with coordinates) and a place×period series for the movement map.
    """
    note_tables(conn, p)
    where, args = build_filters(conn, p)
    # reuse the full text plan so stats match what search counts
    fts_table, match, whole_words, pq, eff_mode = plan_query(conn, p)
    if match:
        # use the matched-entry id set (handles fuzzy/phonetic/exact uniformly)
        sub_where = list(where)
        sub_args = list(args)
        for w in whole_words:
            sub_where.append("wb_match(e.entry_text, ?)")
            sub_args.append(w)
        ids_sql = (            # MATERIALIZED for the reason given in run_search
            f"WITH hits AS MATERIALIZED (SELECT rowid AS hid FROM {fts_table}"
            f" WHERE {fts_table} MATCH ?) "
            + _assemble("SELECT e.id", sub_where, "", fts=True))
        where = [f"e.id IN ({ids_sql})"]
        args = [match] + sub_args

    gran = p.gran
    # Whole corpus, no bound parameters: the same answer for every reader.
    memo_key = None
    if not args and not match:
        memo_key = ("stats", tuple(where), gran, p.etype or "")
        hit = memo_peek(conn, memo_key)
        if hit is not None:
            return hit

    def agg(select: str, tail: str):
        sql = _assemble(select, where, tail)
        return conn.execute(sql, args).fetchall()

    if gran == "reign":
        per_period = agg(
            "SELECT m.short_code AS key, m.name AS label, COUNT(*) AS n",
            "GROUP BY m.id ORDER BY m.reign_start")
        period = [{"key": r["key"], "label": r["label"], "n": r["n"]}
                  for r in per_period]
    else:
        expr = _PERIOD_EXPR[gran]
        rows = agg(f"SELECT {expr} AS key, COUNT(*) AS n",
                   f"GROUP BY {expr} HAVING key IS NOT NULL ORDER BY key")
        period = [{"key": r["key"], "label": str(r["key"]), "n": r["n"]}
                  for r in rows]

    per_year = agg("SELECT e.year AS year, COUNT(*) AS n",
                   "GROUP BY e.year HAVING e.year IS NOT NULL ORDER BY e.year")
    per_month = agg("SELECT e.month AS month, COUNT(*) AS n",
                    "GROUP BY e.month HAVING e.month IS NOT NULL ORDER BY e.month")
    top_feasts = agg(
        "SELECT e.feast_day AS feast, COUNT(*) AS n",
        "GROUP BY e.feast_day HAVING e.feast_day IS NOT NULL AND e.feast_day != ''"
        " ORDER BY n DESC LIMIT 12")
    roll_year = agg("SELECT e.year AS year, rt.code AS roll, COUNT(*) AS n",
                    "GROUP BY e.year, rt.code HAVING e.year IS NOT NULL ORDER BY e.year")
    by_county = agg(
        "SELECT l.county AS county, COUNT(*) AS n",
        "GROUP BY l.county HAVING l.county IS NOT NULL ORDER BY n DESC LIMIT 40")
    geo = agg(
        "SELECT l.slug AS slug, l.canonical_name AS name, l.county AS county,"
        " l.latitude AS lat, l.longitude AS lon, COUNT(*) AS n",
        "GROUP BY l.id HAVING l.latitude IS NOT NULL AND l.longitude IS NOT NULL"
        " ORDER BY n DESC LIMIT 300")
    # How many places the query actually touches, not how many the map draws.
    # geo is capped at 300 for the map, and the topic page was printing that
    # cap in a counts cell as though it were the answer: 300 where the whole
    # corpus has 734. A cap is never a total. Counted with the same GROUP BY
    # so it cannot drift from the list, and unlimited so it is a real count.
    geo_total = len(agg(
        "SELECT l.id AS lid",
        "GROUP BY l.id HAVING l.latitude IS NOT NULL"
        " AND l.longitude IS NOT NULL"))
    # place × decade for the movement slider (bounded to mapped places)
    geo_time = agg(
        "SELECT l.slug AS slug, (e.year/10)*10 AS decade, COUNT(*) AS n,"
        " l.latitude AS lat, l.longitude AS lon, l.canonical_name AS name",
        "GROUP BY l.id, decade HAVING lat IS NOT NULL AND decade IS NOT NULL"
        " ORDER BY decade")
    total = agg("SELECT COUNT(*) AS n", "")[0]["n"]

    coverage = roll_coverage(conn)

    # item analytics for the topic page (acts vs documents vs people)
    if items is None:
        items = _item_analytics(conn, list(where), list(args), "", False, p.etype)

    out = {
        "total": total,
        "gran": gran,
        "period": period,
        "per_year": [{"year": r["year"], "n": r["n"]} for r in per_year],
        "per_month": [{"month": r["month"], "n": r["n"]} for r in per_month],
        "top_feasts": [{"feast": r["feast"], "n": r["n"]} for r in top_feasts],
        "roll_by_year": [{"year": r["year"], "roll": r["roll"], "n": r["n"]}
                         for r in roll_year],
        "coverage": coverage,
        "by_county": [{"county": r["county"], "n": r["n"]} for r in by_county],
        "geo": [{"slug": r["slug"], "name": r["name"], "county": r["county"],
                 "lat": r["lat"], "lon": r["lon"], "n": r["n"]} for r in geo],
        "geo_total": geo_total,
        "geo_time": [{"slug": r["slug"], "decade": r["decade"], "n": r["n"],
                      "lat": r["lat"], "lon": r["lon"], "name": r["name"]}
                     for r in geo_time],
        "items": items,
    }
    if memo_key is not None:
        memo_whole_corpus(conn, memo_key, lambda: out)
    return out


# Filters whose value in a URL is a slug or a code, and the table that knows
# what to call it. A place page links to ?location=westminster, so the search
# it lands on has to say "issued at Westminster", not repeat the slug back.
_NAMED_FILTERS = {
    "location": ("locations", "slug", "canonical_name"),
    "mentions": ("locations", "slug", "canonical_name"),
    "person": ("persons", "slug", "COALESCE(display_name, canonical_name)"),
    "volume": ("volumes", "volume_code", "title"),
    # "prior of Dunstaple", for "naming the prior of Dunstaple"
    "office": ("offices", "slug",
               "lower(substr(canonical_name, 1, 1)) || substr(canonical_name, 2)"),
}


def resolve_named(conn: sqlite3.Connection, p: SearchParams) -> dict[str, str]:
    """Read a place, person or volume filter by slug OR by name, and return
    what to call each one.

    The form asks a reader for a place by name; a place page links to it by
    slug. Both mean the same search, so both are accepted and the slug is what
    the query ends up running on. A value matching neither is left alone: the
    zero it then returns is the honest answer, and the page can say so.

    Canonical names are unique in these tables, so a name resolves to one row
    or to none.
    """
    labels: dict[str, str] = {}
    for fname, (table, key, name_col) in _NAMED_FILTERS.items():
        value = getattr(p, fname, None)
        if not value:
            continue
        try:
            row = conn.execute(
                f"SELECT {key} AS key, {name_col} AS name FROM {table}"
                f" WHERE {key} = ? OR {name_col} = ? COLLATE NOCASE"
                f" ORDER BY ({key} = ?) DESC LIMIT 1",
                (value, value, value)).fetchone()
        except sqlite3.OperationalError:
            continue                   # a corpus without that table
        if row:
            setattr(p, fname, row["key"])
            labels[fname] = row["name"] or row["key"]
    return labels


def active_filters(p: SearchParams, king_names=None,
                   labels=None) -> list[dict]:
    """Every active filter in words, each with what to change to drop just it.

    Two jobs, one list, because they must never disagree. A reader who arrives
    by clicking "see all entries naming this place" is told on the page exactly
    what is being searched: an auto-built search that shows only its results is
    indistinguishable from a broken one. And removing a filter has to cost the
    same one click that adding it did, so each entry carries the parameter
    override that removes it and nothing else.
    """
    king_names = king_names or {}
    labels = labels or {}

    def named(field, fmt):
        return fmt.format(labels.get(field) or getattr(p, field))

    out: list[dict] = []

    def add(field, label, drop=None):
        out.append({"field": field, "label": label, "drop": drop})

    if p.location:
        add("location", named("location", "issued at {}"))
    if p.mentions:
        add("mentions", named("mentions", "naming {}"))
    if p.person:
        add("person", named("person", "linked to {}"))
    if p.county:
        add("county", f"in {p.county}")
    for k in p.kings:
        add("king", "under " + king_names.get(k, k),
            [other for other in p.kings if other != k])
    if p.roll:
        add("roll", ROLL_TYPES.get(p.roll, p.roll))
    if p.etype:
        add("etype", itemtypes.TYPE_LABELS.get(p.etype, p.etype).lower() + " acts")
    if p.theme:
        add("theme", f"theme: {THEME_LABELS.get(p.theme, p.theme)}")
    if p.tag:
        add("tag", f"filed by the editors under “{p.tag}”")
    if p.office:
        add("office", named("office", "naming the {}"))
    if p.volume:
        add("volume", named("volume", "in {}"))
    if p.feast:
        add("feast", f"on the feast of {p.feast}")
    if p.conf:
        add("conf", f"{p.conf} dates only")
    if p.date_from or p.date_to:
        add("date_from",
            f"{p.date_from or 'the beginning'} to {p.date_to or 'the end'}")
        out[-1]["also"] = "date_to"     # one span, one control, both ends go
    return out


def describe_filters(p: SearchParams, king_names=None, labels=None) -> list[str]:
    """Plain-language account of every active filter."""
    return [f["label"] for f in active_filters(p, king_names, labels)]


# ------------------------------------------------------------ the result cursor
#
# A RECORD REACHED FROM A LIST IS BEING READ IN A SEQUENCE, and losing the
# sequence is the exact moment a reader's thread snaps. Until now the only way
# back to a search was the browser's back button, which is the first thing a
# context switch destroys: it dies with the tab, and tomorrow it never existed.
#
# So a result link carries its set with it (search.html) and the record reads
# it back off its own address here. This is state in the URL exactly as R-55
# asks, and it costs the permalink nothing: seo.canonical_url keeps only
# `page`, so rel=canonical on /entry/x?in=...&n=7 is still /entry/x and the
# address a footnote cites is unchanged (R-67).

CURSOR_MAX_TOTAL = 10_000_000       # a self-reported figure, so bounded

# EVERY LIST A CURSOR MAY POINT BACK AT, and nothing else. `in` arrives in an
# address the reader can edit, so the path is matched against this table and a
# path that matches nothing is not a cursor at all. Without that, "All
# results" would render whatever relative address it was handed.
#
# `step` is the route that can resolve a POSITION in the list to a record, or
# None where none exists. Only /search has one, and the reason is worth
# stating: a resolver has to walk provably the same set the reader saw, which
# for a search means re-running it through the same parse and the same
# freeform rewrite (see routes/search.apply_freeform). A person's entries are
# narrowed by filters parsed inside their own route, so a resolver for them
# would either duplicate that parsing or silently walk a different list. The
# way BACK needs none of that, and is most of the value: it is the page of a
# 54-page list that a reader loses, not the next row.
_CURSOR_LISTS = (
    (re.compile(r"^/search$"), "your search", "All results", "/search/at"),
    (re.compile(r"^/person/[A-Za-z0-9][A-Za-z0-9_.-]*(?:/entries)?$"),
     "this person's entries", "All entries", None),
    (re.compile(r"^/place/[A-Za-z0-9][A-Za-z0-9_.-]*$"),
     "this place's entries", "All entries", None),
)


def result_cursor(params) -> dict | None:
    """Where the reader is in the list they came from, or ``None``.

    ``in`` is the originating list's own relative address, path and query
    together, so one component serves a search and a person's entries alike.
    ``n`` is the reader's one-based position counted over the WHOLE set rather
    than the page, and ``of`` the total the list showed them.

    Nothing here is trusted. The path is matched against ``_CURSOR_LISTS`` and
    the query is taken apart and rebuilt, so every link returned is one this
    function composed rather than one it was handed. ``/search/at`` then
    re-parses its half through ``parse_params`` like any other request, so the
    worst a hand-edited value can do is describe a different search. ``of`` is
    display only and is clamped rather than believed.
    """
    raw = (params.get("in") or "").strip()
    if not raw.startswith("/"):
        return None
    try:
        n = int(params.get("n") or 0)
    except (TypeError, ValueError):
        return None
    if n < 1 or n > CURSOR_MAX_TOTAL:
        return None

    path, _, query = raw.partition("?")
    label = back = step = None
    for rx, lbl, back_text, resolver in _CURSOR_LISTS:
        if rx.match(path):
            label, back, step = lbl, back_text, resolver
            break
    if label is None:
        return None

    # `n` and `of` describe the reader's place, not the list, so they are
    # dropped before the list's address is rebuilt; `in` is dropped so that a
    # cursor can never nest inside itself.
    qs = urlencode([(k, v) for k, v in
                    parse_qsl(query, keep_blank_values=False)
                    if k not in ("n", "of", "in")])

    try:
        of = int(params.get("of") or 0)
    except (TypeError, ValueError):
        of = 0
    if of < 1 or of > CURSOR_MAX_TOTAL or of < n:
        of = 0                       # unknown, so the line gives position only

    all_url = f"{path}?{qs}" if qs else path
    # THE WAY BACK LANDS ON THE ROW, not only the page. Every list a cursor
    # can name gives its rows `id="r<n>"`, n counted over the whole set as
    # here, so "All results" scrolls to the reader's own row and `:target`
    # marks it. Without the fragment a reader came back to the top of a page
    # of twenty or sixty and had to find their row again, and the `:target`
    # rule styled a state no page could reach: no row had an id.
    out = {"n": n, "of": of, "label": label, "back": back,
           "all_url": all_url, "back_url": f"{all_url}#r{n}",
           "prev_url": None, "next_url": None}
    if step:
        at = f"{step}?{qs}&n=" if qs else f"{step}?n="
        # No previous before the first, and no next past a known last. With an
        # unknown total there is always a next: /search/at sends a reader who
        # has run off the end back to the results, which is the honest answer
        # and the place they were trying to reach anyway.
        out["prev_url"] = f"{at}{n - 1}" if n > 1 else None
        out["next_url"] = f"{at}{n + 1}" if (not of or n < of) else None
    return out


def cursor_page(n: int, page_size: int) -> tuple[int, int]:
    """The page holding result ``n``, and its offset within that page.

    One expression, read by ``/search/at`` and by nothing else, so the page
    arithmetic behind the cursor lives beside the cursor it serves.
    """
    return ((n - 1) // page_size) + 1, (n - 1) % page_size
