"""Pages of the book that are not acts of the king.

A calendar volume is not all calendar. It opens with a title page and a
preface, and it closes with a general index and, in the Rolls Series volumes,
several pages of the publisher's own catalogue with prices. The OCR ingest
reads the volume by the page and cannot tell one from another, so some of that
came through as entries. One of them, `patent-edw1_ia_demo-01354`, is 196,949
characters long and is the whole general index of the volume followed by an
advertisement listing "Memorials of St. Edmund's Abbey. Edited by Thomas
Arnold, M.A., Fellow of the Royal University of Ireland". That is a bookseller
talking, and the site read it as thirteenth-century royal government.

Finding the rest of it does not need a list of phrases, which would only ever
catch the volumes somebody had already looked at. It needs the one thing an
index does on every page of every volume and a calendar entry almost never
does: cite pages. "Penkriz. See Penkridge." and "Penecestre, Stephen de,
constable of Dover castle, 7, 10, 12, 48, 50, 67" are the index's own
typography, and they are measurable.

Measured over all 536,214 entries, that texture is not a spectrum with an
awkward middle. It is two populations:

    citations per 100 words        entries
      none                         447,652
      under 2                        1,190
      2 and over                       266

and of the 266, nearly all are short entries whose "citations" are a printed
cross-reference to another calendar ("[Rotuli Parliamentorum, vol. ii., pp.
3-5]"), which is a scholarly apparatus the editors put there on purpose. Ask
for the texture AND enough length for the texture to mean anything, and the
population is 68 entries carrying 480,032 words.

One trap governs what may be done about them. Most are not wholly index: a
page of the calendar ends and the index begins on the same scanned image, so
the entry opens with a real act and then runs into the back matter. Deleting
one of those would delete a grant. So this reports WHERE the back matter
begins as well as that it is there, and separates the entries that are back
matter from the first word from the entries that merely end in it.

Nothing here deletes anything. It writes a proposal with its evidence.

    python3 -m etl.backmatter --db data/rolls.db
"""
from __future__ import annotations

import argparse
import collections
import os
import re
import sqlite3
import sys

from etl.db import connect as db_connect
from etl.io import log, upsert_decision_csv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "entries_not_entries.csv")
COLS = ["slug", "verdict", "words", "cites_per_100w", "see_refs",
        "back_matter_from_word", "opens_with", "turns_at",
        "status", "decided_by", "note"]

WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
# The thousands separator is a comma between digits with no space after it,
# and it is everywhere in this corpus: "1,000 marks", "12,000 l.". Counting it
# as a page citation made every recognisance look like an index.
MONEY = re.compile(r"\d,\d{3}")
# How an index cites: two bare numbers with a comma AND A SPACE between them
# ("316, 354"), or a span ("284-288").
CITE = re.compile(
    r"(?<![\d,])\b\d{1,3}\s*[,;]\s+\d{1,3}\b(?![\d,])"
    r"|(?<![\d,])\b\d{1,3}-\d{1,3}\b(?![\d,])")
SEE = re.compile(r"\bSee\s+[A-Z]")

# Below this the entry is too short for a rate to mean anything: one bracketed
# reference to the Rotuli Parliamentorum in a forty-word grant reads as 5
# citations per 100 words, and it is a citation the editors put there.
MIN_WORDS = 500
# Two per hundred words. The measured gap: 447,652 entries cite nothing at
# all, and an index page cannot go two sentences without citing.
MIN_CITES_PER_100 = 2.0
# An index cross-references; a calendar page does not. Both signals together,
# because either alone has a population of real entries under it.
MIN_SEE = 5


def texture(text: str) -> dict:
    """The three counts that separate a calendar page from an index page."""
    t = text or ""
    words = WORD.findall(t)
    n = len(words)
    cites = CITE.findall(MONEY.sub("    ", t))
    return {"words": n, "cites": len(cites),
            "rate": len(cites) / n * 100 if n else 0.0,
            "see": len(SEE.findall(t))}


def is_back_matter(tx: dict) -> bool:
    """Does this entry carry the printed apparatus of an index?"""
    return (tx["words"] >= MIN_WORDS and tx["rate"] >= MIN_CITES_PER_100
            and tx["see"] >= MIN_SEE)


# A window wide enough to hold several printed lines, stepped at a quarter of
# its width so the turn is located to within a line or two.
_WINDOW_CHARS = 800
_STEP_CHARS = 200
# Inside one window, this many citations is continuous citing rather than a
# calendar entry that happens to cite a statute once.
_WINDOW_CITES = 3
# Fewer words than this before the apparatus begins is not an act. These
# calendars set about twelve words to a printed line, so this is two lines:
# the tail of the previous page, carried onto the scan of this one.
NOT_AN_ACT = 30


def _turn(text: str) -> tuple:
    """Where the act stops and the apparatus starts.

    Returns (word offset, the words either side) so a curator can see the turn
    without opening the page. Found by taking the first window in which the
    citing becomes CONTINUOUS (a real entry may cite the Rotuli
    Parliamentorum once, and an index cites in every line) and then the first
    citation INSIDE that window, so the answer is the line where the apparatus
    begins and not the head of the window that found it.

    A caveat the reader should have: these are two-column pages, and a column
    reader that loses its place can interleave the columns, so on a bad scan
    the act and the index are shuffled rather than consecutive. That is why
    the row carries the words either side of the turn: they can be read."""
    clean = MONEY.sub("    ", text or "")
    for start in range(0, max(len(clean) - _WINDOW_CHARS, 0) + 1, _STEP_CHARS):
        window = clean[start:start + _WINDOW_CHARS]
        if len(CITE.findall(window)) < _WINDOW_CITES:
            continue
        first = CITE.search(window)
        at = start + (first.start() if first else 0)
        # back up to the start of the line the citation sits on: the index
        # entry begins with its headword, not with its page numbers
        head = clean.rfind(". ", max(at - 120, 0), at)
        at = head + 2 if head > 0 else at
        return (len(WORD.findall(clean[:at])),
                " ".join(clean[max(at - 90, 0):at + 90].split()))
    return None, ""


def survey(conn: sqlite3.Connection, progress_every: int = 0) -> list:
    """Every entry whose text carries an index's apparatus."""
    out = []
    n = 0
    for eid, slug, text in conn.execute(
            "SELECT id, slug, entry_text FROM entries"):
        n += 1
        if progress_every and n % progress_every == 0:
            log(f"  {n:,} entries read", False)
        if not text or len(text) < MIN_WORDS * 4:
            continue                      # cannot reach MIN_WORDS
        tx = texture(text)
        if not is_back_matter(tx):
            continue
        turn, around = _turn(text)
        # The distinction that decides what may be DONE about the row: an
        # entry that was never an act can go, an act that runs into the index
        # can only be cut back to where the index starts.
        whole = turn is not None and turn < NOT_AN_ACT
        out.append({
            "slug": slug,
            "verdict": "all-back-matter" if whole else "runs-into-back-matter",
            "words": tx["words"],
            "cites_per_100w": round(tx["rate"], 1),
            "see_refs": tx["see"],
            "back_matter_from_word": turn if turn is not None else "",
            "opens_with": " ".join((text or "").split())[:120],
            "turns_at": around[:160],
            "status": "proposed", "decided_by": "etl.backmatter", "note": ""})
    out.sort(key=lambda r: (r["verdict"], -r["words"]))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.backmatter", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/rolls.db")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    conn = db_connect(args.db, readonly=True)
    rows = survey(conn, progress_every=0 if args.quiet else 100000)
    conn.close()
    n = upsert_decision_csv(args.out, COLS, rows, "slug")
    tally = collections.Counter(r["verdict"] for r in rows)
    words = sum(r["words"] for r in rows)
    log(f"{len(rows)} entries carry an index's apparatus ({words:,} words): "
        + ", ".join(f"{k} {v}" for k, v in tally.most_common())
        + f"  (+{n} new -> {os.path.basename(args.out)})", args.quiet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
