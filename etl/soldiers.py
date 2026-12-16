"""Scraper for the Soldier in Later Medieval England database.

Source: https://www.medievalsoldier.org/database/ (AHRC-funded; musters,
retinue/protection rolls 1369-1453). Compiled third-party data — honour the
project's reuse terms and link back to their records; see docs/SCRAPING.md.

How the site works
------------------
A session-based PHP form, *not* JavaScript-rendered (the ``ksearch3.4.js`` /
``getnames.php`` paths are dead legacy from an ASP.NET -> PHP migration):

1. ``GET /database/`` seeds a ``PHPSESSID`` cookie.
2. ``POST /database/`` with ``mainsearch`` + filter fields renders results
   server-side as a flat 11-column ``<tr style='font-size:0.66em;'>`` table.

There is a hard **15,000-row cap** per query (a ``%a%`` wildcard returns exactly
15000). The full corpus is ~250k rows, so a single pull is impossible.

Crawl strategy — surname prefix tree
------------------------------------
Surname matches exactly by default (``Hall`` -> 183) and accepts SQL wildcards
(``a%`` -> 11,658 = surnames starting 'a'). We crawl ``a%``..``z%`` and, whenever
a prefix saturates the cap, recurse into ``aa%``..``az%`` and so on. Prefixes are
disjoint and the tree is complete, so the union is the whole dataset with no
double-counting and clean resumability.

Resumability
------------
* Each prefix's raw HTML is cached under ``<cache>/<prefix>.html``; a re-run
  reuses the cache and re-fetches nothing already on disk.
* ``<cache>/.state.json`` records which prefixes are done vs. expanded.
* Parsed rows are streamed to ``<out>.jsonl`` (deduped by a content hash), so an
  interrupted crawl resumes without losing or duplicating records.

Stdlib only (urllib + http.cookiejar): no JS engine required, unlike etl.scrape.

Usage
-----
    python3 -m etl.soldiers crawl                      # full prefix-tree crawl
    python3 -m etl.soldiers crawl --delay 2.0          # gentler throttle
    python3 -m etl.soldiers crawl --limit-prefixes 2   # smoke test: a%, b% only
    python3 -m etl.soldiers parse                       # rebuild jsonl from cache
"""
from __future__ import annotations

from etl.dates import year_of
from etl.io import atomic_write
from etl.net import user_agent

import argparse
import html as _html
import http.cookiejar
import json
import os
import re
import ssl
import sys
import time
import urllib.parse
import urllib.request

BASE = "https://www.medievalsoldier.org/database/"
CAP = 15000                       # hard server-side result limit per query
ALPHABET = "abcdefghijklmnopqrstuvwxyz"
MAX_DEPTH = 4                     # surname prefix length before we give up recursing
UA = user_agent("soldiers")   # the PROJECT identity — it used to claim another project

# 11 columns in display order, as rendered by the results table.
COLS = ["name", "origin", "status", "rank", "service", "captain",
        "lieutenant", "commander", "date", "source_type", "ref"]

_ROW_RE = re.compile(r"<tr style='font-size:0\.66em;'>(.*?)</tr>", re.S)
_TD_RE = re.compile(r"<td>(.*?)</td>", re.S)
_TAG_RE = re.compile(r"<.*?>")


# ---------------------------------------------------------------------------
# HTTP session
# ---------------------------------------------------------------------------
def _ssl_context() -> ssl.SSLContext:
    """Verified TLS using certifi's CA bundle — the framework Python on macOS
    ships without one, so ssl.create_default_context() can't find issuers."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001 — last resort: verify against system default
        return ssl.create_default_context()


def make_opener() -> urllib.request.OpenerDirector:
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar),
        urllib.request.HTTPSHandler(context=_ssl_context()))
    opener.addheaders = [("User-Agent", UA)]
    return opener


def _post_fields(surname: str) -> bytes:
    """Form payload for a surname query (all other filters empty, all datasets)."""
    fields = {
        "mainsearch": "mainsearch", "downloadds": "0",
        "datasets": "111",          # TNA + French Garrisons + Protections
        "orderby": "S_Date", "asc": "ASC",
        "surname": surname, "fname": "", "origin": "", "captain": "",
        "lieutenant": "", "commander": "", "service": "",
        "yearmin": "", "yearmax": "", "ref": "", "rank": "", "status": "",
        "id_person": "id_person", "id_source": "id_source", "empty": "empty",
    }
    return urllib.parse.urlencode(fields).encode("ascii")


def query(opener, surname: str, retries: int = 3) -> str:
    """POST a surname query; returns the (latin-1) HTML. Retries with backoff."""
    last = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(BASE, data=_post_fields(surname),
                                         method="POST")
            with opener.open(req, timeout=60) as resp:
                return resp.read().decode("latin-1", errors="replace")
        except Exception as e:  # noqa: BLE001 — network; back off and retry
            last = e
            time.sleep(2.0 * attempt)
    raise RuntimeError(f"query({surname!r}) failed after {retries}: {last!r}")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
def _cell(raw: str) -> str:
    return _html.unescape(_TAG_RE.sub("", raw)).replace("\xa0", " ").strip()


def parse_rows(html_text: str) -> list[dict]:
    """Extract the 11-column soldier rows from a results page."""
    out = []
    for r in _ROW_RE.findall(html_text):
        cells = [_cell(c) for c in _TD_RE.findall(r)]
        if len(cells) != len(COLS):
            continue
        rec = dict(zip(COLS, cells))
        rec.update(parse_soldier_name(rec["name"]))
        rec["year"] = _year(rec["date"])
        rec["dataset"] = _dataset(rec["source_type"], rec["ref"])
        out.append(rec)
    return out


def parse_soldier_name(name: str) -> dict:
    """'Hall, Thomas atte' -> surname 'Hall', forename 'Thomas', particle 'atte'.

    Names render 'Surname, Forename [particle]'. Some have no comma (single
    token) — keep it as the surname and leave the forename empty."""
    surname, sep, rest = name.partition(",")
    surname = surname.strip()
    forename = particle = ""
    if sep:
        toks = rest.split()
        if toks:
            forename = toks[0]
            particle = " ".join(toks[1:])
    return {"surname": surname, "forename": forename, "particle": particle}


def _year(date: str) -> int | None:
    """Service date is YYYYMMDD; plausible medieval years only."""
    return year_of(date, lo=1000, hi=1600)


def _dataset(source_type: str, ref: str) -> str:
    """Derive the originating dataset from source type / TNA class."""
    st = (source_type or "").lower()
    if "protection" in st or re.search(r"\bC ?61\b", ref or ""):
        return "protections"
    if "garrison" in st or "garrison" in (ref or "").lower():
        return "french_garrisons"
    return "tna"


def row_hash(rec: dict) -> str:
    import hashlib
    key = "|".join(rec.get(c, "") for c in COLS)
    return hashlib.sha1(key.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Crawl
# ---------------------------------------------------------------------------
def _load_state(path: str) -> dict:
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"done": {}, "expanded": [], "truncated": []}


def _save_state(path: str, state: dict) -> None:
    atomic_write(path, json.dumps(state, indent=0, sort_keys=True))


def fetch_prefix(opener, prefix: str, cache_dir: str, delay: float,
                 log=print) -> str:
    """Return a prefix's HTML, fetching (and caching, throttled) on a miss."""
    cpath = os.path.join(cache_dir, f"{prefix}.html")
    if os.path.exists(cpath):
        with open(cpath, encoding="latin-1") as f:
            return f.read()
    log(f"  fetch surname={prefix}% …")
    html_text = query(opener, prefix + "%")
    with open(cpath, "w", encoding="latin-1") as f:
        f.write(html_text)
    time.sleep(delay)
    return html_text


def crawl(cache_dir: str, out_jsonl: str, delay: float = 1.5,
          max_depth: int = MAX_DEPTH, limit_prefixes: int | None = None,
          quiet: bool = False) -> dict:
    os.makedirs(cache_dir, exist_ok=True)
    state_path = os.path.join(cache_dir, ".state.json")
    state = _load_state(state_path)
    log = (lambda *_: None) if quiet else print

    opener = make_opener()
    opener.open(BASE, timeout=60)        # seed PHPSESSID

    seen = set()
    if os.path.exists(out_jsonl):        # resume: don't re-append known rows
        with open(out_jsonl, encoding="utf-8") as f:
            for line in f:
                try:
                    seen.add(json.loads(line)["row_hash"])
                except Exception:        # noqa: BLE001 — tolerate a torn last line
                    pass

    queue = list(ALPHABET[:limit_prefixes] if limit_prefixes else ALPHABET)
    saved = 0
    out = open(out_jsonl, "a", encoding="utf-8")
    try:
        while queue:
            p = queue.pop(0)
            if p in state["done"] or p in state["expanded"]:
                continue
            html_text = fetch_prefix(opener, p, cache_dir, delay, log)
            rows = parse_rows(html_text)
            capped = len(rows) >= CAP
            if capped and len(p) < max_depth:
                state["expanded"].append(p)
                queue[:0] = [p + c for c in ALPHABET]   # depth-first
                log(f"  surname={p}% saturated ({len(rows)}); recursing")
                _save_state(state_path, state)
                continue
            if capped:                                   # can't split further
                state.setdefault("truncated", []).append(p)
                log(f"  WARNING surname={p}% still capped at depth {len(p)} — "
                    "rows beyond 15000 not retrievable")
            new = 0
            for rec in rows:
                h = row_hash(rec)
                if h in seen:
                    continue
                seen.add(h)
                rec["row_hash"] = h
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                new += 1
            out.flush()
            saved += new
            state["done"][p] = len(rows)
            _save_state(state_path, state)
            log(f"  surname={p}%: {len(rows)} rows, +{new} new "
                f"(total {saved})")
    finally:
        out.close()
    log(f"\nCrawl complete: {saved} new rows -> {out_jsonl}")
    log(f"State: {state_path}")
    return {"saved": saved, "prefixes_done": len(state["done"]),
            "expanded": len(state["expanded"]),
            "truncated": len(state.get("truncated", []))}


def parse_cache(cache_dir: str, out_jsonl: str, quiet: bool = False) -> dict:
    """Re-derive the jsonl purely from cached HTML (no network)."""
    log = (lambda *_: None) if quiet else print
    state = _load_state(os.path.join(cache_dir, ".state.json"))
    done = set(state["done"])
    seen, saved = set(), 0
    with open(out_jsonl, "w", encoding="utf-8") as out:
        for p in sorted(done):
            cpath = os.path.join(cache_dir, f"{p}.html")
            if not os.path.exists(cpath):
                continue
            with open(cpath, encoding="latin-1") as f:
                for rec in parse_rows(f.read()):
                    h = row_hash(rec)
                    if h in seen:
                        continue
                    seen.add(h)
                    rec["row_hash"] = h
                    out.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    saved += 1
    log(f"Parsed {saved} rows from cache -> {out_jsonl}")
    return {"saved": saved}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.soldiers", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["crawl", "parse"],
                    help="crawl the site, or re-parse cached HTML")
    ap.add_argument("--cache", default="data/soldiers_cache",
                    help="raw-HTML cache dir (default: data/soldiers_cache)")
    ap.add_argument("--out", default="data/soldiers.jsonl",
                    help="parsed records output (default: data/soldiers.jsonl)")
    ap.add_argument("--delay", type=float, default=1.5,
                    help="seconds between requests (default: 1.5)")
    ap.add_argument("--max-depth", type=int, default=MAX_DEPTH,
                    help="max surname-prefix length before giving up recursing")
    ap.add_argument("--limit-prefixes", type=int,
                    help="only crawl the first N top-level letters (smoke test)")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.what == "parse":
        res = parse_cache(args.cache, args.out, quiet=args.quiet)
    else:
        res = crawl(args.cache, args.out, delay=args.delay,
                    max_depth=args.max_depth,
                    limit_prefixes=args.limit_prefixes, quiet=args.quiet)
    if not args.quiet:
        print(f"Done: {res}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
