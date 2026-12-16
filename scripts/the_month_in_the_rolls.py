"""Where to look for next month's post: the month in the rolls, measured.

WHAT CAUSED IT. On 9 November 2026 the owner asked what a monthly post like
the Henry III Fine Rolls project's "Fine of the Month" would hold, and how to
find the entries worth one. `scripts/weird_entries.py` already answers "what
is strange in the corpus". A monthly post asks a narrower question: what is
worth reading THIS month, and why now. Measured for November 2026, the
calendar answers before any search does: November 1326, seven hundred years
ago, holds 22 canonical acts with a confident day, against 175 in October and
283 in December. The acts follow Edward II from Chepstow (20 October) to
Cardiff, Caerphilly, Margam and Neath (10 November), then nothing for 18
days, and the next acts, at Ledbury and Cirencester, send the late Hugh le
Despenser's wardrobe goods to the queen's wardrobe. A quiet month is a
finding, and only a count shows it.

So each section below is one way of finding a candidate, and each says how
much it read:

- ANNIVERSARIES: the post's month in every year 50, 100, ... years back, with
  the months either side, so a silence or a rush shows.
- SPIKES: an act type running far above its usual rate in that month.
- SERIES: searches a recurring series could draw on (rents of a rose, pardons
  for killing in self-defence, the Holy Land), each chosen by reading what it
  finds, with weird_entries' curiosities beside them.
- LIVES: deaths, marriages and births the corpus has read, and the prices of
  wards' marriages (`data/aalt/ward_marriage_prices.csv`), dated in the month.
- READINGS: acts whose two scans disagree, for a post on how the text was
  read.
- RARE: dictionary words the corpus holds at most twice. Noisy: most are
  the editors' prose or misreadings, so it is a list to read, not to trust.

The machine proposes and a human disposes (decision 5): this prints
candidates and writes nothing. A post is the owner's writing, never this
script's.

Read-only: the corpus is opened `?mode=ro`. Counts are canonical entries
(decision 1), and the papal books held as two or three scans are folded per
act (`once_each`), since a month's count otherwise counts one letter three
times.

    python3 scripts/the_month_in_the_rolls.py <db> [--month YYYY-MM] [--top N]

Exit 0 when every section read something, 2 when any read nothing.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import difflib
import pathlib
import random
import re
import statistics
import sys
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from etl.canonical import canonical_sql  # noqa: E402
from etl.db import connect  # noqa: E402
from scripts.weird_entries import CURIOSITIES  # noqa: E402

PRICES_CSV = ROOT / "data" / "aalt" / "ward_marriage_prices.csv"

# Round anniversaries: 50, 100, 150 ... years before the post's year.
STEP_YEARS = 50

# What a reader can be handed as one act. Under 150 characters an entry is
# mostly "The like to ..." and says nothing alone; over 3,000 it is rarely one
# act (the longest entries are index pages, weird_entries §2).
MIN_CHARS, MAX_CHARS = 150, 3000

# A spike: at least this many acts of one type in one month, at this many
# times the median of the same type over the 24 months around it.
SPIKE_MIN_ACTS, SPIKE_RATIO = 10, 4.0
# Types that say nothing about what happened: the unclassified bucket, the
# Latin volumes' blanket type, and the editors' notes.
SPIKE_SKIP = {"other", "latin", "note"}

# Rare words: an English word list's words of RARE_LEN letters or more that
# the corpus's vocabulary holds at most RARE_FREQ times. The seed makes the
# printed sample the same on every run.
DICT = pathlib.Path("/usr/share/dict/words")
RARE_FREQ, RARE_LEN, RARE_SAMPLE, RARE_SEED = 2, 7, 40, 20261110

# The sales in the ward-marriage ledger: a marriage sold, or a wardship sold
# with it. Its other kinds (yearly renders, penalties, valuations) are not
# a price paid for a person.
SOLD = {"marriage", "wardship_and_marriage"}

# A second reading this far from its twin differs in more than spelling.
READING_DISAGREES = 0.8

# Series a monthly post could return to. Each was searched and read on
# 10 November 2026 before it went in: "printing" finds only the editors'
# "printed" (the index stems words), "beer" finds "been" misread and a
# surname, "gun" finds Latin OCR, so none of them is here.
SERIES = (
    ("small change", "a rose, yearly", "NEAR(rendering rose, 6)"),
    ("small change", "a pair of gilt spurs", '"gilt spurs"'),
    ("small change", "a sparrowhawk", 'sparrowhawk* OR "sparrow hawk"'),
    ("small change", "a pair of gloves", '"pair of gloves"'),
    ("small change", "a pound of pepper or cumin",
     '"pound of pepper" OR "pound of cumin"'),
    ("misadventure", "killed by misadventure", "misadventure"),
    ("misadventure", "killed in self-defence", '"self defence"'),
    ("misadventure", "abjured the realm", '"abjured the realm"'),
    ("misadventure", "drowned", "drowned"),
    ("far away", "the Holy Land", '"holy land"'),
    ("far away", "Prussia", "prussia OR pruce"),
    ("far away", "Rhodes", "rhodes"),
    ("far away", "Santiago", "santiago OR compostella OR compostela"),
    ("women", "not to be made to marry",
     '"distrained to marry" OR "marry whom she will"'),
    ("play", "a minstrel", "minstrel*"),
    ("play", "a tournament", "tournament* OR tourney*"),
) + tuple(("wonders", label, query) for label, query in CURIOSITIES)

_WORD = re.compile(r"[A-Za-z]{3,}")
_TOKEN = re.compile(r"[A-Za-z]+")

# Two canonical rows of one day and one series, from two volumes, are one act
# read from two scans when their words agree this much (Jaccard, words of
# three letters or more) AND their opening characters do (difflib's ratio
# over the first OPENING characters). The words alone joined two different
# pardons at 0.5 to 0.56, which share the formula and not the names; the
# true copies of December 1326 agree at 0.55 to 1.0 by words. Never within
# one volume (a volume holds each act once) and never undated.
SAME_ACT, SAME_OPENING, OPENING = 0.5, 0.75, 300


def once_each(rows) -> list:
    """One row per act, folding the second and third scans of one book.

    The papal books held as two or three scans are each canonical
    (weird_entries §2), and their OCR differs, so a key of the day and the
    first words misses them: on 8 November 1326 one commission is three rows,
    `Thomholm` in one scan and `Thornholm` in two."""
    kept, seen = [], defaultdict(list)
    for r in rows:
        text = " ".join((r["entry_text"] or "").lower().split())
        words = set(_WORD.findall(text))
        twins = seen[(r["entry_date"], r["roll"])]
        if r["entry_date"] and any(
                vol != r["volume_id"] and words and other
                and len(words & other) / len(words | other) >= SAME_ACT
                and difflib.SequenceMatcher(
                    None, text[:OPENING], opening).ratio() >= SAME_OPENING
                for vol, other, opening in twins):
            continue
        twins.append((r["volume_id"], words, text[:OPENING]))
        kept.append(r)
    return kept


def postable_sql(a: str = "e") -> str:
    """An act a reader can be handed: a day, one act's length, a scan."""
    return (f"{a}.date_confidence != 'uncertain'"
            f" AND length({a}.entry_text) BETWEEN {MIN_CHARS} AND {MAX_CHARS}"
            f" AND {a}.id NOT IN (SELECT entry_id FROM entry_text_class)"
            f" AND coalesce({a}.source_url, '') != ''")


def _line(r) -> str:
    text = " ".join((r["entry_text"] or "").split())[:100]
    return f"    {r['entry_date']}  /entry/{r['slug']}  {text}"


def _month_rows(conn, canon: str, year: int, month: int):
    return conn.execute(f"""
        SELECT e.slug, e.entry_date, e.entry_text, e.primary_type,
               e.volume_id, rt.code AS roll, v.language,
               coalesce(l.canonical_name, '') AS place,
               ({postable_sql()}) AS postable
        FROM entries e
        JOIN roll_types rt ON rt.id = e.roll_type_id
        JOIN volumes v ON v.id = e.volume_id
        LEFT JOIN locations l ON l.id = e.location_id
        WHERE {canon} AND e.date_confidence != 'uncertain'
          AND e.year = ? AND e.month = ?
        ORDER BY e.entry_date, e.id""", (year, month)).fetchall()


def _shift(year: int, month: int, by: int) -> tuple[int, int]:
    """The month `by` months after (year, month)."""
    y, m = divmod(year * 12 + month - 1 + by, 12)
    return y, m + 1


def _month_count(conn, canon: str, year: int, month: int) -> int:
    return conn.execute(f"""
        SELECT count(*) FROM entries e WHERE {canon}
          AND e.date_confidence != 'uncertain'
          AND e.year = ? AND e.month = ?""", (year, month)).fetchone()[0]


def anniversaries(conn, canon: str, year: int, month: int, top: int) -> int:
    lo, hi = conn.execute(f"""
        SELECT min(e.year), max(e.year) FROM entries e
        WHERE {canon} AND e.date_confidence != 'uncertain'""").fetchone()
    years = [year - k * STEP_YEARS for k in range(1, 20)
             if lo <= year - k * STEP_YEARS <= hi]
    print(f"ANNIVERSARIES: month {month} of every year {STEP_YEARS}, "
          f"{2 * STEP_YEARS}, ... years before {year} ({len(years)} years "
          f"inside the corpus's dated span, {lo} to {hi})")
    read = 0
    for y in years:
        rows = _month_rows(conn, canon, y, month)
        read += len(rows)
        acts = once_each(rows)
        before = _month_count(conn, canon, *_shift(y, month, -1))
        after = _month_count(conn, canon, *_shift(y, month, 1))
        side = (before + after) / 2
        shape = ("QUIET" if side and len(rows) < side / 2 else
                 "BUSY" if side and len(rows) > 2 * side else "")
        posts = [r for r in acts if r["postable"]]
        latin = sum(r["language"] == "latin" for r in acts)
        print(f"\n  {y} ({year - y} years): {len(rows)} acts, {len(acts)} "
              f"once each, {latin} of them in Latin, {len(posts)} postable;"
              f" the month before {before}, after {after}  {shape}")
        types = Counter(r["primary_type"] for r in acts)
        places = Counter(r["place"] for r in acts if r["place"])
        print("    types: " + ", ".join(f"{t} {n}"
                                         for t, n in types.most_common(6)))
        print("    places: " + ", ".join(f"{p} {n}"
                                          for p, n in places.most_common(6)))
        for r in posts[:top]:
            print(_line(r))
    return read


def spikes(conn, canon: str, month: int, top: int) -> int:
    counts: dict[str, dict[tuple[int, int], int]] = defaultdict(dict)
    cells = 0
    for y, m, t, n in conn.execute(f"""
            SELECT e.year, e.month, e.primary_type, count(*)
            FROM entries e WHERE {canon}
              AND e.date_confidence != 'uncertain' AND e.month IS NOT NULL
            GROUP BY 1, 2, 3"""):
        counts[t][(y, m)] = n
        cells += 1
    found = []
    for t, by_month in counts.items():
        if t in SPIKE_SKIP:
            continue
        for (y, m), n in by_month.items():
            if m != month or n < SPIKE_MIN_ACTS:
                continue
            around = [by_month.get(_shift(y, m, d), 0)
                      for d in range(-12, 13) if d]
            base = statistics.median(around)
            if n >= SPIKE_RATIO * max(base, 1):
                found.append((n / max(base, 1), n, base, y, t))
    found.sort(reverse=True)
    print(f"SPIKES: act types at {SPIKE_RATIO:g} or more times their median "
          f"over the 24 months around, with {SPIKE_MIN_ACTS} or more acts, "
          f"in month {month} ({cells} year-month-type cells read; "
          f"{len(found)} found)")
    for ratio, n, base, y, t in found[:top]:
        ex = conn.execute(f"""
            SELECT e.slug, e.entry_date, e.entry_text FROM entries e
            WHERE {canon} AND {postable_sql()} AND e.year = ? AND e.month = ?
              AND e.primary_type = ? ORDER BY e.entry_date, e.id LIMIT 1""",
                          (y, month, t)).fetchone()
        print(f"\n  {y}-{month:02d} {t}: {n} acts, {ratio:.1f} times the "
              f"median of {base:g}")
        if ex:
            print(_line(ex))
    return cells


def series(conn, canon: str, month: int, top: int) -> int:
    print(f"SERIES: searches a recurring post could draw on, all years, and "
          f"in month {month} of any year")
    matched = 0
    month_hits = []
    print(f"\n  {'series':13} {'search':34} {'all':>6} {'month':>6} "
          f"{'postable':>8}")
    for name, label, query in SERIES:
        rows = conn.execute(f"""
            SELECT e.slug, e.entry_date, e.entry_text, e.month,
                   e.volume_id, rt.code AS roll,
                   e.date_confidence, ({postable_sql()}) AS postable
            FROM entries_fts f JOIN entries e ON e.id = f.rowid
            JOIN roll_types rt ON rt.id = e.roll_type_id
            WHERE entries_fts MATCH ? AND {canon}
            ORDER BY e.entry_date IS NULL, e.entry_date, e.id""",
                            (query,)).fetchall()
        matched += bool(rows)
        acts = once_each(rows)
        in_month = [r for r in acts if r["month"] == month
                    and r["date_confidence"] != "uncertain"]
        posts = [r for r in in_month if r["postable"]]
        print(f"  {name:13} {label:34} {len(acts):6d} {len(in_month):6d} "
              f"{len(posts):8d}")
        month_hits.append((label, posts))
    for label, posts in month_hits:
        if posts:
            print(f"\n  {label} in month {month}:")
            for r in posts[:top]:
                print(_line(r))
    print(f"\n  {matched} of {len(SERIES)} searches matched something.")
    return matched


def lives(conn, canon: str, month: int, top: int) -> int:
    rows = conn.execute(f"""
        SELECT le.kind, le.subject_name, le.related_name, e.slug,
               e.entry_date, e.entry_text
        FROM life_events le JOIN entries e ON e.id = le.entry_id
        WHERE {canon} AND e.date_confidence != 'uncertain' AND e.month = ?
        ORDER BY e.entry_date""", (month,)).fetchall()
    total = conn.execute("SELECT count(*) FROM life_events").fetchone()[0]
    print(f"LIVES: {len(rows)} of the {total} life events read so far fall "
          f"in month {month}")
    for kind, n in Counter(r["kind"] for r in rows).most_common():
        print(f"    {kind}: {n}")
    for r in rows[:top]:
        print(f"    {r['entry_date']}  {r['kind']}: {r['subject_name']}"
              f"{' / ' + r['related_name'] if r['related_name'] else ''}"
              f"  /entry/{r['slug']}")
    priced = []
    if PRICES_CSV.exists():
        with PRICES_CSV.open(newline="", encoding="utf-8") as fh:
            priced = [r for r in csv.DictReader(fh)
                      if r["marks"] and r["counted"] == "1"
                      and r["kind"] in SOLD]
    by_slug = {r["slug"]: r for r in priced}
    dated = []
    for i in range(0, len(by_slug), 500):
        chunk = list(by_slug)[i:i + 500]
        dated += conn.execute(f"""
            SELECT e.slug, e.entry_date FROM entries e
            WHERE e.slug IN ({','.join('?' * len(chunk))})
              AND e.month = ? AND e.date_confidence != 'uncertain'""",
                              (*chunk, month)).fetchall()
    dated.sort(key=lambda r: -float(by_slug[r["slug"]]["marks"]))
    print(f"\n  PRICES: {len(priced)} marriages sold, alone or with a "
          f"wardship, priced once each in {PRICES_CSV.name}; {len(dated)} "
          f"dated in month {month}")
    for r in dated[:top]:
        p = by_slug[r["slug"]]
        print(f"    {r['entry_date']}  {p['marks']} marks  {p['kind']}"
              f"  /entry/{r['slug']}")
    return len(rows) + len(priced)


def readings(conn, canon: str, month: int, top: int) -> int:
    rows = conn.execute(f"""
        SELECT e.slug, e.entry_date, o.slug AS other, rr.agreement
        FROM entry_rereadings rr
        JOIN entries e ON e.id = rr.entry_id
        JOIN entries o ON o.id = rr.other_id
        WHERE {canon} AND e.date_confidence != 'uncertain' AND e.month = ?
        ORDER BY rr.agreement, e.entry_date""", (month,)).fetchall()
    apart = [r for r in rows if r["agreement"] < READING_DISAGREES]
    print(f"READINGS: {len(rows)} canonical acts in month {month} have a "
          f"second scan; {len(apart)} agree under {READING_DISAGREES:g}")
    for r in apart[:top]:
        print(f"    {r['entry_date']}  {r['agreement']:.2f}  "
              f"/entry/{r['slug']}  and  /entry/{r['other']}")
    return len(rows)


def rare(conn, canon: str, month: int, top: int) -> int:
    if not DICT.exists():
        print(f"RARE: no word list at {DICT}; nothing read")
        return 0
    english = {w for w in DICT.read_text().split() if w.islower()}
    vocab = conn.execute("SELECT count(*) FROM word_vocab WHERE freq <= ?",
                         (RARE_FREQ,)).fetchone()[0]
    words = sorted(w for (w,) in conn.execute(
        "SELECT word FROM word_vocab WHERE freq <= ?", (RARE_FREQ,))
        if len(w) >= RARE_LEN and w in english)
    print(f"RARE: {len(words)} English words of {RARE_LEN} letters or more "
          f"occur at most {RARE_FREQ} times ({vocab} vocabulary words occur "
          f"at most {RARE_FREQ} times)")
    sample = sorted(random.Random(RARE_SEED).sample(
        words, min(RARE_SAMPLE, len(words))))
    print(f"  {len(sample)} drawn with seed {RARE_SEED}: " + ", ".join(sample))
    # The month's acts are read and split into words here. The word index
    # stems, so a rare "accountant" there is every "account" (30,119 acts
    # in November), and a trigram search per word took minutes.
    rare_words, hits, read = set(words), [], 0
    for r in conn.execute(f"""
            SELECT e.slug, e.entry_date, e.entry_text FROM entries e
            WHERE {canon} AND {postable_sql()} AND e.month = ?
            ORDER BY e.entry_date, e.id""", (month,)):
        read += 1
        found = rare_words.intersection(
            w.lower() for w in _TOKEN.findall(r["entry_text"] or ""))
        hits += [(w, r) for w in sorted(found)]
    print(f"\n  {len(hits)} of them in the {read} postable acts of month "
          f"{month}:")
    for w, r in hits[:top]:
        print(f"    {w}:")
        print(_line(r))
    return len(words)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("db", help="the corpus to read (opened read-only)")
    today = dt.date.today()
    nxt = dt.date(today.year + today.month // 12, today.month % 12 + 1, 1)
    ap.add_argument("--month", default=f"{nxt:%Y-%m}",
                    help="the post's month, YYYY-MM (default: next month)")
    ap.add_argument("--section", default="all",
                    choices=("all", "anniversaries", "spikes", "series",
                             "lives", "readings", "rare"))
    ap.add_argument("--top", type=int, default=6,
                    help="examples to print per list (every count is whole)")
    args = ap.parse_args(argv)
    year, month = (int(x) for x in args.month.split("-"))
    conn = connect(args.db, readonly=True)
    canon = canonical_sql(conn, "e")
    sections = {
        "anniversaries": lambda: anniversaries(conn, canon, year, month,
                                               args.top),
        "spikes": lambda: spikes(conn, canon, month, args.top),
        "series": lambda: series(conn, canon, month, args.top),
        "lives": lambda: lives(conn, canon, month, args.top),
        "readings": lambda: readings(conn, canon, month, args.top),
        "rare": lambda: rare(conn, canon, month, args.top),
    }
    wanted = list(sections) if args.section == "all" else [args.section]
    read_nothing = []
    for name in wanted:
        print()
        if not sections[name]():
            read_nothing.append(name)
    if read_nothing:
        print(f"\nREAD NOTHING in: {', '.join(read_nothing)}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
