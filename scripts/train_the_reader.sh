#!/bin/zsh
# Fine-tune Tesseract's eng model on the corpus's own ground truth.
#
#   scripts/train_the_reader.sh <work-dir> <iterations> <line-dir> [<line-dir>...]
#
# Each line dir holds <stem>.tif and <stem>.gt.txt, from etl.twinlines (the
# reference reading as truth) or etl.twinlines (the other scan as truth).
# Resumable: every stage skips what it already has.
#
# Never name a variable LINES: zsh keeps it as the terminal height, an
# integer, so assigning a path to it dies with "bad math expression".
set -e
# NOT bare python3: PIL lives in the outside-iCloud venv, and the system
# interpreter has none, which surfaced three stages later as "no lstmf".
PY=${ROLLS_PY:-$HOME/.venvs/rolls-outside-icloud/bin/python}
WORKDIR="$1"; ITERS="$2"; shift 2
DIRS=("$@")
TESSDATA=/opt/homebrew/share/tessdata
mkdir -p "$WORKDIR"

echo "== 1. the base model"
[ -f "$WORKDIR/eng.lstm" ] || combine_tessdata -e "$TESSDATA/eng.traineddata" "$WORKDIR/eng.lstm"

echo "== 2. a box file per line"
$PY - "${DIRS[@]}" <<'PY'
import os, sys
from PIL import Image
made = have = 0
for d in sys.argv[1:]:
    for f in sorted(os.listdir(d)):
        if not f.endswith(".gt.txt"):
            continue
        stem = os.path.join(d, f[:-7])
        if os.path.exists(stem + ".box"):
            have += 1; continue
        if not os.path.exists(stem + ".tif"):
            continue
        txt = open(stem + ".gt.txt").read().rstrip("\n")
        w, h = Image.open(stem + ".tif").size
        # EVERY character, the spaces included. Skipping them made each
        # line's truth one run-together token: lstmeval read BWER 100% with
        # BCER 24.8%, which cannot both be true, and training on it would
        # have taught the model to delete spaces.
        with open(stem + ".box", "w") as fh:
            for ch in txt:
                fh.write(f"{ch} 0 0 {w} {h} 0\n")
            fh.write(f"\t 0 0 {w} {h} 0\n")
        made += 1
print(f"   {made:,} written, {have:,} already there")
PY

echo "== 3. an lstmf per line"
# Counts what EXISTS, never what was attempted: the first version swallowed
# 2,934 identical failures with `|| true` and reported them as built.
for d in "${DIRS[@]}"; do
  for tif in "$d"/*.tif(N); do
    stem="${tif:r}"
    [ -f "$stem.lstmf" ] && continue
    [ -f "$stem.box" ] || continue
    tesseract "$tif" "$stem" --psm 7 -l eng lstm.train >/dev/null 2>&1 || true
  done
done
print -l "${DIRS[@]}" | while read d; do print -l "$d"/*.lstmf(N); done > "$WORKDIR/all.txt"
echo "   $(wc -l < "$WORKDIR/all.txt") lstmf files"
[ -s "$WORKDIR/all.txt" ] || { echo "no lstmf was built: stop"; exit 1; }

echo "== 4. train / eval split, by VOLUME so no page is in both"
$PY - "$WORKDIR" <<'PY'
import os, random, sys, re
w = sys.argv[1]
rows = [l.strip() for l in open(os.path.join(w, "all.txt")) if l.strip()]
def vol(p):
    return re.sub(r"_leaf\d+_line\d+$", "", os.path.basename(p).rsplit(".", 1)[0])
vols = sorted({vol(r) for r in rows})
random.seed(20261106); random.shuffle(vols)
held = set(vols[:max(1, len(vols)//6)])
tr = [r for r in rows if vol(r) not in held]
ev = [r for r in rows if vol(r) in held]
for name, part in (("train.txt", tr), ("eval.txt", ev)):
    open(os.path.join(w, name), "w").write("\n".join(part) + "\n")
print(f"   {len(rows):,} lines, {len(vols)} volumes -> train {len(tr):,},"
      f" eval {len(ev):,} ({len(held)} volumes held out)")
PY

echo "== 5. the base model on the held-out lines, before any training"
[ -s "$WORKDIR/before.txt" ] || lstmeval --model "$WORKDIR/eng.lstm" \
  --traineddata "$TESSDATA/eng.traineddata" \
  --eval_listfile "$WORKDIR/eval.txt" 2>&1 | tee "$WORKDIR/before.txt" | tail -3

echo "== 6. fine-tune, $ITERS iterations"
lstmtraining --model_output "$WORKDIR/fine" \
  --continue_from "$WORKDIR/eng.lstm" \
  --traineddata "$TESSDATA/eng.traineddata" \
  --train_listfile "$WORKDIR/train.txt" \
  --eval_listfile "$WORKDIR/eval.txt" \
  --max_iterations "$ITERS" 2>&1 | tee "$WORKDIR/train.log" | tail -4

echo "== 7. the fine-tuned model on the SAME held-out lines"
lstmtraining --stop_training --continue_from "$WORKDIR"/fine_checkpoint \
  --traineddata "$TESSDATA/eng.traineddata" \
  --model_output "$WORKDIR/rolls.traineddata"
lstmeval --model "$WORKDIR/rolls.traineddata" \
  --eval_listfile "$WORKDIR/eval.txt" 2>&1 | tee "$WORKDIR/after.txt" | tail -3
echo "DONE"
