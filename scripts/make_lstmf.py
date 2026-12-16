"""Box + lstmf for every training line, in parallel. Resumable.

    python3 scripts/make_lstmf.py <line-dir> [<line-dir>...] [--jobs N]

One tesseract call a line at about 0.15 s is twelve hours for the 288,310
REF lines serially; eight workers bring it under two. Skips any line that
already has its .lstmf, so a reaped run is resumed by re-running it.
"""
from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed


def stems(dirs):
    for d in dirs:
        for f in sorted(os.listdir(d)):
            if f.endswith(".gt.txt"):
                yield os.path.join(d, f[:-7])


def one(stem: str) -> str:
    if os.path.exists(stem + ".lstmf"):
        return "already there"
    if not os.path.exists(stem + ".tif"):
        return "no image"
    if not os.path.exists(stem + ".box"):
        from PIL import Image
        txt = open(stem + ".gt.txt").read().rstrip("\n")
        with Image.open(stem + ".tif") as im:
            w, h = im.size
        # every character, the spaces included: skipping them made each
        # line's truth one run-together token
        with open(stem + ".box", "w") as fh:
            for ch in txt:
                fh.write(f"{ch} 0 0 {w} {h} 0\n")
            fh.write(f"\t 0 0 {w} {h} 0\n")
    r = subprocess.run(["tesseract", stem + ".tif", stem, "--psm", "7",
                        "-l", "eng", "lstm.train"],
                       capture_output=True, text=True)
    if os.path.exists(stem + ".lstmf"):
        return "built"
    return "tesseract refused it"


def main(argv) -> int:
    jobs = 8
    if "--jobs" in argv:
        i = argv.index("--jobs")
        jobs = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    dirs = [a for a in argv if not a.startswith("-")]
    if not dirs:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    todo = list(stems(dirs))
    print(f"{len(todo):,} lines over {len(dirs)} directories, {jobs} workers",
          flush=True)
    import collections
    why = collections.Counter()
    done = 0
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for fut in as_completed(pool.submit(one, s) for s in todo):
            why[fut.result()] += 1
            done += 1
            if done % 5000 == 0:
                print(f"  {done:,} of {len(todo):,}  {dict(why)}", flush=True)
    for k, n in why.most_common():
        print(f"  {n:8,}  {k}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
