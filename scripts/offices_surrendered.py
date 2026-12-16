#!/usr/bin/env python3
"""Offices passed by surrender: grants made "in lieu of" one surrendered.

WHY THIS EXISTS

The owner, 10 November 2026: "what else do we have here? anything
interesting?". docs/NETWORK_FINDINGS_OFFICES_2026-11-10.md read 1,724 such
grants with a scratch script; this is that reader, kept, so the doc and the
private map (scripts/findings_maps.py) count the same rows. Each row says:

  kind     same holder (new terms), partner added (in survivorship), or
           handed on (made to someone else)
  to       whom the new grant is made, where the words say
  kin      the partner is named as kin ("his son")
  faulty   the old grant was surrendered as faulty
  office   the office named ("constable", "keeper")
  county   for the map, as scripts/lost_letters.py places a lost letter

    python3 scripts/offices_surrendered.py --db data/rolls_current.db

Writes data/aalt/offices_surrendered.csv. Read-only on the corpus.
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import confirmation_prices as cp  # noqa: E402
import lost_letters as ll  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.textnorm import dehyphenate  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "offices_surrendered.csv")

LIEU = re.compile(r"in\s+lieu\s+of\s+(?:a\s+|the\s+|grants?\s)?(?:like\s+)?(?:grants?|letters)?[^;.]{0,60}?"
                  r"\bto\s+(?P<to>him|her|them|the\s+former|the\s+latter|the\s+said\s+[A-Z][\w'’]+|"
                  r"[A-Z][\w'’]+(?:\s+(?:de|del|atte|le|la|of)?\s*[A-Z][\w'’]+){0,3})", re.I)
SURV = re.compile(r"in\s+survivorship", re.I)
KIN = re.compile(r"\b(?:his|her)\s+(?:son|brother|wife|nephew|kinsman|daughter)\b", re.I)
FAULT = re.compile(r"surrendered,?\s+(?:as\s+)?(?:invalid|insufficient|annulled|void|defective|because)", re.I)
OFFICE = re.compile(r"\boffice\s+of\s+(?:the\s+)?([a-z]+(?:\s+[a-z]+)?)", re.I)


def kind(t: str) -> tuple:
    """(kind, to): who the new grant is made to decides it."""
    m = LIEU.search(t)
    to = (m.group("to") if m else "") or ""
    low = to.lower()
    if low.startswith("the latter") or (to and low not in ("him", "her", "them", "the former")
                                        and not low.startswith("the said") and to[:1].isupper()):
        return "handed on", to
    if low == "the former" or low.startswith("the said") or (SURV.search(t[:220]) and low in ("him", "")):
        return "partner added", to
    return "same holder", to


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    look, busy = cp.gazetteer(conn), ll.busy_places(conn)
    out = []
    for slug, year, king, roll, text, issue in conn.execute(
            "SELECT e.slug, e.year, m.short_code, rt.code, e.entry_text, e.raw_location_text FROM entries_fts f"
            " JOIN entries e ON e.id = f.rowid JOIN monarchs m ON m.id = e.monarch_id"
            " JOIN roll_types rt ON rt.id = e.roll_type_id"
            " WHERE entries_fts MATCH '\"in lieu of\" AND surrendered' AND e.is_canonical = 1"):
        t = dehyphenate(" ".join((text or "").split()))
        k, to = kind(t)
        office = OFFICE.search(t)
        at = office.span() if office else (0, 0)
        place, county, how = ll.county_of(t, "a person, no rank given", (issue or "").strip(" .,"), look, at, roll, busy)
        out.append({"slug": slug, "year": year or "", "king": king or "", "roll": roll, "kind": k, "to": to,
                    "kin": int(k == "partner added" and bool(KIN.search(t[:260]))), "faulty": int(bool(FAULT.search(t))),
                    "office": office.group(1).lower().split()[0] if office else "", "place": place, "county": county,
                    "placed_by": how, "opening": t[:160]})
    out.sort(key=lambda r: (r["year"] or 0, r["slug"]))
    cols = ["slug", "year", "king", "roll", "kind", "to", "kin", "faulty", "office", "place", "county", "placed_by", "opening"]
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    n = len(out)
    print(f"{n:,} grants in lieu of one surrendered -> {os.path.relpath(OUT, ROOT)}")
    for k, v in collections.Counter(r["kind"] for r in out).most_common():
        print(f"  {k:<14} {v:>5} ({v / n:.0%})")
    partner = [r for r in out if r["kind"] == "partner added"]
    print(f"  faulty {sum(r['faulty'] for r in out)}; partners named as kin {sum(r['kin'] for r in partner)} of {len(partner)}")
    print(f"  placed by county: {sum(1 for r in out if r['county']):,} of {n:,}; offices named "
          f"{collections.Counter(r['office'] for r in out if r['office']).most_common(6)}")


if __name__ == "__main__":
    main()
