#!/usr/bin/env python3
"""Write each volume's measured language into the corpus.

`scripts/volume_language.py` measures the language and is deliberately
read-only on the corpus; its answer lives in `data/aalt/volume_language.csv`,
committed, with `etl/tests/test_a_latin_volume_is_never_re_ocrd.py` guarding
it. That answer had exactly one consumer -- the nightly re-OCR, deciding
which volumes to skip -- and no reader could see it.

WHY A READER NEEDS IT

The home page promises "the editors' English summaries of the rolls".
`/county/middlesex` opens on "Rex Fulkoni de Brewte, salutem...". Both
statements are true: 21 volumes are the Latin originals rather than the
Victorian English calendars, and 2 more are mixed. That is 75,330 entries
of 584,660 -- 12.9% -- and **neither `volumes` nor `entries` recorded a
language at all**, so nothing on the site could tell a reader which kind of
text they were looking at.

THE COLUMN, NOT A DERIVATION AT VIEW TIME

One derived column on `volumes`, written once here, for the reason
`persons.unidentified` exists: when a fact is re-derived by each view that
wants it, the views disagree. The rate-of-"the" measure is also far too
expensive to run per request -- it samples 300 entries per volume.

REFUSES RATHER THAN LEAVES A HOLE

A volume with no row in the CSV would land as NULL, and a NULL here reads
as "English" to any template that tests for the exception. This module
raises instead, naming the volumes, because a silent hole in a coverage
claim is the failure this project keeps finding: a count of what was
intended, printed as a count of what happened.
"""
from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys

from etl.db import connect
from etl.io import log

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CSV = os.path.join(ROOT, "data", "aalt", "volume_language.csv")

#: The closed vocabulary. `mixed` is a real answer, not a missing one:
#: `scripts/volume_language.classify` reports it for a volume between the
#: two populations rather than guessing, and the nightly skips it for the
#: same reason it skips Latin -- nobody has checked.
LANGUAGES = ("english", "latin", "mixed")


def read_answer(path: str = DEFAULT_CSV) -> dict[str, str]:
    """volume_code -> language, from the committed measurement."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out = {}
    for r in rows:
        lang = (r.get("language") or "").strip()
        if lang not in LANGUAGES:
            raise ValueError(
                f"{path}: {r.get('volume_code')!r} has language {lang!r},"
                f" which is not one of {LANGUAGES}")
        out[(r.get("volume_code") or "").strip()] = lang
    return out


def load(conn: sqlite3.Connection, path: str = DEFAULT_CSV,
         quiet: bool = False) -> dict[str, int]:
    """Write `volumes.language`. Idempotent; returns counts BY OUTCOME.

    The counts are read back out of the table afterwards rather than
    counted off the intention, because this codebase has twice shipped a
    number that said what a pass meant to do.
    """
    answer = read_answer(path)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(volumes)")}
    if "language" not in cols:
        conn.execute("ALTER TABLE volumes ADD COLUMN language TEXT")

    codes = [r[0] for r in conn.execute("SELECT volume_code FROM volumes")]
    missing = sorted(c for c in codes if c not in answer)
    if missing:
        raise ValueError(
            f"{len(missing)} of {len(codes)} volumes have no measured"
            f" language, so the column would carry a hole that reads as"
            f" English: {missing[:5]}"
            + (" ..." if len(missing) > 5 else "")
            + f"\nRe-run scripts/volume_language.py --db <corpus> to extend"
              f" {os.path.relpath(path, ROOT)}.")

    conn.executemany("UPDATE volumes SET language=? WHERE volume_code=?",
                     [(answer[c], c) for c in codes])
    conn.commit()

    got = {lang: n for lang, n in conn.execute(
        "SELECT language, COUNT(*) FROM volumes GROUP BY language")}
    entries = {lang: n for lang, n in conn.execute(
        "SELECT language, SUM(COALESCE(entry_count, 0)) FROM volumes"
        " GROUP BY language")}
    for lang in sorted(got):
        log(f"  {lang or 'NULL':<8} {got[lang]:>4} volumes"
            f"  {entries.get(lang) or 0:>9,} entries", quiet)
    if None in got:
        raise AssertionError(
            f"{got[None]} volumes still have no language after the write")
    return got


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.volumelanguage",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True, help="the corpus to write")
    ap.add_argument("--csv", default=DEFAULT_CSV)
    a = ap.parse_args(argv)
    conn = connect(a.db)
    try:
        load(conn, a.csv)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
