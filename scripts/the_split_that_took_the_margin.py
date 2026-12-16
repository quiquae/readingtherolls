"""The page whose column split took the margin for the body.

Measured on 2026-10-25 (`docs/review/2026-10-25-the-split-that-took-the-margin.md`).
The grant to Isabella la Converse (`patent-ia_calendarpatentr05offigoog-01406`,
canonical, and the second copy's `-01378`) is printed on leaf 135 of CPR
1330-34 beside `April 13. / Pont Ste. / Maxence.`, and the corpus holds it
as 4 June 1331, Thetford, page 121, with `Pont Ste.` inside its text. Neither
collapsed-day pass could see it, and not because of the order Tesseract read
the page in: `etl.aalt.parse_djvu._gutter` takes the busiest column of line
starts for the BODY, and on this page more lines start in the margin (13 at
x 611, its dates) than at the body's edge (12 at x 986). It split the page
at x 623, inside the margin, so `June 8.`, `April 13.`, `Norwich.`, `Pont
Ste.` and every `Havering atte` were read as body words, the page read no
date at all, and its 12 acts carry the foot of leaf 134, `June 4.
Thetford.`, and are filed under leaf 134's page. The collapsed-day reader
splits the page where the parser does, so it says the leaf "prints no day",
and the place pass reads only acts the day pass wrote.

So a page is counted here where its own split lies left of the volume's
fallback split (`_page_splits`: the median of the pages `_gutter` was sure
of) AND the reader, splitting the page at the fallback, reads more margin
dates than it does at the page's own split. Both splits are the parser's
own; nothing here proposes a third. Measured on the served corpus of
2026-10-25: **170 of 88,791 cached pages, in 42 volumes, hide 1,776 margin
dates and 206 years; 1,578 entries are placed on them, 1,212 canonical**;
162 of the 170 read no date at all at their own split. 19 more pass the same
test and are counted apart: they were scanned at another scale than their
volume (0.25 to 0.59 of its median width), where the volume's split cuts
through the body (the review of 2026-10-25 read leaf 240 of
`calendarpatentr05offigoog` on its scan); 106 entries sit on them. The 170
are the pages whose margin is densest: a Fine Roll page of one-line acts
each beside a date and a place (leaf 93 of `calendaroffiner12greauoft`, 0
dates against 24, and 2 entries placed on it), a Close Roll list under
`March 25. Pontefract.` (leaf 434 of `calendarofclos03grea`).

THIS IS A MEASUREMENT, NOT A REPAIR, and the repair cannot be one of the
passes that exist. Read at the volume's split, leaf 135 gives the Isabella
act `April 13`, `Pont Ste`, leaf 135, page 122, and the words without `Pont
Ste.`; every pass that repairs a cell first asks that the parser read the
row exactly as stored, and a row whose words change is refused by name. A
corrected split re-reads a page: words, day, place, page and, on the
densest pages, where one act ends and the next begins.

    python3 scripts/the_split_that_took_the_margin.py <db> --cache <tess_cache>
    python3 scripts/the_split_that_took_the_margin.py <db> --cache <c> --csv out.csv

Opens the corpus read-only. Exit 2 where no page was read (a worktree's
`data/aalt/tess_cache` is a symlink to an ignored directory).
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sqlite3
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl import collapsedday  # noqa: E402
from etl.aalt import ocr_tesseract  # noqa: E402
from etl.aalt.parse_djvu import _page_splits  # noqa: E402

FIELDS = ("ident", "leaf", "split", "fallback", "scale", "off_scale",
          "dates_own", "dates_fallback", "years_own", "years_fallback",
          "entries", "canonical", "sample")

# A page this far from its volume's median width was scanned at another
# scale, and the volume's split, an x in pixels, is no reading of it: the
# review of 2026-10-25 cropped leaf 240 of `calendarpatentr05offigoog`
# (0.35 of its volume's width; split 415, fallback 908), whose own split is
# its true gutter and whose two "hidden" dates are body text (`dated ... 1
# December 1309`). Measured over the 189 pages the first version counted,
# 19 are 0.25 to 0.59 of their volume's width and the other 170 are 0.95 to
# 1.05, so the bounds sit in the empty space between, not on a page.
SCALE = (0.8, 1.25)


def page_width(tsv_text: str) -> int | None:
    """The page's width as Tesseract measured it: its level-1 row."""
    for row in tsv_text.splitlines()[1:]:
        c = row.split("\t")
        if len(c) >= 12 and c[0] == "1":
            return int(c[8])
    return None


def hidden(texts: dict) -> tuple[list[dict], dict]:
    """The pages of one volume whose own split hides margin dates.

    `texts` is {leaf: TSV text}, the pages the cache holds. -> (one dict per
    such page, {leaf: its split}). The splits are computed over the volume's
    pages exactly as `collapsedday.survey_volume` hands them to the parser,
    a missing leaf as an empty page."""
    if not texts:
        return [], {}
    pages = [ocr_tesseract.tsv_to_page(texts[leaf]) if texts.get(leaf) else []
             for leaf in range(max(texts) + 1)]
    own, fallback = _page_splits(pages)
    fallback = max(150, fallback)
    split = {leaf: max(150, own[leaf] if own[leaf] is not None else fallback)
             for leaf in texts}
    widths = {leaf: w for leaf in texts if (w := page_width(texts[leaf]))}
    median = statistics.median(widths.values()) if widths else None
    out = []
    for leaf in sorted(texts):
        if own[leaf] is None or split[leaf] >= fallback or not texts[leaf]:
            continue
        at_own = collapsedday.read_page(texts[leaf], split[leaf])
        at_fallback = collapsedday.read_page(texts[leaf], fallback)
        if len(at_fallback["dates"]) > len(at_own["dates"]):
            scale = (round(widths[leaf] / median, 2)
                     if median and leaf in widths else None)
            out.append({"leaf": leaf, "split": split[leaf],
                        "fallback": fallback, "scale": scale,
                        "off_scale": int(scale is None or not
                                         SCALE[0] <= scale <= SCALE[1]),
                        "dates_own": len(at_own["dates"]),
                        "dates_fallback": len(at_fallback["dates"]),
                        "years_own": len(at_own["years"]),
                        "years_fallback": len(at_fallback["years"])})
    return out, split


def placed_on(texts: dict, split: dict, leaves: set, rows: list) -> tuple:
    """-> ({leaf: [(slug, canonical)]} for the rows the collapsed-day reader
    places on one of `leaves`, how many rows filed beside them it could not
    place). A page that reads no date opens no entry, so its acts are filed
    under the last leaf that did: a row is looked for on its filed leaf and
    on every leaf of `leaves` that follows it without a break (leaves 132
    and 133 of `calendarpatentr05offigoog` file theirs under 127 to 130,
    which a window of one leaf counted as none; the review of 2026-10-25).
    The reader at each page's own split, as every pass reads it."""
    read = {}

    def page(leaf):
        if leaf not in texts:
            return None
        if leaf not in read:
            read[leaf] = collapsedday.read_page(texts[leaf], split[leaf])
        return read[leaf]

    out, unplaced = collections.defaultdict(list), 0
    for e in rows:
        window = [e["leaf"]]
        while window[-1] + 1 in leaves:
            window.append(window[-1] + 1)
        if not any(leaf in leaves for leaf in window):
            continue
        i, _, why = collapsedday.place_across([page(leaf) for leaf in window],
                                              e["entry_text"])
        if why:
            unplaced += 1
        elif window[i] in leaves:
            out[window[i]].append((e["slug"], e["canonical"]))
    return out, unplaced


def survey_volume(job: tuple) -> dict:
    """One volume: (identifier, cache, leaves held, rows) -> {"ident",
    "pages": how many were read, "hidden": the pages, each with the entries
    placed on it}."""
    ident, cache, leaves, rows = job
    texts = {}
    for leaf in leaves:
        with open(ocr_tesseract.tsv_path(ident, leaf, cache),
                  encoding="utf-8", errors="replace") as f:
            texts[leaf] = f.read()
    found, split = hidden(texts)
    on, unplaced = placed_on(texts, split, {p["leaf"] for p in found}, rows)
    for p in found:
        p["entries"] = len(on[p["leaf"]])
        p["canonical"] = sum(c for _, c in on[p["leaf"]])
        p["sample"] = " ".join(s for s, _ in on[p["leaf"]][:3])
    return {"ident": ident, "pages": len(texts), "hidden": found,
            "unplaced": unplaced}


def survey(conn: sqlite3.Connection, cache: str, workers: int = 2) -> dict:
    """Every volume the corpus files by leaf and the cache holds."""
    from concurrent.futures import ProcessPoolExecutor
    from etl.canonical import canonical_sql
    from etl.iiif import ia_identifier
    canon = canonical_sql(conn, "e")
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    rows_of = collections.defaultdict(list)
    for e in cur.execute(
            "SELECT e.slug, e.source_url, e.leaf, e.entry_text,"
            f" CASE WHEN {canon} THEN 1 ELSE 0 END AS canonical"
            " FROM entries e WHERE e.leaf IS NOT NULL"):
        ident = ia_identifier(e["source_url"])
        if ident:
            rows_of[ident].append(dict(e))
    held = collections.defaultdict(list)
    for name in (os.listdir(cache) if os.path.isdir(cache) else ()):
        if (m := re.match(r"(.+)_leaf(\d+)\.tsv$", name)):
            held[m.group(1)].append(int(m.group(2)))
    jobs = sorted(((ident, cache, sorted(held[ident]), rows)
                   for ident, rows in rows_of.items() if held.get(ident)),
                  key=lambda j: -len(j[3]))
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(survey_volume, jobs))
    return {"results": results, "volumes_in_corpus": len(rows_of)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("db")
    ap.add_argument("--cache", required=True)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--csv", help="write one row per page found")
    a = ap.parse_args(argv)
    conn = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    got = survey(conn, a.cache, a.workers)
    res = got["results"]
    pages = sum(r["pages"] for r in res)
    every = [dict(ident=r["ident"], **p) for r in res for p in r["hidden"]]
    print(f"read {pages:,} cached pages of {len(res)} of the corpus's"
          f" {got['volumes_in_corpus']} volumes filed by leaf")
    if not pages:
        print("no page was read: is --cache the cache itself?")
        return 2
    for p in report(every):
        print(p)
    print(f"  entries filed beside them the reader could not place:"
          f" {sum(r['unplaced'] for r in res):,}")
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for p in sorted(every, key=lambda p: (p["ident"], p["leaf"])):
                w.writerow(p)
        print(f"wrote {len(every):,} rows to {a.csv}")
    return 0


def report(every: list[dict]) -> list[str]:
    """The lines `main` prints for the pages `hidden` found, the class (the
    pages at their volume's scale) first and the pages scanned at another
    scale apart, because the volume's split is no reading of them."""
    found = [p for p in every if not p["off_scale"]]
    apart = [p for p in every if p["off_scale"]]
    return [
        f"{len(found):,} pages split inside their margin, in"
        f" {len({p['ident'] for p in found})} volumes;"
        f" {sum(1 for p in found if not p['dates_own']):,} of them read"
        " no date at their own split",
        f"  margin dates hidden: "
        f"{sum(p['dates_fallback'] - p['dates_own'] for p in found):,};"
        f" years hidden: "
        f"{sum(max(0, p['years_fallback'] - p['years_own']) for p in found):,}",
        f"  entries placed on them: {sum(p['entries'] for p in found):,},"
        f" {sum(p['canonical'] for p in found):,} canonical",
        f"  apart: {len(apart):,} more pages scanned at another scale than"
        f" their volume (outside {SCALE[0]}-{SCALE[1]} of its median width),"
        f" {sum(p['entries'] for p in apart):,} entries on them, not counted",
    ]


if __name__ == "__main__":
    sys.exit(main())
