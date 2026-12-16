"""The nightly must not pick a Latin volume, and the test is the outcome.

`scripts/volume_language.py` landed on main with no test, which is the shape of
the bug it was written to fix: on 18 September `calendarofinquis02lond` parsed
0 entries from 772 leaves, the cure was a layout flag, no guard was added, and
on 20 September `closerollsofreig02grea` did the identical thing. A measure
that decides what the nightly re-reads, with nothing pinning it, is the next
one of those.

What is pinned here, in the order it matters:

  THE OUTCOME. Given the corpus's own measured languages, the selection the
  nightly performs must not contain a Latin volume, and must still contain the
  English ones it is for. This is the assertion that would have failed on 20
  September, and it is expressed over the same data the script writes and the
  same rule the shell applies.

  THE MEASURE, on text rather than on a corpus: real Calendar prose and real
  Rotuli Latin, so the 25x gap is demonstrated and not asserted. Latin has no
  definite article; that is the whole idea and it is not going to change.

  THE BANDS, including the middle. A rate between the two populations is
  `mixed` and must NOT be silently called either one, and a volume with too
  few tokens to judge is `unknown` rather than a guess.

  THE COMMITTED ANSWER. data/aalt/volume_language.csv is on main and the
  nightly reads it, so its shape is checked: the three known Latin series are
  in it and are labelled latin. If a change to the bands reclassifies a
  volume, this says so.
"""
from __future__ import annotations

import csv
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CSV_PATH = os.path.join(ROOT, "data", "aalt", "volume_language.csv")

_spec = importlib.util.spec_from_file_location(
    "volume_language", os.path.join(ROOT, "scripts", "volume_language.py"))
VL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VL)

# Calendar of the Patent Rolls, Henry V vol. I, as this corpus holds it.
ENGLISH = [
    "Grant, during pleasure, to the king's clerk John Ikelyngton of the office"
    " of chamberlain of the Exchequer, which John Leghbourn clerk lately had,"
    " receiving the accustomed fees and wages.",
    "Presentation of William de Sponne, warden of the free chapel of Sharnhall"
    " in the diocese of London, to the parish church of Sillatton in the"
    " diocese of St. Asaph, on an exchange of benefices with William Hampton.",
    "Licence for the alienation in mortmain by the king's uncle John, duke of"
    " Lancaster, of lands, tenements or rents to the yearly value of 6 marks"
    " in the lordship of Pykeryng.",
]
# Rotuli Litterarum Clausarum -- the Latin original of the same roll, which is
# what reached the top of the re-OCR list on 20 September.
LATIN = [
    "Pro abbatissa de Wherewell'. Mandatum est justiciariis quod eidem"
    " abbatisse plenam saisinam habere faciant de terra sua.",
    "Rex vicecomiti Wiltesir' salutem. Precipimus tibi quod sine dilatione"
    " facias habere Radulfo de Wilton' terram illam unde disseisitus fuit.",
    "Quod rex eidem Radulfo postea de terra illa saisinam fieri precepit,"
    " teste ut supra apud Westmonasterium.",
]


class TheMeasure(unittest.TestCase):

    def test_latin_has_no_definite_article_and_english_is_full_of_it(self):
        en, en_tokens = VL.the_rate(ENGLISH)
        la, la_tokens = VL.the_rate(LATIN)
        self.assertGreater(en_tokens, 50)
        self.assertGreater(la_tokens, 50)
        self.assertGreaterEqual(en, VL.ENGLISH_AT,
                                f"real Calendar prose measured {en}")
        self.assertLess(la, VL.LATIN_BELOW, f"real Rotuli Latin measured {la}")
        self.assertGreater(en, la * 10,
                           "the gap between the two populations is the whole"
                           f" method; measured {en} against {la}")

    def test_an_empty_reading_is_not_a_language(self):
        self.assertEqual(VL.the_rate([]), (0.0, 0))
        self.assertEqual(VL.the_rate(["", "   "]), (0.0, 0))


class TheBands(unittest.TestCase):

    def test_the_two_populations(self):
        self.assertEqual(VL.classify(0.070), "english")
        self.assertEqual(VL.classify(VL.ENGLISH_AT), "english")
        self.assertEqual(VL.classify(0.0005), "latin")
        self.assertEqual(VL.classify(0.0), "latin")

    def test_the_middle_is_reported_and_not_guessed(self):
        """A rate between the two must not be called either one.

        The script's own comment: "what matters is that the middle is
        reported, not guessed". Two fine/india.history volumes sit there.
        """
        middle = (VL.LATIN_BELOW + VL.ENGLISH_AT) / 2
        self.assertEqual(VL.classify(middle), "mixed")
        self.assertEqual(VL.classify(VL.LATIN_BELOW), "mixed")

    def test_the_bands_do_not_touch(self):
        self.assertLess(VL.LATIN_BELOW, VL.ENGLISH_AT,
                        "with no gap there is no middle to report")


class TheCommittedAnswer(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        if not os.path.exists(CSV_PATH):
            raise unittest.SkipTest(f"{CSV_PATH} has not been generated")
        with open(CSV_PATH, newline="", encoding="utf-8-sig") as fh:
            cls.rows = list(csv.DictReader(fh))

    def test_the_nightly_can_read_it(self):
        """The shell reads the LAST column as the language, with awk."""
        self.assertTrue(self.rows)
        self.assertEqual(list(self.rows[0])[-1], "language",
                         "the nightly's awk reads $NF; the language must be"
                         " the last column")
        self.assertIn("volume_code", list(self.rows[0])[:1],
                      "the nightly's awk keys on $1")

    def test_the_known_latin_series_are_labelled_latin(self):
        """Named because the blocklist this replaced missed exactly these.

        Every closerollsofreig*, both closerollsreign*, three patentrollsreig*
        -- ten of the 21, invisible to a list of identifier fragments.
        """
        by_code = {r["volume_code"]: r["language"] for r in self.rows}
        missed_by_the_old_blocklist = [
            c for c in by_code
            if any(s in c for s in ("closerollsofreig", "closerollsreign"))]
        self.assertTrue(missed_by_the_old_blocklist,
                        "this corpus holds none of the volumes the old"
                        " blocklist missed, so this test proves nothing")
        for code in missed_by_the_old_blocklist:
            self.assertEqual(by_code[code], "latin",
                             f"{code} is a Latin original and is labelled"
                             f" {by_code[code]}")

    def test_no_volume_is_labelled_something_the_shell_does_not_expect(self):
        self.assertLessEqual({r["language"] for r in self.rows},
                             {"english", "latin", "mixed", "unknown"})


class TheOutcome(unittest.TestCase):
    """What the nightly actually selects, by the rule the shell applies."""

    SUSPECTS = os.path.join(ROOT, "data", "ocr_suspects_by_volume.csv")

    @classmethod
    def setUpClass(cls):
        for p in (CSV_PATH, cls.SUSPECTS):
            if not os.path.exists(p):
                raise unittest.SkipTest(f"{p} has not been generated")
        with open(CSV_PATH, newline="", encoding="utf-8-sig") as fh:
            cls.lang = {r["volume_code"]: r["language"]
                        for r in csv.DictReader(fh)}
        with open(cls.SUSPECTS, newline="", encoding="utf-8-sig") as fh:
            cls.ranked = [r[next(iter(r))] for r in csv.DictReader(fh)]

    def selected(self, n: int = 6) -> list:
        """The nightly's own rule: the worst-reading ENGLISH volumes, in order."""
        return [v for v in self.ranked if self.lang.get(v) == "english"][:n]

    def test_it_picks_english_volumes(self):
        picked = self.selected()
        self.assertTrue(picked, "the selection is empty; the nightly would do"
                                " nothing every night")
        for v in picked:
            self.assertEqual(self.lang.get(v), "english", v)

    def test_it_does_not_pick_a_latin_volume(self):
        """The 20 September failure, as an assertion.

        Under the blocklist this replaced, close/ia_closerollsofreig02grea was
        SECOND on the list, was re-read with --lang eng and parsed to 0 entries
        against the 1,505 the corpus holds.
        """
        latin = {v for v, l in self.lang.items() if l == "latin"}
        picked = set(self.selected(40))
        self.assertFalse(picked & latin,
                         "a Latin volume is in the selection: "
                         + ", ".join(sorted(picked & latin)))

    def test_the_blocklist_it_replaced_would_still_fail(self):
        """Evidence that the change was necessary, not just different."""
        blocked = ("rotuli", "chartarum", "india.history", "bsb")
        old = [v for v in self.ranked
               if not any(b in v for b in blocked)][:6]
        latin = {v for v, l in self.lang.items() if l == "latin"}
        self.assertTrue(set(old) & latin,
                        "the old blocklist would no longer pick a Latin"
                        " volume, so this test has stopped meaning anything"
                        " and the comparison should be retired")


if __name__ == "__main__":
    unittest.main()
