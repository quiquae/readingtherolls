#!/usr/bin/env python3
"""Which words standing where a forename should are not names at all.

WHY THIS EXISTS

`etl.people.is_unidentified_name` tests the SHAPE of a name -- a bare
forename, a bare surname, a dangling particle, a title word in the forename
slot. It has nothing to say about whether the words are a name at all, and
the register has carried the consequence since 23 September: **"Writing of
Johan" is the 3rd most-connected PERSON on the site**, 35 relatives off 37
entries, with "Writing of Thoms" 20th. "writing of John" is a clause -- the
deed of John -- read as a man called Writing.

On the served corpus 32 records are named "Writing of <someone>", holding
268 entries, and every one of them passes every guard the site has.

THE MEASURE THAT DOES NOT WORK

The obvious test is the project's own forename vocabulary: surname is a
known forename, first word is not. Measured, that condemns 520 records and
most are real people -- `Maurice fitz Thomas` (Earl of Desmond, 38 entries),
`Margaret John` and `Joan William` (ordinary patronymics), `Edward de Seint`
(a truncated PLACE). The cause is that `forename_forms.csv` confirms only
320 words and marks 4,968 `too-rare-to-say`, so "not in the list" means
"unknown". Joan, Margaret, Roger and Eleanor are all outside it.

THE MEASURE THAT DOES

**How the corpus itself writes the word.** These calendars capitalise a
personal name wherever it stands; a common noun in a clause is lower case.
So for each candidate, count its occurrences in `entries.entry_text` and
take the share written lower case, ignoring the first character of an entry
(capitalised by position, which says nothing).

Measured over a 1-in-17 stride, 34,380 entries, on the 26 words used by
three or more records of this shape:

    heir        0.9122        walter, stephen, roger, reginald,
    pourparty   0.7719        petronilla, margery, margaret, luke,
    writing     0.6138        joan, james, gerard, eustace, ernald,
                              emma, elizabeth, eleanor, edward,
                              david, bernard, bartholomew,
                              avelina, andrew, agnes -- ALL 0.0000

Twenty-three of twenty-six score EXACTLY zero: not one lower-case
occurrence in twenty-one thousand sightings. The gap runs 0.0000 to 0.6138
with nothing in it, so no threshold has to be argued over, the same way the
rate of "the" separated Latin volumes from English ones.

Three answers, not two. A word seen fewer than MIN_SEEN times is
`too-rare-to-say`, because a verdict off four sightings is not evidence --
the same word `etl.forenameforms` already uses for the same reason.

    python3 scripts/act_words.py --db data/rolls_current.db

Writes data/aalt/act_words.csv. READ-ONLY on the corpus: what is done with
the answer is etl.people's business, not this script's.
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)          # run as `python3 scripts/act_words.py`

from etl.db import connect        # noqa: E402
from etl.io import atomic_write   # noqa: E402

OUT = os.path.join(ROOT, "data", "aalt", "act_words.csv")

#: A word must be seen this many times before the sample is allowed a verdict.
MIN_SEEN = 20
#: Above this share of lower-case sightings the word is not a name. Anywhere
#: in (0.0, 0.61) gives the same answer on the measured corpus; 0.05 is far
#: from both populations and leaves room for the odd OCR mis-case.
LOWER_SHARE = 0.05

ACT_WORD = "not-a-forename"
A_FORENAME = "forename"
TOO_RARE = "too-rare-to-say"

# NO `status`/`decided_by`. Those columns mark a file the curate console
# can dispose of, and nothing reads them here: the disposal point for this
# measurement is `etl.relations.ACT_WORDS`, frozen in code because
# is_unidentified_name runs over every person in the corpus, with
# test_a_clause_is_not_a_person asserting the two still agree. Carrying a
# status column nothing honours is how a file comes to look reviewed when
# it is not. `data/aalt/volume_language.csv`, the closest sibling, has none
# for the same reason.
COLS = ["word", "verdict", "lower", "capitalised", "seen", "lower_share",
        "records", "entries", "note"]


def candidates(conn, forenames: set[str]) -> dict[str, tuple[int, int]]:
    """word -> (records, entries), for first words standing in front of a
    surname that is itself a known personal name. That is the "X of Y"
    shape; a word that never appears there is not this fault."""
    out: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    for r in conn.execute("SELECT forename, surname, n_entries FROM persons"
                          " WHERE forename <> '' AND surname <> ''"):
        f = (r["forename"] or "").strip()
        s = (r["surname"] or "").strip().lower()
        if s in forenames and f.lower() not in forenames:
            out[f][0] += 1
            out[f][1] += r["n_entries"] or 0
    return {w: (n, e) for w, (n, e) in out.items()}


def case_counts(conn, words: list[str], stride: int = 17
                ) -> tuple[collections.Counter, collections.Counter, int]:
    """Lower-case and capitalised sightings of each word in the readings.

    A stride and not a LIKE per word: 26 words is 52 full scans of 584,660
    rows, and one pass answers all of them. The stride is over `id`, so the
    sample is spread across every volume rather than taken from the front.
    """
    if not words:
        return collections.Counter(), collections.Counter(), 0
    pat = re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b",
                     re.I)
    lower, upper = collections.Counter(), collections.Counter()
    n = 0
    for (txt,) in conn.execute(
            "SELECT entry_text FROM entries WHERE entry_text IS NOT NULL"
            f" AND (id % {int(stride)}) = 0"):
        n += 1
        for m in pat.finditer(txt):
            # the first character of a reading is capitalised by POSITION,
            # so it is evidence about neither
            if m.start() == 0:
                continue
            w = m.group(1)
            (upper if w[0].isupper() else lower)[w.lower()] += 1
    return lower, upper, n


def verdict(lower: int, upper: int) -> str:
    seen = lower + upper
    if seen < MIN_SEEN:
        return TOO_RARE
    return ACT_WORD if (lower / seen) >= LOWER_SHARE else A_FORENAME


def measure(db_path: str, stride: int = 17, min_records: int = 3) -> list[dict]:
    conn = connect(db_path, readonly=True)
    try:
        known = _known_forenames()
        cand = candidates(conn, known)
        words = sorted(w for w, (n, _) in cand.items() if n >= min_records)
        lower, upper, sampled = case_counts(conn, words, stride)
    finally:
        conn.close()
    rows = []
    for w in words:
        lo, up = lower[w.lower()], upper[w.lower()]
        seen = lo + up
        rows.append({
            "word": w.lower(), "verdict": verdict(lo, up),
            "lower": lo, "capitalised": up, "seen": seen,
            "lower_share": f"{(lo / seen):.4f}" if seen else "",
            "records": cand[w][0], "entries": cand[w][1],
            "note": f"sampled {sampled} entries, 1 in {stride}",
        })
    rows.sort(key=lambda r: (-float(r["lower_share"] or 0), r["word"]))
    return rows


def _known_forenames() -> set[str]:
    path = os.path.join(ROOT, "data", "aalt", "forename_forms.csv")
    out: set[str] = set()
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("variant_kind") == "forename":
                out.add((r["variant"] or "").strip().lower())
                if r.get("canonical"):
                    out.add(r["canonical"].strip().lower())
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="act_words",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True, help="the corpus to read")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--stride", type=int, default=17)
    a = ap.parse_args(argv)
    rows = measure(a.db, a.stride)
    buf = ["﻿"[:0] + ",".join(COLS)]
    import io
    sio = io.StringIO()
    w = csv.DictWriter(sio, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows)
    atomic_write(a.out, sio.getvalue())
    for r in rows:
        print(f"  {r['verdict']:<16} {r['word']:<14} share {r['lower_share']}"
              f"  ({r['records']} records, {r['entries']} entries)",
              file=sys.stderr)
    print(f"{len(rows)} words -> {os.path.relpath(a.out, ROOT)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
