#!/usr/bin/env python3
"""Copies counted once: one act the inventory holds twice is one sum.

The inventory (scripts/prices_everything.py) counted every canonical entry, so an
act the corpus holds twice was priced twice; the ward and confirmation series
count such copies once, and the kinds did not (measured 18 November 2026 over
the 59,164 priced entries of 11 November):

- **A second scan of one book.** The scan ledger (data/aalt/scan_duplicates.csv)
  names 38 pairs of scans of one printed book, and 1,817 priced entries sit in a
  second scan, still canonical: the identity layer pairs a reading with its twin
  only where each holds one act (journal, 26 October). John le Latimer's 50 marks
  to Peter de Sancto Johanne is CCR 1330-33 in both its scans, counted twice.
  Such a row is the kept scan's act read again when the kept scan has a row of
  the same sum whose letters around it (120 characters before, 40 after) agree
  at least 8 in 10, at the same place in the book: within 4 printed pages where
  the two scans number their pages alike, else within 2% of the volume's
  entries. Over another series' rows of the same sum and year that agreement
  reached 0.8 for 0 rows of 863; over other rows of the same sum in a row's own
  scan, 16 of 1,111, of which 8 read: 5 one act stored twice, 3 two acts (one
  knight's expenses at two parliaments). The place is what refuses an order to
  pay "for Michaelmas term last", which recurs word for word each term: 12 such
  near-identical joins sat 6 to 74% of their book apart. On the corpus of 18
  November the rule sets aside 922, and 20 drawn at random were each one act.
- **Two rolls.** A grant on the Patent Roll and the order to pay it on the Close
  Roll, a licence and the fine for it. Rows of one kind, sum and unit, within
  three years (the ward series' window), on two rolls, naming a person the
  corpus names in at most 50 entries. On ONE roll a shared person is no witness:
  of 10 such pairs read, 7 were two acts (two debts of one man, two fees on one
  page), and the 3 copies were second scans, which the first rule finds. A busier
  person is none either: 3 of 8 such pairs were two men tied by one justice. A
  row the first rule takes is not asked: a second scan's row holding two acts
  took one act's sum and the other's kind and person, and joined Thomas de
  Keynes's 80 acres to William Flore's repairs at Oakham. Nor is an act of an
  "other" kind, where "the same kind" says nothing: of the 20 joins that
  refuses, read, 4 were two acts (Aymer Pauncefot's fine and John de
  Chelmersford's, met in a Fine Roll row opening with the tail of the act
  before). All 110 joins the rule makes were read: 99 one grant met again (an
  order to pay its arrears, a confirmation), 10 two acts (4 an office passing to
  its next holder at the same wage, as Clarendon's keepers in 1378-79; 3 archers
  of one patent entry listing 25; 2 licences to one buyer; 1 other) and 1
  unclear. Asking instead for a person named within 250 characters of both sums
  kept 82 right and 5 wrong; refusing a row naming more than 5 such persons lost
  5 right joins to stop 3 wrong.

Each copy keeps its row and says what it copies (`copy_of`, `copy_how`); the row
counted is the kept scan's, then the Fine Roll's, the Patent's, the Close's
(the ward series' order). Read-only: nothing here writes the corpus.
"""
from __future__ import annotations

import collections
import csv
import difflib
import os
import re
import sys
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import ward_marriage_prices as wmp  # noqa: E402

LEDGER = os.path.join(os.path.dirname(HERE), "data", "aalt", "scan_duplicates.csv")
BEFORE, AFTER = 120, 40     # characters of an act's words either side of its sum
SAME_WORDS = 0.8            # letters around the sum, two readings of one act
SAME_PAGES = 4              # printed pages apart, where two scans number pages alike
SAME_PLACE = 0.02           # share of the volume's entries apart, where they do not
PAGES_ALIKE = 0.8           # of a pair's plain joins within a page, to trust its page numbers
WITHIN_YEARS = 3            # two rolls: the ward series' window
RARE = 50                   # two rolls: a person the corpus names in at most this many entries
ROLL_ORDER = {**wmp.ROLL_ORDER, "liberate": 4}
SECOND_SCAN = "a second scan of one book"
ANOTHER_ROLL = "the act on another roll"
READ = ("Read entry by entry on 18 November 2026: 20 second scans drawn at random were each one act read again; of all 110 "
        "pairs on two rolls, 99 were one grant met again (an order to pay its arrears, a confirmation), 10 two acts (4 an "
        "office passing to its next holder at the same wage) and 1 unclear.")


@dataclass
class Where:
    """What the rules ask of a row beyond the inventory's columns."""
    volume: str = ""
    page: int | None = None
    place: float | None = None          # its place in its volume's entry order, 0 to 1
    letters: list = field(default_factory=list)   # letters around each sum the row prices
    persons: frozenset = frozenset()    # the rarely named persons it names


def scan_pairs(path: str = LEDGER) -> dict:
    """{second scan: the scan kept over it}, the ledger's decided and proposed pairs alike.

    A proposed pair is a nomination waiting for the owner; counting its copies once
    changes no corpus row, as the ward series counts CPR 1232-1247's second scan."""
    with open(path, newline="", encoding="utf-8") as fh:
        return {r["identifier"]: r["over"] for r in csv.DictReader(fh)
                if r.get("over") and r.get("status") in ("connect", "proposed")}


def letters(text: str, m) -> str:
    """The letters of an act's words around one of its sums, lower-cased."""
    return re.sub(r"[^a-z]", "", text[max(0, m.start() - BEFORE):m.end() + AFTER].lower())


def words_agree(a: Where, b: Where) -> float:
    return max((difflib.SequenceMatcher(None, x, y).ratio() for x in a.letters for y in b.letters), default=0.0)


def places(conn, volumes) -> dict:
    """{slug: (page, place)} for every entry of these volumes, canonical or not: a second scan's
    canonical rows are the few its twin could not take, so only the whole volume gives a place."""
    out = {}
    for code in volumes:
        rows = conn.execute("SELECT e.slug, e.page_number FROM entries e JOIN volumes v ON v.id = e.volume_id"
                            " WHERE v.volume_code = ? ORDER BY e.entry_order", (code,)).fetchall()
        for i, (slug, page) in enumerate(rows):
            out[slug] = (page, i / max(1, len(rows) - 1))
    return out


def rare_persons(conn, cap: int = RARE) -> dict:
    """{entry id: frozenset of the persons it names whom the corpus names in at most `cap` entries}."""
    out = collections.defaultdict(set)
    for e, p in conn.execute("SELECT ep.entry_id, ep.person_id FROM entry_persons ep JOIN persons p ON p.id = ep.person_id"
                             " WHERE p.entry_count <= ?", (cap,)):
        out[e].add(p)
    return {e: frozenset(s) for e, s in out.items()}


def count_once(rows: list, where: dict, pairs: dict) -> collections.Counter:
    """Mark every priced row that copies another (`copy_of`, `copy_how`); the rest count."""
    for r in rows:
        r["copy_of"], r["copy_how"] = "", ""
    priced = [r for r in rows if r["pence"]]
    up = {r["slug"]: r["slug"] for r in priced}

    def find(s):
        while up[s] != s:
            up[s] = up[up[s]]
            s = up[s]
        return s

    def join(a, b):
        up[find(a["slug"])] = find(b["slug"])

    w = lambda r: where.get(r["slug"], Where())
    read_again = set()
    # 1. A second scan of one book: the same sum, the same words, the same place.
    by_vol = collections.defaultdict(list)
    for r in priced:
        by_vol[w(r).volume].append(r)
    for second, kept in pairs.items():
        sums = collections.defaultdict(list)
        for r in by_vol.get(kept, []):
            sums[(r["pence"], r["unit"])].append(r)
        alike = []
        for r in by_vol.get(second, []):
            alike.append((r, [(words_agree(w(r), w(k)), k) for k in sums.get((r["pence"], r["unit"]), [])]))
        alike = [(r, [(s, k) for s, k in ks if s >= SAME_WORDS]) for r, ks in alike]
        # Two scans number their pages alike when their plain joins (one candidate, both pages read) agree within a page.
        plain = [(w(r).page, w(ks[0][1]).page) for r, ks in alike if len(ks) == 1
                 and w(r).page is not None and w(ks[0][1]).page is not None]
        pages_alike = len(plain) >= 10 and sum(abs(a - b) <= 1 for a, b in plain) / len(plain) >= PAGES_ALIKE
        for r, ks in alike:
            here = [(s, k) for s, k in ks if same_place(w(r), w(k), pages_alike)]
            if here:
                join(r, max(here, key=lambda sk: sk[0])[1])
                read_again.add(r["slug"])
    # 2. Two rolls: one named kind, sum and unit, within three years, a rarely named person in both. A row read
    # again is its kept twin's and is not asked: a row holding two acts can take one's sum and the other's kind and
    # person. Nor is an act of no named kind ("?"): there "the same kind" says nothing.
    groups = collections.defaultdict(list)
    for r in priced:
        if r["year"] and r["way"] != "?" and r["slug"] not in read_again:
            groups[(r["way"], r["kind"], r["pence"], r["unit"])].append(r)
    for rs in groups.values():
        rs.sort(key=lambda r: int(r["year"]))
        for i, a in enumerate(rs):
            for b in rs[i + 1:]:
                if int(b["year"]) - int(a["year"]) > WITHIN_YEARS:
                    break
                if a["roll"] != b["roll"] and w(a).persons & w(b).persons:
                    join(a, b)
    seconds = set(pairs)
    deals = collections.defaultdict(list)
    for r in priced:
        deals[find(r["slug"])].append(r)
    made = collections.Counter()
    for d in deals.values():
        if len(d) < 2:
            continue
        lead = min(d, key=lambda r: (w(r).volume in seconds, ROLL_ORDER.get(r["roll"], 9), int(r["year"] or 9999), r["slug"]))
        for r in d:
            if r is not lead:
                r["copy_of"] = lead["slug"]
                r["copy_how"] = SECOND_SCAN if w(r).volume in seconds else ANOTHER_ROLL
                made[r["copy_how"]] += 1
    return made


def same_place(a: Where, b: Where, pages_alike: bool) -> bool:
    if pages_alike and a.page is not None and b.page is not None:
        return abs(a.page - b.page) <= SAME_PAGES
    return a.place is not None and b.place is not None and abs(a.place - b.place) <= SAME_PLACE
