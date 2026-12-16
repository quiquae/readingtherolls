"""The acts of the lost pages: what eleven pages the Archive never served hold.

When three English calendars were read by Tesseract, eleven of their leaves
were the Internet Archive's outage page ("Temporarily Offline", "HTTP Error
502") saved under an image's name, so Tesseract read no word on them, the
parser filed no entry there, and the corpus has held no reading of their acts
since: Calendar of Patent Rolls, Richard II, vol. 3
(`calendarpatentr02offigoog`) leaves 380, 395, 402, 411, 422, 423 and 432
(printed pages 371, 386, 393, 402, 413, 414 and 423); Calendar of Patent
Rolls, Henry VI, 1441-46 (`calendarpatentr00blacgoog`) leaf 57 (page 45); and
the Calendar of Inquisitions Post Mortem, Edward I, vol. 1
(`cu31924011387804`) leaves 80 to 82 (pages 27 to 29). Run 67 fetched them
again on 2026-12-10 and read them as the cache was read; run 68 measured,
read-only on 2026-12-11, that they hold **68 acts no reading the corpus
holds** (56, 7 and 5: `docs/review/2026-12-11-the-acts-of-the-lost-pages.md`).
`Stakford` and `Commartyn` (page 413) stand in no entry anywhere.

A re-parse and re-ingest of those volumes is no repair for them. Today's
parser reads 710 and 205 stored rows of the two Patent volumes otherwise than
their ingest did, and one page's words move a volume's fallback column split
(`blacgoog` 1,057 to 1,056 px), re-cutting rows far from the page. So this
pass ADDS the acts of those leaves and nothing else (decision 1: no stored
reading moves):

1. **The pages are kept apart.** The re-read TSVs (and their JPGs) are copied
   into `data/aalt/lost_pages.nosync/`, never into the shared cache, where a
   restored page would move `blacgoog`'s fallback split for every pass that
   re-parses. `data/aalt/lost_pages.csv`, one row a leaf, says where each came
   from and its SHA-256, and a page is read only where its bytes are the ones
   recorded.
2. **The parse.** Each volume is parsed twice from the cache, read in memory
   and never written: without the pages (the shared cache as it is) and with
   them laid over. A calendar takes the margin-keeping split
   (`keep_margin=True`): by the default split leaf 411's margin is read as
   body and its acts are filed on leaf 410 under `Feb. 14`. The new acts are
   the rows only the second parse holds whose first 120 characters open no
   stored row. Every other row the two parses read otherwise must be the act
   before a lost leaf (its continuation is printed on the lost page) or a row
   on a page the volume's fallback split cuts, where the fallback moved;
   anything else refuses the volume.
3. **Held once.** An act that runs over a page turn has its end printed on
   the next page, which the plain parse glued to the last act before the
   blank leaf, so a stored row holds that end too. Such an act is written
   whole, and the stored row's borrowed tail is PROPOSED for a view-time fold
   (`lost_page_tails.csv`), never cut: it hides words of a stored reading,
   so it acts only when confirmed.
4. **Dates.** A calendar act keeps the date the parser gives it only where
   the year its own page prints (the parser's `page_year`, else a confirmed
   reading of the page in the ledger) is the parser's year, and where its
   day, if it ends in 3 or 8, was read on the scan (Google's bold 3 reads as
   8: `lost_page_days_seen.csv`). Otherwise it is written undated,
   `uncertain`, its date text kept (decision 3). An inquisition keeps the
   date its own writ gives. Where the head in force over an act was read
   on its scan (`heads_seen.csv`, `confirmed`) as another number than the
   TSV's, the act takes the year that number gives its day, and the page's
   printed year must be that year (`under_its_head`): leaf 410's
   `11 RICHARD II.` read `‘7`, so page 402's acts read February 1384
   under 7 where the page prints `1388.`; the stored rows of leaf 410 were
   re-dated under the same reading by `etl.regnalmisread --heads-seen`
   (2026-12-14).
5. **Order and slug.** Each lost leaf sits between stored rows of
   consecutive `entry_order`, so a new row takes the row before's order plus
   k/100, and a slug `{base}-{before:05d}{a, b, ...}`.

`python3 -m etl.lostpages <db>` is a report: it reads the corpus `mode=ro`
and the caches, and writes nothing unless asked for the tails ledger
(`--write-tails`). `--apply` adds the new acts, every cell recorded first in
`data/aalt/lost_page_rows.csv`; `--revert` takes back only rows still held as
written that nothing points at (the write's own section below), and with
`--companions data/aalt/lost_page_companions.csv` takes back the companions'
rows with them in ONE transaction (`revert_with_companions`). A volume
whose new acts another scan of its book already holds is set aside by name
(the inquisitions of `cu31924011387804`, held by `calendarofinquis02lond`).
"""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import hashlib
import json
import os
import re
import sqlite3
import sys

from etl import rowledger
from etl.aalt import ocr_tesseract as ot
from etl.aalt import reigns
from etl.db import connect
from etl.textnorm import text_hash
from etl.aalt.parse_djvu import (_page_splits, _parse_pages, _parse_pages_ipm,
                                 is_index_page, margin_month_day,
                                 real_date)

LEDGER = os.path.join("data", "aalt", "lost_pages.csv")
DAYS = os.path.join("data", "aalt", "lost_page_days_seen.csv")
TAILS = os.path.join("data", "aalt", "lost_page_tails.csv")
HEADS = os.path.join("data", "aalt", "heads_seen.csv")
PAGES = os.path.join("data", "aalt", "lost_pages.nosync")
CACHE = os.path.join("data", "aalt", "tess_cache.nosync")

LEDGER_FIELDS = ["identifier", "leaf", "printed_page", "reign", "layout",
                 "shared_tsv", "source", "tsv_sha256", "jpg_sha256",
                 "printed_year", "status", "decided_by", "note"]
DAY_FIELDS = ["identifier", "leaf", "raw_date_text", "y", "printed",
              "status", "decided_by", "note"]
TAIL_FIELDS = ["slug", "start", "end", "chars", "held_by_leaf",
               "held_by_opening", "status", "decided_by", "note"]

# The first characters of an act that make it the stored row's own: a new
# act whose opening opens a stored row is that row read again, not new.
OPENING = 120
MIN_OPENING = 40
# A held tail is the stored row's longest common suffix with the new act; at
# least this many characters, so a shared formula ("by K.") is no tail.
MIN_TAIL = 60
# An act whose margin day ends in one of these is dated only where the day
# was read on the scan: Google's bold 3 reads as 8.
DOUBTFUL_DIGITS = ("3", "8")
NOT_ACTING = {"rejected", "withdrawn"}
# How a verdict says its page refutes the parser's year: the act is written
# undated and its regnal number withheld with the year.
YEAR_REFUTED = "its page refutes the parser's year"
HEAD_READ = ("the year its head prints gives it: the head in force, on leaf"
             " {leaf}, was read on its scan (heads_seen.csv) as {printed} where"
             " the TSV reads {read}")


class LostPagesError(Exception):
    """A ledger or page this pass cannot read; nothing is written."""


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


csv.field_size_limit(1 << 30)      # an act's text can run to 95,450 characters


def read_csv(path: str, fields: list) -> list:
    """The rows of a ledger, refusing a file whose header is not `fields`:
    a renamed column read as empty would let every page through."""
    if not os.path.exists(path):
        raise LostPagesError(f"{path}: no such ledger")
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != fields:
            raise LostPagesError(f"{path}: columns {reader.fieldnames},"
                                 f" not {fields}")
        return list(reader)


def laid_pages(ledger: list, pages_dir: str) -> tuple[dict, list]:
    """({(identifier, leaf): TSV text} of the pages that may be read,
    [(identifier, leaf, why)] of those refused). A page is read only where
    its row acts and its TSV's bytes are the ones the ledger records."""
    laid, refused = {}, []
    for row in ledger:
        ident, leaf = row["identifier"], int(row["leaf"])
        if row["status"] in NOT_ACTING:
            refused.append((ident, leaf, f"its row is {row['status']}"))
            continue
        path = ot.tsv_path(ident, leaf, pages_dir, ot.LANG)
        if not os.path.exists(path):
            refused.append((ident, leaf, f"{path} is missing"))
            continue
        got = sha256(path)
        if got != row["tsv_sha256"]:
            refused.append((ident, leaf, f"its TSV's SHA-256 is {got[:12]},"
                                         f" not the {row['tsv_sha256'][:12]}"
                                         " recorded"))
            continue
        laid[(ident, leaf)] = open(path, encoding="utf-8").read()
    return laid, refused


def page_numbers(identifier: str, cache: str) -> dict:
    """{leaf: printed page} from the cache's `<id>_page_numbers.json`, read
    and never fetched (`ot.page_map` fetches a missing file)."""
    path = os.path.join(cache, f"{identifier}_page_numbers.json")
    if not os.path.exists(path):
        return {}
    out = {}
    for p in json.load(open(path, encoding="utf-8")).get("pages", []):
        if (p.get("leafNum") is not None
                and str(p.get("pageNumber") or "").isdigit()):
            out[int(p["leafNum"])] = int(p["pageNumber"])
    return out


def volume_pages(identifier: str, cache: str, overlay: dict) -> list:
    """The volume's pages as the shared cache holds them, with `overlay`
    ({leaf: TSV text}) laid over in memory: [(lines, printed page, leaf)],
    each word carrying its box (`keep_margin` needs it). Reads, never
    writes, never fetches."""
    leaves = [int(m.group(1))
              for f in glob.glob(ot.tsv_path(identifier, "*", cache, ot.LANG))
              if (m := re.search(ot.tsv_glob_re(ot.LANG), f))]
    leaves += list(overlay)
    if not leaves:
        raise LostPagesError(f"{identifier}: no leaf of it in {cache}")
    numbers = page_numbers(identifier, cache)
    pages = []
    for leaf in range(max(leaves) + 1):
        if leaf in overlay:
            text = overlay[leaf]
        else:
            path = ot.tsv_path(identifier, leaf, cache, ot.LANG)
            text = ot._read_tsv(path) if os.path.exists(path) else ""
        pages.append((ot.tsv_to_page(text, boxes=True) if text else [],
                      numbers.get(leaf), leaf))
    return pages


def parse(identifier: str, reign: str, layout: str, pages: list) -> list:
    if layout == "ipm":
        return list(_parse_pages_ipm(pages, identifier, reign, source="ia"))
    if layout != "calendar":
        raise LostPagesError(f"{identifier}: layout {layout!r} is neither"
                             " 'calendar' nor 'ipm'")
    return list(_parse_pages(pages, identifier, reign, True, source="ia",
                             keep_margin=True))


def norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def key(row: dict) -> tuple:
    """A parsed row's identity, `regnalmisread.page_witness`'s: its leaf,
    date text and words."""
    return (row["leaf"], row.get("raw_date_text") or "", row["entry_text"])


def opens_a_stored_row(text: str, window: list) -> bool:
    """Whether a parsed row is one of `window`'s stored rows read again: the
    stored rows of its own gap (the leaf before it and the next leaf a row
    is filed on), never the whole volume, where 76 of cpr35's 889 short rows
    open as another row does ("Vacated by surrender and nothing was done.").
    Two long readings are one where their first `OPENING` characters agree;
    a short one where the texts are the same, or the shorter, of at least
    `MIN_OPENING` characters, opens the longer (a row read again with more
    or less of its end). A row taken for a stored one wrongly refuses its
    volume, as a moved row no rule allows; one taken for new wrongly is
    refused unless it stands on a lost leaf."""
    head = norm(text)
    for s in window:
        if len(head) >= OPENING and len(s) >= OPENING:
            if head[:OPENING] == s[:OPENING]:
                return True
            continue
        short, long_ = sorted((head, s), key=len)
        if short == long_ or (len(short) >= MIN_OPENING
                              and long_.startswith(short)):
            return True
    return False


def gap_window(stored: list, leaf: int) -> list:
    """The normalised texts of the stored rows on the last leaf at or before
    `leaf` that holds one and on the first leaf after it that does."""
    leaves = sorted({s["leaf"] for s in stored if s["leaf"] is not None})
    lo = max((L for L in leaves if L <= leaf), default=None)
    hi = min((L for L in leaves if L > leaf), default=None)
    return [norm(s["entry_text"]) for s in stored
            if s["leaf"] is not None and s["leaf"] in (lo, hi)]


def fallback_moved(before: list, after: list) -> set:
    """The leaves a calendar's fallback split cuts, where laying the pages
    over moves that split: on them the two parses may read other rows, and
    no row of them is the pass's to write. Empty where the fallback held."""
    own_a, fb_a = _page_splits([lines for lines, _, _ in before])
    own_b, fb_b = _page_splits([lines for lines, _, _ in after])
    if fb_a == fb_b:
        return set()
    return {leaf for (lines, _, leaf), a, b in zip(after, own_a, own_b)
            if a is None and b is None and not is_index_page(lines)}


def reaches(rows: list, last_leaf: int) -> dict:
    """{key: the leaves a row may run over}, from its own leaf to the next
    leaf a row of the same parse is filed on (the volume's last leaf for the
    last): a row whose words go on over a page the moved fallback splits is
    read otherwise there too. The acts split out of one parsed entry share
    its leaf, so it is the next LATER leaf that bounds them: the last entry
    of `blacgoog` is filed on leaf 478 and runs 95,450 characters over the
    publisher's catalogue on leaves 479 to 529, every one of them cut by the
    fallback split leaf 57's words move."""
    out = collections.defaultdict(set)
    group, bound = None, last_leaf     # walked backwards: the leaf the
    for r in reversed(rows):           # group after this row begins on
        if group is not None and r["leaf"] != group:
            bound = group
        group = r["leaf"]
        out[key(r)] |= set(range(r["leaf"], max(r["leaf"], bound) + 1))
    return out


def trailing(rows: list, keys: set, leaf: int) -> set:
    """The keys of the last entry `rows` file on `leaf` (its first act and
    the acts split after it), where each is in `keys`: the end of the leaf,
    where a continuation printed on the lost page joins."""
    on = [r for r in rows if r["leaf"] == leaf]
    out = set()
    for r in reversed(on):
        k = key(r)
        if k not in keys:
            break
        out.add(k)
        if r.get("act_index") in (0, None):     # the entry's first act: the
            break                               # last entry ends here
    return out


def common_suffix(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def held_tail(act_text: str, stored: list) -> tuple | None:
    """(slug, start, end, chars) of the stored row that ends with this act's
    end, or None. The plain parse glued the next page's opening to the last
    act before a blank leaf, so where a new act runs over the page turn a
    stored row ends with the same words it does. Compared after collapsing
    runs of space, and the span given back in the stored text's own
    characters."""
    want = norm(act_text)
    best = None
    for slug, text in stored:
        n = common_suffix(norm(text), want)
        if n >= MIN_TAIL and (best is None or n > best[1]):
            best = (slug, n, text)
    if best is None:
        return None
    slug, n, text = best
    # map the normalised suffix back to the stored text's own offsets
    seen, start = 0, len(text)
    while start > 0 and seen < n:
        start -= 1
        ch = text[start]
        if not ch.isspace() or (start + 1 < len(text)
                                and not text[start + 1].isspace()):
            seen += 1
    while start < len(text) and text[start].isspace():
        start += 1
    return slug, start, len(text), len(text) - start


def day_ends_doubtful(raw: str | None) -> bool:
    md = margin_month_day(raw)
    return bool(md) and str(md[1])[-1] in DOUBTFUL_DIGITS


def date_verdict(row: dict, layout: str, printed_year: int | None,
                 days: dict, printed: int = 1) -> tuple[bool, str]:
    """(written dated, why). A calendar act keeps its date only where the
    year its page prints is the parser's year, its day, if it ends in 3 or
    8, was read on the scan, and no reading of its day on the scan prints
    another; an inquisition keeps its writ's date.
    `printed` is how many entries of its leaf carry its date text: each
    prints it once, and each must have been read at its own place (`y`),
    so one reading cannot vouch for another printed date (leaf 380 prints
    `Nov. 28.` twice, Tesseract reading the second at confidence 51)."""
    if not row.get("entry_date"):
        return False, "the parser reads no date"
    if layout == "ipm":
        return True, "the date its own writ gives"
    page = row.get("page_year") or printed_year
    if page is None:
        return False, "no year read on its page"
    if page != row.get("year"):
        return False, (f"{YEAR_REFUTED}: it prints {page}, the parser"
                       f" gives {row.get('year')}")
    raw = row.get("raw_date_text") or ""
    doubtful = day_ends_doubtful(raw)
    # A reading of the day on its scan is asked of any day it was made for,
    # not only one ending in 3 or 8: leaf 423 is heavily inked, and its
    # `March 20.` was read `March 29.` (read 2026-12-12).
    seen = days.get((row["leaf"], raw)) or []
    if doubtful and not seen:
        return False, (f"its day {raw!r} ends in 3"
                       " or 8 and was not read on the scan")
    if seen:
        if any(s["status"] != "confirmed" for s in seen):
            return False, (f"its day {raw!r} could not"
                           " be settled on the scan")
        other = sorted({s["printed"] for s in seen if s["printed"] != raw})
        if other:
            # every day it prints for this date text: two rows split from one
            # entry carry one date text, each beside its own printed day
            return False, (f"its scan prints {', '.join(map(repr, other))}"
                           f" where the parser read {raw!r}")
        places = {s["y"] for s in seen}
        if doubtful and len(places) < printed:
            return False, (f"{len(places)} of the {printed} places its leaf"
                           f" prints {row.get('raw_date_text')!r} were read")
    return True, f"its page prints {page}"


def under_its_head(row: dict, reign: str, heads: dict) -> dict | None:
    """The row re-dated under the number its head prints, or None.

    `heads` is `heads_seen.csv` for this volume ({leaf: reading}, as
    `etl.regnalturnover.read_heads_seen` reads it). Where the head in force
    over the row, read from one leaf (`regnal_leaf`; a range is
    `etl.regnalturnover --range`'s), was read on its scan (`confirmed`) and
    the reading records the figure the parser read there and prints another
    number, that number gives the row's own month and day a year, as
    `etl.regnalmisread --heads-seen` gives it to the stored rows under the
    same head: -> {"row": a copy with its date, year and regnal number
    moved, "leaf", "read", "printed"}. The parser's reading is untouched; the
    page's printed year is asked by `date_verdict` after, and a page printing
    two years is refused by the survey (it can hand an act another act's
    year). Two characters admit every pair of figures, so no character test
    can say a head was misread: the scan can."""
    leaf = row.get("regnal_leaf")
    if leaf is None or row.get("regnal_from") is not None:
        return None
    head = heads.get(leaf)
    if not head or head.get("status") != "confirmed":
        return None
    figure = row.get("regnal_year")
    printed = (head.get("printed") or "").strip()
    if figure is None or head.get("read") != figure or not printed.isdigit():
        return None
    number = int(printed)
    if number == figure or not row.get("entry_date"):
        return None
    king = row.get("reign") or reign
    if king != reign:
        return None
    _, month, day = (int(x) for x in str(row["entry_date"]).split("-"))
    year = reigns.reign_year_exact(king, number, month, day)
    iso = real_date(year, month, day) if year else None
    if iso is None:
        return None
    return {"row": dict(row, entry_date=iso, year=year, regnal_year=number),
            "leaf": leaf, "read": figure, "printed": number}


def stored_rows(conn, identifier: str,
                added: frozenset | set = frozenset()) -> tuple[int, list]:
    """The volume's id and its stored rows in order, less the rows this pass's
    own ledger added and the corpus still holds as that reading (`added`):
    read with them, every new act opens a stored row and the volume is
    refused, so an --apply on an applied corpus could never add nothing."""
    vol = conn.execute("SELECT id FROM volumes WHERE volume_code LIKE ?",
                       ("%/ia_" + identifier,)).fetchall()
    if len(vol) != 1:
        raise LostPagesError(f"{identifier}: {len(vol)} volumes in the corpus"
                             " end with it")
    rows = conn.execute(
        "SELECT slug, leaf, entry_order, entry_text, source FROM entries"
        " WHERE volume_id = ? ORDER BY entry_order", (vol[0][0],)).fetchall()
    return vol[0][0], [dict(zip(("slug", "leaf", "entry_order", "entry_text",
                                 "source"), r)) for r in rows
                       if r[0] not in added]


def survey_volume(conn, identifier: str, reign: str, layout: str,
                  overlay: dict, printed_years: dict, days: dict,
                  cache: str, added: frozenset | set = frozenset(),
                  heads: dict | None = None) -> dict:
    """One volume read with and without its lost pages: its new acts, each
    with its date verdict, its held tail, its order and slug; the rows the
    two parses read otherwise and whether each is allowed; and the refusal,
    if any. `heads` is `heads_seen.csv` for this volume ({leaf: reading}):
    none (the default) dates no act under a head read on its scan. Reads
    only."""
    heads = heads or {}
    before_pages = volume_pages(identifier, cache, {})
    after_pages = volume_pages(identifier, cache, overlay)
    A = parse(identifier, reign, layout, before_pages)
    B = parse(identifier, reign, layout, after_pages)
    vid, stored = stored_rows(conn, identifier, added)
    slugs = {s["slug"] for s in stored}

    kA, kB = collections.Counter(map(key, A)), collections.Counter(map(key, B))
    only_b = [r for r in B if kB[key(r)] > kA[key(r)]]
    only_a = [r for r in A if kA[key(r)] > kB[key(r)]]
    new = [r for r in only_b
           if not opens_a_stored_row(r["entry_text"],
                                     gap_window(stored, r["leaf"]))]
    new_keys = {key(r) for r in new}

    # what else the two parses read otherwise, and whether each is allowed
    laid = sorted(overlay)
    moved_b = {key(r) for r in only_b} - new_keys
    moved_a = {key(r) for r in only_a}
    allowed, tail_of_leaf = set(), set()
    for L in laid:
        prev = [r["leaf"] for r in A if r["leaf"] < L]
        if not prev:
            continue
        leaf = max(prev)
        allowed |= trailing(A, moved_a, leaf)
        at_end = trailing(B, moved_b | new_keys, leaf)
        allowed |= at_end - new_keys
        tail_of_leaf |= at_end & new_keys
    # A new act stands on a lost leaf, or is a later act of the last entry
    # before one (the sub-act printed atop page 402, filed on leaf 410 by
    # the parser's rule that a sub-act takes its act's leaf). Anything else
    # the second parse alone holds is a stored row read so otherwise that its
    # opening moved: it refuses the volume, never joins its acts.
    blocked = [f"leaf {r['leaf']} {r.get('raw_date_text')!r}: new and on no"
               f" lost leaf: {norm(r['entry_text'])[:60]!r}" for r in new
               if r["leaf"] not in overlay
               and not (r.get("act_index") and key(r) in tail_of_leaf)]
    fallback = (fallback_moved(before_pages, after_pages)
                if layout == "calendar" else set())
    last_leaf = len(after_pages) - 1
    span = reaches(A, last_leaf)
    for k, leaves in reaches(B, last_leaf).items():
        span[k] |= leaves
    recut = {k for k in (moved_a | moved_b) - allowed if span[k] & fallback}
    unexplained = sorted(
        (k for k in (moved_a | moved_b) if k not in allowed | recut),
        key=lambda k: (k[0], k[1], k[2][:40]))

    # how many entries of each leaf print each date text: a doubtful day is
    # dated only where every one of them was read at its own place
    printed = collections.Counter(
        (r["leaf"], r.get("raw_date_text") or "") for r in B
        if r.get("act_index") in (0, None))

    # order, slug and held tails for the new acts, in the second parse's order
    acts, per_gap = [], collections.Counter()
    stored_by_order = sorted(stored, key=lambda s: s["entry_order"])
    for r in new:
        at = [s for s in stored_by_order if s["leaf"] is not None
              and s["leaf"] <= r["leaf"]]
        before = at[-1] if at else None
        after = next((s for s in stored_by_order
                      if before is None
                      or s["entry_order"] > before["entry_order"]), None)
        gap = before["entry_order"] if before else 0
        if gap != int(gap):
            # a stored row with a fractional order is one this pass added
            # whose reading has since moved (`added_slugs` sets aside only
            # rows still held as written): a later pass rewrote it, and the
            # gap's acts wait for a reading of what happened
            blocked.append(f"leaf {r['leaf']}: the row before, {before['slug']},"
                           f" holds the fractional order {gap}: a row this"
                           " pass added whose reading has moved")
            continue
        gap = int(gap)
        per_gap[gap] += 1
        k = per_gap[gap]
        order = gap + k / 100
        base = (before or after)["slug"].rsplit("-", 1)[0]
        suffix = "abcdefghijklmnopqrstuvwxyz"[k - 1] if k <= 26 else f"z{k}"
        slug = f"{base}-{gap:05d}{suffix}"
        consecutive = (before is not None and after is not None
                       and after["entry_order"] == before["entry_order"] + 1
                       and (after["leaf"] or 0) > r["leaf"])
        n_printed = printed[(r["leaf"], r.get("raw_date_text") or "")]
        # the head in force read on its scan gives the act its year where its
        # page prints ONE year and that year: a page with no year read, two, or
        # another leaves the act as the parser read it (`--heads-seen`'s
        # `_HELD_NO_YEAR`, `_HELD_TWO_YEARS`, `_HEADS_ANOTHER`)
        seen = (under_its_head(r, reign, heads) if layout == "calendar"
                else None)
        page = r.get("page_year") or printed_years.get(r["leaf"])
        if seen and (page is None or len(set(r.get("page_years") or ())) > 1):
            seen = None
        read = seen["row"] if seen else r
        dated, why = date_verdict(read, layout, printed_years.get(r["leaf"]),
                                  days, n_printed)
        if seen and why.startswith(YEAR_REFUTED):
            seen, read = None, r
            dated, why = date_verdict(r, layout, printed_years.get(r["leaf"]),
                                      days, n_printed)
        if seen:
            why = f"{why}; " + HEAD_READ.format(**seen)
        tail = None     # asked below, of the gap's last act alone
        # A regnal number the page refutes is withheld with the year: page
        # 402's acts carry 7 under leaf 410's head `‘7 RICHARD I1.` (11 read
        # as 7), a year the reign had, which the entry page would print as
        # the record's own. One the reign never had (41) the page hides as
        # "not read" already, and `etl.regnalmisread` repairs it.
        refuted = not dated and why.startswith(YEAR_REFUTED)
        acts.append({
            "leaf": r["leaf"], "page_number": r.get("page_number"),
            "raw_date_text": r.get("raw_date_text"),
            "entry_date": read.get("entry_date") if dated else None,
            "parsed_date": r.get("entry_date"),
            "date_confidence": "inferred" if dated else "uncertain",
            "year": read.get("year") if dated else None,
            "month": r.get("month") if dated else None,
            "parsed_year": r.get("year"), "page_year": r.get("page_year"),
            "regnal_year": None if refuted else read.get("regnal_year"),
            "parsed_regnal_year": r.get("regnal_year"),
            "head_read": ({k: seen[k] for k in ("leaf", "read", "printed")}
                          if seen else None),
            "reign": r.get("reign"), "membrane": r.get("membrane"),
            "source_url": r.get("source_url"),
            "source_ref": r.get("source_ref"), "folio": r.get("folio"),
            "ocr_confidence": r.get("ocr_confidence"),
            "has_warranty": r.get("has_warranty"),
            "raw_location_text": r.get("raw_location_text"),
            "primary_type": r.get("primary_type"), "dated": dated, "why": why,
            "entry_order": order, "slug": slug,
            "slug_free": slug not in slugs,
            "before": before["slug"] if before else None,
            "after": after["slug"] if after else None,
            "between_consecutive": consecutive,
            "held_tail": tail, "chars": len(r["entry_text"]),
            "opening": norm(r["entry_text"])[:80],
            "entry_text": r["entry_text"],
        })
    # An act runs over a page turn only at the end of its gap, and the row
    # that holds its end is the stored row before the gap, which the plain
    # parse glued the next page's opening to. Asked of every stored row, a
    # common ending is a formula: leaf 380's mortmain licence ends as
    # `-02874` does for 63 characters, and leaf 422's prebend as `-03713`.
    last = {}
    for a in acts:
        last[a["before"]] = a
    by_slug = {s["slug"]: s for s in stored}
    for before, a in last.items():
        if before in by_slug:
            a["held_tail"] = held_tail(
                a["entry_text"], [(before, by_slug[before]["entry_text"])])
    # The stored row before each gap, read again with the page back: what of
    # its own words the lost page printed (its continuation, held by no row:
    # recorded, never completed, decision 1) and what it borrowed.
    gaps = []
    for before in sorted(last, key=lambda b: by_slug[b]["entry_order"]
                         if b in by_slug else 0):
        if before not in by_slug:
            continue
        stored_text = norm(by_slug[before]["entry_text"])
        tail = last[before]["held_tail"]
        n_tail = common_suffix(stored_text, norm(last[before]["entry_text"])
                               ) if tail else 0
        # compared parse with parse: the stored row is the ingest's reading,
        # which today's parser may give otherwise (710 rows of cpr35). The
        # two readings share an opening; past it the plain parse holds what
        # it glued (the next page's head, or a borrowed end) and the parse
        # with the page back holds the row's own continuation.
        leaf = by_slug[before]["leaf"]
        on_a = [norm(r["entry_text"]) for r in A if r["leaf"] == leaf]
        read_a = on_a[-1] if on_a else ""
        read_b = next((norm(r["entry_text"]) for r in reversed(B)
                       if r["leaf"] == leaf and key(r) not in new_keys
                       and norm(r["entry_text"])[:MIN_OPENING]
                       == read_a[:MIN_OPENING]), "")
        shared = 0
        while (shared < len(read_a) and shared < len(read_b)
               and read_a[shared] == read_b[shared]):
            shared += 1
        gaps.append({"before": before, "stored_chars": len(stored_text),
                     "borrowed": n_tail, "shared": shared,
                     "glued": len(read_a) - shared,
                     "continues_on": len(read_b) - shared,
                     "new_acts": sum(a["before"] == before for a in acts)})
    for a in acts:
        if not a["slug_free"]:
            blocked.append(f"{a['slug']} is a stored row's slug")
        if not a["between_consecutive"]:
            blocked.append(f"{a['slug']} sits after {a['before']} and before"
                           f" {a['after']}, which are not consecutive rows")
    for gap, n in per_gap.items():
        if n >= 100:
            blocked.append(f"{n} acts after order {gap}: k/100 reaches the"
                           " next row's order")
    return {"identifier": identifier, "volume_id": vid, "layout": layout,
            "gaps": gaps, "blocked": blocked,
            "before": len(A), "after": len(B), "stored": len(stored),
            "laid": laid, "only_after": len(only_b), "only_before": len(only_a),
            "new": acts, "allowed": len(allowed & (moved_a | moved_b)),
            "fallback_leaves": len(fallback), "recut": len(recut),
            "unexplained": [list(k[:2]) + [k[2][:60]] for k in unexplained],
            "refused": bool(unexplained or blocked)}


def survey(conn, ledger: list, days_rows: list, pages_dir: str = PAGES,
           cache: str = CACHE, added: frozenset | set = frozenset(),
           heads: dict | None = None) -> dict:
    """Every volume the ledger names, read with and without its pages, the
    rows this pass added (`added_slugs`) set aside as no stored reading.
    `heads` is `heads_seen.csv` as `read_heads_seen` reads it
    ({(identifier, leaf): reading}); None reads the tracked file, which a
    missing or unreadable file refuses rather than reading as no head."""
    if heads is None:
        from etl.regnalturnover import read_heads_seen
        heads = read_heads_seen(HEADS)
    laid, refused_pages = laid_pages(ledger, pages_dir)
    days = collections.defaultdict(list)
    for d in days_rows:
        days[(d["identifier"], int(d["leaf"]), d["raw_date_text"])].append(d)
    volumes = {}
    for row in ledger:
        volumes.setdefault(row["identifier"], (row["reign"], row["layout"]))
    out = {"refused_pages": refused_pages, "volumes": []}
    for ident, (reign, layout) in volumes.items():
        overlay = {leaf: text for (i, leaf), text in laid.items()
                   if i == ident}
        if not overlay:
            continue
        printed = {int(r["leaf"]): int(r["printed_year"]) for r in ledger
                   if r["identifier"] == ident and r["printed_year"]
                   and r["status"] == "confirmed"}
        vol_days = {(leaf, raw): v for (i, leaf, raw), v in days.items()
                    if i == ident}
        vol_heads = {leaf: v for (i, leaf), v in heads.items() if i == ident}
        out["volumes"].append(survey_volume(conn, ident, reign, layout,
                                            overlay, printed, vol_days,
                                            cache, added=added,
                                            heads=vol_heads))
    return out


def tail_rows(result: dict) -> list:
    """The proposed folds of the stored rows' borrowed tails."""
    out = []
    for vol in result["volumes"]:
        if vol["refused"]:
            continue
        for act in vol["new"]:
            if not act["held_tail"]:
                continue
            slug, start, end, chars = act["held_tail"]
            out.append({
                "slug": slug, "start": start, "end": end, "chars": chars,
                "held_by_leaf": act["leaf"], "held_by_opening": act["opening"],
                "status": "proposed", "decided_by": "",
                "note": (f"the last {chars} characters of this row are the end"
                         f" of an act that begins on leaf {act['leaf']} (page"
                         f" {act['page_number']}), a page the Archive did not"
                         " serve when the volume was read, so the parser"
                         " glued the next page's opening to this row; the"
                         " act, added whole, holds them too. Fold them at"
                         " view time, never cut them (decision 1)")})
    return out


def write_tails(rows: list, path: str = TAILS) -> int:
    """Write the proposed tails, keeping a decided row as it stands."""
    kept = {}
    if os.path.exists(path):
        for r in read_csv(path, TAIL_FIELDS):
            if r["status"] != "proposed":
                kept[r["slug"]] = r
    merged = dict(kept)
    for r in rows:
        merged.setdefault(r["slug"], r)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TAIL_FIELDS)
        w.writeheader()
        for slug in sorted(merged):
            w.writerow(merged[slug])
    return len(merged)


# The write. A new act is inserted with the 24 columns `etl.aalt.ingest`
# writes for a parsed act, and `data/aalt/lost_page_rows.csv` records every
# cell as the corpus holds it after the insert, one row an act. Nothing a
# stored row holds is touched either way (decision 1): the apply only
# inserts, and the revert deletes only a row its own ledger added that still
# holds every cell as written and that no other table points at, so a row a
# later pass wrote over, or a companion's derived rows point at, stays and is
# named, and its own revert comes first.
ROWS = os.path.join("data", "aalt", "lost_page_rows.csv")
COMPANIONS = os.path.join("data", "aalt", "lost_page_companions.csv")
ROW_COLUMNS = ["slug", "volume_id", "roll_type_id", "monarch_id", "membrane",
               "source", "source_url", "source_ref", "raw_date_text",
               "entry_date", "date_confidence", "year", "month",
               "regnal_year", "raw_location_text", "entry_text",
               "entry_order", "text_hash", "primary_type", "n_items",
               "ocr_confidence", "page_number", "leaf", "folio"]
TEXT_COLUMNS = {"slug", "membrane", "source", "source_url", "source_ref",
                "raw_date_text", "entry_date", "date_confidence",
                "raw_location_text", "entry_text", "text_hash",
                "primary_type", "folio"}
ROW_FIELDS = (["slug", "identifier"] + ROW_COLUMNS[1:]
              + ["status", "decided_by", "note"])
# The reading a row is: what makes it this act at this place in this book.
# A later pass may move a date, a regnal year or an act type on an added row
# (the companions do); it may not move these.
READING = ("slug", "volume_id", "source", "source_url", "entry_text",
           "text_hash", "entry_order", "page_number", "leaf")


def _cell(value) -> str:
    return "" if value is None else str(value)


def _stored(conn, slug: str) -> tuple[int, dict] | None:
    row = conn.execute(f"SELECT id, {', '.join(ROW_COLUMNS)} FROM entries"
                       " WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        return None
    return row[0], {c: _cell(v) for c, v in zip(ROW_COLUMNS, tuple(row)[1:])}


def _same(value, recorded: str) -> bool:
    """A survey's value against a ledger cell: numbers as numbers (the
    corpus stores an INTEGER-affinity 3.0 as 3), anything else as text."""
    a = _cell(value)
    try:
        return float(a) == float(recorded)
    except ValueError:
        return a == recorded


def _moved(held: dict, written: dict, columns) -> list:
    return [c for c in columns if held[c] != written[c]]


def held_by_another_scan(conn, result: dict) -> dict:
    """{identifier: {page: [slugs]}} of the volumes whose new acts stand on a
    page another volume's rows hold coordinates on: a scan of the same book
    whose reading of those pages the corpus already holds. The inquisitions'
    nos. 32 to 36, lost from `cu31924011387804`, are canonical rows of
    `calendarofinquis02lond` (cipm05.27.1 on; the two scans are not paired,
    a `proposed` row of scan_duplicates.csv): added, they would be read
    twice over, and `etl.identity` would move the twin's served coordinates
    (it refuses to). No coordinates table, nothing to ask."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table'"
                        " AND name = 'entry_identity'").fetchone():
        return {}
    out = {}
    for vol in result["volumes"]:
        editions = sorted(r[0] for r in conn.execute(
            "SELECT DISTINCT substr(i.stable_id, 1, instr(i.stable_id, '.') - 1)"
            " FROM entry_identity i JOIN entries e ON e.id = i.entry_id"
            " WHERE e.volume_id = ?", (vol["volume_id"],)))
        pages = sorted({a["page_number"] for a in vol["new"]
                        if a.get("page_number") is not None})
        found = {}
        for ed in editions:
            for p in pages:
                others = [r[0] for r in conn.execute(
                    "SELECT e.slug FROM entry_identity i JOIN entries e"
                    " ON e.id = i.entry_id WHERE i.stable_id GLOB ?"
                    " AND e.volume_id != ? ORDER BY i.stable_id",
                    (f"{ed}.{p}.*", vol["volume_id"]))]
                if others:
                    found.setdefault(p, []).extend(others)
        if found:
            out[vol["identifier"]] = found
    return out


def rows_to_add(conn, result: dict) -> list:
    """The rows the survey's new acts make, each with the 24 columns the
    ingest writes. A page or volume the survey refuses refuses them all: the
    68 acts are one reading of eleven pages, and a write of some of them would
    file a gap's acts without the acts either side of them."""
    if result["refused_pages"]:
        raise LostPagesError(f"{len(result['refused_pages'])} pages refused"
                             f" (first: {result['refused_pages'][0]})")
    refused = [v["identifier"] for v in result["volumes"] if v["refused"]]
    if refused:
        raise LostPagesError(f"the survey refuses {', '.join(refused)}")
    monarchs = {code: mid for mid, code in
                conn.execute("SELECT id, short_code FROM monarchs")}
    aside = held_by_another_scan(conn, result)
    out = []
    for vol in result["volumes"]:
        if vol["identifier"] in aside:
            continue
        got = conn.execute("SELECT roll_type_id, monarch_id FROM volumes"
                           " WHERE id = ?", (vol["volume_id"],)).fetchone()
        if got is None:
            raise LostPagesError(f"{vol['identifier']}: volume"
                                 f" {vol['volume_id']} is not in the corpus")
        roll_id, mon_id = tuple(got)
        for a in vol["new"]:
            text = a["entry_text"]
            row = {"slug": a["slug"], "identifier": vol["identifier"],
                   "volume_id": vol["volume_id"], "roll_type_id": roll_id,
                   # the act's own reign files it, as the ingest's does
                   "monarch_id": monarchs.get(a.get("reign"), mon_id),
                   "source": "ia", "text_hash": text_hash(text or ""),
                   "n_items": 1, "entry_text": text,
                   "entry_order": a["entry_order"]}
            for c in ROW_COLUMNS:
                row.setdefault(c, a.get(c))
            row.update({
                "status": "proposed", "decided_by": "",
                "note": (f"an act printed on leaf {a.get('leaf')} (page"
                         f" {a.get('page_number')}), a page the Archive"
                         " served as its outage page when the volume was"
                         " read, read again (lost_pages.csv) and added by"
                         " etl.lostpages; its date: " + (a.get("why") or ""))})
            out.append(row)
    return out


def _save_rows(rows: list, path: str, replace: bool = True) -> str:
    order = sorted(rows, key=lambda r: (r["identifier"],
                                        float(r["entry_order"] or 0),
                                        r["slug"]))
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ROW_FIELDS)
        w.writeheader()
        for r in order:
            w.writerow({k: r.get(k, "") for k in ROW_FIELDS})
    if replace:
        os.replace(tmp, path)
    return tmp


def apply_rows(conn, rows: list, path: str = ROWS) -> dict:
    """Insert the rows, recording every cell first. A row the ledger added
    and the corpus still holds as that reading is not added twice; a slug any
    other row holds refuses the whole write, nothing written."""
    old = ({r["slug"]: r for r in read_csv(path, ROW_FIELDS)}
           if os.path.exists(path) else {})
    todo, already = [], []
    for r in rows:
        got = _stored(conn, r["slug"])
        if got is None:
            todo.append(r)
            continue
        prev = old.get(r["slug"])
        if (prev and prev["status"] == "acted"
                and not _moved(got[1], prev, READING)):
            now = [c for c in READING if not _same(r[c], prev[c])]
            if now:
                raise LostPagesError(
                    f"{r['slug']}: the survey now reads it otherwise ("
                    + ", ".join(now) + ") than the ledger added it: --revert"
                    " first, nothing written")
            already.append(r["slug"])
            continue
        raise LostPagesError(f"{r['slug']} is held by a row this ledger did"
                             " not add as that reading: nothing written")
    if not todo:
        return {"added": 0, "already": len(already)}
    ledger = dict(old)
    try:
        for r in todo:
            conn.execute(
                f"INSERT INTO entries ({', '.join(ROW_COLUMNS)}) VALUES"
                f" ({', '.join('?' * len(ROW_COLUMNS))})",
                [r[c] for c in ROW_COLUMNS])
            _, held = _stored(conn, r["slug"])
            ledger[r["slug"]] = {**r, **held, "status": "acted"}
        _save_rows(list(ledger.values()), path)     # the record before the corpus
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"added": len(todo), "already": len(already)}


def _pointing(conn) -> list:
    """Every (table, column, kind) that can point at an entry: by its id (a
    column ending `entry_id`, or one declared `REFERENCES entries`, as
    `entry_links.other_id` and `entry_rereadings.other_id` are, and an added
    row, with the highest id, is always the `other_id` of its pair), by its
    slug (a column ending `_slug`: `entry_furniture.entry_slug`,
    `person_lives.death_slug`), by its address (a column ending `_path`:
    `url_redirects`), or by its id as text (`attestations.native_ref`, which
    `etl.federate` writes as `CAST(e.id AS TEXT)`). A column that names
    another kind of thing finds nothing, or finds a row it should not,
    which only makes the revert keep more."""
    out = []
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type ="
                                 " 'table' AND name NOT LIKE 'sqlite_%'"):
        try:
            cols = [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]
            refs = {r[3] for r in conn.execute(
                f'PRAGMA foreign_key_list("{table}")') if r[2] == "entries"}
        except sqlite3.DatabaseError:
            continue
        for c in cols:
            if c.endswith("entry_id") or (c in refs and c != "id"):
                out.append((table, c, "id"))
            elif c.endswith("_slug"):
                out.append((table, c, "slug"))
            elif c.endswith("_path"):
                out.append((table, c, "path"))
            elif table == "attestations" and c == "native_ref":
                out.append((table, c, "ref"))
    return out


def _pointed_at(conn, pointing: list, eid: int, slug: str) -> list:
    out = []
    for t, c, kind in pointing:
        value = {"id": eid, "slug": slug, "path": "/entry/" + slug,
                 "ref": str(eid)}[kind]
        if conn.execute(f'SELECT 1 FROM "{t}" WHERE "{c}" = ? LIMIT 1',
                        (value,)).fetchone():
            out.append(t if c == "entry_id" else f"{t}.{c}")
    return out


# Columns of `entries` the write leaves NULL and a later pass may write:
# `etl.precompute`'s canonical flag is derived for every row and is no write
# over an added one; any other is.
DERIVED_FOR_EVERY_ROW = {"id", "is_canonical"}


def _unrecorded_written(conn, eid: int) -> list:
    cols = [r[1] for r in conn.execute("PRAGMA table_info(entries)")
            if r[1] not in ROW_COLUMNS and r[1] not in DERIVED_FOR_EVERY_ROW]
    if not cols:
        return []
    row = conn.execute(f"SELECT {', '.join(cols)} FROM entries WHERE id = ?",
                       (eid,)).fetchone()
    return [c for c, v in zip(cols, tuple(row)) if v is not None]


def _revert_loop(conn, ledger: dict) -> tuple[list, list, list]:
    """Inside the caller's transaction, delete every row the ledger added
    that the corpus still holds as written and that no other table points
    at; name every other. Marks the deleted `withdrawn` in `ledger`."""
    pointing = _pointing(conn)
    deleted, left, absent = [], [], []
    for slug, r in ledger.items():
        if r["status"] != "acted":
            continue
        got = _stored(conn, slug)
        if got is None:
            absent.append(slug)
            continue
        eid, held = got
        moved = (_moved(held, r, ROW_COLUMNS)
                 + _unrecorded_written(conn, eid))
        if moved:
            left.append((slug, "a later pass wrote " + ", ".join(moved)))
            continue
        refs = _pointed_at(conn, pointing, eid, slug)
        if refs:
            left.append((slug, "pointed at by " + ", ".join(refs)))
            continue
        conn.execute("DELETE FROM entries WHERE id = ?", (eid,))
        ledger[slug] = {**r, "status": "withdrawn"}
        deleted.append(slug)
    return deleted, left, absent


def revert_rows(conn, path: str = ROWS) -> dict:
    """Delete every row the ledger added that the corpus still holds as
    written and that no other table points at; name every other."""
    if not os.path.exists(path):
        raise LostPagesError(f"{path}: no ledger, nothing to revert")
    ledger = {r["slug"]: r for r in read_csv(path, ROW_FIELDS)}
    try:
        deleted, left, absent = _revert_loop(conn, ledger)
        # the corpus before the record: a revert whose commit fails leaves
        # the ledger saying `acted` over rows still there, and one that dies
        # after the commit leaves it saying `acted` over rows gone, which the
        # gate fails and --apply puts back. The other order would leave rows
        # the ledger calls withdrawn, which nothing could reach again.
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    if deleted:
        _save_rows(list(ledger.values()), path)
    return {"deleted": len(deleted), "left": left, "absent": absent}


# Of the companions' rows, those the revert order works out again from the
# corpus after the transaction: `stamp_corpus` the stamps in `meta` (and
# `etl.precompute` its own there), `etl.precompute --only facets` the facet
# counts (rebuilt by DELETE and INSERT, as every date write's companions
# rebuild them), `recount_stored_totals` the stored totals. A row a later
# pass wrote there is left and named and refuses nothing; a row left
# anywhere else is a later pass's work on the companions' own rows, and
# refuses the revert (the review of 2026-12-15, its finding 2). `None`: every
# row and column of the table.
WORKED_OUT_AGAIN = {("meta", None), ("facet_counts", None),
                    ("volumes", "entry_count"), ("locations", "entry_count")}


def _worked_out_again(row: dict) -> bool:
    return ((row["table"], None) in WORKED_OUT_AGAIN
            or (row["change"] == "changed"
                and (row["table"], row["column"]) in WORKED_OUT_AGAIN))


def revert_with_companions(conn, path: str = ROWS,
                           companions: str = COMPANIONS) -> dict:
    """The revert of the insert and its companions, ONE transaction. The
    review of 2026-12-15 (its finding 2): with one of the 63 written since by
    a later pass, the row ledger's revert put back every companion row of it
    and the insert's revert then left it, an entry with no identity, items,
    persons or themes. Here the row ledger's revert runs without committing,
    then the insert's loop, and the transaction commits only where the loop
    deletes every row the insert added and the row ledger leaves nothing but
    what the revert order works out again (`WORKED_OUT_AGAIN`). Else both are
    rolled back, nothing is written, both ledgers stand, and what a later
    pass wrote is named: an added row it changed or points at (`left`), an
    added row it deleted or renamed (`absent`: found by no slug), a
    companion row it changed (`left`) or replaced (found neither at its key
    nor by its content, "already gone" to the row ledger: only a stamp a
    trigger withdraws may be). Both ledgers are written before the commit
    and renamed after it, so a ledger that cannot be written fails the
    revert with nothing committed."""
    for p in (path, companions):
        if not os.path.exists(p):
            raise LostPagesError(f"{p}: no ledger, nothing to revert")
    with open(companions, newline="", encoding="utf-8") as f:
        head = next(csv.reader(f), [])
    if head != rowledger.FIELDS:
        raise LostPagesError(f"{companions}: not a row ledger (its columns"
                             f" are {', '.join(head) or 'none'})")
    ledger = {r["slug"]: r for r in read_csv(path, ROW_FIELDS)}
    tmps = []
    try:
        got = rowledger.revert(conn, companions, commit=False)
        deleted, left, absent = _revert_loop(conn, ledger)
        blocking, worked = [], []
        for named, row in zip(got["left"], got["left_rows"]):
            (worked if _worked_out_again(row) else blocking).append(named)
        for row in got["gone_rows"]:
            if not _worked_out_again(row):
                blocking.append((row["table"], row["key"],
                                 "the row is gone since"))
        committed = not left and not absent and not blocking
        if committed:
            tmps = [_save_rows(list(ledger.values()), path, replace=False),
                    rowledger.save(got["rows"], companions, replace=False)]
            conn.commit()
        else:
            conn.rollback()
    except Exception:
        conn.rollback()
        for t in (path + ".tmp", companions + ".tmp"):
            if os.path.isfile(t):
                os.remove(t)
        raise
    for tmp, p in zip(tmps, (path, companions)):
        os.replace(tmp, p)
    return {"committed": committed,
            "deleted": len(deleted) if committed else 0,
            "left": left, "absent": absent,
            "restored": got["restored"] if committed else 0,
            "gone": got["gone"] if committed else 0,
            "companions_left": blocking, "worked_out_again": worked}


def added_slugs(conn, path: str = ROWS) -> set:
    """The slugs the ledger added that the corpus still holds as that
    reading. A row whose reading moved is no longer this pass's to set aside:
    it is a stored row like any other, and the survey reads it as one."""
    if not os.path.exists(path):
        return set()
    out = set()
    for r in read_csv(path, ROW_FIELDS):
        got = _stored(conn, r["slug"]) if r["status"] == "acted" else None
        if got is not None and not _moved(got[1], r, READING):
            out.add(r["slug"])
    return out


def rows_held(conn, path: str = ROWS) -> dict:
    """The gate's question, asked of the corpus and never of the ledger's
    status alone: is every row the ledger added still there as that reading?
    A re-ingest of one of these volumes would drop them all, silently."""
    out = {"entries": 0, "missing": [], "moved": [], "written_over": []}
    if not os.path.exists(path):
        return out
    for r in read_csv(path, ROW_FIELDS):
        if r["status"] != "acted":
            continue
        out["entries"] += 1
        got = _stored(conn, r["slug"])
        if got is None:
            out["missing"].append(r["slug"])
        elif _moved(got[1], r, READING):
            out["moved"].append(r["slug"])
        elif _moved(got[1], r, ROW_COLUMNS):
            out["written_over"].append(r["slug"])
    return out


def report(result: dict) -> str:
    lines = []
    for ident, leaf, why in result["refused_pages"]:
        lines.append(f"REFUSED page {ident} leaf {leaf}: {why}")
    total = dated = 0
    for vol in result["volumes"]:
        acts = vol["new"]
        total += len(acts)
        dated += sum(a["dated"] for a in acts)
        lines.append(
            f"{vol['identifier']} ({vol['layout']}): {vol['before']} acts read"
            f" without its pages, {vol['after']} with them; {len(acts)} new"
            f" on leaves {vol['laid']}; {vol['allowed']} rows the two read"
            f" otherwise are the act before a lost leaf;"
            f" {vol['recut']} on the {vol['fallback_leaves']} leaves a moved"
            f" fallback split cuts;"
            f" {len(vol['unexplained'])} unexplained"
            + (" -> VOLUME REFUSED" if vol["refused"] else ""))
        for g in vol["gaps"]:
            lines.append(
                f"   gap after {g['before'].rsplit('-', 1)[1]}: {g['new_acts']}"
                f" new acts; the row before ({g['stored_chars']} characters"
                f" stored, {g['borrowed']} of them borrowed) is read alike for"
                f" {g['shared']}, then {g['glued']} glued without the page and"
                f" {g['continues_on']} of its own with it")
        for b in vol["blocked"][:10]:
            lines.append(f"   blocked: {b}")
        for u in vol["unexplained"][:10]:
            lines.append(f"   unexplained: leaf {u[0]} {u[1]!r} {u[2]!r}")
        by_why = collections.Counter(
            ("dated: " if a["dated"] else "undated: ") + re.sub(
                r"\d{4}|'[^']*'", "#", a["why"]) for a in acts)
        for why, n in sorted(by_why.items()):
            lines.append(f"   {n:3d} {why}")
        for a in acts:
            if a["held_tail"]:
                s = a["held_tail"]
                lines.append(f"   held tail: {s[0]} [{s[1]}:{s[2]}] {s[3]}"
                             f" characters, the end of leaf {a['leaf']}'s"
                             f" {a['opening'][:50]!r}")
            if not (a["slug_free"] and a["between_consecutive"]):
                lines.append(f"   ORDER: {a['slug']} free={a['slug_free']}"
                             f" between consecutive={a['between_consecutive']}")
    lines.append(f"{total} new acts, {dated} dated, {total - dated} undated")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m etl.lostpages",
        description="Report the acts of the lost pages (read-only).")
    ap.add_argument("db", help="the corpus, opened read-only")
    ap.add_argument("--ledger", default=LEDGER)
    ap.add_argument("--days", default=DAYS)
    ap.add_argument("--pages", default=PAGES)
    ap.add_argument("--cache", default=CACHE)
    ap.add_argument("--heads", default=HEADS,
                    help="the running heads read on their scans (default"
                         f" {HEADS}); an act under one takes the year the"
                         " head's printed number gives it")
    ap.add_argument("--json", help="write the whole survey here as JSON")
    ap.add_argument("--write-tails", action="store_true",
                    help=f"write the proposed tails to {TAILS}")
    ap.add_argument("--tails", default=TAILS)
    ap.add_argument("--apply", action="store_true",
                    help="add the new acts, recording every cell in --rows")
    ap.add_argument("--revert", action="store_true",
                    help="delete the rows --rows added that the corpus still"
                         " holds as written and nothing points at")
    ap.add_argument("--rows", default=ROWS,
                    help=f"the ledger of the rows added (default {ROWS})")
    ap.add_argument("--companions",
                    help="with --revert: the companions' row ledger"
                         f" (etl.rowledger; {COMPANIONS} for the lost"
                         " pages), reverted with the insert in ONE"
                         " transaction that commits only if both put back"
                         " every row; never revert that ledger alone first")
    args = ap.parse_args(argv)
    if args.apply and args.revert:
        print("--apply or --revert, not both: nothing written",
              file=sys.stderr)
        return 2
    if args.companions is not None and not args.revert:
        print("--companions goes with --revert: nothing written",
              file=sys.stderr)
        return 2
    if not os.path.exists(args.db):
        print(f"{args.db}: no such corpus", file=sys.stderr)
        return 2
    if args.revert and args.companions is not None:
        conn = connect(args.db)
        conn.row_factory = None
        try:
            got = revert_with_companions(conn, args.rows, args.companions)
        except LostPagesError as exc:
            print(f"Nothing reverted: {exc}", file=sys.stderr)
            return 2
        finally:
            conn.close()
        for slug, why in got["left"]:
            print(f"   left {slug}: {why}")
        for t, k, why in got["companions_left"]:
            print(f"   left {t} {k}: {why}")
        for t, k, why in got["worked_out_again"]:
            print(f"   left to work out again: {t} {k}: {why}")
        for slug in got["absent"]:
            print(f"   absent {slug}")
        if not got["committed"]:
            print(f"refused, nothing written: {len(got['left'])} rows"
                  f" {args.rows} added and {len(got['absent'])} absent,"
                  f" {len(got['companions_left'])} rows of"
                  f" {args.companions} a later pass wrote; both ledgers"
                  " stand")
            return 1
        print(f"deleted {got['deleted']} rows {args.rows} added; put back"
              f" {got['restored']} rows of {args.companions}"
              f" ({got['gone']} already gone,"
              f" {len(got['worked_out_again'])} left to work out again);"
              " then: etl.precompute --only facets, recount_stored_totals,"
              " stamp_corpus")
        return 0
    if args.revert:
        try:
            got = revert_rows(connect(args.db), args.rows)
        except LostPagesError as exc:
            print(f"Nothing reverted: {exc}", file=sys.stderr)
            return 2
        print(f"deleted {got['deleted']} rows {args.rows} added;"
              f" {len(got['left'])} left, {len(got['absent'])} absent")
        for slug, why in got["left"]:
            print(f"   left {slug}: {why}")
        for slug in got["absent"]:
            print(f"   absent {slug}")
        return 1 if got["left"] else 0
    from etl.regnalturnover import HeadsSeenUnreadable, read_heads_seen
    try:
        ledger = read_csv(args.ledger, LEDGER_FIELDS)
        days = read_csv(args.days, DAY_FIELDS)
        heads = read_heads_seen(args.heads)
        conn = connect(args.db, readonly=not args.apply)
        result = survey(conn, ledger, days, args.pages, args.cache,
                        added_slugs(conn, args.rows), heads=heads)
        if args.apply:
            got = apply_rows(conn, rows_to_add(conn, result), args.rows)
    except (LostPagesError, sqlite3.IntegrityError,
            HeadsSeenUnreadable) as exc:
        print(f"Nothing written: {exc}", file=sys.stderr)
        return 2
    print(report(result))
    for ident, pages in held_by_another_scan(conn, result).items():
        print(f"SET ASIDE {ident}: its new acts stand on pages another scan's"
              " rows hold coordinates on, so the corpus holds their reading"
              " already: " + "; ".join(f"page {p}: {', '.join(s[:3])}"
                                       for p, s in pages.items()))
    if args.apply:
        print(f"added {got['added']} rows ({got['already']} added before);"
              f" every cell in {args.rows}")
        print("companions, each narrowed to the new rows: etl.identity,"
              " etl.urlmap, etl.enrich --only-unsegmented, etl.people"
              " --link-volumes, etl.themes --only-volumes, the place link,"
              " etl.likelinks, etl.regnalmisread's number repair,"
              " etl.precompute, recount_stored_totals, stamp_corpus")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1, default=str)
    if args.write_tails:
        n = write_tails(tail_rows(result), args.tails)
        print(f"wrote {n} rows to {args.tails}")
    if result["refused_pages"] or any(v["refused"]
                                      for v in result["volumes"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
