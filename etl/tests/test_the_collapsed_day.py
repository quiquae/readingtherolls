"""`etl.collapsedday`: an act takes the day printed beside it.

The page is the shape that made the repair necessary: leaf 87 of CPR
1388-92, where Tesseract set the margin column as blocks AHEAD of the body,
so that read in its order every act takes the foot's date. Here the corpus
is built from the parser's own reading in Tesseract's order, as ingest built
the real one, and each act's first line sits a little above its date, as
`Grant to Thomas Sparkeford` (1062) sits above `July 8.` (1071) on leaf 87.
"""
import hashlib
import sqlite3

import pytest

from etl import collapsedday as cd
from etl import refile
from etl.aalt import ocr_tesseract
from etl.aalt.parse_djvu import _parse_pages

HEAD = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
        "\twidth\theight\tconf\ttext")


@pytest.fixture(autouse=True)
def no_place_ledger(tmp_path, monkeypatch):
    """A day `--revert` asks the place ledger first, and what the served
    corpus's place pass wrote is no fact about a fixture: with the tracked
    ledger read, one foreign row in it turned three of these tests red (the
    review of 2026-10-05, third pass)."""
    monkeypatch.setattr(cd, "PLACE_LEDGER", str(tmp_path / "no_places.csv"))


def tsv(lines: list[tuple[int, int, int, str]]) -> str:
    """lines: (block, x, y, text) -> a Tesseract TSV, its words 60 px
    apart, in the order given, which is the order Tesseract read them."""
    rows, seen = [HEAD], {}
    for block, x, y, text in lines:
        seen[block] = seen.get(block, 0) + 1
        for i, word in enumerate(text.split()):
            rows.append(f"5\t1\t{block}\t1\t{seen[block]}\t{i + 1}"
                        f"\t{x + 60 * i}\t{y}\t50\t30\t95\t{word}")
    return "\n".join(rows) + "\n"


def page(second_year: str = "1341.") -> str:
    """1340. / Dec. 22 act / <second_year> / Jan. 3 act / Dec. 20 act, the
    margin read first. 14 Edward III runs 25 Jan 1340 to 24 Jan 1341, so
    `Jan. 3.` under it is 3 January 1341, a year the page prints."""
    return tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, 440, second_year), (1, 10, 480, "Jan. 3."),
        (1, 10, 740, "Dec. 20."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 472, "Pardon to Robert Aldeby of the king's suit for felony."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])


URL = "https://archive.org/details/vol87"


def corpus(tmp_path, text: str) -> str:
    """A corpus holding the parser's reading of `text` in Tesseract's order,
    filed under 14 Edward III, as ingest would have written it."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (4, 'edw3');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 4);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER,"
        " entry_text TEXT, regnal_year INTEGER, monarch_id INTEGER,"
        " volume_id INTEGER, raw_location_text TEXT,"
        " date_confidence TEXT);")
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol87", "edw3", split=True)
    assert {r["raw_date_text"] for r in as_read} == {"Dec. 20"}
    assert len(as_read) == 3
    for i, r in enumerate(as_read, start=1):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, ?, 0, ?, '1340-12-20', 1340,"
            " 12, ?, 14, 4, 1, NULL, 'inferred')",
            (i, "abc"[i - 1], URL, r["raw_date_text"], r["entry_text"]))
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


def test_an_act_takes_the_day_printed_beside_it_and_its_page_s_year(tmp_path):
    db = corpus(tmp_path, page())
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, page()), workers=1)
    assert cd.judged(got) == 3
    cells, left = cd.proposals(conn, got)
    assert cells_of(cells) == {
        ("a", "raw_date_text"): ("Dec. 20", "Dec. 22"),
        ("a", "entry_date"): ("1340-12-20", "1340-12-22"),
        ("b", "raw_date_text"): ("Dec. 20", "Jan. 3"),
        ("b", "entry_date"): ("1340-12-20", "1341-01-03"),
        ("b", "month"): ("12", "1"),
        ("b", "year"): ("1340", "1341")}
    # `c` is printed beside the `Dec. 20.` it carries: nothing to write
    assert {c["slug"] for c in cells} == {"a", "b"}
    assert not any(left.values())
    assert {c["proposed_by"] for c in cells} == {cd.PROPOSER}
    # the caller's connection is left as it was handed over
    assert conn.row_factory is None


def test_the_year_is_the_regnal_year_s_and_never_the_re_parse_s(tmp_path):
    """The stored regnal year dates the day. Read in position the parser
    can give another year (leaf 87's `18 RICHARD II.`); that is never
    written. Here the row says 14 Edward III, so `Dec. 22.` is 1340."""
    db = corpus(tmp_path, page())
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, page()), workers=1)
    named = {n["slug"]: n for r in got["results"] for n in r["named"]}
    assert named["a"]["own_date"] == "1340-12-22"
    assert named["b"]["own_date"] == "1341-01-03"
    conn.execute("UPDATE entries SET regnal_year = 15 WHERE slug = 'a'")
    got = cd.survey_corpus(conn, cache_of(tmp_path, page()), workers=1)
    cells, _ = cd.proposals(conn, got)
    # 15 Edward III puts Dec. 22 in 1341: a year the page does not print
    # above it, so the row is refused rather than moved a year
    assert ("a", "entry_date") not in cells_of(cells)


def test_a_calendar_year_the_page_does_not_print_is_refused(tmp_path):
    """`Jan. 3.` under 14 Edward III is 1341; where the page prints `1340.`
    above it the regnal year is the doubtful part (`-03062` of Close
    1327-30 holds 1330-01-23 and prints `Feb. 4.` under `1330.`), so the
    day is not moved across the year on one printed number."""
    text = page(second_year="1340.")
    db = corpus(tmp_path, text)
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1)
    cells, left = cd.proposals(conn, got)
    assert {c["slug"] for c in cells} == {"a"}
    assert left[cd.YEAR_UNWITNESSED] == ["b"]


def test_a_year_no_page_prints_is_refused_too(tmp_path):
    dated = {"entry_date": "1340-12-20"}
    assert not cd._year_witnessed(dict(dated, year_moves=1, page_agrees=None))
    assert cd._year_witnessed(dict(dated, year_moves=0, page_agrees=0))
    assert cd._year_witnessed(dict(dated, year_moves=1, page_agrees=1))
    assert not cd._year_witnessed(dict(dated, year_moves=1, page_agrees=0))
    # an undated row has no year to keep (`March 38`, the review found 37):
    # its page must print the year it would be given
    for agrees, ok in ((1, True), (0, False), (None, False)):
        assert cd._year_witnessed({"entry_date": None, "year_moves": 0,
                                   "page_agrees": agrees}) is ok


def named(slug, **kw):
    n = {"slug": slug, "why": cd.PAGE_DAY, "in_position": cd.GIVES_OWN,
         "own_date": "1340-12-22", "year_moves": 0, "page_agrees": 1}
    n.update(kw)
    return n


def test_every_refusal_is_named():
    got = {"results": [{"own_changed": ["right"], "unread": [], "named": [
        named("other", in_position=cd.GIVES_OTHER),
        named("words", in_position=cd.MOVES_NOT),
        named("aligns", in_position=cd.ALIGNS_NOT),
        named("nodate", own_date=None),
        named("year", year_moves=1, page_agrees=0),
        named("off", why=cd.OFF_DAY, in_position=None)]}]}
    cells, left = cd.proposals(sqlite3.connect(":memory:"), got)
    assert cells == []
    assert {why: slugs for why, slugs in left.items() if slugs} == {
        cd.GIVES_OTHER: ["other"], cd.MOVES_NOT: ["words"],
        cd.ALIGNS_NOT: ["aligns"], cd.NO_OWN_DATE: ["nodate"],
        cd.YEAR_UNWITNESSED: ["year"], cd.DAY_ELSEWHERE: ["off"],
        "read in position, it takes another day, though it carries its own:"
        " a right day the parser in position would change": ["right"]}


def test_both_kinds_of_own_day_are_written():
    """15,687 take the day and the year the stored regnal year gives; 908
    take the day with another year read in position, and are written by the
    stored regnal year like the rest (the module docstring)."""
    got = {"results": [{"own_changed": [], "unread": [], "named": [
        named("a"), named("b", in_position=cd.GIVES_OWN_ELSEWHEN)]}]}
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " raw_date_text TEXT, entry_date TEXT, month INTEGER, year INTEGER,"
        " entry_text TEXT);"
        "INSERT INTO entries VALUES (1, 'a', 'Dec. 20', '1340-12-20', 12,"
        " 1340, 'Grant.'), (2, 'b', 'Dec. 20', '1340-12-20', 12, 1340,"
        " 'Grant.');")
    for n in got["results"][0]["named"]:
        n.update(printed="Dec. 22", leaf=0, overleaf=0, regnal_year=14,
                 reign="edw3", position_raw_date_text="Dec. 22")
    cells, _ = cd.proposals(conn, got)
    assert {c["slug"] for c in cells} == {"a", "b"}
    # both dated by the stored regnal year, the ELSEWHEN one included
    assert {(c["slug"], c["new"]) for c in cells
            if c["column"] == "entry_date"} == {("a", "1340-12-22"),
                                                ("b", "1340-12-22")}
    assert {(c["slug"], c["new"]) for c in cells
            if c["column"] == "raw_date_text"} == {("a", "Dec. 22"),
                                                   ("b", "Dec. 22")}


def test_the_parser_in_position_is_the_third_witness():
    """`reparsed`: the row must align in Tesseract's order, come out as one
    act in position, and take there the very day the reader prints beside
    it. Each refusal is pinned, because the review of 2026-10-04 deleted
    each check in turn and the tests stayed green."""
    e = {"leaf": 0, "raw_date_text": "Dec. 20", "entry_text": "T",
         "regnal_year": 14, "reign": "edw3"}
    v = {"printed_day": (12, 22)}
    as_read = {(0, "Dec. 20", "T"): [{}]}
    own = {"raw_date_text": "Dec. 22", "entry_date": "1340-12-22"}
    assert cd.reparsed(e, v, as_read, {(0, "T"): [own]}) == cd.GIVES_OWN
    assert cd.reparsed(e, v, as_read, {(0, "T"): [dict(
        own, entry_date="1394-12-22")]}) == cd.GIVES_OWN_ELSEWHEN
    assert cd.reparsed(e, v, as_read, {(0, "T"): [dict(
        own, raw_date_text="Dec. 23")]}) == cd.GIVES_OTHER
    assert cd.reparsed(e, v, as_read, {(0, "T"): [own, own]}) == cd.MOVES_NOT
    assert cd.reparsed(e, v, as_read, {}) == cd.MOVES_NOT
    assert cd.reparsed(e, v, {}, {(0, "T"): [own]}) == cd.ALIGNS_NOT
    assert cd.reparsed(e, v, {(0, "Dec. 20", "T"): [{}, {}]},
                       {(0, "T"): [own]}) == cd.ALIGNS_NOT


def test_a_day_taken_from_above_beside_unread_margin_text_is_refused(
        tmp_path):
    """Where Tesseract lost an act's own date, both readings give it the
    date above, because they read the same TSV (leaf 61 of CPR 1330-34
    prints `Jan. 18.`, which the TSV does not hold). What the OCR leaves
    beside the act is text: here `INove22:`, a date it could not read."""
    text = tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, 480, "INove22:"), (1, 10, 740, "Dec. 20."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 472, "Pardon to Robert Aldeby of the king's suit for felony."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])
    db = corpus(tmp_path, text)
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1)
    named = {n["slug"]: n for r in got["results"] for n in r["named"]}
    assert named["b"]["level"] == 0 and named["b"]["lost_beside"] == 1
    assert named["a"]["level"] == 1 and named["a"]["lost_beside"] == 0
    cells, left = cd.proposals(conn, got)
    assert {c["slug"] for c in cells} == {"a"}
    assert left[cd.LOST_BESIDE] == ["b"]
    # a ditto mark is not text: an act under one takes the date above
    page = cd.read_page(tsv([(1, 10, 100, "Dec. 22."), (1, 10, 400, "„"),
                             (2, 500, 100, "Grant to William de Kelleseye"),
                             (2, 500, 400, "Pardon to Robert Aldeby")]), 200)
    assert page["other"] == [] and not cd.lost_beside(page, 400)


def test_the_ceiling_writes_nothing(monkeypatch):
    monkeypatch.setattr(cd, "MAX_DAYS", 0)
    got = {"results": [{"own_changed": [], "unread": [],
                        "named": [named("a")]}]}
    with pytest.raises(cd.TooManyDays):
        cd.proposals(sqlite3.connect(":memory:"), got)


def test_apply_again_and_revert_through_the_one_cell_ledger(tmp_path):
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    ledger = str(tmp_path / "days.csv")
    before = digest(db)
    assert cd.main([db, "--cache", cache, "--ledger", ledger,
                    "--workers", "1", "--apply"]) == 0
    conn = sqlite3.connect(db)
    assert conn.execute(
        "SELECT slug, raw_date_text, entry_date, month, year FROM entries"
        " ORDER BY id").fetchall() == [
        ("a", "Dec. 22", "1340-12-22", 12, 1340),
        ("b", "Jan. 3", "1341-01-03", 1, 1341),
        ("c", "Dec. 20", "1340-12-20", 12, 1340)]
    # nothing else on the row moved: the regnal year, the confidence, the text
    assert conn.execute(
        "SELECT DISTINCT regnal_year, date_confidence FROM entries"
        ).fetchall() == [(14, "inferred")]
    assert cd.held(conn, ledger)["written"] == ["a", "b"]
    conn.close()
    after = digest(db)
    # again: every act now carries the day beside it, so nothing is proposed
    assert cd.main([db, "--cache", cache, "--ledger", ledger,
                    "--workers", "1", "--apply"]) == 0
    assert digest(db) == after
    rows = refile.read_day_ledger(ledger)
    assert len(rows) == 6 and {r["status"] for r in rows} == {"acted"}
    assert cd.main([db, "--ledger", ledger, "--revert"]) == 0
    assert digest(db) == before
    assert {r["status"] for r in refile.read_day_ledger(ledger)} == {
        "proposed"}


def test_a_page_this_machine_cannot_read_withdraws_nothing(tmp_path):
    """A cache with no page in it judged nothing, and says so (exit 2,
    nothing written); and a row whose page is missing is KEPT `proposed`,
    because withdrawing it would record a verdict nobody reached -- the
    reach's ledger lost 686 rows that way from a worktree (2026-10-03)."""
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    ledger = str(tmp_path / "days.csv")
    assert cd.main([db, "--cache", cache, "--ledger", ledger,
                    "--workers", "1", "--write-ledger"]) == 0
    saved = open(ledger).read()
    assert {r["status"] for r in refile.read_day_ledger(ledger)} == {
        "proposed"}
    empty = tmp_path / "empty"
    empty.mkdir()
    before = digest(db)
    assert cd.main([db, "--cache", str(empty), "--ledger", ledger,
                    "--workers", "1", "--apply"]) == 2
    assert cd.main([db, "--cache", str(tmp_path / "dangling"), "--ledger",
                    ledger, "--workers", "1", "--apply"]) == 2
    assert digest(db) == before and open(ledger).read() == saved
    # the same corpus surveyed with no page: every row unread, and kept
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, str(empty), workers=1)
    assert cd.unread_of(got) == {"a", "b", "c"}
    assert cd.apply(conn, [], cd.unread_of(got), ledger) == 0
    assert {r["status"] for r in refile.read_day_ledger(ledger)} == {
        "proposed"}
    # and with the page read and nothing proposed, they ARE withdrawn
    assert cd.apply(conn, [], set(), ledger) == 0
    assert {r["status"] for r in refile.read_day_ledger(ledger)} == {
        "withdrawn"}


def test_a_leaf_missing_from_a_partial_cache_is_unread_not_judged(tmp_path):
    """`cached_pages` hands a missing leaf over as an empty page, and the
    head repair withdrew 19 rows that way (2026-10-03): here a row on a leaf
    the cache does not hold is unread, so its ledger row would be kept."""
    db = corpus(tmp_path, page())
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET leaf = 5 WHERE slug = 'c'")
    conn.commit()
    got = cd.survey_corpus(conn, cache_of(tmp_path, page()), workers=1)
    assert cd.unread_of(got) == {"c"}
    assert cd.judged(got) == 2


def test_another_pass_s_ledger_is_refused(tmp_path):
    db = corpus(tmp_path, page())
    ledger = str(tmp_path / "heads.csv")
    refile.save_day_ledger([dict(
        refile._row("entries", 1, "a", "entry_date", "1340-12-20",
                    "1345-12-20", "a head"),
        proposed_by="etl.regnalmisread --heads")], ledger)
    with pytest.raises(RuntimeError, match="not etl.collapsedday"):
        cd.main([db, "--ledger", ledger, "--revert"])
    conn = sqlite3.connect(db)
    with pytest.raises(RuntimeError, match="not etl.collapsedday"):
        cd.apply(conn, [], set(), ledger)


# --------------------------------------------------------------- the gate

def _gate(db, cache, ledger, monkeypatch):
    from etl import verify
    monkeypatch.setattr(cd, "LEDGER", ledger)
    monkeypatch.setattr(cd, "CACHE", cache)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row          # as etl.verify opens it
    ck = verify.Checks()
    verify.check_no_act_carries_another_acts_day_its_page_settles(conn, ck)
    assert len(ck.results) == 1
    return ck.results[0][0], ck.results[0][2]


def test_the_gate_calls_the_survey_and_asks_the_ledger(tmp_path, monkeypatch):
    from etl import verify
    db = corpus(tmp_path, page())
    cache = cache_of(tmp_path, page())
    ledger = str(tmp_path / "days.csv")
    nowhere = str(tmp_path / "nowhere")
    status, detail = _gate(db, cache, ledger, monkeypatch)
    assert status == verify.FAIL and detail.startswith("2 acts of the 3")
    # no page here and no ledger: nothing was judged, which is not a pass
    status, detail = _gate(db, nowhere, ledger, monkeypatch)
    assert status == verify.WARN and "no act was judged" in detail
    assert cd.main([db, "--cache", cache, "--ledger", ledger,
                    "--workers", "1", "--apply"]) == 0
    status, detail = _gate(db, cache, ledger, monkeypatch)
    assert status == verify.PASS and "all 2 entries" in detail
    status, detail = _gate(db, nowhere, ledger, monkeypatch)
    assert status == verify.PASS and "no page is cached here" in detail
    # undone: the ledger fails it on any machine, cache or none
    assert cd.main([db, "--ledger", ledger, "--revert"]) == 0
    for where in (cache, nowhere):
        status, detail = _gate(db, where, ledger, monkeypatch)
        assert status == verify.FAIL and detail.startswith(
            "2 of the 2 entries")


def test_a_later_pass_writing_over_an_earlier_ledger_s_cell_is_not_drift(
        tmp_path):
    """567 acts the repair moves had been re-dated by a year already (512 by
    the head repair, measured by the review of 2026-10-04), and the earlier
    gates read the later write as a rebuild that undid theirs. A cell the
    later ledger wrote from EXACTLY the earlier ledger's `new` is written
    over, not drifted; any other third value still is."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_date TEXT);"
        "INSERT INTO entries VALUES (1, 'a', '1349-07-08'),"
        " (2, 'b', '1349-07-08');")
    conn.commit()
    head, later = str(tmp_path / "heads.csv"), str(tmp_path / "days.csv")
    refile.save_day_ledger([
        dict(refile._row("entries", 1, "a", "entry_date", "1354-05-09",
                         "1349-05-09", "a head"), status="acted",
             proposed_by="etl.regnalmisread --heads"),
        dict(refile._row("entries", 2, "b", "entry_date", "1354-05-09",
                         "1349-05-10", "a head"), status="acted",
             proposed_by="etl.regnalmisread --heads")], head)
    refile.save_day_ledger([
        dict(refile._row("entries", 1, "a", "entry_date", "1349-05-09",
                         "1349-07-08", "its own day"), status="acted",
             proposed_by=cd.PROPOSER),
        dict(refile._row("entries", 2, "b", "entry_date", "1349-05-09",
                         "1349-07-08", "its own day"), status="acted",
             proposed_by=cd.PROPOSER)], later)
    held = refile.entries_held(conn, head, later=(later,))
    # `a` was written over from exactly the head's date; `b`'s head ledger
    # says 1349-05-10, which is not what the later pass found, so it drifted
    assert held["written"] == ["a"] and held["written_over"] == ["a"]
    assert held["drifted"] == ["b"]
    # without the later ledger both read as drift, which is what the earlier
    # gates did
    assert refile.entries_held(conn, head, later=())["drifted"] == ["a", "b"]
    # and a later write BACK to the earlier ledger's own original (the
    # reach's 1327 -> 1328, then the December day printed beside the act,
    # 1327 again) is written over too, not "still the old value"
    conn.execute("UPDATE entries SET entry_date = '1354-05-09' WHERE slug = 'a'")
    conn.commit()
    refile.save_day_ledger([
        dict(refile._row("entries", 1, "a", "entry_date", "1349-05-09",
                         "1354-05-09", "its own day"), status="acted",
             proposed_by=cd.PROPOSER)], later)
    held = refile.entries_held(conn, head, later=(later,))
    assert held["written"] == ["a"] and held["unwritten"] == []
    # LATER_LEDGERS is read when called, not when the module was imported
    import etl.refile as r
    saved = r.LATER_LEDGERS
    try:
        r.LATER_LEDGERS = (later,)
        assert refile.entries_held(conn, head)["written_over"] == ["a"]
    finally:
        r.LATER_LEDGERS = saved
    refile.save_day_ledger([
        dict(refile._row("entries", 1, "a", "entry_date", "1349-05-09",
                         "1349-07-08", "its own day"), status="acted",
             proposed_by=cd.PROPOSER),
        dict(refile._row("entries", 2, "b", "entry_date", "1349-05-09",
                         "1349-07-08", "its own day"), status="acted",
             proposed_by=cd.PROPOSER)], later)
    conn.execute("UPDATE entries SET entry_date = '1349-07-08' WHERE slug = 'a'")
    conn.commit()
    # the later ledger asked about itself is not its own later pass
    assert refile.entries_held(conn, later, later=(later,))["written"] == [
        "a", "b"]


def test_an_act_whose_own_leaf_is_missing_is_unread_though_the_next_is_cached(
        tmp_path):
    """The review's shape: the act's own leaf missing from the cache, the
    next one there. It was read overleaf and judged, so its ledger row could
    be withdrawn on a verdict about a page it is not printed on."""
    db = corpus(tmp_path, page())
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "vol87_leaf1.tsv").write_text(page())
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, str(cache), workers=1)
    assert cd.unread_of(got) == {"a", "b", "c"}


def test_the_held_back_ledger_explains_a_later_write_over_too(tmp_path):
    """`regnalmisread.undone` compares six columns with its ledger, the
    margin text among them, so the day given to 15 of its 235 rows read as
    drift on the served corpus of 2026-10-04 until a later ledger's write
    from exactly its value was counted as explained."""
    from etl import regnalmisread as rm
    conn = sqlite3.connect(tmp_path / "c.db")
    conn.executescript(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " entry_date TEXT, year INTEGER, regnal_year INTEGER,"
        " date_confidence TEXT, raw_date_text TEXT, leaf INTEGER);"
        "INSERT INTO entries VALUES (1, 'a', '1442-03-27', 1442, 20,"
        " 'inferred', 'March 27', 5), (2, 'b', '1442-03-27', 1442, 20,"
        " 'inferred', 'March 27', 5);")
    conn.commit()
    row = {"status": "acted", "new_entry_date": "1442-03-23",
           "new_year": "1442", "new_regnal_year": "20",
           "new_date_confidence": "inferred", "raw_date_text": "March 23",
           "leaf": "5"}
    rows = [dict(row, slug="a"), dict(row, slug="b")]
    later = str(tmp_path / "days.csv")
    refile.save_day_ledger([
        dict(refile._row("entries", 1, "a", col, old, new, "its own day"),
             status="acted", proposed_by=cd.PROPOSER)
        for col, old, new in (("entry_date", "1442-03-23", "1442-03-27"),
                              ("raw_date_text", "March 23", "March 27"))],
        later)
    import etl.refile as r
    saved = r.LATER_LEDGERS
    try:
        r.LATER_LEDGERS = (later,)
        over: list = []
        seen, drifted = rm.undone(conn, rows, written_over=over)
    finally:
        r.LATER_LEDGERS = saved
    # `a` was written over from exactly its value; `b` moved with no record
    assert seen == 2 and [d["slug"] for d in drifted] == ["b"]
    assert [o["slug"] for o in over] == ["a"]


# ---------------------------------------------------------------------------
# The editors' note the corpus cut off its act (2026-10-26). The Roderham
# presentation (`patent-ia_calendarpatentr17offigoog-01709`) is printed
# beside `Sept. 4. / Ashbourn.` with *Vacated by surrender.* under it, and
# the corpus holds the note as a row of its own (`-01710`), cut when
# `BOUNDARY_RE` still held the note rule; the parser now reads act and note
# as one, in both orders, so without `notes` the pass refused the act.

GRANT = ("Grant to William de Kelleseye of the custody of the hospital of"
         " Saint Leonard, York.")
NOTE = "Vacated by surrender."


def noted_page(note: str = NOTE, first_year: str | None = "1340.") -> str:
    """`page()` with the editors' note printed under its first act (and
    with no year above it where `first_year` is None)."""
    return tsv([
        *([(1, 10, 100, first_year)] if first_year else []),
        (1, 10, 140, "Dec. 22."),
        (1, 10, 440, "1341."), (1, 10, 480, "Jan. 3."),
        (1, 10, 740, "Dec. 20."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 212, note),
        (2, 500, 472, "Pardon to Robert Aldeby of the king's suit for felony."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])


def cut_corpus(tmp_path, text: str, note: str = NOTE,
               orders=(1, 2, 3, 4), leaves=(0, 0, 0, 0)) -> str:
    """The parser's reading of `text` in Tesseract's order with the note cut
    off the first act into a row of its own, as `split_acts` cut it before
    `_NOT_A_BOUNDARY` (2026-08-08): a (the act), n (the note), b, c, each
    with its `entry_order`."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (4, 'edw3');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 4);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER,"
        " entry_text TEXT, regnal_year INTEGER, monarch_id INTEGER,"
        " volume_id INTEGER, raw_location_text TEXT,"
        " date_confidence TEXT, entry_order INTEGER);")
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol87", "edw3", split=True)
    assert [r["entry_text"] for r in as_read][0] == f"{GRANT} {note}"
    words = [GRANT, note] + [r["entry_text"] for r in as_read[1:]]
    for i, (slug, w, order, leaf) in enumerate(
            zip("anbc", words, orders, leaves), start=1):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, ?, ?, 'Dec. 20', '1340-12-20',"
            " 1340, 12, ?, 14, 4, 1, NULL, 'inferred', ?)",
            (i, slug, URL, leaf, w, order))
    conn.commit()
    conn.close()
    return str(db)


def survey_of(tmp_path, note: str = NOTE, notes: bool = True,
              first_year: str = "1340.", **kw):
    text = noted_page(note, first_year)
    db = cut_corpus(tmp_path, text, note, **kw)
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1,
                           notes=notes)
    cells, left = cd.proposals(conn, got)
    return got, cells, left


def test_an_act_takes_its_day_read_with_the_note_cut_off_it(tmp_path):
    got, cells, left = survey_of(tmp_path)
    assert cells_of(cells) == {
        ("a", "raw_date_text"): ("Dec. 20", "Dec. 22"),
        ("a", "entry_date"): ("1340-12-20", "1340-12-22"),
        ("b", "raw_date_text"): ("Dec. 20", "Jan. 3"),
        ("b", "entry_date"): ("1340-12-20", "1341-01-03"),
        ("b", "month"): ("12", "1"),
        ("b", "year"): ("1340", "1341")}
    # the note row keeps its day: whether it takes its act's is another
    # judgement, and the reader cannot find two words by their opening
    assert not any("n" in slugs for slugs in left.values())
    assert got["results"][0]["noted"] == ["a"]
    assert not any(left.values())


def test_without_notes_the_survey_is_what_it_was(tmp_path, capsys):
    got, cells, left = survey_of(tmp_path, notes=False)
    assert {c["slug"] for c in cells} == {"b"}
    assert left[cd.ALIGNS_NOT] == ["a"]
    assert got["results"][0]["noted"] == [] and not got["notes"]
    cd.report(got, cells, left)
    assert "editors' note" not in capsys.readouterr().out


@pytest.mark.parametrize("note", [
    # the next writ's address glued on: two sentences
    "Vacated because on the dorse. To William de Northo, escheator.",
    # an endorsement, which `_MARGINALIA_RE` does not read as a note
    "By K.",
    # one sentence, longer than a note is
    "Vacated because " + "the king granted it again " * 6 + "elsewhere.",
])
def test_a_row_after_the_act_that_is_more_than_a_note_is_not_read_with_it(
        tmp_path, note):
    assert not cd.only_a_note(note)
    got, cells, left = survey_of(tmp_path, note)
    assert {c["slug"] for c in cells} == {"b"}
    # (a note row of five words or more is found and judged as well)
    assert "a" in left[cd.ALIGNS_NOT]
    assert got["results"][0]["noted"] == []


def test_only_a_note_is_one_sentence_of_at_most_marginalia_chars():
    from etl.aalt.parse_calendar import MARGINALIA_CHARS
    assert cd.only_a_note(NOTE)
    assert cd.only_a_note("  Cancelled on payment of the debt.  ")
    assert not cd.only_a_note(None) and not cd.only_a_note("")
    assert not cd.only_a_note("Cancelled because the king willed it.")
    at = "Vacated because " + "x" * (MARGINALIA_CHARS - 17) + "."
    assert len(at) == MARGINALIA_CHARS and cd.only_a_note(at)
    # its length is the note's, not the cell's padding
    assert cd.only_a_note(f"  {at}  ")
    assert not cd.only_a_note(at[:-1] + "x.")


def test_the_note_is_the_next_row_on_the_act_s_leaf_in_the_corpus_s_order():
    def rows(*spec):
        return [{"slug": s, "leaf": leaf, "entry_order": o, "entry_text": w}
                for s, leaf, o, w in spec]
    act = "Grant to William de Kelleseye of the hospital."
    assert cd.notes_after(rows(("a", 0, 1, act), ("n", 0, 2, NOTE))) == {
        "a": NOTE}
    # handed over in another order, the corpus's order still decides
    assert cd.notes_after(rows(("n", 0, 2, NOTE), ("a", 0, 1, act))) == {
        "a": NOTE}
    # a note BEFORE a row is not that row's
    assert cd.notes_after(rows(("n", 0, 1, NOTE), ("a", 0, 2, act))) == {}
    # the note is the next row's, not an earlier one's
    assert cd.notes_after(rows(("a", 0, 1, act), ("b", 0, 2, act),
                               ("n", 0, 3, NOTE))) == {"b": NOTE}
    # on another leaf, or of unknown order, it is no row's
    assert cd.notes_after(rows(("a", 0, 1, act), ("n", 1, 2, NOTE))) == {}
    assert cd.notes_after(rows(("a", 0, None, act), ("n", 0, 2, NOTE))) == {}
    assert cd.notes_after(rows(("a", 0, 1, act), ("n", 0, None, NOTE))) == {}


def test_a_note_on_the_next_leaf_or_out_of_order_is_not_read_with_the_act(
        tmp_path):
    got, cells, left = survey_of(tmp_path, orders=(2, 1, 3, 4))
    assert left[cd.ALIGNS_NOT] == ["a"]
    (tmp_path / "x").mkdir()
    got, cells, left = survey_of(tmp_path / "x", leaves=(0, 1, 0, 0))
    assert left[cd.ALIGNS_NOT] == ["a"]


def test_both_orders_must_read_the_act_and_its_note_as_one():
    e = {"leaf": 0, "raw_date_text": "Dec. 20", "entry_text": "T",
         "reign": "edw3", "regnal_year": 14}
    v = {"printed_day": (12, 22)}
    own = {"raw_date_text": "Dec. 22", "entry_date": "1340-12-22"}
    joined = {(0, "Dec. 20", "T N"): [{}]}
    assert cd.aligned(e, joined) is None
    assert cd.aligned(e, joined, "N") == "T N"
    assert cd.reparsed(e, v, joined, {(0, "T N"): [own]}, "N") == cd.GIVES_OWN
    # read in position, the act alone: its words are not that one act
    assert cd.reparsed(e, v, joined, {(0, "T"): [own]}, "N") == cd.MOVES_NOT
    # without the note, as before
    assert cd.reparsed(e, v, joined, {(0, "T N"): [own]}) == cd.ALIGNS_NOT
    # read twice, or under another margin date, it is not read as stored
    assert cd.reparsed(e, v, {(0, "Dec. 20", "T N"): [{}, {}]},
                       {(0, "T N"): [own]}, "N") == cd.ALIGNS_NOT
    assert cd.reparsed(e, v, {(0, "Dec. 22", "T N"): [{}]},
                       {(0, "T N"): [own]}, "N") == cd.ALIGNS_NOT
    # a row the parser reads as stored is read as stored, note or none
    both = {(0, "Dec. 20", "T"): [{}], (0, "Dec. 20", "T N"): [{}]}
    assert cd.aligned(e, both, "N") == "T"


def test_the_survey_reads_the_note_by_default(tmp_path):
    """The default since 2026-10-26, the one `--apply` and `etl.verify` both
    ask: called with no `notes`, the act cut off its note takes its day."""
    text = noted_page()
    conn = sqlite3.connect(cut_corpus(tmp_path, text))
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1)
    cells, left = cd.proposals(conn, got)
    assert got["notes"] is True and got["results"][0]["noted"] == ["a"]
    assert {c["slug"] for c in cells} == {"a", "b"}


def test_without_notes_is_a_report_and_the_default_writes_them(tmp_path,
                                                              capsys):
    db = cut_corpus(tmp_path, noted_page())
    cache = cache_of(tmp_path, noted_page())
    ledger = tmp_path / "days.csv"
    before = digest(db)
    # one survey writes, the one the gate asks: never the one without notes.
    # The refusal's own words, because `--places` exits 2 with "Nothing
    # written" for a reason of its own on this fixture (the independent
    # review's mutation: `args.places` dropped from the refusal survived the
    # exit code alone)
    for mode in ("--apply", "--write-ledger", "--revert", "--places"):
        assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                        "--workers", "1", "--without-notes", mode]) == 2
        err = capsys.readouterr().err
        assert "--without-notes is a report" in err and "Nothing written" in err
    assert digest(db) == before and not ledger.exists()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--without-notes"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 1 act the day printed beside them" in out
    assert "editors' note" not in out
    assert digest(db) == before and not ledger.exists()
    # the flag that asked for the notes is gone, not silently accepted
    with pytest.raises(SystemExit) as e:
        cd.main([db, "--cache", cache, "--workers", "1", "--notes"])
    assert e.value.code == 2
    capsys.readouterr()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 2 acts the day printed beside them" in out
    assert "        1  of them read with the editors' note row after them" in out
    assert digest(db) == before and not ledger.exists()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--apply"]) == 0
    assert "wrote 6 cells" in capsys.readouterr().out
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT raw_date_text, entry_date FROM entries"
                        " WHERE slug = 'a'").fetchone() == (
        "Dec. 22", "1340-12-22")
    # the note row keeps its own day
    assert conn.execute("SELECT entry_date FROM entries WHERE slug = 'n'"
                        ).fetchone() == ("1340-12-20",)
    conn.close()
    written = ledger.read_bytes()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--apply"]) == 0
    assert "wrote 0 cells" in capsys.readouterr().out
    assert ledger.read_bytes() == written


def test_the_gate_asks_the_survey_with_the_notes(tmp_path, monkeypatch):
    """`etl.verify` must fail on an act the notes settle, and pass once it
    is written: a gate asking without them could not see these acts."""
    from etl import verify
    db = cut_corpus(tmp_path, noted_page())
    cache = cache_of(tmp_path, noted_page())
    ledger = str(tmp_path / "days.csv")
    status, detail = _gate(db, cache, ledger, monkeypatch)
    assert status == verify.FAIL and detail.startswith("2 acts of the")
    assert "First: a" in detail
    assert cd.main([db, "--cache", cache, "--ledger", ledger,
                    "--workers", "1", "--apply"]) == 0
    status, detail = _gate(db, cache, ledger, monkeypatch)
    assert status == verify.PASS and "all 2 entries" in detail


def test_a_corpus_without_entry_order_has_no_note_to_read(tmp_path):
    db = corpus(tmp_path, page())
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(tmp_path, page()), workers=1,
                           notes=True)
    cells, _ = cd.proposals(conn, got)
    assert {c["slug"] for c in cells} == {"a", "b"}
    assert got["results"][0]["noted"] == []


def test_an_act_read_with_its_note_keeps_no_year_its_page_refutes(tmp_path):
    """Leaf 546 of CPR 1330-34 prints `1333. / Oct. 3. Waltham.` over an act
    whose note reads *Vacated because in the seventh year.*; its row's
    regnal year 8 gives 1334. Read with its note, an act's day is written
    only where the year printed above it, if any, is the year it keeps."""
    got, cells, left = survey_of(tmp_path, first_year="1339.")
    assert left[cd.NOTE_YEAR_REFUTED] == ["a"]
    assert {c["slug"] for c in cells} == {"b"}
    # no year printed above it is no witness against the one it keeps
    (tmp_path / "none").mkdir()
    got, cells, left = survey_of(tmp_path / "none", first_year=None)
    assert "a" in {c["slug"] for c in cells}
    assert not left.get(cd.NOTE_YEAR_REFUTED)
    # read without a note, a day that keeps its year is written as before
    plain = tmp_path / "plain"
    plain.mkdir()
    conn = sqlite3.connect(corpus(plain, page()))
    text = page().replace("1340.", "1339.", 1)
    got = cd.survey_corpus(conn, cache_of(plain, text), workers=1,
                           notes=True)
    cells, left = cd.proposals(conn, got)
    assert "a" in {c["slug"] for c in cells}
    assert not left.get(cd.NOTE_YEAR_REFUTED)


# ---------------------------------------------------------------------------
# A Close Roll writ whose address the row before holds (2026-10-28). A writ
# prints its address first, on the line beside its date (`Aug. 15.
# Udimore.` To Reginald de Grey, justice of Chester. Order to pay ...: leaf
# 68 of CCR 1296-1302, `close-ia_calendarofcloser04grea-00380`), and the
# parser in Tesseract's order, reading the margin ahead of the body, cut the
# address onto the act above it: the corpus's row begins at `Order`, and the
# row before (`-00379`) ends with the address. Read in printed order the
# parser gives address and writ as one act at the day beside them, so the
# pass found the row's own words nowhere in position and refused it
# (`MOVES_NOT`): 842 acts of 5,477 so refused, 462 canonical
# (`docs/review/2026-10-27-the-90-read-in-printed-order.md` §7).

ADDRESS = "To Reginald de Grey, justice of Chester."
WRIT = "Order to pay Robert Aldeby his wages for his service."


def addressed_page(second_year: str = "1341.", warrant: str = "") -> str:
    """`page()` with its second act a Close Roll writ, the address printed
    first on the line beside its date, `Jan. 3.`, and the grant above it
    ending with `warrant`, if any (` By K.`)."""
    return tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, 440, second_year), (1, 10, 480, "Jan. 3."),
        (1, 10, 740, "Dec. 20."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, f"of the hospital of Saint Leonard, York.{warrant}"),
        (2, 500, 472, f"{ADDRESS} Order"),
        (2, 500, 512, "to pay Robert Aldeby his wages for his service."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])


def addressed_corpus(tmp_path, text: str,
                     before: str = f"{GRANT} {ADDRESS}") -> str:
    """The parser's reading of `text` in Tesseract's order, as ingest wrote
    it, each row with its `entry_order`: a (the grant, and after it the
    writ's address: `before`), b (the writ from `Order`), c."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (4, 'edw3');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 4);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER,"
        " entry_text TEXT, regnal_year INTEGER, monarch_id INTEGER,"
        " volume_id INTEGER, raw_location_text TEXT,"
        " date_confidence TEXT, entry_order INTEGER);")
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol87", "edw3", split=True)
    assert [r["entry_text"] for r in as_read][:2] == [before, WRIT]
    for i, r in enumerate(as_read, start=1):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, ?, 0, ?, '1340-12-20', 1340,"
            " 12, ?, 14, 4, 1, NULL, 'inferred', ?)",
            (i, "abc"[i - 1], URL, r["raw_date_text"], r["entry_text"], i))
    conn.commit()
    conn.close()
    return str(db)


def survey_addressed(tmp_path, **kw):
    text = addressed_page()
    conn = sqlite3.connect(addressed_corpus(tmp_path, text))
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1, **kw)
    cells, left = cd.proposals(conn, got)
    return got, cells, left


def test_a_writ_takes_its_day_read_with_the_address_the_row_before_holds(
        tmp_path):
    # the default since the write of 2026-10-29: the survey `--apply` and
    # `etl.verify` ask
    got, cells, left = survey_addressed(tmp_path)
    assert cells_of(cells) == {
        ("b", "raw_date_text"): ("Dec. 20", "Jan. 3"),
        ("b", "entry_date"): ("1340-12-20", "1341-01-03"),
        ("b", "month"): ("12", "1"),
        ("b", "year"): ("1340", "1341")}
    # the row before holds its own act and the next one's address, two
    # acts' words: refused as before, and no word moves
    assert left[cd.MOVES_NOT] == ["a"]
    assert got["addresses"] is True
    assert got["results"][0]["addressed"] == ["b"]
    # read in position the writ is the address and the row, one act
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["b"]["position_raw_date_text"] == "Jan. 3"


def test_without_addresses_the_survey_is_what_it_was(tmp_path, capsys):
    """Without the addresses the survey is what it was before the write of
    2026-10-29, when the default read none: the writ is refused."""
    got, cells, left = survey_addressed(tmp_path, addresses=False)
    assert cells == []
    assert left[cd.MOVES_NOT] == ["a", "b"]
    assert got["results"][0]["addressed"] == [] and not got["addresses"]
    assert {n["slug"]: n["address"] for n in got["results"][0]["named"]
            } == {"a": None, "b": None}
    cd.report(got, cells, left)
    assert "address" not in capsys.readouterr().out


def test_the_address_is_any_run_of_the_row_befores_last_words_opening_to():
    def rows(*spec):
        return [{"slug": s, "leaf": leaf, "entry_order": o, "entry_text": w}
                for s, leaf, o, w in spec]
    grant = f"{GRANT} {ADDRESS}"
    assert cd.addresses_before(rows(("a", 0, 1, grant), ("b", 0, 2, WRIT))
                               ) == {"b": (ADDRESS,)}
    # handed over in another order, the corpus's order still decides
    assert cd.addresses_before(rows(("b", 0, 2, WRIT), ("a", 0, 1, grant))
                               ) == {"b": (ADDRESS,)}
    # the row before in the corpus's order, filed on the leaf before: a row
    # that runs over a page ends with the words printed on the next one
    assert cd.addresses_before(rows(("a", 4, 1, grant), ("b", 5, 2, WRIT))
                               ) == {"b": (ADDRESS,)}
    # the row before, not an earlier one
    assert cd.addresses_before(rows(("a", 0, 1, grant), ("x", 0, 2, GRANT),
                                    ("b", 0, 3, WRIT))) == {"x": (ADDRESS,)}
    # every run that is an address, the shortest first: which is the
    # address is the parser in printed order's to say (`in_position`)
    assert cd.addresses_before(rows(
        ("a", 0, 1, f"{GRANT} To the sheriff of York. {ADDRESS}"),
        ("b", 0, 2, WRIT))) == {"b": (
            ADDRESS, f"To the sheriff of York. {ADDRESS}")}
    # but a run holding a command of its own is no address: the parser
    # joins only a bare address to the command after it (`split_acts`)
    assert cd.addresses_before(rows(
        ("a", 0, 1, f"To the sheriff of York. {WRIT} {ADDRESS}"),
        ("b", 0, 2, WRIT))) == {"b": (ADDRESS,)}
    assert cd.addresses_before(rows(("a", 0, 1, f"{ADDRESS} {WRIT}"),
                                    ("b", 0, 2, WRIT))) == {}
    # after ANY act break, the act before's warrant of one letter and an
    # abbreviation included, which `_sentence_starts` ends no sentence
    # after (the first version read no address here: step 1b, 2026-10-28),
    # and a bracket or a dash after the stop (the review of step 1b)
    for stop in ("By K.", "By p.s.", "for 6 s. 8 d.", "at Westminster, etc.",
                 "By p.s. [6305. ]", "[Ibid.]", "By K.\u2014", "By p.s.-"):
        assert cd.addresses_before(rows(("a", 0, 1, f"{GRANT} {stop} {ADDRESS}"),
                                        ("b", 0, 2, WRIT))) == {"b": (ADDRESS,)}
    assert cd.addresses_before(rows(("a", 0, 1, f"{GRANT} By p.s.-{ADDRESS}"),
                                    ("b", 0, 2, WRIT))) == {"b": (ADDRESS,)}
    # a row before that is only the address gives all of it
    assert cd.addresses_before(rows(("a", 0, 1, f"  {ADDRESS} "),
                                    ("b", 0, 2, WRIT))) == {"b": (ADDRESS,)}
    # no `To` at the first word or after a full stop, no address: a command,
    # a `to` inside a sentence, a word that only begins with the letters, or
    # a `To` after a letter with no stop (`-03343`'s `yearly. f To Thomas`)
    for last in (WRIT, "Grant to the abbot.", "Toft, his manor, is his.",
                 "the sheriff of York.", "f To Thomas de Melchebourn.",
                 "and To the sheriff.", "and, To the sheriff."):
        assert cd.addresses_before(rows(("a", 0, 1, f"{GRANT} {last}"),
                                        ("b", 0, 2, WRIT))) == {}
    # a row of unknown order has no row before, and is no row's
    assert cd.addresses_before(rows(("a", 0, 1, grant),
                                    ("b", 0, None, WRIT))) == {}
    assert cd.addresses_before(rows(("a", 0, None, grant),
                                    ("b", 0, 2, WRIT))) == {}
    assert cd.addresses_before(rows(("a", 0, 1, None),
                                    ("b", 0, 2, WRIT))) == {}


def test_the_writ_read_in_position_is_the_address_and_the_row_at_one_day():
    e = {"leaf": 0, "raw_date_text": "Dec. 20", "entry_text": "T",
         "reign": "edw3", "regnal_year": 14}
    v = {"printed_day": (12, 22)}
    own = {"raw_date_text": "Dec. 22", "entry_date": "1340-12-22"}
    other = {"raw_date_text": "Jan. 3", "entry_date": "1341-01-03"}
    stored = {(0, "Dec. 20", "T"): [{}]}
    assert cd.reparsed(e, v, stored, {(0, "A T"): [own]},
                       address="A") == cd.GIVES_OWN
    assert cd.in_position(0, "T", {(0, "A T"): [own]}, "A") == "A T"
    # without the address, as before
    assert cd.reparsed(e, v, stored, {(0, "A T"): [own]}) == cd.MOVES_NOT
    # the day must be the reader's AND the position act's: the address read
    # with an act the parser dates otherwise is refused, as any act is
    assert cd.reparsed(e, v, stored, {(0, "A T"): [other]},
                       address="A") == cd.GIVES_OTHER
    # held twice in position, it is not one act, and no address is read
    assert cd.reparsed(e, v, stored, {(0, "A T"): [own, own]},
                       address="A") == cd.MOVES_NOT
    assert cd.in_position(0, "T", {(0, "A T"): [own, own]}, "A") == "T"
    # the address and the row, one space between, and on the act's leaf
    assert cd.reparsed(e, v, stored, {(0, "AT"): [own]},
                       address="A") == cd.MOVES_NOT
    assert cd.reparsed(e, v, stored, {(1, "A T"): [own]},
                       address="A") == cd.MOVES_NOT
    # the row's own words, where position holds them once, come first
    assert cd.reparsed(e, v, stored, {(0, "T"): [own], (0, "A T"): [other]},
                       address="A") == cd.GIVES_OWN
    assert cd.in_position(0, "T", {(0, "T"): [own], (0, "A T"): [other]},
                          "A") == "T"
    # and where position holds them alone twice, which of three readings
    # is this row is a guess: refused, though one holds the address too
    # (the review of 2026-10-28)
    twice = {(0, "T"): [own, own], (0, "A T"): [own]}
    assert cd.in_position(0, "T", twice, "A") == "T"
    assert cd.reparsed(e, v, stored, twice, address="A") == cd.MOVES_NOT
    # the parser in Tesseract's order must still read the row as stored
    assert cd.reparsed(e, v, {}, {(0, "A T"): [own]},
                       address="A") == cd.ALIGNS_NOT
    # with the editors' note after it too: address, row and note, one act
    noted = {(0, "Dec. 20", "T N"): [{}]}
    assert cd.reparsed(e, v, noted, {(0, "A T N"): [own]}, "N",
                       address="A") == cd.GIVES_OWN


def test_the_one_run_position_holds_is_the_address():
    """Several runs of the row before's last words may be its address
    (`addresses_before`); each is asked, and only where position holds
    exactly one of them, once, is it the act (step 1b, 2026-10-28; the
    review asked for every run, not the first held)."""
    e = {"leaf": 0, "raw_date_text": "Dec. 20", "entry_text": "T",
         "reign": "edw3", "regnal_year": 14}
    v = {"printed_day": (12, 22)}
    own = {"raw_date_text": "Dec. 22", "entry_date": "1340-12-22"}
    other = {"raw_date_text": "Jan. 3", "entry_date": "1341-01-03"}
    stored = {(0, "Dec. 20", "T"): [{}]}
    # a shorter run held nowhere, so the next is asked
    assert cd.in_position(0, "T", {(0, "B A T"): [own]}, ("A", "B A")
                          ) == "B A T"
    assert cd.reparsed(e, v, stored, {(0, "B A T"): [own]},
                       address=("A", "B A")) == cd.GIVES_OWN
    assert cd.in_position(0, "T", {(0, "A T"): [own]}, ("A", "B A")
                          ) == "A T"
    # two runs held, each once: which is this row would be a guess, so it
    # is refused, the shorter not preferred
    both = {(0, "A T"): [own], (0, "B A T"): [own]}
    assert cd.in_position(0, "T", both, ("A", "B A")) == "T"
    assert cd.reparsed(e, v, stored, both,
                       address=("A", "B A")) == cd.MOVES_NOT
    # one run held twice: refused, the shorter or the longer
    for words in ("A", "B A"):
        twice = {(0, f"{words} T"): [own, own]}
        assert cd.in_position(0, "T", twice, ("A", "B A")) == "T"
        assert cd.reparsed(e, v, stored, twice,
                           address=("A", "B A")) == cd.MOVES_NOT
    # held nowhere, any of them, as without an address
    assert cd.in_position(0, "T", {(0, "C T"): [own]}, ("A", "B A")) == "T"
    # one run handed over alone is that run, not its letters
    assert cd.in_position(0, "T", {(0, "To A. T"): [own]}, "To A.") == (
        "To A. T")
    assert cd.in_position(0, "T", {(0, "T"): [own]}, ("T",)) == "T"


def test_a_writ_takes_its_day_read_with_the_address_after_a_warrant(
        tmp_path):
    """The act before ends with its warrant, `By K.`, and then the writ's
    address: `_sentence_starts` ends no sentence after a word of one
    letter, so the first version read the writ with no address and refused
    it (step 1b, 2026-10-28). Read in printed order the warrant stays the
    grant's, and the writ is the address and the row, one act."""
    text = addressed_page(warrant=" By K.")
    conn = sqlite3.connect(addressed_corpus(
        tmp_path, text, before=f"{GRANT} By K. {ADDRESS}"))
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1,
                           addresses=True)
    cells, left = cd.proposals(conn, got)
    assert cells_of(cells) == {
        ("b", "raw_date_text"): ("Dec. 20", "Jan. 3"),
        ("b", "entry_date"): ("1340-12-20", "1341-01-03"),
        ("b", "month"): ("12", "1"),
        ("b", "year"): ("1340", "1341")}
    assert left[cd.MOVES_NOT] == ["a"]
    assert got["results"][0]["addressed"] == ["b"]
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["b"]["address"] == ADDRESS
    assert named["b"]["position_raw_date_text"] == "Jan. 3"
    # and without the addresses, refused as before
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1,
                           addresses=False)
    cells, left = cd.proposals(conn, got)
    assert cells == [] and left[cd.MOVES_NOT] == ["a", "b"]


def test_without_addresses_is_a_report_and_the_default_writes_them(
        tmp_path, capsys):
    text = addressed_page()
    db = addressed_corpus(tmp_path, text)
    cache = cache_of(tmp_path, text)
    ledger = tmp_path / "days.csv"
    before = digest(db)
    # one survey writes, the one the gate asks: never the one without the
    # addresses, which would leave the gate failing on every addressed act
    # it did not write. The refusal's own words, because `--places` exits
    # 2 with "Nothing written" for a reason of its own on these fixtures
    for mode in ("--apply", "--write-ledger", "--revert", "--places"):
        assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                        "--workers", "1", "--without-addresses", mode]) == 2
        err = capsys.readouterr().err
        assert ("--without-addresses is a report" in err
                and "Nothing written" in err)
    assert digest(db) == before and not ledger.exists()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--without-addresses"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 0 acts the day printed beside them" in out
    assert "address" not in out
    assert digest(db) == before and not ledger.exists()
    # the flag that asked for the addresses is gone, not silently accepted
    with pytest.raises(SystemExit) as e:
        cd.main([db, "--cache", cache, "--workers", "1", "--addresses"])
    assert e.value.code == 2
    capsys.readouterr()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 1 act the day printed beside them" in out
    assert ("        1  of them read with the address the row before ends"
            " with") in out
    assert digest(db) == before and not ledger.exists()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--apply"]) == 0
    assert "wrote 4 cells" in capsys.readouterr().out
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT raw_date_text, entry_date FROM entries"
                        " WHERE slug = 'b'").fetchone() == (
        "Jan. 3", "1341-01-03")
    # no word moves: the address stays in the row before, which keeps its
    # own day
    assert conn.execute("SELECT entry_text, entry_date FROM entries"
                        " WHERE slug = 'a'").fetchone() == (
        f"{GRANT} {ADDRESS}", "1340-12-20")
    conn.close()
    written = ledger.read_bytes()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--apply"]) == 0
    assert "wrote 0 cells" in capsys.readouterr().out
    assert ledger.read_bytes() == written
    # the count is of the acts read with an address, not of every act
    plain = tmp_path / "plain"
    plain.mkdir()
    db = corpus(plain, page())
    assert cd.main([db, "--cache", cache_of(plain, page()), "--ledger",
                    str(tmp_path / "plain.csv"), "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 2 acts the day printed beside them" in out
    assert ("        0  of them read with the address the row before ends"
            " with") in out


def test_the_report_counts_the_addressed_acts_it_would_write(tmp_path,
                                                             capsys):
    """An act read with its address that a later guard refuses is not one
    the pass would write: here the page prints `1342.` over `Jan. 3.`,
    and the writ's regnal year gives 1341. The report counts the acts it
    would write, so 0 (the review of 2026-10-28: a count of every act read
    with an address passed every other test)."""
    text = addressed_page("1342.")
    conn = sqlite3.connect(addressed_corpus(tmp_path, text))
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1,
                           addresses=True)
    cells, left = cd.proposals(conn, got)
    assert got["results"][0]["addressed"] == ["b"]
    assert left[cd.YEAR_UNWITNESSED] == ["b"] and cells == []
    cd.report(got, cells, left)
    assert ("        0  of them read with the address the row before ends"
            " with") in capsys.readouterr().out


def test_the_gate_asks_the_survey_with_the_addresses(tmp_path, monkeypatch):
    """`etl.verify` must fail on a writ the address settles, and pass once
    it is written: the default the gate asks reads the address since the
    write of 2026-10-29, as it reads the notes since 2026-10-26."""
    from etl import verify
    text = addressed_page()
    db = addressed_corpus(tmp_path, text)
    cache = cache_of(tmp_path, text)
    ledger = str(tmp_path / "days.csv")
    status, detail = _gate(db, cache, ledger, monkeypatch)
    assert status == verify.FAIL and detail.startswith("1 acts of the")
    assert "First: b" in detail
    assert cd.main([db, "--cache", cache, "--ledger", ledger,
                    "--workers", "1", "--apply"]) == 0
    status, detail = _gate(db, cache, ledger, monkeypatch)
    assert status == verify.PASS and "all 1 entries" in detail, detail


# ---------------------------------------------------------------------------
# Two refusals the independent review of the address's write found on its
# crops (2026-10-28): a writ whose own words state its date, and a writ whose
# year two printed things refute. Each asks only a writ read with its
# address, so the default path, which the 4 October and 26 October writes
# went through, decides as it did.

def refusal_corpus(acts: list[tuple[str, str]]) -> sqlite3.Connection:
    """acts: (slug, entry_text), each stored at `Dec. 20` 1340."""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " raw_date_text TEXT, entry_date TEXT, month INTEGER, year INTEGER,"
        " entry_text TEXT)")
    conn.executemany(
        "INSERT INTO entries (slug, raw_date_text, entry_date, month, year,"
        " entry_text) VALUES (?, 'Dec. 20', '1340-12-20', 12, 1340, ?)", acts)
    return conn


def refusal_survey(named_acts: list[dict], addressed: list[str]) -> dict:
    for n in named_acts:
        # a dated row whose year does not move (`_year_witnessed`): the
        # page is asked here only by the guards under test
        n.update(printed="Dec. 22", leaf=0, overleaf=0, regnal_year=14,
                 reign="edw3", position_raw_date_text="Dec. 22",
                 entry_date="1340-12-20")
    return {"results": [{"own_changed": [], "unread": [], "noted": [],
                         "addressed": addressed, "named": named_acts}]}


LIKE = ("The like to the justiciary of Ireland for the time being or for the"
        " future, or to him who supplies his place, under date 5 August.")


def test_a_writ_whose_own_words_state_its_date_does_not_take_the_margins():
    """Leaf 25 of CCR 1323-27 prints `July 31. Cowick.` beside a letter, and
    under it `The like to the justiciary of Ireland ..., under date 5
    August.`: read with its address that writ came out one act beside July
    31, a day it was not sent under (`close-ia_cu31924091068977-00086`)."""
    acts = [("u2", LIKE), ("u1", LIKE.replace("under date", "Under date")),
            ("plain", LIKE), ("order", "Order to pay Reginald de Grey.")]
    conn = refusal_corpus(acts)
    got = refusal_survey([named(s) for s, _ in acts], ["u1", "u2", "order"])
    cells, left = cd.proposals(conn, got)
    # refused in the order of their slugs, whatever order the corpus gives
    assert left[cd.OWN_WORDS_DATE] == ["u1", "u2"]
    assert {c["slug"] for c in cells} == {"plain", "order"}
    # a writ read with no address keeps its decision: the words alone are
    # no witness (`Renewed because sealed at another time under date 20
    # March`, beside an act's own day, `-00729`)
    assert ("plain", "1340-12-22") in {(c["slug"], c["new"]) for c in cells
                                       if c["column"] == "entry_date"}


def test_a_writ_whose_year_two_printed_things_refute_is_left():
    """Leaf 323 of CCR 1279-88 heads `13 EDWARD I.` and prints `1284.` over
    `Dec. 6.` and `Dec. 18.`, and the writs' stored regnal year 12 gives
    1283: read with their address the parser in position dates them by the
    head, the page's year agrees with it, and a repair by the stored regnal
    year would write the right day a year out (`-01864`, `-01866`)."""
    named_acts = [
        named("both", in_position=cd.GIVES_OWN_ELSEWHEN, page_agrees=0),
        # the same writ read with no address: decided as before
        named("plain", in_position=cd.GIVES_OWN_ELSEWHEN, page_agrees=0),
        # no year printed above it: one witness, and it is written
        named("nopage", in_position=cd.GIVES_OWN_ELSEWHEN, page_agrees=None),
        # the page alone refutes it, the parser in position does not
        named("pageonly", in_position=cd.GIVES_OWN, page_agrees=0),
        # the parser in position alone refutes it (leaf 87's `18 RICHARD
        # II.`, the page printing the year it keeps)
        named("headonly", in_position=cd.GIVES_OWN_ELSEWHEN, page_agrees=1)]
    conn = refusal_corpus([(n["slug"], "Order to deliver John de Barry.")
                           for n in named_acts])
    got = refusal_survey(named_acts, ["both", "nopage", "pageonly",
                                      "headonly"])
    cells, left = cd.proposals(conn, got)
    assert left[cd.YEAR_REFUTED] == ["both"]
    assert {c["slug"] for c in cells} == {"plain", "nopage", "pageonly",
                                          "headonly"}


# ---------------------------------------------------------------------------
# The place under the address's date (2026-10-30). Where the address fills
# the writ's first line, the row's own first word, `Order`, stands on the
# second, level with the place printed under the date (`Nov. 10.` To Peter
# Gretheved, receiver ... at / `Kennington.` Berwick upon Tweed. Order to
# cause ...: `close-ia_calendarofcloser06grea-03150`). The reader places a
# writ by that word, so `lost_beside` read the place as a lost date and
# refused the writ: 243 writs read with their address, 242 of them printing
# the day level with the address's first line
# (`docs/review/2026-10-30-the-place-under-the-address-date.md`).

LONG_ADDRESS = ("To Reginald de Grey, justice of Chester, and keeper of the"
                " castle there.")


def address_line_page(date_y: int = 480, broken: bool = False) -> str:
    """`page()` with its second act a writ whose address fills its first
    line, at 472, beside `Jan. 3.` at `date_y`, and `Order` on the second
    line, level with `Kennington.`, the place printed under the date. With
    `broken`, a word of the address is hyphenated across its lines
    (`Ches-` / `ter,`), which the parser joins and the page does not."""
    first, second = (("To Reginald de Grey, justice of Ches-",
                      "ter, and keeper of the castle there. Order to pay")
                     if broken else
                     ("To Reginald de Grey, justice of Chester, and keeper",
                      "of the castle there. Order to pay"))
    return tsv([
        (1, 10, 100, "1340."), (1, 10, 140, "Dec. 22."),
        (1, 10, date_y - 40, "1341."), (1, 10, date_y, "Jan. 3."),
        (1, 10, 520, "Kennington."), (1, 10, 740, "Dec. 20."),
        (2, 500, 132, "Grant to William de Kelleseye of the custody"),
        (2, 500, 172, "of the hospital of Saint Leonard, York."),
        (2, 500, 472, first),
        (2, 500, 512, f"{second} Robert Aldeby his"),
        (2, 500, 552, "wages for his service."),
        (2, 500, 732, "Presentation of John Graunger to the church of"),
        (2, 500, 772, "Crundale in the diocese of Canterbury."),
    ])


def survey_address_line(tmp_path, text: str | None = None, **kw):
    text = text or address_line_page()
    conn = sqlite3.connect(addressed_corpus(
        tmp_path, text, before=f"{GRANT} {LONG_ADDRESS}"))
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1, **kw)
    cells, left = cd.proposals(conn, got)
    return got, cells, left


JAN_3 = {("b", "raw_date_text"): ("Dec. 20", "Jan. 3"),
         ("b", "entry_date"): ("1340-12-20", "1341-01-03"),
         ("b", "month"): ("12", "1"),
         ("b", "year"): ("1340", "1341")}


def test_a_writ_whose_address_fills_its_first_line_takes_the_day_beside_it(
        tmp_path):
    # the default since step 4c's write: the survey `--apply` and
    # `etl.verify` ask
    got, cells, left = survey_address_line(tmp_path)
    assert got["address_line"] is True
    assert cells_of(cells) == JAN_3
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    # read with its address, the day level with the address's line, and
    # the place under the date beside the row's own first word
    assert got["results"][0]["addressed"] == ["b"]
    assert named["b"]["address"] == LONG_ADDRESS
    assert (named["b"]["level_at_address"], named["b"]["lost_beside"]) == (1, 1)
    assert not left.get(cd.LOST_BESIDE)


def test_without_the_address_line_the_survey_is_what_it_was(tmp_path):
    """Without the address's line the survey is what it was before step
    4c's write, when the default asked none: `Kennington.` beside `Order`
    reads as a lost date, and the writ is refused."""
    got, cells, left = survey_address_line(tmp_path, address_line=False)
    assert got["address_line"] is False
    assert cells == [] and left[cd.LOST_BESIDE] == ["b"]
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert (named["b"]["level"], named["b"]["level_at_address"]) == (0, 0)


def test_an_address_broken_across_its_lines_is_found_by_its_first_words(
        tmp_path):
    """The parser joins `Ches-` and `ter,`, so the row before ends with
    `Chester,` and the page's words do not: the address is found by its
    first three words, as 13 of the 243 were."""
    page_ = cd.read_page(address_line_page(broken=True), 300)
    assert cd.address_line(page_, WRIT, LONG_ADDRESS) == 472
    # first words standing more than six words before where the address
    # would begin are not its address: `reginald grey justice` begins ten
    # words before `order`, and an address of those three words alone
    # would begin three before it, seven words off
    assert cd.address_line(page_, WRIT, "To Reginald de Grey, justice.") is None
    # nor is one whose words are not on the page
    assert cd.address_line(page_, WRIT, "To Robert de Clifford.") is None
    assert cd.address_line(page_, WRIT, None) is None
    got, cells, left = survey_address_line(
        tmp_path, address_line_page(broken=True), address_line=True)
    assert cells_of(cells) == JAN_3


def test_the_address_stands_before_the_act_s_first_word_though_damaged():
    """`match` finds an act by its words after the first where the first is
    damaged, and the address stands before the first, not the second: an
    address of two words, which the first-three-words rule cannot find,
    shows the difference."""
    stream = [(100, "grant"), (100, "william"), (100, "john"),
              (140, "lamb"), (140, "order"), (140, "pay"), (140, "robert"),
              (180, "aldeby"), (180, "his"), (180, "wages"), (180, "for"),
              (180, "his"), (180, "service")]
    page_ = {"stream": stream, "line": 30}
    damaged = "Ordre to pay Robert Aldeby his wages for his service."
    assert cd.match(page_, damaged) == (140, 8, None)
    assert cd.address_line(page_, damaged, "To John Lamb.") == 100


def test_the_address_line_only_adds_to_the_day_level_with_the_act(tmp_path):
    """A writ whose day is printed level with its own first word is level
    with it, whatever line its address begins on: asked at the address's
    line too, the guard can let a writ through and never hold one back
    that the survey without it proposes."""
    text = tsv([
        (1, 10, 100, "1340."), (1, 10, 440, "1341."), (1, 10, 512, "Jan. 3."),
        (2, 500, 472, "To Reginald de Grey, justice of Chester, and keeper"),
        (2, 500, 512, "of the castle there. Order to pay Robert Aldeby his"),
        (2, 500, 552, "wages for his service.")])
    v = cd.day_verdict([cd.read_page(text, 300), None], WRIT, "Dec. 20",
                       LONG_ADDRESS)
    assert v["printed_day"] == (1, 3)
    assert (v["level"], v["level_at_address"]) == (True, False)


def test_a_day_printed_above_the_address_is_not_level_with_it(tmp_path):
    """A writ whose own date Tesseract lost takes the day printed above it,
    and the place under the lost date stands beside `Order`: the guard asks
    the day to be level with the address's line, within half a line, and
    `Jan. 3.` printed 42 px above it (1.4 lines) is not."""
    got, cells, left = survey_address_line(
        tmp_path, address_line_page(date_y=430), address_line=True)
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert got["results"][0]["addressed"] == ["b"]
    assert named["b"]["level_at_address"] == 0
    assert cells == [] and left[cd.LOST_BESIDE] == ["b"]


def test_without_the_address_line_is_a_report_and_the_default_writes_it(
        tmp_path, capsys):
    """`etl.verify` asks the default survey, so one survey writes, the one
    the gate asks: never the one without the address's line, which would
    leave the gate failing on every writ level with its address it did not
    write."""
    text = address_line_page()
    db = addressed_corpus(tmp_path, text, before=f"{GRANT} {LONG_ADDRESS}")
    cache = cache_of(tmp_path, text)
    ledger = tmp_path / "days.csv"
    before = digest(db)
    for mode in ("--apply", "--write-ledger", "--revert", "--places"):
        assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                        "--workers", "1", "--without-address-line",
                        mode]) == 2, mode
        err = capsys.readouterr().err
        assert ("--without-address-line is a report" in err
                and "Nothing written" in err)
    assert digest(db) == before and not ledger.exists()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--without-address-line"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 0 acts the day printed beside them" in out
    assert "their address's first line" not in out
    assert digest(db) == before and not ledger.exists()
    # the flag that asked for the address's line is gone, not silently
    # accepted
    with pytest.raises(SystemExit) as e:
        cd.main([db, "--cache", cache, "--workers", "1", "--address-line"])
    assert e.value.code == 2
    capsys.readouterr()
    # without the addresses there is no address to ask, and the report
    # says nothing of one
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--without-addresses"]) == 0
    assert "address" not in capsys.readouterr().out
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 1 act the day printed beside them" in out
    assert ("        1  of them level with their day at their address's"
            " first line") in out
    assert digest(db) == before and not ledger.exists()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--apply"]) == 0
    assert "wrote 4 cells" in capsys.readouterr().out
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT raw_date_text, entry_date FROM entries"
                        " WHERE slug = 'b'").fetchone() == (
        "Jan. 3", "1341-01-03")
    conn.close()
    written = ledger.read_bytes()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--apply"]) == 0
    assert "wrote 0 cells" in capsys.readouterr().out
    assert ledger.read_bytes() == written


def test_the_gate_asks_the_survey_with_the_address_line(tmp_path,
                                                         monkeypatch):
    """`etl.verify` must fail on a writ whose day is level with its
    address's first line, and pass once it is written: the default the
    gate asks asks the address's line since step 4c's write."""
    from etl import verify
    text = address_line_page()
    db = addressed_corpus(tmp_path, text, before=f"{GRANT} {LONG_ADDRESS}")
    cache = cache_of(tmp_path, text)
    ledger = str(tmp_path / "days.csv")
    status, detail = _gate(db, cache, ledger, monkeypatch)
    assert status == verify.FAIL and detail.startswith("1 acts of the")
    assert "First: b" in detail
    assert cd.main([db, "--cache", cache, "--ledger", ledger,
                    "--workers", "1", "--apply"]) == 0
    status, detail = _gate(db, cache, ledger, monkeypatch)
    assert status == verify.PASS and "all 1 entries" in detail, detail


# --- the act breaks the scan hides (step 6 of the address item) ------------
#
# Of the 142 writs still read with no address after step 4c's write, 132
# hold their address after a `To` that follows no stop or bracket: a recto
# running head ending in its page number, a membrane note, a comma, colon or
# semicolon read for the stop, a one-letter warrant whose stop was lost, `)`
# for `]`; and 3 more open with `Jo` or `Tu`
# (`docs/review/2026-11-02-the-address-leftovers-classed.md` §2, §3).
# `--wide-breaks` reads them, a report only.

def _rows(*spec):
    return [{"slug": s, "leaf": leaf, "entry_order": o, "entry_text": w}
            for s, leaf, o, w in spec]


# each hidden break as the 132's rows before end, and the address after it
HIDDEN = (
    f"{GRANT[:-1]}. Parr I. 35 {ADDRESS}",       # a recto head's page number
    f"{GRANT[:-1]}. 233 Membrane 6d {ADDRESS}",  # a membrane note
    f"{GRANT[:-1]}. 879 Schedule {ADDRESS}",     # a schedule note
    f"{GRANT[:-1]}, {ADDRESS}",                  # a comma for the stop
    f"{GRANT} : {ADDRESS}",                      # a colon after it
    f"{GRANT[:-1]}; {ADDRESS}",                  # a semicolon for it
    f"{GRANT} By C {ADDRESS}",                   # a warrant's stop lost
    f"{GRANT} By. K {ADDRESS}",
    f"{GRANT} By Ke {ADDRESS}",
    f"{GRANT} [Parl. Writs.) {ADDRESS}",         # `)` read for `]`
)


def test_the_wide_breaks_read_the_address_after_a_break_the_scan_hides():
    for before in HIDDEN:
        spec = (("a", 0, 1, before), ("b", 0, 2, WRIT))
        assert cd.addresses_before(_rows(*spec)) == {}, before
        assert cd.addresses_before(_rows(*spec), wide=True) == {
            "b": (ADDRESS,)}, before
    # a `To` read `Jo` (the book's broken T) or `Tu`, after a stop: the run
    # is given as read, which is how position holds it
    for to in ("Jo", "Tu"):
        run = f"{to} {ADDRESS[3:]}"
        spec = (("a", 0, 1, f"{GRANT} {run}"), ("b", 0, 2, WRIT))
        assert cd.addresses_before(_rows(*spec)) == {}
        assert cd.addresses_before(_rows(*spec), wide=True) == {"b": (run,)}


def test_the_wide_breaks_take_no_to_after_a_word():
    # the other marks the OCR left are any word, and a `to` inside a
    # sentence, a word that only begins with the letters, a `Jo` that is a
    # name, a warrant of two capitals, a number with no space after it
    for last in (f"{GRANT[:-1]} aj {ADDRESS}", f"{GRANT[:-1]} was {ADDRESS}",
                 f"{GRANT[:-1]} and To the sheriff.", "Grant to the abbot.",
                 f"{GRANT[:-1]}, Toft is his.", f"{GRANT[:-1]}, Joan de Bohun.",
                 f"{GRANT} By KC {ADDRESS}", f"{GRANT[:-1]} 35{ADDRESS}",
                 f"{GRANT[:-1]}, Jo. de Bohun."):
        assert cd.addresses_before(_rows(("a", 0, 1, last), ("b", 0, 2, WRIT)),
                                   wide=True) == {}, last


def test_the_wide_breaks_keep_the_bare_test_bounded():
    # a run after a hidden break is an address only by the bounded test:
    # a recognisance (`acknowledges`), a licence or an enrolment is an act
    for act in ("Michael de Meledon acknowledges that he owes 10 marks.",
                "Licence for him to enfeoff.", "Their enrolment is made.",
                "He is licensed."):
        spec = (("a", 0, 1, f"{GRANT[:-1]}, To brother W. de Wynterburn. {act}"),
                ("b", 0, 2, WRIT))
        assert cd.addresses_before(_rows(*spec), wide=True) == {}, act
        # the Jo/Tu run is asked as the To it is, by the same test
        spec = (("a", 0, 1, f"{GRANT} Jo brother W. de Wynterburn. {act}"),
                ("b", 0, 2, WRIT))
        assert cd.addresses_before(_rows(*spec), wide=True) == {}, act


def test_the_wide_breaks_take_an_address_of_one_sentence_only():
    # after a hidden break nothing printed says the act before has ended,
    # so a run of two sentences is a whole writ no command word marks, not
    # an address (step 5's A7: `To S. archbishop of Canterbury. Summons to
    # attend a parliament ...`, 96 words, which position joins to the row)
    writ = ("To S. archbishop of Canterbury. Summons to attend a parliament"
            " at Westminster.")
    spec = (("a", 0, 1, f"{GRANT[:-1]}, {writ}"), ("b", 0, 2, WRIT))
    assert cd.addresses_before(_rows(*spec), wide=True) == {}
    # one sentence, however long or abbreviated, is an address
    long = ("To the sheriffs of York, Lincoln, Norhampton and Leycester for"
            " the time being, and to W. de Ros.")
    spec = (("a", 0, 1, f"{GRANT[:-1]}, {long}"), ("b", 0, 2, WRIT))
    assert cd.addresses_before(_rows(*spec), wide=True) == {"b": (long,)}
    # and after a stop the default's run of two sentences stays the
    # default's: the page prints where the act before ends
    spec = (("a", 0, 1, f"{GRANT} {writ}"), ("b", 0, 2, WRIT))
    assert cd.addresses_before(_rows(*spec)) == cd.addresses_before(
        _rows(*spec), wide=True) == {"b": (writ,)}


def test_the_wide_breaks_keep_every_run_the_default_gives():
    # the default's runs come back as the default gives them, the shortest
    # first, its own bare test and all: a run after a stop holding
    # `acknowledges` is the default's (`-01965`, step 1b's 535), and stays
    held = f"To X. Michael acknowledges that he owes. {ADDRESS}"
    for before in (f"{GRANT} {held}", f"{GRANT} To the sheriff of York. "
                   f"{ADDRESS}", f"{GRANT[:-1]}, To the sheriff of York. "
                   f"{ADDRESS}"):
        spec = (("a", 0, 1, before), ("b", 0, 2, WRIT))
        plain = cd.addresses_before(_rows(*spec))
        wide = cd.addresses_before(_rows(*spec), wide=True)
        assert set(plain.get("b", ())) <= set(wide["b"]), before
        assert list(wide["b"]) == sorted(wide["b"], key=len)
    assert cd.addresses_before(_rows(("a", 0, 1, f"{GRANT} {held}"),
                                     ("b", 0, 2, WRIT)), wide=True) == {
        "b": (ADDRESS, held)}
    # a hidden break before a run the default gives adds the longer run
    # where it is one sentence, and not where it is two
    assert cd.addresses_before(_rows(
        ("a", 0, 1, f"{GRANT[:-1]}, To the sheriff of York, {ADDRESS}"),
        ("b", 0, 2, WRIT)), wide=True) == {"b": (
            ADDRESS, f"To the sheriff of York, {ADDRESS}")}
    assert cd.addresses_before(_rows(
        ("a", 0, 1, f"{GRANT[:-1]}, To the sheriff of York. {ADDRESS}"),
        ("b", 0, 2, WRIT)), wide=True) == {"b": (ADDRESS,)}


def survey_comma(tmp_path, name="corpus", **kw):
    """`addressed_page` with the grant above the writ ending in a comma
    where the scan prints its stop (A2: `-00060`'s line): the parser in
    Tesseract's order leaves the address on the grant's row, after a
    comma."""
    text = addressed_page()
    assert text.count("\tYork.\n") == 1   # one word a line in the TSV
    text = text.replace("\tYork.\n", "\tYork,\n")
    where = tmp_path / name
    where.mkdir()
    db = addressed_corpus(where, text, before=f"{GRANT[:-1]}, {ADDRESS}")
    conn = sqlite3.connect(db)
    got = cd.survey_corpus(conn, cache_of(where, text), workers=1, **kw)
    cells, left = cd.proposals(conn, got)
    return got, cells, left, db, text


def test_a_writ_takes_its_day_read_with_an_address_after_a_comma(tmp_path,
                                                                  capsys):
    # without the wide breaks no address after a comma is read: refused, as
    # on the corpus before step 7's write
    got, cells, left, _, _ = survey_comma(tmp_path, wide_breaks=False)
    assert got["wide_breaks"] is False and cells == []
    assert "b" in left[cd.MOVES_NOT]
    assert got["results"][0]["addressed"] == []
    assert got["results"][0]["widened"] == []
    # by default, since step 7's write, it is read with its address at the
    # day beside it
    got, cells, left, _, _ = survey_comma(tmp_path, "wide")
    assert got["wide_breaks"] is True
    assert cells_of(cells) == {
        ("b", "raw_date_text"): ("Dec. 20", "Jan. 3"),
        ("b", "entry_date"): ("1340-12-20", "1341-01-03"),
        ("b", "month"): ("12", "1"),
        ("b", "year"): ("1340", "1341")}
    assert got["results"][0]["addressed"] == ["b"]
    assert got["results"][0]["widened"] == ["b"]
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["b"]["address"] == ADDRESS
    cd.report(got, cells, left)
    assert ("        1  of them read with an address after an act break the"
            " scan hides") in capsys.readouterr().out


def test_an_address_the_default_reads_is_not_counted_as_widened(tmp_path):
    # the default's own address, after a stop, read with the wide breaks
    # too: the same cells, and not named as an address only they read
    text = addressed_page()
    conn = sqlite3.connect(addressed_corpus(tmp_path, text))
    plain = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1,
                             wide_breaks=False)
    wide = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1)
    assert cells_of(cd.proposals(conn, wide)[0]) == cells_of(
        cd.proposals(conn, plain)[0]) != {}
    assert wide["results"][0]["addressed"] == ["b"]
    assert wide["results"][0]["widened"] == []


HELD_HEAD = "slug,printed,read,status,decided_by,why\n"


def test_a_day_the_scan_refutes_is_held_back(tmp_path):
    """`collapsed_day_held.csv`: an act whose scan, read, prints another day
    than the one Tesseract read is refused (`SCAN_REFUTES`) at any status
    but `rejected` or `withdrawn`, and a row of another act, or no file,
    holds nothing back (step 7 of the address item: `close-ia_calendarof
    closer08grea-00094` prints the bold `March 13.`, read `18`)."""
    got, cells, _, db, _ = survey_comma(tmp_path, wide_breaks=True)
    assert {c["slug"] for c in cells} == {"b"}
    conn = sqlite3.connect(db)
    held = tmp_path / "held.csv"
    for status in ("proposed", "confirmed", "acted", ""):
        held.write_text(f"{HELD_HEAD}b,Jan. 8.,Jan. 3,{status},a reader,"
                        "the scan prints another day\n")
        refused, left = cd.proposals(conn, got, held=str(held))
        assert refused == [] and left[cd.SCAN_REFUTES] == ["b"], status
    for status in ("rejected", "withdrawn"):
        held.write_text(f"{HELD_HEAD}b,Jan. 8.,Jan. 3,{status},a reader,"
                        "released\n")
        again, left = cd.proposals(conn, got, held=str(held))
        assert cells_of(again) == cells_of(cells), status
        assert cd.SCAN_REFUTES not in left, status
    held.write_text(f"{HELD_HEAD}z,Jan. 8.,Jan. 3,proposed,a reader,x\n")
    assert cells_of(cd.proposals(conn, got, held=str(held))[0]) == cells_of(
        cells)
    conn.close()
    # asked last: an act another guard refuses is named by that guard
    got, cells, _, db, _ = survey_comma(tmp_path, "narrow", wide_breaks=False)
    held.write_text(f"{HELD_HEAD}b,Jan. 8.,Jan. 3,proposed,a reader,x\n")
    conn = sqlite3.connect(db)
    refused, left = cd.proposals(conn, got, held=str(held))
    conn.close()
    assert refused == [] and "b" in left[cd.MOVES_NOT]
    assert cd.SCAN_REFUTES not in left


def test_a_held_ledger_it_cannot_read_holds_nothing_back_silently(
        tmp_path, capsys, monkeypatch):
    """The review of step 7a: read as empty, a held ledger that is missing,
    or saved by a spreadsheet with a BOM and capitalised headers, would let
    `-00094`'s March 18 through, and the gate would pass over it. A BOM and
    headers in any case are read; no file, or no `slug` or `status`, is
    refused, by `--apply` and the gate alike."""
    from etl import verify
    got, cells, _, db, text = survey_comma(tmp_path, wide_breaks=True)
    conn = sqlite3.connect(db)
    held = tmp_path / "held.csv"
    held.write_text("\ufeffSlug,Printed,Read,Status,Decided_By,Why\n"
                    "b,Jan. 8.,Jan. 3,Proposed,a reader,x\n",
                    encoding="utf-8")
    refused, left = cd.proposals(conn, got, held=str(held))
    assert refused == [] and left[cd.SCAN_REFUTES] == ["b"]
    for body in ("slug,why\nb,x\n", "", "status,why\nproposed,x\n"):
        held.write_text(body)
        with pytest.raises(cd.HeldUnreadable):
            cd.proposals(conn, got, held=str(held))
    with pytest.raises(cd.HeldUnreadable):
        cd.proposals(conn, got, held=str(tmp_path / "no.csv"))
    conn.close()
    monkeypatch.setattr(cd, "HELD", str(tmp_path / "no.csv"))
    ledger = tmp_path / "days.csv"
    before = digest(db)
    assert cd.main([db, "--cache", cache_of(tmp_path / "corpus", text),
                    "--ledger", str(ledger), "--workers", "1",
                    "--apply"]) == 2
    assert "NO ANSWER" in capsys.readouterr().err
    assert digest(db) == before and not ledger.exists()
    monkeypatch.setattr(cd, "survey_corpus", lambda *a, **k: got)
    monkeypatch.setattr(cd, "LEDGER", str(ledger))
    rc = sqlite3.connect(db)
    rc.row_factory = sqlite3.Row
    ck = verify.Checks()
    verify.check_no_act_carries_another_acts_day_its_page_settles(rc, ck)
    rc.close()
    assert [r[0] for r in ck.results] == [verify.FAIL], ck.results


def test_the_held_ledger_is_asked_by_default(tmp_path, monkeypatch):
    """`proposals` asks `HELD` when no ledger is named, which is what
    `--apply` and `etl.verify`'s day gate call, and the tracked ledger holds
    the bold 3 back."""
    assert "close-ia_calendarofcloser08grea-00094" in cd.scan_refuted()
    got, cells, _, db, _ = survey_comma(tmp_path, wide_breaks=True)
    held = tmp_path / "held.csv"
    held.write_text(f"{HELD_HEAD}b,Jan. 8.,Jan. 3,proposed,a reader,x\n")
    monkeypatch.setattr(cd, "HELD", str(held))
    conn = sqlite3.connect(db)
    refused, left = cd.proposals(conn, got)
    conn.close()
    assert refused == [] and left[cd.SCAN_REFUTES] == ["b"]


def test_without_wide_breaks_is_a_report_and_the_default_reads_them(
        tmp_path, capsys):
    """`etl.verify` asks the default survey, which reads an address after an
    act break the scan hides since step 7's write, so one survey writes, the
    one the gate asks: never the one without the wide breaks."""
    _, _, _, db, text = survey_comma(tmp_path)
    cache = cache_of(tmp_path, text)
    ledger = tmp_path / "days.csv"
    before = digest(db)
    for mode in (["--apply"], ["--write-ledger"], ["--revert"], ["--places"]):
        assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                        "--workers", "1", "--without-wide-breaks",
                        *mode]) == 2, mode
        err = capsys.readouterr().err
        assert ("--without-wide-breaks is a report" in err
                and "Nothing written" in err)
    assert digest(db) == before and not ledger.exists()
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1", "--without-wide-breaks"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 0 acts the day printed beside them" in out
    assert "the scan hides" not in out
    assert cd.main([db, "--cache", cache, "--ledger", str(ledger),
                    "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert "this pass gives 1 act the day printed beside them" in out
    assert "after an act break the scan hides" in out
    assert digest(db) == before and not ledger.exists()
    # the opt-in it replaced is gone, and argparse says so
    with pytest.raises(SystemExit) as e:
        cd.main([db, "--cache", cache, "--wide-breaks"])
    assert e.value.code == 2
    assert digest(db) == before and not ledger.exists()
