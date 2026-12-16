"""A dorse row dated by the face of its own membrane.

The editors of Rotuli Litterarum Clausarum I print a roll's dorses after its
whole face, and the parser dated them by the face's last year: 44 rows read
on their scans (2026-12-09 to 12) stood a year late, graded `uncertain` by
name. A clerk wrote a membrane's dorse in the months he wrote its face, so
`etl.regnalturnover --dorse` asks the dated face of the row's own membrane
which of two years its day falls in. `docs/review/2026-12-12-the-dorse-runs-
measured.md` §9 and §10.
"""
from __future__ import annotations

import csv
import os
import sqlite3

import pytest

from etl import regnalturnover as rt
from etl import verify

VOL = rt.DORSE_VOLUMES[0]
P = "close-ia_rotuli-litterarum-clausarum-vol-1-"


def _db(tmp_path, rows, name="d.db"):
    """`rows`: (slug, membrane, date, {column: value})."""
    path = str(tmp_path / name)
    conn = sqlite3.connect(path)
    conn.executescript(f"""
        CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);
        CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);
        CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,
                              monarch_id INTEGER, title TEXT);
        CREATE TABLE entries (
          id INTEGER PRIMARY KEY, slug TEXT UNIQUE, volume_id INTEGER,
          roll_type_id INTEGER, monarch_id INTEGER, entry_order INTEGER,
          membrane TEXT, entry_date TEXT, year INTEGER, month INTEGER,
          regnal_year INTEGER, date_confidence TEXT, raw_date_text TEXT,
          entry_text TEXT, is_canonical INTEGER,
          regnal_year_from_date INTEGER);
        INSERT INTO monarchs VALUES (1, 'john'), (2, 'hen3');
        INSERT INTO roll_types VALUES (1, 'close');
        INSERT INTO volumes VALUES (1, '{VOL}', 1, 'Close Rolls');
    """)
    for i, (slug, membrane, date, *more) in enumerate(rows, start=1):
        e = dict(raw_date_text="xvj. die Aug.", entry_text=f"Rex {slug}.",
                 date_confidence="inferred" if date else "uncertain",
                 monarch_id=1, volume_id=1, roll_type_id=1, entry_order=i,
                 is_canonical=1, regnal_year=None, regnal_year_from_date=None)
        e.update(more[0] if more else {})
        y, m = (int(date[:4]), int(date[5:7])) if date else (None, None)
        cols = dict(id=i, slug=P + slug, membrane=membrane, entry_date=date,
                    year=y, month=m, **e)
        conn.execute(f"INSERT INTO entries ({', '.join(cols)}) VALUES"
                     f" ({', '.join('?' * len(cols))})", list(cols.values()))
    conn.commit()
    conn.close()
    return path


def _open(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _face(membrane="18", start=3):
    """Six face rows of a membrane of 6 John, 3 to 28 August 1204."""
    return [(f"f{k}", membrane, f"1204-08-{start + 5 * k:02d}")
            for k in range(6)]


LATE = {"date_confidence": "uncertain", "raw_date_text": "xvj. die Aug."}


def _read(*slugs):
    return {P + s for s in slugs}


def test_a_dorse_row_a_year_late_takes_the_year_its_membranes_face_names(tmp_path):
    path = _db(tmp_path, _face() + [("x1", "17", "1205-05-01"),
                                    ("d1", "18", "1205-08-16", LATE)])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    got = {c["column"]: (c["old"], c["new"]) for c in cells}
    # the ledger holds every cell as text, as refile._row writes it
    assert got == {"entry_date": ("1205-08-16", "1204-08-16"),
                   "year": ("1205", "1204"), "regnal_year": ("", "6"),
                   "date_confidence": ("uncertain", "inferred"),
                   "regnal_year_from_date": ("", "1")}
    assert not left


def test_a_row_no_reading_names_a_dorse_is_never_asked(tmp_path):
    path = _db(tmp_path, _face() + [("d1", "18", "1205-08-16", LATE)])
    cells, left = rt.dorse_proposals(_open(path), read=set())
    assert cells == [] and not left


def test_a_face_naming_the_year_it_holds_moves_nothing(tmp_path):
    face = [(f"f{k}", "18", f"1205-08-{3 + 5 * k:02d}") for k in range(6)]
    path = _db(tmp_path, face + [("d1", "18", "1205-08-16", LATE)])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == []
    assert left[rt._DORSE_HOLDS] == [P + "d1"]


def test_a_face_wider_than_a_season_names_no_year(tmp_path):
    face = _face() + [("f9", "18", "1205-01-20")]
    path = _db(tmp_path, face + [("d1", "18", "1205-08-16", LATE)])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == [] and left[rt._DORSE_WIDE] == [P + "d1"]


def test_a_day_far_from_its_face_in_either_year_is_left(tmp_path):
    path = _db(tmp_path, _face() + [
        ("d1", "18", "1205-11-16", dict(LATE, raw_date_text="xvj. die Nov."))])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == [] and left[rt._DORSE_FAR] == [P + "d1"]


def test_a_misread_membrane_number_finds_no_face(tmp_path):
    path = _db(tmp_path, _face() + [("d1", "921", "1205-08-16", LATE)])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == [] and left[rt._DORSE_NO_FACE] == [P + "d1"]


def test_the_face_is_never_sought_above_its_rolls_heading(tmp_path):
    head = ("h1", "1", "1205-05-20",
            {"entry_text": "ROTULUS Litterarum Clausarum de anno septimo."})
    path = _db(tmp_path, _face() + [head, ("d1", "18", "1205-08-16", LATE)])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == [] and left[rt._DORSE_NO_FACE] == [P + "d1"]


def test_a_graded_row_of_the_face_is_no_witness(tmp_path):
    face = [(s, m, d, {"date_confidence": "uncertain"})
            for s, m, d in _face()]
    path = _db(tmp_path, face + [("d1", "18", "1205-08-16", LATE)])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == [] and left[rt._DORSE_NO_FACE] == [P + "d1"]


def test_an_undated_row_between_two_read_rows_takes_its_own_day(tmp_path):
    path = _db(tmp_path, _face() + [
        ("d1", "19", "1205-08-16", LATE),
        ("u1", "18", None, {"raw_date_text": "xxv. die Áug."}),
        ("d2", "18", "1205-09-06", dict(LATE, raw_date_text="vj. die Sept."))])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1", "d2"))
    got = {c["column"]: c["new"] for c in cells if c["slug"] == P + "u1"}
    assert got["entry_date"] == "1204-08-25" and got["month"] == "8"
    assert got["regnal_year"] == "6" and got["date_confidence"] == "inferred"


def test_an_undated_row_with_one_read_neighbour_is_not_asked(tmp_path):
    path = _db(tmp_path, _face() + [
        ("u1", "18", None, {"raw_date_text": "xxv. die Áug."}),
        ("d2", "18", "1205-09-06", dict(LATE, raw_date_text="vj. die Sept."))])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d2"))
    assert not any(c["slug"] == P + "u1" for c in cells)


def test_a_new_day_its_own_anno_refutes_is_left(tmp_path):
    path = _db(tmp_path, _face() + [
        ("d1", "18", "1205-08-16",
         dict(LATE, entry_text="Rex. T. me ipo xvj. die Aug. anno regni"
                               " nri septimo."))])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == [] and left[rt._DORSE_ANNO] == [P + "d1"]


def test_a_volume_not_named_is_never_asked(tmp_path, monkeypatch):
    path = _db(tmp_path, _face() + [("d1", "18", "1205-08-16", LATE)])
    monkeypatch.setattr(rt, "DORSE_VOLUMES", ("close/ia_another",))
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == [] and not left


def test_more_than_the_class_measured_refuses(tmp_path, monkeypatch):
    path = _db(tmp_path, _face() + [("d1", "18", "1205-08-16", LATE)])
    monkeypatch.setattr(rt, "MAX_DORSE", 0)
    with pytest.raises(rt.TooManyDorse):
        rt.dorse_proposals(_open(path), read=_read("d1"))


def test_the_readings_are_the_marks_a_scan_read_on_a_dorse(tmp_path):
    led = tmp_path / "marks.csv"
    fields = ["table", "row_id", "slug", "column", "old", "new", "why",
              "status", "proposed_by", "decided_by", "note"]
    base = dict(table="entries", row_id="1", column="date_confidence",
                old="inferred", new="uncertain", status="acted",
                proposed_by="etl.sequence", decided_by="", note="")
    rows = [dict(base, slug="a", why="read on its scan: RLC I's dorse of 6"
                                     " John"),
            dict(base, slug="b", why="read on its scan: its clause prints"
                                     " 5 May"),
            dict(base, slug="c", why="RLC I's Henry III dorses, by a rule"),
            dict(base, slug="d", why="read on its scan: the dorse",
                 status="withdrawn"),
            dict(base, slug="e", why="read on its scan: Henry III dorses",
                 column="regnal_year")]
    with open(led, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    assert rt.dorse_readings(str(led)) == {"a"}
    assert rt.dorse_readings(str(tmp_path / "none.csv")) == set()


def test_the_write_is_put_back_whole(tmp_path):
    path = _db(tmp_path, _face() + [("d1", "18", "1205-08-16", LATE)])
    led = str(tmp_path / "dorse.csv")
    conn = _open(path)
    before = [tuple(r) for r in conn.execute("SELECT * FROM entries")]
    cells, _ = rt.dorse_proposals(conn, read=_read("d1"))
    assert rt.apply_dorse(conn, cells, led) == 5
    assert conn.execute("SELECT entry_date FROM entries WHERE slug = ?",
                        (P + "d1",)).fetchone()[0] == "1204-08-16"
    again, _ = rt.dorse_proposals(conn, read=_read("d1"))
    assert again == []
    assert rt.revert_dorse(conn, led)[0] == 5
    assert [tuple(r) for r in conn.execute("SELECT * FROM entries")] == before


def test_the_gate_fails_on_a_row_it_would_move_and_passes_after(tmp_path,
                                                                 monkeypatch):
    path = _db(tmp_path, _face() + [("d1", "18", "1205-08-16", LATE)])
    led = str(tmp_path / "dorse.csv")
    monkeypatch.setattr(rt, "DORSE_LEDGER", led)
    monkeypatch.setattr(rt, "dorse_readings",
                        lambda path=None: _read("d1"))
    conn = _open(path)
    ck = verify.Checks()
    verify.check_no_dorse_row_stands_a_year_after_its_membranes_face(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    cells, _ = rt.dorse_proposals(conn)
    rt.apply_dorse(conn, cells, led)
    ck = verify.Checks()
    verify.check_no_dorse_row_stands_a_year_after_its_membranes_face(conn, ck)
    assert ck.results[-1][0] == verify.PASS
    conn.execute("UPDATE entries SET entry_date = '1205-08-16' WHERE slug = ?",
                 (P + "d1",))
    ck = verify.Checks()
    verify.check_no_dorse_row_stands_a_year_after_its_membranes_face(conn, ck)
    assert ck.results[-1][0] == verify.FAIL


def test_the_ledger_is_a_later_one_for_the_passes_it_writes_over():
    from etl import refile
    assert rt.DORSE_LEDGER in refile.LATER_LEDGERS
    assert os.path.basename(rt.DORSE_LEDGER) == "dorse_face_dates.csv"


def test_the_command_takes_the_flag_alone(tmp_path, capsys):
    path = _db(tmp_path, _face())
    with pytest.raises(SystemExit):
        rt.main([path, "--dorse", "--ascension"])
    with pytest.raises(SystemExit):
        rt.main([path, "--dorse", "--volume", "x"])


def test_a_second_reading_is_never_asked(tmp_path):
    path = _db(tmp_path, _face() + [("d1", "18", "1205-08-16",
                                     dict(LATE, is_canonical=0))])
    cells, left = rt.dorse_proposals(_open(path), read=_read("d1"))
    assert cells == [] and not left


def test_a_row_of_another_volume_is_never_asked(tmp_path):
    path = _db(tmp_path, _face() + [("d1", "18", "1205-08-16", LATE)])
    conn = _open(path)
    conn.execute("INSERT INTO volumes VALUES (2, 'close/ia_another', 1, 'x')")
    conn.execute("UPDATE entries SET volume_id = 2")
    cells, left = rt.dorse_proposals(conn, read=_read("d1"))
    assert cells == [] and not left
