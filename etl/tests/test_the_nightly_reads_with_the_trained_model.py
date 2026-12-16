"""The nightly must use this corpus's own model, and name its work by it.

THE INCIDENT. The fine-tune landed on 9 November 2026: 291,212 labelled
lines, character error 2.104% -> 0.758% on ten volumes it never saw.
`scripts/nightly_ocr.sh` was written in September and passed `--lang eng`.
Nothing connected them, so for eleven nights the nightly re-read the worst
volumes in the corpus with stock Tesseract while a model measured 64%
better sat on disk.

The second half of the same fault: a proposal file was named for the
volume alone, so a reading made by one model overwrote another's and
`prev` -- the floor that decides whether a night's parse is credible --
compared counts across two different readers.

WHAT IS PINNED, in the order it matters:

  THE MODEL. The night asks for `rolls` and falls back to `eng` only when
  the traineddata is not installed, because a missing model must cost a
  reading, not a run.

  THE NAME. A non-eng proposal carries its model, so the 15 eng proposals
  already on disk stay readable and stay the baseline. "Already read" then
  means read BY THIS MODEL, which is what makes REOCR_SKIP_DONE_DAYS a
  catch-up rather than a way to skip the corpus.

  THE PATH IS BUILT ONCE. Every use of the proposal -- the skip test, the
  floor, --out, and the success test -- reads one variable. Four literals
  are how the first version of this drifted.

  ENG IS STILL REACHABLE, so the comparison that justified the change can
  be repeated.
"""
from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SH = os.path.join(ROOT, "scripts", "nightly_ocr.sh")


class TheNightlyUsesTheTrainedModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SH, encoding="utf-8") as fh:
            cls.s = fh.read()
        # only the lines that run, so a comment mentioning eng cannot pass a test
        cls.code = "\n".join(
            l for l in cls.s.splitlines() if not l.lstrip().startswith("#"))

    def test_the_night_asks_for_the_fine_tuned_model(self):
        self.assertRegex(self.code, r"LANG_MODEL=\$\{REOCR_LANG:-rolls\}",
                         "the nightly does not default to the trained model")

    def test_it_does_not_hardcode_eng_on_the_ocr_call(self):
        call = re.search(r"ocr_tesseract[^\n]*(\n[^\n]*)*?--out", self.code)
        self.assertIsNotNone(call, "cannot find the ocr_tesseract call")
        self.assertNotIn("--lang eng", call.group(0),
                         "the OCR call still hardcodes stock eng")

    def test_a_missing_model_falls_back_rather_than_failing_the_night(self):
        self.assertIn("LANG_MODEL=eng", self.code, "no fallback to eng")
        self.assertRegex(self.code, r"traineddata.*\n?.*LANG_MODEL=eng|"
                                    r"LANG_MODEL=eng",
                         "the fallback is not guarded on the model being installed")

    def test_eng_is_still_reachable_so_the_comparison_can_be_repeated(self):
        self.assertIn("REOCR_LANG", self.code,
                      "no way to ask for eng, so the A/B cannot be redone")

    def test_a_non_eng_proposal_carries_its_model_in_the_name(self):
        self.assertRegex(self.code, r'jtail="?\.\$LANG_MODEL"?',
                         "a rolls proposal would overwrite the eng baseline")
        self.assertRegex(self.code, r'prop="data/nightly/reocr/\$ident\$jtail\.jsonl"',
                         "the proposal path does not carry the model")

    def test_eng_keeps_the_unsuffixed_name(self):
        self.assertRegex(self.code, r'\[\[ \$LANG_MODEL == eng \]\] && jtail=""',
                         "eng would gain a suffix and orphan the 15 baselines")

    def test_the_barren_list_is_per_model(self):
        # 25 of the 160 English volumes are skipped for good, every one
        # judged by stock eng. One flat list would hide from the fine-tune
        # exactly the volumes it might rescue.
        self.assertRegex(
            self.code,
            r'BARREN="data/nightly/barren_volumes\.\$LANG_MODEL\.txt"',
            "a volume barren under eng stays barren under every model")
        self.assertIn('BARREN="data/nightly/barren_volumes.txt"', self.code,
                      "eng must keep the original file")

    def test_the_barren_list_is_chosen_after_the_model_is_known(self):
        # set before LANG_MODEL exists, the test compares against an empty
        # value and names barren_volumes..txt -- and `set -u` is on. zsh -n
        # cannot see this; the file parses and dies on its first real line.
        model = self.code.index("LANG_MODEL=${REOCR_LANG")
        per = self.code.index('barren_volumes.$LANG_MODEL.txt')
        self.assertLess(model, per,
                        "BARREN is built before LANG_MODEL is set")

    def test_a_failed_pull_says_why_instead_of_guessing(self):
        # It read "pull failed (dirty tree?)" for weeks while deploy.log
        # held the real reason: "You are not currently on a branch." The
        # guess sent a reader to the one modified file, which was not it.
        self.assertNotIn("dirty tree?", self.code,
                         "the pull still guesses at its own failure")
        self.assertIn("HEAD is detached", self.code,
                      "the detached case is the one that actually happens")
        self.assertIn("symbolic-ref", self.code,
                      "nothing asks git whether HEAD is on a branch")
        self.assertIn("deploy.log", self.code,
                      "git's own words are never surfaced")

    def test_the_proposal_path_is_built_once_and_reused(self):
        # the four uses: skip test, floor, --out, success test
        self.assertIn('--out "$prop"', self.code)
        self.assertIn('find "$prop"', self.code)
        self.assertIn('wc -l < "$prop"', self.code)
        self.assertIn('-s "$prop"', self.code)
        stale = re.findall(r'data/nightly/reocr/\$ident\.jsonl', self.code)
        self.assertEqual(stale, [], f"{len(stale)} literal proposal paths remain")


if __name__ == "__main__":
    unittest.main()
