"""Index recall: the people the editors indexed that we failed to link.

The printed General Index names a person and cites the pages they appear on.
That is a ready-made answer key. Wherever an indexed person is cited on a page
whose entries name nobody matching, something upstream dropped them, and the
gap is measurable rather than anecdotal.

This is how the amputated-surname defect showed itself ("Order to cause
Geoffrey de [Corton] to be acquitted", the surname read at 95% confidence and
thrown away by a bad column split). Recall per volume is therefore the
standing measure of whether the reading pipeline is improving.

Reports only; it never edits the corpus.

    python3 -m etl.recall data/rolls.db
    python3 -m etl.recall data/rolls.db --volume patent/ia_... --misses 20
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys

from etl.db import connect as db_connect
from etl.textnorm import fold_name

# Headwords too generic to test recall against (the index files places,
# subjects and bare forenames under person-shaped heads as well).
_MIN_HEAD = 4


def usable_headword(head: str) -> bool:
    """Whether a printed-index headword is clean enough to test recall with.

    The indexes are OCR'd too, and badly in places ("SCARSE ECE Shee",
    "Biase ce g sseeeey Justi"). Counting those as misses would measure the
    index's own damage rather than the pipeline's linking, so a headword must
    look like a name: one or two capitalised words, letters only, no interior
    shouting, and long enough to be distinctive."""
    h = (head or "").split(",")[0].strip().rstrip(".")
    words = h.split()
    if not (1 <= len(words) <= 2) or len(h) < _MIN_HEAD:
        return False
    for w in words:
        if not w.isalpha() or not w[:1].isupper():
            return False
        if w[1:].isupper() and len(w) > 2:      # "SCARSE", "ONCE"
            return False
    return True


def _page_index(conn, volume_ia_id: str) -> tuple[dict, dict]:
    """Two views of each printed page: the folded names LINKED on it, and the
    folded text of its entries. Comparing an indexed name against both splits
    a miss into its two causes, which need opposite repairs: a name absent
    from the text was never read, a name present but unlinked was read and
    then dropped by person extraction."""
    people: dict[int, set[str]] = {}
    text: dict[int, list[str]] = {}
    for r in conn.execute(
            "SELECT e.page_number AS pg, e.entry_text AS tx,"
            " (SELECT group_concat(p.canonical_name, ';') FROM entry_persons ep"
            "  JOIN persons p ON p.id = ep.person_id WHERE ep.entry_id = e.id)"
            " AS nm FROM entries e JOIN volumes v ON v.id = e.volume_id"
            " WHERE v.volume_code LIKE ? AND e.page_number IS NOT NULL",
            (f"%ia_{volume_ia_id}",)):
        if r["nm"]:
            people.setdefault(r["pg"], set()).add(fold_name(r["nm"]))
        text.setdefault(r["pg"], []).append(fold_name(r["tx"] or ""))
    return people, {pg: " ".join(v) for pg, v in text.items()}


def volume_recall(conn, volume_ia_id: str, misses: int = 0) -> dict:
    conn.row_factory = sqlite3.Row
    pages, page_text = _page_index(conn, volume_ia_id)
    if not page_text:
        return {"volume": volume_ia_id, "checked": 0, "found": 0,
                "read": 0, "misses": []}
    checked = found = read = 0
    missed = []
    for r in conn.execute(
            "SELECT headword, page_refs FROM printed_index"
            " WHERE entry_type = 'person' AND volume_ia_id = ?"
            " AND page_refs IS NOT NULL AND page_refs != '[]'",
            (volume_ia_id,)):
        head = (r["headword"] or "").split(",")[0].strip()
        if not usable_headword(head):
            continue
        try:
            refs = json.loads(r["page_refs"] or "[]")
        except ValueError:
            continue
        key = fold_name(head)
        for pg in refs:
            body = page_text.get(pg)
            if body is None:
                continue            # that page holds no entries we parsed
            checked += 1
            was_read = bool(key) and key in body
            read += was_read
            if any(key and key in nm for nm in pages.get(pg, ())):
                found += 1
            elif len(missed) < misses:
                missed.append({"name": head, "page": pg,
                               "in_text": was_read})
    return {"volume": volume_ia_id, "checked": checked, "found": found,
            "read": read,
            "recall": (100 * found // checked) if checked else None,
            "read_pct": (100 * read // checked) if checked else None,
            "misses": missed}


def corpus_recall(conn, misses: int = 0) -> list[dict]:
    conn.row_factory = sqlite3.Row
    vols = [r[0] for r in conn.execute(
        "SELECT DISTINCT volume_ia_id FROM printed_index"
        " WHERE entry_type = 'person'")]
    out = [volume_recall(conn, v, misses) for v in vols]
    return sorted((o for o in out if o["checked"]),
                  key=lambda o: o["recall"] or 0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.recall", description=__doc__)
    ap.add_argument("db")
    ap.add_argument("--volume", default=None)
    ap.add_argument("--misses", type=int, default=0)
    args = ap.parse_args(argv)
    conn = db_connect(args.db)
    reports = ([volume_recall(conn, args.volume, args.misses)] if args.volume
               else corpus_recall(conn, args.misses))
    tot_c = sum(r["checked"] for r in reports)
    tot_f = sum(r["found"] for r in reports)
    tot_r = sum(r["read"] for r in reports)
    for r in reports:
        print(f"  linked {r['recall']:>3}%  read {r['read_pct']:>3}%"
              f"  {r['found']:>6,}/{r['checked']:<7,} {r['volume']}")
        for m in r["misses"]:
            why = "read but not linked" if m["in_text"] else "never read"
            print(f"        {m['name']} (printed page {m['page']}): {why}")
    if tot_c:
        print(f"\nindexed citations checked: {tot_c:,}")
        print(f"  read from the page:  {100 * tot_r // tot_c}%"
              f"   ({tot_r:,})  <- OCR and page alignment")
        print(f"  linked to a person:  {100 * tot_f // tot_c}%"
              f"   ({tot_f:,})  <- person extraction")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
