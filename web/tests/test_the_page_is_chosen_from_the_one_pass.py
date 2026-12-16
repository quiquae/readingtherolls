"""The page of twenty is chosen from the one pass's table, and it is the page
the hits gave.

Measured on the served corpus on 2026-11-04, after the counts beside a search
were read from one pass (test_one_pass_counts_a_search.py): a warm
/search?q=abbot&etype=grant still spent 7.8 s in SQL on the laptop in Low
Power Mode, and the ranked page of twenty was 0.7 to 2.6 s of it. Its ORDER BY
read every hit's rank, `length(entry_text)` and text-class row, and FTS5
computed snippet() for all 36,443 hits before the sort kept twenty.

The one pass already reads each hit's row, so it keeps the page's sort keys
beside the counts' columns (searchlib._RANK_COLS), the page's ids are taken
from that table, and the page's own statement asks the index for those rows
alone. Three things have to hold for that to be a speed-up and not another
page:

  * the rows are the reference's, in its order, on every page, including a
    page past the end and an export's limit, on a corpus where every key of
    the ORDER BY decides something: a classified row that sinks, a row too
    long to trust, hits of equal rank, and entries with no date;
  * the statement that writes snippets reads only the page's rows;
  * each key decides on its own: an order that drops one gives another page.

The first is also proved on the served corpus: run_search's whole answer for
22 searches, serialised, is byte-identical between main and this change
(docs/review/2026-11-05-the-page-is-chosen-from-the-one-pass.md).
"""
from __future__ import annotations

import shutil
import sqlite3

import pytest
from starlette.datastructures import QueryParams

from web import searchlib
from web.db import WHOLE_CORPUS, connect

# One word every added entry holds, so their ranks can tie.
WORD = "wardrobe"


def _add_entries(conn: sqlite3.Connection) -> list[int]:
    """Copies of entry 1 with new texts and dates, written through the
    corpus's own insert trigger so both full-text indexes hold them. Every
    other one is a Close Roll writ of inferred date, as entry 4 is, so a
    filter on the roll or the confidence drops rows from among the ranked
    ones and a page chosen without its flags would hold them."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(entries)")]
    base = dict(zip(cols, conn.execute(
        "SELECT * FROM entries WHERE id = 1").fetchone()))
    plain = f"Order to the keeper of the {WORD} to deliver cloth."
    rows = [
        # (text, entry_date): equal texts rank equally, so the date, a NULL
        # date and the id decide among them
        (plain, "1301-05-02"),
        (plain, "1299-01-09"),
        (plain, None),
        (plain, "1299-01-09"),
        (plain, None),
        # denser in the word, so it outranks the plain ones on bm25 alone
        (f"{WORD} {WORD} {WORD}: the {WORD} of the king.", "1310-07-01"),
        # longer than 5000 characters: it sinks below every short row
        (f"The {WORD} accounts. " + "Item, for cloth and furs. " * 260,
         "1290-02-02"),
        # classified as a record by etl.textclass: it stays canonical and
        # sinks, whatever its rank
        (f"{WORD} {WORD} {WORD} {WORD}, the great {WORD}.", "1305-03-03"),
        # classified as paratext: it is not canonical, so it is on no page
        (f"{WORD} {WORD} {WORD} {WORD} {WORD}, a publisher's list.",
         "1306-04-04"),
    ]
    ids = []
    top = conn.execute("SELECT MAX(id) FROM entries").fetchone()[0]
    close = dict(zip(cols, conn.execute(
        "SELECT * FROM entries WHERE id = 4").fetchone()))
    for n, (text, date) in enumerate(rows, start=1):
        row = dict(base, id=top + n, slug=f"wardrobe-{n}", entry_text=text,
                   entry_date=date, text_hash=None,
                   year=int(date[:4]) if date else None)
        if n % 2 == 0:
            row.update({k: close[k] for k in ("volume_id", "roll_type_id",
                                              "monarch_id", "date_confidence")})
        conn.execute(
            f"INSERT INTO entries ({', '.join(row)})"
            f" VALUES ({', '.join('?' for _ in row)})", list(row.values()))
        ids.append(top + n)
    conn.executescript(f"""
        CREATE TABLE entry_text_class (
          entry_id   INTEGER PRIMARY KEY REFERENCES entries(id),
          text_class TEXT NOT NULL,
          markers    TEXT NOT NULL,
          built_by   TEXT NOT NULL DEFAULT 'etl.textclass');
        INSERT INTO entry_text_class VALUES ({ids[7]}, 'record', '', 'x');
        INSERT INTO entry_text_class VALUES ({ids[8]}, 'paratext', '', 'x');
    """)
    return ids


@pytest.fixture()
def corpus(db_path, tmp_path):
    p = tmp_path / "wardrobe.db"
    shutil.copy(db_path, p)
    c = sqlite3.connect(str(p))
    ids = _add_entries(c)
    c.commit()
    c.close()
    return p, ids


def _answer(conn, qs: str, one_pass: bool, monkeypatch, page_size: int = 20,
            limit_override: int | None = None) -> dict:
    monkeypatch.setattr(searchlib, "ONE_PASS", one_pass)
    WHOLE_CORPUS.clear()
    p = searchlib.parse_params(QueryParams(qs), 400)
    r = searchlib.run_search(conn, p, page_size,
                             limit_override=limit_override)
    r["rows"] = [dict(row) for row in r["rows"]]
    for k in ("parsed", "explain"):
        r.pop(k)
    return r


# Pages of one, two, three and twenty, so every boundary falls between rows
# some key separates; a page past the end; and the filtered and whole-word
# searches whose flags the page must read.
SEARCHES = (f"q={WORD}", f"q={WORD}&whole_word=1", f"q={WORD}&roll=patent",
            f"q={WORD}&conf=inferred", "q=the", f"q={WORD}+cloth")


def test_every_page_is_the_page_the_hits_gave(corpus, monkeypatch):
    path, ids = corpus
    conn = connect(path)
    seen_pages = seen_rows = 0
    try:
        for qs in SEARCHES:
            for size in (1, 2, 3, 20):
                for page in range(1, 13):
                    q = f"{qs}&page={page}"
                    want = _answer(conn, q, False, monkeypatch, size)
                    got = _answer(conn, q, True, monkeypatch, size)
                    assert got == want, f"{q} at {size} a page: another page"
                    seen_pages += bool(want["rows"])
                    seen_rows += len(want["rows"])
            # an export's limit, which reads past the page size from offset 0
            want = _answer(conn, qs, False, monkeypatch, 20, limit_override=7)
            got = _answer(conn, qs, True, monkeypatch, 20, limit_override=7)
            assert got == want, f"{qs}: the export's rows differ"
        # the order this corpus was built to test, read off the reference:
        # the dense row first, the plain ones by date with the undated after
        # them and ties by id, then the long row, then the classified record,
        # whose key comes first and so sinks it below even the long row
        order = [r["id"] for r in _answer(conn, f"q={WORD}", False,
                                          monkeypatch, 20)["rows"]]
    finally:
        conn.close()
    assert order == [ids[5], ids[1], ids[3], ids[0], ids[2], ids[4],
                     ids[6], ids[7]], order
    # say how much was seen, so a corpus that stops matching cannot pass
    # (87 pages and 171 rows when this was written)
    assert seen_pages >= 87, f"only {seen_pages} pages held anything"
    assert seen_rows >= 171, f"only {seen_rows} rows were compared"


def test_the_snippets_are_written_for_the_page_alone(corpus, monkeypatch):
    """The statement that writes snippets writes them for the page's rows
    only: on the served corpus it wrote 36,443 to keep twenty. It reads the
    hits in one scan, the page's ids a filter on it and not a lookup per row
    (a seek walks a long doclist from its start: `westminster`'s page was
    2,012 ms that way and is 71 ms as a scan), and it does not ask the index
    for a rank, which bm25 recomputes at every seek: a trigram search's page
    was 7.6 s. The rank the table kept is used."""
    path, _ids = corpus
    conn = connect(path)
    seen: list[str] = []
    try:
        monkeypatch.setattr(searchlib, "ONE_PASS", True)
        conn.set_trace_callback(seen.append)
        r = searchlib.run_search(
            conn, searchlib.parse_params(QueryParams(f"q={WORD}"), 400), 2)
        conn.set_trace_callback(None)
    finally:
        conn.close()
    assert r["total"] == 8 and len(r["rows"]) == 2, (r["total"], r["rows"])
    snipped = [s for s in seen if "snippet(" in s]
    assert len(snipped) == 1, snipped
    # the trace carries the statement with its values written in
    assert ("FROM entries_fts WHERE entries_fts MATCH '\"wardrobe\"'"
            " AND +entries_fts.rowid IN (SELECT pid FROM page))"
            in snipped[0]), snipped[0]
    hits = snipped[0].split(" hits AS ", 1)[1]
    assert "rank" not in hits.split("snippet(")[0], hits
