"""An act takes the day printed beside it: the collapsed day's repair.

Measured on 2026-10-04 (`docs/review/2026-10-04-the-collapsed-day.md`):
**24,971 of the 352,194 acts this corpus places on their own page carried
ANOTHER act's day**, 18,393 of them canonical, in 94 volumes. Where Tesseract
read a page's margin column as blocks ahead of its body, `_parse_pages` opened
an entry for every margin date, found each one but the last empty at `flush`,
and gave every act on the page the last date read: leaf 87 of CPR 1388-92
prints eight acts from `June 28.` to `July 6.` under `1389.`, and all eight
carried the foot's `June 16.`. At a regnal anniversary the carried day crosses
the regnal year, so 120 rows were a year out (`-00725` to `-00730` of
`calendarpatentr02blacgoog` were dated June 1390 for acts of 1389).

THREE READINGS MUST MEET before a cell moves, and each refusal is named.

1. **The reader** below (moved here from
   `scripts/the_act_sits_under_its_year.py`, which imports it) finds each act
   by its opening words in the page's body column and reads the day printed
   beside it. It must say the act carries another act's day, printed on its
   own leaf.
2. **The parser, in Tesseract's order**, must still read the row exactly as
   stored -- `page_witness`'s key: leaf, margin text, whole reading -- so the
   repair touches only rows the parser can account for.
3. **The parser, in printed order** (`_parse_pages(..., by_position=True)`,
   2026-10-04), must give the same words on the same leaf as one act, and
   give it the day the reader prints beside it. The parser never looks for
   an act, so it is the second witness to the day, not a copy of the first.

**Two readings of one TSV share what it lost.** Where Tesseract dropped an
act's own margin date, the reader and the parser in position both give it
the date above, and the review of the first version found 5 of 7 such acts
wrong on the scans (leaf 61 of CPR 1330-34 prints `Jan. 18.` beside `-00609`,
and the TSV holds none). So a day taken from ABOVE an act, where the margin
beside it holds text that is neither a year nor a readable date, is refused
(`lost_beside`, 213 on 2026-10-04).

**The year is never the re-parse's.** Read in position the parser meets a
page's running head before its dates, and leaf 87's `18 RICHARD II.` (a 3
read as 8) puts its acts in 1394; and for 9,179 rows that already carry their
own day the parser in any order gives another year, because an earlier pass
re-dated them. So the day printed beside an act is dated by the regnal year
the row already holds, through the parser's own arithmetic (`reign_year`,
then `real_date`, as `flush` does). Where that moves the CALENDAR year, the
year printed above the act, read back, must be the same year, or the row is
refused: `close-ia_calendarclosero06offigoog-03062` holds 1330-01-23, prints
`Feb. 4.` under `1330.`, and its stored regnal year gives 1329-02-04, so its
regnal year is the doubtful part and this pass is not the one to judge it.

It writes `raw_date_text`, `entry_date`, `month` and `year` -- each only
where it changes -- through `etl.refile.write_cells`, the one cell ledger,
into `data/aalt/collapsed_day_dates.csv`. It never writes `regnal_year`,
`date_confidence`, the place, or a word of any reading: a row whose words
come out differently in position (5,387 measured) is a change of WORDS, and
is refused by name rather than half-repaired.

**The editors' note the corpus cut off its act** (2026-10-26: measured
opt-in in the second pass, read on its scans in the fourth, the default and
written in the fifth). The Roderham
presentation (`patent-ia_calendarpatentr17offigoog-01709`) is printed beside
`Sept. 4. / Ashbourn.` and held as 21 August 1331, because the corpus holds
the italic *Vacated by surrender.* under it as a row of its own (`-01710`):
the rows were cut when `etl.itemtypes.BOUNDARY_RE` still held the note rule,
`_NOT_A_BOUNDARY = {"note"}` (2026-08-08) stopped the cut, the corpus was
never re-cut, and the parser now reads act and note as one, so the second
reading above refused it. 1,858 of the 2,022 acts it refused on 2026-10-04
are that drift (`docs/review/2026-10-25-beside-sept-4-ashbourn.md` §4).
So the parser may read a row together with the ONE row after it on its
leaf, where that row is the editors' note and nothing else (one sentence, at
most `MARGINALIA_CHARS`, opening as `_MARGINALIA_RE` reads a note), in both
orders; the act takes its day, no word changes, and the note row is not
judged by it. On that path the page is asked for the year even where it does
not move (`NOTE_YEAR_REFUTED`): a note can say its act is another year's
than its roll, and 19 of the first 270 proposals sat under a page printing
another year. It was opt-in while it could not write, because `etl.verify`
asks the default survey, and it became the default in the commit that wrote
it (251 acts, 605 cells, 192 canonical). A write and the gate must read one
survey, or each fails on what the other proposes (and a write without the
notes withdraws a `proposed` row the gate asks for), so `--without-notes`
is a report only: what the survey was before 2026-10-26. The place pass
reads the 251 so too (2026-10-27): the same note row (`notes_beside`), the
same words under the margin text the day replaced. Keyed on an act's own
words it had found none of them in either reading, and 106 print another
place beside them than the one they carry; 77 took it (154 cells, 60 of
the acts canonical), and the other 29 are refused as any act would be.

**A Close Roll writ whose address the row before holds** (2026-10-28). A
writ prints its address first, on the line beside its date
(`Aug. 15. Udimore.` To Reginald de Grey, justice of Chester. Order to pay
...: leaf 68 of CCR 1296-1302), and where Tesseract read the margin ahead
of the body the parser in Tesseract's order cut the address onto the act
above it: `close-ia_calendarofcloser04grea-00379` ends with it, and
`-00380` begins at `Order`. Read in printed order the parser gives address
and writ as one act at the day beside them, so the third reading found the
row's own words nowhere and refused it: 842 of the 5,477 acts so refused,
462 canonical, 840 of them Close Roll writs
(`docs/review/2026-10-27-the-90-read-in-printed-order.md` §7). So a row
may be judged by the act the parser in printed
order holds under the last words of the row before, in `entry_order`
across leaves, from a `To` at their first word or after an act break, an
address with no command of its own, and the row's own words
(`addresses_before`, `in_position`). After any act break, and not only a
sentence's: the first version asked the last sentence by
`_sentence_starts`, which ends none after a word of one letter, so the
commonest warrant hid the address (`... By K. To the keeper of the
wardrobe.`) and 334 of the 842 were read with none (step 1b, 2026-10-28,
`docs/review/2026-10-28-the-address-after-a-warrant.md`). The day is taken
only where that act's day is the one the reader prints beside the row, as
any act's is (the 90's `-05459` was placed by another act's words); every
other guard stays, and no word moves: the address stays in the row before.
It was opt-in while it could not write, for the reason the notes were
(`etl.verify` asks the default survey), and it became the default in the
commit that wrote it (530 acts, 1,237 cells, 293 canonical, on
2026-10-29: `docs/review/2026-10-29-the-address-is-written.md`). In 7
of them the "address" is the whole writ before, address, body and
warrant, and the row a `To the same` or `The like` printing no margin
date of its own, which takes the day printed above it by the
calendar's convention (the review's crops, all 7 right).
`--without-addresses` is a report only, what the survey was before
2026-10-29. The place pass reads the address too, since the same day
(`addresses_beside`: 167 writs took the place printed beside their day).

**The place under the address's date** (2026-10-30). Where the address
fills the writ's first line, the row's own first word, `Order`, stands on
the second, level with the place printed under the date (`Nov. 10.` To
Peter Gretheved, receiver ... at / `Kennington.` Berwick upon Tweed. Order
to cause ...). The reader places a writ by that word, so `lost_beside` read
the place as a lost date and refused the writ: 243 of the writs read with
their address, and in 242 the day is printed level with the address's
first line and every margin text so read stands below it, a place in all
242 (`docs/review/2026-10-30-the-place-under-the-address-date.md`). So by
default since the write that gave 238 of them their day (step 4c of the
address item), a writ read with its address is level with its day where
the day is printed level with the line its address begins on
(`address_line`, found where the address's words stand immediately before
the row's own in the body stream), as well as with the row's own first
line. A lost date is not let through: the nearest date above a writ whose
own date Tesseract lost is the writ before's, printed a line or more
above its address. `--without-address-line` is a report only, what the
survey was before that write.

And the place pass reads the editors' `[rectius ...]` in the margin as the
correction it is (since 2026-11-28): leaf 327 of CPR 1232-47 prints `July
5.` / `[rectius` / `June 5.]` / `Pons.` beside `-03254`, and read in printed
order the bracket's `June 5.]` opened an entry of its own that took `Pons.`
with it, leaving the act `rectius` for its place. Measured over the 15
volumes whose margins hold the bracket or whose day-ledger acts sit on a
`rectius` leaf, reading it so moves that act's place alone and no day
(`docs/review/2026-11-28-the-editors-correction-read-as-one.md`).
`--places --without-corrections` is a report only, the survey as it was.

**A running head's tail at a page's first act** (2026-12-06: step 1
opt-in, step 2 the default and the write). Leaf 322 of `calendarpatentr00offigoog` prints `33 EDWARD
I.—Part I. 309` and `Membrane 20—cont.` over the mortmain licence beside
`Jan. 5.` / `Lincoln.`; Tesseract read the margin column first, so the
parser in its order kept the head's tail in the act's words (`. Part I. 309
Licence ...`, `-03070`) and gave it the foot's Jan. 15, while the parser in
printed order meets the head as a head and holds the act as `Licence ...`.
The third reading found the stored words nowhere and refused the row: on
2026-10-27 483 such acts (396 canonical) were one act once their opening
words were dropped (`docs/review/2026-10-27-the-90-read-in-printed-
order.md` §7). By default (`survey_corpus(..., heads=True)`, since step
2's write), a row whose words no act holds in position, alone or with an
address, is looked up without the head's tail it opens with, read by a
pattern of the head (`HEAD_TAIL_RE`) and never a count of words, and only
where exactly one act on its leaf holds what is left, once (`in_position`).
No word moves. `--without-heads` is a report only (exit 2 beside any write
mode or `--places`), the survey as it was, because `etl.verify` asks the
default survey. The write lifts a `read on its scan:` mark whose reading is
the day it writes (`-03070`'s, `lifts_scan_mark`), in its own ledger.

    python3 -m etl.collapsedday <db> --cache <tess_cache>                # report
    python3 -m etl.collapsedday <db> --cache <tess_cache> --without-notes  # report
    python3 -m etl.collapsedday <db> --cache <tess_cache> --without-addresses  # report
    python3 -m etl.collapsedday <db> --cache <tess_cache> --without-address-line  # report
    python3 -m etl.collapsedday <db> --cache <tess_cache> --without-heads  # report
    python3 -m etl.collapsedday <db> --cache <tess_cache> --write-ledger
    python3 -m etl.collapsedday <db> --cache <tess_cache> --apply
    python3 -m etl.collapsedday <db> --revert
"""
from __future__ import annotations

import argparse
import collections
import difflib
import os
import re
import sqlite3
import statistics
import sys

from etl import jdate
from etl.aalt import ocr_tesseract
from etl.aalt.parse_calendar import (
    MARGINALIA_CHARS, _MARGINALIA_RE, _is_bare_address, _sentence_starts)
from etl.aalt.parse_djvu import (
    _MARGIN_DATE_RE, _YEAR_RE, _clean, _fix_months, _month_day,
    _page_thresholds, _parse_pages, margin_month_day, real_date)
from etl.aalt.reigns import reign_year
from etl.dates import MONTH_ALT, month_number
from etl.db import connect
from etl.regnalfromdate import stated_regnal_sql
from etl.iiif import ia_identifier

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "data", "aalt", "collapsed_day_dates.csv")
CACHE = os.path.join(ROOT, "data", "aalt", "tess_cache")
# Days the scan refutes, held back (step 7 of the address item, 2026-11-03):
# one row per act this pass would write whose scan, read, prints another day
# than the one Tesseract read. `close-ia_calendarofcloser08grea-00094` prints
# the bold `March 13.` beside its address, Tesseract read `18`, and the wide
# breaks would have written March 18 1346 over the March 8 it carries
# (`docs/review/2026-11-02-the-address-leftovers-classed.md` §7, read again
# on 2026-11-03). A row only holds a write back, the reversible direction,
# so it acts at any status but `rejected` or `withdrawn` (decision 5); it
# never writes a day, because a day read off the scan by eye would be the eye
# writing the corpus. What would reach these is TODO.md's 3/8 item.
HELD = os.path.join(ROOT, "data", "aalt", "collapsed_day_held.csv")
PROPOSER = "etl.collapsedday"
WITHDRAWN = ("no longer proposed: the reader, the parser in Tesseract's order"
             " and the parser in printed order no longer meet on the day"
             " printed beside this act")


# How many opening words find an act, longest first. A long prefix that
# occurs once outweighs a short one, which is what decides between the leaf
# an entry began on and the next; five is the fewest that places most acts,
# and a duplicate five ("Grant for life to the king's esquire") is refused.
OPENING = (12, 8, 5)


NO_PAGE = "no page in the cache"
SHORT = "too few words to find it"
NOWHERE = "its opening words are not on its page"
TWICE = "its opening words are on its page more than once"


def tokens(text: str) -> list[str]:
    """The words an act is found by: lower case, three letters or more, so
    that OCR's stray glyphs and the punctuation between them do not count."""
    return re.findall(r"[a-z]{3,}", text.lower())


# A margin date `_MARGIN_DATE_RE` cannot read, because it wants a space
# after the month's point: `Nov.28.`, `Jan.21.`, and `Jan, 22.` with a comma
# for the point (38 margin lines on 26 of the 175 two-year pages, the review
# of 2026-10-03); or because the month itself is misread, `Suly 23.` on leaf
# 489 of CPR 1307-13, where the scan prints `July 23.`. Counted and never read
# as a date, so that an act printed beside one is said to be, instead of
# being judged by the date above it.
_UNREAD_DATE_RE = re.compile(
    rf"\b({MONTH_ALT})(?:\.|,\s*|\s*,\s*)(\d{{1,2}})\b"
    r"|\b([A-Za-z]{3,5})\.?\s+(\d{1,2})\.", re.I)


def read_page(tsv_text: str, thr: int) -> dict:
    """A page as positions: {"years": [(y, year)], "dates": [(y, (month,
    day))], "stream": [(y, word)], "line": the median word height}, and
    three things about the order Tesseract read it in: "read", the margin
    dates in the TSV's order; "dropped", how many of them the next margin
    date follows with no body line read between, which is each date the
    parser opens an entry for and then discards as empty; and "unread", the
    margin dates `_MARGIN_DATE_RE` cannot read, by position.

    `thr` is the column split the parser used for this page. A line's
    margin words are read for a year and a date exactly as `_parse_pages`
    reads them; its body words go into one stream, in the TSV's order, each
    carrying the y of its line. Order inside the body column is reliable; it
    is the interleaving of margin and body that Tesseract gets wrong."""
    lines, order = {}, []
    for row in tsv_text.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        key = (int(c[2]), int(c[3]), int(c[4]))
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append((int(c[6]), int(c[7]), int(c[9]), c[11].strip()))
    years, dates, stream, heights, other = [], [], [], [], []
    read, unread, dropped, body_since = [], [], 0, True
    for key in order:
        words = sorted(lines[key])
        heights.extend(w[2] for w in words)
        margin = [w for w in words if w[0] < thr]
        body = [w for w in words if w[0] >= thr]
        # One height for a Tesseract line, the median top of its words: a
        # date it read on one line with an act's first words is level with
        # them. The least top was not, measured: `Protection,` on leaf 501
        # of CPR 1307-13 has a box 51 px above its line, and `__` on leaf
        # 570 of Close 1330-33 one 10 px above, so each act came out more
        # than half a line above its own `Aug. 9.` and `April 1.` and was
        # judged by the date before. Both scans print the day it carries.
        y = statistics.median(w[1] for w in words)
        if margin:
            mtext = _fix_months(_clean(" ".join(w[3] for w in margin)))
            if (ym := _YEAR_RE.search(mtext)):
                years.append((y, int(ym.group(1))))
            if (dm := _MARGIN_DATE_RE.search(mtext)):
                dates.append((y, _month_day(dm)))
                read.append((y, _month_day(dm)))
                dropped += not body_since
                body_since = False
            elif (um := _UNREAD_DATE_RE.search(mtext)):
                unread.append((y, (month_number(um.group(1) or um.group(3)),
                                   int(um.group(2) or um.group(4)))))
            if not (ym or dm) and len(re.findall(r"[A-Za-z0-9]", mtext)) >= 2:
                other.append((y, mtext))
        if body:
            stream.extend((y, t) for t in tokens(" ".join(w[3] for w in body)))
            body_since = True
    return {"years": sorted(years), "dates": sorted(dates), "stream": stream,
            "line": statistics.median(heights) if heights else 30,
            "read": read, "dropped": dropped, "unread": sorted(unread),
            "other": sorted(other)}


def _starts(page: dict) -> dict:
    """{word: [where it stands in the body stream]}, built once a page, so
    that finding an act compares only the places its first word stands."""
    if "at" not in page:
        at = collections.defaultdict(list)
        for i, (_, t) in enumerate(page["stream"]):
            at[t].append(i)
        page["at"] = at
    return page["at"]


def _opening(page: dict, text: str) -> tuple:
    """-> (every place in the body stream where the words that found an act
    stand, all on one line; how many words found it; how many of its first
    words they skip, 0 or 1; None), or ((), 0, 0, why not). `match`'s rule,
    kept here so that `address_line` asks where an act begins by the same
    rule that placed it."""
    want = tokens(text)
    if len(want) < 3:
        return (), 0, 0, SHORT
    words = [t for _, t in page["stream"]]
    at = _starts(page)
    found_twice = False
    for k in OPENING:
        for start in (0, 1):
            pre = want[start:start + k]
            if len(pre) < 3 or (k != OPENING[-1] and len(pre) < k):
                continue
            idx = [i for i in at.get(pre[0], ())
                   if words[i:i + len(pre)] == pre]
            hits = {page["stream"][i][0] for i in idx}
            if len(hits) == 1:
                return tuple(idx), len(pre), start, None
            found_twice = found_twice or len(hits) > 1
    return (), 0, 0, TWICE if found_twice else NOWHERE


def match(page: dict, text: str) -> tuple[int | None, int, str | None]:
    """-> (the y of the line an act begins on, how many opening words found
    it, None), or (None, 0, why not).

    The act is found by its opening words anywhere in the body stream, so an
    act beginning mid-line is found. The longest prefix that occurs exactly
    once wins, tried from the first word and then without it, which is where
    OCR's damage to an act usually sits."""
    idx, k, _, why = _opening(page, text)
    if why:
        return None, 0, why
    return page["stream"][idx[0]][0], k, None


def address_line(page: dict, text: str, address: str | None):
    """-> the y of the line a writ's address begins on, or None: where the
    address's words stand immediately before the row's own opening words in
    the body stream, or, where a word further on reads otherwise in the row
    before than on the page, the address's first three words within six
    words of there. `text` is the row's own words, which placed the act.
    Measured 2026-10-30 on the 243 writs read with their address that
    `lost_beside` refused: 230 found exactly and 13 so, and all 243 were
    found."""
    a = tokens(address or "")
    if not a:
        return None
    idx, _, start, why = _opening(page, text)
    if why:
        return None
    s = min(idx) - start
    words = [t for _, t in page["stream"]]
    if s - len(a) >= 0 and words[s - len(a):s] == a:
        return page["stream"][s - len(a)][0]
    for j in range(max(0, s - len(a) - 6), s):
        if words[j:j + 3] == a[:3]:
            return page["stream"][j][0]
    return None


# How much of an act's opening its page carries where it was placed, as a
# reported split and not a gate, because it does not separate the two
# misplacements the scans found from the sixteen right placements: a formula
# can be unique to twelve words and no further (leaf 105 of the Fine Rolls
# of 1307-19 placed an "Order to the escheator beyond Trent to take into the
# king's hand the lands late of" Richard on the John le Breton act printed
# under `June 10.`, 0.79), while a short act read right can score 0.47.
CONFIRMS = 0.9


def confirmed(page: dict, text: str, y) -> float:
    """-> how far the words where an act was placed are its words: the best
    `difflib` ratio between its first 30 and the body stream from any word
    on the line it was found on that is its first or second word. Only as
    many as the page has left are compared, so an act running overleaf is
    not marked down for the words printed there."""
    want = tokens(text)[:30]
    words = [t for _, t in page["stream"]]
    best = 0.0
    for i, (yy, t) in enumerate(page["stream"]):
        if yy != y or t not in want[:2]:
            continue
        m = min(len(want), len(words) - i)
        best = max(best, difflib.SequenceMatcher(
            None, want[:m], words[i:i + m], autojunk=False).ratio())
    return best


def place(page: dict, text: str) -> tuple[int | None, str | None]:
    """-> (the y of the line an act begins on, None) or (None, why not)."""
    y, _, why = match(page, text)
    return y, why


def place_across(pages: list, text: str) -> tuple:
    """-> (which of `pages` the act is printed on, the y, None), or (None,
    None, why not).

    `pages` is the leaf the parser filed the act under, then the next. The
    parser gives every act split from an entry the leaf the ENTRY began on,
    so an act can be printed overleaf: `close-ia_calendarofclose01grea-01386`
    is the first act on leaf 254, under `1328.`, while five of its opening
    words also open another act on leaf 253 (found by the review, 2026-10-03).
    The longer unique match wins, and the filed leaf wins a tie."""
    best, why_not = None, None
    for i, page in enumerate(pages):
        if page is None:
            continue
        y, k, why = match(page, text)
        if why:
            why_not = why_not or why
        elif best is None or k > best[2]:
            best = (i, y, k)
    if best is None:
        return None, None, why_not or NO_PAGE
    return best[0], best[1], None


def year_and_day(page: dict, y: int) -> tuple:
    """-> ((the y, the year) printed above an act whose first line is at y,
    or None; the date its page gives it, or None).

    Both by the printed layout of the pages named here. The `level` clause
    changes no verdict among the 1,260 (a year was read on one line with its
    date 0 times in 515, measured by the review) and is kept for the layout
    it was written for. A year
    sits on its own margin line immediately above the date it governs, so a
    year printed LEVEL with an act's first line heads the act below it --
    `1445.` beside a one-line "Mandate in pursuance" on leaf 326 of CPR
    1441-46 is the year of the `Jan. 7` under it -- unless the act's own date
    is printed level with it too, which is the same margin line read as one.
    And a date counts for an act only inside the year that governs it: the
    Joan enrolment on leaf 353 of Close 1339-41 prints no date of its own
    under a fresh `1339.`, and the `Jan. 10` above that line is the act
    before it. Inside its year, an act printed without a date takes the last
    date above it, which is how the editors print a run of one day."""
    half = 0.5 * page["line"]
    level = any(abs(dy - y) <= half for dy, _ in page["dates"])
    years = [(yy, v) for yy, v in page["years"]
             if yy < y - half or (level and yy <= y + half)]
    year = years[-1] if years else None
    days = [d for dy, d in page["dates"] if dy <= y + half
            and (year is None or dy >= year[0] - half)]
    return year, (days[-1] if days else None)


MONTHS = ("Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.",
          "Sept.", "Oct.", "Nov.", "Dec.")


def read_back(year: int) -> int:
    """`1827.` is 1327: a 3 read as 8 in the hundreds digit, which no year
    of this corpus has, is the confusion every repair here has measured."""
    return year - 500 if 1800 <= year < 1900 else year


def days_from_page(v: dict, iso: str) -> int | None:
    """How many days a stored date is from the date the act's page prints:
    the year above it, read back, and the day beside it. None where the page
    prints no day of its own, or one no calendar holds (leaf 87's `July 38`,
    which the scan shows is the flat-topped bold 3)."""
    day = v.get("printed_day")
    if day is None or not day[0]:
        return None
    # Julian arithmetic, as every stored date is: 1300-02-29 is a day.
    year = read_back(v["above"])
    if not (year and jdate.is_valid(year, day[0], day[1])):
        return None
    try:
        return abs(jdate.diff_days(iso, jdate.iso(year, day[0], day[1])))
    except ValueError:
        return None


# `--corpus`: the day every act carries against the day printed beside it,
# over every volume the corpus files by leaf and the cache holds.
OWN_DAY = "carries the day printed beside it"
PAGE_DAY = "carries another act's day, printed on its leaf"
OFF_DAY = "carries a day its leaf does not print"
BESIDE_UNREAD = "printed beside a margin date the parser cannot read"
NO_DAY_PRINTED = "its leaf prints no day beside or above it"
NO_DAY_CARRIED = "carries no month and day"
WRONG = (PAGE_DAY, OFF_DAY)


def the_day_beside(page: dict, y: int) -> tuple:
    """-> (the (y, year) above an act whose first line is at y, or None; the
    day printed beside or above it, or None; whether that nearest date is
    one `_MARGIN_DATE_RE` cannot read).

    `year_and_day`'s reading with the unread dates put back where they are
    printed: an act beside `Nov.28.` would otherwise be judged by the date
    above it, which is also the day the parser gave it, and read as its own."""
    year, day = year_and_day(page, y)
    if not page.get("unread"):
        return year, day, False
    half = 0.5 * page["line"]
    near = [s for s in sorted([(dy, d, False) for dy, d in page["dates"]]
                              + [(dy, d, True) for dy, d in page["unread"]])
            if s[0] <= y + half and (year is None or s[0] >= year[0] - half)]
    if near and near[-1][2]:
        return year, near[-1][1], True
    return year, day, False


def is_level(page: dict, y, day) -> bool:
    """Whether the day an act is judged by is printed LEVEL with its first
    line (within half a line), and not taken from a date above it."""
    half = 0.5 * page["line"]
    return day is not None and any(abs(dy - y) <= half and d == day
                                   for dy, d in page["dates"])


# How far below an act's first line a margin line still stands beside it:
# a date the OCR mangled sits level with the act, and a place printed under
# a date whose own line was lost sits a line or two lower.
BESIDE_LINES = 2


def lost_beside(page: dict, y) -> bool:
    """Whether margin text that is neither a year nor a readable date stands
    beside an act's first line or just below it.

    Found by the review of 2026-10-04: where Tesseract lost an act's own
    margin date, the reader and the parser in position BOTH give the act the
    date above it, because they read the same TSV -- leaf 61 of CPR 1330-34
    prints `Jan. 18.` beside `-00609`, which the TSV does not hold, and the
    first version wrote 22 January. 5 of the 7 such acts read on the scans
    were wrong. What the OCR leaves in their place is text: `Oct-12:`,
    `Deca:`, `INove22:`, or the `Westminster.` printed under a lost date."""
    half = 0.5 * page["line"]
    return any(y - half <= my <= y + BESIDE_LINES * page["line"]
               for my, _ in page.get("other", ()))


def day_verdict(pages: list, text: str, raw_date: str | None,
                address: str | None = None) -> dict:
    """One act's day: {"why": its day class, or why it was not placed;
    "above": the year printed above it; "printed_day"; "carried": the day
    its `raw_date_text` states; "overleaf"; "last_read": whether the day it
    carries is the last margin date Tesseract read on the leaf it is filed
    under, the signature of a margin column read ahead of the body;
    "level": whether that day is printed level with its first line}.

    `pages` is the filed leaf and the next, as `place_across` takes them.
    Given the `address` a writ is read with, its first printed line is the
    address's too (`address_line`), so the day may be level with either:
    where the address fills the writ's first line, the row's own first word
    stands on the second, level with the place printed under the date
    (2026-10-30), and "level_at_address" says the day was found there."""
    i, y, why = place_across(pages, text)
    if why:
        return {"why": why}
    page = pages[i]
    words = match(page, text)[1]
    sure = confirmed(page, text, y)
    year, printed, unread = the_day_beside(page, y)
    own = margin_month_day(raw_date)
    filed = pages[0]
    at = address_line(page, text, address) if address else None
    by_address = at is not None and is_level(page, at, printed)
    out = {"above": year[1] if year else None, "printed_day": printed,
           "carried": own, "overleaf": i == 1, "words": words,
           "confirmed": round(sure, 2),
           "last_read": bool(own and filed and filed["read"]
                             and filed["read"][-1][1] == own),
           "level": is_level(page, y, printed) or by_address,
           "level_at_address": by_address,
           "lost_beside": lost_beside(page, y)}
    if unread:
        out["why"] = BESIDE_UNREAD
    elif own is None:
        out["why"] = NO_DAY_CARRIED
    elif printed is None:
        out["why"] = NO_DAY_PRINTED
    elif printed == own:
        out["why"] = OWN_DAY
    elif own in {d for p in pages if p for _, d in p["dates"]}:
        out["why"] = PAGE_DAY
    else:
        out["why"] = OFF_DAY
    return out


def day_reader(ident: str, cache: str):
    """This reader, for a pass that carries a date onto a row from another
    reading of it (`etl.twindate`, 2026-12-06): -> verdict(leaf, entry_text,
    raw_date_text), `day_verdict`'s dict for the act read on the leaf it is
    filed under and the next, or None where the cache holds no leaf of the
    volume.

    Both readings of a writ can carry the same wrong day -- where the margin
    column was read ahead of the body, an act takes the last date read (24,971
    acts in the Tesseract cache's volumes on 2026-10-04, and 1,821 rows of the
    Archive's own text in three volumes it does not hold on 2026-11-18) --
    and a twin agreeing with the row it dates is then no witness. The day printed beside the act's
    first line, read by its POSITION, is. Each leaf's TSV is read once, as
    `survey_volume` reads it, with the column split computed over the
    volume's pages exactly as `cached_pages` hands them to
    `_page_thresholds`. Writes nothing and fetches nothing."""
    pages = ocr_tesseract.cached_pages(ident, cache)
    if pages is None:
        return None
    thr = _page_thresholds([p[0] for p in pages])
    read: dict = {}

    def page(leaf):
        if leaf is None or not 0 <= leaf < len(thr):
            return None
        if leaf not in read:
            path = ocr_tesseract.tsv_path(ident, leaf, cache)
            if os.path.exists(path):
                with open(path, encoding="utf-8", errors="replace") as f:
                    read[leaf] = read_page(f.read(), thr[leaf])
            else:
                read[leaf] = None
        return read[leaf]

    def verdict(leaf, text, raw_date):
        nxt = None if leaf is None else leaf + 1
        return day_verdict([page(leaf), page(nxt)], text or "", raw_date)
    return verdict


def by_its_own_day(e: dict, md: tuple | None) -> str | None:
    """The date the parser's own arithmetic gives an act for the day printed
    beside it: its regnal year under its reign, as `flush` dates it, built
    by `real_date`. None where it carries no regnal year, or the day is one
    no calendar holds. A measurement of what a day repair would write, not
    a value written."""
    if not (md and md[0] and e.get("regnal_year") and e.get("reign")):
        return None
    year = reign_year(e["reign"], e["regnal_year"], md[0], md[1])
    return real_date(year, md[0], md[1])


def move_days(iso: str | None, to: str | None) -> int | None:
    """How many days a stored date would move to `to`, in the Julian
    calendar the dates are in: `datetime.date` raised on 1300-02-29."""
    if not (iso and to):
        return None
    return abs(jdate.diff_days(to, iso))


ALIGNS_NOT = "the parser no longer reads it as stored"
MOVES_NOT = "read in position, its words are not one act any more"
GIVES_OWN = "read in position, it takes the day printed beside it"
GIVES_OWN_ELSEWHEN = ("read in position, it takes the day printed beside it"
                      " and another year than its stored regnal year gives")
GIVES_OTHER = "read in position, it takes another day"


def only_a_note(text: str | None) -> bool:
    """A row that is the editors' note on the act above it and nothing else:
    at most `MARGINALIA_CHARS`, opening as `_MARGINALIA_RE` reads a note
    (`Vacated by surrender.`), and one sentence. The sentence test is the
    one that held on a sample (2026-10-25): without it 457 acts passed, and
    `close-ia_cu31924091767875-01398`'s note row, "Vacated because on the
    dorse. To William de Northo, escheator ...", carries the next writ's
    address, which the parser glues on too."""
    if not text:
        return False
    text = text.strip()
    return (len(text) <= MARGINALIA_CHARS
            and bool(_MARGINALIA_RE.match(text))
            and not _sentence_starts(text))


def notes_after(rows: list[dict]) -> dict:
    """{slug: the words of the row after it on its leaf}, for every row
    whose next row there, in the order the corpus holds them
    (`entry_order`), is only a note. A row of unknown order has none."""
    on_leaf = collections.defaultdict(list)
    for e in rows:
        if e.get("entry_order") is not None:
            on_leaf[e["leaf"]].append(e)
    out = {}
    for held in on_leaf.values():
        held.sort(key=lambda e: e["entry_order"])
        for act, note in zip(held, held[1:]):
            if only_a_note(note["entry_text"]):
                out[act["slug"]] = note["entry_text"].strip()
    return out


# Where an address may begin in the row before: at its first word, or at a
# `To` after any act break `split_acts` cuts at, a full stop or a closing
# bracket followed by spaces or a dash (`etl.itemtypes._ACT_BREAK_RE`): the
# stop of a word of one letter or of an abbreviation included (`... By K.
# To the keeper of the wardrobe.`, `... 6 s. 8 d. To ...`), which
# `_sentence_starts` ends no sentence after, and a bracket or a dash after
# the act before's warrant (`By p.s. [6305. ] To Henry de Idebury.`: the
# review of step 1b, 2026-10-28).
_ADDRESS_AT_RE = re.compile(r"(?:^|(?<=[.\]])[-–—\s]+)(?=To\b)")
# The act breaks the scan hides, read by default since step 7's write (step
# 6 of the address item, 2026-11-02): of the 142 writs still read with no address after step
# 4c's write, 132 hold their address after a `To` that follows no stop or
# bracket (`docs/review/2026-11-02-the-address-leftovers-classed.md` §2).
# A `To` after a recto running head, which ends in its page number, or a
# membrane or schedule note (`... . Parr I. 35 To the sheriff of Kent.`,
# `Membrane 6d To`, `879 Schedule To`); after a comma, colon or semicolon
# read for the stop (`... aforesaid, To`, `... order. : To`); after a
# warrant of one letter whose stop was lost (`By C To`, `By. K To`, `By Ke
# To`); after `)` read for `]` (`Writs.) To`); and a `To` read `Jo`, the
# book's broken T, or `Tu`. Every break `_ADDRESS_AT_RE` takes is one of
# these too. The other marks the OCR left before a `To` (`aj`, `zy`, `was`)
# are not taken: they could be any word.
_ADDRESS_AT_WIDE_RE = re.compile(
    r"(?:^|(?<=[.\]])[-–—\s]+"
    r"|(?:(?<=\d)|(?<=\dd)|(?<=\bSchedule)|(?<=[,:;)])"
    r"|(?<=\bBy [A-Z])|(?<=\bBy\. [A-Z])|(?<=\bBy [A-Z][a-z]))\s+)"
    r"(?=(?:To|Jo|Tu)\b)")


def _as_to(run: str) -> str:
    """The run as the bare-address test reads it: a `Jo` or `Tu` that opens
    it read as the `To` it is."""
    return "To" + run[2:] if run[:2] in ("Jo", "Tu") else run


def addresses_before(rows: list[dict], wide: bool = False) -> dict:
    """{slug: the runs of last words of the row before it that may be its
    address, the shortest first}, for every row whose row before, in the
    corpus's order across the volume (`entry_order`), ends with an address
    opening `To` at its first word or after an act break (`_ADDRESS_AT_RE`):
    a Close Roll writ's address, which the parser in Tesseract's order cut
    onto the act above it (`close-ia_calendarofcloser04grea-00379` ends "To
    Reginald de Grey, justice of Chester.", and `-00380` begins `Order to
    pay`).

    Every such `To`, and not only the one opening the last sentence, because
    `_sentence_starts` ends no sentence after a word of one letter or an
    abbreviation, and the commonest warrant is one: a writ whose row before
    ends with the act before's `By K.` and then the address was read with no
    address (the review of 2026-10-28 counted 18 such endings in CCR
    1296-1302 against 175 after a longer word, and 334 of the 842 measured
    on 27 October were so read). But only a run the parser itself would
    join to the command after it, an address with no command of its own
    (`parse_calendar._is_bare_address`, which `split_acts` asks): the parser
    in printed order gives an act opening with any other run only where it
    holds the act before too, and there the reader and the position act
    would share a day by construction (the review of step 1b). Which run is
    the address is not decided here: `in_position` asks the parser in
    printed order.

    Across leaves, as the design asked, because a row that runs over a page
    ends with words printed on the next; but no measured row needs it: the
    one of the 90 whose row before is filed on the leaf before (`-03343`)
    ends `cinnamon yearly. f To Thomas de Melchebourn ...`, and `f To`
    follows no full stop. A row of unknown order has no row before, and is
    no row's.

    `wide` adds the runs after an act break the scan hides
    (`_ADDRESS_AT_WIDE_RE`), each only where it is an address by the
    bounded test (`_is_bare_address(..., bounded=True)`, which reads a
    command in `acknowledges`, `licence` and `enrolment` too) and is one
    sentence, and keeps every run the default gives as the default gives
    it. So it can only add runs, and an act the default reads with an
    address it reads with the same one. One sentence, because after a
    stop the page prints where the act before ends, and after a hidden
    break nothing does: over step 5's 42 volumes the wide breaks gave 132
    writs their day, 128 by an address of one sentence (3 to 39 words) and
    4 by a whole writ of 68 to 163 words that no listed command word marks
    (`To S. archbishop of Canterbury. Summons to attend a parliament ...`),
    which position joins to the row where the row prints no date of its
    own, or Tesseract lost it (step 6 of the address item). On a run of
    one sentence the bounded test is the default's, which reads a stem
    only in two; it is asked so that the run is an address by the test
    `split_acts` would join it by, bounded or not."""
    held = sorted((e for e in rows if e.get("entry_order") is not None),
                  key=lambda e: e["entry_order"])
    out = {}
    for before, act in zip(held, held[1:]):
        text = (before["entry_text"] or "").strip()
        at = {m.end() for m in _ADDRESS_AT_RE.finditer(text)
              if _is_bare_address(text[m.end():])}
        if wide:
            at |= {m.end() for m in _ADDRESS_AT_WIDE_RE.finditer(text)
                   if m.end() not in at
                   and _is_bare_address(_as_to(text[m.end():]), bounded=True)
                   and not _sentence_starts(_as_to(text[m.end():]))}
        runs = tuple(text[i:] for i in sorted(at, reverse=True))
        if runs:
            out[act["slug"]] = runs
    return out


# A running head's tail, as the parser in Tesseract's order leaves it at the
# start of a page's first act (step 1 of the head-stripped reading,
# 2026-12-06). Leaf 322 of `calendarpatentr00offigoog` prints `33 EDWARD
# I.—Part I. 309`, `Membrane 20—cont.` and then the licence beside `Jan. 5.`;
# Tesseract read the margin column first, `_clean_body_line` took `33 EDWARD
# I` and the membrane line, and the rest opened the act: `. Part I. 309
# Licence ...` (`-03070`). Read in printed order the parser meets the head
# as a head and holds the act as `Licence ...`. The tail is read by the
# head's own parts, each but the page optional and in the head's order: its
# stray marks (`.`, `]`, `(`, `'`, `.--`, `. :`), the king's numeral the
# regnal pattern left (`IIi.`, `If.`, `UI.`: III and II misread), the part
# (`Part I.`, read `Parr`, `Paar`, `Pazr`, `PFarr`, `Panrr`, with `I`, `II`,
# `IT`, `IZ`, `J`), a mark before the page (`,` `_`), the page number, and
# a page's closing bracket, then the act's first word, a capital. Never a
# count of words: `Writs.)` (the act before's `[Parl. Writs.]`), `ee ee ee`
# and `a a a me` are no head's, and a page the OCR did not read as a number
# (`al`, `B5`) is no head this reads. The 483 acts of 2026-10-27 whose row
# opens with words not its own (`docs/review/2026-10-27-the-90-read-in-
# printed-order.md` §7) open with these shapes. A bare number is no head
# this reads: the review of the first version read 25 such openings drawn
# at random and 11 were the row's own words (a papal `5 Kal. April.`, `15
# October 1313`, `32 Henry III.`), so a mark, the king's numeral or the
# part must stand before the page (`(?!\d)`). And the marks are read once,
# possessively: as `(?:mark{1,3}\s*)*` the pattern tried every grouping of
# a run of marks no head followed, 2.4 s for 22 marks and 3.4 times longer
# every two more (the same review), and the default flip will put it
# inside `etl.verify`.
_HEAD_MARK = r"(?:[^\w\s]|_)"
HEAD_TAIL_RE = re.compile(
    rf"^(?!\d)(?:{_HEAD_MARK}{{1,3}}\s*)*+"
    r"(?:[IVXLlJiTfUZ1]{1,4}\.\s+)?"
    rf"(?:{_HEAD_MARK}{{0,2}}P[A-Za-z]{{2,4}}\s+[IVXLlJTZ1]{{1,3}}\.\s+)?"
    rf"(?:{_HEAD_MARK}{{1,2}}\s+)?"
    r"\d{1,4}"
    rf"(?:\s+{_HEAD_MARK}{{1,2}})?"
    r"\s+(?=[A-Z])")


def without_head(text: str | None) -> str | None:
    """A row's words without the running head's tail it opens with
    (`HEAD_TAIL_RE`), or None where it opens with none."""
    m = HEAD_TAIL_RE.match(text or "")
    return text[m.end():] if m else None


def in_position(leaf: int, text: str, by_position: dict,
                address: str | tuple[str, ...] | None = None,
                heads: bool = False) -> str:
    """The words to look this row's act up by among the acts the parser,
    in printed order, reads on its leaf: the row as `aligned` reads it, or,
    where position holds NO act of those words alone, an address the row
    before ends with and them. `address` is one run of the row before's
    last words, or several (`addresses_before`), and each is asked,
    followed by one space and the row's words: only where position holds
    exactly one of them, once, is that the act. Two runs held, or one held
    twice, and which is this row would be a guess, as it is where the row's
    words alone are held twice: the row's own words are returned, and the
    caller's lookup refuses them as not one act (the review of step 1b
    asked for every run, not the first held).

    With `heads` (the survey's default since step 2 of the head-stripped
    reading, 2026-12-06), where position holds no act of the row's words and none
    with an address, the row's words without the running head's tail they
    open with (`without_head`) are asked last, and they are the act only
    where exactly one act on the leaf holds them, once."""
    if by_position.get((leaf, text)):
        return text
    if address:
        held = [(words, got) for words in
                ((address,) if isinstance(address, str) else address)
                if (got := by_position.get((leaf, f"{words} {text}"), ()))]
        if len(held) == 1 and len(held[0][1]) == 1:
            return f"{held[0][0]} {text}"
    if heads and (rest := without_head(text)) is not None:
        if len(by_position.get((leaf, rest), ())) == 1:
            return rest
    return text


def aligned(e: dict, as_read: dict, note: str | None = None) -> str | None:
    """The words the parser, in Tesseract's order, reads this row as, on its
    leaf and margin text exactly once (`page_witness`'s key): its own, or,
    given the note row after it, its own followed by the note's. None where
    it reads neither."""
    key = (e["leaf"], e["raw_date_text"])
    if len(as_read.get((*key, e["entry_text"]), ())) == 1:
        return e["entry_text"]
    if note:
        text = f"{e['entry_text']} {note}"
        if len(as_read.get((*key, text), ())) == 1:
            return text
    return None


def reparsed(e: dict, v: dict, as_read: dict, by_position: dict,
             note: str | None = None,
             address: str | tuple[str, ...] | None = None,
             heads: bool = False) -> str:
    """What reading a page in position does to one act: first whether the
    parser, reading in Tesseract's order, still reads it exactly as stored
    (`page_witness`'s alignment: leaf, margin text and whole reading), or,
    given `note`, as stored with the note row after it (`aligned`), then
    whether the same words come out of the page read in position, on the
    same leaf, as one act, or, given `address`, those words with an
    address the row before ends with (`in_position`), or, given `heads`,
    those words without a running head's tail, and which day they take
    there: the day the reader prints beside it, or it is refused."""
    text = aligned(e, as_read, note)
    if text is None:
        return ALIGNS_NOT
    got = by_position.get(
        (e["leaf"], in_position(e["leaf"], text, by_position, address,
                                heads)), ())
    if len(got) != 1:
        return MOVES_NOT
    if margin_month_day(got[0]["raw_date_text"]) != v["printed_day"]:
        return GIVES_OTHER
    # Read in position the parser meets a page's running head BEFORE its
    # dates, and in Tesseract's order after them: leaf 87 of CPR 1388-92
    # heads `18 RICHARD II.`, the bold 3 read as 8, so in position its acts
    # of 13 Richard II come out in 1394. A repair takes the day from the
    # page read in position and the year from the regnal year it holds.
    if got[0]["entry_date"] != by_its_own_day(e, v["printed_day"]):
        return GIVES_OWN_ELSEWHEN
    return GIVES_OWN


def survey_volume(job: tuple) -> dict:
    """One volume's day verdicts, for `--corpus`. `job` is (identifier,
    cache, the leaves it holds, the corpus's rows of it, whether to read in
    position, whether an act may be read with the note row after it,
    whether with the address the row before ends with, whether a writ so
    read is level with a day printed beside its address's first line,
    whether that address may follow an act break the scan hides, and
    whether a row may be looked up in position without the running head's
    tail it opens with).
    Each TSV is read once, and the column split computed over the volume's
    pages exactly as `cached_pages` hands them to `_page_thresholds`."""
    (ident, cache, leaves, rows, positional, notes, addresses,
     address_line, wide, heads) = job
    out = {"ident": ident, "rows": len(rows), "tally": collections.Counter(),
           "named": [], "pages": 0, "dropped_pages": 0,
           "parse": collections.Counter(), "unread": [], "own_changed": [],
           "noted": [], "addressed": [], "widened": [], "headed": []}
    after = notes_after(rows) if notes else {}
    before = addresses_before(rows, wide) if addresses else {}
    # the runs the default offers, to name the acts read with a run only
    # the act breaks the scan hides could offer
    plain = addresses_before(rows) if addresses and wide else before
    if not leaves:
        out["tally"].update((NO_PAGE, False, e["canonical"]) for e in rows)
        out["unread"] = [e["slug"] for e in rows]
        return out
    texts = {}
    for leaf in leaves:
        with open(ocr_tesseract.tsv_path(ident, leaf, cache),
                  encoding="utf-8", errors="replace") as f:
            texts[leaf] = f.read()
    thr = _page_thresholds([ocr_tesseract.tsv_to_page(texts[leaf])
                            if texts.get(leaf) else []
                            for leaf in range(max(leaves) + 1)])
    read = {}

    def page(leaf):
        if leaf is None or leaf >= len(thr) or leaf not in texts:
            return None
        if leaf not in read:
            read[leaf] = read_page(texts[leaf], thr[leaf])
        return read[leaf]

    as_read = by_position = None
    if positional:
        reign = rows[0]["vol_reign"] or rows[0]["reign"]
        span = range(max(leaves) + 1)
        as_read, by_position = (collections.defaultdict(list),
                                collections.defaultdict(list))
        for r in _parse_pages([(ocr_tesseract.tsv_to_page(texts[leaf])
                                if texts.get(leaf) else [], None, leaf)
                               for leaf in span], ident, reign, split=True):
            as_read[(r["leaf"], r["raw_date_text"], r["entry_text"])].append(r)
        for r in _parse_pages([(ocr_tesseract.tsv_to_page(texts[leaf],
                                                          tops=True)
                                if texts.get(leaf) else [], None, leaf)
                               for leaf in span], ident, reign, split=True,
                              by_position=True):
            by_position[(r["leaf"], r["entry_text"])].append(r)

    for e in rows:
        filed = page(e["leaf"])
        note, address = after.get(e["slug"]), before.get(e["slug"])
        # the words the parser reads this row as: its own, or with its note
        text = ((aligned(e, as_read, note) if as_read is not None else None)
                or e["entry_text"])
        # and the words it holds its act under in position: those, or the
        # address the row before ends with and those
        key = (in_position(e["leaf"], text, by_position, address, heads)
               if by_position is not None else text)
        # the run of the row before's words it was looked up with, if any:
        # only the address's path puts words BEFORE the row's; the head's
        # path looks it up by FEWER, and a run cut from that key would be
        # words handed to the reader as an address that are no address
        run = (key[:len(key) - len(text) - 1]
               if key != text and key.endswith(f" {text}") else None)
        # the running head's tail it was looked up without, if any
        head = (text[:len(text) - len(key)].strip()
                if key != text and text.endswith(key) else None)
        v = day_verdict([filed, page(e["leaf"] + 1)], e["entry_text"],
                        e["raw_date_text"], run if address_line else None)
        dropped = bool(filed and filed["dropped"])
        out["tally"][(v["why"], dropped, e["canonical"])] += 1
        if v["why"] == NO_PAGE or filed is None:
            # its own leaf is not here, so no verdict on it was reached, even
            # where the next leaf holds words like its own (the review found
            # 4 rows of a fixture withdrawn that way)
            out["unread"].append(e["slug"])
        how = None
        if positional and v["why"] in (OWN_DAY, PAGE_DAY):
            how = reparsed(e, v, as_read, by_position, note, address, heads)
            out["parse"][(v["why"], how)] += 1
            if v["why"] == OWN_DAY and how == GIVES_OTHER:
                out["own_changed"].append(e["slug"])
            if how != ALIGNS_NOT and text != e["entry_text"]:
                out["noted"].append(e["slug"])
            if how != ALIGNS_NOT and run is not None:
                out["addressed"].append(e["slug"])
                if run not in plain.get(e["slug"], ()):
                    out["widened"].append(e["slug"])
            if how != ALIGNS_NOT and head is not None:
                out["headed"].append(e["slug"])
        if v["why"] in WRONG:
            got = (by_position.get((e["leaf"], key), ())
                   if by_position is not None else ())
            got = got[0] if len(got) == 1 else {}
            days = (days_from_page(v, e["entry_date"])
                    if e["entry_date"] and v["above"] else None)
            md = v["printed_day"]
            moved = by_its_own_day(e, md)
            out["named"].append({
                "slug": e["slug"], "canonical": e["canonical"],
                "leaf": e["leaf"], "overleaf": int(v["overleaf"]),
                "raw_date_text": e["raw_date_text"],
                "entry_date": e["entry_date"], "above": v["above"],
                "printed": f"{MONTHS[md[0] - 1]} {md[1]}" if md[0] else "?",
                "days": days, "why": v["why"], "words": v["words"],
                "confirmed": v["confirmed"],
                "last_read": int(v["last_read"]), "dropped": int(dropped),
                "regnal_year": e["regnal_year"], "reign": e["reign"],
                "own_date": moved, "moves": move_days(e["entry_date"], moved),
                "year_moves": int(bool(moved and e["entry_date"]
                                       and moved[:4] != e["entry_date"][:4])),
                "page_agrees": (None if not (moved and v["above"]) else
                                int(read_back(v["above"]) == int(moved[:4]))),
                "in_position": how,
                "level": int(bool(v.get("level"))),
                "level_at_address": int(bool(v.get("level_at_address"))),
                "lost_beside": int(bool(v.get("lost_beside"))),
                "position_raw_date_text": got.get("raw_date_text"),
                "position_place": got.get("raw_location_text"),
                # the last words of the row before the act in position was
                # looked up with, if any: the two `position_` fields above
                # were read under them, whether or not the row was judged
                # by them (`addressed` counts only those it was)
                "address": run,
                # the running head's tail it was looked up without, if any
                # (the default since step 2 of the head-stripped reading;
                # `--without-heads` reads none), under the same terms as
                # `address`: `headed`
                # counts only the rows it was judged by
                "head": head,
                "raw_location_text": e.get("raw_location_text")})
    out["pages"] = len(read)
    out["dropped_pages"] = sum(1 for p in read.values() if p["dropped"])
    return out


def survey_corpus(conn: sqlite3.Connection, cache: str, workers: int = 6,
                  positional: bool = True, notes: bool = True,
                  addresses: bool = True,
                  address_line: bool = True,
                  wide_breaks: bool = True,
                  heads: bool = True) -> dict:
    """Every volume the corpus files by leaf, read against its cached pages.

    -> {"results": one `survey_volume` per volume, "no_ident": rows filed by
    leaf under no Archive item, "leaves": how many pages the cache holds}.
    The one walk: `scripts/the_act_sits_under_its_year.py --corpus` prints
    it, the repair proposes from it and `etl.verify` asks it. Opens nothing
    for writing. A cache that does not exist -- a worktree's
    `data/aalt/tess_cache` is a symlink to an ignored directory -- holds no
    leaf, and every row comes back `NO_PAGE`, which the callers refuse to
    read as a verdict. With `notes`, the default and what `etl.verify` and
    `--apply` both ask, an act may be read with the note row after it
    (`notes_after`, `aligned`); without, the survey is what it was before
    2026-10-26. With `addresses`, the default too since the write of
    2026-10-29, a Close Roll writ may be read with the address the row
    before ends with (`addresses_before`, `in_position`); without, the
    survey is what it was before that write. With `address_line`, the
    default too since the write of step 4c of the address item, such a writ
    is level with a day printed beside its address's first line
    (`day_verdict`, `address_line`); without, the survey is what it was
    before that write. With `wide_breaks`, the default too since the write
    of step 7 of the address item, that address may follow an act break the
    scan hides as well (`addresses_before(..., wide=True)`): a recto head's
    page number, a membrane note, a comma, colon or semicolon, a stopless
    one-letter warrant, `)`, or a `To` read `Jo` or `Tu`; without, the
    survey is what it was before that write. With `heads`, the default too
    since step 2 of the head-stripped reading wrote it (2026-12-06), a row
    whose words no act holds in position may be looked up without the
    running head's tail it opens with (`in_position(..., heads=True)`);
    without, the survey is what it was before that write."""
    from concurrent.futures import ProcessPoolExecutor
    from etl.canonical import canonical_sql
    canon = canonical_sql(conn, "e")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
    place = "e.raw_location_text" if "raw_location_text" in cols else "NULL"
    order = "e.entry_order" if "entry_order" in cols else "NULL"
    rows_of, no_ident = collections.defaultdict(list), 0
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row        # the caller's connection is its own
    for e in cur.execute(
            "SELECT e.slug, e.source_url, e.leaf, e.raw_date_text,"
            " e.entry_date, e.entry_text,"
            f" {stated_regnal_sql(conn, 'e')} AS regnal_year, m.short_code AS reign,"
            f" vm.short_code AS vol_reign, {place} AS raw_location_text,"
            f" {order} AS entry_order,"
            f" CASE WHEN {canon} THEN 1 ELSE 0 END AS canonical"
            " FROM entries e LEFT JOIN monarchs m ON m.id = e.monarch_id"
            " LEFT JOIN volumes v ON v.id = e.volume_id"
            " LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
            " WHERE e.leaf IS NOT NULL"):
        ident = ia_identifier(e["source_url"])
        if ident:
            rows_of[ident].append(dict(e))
        else:
            no_ident += 1
    held = collections.defaultdict(list)
    for name in (os.listdir(cache) if os.path.isdir(cache) else ()):
        if (m := re.match(r"(.+)_leaf(\d+)\.tsv$", name)):
            held[m.group(1)].append(int(m.group(2)))
    jobs = sorted(((ident, cache, sorted(held.get(ident, ())), rows,
                    positional, notes, addresses, address_line,
                    wide_breaks, heads)
                   for ident, rows in rows_of.items()),
                  key=lambda j: -len(j[3]))
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(survey_volume, jobs))
    return {"results": results, "no_ident": no_ident,
            "leaves": sum(len(v) for v in held.values()), "notes": notes,
            "addresses": addresses, "address_line": address_line,
            "wide_breaks": wide_breaks, "heads": heads}


# A ceiling, set AT the class the proposals are drawn from: every act the
# reader places on its own leaf carrying another act's day, 24,971 on the
# served corpus of 2026-10-04. Every proposal is one of them, so a breach
# means the class has changed meaning. NOTHING is truncated: `proposals`
# raises TooManyDays and nothing is written.
MAX_DAYS = 24971


class TooManyDays(RuntimeError):
    """More acts want their day than carry another act's day."""


NO_OWN_DATE = ("its regnal year gives the day printed beside it no date: it"
               " carries no regnal year, or the day is one no calendar holds"
               " (leaf 87's `July 38.`, the flat-topped bold 3)")
LOST_BESIDE = ("it takes the day printed above it, and beside it the margin"
               " holds text that is neither a year nor a readable date: its"
               " own date may be one Tesseract lost, which both readings"
               " would then share")
YEAR_UNWITNESSED = ("its regnal year moves it into another calendar year, and"
                    " the year printed above it, read back, is not that year:"
                    " the regnal year may be the doubtful part")
DAY_ELSEWHERE = "it carries a day its leaf does not print"
# "The like to the justiciary of Ireland ... under date 5 August.": an act
# sent under another date than the margin's states it in its own words, so
# the day printed beside it is not its day either. Two of the 535 writs read
# with their address on 2026-10-28 were so, both readings of one writ of
# CCR 1318-23 printed under `July 31. Cowick.` beside the letter above them
# (`close-ia_cu31924091068977-00086` and the second scan's `-00085`; the
# independent review of the address's write, its crops). It asks only a writ
# read with its address. By any path the words alone are no witness: of the
# 16,348 acts the day ledger held as written on 2026-10-28, 6 say `under
# date`, and 4 of those are the act's own day with a renewal or the Foedera
# beside it (`Renewed because sealed at another time under date 20 March`,
# `patent-ia_calendarpatentr02blacgoog-00729`); the other 2 are `The like to
# the same, under date 27 May` (`close-ia_calendarclosero06offigoog-00389`),
# TODO.md's.
UNDER_DATE_RE = re.compile(r"\bunder\s+date\b", re.I)
OWN_WORDS_DATE = ("read with the address the row before ends with, its own"
                  " words state its date (`The like ... under date 5"
                  " August.`): an act sent under another date than the day"
                  " printed beside it, which it does not take")
YEAR_REFUTED = ("read with the address the row before ends with, the parser"
                " in position gives it another year than its regnal year"
                " gives, and the year printed above it, read back, is not its"
                " regnal year's either: the regnal year is the doubtful part,"
                " and its day would be written a year out")
SCAN_REFUTES = ("read on its scan, the day printed beside it is not the day"
                " Tesseract read, and `data/aalt/collapsed_day_held.csv` holds"
                " the write back (the bold 3 read as 8)")
HEAD_YEAR_REFUTED = ("read without a running head's words, the parser in"
                     " position gives it another year than its regnal year"
                     " gives, by the head printed on its own page, and the"
                     " year printed above it, read back, is not its regnal"
                     " year's either: the regnal year is the doubtful part,"
                     " and its day would be written a year out")
NOTE_YEAR_REFUTED = ("read with the editors' note after it, its regnal year"
                     " gives a year the page above it does not print: the"
                     " note can say the act is another year's (`Vacated"
                     " because in the seventh year.`), and its regnal year is"
                     " then the roll's")


class HeldUnreadable(RuntimeError):
    """The held ledger is not there, or has no `slug` or `status` column:
    read as holding nothing, it would let through every write it exists to
    hold back, and the gate would pass over them (the review of step 7a)."""


def scan_refuted(path: str | None = None) -> dict:
    """{slug: why} for every act `HELD` (or `path`) holds back: its scan,
    read, prints another day than the one this pass would write. Any status
    but `rejected` or `withdrawn`, because a row only holds a write back.
    Read as `etl.io` reads a decision file (a spreadsheet's BOM, headers in
    any case), and refused, never read as empty, where the file is not
    there or names no `slug` or `status` (`HeldUnreadable`). A hold keeps a
    write from happening; it never puts one back (`--revert` does), and it
    holds by slug alone, so the 3/8 item must release it when it reaches
    the act."""
    import csv
    path = path or HELD
    if not os.path.exists(path):
        raise HeldUnreadable(f"no held ledger at {path}: what it holds back"
                             " cannot be told. Nothing written.")
    with open(path, newline="", encoding="utf-8-sig") as f:
        rd = csv.DictReader(f)
        names = {(n or "").strip().lower() for n in rd.fieldnames or ()}
        if not {"slug", "status"} <= names:
            raise HeldUnreadable(f"{path} names no slug or status column:"
                                 " what it holds back cannot be told."
                                 " Nothing written.")
        rows = [{(k or "").strip().lower(): (v or "").strip()
                 for k, v in r.items() if k is not None} for r in rd]
    return {r["slug"]: r.get("why", "") for r in rows
            if r.get("slug") and r.get("status", "")
            not in ("rejected", "withdrawn")}


# A `read on its scan:` mark (`etl.sequence --only --read-on-scan`) is a
# reading of the page that refuted the date a row held, and no pass lifted
# one before step 2 of the head-stripped reading (2026-12-06):
# `regnalturnover._lifts_mark` lifts an `out of sequence:` mark and leaves a
# scan's reading standing, because that pass moves the year and the day stays
# the one the scan refuted. This pass writes the DAY, so where it writes the
# day the reading says the page prints beside the act, the reading is
# answered: `-03070`, the licence on leaf 322 of calendarpatentr00offigoog,
# was marked because its scan `prints Jan. 5. Lincoln. beside this licence`
# where it carried the foot's Jan. 15, and read without the running head's
# words it takes Jan. 5. The lift is a `date_confidence` cell in THIS pass's
# ledger, back to the confidence the mark replaced; `refile.LATER_LEDGERS`
# names that ledger, so the marks' gate reads the cell as lifted, not
# undone, and `--revert` puts the mark back with the day. It is asked of the
# reading's FIRST `prints`: one that names no day (`prints no margin date`,
# `-03071`), a year (`prints 1335. over July 8.`, `iowa_e3v3-02293`) or
# another day leaves the mark standing, and so does a reading that names the
# editors' correction of the day (`July 5. [rectius June 5.]`, `-03254`),
# where the day printed is not the right one either. It never compares the
# YEAR: a reading that names the day first and a doubtful year after it would
# be lifted by that day written (none does among the 17 scan marks of
# 2026-12-06). Revert this pass BEFORE the marks ledger (`etl.sequence
# --revert`), as `regnalfromdate.taken_over` asks of its two ledgers: the
# other way round, the marks revert finds the lift and the day revert then
# puts `uncertain` back over a mark already gone. And a mark written again
# over a lifted one (`--only --read-on-scan` re-run) leaves this ledger's
# lift unheld, which the day gate reads as a rebuild: lift it by name here.
SCAN_MARK = "read on its scan:"
_SCAN_PRINTS_RE = re.compile(
    r"prints\s+(?P<mon>[A-Z][a-z]{2,8}\.?)\s*(?P<day>\d{1,2})(?!\d)")


def scan_marks(conn: sqlite3.Connection, slugs: set,
               path: str | None = None) -> dict:
    """{slug: the marks ledger's row} for each of `slugs` this corpus still
    holds marked by a `read on its scan:` mark (`path`, default
    `etl.sequence.LEDGER`). Read off the corpus (`refile._holds`), never the
    file's status column; a missing file marks nothing."""
    from etl import refile, sequence
    path = path or sequence.LEDGER
    if not slugs or not os.path.exists(path):
        return {}
    return {r["slug"]: r for r in refile.read_day_ledger(path)
            if r.get("slug") in slugs and r.get("status") != "withdrawn"
            and r.get("column") == "date_confidence"
            and (r.get("why") or "").startswith(SCAN_MARK)
            and refile._holds(conn, r) == "new"}


def lifts_scan_mark(mark: dict, iso: str) -> bool:
    """Whether writing `iso` answers the mark's reading: its first `prints`
    names exactly that month and day, and no `rectius` corrects it."""
    why = mark.get("why") or ""
    if not why.startswith(SCAN_MARK) or "rectius" in why:
        return False
    first = re.search(r"\bprints\b", why)
    m = _SCAN_PRINTS_RE.match(why, first.start()) if first else None
    return bool(m) and (month_number(m["mon"]), int(m["day"])) == (
        int(iso[5:7]), int(iso[8:10]))


def _year_witnessed(n: dict) -> bool:
    """The calendar year a repair would write is the one the row holds, or
    the one the year printed above the act names, read back. A day moves
    inside a regnal year; a year moves, or is given to an undated row, only
    on two printed things."""
    if not n["year_moves"] and n.get("entry_date"):
        return True
    # a row the corpus holds undated has no year to keep: 37 proposals of
    # 2026-10-04 date rows whose carried day no calendar holds (`March 38`)
    return n["page_agrees"] == 1


def proposals(conn: sqlite3.Connection, got: dict,
              held: str | None = None,
              marks: str | None = None) -> tuple[list[dict], dict]:
    """-> (the cells the repair would write, {why: [slugs]} it leaves).

    A row is proposed where the three readings meet (the module docstring):
    the reader says it carries another act's day printed on its leaf, the
    parser in Tesseract's order reads it as stored, and the parser in
    printed order gives the same words, one act, the day printed beside it.
    Its date is that day under the regnal year it holds; the calendar year
    may move only where the page prints the new one. One ledger row per cell
    that changes, of `raw_date_text`, `entry_date`, `month`, `year`. An act
    the held ledger (`held`, default `HELD`) holds back is refused last, so
    every other guard still names it first (`scan_refuted`), the act's own
    words (`OWN_WORDS_DATE`) included. An act marked uncertain by name
    because its scan prints the day this pass gives it has the mark lifted
    in the same ledger (`marks`, default `etl.sequence.LEDGER`;
    `lifts_scan_mark`)."""
    from etl import refile
    left: dict = collections.defaultdict(list)
    take = []
    refuted = scan_refuted(held)
    # An act read with the note row after it asks the page for its year even
    # where the year does not move. The review of 2026-10-26 read leaf 546
    # of CPR 1330-34: `1333. / Oct. 3. Waltham.`, *Vacated because in the
    # seventh year.*, and the row's regnal year 8 gives 1334; 19 of the 270
    # such acts sat under a page printing another year, 7 of them a year
    # off by their note. A misread page year (`1381.` over `-01709`, for
    # 1331) is refused with them: reading a margin as misread is a licence
    # no pass here has had.
    noted = {s for r in got["results"] for s in r.get("noted", ())}
    addressed = {s for r in got["results"] for s in r.get("addressed", ())}
    headed = {s for r in got["results"] for s in r.get("headed", ())}
    for r in got["results"]:
        left["read in position, it takes another day, though it carries its"
             " own: a right day the parser in position would change"].extend(
            r["own_changed"])
        for n in r["named"]:
            how = n["in_position"]
            if n["why"] != PAGE_DAY:
                left[DAY_ELSEWHERE].append(n["slug"])
            elif how not in (GIVES_OWN, GIVES_OWN_ELSEWHEN):
                left[how or "not read in position"].append(n["slug"])
            elif not n["own_date"]:
                left[NO_OWN_DATE].append(n["slug"])
            elif not n.get("level") and n.get("lost_beside"):
                left[LOST_BESIDE].append(n["slug"])
            elif not _year_witnessed(n):
                left[YEAR_UNWITNESSED].append(n["slug"])
            elif n["slug"] in noted and n.get("page_agrees") == 0:
                left[NOTE_YEAR_REFUTED].append(n["slug"])
            elif (n["slug"] in addressed and how == GIVES_OWN_ELSEWHEN
                  and n.get("page_agrees") == 0):
                # Two printed things against the year it holds: the head the
                # parser in position meets first, and the page's own year.
                # Leaf 323 of CCR 1279-88 heads `13 EDWARD I.` and prints
                # `1284.` over writs dated by 12 Edward I's arithmetic
                # (`-01864`, `-01866`), and leaf 159 of CCR 1318-23 heads 13
                # Edward II over `1319.` (`-00893`): the review of the
                # address's write, 2026-10-28, read them on the crops. One of
                # them alone is no witness: of the 535 writs read with their
                # address, 30 sit under a page year that is not their regnal
                # year's, most of it misread. It asks only a writ read with
                # its address, as the note's guard above asks only an act
                # read with its note: where the head is misread past the
                # reign the parser in position dates by the margin's year,
                # and the two would be one printed thing read twice. The
                # 4 October write gave 908 acts of this shape the day under
                # their stored regnal year (`test_both_kinds_of_own_day_are
                # _written`; 908 of its 16,595 candidates), and whether any
                # is a year out is TODO.md's.
                left[YEAR_REFUTED].append(n["slug"])
            elif (n["slug"] in headed and how == GIVES_OWN_ELSEWHEN
                  and n.get("page_agrees") == 0):
                # The address's guard, asked of a row read without its head:
                # the head the parser in position meets first is the one the
                # row's own words carry the tail of, and the page prints a
                # year. The survey of 2026-12-06 found 5 of the first 256
                # proposals so: `calendarpatentr00britgoog-00182` holds 8
                # Henry IV (1406) under page 17's `1401.` (the bold 3 read
                # as 8), and the write would have kept the year.
                left[HEAD_YEAR_REFUTED].append(n["slug"])
            else:
                take.append(n)
    if len(take) > MAX_DAYS:
        raise TooManyDays(f"{len(take):,} acts would take the day printed"
                          f" beside them, more than the {MAX_DAYS:,} that"
                          " carried another act's day when the ceiling was"
                          " set: nothing written")
    cells = []
    by_slug = {n["slug"]: n for n in take}
    slugs = sorted(by_slug)
    marked = scan_marks(conn, set(by_slug), marks)
    for i in range(0, len(slugs), 500):
        chunk = slugs[i:i + 500]
        for eid, slug, raw, iso, month, year, text in conn.execute(
                "SELECT id, slug, raw_date_text, entry_date, month, year,"
                " entry_text FROM entries"
                f" WHERE slug IN ({', '.join('?' * len(chunk))})", chunk):
            if slug in addressed and UNDER_DATE_RE.search(text or ""):
                left[OWN_WORDS_DATE].append(slug)
                continue
            if slug in refuted:
                left[SCAN_REFUTES].append(slug)
                continue
            n = by_slug[slug]
            new_iso = n["own_date"]
            why = (f"printed beside {n['printed']} on leaf {n['leaf']}"
                   f"{' overleaf' if n['overleaf'] else ''}, where it carried"
                   f" {raw!r}, another act's day; read in printed order the"
                   f" parser gives it {n['position_raw_date_text']!r}, dated"
                   f" by its regnal year {n['regnal_year']} {n['reign']}")
            for col, old, new in (
                    ("raw_date_text", raw, n["position_raw_date_text"]),
                    ("entry_date", iso, new_iso),
                    ("month", month, int(new_iso[5:7])),
                    ("year", year, int(new_iso[:4]))):
                if refile._as_written(old) != refile._as_written(new):
                    cells.append(refile._row("entries", eid, slug, col, old,
                                             new, why))
            if (mark := marked.get(slug)) and lifts_scan_mark(mark, new_iso):
                cells.append(refile._row(
                    "entries", eid, slug, "date_confidence", mark["new"],
                    mark["old"],
                    f"etl.sequence --only marked it {mark['new']} because its"
                    f" scan was read as printing another day than {iso}"
                    f" (sequence_marks.csv), and this pass gives it {new_iso},"
                    f" the day that reading says its page prints: the mark is"
                    f" lifted to {mark['old']}, the confidence it held before"
                    f" it."))
    for c in cells:
        c["proposed_by"] = PROPOSER
    for why in (OWN_WORDS_DATE, SCAN_REFUTES):
        if why in left:
            left[why].sort()
    return refile._sorted(cells), left


def unread_of(got: dict) -> set:
    """The rows whose page this machine could not read: no verdict on them
    was reached, so a ledger row of theirs is kept, never withdrawn
    (`refile.write_cells(keep=)`, and the reason it exists)."""
    return {s for r in got["results"] for s in r["unread"]}


def apply(conn: sqlite3.Connection, cells: list[dict], unread: set,
          path: str | None = None, write: bool = True) -> int:
    """Write the cells, every original on disk first. -> cells written.
    Through `etl.refile.write_cells`, the one cell ledger."""
    from etl import refile
    return refile.write_cells(conn, cells, path or LEDGER,
                              decided_by=PROPOSER, withdrawn=WITHDRAWN,
                              undo="--revert", write=write,
                              keep=frozenset(unread), owner=PROPOSER)


def revert(conn: sqlite3.Connection,
           path: str | None = None) -> tuple[int, list[str]]:
    """Put back every original this repair wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or LEDGER, owner=PROPOSER)


def held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every entry the ledger settled
    (`refile.entries_held`), read off the corpus and never the file."""
    from etl import refile
    return refile.entries_held(conn, path or LEDGER)


def judged(got: dict) -> int:
    """How many acts the reader placed and judged by the day beside them:
    0 means no page was read, which is never a verdict."""
    return sum(n for r in got["results"]
               for (why, _, _), n in r["tally"].items()
               if why in (OWN_DAY, PAGE_DAY, OFF_DAY))


COMPANIONS = """
Days moved, a few across a year or a reign. Run these next, in order:

    python3 -m etl.refile <db>                  # report: what would refile
    python3 -m etl.sequence <db> --apply        # dates out of enrolment order
    python3 -m etl.precompute <db>              # the decade facets
    python3 -m etl.personconflation <db> --lives-only   # the lifetime bands
  and re-derive the volume aggregates (etl.db.recount_stored_totals +
  stamp_corpus): a volume whose first or last act moved advertises it.
"""


def _plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}"


def report(got: dict, cells: list[dict], left: dict) -> None:
    """What the survey judged, what it would write, and every refusal."""
    entries = {c["slug"] for c in cells}
    print(f"the collapsed day: {judged(got):,} acts judged by the day printed"
          f" beside them, on {got['leaves']:,} cached leaves")
    print(f"  this pass gives {_plural(len(entries), 'act', 'acts')} the day"
          f" printed beside them, {_plural(len(cells), 'cell', 'cells')}:")
    for col, n in sorted(collections.Counter(
            c["column"] for c in cells).items()):
        print(f"  {n:>9,}  {col}")
    years = {c["slug"] for c in cells if c["column"] == "year"}
    print(f"  {len(years):>9,}  of them into another calendar year, each under"
          f" a year printed above it")
    moved = [n for r in got["results"] for n in r["named"]
             if n["slug"] in entries
             and (n.get("position_place") or None)
             != (n.get("raw_location_text") or None)]
    print(f"  {len(moved):>9,}  of them also print another place beside them"
          f" than the one they carry, which this pass does not write")
    if got.get("notes"):
        noted = {s for r in got["results"] for s in r.get("noted", ())}
        print(f"  {len(entries & noted):>9,}  of them read with the editors'"
              f" note row after them, which keeps its own day")
    if got.get("addresses"):
        addressed = {s for r in got["results"] for s in r.get("addressed", ())}
        print(f"  {len(entries & addressed):>9,}  of them read with the"
              f" address the row before ends with, which keeps its words")
    if got.get("wide_breaks") and got.get("addresses"):
        widened = {s for r in got["results"] for s in r.get("widened", ())}
        print(f"  {len(entries & widened):>9,}  of them read with an address"
              f" after an act break the scan hides")
    if got.get("address_line") and got.get("addresses"):
        under = {n["slug"] for r in got["results"] for n in r["named"]
                 if n.get("level_at_address") and n.get("lost_beside")}
        print(f"  {len(entries & under):>9,}  of them level with their day"
              f" at their address's first line, with margin text beside"
              f" their own first word: the place printed under the date")
    lifted = {c["slug"] for c in cells if c["column"] == "date_confidence"}
    print(f"  {len(lifted):>9,}  of them marked uncertain by name, the mark"
          f" lifted: its scan was read as printing the day this pass gives")
    if got.get("heads"):
        headed = {s for r in got["results"] for s in r.get("headed", ())}
        print(f"  {len(entries & headed):>9,}  of them read without a running"
              f" head's words their row opens with, of"
              f" {_plural(len(headed), 'act', 'acts')} so read in position")
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        if not slugs:
            continue
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {', '.join(sorted(slugs)[:3])}")


# ---------------------------------------------------------------------------
# The place carried with the day.
#
# The margin line an act took its day from carried a place too, so an act
# given the day printed beside it still carried the place printed beside
# ANOTHER act: `patent-ia_calendarofpaten02grea-02144` (leaf 296 of CPR
# 1313-17, "Mandate in pursuance", under `July 6. Westminster.`) carried
# `Thunderley`, the foot's place. Measured 2026-10-05 over the 16,097 acts
# the day ledger holds: the parser in printed order gives each of them one
# act and the day the ledger wrote, the parser in Tesseract's order gives
# each the place it carries, and 7,004 of them are printed beside another
# place than the one they carry. A place is a LINK, not only a cell of text:
# `raw_location_text` is the reading and `location_id` the place it names,
# so both move together or neither does. A day `--revert` refuses while a
# place ledger it asks still holds a place it gave: the default always, and
# every one named with `--place-ledger`, a rehearsal's own. One it is not
# told about it cannot see, so it prints what it asked
# (`places_given_with_the_day`).
#
# An act the day pass read with the editors' note after it (2026-10-26, 251
# acts) is read so here too: the same note (`notes_after`, over every row on
# its leaf), the same words (`aligned`, under the margin text the day ledger
# replaced). Keyed on the act's own words, the place pass found none of the
# 251 in either reading and refused every one as "not one act" before any
# place was compared, though 106 of them print another place beside them
# than the one they carry (2026-10-26, fourth pass).

PLACE_LEDGER = os.path.join(ROOT, "data", "aalt", "collapsed_day_places.csv")
# A ledger is written and undone by the pass that wrote it (`refile._owned_by`
# reads `proposed_by`), and this pass shares a module with the day's: its own
# name keeps `--revert` of one from undoing the other.
PLACE_PROPOSER = "etl.collapsedday --places"
PLACE_WITHDRAWN = ("no longer proposed: the act's own margin, read in printed"
                   " order, no longer names one place the corpus links, or"
                   " the day ledger no longer holds the act as written")
# A ceiling AT the class: every act the day ledger holds whose own margin,
# read in printed order, names another place than the one it carries, 7,004
# on 2026-10-05. A breach means the class has changed meaning; nothing is
# truncated and nothing is written. (The 251 acts read with their note,
# 2026-10-27, add 106 to the class: the ceiling is on one run's proposals,
# 77 that day, after which the place ledger holds 5,143 acts.)
MAX_PLACES = 7004

NOT_HELD = ("the collapsed day's ledger does not hold it as written, so the"
            " margin it took its day from is not settled")
PLACE_NOT_ONE = ("read in printed order, its words are not one act with the"
                 " day the ledger wrote")
PLACE_NOT_AS_STORED = ("the parser in Tesseract's order no longer gives it"
                       " the place it carries")
NO_PRINTED_PLACE = ("its own margin, read in printed order, holds no place the"
                    " parser reads: a place that is not printed is not"
                    " written, and the one it carries is kept")
PLACE_UNLINKED = ("the place printed beside it is a reading no entry of the"
                  " corpus is linked from to one place")
SPELLING = ("the place printed beside it is a spelling of the one it carries,"
            " or one name holds the other (`Weatminster` for `Westminster`,"
            " `Eltham Manor` for `Eltham`): not a move, and not written")
# No refusal reads the day's itinerary any more. One did, from the first
# version (2026-10-05): an act was refused where the other acts of its day
# were as often at the place it carried as anywhere. It refused 278, and of
# 24 read on their scans, drawn at random, all 24 carry another act's place
# (`docs/review/2026-10-05-what-the-place-pass-left.md` §3). The day is no
# witness against the page: on 8 February 1385 the corpus's 17 other acts
# with a place are all at Westminster, and the page of
# `fine-ia_calendaroffinero10greauoft-00352` prints `Sheen`. Its 89.0% was
# measured on acts carrying their own day, a different population, and what
# it refused was by construction a page printing a place its day was no more
# often at than the one carried: the day's minority, or a tie (43 of the 218
# it no longer refuses, counted by the review of the fourth pass). Of those
# 218, 32 have been read on their scans and all 32 are right. What the day
# still does is confirm, below: a location no gazetteer placed.
UNPLACED = ("the place printed beside it is a location the gazetteer never"
            " placed, and the other acts of its day do not confirm it: the"
            " pipeline made locations of truncated and junk readings, and two"
            " readings of one TSV share what it lost (`Castle` where leaf 51"
            " prints `Windsor Castle.`, `sic)` for `Rhuddlan`)")


def _place_letters(s: str | None) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def one_place(a: str | None, b: str | None) -> bool:
    """Two place names this pass will not judge between.

    The corpus links OCR spellings of one place to rows of their own --
    `Weatminster` (345 entries), `W estminster`, `Westininster`, each a
    location -- and the fold joins only 24 of them, so a fold-aware compare
    alone counted 665 spellings as moves (2026-10-05: 63 acts would have gone
    from `Westminster` to `W estminster`). So the same letters near enough
    (a ratio of 0.8 over letters alone: one wrong glyph in `Westminster` is
    0.91, `Winsdor` for `Windsor` 0.86), or every word of one inside the
    other (`Tower London` and `Tower`), is one place. Erring towards "one
    place" errs towards writing nothing: `Elham` and `Eltham` are two
    villages and are held back together, which costs a repair and harms no
    reading."""
    la, lb = _place_letters(a), _place_letters(b)
    if not la or not lb:
        return False
    if difflib.SequenceMatcher(None, la, lb).ratio() >= 0.8:
        return True
    wa = set(re.findall(r"[a-z]{3,}", (a or "").lower()))
    wb = set(re.findall(r"[a-z]{3,}", (b or "").lower()))
    return bool(wa and wb) and (wa <= wb or wb <= wa)


def place_volume(job: tuple) -> dict:
    """One volume's acts, read again for the place printed beside them.

    `job` is (identifier, cache, the leaves it holds, the rows). Each row
    carries the day ledger's original `raw_date_text` as `old_raw`, which is
    what the parser in Tesseract's order still reads: the place it carries
    is that reading's. A row may carry `note`, the editors' note row after
    it on its leaf, and is then read as the day pass read it: its own words
    where the parser reads them as stored, else with the note's (`aligned`).
    A row may carry `address`, the runs of the row before's last words that
    may be a Close Roll writ's address (`addresses_before`), and its act in
    printed order is then looked up as the day pass looked it up: under
    those words, or, where position holds no act of them alone, under the
    one address position holds with them (`in_position`). The reading in
    Tesseract's order stays keyed on the row's own words, which is how that
    reading cut the address onto the row before. A fifth element, true,
    reads the page in printed order with the editors' `[rectius ...]` as
    the correction it is (`parse_djvu._parse_pages(..., corrections=True)`):
    leaf 327 of CPR 1232-47's `-03254`, printed beside `July 5.` /
    `[rectius` / `June 5.]` / `Pons.`, is read with `Pons`, not `rectius`.
    A sixth element, true, looks the act up as the day pass has since step
    2 of the head-stripped reading (2026-12-06): where position holds no act
    of its words and none with an address, under the words left once the
    running head's tail it opens with is cut off (`in_position(...,
    heads=True)`). Keyed on its own words the place pass finds none of the
    248 acts that write gave their day, and leaves each at the place it
    carried (`-03070`, printed beside `Jan. 5.` / `Lincoln.` on leaf 322 of
    `calendarpatentr00offigoog`, keeps the foot's Navenby).
    -> {"rows": [...], "unread": [slugs]}."""
    ident, cache, leaves, rows, *more = job
    corrections = bool(more and more[0])
    heads = bool(len(more) > 1 and more[1])
    out = {"rows": [], "unread": []}
    held = set(leaves)
    last = max(leaves, default=-1)
    for e in rows:
        # its own leaf, and the next one its words may run onto: without it
        # the parser reads a shorter act, which is no verdict on this one
        if e["leaf"] not in held or (e["leaf"] < last
                                     and e["leaf"] + 1 not in held):
            out["unread"].append(e["slug"])
    if not leaves:
        return out
    texts = {}
    for leaf in leaves:
        with open(ocr_tesseract.tsv_path(ident, leaf, cache),
                  encoding="utf-8", errors="replace") as f:
            texts[leaf] = f.read()
    span = range(max(leaves) + 1)
    reign = rows[0]["vol_reign"] or rows[0]["reign"]
    as_read, by_position = (collections.defaultdict(list),
                            collections.defaultdict(list))
    for r in _parse_pages([(ocr_tesseract.tsv_to_page(texts[leaf])
                            if texts.get(leaf) else [], None, leaf)
                           for leaf in span], ident, reign, split=True):
        as_read[(r["leaf"], r["raw_date_text"], r["entry_text"])].append(r)
    for r in _parse_pages([(ocr_tesseract.tsv_to_page(texts[leaf], tops=True)
                            if texts.get(leaf) else [], None, leaf)
                           for leaf in span], ident, reign, split=True,
                          by_position=True, corrections=corrections):
        by_position[(r["leaf"], r["entry_text"])].append(r)
    unread = set(out["unread"])
    for e in rows:
        if e["slug"] in unread:
            continue
        # the words the parser read this row as when the day was written,
        # under the margin text that day replaced; a row it reads neither
        # way is looked up by its own words, exactly as before
        text = (aligned({**e, "raw_date_text": e["old_raw"]}, as_read,
                        e.get("note")) or e["entry_text"])
        a = as_read.get((e["leaf"], e["old_raw"], text), ())
        # and the words position holds its act under: those, or the address
        # the row before ends with and those, as the day pass looked it up
        # (keyed on the row's words alone, the place pass found none of the
        # 530 writs the day pass wrote so on 2026-10-29 and refused all 530
        # as not one act)
        key = in_position(e["leaf"], text, by_position, e.get("address"),
                          heads)
        p = by_position.get((e["leaf"], key), ())
        # only the address's path puts words BEFORE the row's, and only the
        # head's path looks it up by FEWER, so the two are told apart by
        # which end of the key the row's words stand at (the day pass's
        # survey counted `addressed` wherever the key differed, which only
        # the address path could make so until the head path did)
        addressed = key != text and key.endswith(f" {text}")
        headed = key != text and text.endswith(key)
        out["rows"].append({
            **e, "noted": int(text != e["entry_text"]),
            "addressed": int(addressed), "headed": int(headed),
            "as_read": len(a),
            "as_read_place": a[0]["raw_location_text"] if len(a) == 1 else None,
            "in_position": len(p),
            "position_date": p[0]["raw_date_text"] if len(p) == 1 else None,
            "position_place": (p[0]["raw_location_text"] if len(p) == 1
                               else None)})
    return out


def _day_ledger_originals(path: str) -> dict:
    """{slug: the `raw_date_text` the day ledger replaced}, live rows only."""
    from etl import refile
    return {r["slug"]: r["old"] for r in refile.read_day_ledger(path)
            if r.get("column") == "raw_date_text"
            and r.get("status") != "withdrawn"}


def notes_beside(conn: sqlite3.Connection, rows_of: dict) -> dict:
    """{slug: the words of the editors' note row after it on its leaf},
    for every act in `rows_of` ({Archive identifier: rows}), found as the
    day pass's survey finds them: `notes_after` over every row the corpus
    files on that leaf under that identifier, in `entry_order`. A corpus
    with no `entry_order` holds no note an act can be read with."""
    if "entry_order" not in {r[1] for r in conn.execute(
            "PRAGMA table_info(entries)")}:
        return {}
    want = {(ident, e["leaf"]) for ident, rows in rows_of.items()
            for e in rows}
    asked = {e["slug"] for rows in rows_of.values() for e in rows}
    on_leaves = collections.defaultdict(list)
    for slug, url, leaf, order, text in conn.execute(
            "SELECT slug, source_url, leaf, entry_order, entry_text"
            " FROM entries WHERE leaf IS NOT NULL"):
        ident = ia_identifier(url)
        if (ident, leaf) in want:
            on_leaves[ident].append({"slug": slug, "leaf": leaf,
                                     "entry_order": order,
                                     "entry_text": text})
    out = {}
    for rows in on_leaves.values():
        out.update((slug, note) for slug, note in notes_after(rows).items()
                   if slug in asked)
    return out


def addresses_beside(conn: sqlite3.Connection, rows_of: dict,
                     wide: bool = False) -> dict:
    """{slug: the runs of the row before's last words that may be its
    address}, for every act in `rows_of` ({Archive identifier: rows}),
    found as the day pass's survey finds them: `addresses_before` over
    every row the corpus files by leaf under that identifier, in
    `entry_order` across the volume, as `survey_corpus` groups them (the
    row before may be filed on the leaf before, so it is the item's rows
    and not the act's leaf that are asked). `wide` asks `addresses_before`
    for the runs after an act break the scan hides too, as the day pass's
    survey does with `wide_breaks`: a writ the day pass read with such an
    address is looked up in position with it, or the place pass finds no
    act of it (58 of the 128 writs step 6 of the address item measured print
    another place). A corpus with no `entry_order` holds no address an act
    can be read with."""
    if "entry_order" not in {r[1] for r in conn.execute(
            "PRAGMA table_info(entries)")}:
        return {}
    asked = {e["slug"] for rows in rows_of.values() for e in rows}
    of_item = collections.defaultdict(list)
    for slug, url, order, text in conn.execute(
            "SELECT slug, source_url, entry_order, entry_text"
            " FROM entries WHERE leaf IS NOT NULL"):
        ident = ia_identifier(url)
        if ident in rows_of:
            of_item[ident].append({"slug": slug, "entry_order": order,
                                   "entry_text": text})
    out = {}
    for rows in of_item.values():
        out.update((slug, runs) for slug, runs in
                   addresses_before(rows, wide).items() if slug in asked)
    return out


def survey_places(conn: sqlite3.Connection, cache: str,
                  path: str | None = None, workers: int = 6,
                  places: str | None = None, notes: bool = True,
                  addresses: bool = True, wide_breaks: bool = True,
                  corrections: bool = True, heads: bool = False) -> dict:
    """Every act the day ledger holds as written, read again for its place.

    -> {"rows": one dict per act read, "unread": slugs whose leaf this
    machine does not hold, "not_held": slugs the day ledger settled that
    this corpus does not hold as written, "day_ledger": every slug it
    names, "placed": the acts the place ledger at `places` (default
    `PLACE_LEDGER`) holds as written}. Opens nothing for writing. With
    `notes`, the default and what `etl.verify` and `--places --apply` both
    ask, an act is read with the words of the editors' note row after it,
    where the day pass read it so (`notes_beside`); without, the survey is
    what it was before 2026-10-27. With `addresses`, the default too since
    the write of 2026-10-29's second pass, a Close Roll writ is looked up
    in printed order with the address the row before ends with, where the
    day pass read it so (`addresses_beside`); without, the survey is what
    it was before that write. With `wide_breaks`, the default too since the
    write of step 7 of the address item, as the day pass's is, that address
    may follow an act break the scan hides as well (`addresses_beside(...,
    wide=True)`), so a writ the day pass read with one is looked up in
    position as the day pass looked it up; without, the survey is what it
    was before that write. With
    `corrections`, the default since 2026-11-28 and what `etl.verify` and
    `--places --apply` both ask, the page is read in printed order with the
    editors' `[rectius ...]` as the correction it is
    (`parse_djvu._parse_pages(..., corrections=True)`), so `-03254`, printed
    beside `July 5.` / `[rectius` / `June 5.]` / `Pons.`, is read with
    `Pons`; without, the survey is what it was before that write. With
    `heads`, a report until the place write it waits for (`--places
    --heads`), an act is looked up in printed order without the running
    head's tail it opens with, where position holds no act of its words and
    none with an address, as the day pass has looked it up since step 2 of
    the head-stripped reading (`place_volume`); without, the default, the
    survey is what it was before that step, and what `etl.verify`'s place
    gate asks."""
    from concurrent.futures import ProcessPoolExecutor
    from etl import refile
    from etl.canonical import canonical_sql
    path, places = path or LEDGER, places or PLACE_LEDGER
    held = (refile.entries_held(conn, path) if os.path.exists(path)
            else {"written": [], "unwritten": [], "drifted": []})
    # an act this pass already gave its place reads, in Tesseract's order,
    # as another place than the one it carries: that is the repair, not a
    # refusal (the rehearsal's second --apply named all 5,216 so)
    placed = set(refile.entries_held(conn, places)["written"]
                 if os.path.exists(places) else ())
    old = _day_ledger_originals(path) if os.path.exists(path) else {}
    named = {r["slug"] for r in refile.read_day_ledger(path)
             if r.get("status") != "withdrawn"} if os.path.exists(path) \
        else set()
    canon = canonical_sql(conn, "e")
    rows_of = collections.defaultdict(list)
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    written = sorted(held["written"])
    for i in range(0, len(written), 500):
        chunk = written[i:i + 500]
        for e in cur.execute(
                "SELECT e.id, e.slug, e.source_url, e.leaf, e.raw_date_text,"
                " e.entry_date, e.entry_text, e.raw_location_text, e.location_id,"
                " m.short_code AS reign, vm.short_code AS vol_reign,"
                f" CASE WHEN {canon} THEN 1 ELSE 0 END AS canonical"
                " FROM entries e LEFT JOIN monarchs m ON m.id = e.monarch_id"
                " LEFT JOIN volumes v ON v.id = e.volume_id"
                " LEFT JOIN monarchs vm ON vm.id = v.monarch_id"
                f" WHERE e.slug IN ({', '.join('?' * len(chunk))})", chunk):
            d = dict(e)
            d["old_raw"] = old.get(d["slug"], d["raw_date_text"])
            ident = ia_identifier(d["source_url"])
            if ident and d["leaf"] is not None:
                rows_of[ident].append(d)
    after = notes_beside(conn, rows_of) if notes else {}
    before = (addresses_beside(conn, rows_of, wide_breaks) if addresses
              else {})
    for rows in rows_of.values():
        for d in rows:
            d["note"] = after.get(d["slug"])
            d["address"] = before.get(d["slug"])
    leaves_of = collections.defaultdict(list)
    for name in (os.listdir(cache) if os.path.isdir(cache) else ()):
        if (m := re.match(r"(.+)_leaf(\d+)\.tsv$", name)):
            leaves_of[m.group(1)].append(int(m.group(2)))
    jobs = sorted(((ident, cache, sorted(leaves_of.get(ident, ())), rows,
                    corrections, heads)
                   for ident, rows in rows_of.items()),
                  key=lambda j: -len(j[3]))
    with ProcessPoolExecutor(workers) as ex:
        results = list(ex.map(place_volume, jobs))
    return {"rows": [r for res in results for r in res["rows"]],
            "unread": {s for res in results for s in res["unread"]},
            "not_held": sorted(held["unwritten"] + held["drifted"]),
            "day_ledger": named, "placed": placed,
            "asked": len(held["written"]),
            "day_written": set(held["written"]), "notes": notes,
            "addresses": addresses, "wide_breaks": wide_breaks,
            "corrections": corrections, "heads": heads}


def _links_and_days(conn: sqlite3.Connection, skip: set) -> tuple:
    """The corpus's own reading of a place, and its own itinerary.

    -> ({raw place text: Counter of the location ids it is linked to},
    {ISO day: Counter of the places its acts are at, by fold head}), both
    over every entry but `skip`, the day ledger's acts, so that neither
    moves when this pass writes. The links are what the place pipeline did
    to exactly this reading elsewhere, whichever pass did it: the index
    `etl.aalt.link` built when this was written mapped `Westminster` to the
    location `Westminster William` (its canonical names were folded and the
    last one read won; fixed later on 2026-10-05, a shared key now goes to
    the row named it), and 6,486 of these acts would have been linked
    there. The days
    are canonical crown acts only: a papal letter's day is Avignon's."""
    from etl.canonical import canonical_sql, place_folds
    folds = place_folds(conn)
    links: dict = collections.defaultdict(collections.Counter)
    for slug, raw, lid in conn.execute(
            "SELECT slug, raw_location_text, location_id FROM entries"
            " WHERE raw_location_text IS NOT NULL"):
        if slug not in skip:
            links[raw][lid] += 1
    canon = canonical_sql(conn, "e")
    days: dict = collections.defaultdict(collections.Counter)
    for slug, iso, lid in conn.execute(
            "SELECT e.slug, e.entry_date, e.location_id FROM entries e"
            " JOIN roll_types rt ON rt.id = e.roll_type_id"
            " WHERE e.entry_date IS NOT NULL AND e.location_id IS NOT NULL"
            f" AND rt.code <> 'papal' AND {canon}"):
        if slug not in skip:
            days[iso][folds.get(lid, lid)] += 1
    return links, days, folds


def linked_place(links: dict, folds: dict, raw: str) -> int | None:
    """The one place every other entry carrying exactly this reading is
    linked to, by fold head; None where none is, where some are unlinked, or
    where two places are."""
    got = links.get(raw)
    heads = {folds.get(lid, lid) for lid in got or ()}
    if len(heads) != 1 or None in heads:
        return None
    return next(iter(got)) if len(got) == 1 else heads.pop()


class TooManyPlaces(RuntimeError):
    """More acts want another place than were printed beside another place."""


def place_proposals(conn: sqlite3.Connection,
                    got: dict) -> tuple[list[dict], dict, list]:
    """-> (the cells this pass would write, {why: [slugs]} it leaves, the
    slugs whose printed place is the one they carry under another spelling).

    An act's place moves only where: the day ledger holds it as written; the
    parser in printed order gives its words one act with the day the ledger
    wrote, and a place; the parser in Tesseract's order gives it the place
    it carries; that printed place is a reading the corpus links, everywhere
    else, to one place; it is not the place the act carries under another
    spelling; and where the place it would go to is one no gazetteer placed,
    the acts of its day are most often there too (a tie confirms). The day
    refuses nothing else: where the other acts of its day are at the place
    it carried, the page still decides (the comment above `UNPLACED` says
    why). Then `raw_location_text` and `location_id` move together, each
    only where it changes. An act that carried no linked place (331 on
    2026-10-05) has nothing to compare, so a spelling of the printed place
    that was never linked is written, as a link it never had."""
    from etl import refile
    links, days, folds = _links_and_days(conn, got["day_ledger"])
    names, placed_at = {}, set()
    for lid, name, lat in conn.execute(
            "SELECT id, canonical_name, latitude FROM locations"):
        names[lid] = name
        if lat is not None:
            placed_at.add(lid)
    left: dict = collections.defaultdict(list)
    left[NOT_HELD].extend(got["not_held"])
    same, take = [], []
    for n in got["rows"]:
        if n["slug"] in got["placed"]:
            continue
        carried, printed = n["raw_location_text"], n["position_place"]
        if n["in_position"] != 1 or n["position_date"] != n["raw_date_text"]:
            left[PLACE_NOT_ONE].append(n["slug"])
            continue
        if n["as_read"] != 1 or (n["as_read_place"] or None) != (carried
                                                                  or None):
            left[PLACE_NOT_AS_STORED].append(n["slug"])
            continue
        if (printed or None) == (carried or None):
            continue
        if not printed:
            left[NO_PRINTED_PLACE].append(n["slug"])
            continue
        new = linked_place(links, folds, printed)
        if new is None:
            left[PLACE_UNLINKED].append(n["slug"])
            continue
        old = n["location_id"]
        if old is not None and (folds.get(old, old) == folds.get(new, new)
                                or one_place(carried, printed)
                                or one_place(names.get(old), names.get(new))):
            same.append(n["slug"])
            continue
        on_day = (days.get(n["entry_date"]) if n.get("entry_date") else None
                  ) or {}
        most = max(on_day.values(), default=0)
        here = on_day.get(folds.get(new, new), 0)
        # a location no gazetteer placed is written only where the acts of
        # its day are most often there too (the review of 2026-10-05: of 616
        # such writes, `Castle`, `Manor`, `Fork`, `sic)`, `we k` and
        # `Westminat Ort` were among them, two replacing a right place)
        if new not in placed_at and folds.get(new, new) not in placed_at \
                and not (most and here == most):
            left[UNPLACED].append(n["slug"])
            continue
        take.append((n, new))
    if len(take) > MAX_PLACES:
        raise TooManyPlaces(f"{len(take):,} acts would take the place printed"
                            f" beside them, more than the {MAX_PLACES:,}"
                            " printed beside another place when the ceiling"
                            " was set: nothing written")
    cells = []
    for n, new in take:
        why = (f"printed beside {n['position_date']} on leaf {n['leaf']}, read"
               f" in printed order: {n['position_place']!r}, where it carried"
               f" {n['raw_location_text']!r}, the place of the act whose day"
               f" it carried; linked as every other entry reading"
               f" {n['position_place']!r} is, to {names.get(new)!r}")
        eid = n["id"]
        for col, was, now in (("raw_location_text", n["raw_location_text"],
                               n["position_place"]),
                              ("location_id", n["location_id"], new)):
            if refile._as_written(was) != refile._as_written(now):
                c = refile._row("entries", eid, n["slug"], col, was, now, why)
                c["proposed_by"] = PLACE_PROPOSER
                cells.append(c)
    return refile._sorted(cells), left, same


def apply_places(conn: sqlite3.Connection, cells: list[dict], unread: set,
                 path: str | None = None, write: bool = True) -> int:
    """Write the cells, every original on disk first (`refile.write_cells`)."""
    from etl import refile
    return refile.write_cells(conn, cells, path or PLACE_LEDGER,
                              decided_by=PLACE_PROPOSER,
                              withdrawn=PLACE_WITHDRAWN,
                              undo="--places --revert", write=write,
                              keep=frozenset(unread), owner=PLACE_PROPOSER)


def revert_places(conn: sqlite3.Connection,
                  path: str | None = None) -> tuple[int, list[str]]:
    """Put back every place this pass wrote. -> (cells, left alone)."""
    from etl import refile
    return refile.revert_cells(conn, path or PLACE_LEDGER,
                               owner=PLACE_PROPOSER)


def places_held(conn: sqlite3.Connection, path: str | None = None) -> dict:
    """What THIS corpus holds of every act the place ledger settled."""
    from etl import refile
    return refile.entries_held(conn, path or PLACE_LEDGER)


def places_given_with_the_day(conn: sqlite3.Connection,
                              named: list | tuple = ()) -> dict:
    """{place ledger: the acts THIS corpus holds as it wrote them}, for the
    default place ledger (None where it has no file) and every one `named`.

    What a day `--revert` asks before it puts a day back: an act given its
    place with its day would otherwise pair the day it carried again with
    the place printed beside its own. The default is always asked. A
    rehearsal gives the place pass a ledger of its own (`--places --ledger`),
    and the first version of the refusal read only the default, so on a
    clone whose places a rehearsal's ledger recorded, the day went back
    alone with exit 0 (the review of 2026-10-05). A ledger the revert is not
    told about it cannot see; the caller prints what was asked.

    An act counts while ANY of its cells is still as this pass wrote it, not
    only while all are: an `etl.geofill` merge moves the link and leaves the
    reading, and counting whole acts let the day go back beside a reading
    this pass gave (the review of 2026-10-05, third pass). `--places
    --revert` puts back every such cell, so it still clears the refusal. A
    ledger named and not there, under any spelling of any path, or written
    by another pass, raises: a question with no answer is not a clear. A
    corpus with no `location_id` holds no place this pass gave."""
    from etl import refile
    out: dict = {}
    seen: set = set()
    for i, path in enumerate((PLACE_LEDGER, *named)):
        there = os.path.exists(path)
        if i and not there:
            raise RuntimeError(f"there is no place ledger at {path}, so"
                               " what it gave cannot be asked")
        if os.path.realpath(path) in seen:
            continue
        seen.add(os.path.realpath(path))
        if not there:
            out[path] = None
            continue
        rows = refile.read_day_ledger(path)
        refile._owned_by(rows, PLACE_PROPOSER, path)
        out[path] = (sorted({r["slug"] for r in rows
                             if r.get("status") != "withdrawn"
                             and refile._holds(conn, r) == "new"})
                     if "location_id" in refile.columns(conn, "entries")
                     else [])
    return out


def places_read(got: dict) -> int:
    """How many acts were read again for their place: 0 is never a verdict."""
    return len(got["rows"])


PLACE_COMPANIONS = """
Places moved. Run these next, in order:

    python3 -m etl.precompute <db>              # place summaries, top places
  and re-derive the stored totals (etl.db.recount_stored_totals +
  stamp_corpus): every place an act left or joined counts it.
"""


def report_places(got: dict, cells: list[dict], left: dict,
                  same: list) -> None:
    entries = {c["slug"] for c in cells}
    print(f"the place carried with the day: {places_read(got):,} acts the day"
          f" ledger holds, read again for the place printed beside them")
    print(f"  this pass gives {_plural(len(entries), 'act', 'acts')} the place"
          f" printed beside them, {_plural(len(cells), 'cell', 'cells')}:")
    for col, n in sorted(collections.Counter(
            c["column"] for c in cells).items()):
        print(f"  {n:>9,}  {col}")
    if got.get("notes"):
        # right under the proposals, whose subset it is
        noted = {n["slug"] for n in got["rows"] if n.get("noted")}
        print(f"  {len(entries & noted):>9,}  of them read with the editors'"
              f" note row after them, as the day pass read them"
              f" ({_plural(len(noted), 'act', 'acts')} read so)")
    if got.get("addresses"):
        addressed = {n["slug"] for n in got["rows"] if n.get("addressed")}
        print(f"  {len(entries & addressed):>9,}  of them read with the"
              f" address the row before ends with, as the day pass read them"
              f" ({_plural(len(addressed), 'act', 'acts')} read so)")
    if got.get("heads"):
        headed = {n["slug"] for n in got["rows"] if n.get("headed")}
        print(f"  {len(entries & headed):>9,}  of them read without the"
              f" running head's tail they open with, as the day pass read"
              f" them ({_plural(len(headed), 'act', 'acts')} read so)")
    print(f"  {len(got['placed']):>9,}  carry the place printed beside them"
          f" already, as the place ledger wrote it")
    print(f"  {len(same):>9,}  print the place they carry under another"
          f" spelling, and keep it")
    for why, slugs in sorted(left.items(), key=lambda kv: -len(kv[1])):
        if not slugs:
            continue
        print(f"  LEFT {len(slugs):>6,}  {why}")
        print(f"                first: {', '.join(sorted(slugs)[:3])}")


USAGE = """usage: python3 -m etl.collapsedday <db> [--places [--without-corrections] [--heads]] [--without-notes] [--without-addresses] [--without-address-line] [--without-wide-breaks] [--without-heads] [--cache DIR] [--write-ledger|--apply|--revert] [--ledger CSV] [--place-ledger CSV]"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m etl.collapsedday",
        description="An act takes the day printed beside it.")
    ap.add_argument("db", help="the corpus")
    ap.add_argument("--cache", default=CACHE,
                    help="the Tesseract cache (a worktree's symlink dangles:"
                    " pass the main checkout's data/aalt/tess_cache)")
    ap.add_argument("--ledger", default=None,
                    help="the ledger (default: the day's, or with --places"
                    " the place's)")
    ap.add_argument("--places", action="store_true",
                    help="the place carried with the day: give an act the day"
                    " ledger holds the place printed beside it")
    ap.add_argument("--place-ledger", action="append", default=[],
                    metavar="CSV",
                    help="with a day --revert: a place ledger whose acts must"
                    " have their place put back first, as a rehearsal's own"
                    " (repeatable; the default place ledger is always asked"
                    " too)")
    ap.add_argument("--without-notes", action="store_true",
                    help="read no act with the editors' note row after it"
                    " (`Vacated by surrender.`), as the survey read before"
                    " 2026-10-26: a report only, to measure what the notes"
                    " add")
    ap.add_argument("--without-addresses", action="store_true",
                    help="read no Close Roll writ with the address the row"
                    " before ends with (`To Reginald de Grey, justice of"
                    " Chester.`), which the parser in Tesseract's order cut"
                    " onto it, as the survey read before 2026-10-29: a"
                    " report only, to measure what the addresses add")
    ap.add_argument("--without-address-line", action="store_true",
                    help="ask a writ read with its address for a day level"
                    " with its own first word only, not with its address's"
                    " first line, as the survey read before step 4c's"
                    " write: a report only, to measure what the address's"
                    " line adds")
    ap.add_argument("--without-wide-breaks", action="store_true",
                    help="read no writ with an address the row before ends"
                    " with after an act break the scan hides (a recto head's"
                    " page number, a membrane note, `,` `:` `;`, a stopless"
                    " one-letter warrant, `)`, a `To` read `Jo` or `Tu`), as"
                    " the survey read before step 7's write: a report only,"
                    " to measure what the wide breaks add")
    ap.add_argument("--without-corrections", action="store_true",
                    help="with --places: read the editors' `[rectius ...]`"
                    " as the parser read it before 2026-11-28, a margin date"
                    " and a place of its own (leaf 327 of CPR 1232-47,"
                    " `July 5.` / `[rectius` / `June 5.]` / `Pons.`): a"
                    " report only, to measure what the corrections add")
    ap.add_argument("--without-heads", action="store_true",
                    help="look no row up without the running head's tail it"
                    " opens with (`. Part I. 309 Licence ...`, leaf 322 of"
                    " calendarpatentr00offigoog), as the survey read before"
                    " step 2 of the head-stripped reading wrote it: a report"
                    " only, to measure what the heads add")
    ap.add_argument("--heads", action="store_true",
                    help="with --places: look an act up without the running"
                    " head's tail it opens with, as the day pass has since"
                    " step 2 of the head-stripped reading (`-03070`, `. Part"
                    " I. 309 Licence ...`, leaf 322 of"
                    " calendarpatentr00offigoog): a report only until the"
                    " place write it waits for, since the place gate asks"
                    " the default survey")
    ap.add_argument("--workers", type=int, default=6)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write-ledger", action="store_true",
                      help="save every original this would write, and stop")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--revert", action="store_true")
    args = ap.parse_args(argv)
    if not os.path.exists(args.db):
        print(f"no corpus at {args.db}", file=sys.stderr)
        return 2
    if args.place_ledger and (args.places or not args.revert):
        print("--place-ledger is read by a day --revert only, to name a place"
              " ledger whose acts must have their place put back first; with"
              " --places the place ledger is --ledger. Nothing written.",
              file=sys.stderr)
        return 2
    if args.without_notes and (args.places or args.revert or args.apply
                               or args.write_ledger):
        # `etl.verify` asks the survey with the notes, so a write made
        # without them would withdraw every `proposed` row read with a note
        # and leave the gate failing on the acts it withdrew: one survey
        # writes, and it is the one the gate asks
        print("--without-notes is a report: the day pass reads an act alone"
              " only to measure what the notes add. Nothing written.",
              file=sys.stderr)
        return 2
    if args.without_addresses and (args.places or args.revert or args.apply
                                   or args.write_ledger):
        # `etl.verify` asks the default survey, which reads the addresses
        # since 2026-10-29, so a write made without them would leave the
        # day gate failing on every addressed act it did not write: one
        # survey writes, the one the gate asks, as with the notes
        print("--without-addresses is a report: the day pass reads a writ"
              " alone only to measure what the addresses add. Nothing"
              " written.", file=sys.stderr)
        return 2
    if args.without_address_line and (args.places or args.revert
                                      or args.apply or args.write_ledger):
        # `etl.verify` asks the default survey, which asks the address's
        # line since step 4c's write, so a write made without it would
        # leave the day gate failing on every act whose day is level with
        # its address and that it did not write: one survey writes, the
        # one the gate asks, as with the notes and the addresses
        print("--without-address-line is a report: the day pass asks a writ"
              " for its own first line alone only to measure what the"
              " address's line adds. Nothing written.", file=sys.stderr)
        return 2
    if args.without_wide_breaks and (args.places or args.revert
                                     or args.apply or args.write_ledger):
        # `etl.verify` asks the default survey, which reads an address after
        # an act break the scan hides since step 7's write, so a write made
        # without them would withdraw every `proposed` row read so and leave
        # the day gate failing on every one it did not write: one survey
        # writes, the one the gate asks, as with the address's line
        print("--without-wide-breaks is a report: the day pass reads no"
              " address after an act break the scan hides only to measure"
              " what the wide breaks add. Nothing written.", file=sys.stderr)
        return 2
    if args.without_heads and (args.places or args.revert or args.apply
                               or args.write_ledger):
        # `etl.verify` asks the default survey, which looks a row up without
        # a running head's words since step 2's write, so a write made
        # without them would withdraw every `proposed` row read so and leave
        # the day gate failing on each one it did not write: one survey
        # writes, the one the gate asks, as with the wide breaks
        print("--without-heads is a report: the day pass looks no row up"
              " without a running head's words only to measure what the"
              " heads add. Nothing written.", file=sys.stderr)
        return 2
    if args.heads and (not args.places or args.revert or args.apply
                       or args.write_ledger):
        # `etl.verify`'s place gate asks the default survey, and one survey
        # writes, the one the gate asks: a write made with the heads while
        # the default reads none would leave the gate unable to read any
        # head-stripped act it did not write, and the default cannot read
        # them first either, or the gate fails on the 87 it would move
        # (2026-12-07). So the default and the write land together, as the
        # notes' and the addresses' did. And the day pass reads the heads
        # by default since step 2, so without --places the flag asks
        # nothing.
        print("--heads is a report beside --places: the place gate asks the"
              " default survey, which reads no head yet, and the day pass"
              " reads the heads already. Nothing written.", file=sys.stderr)
        return 2
    if args.without_corrections and (not args.places or args.revert
                                     or args.apply or args.write_ledger):
        print("--without-corrections is a report beside --places: the place"
              " gate asks the default survey, which reads the editors'"
              " corrections, so a write without them would leave it red."
              " Nothing written.", file=sys.stderr)
        return 2
    if args.places:
        return _main_places(args)
    args.ledger = args.ledger or LEDGER
    if args.revert:
        conn = connect(args.db)
        try:
            asked = places_given_with_the_day(conn, args.place_ledger)
        except (RuntimeError, ValueError, OSError) as e:
            # a missing, foreign or unreadable ledger: no answer, no revert
            print(f"NO ANSWER: {e}", file=sys.stderr)
            return 2
        if any(asked.values()):
            # a place was given with the day: putting the day back alone
            # leaves an act at a place its page prints beside another day
            for path, placed in asked.items():
                if placed:
                    n = _plural(len(placed), "act carries", "acts carry")
                    print(f"REFUSED: {n} the place {path} gave with the day;"
                          f" run --places --ledger {path} --revert first."
                          f" First: {placed[0]}", file=sys.stderr)
            print("Nothing written.", file=sys.stderr)
            return 1
        for path, placed in asked.items():
            print(f"  asked {path}: " + (
                f"{_plural(len(placed), 'act carries', 'acts carry')} a place"
                " it gave" if placed is not None else "no ledger there"))
        n, skipped = revert(conn, args.ledger)
        print(f"put back {_plural(n, 'cell', 'cells')} from {args.ledger}")
        for s in skipped:
            print(f"  LEFT {s}")
        if n:
            print(COMPANIONS)
        return 0
    write = args.apply or args.write_ledger
    conn = connect(args.db, readonly=not write)
    got = survey_corpus(conn, args.cache, args.workers,
                        notes=not args.without_notes,
                        addresses=not args.without_addresses,
                        address_line=not args.without_address_line,
                        wide_breaks=not args.without_wide_breaks,
                        heads=not args.without_heads)
    if not judged(got):
        print(f"NOTHING JUDGED: no act was read on its page under"
              f" {args.cache}; is it the main checkout's"
              f" data/aalt/tess_cache? Nothing written.", file=sys.stderr)
        return 2
    try:
        cells, left = proposals(conn, got)
    except HeldUnreadable as e:
        print(f"NO ANSWER: {e}", file=sys.stderr)
        return 2
    report(got, cells, left)
    if not write:
        return 0
    n = apply(conn, cells, unread_of(got), args.ledger, write=args.apply)
    if args.write_ledger:
        print(f"saved the originals of {_plural(len(cells), 'cell', 'cells')}"
              f" to {args.ledger}; nothing written to the corpus")
        return 0
    print(f"wrote {_plural(n, 'cell', 'cells')}; every original is in"
          f" {args.ledger}")
    if n:
        print(COMPANIONS)
    return 0


def _main_places(args) -> int:
    """`--places`: the same four modes, on the place ledger."""
    path = args.ledger or PLACE_LEDGER
    if args.revert:
        conn = connect(args.db)
        n, skipped = revert_places(conn, path)
        print(f"put back {_plural(n, 'cell', 'cells')} from {path}")
        for s in skipped:
            print(f"  LEFT {s}")
        if n:
            print(PLACE_COMPANIONS)
        return 0
    write = args.apply or args.write_ledger
    conn = connect(args.db, readonly=not write)
    if not os.path.exists(LEDGER):
        print(f"NO DAY LEDGER at {LEDGER}: the place carried with the day is"
              " read only for acts the collapsed day's repair wrote. Nothing"
              " written.", file=sys.stderr)
        return 2
    got = survey_places(conn, args.cache, workers=args.workers, places=path,
                        corrections=not args.without_corrections,
                        heads=args.heads)
    if not places_read(got):
        why = (f"the day ledger holds no act as written ({len(got['not_held'])}"
               f" it settled are not), so no margin is settled"
               if not got["asked"] else
               f"no act the day ledger holds was read on its page under"
               f" {args.cache}; is it the main checkout's data/aalt/tess_cache?")
        print(f"NOTHING READ: {why}. Nothing written.", file=sys.stderr)
        return 2
    cells, left, same = place_proposals(conn, got)
    report_places(got, cells, left, same)
    if not write:
        return 0
    n = apply_places(conn, cells, got["unread"], path, write=args.apply)
    if args.write_ledger:
        print(f"saved the originals of {_plural(len(cells), 'cell', 'cells')}"
              f" to {path}; nothing written to the corpus")
        return 0
    print(f"wrote {_plural(n, 'cell', 'cells')}; every original is in {path}")
    if n:
        print(PLACE_COMPANIONS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
