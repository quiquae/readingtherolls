import unittest

from etl.forenames import forename_key, same_forename


class TestForenameKey(unittest.TestCase):
    def test_latin_case_forms_collapse(self):
        for v in ("Bartholomew", "Bartholomeus", "Bartholomeo",
                  "Bartholomeum", "Bartholomei"):
            self.assertEqual(forename_key(v), "bartholomew", v)
        for v in ("Ralph", "Rafe", "Rauf", "Ralf", "Radulphus", "Radulfo"):
            self.assertEqual(forename_key(v), "ralph", v)
        for v in ("Joan", "Johanna", "Jone", "Johane"):
            self.assertEqual(forename_key(v), "joan", v)
        for v in ("Matilda", "Maud", "Matillis"):
            self.assertEqual(forename_key(v), "matilda", v)
        for v in ("Peter", "Piers", "Petrus", "Peres"):
            self.assertEqual(forename_key(v), "peter", v)

    def test_distinct_names_stay_distinct(self):
        self.assertNotEqual(forename_key("Margaret"), forename_key("Margery"))
        self.assertNotEqual(forename_key("Gerard"), forename_key("Gerald"))
        self.assertNotEqual(forename_key("John"), forename_key("Joan"))

    def test_trailing_apostrophe_and_unknowns(self):
        self.assertEqual(forename_key("Bartholomeo'"), "bartholomew")
        self.assertEqual(forename_key("Wymarc"), "wymarc")   # passthrough
        self.assertEqual(forename_key(None), "")
        self.assertEqual(forename_key(""), "")

    def test_vowel_swap_spellings_merge(self):
        # the Bartholomew/Bartholemew case: same consonant frame, one canonical
        self.assertEqual(forename_key("Bartholemew"), forename_key("Bartholomew"))
        self.assertEqual(forename_key("Reynald"), forename_key("Reynold"))
        # distinct names with different consonant frames must stay apart
        self.assertNotEqual(forename_key("Margaret"), forename_key("Margery"))
        self.assertNotEqual(forename_key("Gerard"), forename_key("Gerald"))
        self.assertNotEqual(forename_key("John"), forename_key("Joan"))

    def test_same_forename(self):
        self.assertTrue(same_forename("Rafe", "Radulphus"))
        self.assertFalse(same_forename("Margaret", "Margery"))
        self.assertFalse(same_forename(None, None))


if __name__ == "__main__":
    unittest.main()
