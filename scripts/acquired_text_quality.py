#!/usr/bin/env python3
"""How good is the text we just fetched, and is it better than what we hold?

Two questions, and the second is the one that decides anything.

  IS IT WORTH INGESTING? Thirty-two volumes of the Calendar of Patent Rolls
  were preserved by the Wayback Machine, discovered months ago, and never
  fetched. Whether they belong in the edition depends on whether their text is
  legible, and that is measurable: the fraction of their words that are in the
  corpus's OWN vocabulary, which is what `scripts/ocr_failure_kinds.py` uses to
  classify 183 volumes by why they read badly.

  IS IT BETTER THAN OURS? Fifteen of these volumes are already in the corpus.
  MEASURED, THE CHARACTERS ARE THE SAME: the eighteen legible new volumes read
  0.65 to 0.69 and the corpus's own fifteen read 0.61 to 0.68, against a
  corpus-wide median of 0.67. They came off the same Iowa PDFs, so that is the
  expected answer, and it is the opposite of the one this script was started
  on -- one clean-looking sample page is not a measure, and "the fetched text
  is far better" was an impression the numbers did not support.

  WHAT IS ACTUALLY DIFFERENT IS THE STRUCTURE, and it is not a matter of
  opinion. `etl.aalt.acquire` fetches one PDF per printed page and joins them
  with a form feed in the book's own order, and the printed page number is in
  each filename (`Henry5vol1page0061.pdf`), so every page of an acquired file
  has a known printed number by construction. Not one of the 47,279 entries
  the corpus holds from these volumes records a printed page or a leaf, which
  is why the only route they offer back to the source is the whole book. That
  is the gain a re-ingest would buy -- page-level citation for 8.1% of the
  corpus -- and it is worth saying in those terms rather than as a claim about
  better text.

ONE INSTRUMENT. The measure is imported from ocr_failure_kinds, not copied:
comparing an acquired file with an ingested volume is exactly the comparison
two similar-but-separate measures would get wrong.

A PAGE IS NOT AN ENTRY. `etl.aalt.acquire` joins page texts with a form feed,
so a volume file splits into printed pages, while the corpus holds entries.
Both are "readings" for the purposes of the measure, but `per_entry` is not
comparable between them and is reported for each in its own units.

    python3 scripts/acquired_text_quality.py --db data/rolls_public_demo.db
    python3 scripts/acquired_text_quality.py --db data/... --csv out.csv
"""
from __future__ import annotations

import argparse
import csv
import glob
import importlib.util
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl.db import connect                                        # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "ocr_failure_kinds", os.path.join(ROOT, "scripts", "ocr_failure_kinds.py"))
OFK = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(OFK)

TEXTS = os.path.join(ROOT, "data", "aalt", "texts")
# A page with almost nothing on it is a plate, a blank or a failed fetch, and
# averaging it in would make a good volume look thin.
MIN_PAGE_CHARS = 200


def acquired() -> dict:
    """{volume dir: [page texts]} for every Iowa volume on disk."""
    out = {}
    for path in sorted(glob.glob(os.path.join(TEXTS, "*", "iowa_*.txt"))):
        vol = re.sub(r"^iowa_|\.txt$", "",
                     os.path.basename(path)).strip().lower()
        try:
            body = open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        pages = [p for p in body.split("\f") if len(p.strip()) >= MIN_PAGE_CHARS]
        if pages:
            out[vol] = pages
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--csv", default="")
    a = ap.parse_args(argv)

    files = acquired()
    if not files:
        print(f"no acquired Iowa text under {TEXTS}")
        return 2
    conn = connect(a.db, readonly=True)
    try:
        vocab = OFK.english_vocab(conn)
        held = {v.split("iowa_")[-1]: v for (v,) in conn.execute(
            "SELECT volume_code FROM volumes"
            " WHERE volume_code LIKE '%iowa!_%' ESCAPE '!'")}
        rows = []
        for vol, pages in sorted(files.items()):
            m = OFK.measure_texts(pages, vocab, vol)
            kind, _ = OFK.classify(m)
            r = {"volume": vol, "pages": len(pages),
                 "acquired_english": m["english"],
                 "acquired_latin_marks": m["latin_marks"],
                 "acquired_chars_per_page": m["per_entry"],
                 "acquired_kind": kind,
                 "in_corpus": "yes" if vol in held else "no",
                 "corpus_english": "", "corpus_kind": "", "verdict": ""}
            if vol in held:
                cm = OFK.measure(conn, held[vol], vocab)
                if cm:
                    ck, _ = OFK.classify(cm)
                    r["corpus_english"] = cm["english"]
                    r["corpus_kind"] = ck
                    d = m["english"] - cm["english"]
                    # 0.03 is wider than the noise between two readings of the
                    # same scan and narrower than the gap between the three
                    # failure kinds, so "no material difference" is a real
                    # finding here and not a shrug.
                    r["verdict"] = ("the fetched characters read better"
                                    if d >= 0.03 else
                                    "the corpus characters read better"
                                    if d <= -0.03
                                    else "same characters, pages recoverable")
            else:
                r["verdict"] = ("legible, not in the edition"
                                if m["english"] >= 0.55
                                else "poor, not in the edition")
            rows.append(r)
    finally:
        conn.close()

    new = [r for r in rows if r["in_corpus"] == "no"]
    both = [r for r in rows if r["in_corpus"] == "yes"]
    print(f"\n{len(rows)} Iowa volumes on disk: {len(new)} not in the edition,"
          f" {len(both)} already in it\n")
    print(f"{'vol':<7}{'pages':>6}  {'fetched':>8} {'corpus':>7}   "
          f"{'kind of the fetched text':<26} verdict")
    for r in sorted(rows, key=lambda r: (r["in_corpus"], r["volume"])):
        ce = f"{r['corpus_english']:.2f}" if r["corpus_english"] != "" else "  -  "
        print(f"{r['volume']:<7}{r['pages']:>6}  {r['acquired_english']:>8.2f}"
              f" {ce:>7}   {r['acquired_kind']:<26} {r['verdict']}")

    if new:
        ok = [r for r in new if r["acquired_english"] >= 0.55]
        print(f"\n  {len(ok)} of {len(new)} volumes not in the edition read as"
              f" ordinary English ({sum(r['pages'] for r in ok):,} printed"
              " pages)")
    if both:
        better = [r for r in both if r["verdict"].startswith("the fetched")]
        same = [r for r in both if r["verdict"].startswith("same")]
        print(f"  {len(better)} of {len(both)} volumes already in the edition"
              " have better CHARACTERS in the fetched text")
        print(f"  {len(same)} read the same, which is expected: the corpus"
              " read the same Iowa PDFs")
        print(f"  {sum(r['pages'] for r in both):,} printed pages of those"
              " volumes carry a known page number in their filename, against"
              "\n    0 of the entries the corpus holds from them. That, not"
              " the characters, is what a\n    re-ingest would recover.")
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\n-> {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
