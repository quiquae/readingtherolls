"""The printed Calendar's left margin, mistaken for a writ.

Every page of the printed Calendars carries a narrow left-hand column giving
the date and place of each entry on the page: "Westminster. Jan. 27," and
below it "Westminster. Jan. 28." When the page segmenter misses that column it
scoops the whole strip up as one entry:

    York, March 2, | York. March 4, York. March 5, York.

A real string in the corpus, 52 characters, and the FIRST result for `york` --
the likeliest search on this site -- because bm25 rewards term density and four
Yorks in fifty characters is the densest `york` in 584,660 entries.

It is short, so a length threshold never sees it. Three markers catch it, and
all three must fire, following etl.textclass's rule that one marker is a
suspicion and two are a finding:

  no_content_words   nothing survives tokenising but places, dates, running
                     heads and stopwords
  place_repeated     two or more place mentions: it is a COLUMN, several
                     entries' worth of margin, not one stray heading
  dates_repeated     two or more month-and-day pairs, which is what makes it a
                     DATE column rather than a list

Each marker was added because the pair before it was not enough, and the
CONTROLS below record every false positive that forced the change:

  * Token-matching the gazetteer ate "sheriff" (from Sheriff Hutton) and
    "like" (`locations` really does hold a row named Like), scoring
    "The like to the sheriff of Cornwall." as contentless. Places must now be
    CAPITALISED where used -- printed Calendars are typeset, so case is
    evidence. That evidence dies in an all-caps OCR line, so mostly-uppercase
    entries are never classified on this basis.
  * Capitalisation alone still ate "John Warrewyk ; Northampton." -- a real
    escheator appointment -- because English surnames ARE toponyms. Requiring
    dates separates them: an appointment carries no date, a margin column is
    made of them.

Months are matched fuzzily (Mareh, Aprii, Juno, Jaly, Dee, Tan are all in the
corpus) but only next to a day numeral, so a stray "Act" cannot pass as "Oct".

    python3 scripts/margin_columns.py            # measure, write review CSV
    python3 scripts/margin_columns.py --apply    # write entry_text_class
"""
from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DB = REPO / "data" / "rolls_public_demo.db"
REVIEW_CSV = REPO / "data" / "margin_columns_review.csv"

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december",
          "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sept", "sep",
          "oct", "nov", "dec"]

RUNNING = set("""calendar rolls roll close patent fine liberate charter memoranda
membrane membranes mem memb cont contd continued page pages part vol volume
henry edward richard john edw hen ric ioh rex regis anno regni""".split())

STOP = set("the to of and in for a at on by that it is be as with from an".split())

TOKEN = re.compile(r"[A-Za-z][A-Za-z']*|\d+")
WORD = re.compile(r"^[A-Za-z]")
ROMAN = re.compile(r"^[ivxlcdm]+$")


def _edit1(a: str, b: str) -> bool:
    """True if a is within one substitution/insertion/deletion of b."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long = (a, b) if la < lb else (b, a)
    for i in range(len(long)):
        if long[:i] + long[i + 1:] == short:
            return True
    return False


def month_like(tok: str) -> bool:
    """Month name, allowing one OCR error. Needs 3+ letters so 'a' is safe."""
    t = tok.lower().rstrip(".")
    if len(t) < 3:
        return False
    return any(_edit1(t, m) for m in MONTHS)


def load_gazetteer(conn: sqlite3.Connection) -> dict[str, list[list[str]]]:
    """Place names as token sequences, bucketed by first token, longest first."""
    names: set[str] = set()
    for sql in ("SELECT variant_name FROM location_variants",
                "SELECT canonical_name FROM locations",
                "SELECT display_name FROM locations"):
        for (v,) in conn.execute(sql):
            if v:
                names.add(v)
    buckets: dict[str, list[list[str]]] = {}
    for n in names:
        toks = [t.lower() for t in TOKEN.findall(n) if WORD.match(t)]
        if toks:
            buckets.setdefault(toks[0], []).append(toks)
    for k in buckets:
        buckets[k].sort(key=len, reverse=True)
    return buckets


def analyse(text: str, gaz) -> tuple[list[str], int, int, bool]:
    """Returns (leftover content words, place mentions, dates, case usable)."""
    raw = TOKEN.findall(text)
    low = [t.lower().strip("'") for t in raw]

    letters = [c for c in text if c.isalpha()]
    usable = not letters or sum(c.isupper() for c in letters) / len(letters) < 0.6

    # A date is a month-ish token with a 1-2 digit number within three tokens.
    is_month = [bool(WORD.match(t)) and month_like(t) for t in raw]
    dates = 0
    for i, m in enumerate(is_month):
        if not m:
            continue
        near = raw[max(0, i - 3):i + 4]
        if any(t.isdigit() and len(t) <= 2 for t in near):
            dates += 1

    content: list[str] = []
    places = 0
    i = 0
    while i < len(low):
        tok = raw[i]
        if not WORD.match(tok):          # bare numeral
            i += 1
            continue
        if is_month[i]:
            i += 1
            continue
        hit = None
        if tok[:1].isupper():            # places are capitalised
            for cand in gaz.get(low[i], ()):
                if low[i:i + len(cand)] == cand:
                    hit = cand
                    break
        if hit:
            places += 1
            i += len(hit)
            continue
        t = low[i]
        if not (t in STOP or t in RUNNING or ROMAN.match(t) or len(t) < 2):
            content.append(t)
        i += 1
    return content, places, dates, usable


def verdict(text: str, gaz) -> tuple[bool, str]:
    content, places, dates, usable = analyse(text, gaz)
    if not usable:
        return False, "all-caps: case proves nothing"
    marks = []
    if not content:
        marks.append("no_content_words")
    if places >= 2:
        marks.append("place_repeated")
    if dates >= 2:
        marks.append("dates_repeated")
    return len(marks) == 3, "+".join(marks) or "none"


# Every row here is a string that actually appears in the corpus. The JUNK ones
# are margin columns; the KEEP ones are entries an earlier version of this
# script wrongly flagged. A change that breaks any of them is a regression.
CONTROLS = [
    ("JUNK", "York, March 2, | York. March 4, York. March 5, York."),
    ("JUNK", "Westminster. Jan. 27, Westminster. Jan, 28. Westminster. 34 HENRY III."),
    ("JUNK", "Reading. Mareh 20. Reading. Aprii 21. Reading."),
    ("JUNK", "Windsor. June 25, Windsor. June 26, Windsor. June 27, Windsor."),
    ("JUNK", "Westminster. Juno 14. Westminster. Juno 16. Westminster."),
    ("JUNK", "Langley. June 17, Langley. June 16, Langley. CALENDAR OF CLOSE ROLLS."),
    ("KEEP", "The like to the sheriff of Cornwall."),
    ("KEEP", "The like to the following : The sheriff of York. The sheriff of Lincoln."),
    ("KEEP", "The like for John Bykeswell."),
    ("KEEP", "John Warrewyk ; Northampton."),
    ("KEEP", "Thomas Gyffard, Exeter and Dertemouth."),
    ("KEEP", "Mandate to the bailiffs of Nottingham to let the sheriff of the county"),
    ("KEEP", "Grant to the mayor and citizens of London, of murage for one year longer"),
    ("KEEP", "ISABELLA DE VALOYNES. Hecham maner' - Dorfingham maner' - Fakeham maner'"),
    ("KEEP", "The abbot of Forde. The abbot of Dore. The abbot of Vale Royal."),
    ("KEEP", "Lincolnshire."),
    ("KEEP", "Nottingham. By C."),
]


def run_controls(gaz) -> int:
    bad = 0
    print("--- controls ---")
    for want, text in CONTROLS:
        flagged, why = verdict(text, gaz)
        got = "JUNK" if flagged else "KEEP"
        ok = got == want
        bad += not ok
        print(f"  {'ok  ' if ok else 'FAIL'} want={want} got={got:<4} "
              f"{why:<46} {text[:54]!r}")
    print(f"--- {len(CONTROLS) - bad}/{len(CONTROLS)} controls pass ---\n")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--max-chars", type=int, default=1200)
    args = ap.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    gaz = load_gazetteer(conn)
    print(f"gazetteer: {sum(len(v) for v in gaz.values()):,} place names")

    if run_controls(gaz):
        print("CONTROLS FAILED -- not scanning, not applying.")
        return 1

    findings, scanned = [], 0
    q = ("SELECT id, slug, entry_text FROM entries"
         " WHERE entry_text IS NOT NULL AND length(entry_text) <= ?")
    for eid, slug, text in conn.execute(q, (args.max_chars,)):
        scanned += 1
        flagged, why = verdict(text, gaz)
        if flagged:
            findings.append((eid, slug, len(text), " ".join(text.split())[:200]))

    print(f"scanned {scanned:,} entries (<= {args.max_chars} chars)")
    print(f"margin columns (all three markers): {len(findings):,}")

    with REVIEW_CSV.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["entry_id", "slug", "chars", "text"])
        w.writerows(findings)
    print(f"wrote {REVIEW_CSV}\n")
    for eid, slug, n, flat in findings[:30]:
        print(f"{eid:>9} {n:>4}ch  {flat[:98]}")

    if args.apply:
        conn.close()
        w = sqlite3.connect(args.db)
        w.executemany(
            "INSERT OR REPLACE INTO entry_text_class"
            " (entry_id, text_class, markers, built_by) VALUES"
            " (?, 'paratext', 'margin_column+no_content_words+dates_repeated',"
            " 'scripts.margin_columns')", [(f[0],) for f in findings])
        w.commit()
        print(f"\napplied {len(findings):,} rows to entry_text_class")
        w.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
