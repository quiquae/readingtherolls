"""The way back from a record lands on the reader's own row, marked.

Found 2026-11-10, checking the full design review's last open corner in
Chrome: `.result:target` was given a rail so that "the result a reader came
back to" would carry more than a ground, and no row on any page could be a
target. Not one of 100 `li.result` rendered on a search, a person's entries
and a place carried an `id`, and the cursor's "All results" named the list's
page with no fragment. So a reader came back from result 7 to the top of a
page of twenty or sixty and had to find their row again, which is the second
of the three jobs this site exists for (DESIGN-RULES §1: read a long run
without losing your place).

Now every list a cursor can name gives its rows `id="r<n>"`, n the position
its link carries, and the way back ends `#r<n>`. On a person page the name is
pinned over the list (190 to 262px at 1280 over twelve people), so the 64px
every `[id]` was given left the landed row under it; site.js measures the
head into `--pinned-h`, which the `[id]` rule adds. In Chrome, 12 of 12 ways
back (search pages 1 and 2, a person, a place; at 1280, 700 and 390) land on
their row, marked and clear of the pinned name.
"""
import html
import re
from pathlib import Path

from web import searchlib

ROOT = Path(__file__).resolve().parents[2]
CSS = re.sub(r"/\*.*?\*/", "", (ROOT / "web" / "static" / "css" / "site.css").read_text(), flags=re.S)
JS = (ROOT / "web" / "static" / "js" / "site.js").read_text()


def _rows_and_positions(body: str) -> list[tuple[str, str]]:
    """(row id, the n= its record link carries) for every row of a list."""
    out = []
    for m in re.finditer(r'<li class="(?:result|entry-row)"[^>]*?\sid="(r\d+)"[^>]*>(.*?)</li>', body, re.S):
        n = re.search(r'href="/entry/[^"]*?[?&;]n=(\d+)', m.group(2))
        out.append((m.group(1), n.group(1) if n else None))
    return out


def test_the_cursor_composes_a_way_back_to_the_row():
    for addr, n in (("/search?q=x&page=3", "47"), ("/person/joan-sackville?sort=year", "7"),
                    ("/place/westminster?sort=year&page=2", "70")):
        c = searchlib.result_cursor({"in": addr, "n": n})
        assert c["back_url"] == f"{c['all_url']}#r{n}", c
    # the list's own address is unchanged: the fragment is the way back's alone
    assert searchlib.result_cursor({"in": "/search?q=x&page=3", "n": "47"})["all_url"] == "/search?q=x&page=3"


def test_every_row_a_cursor_can_return_to_carries_its_position_as_its_id(client):
    for path in ("/search?q=the", "/person/joan-sackville", "/place/westminster"):
        rows = _rows_and_positions(client.get(path).text)
        assert rows, f"{path}: no row carries an id"
        for rid, n in rows:
            assert n is not None, (path, rid, "its link carries no position")
            assert rid == f"r{n}", (path, rid, n)
        ids = [r for r, _ in rows]
        assert len(ids) == len(set(ids)), f"{path}: two rows share an id"


def test_all_results_lands_on_the_row_the_reader_left(client):
    body = client.get("/search?q=the").text
    rows = _rows_and_positions(body)
    rid, n = rows[min(2, len(rows) - 1)]
    href = re.search(r'<li class="result"[^>]*?\sid="' + rid + r'"[^>]*>.*?<a class="result-h" href="([^"]+)"', body, re.S)
    record = client.get(html.unescape(href.group(1))).text
    nav = re.search(r'<nav class="result-cursor".*?</nav>', record, re.S)
    assert nav, "no cursor on a record opened from a result set"
    back = [html.unescape(h) for h in re.findall(r'<a href="([^"]+)">All results</a>', nav.group(0))]
    assert back and back[0].endswith(f"#r{n}"), back
    landing = client.get(back[0].split("#")[0]).text
    assert f'id="r{n}"' in landing, "the way back names a row its page does not hold"


def test_the_row_landed_on_is_marked_by_more_than_its_ground():
    rule = re.search(r"([^{}]*\.entry-row:target[^{}]*)\{([^}]*)\}", CSS)
    assert rule, "a person's entry row has no :target mark"
    assert ".result:target" in rule.group(1), rule.group(1)
    assert re.search(r"box-shadow\s*:\s*inset[^;]*var\(--accent\)", rule.group(2)), rule.group(2)


def test_an_anchor_lands_below_the_pinned_name():
    rule = re.search(r"(?m)^\[id\]\s*\{([^}]*)\}", CSS)
    assert rule and "var(--pinned-h" in rule.group(1), rule and rule.group(1)
    # site.js measures the head, and only while it is pinned
    assert '"--pinned-h"' in JS and ".person-head" in JS
    assert re.search(r'position\s*===\s*"sticky"\s*\?\s*head\.offsetHeight\s*:\s*0', JS)
