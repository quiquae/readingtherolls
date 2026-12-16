#!/usr/bin/env python3
"""Cross-reference our rolls-people against digitized biographical registers.

A *validation + enrichment* layer for the prosopography: given a person the
pipeline extracted from the Calendar text (a name, an attestation window, and a
bag of offices/titles), find the same individual in an independent, published
reference work — and, when we do, (a) confirm they are a real, separately
documented person and (b) attach the register's dates/citation as enrichment.

This is the deterministic first step of the fasti vision in
docs/BORGHESE_PORTS.md ("seed/validate from Fasti Ecclesiae Anglicanae"). It is
NOT an auto-writer: it produces a reviewable candidate list, following the same
"never crown one" doctrine as etl.reconcile — when several register headwords are
equally compelling (two holders of the same office inside a wide attestation
window) it keeps them ALL rather than guessing.

--------------------------------------------------------------------------------
WHICH REGISTERS, AND WHY THIS ONE
--------------------------------------------------------------------------------
Surveyed 2026-07-18 (see docs / the task report for the full write-up). The
governing constraint is that the project redistributes only public-domain
text, so a register is only usable as *redistributable* data if it
is **public domain** (pre-1928) AND has open full text we can fetch.

  * **Le Neve, _Fasti Ecclesiae Anglicanae_ (T. Duffus Hardy edn, Oxford 1854,
    3 vols)** — PUBLIC DOMAIN, open full text (`_djvu.txt`) on the Internet
    Archive. It is a succession of every English/Welsh cathedral dignitary
    (bishops, deans, precentors, chancellors, treasurers, archdeacons) and
    prebendary/canon, each a dated list of holders. This is a near-exact
    structural match for our office-holders ("archdeacon of York", "canon of
    Lincoln", "dean", "treasurer" …), so it is the register this module targets.
  * **A.B. Emden, _Biographical Register of the University of Oxford to A.D.
    1500_ (3 vols, 1957-59)** and **_… Cambridge to 1500_ (1963)** — the single
    best per-cleric register for this period, BUT published post-1928 → IN
    COPYRIGHT. On IA the items exist yet are `access-restricted-item` (borrow
    only); the `_djvu.txt` is listed in metadata but the file 403s. Not a
    redistributable/queryable source. Recorded here as a *manual* register only.
  * **_History of Parliament: The Commons 1386-1421_** — free to read at
    historyofparliamentonline.org but (i) in copyright (1992) and (ii) the site
    is behind a bot-wall (HTTP 401 "Bot check") to curl. Good for the lay
    office-holders (knights, MPs) but only as a human-checked source.
  * **Joseph Foster, _Alumni Oxonienses_ (1888-92)** — public domain, open full
    text on IA, but its coverage begins 1500 → almost no overlap with the
    medieval rolls. Registered for completeness, low relevance.

--------------------------------------------------------------------------------
HOW THE MATCH WORKS (and the confidence tiers)
--------------------------------------------------------------------------------
For each register headword we parse `(event_year, name, offices)` where an office
is a `(dignity, place)` pair drawn from BOTH the section heading (e.g.
"ARCHDEACONS OF LINCOLN") and the clean-OCR note clause on the line ("… dean of
Lincoln, was elected"). For each of our people we derive name keys (de-Latinised
+ phonetic skeleton, reusing etl.phonetic / etl.reconcile) and the `(dignity,
place)` pairs parsed from their `titles`. A headword is a candidate when the
NAME is compatible; it is then graded on three independent corroborators —
**dignity**, **place**, **date-in-window** — because the headword names are set
in small caps and OCR badly ("Hichahd dk Gravesendk" = Richard de Gravesend), so
the name alone is never trusted; the office/place/date agreement is what carries
a match. Tiers (honest, deliberately conservative):

  * **confirmed** — name-compatible AND dignity AND place AND date-in-window.
    All four agree: this is the individual Le Neve records in that office.
  * **probable** — name-compatible AND dignity AND (place OR date), but not both.
  * **possible** — name-compatible AND date-in-window AND (dignity OR place),
    typically where our side gives a bare dignity with no place to test.
  * (weaker than that is dropped — name-only is too noisy to assert.)

A very wide attestation window (a conflation envelope, e.g. 1233-1374) makes
"date-in-window" cheap, so it is flagged in the evidence and never allowed to be
the *sole* corroborator (the tiers above always require dignity or place too).

Everything is deterministic and no text is generated — evidence is recorded as
structured booleans + the exact register line. Network (register full text) is
fetched with `curl`, cached, because this machine's Python fails SSL verify
(same lesson as etl.reconcile).

    python3 -m etl.biography --persons persons_sample.json --register leneve \\
        --cache /tmp/biography_cache --out biography_crossref_sample.json
    python3 -m etl.biography --db data/rolls_ocr_demo.db --register leneve --limit 500
"""
from __future__ import annotations

from etl.dates import year_of
from etl.nameparts import MATCH_STOP_TOKENS

import argparse
import hashlib
import json
import os
import re
import sys
import time

# Make `python3 etl/biography.py` work as well as `-m etl.biography`.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from etl import db, net
from etl.urls import ia_details, ia_djvu_text
from etl.phonetic import normalize_token, skeleton          # pure, unit-tested
from etl.reconcile import de_latinize                        # pure, unit-tested

# ---------------------------------------------------------------------------
# The register survey, as data. `open_full_text` gates automatic use; the rest
# are documented so the module is self-describing (and a future port has the IDs).
# ---------------------------------------------------------------------------
REGISTERS: dict[str, dict] = {
    "leneve": {
        "citation": "J. Le Neve, Fasti Ecclesiae Anglicanae, ed. T. Duffus Hardy "
                    "(Oxford: University Press, 1854), 3 vols.",
        "copyright": "public domain (published 1854)",
        "open_full_text": True,
        "parser": "leneve",
        # University of Toronto / Internet Archive scans, open, with _djvu.txt.
        "ia_ids": ["fastiecclesiaean01leneuoft",
                   "fastiecclesiaean02leneuoft",
                   "fastiecclesiaea03lene"],
        "covers": "English & Welsh cathedral dignitaries + prebendaries, to 1715.",
    },
    "emden_oxford": {
        "citation": "A.B. Emden, A Biographical Register of the University of "
                    "Oxford to A.D. 1500 (Oxford, 1957-59), 3 vols.",
        "copyright": "IN COPYRIGHT (1957-59)",
        "open_full_text": False,
        "parser": None,
        # Present on IA but access-restricted (borrow only); _djvu.txt 403s.
        "ia_ids": ["biographicalregi0001abem", "biographicalregi0002unse_i2o2",
                   "biographicalregi0003unse"],
        "covers": "Every known Oxford member to 1500 — the best per-cleric source, "
                  "but not redistributable/queryable. Manual look-up only.",
    },
    "emden_cambridge": {
        "citation": "A.B. Emden, A Biographical Register of the University of "
                    "Cambridge to 1500 (Cambridge, 1963).",
        "copyright": "IN COPYRIGHT (1963)",
        "open_full_text": False,
        "parser": None,
        "ia_ids": ["bwb_C0-BOH-651"],
        "covers": "Cambridge members to 1500. Access-restricted on IA. Manual only.",
    },
    "hop_commons_1386_1421": {
        "citation": "The History of Parliament: The House of Commons 1386-1421, "
                    "ed. J.S. Roskell, L. Clark, C. Rawcliffe (1992).",
        "copyright": "IN COPYRIGHT (1992); free to read online, not redistributable",
        "open_full_text": False,
        "parser": None,
        "url": "https://www.historyofparliamentonline.org/volume/1386-1421",
        "covers": "MPs / lay office-holders 1386-1421. Site is bot-walled to curl "
                  "(HTTP 401); use a browser manually.",
    },
    "foster_alumni_oxonienses": {
        "citation": "J. Foster, Alumni Oxonienses ... 1500-1714 (Oxford, 1891-92), "
                    "4 vols (early series).",
        "copyright": "public domain (1891-92)",
        "open_full_text": True,
        "parser": None,   # parseable, but out of period — not wired for matching
        "ia_ids": ["alumnioxoniensi01fostgoog", "alumnioxoniense00fostgoog"],
        "covers": "Oxford members 1500-1714 — begins after the rolls end; ~no overlap.",
    },
}

# ---------------------------------------------------------------------------
# Office vocabulary shared by both sides of the match.
# ---------------------------------------------------------------------------
# canonical dignity  ->  the tokens (singular) that denote it in titles/headwords
_DIGNITY_SYNONYMS = {
    "archbishop": {"archbishop"},
    "bishop": {"bishop"},
    "dean": {"dean"},
    "precentor": {"precentor", "chanter"},
    "chancellor": {"chancellor"},
    "treasurer": {"treasurer"},
    "archdeacon": {"archdeacon"},
    # Le Neve files secular canons under their prebend as "PREBENDARIES OF …";
    # our titles call the same men "canon". Treat the two as one dignity.
    "canon": {"canon", "prebendary", "prebend"},
    "provost": {"provost"},
    "subdean": {"subdean"},
    "prior": {"prior"},
    "abbot": {"abbot"},
    "master": {"master", "warden", "keeper"},
}
_TOKEN_TO_DIGNITY = {tok: dig for dig, toks in _DIGNITY_SYNONYMS.items() for tok in toks}
_DIGNITY_PATTERN = "|".join(sorted(_TOKEN_TO_DIGNITY, key=len, reverse=True))
# "<dignity> of <Place>" inside a headword note clause (clean-OCR, self-labelling).
_NOTE_OFFICE_RE = re.compile(
    rf"\b({_DIGNITY_PATTERN})s?\s+of\s+([A-Z][A-Za-z'.\- ]{{2,30}})", re.I)
# a section header: "ARCHDEACONS OF LINCOLN" / bare "DEANS." running head.
_HEADER_RE = re.compile(
    rf"^\s*({_DIGNITY_PATTERN.upper()}|{_DIGNITY_PATTERN})S?\b\.?\s*(OF\s+([A-Z][A-Za-z'.\- ]{{2,30}}))?",
    re.I)
# a holder line: leading event year (500-1750) then a capitalised name.
_HOLDER_RE = re.compile(r"^\s*(1[0-7]\d\d|[5-9]\d\d|1[0-4]\d\d)\s+([A-Z].{2,})")

# Place-key synonyms: Latin see-forms & spelling variants Le Neve uses -> our form.
_PLACE_SYNONYMS = {
    "winton": "winchester", "sarum": "salisbury", "ebor": "york",
    "cantuar": "canterbury", "dunelm": "durham", "exon": "exeter",
    "cicestr": "chichester", "cicester": "chichester", "menev": "st davids",
    "roffen": "rochester", "wigorn": "worcester", "elien": "ely",
    "herford": "hereford", "oxon": "oxford", "karliol": "carlisle",
    "cariol": "carlisle", "lich": "lichfield", "coventr": "coventry",
    "landaff": "llandaff", "llandaf": "llandaff", "norwic": "norwich",
    "cestr": "chester", "assaven": "st asaph", "bangor": "bangor",
}
_STOPWORDS_PLACE = {"the", "st", "saint", "blessed", "holy"}


def _place_key(place: str | None) -> str:
    """Normalise a place so 'St. Paul's', 'St Pauls', 'ST. PAUL'S' all agree.
    Lower-cased, punctuation stripped, possessive 's dropped, stopwords removed."""
    if not place:
        return ""
    p = re.sub(r"[^a-z ]", " ", place.lower())
    p = re.sub(r"\b(\w+?)'?s\b", r"\1", p)                 # possessive/plural s
    toks = [t for t in p.split() if t and t not in _STOPWORDS_PLACE]
    toks = [_PLACE_SYNONYMS.get(t, t) for t in toks]
    # collapse "st davids" -> keep both tokens joined for a stable key
    return " ".join(_PLACE_SYNONYMS.get(t, t) for t in toks).strip()


# ---------------------------------------------------------------------------
# Small pure helpers (name distance, year extraction). Unit-testable.
# ---------------------------------------------------------------------------

def _lev(a: str, b: str) -> int:
    """Levenshtein distance — tiny DP, no deps. For short OCR-noisy name tokens."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


_year = year_of   # shared parser (etl.dates)


_PARTICLES = MATCH_STOP_TOKENS


def _split_name(name: str) -> tuple[str, list[str]]:
    """(forename, [surname tokens]) with particles dropped. Robust to OCR case."""
    toks = [t for t in re.findall(r"[A-Za-z]+", name or "")]
    if not toks:
        return "", []
    fore = toks[0]
    tail = [t for t in toks[1:] if t.lower() not in _PARTICLES]
    return fore, tail


# ---------------------------------------------------------------------------
# Our-people preparation
# ---------------------------------------------------------------------------
_FORENAME_LA = {
    "willelmus": "william", "galfridus": "geoffrey", "radulphus": "ralph",
    "johannes": "john", "henricus": "henry", "ricardus": "richard",
    "rogerus": "roger", "robertus": "robert", "hugo": "hugh",
    "gilbertus": "gilbert", "walterus": "walter", "nicholaus": "nicholas",
    "thomas": "thomas", "philippus": "philip", "petrus": "peter",
}


def person_name_keys(person: dict) -> tuple[set[str], set[str]]:
    """Forename keys and surname (skeleton) keys for a person, de-Latinised."""
    name = person.get("display_name") or person.get("canonical_name") or ""
    fore_raw = (person.get("forename") or _split_name(name)[0] or "").lower()
    fore_raw = _FORENAME_LA.get(fore_raw, fore_raw)
    fore_keys = {normalize_token(fore_raw)} if fore_raw else set()

    sur_keys: set[str] = set()
    surname = person.get("surname") or " ".join(_split_name(name)[1])
    for tok in re.findall(r"[A-Za-z]+", surname or ""):
        if tok.lower() not in _PARTICLES:
            sur_keys.add(skeleton(tok))
    # de-Latinised full-name forms give us vernacular surname tokens too
    for form in de_latinize(name):
        _, tail = _split_name(form)
        if tail:
            sur_keys.add(skeleton(tail[-1]))
            if len(tail) > 1:
                sur_keys.add(skeleton("".join(tail)))
    return {k for k in fore_keys if k}, {k for k in sur_keys if k}


def person_offices(person: dict) -> list[tuple[str, str]]:
    """(dignity, place_key) pairs from the ';'-joined titles. place_key '' = no place."""
    out: list[tuple[str, str]] = []
    seen = set()
    for raw in re.split(r"[;]", person.get("titles") or ""):
        raw = raw.strip()
        if not raw:
            continue
        low = raw.lower()
        dignity = None
        for tok, dig in _TOKEN_TO_DIGNITY.items():
            if re.search(rf"\b{re.escape(tok)}\b", low):
                dignity = dig
                break
        if not dignity:
            continue
        m = re.search(r"\bof\s+(.+)$", raw, re.I)
        place = _place_key(m.group(1)) if m else ""
        key = (dignity, place)
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def is_clergy_target(person: dict) -> bool:
    """Focus set: religious flag, or any ecclesiastical office in the titles."""
    if person.get("is_religious"):
        return True
    return any(dig in {"archbishop", "bishop", "dean", "precentor", "chancellor",
                       "treasurer", "archdeacon", "canon", "provost", "subdean",
                       "prior", "abbot", "master"}
               for dig, _ in person_offices(person))


# ---------------------------------------------------------------------------
# Register acquisition (network -> curl -> cache) and parsing
# ---------------------------------------------------------------------------

def fetch_djvu(ia_id: str, cache_dir: str) -> str:
    """Return the ABBYY `_djvu.txt` for an IA item, cached. curl (SSL-safe)."""
    os.makedirs(cache_dir, exist_ok=True)
    cp = os.path.join(cache_dir, ia_id + "_djvu.txt")
    if os.path.exists(cp) and os.path.getsize(cp) > 1000:
        return open(cp, encoding="utf-8", errors="replace").read()
    url = ia_djvu_text(ia_id)
    for attempt in range(3):
        txt = net.curl_text(url, timeout=120)
        if txt and len(txt) > 1000 and "<html" not in txt[:200].lower():
            open(cp, "w", encoding="utf-8").write(txt)
            return txt
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"could not fetch {ia_id} (access-restricted or offline?)")


# a headword = one dated holder line, with the offices we could attach to it.
#   {year, name, forename, sur_skel[], offices[(dignity,place_key)], line, ia_id}

def parse_leneve(text: str, ia_id: str) -> list[dict]:
    """Parse a Le Neve `_djvu.txt` volume into dated holder headwords.

    State machine over lines: section headers set the current (dignity, place)
    and the enclosing cathedral `see`; a year-led line is a holder whose offices
    are the section context UNION whatever the note clause self-labels. Footnote
    lines (small leading numbers, no capitalised name) are ignored by _HOLDER_RE.
    Only the holder's own line is used for the note clause (joining continuations
    pulls in interleaved footnote Latin), which trades a little recall for
    precision — a deliberate, documented choice.
    """
    headwords: list[dict] = []
    cur_dignity = ""
    cur_place = ""       # place from the most recent "<DIGNITY> OF <place>" header
    cur_see = ""         # enclosing cathedral, from bishop/archbishop context
    for line in text.splitlines():
        hm = _HEADER_RE.match(line)
        if hm and (line.strip().isupper() or line.strip().endswith(".")) and not _HOLDER_RE.match(line):
            dig_tok = hm.group(1).lower()
            cur_dignity = _TOKEN_TO_DIGNITY.get(dig_tok, cur_dignity)
            if hm.group(3):
                cur_place = _place_key(hm.group(3))
                if cur_dignity in ("bishop", "archbishop") and cur_place:
                    cur_see = cur_place
            continue

        m = _HOLDER_RE.match(line)
        if not m:
            continue
        year = int(m.group(1))
        rest = m.group(2)
        # name = leading run up to the first comma or the first office/verb clause
        name = re.split(r",|\bwas\b|\bwho\b|\bthe\b|\ba\s+(?:canon|prebend)", rest, 1)[0]
        fore, tail = _split_name(name)
        if not fore or not tail:
            continue
        sur_skel = [skeleton(t) for t in tail if skeleton(t)]

        offices: set[tuple[str, str]] = set()
        # section context
        if cur_dignity:
            if cur_dignity == "archdeacon":
                offices.add(("archdeacon", cur_place))
                if cur_see:
                    offices.add(("archdeacon", cur_see))
            elif cur_dignity in ("bishop", "archbishop"):
                offices.add((cur_dignity, cur_place or cur_see))
            else:                      # dean/precentor/chancellor/treasurer/canon…
                offices.add((cur_dignity, cur_see or cur_place))
        # note-clause self-labelling (clean OCR), e.g. "dean of Lincoln"
        for om in _NOTE_OFFICE_RE.finditer(rest):
            dig = _TOKEN_TO_DIGNITY.get(om.group(1).lower())
            if dig:
                offices.add((dig, _place_key(om.group(2))))

        headwords.append({
            "year": year,
            "name": re.sub(r"\s+", " ", name).strip(),
            "forename": normalize_token(fore),
            "sur_skel": sur_skel,
            "offices": sorted(o for o in offices if o[0]),
            "line": re.sub(r"\s+", " ", line).strip()[:200],
            "ia_id": ia_id,
        })
    return headwords


# ---------------------------------------------------------------------------
# Matching + scoring
# ---------------------------------------------------------------------------
WIDE_WINDOW = 90          # years; wider => "conflation envelope", date signal weak
DATE_SLACK = 6            # years of grace on each side of the attestation window


def _name_compatible(fore_keys, sur_keys, hw) -> tuple[bool, str]:
    """Forename AND surname both plausibly equal (OCR-tolerant)."""
    fore_ok = any(fk == hw["forename"] or _lev(fk, hw["forename"]) <= 2
                  for fk in fore_keys) if fore_keys and hw["forename"] else False
    sur_ok = False
    for sk in sur_keys:
        for hs in hw["sur_skel"]:
            if sk == hs or _lev(sk, hs) <= 1:
                sur_ok = True
                break
        if sur_ok:
            break
    if fore_ok and sur_ok:
        return True, "forename+surname"
    return False, ""


def match_person(person: dict, headwords: list[dict]) -> list[dict]:
    """Grade every headword against one person; return emitted candidate rows."""
    fore_keys, sur_keys = person_name_keys(person)
    if not fore_keys or not sur_keys:
        return []
    offices = person_offices(person)
    dmin, dmax = _year(person.get("date_min")), _year(person.get("date_max"))
    window = (dmax - dmin) if (dmin and dmax) else None
    wide = window is not None and window > WIDE_WINDOW

    rows = []
    for hw in headwords:
        name_ok, name_basis = _name_compatible(fore_keys, sur_keys, hw)
        if not name_ok:
            continue

        # office corroboration
        dignity_ok = place_ok = False
        matched_office = ""
        for (pdig, pplace) in offices:
            for (hdig, hplace) in hw["offices"]:
                if pdig == hdig:
                    dignity_ok = True
                    if pplace and hplace and pplace == hplace:
                        place_ok = True
                        matched_office = f"{pdig} of {pplace}"
                    elif not matched_office:
                        matched_office = pdig
        # date corroboration
        date_ok = (dmin is not None and dmax is not None
                   and dmin - DATE_SLACK <= hw["year"] <= dmax + DATE_SLACK)

        tier = _tier(name_ok, dignity_ok, place_ok, date_ok)
        if tier is None:
            continue

        evidence = {
            "name": name_basis,
            "dignity_match": dignity_ok,
            "place_match": place_ok,
            "office_matched": matched_office,
            "register_year": hw["year"],
            "attestation_window": (f"{dmin}-{dmax}" if dmin and dmax else None),
            "year_in_window": date_ok,
            "wide_window_weak_date": bool(wide and date_ok),
        }
        rows.append({
            "our_person": {
                "id": person.get("id"),
                "name": person.get("display_name") or person.get("canonical_name"),
                "floruit": (f"{dmin}-{dmax}" if dmin and dmax else None),
                "titles": person.get("titles"),
                "is_religious": bool(person.get("is_religious")),
                "n_entries": person.get("n_entries") or person.get("entry_count"),
            },
            "register": {
                "key": "leneve",
                "citation": REGISTERS["leneve"]["citation"],
                "ia_id": hw["ia_id"],
                "source_url": ia_details(hw['ia_id']),
            },
            "register_headword": {
                "year": hw["year"],
                "name": hw["name"],
                "offices": [f"{d} of {p}" if p else d for d, p in hw["offices"]],
                "line": hw["line"],
            },
            "match_evidence": evidence,
            "confidence": tier,
        })
    return _resolve_ambiguity(rows)


def _tier(name_ok, dignity_ok, place_ok, date_ok) -> str | None:
    """Conservative tiers — name alone is never enough (see module docstring)."""
    if not name_ok:
        return None
    if dignity_ok and place_ok and date_ok:
        return "confirmed"
    if dignity_ok and (place_ok or date_ok):
        return "probable"
    if date_ok and (dignity_ok or place_ok):
        return "possible"
    return None


_TIER_RANK = {"confirmed": 3, "probable": 2, "possible": 1}


def _resolve_ambiguity(rows: list[dict]) -> list[dict]:
    """"Never crown one": if several headwords tie at the person's best tier,
    keep them all but mark them ambiguous so a reviewer decides. De-duplicate
    identical (year, headword-name) rows first."""
    if not rows:
        return rows
    uniq = {}
    for r in rows:
        k = (r["register_headword"]["year"], r["register_headword"]["name"])
        if k not in uniq or _TIER_RANK[r["confidence"]] > _TIER_RANK[uniq[k]["confidence"]]:
            uniq[k] = r
    rows = list(uniq.values())
    best = max(_TIER_RANK[r["confidence"]] for r in rows)
    top = [r for r in rows if _TIER_RANK[r["confidence"]] == best]
    if len(top) > 1:
        for r in top:
            r["match_evidence"]["ambiguous_same_tier"] = len(top)
    return sorted(rows, key=lambda r: (-_TIER_RANK[r["confidence"]], r["register_headword"]["year"]))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def load_persons(persons_path: str | None, db_path: str | None) -> list[dict]:
    if persons_path:
        return json.load(open(persons_path, encoding="utf-8"))
    if db_path:
        from etl import db
        conn = db.connect(db_path, readonly=True)
        rows = conn.execute(
            "SELECT id, canonical_name, display_name, forename, surname, titles,"
            " date_min, date_max, is_religious, n_entries, entry_count FROM persons"
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    raise SystemExit("need --persons <json> or --db <sqlite>")


def build_register(register: str, cache_dir: str) -> list[dict]:
    reg = REGISTERS[register]
    if not reg.get("open_full_text") or not reg.get("parser"):
        raise SystemExit(f"register '{register}' is not open full text "
                         f"({reg['copyright']}) — cannot auto-match.")
    parser = {"leneve": parse_leneve}[reg["parser"]]
    headwords: list[dict] = []
    for ia_id in reg["ia_ids"]:
        text = fetch_djvu(ia_id, cache_dir)
        hw = parser(text, ia_id)
        print(f"  {ia_id}: {len(hw)} headwords", file=sys.stderr)
        headwords.extend(hw)
    return headwords


def ensure_schema(conn) -> None:
    conn.executescript(
        "CREATE TABLE IF NOT EXISTS person_biography ("
        " person_id INTEGER, register TEXT, headword_name TEXT, offices TEXT,"
        " register_year INTEGER, source_url TEXT, confidence TEXT, register_line TEXT,"
        " ambiguous INTEGER DEFAULT 0,"
        " PRIMARY KEY (person_id, register, headword_name, register_year));"
        "CREATE INDEX IF NOT EXISTS ix_person_biography_person"
        " ON person_biography(person_id);")


def apply_matches(db_path: str, results: list[dict], register: str) -> int:
    """Write reviewed cross-ref rows into person_biography (idempotent per register).
    busy_timeout waits out the OCR batches' ingest locks."""
    import sqlite3
    conn = db.connect(db_path)
    ensure_schema(conn)
    conn.execute("DELETE FROM person_biography WHERE register = ?", (register,))
    n = 0
    for r in results:
        pid = r["our_person"].get("id")
        hw = r["register_headword"]
        if pid is None:
            continue
        conn.execute(
            "INSERT OR REPLACE INTO person_biography (person_id, register, headword_name,"
            " offices, register_year, source_url, confidence, register_line, ambiguous)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (pid, register, hw["name"], "; ".join(hw["offices"]), hw["year"],
             r["register"]["source_url"], r["confidence"], hw["line"],
             int(r["match_evidence"].get("ambiguous_same_tier", 0) or 0)))
        n += 1
    conn.commit()
    conn.close()
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.biography", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--persons", help="JSON list of person dicts")
    ap.add_argument("--db", help="rolls sqlite (read-only) instead of --persons")
    ap.add_argument("--register", default="leneve", choices=sorted(REGISTERS))
    ap.add_argument("--cache", default="data/biography_cache",
                    help="register _djvu.txt cache dir")
    ap.add_argument("--out", default=None, help="write candidate rows as JSON here")
    ap.add_argument("--limit", type=int, default=0, help="cap persons processed (0=all)")
    ap.add_argument("--min-tier", default="possible",
                    choices=["confirmed", "probable", "possible"])
    ap.add_argument("--all-people", action="store_true",
                    help="match every person, not just clergy/office-holders")
    ap.add_argument("--apply", metavar="DB",
                    help="write the matches into person_biography in this DB")
    args = ap.parse_args(argv)

    reg = REGISTERS[args.register]
    if not reg.get("open_full_text"):
        print(f"register '{args.register}': {reg['copyright']}\n  {reg['citation']}\n"
              f"  -> {reg['covers']}", file=sys.stderr)
        return 2

    print(f"building register '{args.register}' …", file=sys.stderr)
    headwords = build_register(args.register, args.cache)
    print(f"  total {len(headwords)} dated headwords", file=sys.stderr)

    persons = load_persons(args.persons, args.db)
    if not args.all_people:
        persons = [p for p in persons if is_clergy_target(p)]
    if args.limit:
        persons = persons[:args.limit]
    print(f"matching {len(persons)} people …", file=sys.stderr)

    floor = _TIER_RANK[args.min_tier]
    results, tiers = [], {"confirmed": 0, "probable": 0, "possible": 0}
    people_hit = 0
    for p in persons:
        rows = [r for r in match_person(p, headwords)
                if _TIER_RANK[r["confidence"]] >= floor]
        if rows:
            people_hit += 1
        for r in rows:
            tiers[r["confidence"]] += 1
            results.append(r)

    print(f"\n{people_hit} people matched; {len(results)} candidate rows", file=sys.stderr)
    for t in ("confirmed", "probable", "possible"):
        print(f"  {tiers[t]:5}  {t}", file=sys.stderr)

    if args.out:
        json.dump(results, open(args.out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        print(f"\nwrote {args.out}", file=sys.stderr)
    if args.apply:
        n = apply_matches(args.apply, results, args.register)
        print(f"applied {n} rows to person_biography in {args.apply}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
