"""Verification suite (PRD §10). Run:

    python3 -m etl.verify data/rolls.db [--source REF]

Exits non-zero if any REQUIRED check fails. Writes a human spot-check sample
to data/spot_check_sample.md.
"""

from __future__ import annotations

import argparse
import csv
import os
import random
import re
import sqlite3

from etl import canonical
from etl.db import connect as db_connect
from etl.regnalfromdate import stated_regnal_sql
import sys
from collections import Counter, defaultdict

from .config import MONARCHS
from .parsing import reign_window
from .textnorm import normalize_for_match, text_hash
from .urls import deproxy

PASS, FAIL, WARN = "PASS", "FAIL", "WARN"


class Checks:
    def __init__(self):
        self.results: list[tuple[str, str, str]] = []
        self.failed = False

    def add(self, status: str, name: str, detail: str = ""):
        self.results.append((status, name, detail))
        if status == FAIL:
            self.failed = True
        print(f"[{status}] {name}" + (f" — {detail}" if detail else ""), flush=True)


def check_urls(db, ck: Checks):
    # global: no internal proxy host may ever leak into a public source_url
    n_proxy = db.execute(
        "SELECT COUNT(*) FROM entries WHERE source_url LIKE '%proxy.example.org%'").fetchone()[0]
    ck.add(PASS if n_proxy == 0 else FAIL, "source_url contains no proxy host",
           f"{n_proxy} URLs with a proxy host")
    # per-source: each source's canonical URL must point at that source's host
    host_rule = {
        "ref": "https://reference.example.org/%",
        "ia": "https://archive.org/%",
        "uiowa": "%uiowa.edu/%",
        "hathitrust": "https://babel.hathitrust.org/%",
    }
    for src, like in host_rule.items():
        n = db.execute(
            "SELECT COUNT(*) FROM entries WHERE source=? AND source_url NOT LIKE ?",
            (src, like)).fetchone()[0]
        total = db.execute("SELECT COUNT(*) FROM entries WHERE source=?",
                           (src,)).fetchone()[0]
        if total:
            ck.add(PASS if n == 0 else FAIL,
                   f"source_url host correct for source='{src}'",
                   f"{n}/{total} off-host")
    # any source value outside the known set is a bug
    from etl.migrate_multisource import VALID_SOURCES
    n_unknown = db.execute(
        "SELECT COUNT(*) FROM entries WHERE source NOT IN"
        f" ({','.join('?' * len(VALID_SOURCES))})", VALID_SOURCES).fetchone()[0]
    ck.add(PASS if n_unknown == 0 else FAIL, "entries.source in known set",
           f"{n_unknown} unknown")


def check_column_integrity(db, ck: Checks):
    n_loc = db.execute(
        "SELECT COUNT(*) FROM entries WHERE raw_location_text IS NOT NULL AND "
        "(LENGTH(raw_location_text) >= 80 OR raw_location_text LIKE '%' || CHAR(10) || '%')"
    ).fetchone()[0]
    n_date = db.execute(
        "SELECT COUNT(*) FROM entries WHERE raw_date_text IS NOT NULL AND "
        "(LENGTH(raw_date_text) >= 120 OR raw_date_text LIKE '%' || CHAR(10) || '%')"
    ).fetchone()[0]
    n_feast = db.execute(
        "SELECT COUNT(*) FROM entries WHERE feast_day IS NOT NULL AND LENGTH(feast_day) >= 60"
    ).fetchone()[0]
    ok = n_loc == 0 and n_date == 0 and n_feast == 0
    ck.add(PASS if ok else FAIL, "no entry-text fragments in date/location/feast columns",
           f"loc:{n_loc} date:{n_date} feast:{n_feast}")


def check_reign_bounds(db, ck: Checks):
    """A record's date must sit inside the reign it is filed under.

    True of a Patent Roll of Edward I, where the reign is the book's own
    subject and a date outside it is a misread numeral. NOT true of a series
    the crown did not issue: `etl.itemtypes.NON_CROWN_SERIES` says a papal
    letter "falls inside a reign without being an act of it", and the site
    says the same to readers on /coverage — "the reign beside them is only
    there to place them in English time". The Calendar of Entries in the
    Papal Registers opens with Innocent III in 1198, eighteen years before
    the earliest reign this corpus enumerates, and 112 of its letters are
    dated there. Asked of them, this check was asking whether a finding aid
    agreed with a fact, and the answer means nothing either way.

    So the crown's records are judged by the crown's reigns and the rest by
    the corpus's own span, which is a weaker claim but still a real one: a
    papal letter dated 1001 is the fabrication `etl.db._outside_the_reigns`
    exists for, and it fails here too. Both counts are reported, and the
    second reports how many rows it SAW as well as how many it refused,
    because a series filter that stops matching would otherwise read as a
    pass. `etl.db` and `etl.refile` carry the same correction."""
    from etl.db import (NON_CROWN_FLOOR, _FALLBACK_SPAN, columns,
                        table_exists)
    from etl.itemtypes import NON_CROWN_SERIES
    codes = tuple(sorted(NON_CROWN_SERIES))
    holes = ", ".join("?" * len(codes))
    # A fixture with no series column cannot tell the two apart, so every
    # record is judged by the reigns. That is the conservative direction: it
    # fails more, never less.
    seriesed = (table_exists(db, "roll_types")
                and "roll_type_id" in columns(db, "entries"))
    crown_only = (f" AND e.roll_type_id NOT IN (SELECT id FROM roll_types"
                  f" WHERE code IN ({holes}))") if seriesed else ""
    bad_total = 0
    details = []
    for code in MONARCHS:
        lo, hi = reign_window(code)
        n = db.execute(
            "SELECT COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id "
            "WHERE m.short_code = ? AND e.entry_date IS NOT NULL "
            "AND (e.entry_date < ? OR e.entry_date > ?) "
            "AND e.date_confidence != 'uncertain'" + crown_only,
            (code, lo, hi) + (codes if seriesed else ()),
        ).fetchone()[0]
        if n:
            bad_total += n
            details.append(f"{code}:{n}")
    ck.add(PASS if bad_total == 0 else FAIL,
           "entry_date within reign bounds (+/-1 regnal year) or flagged uncertain",
           "; ".join(details) if details else "all within bounds")
    if not seriesed:
        return

    # The ceiling is the last reign the corpus HOLDS, read off the monarchs
    # table the way `etl.db._outside_the_reigns` reads it -- not off
    # `etl.config.MONARCHS`, which carries four reigns and stops at Edward III
    # while the corpus runs to Henry VII. Its fallback is that function's own
    # `_FALLBACK_SPAN` and not a second copy of 1509: the two must agree, or
    # the gate would pass a date the repair had just withdrawn.
    ceiling = _FALLBACK_SPAN[1]
    try:
        row = db.execute("SELECT CAST(substr(MAX(reign_end), 1, 4) AS INT)"
                         " FROM monarchs").fetchone()
        ceiling = (row and row[0]) or ceiling
    except sqlite3.OperationalError:     # a fixture whose monarchs have no end
        pass
    row = db.execute(
        f"SELECT COUNT(*), SUM(CAST(substr(e.entry_date, 1, 4) AS INT)"
        f" NOT BETWEEN {NON_CROWN_FLOOR} AND {ceiling})"
        f" FROM entries e WHERE e.entry_date IS NOT NULL"
        f" AND e.roll_type_id IN (SELECT id FROM roll_types"
        f"                        WHERE code IN ({holes}))", codes,
    ).fetchone()
    seen, bad = (row[0] or 0), (row[1] or 0)
    ck.add(PASS if bad == 0 else FAIL,
           f"every dated record the crown did not issue sits in the corpus's"
           f" own span ({NON_CROWN_FLOOR} to {ceiling})",
           f"{bad} of {seen} dated {'/'.join(codes)} records outside it"
           if bad else f"{seen} dated {'/'.join(codes)} records, all inside")


def check_every_reign_begins_on_the_day_its_years_count_from(db, ck: Checks):
    """The `monarchs` table states each reign's first and last day as the
    dating rule counts them.

    Every date in the corpus was computed from `etl.aalt.reigns`' accession
    days, and every record is FILED by the table: `etl.refile` asks it which
    king reigned on a day, and `/king/<code>` prints it. On 2026-10-02 the two
    disagreed for every reign from Richard II on -- the table had the first of
    the accession month and 31 December of the last year -- so 307 entries
    sat under a king before his accession and `/king/ric2` read "Reigned 1
    June 1377 to 31 December 1399". This asks `etl.refile.stated_days`, the
    function the repair itself runs, so the gate and the repair cannot come
    to hold different opinions about one day. It says how many reigns it
    compared, and it does not pass what it could not judge: a table with no
    days to compare is a WARN, and so is a row whose code no table in the
    code knows -- `RIC2` for `ric2` -- because `etl.refile` files by that
    row's days whether or not anything here can vouch for them."""
    from etl.refile import stated_days
    got = stated_days(db)
    name = "every reign begins and ends on the day its regnal years count from"
    unknown = (f"{len(got['unknown'])} the code does not know"
               f" ({', '.join(got['unknown'])})" if got["unknown"] else "")
    if not got["compared"]:
        ck.add(WARN, name, "no reign with days to compare"
               + (f"; {unknown}" if unknown else ""))
        return
    seen = (f"{got['compared']} reigns compared"
            + (f", {unknown}" if unknown else ""))
    bad = got["differ"]
    if bad:
        ck.add(FAIL, name,
               f"{len(bad)} of {2 * got['compared']} days the table states"
               f" are not the dating rule's, {seen}: "
               + "; ".join(f"{d['code']} {d['column']} {d['stated']}, not"
                           f" {d['true']}" for d in bad[:4])
               + ". Run python3 -m etl.refile <db> --correct-days")
    elif unknown:
        ck.add(WARN, name,
               f"all {2 * got['compared']} days that could be compared"
               f" agree, {seen}: records are still filed by those reigns'"
               f" days, and nothing here can say whether they are right")
    else:
        ck.add(PASS, name, f"all {2 * got['compared']} days agree, {seen}")


def check_every_volume_was_offered_to_the_scan_detector(db, ck: Checks,
                                                        nominations=None):
    """Every volume must have been SHOWN to the duplicate-scan detector.

    WHY. On 11 October 2026 three scans of one papal book were each
    counted in full -- `0001unse` and `01lond` share 77.2% of their
    readings' opening words, `whbl` and `02lond` 74.5% -- while a fourth
    scan of the same series WAS collapsed at 77.7%. That looked like a
    detector misjudging near-identical evidence. It was not. The three
    were never compared with anything.

    THE CHAIN, because it is long and nothing along it says how far it
    reached. `etl.identity` detects nothing: `canonical_readings()` reads
    `entry_rereadings`, which `etl.aalt.rereadings` writes from the volume
    PAIRS that `etl.aalt.pickscan` nominated, and those nominations live in
    `data/aalt/scan_duplicates.csv`. **A volume absent from that file is
    never compared, so it can never be marked**, and the corpus goes on
    reporting its 92,327 second readings with no statement of how much of
    itself that number was computed over.

    Measured when this check was written: the file named 121 of 183
    volumes, so **62 volumes and 173,630 entries -- 29.7% of the corpus --
    had never been examined**, and two whole series, charter and liberate,
    had never been looked at once. The file was last written 2026-08-22;
    everything ingested since was invisible.

    This FAILS loudly rather than warning, and it can go green: re-running
    `etl.aalt.pickscan` over the whole corpus clears it. It reports how
    many volumes it could see as well as how many are missing, because a
    corpus with no volumes and a corpus fully covered both give zero.
    """
    import csv as _csv
    from pathlib import Path as _Path
    from etl.db import table_exists
    if not table_exists(db, "volumes"):
        return
    nominations = _Path(nominations) if nominations is not None \
        else _Path("data/aalt/scan_duplicates.csv")
    if not nominations.exists():
        ck.add(WARN, "every volume was offered to the scan detector",
               f"{nominations} is not on disk, so coverage cannot be judged")
        return
    seen = set()
    with nominations.open(newline="") as fh:
        for row in _csv.DictReader(fh):
            ident = (row.get("identifier") or "").strip()
            if ident:
                seen.add(ident)
    have = [c for (c,) in db.execute(
        "SELECT volume_code FROM volumes WHERE volume_code IS NOT NULL")]
    missing = sorted(set(have) - seen)
    if not have:
        ck.add(WARN, "every volume was offered to the scan detector",
               "no volumes in this corpus")
        return
    if missing:
        rolls = sorted({(c.split("/", 1)[0] if "/" in c else "?")
                        for c in missing})
        ck.add(FAIL, "every volume was offered to the scan detector",
               f"{len(missing)} of {len(have)} volumes never compared"
               f" ({', '.join(rolls)}) — a volume absent from"
               f" {nominations} is never marked as a second scan."
               f" Repair: re-run etl.aalt.pickscan over the whole corpus,"
               f" then etl.aalt.rereadings and etl.identity")
    else:
        ck.add(PASS, "every volume was offered to the scan detector",
               f"all {len(have)} volumes are named in {nominations}")


def check_a_volume_advertises_the_span_it_holds(db, ck: Checks):
    """A volume's stored span must be the span of the entries inside it.

    `volumes.date_range_start/end` and the year pair printed inside
    `volumes.title` are both aggregates of the volume's own entries, and both
    are STORED, so any pass that moves a date leaves them behind. It has
    happened in both directions. `repair_impossible_dates` withdrew dates and
    left six volumes advertising years their entries no longer had, one of
    them "1001 to 1594" over entries running 1202 to 1508
    (`etl.db.recount_stored_totals`). Then `repair_dates_below_the_reigns`
    restored 109 papal dates on 2026-09-29 and four volumes went on saying
    1199 over entries beginning 1198-04-24.

    The second is why a repair was not enough on its own. Both the repair and
    its recount are in `docs/REBUILD_ORDER.md`'s "close the books" step, in
    that order -- but the repair was run alone against the served corpus, and
    NOTHING SAID SO. `web/routes/dimensions.py` makes the title the authority
    over the entries, so the page showed the stale years without doubt, and
    the one script that compares the two,
    `scripts/dates_fit_their_volume.py`, was reading those same stale years
    and reporting 126 entries as the fault.

    Both counts say how many volumes were COMPARABLE as well as how many
    disagreed: a corpus with no dates and a corpus with no drift give the
    same zero, and this project has shipped a check that matched nothing and
    read as a pass."""
    from etl.db import columns, table_exists
    if not table_exists(db, "volumes"):
        return
    vcols = columns(db, "volumes")
    if {"date_range_start", "date_range_end"} <= vcols:
        row = db.execute(
            "SELECT COUNT(*), SUM("
            " (SELECT MIN(e.entry_date) FROM entries e"
            "  WHERE e.volume_id = v.id AND e.entry_date IS NOT NULL)"
            "   IS NOT v.date_range_start"
            " OR (SELECT MAX(e.entry_date) FROM entries e"
            "     WHERE e.volume_id = v.id AND e.entry_date IS NOT NULL)"
            "   IS NOT v.date_range_end) FROM volumes v").fetchone()
        seen, bad = (row[0] or 0), (row[1] or 0)
        ck.add(PASS if bad == 0 else FAIL,
               "every volume's stored date range is the range of its entries",
               f"{bad} of {seen} volumes stale — repair: python3 -c 'from"
               f" etl.db import connect, recount_stored_totals;"
               f" recount_stored_totals(connect(\"<db>\"))'"
               if bad else f"{seen} volumes, none stale")

    # The title's years are the same aggregate, but only for the volumes
    # whose book does not state its own: where `etl.printed_spans` has read a
    # span off the page PDFs' metadata, THAT is the authority and a
    # disagreement with the entries is the finding, not the fault.
    if "title" in vcols and {"year", "date_confidence"} <= columns(db, "entries"):
        from etl.printed_spans import YEAR, spans_by_volume_code
        titles = {c: t for c, t in db.execute(
            "SELECT volume_code, title FROM volumes WHERE title IS NOT NULL")}
        printed = set(spans_by_volume_code(titles))
        trusted = {c: (lo, hi) for c, lo, hi in db.execute(
            "SELECT v.volume_code, MIN(e.year), MAX(e.year) FROM volumes v"
            " JOIN entries e ON e.volume_id = v.id WHERE e.year IS NOT NULL"
            " AND COALESCE(e.date_confidence, '') <> 'uncertain'"
            " GROUP BY v.volume_code")}
        every = {c: (lo, hi) for c, lo, hi in db.execute(
            "SELECT v.volume_code, MIN(e.year), MAX(e.year) FROM volumes v"
            " JOIN entries e ON e.volume_id = v.id WHERE e.year IS NOT NULL"
            " GROUP BY v.volume_code")}
        seen = stale = 0
        for code, title in titles.items():
            if code in printed:
                continue
            yy = trusted.get(code) or every.get(code)
            years = [int(y) for y in YEAR.findall(title or "")]
            if not yy or len(years) < 2:
                continue
            seen += 1
            if (min(years), max(years)) != (yy[0], yy[1]):
                stale += 1
        ck.add(PASS if stale == 0 else FAIL,
               "every derived volume title states its own entries' years",
               f"{stale} of {seen} derived titles stale ({len(printed)} more"
               f" state a span read off the book and are not judged here)"
               if stale else f"{seen} derived titles, none stale;"
               f" {len(printed)} state a span read off the book")


def check_dates_are_real_dates(db, ck: Checks):
    """A date the calendar cannot hold is a misread the parser wrote out.

    "Dec. 80." is the scanner reading "Dec. 30.", and it reached the corpus as
    1354-12-80 because the OCR parsers built their dates by formatting a string
    while only the REF parser checked the day. 102 of these were in one build.
    A wrong date is worse than no date here: the whole corpus is searched and
    sorted by date, so this fails rather than warns."""
    bad = db.execute(
        "SELECT entry_date, COUNT(*) FROM entries WHERE entry_date IS NOT NULL"
        " AND (CAST(substr(entry_date, 6, 2) AS INT) NOT BETWEEN 1 AND 12"
        "  OR CAST(substr(entry_date, 9, 2) AS INT) NOT BETWEEN 1 AND 31)"
        " GROUP BY entry_date ORDER BY COUNT(*) DESC LIMIT 5").fetchall()
    total = db.execute(
        "SELECT COUNT(*) FROM entries WHERE entry_date IS NOT NULL"
        " AND (CAST(substr(entry_date, 6, 2) AS INT) NOT BETWEEN 1 AND 12"
        "  OR CAST(substr(entry_date, 9, 2) AS INT) NOT BETWEEN 1 AND 31)"
    ).fetchone()[0]
    ck.add(PASS if total == 0 else FAIL,
           "every entry_date is a day the calendar holds",
           f"{total} impossible: " + ", ".join(f"{d} x{n}" for d, n in bad)
           if total else "no impossible days or months")


def check_no_julian_leap_day_is_left_undated(db, ck: Checks):
    """A 29 February the Julian calendar holds is a day, not a misread.

    `etl.aalt.parse_djvu.real_date` tested days with `datetime.date`, whose
    Gregorian calendar has no 29 February in 1300, 1400 or 1500, and left 4
    entries undated whose scans print `Feb. 29.` (`etl.julianleap`, which
    dated them on 2026-11-10). The builder is Julian now; this fails if any
    undated entry still states a day only the Gregorian test refuses."""
    from etl import julianleap
    got = julianleap.survey(db)
    pending = got["slugs"] + got["day_slugs"]
    n = len(pending)
    ck.add(PASS if n == 0 else FAIL,
           "no day the Julian calendar holds is left undated",
           f"{n} would be dated ({', '.join(pending[:3])}):"
           " python3 -m etl.julianleap <db> --apply" if n else
           f"{got['seen']:,} undated entries with a date text read; none is"
           " a day only the Gregorian test refuses, or a repaired margin day"
           " whose page was read")


def check_no_latin_word_day_is_left_undated(db, ck: Checks):
    """A Latin writ whose own clause spells its day as a word is dated.

    `etl.aalt.parse_latin.DATE_RE` read a witness clause's day only as a
    numeral, so writs dated "nono die Marcii" or "primo die Aprilis" were
    stored undated (`etl.latinday`, which dated 146 on 2026-11-30, each
    between writs either side dated by their own clauses within 45 days).
    The parser reads the word now; this fails if any undated Latin row
    still holds such a day the pass would write. Since 2026-11-30 the same
    for a numeral day beside a month the scan misread, a form
    `parse_latin.MONTH_MISREADINGS` names ("vij. die Aprihs"), and a day
    whose numeral the scan misread, a form `parse_latin.NUMERAL_MISREADINGS`
    names ("xzvj die Julii"). Since run 33, a writ whose clause reads
    "Teste ut supra" directly below a writ dated by its own clause, where
    the Tesseract cache's reading of the page holds nothing between them; a
    corpus checked where no cache is held cannot judge those, and says how
    many it left. Since run 36 (2026-12-01), a writ placed after the writ
    above's own clause, and a writ below such a carry (depth two), the
    carries read from the pass's own ledger; since run 39 (2026-12-02), a
    writ below a carry of a carry too (depth three), since run 40
    (2026-12-05) one link further down (depth four), and since run 41
    (2026-12-05) to depth five, `parse_latin.MAX_INHERIT_DEPTH`
    (`latinday.DEPTH`). Since run 63 (2026-12-09) the between test is asked
    of the book's other scan where a carry's own reading places a writ
    nowhere, and since run 65 (2026-12-09) also where it places one only by
    a phrase or reads no "ut supra" in its span (`latinday.placed_weakly`)."""
    from etl import latinday
    got = latinday.survey(db)
    n = len(got["slugs"])
    unseen = (f"; {len(got['unseen']):,} rows not judged: no second reading"
              " of their page, or of the book's other scan, is cached here"
              if got["unseen"] else "")
    ck.add(PASS if n == 0 else FAIL,
           "no Latin writ is left undated where its own clause spells the day,"
           " prints it beside a misread month, prints a misread numeral, or"
           " reads 'ut supra' below a writ dated by its own clause",
           f"{n} would be dated ({', '.join(got['slugs'][:3])}):"
           " python3 -m etl.latinday <db> --apply, repeated until it"
           " writes 0 cells (a round dates the writs below the last)" if n else
           f"{got['seen']:,} undated Latin rows with a stated regnal year"
           " read; none spells a day in its own clause, prints one beside"
           " a misread month or as a misread numeral, or carries one 'ut"
           " supra' with nothing between, that its neighbours and heads"
           f" vouch for and that is still undated{unseen}")


def check_every_latin_carry_still_copies_its_writ_above(db, ck: Checks):
    """A Latin writ dated by its "Teste ut supra" still holds the date of
    the writ above it.

    `etl.latinday` dated 160 such writs as the writ directly above them
    (2026-11-30, run 33), each a date the same ledger had written for the
    writ above. The pass puts dates back by name (22 word days that night,
    after a review), and nothing re-reads a row once it is dated, so a writ
    above put back or moved would leave the carry below it holding a date
    nothing now gives (the run 33 review), and one marked uncertain would
    leave it vouched for by a date nobody stands behind. A carry of a carry
    (depth two, since run 39 three, since run 40 four) is asked of every
    link of its chain back to a writ dated by its own clause
    (`latinday.carry_chains`):
    asking its own writ above alone passed every carry below the first
    broken link (the run 35 review). A carry deeper than
    `parse_latin.MAX_INHERIT_DEPTH` that still says `inferred` fails too: the
    parser's own carries are `uncertain` past it. Read off the corpus, never
    the ledger's status column; a slug this corpus does not hold is another
    corpus's, and counted."""
    import os
    from etl import latinday
    name = "every Latin 'ut supra' carry still copies its writ above's date"
    if not os.path.exists(latinday.LEDGER):
        ck.add(PASS, name, "no ledger: etl.latinday has written nothing")
        return
    got = latinday.carry_chains(db, latinday.LEDGER)
    n = got["carries"]
    absent = (f"; {got['absent']:,} carries this corpus does not hold"
              if got["absent"] else "")
    if got["loose"]:
        slug, above, held, now, conf = got["loose"][0]
        below = got["below_a_break"]
        below = (f" ({below} of them only because a carry above them no"
                 " longer does)" if below else "")
        ck.add(FAIL, name,
               f"{len(got['loose'])} of {n} no longer copy a date their chain"
               f" gives{below} (first: {slug} holds {held}, {above}"
               f" {now or 'no date'}, {conf}): put each back, the carries"
               " below a broken link with it, through one ledger cut to"
               " their rows (python3 -m etl.latinday <db> --revert --ledger"
               " <cut>), then mark those rows withdrawn in the ledger; or"
               " date the writ that broke again")
    elif got["too_deep"]:
        from etl.aalt.parse_latin import MAX_INHERIT_DEPTH
        slug, depth = got["too_deep"][0]
        ck.add(FAIL, name,
               f"{len(got['too_deep'])} of {n} hold a date carried more than"
               f" {MAX_INHERIT_DEPTH} writs below the writ dated by its own"
               f" clause and still say inferred (first: {slug}, at depth"
               f" {depth}); the parser's own carries are uncertain past that"
               " depth: put them back through a ledger cut to their rows"
               " (python3 -m etl.latinday <db> --revert --ledger <cut>)")
    elif got["not_held"]:
        ck.add(WARN, name,
               f"{len(got['not_held'])} carries the ledger says were written"
               f" hold another date (first: {got['not_held'][0]}); the other"
               f" {n} copy their writ above's")
    else:
        depths = ", ".join(f"{c:,} at depth {d}"
                           for d, c in sorted(got["depths"].items()))
        depths = f" ({depths})" if depths else ""
        ck.add(PASS, name,
               f"all {n} carries held as written copy the date their chain"
               f" gives, back to a writ dated by its own clause{depths}"
               f"{absent}")


def check_dated_entries_carry_their_year(db, ck: Checks):
    """A date the corpus stands behind has to be countable.

    Nothing here is about whether a date is right; `check_dates_are_real_dates`
    asks that. This asks whether a right one can be SEEN. Almost every measure
    in this project counts years off `entries.year` rather than off the date
    string — `etl.aalt.gapfill.years_held` above all, which is what decides
    which volume gets read next — so a row holding `entry_date` and a NULL
    `year` is dated and uncounted at the same time, and the year it belongs to
    reads as a hole nobody has filled.

    That is not hypothetical, and it is not confined to the working corpus.
    `etl.aalt.parse_latin` carried a date through a "Teste ut supra" clause
    without carrying the year with it, and the corpus readingtherolls.com
    serves holds 12,488 entries dated and uncounted, 8,185 of them at a
    confidence better than uncertain, 10,232 of them Close Rolls: they are
    missing from the reign year histograms and from the coverage chart, in a
    series whose thin years are the whole complaint. The parser is fixed and
    `etl.db.repair_missing_year_month` mends a corpus built before it was, but
    neither is any use unless a build asks the question, so the build asks it
    here."""
    n = db.execute(
        "SELECT COUNT(*) FROM entries WHERE entry_date IS NOT NULL"
        " AND (year IS NULL OR month IS NULL)").fetchone()[0]
    worst = db.execute(
        "SELECT COALESCE(v.volume_code, '?'), COUNT(*) c FROM entries e"
        " LEFT JOIN volumes v ON v.id = e.volume_id"
        " WHERE e.entry_date IS NOT NULL AND (e.year IS NULL OR e.month IS NULL)"
        " GROUP BY 1 ORDER BY c DESC LIMIT 3").fetchall() if n else []
    ck.add(PASS if n == 0 else FAIL,
           "every dated entry carries the year of its date",
           f"{n:,} dated but uncountable ("
           + ", ".join(f"{v} x{c}" for v, c in worst)
           + "); run etl.db.repair_missing_year_month"
           if n else "no dated entry is missing its year or month")


def check_the_canonical_flag_agrees_with_the_predicate(db, ck: Checks):
    """`entries.is_canonical` must still mean what etl.canonical says.

    That column is a cache of the predicate every counting query on this site
    ANDs in — which entries are a second reading, paratext or OCR wreckage,
    and so must not be counted. Caching it is worth 72x on a person page
    (137.8 ms of subqueries against 1.9 ms of column read, measured), and it
    buys that by taking a verdict computed from two marker tables and writing
    it down beside the entry.

    A written-down verdict can go stale, and this one goes stale SILENTLY:
    nothing errors, every total on the site is simply wrong by however many
    rows have drifted, and the wrongness looks like data. Re-running
    `etl.identity` or `etl.textclass` after `etl.precompute` is all it takes.

    So the build asks. The predicate is cheap to evaluate once, here, where
    nobody is waiting.
    """
    if not canonical.materialized(db):
        ck.add(PASS, "the canonical flag agrees with the predicate",
               "this corpus has no is_canonical column; every query uses"
               " the predicate directly, which cannot drift")
        return
    n = canonical.materialization_disagrees(db)
    flagged = db.execute("SELECT COUNT(*) FROM entries"
                         " WHERE is_canonical = 1").fetchone()[0]
    unset = db.execute("SELECT COUNT(*) FROM entries"
                       " WHERE is_canonical IS NULL").fetchone()[0]
    ck.add(PASS if n == 0 and unset == 0 else FAIL,
           "the canonical flag agrees with the predicate",
           f"{n:,} entries disagree and {unset:,} are unset; every count on"
           f" the site is wrong by that much. Re-run etl.precompute"
           if (n or unset) else
           f"{flagged:,} entries counted, and the flag matches the predicate"
           f" on every row")


def check_no_index_is_searched_by_the_canonical_flag(db, ck: Checks):
    """...and no index may let a search begin at it, which is the tempting
    mistake.

    is_canonical holds two values across 490,035 rows, so an index led by
    it is close to the least useful thing SQLite can be handed -- and SQLite
    will use it anyway. With `idx_entries_canonical` present the person-page
    count inverted its join, driving from every canonical entry and probing
    entry_persons for each: 501 ms, worse than the 137.8 ms of subqueries the
    column replaced and 260x the 1.9 ms it achieves unindexed. This is here
    because "add an index on the column you filter by" is exactly the
    improvement somebody will make in good faith.

    Narrowed on 2026-11-07 from "no index names the column" to the fault
    itself: an index led by `id` may hold the flag, because a search can use
    a column only after an equality on every column before it, and an
    equality on `id` is one row. etl.precompute writes one such index, the
    one pass's. etl.canonical.searchable_by_the_flag is the rule.
    """
    holding = canonical.holding_the_flag(db)
    bad = canonical.searchable_by_the_flag(db)
    ck.add(PASS if not bad else FAIL,
           "no index is searched by the canonical flag",
           f"{', '.join(bad)} can be searched by is_canonical; drop it --"
           f" SQLite will drive the join from it and triple the cost of every"
           f" person page" if bad else
           f"{len(holding)} index(es) on entries hold is_canonical"
           f" ({', '.join(holding) or 'none'}), each led by id, so no search"
           f" can begin at the flag")


def check_the_first_request_tables_are_current(db, ck: Checks):
    """The two answers the web reads instead of computing are the corpus's.

    etl.precompute writes them so that no worker pays for them on a reader's
    time: the names shown for men filed under half a Latin compound (a scan
    of every person, 3.7 to 5.5 s on the VPS) and the census of the
    vocabulary's letters (every row of word_vocab, 1.0 to 2.1 s). A written
    answer is trusted where it is present, so a table the corpus has moved
    past would print yesterday's names with nothing to say so: the stale
    layer of decision 6. Each is asked here by computing it again, the way
    the web would without the table (about 4 s on the served corpus).

    Not written is a WARN, not a FAIL: the web then computes both itself,
    as it did before 2026-11-07, which is slow and right. So is a name table
    written from other Latin heads than data/aalt/latin_heads.csv holds,
    because the web does not read one.
    """
    from etl import precompute
    from etl.latinheads import whole_names
    from etl.nameparts import LATIN_SURNAME_HEADS
    from etl.db import table_exists

    name = "the whole-name table is the corpus's"
    remedy = "python3 -m etl.precompute <db> --only names"
    if not table_exists(db, precompute.WHOLE_NAMES):
        ck.add(WARN, name, f"not written, so every worker scans persons on"
               f" its first request; {remedy}")
    else:
        try:
            built = precompute.read_whole_names(db, LATIN_SURNAME_HEADS)
        except sqlite3.Error:
            built = None             # unreadable: the web computes it live
        if built is None:
            ck.add(WARN, name, f"written from other Latin heads than"
                   f" data/aalt/latin_heads.csv holds, or in a form this code"
                   f" does not read, so the web computes it live; {remedy}")
        else:
            live = whole_names(db, LATIN_SURNAME_HEADS)
            moved = {kind: sum(1 for k in set(built[kind]) | set(live[kind])
                               if built[kind].get(k) != live[kind].get(k))
                     for kind in precompute.WHOLE_NAMES_KINDS}
            sizes = ", ".join(f"{len(built[k])} {k}"
                              for k in precompute.WHOLE_NAMES_KINDS)
            ck.add(PASS if not any(moved.values()) else FAIL, name,
                   f"{sizes}, each what the corpus gives today"
                   if not any(moved.values()) else
                   "the corpus has moved past it: "
                   + ", ".join(f"{n} {k}" for k, n in moved.items() if n)
                   + f" differ, and the site prints the table's; {remedy}")

    name = "the character census is the vocabulary's"
    remedy = "python3 -m etl.precompute <db> --only characters"
    try:
        written = precompute.read_vocab_characters(db)
    except sqlite3.Error as e:
        ck.add(WARN, name, f"written and unreadable ({e}), so the web counts"
               f" it live; {remedy}")
        return
    if written is None:
        ck.add(WARN, name, f"not written, so every worker reads all of"
               f" word_vocab on its first search; {remedy}")
    else:
        live = (precompute.character_census(db)
                if table_exists(db, "word_vocab") else {})
        moved = sum(1 for ch in set(written) | set(live)
                    if written.get(ch) != live.get(ch))
        ck.add(PASS if not moved else FAIL, name,
               f"{len(written)} letters, each weighted as word_vocab weights"
               f" it today" if not moved else
               f"{moved} of {len(set(written) | set(live))} letters are"
               f" weighted otherwise by word_vocab today, so the search box"
               f" filters its suggestions by a census of another vocabulary;"
               f" {remedy}")

def check_the_subject_counts_are_current(db, ck: Checks):
    """Every subject's count, years and tiers, as written, are the corpus's.

    The web reads etl.precompute's `subject_facts` in place of counting every
    subject on each worker's first subject page (13.6 s on the VPS) and each
    big subject on every request (/tag/admin, 2.1 s on the laptop). A written
    count is trusted where it is present, so a table the corpus has moved past
    prints last week's counts and years on every subject page: the stale
    layer of decision 6. Asked here by counting again (about 4 s on the
    laptop). Not written, or withdrawn by a write since (its triggers), is a
    WARN: the web then counts live, slow and right. A FAIL is a table the web
    still reads that says otherwise than the corpus.
    """
    from etl import precompute
    from etl.db import table_exists

    name = "the subjects' counts are the corpus's"
    remedy = "python3 -m etl.precompute <db> --only subjects"
    if not table_exists(db, precompute.SUBJECT_FACTS):
        ck.add(WARN, name, f"not written, so every worker counts every subject"
               f" on its first subject page; {remedy}")
        return
    refused = precompute.subject_facts_refusal(db)
    written = None if refused else precompute.read_subject_facts(db)
    if written is None:
        ck.add(WARN, name, f"the web does not read it ({refused or 'a row this'
               f' code cannot read'}), so it counts live; {remedy}")
        return
    live = precompute.subject_facts_live(db)
    moved = {part: sum(1 for k in set(written[part]) | set(live[part])
                       if written[part].get(k) != live[part].get(k))
             for part in ("n", "span", "tiers")}
    ck.add(PASS if not any(moved.values()) else FAIL, name,
           f"{len(written['n']):,} subjects, each counted as the corpus counts"
           f" it today" if not any(moved.values()) else
           "the corpus has moved past it: "
           + ", ".join(f"{n:,} subjects' {part}" for part, n in moved.items()
                       if n)
           + f" differ, and the site prints the table's; {remedy}")


def check_the_summaries_are_current(db, ck: Checks):
    """Every place's and person's summary, as written, is the corpus's.

    etl.precompute writes `place_summary` and `person_summary` once per build,
    and a place page prints its span from the first (web.spine.place_context).
    Found 2026-12-15: the date writes' companions ran `--only facets`, which
    wrote neither, and nothing asked: read-only on the served corpus that
    afternoon, 18 of 2,904 place rows and 1,576 of 293,705 person rows were
    no longer what the corpus sums, and 36 persons had no row (the stale
    layer of decision 6). Asked here by building each again into a TEMP
    table (etl.precompute.summary_drift: about 50 s for the places and 230 s
    for the persons, cold, on the served corpus; a statement at a time, so a
    writer's commit waits on no more than one).

    A place row the corpus has moved past FAILs: a reader is shown its span.
    A person row WARNs: no page reads the table (2026-12-15; the person page
    counts live, and etl/tests/test_the_summaries_are_current.py fails the
    day a page starts to, which is the day this must FAIL too). A table that
    is absent is LAYER_PASSES' to fail, and this gate says nothing of it.
    Since 2026-12-15 `--only facets`, every date write's companion, writes
    the place summary too; the person summary waits for `--only persons`.
    """
    from etl import precompute

    for table, noun, only, moved_is, shown in (
            ("place_summary", "place", "places", FAIL,
             "a place page prints the table's span"),
            ("person_summary", "person", "persons", WARN,
             "no page reads the table")):
        name = (f"every place's span and counts, as written, are the corpus's"
                if noun == "place" else
                "every person's summary, as written, is the corpus's")
        d = precompute.summary_drift(db, table)
        if d is None:
            continue
        missing = len(d["only_built"])
        if not (d["differ"] or d["only_stored"] or missing):
            ck.add(PASS, name, f"{d['built']:,} {noun}s, each summed as the"
                   f" corpus sums it today")
            continue
        parts = []
        if d["differ"]:
            cols = ", ".join(f"{n:,} {c}" for c, n in d["by_column"].items()
                             if n)
            whose = (f"1 {noun}'s row differs" if d["differ"] == 1 else
                     f"{d['differ']:,} {noun}s' rows differ")
            parts.append(f"{whose} ({cols}; e.g."
                         f" {', '.join(map(str, d['sample'][:5]))})")
        if missing:
            parts.append(f"1 {noun} has no row" if missing == 1 else
                         f"{missing:,} {noun}s have no row")
        if d["only_stored"]:
            parts.append(f"{d['only_stored']:,} rows name a {noun} the corpus"
                         f" does not hold")
        ck.add(moved_is, name, "the corpus has moved past it: "
               + "; ".join(parts) + f", and {shown};"
               f" python3 -m etl.precompute <db> --only {only}")


def check_the_person_folds_are_current(db, ck: Checks):
    """The folds the person match narrows its candidates by are the corpus's.

    etl.precompute writes every person's spellings folded (person_folds), and
    the search keeps only the persons holding a fold that can reach the score
    a person is listed at. So a table the corpus has moved past would leave
    out a person whose new spelling scores, and the page would be short with
    nothing to say so: the stale layer of decision 6, and a wrong answer, not
    a slow one. Asked here by folding every spelling again, as the table was
    written (about 15 s on the served corpus).

    Not written, stamped by another fold than this code's, or with its stamp
    withdrawn (a write to persons, person_variants or the folds after the
    table deletes it: etl.precompute.PERSON_FOLDS_TRIGGERS), is a WARN, not
    a FAIL: the search then folds every candidate itself, as it did before
    2026-11-07, which is slow and right. A FAIL is a table the search reads
    and should not: a write the triggers did not see, or a fold changed
    where its probes cannot tell.
    """
    from etl import precompute
    from etl.db import table_exists

    name = "the person folds are the corpus's"
    remedy = "python3 -m etl.precompute <db> --only folds"
    if not table_exists(db, precompute.PERSON_FOLDS):
        ck.add(WARN, name, f"not written, so a short last word walks every"
               f" person; {remedy}")
        return
    why = precompute.person_folds_refusal(db)
    if why is not None:
        ck.add(WARN, name, f"not read by the search, which folds every"
               f" candidate itself: {why}; {remedy}")
        return
    try:
        written = {tuple(r) for r in db.execute(
            "SELECT person_id, fold, fold_len, last_len FROM person_folds")}
    except sqlite3.Error as e:
        ck.add(FAIL, name, f"stamped and unreadable ({e}); {remedy}")
        return
    live = precompute.person_fold_rows(db)
    gone, new = len(written - live), len(live - written)
    ck.add(PASS if not (gone or new) else FAIL, name,
           f"{len(written):,} folds of {len({r[0] for r in written}):,}"
           f" persons, each as the corpus's spellings fold today"
           if not (gone or new) else
           f"the corpus has moved past it: {new:,} folds the spellings give"
           f" today are not in it and {gone:,} in it are not theirs, so the"
           f" search can leave out a person who scores; {remedy}")


def check_no_name_stops_at_a_compound_head(db, ck: Checks):
    """Nobody is shown under half of their own surname.

    "Roger de Mortuo" is not a man. Mortuo Mari is the family, Mortuo alone is
    the head of a Latin compound, and his own entries write the whole thing
    3,774 times against 102 for the half. The corpus has shipped him short
    three separate times, each time for a different reason, because several
    passes write display_name and the last one wins:
    standardize_display_names takes it from the family label, and
    merge_one_man_twice_named folds two records together keeping one of the
    two names.

    So this asks the OUTPUT rather than trusting the order of the passes. It
    fails a build, which means the gated swap refuses it, which is the
    difference between catching this before a reader sees it and catching it
    on the live site afterwards, as happened every previous time.
    """
    try:
        rows = db.execute(
            "SELECT display_name, surname FROM persons"
            " WHERE surname LIKE '% %' AND display_name IS NOT NULL"
            " AND display_name NOT LIKE '%' || surname").fetchall()
    except sqlite3.OperationalError:
        return ck.add(PASS, "no name stops at the head of its own surname",
                      "no persons table in this corpus")
    short = [r[0] for r in rows
             if r[0].endswith(" " + (r[1].split()[0] if r[1].split() else ""))]
    ck.add(PASS if not short else FAIL,
           "no name stops at the head of its own surname",
           f"{len(short)} shown under half a compound surname: "
           + ", ".join(repr(s) for s in short[:4])
           + "; etl.people.show_the_whole_surname repairs it" if short
           else "every compound surname is shown whole")


def check_no_retired_slug_names_a_second_person(db, ck: Checks):
    """A slug retired by a merge must never belong to a different person.

    person_name_merges.merged_slug is a promise: that URL 301s to the person
    it merged into, but only while it 404s. A rebuild that reissues it turns
    every old citation into a silent misdirection. The minter
    (people.mint_slug) skips the ledger; this proves the corpus kept the
    promise.
    """
    try:
        rows = db.execute(
            "SELECT p.slug, p.canonical_name FROM persons p"
            " JOIN person_name_merges m ON m.merged_slug = p.slug"
            " WHERE m.person_id <> p.id").fetchall()
    except sqlite3.OperationalError:
        return ck.add(PASS, "no retired slug reissued",
                      "no merge ledger in this corpus")
    ck.add(PASS if not rows else FAIL, "no retired slug reissued",
           "every merged slug still 404s into its 301" if not rows else
           "; ".join(f"{r[0]} now names {r[1]}" for r in rows[:5]))


def check_no_document_word_heads_a_person(db, ck: Checks):
    """"Writing of John" is not a man; it is "by writing of John" misparsed.

    The stoplist that blocks document words as forenames is a list, and a list
    only knows the words somebody already met: Writing (32 persons, 175
    entries) and Dower slipped it, the owner caught them, and Pourparty was
    found only by the instrument below. So the build now derives the tell from
    the corpus itself, no dictionary: a real forename also heads names WITHOUT
    "of" (Richard le Despenser); a phantom heads ONLY "X of Y" names. Any
    such word with 5+ persons fails the build -- either it joins the
    stoplist (a document word) or the forename lexicon (a real name the
    corpus happens to attest only in of-names), but it does not ship unread.
    """
    from etl.persons import FORENAME_STOP
    try:
        rows = db.execute(
            "WITH heads AS (SELECT"
            "  substr(canonical_name, 1, instr(canonical_name || ' ', ' ') - 1) w,"
            "  canonical_name LIKE '%_ of _%'"
            "   AND instr(canonical_name, ' ') = instr(canonical_name, ' of ')"
            "   AS ofonly FROM persons)"
            " SELECT w, COUNT(*) n FROM heads GROUP BY w"
            " HAVING SUM(ofonly) = COUNT(*) AND COUNT(*) >= 5"
            " ORDER BY n DESC").fetchall()
    except sqlite3.OperationalError:
        return ck.add(PASS, "no document word heads a person",
                      "no persons table in this corpus")
    leaks = [(w, n) for w, n in rows if w not in FORENAME_STOP]
    ck.add(PASS if not leaks else FAIL,
           "no document word heads a person",
           (f"{len(leaks)} word(s) head only 'X of Y' persons and are in no"
            f" list: " + ", ".join(f"{w} ({n})" for w, n in leaks[:6])
            + "; stoplist a document word, lexicon a real name") if leaks
           else "every frequent of-name head is a known forename")


def check_the_person_cap_is_not_binding(db, ck: Checks):
    """A cap meant as a backstop must never be the reason a person is absent.

    etl.persons sorts people by how many entries name them and truncates at
    MAX_PERSONS, so when the real population passes the cap the pass silently
    drops the people at the BOTTOM of that order: exactly the single-mention
    ones it promises to keep.

    It happened. The cap was 150,000 with a comment calling it "far above the
    expected ~100k"; the corpus reached 177,273. Nothing failed, because a
    truncated list looks like a complete one. What it cost was William de
    Twamhull, extracted correctly from the heading of his own inquisition and
    then dropped for appearing once, along with two others from that entry.

    So this fails while there is still room, rather than reporting the loss
    afterwards, when it cannot be told from the corpus simply not naming him.
    """
    from .persons import MAX_PERSONS
    n = db.execute("SELECT COUNT(*) FROM persons").fetchone()[0]
    room = MAX_PERSONS - n
    ck.add(PASS if room > MAX_PERSONS * 0.2 else FAIL,
           "the person cap is a backstop, not a limit",
           f"{n:,} people against a cap of {MAX_PERSONS:,}"
           + ("" if room > MAX_PERSONS * 0.2 else
              "; raise etl.persons.MAX_PERSONS, the pass is dropping the"
              " people named by fewest entries"))


def check_place_spellings_are_spellings_of_the_place(db, ck: Checks):
    """A spelling of a place may not be a person standing next to it.

    Westminster's page listed "John Westminster" x580 among its spellings in
    the source. The margin holds the place, and a bad line-break brings the
    first word of the entry back with it; `etl.locations.attested_spelling`
    takes that word off, and `etl.placewords` decides which words may be
    taken (so Rose Castle and Barnard Castle survive).

    That was all built and still the site showed it, because two paths write
    location_variants and only etl.placelink used the cleaner: etl.build,
    which is the path that produces the served corpus, stored the raw margin.
    So this asserts the OUTPUT rather than the call. A third path written
    next year fails here too, which naming a function in a unit test would
    not achieve."""
    try:
        rows = db.execute("SELECT variant_name FROM location_variants"
                          ).fetchall()
    except sqlite3.OperationalError:
        return ck.add(PASS, "place spellings are spellings of the place",
                      "no location_variants table in this corpus")
    from .placewords import load, strip_bleed
    bleed = load()
    bad = [r[0] for r in rows if strip_bleed(r[0], bleed)[1]]
    ck.add(PASS if not bad else FAIL,
           "place spellings are spellings of the place",
           f"{len(bad)} of {len(rows)} carry a word the margin caught: "
           + ", ".join(repr(b) for b in bad[:4]) if bad
           else f"all {len(rows)} clean")


def check_forename_forms_still_fold(db, ck: Checks):
    """A spelling the editors filed under another name has to answer to it.

    `etl.forenameforms` reads the calendars' own brackets and the General
    Indexes' See-references and writes the pairs to a file; the fold only
    happens because `etl.forenames.forename_key` reads that file back. Between
    the two sits everything this project keeps getting wrong: a file written
    where nothing loads it, a load() the key never calls, an ordering change
    that lets the Latin stemmer answer first.

    So this asserts the OUTPUT of the key, not the existence of the file. Every
    `exact` row must come back from `forename_key` as one key with its headword,
    and every pair `etl.forenames` deliberately holds apart must come back as
    two. A missing file is not a failure: the fold is then simply not on, which
    is the safe state and the state a fresh checkout is in."""
    from .forenameforms import EXACT, OUT, load
    from .forenames import NEVER_ONE_NAME, forename_key
    apart = [f"{a}/{b}" for a, b in sorted(NEVER_ONE_NAME)
             if forename_key(a) == forename_key(b)]
    if apart:
        return ck.add(FAIL, "forename spellings fold to their headword",
                      "these are held apart by etl.forenames and the key has"
                      " merged them: " + ", ".join(apart))
    if not os.path.exists(OUT):
        return ck.add(PASS, "forename spellings fold to their headword",
                      f"no {os.path.basename(OUT)} in this checkout, so no"
                      f" forename is being folded; run python3 -m"
                      f" etl.forenameforms --db <db>")
    pairs = load()
    unfolded = [f"{v} -> {c}" for v, c in sorted(pairs.items())
                if forename_key(v) != forename_key(c)]
    ck.add(PASS if not unfolded else FAIL,
           "forename spellings fold to their headword",
           f"{len(pairs)} pairs the editors settled, all folding"
           if not unfolded else
           f"{len(unfolded)} of {len(pairs)} do not reach forename_key: "
           + ", ".join(unfolded[:4]))


# A date outside its monarch's reign by more than this is not uncertainty
# about a day, it is a year that was invented. The figure is not chosen: asked
# how far outside its reign each dated entry falls, this corpus answers in two
# groups and nothing lies between them.
#
#     1 year or less out       0
#     2 to 100 years out       0
#     more than 100 years out  331
#
# All 331 are Papal Registers and Inquisitions Miscellaneous whose raw text
# carries no year at all ("November 3" -> 1001-11-03, "July 2" -> 1025-07-02),
# and every one is flagged `uncertain`, which is why check_reign_bounds lets
# them through. `uncertain` was meant to say the day is doubtful. It cannot be
# made to say the entry might be from before the Conquest.
A_LIFETIME = 100


def check_dates_belong_to_their_reign(db, ck: Checks):
    """A year centuries outside the reign is a misread, whatever its flag.

    Separate from check_reign_bounds, which excuses anything marked uncertain
    and should: a dateline read a regnal year early or late is ordinary, and
    flagging it is the honest answer. This asks the other question, the one no
    flag can answer, and it fails rather than warns for the same reason its
    sibling does: the whole corpus is sorted and searched by date, so an entry
    dated 1001 sits four reigns before the earliest roll we hold."""
    bad_total = 0
    details = []
    for code in MONARCHS:
        lo, hi = reign_window(code)
        n = db.execute(
            "SELECT COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
            " WHERE m.short_code = ? AND e.entry_date IS NOT NULL"
            " AND (CAST(substr(?, 1, 4) AS INT) - CAST(substr(e.entry_date, 1, 4) AS INT) > ?"
            "   OR CAST(substr(e.entry_date, 1, 4) AS INT) - CAST(substr(?, 1, 4) AS INT) > ?)",
            (code, lo, A_LIFETIME, hi, A_LIFETIME),
        ).fetchone()[0]
        if n:
            bad_total += n
            details.append(f"{code}:{n}")
    ck.add(PASS if bad_total == 0 else FAIL,
           f"no entry_date more than {A_LIFETIME} years outside its reign",
           "; ".join(details) if details
           else "every date is within a lifetime of its reign")


# A PRINTED PAGE of these calendars, measured: 3,080 characters of entry text,
# taken over the 52,600 pages of this corpus whose entries carry a page number
# (p90 4,746, mean 3,694). This is the unit the number below is in, because an
# entry is a thing on a page and "characters" is not a quantity anybody has an
# intuition for.
A_PRINTED_PAGE = 3080
# Where an entry stops being one act. NOT typed and NOT rounded to taste: the
# corpus was asked, band by band, whether the entries in it read as single
# records, and it answers in three parts.
#
#     under 20,000        the ordinary corpus. Median entry 302 characters,
#                         p99 3,110. 99.93% of entries are here.
#     20,788              the longest entry a person read and confirmed as ONE
#                         act: King John's charter of liberties to the
#                         burgesses of Dungarvan (Rotuli Chartarum, 19 July
#                         1214), about seven pages, reciting every liberty and
#                         closing with its own dating clause. Real, and long.
#     21,000 to 30,000    MIXED, and honestly so. A Charter Roll inspeximus
#                         confirming a dozen earlier deeds runs this long and
#                         is one enrolment; so does a merged run of writs. A
#                         sample of six held both kinds. No threshold can
#                         separate them by length and this one does not try.
#     over 30,000         a sample of seven found not one single act. Six were
#                         provably not entries at all: two ended inside the
#                         printed General Index ("Toli. See Toly. Tolland,
#                         co. Somerset, 396."), one inside the Record Office's
#                         bound catalogue, one had run through the next
#                         record's page head, two were merged runs of fines.
#
# So the line sits at ten median pages, where the corpus stopped showing a
# record. It is the sample that chose it. Nothing above it has been a writ.
NOT_ONE_ACT = 10 * A_PRINTED_PAGE


def check_no_entry_is_a_book(db, ck: Checks):
    """An entry the length of a book is a parser that found no boundary.

    This is the check that was missing, and its absence has a precise cost: an
    entry of 1,058,747 characters — an entire printed volume of the Calendar of
    Papal Petitions, title page first — sat in the served corpus and passed
    every check in this file, 1,659 tests and five audits. It was individually
    valid. It had a volume, a reign, a real source URL and a date inside that
    reign. Nothing here was about SIZE, so nothing saw it, and the owner found
    it by clicking on it.

    `etl.extremes` is the general form of the same question and found this one
    unprompted, ranking `entries.entry_text` at 340x its own 99th percentile.
    It is a REPORT and cannot be this check: ten columns of a healthy corpus sit
    past its line, and they should — `word_vocab.freq` is Zipf-distributed,
    `locations.entry_count` peaks at Westminster, `offices.holder_count` peaks
    at 7,733 clerks, and each is correct. A sweep that ranks is read by a
    person; this fails a build, so it asks about one column, where the corpus
    can say what the ordinary is.

    It fails rather than warns because the alternative is what already
    happened: the entry was served, and a reader who opened it got a title page
    dated 21 January 1199. The failure names the volumes, the way
    `check_layer_passes_have_run` names the command, because the repair is
    always the same one — the volume needs re-reading by a parser that can find
    its boundary (`etl.aalt.reader`, then a rebuild).

    IT DOES NOT PASS YET, and that is the finding, not a fault in the check.
    Run against the corpus served on 11 August it names 200 entries in 104
    volumes. Twenty-six of those are cleared by the Petitions and Record
    Commission readers landing beside this; the rest are the Inquisitions Post
    Mortem volumes, whose last record swallows the printed General Index
    (597,337 characters of it), and a long tail of calendar volumes with the
    same back-matter fault. A guard that passed the day it was written would
    only mean it had been set above whatever was wrong."""
    rows = db.execute(
        "SELECT v.volume_code, COUNT(*), MAX(LENGTH(e.entry_text))"
        " FROM entries e JOIN volumes v ON v.id = e.volume_id"
        " WHERE LENGTH(e.entry_text) > ?"
        " GROUP BY v.volume_code ORDER BY 3 DESC", (NOT_ONE_ACT,)).fetchall()
    n = sum(r[1] for r in rows)
    worst = "; ".join(f"{r[0]} {r[1]}x up to {r[2]:,}" for r in rows[:6])
    more = f" (+{len(rows) - 6} more volumes)" if len(rows) > 6 else ""
    ck.add(PASS if n == 0 else FAIL,
           f"no entry longer than {NOT_ONE_ACT:,} characters"
           f" (ten printed pages)",
           f"{n} entries in {len(rows)} volumes: {worst}{more}" if n
           else "the longest entry in the corpus reads as one act")

    # TWO REPAIRS, NOT ONE, and the docstring above names only the first.
    # An over-long entry is either a run of acts nothing split, which needs
    # a layout parser over the volume's source, or it is the volume's
    # back-of-book General Index, which needs excluding at ingest and is
    # not an act at all. Counting them together hides the fact that the
    # second kind is finished work waiting to be applied, not research.
    from etl.aalt.index_parser import index_shape_score, INDEX_SHAPE
    idx_n = idx_chars = act_n = act_chars = 0
    idx_worst = None
    for slug, txt in db.execute(
            "SELECT e.slug, e.entry_text FROM entries e"
            " WHERE LENGTH(e.entry_text) > ?", (NOT_ONE_ACT,)):
        score = index_shape_score(txt or "")
        if score >= INDEX_SHAPE:
            idx_n += 1
            idx_chars += len(txt or "")
            if idx_worst is None or len(txt or "") > idx_worst[1]:
                idx_worst = (slug, len(txt or ""), score)
        else:
            act_n += 1
            act_chars += len(txt or "")
    detail = (f"{idx_n} are a printed General Index rather than an act"
              f" ({idx_chars:,} characters), and {act_n} are runs of acts"
              f" nothing split ({act_chars:,})")
    if idx_worst:
        detail += (f". Worst index: {idx_worst[0]} at {idx_worst[1]:,}"
                   f" characters, scoring {idx_worst[2]:.1f} index marks per"
                   f" 1,000 against a {INDEX_SHAPE} threshold no act reaches")
    ck.add(PASS if idx_n == 0 else FAIL,
           "no entry is a volume's back-of-book index served as an act",
           detail if idx_n else
           f"none of the {act_n} over-long entries is index matter")


def check_dates_start_after_their_own_regnal_year(db, ck: Checks):
    """No entry may be dated before the regnal year it itself records began.

    This is the corpus proving a date wrong against itself, and it needed no
    printed volume: an entry that says "Regnal year 4 Edward III" and carries
    1330-01-01 is contradicting its own page, because Edward III acceded on 25
    January and his fourth year did not begin until 25 January 1330.

    24,171 entries were in that state — 5.1% of the 477,615 carrying a regnal
    year, and 23,060 of them badged `inferred`. The cause was one discarded
    variable: `etl.parsing.regnal_to_year` unpacked `acc_m, _acc_d` and
    compared the month alone, so the accession month, which straddles two
    calendar years, was given wholly to the earlier one. `etl.aalt.reigns` held
    a second copy of the same rule for Richard II onward, with each accession
    day written in a comment beside a table that stored only the month.

    The check is cheap and total, and it is the kind that cannot rot: it does
    not know what the right year IS, only that a date cannot precede the start
    of the regnal year printed on it. It asks `etl.aalt.reigns.regnal_start`
    for that start, which is the same function the parsers date by, so a
    reign's boundary and this check can never disagree about where the year
    turns over."""
    from etl.aalt import reigns
    stated = stated_regnal_sql(db, "e")      # never a year counted from the date
    cur = db.execute(
        f"SELECT m.short_code, {stated} AS regnal_year, e.entry_date, e.slug,"
        " v.volume_code, vm.short_code AS vol_code"
        " FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
        " JOIN volumes v ON v.id = e.volume_id"
        " LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
        f" WHERE e.entry_date IS NOT NULL AND {stated} IS NOT NULL")
    bad, worst, seen = {}, None, 0
    mistagged, mis_worst = {}, None
    for code, regnal, iso, slug, vc, vol_code in cur:
        start = reigns.regnal_start(code, regnal)
        if not start:
            continue
        seen += 1
        if (int(iso[:4]), int(iso[5:7]), int(iso[8:10])) >= start:
            continue
        # TWO FAULTS WEAR THIS SYMPTOM, and telling them apart decides
        # whether a rebuild helps or hurts. Where the entry's reign is the
        # reign its volume is a calendar OF, the regnal year is trustworthy
        # and only the derived year is wrong: regnal_to_year already gets it
        # right and a rebuild carries the entry to the correct day. Where
        # the two disagree, the REIGN is the doubtful part, and re-dating to
        # agree with it moves the entry by decades in the wrong direction --
        # measured on the served corpus, a patent-edw1 entry tagged regnal 1
        # Henry III would travel from 1272 to 1216, and this check would
        # then call it fixed. So they are counted apart.
        if vol_code and vol_code != code:
            mistagged[f"{vol_code}->{code}"] = \
                mistagged.get(f"{vol_code}->{code}", 0) + 1
            if mis_worst is None:
                mis_worst = (f"{slug} sits in a {vol_code} volume but records"
                             f" regnal {regnal} {code} and is dated {iso}")
            continue
        bad[code] = bad.get(code, 0) + 1
        if worst is None:
            worst = f"{slug} says {iso} in regnal {regnal} {code}," \
                    f" which began {start[0]}-{start[1]:02d}-{start[2]:02d}"
    n = sum(bad.values())
    ck.add(PASS if n == 0 else FAIL,
           "no entry is dated before its own regnal year began",
           (f"{n} of {seen} dated entries carrying a regnal year, in volumes"
            f" of their own reign (so the year is the wrong part and"
            f" regnal_to_year already computes it correctly: a rebuild"
            f" carries them); "
            + ", ".join(f"{k} {v}" for k, v in sorted(bad.items(), key=lambda kv: -kv[1]))
            + f". First: {worst}") if n
           else f"all {seen} entries fall inside the regnal year they record")

    m = sum(mistagged.values())
    ck.add(PASS if m == 0 else FAIL,
           "an entry dated outside its regnal year is at least in the right reign",
           (f"{m} entries are dated before their regnal year AND carry a reign"
            f" their volume is not a calendar of, so the REIGN is the doubtful"
            f" part and re-dating to agree with it would move them by decades."
            f" These need the tag corrected or marked, not the date recomputed; "
            + ", ".join(f"{k} {v}" for k, v in
                        sorted(mistagged.items(), key=lambda kv: -kv[1])[:8])
            + f". First: {mis_worst}") if m
           else "every out-of-window entry at least sits in a volume of its own reign")


def check_every_regnal_year_counted_from_a_date_still_agrees_with_it(db, ck: Checks):
    """A regnal year `etl.regnalfromdate` counted from an entry's date is the
    date restated, marked `regnal_year_from_date`. A later pass that moves
    the date, its king or its confidence leaves the year stale, and the page
    would print a year the date no longer gives. Reports how many it read."""
    from etl import regnalfromdate as rfd
    if not rfd.has_flag(db):
        ck.add(PASS, "every regnal year counted from a date still agrees with it",
               "no entry is marked as counted (no regnal_year_from_date column)")
        return
    n = db.execute(f"SELECT COUNT(*) FROM entries WHERE {rfd.FLAG} = 1"
                   ).fetchone()[0]
    bad = rfd.stale(db)
    ck.add(PASS if not bad else FAIL,
           "every regnal year counted from a date still agrees with it",
           (f"{len(bad)} of {n} counted regnal years are not the year their"
            f" entry's date now gives (first: {bad[0][0]} holds {bad[0][1]},"
            f" its date gives {bad[0][2]}): python3 -m etl.regnalfromdate"
            " <db> --revert, then --apply") if bad
           else f"all {n} counted regnal years agree with their date")


def check_every_regnal_year_between_its_rows_still_stands(db, ck: Checks):
    """A regnal year `etl.regnalbetween` wrote for an entry with no date (or,
    since 2026-12-10, one graded uncertain),
    from the rows printed either side of it (mark 2), still stands: the
    corpus holds it, and the rows either side, dated in full in that year,
    still name it. A later pass that moves a neighbour's year or dates the
    row leaves it stale, and the page would print a year the book's order no
    longer gives. Read off the corpus, never the ledger's status column."""
    import os
    from etl import refile, regnalbetween as rb
    name = "every regnal year between its rows still stands"
    if not os.path.exists(rb.LEDGER):
        ck.add(PASS, name, "no ledger: etl.regnalbetween has written nothing")
        return
    if not rb.rfd.has_flag(db):
        slugs = {r["slug"] for r in refile.read_day_ledger(rb.LEDGER)}
        here = sum(1 for s in slugs if db.execute(
            "SELECT 1 FROM entries WHERE slug = ?", (s,)).fetchone())
        ck.add(FAIL if here else PASS, name,
               (f"{here} of {len(slugs)} rows the ledger wrote are here, and"
                " the corpus has no regnal_year_from_date column: python3 -m"
                " etl.regnalbetween <db> --apply") if here
               else "no entry is marked, and no row the ledger wrote is here")
        return
    got = refile.entries_held(db, rb.LEDGER)
    n = got["entries"]
    bad = rb.stale(db)
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} have lost their year again"
               f" (first: {got['unwritten'][0]}): python3 -m etl.regnalbetween"
               " <db> --apply")
    elif bad:
        ck.add(FAIL, name,
               f"{len(bad)} of {n} are no longer between rows that give their"
               f" year (first: {bad[0][0]} holds {bad[0][1]}, now"
               f" {bad[0][2]}): python3 -m etl.regnalbetween <db> --revert,"
               " then --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name, f"all {n} hold their year, and the rows either"
                           " side still give it")


def check_every_own_margin_day_is_still_held(db, ck: Checks):
    """An act `etl.ownday` gave the day printed beside it still holds it.

    The pass dated undated acts that carried the LAST margin date their page
    read (17 on 2026-11-18, `June 80.` beside acts of May 28 to June 29),
    each where the Archive's text read by position and a read of the scan
    agree. A re-ingest of one of these volumes reads the djvu text in its
    order again and gives every act on such a page that last date once
    more, misread, so undated, with nothing to say so. Read off the corpus,
    never the ledger's status column; a slug this corpus does not hold is
    another corpus's."""
    import os
    from etl import ownday, refile
    if not os.path.exists(ownday.LEDGER):
        ck.add(PASS, "every own margin day is still held",
               "no ledger: etl.ownday has written nothing")
        return
    got = refile.entries_held(db, ownday.LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, "every own margin day is still held",
               f"{len(got['unwritten'])} of {n} carry another act's day"
               f" again (first: {got['unwritten'][0]}): python3 -m etl.ownday"
               " <db> --apply --cache <gap_cache>")
    elif got["drifted"]:
        ck.add(WARN, "every own margin day is still held",
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, "every own margin day is still held",
               f"all {n} hold the day printed beside them")


def check_every_refused_regnal_year_is_still_cleared(db, ck: Checks):
    """A regnal year `etl.regnalrefused` cleared, one its row's own page heads
    refused and the parser kept, is still cleared, or holds the year a later
    pass gave it (`etl.regnalbetween`'s, from the rows either side); and a
    year (and date) it wrote where the row's own clause names one, read two
    ways of three or read on its scan naming its roll's year, still stands. A
    re-ingest by a parser that still keeps the refused number puts it back,
    a year the record does not state, and `etl.regnalbetween` then reads it
    as one. Read off the corpus, never the ledger's status column."""
    import os
    from etl import regnalrefused
    name = "every refused regnal year is still cleared"
    if not os.path.exists(regnalrefused.LEDGER):
        ck.add(PASS, name, "no ledger: etl.regnalrefused has cleared nothing")
        return
    got = regnalrefused.held(db)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} hold the refused year again"
               f" (first: {got['unwritten'][0]}): python3 -m"
               " etl.regnalrefused <db> --apply --texts <texts>, then"
               " python3 -m etl.regnalbetween <db> --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        over = len(got["written_over"])
        ck.add(PASS, name, f"all {n} hold what it wrote (cleared, or the"
               " year their own clause names)"
               + (f", {over} of them given the year the rows either side"
                  " state (etl.regnalbetween)" if over else "")
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_every_lost_page_row_is_still_held(db, ck: Checks):
    """A row `etl.lostpages` added, an act printed on a page the Archive
    served as its outage page when its volume was read, is still in the
    corpus as that reading (its slug, volume, text, order, page and leaf as
    written), and where the pages are on this machine each one's bytes are
    still the ledger's. A re-ingest of any of its three volumes would drop
    the rows with nothing to say so, and a page whose bytes moved is no longer
    the page that was read on its scan. A date, regnal year or act type a
    later pass wrote over is counted, not failed: those passes own them.
    Read off the corpus, never the ledger's status column alone."""
    import os
    from etl import lostpages
    name = "every row added from a lost page is still held"
    got = lostpages.rows_held(db, lostpages.ROWS)
    pages, moved_pages, absent = "the pages are not on this machine", [], []
    if os.path.isdir(lostpages.PAGES) and os.path.exists(lostpages.LEDGER):
        ledger = lostpages.read_csv(lostpages.LEDGER, lostpages.LEDGER_FIELDS)
        laid, refused = lostpages.laid_pages(ledger, lostpages.PAGES)
        moved_pages = [f"{i} leaf {leaf}" for i, leaf, why in refused
                       if "SHA-256" in why]
        absent = [f"{i} leaf {leaf}" for i, leaf, why in refused
                  if "missing" in why]
        pages = f"{len(laid)} of {len(ledger)} pages' bytes the ledger's"
    n = got["entries"]
    if got["missing"] or got["moved"] or moved_pages:
        why = []
        if got["missing"]:
            why.append(f"{len(got['missing'])} of {n} gone (first:"
                       f" {got['missing'][0]}; a re-ingest of the volume drops"
                       " them): python3 -m etl.lostpages <db> --apply puts"
                       " them back")
        if got["moved"]:
            why.append(f"{len(got['moved'])} of {n} read otherwise (first:"
                       f" {got['moved'][0]}): a later pass rewrote an added"
                       " reading; read it before anything else is written")
        if moved_pages:
            why.append(f"{len(moved_pages)} pages' SHA-256 not the ledger's"
                       f" ({', '.join(moved_pages[:3])}): not the page read")
        ck.add(FAIL, name, "; ".join(why))
    elif absent:
        ck.add(WARN, name, f"all {n} rows held, but {len(absent)} of the"
               f" ledger's pages are missing here ({', '.join(absent[:3])})")
    elif not n:
        ck.add(PASS, name, "no row: etl.lostpages has added nothing"
               f" ({lostpages.ROWS} absent or holding no acted row); " + pages)
    else:
        over = len(got["written_over"])
        ck.add(PASS, name, f"all {n} are held as that reading"
               + (f", {over} with a value a later pass wrote" if over else "")
               + "; " + pages)


def check_every_date_read_past_the_wanting_rolls_still_holds(db, ck: Checks):
    """A row `etl.wantingrolls` gave the date its volume's own text gives,
    past a gap in the surviving rolls, still holds it. A re-ingest of either
    volume by a parser without the bridge puts every row after the gap back
    in the gap's last year, with nothing to say so. Read off the corpus,
    never the ledger's status column; a slug this corpus does not hold is
    another corpus's."""
    import os
    from etl import refile, wantingrolls
    name = "every date read past the wanting rolls still holds"
    if not os.path.exists(wantingrolls.LEDGER):
        ck.add(PASS, name, "no ledger: etl.wantingrolls has written nothing")
        return
    got = refile.entries_held(db, wantingrolls.LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} hold the stuck year again"
               f" (first: {got['unwritten'][0]}): python3 -m"
               " etl.wantingrolls <db> --apply --texts <texts>")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name, f"all {n} hold the date their text gives"
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_every_turnover_year_its_page_prints_still_holds(db, ck: Checks):
    """A writ of the turnover of 1 to 2 Henry III in the Patent Rolls of
    1216-1225 `etl.latinturnover` gave the year the editors print over it
    (1217, where it was held a year early or late) still holds it. A
    re-ingest by a parser that reads a safe conduct's term as its writ's
    year, or the turnover rule's arithmetic alone, puts them back with
    nothing to say so. Read off the corpus, never the ledger's status
    column; a slug this corpus does not hold is another corpus's."""
    import os
    from etl import latinturnover, refile
    name = "every turnover year its page prints still holds"
    if not os.path.exists(latinturnover.LEDGER):
        ck.add(PASS, name, "no ledger: etl.latinturnover has written nothing")
        return
    got = refile.entries_held(db, latinturnover.LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} hold the year the turnover"
               f" misdated again (first: {got['unwritten'][0]}): python3 -m"
               " etl.latinturnover <db> --cache <tess_cache> --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name, f"all {n} hold the year printed over them"
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_every_year_a_roll_heading_gives_still_holds(db, ck: Checks):
    """A row of the Rotuli Chartarum `etl.rollheadingyears` gave the year its
    roll's own heading gives (or marked uncertain, where the heading gives
    its day two years) still holds it. A re-ingest by a parser that reads no
    roll heading puts the four runs back in the year the clauses carried,
    with nothing to say so. Read off the corpus, never the ledger's status
    column; a slug this corpus does not hold is another corpus's."""
    import os
    from etl import refile, rollheadingyears
    name = "every year a roll heading gives still holds"
    if not os.path.exists(rollheadingyears.LEDGER):
        ck.add(PASS, name, "no ledger: etl.rollheadingyears has written"
               " nothing")
        return
    got = refile.entries_held(db, rollheadingyears.LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} hold the carried year again"
               f" (first: {got['unwritten'][0]}): python3 -m"
               " etl.rollheadingyears <db> --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name, f"all {n} hold the year their roll's heading"
               " gives" + (f"; {got['absent']} are not in this corpus"
                           if got["absent"] else ""))


def check_every_ipm_year_as_above_is_still_held(db, ck: Checks):
    """An inquisition `etl.writdate --as-above` gave the regnal year of the
    record its "as above" refers to still holds it.

    84 entries of the Henry VII calendar on 2026-12-15. A re-ingest of the
    volume reads the record again with no date and no year, and nothing would
    say so. Read off the corpus, never the ledger's status column."""
    import os
    from etl import refile, writdate
    name = "every regnal year read 'as above' is still held"
    if not os.path.exists(writdate.AS_ABOVE_LEDGER):
        ck.add(PASS, name, "no ledger: etl.writdate --as-above has written"
               " nothing")
        return
    got = refile.entries_held(db, writdate.AS_ABOVE_LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} hold no year again (first:"
               f" {got['unwritten'][0]}): python3 -m etl.writdate <db>"
               " --as-above --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name, f"all {n} hold the year of the record they refer"
               " to" + (f"; {got['absent']} are not in this corpus"
                        if got["absent"] else ""))


def check_every_ipm_year_its_own_clause_states_is_still_held(db, ck: Checks):
    """An inquisition `etl.writdate --own-clause` gave the regnal year its own
    dating clause prints still holds it.

    94 entries of the Henry VII calendar on 2026-12-15, each with no date
    ("the last day of October, 15 Henry VII"). A re-ingest of the volume
    reads the record again with no year, and nothing would say so. Read off
    the corpus, never the ledger's status column."""
    import os
    from etl import refile, writdate
    name = "every regnal year an inquisition's own clause prints is still held"
    if not os.path.exists(writdate.OWN_LEDGER):
        ck.add(PASS, name, "no ledger: etl.writdate --own-clause has written"
               " nothing")
        return
    got = refile.entries_held(db, writdate.OWN_LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} hold no year again (first:"
               f" {got['unwritten'][0]}): python3 -m etl.writdate <db>"
               " --own-clause --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name, f"all {n} hold the year their own clause prints"
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_every_writ_date_read_twice_is_still_held(db, ck: Checks):
    """An inquisition `etl.writdate` dated from its writ line still holds it.

    The pass wrote a date and a STATED regnal year where the stored reading
    and the Tesseract reading of the same page print the same writ day, month
    and number (43 entries on 2026-11-11). A re-ingest of an IPM volume reads
    the Archive's text again, misreads the same king's name, and leaves them
    undated, with nothing to say so. Read off the corpus, never the ledger's
    status column; a slug this corpus does not hold is another corpus's."""
    import os
    from etl import refile, writdate
    if not os.path.exists(writdate.LEDGER):
        ck.add(PASS, "every writ date read twice is still held",
               "no ledger: etl.writdate has written nothing")
        return
    got = refile.entries_held(db, writdate.LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, "every writ date read twice is still held",
               f"{len(got['unwritten'])} of {n} are undated again (first:"
               f" {got['unwritten'][0]}): python3 -m etl.writdate <db>"
               " --apply --cache <tess_cache>")
    elif got["drifted"]:
        ck.add(WARN, "every writ date read twice is still held",
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, "every writ date read twice is still held",
               f"all {n} hold the date and regnal year their writ prints"
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_every_inq_misc_dateline_read_is_still_held(db, ck: Checks):
    """An Inquisitions Miscellaneous row `etl.inqmiscdate` dated still holds it.

    The pass wrote a date, a stated regnal year and the king where the
    entry's own dateline, its numeral misread ("13 Edward 11."), gives by one
    reading the year the editors print beside it (71 entries on 2026-12-05,
    one put back), and with `--second-reading` where the Tesseract reading
    of the same record does, the two one glyph apart (6 more: 76 held),
    and with `--witnesses` where the dateline and bracket disagree as
    printed and two families of witnesses name one candidate.
    A rebuild of either volume reads the same scan with the same parser and
    leaves them undated and filed under Henry III, with nothing to say so.
    Read off the corpus, never the ledger's status column; a slug this
    corpus does not hold is another corpus's."""
    import os
    from etl import inqmiscdate, refile
    name = "every inq-misc dateline read is still held"
    if not os.path.exists(inqmiscdate.LEDGER):
        ck.add(PASS, name, "no ledger: etl.inqmiscdate has written nothing")
        return
    got = refile.entries_held(db, inqmiscdate.LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        # --second-reading proposes the first reading's cells too, so it
        # writes back both; a row only the second reading dated comes back
        # only through it (an independent review, 2026-12-05: --apply alone
        # left the gate red on the six it dated).
        # --witnesses (2026-12-06) judges only what the second reading
        # leaves, so it is named beside it: --apply alone would withdraw
        # its rows after a revert, as it would the second reading's.
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} are undated again (first:"
               f" {got['unwritten'][0]}): python3 -m etl.inqmiscdate <db>"
               " --second-reading --witnesses --apply (it reads the"
               " Tesseract cache, data/aalt/tess_cache.nosync; without the"
               " cache, --apply alone writes back the first reading's rows)")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name,
               f"all {n} hold the date, regnal year and king their dateline"
               " gives, or the witnesses named" + (f"; {got['absent']} are not in this corpus"
                           if got["absent"] else ""))


def check_every_date_carried_from_a_second_reading_still_stands(db, ck: Checks):
    """A row `etl.twindate` dated from its second reading still holds it, and
    the second reading still holds the date carried.

    The pass carried a date across a pair of readings of one writ only where
    the row's own margin prints the twin's day and its own page the twin's
    year (21 rows on 2026-12-06). A re-ingest of either volume can leave the
    row undated again, and a later pass can re-date the twin, so a date
    carried from it would no longer have its witness; both say so here.
    Read off the corpus, never the ledger's status column; a slug this
    corpus does not hold is another corpus's."""
    import os
    from etl import refile, twindate
    name = "every date carried from a second reading still stands"
    if not os.path.exists(twindate.LEDGER):
        ck.add(PASS, name, "no ledger: etl.twindate has written nothing")
        return
    got = refile.entries_held(db, twindate.LEDGER)
    moved = twindate.twins_moved(db)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} are undated again (first:"
               f" {got['unwritten'][0]}): python3 -m etl.twindate <db>"
               " --cache <tess_cache> --apply")
    elif moved:
        ck.add(FAIL, name,
               f"{len(moved)} of {n} carry a date their second reading no"
               f" longer holds (first: {moved[0]}): python3 -m etl.twindate"
               " <db> --revert, then --cache <tess_cache> --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name,
               f"all {n} hold the date their second reading holds"
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_every_entry_marked_by_name_is_still_marked(db, ck: Checks):
    """An entry `etl.sequence --only` marked uncertain by name is still marked.

    The pass marks a date uncertain where its printed order refutes it; by
    name (`--only`) only where a reading of the scan has proved the date
    wrong, every original on record (four acts of CPR 1232-47 on
    2026-11-19). A rebuild re-reads the volume and presents the wrong date as
    a fact again, and a bare `--apply` would mark it again only while its
    neighbours still refute it. Read off the corpus, never the ledger's
    status column; a slug this corpus does not hold is another corpus's."""
    import os
    from etl import refile, sequence
    name = "every entry marked uncertain by name is still marked"
    if not os.path.exists(sequence.LEDGER):
        ck.add(PASS, name, "no ledger: etl.sequence --only has marked nothing")
        return
    got = refile.entries_held(db, sequence.LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} present their date as a fact"
               f" again (first: {got['unwritten'][0]}): python3 -m"
               f" etl.sequence <db> --apply --only {got['unwritten'][0]}"
               " --because <the ledger's why>")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        lifted = got["written_over"]
        ck.add(PASS, name,
               f"all {n} are marked uncertain"
               + (f", or the mark was lifted by a later pass that gave the"
                  f" date its page prints ({len(lifted)}: {', '.join(lifted)})"
                  if lifted else "")
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_every_escheat_year_between_its_neighbours_is_still_held(db, ck: Checks):
    """A Calendarium row `etl.escheatyears --between` dated still holds it.

    The pass wrote the regnal year, the reign and the reference of rows
    under a heading the parser could not read that stands alone between two
    dated years of one king (38 Edward III between 37 and 39, 2026-11-19).
    A re-ingest files them under Edward I again with no year, and nothing
    else would say so. Read off the corpus, never the ledger's status."""
    import os
    from etl import escheatyears, refile
    name = "every escheat year between its neighbours is still held"
    if not os.path.exists(escheatyears.BETWEEN_LEDGER):
        ck.add(PASS, name, "no ledger: etl.escheatyears --between has"
                           " written nothing")
        return
    got = refile.entries_held(db, escheatyears.BETWEEN_LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} have lost their year again"
               f" (first: {got['unwritten'][0]}): python3 -m"
               " etl.escheatyears <db> --between --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name,
               f"all {n} hold their year"
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_every_escheat_year_read_king_first_is_still_held(db, ck: Checks):
    """A Calendarium row `etl.escheatyears` gave its heading's year still holds it.

    The pass wrote the regnal year, the reign and the reference of 194 rows
    whose heading prints the king first ("de anno Henrici Quarti Undecimo",
    2026-11-18). `parse_escheat` reads that heading as the year 4, so a
    re-ingest of volume III files them under Edward I again with no year,
    and nothing else would say so. Read off the corpus, never the ledger's
    status column; a slug this corpus does not hold is another corpus's."""
    import os
    from etl import escheatyears, refile
    name = "every escheat year read king first is still held"
    if not os.path.exists(escheatyears.LEDGER):
        ck.add(PASS, name, "no ledger: etl.escheatyears has written nothing")
        return
    got = refile.entries_held(db, escheatyears.LEDGER)
    n = got["entries"]
    if got["unwritten"]:
        ck.add(FAIL, name,
               f"{len(got['unwritten'])} of {n} have lost their year again"
               f" (first: {got['unwritten'][0]}): python3 -m"
               " etl.escheatyears <db> --apply")
    elif got["drifted"]:
        ck.add(WARN, name,
               f"{len(got['drifted'])} of {n} hold a third value another"
               f" pass wrote (first: {got['drifted'][0]})")
    else:
        ck.add(PASS, name,
               f"all {n} hold the year their heading prints"
               + (f"; {got['absent']} are not in this corpus"
                  if got["absent"] else ""))


def check_no_date_is_a_year_early_at_its_regnal_turnover(db, ck: Checks):
    """No entry is dated exactly one year early at its own regnal turnover.

    The narrow, repairable core of the check above, stated as its own
    invariant so that a regression announces itself. 17,032 entries were in
    this state on 2026-09-29 -- in 122 volumes ingested by a path that never
    ran `etl.aalt.reader.settle_regnal_years` -- and nothing said so for a
    month, because a corpus carrying the fault looks exactly like a corpus
    without it. `etl.regnalturnover` repaired them in place by CALLING that
    rule rather than restating it; this asks the same question of the result.

    Deliberately narrower than `check_dates_start_after_their_own_regnal_year`
    in three ways, each of which is a class that repair may not touch. The
    entry's reign must be the reign its volume is a calendar OF, because where
    the two disagree the reign is the doubtful part. The move must be exactly
    +1 year, because the turnover WINDOW is not the fault's SIGNATURE: two
    served entries land in the window while wanting to move BACKWARDS three
    years, which is a misread numeral and not this fault. And a regnal number
    belonging to no part of the reign is out of scope, because the only repair
    for it withdraws the date.

    So this check can be green while the broader one is red, and that is the
    point: the broader one counts four faults together and cannot go green
    until all four are dealt with, which is why its own message has been
    naming "a rebuild" as its repair unheeded since August."""
    from etl.aalt import reigns
    stated = stated_regnal_sql(db, "e")      # never a year counted from the date
    cur = db.execute(
        f"SELECT m.short_code, {stated} AS regnal_year, e.entry_date,"
        " e.slug, vm.short_code AS vol_code"
        " FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
        " JOIN volumes v ON v.id = e.volume_id"
        " LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
        f" WHERE e.entry_date IS NOT NULL AND {stated} IS NOT NULL"
        "   AND length(e.entry_date) = 10")
    seen = early = 0
    other_reign = not_one_year = 0
    worst = None
    for code, regnal, iso, slug, vol_code in cur:
        start = reigns.regnal_start(code, regnal)
        if not start:
            continue
        seen += 1
        y, mo, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        if not (mo == start[1] and d < start[2]):
            continue                      # not in the window the rule governs
        exact = reigns.reign_year_exact(code, regnal, mo, d)
        if exact is None or exact == y:
            continue
        if exact != y + 1:
            not_one_year += 1
            continue
        if vol_code and vol_code != code:
            other_reign += 1
            continue
        early += 1
        if worst is None:
            worst = (f"{slug} says {iso} in regnal {regnal} {code}, whose year"
                     f" began {start[0]}-{start[1]:02d}-{start[2]:02d}, so it"
                     f" is {exact}")
    ck.add(PASS if early == 0 else FAIL,
           "no date is a year early at its own regnal turnover",
           (f"{early} of {seen} dated entries carrying a regnal year are"
            f" exactly one year early in their accession-month window and sit"
            f" in a volume of their own reign, so the arithmetic settles them:"
            f" repair with python3 -m etl.regnalturnover <db> --apply."
            f" First: {worst}") if early
           else (f"all {seen} dated entries carrying a regnal year agree with"
                 f" it at the turnover; {other_reign} more are one year early"
                 f" but carry a reign their volume is not a calendar of and"
                 f" {not_one_year} land in the window while wanting to move by"
                 f" some other number of years, and both classes are left to"
                 f" the check above, which counts them"))


def _written_over_note(held: dict) -> str:
    """A gate's word for the entries a later pass wrote over: their cells
    hold that pass's value, from exactly the one this ledger wrote
    (`refile.LATER_LEDGERS`), so they count as written and are named."""
    n = len(held.get("written_over", ()))
    return (f"; {n} of them since written over by a later pass"
            f" (refile.LATER_LEDGERS: etl.collapsedday's day, a relink,"
            f" etl.regnalturnover --range's year), from exactly the value"
            f" this ledger wrote" if n else "")


def check_no_turnover_its_own_page_settles_is_undone(db, ck: Checks):
    """No entry a year early at a turnover its own page settled has lost
    the date that page gave it -- and the ones no page settles are counted.

    The check above is narrow so that it can be green, and on 2026-10-02 it
    was green while 606 entries were a year early at their turnover in two
    shapes it deliberately does not count: 366 entries of a king's FIRST
    regnal year that `etl.refile` had filed under his predecessor, because
    the month-only rule dated them before his accession -- under the wrong
    king "regnal year 1" began decades before their date, so nothing here
    ever saw them -- and 240 in a volume whose majority king is another's.
    `etl.regnalturnover --reach` re-dates them (and refiles the first years)
    where the reign is one the volume prints at that point AND the entry's
    own page prints the year the arithmetic gives.

    THIS ONE ASKS THE LEDGER, for the reason
    `check_no_held_back_year_has_come_undone` gives: the second witness is a
    page in the Tesseract cache, on one machine and not in the database, so
    a rebuild that undid the repair would only hand the survey a class it
    cannot judge. Unlike that check it reads each cell's state off THIS
    corpus (`refile._holds`) rather than believing the file's status, which
    is the lesson of the reign-day correction: a committed ledger says
    `acted` about the corpus it was run against, not about this one. It
    also counts what `survey` still reaches, so the class stays visible."""
    from etl import regnalturnover
    path = regnalturnover.REACH_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    more = len(regnalturnover.survey(db)["reach"])
    name = "no year-early turnover its own page settled has come undone"
    if not os.path.exists(path):
        ck.add(PASS if not more else FAIL, name,
               (f"{more} entries are a year early at a regnal turnover the"
                f" check above does not count -- a first year filed under the"
                f" predecessor, or a reign its volume prints beside another"
                f" -- and no ledger at {rel} says which of them their own page"
                f" settles: run python3 -m etl.regnalturnover <db> --reach"
                f" --write-ledger, then --reach --apply, on the machine"
                f" holding the Tesseract cache") if more else
               f"no entry is a year early at such a turnover, and there is"
               f" no ledger at {rel}")
        return
    held = regnalturnover.reach_held(db, path)
    bad = held["unwritten"] + held["drifted"]
    n = held["entries"]
    if bad:
        ck.add(FAIL, name,
               f"{len(bad)} of the {n} entries {rel} says their own page"
               f" settles do not carry the date it gives them"
               f" ({len(held['unwritten'])} still hold the old value,"
               f" {len(held['drifted'])} a third): repair with python3 -m"
               f" etl.regnalturnover <db> --reach --apply, on the machine"
               f" holding the Tesseract cache. First: {bad[0]}")
        return
    ck.add(PASS, name,
           f"all {n} entries {rel} says their own page settles carry the"
           f" date it gives them"
           + (f"; {held['absent']} name a slug this corpus does not hold, so"
              f" it is not the corpus they were reached in"
              if held["absent"] else "")
           + _written_over_note(held)
           + f"; {more} more are a year early at such a turnover with no"
             f" page here that settles them, and the reasons are printed by"
             f" python3 -m etl.regnalturnover <db> --reach")


def check_no_misread_reign_its_own_page_settles_is_undone(db, ck: Checks):
    """No entry its own page refiled under its volume's reign has gone back
    to the predecessor's -- and the ones no page settles are counted.

    Close Rolls Edward III vol. 4 prints `12 EDWARD III.` over `1338.` on
    leaf 521, and Tesseract read `12 EDWARD II.`: a dropped I, so the acts
    under that head were filed under Edward II and dated 1318-19 by his
    arithmetic with a figure he really had, and no impossible-figure test
    could see them. On the served corpus of 2026-10-03 the shape held 686
    entries in 5 volumes whose own page prints the volume's reign's year and
    no other -- 663 Edward III acts filed under Edward II, and 23 of 11
    Edward IV filed under Henry VI -- and `etl.regnalturnover --reign`
    refiles and re-dates them. A ledger row the corpus now holds a third
    value for is a WARN, not a FAIL: it is not the old fault come back, and
    `--reign --apply` could never propose it again.

    It asks the ledger, as the reach's check beside it does and for its
    reason: the second witness is a page in the Tesseract cache, on one
    machine, so a rebuild that undid the repair would only hand the survey a
    class it cannot judge. Each cell's state is read off THIS corpus
    (`refile._holds`), never the file's status, and the class the survey
    still finds is counted so that it stays visible."""
    from etl import regnalturnover
    path = regnalturnover.MISREAD_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    more = len(regnalturnover.survey(db)["reign"])
    name = "no misread reign its own page settled has come undone"
    if not os.path.exists(path):
        ck.add(PASS if not more else FAIL, name,
               (f"{more} entries are filed under the predecessor of their"
                f" volume's reign after the volume had printed its own, and"
                f" no ledger at {rel} says which of them their own page"
                f" settles: run python3 -m etl.regnalturnover <db> --reign"
                f" --write-ledger, then --reign --apply, on the machine"
                f" holding the Tesseract cache") if more else
               f"no entry is filed under its volume's predecessor after the"
               f" volume's own reign, and there is no ledger at {rel}")
        return
    held = regnalturnover.misread_held(db, path)
    n = held["entries"]
    if held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {n} entries {rel} says their"
               f" own page refiles hold the old king or date again: repair"
               f" with python3 -m etl.regnalturnover <db> --reign --apply, on"
               f" the machine holding the Tesseract cache. First:"
               f" {held['unwritten'][0]}")
        return
    if held["drifted"]:
        # A third value is not the old fault come back, and --reign --apply
        # cannot propose it again (the row is no longer filed under the
        # predecessor), so naming that command would be a remedy that never
        # clears: a later pass or a hand moved it, and this says which.
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {n} entries {rel} says their"
               f" own page refiles now carry a third value -- a later pass,"
               f" a rebuild or a hand moved them, and --reign --revert leaves"
               f" them alone and names them. First: {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           f"all {n} entries {rel} says their own page refiles carry the"
           f" king and date it gives them"
           + (f"; {held['absent']} name a slug this corpus does not hold, so"
              f" it is not the corpus they were refiled in"
              if held["absent"] else "")
           + _written_over_note(held)
           + f"; {more} more are filed under their volume's predecessor"
             f" after its own reign with no page here that settles them, and"
             f" the reasons are printed by python3 -m etl.regnalturnover <db>"
             f" --reign")


def check_no_range_head_its_own_page_settled_is_undone(db, ck: Checks):
    """No act its running head's range dated a year from its own page, and
    `etl.regnalturnover --range` re-dated by that page, has come undone.

    CPR 1232-47 prints the king's roll of his campaign in Poitou and Gascony
    under `26—27 HENRY III.` on every recto from page 306 to page 340, and
    the parser's `_REGNAL_RE` reads the SECOND number of a range. So the
    acts of May to October 1242 at Pons, Saintes, Tonnay, Taillebourg,
    Blaye and La Sauve were dated by 27 Henry III, in 1243, while each of
    those pages prints `1242.` (found 2026-11-11 by the kings' absences:
    the king at Saintes a year after Saintes fell). On the served corpus of
    2026-11-18 the pass re-dated the acts whose page prints one year that an
    earlier number of the range gives their day; the rest it names.

    It asks the ledger, as the reach's and the reign's checks do and for
    their reason: the second witness is a page in the Tesseract cache, on
    one machine. Each cell's state is read off THIS corpus, never the file's
    status; a third value is a WARN, as theirs is."""
    from etl import regnalturnover
    path = regnalturnover.RANGE_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    name = "no act its range head's own page re-dated has come undone"
    if not os.path.exists(path):
        ck.add(PASS, name,
               f"there is no ledger at {rel}, so no act under a range head"
               f" has been re-dated here; python3 -m etl.regnalturnover <db>"
               f" --range --cache <the Tesseract cache> reports the class")
        return
    held = regnalturnover.range_held(db, path)
    n = held["entries"]
    if held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {n} entries {rel} says their"
               f" own page re-dates hold the range head's second year again:"
               f" repair with python3 -m etl.regnalturnover <db> --range"
               f" --apply, on the machine holding the Tesseract cache. First:"
               f" {held['unwritten'][0]}")
        return
    if held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {n} entries {rel} says their"
               f" own page re-dates now carry a third value -- a later pass,"
               f" a rebuild or a hand moved them, and --range --revert leaves"
               f" them alone and names them. First: {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           f"all {n} entries {rel} says their own page re-dates carry the"
           f" date, year and regnal year it gives them"
           + (f"; {held['absent']} name a slug this corpus does not hold, so"
              f" it is not the corpus they were re-dated in"
              if held["absent"] else "")
           + _written_over_note(held))


def check_no_head_read_with_its_threes_as_eights_has_come_undone(
        db, ck: Checks):
    """No row `etl.regnalturnover --threes` gave the regnal year its own day
    falls in has come undone.

    CPR 1247-58 prints `33 HENRY III.` over leaves 45 to 64 in a flat-topped
    bold 3, and the TSV reads `88`: a regnal year Henry III never had, so the
    parser dated those acts by their page's margin year and kept the 88. On
    the served corpus of 2026-11-21 the pass gave 210 of them 33, the one
    reading of 88 with 3s for 8s their own day falls in, on pages printing
    the one year they carry (`1249.`).

    It asks the ledger, as the range check does and for its reason: the
    second witness is a page in the Tesseract cache, on one machine. Each
    cell's state is read off THIS corpus, never the file's status; a third
    value is a WARN, as theirs is."""
    from etl import regnalturnover
    path = regnalturnover.THREES_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    name = "no head's 3s read as 8s, re-read by its own day, has come undone"
    if not os.path.exists(path):
        ck.add(PASS, name,
               f"there is no ledger at {rel}, so no head read with its 3s as"
               f" 8s has been re-read here; python3 -m etl.regnalturnover"
               f" <db> --threes --cache <the Tesseract cache> reports the"
               f" class")
        return
    held = regnalturnover.threes_held(db, path)
    n = held["entries"]
    if held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {n} entries {rel} gave the"
               f" regnal year their day falls in state the misread number"
               f" again: repair with python3 -m etl.regnalturnover <db>"
               f" --threes --apply, on the machine holding the Tesseract"
               f" cache. First: {held['unwritten'][0]}")
        return
    if held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {n} entries {rel} gave the"
               f" regnal year their day falls in now carry a third value -- a"
               f" later pass, a rebuild or a hand moved them, and --threes"
               f" --revert leaves them alone and names them. First:"
               f" {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           f"all {n} entries {rel} gave the regnal year their own day falls"
           f" in still carry it"
           + (f"; {held['absent']} name a slug this corpus does not hold, so"
              f" it is not the corpus they were written in"
              if held["absent"] else "")
           + _written_over_note(held))


def check_no_one_digit_head_reading_has_come_undone(db, ck: Checks):
    """No row `etl.regnalturnover --one-digit` gave the one digit its head
    prints has come undone.

    CPR 1307-13 prints `3 EDWARD II.` over leaves 204 to 250 and the TSV
    reads `38`: a regnal year Edward II never had, so the parser dated those
    acts by their page's margin year and kept the 38. Every head over the
    class was read on its scan into `heads_seen.csv` (2026-11-23), and the
    pass gives a row the one digit read there where its own day falls in it
    and its page prints the one year it carries.

    It asks the ledger, as the threes check does and for its reason: the
    page witness is in the Tesseract cache, on one machine. Each cell's
    state is read off THIS corpus, never the file's status; a third value
    is a WARN, as theirs is."""
    from etl import regnalturnover
    path = regnalturnover.ONE_DIGIT_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    name = "no one-digit head read as two, re-read on its scan, has come undone"
    if not os.path.exists(path):
        ck.add(PASS, name,
               f"there is no ledger at {rel}, so no one-digit head read as two"
               f" has been re-read here; python3 -m etl.regnalturnover <db>"
               f" --one-digit --cache <the Tesseract cache> reports the class")
        return
    held = regnalturnover.one_digit_held(db, path)
    n = held["entries"]
    if held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {n} entries {rel} gave the"
               f" one digit their head prints state the two-figure misreading"
               f" again: repair with python3 -m etl.regnalturnover <db>"
               f" --one-digit --apply, on the machine holding the Tesseract"
               f" cache. First: {held['unwritten'][0]}")
        return
    if held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {n} entries {rel} gave the"
               f" one digit their head prints now carry a third value -- a"
               f" later pass, a rebuild or a hand moved them, and --one-digit"
               f" --revert leaves them alone and names them. First:"
               f" {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           f"all {n} entries {rel} gave the one digit their head prints"
           f" still carry it"
           + (f"; {held['absent']} name a slug this corpus does not hold, so"
              f" it is not the corpus they were written in"
              if held["absent"] else "")
           + _written_over_note(held))


def check_no_iowa_head_read_on_its_pdf_redating_has_come_undone(
        db, ck: Checks):
    """No dated Iowa row `etl.regnalturnover --iowa` re-dated by its page,
    read on its PDF, has come undone.

    The Iowa reader dated 109 rows outside their book's printed years by a
    head its text layer misread (`14` for `44 HENRY III.`, `3` for `8
    EDWARD III.`, a range `12—14` by its second number), read on their
    scans on 2026-11-19. The pass re-dates a row where the head and the
    margin year, each read on a crop of the page PDF
    (`iowa_heads_seen.csv`; on a page printing two years, the year in force
    at the row's own line, `iowa_rows_seen.csv`), meet in one regnal year
    for its own day. It
    asks the ledger, as the range check does and for its reason: the
    witness is a crop on one machine. Each cell's state is read off THIS
    corpus, never the file's status; a third value is a WARN."""
    from etl import regnalturnover
    path = regnalturnover.IOWA_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    name = "no dated Iowa row its page read on its PDF re-dated has come undone"
    if not os.path.exists(path):
        ck.add(PASS, name,
               f"there is no ledger at {rel}, so no dated Iowa row has been"
               f" re-dated by a page read on its PDF here; python3 -m"
               f" etl.regnalturnover <db> --iowa reports the class")
        return
    held = regnalturnover.iowa_held(db, path)
    n = held["entries"]
    if held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {n} entries {rel} says their"
               f" own page re-dates hold the misread head's year again:"
               f" repair with python3 -m etl.regnalturnover <db> --iowa"
               f" --apply --texts <the Iowa texts>. First:"
               f" {held['unwritten'][0]}")
        return
    if held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {n} entries {rel} says their"
               f" own page re-dates now carry a third value -- a later pass,"
               f" a rebuild or a hand moved them, and --iowa --revert leaves"
               f" them alone and names them. First: {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           f"all {n} entries {rel} says their own page re-dates carry the"
           f" date, year and regnal year it gives them"
           + (f"; {held['absent']} name a slug this corpus does not hold, so"
              f" it is not the corpus they were re-dated in"
              if held["absent"] else "")
           + _written_over_note(held))


def check_no_iowa_row_carries_the_day_above_its_reading_settles(
        db, ck: Checks):
    """No dated Iowa row carries the act above's day where a reading of its
    own line on the scan settles its own.

    The Iowa reader gives an act whose margin date it did not take (the
    text layer lost `[Aug. 7.`, or read `Dec, 8.`, which its pattern
    refuses, or the margin prints a feast) the last date it took above it:
    five such acts were read on their crops on 2026-11-27, four of them a
    year out too. `etl.regnalturnover --iowa-day` gives such a row the day
    and the year its page prints, where a confirmed reading in
    `iowa_rows_seen.csv` settles them. This asks the pass itself, which
    reads only the recorded readings and the corpus, so a reading recorded
    and not written fails here, and asks its ledger, so a row it wrote that
    holds the act above's day again fails too. Each cell's state is read off
    THIS corpus, never the file's status; a third value is a WARN."""
    from etl import regnalturnover
    path = regnalturnover.IOWA_DAY_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    name = ("no dated Iowa row carries the act above's day where a reading"
            " of its own line settles its own")
    try:
        cells, left = regnalturnover.iowa_day_proposals(db)
    except (regnalturnover.IowaHeadsUnreadable,
            regnalturnover.TooManyIowaDays) as exc:
        ck.add(FAIL, name, str(exc))
        return
    pending = sorted({c["slug"] for c in cells})
    asked = len(pending) + sum(len(v) for v in left.values())
    if not asked:
        # A missing reading ledger, or a header renamed, reads as no
        # reading at all; that is a check that saw nothing, not a pass.
        ck.add(FAIL, name,
               f"no confirmed reading was read at"
               f" {os.path.relpath(regnalturnover.IOWA_ROWS_SEEN, regnalturnover.ROOT)},"
               f" so nothing was judged: the file is missing, or its"
               f" status, pdf, page or year column is not where the reader"
               f" looks")
        return
    held = (regnalturnover.iowa_day_held(db, path) if os.path.exists(path)
            else None)
    if held and held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {held['entries']} entries"
               f" {rel} gave the day printed beside them hold the act above's"
               f" day again: repair with python3 -m etl.regnalturnover <db>"
               f" --iowa-day --apply. First: {held['unwritten'][0]}")
        return
    if pending:
        ck.add(FAIL, name,
               f"{len(pending)} of the {asked} readings asked settle a day"
               f" this corpus does not carry: python3 -m etl.regnalturnover"
               f" <db> --iowa-day --apply gives it them. First: {pending[0]}")
        return
    if held and held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {held['entries']} entries"
               f" {rel} gave their own day now carry a third value: a later"
               f" pass, a rebuild or a hand moved them, and --iowa-day"
               f" --revert leaves them alone and names them. First:"
               f" {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           f"{asked} {'reading' if asked == 1 else 'readings'} asked, none"
           f" settling a day this corpus does not carry"
           + (f"; all {held['entries']} entries {rel} gave their own day"
              f" carry it" + _written_over_note(held) if held else
              f"; there is no ledger at {rel}"))


def check_no_john_row_stands_in_the_wrong_of_two_years(db, ck: Checks):
    """No act of John's stands in the one of two years his roll's order, the
    editors' note on a fragment or the reading of its scan gives to the other.

    John's regnal years ran Ascension to Ascension, so 16 John (8 May 1214 to
    27 May 1215) holds 8 to 27 May twice and the arithmetic gives the first:
    33 writs of the Close Roll of May 1215 and John's charter of 9 May 1215
    offering the barons arbitration were dated 1214 (2026-12-14). This asks
    the pass itself, `etl.regnalturnover --ascension`, which reads only the
    corpus and the recorded readings, so an act it would move, or an undated
    one its scan and its roll date, fails here, and asks its ledger, so one it
    moved that holds its old date again fails too.
    Each cell's state is read off THIS corpus; a third value is a WARN."""
    from etl import regnalturnover
    path = regnalturnover.ASCENSION_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    name = ("no act of John's stands in the wrong one of two years its"
            " regnal year holds its day in")
    try:
        cells, left = regnalturnover.ascension_proposals(db)
    except (regnalturnover.JohnDaysUnreadable,
            regnalturnover.TooManyAscension) as exc:
        ck.add(FAIL, name, str(exc))
        return
    pending = sorted({c["slug"] for c in cells})
    asked = len(pending) + sum(len(v) for v in left.values())
    held = (regnalturnover.ascension_held(db, path) if os.path.exists(path)
            else None)
    if held and held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {held['entries']} acts {rel}"
               f" re-dated hold their old date again: repair with python3 -m"
               f" etl.regnalturnover <db> --ascension --apply. First:"
               f" {held['unwritten'][0]}")
        return
    if pending:
        ck.add(FAIL, name,
               f"{len(pending)} of the {asked} acts asked stand in the other"
               f" year: python3 -m etl.regnalturnover <db> --ascension"
               f" --apply re-dates them. First: {pending[0]}")
        return
    if held and held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {held['entries']} acts {rel}"
               f" re-dated now carry a third value: a later pass, a rebuild or"
               f" a hand moved them, and --ascension --revert leaves them"
               f" alone and names them. First: {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           (f"{asked:,} acts asked, none to move" if asked else
            "no act of John's here has a day to ask about")
           + (f"; all {held['entries']} acts {rel} re-dated hold their new"
              f" date" + _written_over_note(held) if held else
              f"; there is no ledger at {rel}"))


def check_no_charter_cut_in_two_stands_undated_beside_its_other_half(
        db, ck: Checks):
    """No charter of the Rotuli Chartarum, nor writ of Rotuli Litterarum
    Clausarum I and II, the parser cut in two stands undated beside the dated
    other half that prints its own date.

    `parse_diplomatic` closes a charter at any day it reads, so a charter
    granting a weekly market ("per j. diem", "scilicet die Lune") was cut at
    that false day in its body, and the row below, the same charter's other
    half, holds its one dating clause: 45 such rows stood undated on
    2026-12-15 (§9 of docs/review/2026-12-14-johns-undated-charters-read.md).
    `etl.regnalturnover --cut` dates each by its other half; it asks the
    writs too since 2026-12-15 (52 written, §13 of the evidence). This asks the
    pass, so a row it would date fails here, and its ledger, so one it dated
    that holds its old date again fails too. It asks too, since 2026-12-15, a
    writ's own teste close the parser cut before its month, dated by its own
    day and the month opening the row below (10 written).
    Each cell's state is read off THIS corpus; a third value is a WARN."""
    from etl import regnalturnover
    path = regnalturnover.CUT_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    name = ("no charter or writ the parser cut in two stands undated beside"
            " its dated other half")
    try:
        cells, left = regnalturnover.cut_proposals(db)
    except regnalturnover.TooManyCut as exc:
        ck.add(FAIL, name, str(exc))
        return
    pending = sorted({c["slug"] for c in cells})
    asked = len(pending) + sum(len(v) for v in left.values())
    held = (regnalturnover.cut_held(db, path) if os.path.exists(path)
            else None)
    if held and held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {held['entries']} charters"
               f" and writs {rel} dated hold their old date again: repair"
               f" with python3 -m etl.regnalturnover <db> --cut --apply."
               f" First:"
               f" {held['unwritten'][0]}")
        return
    if pending:
        ck.add(FAIL, name,
               f"{len(pending)} of the {asked} charters and writs cut in"
               f" two stand"
               f" undated beside a dated other half: python3 -m"
               f" etl.regnalturnover <db> --cut --apply dates them."
               f" First: {pending[0]}")
        return
    if held and held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {held['entries']} charters and writs"
               f" {rel} dated now carry a third value: a later pass, a"
               f" rebuild or a hand moved them, and --cut --revert leaves"
               f" them alone and names them. First: {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           (f"charters and writs cut in two asked: {asked:,}, none to date"
            if asked else "no charter or writ here stands cut in two at a"
            " false day")
           + (f"; all {held['entries']} charters and writs {rel} dated hold"
              f" their new"
              f" date" + _written_over_note(held) if held else
              f"; there is no ledger at {rel}"))


def check_no_dorse_row_stands_a_year_after_its_membranes_face(db, ck: Checks):
    """No dorse row read a year late on its scan stands a year after the face
    of its own membrane.

    The editors of Rotuli Litterarum Clausarum I print a roll's dorses after
    its whole face, and the parser dated them by the face's last year: 44
    rows read on their scans on 2026-12-09 to 12 stood a year late, graded
    `uncertain` by name. A clerk wrote a membrane's dorse in the months he
    wrote its face, so `etl.regnalturnover --dorse` dates each by the dated
    face of its own membrane where that face names the year before (26 of
    the 44, and the undated `-00748` beside them, 2026-12-15). This asks the
    pass, so a row it would move fails here, and its ledger, so one it moved
    that holds its old date again fails too.
    Each cell's state is read off THIS corpus; a third value is a WARN."""
    from etl import regnalturnover
    path = regnalturnover.DORSE_LEDGER
    rel = os.path.relpath(path, regnalturnover.ROOT)
    name = ("no dorse row read a year late stands a year after the face of"
            " its own membrane")
    try:
        cells, left = regnalturnover.dorse_proposals(db)
    except regnalturnover.TooManyDorse as exc:
        ck.add(FAIL, name, str(exc))
        return
    pending = sorted({c["slug"] for c in cells})
    asked = len(pending) + sum(len(v) for v in left.values())
    held = (regnalturnover.dorse_held(db, path) if os.path.exists(path)
            else None)
    if held and held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {held['entries']} dorse rows"
               f" {rel} re-dated hold their old date again: repair with"
               f" python3 -m etl.regnalturnover <db> --dorse --apply. First:"
               f" {held['unwritten'][0]}")
        return
    if pending:
        ck.add(FAIL, name,
               f"{len(pending)} of the {asked} dorse rows asked stand a year"
               f" after the face of their own membrane: python3 -m"
               f" etl.regnalturnover <db> --dorse --apply re-dates them."
               f" First: {pending[0]}")
        return
    if held and held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {held['entries']} dorse rows"
               f" {rel} re-dated now carry a third value: a later pass, a"
               f" rebuild or a hand moved them, and --dorse --revert leaves"
               f" them alone and names them. First: {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           (f"{asked:,} dorse rows asked, none to move" if asked else
            "no dorse row here was read a year late")
           + (f"; all {held['entries']} rows {rel} re-dated hold their new"
              f" date" + _written_over_note(held) if held else
              f"; there is no ledger at {rel}"))


def check_no_regnal_number_is_a_one_digit_misread(db, ck: Checks):
    """No entry records a regnal year its reign never had, one digit from one
    the same entry's date says it did have.

    The second narrow, repairable core carved out of
    `check_dates_start_after_their_own_regnal_year`, and stated separately for
    the same reason as the turnover one beside it: the broad check counts four
    faults together and cannot go green until all four are dealt with, so its
    repair instruction went unheeded for a month.

    4,956 entries were in this state on 2026-09-29. Their regnal number is
    impossible -- Henry III never had an 82nd year -- while their date came
    from somewhere else entirely: `etl.aalt.parse_djvu` falls back to the AD
    year printed in the page margin precisely when the head's regnal figure is
    out of the reign's span. So the two numbers on the row have different
    provenance and only one of them can be checked, which is what lets
    `etl.regnalmisread` correct it.

    Deliberately narrower than the broad check in four ways, each a class the
    repair may not touch. The entry's reign must be the reign its volume is a
    calendar OF, because where they disagree the reign is the doubtful part
    and a number implied by a date rests on it. The date must fall inside some
    regnal year of the reign, or the reign or the date is wrong and not just
    the number. The two numbers must differ by exactly ONE character, because
    for a two-digit number every pair is within Hamming 2 and a looser rule
    would let the date constrain nothing at all. And the correction must be
    the one the entry's whole RUN agrees on, because a head is one figure --
    123 entries were refused on that ground, and the 121 of them whose margin
    year was misread by a decade are the next check's.

    THE PREDICATE IS CALLED, NOT RESTATED. `etl.regnalmisread.survey` is the
    single home of it, and an earlier draft of this check reimplemented the
    first three tests and not the fourth, so it sat permanently red at 116 on
    a corpus that was as repaired as this rule can make it. A permanent red
    line is not a check -- that is the lesson
    `check_no_date_is_a_year_early_at_its_regnal_turnover` was carved out of
    the broad check to learn."""
    from etl import regnalmisread
    got = regnalmisread.survey(db)
    seen = got["seen"]["rows walked"]
    impossible = got["seen"]["impossible regnal number"]
    left = {why: len(s) for why, s in got["left"].items()}
    n = len(got["act"])
    first = got["act"][0] if n else None
    ck.add(PASS if n == 0 else FAIL,
           "no regnal number is a one-digit misread of the one its date implies",
           (f"{n} of {seen} dated entries carrying a regnal year record a year"
            f" their reign never had, one character from the year their own"
            f" date falls in, agreed by their whole run, so the arithmetic"
            f" settles them: repair with"
            f" python3 -m etl.regnalmisread <db> --apply."
            f" First: {first['slug']} records regnal"
            f" {first['old_regnal_year']} {first['reign']}, a year that reign"
            f" never had, and is dated {first['entry_date']}, which is regnal"
            f" {first['new_regnal_year']}") if n
           else (f"all {seen} dated entries carrying a regnal year record one"
                 f" their reign really had, or cannot be settled by their own"
                 f" date; of the {impossible} impossible ones, "
                 + ", ".join(f"{c} because {why.split(',')[0]}"
                             for why, c in sorted(left.items(),
                                                  key=lambda kv: -kv[1])[:4])
                 + ", and all of them are left to the check above, which"
                   " counts them"))


def check_no_margin_year_is_a_decade_misread_its_run_refutes(db, ck: Checks):
    """No entry is dated by a margin year its own run refutes by one decade.

    The other half of the check above, carved out of
    `check_dates_start_after_their_own_regnal_year` for the same reason. 121
    entries were in this state on 2026-09-30, on 17 pages, and every one of
    those pages prints `125x.` or `135x.` in its margin where Tesseract read
    `126x.` or `136x.` -- a 5 read as a 6, which `etl.aalt.parse_djvu`'s year
    window lets in because a head may run thirty years ahead unconfirmed.
    Their head figure was impossible as well, so the margin year was all
    their date had, and the check above could only refuse them: their dates
    made their own run disagree.

    THE PREDICATE IS CALLED, NOT RESTATED, for the reason the check above
    gives: `etl.regnalmisread.survey` is the single home of both rules.

    Narrow in the same way the repair is: the DECADE digit only. A units-digit
    disagreement is what a new roll or a regnal turnover also looks like --
    the 2 Edward IV rows it leaves are a new roll, `23 EDWARD IV`, whose date
    is right -- so it cannot say which number is misread, and those rows stay
    in the broad check's count."""
    from etl import regnalmisread
    got = regnalmisread.survey(db)
    seen = got["seen"]["rows walked"]
    outvoted = len(got["outvoted"])
    left = sorted(((len(s), why) for why, s in got["redate_left"].items()),
                  reverse=True)
    n = len(got["redate"])
    first = got["redate"][0] if n else None
    ck.add(PASS if n == 0 else FAIL,
           "no margin year is a decade misread its own run refutes",
           (f"{n} of the {outvoted} entries their own run outvotes are dated"
            f" by a margin year one decade digit from the year their run's"
            f" head gives their own day, so the run settles them: repair with"
            f" python3 -m etl.regnalmisread <db> --apply."
            f" First: {first['slug']} is dated {first['old_entry_date']}, and"
            f" regnal {first['new_regnal_year']} {first['reign']}, which its"
            f" run settled on, makes that day {first['new_entry_date']}")
           if n else
           (f"none of the {seen} dated entries carrying a regnal year is; of"
            f" the {outvoted} their own run outvotes, "
            + (", ".join(f"{c} because {why.split(',')[0]}"
                         for c, why in left)
               + ", and all of them are left to the broad check above,"
                 " which counts them" if left else "none is left over")))


def check_no_margin_year_is_a_units_misread_its_head_repeats(db, ck: Checks):
    """No entry is dated by a margin year misread in its units digit by the
    same misreading its own head figure carries.

    The third narrow core carved out of
    `check_dates_start_after_their_own_regnal_year`. 124 entries were in this
    state on 2026-10-01, on 12 pages in 3 volumes, and every one of those
    pages prints, in its margin, the year its run's head gives its own day:
    `1253.` read `1258.` under `37 HENRY III.` read `87`, `1242.` read
    `1249.` under `26 HENRY III.` read `96`, `1442.` read `1449.` under
    `20 HENRY VI.` read `90` -- one misreading, a 3 taken for an 8 or a 2 for
    a 9, in both of the row's own numbers. The number repair could only
    refuse them: their figure is two characters from the number their
    misread date implies, because both of the numbers it compared were
    misread.

    THE PREDICATE IS CALLED, NOT RESTATED, for the reason the checks above
    give: `etl.regnalmisread.survey` is the single home of every rule here.

    Narrow in the way the repair is. Two or more years out, because a one-year
    disagreement is also what a regnal turnover produces and the head cannot
    tell them apart -- the head names the roll, not the year an act on it is
    dated in. And the same substitution in the figure as in the year, because
    where it is not the RUN may be the misread number: in
    `close/ia_calendarofcloser09grea` the sound majority 28 is the 23 the
    page prints. Those rows stay in the broad check's count."""
    from etl import regnalmisread
    got = regnalmisread.survey(db)
    seen = got["seen"]["rows walked"]
    far = len(got["far"])
    # A run that cannot settle never reaches the units test, so its rows are
    # counted apart from the ones the test refused.
    unsettled = sum(len(s) for why, s in got["units_left"].items()
                    if why in (regnalmisread.EVEN, regnalmisread._UNITS_NO_VOTE))
    left = sorted(((len(s), why) for why, s in got["units_left"].items()
                   if why not in (regnalmisread.EVEN,
                                  regnalmisread._UNITS_NO_VOTE)),
                  reverse=True)
    n = len(got["units"])
    first = got["units"][0] if n else None
    ck.add(PASS if n == 0 else FAIL,
           "no margin year is a units misread its own head figure repeats",
           (f"{n} of the {far} entries too far from their own date for the"
            f" number repair, in a run that settles, are dated by a margin year"
            f" whose units digit carries the misreading their head figure"
            f" does, two or more years from the year their run's head gives"
            f" their own day: repair with"
            f" python3 -m etl.regnalmisread <db> --apply --only units."
            f" First: {first['slug']} is dated {first['old_entry_date']} under"
            f" figure {first['old_regnal_year']}, and regnal"
            f" {first['new_regnal_year']} {first['reign']}, which its run"
            f" settled on, makes that day {first['new_entry_date']}")
           if n else
           (f"none of the {seen} dated entries carrying a regnal year is; of"
            f" the {far + unsettled} too far from their own date for the number"
            f" repair, {unsettled} in runs that cannot settle are left, and of"
            f" the {far} in runs that do, "
            + (", ".join(f"{c} because {why.split(',')[0].split(' -- ')[0]}"
                         for c, why in left[:4])
               + ", and all of them are left to the broad check above,"
                 " which counts them" if left else "none is left over")))


def check_no_held_back_year_has_come_undone(db, ck: Checks):
    """No entry dated from its page's printed year and its run's head has
    lost that date.

    235 entries had no date at all on 2026-09-30: `etl.aalt.parse_djvu`'s
    year window had held back the correct year their own page prints behind
    an earlier misread one, and their head figure was impossible too.
    `etl.regnalmisread` dated them where that printed year is the year their
    run's head gives their own day.

    THIS ONE ASKS THE LEDGER, NOT THE SURVEY, and the reason is the witness.
    The two checks above call `etl.regnalmisread.survey`, which re-derives
    every proposal from the corpus, so a rebuild that undid their repairs
    would turn them red. This repair's second witness is a page in the
    Tesseract cache, which is on one machine and not in the database: a
    rebuild that re-read these volumes and left the 235 undated again would
    only hand `survey` a class it cannot judge, and a check calling it would
    pass. So the ledger is read back instead, and every row it says was
    dated must still carry the date, year, number and confidence it was
    given. Reports how many ledger rows this corpus holds, so a check run
    against some other corpus says so instead of passing on nothing."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.HELD)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows, written_over=over)
    ck.add(PASS if not drifted else FAIL,
           "no entry dated by its page's year and its run's head has lost it",
           (f"{len(drifted)} of the {seen} entries"
            f" {os.path.relpath(regnalmisread.HELD.path, regnalmisread.ROOT)}"
            f" says were dated"
            f" no longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only undated, on the machine"
            f" holding the Tesseract cache. First: {drifted[0]['slug']},"
            f" dated {drifted[0]['new_entry_date']} from a page printing"
            f" {drifted[0]['page_year']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_hundreds_digit_dating_has_come_undone(db, ck: Checks):
    """No entry dated from its run's head, where its page prints that year
    with the hundreds digit misread, has lost that date.

    `etl.regnalmisread --only hundreds` (2026-11-10): 469 undated entries
    whose page prints their run's year as `1954.` for `1254.` or `1351.`
    for `1251.`, all 48 leaves cropped and read first. Asks the LEDGER, for
    the reason `check_no_held_back_year_has_come_undone` gives: the second
    witness is a page in the Tesseract cache, on one machine and not in the
    database, so a rebuild that left them undated again would only hand the
    survey a class it cannot judge. Reports how many ledger rows this corpus
    holds, so a check run against another corpus says so."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.HUNDREDS)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.HUNDREDS,
                                         written_over=over)
    ck.add(PASS if not drifted else FAIL,
           "no entry dated by its run where its page misread the hundreds"
           " digit has lost it",
           (f"{len(drifted)} of the {seen} entries"
            f" {os.path.relpath(regnalmisread.HUNDREDS.path, regnalmisread.ROOT)}"
            f" says were dated no longer carry that date -- a rebuild re-read"
            f" their volume, or something wrote over them. Repair with"
            f" python3 -m etl.regnalmisread <db> --apply --only hundreds, on"
            f" the machine holding the Tesseract cache. First:"
            f" {drifted[0]['slug']}, dated {drifted[0]['new_entry_date']} from"
            f" a page read {drifted[0]['page_year']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_page_year_read_on_the_scan_dating_has_come_undone(db, ck: Checks):
    """No entry dated from its run's head, where the year its page prints was
    read on the scan because Tesseract could not read it, has lost that date.

    `etl.regnalmisread --only seen` (2026-11-17), the hundreds-digit check's
    twin: asks the LEDGER, because the second witness is a crop of a page in
    the Tesseract cache, on one machine. Reports how many ledger rows this
    corpus holds, so a check run against another corpus says so."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.SEEN)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.SEEN,
                                         written_over=over)
    ck.add(PASS if not drifted else FAIL,
           "no entry dated by its run where its page's year was read on the"
           " scan has lost it",
           (f"{len(drifted)} of the {seen} entries"
            f" {os.path.relpath(regnalmisread.SEEN.path, regnalmisread.ROOT)}"
            f" says were dated no longer carry that date -- a rebuild re-read"
            f" their volume, or something wrote over them. Repair with"
            f" python3 -m etl.regnalmisread <db> --apply --only seen, on the"
            f" machine holding the Tesseract cache. First:"
            f" {drifted[0]['slug']}, dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_page_year_dating_has_come_undone(db, ck: Checks):
    """No undated Iowa entry dated from its run's head, where the one year its
    page prints in the Iowa text is that year, has lost that date.

    `etl.regnalmisread --only iowa` (2026-11-19): the undated repair's rule
    with the page read from the Iowa volumes' text layer, which no Tesseract
    cache holds. Asks the LEDGER, because the second witness is a page of a
    text on one machine. Reports how many ledger rows this corpus holds, so a
    check run against another corpus says so."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.IOWA,
                                         written_over=over)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry dated by its run where its page prints that year"
           " has lost it",
           (f"{len(drifted)} of the {seen} entries"
            f" {os.path.relpath(regnalmisread.IOWA.path, regnalmisread.ROOT)}"
            f" says were dated no longer carry that date -- a rebuild re-read"
            f" their volume, or something wrote over them. Repair with"
            f" python3 -m etl.regnalmisread <db> --apply --only iowa, on"
            f" the machine holding the Iowa texts. First:"
            f" {drifted[0]['slug']}, dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_page_year_read_on_the_pdf_dating_has_come_undone(
        db, ck: Checks):
    """No undated Iowa entry dated from its run's head, where the year its
    page prints, which its text does not hold, was read on the page PDF as
    that year, has lost that date.

    `etl.regnalmisread --only iowaseen` (2026-11-19): the Iowa text dating
    with the second witness read on a crop of the page PDF
    (`iowa_page_years_seen.csv`) where the text layer reads `1856.` for
    `1356.` or no year at all. Asks the LEDGER, as the Iowa gate does, and
    reports how many ledger rows this corpus holds."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_SEEN)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.IOWA_SEEN,
                                         written_over=over)
    path = os.path.relpath(regnalmisread.IOWA_SEEN.path, regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry dated by its run where its page PDF prints that"
           " year has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowaseen, on the machine"
            f" holding the Iowa texts. First: {drifted[0]['slug']}, dated"
            f" {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_day_placed_dating_has_come_undone(db, ck: Checks):
    """No undated Iowa entry whose opening stands on more than one page,
    placed on the one page where the line it begins on opens with its own
    margin day, and dated where that page prints its run's year, has lost
    that date.

    `etl.regnalmisread --only iowaday` (2026-11-20). Asks the LEDGER, as the
    other Iowa gates do, and reports how many ledger rows this corpus holds."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_DAY)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.IOWA_DAY,
                                         written_over=over)
    path = os.path.relpath(regnalmisread.IOWA_DAY.path, regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry placed by its own margin day and dated by its"
           " page's year has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowaday, on the machine"
            f" holding the Iowa texts. First: {drifted[0]['slug']}, dated"
            f" {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_day_placed_seen_dating_has_come_undone(db, ck: Checks):
    """No undated Iowa entry placed by its own margin day on a page whose text
    holds no margin year, and dated where that page's year, read on its page
    PDF, is its run's, has lost that date.

    `etl.regnalmisread --only iowadayseen` (2026-11-21): `--only iowaday`'s
    placement with `--only iowaseen`'s reading (`iowa_page_years_seen.csv`).
    Asks the LEDGER, as the other Iowa gates do, and reports how many ledger
    rows this corpus holds."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_DAY_SEEN)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.IOWA_DAY_SEEN,
                                         written_over=over)
    path = os.path.relpath(regnalmisread.IOWA_DAY_SEEN.path,
                           regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry placed by its own margin day and dated by its"
           " page's year read on the page PDF has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowadayseen, on the"
            f" machine holding the Iowa texts. First: {drifted[0]['slug']},"
            f" dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))



def check_no_iowa_first_head_dating_has_come_undone(db, ck: Checks):
    """No undated Iowa entry standing before its volume's first row that
    states a regnal year, dated where that head's number and its page's one
    margin year agree, has lost that date.

    `etl.regnalmisread --only iowafirst` (2026-11-23): the reader read no
    head on the opening pages of 18 Iowa volumes, so 576 rows there carried
    their margin day and no year. Asks the LEDGER, as the other Iowa gates
    do, and reports how many ledger rows this corpus holds."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_FIRST)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.IOWA_FIRST,
                                         written_over=over)
    path = os.path.relpath(regnalmisread.IOWA_FIRST.path, regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry before its volume's first head, dated by that head"
           " and its page's year, has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowafirst, on the"
            f" machine holding the Iowa texts. First: {drifted[0]['slug']},"
            f" dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_first_head_day_dating_has_come_undone(db, ck: Checks):
    """No undated Iowa entry standing before its volume's first row that
    states a regnal year, placed by its own margin day on the one page whose
    act line opens with it and dated where that head's number and the page's
    one margin year agree, has lost that date.

    `etl.regnalmisread --only iowafirstday` (2026-11-26): `--only iowafirst`'s
    rows whose opening letters stand on more than one page of the Iowa text,
    placed as `--only iowaday` places a row. Asks the LEDGER, as the other
    Iowa gates do, and reports how many ledger rows this corpus holds."""
    from etl import regnalmisread
    spec = regnalmisread.IOWA_FIRST_DAY
    rows = regnalmisread.read_ledger(ledger=spec)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows, ledger=spec,
                                         written_over=over)
    path = os.path.relpath(spec.path, regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry before its volume's first head, placed by its own"
           " day and dated by that head and its page's year, has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowafirstday, on the"
            f" machine holding the Iowa texts. First: {drifted[0]['slug']},"
            f" dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_first_head_seen_dating_has_come_undone(db, ck: Checks):
    """No undated Iowa entry standing before its volume's first row that
    states a regnal year, on a page whose text holds no margin year, and
    dated where that head's number and the page's one year read on its page
    PDF agree, has lost that date.

    `etl.regnalmisread --only iowafirstseen` (2026-11-26): `--only
    iowafirst`'s rows on such pages, placed by their opening or by their own
    day, the page's year read in `iowa_page_years_seen.csv`. Asks the LEDGER,
    as the other Iowa gates do, and reports how many ledger rows this corpus
    holds."""
    from etl import regnalmisread
    spec = regnalmisread.IOWA_FIRST_SEEN
    rows = regnalmisread.read_ledger(ledger=spec)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows, ledger=spec,
                                         written_over=over)
    path = os.path.relpath(spec.path, regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry before its volume's first head, dated by that head"
           " and the year its page's PDF was read as printing, has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowafirstseen, on the"
            f" machine holding the Iowa texts. First: {drifted[0]['slug']},"
            f" dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_first_head_two_year_dating_has_come_undone(db, ck: Checks):
    """No undated Iowa entry standing before its volume's first row that
    states a regnal year, on a page printing two years, and dated where that
    head's number and the year in force at its own first line agree, has lost
    that date.

    `etl.regnalmisread --only iowafirsttwo` (2026-11-27): `--only
    iowafirst`'s rows on such pages, placed by their opening or by their own
    day, the year at the row's own line read in `iowa_rows_seen.csv`. Asks
    the LEDGER, as the other Iowa gates do, and reports how many ledger rows
    this corpus holds."""
    from etl import regnalmisread
    spec = regnalmisread.IOWA_FIRST_TWO
    rows = regnalmisread.read_ledger(ledger=spec)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows, ledger=spec,
                                         written_over=over)
    path = os.path.relpath(spec.path, regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry before its volume's first head, dated by that head"
           " and the year at its own line on a two-year page, has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowafirsttwo, on the"
            f" machine holding the Iowa texts. First: {drifted[0]['slug']},"
            f" dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_first_head_printed_day_dating_has_come_undone(db,
                                                                ck: Checks):
    """No undated Iowa entry standing before its volume's first row that
    states a regnal year, on a page printing two years, and dated by the day
    its page PDF prints beside its own first line where the text misread it,
    has lost that date or that day.

    `etl.regnalmisread --only iowafirstprinted` (2026-11-28): the rows
    `--only iowafirsttwo` refuses as reading another day, the printed day
    read in `iowa_rows_seen.csv`. Its ledger moves the margin text too, so
    the gate asks that every acted row still carries the printed day as
    well as its date. Asks the LEDGER, as the other Iowa gates do, and
    reports how many ledger rows this corpus holds."""
    from etl import regnalmisread
    spec = regnalmisread.IOWA_FIRST_PRINTED
    rows = regnalmisread.read_ledger(ledger=spec)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows, ledger=spec,
                                         written_over=over)
    path = os.path.relpath(spec.path, regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry before its volume's first head, dated by that head"
           " and the day printed beside its own line, has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date and day -- a rebuild re-read their"
            f" volume, or something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowafirstprinted, on the"
            f" machine holding the Iowa texts. First: {drifted[0]['slug']},"
            f" dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date and day"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_iowa_two_year_row_dating_has_come_undone(db, ck: Checks):
    """No undated Iowa entry on a page printing two years, dated where the
    year in force at its own first line is its run's, has lost that date.

    `etl.regnalmisread --only iowatwo` (2026-11-21): the year last printed at
    or above the entry's own first line, read off the page PDF's word boxes
    and its crop (`iowa_rows_seen.csv`).
    Asks the LEDGER, as the other Iowa gates do, and reports how many ledger
    rows this corpus holds."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_TWO)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.IOWA_TWO,
                                         written_over=over)
    path = os.path.relpath(regnalmisread.IOWA_TWO.path,
                           regnalmisread.ROOT)
    ck.add(PASS if not drifted else FAIL,
           "no Iowa entry on a two-year page dated by the year at its own"
           " first line has lost it",
           (f"{len(drifted)} of the {seen} entries {path} says were dated no"
            f" longer carry that date -- a rebuild re-read their volume, or"
            f" something wrote over them. Repair with python3 -m"
            f" etl.regnalmisread <db> --apply --only iowatwo, on the"
            f" machine holding the Iowa texts. First: {drifted[0]['slug']},"
            f" dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))

def check_no_misread_page_year_dating_has_come_undone(db, ck: Checks):
    """No entry dated from its run's head, where the year its page prints was
    read on the scan because Tesseract MISREAD it, has lost that date.

    `etl.regnalmisread --only misread` (2026-11-18), the seen dating's twin:
    66 undated entries on 9 leaves whose TSV reads another year than their
    run's (`1895.` for `1305.`, `1808.` for `1303.`, `1253.` for `1252.`)
    and whose scan prints their run's. Asks the LEDGER, because the second
    witness is a crop of a page in the Tesseract cache, on one machine.
    Reports how many ledger rows this corpus holds, so a check run against
    another corpus says so."""
    from etl import regnalmisread
    rows = regnalmisread.read_ledger(ledger=regnalmisread.MISREAD)
    acted = sum(r.get("status") == "acted" for r in rows)
    over: list = []
    seen, drifted = regnalmisread.undone(db, rows,
                                         ledger=regnalmisread.MISREAD,
                                         written_over=over)
    ck.add(PASS if not drifted else FAIL,
           "no entry dated by its run where its page's misread year was read"
           " on the scan has lost it",
           (f"{len(drifted)} of the {seen} entries"
            f" {os.path.relpath(regnalmisread.MISREAD.path, regnalmisread.ROOT)}"
            f" says were dated no longer carry that date -- a rebuild re-read"
            f" their volume, or something wrote over them. Repair with"
            f" python3 -m etl.regnalmisread <db> --apply --only misread, on"
            f" the machine holding the Tesseract cache. First:"
            f" {drifted[0]['slug']}, dated {drifted[0]['new_entry_date']}")
           if drifted else
           (f"all {seen} of the {acted} entries the ledger says were dated"
            f" still carry their date"
            + _written_over_note({"written_over": over})
            + ("" if seen == acted else
               f"; {acted - seen} name a slug this corpus does not hold, so"
               f" it is not the corpus they were dated in")))


def check_no_head_its_run_and_page_refute_is_undone(db, ck: Checks):
    """No entry re-dated from a head its run and its own page refute has lost
    that date -- and the ones no page here settles are counted.

    On 2026-10-03 9,778 entries in 45 volumes were dated by a running head
    Tesseract had misread as a year the reign DID have -- `13 EDWARD III.`
    read `18`, `23` read `28`, `3` read `8` -- most of them five years late,
    a few hundred from thirty years late to ten early, while each date agreed
    with its regnal number, so no impossible-figure check could see them.
    `etl.regnalmisread --heads` re-dates an entry where the nearest sound
    entries on both sides carry one number a character from its head and its
    own page prints the year that number gives its day -- and refuses it
    where one misreading could explain both, as under Edward IV.

    THIS ONE ASKS THE LEDGER, for the reason the reach's gate gives: the
    page is in the Tesseract cache on one machine, so a rebuild that undid
    the repair would only hand the survey a class it cannot judge. Each
    cell's state is read off THIS corpus (`refile._holds`), not the file's
    status. A corpus with no ledger FAILs while the survey finds the class,
    which is how a copy that never had the pass reads."""
    from etl import regnalmisread
    path = regnalmisread.HEADS_LEDGER
    rel = os.path.relpath(path, regnalmisread.ROOT)
    more = len(regnalmisread.survey(db)["heads"])
    name = "no head its run and its own page refute has come back"
    if not os.path.exists(path):
        ck.add(PASS if not more else FAIL, name,
               (f"{more} entries carry a head figure a character from the one"
                f" number the sound entries on both sides of them carry, and"
                f" no ledger at {rel} says which of them their own page"
                f" settles: run python3 -m etl.regnalmisread <db> --heads"
                f" --write-ledger, then --heads --apply, on the machine"
                f" holding the Tesseract cache") if more else
               f"no entry is bracketed so, and there is no ledger at {rel}")
        return
    held = regnalmisread.heads_held(db, path)
    bad = held["unwritten"] + held["drifted"]
    n = held["entries"]
    if bad:
        ck.add(FAIL, name,
               f"{len(bad)} of the {n} entries {rel} says their run and their"
               f" own page settle do not carry the date they give them"
               f" ({len(held['unwritten'])} still hold the old value,"
               f" {len(held['drifted'])} a third): repair with python3 -m"
               f" etl.regnalmisread <db> --heads --apply, on the machine"
               f" holding the Tesseract cache. First: {bad[0]}")
        return
    ck.add(PASS, name,
           f"all {n} entries {rel} says their run and their own page settle"
           f" carry the date they give them"
           + (f"; {held['absent']} name a slug this corpus does not hold, so"
              f" it is not the corpus they were re-dated in"
              if held["absent"] else "")
           + _written_over_note(held)
           + f"; {more} more are bracketed so and stand as they are -- their"
             f" own page prints their own head's year (a re-dated row is"
             f" then itself a sound run between misread ones), prints"
             f" another, or cannot be read here -- and the reasons are"
             f" printed by python3 -m etl.regnalmisread <db> --heads")


def check_no_head_read_on_its_scan_is_undone(db, ck: Checks):
    """No entry re-dated from a head its scan, its run and its own page refute
    has lost that date.

    `etl.regnalmisread --heads-seen` (2026-12-14) moves a row whose head was
    read more than one character from the number its run carries -- leaf 410
    of `calendarpatentr02offigoog` prints `11 RICHARD II.` and Tesseract read
    `‘7`, so 14 acts of February 1388 were held in 1384 -- only where the head
    read on its scan (`heads_seen.csv`) prints that number and the entry's own
    page prints the year it gives. Asks the ledger, as the heads gate does:
    the pages and the readings are on one machine. Each cell's state is read
    off THIS corpus (`refile._holds`), never the file's status. A corpus with
    no ledger PASSes: most of the far class has no head read on its scan, so
    no survey here could say which of it is owed."""
    from etl import regnalmisread
    path = regnalmisread.HEADS_SEEN_LEDGER
    rel = os.path.relpath(path, regnalmisread.ROOT)
    name = "no head read on its scan and refuted by its run and page has come back"
    if not os.path.exists(path):
        ck.add(PASS, name, f"there is no ledger at {rel}, so this pass has"
                           " re-dated nothing here")
        return
    held = regnalmisread.heads_seen_held(db, path)
    bad = held["unwritten"] + held["drifted"]
    n = held["entries"]
    if bad:
        ck.add(FAIL, name,
               f"{len(bad)} of the {n} entries {rel} says their scan, their"
               f" run and their own page settle do not carry the date they"
               f" give them ({len(held['unwritten'])} still hold the old"
               f" value, {len(held['drifted'])} a third): repair with python3"
               f" -m etl.regnalmisread <db> --heads-seen --apply, on the"
               f" machine holding the Tesseract cache. First: {bad[0]}")
        return
    ck.add(PASS, name,
           f"all {n} entries {rel} says their scan, their run and their own"
           f" page settle carry the date they give them"
           + (f"; {held['absent']} name a slug this corpus does not hold, so"
              f" it is not the corpus they were re-dated in"
              if held["absent"] else "")
           + _written_over_note(held))


def check_no_act_carries_another_acts_day_its_page_settles(db, ck: Checks):
    """No act carries another act's day where its own page, read in printed
    order, gives it the day printed beside it.

    On 2026-10-04 24,971 of the 352,194 acts placed on their own page
    carried ANOTHER act's day: where Tesseract read a page's margin column
    ahead of its body, the parser gave every act the last date read, and at
    a regnal anniversary that put 120 of them a year out (leaf 87 of CPR
    1388-92: eight acts of 28 June to 6 July 1389 dated 16 June 1390).
    `etl.collapsedday --apply` gives an act the day printed beside it where
    the reader, the parser in Tesseract's order and the parser in printed
    order meet, under the regnal year it holds.

    It CALLS the repair's survey, the default one `--apply` reads (since
    2026-10-26 it reads an act with the editors' note row after it, which
    gave 251 more acts their day, and since 2026-10-29 a Close Roll writ
    with the address the row before ends with, 530 more, and since step
    4c of the address item such a writ is level with a day printed beside
    its address's first line, 238 more, and since step 7 that address may
    follow an act break the scan hides, 127 more, and since step 2 of the
    head-stripped reading a row may be looked up without the running
    head's tail it opens with, 248 more), and that reads the
    Tesseract
    cache, so on a machine holding the cache this re-derives
    the class and fails on any act the three readings settle that still
    carries another's day; and it
    asks the ledger, reading each cell off THIS corpus (`refile._holds`), so
    on a machine without the cache a rebuild that undid the repair still
    fails. A run that read no page says so and is never a pass by itself."""
    from etl import collapsedday
    path = collapsedday.LEDGER
    rel = os.path.relpath(path, collapsedday.ROOT)
    name = ("no act carries another act's day where its page, read in"
            " printed order, settles it")
    held = collapsedday.held(db, path) if os.path.exists(path) else None
    bad = (held["unwritten"] + held["drifted"]) if held else []
    if bad:
        ck.add(FAIL, name,
               f"{len(bad)} of the {held['entries']} entries {rel} gives the"
               f" day printed beside them do not carry it"
               f" ({len(held['unwritten'])} still hold the old value,"
               f" {len(held['drifted'])} a third): repair with python3 -m"
               f" etl.collapsedday <db> --apply, on the machine holding the"
               f" Tesseract cache. First: {bad[0]}")
        return
    got = collapsedday.survey_corpus(db, collapsedday.CACHE)
    seen = collapsedday.judged(got)
    on_file = (f"all {held['entries']} entries {rel} gives the day printed"
               f" beside them carry it" if held else f"there is no ledger at"
               f" {rel}")
    if not seen:
        ck.add(PASS if held else WARN, name,
               f"{on_file}; no page is cached here"
               f" ({os.path.relpath(collapsedday.CACHE, collapsedday.ROOT)}),"
               f" so no act was judged by the day printed beside it")
        return
    try:
        cells, left = collapsedday.proposals(db, got)
    except (collapsedday.TooManyDays, collapsedday.HeldUnreadable) as e:
        ck.add(FAIL, name, str(e))
        return
    more = sorted({c["slug"] for c in cells})
    if more:
        ck.add(FAIL, name,
               f"{len(more)} acts of the {seen:,} judged carry another act's"
               f" day where the reader, the parser in Tesseract's order and"
               f" the parser in printed order agree on the day printed beside"
               f" them: run python3 -m etl.collapsedday <db> --apply."
               f" First: {more[0]}")
        return
    ck.add(PASS, name,
           f"{on_file}; of the {seen:,} acts judged on cached pages, none"
           f" the three readings settle carries another's day, and"
           f" {sum(len(v) for v in left.values()):,} stand as they are for a"
           f" named reason (python3 -m etl.collapsedday <db>)")


def check_no_act_carries_another_acts_place_its_page_settles(db, ck: Checks):
    """No act the collapsed day's repair gave its own day still carries the
    place printed beside another act, where its page settles it.

    The margin line an act took its day from carried a place too: 7,004 of
    the 16,097 acts `etl.collapsedday` gave the day printed beside them were
    printed beside another place than the one they carried, measured on
    2026-10-05 (`patent-ia_calendarofpaten02grea-02144`, under `July 6.
    Westminster.` on leaf 296 of CPR 1313-17, carried the foot's
    `Thunderley`). `etl.collapsedday --places --apply` gives an act the
    place printed beside its own day where the corpus links that reading,
    everywhere else, to one place, it is not the carried place under another
    spelling, and, where that place is a location no gazetteer placed, the
    other acts of its day are most often there too. (Until 2026-10-05's
    fourth pass the day also refused a printed place where the acts of the
    day were as often at the carried one; 24 of its refusals read on their
    scans were all right places, and it was dropped.)

    It CALLS the repair's survey, which reads the Tesseract cache, and asks
    the ledger off THIS corpus, exactly as the day's gate does: on a machine
    without the cache a rebuild that undid the repair still fails, and a run
    that read no page says so and is never a pass by itself."""
    from etl import collapsedday
    path = collapsedday.PLACE_LEDGER
    rel = os.path.relpath(path, collapsedday.ROOT)
    name = ("no act carries another act's place where its page, read in"
            " printed order, settles it")
    held = (collapsedday.places_held(db, path) if os.path.exists(path)
            else None)
    if held and held["unwritten"]:
        bad = held["unwritten"]
        ck.add(FAIL, name,
               f"{len(bad)} of the {held['entries']} entries {rel} gives the"
               f" place printed beside them do not carry it (they hold the"
               f" old value): repair with python3 -m etl.collapsedday <db>"
               f" --places --apply, on the machine holding the Tesseract"
               f" cache. First: {bad[0]}")
        return
    # a place given with a day the corpus no longer carries: the day was put
    # back alone, and the act now pairs its old day with its new place
    day_held = (collapsedday.held(db, collapsedday.LEDGER)
                if held and held["written"]
                and os.path.exists(collapsedday.LEDGER) else None)
    orphaned = sorted(set(held["written"]) - set(day_held["written"])
                      ) if day_held else []
    if orphaned:
        ck.add(FAIL, name,
               f"{len(orphaned)} of the {held['entries']} entries {rel} gives"
               f" the place printed beside their own day no longer carry that"
               f" day: put the place back with python3 -m etl.collapsedday"
               f" <db> --places --revert, or the day with --apply. First:"
               f" {orphaned[0]}")
        return
    drifted = held["drifted"] if held else []
    on_file = (f"all {held['entries']} entries {rel} gives the place printed"
               f" beside them carry it" if held else
               f"there is no ledger at {rel}")
    if not os.path.exists(collapsedday.LEDGER):
        ck.add(PASS if held else WARN, name,
               f"{on_file}; there is no day ledger, so no act is read for"
               f" its place")
        return
    got = collapsedday.survey_places(db, collapsedday.CACHE, places=path)
    seen = collapsedday.places_read(got)
    if not seen:
        ck.add(PASS if held else WARN, name,
               f"{on_file}; no page is cached here"
               f" ({os.path.relpath(collapsedday.CACHE, collapsedday.ROOT)}),"
               f" so no act was read for the place printed beside it")
        return
    try:
        cells, left, same = collapsedday.place_proposals(db, got)
    except collapsedday.TooManyPlaces as e:
        ck.add(FAIL, name, str(e))
        return
    more = sorted({c["slug"] for c in cells})
    if more:
        ck.add(FAIL, name,
               f"{len(more)} of the {seen:,} acts read again carry another"
               f" act's place where their page settles the one printed"
               f" beside them: run python3 -m etl.collapsedday <db> --places"
               f" --apply. First: {more[0]}")
        return
    if drifted:
        # a later pass moved the link (`etl.geofill` merges locations under
        # it): --places --apply cannot clear that, so it is named, not failed
        ck.add(WARN, name,
               f"{len(drifted)} of the {held['entries']} entries {rel} gives"
               f" the place printed beside them now hold a third value, which"
               f" a later pass wrote and this repair cannot put right; the"
               f" rest hold. First: {drifted[0]}")
        return
    ck.add(PASS, name,
           f"{on_file}; of the {seen:,} acts read again on cached pages, none"
           f" the page settles carries another's place, {len(got['placed']):,}"
           f" carry the one this repair gave them, {len(same):,} print"
           f" theirs under another spelling, and"
           f" {sum(len(v) for v in left.values()):,} stand as they are for a"
           f" named reason (python3 -m etl.collapsedday <db> --places)")


def check_no_relinked_place_has_come_undone(db, ck: Checks):
    """Every written place `etl.placelink --relink` moved still goes where it
    was moved.

    The variant record `Yer` sent all 7 entries reading it to Wye (Kent), and
    both `Yer` tokens in their volume's cache print `York.` (2026-10-07). A
    relink is a judgement on the scans, which no pass re-derives: a
    re-ingest that rebuilt the variants, or a `link_locations` run over the
    old ones, would send them back to Kent and nothing else would say so. So
    this asks the ledger off THIS corpus, the variant row and every entry
    together."""
    from etl import placelink
    path = placelink.RELINK_LEDGER
    rel = os.path.relpath(path, placelink.ROOT)
    name = "every written place relinked off a place it does not spell stays relinked"
    if not os.path.exists(path):
        ck.add(PASS, name, f"there is no ledger at {rel}: nothing was relinked")
        return
    held = placelink.relinks_held(db, path)
    counts = placelink.variant_counts(db, path)
    many = {n: k for n, k in counts.items() if k > 1}
    if many and held["entries"]:
        ck.add(FAIL, name,
               f"{len(many)} spelling(s) {rel} relinked are carried by more"
               f" than one variant row, so the corpus cannot say which link"
               f" holds (a rebuild re-minted the old one beside it?): "
               + ", ".join(f"{n!r} {k} rows" for n, k in many.items()))
        return
    if held["unwritten"]:
        bad = held["unwritten"]
        # The command, not a shape of it: re-run without `--only`, a relink
        # from nowhere moves every entry reading the spelling and linked
        # nowhere, and the remedy this printed would have put `-01952`, six
        # acts opening at Kingscliffe, on Ashbourne's page (the review of
        # 2026-10-24).
        cmds = placelink.relink_remedies(db, bad, path)
        ck.add(FAIL, name,
               f"{len(bad)} of the {held['entries']} rows {rel} relinked hold"
               f" the old link again: re-run each relink its ledger records,"
               f" an entry it linked from nowhere by name: "
               + "; ".join(f"python3 -m etl.placelink <db> {c} --because"
                           f" <the scans> --apply" for c in cmds[:3])
               + (f"; and {len(cmds) - 3} more" if len(cmds) > 3 else "")
               + f". First: {bad[0]}")
        return
    if held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {held['entries']} rows {rel}"
               f" relinked now hold a third value, which a later pass wrote;"
               f" the rest hold. First: {held['drifted'][0]}")
        return
    none = sorted(n for n, k in counts.items() if k == 0)
    if none and held["entries"]:
        ck.add(WARN, name,
               f"the entries hold, but no variant row carries"
               f" {', '.join(map(repr, none))} any more, so the next reading"
               f" of it is linked by whatever else answers to it")
        return
    ck.add(PASS, name,
           f"all {held['entries']} rows {rel} relinked (variant rows and the"
           f" entries linked through them) hold the link it gave them"
           + (f"; {held['absent']} name rows this corpus does not hold"
              if held["absent"] else ""))


def check_every_written_place_is_still_held(db, ck: Checks):
    """Every location `etl.placelink --write-place` wrote is still there as
    written.

    `Pontoise` had no location row, so its 18 entries sat on Montrose
    (2026-10-08); the row written for it from the editors' index is what the
    relink points at. A rebuild of `locations` would drop it and leave the
    relinked entries pointing at an id nothing holds, and the relink gate
    above would still pass, because the entries hold the id it wrote."""
    from etl import placelink
    path = placelink.PLACE_LEDGER
    rel = os.path.relpath(path, placelink.ROOT)
    name = "every place written from the editors' index is still held"
    if not os.path.exists(path):
        ck.add(PASS, name, f"there is no ledger at {rel}: no place was written")
        return
    got = placelink.places_held(db, path)
    if got["lost"]:
        ck.add(FAIL, name,
               f"{len(got['lost'])} of the {got['acted']} places {rel} wrote"
               f" are not held (absent, or another place at the id): write"
               f" each again (python3 -m etl.placelink <db> --write-place"
               f" <name> ... --apply). First: {got['lost'][0]}")
        return
    # A cell a later pass changed is a routine write (a confirmed county, a
    # geofill point), not a lost place: failing on it made the gate red with
    # a remedy the writer refuses (the review of 2026-10-08).
    if got["changed"]:
        ck.add(WARN, name,
               f"{len(got['changed'])} of the {got['acted']} places {rel}"
               f" wrote hold a cell a later pass changed; the rest hold."
               f" First: {got['changed'][0]}")
        return
    ck.add(PASS, name, f"all {got['acted']} places {rel} wrote are held as"
           f" written: {', '.join(got['held']) or 'none'}")


def check_every_placed_location_is_still_held(db, ck: Checks):
    """Every location `etl.placelink --place` named and placed still holds
    the cells it wrote.

    Location 3800 is the editors' `Ashbourn [co. Derby]` and was shown as
    `Ashborn-in- The-Peak` with no county and no point (2026-10-25). Its
    shown name is `etl.indexnames`'s column, which that pass re-derives for
    every location and keeps for this one only while the ledger says so; a
    rebuild of `locations` would drop the point as well, and the page would
    lose its map with nothing to say why. One location, its cells together:
    FAIL where it holds an original again, WARN where a later pass wrote a
    third value (a curator's county)."""
    from etl import placelink
    path = placelink.PLACED_LEDGER
    rel = os.path.relpath(path, placelink.ROOT)
    name = "every location named and placed from the editors' index is still held"
    if not os.path.exists(path):
        ck.add(PASS, name, f"there is no ledger at {rel}: no location was"
               " named and placed")
        return
    have = {r[1] for r in db.execute("PRAGMA table_info(locations)")}
    if not {"display_name", "display_source"} <= have:
        # asked anyway, the cell ledger selects a column the table lacks
        # and raises, and every check after this one is lost (the second
        # review of 2026-10-25)
        ck.add(FAIL, name,
               f"locations has no display_name column, so no name {rel}"
               f" wrote can be held: run etl.indexnames, which adds it"
               f" (docs/REBUILD_ORDER.md runs it before etl.verify)")
        return
    held = placelink.placed_held(db, path)
    if held["unwritten"]:
        ck.add(FAIL, name,
               f"{len(held['unwritten'])} of the {held['entries']} locations"
               f" {rel} named and placed hold an original again (a rebuild"
               f" of locations, or etl.indexnames without the ledger?): write"
               f" each again with the values its rows record (python3 -m"
               f" etl.placelink <db> --place <id> --name ... --apply). First:"
               f" {held['unwritten'][0]}")
        return
    if held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {held['entries']} locations"
               f" {rel} named and placed hold a cell a later pass changed;"
               f" the rest hold. First: {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           f"all {held['entries']} locations {rel} named and placed hold the"
           f" cells it wrote: {', '.join(held['written']) or 'none'}"
           + (f"; {held['absent']} name rows this corpus does not hold"
              if held["absent"] else ""))


def check_every_membrane_the_scan_prints_is_still_held(db, ck: Checks):
    """Every membrane `etl.membranes --apply` gave a Latin writ is still held.

    The Latin Close Rolls of Henry III print `[m. 18.]` where a membrane
    begins, and `etl.aalt.parse_latin` read a djvu text that holds no such
    note, so all 12,152 writs of the four volumes the cache holds came in
    with none (2026-10-27). The membranes were read off the cached scans,
    which no ingest reads: a re-ingest of any of these volumes would empty
    them again, every citation would lose its `m.`, and nothing else would
    say so. So this asks the ledger off THIS corpus, never the file: every
    row the ledger says was written (`acted`), and no proposal, because a
    remedy of `--apply` over proposals nobody passed would write them (58 of
    the 111 that a writ's own text can judge were wrong on 2026-10-27)."""
    from etl import membranes
    path = membranes.LEDGER
    rel = os.path.relpath(path, membranes.ROOT)
    name = "every membrane read off the scan of a Latin writ is still held"
    if not os.path.exists(path):
        ck.add(PASS, name, f"there is no ledger at {rel}: no membrane was"
               " read off a scan")
        return
    held = membranes.held(db, path)
    waiting = (f"; {held['proposed']:,} proposed await a decision"
               if held["proposed"] else "")
    if not held["entries"] and not held["absent"]:
        ck.add(PASS, name, f"{rel} records no membrane written{waiting}")
        return
    if held["unwritten"]:
        bad = held["unwritten"]
        ck.add(FAIL, name,
               f"{len(bad):,} of the {held['entries']:,} writs {rel} gives a"
               f" membrane hold none (a re-ingest of a Latin volume, or the"
               f" write never ran here?): python3 -m etl.membranes <db>"
               f" --cache data/aalt/tess_cache.nosync --apply. First:"
               f" {bad[0]}")
        return
    if held["drifted"]:
        ck.add(WARN, name,
               f"{len(held['drifted'])} of the {held['entries']} writs {rel}"
               f" gives a membrane hold another, which a later pass or a"
               f" curator wrote; the rest hold. First: {held['drifted'][0]}")
        return
    ck.add(PASS, name,
           f"all {held['entries']:,} writs {rel} gives a membrane hold it"
           + (f"; {held['absent']:,} name rows this corpus does not hold"
              if held["absent"] else "") + waiting)


def check_a_writ_is_read_at_most_twice(db, ck: Checks):
    """Every stable id names one reading, or a pair of one primary and one not.

    An entry page names its twin by fetching THE other reading under its
    stable id (`web.reading.the_other_reading`), says "scanned twice", and
    gives a second reading's "copy this site counts" as that one row. All
    three rest on this shape, measured on the served corpus on 2026-11-06:
    400,006 ids of one reading, 92,327 of two, none of three, and every pair
    exactly one primary. A group of three would make the page pick one of two
    others and a pair of two primaries would point a reader at a copy the
    site does not count, both quietly; so a build that breaks the shape fails
    here instead of shipping it."""
    name = "every writ is held as one reading or one primary and one second"
    try:
        groups = db.execute(
            "SELECT count(*) AS n, sum(is_primary) AS p FROM entry_identity"
            " GROUP BY stable_id").fetchall()
    except sqlite3.OperationalError:
        ck.add(WARN, name, "no entry_identity table: this check saw nothing")
        return
    if not groups:
        ck.add(WARN, name, "entry_identity is empty: this check saw nothing")
        return
    shapes = Counter((g[0], g[1]) for g in groups)
    # (1, 0) too: a lone reading that is not primary is in no count and has
    # no counted copy anywhere (the review of 2026-11-06; none on the corpus).
    bad = {k: v for k, v in shapes.items() if k not in ((1, 1), (2, 1))}
    if bad:
        ck.add(FAIL, name,
               f"{sum(bad.values()):,} stable ids break the shape (readings,"
               f" primaries): {dict(sorted(bad.items()))}. The entry page"
               f" fetches one other reading and would name the wrong twin;"
               f" mint again (python3 -m etl.identity <db>) and find why")
        return
    ck.add(PASS, name,
           f"{shapes[(2, 1)]:,} pairs, {shapes[(1, 1)]:,} single readings,"
           f" of {len(groups):,} stable ids")


def check_no_entry_holds_two_enrolments(db, ck: Checks):
    """Two acts in one entry, counted rather than measured by length.

    `check_no_entry_is_a_book` above catches the grotesque. This catches the
    ordinary case it cannot see, and the owner found that one too: a Close Roll
    entry of 2,298 characters holding NINE separate acts — six recognisances,
    an interior MEMBRANE heading, a marginal note and an enrolled release —
    which is a perfectly unremarkable length. The Close Rolls print
    recognisances in runs under a single dateline, so a whole page of them
    arrived as one entry.

    A per-series length expectation was the obvious answer and it does not
    work. Measured on the close series (184,822 entries, median 369, p99
    3,116), the thresholds that would catch a 2,298-character entry are:

        p95    1,623   catches it, and condemns 9,234 close entries with it
        p98    2,376   misses it
        p99    3,116   misses it
        p99.9  8,904   misses it

    Only p95 reaches it, and at p95 the check is condemning one Close Roll
    entry in twenty, nearly all of them single acts that simply run long. So
    length is the wrong question for this class and this asks the right one:
    how many self-contained enrolments does the text actually hold?

    The patterns are imported from `etl.aalt.parse_calendar` and not restated,
    for the reason `etl.itemtypes` gives about its own splitter: a checker with
    its own copy of the vocabulary drifts from the parser it checks, and then
    the guard passes exactly the entries the parser got wrong."""
    from etl.aalt.parse_calendar import (_MEMBRANE_BREAK_RE, _RECOGNISANCE_RE)
    # Streamed, not fetched: the text of every entry over 600 characters is
    # about 100 MB on this corpus, and a check is not worth an out-of-memory.
    # 600 is a floor, not a threshold — two recognisances cannot fit under it
    # (the shortest measured is 141 characters) — and it exists only to keep
    # the scan off the 560,000 entries that could not hold two of anything.
    cur = db.execute(
        "SELECT v.volume_code, e.slug, e.entry_text FROM entries e"
        " JOIN volumes v ON v.id = e.volume_id"
        " WHERE LENGTH(e.entry_text) > 600")
    hits, acts, worst = {}, 0, (0, None)
    for vc, slug, text in cur:
        n = max(0, len(_RECOGNISANCE_RE.findall(text)) - 1)
        n += len([m for m in _MEMBRANE_BREAK_RE.finditer(text)
                  if m.start() >= 60 and len(text) - m.end() >= 100])
        if n:
            hits[vc] = hits.get(vc, 0) + 1
            acts += n
            if n > worst[0]:
                worst = (n, slug)
    top = sorted(hits.items(), key=lambda kv: -kv[1])[:5]
    ck.add(PASS if not hits else FAIL,
           "no entry holds a second enrolment its own text announces",
           (f"{acts} acts hidden in {sum(hits.values())} entries across"
            f" {len(hits)} volumes; worst {worst[1]} holds {worst[0] + 1};"
            + "; ".join(f" {v} {n}" for v, n in top)) if hits
           else "every entry holds one act")


def check_no_year_rests_on_a_contradicted_entry(db, ck: Checks):
    """A year band on the coverage page must not be one misread numeral.

    The coverage page draws a band for every year a series holds entries in,
    and a reader reads that as a promise. Close 1259 was such a band: one
    entry, whose neighbours all read regnal 14 and whose text names a man dead
    since 1234, read `xliij` for `xiiij` and carried a whole year of the Close
    Rolls with it.

    This asks the question the coverage page cannot ask itself — is any year
    held ONLY by entries their own page contradicts — and fails rather than
    warns, because the alternative is the site stating a coverage it does not
    have. `etl.sequence` owns both the measurement and the repair, so the
    check and the pass it verifies cannot drift apart."""
    from etl.sequence import phantom_years
    left = phantom_years(db)
    ck.add(PASS if not left else FAIL,
           "no year is held by contradicted entries alone",
           ", ".join(f"{s} {y}" for s, y in left) if left
           else "every year band rests on an entry its own page agrees with")


def check_reference_counts(db, ck: Checks, source_dir: str):
    ref_csv = os.path.join(source_dir, "patent_rolls_database2.csv")
    if not os.path.exists(ref_csv):
        ck.add(WARN, "reference CSV comparison", f"{ref_csv} not found, skipped")
        return
    url_monarch: dict[str, str] = {}
    for url, code in db.execute(
        "SELECT DISTINCT e.source_url, m.short_code FROM entries e "
        "JOIN monarchs m ON m.id = e.monarch_id"):
        url_monarch[url] = code
    # The reference CSV is known to double-count entries (its parser emitted
    # the same text repeatedly on some pages), so compare on a DEDUPLICATED
    # basis: distinct (page URL, normalized text) pairs — the same dedupe rule
    # the ETL applies within a volume. Raw row counts are reported alongside.
    ref_counts: Counter = Counter()
    ref_raw_counts: Counter = Counter()
    ref_urls: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    unmatched = 0
    with open(ref_csv, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            link = (row.get("ref_link") or "").strip()
            if not link:
                unmatched += 1
                continue
            canon = deproxy(link)
            code = url_monarch.get(canon)
            if code is None:
                unmatched += 1
                continue
            ref_raw_counts[code] += 1
            pair = (canon, text_hash(row.get("text") or ""))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            ref_counts[code] += 1
            ref_urls.add(canon)
    # DB counts restricted to the same set of source pages (like-for-like)
    db_counts: Counter = Counter()
    for url, code in db.execute(
        "SELECT e.source_url, m.short_code FROM entries e JOIN monarchs m ON m.id = e.monarch_id"):
        if url in ref_urls:
            db_counts[code] += 1
    overall = dict(db.execute(
        "SELECT m.short_code, COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id "
        "GROUP BY m.short_code"))
    all_ok = True
    details = []
    for code in sorted(ref_counts):
        ref_n, db_n = ref_counts[code], db_counts[code]
        delta = (db_n - ref_n) / ref_n * 100 if ref_n else 0.0
        ok = abs(delta) <= 15.0
        all_ok = all_ok and ok
        details.append(
            f"{code}: ref(dedup)={ref_n} ref(raw)={ref_raw_counts[code]} "
            f"db(same pages)={db_n} delta={delta:+.1f}% "
            f"(db total incl. pages not in ref: {overall.get(code, 0)})")
    ck.add(PASS if all_ok else FAIL,
           "entry counts within 15% of deduplicated reference CSV per monarch (same-page basis)",
           " | ".join(details) + f" | ref rows unmatchable to corpus: {unmatched}")


def check_benchmark(db, ck: Checks, source_dir: str):
    bench = os.path.join(source_dir, "sackville_entries.csv")
    if not os.path.exists(bench):
        ck.add(WARN, "Sackville benchmark", "file not found, skipped")
        return
    keys = []
    with open(bench, encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            txt = row.get("text") or ""
            k = normalize_for_match(txt)[:120]
            if k:
                keys.append(k)
    remaining = set(keys)
    found = set()
    for (text,) in db.execute("SELECT entry_text FROM entries"):
        if not remaining:
            break
        norm = normalize_for_match(text)
        hit = {k for k in remaining if k in norm}
        if hit:
            found |= hit
            remaining -= hit
    distinct = set(keys)
    recall = 100.0 * len(found) / len(distinct) if distinct else 100.0
    ck.add(PASS if recall >= 90.0 else FAIL,
           "Sackville benchmark recall >= 90%",
           f"{len(found)}/{len(distinct)} distinct texts found ({recall:.1f}%)")


def check_fts(db, ck: Checks):
    try:
        n = db.execute(
            "SELECT COUNT(*) FROM entries_fts WHERE entries_fts MATCH 'pilgrimage'"
        ).fetchone()[0]
        ck.add(PASS if n > 0 else FAIL, "FTS MATCH 'pilgrimage' returns rows", f"{n} rows")
    except sqlite3.Error as e:
        ck.add(FAIL, "FTS MATCH 'pilgrimage'", repr(e))
    try:
        n = db.execute(
            "SELECT COUNT(*) FROM entries_trgm WHERE entries_trgm MATCH 'sakevill'"
        ).fetchone()[0]
        ck.add(PASS if n >= 0 else FAIL, "trigram table queryable", f"'sakevill': {n} rows")
    except sqlite3.Error as e:
        ck.add(FAIL, "trigram table queryable", repr(e))


def trigram_rows_out_of_step(db) -> tuple[int, list[int]]:
    """Every entry whose trigram index row holds another length of text than
    the entry holds now: (rows read, ids). A trigram index holds
    max(0, characters - 2) tokens of a text, measured on SQLite 3.45.3, so
    its stored size (`entries_trgm_docsize`) says which rows were rewritten
    without it. Read-only, and blind to a rewrite of the same length."""
    def size(blob):
        v = 0
        for byte in blob:
            v = (v << 7) | (byte & 0x7F)
            if not byte & 0x80:
                return v
        return -1
    held = {rid: size(sz) for rid, sz in db.execute(
        "SELECT id, sz FROM entries_trgm_docsize")}
    n, ids = 0, []
    for rid, text in db.execute("SELECT id, entry_text FROM entries"):
        n += 1
        if held.get(rid) != max(0, len(text or "") - 2):
            ids.append(rid)
    return n, ids


def check_the_full_text_indexes_hold_their_text(db, ck: Checks):
    """Both full-text indexes must hold the text each entry holds now.

    They did not, and every check passed: on 2026-12-15 the trigram index
    held 8,014 served rows with a text they no longer had, 8,009 of them
    heads `etl.fragments` had rejoined and swapped in entries_fts alone, so a
    fuzzy search could not find a word of a rejoined tail. `check_fts` only
    asks that a search returns something. The index is external-content and
    `entries` has no UPDATE trigger, so a pass that rewrites a text and not
    the index leaves it stale in silence.

    FTS5's integrity check with `rank` 1 compares every token of the index,
    every row's size and the index's totals with the content table. It is an
    INSERT, so it needs a writable connection and holds the corpus's write
    lock while it runs (about 26 s for entries_fts and 80 s for entries_trgm
    on the served corpus): run the gates when nothing writes. It writes
    nothing; it runs inside a savepoint it rolls back, so a caller's own
    uncommitted work survives. A read-only connection, or a lock another
    writer holds, is a WARN, not a reason to rebuild. The size test is
    read-only and names the rows a length-changing rewrite left behind; its
    checksum is FTS5's, which a crafted change of the same length could
    pass, but no rewrite of this corpus is crafted.
    """
    n_entries = db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    for table in ("entries_fts", "entries_trgm"):
        name = f"{table} holds the text each entry holds now"
        if n_entries and not db.execute(
                f"SELECT 1 FROM {table}_docsize LIMIT 1").fetchone():
            ck.add(WARN, name, "the index is empty (trimmed for a cold-start"
                   " host by etl.slim_db?): no search reads it")
            continue
        db.execute("SAVEPOINT full_text_check")
        try:
            db.execute(f"INSERT INTO {table}({table}, rank)"
                       " VALUES('integrity-check', 1)")
            ck.add(PASS, name, "FTS5 integrity-check, rank 1: ok")
        except sqlite3.OperationalError as e:
            ck.add(WARN, name, f"not asked: {e} (the check needs a writable"
                   " connection and the write lock)")
        except sqlite3.DatabaseError as e:
            ck.add(FAIL, name,
                   f"FTS5 integrity-check, rank 1: {e}. Rebuild it:"
                   f" INSERT INTO {table}({table}) VALUES('rebuild')")
        finally:
            db.execute("ROLLBACK TO full_text_check")
            db.execute("RELEASE full_text_check")
    if n_entries and not db.execute(
            "SELECT 1 FROM entries_trgm_docsize LIMIT 1").fetchone():
        ck.add(WARN, "every entry's trigram size is its text's",
               "the index is empty: nothing to compare")
        return
    try:
        n, ids = trigram_rows_out_of_step(db)
    except sqlite3.Error as e:
        ck.add(FAIL, "every entry's trigram size is its text's", repr(e))
        return
    ck.add(PASS if not ids else FAIL,
           "every entry's trigram size is its text's",
           f"{len(ids):,} of {n:,} rows read hold another length"
           + (f" (first: id {ids[0]})" if ids else ""))


def check_an_update_moves_the_full_text_indexes(db, ck: Checks):
    """An UPDATE of an entry's text must move both full-text indexes with it.

    Until 2026-12-15 no corpus had an UPDATE trigger on `entries`, so every
    pass that rewrote a text kept both indexes by hand, and two forgot the
    trigram index (8,014 served rows, the check above). The schema's
    `entries_au` keeps both, and the passes that swap by hand now swap only
    an index no trigger keeps (`etl.db.full_text_kept`). A corpus built
    before it takes it by `python3 -m etl.migrate_multisource <db>
    --update-trigger`. Without it the indexes can still be in step, which
    the check above asks, so a missing trigger is a WARN: the risk, not the
    fault."""
    from etl.db import FULL_TEXT_INDEXES, full_text_kept
    name = "an UPDATE of an entry's text moves both full-text indexes"
    try:
        kept = full_text_kept(db, "update")
    except sqlite3.Error as e:
        ck.add(WARN, name, repr(e))
        return
    missing = [t for t in FULL_TEXT_INDEXES if t not in kept]
    if not missing:
        ck.add(PASS, name, "an UPDATE trigger on entries keeps both")
        return
    ck.add(WARN, name,
           f"no UPDATE trigger keeps {', '.join(missing)}: a pass that"
           " rewrites a text must swap it by hand. Add the schema's:"
           " python3 -m etl.migrate_multisource <db> --update-trigger")


def check_vocabulary_covers_the_corpus(db, ck: Checks):
    """The word list must know the words the corpus actually contains.

    It silently did not: word_vocab was built when the corpus was the reference
    text alone, and after 390,000 machine-read entries were added it still had
    no entry for words appearing in hundreds of them. Everything built on it
    (the spelling-variant suggestions, "entries like this one") was reading a
    corpus that no longer existed. A stale vocabulary looks exactly like a
    working one, so this samples the corpus itself and asks.
    """
    try:
        words: Counter = Counter()
        for (text,) in db.execute(
                "SELECT entry_text FROM entries WHERE entry_text IS NOT NULL"
                " ORDER BY id DESC LIMIT 2000"):
            for w in re.findall(r"[A-Za-z]{4,}", text or ""):
                words[w.lower()] += 1
        # the builder drops stopwords on purpose; ask about the rest
        from etl.enrich import _VOCAB_STOP
        common = [w for w, n in words.most_common(300)
                  if n >= 5 and w not in _VOCAB_STOP][:60]
        if not common:
            ck.add(WARN, "vocabulary covers the corpus", "no text to sample")
            return
        marks = ",".join("?" * len(common))
        known = db.execute(
            f"SELECT COUNT(*) FROM word_vocab WHERE word IN ({marks})",
            common).fetchone()[0]
        share = known / len(common)
        ck.add(PASS if share >= 0.9 else FAIL,
               "vocabulary covers the corpus",
               f"{known}/{len(common)} of the commonest sampled words are in"
               f" word_vocab ({share:.0%})"                    + ("" if share >= 0.9 else
                       "; rebuild with etl.enrich.build_vocab"))
    except sqlite3.Error as e:
        ck.add(WARN, "vocabulary covers the corpus", repr(e))


# Each derived layer, the share of entries it should cover, and how to rebuild
# it. Every one of these was found empty or stale at least once: a layer that
# is never rebuilt after an ingest fails silently, because a feature with no
# rows looks exactly like a feature with no matches.
DERIVED_LAYERS = (
    ("entry_items", "SELECT COUNT(DISTINCT entry_id) FROM entry_items", 0.95,
     "python3 -m etl.enrich <db>"),
    ("entry_persons", "SELECT COUNT(DISTINCT ep.entry_id) FROM entry_persons ep"
     " JOIN entries e ON e.id = ep.entry_id", 0.40,
     "python3 -m etl.people <db> --reextract"),
    ("a resolved place",
     "SELECT COUNT(*) FROM entries WHERE location_id IS NOT NULL", 0.60,
     "python3 -m etl.placelink <db> --apply"),
)
MIN_CORPUS_FOR_LAYER_CHECK = 1000


def check_derived_layers(db, ck: Checks):
    """Does each derived layer still cover the corpus it was derived from?"""
    total = db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    if total < MIN_CORPUS_FOR_LAYER_CHECK:
        ck.add(WARN, "derived layers cover the corpus",
               f"only {total} entries, too small to judge")
        return
    for name, sql, floor, how in DERIVED_LAYERS:
        try:
            n = db.execute(sql).fetchone()[0]
        except sqlite3.Error as e:
            ck.add(FAIL, f"{name} covers the corpus", repr(e))
            continue
        share = n / total
        ck.add(PASS if share >= floor else FAIL, f"{name} covers the corpus",
               f"{n:,}/{total:,} entries ({share:.0%}, floor {floor:.0%})"
               + ("" if share >= floor else f"; rebuild with {how}"))


# ---------------------------------------------------------------------------
# A pass nobody calls is a pass that does not exist.
# ---------------------------------------------------------------------------
# The check above asks whether a layer still COVERS the corpus. This one asks
# the blunter question that came before it and was never asked: did the pass
# run at all? Three times now a layer has been written, tested, and wired into
# nothing, and every time the corpus looked healthy while a whole feature
# served an empty table.
#
#   `restore_compound_surnames` was called by no pipeline, so the most-recorded
#   man of his generation was filed under another family's name.
#   `etl.aalt.parse_latin` was called by nothing but its own test, so six Latin
#   volumes were read by a parser that cannot see a Latin date and yielded no
#   entries each.
#   `etl.backrefs` and `etl.titlelinks` resolved 105,486 stranding references
#   and 43,236 title-holder candidates in a corpus that held neither table.
#
# A test cannot catch this, because every one of those passes passed its own
# tests. Only the finished corpus can be asked, so the corpus is asked here.
#
# Each row names a table, the module that builds it, the command that runs
# that module, what the layer owes a finished corpus, and the table it is
# DERIVED FROM. Two gates have to be open before a row can fail: the module
# must be in this checkout (a layer whose code is absent is not this build's
# promise) and the table it derives from must hold rows (a fasti cannot be
# asked for holders before anything has built one). What it owes:
#
#   "rows"     it derives its rows from the corpus alone, so an absent or
#              empty table means the pass never ran. FAIL.
#   "table"    its rows are gated on a curator's decisions file, so an empty
#              table is a real answer, "nobody has confirmed anything yet",
#              and only an ABSENT table proves the pass never ran.
#   "decided"  the pass writes nothing at all, not even its schema, when the
#              decisions file asks for nothing, so absence can be correct.
#              The file is read to tell that case from the other one.
#
# `check_every_table_a_module_builds_is_guarded` below holds the other end:
# every table any module under etl/ creates must appear here, in
# DERIVED_LAYERS, or in a written exemption, so a layer written tomorrow
# cannot be forgotten either.
LAYER_PASSES = (
    # table, module, the command that fills it, what it owes, what it needs
    # -- the 2026-08 identity layer: URLs are built on these, so an empty one
    # -- is not a missing feature, it is every published link broken.
    ("entry_identity", "etl/identity.py",
     "python3 -m etl.identity <db>", "rows", "entries"),
    ("person_identity", "etl/identity.py",
     "python3 -m etl.identity <db>", "rows", "persons"),
    ("url_redirects", "etl/urlmap.py",
     "python3 -m etl.urlmap <db>", "rows", "entry_identity"),
    ("name_groups", "etl/urlmap.py",
     "python3 -m etl.urlmap <db>", "rows", "family_labels"),
    ("entry_text_class", "etl/textclass.py",
     "python3 -m etl.textclass <db>", "rows", "entries"),
    # -- the printed page's furniture, marked so the view can fold it: a
    # -- running head, a page number, a membrane heading, the marginal place
    # -- of issue, all of which the Internet Archive OCR reads into the entry
    # -- text. Proposals, never edits: the reading itself is untouched and a
    # -- curator disposes of each span. An empty table is not a broken site,
    # -- only one where every reading shows the page marks again.
    ("entry_furniture", "etl/db.py",
     "python3 -m etl.pagefurniture --db <db> --propose", "rows", "entries"),
    # -- one place listed several times under OCR variants of its own name,
    # -- marked so the view can collapse it. UNLIKE every other layer here,
    # -- an EMPTY table is a legitimate state: a corpus whose geocoder found
    # -- no two places on one dot has nothing to fold. So it owes "table",
    # -- not "rows". What it must never be is WRONG, and
    # -- check_a_folded_place_still_points_at_a_place is what asks.
    ("location_identity", "etl/placefold.py",
     "python3 -m etl.placefold --db <db> --apply", "table", "locations"),
    # -- every named thing in every act, at its offset. This is the parsed
    # -- layer every later extractor projects from; an empty table is not a
    # -- missing feature, it is the whole of layer 1 gone and every fact,
    # -- appellation and succession falling back to raw-text regex.
    ("entry_mention", "etl/mentions.py",
     "python3 -m etl.mentions <db>", "rows", "entry_items"),
    ("term_identity", "etl/vocab.py",
     "python3 -m etl.vocab <db>", "rows", "entries"),
    ("name_suspicion", "etl/namefold.py",
     "python3 -m etl.namefold <db>", "rows", "persons"),
    # -- which records hold more than one person, and how we know. The page's
    # -- one verdict is read straight off person_conflation, so an empty table
    # -- is not a missing badge: it is 33,651 records silently claiming to be
    # -- one person each.
    ("person_conflation", "etl/personconflation.py",
     "python3 -m etl.personconflation <db>", "rows", "persons"),
    # -- what each entry calls a person. An empty table is not a missing
    # -- filter: it is every conflated record offering the reader no way to
    # -- tell the elder from the younger.
    ("entry_appellation", "etl/appellations.py",
     "python3 -m etl.appellations <db>", "rows", "persons"),
    # -- the dated handover. Empty means every father-and-son record loses
    # -- the one date the rolls actually give for it.
    ("person_succession", "etl/succession.py",
     "python3 -m etl.succession <db>", "rows", "persons"),
    # -- typed, dated, cited statements: kin, the king's kin, lands in ward,
    # -- attorneys. Empty means the person pages lose every relation the rolls
    # -- state outright beyond parent and spouse.
    ("person_fact", "etl/entryfact.py",
     "python3 -m etl.entryfact <db>", "rows", "persons"),
    # -- the one fact table, subject tagged so a place page and a title page
    # -- are the same query. Empty means every typed statement the rolls make
    # -- is gone, and person_fact with it, since that is now this table's view.
    ("entry_fact", "etl/entryfact.py",
     "python3 -m etl.entryfact <db>", "rows", "entry_mention"),
    # -- what each act is about, per act, so the corpus can be searched by
    # -- theme. Empty means thematic search returns nothing, and every act's
    # -- own classification and bound facts go unindexed for the reader.
    # the faceted SKOS subject tree the tags roll up through. Empty means
    # thematic search cannot generalise -- a query for "theft" returns no
    # "highway robbery", and the hierarchy the tags depend on is gone.
    ("taxonomy", "etl/taxonomy.py",
     "python3 -m etl.taxonomy <db>", "rows", "entries"),
    ("entry_tag", "etl/entrytags.py",
     "python3 -m etl.entrytags <db>", "rows", "entry_items"),
    ("person_epithets", "etl/personconflation.py",
     "python3 -m etl.personconflation <db>", "rows", "printed_index"),
    ("person_lives", "etl/personconflation.py",
     "python3 -m etl.personconflation <db>", "rows", "person_relationships"),
    ("person_married_alias", "etl/personconflation.py",
     "python3 -m etl.personconflation <db>", "rows", "person_relationships"),
    ("facet_counts", "etl/precompute.py",
     "python3 -m etl.precompute <db>", "rows", "entries"),
    ("person_summary", "etl/precompute.py",
     "python3 -m etl.precompute <db>", "rows", "persons"),
    ("place_summary", "etl/precompute.py",
     "python3 -m etl.precompute <db>", "rows", "locations"),
    # -- the first request's two answers (2026-11-07), read by the web in
    # -- place of a scan per worker. An empty whole_names is a real answer,
    # -- "nobody is filed under half a compound", so only absence fails;
    # -- check_the_first_request_tables_are_current asks whether either still
    # -- says what the corpus does.
    ("whole_names", "etl/precompute.py",
     "python3 -m etl.precompute <db>", "table", "persons"),
    ("vocab_characters", "etl/precompute.py",
     "python3 -m etl.precompute <db>", "rows", "word_vocab"),
    # -- every person's spellings, folded (2026-11-07), which the person match
    # -- narrows its candidates by; check_the_person_folds_are_current asks
    # -- whether they are still the corpus's.
    ("person_folds", "etl/precompute.py",
     "python3 -m etl.precompute <db>", "rows", "persons"),
    # -- every subject's count, years and tiers (2026-12-12), which subject
    # -- pages read; check_the_subject_counts_are_current asks whether they
    # -- are still the corpus's.
    ("subject_facts", "etl/precompute.py",
     "python3 -m etl.precompute <db>", "rows", "entry_tag"),
    ("entry_page_citations", "etl/pagecites.py",
     "python3 -m etl.pagecites <db>", "rows", "entries"),
    ("entry_backrefs", "etl/backrefs.py",
     "python3 -m etl.aalt.index_ingest --db <db> --link-refs", "rows",
     "entries"),
    ("entry_links", "etl/entrylinks.py",
     "python3 -m etl.duplicates <db> && python3 -m etl.entrylinks <db>",
     "rows", "entries"),
    ("entry_places", "etl/aalt/index_ingest.py",
     "python3 -m etl.aalt.index_ingest --db <db> --link-refs", "rows",
     "printed_index"),
    ("entry_subjects", "etl/aalt/index_ingest.py",
     "python3 -m etl.aalt.index_ingest --db <db> --link-refs", "rows",
     "printed_index"),
    ("index_names", "etl/indexnames.py",
     "python3 -m etl.indexnames --db <db>", "rows", "printed_index"),
    ("office_holders", "etl/offices.py",
     "python3 -m etl.offices --db <db>", "rows", "persons"),
    ("entry_title_holders", "etl/titlelinks.py",
     "python3 -m etl.titlelinks <db>", "rows", "office_holders"),
    ("office_grants", "etl/titlelinks.py",
     "python3 -m etl.titlelinks <db>", "rows", "office_holders"),
    ("religious_houses", "etl/houses.py",
     "python3 -m etl.houses <db>, then the write_tables line in"
     " docs/REBUILD_ORDER.md", "table", "entries"),
    ("collective_actors", "etl/groups.py",
     "python3 -m etl.groups <db>, then the write_tables line in"
     " docs/REBUILD_ORDER.md", "table", "entries"),
    ("entry_rereadings", "etl/aalt/rereadings.py",
     "python3 -m etl.aalt.rereadings <db>", "decided", "entries"),
    # The page CATMuS read, beside each entry of six Latin record editions.
    # Its rows come from data/catmus.nosync/, which a fresh checkout lacks
    # (`data/` is not code): the pass then refuses by name, and these fail.
    ("catmus_pages", "etl/catmuspages.py",
     "python3 -m etl.catmuspages <db> --apply", "rows", "entries"),
    ("entry_catmus_pages", "etl/catmuspages.py",
     "python3 -m etl.catmuspages <db> --apply", "rows", "entries"),
    # name_xrefs is the editors' own "Sabrichesworth. See Sawbridgeworth.",
    # 97,315 pairs in the served corpus (2026-11-08), read by
    # web/searchlib.py, web/app.py and web/analytics.py. It was in no stage of
    # any rebuild until this row and its line in docs/REBUILD_ORDER.md, and it
    # has survived only because every corpus since has been copied forward
    # from one that had it.
    # It waits on printed_index and not on the REF/indexes text files it also
    # reads, because the printed indexes are where most See-references now
    # come from, and gating on the directory would leave the OCR path, the one
    # that is served, unwatched. The harvest itself refuses where the
    # directory is not (it is tracked, so the remedy below works from a
    # checkout's root); --without-indexes asks for the printed indexes alone.
    ("name_xrefs", "etl/indexrefs.py",
     "python3 -m etl.indexrefs <db>", "rows", "printed_index"),
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _rows_in(db, table: str) -> int:
    """How many rows, or 0 for a table that is not there."""
    from etl.db import table_exists
    if not table_exists(db, table):
        return 0
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def _connections_asked_for() -> int | None:
    """How many scan pairs a human has told `etl.aalt.rereadings` to connect.

    Asked of the modules that own the question, so this check cannot come to
    hold a second opinion about what a decisions file says. None means the
    file could not be read, and then absence is not evidence of anything."""
    try:
        from etl.aalt.pickscan import read_decisions
        from etl.aalt.rereadings import DECISIONS, decided
        rows, _extra = read_decisions(DECISIONS)
        ready, _skipped = decided(rows)
        return len(ready)
    except Exception:
        return None


def check_layer_passes_have_run(db, ck: Checks):
    """Is every layer whose code is in this checkout also in this corpus?"""
    total = db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    if total < MIN_CORPUS_FOR_LAYER_CHECK:
        ck.add(WARN, "every layer in the code is in the corpus",
               f"only {total} entries, too small to judge")
        return
    from etl.db import table_exists
    for table, module, command, owes, needs in LAYER_PASSES:
        name = f"{table} (built by {module})"
        if not os.path.exists(os.path.join(REPO_ROOT, module)):
            continue                    # no module in this checkout, no promise
        if not _rows_in(db, needs):
            ck.add(WARN, name, f"skipped: {needs} is empty or absent, so this"
                               f" layer has nothing to be derived from yet")
            continue
        if not table_exists(db, table):
            if owes == "decided":
                asked = _connections_asked_for()
                if asked is None:
                    ck.add(WARN, name, "absent, and its decisions file could"
                                       " not be read to say whether it should be")
                elif asked:
                    ck.add(FAIL, name,
                           f"absent, and {asked} rows of its decisions file are"
                           f" a human's instruction to build it; run {command}")
                else:
                    ck.add(PASS, name,
                           "absent, and its decisions file asks for nothing")
                continue
            ck.add(FAIL, name, f"absent: the module is in this checkout and"
                               f" nothing has run it; run {command}")
            continue
        n = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if owes == "rows" and n == 0:
            ck.add(FAIL, name, f"present but empty, which is what a pass"
                               f" nobody calls looks like; run {command}")
        elif n:
            ck.add(PASS, name, f"{n:,} rows")
        else:
            ck.add(PASS, name, "0 rows, and its rows are a curator's to"
                               " confirm; the table proves the pass ran")


# ---------------------------------------------------------------------------
# And the layer nobody remembered to register?
# ---------------------------------------------------------------------------
# The check above can only fail over a layer somebody wrote down. The fault it
# was written for is forgetting, so the registry is exactly the thing that gets
# forgotten, and a registry nobody audits is the same silence one level up.
#
# So the module-to-table half is DERIVED and not typed: a module that issues a
# create statement produces the table it names, and this reads that out of the
# source tree at build time. Everything else in a row is a judgement no regular
# expression can reach: which command runs the module (etl.backrefs is filled
# by `etl.aalt.index_ingest --link-refs` and has no command line of its own),
# what the layer owes a finished corpus, and what it is derived from. Those
# stay typed, beside the modules they name, and this check fails the build when
# they fall behind the code.
#
# The base schema is deliberately NOT read as an excuse. `entry_places` is
# declared in db/schema_sqlite.sql and is nonetheless a derived layer that a
# pass has to fill, so "the schema declares it" says nothing about whether
# anything fills it. Being pre-declared is what makes an unfilled layer look
# healthy, which is the fault, not the alibi.
#
# `CREATE TEMP TABLE` is not a layer and is not matched: it lives and dies
# inside one pass (etl/slim_db.py, etl/aalt/link.py). `CREATE VIRTUAL TABLE`
# IS matched, because items_fts is as real and as fillable as any other table
# and a regular expression that quietly skipped it would be this bug again.
_CREATE_TABLE_RE = re.compile(
    r"CREATE (?:VIRTUAL )?TABLE (?:IF NOT EXISTS )?([A-Za-z_]\w*)")
_TABLE_IN_SQL_RE = re.compile(r"\b(?:FROM|JOIN)\s+([A-Za-z_]\w*)")

# Tables a module creates that are deliberately not their own LAYER_PASSES
# row. Each needs a reason a reader can weigh, and "we forgot" is not one.
# Keyed by TABLE and not by module, because a module registered for one of its
# tables would otherwise smuggle the rest of them through: etl/offices.py is
# registered for office_holders and creates two more.
NOT_A_LAYER = {
    "scan_hit":
        "etl.indexheads's scratch table for matching 6,108 printed heads against 584,660 entries. It lives in its OWN database (SCAN_DB, data/db.nosync/tagging_scan.db), not the corpus, and exists only between the scan and the write: every entry whose text holds a head. Nothing on the site reads it, and a corpus is not missing anything when it is absent",
    "stated":
        "etl.indexheads's scratch table for matching 6,108 printed heads against 584,660 entries. It lives in its OWN database (SCAN_DB, data/db.nosync/tagging_scan.db), not the corpus, and exists only between the scan and the write: the (entry, tag) pairs the index itself states. Nothing on the site reads it, and a corpus is not missing anything when it is absent",
    "stated_text":
        "etl.indexheads's scratch table for matching 6,108 printed heads against 584,660 entries. It lives in its OWN database (SCAN_DB, data/db.nosync/tagging_scan.db), not the corpus, and exists only between the scan and the write: the same, from the entry's own words. Nothing on the site reads it, and a corpus is not missing anything when it is absent",
    "entry_volume":
        "etl.indexheads's scratch table for matching 6,108 printed heads against 584,660 entries. It lives in its OWN database (SCAN_DB, data/db.nosync/tagging_scan.db), not the corpus, and exists only between the scan and the write: which volume each entry belongs to, joined once. Nothing on the site reads it, and a corpus is not missing anything when it is absent",
    "tag_volume":
        "etl.indexheads's scratch table for matching 6,108 printed heads against 584,660 entries. It lives in its OWN database (SCAN_DB, data/db.nosync/tagging_scan.db), not the corpus, and exists only between the scan and the write: which volumes print each head. Nothing on the site reads it, and a corpus is not missing anything when it is absent",
    "test_entry":
        "etl.indexheads's scratch table for matching 6,108 printed heads against 584,660 entries. It lives in its OWN database (SCAN_DB, data/db.nosync/tagging_scan.db), not the corpus, and exists only between the scan and the write: the sample the precision scores are measured on. Nothing on the site reads it, and a corpus is not missing anything when it is absent",
    "confirm_at":
        "etl.indexheads's scratch table for matching 6,108 printed heads against 584,660 entries. It lives in its OWN database (SCAN_DB, data/db.nosync/tagging_scan.db), not the corpus, and exists only between the scan and the write: where a head was confirmed, for the score. Nothing on the site reads it, and a corpus is not missing anything when it is absent",
    "allowed":
        "etl.indexheads's scratch table for matching 6,108 printed heads against 584,660 entries. It lives in its OWN database (SCAN_DB, data/db.nosync/tagging_scan.db), not the corpus, and exists only between the scan and the write: the heads that cleared the precision bar. Nothing on the site reads it, and a corpus is not missing anything when it is absent",
    "taxonomy_closure":
        "the transitive closure of etl.taxonomy's tree, rebuilt with it; it is a"
        " derived index of that table, not a layer of its own, and is empty"
        " exactly when taxonomy is",
    "act_quarantine":
        "etl.mentions's list of acts too large or too fused to mine -- the"
        " printed index scanned as a record, the runaway heading. It is the"
        " queue for fixing segmentation, not a layer derived from the entries,"
        " and a corpus with a clean segmenter is legitimately empty here",
    "unplaced_person_link":
        "etl.mentions's record of a person the corpus links to an entry whose"
        " name is not findable in that entry's text -- Latin declension, OCR"
        " damage, an index cross-reference. It is doubt about a link, not a"
        " derived layer, and an empty one means every link placed cleanly",
    "person_name_doubt":
        "etl.namefold's record of names it cannot rule on -- a surname that is"
        " also a forename, with no particle to say which. It is doubt, not a"
        " derived layer, and a corpus about which nothing is doubtful is a"
        " legitimate answer rather than a broken build",
    "pipeline_runs":
        "etl.pipeline's own record of which stage last ran and when; it is"
        " bookkeeping ABOUT the build, not a layer derived from the entries,"
        " and on a corpus built by hand it is legitimately empty",
    "person_edges":
        "etl.network writes it to its OWN database (--out"
        " data/rolls_network.db), not into the corpus, because the edge set is"
        " rebuilt far more often than the corpus is. Looking for it here asks"
        " the wrong file: the command is in docs/REBUILD_ORDER.md",
    "network_meta":
        "the same side database as person_edges, and the same command builds"
        " both",

    "meta":
        "stamp_corpus's own row store, and the last line of the rebuild order"
        " writes it; check_derived_layers cannot ask a stamp to cover a corpus",
    "flags":
        "readers' contributions, not a layer derived from the entries; a"
        " corpus nobody has flagged is a corpus with no flags",
    "merge_requests":
        "readers' contributions, carried forward by etl.build rather than"
        " derived, so an empty one is an ordinary answer",
    "word_vocab":
        "check_vocabulary_covers_the_corpus asks it the harder question,"
        " whether it still knows words the corpus actually contains",
    "items_fts":
        "the search index over entry_items, written by the same pass in the"
        " same transaction; entry_items has the 95% floor in DERIVED_LAYERS"
        " and fails first",
    "entry_themes":
        "filled by etl.enrich, which calls tag_themes, and etl.enrich is in"
        " the rebuild order under its own name",
    "printed_index":
        "LOADED by ingesting a volume's index, not derived after one, so"
        " absence describes a corpus with no scanned indexes rather than a"
        " pass nobody ran; it is what gates entry_places, entry_subjects and"
        " index_names, which are registered",
    "printed_index_variants":
        "the spellings under one printed headword, written by the same load"
        " as printed_index and in the same transaction",
    "index_editions":
        "one row per index volume loaded, written by etl.indexnames beside"
        " index_names, which is registered",
    "person_name_merges":
        "the records etl.indexnames folded, written beside index_names, which"
        " is registered",
    "offices":
        "the fasti's office list, written by etl.offices beside office_holders,"
        " which is registered",
    "office_holder_entries":
        "the attestations behind each holder, written by etl.offices beside"
        " office_holders, which is registered",
    "family_labels":
        "written by etl.people beside entry_persons, whose 40% coverage floor"
        " in DERIVED_LAYERS fails the build first",
    "person_relationships":
        "written by etl.people beside entry_persons, whose 40% coverage floor"
        " in DERIVED_LAYERS fails the build first",
    "house_entries":
        "declared by etl.houses and filled by no pass in this checkout;"
        " religious_houses is registered and is what proves etl.houses ran",
    "person_split_candidates":
        "a proposal for a curator; the proposal passes run after the build,"
        " gate nothing, and an empty queue is a real answer",
    "attestations":
        "the Layer-2 hub has check_federation_hub, which asks the stronger"
        " question: is it still a lossless 1:1 image of entry_persons",
    "person_assertions": "same hub, same check_federation_hub 1:1 assertion",
    "sources": "the hub's source registry, asserted by check_federation_hub",
    "person_same_as":
        "check_authority_links asks whether every link resolves, points at a"
        " live person and carries a confidence in [0,1]",
    "wikidata_labels":
        "a cache of fetched labels, refilled over the network by"
        " etl.reconcile; a rebuild offline is right to have none",
    "person_biography":
        "matched against external printed registers over the network, by hand"
        " and in batches; a rebuild cannot fetch it",
    "life_events":
        "in no stage of the rebuild order, so it holds whatever a hand-run of"
        " etl.life_events last left (1,044 rows on the served corpus, against"
        " 34,128 entries that say 'heirs of'). Nothing depends on it: the two"
        " readers of the deaths, etl.life_events.death_boundaries and"
        " death_years, take the same clauses from person_relationships, which"
        " etl.people writes on every build",
    "place_neighbours":
        "in no stage of the rebuild order and read by nothing; the site's"
        " place network is built from co-occurrence, not from this table",
}


def tables_created_by_module(root: str | None = None) -> dict[str, set[str]]:
    """Every module under etl/ that creates a table, and the tables it creates.

    Read out of the source, so a layer written tomorrow is in here the moment
    it is written and before anybody remembers to register it."""
    base = root or REPO_ROOT
    out: dict[str, set[str]] = {}
    for dirpath, dirnames, filenames in os.walk(os.path.join(base, "etl")):
        dirnames[:] = [d for d in dirnames
                       if d not in ("tests", "__pycache__")]
        for fn in sorted(filenames):
            if not fn.endswith(".py") or fn.startswith("test_"):
                continue
            # This file is the registry and writes nothing to the corpus, so
            # every create statement in it is prose about the others. Reading
            # it would let a sentence in a comment register itself as a layer,
            # which it did on the first run of this check.
            if os.path.join(dirpath, fn) == os.path.abspath(__file__):
                continue
            path = os.path.join(dirpath, fn)
            with open(path, encoding="utf-8", errors="replace") as f:
                found = set(_CREATE_TABLE_RE.findall(f.read()))
            if found:
                out[os.path.relpath(path, base)] = found
    return out


def tables_already_guarded() -> set[str]:
    """Every table some check in this file already asks the corpus for.

    Derived from the checks themselves rather than listed again: DERIVED_LAYERS
    carries its tables inside its SQL, so a row added there covers its table
    here without anybody restating it."""
    guarded = {table for table, *_rest in LAYER_PASSES}
    for _name, sql, _floor, _how in DERIVED_LAYERS:
        guarded |= set(_TABLE_IN_SQL_RE.findall(sql))
    return guarded


def check_every_table_a_module_builds_is_guarded(ck: Checks,
                                                 root: str | None = None):
    """Is every layer we have WRITTEN known to the check that runs the build?

    `root` names the source tree to audit and is this checkout unless a test
    says otherwise. A guard nobody has watched fail is a guard nobody has
    tested, and the only way to watch this one fail is to hand it a tree with
    an unregistered layer in it."""
    built = tables_created_by_module(root)
    if not built:
        ck.add(WARN, "every layer in the code is registered",
               "no etl/ sources beside this file, so nothing to audit")
        return
    guarded = tables_already_guarded()
    owner: dict[str, set[str]] = defaultdict(set)
    for module, tables in built.items():
        for table in tables:
            owner[table].add(module)
    unknown = sorted(t for t in owner if t not in guarded and t not in NOT_A_LAYER)
    ck.add(PASS if not unknown else FAIL,
           "every layer in the code is registered",
           f"{len(owner)} tables built by {len(built)} modules, all registered"
           if not unknown else
           "; ".join(f"{t} (built by {', '.join(sorted(owner[t]))}) is checked"
                     f" by nothing" for t in unknown)
           + ". Add it to etl.verify.LAYER_PASSES with the command that fills"
             " it and put that command in docs/REBUILD_ORDER.md, or give it a"
             " reason in etl.verify.NOT_A_LAYER")


def check_no_orphaned_layer_rows(db, ck: Checks):
    """Nothing may point at an entry that no longer exists.

    A reparse replaces entries wholesale, and every layer keyed to the old ids
    keeps its rows. 2.2 million of them made the site quote person entry counts
    27 times too high."""
    from etl.db import orphan_counts
    try:
        found = orphan_counts(db)
    except sqlite3.Error as e:
        ck.add(WARN, "no orphaned layer rows", repr(e))
        return
    ck.add(PASS if not found else FAIL, "no orphaned layer rows",
           "none" if not found else
           ", ".join(f"{t}: {n:,}" for t, n in sorted(found.items(),
                                                      key=lambda kv: -kv[1]))
           + "; prune with etl.db.prune_orphans")


def check_every_catmus_page_beside_an_entry_was_placed_there(db, ck: Checks):
    """Every entry of a volume CATMuS read must show exactly the leaves its row
    in `etl.catmuspages`'s ledger names, pages CATMuS read in its own volume.

    A reparse mints entries the ledger has never seen and renumbers the rest,
    an old corpus copied forward lacks links the ledger placed, a rehearsal can
    rewrite the ledger beside a corpus it never wrote, and a person's verdict
    takes effect only when the pass runs again. Each leaves a reader shown a
    page nobody placed, or none where one was, and nothing on the page says so.
    The ledger is matched by slug, because an entry's id is a rowid."""
    from etl import catmuspages as cp
    from etl.db import table_exists
    name = "every CATMuS page beside an entry was placed there"
    if not table_exists(db, "entry_catmus_pages"):
        ck.add(WARN, name, "no entry_catmus_pages table; whether the corpus owes"
                           " one is check_layer_passes_have_run's to say")
        return
    try:
        ledger = cp.read_ledger(cp.LEDGER)
        named = {slug: frozenset(cp.leaves_of(r)) for slug, r in ledger.items()
                 if r["_status"] in (cp.ACTED, cp.CONFIRMED)}
    except SystemExit as e:
        ck.add(FAIL, name, f"its ledger cannot be read: {e}")
        return
    no_page = db.execute(
        "SELECT COUNT(*) FROM entry_catmus_pages l LEFT JOIN catmus_pages p"
        " ON p.volume_id = l.volume_id AND p.leaf = l.leaf"
        " WHERE p.leaf IS NULL").fetchone()[0]
    other_volume = db.execute(
        "SELECT COUNT(*) FROM entry_catmus_pages l JOIN entries e"
        " ON e.id = l.entry_id WHERE e.volume_id != l.volume_id").fetchone()[0]
    read = {slug: eid for eid, slug in db.execute(
        "SELECT id, slug FROM entries WHERE volume_id IN"
        " (SELECT DISTINCT volume_id FROM catmus_pages)")}
    shown: dict[str, set] = defaultdict(set)
    n_links = 0
    for slug, leaf in db.execute(
            "SELECT e.slug, l.leaf FROM entry_catmus_pages l"
            " JOIN entries e ON e.id = l.entry_id"):
        shown[slug].add(leaf)
        n_links += 1
    renumbered = sum(1 for slug, r in ledger.items() if slug in read
                     and str(read[slug]) != (r.get("entry_id") or "").strip())
    faults = [f"{n:,} {what}" for n, what in (
        (no_page, "links name a page CATMuS never read"),
        (other_volume, "links sit in another volume than their entry"),
        (len(set(read) - set(ledger)), "entries of a volume CATMuS read are"
                                       " not in its ledger"),
        (sum(1 for s in set(read) | set(shown)
             if frozenset(shown.get(s, ())) != named.get(s, frozenset())),
         "entries show other pages than their ledger row names"),
        (renumbered, "ledger rows name another id than their entry's")) if n]
    ck.add(PASS if not faults else FAIL, name,
           f"{n_links:,} links over {len(read):,} entries of the volumes read,"
           f" each on the leaves its ledger row names"
           f" ({sum(1 for s in named if s in read):,} placed)"
           if not faults else
           "; ".join(faults) + "; run python3 -m etl.catmuspages <db> --apply")


def check_a_folded_place_still_points_at_a_place(db, ck: Checks):
    """A place folded into another must still be one, and still be its head
    by the rule that folded it: at its dot; its name once spaces and
    punctuation are gone (`etl.placefold`'s second finder, which folds rows
    the geocoder never placed, so a dot cannot be asked of them); a near name
    on whose dated days the head mostly issued (the third finder); or a
    person's confirmed row.

    `location_identity` hides a location row from every list on the site and
    moves its entries onto another row's page. That is exactly the kind of
    derived layer decision 6 calls dangerous, because a stale one is
    invisible: a missing fold looks like a filter with no matches, and a
    WRONG fold looks like a place that was always spelt the other way.

    Four ways for it to have gone stale, and the last is the one a rebuild
    actually causes. The fold's whole premise is that the two rows sit on
    ONE coordinate; re-geocoding a variant moves it off, and the mark would
    go on collapsing two places that are no longer the same point with
    nothing saying so. Same shape as the annotation whose span stopped
    pointing at its own words.

    Reports how many it saw either way, because a check that has stopped
    matching must say so rather than pass quietly.
    """
    from etl.db import table_exists
    if not table_exists(db, "location_identity"):
        ck.add(PASS, "folded places point at a place", "no folds in this corpus")
        return
    n = db.execute("SELECT COUNT(*) FROM location_identity").fetchone()[0]
    dangling = db.execute(
        "SELECT COUNT(*) FROM location_identity li WHERE NOT EXISTS"
        " (SELECT 1 FROM locations WHERE id = li.location_id) OR NOT EXISTS"
        " (SELECT 1 FROM locations WHERE id = li.folded_into)").fetchone()[0]
    self_folds = db.execute(
        "SELECT COUNT(*) FROM location_identity"
        " WHERE location_id = folded_into").fetchone()[0]
    chained = db.execute(
        "SELECT COUNT(*) FROM location_identity a JOIN location_identity b"
        " ON b.location_id = a.folded_into").fetchone()[0]
    from etl.placefold import (EmptyEvidence, fold_verdicts, marks, name_fold,
                               named_decisions)
    # A person's fold (etl.placefold's named ledger) has neither a dot nor a
    # name to be asked of; it stands while its confirmed row does.
    named = {((r.get("variant_slug") or "").strip(),
              (r.get("head_slug") or "").strip()) for r in named_decisions()}
    # Each mark asked of the rules that made it: a fold no finder makes
    # today (a tie, a head unplaced, the index turned) is stale, whatever
    # its names. Where the pass cannot judge (no index, no geocode), the
    # dot and the letters are asked instead.
    try:
        made = {(f["variant_slug"], f["head_slug"]) for f in fold_verdicts(db)[0]}
    except EmptyEvidence:
        made = None
    moved = 0
    for vn, hn, vy, vx, hy, hx, verdict, vs, hs in db.execute(
            "SELECT v.canonical_name, h.canonical_name, v.latitude,"
            " v.longitude, h.latitude, h.longitude, li.verdict, v.slug, h.slug"
            " FROM location_identity li"
            " JOIN locations v ON v.id = li.location_id"
            " JOIN locations h ON h.id = li.folded_into"):
        if made is not None:
            moved += (vs, hs) not in made
            continue
        one_dot = None not in (vy, vx, hy, hx) and (
            round(vy, 6), round(vx, 6)) == (round(hy, 6), round(hx, 6))
        if verdict == "named" and (vs, hs) in named:
            continue
        if not one_dot and name_fold(vn) != name_fold(hn):
            moved += 1
    # and a person's confirmed fold that does not act is a decision lost:
    # one whose two records this corpus holds, or whose slug is no slug (a
    # typed capital). A corpus without the records has nothing to fold.
    import re as _re
    folded = marks(db)
    held = {r[0] for r in db.execute("SELECT slug FROM locations")}
    lost = sorted(f"{v} -> {h}" for v, h in named
                  if not (_re.fullmatch(r"[a-z0-9][a-z0-9-]*", v)
                          and _re.fullmatch(r"[a-z0-9][a-z0-9-]*", h))
                  or (v in held and h in held and folded.get(v) != h))
    bad = dangling + self_folds + chained + moved + len(lost)
    ck.add(PASS if not bad else FAIL, "folded places point at a place",
           f"{n:,} folds; {dangling} dangling, {self_folds} self, "
           f"{chained} chained, {moved} neither on one coordinate nor one"
           " name, nor a near name on the head's days, nor a person's"
           f" confirmed row; {len(lost)} of a person's confirmed folds not"
           " acting" + (f" ({', '.join(lost[:3])})" if lost else "")
           + ("" if not bad else "; re-run etl.placefold --apply and read"
              " its refusals"))


def check_federation_hub(db, ck: Checks):
    """Keep the Layer-2 hub honest while it has no read-side consumer yet.

    Until a second source (Fine Rolls) drives the domain-grouped UI, nothing
    queries the hub, so a generator regression or schema drift would go unseen.
    These checks assert the patent/close projection stays a faithful, lossless
    1:1 image of the entry_persons mention layer. Skipped (WARN) if the hub
    tables don't exist (federate not yet run). See docs/FEDERATION.md."""
    have = {r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name IN ('attestations','person_assertions','sources')")}
    if len(have) < 3:
        ck.add(WARN, "federation hub present", "hub tables absent — run etl.federate")
        return

    n_ep = db.execute("SELECT COUNT(*) FROM entry_persons").fetchone()[0]
    sid_row = db.execute("SELECT id FROM sources WHERE key='patent-close'").fetchone()
    if not sid_row:
        ck.add(FAIL, "patent-close source registered", "no row in sources")
        return
    sid = sid_row[0]
    n_att = db.execute("SELECT COUNT(*) FROM attestations WHERE source_id=?",
                       (sid,)).fetchone()[0]
    n_pa = db.execute(
        "SELECT COUNT(*) FROM person_assertions pa JOIN attestations a "
        "ON a.id=pa.attestation_id WHERE a.source_id=?", (sid,)).fetchone()[0]
    # 1:1:1 — one attestation and one assertion per mention, no loss/dupes
    ck.add(PASS if n_att == n_ep else FAIL,
           "attestations match entry_persons 1:1",
           f"entry_persons={n_ep} attestations={n_att}")
    ck.add(PASS if n_pa == n_ep else FAIL,
           "person_assertions match entry_persons 1:1", f"assertions={n_pa}")

    # no orphan assertions (every assertion points at a live attestation)
    n_orphan = db.execute(
        "SELECT COUNT(*) FROM person_assertions pa LEFT JOIN attestations a "
        "ON a.id=pa.attestation_id WHERE a.id IS NULL").fetchone()[0]
    ck.add(PASS if n_orphan == 0 else FAIL, "no orphan person_assertions",
           f"{n_orphan} orphans")

    # status split mirrors the method split (exact_string -> confirmed)
    n_exact = db.execute(
        "SELECT COUNT(*) FROM entry_persons WHERE method='exact_string'").fetchone()[0]
    n_conf = db.execute(
        "SELECT COUNT(*) FROM person_assertions WHERE status='confirmed'").fetchone()[0]
    ck.add(PASS if n_conf == n_exact else FAIL,
           "confirmed assertions == exact_string links",
           f"exact={n_exact} confirmed={n_conf}")

    # every attestation can be cited and traced back to its source record
    n_noref = db.execute(
        "SELECT COUNT(*) FROM attestations WHERE source_id=? AND "
        "(uri IS NULL OR uri='' OR native_ref IS NULL OR native_ref='')",
        (sid,)).fetchone()[0]
    ck.add(PASS if n_noref == 0 else FAIL,
           "attestations all have a uri + native_ref", f"{n_noref} missing")


def check_authority_links(db, ck: Checks):
    """Integrity of the external authority links produced by etl.reconcile.

    Skipped (WARN) if reconciliation has not been applied yet (person_same_as
    absent or empty). When present, every link must point at a live person, use
    the closed relation vocabulary, carry a resolved URI (never a search stub),
    and a confidence in [0,1]. See etl/reconcile.py and docs/FEDERATION.md §6."""
    have = db.execute("SELECT name FROM sqlite_master WHERE type='table' "
                      "AND name='person_same_as'").fetchone()
    if not have:
        ck.add(WARN, "authority links present",
               "person_same_as absent — run etl.reconcile --apply")
        return
    n = db.execute("SELECT COUNT(*) FROM person_same_as").fetchone()[0]
    if n == 0:
        ck.add(WARN, "authority links present", "person_same_as empty")
        return

    n_orphan = db.execute(
        "SELECT COUNT(*) FROM person_same_as s LEFT JOIN persons p "
        "ON p.id = s.person_id WHERE p.id IS NULL").fetchone()[0]
    ck.add(PASS if n_orphan == 0 else FAIL, "authority links reference live persons",
           f"{n} links, {n_orphan} orphan(s)")

    n_badrel = db.execute(
        "SELECT COUNT(*) FROM person_same_as "
        "WHERE relation NOT IN ('sameAs','probableSameAs')").fetchone()[0]
    ck.add(PASS if n_badrel == 0 else FAIL, "authority relations in vocabulary",
           f"{n_badrel} outside {{sameAs, probableSameAs}}")

    n_baduri = db.execute(
        "SELECT COUNT(*) FROM person_same_as WHERE external_uri IS NULL "
        "OR external_uri='' OR external_uri LIKE '%search=%'").fetchone()[0]
    ck.add(PASS if n_baduri == 0 else FAIL, "authority uris resolved (no search stubs)",
           f"{n_baduri} unresolved")

    n_badconf = db.execute(
        "SELECT COUNT(*) FROM person_same_as WHERE confidence IS NOT NULL "
        "AND (confidence < 0 OR confidence > 1)").fetchone()[0]
    ck.add(PASS if n_badconf == 0 else FAIL, "authority confidence in [0,1]",
           f"{n_badconf} out of range")


def check_entry_links(db, ck: Checks):
    """Integrity of the repeated/rewritten-entry links (etl.duplicates).

    Skipped (WARN) if entry_links is absent (built by a later pipeline). When
    present: canonical ordering (entry_id<other_id) with no self-links, live
    endpoints, a closed kind vocabulary, and similarity in [0,1]. The
    distinctiveness gate is asserted indirectly — no link may join two entries
    that share zero rare tokens is enforced at build time, not here."""
    have = db.execute("SELECT name FROM sqlite_master WHERE type='table' "
                      "AND name='entry_links'").fetchone()
    if not have:
        ck.add(WARN, "entry links present", "entry_links absent — run etl.duplicates")
        return
    n = db.execute("SELECT COUNT(*) FROM entry_links").fetchone()[0]

    n_bad_order = db.execute(
        "SELECT COUNT(*) FROM entry_links WHERE entry_id >= other_id").fetchone()[0]
    ck.add(PASS if n_bad_order == 0 else FAIL, "entry links canonically ordered",
           f"{n} links, {n_bad_order} self/reversed")

    n_orphan = db.execute(
        "SELECT COUNT(*) FROM entry_links l LEFT JOIN entries a ON a.id=l.entry_id"
        " LEFT JOIN entries b ON b.id=l.other_id WHERE a.id IS NULL OR b.id IS NULL"
    ).fetchone()[0]
    ck.add(PASS if n_orphan == 0 else FAIL, "entry links reference live entries",
           f"{n_orphan} dangling")

    # The vocabulary is read from the module that defines it, so a link type
    # added there cannot fail verification for being unknown here.
    from etl.entrylinks import LINK_KINDS
    kinds = ", ".join(f"'{k}'" for k in LINK_KINDS)
    n_badkind = db.execute(
        f"SELECT COUNT(*) FROM entry_links WHERE kind NOT IN ({kinds})"
    ).fetchone()[0]
    ck.add(PASS if n_badkind == 0 else FAIL, "entry link kinds in vocabulary",
           f"{n_badkind} bad")

    n_badsim = db.execute(
        "SELECT COUNT(*) FROM entry_links WHERE similarity IS NOT NULL "
        "AND (similarity < 0 OR similarity > 1)").fetchone()[0]
    ck.add(PASS if n_badsim == 0 else FAIL, "entry link similarity in [0,1]",
           f"{n_badsim} out of range")

    # `built_by` is stamped by etl.entrylinks and by nothing else, so it is the
    # one column that tells a judged table from an unjudged one. Rows without
    # it are etl.duplicates' raw output, of which nine tenths on this corpus is
    # one printed page read twice, offered to a reader as a second act.
    cols = {r[1] for r in db.execute("PRAGMA table_info(entry_links)")}
    if "built_by" not in cols:
        ck.add(FAIL, "entry links have been judged",
               "entry_links has no built_by column, so this table predates"
               " etl.entrylinks; run etl.duplicates then etl.entrylinks")
    else:
        n_judged = db.execute(
            "SELECT COUNT(*) FROM entry_links WHERE built_by IS NOT NULL"
        ).fetchone()[0]
        ck.add(PASS if n and n_judged == n else FAIL,
               "entry links have been judged",
               f"{n_judged:,}/{n:,} carry built_by"
               + ("" if n and n_judged == n else
                  "; run etl.entrylinks after etl.duplicates"))


def write_spot_sample(db, out_path: str):
    """Twenty real entries, sampled from the ids the corpus actually has.

    It used to sample `range(1, n + 1)`, which assumes the ids are a dense
    1..n run. The served corpus's are not: measured 2026-09-28, 584,660
    entries whose ids run **108,565 to 2,728,207**, so 0 of the 20 ids it
    picked existed, every lookup fell through `if not row: continue`, and
    the file was written holding nothing but its heading -- while
    `etl.verify` printed "Spot-check sample written to ..." as if it had
    worked. A check that matched nothing and read as a pass, which is the
    one thing this repository's own conventions say a check must never do.
    So the count is now written into the file itself: a sample that has
    stopped finding entries says so on its first line.
    """
    all_ids = [r[0] for r in db.execute("SELECT id FROM entries")]
    rng = random.Random(20260610)
    ids = sorted(rng.sample(all_ids, min(20, len(all_ids))))
    lines = [f"# Spot-check sample ({len(ids)} entries, drawn from"
             f" {len(all_ids):,} in the corpus)",
             "", "Compare each against its REF page before launch.", ""]
    for eid in ids:
        row = db.execute(
            "SELECT e.slug, e.entry_date, e.date_confidence, e.raw_date_text, "
            "l.canonical_name, e.raw_location_text, e.membrane, e.entry_text, e.source_url "
            "FROM entries e LEFT JOIN locations l ON l.id = e.location_id WHERE e.id = ?",
            (eid,),
        ).fetchone()
        if not row:
            continue
        slug, edate, conf, rawd, loc, rawloc, mem, text, url = row
        snippet = " ".join(text.split())[:200]
        lines += [
            f"## {slug}",
            f"- date: {edate or '—'} ({conf}; raw: {rawd or '—'})",
            f"- location: {loc or '—'} (raw: {rawloc or '—'}) · membrane: {mem or '—'}",
            f"- text: {snippet}…",
            f"- source: {url}",
            "",
        ]
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="etl.verify")
    ap.add_argument("db_path")
    ap.add_argument("--source", default="REF")
    args = ap.parse_args(argv)

    if not os.path.exists(args.db_path):
        print(f"DB not found: {args.db_path}", file=sys.stderr)
        return 2
    db = db_connect(args.db_path)
    ck = Checks()

    n = db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    ck.add(PASS if n > 0 else FAIL, "entries present", f"{n} entries")

    check_urls(db, ck)
    check_column_integrity(db, ck)
    check_reign_bounds(db, ck)
    check_every_reign_begins_on_the_day_its_years_count_from(db, ck)
    check_a_volume_advertises_the_span_it_holds(db, ck)
    check_every_volume_was_offered_to_the_scan_detector(db, ck)
    check_dates_are_real_dates(db, ck)
    check_no_julian_leap_day_is_left_undated(db, ck)
    check_no_latin_word_day_is_left_undated(db, ck)
    check_every_latin_carry_still_copies_its_writ_above(db, ck)
    check_the_person_cap_is_not_binding(db, ck)
    check_no_name_stops_at_a_compound_head(db, ck)
    check_the_first_request_tables_are_current(db, ck)
    check_the_person_folds_are_current(db, ck)
    check_the_subject_counts_are_current(db, ck)
    check_the_summaries_are_current(db, ck)
    check_no_document_word_heads_a_person(db, ck)
    check_no_retired_slug_names_a_second_person(db, ck)
    check_dated_entries_carry_their_year(db, ck)
    check_the_canonical_flag_agrees_with_the_predicate(db, ck)
    check_no_index_is_searched_by_the_canonical_flag(db, ck)
    check_place_spellings_are_spellings_of_the_place(db, ck)
    check_forename_forms_still_fold(db, ck)
    check_dates_belong_to_their_reign(db, ck)
    check_no_entry_is_a_book(db, ck)
    check_dates_start_after_their_own_regnal_year(db, ck)
    check_no_date_is_a_year_early_at_its_regnal_turnover(db, ck)
    check_every_regnal_year_counted_from_a_date_still_agrees_with_it(db, ck)
    check_every_regnal_year_between_its_rows_still_stands(db, ck)
    check_every_writ_date_read_twice_is_still_held(db, ck)
    check_every_ipm_year_as_above_is_still_held(db, ck)
    check_every_ipm_year_its_own_clause_states_is_still_held(db, ck)
    check_every_inq_misc_dateline_read_is_still_held(db, ck)
    check_every_date_carried_from_a_second_reading_still_stands(db, ck)
    check_every_date_read_past_the_wanting_rolls_still_holds(db, ck)
    check_every_refused_regnal_year_is_still_cleared(db, ck)
    check_every_lost_page_row_is_still_held(db, ck)
    check_every_year_a_roll_heading_gives_still_holds(db, ck)
    check_every_turnover_year_its_page_prints_still_holds(db, ck)
    check_every_escheat_year_read_king_first_is_still_held(db, ck)
    check_every_escheat_year_between_its_neighbours_is_still_held(db, ck)
    check_every_entry_marked_by_name_is_still_marked(db, ck)
    check_every_own_margin_day_is_still_held(db, ck)
    check_no_turnover_its_own_page_settles_is_undone(db, ck)
    check_no_misread_reign_its_own_page_settles_is_undone(db, ck)
    check_no_range_head_its_own_page_settled_is_undone(db, ck)
    check_no_head_read_with_its_threes_as_eights_has_come_undone(db, ck)
    check_no_one_digit_head_reading_has_come_undone(db, ck)
    check_no_iowa_head_read_on_its_pdf_redating_has_come_undone(db, ck)
    check_no_iowa_row_carries_the_day_above_its_reading_settles(db, ck)
    check_no_john_row_stands_in_the_wrong_of_two_years(db, ck)
    check_no_dorse_row_stands_a_year_after_its_membranes_face(db, ck)
    check_no_charter_cut_in_two_stands_undated_beside_its_other_half(db, ck)
    check_no_regnal_number_is_a_one_digit_misread(db, ck)
    check_no_margin_year_is_a_decade_misread_its_run_refutes(db, ck)
    check_no_margin_year_is_a_units_misread_its_head_repeats(db, ck)
    check_no_held_back_year_has_come_undone(db, ck)
    check_no_hundreds_digit_dating_has_come_undone(db, ck)
    check_no_page_year_read_on_the_scan_dating_has_come_undone(db, ck)
    check_no_misread_page_year_dating_has_come_undone(db, ck)
    check_no_iowa_page_year_dating_has_come_undone(db, ck)
    check_no_iowa_page_year_read_on_the_pdf_dating_has_come_undone(db, ck)
    check_no_iowa_day_placed_dating_has_come_undone(db, ck)
    check_no_iowa_day_placed_seen_dating_has_come_undone(db, ck)
    check_no_iowa_two_year_row_dating_has_come_undone(db, ck)
    check_no_iowa_first_head_dating_has_come_undone(db, ck)
    check_no_iowa_first_head_day_dating_has_come_undone(db, ck)
    check_no_iowa_first_head_seen_dating_has_come_undone(db, ck)
    check_no_iowa_first_head_two_year_dating_has_come_undone(db, ck)
    check_no_iowa_first_head_printed_day_dating_has_come_undone(db, ck)
    check_no_head_its_run_and_page_refute_is_undone(db, ck)
    check_no_head_read_on_its_scan_is_undone(db, ck)
    check_no_act_carries_another_acts_day_its_page_settles(db, ck)
    check_no_act_carries_another_acts_place_its_page_settles(db, ck)
    check_no_relinked_place_has_come_undone(db, ck)
    check_every_written_place_is_still_held(db, ck)
    check_every_placed_location_is_still_held(db, ck)
    check_every_membrane_the_scan_prints_is_still_held(db, ck)
    check_a_writ_is_read_at_most_twice(db, ck)
    check_no_entry_holds_two_enrolments(db, ck)
    check_no_year_rests_on_a_contradicted_entry(db, ck)
    check_reference_counts(db, ck, args.source)
    check_benchmark(db, ck, args.source)
    check_fts(db, ck)
    check_the_full_text_indexes_hold_their_text(db, ck)
    check_an_update_moves_the_full_text_indexes(db, ck)
    check_vocabulary_covers_the_corpus(db, ck)
    check_derived_layers(db, ck)
    check_layer_passes_have_run(db, ck)
    check_every_table_a_module_builds_is_guarded(ck)
    check_no_orphaned_layer_rows(db, ck)
    check_every_catmus_page_beside_an_entry_was_placed_there(db, ck)
    check_a_folded_place_still_points_at_a_place(db, ck)
    check_federation_hub(db, ck)
    check_authority_links(db, ck)
    check_entry_links(db, ck)

    sample_path = os.path.join(os.path.dirname(args.db_path) or ".", "spot_check_sample.md")
    write_spot_sample(db, sample_path)
    print(f"Spot-check sample written to {sample_path}")

    n_fail = sum(1 for s, _, _ in ck.results if s == FAIL)
    print(f"\n{len(ck.results)} checks, {n_fail} failures")
    return 1 if ck.failed else 0


if __name__ == "__main__":
    sys.exit(main())
