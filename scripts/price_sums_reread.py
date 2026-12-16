#!/usr/bin/env python3
"""Read a price's sum again on its scan, and list the sums a reader must look at.

On 18 November the 15 dearest ward sales were read on their scans and 4 were wrong. On 20 November every sum in a
scan entry with a typed twin in the REF text was measured against it (validation only, docs/ARCHITECTURE.md
§0.6): Google's scans misread 299 of 5,668 sums (5.3%), other libraries' 226 of 8,924 (2.5%), and the faults were a
fraction read as a figure (253; "54 marks" for 5½, ten times the sum) and a 3 read as 8 (160, never an 8 as 3).
docs/review/2026-11-20-the-money-read-again.md has the rest.

No Tesseract model mends them alone. For each sum a price page draws (every counted ward sale, the fee series' tails
and each inventory kind's tails) this finds the sum's words on the cached Tesseract page, crops its line, reads it
again with tessdata_best's `eng` and with `rolls` (the 8 November fine-tune on REF lines), --psm 13, and takes the
book's other scan where the corpus pairs one (entry_rereadings). A disagreement is classed by `shape`, which says
how often each class was the stored sum's fault when read on the crop. Agreement is no witness to an 8: the bold
face's flat-topped 3 fools every model, and 26 of 152 agreeing 8s were 3s. So every sum holding an 8 is listed too.

It changes nothing. A reader settles each listed sum on its crop in data/aalt/price_sums_seen.csv, which the price
readers apply (`ward_marriage_prices.as_printed`).

usage: python3 scripts/price_sums_reread.py <served db> --cache DIR [--tessdata DIR] [--jobs N] [--out CSV]
                                            [--crops DIR] [--sheets DIR] [--limit N]
"""
from __future__ import annotations

import argparse
import csv
import difflib
import os
import re
import subprocess
import sys
from multiprocessing import Pool

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from etl.aalt.ocr_tesseract import _read_tsv, tsv_path, tsv_to_page  # noqa: E402
from etl.db import connect  # noqa: E402
import prices_everything as pe  # noqa: E402
import ward_marriage_prices as wmp  # noqa: E402

OUT = os.path.join(ROOT, "data", "prices.nosync", "sums_read_again.csv")
WARD = os.path.join(ROOT, "data", "aalt", "ward_marriage_prices.csv")
FEES = os.path.join(ROOT, "data", "aalt", "confirmation_prices.csv")
EVERYTHING = os.path.join(ROOT, "data", "prices.nosync", "everything.csv")
TOP, BOTTOM = 25, 10          # each inventory kind's dearest and cheapest sums
FEE_TOP, FEE_BOTTOM = 40, 15
MOVES = 1.25                  # a witness worth a quarter more or less than the stored sum is listed
FRACTIONS = {"½": "h", "}": "h", "{": "h", "¼": "q", "¾": "t"}
VALUE = {"h": 0.5, "q": 0.25, "t": 0.75}


def digits(token: str) -> str:
    """The figures of one word, a fraction mark directly after a figure kept as a letter (½ h, ¼ q, ¾ t): '5½' and
    a re-reading's '5}' both '5h', so a ½ read as 4 differs from it."""
    out = []
    for i, c in enumerate(token):
        if c in "0123456789":
            out.append(c)
        elif c in FRACTIONS and i and token[i - 1] in "0123456789":
            out.append(FRACTIONS[c])
    return "".join(out)


def value(d: str) -> float | None:
    whole = "".join(c for c in d if c.isdigit())
    if not whole:
        return None
    return int(whole) + sum(VALUE.get(c, 0) for c in d if not c.isdigit())


def moves(stored: str, other: str) -> bool:
    """Is one reading worth a quarter more or less than the other?"""
    a, b = value(stored), value(other)
    if a is None or b is None or a == b:
        return False
    lo, hi = min(a, b), max(a, b)
    return lo == 0 or hi / lo >= MOVES


def sum_words(slug: str, text: str, pence: int) -> list:
    """The numeric words of the sum worth `pence` in an entry, as (index, word) in the entry's own words, the sum
    found as the price readers find it (as printed, its pound marks mended, the scan's half mark read as such)."""
    words = " ".join((text or "").split()).split(" ")
    t = wmp.ocr_money(wmp.as_printed(slug, " ".join(words)))
    if len(t.split(" ")) != len(words):
        return []
    m = next((m for m in wmp.SUM.finditer(t) if pe.half_mark(m, wmp.pence(m.group(0)) or 0) == pence), None)
    if m is None:
        return []
    first = t[:m.start()].count(" ")
    last = t[:m.end()].count(" ")
    return [(i, words[i]) for i in range(first, last + 1) if re.search(r"\d", words[i])]


def best_occurrence(seq: list, is_word, prev: str, nxt: str, same=None, need: int = 1):
    """The index in `seq` of the occurrence (`is_word` true of it) sharing most neighbouring words with the entry's
    `prev` and `nxt`; None where the most shared is under `need`, or two share as many. A None in `seq` is a break
    no neighbour crosses (between pages); `same` compares a neighbour, exactly unless given.

    A lone occurrence is held to the same test: on 20 November a sum's only "8" on the next leaf was a date's
    ("dated 8 September"), and the sum's figure was judged on it."""
    same = same or (lambda a, b: a == b)

    def shares(n):
        return ((bool(prev) and n > 0 and seq[n - 1] is not None and same(seq[n - 1], prev))
                + (bool(nxt) and n + 1 < len(seq) and seq[n + 1] is not None and same(seq[n + 1], nxt)))

    shared = {n: shares(n) for n, s in enumerate(seq) if s is not None and is_word(s)}
    best = max(shared.values(), default=0)
    top = [n for n, s in shared.items() if s == best]
    return top[0] if best >= need and len(top) == 1 else None


def locate(cache: str, ident: str, leaf: int, words: list, i: int):
    """The word's line on its cached page (its leaf or the next): (leaf, line, k) with k its place in the line, the
    occurrence sharing most neighbouring words with the entry (`best_occurrence`)."""
    w, prev = words[i], words[i - 1] if i else ""
    nxt = words[i + 1] if i + 1 < len(words) else ""
    for lf in (leaf, leaf + 1):
        p = tsv_path(ident, lf, cache)
        if not os.path.exists(p):
            continue
        lines = tsv_to_page(_read_tsv(p), boxes=True)
        flat = [(li, k) for li, line in enumerate(lines) for k in range(len(line))]
        n = best_occurrence([lines[li][k][1] for li, k in flat], lambda s: s == w, prev, nxt)
        if n is not None:
            li, k = flat[n]
            return lf, lines[li], k
    return None


def shape(stored: str, other: str, word: str) -> str:
    """What a reading that disagrees says of the stored sum. Each was settled on 20 November by reading the crop:
      3 for 8      it reads 3 where the stored sum has 8: the stored flat-topped 3 misread (23 of 23 stored wrong)
      fraction     it reads a fraction where the stored sum has a figure (6 of 6 stored wrong)
      stored unit  the stored sum has one figure more where the word holds its unit mark (2 of 4)
      8 for 3      it reads 8 where the stored sum has 3: its own fault with the flat 3 (0 of 4)
      unit         it reads one figure more where the word ends in a unit mark: a pound's l read as 1 (0 of 20)
      other        (26 of 67)"""
    if any(c in "hqt" for c in other) and not any(c in "hqt" for c in stored):
        return "fraction"
    if len(other) == len(stored):
        pairs = [(a, b) for a, b in zip(stored, other) if a != b]
        if pairs and all(p == ("8", "3") for p in pairs):
            return "3 for 8"
        if pairs and all(p == ("3", "8") for p in pairs):
            return "8 for 3"
    tail = re.sub(r"^[\d,]*", "", word)
    if len(other) == len(stored) + 1 and other.startswith(stored) and tail[:1] not in ("", ",", ";", ":"):
        return "unit"
    if len(stored) == len(other) + 1 and stored.startswith(other) and re.search(r"\d[./\]]", word):
        return "stored unit"
    return "other"


def lead(row: dict) -> str:
    """The reading a disagreement is judged by: one two witnesses give, else the twin's, best's, rolls's."""
    ws = {k: row.get(k, "") for k in ("twin", "best", "rolls")}
    ws = {k: v for k, v in ws.items() if v and v != row["stored"]}
    two = [v for v in ws.values() if list(ws.values()).count(v) >= 2]
    return two[0] if two else next(iter(ws.values()), "")


def tesseract(path: str, lang: str, tessdata: str) -> str:
    cmd = ["tesseract", path, "stdout", "--psm", "13", "-l", lang]
    if tessdata:
        cmd += ["--tessdata-dir", tessdata]
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()


def word_in(output: str, line_words: list, k: int) -> str:
    """The word of a re-read line that stands for the k-th word of the cached line, or ''."""
    out = output.split()
    sm = difflib.SequenceMatcher(a=[w.lower() for w in line_words], b=[w.lower() for w in out], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if i1 <= k < i2 and (tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1)):
            return out[j1 + (k - i1)]
    return out[k] if len(out) == len(line_words) else ""


def twin_digits(conn, slug: str, words: list, i: int) -> str:
    """The same word in the book's other scan, where the corpus pairs one: its figures, or ''."""
    e = conn.execute("SELECT id FROM entries WHERE slug = ?", (slug,)).fetchone()
    if not e:
        return ""
    o = conn.execute("SELECT CASE WHEN entry_id = ? THEN other_id ELSE entry_id END FROM entry_rereadings"
                     " WHERE entry_id = ? OR other_id = ?", (e[0], e[0], e[0])).fetchone()
    other = o and conn.execute("SELECT entry_text FROM entries WHERE id = ?", (o[0],)).fetchone()
    if not other or not other[0]:
        return ""
    theirs = " ".join(other[0].split()).split(" ")
    sm = difflib.SequenceMatcher(a=[w.lower() for w in words], b=[w.lower() for w in theirs], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if i1 <= i < i2 and (tag == "equal" or (tag == "replace" and i2 - i1 == 1 and j2 - j1 == 1)):
            return digits(wmp.ocr_money(" ".join(theirs[j1 + i - i1:j1 + i - i1 + 3])).split(" ")[0])
    return ""


def targets(rows_ward, rows_fees, rows_inv) -> list:
    """(slug, pence, series) for every counted ward sum, the fee series' tails and each inventory kind's tails."""
    out = []
    for r in rows_ward:
        if r["counted"] == "1" and r["marks"]:
            out.append((r["slug"], round(float(r["marks"]) * 160), "ward"))
    fees = sorted((r for r in rows_fees if r["counted"] == "1" and r["marks"]), key=lambda r: float(r["marks"]))
    for r in fees[:FEE_BOTTOM] + fees[-FEE_TOP:]:
        out.append((r["slug"], round(float(r["marks"]) * 160), "fee"))
    by_kind = {}
    for r in rows_inv:
        if r["role"] in pe.PRICED_ROLES and r["pence"] and not r["copy_of"]:
            by_kind.setdefault(r["kind"], []).append(r)
    for kind, rs in sorted(by_kind.items()):
        rs.sort(key=lambda r: int(r["pence"]))
        for r in rs[:BOTTOM] + rs[-TOP:]:
            out.append((r["slug"], int(r["pence"]), kind))
    seen, uniq = set(), []
    for t in out:
        if (t[0], t[1]) not in seen:
            seen.add((t[0], t[1]))
            uniq.append(t)
    return uniq


ARGS = None


def _init(args):
    """A spawned worker re-imports this module, so it is handed the arguments rather than inheriting them."""
    global ARGS
    ARGS = args


def read_one(target):
    slug, pence, series = target
    conn = connect(ARGS.db, readonly=True)
    e = conn.execute("SELECT e.entry_text, e.leaf, v.volume_code FROM entries e JOIN volumes v ON v.id = e.volume_id"
                     " WHERE e.slug = ?", (slug,)).fetchone()
    if not e or e[1] is None or "/ia_" not in e[2]:
        return [dict(slug=slug, pence=pence, series=series, verdict="no cached page")]
    text, leaf, ident = e[0], int(e[1]), e[2].split("/ia_", 1)[1]
    words = " ".join((text or "").split()).split(" ")
    seen = {w for read, _ in wmp.seen_sums().get(slug, ()) for w in read.split()}
    out = []
    for i, w in sum_words(slug, text, pence):
        row = dict(slug=slug, pence=pence, series=series, word=w, context=" ".join(words[max(0, i - 4):i + 4]),
                   stored=digits(wmp.ocr_money(" ".join(words[i:i + 3])).split(" ")[0]))
        if w in seen:
            out.append({**row, "verdict": "read in the ledger"})
            continue
        if w == "4" and re.match(r"mark\b(?!s)", " ".join(words[i + 1:i + 2])):
            out.append({**row, "verdict": "the half mark"})       # the readers read "4 mark" as ½ mark
            continue
        found = locate(ARGS.cache, ident, leaf, words, i)
        if not found:
            out.append({**row, "verdict": "not found on its page"})
            continue
        lf, line, k = found
        im = Image.open(os.path.join(ARGS.cache, f"{ident}_leaf{lf}.jpg")).convert("L")
        h = sorted(wd[4] for wd in line)[len(line) // 2]
        x0, y0 = min(wd[0] for wd in line), min(wd[3] for wd in line)
        x1, y1 = max(wd[0] + wd[5] for wd in line), max(wd[3] + wd[4] for wd in line)
        crop = os.path.join(ARGS.crops, f"{slug}_{lf}_{line[k][0]}_{line[k][3]}.png")
        im.crop((max(0, x0 - h), max(0, y0 - h // 3), min(im.width, x1 + h), min(im.height, y1 + h // 3))).save(crop)
        bx, bw = line[k][0], line[k][5]
        im.crop((max(0, bx - 9 * h), max(0, y0 - h // 2), min(im.width, bx + bw + 9 * h),
                 min(im.height, y1 + h // 2))).save(crop.replace(".png", ".win.png"))
        im.crop((max(0, bx - 3 * h), max(0, y0 - h // 2), min(im.width, bx + bw + 4 * h),
                 min(im.height, y1 + h // 2))).save(crop.replace(".png", ".zoom.png"))
        after = " ".join(words[i + 1:i + 3])
        for name, lang in (("best", "eng"), ("rolls", "rolls")):
            tok = word_in(tesseract(crop, lang, ARGS.tessdata), [wd[1] for wd in line], k)
            row[name] = digits(wmp.ocr_money(f"{tok} {after}".strip()).split(" ")[0]) if tok else ""
        row["twin"] = twin_digits(conn, slug, words, i)
        row.update(leaf=lf, crop=crop, box=f"{line[k][0]},{line[k][3]},{line[k][5]},{line[k][4]}")
        if any(moves(row["stored"], row[w]) for w in ("best", "rolls", "twin")):
            row["lead"] = lead(row)
            row["verdict"] = "disagree: " + shape(row["stored"], row["lead"], w)
        else:
            # Agreement is no witness to an 8: on 20 November 26 of 152 agreeing 8s were the flat-topped 3.
            row["verdict"] = "agree, holds an 8" if "8" in row["stored"] else "agree"
        out.append(row)
    return out or [dict(slug=slug, pence=pence, series=series, verdict="sum not found in the text")]


TO_READ = ("disagree: 3 for 8", "disagree: fraction", "disagree: stored unit", "disagree: other", "agree, holds an 8")


def sheet(rows: list, path: str, h: int = 150):
    """A sheet for a reader: each listed sum zoomed on its word, numbered, its readings written above. At this size
    the flat-topped 3's straight top tells it from the 8's round one; at a third of it, a reader misread 3 of 26."""
    tiles = []
    for n, r in enumerate(rows, 1):
        im = Image.open(r["crop"].replace(".png", ".zoom.png")).convert("L")
        tiles.append((im.resize((max(1, im.width * h // im.height), h), Image.LANCZOS),
                      f"{n}. stored {r['stored']}   best {r.get('best') or '-'}   rolls {r.get('rolls') or '-'}   "
                      f"twin {r.get('twin') or '-'}   ({r['word']})"))
    width = max(t.width for t, _ in tiles)
    out = Image.new("L", (width, (h + 16) * len(tiles)), 255)
    d = ImageDraw.Draw(out)
    for n, (t, label) in enumerate(tiles):
        d.text((4, n * (h + 16) + 1), label, fill=0)
        out.paste(t, (0, n * (h + 16) + 14))
    out.save(path)


def main(argv=None) -> int:
    global ARGS
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("db")
    ap.add_argument("--cache", required=True)
    ap.add_argument("--tessdata", default=os.path.expanduser("~/.local/share/tessdata_best"))
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--crops", default=os.path.join(ROOT, "data", "prices.nosync", "sum_crops"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sheets", help="write the sums to read on their crops as numbered sheets of six here")
    ARGS = ap.parse_args(argv)
    os.makedirs(ARGS.crops, exist_ok=True)
    ts = targets(list(csv.DictReader(open(WARD, encoding="utf-8"))), list(csv.DictReader(open(FEES, encoding="utf-8"))),
                 list(csv.DictReader(open(EVERYTHING, encoding="utf-8"))))
    if ARGS.limit:
        ts = ts[:ARGS.limit]
    print(f"{len(ts):,} sums to read again", flush=True)
    rows = []
    with Pool(ARGS.jobs, initializer=_init, initargs=(ARGS,)) as pool:
        for n, rs in enumerate(pool.imap_unordered(read_one, ts, chunksize=4)):
            rows.extend(rs)
            if n % 200 == 0:
                print(n, "read", flush=True)
    cols = ["slug", "pence", "series", "word", "context", "stored", "best", "rolls", "twin", "lead", "verdict", "leaf",
            "crop", "box"]
    order = {v: n for n, v in enumerate(TO_READ)}
    rows.sort(key=lambda r: (order.get(r["verdict"], len(TO_READ)), -int(r["pence"])))
    os.makedirs(os.path.dirname(os.path.abspath(ARGS.out)), exist_ok=True)
    with open(ARGS.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    from collections import Counter
    c = Counter(r["verdict"] for r in rows)
    print(f"{len(rows):,} words of {len(ts):,} sums: " + ", ".join(f"{v} {k}" for k, v in c.most_common()))
    print("->", os.path.relpath(ARGS.out, ROOT))
    listed = [r for r in rows if r["verdict"] in order]
    print(f"{len(listed):,} to read on their crops")
    if ARGS.sheets:
        os.makedirs(ARGS.sheets, exist_ok=True)
        for n in range(0, len(listed), 6):
            sheet(listed[n:n + 6], os.path.join(ARGS.sheets, f"sheet{n // 6 + 1:03d}.png"))
        print(f"{(len(listed) + 5) // 6} sheets -> {ARGS.sheets}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
