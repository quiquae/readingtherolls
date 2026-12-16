"""'The like' entries resolved to the grant they repeat.

The calendars compress runs of identical grants: one entry in full, then
"The like of/to X" for each further grantee. Split into records, a
like-entry is unreadable alone — its terms live in the BASE entry, the
nearest preceding entry in the printed order that is not itself a like.
This pass resolves every like-entry to that base (entries.like_of_entry_id)
so the site can link both ways. Derived and idempotent; entry text, slugs
and order never change.

Usage: python3 -m etl.likelinks DB
"""
import argparse
import re
import sqlite3
import sys

from etl.db import connect as db_connect

# Leading anaphora: an entry that opens by pointing at the one before it and
# cannot be read alone. "The like of X" is the commonest, but the calendars
# also write "The same to Y", "Licence to the same", "Mandate to the same" and
# "In like manner": all of them leave the reader without the terms, the person
# or both unless the antecedent is at hand.
_LIKE_RE = re.compile(
    r"^\s*[\"'“‘]?(?:"
    r"(?:the|a)\s+like\b"            # The like of/to/in ...
    r"|the\s+same\b"                 # The same to ...
    r"|in\s+like\s+manner\b"        # In like manner ...
    r"|eodem\s+modo\b"               # the Latin equivalent
    r"|[A-Z][a-z]+\s+to\s+the\s+same\b"   # Licence/Mandate to the same
    r")", re.I)


def link_like_entries(conn: sqlite3.Connection, quiet: bool = False) -> int:
    try:
        conn.execute("ALTER TABLE entries ADD COLUMN like_of_entry_id INTEGER")
    except sqlite3.OperationalError:
        pass  # column already present
    conn.execute("UPDATE entries SET like_of_entry_id = NULL"
                 " WHERE like_of_entry_id IS NOT NULL")
    updates = []
    base = last_vol = None
    for eid, vol, text in conn.execute(
            "SELECT id, volume_id, entry_text FROM entries"
            " ORDER BY volume_id, entry_order, id"):
        if vol != last_vol:
            base, last_vol = None, vol   # a run never crosses a volume
        if _LIKE_RE.match(text or ""):
            if base is not None:
                updates.append((base, eid))
        else:
            base = eid
    conn.executemany(
        "UPDATE entries SET like_of_entry_id = ? WHERE id = ?", updates)
    # THE COLUMN THIS MODULE ADDS NEEDS THE INDEX THIS MODULE ADDS.
    #
    # `like_of_entry_id` is created by the ALTER above rather than declared in
    # db/schema_sqlite.sql, and every index in that file is declared beside
    # its column -- so this one had nowhere to be born and was never written.
    # The entry page reads it on every view:
    #
    #     SELECT slug, entry_date FROM entries
    #      WHERE like_of_entry_id = ? ORDER BY entry_order
    #
    # Unindexed that is `SCAN entries` plus a temp B-tree: 505 ms across
    # 584,660 rows, measured on the served corpus, TO RETURN NOTHING. Only
    # 43,168 entries (7.4%) carry a base at all, so nineteen views in twenty
    # paid half a second to be told there was nothing to show.
    #
    # It was 357 ms of the entry page's 403 ms of SQL - 89% - and entry pages
    # are 61% of the sitemap. Over a full crawl of 584,660 of them that is
    # 58 origin-hours of table scanning, on a laptop whose crawl rate Google
    # had already throttled for being slow
    # (docs/SEO-AEO-AUDIT-2026-09-13.md §2.1). One index: 505 ms -> 0.05 ms,
    # page SQL 403 ms -> 59 ms, built in 1.2 s.
    #
    # Composite on (like_of_entry_id, entry_order) so the ORDER BY is read
    # off the index too and the temp B-tree goes with the scan. NOT partial:
    # `= ?` does imply IS NOT NULL, but SQLite's planner does not always draw
    # that inference, and an index it declines to use is worse than a slightly
    # larger one it does.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entries_like_of"
                 " ON entries(like_of_entry_id, entry_order)")
    conn.commit()
    if not quiet:
        print(f"link_like_entries: {len(updates)} 'the like' entries resolved"
              f" to their base grant", file=sys.stderr)
    return len(updates)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.likelinks", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    link_like_entries(conn, quiet=args.quiet)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
