"""Date logic tests: Julian computus, Julian leap days, feast resolution."""

import unittest

from etl import jdate
from etl.dates import (julian_easter, moveable_feast, resolve_feast,
                       fixed_feast_label_for, month_number)


class TestJulianEaster(unittest.TestCase):
    def test_easter_1300(self):
        # Known: Easter 1300 = 10 April (Julian).
        self.assertEqual(julian_easter(1300), (1300, 4, 10))

    def test_easter_1066(self):
        # Known historical: Easter 1066 = 16 April (Julian).
        self.assertEqual(julian_easter(1066), (1066, 4, 16))

    def test_easter_1216(self):
        # Known historical: Easter 1216 = 10 April (Julian).
        self.assertEqual(julian_easter(1216), (1216, 4, 10))

    def test_easter_1350(self):
        # Known historical: Easter 1350 = 28 March (Julian).
        self.assertEqual(julian_easter(1350), (1350, 3, 28))

    def test_moveable_feasts_from_easter(self):
        # Whitsun 1300 = Easter + 49 = 29 May (Julian)
        self.assertEqual(moveable_feast("Whitsun", 1300), (1300, 5, 29))
        self.assertEqual(moveable_feast("Good Friday", 1300), (1300, 4, 8))
        self.assertEqual(moveable_feast("Trinity Sunday", 1300), (1300, 6, 5))


class TestJulianCalendar(unittest.TestCase):
    def test_julian_century_leap_day_valid(self):
        # 1300 is a Julian leap year (datetime.date would reject 1300-02-29
        # under the proleptic Gregorian calendar).
        self.assertTrue(jdate.is_valid(1300, 2, 29))
        self.assertTrue(jdate.is_valid(1216, 2, 29))
        self.assertFalse(jdate.is_valid(1301, 2, 29))
        self.assertFalse(jdate.is_valid(1300, 2, 30))

    def test_roundtrip(self):
        for ymd in [(1216, 10, 28), (1300, 2, 29), (1377, 6, 21), (1254, 12, 31)]:
            self.assertEqual(jdate.from_jdn(jdate.jdn(*ymd)), ymd)

    def test_add_days_across_julian_leap(self):
        self.assertEqual(jdate.add_days(1300, 2, 28, 1), (1300, 2, 29))
        self.assertEqual(jdate.add_days(1300, 2, 28, 2), (1300, 3, 1))


class TestFeasts(unittest.TestCase):
    def test_fixed_feast_resolution(self):
        got = resolve_feast("the feast of St. Michael", 1340)
        self.assertEqual(got, (1340, 9, 29, "st. michael"))

    def test_moveable_resolution_is_julian(self):
        got = resolve_feast("Easter", 1300)
        self.assertEqual(got[:3], (1300, 4, 10))

    def test_fixed_feast_label(self):
        self.assertEqual(fixed_feast_label_for(12, 25), "Christmas")
        self.assertEqual(fixed_feast_label_for(2, 2), "Candlemas")
        self.assertIsNone(fixed_feast_label_for(3, 7))

    def test_added_feasts(self):
        self.assertEqual(resolve_feast("Sts. Peter and Paul", 1340),
                         (1340, 6, 29, "sts. peter and paul"))
        self.assertEqual(resolve_feast("feast of St. Katherine", 1340)[:3],
                         (1340, 11, 25))

    def test_modifier_offsets(self):
        # morrow = +1, octave = +8, eve = -1
        self.assertEqual(resolve_feast("the morrow of St. Martin", 1340)[:3],
                         (1340, 11, 12))
        self.assertEqual(resolve_feast("the octave of St. Michael", 1340)[:3],
                         (1340, 10, 7))
        self.assertEqual(resolve_feast("the eve of the Nativity", 1340)[:3],
                         (1340, 12, 24))
        # modifier on a moveable feast
        self.assertEqual(resolve_feast("the morrow of Easter", 1300)[:3],
                         (1300, 4, 11))

    def test_month_number(self):
        self.assertEqual(month_number("Sept."), 9)
        self.assertEqual(month_number("Ocotber"), 10)  # corpus typo
        self.assertIsNone(month_number("Foo"))


if __name__ == "__main__":
    unittest.main()
