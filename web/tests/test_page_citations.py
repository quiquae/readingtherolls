"""The citation that names a printed volume and a page.

Two halves. The reading half is `etl.pagecites` on its own, given the shapes
the scans actually print; the serving half is the entry page and the printed
page view, given rows the pass would have written.

The rule these all guard is one rule: a citation is followed exactly as far as
it can be justified, and where it stops the page SAYS so. A link to a plausible
page is worse than no link, because a reader cannot tell the two apart.
"""
from __future__ import annotations

import sqlite3

import pytest

from etl import pagecites


# --------------------------------------------------------------------------
# reading the footnote
# --------------------------------------------------------------------------

def one(text):
    refs = pagecites.references_in(text)
    assert refs, f"no citation read from {text!r}"
    return refs[0]


def test_reads_the_owners_example():
    r = one("of letters patent dated at Westminster, 4 May, 19 Henry III. "
            "[Calendar of Patent Rolls, 1232-1247, p. 103.]")
    assert r["series"] == "patent"
    assert r["span"] == (1232, 1247)
    assert r["page_from"] == 103
    assert r["cited_date"] == "1235-05-04"
    assert "1232-1247" in r["quoted"]


def test_reads_the_abbreviations_and_the_ocrs_own_spellings():
    assert one("[Cal. Patent Rolls, 27 Ed. I, p. 427]")["series"] == "patent"
    # the scans read a capital R as a B often enough to be worth naming
    assert one("[Calendar of Patent Bolls, 1301-1307, p. 241.]")["span"] \
        == (1301, 1307)
    assert one("(See Calendar of Close Rolls, 1364-1368, p. 12.)")["series"] \
        == "close"
    assert one("[Calendar of the Charter Rolls, vol. i. p . 258]")["volno"] == 1
    assert one("as above, p . 575.")["page_from"] == 575


def test_a_page_range_is_a_range_and_a_list_is_not():
    assert one("[Calendar of Patent Rolls, 1 Edward III, pp. 98-99]")["page_to"] == 99
    # "pp. 93, 94" is two pages, not pages 93 to 94; nothing is invented
    assert one("[Calendar pp. 93, 94.]")["page_to"] is None


def test_a_work_we_do_not_hold_is_named_not_read_past():
    r = one("[Monasticon, Vol. V, p. 590.]")
    assert r["work"] == "the Monasticon"
    assert r["series"] is None


def test_ibid_takes_the_work_of_the_citation_before_it():
    refs = pagecites.references_in(
        "[Monasticon, Vol. V, p. 590.] 2. A charter of Henry II. [Ibid. p. 96.]")
    assert len(refs) == 2
    assert refs[1]["work"] == "the Monasticon"


def test_the_entrys_own_date_is_not_read_as_a_volume():
    """The bug this test exists for: 90 characters in front of "See p. 610"
    hold the entry's OWN date, and reading it as the citation's designator
    named a volume nobody cited, 1,929 times on the served corpus."""
    r = one("Writ, 20 August, 23 Edward III. See p. 610.")
    assert r["regnal"] is None
    assert r["span"] is None
    assert r["page_from"] == 610


def test_a_page_number_with_no_citation_around_it_is_not_a_citation():
    assert pagecites.references_in("a rent of 40s. and p 12 acres of land") == []
    assert pagecites.references_in(
        "to hold the manor rendering yearly 6 marks p. 4 at the Exchequer") == []


def test_the_volumes_own_printed_index_is_not_citing_anything():
    """An index writes "Philip, 83 (p. 59)", an item number and the page it is
    on. Those index pages are in the corpus as entries, and the "See also"
    three lines up let one of them through into a link that named the wrong
    act."""
    assert pagecites.references_in(
        "FitzNichole, Maurice, 43. See also Herbert. Philip, 83 (p. 59), 92 bis.") == []
    # and a real footnote inside a bracket is still read
    assert [r["page_from"] for r in pagecites.references_in(
        "of a charter dated at Westminster. [Calendar, Vol. I. p. 429.]")] == [429]


# --------------------------------------------------------------------------
# resolving it against what we hold
# --------------------------------------------------------------------------

def holdings_db() -> sqlite3.Connection:
    """A corpus with two printed volumes of one series: one paginated, one not."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
      CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT, name TEXT);
      CREATE TABLE volumes (id INTEGER PRIMARY KEY, roll_type_id INTEGER,
        volume_code TEXT, title TEXT);
      CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,
        year INTEGER, entry_date TEXT, page_number INTEGER, entry_order INTEGER,
        entry_text TEXT, slug TEXT);
      INSERT INTO roll_types VALUES (1, 'patent', 'Patent Rolls');
      INSERT INTO volumes VALUES (1, 1, 'patent/scan', 'Patent Rolls (1232 to 1247)');
      INSERT INTO volumes VALUES (2, 1, 'patent/text', 'Patent Rolls (1247 to 1258)');
    """)
    rows = []
    # volume 1: 1232 to 1247, read with printed page numbers, ten acts a page
    eid = 0
    for year in range(1232, 1248):
        for i in range(10):
            eid += 1
            rows.append((eid, 1, year, f"{year}-05-{i + 1:02d}", year - 1131,
                         i, "text " * 60, f"a{eid}"))
    # volume 2: 1247 to 1258, transcribed without page numbers
    for year in range(1247, 1259):
        for i in range(10):
            eid += 1
            rows.append((eid, 2, year, f"{year}-05-{i + 1:02d}", None, i,
                         "text " * 60, f"b{eid}"))
    conn.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    return conn


@pytest.fixture(scope="module")
def hold():
    return pagecites.Holdings(holdings_db())


def resolved(text, hold, own_volume=1):
    return pagecites.resolve(one(text), hold, own_volume)


def test_the_span_names_the_book_and_the_date_names_the_act(hold):
    # 3 May, 24 Henry III is 1240, and one act on p. 109 carries that date
    out = resolved("letters patent dated 3 May, 24 Henry III. "
                   "[Calendar of Patent Rolls, 1232-1247, p. 109.]", hold)
    assert out["cited_date"] == "1240-05-03"
    assert out["outcome"] == "entry"
    assert out["confidence"] == "probable"
    assert "p. 109" in out["note"]


def test_a_page_we_cannot_narrow_to_one_act_is_a_page_not_a_guess(hold):
    out = resolved("[Calendar of Patent Rolls, 1232-1247, p. 109.]", hold)
    assert out["outcome"] == "page"
    assert out["target_entry_id"] is None
    assert "10 acts" in out["note"]


def test_a_volume_without_printed_pages_says_so(hold):
    out = resolved("letters patent dated 3 May, 1250. "
                   "[Calendar of Patent Rolls, 1247-1258, p. 300.]", hold)
    assert out["outcome"] == "volume"
    assert "without printed page numbers" in out["note"]


def test_a_span_no_volume_of_ours_answers_is_quoted_not_linked(hold):
    out = resolved("[Calendar of Patent Rolls, 1461-1467, p. 408.]", hold)
    assert out["outcome"] == "series"
    assert out["volume_id"] is None


def test_a_book_we_do_not_hold_is_named_and_never_linked(hold):
    out = resolved("[Prynne, Records, iii, p. 61.]", hold)
    assert out["outcome"] == "not_held"
    assert out["volume_id"] is None and out["target_entry_id"] is None
    assert "Prynne" in out["note"]


def test_see_above_means_the_volume_being_read(hold):
    out = resolved("in terms as above, p. 109.", hold, own_volume=1)
    assert out["outcome"] == "page"
    assert out["volume_id"] == 1


def test_a_page_read_only_in_part_is_not_claimed_as_one_act():
    """A page held as a fragment is not "a single entry on that page": both of
    the two wrong links found in a twenty-link audit were pages read at a
    tenth of their volume's length."""
    conn = holdings_db()
    conn.execute("DELETE FROM entries WHERE volume_id = 1 AND page_number = 110"
                 " AND entry_order > 0")
    conn.execute("UPDATE entries SET entry_text = 'x'"
                 " WHERE volume_id = 1 AND page_number = 110")
    conn.commit()
    hold = pagecites.Holdings(conn)
    assert len(hold.on_page(1, 110)) == 1 and not hold.page_is_whole(1, 110)
    out = resolved("in terms as above, p. 110.", hold, own_volume=1)
    assert out["outcome"] == "page"
    assert out["target_entry_id"] is None


def test_every_row_carries_its_evidence_and_its_reason(hold):
    for text in ("[Calendar of Patent Rolls, 1232-1247, p. 109.]",
                 "[Prynne, Records, iii, p. 61.]",
                 "[Calendar of Patent Rolls, 1461-1467, p. 408.]",
                 "as above, p. 109."):
        out = resolved(text, hold)
        assert out["quoted"], text
        assert out["note"], text
        assert out["outcome"] in pagecites.OUTCOMES
        assert out["confidence"] in (None, "possible", "probable")


def test_the_whole_pass_writes_a_table_a_csv_and_sweeps_clean(tmp_path):
    """Build, propose and sweep, on a corpus small enough to read.

    The sweep is the check a foreign key cannot make, so it has to be exercised
    against rows the pass itself wrote rather than against rows invented here."""
    db = tmp_path / "small.db"
    src = holdings_db()
    dst = sqlite3.connect(str(db))
    src.backup(dst)
    dst.execute("UPDATE entries SET entry_text = entry_text ||"
                " ' [Calendar of Patent Rolls, 1232-1247, p. 109.]'"
                " WHERE volume_id = 2 AND entry_order = 0")
    dst.execute("UPDATE entries SET entry_text = entry_text ||"
                " ' [Monasticon, Vol. V, p. 590.]'"
                " WHERE volume_id = 2 AND entry_order = 1")
    dst.commit()
    csv_path = tmp_path / "page_citation_decisions.csv"
    stats = pagecites.build(dst, quiet=True, csv_path=str(csv_path))
    # 12 entries in volume 2 carry each of the two citations: a real count,
    # not a LIMIT, and every one of the 24 lands somewhere it can justify.
    assert stats["references"] == 24
    assert dict(dst.execute("SELECT outcome, COUNT(*) FROM"
                            " entry_page_citations GROUP BY 1")) == {
        "page": 12, "not_held": 12}
    # a rerun owns its rows rather than doubling them
    pagecites.build(dst, quiet=True)
    assert dst.execute("SELECT COUNT(*) FROM entry_page_citations").fetchone()[0] \
        == stats["references"]
    assert csv_path.exists()
    found = pagecites.sweep(dst)
    assert not [k for k, v in found.items() if v["count"]], found
    # and the sweep catches an entry that has moved out from under a link
    dst.execute("UPDATE entries SET entry_text = 'nothing like the citation'")
    dst.commit()
    assert pagecites.sweep(dst)["quote_not_in_text"]["count"] > 0


# --------------------------------------------------------------------------
# what the site does with them
# --------------------------------------------------------------------------

def seed(db_path, rows):
    conn = sqlite3.connect(str(db_path))
    pagecites.ensure_schema(conn)
    conn.execute("DELETE FROM entry_page_citations")
    conn.executemany(
        "INSERT INTO entry_page_citations (entry_id, quoted, work, series,"
        " page_from, page_to, cited_date, relation, outcome, volume_id,"
        " target_entry_id, confidence, note) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        rows)
    conn.commit()
    conn.close()


def test_entry_page_shows_the_footnote_its_quote_and_where_it_leads(client, db_path):
    seed(db_path, [
        (1, "Calendar of Patent Rolls, 1232-1247, p. 103", None, "patent",
         103, None, "1275-06-10", "cites", "entry", 1, 2, "probable",
         "Resolved to the volume printed for 1232 to 1247, p. 103."),
        (1, "Prynne, Records, iii, p. 61", "Prynne's Records", None, 61, None,
         None, "cites", "not_held", None, None, None,
         "Cites Prynne's Records, which this corpus does not hold."),
    ])
    html = client.get("/entry/patent-edw1-vol1-1").text
    assert "Printed volumes this entry cites" in html
    # the quoted words, so a reader can check the link against the scan
    assert "Calendar of Patent Rolls, 1232-1247, p. 103" in html
    assert "/entry/patent-edw1-vol1-2" in html
    # and the one we cannot follow is named, not silently dropped
    assert "Prynne" in html
    assert "not held here" in html


def test_a_citation_we_could_not_follow_carries_no_link(client, db_path):
    seed(db_path, [
        (2, "Monasticon, Vol. V, p. 590", "the Monasticon", None, 590, None,
         None, "cites", "not_held", None, None, None,
         "Cites the Monasticon, which this corpus does not hold."),
    ])
    html = client.get("/entry/patent-edw1-vol1-2").text
    assert "Monasticon" in html
    assert "/volume/None" not in html and 'href="None"' not in html


def test_the_block_is_absent_when_the_entry_cites_nothing(client, db_path):
    seed(db_path, [])
    assert "Printed volumes this entry cites" not in \
        client.get("/entry/patent-edw1-vol1-3").text


def test_a_printed_page_view_lists_that_pages_acts(client, db_path):
    # page_number is added by the OCR pass, not by the base schema: the same
    # shape a corpus built before that pass has, which is why the route checks
    # for the column rather than assuming it.
    conn = sqlite3.connect(str(db_path))
    if "page_number" not in {r[1] for r in conn.execute(
            "PRAGMA table_info(entries)")}:
        conn.execute("ALTER TABLE entries ADD COLUMN page_number INTEGER")
    conn.execute("UPDATE entries SET page_number = 103 WHERE id IN (1, 2)")
    conn.commit()
    conn.close()
    html = client.get("/volume/patent/edw1_vol1?p=103").text
    assert "Printed page 103" in html
    assert "/entry/patent-edw1-vol1-1" in html
    assert "/entry/patent-edw1-vol1-2" in html


def test_a_page_we_hold_nothing_for_says_so_rather_than_showing_nothing(client):
    html = client.get("/volume/patent/edw1_vol1?p=9999").text
    assert "No entry in this corpus carries p. 9999" in html


def test_a_page_that_is_not_a_number_is_simply_the_volume(client):
    html = client.get("/volume/patent/edw1_vol1?p=' OR 1=1").text
    assert "Printed page" not in html
    assert "patent/edw1_vol1" in html
