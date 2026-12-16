"""A running head prints two numbers. This corpus read one and threw the other away.

`TODO.md` carried "619 of 545,523 entries dated outside their own volume's
printed years" for weeks, and when the denominator was repaired on
2026-09-29 the real figure was 474 of 46,237 in the 7 volumes that have a
span read off the book. The item then said what to do next: "Each is a
misread year, a page bound into the wrong volume, or an entry assigned to
the wrong volume in ingest, and the printed span cannot say which -- read a
sample of the scans before proposing anything."

None of the three was right, and no scan was needed, because the page
already prints the answer. A Calendar running head is

    36 EDWARD HI.— PARTI. 1361. MEMBRANE37.

and it states the regnal year AND the calendar year of the page.
`etl.aalt.parse_calendar` indexed the first and discarded the second, so one
misread digit governed every entry to the next head. Measured on the corpus
of 2026-09-29: **391 of the 474 sit under a head whose own printed year
refutes it**, 49 more are the tail of such a run, and eight distinct heads
account for all 440. In eight of eight the printed year falls INSIDE the
volume's span and the regnal number read off the same head falls outside:

    read 38 ... prints 1359   1359 is 33 Edward III     57 entries
    read 36 ... prints 1361   1361 is 35 Edward III    130 entries
    read 30 ... prints 1365   1365 is 39 Edward III     73 entries
    read 46 ... prints 1366   1366 is 40 Edward III     83 entries
    read  5 ... prints 1355   1355 is 29 Edward III     20 entries
    read 20 ... prints 1355   1355 is 29 Edward III      6 entries
    read 40 ... prints 1373   1373 is 47 Edward III     14 entries
    read 31 ... prints 1347   1347 is 21 Edward III      8 entries

THIS REPORTS, and it does not repair. Neither the predicate nor the walk is
written here. The predicate is `etl.aalt.parse_calendar.head_refutes_itself`,
the same function the parser uses to drop such a head from its index; the
walk -- which head governs which entry, and what the entry would inherit if
the head were refused -- is `etl.headrefusal.survey`, which is also what
applies the refusal to the dates of the rows that already exist. So the
report, the parser and the repair cannot come to hold different opinions
about one head. What all three do is REFUSE; adopting the year the head
prints is a second claim about every entry in the run and goes to a human as
a proposal, which is the ledger this script writes.

    python3 scripts/the_head_disagrees_with_itself.py --db data/rolls_current.db
    python3 scripts/the_head_disagrees_with_itself.py --db <db> --write-ledger
    python3 -m etl.headrefusal <db> --apply      # the repair, and its --revert
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl.aalt import reigns                                   # noqa: E402
# The corpus walk -- which head governs which entry, and what an entry would
# inherit if the head were refused -- lives in etl.headrefusal, which also
# applies it. One walk, so the report and the repair cannot come to hold
# different opinions about one head; the same reason etl/canonical.py is the
# single home of the duplicate predicate.
from etl.headrefusal import regnal_of, survey                 # noqa: E402

LEDGER = os.path.join(ROOT, "data", "aalt", "head_year_disagreements.csv")
FIELDS = ["volume_code", "head", "read_as", "printed_year", "implies_regnal",
          "entries", "first_slug", "last_slug", "printed_span",
          "printed_year_in_span", "read_as_in_span", "verdict", "status",
          "proposed_by", "decided_by", "note"]


def _verdict(r: dict) -> tuple:
    """Does the volume's own printed span agree that the YEAR is the sound one?

    The one independent test available. The span comes off the page PDFs'
    metadata (`etl.printed_spans`), not from the entries, so it did not learn
    anything from the head it is judging. Silent where there is no span, and
    it says so rather than passing."""
    span = r["span"]
    if not span:
        return None, None, "no span read off the book for this volume"
    printed_in = span[0] <= r["printed_year"] <= span[1]
    read_year = reigns.regnal_start(r["reign"], r["read_as"])
    read_in = bool(read_year) and span[0] <= read_year[0] <= span[1]
    if printed_in and not read_in:
        return printed_in, read_in, "printed year inside the volume, regnal outside"
    if printed_in and read_in:
        return printed_in, read_in, "both inside the volume; the span cannot choose"
    return printed_in, read_in, "printed year outside the volume too"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "rolls_current.db"))
    ap.add_argument("--write-ledger", action="store_true",
                    help=f"write the proposals to {os.path.relpath(LEDGER, ROOT)}")
    args = ap.parse_args(argv)

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    got = survey(conn)
    seen, refuted = got["seen"], got["refuted"]
    both = seen["heads"] - seen["no year printed"]

    print(f"\n  RUNNING HEADS this corpus holds: {seen['heads']:,}"
          f"  (over {got['volumes']} volumes)")
    if not seen["heads"]:
        print("  INCONCLUSIVE: no running head matched at all. Either this is a"
              " fixture or etl.aalt.parse_calendar._REGNAL_RE has stopped"
              " matching the heads it indexes; this is not a pass.")
        return 3
    print(f"    printing a calendar year as well: {both:,}"
          f"  ({100*both/seen['heads']:.1f}%)")
    for k in ("agree", "year outside the reign: the YEAR is misread",
              "a range of regnal years: the printed year belongs to one half"
              " and cannot judge the other",
              "the two disagree and both are possible"):
        n = seen[k]
        print(f"      {n:>6,}  {k}" + (f"  ({100*n/both:.1f}%)" if both else ""))

    n_ent = sum(r["entries"] for r in refuted.values())
    n_out = sum(r["outside"] for r in refuted.values())
    n_took = sum(r["took_it"] for r in refuted.values())
    print(f"\n  WHAT THE REFUTED HEADS GOVERN: {n_ent:,} entries in"
          f" {len(got['volumes_hit'])} volumes, {len(refuted)} heads.")
    print(f"    entries that actually carry the head's number:"
          f" {n_took:,} of {n_ent:,}")
    print(f"    of those entries, dated outside their volume's printed span:"
          f" {n_out:,}")
    print(f"    (the span is read off the book for {got['with_span']} of"
          f" {got['volumes']} volumes, so it can only see that many)")

    # WHY REFUSING IS CHEAP, measured rather than asserted. Heads repeat on
    # every page, so an entry that loses a refuted head inherits the page
    # before -- and if that head says the same regnal year, dropping a head
    # this check got WRONG costs nothing at all.
    same = sum(1 for r in refuted.values() if r["inherits"] == {r["read_as"]})
    near = sum(1 for r in refuted.values()
               if r["inherits"] and all(abs(x - r["read_as"]) <= 1
                                        for x in r["inherits"]))
    none_ = sum(1 for r in refuted.values() if not r["inherits"])
    m_in = sum(r["moves_in"] for r in refuted.values())
    m_out = sum(r["moves_out"] for r in refuted.values())
    print(f"\n  WHAT AN ENTRY INHERITS INSTEAD, when the head is refused:")
    print(f"    the same regnal number, from the page before: {same}"
          f" of {len(refuted)} heads")
    print(f"    within one of it: {near} of {len(refuted)}")
    print(f"    no earlier head in the volume at all: {none_}"
          f" -- these entries would lose their year")
    print(f"    in the {got['with_span']} volumes that can be judged, refusing"
          f" moves {m_in:,} entries back INSIDE")
    print(f"    their volume's printed years and {m_out:,} outside them.")

    rows, agreed, judged = [], 0, 0
    for r in sorted(refuted.values(), key=lambda x: -x["entries"]):
        pin, rin, note = _verdict(r)
        if pin is not None:
            judged += 1
            agreed += bool(pin and not rin)
        rows.append({"volume_code": r["volume_code"], "head": r["head"],
                     "read_as": r["read_as"], "printed_year": r["printed_year"],
                     "implies_regnal": r["implies_regnal"],
                     "entries": r["entries"], "first_slug": r["first_slug"],
                     "last_slug": r["last_slug"],
                     "printed_span": f"{r['span'][0]}-{r['span'][1]}" if r["span"] else "",
                     "printed_year_in_span": "" if pin is None else ("yes" if pin else "no"),
                     "read_as_in_span": "" if rin is None else ("yes" if rin else "no"),
                     "verdict": "printed-year-wins" if (pin and not rin) else "open",
                     "status": "proposed", "proposed_by": "etl.aalt.parse_calendar",
                     "decided_by": "", "note": note})

    print(f"\n  INDEPENDENT CHECK against the years the book states:"
          f" {judged} of {len(refuted)} heads could be judged at all.")
    if judged:
        print(f"    printed year inside the volume AND the regnal number"
              f" outside it: {agreed} of {judged}")
    else:
        print("    none. The volumes these heads sit in have no span read off"
              " the book, so nothing independent can weigh in here.")

    print(f"\n  the heads, worst first:")
    for r in rows[:15]:
        print(f"    {r['entries']:>5} entries  read {r['read_as']:>3},"
              f" prints {r['printed_year']} (= regnal {r['implies_regnal']})"
              f"  {r['volume_code']:<26} {r['verdict']}")

    if args.write_ledger:
        with open(LEDGER, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        print(f"\n  wrote {len(rows)} proposals to"
              f" {os.path.relpath(LEDGER, ROOT)} at status=proposed."
              "\n  Nothing in the corpus changed: the parser REFUSES such a"
              " head, and adopting the year it prints is the decision here.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
