"""Does a dated entry fall inside the years its own printed volume covers?

The date parser has no way to check itself. A regnal year read from a
damaged line becomes a date like any other, and nothing downstream knows the
difference -- which is how /year/1305 came to offer "Aug. 38" as a link.

The printed volume supplies evidence the parser did not produce. "Calendar
of the Patent Rolls, Edward III, 1364-1367" covers 1364 to 1367 because the
editors bound it that way, so an entry in it dated 1331 is either a misread
year, a page bound into the wrong volume, or an entry assigned to the wrong
volume in ingest. All three are worth knowing and none of them is visible
from inside the parser.

THIS CHECK USED TO ASK A VOLUME ABOUT ITSELF, and passed. It read the year
pair out of `volumes.title`, and for 168 of the corpus's 183 volumes that
pair IS MIN/MAX over that volume's own non-uncertain entry years -- written
there by `etl.aalt.ingest._apply_title_rule`. Against a span derived from
the entries, the only entry that can fall outside is one the corpus already
marks `uncertain`: measured 2026-09-29, 19 of 19 in the 172 volumes whose
title still matched the rule, no exceptions. So the headline read "619 of
545,523, 0.11%, within the ceiling of 0.20%" while only 46,237 of those
entries sat in a volume with evidence of its own. The numerator was real and
the denominator was not, and the pass was arithmetic.

MEASURED, NOT ASSUMED, on the corpus of 2026-09-29. Against the spans
`etl.aalt.discover` read off the page PDFs' own metadata -- the only years in
this corpus that did not come from the entries they judge -- it was **474 of
46,237 dated entries, 1.03%, in 7 of the 15 volumes that have such a span**.
Same 474 entries as before; a denominator that can answer the question.

IT IS NOW 97 of 46,237, 0.21%, in 5 of 15, and 377 of the 474 were one fault.
`etl.headrefusal` applied the refusal `etl.aalt.parse_calendar` already makes
-- a running head whose own printed calendar year contradicts the regnal
number read off the same head is not evidence -- to the 789 entries that
already existed under such a head, rather than re-parsing the volumes, which
would have deleted 706 citable readings of `patent/ia_iowa_r2v2` alone. The
ceiling came down with the figure. That is the whole discipline of the
ceiling: it must not quietly grow, and leaving it at 1.10% over a corpus at
0.21% would let all 377 come back without a word.

The other 168 volumes are reported separately and not scored, because there
is nothing to score them against. What IS scored there is the one thing the
tautology can still prove: an entry outside a DERIVED span must be
`uncertain`, since the span is MIN/MAX over exactly the entries that are not.
Any other confidence means the stored title has gone stale behind a date
repair -- which is how 126 papal entries at 1198 came to be reported as a
date fault when the fault was four titles still saying 1199
(`etl.verify.check_a_volume_advertises_the_span_it_holds`).

THE FLOOR IS NOT ZERO, and one measured reason why. A printed span is a pair
of CALENDAR years and a volume is organised by REGNAL ones, and the two do
not end on the same day: 48 Edward III runs to 24 January 1375, so the four
entries of `patent/ia_iowa_e3v15` dated 6-20 January 1375 fall outside a
volume printed "1370-1374" and every one of them is right. Do not go looking
for a fault in them (docs/review/2026-09-29-the-head-that-disagrees-with-
itself.md).

WHAT THE 474 TURNED OUT TO BE, read 2026-09-29: 391 of them sit under a
running head whose own printed calendar year refutes the regnal number read
off the same head -- "36 EDWARD HI.- PARTI. 1361." is 35 Edward III, not 36
-- and 49 more are the tail of those runs. The page prints the answer beside
the misreading, and `etl.aalt.parse_calendar` was indexing the regnal number
and discarding the year. `scripts/the_head_disagrees_with_itself.py` counts
them; the parser now refuses such a head, which needs a re-parse to reach
the corpus, so the 391 are still here.

THIS REPORTS. It does not repair anything: the volume's printed years are
better evidence than a parsed year but they are not proof about any single
entry, and a reading in this corpus is never edited on an inference.

    python3 scripts/dates_fit_their_volume.py --db data/rolls_public_demo.db
    python3 scripts/dates_fit_their_volume.py --worst 20
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Where it stands after etl.regnalturnover, with room to breathe and no more.
# 0.15% measured -- 70 of 46,237, down from 97 when this ceiling was 0.30%,
# and the 27 that went are exactly the "moves INSIDE the printed years" count
# etl.regnalturnover's own report predicted from a different walk. The ceiling
# is lowered with the figure every time, because the failure it guards against
# is the opposite one: at 1.10%, where this sat between the denominator repair
# and the head refusal, every one of the 377 entries that refusal moved could
# return and this script would still print "within the ceiling".
CEILING = 0.20          # per cent of the dated entries it can actually judge

_TITLE_YEARS = re.compile(r"\((\d{4})\D+(\d{4})\)")


def _counts(conn, vol_id: int, lo: int, hi: int) -> tuple:
    """(dated entries, outside the span, outside and not flagged uncertain)."""
    return conn.execute(
        "SELECT COUNT(*),"
        " SUM(year < ? OR year > ?),"
        " SUM((year < ? OR year > ?)"
        "     AND COALESCE(date_confidence, '') <> 'uncertain')"
        " FROM entries WHERE volume_id = ? AND year IS NOT NULL",
        (lo, hi, lo, hi, vol_id)).fetchone()


def survey(conn: sqlite3.Connection) -> dict:
    """Two populations, kept apart, because only one of them is evidence.

    `printed` is the volumes whose span was read off the book. `derived` is
    every other volume, whose span is MIN/MAX of its own entries -- carried
    so the report can say how much of the corpus it could NOT judge, and so
    the stale-title signal below has somewhere to live."""
    from etl.printed_spans import spans_by_volume_code
    conn.row_factory = sqlite3.Row
    vols = list(conn.execute("SELECT id, volume_code, title FROM volumes"))
    printed_span = spans_by_volume_code([v["volume_code"] for v in vols])
    out = {k: {"volumes": 0, "total": 0, "outside": 0, "not_uncertain": 0,
               "rows": []} for k in ("printed", "derived")}
    out["no_span_at_all"] = 0
    for v in vols:
        want = printed_span.get(v["volume_code"])
        if want:
            lo, hi, bucket, why = want[0], want[1], out["printed"], "book"
        else:
            m = _TITLE_YEARS.search(v["title"] or "")
            if not m:
                out["no_span_at_all"] += 1
                continue
            lo, hi, bucket, why = (int(m.group(1)), int(m.group(2)),
                                   out["derived"], "its own entries")
        n, bad, hard = _counts(conn, v["id"], lo, hi)
        if not n:
            continue
        bucket["volumes"] += 1
        bucket["total"] += n
        bucket["outside"] += bad or 0
        bucket["not_uncertain"] += hard or 0
        if bad:
            bucket["rows"].append({"title": v["title"] or v["volume_code"],
                                   "code": v["volume_code"], "n": n,
                                   "bad": bad, "hard": hard or 0,
                                   "share": bad / n, "lo": lo, "hi": hi,
                                   "why": why})
    for k in ("printed", "derived"):
        out[k]["rows"].sort(key=lambda r: -r["share"])
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", default=os.path.join(ROOT, "data",
                                                 "rolls_public_demo.db"))
    ap.add_argument("--worst", type=int, default=10)
    args = ap.parse_args(argv)

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    got = survey(conn)
    printed, derived = got["printed"], got["derived"]

    # A CHECK THAT TESTED NOTHING MUST NOT REPORT A PASS. The span this reads
    # comes from a CSV of page-PDF metadata keyed on a volume-code convention
    # (`etl.printed_spans.spans_by_volume_code`); either side can move, and
    # when it does every volume silently falls through to the unjudgeable
    # pile.
    if printed["volumes"] < 5 or printed["total"] < 1000:
        print(f"  INCONCLUSIVE: only {printed['volumes']} volumes and"
              f" {printed['total']:,} dated entries had a span read off the"
              f" book at all.")
        print("  Either the corpus is a fixture or"
              " data/aalt/wayback_candidates.csv no longer maps onto these"
              " volume codes; this is not a pass.")
        return 3

    share = 100.0 * printed["outside"] / printed["total"]
    print(f"\n  JUDGED against the years the printed book states"
          f" ({printed['volumes']} volumes of"
          f" {printed['volumes'] + derived['volumes'] + got['no_span_at_all']}):")
    print(f"    dated entries outside their volume's printed years:"
          f" {printed['outside']:,} of {printed['total']:,}"
          f"  ({share:.2f}%)")
    print(f"    volumes with any: {len(printed['rows'])} of"
          f" {printed['volumes']}\n")
    for r in printed["rows"][:args.worst]:
        print(f"    {100*r['share']:5.1f}%  {r['bad']:>6,} of {r['n']:>7,}"
              f"   {r['lo']}-{r['hi']}  {r['title'][:46]}")

    print(f"\n  NOT JUDGED: {derived['volumes']} volumes whose stated years"
          f" are MIN/MAX of their own entries,")
    print(f"    holding {derived['total']:,} dated entries. A volume compared"
          f" against itself cannot fail,")
    print(f"    so the {derived['outside']:,} entries outside their own"
          f" derived span are not a fit; they are")
    print(f"    the entries the corpus already marks uncertain."
          + (f" {got['no_span_at_all']} more volumes state no years."
             if got["no_span_at_all"] else ""))

    rc = 0
    # The one thing a tautology can still prove.
    if derived["not_uncertain"]:
        print(f"\n  STALE TITLES: {derived['not_uncertain']:,} of those"
              f" entries are NOT flagged uncertain, which is")
        print("  impossible while the title states MIN/MAX over the entries"
              " that are not. A date")
        print("  repair has run without its recount. Repair: python3 -c"
              " 'from etl.db import")
        print(f"  connect, recount_stored_totals;"
              f" recount_stored_totals(connect(\"{args.db}\"))'")
        for r in derived["rows"]:
            if r["hard"]:
                print(f"    {r['hard']:>5} of {r['bad']:>5} outside"
                      f" {r['lo']}-{r['hi']}   {r['code']}")
        rc = 1

    if share > CEILING:
        print(f"\n  OVER THE CEILING: {share:.2f}% against {CEILING:.2f}%."
              "\n  Something has made the dates fit their volumes worse."
              " Look at the volumes above before shipping.")
        return 1
    print(f"\n  within the ceiling of {CEILING:.2f}%.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
