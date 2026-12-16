"""Fetch the AALT reign index pages into data/aalt/cache/.

Usage:
    python3 -m etl.aalt.fetch_index            # fetch missing pages only
    python3 -m etl.aalt.fetch_index --force    # re-fetch everything
    python3 -m etl.aalt.fetch_index --only HenryIII EdwardI

Polite crawler: 1 request / 2 seconds, identifying User-Agent, skip-if-cached.
Writes raw HTML to data/aalt/cache/<stem>.html. (The .md files already in
that directory are markdown extracts saved during the initial survey; the
parser understands both formats and prefers .html when present.)

Stdlib only. Not run inside the sandbox session that authored it -- intended
to be run by the repo owner on his own machine.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from etl.net import curl_to_file, user_agent

from .pages import REIGN_PAGES, USER_AGENT

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "data" / "aalt" / "cache"
THROTTLE_SECONDS = 2.0
TIMEOUT = 60


def fetch_one(url: str, dest: Path) -> tuple[bool, str]:
    """Fetch via the shared curl fetcher (SSL-safe on this machine)."""
    if not curl_to_file(url, str(dest), timeout=TIMEOUT, ua=USER_AGENT, min_bytes=1):
        return False, "download failed (404/timeout/DNS)"
    return True, f"{dest.stat().st_size} bytes"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--force", action="store_true", help="re-fetch even if cached")
    ap.add_argument("--only", nargs="*", default=None, help="page stems to fetch")
    args = ap.parse_args(argv)

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    failures = []
    first = True
    for stem, reign, url in REIGN_PAGES:
        if args.only and stem not in args.only:
            continue
        dest = CACHE_DIR / f"{stem}.html"
        if dest.exists() and not args.force:
            print(f"[skip]  {stem}: cached ({dest.stat().st_size} bytes)")
            continue
        if not first:
            time.sleep(THROTTLE_SECONDS)
        first = False
        ok, msg = fetch_one(url, dest)
        print(f"[{'ok' if ok else 'FAIL'}]  {stem} <- {url}: {msg}")
        if not ok:
            failures.append((stem, url, msg))

    if failures:
        print(f"\n{len(failures)} page(s) failed:", file=sys.stderr)
        for stem, url, msg in failures:
            print(f"  {stem}  {url}  {msg}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
