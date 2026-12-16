"""Give a volume the years the printed book actually covers.

Six of the fifteen Iowa volumes advertise a span their book does not have, and
one is out by seventeen years:

    r2v6   the site says   Patent Rolls, Richard II (1379 to 1399)
           the book is     Calendar of the Patent Rolls, Richard II, vol. VI,
                           A.D. 1396-1399

That title is the h1, the browser tab, the Open Graph card, the JSON-LD
`temporalCoverage`, the /browse list, and the citation a reader copies. It is
also, by `web/routes/dimensions.py`, THE AUTHORITY: where a volume's stated
years disagree with the years its entries were read to carry, the page shows
the disagreement and believes the title. That is the right rule and it is why
a wrong title is worth correcting rather than annotating -- it is currently
being trusted over the data.

WHERE THE RIGHT ANSWER COMES FROM, and why it is better than what is there.
`etl.aalt.discover.wayback_discover` reads each volume's span out of the page
PDFs' own metadata ("Edward III, vol. 10, p. 6" / "1354-1358") and wrote it to
`data/aalt/wayback_candidates.csv`. A span read off the book beats a span
aggregated from machine-read entry dates, which is what these titles appear to
hold: r2v6's entries date from 1378 to 1399 because some of their years were
misread, and the title took the outer bounds of the noise. All six corrections
here also match the spans the Public Record Office printed on the title pages,
which is the corroboration that matters.

MACHINE PROPOSES, HUMAN DISPOSES. Every correction is written to
`data/printed_span_decisions.csv` before it is applied, with what the title
said, what the book says, and `status=proposed`. A curator who sets `rejected`
keeps their title for ever: `etl.io.upsert_decision_csv` never overwrites a
human, and this pass skips any row a human has ruled on. Only the year pair
inside the title is touched; the wording around it is the editor's.

    python3 -m etl.printed_spans data/rolls_public_demo.db --dry-run
    python3 -m etl.printed_spans data/rolls_public_demo.db
"""
from __future__ import annotations

import csv
import os
import re
import sys

from .cli import db_from_argv
from .db import connect, stamp_corpus
from .io import REJECTED, upsert_decision_csv, status_of

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANDIDATES = os.path.join(ROOT, "data", "aalt", "wayback_candidates.csv")
DECISIONS = os.path.join(ROOT, "data", "printed_span_decisions.csv")
PROPOSER = "etl.printed_spans"
FIELDS = ["volume_code", "printed_first", "printed_last", "title_was",
          "title_now", "status", "decided_by", "proposed_by", "note"]
KEY = ("volume_code",)

YEAR = re.compile(r"\b(1[0-5]\d\d)\b")
USAGE = """usage: python3 -m etl.printed_spans [db] [--dry-run]

Corrects a volume title whose years are not the years its printed book covers,
using the spans etl.aalt.discover read off the page PDFs' own metadata.

  db         corpus to correct (default data/rolls_current.db)
  --dry-run  report what would change, write nothing
"""


def printed_spans() -> dict:
    """{volume dir: (first, last)} for every volume that states its own."""
    if not os.path.exists(CANDIDATES):
        return {}
    out = {}
    with open(CANDIDATES, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            a, b = (r.get("year_first") or ""), (r.get("year_last") or "")
            if a.isdigit() and b.isdigit() and int(a) <= int(b):
                out[(r.get("volume") or "").strip().lower()] = (int(a), int(b))
    return out


def ruled_on() -> dict:
    """{volume_code: status} for rows a human has already disposed of."""
    if not os.path.exists(DECISIONS):
        return {}
    with open(DECISIONS, newline="", encoding="utf-8-sig") as fh:
        return {(r.get("volume_code") or "").strip(): status_of(r)
                for r in csv.DictReader(fh)
                if (r.get("decided_by") or "").strip()
                and (r.get("decided_by") or "").strip() != PROPOSER}


def retitle(title: str, first: int, last: int) -> str:
    """The same title with its year pair corrected, and nothing else touched.

    A title carries its years in one place -- "Patent Rolls, Richard II (1379
    to 1399)" -- so the first year found becomes `first` and the last becomes
    `last`. A title with one year or none is returned unchanged rather than
    guessed at."""
    years = YEAR.findall(title or "")
    if len(years) < 2:
        return title
    spans = list(YEAR.finditer(title))
    lo, hi = spans[0], spans[-1]
    return (title[:lo.start()] + str(first) + title[lo.end():hi.start()]
            + str(last) + title[hi.end():])


def title_years(title: str | None) -> tuple[int, int] | None:
    """(first, last) of the years a title states, read as `retitle` writes
    them: the first year found and the last. A title with one year or none
    states no span, and says so with None rather than a guess. Measured on
    2026-11-10: all 183 served titles state two years, and this reading
    agrees with `scripts/dates_fit_their_volume.py`'s on all 183."""
    years = YEAR.findall(title or "")
    if len(years) < 2:
        return None
    return int(years[0]), int(years[-1])


def spans_by_volume_code(codes, spans: dict | None = None) -> dict:
    """{volume_code: (first, last)} for every volume whose BOOK states its years.

    The map from a volume code to a key in the candidates file lives here and
    nowhere else, because two callers now need the same answer and they must
    not be able to hold different opinions about which volumes have evidence
    outside their own entries.

    `scripts/dates_fit_their_volume.py` is the second caller, and it is why
    this exists. It used to read the year pair out of the stored TITLE, which
    for 168 of the corpus's 183 volumes is MIN/MAX over that volume's own
    non-uncertain entries (`etl.aalt.ingest._apply_title_rule`) -- so it was
    comparing a volume against itself and reporting the result as a fit to the
    printed book. Measured on the corpus of 2026-09-29: **15 volumes have a
    span here and 168 have none**, and the 15 are the count that matters,
    not the 7 this pass has ever CORRECTED: the other 8 titles were already
    right, and a volume the book agrees with is still a volume the book
    speaks for.
    """
    if spans is None:
        spans = printed_spans()
    out = {}
    for code in codes:
        want = spans.get((code or "").rsplit("iowa_", 1)[-1].strip().lower())
        if want:
            out[code] = want
    return out


def disagreements(conn, spans: dict) -> list:
    """One row per volume whose title does not state its book's years."""
    out = []
    titles = {code: title for code, title in conn.execute(
        "SELECT volume_code, title FROM volumes"
        " WHERE title IS NOT NULL ORDER BY volume_code")}
    for code, want in spans_by_volume_code(titles, spans).items():
        title = titles[code]
        years = [int(y) for y in YEAR.findall(title)]
        if len(years) < 2:
            continue
        if (min(years), max(years)) == want:
            continue
        fixed = retitle(title, want[0], want[1])
        if fixed == title:
            continue
        out.append({"volume_code": code, "printed_first": str(want[0]),
                    "printed_last": str(want[1]), "title_was": title,
                    "title_now": fixed, "status": "proposed",
                    "decided_by": PROPOSER, "proposed_by": PROPOSER,
                    "note": "span read off the page PDFs' own metadata"
                            " (etl.aalt.discover)"})
    return out


def correct(db: str, dry_run: bool = False, quiet: bool = False) -> dict:
    spans = printed_spans()
    done = {"changed": 0, "skipped": 0, "vetoed": 0, "notes": []}
    if not spans:
        done["notes"].append(
            f"no printed spans in {CANDIDATES}"
            " -- run: python3 -m etl.aalt.discover --wayback")
        return done
    conn = connect(db, timeout_ms=120000)
    try:
        rows = disagreements(conn, spans)
        if not rows:
            if not quiet:
                print("every volume with a known printed span states it")
            return done
        if not dry_run:
            added = upsert_decision_csv(DECISIONS, FIELDS, rows, KEY)
            done["notes"].append(f"{added} proposal(s) recorded in {DECISIONS}")
        verdicts = ruled_on()
        for r in rows:
            v = verdicts.get(r["volume_code"], "")
            if v == REJECTED:
                done["vetoed"] += 1
                if not quiet:
                    print(f"  {r['volume_code']}: a curator kept their title")
                continue
            if not dry_run:
                conn.execute("UPDATE volumes SET title = ? WHERE volume_code = ?",
                             (r["title_now"], r["volume_code"]))
            done["changed"] += 1
            if not quiet:
                print(f"  {r['volume_code']}")
                print(f"      was  {r['title_was']}")
                print(f"      now  {r['title_now']}")
        if not dry_run and done["changed"]:
            conn.commit()
            done["stamp"] = stamp_corpus(conn)["build_date"]
    finally:
        conn.close()
    return done


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    db = db_from_argv(argv, usage=USAGE)
    dry = "--dry-run" in argv
    print(f"{'(dry run) ' if dry else ''}printed spans in {db}\n")
    done = correct(db, dry_run=dry)
    print(f"\n  {done['changed']:>3} title(s) corrected")
    if done["vetoed"]:
        print(f"  {done['vetoed']:>3} left as a curator ruled")
    for n in done["notes"]:
        print(f"    note: {n}")
    if done.get("stamp"):
        print(f"  corpus restamped {done['stamp']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
