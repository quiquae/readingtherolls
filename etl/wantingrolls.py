"""A volume whose rolls are wanting for some years: the dates its year stopped at.

On the served corpus of 2026-11-28, two Latin fine-roll volumes of the Record
Commission dated every row after a gap in their surviving rolls in the gap's
last year. Excerpta e Rotulis Finium vol. 1 (`india.history.resource.90772`)
prints at entry order 1145 the editors' note `Desunt Rotuli Finium de annis
regni Regis Henrici Tertii 21deg. et 22deg.`, then the rolls of 23 to 30
Henry III, and the corpus held 489 rows after the note in 1236; Rotuli de
Oblatis et Finibus (`india.history.resource.90775`) held 247 rows from entry
order 36 in 1208, under page heads of A.D. 1207 to 1216. The day and month of
each were right. The fault was `parse_diplomatic.head_range`, which took a
volume's span as the longest unbroken run of its head years and so stopped
at the gap; it now bridges wanting rolls (2026-11-28,
`docs/review/2026-11-28-the-gap-in-the-rolls.md`), and this pass gives the
stored rows what the fixed parser reads from the same text.

It reads each named volume's text, refusing one that is not byte for byte the
text measured (`VOLUMES` holds its SHA-256, the acquire manifest's of
2026-08-08), parses it with today's parser, and aligns the parse with the
stored rows by order, row for row; a row whose stored text is not the text
read again is left by name. A row whose date the parse moves is written:
`entry_date`, `year`, `month` where it differs, and where the parse gives no
year (two in its window, nothing to choose) the date and year are withdrawn
and `date_confidence` becomes `uncertain` (decision 3). A row stored
`uncertain` keeps that grade: another pass graded it. Where the row holds a
regnal year `etl.regnalfromdate` counted from the stuck date (marked
`regnal_year_from_date = 1`), it is counted again from the new date by that
pass's own `judge`, so its gate reads the year it would count; where `judge`
gives none, the year and its mark are cleared together. A regnal year the row
does not hold as counted is never touched. A new date outside the row's
king's reign is refused by name (`regnal_of_day` gives none): 844's `-00236`,
which the parser's agreeing heads put at 26 December 1216, after John's
death, though its page opens with `Januarius` and the writ is of 1215.

Measured read-only on 2026-11-28 (the fixed parser over the stored rows,
`~/worktrees/scratch-year-1236/redate.py`): 842 moves 485 rows (431 re-dated,
54 undated), 844 246 (203 re-dated, 43 undated), all canonical; the A.D.
heads printed in each re-dated row's own text agree with the new year 113 of
113 and 37 of 37, and with the stored year 0 of either. Every original goes
to `data/aalt/wanting_rolls_dates.csv` through `etl.refile.write_cells`, and
the ledger is one of `refile.LATER_LEDGERS`, because it writes over 680
regnal years of `regnal_years_from_dates.csv`.

    python3 -m etl.wantingrolls <db>                 # report, read-only
    python3 -m etl.wantingrolls <db> --write-ledger  # the proposals; the corpus untouched
    python3 -m etl.wantingrolls <db> --apply         # write (ledger first)
    python3 -m etl.wantingrolls <db> --revert        # put the originals back
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import os
import sqlite3
import sys

from etl import refile
from etl import regnalfromdate as rfd
from etl.aalt import parse_diplomatic
from etl.aalt.reigns import regnal_of_day
from etl.db import connect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "wanting_rolls_dates.csv")
TEXTS = os.path.join(ROOT, "data", "aalt", "texts")
PROPOSER = "etl.wantingrolls"
UNDO = "python3 -m etl.wantingrolls <db> --revert"
WITHDRAWN = ("no longer proposed: the volume's own text, read again, no"
             " longer dates the row otherwise")

# volume_code -> (Archive identifier, the acquire route's directory under
# data/aalt/texts, the SHA-256 of the text as fetched on 2026-08-08: the
# manifest's, and the text the 2026-11-28 measurement read)
VOLUMES = {
    "fine/ia_india.history.resource.90772": (
        "india.history.resource.90772",
        "excerpta_e_rotulis_finium_record_commission",
        "9bcad8d52cfcf06a031253121ca60aeea9638f4fce554c2ee49a16d5f8581422"),
    "fine/ia_india.history.resource.90775": (
        "india.history.resource.90775",
        "rotuli_de_oblatis_et_finibus_record_commission",
        "cedbbb221d4998ca770b49f1942d677fbf36af038a666bf185e8cf6de93a84b9"),
}

REDATED = "written: its own text read again dates it in another year"
UNDATED = ("written: its own text read again gives it no year (two in its"
           " window), so its date is withdrawn")
OUTSIDE = "left: its own text read again dates it outside its king's reign"
TEXT_DIFFERS = "left: its stored text is not the text read again"
NO_KING = "left: no king to judge its new date by"
NOT_ALIGNED = ("left: its volume's rows and the text read again differ in"
               " number")
NO_TEXT = ("left: its volume's text is not here, or is not the text"
           " measured")


def text_of(texts: str, ident: str, sub: str, sha: str) -> str | None:
    """The volume's text where a copy byte-identical to the one measured is
    found, else None: the acquire route's file, or the Archive's own name."""
    for p in (os.path.join(texts, sub, ident + ".txt"),
              os.path.join(texts, ident + ".txt"),
              os.path.join(texts, ident + "_djvu.txt"),
              os.path.join(texts, sub, ident + "_djvu.txt")):
        if not os.path.exists(p):
            continue
        raw = open(p, "rb").read()
        if hashlib.sha256(raw).hexdigest() == sha:
            return raw.decode("utf-8", errors="replace")
    return None


def _rows(conn: sqlite3.Connection, code: str) -> list:
    mark = f"e.{rfd.FLAG}" if rfd.has_flag(conn) else "NULL"
    return list(conn.execute(
        "SELECT e.id, e.slug, e.entry_text, e.entry_date, e.year, e.month,"
        f"       e.regnal_year, {mark} AS mark, e.date_confidence,"
        "       e.raw_date_text, rt.code AS series, m.short_code AS king"
        "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
        "  LEFT JOIN roll_types rt ON rt.id = e.roll_type_id"
        "  LEFT JOIN monarchs m ON m.id = e.monarch_id"
        " WHERE v.volume_code = ? ORDER BY e.entry_order, e.id", (code,)))


def _same(a, b) -> bool:
    return refile._as_written(a) == refile._as_written(b)


def survey(conn: sqlite3.Connection, texts: str = TEXTS,
           volumes: dict | None = None, parse=None) -> dict:
    """Every stored row of the named volumes, aligned with today's parse of
    its text, and the cells that would give it the parse's date.

    -> {"seen", "classes": Counter, "cells", "slugs" (rows written),
    "left" ([(class, slug)] for every row refused by name), "unread" (slugs
    of a volume whose text was not read), "volumes_read"}."""
    parse = parse or parse_diplomatic.parse_text
    volumes = VOLUMES if volumes is None else volumes
    classes: collections.Counter = collections.Counter()
    cells: list[dict] = []
    slugs: list[str] = []
    left: list[tuple] = []
    unread: list[str] = []
    seen = read = 0
    for code, (ident, sub, sha) in sorted(volumes.items()):
        rows = _rows(conn, code)
        if not rows:
            continue
        seen += len(rows)
        text = text_of(texts, ident, sub, sha)
        new = parse(text, identifier=ident) if text is not None else None
        if new is None or len(new) != len(rows):
            classes[NO_TEXT if new is None else NOT_ALIGNED] += len(rows)
            unread.extend(r["slug"] for r in rows)
            continue
        read += 1
        for r, n in zip(rows, new):
            nd, ny = n.get("entry_date"), n.get("year")
            if _same(r["entry_date"], nd) and _same(r["year"], ny):
                continue
            if r["entry_text"] != n["entry_text"]:
                classes[TEXT_DIFFERS] += 1
                left.append((TEXT_DIFFERS, r["slug"]))
                continue
            king = r["king"]
            if not king:
                classes[NO_KING] += 1
                left.append((NO_KING, r["slug"]))
                continue
            if nd and regnal_of_day(king, nd) is None:
                classes[OUTSIDE] += 1
                left.append((OUTSIDE, r["slug"]))
                continue
            conf = r["date_confidence"] if nd else "uncertain"
            why = (f"its volume's own text ({ident}), parsed with its wanting"
                   " rolls bridged (etl.aalt.parse_diplomatic.head_range),"
                   f" dates it {nd or 'nowhere'}"
                   f" ({n.get('date_source') or 'no single year in its window'});"
                   f" its year had stopped at {r['year']}")
            new_vals = [("entry_date", nd), ("year", ny),
                        ("date_confidence", conf)]
            if n.get("month") is not None:
                new_vals.append(("month", n["month"]))
            if r["mark"] == rfd.COUNTED:
                _cls, reg = rfd.judge(r["series"], king, nd, conf,
                                      r["entry_text"], r["raw_date_text"])
                new_vals.append(("regnal_year", reg))
                if reg is None:              # nothing to count it from now
                    new_vals.append((rfd.FLAG, None))
            for col, val in new_vals:
                if not _same(r[col if col != rfd.FLAG else "mark"], val):
                    old = r["mark"] if col == rfd.FLAG else r[col]
                    cells.append(dict(refile._row("entries", r["id"],
                                                  r["slug"], col, old, val,
                                                  why),
                                      proposed_by=PROPOSER))
            classes[REDATED if nd else UNDATED] += 1
            slugs.append(r["slug"])
    return {"seen": seen, "classes": classes, "cells": cells, "slugs": slugs,
            "left": left, "unread": unread, "volumes_read": read}


def apply(conn: sqlite3.Connection, got: dict, path: str | None = None,
          write: bool = True) -> int:
    """Write the cells, every original on disk first (`write=False` saves the
    originals and stops). A volume whose text was not read is neither written
    nor withdrawn."""
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo=UNDO, write=write,
                              keep=frozenset(got["unread"]), owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def report(conn: sqlite3.Connection, got: dict) -> None:
    no_year = conn.execute("SELECT COUNT(*) FROM entries"
                           " WHERE regnal_year IS NULL").fetchone()[0]
    print(f"  regnal_year IS NULL: {no_year:,}")
    print(f"  rows of the named volumes read: {got['seen']:,}"
          f" ({got['volumes_read']} of {len(VOLUMES)} volumes' texts read)")
    for cls, n in got["classes"].most_common():
        print(f"    {n:7,}  {cls}")
    print(f"  cells: {len(got['cells']):,}")
    for cls, slug in got["left"]:
        print(f"      {slug}  {cls}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.wantingrolls",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--apply", action="store_true",
                    help="write the dates (ledger first)")
    ap.add_argument("--write-ledger", action="store_true",
                    help="save the proposals and their originals; the corpus"
                         " is not written")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--texts", default=TEXTS,
                    help="a directory holding each volume's text (the acquire"
                         " route's data/aalt/texts, or <id>_djvu.txt)")
    args = ap.parse_args(argv)
    if sum((args.apply, args.revert, args.write_ledger)) > 1:
        print("  --apply, --write-ledger and --revert are one at a time:"
              " nothing done", file=sys.stderr)
        return 2
    if args.revert:
        if not os.path.exists(args.ledger):
            print(f"  nothing to revert: no ledger at {args.ledger}",
                  file=sys.stderr)
            return 2
        conn = connect(args.db)
        n, left = revert(conn, args.ledger)
        print(f"  reverted {n:,} cells; {len(left):,} left by name")
        for line in left[:10]:
            print(f"    {line}")
        return 0
    conn = connect(args.db, readonly=not args.apply)
    got = survey(conn, args.texts)
    report(conn, got)
    if not got["volumes_read"]:
        print(f"  no named volume's text was found in {args.texts}, byte for"
              " byte the one measured: nothing is judged (pass --texts)",
              file=sys.stderr)
        return 2
    if args.apply or args.write_ledger:
        n = apply(conn, got, args.ledger, write=args.apply)
        verb = "wrote" if args.apply else "proposed"
        n = n if args.apply else len(got["cells"])
        print(f"\n  {verb} {n:,} cells ({len(got['slugs']):,} entries) through"
              f" {os.path.relpath(args.ledger, ROOT)}")
        if args.apply:
            report(conn, survey(conn, args.texts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
