#!/usr/bin/env python3
"""Which cached pages hold no text, and whether a volume's blanks have a pattern.

WHY THIS EXISTS. `calendarofinquis82grea` stores 126 entries and has 878
cached pages -- one entry every seven pages, against a corpus median of
4.30 entries a page. Three explanations were tried and each was wrong:
the record numbers counted as a measure of under-segmentation were noise
(years, page furniture and file references matched the pattern); the
parser was not under-segmenting at all (100% of its entries begin with a
record head and the median step between neighbours is 1); and a check for
earlier records in the page text matched nothing, which proved nothing.

What was actually true: **856 of its 1,308 cached pages hold no words**,
and 98% of those are EVEN leaves against 3% of odd. The images are there
and are nearly white -- mean brightness 220, 0.1% dark pixels, where a
printed page runs 5-15%. The volume's text is on its odd leaves and the
even ones are an artefact of how it was fetched.

So the parser was never the problem, and no amount of re-OCR would have
helped: there is nothing on those pages to read. What it costs is real --
791 pages across the two affected volumes are OCR'd again on every pass.

A PARITY GAP IS THE SIGNAL, not a blank rate. Blank pages are ordinary:
`patentrollsreig02lytegoog` is 44% blank on both parities, which is a
different fault and not this one. A volume where ONE parity is blank and
the other is not was fetched wrongly.

    python3 scripts/the_cache_holds_blank_pages.py
    python3 scripts/the_cache_holds_blank_pages.py --min-pages 50 --csv out.csv
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.aalt.ocr_tesseract import _read_tsv, _tsv_words   # noqa: E402

CACHE = "data/aalt/tess_cache"
WORDS = 40          # ocr_tesseract's own threshold for "this page held text"
PARITY_GAP = 0.50   # one side blank and the other not


def survey(cache: str, min_pages: int) -> list:
    tot = collections.defaultdict(collections.Counter)
    blank = collections.defaultdict(collections.Counter)
    seen = 0
    for f in os.listdir(cache):
        m = re.match(r"(.+)_leaf(\d+)\.tsv$", f)
        if not m:
            continue
        seen += 1
        ident, leaf = m.group(1), int(m.group(2))
        try:
            w = _tsv_words(_read_tsv(os.path.join(cache, f)))
        except OSError:
            w = 0
        tot[ident][leaf % 2] += 1
        if w < WORDS:
            blank[ident][leaf % 2] += 1
    if not seen:
        raise SystemExit(f"no cached TSVs in {cache}; nothing measured")
    out = []
    for ident, t in tot.items():
        n = sum(t.values())
        if n < min_pages:
            continue
        rate = [blank[ident][k] / t[k] if t[k] else 0.0 for k in (0, 1)]
        out.append({"volume": ident, "pages": n, "blank": sum(blank[ident].values()),
                    "even_blank": round(rate[0], 4), "odd_blank": round(rate[1], 4),
                    "parity_gap": round(abs(rate[0] - rate[1]), 4)})
    return sorted(out, key=lambda r: -r["parity_gap"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--min-pages", type=int, default=100)
    ap.add_argument("--csv")
    a = ap.parse_args(argv)

    rows = survey(a.cache, a.min_pages)
    print(f"  {len(rows)} volumes with {a.min_pages}+ cached pages\n")
    print(f"  {'gap':>6} {'even':>6} {'odd':>6} {'pages':>7} {'blank':>7}  volume")
    for r in rows[:10]:
        print(f"  {r['parity_gap']*100:>5.0f}% {r['even_blank']*100:>5.0f}%"
              f" {r['odd_blank']*100:>5.0f}% {r['pages']:>7,} {r['blank']:>7,}"
              f"  {r['volume'][:34]}")
    bad = [r for r in rows if r["parity_gap"] > PARITY_GAP]
    wasted = sum(r["blank"] for r in bad)
    print(f"\n  fetched wrongly (one parity blank): {len(bad)}"
          f"; {wasted:,} pages re-read for nothing on every pass")
    for r in bad:
        print(f"   {r['volume']}: {r['blank']:,} of {r['pages']:,}")
    if a.csv:
        with open(a.csv, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader(); w.writerows(rows)
        print(f"  wrote {a.csv}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
