#!/bin/bash
# The same three questions, asked of this machine and of the public site.
#
# WHY BOTH COLUMNS. Every instrument in this project takes a --base and every
# one of them defaults to a different answer from the other. Measured
# 2026-09-22:
#
#                          origin   readingtherolls.com
#     owner's complaints    43/45        29/45
#     house rules          0 broken     9 broken
#
# Nothing is broken. The work is done and deployed, and the Cloudflare edge is
# holding a 2026-08-11 build. Fourteen fixes the owner asked for, and nine of
# their own house rules, are invisible to them until the zone is purged.
#
# THE SEVEN-DAY TTL IS NOT THE FAULT. Do not "fix" it. web/caching.py asks for
# s-maxage=604800 deliberately, and web/tests/test_a_crawler_meets_the_edge_
# not_the_laptop.py asserts it stays above an hour, because it was an hour and
# Search Console measured the result: 982,009 URLs discovered, 6,711 indexed,
# 0.68%. A crawler fetches each address about once, so nothing session-scale
# ever hits, and every crawl fetch was a MISS against a 5 GB SQLite file on one
# laptop. Shortening the TTL would trade the owner's deploy latency for the
# site's indexing.
#
# The gap is the PURGE, which the TTL assumes and which this machine cannot do.
#
# So: a green origin is necessary and not sufficient, and reporting one column
# is how "still broken" complaints have been closed wrongly here before. This
# prints the pair, which is the only honest form of the answer.
#
#   bash scripts/what_readers_see.sh
#   bash scripts/what_readers_see.sh --quick    # skip house rules (slower)
set -u
cd "$(dirname "$0")/.." || exit 1
ORIGIN="${ORIGIN:-http://127.0.0.1:8010}"
PUBLIC="${PUBLIC:-https://readingtherolls.com}"
QUICK=""
[ "${1:-}" = "--quick" ] && QUICK=1

score() {            # a script, a base -> its own last line
  PYTHONPATH=. python3 "$1" --base "$2" 2>&1 | tail -1
}

echo "origin  $ORIGIN"
echo "public  $PUBLIC"
echo

echo "== the corpus each is serving =="
PYTHONPATH=. python3 scripts/edge_is_current.py --origin "$ORIGIN" \
    --public "$PUBLIC" 2>&1 | sed -n '3,9p'

echo
echo "== the owner's complaints =="
printf '  origin  %s\n' "$(score scripts/complaints.py "$ORIGIN")"
printf '  public  %s\n' "$(score scripts/complaints.py "$PUBLIC")"

if [ -z "$QUICK" ]; then
  echo
  echo "== the house rules =="
  printf '  origin  %s\n' "$(score scripts/houserules.py "$ORIGIN")"
  printf '  public  %s\n' "$(score scripts/houserules.py "$PUBLIC")"
fi

echo
echo "Where the two columns differ the origin is right and the edge is stale."
echo "Fix it with:  bash scripts/purge_edge.sh"
