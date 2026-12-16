import json
import re
import sqlite3

from web.coverage import corpus_coverage, reign_coverage
from web.tests.conftest import build_test_db


def _corpus(tmp_path, rows=(), extra_volumes=()):
    """The fixture corpus, with an inventory beside it that this test wrote.

    The fixture holds patent entries dated 1275 (twice) and 1276 (uncertain),
    and close entries dated 1354, which is enough for every claim below.
    """
    db = tmp_path / "corpus.db"
    build_test_db(db)
    d = tmp_path / "aalt"
    d.mkdir()
    (d / "aalt_calendar_inventory.json").write_text(json.dumps(list(rows)))
    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    for code, roll, monarch in extra_volumes:
        conn.execute("INSERT INTO volumes (roll_type_id, monarch_id, volume_code)"
                     " VALUES (?, ?, ?)", (roll, monarch, code))
    conn.commit()
    return conn, str(db)


def _setup(tmp_path, rows, volume_codes):
    d = tmp_path / "aalt"
    d.mkdir()
    (d / "aalt_calendar_inventory.json").write_text(json.dumps(rows))
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE volumes (volume_code TEXT)")
    c.executemany("INSERT INTO volumes VALUES (?)", [(v,) for v in volume_codes])
    return c, str(tmp_path / "corpus.db")


def test_a_reign_with_no_records_says_why(tmp_path):
    """A reign showing nothing has not been skipped; usually no scan exists."""
    rows = [{"reign": "Henry V", "series": "Patent Rolls", "ia_identifier": ""},
            {"reign": "Henry V", "series": "Patent Rolls", "ia_identifier": "",
             "host": "reference.example.org"}]
    c, db = _setup(tmp_path, rows, [])
    cov = reign_coverage(c, db, "Henry V")
    assert cov["totals"]["processed"] == 0
    # the states are claims we can defend: what we have searched, and where a
    # transcription lives, never a claim about copyright
    assert cov["totals"]["no scan found yet"] == 1
    assert cov["totals"]["another site's transcription"] == 1


def test_processed_counts_only_volumes_actually_ingested(tmp_path):
    rows = [{"reign": "Edward I", "series": "Close Rolls", "ia_identifier": "aaa"},
            {"reign": "Edward I", "series": "Close Rolls", "ia_identifier": "bbb"}]
    c, db = _setup(tmp_path, rows, ["close/ia_aaa"])
    cov = reign_coverage(c, db, "Edward I")
    assert cov["totals"]["processed"] == 1
    assert cov["totals"]["awaiting processing"] == 1


def test_no_inventory_anywhere_means_silence_not_a_claim_of_emptiness(monkeypatch):
    """With no inventory the section must be absent, never rendered as zeros:
    'nothing known' and 'nothing exists' are different claims."""
    from web import coverage
    monkeypatch.setattr(coverage, "inventory_path", lambda _db: "")
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE volumes (volume_code TEXT)")
    assert coverage.reign_coverage(c, "anywhere.db", "Edward I") is None


def test_a_corpus_without_its_own_inventory_falls_back_to_the_shipped_one():
    """Documented behaviour: a deployment may carry the app and a database
    without the working data directory."""
    from web.coverage import inventory_path
    assert inventory_path("/nowhere/corpus.db").endswith(
        "aalt_calendar_inventory.json")


def test_the_year_count_uses_only_dates_the_corpus_trusts(tmp_path):
    """The fixture's 1276 patent entry is dated 'uncertain'. Counting it would
    stretch the series a year past anything it can defend."""
    conn, db = _corpus(tmp_path)
    patent = next(s for s in corpus_coverage(conn, db)["series"]
                  if s["code"] == "patent")
    assert (patent["y0"], patent["y1"]) == (1275, 1275)
    assert patent["years_held"] == 1 and patent["gaps"] == []


def test_a_gap_inside_a_series_is_named_year_by_year(tmp_path):
    """The real measure: which years hold nothing, counted, not estimated."""
    conn, db = _corpus(tmp_path)
    conn.execute("INSERT INTO entries (id, slug, volume_id, roll_type_id,"
                 " monarch_id, source_url, entry_date, date_confidence, year,"
                 " entry_text, entry_order) VALUES (90, 'late', 1, 1, 1,"
                 " 'https://example.test/x', '1279-01-01', 'exact', 1279, 'x', 90)")
    patent = next(s for s in corpus_coverage(conn, db)["series"]
                  if s["code"] == "patent")
    assert patent["years_span"] == 5 and patent["years_held"] == 2
    assert [(g["y0"], g["y1"]) for g in patent["gaps"]] == [(1276, 1278)]


def test_a_reign_with_nothing_published_and_nothing_held_is_not_a_row(tmp_path):
    """An absent volume is not a missing one: no patent volume was published
    for Edward III here and the corpus holds no patent entry from him, so the
    series must not show him at all."""
    conn, db = _corpus(tmp_path)
    patent = next(s for s in corpus_coverage(conn, db)["series"]
                  if s["code"] == "patent")
    assert [r["reign"] for r in patent["reigns"]] == ["Edward I"]


def test_a_reign_that_published_volumes_we_lack_is_a_row(tmp_path):
    """The other half: nothing held, but volumes exist, so it IS a gap."""
    conn, db = _corpus(tmp_path, rows=[
        {"series": "Calendar of Patent Rolls", "reign": "Edward III",
         "year_first": 1350, "year_last": 1352, "ia_identifier": ""}])
    patent = next(s for s in corpus_coverage(conn, db)["series"]
                  if s["code"] == "patent")
    row = next(r for r in patent["reigns"] if r["reign"] == "Edward III")
    assert row["entries"] == 0 and row["no scan found yet"] == 1


def test_no_scan_found_does_not_mean_the_years_are_missing(tmp_path):
    """A bibliography's link list is not the corpus. Where another scan has
    already supplied a volume's years, saying only "no scan found yet" would
    contradict the volume list on the same page."""
    conn, db = _corpus(tmp_path, rows=[
        {"series": "Calendar of Patent Rolls", "reign": "Edward I",
         "year_first": 1275, "year_last": 1275, "ia_identifier": ""},
        {"series": "Calendar of Patent Rolls", "reign": "Edward I",
         "year_first": 1276, "year_last": 1276, "ia_identifier": ""}])
    cov = corpus_coverage(conn, db)
    patent = next(s for s in cov["series"] if s["code"] == "patent")
    assert patent["not_here"] == 2
    # 1275 is held; 1276 is in the corpus only as an entry it cannot date
    assert patent["years_here"] == 1
    assert reign_coverage(conn, db, "Edward I")["totals"]["years_here"] == 1


def test_the_inventory_series_names_meet_the_corpus_ones(tmp_path):
    """"Close Rolls (Latin edition)" is the bibliography's name for a series
    the corpus simply calls Close Rolls. Normalising is what lets a published
    volume be checked against the years actually held."""
    conn, db = _corpus(tmp_path, rows=[
        {"series": "Close Rolls (Latin edition)", "reign": "Edward III",
         "year_first": 1354, "year_last": 1354, "ia_identifier": ""}])
    close = next(s for s in corpus_coverage(conn, db)["series"]
                 if s["code"] == "close")
    assert close["years_here"] == 1


def test_a_series_the_corpus_does_not_hold_is_named_not_dropped(tmp_path):
    """Silence would read as a gap in the corpus. It is not one: the series
    lies outside the reigns this project covers."""
    conn, db = _corpus(tmp_path, rows=[
        {"series": "Acts of the Privy Council", "reign": "Elizabeth I",
         "year_first": 1558, "year_last": 1560, "ia_identifier": "",
         "host": "reference.example.org"}])
    cov = corpus_coverage(conn, db)
    assert [e["name"] for e in cov["elsewhere"]] == ["Acts of the Privy Council"]
    assert cov["elsewhere"][0]["another site's transcription"] == 1
    assert "Acts of the Privy Council" not in [s["name"] for s in cov["series"]]


def test_a_run_of_years_that_holds_entries_leads_to_them(client):
    """A band on the coverage bar IS a set of entries. Reaching them should not
    mean leaving the page and rebuilding the range as a search by hand. A run
    holding nothing has nowhere to go and stays a plain band, which is the
    distinction the whole page is about."""
    body = client.get("/coverage").text
    held = re.findall(r'<a class="cov-seg cov-done"[^>]*href="([^"]+)"', body)
    assert held, "no run of years offers its entries"
    for href in held:
        m = re.match(r"/search\?roll=(\w+)&amp;date_from=(\d{4})&amp;"
                     r"date_to=(\d{4})$", href)
        assert m, f"a band leads somewhere unreadable: {href}"
        assert int(m.group(2)) <= int(m.group(3))
    # a gap is a band with nothing behind it, so it is never an anchor (the
    # fixture corpus may hold no gap at all, hence the guard)
    assert '<a class="cov-seg cov-none"' not in body


def test_the_coverage_page_says_what_its_words_mean(client):
    """The claims the states are worded as belong in the text, not in a hover:
    what our searching means, and what a licence covers."""
    r = client.get("/coverage")
    assert r.status_code == 200
    assert "means we have not found one, not" in r.text
    assert "out of\n      Crown copyright" in r.text
    assert "the licence covers that transcription" in r.text
    assert "no year, or only an uncertain one" in r.text   # the year measure, stated
    assert "Patent Rolls" in r.text and "Close Rolls" in r.text


def test_a_reign_read_from_another_reigns_volume_counts_it(tmp_path):
    """Patent Rolls 1476-1485 is filed under Edward IV and holds Richard
    III's 1,571 entries; the reign's row printed them beside no volume."""
    conn, db = _corpus(tmp_path)
    patent_id = conn.execute("SELECT id FROM roll_types WHERE code = 'patent'").fetchone()[0]
    eid, mid = conn.execute("SELECT id, monarch_id FROM entries WHERE roll_type_id = ?"
                            " ORDER BY id LIMIT 1", (patent_id,)).fetchone()
    other, name = conn.execute("SELECT id, name FROM monarchs WHERE id <> ?"
                               " ORDER BY reign_start LIMIT 1", (mid,)).fetchone()
    conn.execute("UPDATE entries SET monarch_id = ? WHERE id = ?", (other, eid))
    conn.commit()
    patent = next(s for s in corpus_coverage(conn, db)["series"] if s["code"] == "patent")
    row = next(r for r in patent["reigns"] if r["reign"] == name)
    assert row["entries"] == 1 and row["volumes"] == 1 and row["volumes_shared"]
    filed = next(r for r in patent["reigns"] if r["entries"] and r["reign"] != name)
    assert not filed["volumes_shared"]
