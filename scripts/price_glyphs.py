#!/usr/bin/env python3
"""Is a figure the scan read as 8 a 3? A glyph test for the bold face's flat-topped 3.

On 20 November 2026 the price sums were measured against REF's typed text (validation only, docs/ARCHITECTURE.md
§0.6): a 3 is read as 8 and never the other way, 24% of the sums Google's scans read with an 8 print a 3 there, and
no Tesseract model reads the flat top (docs/review/2026-11-20-the-money-read-again.md). Nor does the eye in the
heaviest face: zoomed to 300px I called those 3s round 8s, and the owner said "Pretty sure those are all 3s, not 8s";
REF prints "80s." 0 times against "30s." 22, and "88s. 4d." 0 times against "33s. 4d." 4.

So the glyphs judge themselves. Every sum in a scan entry with a typed REF twin is cut into its figures' glyphs on
the cached Tesseract leaf, and each 3 and 8 is labelled by REF's digit (a training oracle, kept on a .nosync path and
never committed or served). A figure read as 8 is then put beside its 7 nearest labelled glyphs, as 16 by 24
bitmaps. Held out by book (every scan of a book out together), the 3s read as 8 were caught 104 of 104, and 1 of
633 true 8s was called 3.

A flag is kept back where REF prints the stored form at least three times as often as the one the flag makes of it
("6s. 8d.", half a mark, 109 times against "6s. 3d." 7), and listed; the test was never trained on the heaviest face.

The Iowa volumes have no cached Tesseract leaf: they were read from page PDFs whose text layer is not where the ink
is (in e3v11 a word's box sits on the line below it). So a sum's word is found on its PDF's text layer by its
neighbours, a window about it is rendered and read by Tesseract, and the word is found again in the ink, then cut.
On 21 November the Archive-trained test, never shown an Iowa glyph, caught 7 of 7 REF-labelled Iowa 3s read as 8
and called 1 of 22 Iowa 8s a 3 (CPR 1232-47, h3v3, the one Iowa volume with REF twins).

The commonest money fault of all is no 8: a printed fraction read as a figure (253 of the 525 wrong sums against REF;
"54 marks" for 5½, ten times the sum), and no entry's text holds ½, ¼ or ¾. The calendars print a stacked fraction, a
small 1 over a 2, which Tesseract reads as 4, and ¾ as 3. So `build` also labels every figure and every printed
fraction where a REF word holds one character for each of the scan's (`figure_labels`), and `score --fractions` asks
the fraction test of every place a fraction may stand (`fraction_places`: a number's last figure, or the mark read
after it). Beside each it says whether the sum is impossible as read (`impossible`: pence of 12 or more after
shillings, shillings of 20 or more after pounds), a witness the test never reads.

Every reading is data. `data/aalt/price_glyph_readings.csv` holds one row a figure judged: the stored word, what it
reads as, the decision (written, left, not money), the rule (`BASES`), what the eye saw (3, 8, "round" where the
eye was overruled, "tile" where only a tile was seen), the votes, REF's print counts (stored form : flagged form)
and where on the scan. The ledger rows are built from it and nothing else.

Checking this work, step by step (the owner, 21 November: "so that i can easily regenerate/check against your work,
especially if we find errors"):

  build   python3 scripts/price_glyphs.py build <full corpus with REF> --cache DIR      the labelled glyphs
  check   python3 scripts/price_glyphs.py check [--fractions]                           their held-out score
  fetch   python3 scripts/price_glyphs.py fetch <served db> --cache DIR [--djvu DIR --iiif DIR]
                                       the only network step: djvu text and word crops from the Archive, paced
  score   python3 scripts/price_glyphs.py score <served db> --cache DIR --prior <full corpus> [--pdfs --texts]
          ... score <served db> --cache DIR --fractions                  every place a printed fraction may stand
  sheets  ... sheets <served db> --cache DIR --out DIR --flags CSV       a score's flags, each on its crop
  audit   python3 scripts/price_glyphs.py audit [--flags CSV]          every flag accounted for by a reading
  write   python3 scripts/price_glyphs.py write <served db> --check    every ledger row the readings made, rebuilt
  sheets  python3 scripts/price_glyphs.py sheets <served db> --cache DIR --out DIR [--decision --basis --date --slug]
                                                                        the crop behind every reading, labelled
          ... sheets <served db> --cache DIR --out DIR --from-ledger [--decided-by TEXT]
                                                                        the crop behind every ledger row
`write` without --check appends the rows for new readings, and refuses while any row disagrees with its readings.
Nothing here writes a corpus: the flags go to a CSV for a reader, the rows to data/aalt/price_sums_seen.csv.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import html
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from multiprocessing import Pool

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from etl.aalt.ocr_tesseract import _read_tsv, tsv_path, tsv_to_page  # noqa: E402
from etl.db import connect  # noqa: E402
import price_sums_reread as psr  # noqa: E402
import ward_marriage_prices as wmp  # noqa: E402

GLYPHS = os.path.join(ROOT, "data", "prices.nosync", "glyphs")
OUT = os.path.join(ROOT, "data", "prices.nosync", "glyph_flags.csv")
CROPS = os.path.join(ROOT, "data", "prices.nosync", "iowa_crops")
IOWA_PDFS = os.path.join(ROOT, "data", "aalt", "wayback_cache.nosync", "pdf")
IOWA_TEXTS = os.path.join(ROOT, "data", "aalt", "texts", "calendar_of_patent_rolls")
DPI = 300                     # the Iowa page images' own resolution
SCANS = os.path.join(ROOT, "data", "aalt", "scan_duplicates.csv")
W, H = 16, 24                 # a glyph as a bitmap
K = 7                         # neighbours asked
VOTE = 0.5                    # a figure is called 3 where at least this share of its neighbours are 3s
PRINTED = 3                   # kept back where REF prints the stored form this many times as often as the flag's
STOPS = set(",.;:'’`\"")
FRACTIONS = {"½": "h", "¼": "q", "¾": "t"}     # a printed fraction, as its glyph is labelled
OF_LABEL = {v: k for k, v in FRACTIONS.items()}
# The marks the stored text holds between a figure and its unit, in the priced entries ("5%d.", "6^d.", "7$ marks"):
# 452 on 23 November, % 76, ^ 72, < 53, | 53, } 43, \ 34, $ 33, ? 24, « 21, £ 20. No reader reads such a sum.
FRACTION_MARKS = set("%^<|}\\$?«£&±§>#{¢€*")
FIGURES = os.path.join(ROOT, "data", "prices.nosync", "figures")       # every figure and fraction glyph, labelled
FRACTION_FLAGS = os.path.join(ROOT, "data", "prices.nosync", "fraction_flags.csv")


def otsu(a: np.ndarray) -> int:
    hist = np.bincount(a.ravel(), minlength=256).astype(float)
    p = hist / max(1.0, hist.sum())
    omega, mu = np.cumsum(p), np.cumsum(p * np.arange(256))
    between = (mu[-1] * omega - mu) ** 2 / (omega * (1 - omega) + 1e-12)
    return int(np.argmax(between))


def components(mask: np.ndarray) -> list:
    """8-connected ink components: [x0, x1, y0, y1, pixels] each."""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out = []
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        stack, xs, ys = [(y0, x0)], [], []
        seen[y0, x0] = True
        while stack:
            y, x = stack.pop()
            ys.append(y)
            xs.append(x)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        out.append([min(xs), max(xs), min(ys), max(ys), len(xs)])
    return out


def cut(img: np.ndarray, box: tuple, pad: int = 2) -> list:
    """A word's character glyphs, left to right, as (x0, x1, y0, y1) on the page: its ink components, pieces that
    overlap in x by half the narrower joined, specks and stops (under half the tallest) dropped."""
    x, y, w, h = box
    X0, Y0 = max(0, x - pad), max(0, y - pad)
    crop = img[Y0:y + h + pad, X0:x + w + pad]
    if crop.size == 0:
        return []
    merged = []
    # Otsu's threshold is the dark class's last grey: on a binarized leaf it is 0, and "<" would find no ink.
    for c in sorted(components(crop <= otsu(crop)), key=lambda c: c[0]):
        if merged:
            m = merged[-1]
            overlap = min(m[1], c[1]) - max(m[0], c[0]) + 1
            if overlap >= 0.5 * min(m[1] - m[0] + 1, c[1] - c[0] + 1):
                merged[-1] = [min(m[0], c[0]), max(m[1], c[1]), min(m[2], c[2]), max(m[3], c[3]), m[4] + c[4]]
                continue
        merged.append(c)
    if not merged:
        return []
    tall = max(c[3] - c[2] + 1 for c in merged)
    return [(X0 + c[0], X0 + c[1], Y0 + c[2], Y0 + c[3]) for c in merged if c[3] - c[2] + 1 >= 0.5 * tall and c[4] >= 4]


def bitmap(img: np.ndarray, g: tuple) -> np.ndarray:
    x0, x1, y0, y1 = g
    a = 1.0 - np.asarray(Image.fromarray(img[y0:y1 + 1, x0:x1 + 1]).resize((W, H), Image.LANCZOS),
                         dtype=np.float32) / 255.0
    return (a - a.min()) / max(1e-6, a.max() - a.min())


def chars_of(word: str) -> list:
    return [c for c in word if c not in STOPS and not c.isspace()]


def vote(x: np.ndarray, X: np.ndarray, threes: np.ndarray, k: int = K) -> float:
    """The share of x's k nearest labelled glyphs that are 3s."""
    d = ((X - x.reshape(1, -1)) ** 2).sum(1)
    return float(threes[np.argsort(d)[:k]].mean())


def as_three(word: str, figures: list) -> str:
    """The word with its figures at the given places (counted among its figures) read as 3."""
    out, n = [], 0
    for c in word:
        if c.isdigit():
            out.append("3" if n in figures and c == "8" else c)
            n += 1
        else:
            out.append(c)
    return "".join(out)


def fraction_places(word: str) -> list:
    """The places among a word's characters (`chars_of`) where a printed fraction may stand: a fraction ends a number,
    so each run of figures' last ("84d." its 4), or the mark the scan read just after one ("3}d." its })."""
    cs = chars_of(word)
    out = []
    for n, c in enumerate(cs):
        after = n + 1 < len(cs) and cs[n + 1]
        if c.isdigit() and not (after and (after.isdigit() or after in FRACTION_MARKS)):
            out.append(n)
        elif c in FRACTION_MARKS and n and cs[n - 1].isdigit():
            out.append(n)
    return out


def places_in_context(words: list, i: int) -> list:
    """`fraction_places` of word i as the readers mend it among its neighbours, where mending keeps its characters
    one for one: "1401. to" is "140l. to", so its 1 is the pound's l and no place (10 of the 20 flags of 23 November
    that print no fraction)."""
    lo = max(0, i - 2)
    seg = words[lo:i + 3]
    norm = wmp.ocr_money(" ".join(seg)).split(" ")
    w = words[i]
    m = norm[i - lo] if len(norm) == len(seg) else w
    return fraction_places(m if len(chars_of(m)) == len(chars_of(w)) else w)


def as_fraction(word: str, place: int, fraction: str) -> str:
    """The word with the character at `place` (counted as `chars_of` counts) put as the fraction: ("84d.", 1, "½")
    -> "8½d."."""
    out, n = [], 0
    for c in word:
        if c in STOPS or c.isspace():
            out.append(c)
            continue
        out.append(fraction if n == place else c)
        n += 1
    return "".join(out)


def impossible(sum_text: str) -> list:
    """The parts of a sum impossible as read: shillings of 20 or more after pounds, pence of 12 or more after
    shillings ("76s. 34d." -> ["34d."]; printed 76s. 3½d.). No look at the glyph: a witness the fraction test never
    reads."""
    unit, out = None, []
    for m in wmp.MONEY.finditer(sum_text):
        n, u = m.group(1), {"/.": "l.", "li.": "l."}.get(m.group(2).lower(), m.group(2).lower())
        whole = n.rstrip(wmp.FRACTION_CHARS).replace(",", "")
        if whole.isdigit() and ((u == "s." and unit == "l." and int(whole) >= 20)
                                or (u == "d." and unit == "s." and int(whole) >= 12)):
            out.append(m.group(0))
        unit = u
    return out


def impossible_at(sum_text: str, word: str) -> bool:
    """Is the word the part of its sum that is impossible as read?"""
    m = wmp.MONEY.search(wmp.ocr_money(word))
    return bool(m) and any(p.replace(" ", "") == m.group(0).replace(" ", "") for p in impossible(sum_text))


def kept_back(stored_n: int, flagged_n: int) -> bool:
    """Does print contradict the flag? REF prints the stored form PRINTED times as often as the flag's, or more."""
    return stored_n >= PRINTED * max(1, flagged_n)


def form(words: list, i: int, flags: list) -> tuple:
    """(the printed form a figure is judged in, the same with the flagged figures read as 3): the whole sum the word
    stands in, in the readers' spelling, with the next word where the sum is one word ("8d. a" for a wage)."""
    lo = max(0, i - 4)
    seg = words[lo:i + 5]
    norm = wmp.ocr_money(" ".join(seg)).split(" ")
    if len(norm) != len(seg):
        norm = list(seg)
    k, t = i - lo, " ".join(norm)
    span, at = [norm[k]], 0
    for m in wmp.SUM.finditer(t):
        a, b = t[:m.start()].count(" "), t[:m.end()].count(" ")
        if a <= k <= b:
            span, at = norm[a:b + 1] + ([norm[b + 1]] if a == b and b + 1 < len(norm) else []), k - a
            break
    span = span[:-1] + [span[-1].rstrip(",;:")]
    flagged = list(span)
    flagged[at] = as_three(span[at], flags)
    return " ".join(span), " ".join(flagged)


def printed_counts(ref_text: str, phrase: str) -> int:
    return len(re.findall(r"(?<![\d,])" + re.escape(phrase) + r"(?![\d])", ref_text))


# ----------------------------------------------------------------------------------------------- build

REF = None


def _load_ref(full_db):
    global REF
    from etl.reflines import ref_by_writ
    REF = ref_by_writ(connect(full_db, readonly=True))


def _paired(conn, vid):
    """A scan volume's entries on a leaf beside their REF twins, as `etl.reflines` pairs them (roll, reign, date, then
    similarity): (entry, its words as stored, its words as the readers read them, {word index: the twin's word})."""
    from etl.reflines import CMP, SAME_WRIT, align
    from etl.textnorm import normalize_for_match
    for e in conn.execute("SELECT e.slug, e.roll_type_id, e.monarch_id, e.entry_date, e.entry_text, e.leaf,"
                          " v.volume_code FROM entries e JOIN volumes v ON v.id = e.volume_id WHERE e.volume_id = ?"
                          " AND e.source = 'ia' AND e.entry_date IS NOT NULL AND e.entry_text IS NOT NULL"
                          " AND e.leaf IS NOT NULL", (vid,)):
        cand = REF.get((e["roll_type_id"], e["monarch_id"], e["entry_date"]))
        if not cand:
            continue
        ours = normalize_for_match(e["entry_text"])[:CMP]
        best, text = 0.0, None
        for t in cand:
            sm = difflib.SequenceMatcher(a=ours, b=normalize_for_match(t)[:CMP], autojunk=False)
            if sm.quick_ratio() >= SAME_WRIT and sm.ratio() >= max(SAME_WRIT, best):
                best, text = sm.ratio(), t
        if text is None:
            continue
        raw = " ".join(e["entry_text"].split()).split(" ")
        words = wmp.ocr_money(" ".join(raw)).split(" ")
        words = words if len(words) == len(raw) else raw
        yield e, raw, words, align(words, " ".join(text.split()).split(" "))


def figure_labels(read: str, true: str) -> list:
    """[(place among the scan's characters, REF's character there)] where the twin's word holds one character for each
    of the scan's (`chars_of`): a figure labelled by itself, a printed fraction h, q or t ("84d." beside "8½d.":
    [(0, "8"), (1, "h")]). A fraction is labelled whatever the scan read for it; a figure only where it read a figure."""
    r, t = chars_of(read), chars_of(true)
    if len(r) != len(t):
        return []
    return [(n, FRACTIONS.get(b, b)) for n, (a, b) in enumerate(zip(r, t))
            if b in FRACTIONS or (b.isdigit() and a.isdigit())]


def _volume_glyphs(job):
    """One scan volume's sums beside their REF twins -> labelled glyphs: every 3 and 8 (the flat-3 test's), and
    every figure and printed fraction the twin's word labels one for one (the fraction test's)."""
    full_db, cache, vid = job
    conn = connect(full_db, readonly=True)
    out, figs, seen = [], [], Counter()
    images = {}
    for e, raw, words, mapped in _paired(conn, vid):
        ident = e["volume_code"].split("/ia_", 1)[-1]
        for i, w in enumerate(words):
            nxt = words[i + 1] if i + 1 < len(words) else ""
            if i not in mapped or not re.search(r"\d", w) or not (
                    re.search(r"(?:l|/|li|s|d)\.[,;:]?$", w) or re.match(r"^marks?[,.;:]?$", nxt, re.I)):
                continue
            true = "".join(c for c in mapped[i] if c in "0123456789")
            read = "".join(c for c in raw[i] if c in "0123456789")
            eights = bool(true) and len(true) == len(read) and not any(c in mapped[i] for c in FRACTIONS)
            labels = figure_labels(raw[i], mapped[i])
            if not eights and not labels:
                continue
            found = psr.locate(cache, ident, int(e["leaf"]), raw, i)
            if not found:
                seen["not found" if eights else "figures: not found"] += 1
                continue
            lf, line, k = found
            key = (ident, lf)
            if key not in images:
                images.clear()
                images[key] = np.asarray(Image.open(os.path.join(cache, f"{ident}_leaf{lf}.jpg")).convert("L"))
            gs = cut(images[key], (line[k][0], line[k][3], line[k][5], line[k][4]))
            chars = chars_of(raw[i])
            if len(gs) != len(chars):
                seen["glyphs do not match" if eights else "figures: glyphs do not match"] += 1
                continue
            for n, label in labels:
                figs.append((e["volume_code"], e["slug"], raw[i], n, chars[n], label, bitmap(images[key], gs[n])))
            if not eights:
                seen["figures: used"] += 1
                continue
            seen["used"] += 1
            n = 0
            for g, c in zip(gs, chars):
                if c.isdigit():
                    if true[n] in "38":
                        out.append((e["volume_code"], e["slug"], raw[i], n, c, true[n], bitmap(images[key], g)))
                    n += 1
    return out, figs, seen


def _save(samples: list, out: str) -> None:
    """Labelled glyphs to OUT/X.npy and OUT/meta.csv, in the order of their labels and bitmaps, so a build gives the
    same files whatever order its workers finish in."""
    samples = sorted(samples, key=lambda s: (s[:6], s[6].tobytes()))
    os.makedirs(out, exist_ok=True)
    np.save(os.path.join(out, "X.npy"), np.stack([s[6] for s in samples]).reshape(len(samples), -1))
    with open(os.path.join(out, "meta.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["volume", "slug", "word", "n", "read", "true"])
        w.writerows(s[:6] for s in samples)


def build(full_db: str, cache: str, out: str, jobs: int, figures: str = FIGURES) -> None:
    conn = connect(full_db, readonly=True)
    vids = [r[0] for r in conn.execute("SELECT DISTINCT volume_id FROM entries WHERE source = 'ia'")]
    samples, figs, seen = [], [], Counter()
    with Pool(jobs, initializer=_load_ref, initargs=(full_db,)) as pool:
        for got, fg, st in pool.imap_unordered(_volume_glyphs, [(full_db, cache, v) for v in vids]):
            samples.extend(got)
            figs.extend(fg)
            seen.update(st)
    _save(samples, out)
    _save(figs, figures)
    print(f"{seen['used']:,} sums cut into glyphs ({seen['glyphs do not match']:,} did not cut into their figures,"
          f" {seen['not found']:,} not found on their leaf): {len(samples):,} glyphs of 3 or 8 ->",
          os.path.relpath(out, ROOT))
    print(" ", Counter((s[4], s[5]) for s in samples).most_common())
    fractions = Counter(s[5] for s in figs if s[5] in OF_LABEL)
    print(f"and {seen['figures: used']:,} more where no 3 or 8 was asked ({seen['figures: glyphs do not match']:,} did"
          f" not cut, {seen['figures: not found']:,} not found): {len(figs):,} glyphs of a figure or a printed"
          f" fraction, {sum(fractions.values()):,} fractions ->", os.path.relpath(figures, ROOT))
    print(" ", sorted((OF_LABEL[k], v) for k, v in fractions.items()),
          Counter((s[4], OF_LABEL[s[5]]) for s in figs if s[5] in OF_LABEL).most_common(12))


def load(glyphs: str):
    X = np.load(os.path.join(glyphs, "X.npy"))
    meta = list(csv.DictReader(open(os.path.join(glyphs, "meta.csv"), encoding="utf-8")))
    return X, meta, np.array([m["true"] == "3" for m in meta])


# ----------------------------------------------------------------------------------------------- check

def books() -> dict:
    """A second scan's book is the scan kept for it (the scan ledger's `over`)."""
    out = {}
    for r in csv.DictReader(open(SCANS, encoding="utf-8")):
        if r.get("over"):
            out[r["identifier"]] = r["over"]
    return out


def check(glyphs: str) -> dict:
    X, meta, threes = load(glyphs)
    of = books()
    book = np.array([of.get(m["volume"], m["volume"]) for m in meta])
    read8 = np.array([m["read"] == "8" for m in meta])
    score = np.full(len(meta), np.nan)
    for b in sorted(set(book)):
        test = np.where((book == b) & read8)[0]
        train = np.where(book != b)[0]
        for i in test:
            score[i] = vote(X[i], X[train], threes[train])
    judged = ~np.isnan(score)
    flag = judged & (score >= VOTE)
    res = {"glyphs": len(meta), "books": len(set(book)), "read as 8": int(judged.sum()),
           "printed 3": int((judged & threes).sum()), "3s caught": int((flag & threes).sum()),
           "8s called 3": int((flag & ~threes).sum()), "printed 8": int((judged & ~threes).sum())}
    print(f"held out by book ({res['books']} books, {res['glyphs']:,} glyphs): of {res['read as 8']} read as 8, "
          f"{res['3s caught']} of {res['printed 3']} 3s caught, {res['8s called 3']} of {res['printed 8']} 8s called 3")
    return res


def load_figures(figures: str):
    X = np.load(os.path.join(figures, "X.npy"))
    with open(os.path.join(figures, "meta.csv"), encoding="utf-8") as fh:
        meta = list(csv.DictReader(fh))
    return X, meta, np.array([m["true"] for m in meta])


def fraction_votes(Q: np.ndarray, X: np.ndarray, labels: np.ndarray, k: int = K, sq=None) -> list:
    """For each query glyph (a row of Q): (the share of its k nearest labelled glyphs that are printed fractions, the
    commonest fraction label among those, or ""). `sq`, the labelled glyphs' squared lengths, may be given once."""
    out, sq = [], (X ** 2).sum(1) if sq is None else sq
    for s0 in range(0, len(Q), 256):
        q = Q[s0:s0 + 256]
        d = sq[None, :] - 2.0 * (q @ X.T) + (q ** 2).sum(1)[:, None]
        near = np.argsort(d, axis=1, kind="stable")[:, :k]
        for row in labels[near]:
            fr = [x for x in row if x in OF_LABEL]
            out.append((len(fr) / len(row), Counter(fr).most_common(1)[0][0] if fr else ""))
    return out


def check_fractions(figures: str, k: int = K) -> dict:
    """The fraction test held out by book: of the labelled glyphs standing where `fraction_places` asks, the printed
    fractions caught (and named right), and the figures called a fraction, each book judged by the others."""
    X, meta, labels = load_figures(figures)
    of = books()
    book = np.array([of.get(m["volume"], m["volume"]) for m in meta])
    asked = np.array([int(m["n"]) in fraction_places(m["word"]) for m in meta])
    is_fr = np.array([x in OF_LABEL for x in labels])
    called, named = np.zeros(len(meta), bool), np.zeros(len(meta), bool)
    for b in sorted(set(book)):
        test = np.where((book == b) & asked)[0]
        train = np.where(book != b)[0]
        if not len(test) or not len(train):
            continue
        for i, (v, f) in zip(test, fraction_votes(X[test], X[train], labels[train], k)):
            called[i], named[i] = v >= VOTE, f == labels[i]
    figs = asked & ~is_fr
    res = {"glyphs": len(meta), "books": len(set(book)), "fractions": int(is_fr.sum()),
           "fractions asked": int((asked & is_fr).sum()), "fractions caught": int((called & is_fr).sum()),
           "named right": int((called & is_fr & named).sum()), "figures asked": int(figs.sum()),
           "figures called a fraction": int((called & figs).sum())}
    wrong = Counter(m["read"] for m, c in zip(meta, called & figs) if c)
    print(f"held out by book ({res['books']} books, {res['glyphs']:,} glyphs): of {res['fractions asked']:,} printed"
          f" fractions where a fraction is asked ({res['fractions'] - res['fractions asked']:,} more stand elsewhere),"
          f" {res['fractions caught']:,} caught, {res['named right']:,} of them named right; of {res['figures asked']:,}"
          f" figures asked, {res['figures called a fraction']:,} called a fraction", dict(wrong) or "")
    return res


# ----------------------------------------------------------------------------------------------- score

def targets() -> list:
    """(slug, pence, series) of every priced sum the pages draw, each act once."""
    import prices_everything as pe
    ts = []
    for r in csv.DictReader(open(psr.EVERYTHING, encoding="utf-8")):
        if r["role"] in pe.PRICED_ROLES and r["pence"] and not r["copy_of"]:
            ts.append((r["slug"], int(r["pence"]), r["kind"]))
    for path, series in ((psr.WARD, "ward"), (psr.FEES, "fee")):
        for r in csv.DictReader(open(path, encoding="utf-8")):
            if r["counted"] == "1" and r["marks"]:
                ts.append((r["slug"], round(float(r["marks"]) * 160), series))
    seen, out = set(), []
    for t in ts:
        if (t[0], t[1]) not in seen:
            seen.add((t[0], t[1]))
            out.append(t)
    return out


# ----------------------------------------------------------------------------------------------- the Iowa pages

WORD_BOX = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>')
_PAGES: dict = {}             # one volume's page words at a time, in each worker


def letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def bare(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


@lru_cache(maxsize=2)
def iowa_text_pages(texts: str, vol: str) -> tuple:
    """The volume's text, the entries' source, a page to a form feed, in letters only."""
    t = open(os.path.join(texts, f"iowa_{vol}.txt"), encoding="utf-8", errors="replace").read()
    return tuple(letters(p) for p in t.split("\f"))


@lru_cache(maxsize=4)
def iowa_page_numbers(pdfs: str, vol: str) -> tuple:
    return tuple(sorted(int(m.group(1)) for m in (re.match(r"p(\d+)\.pdf$", f)
                                                   for f in os.listdir(os.path.join(pdfs, vol))) if m))


def iowa_page_words(pdfs: str, vol: str, page: int) -> list:
    """An Iowa page PDF's text layer: [(word, x0, y0, x1, y1)], in points."""
    if (pdfs, vol) not in _PAGES:
        _PAGES.clear()
        _PAGES[(pdfs, vol)] = {}
    pages = _PAGES[(pdfs, vol)]
    if page not in pages:
        pdf = os.path.join(pdfs, vol, f"p{page:04d}.pdf")
        out = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True, text=True).stdout \
            if os.path.exists(pdf) else ""
        pages[page] = [(html.unescape(w[4]), *map(float, w[:4])) for w in WORD_BOX.findall(out)]
    return pages[page]


def iowa_near(text_pages: tuple, opening: str) -> list:
    """The page PDFs to ask for an entry whose text opens so: for each text page holding its first 40 letters (two
    at most), the PDFs a text page N has been found on, N, N+1 (CPR 1422-29) and N//2+1 (where the text doubles
    its form feeds), and the pages beside them."""
    head = letters(opening)[:40]
    out = []
    for n in [n for n, p in enumerate(text_pages) if head and head in p][:2]:
        for c in (n + 1, n // 2 + 1, n, n + 2, n // 2, n // 2 + 2):
            if c >= 1 and c not in out:
                out.append(c)
    return out


def iowa_find(page_words, near: list, every, words: list, i: int):
    """(page, (x0, y0, x1, y1)) of words[i] on its page PDF's text layer, or None: the occurrence on the pages near
    the entry sharing most neighbours with it (`best_occurrence`), or failing that the one in the whole volume
    sharing both. `page_words(n)` gives a page's words; `every()` the volume's pages."""
    w, prev = words[i], words[i - 1] if i else ""
    nxt = words[i + 1] if i + 1 < len(words) else ""
    for pages, need in ((lambda: near, 1), (every, 2)):
        seq, where = [], []
        for c in pages():
            for k, x in enumerate(page_words(c)):
                seq.append(x[0])
                where.append((c, k))
            seq.append(None)
            where.append(None)
        n = psr.best_occurrence(seq, lambda s: s == w, prev, nxt, need=need)
        if n is not None:
            c, k = where[n]
            return c, tuple(page_words(c)[k][1:])
    return None


def in_ink(texts: list, word: str, prev: str, nxt: str):
    """The index among Tesseract's words of the stored word: one as long in letters and figures, holding a figure,
    sharing most neighbours with the entry (compared without stops or case). The ink's own reading of the word is
    not asked: it is what is in doubt."""
    want = len(bare(word))
    return psr.best_occurrence(texts, lambda s: len(bare(s)) == want and bool(re.search(r"\d", s)), prev, nxt,
                               same=lambda a, b: bare(a) == bare(b))


def iowa_window(pdfs: str, vol: str, page: int, box: tuple, word: str, prev: str, nxt: str, png: str):
    """The word in the ink: (image, (x, y, w, h)), the box None where the word is not found in it. A window of six
    lines about its text-layer box is rendered at DPI to `png` and read by Tesseract, and the word is found there by
    `in_ink`."""
    k = DPI / 72
    x0, y0, x1, y1 = box
    h = y1 - y0
    X0, Y0 = max(0.0, x0 - 8 * h), max(0.0, y0 - 2.5 * h)
    subprocess.run(["pdftoppm", "-r", str(DPI), "-gray", "-png", "-singlefile", "-x", str(int(X0 * k)), "-y",
                    str(int(Y0 * k)), "-W", str(int((x1 - x0 + 16 * h) * k)), "-H", str(int(6 * h * k)),
                    os.path.join(pdfs, vol, f"p{page:04d}.pdf"), png[:-len(".png")]], check=True,
                   capture_output=True)
    tsv = subprocess.run(["tesseract", png, "stdout", "--psm", "6", "tsv"], capture_output=True, text=True).stdout
    ws = [(c[11].strip(), *map(int, c[6:10])) for c in (row.split("\t") for row in tsv.splitlines()[1:])
          if len(c) >= 12 and c[0] == "5" and c[11].strip()]
    n = in_ink([x[0] for x in ws], word, prev, nxt)
    return np.asarray(Image.open(png).convert("L")), (None if n is None else ws[n][1:])


# ----------------------------------------------------------------------------------------------- entries on no leaf

_LEAVES: dict = {}            # one identifier's cached leaves at a time, in each worker


@lru_cache(maxsize=1)
def _listing(cache: str) -> tuple:
    return tuple(os.listdir(cache))


@lru_cache(maxsize=4)
def cached_leaves(cache: str, ident: str) -> tuple:
    pat = re.compile(re.escape(ident) + r"_leaf(\d+)\.tsv$")
    return tuple(sorted(int(m.group(1)) for m in map(pat.match, _listing(cache)) if m))


def leaf_lines(cache: str, ident: str, leaf: int) -> list:
    if (cache, ident) not in _LEAVES:
        _LEAVES.clear()
        _LEAVES[(cache, ident)] = {}
    got = _LEAVES[(cache, ident)]
    if leaf not in got:
        got[leaf] = tsv_to_page(_read_tsv(tsv_path(ident, leaf, cache)), boxes=True)
    return got[leaf]


def compatible(s: str, word: str) -> bool:
    """Could Tesseract's `s` be the stored `word`? Their figures agree, but that a stored 8 may be read as 3."""
    a, b = re.sub(r"\D", "", s), re.sub(r"\D", "", word)
    return len(a) == len(b) > 0 and all(x == y or (y == "8" and x == "3") for x, y in zip(a, b))


def locate_anywhere(cache: str, ident: str, words: list, i: int):
    """For an entry filed on no leaf (read from the Archive's djvu text, as Liberate I is, while Tesseract read its
    pages too): the word on the identifier's cached leaves, the one occurrence `compatible` with it whose neighbours
    on both sides are the entry's, compared without stops. (leaf, line, k) or None."""
    prev, nxt = words[i - 1] if i else "", words[i + 1] if i + 1 < len(words) else ""
    seq, where = [], []
    for lf in cached_leaves(cache, ident):
        for li, line in enumerate(leaf_lines(cache, ident, lf)):
            for k, word in enumerate(line):
                seq.append(word[1])
                where.append((lf, li, k))
        seq.append(None)
        where.append(None)
    n = psr.best_occurrence(seq, lambda s: compatible(s, words[i]), prev, nxt,
                            same=lambda a, b: bare(a) == bare(b), need=2)
    if n is None:
        return None
    lf, li, k = where[n]
    return lf, leaf_lines(cache, ident, lf)[li], k


# ----------------------------------------------------------------------------------------------- the Archive's own pages

DJVU = os.path.join(ROOT, "data", "aalt", "gap_cache")
IIIF_CROPS = os.path.join(ROOT, "data", "prices.nosync", "iiif_crops")
PACE = 3.0                    # seconds between two requests to the Archive
_DJVU: dict = {}              # one identifier's djvu pages and letters at a time, in each process


def djvu_text(djvu: str, ident: str):
    """(pages, letters index) of an identifier's `_djvu.xml` (`etl.ownday`), or None where none is cached."""
    from etl import ownday
    if ident not in _DJVU:
        _DJVU.clear()
        path = os.path.join(djvu, f"{ident}_djvu.xml")
        pages = ownday.djvu_pages(path) if os.path.exists(path) else None
        _DJVU[ident] = (pages, ownday.letters_index(pages)) if pages else None
    return _DJVU[ident]


def djvu_find(pages: dict, index: list, words: list, i: int):
    """(leaf, (x, y, w, h)) of words[i] in the Archive's djvu text, the text the entry was read from, or None. On the
    leaf the act's opening is found on (`etl.ownday.place`, one place) and the two after, the occurrence sharing most
    neighbours with the entry; failing that, the one in the whole volume sharing both. A djvu page number is the
    Archive's leaf: `_0002.djvu` is 2237 by 3581 pixels, and so is the image service's `$2`."""
    from etl import ownday
    w, prev = words[i], words[i - 1] if i else ""
    nxt = words[i + 1] if i + 1 < len(words) else ""
    starts = ownday.place(pages, " ".join(words[:40]), index)
    near = sorted({n for n in (starts[0][0], starts[0][0] + 1, starts[0][0] + 2) if n in pages}) if len(starts) == 1 \
        else []
    for leaves, need in ((near, 1), (sorted(pages), 2)):
        seq, where = [], []
        for n in leaves:
            for li, line in enumerate(pages[n]):
                for k, x in enumerate(line):
                    seq.append(x[4])
                    where.append((n, li, k))
            seq.append(None)
            where.append(None)
        m = psr.best_occurrence(seq, lambda s: s == w, prev, nxt, need=need)
        if m is not None:
            n, li, k = where[m]
            x0, top, x1, bottom, _ = pages[n][li][k]
            return n, (x0, top, x1 - x0, bottom - top)
    return None


def iiif_region(box: tuple) -> tuple:
    """The region asked of the image service about a word: three of its heights before it, twelve after (the rest
    of its sum), half a height above and below."""
    x, y, w, h = box
    return max(0, x - 3 * h), max(0, y - h // 2), w + 15 * h, 2 * h


def iiif_name(ident: str, leaf: int, region: tuple) -> str:
    """A crop's file, named by what was asked for: the same request can be made again from the name alone."""
    return f"{ident}_leaf{leaf}_{'_'.join(map(str, region))}.jpg"


def djvu_stem(djvu: str, ident: str) -> str:
    """The stem the uploader gave an item's scans, which its djvu XML names (`usemap="<stem>_0002.djvu"`): its jp2
    zip is `<stem>_jp2.zip` (Close 1307-13's is `Calendar_of_the_Close_Rolls_Preserved_in_jp2.zip`)."""
    with open(os.path.join(djvu, f"{ident}_djvu.xml"), encoding="utf-8") as fh:
        m = re.search(r'usemap="(.+?)_\d+\.djvu"', fh.read(20000))
    return m.group(1) if m else ident


def jp2_member(stem: str, leaf: int) -> str:
    """A leaf's own image inside its item's jp2 zip, as the Archive serves one member of a zip."""
    return f"{stem}_jp2.zip/{stem}_jp2/{stem}_{leaf:04d}.jp2"


# ----------------------------------------------------------------------------------------------- where a word is

def entry_words(text: str | None) -> list:
    """An entry's words as every reader here counts them: spaces made single, split on one space."""
    return " ".join((text or "").split()).split(" ")


def find_in_scan(args, slug: str, text: str, leaf, volume_code: str, i: int):
    """Where an entry's word `i` is on its scan: (image, box, source, identifier, leaf or page, image path), the box
    (x, y, w, h) in that image, or why not. The routes: the entry's cached Tesseract leaf or the next ("tess"), the
    identifier's cached leaves for an entry on no leaf ("leafless"), an Iowa page PDF rendered about the word
    ("iowa"; the box None where the word is not found again in the ink, the window still shown), and for an entry on
    no leaf of a book no Tesseract page of which is cached, its word in the Archive's djvu text and the region about
    it as `fetch` cached it from the Archive's image service ("iiif"). Nothing here touches the network."""
    words = entry_words(text)
    if "/ia_" not in (volume_code or ""):
        return "no scan route"
    ident = volume_code.split("/ia_", 1)[1]
    prev, nxt = words[i - 1] if i else "", words[i + 1] if i + 1 < len(words) else ""
    if ident.startswith("iowa_"):
        vol = ident[len("iowa_"):]
        if not os.path.isdir(os.path.join(args.pdfs, vol)):
            return "no page PDF"
        near = iowa_near(iowa_text_pages(args.texts, vol), " ".join(words[:12]))
        found = iowa_find(lambda c: iowa_page_words(args.pdfs, vol, c), near,
                          lambda: iowa_page_numbers(args.pdfs, vol), words, i)
        if not found:
            return "not found"
        os.makedirs(args.crops, exist_ok=True)
        png = os.path.join(args.crops, f"{slug}_{i}.png")
        img, box = iowa_window(args.pdfs, vol, found[0], found[1], words[i], prev, nxt, png)
        return img, box, "iowa", ident, found[0], png
    if leaf is None and not cached_leaves(args.cache, ident):
        text_of = djvu_text(args.djvu, ident)
        if text_of is None:
            return "no cached page"
        found = djvu_find(*text_of, words, i)
        if not found:
            return "not found"
        lf, (x, y, w, h) = found
        region = iiif_region((x, y, w, h))
        path = os.path.join(args.iiif, iiif_name(ident, lf, region))
        if not os.path.exists(path):
            return "not fetched"
        return (np.asarray(Image.open(path).convert("L")), (x - region[0], y - region[1], w, h), "iiif", ident, lf,
                path)
    found = (psr.locate(args.cache, ident, int(leaf), words, i) if leaf is not None
             else locate_anywhere(args.cache, ident, words, i))
    if not found:
        return "not found"
    lf, line, k = found
    jpg = os.path.join(args.cache, f"{ident}_leaf{lf}.jpg")
    return (leaf_image(jpg), (line[k][0], line[k][3], line[k][5], line[k][4]),
            "tess" if leaf is not None else "leafless", ident, lf, jpg)


@lru_cache(maxsize=8)
def leaf_image(path: str) -> np.ndarray:
    """A cached leaf in grey, the last few kept: a score's sums come in slug order, so one leaf serves many words."""
    a = np.asarray(Image.open(path).convert("L"))
    a.setflags(write=False)
    return a


ARGS = X_ = THREES = FX_ = FLABELS = FSQ = None


def _init_score(args):
    global ARGS, X_, THREES
    ARGS = args
    X_, _, THREES = load(args.glyphs)


def _init_fractions(args):
    global ARGS, FX_, FLABELS, FSQ
    ARGS = args
    FX_, _, FLABELS = load_figures(args.figures)
    FSQ = (FX_ ** 2).sum(1)


def _route(slug: str):
    """(the entry's text, its leaf, its volume code) where a scan route can reach it, else why not."""
    conn = connect(ARGS.db, readonly=True)
    e = conn.execute("SELECT e.entry_text, e.leaf, v.volume_code FROM entries e JOIN volumes v ON v.id = e.volume_id"
                     " WHERE e.slug = ?", (slug,)).fetchone()
    if not e or "/ia_" not in e[2]:
        return "no cached page"
    ident = e[2].split("/ia_", 1)[1]
    if ident.startswith("iowa_") and getattr(ARGS, "no_iowa", False):
        return "the Iowa route left out"
    if ident.startswith("iowa_") and not os.path.isdir(os.path.join(ARGS.pdfs, ident[len("iowa_"):])):
        return "no page PDF"
    if (not ident.startswith("iowa_") and e[1] is None and not cached_leaves(ARGS.cache, ident)
            and not os.path.exists(os.path.join(ARGS.djvu, f"{ident}_djvu.xml"))):
        return "no cached page"
    return tuple(e)


def _fractions_one(t):
    """One priced sum: every place a printed fraction may stand (`fraction_places`) in each of its words asked of the
    fraction test; the sum's arithmetic, which the test never reads, said beside each."""
    slug, pence, series = t
    e = _route(slug)
    if isinstance(e, str):
        return [], e, Counter()
    text, leaf, volume_code = e
    words = entry_words(text)
    seen = {w for read, _ in wmp.seen_sums().get(slug, ()) for w in read.split()}
    out, why, tally = [], "no place to ask", Counter()
    for i, w in psr.sum_words(slug, text, pence):
        places = places_in_context(words, i)
        if not places or w in seen:
            continue
        got = find_in_scan(ARGS, slug, text, leaf, volume_code, i)
        if isinstance(got, str):
            why = got
            continue
        img, box, source, ident, lf, path = got
        if box is None:
            why = "not found in the ink"
            continue
        gs, chars = cut(img, box), chars_of(w)
        if len(gs) != len(chars):
            why = "glyphs do not match"
            continue
        why = "scored"
        summ = form(words, i, [])[0]
        bad = impossible_at(summ, w)
        votes = fraction_votes(np.stack([bitmap(img, gs[n]).ravel() for n in places]), FX_, FLABELS, sq=FSQ)
        for n, (v, f) in zip(places, votes):
            tally["asked"] += 1
            tally["impossible as read"] += bad
            if v < VOTE:
                continue
            tally["called"] += 1
            tally["impossible as read, called"] += bad
            reads = as_fraction(w, n, OF_LABEL[f])
            out.append(dict(slug=slug, pence=pence, series=series, i=i, word=w, place=n, fraction=OF_LABEL[f],
                            votes=f"{v:.2f}", reads=reads, form=summ,
                            form_reads=form(words[:i] + [reads] + words[i + 1:], i, [])[0],
                            impossible="1" if bad else "", context=" ".join(words[max(0, i - 4):i + 4]),
                            source=source, ident=ident, leaf=lf, box=",".join(map(str, box)),
                            crop=path if source == "iowa" else ""))
    return out, why, tally


def _score_one(t):
    slug, pence, series = t
    e = _route(slug)
    if isinstance(e, str):
        return [], e
    words = entry_words(e[0])
    seen = {w for read, _ in wmp.seen_sums().get(slug, ()) for w in read.split()}
    out, why = [], "no 8"
    for i, w in psr.sum_words(slug, e[0], pence):
        if "8" not in w or w in seen:
            continue
        got = find_in_scan(ARGS, slug, e[0], e[1], e[2], i)
        if isinstance(got, str):
            why = got
            continue
        img, box, source, ident, lf, path = got
        if box is None:
            why = "not found in the ink"
            continue
        crop = path if source == "iowa" else ""
        gs, chars = cut(img, box), chars_of(w)
        if len(gs) != len(chars):
            why = "glyphs do not match"
            continue
        why = "scored"
        n, flags, votes = 0, [], []
        for g, c in zip(gs, chars):
            if c.isdigit():
                if c == "8":
                    v = vote(bitmap(img, g), X_, THREES)
                    votes.append(f"{v:.2f}")
                    if v >= VOTE:
                        flags.append(n)
                n += 1
        if flags:
            printed, as_flagged = form(words, i, flags)
            out.append(dict(slug=slug, pence=pence, series=series, i=i, word=w, flagged=" ".join(map(str, flags)),
                            votes=" ".join(votes), reads=as_three(w, flags), form=printed, form_reads=as_flagged,
                            context=" ".join(words[max(0, i - 4):i + 4]), ident=ident, leaf=lf,
                            box=",".join(map(str, box)), crop=crop))
    return out, why


def score(args) -> list:
    ts = sorted(targets())          # by slug, so a worker's chunk keeps to one volume's pages
    if args.only:
        ts = [t for t in ts if any(f"ia_{o}-" in t[0] for o in args.only)]
    fractions = getattr(args, "fractions", False)
    one, init = (_fractions_one, _init_fractions) if fractions else (_score_one, _init_score)
    out_path = args.out or (FRACTION_FLAGS if fractions else OUT)
    rows, why, tally = [], Counter(), Counter()
    with Pool(args.jobs, initializer=init, initargs=(args,)) as pool:
        for got in pool.imap_unordered(one, ts, chunksize=16):
            rows.extend(got[0])
            why[got[1]] += 1
            tally.update(got[2] if len(got) > 2 else {})
    if args.prior and not fractions:
        text = " ".join(" ".join(t.split()) for (t,) in connect(args.prior, readonly=True).execute(
            "SELECT entry_text FROM entries WHERE source = 'ref' AND entry_text IS NOT NULL"))
        for r in rows:
            r["printed_stored"] = printed_counts(text, r["form"])
            r["printed_flag"] = printed_counts(text, r["form_reads"])
            r["kept_back"] = "1" if kept_back(r["printed_stored"], r["printed_flag"]) else ""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["slug"])
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (-r["pence"], r["slug"], r["i"], r.get("place", 0))))
    print(f"{len(ts):,} priced sums: " + ", ".join(f"{v:,} {k}" for k, v in why.most_common()))
    if fractions:
        print(f"{tally['asked']:,} places asked where a printed fraction may stand, {tally['called']:,} called one;"
              f" of the {tally['impossible as read']:,} in a part impossible as read (pence of 12 or more after"
              f" shillings, shillings of 20 or more after pounds), {tally['impossible as read, called']:,} called one ->",
              os.path.relpath(out_path, ROOT))
        return rows
    kept = sum(1 for r in rows if r.get("kept_back"))
    print(f"{len(rows):,} words with a figure called 3; {kept:,} kept back by the printed forms ->",
          os.path.relpath(out_path, ROOT))
    return rows


def fetch(args) -> int:
    """The one command here that asks the Archive for anything, PACE seconds apart: each needed identifier's
    `_djvu.xml` (into --djvu, under the identifier; the Archive names it after the stem the uploader gave the scan,
    which `etl.aalt.discover.djvu_text_name` reads from the item's files), then, for every word holding an 8 of a
    priced sum on an entry the cache cannot place, the region about it from the image service (into --iiif, named by
    what was asked). The service answers an image only at the id a leaf's `info.json` names (on 21 November the
    `<identifier>$<leaf>` address gave 404 for any image and 200 for `info.json`), and a page not asked of lately
    timed out (504 after 60 to 70 seconds, the `info.json` too) while the service unpacked it. So the service is
    asked once, briefly, and where it does not answer the leaf's own jp2 is taken from the item's zip and the region
    cut from it here, in a temporary directory. `manifest.csv` beside the crops lists every crop, the URL that
    served it and which source, so each can be asked for again; a run for some words (--only, --word) keeps the
    other words' rows. --word SLUG:I asks for one word of an entry whatever it holds: the rest of a sum, to be read
    on its own crop beside a figure."""
    import tempfile
    import time
    from etl import net
    from etl.aalt import discover
    from etl.iiif import ia_iiif_info_url
    from etl.urls import ia_download
    conn = connect(args.db, readonly=True)
    named = defaultdict(list)
    for sw in getattr(args, "word", None) or []:
        slug, _, i = sw.rpartition(":")
        named[slug].append(int(i))
    want = []
    for slug, pence, series in [(s, 0, "") for s in sorted(named)] if named else sorted(targets()):
        if args.only and not any(f"ia_{o}-" in slug for o in args.only):
            continue
        e = conn.execute("SELECT e.entry_text, e.leaf, v.volume_code FROM entries e JOIN volumes v"
                         " ON v.id = e.volume_id WHERE e.slug = ?", (slug,)).fetchone()
        if not e or e[1] is not None or "/ia_" not in e[2] or "/ia_iowa_" in e[2]:
            continue
        ident = e[2].split("/ia_", 1)[1]
        if cached_leaves(args.cache, ident):
            continue
        if named:
            words = entry_words(e[0])
            want += [(slug, i, words[i], ident, e[0]) for i in named[slug] if i < len(words)]
            continue
        seen = {w for read, _ in wmp.seen_sums().get(slug, ()) for w in read.split()}
        want += [(slug, i, w, ident, e[0]) for i, w in psr.sum_words(slug, e[0], pence) if "8" in w and w not in seen]
    ua, rows, service = net.user_agent("price-glyphs"), [], {}
    for ident in sorted({x[3] for x in want}):
        dest = os.path.join(args.djvu, f"{ident}_djvu.xml")
        if not os.path.exists(dest):
            name = discover.djvu_text_name(ident)
            ok = bool(name) and net.curl_to_file(ia_download(ident, name[:-len("_djvu.txt")] + "_djvu.xml"), dest,
                                                 timeout=600, retries=2, min_bytes=1000, ua=ua)
            print(f"  {ident}: {name and name[:-len('_djvu.txt')] + '_djvu.xml'}",
                  f"{os.path.getsize(dest):,} bytes" if ok else "NOT FETCHED")
            time.sleep(PACE)
    os.makedirs(args.iiif, exist_ok=True)
    manifest = os.path.join(args.iiif, "manifest.csv")
    asked, cold, before = {}, set(), []                # a crop cached keeps its URL; a page that failed goes to its jp2
    if os.path.exists(manifest):
        with open(manifest, newline="", encoding="utf-8") as fh:
            before = list(csv.DictReader(fh))
        for r in before:
            if r.get("url") and not r["status"].startswith("FAILED"):
                asked[r["file"]] = r["url"]
            if r["status"].startswith("FAILED"):
                cold.add(r["file"])
    for slug, i, w, ident, text in want:
        text_of = djvu_text(args.djvu, ident)
        found = djvu_find(*text_of, entry_words(text), i) if text_of else None
        row = dict(slug=slug, i=i, word=w, ident=ident, leaf="", region="", info="", url="", file="")
        if not found:
            rows.append(dict(row, status="not found in the djvu text" if text_of else "no djvu text"))
            continue
        lf, box = found
        region = iiif_region(box)
        path = os.path.join(args.iiif, iiif_name(ident, lf, region))
        info = ia_iiif_info_url(ident, lf)
        row.update(leaf=lf, region=",".join(map(str, region)), info=info, file=os.path.basename(path))
        if os.path.exists(path):
            rows.append(dict(row, url=asked.get(row["file"], ""), status="cached"))
            continue
        if (ident, lf) not in service and row["file"] not in cold:
            sid = net.curl_json(info, timeout=30, retries=1, ua=ua).get("id", "")
            service[(ident, lf)] = sid if sid.startswith("https://iiif.archive.org/") else ""
            time.sleep(PACE)
        url, ok = "", False
        if service.get((ident, lf)) and row["file"] not in cold:
            url = f"{service[(ident, lf)]}/{row['region']}/max/0/default.jpg"
            ok = net.curl_to_file(url, path, timeout=45, retries=1, min_bytes=500, ua=ua)
            time.sleep(PACE)
        via = "the image service"
        if not ok:                                     # the leaf's own jp2, the region cut from it here
            url, via = ia_download(ident, jp2_member(djvu_stem(args.djvu, ident), lf)), "the leaf's jp2"
            with tempfile.TemporaryDirectory() as tmp:
                jp2 = os.path.join(tmp, "leaf.jp2")
                if net.curl_to_file(url, jp2, timeout=300, retries=2, min_bytes=10000, ua=ua):
                    x, y, w, h = region
                    Image.open(jp2).convert("L").crop((x, y, x + w, y + h)).save(path, "JPEG", quality=92)
                    ok = True
            time.sleep(PACE)
        rows.append(dict(row, url=url, status=f"fetched from {via}" if ok else "FAILED"))
    now = {(r["slug"], str(r["i"])) for r in rows}
    kept = [r for r in before if (r["slug"], str(r["i"])) not in now]
    with open(manifest, "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=["slug", "i", "word", "ident", "leaf", "region", "info", "url", "file",
                                            "status"])
        wr.writeheader()
        wr.writerows(sorted(kept + rows, key=lambda r: (r["slug"], int(r["i"]))))
    print(f"{len(want):,} words {'named' if named else 'holding an 8'} on entries the cache cannot place: "
          + ", ".join(f"{v:,} {k}" for k, v in Counter(r["status"] for r in rows).most_common()))
    return 1 if any(r["status"].startswith("FAILED") for r in rows) else 0


# ----------------------------------------------------------------------------------------------- readings and rows

READINGS = os.path.join(ROOT, "data", "aalt", "price_glyph_readings.csv")
READING_FIELDS = ["slug", "i", "stored", "read_as", "decision", "basis", "eye", "votes", "print", "source", "leaf",
                  "reader", "date"]
DECISIONS = ("written", "left", "not money")
BASES = {                     # how a reading was decided, as a ledger note says it
    "eye+glyph": "read as a 3 on its crop, the glyph test agreeing",
    "glyph": "the glyph test, print not against it",
    "eye": "read on its crop, where the glyph test could not cut or place it",
    "eye-not-glyph": "read as a 3 on its crop, the glyph test calling it 8",
    "eye-whole": "the whole word read on its crop",
    "eye-rest": "the rest of the sum, read on the same crop",
    "kept": "the glyph test called it 3, and print keeps it back",
    "eye-fraction": "the fraction read on its crop",
    "eye-extra": "the word read on its crop",
    "eye+fraction": "read as a fraction on its crop, the fraction test agreeing",
    "eye-no-money": "read on its crop as printed",
}
LEADS = {"eye-fraction": "a printed fraction read as a figure", "eye+fraction": "a printed fraction read as a figure",
         "eye-no-money": "no money where the readers read a sum",
         "eye-extra": "an 8 the page does not print",
         "eye-rest": None}             # what a note says the fault was; the rest of a sum adds none of its own
WIDEN = ((0, 0), (1, 0), (0, 1), (1, 1), (2, 1), (1, 2), (2, 2), (3, 3))   # a span's words either side, in turn


def read_readings(path: str = READINGS) -> list:
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def sum_spans(words: list, idx: list, text: str) -> tuple:
    """([a, b, [i, ...]], [i, ...]): the ledger spans for an entry's read words, and the words no span holds. Each
    word's span is the whole sum the readers read it in, widened a word at a time (WIDEN) until it stands once in
    `text`, the entry as the readers see it; spans that touch are one, and a span holds every word read in it."""
    norm = wmp.ocr_money(" ".join(words)).split(" ")
    joined = " ".join(norm if len(norm) == len(words) else words)
    whole = [(joined[:m.start()].count(" "), joined[:m.end()].count(" ")) for m in wmp.SUM.finditer(joined)]
    spans, lost = [], []
    for i in sorted(idx):
        a0, b0 = next(((a, b) for a, b in whole if a <= i <= b), (i, i))
        span = next(([max(0, a0 - lo), b0 + 1 + hi] for lo, hi in WIDEN
                     if text.count(" ".join(words[max(0, a0 - lo):b0 + 1 + hi])) == 1), None)
        if span is None:
            lost.append(i)
        elif spans and span[0] <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], span[1])
            spans[-1][2].append(i)
        else:
            spans.append([span[0], span[1], [i]])
    for s in spans:
        s[1] = max(s[1], max(s[2]) + 1)
    return spans, lost


def printed_of(words: list, reps: dict, a: int, b: int, first: int) -> tuple:
    """(the span's text as printed, the pence of the whole sum word `first` stands in): the entry's words with every
    read word put as read (`reps`, a word to its reading, which may be two words), the pound's l mended in context."""
    new = [reps.get(k, w) for k, w in enumerate(words)]
    off = [0]
    for w in new:
        off.append(off[-1] + len(w.split(" ")))
    mended = wmp.ocr_money(" ".join(new)).split(" ")
    printed = (" ".join(mended[off[a]:off[b]]) if len(mended) == off[-1]
               else wmp.ocr_money(" ".join(new[a:b])))
    k = off[first] - off[a]
    pence = next(((wmp.pence(m.group(0)) or 0) for m in wmp.SUM.finditer(printed)
                  if printed[:m.start()].count(" ") <= k <= printed[:m.end()].count(" ")), 0)
    return printed, pence


def find_span(words: list, read: str) -> list:
    """Every word index at which a ledger row's `read` stands as whole words."""
    n = len(read.split(" "))
    return [a for a in range(len(words) - n + 1) if " ".join(words[a:a + n]) == read]


def marks_text(pence: int) -> str:
    return f"{pence / 160:g}" if pence else ""


def note_of(rs: list) -> str:
    first = rs[0]
    where = {"iowa": f"read on the Iowa page PDF (p. {first['leaf']}): ",
             "iiif": f"read on the Archive's leaf {first['leaf']}: "}.get(first["source"], "")
    leads = [x for x in dict.fromkeys(LEADS.get(r["basis"], "the flat-topped 3 read as 8") for r in rs) if x]
    hows = "; ".join(dict.fromkeys(BASES[r["basis"]] for r in rs))
    votes = ", ".join(r["votes"] for r in rs if r["votes"])
    return f"{where}{' and '.join(leads)}: {hows}" + (f" (votes {votes})" if votes else "")


def realize(conn, readings: list, ledger: list) -> dict:
    """Every written reading against the ledger: {"same": [...], "differ": [...], "new": [...], "lost": [...],
    "moved": [...]}. A ledger row holding written readings is rebuilt from them and compared (its printed text, its
    marks, its leaf); readings no row holds become new rows, spanned against the entry as the ledger leaves it;
    "lost" are readings no span can hold once, "moved" readings whose word the entry no longer holds there."""
    written = defaultdict(dict)
    for r in readings:
        if r["decision"] == "written":
            written[r["slug"]][int(r["i"])] = r
    rows = defaultdict(list)
    for row in ledger:
        if row["status"] == "confirmed":
            rows[row["slug"]].append(row)
    seen = {s: [(r["read"], r["printed"]) for r in rs] for s, rs in rows.items()}
    out = defaultdict(list)
    for slug, reps in sorted(written.items()):
        got = conn.execute("SELECT entry_text FROM entries WHERE slug = ?", (slug,)).fetchone()
        words = entry_words(got[0] if got else "")
        moved = [i for i, r in reps.items() if i >= len(words) or words[i] != r["stored"]]
        if moved:
            out["moved"] += [(slug, i) for i in moved]
            continue
        rep = {i: r["read_as"] for i, r in reps.items()}
        held = set()
        for row in rows.get(slug, []):
            for a in find_span(words, row["read"]):
                b = a + len(row["read"].split(" "))
                inside = sorted(i for i in rep if a <= i < b)
                if inside:
                    held.update(inside)
                    printed, pence = printed_of(words, rep, a, b, inside[0])
                    want = dict(printed=printed, marks=marks_text(pence), leaf=reps[inside[0]]["leaf"])
                    have = {k: row[k] for k in want}
                    out["same" if want == have else "differ"].append((slug, row["read"], have, want))
                    break
        todo = sorted(set(rep) - held)
        if not todo:
            continue
        text = wmp.as_printed(slug, " ".join(words), seen)
        spans, lost = sum_spans(words, todo, text)
        out["lost"] += [(slug, i) for i in lost]
        for a, b, idx in spans:
            read = " ".join(words[a:b])
            if text.count(read) != 1:
                out["lost"] += [(slug, i) for i in idx]
                continue
            printed, pence = printed_of(words, rep, a, b, idx[0])
            first = reps[idx[0]]
            out["new"].append(dict(slug=slug, leaf=first["leaf"], read=read, printed=printed,
                                   marks=marks_text(pence), status="confirmed",
                                   decided_by=f"{first['reader']}, glyph readings {first['date']}",
                                   note=note_of([reps[i] for i in idx])))
    return out


def write(args) -> int:
    """Rebuild every ledger row the written readings hold and compare; with --check, report and stop there;
    without, append the rows for readings no row holds yet, each landing when the ledger is applied in order."""
    readings = read_readings(args.readings)
    bad = [r for r in readings if r["decision"] not in DECISIONS
           or (r["decision"] == "written" and r["basis"] not in BASES)]
    if bad:
        print("REFUSED: a reading's decision or basis is not one of", DECISIONS, sorted(BASES), bad[:3])
        return 2
    with open(args.ledger, newline="", encoding="utf-8") as fh:
        ledger = list(csv.DictReader(fh))
        fields = list(ledger[0])
    conn = connect(args.db, readonly=True)
    got = realize(conn, readings, ledger)
    written = sum(r["decision"] == "written" for r in readings)
    print(f"{len(readings):,} readings, {written:,} written: {len(got['same']):,} ledger rows rebuilt the same, "
          f"{len(got['differ']):,} otherwise, {len(got['new']):,} to add, {len(got['lost']):,} readings no span "
          f"holds once, {len(got['moved']):,} whose word the entry no longer holds")
    for slug, read, have, want in got["differ"][:20]:
        print(f"  DIFFERS {slug} {read!r}: the ledger {have}, the readings {want}")
    for what in ("lost", "moved"):
        for slug, i in got[what][:20]:
            print(f"  {what.upper()} {slug} word {i}")
    if args.check:
        return 1 if any(got[k] for k in ("differ", "new", "lost", "moved")) else 0
    if any(got[k] for k in ("differ", "lost", "moved")):
        print("REFUSED: nothing written while the ledger and the readings disagree")
        return 1
    trial = ledger + got["new"]
    seen = defaultdict(list)
    for row in trial:
        if row["status"] == "confirmed":
            seen[row["slug"]].append((row["read"], row["printed"]))
    for row in got["new"]:
        text = conn.execute("SELECT entry_text FROM entries WHERE slug = ?", (row["slug"],)).fetchone()[0]
        if row["printed"] not in wmp.as_printed(row["slug"], text, dict(seen)):
            print("REFUSED: a row does not land when the ledger is applied in order:", row["slug"], row["read"])
            return 1
    with open(args.ledger, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(trial)
    print(f"written: {len(got['new']):,} rows; the ledger holds {len(trial):,}")
    return 0


def around(img: np.ndarray, box: tuple | None, height: int = 120, right: int = 3) -> Image.Image:
    """A word with three of its heights before it and `right` after, half a height above and below, `height` pixels
    high; the whole image where the word is not placed in it."""
    im = Image.fromarray(img)
    if box is not None:
        x, y, w, h = box
        im = im.crop((max(0, x - 3 * h), max(0, y - h // 2), min(im.width, x + w + right * h),
                      min(im.height, y + h + h // 2)))
    return im.resize((max(1, im.width * height // max(1, im.height)), height), Image.LANCZOS)


def ledger_readings(conn, ledger: list, decided_by: list) -> list:
    """Ledger rows as readings to be shown: each row's first word holding a figure, found where its `read` stands in
    the entry's text (a row read before 21 November may begin or end within a word: "...8300 marks" where the text
    has "marks,"). Rows whose `read` the text no longer holds are kept, with no word, and say so when shown."""
    out = []
    for row in ledger:
        if row["status"] != "confirmed" or (decided_by and not any(d in row["decided_by"] for d in decided_by)):
            continue
        got = conn.execute("SELECT entry_text FROM entries WHERE slug = ?", (row["slug"],)).fetchone()
        joined = " ".join(entry_words(got[0] if got else ""))
        pos, first = joined.find(row["read"]), re.search(r"\d", row["read"])
        i = joined[:pos + first.start()].count(" ") if pos >= 0 and first else -1
        r = {f: "" for f in READING_FIELDS}
        r.update(slug=row["slug"], i=str(i), stored=row["read"], read_as=row["printed"], decision="ledger",
                 basis=row["decided_by"], source="", leaf=row["leaf"])
        out.append(r)
    return out


def flag_reading(f: dict) -> dict:
    """A score's flag shown as a reading not yet made: the word, what the test reads it as, its votes, and whether its
    sum is impossible as read."""
    r = {k: "" for k in READING_FIELDS}
    r.update(slug=f["slug"], i=f["i"], stored=f["word"], read_as=f.get("reads", ""), decision="flag",
             basis="impossible as read" if f.get("impossible") else "possible as read", votes=f.get("votes", ""))
    return r


def sheets(args) -> int:
    """The crop behind every selected reading, labelled with what was read and how, ten to a sheet, and an index
    of where each crop is on its scan, so any reading can be looked at again. With --from-ledger, the ledger's rows
    themselves, shown at their first figure with the whole sum to its right."""
    from PIL import ImageDraw
    if args.flags:
        with open(args.flags, newline="", encoding="utf-8") as fh:
            rows = [flag_reading(f) for f in csv.DictReader(fh) if not args.slug or f["slug"] in args.slug]
    elif args.from_ledger:
        with open(args.ledger, newline="", encoding="utf-8") as fh:
            rows = [r for r in ledger_readings(connect(args.db, readonly=True), list(csv.DictReader(fh)),
                                               args.decided_by) if not args.slug or r["slug"] in args.slug]
    else:
        rows = [r for r in read_readings(args.readings)
                if (not args.slug or r["slug"] in args.slug)
                and (not args.decision or r["decision"] in args.decision)
                and (not args.basis or r["basis"] in args.basis) and (not args.date or r["date"] in args.date)]
    os.makedirs(args.out, exist_ok=True)
    args.crops = args.crops or os.path.join(args.out, "windows")
    conn = connect(args.db, readonly=True)
    tiles, index = [], []
    for n, r in enumerate(rows, 1):
        e = conn.execute("SELECT e.entry_text, e.leaf, v.volume_code FROM entries e JOIN volumes v"
                         " ON v.id = e.volume_id WHERE e.slug = ?", (r["slug"],)).fetchone()
        i = int(r["i"])
        got = (find_in_scan(args, r["slug"], e[0], e[1], e[2], i) if e and i >= 0
               else "no entry" if not e else "the text no longer holds the row's read")
        shown, right = "the word", (12 if r["decision"] == "ledger" else 3)
        if isinstance(got, str) and e and r["decision"] == "ledger" and i >= 0:
            toks = r["stored"].split(" ")              # a ledger row: its other figures, in turn
            k0 = next(k for k, t in enumerate(toks) if re.search(r"\d", t))
            for k in (k for k, t in enumerate(toks) if k > k0 and re.search(r"\d", t)):
                back = find_in_scan(args, r["slug"], e[0], e[1], e[2], i - k0 + k)
                if not isinstance(back, str):
                    got, shown = back, f"the row's crop, at its word {i - k0 + k}"
                    break
        if isinstance(got, str) and e and r["basis"] == "eye-rest":
            for j in (i - 1, i - 2, i - 3):         # the rest of a sum was read on its first word's crop
                back = find_in_scan(args, r["slug"], e[0], e[1], e[2], j) if j >= 0 else "none"
                if not isinstance(back, str):
                    got, shown, right = back, f"the sum's crop, at word {j}", 12
                    break
        row = {k: r[k] for k in ("slug", "i", "stored", "read_as", "decision", "basis", "eye", "votes")}
        if isinstance(got, str):
            index.append(dict(n=n, **row, source="", ident="", leaf="", box="", image="", shown=got))
            continue
        img, box, source, ident, leaf, path = got
        index.append(dict(n=n, **row, source=source, ident=ident, leaf=leaf,
                          box="" if box is None else ",".join(map(str, box)), image=path,
                          shown=shown if box is not None else "its window: the word not placed in it"))
        tiles.append((around(img, box, right=right),
                      f"{n}. {r['stored']} read {r['read_as']} | {r['decision']}, {r['basis']}"
                      f" | eye {r['eye'] or '-'} | votes {r['votes'] or '-'} | {r['slug']}"))
    for s in range(0, len(tiles), 10):
        part = tiles[s:s + 10]
        sheet = Image.new("L", (max(900, max(t.width for t, _ in part)), 138 * len(part)), 255)
        d = ImageDraw.Draw(sheet)
        for k, (t, label) in enumerate(part):
            d.text((4, k * 138 + 2), label, fill=0)
            sheet.paste(t, (0, k * 138 + 16))
        sheet.save(os.path.join(args.out, f"sheet_{s // 10 + 1:03d}.png"))
    with open(os.path.join(args.out, "index.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(index[0]) if index else ["n"])
        w.writeheader()
        w.writerows(index)
    shown = Counter(x["shown"] for x in index)
    print(f"{len(rows):,} readings: " + ", ".join(f"{v:,} {k}" for k, v in shown.most_common())
          + f" -> {(len(tiles) + 9) // 10} sheets in {args.out}")
    return 0


def audit(args) -> int:
    """Every flag the glyph test raises, against the readings: the decision each reading records, and the flags no
    reading accounts for (exit 1 while any is)."""
    readings = {(r["slug"], r["i"]): r for r in read_readings(args.readings)}
    with open(args.flags, newline="", encoding="utf-8") as fh:
        flags = list(csv.DictReader(fh))
    fate, missing = Counter(), []
    for f in flags:
        r = readings.get((f["slug"], f["i"]))
        if r is None:
            missing.append(f)
        else:
            fate[f"{r['decision']} ({r['basis']})"] += 1
    print(f"{len(flags):,} flags: " + ", ".join(f"{v:,} {k}" for k, v in fate.most_common())
          + f"; {len(missing):,} no reading accounts for")
    for f in missing[:20]:
        print(f"  UNREAD {f['slug']} word {f['i']} {f['word']!r} votes {f['votes']} | {f['context']}")
    return 1 if missing else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("db")
    b.add_argument("--cache", required=True)
    b.add_argument("--out", default=GLYPHS)
    b.add_argument("--figures", default=FIGURES, help="where every labelled figure and fraction glyph goes")
    b.add_argument("--jobs", type=int, default=4)
    c = sub.add_parser("check")
    c.add_argument("--glyphs", default=GLYPHS)
    c.add_argument("--fractions", action="store_true", help="the fraction test's held-out score, not the flat 3's")
    c.add_argument("--figures", default=FIGURES)
    s = sub.add_parser("score")
    s.add_argument("db")
    s.add_argument("--cache", required=True)
    s.add_argument("--glyphs", default=GLYPHS)
    s.add_argument("--prior", help="the full corpus, whose REF text says which printed form is commoner")
    s.add_argument("--out", default=None, help=f"default {os.path.relpath(OUT, ROOT)}, or with --fractions"
                                                 f" {os.path.relpath(FRACTION_FLAGS, ROOT)}")
    s.add_argument("--fractions", action="store_true", help="ask every place a printed fraction may stand")
    s.add_argument("--figures", default=FIGURES)
    s.add_argument("--no-iowa", action="store_true",
                   help="leave the Iowa route out (each word's page is rendered and read again, about a second a word)")
    s.add_argument("--pdfs", default=IOWA_PDFS, help="the Iowa page PDFs, a directory a volume")
    s.add_argument("--texts", default=IOWA_TEXTS, help="the Iowa volumes' texts, iowa_<vol>.txt")
    s.add_argument("--crops", default=CROPS, help="where an Iowa word's window is rendered")
    s.add_argument("--only", nargs="*", default=[], help="score only these identifiers' sums")
    s.add_argument("--djvu", default=DJVU, help="the Archive's <identifier>_djvu.xml files")
    s.add_argument("--iiif", default=IIIF_CROPS, help="the crops `fetch` took from the image service")
    s.add_argument("--jobs", type=int, default=4)
    f = sub.add_parser("fetch", help="the djvu text and the word crops the Archive route needs, paced")
    f.add_argument("db")
    f.add_argument("--cache", required=True)
    f.add_argument("--djvu", default=DJVU)
    f.add_argument("--iiif", default=IIIF_CROPS)
    f.add_argument("--only", nargs="*", default=[])
    f.add_argument("--word", action="append", default=[], metavar="SLUG:I",
                   help="one word of an entry, whatever it holds, in place of the priced sums' 8s")
    w = sub.add_parser("write", help="rebuild the ledger rows the readings hold; append those it does not")
    w.add_argument("db")
    w.add_argument("--readings", default=READINGS)
    w.add_argument("--ledger", default=wmp.SEEN)
    w.add_argument("--check", action="store_true", help="compare only: exit 1 on any difference or row to add")
    v = sub.add_parser("sheets", help="the crop behind every selected reading, labelled")
    v.add_argument("db")
    v.add_argument("--out", required=True)
    v.add_argument("--cache", required=True)
    v.add_argument("--pdfs", default=IOWA_PDFS)
    v.add_argument("--texts", default=IOWA_TEXTS)
    v.add_argument("--crops", default="", help="where an Iowa window is rendered (default: OUT/windows)")
    v.add_argument("--djvu", default=DJVU)
    v.add_argument("--iiif", default=IIIF_CROPS)
    v.add_argument("--readings", default=READINGS)
    v.add_argument("--slug", nargs="*", default=[])
    v.add_argument("--decision", nargs="*", default=[])
    v.add_argument("--basis", nargs="*", default=[])
    v.add_argument("--date", nargs="*", default=[])
    v.add_argument("--from-ledger", action="store_true", help="show the ledger's rows rather than the readings")
    v.add_argument("--ledger", default=wmp.SEEN)
    v.add_argument("--decided-by", nargs="*", default=[], help="with --from-ledger: rows whose decided_by holds one")
    v.add_argument("--flags", default="", help="show a score's flags (a CSV `score` wrote) rather than the readings")
    u = sub.add_parser("audit", help="every flag of a score against the readings")
    u.add_argument("--flags", default=OUT)
    u.add_argument("--readings", default=READINGS)
    a = ap.parse_args(argv)
    if a.cmd == "build":
        build(a.db, a.cache, a.out, a.jobs, a.figures)
    elif a.cmd == "check":
        check_fractions(a.figures) if a.fractions else check(a.glyphs)
    elif a.cmd == "score":
        score(a)
    elif a.cmd == "fetch":
        return fetch(a)
    elif a.cmd == "write":
        return write(a)
    elif a.cmd == "sheets":
        return sheets(a)
    else:
        return audit(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
