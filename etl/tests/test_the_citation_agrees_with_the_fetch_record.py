"""A volume must cite the site its text was actually fetched from.

THE BUG THIS WOULD HAVE CAUGHT, on the day it was written. Fifteen volumes were
fetched from `http://sdrc.lib.uiowa.edu/patentrolls/<vol>/body/` -- the
University of Iowa Libraries' Patent Rolls project -- and
`data/aalt/texts/calendar_of_patent_rolls/manifest.json` recorded exactly that
URL for every one of them, with the byte count and the SHA-256. The corpus then
told 47,279 readers the text came from `https://archive.org/details/iowa_h5v1`,
an Archive item that has never existed.

Two records of the same fact, disagreeing, and nothing compared them. Every
check in this project asked whether a source_url was WELL FORMED for the source
it claimed (`etl/verify.py:check_urls`, which passes a fabricated Archive URL
without hesitation because its shape is perfect); none asked whether the claim
matched the fetch.

WHY A MANIFEST IS THE RIGHT WITNESS. It is written by the thing that did the
work, at the moment it did it, and nothing downstream reads it -- so it cannot
have been bent to agree with the corpus. `etl.aalt.acquire` writes one entry
per text file: the url it fetched, the sha256 of what came back, the byte
count, when. That is provenance in the strict sense, and the corpus's
`source_url` is a claim about the same thing.

WHAT IS COMPARED. Hosts, not whole URLs. A manifest records a directory or a
download endpoint; a citation records the page a reader should land on, and for
the Iowa volumes it records a Wayback capture of the fetched host. Those are
allowed to differ in path and in wrapper. They are not allowed to name
different institutions.

Skips when no corpus is on the machine (CI has none), which is why the
companion live check (`scripts/source_urls_resolve.py`) exists and is run by
hand: a static test cannot tell a live URL from a dead one.
"""
from __future__ import annotations

import json
import os
import re
import unittest
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEXTS = os.path.join(ROOT, "data", "aalt", "texts")
CORPORA = ("data/rolls_public_demo.db", "data/rolls_current.db",
           "data/rolls_rebuild.db")

# Hosts that stand for the same institution. A Wayback capture is not a source:
# it is a copy of one, so it is unwrapped to the host it captured before any
# comparison (etl.urls.wayback_original).
SAME_INSTITUTION = {
    "sdrc.lib.uiowa.edu": "uiowa.edu",
    "reference.example.org": "reference.example.org",
    "reference.example.org": "reference.example.org",
    "archive.org": "archive.org",
    "www.archive.org": "archive.org",
    "ia600000.us.archive.org": "archive.org",
}


def _corpus() -> str:
    for rel in CORPORA:
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            return p
    return ""


def institution(url: str) -> str:
    """The institution a URL names, with any Wayback wrapper removed."""
    from etl.urls import wayback_original
    host = (urlsplit(wayback_original((url or "").strip())).hostname or "").lower()
    if host in SAME_INSTITUTION:
        return SAME_INSTITUTION[host]
    # ia600000.us.archive.org, web.archive.org: the registrable pair is enough
    parts = host.split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def manifests() -> dict:
    """{text filename stem: the url it was fetched from}."""
    out = {}
    if not os.path.isdir(TEXTS):
        return out
    for series in sorted(os.listdir(TEXTS)):
        path = os.path.join(TEXTS, series, "manifest.json")
        if not os.path.exists(path):
            continue
        try:
            rec = json.load(open(path, encoding="utf-8"))
        except (ValueError, OSError):
            continue
        for name, meta in (rec or {}).items():
            url = (meta or {}).get("url") or ""
            if url:
                out[re.sub(r"\.txt$", "", name)] = url
    return out


def volume_stems(conn) -> list:
    """(volume_code, the stem its text file would have, one source_url).

    A volume_code is `<series>/<ident>` where ident is the identifier the
    ingest used, which is also the text filename stem: `patent/ia_iowa_h5v1`
    -> `iowa_h5v1`, `patent/ia_calendarpatentr10offigoog` ->
    `calendarpatentr10offigoog`."""
    rows = []
    for code, url in conn.execute(
            "SELECT v.volume_code,"
            "       (SELECT e.source_url FROM entries e"
            "         WHERE e.volume_id = v.id AND e.source_url IS NOT NULL"
            "         LIMIT 1)"
            "  FROM volumes v ORDER BY v.volume_code"):
        ident = (code or "").rsplit("/", 1)[-1]
        stem = re.sub(r"^ia_", "", ident)
        rows.append((code, stem, url))
    return rows


def disagreements(rows, fetched) -> tuple[int, list]:
    """(volumes checked, complaints) for (volume_code, stem, cited_url) rows.

    A pure function on purpose. A guard that only ever runs against a corpus
    that currently passes is a guard nobody has seen work; this one is shown
    below to fail on the exact rows the corpus held before etl/provenance.py
    ran, which is the only evidence that it would have caught them."""
    checked, wrong = 0, []
    for code, stem, url in rows:
        got = fetched.get(stem)
        if not got or not url:
            continue                      # not fetched by acquire, or no claim
        checked += 1
        want, have = institution(got), institution(url)
        if want != have:
            wrong.append(f"  {code}\n"
                         f"    fetched from {got}   ({want})\n"
                         f"    but cites    {url}   ({have})")
    return checked, wrong


class TheGuardCatchesTheBugItWasWrittenFor(unittest.TestCase):
    """The rows the served corpus actually held on 22 September 2026."""

    FETCHED = {"iowa_h5v1": "http://sdrc.lib.uiowa.edu/patentrolls/h5v1/body/",
               "calendarpatentr10offigoog":
                   "https://archive.org/download/calendarpatentr10offigoog/"
                   "calendarpatentr10offigoog_djvu.txt"}

    def test_it_fails_on_the_fabricated_archive_url(self):
        checked, wrong = disagreements(
            [("patent/ia_iowa_h5v1", "iowa_h5v1",
              "https://archive.org/details/iowa_h5v1")], self.FETCHED)
        self.assertEqual(checked, 1)
        self.assertEqual(len(wrong), 1, "the original bug passed the guard")
        self.assertIn("uiowa.edu", wrong[0])
        self.assertIn("archive.org", wrong[0])

    def test_it_passes_on_the_repaired_url(self):
        from etl.urls import wayback
        checked, wrong = disagreements(
            [("patent/ia_iowa_h5v1", "iowa_h5v1",
              wayback("http://sdrc.lib.uiowa.edu/patentrolls/h5v1/body/"
                      "Henry5vol1page0001.pdf"))], self.FETCHED)
        self.assertEqual((checked, wrong), (1, []))

    def test_it_leaves_a_genuine_archive_volume_alone(self):
        checked, wrong = disagreements(
            [("patent/ia_calendarpatentr10offigoog",
              "calendarpatentr10offigoog",
              "https://archive.org/details/calendarpatentr10offigoog")],
            self.FETCHED)
        self.assertEqual((checked, wrong), (1, []))

    def test_a_volume_with_no_fetch_record_is_not_invented_into_a_fault(self):
        checked, wrong = disagreements(
            [("patent/ia_something_else", "something_else",
              "https://archive.org/details/something_else")], self.FETCHED)
        self.assertEqual((checked, wrong), (0, []))


class CitationAgreesWithTheFetchRecord(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.db = _corpus()
        if not cls.db:
            raise unittest.SkipTest("no corpus on this machine")
        cls.fetched = manifests()
        if not cls.fetched:
            raise unittest.SkipTest("no acquire manifest on this machine")

    def test_a_volume_cites_the_institution_it_was_fetched_from(self):
        from etl.db import connect
        conn = connect(self.db, readonly=True)
        try:
            rows = volume_stems(conn)
        finally:
            conn.close()
        checked, wrong = disagreements(rows, self.fetched)
        self.assertTrue(checked, "no volume could be matched to a fetch record")
        self.assertFalse(wrong,
                         f"{len(wrong)} of {checked} volumes cite an "
                         "institution they were not fetched from:\n"
                         + "\n".join(wrong))

    def test_no_entry_cites_an_archive_item_named_after_a_local_file(self):
        """The shape of the original mistake, stated so it cannot recur.

        `etl.aalt.acquire` writes `iowa_<vol>.txt`; something read that stem as
        an Archive identifier. An identifier that is one of OUR filename stems,
        rather than something archive.org told us, is the signature."""
        from etl.db import connect
        from etl.iiif import ia_identifier
        conn = connect(self.db, readonly=True)
        try:
            urls = [r[0] for r in conn.execute(
                "SELECT DISTINCT source_url FROM entries"
                " WHERE source = 'ia' AND source_url IS NOT NULL")]
        finally:
            conn.close()
        local = {s for s in self.fetched
                 if not re.match(r"^[a-z]+\d*[a-z]*\d+[a-z]*goog$", s)}
        bad = []
        for url in urls:
            ident = ia_identifier(url)
            # A stem that only the local pipeline invents (iowa_h5v1) is not an
            # Archive identifier; one the Archive genuinely serves is.
            if ident and ident.startswith("iowa_") and ident in local:
                bad.append(f"  {url}  (iowa_* is a local filename stem)")
        self.assertFalse(bad, "an Archive item named after a local text file:\n"
                              + "\n".join(bad))

    def test_the_wayback_unwrapper_finds_the_captured_host(self):
        """institution() is load-bearing; a wrapper it cannot see through
        would make every Iowa volume look like archive.org and pass."""
        self.assertEqual(
            institution("https://web.archive.org/web/2016/"
                        "http://sdrc.lib.uiowa.edu/patentrolls/h5v1/body/x.pdf"),
            "uiowa.edu")
        self.assertEqual(
            institution("https://web.archive.org/web/20160427235333id_/"
                        "http://sdrc.lib.uiowa.edu/patentrolls/h5v1/body/x.pdf"),
            "uiowa.edu")
        self.assertEqual(institution("https://archive.org/details/x"),
                         "archive.org")
        self.assertEqual(
            institution("https://reference.example.org/a/b"),
            "reference.example.org")


# ---------------------------------------------------------------------------
# The page, not the host. Comparing institutions is what the guard above does,
# and it is a test of the citation's SHAPE: `https://web.archive.org/web/2016/
# http://sdrc.lib.uiowa.edu/patentrolls/h5v1/body/Henry5vol1page9999.pdf`
# names the right institution and a page no fetch ever saw. These ask the
# fetch record itself (scripts/source_urls_resolve.py --fetched): the capture
# index `etl.aalt.discover` cached, the pages `etl.aalt.acquire` read, and the
# copy it wrote.

def _resolve():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "source_urls_resolve",
        os.path.join(ROOT, "scripts", "source_urls_resolve.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PAGE1 = "http://sdrc.lib.uiowa.edu/patentrolls/h5v1/body/Henry5vol1page0001.pdf"
PAGE216 = PAGE1.replace("page0001", "page0216")
E3V7 = "http://sdrc.lib.uiowa.edu/patentrolls/e3v7/body/Edward3vol7page0001.pdf"
H5V1 = "patent/ia_iowa_h5v1"


class ThePageIsOneTheFetchRead(unittest.TestCase):
    """Verdicts on the rows the corpus has held, judged with no network."""

    @classmethod
    def setUpClass(cls):
        cls.r = _resolve()
        k = cls.r.page_key
        cls.INDEX = {k(PAGE1): ("h5v1", 1), k(PAGE216): ("h5v1", 216),
                     k(E3V7): ("e3v7", 1)}
        cls.MISSING = {"h5v1": {216}}           # what acquire recorded

    def test_the_repaired_citation_is_on_the_record(self):
        from etl.urls import wayback
        self.assertEqual(self.r.on_record(wayback(PAGE1), self.INDEX,
                                          self.MISSING, volume="h5v1"),
                         ("", ("h5v1", 1)))

    def test_the_fabricated_archive_item_is_not(self):
        """What 47,279 entries cited until 22 September 2026."""
        fault, _ = self.r.on_record("https://archive.org/details/iowa_h5v1",
                                    self.INDEX, self.MISSING, volume="h5v1")
        self.assertEqual(fault, self.r.NOT_INDEXED)

    def test_a_page_with_the_right_shape_and_no_capture_is_not(self):
        """The host guard above passes this; the record does not."""
        from etl.urls import wayback
        url = wayback(PAGE1.replace("page0001", "page9999"))
        self.assertEqual(institution(url), "uiowa.edu")
        fault, _ = self.r.on_record(url, self.INDEX, self.MISSING)
        self.assertEqual(fault, self.r.NOT_INDEXED)

    def test_a_real_page_of_another_volume_is_not(self):
        """The right institution and a real fetched page, of another book."""
        from etl.urls import wayback
        fault, hit = self.r.on_record(wayback(PAGE1), self.INDEX,
                                      self.MISSING, volume="e3v7")
        self.assertEqual((fault, hit), (self.r.OTHER_VOLUME, ("h5v1", 1)))

    def test_a_page_the_fetch_could_not_read_is_named_as_such(self):
        from etl.urls import wayback
        fault, hit = self.r.on_record(wayback(PAGE216), self.INDEX,
                                      self.MISSING, volume="h5v1")
        self.assertEqual((fault, hit), (self.r.NOT_READ, ("h5v1", 216)))

    def test_a_port_or_a_scheme_does_not_make_another_page(self):
        """345 indexed pages are spelled with :80; a capture may be asked
        for over http. Neither may turn a right citation into a fault."""
        k = self.r.page_key
        self.assertEqual(
            k("https://web.archive.org/web/2016/"
              "http://sdrc.lib.uiowa.edu:80/patentrolls/h5v1/body/"
              "Henry5vol1page0001.pdf"), k(PAGE1))
        self.assertEqual(
            k("http://web.archive.org/web/20160427235333id_/" + PAGE1),
            k(PAGE1))

    def test_rows_are_chosen_by_volume_not_by_source_or_shape(self):
        self.assertEqual(self.r.iowa_volume(H5V1), "h5v1")
        self.assertEqual(self.r.iowa_volume("patent/ia_calendarpatentr10offigoog"),
                         "")

    def test_the_tracked_manifest_is_read_for_the_missing_pages(self):
        """Read off the committed manifest, so this runs wherever the
        repository does: h5v1 lost page 216 and e3v11 page 588."""
        missing = self.r.pages_missing()
        self.assertEqual(missing.get("h5v1"), {216})
        self.assertEqual(missing.get("e3v11"), {588})

    def _judge(self, served_sha, rows=None, copy=True, status=200):
        import tempfile
        from etl.urls import wayback
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "pdf", "h5v1"))
            path = os.path.join(d, "pdf", "h5v1", "p0001.pdf")
            if copy:
                with open(path, "wb") as fh:
                    fh.write(b"%PDF-1.3 the fetched page")
            want = self.r.sha256_of(path) if copy else ""
            if rows is None:
                rows = [{"url": wayback(PAGE1), "source": "uiowa",
                         "volumes": H5V1, "entries": 2381},
                        # an Archive volume is the HEAD pass's, not this one's
                        {"url": "https://archive.org/details/"
                                "calendarpatentr10offigoog",
                         "source": "ia",
                         "volumes": "patent/ia_calendarpatentr10offigoog",
                         "entries": 9}]
            ask = lambda url: ((want if served_sha == "same" else served_sha),
                               url, status)
            return self.r.judge_fetched(rows, self.INDEX, self.MISSING, d,
                                        ask=ask)

    def test_the_same_bytes_pass_and_an_archive_volume_is_not_judged(self):
        judged = self._judge("same")
        self.assertEqual([r["verdict"] for r in judged], [self.r.SAME_BYTES])
        self.assertEqual(self.r.report_fetched(judged), 0)

    def test_other_bytes_at_the_address_fail(self):
        judged = self._judge("0" * 64)
        self.assertEqual([r["verdict"] for r in judged], [self.r.OTHER_BYTES])
        self.assertEqual(self.r.report_fetched(judged), 1)

    def test_a_reingested_volume_is_judged_whatever_its_source_says(self):
        """etl.aalt.ingest writes source='ia' and an archive.org address for
        any volume; a re-ingest of h5v1 must fail, not be skipped."""
        judged = self._judge("same", rows=[
            {"url": "https://archive.org/details/iowa_h5v1", "source": "ia",
             "volumes": H5V1, "entries": 2381}])
        self.assertEqual([r["verdict"] for r in judged], [self.r.NOT_INDEXED])
        self.assertEqual(self.r.report_fetched(judged), 1)

    def test_an_entry_that_cites_nothing_is_counted_and_fails(self):
        judged = self._judge("same", rows=[
            {"url": "", "source": "uiowa", "volumes": H5V1, "entries": 7}])
        self.assertEqual([r["verdict"] for r in judged], [self.r.NO_CITATION])
        self.assertEqual(self.r.report_fetched(judged), 1)

    def test_no_copy_on_this_machine_is_unjudged_not_a_pass(self):
        judged = self._judge("same", copy=False)
        self.assertEqual([r["verdict"] for r in judged], [self.r.NO_COPY])
        self.assertEqual(self.r.report_fetched(judged), 2)

    def test_a_refusal_is_not_a_pass_and_not_a_fault(self):
        """web.archive.org stopped answering after ten addresses on
        2026-10-27; reported as unjudged (exit 2), never as dead or fine."""
        judged = self._judge("")
        self.assertEqual([r["verdict"] for r in judged], [self.r.NOT_ASKED])
        self.assertEqual(self.r.report_fetched(judged), 2)

    def test_an_address_that_answers_404_is_dead_not_unasked(self):
        judged = self._judge("", status=404)
        self.assertEqual([r["verdict"] for r in judged], [self.r.NOT_SERVED])
        self.assertEqual(self.r.report_fetched(judged), 1)

    def test_a_rate_limit_is_unasked_not_dead(self):
        judged = self._judge("", status=429)
        self.assertEqual([r["verdict"] for r in judged], [self.r.NOT_ASKED])

    def test_nothing_judged_is_not_a_pass(self):
        self.assertEqual(self.r.report_fetched([]), 2)

    def test_no_index_here_judges_nothing_and_fetches_nothing(self):
        """`wayback_index` fetches today's index live when its cache is
        absent, and today's index is not the record of the fetch. An empty
        and a dangling --cache are both exit 2, and nothing is written."""
        import sqlite3
        import tempfile
        from etl.urls import wayback
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "c.db")
            conn = sqlite3.connect(db)
            conn.executescript(
                "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
                "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INT,"
                " source TEXT, source_url TEXT);"
                f"INSERT INTO volumes VALUES (1, '{H5V1}');"
                f"INSERT INTO entries VALUES (1, 1, 'uiowa', '{wayback(PAGE1)}');")
            conn.commit()
            conn.close()
            empty = os.path.join(d, "empty")
            os.makedirs(empty)
            dangling = os.path.join(d, "dangling")
            os.symlink(os.path.join(d, "nowhere"), dangling)
            from unittest import mock
            from etl.aalt import discover

            def live(*a, **k):
                raise AssertionError("asked the archive for today's index")
            for cache in (empty, dangling):
                with mock.patch.object(discover, "curl_text", live):
                    self.assertEqual(self.r.main(["--db", db, "--fetched",
                                                  "--cache", cache]), 2)
            self.assertEqual(os.listdir(empty), [])
            self.assertFalse(os.path.exists(os.path.join(d, "nowhere")))


class TheCheckChoosesItsRowsFromTheCorpus(unittest.TestCase):
    """`main --fetched` end to end, on a corpus and a fetch record built here,
    with the network replaced. These pin the SQL: a filter on `source` or on
    a non-NULL `source_url` would choose the very rows the 22 September bug
    and a lost citation leave behind, and pass them."""

    @classmethod
    def setUpClass(cls):
        cls.r = _resolve()

    def _main(self, entries):
        """entries: [(volume_code, source, source_url)]. Returns (exit, out)."""
        import contextlib
        import io
        import sqlite3
        import tempfile
        from unittest import mock
        from etl.aalt.discover import IOWA_PREFIX, index_cache_path
        with tempfile.TemporaryDirectory() as d:
            cache = os.path.join(d, "cache")
            os.makedirs(os.path.join(cache, "pdf", "h5v1"))
            with open(index_cache_path(IOWA_PREFIX, cache), "w") as fh:
                fh.write(f"20160427235333 {PAGE1}\n")
            copy = os.path.join(cache, "pdf", "h5v1", "p0001.pdf")
            with open(copy, "wb") as fh:
                fh.write(b"%PDF-1.3 the fetched page")
            want = self.r.sha256_of(copy)
            db = os.path.join(d, "c.db")
            conn = sqlite3.connect(db)
            conn.executescript(
                "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
                "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INT,"
                " source TEXT, source_url TEXT);")
            codes = {}
            for code, src, url in entries:
                vid = codes.setdefault(code, len(codes) + 1)
                conn.execute("INSERT OR IGNORE INTO volumes VALUES (?, ?)",
                             (vid, code))
                conn.execute("INSERT INTO entries (volume_id, source, source_url)"
                             " VALUES (?, ?, ?)", (vid, src, url))
            conn.commit()
            conn.close()
            out = io.StringIO()
            fake = lambda url: (want, url, 200)
            with mock.patch.object(self.r, "served", fake), \
                    contextlib.redirect_stdout(out):
                code = self.r.main(["--db", db, "--fetched", "--cache", cache])
            return code, out.getvalue()

    def test_the_repaired_corpus_passes(self):
        from etl.urls import wayback
        code, out = self._main([(H5V1, "uiowa", wayback(PAGE1))] * 2)
        self.assertEqual(code, 0, out)
        self.assertIn("held by 2 entries", out)

    def test_an_entry_with_no_citation_is_chosen_and_fails(self):
        from etl.urls import wayback
        code, out = self._main([(H5V1, "uiowa", wayback(PAGE1)),
                                (H5V1, "uiowa", None)])
        self.assertEqual(code, 1, out)
        self.assertIn(self.r.NO_CITATION, out)

    def test_a_reingested_row_saying_ia_is_chosen_and_fails(self):
        from etl.urls import wayback
        code, out = self._main([(H5V1, "uiowa", wayback(PAGE1)),
                                (H5V1, "ia", "https://archive.org/details/iowa_h5v1")])
        self.assertEqual(code, 1, out)
        self.assertIn(self.r.NOT_INDEXED, out)

    def test_an_iowa_row_it_cannot_place_is_unjudged_not_passed(self):
        """The second review's fixture: a code the volume pattern does not
        read, and a `uiowa` row in a volume not named ia_iowa_."""
        from etl.urls import wayback
        code, out = self._main([
            (H5V1, "uiowa", wayback(PAGE1)),
            ("patent/ia_iowa_h5v1_2", "ia", "https://archive.org/details/iowa_h5v1"),
            ("patent/ia_iowa_h5v1_2", "ia", None),
            ("patent/iowa_h6v1", "uiowa", None)])
        self.assertEqual(code, 2, out)
        self.assertIn(self.r.UNPLACED, out)
        self.assertIn("held by 4 entries", out)

    def test_source_beside_fetched_is_refused(self):
        self.assertEqual(self.r.main(["--db", "x", "--fetched",
                                      "--source", "uiowa"]), 2)


class EveryIowaCitationIsAPageTheFetchRead(unittest.TestCase):
    """The served corpus, against the fetch record on this machine. Offline:
    the bytes a citation serves today are `--fetched`'s to compare."""

    @classmethod
    def setUpClass(cls):
        cls.db = _corpus()
        if not cls.db:
            raise unittest.SkipTest("no corpus on this machine")
        cls.r = _resolve()
        cls.index, cls.missing = cls.r.fetch_record()
        if not cls.index:
            raise unittest.SkipTest("no capture index of the Iowa site here")

    def test_every_iowa_citation_names_its_own_volumes_page_and_was_read(self):
        from etl.aalt.acquire import page_copy
        rows = self.r.iowa_rows(self.db)
        self.assertTrue(rows, "no Iowa volume in the corpus")
        bad = []
        for r in rows:
            if not r["url"]:
                bad.append(f"  {r['entries']:,} entries of {r['volumes']}"
                           " cite nothing")
                continue
            fault, hit = self.r.on_record(r["url"], self.index, self.missing,
                                          volume=self.r.iowa_volume(r["volumes"]))
            if fault:
                bad.append(f"  {r['entries']:,} entries  {fault}\n    {r['url']}")
                continue
            copy = page_copy(*hit)
            if os.path.isfile(copy):
                with open(copy, "rb") as fh:
                    if fh.read(5) != b"%PDF-":
                        bad.append(f"  {r['url']}\n    copy is not a PDF")
        self.assertFalse(bad, f"{len(bad)} of {len(rows)} Iowa citations are"
                              " not a page the fetch read:\n" + "\n".join(bad))


if __name__ == "__main__":
    unittest.main()
