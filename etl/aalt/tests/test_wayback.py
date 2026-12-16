"""Reading a dead library site out of the Wayback Machine.

The University of Iowa served the Calendar of Patent Rolls one printed page at
a time; the site is gone and the Internet Archive's crawl of it is not. These
tests pin the three things that decide whether an assembled volume is a book or
a plausible-looking hole: the page index, the guard against error pages, and
the order the pages go back together in. Nothing here touches the network.
"""
import json

import pytest

from etl.aalt import acquire, discover


# ---------------------------------------------------------------- the index

CDX = """\
20160427222528 http://sdrc.lib.uiowa.edu/patentrolls/e3v10/body/Edward3vol10page0001.pdf
20160427222529 http://sdrc.lib.uiowa.edu/patentrolls/e3v10/body/Edward3vol10page0012.pdf
20160427222530 http://sdrc.lib.uiowa.edu/patentrolls/e3v10/body/Edward3vol10page0002.pdf
20160427222307 http://sdrc.lib.uiowa.edu/patentrolls/h3v6/body/new/Henry3vol6page0001.pdf
20160427222532 http://sdrc.lib.uiowa.edu/patentrolls/e3v10/catalog/Edward3vol10catalog0001.pdf
20160427222533 http://sdrc.lib.uiowa.edu/patentrolls/e3v10/front/Edward3vol10front0001.pdf
"""


def _index(monkeypatch, body=CDX):
    monkeypatch.setattr(discover, "wayback_index",
                        lambda prefix, cache_dir=None: [
                            tuple(line.split()) for line in body.splitlines()])
    return discover.iowa_volumes(cache_dir=None)


def test_pages_are_grouped_by_volume_and_keyed_on_the_printed_number(monkeypatch):
    vols = _index(monkeypatch)
    assert sorted(vols["e3v10"]) == [1, 2, 12]
    assert vols["e3v10"][12][0] == "20160427222529"


def test_a_rescanned_volume_in_a_subdirectory_is_not_dropped(monkeypatch):
    """Henry III vol VI lives under body/new/. A pattern that did not allow for
    that lost the whole volume and said nothing about it."""
    assert sorted(_index(monkeypatch)["h3v6"]) == [1]


def test_only_the_calendar_body_is_indexed(monkeypatch):
    """front matter and the catalogue are a different document from the roll."""
    assert sorted(_index(monkeypatch)) == ["e3v10", "h3v6"]


def test_an_error_page_from_the_cdx_endpoint_is_never_cached(monkeypatch, tmp_path):
    """The endpoint answers 503 and 504 often. Caching one would file the site
    as permanently gone, which is exactly the mistake this hunt undid."""
    monkeypatch.setattr(discover, "curl_text",
                        lambda *a, **k: "<html><body><h1>504</h1></body></html>")
    with pytest.raises(OSError):
        discover.wayback_index("example.com/x", cache_dir=str(tmp_path))
    assert not list(tmp_path.glob("cdx_*.txt"))


# ------------------------------------------------------------- the PDF guard

MINIMAL_PDF = (b"%PDF-1.4\n"
               b"1 0 obj<</Title(\xfe\xff\x00p\x00.\x00 \x006)"
               b"/Subject(\xfe\xff\x001\x003\x005\x004\x00-\x001\x003\x005\x008)>>endobj\n"
               b"trailer<</Info 1 0 R>>\n%%EOF\n" + b" " * 500)


def test_pdf_metadata_is_read_out_of_utf16(tmp_path):
    p = tmp_path / "p0006.pdf"
    p.write_bytes(MINIMAL_PDF)
    assert acquire.pdf_meta(p, "Subject") == "1354-1358"
    assert acquire.pdf_meta(p, "Title") == "p. 6"
    assert acquire.pdf_meta(p, "Author") == ""


def test_an_html_error_page_is_not_mistaken_for_a_page_image(tmp_path):
    """curl exits 0 on a body it was handed; without the magic-number test an
    error page saved as p0231.pdf is skipped as complete for ever."""
    good, bad = tmp_path / "a.pdf", tmp_path / "b.pdf"
    good.write_bytes(MINIMAL_PDF)
    bad.write_text("<html>Sorry, that page is not archived</html>")
    assert acquire._is_pdf(good)
    assert not acquire._is_pdf(bad)


def test_a_landed_error_page_is_deleted_rather_than_kept(monkeypatch, tmp_path):
    dest = tmp_path / "p0001.pdf"

    def fake_curl(url, path, **kw):
        open(path, "w").write("<html>404</html>")
        return True

    monkeypatch.setattr(acquire, "curl_to_file", fake_curl)
    assert acquire.wayback_fetch("2016", "http://x/y.pdf", dest, backoff=()) is False
    assert not dest.exists()


def test_a_refusal_is_waited_out_before_a_page_is_called_missing(monkeypatch, tmp_path):
    """web.archive.org stops answering this IP entirely above about three
    concurrent requests. Treating that as 'page missing' would assemble a book
    out of whichever pages happened to arrive."""
    slept, tries = [], []
    monkeypatch.setattr(acquire.time, "sleep", slept.append)

    def flaky(url, path, **kw):
        tries.append(url)
        if len(tries) < 3:
            return False                      # connection refused, no status
        open(path, "wb").write(MINIMAL_PDF)
        return True

    monkeypatch.setattr(acquire, "curl_to_file", flaky)
    assert acquire.wayback_fetch("2016", "http://x/y.pdf", tmp_path / "p.pdf",
                                 backoff=(5, 15, 45))
    assert slept == [5, 15]
    assert len(tries) == 3


def test_a_cached_page_costs_no_request(monkeypatch, tmp_path):
    dest = tmp_path / "p0001.pdf"
    dest.write_bytes(MINIMAL_PDF)

    def explode(*a, **k):
        raise AssertionError("re-fetched a page already on disk")

    monkeypatch.setattr(acquire, "curl_to_file", explode)
    assert acquire.wayback_fetch("2016", "http://x/y.pdf", dest)


# ---------------------------------------------------------- assembling a book

def test_a_volume_assembles_in_the_printed_page_order(monkeypatch, tmp_path):
    """The crawl order is not the book's order: page 12 was captured before
    page 2. A volume read out of order would date itself by scattering."""
    pages = {1: ("t", "u1"), 2: ("t", "u2"), 12: ("t", "u12")}
    monkeypatch.setattr(acquire, "wayback_fetch",
                        lambda ts, url, path, **k: (path.parent.mkdir(parents=True, exist_ok=True),
                                                    path.write_bytes(MINIMAL_PDF), True)[-1])
    monkeypatch.setattr(acquire, "pdf_text",
                        lambda path: f"page {int(path.stem[1:])}\n")
    dest = tmp_path / "iowa_e3v10.txt"
    rec = acquire.assemble_volume("e3v10", pages, dest,
                                  cache_dir=tmp_path / "cache", jobs=1)
    assert dest.read_text().split("\f") == ["page 1\n", "page 2\n", "page 12\n"]
    assert rec["pages_indexed"] == 3 and rec["pages_read"] == 3
    assert rec["pages_missing"] == []


def test_a_page_with_no_text_layer_is_recorded_as_missing(monkeypatch, tmp_path):
    """An image-only plate is not a reading failure to be papered over: it is a
    hole, and the manifest has to say which page."""
    pages = {1: ("t", "u1"), 2: ("t", "u2")}
    monkeypatch.setattr(acquire, "wayback_fetch",
                        lambda ts, url, path, **k: (path.parent.mkdir(parents=True, exist_ok=True),
                                                    path.write_bytes(MINIMAL_PDF), True)[-1])
    monkeypatch.setattr(acquire, "pdf_text",
                        lambda path: "" if path.stem == "p0002" else "text\n")
    rec = acquire.assemble_volume("e3v10", pages, tmp_path / "v.txt",
                                  cache_dir=tmp_path / "cache", jobs=1)
    assert rec["pages_read"] == 1 and rec["pages_missing"] == [2]


# ------------------------------------------------------------------ the plan

def test_a_rejected_volume_stays_rejected(tmp_path, monkeypatch):
    """These CSVs carry a curator's decisions; a re-run must never undo one."""
    csv_path = tmp_path / "wayback_candidates.csv"
    csv_path.write_text(
        "site,volume,series,reign,year_first,year_last,pages,page_first,"
        "page_last,index_url,status,decided_by,note\n"
        "iowa,e3v10,Calendar of Patent Rolls,Edward III,1354,1358,658,1,658,u,proposed,x,\n"
        "iowa,e3v11,Calendar of Patent Rolls,Edward III,1358,1361,588,1,588,u,rejected,a human,\n")
    monkeypatch.setattr(discover, "WAYBACK_OUT", str(csv_path))
    plan = acquire.load_wayback_plan(None, None)
    assert [r["volume"] for r in plan] == ["e3v10"]


def test_the_manifest_records_where_every_page_came_from(monkeypatch, tmp_path):
    """A fetch nobody can retrace is not a source. The count of pages the index
    promised, the count that landed and the holes all go on the record."""
    pages = {1: ("t", "u1"), 2: ("t", "u2")}
    monkeypatch.setattr(acquire, "wayback_fetch",
                        lambda ts, url, path, **k: (path.parent.mkdir(parents=True, exist_ok=True),
                                                    path.write_bytes(MINIMAL_PDF), True)[-1])
    monkeypatch.setattr(acquire, "pdf_text", lambda path: "text\n")
    rec = acquire.assemble_volume("e3v10", pages, tmp_path / "v.txt",
                                  cache_dir=tmp_path / "cache", jobs=1)
    assert set(rec) == {"pages_indexed", "pages_read", "pages_missing",
                        "bytes", "sha256"}
    assert len(rec["sha256"]) == 64
    assert json.dumps(rec)                    # manifest-serialisable
