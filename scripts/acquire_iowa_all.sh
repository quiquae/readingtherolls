#!/bin/bash
# Assemble every Iowa Patent Rolls volume the Wayback Machine still serves.
#
# `etl.aalt.discover --wayback` found 47 preserved volumes in April 2016
# captures of sdrc.lib.uiowa.edu and wrote them to
# data/aalt/wayback_candidates.csv as `status=proposed`. They sat there. The
# corpus holds fifteen of them; thirty-two were never fetched at all. Measured
# afterwards (scripts/acquired_text_quality.py): the characters are the SAME as
# the corpus's, which is expected from the same PDFs. What the fetched files
# have that the corpus lacks is the printed page number, which is in every
# page's filename and which none of those 47,279 entries records.
#
# Volumes the corpus LACKS come first, so a reaped run still leaves the new
# content on disk. Per-page PDFs are cached under data/aalt/wayback_cache/pdf,
# so a re-run resumes rather than re-fetching, and `acquire` skips a volume
# whose text already matches its manifest entry.
#
# Measured 2026-09-22: 354 pages in 74s (4.8 pages/s) at --jobs 3, so all
# 25,832 pages is about 90 minutes. --jobs stays small on purpose: this is
# somebody else's archive doing us a favour.
set -u
cd "$(dirname "$0")/.." || exit 1
LOG="data/aalt/acquire_iowa.log"
JOBS="${JOBS:-3}"
say() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG"; }

ORDER=$(python3 - <<'PY'
import csv, sqlite3
rows = list(csv.DictReader(open("data/aalt/wayback_candidates.csv")))
db = sqlite3.connect("file:data/rolls_public_demo.db?mode=ro", uri=True)
have = {v.split("ia_iowa_")[-1] for (v,) in
        db.execute("SELECT volume_code FROM volumes WHERE volume_code LIKE '%iowa_%'")}
# new content first, then the re-reads; within each, the book's own order
key = lambda r: (r["volume"] in have, r["reign"], r["year_first"] or "0", r["volume"])
print(" ".join(r["volume"] for r in sorted(rows, key=key)))
PY
)
say "starting: $(echo $ORDER | wc -w) volumes, jobs=$JOBS"
FAILED=""
for vol in $ORDER; do
  for attempt in 1 2 3; do
    if python3 -m etl.aalt.acquire --wayback --volume "$vol" --jobs "$JOBS" >>"$LOG" 2>&1; then
      break
    fi
    say "  $vol attempt $attempt failed"
    [ "$attempt" = 3 ] && FAILED="$FAILED $vol"
    sleep 20
  done
  n=$(ls data/aalt/texts/calendar_of_patent_rolls/iowa_*.txt 2>/dev/null | wc -l | tr -d ' ')
  say "  $vol done ($n/47 volumes on disk, load $(uptime | sed 's/.*averages: //' | cut -d' ' -f1))"
done
say "finished.${FAILED:+ FAILED:$FAILED}"
