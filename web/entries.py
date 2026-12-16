"""Entry-level helpers: the OCR column probe, fetching one entry, the common-tag
vocabulary, focus terms and the editors' markers. Moved out of web/app.py
unchanged.
"""
from __future__ import annotations

import os
import re
import sqlite3
from functools import lru_cache

from fastapi.exceptions import HTTPException

from etl.db import connect as db_connect, table_exists, volume_language_sql
from etl.duplicates import MARKER_ONLY, marker_target, VACATED_RE
from etl.textnorm import normalize_for_match

from . import querylex
from .constants import ENTRY_COLS


# OCR-layer columns (added on demand by the IA ingest): the certainty-triage
# signal and the scan leaf/page for the facsimile. Selected only when present so
# a REF-only DB without them still works.
_OCR_ENTRY_COLS = ("page_number", "leaf", "ocr_confidence")


_ocr_cols_sql: dict[str, str] = {}


def ocr_cols_sql(conn: sqlite3.Connection) -> str:
    if "v" not in _ocr_cols_sql:
        have = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
        present = [c for c in _OCR_ENTRY_COLS if c in have]
        _ocr_cols_sql["v"] = ("," + ", ".join("e." + c for c in present)) if present else ""
    return _ocr_cols_sql["v"]



def counted_col_sql(conn: sqlite3.Connection) -> str:
    """`, e.regnal_year_from_date` where the corpus marks a regnal year
    `etl.regnalfromdate` counted from the date, so the page can say so."""
    if "counted" not in _ocr_cols_sql:
        have = {r[1] for r in conn.execute("PRAGMA table_info(entries)")}
        _ocr_cols_sql["counted"] = (", e.regnal_year_from_date"
                                    if "regnal_year_from_date" in have else "")
    return _ocr_cols_sql["counted"]


@lru_cache(maxsize=4)
def _common_tags_at(mtime: float, path: str) -> tuple:
    """The index tags a reader is most likely to want, most-used first.

    Offered beside the filter box because 6,106 heads is too many to list and
    too many to guess at. Cached on the corpus file's mtime, so a rebuild
    refreshes it and nothing else has to."""
    try:
        conn = db_connect(str(path), readonly=True)
        try:
            if not table_exists(conn, "entry_subjects"):
                return ()
            return tuple(r[0] for r in conn.execute(
                "SELECT subject FROM entry_subjects GROUP BY subject"
                " ORDER BY COUNT(*) DESC LIMIT 250"))
        finally:
            conn.close()
    except sqlite3.Error:
        return ()


def common_tags(path: str) -> tuple:
    try:
        mt = os.path.getmtime(path)
    except OSError:
        mt = 0.0
    return _common_tags_at(mt, path)


def _tier(subjects: list) -> str:
    """One evidence word for a whole row of index tags: the weakest one in it.

    A badge per chip is six badges on a busy entry and reads as decoration. A
    row is only as good as its worst member, so the row carries that word and
    the reader gets one thing to read instead of six."""
    return ("exact" if subjects and all(
        s.get("confidence") == "exact" for s in subjects) else "inferred")


def _focus_terms(conn, q: str, person_slug: str) -> list[str]:
    """Words to highlight / filter an entry's items by. From a free-text q and/or
    a person's name variants (so 'show only relevant' really means relevant to
    that individual)."""
    terms: list[str] = []
    pq = querylex.parse(q or "")
    terms.extend(pq.positive_words())
    for ph in pq.phrases:
        terms.extend(ph.split())
    if person_slug:
        rows = conn.execute(
            "SELECT p.canonical_name, GROUP_CONCAT(v.variant_name, ';') AS vs"
            " FROM persons p LEFT JOIN person_variants v ON v.person_id = p.id"
            " WHERE p.slug = ? GROUP BY p.id", (person_slug,)).fetchall()
        for r in rows:
            for nm in [r["canonical_name"]] + (r["vs"] or "").split(";"):
                terms.extend(w for w in re.findall(r"[A-Za-z]{3,}", nm or ""))
    # de-dup, drop very common particles
    seen, out = set(), []
    for t in terms:
        tl = t.lower()
        if tl in {"de", "the", "of", "and", "for"} or tl in seen:
            continue
        seen.add(tl)
        out.append(t)
    return out[:12]


def _item_matches(text: str, terms: list[str]) -> bool:
    low = (text or "").lower()
    return any(re.search(r"\b" + re.escape(t.lower()) + r"\b", low) for t in terms)


_MARKER_WHERE = {
    "nearby": "again on this roll",
    "cross_roll": "on another of the calendared rolls",
    "external": "somewhere this site does not hold (the fine roll, the dorse,"
                " or a schedule attached to the original)",
}


def editors_marker(e, prev_e, next_e) -> dict | None:
    """What the printed editors said about this entry being enrolled twice.

    "Vacated because otherwise below" is the original editors telling us the
    chancery cancelled this enrolment because the same instrument is entered
    again. 1,766 entries in this corpus carry the note and the site said
    nothing on 1,765 of them: the machine reading of a scanned column segments
    the marginal note as an entry of its own, so 1,369 of the markers stand
    alone with no words to match, and the pass that pairs entries by their text
    never reached them.

    Two things to say, then. On the act: the editors say a twin exists, and
    whether this site has found it is a separate question the page answers
    beside this. On a note that was segmented alone: it is not an act of the
    chancery at all, it is the editors' remark on the entry before it.

    The reading is `etl.duplicates`, the same regular expression and the same
    classification of where the marker points that the linking pass uses.
    """
    text = normalize_for_match(e["entry_text"] or "")
    m = VACATED_RE.search(text)
    if m:
        if len(text) <= MARKER_ONLY:
            return {"kind": "note_only", "of": prev_e["slug"] if prev_e else None,
                    "of_date": prev_e["entry_date"] if prev_e else None}
        return {"kind": "vacated", "where": _MARKER_WHERE.get(
            marker_target(m.group(1)), _MARKER_WHERE["nearby"])}
    # the note that follows this act, segmented away from it
    if next_e is not None and "entry_text" in next_e.keys():
        nxt = normalize_for_match(next_e["entry_text"] or "")
        n = VACATED_RE.search(nxt)
        if n and len(nxt) <= MARKER_ONLY:
            return {"kind": "vacated", "where": _MARKER_WHERE.get(
                marker_target(n.group(1)), _MARKER_WHERE["nearby"]),
                "from_margin": True}
    return None


# ---- entity fetch helpers, hoisted to module scope so the JSON API
# (web/routes/api.py) and the page handlers share one definition ----
def fetch_entry(conn: sqlite3.Connection, slug: str):
    row = conn.execute(
        f"SELECT {ENTRY_COLS}{ocr_cols_sql(conn)}{counted_col_sql(conn)},"
        " l.canonical_name AS location_name, l.slug AS location_slug,"
        " l.county, l.latitude, l.longitude,"
        " m.name AS king_name, m.short_code AS king_code,"
        " rt.code AS roll_code, rt.name AS roll_name,"
        " v.volume_code, v.title AS volume_title, "
        + volume_language_sql(conn) +
        " FROM entries e"
        " JOIN volumes v ON v.id = e.volume_id"
        " JOIN monarchs m ON m.id = e.monarch_id"
        " JOIN roll_types rt ON rt.id = e.roll_type_id"
        " LEFT JOIN locations l ON l.id = e.location_id"
        " WHERE e.slug = ?", (slug,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Entry not found.")
    return row
