"""A subject's title carries its own years, and its record is a term.

SEO audit, 10 December 2026, item 12: a subject page was titled by its bare
label and every description claimed "the Patent and Close Rolls, 1199 to
1509". The years now come from the subject's own counted, dated entries
(one pass per corpus, spine._tag_facts), and the JSON-LD names it a
DefinedTerm in the site's set of subjects.
"""
from __future__ import annotations

import json
import re

import pytest

import web.spine

LD = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


def _records(page: str) -> list:
    out = []
    for block in LD.findall(page):
        data = json.loads(block)
        out += data if isinstance(data, list) else [data]
    return out


def test_the_title_and_record(subjects_client, db_path):
    import sqlite3
    con = sqlite3.connect(db_path)
    y0, y1 = con.execute("SELECT MIN(year), MAX(year) FROM entries"
                         " WHERE id IN (1, 2)").fetchone()
    con.close()
    page = subjects_client.get("/tag/alpha").text
    span = str(y0) if y0 == y1 else f"{y0} to {y1}"
    assert f"<title>Alpha, {span} · " in page
    term = [r for r in _records(page) if r.get("@type") == "DefinedTerm"]
    assert term and term[0]["inDefinedTermSet"]["url"].endswith("/subjects")


@pytest.mark.parametrize("sure, expect", [(True, (1300, 1300)), (False, (None, None))])
def test_the_span_leaves_out_uncertain_dates(tmp_path, sure, expect):
    import sqlite3
    from etl import entrytags, taxonomy
    c = sqlite3.connect(tmp_path / "t.db")
    c.executescript("CREATE TABLE entries (id INTEGER PRIMARY KEY, year INTEGER,"
                    " date_confidence TEXT);" + taxonomy.SCHEMA + entrytags.SCHEMA)
    c.execute("INSERT INTO entries VALUES (1, 1300, ?)", ("exact" if sure else "uncertain",))
    c.execute("INSERT INTO taxonomy (tag_id, facet, label, depth) VALUES ('t', 'tenure', 't', 0)")
    c.execute("INSERT INTO taxonomy_closure VALUES ('t', 't', 0)")
    c.execute("INSERT INTO entry_tag (item_id, entry_id, facet, tag_id) VALUES (1, 1, 'tenure', 't')")
    c.commit()
    assert web.spine.tag_year_span(c, "t") == expect
