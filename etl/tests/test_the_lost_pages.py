"""The acts of the lost pages (`etl.lostpages`): eleven pages the Archive
served as its outage page when three calendars were read, read again, and
68 acts on them no reading the corpus holds. These pin what the pass may add
and what refuses it: a page whose bytes are not the ledger's, a row the two
parses read otherwise that is no act before a lost leaf, a date its page's
year or its scan does not vouch for, and a held tail asked of any row but
the one before the gap."""
import csv
import os
import sqlite3

import pytest

from etl import lostpages as lp


def _tsv(text: str) -> str:
    return "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n" + text


def _ledger_row(**kw):
    row = {f: "" for f in lp.LEDGER_FIELDS}
    row.update({"identifier": "vol", "leaf": "3", "reign": "ric2",
                "layout": "calendar", "status": "proposed"})
    row.update(kw)
    return row


def test_a_page_is_read_only_where_its_bytes_are_the_ledgers(tmp_path):
    good = tmp_path / "vol_leaf3.tsv"
    good.write_text(_tsv(""), encoding="utf-8")
    other = tmp_path / "vol_leaf4.tsv"
    other.write_text(_tsv(""), encoding="utf-8")
    rows = [_ledger_row(leaf="3", tsv_sha256=lp.sha256(str(good))),
            _ledger_row(leaf="4", tsv_sha256="0" * 64),
            _ledger_row(leaf="5", tsv_sha256="0" * 64),
            _ledger_row(leaf="3", identifier="vol2", status="rejected",
                        tsv_sha256="0" * 64)]
    laid, refused = lp.laid_pages(rows, str(tmp_path))
    assert list(laid) == [("vol", 3)]
    why = {(i, leaf): w for i, leaf, w in refused}
    assert "SHA-256" in why[("vol", 4)]
    assert "missing" in why[("vol", 5)]
    assert "rejected" in why[("vol2", 3)]


def test_a_ledger_whose_columns_moved_is_refused(tmp_path):
    path = tmp_path / "lost.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([c if c != "tsv_sha256" else "sha" for c in lp.LEDGER_FIELDS])
    with pytest.raises(lp.LostPagesError):
        lp.read_csv(str(path), lp.LEDGER_FIELDS)
    with pytest.raises(lp.LostPagesError):
        lp.read_csv(str(tmp_path / "none.csv"), lp.LEDGER_FIELDS)


def test_the_tracked_ledgers_carry_their_columns():
    for path, fields in ((lp.LEDGER, lp.LEDGER_FIELDS),
                         (lp.DAYS, lp.DAY_FIELDS)):
        rows = lp.read_csv(path, fields)
        assert rows, path
    pages = lp.read_csv(lp.LEDGER, lp.LEDGER_FIELDS)
    assert len(pages) == 11
    assert {r["identifier"] for r in pages} == {
        "calendarpatentr02offigoog", "calendarpatentr00blacgoog",
        "cu31924011387804"}
    assert all(len(r["tsv_sha256"]) == 64 for r in pages)


def test_the_copied_pages_are_the_ledgers_where_they_are_here():
    if not os.path.isdir(lp.PAGES):
        pytest.skip(f"{lp.PAGES} is not on this machine")
    laid, refused = lp.laid_pages(lp.read_csv(lp.LEDGER, lp.LEDGER_FIELDS),
                                  lp.PAGES)
    assert refused == []
    assert len(laid) == 11


def test_an_act_that_opens_a_stored_row_is_that_row_again():
    short = "Pardon to Adam de Hull for the death of John Smyth."
    window = ["Grant to John de Wyke of the keeping of the castle of"
              " Rochester " + "x" * 200, short]
    assert lp.opens_a_stored_row(window[0] + " and more", window)
    # a short stored row read again with more or less of its end is that row
    assert lp.opens_a_stored_row(short + " By K.", window)
    assert lp.opens_a_stored_row(short[:45], window)
    # under MIN_OPENING characters in common is no witness either way
    assert not lp.opens_a_stored_row("Pardon to Adam de Hull", window)
    assert not lp.opens_a_stored_row("The like to Thomas Balsham, trumpour.",
                                     ["The like to the same."])
    assert not lp.opens_a_stored_row(
        "Grant to Gilbert Stakford, trumpour " + "y" * 200, window)


def test_the_opening_is_asked_only_of_the_rows_of_its_gap():
    stored = [{"leaf": 10, "entry_text": "Vacated by surrender and nothing was done."},
              {"leaf": 11, "entry_text": "Grant to the prior of Montacute."},
              {"leaf": 13, "entry_text": "Licence to the abbot of Selby."},
              {"leaf": 20, "entry_text": "Pardon to Adam."}]
    assert lp.gap_window(stored, 12) == ["Grant to the prior of Montacute.",
                                         "Licence to the abbot of Selby."]
    assert lp.gap_window(stored, 11) == ["Grant to the prior of Montacute.",
                                         "Licence to the abbot of Selby."]
    # a formula printed on a lost page is new though a far leaf holds it
    assert not lp.opens_a_stored_row(
        "Vacated by surrender and nothing was done.", lp.gap_window(stored, 12))


def _row(**kw):
    row = {"leaf": 5, "raw_date_text": "Nov. 14", "entry_date": "1387-11-14",
           "year": 1387, "page_year": 1387, "entry_text": "An act."}
    row.update(kw)
    return row


def test_a_date_is_written_only_where_its_page_prints_its_year():
    assert lp.date_verdict(_row(), "calendar", None, {}) == (
        True, "its page prints 1387")
    dated, why = lp.date_verdict(
        _row(entry_date="1384-02-14", year=1384, page_year=1388,
             raw_date_text="Feb. 14"), "calendar", None, {})
    assert not dated and "1388" in why and "1384" in why
    dated, why = lp.date_verdict(_row(page_year=None), "calendar", None, {})
    assert not dated and "no year read" in why
    # the parser read no page year, and the page was read on its scan
    assert lp.date_verdict(_row(page_year=None), "calendar", 1387, {})[0]
    assert not lp.date_verdict(_row(page_year=None), "calendar", 1386, {})[0]
    assert not lp.date_verdict(_row(entry_date=None), "calendar", 1387, {})[0]


def test_a_day_ending_in_3_or_8_waits_for_its_scan():
    row = _row(raw_date_text="Nov. 18", entry_date="1387-11-18")
    dated, why = lp.date_verdict(row, "calendar", None, {})
    assert not dated and "not read" in why
    seen = {"status": "confirmed", "printed": "Nov. 18", "y": "100"}
    assert lp.date_verdict(row, "calendar", None,
                           {(5, "Nov. 18"): [seen]})[0]
    dated, why = lp.date_verdict(
        row, "calendar", None,
        {(5, "Nov. 18"): [seen, {"status": "unsettled", "printed": "",
                                 "y": "200"}]})
    assert not dated and "settled" in why
    dated, why = lp.date_verdict(
        row, "calendar", None,
        {(5, "Nov. 18"): [{"status": "confirmed", "printed": "Nov. 13",
                           "y": "100"}]})
    assert not dated and "Nov. 13" in why
    # every reading is asked, not the first alone
    dated, why = lp.date_verdict(
        row, "calendar", None,
        {(5, "Nov. 18"): [seen, {"status": "confirmed", "printed": "Nov. 13",
                                 "y": "200"}]}, printed=2)
    assert not dated and "Nov. 13" in why
    # a day ending in another digit needs no reading; one ending in 3 does
    assert lp.date_verdict(_row(raw_date_text="Nov. 14"), "calendar", None,
                           {})[0]
    assert not lp.date_verdict(_row(raw_date_text="Nov. 23",
                                    entry_date="1387-11-23"),
                               "calendar", None, {})[0]


def test_a_reading_of_any_day_refutes_the_date_it_does_not_print():
    """Leaf 423 (page 414) is heavily inked: Tesseract read the Lyndale
    ratification's `March 20.` as `March 29.`, and the Swetenham grant
    below it, split from the same entry, carries that date too. A day
    ending in 9 needs no reading, but one recorded refutes it."""
    row = _row(leaf=423, raw_date_text="March 29", entry_date="1388-03-29",
               year=1388, page_year=1388)
    assert lp.date_verdict(row, "calendar", None, {})[0]
    misread = {"status": "confirmed", "printed": "March 20", "y": "1582"}
    dated, why = lp.date_verdict(row, "calendar", None,
                                 {(423, "March 29"): [misread]})
    assert not dated and "March 20" in why and "March 29" in why
    # two rows split from one entry carry one date text, each beside its
    # own printed day: the refusal names every day the scan prints for it
    own = {"status": "confirmed", "printed": "March 23", "y": "3315"}
    dated, why = lp.date_verdict(row, "calendar", None,
                                 {(423, "March 29"): [misread, own]})
    assert not dated and "'March 20', 'March 23'" in why
    # a reading that could not settle such a day holds it back too
    dated, why = lp.date_verdict(
        row, "calendar", None,
        {(423, "March 29"): [{"status": "unsettled", "printed": "",
                              "y": "1582"}]})
    assert not dated and "settled" in why
    # one that agrees leaves it dated, and asks no other place
    agrees = dict(misread, printed="March 29")
    assert lp.date_verdict(row, "calendar", None,
                           {(423, "March 29"): [agrees]}, printed=2)[0]
    # a reading of another leaf or another date text says nothing of it
    assert lp.date_verdict(row, "calendar", None,
                           {(422, "March 29"): [misread],
                            (423, "March 20"): [misread]})[0]


def test_one_reading_cannot_vouch_for_another_printed_date():
    row = _row(raw_date_text="Nov. 28", entry_date="1387-11-28")
    one = {"status": "confirmed", "printed": "Nov. 28", "y": "3298"}
    dated, why = lp.date_verdict(row, "calendar", None,
                                 {(5, "Nov. 28"): [one]}, printed=2)
    assert not dated and "1 of the 2" in why
    # the same place read twice is still one place
    dated, why = lp.date_verdict(row, "calendar", None,
                                 {(5, "Nov. 28"): [one, dict(one)]}, printed=2)
    assert not dated
    two = dict(one, y="3923")
    assert lp.date_verdict(row, "calendar", None,
                           {(5, "Nov. 28"): [one, two]}, printed=2)[0]


def test_the_page_year_the_parser_read_comes_before_the_ledgers():
    assert lp.date_verdict(_row(), "calendar", 1386, {})[0]
    assert not lp.date_verdict(_row(page_year=1386), "calendar", 1387, {})[0]


def test_an_inquisition_keeps_the_date_its_writ_gives():
    assert lp.date_verdict(_row(page_year=None, raw_date_text="28 July"),
                           "ipm", None, {}) == (
        True, "the date its own writ gives")
    assert not lp.date_verdict(_row(entry_date=None), "ipm", None, {})[0]


def test_a_held_tail_is_the_stored_rows_end_in_its_own_characters():
    own = "Mandate to the sheriff to expel Francis, prior thereof, and  "
    tail = ("licence, until he had before the king in Chancery the warrant"
            " for his passage. By K.")
    act = "Appointment of John Mortymer, searcher, none to go abroad without the king's " + tail
    stored = own + tail
    slug, start, end, chars = lp.held_tail(act, [("s-1", stored)])
    assert slug == "s-1" and stored[start:end] == tail
    assert chars == len(tail) and end == len(stored)
    # a formula ending is no tail
    assert lp.held_tail("Grant to Adam. By p.s.", [("s-2", "Pardon. By p.s.")]) is None


def test_a_held_tail_maps_collapsed_spaces_back_to_the_stored_text():
    tail = "and paid, to be expended  upon her maintenance\nwithout account. By C."
    stored = "Commission to certify. - By C. " + tail
    act = "Grant reciting letters patent to Robert de Veer; the profits are to be from time to time " + " ".join(tail.split())
    slug, start, end, chars = lp.held_tail(act, [("s", stored)])
    assert stored[start:] == tail


def test_acts_split_from_one_entry_reach_the_next_later_leaf():
    rows = [{"leaf": 1, "raw_date_text": "", "entry_text": "a"},
            {"leaf": 4, "raw_date_text": "", "entry_text": "b"},
            {"leaf": 4, "raw_date_text": "", "entry_text": "c"},
            {"leaf": 7, "raw_date_text": "", "entry_text": "d"},
            {"leaf": 7, "raw_date_text": "", "entry_text": "e"}]
    got = lp.reaches(rows, 20)
    assert got[lp.key(rows[0])] == {1, 2, 3, 4}
    assert got[lp.key(rows[1])] == got[lp.key(rows[2])] == {4, 5, 6, 7}
    # the last entry of a volume runs to its last leaf (blacgoog's catalogue)
    assert got[lp.key(rows[4])] == set(range(7, 21))


def test_only_the_end_of_a_leaf_is_its_continuation():
    rows = [{"leaf": 9, "raw_date_text": "", "entry_text": t}
            for t in ("a", "b", "c")]
    moved = {lp.key(rows[0]), lp.key(rows[2])}
    assert lp.trailing(rows, moved, 9) == {lp.key(rows[2])}


# -- the survey of one volume, its parses stood in for ------------------------

def _corpus(tmp_path, stored):
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
        " slug TEXT, leaf INTEGER, entry_order INTEGER, entry_text TEXT,"
        " source TEXT);"
        "INSERT INTO volumes VALUES (1, 'patent/ia_vol');")
    for i, (leaf, text) in enumerate(stored, 1):
        conn.execute("INSERT INTO entries (volume_id, slug, leaf, entry_order,"
                     " entry_text, source) VALUES (1, ?, ?, ?, ?, 'ia')",
                     (f"patent-ia_vol-{i:05d}", leaf, i, text))
    conn.commit()
    return conn


def _act(leaf, text, date="Nov. 14", iso="1387-11-14", year=1387, page_year=1387):
    return {"leaf": leaf, "raw_date_text": date, "entry_date": iso,
            "year": year, "page_year": page_year, "entry_text": text,
            "page_number": leaf - 9, "regnal_year": 11}


BEFORE_OWN = ("Grant to the prior of Montacute of the keeping of the alien"
              " priory of St Michael's Mount, during the war with France,"
              " rendering yearly at the exchequer as much as the prior was"
              " wont to render in time of peace, and ")
TAIL = "licence, until he had before the king the warrant for his passage. By K."
LOST_LAST = "Appointment of John Mortymer, searcher in the port of Herewyche, none to go abroad without the king's " + TAIL


def _survey(monkeypatch, tmp_path, A, B, stored, fallback=frozenset()):
    conn = _corpus(tmp_path, stored)
    monkeypatch.setattr(lp, "volume_pages",
                        lambda ident, cache, overlay: [([], None, L) for L in range(20)]
                        if not overlay else [([], None, L) for L in range(20)] + [("B", None, None)])
    monkeypatch.setattr(lp, "parse", lambda ident, reign, layout, pages:
                        B if pages and pages[-1][0] == "B" else A)
    monkeypatch.setattr(lp, "fallback_moved", lambda a, b: set(fallback))
    return lp.survey_volume(conn, "vol", "ric2", "calendar", {12: "tsv"},
                            {}, {}, "cache")


def test_a_volume_adds_its_new_acts_between_the_rows_either_side(monkeypatch, tmp_path):
    formula = " of 12d. a day, for life, at the exchequer, in lieu of a like grant surrendered."
    stored = [(10, "Pardon to Adam de Hull for the death of John." + formula),
              (11, BEFORE_OWN + TAIL),
              (13, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(10, stored[0][1]), _act(11, BEFORE_OWN + TAIL), _act(13, stored[2][1])]
    B = [_act(10, stored[0][1]), _act(11, BEFORE_OWN + "the end printed on the lost page."),
         _act(12, "Grant to Gilbert Stakford, trumpour" + formula),
         _act(12, LOST_LAST, date="Nov. 18", iso="1387-11-18"),
         _act(13, stored[2][1])]
    got = _survey(monkeypatch, tmp_path, A, B, stored)
    assert not got["refused"] and got["unexplained"] == []
    new = got["new"]
    assert [a["slug"] for a in new] == ["patent-ia_vol-00002a", "patent-ia_vol-00002b"]
    assert [a["entry_order"] for a in new] == [2.01, 2.02]
    assert all(a["between_consecutive"] and a["slug_free"] for a in new)
    # the gap's last act runs over the page turn: the row before holds its end
    slug, start, end, chars = new[1]["held_tail"]
    assert slug == "patent-ia_vol-00002" and chars == len(TAIL)
    # a formula ending another stored row is no tail: only the row before the
    # gap is asked, of the gap's last act
    assert new[0]["held_tail"] is None
    # its day ends in 8 and nobody read it: undated, its year's regnal kept
    assert not new[1]["dated"] and new[0]["dated"]
    assert new[1]["regnal_year"] == 11 and new[1]["entry_date"] is None


def test_a_regnal_number_the_page_refutes_is_withheld(monkeypatch, tmp_path):
    stored = [(10, "Pardon to Adam de Hull for the death of John."),
              (13, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(10, stored[0][1]), _act(13, stored[1][1])]
    misread = dict(_act(12, "Grant to Gilbert Stakford, trumpour, for life."),
                   entry_date="1384-02-14", year=1384, page_year=1388,
                   raw_date_text="Feb. 14", regnal_year=7)
    B = [A[0], misread, A[1]]
    got = _survey(monkeypatch, tmp_path, A, B, stored)
    act = got["new"][0]
    assert not act["dated"] and act["entry_date"] is None
    assert act["regnal_year"] is None and act["parsed_regnal_year"] == 7
    assert act["raw_date_text"] == "Feb. 14" and act["date_confidence"] == "uncertain"


def test_a_row_read_otherwise_that_is_no_act_before_a_lost_leaf_refuses(monkeypatch, tmp_path):
    stored = [(10, "Pardon to Adam de Hull for the death of John."),
              (11, "Grant to the prior of Montacute of the keeping."),
              (15, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(10, stored[0][1]), _act(11, stored[1][1]), _act(15, stored[2][1])]
    B = [_act(10, stored[0][1] + " re-cut"), _act(11, stored[1][1]),
         _act(12, "Grant to Gilbert Stakford, trumpour, of 12d. a day."),
         _act(15, stored[2][1])]
    got = _survey(monkeypatch, tmp_path, A, B, stored)
    assert got["refused"]
    assert {u[0] for u in got["unexplained"]} == {10}
    # the same re-cut on a page the moved fallback splits is allowed
    got = _survey(monkeypatch, tmp_path, A, B, stored, fallback={10})
    assert not got["refused"] and got["recut"] == 2


def test_the_tails_ledger_keeps_a_decided_row(tmp_path):
    path = tmp_path / "tails.csv"
    decided = {f: "" for f in lp.TAIL_FIELDS}
    decided.update(slug="s-1", start="5", end="9", chars="4",
                   status="confirmed", decided_by="a reader")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=lp.TAIL_FIELDS)
        w.writeheader()
        w.writerow(decided)
    proposed = dict(decided, start="6", status="proposed", decided_by="")
    other = dict(decided, slug="s-2", status="proposed", decided_by="")
    assert lp.write_tails([proposed, other], str(path)) == 2
    rows = {r["slug"]: r for r in lp.read_csv(str(path), lp.TAIL_FIELDS)}
    assert rows["s-1"]["status"] == "confirmed" and rows["s-1"]["start"] == "5"
    assert rows["s-2"]["status"] == "proposed"


def test_the_command_writes_nothing_without_its_ledger(tmp_path):
    db = tmp_path / "c.db"
    sqlite3.connect(db).close()
    before = db.stat().st_mtime
    assert lp.main([str(db), "--ledger", str(tmp_path / "none.csv")]) == 2
    assert lp.main([str(tmp_path / "missing.db")]) == 2
    assert db.stat().st_mtime == before


# -- a fractional entry_order -------------------------------------------------

# The readers of `entry_order` that do arithmetic on it, measured 2026-12-12
# over etl/, web/ and scripts/ (35 files read the column; 163 lines): each
# finds a row's neighbour by `entry_order - 1`, and each asks Latin volumes
# only (`v.language = 'latin'`). The three volumes the lost pages add to are
# English, so a new row's order + k/100 reaches none of them. A new reader of
# this shape must be measured against a fractional order before it lands.
ARITHMETIC_READERS = {
    ("etl/latinday.py", 'links, order = [], r["entry_order"] - 1'),
    ("etl/latinday.py", '(r["volume_id"], r["entry_order"] - 1)).fetchone()'),
    ("etl/latinday.py", '"   AND a.entry_order = c.entry_order - 1"'),
}


def test_every_reader_that_counts_on_entry_order_is_named():
    import pathlib
    import re
    repo = pathlib.Path(__file__).resolve().parents[2]
    shape = re.compile(
        r"entry_order[\"'\]\)]*\s*(?:[-+%*/]|//)\s*\d"
        r"|int\([^)]*entry_order|entry_order[^\n]*:0?\d+d")
    found = set()
    for root in ("etl", "web", "scripts"):
        for p in (repo / root).rglob("*.py"):
            if ({"tests", "archive", ".venv"} & set(p.parts)
                    or p.name == "lostpages.py"):
                continue
            for line in p.read_text(encoding="utf-8",
                                    errors="replace").splitlines():
                if shape.search(line):
                    found.add((str(p.relative_to(repo)), line.strip()))
    assert found == ARITHMETIC_READERS


def test_the_named_readers_ask_latin_volumes_only():
    text = open(os.path.join(os.path.dirname(lp.__file__), "latinday.py"),
                encoding="utf-8").read()
    assert text.count("v.language = 'latin'") >= 4
    assert "language = 'latin'" in text


def test_a_fractional_order_sorts_between_its_neighbours():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE entries (slug TEXT, entry_order INTEGER)")
    conn.executemany("INSERT INTO entries VALUES (?, ?)",
                     [("v-03420", 3420), ("v-03421", 3421),
                      ("v-03420b", 3420.02), ("v-03420a", 3420.01)])
    assert [r[0] for r in conn.execute(
        "SELECT slug FROM entries ORDER BY entry_order")] == [
        "v-03420", "v-03420a", "v-03420b", "v-03421"]
    # INTEGER affinity keeps a fraction it cannot store losslessly as real
    assert conn.execute("SELECT typeof(entry_order) FROM entries"
                        " WHERE slug = 'v-03420a'").fetchone()[0] == "real"
    assert conn.execute("SELECT slug FROM entries WHERE entry_order > 3420"
                        " ORDER BY entry_order LIMIT 1").fetchone()[0] == "v-03420a"


# -- the guards the review of 2026-12-12 found untested -------------------------

def test_a_moved_fallback_excuses_only_the_pages_it_cuts(monkeypatch):
    calls = []

    def splits(pages):
        calls.append(len(pages))
        if len(calls) == 1:
            return [100, None, None, 200], 1057
        return [100, None, 300, 200], 1056 if moved else 1057
    monkeypatch.setattr(lp, "_page_splits", splits)
    monkeypatch.setattr(lp, "is_index_page", lambda lines: lines == ["index"])
    pages = [([], None, 0), ([], None, 1), ([], None, 2), ([], None, 3)]
    moved = True
    assert lp.fallback_moved(pages, pages) == {1}     # own split in both: no
    calls.clear()
    moved = False
    assert lp.fallback_moved(pages, pages) == set()
    calls.clear()
    moved = True
    index = [([], None, 0), (["index"], None, 1), ([], None, 2), ([], None, 3)]
    assert lp.fallback_moved(index, index) == set()


def test_a_calendar_is_split_by_acts_and_keeps_its_margin(monkeypatch):
    seen = {}

    def parse_pages(pages, ident, reign, split, **kw):
        seen.update(split=split, **kw)
        return []
    monkeypatch.setattr(lp, "_parse_pages", parse_pages)
    lp.parse("vol", "ric2", "calendar", [])
    assert seen["split"] is True and seen["keep_margin"] is True
    with pytest.raises(lp.LostPagesError):
        lp.parse("vol", "ric2", "papal", [])


def test_a_page_year_is_taken_only_from_a_confirmed_reading(monkeypatch, tmp_path):
    got = {}
    monkeypatch.setattr(lp, "laid_pages",
                        lambda ledger, pages: ({("vol", 3): "t", ("vol", 4): "t"}, []))
    monkeypatch.setattr(lp, "survey_volume",
                        lambda conn, ident, reign, layout, overlay, printed,
                        days, cache, added=frozenset(), heads=None:
                        got.update(printed=printed) or {})
    ledger = [_ledger_row(leaf="3", printed_year="1442", status="confirmed"),
              _ledger_row(leaf="4", printed_year="1441", status="proposed")]
    lp.survey(None, ledger, [], "pages", "cache")
    assert got["printed"] == {3: 1442}


def test_a_refused_volume_proposes_no_tail():
    act = {"held_tail": ("s-1", 5, 9, 4), "leaf": 12, "page_number": 3,
           "opening": "Grant"}
    assert lp.tail_rows({"volumes": [{"refused": True, "new": [act]}]}) == []
    assert len(lp.tail_rows({"volumes": [{"refused": False, "new": [act]}]})) == 1


def test_a_row_read_twice_where_it_was_read_once_refuses(monkeypatch, tmp_path):
    stored = [(10, "Pardon to Adam de Hull for the death of John."),
              (11, "Grant to the prior of Montacute of the keeping."),
              (13, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(10, stored[0][1]), _act(11, stored[1][1]), _act(13, stored[2][1])]
    B = [A[0], A[1], _act(12, "Grant to Gilbert Stakford, trumpour, for life."),
         A[2], A[2]]
    got = _survey(monkeypatch, tmp_path, A, B, stored)
    assert got["refused"] and {u[0] for u in got["unexplained"]} == {13}


def test_only_the_row_before_the_gap_is_asked_for_a_tail(monkeypatch, tmp_path):
    ending = " to be expended upon her maintenance without account, by the hands of the keeper. By C."
    stored = [(10, "Pardon to Adam de Hull for the death of John" + ending),
              (11, "Grant to the prior of Montacute of the keeping."),
              (13, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(10, stored[0][1]), _act(11, stored[1][1]), _act(13, stored[2][1])]
    B = [A[0], A[1], _act(12, "Grant to Robert de Veer, earl of Oxford" + ending), A[2]]
    got = _survey(monkeypatch, tmp_path, A, B, stored)
    assert not got["refused"] and got["new"][0]["held_tail"] is None


def test_a_new_row_on_no_lost_leaf_refuses(monkeypatch, tmp_path):
    stored = [(10, "Pardon to Adam de Hull for the death of John."),
              (11, "Grant to the prior of Montacute of the keeping."),
              (13, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(10, stored[0][1]), _act(11, stored[1][1]), _act(13, stored[2][1])]
    stray = _act(13, "Wakefeld. Licence to the abbot of Selby to acquire land.")
    B = [A[0], A[1], _act(12, "Grant to Gilbert Stakford, trumpour, for life."),
         stray]
    got = _survey(monkeypatch, tmp_path, A, B, stored)
    assert got["refused"] and any("no lost leaf" in b for b in got["blocked"])
    # a later act of the last entry before the lost leaf is its own
    sub = dict(_act(11, "Mandates in pursuance to Alexander, archbishop of York."),
               act_index=1)
    B = [A[0], dict(A[1], act_index=0), sub,
         _act(12, "Grant to Gilbert Stakford, trumpour, for life."), A[2]]
    A2 = [A[0], dict(A[1], act_index=0), A[2]]
    got = _survey(monkeypatch, tmp_path, A2, B, stored)
    assert not got["refused"] and len(got["new"]) == 2
    # the same act filed first on its leaf (act_index 0) is no sub-act
    B[2] = dict(sub, act_index=0)
    got = _survey(monkeypatch, tmp_path, A2, B, stored)
    assert got["refused"]


def test_a_taken_slug_or_a_gap_that_is_not_consecutive_refuses(monkeypatch, tmp_path):
    stored = [(10, "Pardon to Adam de Hull for the death of John."),
              (11, "Grant to the prior of Montacute of the keeping."),
              (13, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(10, stored[0][1]), _act(11, stored[1][1]), _act(13, stored[2][1])]
    B = [A[0], A[1], _act(12, "Grant to Gilbert Stakford, trumpour, for life."), A[2]]
    conn = _corpus(tmp_path, stored)
    conn.execute("UPDATE entries SET slug = 'patent-ia_vol-00002a' WHERE entry_order = 1")
    conn.execute("UPDATE entries SET entry_order = 5 WHERE entry_order = 3")
    monkeypatch.setattr(lp, "_corpus_for_test", conn, raising=False)
    monkeypatch.setattr(lp, "volume_pages", lambda ident, cache, overlay:
                        [([], None, L) for L in range(20)] + ([("B", None, None)] if overlay else []))
    monkeypatch.setattr(lp, "parse", lambda ident, reign, layout, pages:
                        B if pages and pages[-1][0] == "B" else A)
    monkeypatch.setattr(lp, "fallback_moved", lambda a, b: set())
    got = lp.survey_volume(conn, "vol", "ric2", "calendar", {12: "tsv"}, {}, {}, "c")
    assert got["refused"]
    assert any("stored row's slug" in b for b in got["blocked"])
    assert any("not consecutive" in b for b in got["blocked"])


def test_a_gap_of_a_hundred_acts_refuses(monkeypatch, tmp_path):
    stored = [(11, "Grant to the prior of Montacute of the keeping."),
              (13, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(11, stored[0][1]), _act(13, stored[1][1])]
    B = [A[0]] + [_act(12, f"Grant number {i} to Gilbert Stakford, trumpour.")
                  for i in range(100)] + [A[1]]
    got = _survey(monkeypatch, tmp_path, A, B, stored)
    assert got["refused"] and any("k/100" in b for b in got["blocked"])


def test_the_trailing_run_is_the_last_entry_only():
    rows = [{"leaf": 9, "raw_date_text": d, "entry_text": t, "act_index": i}
            for d, t, i in (("May 1", "a", 0), ("May 2", "b", 0),
                            ("May 2", "c", 1))]
    every = {lp.key(r) for r in rows}
    assert lp.trailing(rows, every, 9) == {lp.key(rows[1]), lp.key(rows[2])}


def test_a_moved_row_before_the_last_entry_is_no_continuation():
    rows = [{"leaf": 9, "raw_date_text": d, "entry_text": t, "act_index": 0}
            for d, t in (("May 1", "a"), ("May 2", "b"))]
    assert lp.trailing(rows, {lp.key(rows[0])}, 9) == set()


def test_a_formula_printed_on_a_lost_page_is_new_though_a_far_leaf_holds_it(
        monkeypatch, tmp_path):
    formula = "Vacated by surrender and nothing was done."
    stored = [(10, "Pardon to Adam de Hull for the death of John."),
              (11, "Grant to the prior of Montacute of the keeping."),
              (13, "Licence to the abbot of Selby to acquire land."),
              (20, formula)]
    A = [_act(10, stored[0][1]), _act(11, stored[1][1]), _act(13, stored[2][1]),
         _act(20, formula)]
    B = [A[0], A[1], _act(12, "Grant to Gilbert Stakford, trumpour, for life."),
         _act(12, formula), A[2], A[3]]
    got = _survey(monkeypatch, tmp_path, A, B, stored)
    assert not got["refused"]
    assert [a["opening"] for a in got["new"]][1] == formula


# -- a head read on its scan (heads_seen.csv) dates the acts under it ---------
#
# Leaf 410 of `calendarpatentr02offigoog` prints `11 RICHARD II.—PART II. 401`
# and the TSV reads `‘7`, so the parser dates page 402's acts (and the sub-act
# atop it, filed on leaf 410) in February 1384 under 7, where page 402 prints
# `1388.`. `heads_seen.csv` holds the head read on its scan (confirmed,
# printing 11, the TSV's 7 recorded), and `etl.regnalmisread --heads-seen`
# re-dated the 14 stored rows under it on 2026-12-14.

HEAD_410 = {"status": "confirmed", "read": 7, "printed": "11", "glyphs": 1.85}


def _under(**kw):
    row = {"leaf": 411, "raw_date_text": "Feb. 14", "entry_date": "1384-02-14",
           "year": 1384, "page_year": 1388, "page_years": [1388],
           "regnal_year": 7, "regnal_from": None, "regnal_leaf": 410,
           "reign": "ric2", "entry_text": "Grant to Gilbert Stakford."}
    row.update(kw)
    return row


def test_a_head_read_on_its_scan_gives_its_acts_the_year_it_prints():
    got = lp.under_its_head(_under(), "ric2", {410: HEAD_410})
    assert got["row"]["regnal_year"] == 11
    assert got["row"]["year"] == 1388
    assert got["row"]["entry_date"] == "1388-02-14"
    assert (got["leaf"], got["read"], got["printed"]) == (410, 7, 11)
    # the parser's own reading is not touched
    assert _under()["year"] == 1384
    # 11 Richard II runs from 22 June 1387: a day before it takes 1387
    assert lp.under_its_head(_under(entry_date="1384-11-02"), "ric2",
                             {410: HEAD_410})["row"]["year"] == 1387


def test_a_head_is_taken_only_where_its_scan_reading_is_confirmed_and_its():
    heads = {410: HEAD_410}
    assert lp.under_its_head(_under(regnal_leaf=None), "ric2", heads) is None
    assert lp.under_its_head(_under(regnal_leaf=409), "ric2", heads) is None
    for status in ("proposed", "rejected", "withdrawn", ""):
        assert lp.under_its_head(_under(), "ric2",
                                 {410: dict(HEAD_410, status=status)}) is None
    # the reading records another figure than the parser read: another line
    assert lp.under_its_head(_under(), "ric2",
                             {410: dict(HEAD_410, read=1)}) is None
    assert lp.under_its_head(_under(), "ric2",
                             {410: dict(HEAD_410, read=None)}) is None
    # the scan prints what the TSV read: nothing to move
    assert lp.under_its_head(_under(), "ric2",
                             {410: dict(HEAD_410, printed="7")}) is None
    # a head the scan could not read past a digit names no number
    for printed in ("", "2?", "blotted"):
        assert lp.under_its_head(_under(), "ric2",
                                 {410: dict(HEAD_410, printed=printed)}) is None
    # a range is `etl.regnalturnover --range`'s
    assert lp.under_its_head(_under(regnal_from=10), "ric2", heads) is None
    # another king's head, or no date to move
    assert lp.under_its_head(_under(reign="edw3"), "ric2", heads) is None
    assert lp.under_its_head(_under(entry_date=None), "ric2", heads) is None
    # a number the reign never had gives no year
    assert lp.under_its_head(_under(), "ric2",
                             {410: dict(HEAD_410, printed="41")}) is None


def _survey_heads(monkeypatch, tmp_path, act, heads, layout="calendar"):
    stored = [(410, "Pardon to Adam de Hull for the death of John."),
              (412, "Licence to the abbot of Selby to acquire land.")]
    A = [_act(410, stored[0][1]), _act(412, stored[1][1])]
    B = [A[0], act, A[1]]
    conn = _corpus(tmp_path, stored)
    monkeypatch.setattr(lp, "volume_pages",
                        lambda ident, cache, overlay: [([], None, L) for L in range(420)]
                        if not overlay else [([], None, L) for L in range(420)] + [("B", None, None)])
    monkeypatch.setattr(lp, "parse", lambda ident, reign, layout, pages:
                        B if pages and pages[-1][0] == "B" else A)
    monkeypatch.setattr(lp, "fallback_moved", lambda a, b: set())
    return lp.survey_volume(conn, "vol", "ric2", layout, {411: "tsv"},
                            {}, {}, "cache", heads=heads)["new"][0]


def test_page_402s_acts_take_the_year_their_head_prints_on_its_scan(monkeypatch, tmp_path):
    act = _survey_heads(monkeypatch, tmp_path, _under(), {410: HEAD_410})
    assert act["dated"] and act["date_confidence"] == "inferred"
    assert (act["entry_date"], act["year"], act["regnal_year"]) == (
        "1388-02-14", 1388, 11)
    # what the parser read stays beside it
    assert (act["parsed_date"], act["parsed_year"],
            act["parsed_regnal_year"]) == ("1384-02-14", 1384, 7)
    assert act["head_read"] == {"leaf": 410, "read": 7, "printed": 11}
    assert "leaf 410" in act["why"] and "heads_seen.csv" in act["why"]
    assert act["raw_date_text"] == "Feb. 14"


def test_without_a_reading_of_its_head_the_act_is_undated_as_before(monkeypatch, tmp_path):
    act = _survey_heads(monkeypatch, tmp_path, _under(), {})
    assert not act["dated"] and act["entry_date"] is None
    assert act["regnal_year"] is None and act["head_read"] is None
    # the default reads no head: a caller that passes none dates nothing new
    stored = [(410, "Pardon to Adam de Hull for the death of John.")]
    conn = _corpus(tmp_path, stored)
    import inspect
    assert inspect.signature(lp.survey_volume).parameters["heads"].default is None


def test_a_page_that_refutes_the_year_the_head_gives_refuses_it(monkeypatch, tmp_path):
    # the page prints 1389: neither the TSV's 7 nor the scan's 11 gives it
    act = _survey_heads(monkeypatch, tmp_path,
                        _under(page_year=1389, page_years=[1389]),
                        {410: HEAD_410})
    assert not act["dated"] and act["head_read"] is None
    assert act["regnal_year"] is None and act["entry_date"] is None
    assert "1389" in act["why"] and "1384" in act["why"]


def test_a_page_printing_two_years_refuses_the_head(monkeypatch, tmp_path):
    act = _survey_heads(monkeypatch, tmp_path,
                        _under(page_years=[1387, 1388]), {410: HEAD_410})
    assert not act["dated"] and act["head_read"] is None
    assert act["regnal_year"] is None


def test_a_head_read_on_its_scan_still_waits_for_a_doubtful_day(monkeypatch, tmp_path):
    # the year is the head's, the day ends in 8 and was not read: undated,
    # and the number kept is the one its head prints
    act = _survey_heads(monkeypatch, tmp_path,
                        _under(raw_date_text="Feb. 18", entry_date="1384-02-18"),
                        {410: HEAD_410})
    assert not act["dated"] and act["entry_date"] is None
    assert act["regnal_year"] == 11 and act["head_read"]["printed"] == 11
    assert "ends in 3 or 8" in act["why"]


def test_the_survey_reads_the_tracked_heads(monkeypatch, tmp_path):
    # survey() hands each volume the heads its leaves were read under
    seen = {}

    def spy(conn, ident, reign, layout, overlay, printed, days, cache,
            added=frozenset(), heads=None):
        seen[ident] = heads
        return {"identifier": ident, "refused": False, "new": []}

    monkeypatch.setattr(lp, "laid_pages",
                        lambda ledger, pages: ({("vol", 411): "tsv"}, []))
    monkeypatch.setattr(lp, "survey_volume", spy)
    lp.survey(None, [_ledger_row(identifier="vol", leaf="411")], [],
              heads={("vol", 410): HEAD_410, ("other", 410): {"status": "x"}})
    assert seen == {"vol": {410: HEAD_410}}


def test_an_inquisition_keeps_its_writs_date_under_any_head(monkeypatch, tmp_path):
    # an inquisition is dated by its own writ, never by a running head
    act = _survey_heads(monkeypatch, tmp_path, _under(), {410: HEAD_410},
                        layout="ipm")
    assert act["dated"] and act["head_read"] is None
    assert (act["entry_date"], act["regnal_year"]) == ("1384-02-14", 7)


def test_the_command_refuses_a_heads_file_it_cannot_read(tmp_path):
    db = tmp_path / "c.db"
    sqlite3.connect(db).close()
    before = db.stat().st_mtime
    ledger = tmp_path / "ledger.csv"
    with open(ledger, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=lp.LEDGER_FIELDS)
        w.writeheader()
        w.writerow(_ledger_row())
    days = tmp_path / "days.csv"
    with open(days, "w", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=lp.DAY_FIELDS).writeheader()
    heads = tmp_path / "heads.csv"
    with open(heads, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["identifier", "leaf", "read_as", "printed", "glyphs",
                     "status", "decided_by", "note"])
        w.writerow(["vol", "2", "7 RICHARD II.", "11", "1.85", "confirmed",
                    "", ""])
    # a rows ledger of its own: the tracked one names the 63 acts written to
    # the served corpus on 2026-12-15, which the survey asks this empty corpus
    args = [str(db), "--ledger", str(ledger), "--days", str(days),
            "--pages", str(tmp_path), "--cache", str(tmp_path),
            "--rows", str(tmp_path / "rows.csv")]
    # a heads file it can read: the survey runs, and refuses the missing page
    assert lp.main(args + ["--heads", str(heads)]) == 1
    # read as no head, a missing file would date nothing under a head and
    # say nothing: it is refused before the survey, and nothing is written
    assert lp.main(args + ["--heads", str(tmp_path / "none.csv")]) == 2
    assert db.stat().st_mtime == before


def test_the_command_hands_the_survey_the_heads_it_was_named(monkeypatch, tmp_path):
    db = tmp_path / "c.db"
    sqlite3.connect(db).close()
    heads = tmp_path / "heads.csv"
    with open(heads, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["identifier", "leaf", "read_as", "printed", "glyphs",
                    "status", "decided_by", "note"])
        w.writerow(["vol", "410", "‘7 RICHARD I1.", "11", "1.85",
                    "confirmed", "", ""])
    got = {}

    def spy(conn, ledger, days, pages, cache, added, heads=None):
        got["heads"] = heads
        return {"refused_pages": [], "volumes": []}

    monkeypatch.setattr(lp, "read_csv", lambda path, fields: [])
    monkeypatch.setattr(lp, "survey", spy)
    assert lp.main([str(db), "--heads", str(heads)]) == 0
    assert got["heads"] == {("vol", 410): {"status": "confirmed", "read": 7,
                                           "printed": "11", "glyphs": 1.85}}


def test_a_page_with_no_year_read_refuses_the_head(monkeypatch, tmp_path):
    # the page is the head's check: with no year read on it (and none in the
    # ledger) the head read on its scan moves nothing, as `--heads-seen`
    # refuses such a row (`_HELD_NO_YEAR`), and the act stays as parsed
    act = _survey_heads(monkeypatch, tmp_path,
                        _under(page_year=None, page_years=[]), {410: HEAD_410})
    assert not act["dated"] and act["entry_date"] is None
    assert act["head_read"] is None and act["regnal_year"] == 7
    assert "no year read" in act["why"] and "heads_seen" not in act["why"]
