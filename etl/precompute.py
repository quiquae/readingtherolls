#!/usr/bin/env python3
"""Materialize, at build time, the aggregates every page was recomputing per request.

Measured on the served corpus (584,660 entries, 4.7 GB) on 22 Aug 2026:

    FTS search for "pardon" (26,704 hits)              0.013 s
    ONE facet group counted over that hit set          0.643 s
    the six unfiltered facet groups, counted correctly 6.107 s

A search page draws about seven facet groups, so the facets are ~97% of what a
reader waits for and the text search — the hard part — is the cheap part. The
corpus is READ-ONLY between builds: not one of those numbers can change between
one `etl.build` and the next, so paying them per request is paying the same bill
tens of thousands of times over for a single answer that never moves.

Three tables, each rebuilt from scratch by this pass (delete-then-insert, like
every other idempotent pass here):

  facet_counts    corpus-wide counts per facet dimension — monarch, roll_type,
                  item_type, date_confidence, county, decade. This serves the
                  UNFILTERED browse/landing case, which is the common one. A
                  filtered search still counts live, and must: a facet count
                  has to describe the reader's actual result set, and no table
                  can hold the counts of every result set a query box can name.
  person_summary  the aggregates /person/<slug> assembles with ~15 queries.
  place_summary   the same for /place/<slug>.

And the first request's two answers (WHOLE_NAMES, below), which every worker
computed on its first request after each restart: `whole_names`, the names
shown for men filed under half a Latin compound, and `vocab_characters`, the
census of the vocabulary's letters.

EVERY COUNT HERE EXCLUDES SECOND READINGS. 92,327 of the 584,660 entries are a
second scan of the same printed writ (`entry_rereadings.other_id` names the
duplicate; `entry_identity.is_primary` is the same verdict written per entry).
Counting them is the double-counting bug this table exists to fix, so a
materialized count that included them would bake it in permanently instead —
faster, and wrong in a way nobody can see. Every query here goes through
`canonical_entries()` below, and it asks the site's one home for the set
(etl.canonical), so a summary counts what the page beside it counts.

TWO KINDS OF NUMBER, KEPT APART. Every `n` in these tables counts ENTRIES
(documents), because every one of them sits beside a filter, and choosing a
filter selects documents — a count offered next to a control must be the number
that control returns. `person_summary.n_acts` is the one true act count
(entry_items rows), and is named so. The `top_*` columns are CAPPED previews;
their length is never a total and their counts never sum to one.

    python3 -m etl.precompute data/rolls_current.db
    python3 -m etl.precompute data/rolls_current.db --only facets
    python3 -m etl.precompute data/rolls_current.db --only names
    python3 -m etl.precompute data/rolls_current.db --only folds
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import sqlite3
import sys
import time

from . import canonical, itemtypes
from .db import columns, connect, table_exists

# Rows pulled into Python at a time. The corpus has 584k entries and 1.47M
# person links; the grouped shapes below are smaller than that but not small,
# and a fetchall on the per-person place breakdown is a million-row list.
BATCH = 20000

# How many places / act types a summary row previews. These are what a page
# prints, NOT what exists: `top_places` is the ten most common of a person's
# places, and Hugh le Despenser's entries name 297. Nothing may read the
# length of one of these lists as a count of anything.
TOP_PLACES = 10
TOP_TYPES = 10

# THE ONE PASS'S INDEX. web.searchlib reads every hit of a text search once
# (`_materialize_matched`), and on a cold page cache that read is the search:
# 1.7 to 4.1 s as the first statement on a fresh clone of the served corpus,
# against 0.5 to 1.1 s warm (2026-11-07), because each hit's few columns sit
# on a row page of its own. Taking every overflow read away left the cold
# cost where it was; reading the row at all is the cost. An index holding
# every column the pass reads, led by `id`, puts them on 6,360 pages (26 MB,
# 5 s to build), and named in the statement it makes the cold pass 2.6 to
# 4.5 times faster, the same rows in the same order
# (docs/review/2026-11-07-the-one-pass-read-cold.md).
#
# ITS COLUMNS ARE THE PASS'S, BY CONSTRUCTION. web.searchlib builds the
# columns it reads (`_MATCHED_COLS`) from ONE_PASS_READS and the page's
# length key from LONG_TEXT_CHARS, and the flag is etl.canonical.COLUMN, so
# a column the pass gains is a column this index gains. They live here, not
# in web, because etl must not depend on web.
#
# It holds is_canonical, which no index may be SEARCHED by, and may hold it
# because it is led by `id`: see etl.canonical.searchable_by_the_flag.
ONE_PASS_INDEX = "idx_entries_one_pass"

# THE FIRST REQUEST'S TWO ANSWERS. On the VPS the first reader of each
# worker, after every deploy and every restart, waited 5.8 to 6.5 s for two
# answers no request can change (docs/review/2026-11-07-what-holds-a-search-
# on-the-vps.md §3):
#
#   web.people.whole_names         the names the site shows for men filed
#                                  under half a Latin compound: a scan of all
#                                  285,423 persons with twenty LIKEs a row,
#                                  3.7 to 5.5 s there, 2.7 s on the laptop;
#   web.suggest._scanner_characters  the letters too rare in the vocabulary
#                                  to be anything but a misread: every row of
#                                  word_vocab read into Python, 1.0 to 2.1 s
#                                  there, 1.2 to 2.2 s on the laptop.
#
# Both are written here and read back by the web. Warming them at start-up
# instead was tried once and pinned the 2-core origin (web/app.py's
# create_app records it), so they are not computed by the web at all where
# the corpus holds them.
#
# WHOLE_NAMES has a second input that is not the corpus: the Latin heads, a
# tracked file (data/aalt/latin_heads.csv) the code reads when it loads. So
# the heads the table was written from are kept beside it, in `meta`, and a
# table written from other heads is not read: the web computes it live.
# etl.verify asks both tables whether they are still the corpus's.
WHOLE_NAMES = "whole_names"
WHOLE_NAMES_HEADS = "whole_names_heads"
WHOLE_NAMES_KINDS = ("people", "families", "names")
VOCAB_CHARACTERS = "vocab_characters"
assert (WHOLE_NAMES, VOCAB_CHARACTERS) == ("whole_names", "vocab_characters"), \
    "the CREATE statements below name both tables literally; change them too"
# EVERY PERSON'S SPELLINGS, FOLDED. web.searchlib.match_people scores a
# query against each spelling of each candidate, folded by
# etl.textnorm.search_fold, and a query whose last word is one letter holds
# nearly every person as a candidate (`LOWER(canonical_name) LIKE '%a%'`).
# Where no six persons hold the query whole the walk cannot stop: `j a` read
# 213,746 candidates (2.0 to 2.7 s) and folded their 573,988 spellings (1.6
# to 2.0 s) on the laptop, to list no one (2026-11-07, ninth pass). Whether
# a spelling CAN reach the score a person is listed at is a fact of its fold
# alone (its length, and its last word's), so it is written here, and the
# search asks only for persons holding a spelling that can: for `j a`, 10 of
# 285,423. docs/review/2026-11-07-the-fold-at-build-time.md.
#
# THE TABLE HAS TWO INPUTS, AND ITS STAMP NAMES BOTH. The fold is code: the
# stamp in `meta` is a digest of the fold's answers on fold_probes(), and a
# table stamped by another fold is not read. The spellings are corpus: the
# table is written with triggers (PERSON_FOLDS_TRIGGERS) that delete the
# stamp on any write that could change a fold, so a corpus changed after the
# table no longer says the table is its own. Until 2026-11-08 the stamp named
# the fold alone, from 15 strings, and the review the tenth pass never read
# showed four corpora changed after the write (a person added, a variant
# added, the ids reassigned, the table emptied) on which the narrowed match
# listed no one where the plain one listed the person, with nothing said;
# and a fold patched to read a hyphen as a space kept the 15 strings'
# digest. docs/review/2026-11-08-the-folds-stamp-the-corpus.md.
PERSON_FOLDS = "person_folds"
PERSON_FOLDS_FOLD = "person_folds_fold"
# Strings each road of search_fold must fold as it does today: the ASCII road
# (cases, digits, punctuation, runs of spaces) and the other (accents, the
# letters NFKD cannot decompose, a combining mark, what SQLite may hand back).
FOLD_SAMPLE = ("John de la Pole", "  WILLIAM   atte  Wode, jun. ", "R. 2d",
               "Despensér", "Æthelred", "Þomas", "Großeteste", "Łucja",
               "é", "Alice—of Joan", "", "1327", None, 1327, "O'Brien")
# The characters the digest asks the fold about, each alone, inside a word
# and between two: every ASCII character, every letter the fold
# transliterates (in both cases), and the blocks a medieval name or its OCR
# can bring (Latin-1, Latin Extended-A, -B and Additional, the combining
# marks, the spaces, dashes and quotes of General Punctuation, the
# ligatures). The fold
# is a fold of characters (NFKD, lower case and a filter are each a
# character's own, and only the spaces between them are closed up), so a
# change to it shows on one of these unless it changes a character no block
# here holds.
_FOLD_BLOCKS = ((0x00, 0x80), (0xA0, 0x250), (0x300, 0x370),
                (0x1E00, 0x1F00), (0x2000, 0x2070), (0xFB00, 0xFB07))
# Each deletes the stamp, so the search stops reading the table, on a write
# that could change a fold: a person or variant added or taken away, an id
# moved, a name or variant changed, the folds themselves touched. Not on the
# writes that cannot (a recount of entry_count, a display_name, the
# surname_key the identity half reads live, a name written as it was). An
# update is asked by its values, not by `UPDATE OF id, canonical_name`:
# `persons.id` is the rowid, and `SET rowid = ...` (or `oid`, `_rowid_`)
# moves it without naming the column, which UPDATE OF does not see (the
# review of 2026-11-08). Named literally below for the reason the table is:
# etl.verify reads CREATE statements off the source.
def _stale_trigger(label: str, event: str, table: str,
                   when: str = "") -> tuple[str, str]:
    name = f"person_folds_stale_{label}_{event.lower()}"
    return (name, f"CREATE TRIGGER {name} AFTER {event} ON {table}"
                  f"{' WHEN ' + when if when else ''} BEGIN DELETE FROM meta"
                  f" WHERE key = '{PERSON_FOLDS_FOLD}'; END")


PERSON_FOLDS_TRIGGERS = (
    _stale_trigger("persons", "INSERT", "persons"),
    _stale_trigger("persons", "DELETE", "persons"),
    _stale_trigger("persons", "UPDATE", "persons",
                   "OLD.id IS NOT NEW.id"
                   " OR OLD.canonical_name IS NOT NEW.canonical_name"),
    _stale_trigger("variants", "INSERT", "person_variants"),
    _stale_trigger("variants", "DELETE", "person_variants"),
    _stale_trigger("variants", "UPDATE", "person_variants",
                   "OLD.person_id IS NOT NEW.person_id"
                   " OR OLD.variant_name IS NOT NEW.variant_name"),
    _stale_trigger("folds", "INSERT", "person_folds"),
    _stale_trigger("folds", "DELETE", "person_folds"),
    _stale_trigger("folds", "UPDATE", "person_folds"),
)
# A connection that shadows one of these with a TEMP table (this project's
# own way of rehearsing a pass read-only) reads another corpus than the
# file's, and writes to it fire no trigger of the file's.
PERSON_FOLDS_INPUTS = ("persons", "person_variants", PERSON_FOLDS, "meta")
assert PERSON_FOLDS == "person_folds", \
    "the CREATE statement below names the table literally; change it too"
# EVERY SUBJECT'S COUNT, YEARS AND TIERS. A subject page drew each narrower
# subject's count, and its own span, from one pass over every subject
# (web.spine._tag_facts), computed by each worker on its first subject page:
# 1.85 s on the laptop, 13.6 s on the VPS (2026-12-12, at nice 19, load 3.5),
# and a cold /tag/murage took 84.6 s there after a deploy. And /tag/admin
# counted its own 68,158 entries on every request: 2.1 s on the laptop for
# the total alone, 0.66 s more for the tiers. Both are facts of the corpus,
# so they are written here, by `--only facets` too: the companions that keep
# facet_counts current after a date write keep the subjects' years current
# with it. Counted as the page counts them, with etl.canonical's predicate,
# so this runs after the canonical flag. etl.verify asks it against the
# corpus (check_the_subject_counts_are_current).
#
# A WRITE AFTER THE TABLE WITHDRAWS IT, as PERSON_FOLDS' triggers do: six tag
# passes are documented against the served file and the strip deletes tagged
# entries, none of them rewriting this table, and the review of #521 showed
# /tag/gamma printing "0 entries" over its listed entries after a fold of
# heads. So triggers on every input delete the stamp, and the stamp names the
# counting code and the predicate it counted by (subject_facts_refusal).
SUBJECT_FACTS = "subject_facts"
SUBJECT_FACTS_STAMP = "subject_facts_stamp"
SUBJECT_FACTS_INPUTS = ("entries", "entry_tag", "taxonomy_closure",
                        "entry_identity", "entry_text_class",
                        "entry_rereadings", "subject_facts", "meta")
assert SUBJECT_FACTS == "subject_facts", \
    "the CREATE statement below names the table literally; change it too"
ONE_PASS_READS = ("id", "volume_id", "roll_type_id", "monarch_id",
                  "date_confidence", "year", "location_id", "entry_date")
LONG_TEXT_CHARS = 5000


def one_pass_index_sql() -> str:
    """The index's CREATE statement, exactly as sqlite_master keeps it."""
    cols = ONE_PASS_READS + (canonical.COLUMN,
                             f"(length(entry_text) > {LONG_TEXT_CHARS})")
    return f"CREATE INDEX {ONE_PASS_INDEX} ON entries({', '.join(cols)})"


def write_one_pass_index(conn: sqlite3.Connection) -> int:
    """Write the one pass's index; return 1 if the corpus holds it as defined
    afterwards, 0 if it cannot hold it.

    A corpus without the flag (it is written by `canonical.materialize`,
    which runs first) or without one of the columns cannot, and keeps the
    plain plan: web.searchlib names the index only where it exists, so a
    fixture or an older build searches exactly as before. An index of the
    name whose definition is not this one is dropped and written again, so
    a changed column list cannot leave the old index standing.

    DOES NOT COMMIT, for the reason `canonical.materialize` gives.
    """
    have = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
    if not set(ONE_PASS_READS) | {"entry_text", canonical.COLUMN} <= have:
        return 0
    want = one_pass_index_sql()
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index'"
                       " AND name = ?", (ONE_PASS_INDEX,)).fetchone()
    if row is not None and row[0] == want:
        return 1
    conn.execute(f"DROP INDEX IF EXISTS {ONE_PASS_INDEX}")
    conn.execute(want)
    return 1

# The facet dimensions this pass materializes, in the order the search page
# draws them.
FACETS = ("monarch", "roll_type", "item_type", "date_confidence", "county",
          "decade")

# TEMP tables. Named with a prefix nothing else can collide with, and dropped
# and rebuilt on every call so a second run in one connection is a fresh count.
CANON = "_precompute_canonical"


SCHEMA = """
CREATE TABLE IF NOT EXISTS facet_counts (
  facet TEXT NOT NULL,           -- one of FACETS
  value TEXT NOT NULL,           -- the filter value the site puts in a URL
  label TEXT,                    -- what a reader is shown
  n     INTEGER NOT NULL DEFAULT 0,   -- ENTRIES, canonical readings only
  PRIMARY KEY (facet, value)
);
CREATE INDEX IF NOT EXISTS idx_facet_counts_rank ON facet_counts(facet, n DESC);

CREATE TABLE IF NOT EXISTS person_summary (
  person_id    INTEGER PRIMARY KEY REFERENCES persons(id),
  n_entries    INTEGER NOT NULL DEFAULT 0,
  n_acts       INTEGER NOT NULL DEFAULT 0,   -- entry_items rows, not entries
  date_min     TEXT,
  date_max     TEXT,
  top_places   TEXT NOT NULL DEFAULT '[]',   -- JSON [[location_id, n], ...]
  top_types    TEXT NOT NULL DEFAULT '[]',   -- JSON [[item_type, n], ...]
  n_companions INTEGER NOT NULL DEFAULT 0    -- distinct people sharing an entry
);
CREATE INDEX IF NOT EXISTS idx_person_summary_n ON person_summary(n_entries DESC);

CREATE TABLE IF NOT EXISTS place_summary (
  location_id INTEGER PRIMARY KEY REFERENCES locations(id),
  n_entries   INTEGER NOT NULL DEFAULT 0,    -- entries ISSUED here
  date_min    TEXT,
  date_max    TEXT,
  top_types   TEXT NOT NULL DEFAULT '[]',    -- JSON [[item_type, n], ...]
  n_people    INTEGER NOT NULL DEFAULT 0     -- distinct people named in them
);
CREATE INDEX IF NOT EXISTS idx_place_summary_n ON place_summary(n_entries DESC);
"""


def write_whole_names(conn: sqlite3.Connection, heads=None) -> int:
    """Write etl.latinheads.whole_names' answer, and the heads it came from.

    Rows go in in the answer's own order and are read back by rowid, so the
    web's dicts iterate as the live ones do. Returns the number of rows; a
    corpus with no `persons` table is left without the table, which is what
    a reader takes for "compute it live"."""
    from .latinheads import whole_names
    from .nameparts import LATIN_SURNAME_HEADS
    heads = LATIN_SURNAME_HEADS if heads is None else heads
    if not table_exists(conn, "persons"):
        return 0
    answer = whole_names(conn, heads)
    # Named literally, not by WHOLE_NAMES: etl.verify reads which tables
    # each module builds off its CREATE statements.
    conn.execute("CREATE TABLE IF NOT EXISTS whole_names ("
                 " kind TEXT NOT NULL, key TEXT NOT NULL,"
                 " value TEXT NOT NULL, PRIMARY KEY (kind, key))")
    conn.execute(f"DELETE FROM {WHOLE_NAMES}")
    rows = [(kind, str(k), v) for kind in WHOLE_NAMES_KINDS
            for k, v in answer[kind].items()]
    conn.executemany(f"INSERT INTO {WHOLE_NAMES} (kind, key, value)"
                     f" VALUES (?, ?, ?)", rows)
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,"
                 " value TEXT)")
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                 (WHOLE_NAMES_HEADS, json.dumps(sorted(heads))))
    return len(rows)


def read_whole_names(conn: sqlite3.Connection, heads) -> dict | None:
    """The written answer, or None where there is none to trust.

    None where the corpus has no table, no record of the heads it was written
    from, or a record of other heads than `heads`: each caller then computes
    the answer itself, which is slower and right."""
    if not (table_exists(conn, WHOLE_NAMES) and table_exists(conn, "meta")):
        return None
    row = conn.execute("SELECT value FROM meta WHERE key = ?",
                       (WHOLE_NAMES_HEADS,)).fetchone()
    try:
        built = json.loads(row[0]) if row else None
    except (TypeError, ValueError):
        return None
    if built != sorted(heads):
        return None
    out: dict = {kind: {} for kind in WHOLE_NAMES_KINDS}
    for kind, key, value in conn.execute(
            f"SELECT kind, key, value FROM {WHOLE_NAMES} ORDER BY rowid"):
        if kind not in out:
            return None                   # a table this code cannot read
        try:
            out[kind][int(key) if kind == "people" else key] = value
        except ValueError:
            return None                   # nor can it read a person by name
    return out


def fold_probes() -> list:
    """FOLD_SAMPLE, then each character of _FOLD_BLOCKS and of the fold's
    transliterations alone, inside a word, and between two words."""
    from .textnorm import _TRANSLIT
    chars = [chr(c) for lo, hi in _FOLD_BLOCKS for c in range(lo, hi)]
    chars += sorted({ch for c in _TRANSLIT for ch in (chr(c), chr(c).upper())}
                    - set(chars))
    out: list = list(FOLD_SAMPLE)
    for ch in chars:
        out += [ch, f"a{ch}b", f"Ab {ch} Cd"]
    return out


@functools.lru_cache(maxsize=8)
def _functions_source(*fns) -> str:
    """Each function's source, its docstring left out (a docstring is no
    fold), or a mark that it has none, which no written stamp can match."""
    import ast
    import inspect
    import textwrap
    out = []
    for fn in fns:
        try:
            src = textwrap.dedent(inspect.getsource(fn))
        except (OSError, TypeError):
            out.append(f"<no source: {getattr(fn, '__qualname__', fn)!r}>")
            continue
        try:
            node = ast.parse(src).body[0]
        except (SyntaxError, IndexError):
            out.append(src)                # a lambda's line, kept whole
            continue
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and ast.get_docstring(node) is not None):
            doc = node.body[0]
            lines = src.splitlines(keepends=True)
            src = "".join(lines[:doc.lineno - 1] + lines[doc.end_lineno:])
        out.append(src)
    return "\n".join(out)


def fold_source() -> str:
    """The fold as code: search_fold's and ascii_fold's source and the
    tables they read. The probes see what the fold does to characters; this
    sees an edit to what it does to words (dropping "the", a regnal numeral
    or a possessive kept the probes' answers, the review of 2026-11-08)."""
    from . import textnorm
    return "\n".join([
        _functions_source(textnorm.search_fold, textnorm.ascii_fold),
        repr(sorted(textnorm._TRANSLIT.items())),
        textnorm._NAME_FOLD_RE.pattern,
        repr(sorted(textnorm._NAME_FOLD_DROP.items()))])


@functools.lru_cache(maxsize=8)
def _digest_of(fold, source: str) -> str:
    return hashlib.sha256((json.dumps([fold(s) for s in fold_probes()])
                           + "\x00" + source).encode()).hexdigest()[:16]


def fold_digest() -> str:
    """A digest of what search_fold makes of fold_probes() and of the fold's
    source (fold_source): the fold this code compares in, as a value a table
    can be stamped with. About 2,300 folds, so it is kept per function and
    source (the tests patch the function, and clear the cache where they
    patch what it calls)."""
    from . import textnorm
    return _digest_of(textnorm.search_fold, fold_source())


def person_spellings(conn: sqlite3.Connection):
    """Each person's id and every spelling match_people compares, in its own
    terms: the canonical name, and each piece of its variants once joined by
    '; ' and split again (6 variants on the served corpus hold '; ', and the
    walk compares their pieces). Joining and splitting is splitting each
    variant: the separator the join inserts is always found."""
    for pid, name, variants in conn.execute(
            "SELECT p.id, p.canonical_name,"
            " COALESCE(GROUP_CONCAT(v.variant_name, '; '), '')"
            " FROM persons p LEFT JOIN person_variants v ON v.person_id = p.id"
            " GROUP BY p.id"):
        yield pid, name
        for v in (variants or "").split("; "):
            if v:
                yield pid, v


def person_fold_rows(conn: sqlite3.Connection) -> set:
    """(person, fold, its length, its last word's length) for every distinct
    fold of every person's spellings. An empty fold is no row: the walk
    skips it."""
    from .textnorm import search_fold
    out = set()
    for pid, name in person_spellings(conn):
        nn = search_fold(name)
        if nn:
            out.add((pid, nn, len(nn), len(nn.split()[-1])))
    return out


def write_person_folds(conn: sqlite3.Connection) -> int:
    """Write every person's folds, the triggers that withdraw their stamp,
    and the stamp: the digest of the fold that made them.
    Returns the number of rows; a corpus with no `persons` (or no
    `person_variants`) table is left without the table, which the search
    takes for "fold every candidate", as it did before.

    The stamp goes first and comes back last, so a write stopped part way
    leaves a table the search does not read; and the folds' own triggers
    are dropped while the rows are written, or each of half a million rows
    would delete the stamp again."""
    if not (table_exists(conn, "persons")
            and table_exists(conn, "person_variants")):
        return 0
    rows = sorted(person_fold_rows(conn))
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,"
                 " value TEXT)")
    conn.execute("DELETE FROM meta WHERE key = ?", (PERSON_FOLDS_FOLD,))
    for name, _sql in PERSON_FOLDS_TRIGGERS:
        conn.execute(f"DROP TRIGGER IF EXISTS {name}")
    # Named literally, not by PERSON_FOLDS: etl.verify reads which tables
    # each module builds off its CREATE statements.
    conn.execute("CREATE TABLE IF NOT EXISTS person_folds ("
                 " person_id INTEGER NOT NULL, fold TEXT NOT NULL,"
                 " fold_len INTEGER NOT NULL, last_len INTEGER NOT NULL,"
                 " PRIMARY KEY (person_id, fold)) WITHOUT ROWID")
    conn.execute(f"DELETE FROM {PERSON_FOLDS}")
    conn.executemany(f"INSERT INTO {PERSON_FOLDS} (person_id, fold, fold_len,"
                     f" last_len) VALUES (?, ?, ?, ?)", rows)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_person_folds_len"
                 " ON person_folds(fold_len, person_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_person_folds_last"
                 " ON person_folds(last_len, person_id)")
    for _name, sql in PERSON_FOLDS_TRIGGERS:
        conn.execute(sql)
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                 (PERSON_FOLDS_FOLD, fold_digest()))
    return len(rows)


def person_folds_refusal(conn: sqlite3.Connection) -> str | None:
    """Why the search may not read the folds, or None where it may: the
    corpus holds them, stamped by the fold this code compares in, with every
    trigger that withdraws the stamp in place as written. The triggers are
    asked because they go with their table: `persons` dropped and created
    again, or renamed, takes its triggers with it, and a later write would
    leave the stamp standing. Anything refused, the search folds every
    candidate itself, which is slower and right."""
    try:
        if not table_exists(conn, PERSON_FOLDS):
            return "not written"
        if not table_exists(conn, "meta"):
            return "unstamped: the corpus has no meta table"
        row = conn.execute("SELECT value FROM meta WHERE key = ?",
                           (PERSON_FOLDS_FOLD,)).fetchone()
        if row is None:
            return ("unstamped: never stamped, or the stamp was withdrawn by"
                    " a write to persons, person_variants or person_folds"
                    " after the table")
        if row[0] != fold_digest():
            return "stamped by another fold than etl.textnorm's search_fold"
        shadowed = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_temp_master WHERE name IN"
            f" ({','.join('?' * len(PERSON_FOLDS_INPUTS))})",
            PERSON_FOLDS_INPUTS)]
        if shadowed:
            return (f"this connection shadows {', '.join(sorted(shadowed))}"
                    f" with a TEMP table, so it reads another corpus than"
                    f" the file's")
        names = [n for n, _ in PERSON_FOLDS_TRIGGERS]
        have = dict(conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND"
            f" name IN ({','.join('?' * len(names))})", names).fetchall())
    except sqlite3.Error as e:
        return f"unreadable ({e})"
    if have != dict(PERSON_FOLDS_TRIGGERS):
        return (f"{sum(have.get(n) != s for n, s in PERSON_FOLDS_TRIGGERS)} of"
                f" the {len(PERSON_FOLDS_TRIGGERS)} triggers that withdraw"
                f" its stamp are missing or changed, so a write since may"
                f" have left it standing")
    return None


def person_folds_usable(conn: sqlite3.Connection) -> bool:
    """True where the search may read the folds (person_folds_refusal)."""
    return person_folds_refusal(conn) is None


def character_census(conn: sqlite3.Connection) -> dict[str, int]:
    """Each letter of the vocabulary, weighted by its words' frequency.

    What web.suggest._scanner_characters has always counted, so that a
    letter appearing in one freakish word does not earn its place by that
    word alone. A letter whose words all carry no frequency counts 0, and is
    kept: that is the rarest a letter can be."""
    counts: dict[str, int] = {}
    for word, freq in conn.execute("SELECT word, freq FROM word_vocab"):
        for ch in (word or ""):
            if ch.isalpha():
                counts[ch] = counts.get(ch, 0) + (freq or 0)
    return counts


def write_vocab_characters(conn: sqlite3.Connection) -> int:
    """Write the census, one row a letter. A corpus with no word_vocab is
    left without the table, so a reader counts live (and finds nothing)."""
    if not table_exists(conn, "word_vocab"):
        return 0
    counts = character_census(conn)
    conn.execute("CREATE TABLE IF NOT EXISTS vocab_characters ("
                 " ch TEXT PRIMARY KEY, weight INTEGER NOT NULL)")
    conn.execute(f"DELETE FROM {VOCAB_CHARACTERS}")
    conn.executemany(f"INSERT INTO {VOCAB_CHARACTERS} (ch, weight)"
                     f" VALUES (?, ?)", sorted(counts.items()))
    return len(counts)


def read_vocab_characters(conn: sqlite3.Connection) -> dict[str, int] | None:
    """The written census, or None where the corpus has none."""
    if not table_exists(conn, VOCAB_CHARACTERS):
        return None
    return {ch: weight for ch, weight in conn.execute(
        f"SELECT ch, weight FROM {VOCAB_CHARACTERS}")}


def subject_facts_live(conn: sqlite3.Connection, tiers: bool = True) -> dict:
    """Every subject's count, years and tiers, counted now.

    {"n": {tag: entries}, "span": {tag: [first, last year]},
     "tiers": {tag: {confidence: entries}}}, each over the entries a subject
    page lists: its own and its narrower subjects', canonical by
    etl.canonical's predicate, as web.spine.entries_by_tag counts them. The
    years leave out dates marked uncertain (decision 3). Tiers are counted
    only where entry_tag carries a confidence (the page reads none without),
    and only when asked: they cost a second pass."""
    out: dict = {"n": {}, "span": {}, "tiers": {}}
    if not all(table_exists(conn, t)
               for t in ("entries", "entry_tag", "taxonomy_closure")):
        return out
    sure = ("coalesce(e.date_confidence, '') <> 'uncertain'"
            if "date_confidence" in columns(conn, "entries") else "1")
    join = ("  FROM taxonomy_closure cl"
            "  JOIN entry_tag et ON et.tag_id = cl.descendant"
            "  JOIN entries e ON e.id = et.entry_id"
            " WHERE " + canonical.canonical_sql(conn, "e"))
    for tag, count, y0, y1 in conn.execute(
            "SELECT cl.ancestor, count(DISTINCT e.id),"
            f" MIN(CASE WHEN {sure} THEN e.year END),"
            f" MAX(CASE WHEN {sure} THEN e.year END)"
            + join + " GROUP BY cl.ancestor"):
        out["n"][tag] = count
        if y0:
            out["span"][tag] = [y0, y1]
    if tiers and "confidence" in columns(conn, "entry_tag"):
        for tag, conf, count in conn.execute(
                "SELECT cl.ancestor, et.confidence, count(DISTINCT e.id)"
                + join + " GROUP BY cl.ancestor, et.confidence"):
            out["tiers"].setdefault(tag, {})[conf] = count
    return out


def subject_facts_triggers(conn: sqlite3.Connection) -> tuple:
    """(name, sql) of each trigger that withdraws the subjects' stamp: any
    write to the tags, the subject tree or the table itself; a new or deleted
    entry, or one whose id, year, grade or canonical flag moves; and, where
    the corpus has no canonical flag, the marker tables the predicate reads.
    Asked of the corpus, so a column added since is a trigger it lacks. An
    update is asked by its values: `SET rowid = ...` moves an id without
    naming the column (the review of 2026-11-08)."""
    def trigger(label: str, event: str, table: str, when: str = "") -> tuple:
        name = f"subject_facts_stale_{label}_{event.lower()}"
        return (name, f"CREATE TRIGGER {name} AFTER {event} ON {table}"
                      f"{' WHEN ' + when if when else ''} BEGIN DELETE FROM meta"
                      f" WHERE key = '{SUBJECT_FACTS_STAMP}'; END")
    watched = ["entry_tag", "taxonomy_closure", SUBJECT_FACTS]
    if not canonical.materialized(conn):
        watched += ["entry_identity", "entry_text_class", "entry_rereadings"]
    out = [trigger(t, ev, t) for t in watched if table_exists(conn, t)
           for ev in ("INSERT", "DELETE", "UPDATE")]
    if table_exists(conn, "entries"):
        cols = [c for c in ("id", "year", "date_confidence", canonical.COLUMN)
                if c in columns(conn, "entries")]
        out += [trigger("entries", "INSERT", "entries"),
                trigger("entries", "DELETE", "entries"),
                trigger("entries", "UPDATE", "entries",
                        " OR ".join(f"OLD.{c} IS NOT NEW.{c}" for c in cols))]
    return tuple(out)


def subject_facts_digest(conn: sqlite3.Connection) -> str:
    """What the stamp names: the counting code and the predicate it counts by."""
    return hashlib.sha256((_functions_source(subject_facts_live) + "\x00"
                           + canonical.canonical_sql(conn, "e")).encode()
                          ).hexdigest()[:16]


def write_subject_facts(conn: sqlite3.Connection) -> int:
    """Write every subject's count, years and tiers, one row a subject, the
    triggers that withdraw the stamp, and the stamp.

    A corpus without tags is left without the table, which a reader takes
    for "count it live" (and finds nothing). Tiers go in as a JSON list of
    pairs, so a confidence left NULL comes back as None, as the live count
    gives it. The stamp goes first and comes back last, so a write stopped
    part way leaves a table the web does not read."""
    if not all(table_exists(conn, t)
               for t in ("entries", "entry_tag", "taxonomy_closure")):
        return 0
    facts = subject_facts_live(conn)
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,"
                 " value TEXT)")
    conn.execute("DELETE FROM meta WHERE key = ?", (SUBJECT_FACTS_STAMP,))
    for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger'"
            " AND name LIKE 'subject\\_facts\\_stale\\_%' ESCAPE '\\'").fetchall():
        conn.execute(f"DROP TRIGGER IF EXISTS {name}")
    conn.execute("CREATE TABLE IF NOT EXISTS subject_facts ("
                 " tag_id TEXT PRIMARY KEY, n INTEGER NOT NULL,"
                 " y0 INTEGER, y1 INTEGER, tiers TEXT NOT NULL DEFAULT '[]')")
    conn.execute(f"DELETE FROM {SUBJECT_FACTS}")
    rows = []
    for tag, n in facts["n"].items():
        y0, y1 = facts["span"].get(tag) or (None, None)
        tiers = sorted(facts["tiers"].get(tag, {}).items(),
                       key=lambda kv: (kv[0] is None, kv[0] or ""))
        rows.append((tag, n, y0, y1, json.dumps(tiers)))
    conn.executemany(f"INSERT INTO {SUBJECT_FACTS} (tag_id, n, y0, y1, tiers)"
                     f" VALUES (?, ?, ?, ?, ?)", rows)
    for _name, sql in subject_facts_triggers(conn):
        conn.execute(sql)
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                 (SUBJECT_FACTS_STAMP, subject_facts_digest(conn)))
    return len(rows)


def subject_facts_refusal(conn: sqlite3.Connection) -> str | None:
    """Why the web may not read the subjects' counts, or None where it may:
    the corpus holds them, stamped by this counting code and predicate, with
    every trigger that withdraws the stamp in place as written (a table
    dropped and made again loses its triggers, and a later write would leave
    the stamp standing). Anything refused, the web counts live."""
    try:
        if not table_exists(conn, SUBJECT_FACTS):
            return "not written"
        if not table_exists(conn, "meta"):
            return "unstamped: the corpus has no meta table"
        row = conn.execute("SELECT value FROM meta WHERE key = ?",
                           (SUBJECT_FACTS_STAMP,)).fetchone()
        if row is None:
            return ("unstamped: never stamped, or the stamp was withdrawn by a"
                    " write to the tags, the subject tree or the entries after"
                    " the table")
        if row[0] != subject_facts_digest(conn):
            return "stamped by other counting code or another canonical rule"
        shadowed = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_temp_master WHERE name IN"
            f" ({','.join('?' * len(SUBJECT_FACTS_INPUTS))})",
            SUBJECT_FACTS_INPUTS)]
        if shadowed:
            return (f"this connection shadows {', '.join(sorted(shadowed))}"
                    f" with a TEMP table, so it reads another corpus than"
                    f" the file's")
        want = dict(subject_facts_triggers(conn))
        have = dict(conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND"
            f" name IN ({','.join('?' * len(want))})", list(want)).fetchall())
    except sqlite3.Error as e:
        return f"unreadable ({e})"
    if have != want:
        return (f"{sum(have.get(n) != s for n, s in want.items())} of the"
                f" {len(want)} triggers that withdraw its stamp are missing or"
                f" changed, so a write since may have left it standing")
    return None


def read_subject_facts(conn: sqlite3.Connection) -> dict | None:
    """The written counts, in subject_facts_live's shape, or None where there
    are none to trust (subject_facts_refusal, or a row this code cannot read):
    the caller then counts live, which is slower and right."""
    if subject_facts_refusal(conn) is not None:
        return None
    out: dict = {"n": {}, "span": {}, "tiers": {}}
    try:
        for tag, n, y0, y1, tiers in conn.execute(
                f"SELECT tag_id, n, y0, y1, tiers FROM {SUBJECT_FACTS}"):
            out["n"][tag] = n
            if y0:
                out["span"][tag] = [y0, y1]
            pairs = json.loads(tiers)
            if pairs:
                out["tiers"][tag] = {conf: k for conf, k in pairs}
    except (sqlite3.Error, TypeError, ValueError):
        return None
    return out


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create the three tables and their indexes if they are not there.

    Statement by statement rather than `executescript`, which COMMITS any open
    transaction before it runs — `run()` holds one transaction around all three
    builds so a half-built set of tables is never visible, and a schema call
    inside it would silently end that."""
    for stmt in (s.strip() for s in SCHEMA.split(";")):
        if stmt:
            conn.execute(stmt)


# --- what may be counted ----------------------------------------------------

def canonical_entries(conn: sqlite3.Connection) -> int:
    """(Re)build the TEMP table of entry ids these aggregates may count.

    THE SITE'S SET, ASKED OF ITS ONE HOME. 92,327 of the corpus's 584,660
    entries are a second reading of a writ that is already in it, and an
    aggregate that counts both reports a corpus 19% larger than the one it
    holds — the person who appears in one writ twice, the county with a fifth
    more business than it did. The exclusion cannot be left to each query to
    remember, because the query that forgets is invisible: it returns a bigger
    number, not an error.

    So the set is `etl.canonical.canonical_sql`'s, the fragment every page
    ANDs into its own counts: `entries.is_canonical` where the corpus carries
    it, the predicate it is written from where it does not. Until 2026-12-15
    this function decided for itself, from `entry_identity` and
    `entry_rereadings` alone, and so counted the 2,353 entries the predicate
    also leaves out as `damaged` or `paratext` (`entry_text_class`): 503,227
    against the site's 500,874 on the served corpus, 0 the other way. A place
    page prints its summary's span and `n_people` beside its own live count,
    and Clarendon's summary said 2,449 entries where its page counted 2,443;
    over the site's set 158 of 2,904 places and 3,476 of 293,741 persons read
    otherwise (docs/review/2026-12-15-the-summaries-count-the-sites-set.md).
    The flag is the site's own reading, so a summary and the page beside it
    are one count even where the flag is behind its predicate (etl.verify's
    canonical-flag gate names that), and a full `run()` writes the flag
    before any summary for that reason.

    One rule more than the site's is kept, because it can only remove: where
    `entry_identity` has no row for an entry, `entry_rereadings.other_id`
    naming it a second reading is enough to leave it out, so a partially
    built identity table cannot quietly readmit the duplicates it has not
    reached yet. The site's predicate reads the pairs only where the identity
    table is absent. On the served corpus the rule reaches no entry (every
    entry has an identity row, measured 2026-12-15); whether the one home
    should hold it is TODO.md's question, not this function's.

    A corpus with none of the marker tables (a fixture, or a build from
    before any of those passes existed) counts everything, which is the only
    honest answer available to it: refusing to count would be worse than the
    gap it closes.
    """
    conn.execute(f"DROP TABLE IF EXISTS temp.{CANON}")
    conn.execute(f"CREATE TEMP TABLE {CANON} (entry_id INTEGER PRIMARY KEY)")
    if not table_exists(conn, "entries"):
        return 0
    sql = (f"INSERT INTO {CANON} (entry_id) SELECT e.id FROM entries e"
           f" WHERE {canonical.canonical_sql(conn, 'e')}")
    has_identity = (table_exists(conn, "entry_identity")
                    and "is_primary" in columns(conn, "entry_identity"))
    has_rereadings = (table_exists(conn, "entry_rereadings")
                      and "other_id" in columns(conn, "entry_rereadings"))
    if has_identity and has_rereadings:
        # No identity row is not a verdict of "duplicate"; it is silence,
        # and the pairs speak for the rows identity is silent on.
        sql += (" AND (e.id IN (SELECT entry_id FROM entry_identity)"
                " OR e.id NOT IN (SELECT other_id FROM entry_rereadings))")
    conn.execute(sql)
    return conn.execute(f"SELECT COUNT(*) FROM {CANON}").fetchone()[0]


# `e` is the entries alias every query below uses.
_CANON_JOIN = f" JOIN {CANON} kc ON kc.entry_id = e.id"


def _log(msg: str, quiet: bool) -> None:
    if not quiet:
        print(msg, file=sys.stderr)


def _drop_temp(conn: sqlite3.Connection, *names: str) -> None:
    for n in names:
        conn.execute(f"DROP TABLE IF EXISTS temp.{n}")


def _grouped_temp(conn: sqlite3.Connection, name: str, select: str) -> None:
    """Materialize a `GROUP BY <key>` result as an indexed TEMP table.

    The aggregation stays inside SQLite — a million grouped rows have no
    business travelling through Python to be joined back on — and the unique
    index is what keeps the final assembly a lookup rather than a scan."""
    _drop_temp(conn, name)
    conn.execute(f"CREATE TEMP TABLE {name} AS {select}")
    conn.execute(f"CREATE UNIQUE INDEX ix_{name} ON {name}(gid)")


def _top_temp(conn: sqlite3.Connection, name: str, select: str,
              cap: int) -> None:
    """Materialize a capped, ranked breakdown as TEMP (gid, js) JSON rows.

    `select` must yield (gid, value, n) already ordered by gid then n
    descending; the groups are then closed off in one streaming pass. Read in
    `fetchmany` batches, never `fetchall`: the per-person place breakdown is
    around a million rows, and only ten per person survive.
    """
    _drop_temp(conn, name)
    conn.execute(f"CREATE TEMP TABLE {name} (gid INTEGER PRIMARY KEY,"
                 f" js TEXT NOT NULL)")
    ins = f"INSERT OR REPLACE INTO {name} (gid, js) VALUES (?, ?)"
    pending: list[tuple[int, str]] = []
    current: int | None = None
    bucket: list[list] = []

    def close(gid: int, rows: list[list]) -> None:
        pending.append((gid, json.dumps(rows, separators=(",", ":"))))
        if len(pending) >= BATCH:
            conn.executemany(ins, pending)
            pending.clear()

    cur = conn.execute(select)
    while True:
        rows = cur.fetchmany(BATCH)
        if not rows:
            break
        for gid, value, n in rows:
            if gid != current:
                if current is not None:
                    close(current, bucket)
                current, bucket = gid, []
            if len(bucket) < cap:
                bucket.append([value, n])
    if current is not None:
        close(current, bucket)
    if pending:
        conn.executemany(ins, pending)


# --- facet counts -----------------------------------------------------------

def build_facet_counts(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Rebuild `facet_counts`: the corpus-wide count behind every facet control.

    Six GROUP BYs, run once per build instead of once per page. Each `n` counts
    ENTRIES, including the item_type row: an act-type facet filters documents,
    so the number beside it must be the number of documents choosing it returns
    (a single entry can enrol two pardons, and did).
    """
    ensure_schema(conn)
    canonical_entries(conn)
    conn.execute("DELETE FROM facet_counts")
    if not table_exists(conn, "entries"):
        return 0
    j = _CANON_JOIN
    rows: list[tuple[str, str, str, int]] = []

    def collect(facet: str, sql: str, label_of=None) -> None:
        for r in conn.execute(sql):
            value, label, n = r[0], r[1], r[2]
            if value is None or value == "":
                continue
            value = str(value)
            label = label_of(value) if label_of else (label or value)
            rows.append((facet, value, str(label), int(n)))

    if table_exists(conn, "monarchs"):
        collect("monarch",
                f"SELECT m.short_code, m.name, COUNT(*) FROM entries e{j}"
                f" JOIN monarchs m ON m.id = e.monarch_id"
                f" GROUP BY m.short_code, m.name")
    if table_exists(conn, "roll_types"):
        collect("roll_type",
                f"SELECT rt.code, rt.name, COUNT(*) FROM entries e{j}"
                f" JOIN roll_types rt ON rt.id = e.roll_type_id"
                f" GROUP BY rt.code, rt.name")
    if table_exists(conn, "entry_items"):
        collect("item_type",
                f"SELECT ei.item_type, ei.item_type,"
                f" COUNT(DISTINCT ei.entry_id) FROM entry_items ei"
                f" JOIN {CANON} kc ON kc.entry_id = ei.entry_id"
                f" WHERE ei.item_type IS NOT NULL"
                f" GROUP BY ei.item_type",
                label_of=lambda v: itemtypes.TYPE_LABELS.get(v, v))
    collect("date_confidence",
            f"SELECT e.date_confidence, e.date_confidence, COUNT(*)"
            f" FROM entries e{j} WHERE e.date_confidence IS NOT NULL"
            f" GROUP BY e.date_confidence")
    if table_exists(conn, "locations"):
        # Counties reach an entry through the place it was ISSUED at, which is
        # the join the search page's county facet has always used.
        collect("county",
                f"SELECT l.county, l.county, COUNT(*) FROM entries e{j}"
                f" JOIN locations l ON l.id = e.location_id"
                f" WHERE l.county IS NOT NULL AND l.county <> ''"
                f" GROUP BY l.county")
    # `year`, not substr(entry_date): db.repair_missing_year_month guarantees a
    # dated entry carries both, and the year column is indexed.
    collect("decade",
            f"SELECT (e.year / 10) * 10, NULL, COUNT(*) FROM entries e{j}"
            f" WHERE e.year IS NOT NULL GROUP BY e.year / 10",
            label_of=lambda v: f"{v}s")

    conn.executemany(
        "INSERT OR REPLACE INTO facet_counts (facet, value, label, n)"
        " VALUES (?, ?, ?, ?)", rows)
    per = {f: sum(1 for r in rows if r[0] == f) for f in FACETS}
    _log("facet_counts: " + ", ".join(f"{f} {per.get(f, 0)}" for f in FACETS),
         quiet)
    return len(rows)


# --- person summary ---------------------------------------------------------

def build_person_summary(conn: sqlite3.Connection, quiet: bool = False,
                         into: str | None = None) -> int:
    """Rebuild `person_summary`: what /person/<slug> asks in ~15 queries.

    A row for EVERY person, not only for those with canonical entries. A person
    whose only appearance is a second reading of one writ still has a page, and
    a missing row is a hole every caller has to remember to fill; a row of
    zeros is the same fact, stated where it will be read.

    `into` names another table of the same columns to build into (a TEMP
    table: `summary_drift`, which asks what a rebuild would move and writes
    nothing to the corpus); the schema is then left alone.
    """
    if into is None:
        ensure_schema(conn)
        into = "person_summary"
    canonical_entries(conn)
    conn.execute(f"DELETE FROM {into}")
    if not (table_exists(conn, "persons") and table_exists(conn, "entry_persons")):
        _log("person_summary: no persons/entry_persons in this corpus", quiet)
        return 0
    j = f" JOIN {CANON} kc ON kc.entry_id = ep.entry_id"
    has_items = table_exists(conn, "entry_items")

    # entry_persons is UNIQUE(entry_id, person_id), so COUNT(*) here already is
    # COUNT(DISTINCT entry) and does not pay for the distinct.
    _grouped_temp(conn, "_ps_totals",
                  f"SELECT ep.person_id AS gid, COUNT(*) AS n,"
                  f" MIN(e.entry_date) AS d0, MAX(e.entry_date) AS d1"
                  f" FROM entry_persons ep{j}"
                  f" JOIN entries e ON e.id = ep.entry_id"
                  f" GROUP BY ep.person_id")
    if has_items:
        _grouped_temp(conn, "_ps_acts",
                      f"SELECT ep.person_id AS gid, COUNT(*) AS n"
                      f" FROM entry_persons ep{j}"
                      f" JOIN entry_items ei ON ei.entry_id = ep.entry_id"
                      f" GROUP BY ep.person_id")
        _top_temp(conn, "_ps_types",
                  f"SELECT ep.person_id AS gid, ei.item_type AS v,"
                  f" COUNT(DISTINCT ei.entry_id) AS n"
                  f" FROM entry_persons ep{j}"
                  f" JOIN entry_items ei ON ei.entry_id = ep.entry_id"
                  f" WHERE ei.item_type IS NOT NULL"
                  f" GROUP BY ep.person_id, ei.item_type"
                  f" ORDER BY ep.person_id, n DESC, ei.item_type",
                  TOP_TYPES)
    else:
        _drop_temp(conn, "_ps_acts", "_ps_types")
        _grouped_temp(conn, "_ps_acts", "SELECT NULL AS gid, 0 AS n WHERE 0")
        _top_temp(conn, "_ps_types", "SELECT NULL, NULL, 0 WHERE 0", TOP_TYPES)
    _top_temp(conn, "_ps_places",
              f"SELECT ep.person_id AS gid, e.location_id AS v, COUNT(*) AS n"
              f" FROM entry_persons ep{j}"
              f" JOIN entries e ON e.id = ep.entry_id"
              f" WHERE e.location_id IS NOT NULL"
              f" GROUP BY ep.person_id, e.location_id"
              f" ORDER BY ep.person_id, n DESC, e.location_id",
              TOP_PLACES)
    # Companions, counted exactly rather than sampled: 36.1M shared-entry pairs
    # collapse to one distinct count per person in ~15s, which is a build-time
    # price for a number the page otherwise cannot state at all (it was
    # printing the length of its own capped list, 15, as the total).
    _grouped_temp(conn, "_ps_co",
                  f"SELECT a.person_id AS gid,"
                  f" COUNT(DISTINCT b.person_id) AS n"
                  f" FROM entry_persons a"
                  f" JOIN {CANON} kc ON kc.entry_id = a.entry_id"
                  f" JOIN entry_persons b ON b.entry_id = a.entry_id"
                  f"  AND b.person_id <> a.person_id"
                  f" GROUP BY a.person_id")

    conn.execute(
        f"INSERT INTO {into} (person_id, n_entries, n_acts, date_min,"
        " date_max, top_places, top_types, n_companions)"
        " SELECT p.id, COALESCE(t.n, 0), COALESCE(a.n, 0), t.d0, t.d1,"
        " COALESCE(tp.js, '[]'), COALESCE(ty.js, '[]'), COALESCE(co.n, 0)"
        " FROM persons p"
        " LEFT JOIN _ps_totals t ON t.gid = p.id"
        " LEFT JOIN _ps_acts   a ON a.gid = p.id"
        " LEFT JOIN _ps_places tp ON tp.gid = p.id"
        " LEFT JOIN _ps_types  ty ON ty.gid = p.id"
        " LEFT JOIN _ps_co     co ON co.gid = p.id")
    _drop_temp(conn, "_ps_totals", "_ps_acts", "_ps_places", "_ps_types",
               "_ps_co")
    n = conn.execute(f"SELECT COUNT(*) FROM {into}").fetchone()[0]
    seen = conn.execute(f"SELECT COUNT(*) FROM {into}"
                        " WHERE n_entries > 0").fetchone()[0]
    _log(f"person_summary: {n:,} people, {seen:,} of them in a canonical entry",
         quiet)
    return n


# --- place summary ----------------------------------------------------------

def build_place_summary(conn: sqlite3.Connection, quiet: bool = False,
                        into: str | None = None) -> int:
    """Rebuild `place_summary`: what /place/<slug> asks, once per build.

    "Issued at", i.e. `entries.location_id` — the same relation the place page
    counts, not `entry_places` (which is "named anywhere in the text"). The two
    are different questions and one table must answer only one of them.
    `into` as for `build_person_summary`.
    """
    if into is None:
        ensure_schema(conn)
        into = "place_summary"
    canonical_entries(conn)
    conn.execute(f"DELETE FROM {into}")
    if not table_exists(conn, "locations"):
        _log("place_summary: no locations in this corpus", quiet)
        return 0
    j = _CANON_JOIN
    _grouped_temp(conn, "_pl_totals",
                  f"SELECT e.location_id AS gid, COUNT(*) AS n,"
                  f" MIN(e.entry_date) AS d0, MAX(e.entry_date) AS d1"
                  f" FROM entries e{j} WHERE e.location_id IS NOT NULL"
                  f" GROUP BY e.location_id")
    if table_exists(conn, "entry_items"):
        _top_temp(conn, "_pl_types",
                  f"SELECT e.location_id AS gid, ei.item_type AS v,"
                  f" COUNT(DISTINCT ei.entry_id) AS n FROM entries e{j}"
                  f" JOIN entry_items ei ON ei.entry_id = e.id"
                  f" WHERE e.location_id IS NOT NULL"
                  f" AND ei.item_type IS NOT NULL"
                  f" GROUP BY e.location_id, ei.item_type"
                  f" ORDER BY e.location_id, n DESC, ei.item_type",
                  TOP_TYPES)
    else:
        _top_temp(conn, "_pl_types", "SELECT NULL, NULL, 0 WHERE 0", TOP_TYPES)
    if table_exists(conn, "entry_persons"):
        _grouped_temp(conn, "_pl_people",
                      f"SELECT e.location_id AS gid,"
                      f" COUNT(DISTINCT ep.person_id) AS n FROM entries e{j}"
                      f" JOIN entry_persons ep ON ep.entry_id = e.id"
                      f" WHERE e.location_id IS NOT NULL"
                      f" GROUP BY e.location_id")
    else:
        _grouped_temp(conn, "_pl_people", "SELECT NULL AS gid, 0 AS n WHERE 0")

    conn.execute(
        f"INSERT INTO {into} (location_id, n_entries, date_min,"
        " date_max, top_types, n_people)"
        " SELECT l.id, COALESCE(t.n, 0), t.d0, t.d1,"
        " COALESCE(ty.js, '[]'), COALESCE(pe.n, 0)"
        " FROM locations l"
        " LEFT JOIN _pl_totals t ON t.gid = l.id"
        " LEFT JOIN _pl_types ty ON ty.gid = l.id"
        " LEFT JOIN _pl_people pe ON pe.gid = l.id")
    _drop_temp(conn, "_pl_totals", "_pl_types", "_pl_people")
    n = conn.execute(f"SELECT COUNT(*) FROM {into}").fetchone()[0]
    seen = conn.execute(f"SELECT COUNT(*) FROM {into}"
                        " WHERE n_entries > 0").fetchone()[0]
    _log(f"place_summary: {n:,} places, {seen:,} of them issuing a canonical"
         f" entry", quiet)
    return n


# --- whether a summary is still the corpus's ---------------------------------

# Each summary, the column it is keyed by, and the builder that writes it.
SUMMARIES = {"place_summary": ("location_id", build_place_summary),
             "person_summary": ("person_id", build_person_summary)}


def summary_drift(conn: sqlite3.Connection, table: str) -> dict | None:
    """What a rebuild of `table` (`--only places`, `--only persons`) would
    move, asked without writing the corpus.

    Found 2026-12-15: every date write's companions ran `--only facets`, which
    wrote neither summary, and nothing asked whether either was still the
    corpus's. Asked read-only on the served corpus that afternoon,
    `place_summary` held 18 of 2,904 rows the corpus no longer sums so (10 a
    first date, 2 a last, 7 a count), which a place page prints as its span,
    and `person_summary` 1,576 of 293,705, 36 persons holding no row (the lost
    pages' minted persons): the stale layer of decision 6
    (etl.verify.check_the_summaries_are_current).

    The summary is built again by its own builder into a TEMP table and
    compared with the stored one row by row, then the TEMP table is dropped:
    a read-only connection will do. On a connection with no open transaction
    each statement runs alone (no transaction spans the build, so the read
    lock a writer's commit waits on is held a statement at a time: 48 s for
    the places and 226 s for the persons, cold, on the served corpus), and
    the connection is left as it was found. None where the table is absent,
    which etl.verify.LAYER_PASSES fails on its own.

    Returns `stored` and `built` (rows), `only_stored` (rows naming nothing
    the corpus has), `only_built` (the keys with no row), `differ` (rows
    whose values moved), `by_column` and `sample` (up to 10 moved keys).
    """
    key, build = SUMMARIES[table]
    if not table_exists(conn, table):
        return None
    now = f"_{table}_now"
    alone = not conn.in_transaction and conn.isolation_level is not None
    level = conn.isolation_level
    if alone:
        conn.isolation_level = None
    try:
        _drop_temp(conn, now)
        conn.execute(f"CREATE TEMP TABLE {now} AS SELECT * FROM main.{table}"
                     f" WHERE 0")
        build(conn, quiet=True, into=f"temp.{now}")
        cols = [c for c in columns(conn, table) if c != key]
        moved = " OR ".join(f"m.{c} IS NOT t.{c}" for c in cols)
        rows = conn.execute(
            f"SELECT m.{key}, " + ", ".join(f"m.{c} IS NOT t.{c}" for c in cols)
            + f" FROM main.{table} m JOIN temp.{now} t ON t.{key} = m.{key}"
            f" WHERE {moved} ORDER BY m.{key}").fetchall()
        out = {
            "stored": conn.execute(
                f"SELECT COUNT(*) FROM main.{table}").fetchone()[0],
            "built": conn.execute(
                f"SELECT COUNT(*) FROM temp.{now}").fetchone()[0],
            "only_stored": conn.execute(
                f"SELECT COUNT(*) FROM main.{table} WHERE {key} NOT IN"
                f" (SELECT {key} FROM temp.{now})").fetchone()[0],
            "only_built": [r[0] for r in conn.execute(
                f"SELECT {key} FROM temp.{now} WHERE {key} NOT IN"
                f" (SELECT {key} FROM main.{table}) ORDER BY {key}")],
            "differ": len(rows),
            "by_column": {c: sum(1 for r in rows if r[i + 1])
                          for i, c in enumerate(cols)},
            "sample": [r[0] for r in rows[:10]],
        }
    finally:
        _drop_temp(conn, now, CANON)
        if alone:
            conn.isolation_level = level
    return out


# --- the pass ---------------------------------------------------------------

ONLY = ("facets", "persons", "places", "index", "names", "characters",
        "folds", "subjects", "canonical")


def run(db_path: str, only: str | None = None, quiet: bool = False) -> dict:
    """Build every materialized table, in ONE transaction, and report the counts.

    One transaction because these tables are read together: a reader who
    arrives between a rebuilt `facet_counts` and a not-yet-rebuilt
    `person_summary` is served two corpora at once, and would have no way to
    tell. Either the whole set moves or none of it does.
    """
    if only is not None and only not in ONLY:
        raise ValueError(f"--only must be one of {', '.join(ONLY)}")
    conn = connect(db_path)
    try:
        ensure_schema(conn)
        if conn.in_transaction:
            conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        started = time.time()
        out: dict[str, int] = {}
        # WHICH ENTRIES COUNT, written down per entry, and written
        # FIRST, because the summaries count by it
        # (canonical_entries asks etl.canonical.canonical_sql, which reads
        # this column): written after them, a full build's summaries
        # counted by the flag of the build before (2026-12-15).
        #
        # The same argument as the three tables below, applied to the
        # predicate rather than to an aggregate. etl.canonical decides which
        # entries this site counts, and every counting query on the site ANDs
        # its fragment in - which expanded to two `NOT (id IN (SELECT ...))`
        # subqueries and so re-scanned entry_identity's 584,660 rows PER
        # STATEMENT. Counting one person's three entries: 137.8 ms with the
        # subqueries, 1.9 ms with the column. A median person page ran 592 ms
        # of SQL and three statements carrying this predicate were 544 of it.
        #
        # It belongs here and not in a stage of its own: it needs
        # entry_identity and entry_text_class (textclass and identity run
        # earlier) and it must precede verify, which is exactly this pass's
        # slot. The column is DEFINED by the predicate, so a new exclusion in
        # etl.canonical._EXCLUSIONS propagates with no edit here.
        # `--only canonical` writes the flag alone, for an insert's
        # companions: a full run also rebuilds every person's and place's
        # summary, which moved 1,357 person summaries no new row could reach
        # on a clone holding the lost pages' 63 rows (2026-12-15,
        # docs/review/2026-12-15-the-lost-pages-companions.md).
        if only in (None, "canonical"):
            t = time.time()
            out["canonical_entries"] = canonical.materialize(conn)
            _log(f"  canonical flag in {time.time() - t:.1f}s", quiet)
        if only in (None, "facets"):
            t = time.time()
            out["facet_counts"] = build_facet_counts(conn, quiet)
            _log(f"  facets in {time.time() - t:.1f}s", quiet)
        if only in (None, "persons"):
            t = time.time()
            out["person_summary"] = build_person_summary(conn, quiet)
            _log(f"  persons in {time.time() - t:.1f}s", quiet)
        # `--only facets` writes the place summary too: a date write's
        # companions run it, and a place page prints its span from it
        # (SUMMARIES, above; 48 s cold on the served corpus). Not the person
        # summary: 226 s, and no page reads it.
        if only in (None, "places", "facets"):
            t = time.time()
            out["place_summary"] = build_place_summary(conn, quiet)
            _log(f"  places in {time.time() - t:.1f}s", quiet)
        # The first request's two answers (WHOLE_NAMES, above): written here
        # so that no worker computes them on a reader's time.
        if only in (None, "names"):
            t = time.time()
            out["whole_names"] = write_whole_names(conn)
            _log(f"  whole names in {time.time() - t:.1f}s", quiet)
        if only in (None, "characters"):
            t = time.time()
            out["vocab_characters"] = write_vocab_characters(conn)
            _log(f"  character census in {time.time() - t:.1f}s", quiet)
        # Every person's spellings, folded (PERSON_FOLDS, above), so the
        # search asks only for persons holding a spelling that can score.
        if only in (None, "folds"):
            t = time.time()
            out["person_folds"] = write_person_folds(conn)
            _log(f"  person folds in {time.time() - t:.1f}s", quiet)
        # The index that holds the flag, written after it, so a build
        # carries both (ONE_PASS_INDEX, above). `--only index` writes it alone
        # on a corpus whose flag is already written: 5 s on the served corpus.
        if only in (None, "index"):
            t = time.time()
            out["one_pass_index"] = write_one_pass_index(conn)
            _log(f"  one pass's index in {time.time() - t:.1f}s"
                 + ("" if out["one_pass_index"] else
                    " (not written: the corpus lacks the flag or a column)"),
                 quiet)
        # Every subject's count, years and tiers (SUBJECT_FACTS, above),
        # after the canonical flag a full build has just written. `--only
        # facets` writes them too, so a date write's companions keep the
        # subjects' years current with the facets'.
        if only in (None, "facets", "subjects"):
            t = time.time()
            out["subject_facts"] = write_subject_facts(conn)
            _log(f"  subjects in {time.time() - t:.1f}s", quiet)
        # A materialized count outlives the data it was read from, so it has to
        # say when it was taken. Without this, the only way to tell a stale
        # table from a fresh one is to recompute it, which is the cost this
        # pass exists to remove. An index alone is no count: SQLite keeps it
        # true of its table, so `--only index` takes nothing to date. Nor do
        # the first request's two answers or the persons' folds: they are no
        # count either, and etl.verify asks them against the corpus directly,
        # so `--only names`, `--only characters` and `--only folds` leave the
        # stamp to the counts, and so does `--only canonical` (the flag is
        # asked against its predicate directly too).
        if only not in ("index", "names", "characters", "folds", "canonical"):
            conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY"
                         " KEY, value TEXT)")
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES"
                         " ('precompute_built_at', datetime('now'))")
        conn.commit()
        _log("precompute: " + ", ".join(f"{k} {v:,}" for k, v in out.items())
             + f" in {time.time() - started:.1f}s", quiet)
        return out
    except BaseException:
        conn.rollback()
        raise
    finally:
        # The TEMP tables die with the connection; nothing to clean up.
        conn.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.precompute", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--only", choices=ONLY,
                    help="rebuild one table only, or write the one pass's index"
                         " alone (default: all of them); `names` and"
                         " `characters` write the first request's two answers,"
                         " `folds` every person's spellings folded, `subjects`"
                         " every subject's count, years and tiers (which"
                         " `facets` writes too), `canonical` the canonical"
                         " flag alone")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    out = run(args.db, only=args.only, quiet=args.quiet)
    if args.only == "index" and not out.get("one_pass_index"):
        # asked for by name, so not writing it is a failure, not a note
        print("etl.precompute: the one pass's index was NOT written: the"
              " corpus lacks the canonical flag (run etl.precompute without"
              " --only first) or one of the index's columns", file=sys.stderr)
        return 1
    # and the same for the first request's two answers: a corpus with nothing
    # to write them from leaves no table, which a reader takes for "compute
    # it live", so a run asked for one by name and writing none says so
    for name, table, source in (("names", WHOLE_NAMES, "persons"),
                                ("characters", VOCAB_CHARACTERS, "word_vocab"),
                                ("folds", PERSON_FOLDS,
                                 "persons or person_variants"),
                                ("subjects", SUBJECT_FACTS,
                                 "entry_tag or taxonomy_closure")):
        if args.only != name:
            continue
        conn = connect(args.db, readonly=True)
        try:
            written = table_exists(conn, table)
        finally:
            conn.close()
        if not written:
            print(f"etl.precompute: {table} was NOT written: the corpus has"
                  f" no {source} table", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
