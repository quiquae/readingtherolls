"""Which downloaded volume fills a hole, judged by the dates inside it.

Breadth is easy and depth is what is missing: the Patent Rolls run 1216 to
1489 in this corpus with 61 years absent, and the Close Rolls are dense from
1272 to 1395 and empty on both sides. Adding a Liberate Roll before closing
those is the wrong order.

A volume's title rarely says which years it covers (only 21 of 219 candidate
titles carry a date range), so this reads the volume instead. The parser that
would ingest it is the one that reports on it, so the answer is what ingestion
would actually yield, not a guess from a catalogue record.

    python3 -m etl.aalt.gapfill --db data/rolls.db
    python3 -m etl.aalt.gapfill --db data/rolls.db --roll patent
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import sys

from etl.db import connect as db_connect

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEXTS = os.path.join(ROOT, "data", "aalt", "texts")
OUT = os.path.join(ROOT, "data", "aalt", "gapfill.csv")
COLS = ["roll", "identifier", "entries", "edition", "printed_first",
        "printed_last", "outside", "year_first", "year_last",
        "years_filled", "fills", "status", "decided_by", "note"]
# The series directories acquire writes into, and the roll each one feeds.
#
# This map has to cover every directory name acquire can create, and acquire
# derives that name by slugifying the series column of whichever list it read.
# It reads two lists with different vocabularies: the AALT inventory, which
# says "Close Rolls (Latin edition)" and "Calendar of Inquisitions Post
# Mortem", and etl.aalt.discover, which says "Close Rolls (Henry III)" and
# "Inquisitions Post Mortem". A directory missing from this map is not an
# error anyone sees: survey() simply skips it, so a volume can be downloaded,
# sit on disk, and never appear in the gap report. That is how fifteen
# Latin-edition Close Rolls volumes covering 1231 to 1251 stayed invisible.
SERIES_DIRS = {"calendar_of_patent_rolls": "patent",
               "calendar_of_patent_rolls_supplement": "patent",
               "patent_rolls_henry_iii": "patent",
               "rotuli_litterarum_patentium": "patent",
               "calendar_of_close_rolls": "close",
               "close_rolls_henry_iii": "close",
               "close_rolls_latin_edition": "close",
               "rotuli_record_commission": "close",
               "calendar_of_fine_rolls": "fine",
               # The fine rolls before 1272 were never calendared in English.
               # Their Record Commission editions are fine rolls whatever the
               # title page calls them, exactly as Rotuli Chartarum is charter
               # rolls; filing them under a roll type of their own would leave
               # the fine series looking as empty for 1199-1271 as before.
               "excerpta_e_rotulis_finium_record_commission": "fine",
               "rotuli_de_oblatis_et_finibus_record_commission": "fine",
               "calendar_of_charter_rolls": "charter",
               "rotuli_chartarum_record_commission": "charter",
               "calendar_of_liberate_rolls": "liberate",
               "inquisitions_post_mortem": "ipm",
               "calendar_of_inquisitions_post_mortem": "ipm",
               # Same rule for the inquisitions: the Latin Calendarium is the
               # only printed calendar for 1370-1484 and belongs to the ipm
               # series it fills.
               "calendarium_inquisitionum_record_commission": "ipm",
               # Both hold entries in this corpus, so leaving them out of the
               # gap report hid two whole roll types. They read as 0 from the
               # flattened text on purpose: their layouts are read from the
               # DjVu coordinate layer (etl.aalt.parse_djvu), and a 0 here is
               # the honest signal that the text file alone cannot carry them.
               "papal_registers": "papal",
               "papal_registers_entries": "papal",
               # etl.aalt.discover's third papal query ("Papal Registers
               # (singular)", added 9 August 2026) catches a title an
               # uploader typed with "Register" doubled, which the plural
               # phrase cannot match; it slugifies to its own directory and
               # would otherwise vanish the same way the other two did before
               # this map covered them.
               "papal_registers_singular": "papal",
               "inquisitions_miscellaneous": "inq-misc"}
# The one series acquire can write that this report deliberately declines to
# open: Acts of the Privy Council is not a chancery roll and this corpus has no
# roll type for it. See the note in etl.aalt.discover. Named here rather than
# left as an omission so the test that guards this map can tell a decision from
# an oversight.
NOT_A_ROLL = {"acts_of_the_privy_council"}
# Acts of the Privy Council is deliberately absent: it is not a chancery roll
# and this corpus has no roll type for it. See the note in etl.aalt.discover.
# The parser reads the king off the volume's own running heads and follows him
# across an accession, so it is told to work it out rather than being handed a
# reign per directory. A directory is a poor proxy for a reign anyway: the
# Charter Rolls sit in one directory and run from Henry III to Henry V.
DEFAULT_REIGN = "auto"


def years_held(conn, roll: str) -> set:
    """The years a reader of this corpus can actually reach, in one series.

    Two things disqualify a year, and both are about what the report is FOR:
    it decides which volume gets read next, so anything it calls held is a
    volume nobody will look for again.

    Dates we have marked uncertain are not coverage: a misread numeral would
    otherwise make a year look done.

    Neither is a year held only in a source the public build strips. The
    served corpus is the REF-stripped one (`etl.slim_db.PUBLIC_STRIPPED_SOURCES`),
    so a year carried by REF transcription alone is a year the site shows
    nothing for, however many entries stand behind it in the working corpus.
    Counting them hid thirteen Patent Roll years — 1259-60, 1266-71, 1336-39
    and 1343, 8,535 entries — which this report called held while
    readingtherolls.com had not one entry in any of them and no scan was ever
    sought. The Close Rolls of 1252-1271 are the same case and stay on the
    want-list for the right reason: the 1,178 entries there are REF's Latin
    Henry III volumes 7-14, and the Internet Archive holds that edition only
    as far as volume 6 (1247-1251), so the public-domain text does not exist
    here yet.

    A corpus with no `source` column, or one already stripped, answers the
    same either way: the filter can only remove rows that are still there."""
    from etl.slim_db import PUBLIC_STRIPPED_SOURCES

    holes = ",".join("?" * len(PUBLIC_STRIPPED_SOURCES))
    return {y for (y,) in conn.execute(
        "SELECT DISTINCT e.year FROM entries e"
        " JOIN roll_types rt ON rt.id = e.roll_type_id"
        " WHERE rt.code = ? AND e.year IS NOT NULL"
        " AND COALESCE(e.date_confidence,'') <> 'uncertain'"
        f" AND COALESCE(e.source,'') NOT IN ({holes})",
        (roll, *PUBLIC_STRIPPED_SOURCES))
        if y and 1000 < y < 1700}


def probe(path: str, reign: str = DEFAULT_REIGN) -> dict:
    """What a downloaded volume actually contains.

    Read through etl.aalt.reader, not one named parser: the earliest Patent and
    Close volumes are printed in Latin and reporting them through the English
    calendar parser said 0 entries for six volumes that hold 17,000 writs
    between them, which is the opposite of what a gap report is for.

    A year outside the volume's OWN PRINTED RANGE closes nothing, because it is
    not a year the volume holds: it is a misread numeral. Counting those was
    this report's worst habit. It offered `calendarpatentr03offigoog` as filling
    1346, 1347 and 1372 when the book's title page and its 237 running heads
    both say A.D. 1350 to 1354, and it offered `calendarpatentr18offigoog` as
    filling 1372 when that volume is 1340 to 1343. Both were already in the
    corpus. So the range gates the years, and the volumes that survive the gate
    are the ones that really would close something."""
    from etl.aalt import reader
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            rows, ed, printed = reader.read(
                f.read(), os.path.splitext(os.path.basename(path))[0],
                reign=reign)
    except Exception as exc:                       # a volume we cannot read
        return {"entries": 0, "years": set(), "edition": "", "printed": (None, None),
                "outside": 0, "error": str(exc)[:80]}
    bad = len(reader.outside(rows, printed))
    lo, hi = printed
    years = {y for y in (reader.year_of(r) for r in rows)
             if y and 1000 < y < 1700 and (lo is None or lo <= y <= hi)}
    return {"entries": len(rows), "years": years, "edition": ed,
            "printed": printed, "outside": bad, "error": ""}


def survey(conn, roll_filter: str | None = None, quiet: bool = False) -> list:
    """Every downloaded volume, ranked by the holes it would close."""
    out = []
    for sub, roll in sorted(SERIES_DIRS.items()):
        if roll_filter and roll != roll_filter:
            continue
        paths = sorted(glob.glob(os.path.join(TEXTS, sub, "*.txt")))
        if not paths:
            continue
        held = years_held(conn, roll)
        for p in paths:
            ident = os.path.splitext(os.path.basename(p))[0]
            got = probe(p)
            fills = sorted(y for y in got["years"] if y not in held)
            out.append({
                "roll": roll, "identifier": ident, "entries": got["entries"],
                "edition": got["edition"],
                "printed_first": got["printed"][0] or "",
                "printed_last": got["printed"][1] or "",
                "outside": got["outside"],
                "year_first": min(got["years"]) if got["years"] else "",
                "year_last": max(got["years"]) if got["years"] else "",
                "years_filled": len(fills),
                "fills": " ".join(str(y) for y in fills[:24]),
                "status": "proposed", "decided_by": "etl.aalt.gapfill",
                "note": got["error"]})
            if not quiet:
                print(f"  {roll:8} {ident[:34]:34} {got['entries']:6} entries"
                      f"  {out[-1]['year_first']}-{out[-1]['year_last']}"
                      f"  printed {got['printed'][0]}-{got['printed'][1]}"
                      f"  {got['outside']} outside"
                      f"  fills {len(fills)}", file=sys.stderr)
    out.sort(key=lambda r: (-r["years_filled"], -r["entries"]))
    return out


def write(rows: list, path: str = OUT) -> int:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.gapfill", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--roll", default=None, help="patent, close, …")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    conn = db_connect(args.db, readonly=True)
    rows = survey(conn, args.roll, quiet=args.quiet)
    conn.close()
    n = write(rows, args.out)
    fills = sum(1 for r in rows if r["years_filled"])
    print(f"{n} downloaded volumes probed, {fills} would fill a year this"
          f" corpus lacks -> {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
