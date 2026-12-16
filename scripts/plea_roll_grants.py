#!/usr/bin/env python3
"""Old grants in the plea rolls: five searches of rotulus, counted and kept privately.

WHY THIS EXISTS

The owner, 18 November 2026, of the old grants: "any other data? big", then
"yes". The plea rolls are where a grant was tested: a charter produced in
court, a claim at quo warranto, a charter said lost or burnt, the Chancery
rolls asked for. Glyph Machina v2's transcription of AALT's photographs is
indexed by rotulus ($ROTULUS), and its terms do not yet
allow anything derived from it to be published, so this writes only to the
private folder beside the private pages:

    $ROLLS_NOTES_DIR/plea_roll_trends.json   each search's count by 25 years, per 10,000 entries
    $ROLLS_NOTES_DIR/plea_roll_hits.csv      every entry two of the searches find (lost; the Chancery rolls)

The searches are searches, not classifiers: their windows are the ones read
in docs/OLD_GRANTS_2026-11-17.md, and what they find is read in part there.

    python3 scripts/plea_roll_grants.py
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys

ROTULUS = os.environ.get("ROTULUS", "data/plea-rolls/rotulus")
PRIVATE = os.environ.get("ROLLS_NOTES_DIR", "data/notes")
TRENDS = os.path.join(PRIVATE, "plea_roll_trends.json")
HITS = os.path.join(PRIVATE, "plea_roll_hits.csv")
SEARCHES = (
    ("produced", "A charter produced", "profert cartam|mode=near|near=8|yto=1549", False),
    ("kings", "The king's charter or letters produced",
     "profert/protulit cartam/cartas/litteras regis/regum/progenitorum|mode=near|near=10|yto=1549", False),
    ("quo", "Quo warranto", '"quo waranto"/"quo warranto"|yto=1549', False),
    ("lost", "A charter or letters lost, burnt or stolen",
     "cartam/cartas/carta/litteras/littere amiss*/perdit*/deperdit*/combust*/furat*|mode=near|near=6|yto=1549", True),
    ("chancery", "The Chancery rolls named", "rotulos/rotulis/rotulus cancellarie|mode=near|near=3|yto=1549", True),
)
SERIES = re.compile(r"TNA, ([A-Z]+ \d+)/")


def snippet(text: str, word: str, around: int = 220) -> str:
    i = text.lower().find(word.lower()) if word else -1
    return text[max(0, i - around):i + around] if i >= 0 else text[:2 * around]


def main() -> None:
    if not os.path.isdir(os.path.join(ROTULUS, "rotulus")):
        raise SystemExit(f"no rotulus at {ROTULUS} (set ROTULUS); nothing written")
    sys.path.insert(0, ROTULUS)
    from rotulus.cli import _open
    from rotulus.query import parse, run
    from rotulus.trend import trend

    con, _ = _open("gm-v2")
    os.makedirs(PRIVATE, exist_ok=True)
    trends, rows = {}, []
    for key, label, term, keep in SEARCHES:
        q = parse(term)
        found, undated = trend(con, q, step=25)
        trends[key] = {"label": label, "search": term, "undated": undated,
                       "periods": [{k: r[k] for k in ("period", "found", "entries", "per10k")} for r in found]}
        print(f"{label}: {sum(r['found'] for r in found):,} found, {undated:,} undated")
        if keep:
            hits, _ = run(q, con)
            for h in hits:
                if h.twin_of:
                    continue
                text = " ".join(t for _, t in h.lines)
                m = SERIES.search(h.citation)
                rows.append({"search": key, "series": m.group(1) if m else "", "year": h.year or "",
                             "dated": h.dated, "citation": h.citation, "aalt": h.links.get("aalt", ""),
                             "words": "; ".join(f"{w} {r}" for w, r, _, _ in h.matched),
                             "snippet": snippet(text, next((r for _, r, _, _ in h.matched), ""))})
    with open(TRENDS + ".part", "w", encoding="utf-8") as fh:
        json.dump(trends, fh, indent=1)
    os.replace(TRENDS + ".part", TRENDS)
    with open(HITS + ".part", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    os.replace(HITS + ".part", HITS)
    print(f"{len(rows):,} entries kept in {HITS}")


if __name__ == "__main__":
    main()
