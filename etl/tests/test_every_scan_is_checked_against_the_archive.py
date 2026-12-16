"""The scan census, and the two things it must never do.

THE INCIDENT. `rotuli-litterarum-clausarum-vol-1`, the largest Latin volume
in the corpus at 11,878 entries, had no cached page. Not a missing scan: the
item held its pages in a zip named for the TITLE, where the fetch asked for
`{identifier}_jp2.zip`, and the item stated no `imagecount`, so the run
printed "[skip] no imagecount" and exited 0 while 336 ingest tests passed.

Nothing had ever counted how many volumes have no cached page. The census
over all 186, asking the Archive about each:

    135 volumes  443,922 entries  clean
     19 volumes   59,443 entries  no Archive item (local source only)
     15 volumes   45,277 entries  the zip is named differently
     14 volumes   41,314 entries  nothing fetched (reachable, not attempted)
      3 volumes    5,535 entries  40%+ of TSVs blank

And two CLEAN NEGATIVES, which the census exists to keep true: no volume is
a partial fetch, and none has pages fetched but unread.

WHAT IS PINNED:

  A PARTIAL RUN MUST NOT REPLACE A COMPLETE ONE. `--offline` can answer only
  the local questions and writes its own file. It overwrote the networked
  census once while this was being written, which is how a count goes
  quietly wrong -- the file still existed and still looked like a census.

  OFFLINE CLAIMS NOTHING ABOUT THE ARCHIVE. It must not report "no Archive
  item" for every volume merely because it did not ask.

  THE RECORDED CENSUS KEEPS ITS SHAPE, so a later change that stops finding
  a class says so instead of passing quietly.
"""
from __future__ import annotations

import csv
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "scripts", "every_scan_checked.py")
CSV = os.path.join(ROOT, "data", "aalt", "scan_audit.csv")


class TheScanCensus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SRC, encoding="utf-8") as fh:
            cls.src = fh.read()

    def test_offline_writes_its_own_file(self):
        self.assertIn('"_offline" if OFFLINE', self.src,
                      "a partial run would overwrite the full census")

    def test_offline_does_not_claim_the_archive_said_anything(self):
        self.assertIn("if OFFLINE:\n        return None, None", self.src,
                      "offline must not pretend to have asked")
        # and it must not then read that silence as "no Archive item"
        i = self.src.index("flags = []")
        self.assertIn("if OFFLINE:", self.src[i:i + 400],
                      "offline would flag every volume as having no item")

    def test_offline_does_not_sleep(self):
        self.assertIn("if not OFFLINE:\n        time.sleep(PACE)", self.src,
                      "the local-only path still paces itself for a network"
                      " it never touches")

    def test_the_census_is_on_disk_and_covers_the_corpus(self):
        if not os.path.exists(CSV):
            self.skipTest("no census recorded here")
        rows = list(csv.DictReader(open(CSV, encoding="utf-8")))
        self.assertGreater(len(rows), 150, "the census does not cover the corpus")
        flags = [r["flags"] for r in rows]
        self.assertTrue(any("zip named differently" in f for f in flags),
                        "the zip-name class has vanished from the census")
        self.assertGreater(sum(1 for f in flags if not f), 100,
                           "most volumes should be clean")

    def test_the_two_clean_negatives_are_still_clean(self):
        if not os.path.exists(CSV):
            self.skipTest("no census recorded here")
        rows = list(csv.DictReader(open(CSV, encoding="utf-8")))
        partial = [r["identifier"] for r in rows if "PARTIAL FETCH" in r["flags"]]
        unread = [r["identifier"] for r in rows if "not read" in r["flags"]]
        self.assertEqual(partial, [], f"a partial fetch appeared: {partial}")
        self.assertEqual(unread, [], f"pages fetched but unread: {unread}")

    def test_it_says_how_much_it_saw(self):
        self.assertRegex(self.src, r"len\(vols\)\} volumes",
                         "the census does not report how much it read")


if __name__ == "__main__":
    unittest.main()
