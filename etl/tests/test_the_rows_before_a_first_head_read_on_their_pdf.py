"""An Iowa row before its volume's first head, on a page whose text holds no
margin year, dated by the year read on the page PDF.

`--only iowafirst` and `--only iowafirstday` (2026-11-23 and 26) date an
undated Iowa row standing before its volume's first row that states a regnal
year, where the head's number gives the row's own margin day the one year its
page prints in the Iowa text. 128 of the rows they ask sit on pages whose
text holds no margin year (`1854.` for `1354.`, `13S1.`, or nothing), on 21
pages, and all 21 were read on their page PDFs on 2026-11-26
(`data/aalt/iowa_page_years_seen.csv`). `--only iowafirstseen` asks that
reading of them, as `--only iowaseen` and `iowadayseen` ask it of the rows
that have a run.

These are the properties that make the dating safe:

  * it is `--only iowafirst`'s rows and rule (`_iowa_first_candidates`), with
    either placement (the one page the opening stands on, else the one page
    whose act line opens with the row's own day), and the PDF reading's one
    year as the second witness, EQUAL to the year the head gives;
  * a placed page whose text reads a year is the other two datings', so no
    row is the business of two;
  * a page not read, refused, read as junk or as another year dates nothing,
    and a reading is keyed by volume AND page and must name its PDF;
  * a row any first-head pass dated is no head for any of them;
  * four columns move and nothing else, apply and revert return the corpus
    to its bytes, the class has a ceiling, and the gate asks the ledger.
"""
from __future__ import annotations

import dataclasses
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalmisread                                   # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    HEN3, _corpus, _open, _state)
from etl.tests.test_the_page_year_an_iowa_page_prints import (  # noqa: E402
    OTHER, TEXT, VOL, _page, _text)
from etl.tests.test_the_iowa_row_placed_by_its_own_day import (  # noqa: E402
    _beside)
from etl.tests.test_the_page_year_read_on_an_iowa_pdf import (  # noqa: E402
    NO_YEAR, _seen)
from etl.tests.test_the_rows_before_a_volumes_first_head import (  # noqa: E402
    _first, _first_corpus)

NO_HOLD = "/nonexistent/iowa_day_held.csv"
# On this page `early`'s opening stands beside another act's day, so only the
# other page's act line opens with its own `Jan. 28.`.
ANOTHER_DAY = "  Feb.  3.   "
# Page 1 holds another act and prints 1250; page 2 holds `early` and its text
# holds no year at a line's start (`I8S1.`).
ONE_PAGE = _text(_page("1250.", OTHER), NO_YEAR)
# `early`'s opening on both pages; only page 2's act line opens with its day.
TWO_PAGES = _text(_beside("1250.", ANOTHER_DAY), NO_YEAR)
MODES = ("IOWA_FIRST", "IOWA_FIRST_DAY", "IOWA_FIRST_SEEN")


@pytest.fixture(autouse=True)
def _scratch_ledgers(monkeypatch, tmp_path):
    """The repository's ledgers, hold and readings name real slugs and pages;
    these fixtures read none of them unless a test says so."""
    monkeypatch.setattr(regnalmisread, "IOWA_DAY_HELD", NO_HOLD)
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN_PAGES",
                        str(tmp_path / "no_readings.csv"))
    for name in MODES:
        spec = getattr(regnalmisread, name)
        monkeypatch.setattr(regnalmisread, name, dataclasses.replace(
            spec, path=str(tmp_path / f"{name.lower()}.csv")))


def _read(tmp_path, *rows, pdf=True):
    return _seen(tmp_path, *rows, pdf=pdf)


def _dating(db, text, seen, held=NO_HOLD):
    conn = _open(db)
    got = {}
    return (regnalmisread.iowa_first_seen_proposals(
        conn, got, lambda code: text if code == VOL else None, seen,
        held_path=held), got)


def _left(got, words, slug="early"):
    return any(slug in slugs and words in why
               for why, slugs in got["iowa_first_seen_left"].items())


def test_a_row_on_one_page_whose_text_holds_no_year_is_dated_by_its_pdf(
        tmp_path):
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, ONE_PAGE, seen)
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert (p["old_entry_date"], p["new_entry_date"]) == ("", "1251-01-28")
    assert (p["old_regnal_year"], int(p["new_regnal_year"])) == (None, 35)
    assert (p["old_date_confidence"],
            p["new_date_confidence"]) == ("uncertain", "inferred")
    assert int(p["page_year"]) == 1251 and p["page_number"] == 2
    assert "page 2 of the Iowa text" in p["note"]
    assert "read on its page PDF" in p["note"]
    assert "first row stating a regnal year, h1, whose head reads 35" in (
        p["note"])
    assert got["iowa_first_seen_asked"] == 1    # `late` is after the head


def test_a_row_on_two_pages_placed_by_its_own_day_is_dated_by_its_pdf(
        tmp_path):
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, _ = _dating(db, TWO_PAGES, seen)
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert p["new_entry_date"] == "1251-01-28" and p["page_number"] == 2
    assert "only on page 2 does the line it begins on open with its own" in (
        p["note"])
    assert "read on its page PDF" in p["note"]


@pytest.mark.parametrize("text", [ONE_PAGE, TWO_PAGES])
def test_the_other_first_head_datings_refuse_it_for_want_of_a_year(
        tmp_path, text):
    """No row is the business of two datings: on the pages that date it
    here, `--only iowafirst` and `iowafirstday` find no year."""
    db = _first_corpus(tmp_path)
    first, got = _first(db, text)
    assert first == []
    conn = _open(db)
    day_got = {}
    assert regnalmisread.iowa_first_day_proposals(
        conn, day_got, lambda code: text if code == VOL else None,
        held_path=NO_HOLD) == []
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, _ = _dating(db, text, seen)
    assert [p["slug"] for p in props] == ["early"]


@pytest.mark.parametrize("text", [
    _text(_page("1250.", OTHER), _page("1251.")),
    _text(_beside("1250.", ANOTHER_DAY), _page("1251."))])
def test_a_page_whose_text_reads_a_year_is_the_other_datings(tmp_path, text):
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, text, seen)
    assert props == []
    assert _left(got, "the Iowa text reads a year"), got
    first, _ = _first(db, text)
    conn = _open(db)
    day = regnalmisread.iowa_first_day_proposals(
        conn, {}, lambda code: text if code == VOL else None,
        held_path=NO_HOLD)
    assert [p["slug"] for p in first + day] == ["early"]


@pytest.mark.parametrize("rows, words", [
    ((), "has not been read"),
    (((VOL, 2, "1252", "confirmed"),), "another year"),
    (((VOL, 2, "1251", "rejected"),), "more than one year"),
    (((VOL, 2, "1251", "proposed"),), "has not been read"),
    (((VOL, 2, "125", "confirmed"),), "more than one year"),  # read as junk
    (((VOL, 1, "1251", "confirmed"),), "has not been read"),  # another page
    ((("patent/ia_iowa_h3v8", 2, "1251", "confirmed"),),
     "has not been read"),                                    # another volume
])
@pytest.mark.parametrize("text", [ONE_PAGE, TWO_PAGES])
def test_a_page_not_read_as_the_heads_one_year_dates_nothing(
        tmp_path, rows, words, text):
    db = _first_corpus(tmp_path)
    props, got = _dating(db, text, _read(tmp_path, *rows))
    assert props == []
    assert _left(got, words), got["iowa_first_seen_left"]


def test_a_reading_that_names_no_pdf_is_unread(tmp_path):
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"), pdf=False)
    props, got = _dating(db, ONE_PAGE, seen)
    assert props == []
    assert _left(got, "has not been read")


def test_its_own_day_on_two_pages_places_nothing(tmp_path):
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 1, "1251", "confirmed"),
                 (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, _text(NO_YEAR, NO_YEAR), seen)
    assert props == []
    assert _left(got, "more than one"), got["iowa_first_seen_left"]


def test_a_held_row_is_left(tmp_path):
    held = tmp_path / "held.csv"
    held.write_text("slug,status\nearly,confirmed\n", encoding="utf-8")
    db = _first_corpus(tmp_path)
    props, got = _dating(db, ONE_PAGE,
                         _read(tmp_path, (VOL, 2, "1251", "confirmed")),
                         held=str(held))
    assert props == []
    assert _left(got, "prints another margin day")


def test_the_class_has_a_ceiling(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "MAX_IOWA_FIRST_SEEN", 0)
    with pytest.raises(regnalmisread.TooManyIowaFirstSeenToDate):
        _dating(db, ONE_PAGE, _read(tmp_path, (VOL, 2, "1251", "confirmed")))


def test_the_ceiling_is_the_class_measured():
    assert regnalmisread.MAX_IOWA_FIRST_SEEN == 133


def test_apply_moves_four_columns_and_revert_returns_the_bytes(tmp_path):
    db = _first_corpus(tmp_path)
    spec = regnalmisread.IOWA_FIRST_SEEN
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    before = _state(_open(db))
    props, _ = _dating(db, ONE_PAGE, seen)
    regnalmisread.write_ledger(props, ledger=spec)
    n = regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec)
    assert n == 1
    after = _state(_open(db))
    assert after["early"] == ("1251-01-28", 1251, 35, "inferred")
    assert {k: v for k, v in after.items() if k != "early"} == {
        k: v for k, v in before.items() if k != "early"}
    again, _ = _dating(db, ONE_PAGE, seen)
    assert again == []                        # dated now: nothing to propose
    assert regnalmisread.revert(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1
    assert _state(_open(db)) == before


def test_a_row_this_pass_dated_is_no_head_for_any_first_head_pass(tmp_path):
    """The row this pass dated holds the head's number, so read as a head it
    would take the row between it and the reader's first head out of every
    first-head class. All three passes read all three ledgers."""
    rows = [("early", HEN3, None, None, None, None, "uncertain"),
            ("refused", HEN3, None, None, None, None, "uncertain"),
            ("h1", HEN3, "1251-01-09", 1251, 1, 35, "inferred")]
    db = _corpus(tmp_path, rows, volume_code=VOL, extra={
        "early": {"raw_date_text": "Jan. 28.", "entry_text": TEXT},
        "refused": {"raw_date_text": "Michaelmas.", "entry_text": OTHER}})
    spec = regnalmisread.IOWA_FIRST_SEEN
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, ONE_PAGE, seen)
    assert [p["slug"] for p in props] == ["early"]
    assert got["iowa_first_seen_asked"] == 2
    regnalmisread.write_ledger(props, ledger=spec)
    regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec)
    again, got = _dating(db, ONE_PAGE, seen)
    assert again == []
    assert got["iowa_first_seen_asked"] == 1       # `refused`, still asked
    assert got["iowa_first_seen_heads"][VOL] == ("h1", 35)
    assert _left(got, "no margin month and day", slug="refused")
    _, first = _first(db, ONE_PAGE)
    assert first["iowa_first_asked"] == 1
    assert first["iowa_first_heads"][VOL] == ("h1", 35)
    day_got = {}
    regnalmisread.iowa_first_day_proposals(
        _open(db), day_got, lambda code: ONE_PAGE if code == VOL else None,
        held_path=NO_HOLD)
    assert day_got["iowa_first_day_asked"] == 1


def test_the_command_writes_its_own_ledger_and_reverts(tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN_PAGES",
                        _read(tmp_path, (VOL, 2, "1251", "confirmed")))
    texts = tmp_path / "texts"
    texts.mkdir()
    (texts / "iowa_h3v9.txt").write_text(ONE_PAGE, encoding="utf-8")
    before = _state(_open(db))
    assert regnalmisread.main([db, "--only", "iowafirstseen", "--texts",
                               str(tmp_path / "none")]) == 2
    assert not os.path.exists(regnalmisread.IOWA_FIRST_SEEN.path)
    assert regnalmisread.main([db, "--only", "iowafirstseen", "--texts",
                               str(texts), "--apply"]) == 0
    assert _state(_open(db))["early"] == ("1251-01-28", 1251, 35, "inferred")
    rows = regnalmisread.read_ledger(ledger=regnalmisread.IOWA_FIRST_SEEN)
    assert [(r["slug"], r["status"]) for r in rows] == [("early", "acted")]
    assert not os.path.exists(regnalmisread.IOWA_FIRST.path)
    assert not os.path.exists(regnalmisread.IOWA_FIRST_DAY.path)
    assert regnalmisread.main([db, "--revert", "--only",
                               "iowafirstseen"]) == 0
    assert _state(_open(db)) == before


def test_no_texts_writes_nothing_beside_a_row_refused_before_any_page(
        tmp_path):
    """The guard counts the rows that reached a page reader, not every row
    asked, so a run with no texts cannot withdraw every proposal."""
    rows = [("early", HEN3, None, None, None, None, "uncertain"),
            ("mended", HEN3, None, None, None, None, "uncertain"),
            ("h1", HEN3, "1251-01-09", 1251, 1, 35, "inferred")]
    db = _corpus(tmp_path, rows, volume_code=VOL, extra={
        "early": {"raw_date_text": "Jan. 28.", "entry_text": TEXT},
        "mended": {"raw_date_text": "Jan. 80.", "entry_text": OTHER}})
    assert regnalmisread.main([db, "--only", "iowafirstseen", "--texts",
                               str(tmp_path / "none"), "--write-ledger"]) == 2
    assert not os.path.exists(regnalmisread.IOWA_FIRST_SEEN.path)


def test_the_gate_asks_this_datings_ledger(tmp_path):
    """`etl.verify`'s gate reads this dating's ledger and fails when a dated
    row has lost its date."""
    from etl import verify
    from etl.db import connect
    db = _first_corpus(tmp_path)
    spec = regnalmisread.IOWA_FIRST_SEEN
    props, _ = _dating(db, ONE_PAGE,
                       _read(tmp_path, (VOL, 2, "1251", "confirmed")))
    assert [p["slug"] for p in props] == ["early"]
    regnalmisread.write_ledger(props, ledger=spec)
    assert regnalmisread.apply_correction(
        _open(db), regnalmisread.read_ledger(ledger=spec), ledger=spec) == 1

    def gate():
        ck = verify.Checks()
        verify.check_no_iowa_first_head_seen_dating_has_come_undone(
            connect(db), ck)
        (status, _name, detail), = ck.results
        return status, detail

    status, detail = gate()
    assert status == verify.PASS and "all 1 of the 1" in detail, detail
    conn = _open(db)
    conn.execute("update entries set entry_date = NULL where slug = 'early'")
    conn.commit()
    status, detail = gate()
    assert status == verify.FAIL and "early" in detail, detail


@pytest.mark.parametrize("placed", [
    _page("1251.", extra="  1252.  Feb. 2.  The like to the abbot.\n"),
    _page("1251.", extra="  1201.  Feb. 2.  The like to the abbot.\n"),
], ids=["1252", "1201"])
def test_a_page_whose_text_reads_two_years_is_the_two_year_datings_read_or_not(
        tmp_path, placed):
    """A text reading two margin years is `--only iowafirsttwo`'s, which takes
    the page PDF's years where the page was read: a reading of one year
    moves no row from that dating to this one, so reverting either never
    hands its rows to the other when it proposes again."""
    db = _first_corpus(tmp_path)
    text = _text(_page("1250.", OTHER), placed)
    for rows in ((), ((VOL, 2, "1251", "confirmed"),)):
        props, got = _dating(db, text, _read(tmp_path, *rows))
        assert props == []
        assert _left(got, "more than one year"), got["iowa_first_seen_left"]


def test_a_near_token_waits_for_its_pdf_and_a_reading_settles_it(tmp_path):
    """A year-like token near the margin's year dates nothing until the page
    PDF is read; a `confirmed` reading says the whole margin column prints
    one year, so the token is not a margin year. Until 2026-11-27 only a
    page whose TEXT held no margin year was asked of the reading."""
    db = _first_corpus(tmp_path)
    text = _text(_page("1250.", OTHER),
                 _page("1251.", extra="              the year 1260 was\n"))
    props, got = _dating(db, text, _read(tmp_path))
    assert props == []
    assert _left(got, "year-like token"), got["iowa_first_seen_left"]
    props, _ = _dating(db, text, _read(tmp_path, (VOL, 2, "1251", "confirmed")))
    assert [p["slug"] for p in props] == ["early"]
    assert ("where the text reads 1251. beside a year-like token near it"
            in props[0]["note"]), props[0]["note"]


def test_a_reading_is_keyed_by_the_texts_page_not_the_pdfs_number(tmp_path):
    """In CPR 1422-29 the text's page N is PDF p(N+1). Here the reading of
    text page 2 names p0003.pdf and a reading of text page 3 names
    p0002.pdf: asked by the PDF's number, the row would take page 3's
    year."""
    import csv
    from etl.tests.test_the_page_year_read_on_an_iowa_pdf import FIELDS
    db = _first_corpus(tmp_path)
    path = tmp_path / "shifted.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        w.writerow([VOL, 2, "p0003.pdf", "1.00", "", "1251", "confirmed",
                    "test", ""])
        w.writerow([VOL, 3, "p0002.pdf", "1.00", "", "1252", "confirmed",
                    "test", ""])
    props, _ = _dating(db, ONE_PAGE, str(path))
    assert [(p["slug"], int(p["page_year"])) for p in props] == [
        ("early", 1251)]


# The page PDF's reading GOVERNS a text that misreads the page's year
# (2026-11-27): CPR 1354-58's text page 1 reads `1364.` where the page prints
# `1354.` (e3v10-00001 to -00005), and CPR 1364-67's text page 15 reads the
# body's `120l.` as a second margin year `1201.` where the page prints only
# `1364.` (e3v13-00082). Before, the reading was asked only where the text
# held no year, so all six were refused as under another year, or as on a
# two-year page, by a misreading the reading had already corrected.
MISREAD = _text(_page("1250.", OTHER), _page("1252."))
READ_AS_TWO = _text(_page("1250.", OTHER), _page(
    "1251.", extra="  1201.  Feb. 2.  The like to the abbot.\n"))
READ_RIGHT = _text(_page("1250.", OTHER), _page("1251."))


def test_a_page_read_as_one_year_governs_a_text_that_reads_another(
        tmp_path):
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, MISREAD, seen)
    assert [p["slug"] for p in props] == ["early"]
    p = props[0]
    assert p["new_entry_date"] == "1251-01-28" and p["page_number"] == 2
    assert int(p["page_year"]) == 1251
    assert "where the text reads 1252." in p["note"], p["note"]


def test_a_text_read_as_two_years_stays_with_the_two_year_dating(tmp_path):
    """CPR 1364-67's page 15 (`e3v13-00082`): its text reads `1364.` and the
    body's `120l.` as `1201.`; read as one year, it is still the two-year
    dating's, which takes the reading's year (the other test file)."""
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    props, got = _dating(db, READ_AS_TWO, seen)
    assert props == []
    assert _left(got, "more than one year")


@pytest.mark.parametrize("text, printed, words", [
    (MISREAD, "1251", "read on its page PDF"),
    (READ_RIGHT, "1252", "read on its page PDF"),     # the head's year, read
    (READ_RIGHT, "1251 1252", "read on its page PDF"),   # as another, or two
    (READ_AS_TWO, "1251", "more than one year"),   # the two-year dating's
], ids=["misread", "read-as-another", "read-as-two-years", "text-of-two"])
def test_the_text_datings_leave_a_page_its_reading_contradicts(
        tmp_path, monkeypatch, text, printed, words):
    """No row is the business of two datings: where the reading and the
    text disagree, `--only iowafirst` refuses the row, even where the text's
    year is the one the head gives (READ_RIGHT read as 1252)."""
    db = _first_corpus(tmp_path)
    status = "rejected" if " " in printed else "confirmed"
    seen = _read(tmp_path, (VOL, 2, printed, status))
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN_PAGES", seen)
    first, got = _first(db, text)
    assert first == []
    assert any("early" in slugs and words in why
               for why, slugs in got["iowa_first_left"].items()), got[
                   "iowa_first_left"]


def test_a_reading_that_agrees_with_the_text_leaves_it_to_the_text(
        tmp_path, monkeypatch):
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, "1251", "confirmed"))
    monkeypatch.setattr(regnalmisread, "IOWA_SEEN_PAGES", seen)
    first, _ = _first(db, READ_RIGHT)
    assert [p["slug"] for p in first] == ["early"]
    props, got = _dating(db, READ_RIGHT, seen)
    assert props == []
    assert _left(got, "the Iowa text reads a year")


@pytest.mark.parametrize("status, printed", [("rejected", "1251 1252"),
                                             ("confirmed", "125"),
                                             ("proposed", "1251")])
def test_a_reading_of_two_years_junk_or_unconfirmed_dates_nothing_here(
        tmp_path, status, printed):
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, printed, status))
    props, _ = _dating(db, MISREAD, seen)
    assert props == []


def test_the_day_dating_leaves_a_page_its_reading_contradicts(tmp_path):
    """`--only iowafirstday` places a row by its own day and reads the
    text's year; where the page's reading contradicts it, it refuses the row
    as `iowafirst` does, so `iowafirstseen` alone judges it (the review of
    2026-11-27: deleting the day dating's guard passed every other test)."""
    db = _first_corpus(tmp_path)
    text = _text(_beside("1250.", ANOTHER_DAY), _page("1251."))
    by_text = lambda code: text if code == VOL else None  # noqa: E731
    got = {}
    assert [p["slug"] for p in regnalmisread.iowa_first_day_proposals(
        _open(db), got, by_text, held_path=NO_HOLD)] == ["early"]
    seen = _read(tmp_path, (VOL, 2, "1252", "confirmed"))
    got = {}
    assert regnalmisread.iowa_first_day_proposals(
        _open(db), got, by_text, held_path=NO_HOLD, seen_path=seen) == []
    assert any("early" in slugs and "read on its page PDF" in why
               for why, slugs in got["iowa_first_day_left"].items()), got[
                   "iowa_first_day_left"]


def test_a_one_year_text_read_as_two_years_is_not_this_datings(tmp_path):
    """A text reading the head's own year, read on its PDF as printing two,
    is `--only iowafirsttwo`'s: dated here as well it would be the business
    of two datings (the review of 2026-11-27)."""
    db = _first_corpus(tmp_path)
    seen = _read(tmp_path, (VOL, 2, "1251 1252", "rejected"))
    props, got = _dating(db, READ_RIGHT, seen)
    assert props == []
    assert _left(got, "more than one year"), got["iowa_first_seen_left"]


@pytest.mark.parametrize("status, printed, want", [
    ("confirmed", "1251", ("confirmed", {1251})),
    ("confirmed", "1251 1252", ("", set())),      # one year, or it is junk
    ("rejected", "1251 1252", ("rejected", {1251, 1252})),
    ("rejected", "1251", ("", set())),            # two or more, or junk
    ("confirmed", "12511", ("", set())),          # four digits a year
    ("confirmed", "125", ("", set())),
    ("proposed", "1251", ("", set())),
    ("", "1251", ("", set())),                    # names no PDF
])
def test_a_reading_says_one_year_or_several_or_nothing(status, printed, want):
    got = regnalmisread._page_read({(VOL, 2): (status, printed)}, VOL, 2)
    assert (got[0], set(got[1])) == want
    assert regnalmisread._page_read({}, VOL, 2) == ("", frozenset())
