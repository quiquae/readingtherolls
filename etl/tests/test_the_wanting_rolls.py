"""The year a volume's text gives a row its year had stopped at.

`etl.wantingrolls` (2026-11-28). Over the served corpus it proposes 730 rows
of two Latin fine-roll volumes whose dates stopped at a gap in the surviving
rolls (633 re-dated, 97 left undated) and refuses one by name, 844's `-00236`,
which the fixed parser dates after John's death. These pin its guards on a
corpus of a few rows, with the parse handed to it: the parser itself is
proved over the seven texts in `etl/aalt/tests/test_a_gap_in_the_rolls.py`.
"""
from __future__ import annotations

import hashlib
import sqlite3

from etl import refile
from etl import regnalfromdate as rfd
from etl import wantingrolls as wr
from etl.aalt.reigns import regnal_of_day

TEXT = "the volume's text, as measured"
CODE = "fine/ia_test"


def _corpus(tmp_path, rows):
    conn = sqlite3.connect(tmp_path / "c.db")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
      CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
      CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
      CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
      CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,
        volume_id INTEGER, entry_order INTEGER, entry_text TEXT,
        entry_date TEXT, year INTEGER, month INTEGER, regnal_year INTEGER,
        regnal_year_from_date INTEGER, date_confidence TEXT,
        raw_date_text TEXT, roll_type_id INTEGER, monarch_id INTEGER);
      INSERT INTO volumes VALUES (1, 'fine/ia_test');
      INSERT INTO roll_types VALUES (1, 'fine');
      INSERT INTO monarchs VALUES (1, 'hen3'), (2, 'john');
    """)
    for i, r in enumerate(rows, 1):
        conn.execute("INSERT INTO entries VALUES (?,?,1,?,?,?,?,?,?,?,?,NULL,1,?)",
                     (i, r["slug"], i, r.get("text", "writ %d" % i),
                      r["date"], int(r["date"][:4]) if r["date"] else None,
                      int(r["date"][5:7]) if r["date"] else None,
                      r.get("regnal"), r.get("mark"), r.get("conf", "inferred"),
                      r.get("king", 1)))
    conn.commit()
    return conn


def _texts(tmp_path, text=TEXT):
    d = tmp_path / "texts"
    d.mkdir(exist_ok=True)
    (d / "test_djvu.txt").write_text(text, encoding="utf-8")
    return str(d)


VOLS = {CODE: ("test", "sub", hashlib.sha256(TEXT.encode()).hexdigest())}


def _parse(new):
    """A parse that gives row i the date new[i] (None: undated)."""
    def parse(text, identifier=None):
        assert text == TEXT and identifier == "test"
        out = []
        for i, d in enumerate(new, 1):
            out.append({"entry_text": "writ %d" % i, "entry_date": d,
                        "year": int(d[:4]) if d else None,
                        "month": int(d[5:7]) if d else None,
                        "date_source": "page heads agree" if d else None})
        return out
    return parse


def _survey(tmp_path, conn, new, volumes=VOLS):
    return wr.survey(conn, _texts(tmp_path), volumes, parse=_parse(new))


def _row(conn, slug):
    return dict(conn.execute("SELECT * FROM entries WHERE slug = ?",
                             (slug,)).fetchone())


def test_a_row_whose_year_stopped_takes_the_year_its_text_gives(tmp_path):
    conn = _corpus(tmp_path, [
        dict(slug="a", date="1236-01-08", regnal=20, mark=rfd.COUNTED),
        dict(slug="b", date="1236-03-01", regnal=20, mark=rfd.COUNTED)])
    before = [_row(conn, s) for s in "ab"]
    got = _survey(tmp_path, conn, ["1239-01-08", "1236-03-01"])
    assert got["slugs"] == ["a"] and got["classes"][wr.REDATED] == 1
    ledger = str(tmp_path / "l.csv")
    wr.apply(conn, got, ledger)
    a = _row(conn, "a")
    assert (a["entry_date"], a["year"]) == ("1239-01-08", 1239)
    assert a["regnal_year"] == regnal_of_day("hen3", "1239-01-08") == 23
    assert a["regnal_year_from_date"] == rfd.COUNTED      # still counted
    assert rfd.stale(conn) == []           # the counted gate reads it as its own
    assert _row(conn, "b") == before[1]
    # again: nothing to write
    assert _survey(tmp_path, conn, ["1239-01-08", "1236-03-01"])["cells"] == []
    wr.revert(conn, ledger)
    assert [_row(conn, s) for s in "ab"] == before


def test_a_row_its_text_leaves_undated_loses_its_date_and_counted_year(tmp_path):
    conn = _corpus(tmp_path, [dict(slug="a", date="1236-11-30", regnal=21,
                                   mark=rfd.COUNTED)])
    got = _survey(tmp_path, conn, [None])
    assert got["classes"][wr.UNDATED] == 1
    wr.apply(conn, got, str(tmp_path / "l.csv"))
    a = _row(conn, "a")
    assert a["entry_date"] is None and a["year"] is None
    assert a["date_confidence"] == "uncertain"           # decision 3
    assert a["regnal_year"] is None and a["regnal_year_from_date"] is None
    assert a["month"] == 11                              # the month stays read


def test_a_date_outside_its_kings_reign_is_refused_by_name(tmp_path):
    # 844's -00236: 26 December 1216, after John's death on 19 October
    conn = _corpus(tmp_path, [dict(slug="j", date="1208-12-26", regnal=10,
                                   mark=rfd.COUNTED, king=2)])
    assert regnal_of_day("john", "1216-12-26") is None
    got = _survey(tmp_path, conn, ["1216-12-26"])
    assert got["cells"] == [] and got["left"] == [(wr.OUTSIDE, "j")]


def test_a_row_whose_stored_text_is_not_the_text_read_is_left(tmp_path):
    conn = _corpus(tmp_path, [dict(slug="a", date="1236-01-08",
                                   text="another reading of writ 1")])
    got = _survey(tmp_path, conn, ["1239-01-08"])
    assert got["cells"] == [] and got["left"] == [(wr.TEXT_DIFFERS, "a")]
    # a text that differs where the date does not move is not a refusal
    assert _survey(tmp_path, conn, ["1236-01-08"])["left"] == []


def test_a_text_that_is_not_the_one_measured_is_not_read(tmp_path):
    conn = _corpus(tmp_path, [dict(slug="a", date="1236-01-08")])
    got = wr.survey(conn, _texts(tmp_path, "another text"), VOLS,
                    parse=_parse(["1239-01-08"]))
    assert got["volumes_read"] == 0 and got["cells"] == []
    assert got["unread"] == ["a"] and got["classes"][wr.NO_TEXT] == 1
    assert wr.main([str(tmp_path / "c.db"), "--texts",
                    str(tmp_path / "nowhere")]) == 2


def test_rows_and_a_parse_of_another_length_are_not_aligned(tmp_path):
    conn = _corpus(tmp_path, [dict(slug="a", date="1236-01-08")])
    got = _survey(tmp_path, conn, ["1239-01-08", "1239-02-01"])
    assert got["cells"] == [] and got["unread"] == ["a"]
    assert got["classes"][wr.NOT_ALIGNED] == 1


def test_an_uncertain_grade_and_a_stated_year_are_never_touched(tmp_path):
    conn = _corpus(tmp_path, [
        dict(slug="u", date="1208-07-01", conf="uncertain", king=2),
        dict(slug="s", date="1236-01-08", regnal=20, mark=None)])
    got = _survey(tmp_path, conn, ["1213-07-01", "1239-01-08"])
    cols = {(c["slug"], c["column"]) for c in got["cells"]}
    assert cols == {("u", "entry_date"), ("u", "year"),
                    ("s", "entry_date"), ("s", "year")}


def test_the_ledger_is_one_of_the_later_ledgers():
    # it writes over the counted pass's regnal years, which that ledger's
    # gate would otherwise read as drift
    assert wr.LEDGER in refile.LATER_LEDGERS


def test_a_run_without_the_text_keeps_the_proposals_it_cannot_judge(tmp_path):
    # the 2026-10-03 fault: a run that read no page withdrew every proposal
    # under a note saying the page no longer printed the year
    conn = _corpus(tmp_path, [dict(slug="a", date="1236-01-08")])
    ledger = str(tmp_path / "l.csv")
    wr.apply(conn, _survey(tmp_path, conn, ["1239-01-08"]), ledger,
             write=False)
    blind = wr.survey(conn, str(tmp_path / "nowhere"), VOLS,
                      parse=_parse(["1239-01-08"]))
    wr.apply(conn, blind, ledger)
    rows = refile.read_day_ledger(ledger)
    assert rows and {r["status"] for r in rows} == {"proposed"}
    assert _row(conn, "a")["entry_date"] == "1236-01-08"


def test_reverting_the_count_after_a_redate_leaves_the_recounted_row_whole(
        tmp_path, monkeypatch):
    """The counted pass's revert, run after this pass re-dated a row and
    counted its year again, must leave the row whole. Its ledger's
    `regnal_year` cell now holds this pass's count, so the revert left it by
    name, but put the untouched mark back: a counted year left unmarked,
    which `stated_regnal_sql` reads as the record's own and the counted gate
    never asks (the review of 2026-11-30: 585 rows of the served corpus)."""
    conn = _corpus(tmp_path, [{"slug": "a", "date": "1236-03-28"}])
    counted, wanting = str(tmp_path / "counted.csv"), str(tmp_path / "w.csv")
    monkeypatch.setattr(refile, "LATER_LEDGERS", (wanting,))
    assert rfd.apply(conn, rfd.survey(conn)["cells"], counted) == 2
    wr.apply(conn, _survey(tmp_path, conn, ["1246-03-28"]), wanting)
    row = _row(conn, "a")
    assert (row["entry_date"], row["regnal_year"], row[rfd.FLAG]) == \
        ("1246-03-28", 30, rfd.COUNTED)
    n, left = rfd.revert(conn, counted)
    row = _row(conn, "a")
    assert (row["regnal_year"], row[rfd.FLAG]) == (30, rfd.COUNTED)
    assert n == 0 and len(left) == 2 and all(" a " in s for s in left)
    assert not rfd.stale(conn)
    # in the right order, this pass first and the count second, every
    # original comes back
    wr.revert(conn, wanting)
    n, left = rfd.revert(conn, counted)
    row = _row(conn, "a")
    assert (row["entry_date"], row["regnal_year"], row[rfd.FLAG]) == \
        ("1236-03-28", None, None)
    assert n == 2 and not left
