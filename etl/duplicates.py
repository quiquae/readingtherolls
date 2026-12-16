#!/usr/bin/env python3
"""Link entries that are repeats, rewrites, or re-issues of one another.

The rolls repeat themselves: the same instrument is enrolled twice ("Vacated
because otherwise below"), re-enrolled on another roll ("… otherwise on the
Close Roll"), or the same grant is re-issued verbatim a year later. This module
finds those pairs and stores them as typed, explainable links in `entry_links`,
which the entry page surfaces as "related enrolments".

Method (deterministic, layered — same philosophy as the prosopography):

1. **Rare tokens are the fingerprint.** The corpus is full of *formulaic*
   near-identical entries — thousands of protections and pardons differ only in
   the beneficiary. Raw text similarity would link those wrongly. So candidate
   pairs must share ≥ MIN_SHARED *rare* tokens (corpus document-frequency ≤
   RARE_DF): the names and places that make an entry distinctive. Boilerplate
   ("Mandate in pursuance to the treasurer…", identical across four volumes)
   shares no rare tokens and can never link — the same gate also filters the
   exact-hash pairs.
2. **Fine gate.** Candidates are confirmed with difflib.SequenceMatcher on the
   punctuation-folded text (`textnorm.normalize_for_match`), with cheap
   length-ratio / quick_ratio rejections first.
3. **Kind by similarity × date distance** (Julian day numbers via `etl.jdate`):
   within DATE_WINDOW_DAYS (or same volume when a date is missing) a pair is a
   `duplicate` (≥ SIM_DUP) or `rewrite` (≥ SIM_REWRITE); far apart in time it is
   a `reissue` and must clear the higher SIM_REISSUE bar. Under-claiming beats
   over-claiming: a pair that clears no bar is dropped, never guessed.
4. **The printed editors as authority.** "Vacated because otherwise
   below/above/…" is the original editors telling us a twin exists. Links that
   touch such an entry are flagged `editor_attested`; marked entries whose twin
   should be in-corpus but was NOT found are written to an orphans CSV for
   curation (the twin may sit in a never-collected volume — an honest gap, not a
   silent one). Markers pointing outside the corpus (fine roll, attached
   schedules, the dorse) are counted but expected to have no partner.

Every link records its similarity, the shared rare tokens (`evidence`), and the
method — a scholar can see exactly why two entries are joined.

**This pass finds pairs; it does not decide what they mean.** Near-identical
text is a fact about ink, and on a corpus that holds the same printed book
several times most of it is one act read twice rather than two acts.
`etl.entrylinks` is the judge: it separates the repetitions from the
re-readings, names what kind of repetition each one is, and sets aside what it
cannot tell apart. Run it after this.

    python3 -m etl.duplicates data/rolls.db          # (re)build entry_links
    python3 -m etl.duplicates data/rolls.db --quiet
    python3 -m etl.entrylinks data/rolls.db          # then judge them

Also run automatically at the end of `etl.build`. Deterministic and offline;
safe to re-run (this pass's rows are rebuilt from scratch each time).
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sqlite3

from etl.db import connect as db_connect
import sys
import time
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from itertools import combinations

from .jdate import jdn, parse_iso
from .textnorm import normalize_for_match

# --- tuning knobs (kept together, like match gates elsewhere in the repo) ----
RARE_DF = 8            # a token is "rare" if it appears in ≤ this many entries
RARE_PER_ENTRY = 12    # fingerprint size: the N rarest tokens of an entry
MIN_SHARED = 2         # candidate pairs must share at least this many rare tokens
MIN_TEXT = 140         # min normalized length for similarity linking
MIN_TEXT_EXACT = 60    # min normalized length for exact-hash linking
SIM_DUP = 0.97         # ≥ this and date-close  -> duplicate
SIM_REWRITE = 0.86     # ≥ this and date-close  -> rewrite
SIM_REISSUE = 0.93     # ≥ this and date-far    -> reissue (higher bar on purpose)
DATE_WINDOW_DAYS = 45  # "the same instrument enrolled twice" happens within this
JACCARD_MIN = 0.5      # cheap token-set pre-gate before the O(n²) char compare
CMP_CAP = 1500         # similarity compares at most this many chars (giant Latin files)
TOKEN_RE = re.compile(r"[a-z]{4,}")

# the editors' own cross-reference: "Vacated because otherwise below." etc.
VACATED_RE = re.compile(r"vacated because otherwise\b([^.;]*)", re.I)
_NEARBY = ("below", "above", "within", "same date", "")
_CROSS_ROLL = ("close roll", "patent roll", "charter roll")


def marker_target(tail: str) -> str:
    """Classify what a 'vacated because otherwise …' marker points at:
    'nearby' (same roll — twin should be in-corpus), 'cross_roll' (another
    calendared series — may be in-corpus), or 'external' (fine roll, attached
    schedule, the dorse — no calendared twin expected)."""
    t = (tail or "").strip().lower()
    if any(k and k in t for k in _CROSS_ROLL):
        return "cross_roll"
    if t == "" or any(k and t.startswith(k) for k in _NEARBY if k):
        return "nearby"
    if any(k in t for k in ("schedule", "dorse", "fine roll", "annexed")):
        return "external"
    return "nearby" if len(t) <= 12 else "external"


# A marker entry no longer than this (normalized characters) is the marginal
# note and nothing else: "vacated because otherwise below" is 31. The shortest
# real act in the corpus that carries a marker runs to several times this.
MARKER_ONLY = 60


def editor_markers(norm: dict, vol: dict) -> dict:
    """Which entry each 'vacated because otherwise …' marker is ABOUT.

    Usually the entry it sits in. But the marker is a marginal note, and the
    machine reading of a scanned column segments it as an entry of its own:
    1,369 of the 1,766 markers in this corpus are the note and nothing else,
    published as if the chancery had enrolled the sentence "Vacated because
    otherwise below." A note alone shares no words with anything and can never
    be one half of a text-similarity pair, which is why not one of the
    editors' 1,766 statements had reached a link.

    On the printed page the note follows the act it cancels, so a marker
    standing alone is read as belonging to the entry before it on the roll,
    the same neighbour the site's own reading navigation offers. The note
    itself stops being marked: it has no twin, and leaving it marked reported
    it as a gap in the corpus every time.
    """
    marked: dict[int, str] = {}
    for eid, nm in norm.items():
        m = VACATED_RE.search(nm)
        if m:
            marked[eid] = marker_target(m.group(1))
    order = sorted(norm)
    prev_in_volume = {}
    for i, eid in enumerate(order[1:], 1):
        before = order[i - 1]
        if vol.get(before) == vol.get(eid):
            prev_in_volume[eid] = before
    for eid in [e for e in marked if len(norm[e]) <= MARKER_ONLY]:
        owner = prev_in_volume.get(eid)
        target = marked.pop(eid)
        if owner is not None and owner not in marked:
            marked[owner] = target
    return marked


def tokenize(text: str) -> frozenset:
    """The word set an entry is compared on: normalized, four letters or more.

    The one definition, shared with `etl.entrylinks`, so the pass that finds a
    pair and the pass that judges it can never disagree about what the two
    entries have in common."""
    return frozenset(TOKEN_RE.findall(normalize_for_match(text or "")))


# entry_links holds every link a reader is offered, from this pass and from
# etl.entrylinks, so its DDL is declared once here and imported there. The
# columns after `method` are written by the judging pass: what KIND of link it
# is comes from the text, but what it MEANS depends on where the two entries
# sit and on which of them cites the other.
_SCHEMA = """
    CREATE TABLE IF NOT EXISTS entry_links (
      id              INTEGER PRIMARY KEY,
      entry_id        INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
      other_id        INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
      kind            TEXT NOT NULL CHECK (kind IN ('duplicate','rewrite','reissue',
                        'confirmation','exemplification','revocation','recital')),
      similarity      REAL,                 -- 0..1 on normalized text
      shared_rare     INTEGER,              -- how many rare tokens the pair shares
      evidence        TEXT,                 -- the shared rare tokens themselves
      editor_attested INTEGER DEFAULT 0,    -- a 'vacated because otherwise…' marker
      method          TEXT,                 -- how the pair was found
      scope           TEXT,                 -- where a repetition sits: same_roll | same_series | across_series
      direction       TEXT,                 -- which entry cites which
      confidence      TEXT,                 -- 'possible' | 'probable' (machine tiers only)
      note            TEXT,                 -- why this link exists, in a reader's words
      built_by        TEXT NOT NULL DEFAULT 'similarity',   -- the pass that owns the row
      CHECK (entry_id < other_id),
      UNIQUE(entry_id, other_id, kind)
    );
    CREATE INDEX IF NOT EXISTS idx_entry_links_e ON entry_links(entry_id);
    CREATE INDEX IF NOT EXISTS idx_entry_links_o ON entry_links(other_id);
"""
_ADDED_COLUMNS = ("scope", "direction", "confidence", "note", "built_by")


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create entry_links, or widen a table built before the judging pass.

    The kind vocabulary and the UNIQUE key both changed, and SQLite can alter
    neither in place, so an old table is copied into a new one rather than
    dropped: the similarity pass is expensive and a schema change is no reason
    to make someone run it again."""
    from etl.db import columns
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                    " AND name='entry_links'").fetchone():
        have = columns(conn, "entry_links")
        if not set(_ADDED_COLUMNS) <= have:
            old = sorted(have & {"entry_id", "other_id", "kind", "similarity",
                                 "shared_rare", "evidence", "editor_attested",
                                 "method"})
            cols = ", ".join(old)
            conn.executescript(
                "ALTER TABLE entry_links RENAME TO entry_links_old;\n"
                + _SCHEMA
                + f"INSERT INTO entry_links ({cols}) SELECT {cols}"
                  " FROM entry_links_old;\n"
                  "DROP TABLE entry_links_old;")
            conn.commit()
            return
    conn.executescript(_SCHEMA)


def _day(entry_date: str | None):
    try:
        return jdn(*parse_iso(entry_date)) if entry_date else None
    except Exception:
        return None


def _classify(sim: float, day_a, day_b, same_volume: bool) -> str | None:
    """Kind for a confirmed pair, or None to drop it (never guess)."""
    if day_a is not None and day_b is not None:
        close = abs(day_a - day_b) <= DATE_WINDOW_DAYS
    else:
        close = same_volume            # dateless: only trust proximity on the same roll
    if close:
        if sim >= SIM_DUP:
            return "duplicate"
        if sim >= SIM_REWRITE:
            return "rewrite"
        return None
    return "reissue" if sim >= SIM_REISSUE else None


def link_duplicates(conn: sqlite3.Connection, quiet: bool = False,
                    orphans_path: str | None = None) -> dict:
    """(Re)build entry_links. Returns a stats dict."""
    t0 = time.time()
    say = (lambda *a: None) if quiet else (lambda *a: print(*a, flush=True))
    ensure_schema(conn)

    rows = conn.execute(
        "SELECT id, volume_id, entry_date, entry_text, text_hash FROM entries"
    ).fetchall()
    norm: dict[int, str] = {}
    vol: dict[int, int] = {}
    day: dict[int, int | None] = {}
    thash: dict[int, str] = {}
    toks: dict[int, frozenset] = {}
    for eid, v, d, text, th in rows:
        nm = normalize_for_match(text or "")
        norm[eid] = nm
        vol[eid] = v
        day[eid] = _day(d)
        thash[eid] = th or ""
        toks[eid] = tokenize(text)
    say(f"[duplicates] {len(rows)} entries loaded")

    # The editors' markers, read first because they decide which entries are
    # worth comparing at all (see marker_owner).
    marked = editor_markers(norm, vol)

    # corpus document frequency -> each entry's rare-token fingerprint
    df: Counter = Counter()
    for ts in toks.values():
        df.update(ts)
    rare: dict[int, list[str]] = {}
    buckets: defaultdict[str, list[int]] = defaultdict(list)
    for eid, ts in toks.items():
        r = sorted((t for t in ts if 2 <= df[t] <= RARE_DF), key=lambda t: (df[t], t))
        rare[eid] = r[:RARE_PER_ENTRY]
        # MIN_TEXT keeps short formulaic entries out of the O(n²) compare. An
        # entry the editors have marked is not a guess, though: they have said
        # a twin exists, so it earns the lower bar the exact-hash pass uses.
        # The twins are often two one-line orders (a coroner elected in place
        # of a man, then elected again), both under 140 characters, so the
        # marked side and its twin were being kept out of the comparison that
        # would have found them.
        bar = MIN_TEXT_EXACT if eid in marked else MIN_TEXT
        if len(norm[eid]) >= bar:
            for t in rare[eid]:
                buckets[t].append(eid)

    # candidate pairs: share >= MIN_SHARED rare tokens (df<=RARE_DF caps bucket size)
    pair_shared: Counter = Counter()
    for ids in buckets.values():
        if len(ids) < 2:
            continue
        for a, b in combinations(sorted(ids), 2):
            pair_shared[(a, b)] += 1
    candidates = [(p, n) for p, n in pair_shared.items() if n >= MIN_SHARED]
    say(f"[duplicates] {len(candidates)} candidate pairs "
        f"(≥{MIN_SHARED} shared rare tokens)")

    links: dict[tuple[int, int], tuple] = {}

    # pass 1 — exact duplicates by stored hash, gated on distinctiveness
    hash_groups: defaultdict[str, list[int]] = defaultdict(list)
    for eid in norm:
        if thash[eid] and len(norm[eid]) >= MIN_TEXT_EXACT and len(rare[eid]) >= MIN_SHARED:
            hash_groups[thash[eid]].append(eid)
    n_exact = 0
    for ids in hash_groups.values():
        if len(ids) < 2:
            continue
        for a, b in combinations(sorted(ids), 2):
            kind = _classify(1.0, day[a], day[b], vol[a] == vol[b])
            if kind:
                ev = ", ".join(rare[a][:8])
                links[(a, b)] = (kind, 1.0, len(rare[a]), ev, "text_hash")
                n_exact += 1

    # pass 2 — near-duplicates / rewrites / reissues
    n_gate = 0
    for (a, b), shared in candidates:
        if (a, b) in links:
            continue
        # fast token-Jaccard pre-gate (O(n) set ops on tokens already computed):
        # rejects coincidental rare-token sharers before the expensive char compare
        ta, tb = toks[a], toks[b]
        inter = len(ta & tb)
        if inter == 0 or inter / (len(ta) + len(tb) - inter) < JACCARD_MIN:
            continue
        na, nb = norm[a], norm[b]
        la, lb = len(na), len(nb)
        if 2 * min(la, lb) / (la + lb) < SIM_REWRITE:   # length alone rules it out
            continue
        sm = SequenceMatcher(None, na[:CMP_CAP], nb[:CMP_CAP], autojunk=False)
        if sm.quick_ratio() < SIM_REWRITE:
            continue
        sim = sm.ratio()
        if sim < SIM_REWRITE:
            continue
        n_gate += 1
        kind = _classify(round(sim, 4), day[a], day[b], vol[a] == vol[b])
        if not kind:
            continue
        ev = ", ".join(sorted(set(rare[a]) & set(rare[b]))[:8])
        links[(a, b)] = (kind, round(sim, 4), shared, ev, "rare_token_similarity")

    # pass 3 — the editors' own markers: attest links, report orphans
    linked_ids = {i for pair in links for i in pair}
    for (a, b), (kind, sim, shared, ev, method) in list(links.items()):
        if marked.get(a) in ("nearby", "cross_roll") or marked.get(b) in ("nearby", "cross_roll"):
            links[(a, b)] = (kind, sim, shared, ev + " | vacated-marker", method)
    orphans = [(eid, tgt) for eid, tgt in marked.items()
               if tgt == "nearby" and eid not in linked_ids]

    # write (full rebuild -> idempotent). Only this pass's own rows are
    # cleared: the citation links etl.entrylinks builds live in the same table
    # and are not rebuilt by re-running this one.
    conn.execute("DELETE FROM entry_links WHERE built_by = 'similarity'")
    conn.executemany(
        "INSERT OR REPLACE INTO entry_links(entry_id, other_id, kind, similarity,"
        " shared_rare, evidence, editor_attested, method, built_by)"
        " VALUES (?,?,?,?,?,?,?,?,'similarity')",
        [(a, b, kind, sim, shared, ev, 1 if "vacated-marker" in ev else 0, method)
         for (a, b), (kind, sim, shared, ev, method) in sorted(links.items())])
    conn.commit()

    if orphans and orphans_path:
        with open(orphans_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["entry_id", "slug", "marker_target", "note"])
            for eid, tgt in sorted(orphans):
                slug = conn.execute("SELECT slug FROM entries WHERE id=?", (eid,)).fetchone()
                w.writerow([eid, slug[0] if slug else "", tgt,
                            "editor says a twin exists nearby; none found "
                            "(possibly in a never-collected volume)"])

    by_kind = Counter(k for (k, *_rest) in links.values())
    stats = {
        "entries": len(rows), "candidates": len(candidates),
        "passed_similarity": n_gate, "links": len(links),
        "duplicate": by_kind.get("duplicate", 0), "rewrite": by_kind.get("rewrite", 0),
        "reissue": by_kind.get("reissue", 0), "exact_hash_links": n_exact,
        "editor_attested": sum(1 for v in links.values() if "vacated-marker" in v[3]),
        "marked_entries": len(marked), "marker_orphans": len(orphans),
        "seconds": round(time.time() - t0, 1),
    }
    say(f"[duplicates] {stats['links']} links "
        f"(duplicate {stats['duplicate']} · rewrite {stats['rewrite']} · "
        f"reissue {stats['reissue']}; {stats['editor_attested']} editor-attested) "
        f"| {stats['marker_orphans']} marker orphans | {stats['seconds']}s")
    say("[duplicates] these are near-identical PAIRS, not yet judged: on this "
        "corpus most of them are one printed act read twice. Run "
        "etl.entrylinks before a reader sees them.")
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.duplicates", description=__doc__)
    ap.add_argument("db_path")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--orphans", default=None,
                    help="orphan-marker CSV (default <db dir>/entry_links_orphans.csv)")
    args = ap.parse_args(argv)
    if not os.path.exists(args.db_path):
        print(f"DB not found: {args.db_path}", file=sys.stderr)
        return 2
    orphans = args.orphans or os.path.join(
        os.path.dirname(args.db_path) or ".", "entry_links_orphans.csv")
    conn = db_connect(args.db_path)
    link_duplicates(conn, quiet=args.quiet, orphans_path=orphans)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
