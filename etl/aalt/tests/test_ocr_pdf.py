"""The local-PDF front end (HathiTrust downloads): render with fitz, OCR, parse via
the shared core. fitz/tesseract are skipped cleanly where unavailable."""
import os
import shutil

import pytest

fitz = pytest.importorskip("fitz")
from etl.aalt import ocr_pdf


def _make_pdf(path, pages=2):
    """A minimal two-column roll page: an UPPERCASE running head, a margin date/place
    column on the left, and the entry body on the right (so the gutter split has work)."""
    doc = fitz.open()
    for _ in range(pages):
        p = doc.new_page(width=612, height=792)
        p.insert_text((72, 46), "1 EDWARD I", fontsize=13)          # running head
        p.insert_text((60, 130), "Nov. 3.", fontsize=12)            # margin date
        p.insert_text((60, 150), "Westminster.", fontsize=12)       # margin place
        p.insert_text((230, 130), "Grant to William de Test of the", fontsize=12)
        p.insert_text((230, 150), "manor of Dale, to hold of the king", fontsize=12)
        p.insert_text((230, 170), "for life. By the king himself.", fontsize=12)
    doc.save(path)
    doc.close()


def test_page_count_and_stem(tmp_path):
    pdf = str(tmp_path / "calclose01hen5.pdf")
    _make_pdf(pdf, pages=3)
    assert ocr_pdf.page_count(pdf) == 3
    assert ocr_pdf._stem(pdf) == "calclose01hen5"


def test_render_page_makes_a_jpg(tmp_path):
    pdf = str(tmp_path / "vol.pdf")
    _make_pdf(pdf, pages=1)
    jpg = str(tmp_path / "out.jpg")
    assert ocr_pdf._render_page(pdf, 0, jpg)
    assert os.path.getsize(jpg) > 500


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract binary not installed")
def test_ocr_pdf_end_to_end(tmp_path):
    # one page keeps the fixture under the 50-word pooling floor, so the core uses its
    # fixed test gutter (a real volume's thousands of words give a crisp pooled one).
    pdf = str(tmp_path / "cal.pdf")
    _make_pdf(pdf, pages=1)
    recs = ocr_pdf.ocr_pdf(pdf, "edw1", str(tmp_path / "cache"), split=False, quiet=True, jobs=1)
    assert isinstance(recs, list) and recs, "expected at least one parsed entry"
    e = recs[0]
    assert e["source"] == "hathitrust-tesseract"
    # 3 Nov., 1 Edward I. He acceded 20 November, so his first regnal
    # year runs 20 Nov 1272 to 19 Nov 1273 and the 3rd of November in
    # it is the SECOND November, 1273. This fixture asserted 1272 and
    # was pinning the accession-month bug in place.
    assert e["entry_date"] == "1273-11-03"          # Nov. 3, 1 Edward I — computed, not invented
    assert e["raw_location_text"] == "Westminster"
    assert "manor" in (e["entry_text"] or "").lower()
