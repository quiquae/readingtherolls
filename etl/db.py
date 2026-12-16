"""One shared SQLite connect helper for the ETL side, so every module opens the corpus
the same way (Row factory + a busy_timeout that waits out the OCR batches' write locks)
instead of retyping the boilerplate. Mirrors web/db.py for the pipeline side."""
import re
import sqlite3
import sys
from pathlib import Path


def connect(db_path: str, readonly: bool = False, timeout_ms: int = 90000) -> sqlite3.Connection:
    """Open the corpus DB with a Row factory and a busy_timeout. `readonly` opens a
    ?mode=ro URI, which is safe to run alongside the OCR/ingest writers."""
    if readonly:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=timeout_ms / 1000)
    else:
        conn = sqlite3.connect(db_path, timeout=timeout_ms / 1000)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout={timeout_ms}")
    return conn


def _schema_key(conn: sqlite3.Connection):
    """A key that identifies THIS database at THIS schema version, or None
    when no stable key exists.

    Both halves are load-bearing and both were nearly got wrong:

    * `schema_version` alone is not enough. It is per-database and starts at
      zero, so two freshly created databases both report 0 -- verified -- and
      a cache keyed on it would hand one corpus's table list to another. The
      test suite builds a fixture corpus per test, so that is the likely case
      and not the exotic one.
    * the file path alone is not enough either: the ETL creates tables and
      then asks whether they exist, and the version is what notices.

    Returns None for an in-memory database, which has no path to tell it
    apart from the next one (both report '' and 0). Those are not cached;
    they are small, and correctness is not negotiable for a speed-up worth
    24 microseconds.

    A connection object cannot hold the cache itself: sqlite3.Connection
    accepts neither attribute assignment nor a weak reference, both checked.
    """
    path = next((r[2] for r in conn.execute("PRAGMA database_list")
                 if r[1] == "main"), "")
    if not path:
        return None
    return path, conn.execute("PRAGMA schema_version").fetchone()[0]


# One entry: the table list of the database last asked about, and the key it
# was read at. One rather than a dict because there is one live corpus.
_TABLES: dict = {"key": None, "names": frozenset()}


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """True if a TABLE (not index/view) of this name exists. The one shared check —
    web/app.py and the ETL passes used to open-code this SQL a dozen ways.

    ASKED 24 TO 28 TIMES PER PAGE, because the guarded-on-table-existence
    style this project uses deliberately (older corpora and the fixture have
    none of the marker tables and must still work) means every guard asks.
    A page's worth of those is two dozen round trips to sqlite_master for a
    set that cannot change while a request is running.

    So the whole list is fetched once and reused, keyed on SQLite's own
    `schema_version` — which the engine bumps on any DDL. That is what makes
    this safe for the ETL as well as the web app: a pass that CREATEs a table
    and then asks whether it exists gets a fresh read, because creating it
    moved the version. A plain per-connection cache would have answered "no"
    and quietly skipped the work.

    Measured on the served corpus: 42.2 us for the original lookup against
    18.7 us for the two pragmas that key the cache, so a cache HIT is 2.3x
    cheaper than the query it replaces even counting the key.
    """
    key = _schema_key(conn)
    if key is None:                       # in-memory: no stable identity
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,)).fetchone() is not None
    if _TABLES["key"] != key:
        _TABLES["names"] = frozenset(
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"))
        _TABLES["key"] = key
    return name in _TABLES["names"]


def columns(conn: sqlite3.Connection, table: str) -> set[str]:
    """Column names of `table`. Reads by position so it works with or without a
    Row factory — the r["name"] idiom silently breaks on plain connections."""
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def ensure_merge_requests(conn: sqlite3.Connection) -> None:
    """The user-submitted merge-request queue. ONE owner for this DDL — it used
    to be declared independently by etl/build.py and web/app.py, which is how
    schemas drift apart."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS merge_requests ("
        " id INTEGER PRIMARY KEY, kind TEXT NOT NULL, subject TEXT NOT NULL,"
        " target TEXT, note TEXT, contact TEXT,"
        " status TEXT NOT NULL DEFAULT 'open', ip_hash TEXT,"
        " created_at TEXT NOT NULL DEFAULT (datetime('now')))")


def ensure_entry_furniture(conn: sqlite3.Connection) -> None:
    """Spans of an entry that are the printed page talking, not the king.

    A calendar page carries a running head in capitals, the printed page
    number, the year, a "Membrane 12--cont." heading and the marginal place
    of issue. The Internet Archive OCR reads the page in reading order, so
    all of it arrives inside the entry text, and an entry that runs across a
    page break gets the next page's band dropped into the middle of a
    sentence.

    THIS IS AN ANNOTATION, NOT AN EDIT, and the distinction is the whole
    point. `entries.entry_text` is the reading as extracted and fidelity is
    owed to it; on 2026-09-23 a pass rewrote 12,681 readings in place on
    rules validated by sampling, which cannot say WHICH hundred of them it
    got wrong, and putting it back cost a day and left up to 322 entries
    with no original on file. A span here is a proposal: the view suppresses
    it, a human confirms or vetoes it, and a bad rule is one UPDATE from
    being undone.

    Keyed by entry_slug, not by row id, so the annotations survive a rebuild
    (the same durability rule as `flags` and the decisions files). And each
    span carries its own text, so the view can CHECK the offset still points
    at what was annotated and ignore it when the reading has moved under it.
    """
    conn.execute(
        "CREATE TABLE IF NOT EXISTS entry_furniture ("
        " id INTEGER PRIMARY KEY,"
        " entry_slug TEXT NOT NULL,"
        " span_start INTEGER NOT NULL,"
        " span_end INTEGER NOT NULL,"
        " kind TEXT NOT NULL"
        "   CHECK (kind IN ('head','membrane','page','margin','year')),"
        " span_text TEXT NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'proposed'"
        "   CHECK (status IN ('proposed','confirmed','vetoed')),"
        " decided_by TEXT,"
        " note TEXT,"
        " created_at TEXT NOT NULL DEFAULT (datetime('now')),"
        " UNIQUE (entry_slug, span_start, span_end))")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entry_furniture_slug"
                 " ON entry_furniture(entry_slug)")


def named_person_sql(conn: sqlite3.Connection, alias: str = "p") -> str:
    """SQL for "this record is a person, not a bucket of same-forename people".

    "we can't show 1 name people !! 'joan' is not enough for a person". A bare
    forename gathers every unnamed Joan in the rolls into one record: 112 of
    285,428 records, 1,454 entries, and 5,848 relationship rows read off them
    touching more than 1,400 real people.

    ONE PREDICATE, because there were two and both were wrong in the same way.
    `surname IS NOT NULL AND surname <> ''` passes the SHEARED case, where the
    surname field holds only a connective: "John Fitz" (273 entries) and "Henry
    le Fiz" (98) slid through every guard the site had. `persons.unidentified`
    is etl.people's own verdict, written once at build time, so no display code
    re-derives it and no two callers can disagree.

    Falls back to the old test where the column is absent, which is every
    corpus built before it: a guard that excluded everybody would be worse than
    the gap it closes.
    """
    a = f"{alias}." if alias else ""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(persons)")}
    if "unidentified" not in cols:
        return f"{a}surname IS NOT NULL AND {a}surname <> ''"
    return f"COALESCE({a}unidentified, 0) = 0"


def volume_language_sql(conn: sqlite3.Connection, alias: str = "v") -> str:
    """SELECT fragment giving `volume_language`, on any corpus.

    `volumes.language` is written by `etl.volumelanguage` from the committed
    measurement. It arrives with a corpus, not with a deploy, and this site
    has two origins behind one tunnel -- so for the minutes between shipping
    the code and shipping the corpus (and for any origin that has only one
    of the two), the column is absent on a machine that is serving readers.

    A missing column is a 500 on every list on the site. So this degrades to
    a literal NULL, which every caller must read as "not known", never as
    "English": the templates test `== 'latin'`, not `!= 'english'`.
    """
    a = f"{alias}." if alias else ""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(volumes)")}
    if "language" not in cols:
        return "NULL AS volume_language"
    return f"{a}language AS volume_language"

FLAG_KINDS = ("entry", "person", "place", "family", "office", "volume")


def ensure_flags(conn) -> None:
    """ONE report-a-problem table for every public entity (task #27).

    Keyed by kind + target_slug — the public URL identity, never a row id, so
    reports survive rebuilds (the same durability rule as the decisions
    files). Legacy entry_flags rows migrate on first run; the old table is
    left in place untouched."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS flags ("
        " id INTEGER PRIMARY KEY,"
        f" kind TEXT NOT NULL CHECK (kind IN {FLAG_KINDS!r}),"
        " target_slug TEXT NOT NULL,"
        " issue_type TEXT NOT NULL,"
        " note TEXT, contact TEXT,"
        " status TEXT NOT NULL DEFAULT 'open'"
        "   CHECK (status IN ('open','resolved','dismissed')),"
        " ip_hash TEXT,"
        " created_at TEXT NOT NULL DEFAULT (datetime('now')))")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_flags_status"
                 " ON flags(status, kind)")
    empty = conn.execute("SELECT 1 FROM flags LIMIT 1").fetchone() is None
    if empty and table_exists(conn, "entry_flags"):
        conn.execute(
            "INSERT INTO flags (kind, target_slug, issue_type, note, contact,"
            " status, ip_hash, created_at)"
            " SELECT 'entry', e.slug, f.issue_type, f.note, f.contact,"
            " f.status, f.ip_hash, f.created_at"
            " FROM entry_flags f JOIN entries e ON e.id = f.entry_id")
    conn.commit()


# The two external-content full-text indexes of `entries.entry_text`
# (db/schema_sqlite.sql): ranked search and trigram recall.
FULL_TEXT_INDEXES = ("entries_fts", "entries_trgm")
UPDATE_TRIGGER = "entries_au"
_EVENTS = ("insert", "delete", "update")


def full_text_kept(conn, event: str) -> set:
    """The full-text indexes a trigger on `entries` keeps in step when a row
    is inserted, deleted or has its text rewritten (`event` 'insert',
    'delete' or 'update'), read from each trigger's own SQL, not its name.

    A pass that adds, removes or rewrites an entry keeps by hand only the
    indexes no trigger keeps. Keeping one by hand as well deletes every token
    twice (FTS5's external-content 'delete' takes the text it is told was
    indexed and trusts it), which leaves the index failing its own integrity
    check with its totals short: `etl.fragments` once deleted a fragment by
    hand before the DELETE whose trigger deleted it again. Until 2026-12-15
    no corpus had an update trigger, so every rewrite of a text was by hand,
    and two passes forgot the trigram index (8,014 served rows,
    docs/review/2026-12-15-the-trigram-index-out-of-step.md).

    An update trigger keeps an index only where it fires on EVERY rewrite of
    a text and both deletes the old text and indexes the new: no `OF` list,
    or one naming entry_text (an `UPDATE OF membrane` trigger never fires on
    a text alone), and no `WHEN`, or one whose terms, joined by OR alone,
    include `old.entry_text IS NOT new.entry_text` (the schema's
    `entries_au`), with no parenthesis. Any other `WHEN` could let a rewrite
    through unindexed, so it keeps nothing and the pass swaps by hand."""
    if event not in _EVENTS:
        raise ValueError(f"event must be one of {_EVENTS}: {event!r}")
    found = set()
    for row in conn.execute("SELECT sql FROM sqlite_master"
                            " WHERE type = 'trigger' AND tbl_name = 'entries'"):
        sql = (row[0] or "").lower()
        flat = " ".join(re.sub(r"[\"`\[\]]", "", sql).split())
        m = re.match(r"create (?:temp |temporary )?trigger (?:if not exists )?"
                     r"[\w.]+ (?:before |after |instead of )?(insert|delete|update)"
                     r"(?: of ([\w, ]+?))? on [\w.]*entries(?: for each row)?"
                     r"(?: when (.+?))? begin\b", flat)
        if not m or m.group(1) != event:
            continue
        if event == "update" and not _fires_on_every_rewrite(m.group(2),
                                                             m.group(3)):
            continue
        body = re.sub(r"[\s\"`\[\]]+", "", sql)
        for t in FULL_TEXT_INDEXES:
            removes = f"insertinto{t}({t},rowid" in body and "'delete'" in body
            adds = f"insertinto{t}(rowid" in body
            if ((event == "delete" and removes) or (event == "insert" and adds)
                    or (event == "update" and removes and adds)):
                found.add(t)
    return found


_TEXT_CHANGED = {"old.entry_text is not new.entry_text",
                 "new.entry_text is not old.entry_text"}


def _fires_on_every_rewrite(of_cols, when) -> bool:
    """Does an UPDATE trigger with this `OF` list and `WHEN` clause (both as
    flattened, lower-case SQL, or None) fire whenever entry_text changes?"""
    if of_cols is not None and "entry_text" not in {
            c.strip() for c in of_cols.split(",")}:
        return False
    if when is None:
        return True
    # AND and NOT bind tighter than OR, so a term the top-level ORs split off
    # that is exactly the text-change test makes the clause true on every
    # rewrite; a parenthesis could hide the split (`NOT (... OR ...)`)
    if "(" in when:
        return False
    return any(term.strip() in _TEXT_CHANGED for term in re.split(r"\bor\b", when))


def schema_statement(name: str) -> str:
    """The one `CREATE ... IF NOT EXISTS <name>` statement of
    db/schema_sqlite.sql, as it stands there, so a migration of an existing
    corpus writes exactly what a build writes."""
    path = Path(__file__).resolve().parents[1] / "db" / "schema_sqlite.sql"
    found, buf = [], ""
    for line in path.read_text(encoding="utf-8").splitlines(keepends=True):
        if not buf and line.lstrip().startswith("--"):
            continue
        buf += line
        if sqlite3.complete_statement(buf):
            if re.search(rf"\bIF NOT EXISTS {re.escape(name)}\b", buf):
                found.append(buf.strip())
            buf = ""
    if len(found) != 1:
        raise LookupError(f"db/schema_sqlite.sql holds {len(found)} statements"
                          f" creating {name}")
    return found[0]


def _flat(sql: str) -> str:
    return " ".join(re.sub(r"\bIF NOT EXISTS\b", "", sql or "",
                           flags=re.I).split()).rstrip(";").lower()


def ensure_full_text_update_trigger(conn) -> str:
    """Give an existing corpus the schema's UPDATE trigger for both full-text
    indexes (db/schema_sqlite.sql, `entries_au`): 'added', 'already', or a
    refusal (`ValueError`) where a trigger of that name holds other SQL, which
    is a judgement nobody here made. Commits nothing itself, but SQLite
    commits a CREATE run with no transaction open at once (Python opens none
    for it), so call it inside the caller's own `BEGIN`, as
    `etl.migrate_multisource.add_update_trigger` does (the review of #563).

    Write it only on an index in step: the trigger deletes the text a row
    holds now, and a row the index holds with another text would lose tokens
    it never had (etl.verify's `check_the_full_text_indexes_hold_their_text`
    asks; `python3 -m etl.migrate_multisource --update-trigger` refuses where
    either index fails FTS5's rank-1 check)."""
    want = schema_statement(UPDATE_TRIGGER)
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger'"
                       " AND name = ?", (UPDATE_TRIGGER,)).fetchone()
    if row is not None:
        if _flat(row[0]) != _flat(want):
            raise ValueError(f"a trigger {UPDATE_TRIGGER} already stands with"
                             " other SQL; not replaced")
        return "already"
    conn.execute(want)
    return "added"


def stamp_corpus(conn: sqlite3.Connection) -> dict:
    """Re-derive the corpus-wide figures in `meta` from the data itself.

    Any pass that adds or removes entries must call this, because these values
    are what the site quotes on its home page, its footer and its About page,
    and a stamp written once at build time is outlived by every later pass. It
    silently was: the site advertised 365,970 entries while serving 361,510,
    and a build date two months older than the data.
    """
    from datetime import datetime, timezone
    try:
        # The advertised span must be a span the corpus can defend. A single
        # misread numeral once made the site announce "1001-1597" in its own
        # masthead, so dates we have marked uncertain are not quoted.
        row = conn.execute(
            "SELECT (SELECT COUNT(*) FROM entries) AS n,"
            " MIN(entry_date) AS d0, MAX(entry_date) AS d1 FROM entries"
            " WHERE COALESCE(date_confidence,'') <> 'uncertain'").fetchone()
        n, d0, d1 = (row[0], row[1], row[2]) if row else (0, "", "")
    except sqlite3.OperationalError:      # a corpus without dated entries
        n = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        d0 = d1 = ""
    facts = {"entry_count": str(n or 0), "date_min": d0 or "", "date_max": d1 or "",
             "build_date": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY,"
                 " value TEXT)")
    for k, v in facts.items():
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?,?)",
                     (k, v))
    conn.commit()
    return facts


# What a "<thing>_id" column points at. SQLite does not enforce these, so
# nothing complains when a row outlives its parent; only the site notices,
# by quoting a count that includes the dead.
PARENT_OF = {
    # entry_links joins one entry to another, so BOTH ends need naming here or
    # the sweep below checks half of every link and calls the table clean.
    # entry_backrefs does the same at mention level: `source_entry_id` is the
    # entry a back-reference was READ FROM, and a resolution whose source has
    # been reparsed away is a citation of nothing.
    "entry_id": "entries", "other_id": "entries",
    "source_entry_id": "entries",
    "person_id": "persons", "related_person_id": "persons",
    "subject_person_id": "persons", "location_id": "locations",
    "office_id": "offices", "volume_id": "volumes", "monarch_id": "monarchs",
    "roll_type_id": "roll_types",
}
# A dangling link in a junction table means the row itself is meaningless, so
# it goes. On an entity table the row is the thing itself and only the link is
# wrong, so the link is cleared: deleting an entry because its place was
# tidied away would be a cure worse than any disease.
ENTITY_TABLES = {"entries", "persons", "locations", "volumes", "offices",
                 "monarchs", "roll_types"}


def link_columns(conn: sqlite3.Connection) -> list[tuple[str, str, str]]:
    """Every (table, column, parent table) the schema implies."""
    out = []
    tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    for t in sorted(tables):
        for r in conn.execute(f"PRAGMA table_info({t})"):
            parent = PARENT_OF.get(r[1])
            if parent and parent in tables and parent != t:
                out.append((t, r[1], parent))
    return out


def entry_refs(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Every (table, column) that references entries.id, schema-discovered.

    Discovery rather than a hand-kept list, because the layer someone forgets
    is always the one that breaks."""
    out = []
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"
                             " AND name != 'entries'"):
        for r in conn.execute(f"PRAGMA table_info({t})"):
            if r[1] == "entry_id":
                out.append((t, r[1]))
    return out


def orphan_counts(conn: sqlite3.Connection) -> dict:
    """Rows whose link points at something that no longer exists."""
    out: dict[str, int] = {}
    for table, col, parent in link_columns(conn):
        n = conn.execute(
            f"SELECT COUNT(*) FROM {table} x LEFT JOIN {parent} p"
            f" ON p.id = x.{col} WHERE x.{col} IS NOT NULL"
            f" AND p.id IS NULL").fetchone()[0]
        if n:
            out[f"{table}.{col}"] = n
    return out


_IMPOSSIBLE_DAY = ("CAST(substr(entry_date, 6, 2) AS INT) NOT BETWEEN 1 AND 12"
                   " OR CAST(substr(entry_date, 9, 2) AS INT) NOT BETWEEN 1 AND 31")

# Kept as a fallback for a corpus with no monarchs table yet. The real bounds
# are read off the reigns, by _outside_the_reigns below.
_FALLBACK_SPAN = (1199, 1509)

# The floor for a series the English crown did not issue, and therefore the
# one series here the crown's own reigns may not bound:
# `etl.itemtypes.NON_CROWN_SERIES`. The number is the book's own, printed on
# its own title page as "A.D. 1198-1304." and read off it by
# `etl.aalt.parse_papal.title_range`, which `etl/tests/test_parse_papal.py`
# already asserts; Innocent III was elected on 8 January 1198.
# `etl/tests/test_the_year_before_the_corpus_starts.py` ties the two together
# so neither can move alone. Only the floor is lifted: the ceiling stays the
# last reign the corpus names, because a papal letter after Henry VII is as
# far outside this corpus as a patent roll would be.
NON_CROWN_FLOOR = 1198


def _outside_the_reigns(conn) -> str:
    """SQL for a year no reign in this corpus reaches.

    A date outside the span of the kings the corpus covers is not a date the
    corpus can carry, whatever else is true of it. 113 entries were dated
    1001, 1019 and 1025, every one where the margin printed "November 3" and
    no year at all: the day and month were read correctly and the year was
    supplied from nothing. That is a fabrication, not an uncertainty, and the
    `uncertain` flag cannot express it, because it means the DAY is doubtful,
    not that an inquisition might predate the Norman conquest.

    The span is MEASURED from the monarchs table (John 1199 to Henry VII
    1509), not typed. Typed, it was wrong within the hour: 1510 looked like a
    safe upper bound and let 1510-02-18 through, a full year after the last
    king in the corpus died.

    WHOSE REIGNS BOUND WHOSE RECORDS. Measured that way, the floor deleted the
    evidence that would have moved it. The Calendar of Entries in the Papal
    Registers opens with Innocent III in 1198, a year before John's accession
    and eighteen before the earliest reign this corpus enumerates, and 126
    entries of that volume were withdrawn here as fabrications. They are not:
    112 of the 126 hold a Roman-calendar day in `raw_date_text` that
    recomputes exactly, against 0 of the 558 undated papal entries whose year
    falls INSIDE the reigns -- same series, same parser, same columns, and the
    year is the only variable between the two groups. `etl.itemtypes` already
    holds the distinction this needed: a papal letter "falls inside a reign
    without being an act of it", so the crown's reigns are context for it and
    not its bounds. That list, `NON_CROWN_SERIES`, is what decides which rows
    get `NON_CROWN_FLOOR` instead of the reign floor -- not a second list
    kept here, because two lists of the same fact is how a person page came to
    disagree with a search for the same person.

    A corpus with no `roll_types` table (several minimal fixtures) degrades to
    the reign floor for every row. That is the conservative direction: it
    withdraws more, never less.
    """
    lo, hi = _FALLBACK_SPAN
    try:
        row = conn.execute(
            "SELECT CAST(substr(MIN(reign_start), 1, 4) AS INT),"
            "       CAST(substr(MAX(reign_end), 1, 4) AS INT) FROM monarchs"
        ).fetchone()
        if row and row[0] and row[1]:
            lo, hi = row[0], row[1]
    except sqlite3.Error:
        pass
    floor = str(lo)
    if lo > NON_CROWN_FLOOR and table_exists(conn, "roll_types"):
        from etl.itemtypes import NON_CROWN_SERIES
        codes = ", ".join(f"'{c}'" for c in sorted(NON_CROWN_SERIES))
        floor = (f"(CASE WHEN roll_type_id IN (SELECT id FROM roll_types"
                 f" WHERE code IN ({codes})) THEN {NON_CROWN_FLOOR}"
                 f" ELSE {lo} END)")
    return (f"CAST(substr(entry_date, 1, 4) AS INT) NOT BETWEEN {floor}"
            f" AND {hi}")


def repair_impossible_dates(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Withdraw dates the calendar cannot hold, keeping the year and month.

    "May 0" is what the scanner made of a day it could not read, and the
    parsers wrote it out as 1273-05-00. The parsers now refuse it, but entries
    parsed before they did are still in the corpus. The honest repair is to
    stop claiming the day rather than guess one: the year and month columns
    survive untouched, so the entry keeps every date it has evidence for."""
    impossible = f"{_IMPOSSIBLE_DAY} OR {_outside_the_reigns(conn)}"
    n = conn.execute(
        f"SELECT COUNT(*) FROM entries WHERE entry_date IS NOT NULL"
        f" AND ({impossible})").fetchone()[0]
    if n:
        conn.execute(
            f"UPDATE entries SET entry_date = NULL, date_confidence = 'uncertain'"
            f" WHERE entry_date IS NOT NULL AND ({impossible})")
        conn.commit()
    if not quiet:
        print(f"withdrew {n} impossible dates", file=sys.stderr)
    return n


def repair_missing_year_month(conn: sqlite3.Connection, quiet: bool = False) -> int:
    """Give a dated entry the year and month of the date it already holds.

    This is the mirror of `repair_impossible_dates`, and neither one guesses:
    that pass withdraws a day the calendar cannot hold and keeps the year, and
    this one restores a year the row lost while keeping the day. Nothing is
    inferred here, because there is nothing left to infer — across the 541,822
    entries that carry both columns, `year` equals the year of `entry_date` and
    `month` its month, with zero exceptions. A row holding one and not the
    other is incomplete, not uncertain, so the confidence is never touched.

    It exists because a parser can drop the columns while keeping the date.
    `etl.aalt.parse_latin` carried `entry_date` through a "Teste ut supra"
    clause and not `year`/`month`, which left 12,033 writs with no year at
    all, 7,757 of them dated `inferred` — invisible to every measure keyed on
    `entries.year`, the gap report and the site's own coverage chart included.
    Counting the rows that kept a year and lost the month, the served corpus
    holds 12,488 of these, 8,185 at a confidence better than uncertain. The
    parser is fixed; a corpus built before it was is not, and rows do not
    repair themselves.
    """
    n = conn.execute(
        "SELECT COUNT(*) FROM entries WHERE entry_date IS NOT NULL"
        " AND (year IS NULL OR month IS NULL)").fetchone()[0]
    if n:
        conn.execute(
            "UPDATE entries SET"
            " year = COALESCE(year, CAST(substr(entry_date, 1, 4) AS INTEGER)),"
            " month = COALESCE(month, CAST(substr(entry_date, 6, 2) AS INTEGER))"
            " WHERE entry_date IS NOT NULL AND (year IS NULL OR month IS NULL)")
        conn.commit()
    if not quiet:
        print(f"restored year/month on {n} dated entries", file=sys.stderr)
    return n


def repair_dates_below_the_reigns(conn: sqlite3.Connection,
                                  quiet: bool = False) -> dict:
    """Give back the day a floor measured from the wrong series took away.

    The third of the date repairs, and the one that only exists because the
    other two ran against a floor that was wrong for one series.
    `repair_impossible_dates` withdrew 126 entries of the Calendar of Entries
    in the Papal Registers as fabrications because they are dated 1198, a year
    before the earliest reign this corpus enumerates. They are the opening
    letters of Innocent III, elected 8 January 1198, and the book prints its
    own span on its own title page: "A.D. 1198-1304." `_outside_the_reigns`
    now knows that, so a rebuild will not take them again — but a withdrawal
    keeps the year and month and DROPS THE DAY, and rows do not repair
    themselves. This gives the day back.

    NOTHING IS GUESSED, and nothing is read from anywhere but the row. The day
    is recomputed from `raw_date_text`, the words the book printed, by
    `etl.aalt.parse_papal.roman_day` — the same arithmetic, in the same
    module, that dated the entry on the next page of the same volume. Where
    the book printed no day ("n.d.", a bracketed month), no date is written
    and the year survives: decision 3, an unreadable reading yields no ISO
    date. Where the numeral does not resolve ("47 Kal. Dec.") the same.
    Measured on the served corpus: 126 examined, 109 restored, 14 with no
    printed day, 0 unreadable, 0 below the floor, 3 a bare Kalends of January.

    THE ROMAN CALENDAR COUNTS BACKWARDS, so a day can land in the year before
    the one the running head printed: "4 Kal. Jan." under a head of 1198 is
    29 December 1197, below the floor this pass exists to defend. None of the
    126 does — measured, all 112 resolve inside 1198 — but a day that did
    would be written here and withdrawn by the guard on the next rebuild, and
    the two passes would fight over it for ever. It is refused and counted in
    its own bucket rather than dropped from a quietly shorter list.

    A BARE KALENDS OF JANUARY IS REFUSED, and it is the one refusal here that
    is about the reading rather than the arithmetic. A Roman form with no
    numeral is ordinary and usually right — 14 of the 112 are bare and 11 are
    kept, because "Kal. May." is the first of May and the parser is right to
    say so. "Kal. Jan." is the exception because of where it lands: 1 January,
    the first day of the year the running head states, which is the earliest
    date any entry under that head can have and therefore the corpus's own
    advertised floor. A numeral the scan lost is indistinguishable from a
    numeral the book never printed, and this is the single most consequential
    place to be wrong about the difference.

    It is not hypothetical. Three of the 112 read "Kal. Jan." and resolve to
    1198-01-01; a THIRD SCAN OF THE SAME VATICAN FOLIO, f.126d, prints
    "16 KaL Jan." — 17 December — for the same act, with the same opening
    words and the same Migne citation (i. 437). Two scans lost the numeral and
    one kept it, so the day was printed and not absent, and 1 January is not
    the date. The corpus's floor is therefore the earliest reading it can
    DEFEND, 1198-04-24, and not the earliest one it can compute. Whether a
    bare "Kal. Jan." is ever genuinely the first of January is an editorial
    question about 130 readings across the series, and it is left open rather
    than settled here.

    `month` is deliberately NOT written. The withdrawal kept it, and measured
    over all 112 resolvable rows the stored month already equals the resolved
    one, 112 of 112 — so writing it would touch a column for no reason and
    make "what did this pass change" harder to answer.
    `repair_missing_year_month` is the single home for that column.

    IT ONLY EVER ADDS. A row that already holds a date is never a candidate,
    whatever its date looks like, because correcting a date is a different
    judgement from restoring one that was withdrawn — and this pass has no
    warrant for the first. It is bounded on both sides as well: above by the
    reign floor (a row inside the reigns was not withdrawn by this rule, and
    measured, 0 of the 558 undated papal rows inside it would resolve anyway)
    and below by `NON_CROWN_FLOOR` (a papal row dated 1001 is the fabrication
    the guard exists for, and stays withdrawn).

    It reports what it EXAMINED and not only what it changed, because this
    project has shipped a check that matched nothing and read as a pass: if
    the selector stops matching, `examined` is 0 and says so, where
    `restored` 0 would read as nothing left to do.

    To undo the whole pass:
        UPDATE entries SET entry_date = NULL, date_confidence = 'uncertain'
         WHERE year < 1199 AND entry_date IS NOT NULL;
    """
    out = {"examined": 0, "restored": 0, "no_printed_day": 0, "unreadable": 0,
           "below_the_floor": 0, "bare_kalends_of_january": 0}
    if not table_exists(conn, "roll_types"):
        if not quiet:
            print("no roll_types table: examined 0 rows", file=sys.stderr)
        return out
    lo = _FALLBACK_SPAN[0]
    try:
        row = conn.execute("SELECT CAST(substr(MIN(reign_start), 1, 4) AS INT)"
                           " FROM monarchs").fetchone()
        if row and row[0]:
            lo = row[0]
    except sqlite3.Error:
        pass
    from etl.itemtypes import NON_CROWN_SERIES
    codes = ", ".join(f"'{c}'" for c in sorted(NON_CROWN_SERIES))
    rows = conn.execute(
        f"SELECT e.id, e.raw_date_text, e.year FROM entries e"
        f" WHERE e.entry_date IS NULL AND e.year IS NOT NULL"
        f"   AND e.year >= {NON_CROWN_FLOOR} AND e.year < {lo}"
        f"   AND e.roll_type_id IN (SELECT id FROM roll_types"
        f"                          WHERE code IN ({codes}))").fetchall()
    # Imported here and not at module scope: `etl.db` is the bottom of this
    # package's import graph — every pass imports it and it imports nothing of
    # ours — and a reader of one volume's Roman margin is a long way up it.
    from etl import jdate
    from etl.aalt.parse_papal import _anchors, roman_day
    from etl.dates import month_number
    fixed = []
    for eid, raw, year in rows:
        out["examined"] += 1
        anchors = [a for a in _anchors(raw or "") if a[2] in ("kal", "non", "id")]
        if not anchors:
            out["no_printed_day"] += 1      # "n.d.", a bracketed month, nothing
            continue
        _s, _e, kind, numeral, month_tok, _raw = anchors[0]
        month = month_number(month_tok) if month_tok else None
        if kind == "kal" and not numeral and month == 1:
            out["bare_kalends_of_january"] += 1   # a lost numeral, f.126d
            continue
        got = roman_day(kind, int(numeral) if numeral else None, month, year)
        if not got:
            out["unreadable"] += 1          # "47 Kal. Dec." is not a day
            continue
        y, m, d = got
        if y < NON_CROWN_FLOOR:
            out["below_the_floor"] += 1     # "4 Kal. Jan." counts into 1197
            continue
        fixed.append((jdate.iso(y, m, d), eid))
        out["restored"] += 1
    if fixed:
        conn.executemany(
            "UPDATE entries SET entry_date = ?, date_confidence = 'inferred'"
            " WHERE id = ? AND entry_date IS NULL", fixed)
        conn.commit()
    if not quiet:
        print(f"examined {out['examined']} undated entries below the reigns:"
              f" restored {out['restored']}, {out['no_printed_day']} print no"
              f" day, {out['unreadable']} unreadable,"
              f" {out['below_the_floor']} resolve below the floor,"
              f" {out['bare_kalends_of_january']} a bare Kalends of January",
              file=sys.stderr)
    return out


def recount_stored_totals(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Re-derive the entry counts stored beside volumes and places.

    These are the numbers the site puts on a button, so when they drift the
    button lies about where it leads: /place/westminster offered 215,759
    entries and the search behind it returned 180,632, and 1,380 of 2,361
    places and 102 of 121 volumes were out by some amount.

    They drifted because the only code that refreshed them lived in
    `etl.build`, the REF path, which an OCR rebuild never runs. That is the
    same way `entry_links` came to be missing from an OCR corpus, so the
    recount lives here now and both paths call it."""
    out = {}
    for table, col in (("volumes", "volume_id"), ("locations", "location_id")):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                            " AND name=?", (table,)).fetchone():
            continue
        moved = conn.execute(
            f"SELECT COUNT(*) FROM {table} t WHERE COALESCE(t.entry_count, -1) <>"
            f" (SELECT COUNT(*) FROM entries e WHERE e.{col} = t.id)").fetchone()[0]
        conn.execute(
            f"UPDATE {table} SET entry_count ="
            f" (SELECT COUNT(*) FROM entries e WHERE e.{col} = {table}.id)")
        out[table] = moved
    # A volume's advertised span is the same kind of stored aggregate as its
    # count, and drifts for the same reason: repair_impossible_dates withdraws
    # a date and nothing recomputes the range that was derived from it. Six
    # volumes were advertising years their own entries no longer supported,
    # one of them "1001 to 1594" over entries running 1202 to 1508, because a
    # single misread numeral had set each end and the repair that withdrew it
    # never came back here.
    # Guarded on the columns, not merely the tables: a fixture corpus carries
    # volumes and entries without a date on either, and a recount is the wrong
    # place to insist on a schema.
    if (table_exists(conn, "volumes")
            and {"date_range_start", "date_range_end"} <= columns(conn, "volumes")
            and "entry_date" in columns(conn, "entries")):
        # Either end, not the start alone: on 2026-09-30 two volumes' ends
        # moved and this counted 0, a report saying less than it did.
        spans = conn.execute(
            "SELECT COUNT(*) FROM volumes v WHERE ("
            " SELECT MIN(e.entry_date) FROM entries e"
            " WHERE e.volume_id = v.id AND e.entry_date IS NOT NULL)"
            " IS NOT v.date_range_start OR ("
            " SELECT MAX(e.entry_date) FROM entries e"
            " WHERE e.volume_id = v.id AND e.entry_date IS NOT NULL)"
            " IS NOT v.date_range_end").fetchone()[0]
        conn.execute(
            "UPDATE volumes SET"
            " date_range_start = (SELECT MIN(e.entry_date) FROM entries e"
            "   WHERE e.volume_id = volumes.id AND e.entry_date IS NOT NULL),"
            " date_range_end = (SELECT MAX(e.entry_date) FROM entries e"
            "   WHERE e.volume_id = volumes.id AND e.entry_date IS NOT NULL)")
        out["volume_spans"] = spans
    # A title's year pair is the same stored aggregate one layer up.
    # `etl.aalt.ingest._apply_title_rule` derives it from MIN/MAX of the
    # volume's non-uncertain entry years, and it goes stale for the reason
    # above with one extra twist: a repair that RESTORES a date drifts it just
    # as a repair that withdraws one does. The 1198 pass restored 109 papal
    # dates and four volumes went on advertising 1199 over entries beginning
    # 1198-04-24, which `scripts/dates_fit_their_volume.py` then reported as
    # 126 entries dated outside their own volume.
    #
    # It is repaired here rather than by re-running the ingest rule over the
    # corpus, because THAT RULE CANNOT BE RE-RUN SAFELY: it would overwrite
    # the seven Iowa titles `etl.printed_spans` corrected from the page PDFs'
    # own metadata and put the machine-read noise back -- Richard II vol. VI
    # would return to "1379-1399" for a book printed "A.D. 1396-1399". So a
    # volume whose book states its own years is skipped, `etl.printed_spans`
    # owns it, and only the year pair is rewritten (`retitle`); the editor's
    # wording is not touched.
    if (table_exists(conn, "volumes")
            and "title" in columns(conn, "volumes")
            and {"year", "date_confidence"} <= columns(conn, "entries")):
        out["volume_titles"] = _retitle_stale_spans(conn)
    conn.commit()
    if not quiet:
        print("recounted: " + ", ".join(f"{k} {v} corrected" for k, v in out.items()),
              file=sys.stderr)
    return out


def _retitle_stale_spans(conn: sqlite3.Connection) -> int:
    """Rewrite the year pair of every title that no longer matches its entries.

    Returns how many moved. Skips the volumes `etl.printed_spans` speaks for,
    and any title `etl.printed_spans.retitle` declines to read two years out
    of. Idempotent: a second call moves nothing."""
    from etl.printed_spans import retitle, spans_by_volume_code
    titles = {code: title for code, title in conn.execute(
        "SELECT volume_code, title FROM volumes WHERE title IS NOT NULL")}
    if not titles:
        return 0
    # THE SAME RULE AS INGEST, not a second copy of it: the trusted years
    # first, and only a volume with no trusted date at all falls back to every
    # date it holds. If those two diverge, a rebuild and a repair would
    # disagree about a volume's own span.
    def grouped(where: str) -> dict:
        return {c: (lo, hi) for c, lo, hi in conn.execute(
            "SELECT v.volume_code, MIN(e.year), MAX(e.year) FROM volumes v"
            " JOIN entries e ON e.volume_id = v.id"
            f" WHERE e.year IS NOT NULL{where} GROUP BY v.volume_code")}
    trusted = grouped(" AND COALESCE(e.date_confidence, '') <> 'uncertain'")
    every = grouped("")
    printed = set(spans_by_volume_code(titles))
    moved = []
    for code, title in titles.items():
        if code in printed:
            continue
        yy = trusted.get(code) or every.get(code)
        if not yy or yy[0] is None:
            continue
        fixed = retitle(title, yy[0], yy[1])
        if fixed != title:
            moved.append((fixed, code))
    conn.executemany("UPDATE volumes SET title = ? WHERE volume_code = ?",
                     moved)
    return len(moved)


def prune_orphans(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Drop rows left pointing at entries that were replaced.

    A reparse replaces entries wholesale; anything keyed to the old ids
    survives as debris. It is not merely wasted space: person entry counts are
    stored, and 2.2 million dead links had John de Sandale's page claiming
    12,519 entries when he has 463."""
    found = orphan_counts(conn)
    for table, col, parent in link_columns(conn):
        if f"{table}.{col}" not in found:
            continue
        dangling = (f"{col} IS NOT NULL AND {col} NOT IN"
                    f" (SELECT id FROM {parent})")
        if table in ENTITY_TABLES:
            conn.execute(f"UPDATE {table} SET {col} = NULL WHERE {dangling}")
        else:
            conn.execute(f"DELETE FROM {table} WHERE {dangling}")
    conn.commit()
    if not quiet and found:
        for table, n in sorted(found.items(), key=lambda kv: -kv[1]):
            verb = ("cleared" if table.split(".")[0] in ENTITY_TABLES
                    else "pruned")
            print(f"  {verb} {n:,} dangling links in {table}", file=sys.stderr)
    return found
