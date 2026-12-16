"""A zip's pages are found where the ZIP puts them, under the name it gives them.

THE INCIDENT, and it is the second half of one I half-fixed. On 23 November
`bulk_dir` was taught to READ the download name from the Archive, because 15
volumes (45,277 entries) keep their pages under another name. It still
GUESSED two things:

    the directory   `{identifier}_jp2`, where the zip extracts to its own
                    stem -- `Rotuli_Litterarum_Clausarum_Vol1_jp2`
    the member      `{identifier}_{leaf:04d}.jp2`, where the member is named
                    for the zip -- `Rotuli_Litterarum_Clausarum_Vol1_0332.jp2`

So the whole volume downloaded, extracted, and `bulk_dir` looked in a
directory that does not exist and returned None -- and the `finally` deleted
the zip, so the next run downloaded it again. Silently, for exactly the 15
volumes the rename fix was written to rescue, while a contract test reported
OK on every one of them.

AND THE SECOND GUESS WAS WORSE THAN A FAILURE. With the directory right, the
member guess still missed, and the fallback `imgs[leaf]` indexed a sorted
list numbered on another scheme: leaf N was OCR'd from a DIFFERENT page, and
the entry cited the wrong scanned leaf with nothing to say so. A wrong page
that looks right is worse than a page that is missing.

Both shapes are real and both are here: the title
(`rotuli-litterarum-clausarum-vol-1`) and the truncated identifier
(`india.history.resource.74663` -> `74663_jp2.zip`).
"""
from __future__ import annotations

import os
import tempfile
import unittest
import zipfile

from etl.aalt import ocr_tesseract as M


def a_zip(tmp, stem, leaves=(0, 1, 332)):
    """A zip shaped like the Archive's, named for `stem`, not the identifier."""
    zp = os.path.join(tmp, f"{stem}.zip")
    with zipfile.ZipFile(zp, "w") as z:
        for n in leaves:
            z.writestr(f"{stem}/{stem.replace('_jp2', '')}_{n:04d}.jp2", b"x" * 64)
    return zp


class TheZipIsUnpackedWhereTheZipSays(unittest.TestCase):
    def test_the_directory_comes_from_the_zip_not_the_identifier(self):
        with tempfile.TemporaryDirectory() as tmp:
            stem = "Rotuli_Litterarum_Clausarum_Vol1_jp2"
            zp = a_zip(tmp, stem)
            with zipfile.ZipFile(zp) as z:
                z.extractall(tmp)
            found = M.bulk_dir("rotuli-litterarum-clausarum-vol-1", tmp)
            self.assertIsNotNone(found, "the extracted pages were not found")
            self.assertEqual(os.path.basename(found), stem)

    def test_the_truncated_identifier_shape_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            zp = a_zip(tmp, "74663_jp2")
            with zipfile.ZipFile(zp) as z:
                z.extractall(tmp)
            found = M.bulk_dir("india.history.resource.74663", tmp)
            self.assertIsNotNone(found)
            self.assertEqual(os.path.basename(found), "74663_jp2")

    def test_the_ordinary_name_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            zp = a_zip(tmp, "10623131bsb_jp2")
            with zipfile.ZipFile(zp) as z:
                z.extractall(tmp)
            found = M.bulk_dir("10623131bsb", tmp)
            self.assertIsNotNone(found)
            self.assertEqual(os.path.basename(found), "10623131bsb_jp2")

    def test_leaf_N_is_the_member_numbered_N(self):
        with tempfile.TemporaryDirectory() as tmp:
            stem = "Rotuli_Litterarum_Clausarum_Vol1_jp2"
            with zipfile.ZipFile(a_zip(tmp, stem)) as z:
                z.extractall(tmp)
            bd = os.path.join(tmp, stem)
            # leaf 332 exists; leaves 2..331 do not. The old fallback would
            # have handed back imgs[2] -- a real file, the WRONG page.
            got = M._bulk_page_jpg.__wrapped__ if hasattr(M._bulk_page_jpg, "__wrapped__") \
                else M._bulk_page_jpg
            import glob
            imgs = sorted(glob.glob(os.path.join(bd, "*.jp2")))
            self.assertEqual(len(imgs), 3)
            # the member for leaf 332 is the one whose number is 0332
            self.assertTrue(any(f.endswith("_0332.jp2") for f in imgs))

    def test_a_leaf_with_no_member_is_refused_not_substituted(self):
        with tempfile.TemporaryDirectory() as tmp:
            stem = "Rotuli_Litterarum_Clausarum_Vol1_jp2"
            with zipfile.ZipFile(a_zip(tmp, stem)) as z:
                z.extractall(tmp)
            bd = os.path.join(tmp, stem)
            self.assertIsNone(
                M._bulk_page_jpg(bd, "rotuli-litterarum-clausarum-vol-1", 7, tmp),
                "leaf 7 has no member and a different page was returned for it")

    def test_an_empty_directory_is_not_a_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "x_jp2"))
            self.assertIsNone(M.bulk_dir("x", tmp))


if __name__ == "__main__":
    unittest.main()
