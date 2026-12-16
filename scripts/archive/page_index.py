#!/usr/bin/env python3
"""#3 (buildable half): parse every live entry's printed page-range from its
source_url into a clean (volume, page_start, page_end) index — the REF side of
the weak-supervision link. 100% reliable, no ambiguity. Zero AI.

The other half (printed_index page_refs -> these ranges) needs an IA<->REF
volume map (deferred: multi-digitization alignment). This table is what that map
will join against.

    python3 page_index.py <live_db> <out_db>
"""
from __future__ import annotations
import re, sqlite3, sys
from collections import Counter

PP = re.compile(r"/pp?(\d+)(?:-(\d+))?")

def main():
    live, out = sys.argv[1], sys.argv[2]
    sc = sqlite3.connect(live)
    rows = sc.execute(
        "SELECT e.id, v.volume_code, e.source_url FROM entries e "
        "JOIN volumes v ON v.id=e.volume_id").fetchall()
    oc = sqlite3.connect(out)
    oc.executescript("DROP TABLE IF EXISTS entry_pages;"
        "CREATE TABLE entry_pages(entry_id INT PRIMARY KEY, volume_code TEXT,"
        " page_start INT, page_end INT);")
    batch, miss = [], 0
    per_vol = Counter()
    for eid, vol, url in rows:
        m = PP.search(url or "")
        if not m:
            miss += 1; continue
        a = int(m.group(1)); b = int(m.group(2)) if m.group(2) else a
        batch.append((eid, vol, a, b)); per_vol[vol] += 1
    oc.executemany("INSERT OR REPLACE INTO entry_pages VALUES (?,?,?,?)", batch)
    oc.executescript("CREATE INDEX ix_ep_vol ON entry_pages(volume_code);"
                     "CREATE INDEX ix_ep_pg ON entry_pages(volume_code,page_start,page_end);")
    oc.commit()
    print(f"entries indexed: {len(batch)}   unparsed: {miss}")
    print(f"distinct volumes: {len(per_vol)}")
    print("\nsample (entry -> volume pp range):")
    for eid, vol, a, b in batch[:5]:
        print(f"   {eid}: {vol}  pp{a}-{b}")
    print("\nentries per volume (top 12):")
    for vol, n in per_vol.most_common(12):
        rng = oc.execute("SELECT MIN(page_start), MAX(page_end) FROM entry_pages WHERE volume_code=?",
                         (vol,)).fetchone()
        print(f"   {n:6d}  {vol:22s} pages {rng[0]}-{rng[1]}")
    print(f"\nentry_pages table written to {out}")

if __name__ == "__main__":
    main()
