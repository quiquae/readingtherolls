#!/usr/bin/env python3
"""Reconcile the person authority list against Wikidata.

Turns REF's *decorative* person links (``persons.wikidata_url`` currently holds a
Wikidata **search URL**, not a resolved entity) into real, cited authority IDs —
and populates the federation hub's ``person_same_as`` table so the interoperability
layer stops being empty (docs/FEDERATION.md §6).

Ported from Galleria Borghese's ``Authors/etl/reconcile.py`` and adapted to the
medieval-English corpus, which is a harder reconciliation problem:

* **Latinised names.** The Calendars romanise surnames — *de Mortuo Mari* for
  Mortimer, *de Monte Acuto* for Montagu, *de Valencia* for Valence — so a raw
  Wikidata search misses them. We query several de-Latinised name forms.
* **Conflation envelopes.** The deterministic matcher merges same-named
  grandfather/father/son magnates, so a person's floruit range can span 140
  years and several real people fall inside it. Following the project's own
  matching doctrine (docs/METHODS.md, "never crown one"), when several Wikidata
  namesakes are individually compelling we attach them ALL as ``probableSameAs``
  rather than guessing which generation the record means.
* **Titles as the disambiguator.** REF already extracts a ``titles`` field
  (*earl of Surrey*, *bishop of …*). Those tokens survive Latinisation and are
  the single strongest signal that a Wikidata candidate is the right person —
  a signal the Borghese original did not have.

Nothing is blind-written. The default run is READ-ONLY and produces a review CSV
(every target, its best match, alternates, scores, and the basis for each) plus
an idempotent apply-SQL. ``--apply <db>`` writes the confirmed links into the
given database (use a copy first) via the project's own ``federate.ensure_schema``.

    python3 -m etl.reconcile data/rolls.db --limit 40
    python3 -m etl.reconcile data/rolls.db --min-entries 50 --out data/person_reconciliation_review.csv
    python3 -m etl.reconcile data/rolls.db --limit 40 --apply /tmp/rolls_copy.db

The Wikidata API is reached through ``curl`` because this machine's
Python.framework fails system-cert verification (SSL CERTIFICATE_VERIFY_FAILED)
while curl works — the same lesson the Borghese port already paid for.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sqlite3

from etl.db import connect as db_connect
from etl.nameparts import PARTICLE_TOKENS
from etl.net import user_agent
import subprocess
import sys
import time
import urllib.parse
from collections import Counter

UA = user_agent("reconcile")

# --- Wikidata property ids we read -----------------------------------------
P_INSTANCE_OF = "P31"     # Q5 == human
P_BIRTH = "P569"
P_DEATH = "P570"
P_VIAF = "P214"
P_ODNB = "P1415"          # Oxford DNB id
P_COUNTRY_CITIZEN = "P27"

# ---------------------------------------------------------------------------
# Name handling — de-Latinisation and tokenisation (all pure; unit-tested)
# ---------------------------------------------------------------------------

# Well-attested Latin ablative surname forms in the Calendars -> the vernacular
# a modern authority (Wikidata/ODNB) files them under. Deliberately a curated
# list, not a generative rule: the transformation is name-specific and an
# over-clever rule would mint wrong queries. Extend as needed — a miss only
# means "no candidate found", never a wrong link (the title/year gates catch that).
_DELATIN = {
    "mortuo mari": "Mortimer",
    "monte acuto": "Montagu",
    "monte forti": "Montfort",
    "bello campo": "Beauchamp",
    "bello monte": "Beaumont",
    "valencia": "Valence",
    "warenna": "Warenne",
    "britannia": "Brittany",
    "insula": "Lisle",
    "sancto johanne": "St John",
    "sancto amando": "St Amand",
    "ferrariis": "Ferrers",
    "furnellis": "Furnivall",
    "vernon": "Vernon",
    "clara": "Clare",
    "gloucestria": "Gloucester",
    "cantia": "Kent",
    "windesovere": "Windsor",
}

# Latin forename forms -> English (the sample corpus is mostly anglicised
# already, but a few slip through). Small on purpose.
_FORENAME_LA = {
    "willelmus": "William", "galfridus": "Geoffrey", "radulphus": "Ralph",
    "johannes": "John", "henricus": "Henry", "ricardus": "Richard",
    "rogerus": "Roger", "robertus": "Robert", "hugo": "Hugh",
    "gilbertus": "Gilbert", "walterus": "Walter",
}

_PARTICLES = PARTICLE_TOKENS   # THE shared particle lexicon (etl.nameparts)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def _scribal_yi(s: str) -> str:
    """Coarse scribal fold: medieval 'y' is very often modern 'i'
    (Clynton→Clinton, Wylughby→Wilughby). Cheap, and only ever an extra query."""
    return re.sub(r"[yY]", lambda m: "i" if m.group().islower() else "I", s)


def de_latinize(name: str) -> list[str]:
    """Return de-duplicated Wikidata query forms for a (possibly Latinised) person
    name, most-likely-to-resolve first. Always includes the raw name.

    The key move (learned from real misses): substitute the Latin surname **in
    place, preserving the particle** — 'John de Warenna' → 'John de Warenne', not
    'John Warenne' — because Wikidata files the man as 'John de Warenne' and a
    search that drops the 'de' returns nothing."""
    name = _norm(name)
    forms: list[str] = []

    def add(f: str) -> None:
        f = _norm(f)
        if f and f not in forms:
            forms.append(f)

    add(name)
    low = name.lower()

    # in-place curated Latin→vernacular substitution, particles preserved
    # (longest key first so "monte acuto" wins over any shorter overlap)
    subbed = name
    for la in sorted(_DELATIN, key=len, reverse=True):
        if la in low:
            subbed = re.sub(re.escape(la), _DELATIN[la], subbed, flags=re.I)
    if subbed != name:
        add(subbed)

    # coarse scribal y→i variant of the raw and substituted forms
    for base in (name, subbed):
        add(_scribal_yi(base))

    # last-resort generic forms: forename (de-Latinised) + de-noised surname
    toks = name.split()
    forename = _FORENAME_LA.get(toks[0].lower(), toks[0]) if toks else ""
    tail = [t for t in toks[1:] if t.lower() not in _PARTICLES]
    if tail:
        add(f"{forename} {' '.join(tail)}")
        add(f"{forename} {tail[-1]}")   # forename + last surname token alone
    return forms


_TITLE_STOP = {
    "of", "de", "la", "le", "the", "castle", "castel", "and", "in", "at",
    "lord", "sir", "master", "count",
}
# minor spelling normalisation so scribal title variants meet the modern form
_TITLE_FOLD = {
    "surraye": "surrey", "surrye": "surrey", "salis": "salisbury",
    "pembrocke": "pembroke", "pembrek": "pembroke", "herteford": "hertford",
    "gloucestre": "gloucester", "wynchestre": "winchester",
    "winchester": "winchester", "hereford": "hereford",
}


def title_tokens(titles: str) -> set[str]:
    """Meaningful lowercase tokens from a ';'-separated titles field.
    'earl of Surraye; earl of Surrey' -> {'earl','surrey'} (folded)."""
    out: set[str] = set()
    for raw in re.split(r"[;,]", titles or ""):
        for tok in re.findall(r"[a-zA-Z]+", raw.lower()):
            if len(tok) < 3 or tok in _TITLE_STOP:
                continue
            out.add(_TITLE_FOLD.get(tok, tok))
    return out


# ---------------------------------------------------------------------------
# Wikidata access (network) — routed through curl (see module docstring)
# ---------------------------------------------------------------------------

def _cache_path(cache_dir: str, url: str) -> str:
    h = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
    return os.path.join(cache_dir, h + ".json")


def api(url: str, cache_dir: str | None) -> dict:
    if cache_dir:
        cp = _cache_path(cache_dir, url)
        if os.path.exists(cp):
            try:
                return json.load(open(cp, encoding="utf-8"))
            except Exception:
                pass
    data: dict = {}
    for attempt in range(4):
        try:
            p = subprocess.run(
                ["curl", "-s", "-m", "25", "-A", UA, url],
                capture_output=True, text=True,
            )
            if p.returncode == 0 and p.stdout.strip():
                data = json.loads(p.stdout)
                break
        except Exception:
            pass
        time.sleep(1.5 * (attempt + 1))
    if cache_dir and data:
        os.makedirs(cache_dir, exist_ok=True)
        try:
            json.dump(data, open(_cache_path(cache_dir, url), "w", encoding="utf-8"))
        except Exception:
            pass
    return data


def search(name: str, cache_dir, lang: str = "en") -> list[dict]:
    u = ("https://www.wikidata.org/w/api.php?action=wbsearchentities"
         f"&search={urllib.parse.quote(name)}&language={lang}&uselang={lang}"
         "&type=item&limit=7&format=json")
    return api(u, cache_dir).get("search", []) or []


def get_entities(ids: list[str], cache_dir) -> dict:
    if not ids:
        return {}
    u = ("https://www.wikidata.org/w/api.php?action=wbgetentities"
         f"&ids={'|'.join(ids)}&props=claims|labels|descriptions"
         "&languages=en&format=json")
    return api(u, cache_dir).get("entities", {}) or {}


def claims_all(ent: dict, pid: str) -> list:
    out = []
    for cl in ent.get("claims", {}).get(pid, []):
        try:
            v = cl["mainsnak"]["datavalue"]["value"]
            out.append(v["id"] if isinstance(v, dict) and "id" in v else v)
        except Exception:
            pass
    return out


def claim_val(ent: dict, pid: str):
    a = claims_all(ent, pid)
    return a[0] if a else None


def claim_year(ent: dict, pid: str):
    try:
        t = ent["claims"][pid][0]["mainsnak"]["datavalue"]["value"]["time"]
        m = re.search(r"([+-]\d+)-", t)
        return int(m.group(1)) if m else None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Scoring (pure; unit-tested) — human + titles + floruit + name/context
# ---------------------------------------------------------------------------

def _year(v) -> int | None:
    try:
        return int(str(v)[:4])
    except Exception:
        return None


def ranges_overlap(a0, a1, b0, b1, max_life: int = 90) -> bool:
    """Does attestation window [a0,a1] overlap a lifespan [b0,b1]?

    Medieval Wikidata records are frequently birth-only or death-only. Filling a
    missing endpoint with the *known* one would collapse the life to a single
    year and wrongly reject the common case — a person attested as an adult, born
    years earlier. So an open-ended lifespan is widened by a plausible maximum
    lifespan instead: birth-only -> [birth, birth+max_life]; death-only ->
    [death-max_life, death]."""
    if None in (a0, a1) or (b0 is None and b1 is None):
        return False
    if b0 is None:            # death known, birth unknown
        b0 = b1 - max_life
    if b1 is None:            # birth known, death unknown
        b1 = b0 + max_life
    return a0 <= b1 and b0 <= a1


def score_candidate(person: dict, label: str, desc: str, is_human: bool,
                    wd_birth, wd_death) -> tuple[int, list[str]]:
    """Return (score, reasons). Higher is better; a non-human is disqualified."""
    reasons: list[str] = []
    if not is_human:
        return -99, ["not a human (P31≠Q5)"]
    score = 3
    reasons.append("human")

    hay = f"{label} {desc}".lower()

    # --- titles: the medieval disambiguator (survives Latinisation) ---
    # word-boundary match so 'kent' can't fire inside 'Kentish', 'york' inside 'New York'
    ptitles = title_tokens(person.get("titles") or "")
    hits = sorted(t for t in ptitles
                  if len(t) >= 4 and re.search(rf"\b{re.escape(t)}\b", hay))
    if hits:
        bump = min(6, 2 * len(hits))
        score += bump
        reasons.append("title:" + "+".join(hits) + f"(+{bump})")

    # --- floruit overlap against the (possibly wide) attestation envelope ---
    fmin, fmax = _year(person.get("date_min")), _year(person.get("date_max"))
    if fmin and fmax and (wd_birth or wd_death):
        if ranges_overlap(fmin, fmax, wd_birth, wd_death):
            score += 3
            reasons.append(f"floruit∩({wd_birth or '?'}–{wd_death or '?'})")
        else:
            score -= 2
            reasons.append(f"floruit✗({wd_birth or '?'}–{wd_death or '?'})")

    # --- forename agreement ---
    pf = (person.get("forename") or (person.get("display_name") or "").split(" ")[:1] or [""])
    pf = (pf[0] if isinstance(pf, list) else pf).lower()
    if pf and pf in hay.split():
        score += 1
        reasons.append("forename")

    # --- context words ---
    if any(w in hay for w in ("english", "england", "britain", "britannia")):
        score += 1
        reasons.append("english")
    if person.get("is_religious") and any(
            w in hay for w in ("bishop", "abbot", "prior", "canon", "clerk",
                               "archbishop", "monk", "cleric", "ecclesiastic")):
        score += 1
        reasons.append("religious✓")
    return score, reasons


# tier thresholds: a link is only "confirmed" when a title match OR a floruit
# overlap corroborates the human hit. Score of exactly 3 == "human, nothing else".
def tier_for(score: int, corroborated: bool) -> str:
    if score >= 9 and corroborated:
        return "high"
    if score >= 6 and corroborated:
        return "good"
    if score >= 4:
        return "fair"
    if score >= 3:
        return "weak"
    return "none"


RELATION = {"high": "sameAs", "good": "probableSameAs", "fair": "probableSameAs"}


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def load_targets(db_path: str, min_entries: int, limit: int, offset: int) -> list[dict]:
    conn = db_connect(db_path, readonly=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """SELECT id, canonical_name, display_name, forename, surname,
                  date_min, date_max, n_entries, entry_count, titles, is_religious,
                  wikidata_url, odnb_url
             FROM persons
            WHERE surname IS NOT NULL AND surname <> ''
              AND COALESCE(n_entries, entry_count, 0) >= ?
            ORDER BY COALESCE(n_entries, entry_count, 0) DESC
            LIMIT ? OFFSET ?""",
        (min_entries, limit, offset),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def reconcile_person(person: dict, cache_dir) -> dict:
    """Search Wikidata and grade every candidate for one person record.
    Returns a review row with the best match and any co-equal alternates."""
    name = person.get("display_name") or person.get("canonical_name") or ""
    forms = de_latinize(name)
    seen: dict[str, dict] = {}
    for form in forms:
        cands = search(form, cache_dir, "en")
        if not cands:
            continue
        ents = get_entities([c["id"] for c in cands][:7], cache_dir)
        for c in cands:
            qid = c["id"]
            if qid in seen:
                continue
            e = ents.get(qid, {})
            is_human = "Q5" in claims_all(e, P_INSTANCE_OF)
            wb, wd = claim_year(e, P_BIRTH), claim_year(e, P_DEATH)
            label = (e.get("labels", {}).get("en") or {}).get("value", "") or c.get("label", "")
            desc = (e.get("descriptions", {}).get("en") or {}).get("value", "") or c.get("description", "")
            sc, reasons = score_candidate(person, label, desc, is_human, wb, wd)
            corroborated = any(r.startswith(("title:", "floruit∩")) for r in reasons)
            seen[qid] = {
                "qid": qid, "label": label, "desc": desc, "score": sc,
                "reasons": reasons, "corroborated": corroborated,
                "birth": wb, "death": wd,
                "viaf": claim_val(e, P_VIAF) or "", "odnb": claim_val(e, P_ODNB) or "",
            }
        if any(v["score"] >= 6 for v in seen.values()):
            break  # a strong hit on this form; stop spending API calls

    ranked = sorted(seen.values(), key=lambda v: v["score"], reverse=True)
    row = {
        "person_id": person["id"], "name": name,
        "query_forms": " | ".join(forms),
        "floruit": f"{_year(person.get('date_min')) or ''}–{_year(person.get('date_max')) or ''}",
        "titles": (person.get("titles") or "")[:60],
        "n_entries": person.get("n_entries") or person.get("entry_count") or 0,
        "tier": "none", "relation": "", "qid": "", "wd_label": "", "wd_desc": "",
        "wd_years": "", "viaf": "", "odnb": "", "basis": "",
        "alt_qids": "", "n_candidates": len(ranked),
    }
    if not ranked or ranked[0]["score"] < 3:
        return row
    best = ranked[0]
    tier = tier_for(best["score"], best["corroborated"])
    row.update({
        "tier": tier, "relation": RELATION.get(tier, ""),
        "qid": best["qid"], "wd_label": best["label"], "wd_desc": best["desc"],
        "wd_years": f"{best['birth'] or '?'}–{best['death'] or '?'}",
        "viaf": best["viaf"], "odnb": best["odnb"],
        "basis": ", ".join(best["reasons"]),
    })
    # "never crown one": co-equal alternates (also strong, different years =>
    # a different generation inside the conflation envelope) are all kept as
    # probableSameAs candidates for the curator.
    alts = [c for c in ranked[1:]
            if c["score"] >= 6 and c["corroborated"] and c["qid"] != best["qid"]]
    if alts:
        row["alt_qids"] = "; ".join(
            f"{c['qid']}({c['label']};{c['birth'] or '?'}-{c['death'] or '?'})" for c in alts[:4]
        )
        if tier == "high":            # more than one strong -> downgrade, don't guess
            row["tier"] = "good"
            row["relation"] = "probableSameAs"
            row["basis"] += " | multiple strong candidates → probableSameAs (record conflates namesakes)"
    return row


def _alt_qids(alt_field: str) -> list[str]:
    """Extract the QID from each '; '-joined alternate 'Q123(label;years)' chunk.
    Split on '; ' (the exact join separator) and take the token before '(', so a
    ';' or a stray 'Q…' inside a label can never inject a spurious QID."""
    out = []
    for chunk in (alt_field or "").split("; "):
        qid = chunk.split("(", 1)[0].strip()
        if re.fullmatch(r"Q\d+", qid):
            out.append(qid)
    return out


def _apply(apply_db: str, rows: list[dict]) -> tuple[int, int]:
    """Write the reviewed links into apply_db. Idempotent. Returns
    (n_links, n_persons_upgraded).

    `rows` are review rows — the same dicts written to (and read back from) the
    CSV — so what lands is exactly what a curator sees and edits, never a fresh
    recomputation."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from etl import federate  # the project's own hub schema
    conn = db_connect(apply_db)
    federate.ensure_schema(conn)
    n_links = n_persons = 0
    for r in rows:
        pid = int(r["person_id"])
        links = []
        if r.get("qid") and r.get("relation"):
            links.append((r["qid"], r["relation"], _conf(r.get("tier"))))
        for qid in _alt_qids(r.get("alt_qids")):
            links.append((qid, "probableSameAs", 0.5))
        for qid, rel, conf in links:
            uri = "http://www.wikidata.org/entity/" + qid
            conn.execute(
                "INSERT OR REPLACE INTO person_same_as(person_id, external_uri, relation, confidence)"
                " VALUES(?,?,?,?)", (pid, uri, rel, conf))
            n_links += 1
        # upgrade the decorative search-URL stub to the resolved entity, but only
        # for an unambiguous high-confidence singleton — and NEVER clobber a URL a
        # curator already resolved: guard on status<>'confirmed' and an existing
        # value that is still a search stub (the pipeline preserves this column,
        # etl/people.py uses COALESCE).
        if r.get("tier") == "high" and not r.get("alt_qids") and r.get("qid"):
            sets = ["wikidata_url = ?"]
            vals: list = ["https://www.wikidata.org/wiki/" + r["qid"]]
            if r.get("odnb"):
                sets.append("odnb_url = ?")
                vals.append("https://www.oxforddnb.com/view/10.1093/ref:odnb/" + str(r["odnb"]))
            vals.append(pid)
            cur = conn.execute(
                f"UPDATE persons SET {', '.join(sets)} WHERE id = ? "
                "AND COALESCE(status,'') <> 'confirmed' "
                "AND (wikidata_url IS NULL OR wikidata_url LIKE '%search=%')", vals)
            n_persons += cur.rowcount
    conn.commit()
    conn.close()
    return n_links, n_persons


def cache_labels(cache_dir: str) -> dict[str, dict]:
    """Every Wikidata id we have already fetched: English label, description
    and lifespan. Read from the reconciliation cache on disk, so this needs no
    network and can run on any machine that has the cache.

    The lifespan is what lets the site say that a candidate born in 1443
    cannot be the man attested in 1290 — a name match alone will happily
    propose him."""
    out: dict[str, dict] = {}
    if not os.path.isdir(cache_dir):
        return out
    for name in os.listdir(cache_dir):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(cache_dir, name), encoding="utf-8") as f:
                j = json.load(f)
        except (OSError, ValueError):
            continue
        for qid, e in (j.get("entities") or {}).items():
            lab = ((e.get("labels") or {}).get("en") or {}).get("value")
            desc = ((e.get("descriptions") or {}).get("en") or {}).get("value")
            if lab:
                out[qid] = {"label": lab, "description": desc or "",
                            "birth": claim_year(e, P_BIRTH),
                            "death": claim_year(e, P_DEATH)}
        for s in (j.get("search") or []):          # search hits carry them too
            if s.get("id") and s.get("label"):
                out.setdefault(s["id"], {"label": s["label"],
                                         "description": s.get("description") or "",
                                         "birth": None, "death": None})
    return out


def label_links(db_path: str, cache_dir: str, quiet: bool = False) -> int:
    """Name every authority link in the database. Idempotent."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from etl import federate
    labels = cache_labels(cache_dir)
    conn = db_connect(db_path)
    federate.ensure_schema(conn)
    wanted = {m.group(1) for (uri,) in conn.execute(
        "SELECT external_uri FROM person_same_as")
        if (m := re.search(r"(Q\d+)$", uri or ""))}
    wanted |= {m.group(1) for (uri,) in conn.execute(
        "SELECT wikidata_url FROM persons WHERE wikidata_url IS NOT NULL")
        if (m := re.search(r"(Q\d+)$", uri or ""))}
    rows = [(q, labels[q]["label"], labels[q]["description"],
             labels[q]["birth"], labels[q]["death"])
            for q in sorted(wanted) if q in labels]
    conn.executemany("INSERT OR REPLACE INTO wikidata_labels (qid, label,"
                     " description, birth_year, death_year) VALUES (?,?,?,?,?)",
                     rows)
    conn.commit()
    if not quiet:
        print(f"named {len(rows)} of {len(wanted)} linked Wikidata ids"
              f" from {len(labels)} cached", file=sys.stderr)
    conn.close()
    return len(rows)


def read_review(path: str) -> list[dict]:
    """Load a (possibly curator-edited) review CSV back into rows for --apply, so
    the human's edits/removals are what actually gets written."""
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _conf(tier: str) -> float:
    return {"high": 0.9, "good": 0.6, "fair": 0.4}.get(tier, 0.3)


REVIEW_COLS = ["person_id", "name", "floruit", "titles", "n_entries", "tier",
               "relation", "qid", "wd_label", "wd_desc", "wd_years", "viaf",
               "odnb", "basis", "alt_qids", "n_candidates", "query_forms"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.reconcile", description=__doc__)
    ap.add_argument("db_path")
    ap.add_argument("--min-entries", type=int, default=50,
                    help="only reconcile persons attested at least this many times")
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--out", default=None, help="review CSV path (default data/person_reconciliation_review.csv)")
    ap.add_argument("--cache", default=None, help="Wikidata JSON cache dir (default data/reconcile_cache)")
    ap.add_argument("--apply", default=None, metavar="DB",
                    help="write the reviewed links into this DB (use a COPY first)")
    ap.add_argument("--from-review", default=None, metavar="CSV",
                    help="apply an already-reviewed CSV verbatim (no Wikidata calls); "
                         "the human-in-the-loop path — edit/trim the CSV, then apply it")
    ap.add_argument("--labels", action="store_true",
                    help="fill wikidata_labels from the cache and stop"
                         " (offline; names every authority link on the site)")
    args = ap.parse_args(argv)

    if args.labels:
        data_dir = os.path.dirname(args.db_path) or "."
        label_links(args.apply or args.db_path,
                    args.cache or os.path.join(data_dir, "reconcile_cache"))
        return 0

    # Two-step (curated) path: apply exactly the rows a human left in the CSV.
    if args.from_review:
        if not args.apply:
            print("--from-review needs --apply <db> (nothing to do otherwise)", file=sys.stderr)
            return 2
        rows = read_review(args.from_review)
        n_links, n_persons = _apply(args.apply, rows)
        print(f"applied {args.from_review} -> {args.apply}: {n_links} person_same_as links, "
              f"{n_persons} persons upgraded to resolved IDs", file=sys.stderr)
        return 0

    if not os.path.exists(args.db_path):
        print(f"DB not found: {args.db_path}", file=sys.stderr)
        return 2
    data_dir = os.path.dirname(args.db_path) or "."
    out = args.out or os.path.join(data_dir, "person_reconciliation_review.csv")
    cache = args.cache or os.path.join(data_dir, "reconcile_cache")

    targets = load_targets(args.db_path, args.min_entries, args.limit, args.offset)
    print(f"reconciling {len(targets)} persons (min_entries={args.min_entries}) against Wikidata…",
          file=sys.stderr)
    rows = []
    for i, p in enumerate(targets, 1):
        row = reconcile_person(p, cache)
        rows.append(row)
        print(f"{i:4}/{len(targets)}  {row['name'][:34]:34} -> {row['qid']:10} {row['tier']:5} "
              f"{row['wd_label'][:24]}", file=sys.stderr)
        time.sleep(0.15)   # be polite to the Wikidata API on large runs

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=REVIEW_COLS)
        w.writeheader()
        w.writerows(rows)
    print(f"\nreview written: {out}", file=sys.stderr)
    breakdown = Counter(r["tier"] for r in rows)
    for t in ("high", "good", "fair", "weak", "none"):
        if breakdown.get(t):
            print(f"  {breakdown[t]:4}  {t}", file=sys.stderr)

    if args.apply:
        # single-shot: apply exactly the rows just written to the CSV
        n_links, n_persons = _apply(args.apply, rows)
        print(f"\napplied to {args.apply}: {n_links} person_same_as links, "
              f"{n_persons} persons upgraded to resolved IDs", file=sys.stderr)
    else:
        print(f"\n(dry run — review/edit {out}, then apply it with "
              "--from-review <csv> --apply <db-copy>)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
