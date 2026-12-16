"""Persist the printed General Indexes into the corpus — the editors' curated
name authority, finally queryable.

Each Calendar volume closes with an editor-compiled index: canonical headwords,
their variant spellings, counties, capacities, and the printed pages where the
person or place appears. ``etl.aalt.index_parser`` has parsed these for a while,
but nothing stored the result — the project's best curated data went nowhere.

Two tables, and one enrichment pass:

* ``printed_index``          — one row per headword record, with page refs and
                               provenance (volume, leaf, column, raw line).
* ``printed_index_variants`` — canonical -> variant spelling pairs, from both
                               inline variants and 'See X' cross-references.
* ``enrich_person_variants`` — where an index PERSON record's reconstructed
                               name folds (etl.textnorm.fold_name) onto exactly
                               one existing person, its printed variants join
                               ``person_variants`` with source='printed-index',
                               so every layer that resolves names through
                               ``etl.people.person_index`` — offices, life
                               events, relationship extraction — inherits the
                               editors' spellings automatically.

Deterministic, idempotent per volume (re-ingest replaces that volume's rows),
short transactions so it can run beside the OCR ingest writers.

    python3 -m etl.aalt.index_ingest --db data/rolls_ocr_demo.db --all-cached
    python3 -m etl.aalt.index_ingest --db ... calendarofpatent06grea --enrich
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

from etl.db import connect, table_exists
from etl.io import log
from etl.textnorm import fold_name
from .index_parser import parse_index, variant_map

DEFAULT_CACHE = "data/aalt/tess_cache"


def ensure_schema(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS printed_index ("
        " id INTEGER PRIMARY KEY,"
        " volume_ia_id TEXT NOT NULL,"
        " headword TEXT NOT NULL,"
        " forename TEXT,"
        " entry_type TEXT,"            # person | place | subject
        " county TEXT,"
        " description TEXT,"
        " page_refs TEXT,"             # JSON list of printed page numbers
        " see TEXT, see_also TEXT,"    # cross-references (TEXT / JSON list)
        " name_fold TEXT,"             # fold_name of the reconstructed full name
        " confidence TEXT,"
        " leaf INTEGER, column INTEGER, raw TEXT)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pi_volume"
                 " ON printed_index(volume_ia_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pi_fold ON printed_index(name_fold)")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS printed_index_variants ("
        " id INTEGER PRIMARY KEY,"
        " volume_ia_id TEXT NOT NULL,"
        " canonical TEXT NOT NULL,"
        " variant TEXT NOT NULL,"
        " kind TEXT)")
    pv_cols = {r[1] for r in conn.execute(
        "PRAGMA table_info(printed_index_variants)")}
    if "kind" not in pv_cols:
        conn.execute("ALTER TABLE printed_index_variants ADD COLUMN kind TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_piv_canon"
                 " ON printed_index_variants(canonical)")
    # provenance columns, so index-sourced data is distinguishable
    for table, col, decl in (("person_variants", "source", "TEXT"),
                             ("location_variants", "source", "TEXT"),
                             ("locations", "county_source", "TEXT")):
        if table_exists(conn, table):
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    conn.commit()


def full_name(rec: dict) -> str | None:
    """Reconstruct reading order from the inverted index form:
    'Saraas, Walter de' -> 'Walter de Saraas'. Headword-only records (places,
    subjects, surname-only people) return the headword."""
    head = (rec.get("headword") or "").strip()
    if not head:
        return None
    fore = (rec.get("forename") or "").strip()
    return f"{fore} {head}".strip() if fore else head


def ingest_volume(conn, identifier: str, cache_dir: str, quiet: bool = False) -> int:
    """Parse one volume's index and (re)store it. Returns records stored."""
    recs, leaves = parse_index(identifier, cache_dir)
    if not recs:
        log(f"  {identifier}: no index found", quiet)
        return 0
    conn.execute("DELETE FROM printed_index WHERE volume_ia_id=?", (identifier,))
    conn.execute("DELETE FROM printed_index_variants WHERE volume_ia_id=?",
                 (identifier,))
    rows = []
    for r in recs:
        name = full_name(r)
        if not name:          # a rare parse artefact with no headword is noise
            continue
        rows.append((
            identifier, r.get("headword"), r.get("forename"), r.get("type"),
            r.get("county"), r.get("description"),
            json.dumps(r.get("page_refs") or []),
            r.get("see"), json.dumps(r.get("see_also") or []),
            fold_name(name) if name else None,
            r.get("confidence"), r.get("leaf"), r.get("column"), r.get("raw")))
        # sub-entries are the editor's person separation: each named sub-entry
        # is its own person under the shared surname
        for sub in (r.get("sub_entries") or []):
            if not sub.get("forename"):
                continue
            sname = f"{sub['forename']} {r.get('headword') or ''}".strip()
            rows.append((
                identifier, r.get("headword"), sub.get("forename"), "person",
                r.get("county"), sub.get("description"),
                json.dumps(sub.get("page_refs") or []),
                sub.get("see"), json.dumps(sub.get("see_also") or []),
                fold_name(sname), r.get("confidence"), r.get("leaf"),
                r.get("column"), sub.get("raw")))
    conn.executemany(
        "INSERT INTO printed_index (volume_ia_id, headword, forename, entry_type,"
        " county, description, page_refs, see, see_also, name_fold, confidence,"
        " leaf, column, raw) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    vrows = [(identifier, canon, v, info.get("type"))
             for canon, info in variant_map(recs).items()
             for v in info.get("variants") or []]
    conn.executemany(
        "INSERT INTO printed_index_variants (volume_ia_id, canonical, variant,"
        " kind) VALUES (?,?,?,?)", vrows)
    conn.commit()
    log(f"  {identifier}: {len(rows):,} index records, {len(vrows):,} variant pairs"
        f" ({len(leaves)} leaves)", quiet)
    return len(rows)


def enrich_person_variants(conn, quiet: bool = False) -> int:
    """Attach the editors' variant spellings to matched persons.

    Conservative: a printed head enriches a person only when its reconstructed
    name folds onto EXACTLY ONE existing person (fold ambiguity = skip), and
    only variants not already recorded are added. Never merges or renames."""
    from etl.people import person_index
    # self-cleaning re-derivation: printed-index spellings are DERIVED data,
    # so stale or poisoned rows from earlier extractions never accrete
    conn.execute("DELETE FROM person_variants WHERE source='printed-index'")
    idx = person_index(conn)
    # fold -> how many DISTINCT persons carry it (guard against fold collisions)
    fold_owners: dict[str, set] = {}
    for r in conn.execute("SELECT id, canonical_name FROM persons"):
        fold_owners.setdefault(fold_name(r[1]), set()).add(r[0])
    existing = {(r[0], (r[1] or "").lower()) for r in conn.execute(
        "SELECT person_id, variant_name FROM person_variants")}
    added = 0
    for rec in conn.execute(
            "SELECT headword, forename, name_fold FROM printed_index"
            " WHERE entry_type='person' AND name_fold IS NOT NULL"
            " AND confidence='high'"):
        pid = idx.get(rec[2])
        if pid is None or len(fold_owners.get(rec[2], ())) > 1:
            continue
        head, fore = rec[0], rec[1]
        for canon, variant in conn.execute(
                "SELECT canonical, variant FROM printed_index_variants"
                " WHERE canonical=? AND kind='person'", (head,)):
            vname = f"{fore} {variant}".strip() if fore else variant
            if (pid, vname.lower()) in existing:
                continue
            conn.execute(
                "INSERT INTO person_variants (person_id, variant_name, frequency,"
                " source) VALUES (?,?,1,'printed-index')", (pid, vname))
            existing.add((pid, vname.lower()))
            added += 1
    conn.commit()
    log(f"  person_variants: +{added:,} printed-index spellings", quiet)
    return added


def enrich_locations(conn, quiet: bool = False) -> tuple[int, int]:
    """The index's PLACE knowledge: variant spellings and county attribution.

    98% of printed place records carry the editor's county. Where an index
    place folds onto exactly one gazetteer location: (a) its printed variants
    join location_variants (source='printed-index'); (b) a NULL county is
    backfilled when every index record for that name agrees on one county
    (county_source='printed-index'). Existing counties are never overwritten."""
    conn.execute("DELETE FROM location_variants WHERE source='printed-index'")
    loc_by_fold: dict[str, set] = {}
    for r in conn.execute("SELECT id, canonical_name FROM locations"):
        loc_by_fold.setdefault(fold_name(r[1]), set()).add(r[0])
    for r in conn.execute("SELECT location_id, variant_name FROM location_variants"):
        loc_by_fold.setdefault(fold_name(r[1]), set()).add(r[0])
    existing = {(r[0], (r[1] or "").lower()) for r in conn.execute(
        "SELECT location_id, variant_name FROM location_variants")}
    added = counties = 0
    # fold -> {counties seen in the index}, and fold -> variants
    place_counties: dict[str, set] = {}
    for head, county in conn.execute(
            "SELECT headword, county FROM printed_index"
            " WHERE entry_type='place' AND confidence='high'"):
        if county:
            place_counties.setdefault(fold_name(head), set()).add(county)
    for canon, variant in conn.execute(
            "SELECT DISTINCT canonical, variant FROM printed_index_variants"
            " WHERE kind='place'"):
        owners = loc_by_fold.get(fold_name(canon), set())
        if len(owners) != 1:
            continue
        lid = next(iter(owners))
        if (lid, variant.lower()) in existing:
            continue
        conn.execute("INSERT INTO location_variants (location_id, variant_name,"
                     " frequency, source) VALUES (?,?,1,'printed-index')",
                     (lid, variant))
        existing.add((lid, variant.lower()))
        added += 1
    for r in conn.execute(
            "SELECT id, canonical_name FROM locations WHERE county IS NULL"):
        cs = place_counties.get(fold_name(r[1]), set())
        if len(cs) == 1:
            conn.execute("UPDATE locations SET county=?, county_source="
                         "'printed-index' WHERE id=? AND county IS NULL",
                         (next(iter(cs)), r[0]))
            counties += 1
    conn.commit()
    log(f"  location_variants: +{added:,} printed spellings;"
        f" counties backfilled: {counties:,}", quiet)
    return added, counties


def _volume_pages(conn) -> dict:
    """volume ia id -> {printed page -> [(entry_id, text_lower, location_id)]}
    — ONE builder for every page-reference linker (persons, places)."""
    vol_pages: dict[str, dict[int, list]] = {}
    for r in conn.execute(
            "SELECT v.volume_code, e.id, e.page_number, e.entry_text,"
            " e.location_id FROM entries e"
            " JOIN volumes v ON v.id = e.volume_id"
            " WHERE e.page_number IS NOT NULL AND v.volume_code LIKE '%/ia_%'"):
        ia_id = r[0].split("/ia_", 1)[1]
        vol_pages.setdefault(ia_id, {}).setdefault(r[2], []).append(
            (r[1], (r[3] or "").lower(), r[4]))
    return vol_pages


def _frag(head: str) -> str:
    """The distinctive fragment that must appear in an entry's text before a
    page-reference link attaches — a busy page never blanket-links everyone
    printed on it. Under 4 letters is not distinctive: caller must skip."""
    return re.sub(r"[^a-z]", "", (head or "").lower())[:8]


def link_index_refs(conn, quiet: bool = False) -> int:
    """Close the loop: the editors' PAGE REFERENCES become person↔entry links.

    For every high-confidence printed-index person whose name folds onto exactly
    one known person, find that volume's entries on the cited printed pages and
    link the person to them (method='printed-index') — gated on the entry text
    actually containing the surname, so a busy page never blanket-attaches
    everyone listed on it. Adds only links extraction missed; never removes."""
    import json as _json
    import re as _re
    from etl.people import person_index
    # NB no DELETE here. This pass writes entry links, not spellings, and it
    # used to open by deleting every person_variants row sourced from the
    # printed index -- a line copied from enrich_person_variants, which is the
    # pass that WRITES them. The documented rebuild runs this one, so the
    # corpus ended up with 0 editor-attested person spellings against 5,115
    # for places: the person page could not mark which spelling the editors
    # chose, and merge_from_index_variants had nothing to fold by and said so.
    idx = person_index(conn)
    fold_owners: dict[str, set] = {}
    for r in conn.execute("SELECT id, canonical_name FROM persons"):
        fold_owners.setdefault(fold_name(r[1]), set()).add(r[0])
    vol_pages = _volume_pages(conn)
    linked = {(r[0], r[1]) for r in conn.execute(
        "SELECT entry_id, person_id FROM entry_persons")}
    added = 0
    rows = conn.execute(
        "SELECT volume_ia_id, headword, name_fold, page_refs FROM printed_index"
        " WHERE entry_type='person' AND confidence='high'"
        " AND name_fold IS NOT NULL").fetchall()
    for vol, head, nf, refs in ((r[0], r[1], r[2], r[3]) for r in rows):
        pid = idx.get(nf)
        if pid is None or len(fold_owners.get(nf, ())) > 1:
            continue
        pages = vol_pages.get(vol)
        if not pages:
            continue
        frag = _frag(head)
        if len(frag) < 4:
            continue
        try:
            prefs = _json.loads(refs or "[]")
        except Exception:
            continue
        for pg in prefs:
            for eid, text, _eloc in pages.get(pg, ()):
                if (eid, pid) in linked or frag not in text.replace(" ", ""):
                    continue
                conn.execute(
                    "INSERT INTO entry_persons (entry_id, person_id, confidence,"
                    " method) VALUES (?,?,0.85,'printed-index')", (eid, pid))
                linked.add((eid, pid))
                added += 1
    conn.commit()
    log(f"  entry_persons: +{added:,} links from printed page references", quiet)
    return added


def link_place_refs(conn, quiet: bool = False) -> int:
    """The editors' page references become place-MENTION links (entry_places).

    Mirror of link_index_refs for places: a high-confidence printed-index
    PLACE record whose headword folds onto exactly one known location links
    that location to the volume's entries on its cited pages — gated on the
    entry text actually containing the place spelling, and skipping the
    entry's own dating place (entries.location_id already records that).
    Adds mentions extraction never saw; never removes."""
    import json as _json
    from etl.forenames import ALL_FORENAMES_LC
    from etl.locations import location_index
    from etl.textnorm import fold_name
    conn.execute(
        "CREATE TABLE IF NOT EXISTS entry_places ("
        " id INTEGER PRIMARY KEY,"
        " entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,"
        " location_id INTEGER NOT NULL REFERENCES locations(id) ON DELETE CASCADE,"
        " confidence REAL, method TEXT,"
        " UNIQUE(entry_id, location_id))")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entry_places_loc"
                 " ON entry_places(location_id)")
    lidx = location_index(conn)
    vol_pages = _volume_pages(conn)
    linked = {(r[0], r[1]) for r in conn.execute(
        "SELECT entry_id, location_id FROM entry_places")}
    added = 0
    for vol, head, refs in conn.execute(
            "SELECT volume_ia_id, headword, page_refs FROM printed_index"
            " WHERE entry_type='place' AND confidence='high'").fetchall():
        f = fold_name(head)
        if f in ALL_FORENAMES_LC:
            continue        # 'John' as a place headword is parse noise
        lid = lidx.get(f)
        pages = vol_pages.get(vol)
        if lid is None or not pages:
            continue
        frag = _frag(head)
        if len(frag) < 4:
            continue
        try:
            prefs = _json.loads(refs or "[]")
        except Exception:
            continue
        for pg in prefs:
            for eid, text, eloc in pages.get(pg, ()):
                if eloc == lid or (eid, lid) in linked \
                        or frag not in text.replace(" ", ""):
                    continue
                conn.execute(
                    "INSERT INTO entry_places (entry_id, location_id,"
                    " confidence, method) VALUES (?,?,0.85,'printed-index')",
                    (eid, lid))
                linked.add((eid, lid))
                added += 1
    conn.commit()
    log(f"  entry_places: +{added:,} place mentions from printed page"
        " references", quiet)
    return added


def cached_identifiers(cache_dir: str) -> list[str]:
    """Volume ids that have cached page TSVs to parse."""
    ids = set()
    for fn in os.listdir(cache_dir):
        m = re.match(r"(.+)_leaf\d+\.tsv$", fn)
        if m:
            ids.add(m.group(1))
    return sorted(ids)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.index_ingest", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("identifiers", nargs="*", help="IA volume ids (else --all-cached)")
    ap.add_argument("--db", required=True)
    ap.add_argument("--cache", default=DEFAULT_CACHE)
    ap.add_argument("--all-cached", action="store_true",
                    help="ingest every volume with cached TSVs")
    ap.add_argument("--enrich", action="store_true",
                    help="after ingest, add printed variants to person_variants")
    ap.add_argument("--link-refs", action="store_true",
                    help="link index persons to entries via printed page refs")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    ids = args.identifiers or (cached_identifiers(args.cache) if args.all_cached else [])
    if not ids and not (args.enrich or args.link_refs):
        ap.error("give volume ids, --all-cached, or --enrich")
    conn = connect(args.db)
    ensure_schema(conn)
    total = 0
    for ident in ids:
        total += ingest_volume(conn, ident, args.cache, args.quiet)
    if args.enrich or args.link_refs:
        # The page-ref linker resolves names through etl.people.person_index,
        # which reads the editors' spellings, so attaching them first is a
        # dependency and not a separate errand. The documented rebuild only
        # ever passed --link-refs, which is why the corpus holds 5,115 printed
        # place spellings and not one printed person spelling.
        enrich_person_variants(conn, args.quiet)
        enrich_locations(conn, args.quiet)
    if args.link_refs:
        link_index_refs(conn, args.quiet)
        link_place_refs(conn, args.quiet)
        link_subject_refs(conn, args.quiet)
        from etl.likelinks import link_like_entries
        link_like_entries(conn, args.quiet)
        # The same shorthand one level finer. `link_like_entries` answers a
        # whole entry that opens "The like of X"; `resolve_backrefs` answers
        # "the said John" where it stands, from the entry itself or from the
        # entries a clerk assumed at the reader's elbow. Both are the
        # calendars' shorthand and both are rebuilt from entry text, so one
        # flag has to own the pair: a corpus with one and not the other
        # strands the reader in exactly the places the other was built for.
        from etl.backrefs import resolve_backrefs
        resolve_backrefs(conn, quiet=args.quiet)
        scan_place_mentions(conn, args.quiet)
    n = conn.execute("SELECT count(*) FROM printed_index").fetchone()[0]
    log(f"printed_index now holds {n:,} records", args.quiet)
    conn.close()
    return 0




def scan_place_mentions(conn, quiet: bool = False, min_len: int = 5) -> int:
    """Corpus-wide place MENTIONS by text scan — the layer beyond the page-ref
    linker, which only reaches pages the printed indexes cite. Every location
    whose folded name is unique (etl.locations.location_index drops ambiguous
    folds) is looked up in the full-text index as an exact phrase; a match
    links the entry, gated on:

    * length ≥ min_len (short names — Lee, Ash, Ware — are ordinary words),
    * the spelling not being a forename (John-the-place is parse noise),
    * a CAPITALIZED occurrence in the raw text (places print capitalized; a
      lower-case hit is prose, e.g. the verb 'sale'),
    * the entry's own dating place staying excluded (location_id has it),
    * the WHOLE name: not followed by another letter, and never a month.
      The full-text index is trigram, so the phrase "Westminste" (a record
      cut by the OCR) matched every "Westminster" and the pattern had no
      closing boundary: 62,282 of its 62,316 links were Westminster's, and
      "March" took 12,169 of the month (measured 12 December 2026).
    * for a record with no county and no point, a name that is a word and
      not a place: an office title, an act's name, a king's name, or a
      word its own texts write lower-case at least WORD_SHARE of the time.
      Capitalised at an entry's start, "Commitment" took 7,906 links,
      "Edward I" and "Edward II" 6,900 and 6,895, "Queen" 3,760, "Castle"
      2,354, "Manor" 1,960 (measured 14 December 2026). Two of the 23
      records it empties are places too, unplaced so no link could say
      which: Worth (218 links, four counties, about 108 of them the
      surname "de Worth") and Hermitage (13).

    Self-cleaning for its own method tag, so re-runs re-derive rather than
    accrete. Deterministic; adds method='text-scan' at lower confidence than
    the editors' page references."""
    import re as _re
    from etl.dates import month_number
    from etl.forenames import ALL_FORENAMES_LC
    from etl.locations import location_index
    from etl.textnorm import fold_name
    conn.execute("DELETE FROM entry_places WHERE method='text-scan'")
    have = {r[1] for r in conn.execute("PRAGMA table_info(locations)")}
    tests = [t for c, t in (("county", "(county IS NOT NULL AND county <> '')"),
                            ("latitude", "latitude IS NOT NULL")) if c in have]
    placed = {r[0] for r in conn.execute(
        "SELECT id FROM locations WHERE " + " OR ".join(tests))} if tests else set()
    words = not_place_words(conn)
    lidx = location_index(conn)
    names = {}
    for r in conn.execute("SELECT id, canonical_name FROM locations"):
        name = (r[1] or "").strip()
        f = fold_name(name)
        if (len(name) >= min_len and lidx.get(f) == r[0]
                and f not in ALL_FORENAMES_LC and " " not in name[:1]
                and month_number(name) is None):
            names[r[0]] = name
    linked = {(r[0], r[1]) for r in conn.execute(
        "SELECT entry_id, location_id FROM entry_places")}
    added = 0
    not_places = 0
    for lid, name in names.items():
        if lid not in placed and is_a_word(name, words):
            not_places += 1
            continue
        # exact-phrase FTS candidates, then a capitalized-occurrence check
        pat = _re.compile(r"\b" + _re.escape(name) + r"(?![A-Za-z])")  # case-sensitive
        try:
            rows = conn.execute(
                "SELECT e.id, e.entry_text, e.location_id FROM entries_fts f"
                " JOIN entries e ON e.id = f.rowid WHERE entries_fts MATCH ?",
                ('"' + name.replace('"', '') + '"',)).fetchall()
        except Exception:
            continue                       # odd phrase syntax — skip the name
        if lid not in placed and written_lowercase(name, rows) >= WORD_SHARE:
            not_places += 1
            continue
        for eid, text, eloc in rows:
            if eloc == lid or (eid, lid) in linked:
                continue
            if not pat.search(text or ""):
                continue                   # lower-case = prose, not the place
            conn.execute(
                "INSERT OR IGNORE INTO entry_places (entry_id, location_id,"
                " confidence, method) VALUES (?,?,0.7,'text-scan')",
                (eid, lid))
            linked.add((eid, lid))
            added += 1
    conn.commit()
    if not quiet:
        print(f"scan_place_mentions: +{added} text-scan mentions"
              f" across {len(names)} unambiguous places; {not_places} refused"
              f" as words, not places", file=sys.stderr)
    return added


# A word its own texts write lower-case this often is a word, not a place.
# Measured on the served corpus, 14 December 2026, over the 532 one-word
# names of unplaced records the scan linked: the words sit at 0.83 to 1.00
# (Letter 0.83, Brother 0.93, Castle 0.94, Manor 0.96, Bishop 0.98,
# Touching 0.99) and the places at 0.76 or below (Divisas, Devizes, 0.76;
# Stone 0.64; Hampstead 0.49; Assisi 0.31). The cut sits in the gap.
WORD_SHARE = 0.80


def not_place_words(conn) -> set:
    """Folded names that are words and not places, from the corpus's own
    tables: the offices' titles, the acts' names, the kings' names."""
    from etl.textnorm import fold_name
    from etl.itemtypes import TYPE_LABELS
    out = {fold_name(k) for k in TYPE_LABELS} | {fold_name(v) for v in TYPE_LABELS.values()}
    if table_exists(conn, "offices"):
        out |= {fold_name(t) for (t,) in conn.execute(
            "SELECT DISTINCT title FROM offices WHERE title IS NOT NULL")}
    if table_exists(conn, "monarchs"):
        out |= {fold_name(n) for (n,) in conn.execute("SELECT name FROM monarchs")}
        out |= {"forename:" + fold_name(n.split()[0]) for (n,) in conn.execute(
            "SELECT name FROM monarchs") if n}
    return out - {""}


def is_a_word(name: str, words: set) -> bool:
    """An office title, an act's name or a king's name, whole; or a king's
    forename with a regnal number however the OCR read it ("Edward IT")."""
    import re as _re
    from etl.textnorm import fold_name
    if fold_name(name) in words:
        return True
    parts = name.split()
    return (len(parts) == 2 and "forename:" + fold_name(parts[0]) in words
            and bool(_re.fullmatch(r"[IVXLTl1]{1,4}\.?", parts[1])))


def written_lowercase(name: str, rows) -> float:
    """The share of a one-word name's occurrences in these texts written in
    lower case; 0.0 for a name of more than one word."""
    import re as _re
    word = name.strip().rstrip("'.")
    if not _re.fullmatch(r"[A-Za-z]{3,}", word):
        return 0.0
    low = _re.compile(r"\b" + _re.escape(word.lower()) + r"(?![A-Za-z])")
    cap = _re.compile(r"\b" + _re.escape(word[0].upper() + word[1:].lower())
                      + r"(?![A-Za-z])")
    n_low = n_cap = 0
    for row in rows:
        text = row[1] or ""
        n_low += len(low.findall(text))
        n_cap += len(cap.findall(text))
    return n_low / (n_low + n_cap) if n_low + n_cap else 0.0




def link_subject_refs(conn, quiet: bool = False) -> int:
    """The editors' SUBJECT headwords become searchable entry tags.

    Beyond persons and places, the printed indexes carry thematic heads —
    Murage, Mortmain, Wardship, Novel disseisin, Hanaper, with page
    references. Those page refs tag the volume's entries on the cited pages
    (entry_subjects), so a search for the editors' term surfaces the entries
    THEY filed under it even where the entry text words it differently.

    WHICH HEADS COUNT is not decided here and must not be. It used to be, by
    reading printed_index.entry_type='subject' and applying six shape gates,
    and that filter is measurably the wrong one: of the 923 heads
    etl/subjectvocab.py gates out of the same indexes, 640 are NEVER once
    typed 'subject', while the rows that ARE so typed are led by "John"
    (1,742), "William" (1,173) and the run-on marks '>' and '»'. The old
    filter is what put "Relea", "Be oe", "Florum" and "Ponte" among the
    editors' subjects. The vocabulary now comes from data/aalt/
    subject_categories.csv, where a curator can see every term and refuse
    one; if that file is absent nothing is tagged, which is the safe failure.

    CONFIDENCE is the one thing this pass can say honestly about precision.
    The editors indexed a PAGE and the median scanned page holds 6 entries,
    so a heading normally reaches a neighbour as well: `inferred`. But 3,550
    of the 52,600 scanned pages hold exactly ONE entry, and there the
    editors' heading can only be about that entry: `exact`. Self-cleaning;
    deterministic."""
    from etl.subjectcats import load as load_categories
    conn.execute(
        "CREATE TABLE IF NOT EXISTS entry_subjects ("
        " id INTEGER PRIMARY KEY,"
        " entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,"
        " subject TEXT NOT NULL, source TEXT,"
        " UNIQUE(entry_id, subject))")
    if "confidence" not in {r[1] for r in conn.execute(
            "PRAGMA table_info(entry_subjects)")}:
        conn.execute("ALTER TABLE entry_subjects ADD COLUMN confidence TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_entry_subjects_subj"
                 " ON entry_subjects(subject)")
    conn.execute("DELETE FROM entry_subjects WHERE source='printed-index'")
    vocab = load_categories()
    if not vocab:
        if not quiet:
            print("link_subject_refs: no derived vocabulary"
                  " (run etl.subjectcats); nothing tagged", file=sys.stderr)
        return 0
    vol_pages = _volume_pages(conn)
    added = 0
    for vol, head, refs in conn.execute(
            "SELECT volume_ia_id, headword, page_refs FROM printed_index"
            " WHERE COALESCE(page_refs,'[]') NOT IN ('[]','')").fetchall():
        row = vocab.get((head or "").strip().strip(" .,;:'\"[]()").lower())
        if row is None:
            continue
        pages = vol_pages.get(vol)
        if not pages:
            continue
        try:
            prefs = json.loads(refs or "[]")
        except ValueError:
            continue
        for pg in prefs:
            on_page = pages.get(pg, ())
            # The editors' own resolution: one entry on the page means the
            # heading can only be about it; several means it may be a
            # neighbour's.
            conf = "exact" if len(on_page) == 1 else "inferred"
            for eid, _text, _eloc in on_page:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO entry_subjects (entry_id, subject,"
                    " source, confidence) VALUES (?,?,'printed-index',?)",
                    (eid, row["term"], conf))
                added += cur.rowcount
    conn.commit()
    if not quiet:
        exact = conn.execute("SELECT COUNT(*) FROM entry_subjects"
                             " WHERE confidence='exact'").fetchone()[0]
        print(f"link_subject_refs: +{added} editor subject tags"
              f" from {len(vocab)} derived terms ({exact} exact,"
              f" the rest filed by a page holding several entries)",
              file=sys.stderr)
    return added


if __name__ == "__main__":
    sys.exit(main())
