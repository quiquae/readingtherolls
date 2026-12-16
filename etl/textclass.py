"""What kind of page is this, actually?

Search for `Sackville` and the first twelve results are not records. They are
the publisher's back-of-book advertisements — *"Edited by Sir F. Palgrave …
1 Vol. royal 8vo. (1835). 18s."* — a Historical Manuscripts Commission notice,
and a page of library-bookplate OCR garbage. They rank first because BM25
rewards long dense lists of proper nouns, which is exactly what a bookseller's
catalogue is. They also carry dates inherited from the surrounding roll, so
they look like real entries.

So every entry gets a class:

* `record`   — an act of the chancery. The default, and what search returns.
* `paratext` — the book about the book: title pages, prefaces, contents,
  corrigenda, the publisher's advertisements, library bookplates.
* `damaged`  — text too broken to read as anything.

Non-record entries are excluded from search, counts and facets. They are not
deleted and they keep their URLs, because a page that exists in the printed
volume is part of the record of that volume; they simply stop pretending to be
writs.

The classifier is deliberately conservative: two independent markers before
anything is reclassified, and the markers it matched are stored on the row, so
a reader (or a curator) can see exactly why. Entries carrying only ONE marker
go to a review CSV and stay `record` — under-claiming beats over-claiming.

    python3 -m etl.textclass data/rolls_current.db [--dry-run]
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

from .db import connect
from .cli import db_from_argv

REVIEW_CSV = Path("data/textclass_review.csv")

SCHEMA = """
CREATE TABLE IF NOT EXISTS entry_text_class (
  entry_id   INTEGER PRIMARY KEY REFERENCES entries(id),
  text_class TEXT NOT NULL CHECK (text_class IN ('record','paratext','damaged')),
  markers    TEXT NOT NULL,
  built_by   TEXT NOT NULL DEFAULT 'etl.textclass'
);
CREATE INDEX IF NOT EXISTS idx_entry_text_class_class ON entry_text_class(text_class);
"""

# Each pattern names something no medieval enrolment contains. OCR reads "1s."
# as "ls." and "8vo." as "8v0." often enough that the patterns allow for it.
PARATEXT_MARKERS: dict[str, re.Pattern] = {
    # "Price One Pound Ten Shillings Net", "Price ls. 10d.", "18s."
    "price": re.compile(
        r"Price\s+(?:[l1I\d]+\s*[sd]\.|One\s+Pound|\d+s\.)|\b\d+s\.\s*\d*d\.\s*$",
        re.I | re.M),
    # Command papers: [C.3777], [Cd. 1892], Cmd.
    "command_paper": re.compile(r"\[\s*(?:C|Cd|Cmd)\.?\s?\d{3,5}", re.I),
    # Book formats a chancery clerk never wrote
    "format": re.compile(r"\b(?:8vo|8v0|4to|fcap|royal\s+8vo|demy\s+8vo)\b", re.I),
    # The apparatus of a printed book
    "book_apparatus": re.compile(
        r"MANUSCRIPTS OF THE|Out of print|CONTENTS\.?\s+Page|Corrigenda|"
        r"HIS MAJESTY'?S STATIONERY|H\.?\s?M\.? STATIONERY|"
        r"PREFACE|TABLE OF CONTENTS|INDEX OF PERSONS|Printed (?:by|for) ",
        re.I),
    # HMSO print-run imprint: "Wt. 45388. 375. 4/22."
    "imprint": re.compile(r"\bWt\.\s?\d{3,6}\b|\b\d{2,3}/\d{2}\.\s*$", re.M),
    # THE SCANNER'S OWN NOTICE, which is not the book either. The largest
    # subject page on the site, /tag/admin with 83,740 entries, opened on
    # "VH ULL VM 00110210 TERTII LUE LE NU 00110210 Digitized with financial
    # assistance from HT | An Initiative by FOUNDATION a HDFC WITH YOU..." --
    # the first page of a scan, carrying the digitisation programme's credit.
    #
    # It was already ONE marker short. All four such entries in the corpus hit
    # `book_apparatus` and nothing else, and `classify` needs two, so every one
    # of them was filed as a record. The page ordering that exists to put
    # non-records last (`notrec` in entries_by_tag) therefore had nothing to
    # act on.
    "digitisation": re.compile(
        r"Digiti[sz]ed (?:with financial assistance|by the Internet Archive)|"
        r"An Initiative by .{0,40}WITH YOU", re.I),
    # Bookseller / commission boilerplate
    "commission": re.compile(
        r"Historical Manuscripts Commission|Stopford Sackville|"
        r"re-issued,\s*\d{4}|Edited by [A-Z]|In the Press\b|"
        r"\bM\.A\.\s*1[89]\d{2}", re.I),
}

# A column of the printed General Index reads "Penbrok, Pembrok, David de,
# 316, 354. Roger de, 353." — a run of page references. One such run happens
# in a real entry; a dozen means the page IS an index.
_INDEX_RUN = re.compile(r"\b\d{1,4},\s*\d{1,4}\.")
_INDEX_MIN_RUNS = 6

# A run of these says the OCR failed, not that the scribe wrote something odd.
_GARBAGE = re.compile(r"[^\w\s.,;:'\"()\[\]/&-]")

# A charter's dating line or membrane heading cut off as an entry of its own
# ("Lanercost. 44 MEMBRANE 17.", "Westminster. 23 1383."): one to three
# capitalised words, then only numbers and the heading. 1,418 in the corpus,
# 1,215 in the Charter Rolls; 860 were already too short, and the rest share a
# place with every citation of their charter.
_DATING_LINE = re.compile(
    r"^\W*(?:[A-Z][\w'’]*\.?\s+){1,3}(?=[\dM])[\d\s.,—–-]*"
    r"(?:(?:MEMBRANE|Membrane)\s*\d{1,3}[\s.,—–-]*(?:cont\.?)?)?[\d\s.,—–-]*$")


def _garbage_ratio(text: str) -> float:
    if not text:
        return 1.0
    return len(_GARBAGE.findall(text)) / max(len(text), 1)


def classify(text: str, min_markers: int = 2) -> tuple[str, str]:
    """Return (text_class, markers). `markers` records why, always."""
    t = text or ""
    if len(t.strip()) < 20:
        return ("damaged", "too-short")
    ratio = _garbage_ratio(t)
    if ratio > 0.12:
        return ("damaged", f"garbage-ratio:{ratio:.2f}")
    if _DATING_LINE.match(" ".join(t.split())):
        return ("damaged", "dating-line")

    hits = sorted(name for name, rx in PARATEXT_MARKERS.items() if rx.search(t))
    if len(_INDEX_RUN.findall(t)) >= _INDEX_MIN_RUNS:
        hits.append("index_column")
    if len(hits) >= min_markers:
        return ("paratext", "+".join(hits))
    return ("record", "+".join(hits))


def run(db_path: str, dry_run: bool = False) -> dict[str, int]:
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA)
        rows: list[tuple] = []
        review: list[tuple] = []
        counts = {"record": 0, "paratext": 0, "damaged": 0, "review": 0}

        cur = conn.execute("SELECT id, entry_text FROM entries")
        while True:
            batch = cur.fetchmany(20_000)
            if not batch:
                break
            for r in batch:
                cls, markers = classify(r["entry_text"])
                counts[cls] += 1
                if cls != "record":
                    rows.append((r["id"], cls, markers))
                elif markers:
                    counts["review"] += 1
                    review.append((r["id"], markers))

        if not dry_run:
            conn.execute("DELETE FROM entry_text_class")
            conn.executemany(
                "INSERT INTO entry_text_class (entry_id, text_class, markers)"
                " VALUES (?,?,?)", rows)
            conn.commit()
            REVIEW_CSV.parent.mkdir(parents=True, exist_ok=True)
            with open(REVIEW_CSV, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["entry_id", "single_marker",
                            "note: one marker only, left classed as a record"])
                w.writerows(review)
        return counts
    finally:
        conn.close()


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    db = db_from_argv(argv, "", default="data/rolls_current.db")
    c = run(db, dry_run=dry)
    total = c["record"] + c["paratext"] + c["damaged"]
    print(f"{total:,} entries: {c['record']:,} records, "
          f"{c['paratext']:,} paratext, {c['damaged']:,} damaged"
          f"{' [dry run]' if dry else ''}")
    print(f"{c['review']:,} carry a single marker and stay records "
          f"-> {REVIEW_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
