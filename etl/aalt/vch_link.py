"""Join the printed VCH houses to the houses the rolls name.

THE PROBLEM THIS SOLVES
-----------------------
etl.houses reads 3,794 religious houses out of 96,324 mentions in the
calendars and can give only 244 of them an order, because the rolls say "the
abbot of Reading" and almost never say whose rule Reading kept. The VCH files
every house in a county under a heading that names the order. Joining the two
is how the corpus learns what it never printed.

HOW A MATCH IS GRADED, AND WHY IT IS NOT A SCORE
------------------------------------------------
Four signals, each of which can agree, disagree, or be untestable:

  name    the folded house name, compared against the corpus's own spelling,
          the printed index's spelling, and the place the corpus resolved it
          to, because the calendars write Scardeburgh where the VCH writes
          Scarborough
  county  which shire the house stood in
  kind    abbey / priory / hospital / friary / preceptory / college
  place   the town or village

TWO CONFLICTS KILL A MATCH OUTRIGHT.

A COUNTY conflict, because there is a St. Leonard's hospital in a dozen shires
and a Newstead priory in three: two houses of one name in two counties are two
houses, and the rest of the signals cannot argue with that.

A DEDICATION conflict, because a town holds several houses and the saint is
what tells them apart. "St. Nicholas, Pontefract" and "Knolles, Pontefract"
are two hospitals in one town. The test is containment and not equality: the
calendars write "SS. Peter, Ipswich" where the VCH writes "St. Peter and St.
Paul, Ipswich", and those are one house.

Tiers, in the vocabulary etl.biography already uses for exactly this kind of
join (a record of ours against a printed reference work):

  confirmed  name agrees, county agrees, and kind or place agrees too
  probable   name agrees and county agrees, or name, kind and place all agree
             with no county on our side to test
  possible   name agrees and one of kind or place agrees, county untestable;
             or the two records disagree about what KIND of house it is, which
             usually means they are two houses (the friars of Oxford against
             Canterbury College) but does not always, because a priory raised
             to an abbey is one house under two words

Nothing weaker is written. A bare name match is not a match: the corpus names
a friary after its town, so "Nottingham" alone would tie three separate
convents to one row.

NEVER CROWNING ONE
------------------
Several VCH houses can answer to one corpus row, and that is not a defect in
the matching, it is the shape of the evidence: the corpus reads "the friars of
Nottingham" as one house where the VCH prints three convents. The best reading
is the whole of the evidence and not the tier alone, so a match on the house's
own name beats one made through the town it stands in. Where the best reading
is not single, an order is proposed only if every candidate tied with it names
the SAME order; a rival that names none is silence, not agreement. And no
order is ever proposed from a merely 'possible' match.

Every proposed row carries the volume, the leaf and a link to the scanned
page, so no house is ever labelled from a dataset the reader cannot open.

    python3 -m etl.aalt.vch_link                       # propose
    python3 -m etl.aalt.vch_link --verify 30           # read the evidence
"""
from __future__ import annotations

import argparse
import csv
import os
import random
import re
import sys
from collections import defaultdict

from etl.db import connect as db_connect
from etl.houses import HOUSES_CSV, house_key
from etl.io import log, upsert_decision_csv
from etl.textnorm import collapse_ws, fold_name

from . import parse_vch, vch

ROOT = vch.ROOT
LINKS_CSV = str(ROOT / "data" / "aalt" / "vch_house_links.csv")
DECIDED_BY = "claude-opus-5"

FIELDS = ["key", "house_key", "house_name", "house_county", "house_kind",
          "house_mentions", "vch_key", "vch_name", "vch_county", "vch_kind",
          "vch_order", "vch_founded", "vch_dissolved", "confidence",
          "matched_on", "evidence", "rivals", "proposed_order",
          "vch_volume", "vch_page", "vch_page_url", "status", "decided_by",
          "note"]

# The project's tier vocabulary for a join between our records and a printed
# reference work (etl.biography). Words, not scores: a reader can argue with
# "probable" and cannot argue with 0.62.
TIER_RANK = {"confirmed": 3, "probable": 2, "possible": 1}


def load_csv(path: str) -> list:
    if not os.path.exists(path):
        raise SystemExit(f"missing {path}")
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def name_keys(row: dict) -> set:
    """Every spelling under which a corpus house can be recognised."""
    keys = set()
    for field in ("name", "index_name", "place"):
        value = (row.get(field) or "").strip()
        if value:
            keys.add(house_key(value))
    return {k for k in keys if k}


# Saint markers and connectives carry no information about WHICH saint.
_DEDICATION_NOISE = frozenset({"st", "ss", "s", "saint", "the", "and", "of",
                               "our", "lady", "holy", "blessed", "virgin"})


def dedication_of(name: str) -> set:
    """The saints a house name is dedicated to. Empty when it names none.

    "St. Nicholas, Pontefract" -> {nicholas}; "Pontefract" -> set(). This is
    what tells one Pontefract hospital from another, and the corpus and the
    VCH both name a dedicated house dedication first, town last."""
    if "," not in (name or ""):
        return set()
    head = name.rsplit(",", 1)[0]
    # Folded word by word, because fold_name closes up spaces: folding the
    # whole phrase turns "SS. Peter" into one token that can never be a subset
    # of "St. Peter and St. Paul".
    words = {fold_name(w) for w in re.split(r"[\s.]+", head)}
    return {w for w in words if w and w not in _DEDICATION_NOISE}


def dedication_conflict(a: str, b: str) -> bool:
    """Do two names name DIFFERENT saints?

    Containment, not equality: the calendars write "SS. Peter, Ipswich" where
    the VCH writes "St. Peter and St. Paul, Ipswich", and those are one
    house. "St. Nicholas, Pontefract" and "Knolles, Pontefract" are two."""
    x, y = dedication_of(a), dedication_of(b)
    if not x or not y:
        return False
    return not (x <= y or y <= x)


def tier(name_ok: bool, county_ok: bool, county_conflict: bool,
         kind_ok: bool, place_ok: bool, kind_conflict: bool = False) -> str | None:
    """-> a tier word, or None when the evidence does not reach one.

    A KIND CONFLICT caps the match at 'possible' rather than killing it. An
    abbey is not a priory and a hospital is not a friary, so the two records
    are probably two houses: that is how the friars of Oxford were matched to
    Canterbury College and St. Leonard's hospital at Bedford to the Bedford
    Greyfriars. But it is not certain, because a priory that was raised to an
    abbey is one house under two words, and Bermondsey is exactly that."""
    if not name_ok or county_conflict:
        return None
    if kind_conflict:
        return "possible" if (county_ok or place_ok) else None
    if county_ok and (kind_ok or place_ok):
        return "confirmed"
    if county_ok or (kind_ok and place_ok):
        return "probable"
    if kind_ok or place_ok:
        return "possible"
    return None


def candidates(corpus: list, printed: list) -> dict:
    """{corpus key: [graded match, ...]}, best tier first."""
    by_name: dict = defaultdict(list)
    for p in printed:
        by_name[house_key(p["name"])].append(p)
        place = house_key(p.get("place") or "")
        if place and place != house_key(p["name"]):
            by_name[place].append(p)

    out: dict = defaultdict(list)
    for row in corpus:
        seen = set()
        for key in name_keys(row):
            for p in by_name.get(key, ()):
                if p["key"] in seen:
                    continue
                seen.add(p["key"])
                if dedication_conflict(row["name"], p["name"]):
                    continue
                county = (row.get("county") or "").strip()
                county_ok = bool(county) and county == p["county"]
                county_conflict = bool(county) and bool(p["county"]) and \
                    county != p["county"]
                kind_ok = bool(row.get("kind")) and row["kind"] == p["kind"]
                kind_clash = bool(row.get("kind")) and bool(p["kind"]) \
                    and row["kind"] != p["kind"]
                place_ok = bool(row.get("place")) and \
                    fold_name(row["place"]) == fold_name(p.get("place") or "")
                grade = tier(True, county_ok, county_conflict, kind_ok,
                             place_ok, kind_clash)
                if not grade:
                    continue
                agreed = [w for w, ok in (("name", True), ("county", county_ok),
                                          ("kind", kind_ok), ("place", place_ok))
                          if ok]
                out[row["key"]].append({
                    "printed": p, "confidence": grade,
                    "matched_on": key,
                    # The name matched outright, rather than by way of the
                    # town the corpus resolved the house to.
                    "exact_name": key == house_key(p["name"]),
                    "signals": len(agreed),
                    "evidence": "agrees on " + ", ".join(agreed)
                    + (f"; disagrees on kind ({row['kind']} against"
                       f" {p['kind']})" if kind_clash else "")
                    + ("" if county else "; the corpus records no county for"
                                         " this house, so the shire could not"
                                         " be tested"),
                })
    for key in out:
        out[key].sort(key=lambda m: (-TIER_RANK[m["confidence"]],
                                     -m["exact_name"], -m["signals"]))
    return out


def link(corpus: list, printed: list) -> list:
    """One proposed row per corpus house that a printed house answers to."""
    by_key = {r["key"]: r for r in corpus}
    rows = []
    for house_id, matches in candidates(corpus, printed).items():
        row = by_key[house_id]
        best = matches[0]["confidence"]
        # "Best" is the whole of the evidence, not the tier alone: a match on
        # the house's own name beats one made through the town it stands in,
        # and four agreeing signals beat two.
        rank = (TIER_RANK[best], matches[0]["exact_name"], matches[0]["signals"])
        top = [m for m in matches
               if (TIER_RANK[m["confidence"]], m["exact_name"], m["signals"]) == rank]
        orders = [m["printed"]["order"] for m in top]
        named = {o for o in orders if o}
        rivals = len(top)
        # Never crown one: an order is proposed only where the best reading is
        # single, or where every candidate tied with it names the SAME order.
        # A rival that names none is not agreement, it is silence.
        if best == "possible":
            proposed, note = "", ("no order proposed: the evidence reaches"
                                  " only 'possible'")
        elif rivals == 1 and named:
            proposed, note = orders[0], ""
        elif len(named) == 1 and all(orders):
            proposed = next(iter(named))
            note = (f"{rivals} printed houses answer to this row on equal"
                    " evidence and all of them read the same order")
        elif not named:
            proposed, note = "", "no order proposed: the printed section names none"
        else:
            proposed = ""
            note = (f"no order proposed: {rivals} printed houses answer to this"
                    f" row on equal evidence and between them read"
                    f" {len(named)} orders and {orders.count('')} silences")
        # Where the calendars named an order for themselves, the printed page
        # is a second witness and the two can be compared. Agreement is
        # corroboration; disagreement is the most interesting row in the file,
        # because one of the two is wrong or the house changed order.
        own = (row.get("order") or "").strip()
        if own and proposed and own != proposed:
            note = (f"the calendars' own word for this house is {own} and the"
                    f" printed page says {proposed}. " + note).strip()
        p = matches[0]["printed"]
        rows.append({
            "key": f"{house_id}|{p['key']}",
            "house_key": house_id, "house_name": row["name"],
            "house_county": row.get("county", ""), "house_kind": row.get("kind", ""),
            "house_mentions": row.get("mentions", ""),
            "vch_key": p["key"], "vch_name": p["name"], "vch_county": p["county"],
            "vch_kind": p["kind"], "vch_order": p["order"],
            "vch_founded": p["founded"], "vch_dissolved": p["dissolved"],
            "confidence": best, "matched_on": matches[0]["matched_on"],
            "evidence": matches[0]["evidence"],
            "rivals": str(rivals),
            "proposed_order": proposed,
            "vch_volume": f"{p['county']} volume {p['vch_volume'] or '?'}",
            "vch_page": f"leaf {p['leaf']}", "vch_page_url": p["page_url"],
            "status": "proposed", "decided_by": DECIDED_BY, "note": note,
        })
    rows.sort(key=lambda r: (-TIER_RANK[r["confidence"]],
                             -int(r["house_mentions"] or 0)))
    return rows


def verify(rows: list, corpus: list, n: int, db_path: str | None,
           seed: int = 7) -> None:
    """Print the evidence for a sample, so the hit rate can be read not guessed.

    The corpus DB is opened READ ONLY and only for the entry text; which
    entries to read comes from the proposals file, because the houses pass is
    a proposal and its table is not in the served database."""
    sample = random.Random(seed).sample(rows, min(n, len(rows)))
    examples = {r["key"]: (r.get("example_entries") or "") for r in corpus}
    conn = None
    if db_path and os.path.exists(db_path):
        conn = db_connect(db_path, readonly=True)
    for r in sample:
        print(f"\n{'=' * 78}\n{r['confidence'].upper()}  corpus '{r['house_name']}'"
              f" ({r['house_kind']}, {r['house_county'] or 'no county'},"
              f" {r['house_mentions']} mentions)")
        print(f"  printed  '{r['vch_name']}' ({r['vch_kind']},"
              f" {r['vch_county']}) order={r['vch_order'] or '-'}"
              f" founded={r['vch_founded'] or '-'}"
              f" dissolved={r['vch_dissolved'] or '-'}")
        print(f"  {r['evidence']}; rivals={r['rivals']}")
        print(f"  {r['vch_volume']}, {r['vch_page']}: {r['vch_page_url']}")
        if conn is not None:
            for slug in examples.get(r["house_key"], "").split()[:2]:
                got = conn.execute(
                    "SELECT substr(entry_text, 1, 240) AS t FROM entries"
                    " WHERE slug = ?", (slug,)).fetchone()
                if got:
                    print(f"    corpus entry {slug}: {collapse_ws(got['t'])}")
    if conn is not None:
        conn.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.vch_link", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=LINKS_CSV)
    ap.add_argument("--houses", default=str(ROOT / HOUSES_CSV))
    ap.add_argument("--printed", default=parse_vch.HOUSES_CSV)
    ap.add_argument("--verify", type=int, default=0, help="read N matches")
    ap.add_argument("--db", default=str(ROOT / "data" / "rolls_ocr_demo.db"),
                    help="corpus, opened read only, for the entry text")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    corpus = load_csv(args.houses)
    printed = load_csv(args.printed)
    rows = link(corpus, printed)
    if args.verify:
        verify(rows, corpus, args.verify, args.db)
    # A better reading of the printed page renames its houses, and a link made
    # from the older reading points at a key that is no longer there. This
    # pass's own untouched proposals are replaced; a curator's row is not.
    forgotten = parse_vch.forget_own_proposals(args.out, FIELDS, DECIDED_BY)
    added = upsert_decision_csv(args.out, FIELDS, rows, key="key")
    tally: dict = {}
    for r in rows:
        tally[r["confidence"]] = tally.get(r["confidence"], 0) + 1
    gained = sum(1 for r in rows if r["proposed_order"])
    already = sum(1 for r in corpus if r.get("order"))
    own = {r["key"]: (r.get("order") or "") for r in corpus}
    both = [r for r in rows if r["proposed_order"] and own.get(r["house_key"])]
    agree = sum(1 for r in both if own[r["house_key"]] == r["proposed_order"])
    log(f"{len(corpus)} corpus houses, {len(printed)} printed houses,"
        f" {len(rows)} joined ({len(rows) / len(corpus):.1%})", args.quiet)
    for t in ("confirmed", "probable", "possible"):
        log(f"  {tally.get(t, 0):5}  {t}", args.quiet)
    log(f"{gained} houses gain a proposed order; the corpus reads an order for"
        f" {already} of its own", args.quiet)
    if both:
        log(f"where both name an order, {agree} of {len(both)} agree", args.quiet)
    log(f"{added} new rows -> {os.path.relpath(args.out, ROOT)}"
        + (f" ({forgotten} stale proposals of this pass replaced)"
           if forgotten else ""), args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
