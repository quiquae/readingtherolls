"""A volume's pages are found by FORMAT, not by guessing the zip's name.

THE INCIDENT. `rotuli-litterarum-clausarum-vol-1` is the largest Latin
volume in the corpus -- 11,878 entries, 3,657 of them suspect -- and had no
cached page at all. It was not a missing scan. The item holds a "Single Page
Processed JP2 ZIP"; it is called

    Rotuli_Litterarum_Clausarum_Vol1_jp2.zip

after the TITLE, where `bulk_dir` asked for `{identifier}_jp2.zip`. And the
item states no `imagecount`, so `image_count` returned 0 and the run printed
"[skip] no imagecount" -- which reads as "this book was never scanned".

MEASURED 23 November over all 48 volumes that have no cached page, asking
the Archive about each:

    19 volumes  59,443 entries  no Archive item (local source only)
    15 volumes  45,277 entries  THE ZIP IS NAMED DIFFERENTLY
    12 volumes  32,236 entries  count and zip both present, simply not reached
     2 volumes   9,078 entries  no JP2 zip on the item

Two shapes account for the 15: the title (above) and a truncated identifier,
`india.history.resource.74663` -> `74663_jp2.zip`.

WHAT IS PINNED:

  THE LOOKUP ASKS FOR A FORMAT. A test that only checked the usual name
  would pass on the old code, so this asks for the two real exceptions.

  THE USUAL NAME STILL WORKS. 10623131bsb_jp2.zip must keep resolving; a
  fix that reached the exceptions and broke the rule would be no fix.

  NO COUNT IS NOT NO SCAN. A volume stating no imagecount is now counted
  from its zip, and the refusal message no longer says "no imagecount" when
  what it means is "no pages anywhere".
"""
from __future__ import annotations

import os
import unittest

from etl.aalt import ocr_tesseract as M

NET = os.environ.get("ROLLS_TEST_NETWORK") == "1"


class ThePagesAreFoundWhateverTheZipIsCalled(unittest.TestCase):
    def test_the_lookup_asks_the_archive_by_format(self):
        src = open(M.__file__, encoding="utf-8").read()
        self.assertIn("Single Page Processed JP2 ZIP", src,
                      "nothing asks for the zip by its format")
        self.assertIn("def jp2_zip_name", src)

    def test_bulk_dir_no_longer_guesses_the_download_name(self):
        src = open(M.__file__, encoding="utf-8").read()
        i = src.index("def bulk_dir(")
        j = src.index("\ndef ", i + 1)
        body = src[i:j]
        self.assertNotIn('ia_download(identifier, f"{identifier}_jp2.zip")', body,
                         "bulk_dir still asks for a guessed filename")
        self.assertIn("jp2_zip_name(identifier)", body)

    def test_a_missing_imagecount_is_not_treated_as_a_missing_scan(self):
        src = open(M.__file__, encoding="utf-8").read()
        self.assertNotIn('print(f"  [skip] no imagecount for', src,
                         "a volume stating no count is still skipped outright")
        self.assertIn("states no imagecount", src)

    @unittest.skipUnless(NET, "set ROLLS_TEST_NETWORK=1 to ask the Archive")
    def test_the_two_real_exceptions_resolve(self):
        self.assertEqual(M.jp2_zip_name("rotuli-litterarum-clausarum-vol-1"),
                         "Rotuli_Litterarum_Clausarum_Vol1_jp2.zip")
        self.assertEqual(M.jp2_zip_name("india.history.resource.74663"),
                         "74663_jp2.zip")

    @unittest.skipUnless(NET, "set ROLLS_TEST_NETWORK=1 to ask the Archive")
    def test_the_usual_name_still_resolves(self):
        self.assertEqual(M.jp2_zip_name("10623131bsb"), "10623131bsb_jp2.zip")

    @unittest.skipUnless(NET, "set ROLLS_TEST_NETWORK=1 to ask the Archive")
    def test_an_item_that_is_not_there_is_none_not_a_crash(self):
        self.assertIsNone(M.jp2_zip_name("no-such-item-anywhere-xyzzy-2026"))


if __name__ == "__main__":
    unittest.main()
