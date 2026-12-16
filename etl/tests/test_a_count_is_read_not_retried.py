"""A missing field and a broken answer are different faults.

`image_count` asked `metadata.imagecount` and, on 0, retried four times with
backoff. That cures a transient outage and nothing else. Measured 25 November,
four of the six diplomatic Latin volumes answer in full with NO `imagecount`
field -- `india.history.resource.90774`, `...90775`, `...90772` and
`rotuli-litterarum-clausarum-vol-1` -- so the count was 0 on every run since
the code was written, and each volume read exactly like one nobody had
scanned. The CATMuS run of 24 November skipped five of its six volumes on that
line ("no image count from the Archive, skipped") and exited 0.

Each of those items carries a `Page Numbers JSON` listing its pages, and a
`Scandata` that agrees exactly: 854, 850, 630 and 847. So the count was
readable all along, from a file whose NAME is in the item's own file list.

The rule these tests pin: a response with a `files` list is an answer, so the
absent field is a fact about the item and the count is read elsewhere; a
response with no `files` is a broken answer, and only that is retried.
"""
from __future__ import annotations

import json

from etl.aalt import ocr_tesseract as ot

def _fake_curl(written: dict, calls: list):
    """Stand in for the network: serve `written` by URL, record every ask."""
    def curl(url: str, dest: str, timeout: int = 90) -> bool:
        calls.append(url)
        for key, body in written.items():
            if key in url:
                with open(dest, "w", encoding="utf-8") as fh:
                    fh.write(body)
                return True
        return False
    return curl

FULL_ANSWER_NO_COUNT = json.dumps({
    "metadata": {"identifier": "vol-one"},          # no imagecount at all
    "files": [
        {"format": "Single Page Processed JP2 ZIP", "name": "Vol_One_jp2.zip"},
        {"format": "Page Numbers JSON", "name": "Vol_One_page_numbers.json"},
        {"format": "Scandata", "name": "Vol_One_scandata.xml"},
    ],
})
PAGE_NUMBERS = json.dumps({"pages": [{"leafNum": i} for i in range(1, 848)]})

def test_a_full_answer_with_no_count_is_read_not_retried(tmp_path, monkeypatch):
    calls: list = []
    monkeypatch.setattr(ot, "_curl", _fake_curl({
        "metadata/vol-one": FULL_ANSWER_NO_COUNT,
        "Vol_One_page_numbers.json": PAGE_NUMBERS,
    }, calls))
    assert ot.image_count("vol-one", str(tmp_path)) == 847
    assert not [u for u in calls if u.endswith("/metadata/vol-one")][1:], (
        "an item that answered in full was asked again: a missing field is not"
        f" a degraded response. Asks: {calls}")

def test_the_page_file_name_comes_from_the_item_not_the_identifier(tmp_path, monkeypatch):
    """The file is `Vol_One_page_numbers.json`, not `vol-one_page_numbers.json`."""
    calls: list = []
    monkeypatch.setattr(ot, "_curl", _fake_curl({
        "metadata/vol-one": FULL_ANSWER_NO_COUNT,
        "Vol_One_page_numbers.json": PAGE_NUMBERS,
    }, calls))
    assert ot.image_count("vol-one", str(tmp_path)) == 847
    guessed = [u for u in calls if "vol-one_page_numbers" in u]
    assert not guessed, f"the name was built from the identifier: {guessed}"

def test_a_broken_answer_is_still_retried(tmp_path, monkeypatch):
    """No `files` list means IA did not answer; that, and only that, retries."""
    calls: list = []
    monkeypatch.setattr(ot, "_curl", _fake_curl({
        "metadata/vol-two": json.dumps({"metadata": {}}),       # no files
    }, calls))
    import time
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    assert ot.image_count("vol-two", str(tmp_path), retries=3) == 0
    asks = [u for u in calls if "metadata/vol-two" in u]
    assert len(asks) == 3, f"a broken answer must be retried; asked {len(asks)}×"

def test_an_imagecount_is_still_preferred(tmp_path, monkeypatch):
    """The fast path stays: a stated count is not second-guessed."""
    calls: list = []
    monkeypatch.setattr(ot, "_curl", _fake_curl({
        "metadata/vol-three": json.dumps({
            "metadata": {"imagecount": "512"},
            "files": [{"format": "Page Numbers JSON",
                       "name": "Vol_Three_page_numbers.json"}],
        }),
        "Vol_Three_page_numbers.json": PAGE_NUMBERS,       # would say 847
    }, calls))
    assert ot.image_count("vol-three", str(tmp_path)) == 512
    assert not [u for u in calls if "page_numbers" in u], (
        "the page file was fetched although the item stated its count")

def test_the_count_falls_back_to_an_imagecount_inside_the_page_file(tmp_path, monkeypatch):
    calls: list = []
    monkeypatch.setattr(ot, "_curl", _fake_curl({
        "metadata/vol-four": json.dumps({
            "metadata": {},
            "files": [{"format": "Page Numbers JSON",
                       "name": "Vol_Four_page_numbers.json"}],
        }),
        "Vol_Four_page_numbers.json": json.dumps({"imagecount": 630}),
    }, calls))
    assert ot.image_count("vol-four", str(tmp_path)) == 630

def test_an_item_with_no_page_file_is_not_invented(tmp_path, monkeypatch):
    """No page file and no count is still 0: nothing is guessed in its place."""
    calls: list = []
    monkeypatch.setattr(ot, "_curl", _fake_curl({
        "metadata/vol-five": json.dumps({
            "metadata": {},
            "files": [{"format": "Single Page Processed JP2 ZIP",
                       "name": "Vol_Five_jp2.zip"}],
        }),
    }, calls))
    import time
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    assert ot.image_count("vol-five", str(tmp_path), retries=2) == 0

def test_the_fallback_is_wired_into_image_count():
    """A helper nothing calls is no fix: the source must be read in the code."""
    src = open(ot.__file__, encoding="utf-8").read()
    body = src[src.index("def image_count("):]
    body = body[:body.index("\ndef ", 1)]
    assert "pages_from_item_files" in body, (
        "image_count does not read the count off the item's own files")
    assert 'd.get("files")' in body, (
        "image_count does not tell a full answer from a degraded one")
