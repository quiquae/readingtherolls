"""OCR a LOCAL PDF (e.g. a HathiTrust "Download whole book" file) through the exact
same coordinate core as the IA scans, so volumes that never reached the Internet
Archive — the Henry V/VI/VII Patent and Close Rolls — can still be added.

Front end only: render each PDF page to an image with PyMuPDF (fitz; no system deps),
run Tesseract to TSV, then hand the pages to parse_djvu._parse_pages unchanged. The
printed page number is read from the running head (a HathiTrust PDF carries no page-
number map), so citations stay honest; the leaf index is the 0-based page order.

Rendered page images are kept in the cache so the facsimile viewer can serve them
same-origin, exactly as it does the IA leaf images.

Deterministic, no text generated: Tesseract reads the scan; we never invent words.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import re
import subprocess
import sys

from etl.aalt.ocr_tesseract import tsv_to_page
from etl.aalt.parse_djvu import _parse_pages, _page_number, detect_reign_pages


def _stem(pdf_path: str) -> str:
    return os.path.splitext(os.path.basename(pdf_path))[0]


def _render_page(pdf_path: str, idx: int, jpg: str, dpi: int = 300) -> bool:
    """Rasterise one PDF page to a JPEG (idempotent — skip if already cached).

    PyMuPDF where it is installed, else poppler's pdftoppm. On 9 November 2026
    neither of this project's interpreters had PyMuPDF, so every page failed
    to render, `page_count` answered 0, and a run reported "0 entries" and
    exited 0 for a book it had never opened."""
    if os.path.exists(jpg) and os.path.getsize(jpg) > 500:
        return True
    try:
        import fitz  # noqa: F401  PyMuPDF
    except ImportError:
        subprocess.run(["pdftoppm", "-jpeg", "-jpegopt", "quality=85", "-r", str(dpi),
                        "-f", str(idx + 1), "-l", str(idx + 1), "-singlefile",
                        pdf_path, jpg[:-4]], capture_output=True, timeout=300)
        return os.path.exists(jpg) and os.path.getsize(jpg) > 500
    try:
        import fitz  # PyMuPDF
        from PIL import Image
        with fitz.open(pdf_path) as doc:
            if idx >= doc.page_count:
                return False
            pix = doc[idx].get_pixmap(dpi=dpi)
            mode = "RGBA" if pix.alpha else "RGB"
            img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
            if mode == "RGBA":
                img = img.convert("RGB")
            img.save(jpg, "JPEG", quality=85)
        return os.path.exists(jpg) and os.path.getsize(jpg) > 500
    except Exception:
        return False


def _page_tsv(pdf_path: str, idx: int, cache_dir: str) -> str | None:
    stem = _stem(pdf_path)
    jpg = os.path.join(cache_dir, f"{stem}_p{idx}.jpg")
    tsv = os.path.join(cache_dir, f"{stem}_p{idx}.tsv")
    if os.path.exists(tsv) and os.path.getsize(tsv) > 40:
        return open(tsv, encoding="utf-8", errors="replace").read()
    if not _render_page(pdf_path, idx, jpg):
        return None
    try:                                           # tesseract writes <base>.tsv
        base = tsv[:-4]
        subprocess.run(["tesseract", jpg, base, "--psm", "4", "-l", "eng", "tsv"],
                       capture_output=True, timeout=120, check=True)
        return open(tsv, encoding="utf-8", errors="replace").read() if os.path.exists(tsv) else None
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None


def _prefetch(args):
    """Render + Tesseract one page to cache (a picklable pool worker)."""
    pdf_path, idx, cache_dir = args
    try:
        _page_tsv(pdf_path, idx, cache_dir)
    except Exception:
        pass
    return idx


def page_count(pdf_path: str) -> int:
    try:
        import fitz
    except ImportError:          # poppler, as _render_page does
        po = subprocess.run(["pdfinfo", pdf_path], capture_output=True, text=True)
        m = re.search(r"^Pages:\s+(\d+)", po.stdout, re.M)
        if not m:
            print(f"  [pdf] cannot open {pdf_path}: {po.stderr.strip()}", file=sys.stderr)
        return int(m.group(1)) if m else 0
    try:
        with fitz.open(pdf_path) as doc:
            return doc.page_count
    except Exception as e:
        print(f"  [pdf] cannot open {pdf_path}: {e}", file=sys.stderr)
        return 0


def ocr_pdf(pdf_path: str, reign: str, cache_dir: str, max_pages: int | None = None,
            split: bool = False, quiet: bool = False, jobs: int = 1):
    """OCR a local PDF end to end; returns the same entry-record dicts as ocr_volume."""
    os.makedirs(cache_dir, exist_ok=True)
    n = page_count(pdf_path)
    if not n:
        return []
    last = min(n, max_pages) if max_pages else n

    # Phase 1: render + Tesseract every page in parallel (fork pool, as ocr_volume).
    if jobs > 1:
        with mp.get_context("fork").Pool(jobs) as pool:
            for i, _ in enumerate(pool.imap_unordered(
                    _prefetch, [(pdf_path, p, cache_dir) for p in range(last)],
                    chunksize=4)):
                if not quiet and i % 50 == 0:
                    print(f"  ocr {i}/{last} (x{jobs})", file=sys.stderr)

    # Phase 2: parse in page order; printed page comes from the running head.
    page_list = []
    for idx in range(last):
        t = _page_tsv(pdf_path, idx, cache_dir)
        page = tsv_to_page(t) if t else []
        page_list.append((page, _page_number(page), idx))

    if reign == "auto":
        reign = detect_reign_pages(page_list) or "edw3"
        if not quiet:
            print(f"  [reign] {_stem(pdf_path)} -> {reign}", file=sys.stderr)
    return _parse_pages(page_list, _stem(pdf_path), reign, split, source="hathitrust-tesseract")


def main(argv=None) -> int:
    import argparse, json
    ap = argparse.ArgumentParser(prog="etl.aalt.ocr_pdf", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf")
    ap.add_argument("--reign", default="auto")
    ap.add_argument("--max-pages", type=int, default=None)
    ap.add_argument("--split", action="store_true")
    ap.add_argument("--cache", default="data/aalt/pdf_cache")
    ap.add_argument("--out", default=None, help="write entries JSONL here")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = ap.parse_args(argv)
    n = page_count(args.pdf)
    if not n:
        print(f"{_stem(args.pdf)}: no pages could be opened", file=sys.stderr)
        return 1
    recs = ocr_pdf(args.pdf, args.reign, args.cache, args.max_pages, args.split, jobs=args.jobs)
    dated = sum(1 for r in recs if r["entry_date"])
    print(f"{_stem(args.pdf)}: {n} pages, {len(recs)} entries, {dated} dated", file=sys.stderr)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
