"""The PDF front end without PyMuPDF.

On 9 November 2026 neither of this project's interpreters had PyMuPDF, so
`ocr_pdf.page_count` answered 0 for every book, a run printed "0 entries" and
exited 0, and `test_ocr_pdf.py` skipped itself, so nothing said so. Poppler
renders the page instead, and a book that cannot be opened is a failure.
"""
import os
import shutil
import sys

import pytest

from etl.aalt import ocr_pdf
from etl.aalt.tests.pdfmaker import minimal_pdf

pytestmark = pytest.mark.skipif(not (shutil.which("pdfinfo") and shutil.which("pdftoppm")),
                                reason="poppler not installed")


@pytest.fixture
def no_pymupdf(monkeypatch):
    monkeypatch.setitem(sys.modules, "fitz", None)     # `import fitz` now raises


def test_pages_are_counted_and_rendered_by_poppler(tmp_path, no_pymupdf):
    pdf = tmp_path / "vol.pdf"
    pdf.write_bytes(minimal_pdf([["1 EDWARD I"], ["Nov. 3."], ["Westminster."]]))
    assert ocr_pdf.page_count(str(pdf)) == 3
    jpg = str(tmp_path / "p1.jpg")
    assert ocr_pdf._render_page(str(pdf), 1, jpg)
    assert os.path.getsize(jpg) > 500


def test_a_book_that_cannot_be_opened_fails(tmp_path, no_pymupdf, capsys):
    bad = tmp_path / "not-a-pdf.pdf"
    bad.write_text("<html>Just a moment...</html>")
    assert ocr_pdf.page_count(str(bad)) == 0
    assert ocr_pdf.main([str(bad), "--cache", str(tmp_path / "c")]) == 1
    assert "no pages could be opened" in capsys.readouterr().err
