"""The write of `etl.lostpages`: the acts of the lost pages ADDED to the
corpus through a ledger of the rows added, every cell written, and taken back
by it. Nothing a stored row holds moves either way (decision 1): the apply
only inserts, and the revert deletes only a row its own ledger added that
still holds every cell as written and that no other table points at."""
import csv
import hashlib
import sqlite3

import pytest

from etl import lostpages as lp
from etl.textnorm import text_hash


def _corpus():
    conn = sqlite3.connect(":memory:")
    cols = ", ".join(f"{c} {'TEXT' if c in lp.TEXT_COLUMNS else 'INTEGER'}"
                     for c in lp.ROW_COLUMNS if c != "slug")
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (7, 'ric2'), (8, 'hen4');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " roll_type_id INTEGER, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 'patent/ia_vol', 3, 7);"
        f"CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE, {cols},"
        " is_canonical INTEGER, like_of_entry_id INTEGER, location_id INTEGER);"
        "CREATE TABLE entry_items (id INTEGER PRIMARY KEY, entry_id INTEGER);")
    for i, (leaf, text) in enumerate([(11, "Grant to the prior of Montacute."),
                                       (13, "Licence to the abbot of Selby.")], 1):
        conn.execute(
            "INSERT INTO entries (slug, volume_id, roll_type_id, monarch_id,"
            " source, source_url, entry_text, entry_order, leaf, text_hash,"
            " date_confidence, n_items) VALUES (?,1,3,7,'ia','u',?,?,?,?,"
            "'inferred',1)",
            (f"patent-ia_vol-{i:05d}", text, i, leaf, text_hash(text)))
    conn.commit()
    return conn


def _act(slug, order, text, **kw):
    act = {"leaf": 12, "page_number": 3, "raw_date_text": "Nov. 14",
           "entry_date": "1387-11-14", "date_confidence": "inferred",
           "year": 1387, "month": 11, "regnal_year": 11, "reign": "ric2",
           "membrane": "8", "source_url": "https://archive.org/details/vol/page/n11",
           "source_ref": "vol p. 3", "folio": None, "ocr_confidence": 91,
           "raw_location_text": "Westminster", "primary_type": "grant",
           "entry_order": order, "slug": slug, "entry_text": text}
    act.update(kw)
    return act


def _result(acts, refused=False, refused_pages=()):
    return {"refused_pages": list(refused_pages),
            "volumes": [{"identifier": "vol", "volume_id": 1,
                         "refused": refused, "new": acts}]}


ACTS = [_act("patent-ia_vol-00001a", 1.01, "Grant to Gilbert Stakford, trumpour."),
        _act("patent-ia_vol-00001b", 1.02, "Pardon to John Commartyn.",
             raw_date_text="Nov. 18", entry_date=None, year=None, month=None,
             date_confidence="uncertain", reign="hen4")]


def _digest(conn, where="1"):
    h = hashlib.sha256()
    for row in conn.execute(f"SELECT * FROM entries WHERE {where} ORDER BY id"):
        h.update(repr(tuple(row)).encode())
    return h.hexdigest()


def test_a_row_carries_the_columns_the_ingest_writes():
    conn = _corpus()
    rows = lp.rows_to_add(conn, _result(ACTS))
    assert [r["slug"] for r in rows] == [a["slug"] for a in ACTS]
    first, second = rows
    assert first["identifier"] == "vol"
    assert (first["volume_id"], first["roll_type_id"], first["monarch_id"]) == (1, 3, 7)
    # the act's own reign files it, as the ingest's `_entry_mon_id` does
    assert second["monarch_id"] == 8
    assert first["source"] == "ia" and first["n_items"] == 1
    assert first["text_hash"] == text_hash(ACTS[0]["entry_text"])
    assert first["entry_order"] == 1.01 and first["leaf"] == 12
    assert second["entry_date"] is None and second["date_confidence"] == "uncertain"
    assert set(lp.ROW_COLUMNS) <= set(first)


def test_a_refused_page_or_volume_writes_nothing():
    conn = _corpus()
    with pytest.raises(lp.LostPagesError):
        lp.rows_to_add(conn, _result(ACTS, refused=True))
    with pytest.raises(lp.LostPagesError):
        lp.rows_to_add(conn, _result(ACTS, refused_pages=[("vol", 12, "SHA-256")]))


def test_apply_adds_the_rows_and_records_every_cell(tmp_path):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    stored = _digest(conn)
    got = lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    assert got["added"] == 2
    held = {r["slug"]: r for r in lp.read_csv(ledger, lp.ROW_FIELDS)}
    assert set(held) == {a["slug"] for a in ACTS}
    assert all(r["status"] == "acted" for r in held.values())
    row = conn.execute("SELECT entry_text, entry_order, monarch_id FROM entries"
                       " WHERE slug = ?", (ACTS[1]["slug"],)).fetchone()
    assert row == (ACTS[1]["entry_text"], 1.02, 8)
    assert held[ACTS[1]["slug"]]["entry_order"] == "1.02"
    # no stored row moved
    assert _digest(conn, "slug NOT LIKE '%a' AND slug NOT LIKE '%b'") == stored


def test_apply_again_adds_nothing_and_keeps_the_ledger(tmp_path):
    conn = _corpus()
    ledger = tmp_path / "rows.csv"
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), str(ledger))
    first = ledger.read_bytes()
    got = lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), str(ledger))
    assert got["added"] == 0 and got["already"] == 2
    assert ledger.read_bytes() == first


def test_a_slug_another_row_holds_refuses_the_whole_write(tmp_path):
    conn = _corpus()
    clash = _act("patent-ia_vol-00002", 1.03, "Not the stored row's words.")
    ledger = tmp_path / "rows.csv"
    before = _digest(conn)
    with pytest.raises(lp.LostPagesError):
        lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS + [clash])),
                      str(ledger))
    assert _digest(conn) == before and not ledger.exists()


def test_revert_takes_back_exactly_what_it_added(tmp_path):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    before = _digest(conn)
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    after = _digest(conn)
    got = lp.revert_rows(conn, ledger)
    assert got["deleted"] == 2 and got["left"] == []
    assert _digest(conn) == before
    assert {r["status"] for r in lp.read_csv(ledger, lp.ROW_FIELDS)} == {"withdrawn"}
    # and applied again, the corpus is the first apply's, byte for byte
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    assert _digest(conn) == after


def test_revert_leaves_a_row_a_later_pass_wrote_over(tmp_path):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    conn.execute("UPDATE entries SET regnal_year = 12 WHERE slug = ?",
                 (ACTS[0]["slug"],))
    got = lp.revert_rows(conn, ledger)
    assert got["deleted"] == 1
    assert [slug for slug, _ in got["left"]] == [ACTS[0]["slug"]]
    assert "regnal_year" in got["left"][0][1]
    status = {r["slug"]: r["status"] for r in lp.read_csv(ledger, lp.ROW_FIELDS)}
    assert status == {ACTS[0]["slug"]: "acted", ACTS[1]["slug"]: "withdrawn"}


def test_revert_leaves_a_row_another_table_points_at(tmp_path):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    eid = conn.execute("SELECT id FROM entries WHERE slug = ?",
                       (ACTS[1]["slug"],)).fetchone()[0]
    conn.execute("INSERT INTO entry_items (entry_id) VALUES (?)", (eid,))
    conn.execute("UPDATE entries SET like_of_entry_id = ? WHERE slug = ?",
                 (eid, "patent-ia_vol-00001"))
    got = lp.revert_rows(conn, ledger)
    assert got["deleted"] == 1
    left = dict(got["left"])
    assert "entry_items" in left[ACTS[1]["slug"]]
    assert "entries.like_of_entry_id" in left[ACTS[1]["slug"]]


def test_the_gate_reads_the_corpus_not_the_ledgers_status(tmp_path):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    assert lp.rows_held(conn, str(tmp_path / "none.csv"))["entries"] == 0
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    got = lp.rows_held(conn, ledger)
    assert got["entries"] == 2 and got["missing"] == [] and got["moved"] == []
    # a later pass's date leaves the reading held
    conn.execute("UPDATE entries SET entry_date = '1387-11-18' WHERE slug = ?",
                 (ACTS[1]["slug"],))
    got = lp.rows_held(conn, ledger)
    assert got["moved"] == [] and got["written_over"] == [ACTS[1]["slug"]]
    # a re-ingest that drops a row, or a reading moved, is what it is there for
    conn.execute("DELETE FROM entries WHERE slug = ?", (ACTS[0]["slug"],))
    conn.execute("UPDATE entries SET entry_text = 'other' WHERE slug = ?",
                 (ACTS[1]["slug"],))
    got = lp.rows_held(conn, ledger)
    assert got["missing"] == [ACTS[0]["slug"]]
    assert got["moved"] == [ACTS[1]["slug"]]


def test_the_ledgers_columns_are_the_ingests():
    # the 24 columns `etl.aalt.ingest` writes for a parsed act, no more
    assert len(lp.ROW_COLUMNS) == 24
    import inspect
    from etl.aalt import ingest
    src = inspect.getsource(ingest.ingest)
    for c in lp.ROW_COLUMNS:
        assert c in src, c


def _gate(conn):
    from etl import verify
    ck = verify.Checks()
    verify.check_every_lost_page_row_is_still_held(conn, ck)
    assert len(ck.results) == 1
    return ck.results[0]


def test_the_verify_gate_fails_on_a_row_a_reingest_dropped(tmp_path, monkeypatch):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    monkeypatch.setattr(lp, "ROWS", ledger)
    monkeypatch.setattr(lp, "PAGES", str(tmp_path / "no-pages-here"))
    status, _, detail = _gate(conn)
    assert status == "PASS" and "added nothing" in detail
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    status, _, detail = _gate(conn)
    assert status == "PASS" and "all 2" in detail
    conn.execute("DELETE FROM entries WHERE slug = ?", (ACTS[0]["slug"],))
    status, _, detail = _gate(conn)
    assert status == "FAIL" and ACTS[0]["slug"] in detail


def test_the_verify_gate_fails_on_a_page_whose_bytes_moved(tmp_path, monkeypatch):
    conn = _corpus()
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "vol_leaf12.tsv").write_text("level\ttext\n", encoding="utf-8")
    rows = tmp_path / "lost.csv"
    with open(rows, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=lp.LEDGER_FIELDS)
        w.writeheader()
        w.writerow({**{k: "" for k in lp.LEDGER_FIELDS}, "identifier": "vol",
                    "leaf": "12", "reign": "ric2", "layout": "calendar",
                    "status": "confirmed", "tsv_sha256": "0" * 64})
    monkeypatch.setattr(lp, "ROWS", str(tmp_path / "rows.csv"))
    monkeypatch.setattr(lp, "PAGES", str(pages))
    monkeypatch.setattr(lp, "LEDGER", str(rows))
    status, _, detail = _gate(conn)
    assert status == "FAIL" and "SHA-256" in detail


def _surveyed(monkeypatch, conn, added=frozenset()):
    """The volume read with and without a lost leaf 12, its acts given: the
    stored rows' readings, and one act more on the lost leaf."""
    stored = [r[0] for r in conn.execute(
        "SELECT entry_text FROM entries WHERE slug NOT LIKE '%a'"
        " AND slug NOT LIKE '%b' ORDER BY entry_order")]
    def act(leaf, text):
        return {"leaf": leaf, "raw_date_text": "Nov. 14", "page_number": 3,
                "entry_date": "1387-11-14", "year": 1387, "page_year": 1387,
                "regnal_year": 11, "reign": "ric2", "entry_text": text}
    A = [act(11, stored[0]), act(13, stored[1])]
    B = [A[0], act(12, "Grant to Gilbert Stakford, trumpour, for life."), A[1]]
    monkeypatch.setattr(lp, "volume_pages", lambda ident, cache, overlay:
                        [([], None, L) for L in range(20)]
                        + ([("B", None, None)] if overlay else []))
    monkeypatch.setattr(lp, "parse", lambda ident, reign, layout, pages:
                        B if pages and pages[-1][0] == "B" else A)
    monkeypatch.setattr(lp, "fallback_moved", lambda a, b: set())
    result = lp.survey_volume(conn, "vol", "ric2", "calendar", {12: "tsv"},
                              {}, {}, "cache", added=added)
    return {"refused_pages": [], "volumes": [result]}


def test_apply_again_on_an_applied_corpus_adds_nothing(monkeypatch, tmp_path):
    """The survey reads the corpus without the rows its own ledger added and
    still holds as that reading: read with them, each new act opens a stored
    row and the volume is refused, so --apply again could never say 0."""
    conn = _corpus()
    ledger = tmp_path / "rows.csv"
    first = _surveyed(monkeypatch, conn)
    assert [a["slug"] for a in first["volumes"][0]["new"]] == ["patent-ia_vol-00001a"]
    lp.apply_rows(conn, lp.rows_to_add(conn, first), str(ledger))
    once = ledger.read_bytes()
    added = lp.added_slugs(conn, str(ledger))
    assert added == {"patent-ia_vol-00001a"}
    again = _surveyed(monkeypatch, conn, added=added)
    assert not again["volumes"][0]["refused"]
    assert again["volumes"][0]["new"] == first["volumes"][0]["new"]
    got = lp.apply_rows(conn, lp.rows_to_add(conn, again), str(ledger))
    assert got == {"added": 0, "already": 1}
    assert ledger.read_bytes() == once


def test_a_row_whose_reading_moved_is_a_stored_row_again(tmp_path):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    conn.execute("UPDATE entries SET entry_text = 'another reading' WHERE"
                 " slug = ?", (ACTS[0]["slug"],))
    assert lp.added_slugs(conn, ledger) == {ACTS[1]["slug"]}
    _, rows = lp.stored_rows(conn, "vol", added=lp.added_slugs(conn, ledger))
    assert ACTS[0]["slug"] in {r["slug"] for r in rows}
    assert ACTS[1]["slug"] not in {r["slug"] for r in rows}


def test_a_volume_whose_pages_another_scan_holds_is_set_aside():
    """The inquisitions' nos. 32 to 36 are lost from one scan of the book
    (`cu31924011387804`) and held by the other (`calendarofinquis02lond`,
    canonical, coordinates cipm05.27.1 on): added, they would be read twice
    over and `etl.identity` would move the twin's served coordinates. A
    volume whose new acts stand on a page another volume's rows hold
    coordinates on is set aside by name; the rest are written."""
    conn = _corpus()
    conn.executescript(
        "CREATE TABLE entry_identity (entry_id INTEGER, stable_id TEXT,"
        " form TEXT, is_primary INTEGER, fingerprint TEXT);"
        "INSERT INTO volumes VALUES (2, 'patent/ia_twin', 3, 7);"
        "INSERT INTO entries (slug, volume_id, roll_type_id, monarch_id,"
        " source, source_url, entry_text, entry_order, leaf, page_number,"
        " text_hash, date_confidence) VALUES ('patent-ia_twin-00001', 2, 3, 7,"
        " 'ia', 'u', 'Grant to Gilbert Stakford.', 1, 13, 3, 'h', 'inferred');")
    ids = dict(conn.execute("SELECT slug, id FROM entries"))
    conn.executemany("INSERT INTO entry_identity VALUES (?,?,'pinned',1,'f')",
                     [(ids["patent-ia_vol-00001"], "cpr9.2.1"),
                      (ids["patent-ia_vol-00002"], "cpr9.4.1"),
                      (ids["patent-ia_twin-00001"], "cpr9.3.1")])
    result = _result(ACTS)                       # both acts on page 3
    result["volumes"].append({"identifier": "other", "volume_id": 1,
                              "refused": False,
                              "new": [_act("patent-ia_vol-00002a", 2.01,
                                           "Pardon to Adam.", page_number=5)]})
    aside = lp.held_by_another_scan(conn, result)
    assert list(aside) == ["vol"]
    assert aside["vol"] == {3: ["patent-ia_twin-00001"]}
    rows = lp.rows_to_add(conn, result)
    assert [r["slug"] for r in rows] == ["patent-ia_vol-00002a"]


def test_no_coordinates_table_sets_nothing_aside():
    conn = _corpus()
    assert lp.held_by_another_scan(conn, _result(ACTS)) == {}


# The review of 2026-12-14 (§10 of the evidence): each of these was a way to
# break the write or its revert, reproduced on a synthetic corpus.

def _applied(tmp_path):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    ids = dict(conn.execute("SELECT slug, id FROM entries"))
    return conn, ledger, ids


def test_revert_leaves_a_row_an_other_id_points_at(tmp_path):
    """`entry_links` and `entry_rereadings` point at an entry by `other_id`
    (`REFERENCES entries`), and an added row has the highest id, so it is
    always the `other_id` of its pair."""
    conn, ledger, ids = _applied(tmp_path)
    conn.execute("CREATE TABLE entry_links (id INTEGER PRIMARY KEY,"
                 " entry_id INTEGER REFERENCES entries(id),"
                 " other_id INTEGER REFERENCES entries(id))")
    conn.execute("INSERT INTO entry_links (entry_id, other_id) VALUES (?, ?)",
                 (ids["patent-ia_vol-00001"], ids[ACTS[1]["slug"]]))
    got = lp.revert_rows(conn, ledger)
    assert dict(got["left"]) == {ACTS[1]["slug"]: "pointed at by entry_links.other_id"}


def test_revert_leaves_a_row_a_slug_or_a_path_names(tmp_path):
    conn, ledger, ids = _applied(tmp_path)
    conn.executescript(
        "CREATE TABLE entry_furniture (id INTEGER PRIMARY KEY, entry_slug TEXT);"
        "CREATE TABLE url_redirects (old_path TEXT PRIMARY KEY, new_path TEXT);")
    conn.execute("INSERT INTO entry_furniture (entry_slug) VALUES (?)",
                 (ACTS[0]["slug"],))
    conn.execute("INSERT INTO url_redirects VALUES ('/entry/cpr35.371.1', ?)",
                 ("/entry/" + ACTS[1]["slug"],))
    got = dict(lp.revert_rows(conn, ledger)["left"])
    assert got[ACTS[0]["slug"]] == "pointed at by entry_furniture.entry_slug"
    assert got[ACTS[1]["slug"]] == "pointed at by url_redirects.new_path"


def test_revert_leaves_a_row_whose_unrecorded_cell_a_later_pass_wrote(tmp_path):
    conn, ledger, ids = _applied(tmp_path)
    conn.execute("UPDATE entries SET location_id = 9, is_canonical = 1"
                 " WHERE slug = ?", (ACTS[0]["slug"],))
    conn.execute("UPDATE entries SET is_canonical = 1 WHERE slug = ?",
                 (ACTS[1]["slug"],))
    got = lp.revert_rows(conn, ledger)
    # a derived flag `etl.precompute` writes for every row is no later write
    assert got["deleted"] == 1
    assert dict(got["left"]) == {ACTS[0]["slug"]: "a later pass wrote location_id"}


def test_a_revert_that_cannot_commit_keeps_its_ledger(tmp_path):
    db = str(tmp_path / "c.db")
    mem = _corpus()
    disk = sqlite3.connect(db)
    mem.backup(disk)
    disk.close()
    conn = sqlite3.connect(db, timeout=0.2)
    ledger = str(tmp_path / "rows.csv")
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
    before = open(ledger, "rb").read()
    reader = sqlite3.connect(db, timeout=0.2)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM entries").fetchone()
    with pytest.raises(sqlite3.OperationalError):
        lp.revert_rows(conn, ledger)
    reader.rollback()
    assert open(ledger, "rb").read() == before
    assert conn.execute("SELECT count(*) FROM entries WHERE slug LIKE"
                        " '%00001_'").fetchone()[0] == 2


def test_apply_refuses_where_the_survey_now_reads_an_added_act_otherwise(tmp_path):
    conn, ledger, ids = _applied(tmp_path)
    other = [dict(ACTS[0], entry_text="Grant to Gilbert Stakford, harper."), ACTS[1]]
    with pytest.raises(lp.LostPagesError, match="otherwise"):
        lp.apply_rows(conn, lp.rows_to_add(conn, _result(other)), ledger)


def test_an_added_row_whose_reading_moved_refuses_its_volume_by_name(monkeypatch, tmp_path):
    conn = _corpus()
    ledger = tmp_path / "rows.csv"
    lp.apply_rows(conn, lp.rows_to_add(conn, _surveyed(monkeypatch, conn)),
                  str(ledger))
    conn.execute("UPDATE entries SET entry_text = 'read again' WHERE slug ="
                 " 'patent-ia_vol-00001a'")
    got = _surveyed(monkeypatch, conn, added=lp.added_slugs(conn, str(ledger)))
    vol = got["volumes"][0]
    assert vol["refused"]
    assert any("fractional" in b for b in vol["blocked"])


def test_the_survey_hands_its_added_rows_to_every_volume(monkeypatch):
    seen = []
    monkeypatch.setattr(lp, "laid_pages", lambda ledger, pages: ({("vol", 3): "t"}, []))
    monkeypatch.setattr(lp, "survey_volume", lambda *a, added=frozenset(), **k:
                        seen.append(added) or {})
    lp.survey(None, [{"identifier": "vol", "leaf": "3", "reign": "ric2",
                      "layout": "calendar", "printed_year": "",
                      "status": "confirmed"}], [], "p", "c", added={"x"})
    assert seen == [{"x"}]


def test_the_command_asks_its_ledger_what_it_added(monkeypatch, tmp_path):
    db = tmp_path / "c.db"
    sqlite3.connect(db).close()
    asked = []
    monkeypatch.setattr(lp, "read_csv", lambda path, fields: [])
    monkeypatch.setattr(lp, "added_slugs", lambda conn, path: {"from " + path})
    monkeypatch.setattr(lp, "survey", lambda conn, ledger, days, pages, cache,
                        added=frozenset(), heads=None: asked.append(added) or
                        {"refused_pages": [], "volumes": []})
    lp.main([str(db), "--rows", "the-ledger.csv"])
    assert asked == [{"from the-ledger.csv"}]


def test_the_gate_fails_on_an_added_reading_rewritten(tmp_path, monkeypatch):
    conn, ledger, ids = _applied(tmp_path)
    monkeypatch.setattr(lp, "ROWS", ledger)
    monkeypatch.setattr(lp, "PAGES", str(tmp_path / "no-pages-here"))
    conn.execute("UPDATE entries SET leaf = 99 WHERE slug = ?", (ACTS[0]["slug"],))
    status, _, detail = _gate(conn)
    assert status == "FAIL" and "read otherwise" in detail and "gone" not in detail


def test_the_gate_warns_where_a_ledgers_page_is_missing_here(tmp_path, monkeypatch):
    conn = _corpus()
    pages = tmp_path / "pages"
    pages.mkdir()
    rows = tmp_path / "lost.csv"
    with open(rows, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=lp.LEDGER_FIELDS)
        w.writeheader()
        w.writerow({**{k: "" for k in lp.LEDGER_FIELDS}, "identifier": "vol",
                    "leaf": "12", "reign": "ric2", "layout": "calendar",
                    "status": "confirmed", "tsv_sha256": "0" * 64})
    monkeypatch.setattr(lp, "ROWS", str(tmp_path / "rows.csv"))
    monkeypatch.setattr(lp, "PAGES", str(pages))
    monkeypatch.setattr(lp, "LEDGER", str(rows))
    status, _, detail = _gate(conn)
    assert status == "WARN" and "missing" in detail


@pytest.mark.parametrize("column, value", [
    ("entry_order", 7.5), ("page_number", 99), ("leaf", 99),
    ("source_url", "x"), ("volume_id", 2), ("source", "ref"),
    ("entry_text", "x"), ("text_hash", "x")])
def test_every_reading_column_moved_is_read_otherwise(tmp_path, column, value):
    conn, ledger, ids = _applied(tmp_path)
    conn.execute(f"UPDATE entries SET {column} = ? WHERE slug = ?",
                 (value, ACTS[0]["slug"]))
    assert lp.rows_held(conn, ledger)["moved"] == [ACTS[0]["slug"]]
    assert lp.added_slugs(conn, ledger) == {ACTS[1]["slug"]}


def test_a_clean_revert_leaves_the_gate_nothing_to_ask(tmp_path):
    conn, ledger, ids = _applied(tmp_path)
    lp.revert_rows(conn, ledger)
    assert lp.rows_held(conn, ledger) == {"entries": 0, "missing": [],
                                          "moved": [], "written_over": []}
    assert lp.added_slugs(conn, ledger) == set()


def test_the_ledger_holds_what_the_corpus_stored(tmp_path):
    conn = _corpus()
    ledger = str(tmp_path / "rows.csv")
    acts = [dict(ACTS[0], ocr_confidence=91.0, page_number=3.0)]
    lp.apply_rows(conn, lp.rows_to_add(conn, _result(acts)), ledger)
    row = lp.read_csv(ledger, lp.ROW_FIELDS)[0]
    assert (row["ocr_confidence"], row["page_number"]) == ("91", "3")
    assert lp.rows_held(conn, ledger)["moved"] == []


def test_an_apply_that_cannot_commit_leaves_its_ledger_first(tmp_path):
    db = str(tmp_path / "c.db")
    disk = sqlite3.connect(db)
    _corpus().backup(disk)
    disk.close()
    conn = sqlite3.connect(db, timeout=0.2)
    ledger = tmp_path / "rows.csv"
    reader = sqlite3.connect(db, timeout=0.2)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM entries").fetchone()
    with pytest.raises(sqlite3.OperationalError):
        lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), str(ledger))
    reader.rollback()
    # the record holds the rows the corpus does not: the gate fails "gone"
    # and --apply puts them back
    assert {r["status"] for r in lp.read_csv(str(ledger), lp.ROW_FIELDS)} == {"acted"}
    assert lp.rows_held(conn, str(ledger))["missing"] == [a["slug"] for a in ACTS]
    assert lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)),
                         str(ledger))["added"] == 2


def test_a_withdrawn_slug_held_again_by_a_stored_row_refuses(tmp_path):
    conn, ledger, ids = _applied(tmp_path)
    lp.revert_rows(conn, ledger)
    conn.execute("INSERT INTO entries (slug, volume_id, roll_type_id, monarch_id,"
                 " source, source_url, entry_text, date_confidence) VALUES"
                 " (?, 1, 3, 7, 'ia', 'u', ?, 'inferred')",
                 (ACTS[0]["slug"], ACTS[0]["entry_text"]))
    with pytest.raises(lp.LostPagesError):
        lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)


def test_the_command_will_not_apply_and_revert_at_once(tmp_path, capsys):
    db = tmp_path / "c.db"
    sqlite3.connect(db).close()
    ledger = tmp_path / "rows.csv"
    lp._save_rows([], str(ledger))          # a ledger the revert could read
    assert lp.main([str(db), "--apply", "--revert", "--rows", str(ledger)]) == 2
    assert "not both" in capsys.readouterr().err


def test_a_withdrawn_row_put_back_as_it_was_is_not_this_ledgers(tmp_path):
    """After a revert the ledger says withdrawn; a row holding exactly what
    it added is then another pass's, and an --apply refuses to call it its
    own."""
    conn, ledger, ids = _applied(tmp_path)
    cells = {r["slug"]: r for r in lp.read_csv(ledger, lp.ROW_FIELDS)}
    lp.revert_rows(conn, ledger)
    r = cells[ACTS[0]["slug"]]
    conn.execute(f"INSERT INTO entries ({', '.join(lp.ROW_COLUMNS)}) VALUES"
                 f" ({', '.join('?' * len(lp.ROW_COLUMNS))})",
                 [r[c] or None for c in lp.ROW_COLUMNS])
    with pytest.raises(lp.LostPagesError, match="did not add"):
        lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)


def test_an_added_row_whose_reading_moved_is_not_already_added(tmp_path):
    conn, ledger, ids = _applied(tmp_path)
    conn.execute("UPDATE entries SET entry_text = 'read again' WHERE slug = ?",
                 (ACTS[0]["slug"],))
    with pytest.raises(lp.LostPagesError, match="did not add"):
        lp.apply_rows(conn, lp.rows_to_add(conn, _result(ACTS)), ledger)
