"""`etl.collapsedday --places`: an act takes the place printed beside it.

The page is the collapsed day's own (`test_the_collapsed_day.py`), with a
place printed under each margin date, as CPR prints `July 6.` over
`Westminster.`: read in Tesseract's order, the margin first, every act takes
the foot's `Dec. 20.` and the foot's `Thunderley`; read in printed order,
each takes its own. The day repair is run first, exactly as on the served
corpus, because the place is read only for an act the day ledger holds.
"""
import hashlib
import sqlite3

import pytest

from etl import collapsedday as cd
from etl import refile
from etl.aalt import ocr_tesseract
from etl.aalt.parse_djvu import _parse_pages
from etl.tests.test_the_collapsed_day import URL, tsv


def page(a: str = "Westminster.", b: str = "Windsor.",
         foot: str = "Thunderley.") -> str:
    """1340. / Dec. 22. <a> / 1341. / Jan. 3. <b> / Dec. 20. <foot>, the
    margin read first. A place line sits under its date, as it does on leaf
    296 of CPR 1313-17."""
    margin = [(1, 10, 100, "1340."), (1, 10, 140, "Dec. 22.")]
    if a:
        margin.append((1, 10, 172, a))
    margin += [(1, 10, 440, "1341."), (1, 10, 480, "Jan. 3.")]
    if b:
        margin.append((1, 10, 512, b))
    margin += [(1, 10, 740, "Dec. 20."), (1, 10, 772, foot)]
    return tsv(margin + [
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 472, "Pardon to Robert Aldeby of the king's suit for felony."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])


# Every other entry of the corpus: how the place pipeline linked each
# reading, and where the other acts of each day are. (slug, raw place,
# location id, date).
ELSEWHERE = [
    ("w1", "Westminster", 14, "1339-05-01"),
    ("w2", "Westminster", 14, "1339-05-02"),
    ("d1", "Windsor", 30, "1339-06-01"),
    ("t1", "Thunderley", 166, "1339-07-01"),
    ("s1", "Weatminster", 15, "1339-08-01"),
]
# (id, name, latitude): a location the gazetteer never placed has none
PLACES = [(14, "Westminster", 51.5), (15, "Weatminster", None),
          (30, "Windsor", 51.48), (166, "Thunderley", 51.9),
          (1972, "Castle", None)]


def corpus(tmp_path, text: str, elsewhere=ELSEWHERE,
           foot: tuple = ("Thunderley", 166)) -> str:
    """The parser's reading of `text` in Tesseract's order, as ingest wrote
    it, each act linked to the place it carries; and the corpus around it."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (4, 'edw3');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 4);"
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "INSERT INTO roll_types VALUES (1, 'patent'), (2, 'papal');"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY,"
        " canonical_name TEXT, latitude REAL);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER,"
        " entry_text TEXT, regnal_year INTEGER, monarch_id INTEGER,"
        " volume_id INTEGER, raw_location_text TEXT, location_id INTEGER,"
        " roll_type_id INTEGER, date_confidence TEXT);")
    conn.executemany("INSERT INTO locations VALUES (?, ?, ?)", PLACES)
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol87", "edw3", split=True)
    assert [r["raw_location_text"] for r in as_read] == [foot[0]] * 3
    for i, r in enumerate(as_read, start=1):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, ?, 0, ?, '1340-12-20', 1340,"
            " 12, ?, 14, 4, 1, ?, ?, 1, 'inferred')",
            (i, "abc"[i - 1], URL, r["raw_date_text"], r["entry_text"],
             r["raw_location_text"], foot[1]))
    for i, (slug, raw, lid, iso) in enumerate(elsewhere, start=10):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, 'https://archive.org/details/"
            "other', NULL, NULL, ?, NULL, NULL, 'Another act entirely.', NULL,"
            " 4, 1, ?, ?, 1, 'inferred')", (i, slug, iso, raw, lid))
    conn.commit()
    conn.close()
    return str(db)


def cache_of(tmp_path, text: str) -> str:
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    (cache / "vol87_leaf0.tsv").write_text(text)
    return str(cache)


def digest(db: str) -> str:
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT * FROM entries ORDER BY id").fetchall()
    conn.close()
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def cells_of(cells: list[dict]) -> dict:
    return {(c["slug"], c["column"]): (c["old"], c["new"]) for c in cells}


@pytest.fixture
def days(tmp_path, monkeypatch):
    """The day and place ledgers at paths of the test's own, and no later
    ledger: the served corpus's would otherwise be read against the
    fixture."""
    path = str(tmp_path / "days.csv")
    monkeypatch.setattr(cd, "LEDGER", path)
    monkeypatch.setattr(cd, "PLACE_LEDGER", str(tmp_path / "no_places.csv"))
    monkeypatch.setattr(refile, "LATER_LEDGERS", ())
    return path


def the_day_repaired(db: str, cache: str, days: str) -> None:
    assert cd.main([db, "--cache", cache, "--ledger", days, "--workers", "1",
                    "--apply"]) == 0
    conn = sqlite3.connect(db)
    assert cd.held(conn, days)["written"] == ["a", "b"]
    conn.close()


def proposed(db: str, cache: str) -> tuple:
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, cache, workers=1)
    out = cd.place_proposals(conn, got)
    conn.close()
    return got, out


def test_an_act_takes_the_place_printed_beside_its_own_day(tmp_path, days):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    got, (cells, left, same) = proposed(db, cache)
    assert cd.places_read(got) == 2      # the day ledger's acts, and only them
    assert cells_of(cells) == {
        ("a", "raw_location_text"): ("Thunderley", "Westminster"),
        ("a", "location_id"): ("166", "14"),
        ("b", "raw_location_text"): ("Thunderley", "Windsor"),
        ("b", "location_id"): ("166", "30")}
    assert not any(left.values()) and same == []
    assert {c["proposed_by"] for c in cells} == {cd.PLACE_PROPOSER}


def test_a_spelling_of_the_place_it_carries_is_not_a_move(tmp_path, days):
    """`Weatminster` is linked to a location of its own (345 entries on the
    served corpus) and the fold does not join it, so a fold-aware compare
    alone would move an act from `Westminster` to it: 63 acts would have
    gone to `W estminster` that way (2026-10-05)."""
    text = page(a="Weatminster.", foot="Westminster.")
    db = corpus(tmp_path, text, foot=("Westminster", 14))
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert same == ["a"]
    assert cells_of(cells) == {
        ("b", "raw_location_text"): ("Westminster", "Windsor"),
        ("b", "location_id"): ("14", "30")}


def test_one_place_errs_towards_writing_nothing():
    assert cd.one_place("Westminster", "Weatminster")
    assert cd.one_place("W estminster", "Westminster")
    assert cd.one_place("Windsor", "Winsdor")
    assert cd.one_place("Eltham Manor", "Eltham")
    assert cd.one_place("Tower London", "Tower")
    # two villages, held back together: a repair lost, no reading harmed
    assert cd.one_place("Elham", "Eltham")
    assert not cd.one_place("Thunderley", "Westminster")
    assert not cd.one_place("Windsor Castle", "Castle Acre")
    assert not cd.one_place("Rise", "Kilham")
    assert not cd.one_place(None, "Westminster")


def test_a_reading_the_corpus_links_nowhere_is_refused(tmp_path, days):
    text = page(a="Qwzxbury.")
    db = corpus(tmp_path, text)
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert left[cd.PLACE_UNLINKED] == ["a"]
    assert {c["slug"] for c in cells} == {"b"}


def test_a_reading_linked_two_ways_or_left_unlinked_is_no_link():
    links = {"Westminster": {14: 9}, "Ww": {None: 3},
             "Langley": {40: 2, None: 1}, "Merton": {50: 1, 51: 1},
             "Westminister": {14: 1, 15: 1}}
    folds = {15: 14}
    assert cd.linked_place(links, folds, "Westminster") == 14
    assert cd.linked_place(links, folds, "Ww") is None
    assert cd.linked_place(links, folds, "Langley") is None
    assert cd.linked_place(links, folds, "Merton") is None
    assert cd.linked_place(links, folds, "Nowhere") is None
    # two rows of one place, by its fold: the head
    assert cd.linked_place(links, folds, "Westminister") == 14


def test_the_acts_of_its_day_do_not_outvote_the_page(tmp_path, days):
    """Where the other acts of an act's new day are most often at the place
    it carried, the page still decides. A refusal did that until 2026-10-05,
    and all 24 of its refusals read on their scans carried another act's
    place: an act dated at Sheen on a day the chancery's 17 other acts were
    at Westminster is the minority it refused."""
    db = corpus(tmp_path, page(), ELSEWHERE + [
        ("i1", "Thunderley", 166, "1340-12-22"),
        ("i2", "Thunderley", 166, "1340-12-22"),
        ("i3", "Westminster", 14, "1340-12-22")])
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert cells_of(cells)[("a", "location_id")] == ("166", "14")
    assert {c["slug"] for c in cells} == {"a", "b"}
    assert not any(left.values())


def test_a_page_printing_a_place_no_act_of_its_day_is_at_is_written(
        tmp_path, days):
    """The Sheen shape: on 8 February 1385 the corpus's 17 other acts with a
    place are all at Westminster and the page prints `Sheen`; the review of
    2026-10-05's fourth pass read two more such pages (Mortlake, 0 of 9 that
    day; Sheen, 0 of 14). Here three acts at the place carried and none at
    the one printed: the page still decides."""
    db = corpus(tmp_path, page(), ELSEWHERE + [
        ("i1", "Thunderley", 166, "1340-12-22"),
        ("i2", "Thunderley", 166, "1340-12-22"),
        ("i3", "Thunderley", 166, "1340-12-22")])
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert cells_of(cells)[("a", "location_id")] == ("166", "14")
    assert not any(left.values())


def test_only_the_king_s_acts_confirm_an_unplaced_location(tmp_path, days):
    """A papal letter's day is Avignon's, so it never counts toward the
    acts of a day: here two at Westminster would outnumber the one crown act
    at `Castle` and refuse a place the day confirms."""
    elsewhere = ELSEWHERE + [("k1", "Castle", 1972, "1339-09-01"),
                             ("i1", "Castle", 1972, "1340-12-22"),
                             ("p1", "Westminster", 14, "1340-12-22")]
    text = page(a="Castle.")
    db = corpus(tmp_path, text, elsewhere)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET roll_type_id = 2 WHERE slug = 'p1'")
    conn.execute("INSERT INTO entries (id, slug, source_url, entry_date,"
                 " entry_text, monarch_id, volume_id, raw_location_text,"
                 " location_id, roll_type_id, date_confidence) VALUES (99,"
                 " 'p2', 'x', '1340-12-22', 'A letter.', 4, 1, 'Westminster',"
                 " 14, 2, 'inferred')")
    conn.commit()
    conn.close()
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert cells_of(cells)[("a", "location_id")] == ("166", "1972")
    assert not left[cd.UNPLACED]


def test_a_margin_printing_no_place_keeps_the_one_carried(tmp_path, days):
    text = page(a="")
    db = corpus(tmp_path, text)
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert left[cd.NO_PRINTED_PLACE] == ["a"]
    assert {c["slug"] for c in cells} == {"b"}


def test_an_act_the_day_ledger_does_not_hold_is_not_read(tmp_path, days):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET raw_date_text = 'Dec. 20',"
                 " entry_date = '1340-12-20' WHERE slug = 'a'")
    conn.commit()
    conn.close()
    got, (cells, left, same) = proposed(db, cache)
    assert left[cd.NOT_HELD] == ["a"]
    assert {r["slug"] for r in got["rows"]} == {"b"}    # never read again
    assert {c["slug"] for c in cells} == {"b"}


def test_a_page_now_read_to_another_day_is_refused(tmp_path, days):
    """The day ledger holds the act as written, but its page, read in
    printed order today, gives it another day: the margin its place would
    come from is no longer the one its day came from."""
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    # the same page, its first margin date now read `Dec. 23.`
    cache_of(tmp_path, page().replace("\t22.\n", "\t23.\n", 1))
    _, (cells, left, same) = proposed(db, cache)
    assert left[cd.PLACE_NOT_ONE] == ["a"]
    assert {c["slug"] for c in cells} == {"b"}


def test_the_ceiling_writes_nothing(tmp_path, days, monkeypatch):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    monkeypatch.setattr(cd, "MAX_PLACES", 1)
    with pytest.raises(cd.TooManyPlaces):
        proposed(db, cache)


def test_apply_again_and_revert_through_the_place_ledger(tmp_path, days):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    before = digest(db)
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    conn = sqlite3.connect(db)
    assert conn.execute(
        "SELECT slug, raw_date_text, raw_location_text, location_id"
        " FROM entries WHERE slug IN ('a', 'b', 'c') ORDER BY id"
        ).fetchall() == [("a", "Dec. 22", "Westminster", 14),
                         ("b", "Jan. 3", "Windsor", 30),
                         ("c", "Dec. 20", "Thunderley", 166)]
    assert cd.places_held(conn, places)["written"] == ["a", "b"]
    conn.close()
    after = digest(db)
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    assert digest(db) == after
    # and a written act is not reported as a refusal: in Tesseract's order
    # it reads as the place it carried, which is the repair, not drift
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, cache, workers=1, places=places)
    cells, left, same = cd.place_proposals(conn, got)
    conn.close()
    assert got["placed"] == {"a", "b"}
    assert cells == [] and not any(left.values())
    rows = refile.read_day_ledger(places)
    assert len(rows) == 4 and {r["status"] for r in rows} == {"acted"}
    # one pass's ledger is not another's to undo, either way round
    with pytest.raises(RuntimeError):
        cd.revert(sqlite3.connect(db), places)
    with pytest.raises(RuntimeError):
        cd.revert_places(sqlite3.connect(db), days)
    assert cd.main([db, "--places", "--ledger", places, "--revert"]) == 0
    assert digest(db) == before
    # the day stays repaired: only the place went back
    conn = sqlite3.connect(db)
    assert cd.held(conn, days)["written"] == ["a", "b"]
    conn.close()


def test_a_page_this_machine_cannot_read_withdraws_nothing(tmp_path, days):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--write-ledger"]) == 0
    saved = open(places).read()
    empty = tmp_path / "empty"
    empty.mkdir()
    before = digest(db)
    assert cd.main([db, "--places", "--cache", str(empty), "--ledger",
                    places, "--workers", "1", "--apply"]) == 2
    assert digest(db) == before and open(places).read() == saved
    # a cache holding another leaf of the volume reads none of these acts
    other = tmp_path / "other"
    other.mkdir()
    (other / "vol87_leaf5.tsv").write_text(page())
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, str(other), workers=1)
    assert got["unread"] == {"a", "b"} and got["rows"] == []
    conn.close()


# --------------------------------------------------------------- the gate

def _gate(db, cache, places, monkeypatch):
    from etl import verify
    monkeypatch.setattr(cd, "PLACE_LEDGER", places)
    monkeypatch.setattr(cd, "CACHE", cache)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row          # as etl.verify opens it
    ck = verify.Checks()
    verify.check_no_act_carries_another_acts_place_its_page_settles(conn, ck)
    assert len(ck.results) == 1
    return ck.results[0][0], ck.results[0][2]


def test_the_gate_calls_the_survey_and_asks_the_ledger(tmp_path, days,
                                                      monkeypatch):
    from etl import verify
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    nowhere = str(tmp_path / "nowhere")
    status, detail = _gate(db, cache, places, monkeypatch)
    assert status == verify.FAIL and detail.startswith("2 of the 2 acts")
    # no page here and no ledger: nothing was read, which is not a pass
    status, detail = _gate(db, nowhere, places, monkeypatch)
    assert status == verify.WARN and "no act was read" in detail
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    status, detail = _gate(db, cache, places, monkeypatch)
    assert status == verify.PASS and "all 2 entries" in detail
    status, detail = _gate(db, nowhere, places, monkeypatch)
    assert status == verify.PASS and "no page is cached here" in detail
    # undone: the ledger fails it on any machine, cache or none
    assert cd.main([db, "--places", "--ledger", places, "--revert"]) == 0
    for where in (cache, nowhere):
        status, detail = _gate(db, where, places, monkeypatch)
        assert status == verify.FAIL and detail.startswith(
            "2 of the 2 entries")


# ------------------------------------------- the review of 2026-10-05

def test_a_location_no_gazetteer_placed_needs_its_day_to_agree(tmp_path,
                                                                days):
    """The pipeline made locations of a lost line's last word: leaf 51 of
    CPR 1385-89 prints `Sept. 24. Windsor Castle.`, the TSV holds `Castle.`,
    and `Castle` is a location of 13 entries no gazetteer placed. Such a
    place is written only where the other acts of its day are there too."""
    elsewhere = ELSEWHERE + [("k1", "Castle", 1972, "1339-09-01")]
    text = page(a="Castle.")
    db = corpus(tmp_path, text, elsewhere)
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert left[cd.UNPLACED] == ["a"]
    assert {c["slug"] for c in cells} == {"b"}
    # the acts of its day at that place: then the page and the day agree
    other = tmp_path / "other"
    other.mkdir()
    db2 = corpus(other, text, elsewhere + [("k2", "Castle", 1972,
                                            "1340-12-22")])
    cache2 = cache_of(other, text)
    the_day_repaired(db2, cache2, days)
    _, (cells, left, same) = proposed(db2, cache2)
    assert ("a", "location_id") in cells_of(cells)
    assert not left[cd.UNPLACED]


@pytest.mark.parametrize("first", ["Castle", "Thunderley"])
def test_a_tie_on_the_day_confirms_an_unplaced_location(tmp_path, days,
                                                        first):
    """`Castle` as busy that day as the place carried: the day confirms it,
    whichever of the two the corpus holds first."""
    tied = [("i1", "Castle", 1972, "1340-12-22"),
            ("i2", "Thunderley", 166, "1340-12-22")]
    if first == "Thunderley":
        tied.reverse()
    elsewhere = ELSEWHERE + [("k1", "Castle", 1972, "1339-09-01")] + tied
    text = page(a="Castle.")
    db = corpus(tmp_path, text, elsewhere)
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert cells_of(cells)[("a", "location_id")] == ("166", "1972")
    assert not left[cd.UNPLACED]
    # one more act at the place carried, and the day no longer confirms it
    other = tmp_path / "other"
    other.mkdir()
    db2 = corpus(other, text, elsewhere + [("i3", "Thunderley", 166,
                                            "1340-12-22")])
    cache2 = cache_of(other, text)
    the_day_repaired(db2, cache2, days)
    _, (cells, left, same) = proposed(db2, cache2)
    assert left[cd.UNPLACED] == ["a"]
    assert {c["slug"] for c in cells} == {"b"}


def test_a_third_place_busier_than_both_does_not_confirm(tmp_path, days):
    """The confirmer asks whether the day is most often at the unplaced
    location, not whether it beats the place carried: `Castle` ties
    Thunderley and Westminster has two acts that day, so it is refused (the
    review of 2026-10-05's fourth pass: comparing with the carried place only
    would write 244 more acts to unplaced locations on the served corpus)."""
    text = page(a="Castle.")
    db = corpus(tmp_path, text, ELSEWHERE + [
        ("k1", "Castle", 1972, "1339-09-01"),
        ("i1", "Castle", 1972, "1340-12-22"),
        ("i2", "Thunderley", 166, "1340-12-22"),
        ("i3", "Westminster", 14, "1340-12-22"),
        ("i4", "Westminster", 14, "1340-12-22")])
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert left[cd.UNPLACED] == ["a"]
    assert {c["slug"] for c in cells} == {"b"}


def test_the_place_carried_must_be_the_parser_s(tmp_path, days):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET raw_location_text = 'Windsor',"
                 " location_id = 30 WHERE slug = 'a'")
    conn.commit()
    conn.close()
    _, (cells, left, same) = proposed(db, cache)
    assert left[cd.PLACE_NOT_AS_STORED] == ["a"]


def test_a_place_folded_into_the_printed_one_is_one_place(tmp_path, days):
    db = corpus(tmp_path, page())
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE location_identity (location_id INTEGER PRIMARY KEY,"
        " folded_into INTEGER, verdict TEXT, basis TEXT, decided_by TEXT);"
        "INSERT INTO location_identity VALUES (166, 14, 'same', 'x', 'y');")
    conn.close()
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert "a" in same
    assert ("a", "location_id") not in cells_of(cells)


def test_the_day_is_put_back_only_after_the_place(tmp_path, days,
                                                  monkeypatch):
    """The review found a day `--revert` left the place behind, pairing
    `Dec. 20` with `Westminster`, which the page never prints."""
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    monkeypatch.setattr(cd, "PLACE_LEDGER", places)
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    written = digest(db)
    assert cd.main([db, "--ledger", days, "--revert"]) == 1
    assert digest(db) == written
    assert cd.main([db, "--places", "--ledger", places, "--revert"]) == 0
    assert cd.main([db, "--ledger", days, "--revert"]) == 0


def test_a_partial_cache_keeps_every_proposed_row(tmp_path, days):
    """An act's words may run onto the next leaf; without it the parser
    reads a shorter act, so the act is unread and its row is kept."""
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--write-ledger"]) == 0
    saved = open(places).read()
    gap = tmp_path / "gap"
    gap.mkdir()
    (gap / "vol87_leaf0.tsv").write_text(page())
    (gap / "vol87_leaf2.tsv").write_text(page())
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, str(gap), workers=1)
    conn.close()
    assert got["unread"] == {"a", "b"}
    assert cd.main([db, "--places", "--cache", str(gap), "--ledger", places,
                    "--workers", "1", "--apply"]) == 2
    assert open(places).read() == saved


def test_the_gate_fails_a_place_whose_day_was_put_back(tmp_path, days,
                                                      monkeypatch):
    from etl import verify
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET raw_date_text = 'Dec. 20',"
                 " entry_date = '1340-12-20' WHERE slug = 'a'")
    conn.commit()
    conn.close()
    status, detail = _gate(db, cache, places, monkeypatch)
    assert status == verify.FAIL and "no longer carry that day" in detail
    # a later pass moving the link is named, not failed: no remedy clears it
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET raw_date_text = 'Dec. 22',"
                 " entry_date = '1340-12-22', location_id = 15"
                 " WHERE slug = 'a'")
    conn.commit()
    conn.close()
    status, detail = _gate(db, cache, places, monkeypatch)
    assert status == verify.WARN and detail.startswith("1 of the 2 entries")


def test_an_unread_act_s_proposed_row_is_kept_and_a_read_one_withdrawn(
        tmp_path, days):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--write-ledger"]) == 0
    conn = sqlite3.connect(db)
    # nothing proposed this run, and both acts out of reach: kept
    assert cd.apply_places(conn, [], {"a", "b"}, places) == 0
    assert {r["status"] for r in refile.read_day_ledger(places)} == {
        "proposed"}
    # read, and no longer proposed: withdrawn, under the pass's own note
    assert cd.apply_places(conn, [], set(), places) == 0
    rows = refile.read_day_ledger(places)
    assert {r["status"] for r in rows} == {"withdrawn"}
    assert {r["note"] for r in rows} == {cd.PLACE_WITHDRAWN}
    conn.close()


# ------------------------- three guards the review mutated and nothing pinned

def test_the_day_ledger_s_own_acts_are_no_evidence_of_a_link(tmp_path, days):
    """The links are how the place pipeline read a printed place ELSEWHERE.
    The day ledger's acts are what this pass repairs, so the link one of them
    carries is no evidence of where a reading belongs: here `b` carries
    `Westminster` linked to the row of a misspelling, and counted it would
    make `Westminster` two places and refuse `a`."""
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET raw_location_text = 'Westminster',"
                 " location_id = 15 WHERE slug = 'b'")
    conn.commit()
    conn.close()
    _, (cells, left, same) = proposed(db, cache)
    assert cells_of(cells) == {
        ("a", "raw_location_text"): ("Thunderley", "Westminster"),
        ("a", "location_id"): ("166", "14")}
    assert left[cd.PLACE_UNLINKED] == []
    assert left[cd.PLACE_NOT_AS_STORED] == ["b"]


def test_two_locations_of_one_name_are_one_place(tmp_path, days):
    """The readings can differ where the rows they are linked to do not:
    the act carries `Westm`, linked to `Westminster`, and its page prints
    `Weatminster`, which the corpus links to a row of that spelling. Neither
    reading is the other, so only the names of the two rows say this is one
    place. Without them the act is judged as a move to the misspelling's
    row, refused here only because that row has no coordinates."""
    text = page(a="Weatminster.", foot="Westm.")
    db = corpus(tmp_path, text, foot=("Westm", 14))
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    assert not cd.one_place("Westm", "Weatminster")
    _, (cells, left, same) = proposed(db, cache)
    assert same == ["a"]
    assert cells_of(cells) == {
        ("b", "raw_location_text"): ("Westm", "Windsor"),
        ("b", "location_id"): ("14", "30")}
    assert not any(left.values())


def test_the_itinerary_counts_the_acts_the_site_counts(tmp_path, days):
    """A second reading of a writ is marked and collapsed at view time
    (decision 1), so it is not a second act on its day. Here Thunderley on 22
    December has one act and a second reading of it: counted twice, it
    outnumbers the one act at `Castle` and refuses a place the day
    confirms."""
    text = page(a="Castle.")
    db = corpus(tmp_path, text, ELSEWHERE + [
        ("k1", "Castle", 1972, "1339-09-01"),
        ("i1", "Castle", 1972, "1340-12-22"),
        ("i2", "Thunderley", 166, "1340-12-22"),
        ("i3", "Thunderley", 166, "1340-12-22")])
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE entry_identity (entry_id INTEGER PRIMARY KEY,"
        " is_primary INTEGER);"
        "INSERT INTO entry_identity SELECT id, slug <> 'i3' FROM entries;")
    conn.close()
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    _, (cells, left, same) = proposed(db, cache)
    assert not left[cd.UNPLACED]
    assert {c["slug"] for c in cells} == {"a", "b"}


# ------------------------------ the day --revert asks the rehearsal's ledger

def test_a_rehearsal_s_place_ledger_stops_the_day_revert(tmp_path, days,
                                                         monkeypatch,
                                                         capsys):
    """A rehearsal gives the place pass a ledger of its own, and the day
    `--revert` asked only the default (the review of 2026-10-05): exit 0,
    the day back alone, `Dec. 20` beside `Westminster`, which the page never
    prints. Named with `--place-ledger`, the rehearsal's ledger refuses it;
    naming one never stops the default being asked; and the revert names
    every ledger it asked, so one it was not told about is visibly absent."""
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    written = digest(db)
    capsys.readouterr()
    assert cd.main([db, "--ledger", days, "--revert",
                    "--place-ledger", places]) == 1
    assert digest(db) == written
    err = capsys.readouterr().err
    assert f"the place {places} gave" in err
    assert f"--places --ledger {places} --revert" in err
    assert err.rstrip().endswith("Nothing written.")
    # the rehearsal's ledger as the default, another named: still refused
    empty = str(tmp_path / "empty_places.csv")
    refile.save_day_ledger([], empty)
    monkeypatch.setattr(cd, "PLACE_LEDGER", places)
    assert cd.main([db, "--ledger", days, "--revert",
                    "--place-ledger", empty]) == 1
    assert digest(db) == written
    monkeypatch.setattr(cd, "PLACE_LEDGER", str(tmp_path / "no_places.csv"))
    # the place first, then the day, and the revert says what it asked
    assert cd.main([db, "--places", "--ledger", places, "--revert"]) == 0
    capsys.readouterr()
    assert cd.main([db, "--ledger", days, "--revert",
                    "--place-ledger", places]) == 0
    out = capsys.readouterr().out
    assert f"asked {places}: 0 acts carry a place it gave" in out
    assert f"asked {tmp_path / 'no_places.csv'}: no ledger there" in out
    conn = sqlite3.connect(db)
    assert cd.held(conn, days)["written"] == []
    conn.close()


def test_a_place_ledger_the_revert_cannot_ask_writes_nothing(tmp_path, days):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    written = digest(db)
    # not there, and not a place ledger: no answer, so no revert
    assert cd.main([db, "--ledger", days, "--revert", "--place-ledger",
                    str(tmp_path / "nowhere.csv")]) == 2
    assert cd.main([db, "--ledger", days, "--revert", "--place-ledger",
                    days]) == 2
    # and it means nothing to a mode that is not a day revert
    assert cd.main([db, "--places", "--ledger", days, "--revert",
                    "--place-ledger", days]) == 2
    assert cd.main([db, "--cache", cache, "--ledger", days, "--apply",
                    "--place-ledger", days]) == 2
    assert digest(db) == written


# --------------------------------- the review of 2026-10-05, third pass

def test_an_act_whose_link_a_later_pass_moved_still_refuses(tmp_path, days):
    """An `etl.geofill` merge moves the link and leaves the reading, so the
    act is drifted, not written, and counting whole acts let the day go back
    beside `Westminster`. Any cell still as this pass wrote it refuses;
    `--places --revert` puts the reading back, names the moved link, and
    clears it."""
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET location_id = location_id + 1"
                 " WHERE slug IN ('a', 'b')")
    conn.commit()
    assert cd.places_held(conn, places)["written"] == []
    conn.close()
    moved = digest(db)
    assert cd.main([db, "--ledger", days, "--revert",
                    "--place-ledger", places]) == 1
    assert digest(db) == moved
    assert cd.main([db, "--places", "--ledger", places, "--revert"]) == 0
    assert cd.main([db, "--ledger", days, "--revert",
                    "--place-ledger", places]) == 0


def test_a_reading_one_glyph_from_the_carried_one_is_not_a_move(tmp_path,
                                                              days):
    """The other half of the same-place test: the act carries `Tangley`,
    its page prints `Langley`, linked to `Kings Langley`, and the rows'
    names are not one place. The readings are one wrong glyph apart, so
    nothing is written (on the served corpus this half alone decides 4 of
    the 871 kept as spellings, `Tangley` for `Langley` among them)."""
    text = page(a="Langley.", foot="Tangley.")
    db = corpus(tmp_path, text, ELSEWHERE + [("l1", "Langley", 51,
                                              "1339-09-01")],
                foot=("Tangley", 50))
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO locations VALUES (50, 'Tangley', 51.2),"
                 " (51, 'Kings Langley', 51.7)")
    conn.commit()
    conn.close()
    cache = cache_of(tmp_path, text)
    the_day_repaired(db, cache, days)
    assert not cd.one_place("Tangley", "Kings Langley")
    _, (cells, left, same) = proposed(db, cache)
    assert same == ["a"]
    assert {c["slug"] for c in cells} == {"b"}


def test_an_act_the_day_ledger_names_and_no_longer_holds_is_no_evidence(
        tmp_path, days):
    """Every act the day ledger names is left out of the links, held or
    not: one whose day was put back carries another act's day and place
    again, which is no better evidence of where a reading belongs."""
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET raw_date_text = 'Dec. 20', entry_date"
                 " = '1340-12-20', raw_location_text = 'Westminster',"
                 " location_id = 15 WHERE slug = 'b'")
    conn.commit()
    conn.close()
    _, (cells, left, same) = proposed(db, cache)
    assert left[cd.NOT_HELD] == ["b"]
    assert cells_of(cells) == {
        ("a", "raw_location_text"): ("Thunderley", "Westminster"),
        ("a", "location_id"): ("166", "14")}


def test_a_place_ledger_is_asked_once_and_never_by_a_wrong_spelling(
        tmp_path, days, capsys):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    written = digest(db)
    # the absent default named under another spelling is still not there
    assert cd.main([db, "--ledger", days, "--revert", "--place-ledger",
                    f"{tmp_path}/./no_places.csv"]) == 2
    # one ledger named twice, once through a link: asked once
    link = tmp_path / "link.csv"
    link.symlink_to(places)
    capsys.readouterr()
    assert cd.main([db, "--ledger", days, "--revert", "--place-ledger",
                    places, "--place-ledger", str(link)]) == 1
    assert capsys.readouterr().err.count("REFUSED") == 1
    # a file that is not a cell ledger, and a directory: no answer
    bad = tmp_path / "bad.csv"
    bad.write_text("table,row_id,slug,column,old,new,why,status,proposed_by,"
                   "decided_by,note\nentries,x,a,location_id,1,2,w,acted,"
                   f"{cd.PLACE_PROPOSER},,\n")
    assert cd.main([db, "--ledger", days, "--revert", "--place-ledger",
                    str(bad)]) == 2
    assert cd.main([db, "--ledger", days, "--revert", "--place-ledger",
                    str(tmp_path)]) == 2
    assert digest(db) == written


# ---------------------------------------------------------------------------
# The place read with the editors' note (2026-10-27). The day pass reads an
# act with the note row after it (`notes_after`, `aligned`), and 251 acts
# took their day so on 2026-10-26; keyed on the act's own words, the place
# pass found none of them in either reading and refused all 251 as "not
# one act" before any place was compared.

NOTE = "Vacated by surrender."
GRANT = ("Grant to William de Kelleseye of the custody of the hospital of"
         " Saint Leonard, York.")


def noted_page(note: str = NOTE) -> str:
    """`page()` with the editors' note printed under its first act, as
    *Vacated by surrender.* sits under the Roderham presentation on leaf 177
    of CPR 1330-34."""
    return tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, 172, "Westminster."),
        (1, 10, 440, "1341."), (1, 10, 480, "Jan. 3."),
        (1, 10, 512, "Windsor."),
        (1, 10, 740, "Dec. 20."), (1, 10, 772, "Thunderley."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 212, note),
        (2, 500, 472, "Pardon to Robert Aldeby of the king's suit for felony."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])


def noted_corpus(tmp_path, text: str, note: str = NOTE,
                 orders=(1, 2, 3, 4), order_column: bool = True) -> str:
    """The parser's reading of `text` in Tesseract's order with the note cut
    off the first act into a row of its own, as `split_acts` cut it before
    `_NOT_A_BOUNDARY` (2026-08-08): a (the act), n (the note), b, c, each
    with its `entry_order` and the foot's place; and the corpus around
    them, as `corpus()` builds it."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (4, 'edw3');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 4);"
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "INSERT INTO roll_types VALUES (1, 'patent'), (2, 'papal');"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY,"
        " canonical_name TEXT, latitude REAL);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER,"
        " entry_text TEXT, regnal_year INTEGER, monarch_id INTEGER,"
        " volume_id INTEGER, raw_location_text TEXT, location_id INTEGER,"
        " roll_type_id INTEGER, date_confidence TEXT"
        + (", entry_order INTEGER);" if order_column else ");"))
    conn.executemany("INSERT INTO locations VALUES (?, ?, ?)", PLACES)
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol87", "edw3", split=True)
    assert as_read[0]["entry_text"] == f"{GRANT} {note}"
    assert [r["raw_location_text"] for r in as_read] == ["Thunderley"] * 3
    words = [GRANT, note] + [r["entry_text"] for r in as_read[1:]]
    for i, (slug, w, order) in enumerate(zip("anbc", words, orders),
                                         start=1):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, ?, 0, 'Dec. 20', '1340-12-20',"
            " 1340, 12, ?, 14, 4, 1, 'Thunderley', 166, 1, 'inferred'"
            + (", ?)" if order_column else ")"),
            (i, slug, URL, w, *((order,) if order_column else ())))
    for i, (slug, raw, lid, iso) in enumerate(ELSEWHERE, start=10):
        conn.execute(
            "INSERT INTO entries (id, slug, source_url, leaf, entry_date,"
            " entry_text, monarch_id, volume_id, raw_location_text,"
            " location_id, roll_type_id, date_confidence) VALUES (?, ?,"
            " 'https://archive.org/details/other', NULL, ?, 'Another act"
            " entirely.', 4, 1, ?, ?, 1, 'inferred')",
            (i, slug, iso, raw, lid))
    conn.commit()
    conn.close()
    return str(db)


def test_an_act_read_with_its_note_takes_the_place_printed_beside_it(
        tmp_path, days):
    db = noted_corpus(tmp_path, noted_page())
    cache = cache_of(tmp_path, noted_page())
    the_day_repaired(db, cache, days)        # `a` took its day with its note
    got, (cells, left, same) = proposed(db, cache)
    assert cells_of(cells) == {
        ("a", "raw_location_text"): ("Thunderley", "Westminster"),
        ("a", "location_id"): ("166", "14"),
        ("b", "raw_location_text"): ("Thunderley", "Windsor"),
        ("b", "location_id"): ("166", "30")}
    assert not any(left.values()) and same == []
    assert {n["slug"]: n["noted"] for n in got["rows"]} == {"a": 1, "b": 0}
    # read with its note is not read with an address (the review of
    # 2026-10-29's second pass: `addressed` compared with the row's own
    # words counted every noted act as addressed, and nothing said so)
    assert {n["slug"]: n["addressed"] for n in got["rows"]} == {"a": 0, "b": 0}
    assert got["notes"]
    # the note row is not the day ledger's, so it is never read for a place
    assert "n" not in {n["slug"] for n in got["rows"]}


def test_without_the_notes_the_place_survey_is_what_it_was(tmp_path, days):
    db = noted_corpus(tmp_path, noted_page())
    cache = cache_of(tmp_path, noted_page())
    the_day_repaired(db, cache, days)
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, cache, workers=1, notes=False)
    cells, left, same = cd.place_proposals(conn, got)
    conn.close()
    # keyed on its own words the act is in neither reading of its page
    assert left[cd.PLACE_NOT_ONE] == ["a"]
    assert {c["slug"] for c in cells} == {"b"}
    assert not got["notes"] and not any(n["noted"] for n in got["rows"])


def test_the_act_is_read_under_the_margin_its_day_replaced(tmp_path):
    """The parser in Tesseract's order still reads the act, with its note,
    under the margin text it carried before its day was written
    (`old_raw`), never the one the day pass wrote."""
    cache = cache_of(tmp_path, noted_page())
    act = {"slug": "a", "leaf": 0, "entry_text": GRANT, "note": NOTE,
           "raw_date_text": "Dec. 22", "old_raw": "Dec. 20",
           "raw_location_text": "Thunderley", "reign": "edw3",
           "vol_reign": "edw3"}
    got = cd.place_volume(("vol87", cache, [0], [act]))["rows"]
    assert [(n["noted"], n["as_read"], n["as_read_place"], n["in_position"],
             n["position_date"], n["position_place"]) for n in got] == [
        (1, 1, "Thunderley", 1, "Dec. 22", "Westminster")]
    # under the margin text the day pass wrote, the parser in Tesseract's
    # order reads no such act, with its note or without
    got = cd.place_volume(("vol87", cache, [0],
                           [{**act, "old_raw": "Dec. 22"}]))["rows"]
    assert [(n["noted"], n["as_read"], n["in_position"]) for n in got] == [
        (0, 0, 0)]
    # and without its note the act is in neither reading of its page
    got = cd.place_volume(("vol87", cache, [0],
                           [{**act, "note": None}]))["rows"]
    assert [(n["noted"], n["as_read"], n["in_position"]) for n in got] == [
        (0, 0, 0)]


def test_an_act_read_as_stored_is_read_alone_even_beside_a_note(tmp_path):
    """A row the parser reads as stored keeps its own words, note or none:
    the note is asked for only where its own are in neither reading."""
    cache = cache_of(tmp_path, noted_page())
    pardon = "Pardon to Robert Aldeby of the king's suit for felony."
    act = {"slug": "b", "leaf": 0, "entry_text": pardon, "note": NOTE,
           "raw_date_text": "Jan. 3", "old_raw": "Dec. 20",
           "raw_location_text": "Thunderley", "reign": "edw3",
           "vol_reign": "edw3"}
    got = cd.place_volume(("vol87", cache, [0], [act]))["rows"]
    assert [(n["noted"], n["as_read"], n["in_position"], n["position_date"],
             n["position_place"]) for n in got] == [
        (0, 1, 1, "Jan. 3", "Windsor")]


def test_the_note_is_the_next_row_on_the_act_s_own_leaf_and_item(tmp_path):
    """`notes_beside` finds the note as the day pass's survey finds it:
    the next row in `entry_order` on the act's leaf, filed under the act's
    own Archive item."""
    db = noted_corpus(tmp_path, noted_page())
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT slug, leaf FROM entries WHERE slug IN ('a', 'b')")]
    assert cd.notes_beside(conn, {"vol87": rows}) == {"a": NOTE}
    # the same leaf of another item holds no note of this act's
    assert cd.notes_beside(conn, {"vol88": rows}) == {}
    # nor does the act's leaf hold one once the note row is filed elsewhere
    conn.execute("UPDATE entries SET leaf = 1 WHERE slug = 'n'")
    assert cd.notes_beside(conn, {"vol87": rows}) == {}
    conn.execute("UPDATE entries SET leaf = 0, entry_order = 5"
                 " WHERE slug = 'n'")
    assert cd.notes_beside(conn, {"vol87": rows}) == {}   # it follows `c`
    conn.close()


def test_another_item_s_rows_on_the_same_leaf_are_not_the_act_s(tmp_path):
    """A leaf number is an item's: another item's row filed on leaf 0
    between the act and its note neither takes the note nor hides it (the
    independent review of 2026-10-27: grouping every item's rows into one
    left all 42 tests green and moved the note in 1,495 of 3,000 random
    corpora)."""
    db = noted_corpus(tmp_path, noted_page(), orders=(1, 3, 4, 5))
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO entries (id, slug, source_url, leaf,"
                 " entry_text, entry_order) VALUES (50, 'x',"
                 " 'https://archive.org/details/vol88', 0,"
                 " 'Another act entirely.', 2)")
    conn.row_factory = sqlite3.Row
    acts = [dict(r) for r in conn.execute(
        "SELECT slug, leaf FROM entries WHERE slug IN ('a', 'b')")]
    other = [dict(r) for r in conn.execute(
        "SELECT slug, leaf FROM entries WHERE slug = 'x'")]
    assert cd.notes_beside(conn, {"vol87": acts}) == {"a": NOTE}
    assert cd.notes_beside(conn, {"vol88": other}) == {}
    assert cd.notes_beside(conn, {"vol87": acts, "vol88": other}) == {
        "a": NOTE}
    conn.close()


def test_a_corpus_with_no_entry_order_holds_no_note_to_read(tmp_path, days):
    db = noted_corpus(tmp_path, noted_page(), order_column=False)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT slug, leaf FROM entries WHERE slug = 'a'")]
    assert cd.notes_beside(conn, {"vol87": rows}) == {}
    conn.close()


def test_the_gate_asks_the_survey_read_with_the_notes(tmp_path, days,
                                                     monkeypatch):
    from etl import verify
    db = noted_corpus(tmp_path, noted_page())
    cache = cache_of(tmp_path, noted_page())
    the_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    status, detail = _gate(db, cache, places, monkeypatch)
    # both acts, the one read with its note among them
    assert status == verify.FAIL and detail.startswith("2 of the 2 acts")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    status, detail = _gate(db, cache, places, monkeypatch)
    assert status == verify.PASS and "all 2 entries" in detail
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT raw_location_text, location_id FROM entries"
                        " WHERE slug = 'a'").fetchone() == ("Westminster", 14)
    # the note row keeps its own place
    assert conn.execute("SELECT raw_location_text, location_id FROM entries"
                        " WHERE slug = 'n'").fetchone() == ("Thunderley", 166)
    conn.close()


def test_the_report_counts_the_acts_read_with_their_note(tmp_path, days,
                                                        capsys):
    db = noted_corpus(tmp_path, noted_page())
    cache = cache_of(tmp_path, noted_page())
    the_day_repaired(db, cache, days)
    capsys.readouterr()
    assert cd.main([db, "--places", "--cache", cache, "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert ("        1  of them read with the editors' note row after them,"
            " as the day pass read them (1 act read so)") in out


def test_the_report_counts_only_proposals_read_with_their_note(capsys):
    """The count is of the proposals read with their note, beside how many
    acts were read so: an act read with its note that keeps its place is
    not among them."""
    got = {"rows": [{"slug": "a", "noted": 1}, {"slug": "k", "noted": 1},
                    {"slug": "b", "noted": 0}],
           "placed": set(), "notes": True}
    cells = [{"slug": s, "column": col} for s in ("a", "b")
             for col in ("raw_location_text", "location_id")]
    cd.report_places(got, cells, {}, [])
    out = capsys.readouterr().out
    assert ("        1  of them read with the editors' note row after them,"
            " as the day pass read them (2 acts read so)") in out
    lines = out.splitlines()
    # right under the proposals' columns, never under another group
    i = next(k for k, line in enumerate(lines) if "editors' note" in line)
    assert lines[i - 1].strip() == "2  raw_location_text"
    cd.report_places({**got, "notes": False}, cells, {}, [])
    assert "editors' note" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The place read with the address (2026-10-29, second pass). A Close Roll
# writ prints its address first, on the line beside its date and place
# (`Aug. 15. Udimore.` To Reginald de Grey, justice of Chester. Order to
# pay ...), and the parser in Tesseract's order cut the address onto the act
# above it, so the corpus's row begins at `Order`. The day pass reads such a
# writ with the address the row before ends with (`addresses_before`,
# `in_position`), and 530 writs took their day so on 2026-10-29; keyed on
# the row's own words, the place pass found none of them in position and
# refused all 530 as "not one act" before any place was compared.

ADDRESS = "To Reginald de Grey, justice of Chester."
WRIT = "Order to pay Robert Aldeby his wages for his service."


def addressed_page() -> str:
    """`page()` with its second act a Close Roll writ, the address printed
    first on the line beside `Jan. 3.`, and `Windsor.` under the date."""
    return tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, 172, "Westminster."),
        (1, 10, 440, "1341."), (1, 10, 480, "Jan. 3."),
        (1, 10, 512, "Windsor."),
        (1, 10, 740, "Dec. 20."), (1, 10, 772, "Thunderley."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 472, f"{ADDRESS} Order"),
        (2, 500, 512, "to pay Robert Aldeby his wages for his service."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])


def addressed_corpus(tmp_path, text: str, order_column: bool = True,
                     before: str | None = None) -> str:
    """The parser's reading of `text` in Tesseract's order, as ingest wrote
    it, each row with its `entry_order` and the foot's place: a (the grant,
    and after it the writ's address), b (the writ from `Order`), c; and the
    corpus around them, as `corpus()` builds it."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (4, 'edw3');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 4);"
        "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
        "INSERT INTO roll_types VALUES (1, 'patent'), (2, 'papal');"
        "CREATE TABLE locations (id INTEGER PRIMARY KEY,"
        " canonical_name TEXT, latitude REAL);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER,"
        " entry_text TEXT, regnal_year INTEGER, monarch_id INTEGER,"
        " volume_id INTEGER, raw_location_text TEXT, location_id INTEGER,"
        " roll_type_id INTEGER, date_confidence TEXT"
        + (", entry_order INTEGER);" if order_column else ");"))
    conn.executemany("INSERT INTO locations VALUES (?, ?, ?)", PLACES)
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol87", "edw3", split=True)
    assert [r["entry_text"] for r in as_read][:2] == [
        before or f"{GRANT} {ADDRESS}", WRIT]
    assert [r["raw_location_text"] for r in as_read] == ["Thunderley"] * 3
    for i, r in enumerate(as_read, start=1):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, ?, 0, ?, '1340-12-20', 1340,"
            " 12, ?, 14, 4, 1, ?, 166, 1, 'inferred'"
            + (", ?)" if order_column else ")"),
            (i, "abc"[i - 1], URL, r["raw_date_text"], r["entry_text"],
             r["raw_location_text"], *((i,) if order_column else ())))
    for i, (slug, raw, lid, iso) in enumerate(ELSEWHERE, start=10):
        conn.execute(
            "INSERT INTO entries (id, slug, source_url, leaf, entry_date,"
            " entry_text, monarch_id, volume_id, raw_location_text,"
            " location_id, roll_type_id, date_confidence) VALUES (?, ?,"
            " 'https://archive.org/details/other', NULL, ?, 'Another act"
            " entirely.', 4, 1, ?, ?, 1, 'inferred')",
            (i, slug, iso, raw, lid))
    conn.commit()
    conn.close()
    return str(db)


def the_writ_s_day_repaired(db: str, cache: str, days: str) -> None:
    """The day pass, reading the writ with its address by default, gives
    `b` the day printed beside it; `a`, two acts' words, is refused."""
    assert cd.main([db, "--cache", cache, "--ledger", days, "--workers", "1",
                    "--apply"]) == 0
    conn = sqlite3.connect(db)
    assert cd.held(conn, days)["written"] == ["b"]
    conn.close()


def test_a_writ_read_with_its_address_takes_the_place_printed_beside_it(
        tmp_path, days):
    db = addressed_corpus(tmp_path, addressed_page())
    cache = cache_of(tmp_path, addressed_page())
    the_writ_s_day_repaired(db, cache, days)
    got, (cells, left, same) = proposed(db, cache)
    assert cells_of(cells) == {
        ("b", "raw_location_text"): ("Thunderley", "Windsor"),
        ("b", "location_id"): ("166", "30")}
    assert not any(left.values()) and same == []
    assert {n["slug"]: n["addressed"] for n in got["rows"]} == {"b": 1}
    assert got["addresses"] is True
    # the row before holds the grant and the writ's address, and is not the
    # day ledger's, so it is never read for a place and keeps its own
    assert "a" not in {n["slug"] for n in got["rows"]}


def test_without_the_addresses_the_place_survey_is_what_it_was(tmp_path,
                                                              days):
    db = addressed_corpus(tmp_path, addressed_page())
    cache = cache_of(tmp_path, addressed_page())
    the_writ_s_day_repaired(db, cache, days)
    conn = sqlite3.connect(db)
    got = cd.survey_places(conn, cache, workers=1, addresses=False)
    cells, left, same = cd.place_proposals(conn, got)
    conn.close()
    # keyed on its own words the writ is not one act in position
    assert left[cd.PLACE_NOT_ONE] == ["b"] and cells == []
    assert not got["addresses"]
    assert not any(n["addressed"] for n in got["rows"])


def test_a_writ_read_after_a_hidden_break_takes_its_place_with_it(
        tmp_path, days):
    """The place pass finds the address with the same act breaks the scan
    hides that the day pass read it with (`survey_places`'s default since
    step 7 of the address item): the grant above the
    writ ends `York,` where the scan prints a stop, so only the wide breaks
    give the address. Without them the place pass looks the writ up by its
    own words, finds no act of them in position, and refuses it."""
    text = addressed_page()
    assert text.count("\tYork.\n") == 1   # one word a line in the TSV
    text = text.replace("\tYork.\n", "\tYork,\n")
    db = addressed_corpus(tmp_path, text, before=f"{GRANT[:-1]}, {ADDRESS}")
    cache = cache_of(tmp_path, text)
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache, workers=1, wide_breaks=True)
    cells, _ = cd.proposals(conn, got)
    assert {c["slug"] for c in cells} == {"b"}
    assert cd.apply(conn, cells, cd.unread_of(got), days) == len(cells)
    conn.close()
    conn = sqlite3.connect(db)
    assert cd.held(conn, days)["written"] == ["b"]
    wide = cd.survey_places(conn, cache, workers=1)
    pcells, pleft, same = cd.place_proposals(conn, wide)
    assert cells_of(pcells) == {
        ("b", "raw_location_text"): ("Thunderley", "Windsor"),
        ("b", "location_id"): ("166", "30")}
    assert not any(pleft.values()) and same == []
    assert wide["wide_breaks"] is True
    assert {n["slug"]: n["addressed"] for n in wide["rows"]} == {"b": 1}
    plain = cd.survey_places(conn, cache, workers=1, wide_breaks=False)
    pcells, pleft, _ = cd.place_proposals(conn, plain)
    conn.close()
    assert plain["wide_breaks"] is False
    assert pcells == [] and pleft[cd.PLACE_NOT_ONE] == ["b"]
    assert not any(n["addressed"] for n in plain["rows"])


def test_the_wide_address_is_found_as_the_day_pass_finds_it(tmp_path):
    """`addresses_beside(..., wide=True)` is `addresses_before(..., wide=
    True)` over the item's rows, and without `wide` it gives only the
    default's runs."""
    text = addressed_page().replace("\tYork.\n", "\tYork,\n")
    db = addressed_corpus(tmp_path, text, before=f"{GRANT[:-1]}, {ADDRESS}")
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT slug, leaf FROM entries WHERE slug = 'b'")]
    assert cd.addresses_beside(conn, {"vol87": rows}, wide=True) == {
        "b": (ADDRESS,)}
    assert cd.addresses_beside(conn, {"vol87": rows}) == {}
    conn.close()


def test_the_writ_is_looked_up_in_position_under_its_address(tmp_path):
    """In printed order the writ's act is the address and the row, at the
    day and place printed beside them; the reading in Tesseract's order
    stays keyed on the row's own words under the margin the day replaced."""
    cache = cache_of(tmp_path, addressed_page())
    act = {"slug": "b", "leaf": 0, "entry_text": WRIT, "note": None,
           "address": (ADDRESS,), "raw_date_text": "Jan. 3",
           "old_raw": "Dec. 20", "raw_location_text": "Thunderley",
           "reign": "edw3", "vol_reign": "edw3"}

    def read(**kw):
        return [(n["addressed"], n["noted"], n["as_read"], n["as_read_place"],
                 n["in_position"], n["position_date"], n["position_place"])
                for n in cd.place_volume(("vol87", cache, [0],
                                          [{**act, **kw}]))["rows"]]
    assert read() == [(1, 0, 1, "Thunderley", 1, "Jan. 3", "Windsor")]
    # one run of several is the address position holds: that one is asked
    assert read(address=("To the sheriff of York.", ADDRESS)) == [
        (1, 0, 1, "Thunderley", 1, "Jan. 3", "Windsor")]
    # without it, or with words position does not hold before the row, the
    # writ is no act in position, as it was before
    assert read(address=None) == [(0, 0, 1, "Thunderley", 0, None, None)]
    assert read(address=("To the sheriff of York.",)) == [
        (0, 0, 1, "Thunderley", 0, None, None)]


def test_the_address_is_found_as_the_day_pass_finds_it(tmp_path):
    """`addresses_beside` finds the address as the day pass's survey finds
    it: the row before in `entry_order` among every row the corpus files by
    leaf under the act's own Archive item, whatever leaf it is on."""
    db = addressed_corpus(tmp_path, addressed_page())
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT slug, leaf FROM entries WHERE slug = 'b'")]
    assert cd.addresses_beside(conn, {"vol87": rows}) == {"b": (ADDRESS,)}
    # the same rows of another item hold no address of this act's
    assert cd.addresses_beside(conn, {"vol88": rows}) == {}
    # another item's row between them in `entry_order` neither takes the
    # address nor hides it: a leaf and an order are an item's
    conn.execute("UPDATE entries SET entry_order = entry_order * 10")
    conn.execute("INSERT INTO entries (id, slug, source_url, leaf,"
                 " entry_text, entry_order) VALUES (50, 'x',"
                 " 'https://archive.org/details/vol88', 0,"
                 " 'Another act entirely.', 15)")
    assert cd.addresses_beside(conn, {"vol87": rows}) == {"b": (ADDRESS,)}
    other = [{"slug": "x", "leaf": 0}]
    assert cd.addresses_beside(conn, {"vol87": rows, "vol88": other}) == {
        "b": (ADDRESS,)}
    # the row before filed on the leaf before is still the row before
    conn.execute("UPDATE entries SET leaf = 7 WHERE slug = 'a'")
    assert cd.addresses_beside(conn, {"vol87": rows}) == {"b": (ADDRESS,)}
    # but a row filed by no leaf is not the day pass's, nor is a row that
    # is not before it in the corpus's order
    conn.execute("UPDATE entries SET leaf = NULL WHERE slug = 'a'")
    assert cd.addresses_beside(conn, {"vol87": rows}) == {}
    conn.execute("UPDATE entries SET leaf = 0, entry_order = 25"
                 " WHERE slug = 'a'")
    assert cd.addresses_beside(conn, {"vol87": rows}) == {}
    conn.close()


def test_a_corpus_with_no_entry_order_holds_no_address_to_read(tmp_path):
    db = addressed_corpus(tmp_path, addressed_page(), order_column=False)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT slug, leaf FROM entries WHERE slug = 'b'")]
    assert cd.addresses_beside(conn, {"vol87": rows}) == {}
    conn.close()


def test_the_gate_asks_the_survey_read_with_the_addresses(tmp_path, days,
                                                         monkeypatch):
    from etl import verify
    db = addressed_corpus(tmp_path, addressed_page())
    cache = cache_of(tmp_path, addressed_page())
    the_writ_s_day_repaired(db, cache, days)
    places = str(tmp_path / "places.csv")
    status, detail = _gate(db, cache, places, monkeypatch)
    assert status == verify.FAIL and detail.startswith("1 of the 1 acts")
    assert cd.main([db, "--places", "--cache", cache, "--ledger", places,
                    "--workers", "1", "--apply"]) == 0
    status, detail = _gate(db, cache, places, monkeypatch)
    assert status == verify.PASS and "all 1 entries" in detail
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT raw_location_text, location_id FROM entries"
                        " WHERE slug = 'b'").fetchone() == ("Windsor", 30)
    # the row the address was cut onto keeps its own place
    assert conn.execute("SELECT raw_location_text, location_id FROM entries"
                        " WHERE slug = 'a'").fetchone() == ("Thunderley", 166)
    conn.close()


def test_the_report_counts_the_acts_read_with_their_address(tmp_path, days,
                                                           capsys):
    db = addressed_corpus(tmp_path, addressed_page())
    cache = cache_of(tmp_path, addressed_page())
    the_writ_s_day_repaired(db, cache, days)
    capsys.readouterr()
    assert cd.main([db, "--places", "--cache", cache, "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert ("        1  of them read with the address the row before ends"
            " with, as the day pass read them (1 act read so)") in out


def test_the_report_counts_only_proposals_read_with_their_address(capsys):
    """The count is of the proposals read with their address, beside how
    many acts were read so: a writ read with its address that keeps its
    place is not among them."""
    got = {"rows": [{"slug": "a", "addressed": 1},
                    {"slug": "k", "addressed": 1},
                    {"slug": "b", "addressed": 0}],
           "placed": set(), "notes": False, "addresses": True}
    cells = [{"slug": s, "column": col} for s in ("a", "b")
             for col in ("raw_location_text", "location_id")]
    cd.report_places(got, cells, {}, [])
    out = capsys.readouterr().out
    assert ("        1  of them read with the address the row before ends"
            " with, as the day pass read them (2 acts read so)") in out
    lines = out.splitlines()
    # right under the proposals' columns, never under another group
    i = next(k for k, line in enumerate(lines) if "row before" in line)
    assert lines[i - 1].strip() == "2  raw_location_text"
    cd.report_places({**got, "addresses": False}, cells, {}, [])
    assert "row before" not in capsys.readouterr().out


def test_a_writ_read_with_its_note_and_its_address_takes_its_place(
        tmp_path, days):
    """A writ the day pass read with both: the note row after it (`aligned`)
    and the address the row before ends with (`in_position`), the address
    first, then the row, then the note (8 of the 530, 3 of them proposals,
    all 3 right on their scans: the review of 2026-10-29's second pass)."""
    text = tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, 172, "Westminster."),
        (1, 10, 440, "1341."), (1, 10, 480, "Jan. 3."),
        (1, 10, 512, "Windsor."),
        (1, 10, 740, "Dec. 20."), (1, 10, 772, "Thunderley."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 472, f"{ADDRESS} Order"),
        (2, 500, 512, "to pay Robert Aldeby his wages for his service."),
        (2, 500, 552, NOTE),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol87", "edw3", split=True)
    assert [r["entry_text"] for r in as_read][:2] == [
        f"{GRANT} {ADDRESS}", f"{WRIT} {NOTE}"]
    db = tmp_path / "c.db"
    conn = sqlite3.connect(addressed_corpus(tmp_path, addressed_page()))
    # the same corpus, the writ's note cut off it into a row of its own
    conn.execute("UPDATE entries SET entry_order = entry_order * 10")
    conn.execute("INSERT INTO entries (id, slug, source_url, leaf,"
                 " raw_date_text, entry_date, entry_text, monarch_id,"
                 " volume_id, raw_location_text, location_id, roll_type_id,"
                 " date_confidence, entry_order) VALUES (4, 'n', ?, 0,"
                 " 'Dec. 20', '1340-12-20', ?, 4, 1, 'Thunderley', 166, 1,"
                 " 'inferred', 25)", (URL, NOTE))
    conn.commit()
    conn.close()
    cache = cache_of(tmp_path, text)
    the_writ_s_day_repaired(str(db), cache, days)
    got, (cells, left, same) = proposed(str(db), cache)
    assert cells_of(cells) == {
        ("b", "raw_location_text"): ("Thunderley", "Windsor"),
        ("b", "location_id"): ("166", "30")}
    assert {n["slug"]: (n["noted"], n["addressed"]) for n in got["rows"]
            } == {"b": (1, 1)}
