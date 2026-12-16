#!/usr/bin/env python3
"""Is the marginal place of enrolment still marked where it was spliced in?

WHY THIS EXISTS

The Internet Archive OCR reads a calendar page in reading order, so the
marginal place of issue printed beside the record arrives inside it:

    Order to take the Westminster. fealty of Thomas son of John de Hynton

`etl.pagefurniture` finds those and records each as a span in
`entry_furniture`; `web.reading` folds them away on the entry page and in
every list. Nothing is ever cut -- on 2026-09-23 a pass rewrote 12,681
readings in place and putting them back cost a day -- so the repair is an
ANNOTATION, and an annotation is only as good as the offsets it holds.

WHAT WENT WRONG, WHICH IS WHY THERE IS A CHECK AND NOT JUST A COUNT. The
re-OCR fold landed on 2026-09-28 and rewrote 779 readings. Measured
afterwards, on the served corpus:

    three margin annotations no longer pointed at their own words
        papal-...offigoog-01381  [57:64] 'Avignon' now reads 'eanonry'
        papal-...offigoog-03614  [52:59] 'Avignon' now reads 'envoys '
        papal-...offigoog-04180  [58:65] 'Avignon' now reads 'bot of '
    six splices in the new text had no annotation at all

and nothing in the repository said so. `etl.verify` asks whether
`entry_furniture` has rows in proportion to `entries`; it does not ask
whether one of them still points at the words it names. The only thing that
kept the site from greying out the word "canonry" in the middle of a reading
was `mark_furniture`'s own offset check, which silently drops a span it
cannot verify -- correct behaviour for a view, and invisible everywhere else.
That is decision 6 exactly: a stale derived layer looks like a filter with
no matches.

THE THREE STATES, AND WHY THEY ARE NOT ONE NUMBER

    holds     the span is still exactly its own words
    vanished  the words are nowhere in the reading any more
    moved     the same words are in the reading, at a different offset

A VANISHED span is the record of a defect that has been REPAIRED: the new
reading of those three papal entries simply has no spliced Avignon in it.
A good re-OCR run makes more of them, so holding that at zero would report
good work as a regression. A MOVED span is the opposite: the splice is still
in the reading, the annotation has slipped off it, and the corpus believes
the reading is marked when no reader will see it marked. Its ceiling is zero.

MEASURED 2026-09-28 on the served corpus (584,660 entries, post-fold):

    spliced places found            5,116 over 5,048 entries, 240 names
    carrying a proposal             5,110   (99.88%)
    not proposed                        6   (all in readings the fold rewrote)
    annotations that no longer hold     3   vanished, 0 moved

THIS REPORTS AND CHECKS. It changes nothing. The repair for an uncovered
splice is one command, printed at the foot of the report.

    python3 scripts/the_margin_note_is_still_marked.py
    python3 scripts/the_margin_note_is_still_marked.py --db path/to.db --worst 20
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl.pagefurniture import place_pattern        # noqa: E402

OK, FAIL, INCONCLUSIVE = 0, 1, 3

# Where it stood when this was written, with room to breathe -- the same
# convention as scripts/dates_fit_their_volume.py.
FLOOR = 99.0          # per cent of found splices that must carry a proposal
MOVED_CEILING = 0     # an annotation that has slipped marks nothing
VANISHED_CEILING = 1.0    # per cent of all spans; stood at 0.02%

# Below this the measurement is not a measurement. Both numbers are read off
# tables that have changed shape in this project before: an empty `locations`
# makes place_pattern return None and the rule then finds nothing at all,
# which without this branch would print a clean bill of health.
_MIN_ENTRIES = 1_000
_MIN_NAMES = 50


def classify(text: str, start: int, end: int, span_text: str) -> str:
    """One span against the reading it annotates: holds, moved or vanished.

    The same offset test `web.reading.mark_furniture` applies before it will
    mark anything, so this reports exactly what the reader gets. The length
    trap is real and is why the text is compared and not the length: the
    fold left 'Avignon' at [57:64] pointing at 'eanonry', seven characters
    for seven.
    """
    if text and 0 <= start < end <= len(text) and text[start:end] == span_text:
        return "holds"
    return "moved" if span_text and span_text in (text or "") else "vanished"


# A CHEAP SIEVE IN FRONT OF AN EXPENSIVE PATTERN. `place_pattern` is an
# alternation over every single-word name in the gazetteer -- 2,165 of them
# on the served corpus -- and running it over 584,660 readings takes minutes.
# This shape is strictly wider than that pattern (a place is at least four
# characters and has no whitespace in it, and the real pattern only ever
# removes matches with its lookarounds), so an entry it does not match
# cannot contain a splice, and the ones it does match are then put to the
# authoritative pattern itself. The rule stays in one place; only the
# entries that reach it change.
_SIEVE = re.compile(
    r"\b(?:the|his|her|their|\d{1,3}(?:th|st|nd|rd))\s+\S{4,}[.,]\s+[a-z]")


def survey(conn: sqlite3.Connection) -> dict:
    """Count the splices, the annotations, and where the two disagree."""
    conn.row_factory = sqlite3.Row
    pat = place_pattern(
        p[0] for p in conn.execute("SELECT canonical_name FROM locations"))

    # THE SAME FILTER `web.reading` USES, and for the same reason: a span a
    # curator vetoed is not marked on any page, so counting it as covering
    # a splice would report as folded a word the reader can plainly see.
    # `furniture_index` and `/entry` both read status IN ('proposed',
    # 'confirmed'); this check must agree with them or it is measuring
    # something no reader gets.
    proposed: dict[str, set] = {}
    spans: dict[str, list] = {}
    for r in conn.execute(
            "SELECT entry_slug, span_start, span_end, span_text"
            "  FROM entry_furniture WHERE kind='margin'"
            "   AND status IN ('proposed','confirmed')"):
        proposed.setdefault(r["entry_slug"], set()).add(
            (r["span_start"], r["span_end"]))
        spans.setdefault(r["entry_slug"], []).append(
            (r["span_start"], r["span_end"], r["span_text"]))

    got = {"entries": 0, "spans": sum(len(v) for v in spans.values()),
           "splices": 0, "spliced_entries": 0, "covered": 0, "uncovered": 0,
           "holds": 0, "moved": 0, "vanished": 0,
           "uncovered_rows": [], "stale_rows": [], "names": 0}
    names: set = set()

    for r in conn.execute("SELECT slug, entry_text FROM entries"
                          " WHERE entry_text IS NOT NULL"):
        got["entries"] += 1
        slug, text = r["slug"], r["entry_text"]

        for a, b, txt in spans.get(slug, ()):
            got[classify(text, a, b, txt)] += 1
            if classify(text, a, b, txt) != "holds":
                got["stale_rows"].append(
                    (slug, a, b, txt, classify(text, a, b, txt),
                     (text or "")[a:b] if 0 <= a < b <= len(text or "") else ""))

        if pat is None or not _SIEVE.search(text):
            continue
        here = proposed.get(slug, ())
        found = False
        for m in pat.finditer(text):
            got["splices"] += 1
            found = True
            names.add(m.group("place"))
            if (m.start("place"), m.end("place")) in here:
                got["covered"] += 1
            else:
                got["uncovered"] += 1
                got["uncovered_rows"].append(
                    (slug, m.group("place"),
                     " ".join(text[max(0, m.start() - 45):
                                   m.end() + 45].split())))
        got["spliced_entries"] += found

    # A span can belong to an entry the survey never read (a slug that is no
    # longer in `entries` at all), so account for those rather than letting
    # them go missing between the total and the three states.
    got["orphans"] = got["spans"] - got["holds"] - got["moved"] - got["vanished"]
    got["names"] = len(names)
    return got


def verdict(got: dict) -> int:
    """OK, FAIL or INCONCLUSIVE, on the three thresholds above."""
    if got["entries"] < _MIN_ENTRIES or got["names"] < _MIN_NAMES:
        return INCONCLUSIVE
    if got["splices"] and 100.0 * got["covered"] / got["splices"] < FLOOR:
        return FAIL
    if got["moved"] > MOVED_CEILING:
        return FAIL
    if got["spans"] and 100.0 * got["vanished"] / got["spans"] > VANISHED_CEILING:
        return FAIL
    return OK


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", default=os.path.join(ROOT, "data",
                                                 "rolls_public_demo.db"))
    ap.add_argument("--worst", type=int, default=10,
                    help="how many uncovered splices and stale spans to name")
    args = ap.parse_args(argv)

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    got = survey(conn)

    cover = (100.0 * got["covered"] / got["splices"]) if got["splices"] else 0.0
    print(f"\n  entries read                      : {got['entries']:>9,}")
    print(f"  the rule finds a spliced place in : {got['spliced_entries']:>9,}"
          f"   ({got['splices']:,} occurrences, {got['names']} names)")
    print(f"    carrying a proposal             : {got['covered']:>9,}"
          f"   ({cover:.2f}%)")
    print(f"    NOT proposed                    : {got['uncovered']:>9,}")
    print(f"  margin annotations in the corpus  : {got['spans']:>9,}")
    print(f"    still pointing at their own words:{got['holds']:>9,}")
    print(f"    words gone from the reading      :{got['vanished']:>9,}"
          "   (a re-OCR repaired the splice)")
    print(f"    words moved under the annotation :{got['moved']:>9,}"
          "   (the splice is unmarked)")
    if got["orphans"]:
        print(f"    on a slug not in `entries`       :{got['orphans']:>9,}")

    if got["uncovered_rows"]:
        print(f"\n  splices with no annotation"
              f" ({min(args.worst, len(got['uncovered_rows']))}"
              f" of {len(got['uncovered_rows'])}):")
        for slug, place, ctx in got["uncovered_rows"][:args.worst]:
            print(f"    {place:<14} {slug}")
            print(f"       …{ctx[:120]}…")
    if got["stale_rows"]:
        print(f"\n  annotations that no longer hold"
              f" ({min(args.worst, len(got['stale_rows']))}"
              f" of {len(got['stale_rows'])}):")
        for slug, a, b, txt, how, now in got["stale_rows"][:args.worst]:
            print(f"    {how:<9} {txt!r} [{a}:{b}] now reads {now!r}"
                  f"   {slug}")

    v = verdict(got)
    if v == INCONCLUSIVE:
        print(f"\n  INCONCLUSIVE: {got['entries']:,} readings and"
              f" {got['names']} place names were comparable at all.")
        print("  Either this is a fixture or `locations` has stopped"
              " supplying a gazetteer; this is not a pass.")
        return INCONCLUSIVE
    if v == FAIL:
        print(f"\n  FAIL. Floor on coverage {FLOOR:.1f}% (at {cover:.2f}%),"
              f" ceiling on moved {MOVED_CEILING}"
              f" (at {got['moved']}), ceiling on vanished"
              f" {VANISHED_CEILING:.1f}% of spans"
              f" (at {100.0 * got['vanished'] / max(1, got['spans']):.2f}%).")
        print("  To annotate the splices that have none:")
        print(f"    python3 -m etl.pagefurniture --db {args.db} --propose")
        print("  It only ever inserts a proposal. It never edits a reading.")
        return FAIL
    print(f"\n  within the floor of {FLOOR:.1f}% coverage,"
          f" {MOVED_CEILING} moved and {VANISHED_CEILING:.1f}% vanished.")
    return OK


if __name__ == "__main__":
    raise SystemExit(main())
