"""Build data/rolls.db from the REF corpus files.

Usage:
    python3 -m etl.build --source REF --out data/rolls.db [--limit N]
                         [--volumes SUBSTR] [--quiet]

The build is atomic: everything is written to <out>.tmp and renamed into
place only on success. Re-running rebuilds from scratch.

For constrained environments (CI step timeouts), the build can also run in
resumable stages sharing a state file:

    python3 -m etl.build --stage parse    --source REF --state data/work/etl_state.pkl
    python3 -m etl.build --stage persons  --state data/work/etl_state.pkl [--chunk N]
    ... repeat 'persons' until it reports done ...
    python3 -m etl.build --stage write    --state data/work/etl_state.pkl --out data/rolls.db
    python3 -m etl.build --stage fts      --out data/rolls.db [--chunk N]
    ... repeat 'fts' until it reports done ...
    python3 -m etl.build --stage finalize --state data/work/etl_state.pkl --out data/rolls.db

--stage all (default) runs everything in one process.
"""

from __future__ import annotations

import argparse
import json
import os
import pickle
import re
import sqlite3

from etl.db import (connect as db_connect, ensure_merge_requests,
                    recount_stored_totals)
from etl.io import atomic_write, log
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

from . import PIPELINE_VERSION, jdate
from .config import MONARCHS, ROLL_DIRS, ROLL_TYPES, parse_volume_dirname
from .dates import feast_in_text, feast_label, fixed_feast_label_for, resolve_feast
from .locations import (Gazetteer, attested_spelling, clean_raw_location,
                        normalize_location)
from .parsing import FileResult, filename_meta, parse_file, reign_window
from .persons import LINK_CONFIDENCE, PersonAggregator
from .textnorm import collapse_ws, slugify, text_hash




def discover_volumes(source_dir: str):
    """Yield (roll_type, monarch, vol_num, volume_code, dir_path, dirname)."""
    out = []
    for top, roll_type in ROLL_DIRS.items():
        base = os.path.join(source_dir, top)
        if not os.path.isdir(base):
            continue
        for name in sorted(os.listdir(base)):
            path = os.path.join(base, name)
            if not os.path.isdir(path):
                continue
            parsed = parse_volume_dirname(name)
            if parsed is None:
                continue
            monarch, vol = parsed
            volume_code = f"{roll_type}/{monarch}_vol{vol}"
            out.append((roll_type, monarch, vol, volume_code, path, name))
    return out


def assign_fileseqs(filenames: list[str]) -> dict[str, str]:
    """Deterministic file sequence ids; duplicate 5-digit prefixes get
    letter suffixes in lexicographic filename order ('00001', '00001b')."""
    seqs: dict[str, str] = {}
    used: Counter = Counter()
    for fn in sorted(filenames):
        seq, _, _ = filename_meta(fn)
        if seq is None:
            seq = "x" + slugify(os.path.splitext(fn)[0])[:12]
        n = used[seq]
        used[seq] += 1
        seqs[fn] = seq if n == 0 else seq + "bcdefghij"[min(n - 1, 8)]
    return seqs


def build_entry_row(raw, monarch_code: str, report: Counter):
    """Resolve date/confidence/feast for one RawEntry -> dict of fields."""
    year, month, day = raw.year, raw.month, raw.day
    ysrc = raw.year_source
    feast = None
    feast_src = None
    entry_date = None
    confidence = "uncertain"

    # Feast reference in the raw date text?
    if raw.raw_date_text:
        fkey = feast_in_text(raw.raw_date_text)
        if fkey:
            feast = feast_label(fkey)
            feast_src = "raw"
            if day is None and year is not None:
                got = resolve_feast(raw.raw_date_text, year)
                if got:
                    fy, fm, fd, _ = got
                    year, month, day = fy, fm, fd
                    report["day_from_feast"] += 1

    if year is not None and month is not None and day is not None:
        if jdate.is_valid(year, month, day):
            entry_date = jdate.iso(year, month, day)
            confidence = "exact" if ysrc in ("text", "heading") else "inferred"
            if raw.day is None:
                confidence = "inferred"  # day came from feast resolution
            # reign sanity: must fall within reign +/- 1 regnal year
            lo, hi = reign_window(monarch_code)
            if not (lo <= entry_date <= hi):
                confidence = "uncertain"
                report["reign_violations"] += 1
        else:
            report["invalid_dates"] += 1
            entry_date = None
            confidence = "uncertain"

    if entry_date and feast is None:
        lbl = fixed_feast_label_for(month, day)
        if lbl:
            feast = lbl
            feast_src = "date_match"

    if feast_src == "raw":
        report["feast_from_raw"] += 1
    elif feast_src == "date_match":
        report["feast_from_date_match"] += 1

    report[f"confidence_{confidence}"] += 1
    return {
        "entry_date": entry_date,
        "date_confidence": confidence,
        "year": year,
        "month": month,
        "feast_day": feast,
    }


# --------------------------------------------------------------------------
# stage: parse
# --------------------------------------------------------------------------

def run_parse(args) -> dict:
    source_dir = args.source
    quiet = args.quiet
    gaz_path = os.path.join(source_dir, "place_name_mapping_os.csv")
    gazetteer = Gazetteer(gaz_path) if os.path.exists(gaz_path) else None
    if gazetteer is None:
        log(f"WARNING: gazetteer not found at {gaz_path}; no geocoding", quiet)

    volumes = discover_volumes(source_dir)
    if args.volumes:
        volumes = [v for v in volumes if args.volumes in v[3]]
    if not volumes:
        raise SystemExit(f"No volumes found under {source_dir}")

    report: Counter = Counter()
    problems: dict[str, list[str]] = defaultdict(list)
    per_volume_counts: dict[str, int] = {}
    per_monarch: Counter = Counter()
    per_rolltype: Counter = Counter()
    failed_files: list[str] = []
    all_entries: list[dict] = []
    volume_rows: list[tuple] = []
    cross_volume_hashes: dict[str, set[str]] = defaultdict(set)

    for roll_type, monarch, vol_num, volume_code, vdir, _dirname in volumes:
        fnames = sorted(f for f in os.listdir(vdir) if f.endswith(".txt"))
        if args.limit:
            fnames = fnames[: args.limit]
        seqs = assign_fileseqs(fnames)
        vol_entries: list[dict] = []
        vol_url_prefixes: Counter = Counter()
        missing_url_files = []

        carry: tuple[int, int | None] | None = None
        for fn in fnames:
            fpath = os.path.join(vdir, fn)
            rel = os.path.relpath(fpath, source_dir)
            try:
                fr: FileResult = parse_file(fpath, rel, monarch, carry=carry)
            except Exception as e:  # noqa: BLE001 — keep building, report failures
                failed_files.append(f"{rel}: {e!r}")
                report["files_failed"] += 1
                continue
            report["files_parsed"] += 1
            if fr.ref_url:
                vol_url_prefixes[re.sub(r"/pp[\d-]+$", "", fr.ref_url)] += 1
            for p in fr.problems:
                problems[p].append(rel)
            if fr.ref_url is None:
                missing_url_files.append((rel, fn))
            for raw in reversed(fr.entries):
                if raw.year is not None:
                    carry = (raw.year, raw.month)
                    break

            for order, raw in enumerate(fr.entries, start=1):
                fields = build_entry_row(raw, monarch, report)
                # flatten hard mid-sentence line breaks from the scrape so the
                # stored/displayed entry reads as clean prose and name/relation
                # extraction sees contiguous text (does not change any words)
                txt = collapse_ws(raw.text)
                raw_loc = clean_raw_location(raw.raw_location_text) if raw.raw_location_text else None
                if raw_loc and (len(raw_loc) >= 80 or "\n" in raw_loc):
                    raw_loc = None  # never let body text leak into location
                vol_entries.append({
                    "slug": f"{roll_type}-{monarch}-vol{vol_num}-{seqs[fn]}-{order}",
                    "volume_code": volume_code,
                    "roll_type": roll_type,
                    "monarch": monarch,
                    "membrane": raw.membrane,
                    "source": "ref",
                    "source_url": fr.ref_url,
                    "source_ref": None,
                    "source_proxy_url": fr.proxy_url,
                    "source_file": rel,
                    "raw_date_text": raw.raw_date_text,
                    "regnal_year": raw.regnal_year,
                    "raw_location_text": raw_loc,
                    "entry_text": txt,
                    "entry_order": order,
                    "text_hash": text_hash(txt),
                    **fields,
                })

        # derive URLs for files that had none, from sibling files
        if missing_url_files and vol_url_prefixes:
            base = vol_url_prefixes.most_common(1)[0][0]
            for rel, _fn in missing_url_files:
                for e in vol_entries:
                    if e["source_file"] == rel and e["source_url"] is None:
                        e["source_url"] = base
                problems["derived_url"].append(rel)

        # in-volume exact dedupe: same normalized-text hash -> keep first
        seen_hash: set[str] = set()
        kept = []
        for e in vol_entries:
            h = e["text_hash"]
            if h in seen_hash:
                report["dedupe_dropped"] += 1
                continue
            seen_hash.add(h)
            kept.append(e)
            cross_volume_hashes[h].add(volume_code)

        per_volume_counts[volume_code] = len(kept)
        per_monarch[monarch] += len(kept)
        per_rolltype[roll_type] += len(kept)
        all_entries.extend(kept)
        volume_rows.append((volume_code, roll_type, monarch, vol_num))
        log(f"  {volume_code}: {len(kept)} entries ({len(fnames)} files)", quiet)

    # entries with no URL at all (no sibling had one either)
    for e in all_entries:
        if e["source_url"] is None:
            problems["unresolved_url"].append(e["source_file"])
            # schema requires NOT NULL; use the REF root as a marked fallback
            e["source_url"] = "https://reference.example.org/"
    report["cross_volume_hash_collisions"] = sum(
        1 for vols in cross_volume_hashes.values() if len(vols) > 1)

    # ---------- locations ----------
    loc_index: dict[str, int] = {}
    loc_rows: list[dict] = []
    variant_counts: dict[int, Counter] = defaultdict(Counter)
    used_loc_slugs: set[str] = set()
    for e in all_entries:
        raw_loc = e["raw_location_text"]
        if not raw_loc:
            e["location_id"] = None
            continue
        canon = normalize_location(raw_loc)
        key = canon.lower()
        if key not in loc_index:
            lid = len(loc_rows) + 1
            hit = gazetteer.lookup(canon, raw_loc) if gazetteer else None
            s = slugify(canon)
            if s in used_loc_slugs:
                s = f"{s}-{lid}"
            used_loc_slugs.add(s)
            loc_rows.append({
                "id": lid,
                "slug": s,
                "canonical_name": canon,
                "county": hit["county"] if hit else None,
                "latitude": hit["lat"] if hit else None,
                "longitude": hit["lon"] if hit else None,
                "geocoding_source": "os_gazetteer" if hit else "none",
                "geocoding_confidence": hit["confidence"] if hit else 0.0,
            })
            loc_index[key] = lid
        lid = loc_index[key]
        e["location_id"] = lid
        # The spelling this margin attests is the PLACE, not the place plus
        # whatever the line-break brought back with it. Recording raw_loc is
        # how "John Westminster" x580 came to stand among Westminster's
        # spellings in the source. etl.placelink already asked
        # attested_spelling for this; this path did not, and this is the path
        # that builds the served corpus, so the fix reached everything except
        # the site.
        variant_counts[lid][attested_spelling(raw_loc)] += 1

    for i, e in enumerate(all_entries, start=1):
        e["id"] = i

    return {
        "entries": all_entries,
        "volume_rows": volume_rows,
        "loc_rows": loc_rows,
        "variant_counts": {k: dict(v) for k, v in variant_counts.items()},
        "report": report,
        "problems": {k: sorted(set(v)) for k, v in problems.items()},
        "per_volume_counts": per_volume_counts,
        "per_monarch": dict(per_monarch),
        "per_rolltype": dict(per_rolltype),
        "failed_files": failed_files,
        "agg": PersonAggregator(),
        "persons_done_upto": 0,
        "persons": None,
    }


# --------------------------------------------------------------------------
# stage: persons (chunked)
# --------------------------------------------------------------------------

def run_persons(state: dict, chunk: int | None, quiet: bool) -> bool:
    """Feed the next `chunk` entries to the aggregator. Returns True when
    all entries have been processed (and finalizes the persons list)."""
    entries = state["entries"]
    agg: PersonAggregator = state["agg"]
    start = state["persons_done_upto"]
    end = len(entries) if chunk is None else min(start + chunk, len(entries))
    for e in entries[start:end]:
        agg.feed(e["id"], e["entry_text"])
    state["persons_done_upto"] = end
    log(f"  persons: processed entries {start + 1}..{end} of {len(entries)}", quiet)
    if end >= len(entries):
        state["persons"] = agg.finalize()
        state["report"]["persons_total"] = len(state["persons"])
        state["report"]["persons_forced"] = sum(1 for p in state["persons"] if p["forced"])
        log(f"  persons: done ({len(state['persons'])} candidates)", quiet)
        return True
    return False


# --------------------------------------------------------------------------
# stage: write (everything except FTS population and final rename)
# --------------------------------------------------------------------------

def _schema_sql() -> str:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "db", "schema_sqlite.sql")
    with open(path, encoding="utf-8") as f:
        return f.read()


def _tmp_db_path(args) -> str:
    """Scratch path for the in-progress DB. --tmpdir lets the heavy build run
    on a local disk when --out points at a network/FUSE mount that does not
    support SQLite WAL locking."""
    if args.tmpdir:
        return os.path.join(args.tmpdir, os.path.basename(args.out) + ".tmp")
    return args.out + ".tmp"


def run_write(args, state: dict):
    quiet = args.quiet
    out_path = args.out
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    tmp_path = _tmp_db_path(args)
    for p in (tmp_path, tmp_path + "-wal", tmp_path + "-shm"):
        if os.path.exists(p):
            os.remove(p)

    all_entries = state["entries"]
    schema_sql = _schema_sql()
    db = db_connect(tmp_path)
    db.executescript(schema_sql)
    # FTS population happens in the 'fts' stage; drop the triggers for bulk
    # load, the UPDATE one too (an UPDATE of a text before the 'fts' stage
    # would 'delete' tokens never indexed); finalize writes all three again
    db.execute("DROP TRIGGER IF EXISTS entries_ai")
    db.execute("DROP TRIGGER IF EXISTS entries_ad")
    db.execute("DROP TRIGGER IF EXISTS entries_au")
    db.execute("PRAGMA synchronous=OFF")

    rt_ids = {}
    for i, (code, name) in enumerate(ROLL_TYPES.items(), start=1):
        db.execute("INSERT INTO roll_types(id, code, name) VALUES (?,?,?)", (i, code, name))
        rt_ids[code] = i
    mon_ids = {}
    for i, (code, m) in enumerate(MONARCHS.items(), start=1):
        db.execute(
            "INSERT INTO monarchs(id, short_code, name, reign_start, reign_end) VALUES (?,?,?,?,?)",
            (i, code, m.name, m.reign_start, m.reign_end))
        mon_ids[code] = i
    vol_ids = {}
    for i, (volume_code, roll_type, monarch, vol_num) in enumerate(state["volume_rows"], start=1):
        title = f"{ROLL_TYPES[roll_type]}, {MONARCHS[monarch].name}, vol. {vol_num}"
        db.execute(
            "INSERT INTO volumes(id, roll_type_id, monarch_id, volume_code, title, entry_count) "
            "VALUES (?,?,?,?,?,0)",
            (i, rt_ids[roll_type], mon_ids[monarch], volume_code, title))
        vol_ids[volume_code] = i

    db.executemany(
        "INSERT INTO locations(id, slug, canonical_name, county, latitude, longitude, "
        "geocoding_source, geocoding_confidence, entry_count) VALUES "
        "(:id, :slug, :canonical_name, :county, :latitude, :longitude, "
        ":geocoding_source, :geocoding_confidence, 0)",
        state["loc_rows"])
    db.executemany(
        "INSERT INTO location_variants(location_id, variant_name, frequency) VALUES (?,?,?)",
        [(lid, v, c) for lid, ctr in state["variant_counts"].items() for v, c in ctr.items()])

    db.executemany(
        "INSERT INTO entries(id, slug, volume_id, roll_type_id, monarch_id, membrane, "
        "source, source_url, source_ref, source_proxy_url, source_file, raw_date_text, "
        "entry_date, date_confidence, year, month, regnal_year, feast_day, location_id, "
        "raw_location_text, entry_text, entry_order, text_hash) VALUES "
        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                e["id"], e["slug"], vol_ids[e["volume_code"]], rt_ids[e["roll_type"]],
                mon_ids[e["monarch"]], e["membrane"], e["source"], e["source_url"],
                e["source_ref"], e["source_proxy_url"],
                e["source_file"], e["raw_date_text"], e["entry_date"], e["date_confidence"],
                e["year"], e["month"], e["regnal_year"], e["feast_day"], e["location_id"],
                e["raw_location_text"], e["entry_text"], e["entry_order"], e["text_hash"],
            )
            for e in all_entries
        ])

    # persons
    persons = state["persons"] or []
    used_pslugs: set[str] = set()
    pid = 0
    person_rows, variant_rows, link_rows = [], [], []
    for p in persons:
        pid += 1
        s = slugify(p["canonical_name"])
        if s in used_pslugs:
            s = f"{s}-{pid}"
        used_pslugs.add(s)
        person_rows.append((pid, s, p["canonical_name"], p["canonical_name"],
                            "candidate", len(p["entry_ids"])))
        for v, c in p["variants"].items():
            variant_rows.append((pid, v, c))
        for eid in p["entry_ids"]:
            link_rows.append((eid, pid, LINK_CONFIDENCE, "exact_string"))
    db.executemany(
        "INSERT INTO persons(id, slug, canonical_name, display_name, status, entry_count) "
        "VALUES (?,?,?,?,?,?)", person_rows)
    db.executemany(
        "INSERT INTO person_variants(person_id, variant_name, frequency) VALUES (?,?,?)",
        variant_rows)
    db.executemany(
        "INSERT INTO entry_persons(entry_id, person_id, confidence, method) VALUES (?,?,?,?)",
        link_rows)

    # shared with the OCR rebuild, which never runs this module: see
    # etl.db.recount_stored_totals for what drifting counts cost
    recount_stored_totals(db, quiet=quiet)
    db.execute(
        "UPDATE volumes SET date_range_start = (SELECT MIN(entry_date) FROM entries "
        "WHERE volume_id = volumes.id AND entry_date IS NOT NULL), "
        "date_range_end = (SELECT MAX(entry_date) FROM entries WHERE volume_id = volumes.id)")

    data_report = make_data_report(state)
    meta_rows = [
        ("build_date", data_report["build_date"]),
        ("pipeline_version", PIPELINE_VERSION),
        ("source_file_count", str(data_report["source_file_count"])),
        ("entry_count", str(data_report["entry_count"])),
        ("data_report", json.dumps(data_report)),
        ("fts_progress", "0"),
    ]
    db.executemany("INSERT OR REPLACE INTO meta(key, value) VALUES (?,?)", meta_rows)
    db.commit()
    db.close()
    log(f"  wrote core DB -> {tmp_path}", quiet)


# --------------------------------------------------------------------------
# stage: fts (chunked population of both FTS tables)
# --------------------------------------------------------------------------

def run_fts(args) -> bool:
    """Populate entries_fts/entries_trgm for the next chunk of entries on the
    tmp DB. Returns True when complete."""
    quiet = args.quiet
    tmp_path = _tmp_db_path(args)
    db = db_connect(tmp_path)
    db.execute("PRAGMA synchronous=OFF")
    done = int(db.execute("SELECT value FROM meta WHERE key='fts_progress'").fetchone()[0])
    max_id = db.execute("SELECT COALESCE(MAX(id),0) FROM entries").fetchone()[0]
    if done >= max_id:
        db.close()
        return True
    hi = max_id if args.chunk is None else min(done + args.chunk, max_id)
    db.execute(
        "INSERT INTO entries_fts(rowid, entry_text) "
        "SELECT id, entry_text FROM entries WHERE id > ? AND id <= ?", (done, hi))
    db.execute(
        "INSERT INTO entries_trgm(rowid, entry_text) "
        "SELECT id, entry_text FROM entries WHERE id > ? AND id <= ?", (done, hi))
    db.execute("UPDATE meta SET value=? WHERE key='fts_progress'", (str(hi),))
    db.commit()
    db.close()
    log(f"  fts: indexed entries {done + 1}..{hi} of {max_id}", quiet)
    return hi >= max_id


# --------------------------------------------------------------------------
# stage: finalize
# --------------------------------------------------------------------------

def run_finalize(args):
    quiet = args.quiet
    out_path = args.out
    tmp_path = _tmp_db_path(args)
    db = db_connect(tmp_path)
    done = int(db.execute("SELECT value FROM meta WHERE key='fts_progress'").fetchone()[0])
    max_id = db.execute("SELECT COALESCE(MAX(id),0) FROM entries").fetchone()[0]
    if done < max_id:
        raise SystemExit(f"FTS population incomplete ({done}/{max_id}); run --stage fts")
    # FTS integrity check, then restore triggers for future incremental edits
    db.execute("INSERT INTO entries_fts(entries_fts) VALUES('integrity-check')")
    db.executescript(_schema_sql())
    # Item segmentation + act classification + spelling vocab.
    from .enrich import enrich
    db.row_factory = sqlite3.Row
    estats = enrich(db, quiet=quiet)
    log(f"Enriched: {estats['items']} items, {estats['vocab']} vocab words", quiet)
    # Prosopography: family keys, date ranges, relationships, inferred women.
    from .people import enrich_people
    overrides = os.path.join(os.path.dirname(out_path) or ".", "person_overrides.json")
    pstats = enrich_people(db, overrides=overrides, quiet=quiet)
    log(f"People: +{pstats['inferred_persons']} inferred, "
        f"{pstats['relationships']} relationships", quiet)
    # Link repeated/rewritten/re-issued entries (entry_links).
    from .duplicates import link_duplicates
    orphans = os.path.join(os.path.dirname(out_path) or ".", "entry_links_orphans.csv")
    dstats = link_duplicates(db, quiet=quiet, orphans_path=orphans)
    log(f"Entry links: {dstats['links']} "
        f"(dup {dstats['duplicate']} · rewrite {dstats['rewrite']} · "
        f"reissue {dstats['reissue']})", quiet)
    # link_duplicates finds text that matches; it cannot tell chancery
    # repeating itself from the same printed page scanned twice, and on this
    # corpus nine tenths of what it finds is the latter. entrylinks judges
    # them, so a build that stops at the line above ships the unjudged rows
    # to readers as "related entries".
    from .entrylinks import build as judge_entry_links
    estats = judge_entry_links(db, quiet=quiet)
    log(f"Judged: {estats['repetition']} repetitions, {estats['citation']} "
        f"citations kept of {dstats['links']}", quiet)
    report_json = db.execute("SELECT value FROM meta WHERE key='data_report'").fetchone()[0]
    db.execute("DELETE FROM meta WHERE key='fts_progress'")
    db.commit()
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.close()

    # Carry user-contributed data over from the corpus being replaced: entry
    # flags (re-anchored by slug, since entry ids renumber across builds) and
    # merge requests (standalone rows). Without this a rebuild would silently
    # drop every correction users submitted.
    if os.path.exists(out_path):
        carry = db_connect(tmp_path)
        try:
            carry.execute("ATTACH DATABASE ? AS old", (out_path,))
            ensure_merge_requests(carry)
            for sql in (
                "INSERT INTO merge_requests (kind, subject, target, note,"
                " contact, status, ip_hash, created_at)"
                " SELECT kind, subject, target, note, contact, status, ip_hash,"
                " created_at FROM old.merge_requests",
                "INSERT INTO entry_flags (entry_id, issue_type, note, contact,"
                " status, ip_hash, created_at)"
                " SELECT ne.id, f.issue_type, f.note, f.contact, f.status,"
                " f.ip_hash, f.created_at FROM old.entry_flags f"
                " JOIN old.entries oe ON oe.id = f.entry_id"
                " JOIN entries ne ON ne.slug = oe.slug",
            ):
                try:
                    carry.execute(sql)
                except sqlite3.OperationalError:
                    pass  # old DB predates that table
            carry.commit()
        finally:
            carry.close()
        log("Carried over user flags + merge requests from previous corpus", quiet)

    # Atomic move into place. If tmp lives on a different filesystem
    # (--tmpdir), copy to <out>.new on the destination fs first, then rename.
    try:
        os.replace(tmp_path, out_path)
    except OSError:
        import shutil
        new_path = out_path + ".new"
        shutil.copyfile(tmp_path, new_path)
        os.replace(new_path, out_path)
        os.remove(tmp_path)
    for p in (tmp_path + "-wal", tmp_path + "-shm"):
        if os.path.exists(p):
            os.remove(p)

    data_report = json.loads(report_json)
    data_dir = os.path.dirname(out_path) or "."
    with open(os.path.join(data_dir, "data_quality_report.json"), "w", encoding="utf-8") as f:
        json.dump(data_report, f, indent=2)
    write_quality_md(os.path.join(data_dir, "DATA_QUALITY.md"), data_report)
    log(f"Done: {data_report['entry_count']} entries -> {out_path} "
        f"({os.path.getsize(out_path) / 1e6:.1f} MB)", quiet)


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------

def make_data_report(state: dict) -> dict:
    report = state["report"]
    all_entries = state["entries"]
    loc_rows = state["loc_rows"]
    n_entries = len(all_entries)
    lat_by_id = {r["id"]: r["latitude"] for r in loc_rows}
    entries_geocoded = sum(
        1 for e in all_entries
        if e["location_id"] and lat_by_id.get(e["location_id"]) is not None)
    geocoded = sum(1 for r in loc_rows if r["latitude"] is not None)
    return {
        "pipeline_version": PIPELINE_VERSION,
        "build_date": datetime.now(timezone.utc).isoformat(),
        "source_file_count": report["files_parsed"] + report["files_failed"],
        "files_parsed": report["files_parsed"],
        "files_failed": report["files_failed"],
        "failed_files": state["failed_files"],
        "entry_count": n_entries,
        "entries_per_monarch": state["per_monarch"],
        "entries_per_roll_type": state["per_rolltype"],
        "entries_per_volume": state["per_volume_counts"],
        # distribution over KEPT entries (post-dedupe)
        "date_confidence": dict(Counter(e["date_confidence"] for e in all_entries)),
        "pct_entries_with_date": round(
            100.0 * sum(1 for e in all_entries if e["entry_date"]) / max(n_entries, 1), 2),
        "locations_total": len(loc_rows),
        "locations_geocoded": geocoded,
        "pct_entries_geocoded": round(100.0 * entries_geocoded / max(n_entries, 1), 2),
        "dedupe_dropped": report["dedupe_dropped"],
        "cross_volume_hash_collisions": report["cross_volume_hash_collisions"],
        "reign_bound_violations": report["reign_violations"],
        "invalid_dates": report["invalid_dates"],
        "feast_day_from_raw_text": report["feast_from_raw"],
        "feast_day_from_date_match": report["feast_from_date_match"],
        "day_resolved_from_feast": report["day_from_feast"],
        "persons_total": report["persons_total"],
        "persons_forced_includes": report["persons_forced"],
        "problems": state["problems"],
    }


def write_quality_md(path: str, r: dict):
    lines = [
        "# Data quality report",
        "",
        f"Built {r['build_date']} · pipeline v{r['pipeline_version']}",
        "",
        f"- **Source files:** {r['source_file_count']} ({r['files_failed']} failed to parse)",
        f"- **Entries:** {r['entry_count']}",
        f"- **Entries with a full (Julian) date:** {r['pct_entries_with_date']}%",
        f"- **Entries geocoded:** {r['pct_entries_geocoded']}%",
        f"- **Distinct locations:** {r['locations_total']} ({r['locations_geocoded']} geocoded)",
        f"- **Exact duplicates dropped (same volume):** {r['dedupe_dropped']}",
        f"- **Cross-volume duplicate texts (kept, reported only):** {r['cross_volume_hash_collisions']}",
        f"- **Reign-bound violations (flagged uncertain):** {r['reign_bound_violations']}",
        f"- **Person candidates:** {r['persons_total']} (incl. {r['persons_forced_includes']} forced Sackville/Aubry)",
        "",
        "## Entries per monarch",
        "",
    ]
    for k, v in sorted(r["entries_per_monarch"].items()):
        lines.append(f"- {k}: {v}")
    lines += ["", "## Entries per roll type", ""]
    for k, v in sorted(r["entries_per_roll_type"].items()):
        lines.append(f"- {k}: {v}")
    lines += ["", "## Date confidence", ""]
    for k, v in sorted(r["date_confidence"].items()):
        lines.append(f"- {k}: {v}")
    lines += ["", "## Entries per volume", ""]
    for k, v in sorted(r["entries_per_volume"].items()):
        lines.append(f"- {k}: {v}")
    lines += ["", "## Feast days", "",
              f"- feast referenced in raw date text: {r['feast_day_from_raw_text']}",
              f"- entry_date matches a fixed feast (annotation only): {r['feast_day_from_date_match']}",
              f"- day resolved via feast lookup: {r['day_resolved_from_feast']}"]
    probs = r.get("problems", {})
    lines += ["", "## Problems", ""]
    if not probs and not r["failed_files"]:
        lines.append("- none recorded")
    for k, files in probs.items():
        lines.append(f"- **{k}** ({len(files)} files)")
        for fn in files[:20]:
            lines.append(f"  - {fn}")
        if len(files) > 20:
            lines.append(f"  - … and {len(files) - 20} more")
    if r["failed_files"]:
        lines.append(f"- **parse failures** ({len(r['failed_files'])}):")
        for fn in r["failed_files"][:20]:
            lines.append(f"  - {fn}")
    lines += [
        "", "## Needs owner action", "",
        "- Several volumes are not in the source files: close rolls "
        "hen3 vol15 and edw1 vol1 (directories exist but are EMPTY), and "
        "close rolls edw1 vols 2-4, edw2 vols 1-4, edw3 vols 1-8 are absent "
        "from the corpus entirely.",
        "- Early Henry III volumes (patent vols 1-2, most close-roll "
        "volumes) are full Latin transcripts without per-entry date "
        "headings; they are ingested as one searchable entry per source "
        "file with date_confidence='uncertain'. Proper entry-level "
        "segmentation of the Latin rolls needs scholarly rules (rubric "
        "splitting + 'Teste ... die' date extraction).",
        "- Files under `problems.unresolved_url` (if any) need their REF "
        "page URL confirmed manually.",
        "",
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _load_state(path: str) -> dict:
    with open(path, "rb") as f:
        return pickle.load(f)


def _save_state(path: str, state: dict):
    d = os.path.dirname(path) or "."
    if not os.path.isdir(d):
        os.makedirs(d, mode=0o700)   # private only when this run makes it
    atomic_write(path, pickle.dumps(state, protocol=4))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="etl.build")
    ap.add_argument("--source", default="REF",
                    help="source data dir (contains cal-pat-rolls/, cal-close-rolls/)")
    ap.add_argument("--out", default="data/rolls.db")
    ap.add_argument("--limit", type=int, default=None, help="max files per volume (smoke tests)")
    ap.add_argument("--volumes", default=None, help="only volumes whose code contains this substring")
    ap.add_argument("--stage", default="all",
                    choices=["all", "parse", "persons", "write", "fts", "finalize"])
    ap.add_argument("--state", default="data/work/etl_state.pkl",
                    help="state file for staged builds (keep it in a directory only you can write)")
    ap.add_argument("--tmpdir", default=None,
                    help="local scratch dir for the in-progress DB (use when "
                         "--out is on a mount without SQLite WAL support)")
    ap.add_argument("--chunk", type=int, default=None,
                    help="entries per call for staged persons/fts")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)
    t0 = time.time()
    quiet = args.quiet

    # Guard: a full build owns <out>.tmp exclusively. If one already exists a
    # second 'all' build would silently share and corrupt it (they then deadlock
    # for hours). Refuse rather than collide.
    if args.stage == "all":
        tmp = _tmp_db_path(args)
        if os.path.exists(tmp):
            raise SystemExit(
                f"refusing to start: {tmp} already exists — another build is "
                f"running, or a previous one was killed. Wait for it, or remove "
                f"the stale tmp ({tmp}*) and retry.")

    if args.stage == "all":
        state = run_parse(args)
        run_persons(state, None, quiet)
        run_write(args, state)
        while not run_fts(args):
            pass
        run_finalize(args)
        log(f"Total {time.time() - t0:.0f}s", quiet)
        return 0

    if args.stage == "parse":
        state = run_parse(args)
        _save_state(args.state, state)
        log(f"state -> {args.state} ({len(state['entries'])} entries)", quiet)
        return 0
    if args.stage == "persons":
        state = _load_state(args.state)
        done = run_persons(state, args.chunk, quiet)
        _save_state(args.state, state)
        print("PERSONS_DONE" if done else "PERSONS_MORE")
        return 0
    if args.stage == "write":
        state = _load_state(args.state)
        if state["persons"] is None:
            raise SystemExit("persons stage not complete; run --stage persons first")
        run_write(args, state)
        return 0
    if args.stage == "fts":
        done = run_fts(args)
        print("FTS_DONE" if done else "FTS_MORE")
        return 0
    if args.stage == "finalize":
        run_finalize(args)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
