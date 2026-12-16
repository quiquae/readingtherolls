"""Places that are really just words: /place/like, /place/sheriff, /place/abbot.

The place column is a narrow margin beside the entry, and a scan that reads
the two together brings words out of the entry into it. etl.placewords already
proved this for the extra word in a TWO-word place -- "John Westminster",
"Rose Castle" -- and named the right question: not what a word is, but what it
does in the corpus.

This asks the same question of the one-word places, which that pass does not
reach. `locations` holds rows named Like, Same, Sheriff, Abbot, Bishop and
Prior, each with a live page at /place/<word>, because a common noun standing
in the margin was read as the name of somewhere.

THE TEST IS CASE, measured in the corpus rather than assumed. The printed
calendars are typeset, so a real toponym is capitalised nearly every time it
is written, and a common noun is not:

    sheriff     37 capitalised     58,904 lowercase   -> a word
    westminster 147,869            12                 -> a place

Sentence-initial words are skipped, because there the capital says only that a
sentence began.

    python3 scripts/place_word_audit.py            # write the review CSV

READ THE SHARE, NOT THE LIST. Near the 0.5 boundary sit real places whose
names are also common words -- Rising (Castle Rising), Harrow, Ford, Croft,
Hay -- and they are kept in the file rather than cut, because a threshold that
hides its own edge cases is worse than one that shows them. Above about 0.9
the verdict is not in doubt: Diocese is written in lower case 54,479 times
against 81 capitalised.

Three rows are a different fault and worth separating: Estminster (386
lowercase, 0 capitalised), Stminster (165, 0) and Ottingham (19, 0) are
Westminster and Nottingham with the first letter lost off the scan, not words
at all.

FLAGS, DOES NOT FIX. `locations` is built by the ETL and the owner's standing
rule is that the ETL is out of scope here; the verdict column stays
'proposed', for etl.placewords or a human to act on.
"""
from __future__ import annotations

import csv
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB = REPO / "data" / "rolls_public_demo.db"
OUT = REPO / "data" / "aalt" / "place_word_review.csv"

TOKEN = re.compile(r"[A-Za-z][A-Za-z']*")
SENT_START = re.compile(r"[.!?:;]\s*$")


def main() -> int:
    db = sys.argv[1] if len(sys.argv) > 1 else str(DB)
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)

    single = {}
    for lid, name, slug, n, lat in conn.execute(
            "SELECT id, canonical_name, slug, entry_count, latitude FROM locations"):
        toks = TOKEN.findall(name or "")
        if len(toks) == 1:
            single[toks[0].lower()] = (lid, name, slug, n or 0, lat)
    print(f"{len(single):,} one-word places to weigh", flush=True)

    upper = Counter()
    lower = Counter()
    seen = 0
    for (text,) in conn.execute(
            "SELECT entry_text FROM entries WHERE entry_text IS NOT NULL"):
        seen += 1
        prev_end = 0
        for m in TOKEN.finditer(text):
            w = m.group(0)
            key = w.lower()
            if key not in single:
                prev_end = m.end()
                continue
            if w[:1].isupper():
                # a capital after a full stop says only that a sentence began
                if not SENT_START.search(text[prev_end:m.start()]):
                    upper[key] += 1
            else:
                lower[key] += 1
            prev_end = m.end()
    print(f"weighed against {seen:,} entries", flush=True)

    rows = []
    for key, (lid, name, slug, n, lat) in single.items():
        u, lo = upper[key], lower[key]
        if u + lo < 5:
            continue                       # too rare to judge
        share = lo / (u + lo)
        if share >= 0.5:                   # written lowercase as often as not
            rows.append({
                "slug": slug, "canonical_name": name, "entry_count": n,
                "capitalised": u, "lowercase": lo,
                "lowercase_share": f"{share:.3f}",
                "geocoded": "no" if lat is None else "yes",
                "verdict": "probably-a-word-not-a-place",
                "status": "proposed", "decided_by": "scripts.place_word_audit",
                "note": f"/place/{slug} is live; the corpus writes this word in "
                        f"lower case {lo:,} times against {u:,} capitalised",
            })
    rows.sort(key=lambda r: -int(r["entry_count"]))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else
                           ["slug", "canonical_name", "entry_count"])
        w.writeheader()
        w.writerows(rows)

    held = sum(int(r["entry_count"]) for r in rows)
    print(f"\n{len(rows):,} one-word places read as words, holding "
          f"{held:,} entries between them")
    print(f"wrote {OUT}\n")
    sure = [r for r in rows if float(r["lowercase_share"]) >= 0.9]
    print(f"of those, {len(sure)} are past 0.9 and not in doubt; the rest need "
          f"an eye, because Rising, Harrow, Ford and Hay are real places\n")
    print(f"{'place':<22}{'entries':>9}{'CAP':>8}{'lower':>9}  share")
    for r in rows[:25]:
        print(f"{r['canonical_name']:<22}{int(r['entry_count']):>9,}"
              f"{int(r['capitalised']):>8,}{int(r['lowercase']):>9,}"
              f"  {r['lowercase_share']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
