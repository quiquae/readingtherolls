"""Re-OCR a public-domain IA volume with Tesseract 5 — the modern-engine quality
front end.

IA's stored OCR is ~2010-era ABBYY that mangles this typeface's italics/ligatures
('Kicholas' for Nicholas, garbled '[Fœdera.]'). Tesseract 5 (2021 LSTM) is
markedly better on the same pages. This downloads each page image, runs Tesseract
to TSV (word text + bounding box), and feeds the SAME coordinate core as the DjVu
parser (etl.aalt.parse_djvu._parse_pages) — so the marginal date/place column is
separated and the printed page number tracked, but on cleaner glyphs.

Resumable and cached: page images and per-page TSV are kept, so re-runs are free.
Slow (Tesseract runs on CPU/GPU per page) — use --max-pages to sample, or run a
whole volume in the background. Requires the `tesseract` binary (brew install
tesseract) and network (via curl, which works where this machine's Python SSL
does not).

    python3 -m etl.aalt.ocr_tesseract calendarofpatent01grea --reign edw1 \\
        --max-pages 20 --out /tmp/tess --sample 3
"""
from __future__ import annotations

# The recognition model. Was hardcoded "eng", which is wrong for the three
# Latin volumes: Rotuli Litterarum Clausarum and Rotuli Chartarum are Record
# Commission editions in abbreviated medieval Latin. Measured on
# rotulichartarumi00grea leaf 100, scored against that volume's own vocabulary
# (5,087 words seen 5+ times):
#
#     eng       1329 tokens, 63.2% known
#     lat       1191 tokens, 64.1% known
#     lat+eng   1232 tokens, 67.0% known   <- best
#
# lat+eng wins by 3.8 points, and that understates it: the reference vocabulary
# is built from the EXISTING damaged OCR, so a model is rewarded for
# reproducing the old errors, which favours eng. `lat` alone recovers fewer
# tokens; eng alone is loosest. Install models with
# tessdata_best/<lang>.traineddata into /opt/homebrew/share/tessdata.
LANG = "eng"

import argparse
import glob
import json
import multiprocessing as mp
import os
import re
import subprocess
import sys

from etl.net import curl_to_file, user_agent
from etl.urls import ia_download, ia_metadata
from .parse_djvu import _parse_pages, _parse_pages_ipm, detect_reign_pages

# Mean word confidence below this marks an entry "⚑ needs review" — the ONE
# home for that policy number (entry badges, volume summaries, the audit
# report all import it; the reader sees the words, the number stays in hover).
OCR_REVIEW_THRESHOLD = 85

UA = user_agent("tesseract")


def _curl(url: str, dest: str, timeout: int = 90) -> bool:
    """IA download via the shared fetcher (exit-code checked, partials removed)."""
    return curl_to_file(url, dest, timeout=timeout, ua=UA)


def pages_from_item_files(identifier: str, cache_dir: str, meta: dict) -> int:
    """The page count READ OFF a file the item carries, for items with no
    `imagecount` field at all.

    Some items simply do not have the field. Measured 25 November, four of the
    six diplomatic Latin volumes: `india.history.resource.90774`, `...90775`,
    `...90772` and `rotuli-litterarum-clausarum-vol-1` answer in full with no
    `imagecount`, so a count asked of that field alone is 0 forever and the
    volume reads exactly like one nobody scanned. Each carries a `Page Numbers
    JSON` whose page list and whose `Scandata` agree exactly: 854, 850, 630 and
    847 pages. The file's NAME is taken from the item's own file list, never
    built from the identifier (see `jp2_zip_name`)."""
    files = {f.get("format"): f.get("name") for f in (meta.get("files") or [])}
    name = files.get("Page Numbers JSON")
    if not name:
        return 0
    dest = os.path.join(cache_dir, f"{identifier}_page_numbers.json")
    if not (os.path.exists(dest) and os.path.getsize(dest) > 2):
        if not _curl(ia_download(identifier, name), dest, 60):
            return 0
    try:
        d = json.load(open(dest, encoding="utf-8"))
    except Exception:
        return 0
    pages = d.get("pages")
    if isinstance(pages, list) and pages:
        return len(pages)
    try:
        return int(d.get("imagecount") or 0)
    except (TypeError, ValueError):
        return 0


def image_count(identifier: str, cache_dir: str, retries: int = 4) -> int:
    """Page count from IA metadata, robust to a degraded IA: a transient outage can
    return HTTP 200 with the `imagecount` field MISSING. The old code cached that empty
    response and every re-run then read 0 and skipped the whole volume (the outage stuck
    a volume at "no images"). Now: never trust a zero-count response — drop that cache and
    retry with backoff, so a hiccup self-heals once IA recovers.

    A MISSING field and a DEGRADED RESPONSE are different faults, and retrying
    only cures the second. An item that answers in full and has no `imagecount`
    is told apart by its `files` list — present means the Archive answered, so
    the count is read off a file the item carries (`pages_from_item_files`)
    rather than retried four times and given up on."""
    import time
    meta = os.path.join(cache_dir, f"{identifier}_meta.json")
    for attempt in range(retries):
        if not (os.path.exists(meta) and os.path.getsize(meta) > 100):
            _curl(ia_metadata(identifier), meta, 40)
        d = {}
        try:
            d = json.load(open(meta, encoding="utf-8"))
            ic = int(d.get("metadata", {}).get("imagecount") or 0)
        except Exception:
            ic = 0
        if ic > 0:
            return ic
        if d.get("files"):          # IA answered in full; the field is just absent
            n = pages_from_item_files(identifier, cache_dir, d)
            if n > 0:
                return n
        try:                                  # degraded/empty response — do not keep it
            os.remove(meta)
        except OSError:
            pass
        if attempt < retries - 1:
            time.sleep(3 * (attempt + 1))
    return 0


def jp2_zip_name(identifier: str) -> str | None:
    """The item's page-image zip, ASKED FOR BY FORMAT rather than guessed.

    `{identifier}_jp2.zip` is the usual name and is wrong often enough to
    matter: measured 23 November over the 48 volumes with no cached page,
    FIFTEEN of them (45,277 entries) have the zip under another name, and
    the biggest is the largest Latin volume in the corpus --

        rotuli-litterarum-clausarum-vol-1
          -> Rotuli_Litterarum_Clausarum_Vol1_jp2.zip   (named for the title)
        india.history.resource.74663
          -> 74663_jp2.zip                              (identifier truncated)

    Those items hold their pages and the fetch could not see them, so the
    volumes were never re-read and nothing said why: `image_count` returns 0
    where the item also lacks `imagecount`, and the run prints "[skip] no
    imagecount" as though the scan were missing.

    Returns None where the item has no such zip at all (2 volumes, both
    Google scans) or cannot be reached (19, which are local-source only).
    """
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(ia_metadata(identifier), timeout=60) as r:
            files = json.load(r).get("files", [])
    except Exception:
        return None
    for f in files:
        if f.get("format") == "Single Page Processed JP2 ZIP":
            return f.get("name")
    return None


def bulk_dir(identifier: str, cache_dir: str) -> str | None:
    """Download the whole-volume JP2 zip ONCE and extract it, instead of 800+ per-page
    requests (each of which IA answers with a 302 redirect, so per-page is latency-bound).
    Returns the dir of extracted .jp2 pages, or None so the caller falls back to per-leaf."""
    import glob, zipfile
    # THE DIRECTORY IS THE ZIP'S, NOT THE IDENTIFIER'S. 23 November fixed the
    # download name and left this guessing: `Rotuli_Litterarum_Clausarum_Vol1_jp2.zip`
    # extracts to its own stem, so looking in `rotuli-litterarum-clausarum-vol-1_jp2`
    # found nothing, the `finally` below deleted the zip, and every re-run
    # downloaded the whole volume again and threw it away -- silently, for the
    # 15 volumes (45,277 entries) the rename fix was written to rescue.
    def _dir_with_pages(*names):
        for n in names:
            if n and os.path.isdir(n) and glob.glob(os.path.join(n, "*.jp2")):
                return n
        return None
    guess = os.path.join(cache_dir, f"{identifier}_jp2")
    name = None
    if not _dir_with_pages(guess):
        name = jp2_zip_name(identifier)
    stem = os.path.join(cache_dir, name[:-4]) if name and name.endswith(".zip") else None
    here = _dir_with_pages(guess, stem)
    if here:
        return here
    zp = os.path.join(cache_dir, f"{identifier}_jp2.zip")
    if not (os.path.exists(zp) and os.path.getsize(zp) > 200000):
        if not name or not _curl(ia_download(identifier, name), zp, 1200):
            return None
    try:
        with zipfile.ZipFile(zp) as z:
            # ask the zip where it puts its pages rather than assuming
            tops = {m.split("/")[0] for m in z.namelist() if m.lower().endswith(".jp2")}
            z.extractall(cache_dir)
    except Exception:
        return None
    finally:
        try: os.remove(zp)              # keep only the extracted pages
        except OSError: pass
    return _dir_with_pages(*[os.path.join(cache_dir, t) for t in sorted(tops)],
                           guess, stem)


def _bulk_page_jpg(bd: str, identifier: str, leaf: int, cache_dir: str) -> str | None:
    """A tesseract-ready jpg for leaf N from the extracted bundle: find its .jp2 and
    convert+downscale to a web-sized jpg with sips (macOS, built in). Cached. None if absent."""
    import glob
    jpg = os.path.join(cache_dir, f"{identifier}_leaf{leaf}.jpg")
    if os.path.exists(jpg) and os.path.getsize(jpg) > 500:
        return jpg
    jp2 = os.path.join(bd, f"{identifier}_{leaf:04d}.jp2")
    if not os.path.exists(jp2):
        # THE MEMBER IS NUMBERED, THE STEM IS NOT THE IDENTIFIER. A renamed zip
        # names its pages for the zip -- `Rotuli_Litterarum_Clausarum_Vol1_0332.jp2`
        # -- so the guess above never matched and `imgs[leaf]` indexed a list
        # numbered on another scheme: leaf N was OCR'd from a DIFFERENT page and
        # the entry cited the wrong scan, with nothing saying so. Match the
        # number the member carries.
        import re as _re
        want = f"{leaf:04d}"
        by_number = [f for f in sorted(glob.glob(os.path.join(bd, "*.jp2")))
                     if (m := _re.search(r"(\d+)\.jp2$", f)) and m.group(1) == want]
        if by_number:
            jp2 = by_number[0]
        else:
            return None
    try:
        r = subprocess.run(["sips", "-Z", "2200", "-s", "format", "jpeg", jp2, "--out", jpg],
                           capture_output=True, timeout=60)
        return jpg if (r.returncode == 0 and os.path.exists(jpg) and os.path.getsize(jpg) > 500) else None
    except Exception:
        return None


def page_map(identifier: str, cache_dir: str) -> dict:
    """{leaf number -> printed page number} from IA's Page Numbers JSON, so each
    re-OCR'd page can cite its honest printed page even though we OCR per leaf."""
    pn = os.path.join(cache_dir, f"{identifier}_page_numbers.json")
    if not (os.path.exists(pn) and os.path.getsize(pn) > 50):
        _curl(ia_download(identifier, f"{identifier}_page_numbers.json"), pn, 40)
    out: dict[int, int] = {}
    try:
        for p in json.load(open(pn, encoding="utf-8")).get("pages", []):
            if p.get("leafNum") is not None and str(p.get("pageNumber") or "").isdigit():
                out[int(p["leafNum"])] = int(p["pageNumber"])
    except Exception:
        pass
    return out


def tsv_to_page(tsv_text: str, tops: bool = False,
                boxes: bool = False) -> list:
    """Tesseract TSV -> a page: list of lines, each a list of (left_x, text, conf).
    The per-word confidence (0-100) is carried through for the certainty triage.

    `tops=True` adds each word's top and height -- (left_x, text, conf, top,
    height) -- for `parse_djvu._parse_pages(by_position=True)`, which reads a
    page's lines in the order they are printed. Off by default, because five
    readers take the three-element shape, and ingest and every repair's page
    witness read a page in Tesseract's order.

    `boxes=True` adds each word's width after its top and height -- (left_x,
    text, conf, top, height, width) -- for `parse_djvu._parse_pages(...,
    keep_margin=True)`, which finds a page's gutter off the words' boxes and
    needs to know where each word ENDS. The TSV has always held the width;
    every other reader drops it."""
    lines: dict[tuple, list] = {}
    order: list[tuple] = []
    for row in tsv_text.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5":            # level 5 == word
            continue
        text = c[11].strip()
        if not text:
            continue
        key = (int(c[2]), int(c[3]), int(c[4]))    # block, par, line
        if key not in lines:
            lines[key] = []
            order.append(key)
        try:
            conf = float(c[10])
        except ValueError:
            conf = None
        word = (int(c[6]), text, conf if conf is None or conf >= 0 else None)
        lines[key].append(word + ((int(c[7]), int(c[9])) if tops or boxes
                                  else ()) + ((int(c[8]),) if boxes else ()))
    return [sorted(lines[k], key=lambda w: w[0]) for k in order]


def tsv_path(identifier: str, leaf: int, cache_dir: str,
             lang: str = "eng") -> str:
    """Where a leaf's Tesseract TSV lives. One builder, because three call
    sites used to assemble this name themselves.

    KEYED BY MODEL, because the cache made `--lang` a no-op. On 19 November
    this volume was re-read with the fine-tuned `rolls` model and produced a
    file BYTE-IDENTICAL to September's `eng` proposal: the cached TSV was
    reused and the new model never saw a pixel. Measured that way, a model
    that cuts character error by 64% looks like no change at all.

    `eng` keeps the original name, so the existing cache -- hundreds of
    volumes, hours of OCR -- stays valid and every other reader of it
    (etl.twinlines, etl.collapsedday) is
    unaffected. Any other model gets its own file.
    """
    tail = "" if lang == "eng" else f".{lang}"
    return os.path.join(cache_dir, f"{identifier}_leaf{leaf}{tail}.tsv")


def tsv_glob_re(lang: str = "eng") -> str:
    """The leaf-number pattern for `tsv_path`'s own glob, per model."""
    tail = "" if lang == "eng" else re.escape(f".{lang}")
    return r"_leaf(\d+)" + tail + r"\.tsv$"


def cached_pages(identifier: str, cache_dir: str,
                 tops: bool = False, boxes: bool = False) -> list | None:
    """A volume's pages exactly as the cache holds them, for READING BACK.

    -> [(lines, None, leaf), ...] in leaf order, the shape `ocr_volume` hands
    `parse_djvu._parse_pages`, or None when the cache holds no leaf of this
    volume at all. A leaf with no TSV is an empty page.

    `ocr_volume(offline=True)` is not the same thing, and the difference is
    the point: its loader, `_page_tsv`, falls through to Tesseract, a border
    crop or a download whenever a leaf is thin or missing, and the crop
    rewrites the cached TSV in place. A caller consulting the page as a
    WITNESS -- `etl.regnalmisread` asks what year a page prints -- must not
    be able to manufacture the evidence it is consulting. So this reads what
    is there, writes nothing, and fetches nothing. The TSV on disk is the
    read the volume was parsed from: a successful crop was written back over
    it as "THE read for this leaf". The page number is left to the parser's
    own running-head reading, because `page_map` fetches when its file is
    missing, and a witness has no use for it. `tops` and `boxes` are
    `tsv_to_page`'s."""
    leaves = [int(m.group(1))
              for f in glob.glob(tsv_path(identifier, "*", cache_dir, LANG))
              if (m := re.search(tsv_glob_re(LANG), f))]
    if not leaves:
        return None
    pages = []
    for leaf in range(max(leaves) + 1):
        p = tsv_path(identifier, leaf, cache_dir, LANG)
        text = _read_tsv(p) if os.path.exists(p) else ""
        pages.append((tsv_to_page(text, tops, boxes) if text else [], None,
                      leaf))
    return pages


def leaves_with_text(identifier: str, cache_dir: str) -> int:
    """How many leaves Tesseract actually produced WORDS for.

    The denominator for the zero-entry guard in main(): if this is high and
    the parsed entry count is zero, the OCR worked and the PARSER failed.

    Words, not bytes. An earlier version of this counted files over 40 bytes,
    and `_tsv_words` exists because that is not the same question: Tesseract
    writes a header and a couple of empty rows when it reads nothing, which is
    241 bytes and sails past any size check. A byte test here would have
    reported 766 leaves of text for a volume that held none.
    """
    n = 0
    for f in glob.glob(tsv_path(identifier, "*", cache_dir, LANG)):
        try:
            if _tsv_words(_read_tsv(f)) >= 40:
                n += 1
        except OSError:
            continue              # an evicted iCloud file is not a verdict
    return n


def _is_a_jpeg(path: str) -> bool:
    """A file is a page image only if it starts like one.

    The size check this replaces was `> 500 bytes`, and the Internet Archive
    answers a withdrawn item with a 4,868-byte HTML page reading "Item not
    available ... due to issues with the item's content". That sailed through,
    was cached under a .jpg name, and Tesseract read it and produced nothing.

    4,981 such files are in the cache across 14 volumes, and six of those
    volumes are 100% dead: calendarofentrie0000unse is 1,010 pages of HTML
    error, bwb_KU-435-818 is 985, closerollssupple0000grea 748. They account
    for 5,050 of the 7,842 pages corpus-wide that produced no words, and no
    amount of re-running will fix them, because the items are gone.

    Checking the magic bytes costs three bytes of read and turns a silent
    nothing into a stated absence.
    """
    try:
        if os.path.getsize(path) <= 500:
            return False
        with open(path, "rb") as fh:
            return fh.read(3) == b"\xff\xd8\xff"
    except OSError:
        return False


def _read_tsv(path: str) -> str:
    """The file at `path`, or "" when the filesystem will not give it up.

    AN UNREADABLE CACHE IS A CACHE MISS, NOT THE END OF THE VOLUME.

    ~/Documents is iCloud Drive, and an evicted file it cannot materialise
    raises

        OSError: [Errno 11] Resource deadlock avoided

    which is not an error about this program. It happened six times in the
    23 September catch-up and killed calendaroflibera01grea after 666 leaves
    -- the whole volume, written nowhere -- because the guard for it existed
    at ONE of the seven places this module reads a TSV and the crash came
    from another. Reading a page again costs one tesseract run; losing a
    volume costs an hour.

    One function, so a new reader cannot be added without it.
    """
    try:
        return open(path, encoding="utf-8", errors="replace").read()
    except OSError as exc:
        print(f"  [cache] {os.path.basename(path)} unreadable"
              f" ({exc.strerror})", flush=True)
        return ""


def _page_tsv(identifier: str, leaf: int, cache_dir: str, bd: str | None = None) -> str | None:
    img = os.path.join(cache_dir, f"{identifier}_leaf{leaf}.jpg")
    tsv = tsv_path(identifier, leaf, cache_dir, LANG)
    if os.path.exists(tsv) and os.path.getsize(tsv) > 40:
        # AN UNREADABLE CACHE IS A CACHE MISS, NOT THE END OF THE VOLUME.
        #
        # The 21 September nightly died here on one file:
        #
        #     OSError: [Errno 11] Resource deadlock avoided
        #
        # which is what ~/Documents being iCloud Drive does when it cannot
        # materialise an evicted file. One unreadable leaf took the whole
        # volume down and the job wrote nothing. The page can always be read
        # again from the JPEG beside it, so falling through costs one
        # tesseract run and loses nothing.
        cached = _read_tsv(tsv)
        # A DEAD TSV IS NOT A CACHED ANSWER. Tesseract writes a header and a
        # couple of empty rows when it reads nothing, which is 241 bytes and
        # sails past a size check, so the 2,792 border-killed pages would be
        # served from cache for ever and the fallback below would never run on
        # the pages it exists for. If the cache holds nothing, re-read it;
        # if the page really is blank the fallback says so and this costs one
        # crop per genuinely empty leaf, once.
        if _tsv_words(cached) >= 40:
            return cached
        if _is_a_jpeg(img):
            better = _tsv_without_the_border(img, tsv[:-4], tsv)
            if better is not None:
                return better
        if cached:
            return cached
        # nothing readable in the cache and no JPEG to crop: fall through and
        # fetch the page rather than returning an empty answer as a result.
    if not _is_a_jpeg(img):
        # prefer the page already extracted from the bulk JP2 zip; else fetch the one page
        got = _bulk_page_jpg(bd, identifier, leaf, cache_dir) if bd else None
        if not got and not _curl(ia_download(identifier, f"page/leaf{leaf}"), img):
            return None
    try:                                           # tesseract writes <base>.tsv
        base = tsv[:-4]
        subprocess.run(["tesseract", img, base, "--psm", "4", "-l", LANG, "tsv"],
                       capture_output=True, timeout=120, check=True)
        text = _read_tsv(tsv) if os.path.exists(tsv) else None
        if text is not None and _tsv_words(text) < 40:
            better = _tsv_without_the_border(img, base, tsv)
            if better is not None:
                return better
        return text
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None


def _tsv_words(tsv_text: str) -> int:
    n = 0
    for i, line in enumerate(tsv_text.splitlines()):
        if i and line.rsplit("\t", 1)[-1].strip():
            n += 1
    return n


# The scan border, which costs two thirds of a volume
# ---------------------------------------------------
# Leaf 201 of calendarentries02offigoog is a full, clean page of Regesta XIX,
# printed page 182, five entries and a legible marginal column. Tesseract
# returns ZERO words for it, at every --psm, at any --dpi, in colour or
# greyscale, thresholded or not, and exits 0 with an empty stderr. Crop ten per
# cent off the left and a little off the other three sides and the same file
# reads 508 words.
#
# What is different about those pages is the scan: the ones that work are
# greyscale with a mean pixel of 237, and the ones that fail are RGB with a
# mean of 132, because a dark border and the edge of the scanning bed are in
# frame. Tesseract's layout analysis takes the border for the page and finds no
# text inside it.
#
# 527 of that volume's 764 leaves produced zero words this way. It reads 33% of
# the volume's text and misses 450 of the 616 printed pages in its own range,
# and it has been reporting "done" while doing so. Sampled over eight of the
# dead leaves, cropping recovered every one, 132 to 516 words each.
#
# A FALLBACK, NOT A DEFAULT, because the coordinates matter. This pipeline
# separates the marginal date and place column by bounding box against a
# volume-level gutter, so moving every box on some pages and not others would
# break the gutter for the whole volume. So the crop runs only where the plain
# read came back nearly empty, and the offset is added back to every `left` and
# `top` before the TSV is returned: the boxes come out in the original image's
# coordinates and the gutter never knows.
#
# Verified not to disturb the pages that already work: leaves 32, 276, 505 and
# 21 read 461, 446, 449 and 495 words plain, and 461, 440, 446 and 495 cropped.
_CROP = (0.10, 0.06, 0.95, 0.92)        # left, top, right, bottom, as fractions


def _tsv_without_the_border(img: str, base: str, tsv: str):
    """Re-read a page with the scan border cropped off, in original coordinates."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        im = Image.open(img).convert("L")
        w, h = im.size
        x0, y0 = int(w * _CROP[0]), int(h * _CROP[1])
        cropped = im.crop((x0, y0, int(w * _CROP[2]), int(h * _CROP[3])))
        tmp_img = base + "_crop.png"
        cropped.save(tmp_img)
        subprocess.run(["tesseract", tmp_img, base + "_crop", "--psm", "4",
                        "-l", LANG, "tsv"],
                       capture_output=True, timeout=120, check=True)
        out = base + "_crop.tsv"
        if not os.path.exists(out):
            return None
        rows = _read_tsv(out).splitlines()
        if not rows:
            return None
        fixed = [rows[0]]
        for line in rows[1:]:
            c = line.split("\t")
            if len(c) >= 8:
                try:                       # left, top back into the full page
                    c[6] = str(int(c[6]) + x0)
                    c[7] = str(int(c[7]) + y0)
                except ValueError:
                    pass
            fixed.append("\t".join(c))
        text = "\n".join(fixed) + "\n"
        if _tsv_words(text) < 40:
            return None                    # genuinely blank; leave the plain read
        with open(tsv, "w", encoding="utf-8") as fh:
            fh.write(text)                 # cache it as THE read for this leaf
        for junk in (tmp_img, out):
            try:
                os.remove(junk)
            except OSError:
                pass
        return text
    except Exception:
        return None


def _prefetch(args):
    """Download + Tesseract one leaf to cache (a picklable pool worker)."""
    identifier, leaf, cache_dir, bd = args
    try:
        _page_tsv(identifier, leaf, cache_dir, bd)
    except Exception:
        pass
    return leaf


def _mean_conf(tsv_text: str) -> float | None:
    """Mean word confidence of one leaf's TSV — the comparable score that
    decides which of two OCR attempts to keep."""
    confs = [w[2] for line in tsv_to_page(tsv_text) for w in line
             if len(w) > 2 and w[2] is not None]
    return (sum(confs) / len(confs)) if confs else None


def _retry_leaf(args):
    """Pool worker: re-OCR one weak leaf under alternative segmentation modes,
    keep whichever TSV scores the higher mean word confidence."""
    identifier, leaf, cache_dir, psms = args
    tsv = os.path.join(cache_dir, f"{identifier}_leaf{leaf}.tsv")
    img = os.path.join(cache_dir, f"{identifier}_leaf{leaf}.jpg")
    try:
        best_text = _read_tsv(tsv)
        best = _mean_conf(best_text) or 0.0
        before = best
        for psm in psms:
            base = f"{tsv[:-4]}_p{psm}"
            try:
                subprocess.run(["tesseract", img, base, "--psm", str(psm),
                                "-l", LANG, "tsv"],
                               capture_output=True, timeout=120, check=True)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                continue
            cand_path = base + ".tsv"
            if not os.path.exists(cand_path):
                continue
            cand_text = _read_tsv(cand_path)
            cand = _mean_conf(cand_text) or 0.0
            if cand > best:
                best, best_text = cand, cand_text
            os.remove(cand_path)
        if best > before:
            with open(tsv, "w", encoding="utf-8") as f:
                f.write(best_text)
        return (leaf, before, best)
    except Exception:
        return (leaf, None, None)


def retry_low_conf(identifier: str, cache_dir: str, threshold: float = 70.0,
                   psms=(6, 3), jobs: int = 4, quiet: bool = False) -> dict:
    """Second-chance OCR for a volume's weakest leaves — the 'rerun the bad
    pages' pass. Every cached leaf whose mean word confidence sits below
    `threshold` is re-OCR'd from its cached page image under alternative
    Tesseract segmentation modes (default column mode --psm 4 misfires on some
    layouts; 6 = uniform block, 3 = full auto), and the highest-confidence TSV
    wins. Purely local (never re-downloads), deterministic, and monotone: a
    leaf's kept confidence can only rise. Re-parse + re-ingest afterwards."""
    weak = []
    leaf = 0
    while True:
        tsv = os.path.join(cache_dir, f"{identifier}_leaf{leaf}.tsv")
        img = os.path.join(cache_dir, f"{identifier}_leaf{leaf}.jpg")
        if not os.path.exists(tsv):
            if leaf > 0:
                break
            leaf += 1
            continue
        if os.path.exists(img) and os.path.getsize(img) > 500:
            try:
                mc = _mean_conf(_read_tsv(tsv))
            except OSError:
                mc = None
            if mc is not None and mc < threshold:
                weak.append(leaf)
        leaf += 1
    stats = {"leaves": leaf, "weak": len(weak), "improved": 0,
             "mean_before": None, "mean_after": None}
    if not weak:
        return stats
    args = [(identifier, l, cache_dir, tuple(psms)) for l in weak]
    if jobs > 1:
        with mp.get_context("fork").Pool(jobs) as pool:
            results = list(pool.imap_unordered(_retry_leaf, args, chunksize=2))
    else:
        results = [_retry_leaf(a) for a in args]
    scored = [(b, a) for _l, b, a in results if b is not None]
    if scored:
        stats["improved"] = sum(1 for b, a in scored if a > b)
        stats["mean_before"] = round(sum(b for b, _ in scored) / len(scored), 1)
        stats["mean_after"] = round(sum(a for _, a in scored) / len(scored), 1)
    if not quiet:
        print(f"  [retry] {identifier}: {stats['weak']} weak leaves, "
              f"{stats['improved']} improved "
              f"({stats['mean_before']} -> {stats['mean_after']})",
              file=sys.stderr)
    return stats


def ocr_volume(identifier: str, reign: str, cache_dir: str, max_pages: int | None = None,
               split: bool = False, quiet: bool = False, jobs: int = 1,
               layout: str = "calendar", offline: bool = False):
    os.makedirs(cache_dir, exist_ok=True)
    if offline:
        # A reparse works strictly from what is cached: no metadata fetch, no
        # bulk zip, no per-leaf downloads. The leaf count is whatever is on
        # disk. (The online path can block for minutes in download backoff
        # when a volume's cache is incomplete, which once wedged a 114-volume
        # reparse on its very first volume.)
        leaves = [int(m.group(1))
                  for f in glob.glob(tsv_path(identifier, "*", cache_dir, LANG))
                  if (m := re.search(tsv_glob_re(LANG), f))]
        if not leaves:
            print(f"  [skip] offline and no cached TSVs for {identifier}",
                  file=sys.stderr)
            return []
        n = max(leaves) + 1
    else:
        n = image_count(identifier, cache_dir)
        if not n:
            # NO imagecount IS NOT NO SCAN. Of the 48 volumes with no cached
            # page, several hold a JP2 zip and state no count, so the run
            # skipped a volume whose pages were sitting there. Ask the zip:
            # it is downloaded once anyway and its pages ARE the count.
            bd = bulk_dir(identifier, cache_dir)
            if bd:
                import glob as _glob
                n = len(_glob.glob(os.path.join(bd, "*.jp2")))
                if n:
                    print(f"  [note] {identifier} states no imagecount;"
                          f" its zip holds {n} pages", file=sys.stderr)
    if not n:
        print(f"  [skip] no pages for {identifier} (no imagecount, no JP2 zip)",
              file=sys.stderr)
        return []
    last = min(n, max_pages) if max_pages else n
    pmap = page_map(identifier, cache_dir)
    # A re-parse from a warm cache must never touch the network: when every leaf
    # already has its TSV, skip the bulk zip (whose re-download once stalled a
    # whole re-parse chain for 20 minutes per volume) and the OCR pool entirely.
    # PRESENCE, not content, and the distinction is the point. This asks "do I
    # need to go to the network for this leaf", which a file on disk answers.
    # Whether the leaf held any WORDS is a different question, asked by
    # `_tsv_words` where it matters, because Tesseract writes a 241-byte header
    # when it reads nothing. An earlier attempt to give both questions one
    # answer would have made a warm cache look empty and re-fetched 800 pages.
    def _tsv_ok(leaf):
        p = tsv_path(identifier, leaf, cache_dir, LANG)
        return os.path.exists(p) and os.path.getsize(p) > 40
    fully_cached = offline or all(_tsv_ok(l) for l in range(last))
    if offline:
        last = max(l for l in range(last) if _tsv_ok(l)) + 1
    # One bulk JP2-zip download instead of 800+ per-page requests (each a 302 redirect):
    # far fewer round-trips = far faster on a latency-bound connection. None -> per-leaf.
    bd = None if fully_cached else bulk_dir(identifier, cache_dir)
    if not quiet:
        print(f"  [bulk] {identifier}: {'zip' if bd else 'per-leaf fallback'}", file=sys.stderr)

    # Phase 1: OCR every leaf in parallel across cores (fills the cache). Tesseract is one
    # page per core, so N cores ~= N-fold speedup. Use a FORK context so macOS's default
    # 'spawn' doesn't re-import (and re-run) the caller's script.
    if jobs > 1 and not fully_cached:
        with mp.get_context("fork").Pool(jobs) as pool:
            for i, _ in enumerate(pool.imap_unordered(
                    _prefetch, [(identifier, l, cache_dir, bd) for l in range(last)],
                    chunksize=4)):
                if not quiet and i % 50 == 0:
                    print(f"  ocr {i}/{last} (x{jobs})", file=sys.stderr)

    # Phase 2: parse in leaf order from the cache (fast; entries span pages).
    page_list = [(tsv_to_page(t) if (t := _page_tsv(identifier, leaf, cache_dir, bd)) else [],
                  pmap.get(leaf), leaf) for leaf in range(last)]
    if bd:                              # reclaim the large extracted JP2s; jpg + tsv stay
        import shutil
        shutil.rmtree(bd, ignore_errors=True)
    if reign == "auto":                          # trust the running heads, not IA metadata
        reign = detect_reign_pages(page_list) or "edw3"
        if not quiet:
            print(f"  [reign] {identifier} -> {reign}", file=sys.stderr)
    if layout == "ipm":                          # numbered-record layout, no date margin
        return _parse_pages_ipm(page_list, identifier, reign, source="ia-tesseract")
    return _parse_pages(page_list, identifier, reign, split, source="ia-tesseract")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="etl.aalt.ocr_tesseract", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lang", default="eng",
                    help="tesseract model, e.g. lat+eng for the Latin volumes")
    ap.add_argument("identifier")
    ap.add_argument("--reign", default="edw3")
    # run() has always branched on layout and parse_djvu has always exposed the
    # flag, but this entry point never did, so every volume was parsed as
    # "calendar". An IPM volume is a numbered-record layout with no date
    # margin, so the calendar parser finds nothing in it: on 18 September the
    # nightly job OCR'd 772 pages of calendarofinquis02lond, wrote 772 TSVs
    # full of words, and reported "0 entries" with no error.
    ap.add_argument("--layout", default="calendar", choices=("calendar", "ipm"),
                    help="ipm for the inquisitions-post-mortem volumes")
    ap.add_argument("--max-pages", type=int, default=None)
    ap.add_argument("--split", action="store_true")
    ap.add_argument("--cache", default="data/aalt/tess_cache")
    ap.add_argument("--out", default=None, help="write entries JSONL here")
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                    help="parallel Tesseract workers (default: cores-1)")
    # A BACKSTOP, not a truncation: it never drops a record, it refuses the
    # whole parse and says so. Zero is the loud failure and is caught without
    # this flag; the quiet one is a volume that returns 12 entries where the
    # corpus already holds 1,505, which no artifact check can see.
    ap.add_argument("--min-entries", type=int, default=None, metavar="N",
                    help="fail (exit 3) if fewer than N entries are parsed")
    ap.add_argument("--retry-below", type=float, default=None, metavar="CONF",
                    help="before parsing, re-OCR cached leaves whose mean word"
                         " confidence is below CONF under alternative --psm"
                         " modes, keeping the best (local only)")
    args = ap.parse_args(argv)
    global LANG
    LANG = args.lang
    if not any(os.access(os.path.join(p, "tesseract"), os.X_OK)
               for p in os.environ.get("PATH", "").split(os.pathsep)):
        print("tesseract binary not found (brew install tesseract)", file=sys.stderr)
        return 2

    if args.retry_below is not None:
        retry_low_conf(args.identifier, args.cache, threshold=args.retry_below,
                       jobs=args.jobs)
    recs = ocr_volume(args.identifier, args.reign, args.cache, args.max_pages,
                      args.split, jobs=args.jobs, layout=args.layout)
    dated = sum(1 for r in recs if r["entry_date"])
    placed = sum(1 for r in recs if r.get("raw_location_text"))
    print(f"{args.identifier} (tesseract): {len(recs)} entries, "
          f"{dated} dated ({100*dated//max(1,len(recs))}%), "
          f"{placed} placed ({100*placed//max(1,len(recs))}%)", file=sys.stderr)
    for r in recs[:args.sample]:
        print(json.dumps({k: r[k] for k in ("raw_date_text", "entry_date",
              "raw_location_text", "page_number", "entry_text")},
              ensure_ascii=False)[:300], file=sys.stderr)

    # THE GUARD. A volume whose leaves are full of words and whose parse
    # yields nothing is a PARSER failure, and this used to exit 0.
    # calendarofinquis02lond did exactly that on 18 September: 772 leaves of
    # text, "0 entries", no error. That was fixed by adding --layout ipm and
    # NOTHING was added to catch the next one, so closerollsofreig02grea
    # repeated it identically on 20 September -- 766 leaves read, 0 entries,
    # exit 0, and the nightly moved on. A layout fix cures one volume; only a
    # check on the outcome cures the class.
    read = leaves_with_text(args.identifier, args.cache)
    reasons = []
    if not recs:
        # Zero is never a successful re-OCR. Which stage failed is worth
        # saying, because the two need opposite repairs: leaves full of words
        # means the PARSER is wrong for this volume (layout, or language),
        # while no leaves at all means the fetch or the engine never ran.
        reasons.append(
            f"{read} leaves held text but the {args.layout} parser returned "
            f"0 entries" if read else
            "0 entries and no leaf held any text: nothing was read at all")
    if args.min_entries is not None and len(recs) < args.min_entries:
        reasons.append(f"{len(recs)} entries is below the floor of "
                       f"{args.min_entries}")

    if args.out:
        # A rejected parse is still written, under a name nothing downstream
        # consumes: the evidence is needed to diagnose it, and the rule on
        # this project is that a reading is marked, never deleted.
        dest = args.out if not reasons else args.out + ".rejected"
        with open(dest, "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"wrote {len(recs)} -> {dest}")
    if reasons:
        for why in reasons:
            print(f"FAILED {args.identifier}: {why}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
