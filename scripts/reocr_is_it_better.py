#!/usr/bin/env python3
"""The night's re-OCR proposals, measured against the corpus's own reading.

WHY THIS EXISTS. The nightly re-reads the worst-scoring volumes with
Tesseract 5 and writes one JSONL of proposed entries per volume into
data/nightly/reocr/. Nothing read them. Grepped 2026-09-23: the only file in
the repository that mentions that directory is the script that writes it, so
every night's work went into a folder and stopped there -- which is the
fault this project keeps finding in itself, work done that nothing reads.

WHAT IT ANSWERS. Whether the new reading is BETTER, which is the only
question that decides anything, and it is not answered by looking at a page.
"the fetched text is far better" was an impression that the numbers flatly
contradicted once taken (0.66 both ways), and this is the instrument that
took them: `ocr_failure_kinds.measure_texts`, the corpus's own vocabulary,
the same function `acquired_text_quality.py` uses, so the two readings are
judged by one measure rather than by two that resemble each other.

WHAT A ROW SAYS, per volume:

    entries     how many the new read parsed, against the corpus's count.
                These are NOT comparable as a quality signal -- the two
                segment differently, and calendarentries02offigoog holds
                3,774 from the original parse and yields 3,089 re-read -- so
                the count is context, not a verdict.
    english     the share of words in the corpus's own vocabulary. This is
                the verdict. Higher is a better read.
    dated       the share with a date the parser could resolve.
    placed      the share with a place.

NOTHING IS ADOPTED HERE. A proposal is swapped into the served corpus by a
human deciding to; this only says which are worth the decision.

    python3 scripts/reocr_is_it_better.py
    python3 scripts/reocr_is_it_better.py --csv out.csv
"""
from __future__ import annotations

import argparse
import csv
import glob
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl.db import connect                                        # noqa: E402

PROPOSALS = os.path.join(ROOT, "data", "nightly", "reocr")

_spec = importlib.util.spec_from_file_location(
    "ocr_failure_kinds", os.path.join(ROOT, "scripts", "ocr_failure_kinds.py"))
OFK = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(OFK)


def proposal(path: str) -> list:
    """Every reading in one JSONL, skipping lines that do not parse."""
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def volume_code(conn, ident: str) -> str | None:
    """The corpus's volume_code for an IA identifier.

    Matched on the suffix because the code carries a roll-type prefix the
    proposal file name does not: `ipm/ia_calendarofinquis04grea`."""
    row = conn.execute(
        "SELECT volume_code FROM volumes WHERE volume_code LIKE ?",
        ("%ia_" + ident,)).fetchone()
    return row["volume_code"] if row else None


def share(rows: list, key) -> float:
    return sum(1 for r in rows if key(r)) / max(len(rows), 1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=os.path.join(ROOT, "data",
                                                 "rolls_public_demo.db"))
    ap.add_argument("--dir", default=PROPOSALS)
    ap.add_argument("--csv", default="")
    a = ap.parse_args(argv)

    files = sorted(glob.glob(os.path.join(a.dir, "*.jsonl")))
    if not files:
        print(f"no proposals in {a.dir}")
        return 2
    conn = connect(a.db, readonly=True)
    try:
        vocab = OFK.english_vocab(conn)
        print(f"{len(files)} proposals, judged against a vocabulary of"
              f" {len(vocab):,} words the corpus itself uses\n")
        print(f"  {'volume':<30} {'model':<6} {'entries':>16}   {'english':>15}"
              f"   {'dated':>6} {'placed':>6}   verdict")
        out = []
        for f in files:
            ident = os.path.basename(f)[:-len(".jsonl")]
            # THE MODEL IS IN THE NAME. The nightly writes <ident>.jsonl for
            # eng and <ident>.<model>.jsonl for anything else, so the two
            # readings of one volume sit side by side and this says which
            # read better. Without the split the identifier carries the
            # suffix, matches no volume_code, and every fine-tuned proposal
            # reads "not in the corpus; a new volume".
            model = "eng"
            if "." in ident:
                ident, model = ident.rsplit(".", 1)
            rows = proposal(f)
            if not rows:
                print(f"  {ident:<30} {model:<6} empty proposal")
                continue
            code = volume_code(conn, ident)
            new = OFK.measure_texts([r.get("entry_text") or "" for r in rows],
                                    vocab, ident)
            old = OFK.measure(conn, code, vocab) if code else {}
            n_old = conn.execute(
                "SELECT count(*) n FROM entries e JOIN volumes v"
                " ON v.id=e.volume_id WHERE v.volume_code=?",
                (code,)).fetchone()["n"] if code else 0
            ne, oe = new.get("english", 0.0), old.get("english", 0.0)
            if not code:
                verdict = "not in the corpus; a new volume"
            elif ne > oe + 0.02:
                verdict = f"BETTER by {ne - oe:+.3f}"
            elif ne < oe - 0.02:
                verdict = f"worse by {ne - oe:+.3f}"
            else:
                verdict = "the same read"
            print(f"  {ident:<30} {model:<6} {len(rows):>7,} vs {n_old:>6,}"
                  f"   {ne:>6.3f} vs {oe:<6.3f}"
                  f"   {share(rows, lambda r: r.get('entry_date')):>5.0%}"
                  f" {share(rows, lambda r: r.get('raw_location_text')):>6.0%}"
                  f"   {verdict}")
            out.append({"volume": ident, "model": model, "volume_code": code or "",
                        "entries_new": len(rows), "entries_corpus": n_old,
                        "english_new": round(ne, 4),
                        "english_corpus": round(oe, 4),
                        "dated": round(share(rows, lambda r: r.get("entry_date")), 4),
                        "placed": round(share(rows, lambda r: r.get("raw_location_text")), 4),
                        "verdict": verdict})
    finally:
        conn.close()

    better = [r for r in out if r["verdict"].startswith("BETTER")]
    print(f"\n  {len(better)} of {len(out)} read better than the corpus does.")
    print("  Nothing is adopted by this script; swapping a volume in is a"
          " human's decision.")
    if a.csv:
        with open(a.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(out[0]))
            w.writeheader()
            w.writerows(out)
        print(f"\n-> {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
