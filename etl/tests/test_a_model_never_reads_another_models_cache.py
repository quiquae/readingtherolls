"""A re-read with a different model must not return the first model's text.

THE INCIDENT. On 19 November 2026 `cu31924011387812` was re-read with
`rolls`, this corpus's own fine-tune, to measure it against the `eng`
proposal the nightly had written in September. The two files were
BYTE-IDENTICAL: sha256 c61242d487201070... both ways, 431 entries both
ways, and every quality figure equal to four decimals.

Nothing had gone wrong with the model. `tsv_path` named a leaf's cache
`<identifier>_leaf<n>.tsv` with no model in it, so 784 cached TSVs from
September were read back and `--lang rolls` never saw a pixel. Measured
that way, a model that cuts character error from 2.104% to 0.758% and word
error from 5.011% to 1.576% looks like no change whatsoever -- and the
conclusion a reader would draw is that the fine-tune was worthless.

WHAT IS PINNED:

  THE OUTCOME. Two models get two cache files, so neither can answer for
  the other. This is the assertion that would have failed on 19 November.

  THE OLD NAME. `eng` keeps `_leaf<n>.tsv` exactly. The cache is hundreds
  of volumes and many hours of OCR, and five other modules read it by that
  name (etl.twinlines, etl.collapsedday,
  scripts/the_split_that_took_the_margin.py). A fix that orphaned it would
  cost more than the bug.

  THE GLOB AND ITS PATTERN TOGETHER. `cached_pages` finds leaves by
  globbing and then re-reads the number with a regex; a glob widened
  without its pattern silently finds nothing, which is the failure this
  file's own subject already was.
"""
from __future__ import annotations

import os
import unittest

from etl.aalt.ocr_tesseract import tsv_glob_re, tsv_path

import re


class TwoModelsTwoCaches(unittest.TestCase):
    def test_a_second_model_does_not_land_on_the_first_files(self):
        a = tsv_path("vol", 7, "/c", "eng")
        b = tsv_path("vol", 7, "/c", "rolls")
        self.assertNotEqual(a, b, "rolls would read eng's cached TSV")

    def test_eng_keeps_the_name_the_existing_cache_uses(self):
        self.assertEqual(tsv_path("vol", 7, "/c"), os.path.join("/c", "vol_leaf7.tsv"))
        self.assertEqual(tsv_path("vol", 7, "/c", "eng"),
                         os.path.join("/c", "vol_leaf7.tsv"))

    def test_every_model_gets_its_own_file(self):
        seen = {tsv_path("vol", 7, "/c", m)
                for m in ("eng", "rolls", "lat", "lat+eng")}
        self.assertEqual(len(seen), 4, f"two models share a cache file: {seen}")

    def test_the_glob_pattern_reads_back_the_leaf_number(self):
        # cached_pages globs with tsv_path(..., "*") and re-reads the number
        # with tsv_glob_re. They must agree, per model.
        for model in ("eng", "rolls"):
            got = tsv_path("vol", 11, "/c", model)
            m = re.search(tsv_glob_re(model), got)
            self.assertIsNotNone(m, f"{model}: pattern does not match its own path")
            self.assertEqual(int(m.group(1)), 11, f"{model}: leaf number lost")

    def test_one_models_pattern_does_not_match_anothers_file(self):
        self.assertIsNone(
            re.search(tsv_glob_re("eng"), tsv_path("vol", 3, "/c", "rolls")),
            "eng's pattern matches a rolls cache file, so a glob would mix them")


if __name__ == "__main__":
    unittest.main()
