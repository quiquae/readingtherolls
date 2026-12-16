"""Does each re-dated act sit under the year its repair gave it?

`etl.regnalmisread.page_witness` reads a page back through the parser, and
records the year in force where a parsed entry BEGINS. Every act split from
that entry, or merged into it because its own margin date went unread,
inherits that year. Leaf 86 of CPR 1340-43 prints `1340.`, `1341.` and
`1340.` again, Tesseract set the whole margin column ahead of the body, and
all 13 acts on the leaf came out carrying `Jan. 4` under 1341, Christmas 1340
among them. The review of `etl.regnalturnover --reign` found it, and that
pass now refuses a page printing two years (`one_year_pages=True`). Two
passes had already been applied without that refusal: measured on the served
corpus of 2026-10-03, **168 of the reach's 242 acted rows and 1,092 of the
head repair's 9,778 sit on a page whose margin prints two years**.

This reads each of those acts' OWN position on its page instead of the
parser's reading order. It finds the act by its opening words in the body
column of the page's Tesseract TSV, takes the y of that line, and reads the
margin year printed nearest above it and the margin date printed beside or
above it, by coordinates. The column split, the year pattern and the month
reader are the parser's own (`_page_thresholds`, `_YEAR_RE`,
`_MARGIN_DATE_RE`), so it disagrees with the parser about ORDER and nothing
else. It writes nothing, fetches nothing, and is a witness for checking, not
a source: a corpus value read off it would be a second margin reader, which
`page_witness`'s docstring says is how a corpus comes to hold two opinions
about one page.

MEASURED, 2026-10-03, over the 1,260 (docs/review/2026-10-03-the-act-under-
its-own-year.md): **every act that carries the day printed beside it sits
under the year its repair wrote** (151 + 952). Every one of the 58 year
disagreements carries a day that is not its own: 46 a NEIGHBOUR's, because
the parser gave them the last margin date it read (a `Dec. 24` act of 1327
carries `Jan. 7`, and the regnal arithmetic then gives `Jan. 7` its January
year), and 12 a day from off the page, printing none of their own. The
repairs' year is the right one for the day the row carries; the day is what
is wrong, and no repair wrote it. **For every one of the 1,209 placed acts
whose page prints a day of its own, the repaired date is nearer that day than
the original**, and that, not the agreement, is what the exit code gates. The
agreement shows that reading order and position put those acts under one
year, since both read the margin `page_witness` read; it cannot see a
misplaced act, which takes another line's day along with its year (the
independent review, 2026-10-03, which also found the first version reading
only the leaf an act is filed under, and passing on a cache it could not
read: both fixed, one row moved from disagreeing to agreeing). A revert
would put back a date two to ten years late (the head repair; five for
1,015 of its 1,092 here) or one before the king's accession under the wrong
king (the reach), so neither ledger is reverted.

Six pages carrying 26 of the 58 were then checked on their scans, 20 of
those acts inside the crops looked at. Five read exactly as this says. On
the sixth, leaf 421 of CPR 1317-21, Tesseract read the `1319.` over `Dec.
26.` as `oO).` (confidence 25), so the Geoffrey de Ledes grant was read
under the `1320.` above it: a year the OCR cannot see is a year this cannot
see, and read off the scan that act's repaired year, 1319, is its own. And
where an act's own day and the day it carries fall either side of the
regnal anniversary, the row is still about a year from its page: leaf 87 of
CPR 1388-92 prints `1389.` over `July 3.`, `July 6.` and `July 4.` acts of
13 Richard II, and every one of the page's 8 entries carries the foot's
`June 16.`, which that year puts in 1390; leaves 245 and 253 of the CPR
1307-13 twins carry `July 11` on `July 2.` and `July 5.` acts of 1310 (3
Edward II). Those 11 rows sit 345 to 359 days from the date their page
prints, and a day repair, not a revert, is what would reach them.

EXIT 1 when an act carrying the day its page gives it sits under a year
other than its repair's: that is the claim the decision rests on, and it is
the one this script exists to keep true.

`--corpus` asks the question those pages raised of the whole Tesseract
corpus: does each act carry the day printed beside it? Measured on the served
corpus of 2026-10-04 (docs/review/2026-10-04-the-collapsed-day.md), over
374,324 entries filed by leaf in 116 volumes, 352,194 placed: **24,971 carry
another act's day**, 18,393 of them canonical, in 94 volumes, on 5,574
leaves. 23,929 of them are on a leaf where Tesseract read a margin date and
then another with no act between, which is a date the parser opens an entry
for and drops as empty, against 7,535 of the 298,730 that carry their own;
and 24,053 carry the LAST margin date Tesseract read on their leaf. That is
the collapsed day: where the margin column is read ahead of the body, every
act takes the foot's date. Dated through its own regnal year by the
parser's arithmetic, the day printed beside it would move 12,124 of them 1
to 7 days, 9,144 8 to 31, and **120 a year**, the far side of a regnal
anniversary (leaf 87 of CPR 1388-92 among them).

`--positional` measures the repair before it is built: each page's lines
put in printed order and given to the parser itself. That order now lives in
the parser (`parse_djvu._parse_pages(..., by_position=True)`, 2026-10-04),
moved from here without changing a reading: over the 138 cached volumes the
parser's opt-in gives these 401,545 entries byte for byte, and its default
gives the 396,775 it gave before. Of the
24,971, 16,595 then take the day printed beside them (908 of them in
another year than their stored regnal year gives) and 967 another day,
5,387 are no longer one act and 2,022 no longer align; of the 298,730 that
carry their own day, 268,036 keep it and **15** take another. The year must
not come from it: read in position, the parser meets the running head
before the dates, and leaf 87's head is `18 RICHARD II.`. Reading by
position is not this script's to write, for the reason above: the parser
must do it, read back through `page_witness`.

Two faults of this reader were found by the scans and fixed, and both moved
the 1,260's numbers, not their decision (151 + 952 became 154 + 962, and
1,209 nearer as repaired became 1,213 of 1,213): an
act's height was the least top of its words, and one word's box 51 px above
its line put `Protection,` on leaf 501 of CPR 1307-13 more than half a line
above its own `Aug. 9.`; and `Suly 23.`, which leaf 489 prints as `July
23.`, was invisible, so the act beside it was judged by the date above.

    python3 scripts/the_act_sits_under_its_year.py <db> --cache <tess_cache>
    python3 scripts/the_act_sits_under_its_year.py <db> --cache <tess_cache> \
        --corpus [--positional] [--out rows.csv]
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from etl import regnalmisread  # noqa: E402
from etl.aalt import ocr_tesseract  # noqa: E402
from etl.iiif import ia_identifier  # noqa: E402
from etl.aalt.parse_djvu import (  # noqa: E402
    _page_thresholds, margin_month_day)
# The reader, moved to the repair that writes by it (2026-10-04, third
# pass), so that the measurement here and the repair are one walk.
from etl.collapsedday import (  # noqa: E402,F401
    ALIGNS_NOT, BESIDE_UNREAD, CONFIRMS, GIVES_OTHER, GIVES_OWN,
    GIVES_OWN_ELSEWHEN, MONTHS, MOVES_NOT, NO_DAY_CARRIED, NO_DAY_PRINTED,
    NO_PAGE, NOWHERE, OFF_DAY, OPENING, OWN_DAY, PAGE_DAY, SHORT, TWICE,
    WRONG, _UNREAD_DATE_RE, _starts, by_its_own_day, confirmed, day_verdict,
    days_from_page, match, move_days, place, place_across, read_back,
    read_page, reparsed, survey_corpus, survey_volume, the_day_beside,
    tokens,
    year_and_day)

LEDGERS = {
    "reach": os.path.join(ROOT, "data", "aalt", "regnal_turnover_reached.csv"),
    "heads": os.path.join(ROOT, "data", "aalt", "head_misread_dates.csv"),
}


AGREES = "the year printed above it is the one its repair wrote"
MISREAD_AGREES = ("the year printed above it is `18xx.`, a 3 read as 8 in the"
                  " hundreds digit, and read back it is the one its repair"
                  " wrote")
OLD = "the year printed above it is the one its repair replaced"
OTHER = "the year printed above it is another year"
NO_YEAR = "no year printed above it on its page"
DRIFTED = "the corpus no longer holds the date its repair wrote"


def beside(v: dict) -> str:
    """A placed act as the scan shows it: the year printed above it and the
    day printed beside it, so a named row can be checked against its line
    without running this again."""
    day = v.get("printed_day")
    if day is None:
        return f"printed {v['above']}, no day of its own"
    month = MONTHS[day[0] - 1] if day[0] and 1 <= day[0] <= 12 else "?"
    return f"printed {v['above']} beside {month} {day[1]}"


def judge(page: dict | None, text: str, raw_date: str | None, new_year: int,
          old_year: int, overleaf: dict | None = None) -> dict:
    """One act's verdict: {"why": the year verdict, "above": the year
    printed above it, "own_day": whether the day the row carries is the one
    its page gives it (None when the page gives it none), "overleaf":
    whether it is printed on the leaf after the one it is filed under}."""
    if page is None:
        return {"why": NO_PAGE}
    i, y, why = place_across([page, overleaf], text)
    if why:
        return {"why": why}
    year, printed = year_and_day((page, overleaf)[i], y)
    if year is None:
        return {"why": NO_YEAR}
    year = year[1]
    own = margin_month_day(raw_date)
    out = {"above": year, "own_day": None if printed is None or own is None
           else printed == own, "printed_day": printed, "overleaf": i == 1}
    if year == new_year:
        out["why"] = AGREES
    elif read_back(year) == new_year:
        out["why"] = MISREAD_AGREES
    elif read_back(year) == old_year:
        out["why"] = OLD
    else:
        out["why"] = OTHER
    return out


OWN_DAY_OTHER_YEAR = "carries the day its page prints, under another year"
NEARER_AS_IT_WAS = "nearer the date its page prints as it was than as repaired"


def faults(v: dict, new_iso: str, old_iso: str) -> list[str]:
    """What, if anything, in a placed act's verdict would warrant reverting
    it: it carries the day its page prints and sits under another year, or
    the date it had is nearer the date its page prints than the date its
    repair gave it."""
    out = []
    if v["why"] not in (AGREES, MISREAD_AGREES) and v["own_day"] is True:
        out.append(OWN_DAY_OTHER_YEAR)
    now, was = days_from_page(v, new_iso), days_from_page(v, old_iso)
    if now is not None and was < now:
        out.append(NEARER_AS_IT_WAS)
    return out


def verdict(judged: int, own_day_wrong: int, revert_nearer: int) -> tuple:
    """-> (the exit code, its line). 2 when no act was judged, which is what a
    cache with no pages in it looks like, and must not read as a pass; 1 when
    an act carrying the day its page prints sits under another year, or a
    revert would put a row nearer the date its page prints than its repair
    did, which is the one finding that would warrant a revert; else 0."""
    if not judged:
        return 2, ("NOTHING JUDGED: no act was read on its page; is --cache"
                   " the main checkout's data/aalt/tess_cache?")
    if own_day_wrong or revert_nearer:
        return 1, (f"FAIL: {own_day_wrong} acts carry the day their page"
                   f" prints and sit under another year; {revert_nearer} rows"
                   " are nearer their page's date as they were than as"
                   " repaired")
    return 0, ("PASS: every act carrying the day its page prints sits under"
               " the year its repair wrote, and no revert would put a row"
               " nearer its page")


def ledger_rows(path: str) -> dict:
    """{slug: {"id", "old", "new"}} for every acted row of a cell ledger."""
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["status"] != "acted" or r["column"] != "entry_date":
                continue
            out[r["slug"]] = {"id": int(r["row_id"]), "old": r["old"],
                              "new": r["new"]}
    return out


def two_year_rows(conn: sqlite3.Connection, acted: dict, pages_for) -> list:
    """The acted rows `page_witness(one_year_pages=True)` refuses because
    their page prints two years, as `page_witness` reads them."""
    ids = [v["id"] for v in acted.values()]
    rows = []
    for i in range(0, len(ids), 900):
        chunk = ids[i:i + 900]
        rows.extend(dict(e) for e in conn.execute(
            "SELECT e.id, e.slug, e.source_url, e.leaf, e.raw_date_text,"
            " e.entry_date, e.entry_text, m.short_code AS reign,"
            " vm.short_code AS vol_reign"
            " FROM entries e JOIN volumes v ON v.id = e.volume_id"
            " LEFT JOIN monarchs m ON m.id = e.monarch_id"
            " LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            f" WHERE e.id IN ({','.join('?' * len(chunk))})", chunk))
    witness = regnalmisread.page_witness(conn, [(e,) for e in rows],
                                         pages_for, one_year_pages=True)
    return [e for e in rows
            if witness[e["id"]][1] == regnalmisread._HELD_TWO_YEARS]


# Days from the date its page prints. 320 to 410 is a year out at a regnal
# anniversary, the carried day a few weeks from the act's own on the far
# side of it: leaf 87's `June 16.` on acts of 28 June to 6 July is 345-359,
# and 343 for the act whose `July 3.` Tesseract read `July 8.`.
REACH = ((1, 7), (8, 31), (32, 180), (181, 319), (320, 410), (411, 10 ** 6))
YEAR_OUT = (320, 410)


def reach(days: int | None) -> str:
    """The `REACH` bucket a distance in days falls in, as printed."""
    if days is None:
        return "no date to measure"
    if days == 0:
        return "0 days"
    for lo, hi in REACH:
        if lo <= days <= hi:
            return f"{lo}-{hi} days" if hi < 10 ** 6 else f"over {lo - 1} days"
    return "?"


def corpus_main(db: str, cache: str, out_csv: str | None,
                workers: int, positional: bool = False) -> int:
    """`--corpus`: measure the collapsed day over the whole Tesseract corpus.
    Writes nothing but `out_csv`, and that only when asked."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    # every act alone, as this measurement read it on 2026-10-04: the day
    # pass reads an act with the editors' note after it since 2026-10-26,
    # and a writ with the address the row before ends with since
    # 2026-10-29 (whose address's line it asks since step 4c's write), and
    # either would move the counts this report is cited for
    got = survey_corpus(conn, cache, workers, positional, notes=False,
                        addresses=False, address_line=False)
    results, no_ident = got["results"], got["no_ident"]

    tally = collections.Counter()
    for r in results:
        tally.update(r["tally"])
    by_why = collections.Counter()
    for (why, _, _), n in tally.items():
        by_why[why] += n
    named = [n for r in results for n in r["named"]]
    entries = sum(r["rows"] for r in results)
    held_vols = sum(1 for r in results if r["pages"])
    placed = sum(n for why, n in by_why.items() if why in (
        OWN_DAY, PAGE_DAY, OFF_DAY, BESIDE_UNREAD, NO_DAY_PRINTED,
        NO_DAY_CARRIED))
    print(f"the collapsed day: {entries:,} entries filed by leaf in"
          f" {len(results)} volumes, {held_vols} of them with pages in the"
          f" cache ({no_ident:,} filed by leaf under no Archive item)")
    print(f"  placed on their leaf or the next: {placed:,}")
    for why, n in by_why.most_common():
        print(f"  {n:8,}  {why}")
    print("  by whether the leaf they are filed under had a margin date"
          " Tesseract read with no act after it (the parser drops it):")
    for why in (OWN_DAY, PAGE_DAY, OFF_DAY, BESIDE_UNREAD):
        yes = sum(n for (w, d, _), n in tally.items() if w == why and d)
        print(f"  {why}: {yes:,} on such a leaf, {by_why[why] - yes:,} not")
    wrong = [n for n in named]
    print(f"  carrying a day not their own: {len(wrong):,}, of which"
          f" canonical {sum(n['canonical'] for n in wrong):,}, the last date"
          f" Tesseract read on their leaf {sum(n['last_read'] for n in wrong):,}")
    print("  how far their stored date is from the date their page prints:")
    far = collections.Counter(reach(n["days"]) for n in wrong)
    for b in [reach(lo) for lo, _ in REACH] + [reach(None)]:
        print(f"  {far[b]:8,}  {b}")
    print("  found by how many opening words: " + ", ".join(
        f"{k}: {n:,}" for k, n in sorted(collections.Counter(
            n["words"] for n in wrong).items())))
    sure = [n for n in wrong if n["confirmed"] >= CONFIRMS]
    print(f"  placed where their page carries at least {CONFIRMS:.0%} of their"
          f" opening: {len(sure):,} (of them on a leaf the parser drops a date"
          f" on: {sum(n['dropped'] for n in sure):,}, canonical"
          f" {sum(n['canonical'] for n in sure):,})")
    dated = [n for n in wrong if n["moves"] is not None]
    print(f"  dated by their own day through their regnal year: {len(dated):,}"
          f" (no regnal year or no real day: {len(wrong) - len(dated):,});"
          " a day repair would move them:")
    by = collections.Counter(reach(n["moves"]) for n in dated)
    for b in [reach(lo) for lo, _ in REACH]:
        print(f"  {by[b]:8,}  {b}")
    crossed = [n for n in dated if n["year_moves"]]
    judged = [n for n in dated if n["page_agrees"] is not None]
    print(f"  into another calendar year: {len(crossed):,}; the year printed"
          f" above them, read back, is the year their own day gives for"
          f" {sum(n['page_agrees'] for n in judged):,} of {len(judged):,}")
    if positional:
        parse = collections.Counter()
        for r in results:
            parse.update(r["parse"])
        print("  the parser reading each page in position (`by_position`):")
        for why in (PAGE_DAY, OWN_DAY):
            print(f"    of those that {why}:")
            for how in (ALIGNS_NOT, MOVES_NOT, GIVES_OWN,
                        GIVES_OWN_ELSEWHEN, GIVES_OTHER):
                print(f"  {parse[(why, how)]:8,}  {how}")
    pages = sum(r["pages"] for r in results)
    dropped = sum(r["dropped_pages"] for r in results)
    print(f"  leaves read: {pages:,}; with a margin date the parser drops:"
          f" {dropped:,}")
    print("  volumes by acts carrying a day not their own (top 20):")
    per = collections.Counter(r["ident"] for r in results for _ in r["named"])
    for r in sorted(results, key=lambda r: -len(r["named"]))[:20]:
        placed_v = sum(n for (w, _, _), n in r["tally"].items()
                       if w in (OWN_DAY, PAGE_DAY, OFF_DAY))
        print(f"  {per[r['ident']]:6,} of {placed_v:6,} judged  {r['ident']}")
    year_out = [n for n in dated
                if YEAR_OUT[0] <= n["moves"] <= YEAR_OUT[1]]
    print(f"  a year out at an anniversary: their own day, through their"
          f" regnal year, is {YEAR_OUT[0]}-{YEAR_OUT[1]} days from the date"
          f" they hold ({len(year_out)}):")
    for n in sorted(year_out, key=lambda n: n["slug"]):
        print(f"      {n['slug']} (leaf {n['leaf']}, holds {n['entry_date']},"
              f" printed {n['above']} beside {n['printed']}, which is"
              f" {n['own_date']})")
    if out_csv:
        with open(out_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(named[0]) if named else
                               ["slug"])
            w.writeheader()
            w.writerows(sorted(named, key=lambda n: n["slug"]))
        print(f"  every row carrying a day not its own: {out_csv}")
    if not placed:
        print("NOTHING JUDGED: no act was read on its page; is --cache the"
              " main checkout's data/aalt/tess_cache?")
        return 2
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus, opened read-only")
    ap.add_argument("--cache", required=True,
                    help="the Tesseract cache (a worktree's symlink dangles)")
    ap.add_argument("--corpus", action="store_true",
                    help="measure the day every act carries against the day"
                    " printed beside it, over every cached volume")
    ap.add_argument("--out", help="with --corpus: a CSV of every act"
                    " carrying a day not its own")
    ap.add_argument("--positional", action="store_true",
                    help="with --corpus: also parse every volume with its"
                    " lines in printed order, and say what that does")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)
    if args.corpus:
        return corpus_main(args.db, args.cache, args.out, args.workers,
                           args.positional)
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    vols, thresholds = {}, {}

    def pages_for(ident):
        if ident not in vols:
            vols[ident] = ocr_tesseract.cached_pages(ident, args.cache)
        return vols[ident]

    def page(ident, leaf):
        if ident not in thresholds:
            pages = pages_for(ident)
            thresholds[ident] = (_page_thresholds([l for l, _, _ in pages])
                                 if pages else [])
        path = ocr_tesseract.tsv_path(ident, leaf, args.cache)
        if leaf is None or leaf >= len(thresholds[ident]) or not os.path.exists(path):
            return None
        with open(path, encoding="utf-8", errors="replace") as f:
            return read_page(f.read(), thresholds[ident][leaf])

    judged = own_day_wrong = 0
    revert_nearer = []
    for name, path in LEDGERS.items():
        acted = ledger_rows(path)
        rows = two_year_rows(conn, acted, pages_for)
        tally, day_split = collections.Counter(), collections.Counter()
        named, unplaced = (collections.defaultdict(list),
                           collections.defaultdict(list))
        measured = nearer = 0
        for e in rows:
            led = acted[e["slug"]]
            if e["entry_date"] != led["new"]:
                tally[DRIFTED] += 1
                unplaced[DRIFTED].append(f"{e['slug']} (holds"
                                         f" {e['entry_date']}, ledger"
                                         f" {led['new']})")
                continue
            ident = ia_identifier(e["source_url"])
            v = judge(page(ident, e["leaf"]), e["entry_text"],
                      e["raw_date_text"], int(led["new"][:4]),
                      int(led["old"][:4]), overleaf=page(ident, (e["leaf"] or 0) + 1))
            tally[v["why"]] += 1
            where = f"leaf {e['leaf']}{' overleaf' if v.get('overleaf') else ''}"
            if v["why"] in (AGREES, MISREAD_AGREES, OLD, OTHER):
                judged += 1
                fits = v["why"] in (AGREES, MISREAD_AGREES)
                day = {True: "the day its page gives it",
                       False: "another act's day",
                       None: "no day its page gives it"}[v["own_day"]]
                day_split[(day, fits)] += 1
                now, was = (days_from_page(v, led["new"]),
                            days_from_page(v, led["old"]))
                if now is not None:
                    measured += 1
                    nearer += now < was
                found = faults(v, led["new"], led["old"])
                own_day_wrong += OWN_DAY_OTHER_YEAR in found
                if NEARER_AS_IT_WAS in found:
                    revert_nearer.append(e["slug"])
                if not fits:
                    named[(v["why"], day)].append(
                        f"{e['slug']} ({where}, {led['new']}, {beside(v)})")
            else:
                unplaced[v["why"]].append(f"{e['slug']} ({where})")
        print(f"{name}: {len(acted):,} acted rows, {len(rows):,} on a page"
              f" printing two years")
        for why, n in tally.most_common():
            print(f"  {n:6,}  {why}")
        print("  of those placed, by the day each carries:")
        for (day, fits), n in sorted(day_split.items()):
            print(f"  {n:6,}  {day}, year {'fits' if fits else 'does not fit'}")
        print(f"  of those placed whose page prints a day of their own"
              f" ({measured:,}), nearer it as repaired than as they were:"
              f" {nearer:,}")
        for (why, day), slugs in sorted(named.items()):
            print(f"  {why}, carrying {day} ({len(slugs)}):")
            for s in slugs:
                print(f"      {s}")
        for why, slugs in sorted(unplaced.items()):
            print(f"  not judged, {why} ({len(slugs)}):")
            for s in slugs:
                print(f"      {s}")
    for slug in revert_nearer:
        print(f"  nearer its page as it was: {slug}")
    if not any(vols.values()):
        judged = 0
    code, line = verdict(judged, own_day_wrong, len(revert_nearer))
    print(line)
    return code

if __name__ == "__main__":
    sys.exit(main())
