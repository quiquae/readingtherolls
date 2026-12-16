#!/usr/bin/env python3
"""Make one entry lead to the entries that belong with it.

`etl.duplicates` finds pairs of entries whose TEXT is near-identical. That is a
finding about ink, not about the chancery, and on this corpus most of it is the
Archive holding the same printed book twice: of the 29,717 pairs it found,
26,797 join two scans of one book and 2,289 join one printed page fetched
twice. Shown to a reader as "related enrolments", those are worse than no link
at all, because they promise a second act and deliver the same one.

This module is the judge. It does three things and nothing else.

1. **It separates a repetition from a re-reading.** Two entries are one act
   read twice, not two acts, when their volumes are two scans of one printed
   book (`etl.aalt.pickscan`'s own test and threshold, so this layer and the
   scan-picking layer cannot disagree about what a duplicate scan is), or when
   their source files are one page-range fetched twice, or when they carry the
   same day and month and differ only in the year (a regnal year read two ways
   off one margin). What survives is chancery repeating itself, and it is named
   in a reader's words: enrolled twice on the same roll, in two volumes of one
   series, or on two different rolls. What cannot be told apart is not claimed:
   it goes to a review CSV instead.

2. **It follows the citations.** The Calendars are full of entries that name
   the earlier instrument they act on: "Inspeximus and confirmation of letters
   patent dated 13 June, 28 Edward I". The date is resolvable
   (`etl.aalt.reigns`), the series is named, and the earlier act is usually in
   the corpus. Those links carry the quoted words they were read from, so a
   reader can check them against the roll.

3. **It sweeps for breakage.** `entry_links` joins one entry id to another and
   a reparse invalidates all of it. The sweep looks for dangling ends, for
   links whose stored evidence the entries no longer contain, and for citation
   links whose target has moved off the date it was chosen for.

    python3 -m etl.entrylinks data/rolls.db            # judge + cite + sweep
    python3 -m etl.entrylinks data/rolls.db --sweep    # sweep only
    python3 -m etl.entrylinks data/rolls.db --sweep --fix

Deterministic and offline. Idempotent: each pass owns its rows and rebuilds
them. Read `docs/ENTRY_LINKS.md` for the measured shape of the layer.
"""
from __future__ import annotations

import argparse
import collections
import csv
import math
import os
import re
import sqlite3
import sys
import time

from etl.aalt.reigns import reign_year
# ONE definition of "these two volumes are the same printed book". The scan
# picker measures it to retire a duplicate scan; this module measures it to
# refuse to call one act two. A second opinion here would let the site show a
# repetition the scan picker is about to delete.
from etl.aalt.pickscan import SAME_BOOK_COVERAGE, covered, signature
from etl.db import connect as db_connect, table_exists
from etl.duplicates import CMP_CAP, ensure_schema, tokenize
from etl.jdate import is_valid, iso
from etl.textnorm import dehyphenate, normalize_for_match
# The three words this project already grades an identification with. A machine
# pass may write the two below "confirmed" and no more.
from etl.kinship import MACHINE_TIERS

# --- tuning knobs (kept together, like the match gates in etl.duplicates) ----
# A shared word only tells two entries apart if it is not in everything. 400 is
# where the reading stopped going wrong: at 1,200 a confirmation of a justices'
# commission matched a grant to a mason on the strength of "everything" and
# "relating", and both of those sit above 400.
CITE_MAX_DF = 400
# One word is enough on its own only when it is a name: "trewyn", "landilik",
# "bustrop". Above this a lone match is a coincidence and two are wanted.
CITE_SOLO_DF = 100
# A rival target this close to the winner makes the citation ambiguous, and the
# link says "possible" rather than "probable".
CITE_CLEAR_RATIO = 1.5
# Two candidates this alike are one printed act read by two scans, not two
# rival readings of the citation, so they do not make it ambiguous.
COPY_JACCARD = 0.6

# What a link is FOR, in the words the calendars use. The first three come from
# etl.duplicates and describe how alike two enrolments are; the rest describe
# what a later entry does to an earlier one.
REPETITION_KINDS = ("duplicate", "rewrite", "reissue")
CITATION_KINDS = ("confirmation", "exemplification", "revocation", "recital")
LINK_KINDS = REPETITION_KINDS + CITATION_KINDS

# Where a repetition sits, which is what makes it mean something different.
SCOPES = ("same_roll", "same_series", "across_series")
SCOPE_WORDS = {
    "same_roll": "enrolled twice on the same roll",
    "same_series": "the same act in two volumes of one series",
    "across_series": "the same act on two different rolls",
}

BUILT_BY_REPETITION = "repetition"
BUILT_BY_CITATION = "citation"


# ---------------------------------------------------------------------------
# One act read twice, or one act done twice?
# ---------------------------------------------------------------------------

def _by_date(conn: sqlite3.Connection, sql: str, params: tuple) -> dict:
    """{entry_date: [signature, ...]} for the rows the query returns, which is
    the shape `pickscan.covered` compares."""
    out: collections.defaultdict = collections.defaultdict(list)
    for date, text in conn.execute(sql, params):
        out[date].append(signature(text))
    return dict(out)


def same_book_volumes(conn: sqlite3.Connection) -> set:
    """Volume-id pairs (both orders) that are two readings of ONE printed book.

    Shortlisted by the near-identical pairs already found: two volumes with no
    matching entry between them cannot be one book, and this spares reading the
    text of every pair in the corpus. Judged by `pickscan.covered` at
    `SAME_BOOK_COVERAGE`.

    Unlike the scan picker, this does NOT exempt pairs from different sources.
    The REF transcription and our OCR of one printed volume are deliberately
    kept side by side, and for the scan picker that makes them not duplicates;
    for a reader they are still the same page twice, and 14,040 of the links on
    this corpus were exactly that."""
    pairs = conn.execute(
        "SELECT a.volume_id, b.volume_id FROM entry_links l"
        " JOIN entries a ON a.id = l.entry_id JOIN entries b ON b.id = l.other_id"
        " WHERE a.volume_id <> b.volume_id GROUP BY 1, 2").fetchall()
    cache: collections.OrderedDict = collections.OrderedDict()

    def load(vid):
        if vid not in cache:
            cache[vid] = _by_date(
                conn, "SELECT entry_date, entry_text FROM entries"
                " WHERE volume_id = ? AND entry_date IS NOT NULL"
                " AND entry_date <> ''", (vid,))
            while len(cache) > 16:      # a handful are ever compared at once
                cache.popitem(last=False)
        return cache[vid]

    same = set()
    for va, vb in pairs:
        a, b = load(va), load(vb)
        ha, ta = covered(a, b)
        hb, tb = covered(b, a)
        share = max(ha / ta if ta else 0.0, hb / tb if tb else 0.0)
        if share >= SAME_BOOK_COVERAGE:
            same |= {(va, vb), (vb, va)}
    return same


def refetched_files(conn: sqlite3.Connection) -> set:
    """(volume_id, file_a, file_b) pairs (both orders) that are ONE printed
    page-range fetched twice.

    Counted rather than measured day by day, because the day-by-day test is
    exactly what fails here: the two fetches were parsed under different regnal
    headings, so their dates disagree and a date-keyed comparison finds nothing
    in common between two files that are word-for-word the same. More than one
    matching entry between two files of one volume is a re-fetch; the chancery
    enrolling one act twice leaves a single match, not a run of them."""
    out = set()
    for v, fa, fb, n in conn.execute(
            "SELECT a.volume_id, a.source_file, b.source_file, COUNT(*)"
            " FROM entry_links l JOIN entries a ON a.id = l.entry_id"
            " JOIN entries b ON b.id = l.other_id"
            " WHERE a.volume_id = b.volume_id AND a.source_file <> b.source_file"
            " GROUP BY 1, 2, 3"):
        if n > 1:
            out |= {(v, fa, fb), (v, fb, fa)}
    return out


def judge(row, same_book: set, refetched: set) -> tuple:
    """(scope, confidence, note) for one near-identical pair, or
    (None, None, reason) when it is a re-reading or cannot be told apart.

    Never guesses. A pair that could be either is reported, not published."""
    va, vb = row["va"], row["vb"]
    if va != vb:
        if (va, vb) in same_book:
            return None, None, "two scans of one printed book"
        scope = "same_series" if row["ra"] == row["rb"] else "across_series"
    else:
        if row["fa"] != row["fb"] and (va, row["fa"], row["fb"]) in refetched:
            return None, None, "one printed page fetched twice"
        scope = "same_roll"

    da, db = row["da"], row["db"]
    if not (da and db):
        return None, None, "one side undated, so the two dates cannot be compared"
    if da == db:
        # Same date and same words is what one act read twice looks like. Only
        # the printed edition's own marker can tell us the chancery really did
        # enrol it twice on one day.
        if not row["editor_attested"]:
            return None, None, "same date and the edition does not mark a second enrolment"
        return scope, "probable", (
            "The printed edition marks one of these "
            "'vacated because otherwise', its own note that the instrument "
            "was enrolled twice.")
    if da[4:] == db[4:]:
        # Same day and month, different year: one printed entry whose regnal
        # year was read two ways, not an act repeated on its own anniversary.
        return None, None, "same day and month, different year, so one date is a misreading"
    if va == vb:
        return scope, "probable", (
            f"The same act on two dates in one volume: {da} and {db}. "
            "The chancery re-entered it; the roll carries both.")
    return scope, "possible", (
        f"The same act on two dates, {da} and {db}, in two volumes. "
        "Two enrolments unless one volume's date is a misreading.")


def judge_repetitions(conn: sqlite3.Connection, quiet: bool = False,
                      review_path: str | None = None) -> dict:
    """Grade every near-identical pair `etl.duplicates` found, keep the ones
    that are the chancery repeating itself, and take the rest out of the table.

    The ones taken out are written to `review_path` with the reason, so the
    exclusion is inspectable and both entries stay reachable.

    Run twice without re-running the similarity pass and the second run has
    little left to judge and a much shorter same-book list, because the pairs
    that built that list are the ones it removed. The verdicts are unchanged;
    only the log is quieter. Re-run `etl.duplicates` first for a real re-judge."""
    t0 = time.time()
    say = (lambda *a: None) if quiet else (lambda *a: print(*a, flush=True))
    ensure_schema(conn)
    same_book = same_book_volumes(conn)
    refetched = refetched_files(conn)
    say(f"[entrylinks] {len(same_book) // 2} volume pairs are one printed book;"
        f" {len(refetched) // 2} file pairs are one page fetched twice")

    rows = conn.execute(
        "SELECT l.id, l.kind, l.similarity, l.editor_attested,"
        " a.volume_id AS va, b.volume_id AS vb, a.slug AS sa, b.slug AS sb,"
        " a.source_file AS fa, b.source_file AS fb,"
        " a.entry_date AS da, b.entry_date AS db,"
        " va.roll_type_id AS ra, vb.roll_type_id AS rb,"
        " va.volume_code AS vca, vb.volume_code AS vcb"
        " FROM entry_links l"
        " JOIN entries a ON a.id = l.entry_id JOIN entries b ON b.id = l.other_id"
        " JOIN volumes va ON va.id = a.volume_id"
        " JOIN volumes vb ON vb.id = b.volume_id"
        " WHERE l.kind IN (?, ?, ?)", REPETITION_KINDS).fetchall()

    kept, dropped, reasons = [], [], collections.Counter()
    for r in rows:
        scope, conf, note = judge(r, same_book, refetched)
        if scope is None:
            reasons[note] += 1
            dropped.append((r, note))
        else:
            kept.append((r["id"], scope, conf,
                         f"{SCOPE_WORDS[scope].capitalize()}. {note}"))

    conn.executemany(
        "UPDATE entry_links SET scope = ?, confidence = ?, note = ?,"
        " built_by = ? WHERE id = ?",
        [(s, c, n, BUILT_BY_REPETITION, i) for i, s, c, n in kept])
    conn.executemany("DELETE FROM entry_links WHERE id = ?",
                     [(r["id"],) for r, _ in dropped])
    conn.commit()

    if review_path:
        with open(review_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["entry_slug", "other_slug", "volume", "other_volume",
                        "entry_date", "other_date", "similarity", "reason"])
            for r, why in dropped:
                w.writerow([r["sa"], r["sb"], r["vca"], r["vcb"],
                            r["da"] or "", r["db"] or "", r["similarity"], why])

    by_scope = collections.Counter(s for _i, s, _c, _n in kept)
    stats = {"examined": len(rows), "repetitions": len(kept),
             "set_aside": len(dropped), "reasons": dict(reasons),
             "seconds": round(time.time() - t0, 1),
             **{s: by_scope.get(s, 0) for s in SCOPES}}
    say(f"[entrylinks] {stats['repetitions']:,} repetitions kept of "
        f"{stats['examined']:,} near-identical pairs "
        f"(same roll {stats['same_roll']:,} · same series "
        f"{stats['same_series']:,} · across series {stats['across_series']:,});"
        f" {stats['set_aside']:,} set aside")
    for why, n in reasons.most_common():
        say(f"             {n:>7,}  {why}")
    return stats


# ---------------------------------------------------------------------------
# "…of letters patent dated 13 June, 28 Edward I"
# ---------------------------------------------------------------------------

_MONTHS = {m: i + 1 for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}
_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?"
          r"|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?"
          r"|Nov(?:ember)?|Dec(?:ember)?)")
# The king's name as the scans render it: "Edward", "Edw.", and the OCR's
# "Edwaid"; the ordinal that follows scatters worse, and is read separately.
# John's years carry no ordinal at all ("28 November, 2 John"); every other
# king must be followed by one, which also keeps "Edwai" (Edward I, the numeral
# run into the name) from swallowing its own numeral. Five groups, the five
# arguments of `citation_date`: etl.pagecites reads its footnote dates as
# citation_date(*CITE_RE.groups()) too.
_KING = r"(?:Edw[a-z]{0,4}|Hen[a-z]{0,2}|Ric[a-z]{0,5})"
_ORDINAL = r"[IVXLlT1]{1,5}"
CITE_RE = re.compile(
    rf"\b(\d{{1,2}})\s+({_MONTH})\b[.,\s]*(?:in\s+the\s+)?"
    rf"(\d{{1,3}})\s+({_KING}(?=\.?\s*{_ORDINAL}\b)|John)\.?\s*"
    rf"({_ORDINAL})?\b", re.I)
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7}
_REIGN = {("edw", 1): "edw1", ("edw", 2): "edw2", ("edw", 3): "edw3",
          ("edw", 4): "edw4", ("hen", 3): "hen3", ("hen", 4): "hen4",
          ("hen", 5): "hen5", ("hen", 6): "hen6", ("hen", 7): "hen7",
          ("ric", 2): "ric2", ("ric", 3): "ric3"}

# The instrument must be NAMED for the date to be a citation at all. An
# inquisition prints "Writ, 20 August, 23 Edward III", which is the record's
# own writ, not a reference to an earlier enrolment, and reading it as one put
# a 1368 inquisition on a 1334 close-roll order about somebody else's dower.
INSTRUMENT_RE = re.compile(
    r"\bletters\s+patent\b|\bpatent\s+roll\b|\bletters\s+close\b"
    r"|\bclose\s+roll\b|\bcharter\b|\bfine\s+roll\b", re.I)
_SERIES_OF = ((r"letters\s+patent|patent\s+roll", "patent"),
              (r"letters\s+close|close\s+roll", "close"),
              (r"charter", "charter"), (r"fine\s+roll", "fine"))
INSTRUMENT_WINDOW = 70          # chars before the date the instrument may sit in

# What the citing entry DOES to the act it cites, read from the words in front
# of the citation. Order matters: the first match wins, so "inspeximus and
# confirmation" is a confirmation and not a bare recital.
_RELATION_OF = (
    (r"inspeximus|inspexirnus|jnsperimus|anspeximus|inspezimus"
     r"|confirm|ratif", "confirmation"),
    (r"exemplif|exxemplif|tenour of the enrolment", "exemplification"),
    (r"revok|revocation|surrender|vacated|cancel|annul", "revocation"),
)
RELATION_WINDOW = 160           # chars before the date the verb may sit in
RELATION_WORDS = {
    "confirmation": ("Confirms", "Confirmed by"),
    "exemplification": ("An official copy of", "Copied out again by"),
    "revocation": ("Revokes or replaces", "Revoked or replaced by"),
    "recital": ("Recites", "Recited by"),
}


def _numeral(ordinal: str | None) -> int | None:
    """A reign's ordinal as the scans print it. They read I as 1 and as l, and
    beside a real I as T ("Edward IT", "Edward ITI"); a T alone is never read,
    because guessing at a numeral is how a date gets fabricated."""
    o = (ordinal or "").lower().replace("l", "i").replace("1", "i")
    if "t" in o:
        if "i" not in o:
            return None
        o = o.replace("t", "i")
    return _ROMAN.get(o)


def citation_date(day: str, month: str, regnal: str, king: str,
                  ordinal: str | None) -> str | None:
    """ISO date for a regnal citation, or None when it cannot be read.

    The reign's own span is the guard (`etl.aalt.reigns.reign_year`): "88
    Edward III" is a misread 38 and yields nothing rather than a year Edward
    III never saw."""
    m = _MONTHS.get(month[:3].lower())
    if king[:3].lower() == "joh":
        reign = "john"
    else:
        rom = _numeral(ordinal)
        reign = _REIGN.get((king[:3].lower(), rom)) if rom else None
    if not (m and reign):
        return None
    # The citation prints its own day, so the accession anniversary can be
    # applied exactly. Without it, a citation falling in the accession month
    # was thrown a calendar year back, and a cited date is what joins one
    # entry to another: a year out here links a writ to the wrong writ.
    try:
        d = int(day)
    except (TypeError, ValueError):
        return None
    year = reign_year(reign, int(regnal), m, d)
    if not year:
        return None
    return iso(year, m, d) if is_valid(year, m, d) else None


def citations_in(text: str):
    """Every dated citation of a named instrument in one entry.

    Yields (quoted_text, iso_date, series, relation, position), the position
    in the text with line-break hyphens rejoined ("28 No- vember")."""
    text = dehyphenate(text or "")
    for m in CITE_RE.finditer(text):
        head = text[max(0, m.start() - INSTRUMENT_WINDOW):m.start()]
        instrument = None
        for hit in INSTRUMENT_RE.finditer(head):     # the nearest one governs
            instrument = hit
        if not instrument:
            continue
        date = citation_date(*m.groups())
        if not date:
            continue
        series = next((s for pat, s in _SERIES_OF
                       if re.search(pat, instrument.group(0), re.I)), None)
        lead = text[max(0, m.start() - RELATION_WINDOW):m.start()].lower()
        relation = next((r for pat, r in _RELATION_OF
                         if re.search(pat, lead)), "recital")
        yield m.group(0), date, series, relation, m.start()


def _jaccard(a: frozenset, b: frozenset) -> float:
    both = len(a & b)
    return both / (len(a) + len(b) - both) if both else 0.0


def _similarity(conn: sqlite3.Connection, keys) -> dict:
    """{(entry_id, other_id): text similarity} for the pairs given, measured
    the way `etl.duplicates` measures it so the one column means one thing."""
    from difflib import SequenceMatcher
    want = {i for k in keys for i in k[:2]}
    text = {eid: normalize_for_match(t or "")[:CMP_CAP] for eid, t in
            conn.execute("SELECT id, entry_text FROM entries")
            if eid in want}
    return {(a, b): round(SequenceMatcher(None, text.get(a, ""), text.get(b, ""),
                                          autojunk=False).ratio(), 4)
            for a, b, _kind in keys}


class _People:
    """The resolved people an entry names, read when a citation asks: one
    citation compares a handful of entries, never the whole layer. Empty
    where the corpus has no people layer."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.ok = table_exists(conn, "entry_persons")
        self.named = self.ok and table_exists(conn, "persons")
        self._of: dict = {}
        self._df: dict = {}

    def of(self, eid: int) -> frozenset:
        if not self.ok:
            return frozenset()
        if eid not in self._of:
            self._of[eid] = frozenset(r[0] for r in self.conn.execute(
                "SELECT person_id FROM entry_persons WHERE entry_id = ?", (eid,)))
        return self._of[eid]

    def df(self, pid: int) -> int:
        """How many entries name this person: a person's document frequency,
        held to the same ceiling as a word's."""
        if pid not in self._df:
            self._df[pid] = self.conn.execute(
                "SELECT COUNT(DISTINCT entry_id) FROM entry_persons"
                " WHERE person_id = ?", (pid,)).fetchone()[0]
        return self._df[pid]

    def name(self, pid: int) -> str:
        if not self.named:
            return ""
        row = self.conn.execute(
            "SELECT COALESCE(display_name, canonical_name) FROM persons"
            " WHERE id = ?", (pid,)).fetchone()
        return (row[0] or "") if row else ""


def link_citations(conn: sqlite3.Connection, quiet: bool = False) -> dict:
    """Resolve each citation to the entry it names and write the links.

    The gates, in order: the instrument must be named, the date must resolve
    inside its reign, the cited act must be EARLIER than the entry citing it
    (chancery cites backwards, and this is also what keeps a scan's twin out:
    a twin carries this entry's own date, never the date printed inside it),
    the candidate must be in the series the citation names, and it must share
    words distinctive enough to be evidence, or a resolved person both name."""
    t0 = time.time()
    say = (lambda *a: None) if quiet else (lambda *a: print(*a, flush=True))
    ensure_schema(conn)
    series_id = {code: rid for rid, code in conn.execute(
        "SELECT id, code FROM roll_types")}

    # What etl.textclass says is not a record (a charter's dating line split
    # off as "Eastwood. 28 27 26.", a preface) is never the act a citation
    # names, however well its one place-name matches.
    not_record = set()
    if table_exists(conn, "entry_text_class"):
        not_record = {r[0] for r in conn.execute(
            "SELECT entry_id FROM entry_text_class WHERE text_class <> 'record'")}

    toks: dict[int, frozenset] = {}
    by_date: collections.defaultdict = collections.defaultdict(list)
    roll_of: dict[int, int] = {}
    df: collections.Counter = collections.Counter()
    for eid, date, rid, text in conn.execute(
            "SELECT e.id, e.entry_date, v.roll_type_id, e.entry_text"
            " FROM entries e JOIN volumes v ON v.id = e.volume_id"):
        ts = tokenize(text or "")
        toks[eid] = ts
        df.update(ts)
        roll_of[eid] = rid
        if date and eid not in not_record:
            by_date[date].append(eid)
    n_entries = len(toks)
    say(f"[entrylinks] {n_entries:,} entries read for citation matching")
    idf = {t: math.log(n_entries / n) for t, n in df.items()}
    people = _People(conn)

    links: dict[tuple, tuple] = {}
    counts: collections.Counter = collections.Counter()
    for eid, date, text in conn.execute(
            "SELECT id, entry_date, entry_text FROM entries"
            " WHERE entry_text LIKE '%letters patent%'"
            " OR entry_text LIKE '%patent roll%'"
            " OR entry_text LIKE '%letters close%'"
            " OR entry_text LIKE '%close roll%'"
            " OR entry_text LIKE '%charter%'"
            " OR entry_text LIKE '%fine roll%'").fetchall():
        if not date or not toks.get(eid):
            continue
        for quoted, cited, series, relation, _pos in citations_in(text):
            counts["citations"] += 1
            if cited >= date:
                counts["not earlier than the entry citing it"] += 1
                continue
            rid = series_id.get(series)
            if rid is None:
                counts["names a series the corpus does not hold"] += 1
                continue
            cands = [x for x in by_date.get(cited, ())
                     if x != eid and roll_of[x] == rid]
            if not cands:
                counts["nothing in that series on that date"] += 1
                continue
            scored = []
            for x in cands:
                shared = [t for t in (toks[eid] & toks[x]) if df[t] <= CITE_MAX_DF]
                # A resolved person both entries name is a name, so it carries a
                # citation alone ("to William Cousin", where "cousin" is in
                # 1,102 entries); like a word, one in everything does not.
                both = [p for p in people.of(eid) & people.of(x)
                        if 0 < people.df(p) <= CITE_MAX_DF]
                if not shared and not both:
                    continue
                # One word carries a citation only when it is a name.
                words_carry = bool(shared) and (
                    len(shared) >= 2 or min(df[t] for t in shared) <= CITE_SOLO_DF)
                if not both and not words_carry:
                    continue
                by_words = sum(idf[t] for t in shared)
                score = by_words + sum(math.log(n_entries / people.df(p))
                                       for p in both)
                scored.append((score, x, shared, both,
                               by_words if words_carry else None))
            if not scored:
                counts["no distinctive word in common"] += 1
                continue
            scored.sort(key=lambda s: (-s[0], s[1]))
            best = scored[0]
            rivals = [s for s in scored[1:]
                      if _jaccard(toks[s[1]], toks[best[1]]) < COPY_JACCARD]
            clear = not rivals or best[0] >= rivals[0][0] * CITE_CLEAR_RATIO
            # Words alone would have chosen another act. People were right in 9
            # of 14 such pairs read, so they keep the choice, but a disagreement
            # is never called probable.
            worded = [s for s in scored if s[4] is not None]
            if worded:
                w = min(worded, key=lambda s: (-s[4], s[1]))
                if (w[1] != best[1] and _jaccard(toks[w[1]], toks[best[1]])
                        < COPY_JACCARD):
                    clear = False
                    counts["words and people point at different acts"] += 1
            other = best[1]
            a, b = (eid, other) if eid < other else (other, eid)
            words = sorted(set(best[2]), key=lambda t: (df[t], t))[:8]
            forward, back = RELATION_WORDS[relation]
            note = (f"{forward if a == eid else back} the act this entry cites"
                    f" as “{quoted}”, enrolled {cited}.")
            names = sorted(n for n in (people.name(p) for p in best[3]) if n)
            if names:
                note += f" Both name {', '.join(names)}."
                if not words:
                    # The sweep re-reads evidence in the text, so a person's
                    # evidence is the words of their name the entries print.
                    words = sorted({t for n in names for t in tokenize(n)}
                                   & (toks[eid] | toks[other]))[:8]
                    counts["linked through a person both name"] += 1
            links[(a, b, relation)] = (
                len(best[2]), ", ".join(words),
                "entry_cites_other" if a == eid else "other_cites_entry",
                "probable" if clear else "possible", note)
            counts["linked"] += 1

    # How much text the two share. A confirmation is a summary of the act it
    # confirms, so this is low and SHOULD be: it is recorded because every
    # reader of this table expects a similarity, and because a citation link
    # that turns out to be near-identical text is a re-reading in disguise.
    sim = _similarity(conn, list(links))

    conn.execute("DELETE FROM entry_links WHERE built_by = ?", (BUILT_BY_CITATION,))
    conn.executemany(
        "INSERT OR IGNORE INTO entry_links (entry_id, other_id, kind,"
        " similarity, shared_rare, evidence, method, direction, confidence,"
        " note, built_by) VALUES (?,?,?,?,?,?,'regnal_date_citation',?,?,?,?)",
        [(a, b, kind, sim.get((a, b)), shared, ev, direction, conf, note,
          BUILT_BY_CITATION)
         for (a, b, kind), (shared, ev, direction, conf, note)
         in sorted(links.items())])
    conn.commit()

    by_conf = collections.Counter(v[3] for v in links.values())
    by_kind = collections.Counter(k[2] for k in links)
    stats = {"links": len(links), "seconds": round(time.time() - t0, 1),
             "unresolved": dict(counts),
             **{c: by_conf.get(c, 0) for c in MACHINE_TIERS},
             **{k: by_kind.get(k, 0) for k in CITATION_KINDS}}
    say(f"[entrylinks] {stats['links']:,} citation links "
        f"(probable {stats['probable']:,} · possible {stats['possible']:,};"
        f" confirmation {stats['confirmation']:,} · exemplification "
        f"{stats['exemplification']:,} · revocation {stats['revocation']:,} · "
        f"recital {stats['recital']:,}) | {stats['seconds']}s")
    for why, n in counts.most_common():
        if why not in ("citations", "linked"):
            say(f"             {n:>7,}  {why}")
    return stats


# ---------------------------------------------------------------------------
# The sweep
# ---------------------------------------------------------------------------

def sweep(conn: sqlite3.Connection, fix: bool = False) -> dict:
    """Every way this layer can be broken, counted, and optionally repaired.

    `entry_links` and `entries.like_of_entry_id` both join one entry id to
    another, so a reparse invalidates them wholesale and nothing complains:
    SQLite does not enforce the references, and a link to a row that no longer
    exists simply vanishes from a JOIN. The last check is the one a foreign key
    could never make: whether the entries still SAY what the link was built
    from."""
    found: dict[str, dict] = {}

    def check(name: str, sql: str, cure: str | None, words: str) -> None:
        n = conn.execute(f"SELECT COUNT(*) FROM ({sql})").fetchone()[0]
        found[name] = {"count": n, "note": words, "repaired": 0}
        if n and fix and cure:
            conn.execute(cure)
            found[name]["repaired"] = n

    if not table_exists(conn, "entry_links"):
        return {"entry_links": {"count": 0, "note": "no entry_links table;"
                                " run etl.duplicates then etl.entrylinks",
                                "repaired": 0}}

    check("dangling_entry_id",
          "SELECT l.id FROM entry_links l LEFT JOIN entries e ON e.id = l.entry_id"
          " WHERE e.id IS NULL",
          "DELETE FROM entry_links WHERE entry_id NOT IN (SELECT id FROM entries)",
          "links whose first entry no longer exists")
    # etl.db.PARENT_OF knows entry_id points at entries; it does not know that
    # other_id does, so the shared orphan sweep sees only half of every link.
    check("dangling_other_id",
          "SELECT l.id FROM entry_links l LEFT JOIN entries e ON e.id = l.other_id"
          " WHERE e.id IS NULL",
          "DELETE FROM entry_links WHERE other_id NOT IN (SELECT id FROM entries)",
          "links whose second entry no longer exists")
    check("self_or_reversed",
          "SELECT id FROM entry_links WHERE entry_id >= other_id",
          "DELETE FROM entry_links WHERE entry_id >= other_id",
          "links pointing at themselves or stored the wrong way round")
    kinds = ", ".join(f"'{k}'" for k in LINK_KINDS)
    check("unknown_kind",
          f"SELECT id FROM entry_links WHERE kind NOT IN ({kinds})",
          f"DELETE FROM entry_links WHERE kind NOT IN ({kinds})",
          "links of a kind this layer does not define")
    tiers = ", ".join(f"'{t}'" for t in MACHINE_TIERS)
    check("unknown_confidence",
          f"SELECT id FROM entry_links WHERE confidence IS NOT NULL"
          f" AND confidence NOT IN ({tiers})",
          None,
          "links graded with a word outside possible/probable")
    check("similarity_out_of_range",
          "SELECT id FROM entry_links WHERE similarity IS NOT NULL"
          " AND (similarity < 0 OR similarity > 1)",
          None, "links whose similarity is not between 0 and 1")
    check("unexplained",
          "SELECT id FROM entry_links WHERE COALESCE(note, '') = ''"
          " AND COALESCE(evidence, '') = ''",
          None, "links that carry neither a reason nor any evidence")

    if "like_of_entry_id" in {r[1] for r in conn.execute(
            "PRAGMA table_info(entries)")}:
        check("dangling_like_base",
              "SELECT e.id FROM entries e LEFT JOIN entries b"
              " ON b.id = e.like_of_entry_id"
              " WHERE e.like_of_entry_id IS NOT NULL AND b.id IS NULL",
              "UPDATE entries SET like_of_entry_id = NULL WHERE"
              " like_of_entry_id IS NOT NULL AND like_of_entry_id NOT IN"
              " (SELECT id FROM entries)",
              "'the like' entries whose base grant no longer exists")
        check("like_base_crosses_volume",
              "SELECT e.id FROM entries e JOIN entries b"
              " ON b.id = e.like_of_entry_id WHERE b.volume_id <> e.volume_id",
              None, "'the like' entries resolved to a base in another volume")

    # A citation link was chosen because its target sat on the date the citing
    # entry names. If a later pass moved that date, the reason is gone even
    # though both ids are still alive.
    check("citation_target_moved",
          "SELECT l.id FROM entry_links l"
          " JOIN entries a ON a.id = l.entry_id"
          " JOIN entries b ON b.id = l.other_id"
          f" WHERE l.built_by = '{BUILT_BY_CITATION}'"
          " AND l.note NOT LIKE '%' || COALESCE("
          "   CASE WHEN l.direction = 'entry_cites_other'"
          "        THEN b.entry_date ELSE a.entry_date END, 'x') || '%'",
          None, "citation links whose target has moved off the date it was"
                " chosen for")

    stale = _stale_evidence(conn)
    found["evidence_not_in_text"] = {
        "count": len(stale),
        "note": "links whose stored evidence neither entry contains any more",
        "repaired": 0}
    if stale and fix:
        conn.executemany("DELETE FROM entry_links WHERE id = ?",
                         [(i,) for i in stale])
        found["evidence_not_in_text"]["repaired"] = len(stale)
    if fix:
        conn.commit()
    return found


def _stale_evidence(conn: sqlite3.Connection) -> list:
    """Link ids whose evidence words are no longer in EITHER entry.

    The check a foreign key cannot make. A reparse that keeps the ids but
    rewrites the text leaves every link alive and every one of them lying, and
    only re-reading the entries finds it."""
    bad = []
    for lid, ev, ta, tb in conn.execute(
            "SELECT l.id, l.evidence, a.entry_text, b.entry_text"
            " FROM entry_links l JOIN entries a ON a.id = l.entry_id"
            " JOIN entries b ON b.id = l.other_id"
            " WHERE COALESCE(l.evidence, '') <> ''"):
        words = [w.strip() for w in ev.split(",") if w.strip()]
        # The marker duplicates.py appends is a note about the pair, not a word
        # either entry has to contain.
        words = [w for w in words if w and "vacated-marker" not in w]
        if not words:
            continue
        have = tokenize(ta or "") | tokenize(tb or "")
        if not any(w in have for w in words):
            bad.append(lid)
    return bad


def format_sweep(found: dict) -> str:
    lines = []
    for name, r in found.items():
        mark = "ok  " if not r["count"] else ("fixed" if r["repaired"] else "BAD ")
        lines.append(f"  {mark} {r['count']:>7,}  {r['note']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------

def build(conn: sqlite3.Connection, quiet: bool = False,
          review_path: str | None = None) -> dict:
    """Judge the repetitions, follow the citations, then sweep."""
    rep = judge_repetitions(conn, quiet=quiet, review_path=review_path)
    cite = link_citations(conn, quiet=quiet)
    found = sweep(conn)
    return {"repetition": rep, "citation": cite, "sweep": found}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.entrylinks", description=__doc__)
    ap.add_argument("db_path")
    ap.add_argument("--sweep", action="store_true",
                    help="only report breakage; build nothing")
    ap.add_argument("--fix", action="store_true",
                    help="with --sweep, delete the links that are broken")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--review", default=None,
                    help="CSV of the pairs set aside as one act read twice"
                         " (default <db dir>/entry_links_rereadings.csv)")
    args = ap.parse_args(argv)
    if not os.path.exists(args.db_path):
        print(f"DB not found: {args.db_path}", file=sys.stderr)
        return 2
    conn = db_connect(args.db_path)
    try:
        if args.sweep:
            found = sweep(conn, fix=args.fix)
            print(format_sweep(found))
            return 1 if any(r["count"] and not r["repaired"]
                            for r in found.values()) else 0
        review = args.review or os.path.join(
            os.path.dirname(args.db_path) or ".", "entry_links_rereadings.csv")
        out = build(conn, quiet=args.quiet, review_path=review)
        if not args.quiet:
            print(format_sweep(out["sweep"]))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
