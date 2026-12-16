#!/usr/bin/env python3
"""What the Internet Archive holds that this corpus does not, and what it
holds a better scan of.

TWO QUESTIONS, ONE MEASUREMENT. Both were asked on 21 September 2026:
"more docs to OCR?" and "can we finish OCR?", and the answer to each is a
list of Internet Archive identifiers.

    COVERAGE. Measured per reign against the corpus:

        Edward III      50 years   188,834 entries   3,777 a year
        Henry IV-VII   110 years    65,875 entries     599 a year
        Richard III     2 years           0 entries
        Edward V        8 months          0 entries

    The printed Calendars cover all of it, so the volumes exist. The
    question is which are on the Archive and not ingested.

    SCAN QUALITY. scripts/ocr_failure_kinds.py says 16,231 suspect entries
    -- 36% of all of them -- are in twelve volumes whose words are legible
    and coming out wrong. Re-reading those with the same engine improved 1
    weak leaf of 224 on the night of the 21st, so the lever is not a better
    READ, it is a better SCAN: the worst are `bsb` (Bayerische
    Staatsbibliothek), `india.history.resource` and Google's `*goog`, and
    the Archive has since scanned many of the same books itself at 360 ppi.

WHY IT MATCHES ON CONTENT AND NOT ON IDENTIFIER. The same printed volume
sits on the Archive under several identifiers, one per scanning project, and
an identifier says nothing about which book it is: `calendarofpatent0000rich`
is Richard the SECOND, 1377-1381, already ingested twice over under other
names. So each candidate is identified by what its pages say -- the series,
the reign, and the year span printed in its running heads -- and compared
with the corpus's own volumes on those three things. That is what separates

    a volume the corpus does not have          -> new material
    the same volume under a different scan     -> a better read of what we have

and reporting one as the other is the whole risk here.

    python3 scripts/ia_volumes.py --db data/rolls_public_demo.db --gaps
    python3 scripts/ia_volumes.py --db data/rolls_public_demo.db --rescan
    python3 scripts/ia_volumes.py --db data/rolls_public_demo.db --gaps --csv out.csv

Text is fetched with an HTTP Range request for the first 120 KB -- enough
for the title page and a dozen running heads -- and cached under
data/aalt/ia_cache/, so a second run costs nothing. curl, because Python's
SSL fails against the Archive on this machine (memory: ref-rolls-project).
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl import net, urls                                         # noqa: E402
from etl.db import connect                                        # noqa: E402
from etl.urls import ia_details, ia_download                      # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data", "aalt", "ia_cache")
HEAD_BYTES = 120_000
POLITE_SECONDS = 0.6

# series code -> the title the Archive catalogues it under
SERIES = {
    "patent":   "calendar of the patent rolls",
    "close":    "calendar of the close rolls",
    "fine":     "calendar of the fine rolls",
    "charter":  "calendar of the charter rolls",
    "liberate": "calendar of the liberate rolls",
    "papal":    "calendar of entries in the papal registers",
    "ipm":      "calendar of inquisitions post mortem",
    "inq-misc": "calendar of inquisitions miscellaneous",
}

REIGNS = {"JOHN": "john", "HENRY III": "hen3", "EDWARD I": "edw1",
          "EDWARD II": "edw2", "EDWARD III": "edw3", "RICHARD II": "ric2",
          "HENRY IV": "hen4", "HENRY V": "hen5", "HENRY VI": "hen6",
          "EDWARD IV": "edw4", "EDWARD V": "edw5", "RICHARD III": "ric3",
          "HENRY VII": "hen7"}

# A running head reads "12 EDWARD III.—Parr I." -- a regnal year, the king,
# and sometimes a part. The regnal year is what makes it a head rather than
# a mention of a king in an entry, which is why it is required.
HEAD = re.compile(r"\b\d{1,2}\s+(JOHN|HENRY|EDWARD|RICHARD)\s*"
                  r"(I{1,3}|IV|VI{1,2}|V|VII)?\b", re.I)
SPAN = re.compile(r"A\.?\s?D\.?\s*(1[0-5]\d\d)\s*[^\d]{1,3}\s*(1[0-5]\d\d)")


def _curl(url: str, out: str, head_only: bool = False) -> bool:
    """Download to `out`; True when something lands. `head_only` takes the
    first HEAD_BYTES, which is how a 40 MB djvu.txt is sniffed for language.

    NOW --fail, which the curl written here was not: a 404 used to be saved
    as the Archive's error page and cached, so every later run read the error
    page as the book. That is the exact fault etl.net.curl_to_file was
    written to make impossible, nine volumes ago."""
    return net.curl_to_file(url, out, timeout=120, min_bytes=1,
                            range_bytes=HEAD_BYTES if head_only else None)


def ia_search(title: str, rows: int = 250) -> list[dict]:
    q = urllib.parse.quote(f'title:("{title}") AND mediatype:texts')
    url = (f"https://archive.org/advancedsearch.php?q={q}"
           f"&fl%5B%5D=identifier&fl%5B%5D=title&fl%5B%5D=year"
           f"&rows={rows}&output=json")
    dst = os.path.join(CACHE, "search_" + re.sub(r"\W+", "_", title) + ".json")
    if not os.path.exists(dst) and not _curl(url, dst):
        return []
    try:
        return json.load(open(dst))["response"]["docs"]
    except Exception:
        return []


def ia_head_text(identifier: str) -> str:
    dst = os.path.join(CACHE, f"{identifier}.head.txt")
    if not os.path.exists(dst):
        url = ia_download(identifier, f"{identifier}_djvu.txt")
        time.sleep(POLITE_SECONDS)
        if not _curl(url, dst, head_only=True):
            open(dst, "w").close()          # remember the miss, do not retry
    try:
        return open(dst, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


def ia_metadata(identifier: str) -> dict:
    dst = os.path.join(CACHE, f"{identifier}.meta.json")
    if not os.path.exists(dst):
        time.sleep(POLITE_SECONDS)
        if not _curl(urls.ia_metadata(identifier), dst):
            return {}
    try:
        return json.load(open(dst)).get("metadata", {})
    except Exception:
        return {}


def reign_from_span(conn, y0: int, y1: int) -> tuple[str, str]:
    """(reign name, code) whose reign covers most of y0..y1, from the
    corpus's own monarchs table.

    THE SPAN IS THE RELIABLE SIGNAL AND THE RUNNING HEAD IS NOT. A charter
    volume's heads name several reigns -- the roll runs across them -- so
    taking the commonest put "1226-1257" under JOHN and "1300-1326" under
    HENRY III in the first version of this report. Both spans were right and
    both reigns were wrong. Asking which reign actually covers the years is
    a fact about the calendar, not about which word the OCR saw most.
    """
    best, overlap = ("", ""), -1
    for name, code, a, b in conn.execute(
            "SELECT name, short_code, reign_start, reign_end FROM monarchs"):
        try:
            ra, rb = int(str(a)[:4]), int(str(b)[:4])
        except (TypeError, ValueError):
            continue
        n = min(y1, rb) - max(y0, ra)
        if n > overlap:
            best, overlap = (name.upper(), code), n
    return best if overlap >= 0 else ("", "")


def identify(identifier: str) -> dict:
    """(reign, span, parts) read off the pages, or {} if they do not say."""
    t = ia_head_text(identifier)
    if not t:
        return {}
    flat = re.sub(r"\s+", " ", t)
    heads: collections.Counter = collections.Counter()
    for m in HEAD.finditer(flat):
        king = m.group(1).upper()
        num = (m.group(2) or "").upper()
        name = f"{king} {num}".strip()
        if name in REIGNS:
            heads[name] += 1
    if not heads:
        return {}
    reign, n = heads.most_common(1)[0]
    if n < 3:                       # one mention is an entry, not a head
        return {}
    span = SPAN.search(flat)
    return {"reign": reign, "code": REIGNS[reign], "heads": n,
            "span": (int(span.group(1)), int(span.group(2))) if span else None}


def corpus_volumes(conn) -> tuple[dict, set]:
    """(series -> [(reign_code, y0, y1)] ingested, ingested identifiers)."""
    have: dict = collections.defaultdict(list)
    idents = set()
    for code, m, y0, y1 in conn.execute(
            "SELECT v.volume_code, mo.short_code, v.date_range_start,"
            "       v.date_range_end"
            "  FROM volumes v LEFT JOIN monarchs mo ON mo.id = v.monarch_id"):
        series = (code or "").split("/")[0]
        have[series].append((m, (y0 or "")[:4], (y1 or "")[:4]))
        if "/ia_" in (code or ""):
            idents.add(code.split("/ia_")[-1])
    return have, idents


def overlaps(a0: int, a1: int, b0: str, b1: str, slack: int = 2) -> bool:
    try:
        c0, c1 = int(b0), int(b1)
    except (TypeError, ValueError):
        return False
    return not (a1 < c0 - slack or a0 > c1 + slack)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--gaps", action="store_true",
                    help="volumes on the Archive that this corpus does not have")
    ap.add_argument("--rescan", action="store_true",
                    help="better scans of volumes it reads badly")
    ap.add_argument("--series", default="",
                    help="one series only (patent, close, ipm, papal ...)")
    ap.add_argument("--csv", default="")
    a = ap.parse_args(argv)
    if not (a.gaps or a.rescan):
        a.gaps = True
    os.makedirs(CACHE, exist_ok=True)

    reign_conn = connect(a.db, readonly=True)
    conn = connect(a.db, readonly=True)
    try:
        have, idents = corpus_volumes(conn)
        reign_entries = {m: n for m, n in conn.execute(
            "SELECT mo.short_code, COUNT(e.id) FROM monarchs mo"
            "  LEFT JOIN volumes v ON v.monarch_id = mo.id"
            "  LEFT JOIN entries e ON e.volume_id = v.id GROUP BY 1")}
    finally:
        conn.close()

    wanted = [a.series] if a.series else list(SERIES)
    rows = []
    for series in wanted:
        title = SERIES[series]
        docs = ia_search(title)
        fresh = [d for d in docs if d["identifier"] not in idents]
        print(f"{series:<9} archive has {len(docs):>3}, corpus has"
              f" {len(have.get(series, [])):>3},"
              f" {len(fresh):>3} identifiers not ingested", flush=True)
        for d in fresh:
            got = identify(d["identifier"])
            if got and got.get("span"):
                y0, y1 = got["span"]
                name, code = reign_from_span(reign_conn, y0, y1)
                if code:
                    got["reign"], got["code"] = name, code
            if not got:
                rows.append({"series": series, "identifier": d["identifier"],
                             "reign": "", "span": "", "verdict": "unreadable",
                             "why": "its pages do not state a reign in a"
                                    " running head", "scanner": "", "ppi": ""})
                continue
            y0, y1 = got["span"] or (0, 0)
            same = [h for h in have.get(series, [])
                    if h[0] == got["code"] and (not y0 or overlaps(y0, y1, h[1], h[2]))]
            meta = ia_metadata(d["identifier"])
            rows.append({
                "series": series, "identifier": d["identifier"],
                "reign": got["reign"],
                "span": f"{y0}-{y1}" if y0 else "",
                "verdict": "another scan of one we have" if same else "NOT IN THE CORPUS",
                "why": (f"corpus already holds {series} {got['code']}"
                        f" {same[0][1]}-{same[0][2]}" if same else
                        f"no {series} volume for {got['code']} covers"
                        f" {y0}-{y1}"),
                "scanner": str(meta.get("scanner", ""))[:34],
                "ppi": str(meta.get("ppi", "")),
            })

    new = [r for r in rows if r["verdict"] == "NOT IN THE CORPUS"]
    alt = [r for r in rows if r["verdict"] == "another scan of one we have"]
    mute = [r for r in rows if r["verdict"] == "unreadable"]

    if a.gaps:
        print(f"\n{len(new)} volumes the corpus does not have:\n")
        by = collections.defaultdict(list)
        for r in new:
            by[r["reign"]].append(r)
        for reign in sorted(by, key=lambda x: REIGNS.get(x, "")):
            code = REIGNS.get(reign, "")
            print(f"  {reign}  (corpus holds {reign_entries.get(code, 0):,}"
                  f" entries today)")
            for r in sorted(by[reign], key=lambda r: r["span"]):
                print(f"      {r['identifier']:<40} {r['series']:<9}"
                      f" {r['span']:<10} {r['ppi']:>4} ppi")
    if a.rescan:
        print(f"\n{len(alt)} alternative scans of volumes already held."
              f" Worth taking where the one we have reads badly"
              f" (scripts/ocr_failure_kinds.py):\n")
        bad = {}
        p = os.path.join(ROOT, "data", "ocr_failure_kinds.csv")
        if os.path.exists(p):
            for r in csv.DictReader(open(p)):
                if r["kind"] in ("poor characters", "a table read as prose"):
                    bad[r["volume"]] = (int(r["suspect_entries"]), r["kind"])
        # THE SPANS MUST OVERLAP. The first version of this matched on the
        # series alone, so it offered a 1377-1381 Richard II volume as a
        # replacement for a badly-read Edward I one. A scan can only replace
        # the book it is a scan OF.
        spans = {}
        with connect(a.db, readonly=True) as _c:
            for v, y0, y1 in _c.execute(
                    "SELECT volume_code, date_range_start, date_range_end"
                    "  FROM volumes"):
                spans[v] = ((y0 or "")[:4], (y1 or "")[:4])
        shown = 0
        for r in sorted(alt, key=lambda r: -int(r["ppi"] or 0)):
            if not r["span"]:
                continue
            y0, y1 = (int(x) for x in r["span"].split("-"))
            for vol, (n, kind) in sorted(bad.items(), key=lambda kv: -kv[1][0]):
                if not vol.startswith(r["series"] + "/"):
                    continue
                b0, b1 = spans.get(vol, ("", ""))
                if not overlaps(y0, y1, b0, b1, slack=1):
                    continue
                print(f"      {r['identifier']:<40} {r['span']:<10}"
                      f" {r['ppi']:>4} ppi  could replace {vol}"
                      f" ({n:,} suspect, {kind})")
                shown += 1
                break
            if shown >= 25:
                break
        if not shown:
            print("      no alternative scan overlaps a badly-read volume's"
                  " years; run scripts/ocr_failure_kinds.py first")
    if mute:
        print(f"\n{len(mute)} candidates whose pages state no reign in a"
              f" running head, so this cannot say what they are.")
    if a.csv:
        cols = ["series", "identifier", "reign", "span", "verdict", "why",
                "scanner", "ppi"]
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            w.writerows(rows)
        print(f"\n-> {a.csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
