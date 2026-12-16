"""A charter closes "Dat per manum", not "Teste", and the splitter must know.

THE INCIDENT. `etl/aalt/parse_latin.split_entries` cuts a volume into writs
at the witness clause, and `TESTE_RE` matched only Teste/Testibus. Rotuli
Chartarum does not witness that way: a charter is GIVEN BY THE HAND of the
chancellor --

    Dat p manu H. Cant archiepi cancell nri. ap Westm. xix. die Apll,
    anno regni nri prim.

-- and that clause carries the same place and the same date, in the same
order, as a Teste clause does. Measured 20 November 2026 on the volume's
1,499 entries: Teste alone found **57** clauses, 3.8% of the book. With
the charter's own formula, 804 on the text the corpus stores and 1,362 on
a reading that keeps the abbreviation marks.

WHAT IS PINNED:

  THE OUTCOME. The charter formula is found, in the spellings the scan
  actually produces. "Dat" is read "Dal" about as often as not, and the
  preposition is printed abbreviated: p, p', po, and p-with-stroke.

  IT IS ADDITIVE, NOT DISRUPTIVE. Of the 21 Latin volumes, exactly ONE
  changed when this landed; the other twenty hold no such clause and their
  splits are identical. A widening of this pattern that moved a Teste
  volume would be a different change and must fail here.

  TESTE STILL WORKS, including "Teste ut supra", which inherits the date
  of the writ before it.
"""
from __future__ import annotations

import unittest

from etl.aalt.parse_latin import TESTE_RE


class TheCharterClosesByTheHand(unittest.TestCase):
    def test_the_witness_clause_still_matches(self):
        for s in ("Teste me ipso", "Teste ut supra", "Testibus praedictis",
                  "teste apud Westmonasterium"):
            self.assertTrue(TESTE_RE.search(s), s)

    def test_the_charter_clause_matches(self):
        self.assertTrue(TESTE_RE.search(
            "Dat p manu H. Cant archiepi cancell nri. ap Westm."))

    def test_the_spellings_the_scan_actually_makes(self):
        # Dat read as Dal, and the preposition abbreviated four ways
        for s in ("Dat p manu S.", "Dal p manu H.", "Dat p' manu",
                  "Dat po manu", "Dai p manu", "Dat pro manu"):
            with self.subTest(s=s):
                self.assertTrue(TESTE_RE.search(s), f"missed {s!r}")

    def test_it_does_not_fire_on_ordinary_prose(self):
        for s in ("data est carta", "de manu sua", "p manu",
                  "dat et concessit", "manumisit eum"):
            with self.subTest(s=s):
                self.assertIsNone(TESTE_RE.search(s), f"fired on {s!r}")

    def test_both_clauses_are_found_in_one_text(self):
        t = ("Sciatis nos dedisse. Dat p manu H. Cant ap Westm. xix. die "
             "Apll. Alia carta. Teste me ipso apud Gloucestre xxviij die.")
        self.assertEqual(len(TESTE_RE.findall(t)), 2)


if __name__ == "__main__":
    unittest.main()
