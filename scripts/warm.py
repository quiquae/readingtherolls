"""Warm every worker after a restart, so no reader pays the cold cost.

WHY

uvicorn runs this site with four workers, and the corpus-wide work a place
page needs (`web.analytics.movement_network`, and the mtime-keyed caches
beside it) is memoised PER PROCESS. So a restart leaves four cold caches, not
one, and the first four requests each pay it. Measured in one process: hit 0
took 11.55s and hits 1 to 4 took 2.0 to 2.2s.

That is also why the slowness looked unfixable for a day. Fetching a page
twice and seeing 45 seconds both times reads as "the cache is broken", when
what actually happened is that the two requests were balanced onto two
different cold workers and the cache worked perfectly both times. You cannot
tell those apart from outside, which is exactly the kind of thing this project
keeps being caught by.

Nothing here makes the site faster. It moves the cost off the first readers
after a deploy and onto a script that does not mind waiting.

    python3 scripts/warm.py                     # after a kickstart
    python3 scripts/warm.py --base http://127.0.0.1:8000

Run it after `launchctl kickstart -k gui/501/com.rolls.web8010`.

NOT scripts/warm_edge.py, which is the other cache. This warms four worker
processes with a dozen local requests, in seconds, and is about the next few
READERS. That one walks all 982,009 sitemap URLs against the public domain,
takes hours, and is about the next CRAWL: Cloudflare holds a reading page for
a build (web/caching.py), but only ever holds what somebody has fetched, and
a crawler asking for a cold URL gets a MISS against this laptop. Restart:
warm.py. New corpus: both.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from etl import net                                               # noqa: E402

LOCAL = "http://127.0.0.1:8010"
LOG = os.environ.get("ROLLS_LOG", "data/logs/rolls-web.log")
LOG_BLOCK_BYTES = 8 * 1024 * 1024
# `INFO:     Child process [52716] died` -- the pid sits in the middle, which
# is what defeated the first version of this check.
DEATH_RX = re.compile(r"Child process \[\d+\] died")
START_MARK = "Started parent process"
# Enough requests that every worker is very likely to have served one. With
# four workers and round-robin-ish balancing, 4 would do in theory and rarely
# does in practice, so this asks for a comfortable margin rather than trying
# to be clever about which worker answered.
ROUNDS = 3
# The routes that actually pay the corpus-wide cost. A place page carrying a
# third of the corpus is the worst of them, and is what warms the movement
# network every other place page then reuses.
#
# /years and /glossary each build a memo_whole_corpus GROUP BY over every
# entry the first time they are asked: measured on the served corpus, 8.99s
# and 2.76s cold against 0.02s once built. Off a warm cache they are two of
# the fastest pages here, so the only question is who pays the first one, and
# the answer should never be a reader. /years is also 312 links to year pages
# and /glossary 40 to act definitions, so a crawler arriving at either finds
# a lot of the site.
#
# /series/patent pays for ALL eight series pages: they share one
# _series_facts memo, so warming the biggest warms the rest. 11.25s cold.
#
# /families builds the family label index -- 100,204 rows through a
# correlated label lookup, ~9 s, on a background thread. Every /families/{a-z}
# shard is a slice of it, and a shard asked before it exists falls back to a
# bounded live query that is still expensive: measured on the live site
# seconds after a restart, /families/b did not answer inside ninety seconds.
# Asking for it here is what makes that path rare instead of the first
# reader's problem.
ROUTES = ("/place/westminster", "/search?q=pardon", "/people", "/",
          "/years", "/glossary", "/series/patent", "/families",
          # THE CHART PAGES, and they matter more than the rest. A reader who
          # opens /itinerary on a cold worker waits for /api/itinerary.json --
          # 799 KB, measured at 6.5 to 11 seconds cold against 0.02s warm --
          # and watches six empty frames while it comes. None of these was in
          # this list, so every restart left that cost with the first reader.
          "/itinerary", "/viz", "/map", "/topic",
          # /subjects builds spine.tag_entry_counts, which every subject page's
          # narrower subjects and the subjects sitemap read: 4.8 s cold.
          "/subjects")


def declared_endpoints(base: str, routes=ROUTES) -> list:
    """The data URLs the pages themselves name, so this list cannot go stale.

    A chart page names what it waits on in its own markup --
    `<div id="itin-data" data-api="/api/itinerary.json">` -- and a hand-kept
    list of endpoints to warm is wrong the day somebody adds a chart. It was
    already wrong: /api/itinerary.json was the single slowest thing on the
    site and appeared in no warm list anywhere. Failures are ignored on
    purpose; warming is best-effort and must never be the reason a restart
    script exits non-zero.
    """
    found: list = []
    for path in routes:
        try:
            body = net.curl_text(base + path, timeout=180) or ""
        except Exception:
            continue
        for api in re.findall(r'data-api="(/[^"]+)"', body):
            if api not in found:
                found.append(api)
    return found


def oom_deaths(log_path: str = LOG) -> tuple[int | None, str]:
    """(workers killed since this run started, what was measured).

    THE FAILURE THIS SITE COULD NOT SEE. An out-of-memory kill leaves
    `INFO:     Child process [N] died` and nothing else -- no traceback, and at
    INFO, indistinguishable from routine shutdown chatter. The origin log had
    accumulated over a thousand of them while the site served readers, and
    nobody knew, because nothing ever looked. This looks.

    Counted since the last `Started parent process`, so it means "workers lost
    in the run that is up now" rather than a lifetime total that only ever
    grows. A fresh restart should say 0.

    TWO WAYS THIS CHECK ALREADY LIED, both fixed here, both worth keeping
    written down because both reported a clean pass:

    1. The line is `Child process [52716] died`, with the pid in the MIDDLE.
       Searching for the phrase "Child process died" matched nothing at all in
       a log holding 1,069 of them, and nothing at all reads exactly like
       nothing wrong.
    2. Reading only the tail. The parent's start banner was 79 MB above the
       end of a 545 MB log, so a 64 MB window could not see it, and a window
       that finds no start banner sees no deaths after it either.

    So this makes one forward pass over the whole file, in line-aligned blocks
    (a match can then never straddle a block), and holds only a counter.
    `errors="replace"` is not decoration either: the log carries non-UTF8 bytes
    from percent-encoded request paths, which is why plain `grep` calls it
    binary and reports nothing -- a third way to be told everything is fine.
    """
    deaths = 0
    at_last_start = None
    carry = ""
    try:
        size = os.path.getsize(log_path)
        with open(log_path, "rb") as f:
            while True:
                block = f.read(LOG_BLOCK_BYTES)
                if not block:
                    break
                text = carry + block.decode("utf-8", "replace")
                cut = text.rfind("\n") + 1          # keep blocks line-aligned
                carry, text = text[cut:], text[:cut]
                start = text.rfind(START_MARK)
                if start >= 0:
                    at_last_start = deaths + len(DEATH_RX.findall(text, 0, start))
                deaths += len(DEATH_RX.findall(text))
        if carry:
            if START_MARK in carry:
                at_last_start = deaths + len(
                    DEATH_RX.findall(carry, 0, carry.rfind(START_MARK)))
            deaths += len(DEATH_RX.findall(carry))
    except OSError as e:
        return None, f"cannot read {log_path}: {e}"
    where = f"({size / 1e6:.0f} MB of log)"
    if at_last_start is None:
        return deaths, f"over the whole log -- no start banner in it {where}"
    return deaths - at_last_start, f"since the last start {where}"


def report_oom(log_path: str = LOG) -> int:
    """Say out loud whether workers are being killed. Non-zero if they are."""
    n, how = oom_deaths(log_path)
    if n is None:
        print(f"oom: UNKNOWN -- {how}", file=sys.stderr)
        return 2
    if not n:
        print(f"oom: no workers killed {how}")
        return 0
    print(f"oom: {n} WORKER(S) KILLED {how}.\n"
          f"  This is the out-of-memory killer, not a crash: a worker taken\n"
          f"  this way logs `Child process died` and no traceback, so there\n"
          f"  is nothing else to find. The route that grew the worker is in\n"
          f"  the log just before it, at WARNING/ERROR:\n"
          f"    grep -a 'memory: worker' {log_path} | tail -20\n"
          f"  Check what else is on the box first (`uptime`, "
          f"`sysctl vm.swapusage`):\n"
          f"  a corpus rebuild on the same machine has done this before.",
          file=sys.stderr)
    return 1


def fetch(base: str, path: str, timeout: int = 180) -> tuple[str, float]:
    """(status, seconds) for one request, measured by curl rather than by us.

    The body is fetched and discarded: this is warming a worker's caches, and
    holding a 650 KB entry page in a string to throw it away is the only cost
    that would be paid twice."""
    r = net.curl_response(base.rstrip("/") + path, timeout=timeout,
                          want_body=False)
    return (f"{r.status:03d}" if r.status else "000"), r.seconds


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="warm", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=LOCAL)
    ap.add_argument("--rounds", type=int, default=ROUNDS)
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--log", default=LOG,
                    help="origin log to read worker deaths from")
    # THE OOM CHECK IS LAPTOP-ONLY, AND SAYING SO BEATS WEAKENING IT.
    # LOG is $ROLLS_LOG, the web process's log. The
    # VPS logs to journald and will never write that file, so an
    # unreadable log there is not evidence of anything -- while on the
    # laptop it IS suspicious, which is why report_oom returns 2 and must
    # go on doing so. deploy.sh step 5b passes this flag; measured
    # 2026-10-12, without it every deploy printed "warming did not
    # finish" after warming perfectly well.
    ap.add_argument("--skip-oom", action="store_true",
                    help="do not check the worker log for OOM kills; for a"
                         " host that does not write one (the VPS logs to"
                         " journald)")
    ap.add_argument("--oom-only", action="store_true",
                    help="just report out-of-memory kills; send no requests")
    args = ap.parse_args(argv)

    if args.oom_only:
        return report_oom(args.log)

    worst = 0.0
    # the endpoints the pages declare, warmed once each before the rounds
    for path in declared_endpoints(args.base):
        status, secs = fetch(args.base, path)
        worst = max(worst, secs)
        if not args.quiet:
            print(f"  {status}  {secs:6.2f}s  {path}  (declared by a page)")
    for n in range(args.rounds * len(ROUTES)):
        path = ROUTES[n % len(ROUTES)]
        status, secs = fetch(args.base, path)
        worst = max(worst, secs)
        if not args.quiet:
            print(f"  {status}  {secs:6.2f}s  {path}")
        if status == "000":
            # DO NOT WAVE THIS AWAY. On 11 August this printed after a
            # kickstart, was read as "the workers are still booting", and the
            # site was in fact down: the old uvicorn master had shut down too
            # slowly under memory pressure, so launchd's restart could not
            # bind and looped on `[Errno 48] Address already in use`. The
            # site served 502s for several minutes while that message sat in
            # the log being explained away.
            #
            # So this now says what to check, rather than asking a question
            # whose comfortable answer is "yes, probably".
            print(f"{args.base} did not answer.\n"
                  f"  It is NOT enough to assume the workers are booting.\n"
                  f"  lsof -i tcp:{args.base.rsplit(':', 1)[-1]} -sTCP:LISTEN\n"
                  f"  tail $ROLLS_LOG\n"
                  f"  'Address already in use' means a stale master still\n"
                  f"  holds the port: kill it, then kickstart again.",
                  file=sys.stderr)
            return 1
        time.sleep(0.5)          # let the balancer move on to another worker

    if not args.quiet:
        print(f"warm: slowest request {worst:.2f}s")
    if args.skip_oom:
        return 0
    return report_oom(args.log)


if __name__ == "__main__":
    sys.exit(main())
