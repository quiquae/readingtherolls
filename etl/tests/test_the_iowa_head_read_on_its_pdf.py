"""A dated Iowa row its running head misdated, re-dated by a page read on its PDF.

The Iowa reader dates an act by the regnal number its text layer reads in the
running head in force, and on twenty pages the text read another number than
the head prints (`14` for a broken `44 HENRY III.`, a range `12—14` by its
second number): 109 rows dated outside their book, read on their scans on
2026-11-19. `etl.regnalturnover --iowa` re-dates such a row only where the
head and the margin, each read on a crop of the page PDF
(`iowa_heads_seen.csv`), meet in one regnal year for its own day. These are
the properties that make it safe:

  * the row is placed by its own margin day on the line its opening begins
    on, so a row with no date of its own, or one opening with the day the
    reader did not take, is refused and named;
  * the page must be read on its PDF and print ONE year;
  * the row must carry the number the text read in that head, and still the
    date that number gives it;
  * exactly one number the head prints (a range's any; a single number, it
    or the one before) gives its day the page's year;
  * three columns move, apply and revert return the bytes, a second run
    finds nothing, and the class has a ceiling.
"""
from __future__ import annotations

import csv
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from etl import regnalturnover                                  # noqa: E402
from etl.tests.test_the_regnal_number_the_page_refutes import (  # noqa: E402
    EDW3, HEN3, _corpus, _open)

VOL = "patent/ia_iowa_h3v5"
TEXT = "Grant for life to Alan Burnel of the custody of the king's forest."
OTHER = "Licence for the abbot of Bury to enclose his wood of Elmswell."


def _page(head: str, margin: str, day: str = "Feb. 13.", body: str = TEXT,
          extra: str = "") -> str:
    return (f"                     {head}                          117\n"
            f"\n   {margin}           Membrane 3.\n"
            f"  {day:<10} {body[:30]}\n"
            f"              {body[30:]}\n{extra}")


def _text(*pages: str) -> str:
    return "\f\f".join(pages)


def _db(tmp_path, date="1230-02-13", year=1230, regnal=14, king=HEN3,
        raw="Feb. 13", reading=TEXT, name="c"):
    return _corpus(tmp_path / name, [
        ("row", king, date, year, int(date[5:7]), regnal, "inferred")],
        vol_reign=king, volume_code=VOL,
        extra={"row": {"raw_date_text": raw, "entry_text": reading}})


def _seen(tmp_path, page=2, head="44", reads=14, years="1260",
          status="confirmed", pdf="p0002.pdf"):
    path = str(tmp_path / "seen.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "volume_code", "page", "pdf", "pdf_text_overlap", "head_page",
            "head", "text_reads", "years", "status", "decided_by", "note"])
        w.writeheader()
        w.writerow(dict(volume_code=VOL, page=page, pdf=pdf,
                        pdf_text_overlap=1.0, head_page=page, head=head,
                        text_reads=reads, years=years, status=status,
                        decided_by="test", note=""))
    return path


def _iowa(db, text, seen, held=frozenset(), rows=None, days=None):
    return regnalturnover.iowa_proposals(
        _open(db), None, lambda code: text if code == VOL else None,
        seen=regnalturnover.read_iowa_heads(seen), held=held,
        rows_seen=regnalturnover.read_iowa_rows(rows) if rows else {},
        days=days)


def _rows(tmp_path, year="1265", page=2, status="confirmed",
          pdf="p0002.pdf", slug="row", code=VOL, again=None, line_y=None,
          year_marks="1265.@199.8 1264.@1026.7"):
    """A row reading: by default its line stands under the mark of the year
    it records (524.4 under `1265.` at 199.8, 1100.2 under `1264.` at
    1026.7), as a reading must (`read_iowa_rows` asks `_marked_year`)."""
    path = str(tmp_path / "rows.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[
            "volume_code", "page", "pdf", "slug", "day", "line_y",
            "year_marks", "year", "status", "decided_by", "note"])
        w.writeheader()
        for y in [year] + ([again] if again else []):
            ly = line_y if line_y is not None else (
                "1100.2" if y == "1264" else "524.4")
            w.writerow(dict(volume_code=code, page=page, pdf=pdf, slug=slug,
                            day="Oct. 26.", line_y=ly,
                            year_marks=year_marks, year=y,
                            status=status, decided_by="test", note=""))
    return path


def _moves(cells):
    return {(c["column"], str(c["old"]), str(c["new"])) for c in cells}


def _named(left, words, slug="row"):
    return any(slug in slugs and words in why for why, slugs in left.items())


PAGES = _text(_page("40 HENRY III.", "1256.", body=OTHER),
              _page("44 HENRY III.", "1260."))


def test_the_number_the_head_prints_re_dates_the_row(tmp_path):
    cells, left = _iowa(_db(tmp_path), PAGES, _seen(tmp_path))
    assert _moves(cells) == {("entry_date", "1230-02-13", "1260-02-13"),
                             ("year", "1230", "1260"),
                             ("regnal_year", "14", "44")}
    assert "read on its PDF (iowa_heads_seen.csv)" in cells[0]["why"]
    assert "the text layer read 14" in cells[0]["why"]


def test_a_range_is_met_by_an_earlier_number(tmp_path):
    """`26-27 HENRY III.` read as 27 dates 18 June 1243; the page prints
    1242., which 26 gives the day."""
    db = _db(tmp_path, date="1243-06-18", year=1243, regnal=27,
             raw="June 18")
    text = _text(_page("27 HENRY III.", "1243.", day="June 18.", body=OTHER),
                 _page("26-27 HENRY III.", "1242.", day="June 18."))
    cells, _ = _iowa(db, text, _seen(tmp_path, head="26-27", reads=27,
                                     years="1242"))
    assert ("regnal_year", "27", "26") in _moves(cells)
    assert ("entry_date", "1243-06-18", "1242-06-18") in _moves(cells)


def test_an_act_dated_before_its_rolls_year_takes_the_number_before(tmp_path):
    """`14 EDWARD III.` over `1340.` beside `Jan 23.`: 14 gives 1341, the
    page prints 1340, which 13 gives the day, read beside the act on the
    scan (the number before is lent only for a day read there; without the
    reading, test_the_number_before_a_head.py)."""
    db = _db(tmp_path, date="1341-01-23", year=1341, regnal=14, king=EDW3,
             raw="Jan. 23")
    text = _text(_page("13 EDWARD III.", "1339.", day="Jan. 23.", body=OTHER),
                 _page("14 EDWARD III.", "1340.", day="Jan. 23."))
    cells, _ = _iowa(db, text, _seen(tmp_path, head="14", reads=14,
                                     years="1340"),
                     rows=_rows(tmp_path, year="1340"), days={"row": (1, 23)})
    assert _moves(cells) == {("entry_date", "1341-01-23", "1340-01-23"),
                             ("year", "1341", "1340"),
                             ("regnal_year", "14", "13")}


@pytest.mark.parametrize("kw, words", [
    (dict(years="1265 1264"), "prints two years"),
    (dict(head=""), "prints no regnal number"),
    (dict(head="45"), "no number the head prints"),
    (dict(reads=40), "another regnal number than the one the text layer"),
])
def test_what_the_page_does_not_settle_is_refused_by_name(tmp_path, kw,
                                                           words):
    cells, left = _iowa(_db(tmp_path), PAGES, _seen(tmp_path, **kw))
    assert cells == []
    assert _named(left, words)


@pytest.mark.parametrize("kw", [dict(status="rejected"), dict(pdf=""),
                                dict(years="126O")])
def test_a_page_not_read_on_its_pdf_dates_nothing(tmp_path, kw):
    cells, left = _iowa(_db(tmp_path), PAGES, _seen(tmp_path, **kw))
    assert cells == []
    assert _named(left, "has not been read on its PDF")


def test_a_page_the_seen_ledger_lacks_is_not_asked(tmp_path):
    cells, left = _iowa(_db(tmp_path), PAGES, _seen(tmp_path, page=1))
    assert cells == [] and not any("row" in v for v in left.values())


def test_a_row_another_pass_moved_is_left(tmp_path):
    """It carries 14 but a date 14 does not give its day."""
    db = _db(tmp_path, date="1231-02-13", year=1231)
    cells, left = _iowa(db, PAGES, _seen(tmp_path))
    assert cells == [] and _named(left, "no longer carries the date")


def test_a_row_its_page_already_dates_is_left(tmp_path):
    db = _db(tmp_path, date="1260-02-13", year=1260, regnal=44)
    cells, left = _iowa(db, PAGES, _seen(tmp_path, reads=44))
    assert cells == [] and _named(left, "already carries")


def test_a_row_printed_under_the_date_above_has_no_date_of_its_own(tmp_path):
    """Its day stands beside another act's line, not the line its opening
    begins on: the row took the date above, and is refused by name."""
    text = _text(_page("40 HENRY III.", "1256.", body=OTHER),
                 _page("44 HENRY III.", "1260.", body=OTHER,
                       extra=f"              {TEXT}\n"))
    cells, left = _iowa(_db(tmp_path), text, _seen(tmp_path))
    assert cells == [] and _named(left, "carries no date of its own")


def test_a_reading_opening_with_the_day_the_reader_did_not_take(tmp_path):
    """`h3v5-02139`'s shape: its reading opens `Dec, 8.` and it carries the
    act above's `Dec. 15`."""
    reading = "Dec, 8. " + TEXT
    db = _db(tmp_path, reading=reading)
    text = _text(_page("40 HENRY III.", "1256.", body=OTHER),
                 _page("44 HENRY III.", "1260.", body=reading))
    cells, left = _iowa(db, text, _seen(tmp_path))
    assert cells == [] and _named(left, "opens with a margin date")


def test_a_row_held_by_name_is_refused(tmp_path):
    cells, left = _iowa(_db(tmp_path), PAGES, _seen(tmp_path),
                        held=frozenset({"row"}))
    assert cells == [] and _named(left, "held by name")


def test_two_pages_carrying_its_day_on_its_line_place_nothing(tmp_path):
    text = _text(_page("44 HENRY III.", "1260."),
                 _page("44 HENRY III.", "1260."))
    cells, left = _iowa(_db(tmp_path), text, _seen(tmp_path))
    assert cells == [] and _named(left, "or on more than one")


def test_a_volume_with_no_text_here_is_named_and_withdraws_nothing(tmp_path):
    db = _db(tmp_path)
    cells, left = regnalturnover.iowa_proposals(
        _open(db), None, lambda code: None,
        seen=regnalturnover.read_iowa_heads(_seen(tmp_path)))
    assert cells == []
    assert regnalturnover.iowa_unread_of(left) == {"row"}


def test_the_ceiling_is_an_error_and_not_a_shorter_list(tmp_path,
                                                        monkeypatch):
    monkeypatch.setattr(regnalturnover, "MAX_IOWA", 0)
    with pytest.raises(regnalturnover.TooManyIowa):
        _iowa(_db(tmp_path), PAGES, _seen(tmp_path))


def _bytes(db):
    conn = sqlite3.connect(db)
    try:
        return conn.execute("SELECT * FROM entries ORDER BY id").fetchall()
    finally:
        conn.close()


def test_apply_then_revert_returns_the_bytes_and_a_second_run_finds_none(
        tmp_path):
    db = _db(tmp_path)
    before = _bytes(db)
    seen = _seen(tmp_path)
    path = str(tmp_path / "ledger.csv")
    cells, _ = _iowa(db, PAGES, seen)
    assert regnalturnover.apply_iowa(_open(db), cells, path) == 3
    after = _bytes(db)
    assert [r[5:9] for r in after] == [("1260-02-13", 1260, 2, 44)]
    assert [r[:5] + r[9:] for r in after] == [r[:5] + r[9:] for r in before]
    again, left = _iowa(db, PAGES, seen)
    assert again == [] and _named(left, "already carries")
    assert regnalturnover.iowa_held(_open(db), path)["unwritten"] == []
    assert regnalturnover.revert_iowa(_open(db), path) == (3, [])
    assert _bytes(db) == before
    assert len(regnalturnover.iowa_held(_open(db), path)["unwritten"]) == 1


def test_the_four_passes_will_not_undo_each_others_ledgers(tmp_path):
    db = _db(tmp_path)
    path = str(tmp_path / "ledger.csv")
    cells, _ = _iowa(db, PAGES, _seen(tmp_path))
    regnalturnover.apply_iowa(_open(db), cells, path)
    with pytest.raises((RuntimeError, ValueError)):
        regnalturnover.revert_range(_open(db), path)


def test_the_tracked_seen_ledger_reads_every_page_it_holds():
    seen = regnalturnover.read_iowa_heads()
    assert len(seen) == 159     # 131, and 28 read for the day pass 2026-11-28
    assert all(s == "confirmed" for s, *_ in seen.values())
    # The range leftovers (2026-11-23): the anniversary the other way.
    assert seen[("patent/ia_iowa_h3v5", 472)][1:] == ("49", 49, (1265,))
    assert seen[("patent/ia_iowa_h3v5", 188)][1:] == ("45", 45, (1261,))
    assert {years for *_, years in seen.values()
            if len(years) > 1} == {(1265, 1264), (1264, 1265), (1339, 1340),
                                   (1261, 1262), (1262, 1263), (1262, 1261),
                                   # the day pass's pages (2026-11-28)
                                   (1334, 1335), (1336, 1335, 1336),
                                   (1337, 1336), (1337, 1338),
                                   (1260, 1259, 1260)}
    assert seen[("patent/ia_iowa_e3v3", 217)][1:3] == ("9", 7)
    # p.297 prints no running head but the section heading `48 HENRY
    # III.—PART I.` over its first act; p.207's head reads `a EDWARD`.
    assert seen[("patent/ia_iowa_h3v5", 297)][1:] == ("48", 48, (1263,))
    assert seen[("patent/ia_iowa_e3v4", 208)][1:] == ("13", None, (1339,))


def test_the_tracked_seen_ledger_reads_the_range_pages_as_their_scans_print():
    """The range rows (2026-11-21): every page of CPR 1338-40 from 379 to
    405 under `12-14 EDWARD III.`, read 14 by the text layer, prints 1339.
    alone; every page of CPR 1232-47 from 307 to 340 under `26-27 HENRY
    III.`, read 27, prints 1242. alone; every page of CPR 1258-66 from 189
    to 235 under `46-47 HENRY III.`, read 47, prints one year but three
    (196 turns 1261 to 1262 over Jan. 1., 228 1262 to 1263, 229 runs back
    from 1262 to 1261 over Nov. 25.). A range head read by its second
    number is the fault the pass repairs, so a page whose text read any
    other number is no range page."""
    seen = regnalturnover.read_iowa_heads()
    e3v4 = {p: v for (c, p), v in seen.items()
            if c == "patent/ia_iowa_e3v4" and 379 <= p <= 405}
    h3v5 = {p: v for (c, p), v in seen.items()
            if c == "patent/ia_iowa_h3v5" and 189 <= p <= 235}
    h3v3 = {p: v for (c, p), v in seen.items()
            if c == "patent/ia_iowa_h3v3" and 307 <= p <= 340}
    assert sorted(h3v3) == list(range(307, 341))
    assert {v[1:] for v in h3v3.values()} == {("26-27", 27, (1242,))}
    assert sorted(e3v4) == list(range(379, 406))
    assert sorted(h3v5) == list(range(189, 236))
    assert {v[1:] for v in e3v4.values()} == {("12-14", 14, (1339,))}
    assert {v[1:3] for v in h3v5.values()} == {("46-47", 47)}
    two = {p: v[3] for p, v in h3v5.items() if len(v[3]) > 1}
    assert two == {196: (1261, 1262), 228: (1262, 1263), 229: (1262, 1261)}
    assert {v[3] for p, v in h3v5.items() if p not in two} == {(1261,),
                                                               (1262,)}


def test_the_gate_fails_on_a_reverted_corpus_and_passes_once_applied(
        tmp_path, monkeypatch):
    from etl import verify
    db = _db(tmp_path)
    path = str(tmp_path / "r.csv")
    monkeypatch.setattr(regnalturnover, "IOWA_LEDGER", path)

    def gate():
        ck = verify.Checks()
        verify.check_no_iowa_head_read_on_its_pdf_redating_has_come_undone(
            _open(db), ck)
        return ck.results[-1][0]
    assert gate() == verify.PASS                    # no ledger, nothing done
    cells, _ = _iowa(db, PAGES, _seen(tmp_path))
    regnalturnover.apply_iowa(_open(db), cells, path)
    assert gate() == verify.PASS
    regnalturnover.revert_iowa(_open(db), path)
    assert gate() == verify.FAIL


def test_a_shorter_run_on_the_day_line_loses_to_a_longer_run_elsewhere(
        tmp_path):
    """The longest-run guard (`iowa_day_witness`'s, 2026-11-20): the row's
    opening stands on two pages, its own day opens its line only on the
    page where its reading runs on shorter, so it is not placed there."""
    short = TEXT[:52] + "abbey of Westminster, for life."
    text = _text(_page("44 HENRY III.", "1260.", body=short),
                 _page("44 HENRY III.", "1260.", day="", body=TEXT))
    cells, left = _iowa(_db(tmp_path), text, _seen(tmp_path, page=1))
    assert cells == []
    assert _named(left, "not where its reading runs on longest")


def test_a_counted_regnal_year_is_never_read_as_the_heads(tmp_path):
    """A year counted from the date (`regnal_year_from_date`) is no witness
    of the head the text read (`stated_regnal_sql`)."""
    db = _db(tmp_path)
    conn = sqlite3.connect(db)
    conn.execute("ALTER TABLE entries ADD COLUMN regnal_year_from_date"
                  " INTEGER")
    conn.execute("UPDATE entries SET regnal_year_from_date = 1")
    conn.commit()
    conn.close()
    cells, left = _iowa(db, PAGES, _seen(tmp_path))
    assert cells == []


def test_the_last_number_of_a_range_can_meet_the_page(tmp_path):
    """A range's every number is asked: a row the text dated by 26 under
    `26-27` takes 27 where its page prints the year 27 gives."""
    db = _db(tmp_path, date="1242-06-18", year=1242, regnal=26,
             raw="June 18")
    text = _text(_page("25 HENRY III.", "1241.", day="June 18.", body=OTHER),
                 _page("26-27 HENRY III.", "1243.", day="June 18."))
    cells, _ = _iowa(db, text, _seen(tmp_path, head="26-27", reads=26,
                                     years="1243"))
    assert ("regnal_year", "26", "27") in _moves(cells)


def test_a_fragment_beside_a_placed_row_is_named(tmp_path):
    """`Od. •`: too short to find, but its neighbour in entry order stands
    on a page read on its PDF, so it is refused by name, not in silence."""
    db = _corpus(tmp_path / "f", [
        ("row", HEN3, "1230-02-13", 1230, 2, 14, "inferred"),
        ("frag", HEN3, "1230-02-14", 1230, 2, 14, "inferred")],
        vol_reign=HEN3, volume_code=VOL,
        extra={"row": {"raw_date_text": "Feb. 13", "entry_text": TEXT},
               "frag": {"raw_date_text": "Feb. 14", "entry_text": "Od. •"}})
    cells, left = _iowa(db, PAGES, _seen(tmp_path))
    assert {c["slug"] for c in cells} == {"row"}
    assert _named(left, "carries no date of its own", slug="frag")


def test_the_command_refuses_without_the_iowa_texts(tmp_path, capsys):
    db = _db(tmp_path)
    assert regnalturnover.main([db, "--iowa", "--texts",
                                str(tmp_path / "none")]) == 2
    assert "no Iowa text is at" in capsys.readouterr().err


def test_the_command_refuses_without_a_seen_ledger(tmp_path, monkeypatch,
                                                   capsys):
    monkeypatch.setattr(regnalturnover, "IOWA_HEADS_SEEN",
                        str(tmp_path / "none.csv"))
    db = _db(tmp_path)
    assert regnalturnover.main([db, "--iowa"]) == 2
    assert "no page read on its PDF" in capsys.readouterr().err


# A page printing two years (`1265.` at its head, `1264.` lower): the year in
# force at a row's own first line, read off the page PDF's word boxes and
# its crop (iowa_rows_seen.csv), dates it, and nothing else does.
TWO = _text(_page("40 HENRY III.", "1256.", day="Oct. 26.", body=OTHER),
            _page("49 HENRY III.", "1265.", day="Oct. 26."))
NOV = _text(_page("40 HENRY III.", "1255.", day="Nov. 10.", body=OTHER),
            _page("49 HENRY III.", "1265.", day="Nov. 10."))


def _two_db(tmp_path, nov=False, tail=""):
    if nov:
        return _db(tmp_path, date="1255-11-10", year=1255, regnal=40,
                   raw="Nov. 10", reading=TEXT + tail)
    return _db(tmp_path, date="1256-10-26", year=1256, regnal=40,
               raw="Oct. 26", reading=TEXT + tail)


def _two_seen(tmp_path):
    return _seen(tmp_path, head="49", reads=40, years="1265 1264")


def test_a_two_year_page_dates_a_row_by_the_year_at_its_line(tmp_path):
    """`Oct. 26.` below `1265.`: 49 gives the day 1265 (48, the number
    before, gives it 1264, and is not the year at its line)."""
    cells, _ = _iowa(_two_db(tmp_path), TWO, _two_seen(tmp_path),
                     rows=_rows(tmp_path, year="1265"))
    assert _moves(cells) == {("entry_date", "1256-10-26", "1265-10-26"),
                             ("year", "1256", "1265"),
                             ("regnal_year", "40", "49")}
    why = cells[0]["why"]
    assert "the page prints 1265. then 1264. in its margin" in why
    assert "stands under 1265." in why and "iowa_rows_seen.csv" in why


def test_the_year_below_the_second_mark_is_the_second_year(tmp_path):
    """`Nov. 10.` below `1264.` on the same page: 49 gives it 1264."""
    cells, _ = _iowa(_two_db(tmp_path, nov=True), NOV, _two_seen(tmp_path),
                     rows=_rows(tmp_path, year="1264"))
    assert _moves(cells) == {("entry_date", "1255-11-10", "1264-11-10"),
                             ("year", "1255", "1264"),
                             ("regnal_year", "40", "49")}


def test_the_year_at_the_line_is_the_one_its_day_must_meet(tmp_path):
    """Read under 1265., `Nov. 10.` meets no number the head prints: 49
    gives it 1264, and the row is refused rather than dated by the page's
    other year."""
    cells, left = _iowa(_two_db(tmp_path, nov=True), NOV,
                        _two_seen(tmp_path), rows=_rows(tmp_path, year="1265"))
    assert cells == [] and _named(left, "no number the head prints")


@pytest.mark.parametrize("kw", [
    dict(year="1263"),            # a year the page does not print
    dict(status="proposed"),      # not confirmed
    dict(pdf=""),                 # names no PDF read
    dict(year="126S"),            # a year not read
    dict(page=3),                 # read on another page
    dict(code="patent/ia_iowa_e3v4"),
    dict(slug="other"),           # another row's reading
])
def test_a_row_whose_place_is_not_read_on_that_page_is_refused(tmp_path,
                                                                kw):
    cells, left = _iowa(_two_db(tmp_path), TWO, _two_seen(tmp_path),
                        rows=_rows(tmp_path, **kw))
    assert cells == [] and _named(left, "prints two years")


def test_a_row_read_at_its_line_on_a_one_year_page_must_read_its_year(
        tmp_path):
    cells, left = _iowa(_db(tmp_path), PAGES, _seen(tmp_path),
                        rows=_rows(tmp_path, year="1265"))
    assert cells == [] and _named(left, "at another year, or on another page")
    cells, _ = _iowa(_db(tmp_path, name="d"), PAGES, _seen(tmp_path),
                     rows=_rows(tmp_path, year="1260",
                                year_marks="1260.@199.8"))
    assert ("entry_date", "1230-02-13", "1260-02-13") in _moves(cells)


# A reading's year must be the last of its own year marks printed at or above
# the act's first line (`_marked_year`, the day pass's check since
# 2026-11-28), or the reading is no witness: on a two-year page a year
# mistyped in the ledger would otherwise date the row, in this pass and in
# `etl.regnalmisread --only iowatwo`, `iowafirsttwo` and `iowafirstprinted`,
# which all read `read_iowa_rows`.
def test_a_row_read_under_a_year_its_marks_do_not_give_dates_nothing(
        tmp_path):
    """`Oct. 26.` read at y 1100.2, below `1264.` at 1026.7, but recorded
    under 1265: the marks give 1264, so the reading places the row at no
    year, and the page's two years leave it refused."""
    cells, left = _iowa(_two_db(tmp_path), TWO, _two_seen(tmp_path),
                        rows=_rows(tmp_path, year="1265", line_y="1100.2"))
    assert cells == [] and _named(left, "prints two years")


@pytest.mark.parametrize("kw, status", [
    (dict(), "confirmed"),                          # 1265 at 524.4
    (dict(year="1264"), "confirmed"),               # 1264 at 1100.2
    (dict(year="1264", line_y="524.4"), "rejected"),   # above `1264.`
    (dict(year="1265", line_y="1100.2"), "rejected"),  # below `1264.`
    (dict(line_y="150.0"), "rejected"),             # no mark at or above
    (dict(line_y=""), "rejected"),                  # the line not read
    (dict(line_y="524,4"), "rejected"),             # the line not a place
    (dict(year_marks="1265.@199.8 126S.@1026.7"), "rejected"),  # a mark misread
    (dict(year_marks="1265.@199.8 1264."), "rejected"),  # a mark with no place
    (dict(year_marks=""), "rejected"),              # no mark read
    (dict(year_marks="1264.@1026.7 1265.@199.8"), "confirmed"),  # any order
    (dict(pdf="", line_y="1100.2"), ""),            # no PDF: unread, as before
    (dict(status="proposed", line_y="1100.2"), "proposed"),  # only confirmed asked
])
def test_a_row_reading_counts_only_at_the_year_its_marks_give(tmp_path, kw,
                                                              status):
    rows = regnalturnover.read_iowa_rows(_rows(tmp_path, **kw))
    assert rows["row"][0] == status


def test_the_undated_rows_passes_read_no_row_its_marks_refute(tmp_path):
    """`etl.regnalmisread`'s Iowa readings come through `read_iowa_rows`,
    so they lose the reading too."""
    from etl import regnalmisread
    assert "row" in regnalmisread.iowa_rows_read(_rows(tmp_path))
    assert "row" not in regnalmisread.iowa_rows_read(
        _rows(tmp_path, line_y="1100.2"))


def test_a_missing_row_ledger_reads_no_row(tmp_path):
    assert regnalturnover.read_iowa_rows(str(tmp_path / "none.csv")) == {}


def test_the_tracked_row_ledger_reads_only_rows_on_two_year_pages():
    """The rows of iowa_rows_seen.csv this pass reads on pages
    iowa_heads_seen.csv reads: 31 dated rows on pages printing two years
    (19 on 2026-11-21 afternoon, 12 of CPR 1258-66 that evening), at one of
    them; and, since 2026-11-23, 4 the text places on no one page, each on
    a page of one year, at that year, 1 refused (`h3v5-00919`, which
    prints no day of its own), and the 2 dated by the number after their
    head, whose day the pass takes only as read on the scan; and, since
    2026-11-27, the 2 dated by the number before their head, likewise
    (`e3v4-02860` p.415 `Jan 23.`, `-03507` p.485 `Jan. 4.`); and, since
    2026-11-28, the 5 that carry the act above's day (`etl.regnalturnover
    --iowa-day`'s witness), each read beside a day it does not carry, so
    this pass places none of them by its reading (`_placed_by_reading`
    asks the day the row carries) and proposes the same cells with them as
    without (measured on the served corpus that day); and, from the day
    pass's second slice that afternoon, the 30 of its class on the 28 pages
    read for it, 25 on pages of one year and 5 on pages of two (`e3v3`
    p.60, 316, 373, 580, `h3v5` p.122), the year pass again proposing the
    same cells with them as without; and that evening the other 20 rows of
    those five pages, which the year pass had refused as unread: 19 at the
    year they carry, and `e3v3-02293` under p.316's `1335.` (`July 8.
    Carlisle.`, vacated because in the ninth year), which the head's 10
    cannot date, so the year pass proposes no cell with them either; and,
    on 2026-11-30, 4 of the 51 dated rows whose own margin day the text
    layer misread (`e3v3-02339` p.322, `e3v4-02640` p.387, `h3v3-01608`
    p.316, `-01665` p.337), each read beside a day it does not carry, the
    year pass proposing the same cells with them as without. The rest are
    undated rows, on pages iowa_heads_seen.csv does not read, so this pass
    never asks them: `etl.regnalmisread --only iowatwo`'s (50 read on
    2026-11-21 morning, 21 more that afternoon) and `--only
    iowafirsttwo`'s (94 read on 2026-11-27 and 23 on 2026-11-28, rows
    before their volume's first head)."""
    rows = regnalturnover.read_iowa_rows()
    seen = regnalturnover.read_iowa_heads()
    mine = {s: r for s, r in rows.items() if (r[1], r[2]) in seen}
    one = {s: r for s, r in mine.items() if len(seen[(r[1], r[2])][3]) == 1}
    assert {s[len("patent-ia_iowa_"):]: (r[0], r[2], r[3])
            for s, r in one.items()} == {
        "e3v4-02600": ("confirmed", 381, 1339),
        "e3v4-02604": ("confirmed", 382, 1339),
        "e3v4-02682": ("confirmed", 393, 1339),
        "h3v5-00952": ("confirmed", 199, 1262),
        "h3v5-00919": ("rejected", 194, 0),
        "h3v5-02132": ("confirmed", 472, 1265),
        "h3v5-00887": ("confirmed", 188, 1261),
        "e3v4-02860": ("confirmed", 415, 1340),
        "e3v4-03507": ("confirmed", 485, 1340),
        "h3v5-00881": ("confirmed", 187, 1261),
        "h3v5-02139": ("confirmed", 475, 1264),
        "h3v5-00988": ("confirmed", 206, 1262),
        "h3v5-00894": ("confirmed", 190, 1261),
        "h3v5-01009": ("confirmed", 211, 1262),
        # the day pass's second slice (2026-11-28)
        "e3v3-00213": ("confirmed", 25, 1334),
        "e3v3-01094": ("confirmed", 142, 1335),
        "e3v3-01117": ("confirmed", 145, 1335),
        "e3v3-02116": ("confirmed", 285, 1336),
        "e3v3-02130": ("confirmed", 287, 1336),
        "e3v3-02178": ("confirmed", 297, 1336),
        "e3v3-02338": ("confirmed", 322, 1336),
        "e3v3-02413": ("confirmed", 331, 1336),
        "e3v4-00377": ("confirmed", 57, 1338),
        "e3v4-00794": ("confirmed", 111, 1338),
        "e3v4-01237": ("confirmed", 183, 1338),
        "e3v4-01415": ("confirmed", 208, 1339),
        "e3v4-01939": ("confirmed", 285, 1339),
        "e3v4-03010": ("confirmed", 431, 1340),
        "e3v4-03486": ("confirmed", 481, 1340),
        "e3v4-03487": ("confirmed", 481, 1340),
        "e3v4-03584": ("confirmed", 503, 1340),
        "e3v4-03588": ("confirmed", 505, 1340),
        "e3v4-03633": ("confirmed", 511, 1340),
        "e3v4-03637": ("confirmed", 511, 1340),
        "e3v4-03638": ("confirmed", 512, 1340),
        "e3v4-03891": ("confirmed", 558, 1340),
        "h3v5-01439": ("confirmed", 297, 1263),
        "h3v5-01788": ("confirmed", 379, 1264),
        "h3v5-02151": ("confirmed", 478, 1265),
        # four of the 51 whose own margin day the text layer misread (2026-11-30)
        "e3v3-02339": ("confirmed", 322, 1336),
        "e3v4-02640": ("confirmed", 387, 1339),
        "h3v3-01608": ("confirmed", 316, 1242),
        "h3v3-01665": ("confirmed", 337, 1242)}
    for slug, (status, code, page, year) in one.items():
        assert status == "rejected" or seen[(code, page)][3] == (year,)
    mine = {s: r for s, r in mine.items() if s not in one}
    assert len(mine) == 56
    for slug, (status, code, page, year) in mine.items():
        years = seen[(code, page)][3]
        assert status == "confirmed" and len(set(years)) == 2 and year in years
    assert sorted((p, y) for _, _, p, y in mine.values()).count(
        (406, 1340)) == 11
    assert {(p, y) for _, _, p, y in mine.values()} == {
        (406, 1340), (473, 1265), (473, 1264), (476, 1265),
        (196, 1261), (196, 1262), (228, 1262), (228, 1263), (229, 1262),
        (229, 1261), (60, 1335), (316, 1336), (373, 1336), (580, 1337),
        (122, 1260), (60, 1334), (316, 1335), (373, 1337), (580, 1338),
        (122, 1259)}
    assert mine["patent-ia_iowa_e3v3-02293"] == (
        "confirmed", "patent/ia_iowa_e3v3", 316, 1335)
    others = {s: r for s, r in rows.items() if s not in mine and s not in one}
    # iowatwo's 71, iowafirsttwo's 117, and 4 of the day pass's second slice
    # on pages no head reading covers: 2 carrying their own day
    # (`e3v4-00814`, `h3v3-01202`), `e3v4-03868`, whose day is printed two
    # pages back, and `e3v4-03373`, no act (`). GG 2 , 1340.`), rejected;
    # and the 35 rows before their volume's first head whose own day opens
    # the act's line on several pages, each found on its page PDF by a name
    # in its act (GAP 1's twenty-seventh run, 2026-11-28), all confirmed;
    # and the other 47 of the 51 dated rows whose own margin day the text
    # layer misread (2026-11-30), all confirmed, on pages no head reading
    # covers
    assert len(others) == 274
    # two lines read right whose rows run on past a year mark (2026-11-28)
    assert sorted(s for s, r in others.items() if r[0] != "confirmed") == [
        "patent-ia_iowa_e3v4-03373",
        "patent-ia_iowa_h4v4-00013", "patent-ia_iowa_h6v1-00190"]


def test_a_row_holding_the_pages_other_year_is_refused(tmp_path):
    """CPR 1258-66 p.473's `-02134`: `Oct. 26.` stands under `1265.`, and
    the reader joined to it the acts printed under `1264.` with a dash for
    their day. Its first line's year is not theirs."""
    db = _two_db(tmp_path, tail=" Canterbury. 1264. Appointment of Nicholas.")
    cells, left = _iowa(db, TWO, _two_seen(tmp_path),
                        rows=_rows(tmp_path, year="1265"))
    assert cells == [] and _named(left, "holds acts of both years")


def test_a_row_holding_only_its_own_year_is_dated(tmp_path):
    """The next page's head (`1265.`) carried into a row read under 1265."""
    db = _two_db(tmp_path, tail=" Westminster. 1265. Membrane 2.")
    cells, _ = _iowa(db, TWO, _two_seen(tmp_path),
                     rows=_rows(tmp_path, year="1265"))
    assert ("entry_date", "1256-10-26", "1265-10-26") in _moves(cells)


def test_a_row_read_twice_two_ways_is_no_witness(tmp_path):
    cells, left = _iowa(_two_db(tmp_path), TWO, _two_seen(tmp_path),
                        rows=_rows(tmp_path, year="1265", again="1264"))
    assert cells == [] and _named(left, "prints two years")
    same = tmp_path / "same"
    same.mkdir()
    cells, _ = _iowa(_two_db(same), TWO, _two_seen(same),
                     rows=_rows(same, year="1265", again="1265"))
    assert ("year", "1256", "1265") in _moves(cells)


def test_a_five_figure_year_is_not_read(tmp_path):
    cells, left = _iowa(_two_db(tmp_path), TWO, _two_seen(tmp_path),
                        rows=_rows(tmp_path, year="12650"))
    assert cells == [] and _named(left, "prints two years")


def test_on_a_one_year_page_a_row_read_on_another_page_is_refused(tmp_path):
    cells, left = _iowa(_db(tmp_path), PAGES, _seen(tmp_path),
                        rows=_rows(tmp_path, year="1260", page=3,
                                   year_marks="1260.@199.8"))
    assert cells == [] and _named(left, "or on another page")


def test_on_a_one_year_page_an_unconfirmed_row_is_not_asked(tmp_path):
    cells, _ = _iowa(_db(tmp_path), PAGES, _seen(tmp_path),
                     rows=_rows(tmp_path, year="1265", status="proposed"))
    assert ("entry_date", "1230-02-13", "1260-02-13") in _moves(cells)


def test_a_year_named_without_its_full_stop_is_no_year_mark(tmp_path):
    """A margin year prints with its stop (`1264.`); a year the act names
    in its words does not leave the row to another year's acts."""
    db = _two_db(tmp_path, tail=" in the year of grace 1264 at London")
    cells, _ = _iowa(db, TWO, _two_seen(tmp_path),
                     rows=_rows(tmp_path, year="1265"))
    assert ("entry_date", "1256-10-26", "1265-10-26") in _moves(cells)
