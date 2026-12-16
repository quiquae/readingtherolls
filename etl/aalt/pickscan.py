"""One scan per volume: the same book, digitised three times, is one book.

The Archive holds several scans of most of these volumes, made by different
libraries from different copies. Downloading them all is right, because the
scans differ in quality and a word lost in one survives in another. Ingesting
them all is wrong: the Calendar of Charter Rolls is five volumes and seventeen
downloaded files, so a straight ingest would enrol every charter three or four
times and every count downstream would be that many times too high.

Two modes, one judgement.

--dir asks the question of the DOWNLOADED files, before ingest, and groups
them by the years they cover: `calendarofcharte05greauoft`,
`calendarofcharte05lond` and `calendarofcharte0005vari` are three scans of the
volume for 1341-1417, and nothing in those names says so.

--db asks it of an INGESTED corpus, where the names are worse than useless.
Google's rehost numbering is documented as unreliable, so
`calendarpatentr08offigoog` and `calendarpatentr11offigoog` may be one book
and the identifiers will never say. There even the grouping is done on the
text: two volumes are scans of one book when most of one volume's writs are
found in the other, word for word.

Only that grouping test differs. Which scan of a book to keep, and what
retiring the others would cost, are settled the same way in both modes and on
the same evidence, at `judge` below.

Two entries can hold the same words for two quite different reasons, and only
one of them is a fault. Two scans of one book is a fault, and one scan should
go. The chancery repeating itself, or a writ enrolled on two rolls, is the
record behaving as the record behaves; it is worth showing a reader and must
never be deleted. Asking the question of whole VOLUMES separates them, because
at that level it is not a close call: over every pair of ingested volumes
whose years touch, 28 pairs share 43% of their writs or more and 330 pairs
share 0.4% or less, and nothing lands in between. A book scanned twice is
duplicated wholesale; a repeated writ is one writ. So this file acts only on
the wholesale case, proposes even there, and leaves every repetition inside a
book, and every repetition between genuinely different books, exactly where it
stands.

Then it picks one. Not the scan with the most entries, which is the parser's
arithmetic and not the book's, and in the end not the scan with the most words
either: the scan kept is the one that leaves the least behind, counted in the
other scans' entries it has no counterpart for. The argument is at `quality`,
which ranks them, and at `choose`, which decides.

It never deletes, and the owner has now settled that nothing else will either.
Asked on 2026-08-06 whether to retire the 28 duplicate scans this pass found,
they chose to keep both readings and connect them instead: the second scan is
the same printed page read again, and a reader who wants to see where one
scanner lost a word the other kept can only do that while both readings are
still there. So the retirement proposals below are carried out by
`etl.aalt.rereadings` as a marking, not a deletion, and what this pass decides
about which scan is fuller becomes which reading is shown first.

    python3 -m etl.aalt.pickscan --dir data/aalt/texts/calendar_of_charter_rolls
    python3 -m etl.aalt.pickscan --db data/rolls_ocr_demo.db \
        --out data/aalt/scan_duplicates.csv

In --db mode every OCR source is one population (`OCR_SOURCES`): a run
named for any of them judges the Archive's, Iowa's and HathiTrust's volumes
together, because a scan of one library's copy can only be judged against
every scan that could be the same book.
"""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import os
import re
import sys
import unicodedata

COLS = ["roll", "volume", "identifier", "entries", "dated", "words",
        "year_first", "year_last", "chosen", "over", "margin", "shared",
        "unmatched", "status", "decided_by", "note"]
# What the status column may say. The machine writes the first and no more; the
# others are a human's word, and an applier acts on those alone.
STATUS_PROPOSED = "proposed"
# The decision the owner took over these rows on 2026-08-06, in place of the
# retirement this file proposes: a duplicate scan is a second READING of the
# same writs, so both readings stay in the corpus and are joined instead. The
# pass that carries it out is `etl.aalt.rereadings`; it deletes nothing.
STATUS_CONNECT = "connect"
# Two scans are of the same volume when their year spans sit on top of each
# other. Not identical spans: a scan that loses its first leaf starts a year
# late, and one stray misread date stretches a span by decades. Overlap of
# this much of the SHORTER span is the same book.
SAME_VOLUME_OVERLAP = 0.6
# Two INGESTED volumes are of the same book when this share of one of them is
# found in the other. The corpus makes the number easy: measured over every
# pair of volumes whose years touch, the scores are 43% and up (28 pairs) or
# 0.4% and down (330 pairs), so any threshold in that gap gives one answer.
SAME_BOOK_COVERAGE = 0.30
# How well two entries must agree to be one writ read twice. Calibrated on a
# pair known to be DIFFERENT books whose years overlap: 1 entry of 5,633
# reached even 0.5, so a formulaic opening ("Grant to the abbot of ...") does
# not survive a test that reads the whole entry rather than its first line.
ENTRY_MATCH = 0.6
# Under this the lead is inside the noise between two good scans of one book,
# the choice is a coin toss, and the row says so instead of pretending.
NEAR_TIE = 0.02
# The sources whose text is OCR of the printed calendars: each is a library's
# copy of a book, scanned and read by a machine, so a volume of one can be a
# second scan of a volume of another. Found 2026-11-10, when the rule was one
# source to a survey: `patent/ia_iowa_h3v3` held 1,090 of its 2,253 dated
# writs in `patent/ia_patentrollsreig01lytegoog` on their own day, every pair
# canonical on both sides, and nothing had asked. `ref` is not among them:
# the reference transcription is held beside the OCR of the same volume on
# purpose, as the oracle the OCR is checked against (docs/ARCHITECTURE.md
# section 0.6), so comparing the two is the point of holding both.
OCR_SOURCES = ("ia", "uiowa", "hathitrust")
# The two sentences `rows_for` writes into a note. Any other part of a
# proposed row's note was written there by a person or a session, and rides
# over to the row a restatement writes in its place (`merge_decisions`).
NOTE_STRANDING = "kept for stranding fewer entries, not on words:"
NOTE_NEAR_TIE = "near tie,"

_ALPHA = re.compile(r"[a-z]{2,}")
_VOWEL = re.compile(r"[aeiouy]")
_TOKEN = re.compile(r"[a-z0-9]+")


def fold(text: str) -> str:
    """Lowercased and unaccented, so two scans of one page are compared on
    what they say rather than on how each engine rendered an accent."""
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in t if not unicodedata.combining(ch))


def words(text: str) -> int:
    """Words, not characters and not tokens. A scan of a stained page yields
    plenty of tokens; it does not yield words, and no scan should be credited
    with the noise it invented."""
    return sum(1 for w in _ALPHA.findall(fold(text)) if _VOWEL.search(w))


def signature(text: str) -> set:
    """The words that say WHICH writ this is. Short words are dropped because
    every writ has them: it is the names, the places and the sums that
    distinguish one grant to an abbot from the next.

    Interned because the whole point is that two volumes hold the same words:
    one copy of each word serves every volume, and comparing two signatures
    then settles most words on identity rather than on their letters."""
    return {sys.intern(w) for w in _TOKEN.findall(fold(text)) if len(w) >= 4}


def agreement(a: set, b: set) -> float:
    """How far two readings of one writ agree, 0 to 1."""
    if not a or not b:
        return 0.0
    shared = len(a & b)
    return shared / len(a | b) if shared else 0.0


def _span(years: list) -> tuple:
    """The years a scan really covers, with the tails trimmed.

    A single misread numeral puts one entry seventy years from the rest and
    stretches the span past every neighbour. The middle 98% is the volume."""
    if not years:
        return (0, 0)
    ys = sorted(years)
    lo = ys[int(len(ys) * 0.01)]
    hi = ys[min(len(ys) - 1, int(len(ys) * 0.99))]
    return (lo, hi)


def overlap(a: tuple, b: tuple) -> float:
    """How much of the shorter span the two share, 0 to 1."""
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    if hi < lo:
        return 0.0
    shorter = min(a[1] - a[0], b[1] - b[0]) + 1
    return (hi - lo + 1) / shorter if shorter > 0 else 0.0


def tally(rows) -> dict:
    """What one scan holds, counted the same way whether the rows came from a
    parsed file or out of the corpus, so that the two modes judge alike."""
    entries = dated = wordcount = 0
    years = []
    for date, text in rows:
        entries += 1
        if not date:
            continue
        dated += 1
        wordcount += words(text)
        head = str(date)[:4]
        if head.isdigit() and 1000 < int(head) < 1700:
            years.append(int(head))
    return {"entries": entries, "dated": dated, "words": wordcount,
            "years": years, "span": _span(years)}


def quality(scan: dict) -> tuple:
    """How much of the book a scan recovered. Sorts best first.

    Words in dated entries, and neither half of that is arbitrary.

    Not the count of entries, because that count is the parser's arithmetic
    and not the book's. In 11 of the 28 duplicate pairs in the served corpus
    the scan with MORE entries carries FEWER words: two scans of one close
    roll differ by 24 entries in 4,700 and the fuller-looking one is 3,555
    words short, having broken writs in two and been paid twice for it. Words
    cannot be gained that way.

    Only dated entries, because a scan that reads 900 writs and dates 300 of
    them has lost the marginal column, where the date and the place live, and
    an undated writ is not findable. Measured, that gate is light on this
    corpus: it changes the winner in 2 of the 28 pairs and by under 0.1% in
    both. It is kept because the scan it guards against is one this corpus
    has not met yet, not because it is doing work here.

    This orders the scans; it does not settle which one to keep. See
    `choose`, which does, and which had to exist because this measure alone
    once preferred a scan that was 400,000 words of unsplit page."""
    return (scan["words"], scan["dated"], scan["entries"])


def choose(members: list, cost) -> list:
    """The scans of one book, reordered so that the one to keep comes first.

    `quality` cannot see everything, and the corpus proved it. The pilot
    volume `edw1_ia_demo` and the scan `calendarpatentr07offigoog` are one
    book. The demo holds 1,333 entries averaging 1,396 characters, because it
    was parsed without splitting a dated block into the acts it contains; the
    scan holds 4,905 entries averaging 306. On words the demo is 15% ahead,
    293,268 to 253,912, and keeping it would have retired 4,250 writs the demo
    has no counterpart for, against the 702 that retiring the demo costs.

    So the scan kept is the one that leaves the least behind: for every
    candidate, `cost` counts the entries of the OTHER scans that it holds no
    counterpart for, and the candidate that strands the fewest is kept. That
    is the same question the owner is being asked to answer, decided on the
    same evidence, and words only break the tie."""
    if len(members) < 2:
        return members
    stranded = [sum(cost(m, k) for j, m in enumerate(members) if j != i)
                for i, k in enumerate(members)]
    order = sorted(range(len(members)),
                   key=lambda i: (stranded[i], [-v for v in
                                                quality(members[i])]))
    return [members[i] for i in order]


def group(scans: list, same) -> list:
    """Scans grouped by the book they are scans of, best first in each.

    Greedy by quality: the fullest scan anchors a book and the rest join it if
    `same` says so. Anchoring on a poor scan whose span is short, or whose
    text is half unread, would split one book into two groups and propose
    retiring nothing."""
    out: list[list] = []
    for s in sorted(scans, key=quality, reverse=True):
        for g in out:
            if same(s, g[0]):
                g.append(s)
                break
        else:
            out.append([s])
    return sorted(out, key=lambda g: (g[0].get("roll", ""), g[0]["span"]))


def book_label(row: dict) -> str:
    """The `volume` a row is filed under: the identifier of the scan kept for
    its book, which is the row's own when it is kept and its `over` when not.

    Not a count. Until 2026-11-11 a book was `patent 23`, numbered in span
    order over the run's population, so one book joining another renumbered
    every later book of its roll: 30 `patent` labels moved when
    `patent/ia_iowa_h3v3` joined CPR 1232-1247, and a whole restatement of
    the served corpus on 2026-11-11 moved 84 labels whose row's verdict had
    not moved. Named by its keeper, a book's label moves
    only when its keeper does, and then `over` moves with it. A function of
    the row alone, so a row written years ago is named by the same rule as a
    fresh survey's."""
    return (row.get("over") or "").strip() or row.get("identifier", "")


def rows_for(groups: list, evidence: dict | None = None) -> list:
    """One row per scan: what it holds, whether it was chosen, against what.

    `evidence` carries what `judge` measured, keyed by identifier: the share
    of this scan found in the chosen one, and the entries in it that the
    chosen one holds no counterpart for at all. That second number is the one
    a human is really being asked about."""
    evidence = evidence or {}
    rows = []
    for g in groups:
        best = g[0]
        roll = best.get("roll", "")
        runner = g[1] if len(g) > 1 else None
        margin = ""
        if runner:
            margin = round(100.0 * (best["words"] - runner["words"])
                           / max(1, best["words"]), 2)
        for s in g:
            note = s.get("note", "")
            if s is best and runner and margin < 100 * NEAR_TIE:
                note = ((note + "; " if note else "")
                        + (f"{NOTE_STRANDING}"
                           f" {margin}% against {runner['identifier']}"
                           if margin < 0 else
                           f"{NOTE_NEAR_TIE} {margin}% ahead of"
                           f" {runner['identifier']} on words"))
            share, orphans = evidence.get(s["identifier"], ("", ""))
            rows.append({
                "roll": roll, "volume": best["identifier"],
                "identifier": s["identifier"], "entries": s["entries"],
                "dated": s["dated"], "words": s["words"],
                "year_first": s["span"][0], "year_last": s["span"][1],
                "chosen": "yes" if s is best else "",
                "over": "" if s is best else best["identifier"],
                "margin": margin if s is best else "",
                "shared": "" if s is best else share,
                "unmatched": "" if s is best else orphans,
                "status": STATUS_PROPOSED, "decided_by": "etl.aalt.pickscan",
                "note": note})
    return rows


def chosen(rows: list) -> list:
    """The identifiers to ingest, or to keep: one per book."""
    return [r["identifier"] for r in rows if r["chosen"] == "yes"]


def retired(rows: list) -> list:
    """The rows this pass proposes to retire. Proposes only: nothing here
    deletes anything, and the file it writes is read by a human first."""
    return [r for r in rows if r["chosen"] != "yes" and r["over"]]


def read_decisions(path: str) -> tuple:
    """The decisions file as (rows, the columns a human added to it).

    One reader for everyone who opens this file, so the pass that writes it and
    the pass that acts on it cannot come to differ about what is in it."""
    if not os.path.exists(path):
        return [], []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        return rows, [c for c in (reader.fieldnames or []) if c not in COLS]


def merge_decisions(path: str, rows: list, keep=()) -> tuple:
    """This pass's proposals, with anything a human decided left as it was.

    The standing rule is that the machine proposes and the human disposes, so
    a row whose status is no longer 'proposed' belongs to the human: it comes
    back unchanged, ahead of the new proposals, keeping any column the human
    added to the file. A machine row this pass no longer proposes is dropped,
    because it was only ever this pass talking.

    `keep` names volumes this pass never surveyed: in --db mode, those of a
    source outside its population (`population`). Their proposals are
    another run's and come back as they were. Without it, `--source uiowa
    --out data/aalt/scan_duplicates.csv` on the file of 2026-11-10 kept 28
    rows and dropped 140 proposed ia rows, 4 of them nominations still
    waiting for the owner (ia was another population then).

    A row this pass restates keeps any note it did not write itself
    (`_said_by_hand`), after this pass's own sentence. Restated whole, the
    file of 2026-11-10 lost such a note from 67 proposed rows, 6 of them the
    evidence for a nomination still waiting for the owner, and that was the
    only change to 60 of them."""
    old, extra = read_decisions(path)
    keep = set(keep)
    kept = [o for o in old
            if (o.get("status") or STATUS_PROPOSED) != STATUS_PROPOSED
            or o.get("identifier") in keep]
    frozen = {o.get("identifier") for o in kept}
    said = {o.get("identifier"): o.get("note") or "" for o in old}
    out = []
    for r in rows:
        if r["identifier"] in frozen:
            continue
        hand = _said_by_hand(said.get(r["identifier"], ""), r.get("note", ""))
        if hand:
            r = dict(r, note="; ".join([r["note"]] * bool(r.get("note"))
                                       + hand))
        out.append(r)
    return kept + out, extra


def _said_by_hand(note: str, fresh: str) -> list:
    """The parts of a row's old note this pass did not write: neither one of
    its two sentences (`NOTE_STRANDING`, `NOTE_NEAR_TIE`) nor a part of the
    note it writes now, so a restatement neither repeats nor loses them."""
    mine = {p.strip() for p in (fresh or "").split("; ")}
    return [p.strip() for p in (note or "").split("; ")
            if p.strip() and p.strip() not in mine
            and not p.strip().startswith((NOTE_STRANDING, NOTE_NEAR_TIE))]


def write_decisions(path: str, rows: list, extra=()) -> None:
    """Write the proposals, never touching anything else on disk."""
    fields = COLS + [c for c in extra if c not in COLS]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


# ------------------------------------------------------------- the shared end

def index(rows) -> dict:
    """A scan's entry signatures by date: the shape the two content tests read.

    Undated entries are left out, because both tests reach an entry through
    the day it was issued on and an entry without one cannot be found by
    either."""
    by_date = collections.defaultdict(list)
    for date, text in rows:
        if date:
            by_date[date].append(signature(text))
    return dict(by_date)


def catalogue(rows) -> list:
    """A scan's entries as (key, signature), in the order they arrive.

    The other shape, `index`, is what the two content tests read, and it drops
    an entry whose date the scanner never recovered, because both tests reach
    an entry through the day it was issued on. `align` does not: it looks one
    entry's rarest words up in the other scan and never asks the date. So a
    writ whose date is lost can still be found in the other scan, and saying
    so is the whole point of the pass that reads this shape."""
    return [(key, signature(text or "")) for key, text in rows]


def _lazily(build, keep: int = 16):
    """Build a scan's index when it is judged, and keep only the last few.

    Every scan at once is hundreds of thousands of signature sets, and only a
    handful are ever being compared, so the rest are built again rather than
    held. One loader for both modes: they differ in where a scan's entries
    come from, not in how many of them fit in memory."""
    cache: collections.OrderedDict = collections.OrderedDict()

    def load(key):
        if key not in cache:
            cache[key] = build(key)
            while len(cache) > keep:
                cache.popitem(last=False)
        return cache[key]
    return load


def _cost(load):
    """What retiring one scan in favour of another would destroy.

    Asked once per ordered pair, because choosing which scan to keep and
    reporting what retiring the others costs are the same question twice."""
    counted: dict = {}

    def cost(scan, keeper) -> int:
        pair = (scan["identifier"], keeper["identifier"])
        if pair not in counted:
            counted[pair] = strangers(load(scan["at"]), load(keeper["at"]))
        return counted[pair]
    return cost


def judge(scans: list, load, same, quiet: bool = False) -> list:
    """Group the scans by the book they are of, keep one, cost the rest.

    Both modes end here. They differ in where the scans came from and in what
    `same` is allowed to look at, and in nothing else: the same ranking, the
    same choice and the same accounting of what a retirement would lose."""
    cost = _cost(load)
    groups = [choose(g, cost) for g in group(scans, same)]
    evidence = {}
    for g in groups:
        best = g[0]
        for s in g[1:]:
            hit, total = covered(load(s["at"]), load(best["at"]))
            evidence[s["identifier"]] = (
                round(100.0 * hit / total, 1) if total else 0.0,
                cost(s, best))
    # Re-sorted because choosing a keeper can change the span a group is
    # filed under, and the file should read in the same order twice running.
    groups.sort(key=lambda g: (g[0].get("roll", ""), g[0]["span"]))
    if not quiet:
        for n, g in enumerate(groups, start=1):
            best = g[0]
            print(f"  {best.get('roll') or 'vol'} {n}:"
                  f" {best['span'][0]}-{best['span'][1]}  {len(g)} scans,"
                  f" using {best['identifier']}"
                  f" ({best['dated']} dated of {best['entries']})",
                  file=sys.stderr)
    return rows_for(groups, evidence)


# ---------------------------------------------------------------- files mode

def _parse(path: str, reign: str = "auto") -> list:
    """The rows ingesting this file would write, as (date, text)."""
    from etl.aalt.parse_calendar import parse_file
    return [(r.get("entry_date"), r.get("entry_text") or "")
            for r in parse_file(path, reign=reign)]


def probe(path: str, reign: str = "auto") -> dict:
    """What one downloaded scan holds. The parser that would ingest it is the
    one that reports on it, so this is what ingestion would actually yield."""
    try:
        got = tally(_parse(path, reign))
    except Exception as exc:
        got = tally([])
        got["note"] = str(exc)[:80]
        return got
    got["note"] = ""
    return got


def survey(directory: str, roll: str = "", quiet: bool = False) -> list:
    """Every scan in a series directory, marked chosen or superseded."""
    scans = []
    for p in sorted(glob.glob(os.path.join(directory, "*.txt"))):
        got = probe(p)
        got["identifier"] = os.path.splitext(os.path.basename(p))[0]
        got["roll"] = roll
        got["at"] = p
        scans.append(got)
    # Read a second time rather than held: the close rolls are 183MB of text
    # across 64 files, and only the files in a contested group are ever asked.
    return judge(scans, _lazily(lambda p: index(_parse(p))),
                 lambda a, b: overlap(a["span"],
                                      b["span"]) >= SAME_VOLUME_OVERLAP,
                 quiet=quiet)


# ------------------------------------------------------ the two content tests

def covered(a: dict, b: dict) -> tuple:
    """How many of a's dated entries are also in b, matched day by day.

    Day by day because two scans of one page read the same date off the same
    margin, and because comparing every entry with every other entry is a
    hundred million comparisons for a single pair of volumes. It undercounts
    whenever one scan misreads a day; `strangers` measures by how much."""
    hit = total = 0
    for date, sigs in a.items():
        others = b.get(date, ())
        for sig in sigs:
            total += 1
            if any(agreement(sig, o) >= ENTRY_MATCH for o in others):
                hit += 1
    return hit, total


def align(a: list, b: list, rarest: int = 6) -> list:
    """Which entry of a is which entry of b: one writ, read twice.

    Both sides are (key, signature) lists, the keys are the caller's, and what
    comes back is [(a_key, b_key, agreement)] for the entries that could be
    paired. What is absent matters as much: an entry of a that is in no pair
    has no counterpart in b at all, and that is what retiring a scan would
    have destroyed and what `strangers` counts.

    Strict in two ways on purpose.

    The day is ignored, because most of what the day-by-day test misses is the
    same writ filed under a day one scan misread, and this finds it by looking
    a's rarest words up in an index of b instead of trusting either scan's
    arithmetic about dates.

    And each counterpart is spent once. The chancery does repeat itself, and a
    writ enrolled twice stands twice in the printed book; if the other scan
    read that page only once, the second enrolment is not a re-reading of the
    first, and pairing them would say the record repeated itself when it did
    not."""
    sigs = [s for _key, s in b]
    freq: collections.Counter = collections.Counter()
    for sig in sigs:
        freq.update(sig)
    # Rarest first, and the word itself to break the ties. A signature is a
    # set, so without that second term two runs of this pass over the same
    # corpus pick different words and report different costs.
    def rarest_of(sig):
        return sorted(sig, key=lambda w: (freq.get(w, 0), w))[:rarest]

    lookup = collections.defaultdict(list)
    for i, sig in enumerate(sigs):
        for w in rarest_of(sig):
            lookup[w].append(i)
    spent: set = set()
    pairs = []
    for key, sig in a:
        seen = set()
        for w in rarest_of(sig):
            seen.update(lookup.get(w, ()))
        # The closest counterpart, and ties by the caller's order, because
        # these pairings are written into a file a human decides from and into
        # the corpus itself: the same corpus read twice must not be counted
        # two ways or marked two ways, and set order is not the same twice.
        match, score = None, ENTRY_MATCH
        for i in sorted(seen):
            if i in spent:
                continue
            got = agreement(sig, sigs[i])
            if got >= score:
                match, score = i, got
        if match is not None:
            spent.add(match)
            pairs.append((key, b[match][0], score))
    return pairs


def strangers(a: dict, b: dict, rarest: int = 6) -> int:
    """a's entries that b holds no separate copy of, the day ignored.

    The honest cost of retiring a scan, and the count the decisions file
    carries. `align` does the reading; both of its strictnesses are argued
    there, and the pairs it leaves over are these.

    a is spent by day and then as the scan read it, and b is left in the order
    it was read: fixed orders, because two runs over one corpus must not
    report two different costs."""
    held = sum(len(sigs) for sigs in a.values())
    left = [((date, i), sig) for date in sorted(a)
            for i, sig in enumerate(a[date])]
    right = list(enumerate(s for sigs in b.values() for s in sigs))
    return held - len(align(left, right, rarest))


# --------------------------------------------------------------- corpus mode

def population(source: str) -> tuple:
    """The sources one survey judges together: every OCR source when `source`
    is one of them, and otherwise that source alone."""
    return OCR_SOURCES if source in OCR_SOURCES else (source,)


def comparable(a, b) -> bool:
    """Whether a volume of source a can be a second scan of one of source b."""
    return a == b or (a in OCR_SOURCES and b in OCR_SOURCES)


def probe_corpus(conn, source: str = "ia") -> list:
    """Every ingested volume of `source`'s population, with the figures --dir
    takes from a file taken instead from the rows the ingest actually wrote.

    Each scan carries the source most of its entries came from, which is what
    `_same_book` asks before it reads a word."""
    sources = population(source)
    marks = ",".join("?" * len(sources))
    scans = []
    vols = conn.execute(
        "SELECT v.id, v.volume_code, (SELECT e.source FROM entries e"
        f" WHERE e.volume_id = v.id AND e.source IN ({marks})"
        " GROUP BY e.source ORDER BY COUNT(*) DESC, e.source LIMIT 1)"
        " FROM volumes v WHERE EXISTS (SELECT 1 FROM entries e"
        f" WHERE e.volume_id = v.id AND e.source IN ({marks}))"
        " ORDER BY v.volume_code", sources + sources).fetchall()
    for vid, code, own in [(r[0], r[1], r[2]) for r in vols]:
        got = tally(conn.execute(
            "SELECT entry_date, entry_text FROM entries WHERE volume_id = ?",
            (vid,)))
        got.update({"identifier": code, "at": vid, "source": own,
                    "roll": code.split("/")[0] if "/" in code else "",
                    "note": ""})
        scans.append(got)
    return scans


def _same_book(load, quiet: bool = True):
    """The --db test of sameness: years shortlist it, the text decides it."""
    def same(a, b) -> bool:
        # The REF transcription and the OCR of the same volume are two
        # readings deliberately kept side by side, and comparing them is the
        # point of holding both: never a duplicate. Two OCR sources are two
        # scans like any other pair (`OCR_SOURCES`).
        if not comparable(a.get("source"), b.get("source")):
            return False
        # Years are the shortlist and nothing more: two scans of one book must
        # at least land on the same decades, and this spares reading the text
        # of every pair of volumes in the corpus. A scan whose dates are all
        # wrong escapes here, and its text is unusable anyway.
        if overlap(a["span"], b["span"]) <= 0:
            return False
        # Both ways round, because a fragment can sit wholly inside a full
        # scan while holding a twentieth of it: 522 entries of
        # `calendarclosero00offigoog` are 79% inside `calendarofcloser04grea`
        # and 12% of it, and one direction alone would miss that.
        ha, ta = covered(load(a["at"]), load(b["at"]))
        hb, tb = covered(load(b["at"]), load(a["at"]))
        share = max(ha / ta if ta else 0.0, hb / tb if tb else 0.0)
        if not quiet and share >= SAME_BOOK_COVERAGE:
            print(f"  {a['identifier']} and {b['identifier']}:"
                  f" {share:.1%} of one is in the other", file=sys.stderr)
        return share >= SAME_BOOK_COVERAGE
    return same


def survey_corpus(conn, source: str = "ia", quiet: bool = False) -> list:
    """Every ingested volume, grouped by the book it is a scan of."""
    load = _lazily(lambda vid: index(conn.execute(
        "SELECT entry_date, entry_text FROM entries WHERE volume_id = ?",
        (vid,))))
    return judge(probe_corpus(conn, source), load,
                 _same_book(load, quiet=quiet), quiet=quiet)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.pickscan", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", help="directory of downloaded *.txt scans")
    ap.add_argument("--db", help="ingested corpus to judge instead")
    ap.add_argument("--source", default="ia",
                    help="which source's volumes --db judges: ia, uiowa and"
                         " hathitrust are judged together, ref alone")
    ap.add_argument("--roll", default="")
    ap.add_argument("--out", default=None)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    if bool(args.dir) == bool(args.db):
        ap.error("give exactly one of --dir (files) or --db (ingested corpus)")

    others = set()
    if args.dir:
        rows = survey(args.dir, args.roll, quiet=args.quiet)
    else:
        from etl.db import connect
        # Read-only: this pass proposes, and a proposal has no business
        # holding a write lock on the corpus the site is serving.
        conn = connect(args.db, readonly=True)
        rows = survey_corpus(conn, args.source, quiet=args.quiet)
        # The corpus's volumes this run did not survey: another
        # population's, whose rows in the file are that run's
        # (merge_decisions).
        others = {c for (c,) in conn.execute(
            "SELECT volume_code FROM volumes WHERE volume_code IS NOT NULL")}
        others -= {r["identifier"] for r in rows}

    keep, drop = chosen(rows), retired(rows)
    if args.out:
        # The summary reports what THIS pass found; the file also carries
        # whatever a human has already settled, which is not this pass's news.
        merged, extra = merge_decisions(args.out, rows, keep=others)
        write_decisions(args.out, merged, extra)
    lost = sum(int(r["entries"] or 0) for r in drop)
    alone = sum(int(r["unmatched"] or 0) for r in drop)
    print(f"{len(rows)} scans of {len(keep)} books"
          + ("" if args.dir else
             f", judged together: {', '.join(population(args.source))}")
          + (f" -> {args.out}" if args.out else ""), file=sys.stderr)
    if drop:
        print(f"{len(drop)} scans proposed for retirement, holding {lost:,}"
              f" entries", file=sys.stderr)
        if any(r["unmatched"] != "" for r in drop):
            print(f"  of which {alone:,} have no counterpart in the scan that"
                  f" supersedes them", file=sys.stderr)
    print("nothing has been deleted: these are proposals", file=sys.stderr)
    for ident in keep:
        print(ident)
    return 0


if __name__ == "__main__":
    sys.exit(main())
