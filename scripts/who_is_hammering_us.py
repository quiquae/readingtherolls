#!/usr/bin/env python3
"""Who is actually making these requests, named by reverse DNS.

WHY THIS EXISTS. "Rate-limit the scrape" sat on the list as OWNER ONLY and
NOTHING TO DO, on a measurement from 21 September: 295,313 requests from
23,497 distinct addresses, mostly rotating IPv6 prefixes, which defeats per-IP
limiting by construction. That was true and it is now out of date.

A SNAPSHOT, and the reason this is a script and not a paragraph. Run on
22 September over the last 100,000 log lines, the shape was:

    IPv4 ~55,000      IPv6 ~750           (it was the other way round)
    ~34%  *.bc.googleusercontent.com      Google Cloud instances
    ~8%   proxy-*.ahrefs.net              Ahrefs, via its PROXY fleet
    ~3%   *.bl.bot.semrush.com            Semrush's declared crawler

Those figures will be wrong by the time anyone reads them, which is the point:
run it. A measurement written into prose stops being a measurement, and this
project has a design audit dated five weeks stale to prove it.

Which is a completely different problem from the first one. A rotation across
23,497 residential addresses cannot be rate-limited; twenty thousand requests
from Google Cloud and a commercial SEO proxy fleet can be, with a rule per
operator, and no reader of a medieval charter site browses from a GCP VM.

NAMED FROM DNS, NOT FROM MEMORY. The operator of an address block is a fact to
look up, not to recall: this asks the resolver for a sample address out of each
block and prints what it says, so the attribution can be checked. Blocks with
no reverse DNS are reported as unattributed rather than guessed at.

OUR OWN TRAFFIC IS SEPARATED. 127.0.0.1 is this session's own health checks,
the walker and the surface checks -- 6,607 of the last 100,000, which would
otherwise inflate every share by a tenth.

IT BLOCKS NOTHING. The app already rate-limits per IP (web/ratelimit.py) and
robots.txt already forbids the expensive routes, and neither is the answer
here; the lever is the Cloudflare zone and it belongs to the owner. Building
blocking machinery on the laptop was considered and rejected.

    python3 scripts/who_is_hammering_us.py
    python3 scripts/who_is_hammering_us.py --lines 400000 --top 20
"""
from __future__ import annotations

import argparse
import collections
import os
import re
import socket
import subprocess
import sys

LOG = os.environ.get("ROLLS_LOG", "data/logs/rolls-web.log")
# uvicorn: `INFO:     203.0.113.7:0 - "GET /person/x HTTP/1.1" 200 OK`
LINE = re.compile(r"INFO: +(?P<addr>\[?[0-9a-fA-F:.]+\]?):\d+ - \"(?P<verb>\w+) "
                  r"(?P<path>\S+)")
V4 = re.compile(r"^(\d{1,3})\.(\d{1,3})\.")
OURS = ("127.0.0.1", "::1", "localhost")


def tail(path: str, lines: int) -> list:
    try:
        r = subprocess.run(["tail", "-n", str(lines), path],
                           capture_output=True, text=True, timeout=300)
        return (r.stdout or "").splitlines()
    except Exception:
        return []


def reverse(addr: str) -> str:
    try:
        return socket.gethostbyaddr(addr)[0]
    except Exception:
        return ""


def operator(host: str) -> str:
    """The operator a reverse-DNS name identifies, or "" if it names nobody.

    Matched on the registrable tail rather than on a substring, so a hostname
    that merely CONTAINS a provider's name is not credited to them."""
    h = (host or "").rstrip(".").lower()
    if not h:
        return ""
    for suffix, name in (
            ("bc.googleusercontent.com", "Google Cloud"),
            ("googleusercontent.com", "Google Cloud"),
            ("google.com", "Google"),
            ("googlebot.com", "Googlebot"),
            ("ahrefs.net", "Ahrefs"),
            ("ahrefs.com", "Ahrefs"),
            ("semrush.com", "Semrush"),
            ("amazonaws.com", "AWS"),
            ("ovh.net", "OVH"),
            ("ovh.ca", "OVH"),
            ("hetzner.com", "Hetzner"),
            ("digitalocean.com", "DigitalOcean"),
            ("linode.com", "Linode"),
            ("msn.com", "Bingbot"),
            ("search.msn.com", "Bingbot"),
            ("applebot.apple.com", "Applebot"),
            ("crawl.baidu.com", "Baidu"),
            ("yandex.com", "Yandex"),
            ("anthropic.com", "Anthropic"),
            ("openai.com", "OpenAI"),
    ):
        if h.endswith(suffix):
            return name
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--log", default=LOG)
    ap.add_argument("--lines", type=int, default=100000)
    ap.add_argument("--top", type=int, default=14,
                    help="how many /16 blocks to resolve")
    a = ap.parse_args(argv)

    rows = tail(a.log, a.lines)
    if not rows:
        print(f"nothing read from {a.log}")
        return 2
    blocks: collections.Counter = collections.Counter()
    addrs: set = set()
    paths: collections.Counter = collections.Counter()
    v4 = v6 = ours = 0
    sample: dict = {}
    for line in rows:
        m = LINE.search(line)
        if not m:
            continue
        addr = m.group("addr").strip("[]")
        if addr in OURS:
            ours += 1
            continue
        addrs.add(addr)
        paths["/" + m.group("path").lstrip("/").split("/")[0].split("?")[0]] += 1
        b = V4.match(addr)
        if b:
            v4 += 1
            key = f"{b.group(1)}.{b.group(2)}.0.0/16"
            blocks[key] += 1
            sample.setdefault(key, addr)
        else:
            v6 += 1
            blocks[":".join(addr.split(":")[:2]) + "::/32"] += 1
            sample.setdefault(":".join(addr.split(":")[:2]) + "::/32", addr)

    total = v4 + v6
    print(f"{len(rows):,} log lines, {total:,} requests from elsewhere,"
          f" {ours:,} of our own (127.0.0.1)\n")
    print(f"  IPv4 {v4:>8,}   IPv6 {v6:>8,}   distinct addresses {len(addrs):,}\n")
    print("  what they ask for:", ", ".join(
        f"{p} {n:,}" for p, n in paths.most_common(6)))

    print(f"\nthe {a.top} busiest blocks, named by asking the resolver:\n")
    print(f"  {'requests':>9}  {'block':<20} {'operator':<16} reverse DNS")
    by_op: collections.Counter = collections.Counter()
    unattributed = 0
    for key, n in blocks.most_common(a.top):
        host = reverse(sample[key])
        op = operator(host)
        by_op[op or "(unattributed)"] += n
        if not op:
            unattributed += n
        print(f"  {n:>9,}  {key:<20} {op or '-':<16} {host or '<none>'}")

    print("\nby operator, over the blocks resolved above:\n")
    for op, n in by_op.most_common():
        share = 100.0 * n / max(total, 1)
        print(f"  {n:>9,}  {share:>5.1f}%  {op}")

    # ARITHMETIC OVER WHAT WAS ACTUALLY EXAMINED. A first version of this
    # printed `total - unattributed` and so credited every request OUTSIDE the
    # fourteen resolved blocks as "nameable", which is not a finding about
    # them, it is not having looked. The denominator is the resolved blocks.
    looked_at = sum(n for _, n in blocks.most_common(a.top))
    named = looked_at - unattributed
    print(f"\n  the {a.top} blocks above are {looked_at:,} of {total:,}"
          f" requests ({100.0 * looked_at / max(total, 1):.0f}% of the traffic)")
    print(f"  of those, {named:,} ({100.0 * named / max(looked_at, 1):.0f}%)"
          " belong to an operator the resolver names")
    print(f"  the remaining {total - looked_at:,} requests are spread thinner"
          f" and were not resolved; raise --top to look")
    print("\n  A rule per operator addresses these, which the rotating"
          " residential IPv6\n  measured on 21 September could not be."
          " The lever is the Cloudflare zone;\n  nothing here blocks"
          " anything.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
