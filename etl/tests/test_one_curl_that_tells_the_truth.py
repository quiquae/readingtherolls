"""etl.net.curl_response: the parsing, and the distinctions callers depend on.

Eight instruments in this project each had their own curl, and they disagreed
about things that matter. This pins the shared one, because the disagreements
are now impossible to see by reading one file:

  A REDIRECT CHAIN. `-L` prints one header block per hop. Taking the FIRST
  block reports the 301's headers as the page's -- its status line, its
  content-type, its cf-cache-status. scripts/edge_is_current.py compares
  origin against edge by exactly those headers.

  0 IS NOT 404. `scripts/source_urls_resolve.py` exists to tell a citation
  that has died from a network that could not be asked, and its whole report
  turns on that: it says "NOT counted as dead" about the second. A wrapper
  that folded them together would make it lie quietly.

  A 404 IS AN ANSWER. Retrying it wastes the timeout and changes nothing.
  Retries are for the case where curl could not ask.
"""
from __future__ import annotations

import unittest
from unittest import mock

from etl import net


class SplittingTheResponse(unittest.TestCase):

    def test_one_hop(self):
        head, body = net._split_head_body(
            "HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n<html>hi</html>")
        self.assertIn("Content-Type", head)
        self.assertEqual(body, "<html>hi</html>")

    def test_a_redirect_chain_reports_the_last_hop(self):
        raw = ("HTTP/1.1 301 Moved\r\nLocation: /b\r\ncf-cache-status: MISS\r\n\r\n"
               "HTTP/1.1 200 OK\r\ncf-cache-status: HIT\r\n\r\n<html>b</html>")
        head, body = net._split_head_body(raw)
        self.assertEqual(body, "<html>b</html>")
        self.assertEqual(net._parse_headers(head).get("cf-cache-status"), "HIT",
                         "the 301's headers were reported as the page's")
        self.assertNotIn("location", net._parse_headers(head))

    def test_headers_only_leaves_no_body(self):
        """What a HEAD returns: blocks all the way down."""
        head, body = net._split_head_body(
            "HTTP/1.1 301 Moved\r\nLocation: /b\r\n\r\n"
            "HTTP/1.1 200 OK\r\nContent-Length: 12\r\n\r\n")
        self.assertEqual(body, "")
        self.assertEqual(net._parse_headers(head).get("content-length"), "12")

    def test_a_body_with_blank_lines_survives(self):
        head, body = net._split_head_body(
            "HTTP/1.1 200 OK\r\n\r\nfirst\n\nsecond\n\nthird")
        self.assertEqual(body, "first\n\nsecond\n\nthird")

    def test_nothing_at_all(self):
        self.assertEqual(net._split_head_body(""), ("", ""))

    def test_the_status_line_is_not_a_header(self):
        h = net._parse_headers("HTTP/1.1 200 OK\r\nServer: x\r\nServer: y")
        self.assertEqual(h, {"server": "y"})


class _FakeCurl:
    """Stands in for the subprocess, recording what it was asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, args, **kw):
        self.calls.append(args)
        rc, out = self.answers[min(len(self.calls), len(self.answers)) - 1]
        return mock.Mock(returncode=rc, stdout=out, stderr="")


def _report(code, total="0.5", ttfb="0.2", url="http://x/"):
    return f"{net._REPORT}{code} {total} {ttfb} {url}"


class WhatTheCallersDependOn(unittest.TestCase):

    def test_a_reachable_page(self):
        fake = _FakeCurl((0, "HTTP/1.1 200 OK\r\nAge: 9\r\n\r\nbody"
                          + _report("200", "1.25", "0.75", "http://x/final")))
        with mock.patch.object(net.subprocess, "run", fake):
            r = net.curl_response("http://x/")
        self.assertEqual((r.status, r.body, r.seconds, r.ttfb),
                         (200, "body", 1.25, 0.75))
        self.assertEqual(r.headers["age"], "9")
        self.assertEqual(r.url, "http://x/final")
        self.assertTrue(r.ok)
        self.assertTrue(r.asked)

    def test_a_404_is_asked_but_not_ok(self):
        fake = _FakeCurl((0, "HTTP/1.1 404 Not Found\r\n\r\ngone" + _report("404")))
        with mock.patch.object(net.subprocess, "run", fake):
            r = net.curl_response("http://x/", retries=3)
        self.assertEqual(r.status, 404)
        self.assertTrue(r.asked, "a 404 is an answer")
        self.assertFalse(r.ok)
        self.assertEqual(len(fake.calls), 1,
                         "a 404 was retried; retries are for a transport"
                         " failure, and this just makes a dead link slow")

    def test_an_unreachable_host_is_zero_and_is_retried(self):
        fake = _FakeCurl((7, _report("000")))
        with mock.patch.object(net, "time", mock.Mock()), \
             mock.patch.object(net.subprocess, "run", fake):
            r = net.curl_response("http://x/", retries=3)
        self.assertEqual(r.status, 0)
        self.assertFalse(r.asked)
        self.assertEqual(len(fake.calls), 3)

    def test_a_crash_in_curl_is_not_a_status(self):
        with mock.patch.object(net.subprocess, "run",
                               side_effect=OSError("no curl")):
            r = net.curl_response("http://x/", retries=1)
        self.assertEqual((r.status, r.body), (0, ""))

    def test_head_asks_with_minus_I_and_no_dump(self):
        fake = _FakeCurl((0, "HTTP/1.1 200 OK\r\n\r\n" + _report("200")))
        with mock.patch.object(net.subprocess, "run", fake):
            net.curl_response("http://x/", method="HEAD")
        args = fake.calls[0]
        self.assertIn("-I", args)
        self.assertNotIn("-D", args)

    def test_want_body_false_discards_it_without_losing_the_headers(self):
        fake = _FakeCurl((0, "HTTP/1.1 200 OK\r\nCf-Cache-Status: HIT\r\n\r\n"
                          + _report("200")))
        with mock.patch.object(net.subprocess, "run", fake):
            r = net.curl_response("http://x/", want_body=False)
        self.assertIn("-o", fake.calls[0])
        self.assertIn("/dev/null", fake.calls[0])
        self.assertEqual(r.headers["cf-cache-status"], "HIT")

    def test_the_url_falls_back_to_what_was_asked(self):
        """No report parsed -- the answer must not be an empty address."""
        fake = _FakeCurl((0, "HTTP/1.1 200 OK\r\n\r\nbody"))
        with mock.patch.object(net.subprocess, "run", fake):
            r = net.curl_response("http://asked/")
        self.assertEqual(r.url, "http://asked/")

    def test_curl_text_is_the_body_or_none(self):
        fake = _FakeCurl((0, "HTTP/1.1 200 OK\r\n\r\nhello" + _report("200")))
        with mock.patch.object(net.subprocess, "run", fake):
            self.assertEqual(net.curl_text("http://x/"), "hello")
        fake = _FakeCurl((0, "HTTP/1.1 204 No Content\r\n\r\n" + _report("204")))
        with mock.patch.object(net.subprocess, "run", fake):
            self.assertIsNone(net.curl_text("http://x/"))


class TheUserAgent(unittest.TestCase):

    def test_one_product_token_however_it_is_tagged(self):
        for tag in (None, "cache-warmer", "linkcheck", "selfcheck"):
            self.assertTrue(net.user_agent(tag).startswith("PatentRolls/1.0"))
        self.assertIn("cache-warmer", net.user_agent("cache-warmer"))


if __name__ == "__main__":
    unittest.main()
