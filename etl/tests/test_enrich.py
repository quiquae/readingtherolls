"""Item building: the entry text is cut into acts and the cuts are exact.

The pass this covers was dead on the whole corpus. `segment_entry` looked for a
boundary only at the start of a LINE, and no stored entry contains a newline
(536,214 of 536,214 in data/rolls_ocr_demo.db), so it returned the whole entry
as one item every time and `entries.n_items` was 1 everywhere. These tests pin
what it now does, and above all that no text is lost: when an entry has more
than one act the entry page shows the ITEMS instead of the entry text, so a
character that falls out of a span disappears from the site.
"""
import sqlite3

from etl import enrich


ONE_ACT = ("Acknowledgment of the receipt from Llewellin son of Griffith of"
           " 3,000 marks for the Christmas term.")
THREE_ACTS = ("Grant to William de Kaynesham of the manor of Penbeher."
              " Mandate in pursuance to the sheriff of Somerset."
              " Pardon to Hugh de Strubbi of his trespass.")


def test_an_entry_with_no_internal_formula_is_one_item():
    spans = enrich.segment_entry(ONE_ACT)
    assert len(spans) == 1
    assert spans[0] == (0, len(ONE_ACT), ONE_ACT)


def test_an_entry_recording_several_acts_is_split_into_them():
    spans = enrich.segment_entry(THREE_ACTS)
    assert [t.split()[0] for _, _, t in spans] == ["Grant", "Mandate", "Pardon"]


def test_the_offsets_slice_the_stored_text_exactly():
    # char_start/char_end are a claim about the stored entry_text: a reader
    # following them must land on the item, not near it
    for text in (ONE_ACT, THREE_ACTS, "", "   "):
        for start, end, item in enrich.segment_entry(text):
            assert text[start:end] == item


def test_the_spans_cover_the_entry_with_no_gaps():
    spans = enrich.segment_entry(THREE_ACTS)
    assert spans[0][0] == 0 and spans[-1][1] == len(THREE_ACTS)
    assert "".join(t for _, _, t in spans) == THREE_ACTS


def test_an_empty_entry_produces_no_items():
    assert enrich.segment_entry("") == []
    assert enrich.segment_entry(None or "") == []


def _corpus(rows):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY,"
                 " entry_text TEXT, source_file TEXT,"
                 " primary_type TEXT, n_items INTEGER)")
    conn.executemany("INSERT INTO entries (id, entry_text, source_file)"
                     " VALUES (?, ?, ?)", rows)
    conn.commit()
    enrich.ensure_schema(conn)
    return conn


def test_build_items_writes_one_row_per_act_and_counts_them():
    conn = _corpus([(1, THREE_ACTS, "page1"), (2, ONE_ACT, "page1")])
    stats = enrich.build_items(conn, quiet=True)
    assert stats["entries"] == 2
    assert stats["items"] == 4            # 3 acts + 1 act, NOT 2
    counts = dict(conn.execute("SELECT id, n_items FROM entries").fetchall())
    assert counts == {1: 3, 2: 1}
    types = [r[0] for r in conn.execute(
        "SELECT item_type FROM entry_items WHERE entry_id = 1"
        " ORDER BY item_order")]
    assert types == ["grant", "mandate", "pardon"]


def test_the_stored_offsets_point_back_into_the_entry_text():
    conn = _corpus([(1, THREE_ACTS, "page1")])
    enrich.build_items(conn, quiet=True)
    for r in conn.execute("SELECT char_start, char_end, item_text FROM"
                          " entry_items WHERE entry_id = 1"):
        assert THREE_ACTS[r["char_start"]:r["char_end"]] == r["item_text"]
    # and the second item does NOT start at 0, which is what the broken
    # line-based splitter wrote on every row in the corpus
    starts = [r[0] for r in conn.execute(
        "SELECT char_start FROM entry_items WHERE entry_id = 1"
        " ORDER BY item_order")]
    assert starts[0] == 0 and starts[1] > 0


def test_the_like_still_inherits_across_entries_on_the_same_page():
    conn = _corpus([(1, "Pardon to John for the death of Hugh.", "page1"),
                    (2, "The like for the town of Oxford.", "page1"),
                    (3, "The like for the city of York.", "page2")])
    enrich.build_items(conn, quiet=True)
    types = [r[0] for r in conn.execute(
        "SELECT primary_type FROM entries ORDER BY id")]
    # entry 2 inherits the pardon; entry 3 opens a new page and cannot
    assert types[:2] == ["pardon", "pardon"]
    assert types[2] != "pardon"


def test_the_meta_counts_are_acts_and_split_entries_not_the_entry_count():
    # meta.items_built read 536,214 on the live corpus, which was just the
    # entry count: the number the site quotes has to measure the acts
    conn = _corpus([(1, THREE_ACTS, "page1"), (2, ONE_ACT, "page1")])
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    stats = enrich.build_items(conn, quiet=True)
    conn.executemany(
        "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
        [("items_built", str(stats["items"])),
         ("entries_split", str(stats["split_entries"]))])
    meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    assert meta["items_built"] == "4"      # acts, not the 2 entries
    assert meta["entries_split"] == "1"
