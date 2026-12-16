#!/usr/bin/env python3
"""Who made each volume: the copy scanned, its editors, and their habits.

WHY THIS EXISTS

On 9 November 2026 the owner asked what kind of corpus the calendars are, and
whether certain calendarers write in certain ways. A fingerprint of every
Patent and Close volume found that the loudest difference between neighbouring
volumes was no editor at all: warrant notes ("By p.s.") close 7.9% of the
entries read from the Iowa scan of Henry VI's first years and 53.8% of those
read from the Google scan that starts in the same year. Every count here
passes through three hands, the clerk, the calendarer and this pipeline, and
nothing recorded which hands made which volume: `volumes` has no editor, and
the only edition year (`index_editions`) is often a 1971 reprint's.

So this writes them down, one row per volume, from three witnesses that were
never made to agree: the Internet Archive item's own metadata (the copy
scanned, its date, who scanned it, whom it credits), the volume's preface as
read here (who
prepared the text, who compiled the index, who signed), and the text itself
(the fingerprint). Preface names are OCR readings, so each is kept with the
sentence it was read from.

    python3 scripts/volume_hands.py --db data/rolls_current.db

Writes data/aalt/volume_hands.csv. Read-only on the corpus. Fetches each
item's metadata once (etl.net, curl) and caches it in data/aalt/ia_cache/.
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import re
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl.db import connect  # noqa: E402
from etl.net import curl_json  # noqa: E402
from etl.urls import ia_metadata  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "aalt", "volume_hands.csv")
CACHE = os.path.join(ROOT, "data", "aalt", "ia_cache")

# The fingerprint: habits a calendarer (or a reading of a scan) leaves on
# every entry. Shares of a volume's record entries, never counts.
FEATURES = {
    "warrant_pct": re.compile(
        r"\bBy (?:p\.\s?s|K\.|C\.|the king|the council|pet|bill|writ of p)", re.I),
    "the_like_pct": re.compile(r"^\s*(?:The|Tho|Tlie) like\b"),
    "foedera_pct": re.compile(r"F(?:oe|œ|ce|ae|os|cs)dera|Fœd\.|Foed\.", re.I),
    "gloss_pct": re.compile(r"\((?!co\.|sic\b)[a-z]{4,}(?: [a-z]+){0,2}\)"),
    "county_pct": re.compile(r"\bco\. [A-Z]"),
    "bracket_pct": re.compile(r"\[[^\]]{1,60}\]"),
    "sic_pct": re.compile(r"\(sic\)|\bsic\b"),
    "vacated_pct": re.compile(r"\bvacated\b", re.I),
}
# Neighbouring volumes of one series and reign that differ by this many
# points on a habit are a seam: some hand changed between them.
SEAM_POINTS = 15.0

_HON = r"(?:(?:Mr|Mrs|Dr)\.?\s+|Miss\s+|Sir\s+)"
_NAME = (rf"(?:{_HON}(?:[A-Z]\.\s?){{0,3}}|(?:[A-Z]\.\s?){{1,3}})"
         r"[A-Z][a-zA-Z'\-]+(?:[ \-][A-Z][a-zA-Z'\-]+)?")
# "The text has been prepared by Mr. E. G. Atkinson", "The Index has been
# compiled by Mr. A. S. Maskelyne": one shape, told apart by whether the
# clause is about the index.
BY = re.compile(
    r"been\s+(?:prepared|made|compiled|edited|calendared|transcribed)"
    rf"(?:\s+\w+){{0,3}}?\s+by\s+(?P<who>{_NAME})")
SIGNED = re.compile(
    r"(?P<who>[A-Z]\.\s?[A-Z]\.\s?[A-Z][A-Za-z\-\s]{3,24}?)\.?\s+"
    r"(?:Public Record Office|PUBLIC RECORD OFFICE)")
PREFACE_FTS = ('"been prepared" OR "been compiled" OR "been edited"'
               ' OR "record office"')


def clean_name(who: str) -> str:
    """'Mr. E. G. Atkinson' -> 'E. G. Atkinson'. 'Miss' and 'Sir' are kept:
    they say something about the hand."""
    who = re.sub(r"\s+", " ", who).strip(" .,")
    return re.sub(r"^(?:Mr|Mrs|Dr)\.?\s+", "", who)


def clean_signer(who: str) -> str:
    """The signature is set in capitals and the OCR mangles it
    ('MAXWELIv-IvYTE'); the Deputy Keeper who signed most of them is named
    outright, anyone else is set in ordinary case as read."""
    up = who.upper()
    if "MAXWE" in up or "LYTE" in up:
        return "H. C. Maxwell Lyte"
    # "F.S.A. Of The Public Record Office" has the shape of a signature and
    # is a fellowship and a preposition; a name has no function words.
    words = re.findall(r"[A-Za-z]{2,}", who)
    if not words or any(w.lower() in {"of", "the", "and", "for"} for w in words):
        return ""
    return " ".join(w if "." in w else w.capitalize() for w in clean_name(who).split())


def scanned_by(ident: str, reading: str, meta: dict) -> str:
    """Who photographed the copy, from the item's own record first and its
    identifier only where the record is silent."""
    if reading == "uiowa":
        return "University of Iowa Libraries"
    c = meta.get("contributor") or ""
    if isinstance(c, list):
        c = "; ".join(c)
    if c:
        return c
    if ident.endswith("goog"):
        return "Google"
    if ident.endswith("bsb"):
        return "Bayerische Staatsbibliothek"
    if ident.startswith("cu3192"):
        return "Cornell University Library"
    if "india.history" in ident:
        return "Digital Library of India"
    s = meta.get("sponsor") or ""
    return s if isinstance(s, str) else "; ".join(s)


def item_metadata(ident: str) -> dict:
    path = os.path.join(CACHE, f"{ident}.item.json")
    cached = os.path.exists(path)
    d = curl_json(f"{ia_metadata(ident)}/metadata",   # the record's metadata only
                  cache_path=path, timeout=40, retries=2)
    if not cached:
        time.sleep(0.4)          # one item at a time, gently
    return (d.get("result") or {}) if isinstance(d, dict) else {}


def first(v) -> str:
    return (v[0] if isinstance(v, list) and v else v or "").strip() \
        if isinstance(v, (str, list)) else ""


def prefaces(conn) -> dict:
    """volume_id -> {text_by, index_by, signed_by, evidence}, from whatever
    front matter of the volume was read in as entries."""
    found = collections.defaultdict(dict)
    for vid, t in conn.execute(
            "SELECT e.volume_id, e.entry_text FROM entries_fts f"
            " JOIN entries e ON e.id = f.rowid WHERE entries_fts MATCH ?",
            (PREFACE_FTS,)):
        f = found[vid]
        for m in BY.finditer(t):
            key = "index_by" if "ndex" in t[max(0, m.start() - 60):m.start()] else "text_by"
            if key not in f:
                f[key] = clean_name(m.group("who"))
                if key == "text_by":
                    f["evidence"] = " ".join(
                        t[max(0, m.start() - 60):m.end() + 40].split())[:200]
        if "signed_by" not in f and (m := SIGNED.search(t)):
            f["signed_by"] = clean_signer(m.group("who"))
    return found


# Institutions in an item's creator field are the publisher, not a hand.
INSTITUTION = re.compile(
    r"great britain|record office|catholic church|\bpope\b|h\.\s?m\.|stationery"
    r"|london|commission|archivio|court of|society|university|library"
    r"|^england\b|sovereign", re.I)
# Cornell's records name the library's donor as a creator on ten items: a
# provenance, not a hand.
NOT_HANDS = {"Andrew Dickson White"}
# The same person spelled two ways in the Archive's records.
SAME_HAND = {"W.H. Bliss": "William Henry Bliss",
             "Thoma Duffus Hardy": "Thomas Duffus Hardy",
             "Caroli Roberts": "Charles Roberts"}      # the Latin title page's genitive


def credited(meta: dict) -> str:
    """The people the item's own record names ('Bliss, William Henry,
    1835-1909, ed' -> 'William Henry Bliss'), institutions dropped. The
    Deputy Keeper who superintended most volumes is named one way."""
    cr = meta.get("creator") or []
    out = []
    for v in (cr if isinstance(cr, list) else [cr]):
        for part in re.split(r",\s{2,}", v):
            part = re.sub(r"\([^)]*\)", "", part).strip(" ,")
            if not part or INSTITUTION.search(part):
                continue
            bits = [b.strip() for b in part.split(",") if b.strip()]
            bits = [b for b in bits if not re.match(r"^(?:\d{4}|ed\.?|editor|sir)\b", b, re.I)
                    and not re.match(r"^\d{4}-", b)]
            name = f"{bits[1]} {bits[0]}" if len(bits) >= 2 else (bits[0] if bits else "")
            if re.search(r"maxwell", name, re.I) and re.search(r"lyte", name, re.I):
                name = "H. C. Maxwell Lyte"
            name = SAME_HAND.get(name, name)
            if name and name not in NOT_HANDS and name not in out:
                out.append(name)
    return "; ".join(out)


def fingerprints(conn) -> dict:
    """volume_id -> entries, reading, median length and each habit's share,
    over canonical record entries (paratext is the preface, not the calendar)."""
    paratext = {r[0] for r in conn.execute(
        "SELECT entry_id FROM entry_text_class WHERE text_class <> 'record'")}
    acc = collections.defaultdict(lambda: {"n": 0, "lens": [], "src": collections.Counter(),
                                           **{k: 0 for k in FEATURES}})
    for eid, vid, src, t in conn.execute(
            "SELECT id, volume_id, source, entry_text FROM entries WHERE is_canonical = 1"):
        if eid in paratext:
            continue
        a = acc[vid]
        a["n"] += 1
        a["lens"].append(len(t))
        a["src"][src] += 1
        for k, rx in FEATURES.items():
            if rx.search(t):
                a[k] += 1
    out = {}
    for vid, a in acc.items():
        out[vid] = {"entries": a["n"], "reading": a["src"].most_common(1)[0][0],
                    "median_chars": int(statistics.median(a["lens"])),
                    **{k: round(100 * a[k] / a["n"], 1) for k in FEATURES}}
    return out


def seams(rows: list[dict]) -> None:
    """Mark each volume against its neighbour in the same series and reign:
    which habits jumped, and which hand changed with them."""
    prev = {}
    for r in sorted(rows, key=lambda r: (r["series"], r["reign"], r["start"], r["volume_code"])):
        key = (r["series"], r["reign"])
        p = prev.get(key)
        prev[key] = r
        r["seam"], r["seam_hand"] = "", ""
        if not p or not r["entries"] or not p["entries"]:
            continue
        notes = [f"{k[:-4]} {p[k]:.0f}->{r[k]:.0f}%" for k in
                 ("warrant_pct", "the_like_pct", "county_pct", "sic_pct")
                 if abs(r[k] - p[k]) >= SEAM_POINTS]
        a, b = p["median_chars"], r["median_chars"]
        if a and b and max(a, b) / min(a, b) >= 1.5:
            notes.append(f"length {a}->{b}")
        if not notes:
            continue
        r["seam"] = "; ".join(notes) + f" (after {p['volume_code']})"
        if (p["scanned_by"] and r["scanned_by"] and p["scanned_by"] != r["scanned_by"]) \
                or p["reading"] != r["reading"]:
            r["seam_hand"] = "scan"
        elif (p["text_by"] and r["text_by"] and p["text_by"] != r["text_by"]) or \
                (p["credited_to"] and r["credited_to"] and p["credited_to"] != r["credited_to"]):
            r["seam_hand"] = "editor"


COLUMNS = ["volume_code", "series", "reign", "start", "end", "language",
           "entries", "reading", "ia_identifier", "copy_title", "copy_date",
           "scanned_by", "credited_to", "text_by", "index_by", "signed_by",
           "preface_evidence",
           "median_chars", *FEATURES, "seam", "seam_hand"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--offline", action="store_true",
                    help="use cached item metadata only; fetch nothing")
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    series = {i: c for c, i in conn.execute("SELECT code, id FROM roll_types")}
    reigns = {i: c for i, c in conn.execute("SELECT id, short_code FROM monarchs")}
    fp, pf = fingerprints(conn), prefaces(conn)
    rows = []
    for vid, code, rid, mid, d0, d1, lang in conn.execute(
            "SELECT id, volume_code, roll_type_id, monarch_id, date_range_start,"
            " date_range_end, language FROM volumes"):
        f = fp.get(vid)
        if not f:
            continue
        m = re.search(r"ia_(.+)$", code)
        ident = m.group(1) if m and not m.group(1).startswith("iowa_") else ""
        meta = {}
        if ident:
            path = os.path.join(CACHE, f"{ident}.item.json")
            if not args.offline or os.path.exists(path):
                meta = item_metadata(ident)
        p = pf.get(vid, {})
        date = re.match(r"\d{4}", first(meta.get("date")) or "")
        rows.append({
            "volume_code": code, "series": series.get(rid, ""),
            "reign": reigns.get(mid, ""), "start": (d0 or "")[:10],
            "end": (d1 or "")[:10], "language": lang or "",
            "ia_identifier": ident, "copy_title": first(meta.get("title"))[:160],
            "copy_date": date.group(0) if date else "",
            "scanned_by": scanned_by(ident, f["reading"], meta),
            "credited_to": credited(meta),
            "text_by": p.get("text_by", ""), "index_by": p.get("index_by", ""),
            "signed_by": p.get("signed_by", ""),
            "preface_evidence": p.get("evidence", ""), **f})
    seams(rows)
    rows.sort(key=lambda r: (r["series"], r["start"], r["volume_code"]))
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore",
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    n = len(rows)
    print(f"{n} volumes -> {os.path.relpath(args.out, ROOT)}")
    for col in ("copy_date", "scanned_by", "credited_to", "text_by", "index_by", "signed_by"):
        print(f"  {col:12s} {sum(1 for r in rows if r[col]):4d} of {n}")
    hands = collections.Counter(r["seam_hand"] or "unattributed" for r in rows if r["seam"])
    print(f"  seams       {sum(hands.values()):4d}: {dict(hands)}")


if __name__ == "__main__":
    main()
