"""A volume whose even leaves are blank was fetched wrongly, not parsed wrongly.

THE INCIDENT, and three wrong turns before the right one.
`calendarofinquis82grea` stores 126 entries against 878 cached pages --
one entry every seven pages, where the corpus median is 4.30 a page. It
looked like a parser fault, and it was not:

  1. Counting record numbers in the stored text gave 4,457 across eight
     volumes and a tidy "24% under-segmented". The numbers were noise:
     "1344. ert and Herternesse" is a year, "47. 26 386 CALENDAR OF
     INQUISITIONS" is page furniture, "111. ile 75. (2.)" is a file
     reference. A contiguity check killed it -- range 0-6715, 93 gaps,
     5% of a run.
  2. The under-segmentation hypothesis itself was wrong. 100% of the
     volume's entries begin with a record head and the median step
     between neighbours is 1: nothing is swallowed.
  3. A search for earlier records in the page text matched nothing across
     1,308 pages, which proved nothing at all -- a check that matches
     nothing is this project's own recorded failure, not evidence.

What was true: 856 of its 1,308 cached pages hold no words, 98% of them
EVEN leaves against 3% of odd, and the images are nearly white (mean
brightness 220, 0.1% dark where print runs 5-15%). No re-OCR could help;
there is nothing there to read.

WHAT IS PINNED:

  THE SIGNAL IS A PARITY GAP, NOT A BLANK RATE. `patentrollsreig02lytegoog`
  is 44% blank on BOTH parities -- badly blank, different fault, must not
  be flagged here. A rule that fired on blankness alone would bury the two
  real cases in a list of ordinary ones.

  THE THRESHOLD IS THE ENGINE'S OWN. "Held text" is ocr_tesseract's 40
  words, so this and the thing it describes cannot drift apart.

  IT SAYS HOW MUCH IT SAW, and refuses rather than passing on an empty
  cache: a survey of no pages reporting "0 affected" reads as healthy.
"""
from __future__ import annotations

import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "blankpages", os.path.join(ROOT, "scripts", "the_cache_holds_blank_pages.py"))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)


class ABlankPageIsNotAParserFault(unittest.TestCase):
    def test_the_threshold_is_the_engines_own(self):
        from etl.aalt import ocr_tesseract
        src = open(ocr_tesseract.__file__, encoding="utf-8").read()
        self.assertIn(f">= {B.WORDS}", src,
                      "the blank threshold has drifted from ocr_tesseract's")

    def test_an_empty_cache_refuses_rather_than_reporting_health(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                B.survey(d, 1)

    def test_a_parity_gap_is_what_counts(self):
        # blank on both sides is a different fault and must not trip it
        self.assertGreater(B.PARITY_GAP, 0.05,
                           "a gap this small would flag ordinary volumes")
        self.assertLess(B.PARITY_GAP, 1.0)

    def test_the_two_known_volumes_are_found(self):
        cache = os.path.join(ROOT, B.CACHE)
        if not os.path.isdir(cache):
            self.skipTest("no tess_cache here")
        rows = B.survey(cache, 100)
        bad = {r["volume"] for r in rows if r["parity_gap"] > B.PARITY_GAP}
        self.assertIn("calendarofinquis82grea", bad)
        self.assertIn("calendarofentrie12grea", bad)

    def test_a_volume_blank_on_both_sides_is_not_flagged(self):
        cache = os.path.join(ROOT, B.CACHE)
        if not os.path.isdir(cache):
            self.skipTest("no tess_cache here")
        rows = {r["volume"]: r for r in B.survey(cache, 100)}
        r = rows.get("patentrollsreig02lytegoog")
        if r is None:
            self.skipTest("that volume is not cached here")
        self.assertGreater(r["blank"], 100, "expected it to be badly blank")
        self.assertLessEqual(r["parity_gap"], B.PARITY_GAP,
                             "blank on both sides was flagged as a fetch fault")


if __name__ == "__main__":
    unittest.main()
