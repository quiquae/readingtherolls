import unittest

from etl.textnorm import collapse_ws, dehyphenate, normalize_ws


class TestCollapseWs(unittest.TestCase):
    def test_flattens_hard_line_breaks_preserving_case(self):
        raw = ("Protection \nwith clause volumus \nfor two years for Joan, "
               "late the wife of \nAndrew de Sakeville, \nstaying beyond the "
               "seas. By p.s.")
        got = collapse_ws(raw)
        self.assertNotIn("\n", got)
        self.assertIn("wife of Andrew de Sakeville", got)  # newline gone
        self.assertTrue(got.startswith("Protection with clause"))
        self.assertEqual("  ".join(got.split("  ")), got)  # no double spaces

    def test_preserves_case_unlike_normalize_ws(self):
        self.assertEqual(collapse_ws("Andrew  de\tSakeville"),
                         "Andrew de Sakeville")
        self.assertEqual(normalize_ws("Andrew  de\tSakeville"),
                         "andrew de sakeville")

    def test_empty_and_none_safe(self):
        self.assertEqual(collapse_ws(""), "")
        self.assertIsNone(collapse_ws(None))


class TestDehyphenate(unittest.TestCase):
    def test_rejoins_a_word_the_printer_broke_across_a_line(self):
        self.assertEqual(dehyphenate("28 No- vember 2 John"), "28 November 2 John")
        self.assertEqual(dehyphenate("Swan-\nnington"), "Swannington")

    def test_keeps_a_real_compound(self):
        self.assertEqual(dehyphenate("Newton-le-Willows"), "Newton-le-Willows")


if __name__ == "__main__":
    unittest.main()
