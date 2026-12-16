"""The volumes HathiTrust holds and this corpus does not, and the one way in.

WHAT HAPPENED

Four source hunts, 7 to 9 August 2026 (docs/SOURCE_HUNT.md), wrote the Close
Rolls from 1393 to 1509 off as walled, with the Fine Rolls' volumes VIII, IX
and XX to XXII, the Charter Rolls after 1427 and the last three Patent Roll
volumes. HathiTrust held a scan of every one, rated public domain, and its
terms reserve whole-book download to members of its member institutions. The
fifth hunt, on 9 November 2026, asked who the owner is now: an Oxford
student, and the Bodleian Libraries joined HathiTrust in 2020, the first
member in the United Kingdom. The wall was a login, and the owner has it.

HathiTrust's Bibliographic API answers a script where its pages answer with a
Cloudflare challenge. Asked on 9 November 2026 about the 62 volumes this
corpus still lacks, it rated 59 of them open to a reader outside the United
States: 46 `pd`, and 13 `icus` (in copyright in the United States, open
everywhere else). Measured against the served corpus, read-only, the 59
close 452 absent years, each counted once: Close 135, Charter 90,
Inquisitions Miscellaneous 73, Fine 59, Papal 55, Patent 32, Liberate 6,
Inquisitions Post Mortem 2. The three shut are Liberate Rolls vol V and
Papal Letters vol XIV (`ic`), which leave 1261-1266 and 1485-1492 absent,
and Papal Letters vol VI (`pdus`), whose years the corpus already holds.

WHAT THIS DOES, AND WHAT IT LEAVES TO A PERSON

    python3 -m etl.aalt.hathitrust refresh --db <corpus>   # rights, years, checklist
    python3 -m etl.aalt.hathitrust checklist               # checklist from the CSV
    python3 -m etl.aalt.hathitrust intake [--from DIR]     # read downloaded PDFs

`refresh` asks the Bibliographic API how each wanted volume's copies are rated,
picks the copy a reader outside the United States can open, asks the corpus
(read-only) which absent years each volume would close, and rewrites
`data/aalt/hathitrust_wanted.csv` and `data/aalt/hathitrust_downloads.md`.

`intake` reads whole-book PDFs a member downloaded. It names a PDF's volume
only by a HathiTrust identifier in the PDF's own text or its filename, never
by a title; checks the years printed in it against the volume's printed
range; strips HathiTrust's coversheet and stamp lines, counting them; and
writes the text layer to `data/aalt/texts/<series>/hathi_<id>.txt` with a
manifest entry, beside the Archive's volumes and Iowa's. Nothing is ingested:
a volume on disk changes no edition until the owner says so.

The download is the member's. HathiTrust's terms forbid automated download,
so nothing here fetches a page image or a PDF.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import re
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

from etl.aalt.acquire import ROOT, TEXTS_DIR, load_manifest, save_manifest
from etl.aalt.gapfill import SERIES_DIRS, years_held
from etl.db import connect
from etl.io import atomic_write
from etl.net import curl_json

WANTED = ROOT / "data" / "aalt" / "hathitrust_wanted.csv"
CHECKLIST = ROOT / "data" / "aalt" / "hathitrust_downloads.md"
INCOMING = ROOT / "data" / "aalt" / "incoming_pdfs"
FIELDS = ["roll", "series_dir", "volume", "kind", "printed_first", "printed_last",
          "published", "htid", "copies", "rights", "open_outside_us",
          "years_closed", "closes", "status", "decided_by", "checked_on", "note"]
BIB = "https://catalog.hathitrust.org/api/volumes/brief/htid/{}.json"
VIEW = "https://babel.hathitrust.org/cgi/pt?id={}"
HANDLE = "https://hdl.handle.net/2027/{}"

# What a HathiTrust rights code lets a reader open, by where the reader is.
# `pd` is open everywhere, `pdus` only inside the United States, `icus` only
# outside it. Anything else (`ic`, `und`, `op`, ...) is search-only.
OPEN_TO = {"outside-us": {"pd", "icus"}, "us": {"pd", "pdus"}}
# A pd copy before an icus one: pd is the holder's word that the work is free
# everywhere, icus that it is free only where the reader happens to be.
_PREFER = {"pd": 0, "icus": 1, "pdus": 1}

# Lines HathiTrust adds to a PDF it builds: the coversheet's handle, rights
# statement and "Generated ..." line, and any per-page watermark text. They
# are not the book, and a reader that parsed them would read a stamp as an
# entry. Matched loosely on purpose: the exact wording could not be read off
# a real file when this was written, and a stamp that survives is counted.
_STAMP = re.compile(r"hdl\.handle\.net/2027|hathitrust\.org|babel\.hathitrust"
                    r"|\bGenerated (?:for|at|on)\b|Google-digitized"
                    r"|access_use|\bPublic Domain(?:,| in the United States)",
                    re.I)
_YEAR = re.compile(r"(?<!\d)(1[12345]\d\d)(?!\d)")
# A volume whose own printed years mostly fall outside the range it was
# downloaded for is the wrong book. Calendars print their year on every page
# head and in every date margin, so a right volume clears this easily; the
# other books in their series that share a title do not.
IN_RANGE_FLOOR = 0.5
MIN_YEARS = 40
# A coversheet carries a title, an author, an imprint and the stamp; a page
# of the book with a stamp on it carries far more words than that.
COVERSHEET_WORDS = 150


def load_wanted(path: Path = WANTED) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_wanted(rows: list[dict], path: Path = WANTED) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in FIELDS})
    atomic_write(str(path), buf.getvalue())


def is_open(rights: str, where: str = "outside-us") -> bool:
    return rights in OPEN_TO[where]


def choose_copy(rights: dict, copies: list[str], where: str = "outside-us") -> str:
    """The copy to download: the first open one, a pd copy before an icus one.
    Empty when no copy is open from `where`."""
    open_ = [c for c in copies if is_open(rights.get(c, ""), where)]
    return min(open_, key=lambda c: (_PREFER.get(rights[c], 9), copies.index(c))) if open_ else ""


def ask_rights(htids, fetch=None, pause: float = 1.0) -> dict:
    """htid -> HathiTrust rights code, from the Bibliographic API.

    One answer names every item of the record, so most copies are learned
    without being asked. An htid the API never names maps to "" (unknown),
    which no rule treats as open."""
    fetch = fetch or (lambda h: curl_json(BIB.format(h), retries=3))
    known: dict = {}
    for h in htids:
        if h in known:
            continue
        d = fetch(h) or {}
        for it in d.get("items", []):
            known.setdefault(it.get("htid", ""), it.get("rightsCode", ""))
        known.setdefault(h, "")
        if pause:
            time.sleep(pause)
    return known


def absent_years(held: set, first: int, last: int) -> list[int]:
    return [y for y in range(first, last + 1) if y not in held]


def spans(years: list[int]) -> str:
    """1393, 1396, 1397, 1398 -> '1393, 1396-1398'."""
    out, run = [], []
    for y in sorted(years):
        if run and y == run[-1] + 1:
            run.append(y)
            continue
        if run:
            out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
        run = [y]
    if run:
        out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
    return ", ".join(out)


def refresh(rows: list[dict], conn, fetch=None, today: str | None = None,
            where: str = "outside-us", pause: float = 1.0) -> list[dict]:
    """Fill each wanted row's rights, open copy and absent years closed."""
    # A refreshed row writes its copies as "htid=rights"; read the id back,
    # or a second run asks the API about "mdp.x=pd" and finds every volume shut.
    copies = {r["htid"]: [c.split("=")[0] for c in r["copies"].split(";") if c]
              or [r["htid"]] for r in rows}
    rights = ask_rights([c for cs in copies.values() for c in cs], fetch, pause)
    # An unanswered copy keeps the rating the last run read. On 9 November
    # 2026 one unanswered call turned CPR Henry VII vol I shut and dropped 5
    # years from the list. A copy never answered stays "?" and stops the write.
    for r in rows:
        for c in r["copies"].split(";"):
            htid, _, was = c.partition("=")
            if was not in ("", "?") and not rights.get(htid):
                rights[htid] = was
    held = {roll: years_held(conn, roll) for roll in {r["roll"] for r in rows}}
    today = today or date.today().isoformat()
    out = []
    for r in rows:
        cs = copies[r["htid"]]
        pick = choose_copy(rights, cs, where)
        r = dict(r, htid=pick or r["htid"], checked_on=today,
                 copies=";".join(f"{c}={rights.get(c) or '?'}" for c in cs))
        r["rights"] = rights.get(r["htid"], "")
        r["open_outside_us"] = "yes" if pick else "no"
        if r["kind"] == "index":
            closes = []        # an index volume dates no entry
        else:
            closes = absent_years(held[r["roll"]], int(r["printed_first"]),
                                  int(r["printed_last"]))
        r["years_closed"] = str(len(closes))
        r["closes"] = spans(closes)
        out.append(r)
    return out


def unanswered(rows: list[dict]) -> list[str]:
    """Copies with no rating from this run or the last."""
    return [c.split("=")[0] for r in rows for c in r["copies"].split(";") if c.endswith("=?")]


def unspan(s: str) -> set[int]:
    """'1393, 1396-1398' -> {1393, 1396, 1397, 1398}; the inverse of spans."""
    out = set()
    for part in (p.strip() for p in s.split(",")):
        if part:
            a, _, b = part.partition("-")
            out |= set(range(int(a), int(b or a) + 1))
    return out


def distinct_closed(rows: list[dict]) -> dict:
    """roll -> the absent years the open volumes close, each year once."""
    out: dict = {}
    for r in rows:
        if r["open_outside_us"] == "yes":
            out.setdefault(r["roll"], set()).update(unspan(r["closes"]))
    return out


def ranked(rows: list[dict]) -> list[dict]:
    """Open volumes first, most absent years closed first; ties in file order."""
    return sorted(rows, key=lambda r: (r["open_outside_us"] != "yes",
                                       -int(r["years_closed"] or 0)))


def checklist(rows: list[dict]) -> str:
    rows = ranked(rows)
    opened = [r for r in rows if r["open_outside_us"] == "yes"]
    shut = [r for r in rows if r["open_outside_us"] != "yes"]
    by_roll = distinct_closed(rows)
    years = sum(len(v) for v in by_roll.values())
    each = ", ".join(f"{k} {len(v)}" for k, v in
                     sorted(by_roll.items(), key=lambda kv: -len(kv[1])) if v)
    lines = [
        "# HathiTrust download checklist",
        "",
        f"{len(opened)} volumes this corpus lacks, open to a HathiTrust member outside",
        f"the United States. Together they close {years} absent years, each counted",
        f"once ({each}). Generated by `python3 -m etl.aalt.hathitrust checklist`",
        "from `data/aalt/hathitrust_wanted.csv`.",
        "",
        "1. Open the first link and log in: **Log in**, choose **University of Oxford**.",
        "2. On each volume: **Download**, **Whole item**, **PDF**.",
        "3. Move the PDFs into `data/aalt/incoming_pdfs/`.",
        "4. Run `python3 -m etl.aalt.hathitrust intake`.",
        "",
        "HathiTrust's terms forbid automated download, so each one is a click.",
        "",
        "| # | Volume | Years | Closes | Rights | Link |",
        "|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(opened, 1):
        n = int(r["years_closed"] or 0)
        closes = "index volume" if r["kind"] == "index" else (f"{n}" if n else "0")
        lines.append(f"| {i} | {r['volume']} | {r['printed_first']}-{r['printed_last']}"
                     f" | {closes} | {r['rights']} | [{r['htid']}]({VIEW.format(r['htid'])}) |")
    if shut:
        lines += ["", "Not open from outside the United States:", ""]
        for r in shut:
            lines.append(f"- {r['volume']} ({r['printed_first']}-{r['printed_last']}):"
                         f" {r['copies']}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- intake

def pdf_pages(path: Path) -> list[str]:
    """The PDF's text layer, one string per page (pdftotext's form feeds)."""
    po = subprocess.run(["pdftotext", "-layout", "-q", str(path), "-"],
                        capture_output=True)
    if po.returncode != 0:
        return []
    text = po.stdout.decode("utf-8", "replace")
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()          # pdftotext ends the last page with a form feed
    return pages


def _flat(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def identify(pages: list[str], filename: str, rows: list[dict]) -> tuple[dict | None, str]:
    """Which wanted volume this PDF is, by an identifier it carries itself.

    The text of its first pages is asked first, then its filename. A PDF
    naming two different wanted volumes is refused, not resolved."""
    head = "\n".join(pages[:3])
    by_copy = {}
    for r in rows:
        for c in r["copies"].split(";"):
            c = c.split("=")[0]
            if c:
                by_copy[c] = r
    in_text = {c for c in by_copy if c in head}
    in_name = {c for c in by_copy if _flat(c) and _flat(c) in _flat(filename)}
    named = in_text or in_name
    vols = {by_copy[c]["volume"] for c in named}
    if len(vols) > 1:
        return None, "names more than one wanted volume: " + ", ".join(sorted(named))
    if not named:
        return None, "carries no identifier from the wanted list"
    c = sorted(named)[0]
    return by_copy[c], f"{c} in its {'text' if in_text else 'filename'}"


def strip_stamps(pages: list[str]) -> tuple[list[str], int, bool]:
    """Drop the coversheet and every stamp line. -> (pages, lines dropped, coversheet dropped)."""
    dropped, cover = 0, False
    out = []
    for i, p in enumerate(pages):
        keep = []
        for line in p.splitlines():
            if _STAMP.search(line):
                dropped += 1
            else:
                keep.append(line)
        body = "\n".join(keep)
        if (i == 0 and _STAMP.search(p) and re.search(r"hathitrust", p, re.I)
                and len(body.split()) < COVERSHEET_WORDS):
            cover = True
            continue
        out.append(body)
    return out, dropped, cover


def years_in_range(pages: list[str], first: int, last: int) -> tuple[float, int]:
    ys = [int(y) for p in pages for y in _YEAR.findall(p) if 1190 <= int(y) <= 1530]
    if not ys:
        return 0.0, 0
    inside = sum(1 for y in ys if first - 1 <= y <= last + 1)
    return inside / len(ys), len(ys)


def safe_name(htid: str) -> str:
    return re.sub(r"[^A-Za-z0-9.]+", "_", htid)


def intake_one(pdf: Path, rows: list[dict], force: bool = False,
               texts: Path = TEXTS_DIR) -> tuple[str, str]:
    """-> (verdict, message). Verdicts: ok, skip, refused."""
    pages = pdf_pages(pdf)
    if not pages:
        return "refused", "pdftotext read no pages"
    row, how = identify(pages, pdf.name, rows)
    if row is None:
        return "refused", how
    if row["series_dir"] not in SERIES_DIRS:
        return "refused", f"{row['series_dir']} is a directory gapfill never opens"
    body, dropped, cover = strip_stamps(pages)
    with_text = [p for p in body if p.strip()]
    if not with_text:
        return "refused", (f"{len(pages)} pages and no text layer: OCR it with"
                           f" python3 -m etl.aalt.ocr_pdf {pdf}")
    first, last = int(row["printed_first"]), int(row["printed_last"])
    share, n = years_in_range(body, first, last)
    if row["kind"] == "calendar" and not force and (n < MIN_YEARS or share < IN_RANGE_FLOOR):
        return "refused", (f"{n} printed years, {share:.0%} inside {first}-{last}:"
                           " not this volume, or not readable (--force to keep it)")
    text = "\f".join(body)
    data = text.encode("utf-8")
    sha = hashlib.sha256(data).hexdigest()
    htid = how.split(" ")[0]
    series_dir = texts / row["series_dir"]
    dest = series_dir / f"hathi_{safe_name(htid)}.txt"
    existed = series_dir.exists()
    series_dir.mkdir(parents=True, exist_ok=True)
    if not existed:
        save_manifest(series_dir, {})   # see acquire: an absent manifest is refused
    manifest = load_manifest(series_dir)
    if manifest.get(dest.name, {}).get("sha256") == sha and dest.exists():
        return "skip", f"{row['volume']}: already in {dest}"
    dest.write_text(text, encoding="utf-8")
    manifest[dest.name] = {
        "url": VIEW.format(htid), "source_page": HANDLE.format(htid),
        "sha256": sha, "bytes": len(data),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "series": row["volume"], "years_label": f"{first}-{last}",
        "pages_in_pdf": len(pages), "pages_read": len(with_text),
        "coversheet_dropped": cover, "stamp_lines_dropped": dropped,
        "years_seen": n, "years_in_range": round(share, 3),
        "identified_by": how, "rights": next(
            (c.split("=")[1] for c in row["copies"].split(";")
             if c.split("=")[0] == htid and "=" in c), row.get("rights", "")),
        "pdf": pdf.name,
        "terms": ("Downloaded by a HathiTrust member through HathiTrust's own"
                  " interface; whole-book download is a member service."),
    }
    save_manifest(series_dir, manifest)
    return "ok", (f"{row['volume']}: {len(with_text)} of {len(pages)} pages,"
                  f" {n} years ({share:.0%} in {first}-{last}),"
                  f" {dropped} stamp lines dropped{', coversheet dropped' if cover else ''}"
                  f" -> {dest}; ingest as {row['roll']}/ia_{dest.stem}")


def intake(src: Path, rows: list[dict], force: bool = False,
           texts: Path = TEXTS_DIR) -> int:
    pdfs = sorted(p for p in src.glob("*") if p.suffix.lower() == ".pdf")
    print(f"{len(pdfs)} PDF(s) in {src}")
    tally = {"ok": 0, "skip": 0, "refused": 0}
    for p in pdfs:
        verdict, msg = intake_one(p, rows, force, texts)
        tally[verdict] += 1
        print(f"[{verdict}] {p.name}: {msg}", flush=True)
    print(f"read {tally['ok']}, already in {tally['skip']}, refused {tally['refused']}"
          f" of {len(pdfs)}")
    if tally["ok"]:
        print("next, per volume: etl.aalt.reader --jsonl-dir; etl.aalt.ingest with the"
              " volume code above; etl.migrate_multisource <db> --widen-sources (once);"
              " etl.provenance <db>, which credits HathiTrust from the manifest")
    return 1 if tally["refused"] else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.hathitrust", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    rf = sub.add_parser("refresh", help="ask HathiTrust and the corpus; rewrite the CSV")
    rf.add_argument("--db", required=True, help="corpus to read (opened read-only)")
    rf.add_argument("--where", choices=sorted(OPEN_TO), default="outside-us")
    sub.add_parser("checklist", help="write the checklist from the CSV")
    it = sub.add_parser("intake", help="read member-downloaded PDFs")
    it.add_argument("--from", dest="src", default=str(INCOMING))
    it.add_argument("--force", action="store_true",
                    help="keep a volume whose printed years do not match its range")
    args = ap.parse_args(argv)
    rows = load_wanted()
    if args.cmd == "refresh":
        conn = connect(args.db, readonly=True)
        rows = refresh(rows, conn, where=args.where)
        unknown = unanswered(rows)
        if unknown:
            print(f"{len(unknown)} copies the API never rated, so nothing was written:"
                  f" {', '.join(unknown)}. Run it again.")
            return 1
        write_wanted(rows)
    if args.cmd in ("refresh", "checklist"):
        atomic_write(str(CHECKLIST), checklist(rows))
        opened = sum(r["open_outside_us"] == "yes" for r in rows)
        print(f"{len(rows)} wanted, {opened} open; wrote {WANTED.name} and {CHECKLIST.name}")
        return 0
    return intake(Path(args.src), rows, args.force)


if __name__ == "__main__":
    sys.exit(main())
