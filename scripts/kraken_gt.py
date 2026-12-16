#!/usr/bin/env python3
"""Ground truth builder for a MUFI-aware kraken model on the Record Commission volumes.

Why: three OCR engines stall at 67% on `rotulichartarumi00grea` and recover ZERO
medieval abbreviation characters (docs/OCR_RERUN_BRIEF.md, final section). The
glyphs are simply absent from their alphabets, so the only lever left is a
fine-tune on ground truth written in MUFI characters.

Pipeline, one page at a time:

    segment   kraken's baseline segmenter (blla) over a cached page jpg ->
              data/aalt/gt/pages/<id>_leafN.json, lines ordered header /
              left column / right column, text empty.
    strips    stacks the extracted line images of lines i..i+n into one png
              under data/aalt/gt/strips/ so a human (or a vision model) reads
              exactly those n lines, in that order.
    settext   attaches n transcribed lines, by index, back into the page json.
    pairs     materialises kraken `path`-format training data:
              data/aalt/gt/lines/<page>_<idx>.png + .gt.txt
    status    per-page line/transcribed counts and the MUFI character census.

Only the page jsons are committed. The line images are regenerable from them
plus the cached page scans, exactly as the rest of data/aalt/tess_cache is
(see .gitignore).

TRANSCRIPTION CONVENTIONS (keep these stable: every deviation is a new CTC class)

  * Transcribe the glyph as PRINTED. `omĩbȥ` stays `omĩbȥ`; never expand to
    `omnibus`. Expansion is a separate, later step.
  * Nasal/suspension bar over a letter -> COMBINING TILDE U+0303, NFC.
    So ã ẽ ĩ õ ũ ñ are precomposed; consonants keep the combining mark (t̃, r̃).
    The type cuts this mark as a straight bar and as a wave interchangeably;
    one mark, one encoding.
  * Superscript (raised) letters -> MUFI combining letters above:
    U+0363 a, 0364 e, 0365 i, 0366 o, 0367 u, 0368 c, 0369 d, 036A h, 036B m,
    036C r, 036D t, 036E v, 036F x, U+1DE4 s, U+1DD3? no -- for p, b, l, n, g
    use the combining forms U+1DE1 n? see MUFI: only the codepoints listed in
    SUPERSCRIPT below are used here.
  * Tironian et -> U+204A (⁊). It is the most frequent sign on the page.
  * p with a bar through the descender -> U+A751 (ꝑ, per/par);
    p with a looped flourish -> U+A753 (ꝓ, pro).
  * q with a bar through the descender -> U+A757 (ꝗ); q with a tail -> U+A759 (ꝙ).
  * 9-shaped sign: word-initial -> U+A76F (ꝯ, con-); raised at word end ->
    U+A770 (ꝰ, -us).
  * 3/z-shaped sign with a descending hook (the -bus/-orum sort) -> U+0225 (ȥ),
    following docs/OCR_RERUN_BRIEF.md which fixes the volume's convention.
  * Letters struck through with a bar: ħ U+0127, đ U+0111, Đ U+0110, ꝉ U+A749,
    ł U+0142, ẟ/ꝺ as printed.
  * Long s prints as `ſ` only where the type really cuts it; this volume uses
    round s in the body, so `s` unless clearly long.
  * Line breaks are the printed line breaks. Hyphens at a line end are kept as
    printed (`-`). Never join or split lines: one printed line, one GT line.
  * Anything illegible -> the whole line is dropped rather than guessed; write
    the line as `SKIP` and it is excluded from training.

Usage:
    python3 scripts/kraken_gt.py segment 100 120 ...        # or --leaves 54-268:6
    python3 scripts/kraken_gt.py strips 100 --size 12
    python3 scripts/kraken_gt.py settext 100 0 < text.txt
    python3 scripts/kraken_gt.py pairs
    python3 scripts/kraken_gt.py status
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data", "aalt", "tess_cache")
GT = os.path.join(ROOT, "data", "aalt", "gt")
PAGES = os.path.join(GT, "pages")
STRIPS = os.path.join(GT, "strips")
LINES = os.path.join(GT, "lines")
IDENT = "rotulichartarumi00grea"

SKIP = "SKIP"

# Characters that no ordinary OCR alphabet carries: the whole point of the exercise.
SUPERSCRIPT = "ͣͤͥͦͧͨͩͪͫͬͭͮͯᷤ"
MUFI_CHARS = set(
    "ȥ"          # ȥ  -bus / -orum
    "ȝ"          # ȝ  yogh (rare here)
    "ħĦ"    # ħ Ħ
    "đĐ"    # đ Đ
    "ꝑꝐ"    # ꝑ Ꝑ per/par
    "ꝓꝒ"    # ꝓ Ꝓ pro
    "ꝗꝖ"    # ꝗ Ꝗ
    "ꝙꝘ"    # ꝙ Ꝙ
    "ꝯꝮ"    # ꝯ Ꝯ con
    "ꝰ"          # ꝰ  -us
    "ꝉꝈ"    # ꝉ Ꝉ vel
    "ꝫ"          # ꝫ  et/-us (MUFI's own -bus sign, if the type shows it)
    "⁊"          # ⁊  Tironian et
    "ſ"          # ſ  long s
    "łŁ"    # ł Ł
    "̃"          # combining tilde (also inside precomposed ã ẽ ĩ õ ũ ñ)
    "̄"          # combining macron
    + SUPERSCRIPT
)


def page_path(leaf: int) -> str:
    return os.path.join(PAGES, f"{IDENT}_leaf{leaf}.json")


def image_path(leaf: int) -> str:
    return os.path.join(CACHE, f"{IDENT}_leaf{leaf}.jpg")


def load_page(leaf: int) -> dict:
    with open(page_path(leaf), encoding="utf-8") as fh:
        return json.load(fh)


def save_page(leaf: int, doc: dict) -> None:
    os.makedirs(PAGES, exist_ok=True)
    tmp = page_path(leaf) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, page_path(leaf))


def parse_leaves(args: list[str]) -> list[int]:
    """`100 120` or `54-268:6` (start-end:step)."""
    out: list[int] = []
    for a in args:
        if "-" in a:
            rng, _, step = a.partition(":")
            lo, _, hi = rng.partition("-")
            out.extend(range(int(lo), int(hi) + 1, int(step or 1)))
        else:
            out.append(int(a))
    return sorted(set(out))


# ---------------------------------------------------------------- segmentation

def order_lines(lines: list[dict], width: int) -> list[dict]:
    """Header lines first, then the left column top-to-bottom, then the right.

    A two-column Record Commission page: the gutter sits near the middle, and
    the running head spans it. kraken's own reading order interleaves them.
    """
    def bbox(line):
        pts = line["boundary"] or line["baseline"]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    mid = width / 2
    buckets: list[tuple[int, int, int, dict]] = []
    for ln in lines:
        x0, y0, x1, y1 = bbox(ln)
        spans = (x1 - x0) > 0.55 * width
        if spans:
            col = 0                      # running head / footer / full-width rule
        else:
            col = 1 if (x0 + x1) / 2 < mid else 2
        buckets.append((col, y0, x0, ln))
    buckets.sort(key=lambda t: (t[0], t[1], t[2]))
    out = []
    for i, (col, y0, x0, ln) in enumerate(buckets):
        ln = dict(ln)
        ln["idx"] = i
        ln["col"] = col
        out.append(ln)
    return out


def cmd_segment(leaves: list[int], force: bool = False) -> None:
    from PIL import Image
    from kraken import blla

    todo = [l for l in leaves if force or not os.path.exists(page_path(l))]
    if not todo:
        print("segment: nothing to do")
        return
    print(f"segment: {len(todo)} page(s)", flush=True)
    for leaf in todo:
        img = image_path(leaf)
        if not os.path.exists(img):
            print(f"  leaf{leaf}: no cached image, skipped")
            continue
        im = Image.open(img)
        seg = blla.segment(im, device="cpu")
        lines = [
            {
                "baseline": [[int(x), int(y)] for x, y in ln.baseline],
                "boundary": [[int(x), int(y)] for x, y in ln.boundary],
                "text": None,
            }
            for ln in seg.lines
        ]
        doc = {
            "identifier": IDENT,
            "leaf": leaf,
            "image": os.path.relpath(img, ROOT),
            "width": im.width,
            "height": im.height,
            "segmenter": "kraken blla (default)",
            "lines": order_lines(lines, im.width),
        }
        save_page(leaf, doc)
        print(f"  leaf{leaf}: {len(lines)} lines", flush=True)


# ------------------------------------------------------------------ extraction

def _segmentation_for(doc: dict, lines: list[dict]):
    from kraken.containers import BaselineLine, Segmentation

    return Segmentation(
        type="baselines",
        imagename=os.path.join(ROOT, doc["image"]),
        text_direction="horizontal-lr",
        script_detection=False,
        lines=[
            BaselineLine(
                id=f"l{ln['idx']}",
                baseline=[tuple(p) for p in ln["baseline"]],
                boundary=[tuple(p) for p in ln["boundary"]],
                text=ln.get("text"),
            )
            for ln in lines
        ],
    )


def extract(doc: dict, lines: list[dict]):
    """Yield (line_dict, PIL image) exactly as the recogniser would see them."""
    from PIL import Image
    from kraken.lib.segmentation import extract_polygons

    im = Image.open(os.path.join(ROOT, doc["image"]))
    seg = _segmentation_for(doc, lines)
    for (sub, rec), ln in zip(extract_polygons(im, seg), lines):
        yield ln, sub


def cmd_strips(leaf: int, size: int, scale: float, only: str | None) -> None:
    from PIL import Image, ImageDraw

    os.makedirs(STRIPS, exist_ok=True)
    doc = load_page(leaf)
    lines = doc["lines"]
    if only:
        lo, _, hi = only.partition("-")
        lines = [l for l in lines if int(lo) <= l["idx"] <= int(hi or lo)]
    groups = [lines[i:i + size] for i in range(0, len(lines), size)]
    made = []
    for g in groups:
        imgs = [im for _, im in extract(doc, g)]
        w = max(i.width for i in imgs)
        gap = 10
        h = sum(i.height for i in imgs) + gap * (len(imgs) - 1)
        canvas = Image.new("L", (w + 4, h), 255)
        y = 0
        for i, sub in enumerate(imgs):
            canvas.paste(sub.convert("L"), (2, y))
            y += sub.height
            if i < len(imgs) - 1:
                ImageDraw.Draw(canvas).line([(0, y + gap // 2), (w + 4, y + gap // 2)], fill=170, width=1)
                y += gap
        if scale != 1:
            canvas = canvas.resize((int(canvas.width * scale), int(canvas.height * scale)), Image.LANCZOS)
        out = os.path.join(STRIPS, f"leaf{leaf}_{g[0]['idx']:03d}-{g[-1]['idx']:03d}.png")
        canvas.save(out)
        made.append((out, len(g), g[0]["idx"], g[-1]["idx"]))
    for out, n, a, b in made:
        print(f"{out}\t{n} lines\tidx {a}-{b}")


def cmd_settext(leaf: int, start: int, stream) -> None:
    doc = load_page(leaf)
    text = [unicodedata.normalize("NFC", l.rstrip("\n")) for l in stream if l.strip() != ""]
    idx = {l["idx"]: l for l in doc["lines"]}
    for i, t in enumerate(text):
        n = start + i
        if n not in idx:
            sys.exit(f"settext: leaf {leaf} has no line index {n}")
        idx[n]["text"] = t
    save_page(leaf, doc)
    done = sum(1 for l in doc["lines"] if l.get("text"))
    print(f"leaf{leaf}: set {len(text)} lines at {start}..{start + len(text) - 1}; "
          f"{done}/{len(doc['lines'])} transcribed")


# -------------------------------------------------------------------- training

def cmd_pairs(leaves: list[int] | None, split_file: str | None) -> None:
    """Materialise kraken `path`-format pairs. Skips SKIP lines and empty text."""
    os.makedirs(LINES, exist_ok=True)
    held = set()
    if split_file and os.path.exists(split_file):
        held = {int(x) for x in open(split_file).read().split()}
    files = sorted(os.listdir(PAGES)) if os.path.isdir(PAGES) else []
    total = 0
    per_split: dict[str, list[str]] = {"train": [], "test": []}
    for fn in files:
        if not fn.endswith(".json"):
            continue
        leaf = int(fn.rsplit("leaf", 1)[1].split(".")[0])
        if leaves and leaf not in leaves:
            continue
        doc = load_page(leaf)
        want = [l for l in doc["lines"] if l.get("text") and l["text"] != SKIP]
        if not want:
            continue
        for ln, sub in extract(doc, want):
            stem = os.path.join(LINES, f"leaf{leaf}_{ln['idx']:03d}")
            sub.convert("L").save(stem + ".png")
            with open(stem + ".gt.txt", "w", encoding="utf-8") as fh:
                fh.write(ln["text"] + "\n")
            per_split["test" if leaf in held else "train"].append(stem + ".png")
            total += 1
        print(f"  leaf{leaf}: {len(want)} pairs", flush=True)
    for name, paths in per_split.items():
        if paths:
            with open(os.path.join(GT, f"{name}.lst"), "w") as fh:
                fh.write("\n".join(paths) + "\n")
    print(f"pairs: {total} lines -> {LINES}")
    print(f"  train {len(per_split['train'])}, held-out {len(per_split['test'])}")


def cmd_status() -> None:
    import collections
    if not os.path.isdir(PAGES):
        print("no ground truth yet")
        return
    chars: collections.Counter = collections.Counter()
    tot_lines = tot_done = 0
    rows = []
    for fn in sorted(os.listdir(PAGES)):
        if not fn.endswith(".json"):
            continue
        leaf = int(fn.rsplit("leaf", 1)[1].split(".")[0])
        doc = load_page(leaf)
        done = [l for l in doc["lines"] if l.get("text") and l["text"] != SKIP]
        for l in done:
            chars.update(l["text"])
        rows.append((leaf, len(doc["lines"]), len(done)))
        tot_lines += len(doc["lines"])
        tot_done += len(done)
    for leaf, n, d in rows:
        bar = "#" * int(20 * d / max(1, n))
        print(f"  leaf{leaf:<4} {d:>4}/{n:<4} {bar}")
    print(f"total {tot_done}/{tot_lines} lines transcribed on {len(rows)} pages")
    mufi = {c: n for c, n in chars.items() if c in MUFI_CHARS}
    print(f"characters: {sum(chars.values())} total, {len(chars)} distinct, "
          f"{sum(mufi.values())} MUFI ({len(mufi)} distinct)")
    for c, n in sorted(mufi.items(), key=lambda t: -t[1]):
        print(f"    {c!r} U+{ord(c):04X} {unicodedata.name(c, '?'):40s} {n}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("segment"); s.add_argument("leaves", nargs="+"); s.add_argument("--force", action="store_true")
    s = sub.add_parser("strips"); s.add_argument("leaf", type=int)
    s.add_argument("--size", type=int, default=12); s.add_argument("--scale", type=float, default=2.0)
    s.add_argument("--only", default=None)
    s = sub.add_parser("settext"); s.add_argument("leaf", type=int); s.add_argument("start", type=int)
    s = sub.add_parser("pairs"); s.add_argument("leaves", nargs="*")
    s.add_argument("--held-out", default=os.path.join(GT, "held_out.txt"))
    sub.add_parser("status")

    a = ap.parse_args()
    if a.cmd == "segment":
        cmd_segment(parse_leaves(a.leaves), a.force)
    elif a.cmd == "strips":
        cmd_strips(a.leaf, a.size, a.scale, a.only)
    elif a.cmd == "settext":
        cmd_settext(a.leaf, a.start, sys.stdin)
    elif a.cmd == "pairs":
        cmd_pairs(parse_leaves(a.leaves) if a.leaves else None, a.held_out)
    elif a.cmd == "status":
        cmd_status()


if __name__ == "__main__":
    main()
