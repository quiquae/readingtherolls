"""An entry's JSON-LD names it as its title does, and says what it names.

SEO audit, 10 December 2026, item 21: the record's name read
"1331-02-20 · Close Rolls", its abstract was the text cut at 300 characters
mid-word, and it said nothing of its volume or the people the page names.
"""
from __future__ import annotations

import html
import json
import re

LD = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
TITLE = re.compile(r"<title>(.*?) · ", re.S)


def _record(page: str) -> dict:
    for block in LD.findall(page):
        data = json.loads(block)
        for r in (data if isinstance(data, list) else [data]):
            if r.get("@type") == "ArchiveComponent" and "/entry/" in r.get("url", ""):
                return r
    raise AssertionError("no entry record on the page")


def test_the_record_is_named_and_placed_as_the_page_is(client):
    page = client.get("/entry/patent-edw1-vol1-1").text
    r = _record(page)
    assert r["name"] == html.unescape(TITLE.search(page).group(1).strip())
    assert "/volume/" in r["isPartOf"]["url"]
    assert {m["url"].rsplit("/", 1)[-1] for m in r["mentions"]} >= {"joan-sackville"}


def test_an_abstract_ends_on_a_word():
    from web.seo import entry_jsonld
    words = "word " * 100
    e = {"slug": "x", "entry_date": None, "raw_date_text": "", "roll_name": "Close Rolls",
         "entry_text": words, "source_url": None}

    class Row(dict):
        def keys(self):
            return super().keys()
    r = entry_jsonld("http://h", Row(e), words=words)
    assert r["abstract"].rstrip(".").endswith("word"), r["abstract"][-12:]
    assert "abstract" not in entry_jsonld("http://h", Row(e), True, words="")
