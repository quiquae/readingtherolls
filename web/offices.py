"""Office titles: the curated merges, title cleaning and casing, the resolver used
by the printed-index reading and the /titles scorer. Moved out of web/app.py
unchanged.
"""
from __future__ import annotations

import os
import sqlite3
import re
from functools import lru_cache

from etl.db import table_exists
from etl.offices import TITLE_MERGES_CSV
from etl.textnorm import fold_name, slugify


@lru_cache(maxsize=8)
def _office_merges_at(mtime: float, path: str) -> dict:
    from etl.offices import load_merges
    return load_merges(path)


def office_merges() -> dict:
    """office name -> the office it is a spelling of, off the same decisions
    file `etl.offices` folds by.

    The fold is baked into the offices table by a corpus rebuild; until the
    next one this is what keeps the earldom of Pembroke from standing on a
    reader's page in three pieces. One file, read by the build and by the
    page, so the two cannot come to disagree about which spellings are settled
    -- the same arrangement `_settled_spellings_at` keeps for places.
    """
    try:
        mt = os.path.getmtime(TITLE_MERGES_CSV)
    except OSError:
        mt = 0.0
    return _office_merges_at(mt, TITLE_MERGES_CSV)


# Lowercased words kept lower-case inside a title (everything else gets its
# first letter capitalised). Keeps "Constable of Bristol Castle" readable.
_TITLE_SMALL = {"of", "the", "le", "la", "de", "du", "des", "and", "upon",
                "on", "in", "by", "at", "near", "a"}


def _title_case(t: str) -> str:
    """Consistent casing for an office string: capitalise each word except a
    small stop-list, so 'constable of Bristol castle' and 'CONSTABLE OF
    BRISTOL CASTLE' both render as 'Constable of Bristol Castle'."""
    words = t.split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if i > 0 and lw in _TITLE_SMALL:
            out.append(lw)
        elif w:
            out.append(w[:1].upper() + w[1:].lower())
    return " ".join(out)


def clean_titles(raw: str | None) -> list[str]:
    """Dedup and nest a person's '; '-joined titles/offices for display.

    Collapses case variants ('Bristol Castle' / 'Bristol castle'), then drops
    any title that is a word-prefix of a more specific one (so bare 'Constable'
    and 'Constable of Bristol' both fall away once 'Constable of Bristol
    Castle' is present). Distinct offices ('Constable of Dover Castle',
    'Keeper') are kept. Returns an alphabetically ordered list."""
    if not raw:
        return []
    seen: list[str] = []
    for part in raw.split(";"):
        norm = _title_case(part.strip())
        if norm and norm not in seen:
            seen.append(norm)
    kept = [t for t in seen
            if not any(o != t and o.startswith(t + " ") for o in seen)]
    return sorted(kept, key=str.lower)


# Offices normally held by ONE person at a time (a specific "<office> of
# <place>"), worth a searchable index, unlike canon/monk/knight/clerk, which
# many people hold at once. Used by the /titles directory.
_SINGLE_HOLDER_OFFICES = {
    "earl", "duke", "count", "countess", "marquis", "baron", "viscount",
    "chancellor", "treasurer", "chamberlain", "steward", "marshal",
    "constable", "butler", "sheriff", "escheator", "justice", "mayor",
    "coroner", "bailiff", "keeper", "warden", "bishop", "archbishop", "abbot",
    "abbess", "prior", "prioress", "dean", "archdeacon",
}


def title_explains_name(conn, surname_key: str, name: str) -> str | None:
    """The office that already explains a printed cross-reference, or None.

    A General Index printing "March. See Mortuo Mari" is saying that the
    Earl of March is a Mortimer. It is NOT saying that Marche is a spelling
    of Mortimer, and reading it that way put twenty-five people surnamed
    Marche, mostly of the French county and the Welsh march, onto the
    Mortimer family page (owner, 2026-08-07).

    So: when the cross-referenced name is the place of an office people in
    this family actually hold, the bridge is explained by the title and is
    no evidence at all about surnames. Returns the office's name, so a page
    can say which title it was rather than silently dropping the link.

    Distinguishes itself from a real surname bridge by asking the corpus,
    not a threshold: Despenser/Spencer answers None and still combines.
    """
    place = fold_name(name)
    if not place or len(place) < 3 or not table_exists(conn, "offices"):
        return None
    offices = [r for r in conn.execute(
        "SELECT canonical_name, of_place FROM offices WHERE of_place IS NOT"
        " NULL AND of_place <> '' AND lower(of_place) LIKE ?",
        (name.strip().lower(),)).fetchall()
        if fold_name(r["of_place"]) == place]
    if not offices:
        return None
    held = _titles_held(conn, surname_key)
    for r in offices:
        if fold_name(r["canonical_name"]) in held:
            return r["canonical_name"]
    return None


def _titles_held(conn, surname_key: str) -> set[str]:
    """Every office name borne by anyone filed under one surname key."""
    out: set[str] = set()
    for r in conn.execute(
            "SELECT titles FROM persons WHERE surname_key = ? AND titles IS"
            " NOT NULL AND titles <> ''", (surname_key,)):
        for t in (r["titles"] or "").split(";"):
            t = fold_name(t)
            if t:
                out.add(t)
    return out


def office_resolver(conn):
    """name -> the dignity the corpus holds under that name, or None.

    The fasti `etl.offices` builds, read through the same merges file the
    office rows are folded by, so "earl of Pem" answers "Earl of Pembroke"
    here exactly as it does there. Cached per page: a printed index repeats
    the same handful of capacities down a column.
    """
    cache: dict = {}
    merges = office_merges()
    has_offices = table_exists(conn, "offices")

    # The spellings the corpus ALREADY records. etl.offices writes every OCR
    # variant it folded into `offices.also_known_as` -- "Earl of Liacoln",
    # "Earl of Lincohi" under earl-of-lincoln, 1,682 offices' worth -- and
    # nothing read the column, so this resolver answered None for exactly the
    # misreadings it exists to absorb, and a person's titles listed "Earl of
    # Winchestef" beside "Earl of Winchester" as two dignities.
    aka: dict = {}
    if has_offices:
        try:
            for canon, also in conn.execute(
                    "SELECT canonical_name, also_known_as FROM offices"
                    " WHERE also_known_as IS NOT NULL AND also_known_as <> ''"):
                for v in (also or "").split(";"):
                    v = re.sub(r"\s+", " ", v.strip().lower())
                    # First writer wins: a variant claimed by two offices is
                    # ambiguous, and guessing between them invents a fact.
                    if v and v not in aka:
                        aka[v] = canon
        except sqlite3.Error:
            aka = {}

    def office(name):
        key = re.sub(r"\s+", " ", (name or "").strip().lower())
        if not key or " of " not in key:
            return None
        if key not in cache:
            row = conn.execute(
                "SELECT canonical_name FROM offices WHERE slug = ?",
                (slugify(merges.get(key, key)),)).fetchone() \
                if has_offices else None
            cache[key] = (row["canonical_name"] if row else aka.get(key))
        return cache[key]

    return office


def _score_titles(items, q, mode):
    """Rank offices against a query. Every query word must match a word of the
    office name; the loosest mode also allows a close whole-string match, so
    "sherif of salop" still finds the sheriff of Salop."""
    import difflib
    ql = q.lower()
    qtok = [x for x in re.split(r"[^a-z0-9]+", ql) if x and x != "of"]

    def score(title: str) -> float:
        tl = title.lower()
        if ql in tl:
            return 1.0
        if mode == "exact":
            return 0.0
        # a one-letter fragment ("edward's" -> "s") must not prefix-match
        # every query word, which is how "sherif of salop" once returned the
        # abbess of St Edward's
        ttok = [x for x in re.split(r"[^a-z0-9]+", tl)
                if len(x) > 1 and x != "of"]

        def hit(qt: str) -> bool:
            for tt in ttok:
                if len(qt) >= 3 and (tt.startswith(qt) or qt.startswith(tt)):
                    return True
                if (mode == "fuzzy" and len(qt) >= 4
                        and difflib.SequenceMatcher(None, qt, tt).ratio() >= 0.8):
                    return True          # "sherif"~"sheriff", "bishp"~"bishop"
            return False

        if qtok and all(hit(qt) for qt in qtok):
            return 0.9
        if mode == "fuzzy":
            r = difflib.SequenceMatcher(None, ql, tl).ratio()
            return r if r >= 0.6 else 0.0
        return 0.0

    scored = [(score(it["title"]), it) for it in items]
    return [it for s, it in sorted(scored, key=lambda x: (-x[0], x[1]["title"]))
            if s > 0]
