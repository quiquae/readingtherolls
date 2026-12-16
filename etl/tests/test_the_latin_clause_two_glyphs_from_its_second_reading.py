"""`etl.twindate`, slice 2 at two glyphs: a Latin writ whose own clause is
two misread glyphs from its second reading's.

Run 45 measured 22 Latin pairs framed by their neighbours and vouched for by
the running heads; 11 held a clause one glyph from the twin's (slice 2) and 8
a clause two glyphs from it (`\\i]` for `vij`, `xig.` for `xxj`, `Januahi`
for `Januarii`, `JulM` where the twin reads `Juhi`). Two glyphs admit many
days (`xig.` is one glyph from 12 and 19, two from 21), so the canonical's
own words cannot name the day: the day its print shows must be read on a
scan and recorded in `twin_days_seen.csv`, always. Its words must still read
as no other day, and a misread month must be nearer the twin's month's
printed form than any other month's. The fixture is slice 2's.
"""
from __future__ import annotations

from etl import twindate
from etl.tests.test_the_latin_clause_carried_from_a_second_reading import (
    CANON, READ, TWIN, _cells, _corpus, _survey)

CLAUSE = "Teste rege apud Clarend', {} die {}."
MONTH_READ = {CANON: 12}    # `Decembris`, read on the twin's scan


def _survey2(conn, tmp_path, seen_days=READ, seen_months=MONTH_READ):
    """Slice 2's survey, with the month its print shows as well as the day:
    at two glyphs the reading must name both (the review of run 47)."""
    aalt = tmp_path / "aalt"
    aalt.mkdir(exist_ok=True)

    def no_page(*a, **k):
        raise AssertionError("a Latin writ asks no page or day reader")
    return twindate.survey(conn, cache=str(tmp_path), aalt=str(aalt),
                           pages_for=no_page, days_for=no_page,
                           seen_days=seen_days, seen_months=seen_months,
                           seen_pages={})


def _twin_says(conn, day_word, month_word, iso):
    conn.execute("UPDATE entries SET entry_date = ?, year = ?, month = ?,"
                 " raw_date_text = ? WHERE id = 2",
                 (iso, int(iso[:4]), int(iso[5:7]),
                  f"{day_word} die {month_word}"))
    conn.execute("UPDATE entries SET entry_date = ? WHERE id = 4",
                 (iso[:8] + "%02d" % (int(iso[8:]) - 5),))
    conn.execute("UPDATE entries SET entry_date = ? WHERE id = 5",
                 (iso[:8] + "%02d" % (int(iso[8:]) + 5),))
    conn.execute("UPDATE entries SET entry_text = ? WHERE id = 3",
                 (f"19 HENRY III. {iso[:4]}.",))


def test_a_day_two_misread_glyphs_off_is_dated_once_its_print_is_read(
        tmp_path):
    """`\\y.` is `xv.` with both glyphs misread: it reads as no day."""
    got = _survey2(_corpus(tmp_path / "r.db",
                           clause=CLAUSE.format("\\y.", "Decembris")),
                   tmp_path)
    assert got["slugs"] == [CANON] and got["carried"] == {CANON: TWIN}
    assert got["classes"] == {twindate.LATIN_CARRIED_TWO: 1}
    assert _cells(got) == {("entry_date", "", "1234-12-15"),
                           ("year", "", "1234"), ("month", "", "12"),
                           ("date_confidence", "uncertain", "inferred"),
                           ("raw_date_text", "", "\\y. die Decembris")}
    assert all("two glyphs apart" in c["why"]
               and "read on a scan" in c["why"] for c in got["cells"])


def test_a_clause_two_glyphs_off_waits_for_the_day_its_print_shows(tmp_path):
    """Unread, or read as another day, it is held: two glyphs from `xv` are
    a dozen days, and the neighbours admit a week."""
    for n, seen in enumerate(({}, {CANON: 20})):
        got = _survey2(_corpus(tmp_path / f"r{n}.db",
                              clause=CLAUSE.format("\\y.", "Decembris")),
                      tmp_path, seen_days=seen)
        assert got["classes"] == {twindate.L_TWO_UNREAD: 1}, seen
        assert got["slugs"] == []


def test_two_glyphs_off_reading_as_another_day_are_refused(tmp_path):
    """`xvij` is two glyphs from `xv` and 17 of its own: two readings."""
    got = _survey2(_corpus(tmp_path / "r.db",
                          clause=CLAUSE.format("xvij.", "Decembris")),
                  tmp_path)
    assert got["classes"] == {twindate.L_OWN_READING: 1}


def test_a_month_two_misread_glyphs_off_naming_the_twins_alone_is_dated(
        tmp_path):
    """`Januahi` is Januarii with its r read as h and an i lost: two
    glyphs, and no other month's printed form is as near."""
    conn = _corpus(tmp_path / "r.db", clause=CLAUSE.format("xv.", "Januahi"))
    _twin_says(conn, "xv.", "Januarii", "1235-01-15")
    got = _survey2(conn, tmp_path, seen_months={CANON: 1})
    assert got["slugs"] == [CANON], got["classes"]
    assert ("raw_date_text", "", "xv. die Januahi") in _cells(got)


def test_a_month_two_glyphs_off_waits_for_the_month_its_print_shows(tmp_path):
    """Where only the month is misread, both readings already agree on the
    day: a reading of the day alone witnesses nothing new, so the month its
    print shows must be read too (the review of run 47: `nearest_months`
    alone is wrong on 76 of 395 calibration clauses, pulling abbreviations
    to May)."""
    conn = _corpus(tmp_path / "r.db", clause=CLAUSE.format("xv.", "Januahi"))
    _twin_says(conn, "xv.", "Januarii", "1235-01-15")
    for months in ({}, {CANON: 2}):
        got = _survey2(conn, tmp_path, seen_months=months)
        assert got["classes"] == {twindate.L_TWO_UNREAD: 1}, months


def test_a_month_word_far_from_every_printed_form_is_refused(tmp_path):
    """`Septemb` is one glyph from the twin's `Septembr` but three from
    Septembris, the nearest printed form: no reading of a month."""
    conn = _corpus(tmp_path / "r.db", clause=CLAUSE.format("xv.", "Septemb"))
    _twin_says(conn, "xv.", "Septembr", "1235-09-15")
    got = _survey2(conn, tmp_path, seen_months={CANON: 9})
    assert got["classes"] == {twindate.L_MONTHS: 1}


def test_the_module_compiles_with_warnings_as_errors():
    """A misread form quoted in a docstring (`\\i]`) is an invalid escape
    in a plain string literal (the review of run 47)."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        compile(open(twindate.__file__, encoding="utf-8").read(),
                twindate.__file__, "exec")


def test_a_month_as_near_two_months_is_refused(tmp_path):
    """`Jnuii` is two glyphs from Junii and two from Julii."""
    conn = _corpus(tmp_path / "r.db", clause=CLAUSE.format("xv.", "Jnuii"))
    _twin_says(conn, "xv.", "Junii", "1235-06-15")
    assert _survey2(conn, tmp_path)["classes"] == {twindate.L_MONTHS: 1}


def test_a_month_one_glyph_from_two_months_is_refused(tmp_path):
    """`Juiii` is one glyph from Junii and one from Julii: slice 2's one
    glyph is no witness to which, so it is refused there too."""
    conn = _corpus(tmp_path / "r.db", clause=CLAUSE.format("xv.", "Juiii"))
    _twin_says(conn, "xv.", "Junii", "1235-06-15")
    assert _survey2(conn, tmp_path, seen_days={})["classes"] \
        == {twindate.L_MONTHS: 1}


def test_a_month_read_right_beside_a_twin_that_misread_it_is_its_own(
        tmp_path):
    """The canonical reads `Julii`, the twin `Juhi` (its li read as h) and
    is dated July: the canonical's month is the twin's DATE's, so it is no
    reading of its own, though `Juhi` reads as no month."""
    conn = _corpus(tmp_path / "r.db", clause=CLAUSE.format("xv.", "Julii"))
    _twin_says(conn, "xv.", "Juhi", "1235-07-15")
    got = _survey2(conn, tmp_path, seen_months={CANON: 7})
    assert got["slugs"] == [CANON], got["classes"]
    assert got["classes"] == {twindate.LATIN_CARRIED_TWO: 1}


def test_a_month_read_as_another_month_is_refused_at_two_glyphs(tmp_path):
    """`Junii` is two glyphs from the twin's `Juhi` and June of its own,
    where the twin is dated July."""
    conn = _corpus(tmp_path / "r.db", clause=CLAUSE.format("xv.", "Junii"))
    _twin_says(conn, "xv.", "Juhi", "1235-07-15")
    assert _survey2(conn, tmp_path)["classes"] == {twindate.L_OWN_READING: 1}


def test_one_glyph_in_each_word_is_two_glyphs(tmp_path):
    """`xy.` and `Decembiis`: one misread glyph each, two in the clause, so
    the day its print shows must be read, as at two in one word."""
    conn = _corpus(tmp_path / "r.db", clause=CLAUSE.format("xy.", "Decembiis"))
    assert _survey2(conn, tmp_path, seen_days={})["classes"] \
        == {twindate.L_TWO_UNREAD: 1}
    assert _survey2(conn, tmp_path)["classes"] \
        == {twindate.LATIN_CARRIED_TWO: 1}


def test_the_one_glyph_path_is_unchanged(tmp_path):
    """Slice 2's own row, `xy.` for `xv.`: one glyph, its class and note."""
    got = _survey2(_corpus(tmp_path / "r.db"), tmp_path)
    assert got["classes"] == {twindate.LATIN_CARRIED: 1}
    assert all("one glyph apart" in c["why"] for c in got["cells"])


# Run 47's rehearsal: the 7 rows this slice dates become roots, so a second
# --apply carries slice 3's chains below them. The ledger note says whether
# a root was dated by this pass's slice 2 (one witness with its twin), and it
# must read the ledger the write goes through: a rehearsal's scratch copy,
# not the tracked file under data/aalt, or the rehearsal and the served write
# write different notes for the same cells.

def _ledger_naming_the_root(path):
    import csv
    from etl.tests import test_the_chain_carried_from_a_second_reading as ch
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["table", "row_id", "slug", "column",
                                          "old", "new", "why", "status",
                                          "proposed_by", "decided_by", "note"])
        w.writeheader()
        w.writerow({"table": "entries", "row_id": "1", "slug": ch.ROOT,
                    "column": "entry_date", "old": "", "new": "1234-12-15",
                    "why": "slice 2", "status": "acted",
                    "proposed_by": "etl.twindate", "decided_by": "etl.twindate",
                    "note": ""})
    return ch


def test_the_chain_note_reads_the_ledger_being_written(tmp_path):
    led = tmp_path / "scratch" / "twin_dates.csv"
    ch = _ledger_naming_the_root(led)
    conn = ch._corpus(tmp_path / "r.db")
    aalt = tmp_path / "aalt"
    aalt.mkdir()

    def no_page(*a, **k):
        raise AssertionError("a Latin writ asks no page or day reader")
    kw = dict(cache=str(tmp_path), aalt=str(aalt), pages_for=no_page,
              days_for=no_page, seen_days={}, seen_pages={},
              stream_for=lambda ident: ch._stream())
    named = twindate.survey(conn, ledger=str(led), **kw)
    assert sorted(named["slugs"]) == [ch.C1, ch.C2], named["classes"]
    assert all("so one witness with it" in c["why"] for c in named["cells"])
    unnamed = twindate.survey(conn, **kw)
    assert all("dated by it" in c["why"] and "one witness" not in c["why"]
               for c in unnamed["cells"])


def test_the_command_surveys_through_the_ledger_it_writes(tmp_path,
                                                          monkeypatch):
    from etl.tests import test_the_chain_carried_from_a_second_reading as ch
    ch._corpus(tmp_path / "r.db").close()
    asked = []

    class Stop(Exception):
        pass

    def spy(conn, cache, **kw):
        asked.append(kw.get("ledger"))
        raise Stop
    monkeypatch.setattr(twindate, "survey", spy)
    led = str(tmp_path / "scratch.csv")
    import pytest
    with pytest.raises(Stop):
        twindate.main([str(tmp_path / "r.db"), "--cache", str(tmp_path),
                       "--ledger", led])
    assert asked == [led]
