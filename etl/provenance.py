"""Say where each entry was really read from.

Fifteen volumes of this corpus -- 47,279 entries, 8.1% of what the site serves
-- were read from the University of Iowa Libraries' Patent Rolls project
(G. R. Boynton, 2003), which put the Calendar of Patent Rolls online a printed
page at a time and has since gone dark. They are recorded as

    source      'ia'
    source_url  'https://archive.org/details/iowa_h5v1'

and that Archive item has never existed. `iowa_h5v1` is the local filename
stem `etl.aalt.acquire` writes (`series_dir / f"iowa_{vol}.txt"`); something
downstream read it as an Archive identifier and built an item URL out of it.
Four separate things follow from that one mistake:

  1. the link 404s, and since every one of those 47,279 entries has no leaf and
     no printed page, it is the ONLY route the entry page offers back to the
     source;
  2. the credit goes to the Internet Archive, which did not do this work;
  3. the Iowa project asks for exactly one thing in return for its files --
     "All we ask is that you acknowledge our project as you use them" -- and
     naming someone else is not acknowledging it;
  4. `web/routes/dimensions.py` asserts CC-BY-4.0 on any volume whose entries
     say `source='ia'`, so the site claims a licence over these fifteen that
     is not the one they came under and not ours to grant.

Nothing needed inventing to fix it. `entries.source` already admits 'uiowa'
(`etl/migrate_multisource.py`), `etl/verify.py` already holds the rule that a
'uiowa' row must cite a uiowa URL, `web/citations.py` already names "the
University of Iowa Libraries" and `entry_profile.html` already has it in the
provider map. All of it was unreachable because no row in the corpus said
'uiowa'.

WHERE THE RIGHT ANSWER COMES FROM. `etl.aalt.discover.wayback_discover` wrote
`data/aalt/wayback_candidates.csv` -- one row per preserved volume, with the
real site, the reign, the printed span read off the PDFs' own metadata, and
the project's terms. The per-page addresses come from the Wayback CDX index it
cached. This pass reads both and never constructs an identifier.

WHAT IT WILL NOT DO. It will not invent a page. The Iowa site had no leaf
numbering and the corpus recorded no printed page for these entries, so they
stay at `page_evidence` state "volume" -- the book is known, the page is not,
and the reader is told so. It will not touch a volume whose correct address it
cannot establish from the evidence on disk, and it will not touch a row whose
source is not 'ia'.

    python3 -m etl.provenance data/rolls_public_demo.db --dry-run
    python3 -m etl.provenance data/rolls_public_demo.db
"""
from __future__ import annotations

import csv
import json
import os
import sqlite3
import sys

from .cli import db_from_argv
from .db import connect, stamp_corpus
from .urls import wayback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANDIDATES = os.path.join(ROOT, "data", "aalt", "wayback_candidates.csv")
PROPOSER = "etl.provenance"
IOWA_SOURCE = "uiowa"
# The one condition the Iowa project attaches to its files, kept verbatim so
# the acknowledgement on /cite can be checked against the source of the claim.
IOWA_TERMS = ("(c) 2003, G. R. Boynton. 'These files are available for teaching"
              " and research. There should be no charge for using them. All we"
              " ask is that you acknowledge our project as you use them.'")
IOWA_PROJECT = ("the University of Iowa Libraries' Patent Rolls project"
                " (G. R. Boynton, 2003)")

USAGE = """usage: python3 -m etl.provenance [db] [--dry-run]

Corrects `source` and `source_url` for the entries read from the University of
Iowa Libraries' Patent Rolls project, which are recorded as Internet Archive
entries citing an Archive item that does not exist, and for the entries read
from HathiTrust downloads, which ingest records the same way.

  db         corpus to correct (default data/rolls_current.db)
  --dry-run  report what would change, write nothing
"""


# ---------------------------------------------------------------------------
# what the evidence on disk says


def preserved_volumes() -> dict:
    """{volume dir: row} from the candidates `etl.aalt.discover` wrote."""
    if not os.path.exists(CANDIDATES):
        return {}
    with open(CANDIDATES, newline="", encoding="utf-8-sig") as fh:
        return {r["volume"].strip().lower(): r for r in csv.DictReader(fh)
                if r.get("volume")}


def first_page_urls() -> dict:
    """{volume dir: the archived URL of that volume's first printed page}.

    Read out of the cached Wayback CDX index. Offline: a repair pass must not
    depend on a third party answering, and the index of a dead site does not
    move. Empty when the cache is absent, which makes this pass decline rather
    than guess."""
    from .aalt.discover import iowa_volumes, WAYBACK_CACHE
    cdx = os.path.join(WAYBACK_CACHE,
                       "cdx_sdrc_lib_uiowa_edu_patentrolls.txt")
    if not os.path.exists(cdx):
        return {}
    out = {}
    for vol, pages in iowa_volumes(cache_dir=WAYBACK_CACHE).items():
        if pages:
            out[vol] = pages[min(pages)][1]
    return out


def corrections() -> tuple[dict, list]:
    """({volume dir: correct source_url}, [complaints]).

    A volume appears only when BOTH the candidates file and the archived index
    account for it. Anything else is reported and left alone."""
    vols, urls = preserved_volumes(), first_page_urls()
    fixes, gripes = {}, []
    if not vols:
        gripes.append(f"no candidates file at {CANDIDATES}"
                      " -- run: python3 -m etl.aalt.discover --wayback")
    if not urls:
        gripes.append("no cached Wayback index of sdrc.lib.uiowa.edu"
                      " -- run: python3 -m etl.aalt.discover --wayback")
    for vol in sorted(set(vols) | set(urls)):
        if vol in vols and vol in urls:
            fixes[vol] = wayback(urls[vol])
        elif vol in vols:
            gripes.append(f"{vol}: in the candidates file, not in the"
                          " archived index")
        else:
            gripes.append(f"{vol}: archived, but no candidates row")
    return fixes, gripes


# ---------------------------------------------------------------------------
# what the corpus says


def iowa_rows(conn: sqlite3.Connection) -> list:
    """(volume_code, volume dir, source, source_url, entries) per Iowa volume.

    Keyed on the volume_code, which is where the Iowa volume dir genuinely
    lives (`patent/ia_iowa_h5v1`), not on the source_url, which is the field
    under repair."""
    rows = []
    for code, src, url, n in conn.execute(
            "SELECT v.volume_code,"
            "       (SELECT e.source FROM entries e"
            "         WHERE e.volume_id = v.id LIMIT 1),"
            "       (SELECT e.source_url FROM entries e"
            "         WHERE e.volume_id = v.id LIMIT 1),"
            "       (SELECT COUNT(*) FROM entries e2 WHERE e2.volume_id = v.id)"
            "  FROM volumes v"
            " WHERE v.volume_code LIKE '%iowa!_%' ESCAPE '!'"
            " ORDER BY v.volume_code"):
        rows.append((code, code.rsplit("iowa_", 1)[-1].strip().lower(),
                     src, url, n or 0))
    return rows


def repair(db: str, dry_run: bool = False, quiet: bool = False) -> dict:
    """Correct the provenance of every Iowa volume this corpus holds."""
    fixes, gripes = corrections()
    # The served corpus is journal_mode=delete, so this UPDATE takes an
    # exclusive lock that two uvicorn workers will be reading behind. etl.db
    # .connect's busy_timeout is what waits for them rather than failing the
    # repair halfway through fifteen volumes.
    conn = connect(db, timeout_ms=120000)
    try:
        held = iowa_rows(conn)
        done = {"volumes": 0, "entries": 0, "already": 0, "skipped": 0,
                "notes": list(gripes)}
        if not held:
            if not quiet:
                print("no Iowa volumes in this corpus; nothing to correct")
            return done
        width = max(len(c) for c, *_ in held)
        for code, vol, src, url, n in held:
            want = fixes.get(vol)
            if not want:
                done["skipped"] += 1
                done["notes"].append(
                    f"{code}: no archived first page found, left as {url!r}")
                if not quiet:
                    print(f"  {code:<{width}}  SKIPPED (no evidence)")
                continue
            if src == IOWA_SOURCE and url == want:
                done["already"] += 1
                if not quiet:
                    print(f"  {code:<{width}}  already correct")
                continue
            if not dry_run:
                conn.execute(
                    "UPDATE entries SET source = ?, source_url = ?"
                    " WHERE volume_id = (SELECT id FROM volumes"
                    "                     WHERE volume_code = ?)",
                    (IOWA_SOURCE, want, code))
            done["volumes"] += 1
            done["entries"] += n
            if not quiet:
                print(f"  {code:<{width}}  {n:>6,} entries  {src} -> "
                      f"{IOWA_SOURCE}")
                print(f"  {'':<{width}}          was  {url}")
                print(f"  {'':<{width}}          now  {want}")
        if not dry_run and done["entries"]:
            conn.commit()
            # A NEW STAMP, because the citation contract turns on it. The
            # build day is what tells two readers a month apart whether they
            # quoted the same corpus (web/citations.py:_stamp), and a reader
            # who cited an Iowa entry yesterday recorded
            # `archive.org/details/iowa_h5v1` where today's records a Wayback
            # capture. Same data, different provenance, so it is a different
            # corpus and must not answer to the same day.
            #
            # Only when something changed: a second run of this pass is a
            # no-op and must not churn the stamp, which every whole-corpus
            # memo is keyed on (web/db.py:memo_whole_corpus).
            done["stamp"] = stamp_corpus(conn)["build_date"]
        elif not dry_run:
            conn.commit()
    finally:
        conn.close()
    return done


# ---------------------------------------------------------------------------
# HathiTrust: the same mistake, before it happens
#
# `etl.aalt.ingest` writes source='ia' and an Archive address built from the
# text's file stem, so a volume read from a HathiTrust download would cite
# archive.org/details/hathi_<id>, which has never existed. Rehearsed on 9
# November 2026 with three Iowa volumes, ingest did exactly that, and only this
# pass's Iowa half put it right.

HATHI_SOURCE = "hathitrust"


def hathitrust_fetch_record(texts: str | None = None) -> dict:
    """{'hathi_<id>': url} from the manifests `etl.aalt.hathitrust intake` wrote.

    The fetch record is the witness, as for Iowa: written by the step that read
    the PDF and read by nothing downstream, so it cannot have been bent to agree
    with a citation."""
    texts = texts or os.path.join(ROOT, "data", "aalt", "texts")
    out = {}
    for d in sorted(os.listdir(texts)) if os.path.isdir(texts) else []:
        path = os.path.join(texts, d, "manifest.json")
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                manifest = json.load(fh)
        except ValueError:
            continue
        for name, rec in manifest.items():
            url = (rec or {}).get("url") or ""
            if (name.startswith("hathi_") and name.endswith(".txt")
                    and url.startswith("https://babel.hathitrust.org/")):
                out[name[:-4]] = url
    return out


def repair_hathitrust(db: str, dry_run: bool = False, quiet: bool = False,
                      texts: str | None = None) -> dict:
    """Credit every volume read from a HathiTrust download to HathiTrust.

    A volume is one whose code is `<roll>/ia_hathi_<id>`; its address is the
    one its manifest entry recorded. A volume with no such entry is left as it
    is and named."""
    record = hathitrust_fetch_record(texts)
    conn = connect(db, timeout_ms=120000)
    done = {"volumes": 0, "entries": 0, "already": 0, "skipped": 0, "notes": []}
    try:
        held = conn.execute(
            "SELECT v.volume_code,"
            "       (SELECT e.source FROM entries e WHERE e.volume_id = v.id LIMIT 1),"
            "       (SELECT e.source_url FROM entries e WHERE e.volume_id = v.id LIMIT 1),"
            "       (SELECT COUNT(*) FROM entries e2 WHERE e2.volume_id = v.id)"
            "  FROM volumes v WHERE v.volume_code LIKE ? ESCAPE '!'"
            " ORDER BY v.volume_code", ("%/ia!_hathi!_%",)).fetchall()
        for code, src, url, n in held:
            want = record.get(code.split("/", 1)[-1][len("ia_"):])
            if not want:
                done["skipped"] += 1
                done["notes"].append(f"{code}: no manifest entry, left as {url!r}")
                continue
            if src == HATHI_SOURCE and url == want:
                done["already"] += 1
                continue
            if not dry_run:
                try:
                    conn.execute(
                        "UPDATE entries SET source = ?, source_url = ?"
                        " WHERE volume_id = (SELECT id FROM volumes WHERE volume_code = ?)",
                        (HATHI_SOURCE, want, code))
                except sqlite3.IntegrityError:
                    conn.rollback()
                    raise SystemExit(
                        f"{db} does not admit source='{HATHI_SOURCE}' yet. Run"
                        f" python3 -m etl.migrate_multisource {db} --widen-sources")
            done["volumes"] += 1
            done["entries"] += n or 0
            if not quiet:
                print(f"  {code}  {n or 0:,} entries  {src} -> {HATHI_SOURCE}, {want}")
        if not dry_run and done["entries"]:
            conn.commit()
            done["stamp"] = stamp_corpus(conn)["build_date"]
        elif not dry_run:
            conn.commit()
    finally:
        conn.close()
    return done


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    db = db_from_argv(argv, usage=USAGE)
    dry = "--dry-run" in argv
    hathi = repair_hathitrust(db, dry_run=dry)
    print(f"{'(dry run) ' if dry else ''}HathiTrust volumes: {hathi['volumes']}"
          f" corrected ({hathi['entries']:,} entries), {hathi['already']} already"
          f" correct, {hathi['skipped']} without a manifest entry")
    for note in hathi["notes"]:
        print(f"    note: {note}")
    print(f"{'(dry run) ' if dry else ''}provenance of the Iowa volumes in {db}\n")
    done = repair(db, dry_run=dry)
    print(f"\n  {done['volumes']:>3} volumes corrected"
          f" ({done['entries']:,} entries)")
    print(f"  {done['already']:>3} already correct")
    if done["skipped"]:
        print(f"  {done['skipped']:>3} skipped for want of evidence")
    for note in done["notes"]:
        print(f"    note: {note}")
    if done["entries"] and not dry:
        print(f"\n  credit now reads: {IOWA_PROJECT}")
        print("  the site no longer asserts CC-BY-4.0 over these volumes")
        if done.get("stamp"):
            print(f"  corpus restamped {done['stamp']}: the provenance a"
                  " citation records has changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
