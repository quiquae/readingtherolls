"""A volume may not be the evidence it is judged against.

`scripts/dates_fit_their_volume.py` reported "619 of 545,523 dated entries,
0.11%, within the ceiling of 0.20%" and had done since 2026-09-22. It took
the years from `volumes.title`, and for 168 of the corpus's 183 volumes that
year pair is MIN/MAX over that volume's own non-uncertain entries, written
there by `etl.aalt.ingest._apply_title_rule`. So most of the corpus was being
asked whether it agreed with itself, and the only entry that CAN fall outside
such a span is one already flagged `uncertain` -- measured on 2026-09-29, 19
of 19, no exceptions.

The numerator was real; the denominator was not. Against the only years in
this corpus that did not come from the entries they judge -- the spans
`etl.aalt.discover` read off the page PDFs' own metadata -- the same 474
entries are 1.03% of the 46,237 the check can actually judge, five times the
ceiling it was passing.

Underneath it was a second fault, which the rewritten check found on its
first run. 126 of the 619 were papal entries at 1198, and they were not a
date fault at all: the 1198 repair of 2026-09-29 restored 109 dates and
nothing recomputed the four stored titles and spans derived from them, so
four volumes went on advertising 1199 over entries beginning 1198-04-24.
Both the repair and its recount are in `docs/REBUILD_ORDER.md`'s "close the
books" step, in that order; the repair was run alone and NOTHING SAID SO.

What is tested here:

  * `spans_by_volume_code` is the one home of "which volumes have evidence
    outside their own entries", and `disagreements` reads it (the six it
    still finds are `test_a_volume_states_the_years_its_book_covers.py`);
  * `_retitle_stale_spans` re-derives a stale title, is idempotent, and
    REFUSES the volumes `etl.printed_spans` speaks for -- re-running the
    ingest rule over those would put the machine-read noise back;
  * `etl.verify.check_a_volume_advertises_the_span_it_holds` fails on a
    stored span and on a derived title that no longer match their entries,
    and does not judge a title read off the book;
  * the script keeps the two populations apart, and reports INCONCLUSIVE
    rather than a pass when no volume has a book-stated span at all.
"""
from __future__ import annotations

import importlib.util
import os
import sqlite3

from etl import printed_spans as ps
from etl.db import _retitle_stale_spans, recount_stored_totals
from etl.verify import FAIL, PASS, Checks, check_a_volume_advertises_the_span_it_holds

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "dates_fit", os.path.join(ROOT, "scripts", "dates_fit_their_volume.py"))
FIT = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(FIT)

# A volume code the candidates file really carries, so the "skip the volumes
# the book speaks for" test exercises the wiring and not a stub.
SPOKEN_FOR = "patent/ia_iowa_e3v11"
ITS_OWN = "papal/ia_calendarofentrie01lond"


def _corpus(volumes, entries) -> sqlite3.Connection:
    """volumes: (code, title, drs, dre); entries: (code, date, conf, year)."""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
                 " title TEXT, date_range_start TEXT, date_range_end TEXT,"
                 " entry_count INTEGER)")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
                 " entry_date TEXT, date_confidence TEXT, year INTEGER)")
    ids = {}
    for code, title, drs, dre in volumes:
        cur = conn.execute("INSERT INTO volumes (volume_code, title,"
                           " date_range_start, date_range_end, entry_count)"
                           " VALUES (?,?,?,?,0)", (code, title, drs, dre))
        ids[code] = cur.lastrowid
    for code, date, conf, year in entries:
        conn.execute("INSERT INTO entries (volume_id, entry_date, date_confidence,"
                     " year) VALUES (?,?,?,?)", (ids[code], date, conf, year))
    conn.execute("UPDATE volumes SET entry_count = (SELECT COUNT(*) FROM entries e"
                 " WHERE e.volume_id = volumes.id)")
    conn.commit()
    return conn


def _stale() -> sqlite3.Connection:
    """The four papal volumes' fault, in miniature: a restored date below the
    span the title still advertises."""
    return _corpus(
        [(ITS_OWN, "Papal Registers (1199–1304)", "1199-01-08", "1304-06-13")],
        [(ITS_OWN, "1198-04-28", "inferred", 1198),
         (ITS_OWN, "1199-01-08", "inferred", 1199),
         (ITS_OWN, "1304-06-13", "inferred", 1304)])


# ------------------------------------------------- one home for the mapping

def test_spans_by_volume_code_answers_only_for_a_book_that_states_its_years():
    got = ps.spans_by_volume_code([SPOKEN_FOR, ITS_OWN, "patent/ia_iowa_nope"])
    assert SPOKEN_FOR in got, "the candidates file no longer maps onto e3v11"
    assert ITS_OWN not in got
    assert "patent/ia_iowa_nope" not in got
    assert got[SPOKEN_FOR] == (1358, 1361)


def test_spans_by_volume_code_takes_the_spans_it_is_given():
    got = ps.spans_by_volume_code(["patent/ia_iowa_zz9"], {"zz9": (1300, 1310)})
    assert got == {"patent/ia_iowa_zz9": (1300, 1310)}


# ------------------------------------------------------- the stale re-derive

def test_a_stale_title_is_re_derived_from_its_own_entries():
    conn = _stale()
    assert _retitle_stale_spans(conn) == 1
    assert conn.execute("SELECT title FROM volumes").fetchone()[0] \
        == "Papal Registers (1198–1304)"


def test_re_deriving_a_title_is_idempotent():
    conn = _stale()
    _retitle_stale_spans(conn)
    assert _retitle_stale_spans(conn) == 0


def test_a_volume_the_book_speaks_for_is_never_re_derived():
    """The trap: `apply_title_rule` and `etl.printed_spans` both write this
    column, and the ingest rule is the one that produced the noise. Richard II
    vol. VI would go back to 1379-1399 for a book printed A.D. 1396-1399."""
    conn = _corpus(
        [(SPOKEN_FOR, "Patent Rolls, Edward III (1358–1361)", None, None)],
        [(SPOKEN_FOR, "1358-01-01", "inferred", 1358),
         (SPOKEN_FOR, "1364-01-01", "inferred", 1364)])   # a misread year
    assert _retitle_stale_spans(conn) == 0
    assert conn.execute("SELECT title FROM volumes").fetchone()[0] \
        == "Patent Rolls, Edward III (1358–1361)"


def test_the_trusted_years_decide_and_only_a_volume_with_none_falls_back():
    """The same rule as ingest, not a second copy: an `uncertain` year may not
    widen a title, but a volume holding nothing else must still state one."""
    conn = _corpus(
        [(ITS_OWN, "Papal Registers (1200–1300)", None, None)],
        [(ITS_OWN, "1250-01-01", "inferred", 1250),
         (ITS_OWN, "1001-01-01", "uncertain", 1001)])
    _retitle_stale_spans(conn)
    assert conn.execute("SELECT title FROM volumes").fetchone()[0] \
        == "Papal Registers (1250–1250)"

    conn = _corpus(
        [(ITS_OWN, "Papal Registers (1200–1300)", None, None)],
        [(ITS_OWN, "1001-01-01", "uncertain", 1001),
         (ITS_OWN, "1002-01-01", "uncertain", 1002)])
    _retitle_stale_spans(conn)
    assert conn.execute("SELECT title FROM volumes").fetchone()[0] \
        == "Papal Registers (1001–1002)"


def test_a_title_without_two_years_is_left_alone():
    conn = _corpus([(ITS_OWN, "Papal Registers", None, None)],
                   [(ITS_OWN, "1250-01-01", "inferred", 1250)])
    assert _retitle_stale_spans(conn) == 0


def test_the_recount_moves_the_span_and_the_title_together():
    conn = _stale()
    got = recount_stored_totals(conn, quiet=True)
    assert got["volume_spans"] == 1 and got["volume_titles"] == 1
    row = conn.execute("SELECT title, date_range_start FROM volumes").fetchone()
    assert row == ("Papal Registers (1198–1304)", "1198-04-28")


def test_a_span_whose_END_moved_is_counted_as_moved():
    """The counter compared only the START, so a span that moved at its end
    was rewritten and reported as untouched. Found on 2026-09-30 by the
    margin-year re-dating, which moved two volumes' ends -- `close/
    ia_cu31924091767933` from 1361-04-29 to 1354-08-07 -- while the recount
    printed `volume_spans 0 corrected`: a report that said less than it did."""
    code = "close/ia_cu31924091767933"
    conn = _corpus(
        [(code, "Close Rolls, Edward III (1328–1361)", "1328-06-18",
          "1361-04-29")],
        [(code, "1328-06-18", "inferred", 1328),
         (code, "1354-08-07", "inferred", 1354)])
    got = recount_stored_totals(conn, quiet=True)
    assert got["volume_spans"] == 1
    assert conn.execute("SELECT date_range_end FROM volumes").fetchone()[0] \
        == "1354-08-07"
    assert recount_stored_totals(conn, quiet=True)["volume_spans"] == 0


# ------------------------------------------------------------- the guard

def _run(conn) -> dict:
    ck = Checks()
    check_a_volume_advertises_the_span_it_holds(conn, ck)
    return {name: (status, detail) for status, name, detail in ck.results}


def test_the_guard_fails_on_a_stale_span_and_a_stale_title():
    got = _run(_stale())
    span = got["every volume's stored date range is the range of its entries"]
    title = got["every derived volume title states its own entries' years"]
    assert span[0] == FAIL and "1 of 1" in span[1]
    assert "recount_stored_totals" in span[1], "a failure must name its repair"
    assert title[0] == FAIL and "1 of 1" in title[1]


def test_the_guard_passes_once_the_recount_has_run():
    conn = _stale()
    recount_stored_totals(conn, quiet=True)
    assert all(s == PASS for s, _ in _run(conn).values())


def test_the_guard_reports_how_many_volumes_it_saw():
    """A corpus with no drift and a corpus with no volumes give the same zero."""
    conn = _stale()
    recount_stored_totals(conn, quiet=True)
    got = _run(conn)
    assert "1 volumes, none stale" in \
        got["every volume's stored date range is the range of its entries"][1]
    assert "1 derived titles, none stale" in \
        got["every derived volume title states its own entries' years"][1]


def test_the_guard_does_not_judge_a_title_read_off_the_book():
    conn = _corpus(
        [(SPOKEN_FOR, "Patent Rolls, Edward III (1358–1361)",
          "1358-01-01", "1364-01-01")],
        [(SPOKEN_FOR, "1358-01-01", "inferred", 1358),
         (SPOKEN_FOR, "1364-01-01", "inferred", 1364)])
    got = _run(conn)
    title = got["every derived volume title states its own entries' years"]
    assert title[0] == PASS
    assert "0 derived titles" in title[1] and "1 state a span read off" in title[1]


# -------------------------------------------------------------- the script

def test_the_script_keeps_the_two_populations_apart():
    conn = _corpus(
        [(SPOKEN_FOR, "Patent Rolls, Edward III (1358–1361)", None, None),
         (ITS_OWN, "Papal Registers (1199–1304)", None, None)],
        [(SPOKEN_FOR, "1331-01-01", "inferred", 1331),     # outside the book
         (SPOKEN_FOR, "1358-01-01", "inferred", 1358),
         (ITS_OWN, "1198-04-28", "inferred", 1198),        # a stale title
         (ITS_OWN, "1250-01-01", "uncertain", 1250),
         (ITS_OWN, "1199-01-08", "inferred", 1199)])
    got = FIT.survey(conn)
    assert got["printed"]["volumes"] == 1 and got["printed"]["outside"] == 1
    assert got["derived"]["volumes"] == 1 and got["derived"]["outside"] == 1
    # the one thing a volume compared against itself can still prove
    assert got["derived"]["not_uncertain"] == 1
    assert got["printed"]["total"] == 2 and got["derived"]["total"] == 3


def test_an_entry_outside_a_derived_span_is_no_finding_when_it_is_uncertain():
    conn = _corpus(
        [(ITS_OWN, "Papal Registers (1199–1304)", None, None)],
        [(ITS_OWN, "1199-01-08", "inferred", 1199),
         (ITS_OWN, None, "uncertain", 1001)])
    got = FIT.survey(conn)
    assert got["derived"]["outside"] == 1
    assert got["derived"]["not_uncertain"] == 0


def test_a_volume_stating_no_years_at_all_is_counted_as_such():
    conn = _corpus([(ITS_OWN, "Papal Registers", None, None)],
                   [(ITS_OWN, "1250-01-01", "inferred", 1250)])
    got = FIT.survey(conn)
    assert got["no_span_at_all"] == 1
    assert got["printed"]["volumes"] == 0 and got["derived"]["volumes"] == 0


def test_no_book_stated_span_is_inconclusive_and_never_a_pass(tmp_path, capsys):
    """The check this replaces would have printed 0.00% and returned 0."""
    path = str(tmp_path / "fixture.db")
    conn = _corpus([(ITS_OWN, "Papal Registers (1199–1304)", None, None)],
                   [(ITS_OWN, "1199-01-08", "inferred", 1199)])
    disk = sqlite3.connect(path)
    conn.backup(disk)
    disk.close()
    assert FIT.main(["--db", path]) == 3
    assert "INCONCLUSIVE" in capsys.readouterr().out
