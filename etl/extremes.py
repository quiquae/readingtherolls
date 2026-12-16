"""What in this corpus is absurd? Asked without being told where to look.

WHY THIS EXISTS

The owner found an "entry" dated 21 January 1199 that was the printed book's
TITLE PAGE, 35,648 characters of it, and asked: "why didn't you catch that
before?"

The honest answer is structural, and it is worth writing down because it
explains a whole class of misses. Everything that guards this project guards
something SOMEBODY ALREADY SUSPECTED:

    etl/verify.py        invariants someone thought to assert
    scripts/complaints.py  complaints the owner actually made
    etl/countyaudit.py   } five audits, five known worries: counties, links,
    etl/linkaudit.py     } locations, places, types
    etl/locaudit.py      }
    etl/placeaudit.py    }
    etl/typeaudit.py     }
    etl/tests/           behaviours someone wrote down

Nothing went looking for trouble it had not been told about. So an entry of
1,058,747 characters passed 1,659 tests, every audit and every check, because
no rule was about SIZE. It was individually valid: it had a volume, a reign, a
date within that reign, a real source URL. It was merely grotesque.

WHAT THIS DOES INSTEAD

It asks every column in the corpus the same question, without knowing what any
of them mean: how far past the ordinary does this column's worst value sit?

    ratio = max / 99th percentile

A column whose largest value is a little past its 99th percentile has a long
tail, which is what real data looks like. A column whose largest value is
HUNDREDS of times its 99th percentile is not a tail, it is a different kind of
object that got into the same column. Measured over all 198 columns of the
served corpus, the ten past 50x:

     784x  word_vocab.freq             p99     811  max   636,161
     682x  location_variants.frequency p99     311  max   212,051
     423x  entry_items.char_start      p99   2,487  max 1,052,357
     340x  entries.entry_text          p99   3,110  max 1,058,747
     291x  entries.n_items             p99       3  max       873
     215x  offices.holder_count        p99      36  max     7,733
     210x  entry_items.char_end        p99   5,042  max 1,058,747
     180x  entry_items.item_text       p99   2,866  max   516,665
     154x  locations.entry_count       p99   1,190  max   182,929
     105x  person_variants.frequency   p99      47  max     4,922

An entry 340 times longer than the 99th percentile entry is a book, not a
writ, and the sweep names it without being asked: the worst is
`papal-ia_calendarentries00blisgoog-00002`. No knowledge of medieval records
is needed to say so, which is the whole point. This check could have been
written before anyone knew what a close roll was, and it would have caught
the thing eleven purpose-built guards missed.

SOME EXTREMES ARE CORRECT, AND THAT IS NOT A FLAW HERE. `word_vocab.freq` is
Zipf-distributed, so its top word SHOULD tower; `locations.entry_count` peaks
at Westminster, which really does hold a third of the corpus; `clerk` really
is held by 7,733 people. This does not know which is which and must not
pretend to. It ranks, and a person reads.

    python3 -m etl.extremes --db data/rolls.db
    python3 -m etl.extremes --db data/rolls.db --top 5
"""
from __future__ import annotations

import argparse
import sys

from etl.db import connect as db_connect

# Columns whose extremes say nothing: identifiers and foreign keys, where the
# largest value is just the newest row.
SKIP_SUFFIX = ("_id", "id", "_hash", "_order")
# Below this many rows a "99th percentile" is one or two values and the ratio
# is noise.
MIN_ROWS = 500
# Where this corpus's own ratios stop being a tail. Asked of all 198 columns,
# the ranking runs 784, 682, 423, 340, 291, 215, 210, 180, 154, 105, then
# drops to 49, 44, 40, 36, 26, 17. The one real gap is 105 -> 49, so the line
# sits in it. Set from the data, not rounded to taste, and it is this number
# to revisit rather than the code. Ten findings is a list a person will read;
# a sweep that cried wolf would be switched off, and a switched-off check
# guards nothing.
ABSURD = 50


def _columns(conn):
    """Every (table, column, is_text) worth asking about, from the schema.

    Read off the schema rather than listed, because a listed set is a set
    somebody had to think of, which is the failure this file exists to fix.
    A new column is swept the day it appears."""
    out = []
    for (table,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
        " AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '%_fts%'").fetchall():
        n = conn.execute(f"SELECT COUNT(*) FROM \"{table}\"").fetchone()[0]
        if n < MIN_ROWS:
            continue
        for row in conn.execute(f"PRAGMA table_info(\"{table}\")"):
            col, decl = row[1], (row[2] or "").upper()
            if col.lower().endswith(SKIP_SUFFIX):
                continue
            if "INT" in decl or "REAL" in decl or "NUM" in decl:
                out.append((table, col, False))
            elif "CHAR" in decl or "TEXT" in decl or "CLOB" in decl:
                out.append((table, col, True))
    return out


def _shape(conn, table: str, col: str, is_text: bool) -> dict | None:
    """count, median, 99th percentile and max for one column, or None.

    The measured value is LENGTH() for text and the number itself otherwise,
    so "how big is this" means the same thing for a writ and a count."""
    expr = f'LENGTH("{col}")' if is_text else f'"{col}"'
    n = conn.execute(
        f'SELECT COUNT(*) FROM "{table}" WHERE "{col}" IS NOT NULL'
    ).fetchone()[0]
    if n < MIN_ROWS:
        return None
    def at(frac):
        off = min(n - 1, max(0, int(n * frac)))
        return conn.execute(
            f'SELECT {expr} FROM "{table}" WHERE "{col}" IS NOT NULL'
            f' ORDER BY {expr} LIMIT 1 OFFSET {off}').fetchone()[0]
    med, p99, mx = at(0.50), at(0.99), at(1.0)
    if not p99 or p99 <= 0 or mx is None:
        return None
    return {"table": table, "column": col, "n": n, "median": med,
            "p99": p99, "max": mx, "ratio": mx / p99}


def sweep(conn, min_rows: int = MIN_ROWS) -> list:
    """Every column, ranked by how far its worst value sits past the ordinary."""
    out = []
    for table, col, is_text in _columns(conn):
        try:
            s = _shape(conn, table, col, is_text)
        except Exception:
            continue                      # a column SQLite cannot order is not
        if s:                             # a column with an extreme
            out.append(s)
    return sorted(out, key=lambda s: -s["ratio"])


def worst_example(conn, s: dict) -> str:
    """The row behind an extreme, so a person can judge it in one glance."""
    expr = f'LENGTH("{s["column"]}")'
    try:
        row = conn.execute(
            f'SELECT * FROM "{s["table"]}" ORDER BY {expr} DESC LIMIT 1'
        ).fetchone()
        for key in ("slug", "volume_code", "canonical_name", "name"):
            if key in row.keys() and row[key]:
                return str(row[key])
    except Exception:
        pass
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="extremes", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", required=True)
    ap.add_argument("--top", type=int, default=12)
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    found = sweep(conn)
    print(f"{len(found)} columns asked, ranked by max / 99th percentile\n")
    print(f"  {'ratio':>7}  {'median':>9} {'p99':>9} {'max':>11}  column")
    for s in found[:args.top]:
        mark = "  <-- absurd" if s["ratio"] >= ABSURD else ""
        print(f"  {s['ratio']:>7.0f}x {s['median']:>9,} {s['p99']:>9,}"
              f" {s['max']:>11,}  {s['table']}.{s['column']}{mark}")
        if s["ratio"] >= ABSURD:
            eg = worst_example(conn, s)
            if eg:
                print(f"  {'':>7}   worst: {eg}")

    absurd = [s for s in found if s["ratio"] >= ABSURD]
    print(f"\n{len(absurd)} column(s) past {ABSURD}x, which is where this"
          f" corpus's own ratios stop being a tail")
    return 1 if absurd else 0


if __name__ == "__main__":
    sys.exit(main())
