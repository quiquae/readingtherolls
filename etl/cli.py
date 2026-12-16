"""One reader for `python3 -m etl.<pass> [db] [--flags]`, and the accident it
exists to prevent.

WHAT HAPPENED ON 21 SEPTEMBER 2026

Sixteen passes in this package read their database like this:

    db = next((a for a in argv if not a.startswith("--")),
              "data/rolls_current.db")

`data/rolls_current.db` is a symlink to the corpus the public site serves.
The generator skips anything beginning with `--`, so `--help` is not an
argument, so there is "no argument", so the default is used -- and the pass
RUNS, against production, WRITING.

That is not hypothetical. `python3 -m etl.taxonomy --help` was typed to read
the module's usage. It rebuilt the live taxonomy from 6,115 nodes to 131 and
its closure from 6,304 rows to 320. /tag/murage and /tag/ireland were 404
within the second. It printed a summary and exited 0. Recovering it took
`etl.indexheads --apply` and `etl.foldheads`.

A guard was added to that one module the same day. Fifteen others still had
the same three lines, and the same `--help`.

WHAT THIS DOES ABOUT IT

`db_from_argv` asks for help FIRST. A help flag prints the usage the caller
passed and exits 0, having opened nothing. Only then does it resolve an
argument, and a pass may declare `required=True` to refuse a default
entirely -- which is what a pass that writes should do.

    def main(argv):
        db = db_from_argv(argv, USAGE, default=DEFAULT_DB)
        ...

Nothing else changes: the same first-non-flag argument, the same default,
the same behaviour for every call that was already correct.
"""
from __future__ import annotations

import sys


# Every spelling somebody reaches for when they want to know what a module
# does. `help` without dashes is in here because that is what a person types
# who has just been told the module takes a positional argument.
HELP_FLAGS = frozenset({"-h", "--help", "-help", "help", "--usage", "-?",
                        "/?", "--h"})

# The symlink to whatever the public site is serving. Named here so a reader
# of this file can see what the accident cost, and so a test can look for it.
SERVED = "data/rolls_current.db"


def wants_help(argv) -> bool:
    return any(str(a).strip().lower() in HELP_FLAGS for a in (argv or ()))


def db_from_argv(argv, usage: str = "", default: str | None = SERVED,
                 required: bool = False, skip_digits: bool = False) -> str:
    """The database a positional-argument pass should open.

    Asks for help before anything else, so a help flag can never be read as
    "no argument was given, use the served corpus". `required=True` refuses
    to supply any default: correct for every pass that writes.

    `skip_digits` for a pass whose own flags take a number -- `--top 25`
    leaves a bare `25` in argv, and etl.namefold used to carry its own copy
    of this loop to step over it. One reader with a parameter beats two
    readers, because the second is where the help check goes missing.
    """
    argv = list(argv or ())
    if wants_help(argv):
        print(usage.strip() if usage else
              "usage: this pass takes the corpus database as its first"
              " argument.", file=sys.stdout)
        raise SystemExit(0)
    for a in argv:
        s = str(a)
        if s.startswith("-"):
            continue
        if skip_digits and s.isdigit():
            continue
        return s
    if required or default is None:
        print(usage.strip() if usage else
              "The database is REQUIRED and there is deliberately no default:"
              " this pass WRITES, and the old default was a symlink to the"
              " SERVED corpus.", file=sys.stderr)
        raise SystemExit(2)
    return default


def without_flag_values(argv, flags) -> list:
    """`argv` with each flag's VALUE dropped, for `db_from_argv` to read.

    A HELP FLAG IS NEVER DROPPED, whatever position it lands in. The first
    version of this stripped `--help` when it followed a flag, so
    `python3 -m etl.reflines --cache --help` stopped asking for help first
    and `db_from_argv` fell through to `default=SERVED` -- the 21 September
    accident's own mechanism, re-opened by the helper written to close its
    twin, inside the module whose whole docstring is that incident.

    THE SECOND SHAPE OF THE SAME ACCIDENT. `db_from_argv` takes the first
    bare word as the database, and a pass that grew its own `--cache DIR`
    handed it the directory: `python3 -m etl.reflines --cache data/x
    corpus.db` opened `data/x`. It is the twin of the `--help` incident this
    module was written for -- an argument scan that does not know what the
    words around it mean -- and it was found in a second pass after the
    first had been fixed in place, which is why it lives here and not beside
    either of them.

        db = db_from_argv(without_flag_values(argv, FLAGS), usage=USAGE,
                          required=True)
    """
    flags = tuple(flags)
    return [a for i, a in enumerate(argv)
            if not (i and argv[i - 1] in flags) or wants_help([a])]


def slugs_from(path: str) -> list:
    """The entries a ledger names, for a companion to read only them.

    WHY. On 2026-12-15 `etl.people --link-volumes`, run on a clone holding
    the 63 acts `etl.lostpages --apply` adds to two served volumes, linked
    all 8,279 entries of those volumes: 335 of its 505 links were to served
    entries the whole people layer had judged otherwise. A companion of an
    insert into a served volume must be told which rows are new, and the
    insert's own row ledger (`data/aalt/lost_page_rows.csv`) says so.

    A CSV with a `slug` column; where it has a `status` column too, only its
    `acted` rows (a reverted or withdrawn row is no row the corpus holds).
    Each slug once, in the file's order. A file with no `slug` column, or
    naming no row, is refused: a companion told to read nothing would report
    success and do nothing."""
    import csv
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = csv.DictReader(f)
        if "slug" not in (rows.fieldnames or ()):
            raise ValueError(f"{path} has no slug column")
        has_status = "status" in rows.fieldnames
        out = [r["slug"].strip() for r in rows
               if (r["slug"] or "").strip()
               and (not has_status or (r["status"] or "").strip() == "acted")]
    out = list(dict.fromkeys(out))
    if not out:
        raise ValueError(f"{path} names no entry")
    return out


def entry_ids_for(conn, slugs) -> list:
    """The ids of `slugs`, in their order. A slug the corpus does not hold
    is refused by name, before anything is read or written."""
    slugs = list(slugs)
    got = {}
    for i in range(0, len(slugs), 500):
        part = slugs[i:i + 500]
        got.update({s: e for e, s in conn.execute(
            "SELECT id, slug FROM entries WHERE slug IN"
            f" ({','.join('?' * len(part))})", part)})
    missing = [s for s in slugs if s not in got]
    if missing:
        raise ValueError(f"{len(missing)} slug(s) the corpus does not hold:"
                         f" {', '.join(missing[:5])}")
    return [got[s] for s in slugs]
