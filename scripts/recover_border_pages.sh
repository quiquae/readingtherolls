#!/bin/zsh
# Re-read the pages the scan border killed.
#
# 2,792 cached pages produced zero words because a dark scan border defeated
# Tesseract's layout analysis (see docs/OCR_RERUN_BRIEF.md). etl.aalt
# .ocr_tesseract now retries those with the border cropped and the coordinates
# put back, and treats a wordless cached TSV as no answer rather than as an
# answer, so simply running a volume again picks them up.
#
# Resumable: each volume writes its own jsonl and is skipped if already done.
# Reaped jobs are expected here, so re-running costs only the volumes left.
set -u
cd "$(dirname "$0")/.." || exit 1
V=.venv/bin/python
OUT=data/nightly/recovered
mkdir -p "$OUT"
log() { print -r -- "[$(date '+%Y-%m-%d %H:%M:%S')] $*" }

# The worst-affected volumes that are NOT withdrawn by the Archive.
VOLS=(calendarentries02offigoog calendarofinquis82grea calendarentries00vatigoog
      calendarofinquis02lond calendarentries01offigoog)

for ident in $VOLS; do
  if grep -qx "$ident" data/nightly/barren_volumes.txt 2>/dev/null; then
    log "$ident: on the barren list, skipped"; continue
  fi
  if [[ -s "$OUT/$ident.jsonl" ]]; then
    log "$ident: already recovered ($(wc -l < $OUT/$ident.jsonl | tr -d ' ') entries), skipped"; continue
  fi
  l=$(uptime | sed -E 's/.*averages: ([0-9.]+).*/\1/')
  case "$l" in ([5-9][0-9].*|[1-9][0-9][0-9].*) log "load $l, stopping"; break ;; esac
  # LAYOUT IS NOT ONE THING. An inquisition volume is set differently from a
  # calendar, and passing `calendar` to one returns nothing at all: this
  # script asked for calendar throughout and got zero from
  # calendarofinquis82grea and calendarofinquis02lond, while the nightly job
  # read 489 entries out of the second one with `ipm` the same night.
  case "$ident" in
    (*inquis*|*ipm*) lay=ipm ;;
    (*)              lay=calendar ;;
  esac
  log "$ident: re-reading (layout $lay, load $l)"
  $V -m etl.aalt.ocr_tesseract "$ident" --layout "$lay" --lang eng --jobs 2 \
     --out "$OUT/$ident.jsonl" >> data/nightly/recover.log 2>&1
  if [[ -s "$OUT/$ident.jsonl" ]]; then
    log "  $ident: $(wc -l < $OUT/$ident.jsonl | tr -d ' ') entries"
  else
    log "  $ident: STILL NOTHING, see data/nightly/recover.log"
  fi
done
log "done. proposals in $OUT, nothing swapped into the served corpus."
