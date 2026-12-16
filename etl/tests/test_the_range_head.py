"""A running head that prints a RANGE dates its acts by its second number.

CPR 1232-47 prints the king's roll of his campaign in Poitou and Gascony
under `26—27 HENRY III.` on every recto from page 306 to page 340, and the
parser's `_REGNAL_RE` wants a word boundary before the digits, so it reads
the 27. Every act of May to October 1242 at Pons, Saintes, Tonnay,
Taillebourg, Blaye and La Sauve was dated by 27 Henry III -- 18 June 1243
for an act printed beside `June 18. Saintes.` under `1242.` on leaf 329.

`etl.regnalturnover --range` takes the shape where two printed things meet:

  * the head in force prints a range, first number below the second, and
    the entry still carries the date the second gives its day;
  * its own page prints ONE year, and not that one;
  * exactly one earlier number of the range gives its day that year.

The date, the year and the regnal number move through `etl.refile`'s cell
ledger; nothing else does; the revert returns the bytes.
"""
from __future__ import annotations

import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import refile, regnalmisread, regnalturnover, verify    # noqa: E402
from etl.aalt.parse_calendar import first_of_range               # noqa: E402
from etl.aalt.parse_djvu import _parse_pages                     # noqa: E402
from etl.tests.test_the_turnover_neither_repair_reached import (  # noqa: E402
    HEN3, IDENT, _bytes, _cells, _corpus, _open, _page, _pages_for)

HEAD = ("26—27", "HENRY", "III.")      # what page 309 prints, and Tesseract read

# 26 Henry III runs 28 October 1241 to 27 October 1242, and 27 from 28
# October 1242: so 18 June read by 27 is 1243, and 28 October by 27 is 1242.


def _leaves(june=1242, oct=1242, head=HEAD):
    return [_page(40, june, "June 18.", head=head),
            _page(41, oct, "Oct. 28.", head=head)]


def _texts(head=HEAD):
    """Each leaf's reading as the parser gives it, as ingest stored it: the
    head's `26—` is no regnal head to `_clean_body_line`, so it joins the
    act before, exactly as it does on the served corpus."""
    return {r["leaf"]: r["entry_text"]
            for r in _parse_pages(_leaves(head=head), IDENT, "hen3",
                                  split=True)}


def _rows(head=HEAD, june=("1243-06-18", 27), oct=("1242-10-28", 27)):
    t = _texts(head)
    return [("june", HEN3, june[0], june[1], 40, "June 18", t[40]),
            ("oct", HEN3, oct[0], oct[1], 41, "Oct. 28", t[41])]


def _range_corpus(tmp_path, rows=None, name="c.db"):
    return _corpus(tmp_path, rows or _rows(), volume_king=HEN3, name=name)


def _range_pages(june=1242, oct=1242, head=HEAD):
    return _pages_for(*_leaves(june, oct, head))


def _range(db, pages):
    return regnalturnover.range_proposals(_open(db), None, pages)


# ------------------------------------------------------------ the reading

@pytest.mark.parametrize("text, at, first", [
    ("26—27 HENRY III.", 3, 26),        # an em dash, as page 309 prints it
    ("26-27 HENRY III.", 3, 26),
    ("20—24 HENRY VI. 481", 3, 20),     # a roll of five years
    ("96-27 HENRY IT.", 3, 96),         # printed 26: the caller judges it
    ("27 HENRY III.", 0, None),
])
def test_the_first_number_of_a_range_is_read(text, at, first):
    assert first_of_range(text, at) == first


def test_the_parser_records_the_first_number_and_dates_nothing_by_it():
    pages = [_page(40, 1242, "June 18.", head=HEAD),
             _page(41, 1242, "Oct. 28.", head=("27", "HENRY", "III."))]
    rows = _parse_pages(pages, IDENT, "hen3", split=True)
    assert [(r["regnal_year"], r["regnal_from"], r["entry_date"])
            for r in rows] == [(27, 26, "1243-06-18"), (27, None, "1242-10-28")]


# ------------------------------------------------------------ what it takes

def test_an_act_under_a_range_is_dated_by_the_number_its_page_meets(tmp_path):
    cells, left = _range(_range_corpus(tmp_path), _range_pages())
    assert _cells(cells) == {("june", "entry_date"): ("1243-06-18",
                                                      "1242-06-18"),
                             ("june", "year"): ("1243", "1242"),
                             ("june", "regnal_year"): ("27", "26")}
    assert left[regnalturnover._RANGE_SECOND] == ["oct"]


def test_each_cell_says_what_was_read(tmp_path):
    cells, _ = _range(_range_corpus(tmp_path), _range_pages())
    why = {c["why"] for c in cells}
    assert why == {"the head in force prints the range 26-27 hen3 and the"
                   " parser read 27; regnal 26 gives 06-18 the year 1242, and"
                   " the entry's own page prints 1242."}
    assert {c["proposed_by"] for c in cells} == {regnalturnover.RANGE_PROPOSER}


@pytest.mark.parametrize("june, why", [
    (1249, regnalturnover._RANGE_ANOTHER),      # a misread margin
    (1243, regnalturnover._RANGE_SECOND),       # the page agrees with 27
    (None, regnalmisread._HELD_NO_YEAR),
])
def test_the_page_must_print_the_year_an_earlier_number_gives(tmp_path, june,
                                                              why):
    cells, left = _range(_range_corpus(tmp_path), _range_pages(june=june))
    assert cells == [] and "june" in left[why]


def test_a_page_printing_two_years_is_no_witness(tmp_path):
    """Leaf 86 of CPR 1340-43 prints `1340.`, `1341.` and `1340.`, and the
    year recorded is the one in force where an entry begins."""
    june = _leaves()[0]
    two = ([june[0][0], [(205, "1242.")], [(205, "1243.")]] + june[0][2:],
           None, 40)
    pages = [two, _leaves()[1]]
    t = {r["leaf"]: r["entry_text"]
         for r in _parse_pages(pages, IDENT, "hen3", split=True)}
    rows = [("june", HEN3, "1243-06-18", 27, 40, "June 18", t[40]),
            ("oct", HEN3, "1242-10-28", 27, 41, "Oct. 28", t[41])]
    cells, left = _range(_range_corpus(tmp_path, rows), _pages_for(*pages))
    assert cells == [] and left[regnalmisread._HELD_TWO_YEARS] == ["june"]


def test_one_reading_found_under_two_heads_is_not_guessed(tmp_path):
    """The same act printed twice on a leaf, once under the range and once
    under a plain head below it: which is the row is not known."""
    lines = [[(1500, "26—27"), (1600, "HENRY"), (1750, "III.")],
             [(205, "1242.")],
             [(205, "June"), (260, "18."), (430, "Grant to the abbot.")],
             [(1500, "27"), (1600, "HENRY"), (1750, "III.")],
             [(205, "June"), (260, "18."), (430, "Grant to the abbot.")]]
    pages = [(lines, None, 40)]
    text = _parse_pages(pages, IDENT, "hen3", split=True)[0]["entry_text"]
    rows = [("june", HEN3, "1243-06-18", 27, 40, "June 18", text)]
    cells, left = _range(_range_corpus(tmp_path, rows), _pages_for(*pages))
    assert cells == [] and left[regnalmisread._HELD_AMBIGUOUS] == ["june"]


def test_a_misread_first_number_names_no_year(tmp_path):
    head = ("96-27", "HENRY", "IT.")
    cells, left = _range(_range_corpus(tmp_path, _rows(head)),
                         _range_pages(head=head))
    assert cells == [] and left[regnalturnover._RANGE_FIRST] == ["june", "oct"]


def test_a_head_that_prints_no_range_is_not_this_pass(tmp_path):
    head = ("27", "HENRY", "III.")
    cells, left = _range(_range_corpus(tmp_path, _rows(head)),
                         _range_pages(head=head))
    assert cells == [] and not any(left.values())


def test_a_row_another_pass_moved_is_left(tmp_path):
    rows = _rows(june=("1242-06-20", 27), oct=("1242-10-28", 26))
    cells, left = _range(_range_corpus(tmp_path, rows), _range_pages())
    assert cells == []
    assert left[regnalturnover._RANGE_MOVED] == ["june"]
    assert "oct" not in sum(left.values(), [])   # it no longer reads 27


def test_a_volume_with_no_page_here_is_named_and_withdraws_nothing(tmp_path):
    db = _range_corpus(tmp_path)
    path = str(tmp_path / "range.csv")
    cells, _ = _range(db, _range_pages())
    regnalturnover.apply_range(_open(db), cells, path)
    regnalturnover.revert_range(_open(db), path)
    cells, left = _range(db, lambda ident: None)
    assert cells == [] and left[regnalmisread._HELD_NO_PAGE] == ["june", "oct"]
    regnalturnover.apply_range(_open(db), cells, path,
                               unread=regnalturnover.range_unread_of(left))
    status = {r["status"] for r in refile.read_day_ledger(path)}
    assert "withdrawn" not in status


def test_the_ceiling_is_an_error_and_not_a_shorter_list(tmp_path, monkeypatch):
    monkeypatch.setattr(regnalturnover, "MAX_RANGED", 0)
    with pytest.raises(regnalturnover.TooManyRanged):
        _range(_range_corpus(tmp_path), _range_pages())


# --------------------------------------------------------- write and undo

def test_apply_moves_the_date_the_year_and_the_regnal_year_and_nothing_else(
        tmp_path):
    db = _range_corpus(tmp_path)
    before = {r[1]: r for r in _bytes(_open(db))}
    cells, _ = _range(db, _range_pages())
    assert regnalturnover.apply_range(_open(db), cells,
                                      str(tmp_path / "r.csv")) == 3
    after = {r[1]: r for r in _bytes(_open(db))}
    cols = [d[1] for d in _open(db).execute("PRAGMA table_info(entries)")]
    moved = {(s, cols[i]) for s in before for i in range(len(cols))
             if before[s][i] != after[s][i]}
    assert moved == {("june", c) for c in ("entry_date", "year",
                                           "regnal_year")}


def test_apply_then_revert_returns_the_bytes_and_a_second_run_finds_none(
        tmp_path):
    db = _range_corpus(tmp_path)
    before = _bytes(_open(db))
    path = str(tmp_path / "r.csv")
    cells, _ = _range(db, _range_pages())
    regnalturnover.apply_range(_open(db), cells, path)
    again, _ = _range(db, _range_pages())
    assert again == []
    assert regnalturnover.revert_range(_open(db), path) == (3, [])
    assert _bytes(_open(db)) == before


def test_the_gate_fails_on_a_reverted_corpus_and_passes_once_applied(
        tmp_path, monkeypatch):
    db = _range_corpus(tmp_path)
    path = str(tmp_path / "r.csv")
    monkeypatch.setattr(regnalturnover, "RANGE_LEDGER", path)
    cells, _ = _range(db, _range_pages())
    regnalturnover.apply_range(_open(db), cells, path)

    def gate():
        ck = verify.Checks()
        verify.check_no_range_head_its_own_page_settled_is_undone(_open(db),
                                                                  ck)
        return ck.results[-1][0]
    assert gate() == verify.PASS
    regnalturnover.revert_range(_open(db), path)
    assert gate() == verify.FAIL


def test_the_three_passes_will_not_undo_each_others_ledgers(tmp_path):
    db = _range_corpus(tmp_path)
    path = str(tmp_path / "range.csv")
    cells, _ = _range(db, _range_pages())
    regnalturnover.apply_range(_open(db), cells, path)
    with pytest.raises(RuntimeError, match="a ledger is written and undone"):
        regnalturnover.revert_misread(_open(db), path)
    with pytest.raises(SystemExit):
        regnalturnover.main([db, "--range", "--reign"])


def test_a_volume_not_named_is_not_asked_and_withdraws_nothing(tmp_path,
                                                               monkeypatch):
    db = _range_corpus(tmp_path)
    path = str(tmp_path / "r.csv")
    pages = _range_pages()
    monkeypatch.setattr("etl.aalt.ocr_tesseract.cached_pages",
                        lambda ident, cache, **kw: pages(ident))
    monkeypatch.setattr(regnalturnover, "_holds_a_page", lambda cache: True)
    assert regnalturnover.main([db, "--range", "--apply", "--ledger", path,
                                "--volume", IDENT]) == 0
    assert _open(db).execute("SELECT entry_date FROM entries WHERE"
                             " slug = 'june'").fetchone()[0] == "1242-06-18"
    regnalturnover.main([db, "--range", "--revert", "--ledger", path])
    regnalturnover.main([db, "--range", "--write-ledger", "--ledger", path,
                         "--volume", "another"])
    assert "withdrawn" not in {r["status"] for r in refile.read_day_ledger(path)}


# ------------------------------------------- a printed thing read on its scan
#
# On 13 leaves of CPR 1232-47 Tesseract misread or lost the margin's `1242.`
# (`1342`, `1949.`, `12492.`), and on page 313 the head's first number
# (`96-27 HENRY IT.` for `26–27 HENRY III.`). Each was read on a crop of its
# scan on 2026-11-19 and recorded, and the range pass asks the record only
# where the TSV's own reading of that printed thing fails.

def _seen_range(db, pages, years=None, heads=None):
    return regnalturnover.range_proposals(_open(db), None, pages,
                                          years_seen=years or {},
                                          heads_seen=heads or {})


def _year_row(year, status="confirmed"):
    return {(IDENT, 40): (status, str(year))}


@pytest.mark.parametrize("tsv", [1342, 1949, None])
def test_a_margin_year_read_on_its_scan_dates_the_act(tmp_path, tsv):
    cells, left = _seen_range(_range_corpus(tmp_path), _range_pages(june=tsv),
                              years=_year_row(1242))
    assert _cells(cells) == {("june", "entry_date"): ("1243-06-18",
                                                      "1242-06-18"),
                             ("june", "year"): ("1243", "1242"),
                             ("june", "regnal_year"): ("27", "26")}
    reads = f"reads {tsv}" if tsv else "reads no year"
    assert {c["why"] for c in cells} == {
        "the head in force prints the range 26-27 hen3 and the parser read"
        " 27; regnal 26 gives 06-18 the year 1242, and the entry's own page"
        " prints 1242, read on its scan (page_years_seen.csv) where the TSV"
        f" {reads}."}


@pytest.mark.parametrize("seen, why", [
    (_year_row(1250), regnalturnover._RANGE_SCAN_ANOTHER),
    (_year_row(1243), regnalturnover._RANGE_SECOND),
    (_year_row("1242 1243", "rejected"), regnalturnover._RANGE_SCAN_REFUSED),
    (_year_row(1242, "proposed"), regnalturnover._RANGE_ANOTHER),
    ({(IDENT, 41): ("confirmed", "1242")}, regnalturnover._RANGE_ANOTHER),
])
def test_a_scan_reading_that_does_not_meet_dates_nothing(tmp_path, seen, why):
    cells, left = _seen_range(_range_corpus(tmp_path),
                              _range_pages(june=1342), years=seen)
    assert cells == [] and "june" in left[why]


@pytest.mark.parametrize("tsv, seen, why", [
    (1243, _year_row(1242), regnalturnover._RANGE_SCAN_DISAGREES),
    (1242, _year_row(1250), regnalturnover._RANGE_SCAN_DISAGREES),
    (1242, _year_row("1242 1243", "rejected"),
     regnalturnover._RANGE_SCAN_REFUSED),
    (1342, _year_row("1242 1243"), regnalturnover._RANGE_SCAN_REFUSED),
])
def test_a_scan_reading_that_disagrees_with_the_tsv_refuses_the_act(
        tmp_path, tsv, seen, why):
    """Where the TSV reads a year that settles the act, a record of the
    page that names another year, or two, is a second reading of the same
    printed year that disagrees: the act is refused, not dated by either."""
    cells, left = _seen_range(_range_corpus(tmp_path),
                              _range_pages(june=tsv), years=seen)
    assert cells == [] and "june" in left[why]


def test_a_scan_reading_that_agrees_with_the_tsv_changes_nothing(tmp_path):
    cells, left = _seen_range(_range_corpus(tmp_path),
                              _range_pages(june=1242), years=_year_row(1242))
    assert {c["new"] for c in cells if c["column"] == "year"} == {"1242"}
    assert not any("read on its scan" in c["why"] for c in cells)
    cells, left = _seen_range(_range_corpus(tmp_path, name="d.db"),
                              _range_pages(june=1243), years=_year_row(1243))
    assert cells == [] and "june" in left[regnalturnover._RANGE_SECOND]


HEAD_96 = ("96-27", "HENRY", "IT.")      # page 313, as Tesseract read it


def _heads(printed="26-27", status="confirmed"):
    return {(IDENT, leaf): (status, printed) for leaf in (40, 41)}


def test_a_head_read_on_its_scan_gives_the_first_number(tmp_path):
    cells, left = _seen_range(_range_corpus(tmp_path, _rows(HEAD_96)),
                              _range_pages(head=HEAD_96), heads=_heads())
    assert _cells(cells) == {("june", "entry_date"): ("1243-06-18",
                                                      "1242-06-18"),
                             ("june", "year"): ("1243", "1242"),
                             ("june", "regnal_year"): ("27", "26")}
    assert {c["why"] for c in cells} == {
        "the head in force prints the range 26-27 hen3, read on its scan"
        " (range_heads_seen.csv) where the TSV reads 96-27, and the parser"
        " read 27; regnal 26 gives 06-18 the year 1242, and the entry's own"
        " page prints 1242."}
    assert left[regnalturnover._RANGE_SECOND] == ["oct"]


@pytest.mark.parametrize("heads, why", [
    (_heads("25-26"), regnalturnover._RANGE_HEAD_ANOTHER),
    (_heads("27-27"), regnalturnover._RANGE_HEAD_ANOTHER),
    (_heads("26-27", "proposed"), regnalturnover._RANGE_FIRST),
    ({}, regnalturnover._RANGE_FIRST),
])
def test_a_head_reading_that_does_not_close_in_the_number_read_names_nothing(
        tmp_path, heads, why):
    cells, left = _seen_range(_range_corpus(tmp_path, _rows(HEAD_96)),
                              _range_pages(head=HEAD_96), heads=heads)
    assert cells == [] and left[why] == ["june", "oct"]


def test_both_records_read_from_their_files(tmp_path, monkeypatch):
    years = tmp_path / "years.csv"
    years.write_text("identifier,leaf,read_as,printed,status,decided_by,note\n"
                     f"{IDENT},40,1342.,1242,confirmed,a reader,a note\n")
    heads = tmp_path / "heads.csv"
    heads.write_text("identifier,leaf,read_as,printed,status,decided_by,note\n"
                     f"{IDENT},40,96-27,26-27,confirmed,a reader,a note\n")
    monkeypatch.setattr(regnalmisread, "SEEN_PAGES", str(years))
    monkeypatch.setattr(regnalturnover, "RANGE_HEADS_SEEN", str(heads))
    assert regnalturnover.read_range_heads() == {
        (IDENT, 40): ("confirmed", "26-27")}
    cells, _ = _range(_range_corpus(tmp_path), _range_pages(june=1342))
    assert {c["new"] for c in cells if c["column"] == "year"} == {"1242"}
    cells, left = _range(_range_corpus(tmp_path, _rows(HEAD_96), name="h.db"),
                         _range_pages(head=HEAD_96))
    assert {(c["slug"], c["new"]) for c in cells
            if c["column"] == "regnal_year"} == {("june", "26")}
    assert left[regnalturnover._RANGE_FIRST] == ["oct"]   # no row for 41
    monkeypatch.setattr(regnalturnover, "RANGE_HEADS_SEEN",
                        str(tmp_path / "none.csv"))
    assert regnalturnover.read_range_heads() == {}


def test_the_tracked_head_reading_says_what_it_read():
    path = regnalturnover.RANGE_HEADS_SEEN
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows, "the reading of 2026-11-19 is tracked"
    keys = [(r["identifier"], r["leaf"]) for r in rows]
    assert len(keys) == len(set(keys)), "one row a leaf"
    for r in rows:
        a, _, b = r["printed"].partition("-")
        assert a.isdigit() and b.isdigit() and int(a) < int(b), r
        assert r["status"] == "confirmed" and r["decided_by"] and r["note"], r


def test_every_act_the_tracked_ledger_dated_by_a_scan_stands_on_its_reading():
    """A row whose reason names a record of a reading names a year or a
    range that record confirms in that row's volume."""
    path = regnalturnover.RANGE_LEDGER
    if not os.path.exists(path):
        pytest.skip("no range dating has been written here")
    years = regnalmisread.read_page_years()
    heads = regnalturnover.read_range_heads()
    for r in refile.read_day_ledger(path):
        ident = r["slug"].split("-ia_", 1)[1].rsplit("-", 1)[0]
        if r["column"] == "year" and "(page_years_seen.csv)" in r["why"]:
            assert ("confirmed", r["new"]) in {
                v for k, v in years.items() if k[0] == ident}, r["slug"]
        if "(range_heads_seen.csv)" in r["why"]:
            first = r["why"].split("prints the range ")[1].split()[0]
            assert ("confirmed", first) in {
                v for k, v in heads.items() if k[0] == ident}, r["slug"]
