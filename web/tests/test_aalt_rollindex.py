"""A roll's folders walked into ordered frames per side (web/aalt/rollindex.py),
and the fetcher that never asks twice (web/aalt/fetch.py). Fixtures are AALT's
own pages, trimmed; no test touches the network."""
from pathlib import Path

from web.aalt import fetch as fetchmod
from web.aalt.rollindex import (RollIndex, parse_index_page, parse_side_links,
                                side_key, walk_roll)

FIX = Path(__file__).parent / "fixtures" / "aalt"
ROLL = "http://aalt.law.uh.edu/AALT1/H6/CP40no647"


def fixture(name):
    return (FIX / name).read_text()


class FakeFetcher:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def text(self, url):
        self.asked.append(url)
        return self.pages.get(url)


def test_two_sides():
    assert parse_side_links(fixture("roll_folder.html"), ROLL) == [
        ROLL + "/aCP40no647fronts/", ROLL + "/bCP40no647dorses/"]


def test_membrane_range_folders():
    assert side_key("aCP40no355mm1toEnd") == ("f", 1)
    assert side_key("bCP40no355mm1dto100d") == ("d", 1)
    assert side_key("cCP40no355mm101dto200d") == ("d", 101)
    assert side_key("dCP40no355mm201dtoEnd") == ("d", 201)
    assert side_key("bKB27no477dorses") == ("d", None)


def test_index_page_frames_in_order():
    frames, links = parse_index_page(fixture("index_page.html"), ROLL + "/aCP40no647fronts/")
    assert [f.name for f in frames][:3] == ["IMG_0001", "IMG_0003", "IMG_0004"]
    kinds = {f.name: f.kind for f in frames}
    assert kinds["IMG_0040a"] == kinds["IMG_0100_1"] == "card"
    assert kinds["IMG_0041"] == "photo"
    assert frames[0].image == "IMG_0001.JPG" and frames[0].thumb == "thumbnail_IMG_0001.JPG"
    assert ("index2.htm", 2) in links


def test_page_arrows_are_not_frames():
    frames, _ = parse_index_page(fixture("index_page.html"))
    assert not any(f.name.lower().startswith("index") for f in frames)


def test_walk_follows_forward_and_never_loops():
    front = ROLL + "/aCP40no647fronts/"
    dorse = ROLL + "/bCP40no647dorses/"
    pages = {ROLL + "/": fixture("roll_folder.html"),
             front + "index.htm": fixture("index_page.html"),
             front + "index2.htm": fixture("index_page_last.html"),
             dorse + "index.htm": fixture("index_page_last.html")}
    f = FakeFetcher(pages)
    idx = walk_roll(f, "CP40", "647", ROLL)
    assert idx.complete
    assert [s.key for s in idx.sides] == ["f", "d"]
    assert len(idx.side("f").frames) == 13          # 10 on page 1, 3 on page 2
    assert f.asked.count(front + "index.htm") == 1  # the link back is not followed


def test_a_failed_page_makes_the_walk_incomplete():
    front = ROLL + "/aCP40no647fronts/"
    pages = {ROLL + "/": fixture("roll_folder.html"),
             front + "index.htm": fixture("index_page.html")}   # index2 missing
    assert walk_roll(FakeFetcher(pages), "CP40", "647", ROLL).complete is False


def test_flat_folder_is_one_mixed_side():
    url = "http://aalt.law.uh.edu/AALT6/R2/CP40no466"
    idx = walk_roll(FakeFetcher({url + "/": fixture("flat_folder.html")}), "CP40", "466", url)
    assert [s.key for s in idx.sides] == ["x"]
    assert [f.name for f in idx.sides[0].frames] == ["466_0001", "466_0002", "466_0003"]
    assert all(f.kind == "photo" for f in idx.sides[0].frames)


def test_range_folders_anchor_their_first_frame():
    url = "http://aalt.law.uh.edu/E3/CP40no355"
    pages = {url + "/": fixture("roll_ranges.html")}
    page = fixture("index_page_last.html")      # frames IMG_0198-0200
    folders = ("aCP40no355mm1toEnd", "bCP40no355mm1dto100d",
               "cCP40no355mm101dto200d", "dCP40no355mm201dtoEnd")
    for i, folder in enumerate(folders):        # frame numbers run on, as on AALT
        shifted = page
        for n in (200, 199, 198):
            shifted = shifted.replace(f"IMG_{n:04d}", f"IMG_{n + 1000 * i:04d}")
        pages[f"{url}/{folder}/index.htm"] = shifted
    idx = walk_roll(FakeFetcher(pages), "CP40", "355", url)
    assert [s.key for s in idx.sides] == ["f", "d"]
    assert idx.side("d").ranges == [("IMG_1198", 1), ("IMG_2198", 101), ("IMG_3198", 201)]
    assert len({f.name for f in idx.side("d").frames}) == 9


def test_index_round_trips_through_json():
    idx = RollIndex("CP40", "647", ROLL, [], True)
    assert RollIndex.from_json(idx.to_json()) == idx


def test_the_fetcher_never_asks_twice(tmp_path, monkeypatch):
    calls = []

    class R:
        status, body = 200, "<html>ok</html>"

    monkeypatch.setattr(fetchmod, "curl_response", lambda url, **kw: calls.append(url) or R())
    log = []
    f = fetchmod.Fetcher(tmp_path, log=lambda *a: log.append(a), gap_html=0)
    assert f.text("http://aalt.law.uh.edu/x") == f.text("http://aalt.law.uh.edu/x")
    assert calls == ["http://aalt.law.uh.edu/x"] and len(log) == 1


def test_a_failure_is_not_cached(tmp_path, monkeypatch):
    class R:
        status, body = 404, "Not Found"

    monkeypatch.setattr(fetchmod, "curl_response", lambda url, **kw: R())
    f = fetchmod.Fetcher(tmp_path, gap_html=0)
    assert f.text("http://aalt.law.uh.edu/missing") is None
    assert f.cached("http://aalt.law.uh.edu/missing") is None
