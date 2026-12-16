"""The heading's regnal year over the year from the entries either side.

`etl.rollheadingyears`, second slice (2026-12-09). Where the four runs' dated
rows were a year off, `etl.regnalbetween` gave the undated rows between them
the same wrong year (mark 2): 11 of the 15 John roll hold 14, `-01465`,
`-01467` and `-01468` of the 17 John roll hold 16. The dated rows' write
alone leaves them between rows of another year, and the between gate red
(14 of 143 stale, the review of 2026-12-08). Here the heading's year is
written over them, the mark cleared, under the dated path's guards but for
the day; the between pass's gate, `stale` and revert see this ledger.
"""
from __future__ import annotations

import pytest

from etl import refile
from etl import regnalbetween as rb
from etl import regnalfromdate as rfd
from etl import rollheadingyears as rhy
from etl.tests.test_the_roll_heading_years import (H16, H17, SLUG, _by,
                                                    _cells, _corpus, _dat)

BETWEEN = rfd.BETWEEN


def _volume(tmp_path, undated, head=H17, year=17, opening=""):
    """A heading of `year`, a dated row of its roll, the undated row
    `undated` (a dict of text, regnal, mark), and another dated row opening
    with `opening` (the end of a clause the parser cut there)."""
    rows = [{"text": head + " " + _dat("x", "Junii", f"anno regni nri"
                                       f" {'decimo septimo' if year == 17 else 'xvj'}."),
             "date": f"{1198 + year}-06-10", "raw": "x. die Junii",
             "regnal": year},
            dict(conf="uncertain", **undated),
            {"text": opening + _dat("xx", "Junii", "anno r. n. eodem."),
             "date": f"{1198 + year}-06-20", "raw": "xx. die Junii",
             "regnal": year}]
    return _corpus(tmp_path, rows)


def _undated(clause="", regnal=16, mark=BETWEEN, extra=""):
    text = (f"Carta Willelmi. J. Di gra. Sciatis. {extra}Dat p manu R. de"
            f" Marisco ap Wintoii xxv. die Juu{clause}")
    return {"text": text, "raw": "xxv. die Juu", "regnal": regnal,
            "mark": mark}


@pytest.mark.parametrize("clause", ["", ", anno regni nri xvij.",
                                    ", anno regni nri eodem."])
def test_a_year_from_the_entries_either_side_takes_its_headings(tmp_path,
                                                                 clause):
    """The row's own clause names the heading's year, "eodem", or nothing."""
    got = rhy.survey(_volume(tmp_path, _undated(clause)))
    assert _by(got)[SLUG % 2] == rhy.BETWEEN_WRITTEN
    assert _cells(got, SLUG % 2) == {"regnal_year": "17", rfd.FLAG: ""}
    assert got["between_over"] == [SLUG % 2] and got["taken_over"] == []


def test_a_clause_naming_another_year_of_the_reign_refuses(tmp_path):
    got = rhy.survey(_volume(tmp_path, _undated(", anno regni nri"
                                                " sextodecimo.")))
    assert _by(got)[SLUG % 2] == rhy.BETWEEN_CLAUSE
    assert not _cells(got, SLUG % 2)


def test_a_year_john_never_had_is_no_year(tmp_path):
    """`-01465`: its row ends "anno regn. nn aeptii." and the next row
    opens "nodecimo" (septimodecimo, cut by the parser): 19 to the lenient
    reader and to `anno_continues_in_the_next_row`, and 19 John would begin
    at Ascension 1217, after his death."""
    assert rhy._had(19) is None and rhy._had(18) == 18 and rhy._had(1) == 1
    row = _undated(". anno regn. nn aeptii.")
    assert rfd.anno_continues_in_the_next_row(
        row["text"], row["raw"], "john", "nodecimo. Joh. Di gra") == 19
    got = rhy.survey(_volume(tmp_path, row, opening="nodecimo. "))
    assert _by(got)[SLUG % 2] == rhy.BETWEEN_WRITTEN


def test_a_clause_only_the_strict_reader_reads_refuses(tmp_path,
                                                       monkeypatch):
    """Where the lenient reader reads no number and the strict one reads
    another year the reign had, the row is left, as on the dated path."""
    monkeypatch.setattr(rhy.rfd, "anno_names", lambda *a: 16)
    got = rhy.survey(_volume(tmp_path, _undated()))
    assert _by(got)[SLUG % 2] == rhy.BETWEEN_CLAUSE and not got["cells"]


@pytest.mark.parametrize("clause,cls", [("", rhy.BETWEEN_HEAD),
                                        (", anno regni nri xvij.",
                                         rhy.BETWEEN_WRITTEN)])
def test_a_verso_head_refuses_only_where_the_clause_names_no_year(tmp_path,
                                                                  clause,
                                                                  cls):
    """A verso head names its page's year, and a page can hold the end of
    one roll and the start of the next: the row's own clause outranks it
    where it names the heading's year, as on the dated path."""
    got = rhy.survey(_volume(tmp_path, _undated(clause,
                                                extra="[An. 16° Johann. ")))
    assert _by(got)[SLUG % 2] == cls


def test_a_row_held_by_name_is_left(tmp_path, monkeypatch):
    monkeypatch.setattr(rhy, "HELD", {SLUG % 2: "read on its scan"})
    got = rhy.survey(_volume(tmp_path, _undated()))
    assert _by(got)[SLUG % 2] == rhy.HELD_BY_NAME and not got["cells"]


@pytest.mark.parametrize("ad,cls", [(1215, rhy.BETWEEN_WRITTEN),
                                    (1216, rhy.BETWEEN_WRITTEN),
                                    (1214, rhy.BETWEEN_HEAD)])
def test_an_ad_head_may_name_either_year_its_regnal_year_spans(tmp_path, ad,
                                                               cls):
    got = rhy.survey(_volume(tmp_path, _undated(extra=f"A.D. {ad}.] ")))
    assert _by(got)[SLUG % 2] == cls


def test_a_year_of_grace_another_year_refuses(tmp_path):
    got = rhy.survey(_volume(tmp_path, _undated(
        ", anno ab incarnacione Dni M.CC.xiij. regni vero nri xvij.")))
    assert _by(got)[SLUG % 2] == rhy.BETWEEN_CLAUSE


@pytest.mark.parametrize("regnal,mark", [(17, BETWEEN), (16, None),
                                         (None, None), (16, rfd.COUNTED)])
def test_only_a_year_from_the_entries_either_side_moves(tmp_path, regnal,
                                                        mark):
    """The heading's year already, a stated year (the third slice's, which
    the default survey asks since its write: here the second slice alone),
    no year, a counted one: none moves here."""
    got = rhy.survey(_volume(tmp_path, _undated(regnal=regnal, mark=mark)),
                     stated=False)
    assert _by(got)[SLUG % 2] == rhy.UNDATED
    assert not _cells(got, SLUG % 2)


def test_the_default_judges_a_stated_year_by_the_third_slice(tmp_path):
    """Since the third slice's write (2026-12-11) the default survey asks a
    stated year its heading refutes by the row's own clause: this one names
    no year, so it is left, by the third slice's name for that."""
    got = rhy.survey(_volume(tmp_path, _undated(regnal=16, mark=None)))
    assert _by(got)[SLUG % 2] == rhy.STATED_CLAUSE
    assert not _cells(got, SLUG % 2)


def test_an_undated_row_with_no_heading_does_not_move(tmp_path):
    rows = [{"text": _dat("x", "Junii", "anno regni nri xvij."),
             "date": "1215-06-10", "raw": "x. die Junii", "regnal": 17},
            dict(conf="uncertain", **_undated())]
    got = rhy.survey(_corpus(tmp_path, rows))
    assert _by(got)[SLUG % 2] == rhy.UNDATED and not got["cells"]


def test_the_between_pass_sees_the_heading_write_over_its_row(tmp_path,
                                                              monkeypatch):
    """Written over, the between pass's ledger reads the row as written
    over (its gate stays green), its `stale` no longer asks it (no mark),
    and its revert leaves it whole; the heading's revert puts the
    between pass's year and mark back."""
    conn = _volume(tmp_path, _undated(regnal=None, mark=None))
    between = str(tmp_path / "between.csv")
    heading = str(tmp_path / "heading.csv")
    rid, slug = 2, SLUG % 2
    why = "between two rows that state 16 (the fixture)"
    rb.apply(conn, [dict(refile._row("entries", rid, slug, col, None, new,
                                     why), proposed_by=rb.PROPOSER)
                    for col, new in (("regnal_year", 16), (rfd.FLAG, BETWEEN))],
             between)
    assert [s for s, *_ in rb.stale(conn, {"rows": []})] == [slug]
    got = rhy.survey(conn)
    assert rhy.apply(conn, got, heading) == 2
    assert tuple(conn.execute(f"SELECT regnal_year, {rfd.FLAG} FROM entries"
                              " WHERE id = 2").fetchone()) == (17, None)
    assert rb.stale(conn, {"rows": []}) == []
    held = refile.entries_held(conn, between, later=(heading,))
    assert held["written"] == [slug] and held["written_over"] == [slug]
    assert not held["unwritten"] and not held["drifted"]
    monkeypatch.setattr(refile, "LATER_LEDGERS", (heading,))
    assert ("entries", slug) in rb.taken_over(conn, between)
    n, left = rb.revert(conn, between)
    assert n == 0 and len(left) == 1 and tuple(conn.execute(
        f"SELECT regnal_year, {rfd.FLAG} FROM entries WHERE id = 2"
    ).fetchone()) == (17, None)
    n, left = rhy.revert(conn, heading)
    assert n == 2 and tuple(conn.execute(
        f"SELECT regnal_year, {rfd.FLAG} FROM entries WHERE id = 2"
    ).fetchone()) == (16, BETWEEN)


@pytest.mark.parametrize("opening,cls", [("sextodecimo. ", rhy.BETWEEN_CLAUSE),
                                         ("septimodecimo. ",
                                          rhy.BETWEEN_WRITTEN)])
def test_a_clause_cut_into_the_next_row_is_read_there(tmp_path, opening,
                                                      cls):
    """12 of the 14 rows' own clauses are cut into the next row's opening
    ("a. xv°", "a. r. n. xvij"): the year read there refuses or admits the
    row (the independent review of 2026-12-09)."""
    got = rhy.survey(_volume(tmp_path, _undated(", anno regni nri"),
                             opening=opening))
    assert _by(got)[SLUG % 2] == cls


def test_the_strict_readers_continuation_is_asked(tmp_path, monkeypatch):
    """Where `anno_names` reads nothing, the strict reader's reading of the
    clause cut into the next row is asked, as on the dated path."""
    monkeypatch.setattr(rhy.rfd, "anno_names", lambda *a: None)
    monkeypatch.setattr(rhy.rfd, "anno_continues_in_the_next_row",
                        lambda *a: 16)
    got = rhy.survey(_volume(tmp_path, _undated()))
    assert _by(got)[SLUG % 2] == rhy.BETWEEN_CLAUSE and not got["cells"]
