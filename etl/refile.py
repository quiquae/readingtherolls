"""Which reign a record belongs to, decided by its own date.

A volume carries one nominal king, and every entry ingested from it inherited
him. That is right for a Patent Roll of Edward I and wrong for the six volumes
of Papal Registers, which run from 1198 to 1497 and were all filed under
Edward III: 12,000 entries attributed to a king who was not born for most of
them. The same inheritance made every volume that straddles an accession
misattribute its tail.

The record's own date settles it. A record is filed under the king reigning on
the day it was made, and a volume follows the majority of its dated entries, so
a reign page's volume list and its entry count tell the same story.

Two dates cannot be filed at all: the ones no reign contains. In this corpus a
date of 1001 or 1594 is not a discovery, it is a misread numeral, so the date
is marked uncertain and left visible rather than silently repaired. We do not
know what it should have been.

EXCEPT IN THE SERIES THE CROWN DID NOT ISSUE, and that exception is why the
line above says "in this corpus" rather than "ever". The Calendar of Entries
in the Papal Registers opens with Innocent III on 8 January 1198, printed on
its own title page as "A.D. 1198-1304", and 109 of its letters carry a date no
reign here contains because the reign that contained them was Richard I's and
this corpus does not name him. Measured before that correction was made: one
`--apply` would have marked all 109 uncertain. Marking those uncertain says the reading is
doubtful when it is not: what is missing is an English king, which the record
never had. `etl.itemtypes.NON_CROWN_SERIES` already draws this line — a papal
letter "falls inside a reign without being an act of it" — so a record of that
series keeps its date and its confidence, and only the crown's own records are
judged by the crown's own reigns. They are still counted and named, because a
papal date outside every reign is a fact about this corpus worth reporting
even when it is not a fault. The same correction is in
`etl.db._outside_the_reigns` and `etl.verify.check_reign_bounds`; all three
asked the same question and all three answered it for the wrong series.

THE TABLE'S DAYS WERE NOT THE DATES' DAYS. A record is filed by the
`monarchs` table, and on 2026-10-02 the served corpus's table gave every
reign from Richard II to Henry VII the FIRST of its accession month and the
31 December of its last year -- Richard II `1377-06-01` to `1399-12-31`, for
22 June 1377 to 29 September 1399 -- while `etl.aalt.reigns._ACCESSION`, from
which every one of those dates was counted, held the true day. No tracked code
writes those rows -- `etl/build.py` inserts only the core four -- so the
served table was their only home, and every reader trusted it. Measured:
**307 entries sat under a king before his
accession** -- 179 of Edward III's last three weeks under Richard II, 44 of
Richard's under Henry IV, 39 of Edward V's under Richard III, 23 of Richard
III's under Henry VII, 20 of Henry IV's under Henry V, 2 of Edward IV's under
Edward V -- and `/king/ric2` printed "Reigned 1 June 1377 to 31 December
1399". The days now come from `reigns.reign_bounds`, and `--correct-days`
writes them into the table with every original kept, in
`data/aalt/reign_days.csv`; `etl.verify` fails while the two disagree.

AND 67 OF THE 307 MUST NOT MOVE, which is the finding inside the finding. They
carry regnal year 1 of the king they are filed under -- 35 of 1 Richard II in
the Charter Rolls, 32 of 1 Richard III in the Patent Rolls -- and June dates
before his accession day, because the month-only rule `etl.regnalturnover`
repairs gave the whole accession month to the earlier year: 1 Richard II began
on 22 June 1377, so "June 8" under it is 8 June 1378. Their neighbours say so:
the nearest dated entry on either side of each of the 35 is dated 1378, and
of each of the 32 lies inside 1 Richard III's own year (58 of those 64 dated
1484, 6 dated 1483 after his accession). The wrong table had been cancelling
a wrong date. Refiled by that date they would go to Edward III and Edward V
and carry "regnal year 1" of a king who acceded fifty years, or two months,
before -- both numbers wrong instead of one. So a record whose day falls in
the turnover window of the regnal year it carries, and which that year puts
exactly one year after its date, inside the reign it is filed under, keeps
that king (`kept_by_its_regnal_year`): the date is the doubtful part, and
re-dating it is that repair's job, not this one's. `etl.regnalturnover` left
them because their volume's majority king is another reign's; that is
`TODO.md`'s to decide. Measured over the 307 with the true days: it keeps
exactly the 67 and moves exactly the other 240, and correcting the END days
as well moves no record at all -- none is dated after its king's true last day
-- but makes `/king/ric2` and the per-reign itineraries stop claiming the
first months of the next reign.

THE GUARD KEEPS; IT DOES NOT RESTORE. At the four accessions where the table
was already exact, the same year-early dates had already been refiled, by
earlier runs of this module: measured on 2026-10-02, **366 entries of a king's
first regnal year sit under his PREDECESSOR** -- 238 of 1 Edward III under
Edward II, 70 of 1 Henry III under John, 31 of 1 Edward I under Henry III, 27
of 1 Edward II under Edward I. No gate sees them, because under the wrong
king "regnal year 1" is decades before their date and so never "before its
own regnal year". They want the date repaired and the king with it, and that
is `TODO.md`'s next item, not this module's to do by filing alone.

AN INDEPENDENT REVIEW OF THE FIRST VERSION FOUND FOUR THINGS, each now a
test in `etl/tests/test_the_day_a_reign_began.py`. The guard tested "one
year early" without the turnover WINDOW, so it would have kept "1" Richard II
beside a September day of 1376, an ordinary misread. The ledger's status
column was believed: the repository's file says `acted`, because the served
corpus was corrected, so `--correct-days` against any OTHER copy of the
corpus kept those rows in place of its own proposals, wrote nothing, and
exited 0 -- while the gate that failed on that copy named this command as its
repair. The corpus was committed before the ledger was saved, so a failed
save left a correction no command could undo. And the reign days were pinned
by nothing but themselves. So a row's status is now read off the corpus
(`_holds`), rows are found by slug, the originals are on disk before the
write, and both commands exit non-zero when they have not done what they are
named for.

    python3 -m etl.refile <db>                  # report only
    python3 -m etl.refile <db> --apply          # refile by the table's days
    python3 -m etl.refile <db> --correct-days   # the dating rule's days, kept
    python3 -m etl.refile <db> --revert-days    # every original put back
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sqlite3
import sys

from etl.aalt import reader
from etl.aalt.reigns import reign_bounds, reign_year_exact
from etl.db import columns
from etl.db import connect as db_connect
from etl.regnalturnover import _one_year_early

# A volume with fewer dated entries than this has too thin a majority to
# rule on its own attribution.
MIN_DATED_FOR_VOLUME = 20

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAY_LEDGER = os.path.join(ROOT, "data", "aalt", "reign_days.csv")
DAY_FIELDS = ["table", "row_id", "slug", "column", "old", "new", "why",
              "status", "proposed_by", "decided_by", "note"]
PROPOSER = "etl.refile"
WITHDRAWN = ("no longer proposed: the table states this day as the dating"
             " rule does, or refiling by the corrected days no longer moves"
             " this row")

# What a cell ledger may write, and the type each column holds. A ledger is a
# CSV a person can edit, so it is never trusted to name a table. The day
# correction writes the first five; `etl.regnalturnover --reach` writes an
# entry's date and year as well, beside its `monarch_id`, because a first-year
# entry filed under the predecessor wants all three moved together and undone
# together (`write_cells`); and `etl.regnalmisread --heads` writes the date,
# the year and the regnal number of an entry whose head was misread, together;
# and `etl.collapsedday` writes the margin date an act is printed beside, its
# text and its month with its date and year, where the parser had given it
# another act's day; and `etl.placelink --relink` moves a written place, and
# every entry carrying it, off a location it does not spell (`Yer` was linked
# to Wye, and both `Yer` tokens in its volume's cache print `York.`), so a
# variant row is named by its spelling; and `etl.placelink --place` gives a
# location already in the corpus, unplaced, the name the editors' index
# prints and a point read from an authority (location 3800, the editors'
# `Ashbourn [co. Derby]`, was shown as `Ashborn-in- The-Peak` with no county
# and no coordinates), so a location is named by its slug, which no cell it
# writes moves.
# A column added here can be handed to EVERY caller, which is why each ledger
# also names its own pass (`_owned_by`).
_WRITABLE = {("monarchs", "reign_start"): str, ("monarchs", "reign_end"): str,
             ("entries", "monarch_id"): int,
             ("entries", "date_confidence"): str,
             ("volumes", "monarch_id"): int,
             ("entries", "entry_date"): str,
             ("entries", "year"): int,
             ("entries", "regnal_year"): int,
             ("entries", "regnal_year_from_date"): int,
             ("entries", "raw_date_text"): str,
             ("entries", "month"): int,
             ("entries", "raw_location_text"): str,
             ("entries", "location_id"): int,
             ("entries", "membrane"): str,
             ("entries", "source_ref"): str,
             ("location_variants", "location_id"): int,
             ("locations", "display_name"): str,
             ("locations", "display_source"): str,
             ("locations", "county"): str,
             ("locations", "latitude"): float,
             ("locations", "longitude"): float,
             ("locations", "geocoding_source"): str,
             ("locations", "geocoding_confidence"): float}
_ORDER = {"monarchs": 0, "volumes": 1, "entries": 2, "location_variants": 3,
          "locations": 4}
# The column that NAMES a row of each table. A re-ingest mints new ids and
# keeps these, so a ledger row is found by its slug and its `row_id` is only
# what the id was on the day it was written.
_NAMED_BY = {"monarchs": "short_code", "volumes": "volume_code",
             "entries": "slug", "location_variants": "variant_name",
             "locations": "slug"}


def reigns(conn: sqlite3.Connection) -> list[dict]:
    """Every reign the corpus knows, earliest accession first."""
    return [{"id": r[0], "code": r[1], "start": r[2], "end": r[3]}
            for r in conn.execute(
                "SELECT id, short_code, reign_start, reign_end FROM monarchs"
                " ORDER BY reign_start")]


def monarch_for(rs: list[dict], date: str | None) -> int | None:
    """The id of the king reigning on an ISO date, or None if no reign holds it.

    Recorded reign bounds may overlap by the day the crown passed, where the
    new reign was dated from the death or deposition itself, so the latest
    accession on or before the date wins: a record of 9 April 1483 belongs to
    Edward V, not to his father."""
    if not date:
        return None
    found = None
    for m in rs:
        if (m["start"] and m["start"] <= date
                and (not m["end"] or date <= m["end"])):
            found = m["id"]
    return found


def kept_by_its_regnal_year(code: str | None, regnal, date: str | None,
                            rs: list[dict]) -> bool:
    """Does the record's own regnal number say its DATE is the wrong part?

    True when, under the king it is filed under, its day falls in the
    turnover window of the regnal year it carries -- the accession month,
    before the accession day (`reader._in_turnover`) -- and that regnal year
    gives the day the year AFTER its date
    (`etl.regnalturnover._one_year_early`), inside his reign. That is the
    month-only rule's own mistake, the accession month given wholly to the
    earlier year, and BOTH halves are that repair's own predicates, called
    and not restated. A record wearing it is evidence FOR its king, not
    against him: "June 8" in 1 Richard II is 8 June 1378, which is his.

    The window is not optional, and the first version of this guard left it
    out. One year early OUTSIDE the accession month is what an ordinary
    misread looks like too -- "1" Richard II beside 10 September 1376 -- and
    there the date is as likely the sound number as the figure is: of the 91
    such rows a printed text could judge on 2026-10-01, 55 had the date
    right. Those are filed by their date, as they always were.

    Anything else is not this fault either, and the date decides: no regnal
    number, a figure the king never had ("51" under Richard II is Edward
    III's year), a reign no table here knows, or a year two out."""
    if not code or not regnal or not date:
        return False
    try:
        n = int(regnal)
        y, m, d = int(date[:4]), int(date[5:7]), int(date[8:10])
    except (TypeError, ValueError):
        return False
    if d < 1 or not reader._in_turnover(code, n, m, d):
        return False
    if not _one_year_early(y, reign_year_exact(code, n, m, d)):
        return False
    shifted = f"{y + 1:04d}{date[4:]}"
    return any(r["code"] == code and r["start"] and r["start"] <= shifted
               and (not r["end"] or shifted <= r["end"]) for r in rs)


def non_crown_type_ids(conn: sqlite3.Connection) -> set[int]:
    """The `roll_types.id`s of the series the English crown did not issue.

    Read from `etl.itemtypes.NON_CROWN_SERIES` and never listed again here:
    two copies of the same fact is how a person page came to disagree with a
    search for the same person. A corpus with no `roll_types` table yields the
    empty set, so every record is judged by the reigns — the conservative
    direction, which marks more uncertain and never fewer."""
    from etl.itemtypes import NON_CROWN_SERIES
    if "roll_type_id" not in columns(conn, "entries"):
        return set()
    codes = tuple(sorted(NON_CROWN_SERIES))
    try:
        return {r[0] for r in conn.execute(
            "SELECT id FROM roll_types WHERE code IN ("
            + ", ".join("?" * len(codes)) + ")", codes)}
    except sqlite3.Error:
        return set()


def survey(conn: sqlite3.Connection, rs: list[dict] | None = None) -> dict:
    """What would change, without changing anything.

    `rs` is the reigns to file by, earliest accession first; by default the
    corpus's own table. `moves` is every decision, entry id to (from, to), and
    it is what `refile` writes: the apply used to be a statement of its own
    beside this walk, so the two could come to disagree about one entry."""
    rs = reigns(conn) if rs is None else rs
    code_of = {m["id"]: m["code"] for m in rs}
    non_crown = non_crown_type_ids(conn)
    by_volume: dict[int, collections.Counter] = collections.defaultdict(
        collections.Counter)
    moved: collections.Counter = collections.Counter()
    moves: dict[int, tuple] = {}
    kept: list[int] = []
    unreigned: list[int] = []
    outside_no_fault: list[int] = []
    # A fixture with no series column has no non-crown ids either, so `NULL`
    # stands in and every record is judged by the reigns, as before; and one
    # with no regnal column gives the guard nothing to read.
    series_col = "roll_type_id" if non_crown else "NULL"
    from etl.regnalfromdate import stated_regnal_sql   # imports this module
    regnal_col = (stated_regnal_sql(conn, None)
                  if "regnal_year" in columns(conn, "entries") else "NULL")
    for eid, mid, vid, date, conf, rtid, regnal in conn.execute(
            f"SELECT id, monarch_id, volume_id, entry_date, date_confidence,"
            f" {series_col}, {regnal_col} FROM entries"
            f" WHERE entry_date IS NOT NULL"):
        king = monarch_for(rs, date)
        if king is None:
            if rtid in non_crown:
                outside_no_fault.append(eid)   # Innocent III, not a misread
            elif conf != "uncertain":
                unreigned.append(eid)
            continue
        if king != mid and kept_by_its_regnal_year(code_of.get(mid), regnal,
                                                   date, rs):
            kept.append(eid)                   # a year early, not misfiled
            king = mid
        by_volume[vid][king] += 1
        if king != mid:
            moved[(mid, king)] += 1
            moves[eid] = (mid, king)
    vol_now = {r[0]: r[1] for r in conn.execute(
        "SELECT id, monarch_id FROM volumes")}
    volumes = []
    for vid, counts in by_volume.items():
        king, n = counts.most_common(1)[0]
        if king != vol_now.get(vid) and sum(counts.values()) >= MIN_DATED_FOR_VOLUME:
            volumes.append({"volume_id": vid, "from": vol_now.get(vid),
                            "to": king, "n": n, "of": sum(counts.values())})
    return {"entries": moved, "n_entries": sum(moved.values()),
            "moves": moves, "kept": kept,
            "volumes": volumes, "unreigned": unreigned,
            "outside_no_fault": outside_no_fault}


def refile(conn: sqlite3.Connection, apply: bool = False,
           quiet: bool = False) -> dict:
    """File every dated record under the king who was reigning. Idempotent."""
    s = survey(conn)
    if apply:
        conn.executemany("UPDATE entries SET monarch_id = ? WHERE id = ?",
                         [(to, eid) for eid, (_frm, to) in s["moves"].items()])
        for v in s["volumes"]:
            conn.execute("UPDATE volumes SET monarch_id = ? WHERE id = ?",
                         (v["to"], v["volume_id"]))
        if s["unreigned"]:
            conn.executemany(
                "UPDATE entries SET date_confidence = 'uncertain' WHERE id = ?",
                [(i,) for i in s["unreigned"]])
        conn.commit()
    if not quiet:
        verb = "refiled" if apply else "would be refiled"
        print(f"{s['n_entries']} entries {verb} under the reigning king,"
              f" {len(s['volumes'])} volumes follow their entries,"
              f" {len(s['unreigned'])} dates outside every reign marked"
              f" uncertain, {len(s['outside_no_fault'])} outside every reign"
              f" and kept (a series the crown did not issue),"
              f" {_plural(len(s['kept']), 'entry', 'entries')} kept under the"
              f" king their own regnal year names (a date a year early at"
              f" its turnover)",
              file=sys.stderr)
    return s


# --------------------------------------------------------- the table's days

def stated_days(conn: sqlite3.Connection) -> dict:
    """Every first and last day the `monarchs` table states and the dating
    rule does not.

    Reports how much it compared as well as what it found: a reign no table
    in the code knows is counted in `unknown` rather than passed, and a table
    with no day columns compares nothing and says so, because a check that
    matched nothing has read as a pass in this project before."""
    if not {"reign_start", "reign_end"} <= columns(conn, "monarchs"):
        return {"compared": 0, "unknown": [], "differ": []}
    compared, unknown, differ = 0, [], []
    for mid, code, start, end in conn.execute(
            "SELECT id, short_code, reign_start, reign_end FROM monarchs"
            " ORDER BY id"):
        true = reign_bounds(code)
        if true is None:
            unknown.append(code)
            continue
        compared += 1
        for column, stated, want in (("reign_start", start, true[0]),
                                     ("reign_end", end, true[1])):
            if stated != want:
                differ.append({"id": mid, "code": code, "column": column,
                               "stated": stated, "true": want})
    return {"compared": compared, "unknown": unknown, "differ": differ}


def _corrected(conn: sqlite3.Connection, differ: list[dict]) -> list[dict]:
    """The reigns as they will read once the table states the dating rule's
    days, earliest accession first, which `monarch_for` relies on."""
    fixed = {(d["id"], d["column"]): d["true"] for d in differ}
    rs = [dict(m, start=fixed.get((m["id"], "reign_start"), m["start"]),
               end=fixed.get((m["id"], "reign_end"), m["end"]))
          for m in reigns(conn)]
    return sorted(rs, key=lambda m: m["start"] or "")


def _row(table: str, row_id, slug, column: str, old, new, why: str) -> dict:
    return {"table": table, "row_id": str(row_id), "slug": str(slug),
            "column": column, "old": _as_written(old),
            "new": _as_written(new), "why": why, "status": "proposed",
            "proposed_by": PROPOSER, "decided_by": "", "note": ""}


def _owned_by(rows: list[dict], owner: str, path: str | None) -> None:
    """Refuse a ledger another pass wrote. A ledger is written and undone by
    the pass that wrote it: the reach and the day correction share this one
    writer and one reverter, and since the reach added `entry_date` and
    `year` to `_WRITABLE` nothing else told their files apart, so
    `etl.regnalturnover --reach --revert --ledger data/aalt/reign_days.csv`
    put the reign days back to their rounded months -- 255 cells, exit 0,
    measured on a clone by the review that landed the reach -- and `--revert-days` would undo the reach. Raises
    before anything is read from the corpus or written anywhere."""
    foreign = sorted({r.get("proposed_by") for r in rows
                      if r.get("proposed_by") not in ("", None, owner)})
    if foreign:
        raise RuntimeError(
            f"{path or DAY_LEDGER} holds rows proposed by"
            f" {', '.join(foreign)}, not {owner}: a ledger is written and"
            " undone by the pass that wrote it. Nothing was read or written;"
            " pass the ledger of this correction.")


def day_proposals(conn: sqlite3.Connection) -> list[dict]:
    """The ledger a correction would write, every original included.

    Every table day the dating rule refutes, and every entry, volume and date
    confidence that refiling by the corrected days would change -- computed
    by `survey` itself over the corrected reigns, so the guard that keeps the
    year-early records is in the ledger's arithmetic and not beside it."""
    days = stated_days(conn)
    if not days["differ"]:
        return []
    rs = _corrected(conn, days["differ"])
    span = {m["id"]: m for m in rs}
    rows = [_row("monarchs", d["id"], d["code"], d["column"], d["stated"],
                 d["true"], f"the dating rule counts {d['code']}'s regnal"
                 f" years from {span[d['id']]['start']} and ends his reign"
                 f" {span[d['id']]['end']} (etl.aalt.reigns.reign_bounds)")
            for d in days["differ"]]
    s = survey(conn, rs)
    has_slug = "slug" in columns(conn, "entries")
    label = {}
    ids = list(s["moves"]) + list(s["unreigned"])
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        for eid, slug, date in conn.execute(
                f"SELECT id, {'slug' if has_slug else 'id'}, entry_date"
                f" FROM entries WHERE id IN ({', '.join('?' * len(chunk))})",
                chunk):
            label[eid] = (slug, date)
    for eid, (frm, to) in s["moves"].items():
        slug, date = label[eid]
        a, b = span.get(frm), span.get(to)
        was = (f"not {a['code']}'s ({a['start']} to {a['end']})" if a
               else "and it was filed under no reign the table holds")
        rows.append(_row("entries", eid, slug, "monarch_id", frm, to,
                         f"dated {date}, which is {b['code']}'s ({b['start']}"
                         f" to {b['end']}), {was}"))
    for eid in s["unreigned"]:
        slug, date = label[eid]
        rows.append(_row("entries", eid, slug, "date_confidence",
                         conn.execute("SELECT date_confidence FROM entries"
                                      " WHERE id=?", (eid,)).fetchone()[0],
                         "uncertain", f"dated {date}, which no reign holds by"
                         f" the corrected days"))
    if s["volumes"]:
        code = dict(conn.execute("SELECT id, volume_code FROM volumes"))
        for v in s["volumes"]:
            rows.append(_row("volumes", v["volume_id"], code[v["volume_id"]],
                             "monarch_id", v["from"], v["to"],
                             f"{v['n']} of its {v['of']} dated entries are"
                             f" {span[v['to']]['code']}'s by the corrected"
                             f" days"))
    return _sorted(rows)


def _key(r: dict) -> tuple:
    """What a ledger row is ABOUT: one cell of one named row."""
    return (r["table"], r["slug"], r["column"])


def _sorted(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (_ORDER.get(r["table"], 9),
                                       int(r["row_id"]), r["slug"],
                                       r["column"]))


def _as_written(v) -> str:
    """A corpus value as a ledger cell holds it, NULL as ""."""
    return "" if v is None else str(v)


def _cell(r: dict, side: str):
    cast = _WRITABLE[(r["table"], r["column"])]
    raw = r[side]
    return None if raw in ("", None) else cast(raw)


def read_day_ledger(path: str | None = None) -> list[dict]:
    """The ledger's rows, each one checked as it is read.

    A ledger is a CSV a person can edit, so nothing in it is trusted to name
    a table or to sort: a row with no integer `row_id`, or naming a column
    this correction does not write, is an error HERE, before any command has
    written anything. The review of the first version found the alternative:
    a line of commas let a revert commit to the corpus and only then fail
    sorting the file, leaving a ledger that said `acted` over a corpus that
    had been put back."""
    path = path or DAY_LEDGER
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    for i, r in enumerate(rows, start=2):
        try:
            int(r.get("row_id") or "")
        except ValueError:
            raise ValueError(f"{path} line {i}: row_id {r.get('row_id')!r} is"
                             " not an integer") from None
        if (r.get("table"), r.get("column")) not in _WRITABLE:
            raise ValueError(f"{path} line {i}: {r.get('table')}."
                             f"{r.get('column')} is not a column this"
                             " correction writes")
    return rows


def save_day_ledger(rows: list[dict], path: str | None = None) -> int:
    """Write exactly these rows, sorted, through a neighbour and a rename."""
    path = path or DAY_LEDGER
    out = _sorted(rows)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=DAY_FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in DAY_FIELDS} for r in out)
    os.replace(tmp, path)
    return len(out)


def _named_by(conn: sqlite3.Connection, table: str) -> str:
    """The column a row of `table` is found by. A fixture with no slug on
    its entries falls back to the id, which is then all a row has."""
    col = _NAMED_BY[table]
    return col if col in columns(conn, table) else "id"


def _holds(conn: sqlite3.Connection, r: dict) -> str:
    """What THIS corpus holds in the cell a ledger row is about.

    `new`, `old`, `neither`, or `gone` when the corpus has no such row (or
    more than one). This is what a row's status is read from, and the file's
    own status column is not: the repository's ledger says `acted` because
    the served corpus was corrected, and that is a fact about that corpus,
    not about a snapshot, the origin's copy, or a corpus whose ledger write
    failed after its commit."""
    by = _named_by(conn, r["table"])
    got = conn.execute(f"SELECT {r['column']} FROM {r['table']}"
                       f" WHERE {by}=?", (r["slug"],)).fetchall()
    if len(got) != 1:
        return "gone"
    have = _as_written(got[0][0])
    return "new" if have == r["new"] else "old" if have == r["old"] \
        else "neither"


def _write(conn: sqlite3.Connection, rows: list[dict], side: str) -> None:
    """Put one side of each row in, by the row's name. No commit."""
    for r in rows:
        conn.execute(f"UPDATE {r['table']} SET {r['column']}=?"
                     f" WHERE {_named_by(conn, r['table'])}=?",
                     (_cell(r, side), r["slug"]))


def correct_days(conn: sqlite3.Connection, proposals: list[dict],
                 path: str | None = None, decided_by: str = PROPOSER) -> int:
    """Write this corpus's own `proposals`, every original on disk first.

    `proposals` is `day_proposals(conn)`: derived from this corpus a moment
    ago, so each row's `old` is what the corpus holds. They are merged into
    the ledger at `path` and SAVED before the corpus is touched; then the
    corpus is written in one transaction; then the rows are marked `acted`.
    Returns how many cells were written. `write_cells` is the whole of it."""
    return write_cells(conn, proposals, path, decided_by)


def write_cells(conn: sqlite3.Connection, proposals: list[dict],
                path: str | None = None, decided_by: str = PROPOSER,
                withdrawn: str = WITHDRAWN, undo: str = "--revert-days",
                write: bool = True, keep: frozenset = frozenset(),
                owner: str = PROPOSER) -> int:
    """Write any cell ledger's `proposals`, every original on disk first.

    The day correction's writer, and since 2026-10-02 `etl.regnalturnover
    --reach`'s too: one writer, because the four faults the review of the day
    correction found were all in this function's first version, and a second
    copy of it would have to find them again. `withdrawn` is the note a row
    nothing proposes any more is given, `undo` the command named when the
    file already holds another original, and `write=False` saves the
    originals and stops, which is `--write-ledger`.

    `keep` names the rows (by slug) this run could not JUDGE: a `proposed`
    one among them is left exactly as it is, neither written nor withdrawn.
    A run that is not proposing a row has not refused it when its evidence
    was out of reach -- the reach reads a page from a cache one machine
    holds, and on any other a missing page would otherwise withdraw every
    row a revert had left `proposed`, under a note saying the page no
    longer prints the year (2026-10-03). `owner` is the pass whose ledger
    this is; a file holding another pass's rows is refused (`_owned_by`).

    The ledger's status column is reconciled against the corpus rather than
    believed. A row the file calls `proposed` whose `new` the corpus already
    holds is `acted` -- the commit landed and the second save did not -- and
    is never withdrawn. A row the file calls `acted` whose `old` this corpus
    holds was acted on ANOTHER copy; the same proposal from this corpus
    carries the same original, so it is applied here and the one row serves
    both. What cannot share a file is two different originals for one cell:
    if the ledger holds a live row for a cell this corpus would correct from
    some OTHER value, nothing is written and the error says to revert first
    or give the second correction a ledger of its own."""
    ledger = read_day_ledger(path)
    _owned_by(ledger, owner, path)
    have = {_key(r): r for r in ledger}
    clash = []
    for p in proposals:
        prev = have.get(_key(p))
        if (prev and prev.get("status") == "acted"
                and (prev["old"], prev["new"]) != (p["old"], p["new"])):
            clash.append(f"{p['table']} {p['slug']} {p['column']}: the ledger"
                         f" records {prev['old']!r} -> {prev['new']!r}, this"
                         f" corpus would go {p['old']!r} -> {p['new']!r}")
    if clash:
        raise RuntimeError(
            f"{len(clash)} of {len(proposals)} cells already have another"
            f" original on record in {path or DAY_LEDGER}, and one file"
            f" cannot keep both. Nothing was written. Run {undo}"
            " first, or pass --ledger <a new file> for this correction:\n  "
            + "\n  ".join(clash[:10]))
    todo = [dict(p, status="proposed") for p in proposals]
    doing = {_key(p) for p in todo}
    rows = list(todo)
    for r in ledger:
        if _key(r) in doing:
            continue                     # the same cell, the same original
        r = dict(r)
        if r.get("status") == "proposed":
            if _holds(conn, r) == "new":
                r["status"] = "acted"    # written, and the ledger never said
                r["decided_by"] = r.get("decided_by") or decided_by
            elif r.get("slug") not in keep:
                r["status"] = "withdrawn"
                r["note"] = withdrawn
        rows.append(r)
    bad = [f"{r['table']} {r['slug']} {r['column']}: ledger says"
           f" {r['old']!r}, corpus {_holds(conn, r)}"
           for r in todo if _holds(conn, r) != "old"]
    if bad:
        raise RuntimeError(
            f"{len(bad)} of {len(todo)} rows record an original the corpus no"
            " longer has, so this could not be undone. Refusing to write:\n  "
            + "\n  ".join(bad[:10]))
    if rows != ledger:
        save_day_ledger(rows, path)      # the originals, before the write
    if not todo or not write:
        return 0
    try:
        _write(conn, todo, "new")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    for r in todo:
        r["status"] = "acted"
        r["decided_by"] = decided_by
    save_day_ledger(rows, path)
    return len(todo)


# Ledgers whose pass runs AFTER the others and may write over a cell one of
# them wrote. `etl.collapsedday` gives an act the day printed beside it, and
# 567 of the acts it would move had been re-dated by a year already (512 by
# the head repair, 13 by the reach, 42 by the reign pass, measured by the
# review of 2026-10-04): their ledgers' `new` date is the year repaired and
# the day still another act's. Without this, each earlier gate read the later
# write as a rebuild that undid it, and failed with a remedy that cannot
# clear it. `etl.placelink --relink` is later than `etl.collapsedday --places`
# in the same way: `patent-ia_calendarpatentr01britgoog-01278` was given the
# printed reading `Yer` and with it Wye, and the relink that moves `Yer` to
# York writes over the place ledger's `new` link (2026-10-07).
# `etl.regnalturnover --range` is later than `etl.collapsedday` the same way
# (2026-11-21): reading in printed order, it re-dates 26 acts of CPR 1232-47
# whose day that pass moved, so it writes over the day ledger's `new` date;
# and it lifts `etl.sequence --only`'s mark from `-03266`, whose year it
# repairs, so it writes over the marks ledger's `new` confidence.
# `etl.regnalturnover --iowa` is later in the same two ways (2026-11-23): it
# lifts the marks of the Iowa rows whose year it gives (five of them), and it
# had already re-dated `patent-ia_iowa_h3v3-01616` a year after
# `etl.julianleap` dated its repaired margin day (`Aug. 80.`, 30 August
# 1243), which that ledger read as a third value nothing recorded.
# `etl.collapsedday` is later than the marks ledger too since step 2 of the
# head-stripped reading (2026-12-06): it lifts a `read on its scan:` mark
# whose reading is the day it writes (`-03070`, `collapsedday.lifts_scan_mark`).
LATER_LEDGERS = (os.path.join(ROOT, "data", "aalt", "collapsed_day_dates.csv"),
                 os.path.join(ROOT, "data", "aalt", "place_relinks.csv"),
                 os.path.join(ROOT, "data", "aalt", "regnal_range_heads.csv"),
                 os.path.join(ROOT, "data", "aalt", "iowa_heads_redated.csv"),
                 # a writ read twice dates a row etl.regnalbetween gave the
                 # year of the rows either side, and clears its mark
                 os.path.join(ROOT, "data", "aalt", "writ_dates_read_again.csv"),
                 # the day printed beside an Iowa act, read on its crop,
                 # replaces the act above's day and lifts a by-name mark
                 # against it (etl.regnalturnover --iowa-day, 2026-11-28)
                 os.path.join(ROOT, "data", "aalt", "iowa_own_days.csv"),
                 # a fine-roll volume's text read again past its wanting
                 # rolls re-dates rows whose year the 9 November write
                 # counted from the stuck date, and recounts or clears it
                 # (etl.wantingrolls, 2026-11-28)
                 os.path.join(ROOT, "data", "aalt", "wanting_rolls_dates.csv"),
                 # a date carried from a row's second reading turns the year
                 # etl.regnalbetween gave from the rows either side (mark 2)
                 # into the year its date falls in (mark 1), as
                 # etl.regnalfromdate counts it (etl.twindate, 2026-12-06)
                 os.path.join(ROOT, "data", "aalt", "twin_dates.csv"),
                 # the Rotuli Chartarum's roll headings re-date four runs
                 # whose regnal year etl.regnalfromdate counted from the
                 # carried dates, and clear the mark: the heading states it
                 # (etl.rollheadingyears, 2026-12-08)
                 os.path.join(ROOT, "data", "aalt", "roll_heading_years.csv"),
                 # the first charter of 5 John's roll, which the roll heading
                 # pass graded uncertain under the 2 John carried to it, read
                 # on its scan and dated (etl.regnalturnover --ascension,
                 # 2026-12-14)
                 os.path.join(ROOT, "data", "aalt",
                              "john_ascension_dates.csv"),
                 # a dorse row read a year late on its scan, which a by-name
                 # mark graded uncertain and etl.regnalbetween gave the year
                 # of the rows either side (mark 2), dated by the face of its
                 # own membrane: the mark lifted, the year counted (mark 1)
                 # (etl.regnalturnover --dorse, 2026-12-15)
                 os.path.join(ROOT, "data", "aalt", "dorse_face_dates.csv"),
                 # a charter of the Rotuli Chartarum the parser cut in two at
                 # a false day, which etl.regnalbetween gave the year of the
                 # rows either side (mark 2), dated by its other half: the
                 # year its other half states, the mark cleared
                 # (etl.regnalturnover --cut, 2026-12-15)
                 os.path.join(ROOT, "data", "aalt", "cut_charter_dates.csv"),
                 # an inquisition dated "as above" takes the regnal year the
                 # record it refers to states, and clears a mark
                 # etl.regnalbetween left (etl.writdate --as-above,
                 # 2026-12-15)
                 os.path.join(ROOT, "data", "aalt", "ipm_years_as_above.csv"),
                 # an inquisition takes the regnal year its own dating clause
                 # prints, and clears a mark etl.regnalbetween left
                 # (etl.writdate --own-clause, 2026-12-15)
                 os.path.join(ROOT, "data", "aalt", "ipm_years_own_clause.csv"))


def _written_over(conn: sqlite3.Connection, path: str,
                  later: tuple | None = None,
                  keys: set | None = None) -> dict:
    """{(table, slug, column): the later ledger's row} for every cell a later
    pass wrote over THIS ledger's value and this corpus still holds as the
    later pass wrote it. Read off the corpus, as every status here is.

    `keys` limits it to the cells the asking ledger holds: a later ledger's
    row about any other cell can never be one this ledger's value was written
    over, and asking the corpus about it reads a table the asking corpus may
    not have (a variant row of the relink, in a fixture with no variants)."""
    out: dict = {}
    for other in (LATER_LEDGERS if later is None else later):
        if os.path.abspath(other) == os.path.abspath(path) \
                or not os.path.exists(other):
            continue
        for r in read_day_ledger(other):
            if keys is not None and _key(r) not in keys:
                continue
            if r.get("status") != "withdrawn" and _holds(conn, r) == "new":
                out[_key(r)] = r
    return out


def entries_held(conn: sqlite3.Connection, path: str,
                 later: tuple | None = None) -> dict:
    """What THIS corpus holds of every entry a cell ledger settled.

    -> {"entries": n the corpus holds, "written": [...], "unwritten": [...],
    "drifted": [...], "absent": n, "written_over": [...]}. One entry is its
    cells together: written when the corpus holds every cell's `new`,
    unwritten when it holds an `old` of one, drifted when it holds a third
    value -- a rebuild that re-read the volume, or a pass nothing records. A
    cell a LATER pass's ledger wrote over from exactly this ledger's `new`
    (`LATER_LEDGERS`, read when called, so a test or a gate can point it
    elsewhere) counts as written whatever it now holds, this ledger's own
    `old` included, and the entry is named in `written_over` as well, so the
    gate can say so. A slug this corpus does
    not hold at all is counted apart, because that is some other corpus, not
    one the repair touched. Read off the corpus, never the file's status
    column. The reach wrote it (`etl.regnalturnover.reach_held`); the head
    repair asks it too."""
    by_slug: dict = collections.defaultdict(list)
    for r in read_day_ledger(path):
        if r.get("status") != "withdrawn":
            by_slug[r["slug"]].append(r)
    over = _written_over(conn, path, later,
                         {_key(r) for cells in by_slug.values() for r in cells})
    out = {"entries": 0, "written": [], "unwritten": [], "drifted": [],
           "absent": 0, "written_over": []}
    for slug, cells in sorted(by_slug.items()):
        held = set()
        for r in cells:
            h = _holds(conn, r)
            # "old" too: the later pass can write a cell BACK to what this
            # one replaced. The reach moved six acts of 1 Edward III from 1327
            # to 1328 by the January day they carried; given the December day
            # printed beside them (leaf 215 of CPR 1327-30 prints `1327.` over
            # `Dec. 28.`) they are 1327 again, and the reach's gate read its
            # own original and failed (the second review, 2026-10-04).
            if h in ("neither", "old") and (o := over.get(_key(r))) \
                    and o["old"] == r["new"]:
                h = "new"
                if slug not in out["written_over"]:
                    out["written_over"].append(slug)
            held.add(h)
        if "gone" in held:
            out["absent"] += 1
            continue
        out["entries"] += 1
        key = ("written" if held == {"new"} else
               "drifted" if "neither" in held else "unwritten")
        out[key].append(slug)
    return out


def revert_days(conn: sqlite3.Connection,
                path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original the day correction wrote. `revert_cells`."""
    return revert_cells(conn, path)


def revert_cells(conn: sqlite3.Connection, path: str | None = None,
                 owner: str = PROPOSER,
                 leave: dict | None = None) -> tuple[int, list[str]]:
    """Put back every original this corpus still holds the correction of.

    Any cell ledger's: the day correction's, and `etl.regnalturnover
    --reach`'s, which moves an entry's date, year and king through
    `write_cells` and comes back out through here.

    -> (cells restored, the rows left alone and why). A row is restored when
    the corpus holds exactly what the correction wrote, whatever the file's
    status says (a correction whose ledger write failed is still reverted).
    A row the corpus has since moved to some third value is a later pass's
    work: it is left alone, kept `acted`, and NAMED, because writing the
    original over it would be a second fault and refusing the whole revert
    for it -- as the first version did -- left the table's days impossible to
    put back through the tool. A `withdrawn` row was never written and is
    never restored. Raises if there is no ledger to read, or if `owner`
    did not write it (`_owned_by`).

    `leave` is {(table, slug): why} for rows the calling pass knows must
    not go back although the corpus still holds what it wrote: they are
    kept `acted` and NAMED with that reason. `etl.placelink --relink` needs
    it because its link is right only for the reading it was judged on: if
    an earlier pass's revert has since put an act's own reading back, the
    relink's old link would give that reading another place (the review of
    2026-10-08: `Yor` on Wye)."""
    path = path or DAY_LEDGER
    if not os.path.exists(path):
        raise RuntimeError(f"no ledger at {path}: nothing records what a"
                           " correction changed, so nothing can be put back")
    rows = read_day_ledger(path)
    _owned_by(rows, owner, path)
    todo, skipped = [], []
    for r in rows:
        if r.get("status") == "withdrawn":
            continue
        held = _holds(conn, r)
        why_not = (leave or {}).get((r["table"], r["slug"]))
        if held == "new" and why_not:
            r["note"] = f"not put back: {why_not}"
            skipped.append(f"{r['table']} {r['slug']} {r['column']}:"
                           f" {r['note']}")
        elif held == "new":
            todo.append(r)
        elif held == "old":
            r["status"], r["decided_by"] = "proposed", ""
        elif held == "neither" and r.get("status") == "acted":
            now = conn.execute(
                f"SELECT {r['column']} FROM {r['table']}"
                f" WHERE {_named_by(conn, r['table'])}=?",
                (r["slug"],)).fetchone()[0]
            r["note"] = (f"not put back: the corpus holds"
                         f" {_as_written(now)!r}, not the {r['new']!r} the"
                         f" correction wrote")
            skipped.append(f"{r['table']} {r['slug']} {r['column']}:"
                           f" {r['note']}")
    try:
        _write(conn, todo, "old")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    for r in todo:
        r["status"], r["decided_by"], r["note"] = "proposed", "", ""
    save_day_ledger(rows, path)
    return len(todo), skipped


COMPANIONS = """
Run these next. The facet counts by king are precomputed, and a volume whose
king moved advertises him in its title.

    python3 -m etl.precompute <db>              # the facet counts by king
  and re-derive the volume aggregates (etl.db.recount_stored_totals +
  stamp_corpus) if any volume followed its entries.
"""


def _plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def _warn_if_rounded(conn: sqlite3.Connection) -> None:
    days = stated_days(conn)
    if days["differ"]:
        d = days["differ"][0]
        print(f"WARNING: the monarchs table states"
              f" {_plural(len(days['differ']), 'reign day', 'reign days')}"
              f" the dating rule does not (first: {d['code']} {d['column']}"
              f" {d['stated']}, not {d['true']}), so this files by days the"
              f" dates were not counted from: run --correct-days",
              file=sys.stderr)


def _name_the_kept(conn: sqlite3.Connection, kept: list[int]) -> None:
    """Every kept entry, by name. A count alone left the 67 recorded nowhere
    a later pass could read them from, and they are that pass's work."""
    if not kept:
        return
    code = dict(conn.execute("SELECT id, short_code FROM monarchs"))
    by = "slug" if "slug" in columns(conn, "entries") else "id"
    print("  kept under the king their own regnal year names; their date is"
          " a year early at its turnover, which etl.regnalturnover re-dates:",
          file=sys.stderr)
    for i in range(0, len(kept), 500):
        chunk = kept[i:i + 500]
        for slug, date, regnal, mid in conn.execute(
                f"SELECT {by}, entry_date, regnal_year, monarch_id"
                f" FROM entries WHERE id IN ({', '.join('?' * len(chunk))})"
                f" ORDER BY volume_id, id", chunk):
            print(f"  kept  {slug}  {date}  regnal {regnal}"
                  f" {code.get(mid, mid)}", file=sys.stderr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.refile", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db")
    act = ap.add_mutually_exclusive_group()
    act.add_argument("--apply", action="store_true",
                     help="refile every dated record by the table's days")
    act.add_argument("--correct-days", action="store_true",
                     help="write the dating rule's first and last days into"
                          " the monarchs table, every original in the ledger"
                          " first, and refile by them")
    act.add_argument("--revert-days", action="store_true",
                     help="put back every original the correction changed")
    ap.add_argument("--ledger", default=None,
                    help=f"the day correction's ledger (default {DAY_LEDGER})")
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    path = args.ledger or DAY_LEDGER
    try:
        if args.correct_days:
            return _correct_from_the_command(conn, path)
        if args.revert_days:
            return _revert_from_the_command(conn, path)
    except (RuntimeError, ValueError) as exc:
        print(f"etl.refile: {exc}", file=sys.stderr)
        return 1
    finally:
        if args.correct_days or args.revert_days:
            conn.close()
    _warn_if_rounded(conn)
    codes = {m["id"]: m["code"] for m in reigns(conn)}
    s = refile(conn, apply=args.apply)
    for (a, b), n in s["entries"].most_common(12):
        print(f"  {codes.get(a, a)} -> {codes.get(b, b)}  {n}", file=sys.stderr)
    for v in s["volumes"]:
        code = conn.execute("SELECT volume_code FROM volumes WHERE id = ?",
                            (v["volume_id"],)).fetchone()[0]
        print(f"  volume {code}: {codes.get(v['from'])} -> {codes.get(v['to'])}"
              f" ({v['n']}/{v['of']} entries)", file=sys.stderr)
    _name_the_kept(conn, s["kept"])
    conn.close()
    return 0


def _correct_from_the_command(conn: sqlite3.Connection, path: str) -> int:
    """`--correct-days`. Non-zero unless the table then states every day."""
    todo = day_proposals(conn)
    n = correct_days(conn, todo, path)
    by = collections.Counter((r["table"], r["column"]) for r in todo)
    days = by[("monarchs", "reign_start")] + by[("monarchs", "reign_end")]
    vols = by[("volumes", "monarch_id")]
    left = survey(conn)
    print(f"{_plural(days, 'reign day', 'reign days')} corrected,"
          f" {_plural(by[('entries', 'monarch_id')], 'entry', 'entries')}"
          f" refiled,"
          f" {_plural(by[('entries', 'date_confidence')], 'date', 'dates')}"
          f" marked uncertain, {_plural(vols, 'volume', 'volumes')}"
          f" refiled after {'its' if vols == 1 else 'their'} entries,"
          f" {_plural(len(left['kept']), 'entry', 'entries')} kept under"
          f" the king their own regnal year names; {n} cells written and"
          f" every original in {path}. By the corrected days"
          f" {_plural(left['n_entries'], 'entry is', 'entries are')} left"
          f" to refile.", file=sys.stderr)
    _name_the_kept(conn, left["kept"])
    still = stated_days(conn)["differ"]
    if still or left["n_entries"]:
        # The gate names this command as its repair, so it may not exit 0
        # over a table it has left rounded.
        d = still[0] if still else None
        print("etl.refile: NOT corrected: "
              + (f"{_plural(len(still), 'reign day', 'reign days')} still"
                 f" not the dating rule's (first: {d['code']} {d['column']}"
                 f" {d['stated']}, not {d['true']})" if still else
                 f"{left['n_entries']} entries still to refile"),
              file=sys.stderr)
        return 1
    if n:
        print(COMPANIONS, file=sys.stderr)
    return 0


def _revert_from_the_command(conn: sqlite3.Connection, path: str) -> int:
    """`--revert-days`. Non-zero when nothing was put back or a row was left."""
    n, skipped = revert_days(conn, path)
    print(f"{n} originals put back from {path}", file=sys.stderr)
    for line in skipped:
        print(f"  left alone  {line}", file=sys.stderr)
    if skipped:
        print(f"etl.refile: {_plural(len(skipped), 'row was', 'rows were')}"
              " moved by a later pass and left as that pass wrote"
              f" {'it' if len(skipped) == 1 else 'them'}", file=sys.stderr)
        return 1
    if not n:
        print(f"etl.refile: nothing to put back: no row of {path} is acted"
              " on this corpus", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
