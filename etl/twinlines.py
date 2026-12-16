"""The training set: a printed line, and what the other scan says it says.

WHY THIS EXISTS. 92,327 entries are a second scan of a writ this corpus
already holds, and `etl.twinwords` found 13,545 places where the two scans
disagree on exactly one word and one side's word is almost unknown in the
corpus while the other's is ordinary. 7,796 of those (58%) are a single
character read as another, and the top confusions are the ones an LSTM
trained on modern print always makes on this material: 'u' for 'n' 410
times, 'c' for 'e' 398, 'o' for 'e' 281, 'i' for 'l' 220, 'y' for 'v' 199.
That is not a text to repair word by word. It is a model to retrain.

WHAT TESSERACT NEEDS, AND WHY A WORD IS NOT ENOUGH. `lstmtraining` learns
from LINE images with their transcription, so a correction is only usable if
the WHOLE line it sits on can be transcribed. The rest of the line is the
OCR's own output, which may be wrong too: the first candidate drawn here
read `... in the forest of Ingelwode'to be sold up to 402. by the advica`,
and training on that as truth would teach `advice` and `Ingelwode'to` in one
breath.

So the twin is asked about the whole line, not just the word: a line becomes
a training example only where every other token on it appears in the other
scan's reading of the same writ. Two independent scans agreeing is the same
standard the ledger itself uses, and it is a bound, not a proof -- a
confusion both scans make survives it, and the report says so.

MEASURED on 500 random ledger rows (seed 20261106), of the 10,201 whose
entry carries a leaf: 47% become a training line, 36% have the word on no
nearby leaf, 17% are lines the twin does not confirm. The other 3,344 rows
came in through the djvu text and have no Tesseract boxes at all.

NOTHING HERE TOUCHES THE CORPUS. `entry_text` is never edited and no reading
is deleted (decision 1). This reads the ledger and writes image files.
"""
from __future__ import annotations

import csv
import os
import re
import sys

from etl.aalt.ocr_tesseract import _read_tsv, tsv_path, tsv_to_page
from etl.cli import db_from_argv, without_flag_values
from etl.db import connect
from etl.twinwords import LEDGER, _WORD

# A long entry runs past the leaf it starts on, so the word may be on the
# next one. Looking further than this starts finding other writs' words.
NEARBY = (0, 1, -1, 2)
PAD = 6                   # px around the line box; the glyphs need air
MANIFEST = "lines.csv"


def identifier(url: str | None) -> str | None:
    m = re.search(r"archive\.org/details/([^/?#]+)", url or "")
    return m.group(1) if m else None


def find_line(ident: str, leaf: int, word: str, cache: str):
    """The one line on a nearby leaf holding `word` exactly once.

    None where the word is on no nearby leaf, or on one more than once --
    then the box is ambiguous and a wrong crop is worse than no crop.
    """
    for l in (leaf + d for d in NEARBY):
        tsv = tsv_path(ident, l, cache)
        jpg = os.path.join(cache, f"{ident}_leaf{l}.jpg")
        if not (os.path.exists(tsv) and os.path.exists(jpg)):
            continue
        page = tsv_to_page(_read_tsv(tsv), boxes=True)
        hits = [(li, wi) for li, line in enumerate(page)
                for wi, w in enumerate(line) if w[1] == word]
        if len(hits) == 1:
            li, wi = hits[0]
            return l, jpg, page[li], wi, li
        if len(hits) > 1:
            return None
    return None


def clipped(wrong: str, right: str) -> bool:
    """True where the other scan split one printed word into two tokens.

    FOUND BY LOOKING AT THE CROPS. `ByoK -> By` is a sound ledger row -- one
    scan ran the warrant "By K." together -- but as LINE ground truth it tells
    the trainer that pixels reading "By K." say "By". The signature is that
    the right word is a strict prefix or suffix of the wrong one, so the
    correction only CLIPS characters off an end. 609 of 13,545 rows (4.5%),
    and in the Latin volumes most of them are an abbreviation mark the other
    scan lost (`Tweng' -> Tweng`), which is printed and must not be unlearned.

    The ligature confusions a model actually needs are untouched: `pojiat ->
    ponat`, `couiiti -> comiti`, `prinio -> primo` are none of them a prefix
    or a suffix of their correction.
    """
    return wrong != right and (wrong.startswith(right) or wrong.endswith(right))


def twin_confirms(line, skip: int, twin_text: str) -> list:
    """The tokens on this line the other scan does not also read.

    EVERY token, not only the words: `40l.` read as `402.` is a number, and
    a line carrying it would teach the model that digit.
    """
    seen = set((twin_text or "").split())
    words = set(_WORD.findall(twin_text or ""))
    out = []
    for i, w in enumerate(line):
        if i == skip:
            continue
        t = w[1]
        if t in seen or t in words or t.strip(".,;:()[]") in words:
            continue
        out.append(t)
    return out


def ground_truth(line, at: int, right: str) -> str:
    return " ".join(right if i == at else w[1] for i, w in enumerate(line))


def bounds(line) -> tuple:
    """(left, top, right, bottom) of a line's words."""
    return (min(w[0] for w in line), min(w[3] for w in line),
            max(w[0] + w[5] for w in line), max(w[3] + w[4] for w in line))


def crop(jpg: str, line, out: str, page=None) -> tuple:
    """The line's own box, cropped grey from the page it was read on.

    SEEN ON THE CROPS: a word box is generous with ascenders and descenders
    and PAD adds more, so every sample carried a sliver of the lines either
    side -- noise in all of them. Given the page, the crop stops halfway to
    the nearest line above and below, which is where a reader would cut it.

    The neighbours are found by PIXELS, not by index: tsv_to_page orders
    lines block then paragraph then line, so on a page with a margin note or
    two columns the line before can sit below, and a midpoint taken from it
    inverts the box.
    """
    from PIL import Image
    x0, y0, x1, y1 = bounds(line)
    top, bot = y0 - PAD, y1 + PAD
    mid = (y0 + y1) // 2
    for other in (page or ()):
        if other is line:
            continue
        ox0, oy0, ox1, oy1 = bounds(other)
        if ox1 <= x0 or ox0 >= x1:
            continue                    # a margin note, not this line's work
        omid = (oy0 + oy1) // 2
        if omid == mid:
            continue
        # BY CENTRES, because the boxes OVERLAP: on tight setting line 15 is
        # y495..537 and line 16 y512..543, so "its top is below my bottom"
        # finds no neighbour at all and the crop keeps the whole next line.
        cut = (mid + omid) // 2
        if omid < mid:
            top = max(top, cut)
        else:
            bot = min(bot, cut)
    # No floor at the line's own box: a word box carries its descenders, so
    # on tight setting it overlaps the next line and a "never cut the words"
    # guard put that whole line back in the crop. A clipped descender costs
    # the model far less than a second line of text in every sample.
    bot = max(bot, top + 8)                     # only ever against inversion
    with Image.open(jpg) as im:
        box = (max(0, x0 - PAD), max(0, top),
               min(im.width, x1 + PAD), min(im.height, bot))
        im.convert("L").crop(box).save(out)
    return box[2] - box[0], box[3] - box[1]


#: a row a human refused never trains anything, whatever --status asks for
#: (decision 5: a rejection acts at any status, and is not a proposal).
REFUSED = {"rejected", "withdrawn"}


def rows_at(status: str, ledger: str) -> list:
    """The ledger's rows at `status`; `any` is every row no one refused.

    Read case-blind, so a hand-typed `Confirmed` counts as confirmed: the
    first version matched exactly, and its `any` handed rejected rows to the
    trainer under a warning that called them undecided proposals.
    """
    want = status.strip().lower()
    with open(ledger, newline="") as fh:
        rows = list(csv.DictReader(fh))
    def seen(r):
        return (r.get("status") or "").strip().lower()
    if want == "any":
        return [r for r in rows if seen(r) not in REFUSED]
    return [r for r in rows if seen(r) == want]


#: flags that take a value, so the value is never read as the corpus
FLAGS = ("--cache", "--out", "--status", "--ledger", "--limit")

USAGE = """usage: python3 -m etl.twinlines <corpus.db> [--ledger CSV]
       [--status confirmed|proposed|any] [--cache DIR] [--out DIR] [--limit N]

The corpus database is required and opened read-only; lines are written
under --out (default data/aalt/twinlines.nosync). --status defaults to
confirmed, and no status ever hands over a rejected or withdrawn row.
"""


def corpus_arg(argv: list) -> list:
    """argv without the flags' values. One home: etl.cli."""
    return without_flag_values(argv, FLAGS)


def build(conn, rows: list, cache: str, out: str) -> dict:
    """Write one .tif and one .gt.txt per usable row. Counts every refusal."""
    import collections
    os.makedirs(out, exist_ok=True)
    need = sorted({r["entry_slug"] for r in rows}
                  | {r["twin_slug"] for r in rows if r.get("twin_slug")})
    meta: dict = {}
    for i in range(0, len(need), 900):
        ch = need[i:i + 900]
        for e in conn.execute(
                "SELECT slug, leaf, source_url, entry_text FROM entries"
                f" WHERE slug IN ({','.join('?' * len(ch))})", ch):
            meta[e["slug"]] = dict(e)

    why = collections.Counter()
    made = []
    for r in rows:
        e = meta.get(r["entry_slug"])
        if not e:
            why["the entry is not in this corpus"] += 1
            continue
        if e["leaf"] is None:
            why["no leaf: read from the djvu text, no boxes"] += 1
            continue
        ident = identifier(e["source_url"])
        if not ident:
            why["no Archive identifier on the entry"] += 1
            continue
        if clipped(r["wrong"], r["right"]):
            why["the other scan split the word: the box holds more"] += 1
            continue
        got = find_line(ident, int(e["leaf"]), r["wrong"], cache)
        if not got:
            why["the word is on no nearby leaf, or on one twice"] += 1
            continue
        leaf, jpg, line, at, li = got
        unseen = twin_confirms(line, at,
                               (meta.get(r["twin_slug"]) or {}).get("entry_text"))
        if unseen:
            why["the other scan does not confirm the rest of the line"] += 1
            continue
        stem = f"{ident}_leaf{leaf}_line{li}"
        page = tsv_to_page(_read_tsv(tsv_path(ident, leaf, cache)), boxes=True)
        w, h = crop(jpg, line, os.path.join(out, stem + ".tif"), page)
        text = ground_truth(line, at, r["right"])
        with open(os.path.join(out, stem + ".gt.txt"), "w") as fh:
            fh.write(text + "\n")
        why["A TRAINING LINE"] += 1
        made.append({"stem": stem, "entry_slug": r["entry_slug"],
                     "twin_slug": r["twin_slug"], "wrong": r["wrong"],
                     "right": r["right"], "identifier": ident, "leaf": leaf,
                     "line": li, "width": w, "height": h, "text": text})
    if made:
        with open(os.path.join(out, MANIFEST), "w", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=list(made[0]))
            wr.writeheader()
            wr.writerows(made)
    return {"asked": len(rows), "why": why, "made": len(made)}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    db = db_from_argv(corpus_arg(argv), usage=USAGE + "\n" + __doc__,
                      required=True)
    def flag(name, default):
        return argv[argv.index(name) + 1] if name in argv else default
    cache = flag("--cache", "data/aalt/tess_cache.nosync")
    out = flag("--out", "data/aalt/twinlines.nosync")
    status = flag("--status", "confirmed")
    ledger = flag("--ledger", LEDGER)
    limit = int(flag("--limit", 0))

    rows = rows_at(status, ledger)
    every = len(rows)
    if limit:
        rows = rows[:limit]
    if not rows:
        print(f"no rows at status={status} in {ledger}: nothing to build.",
              file=sys.stderr)
        return 2
    if status != "confirmed":
        print(f"!! status={status}: these are UNDECIDED machine proposals."
              f" A model trained on them is trained on no one's judgement.",
              file=sys.stderr)
    conn = connect(db, readonly=True)       # the Row factory comes with it
    try:
        got = build(conn, rows, cache, out)
    finally:
        conn.close()
    # A --limit is a look, and says so: the first N rows' lines are not the
    # ledger's, and a count printed without its denominator reads as all.
    print(f"{got['asked']:,} rows at status={status}"
          + (f", the first {got['asked']:,} of {every:,} (--limit)"
             if got["asked"] < every else ""))
    for k, n in got["why"].most_common():
        print(f"  {n:7,}  ({n / got['asked'] * 100:4.1f}%)  {k}")
    print(f"\n{got['made']:,} lines in {out}/ (and {MANIFEST})")
    if got["made"]:
        # From eng, not enm: on 120 of these crops (2026-11-06) eng read them
        # at 19.6% character error and enm at 21.1%.
        print("\nTo fine-tune from eng, which reads these crops better than"
              " enm:\n"
              f"  cd {out} && ls *.tif | sed 's/.tif//' > all.txt\n"
              "  # then tesstrain's lstm.train / lstmtraining --continue_from eng.lstm")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
