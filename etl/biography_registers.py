#!/usr/bin/env python3
"""Extend the biographical cross-reference beyond the cathedral clergy.

`etl.biography` validates our rolls-people against **Le Neve's Fasti** - but Le
Neve only lists cathedral dignitaries + prebendaries (~8% of the corpus). This
companion module reaches the populations Le Neve omits and which actually
*dominate* the rolls:

  * the **lay magnates** (earls, barons: Despenser, Mortimer, Clare, Bohun …) -
    validated against **G.E. Cokayne, _The Complete Peerage_ (1st edn, 1887-98)**;
  * the **royal family** (kings, queens, princes) as a structured family tree -
    built from **Wikidata** (CC0), reached with `curl`;
  * the **parish clergy** (parson/rector/vicar of X) - validated against
    **Venn, _Alumni Cantabrigienses_, Part I (1922-27)**, whose coverage begins
    at "the earliest times" and so, unlike Foster's Oxford volumes, reaches the
    rolls;
  * the **Henry VII+ tail** (post-1485) - **Foster, _Alumni Oxonienses_**;
  * **heads of religious houses** + manorial descents - **Victoria County History**.

It is a *sibling* of `etl.biography`, deliberately NOT a rewrite: it reuses that
module's pure helpers (name-key derivation, place normalisation, the conservative
tiering + "never crown one" ambiguity rule, the curl+cache `_djvu.txt` fetch) so
the two share one matching doctrine. Everything is deterministic; no text is
generated; nothing is written to the DB. Network (register full text / Wikidata)
is fetched with `curl`, cached, because this machine's Python fails SSL verify
(the same lesson as `etl.reconcile` / `etl.biography`).

Nothing here is an authority. The printed index is this project's first entry
for connections; a register is enrichment layered on top, and where the two
disagree the index wins. That is why the output is a proposals CSV and not a
column in `persons`.

--------------------------------------------------------------------------------
WHICH REGISTERS, AND WHY (surveyed 2026-07-18; re-probed 2026-08-06)
--------------------------------------------------------------------------------
Same governing rule as `etl.biography`: a register is usable as *redistributable*
data only if **public domain** (pre-1928) AND has **open full text** we can fetch.

The 2026-08-06 re-probe (curl against archive.org/metadata, evidence in each
REGISTERS entry's `probed` field) settled three open questions:

  * the **Handbook of British Chronology** is NOT obtainable. All three copies on
    the Archive (1961 and 1986 editions) carry `access-restricted-item: true` and
    sit in the `inlibrary` collection, i.e. borrow-only; the 1st edn (1939) is
    equally in copyright. It stays a print/manual reference.
  * **Emden's Oxford register** is still borrow-only: the `_djvu.txt` is listed in
    item metadata but the download returns HTTP 401. Unchanged since July.
  * **Venn's _Alumni Cantabrigienses_ Part I** IS obtainable and IS in period.
    This is the find: Foster's Oxford volumes begin at 1500 and so miss the rolls
    entirely, but Venn Part I is "from the earliest times to 1751" and its four
    volumes (1922-27, public domain) are open on the Archive with `_djvu.txt` and
    no access restriction. It reaches the **parish clergy** (rector/vicar/parson
    of X), a population Le Neve omits by design and Cokayne never touches, and
    which the corpus is full of.

  1. **Cokayne, _The Complete Peerage_, 1st edn (London: George Bell, 1887-98),
     8 vols** - PUBLIC DOMAIN, open `_djvu.txt` on the Internet Archive. The
     authoritative succession of every English/Scottish/Irish peerage TITLE
     ("earl of Gloucester", "earl of Pembroke", "lord Roos" …), each a dated list
     of holders - a near-exact structural analogue of Le Neve, but for the lay
     magnates. This is the biggest single win: it validates the magnates the way
     Le Neve validates the clergy. **AVOID the 2nd ("new") edn (Gibbs et al.,
     1910-59, 13 vols) - IN COPYRIGHT.** Parser + matcher prototyped here.
  2. **Wikidata** (CC0) - the cleanest path to the royal family as *structured*
     genealogy: the Plantagenet/Lancaster/York/Tudor houses are fully covered with
     father (P22) / mother (P25) / spouse (P26) / child (P40) properties. Built
     into a king→queen→prince family tree here (nodes + edges). Preferred over
     Complete Peerage's royal entries because it is already relational.
  3. **Venn, _Alumni Cantabrigienses_, Part I: from the earliest times to 1751
     (Cambridge, 1922-27), 4 vols** - PUBLIC DOMAIN (pre-1928), open `_djvu.txt`
     on the Internet Archive, no access restriction. Each entry is a compact
     paragraph "SURNAME, FORENAME. <degrees>. R. of <parish>, <county>, <year>."
     so a medieval entry yields exactly the triple this project's doctrine wants:
     dignity, PLACE and YEAR, per benefice. Parsed and matched here (PART 3).
  4. **Foster, _Alumni Oxonienses ... 1500-1714_ (1891-92), 4 vols** - PUBLIC
     DOMAIN, open `_djvu.txt` on IA, but coverage begins **1500**: it only touches
     the post-1485 tail of the corpus, so overlap is thin. Registered + structure
     documented; a light parser is provided but it is NOT wired for auto-matching
     (out of period; matches Le Neve's own treatment of Foster). Venn, not Foster,
     is the university register that reaches the rolls.
  5. **Bishops' Registers** (diocesan institution registers, Canterbury & York
     Society / county record societies) - the *only* open path to the **parish
     clergy** Le Neve omits (rector/vicar of X). PD status is per-volume (the
     pre-1928 editions are PD; many are on IA). Surveyed + recommended; not
     prototyped (each edition's OCR layout differs, so a per-edition parser is a
     project in itself, and the Latin institution formulae are hard). Venn now
     covers part of this ground for Cambridge men.
  6. **Victoria County History** - older (pre-1928) volumes are PD and on IA. The
     "Houses of religious" sections carry lists of **priors/abbots**, and the
     topographical volumes carry **manorial descents**. Surveyed + recommended
     approach; not prototyped (VCH is prose, not a register, so extraction is NLP
     rather than parsing).
  7. **Handbook of British Chronology** (Powicke and Fryde) - NOT OBTAINABLE. See
     the re-probe note above: every Archive copy is borrow-only and every edition
     is in copyright. A link and a citation are fine; the text is not.
  8. **Emden, Oxford / Cambridge to 1500** - NOT OBTAINABLE (in copyright, HTTP
     401 on the text). The best per-cleric register for this period remains a
     manual look-up, recorded in `etl.biography.REGISTERS`.

--------------------------------------------------------------------------------
HOW THE PEERAGE MATCH WORKS
--------------------------------------------------------------------------------
Identical doctrine to `etl.biography`, with peerage RANK+TITLE substituted for
church DIGNITY+PLACE. For each Complete Peerage holder we parse
`(accession_year, name, offices)` where an office is a `(rank, title)` pair -
rank ∈ {earl, baron, duke, viscount, marquess, count}, title = the peerage's
place-name (Gloucester, Pembroke, Roos …) - drawn from BOTH the title headword
and the self-labelling "cr. Earl of X" clause. For each of our people we derive
the same OCR-tolerant name keys as `etl.biography` and the `(rank, title)` pairs
parsed from their `titles` ("earl of Gloucester", "lord of Glamorgan"). Tiers,
deliberately conservative (name alone never asserts a match):

  * **confirmed** - name-compatible AND rank AND title AND accession-in-window.
  * **probable** - name-compatible AND rank AND (title OR date), not both.
  * **possible** - name-compatible AND date-in-window AND (rank OR title).

The peerage title is a strong, specific signal (there is only ever one earl of
Gloucester at a time), so title+date agreement carries a match even when a name
is a spelling variant (Pembroke/Pembrok/Pembroch). When several holders tie at a
person's best tier they are ALL kept and flagged `ambiguous_same_tier` - the
"never crown one" rule inherited from `etl.reconcile` / `etl.biography`.

--------------------------------------------------------------------------------
HOW THE VENN (PARISH CLERGY) MATCH WORKS, AND ITS ONE EXTRA RULE
--------------------------------------------------------------------------------
The office vocabulary is DERIVED, not typed out. `office_vocabulary()` merges
`etl.biography`'s cathedral dignities (so both registers speak one vocabulary)
with the 72 office words the corpus's own `offices` table carries, which
`etl.offices` builds from the editors' printed index. Widening it is a matter of
the index learning a word, not of editing a list here, and both sides of the
match are read with the same map so they cannot drift apart. Only two things are
stated in this module, because nothing can supply them: Venn's four print
abbreviations (R., V., Preb., Adn.), and the single equivalence class that makes
parson, rector and vicar one benefice. That last is measured rather than
asserted: of the 2,259 parish places the index records with an incumbent, 113
appear under both parson and rector and 47 under both parson and vicar, the
first and third commonest title pairs on a shared place in the whole table.

Same three tiers again, with Venn's benefice standing in for the peerage title.
One deliberate tightening: **a Venn row is only emitted when the PARISH agrees.**
Le Neve's dignities (dean, archdeacon, treasurer) are rare and therefore
informative on their own; Venn's is "incumbent of a parish church", which 3,300
people in this corpus hold, so it identifies nobody by itself. The parish does:
one church has one incumbent at a time. Dropping every place-less Venn candidate
costs recall we could not have trusted anyway.

The date test is also weaker here than it looks, and the code says so. Parish
clergy sit in the widest conflation envelopes in the corpus (John Inge, "parson
of Wylkysby", is attested 1271 to 1416), so "register year falls in the window"
is nearly free. Those rows carry `wide_window_weak_date` into the proposals CSV
so a reviewer can see that the date agreed for free.

Register-vs-register, the three cover different populations and barely overlap:
Le Neve the cathedral dignitaries, Cokayne the lay magnates, Venn the parish
clergy. That is the point of running all three.

--------------------------------------------------------------------------------
MEASURED RELIABILITY (69 rows read back against the printed registers, 2026-08-06)
--------------------------------------------------------------------------------
Sampled and checked by hand: every Venn person, and ten confirmed plus ten
probable rows from each of Le Neve and Cokayne. Counting a row right only when
the register entry and the corpus record are the same man:

  * **confirmed**: 40 of 44 defensible, 1 outright wrong. Robert Burnell, Thomas
    Arundel, Gilbert de Clare, Marmaduke Lumley, John Alcock and William Alnwick
    all came back exactly right, and the register repeatedly repaired our OCR
    ("Thomas Mieleaing" is Thomas Milling, "Humphrey de Bohemia" is Humphrey de
    Bohun). The one clear failure was Robert de Burton matched to Robert Morton.
  * **probable**: 11 of 25 right. Not a tier to act on unread.

The failures share one shape: the office WORD agreed and the PLACE did not
("baron" but not "of Groby", "bishop" but not "of Hereford"), or the register
year fell outside the attestation window. Both are now stated in the note column
of every affected row rather than left for the reviewer to rediscover.

Five confirmed rows corroborated only PART of a person record: Thomas de Langton
(attested 1280-1485) really is the Thomas Langton whom Venn makes bishop of St
Davids in 1483, but that says nothing about whoever else is inside those 205
years. Those rows are the ones worth reading first, because they are evidence
for a split rather than a badge.

    # build the royal family tree from Wikidata:
    python3 -m etl.biography_registers royals --cache /tmp/bio_cache \\
        --out royal_genealogy_sample.json
    # match our people against the Complete Peerage:
    python3 -m etl.biography_registers peerage --persons persons_sample.json \\
        --cache /tmp/bio_cache --out peerage_crossref_sample.json
    # match our parish clergy against Venn:
    python3 -m etl.biography_registers venn --db data/rolls_ocr_demo.db \\
        --cache /tmp/bio_cache --out venn_crossref.json
    # all three open registers -> the reviewable proposals CSV:
    python3 -m etl.biography_registers crossref --db data/rolls_ocr_demo.db \\
        --cache /tmp/bio_cache
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time

# Make `python3 etl/biography_registers.py` work as well as `-m …`.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Reuse etl.biography's pure helpers so both modules share one matching doctrine.
# (etl.biography is committed; these names are its stable, unit-testable core.)
from etl.biography import (                                     # noqa: E402
    fetch_djvu, load_persons, person_name_keys, _place_key, _lev, _year,
    _split_name, _tier, _TIER_RANK, _resolve_ambiguity, WIDE_WINDOW, DATE_SLACK,
)
from etl.net import USER_AGENT, curl_json, curl_text            # noqa: E402
from etl.urls import WIKIDATA_SPARQL, ia_details, ia_download, ia_metadata as ia_metadata_url  # noqa: E402
from etl.phonetic import normalize_token, skeleton              # noqa: E402
from etl.reconcile import de_latinize                           # noqa: E402


# ---------------------------------------------------------------------------
# The (new) register survey, as data - mirrors etl.biography.REGISTERS.
# `open_full_text` gates automatic use; the rest documents the source.
# ---------------------------------------------------------------------------
REGISTERS: dict[str, dict] = {
    "complete_peerage": {
        "citation": "G.E. Cokayne, The Complete Peerage of England, Scotland, "
                    "Ireland, Great Britain and the United Kingdom, Extant, "
                    "Extinct, or Dormant, 1st edn (London: George Bell & Sons, "
                    "1887-1898), 8 vols.",
        "copyright": "public domain (1st edn, 1887-98)",
        "open_full_text": True,
        "parser": "complete_peerage",
        # 1st-edition volumes on the Internet Archive with _djvu.txt. These IDs
        # are resolved/verified at runtime by `discover_complete_peerage_ids`
        # (IA advancedsearch) and cached; the list below is the verified seed.
        # NB the 2nd ("new") edn (1910-59) is IN COPYRIGHT - never use it.
        "ia_ids": [],   # filled by discovery (see PEERAGE_IA_SEED / --discover)
        "covers": "Every English/Scottish/Irish peerage title (earldoms, "
                  "baronies, dukedoms) as a dated succession of holders - the "
                  "authoritative register of the lay magnates.",
    },
    "wikidata_royals": {
        "citation": "Wikidata (wikidata.org), CC0. Plantagenet/Lancaster/York/"
                    "Tudor royal family via P22/P25/P26/P40.",
        "copyright": "CC0 (public domain dedication)",
        "open_full_text": True,
        "parser": "wikidata_royals",
        "sparql": "https://query.wikidata.org/sparql",
        "covers": "The royal family (kings, queens consort, princes/princesses) "
                  "and their parent/child/spouse relationships, as a family tree.",
    },
    "venn_alumni_cantabrigienses": {
        "citation": "J. Venn and J.A. Venn, Alumni Cantabrigienses, Part I: from "
                    "the earliest times to 1751 (Cambridge: University Press, "
                    "1922-1927), 4 vols.",
        "copyright": "public domain (Part I, 1922-27)",
        "open_full_text": True,
        "parser": "venn",
        # Part I only. Part II (1752-1900) is out of period; its volumes are also
        # post-1928 and so not all public domain. Verified open (no
        # access-restricted-item) with a DjVuTXT file, 2026-08-06.
        "ia_ids": ["alumnicantabrigipt1vol1univiala",
                   "alumnicantabrigipt1vol2univiala",
                   "p1alumnicantabri03univuoft",
                   "p1alumnicantabri04univuoft"],
        "probed": "2026-08-06: archive.org/metadata shows no access-restricted-item "
                  "and a DjVuTXT file of 4.4-5.5 MB for each of the four Part I "
                  "volumes; all four fetched in full.",
        "covers": "Cambridge members from the earliest times to 1751, each with "
                  "their dated benefices. The only open register here that reaches "
                  "the PARISH clergy (rector/vicar/parson of X).",
    },
    "handbook_british_chronology": {
        "citation": "F.M. Powicke and E.B. Fryde (eds), Handbook of British "
                    "Chronology, 2nd edn (London: Royal Historical Society, 1961); "
                    "3rd edn, ed. E.B. Fryde et al. (1986).",
        "copyright": "IN COPYRIGHT (1st edn 1939, 2nd 1961, 3rd 1986)",
        "open_full_text": False,
        "parser": None,
        "ia_ids": ["handbookofbritis0000fred", "handbookofbritis0000fmet",
                   "handbookofbritis0000unse"],
        "probed": "2026-08-06: all three Archive copies return "
                  "access-restricted-item=true in the 'inlibrary' collection, "
                  "i.e. borrow-only. No edition is public domain.",
        "covers": "Office-holder lists (officers of state, bishops, dukes/earls) "
                  "that would suit this corpus well, but the text may not be "
                  "ingested. Cite it and link it; look it up by hand.",
    },
    "foster_alumni_oxonienses": {
        "citation": "J. Foster, Alumni Oxonienses: the Members of the University "
                    "of Oxford, 1500-1714 (Oxford: Parker, 1891-92), 4 vols.",
        "copyright": "public domain (1891-92)",
        "open_full_text": True,
        "parser": "foster",       # light parser provided; NOT auto-matched
        "auto_match": False,       # coverage starts 1500 - out of the rolls period
        "ia_ids": ["alumnioxoniensi01fostgoog", "alumnioxoniensi02fostgoog",
                   "alumnioxoniensi03fostgoog", "alumnioxoniensi04fostgoog"],
        "covers": "Oxford members 1500-1714. Only the post-1485 corpus tail; this "
                  "sample stops at 1399 (nil overlap). Registered for completeness.",
    },
    "bishops_registers": {
        "citation": "Diocesan Bishops' Registers, ed. Canterbury & York Society "
                    "and county record societies (various, late 19th-early 20th c.).",
        "copyright": "PER-VOLUME: pre-1928 editions are public domain",
        "open_full_text": True,          # for the PD volumes; per-volume check
        "parser": None,                  # surveyed, not prototyped (see report)
        "ia_ids": [],                    # resolved by discovery; many on IA
        "covers": "Episcopal institution registers - the ONLY open route to the "
                  "PARISH clergy (rector/vicar of X) that Le Neve omits. Each "
                  "edition's OCR layout + Latin formulae differ; per-edition work.",
    },
    "victoria_county_history": {
        "citation": "The Victoria History of the Counties of England (London, "
                    "1900- ). Older volumes (pre-1928) are public domain.",
        "copyright": "PER-VOLUME: pre-1928 volumes are public domain",
        "open_full_text": True,          # for the PD volumes
        "parser": None,                  # surveyed, not prototyped (prose, not a register)
        "ia_ids": [],                    # resolved by discovery; many on IA
        "covers": "'Houses of religious' lists (priors/abbots) + manorial "
                  "descents. Prose, not a register - extraction is NLP, not "
                  "parsing. Recommended as a targeted, per-county effort.",
    },
}

# Verified 1st-edition Complete Peerage IA identifiers (the "cokahrish" scans are
# each catalogued "The Complete Peerage (Edition 1, Volume N)", 1887-1896). The
# file basename inside each item is NOT the identifier (it is "TN-313027_N…"), so
# they are fetched via metadata (see `fetch_djvu_any`). Discovery confirms/extends
# this at runtime. CRITICAL: the "completepeerageo…coka" ids (note the 'o', dated
# 1910+) are the 2nd ("new") edition and are IN COPYRIGHT - never use them.
PEERAGE_IA_SEED: list[str] = [
    "completepeerage01cokahrish", "completepeerage02cokahrish",
    "completepeerage03cokahrish", "completepeerage04cokahrish",
    "completepeerage05cokahrish", "completepeerage06cokahrish",
    "completepeerage07cokahrish",
    # Volume VIII (U-Z, 1898) really is absent from the cokahrish set, but it is
    # on the Archive under a Google/Bavarian identifier that no `completepeerage*`
    # query can reach, which is why it was long recorded as missing. Verified
    # 2026-08-06: open, contents run UFFINGTON to ZOUCHE, 103 holder headwords.
    # It carries Ufford, Ulster, Umfravill and Zouche, all rolls peerages.
    "bub_gb_LycwAAAAYAAJ",
]


# ===========================================================================
# PART 1 - THE COMPLETE PEERAGE (lay magnates)
# ===========================================================================
# Peerage rank vocabulary. Canonical rank -> tokens that denote it. Feminine and
# spelling variants fold onto the masculine rank (the peerage TITLE is what a
# match keys on, not the holder's sex): countess->earl, duchess->duke. "lord"
# and "baron" are treated as one rank - in Cokayne a "Lord X" IS a barony, and
# our rolls call the same men "lord of X".
_RANK_SYNONYMS = {
    "duke":     {"duke", "duchess"},
    "marquess": {"marquess", "marquis", "marchioness"},
    "earl":     {"earl", "countess", "count", "comital"},
    "viscount": {"viscount", "viscountess"},
    "baron":    {"baron", "baroness", "lord", "lady"},
}
# rank NOUNS that head a creation block ("Earldom.", "BARONY OF X", "Dukedom")
_RANK_NOUN = {
    "earldom": "earl", "barony": "baron", "dukedom": "duke",
    "viscountcy": "viscount", "viscounty": "viscount",
    "marquessate": "marquess", "marquisate": "marquess",
}
_TOKEN_TO_RANK = {tok: rank for rank, toks in _RANK_SYNONYMS.items() for tok in toks}
_RANK_PATTERN = "|".join(sorted(_TOKEN_TO_RANK, key=len, reverse=True))
# "<Rank> of <Place>" self-labelling clause inside a Cokayne entry (clean type),
# e.g. "cr. Earl of Gloucester", "Baron Roos of Hamlake". The place runs to the
# first comma / clause break.
_PEER_OFFICE_RE = re.compile(
    rf"\b({_RANK_PATTERN})s?\s+(?:of\s+)?([A-Z][A-Za-z'.\- ]{{2,28}})", re.I)
# A Complete Peerage holder line (verified against the 1st edn OCR): a REQUIRED
# leading ordinal (Roman "V." - Cokayne numbers successive holders - or an OCR'd
# arabic), then an accession year (1000-1599), then an OPTIONAL second (arabic)
# ordinal, then the name. Requiring the leading ordinal is the precision filter
# that separates holders from the many prose lines that also cite a year.
# e.g. "V. 1383. 5. William (Dacre), Lord Dacre, s. and h., …"
_PEER_HOLDER_RE = re.compile(
    r'^\s*(?:[IVXLCM]{1,7}|\d{1,3})\.\s+(1[0-5]\d\d)\b[.,]?\s*(?:\d{1,3}[.,]\s+)?(.{3,})')
# An ALL-CAPS title headword that opens a peerage's block ("GLOUCESTER", "ROOS",
# "PEMBROKE"). Rank comes from the block's holder clauses. 2-22 letters, allowing
# an internal space ("ST. JOHN") and an apostrophe.
_PEER_TITLE_RE = re.compile(r"^\s*([A-Z][A-Z'.\- ]{2,26})\s*$")
# Ranks as they appear in a Cokayne sub-heading, e.g. "EARLS OF GLOUCESTER".
_PEER_HEADER_RE = re.compile(
    rf"^\s*({_RANK_PATTERN.upper()})S?\s+OF\s+([A-Z][A-Za-z'.\- ]{{2,28}})", re.I)

# Words that look like ALL-CAPS titles but are not peerage headwords - skip them
# so the running heads / editorial matter don't pollute the title context.
_PEER_TITLE_STOP = {
    "THE", "AND", "OF", "SEE", "NOTE", "NOTES", "VOL", "CHAP", "APPENDIX",
    "CONTENTS", "INDEX", "PREFACE", "ERRATA", "COMPLETE", "PEERAGE", "ENGLAND",
    "SCOTLAND", "IRELAND", "CREATION", "CREATIONS", "BARONY", "EARLDOM",
    "DUKEDOM", "VISCOUNTCY", "MARQUESSATE", "ABEYANCE", "EXTINCT", "DORMANT",
}


# Skeleton tokens that are never a distinctive title (fillers that can appear
# after "of" in a peerage designation). Kept short - the rank+name gate does
# most of the work; this only stops a filler word from faking a title agreement.
_TITLE_TOKEN_STOP = {skeleton(w) for w in
                     ("and", "his", "her", "the", "other", "county", "castle",
                      "town", "manor")}


def _title_tokens(place: str | None) -> tuple[str, ...]:
    """Skeleton token SET for a peerage title designation, tolerant of the rolls'
    spelling variants AND of family-vs-seat naming. 'Pembroke'/'Pembrok'/
    'Penbruch' -> ('pembrk',); 'Ros of Hamlake' -> ('ros','hamlk'); 'Gloucester
    and Hertford' -> ('glosstr','hertfrd'). Matching is by set intersection, so
    our 'lord of Hamelak' (the seat) meets Cokayne's 'Roos of Hamlake' on
    'hamlk'."""
    if not place:
        return ()
    p = _place_key(place)                 # reuse etl.biography place cleaner
    toks = []
    for w in p.split():
        s = skeleton(w)
        if s and len(s) >= 3 and s not in _TITLE_TOKEN_STOP:
            toks.append(s)
    return tuple(dict.fromkeys(toks))     # dedup, order-stable


def person_peerage_offices(person: dict) -> list[tuple[str, tuple[str, ...]]]:
    """(rank, title_tokens) pairs from a person's ';'-joined titles.

    'earl of Gloucester' -> ('earl',('glosstr',)); 'lord of Glamorgan' ->
    ('baron',('glamorgn',)); 'duke of Brittany' -> ('duke',('britani',)). A bare
    'knight'/'lord' with no place yields nothing (no title to test)."""
    out: list[tuple[str, tuple[str, ...]]] = []
    seen = set()
    for raw in re.split(r"[;]", person.get("titles") or ""):
        raw = raw.strip()
        if not raw:
            continue
        low = raw.lower()
        rank = None
        for tok, rk in _TOKEN_TO_RANK.items():
            if re.search(rf"\b{re.escape(tok)}\b", low):
                rank = rk
                break
        if not rank:
            continue
        m = re.search(r"\bof\s+(.+)$", raw, re.I)
        if not m:
            continue                      # no place = no peerage title to test
        toks = _title_tokens(m.group(1))
        if not toks:
            continue
        key = (rank, toks)
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def is_peerage_target(person: dict) -> bool:
    """Focus set: anyone whose titles carry a peerage rank WITH a place."""
    return bool(person_peerage_offices(person))


def discover_complete_peerage_ids(cache_dir: str) -> list[str]:
    """Resolve the 1st-edn Complete Peerage IA identifiers (advancedsearch, curl,
    cached). 1st edn only (1887-1900): the 1910+ "new edition" is in copyright and
    is filtered out by BOTH the year AND the identifier shape (…o…coka).

    The verified seed is always unioned in, on the cached path as well as the
    live one. A list discovered before a volume was added to the seed would
    otherwise keep excluding it for as long as the cache file survived, which is
    a silent coverage hole rather than a visible failure."""
    os.makedirs(cache_dir, exist_ok=True)
    cp = os.path.join(cache_dir, "complete_peerage_ids.json")
    if os.path.exists(cp):
        try:
            ids = json.load(open(cp, encoding="utf-8"))
            if ids:
                return sorted(set(ids) | set(PEERAGE_IA_SEED))
        except Exception:
            pass
    ids: list[str] = []
    query = 'identifier:completepeerage*cokahrish OR identifier:completepeerage*cokagoog'
    url = ("https://archive.org/advancedsearch.php?q=" + _url(query) +
           "&fl%5B%5D=identifier&fl%5B%5D=year&rows=100&output=json")
    data = _curl_json(url)
    for doc in (data.get("response", {}) or {}).get("docs", []):
        yr = _year(doc.get("year"))
        ident = doc["identifier"]
        # 1st edn only: 1887-1900, and never the 2nd-edn "…o…coka" ids.
        if "cokahrish" in ident or (yr and 1885 <= yr <= 1900 and "peerageo" not in ident):
            ids.append(ident)
    # Union, not replacement: the seed holds volumes the `completepeerage*` query
    # cannot see (vol VIII is filed under a Google identifier), so a successful
    # discovery must not be allowed to drop them.
    ids = sorted(set(ids) | set(PEERAGE_IA_SEED))
    if data:
        json.dump(ids, open(cp, "w", encoding="utf-8"))
    return ids


def _ia_metadata(ia_id: str, cache_dir: str) -> dict:
    """IA item metadata (files list etc.), via the shared cached fetcher."""
    cp = os.path.join(cache_dir, ia_id + "_meta.json")
    return curl_json(ia_metadata_url(ia_id), cache_path=cp, timeout=60, retries=4)


def fetch_djvu_any(ia_id: str, cache_dir: str) -> str:
    """Return an IA item's `_djvu.txt`, resolving the REAL file basename via
    metadata when it differs from the identifier (Cokayne's scans are stored as
    'TN-313027_N_djvu.txt', so the `{id}/{id}_djvu.txt` pattern 302s to nothing).
    Cached under `{id}_djvu.txt`. curl + `-L` (SSL-safe, follows the data-node
    redirect)."""
    cp = os.path.join(cache_dir, ia_id + "_djvu.txt")
    if os.path.exists(cp) and os.path.getsize(cp) > 1000:
        return open(cp, encoding="utf-8", errors="replace").read()
    # 1) the simple pattern (works for Le Neve-style items)
    try:
        return fetch_djvu(ia_id, cache_dir)
    except Exception:
        pass
    # 2) resolve the DjVuTXT file name from metadata
    md = _ia_metadata(ia_id, cache_dir)
    fname = None
    for f in md.get("files", []):
        if f.get("format") == "DjVuTXT" or f.get("name", "").endswith("_djvu.txt"):
            fname = f["name"]
            break
    if not fname:
        raise RuntimeError(f"{ia_id}: no _djvu.txt in metadata (access-restricted?)")
    os.makedirs(cache_dir, exist_ok=True)
    txt = curl_text(ia_download(ia_id, fname), timeout=180, retries=3)
    if txt and len(txt) > 1000 and "<html" not in txt[:200].lower():
        open(cp, "w", encoding="utf-8").write(txt)
        return txt
    raise RuntimeError(f"{ia_id}: could not fetch {fname}")


# a peerage headword mirrors a Le Neve headword:
#   {year, name, forename, sur_skel[], offices[(rank,title_key)], line, ia_id}

def _clause_offices(text: str) -> list[tuple[str, tuple[str, ...]]]:
    """All (rank, title_tokens) from '<Rank> [words] of <Place>' clauses in a
    holder's own text - Cokayne restates the title for each holder, so this is
    the reliable per-holder signal (immune to cross-block context bleed)."""
    out = []
    for om in _PEER_OFFICE_RE.finditer(text):
        rk = _TOKEN_TO_RANK.get(om.group(1).lower())
        if not rk:
            continue
        toks = _title_tokens(om.group(2))
        if toks:
            out.append((rk, toks))
    return out


def parse_complete_peerage(text: str, ia_id: str) -> list[dict]:
    """Parse a Complete Peerage `_djvu.txt` volume into dated holder headwords.

    State machine, kin to `etl.biography.parse_leneve` but tuned to Cokayne:
      * an "EARLS OF <place>" sub-heading, or a bare ALL-CAPS title headword
        ("GLOUCESTER", "ROOS OF HAMLAKE"), opens a title block - a *new* title
        RESETS the fallback rank (so nothing bleeds from the previous peerage),
        while a repeat (running head, same tokens) keeps it;
      * each holder line (optional Roman ordinal, then an accession year, then a
        name) derives its offices PRIMARILY from the '<Rank> … of <Place>'
        clauses ON THAT LINE (reliable), falling back to the block context only
        when the line names no title of its own.
    Footnote/continuation lines fail _PEER_HOLDER_RE and are ignored - a
    precision-over-recall choice, same as the Le Neve parser.
    """
    headwords: list[dict] = []
    cur_rank = ""
    cur_tokens: tuple[str, ...] = ()
    for raw_line in text.splitlines():
        line = raw_line.rstrip()

        # (a) rank sub-heading "EARLS OF GLOUCESTER"
        hm = _PEER_HEADER_RE.match(line)
        if hm and not _PEER_HOLDER_RE.match(line):
            cur_rank = _TOKEN_TO_RANK.get(hm.group(1).lower(), cur_rank)
            cur_tokens = _title_tokens(hm.group(2))
            continue

        # (b) bare ALL-CAPS title headword ("GLOUCESTER", "ROOS OF HAMLAKE").
        tm = _PEER_TITLE_RE.match(line)
        if tm and not _PEER_HOLDER_RE.match(line):
            head = tm.group(1).strip()
            words = [w for w in head.replace(".", " ").split() if w != "OF"]
            if words and not any(w in _PEER_TITLE_STOP for w in words) \
                    and not any(w.lower() in _TOKEN_TO_RANK for w in words):
                new_tokens = _title_tokens(" ".join(words))
                if new_tokens and new_tokens != cur_tokens:
                    cur_tokens = new_tokens
                    cur_rank = ""         # new block: rank unknown until a clause
            continue

        # (c) holder line: (Roman)? YEAR NAME …
        m = _PEER_HOLDER_RE.match(line)
        if not m:
            continue
        year = int(m.group(1))
        rest = m.group(2)
        name = re.split(r",|\bwas\b|\bwho\b|\bs\.\s+and\s+h\.|\bcr\.\b|\bb\.\b|\bd\.\b",
                        rest, 1)[0]
        fore, tail = _split_name(name)
        if not fore or not tail:
            continue
        sur_skel = [skeleton(t) for t in tail if skeleton(t)]

        offices: list[tuple[str, tuple[str, ...]]] = _clause_offices(rest)
        if offices:
            # learn the block rank from the first clause (helps rank-less lines)
            cur_rank = offices[0][0]
            if not cur_tokens:
                cur_tokens = offices[0][1]
        elif cur_rank and cur_tokens:
            offices = [(cur_rank, cur_tokens)]     # fall back to block context
        if not offices:
            continue

        # de-duplicate (rank, tokens) offices, order-stable
        uniq, seen = [], set()
        for rk, toks in offices:
            key = (rk, toks)
            if key not in seen:
                seen.add(key)
                uniq.append((rk, toks))

        headwords.append({
            "year": year,
            "name": re.sub(r"\s+", " ", name).strip(),
            "forename": normalize_token(fore),
            "sur_skel": sur_skel,
            "offices": uniq,             # list of (rank, tokens_tuple)
            "line": re.sub(r"\s+", " ", line).strip()[:200],
            "ia_id": ia_id,
        })
    return headwords


def _peer_name_compatible(fore_keys, sur_keys, hw) -> tuple[bool, str]:
    """Forename AND surname both plausibly equal (OCR-tolerant). Cokayne's type
    is clean, so this is stricter than the Le Neve small-caps case, but we keep
    the same Levenshtein tolerance for the rolls' own spelling drift."""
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
    return (fore_ok and sur_ok), ("forename+surname" if (fore_ok and sur_ok) else "")


def match_person_peerage(person: dict, headwords: list[dict]) -> list[dict]:
    """Grade every Complete Peerage headword against one person. Mirrors
    `etl.biography.match_person`, with (rank, title) for (dignity, place)."""
    fore_keys, sur_keys = person_name_keys(person)
    if not fore_keys or not sur_keys:
        return []
    offices = person_peerage_offices(person)
    dmin, dmax = _year(person.get("date_min")), _year(person.get("date_max"))
    window = (dmax - dmin) if (dmin and dmax) else None
    wide = window is not None and window > WIDE_WINDOW

    rows = []
    for hw in headwords:
        name_ok, name_basis = _peer_name_compatible(fore_keys, sur_keys, hw)
        if not name_ok:
            continue

        rank_ok = title_ok = False
        matched_office = ""
        for (prank, ptoks) in offices:
            pset = set(ptoks)
            for (hrank, htoks) in hw["offices"]:
                shared = pset & set(htoks)
                if prank == hrank:
                    rank_ok = True
                    if shared:
                        title_ok = True
                        matched_office = f"{prank} of {'/'.join(sorted(shared))}"
                    elif not matched_office:
                        matched_office = prank
                elif shared:
                    # same title place, different rank label (earl vs lord of the
                    # same seat): a title corroboration, weaker than rank+title.
                    title_ok = True
                    if not matched_office:
                        matched_office = f"(title) {'/'.join(sorted(shared))}"

        date_ok = (dmin is not None and dmax is not None
                   and dmin - DATE_SLACK <= hw["year"] <= dmax + DATE_SLACK)

        # reuse etl.biography's tiering with rank->dignity, title->place mapping
        tier = _tier(name_ok, rank_ok, title_ok, date_ok)
        if tier is None:
            continue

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
                "key": "complete_peerage",
                "citation": REGISTERS["complete_peerage"]["citation"],
                "ia_id": hw["ia_id"],
                "source_url": ia_details(hw['ia_id']),
            },
            "register_headword": {
                "year": hw["year"],
                "name": hw["name"],
                "offices": [f"{r} of {'/'.join(t)}" if t else r
                            for r, t in hw["offices"]],
                "line": hw["line"],
            },
            "match_evidence": {
                "name": name_basis,
                "rank_match": rank_ok,
                "title_match": title_ok,
                "office_matched": matched_office,
                "register_year": hw["year"],
                "attestation_window": (f"{dmin}-{dmax}" if dmin and dmax else None),
                "year_in_window": date_ok,
                "wide_window_weak_date": bool(wide and date_ok),
            },
            "confidence": tier,
        })
    return _resolve_ambiguity(rows)


def build_peerage_register(cache_dir: str, ia_ids: list[str] | None = None
                           ) -> list[dict]:
    """Fetch + parse every Complete Peerage volume into holder headwords."""
    if not ia_ids:
        ia_ids = discover_complete_peerage_ids(cache_dir) or list(PEERAGE_IA_SEED)
    headwords: list[dict] = []
    for ia_id in ia_ids:
        try:
            text = fetch_djvu_any(ia_id, cache_dir)
        except Exception as e:
            print(f"  {ia_id}: SKIP ({e})", file=sys.stderr)
            continue
        hw = parse_complete_peerage(text, ia_id)
        print(f"  {ia_id}: {len(hw)} holder headwords", file=sys.stderr)
        headwords.extend(hw)
    return headwords


# ===========================================================================
# PART 2 - THE ROYAL FAMILY (Wikidata, CC0) as a structured family tree
# ===========================================================================
# The medieval English monarchs that bound the rolls corpus: King John (the
# root - the Patent Rolls begin in his reign) through Henry VII. Each is a
# Wikidata QID; the family tree is the one-hop closure over parent/spouse/child.
SEED_MONARCHS: dict[str, str] = {
    "Q129308": "John, King of England",
    "Q160311": "Henry III of England",
    "Q57798":  "Edward I of England",
    "Q5236":   "Edward II of England",
    "Q129247": "Edward III of England",
    "Q81000":  "Richard II of England",
    "Q161866": "Henry IV of England",
    "Q131581": "Henry V of England",
    "Q160337": "Henry VI of England",
    "Q160341": "Edward IV of England",
    "Q170470": "Edward V of England",
    "Q133028": "Richard III of England",
    "Q675493": "Henry VII of England",
}


def _sparql(query: str, cache_dir: str | None) -> dict:
    """Run a SPARQL query at the WDQS endpoint (shared fetcher, cached)."""
    from urllib.parse import urlencode
    cp = None
    if cache_dir:
        os.makedirs(cache_dir, exist_ok=True)
        cp = os.path.join(cache_dir,
                          "sparql_" + hashlib.sha256(query.encode()).hexdigest()[:20] + ".json")
    url = WIKIDATA_SPARQL + "?" + urlencode({"query": query, "format": "json"})
    data = curl_json(url, cache_path=cp, timeout=90, retries=4,
                     headers=("Accept: application/sparql-results+json",))
    if not data:
        raise RuntimeError("WDQS SPARQL query failed (offline?)")
    return data


def _qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


_CLOSURE_QUERY = """SELECT ?k ?father ?mother
       (GROUP_CONCAT(DISTINCT ?spouse; separator=" ") AS ?spouses)
       (GROUP_CONCAT(DISTINCT ?child; separator=" ") AS ?children)
WHERE {
  VALUES ?k { %s }
  OPTIONAL { ?k wdt:P22 ?father. }
  OPTIONAL { ?k wdt:P25 ?mother. }
  OPTIONAL { ?k wdt:P26 ?spouse. }
  OPTIONAL { ?k wdt:P40 ?child. }
}
GROUP BY ?k ?father ?mother"""

_NODES_QUERY = """SELECT ?n ?nLabel ?gLabel (MIN(YEAR(?birth)) AS ?b) (MIN(YEAR(?death)) AS ?d) WHERE {
  VALUES ?n { %s }
  OPTIONAL { ?n wdt:P569 ?birth. }
  OPTIONAL { ?n wdt:P570 ?death. }
  OPTIONAL { ?n wdt:P21 ?g. }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
}
GROUP BY ?n ?nLabel ?gLabel"""


def build_royal_genealogy(cache_dir: str | None) -> dict:
    """Build the royal family tree (nodes + edges) from Wikidata, deterministically.

    Seeds = the medieval English monarchs (John→Henry VII); the graph is the
    one-hop closure over father(P22)/mother(P25)/spouse(P26)/child(P40). Roles:
    monarch (seed) > consort (spouse of a monarch) > prince/princess (child of a
    monarch) > kin (a monarch's parent not otherwise classed). Returns:
        {monarchs[], nodes{qid:{...}}, edges:{parent_child[], spouse[]},
         descendants_tree{...}}  - a family-tree renderer consumes nodes+edges.
    """
    seeds = list(SEED_MONARCHS)
    closure = _sparql(_CLOSURE_QUERY % " ".join("wd:" + q for q in seeds), cache_dir)

    parents: dict[str, set[str]] = {}         # child_qid -> {parent_qid}
    spouses: set[tuple[str, str]] = set()
    child_of: dict[str, set[str]] = {}        # parent_qid -> {child_qid}
    spouse_of_monarch: set[str] = set()
    child_of_monarch: set[str] = set()
    parent_of_monarch: set[str] = set()
    allq: set[str] = set(seeds)

    for row in closure["results"]["bindings"]:
        k = _qid(row["k"]["value"])
        allq.add(k)
        for rel in ("father", "mother"):
            if rel in row:
                pq = _qid(row[rel]["value"])
                allq.add(pq)
                parents.setdefault(k, set()).add(pq)
                child_of.setdefault(pq, set()).add(k)
                parent_of_monarch.add(pq)
        for sp in row.get("spouses", {}).get("value", "").split():
            sq = _qid(sp)
            allq.add(sq)
            spouses.add(tuple(sorted((k, sq))))
            spouse_of_monarch.add(sq)
        for ch in row.get("children", {}).get("value", "").split():
            cq = _qid(ch)
            allq.add(cq)
            parents.setdefault(cq, set()).add(k)
            child_of.setdefault(k, set()).add(cq)
            child_of_monarch.add(cq)

    detail = _sparql(_NODES_QUERY % " ".join("wd:" + q for q in sorted(allq)), cache_dir)
    nodes: dict[str, dict] = {}
    for row in detail["results"]["bindings"]:
        q = _qid(row["n"]["value"])
        gender = row.get("gLabel", {}).get("value", "")
        if q in SEED_MONARCHS:
            role = "monarch"
        elif q in spouse_of_monarch:
            role = "king consort" if gender == "male" else "queen consort"
        elif q in child_of_monarch:
            role = "prince" if gender == "male" else "princess"
        elif q in parent_of_monarch:
            role = "kin"
        else:
            role = "kin"
        nodes[q] = {
            "qid": q,
            "name": row["nLabel"]["value"],
            "born": _to_int(row.get("b", {}).get("value")),
            "died": _to_int(row.get("d", {}).get("value")),
            "gender": gender,
            "role": role,
            "wikidata_url": f"https://www.wikidata.org/wiki/{q}",
        }

    # de-duplicated, sorted edge lists (a family-tree renderer's input)
    pc_edges = sorted({(p, c) for c, ps in parents.items() for p in ps})
    parent_child = [{"parent": p, "child": c,
                     "parent_name": nodes.get(p, {}).get("name", p),
                     "child_name": nodes.get(c, {}).get("name", c)}
                    for p, c in pc_edges]
    spouse_edges = [{"a": a, "b": b,
                     "a_name": nodes.get(a, {}).get("name", a),
                     "b_name": nodes.get(b, {}).get("name", b)}
                    for a, b in sorted(spouses)]

    # a nested descendants tree from the root monarch (John) for illustration
    root = "Q129308"

    def subtree(q: str, seen: frozenset) -> dict:
        kids = sorted(child_of.get(q, set()),
                      key=lambda c: (nodes.get(c, {}).get("born") or 9999, c))
        return {
            "qid": q,
            "name": nodes.get(q, {}).get("name", q),
            "role": nodes.get(q, {}).get("role"),
            "born": nodes.get(q, {}).get("born"),
            "died": nodes.get(q, {}).get("died"),
            "children": [subtree(c, seen | {q}) for c in kids if c not in seen],
        }

    return {
        "register": REGISTERS["wikidata_royals"],
        "built": "one-hop closure over Wikidata P22/P25/P26/P40 from the "
                 "medieval English monarchs (John -> Henry VII)",
        "monarchs": [{"qid": q, "name": nodes.get(q, {}).get("name", n),
                      "born": nodes.get(q, {}).get("born"),
                      "died": nodes.get(q, {}).get("died")}
                     for q, n in SEED_MONARCHS.items()],
        "counts": {"nodes": len(nodes), "parent_child_edges": len(parent_child),
                   "spouse_edges": len(spouse_edges)},
        "nodes": nodes,
        "edges": {"parent_child": parent_child, "spouse": spouse_edges},
        "descendants_tree": subtree(root, frozenset()),
    }


# generic royal bynames that are NOT distinctive (every prince is "of England")
_ROYAL_BYNAME_STOP = {skeleton(w) for w in
                      ("England", "Wales", "France", "Castile", "the", "Saint")}


def match_persons_to_royals(persons: list[dict], royal: dict) -> list[dict]:
    """Bonus: flag which of our people are (probably) the royals themselves.

    NOT the peerage office-match - this is a *tentative identification* against
    the royal node set, kept separate and honestly labelled. Royal bynames are
    toponyms ("of Eltham", "of Woodstock", "of Brotherton"), so a genuine hit
    needs a DISTINCTIVE toponym token to agree, plus the lifespan to overlap the
    attestation window. Two noise sources are excluded explicitly:
      * a byname skeleton equal to the forename skeleton (the John/"Johanne"
        artifact - else "John de St John" spuriously hits every "John of …");
      * generic royal descriptors ("of England"/"of Wales") and short (<4-char)
        skeleton tokens.
    The strongest royal-vs-rolls link is the *peerage title* (see the peerage
    matcher) - this name-identifier is a secondary, deliberately cautious aid.
    """
    out = []
    nodes = royal["nodes"]
    for p in persons:
        fore_keys, sur_keys = person_name_keys(p)
        if not fore_keys or not sur_keys:
            continue
        fore_skels = {skeleton(fk) for fk in fore_keys} | set(fore_keys)
        dmin, dmax = _year(p.get("date_min")), _year(p.get("date_max"))
        for q, nd in nodes.items():
            ntoks = [normalize_token(t) for t in re.findall(r"[A-Za-z]+", nd["name"])]
            if not ntoks:
                continue
            if not any(fk == ntoks[0] or _lev(fk, ntoks[0]) <= 1 for fk in fore_keys):
                continue
            # distinctive byname tokens only (drop the forename echo + generics)
            byn = {skeleton(t) for t in re.findall(r"[A-Za-z]+", nd["name"])[1:]}
            byn -= _ROYAL_BYNAME_STOP | fore_skels
            byn = {b for b in byn if len(b) >= 4}
            shared = sur_keys & byn
            if not shared:
                continue
            born, died = nd.get("born"), nd.get("died")
            date_ok = (dmin and dmax and born and died
                       and dmin - 10 <= died and born <= dmax + 10)
            if not date_ok:
                continue
            out.append({
                "our_person": {"id": p.get("id"),
                               "name": p.get("display_name") or p.get("canonical_name"),
                               "floruit": (f"{dmin}-{dmax}" if dmin and dmax else None),
                               "titles": p.get("titles")},
                "royal": {"qid": q, "name": nd["name"], "role": nd["role"],
                          "born": born, "died": died,
                          "wikidata_url": nd["wikidata_url"]},
                "confidence": "possible",
                "basis": f"forename + toponym byname {sorted(shared)} + lifespan "
                         "overlaps window (tentative identification)",
            })
    return out


# ===========================================================================
# PART 3 - VENN, ALUMNI CANTABRIGIENSES (the parish clergy)
# ===========================================================================
# --------------------------------------------------------------------------
# THE OFFICE VOCABULARY IS DERIVED, NOT WRITTEN OUT HERE.
#
# Three sources, in order, none of them a list somebody typed from memory:
#   1. `etl.biography._TOKEN_TO_DIGNITY` - the cathedral dignities, already
#      shared with the Le Neve matcher, so both registers speak one vocabulary
#      and a word added there is understood here for free;
#   2. the corpus's own `offices` table (72 office words built from the printed
#      index by `etl.offices`, with holder counts), loaded at run time by
#      `corpus_office_titles`. Whatever the index calls an office, the register
#      reader can now read, without anyone enumerating it;
#   3. the two items below, which neither source can supply.
# --------------------------------------------------------------------------

# Venn's PRINT abbreviations. Not derivable from anything: these are facts about
# how the Cambridge University Press set the page in 1922.
_VENN_ABBREV = {"r.": "rector", "v.": "vicar",
                "preb.": "prebendary", "adn.": "archdeacon"}

# ONE equivalence class, and the corpus is the evidence for it rather than
# medieval-usage folklore. Of the 2,259 places the index records with a parish
# incumbent, 113 are recorded under BOTH 'parson' and 'rector' and 47 under both
# 'parson' and 'vicar'; those are the first and third commonest title pairs on a
# shared place anywhere in the offices table. The editors plainly use the three
# words for one benefice, so the matcher must too. The PLACE still does the
# identifying (see match_person_venn); this only stops a choice of word from
# breaking a match that the parish already made.
_INCUMBENT_WORDS = frozenset({"parson", "rector", "vicar"})

# A Venn entry opens with an ALL-CAPS surname, a comma, then the forename:
#   "ALBON, JOHN. LL.B. R. of Newton, Isle of Ely, 1406."
_VENN_HEAD_RE = re.compile(r"^([A-Z][A-Z'\- ]{1,28}),\s+([A-Z][A-Za-z]+)[.,]")


def corpus_office_titles(db_path: str | None) -> set[str]:
    """The office words the printed index actually uses.

    Read straight from `offices.title`, which `etl.offices` builds from the
    editors' own index. Returns an empty set when there is no DB or no table,
    so the matcher still works on a bare persons JSON; it just falls back to
    the shared dignities."""
    if not db_path or not os.path.exists(db_path):
        return set()
    try:
        from etl.db import connect, table_exists
        conn = connect(db_path, readonly=True)
        try:
            if not table_exists(conn, "offices"):
                return set()
            return {(r[0] or "").strip().lower()
                    for r in conn.execute("SELECT DISTINCT title FROM offices")
                    if (r[0] or "").strip()}
        finally:
            conn.close()
    except Exception:
        return set()


def office_vocabulary(extra_titles=()) -> dict[str, str]:
    """word -> canonical office, merged from the sources listed above.

    An office is canonically itself; the only folding is the measured parish
    equivalence and Venn's abbreviations. Callers pass `corpus_office_titles(db)`
    as `extra_titles` to pick up the index's whole vocabulary."""
    from etl.biography import _TOKEN_TO_DIGNITY
    vocab: dict[str, str] = dict(_TOKEN_TO_DIGNITY)
    for title in extra_titles:
        vocab.setdefault(title, title)
    for word in _INCUMBENT_WORDS:
        vocab[word] = "incumbent"
    for abbrev, word in _VENN_ABBREV.items():
        vocab[abbrev] = vocab.get(word, word)
    return vocab


def _clause_re(vocab: dict[str, str]) -> re.Pattern:
    """The benefice-clause pattern for a vocabulary. Group 1 is the
    disqualifying preposition (see `_venn_offices`), 2 the office word, 3 the
    place, 4 the year.

    The optional run before the year swallows the county Venn prints between the
    two, which is sometimes an abbreviation ("R. of Coveney, Cambs., 1462-5") and
    sometimes a phrase ("R. of Newton, Isle of Ely, 1406"). It may not contain a
    digit, so a match can never jump over one dated clause into the next."""
    words = "|".join(sorted((re.escape(w) for w in vocab), key=len, reverse=True))
    return re.compile(
        rf"(?<![A-Za-z])(\b(?:for|to|from|under|by|of|and)\s+)?({words})"
        rf"\s+of\s+([A-Z][A-Za-z'\-]+(?:\s+[A-Z][A-Za-z'\-]+){{0,2}})[,.]?\s*"
        rf"(?:[^\d;:()]{{0,24}}?[,.]\s*)?\.?\s*(1[0-5]\d\d)", re.I)
_VENN_YEAR_RE = re.compile(r"\b(1[0-9]\d\d)\b")
# Venn Part I runs to 1751, so an entry is only ours if it starts before this.
VENN_PERIOD_END = 1520
# ...and a medieval man is not presented to a living in 1745. An entry that
# mentions ANY year this late is a later namesake whose paragraph the OCR ran
# together with a medieval neighbour's; the whole entry is dropped rather than
# trusted clause by clause. Measured: this rejects 3,188 of 6,721 entries that
# would otherwise look medieval, and it is what stops William Aldrich (admitted
# 1745) from acquiring the vicarage of Witchford in 1506.
VENN_LATEST_YEAR = 1560
# Bounds the run-together damage in the other direction: no real Venn entry is
# forty lines long, so a headword that never meets its successor stops here.
_VENN_MAX_LINES = 40


# A place broken across a line arrives as two tokens and its key never matches;
# the rule that rejoins it lives in etl.textnorm.
from etl.textnorm import dehyphenate as _dehyphenate          # noqa: E402


# Venn sets a headword in caps ("ALNWICK, WILLIAM"), and the flattened OCR often
# runs the end of one entry into the start of the next on a single line. Finding
# a second caps headword INSIDE an entry means we have crossed into the next
# man, so the entry is cut there. Without this, William Alnewyke (a King's Hall
# pensioner) collected William Alnwick's three bishoprics.
# The lookbehind is a class, not \b, because the OCR routinely glues a headword
# straight onto the previous entry's last figure ("Died Aug. 20, 1349IXWORTH,
# JOHN") and \b sees no boundary between a digit and a letter.
_VENN_NEXT_HEAD_RE = re.compile(
    r"(?<![A-Za-z])[A-Z][A-Z'\-]{2,}(?:\s+[A-Z][A-Z'\-]{2,})?,\s+[A-Z][A-Z'\-]{2,}\b")


def _venn_split_runons(surname: str, forename: str, block: str):
    """Yield (surname, forename, text) for a block, cutting at any headword the
    OCR ran into the middle of it. The tail is not discarded but becomes the
    next man's entry, so a run-on costs neither precision nor recall."""
    while True:
        nxt = _VENN_NEXT_HEAD_RE.search(block, 1)
        if not nxt:
            yield surname, forename, block
            return
        yield surname, forename, block[:nxt.start()]
        head = nxt.group(0).split(",", 1)
        surname, forename = head[0].strip(), head[1].strip()
        block = block[nxt.start():]


def _venn_entries(text: str):
    """Yield (surname, forename, entry_text) for each Venn headword paragraph.

    An entry runs from its headword line to the next headword, which is the only
    boundary the printed page gives us. A headword found mid-entry counts too."""
    head, buf = None, []
    for line in text.splitlines():
        s = line.strip()
        m = _VENN_HEAD_RE.match(s)
        if m:
            if head is not None:
                yield from _venn_split_runons(head.group(1), head.group(2),
                                              " ".join(buf))
            head, buf = m, [s]
        elif head is not None and len(buf) < _VENN_MAX_LINES:
            buf.append(s)
    if head is not None:
        yield from _venn_split_runons(head.group(1), head.group(2), " ".join(buf))


def _venn_offices(block: str, vocab: dict[str, str],
                  clause_re: re.Pattern) -> list[tuple[str, tuple[str, ...], int]]:
    """(office, place_tokens, year) for every dated benefice clause in an entry.

    Two clauses are refused. One preceded by for/to/from/under/by/of/and belongs
    to somebody else ("Commissary FOR Bishop of Ely, 1405" makes him a commissary,
    not a bishop). One dated at or after VENN_PERIOD_END is out of our period."""
    out: list[tuple[str, tuple[str, ...], int]] = []
    for m in clause_re.finditer(block):
        if m.group(1):
            continue
        year = int(m.group(4))
        if year >= VENN_PERIOD_END:
            continue
        toks = _title_tokens(m.group(3))
        if not toks:
            continue
        out.append((vocab[m.group(2).lower()], toks, year))
    return out


def parse_venn(text: str, ia_id: str, vocab: dict[str, str] | None = None) -> list[dict]:
    """Parse a Venn `_djvu.txt` volume into dated benefice headwords.

    ONE HEADWORD PER BENEFICE, not per man: Venn lists each living with its own
    year of institution, which is the same dated event Le Neve and Cokayne
    record, so emitting them separately keeps the date test meaningful (a man
    presented in 1446 and again in 1469 gives two testable years, not a range).
    Headwords share the shape the other two parsers emit, so one matcher shape
    and one ambiguity rule serve all three.

    `vocab` defaults to the shared dignities plus this module's two additions;
    pass `office_vocabulary(corpus_office_titles(db))` to read the register with
    the printed index's whole office vocabulary."""
    vocab = vocab or office_vocabulary()
    clause_re = _clause_re(vocab)
    headwords: list[dict] = []
    for surname, fore, block in _venn_entries(_dehyphenate(text)):
        years = [int(y) for y in _VENN_YEAR_RE.findall(block)]
        if not years or min(years) >= VENN_PERIOD_END:
            continue                       # not a medieval entry
        if max(years) > VENN_LATEST_YEAR:
            continue                       # run-together with a later namesake
        offices = _venn_offices(block, vocab, clause_re)
        if not offices:
            continue
        sur_skel = [skeleton(t) for t in re.findall(r"[A-Za-z]+", surname)
                    if skeleton(t)]
        if not sur_skel:
            continue
        line = re.sub(r"\s+", " ", block).strip()[:200]
        for dignity, place, year in offices:
            headwords.append({
                "year": year,
                "name": f"{fore.title()} {surname.title().strip()}",
                "forename": normalize_token(fore),
                "sur_skel": sur_skel,
                "offices": [(dignity, place)],
                "line": line,
                "ia_id": ia_id,
            })
    return headwords


def person_parish_offices(person: dict,
                          vocab: dict[str, str] | None = None
                          ) -> list[tuple[str, tuple[str, ...]]]:
    """(office, place_tokens) pairs from a person's titles.

    Deliberately NOT `etl.biography.person_offices`: that one reads Le Neve's
    cathedral vocabulary alone, which has no word for a parish priest, so the
    corpus's 2,127 parsons and 786 rectors are invisible to it. Both sides of the
    match are read with the SAME `vocab`, so there is no second vocabulary to
    keep in step. Place tokens rather than a single place key because the rolls
    spell parishes as the scribe heard them ('Wylkysby', 'Emeldon') and a
    skeleton token is the only thing that reaches across that."""
    vocab = vocab or office_vocabulary()
    out: list[tuple[str, tuple[str, ...]]] = []
    seen = set()
    for raw in re.split(r"[;]", person.get("titles") or ""):
        raw = raw.strip()
        if not raw:
            continue
        low = raw.lower()
        office = None
        # Longest word first, so 'archbishop' is never read as 'bishop'.
        for tok in sorted(vocab, key=len, reverse=True):
            if tok.endswith("."):
                continue                   # 'R.'/'V.' are Venn's shorthand, not ours
            if re.search(rf"\b{re.escape(tok)}\b", low):
                office = vocab[tok]
                break
        if not office:
            continue
        m = re.search(r"\bof\s+(.+)$", raw, re.I)
        if not m:
            continue                       # no parish = nothing specific to test
        toks = _title_tokens(m.group(1))
        if not toks:
            continue
        key = (office, toks)
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out


def is_parish_target(person: dict, vocab: dict[str, str] | None = None) -> bool:
    """Focus set: anyone holding a named church living or cathedral office."""
    return bool(person_parish_offices(person, vocab))


def match_person_venn(person: dict, headwords: list[dict],
                      vocab: dict[str, str] | None = None) -> list[dict]:
    """Grade every Venn benefice headword against one person.

    Mirrors `match_person_peerage`, with the one extra rule in the module
    docstring: no parish agreement, no row. `incumbent` is the commonest office
    in the corpus and cannot identify anybody on its own."""
    fore_keys, sur_keys = person_name_keys(person)
    if not fore_keys or not sur_keys:
        return []
    offices = person_parish_offices(person, vocab)
    if not offices:
        return []
    dmin, dmax = _year(person.get("date_min")), _year(person.get("date_max"))
    window = (dmax - dmin) if (dmin and dmax) else None
    wide = window is not None and window > WIDE_WINDOW

    rows = []
    for hw in headwords:
        name_ok, name_basis = _peer_name_compatible(fore_keys, sur_keys, hw)
        if not name_ok:
            continue

        dignity_ok = place_ok = False
        matched_office = ""
        for (pdig, ptoks) in offices:
            pset = set(ptoks)
            for (hdig, htoks) in hw["offices"]:
                shared = pset & set(htoks)
                if pdig == hdig:
                    dignity_ok = True
                    if shared:
                        place_ok = True
                        matched_office = f"{pdig} of {'/'.join(sorted(shared))}"
                    elif not matched_office:
                        matched_office = pdig
                elif shared:
                    # same parish, different office word (our 'parson' vs Venn's
                    # 'canon' of the same church): the place still corroborates.
                    place_ok = True
                    if not matched_office:
                        matched_office = f"(parish) {'/'.join(sorted(shared))}"
        if not place_ok:
            continue                       # the extra rule; see the docstring

        date_ok = (dmin is not None and dmax is not None
                   and dmin - DATE_SLACK <= hw["year"] <= dmax + DATE_SLACK)
        tier = _tier(name_ok, dignity_ok, place_ok, date_ok)
        if tier is None:
            continue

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
                "key": "venn_alumni_cantabrigienses",
                "citation": REGISTERS["venn_alumni_cantabrigienses"]["citation"],
                "ia_id": hw["ia_id"],
                "source_url": ia_details(hw["ia_id"]),
            },
            "register_headword": {
                "year": hw["year"],
                "name": hw["name"],
                "offices": [f"{d} of {'/'.join(t)}" if t else d
                            for d, t in hw["offices"]],
                "line": hw["line"],
            },
            "match_evidence": {
                "name": name_basis,
                "dignity_match": dignity_ok,
                "place_match": place_ok,
                "office_matched": matched_office,
                "register_year": hw["year"],
                "attestation_window": (f"{dmin}-{dmax}" if dmin and dmax else None),
                "year_in_window": date_ok,
                "wide_window_weak_date": bool(wide and date_ok),
            },
            "confidence": tier,
        })
    return _resolve_ambiguity(rows)


def build_venn_register(cache_dir: str, ia_ids: list[str] | None = None,
                        vocab: dict[str, str] | None = None) -> list[dict]:
    """Fetch + parse every Venn Part I volume into dated benefice headwords."""
    ia_ids = ia_ids or REGISTERS["venn_alumni_cantabrigienses"]["ia_ids"]
    vocab = vocab or office_vocabulary()
    headwords: list[dict] = []
    for ia_id in ia_ids:
        try:
            text = fetch_djvu_any(ia_id, cache_dir)
        except Exception as e:
            print(f"  {ia_id}: SKIP ({e})", file=sys.stderr)
            continue
        hw = parse_venn(text, ia_id, vocab)
        print(f"  {ia_id}: {len(hw)} benefice headwords", file=sys.stderr)
        headwords.extend(hw)
    return headwords


# ===========================================================================
# PART 4 - FOSTER, ALUMNI OXONIENSES (light parser; out of period, NOT matched)
# ===========================================================================
# Foster's entries are alphabetical by surname; each is a compact paragraph:
#   "ABBOT, GEORGE, s. Maurice, of Guildford, Surrey, ... matric. ... 1583 ..."
# i.e. SURNAME, Forename, filiation, matriculation year. Structure documented so
# a future port has it; NOT wired for auto-matching (coverage begins 1500, after
# the rolls) - matching would only touch the ~1485-1509 corpus tail.
_FOSTER_ENTRY_RE = re.compile(
    r"^([A-Z][A-Z'\- ]{1,30}),\s+([A-Z][a-z]+)\b(.*)$")
_FOSTER_YEAR_RE = re.compile(r"\b(1[45]\d\d|1[67]\d\d)\b")


def _proposal_rows(results: list[dict]) -> list[dict]:
    """Flatten matcher output into CSV rows, and say what each row is FOR.

    Two ends, per the brief. `corroborate`: an independent printed register
    records this individual, so the name our OCR assembled is a real recorded
    man. `split-evidence`: this person record is a conflation envelope, and the
    register dates two of its matches too far apart for one life, so it is
    evidence for splitting the record. The verdict is computed per person across
    every register, because the split argument is about the envelope, not about
    one book."""
    by_person: dict = {}
    for r in results:
        by_person.setdefault(r["our_person"].get("id"), []).append(r)

    rows: list[dict] = []
    for pid, group in by_person.items():
        best = max(_TIER_RANK[r["confidence"]] for r in group)
        # Only rows we actually believe may testify that the envelope holds two
        # men. A row whose register year sits OUTSIDE the attestation window is
        # a suspected false positive (see MEASURED RELIABILITY), and letting one
        # in produced nonsense like a 720-year "career" from a Le Neve headword
        # of 676. A bad row is a bad row, not evidence for a split.
        top_years = sorted(r["register_headword"]["year"] for r in group
                           if _TIER_RANK[r["confidence"]] == best
                           and r["match_evidence"].get("year_in_window"))
        span = (top_years[-1] - top_years[0]) if len(top_years) > 1 else 0
        split = span > SPLIT_SPAN_YEARS
        for r in group:
            ev, hw, p = r["match_evidence"], r["register_headword"], r["our_person"]
            # The two shapes that read badly when the sample was checked against
            # the printed registers (see MEASURED RELIABILITY in the docstring).
            # Both are stated on the row, because a reviewer should not have to
            # rediscover them.
            note = ""
            if not ev.get("year_in_window"):
                note = ("the register year falls OUTSIDE our attestation window: "
                        "same name and same office, most likely a different man")
            elif " of " not in (ev.get("office_matched") or ""):
                note = ("the office word agreed but the place did not; rows of "
                        "this shape were right about half the time when checked")
            elif split:
                note = (f"top-tier register years span {span} years "
                        f"({top_years[0]}-{top_years[-1]}): too far apart for one "
                        f"life, so this record holds more than one man")
            elif ev.get("wide_window_weak_date"):
                note = (f"attestation window {p.get('floruit')} is a conflation "
                        "envelope, so the date agreed for free; the office and "
                        "place are what carry this row")
            rows.append({
                "person_id": pid,
                "person": p.get("name") or "",
                "floruit": p.get("floruit") or "",
                "n_entries": p.get("n_entries") or "",
                "our_office": (p.get("titles") or "")[:80],
                "register": r["register"]["key"],
                "headword": hw["name"],
                "register_year": hw["year"],
                "register_office": "; ".join(hw["offices"]),
                "office_matched": ev.get("office_matched") or "",
                "date_in_window": "yes" if ev.get("year_in_window") else "no",
                "wide_window": "yes" if ev.get("wide_window_weak_date") else "",
                "ambiguous": ev.get("ambiguous_same_tier") or "",
                "confidence": r["confidence"],
                "verdict": "split-evidence" if split else "corroborate",
                "source_url": r["register"]["source_url"],
                "register_line": hw["line"],
                "status": "proposed",
                "decided_by": PROPOSER,
                "note": note,
            })
    rows.sort(key=lambda x: (-_TIER_RANK[x["confidence"]], x["register"],
                             str(x["person"])))
    return rows


# ===========================================================================
# PART 5 - THE PROPOSALS FILE (machine proposes, human disposes)
# ===========================================================================
# Nothing here writes to the corpus. A run produces rows in the same reviewable
# shape as every other decisions file in data/aalt/: one row per candidate
# identification, `status=proposed`, `decided_by` naming the pass that made it.
# A curator's edit outlives any rerun (see write_proposals).
PROPOSALS_CSV = "data/aalt/biography_register_matches.csv"
PROPOSER = "etl.biography_registers"
PROPOSAL_FIELDS = [
    "person_id", "person", "floruit", "n_entries", "our_office",
    "register", "headword", "register_year", "register_office",
    "office_matched", "date_in_window", "wide_window", "ambiguous",
    "confidence", "verdict", "source_url", "register_line",
    "status", "decided_by", "note",
]
# Two register events more than a working life apart cannot be one man, so the
# envelope holding both is evidence for a split rather than a corroboration.
# Forty years is generous for a medieval career and keeps the claim safe.
SPLIT_SPAN_YEARS = 40


def write_proposals(rows: list[dict], path: str = PROPOSALS_CSV) -> tuple[int, int]:
    """Rewrite the proposals file, keeping every human verdict already in it.

    The same contract as etl.countyaudit.write_decisions: a row whose status is
    no longer 'proposed', or which somebody other than this pass put there, is
    preserved value for value and is never re-proposed. Returns
    (rows_kept, rows_added)."""
    key = lambda r: (str(r.get("person_id", "")), r.get("register", ""),
                     r.get("headword", ""), str(r.get("register_year", "")))
    kept: list[dict] = []
    seen: set = set()
    if os.path.exists(path):
        with open(path, encoding="utf-8", newline="") as f:
            for old in csv.DictReader(f):
                human = ((old.get("status") or "proposed").strip() != "proposed"
                         or (old.get("decided_by") or "").strip() != PROPOSER)
                if human:
                    kept.append(old)
                    seen.add(key(old))
    fresh = [r for r in rows if key(r) not in seen]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PROPOSAL_FIELDS)
        w.writeheader()
        for r in kept + fresh:
            w.writerow({k: r.get(k, "") for k in PROPOSAL_FIELDS})
    return len(kept), len(fresh)


# ---------------------------------------------------------------------------
# small shared network/util helpers
# ---------------------------------------------------------------------------

def _url(q: str) -> str:
    import urllib.parse
    return urllib.parse.quote(q)


def _curl_json(url: str) -> dict:
    return curl_json(url, timeout=60, retries=4)


def _to_int(v):
    try:
        return int(v)
    except Exception:
        return None


# load_persons is imported from etl.biography (one loader, one connect).


# ---------------------------------------------------------------------------
# Driver / CLI  (sub-commands: peerage | venn | crossref | royals)
# ---------------------------------------------------------------------------

def _vocabulary(db_path: str | None) -> dict[str, str]:
    """The office vocabulary for this run: the shared dignities, widened by
    whatever the corpus's own offices table knows. Reported, because a silent
    fallback to the short list would quietly change what can match."""
    titles = corpus_office_titles(db_path)
    vocab = office_vocabulary(titles)
    print(f"office vocabulary: {len(vocab)} words "
          f"({len(titles)} from the corpus index)", file=sys.stderr)
    return vocab


def _run_match(persons: list[dict], headwords: list[dict], matcher,
               min_tier: str) -> tuple[list[dict], dict, int]:
    """Grade every person against a built register. One loop for every
    sub-command, so the tier counting cannot drift between them."""
    floor = _TIER_RANK[min_tier]
    results: list[dict] = []
    tiers = {"confirmed": 0, "probable": 0, "possible": 0}
    hit = 0
    for p in persons:
        rows = [r for r in matcher(p, headwords)
                if _TIER_RANK[r["confidence"]] >= floor]
        if rows:
            hit += 1
        for r in rows:
            tiers[r["confidence"]] += 1
            results.append(r)
    return results, tiers, hit


def _report(hit: int, results: list[dict], tiers: dict) -> None:
    print(f"\n{hit} people matched; {len(results)} candidate rows", file=sys.stderr)
    for t in ("confirmed", "probable", "possible"):
        print(f"  {tiers[t]:5}  {t}", file=sys.stderr)


def _cmd_venn(args) -> int:
    print("building Venn (Alumni Cantabrigienses, Part I) register ...", file=sys.stderr)
    vocab = _vocabulary(args.db)
    ia_ids = args.ia_ids.split(",") if args.ia_ids else None
    headwords = build_venn_register(args.cache, ia_ids, vocab)
    print(f"  total {len(headwords)} dated benefice headwords", file=sys.stderr)
    if not headwords:
        print("no headwords parsed (IA offline? try again - it 503s transiently)",
              file=sys.stderr)
        return 1

    persons = load_persons(args.persons, args.db)
    if not args.all_people:
        persons = [p for p in persons if is_parish_target(p, vocab)]
    if args.limit:
        persons = persons[:args.limit]
    print(f"matching {len(persons)} people ...", file=sys.stderr)
    results, tiers, hit = _run_match(
        persons, headwords,
        lambda p, hw: match_person_venn(p, hw, vocab), args.min_tier)
    _report(hit, results, tiers)
    if args.out:
        json.dump(results, open(args.out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        print(f"\nwrote {args.out}", file=sys.stderr)
    return 0


def _cmd_crossref(args) -> int:
    """Every open register at once, into one reviewable proposals file.

    Le Neve is built by its own module (`etl.biography`) rather than re-parsed
    here: one parser per register, wherever it lives."""
    from etl.biography import (build_register as build_leneve,
                               match_person as match_leneve, is_clergy_target)

    persons = load_persons(args.persons, args.db)
    print(f"loaded {len(persons)} people", file=sys.stderr)
    vocab = _vocabulary(args.db)
    results: list[dict] = []

    plans = [
        ("leneve", lambda: build_leneve("leneve", args.cache), is_clergy_target,
         match_leneve),
        ("complete_peerage", lambda: build_peerage_register(args.cache),
         is_peerage_target, match_person_peerage),
        ("venn_alumni_cantabrigienses",
         lambda: build_venn_register(args.cache, None, vocab),
         lambda p: is_parish_target(p, vocab),
         lambda p, hw: match_person_venn(p, hw, vocab)),
    ]
    for key, build, target, matcher in plans:
        if args.registers and key not in args.registers.split(","):
            continue
        print(f"\nbuilding register '{key}' ...", file=sys.stderr)
        try:
            headwords = build()
        except Exception as e:
            print(f"  SKIP {key}: {e}", file=sys.stderr)
            continue
        print(f"  total {len(headwords)} dated headwords", file=sys.stderr)
        subjects = [p for p in persons if target(p)]
        print(f"  matching {len(subjects)} people ...", file=sys.stderr)
        got, tiers, hit = _run_match(subjects, headwords, matcher, args.min_tier)
        _report(hit, got, tiers)
        results.extend(got)

    rows = _proposal_rows(results)
    kept, added = write_proposals(rows, args.out)
    people = len({r["person_id"] for r in rows})
    split = len({r["person_id"] for r in rows if r["verdict"] == "split-evidence"})
    print(f"\n{args.out}: {added} proposed rows for {people} people "
          f"({kept} existing curated rows preserved)", file=sys.stderr)
    print(f"  {split} of those people carry split-evidence "
          f"(register events more than {SPLIT_SPAN_YEARS} years apart)",
          file=sys.stderr)
    return 0


def _cmd_peerage(args) -> int:
    print("building Complete Peerage register …", file=sys.stderr)
    ia_ids = args.ia_ids.split(",") if args.ia_ids else None
    headwords = build_peerage_register(args.cache, ia_ids)
    print(f"  total {len(headwords)} dated holder headwords", file=sys.stderr)
    if not headwords:
        print("no headwords parsed (IA offline? try again - it 503s transiently)",
              file=sys.stderr)
        return 1

    persons = load_persons(args.persons, args.db)
    if not args.all_people:
        persons = [p for p in persons if is_peerage_target(p)]
    if args.limit:
        persons = persons[:args.limit]
    print(f"matching {len(persons)} people …", file=sys.stderr)

    floor = _TIER_RANK[args.min_tier]
    results, tiers, hit = [], {"confirmed": 0, "probable": 0, "possible": 0}, 0
    for p in persons:
        rows = [r for r in match_person_peerage(p, headwords)
                if _TIER_RANK[r["confidence"]] >= floor]
        if rows:
            hit += 1
        for r in rows:
            tiers[r["confidence"]] += 1
            results.append(r)

    print(f"\n{hit} people matched; {len(results)} candidate rows", file=sys.stderr)
    for t in ("confirmed", "probable", "possible"):
        print(f"  {tiers[t]:5}  {t}", file=sys.stderr)
    if args.out:
        json.dump(results, open(args.out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        print(f"\nwrote {args.out}", file=sys.stderr)
    return 0


def _cmd_royals(args) -> int:
    print("building royal family tree from Wikidata (curl) …", file=sys.stderr)
    royal = build_royal_genealogy(args.cache)
    c = royal["counts"]
    print(f"  {c['nodes']} people, {c['parent_child_edges']} parent-child edges, "
          f"{c['spouse_edges']} spouse edges", file=sys.stderr)
    if args.persons or args.db:
        persons = load_persons(args.persons, args.db)
        ident = match_persons_to_royals(persons, royal)
        royal["our_people_identified"] = ident
        print(f"  tentatively identified {len(ident)} of our people as royals",
              file=sys.stderr)
    if args.out:
        json.dump(royal, open(args.out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        print(f"wrote {args.out}", file=sys.stderr)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="etl.biography_registers", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("peerage", help="match people vs Cokayne's Complete Peerage")
    pp.add_argument("--persons", help="JSON list of person dicts")
    pp.add_argument("--db", help="rolls sqlite (read-only) instead of --persons")
    pp.add_argument("--cache", default="data/biography_cache")
    pp.add_argument("--out", default=None)
    pp.add_argument("--ia-ids", default=None,
                    help="comma-separated IA ids to override discovery")
    pp.add_argument("--limit", type=int, default=0)
    pp.add_argument("--min-tier", default="possible",
                    choices=["confirmed", "probable", "possible"])
    pp.add_argument("--all-people", action="store_true")
    pp.set_defaults(func=_cmd_peerage)

    vp = sub.add_parser("venn", help="match parish clergy vs Venn's Alumni Cantabrigienses")
    vp.add_argument("--persons", help="JSON list of person dicts")
    vp.add_argument("--db", help="rolls sqlite (read-only) instead of --persons")
    vp.add_argument("--cache", default="data/biography_cache")
    vp.add_argument("--out", default=None)
    vp.add_argument("--ia-ids", default=None,
                    help="comma-separated IA ids to override the Part I volumes")
    vp.add_argument("--limit", type=int, default=0)
    vp.add_argument("--min-tier", default="possible",
                    choices=["confirmed", "probable", "possible"])
    vp.add_argument("--all-people", action="store_true")
    vp.set_defaults(func=_cmd_venn)

    cp = sub.add_parser("crossref",
                        help="every open register -> the reviewable proposals CSV")
    cp.add_argument("--persons", help="JSON list of person dicts")
    cp.add_argument("--db", help="rolls sqlite (read-only) instead of --persons")
    cp.add_argument("--cache", default="data/biography_cache")
    cp.add_argument("--out", default=PROPOSALS_CSV)
    cp.add_argument("--registers", default=None,
                    help="comma-separated subset of register keys to run")
    cp.add_argument("--min-tier", default="possible",
                    choices=["confirmed", "probable", "possible"])
    cp.set_defaults(func=_cmd_crossref)

    rp = sub.add_parser("royals", help="build the royal family tree (Wikidata)")
    rp.add_argument("--cache", default="data/biography_cache")
    rp.add_argument("--out", default=None)
    rp.add_argument("--persons", help="also identify which of our people are royals")
    rp.add_argument("--db", help="rolls sqlite (read-only) instead of --persons")
    rp.set_defaults(func=_cmd_royals)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
