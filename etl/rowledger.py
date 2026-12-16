"""What a chain of companions wrote, recorded row by row, and put back.

WHY. On 2026-12-15 the lost pages' companions (`etl.enrich
--only-unsegmented`, `etl.people --link-entries`, `etl.federate
--only-unattested`, `etl.themes`, `etl.placelink --only-entries`,
`etl.likelinks`, `etl.identity`, `etl.urlmap`, `etl.precompute --only ...`,
`recount_stored_totals`, `stamp_corpus`), rehearsed on a clone holding the 63
acts `etl.lostpages --apply` adds, wrote into 16 tables: links and items of
the 63, 36 persons minted for their names, the counts of 128 held persons and
7 places raised, 2 stored likes given a new base, stamps. After them
`etl.lostpages --revert` refused all 63, rightly: their rows held cells it had
not written and five tables pointed at them. And no companion records what it
wrote, so the chain had no way back but the recovery clone, which would take
every later write with it (docs/review/2026-12-15-the-lost-pages-companions.md
§7).

WHAT. `record` compares the file before the companions with the file after,
every ordinary table (never a virtual table or its shadow tables), and writes
every row added, removed or changed as a ledger row: a rowid table by rowid,
a WITHOUT ROWID table and a table rebuilt by DELETE and INSERT
(`url_redirects`, `name_groups`: `CONTENT`) by the whole row. `revert` puts
back what still holds as recorded: a changed cell still holding its after
value takes its before value, an added row still holding every recorded value
is deleted, a removed row nothing has put back is inserted again; anything
moved since is left and named, never written over (a later pass's work). An
external-content FTS5 table over a table the ledger touches, which no trigger
keeps (`items_fts` over `entry_items`, written by `etl.enrich` itself), is
given the FTS `delete` and insert its rows need.

    python3 -m etl.rowledger record BEFORE AFTER --out CSV
    python3 -m etl.rowledger revert DB --ledger CSV

For the lost pages: clone the served file right after `etl.lostpages --apply`
(the 63 in, nothing else), run the companions, `record` the clone against the
served file. The revert is then `etl.lostpages <db> --revert --companions
<this ledger>`: this ledger's revert (the 63's own cells among it) and the
insert's in ONE transaction, which commits only if the insert's revert deletes
every row it added and this one leaves nothing but what the rest of the order
works out again (a stamp a later write holds, the facet counts, the stored
totals); then `etl.precompute --only facets`, `recount_stored_totals` and
`stamp_corpus`, and every table compared with the recovery clone. Never this
ledger's revert alone first: a row a later pass wrote is then left by the
insert's revert after this one has put back its companions' rows, an entry
with no identity, items, persons or themes (the review of 2026-12-15, its
finding 2).
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import re
import sqlite3
import sys

from .db import connect

FIELDS = ["table", "key", "change", "column", "old", "new", "status"]
# Rebuilt by DELETE and INSERT on every run: every rowid moves, so a row is
# its content (`etl.urlmap`).
CONTENT = frozenset({"url_redirects", "name_groups"})


class RowLedgerError(Exception):
    pass


def _enc(v):
    if isinstance(v, bytes):
        return {"$blob": base64.b64encode(v).decode("ascii")}
    return v


def _dec(v):
    if isinstance(v, dict) and set(v) == {"$blob"}:
        return base64.b64decode(v["$blob"])
    return v


def _dump(v) -> str:
    return json.dumps(_enc(v), ensure_ascii=False)


def _load(s: str):
    return _dec(json.loads(s))


def _dump_row(cols, row) -> str:
    return json.dumps({c: _enc(v) for c, v in zip(cols, row)},
                      ensure_ascii=False)


def _load_row(s: str) -> dict:
    return {c: _dec(v) for c, v in json.loads(s).items()}


def _tables(conn) -> dict:
    """Ordinary tables -> (columns, has rowid). Never a virtual table, its
    shadow tables (`items_fts_data` ...) or SQLite's own."""
    rows = conn.execute("SELECT name, sql FROM sqlite_master"
                        " WHERE type = 'table'").fetchall()
    virt = [n for n, s in rows if (s or "").upper().startswith("CREATE VIRTUAL")]
    out = {}
    for name, sql in rows:
        if (not sql or name.startswith("sqlite_") or name in virt
                or any(name.startswith(v + "_") for v in virt)):
            continue
        cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{name}")')]
        out[name] = (cols, "WITHOUT ROWID" not in sql.upper())
    return out


def read(path: str) -> list:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save(rows: list, path: str, replace: bool = True) -> str:
    """Write a ledger's rows back, statuses and all (a revert asked not to
    commit leaves its caller to save them). `replace=False` leaves them in
    the returned temporary file, for the caller to rename after its commit."""
    return _save(rows, path, replace)


def _save(rows: list, path: str, replace: bool = True) -> str:
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    if replace:
        os.replace(tmp, path)
    return tmp


def _stream(conn, t, cols, rowid):
    q = ", ".join(f'"{c}"' for c in cols)
    if rowid:
        return conn.execute(f'SELECT rowid, {q} FROM "{t}" ORDER BY rowid')
    return conn.execute(f'SELECT NULL, {q} FROM "{t}"')


def record(before: str, after: str, out: str,
           content: frozenset = CONTENT) -> dict:
    """Every row the AFTER file adds, removes or changes against BEFORE, as
    ledger rows in `out` (which must not exist: a ledger is a record of one
    chain, and writing over one loses the only way back)."""
    if os.path.exists(out):
        raise RowLedgerError(f"{out} exists: a ledger is never written over")
    a = connect(before, readonly=True)
    b = connect(after, readonly=True)
    a.row_factory = b.row_factory = None     # rows compared as tuples
    ta, tb = _tables(a), _tables(b)
    if set(ta) != set(tb):
        raise RowLedgerError(
            f"the two files hold other tables: {sorted(set(ta) ^ set(tb))}")
    rows, n = [], {"added": 0, "removed": 0, "changed": 0}
    for t in sorted(tb):
        cols, rowid = tb[t]
        if ta[t][0] != cols:
            raise RowLedgerError(f"{t}: its columns moved")
        if not rowid or t in content:
            from collections import Counter
            ra = Counter(r[1:] for r in _stream(a, t, cols, False))
            rb = Counter(r[1:] for r in _stream(b, t, cols, False))
            for change, diff in (("removed", ra - rb), ("added", rb - ra)):
                for r in sorted(diff.elements(), key=repr):
                    val = _dump_row(cols, r)
                    rows.append({"table": t, "key": "", "change": change,
                                 "column": "", "status": "acted",
                                 "old": val if change == "removed" else "",
                                 "new": val if change == "added" else ""})
                    n[change] += 1
            continue
        sa, sb = _stream(a, t, cols, True), _stream(b, t, cols, True)
        ra, rb = next(sa, None), next(sb, None)
        while ra is not None or rb is not None:
            if rb is None or (ra is not None and ra[0] < rb[0]):
                rows.append({"table": t, "key": str(ra[0]), "change": "removed",
                             "column": "", "old": _dump_row(cols, ra[1:]),
                             "new": "", "status": "acted"})
                n["removed"] += 1
                ra = next(sa, None)
            elif ra is None or rb[0] < ra[0]:
                rows.append({"table": t, "key": str(rb[0]), "change": "added",
                             "column": "", "old": "",
                             "new": _dump_row(cols, rb[1:]), "status": "acted"})
                n["added"] += 1
                rb = next(sb, None)
            else:
                if ra != rb:
                    for c, x, y in zip(cols, ra[1:], rb[1:]):
                        if x != y or type(x) is not type(y):
                            rows.append({"table": t, "key": str(ra[0]),
                                         "change": "changed", "column": c,
                                         "old": _dump(x), "new": _dump(y),
                                         "status": "acted"})
                            n["changed"] += 1
                ra, rb = next(sa, None), next(sb, None)
    a.close()
    b.close()
    _save(rows, out)
    return n


def _fts_over(conn) -> dict:
    """content table -> [(fts table, content_rowid, [columns])] for every
    external-content FTS5 table no trigger on its content table keeps."""
    out = {}
    trig = conn.execute("SELECT tbl_name, sql FROM sqlite_master"
                        " WHERE type = 'trigger'").fetchall()
    for name, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE"
                                  " type = 'table' AND sql LIKE"
                                  " 'CREATE VIRTUAL TABLE%fts5%'"):
        m = re.search(r"content\s*=\s*'([^']+)'", sql)
        if not m:
            continue
        table = m.group(1)
        if any(t == table and name in (s or "") for t, s in trig):
            continue                       # a trigger keeps it
        rid = re.search(r"content_rowid\s*=\s*'([^']+)'", sql)
        body = sql[sql.index("(") + 1:sql.rindex(")")]
        cols = [p.strip().split()[0] for p in body.split(",")
                if "=" not in p and p.strip()]
        out.setdefault(table, []).append(
            (name, rid.group(1) if rid else "rowid", cols))
    return out


def _fts(conn, fts, table, row: dict, op: str) -> None:
    for name, rid, cols in fts.get(table, ()):
        vals = [row[c] for c in cols]
        if op == "delete":
            conn.execute(f'INSERT INTO "{name}" ("{name}", rowid, '
                         + ", ".join(f'"{c}"' for c in cols)
                         + f") VALUES ('delete', ?, {', '.join('?' * len(cols))})",
                         [row[rid], *vals])
        else:
            conn.execute(f'INSERT INTO "{name}" (rowid, '
                         + ", ".join(f'"{c}"' for c in cols)
                         + f") VALUES (?, {', '.join('?' * len(cols))})",
                         [row[rid], *vals])


def _where(row: dict):
    return (" AND ".join(f'"{c}" IS ?' for c in row), list(row.values()))


def revert(conn, path: str, commit: bool = True) -> dict:
    """Put back every row of the ledger the corpus still holds as recorded;
    leave and name the rest. Changed cells first, then added rows deleted,
    then removed rows inserted (a key written by INSERT OR REPLACE comes back
    as a removed row and an added one: the added goes first). One
    transaction; the ledger marks what it put back.

    `commit=False` leaves the transaction open and the ledger unsaved, and
    returns its rows (`rows`, statuses marked), the ledger rows it left
    (`left_rows`, beside `left`) and the added rows it found already gone
    (`gone_rows`: a stamp a trigger withdrew, or a row a later pass
    replaced, which this revert cannot tell apart): a caller reverting an
    insert with its companions (`etl.lostpages --revert --companions`)
    judges them, commits both or neither, then saves both ledgers. An
    exception still rolls back."""
    if not os.path.exists(path):
        raise RowLedgerError(f"{path}: no ledger")
    rows = read(path)
    tables = _tables(conn)
    fts = _fts_over(conn)
    restored, gone, left, left_rows, gone_rows = 0, 0, [], [], []
    order = {"changed": 0, "added": 1, "removed": 2}
    try:
        # one transaction, opened here: a removed row is put back inside a
        # savepoint of its own, and a savepoint opened outside a transaction
        # would begin one that its release commits
        if not conn.in_transaction:
            conn.execute("BEGIN")
        for r in sorted(rows, key=lambda r: order[r["change"]]):
            if r["status"] != "acted":
                continue
            t = r["table"]
            if t not in tables:
                left.append((t, r["key"], "the table is gone"))
                left_rows.append(r)
                continue
            cols, _ = tables[t]
            if r["change"] == "changed":
                c = r["column"]
                got = conn.execute(f'SELECT "{c}" FROM "{t}" WHERE rowid = ?',
                                   (int(r["key"]),)).fetchone()
                new = _load(r["new"])
                if got is None or got[0] != new or type(got[0]) is not type(new):
                    left.append((t, r["key"], f"{c} moved since"))
                    left_rows.append(r)
                    continue
                conn.execute(f'UPDATE "{t}" SET "{c}" = ? WHERE rowid = ?',
                             (_load(r["old"]), int(r["key"])))
            elif r["change"] == "added":
                want = _load_row(r["new"])
                cond, args = _where(want)
                if r["key"]:
                    cond, args = cond + " AND rowid = ?", args + [int(r["key"])]
                hit = conn.execute(f'SELECT rowid FROM "{t}" WHERE {cond}'
                                   " LIMIT 1", args).fetchone() if tables[t][1] \
                    else conn.execute(f'SELECT 1 FROM "{t}" WHERE {cond}'
                                      " LIMIT 1", args).fetchone()
                if hit is None:
                    # held at its rowid with other values: a later pass's
                    # row, left and named. Held nowhere: already gone (a
                    # trigger withdrew a stamp the chain wrote when this
                    # revert put back a cell its trigger watches), and the
                    # revert's end is reached without it
                    if r["key"] and conn.execute(
                            f'SELECT 1 FROM "{t}" WHERE rowid = ?',
                            (int(r["key"]),)).fetchone():
                        left.append((t, r["key"], "the row moved since"))
                        left_rows.append(r)
                    else:
                        r["status"] = "reverted"
                        gone += 1
                        gone_rows.append(r)
                    continue
                _fts(conn, fts, t, want, "delete")
                if tables[t][1]:
                    conn.execute(f'DELETE FROM "{t}" WHERE rowid = ?', (hit[0],))
                else:
                    conn.execute(f'DELETE FROM "{t}" WHERE {cond}', args)
            else:
                old = _load_row(r["old"])
                if r["key"] and conn.execute(
                        f'SELECT 1 FROM "{t}" WHERE rowid = ?',
                        (int(r["key"]),)).fetchone():
                    left.append((t, r["key"], "its rowid is held again"))
                    left_rows.append(r)
                    continue
                names = list(old)
                conn.execute("SAVEPOINT rowledger_row")
                try:
                    if r["key"]:
                        conn.execute(
                            f'INSERT INTO "{t}" (rowid, '
                            + ", ".join(f'"{c}"' for c in names)
                            + f") VALUES (?, {', '.join('?' * len(names))})",
                            [int(r["key"]), *old.values()])
                    else:
                        conn.execute(
                            f'INSERT INTO "{t}" ('
                            + ", ".join(f'"{c}"' for c in names)
                            + f") VALUES ({', '.join('?' * len(names))})",
                            list(old.values()))
                    _fts(conn, fts, t, old, "insert")
                except sqlite3.IntegrityError as e:
                    # a later write holds this row's key again: the stamp
                    # every served write ends with (`meta.key`), a redirect
                    # or a name group a rebuild wrote. The later row stands,
                    # left and named, and the rest of the ledger goes on
                    conn.execute("ROLLBACK TO rowledger_row")
                    conn.execute("RELEASE rowledger_row")
                    left.append((t, r["key"], f"its key is held again ({e})"))
                    left_rows.append(r)
                    continue
                conn.execute("RELEASE rowledger_row")
            r["status"] = "reverted"
            restored += 1
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    if commit and (restored or gone):
        _save(rows, path)
    return {"restored": restored, "gone": gone, "left": left,
            "left_rows": left_rows, "gone_rows": gone_rows, "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.rowledger", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record", help="compare BEFORE with AFTER, write the ledger")
    r.add_argument("before")
    r.add_argument("after")
    r.add_argument("--out", required=True)
    v = sub.add_parser("revert", help="put back what the ledger records")
    v.add_argument("db")
    v.add_argument("--ledger", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "record":
            n = record(args.before, args.after, args.out)
            print(f"recorded {n['added']} rows added, {n['removed']} removed,"
                  f" {n['changed']} cells changed in {args.out}", file=sys.stderr)
            return 0
        conn = connect(args.db)
        conn.row_factory = None
        try:
            got = revert(conn, args.ledger)
        finally:
            conn.close()
    except RowLedgerError as e:
        print(f"{e}. Nothing written.", file=sys.stderr)
        return 2
    print(f"put back {got['restored']}; {got['gone']} added rows already"
          f" gone; left {len(got['left'])}", file=sys.stderr)
    for t, k, why in got["left"][:20]:
        print(f"  left {t} {k}: {why}", file=sys.stderr)
    return 0 if not got["left"] else 1


if __name__ == "__main__":
    sys.exit(main())
