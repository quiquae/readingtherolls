#!/usr/bin/env python3
"""The other citation: the one that names a printed volume and a page.

`etl.entrylinks` reads the citation that names a DATE, "of letters patent dated
13 June, 28 Edward I", and finds the enrolment by looking on that day. This
module reads the editors' own footnote, which names a book instead:

    [Calendar of Patent Rolls, 1232-1247, p. 374.]
    [Cal. Patent Rolls, 27 Ed. I, p. 427]
    [Calendar, Vol. I. p. 429.]
    (See Calendar of Close Rolls, 1364-1368, p. 12.)
    See above, p. 374.
    Ibid. p. 12.

A series, a volume and a page is enough to reach a place in a book, which is a
different key from a day in a reign, and it reaches things the date key cannot:
the editors cite each other across series, and they cite volumes we hold only
as a scan. Both keys are wanted, so this module writes its own table and leaves
`entry_links` to the date pass.

WHY NOT `entry_links`. That table is a pair of entry ids by construction
(`CHECK (entry_id < other_id)`), and most honest answers here are not a pair.
"Rotuli Chartarum, p. 8" is a work we do not hold; "Calendar of Patent Rolls,
1232-1247, p. 374" in a volume whose printed pagination we never captured is a
volume we hold and a page we cannot reach. Those have to be SAID, not dropped,
or a reader learns nothing from the ones we drop and over-trusts the ones we
keep. So each reference gets a row and a named outcome, and only the outcome
that really is one entry pointing at another carries a target entry.

What the outcomes mean, weakest first:

  not_held    the work cited is not one of our series (Prynne, the Monasticon,
              Rotuli Chartarum). Named, never linked.
  series      we hold the series but no volume of ours answers the citation.
  volume      the volume is ours, its printed pagination is not (the the reference edition text carries no page numbers), so the page cannot
              be reached. Links to the volume, and says why that is as far as
              it goes.
  page        the volume and the printed page are both ours. Links to the page.
  entry       one entry on that page is named, because the citation also gives
              a date and that date is on that page, or because the page holds
              a single entry. Links to the entry.

Nothing is graded by a number. The volume choice and the entry choice are
judgements and carry `possible` or `probable`, the two words a machine pass may
write in this codebase (`etl.kinship.MACHINE_TIERS`); the rest are facts about
what we hold.

    python3 -m etl.pagecites data/rolls.db            # read, resolve, write
    python3 -m etl.pagecites data/rolls.db --scan     # measure only, write nothing
    python3 -m etl.pagecites data/rolls.db --sweep

Deterministic and offline. Idempotent: the pass owns its table and rebuilds it.
Not yet wired into `etl.build` (another hand holds that file); run it after
`etl.entrylinks`, which is where it belongs in the order.
"""
from __future__ import annotations

import argparse
import collections
import os
import re
import sqlite3
import statistics
import sys
import time

from etl.aalt.reigns import reign_year
from etl.db import connect as db_connect, table_exists
from etl.io import log, upsert_decision_csv
# The date half of a citation is already read once, by the pass that links on
# it. Reading it a second time here would let the two disagree about what
# "27 July 21 Edward I" means.
from etl.entrylinks import CITE_RE, citation_date
# The three words this project grades an identification with, taken from the
# module that owns them.
from etl.kinship import MACHINE_TIERS

# --- what a printed span is allowed to miss by ------------------------------
# A volume's printed span ("1232-1247") is recovered from the dates of the
# entries in it, and the first and last few entries of a scan are the ones the
# OCR misdates, so the span is taken at the 2nd and 98th percentile rather than
# at the extremes. That trims stray years but can still slip by one, so a
# citation matches a volume within this many years at each end.
SPAN_SLACK = 2
# A volume whose span is this much wider than the citation's is a different
# book: our holdings include scans covering 30 years, and "1247-1258" is not
# one of them however well it overlaps.
SPAN_WIDTH_SLACK = 3
# Percentiles the span is read at.
SPAN_LO_Q, SPAN_HI_Q = 0.02, 0.98
# How far a page's own enrolments may sit from the date printed with the
# citation and still be that page. A printed page carries a few days; this is
# months, so a misread day survives and the wrong book does not.
PAGE_DATE_SLACK = 120
# A volume number is only learned from the corpus where its dated citations
# agree: this many of them, and this many times the nearest rival.
LEARN_MIN_VOTES = 3
LEARN_MAJORITY = 3
# A page held as less than this share of its volume's median page is a page we
# read only part of, so "that page is a single entry" is not true of it.
WHOLE_PAGE_SHARE = 0.6

OUTCOMES = ("not_held", "series", "volume", "page", "entry")
BUILT_BY = "page_citation"

# The printed series the editors cite, in the spellings and abbreviations the
# scans render them in, mapped to the roll_types code we file them under. The
# OCR reads a capital R as a B often enough to be worth naming ("Patent Bolls",
# 17 times in this corpus); nothing else is guessed at.
SERIES_WORDS = (
    (r"patent\s+[br]ol{1,2}s?", "patent"),
    (r"pat(?:ent)?\.?\s+[br]ol{1,2}s?", "patent"),
    (r"close\s+[br]ol{1,2}s?", "close"),
    (r"charter\s+[br]ol{1,2}s?", "charter"),
    (r"fine\s+[br]ol{1,2}s?", "fine"),
    (r"liberate\s+[br]ol{1,2}s?", "liberate"),
    (r"inquisitions?\s+post\s+mortem", "ipm"),
    (r"inquisitions?\s+miscellaneous", "inq-misc"),
    (r"papal\s+(?:registers?|letters?|petitions?)", "papal"),
)
SERIES_RE = re.compile(
    r"\b(?:Cal(?:endar)?s?\.?\s+)?(?:of\s+)?(?:the\s+)?("
    + "|".join(p for p, _ in SERIES_WORDS) + r")", re.I)

# The other printed works these editors reach for. They are named so the reader
# is told "we do not hold this" rather than shown nothing, and so the count of
# what we cannot resolve is a count of real work rather than of silence.
OTHER_WORKS = (
    (r"rotuli\s+char?tarum", "Rotuli Chartarum"),
    (r"rotuli\s+litterarum", "Rotuli Litterarum"),
    (r"prynne", "Prynne's Records"),
    (r"(?:rep(?:ort)?\.?\s+(?:on\s+)?(?:the\s+)?)?dignity\s+of\s+a\s+peer",
     "Report on the Dignity of a Peer"),
    (r"parl(?:iamentary)?\.?\s+writs", "Parliamentary Writs"),
    (r"monasticon", "the Monasticon"),
    (r"foedera|fadera|rymer", "Rymer's Foedera"),
    (r"mem(?:oranda)?\.?\s+de\s+parl", "Memoranda de Parliamento"),
    (r"ryley", "Ryley's Placita"),
    (r"placit[ao]\s+de\s+quo\s+warranto", "Placita de Quo Warranto"),
    (r"letter\s+book", "the City of London Letter Books"),
    (r"return\s+of\s+members", "Return of Members of Parliament"),
    (r"testa\s+de\s+nevill", "Testa de Nevill"),
    (r"domesday", "Domesday Book"),
    (r"valor\s+ecclesiasticus", "Valor Ecclesiasticus"),
    (r"great\s+seal\s+of\s+scotland", "Register of the Great Seal of Scotland"),
    (r"cal(?:endar)?\.?\s+(?:of\s+)?(?:papal\s+)?pet(?:itions)?\b",
     "Calendar of Papal Petitions"),
    (r"cal(?:endar)?\.?\s+(?:of\s+)?(?:papal\s+)?lett(?:ers)?\b",
     "Calendar of Papal Letters"),
)
OTHER_RE = re.compile("|".join(f"(?P<w{i}>{p})" for i, (p, _) in
                               enumerate(OTHER_WORKS)), re.I)
_OTHER_NAME = {f"w{i}": n for i, (_, n) in enumerate(OTHER_WORKS)}

# "p. 374", "pp. 98-99", and the shapes the scans actually print: a space
# before the stop ("p . 575"), a comma for the stop, an en dash in the range.
PAGE_RE = re.compile(
    r"\bpp?\s*[.,;]?\s*(\d{1,4})(?:\s*[-\u2013]\s*(\d{1,4}))?", re.I)
# "1232-1247", the printed volume's own span.
SPAN_RE = re.compile(r"\b(1[0-9]{3})\s*[-\u2013]\s*(1[0-9]{3})\b")
# "Vol. III", "vol. vi", "Vol. 4"; the OCR renders III as Ill and IV as TV.
VOLNO_RE = re.compile(r"\bvol(?:ume)?s?\.?\s*([ivxl]{1,6}|\d{1,2})\b", re.I)
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7,
          "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12, "xiii": 13,
          "xiv": 14, "xv": 15, "xvi": 16, "xvii": 17, "xviii": 18, "xix": 19,
          "xx": 20}
# "27 Ed. I", the regnal designator some volumes use instead of a span.
REGNAL_RE = re.compile(
    r"\b(\d{1,3})\s+(Edw?[a-z]{0,4}|Hen[a-z]{0,2}|Ric[a-z]{0,5})\.?\s*"
    r"([IVXLl1]{1,5})\b", re.I)
_REIGN = {("edw", 1): "edw1", ("edw", 2): "edw2", ("edw", 3): "edw3",
          ("edw", 4): "edw4", ("hen", 3): "hen3", ("hen", 4): "hen4",
          ("hen", 5): "hen5", ("hen", 6): "hen6", ("hen", 7): "hen7",
          ("ric", 2): "ric2", ("ric", 3): "ric3"}

# A reference inside the volume being read: "See above, p. 374", "as on p. 182",
# "see p. 575". The OCR's own spellings of see and above are included because
# they are frequent and unambiguous ("abore" is not a word).
SAME_VOL_CUE = re.compile(r"\b(?:s[ec]e|ab[oa][rv]e|below|as\s+on|as\s+at"
                          r"|as\s+in|cf\.?|supra|infra)\b", re.I)
IBID_RE = re.compile(r"\b[IL]bid\b", re.I)
# "83 (p. 59)": a printed index's item number and the page it is on.
INDEX_IDIOM_RE = re.compile(r"\b\d{1,4}\s*[\(\[]\s*$")
# All that may stand between the designator and the page number: punctuation,
# and the part number a two-part volume is cited by ("1317-1321, pt. ii, p. 5").
CONNECTOR_RE = re.compile(
    r"[\s.,;:'\"\]\)]*(?:p(?:ar)?t\.?\s*[ivxl\d]{1,4}[\s.,;:]*)?", re.I)

# How far in front of the page number the work's name may sit. A citation is a
# short parenthesis; 90 characters covers "Calendar of Inquisitions Post
# Mortem, 1347-1352," and stops well short of the sentence before it.
WORK_WINDOW = 90
# How far in front the DATE that pins the entry may sit. The editors write the
# date and then the footnote: "Letters patent dated at York, 6 July, 9 Edward
# III. [Calendar of Patent Rolls, 1334-1338, p. 117.]"
DATE_WINDOW = 190

# What the citing entry does to the act it cites, in a reader's words. Only the
# `entry` outcome uses these; a page or a volume is not an act.
RELATION_OF = (
    (r"inspeximus|inspexirnus|jnsperimus|anspeximus|inspezimus"
     r"|confirm|ratif", "confirms"),
    (r"exemplif|exxemplif|tenour of the enrolment", "copies out"),
    (r"revok|revocation|surrender|vacated|cancel|annul", "revokes or replaces"),
)
DEFAULT_RELATION = "cites"


# ---------------------------------------------------------------------------
# Reading the reference off the page
# ---------------------------------------------------------------------------

def _roman(s: str) -> int | None:
    """The volume number a printed 'Vol. III' carries, or None.

    The scans read III as Ill and IV as TV, so the two letters that stand in
    for one are folded before the lookup. Nothing else is guessed."""
    s = s.strip().lower()
    if s.isdigit():
        n = int(s)
        return n if 1 <= n <= 40 else None
    return _ROMAN.get(s.replace("l", "i").replace("t", "i"))


def _regnal(m: re.Match) -> tuple[str, int] | None:
    """(reign code, regnal year) for '27 Ed. I', or None when unreadable."""
    year, king, ordinal = m.group(1), m.group(2), m.group(3)
    rom = _ROMAN.get(ordinal.lower().replace("l", "i").replace("1", "i"))
    reign = _REIGN.get((king[:3].lower(), rom)) if rom else None
    return (reign, int(year)) if reign else None


def _quoted(text: str, start: int, end: int) -> str:
    """The citation as the page prints it, trimmed to its own brackets.

    The evidence a reader checks against the scan has to be the words that are
    there, so this widens to the enclosing bracket where there is one rather
    than cutting a fixed number of characters. NEAREST bracket on each side:
    reaching for the furthest quoted "p. 140. C. Ing. Misc. File 43. (26" as
    the citation, which is a page reference followed by the next record's
    heading."""
    opens = max(text.rfind("[", max(0, start - WORK_WINDOW), end),
                text.rfind("(", max(0, start - WORK_WINDOW), end))
    lo = opens + 1 if opens >= 0 else start
    closes = [i for i in (text.find("]", end, end + 30),
                          text.find(")", end, end + 30)) if i >= 0]
    hi = min(closes) if closes else end
    out = re.sub(r"\s+", " ", text[lo:hi]).strip(" .,;:")
    # the transcription's own page markers are ours, not the editors'
    return re.sub(r"^\[Page \d+\]\s*", "", out).strip(" .,;:")


def _last(rx: re.Pattern, s: str):
    """The last match of `rx` in `s`, or None. The nearest name governs."""
    m = None
    for hit in rx.finditer(s):
        m = hit
    return m


def _abuts_page(inner: str, end: int) -> bool:
    """Does a designator ending here sit immediately in front of the page?

    A printed citation reads SERIES, DESIGNATOR, p. N, so the designator is the
    last thing before the page number and only punctuation and a part number
    may follow it. Without this the 90 characters in front of "See p. 610"
    contain the entry's OWN date, "20 August, 23 Edward III", and the citation
    is read as naming a volume it never mentions: 1,929 of them on this corpus,
    every one of them wrong."""
    return bool(CONNECTOR_RE.fullmatch(inner[end:]))


def references_in(text: str) -> list[dict]:
    """Every printed page reference in one entry, in the order they appear.

    Each is {quoted, work, series, span, volno, regnal, page_from, page_to,
    cited_date, relation, at}. `work` names a printed book we do not hold and
    is set only for those; `series` is our roll_types code. An "Ibid." takes
    the work of the reference before it in the same entry, which is what it
    means, and nothing when it is the first."""
    out: list[dict] = []
    if not text:
        return out
    flat = re.sub(r"\s+", " ", text)
    last: dict | None = None
    for pm in PAGE_RE.finditer(flat):
        base = max(0, pm.start() - WORK_WINDOW)
        head = flat[base:pm.start()]
        ref = {"quoted": _quoted(flat, pm.start(), pm.end()),
               "work": None, "series": None, "span": None, "volno": None,
               "regnal": None, "page_from": int(pm.group(1)),
               "page_to": int(pm.group(2)) if pm.group(2) else None,
               "cited_date": None, "relation": DEFAULT_RELATION,
               "at": pm.start()}
        if ref["page_to"] is not None and not (
                ref["page_from"] <= ref["page_to"] <= ref["page_from"] + 40):
            ref["page_to"] = None       # "pp. 93, 94" and misreads, not a range
        # A work we do not hold wins over everything: the editors put its name
        # where ours would go, and reading past it lands the citation in our
        # corpus by accident.
        om = _last(OTHER_RE, head)
        sm = _last(SERIES_RE, head)
        # Where the citation itself begins. Everything before it is the entry's
        # own text, and reading a designator out of that is how a footnote ends
        # up naming a volume nobody cited.
        opens = max(head.rfind("["), head.rfind("("))
        # The volumes' own printed indexes are in this corpus as entries, and
        # an index writes "Philip, 83 (p. 59)": an item number and the page it
        # sits on, not a footnote citing anything. 333 of those on the served
        # corpus across 14 index pages, and one of them named the wrong act in
        # a twenty-link audit, helped in by the "See also Herbert" three lines
        # above it. An item number in front of a bracket that holds nothing but
        # a page is this and never a citation.
        if opens >= 0 and not head[opens + 1:].strip() \
                and INDEX_IDIOM_RE.search(head[:opens + 1]):
            continue
        cue = _last(SAME_VOL_CUE, head)
        if om:
            ref["work"] = next(_OTHER_NAME[g] for g, v in
                               om.groupdict().items() if v)
            start = om.start()
        elif sm:
            named = sm.group(1).lower()
            ref["series"] = next(
                s for p, s in SERIES_WORDS if re.fullmatch(p, named, re.I))
            start = sm.start()
        elif IBID_RE.search(head) and last:
            ref["work"], ref["series"] = last["work"], last["series"]
            ref["span"], ref["volno"] = last["span"], last["volno"]
            ref["regnal"] = last["regnal"]
            start = IBID_RE.search(head).start()
        elif re.search(r"\bcalendar\b", head, re.I):
            start = re.search(r"\bcalendar\b", head, re.I).start()
        elif cue and pm.start() - (base + cue.end()) <= 30:
            start = cue.start()         # "see above, p. 374": this volume
        else:
            continue                    # a page number with no citation in it
        if opens >= 0 and opens < start:
            start = opens + 1           # the bracket the editors put it in
        inner = head[start:]
        if ref["work"] is None and ref["span"] is None:
            sp = _last(SPAN_RE, inner)
            if sp and _abuts_page(inner, sp.end()) \
                    and int(sp.group(1)) < int(sp.group(2)) <= int(sp.group(1)) + 60:
                ref["span"] = (int(sp.group(1)), int(sp.group(2)))
            if ref["span"] is None:
                vm = _last(VOLNO_RE, inner)
                if vm and _abuts_page(inner, vm.end()):
                    ref["volno"] = _roman(vm.group(1))
                rm = _last(REGNAL_RE, inner)
                if rm and _abuts_page(inner, rm.end()):
                    ref["regnal"] = _regnal(rm)
        # The date the editors print beside the footnote, which is what turns a
        # page into an entry. Read with the pass that already reads it.
        lead = flat[max(0, pm.start() - DATE_WINDOW):pm.start()]
        dm = None
        for hit in CITE_RE.finditer(lead):
            dm = hit
        if dm:
            ref["cited_date"] = citation_date(*dm.groups())
        ref["relation"] = next(
            (r for p, r in RELATION_OF if re.search(p, lead, re.I)),
            DEFAULT_RELATION)
        out.append(ref)
        last = ref
    return out


# ---------------------------------------------------------------------------
# What we hold
# ---------------------------------------------------------------------------

class Holdings:
    """Every volume we hold, with the printed span and pagination it can prove.

    Built once and asked many times. The span is recovered from the entries'
    own dates because no column carries the span the title page printed: the
    `volumes.title` parenthesis is the min and max of the same dates, and the
    min and max are exactly what a handful of OCR misreadings ruin."""

    def __init__(self, conn: sqlite3.Connection):
        self.series_of: dict[int, str] = {}
        self.title: dict[int, str] = {}
        self.code: dict[int, str] = {}
        self.span: dict[int, tuple[int, int]] = {}
        self.paginated: dict[int, int] = {}      # volume -> entries with a page
        self.pages: dict[int, dict[int, list]] = {}   # volume -> page -> [(id, date)]
        years: dict[int, list[int]] = collections.defaultdict(list)
        for vid, code, title, series in conn.execute(
                "SELECT v.id, v.volume_code, v.title, rt.code FROM volumes v"
                " JOIN roll_types rt ON rt.id = v.roll_type_id"):
            self.series_of[vid] = series
            self.code[vid] = code
            self.title[vid] = title or code
        for vid, year in conn.execute(
                "SELECT volume_id, year FROM entries WHERE year IS NOT NULL"):
            years[vid].append(year)
        for vid, ys in years.items():
            ys.sort()
            lo = ys[min(len(ys) - 1, int(SPAN_LO_Q * len(ys)))]
            hi = ys[min(len(ys) - 1, int(SPAN_HI_Q * len(ys)))]
            self.span[vid] = (lo, max(lo, hi))
        chars: dict[int, dict[int, int]] = {}
        for vid, page, eid, date, n in conn.execute(
                "SELECT volume_id, page_number, id, entry_date,"
                " length(entry_text) FROM entries WHERE page_number IS NOT NULL"
                " ORDER BY volume_id, page_number, entry_order"):
            self.pages.setdefault(vid, {}).setdefault(page, []).append((eid, date))
            self.paginated[vid] = self.paginated.get(vid, 0) + 1
            d = chars.setdefault(vid, {})
            d[page] = d.get(page, 0) + (n or 0)
        self.page_chars = chars
        self.median_page = {vid: statistics.median(d.values())
                            for vid, d in chars.items() if d}
        self.by_series: dict[str, list[int]] = collections.defaultdict(list)
        for vid, s in self.series_of.items():
            self.by_series[s].append(vid)

    def holds_series(self, code: str | None) -> bool:
        return bool(code) and bool(self.by_series.get(code))

    def on_page(self, vid: int, page: int) -> list:
        return self.pages.get(vid, {}).get(page, [])

    def span_fits(self, vid: int, a: int, b: int) -> bool:
        """Is this volume the book the citation's own span names?

        Both ends within `SPAN_SLACK`, and not materially wider: a scan of a
        thirty-year run overlaps "1247-1258" perfectly and is not it."""
        s = self.span.get(vid)
        if not s:
            return False
        lo, hi = s
        return (abs(lo - a) <= SPAN_SLACK and abs(hi - b) <= SPAN_SLACK
                and (hi - lo) <= (b - a) + SPAN_WIDTH_SLACK)

    def covers_year(self, vid: int, year: int) -> bool:
        s = self.span.get(vid)
        return bool(s) and s[0] - SPAN_SLACK <= year <= s[1] + SPAN_SLACK

    def page_is_whole(self, vid: int, page: int) -> bool:
        """Did we read the whole of this printed page, or a piece of it?

        "That page is a single entry in this corpus" is only an answer where
        the page was read whole. Two of twenty sampled links named the wrong
        act, and both were pages we hold as a fragment: 247 characters where
        that volume's pages average 3,275, and 1,015 where they average 3,187.
        Every link that named the right act came off a page at four fifths of
        its volume's median or more, so the volume's own pages are the
        measure."""
        med = self.median_page.get(vid)
        here = self.page_chars.get(vid, {}).get(page, 0)
        return bool(med) and here >= WHOLE_PAGE_SHARE * med


# ---------------------------------------------------------------------------
# Resolving one reference
# ---------------------------------------------------------------------------

def _dayno(iso: str) -> int:
    """A rough day number for an ISO date, for asking "near".

    Rough on purpose: the calendars are Julian and carry dates the proleptic
    calendar refuses, so building a real date object here would raise on the
    corpus's own data. Nothing depends on the arithmetic being exact; the
    question is only whether two dates are months apart or years."""
    return int(iso[:4]) * 372 + int(iso[5:7]) * 31 + int(iso[8:10])


def _page_near(hold: Holdings, vid: int, page: int, iso: str) -> bool:
    """Is this volume's page `page` printed around `iso`?

    The test that tells one printed book from another when both cover the cited
    year. A page carries a few days of enrolments, so the tolerance is wide
    enough to survive a misread day and far too narrow to accept the wrong
    book: page 194 is 1332 in one of our scans of the 1330s and 1341 in
    another, and only one of them is the book the footnote means."""
    rows = hold.on_page(vid, page)
    if not rows:
        return False
    want = _dayno(iso)
    return any(d and abs(_dayno(d) - want) <= PAGE_DATE_SLACK for _e, d in rows)


def learn_volume_numbers(resolved: list) -> dict:
    """{(series, volume number): (volume id, votes)} read off the corpus.

    The editors of the Charter Rolls cite their own earlier volumes by number,
    "[Calendar, Vol. I. p. 429]", and nothing we store says which of our
    volumes is their volume I. Most of those citations also print the act's
    date, which resolves them without the number; this counts how those landed
    and lets the citations that print no date follow them. A number whose
    dated citations disagree is not learned: this maps only where the corpus
    votes one way by at least `LEARN_MAJORITY` to one."""
    votes: dict = collections.defaultdict(collections.Counter)
    for ref, out in resolved:
        if ref["volno"] is None or not out["volume_id"] or not ref["cited_date"]:
            continue
        series = ref["series"] or out["series_of_reader"]
        votes[(series, ref["volno"])][out["volume_id"]] += 1
    learned = {}
    for key, tally in votes.items():
        ranked = tally.most_common()
        top, n = ranked[0]
        rival = ranked[1][1] if len(ranked) > 1 else 0
        if n >= LEARN_MIN_VOTES and n >= rival * LEARN_MAJORITY:
            learned[key] = (top, n)
    return learned


def _pick_volume(hold: Holdings, cands: list[int], page: int) -> tuple:
    """(volume, confidence, why) from candidates that all answer the citation.

    We hold some printed books twice, once as the reference transcription and
    once as our own reading of the scan, so a citation can fit several volume
    rows and they are the same book. Preferring the one that can actually show
    the page is not a tie-break, it is the whole point of resolving to a page;
    where more than one can, the best-read scan wins so the choice is
    deterministic."""
    if not cands:
        return None, None, ""
    can_show = [v for v in cands if hold.on_page(v, page)]
    if can_show:
        best = max(can_show, key=lambda v: (hold.paginated.get(v, 0), -v))
        conf = "probable" if len(can_show) == 1 else "possible"
        why = ("" if len(can_show) == 1 else
               f" We hold {len(can_show)} readings of this book;"
               " the most fully paginated is used.")
        return best, conf, why
    best = max(cands, key=lambda v: (hold.paginated.get(v, 0), -v))
    return best, ("probable" if len(cands) == 1 else "possible"), ""


def _pick_entry(rows: list, cited_date: str | None,
                whole_page: bool = True) -> tuple:
    """(entry id, confidence, why) for the one act on the cited page, or None.

    A page carries several acts, so the page alone never names one. Two things
    do: the date the editors print beside the footnote, when exactly one act on
    the page carries it, or a page our reading holds as a single entry.

    When the date lands on more than one act the answer is the page, not the
    first of them. That was measured: of twelve sampled links, the four that
    named the wrong act were all "the first of several sharing the date", and
    every one that named the right act was a single match. Picking one anyway
    is the thing this layer is not allowed to do."""
    if not rows:
        return None, None, ""
    if cited_date:
        same = [eid for eid, d in rows if d == cited_date]
        if len(same) == 1:
            return same[0], "probable", (
                f" The page carries {len(rows)} act"
                f"{'' if len(rows) == 1 else 's'} and one of them is dated"
                f" {cited_date}, the date printed with the citation.")
        if len(same) > 1:
            return None, None, (
                f" {len(same)} of them carry the cited date {cited_date},"
                " so the citation does not say which.")
    if len(rows) == 1 and whole_page:
        return rows[0][0], "probable", (
            " That page is a single entry in this corpus.")
    return None, None, ""


def _candidates(ref: dict, hold: Holdings, own_volume: int,
                learned: dict | None = None) -> tuple:
    """(volumes that answer this citation, the words for how they were found).

    The ladder, strongest first. A rung is tried only when the citation gives
    what it needs; nothing falls through to a weaker rung that would answer a
    question the citation never asked."""
    page = ref["page_from"]
    series = ref["series"] or hold.series_of.get(own_volume)
    pool = hold.by_series.get(series, [])

    if ref["span"]:                      # "1232-1247": the book names itself
        a, b = ref["span"]
        return ([v for v in pool if hold.span_fits(v, a, b)],
                f"the volume printed for {a} to {b}")

    if ref["cited_date"]:
        # The editors print the act's date beside the footnote, so the book is
        # the one of that series covering it. Where the page can be checked, it
        # must be printed around that date too: a page number that lands ten
        # years off is a different book however well the span covers the year.
        year = int(ref["cited_date"][:4])
        covering = [v for v in pool if hold.covers_year(v, year)]
        near = [v for v in covering if _page_near(hold, v, page, ref["cited_date"])]
        if near:
            return near, (f"the volume of this series whose p. {page} is"
                          f" printed around {ref['cited_date']}")
        blind = [v for v in covering if not hold.paginated.get(v)]
        if blind:
            return blind, ("the volume of this series covering "
                           + ref["cited_date"])
        return [], ""

    if ref["regnal"]:
        reign, year = ref["regnal"]
        cal = reign_year(reign, year, 6)
        if not cal:
            return [], ""
        return ([v for v in pool if hold.covers_year(v, cal)
                 and any(d and d[:4] == str(cal)
                         for _e, d in hold.on_page(v, page))],
                f"the volume covering {cal}, whose p. {page} prints that year")

    if ref["volno"] is not None:
        # A volume NUMBER is not something our volume codes carry, so it is
        # read off the corpus rather than assumed: every DATED citation naming
        # the same series and volume number resolved to some volume above, and
        # where those agree the undated ones can follow them.
        got = (learned or {}).get((series, ref["volno"]))
        if got:
            vid, votes = got
            return [vid], (f"volume {ref['volno']} of this series, which"
                           f" {votes} other dated citations in this corpus"
                           " resolve to")
        return [], ""

    if ref["series"] is None:            # "see above, p. 374": this volume
        return [own_volume], "this volume"
    if hold.series_of.get(own_volume) == ref["series"]:
        return [own_volume], "this volume, the book the cited series is printed in"
    return [], ""


def resolve(ref: dict, hold: Holdings, own_volume: int,
            learned: dict | None = None) -> dict:
    """One reference, resolved as far as it can be justified and no further.

    Returns the reference with `outcome`, `volume_id`, `target_entry_id`,
    `confidence` and `note` filled in. Every step that stops short says why in
    the note, because "no link" and "a link we could not justify" have to look
    different to a reader."""
    page = ref["page_from"]
    out = dict(ref, outcome="not_held", volume_id=None, target_entry_id=None,
               confidence=None, note="")
    if ref["work"]:
        out["note"] = (f"Cites {ref['work']}, which this corpus does not hold."
                       " Named, not linked.")
        return out
    series = ref["series"]
    if series and not hold.holds_series(series):
        out["outcome"] = "not_held"
        out["note"] = ("Cites a series this corpus does not hold. Named,"
                       " not linked.")
        return out

    cands, how = _candidates(ref, hold, own_volume, learned)
    if not cands:
        out["outcome"] = "series"
        out["note"] = ("No volume of ours answers this citation, so it is"
                       " quoted rather than linked.")
        return out

    vid, vconf, vwhy = _pick_volume(hold, cands, page)
    out["volume_id"] = vid
    out["confidence"] = vconf
    rows = hold.on_page(vid, page)
    if not rows:
        if not hold.paginated.get(vid):
            out["outcome"] = "volume"
            out["note"] = (f"Resolved to {how}. This corpus holds that volume"
                           " as transcribed text without printed page numbers,"
                           f" so p. {page} cannot be reached inside it." + vwhy)
        else:
            out["outcome"] = "volume"
            out["note"] = (f"Resolved to {how}. No entry we hold carries"
                           f" p. {page} of it, so the page itself is not"
                           " reachable." + vwhy)
        return out

    eid, econf, ewhy = _pick_entry(rows, ref["cited_date"],
                                   hold.page_is_whole(vid, page))
    if eid:
        out["outcome"] = "entry"
        out["target_entry_id"] = eid
        out["confidence"] = econf if vconf == "probable" else "possible"
        out["note"] = f"Resolved to {how}, p. {page}.{ewhy}{vwhy}"
        return out
    out["outcome"] = "page"
    out["note"] = (f"Resolved to {how}, p. {page}, which carries {len(rows)}"
                   f" act{'' if len(rows) == 1 else 's'}.{ewhy or ''}"
                   " The page is the destination." + vwhy)
    return out


# ---------------------------------------------------------------------------
# The pass
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS entry_page_citations (
  id              INTEGER PRIMARY KEY,
  entry_id        INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
  quoted          TEXT NOT NULL,          -- the citation as the page prints it
  work            TEXT,                   -- a printed work we do not hold
  series          TEXT,                   -- roll_types.code, when it is ours
  page_from       INTEGER NOT NULL,
  page_to         INTEGER,
  cited_date      TEXT,                   -- the date printed with the citation
  relation        TEXT,                   -- what the citing entry does to it
  outcome         TEXT NOT NULL,          -- not_held | series | volume | page | entry
  volume_id       INTEGER REFERENCES volumes(id),
  target_entry_id INTEGER REFERENCES entries(id),
  confidence      TEXT,                   -- possible | probable, or NULL
  note            TEXT NOT NULL,          -- why it resolved this far, in words
  built_by        TEXT NOT NULL DEFAULT 'page_citation',
  UNIQUE(entry_id, quoted, page_from)
);
CREATE INDEX IF NOT EXISTS idx_page_cites_entry ON entry_page_citations(entry_id);
CREATE INDEX IF NOT EXISTS idx_page_cites_target
  ON entry_page_citations(target_entry_id);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def candidate_entries(conn: sqlite3.Connection) -> list[int]:
    """Entry ids that could carry a page reference at all.

    A citation of this shape must print "p." or "pp." in front of a number, and
    the trigram index answers that over the whole corpus in under a second.
    Without the index every entry is read, which is correct and slow."""
    if not table_exists(conn, "entries_trgm"):
        return [r[0] for r in conn.execute("SELECT id FROM entries")]
    ids: set[int] = set()
    for d in "0123456789":
        for p in ("p. ", "pp. ", "p . ", "pp . ", "p.", "pp.", "p, ", "p; "):
            ids.update(r[0] for r in conn.execute(
                "SELECT rowid FROM entries_trgm WHERE entries_trgm MATCH ?",
                (f'"{p + d}"',)))
    return sorted(ids)


def read_all(conn: sqlite3.Connection, quiet: bool = False) -> tuple:
    """(rows, stats) for every page reference in the corpus, resolved.

    Reads and resolves; writes nothing, so `--scan` and the real pass cannot
    disagree about what was found.

    Two passes over the same references, not two reads of the corpus. The
    second exists because a volume NUMBER cannot be resolved out of a single
    citation, only out of all of them: what "Vol. I" of the Charter Rolls is
    becomes answerable once the dated citations that also name it have landed
    somewhere."""
    t0 = time.time()
    hold = Holdings(conn)
    ids = candidate_entries(conn)
    log(f"pagecites: {len(ids):,} entries carry a page reference; "
        f"{len(hold.span):,} volumes have a printed span", quiet)
    found: list[tuple] = []          # (entry id, volume id, reference)
    for i in range(0, len(ids), 900):
        chunk = ids[i:i + 900]
        q = ("SELECT id, volume_id, entry_text FROM entries WHERE id IN (%s)"
             % ",".join("?" * len(chunk)))
        for eid, vid, text in conn.execute(q, chunk):
            for ref in references_in(text or ""):
                found.append((eid, vid, ref))

    first = [(ref, dict(resolve(ref, hold, vid),
                        series_of_reader=hold.series_of.get(vid)))
             for _e, vid, ref in found]
    learned = learn_volume_numbers(first)
    for (series, volno), (vid, votes) in sorted(learned.items()):
        log(f"    volume {volno} of the {series} rolls is {hold.code[vid]}"
            f" ({votes} dated citations say so)", quiet)

    rows: list[tuple] = []
    stats: collections.Counter = collections.Counter()
    for (eid, vid, ref), (_ref, was) in zip(found, first):
        r = was if was["outcome"] != "series" else resolve(ref, hold, vid, learned)
        if r["outcome"] == "entry" and r["target_entry_id"] == eid:
            stats["self"] += 1
            continue                 # a footnote pointing at its own entry
        stats[r["outcome"]] += 1
        rows.append((
            eid, r["quoted"], r["work"], r["series"], r["page_from"],
            r["page_to"], r["cited_date"], r["relation"], r["outcome"],
            r["volume_id"], r["target_entry_id"], r["confidence"], r["note"]))
    stats["references"] = len(rows)
    stats["learned_volumes"] = len(learned)
    stats["seconds"] = round(time.time() - t0, 1)
    return rows, stats


def build(conn: sqlite3.Connection, quiet: bool = False,
          csv_path: str | None = None) -> dict:
    """Read every page citation, resolve it, and write the table."""
    ensure_schema(conn)
    rows, stats = read_all(conn, quiet=quiet)
    conn.execute("DELETE FROM entry_page_citations WHERE built_by = ?",
                 (BUILT_BY,))
    conn.executemany(
        "INSERT OR IGNORE INTO entry_page_citations (entry_id, quoted, work,"
        " series, page_from, page_to, cited_date, relation, outcome, volume_id,"
        " target_entry_id, confidence, note, built_by)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'" + BUILT_BY + "')", rows)
    conn.commit()
    report(stats, quiet)
    if csv_path:
        stats["proposed"] = propose(conn, csv_path)
        log(f"pagecites: {stats['proposed']:,} new proposals in {csv_path}",
            quiet)
    return dict(stats)


def report(stats: collections.Counter, quiet: bool = False) -> None:
    log(f"pagecites: {stats['references']:,} page citations read in "
        f"{stats['seconds']}s", quiet)
    for k in OUTCOMES:
        log(f"    {k:12} {stats.get(k, 0):8,}", quiet)
    if stats.get("self"):
        log(f"    {'self':12} {stats['self']:8,}  (a footnote on its own entry,"
            " dropped)", quiet)


def propose(conn: sqlite3.Connection, csv_path: str) -> int:
    """The links a human should judge, into a decisions file they own.

    Everything graded `possible` is a judgement the machine could not close:
    a page whose date matched more than one act, or a book we hold twice.
    Written as proposals, never applied, and a rerun leaves a curator's verdict
    exactly as they left it (`etl.io.upsert_decision_csv`)."""
    rows = [{
        "entry_slug": r["slug"], "quoted": r["quoted"],
        "page": str(r["page_from"]), "outcome": r["outcome"],
        "volume": r["volume_code"] or "", "target_slug": r["target_slug"] or "",
        "note": r["note"], "decided_by": "", "status": "proposed",
    } for r in conn.execute(
        "SELECT e.slug, c.quoted, c.page_from, c.outcome, v.volume_code,"
        " t.slug AS target_slug, c.note FROM entry_page_citations c"
        " JOIN entries e ON e.id = c.entry_id"
        " LEFT JOIN volumes v ON v.id = c.volume_id"
        " LEFT JOIN entries t ON t.id = c.target_entry_id"
        " WHERE c.confidence = 'possible' ORDER BY e.slug, c.page_from")]
    return upsert_decision_csv(
        csv_path,
        ["entry_slug", "quoted", "page", "outcome", "volume", "target_slug",
         "note", "decided_by", "status"],
        rows, ("entry_slug", "quoted", "page"))


def sweep(conn: sqlite3.Connection, fix: bool = False) -> dict:
    """Every way this layer can break, counted, and optionally repaired.

    The table joins entry ids and volume ids that a reparse invalidates
    wholesale, and SQLite does not enforce the references. The last check is
    the one no foreign key could make: whether the entry still PRINTS the words
    the row was read from."""
    found: dict[str, dict] = {}
    if not table_exists(conn, "entry_page_citations"):
        return {"entry_page_citations": {
            "count": 0, "repaired": 0,
            "note": "no entry_page_citations table; run etl.pagecites"}}

    def check(name: str, sql: str, cure: str | None, words: str) -> None:
        n = conn.execute(f"SELECT COUNT(*) FROM ({sql})").fetchone()[0]
        found[name] = {"count": n, "note": words, "repaired": 0}
        if n and fix and cure:
            conn.execute(cure)
            found[name]["repaired"] = n

    check("dangling_entry",
          "SELECT c.id FROM entry_page_citations c"
          " LEFT JOIN entries e ON e.id = c.entry_id WHERE e.id IS NULL",
          "DELETE FROM entry_page_citations WHERE entry_id NOT IN"
          " (SELECT id FROM entries)",
          "citations whose own entry no longer exists")
    check("dangling_target",
          "SELECT c.id FROM entry_page_citations c"
          " LEFT JOIN entries e ON e.id = c.target_entry_id"
          " WHERE c.target_entry_id IS NOT NULL AND e.id IS NULL",
          "UPDATE entry_page_citations SET target_entry_id = NULL,"
          " outcome = 'page' WHERE target_entry_id IS NOT NULL AND"
          " target_entry_id NOT IN (SELECT id FROM entries)",
          "citations pointing at an entry that no longer exists")
    check("dangling_volume",
          "SELECT c.id FROM entry_page_citations c"
          " LEFT JOIN volumes v ON v.id = c.volume_id"
          " WHERE c.volume_id IS NOT NULL AND v.id IS NULL",
          "UPDATE entry_page_citations SET volume_id = NULL,"
          " outcome = 'series' WHERE volume_id IS NOT NULL AND volume_id"
          " NOT IN (SELECT id FROM volumes)",
          "citations resolved to a volume that no longer exists")
    outs = ", ".join(f"'{o}'" for o in OUTCOMES)
    check("unknown_outcome",
          f"SELECT id FROM entry_page_citations WHERE outcome NOT IN ({outs})",
          None, "citations with an outcome this layer does not define")
    tiers = ", ".join(f"'{t}'" for t in MACHINE_TIERS)
    check("unknown_confidence",
          f"SELECT id FROM entry_page_citations WHERE confidence IS NOT NULL"
          f" AND confidence NOT IN ({tiers})",
          None, "citations graded outside possible/probable")
    check("linked_without_target",
          "SELECT id FROM entry_page_citations WHERE outcome = 'entry'"
          " AND target_entry_id IS NULL",
          "UPDATE entry_page_citations SET outcome = 'page'"
          " WHERE outcome = 'entry' AND target_entry_id IS NULL",
          "citations called an entry link with no entry on the other end")
    check("page_without_volume",
          "SELECT id FROM entry_page_citations WHERE outcome IN"
          " ('page', 'entry', 'volume') AND volume_id IS NULL",
          None, "citations resolved to a page with no volume behind it")
    check("unexplained",
          "SELECT id FROM entry_page_citations WHERE COALESCE(note, '') = ''",
          None, "citations that carry no reason")

    stale = [cid for cid, quoted, text in conn.execute(
        "SELECT c.id, c.quoted, e.entry_text FROM entry_page_citations c"
        " JOIN entries e ON e.id = c.entry_id")
        if quoted and quoted[:24].lower() not in
        re.sub(r"\s+", " ", text or "").lower()]
    found["quote_not_in_text"] = {
        "count": len(stale), "repaired": 0,
        "note": "citations whose quoted words the entry no longer prints"}
    if stale and fix:
        conn.executemany("DELETE FROM entry_page_citations WHERE id = ?",
                         [(i,) for i in stale])
        found["quote_not_in_text"]["repaired"] = len(stale)
    if fix:
        conn.commit()
    return found


def format_sweep(found: dict) -> str:
    lines = []
    for name, r in found.items():
        mark = "ok  " if not r["count"] else ("fixed" if r["repaired"] else "BAD ")
        lines.append(f"  {mark} {r['count']:>7,}  {r['note']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.pagecites", description=__doc__)
    ap.add_argument("db_path")
    ap.add_argument("--scan", action="store_true",
                    help="measure only: read and resolve, write nothing")
    ap.add_argument("--sweep", action="store_true",
                    help="only report breakage; build nothing")
    ap.add_argument("--fix", action="store_true",
                    help="with --sweep, repair what can be repaired")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--csv", default=None,
                    help="decisions file for the links a human should judge"
                         " (default data/aalt/page_citation_decisions.csv)")
    args = ap.parse_args(argv)
    if not os.path.exists(args.db_path):
        print(f"DB not found: {args.db_path}", file=sys.stderr)
        return 2
    conn = db_connect(args.db_path, readonly=args.scan)
    try:
        if args.sweep:
            found = sweep(conn, fix=args.fix)
            print(format_sweep(found))
            return 1 if any(r["count"] and not r["repaired"]
                            for r in found.values()) else 0
        if args.scan:
            _rows, stats = read_all(conn, quiet=args.quiet)
            report(stats, args.quiet)
            return 0
        csv_path = args.csv or os.path.join(
            os.path.dirname(args.db_path) or ".", "aalt",
            "page_citation_decisions.csv")
        build(conn, quiet=args.quiet, csv_path=csv_path)
        print(format_sweep(sweep(conn)))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
