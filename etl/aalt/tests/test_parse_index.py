"""Unit tests for etl.aalt.parse_index (stdlib unittest; also runs under pytest).

Run:  python3 -m pytest etl/aalt/tests/ -q
  or  python3 -m unittest etl.aalt.tests.test_parse_index
"""
import unittest
from pathlib import Path

from etl.aalt.parse_index import (
    canon_url,
    classify_series,
    host_of,
    ia_identifier,
    parse_file,
    parse_years,
)

FIXTURES = Path(__file__).parent / "fixtures"


class TestIaIdentifier(unittest.TestCase):
    def test_stream_with_fragment(self):
        self.assertEqual(
            ia_identifier("http://www.archive.org/stream/closerollsofreig01grea#page/n5/mode/2up"),
            "closerollsofreig01grea")

    def test_details_https_no_www(self):
        self.assertEqual(
            ia_identifier("https://archive.org/details/cu31924011387838"),
            "cu31924011387838")

    def test_stream_with_subfile_path(self):
        self.assertEqual(
            ia_identifier("https://archive.org/stream/CalendarOfTheCloseRolls.EdwardIi_751/calendar_close_edward_ii#page/n0/mode/2up"),
            "CalendarOfTheCloseRolls.EdwardIi_751")

    def test_details_with_page_path(self):
        self.assertEqual(
            ia_identifier("https://archive.org/details/calendarofcloser11grea/page/n3"),
            "calendarofcloser11grea")

    def test_non_archive(self):
        self.assertEqual(ia_identifier("http://books.google.com/books?id=x"), "")


class TestParseYears(unittest.TestCase):
    def test_plain_range(self):
        self.assertEqual(parse_years("CalPatRolls 1216-1225"), ("1216-1225", 1216, 1225))

    def test_stray_space_after_dash(self):
        self.assertEqual(parse_years("Close_Rolls 1231- 1234"), ("1231-1234", 1231, 1234))

    def test_spaces_both_sides(self):
        self.assertEqual(parse_years("Close_Rolls 1261 - 1264"), ("1261-1264", 1261, 1264))

    def test_two_digit_second_year(self):
        self.assertEqual(parse_years("7 (1558-70)"), ("1558-1570", 1558, 1570))

    def test_century_rollover(self):
        self.assertEqual(parse_years("30 (1599-1600)"), ("1599-1600", 1599, 1600))

    def test_single_year(self):
        self.assertEqual(parse_years("anno 1247 only"), ("1247", 1247, 1247))

    def test_no_year(self):
        self.assertEqual(parse_years("CPR_Iowa"), ("", None, None))


class TestClassifySeries(unittest.TestCase):
    def test_link_text_wins(self):
        self.assertEqual(classify_series("CalPatRolls 1216-1225", ""), "Calendar of Patent Rolls")
        self.assertEqual(classify_series("CPR\\_Iowa", ""), "Calendar of Patent Rolls")
        self.assertEqual(classify_series("Close\\_Rolls 1227- 1231", ""), "Close Rolls (Latin edition)")
        self.assertEqual(classify_series("CalCloseRolls: 1330-1333", ""), "Calendar of Close Rolls")
        self.assertEqual(classify_series("CalFineRolls 1307-1319", ""), "Calendar of Fine Rolls")

    def test_context_fallback_for_numeric_text(self):
        self.assertEqual(
            classify_series("1307-1316", "Calendar of Inquisitions Post Mortem"),
            "Calendar of Inquisitions Post Mortem")
        self.assertEqual(
            classify_series("Edward I", "Calendars Calendar of Fine Rolls"),
            "Calendar of Fine Rolls")
        self.assertEqual(
            classify_series("8 (1571-75)", "Acts of the Privy Council of England:"),
            "Acts of the Privy Council")


class TestUrlHelpers(unittest.TestCase):
    def test_host_lowercases_and_strips_www(self):
        self.assertEqual(host_of("http://AALT.law.uh.edu/AALT7/H3/KB26no114"), "aalt.law.uh.edu")
        self.assertEqual(host_of("http://www.archive.org/stream/x"), "archive.org")

    def test_canon_url_merges_variants(self):
        a = canon_url("http://www.archive.org/stream/closerollsofreig01grea#page/n5/mode/2up")
        b = canon_url("https://archive.org/stream/closerollsofreig01grea")
        self.assertEqual(a, b)


class TestParseFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = parse_file(
            FIXTURES / "henry3_sample.md", "HenryIII", "Henry III", "HenryIII")
        cls.by_text = {r["link_text"]: r for r in cls.rows}

    def test_google_books_cpr_row(self):
        r = self.by_text["CalPatRolls 1216-1225"]
        self.assertEqual(r["series"], "Calendar of Patent Rolls")
        self.assertEqual((r["year_first"], r["year_last"]), (1216, 1225))
        self.assertEqual(r["host"], "books.google.com")
        self.assertEqual(r["ocr_class"], "image_only")
        self.assertEqual(r["ia_identifier"], "")

    def test_iowa_row(self):
        r = self.by_text["CPR_Iowa"]
        self.assertEqual(r["series"], "Calendar of Patent Rolls")
        self.assertEqual(r["host"], "sdrc.lib.uiowa.edu")
        self.assertEqual(r["ocr_class"], "ocr_text")
        # yearless Iowa link inherits the years of the preceding same-series
        # link in the same table cell ('CalPatRolls 1216-1225 OR CPR_Iowa')
        self.assertEqual(r["years_label"], "1216-1225")

    def test_close_rolls_archive_row(self):
        r = self.by_text["Close_Rolls 1227- 1231"]
        self.assertEqual(r["series"], "Close Rolls (Latin edition)")
        self.assertEqual(r["years_label"], "1227-1231")
        self.assertEqual(r["ia_identifier"], "closerollsofreig01grea")
        self.assertEqual(
            r["ia_text_url"],
            "https://archive.org/download/closerollsofreig01grea/"
            "closerollsofreig01grea_djvu.txt")
        self.assertEqual(r["ocr_class"], "ocr_text")

    def test_cipm_header_row(self):
        r = self.by_text["Calendar of Inquisitions Post Mortem"]
        self.assertEqual(r["series"], "Calendar of Inquisitions Post Mortem")
        self.assertEqual(r["ocr_class"], "image_only")

    def test_fine_rolls_context_crosses_newline(self):
        r = self.by_text["Edward I"]
        self.assertEqual(r["series"], "Calendar of Fine Rolls")
        self.assertEqual(r["host"], "babel.hathitrust.org")
        self.assertEqual(r["ocr_class"], "unknown")

    def test_aalt_and_almanack_links_excluded(self):
        hosts = {r["host"] for r in self.rows}
        self.assertNotIn("aalt.law.uh.edu", hosts)
        ids = {r["ia_identifier"] for r in self.rows}
        self.assertNotIn("almanacksforstud00fryerich", ids)
        # the Harvard wiki link must be excluded too
        self.assertNotIn("uh.edu", hosts)

    def test_expected_row_count(self):
        # CIPM(google) + CalPatRolls 1216-1225 + CPR_Iowa + CalPatRolls
        # 1225-1232 + Close_Rolls + Fine Rolls 'Edward I'
        self.assertEqual(len(self.rows), 6)


if __name__ == "__main__":
    unittest.main()
