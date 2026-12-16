"""A name someone else chose is READ, never constructed.

HER RULE, 24 November 2026: "NEVER guess, always verify."

THE INCIDENT it came from. `etl/aalt/ocr_tesseract.py` guessed three names
the Internet Archive could have told it:

    the zip        `{identifier}_jp2.zip`
    the directory  `{identifier}_jp2`
    the member     `{identifier}_{leaf:04d}.jp2`

Fifteen volumes (45,277 entries) name their zip for the TITLE
(`Rotuli_Litterarum_Clausarum_Vol1_jp2.zip`) or a truncated identifier
(`74663_jp2.zip`). Each guess failed differently and silently: the first
printed "[skip] no imagecount" and exited 0; the second downloaded the whole
volume, extracted it, found nothing and deleted the zip, so every run
re-downloaded it; the third fell back to `imgs[leaf]` and would have OCR'd
leaf N from a DIFFERENT page, citing the wrong scan with nothing saying so.

THE AUDIT, over etl, web and scripts, found three grades and this pins them:

    ocr_tesseract   guessed all three            -> fixed, reads the zip
    web/facsimile   reads the file list          -> correct already
    price_glyphs    reads the djvu, then guesses -> the fallback never fires

MEASURED, and the reason reading is not a nicety: of 34 cached djvu XMLs,
all 34 name a stem and TEN of them differ from the identifier
(`Calendar_of_the_Close_Rolls_Preserved_in` for `CalendarOfCloseRolls_1307-1313`;
one holds literal spaces). A guess would be wrong on 29% of volumes.
"""
from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# A zip member addressed by three repetitions of a stem: the shape of the bug.
TRIPLE = re.compile(r'\{(\w+)\}_jp2\.zip/\{(\w+)\}_jp2/\{(\w+)\}_')


def _sources(*roots):
    for r in roots:
        for d, _, fs in os.walk(os.path.join(ROOT, r)):
            if "__pycache__" in d or os.sep + "tests" in d:
                continue
            for f in fs:
                if f.endswith(".py"):
                    p = os.path.join(d, f)
                    yield os.path.relpath(p, ROOT), open(
                        p, encoding="utf-8", errors="replace").read()


class ANameIsReadNotGuessed(unittest.TestCase):
    def test_a_zip_member_is_built_from_a_stem_that_was_read(self):
        # Every place that builds the triple must take the stem as an
        # argument, not weld the identifier into it.
        for path, src in _sources("etl", "web", "scripts"):
            for m in TRIPLE.finditer(src):
                names = set(m.groups())
                with self.subTest(path=path):
                    self.assertEqual(len(names), 1,
                                     f"{path}: the three parts disagree")
                    self.assertNotIn(
                        names.pop(), {"identifier", "ident"},
                        f"{path}: a zip member built from the identifier."
                        " 10 of 34 items name their scans otherwise")

    def test_bulk_dir_does_not_guess_the_extraction_directory(self):
        src = open(os.path.join(ROOT, "etl/aalt/ocr_tesseract.py"),
                   encoding="utf-8").read()
        i = src.index("def bulk_dir(")
        body = src[i:src.index("\ndef ", i + 1)]
        self.assertIn("namelist()", body,
                      "the extraction directory is not read from the zip")

    def test_the_member_is_matched_by_its_number_not_its_position(self):
        src = open(os.path.join(ROOT, "etl/aalt/ocr_tesseract.py"),
                   encoding="utf-8").read()
        i = src.index("def _bulk_page_jpg(")
        body = src[i:src.index("\ndef ", i + 1)]
        self.assertNotIn("jp2 = imgs[leaf]", body,
                         "a leaf with no member still takes another page's"
                         " image by position, citing the wrong scan")

    def test_the_download_name_is_read_from_the_archive(self):
        src = open(os.path.join(ROOT, "etl/aalt/ocr_tesseract.py"),
                   encoding="utf-8").read()
        self.assertIn("def jp2_zip_name", src)
        self.assertIn("Single Page Processed JP2 ZIP", src,
                      "nothing asks the Archive for the zip by its format")

    def test_the_facsimile_reads_the_stem_rather_than_assuming_it(self):
        src = open(os.path.join(ROOT, "web/facsimile.py"),
                   encoding="utf-8").read()
        self.assertIn("stem_of_files", src,
                      "the reader-facing viewer stopped reading the file list")


if __name__ == "__main__":
    unittest.main()
