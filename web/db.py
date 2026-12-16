"""SQLite access helpers. Parameterized queries only: no string-built SQL."""
from __future__ import annotations

import json
import os
import re
import sqlite3

from etl.textnorm import fold_name
from pathlib import Path

_WB_CACHE: dict[str, re.Pattern] = {}


def _wb_match(text: str | None, word: str | None) -> int:
    """SQLite scalar: 1 if ``word`` occurs as a whole word in ``text``.

    Powers the "whole word" precision toggle, find 'mark' (a name) without
    matching 'marks' (currency), which the porter-stemmed FTS index conflates.
    Only ever evaluated over rows already narrowed by FTS, so it is cheap.
    """
    if not text or not word:
        return 0
    rx = _WB_CACHE.get(word)
    if rx is None:
        rx = re.compile(r"\b" + re.escape(word) + r"\b", re.IGNORECASE)
        if len(_WB_CACHE) < 512:
            _WB_CACHE[word] = rx
    return 1 if rx.search(text) else 0


def connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    # PERSIST never unlinks the rollback journal, which keeps rare writes
    # (entry_flags) working on filesystems that forbid file deletion.
    conn.execute("PRAGMA journal_mode = PERSIST")
    # SQLite's default page cache is ~2MB, which is nothing next to a
    # multi-GB corpus: a GROUP BY over one big place's entries (e.g.
    # /place/westminster's ~183k rows) re-reads the same btree pages from
    # disk over and over. Measured on the live corpus: the associated-people
    # query for Westminster ran 3.1s at the default cache_size and 2.1s at
    # 20MB, consistently, across repeated trials. One connection per
    # request (opened here, closed at the end of the route), so this is a
    # transient per-request ceiling, not a standing allocation.
    conn.execute("PRAGMA cache_size = -20000")
    conn.create_function("wb_match", 2, _wb_match, deterministic=True)
    # ALPHABETISING AN INDEX IS NOT ASCII ORDER. /families/d opened on
    # D'cnom, D'dioaes, D'HOOE, D'IUOR, D'libaXe, D'libaZ, D'tdmoot and
    # D'uwenavic before the first ordinary name, Daalun, because the sort
    # was LOWER(label) and the apostrophe is 39 where "a" is 97. Every
    # apostrophe form therefore led its letter. Registered here, beside
    # wb_match, so the SQL fallback in web/routes/family.py and the cached
    # Python sort beside it order by ONE definition and cannot drift;
    # fold_name is already the project's single answer to "are these the
    # same name", and it files a real D'Arcy among the D-a's where a
    # printed index puts it.
    conn.create_function("fold_name", 1,
                         lambda s: fold_name(s or ""), deterministic=True)
    return conn


def load_meta(conn: sqlite3.Connection) -> dict[str, str]:
    try:
        rows = conn.execute("SELECT key, value FROM meta").fetchall()
        return {r["key"]: r["value"] for r in rows}
    except sqlite3.OperationalError:
        return {}


def entry_count(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) AS n FROM entries").fetchone()
    return int(row["n"]) if row else 0


def row_get(row, column, default=None):
    """A column that may not exist yet, without a crash.

    The site is served older corpora as well as freshly built ones, and a
    column added by a later ETL pass (locations.display_name) raises IndexError
    on a sqlite3.Row from a database built before it. One accessor, so every
    such read fails the same safe way."""
    try:
        return row[column]
    except (IndexError, KeyError):
        return default


# THE WHOLE CORPUS IS ONE ANSWER, so it should be computed once.
#
# This lives beside connect() rather than in searchlib because it is a
# fact about the corpus, not about searching it: /about and
# /document-types are the same page for every reader too.
#
# The unfiltered /viz, /topic and /api/stats group over every entry a dozen
# times to produce a page that is identical for every visitor and changes
# only when the corpus is replaced. Measured on the served corpus: /viz
# 10.7s and /topic 12.5s, warm, every single request.
#
# Keyed on the corpus file's mtime, which is the key web/context.py already
# uses for _coverage_facts and _family_index, and for the same reason:
# replacing the database IS how this site deploys, so a swap invalidates
# every entry by itself and nothing needs restamping.
#
# Only questions with no bound parameters are kept. A query carrying a
# reader's own words or filters is that reader's question, and memoising
# those would grow without bound. `where` may still hold the canonical
# marker clause, which is unconditional and takes no parameters, so it goes
# into the key rather than being assumed away.
#
# Values are stored as JSON text and reparsed per call, so every caller gets
# its own object and no template or handler can poison the next reader's by
# mutating a nested list. Both memoised values are already round-tripped
# through json.dumps by the pages that embed them, so this asks nothing new
# of them.
WHOLE_CORPUS: dict[tuple, str] = {}
WHOLE_CORPUS_AT: list = [None]         # the corpus those entries belong to


def corpus_stamp(conn: sqlite3.Connection) -> tuple:
    """(file, mtime) of the attached corpus, or a stamp that never hits."""
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
        path = row[2] if row else ""
        if not path:
            return ("", 0)
        return (path, os.stat(path).st_mtime_ns)
    except (sqlite3.Error, OSError):
        return ("", 0)


def corpus_key(cache: dict, db_path) -> tuple:
    """The cache key for the corpus now on disk, having first retired any
    other corpus's entries from `cache`.

    Replacing the database file IS how this site deploys, so its mtime is
    the only invalidation signal needed: a swap changes the key and the
    next reader gets the new numbers. web/context.py carried these same
    six lines three times over, once per cached fact, which is three
    places to get wrong a rule that decides whether a reader is shown last
    week's figures.

    Deliberately NOT folded into memo_whole_corpus below. That one stores
    JSON so no caller can poison the next reader by mutating what it got
    back, and the facts this guards are Python objects with integer keys in
    places: a round trip would turn {1300: 412} into {"1300": 412} in
    silence, and a template indexing by year would find nothing.
    """
    try:
        stamp = db_path.stat().st_mtime_ns
    except OSError:
        stamp = 0
    key = (str(db_path), stamp)
    if key not in cache:
        cache.clear()                   # only ever one live corpus
    return key


def memo_peek(conn: sqlite3.Connection, key: tuple):
    """The memoised value for `key`, or None if this corpus has not got one.

    For the one caller whose computation is a long function body rather than
    a callable it can hand over. It must still pass the result to
    memo_whole_corpus on the way out. Everything about WHICH corpus is in
    scope is decided here, so there is still only one place that knows a
    swap retires the lot.
    """
    stamp = corpus_stamp(conn)
    if WHOLE_CORPUS_AT[0] != stamp:
        WHOLE_CORPUS.clear()
        WHOLE_CORPUS_AT[0] = stamp
        return None
    hit = WHOLE_CORPUS.get(key)
    return None if hit is None else json.loads(hit)


def memo_whole_corpus(conn: sqlite3.Connection, key: tuple, compute):
    """`compute()`, once per corpus, for a question every reader asks alike.

    Callers must have established there are no bound parameters before
    calling: the key cannot see them, so passing one would serve one
    reader's answer to the next.
    """
    stamp = corpus_stamp(conn)
    if WHOLE_CORPUS_AT[0] != stamp:     # only ever one live corpus
        WHOLE_CORPUS.clear()
        WHOLE_CORPUS_AT[0] = stamp
    hit = WHOLE_CORPUS.get(key)
    if hit is not None:
        return json.loads(hit)
    value = compute()
    WHOLE_CORPUS[key] = json.dumps(value)
    return value
