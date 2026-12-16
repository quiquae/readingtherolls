"""Quality audit for a re-OCR'd volume — the certainty triage made concrete.

Reads a volume's parsed entries (JSONL from ocr_tesseract / build_ia, or a DB
volume) and reports (a) coverage and confidence, (b) data-integrity checks, and
(c) a ranked review queue of the entries most likely to contain OCR error, so a
curator (or a future Kraken pass) spends effort only where it is needed. No entry
is "fixed" here — this only measures and prioritises.

    python3 -m etl.aalt.audit data/aalt/gap_tess/calendarpatentr16offigoog.jsonl
    python3 -m etl.aalt.audit --db data/rolls_ocr_demo.db --volume patent/ia_<id>
"""
from __future__ import annotations

import argparse
import json
import re
import statistics as st
import sys

from .ocr_tesseract import OCR_REVIEW_THRESHOLD
from etl.db import connect as db_connect

# A token is "garbled" if it carries symbols/digits mid-word (OCR noise like
# "\^F(Bdera", "V>'estminster") or is a long all-consonant run (no vowel) — both
# are hallmarks of the ~10% hard glyphs, not real English/Latin words.
_SYMBOL_MID = re.compile(r"[A-Za-z][^\sA-Za-z.,;:'’\-][A-Za-z]")


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"\s+", text or "") if t]


def _garble_ratio(text: str) -> float:
    """Fraction of word-tokens that look like OCR noise."""
    toks = _tokens(text)
    if not toks:
        return 1.0
    bad = 0
    for t in toks:
        core = t.strip(".,;:'’()[]\"")
        letters = re.sub(r"[^A-Za-z]", "", core)
        if not letters:
            continue                                   # pure punctuation/number
        vowelless = len(letters) >= 5 and not re.search(r"[aeiouyAEIOUY]", letters)
        symbol_mid = bool(_SYMBOL_MID.search(core))
        odd_caps = bool(re.search(r"[a-z][A-Z]", core))   # "esTminster"
        if vowelless or symbol_mid or odd_caps:
            bad += 1
    return bad / len(toks)


def _flags(e: dict) -> list[str]:
    f = []
    body = e.get("entry_text") or ""
    if e.get("raw_date_text") and not e.get("entry_date"):
        f.append("date-unreadable")                    # raw date present, no valid ISO
    if not e.get("raw_location_text"):
        f.append("no-place")
    place = e.get("raw_location_text") or ""
    if place and (len(place.split()) > 2 or (place[:1].islower())):
        f.append("place-suspect")
    if len(body) < 25:
        f.append("very-short")
    c = e.get("ocr_confidence")
    if c is not None and c < OCR_REVIEW_THRESHOLD:
        f.append("low-confidence")
    g = _garble_ratio(body)
    if g >= 0.06:
        f.append("garbled-text")
    e["_garble"] = round(g, 3)
    return f


def _badness(e: dict, flags: list[str]) -> float:
    """Rank for the review queue: garble first, then low confidence, then flags."""
    c = e.get("ocr_confidence")
    conf_pen = (100 - c) / 100 if c is not None else 0.3
    return e.get("_garble", 0) * 3 + conf_pen + 0.15 * len(flags)


def load_jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def load_db(db: str, volume_code: str) -> list[dict]:
    conn = db_connect(db)
    rows = conn.execute(
        "SELECT e.* FROM entries e JOIN volumes v ON v.id = e.volume_id"
        " WHERE v.volume_code = ? ORDER BY e.entry_order", (volume_code,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def audit(entries: list[dict], worst: int = 15) -> dict:
    n = len(entries) or 1
    confs = [e["ocr_confidence"] for e in entries if e.get("ocr_confidence") is not None]
    flagged = []
    for e in entries:
        fl = _flags(e)
        if fl:
            flagged.append((e, fl))
    counts: dict[str, int] = {}
    for _e, fl in flagged:
        for k in fl:
            counts[k] = counts.get(k, 0) + 1
    ranked = sorted(flagged, key=lambda ef: _badness(ef[0], ef[1]), reverse=True)
    return {
        "entries": len(entries),
        "dated_pct": round(100 * sum(1 for e in entries if e.get("entry_date")) / n, 1),
        "placed_pct": round(100 * sum(1 for e in entries if e.get("raw_location_text")) / n, 1),
        "membrane_pct": round(100 * sum(1 for e in entries if e.get("membrane")) / n, 1),
        "page_pct": round(100 * sum(1 for e in entries if e.get("page_number")) / n, 1),
        "conf_median": round(st.median(confs), 1) if confs else None,
        "conf_mean": round(st.mean(confs), 1) if confs else None,
        "conf_below_review_pct": round(100 * sum(c < OCR_REVIEW_THRESHOLD for c in confs) / len(confs), 1) if confs else None,
        "conf_below_70_pct": round(100 * sum(c < 70 for c in confs) / len(confs), 1) if confs else None,
        "flag_counts": dict(sorted(counts.items(), key=lambda kv: -kv[1])),
        "flagged_pct": round(100 * len(flagged) / n, 1),
        "review_queue": [{
            "flags": fl, "confidence": e.get("ocr_confidence"),
            "garble": e.get("_garble"), "ref": e.get("source_ref"),
            "date": e.get("raw_date_text"), "place": e.get("raw_location_text"),
            "text": (e.get("entry_text") or "")[:160],
        } for e, fl in ranked[:worst]],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.audit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("jsonl", nargs="?", help="a volume's parsed entries JSONL")
    ap.add_argument("--db", help="audit a volume already in a DB instead")
    ap.add_argument("--volume", help="volume_code (with --db)")
    ap.add_argument("--worst", type=int, default=15)
    ap.add_argument("--json", action="store_true", help="emit the full report as JSON")
    args = ap.parse_args(argv)
    if args.db:
        if not args.volume:
            ap.error("--db needs --volume")
        entries = load_db(args.db, args.volume)
    elif args.jsonl:
        entries = load_jsonl(args.jsonl)
    else:
        ap.error("give a JSONL path or --db/--volume")
    rep = audit(entries, args.worst)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return 0
    print(f"entries={rep['entries']}  dated={rep['dated_pct']}%  placed={rep['placed_pct']}%  "
          f"membrane={rep['membrane_pct']}%  page={rep['page_pct']}%")
    print(f"confidence: median={rep['conf_median']} mean={rep['conf_mean']} "
          f"<{OCR_REVIEW_THRESHOLD}={rep['conf_below_review_pct']}%"
          f" <70={rep['conf_below_70_pct']}%")
    print(f"flagged {rep['flagged_pct']}% of entries: {rep['flag_counts']}")
    print(f"\n-- review queue (worst {len(rep['review_queue'])}) --")
    for r in rep["review_queue"]:
        print(f"  [{','.join(r['flags'])}] conf={r['confidence']} garble={r['garble']} "
              f"{r['ref']}\n     {r['date']!r} @ {r['place']!r}: {r['text']!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
