"""The reader's store and square worker (web/aalt/store.py): a half-read roll is
never kept, the owner's decisions survive a rebuild, nothing is fetched twice."""
import io

import pytest
from PIL import Image, ImageDraw

from web.aalt import store as storemod
from web.aalt.fetch import Fetcher
from web.aalt.markers import CardLabel
from web.aalt.store import SquareWorker, Store, ensure_roll

ROLL = "http://aalt.law.uh.edu/AALT9/T/KB27no999"


def jpeg(fill=(205, 190, 160), square=None):
    im = Image.new("RGB", (37, 50), fill)
    if square:
        ImageDraw.Draw(im).rectangle([4, 38, 11, 45], fill=square)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def cell(name):
    return (f'<td><a href="{name}.htm"><img  src="thumbnail_{name}.JPG"alt="a"></a></td>')


PAGES = {
    ROLL + "/": '<p><a href="aKB27no999fronts/index.htm">f</a></p>'
                '<p><a href="bKB27no999dorses/index.htm">d</a></p>',
    ROLL + "/aKB27no999fronts/index.htm": "".join(cell(n) for n in (
        "IMG_0001", "IMG_0002", "IMG_0002a", "IMG_0003", "IMG_0003_1", "IMG_0004")),
    ROLL + "/bKB27no999dorses/index.htm": "".join(cell(n) for n in ("IMG_0005", "IMG_0006")),
}
FILES = {
    ROLL + "/aKB27no999fronts/thumbnail_IMG_0002a.JPG": jpeg(fill=(40, 60, 210)),   # a blue card
    ROLL + "/aKB27no999fronts/thumbnail_IMG_0003_1.JPG": jpeg(),                    # a photo after all
    ROLL + "/aKB27no999fronts/thumbnail_IMG_0003.JPG": jpeg(square=(20, 60, 200)),
}


class FakeFetcher:
    def __init__(self, pages=PAGES, files=FILES):
        self.pages, self.files, self.asked = pages, files, []

    def text(self, url):
        self.asked.append(url)
        return self.pages.get(url)

    def bytes(self, url, small=False):
        self.asked.append(url)
        return self.files.get(url, jpeg())


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "aalt_reader.db")


def test_incomplete_walk_is_not_stored(store):
    pages = dict(PAGES)
    del pages[ROLL + "/bKB27no999dorses/index.htm"]
    assert ensure_roll(store, FakeFetcher(pages), "KB27", "999", ROLL) is None
    assert store.load_index("KB27", "999") is None


def test_cards_are_read_and_a_misnamed_photo_is_a_photo(store):
    idx = ensure_roll(store, FakeFetcher(), "KB27", "999", ROLL)
    kinds = {f.name: f.kind for f in idx.side("f").frames}
    assert kinds["IMG_0002a"] == "card" and kinds["IMG_0003_1"] == "photo"
    assert store.cards("KB27", "999") == {"IMG_0002a": None}      # blue, not yet read
    assert ensure_roll(store, FakeFetcher(), "KB27", "999", ROLL) == idx    # from the store


def test_a_known_card_is_read(store, monkeypatch):
    monkeypatch.setattr(storemod, "read_card", lambda data: CardLabel.of("20", "blue"))
    ensure_roll(store, FakeFetcher(), "KB27", "999", ROLL)
    assert store.cards("KB27", "999")["IMG_0002a"].number == 20


def test_a_confirmation_survives_a_rebuild(store):
    idx = ensure_roll(store, FakeFetcher(), "KB27", "999", ROLL)
    store.confirm("KB27", "999", "f", None, 2, "IMG_0003", by="creagh")
    store.save_index(idx)                  # the machine layer rebuilt
    got = store.anchors("KB27", "999", "f")
    assert [(a.membrane, a.frame, a.how, a.status) for a in got] == [
        (2, "IMG_0003", "confirmed", "confirmed")]
    assert "creagh" in store.export_csv()


def test_the_shipped_reading_and_its_rejection(store):
    got = store.anchors("KB27", "477", "d")
    assert [(a.membrane, a.frame, a.status) for a in got] == [(58, "IMG_0299", "proposed")]
    store.confirm("KB27", "477", "d", None, 58, "IMG_0299", by="creagh", status="rejected")
    assert [a.status for a in store.anchors("KB27", "477", "d")] == ["rejected"]


def test_a_later_confirmation_replaces_the_reading(store):
    store.confirm("KB27", "477", "d", None, 58, "IMG_0298", by="creagh")
    got = store.anchors("KB27", "477", "d")
    assert [(a.frame, a.how) for a in got] == [("IMG_0298", "confirmed")]


def test_worker_measures_every_photo_and_nothing_twice(store, tmp_path, monkeypatch):
    sent = []

    def fake_file(url, dest, **kw):
        sent.append(url)
        open(dest, "wb").write(FILES.get(url, jpeg()))
        return True

    class R:
        def __init__(self, body):
            self.status, self.body = (200, body) if body else (404, "")

    monkeypatch.setattr("web.aalt.fetch.curl_to_file", fake_file)
    monkeypatch.setattr("web.aalt.fetch.curl_response", lambda url, **kw: sent.append(url) or R(PAGES.get(url)))
    fetcher = Fetcher(tmp_path / "cache", log=store.log_fetch, gap_html=0, gap_small=0)
    ensure_roll(store, fetcher, "KB27", "999", ROLL)
    ensure_roll(store, fetcher, "KB27", "999", ROLL)
    worker = SquareWorker(store, fetcher)
    worker.enqueue("KB27", "999")
    worker.join()
    assert worker.progress("KB27", "999") == (7, 7)
    assert store.squares("KB27", "999")["IMG_0003"] == "blue"
    worker.enqueue("KB27", "999")
    worker.join()
    assert store.fetched_twice() == [] and len(sent) == len(set(sent))


def test_pins(store):
    store.add_pin("KB27", "477", "d", "IMG_0299", "KB 27/477, m. 58d", "Chaumpaigne")
    assert store.pins()[0]["note"] == "Chaumpaigne"
