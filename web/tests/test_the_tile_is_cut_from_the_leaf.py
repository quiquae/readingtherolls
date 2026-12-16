"""The deep zoom cuts its tiles from the leaf's own image, and never asks the
Archive's image service for one.

On 21 November 2026 the live site answered 404 for every tile of every leaf it
held no copy of: the tiles were asked of the Archive at the `<identifier>$<leaf>`
address, which answered `info.json` 200 and every image 404. The id that
info.json names answered 504 after 60 seconds, three times running for leaf 12
of cu31924091767933 on 23 November, while the same leaf's jp2 from the item's
zip came back in 2.0 seconds. So a leaf with no copy here is taken from the zip
once, kept, and cut here; and an Archive that sends nothing is a 503 that says
when to ask again, not a 404 that says the page does not exist.

No test here touches the network: every outbound call is a fake that records
what it was asked.
"""
from __future__ import annotations

import io
import shutil
import sqlite3

import pytest
from PIL import Image

from etl import iiif
import web.facsimile as F

IDENT = "cu31924091767933"
LEAF = 12
# The id leaf 12's info.json gave on 23 November 2026, byte for byte.
SERVICE_ID = ("https://iiif.archive.org/image/iiif/3/cu31924091767933%2f"
              "cu31924091767933_jp2.zip%2fcu31924091767933_jp2%2f"
              "cu31924091767933_0012.jp2")
MEMBER = ("cu31924091767933_jp2.zip/cu31924091767933_jp2/"
          "cu31924091767933_0012.jp2")


# --- etl.iiif: where a leaf's own image is ----------------------------------

def test_the_member_is_read_off_the_service_id():
    assert iiif.member_of_service_id(SERVICE_ID, IDENT, LEAF) == MEMBER


@pytest.mark.parametrize("sid, ident, leaf", [
    (SERVICE_ID.replace("iiif.archive.org", "iiif.example.org"), IDENT, LEAF),
    (SERVICE_ID.replace("/image/iiif/3/", "/iiif/3/"), IDENT, LEAF),
    (SERVICE_ID, "calendarofclose01grea", LEAF),           # another item
    (SERVICE_ID, IDENT, 13),                               # another leaf
    (SERVICE_ID.replace("_0012.jp2", "_0012.jpg"), IDENT, LEAF),
    (SERVICE_ID.replace("_jp2%2fcu31924091767933_0012",
                        "_jp2%2fother_0012"), IDENT, LEAF),  # stems disagree
    (SERVICE_ID.replace("cu31924091767933_jp2.zip%2f",
                        "..%2f..%2fcu31924091767933_jp2.zip%2f"), IDENT, LEAF),
    ("", IDENT, LEAF),
    (None, IDENT, LEAF),
    (SERVICE_ID, "bad/../id", LEAF),
])
def test_a_service_id_that_is_not_this_leaf_names_nothing(sid, ident, leaf):
    assert iiif.member_of_service_id(sid, ident, leaf) is None


def test_an_uploaders_stem_with_spaces_is_still_a_member():
    stem = "Calendar of Fine Rolls, Vol 6 - Edward III (1347-1356)"
    sid = (iiif.IA_IMAGE_SERVICE + "finerolls6%2f"
           + "%2f".join([f"{stem}_jp2.zip", f"{stem}_jp2", f"{stem}_0101.jp2"])
           .replace(" ", "%20"))
    assert (iiif.member_of_service_id(sid, "finerolls6", 101)
            == iiif.jp2_member(stem, 101))


def test_the_stem_is_the_items_one_jp2_zip():
    files = [{"name": f"{IDENT}_djvu.xml"}, {"name": f"{IDENT}_jp2.zip"},
             {"name": f"{IDENT}.pdf"}]
    assert iiif.stem_of_files(files) == IDENT
    assert iiif.jp2_member(IDENT, LEAF) == MEMBER
    assert iiif.stem_of_files([]) is None
    assert iiif.stem_of_files(None) is None
    assert iiif.stem_of_files(files + [{"name": "second_jp2.zip"}]) is None
    assert iiif.stem_of_files([{"name": "sub/dir_jp2.zip"}]) is None
    assert iiif.stem_of_files([{"name": "_jp2.zip"}]) is None


# --- web.facsimile: the leaf taken once, the tiles cut here ------------------

class FakeArchive:
    """Stands in for etl.net: answers the file list and the zip member, and
    records every URL asked of it."""

    def __init__(self, files=True, info=None, jp2=True, size=(1788, 2767)):
        self.files, self.info, self.jp2, self.size = files, info, jp2, size
        self.asked: list[str] = []
        self.waits: list[float] = []

    def curl_json(self, url, cache_path=None, **kw):
        self.asked.append(url)
        self.waits.append(kw.get("timeout", 40) * kw.get("retries", 1))
        if url.endswith("/files"):
            return {"result": [{"name": f"{IDENT}_jp2.zip"}]} if self.files else {}
        if url.endswith("/info.json"):
            return self.info or {}
        return {}

    def curl_to_file(self, url, dest, **kw):
        self.asked.append(url)
        self.waits.append(kw.get("timeout", 90) * kw.get("retries", 1)
                          + 2 * (kw.get("retries", 1) - 1))     # its back-off
        if not self.jp2:
            return False
        Image.new("L", self.size, color=200).save(dest, "JPEG2000")
        return True


@pytest.fixture()
def archive(monkeypatch):
    fake = FakeArchive()
    monkeypatch.setattr(F.net, "curl_json", fake.curl_json)
    monkeypatch.setattr(F.net, "curl_to_file", fake.curl_to_file)
    _forget()
    yield fake
    _forget()


def _forget():
    """The proxy's memory is per process: a leaf that failed, the leaves held
    while the cache is full, which local copies decode. Each test starts clean."""
    F._failed.clear()
    F._recent.clear()
    F._whole.cache_clear()
    F._iiif_cache_bytes.clear()


def _jpeg(data):
    assert data and data[:2] == b"\xff\xd8"
    return Image.open(io.BytesIO(data))


def test_a_leaf_with_no_copy_here_is_taken_from_the_zip_once(tmp_path, archive):
    doc = F._iiif_info(tmp_path, IDENT, LEAF, "https://x/facsimile/iiif/a/12")
    assert (doc["width"], doc["height"]) == (1788, 2767)
    assert _jpeg(F._iiif_tile(tmp_path, IDENT, LEAF, "0,0,512,512", "256,",
                              "0", "default.jpg")).size == (256, 256)
    assert _jpeg(F._iiif_tile(tmp_path, IDENT, LEAF, "512,512,512,512", "256,",
                              "0", "default.jpg")).size == (256, 256)
    downloads = [u for u in archive.asked if u.endswith(".jp2")]
    assert downloads == [f"https://archive.org/download/{IDENT}/{MEMBER}"]
    # the item's file list, once, and no leaf's info.json: that is the slow one
    assert archive.asked[0] == f"https://archive.org/metadata/{IDENT}/files"
    assert not [u for u in archive.asked if u.endswith("/info.json")]
    assert (tmp_path / "iiif_cache" / "leaves" / f"{IDENT}_leaf{LEAF}.jpg").exists()


def test_the_image_service_is_asked_for_no_tile(tmp_path, archive):
    archive.files = False                 # so the info.json is asked too
    archive.info = {"id": SERVICE_ID, "width": 1788, "height": 2767}
    assert F._iiif_tile(tmp_path, IDENT, LEAF, "full", "max", "0", "default.jpg")
    for url in archive.asked:
        assert "/default.jpg" not in url and "/full/" not in url, url
    assert [u for u in archive.asked if u.endswith(".jp2")] == [
        f"https://archive.org/download/{IDENT}/{MEMBER}"]


def test_the_info_json_names_the_member_where_the_file_list_does_not(
        tmp_path, archive):
    archive.files = False
    archive.info = {"id": SERVICE_ID}
    assert F._member(tmp_path, IDENT, LEAF) == MEMBER
    archive.info = {"id": SERVICE_ID.replace("_0012.jp2", "_0013.jp2")}
    shutil.rmtree(tmp_path / "iiif_cache", ignore_errors=True)
    assert F._member(tmp_path, IDENT, LEAF) is None


def test_a_viewers_tiles_of_one_cold_leaf_make_one_download(tmp_path, archive):
    """A viewer asks for a leaf's tiles all at once; the first request fetches
    the leaf and the others wait for it rather than each fetching it again."""
    import threading
    import time
    slow = archive.curl_to_file

    def slower(url, dest, **kw):
        time.sleep(0.3)
        return slow(url, dest, **kw)
    F.net.curl_to_file = slower                  # the fixture restores it
    got = []
    ts = [threading.Thread(target=lambda r=r: got.append(F._iiif_tile(
        tmp_path, IDENT, LEAF, r, "128,", "0", "default.jpg")))
        for r in ("0,0,512,512", "512,0,512,512", "0,512,512,512", "512,512,512,512")]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(got) == 4 and all(_jpeg(g).size == (128, 128) for g in got)
    assert len([u for u in archive.asked if u.endswith(".jp2")]) == 1


def test_an_archive_that_sends_nothing_is_not_a_missing_page(tmp_path, archive):
    archive.jp2 = False
    with pytest.raises(F.ScanUnavailable):
        F._iiif_tile(tmp_path, IDENT, LEAF, "0,0,512,512", "256,", "0",
                     "default.jpg")
    with pytest.raises(F.ScanUnavailable):
        F._iiif_info(tmp_path, IDENT, LEAF, "https://x/i")
    assert not (tmp_path / "iiif_cache" / "leaves" / f"{IDENT}_leaf{LEAF}.jpg").exists()


def test_a_download_that_is_no_image_leaves_nothing_behind(tmp_path, archive):
    def junk(url, dest, **kw):
        archive.asked.append(url)
        with open(dest, "wb") as fh:
            fh.write(b"<html>503</html>" * 1000)
        return True
    F.net.curl_to_file = junk
    with pytest.raises(F.ScanUnavailable):
        F._iiif_info(tmp_path, IDENT, LEAF, "https://x/i")
    assert list((tmp_path / "iiif_cache" / "leaves").iterdir()) == []


def test_a_leaf_the_archive_did_not_send_is_not_asked_again_at_once(
        tmp_path, archive):
    archive.jp2 = False
    for _ in range(3):
        with pytest.raises(F.ScanUnavailable):
            F._iiif_tile(tmp_path, IDENT, LEAF, "full", "max", "0", "default.jpg")
    assert len([u for u in archive.asked if u.endswith(".jp2")]) == 1
    F._failed[(IDENT, LEAF)] -= F._FAILED_FOR_SECONDS + 1      # a minute on
    archive.jp2 = True
    assert F._iiif_tile(tmp_path, IDENT, LEAF, "full", "max", "0", "default.jpg")


def test_the_longest_wait_is_shorter_than_the_edges(tmp_path, archive):
    """Cloudflare gives the origin 100 seconds. A leaf whose file list names no
    zip and whose jp2 does not come asks three things, and their timeouts
    together must leave room to answer with the 503, or the reader gets the
    edge's 524 instead."""
    archive.files, archive.jp2 = False, False
    archive.info = {"id": SERVICE_ID}
    with pytest.raises(F.ScanUnavailable):
        F._iiif_info(tmp_path, IDENT, LEAF, "https://x/i")
    assert len(archive.waits) == 3 and sum(archive.waits) <= 90


def test_a_malformed_target_is_never_fetched(tmp_path, archive):
    for ident, leaf in (("bad/../id", LEAF), (IDENT, -1), (IDENT, 10 ** 6)):
        with pytest.raises(F.ScanUnavailable):
            F._leaf_from_the_archive(tmp_path, ident, leaf)
    assert archive.asked == []


def test_an_image_that_does_not_decode_is_not_described(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "_the_leaf", lambda *a: b"not an image at all" * 50)
    with pytest.raises(F.ScanUnavailable):
        F._iiif_info(tmp_path, IDENT, LEAF, "https://x/i")


def test_a_sixteen_bit_leaf_keeps_its_tones(tmp_path, archive):
    def deep(url, dest, **kw):
        archive.asked.append(url)
        Image.new("I;16", (600, 900), color=30000).save(dest, "JPEG2000")
        return True
    F.net.curl_to_file = deep
    tile = _jpeg(F._iiif_tile(tmp_path, IDENT, LEAF, "full", "max", "0",
                              "gray.jpg"))
    assert abs(tile.getpixel((300, 450)) - 30000 // 256) <= 2


def test_a_request_outside_the_grammar_asks_nothing(tmp_path, archive):
    for region, size, rot, q in [("0,0,512", "256,", "0", "default.jpg"),
                                 ("full", "max", "90", "default.jpg"),
                                 ("full", "max", "0", "default.tif"),
                                 ("../x", "max", "0", "default.jpg")]:
        assert F._iiif_tile(tmp_path, IDENT, LEAF, region, size, rot, q) is None
    assert F._iiif_tile(tmp_path, "bad/../id", LEAF, "full", "max", "0",
                        "default.jpg") is None
    assert archive.asked == []


def test_a_full_cache_still_serves_the_tile(tmp_path, archive, monkeypatch):
    """Nothing is kept on disk; the leaf is held in memory, so a viewer's tiles
    of it still make one download, and the cache is not walked again on every
    refusal."""
    monkeypatch.setattr(F, "_IIIF_TILE_BUDGET_BYTES", 0)
    walks = []
    real = F.Path.rglob
    monkeypatch.setattr(F.Path, "rglob", lambda self, pat: walks.append(1) or real(self, pat))
    for r in ("0,0,512,512", "512,0,512,512", "0,512,512,512"):
        assert _jpeg(F._iiif_tile(tmp_path, IDENT, LEAF, r, "256,", "0",
                                  "default.jpg")).size == (256, 256)
    assert F._iiif_info(tmp_path, IDENT, LEAF, "https://x/i")["width"] == 1788
    assert not (tmp_path / "iiif_cache" / "leaves"
                / f"{IDENT}_leaf{LEAF}.jpg").exists()
    assert len([u for u in archive.asked if u.endswith(".jp2")]) == 1
    assert len(walks) == 1


@pytest.mark.parametrize("damage", ["no header", "cut short"])
def test_a_local_copy_that_does_not_decode_is_passed_over(tmp_path, archive,
                                                          damage):
    local = tmp_path / "aalt" / "tess_cache"
    local.mkdir(parents=True)
    copy = local / f"{IDENT}_leaf{LEAF}.jpg"
    if damage == "no header":
        copy.write_bytes(b"\xff\xd8" + b"\0" * 4000)
    else:                                  # a sound header, then the file stops
        buf = io.BytesIO()
        Image.effect_noise((1788, 2767), 64).save(buf, "JPEG", quality=90)
        copy.write_bytes(buf.getvalue()[:len(buf.getvalue()) // 2])
        assert Image.open(copy).size == (1788, 2767)      # the header reads
    assert _jpeg(F._iiif_tile(tmp_path, IDENT, LEAF, "0,1024,512,512", "256,",
                              "0", "default.jpg")).size == (256, 256)
    assert [u for u in archive.asked if u.endswith(".jp2")]


def test_the_ocrs_own_copy_needs_the_archive_for_nothing(tmp_path, archive):
    local = tmp_path / "aalt" / "tess_cache"
    local.mkdir(parents=True)
    Image.new("L", (900, 1400), color=180).save(local / f"{IDENT}_leaf{LEAF}.jpg")
    assert F._iiif_info(tmp_path, IDENT, LEAF, "https://x/i")["width"] == 900
    assert F._iiif_tile(tmp_path, IDENT, LEAF, "full", "max", "0", "default.jpg")
    assert archive.asked == []


# --- the route: what a reader is told ----------------------------------------

@pytest.fixture()
def app_client(db_path, tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    db = tmp_path / "corpus.db"
    shutil.copy(db_path, db)
    conn = sqlite3.connect(db)
    if "leaf" not in {r[1] for r in conn.execute("PRAGMA table_info(entries)")}:
        conn.execute("ALTER TABLE entries ADD COLUMN leaf INTEGER")
    first, second = [r[0] for r in conn.execute(
        "SELECT id FROM entries ORDER BY id LIMIT 2")]
    for row, leaf in ((first, LEAF), (second, LEAF + 2)):  # leaves 12 and 14
        conn.execute("UPDATE entries SET source = 'ia', source_url = ?, leaf = ?"
                     " WHERE id = ?", (f"https://archive.org/details/{IDENT}",
                                       leaf, row))
    conn.commit()
    conn.close()
    monkeypatch.setenv("ROLLS_DB", str(db))
    from web.app import create_app
    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


def test_the_route_says_when_to_ask_again(app_client, archive):
    archive.jp2 = False
    base = f"/facsimile/iiif/{IDENT}/{LEAF}"
    for url in (f"{base}/info.json", f"{base}/0,0,512,512/256,/0/default.jpg"):
        r = app_client.get(url)
        assert r.status_code == 503, url
        assert r.headers["retry-after"] == "30"
        assert r.headers["cache-control"] == "no-store"
        assert "has not sent this page" in r.text


def test_the_route_serves_a_tile_it_cut(app_client, archive):
    base = f"/facsimile/iiif/{IDENT}/{LEAF}"
    info = app_client.get(f"{base}/info.json")
    assert info.status_code == 200 and info.json()["width"] == 1788
    assert info.json()["id"].endswith(base)
    tile = app_client.get(f"{base}/0,0,512,512/256,/0/default.jpg")
    assert tile.status_code == 200 and tile.headers["content-type"] == "image/jpeg"
    assert app_client.get(f"{base}/0,0,512/256,/0/default.jpg").status_code == 404
    assert app_client.get(f"/facsimile/iiif/{IDENT}x/{LEAF}/info.json").status_code == 404


def test_a_leaf_outside_the_cited_pages_is_refused_before_anything_is_asked(
        app_client, archive):
    """The Archive answers a member its zip lacks 503, like a slow page, so a
    leaf past the end of a volume must be refused before it is asked."""
    for leaf in (LEAF - 1, LEAF + 3, 99999):
        for path in ("info.json", "0,0,512,512/256,/0/default.jpg"):
            r = app_client.get(f"/facsimile/iiif/{IDENT}/{leaf}/{path}")
            assert r.status_code == 404, (leaf, path)
    assert archive.asked == []


def test_a_page_between_cited_leaves_is_served(app_client, archive):
    """Leaf 13 holds no entry's start but is a page of the book: the end of
    an act filed on 12, say. It is between the cited leaves, so it is served."""
    for leaf in (LEAF, LEAF + 1, LEAF + 2):        # first, between, last
        r = app_client.get(f"/facsimile/iiif/{IDENT}/{leaf}/info.json")
        assert r.status_code == 200 and r.json()["width"] == 1788, leaf
