#!/usr/bin/env python3
"""Does every source this corpus cites still answer?

Every entry on this site offers a way back to the scan or edition its words
were read from, and that promise is the point of the whole thing: "any word can
be checked against the original". A citation is only worth as much as the
address in it.

Two ways it goes wrong, and this has found both:

  FABRICATED. Fifteen volumes cited `https://archive.org/details/iowa_h5v1`,
  built out of the local text filename `iowa_h5v1.txt`. No such Archive item
  has ever existed. 47,279 entries, none with a leaf or a printed page, so that
  404 was their only route to the source. Repaired by `etl/provenance.py`; the
  static half of the guard is
  `etl/tests/test_the_citation_agrees_with_the_fetch_record.py`.

  WITHDRAWN. An Archive item can go away after ingest -- rights, a takedown, a
  re-scan under a new identifier -- and nothing in a corpus notices. Fourteen
  volumes were already known to have been cached as 4,868-byte "Item not
  available" HTML pages and read as JPEGs (docs/OCR_RERUN_BRIEF.md);
  `etl.aalt.ocr_tesseract._is_a_jpeg` catches that on the way IN. This is the
  way out.

This replaced a first draft that asked the same question of archive.org only.
That draft found the fifteen 404s and then said "WITHDRAWN", which was the
wrong diagnosis: the items were never there. Asking every provider is what
makes the difference between the two visible, because a fabricated address is
one whose host the fetch record never mentions.

  ANSWERS, BUT NOT WITH WHAT WAS READ. A Wayback address is a request for
  "the capture nearest this year", so a 200 says some capture of that page
  exists, not that it is the file the text was read from. `--fetched` asks
  the stronger question of every Wayback citation (the fifteen Iowa volumes):
  is the page it names one the fetch record holds -- the capture index
  `etl.aalt.discover` cached, the pages `etl.aalt.acquire` recorded as read
  -- and are the bytes it serves today the bytes the fetch wrote? Measured
  on 2026-10-27, 15 of 15 addresses, every one of the 47,279 entries, served
  byte-identical copies (docs/review/2026-10-27-the-iowa-citations-resolve.md).
  The HEAD pass could not have said so: for e3v7 the citation resolves to a
  July 2016 capture, not the April one the fetch read, and only the bytes
  show they are the same file.

WHY HEAD ON THE PAGE AND NOT THE API. `archive.org/metadata/<id>` answers HTTP
200 with the two bytes `{}` for an identifier that does not exist, so a status
check against it reports that everything is fine. A HEAD on the human-facing
address is the only thing that distinguishes present from gone.

    python3 scripts/source_urls_resolve.py --db data/rolls_public_demo.db
    python3 scripts/source_urls_resolve.py --db data/rolls_public_demo.db --csv out.csv
    python3 scripts/source_urls_resolve.py --db data/rolls_public_demo.db --fetched

Exit 0 when every cited address answers, 1 when one does not, 2 when the
network could not be asked at all (which is not the same as a dead link and
must never be reported as one).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl import net                                               # noqa: E402
from etl.db import connect                                        # noqa: E402

CACHE = os.path.join(ROOT, "data", "aalt", "ia_cache", "source_urls_resolve.json")
POLITE_SECONDS = 0.4
# A capture is served by the same machines that serve the Wayback Machine's own
# crawls, and it rate-limits hard once a fetch job is running. Asked slower.
SLOW_HOSTS = ("web.archive.org",)
SLOW_SECONDS = 2.0

# Two requests per address, and web.archive.org stopped answering this IP
# after ten addresses asked at SLOW_SECONDS (2026-10-27: 10 judged, 5 refused);
# asked this slowly it answered all fifteen.
FETCHED_SECONDS = 5.0


def _load() -> dict:
    try:
        return json.load(open(CACHE))
    except Exception:
        return {}


def _save(d: dict) -> None:
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(d, open(CACHE, "w"), indent=0, sort_keys=True)


def head(url: str, timeout: int = 45) -> int:
    """The status of a HEAD, following redirects. 0 when curl could not ask.

    curl, not urllib: Python's HTTPS fails silently on this machine against
    both archive.org and web.archive.org (see the project's notes on reaching
    the Archive), and a silent failure here reads as a dead citation. Which
    is why it goes through etl.net and not through a curl written here: 0 and
    404 mean different things to this script, and `Response.status` is where
    that distinction is defined."""
    return net.curl_response(url, method="HEAD", timeout=timeout).status


def cited(db: str) -> list:
    """One row per distinct address the corpus cites, with what it stands for.

    DISTINCT, because 584,660 entries cite 183 addresses: a volume's entries
    all share its URL. The entry count travels with the row so the report can
    say how much of the corpus a dead link costs."""
    conn = connect(db, readonly=True)
    try:
        rows = []
        for url, src, vols, n in conn.execute(
                "SELECT e.source_url, e.source,"
                "       GROUP_CONCAT(DISTINCT v.volume_code), COUNT(*)"
                "  FROM entries e LEFT JOIN volumes v ON v.id = e.volume_id"
                " WHERE e.source_url IS NOT NULL AND e.source_url <> ''"
                " GROUP BY e.source_url, e.source"
                " ORDER BY COUNT(*) DESC"):
            rows.append({"url": url, "source": src,
                         "volumes": vols or "", "entries": n})
        return rows
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# --fetched: a citation judged against the record of the fetch, not its shape

# What an Iowa volume's citation can be found to be. Every verdict but the
# last three is a fault, and each is a different one.
NO_CITATION = "cite nothing"
NOT_INDEXED = "not a page the fetch record holds"
OTHER_VOLUME = "a page of another volume"
NOT_READ = "a page the fetch recorded as missing"
NOT_SERVED = "does not answer"
OTHER_BYTES = "serves other bytes than the fetch wrote"
SAME_BYTES = "serves the bytes the fetch wrote"
NO_COPY = "no copy of the fetched page on this machine"
NOT_ASKED = "could not be asked (network)"
UNPLACED = "an Iowa citation in no volume this check can name"
FAULTS = (NO_CITATION, NOT_INDEXED, OTHER_VOLUME, NOT_READ, NOT_SERVED,
          OTHER_BYTES)

# A volume read from the Iowa site, by its code, `patent/ia_iowa_h5v1`. The
# code is how rows are chosen, NOT `source` or the URL: those are the two
# fields the 22 September bug got wrong, and `etl.aalt.ingest` still writes
# source='ia' and an archive.org address for any volume it ingests, so a
# re-ingest brings the bug back in exactly the rows a source filter skips.
_IOWA_CODE = re.compile(r"(?:^|/)ia_iowa_([a-z]\d+v\d+[a-z]*)$", re.I)


def iowa_volume(code: str) -> str:
    """`h5v1` for `patent/ia_iowa_h5v1`, "" for any other volume."""
    m = _IOWA_CODE.search((code or "").strip())
    return m.group(1).lower() if m else ""


def looks_iowa(row: dict) -> bool:
    """Whether any of a row's three fields says Iowa, however it says it.

    A row this is true of and `iowa_volume` cannot place (a code like
    `patent/ia_iowa_h5v1_2`, a `uiowa` row in an oddly named volume) is
    reported as unjudged rather than dropped: a check that silently skips
    the rows it cannot read has passed them."""
    return bool(iowa_volume(row.get("volumes", ""))
                or "iowa" in (row.get("volumes") or "").lower()
                or "uiowa" in (row.get("source") or "").lower()
                or "uiowa.edu" in (row.get("url") or "").lower())


def page_key(url: str) -> str:
    """A page address as the fetch record and a citation can both spell it.

    The capture index spells 345 of its printed pages
    `http://sdrc.lib.uiowa.edu:80/...` (101 of them in the fifteen cited
    volumes) and the rest without the port, and a capture may be asked for
    over http or https. None of that names a different page, so it is not let decide."""
    from etl.urls import wayback_original
    u = re.sub(r"^http://web\.archive\.org/", "https://web.archive.org/",
               (url or "").strip())
    parts = urlsplit(wayback_original(u))
    host = (parts.hostname or "").lower()
    return f"{host}{parts.path}" if host else ""


def pages_missing() -> dict:
    """{volume: the pages acquire could not read}, from its manifests.

    `etl.aalt.acquire.assemble_volume` keeps the first 40; the longest list
    today is 2. A page past the 40th has no text and no NOT_READ verdict, and
    is judged by its copy instead."""
    missing = {}
    texts = os.path.join(ROOT, "data", "aalt", "texts")
    for series in sorted(os.listdir(texts)) if os.path.isdir(texts) else ():
        path = os.path.join(texts, series, "manifest.json")
        if not os.path.exists(path):
            continue
        for name, meta in (json.load(open(path, encoding="utf-8")) or {}).items():
            m = re.match(r"iowa_(.+)\.txt$", name)
            if m and isinstance(meta, dict):
                missing[m.group(1).lower()] = {
                    int(n) for n in (meta.get("pages_missing") or ())}
    return missing


def fetch_record(cache_dir: str = "") -> tuple[dict, dict]:
    """({page key: (volume, printed page)}, {volume: pages missing}).

    The two records the Iowa fetch left behind, READ and never rebuilt: the
    capture index `etl.aalt.discover.wayback_index` cached (every 200-status
    PDF the Wayback Machine held under the site, one per page) and the
    manifests `etl.aalt.acquire` wrote. The index file is asked for by name
    first, because `wayback_index` fetches today's index live when its cache
    is absent, and today's index is not the record of the fetch. Absent, the
    index is empty and `--fetched` says it judged nothing."""
    from etl.aalt.discover import (IOWA_PREFIX, WAYBACK_CACHE,
                                   index_cache_path, iowa_volumes)
    cache_dir = cache_dir or WAYBACK_CACHE
    index = {}
    if os.path.isfile(index_cache_path(IOWA_PREFIX, cache_dir)):
        for vol, pages in iowa_volumes(cache_dir=cache_dir).items():
            for page, (_ts, url) in pages.items():
                index[page_key(url)] = (vol, page)
    return index, pages_missing()


def on_record(url: str, index: dict, missing: dict,
              volume: str = "") -> tuple[str, tuple]:
    """(fault or "", (volume, page)) for one cited address, offline.

    `volume` is the Iowa volume whose entries cite it, and the page must be
    one of that volume's: the right institution and a real page of another
    book is still the wrong citation. An address that wraps nothing --
    `https://archive.org/details/iowa_h5v1`, the citation these entries
    carried until 22 September -- is looked up as it stands and is not found,
    which is the point: its shape was perfect and no fetch ever touched it."""
    hit = index.get(page_key(url))
    if not hit:
        return NOT_INDEXED, ()
    if volume and hit[0] != volume:
        return OTHER_VOLUME, hit
    if hit[1] in missing.get(hit[0], ()):
        return NOT_READ, hit
    return "", hit


def sha256_of(path: str) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def served(url: str) -> tuple[str, str, int]:
    """(sha256 of the bytes the address serves today, the capture it landed
    on, its status). ("", "", 0) when the network could not be asked.

    Two requests, both through etl.net: a HEAD for where the redirect lands
    and its status, then the body to a temporary file, because a page PDF is
    binary and `curl_response` reads text. A body that does not arrive is
    "not asked", never a mismatch: a refusal from web.archive.org is not
    evidence about the file."""
    import tempfile
    r = net.curl_response(url, method="HEAD", timeout=90, retries=4,
                          ua=net.user_agent("source-urls"))
    if not r.asked:
        return "", "", 0
    time.sleep(FETCHED_SECONDS)
    fd, tmp = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        if not net.curl_to_file(url, tmp, timeout=120, retries=4,
                                ua=net.user_agent("source-urls")):
            return "", r.url, r.status
        return sha256_of(tmp), r.url, r.status
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
        time.sleep(FETCHED_SECONDS)


def iowa_rows(db: str) -> list:
    """One row per (address, volume) any of whose fields says Iowa, the
    uncited too.

    Chosen by volume code first, so a row is judged whatever its `source`
    says, and an entry with no `source_url` at all is a row of its own ("cite
    nothing") instead of falling out of `cited()`'s count. A `uiowa` source or
    address in any other volume is chosen too, and `judge_fetched` reports
    what it cannot place."""
    conn = connect(db, readonly=True)
    try:
        rows = []
        for code, url, src, n in conn.execute(
                "SELECT v.volume_code, COALESCE(e.source_url, ''),"
                "       GROUP_CONCAT(DISTINCT e.source), COUNT(*)"
                "  FROM entries e JOIN volumes v ON v.id = e.volume_id"
                " WHERE v.volume_code LIKE '%iowa%' OR e.source = 'uiowa'"
                "    OR e.source_url LIKE '%uiowa.edu%'"
                " GROUP BY v.volume_code, COALESCE(e.source_url, '')"
                " ORDER BY COUNT(*) DESC"):
            rows.append({"url": url, "source": src or "",
                         "volumes": code or "", "entries": n})
        return rows
    finally:
        conn.close()


def judge_fetched(rows: list, index: dict, missing: dict, cache_dir: str,
                  ask=None) -> list:
    """Each Iowa row with a verdict, judged against the fetch.

    Rows nothing about which says Iowa are left to the HEAD pass. `ask` is
    the network (`served`, looked up when called so a test can replace it)."""
    from etl.aalt.acquire import page_copy
    from etl.aalt.discover import WAYBACK_CACHE
    ask = ask or served
    out = []
    for r in rows:
        if not looks_iowa(r):
            continue
        r = dict(r)
        vol = iowa_volume(r["volumes"])
        if not vol:
            r["page"], r["verdict"] = "", UNPLACED
            out.append(r)
            continue
        if not (r["url"] or "").strip():
            r["page"], r["verdict"] = "", NO_CITATION
            out.append(r)
            continue
        fault, hit = on_record(r["url"], index, missing, volume=vol)
        r["page"] = f"{hit[0]} p.{hit[1]}" if hit else ""
        if fault:
            r["verdict"] = fault
            out.append(r)
            continue
        copy = page_copy(hit[0], hit[1], cache_dir or WAYBACK_CACHE)
        if not os.path.isfile(copy):
            r["verdict"] = NO_COPY
            out.append(r)
            continue
        want = sha256_of(str(copy))
        got, landed, status = ask(r["url"])
        r["landed"], r["status"] = landed, status
        # A 4xx is an answer about the address. 429 and 5xx are the archive
        # refusing to be asked just now, which says nothing about the file.
        dead = 400 <= status < 500 and status != 429
        r["verdict"] = (NOT_SERVED if dead
                        else NOT_ASKED if not got
                        else SAME_BYTES if got == want else OTHER_BYTES)
        out.append(r)
    return out


def report_fetched(judged: list) -> int:
    """Print what --fetched saw, how much of it, and the exit status.

    A pass is a claim about the page each address names, which for these
    volumes is page 1 of the book (no entry records its own page): the
    address is the fetched file, not the entry's page."""
    by: dict = {}
    for r in judged:
        by.setdefault(r["verdict"], []).append(r)
    total = sum(r["entries"] for r in judged)
    vols = {r["volumes"] for r in judged}
    print(f"\n{len(judged)} citations of {len(vols)} Iowa volumes, held by"
          f" {total:,} entries, judged against the fetch record\n")
    for verdict in (SAME_BYTES,) + FAULTS + (NO_COPY, NOT_ASKED, UNPLACED):
        rs = by.get(verdict, [])
        if rs:
            print(f"  {len(rs):>4}  {verdict}"
                  f"  ({sum(r['entries'] for r in rs):,} entries)")
    # Which capture each one landed on: "nearest to 2016" is the archive's
    # choice, and it is not always the capture the fetch read.
    for r in judged:
        if r["verdict"] == SAME_BYTES:
            when = (r.get("landed") or "").split("/web/", 1)[-1].split("/", 1)[0]
            print(f"        {r['page']:<14} landed on capture {when}")
    for r in judged:
        if r["verdict"] != SAME_BYTES:
            print(f"\n  {r['entries']:>7,} entries  {r['verdict']}"
                  f"  ({r['volumes']})")
            print(f"            {r['url'] or '(no source_url)'}")
            if r.get("landed"):
                print(f"            landed on {r['landed']}")
    if any(r["verdict"] in FAULTS for r in judged):
        return 1
    # Anything left unjudged is not a pass: a check that compared ten of
    # fifteen addresses has not said the fifteenth serves the right file.
    unjudged = (by.get(NO_COPY, []) + by.get(NOT_ASKED, [])
                + by.get(UNPLACED, []))
    return 2 if unjudged or not judged else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--csv", default="")
    ap.add_argument("--recheck", action="store_true",
                    help="ask again about addresses already cached")
    ap.add_argument("--source", default="",
                    help="only this source ('ia', 'uiowa', 'ref')")
    ap.add_argument("--fetched", action="store_true",
                    help="judge every Wayback citation against the fetch record:"
                         " the page it names was indexed and read, and the"
                         " bytes it serves are the bytes the fetch wrote")
    ap.add_argument("--cache", default="",
                    help="the Wayback fetch cache (default data/aalt/"
                         "wayback_cache; a worktree's copy dangles)")
    a = ap.parse_args(argv)

    if a.fetched:
        if a.source:
            print("--source has no meaning beside --fetched, which judges"
                  " every Iowa row whatever its source says")
            return 2
        index, missing = fetch_record(a.cache)
        if not index:
            print("no capture index of the Iowa site on this machine:"
                  " nothing judged (pass --cache)")
            return 2
        return report_fetched(judge_fetched(iowa_rows(a.db), index, missing,
                                            a.cache))

    rows = cited(a.db)
    if a.source:
        rows = [r for r in rows if r["source"] == a.source]
    cache = {} if a.recheck else _load()
    asked = 0
    for r in rows:
        if r["url"] not in cache:
            host = (urlsplit(r["url"]).hostname or "").lower()
            cache[r["url"]] = head(r["url"])
            asked += 1
            time.sleep(SLOW_SECONDS if host in SLOW_HOSTS else POLITE_SECONDS)
            if asked % 20 == 0:
                _save(cache)
                print(f"  ... asked about {asked}", flush=True)
        r["status"] = cache[r["url"]]
    _save(cache)

    dead = [r for r in rows if 400 <= r["status"] < 600]
    unasked = [r for r in rows if not r["status"]]
    alive = [r for r in rows if 200 <= r["status"] < 400]
    lost = sum(r["entries"] for r in dead)
    total = sum(r["entries"] for r in rows)

    print(f"\n{len(rows)} distinct addresses cited by {total:,} entries"
          f" ({asked} asked fresh)\n")
    by_src: dict = {}
    for r in rows:
        s = by_src.setdefault(r["source"] or "?", {"n": 0, "dead": 0, "e": 0})
        s["n"] += 1
        s["e"] += r["entries"]
        s["dead"] += 1 if 400 <= r["status"] < 600 else 0
    for src, s in sorted(by_src.items()):
        print(f"  {src:<8} {s['n']:>4} addresses  {s['e']:>9,} entries"
              f"  {s['dead']} dead")
    print(f"\n  {len(alive):>4}  answer")
    print(f"  {len(dead):>4}  DO NOT, and cost {lost:,} entries their route"
          " back to the source")
    if unasked:
        print(f"  {len(unasked):>4}  could not be asked (network); NOT counted"
              " as dead")
    for r in sorted(dead, key=lambda r: -r["entries"]):
        print(f"\n  {r['entries']:>7,} entries  HTTP {r['status']}"
              f"  source={r['source']}")
        print(f"            {r['url']}")
        print(f"            {r['volumes'][:120]}")
    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["url", "source", "volumes",
                                              "entries", "status"])
            w.writeheader()
            w.writerows(rows)
        print(f"\n-> {a.csv}")
    if dead:
        return 1
    return 2 if unasked and not alive else 0


if __name__ == "__main__":
    sys.exit(main())
