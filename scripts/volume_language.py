#!/usr/bin/env python3
"""Measure each volume's language from its own text, and write the answer down.

WHY THIS EXISTS

The nightly re-OCR is for English volumes only: re-reading Latin with an
English model cannot help, because the abbreviation sorts are absent from
every alphabet the engine has (measured 17 September). The job enforced that
with a hand-written blocklist of identifier fragments:

    grep -vE "rotuli|chartarum|india.history|bsb"

On 20 September that list let `close/ia_closerollsofreig02grea` through. It is
the Latin original -- "quod rex eidem Radulfo postea de terra illa saisinam
fieri precepit" -- so it was OCR'd with --lang eng, parsed with the calendar
parser, and produced 0 entries against the 1,505 the corpus already holds.

The name is a poor proxy and the blocklist will always be one volume behind.
"Calendar of the Close Rolls" is the English abstract; "Close Rolls of the
reign of Henry III" and "Rotuli litterarum clausarum" are the Latin text, and
nothing in the identifier reliably separates `closerollsreign00britgoog` from
`calendarofclose04grea` without knowing the edition. So measure the text.

THE MEASURE

The rate of the token "the". English prose runs 5-8%; Latin has no article at
all and scores ~0. It needs no model, no network and no word list, and it does
not care what the file is called. `de`, `et` and `in` are useless here because
the English calendars are full of Latin names and quoted phrases.

Volumes near the boundary are reported as `mixed` rather than guessed, and are
excluded from re-OCR for the same reason a Latin one is: nobody has checked.

    python3 scripts/volume_language.py --db data/rolls_current.db

Writes data/aalt/volume_language.csv. Read-only on the corpus.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.db import connect

# Above this the volume reads as English prose, below it as Latin. The gap
# between the two populations is wide (see the printed summary), so the exact
# cut matters little; what matters is that the middle is reported, not guessed.
ENGLISH_AT = 0.030
LATIN_BELOW = 0.005
SAMPLE = 300          # entries per volume; the rate is stable well below this

WORD = re.compile(r"[a-z]+")


def the_rate(texts: list[str]) -> tuple[float, int]:
    """Fraction of word tokens that are the English definite article."""
    the = total = 0
    for t in texts:
        for w in WORD.findall(t.lower()):
            total += 1
            if w == "the":
                the += 1
    return (the / total if total else 0.0), total


def classify(rate: float) -> str:
    if rate >= ENGLISH_AT:
        return "english"
    if rate < LATIN_BELOW:
        return "latin"
    return "mixed"


def measure(db_path: str, sample: int = SAMPLE) -> list[dict]:
    con = connect(db_path, readonly=True)
    vols = con.execute(
        "SELECT id, volume_code, title, entry_count FROM volumes ORDER BY volume_code"
    ).fetchall()
    out = []
    for vid, code, title, n_entries in vols:
        # Spread the sample across the volume: an inventory or index section at
        # the front is not representative of the body.
        texts = [r[0] for r in con.execute(
            "SELECT entry_text FROM entries WHERE volume_id = ? "
            "ORDER BY id LIMIT ? ", (vid, sample * 4))][::4][:sample]
        rate, tokens = the_rate(texts)
        out.append({
            "volume_code": code,
            "title": title or "",
            "entry_count": n_entries or 0,
            "sampled_entries": len(texts),
            "sampled_tokens": tokens,
            "the_rate": round(rate, 5),
            "language": classify(rate) if tokens >= 500 else "unknown",
        })
    con.close()
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="volume_language", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    # REQUIRED, and deliberately so. web/tests/test_no_new_pass_defaults_to_
    # production.py is a ratchet over the nineteen passes that resolve their
    # database to the served corpus, and its docstring says what to do when a
    # twentieth appears: "ask whether that one needs a default at all". This
    # one does not. The nightly passes --db explicitly, and a human running it
    # by hand should say which corpus they mean. `etl/taxonomy.py` came off
    # that list the same way, after a bare invocation rebuilt the live
    # taxonomy from 6,115 nodes to 131.
    ap.add_argument("--db", required=True,
                    help="corpus to measure (opened read-only)")
    ap.add_argument("--out", default="data/aalt/volume_language.csv")
    ap.add_argument("--sample", type=int, default=SAMPLE)
    args = ap.parse_args(argv)

    rows = measure(args.db, args.sample)
    if not rows:
        print("no volumes found", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        # lineterminator: csv defaults to \r\n on every platform, and the
        # nightly job greps this file. A trailing \r makes `$NF=="latin"` false
        # while still PRINTING as "latin", because the CR only moves the cursor.
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    tally: dict[str, int] = {}
    for r in rows:
        tally[r["language"]] = tally.get(r["language"], 0) + 1
    print(f"{len(rows)} volumes -> {args.out}")
    for lang in ("english", "latin", "mixed", "unknown"):
        if lang in tally:
            print(f"  {lang:8s} {tally[lang]:4d}")
    for r in sorted(rows, key=lambda r: r["the_rate"]):
        if r["language"] in ("mixed", "unknown"):
            print(f"  REVIEW {r['volume_code']}  the_rate={r['the_rate']}"
                  f"  tokens={r['sampled_tokens']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
