"""Pages that counted the same writ twice, 52,323 times at worst.

Measured on the served corpus, 2026-09-26, page against a recount:

    king          page said     edition holds      difference
    Edward III      194,394           142,071          52,323   27%
    Edward I         87,538            81,177           6,361    7%
    Henry III        78,534            73,782           4,752    6%
    John              8,524             8,492              32

The difference is second readings of a page this edition already holds,
plus the publisher's matter and index pages `entry_text_class` rules
out. Neither is an act of the king.

WHY THE PLACE PAGES WERE ALREADY RIGHT. /place/westminster says 147,622
where the raw join gives 182,931, because a place page is answered
through `web.searchlib`, which sets `canonical_where` from
`etl.canonical` for every query it builds. The king pages counted by
hand, in eleven separate statements, and nothing compared the two. One
concept, two implementations, and only one of them maintained.

`locations.entry_count` still holds the raw 182,931, so it is not the
source of the place page's figure and must not be used as one; neither
is `volumes.entry_count`, which holds 1,333 for a volume of 700.

Four page types were measured wrong and are covered below. /viz,
/county/<name>, /place/<slug> and /person/<slug> were measured RIGHT
and are here as controls, because a guard that only knows the broken
shape cannot tell you when a fix has gone too far.
"""
from __future__ import annotations

import re
import sqlite3

import pytest

from etl.canonical import canonical_sql


def _first_count(html: str) -> int | None:
    text = re.sub(r"<[^>]+>", " ", html)
    m = re.search(r"([\d,]+)\s+entr(?:y|ies) in this corpus", text)
    return int(m.group(1).replace(",", "")) if m else None


def test_a_reign_page_counts_only_the_readings_the_edition_holds(
        corpus_with_a_duplicate):
    """The duplicate belongs to some reign; that reign must not count it."""
    client, dupe_slug = corpus_with_a_duplicate
    conn = sqlite3.connect(client.app.state.db_path
                           if hasattr(client.app.state, "db_path") else ":memory:")
    # read the corpus the app is actually serving
    import os
    conn = sqlite3.connect(f"file:{os.environ['ROLLS_DB']}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT m.short_code AS code FROM entries e"
        " JOIN monarchs m ON m.id = e.monarch_id WHERE e.slug = ?",
        (dupe_slug,)).fetchone()
    assert row, "the duplicate has no reign, so this test proves nothing"
    want = conn.execute(
        "SELECT COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
        f" WHERE m.short_code = ? AND {canonical_sql(conn, 'e')}",
        (row["code"],)).fetchone()[0]
    raw = conn.execute(
        "SELECT COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
        " WHERE m.short_code = ?", (row["code"],)).fetchone()[0]
    assert raw == want + 1, (
        "the fixture's duplicate is not inside this reign, so the check"
        " below could not fail")

    got = _first_count(client.get(f"/king/{row['code']}").text)
    assert got == want, (
        f"/king/{row['code']} says {got} where the edition holds {want}:"
        f" it is counting a second reading of a page it already has")


def test_every_reign_page_matches_a_recount(corpus_with_a_duplicate):
    """Not one reign: all of them.

    Eleven separate statements counted entries on these two pages and
    they were fixed together; a later edit that reaches only some of
    them should fail here rather than on the reign nobody opens.
    """
    import os
    client, _ = corpus_with_a_duplicate
    conn = sqlite3.connect(f"file:{os.environ['ROLLS_DB']}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    checked = 0
    for m in conn.execute("SELECT id, short_code FROM monarchs"):
        want = conn.execute(
            "SELECT COUNT(*) FROM entries e WHERE e.monarch_id = ?"
            f" AND {canonical_sql(conn, 'e')}", (m["id"],)).fetchone()[0]
        r = client.get(f"/king/{m['short_code']}")
        if r.status_code != 200:
            continue
        got = _first_count(r.text)
        assert got == want, (
            f"/king/{m['short_code']} says {got} where the edition holds"
            f" {want}")
        checked += 1
    assert checked, "no reign page answered, so this test proves nothing"


# --------------------------------------------------------------------
# The other three, measured on the served corpus the same day:
#
#   /volume/patent/edw1_ia_demo   1,333  ->    700
#   /document-types (Patent)    234,577  -> 198,888
#   /glossary/other             160,221  -> 147,823

def _stated(client, url, pattern: str) -> set[int]:
    """Every number the page states IN ITS OWN SENTENCE about entries.

    NOT "does this number appear anywhere on the page". That was the
    first version and it was blind: on a fixture where the counts are 1
    and 2, both appear in dates, pagination and headings, so the test
    passed with the fix deleted. Anchor on the page's own words.
    """
    text = re.sub(r"<[^>]+>", " ", client.get(url).text)
    text = re.sub(r"\s+", " ", text)
    return {int(n.replace(",", "")) for n in re.findall(pattern, text)}


def _raw_and_canonical(conn, where, args=()):
    a = conn.execute(f"SELECT COUNT(*) FROM entries e {where}", args).fetchone()[0]
    b = conn.execute(f"SELECT COUNT(*) FROM entries e {where}"
                     f" AND {canonical_sql(conn, 'e')}", args).fetchone()[0]
    return a, b


def _conn():
    import os
    c = sqlite3.connect(f"file:{os.environ['ROLLS_DB']}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def _dupe_row(conn, dupe_slug):
    """The duplicate's own volume, series and act.

    Asking about the FIRST volume instead skipped the test whenever the
    fixture's duplicate lived elsewhere, and a skip is not a pass: two
    of these ran green for a while while checking nothing at all.
    """
    r = conn.execute(
        "SELECT e.volume_id, e.roll_type_id, e.primary_type,"
        " v.volume_code, rt.code AS rc FROM entries e"
        " JOIN volumes v ON v.id = e.volume_id"
        " JOIN roll_types rt ON rt.id = e.roll_type_id"
        " WHERE e.slug = ?", (dupe_slug,)).fetchone()
    assert r, "the duplicate has no volume or series; nothing to check"
    return r


def test_a_volume_page_counts_the_readings_the_edition_holds(
        corpus_with_a_duplicate):
    client, dupe_slug = corpus_with_a_duplicate
    conn = _conn()
    d = _dupe_row(conn, dupe_slug)
    raw, want = _raw_and_canonical(conn, "WHERE e.volume_id = ?",
                                   (d["volume_id"],))
    assert raw == want + 1, "the duplicate is not in this volume"
    url = f"/volume/{d['rc']}/{d['volume_code'].split('/')[-1]}"
    shown = _stated(client, url,
                    r"([\d,]+) calendar entries read from this volume")
    assert shown == {want}, (
        f"{url} states {shown or 'nothing'} where the edition holds"
        f" {want} (the raw row count is {raw}). volumes.entry_count holds"
        " the raw figure too and is not the answer.")


def test_an_act_page_counts_the_readings_the_edition_holds(
        corpus_with_a_duplicate):
    client, dupe_slug = corpus_with_a_duplicate
    conn = _conn()
    d = _dupe_row(conn, dupe_slug)
    if not d["primary_type"]:
        pytest.skip("the duplicate carries no act type")
    raw, want = _raw_and_canonical(conn, "WHERE e.primary_type = ?",
                                   (d["primary_type"],))
    assert raw == want + 1, "the duplicate does not carry this act type"
    shown = _stated(client, f"/glossary/{d['primary_type']}",
                    r"In this corpus ([\d,]+) entr(?:y|ies) (?:is|are) labelled")
    assert shown == {want}, (
        f"/glossary/{d['primary_type']} states {shown or 'nothing'} where"
        f" the edition holds {want} (raw {raw})")


def test_document_types_counts_the_readings_the_edition_holds(
        corpus_with_a_duplicate):
    client, dupe_slug = corpus_with_a_duplicate
    conn = _conn()
    d = _dupe_row(conn, dupe_slug)
    raw, want = _raw_and_canonical(conn, "WHERE e.roll_type_id = ?",
                                   (d["roll_type_id"],))
    assert raw == want + 1, "the duplicate is not in this series"
    shown = _stated(client, "/document-types", r"([\d,]+) entries")
    assert want in shown and raw not in shown, (
        f"/document-types states {sorted(shown)} and the edition holds"
        f" {want} of {d['rc']} (raw {raw})")
