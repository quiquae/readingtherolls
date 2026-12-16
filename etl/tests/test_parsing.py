"""Entry splitting, membrane tracking, year context, dir-name mapping."""

import os
import tempfile
import unittest

from etl.config import parse_volume_dirname
from etl.parsing import filename_meta, parse_file

FIXTURE = """Entry 2
https://proxy.example.org/cal-pat-rolls/edw1/vol1/pp114-115

1274, membranes 36d, 35d, 34d
MEMBRANE
36
d
.
1274.
Nov. 30.
King's Cliffe.
Commission of oyer and terminer to R. de Hengham, on complaint by
Henry son of Adam de Cotes touching two virgates of land in Kyngescotes.
Dec. 2.
New Temple,
London.
Grant to the prior of Lewes of a market at Melford.
MEMBRANE
35
d
.
Dec. 8.
Westminster.
Another commission for the same.
"""

FIXTURE_ONELINE = """CALENDAR OF THE PATENT ROLLS.
https://proxy.example.org/cal-pat-rolls/hen3/vol4/pp1-4

CALENDAR OF THE PATENT ROLLS.
32 HENRY III.
MEMBRANE
13.
1247.Oct. 28. Westminster.
Protection for Richard de Radinges, king's serjeant, gone to Ireland.
Nov. 2. Westminster.
Pardon to John son of Martin le Serjant of the king's suit.
1248. Jan. 8. Windsor.
Grant to Philip Gacelin of 20 marks a year.
"""

FIXTURE_ROLLOVER = """October 1354-February 1355
https://proxy.example.org/cal-close-rolls/edw3/vol10/pp99-110

October 1354-February 1355
Oct. 12.
Westminster.
Order to the sheriff of Kent touching the first matter.
Jan. 20.
Westminster.
Order to the sheriff of Essex touching the second matter.
"""


def _write_and_parse(content, name="00002_Entry 2.txt", monarch="edw1"):
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return parse_file(p, name, monarch)


class TestSplitting(unittest.TestCase):
    def test_basic_split_and_urls(self):
        fr = _write_and_parse(FIXTURE)
        self.assertEqual(
            fr.ref_url,
            "https://reference.example.org/cal-pat-rolls/edw1/vol1/pp114-115")
        self.assertIn("proxy.example.org", fr.proxy_url)
        self.assertEqual(len(fr.entries), 3)
        e1, e2, e3 = fr.entries
        self.assertEqual((e1.month, e1.day, e1.year), (11, 30, 1274))
        self.assertEqual(e1.raw_location_text, "King's Cliffe")
        self.assertTrue(e1.text.startswith("Commission of oyer"))
        # two-line place
        self.assertEqual(e2.raw_location_text, "New Temple, London")

    def test_membrane_tracking_split_marker(self):
        fr = _write_and_parse(FIXTURE)
        e1, e2, e3 = fr.entries
        self.assertEqual(e1.membrane, "m. 36d")
        self.assertEqual(e2.membrane, "m. 36d")  # until next marker
        self.assertEqual(e3.membrane, "m. 35d")

    def test_year_from_text_marker(self):
        fr = _write_and_parse(FIXTURE)
        for e in fr.entries:
            self.assertEqual(e.year, 1274)
            self.assertEqual(e.year_source, "text")

    def test_oneline_headers_glued_year(self):
        fr = _write_and_parse(
            FIXTURE_ONELINE, name="00128_CALENDAR OF THE PATENT ROLLS.txt",
            monarch="hen3")
        self.assertEqual(len(fr.entries), 3)
        e1, e2, e3 = fr.entries
        self.assertEqual((e1.year, e1.month, e1.day), (1247, 10, 28))
        self.assertEqual(e1.raw_location_text, "Westminster")
        self.assertEqual(e1.membrane, "m. 13")
        self.assertEqual(e1.regnal_year, 32)
        # year context carries to following non-glued header
        self.assertEqual((e2.year, e2.month, e2.day), (1247, 11, 2))
        # glued year updates context
        self.assertEqual((e3.year, e3.month, e3.day), (1248, 1, 8))

    def test_rollover_october_to_january(self):
        fr = _write_and_parse(
            FIXTURE_ROLLOVER, name="00514_October 1354-February 1355.txt",
            monarch="edw3")
        self.assertEqual(len(fr.entries), 2)
        e1, e2 = fr.entries
        self.assertEqual((e1.year, e1.month), (1354, 10))
        self.assertEqual((e2.year, e2.month), (1355, 1))
        self.assertEqual(e2.year_source, "rollover")

    def test_unstructured_file_is_single_entry(self):
        content = ("1216, membranes 16, 15, 14\n"
                   "https://proxy.example.org/cal-pat-rolls/hen3/vol1/pp1-18\n\n"
                   "1216, membranes 16, 15, 14\n"
                   "HIC INCIPIT ROTULUS LITTERARUM PATENCIUM.\n"
                   "Rex Briano de Insula salutem. Sciatis quod tradidimus castrum nostrum.\n")
        fr = _write_and_parse(content, name="00001_1216 membranes 16 15 14.txt",
                              monarch="hen3")
        self.assertEqual(len(fr.entries), 1)
        self.assertEqual(fr.entries[0].year, 1216)


class TestMeta(unittest.TestCase):
    def test_dirname_mapping(self):
        self.assertEqual(parse_volume_dirname("edw1_vol1"), ("edw1", 1))
        self.assertEqual(parse_volume_dirname("hen3_vol15"), ("hen3", 15))
        self.assertEqual(
            parse_volume_dirname("calendar-of-patent-rolls-edward-ii_vol3"),
            ("edw2", 3))
        self.assertEqual(
            parse_volume_dirname("calendar-of-patent-rolls-edward-iii_vol5"),
            ("edw3", 5))
        self.assertIsNone(parse_volume_dirname("failed_chunks.txt"))

    def test_filename_meta(self):
        seq, years, month = filename_meta("00511_February 1354.txt")
        self.assertEqual(seq, "00511")
        self.assertEqual(years, [1354])
        self.assertEqual(month, 2)
        seq, years, _ = filename_meta(
            "00001_1307-8 membranes 21 20 19 18 17 16 15 14 13 12 11 .txt")
        self.assertEqual(years, [1307, 1308])
        _, years, _ = filename_meta("00514_October 1354-February 1355.txt")
        self.assertEqual(years, [1354, 1355])


if __name__ == "__main__":
    unittest.main()


FIXTURE_LATIN_MEMORANDA = """Close Rolls Henry III vol 5 pp346-347
https://proxy.example.org/cal-close-rolls/hen3/vol5/pp346-347

[m. 21 d .] Memorandum quod dominus rex rogavit abbatem et conventum de Evesham'. Teste ( unfinished ).
[m. 19 d .] Rex vicecomiti Suff', salutem. Quia compertum est in rotulis. Teste per consilium W. de Ebor'.
[m. 18 d .] Willelmus de Falleg' venit coram rege apud Farendon'. Teste rege apud Wudestok xj. die Decembris.
[m. 16 d .] Mandatum est vicecomiti Buk'. Teste rege apud Westm' xxvj. die Decembris.
"""


class MembraneSplitTest(unittest.TestCase):
    def test_latin_memoranda_split_by_membrane(self):
        # an unstructured Latin file (no English date/place headers) with several
        # inline membrane markers must become one entry per membrane, not a blob.
        fr = _write_and_parse(FIXTURE_LATIN_MEMORANDA, name="00384_memoranda.txt",
                              monarch="hen3")
        self.assertEqual(len(fr.entries), 4)
        membranes = [e.membrane for e in fr.entries]
        self.assertEqual(membranes, ["m. 21d", "m. 19d", "m. 18d", "m. 16d"])
        # the marker is lifted out of the text into the membrane field
        self.assertTrue(fr.entries[0].text.startswith("Memorandum quod"))
        self.assertNotIn("[m. 19", fr.entries[0].text)

    def test_latin_blob_without_membranes_stays_single(self):
        blob = ("Close Rolls\nhttps://proxy.example.org/x/y/z\n\n"
                "Memorandum quod dominus rex concessit terram sine ulla nota membrane.")
        fr = _write_and_parse(blob, name="00001_x.txt", monarch="hen3")
        self.assertEqual(len(fr.entries), 1)
