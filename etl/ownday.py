"""The day printed beside an act, read by position where no Tesseract page is cached.

On the served corpus of 2026-11-18, 17 undated entries in three Archive
volumes carry, as their margin date, the LAST date their page read. The
Archive's djvu text reads a page's margin column after its body, so
`parse_djvu`, reading in text order, gave every act on such a page the date
read last; on these pages that date was misread too (`June 80.`, the bold 3
read as 8), so all were stored undated. `etl.julianleap` repairs the digit,
and would have dated them all 30 June or 30 May. Their pages were read by
position on 2026-11-10 and refused (`margin_days_seen.csv`, `rejected`):
Charter Rolls vol. 2 leaf 233 prints May 28, May 28, June 4 and June 30 down
its margin beside the four grants that stored `May 80.`, so Robert Giffard's
fair at Horningdon is 30 June 1277, not 30 May.

`etl.collapsedday` gives an act the day printed beside it, but it reads
Tesseract's TSV, and these volumes have none. This pass reads the word
positions the Archive's own OCR keeps (`<identifier>_djvu.xml` in the gap
cache). The act is found by the letters of its opening, once in the volume;
its day is the last margin date printed at or above its first line, and
where it opens its page with none above it, the last date of the page before
(the calendar's convention: an act with no date of its own is under the one
above it). A margin date is a line of its own, of at most three words, left
of the page's body, that the parser's margin pattern reads.

A reading by position is a rule, and a rule is no witness to what it reads.
So nothing is written on it alone: each act's page was cropped and read, one
row per act in `data/aalt/own_days_seen.csv`, `confirmed` only where the scan
prints, beside the act or above it, the day the text gives. A row is written
only where that ledger confirms it, the text still gives that day, the row is
still undated and still carries the date it was read with, its regnal year
gives its stored year for that day (`etl.aalt.reigns.reign_year`), and the
day falls inside the years its volume states. At most four cells an entry:
`raw_date_text` (to the margin date as the text reads it), `entry_date`,
`month` where it changes, and `date_confidence` (`uncertain` to `inferred`,
what `flush` writes for a dated entry), every original in
`data/aalt/own_margin_days.csv` through `etl.refile.write_cells`.

An Iowa volume has no djvu text; its page PDFs' text layer is another
reader, not built here, so an Iowa row is `UNREAD` and kept.

    python3 -m etl.ownday <db> --cache data/aalt/gap_cache                 # report
    python3 -m etl.ownday <db> --cache data/aalt/gap_cache --write-ledger  # the text's day, into the seen ledger
    python3 -m etl.ownday <db> --cache data/aalt/gap_cache --apply
    python3 -m etl.ownday <db> --revert
"""
from __future__ import annotations

import argparse
import collections
import csv
import html
import os
import re
import sqlite3
import statistics
import sys

from etl import refile
from etl.aalt.parse_calendar import _is_bare_address
from etl.aalt.parse_djvu import _MARGIN_DATE_RE, margin_month_day, real_date
from etl.aalt.reigns import reign_year
from etl.collapsedday import _ADDRESS_AT_RE
from etl.db import connect
from etl.printed_spans import spans_by_volume_code, title_years

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEN = os.path.join(ROOT, "data", "aalt", "own_days_seen.csv")
LEDGER = os.path.join(ROOT, "data", "aalt", "own_margin_days.csv")
CACHE = os.path.join(ROOT, "data", "aalt", "gap_cache")
PROPOSER = "etl.ownday"
SEEN_FIELDS = ["slug", "volume_code", "leaf", "read_as", "beside", "printed",
               "status", "decided_by", "note"]
# a margin date is a line of its own: month, day, and at most a stray mark
MARGIN_WORDS = 3
# the letters of an act's opening it is found by, once in its volume
OPENING_LETTERS = 45

WITHDRAWN = ("no longer proposed: the entry is dated, no longer carries the"
             " date it was read with, or its page no longer confirms the day")
WRITTEN = "written: the day printed beside it, the scan confirming the text"
UNSEEN = "left: the text gives a day, but no one has read its page yet"
DISAGREE = "left: the scan prints another day than the text gives"
REJECTED = "left: its page was read and refuses the text's day"
UNREAD = "left: no text of its volume is cached here (an Iowa page, or none)"
UNPLACED = "left: its opening is not found once in its volume's text"
NO_DATE = "left: no margin date at or above it, on its page or the page before"
NO_END = "left: the end of its own text is not read after its opening"
MANY = ("left: another margin date is printed beside a line of its own text,"
        " so it holds more than one act")
DATED = "left: it is dated now"
MOVED = "left: it no longer carries the date it was read with"
GONE = "left: no entry holds this slug"
OTHER_YEAR = ("left: its regnal year gives another year for this day than the"
              " one stored, so the year is not the parser's")
NO_YEAR = "left: no year, regnal year or reign to build the date from"
NO_DAY = "left: a day the calendar does not hold"
OUTSIDE = "left: a day outside the years its volume states"

_OBJECT_RE = re.compile(r'<OBJECT [^>]*usemap="([^"]+)"[^>]*>(.*?)</OBJECT>',
                        re.S)
_PAGE_NO_RE = re.compile(r"_(\d+)\.djvu$")
_LINE_RE = re.compile(r"<LINE>(.*?)</LINE>", re.S)
_WORD_RE = re.compile(
    r'<WORD coords="(\d+),(\d+),(\d+),(\d+)[^"]*"[^>]*>(.*?)</WORD>', re.S)


def djvu_pages(path: str) -> dict[int, list[list[tuple]]]:
    """{leaf: [line, ...]} from an Archive `_djvu.xml`; a line is a list of
    words (x0, top, x1, bottom, text) in the order the OCR read them. The
    djvu coordinates are left, bottom, right, top."""
    with open(path, encoding="utf-8") as f:
        s = f.read()
    pages: dict[int, list[list[tuple]]] = {}
    for m in _OBJECT_RE.finditer(s):
        n = _PAGE_NO_RE.search(m.group(1))
        if not n:
            continue
        lines = []
        for lm in _LINE_RE.finditer(m.group(2)):
            words = [(int(x0), int(top), int(x1), int(bottom),
                      html.unescape(t).strip())
                     for x0, bottom, x1, top, t in _WORD_RE.findall(lm.group(1))]
            words = [w for w in words if w[4]]
            if words:
                lines.append(words)
        pages[int(n.group(1))] = lines
    return pages


def letters(text: str | None) -> str:
    return re.sub(r"[^a-z]", "", (text or "").lower())


def letters_index(pages: dict) -> list[tuple[int, str, list]]:
    """[(leaf, the page's letters, (line, word) of each letter)], built once
    a volume: every act of it is looked for in the same strings."""
    out = []
    for n in sorted(pages):
        buf, owner = [], []
        for li, line in enumerate(pages[n]):
            for wi, w in enumerate(line):
                for ch in letters(w[4]):
                    buf.append(ch)
                    owner.append((li, wi))
        out.append((n, "".join(buf), owner))
    return out


def _find(index: list, key: str) -> list[tuple[int, int, int, int, int]]:
    """Every (leaf, line, word, last line, last word) at which `key` is
    read, the last two holding its last letter."""
    hits = []
    for n, s, owner in index:
        j = s.find(key)
        while j >= 0:
            hits.append((n,) + owner[j] + owner[j + len(key) - 1])
            j = s.find(key, j + 1)
    return hits


def place(pages: dict, opening: str | None,
          index: list | None = None) -> list[tuple[int, int, int]]:
    """Every (leaf, line, word) at which the act's opening letters begin.

    `OPENING_LETTERS` letters first; where the volume holds them more than
    once (two grants of a fair to Robert Giffard, Charter Rolls vol. 2
    leaves 233 and 251), twice and four times as many, until one place is
    left. A longer key the text does not hold leaves the shorter key's
    places, which are more than one, so the act is not placed. An opening
    shorter than `OPENING_LETTERS` letters is not looked for: a short key
    finds `The like to the same` everywhere."""
    whole = letters(opening)
    if len(whole) < OPENING_LETTERS:
        return []
    if index is None:
        index = letters_index(pages)
    hits: list = []
    for n in (OPENING_LETTERS, 2 * OPENING_LETTERS, 4 * OPENING_LETTERS):
        found = [h[:3] for h in _find(index, whole[:n])]
        if not found:
            break
        hits = found
        if len(found) == 1 or n >= len(whole):
            break
    return hits


def body_left(lines: list) -> float | None:
    """Where the page's body begins: the median start of its long lines."""
    starts = [line[0][0] for line in lines if len(line) >= 6]
    return statistics.median(starts) if starts else None


def margin_dates(lines: list) -> list[tuple[int, str]]:
    """[(top, text)] of the page's margin dates, top to bottom."""
    left = body_left(lines)
    out = []
    for line in lines:
        text = " ".join(w[4] for w in line)
        if (len(line) <= MARGIN_WORDS and _MARGIN_DATE_RE.search(text)
                and (left is None or line[-1][2] < left)):
            out.append((line[0][1], text))
    return sorted(out)


def beside(pages: dict, leaf: int, li: int, wi: int) -> dict | None:
    """The margin date an act at (leaf, line, word) is under: the last at or
    above its first line (half a line's height of grace), else the last of
    the page before. None where neither page prints one."""
    lines = pages[leaf]
    top = lines[li][wi][1]
    heights = [w[3] - w[1] for line in lines for w in line if w[3] > w[1]]
    grace = statistics.median(heights) / 2 if heights else 0
    level = [d for d in margin_dates(lines) if d[0] <= top + grace]
    if level:
        how = "beside" if level[-1][0] >= top - grace else "above"
        return {"leaf": leaf, "top": level[-1][0], "text": level[-1][1],
                "how": how, "grace": grace}
    before = margin_dates(pages.get(leaf - 1) or [])
    if before:
        return {"leaf": leaf - 1, "top": before[-1][0],
                "text": before[-1][1], "how": "page before", "grace": grace}
    return None


def own_text(text: str | None) -> str:
    """The row's text without a trailing bare address: the address of the
    next Close Roll writ, which the parser cut onto the act above it
    (`collapsedday.addresses_before`; leaf 56 of CCR 1307-13 opens "The like
    to the sheriffs ..." and the row ends "To Walter de Gloucester,
    escheator on this side Trent.", beside `June 16.`, the next writ's day). A
    row keeps its own day with it, as the address passes held; any other
    text beside a later date is a second act."""
    text = text or ""
    for m in _ADDRESS_AT_RE.finditer(text):
        if m.start() and _is_bare_address(text[m.end():]):
            return text[:m.start()]
    return text


def end_of(pages: dict, index: list, text: str | None,
           start: tuple[int, int, int]) -> tuple[int, int] | None:
    """(leaf, top) of the last line of the row's own text: where its last
    `OPENING_LETTERS` letters are first read at or after its opening. None
    where they are not read there."""
    whole = letters(own_text(text))
    if len(whole) < OPENING_LETTERS:
        return None
    leaf, li, wi = start
    at = (leaf, pages[leaf][li][wi][1])
    ends = sorted((n, pages[n][eli][ewi][1])
                  for n, _li, _wi, eli, ewi in _find(index,
                                                     whole[-OPENING_LETTERS:]))
    ends = [e for e in ends if e >= at]
    return ends[0] if ends else None


def dates_within(pages: dict, start: tuple[int, int], end: tuple[int, int],
                 grace: float) -> list[tuple[int, int, str]]:
    """[(leaf, top, text)] of the margin dates printed beside a line of the
    row after its first, down to its last: each is another act's day, so
    the row holds more than one act."""
    out = []
    for n in range(start[0], end[0] + 1):
        lo = start[1] + grace if n == start[0] else float("-inf")
        hi = end[1] + grace if n == end[0] else float("inf")
        out += [(n, top, t) for top, t in margin_dates(pages.get(n) or [])
                if lo < top <= hi]
    return out


def identifier_of(volume_code: str | None) -> str | None:
    """`charter/ia_calendarofcharte01grea` -> `calendarofcharte01grea`;
    None for an Iowa volume, which has no djvu text."""
    tail = (volume_code or "").split("/", 1)[-1]
    if not tail.startswith("ia_") or tail.startswith("ia_iowa_"):
        return None
    return tail[3:]


class Texts:
    """The djvu text of each volume, and its letters, read once, from
    `cache`."""

    def __init__(self, cache: str | None):
        self.cache = cache
        self._got: dict = {}

    def __call__(self, volume_code: str) -> tuple | None:
        """-> (pages, letters index), or None where none is cached."""
        ident = identifier_of(volume_code)
        if ident is None or not self.cache:
            return None
        if ident not in self._got:
            path = os.path.join(self.cache, f"{ident}_djvu.xml")
            pages = djvu_pages(path) if os.path.exists(path) else None
            self._got[ident] = (None if not pages
                                else (pages, letters_index(pages)))
        return self._got[ident]


def read_seen(path: str | None = None) -> list[dict]:
    path = path or SEEN
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_seen(rows: list[dict], path: str | None = None) -> None:
    path = path or SEEN
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SEEN_FIELDS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in SEEN_FIELDS})
    os.replace(tmp, path)


def _same_day(a: str | None, b: str | None) -> bool:
    ma, mb = margin_month_day(a), margin_month_day(b)
    return ma is not None and ma == mb


def survey(conn: sqlite3.Connection, seen: list[dict], texts,
           printed: dict | None = None) -> dict:
    """Judge every row of the seen ledger against the corpus and its text.

    -> {"classes": Counter, "cells", "written": [slug], "left": {slug: why},
    "read": {slug: the text's reading}, "unread": {slug}}. `texts` maps a
    volume code to its pages and their letters (`Texts`); `printed` is {volume_code: (first,
    last)} as `spans_by_volume_code` gives it."""
    if printed is None:
        printed = spans_by_volume_code(
            [c for (c,) in conn.execute("SELECT volume_code FROM volumes")])
    classes: collections.Counter = collections.Counter()
    cells: list[dict] = []
    written: list[str] = []
    left: dict[str, str] = {}
    read: dict[str, dict] = {}
    unread: set[str] = set()

    def leave(slug, why):
        classes[why] += 1
        left[slug] = why

    cur = conn.cursor()
    cur.row_factory = sqlite3.Row      # a plain connection reads as one too
    for row in seen:
        slug = row["slug"]
        e = cur.execute(
            "SELECT e.id, e.slug, e.entry_date, e.year, e.month,"
            "       e.regnal_year, e.raw_date_text, e.date_confidence,"
            "       e.entry_text, m.short_code AS reign, v.volume_code, v.title"
            "  FROM entries e LEFT JOIN monarchs m ON m.id = e.monarch_id"
            "  LEFT JOIN volumes v ON v.id = e.volume_id"
            " WHERE e.slug = ?", (slug,)).fetchone()
        if e is None:
            leave(slug, GONE)
            continue
        if e["entry_date"]:
            leave(slug, DATED)
            continue
        if (e["raw_date_text"] or "") != row["read_as"]:
            leave(slug, MOVED)
            continue
        text = texts(e["volume_code"])
        if text is None:
            unread.add(slug)
            leave(slug, UNREAD)
            continue
        pages, index = text
        hits = place(pages, e["entry_text"], index)
        if len(hits) != 1:
            leave(slug, UNPLACED)
            continue
        got = beside(pages, *hits[0])
        if got is None or margin_month_day(got["text"]) is None:
            leave(slug, NO_DATE)
            continue
        read[slug] = got
        end = end_of(pages, index, e["entry_text"], hits[0])
        if end is None:
            leave(slug, NO_END)
            continue
        leaf, li, wi = hits[0]
        others = dates_within(pages, (leaf, pages[leaf][li][wi][1]), end,
                              got["grace"])
        if others:
            got["others"] = [t for _n, _top, t in others]
            leave(slug, MANY)
            continue
        if row["status"] == "rejected":
            leave(slug, REJECTED)
            continue
        if row["status"] != "confirmed":
            leave(slug, UNSEEN)
            continue
        if not _same_day(got["text"], row["printed"]):
            leave(slug, DISAGREE)
            continue
        month, day = margin_month_day(got["text"])
        if not (e["year"] and e["regnal_year"] and e["reign"]):
            leave(slug, NO_YEAR)
            continue
        if reign_year(e["reign"], e["regnal_year"], month, day) != e["year"]:
            leave(slug, OTHER_YEAR)
            continue
        iso = real_date(e["year"], month, day)
        if iso is None:
            leave(slug, NO_DAY)
            continue
        span = printed.get(e["volume_code"]) or title_years(e["title"])
        if span is not None and not span[0] <= e["year"] <= span[1]:
            leave(slug, OUTSIDE)
            continue
        where = {"beside": "printed beside it",
                 "above": "printed above it, its own having none",
                 "page before": "the last of the page before, it opening"
                                " its page with no date of its own"}[got["how"]]
        why = (f"{got['text']!r} on leaf {got['leaf']}, {where} (the"
               f" Archive's text by position; the scan reads"
               f" {row['printed']!r}), where it carried {e['raw_date_text']!r},"
               f" the last margin date its page read; {e['regnal_year']}"
               f" {e['reign']} gives {iso}")
        for col, old, new in (("raw_date_text", e["raw_date_text"], got["text"]),
                              ("entry_date", e["entry_date"], iso),
                              ("month", e["month"], month),
                              ("date_confidence", e["date_confidence"],
                               "inferred")):
            if refile._as_written(old) != refile._as_written(new):
                cells.append(dict(refile._row("entries", e["id"], slug, col,
                                              old, new, why),
                                  proposed_by=PROPOSER))
        classes[WRITTEN] += 1
        written.append(slug)
    return {"classes": classes, "cells": refile._sorted(cells),
            "written": written, "left": left, "read": read, "unread": unread}


def ledger_rows(seen: list[dict], got: dict) -> list[dict]:
    """The seen ledger with the text's reading of each act filled in; what a
    person wrote (printed, status, decided_by, note) is kept as it is."""
    out = []
    for row in seen:
        r = dict(row)
        g = got["read"].get(row["slug"])
        if g is not None:
            r["leaf"] = str(g["leaf"])
            r["beside"] = g["text"]
        out.append(r)
    return out


def apply(conn: sqlite3.Connection, got: dict, path: str | None = None) -> int:
    """Write the days, every original on disk first."""
    return refile.write_cells(conn, got["cells"], path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo="python3 -m etl.ownday <db> --revert",
                              keep=frozenset(got["unread"]), owner=PROPOSER)


def revert(conn: sqlite3.Connection, path: str | None = None) -> tuple:
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def undated(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM entries WHERE entry_date IS NULL"
                        " OR entry_date = ''").fetchone()[0]


def report(conn: sqlite3.Connection, got: dict) -> None:
    print(f"  undated entries: {undated(conn):,}")
    for cls, n in got["classes"].most_common():
        print(f"    {n:5,}  {cls}")
    for slug in got["written"]:
        g = got["read"][slug]
        print(f"      {slug}  {g['text']!r} leaf {g['leaf']} ({g['how']})")
    for slug, why in got["left"].items():
        g = got["read"].get(slug)
        said = f"  text: {g['text']!r} leaf {g['leaf']} ({g['how']})" if g else ""
        print(f"      {slug}  {why}{said}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.ownday",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus database (REQUIRED: this pass writes)")
    ap.add_argument("--cache", default=CACHE,
                    help="the directory holding <identifier>_djvu.xml")
    ap.add_argument("--seen", default=SEEN)
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--write-ledger", action="store_true",
                    help="write the text's day into the seen ledger; nothing"
                         " in the corpus is written")
    ap.add_argument("--apply", action="store_true",
                    help="write the days the seen ledger confirms (ledger"
                         " first)")
    ap.add_argument("--revert", action="store_true",
                    help="put every original this corpus still holds back")
    args = ap.parse_args(argv)
    if sum((args.apply, args.revert, args.write_ledger)) > 1:
        print("  one of --apply, --revert, --write-ledger: nothing done",
              file=sys.stderr)
        return 2
    if args.revert:
        if not os.path.exists(args.ledger):
            print(f"  nothing to revert: no ledger at {args.ledger}",
                  file=sys.stderr)
            return 2
        n, left = revert(connect(args.db), args.ledger)
        print(f"  reverted {n:,} cells; {len(left):,} left by name")
        for line in left[:10]:
            print(f"    {line}")
        return 0
    seen = read_seen(args.seen)
    if not seen:
        print(f"  no seen ledger at {args.seen}: nothing to judge",
              file=sys.stderr)
        return 2
    conn = connect(args.db, readonly=not args.apply)
    texts = Texts(args.cache)
    got = survey(conn, seen, texts)
    report(conn, got)
    if not got["read"] and not got["written"]:
        print(f"  no act was read from {args.cache}: is that the gap cache?",
              file=sys.stderr)
        return 2
    if args.write_ledger:
        write_seen(ledger_rows(seen, got), args.seen)
        print(f"\n  wrote the text's day for {len(got['read']):,} acts into"
              f" {os.path.relpath(args.seen, ROOT)}")
    if args.apply:
        n = apply(conn, got, args.ledger)
        print(f"\n  wrote {n:,} cells ({len(got['written']):,} entries)"
              f" through {os.path.relpath(args.ledger, ROOT)}")
        report(conn, survey(conn, seen, texts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
