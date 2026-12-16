"""URL de-proxying and OSGB36 -> WGS84 conversion tests."""

import unittest

from etl.osgb import osgb_to_wgs84
from etl.urls import deproxy


class TestDeproxy(unittest.TestCase):
    def test_proxy_host_is_removed(self):
        u = ("https://proxy.example.org/"
             "cal-close-rolls/edw3/vol10/pp1-6")
        self.assertEqual(
            deproxy(u),
            "https://reference.example.org/cal-close-rolls/edw3/vol10/pp1-6")

    def test_http_upgraded(self):
        u = ("http://proxy.example.org/"
             "cal-pat-rolls/edw1/vol1/pp114-115")
        got = deproxy(u)
        self.assertTrue(got.startswith("https://reference.example.org/"))
        self.assertNotIn("proxy.example.org", got)

    def test_already_canonical(self):
        u = "https://reference.example.org/cal-pat-rolls/hen3/vol1/pp1-18"
        self.assertEqual(deproxy(u), u)

    def test_no_proxy_remnant(self):
        u = ("https://reference-example-org.other.proxy.example.org/"
             "series/calendar-of-patent-rolls-edward-ii/vol1/pp1-35")
        self.assertNotIn("proxy.example.org", deproxy(u))


class TestOSGB(unittest.TestCase):
    def test_westminster(self):
        # Westminster: E=530162, N=179670 -> ~51.500, -0.126
        lat, lon = osgb_to_wgs84(530162.0, 179670.0)
        self.assertAlmostEqual(lat, 51.500, delta=0.002)
        self.assertAlmostEqual(lon, -0.126, delta=0.002)

    def test_york(self):
        # York city centre approx E=460100, N=451900 -> ~53.959, -1.085
        lat, lon = osgb_to_wgs84(460100.0, 451900.0)
        self.assertAlmostEqual(lat, 53.959, delta=0.01)
        self.assertAlmostEqual(lon, -1.085, delta=0.01)


if __name__ == "__main__":
    unittest.main()
