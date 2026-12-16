"""A dorse row's face found by the membrane notes its scan prints.

`etl.regnalturnover --dorse` (2026-12-15) dated 27 of RLC I's 44 dorse rows
read a year late by the dated face of their own membrane, found by the
membrane number the corpus holds. It left 18. Read on their scans the same
day (`data/aalt/dorse_membranes_seen.csv`): the corpus holds a misread number
for the dorse note (`921` for 21), or for the face's note (`18` for 13, `2`
for 27, `1` for 17), or the djvu text lost a face note (`Memb. 24.`, `Memb.
17.`), or the face runs on into another roll's membrane of the same number.
So a reading names the number the dorse note over the row's dated act prints
and the first and last rows of that membrane's face, and the pass asks that
face. `docs/review/2026-12-12-the-dorse-runs-measured.md` §11.
"""
from __future__ import annotations

import csv

from etl import regnalturnover as rt
from etl import verify
from etl.tests.test_the_dorse_by_its_face import (LATE, P, _db, _face, _open,
                                                  _read)

FIELDS = ["slug", "stored", "printed", "face_first", "face_last", "leaves",
          "status", "read_by", "note"]


def _reading(slug, stored, printed, first, last, status="confirmed"):
    return {P + slug: dict(slug=P + slug, stored=stored, printed=printed,
                           face_first=P + first if first else "",
                           face_last=P + last if last else "",
                           status=status)}


def _ask(path, seen):
    return rt.dorse_proposals(_open(path), read=_read("d1"), seen=seen)


def test_a_misread_dorse_number_finds_its_face_by_the_number_its_scan_prints(
        tmp_path):
    path = _db(tmp_path, _face("21") + [("d1", "921", "1205-08-16", LATE)])
    cells, left = _ask(path, {})
    assert cells == [] and left[rt._DORSE_NO_FACE] == [P + "d1"]
    cells, left = _ask(path, _reading("d1", "921", "21", "f0", "f5"))
    got = {c["column"]: (c["old"], c["new"]) for c in cells}
    assert got["entry_date"] == ("1205-08-16", "1204-08-16")
    assert got["date_confidence"] == ("uncertain", "inferred")
    assert not left


def test_a_face_the_corpus_holds_under_another_number_is_found_by_its_reading(
        tmp_path):
    path = _db(tmp_path, _face("18") + [("d1", "13", "1205-08-16", LATE)])
    cells, left = _ask(path, {})
    assert cells == [] and left[rt._DORSE_NO_FACE] == [P + "d1"]
    cells, left = _ask(path, _reading("d1", "13", "13", "f0", "f5"))
    assert {c["column"]: c["new"] for c in cells}["entry_date"] == "1204-08-16"


def test_the_face_is_only_the_rows_its_reading_bounds(tmp_path):
    # another roll's membrane of the same number, a year before, which the
    # walk by the stored number reaches where it misses a roll's heading
    earlier = [(f"e{k}", "18", f"1203-08-{3 + 5 * k:02d}") for k in range(6)]
    path = _db(tmp_path, earlier + _face("18")
               + [("d1", "18", "1205-08-16", LATE)])
    cells, left = _ask(path, {})
    assert cells == [] and left[rt._DORSE_WIDE] == [P + "d1"]
    cells, left = _ask(path, _reading("d1", "18", "18", "f0", "f5"))
    assert {c["column"]: c["new"] for c in cells}["entry_date"] == "1204-08-16"


def test_a_reading_that_puts_its_act_on_the_face_leaves_the_row(tmp_path):
    path = _db(tmp_path, _face("18") + [("d1", "18", "1205-08-16", LATE)])
    assert _ask(path, {})[0]  # by the stored number it would move
    cells, left = _ask(path, _reading("d1", "18", "", "", ""))
    assert cells == [] and left[rt._DORSE_ON_FACE] == [P + "d1"]


def test_a_reading_made_beside_another_membrane_number_is_not_read(tmp_path):
    # the corpus now holds another number than the reading was made beside
    # (a re-parse read 921 as 21): the reading is set aside and the row is
    # asked by the corpus's own number, as with no reading
    path = _db(tmp_path, _face("21") + [("d1", "21", "1205-08-16", LATE)])
    stale = _reading("d1", "921", "27", "f2", "f3")
    cells, left = _ask(path, stale)
    assert cells == _ask(path, {})[0] and cells
    assert "read on its scan" not in cells[0]["why"]
    path = _db(tmp_path, _face("21") + [("d1", "13", "1205-08-16", LATE)],
               name="e.db")
    cells, left = _ask(path, _reading("d1", "921", "21", "f0", "f5"))
    assert cells == [] and left[rt._DORSE_NO_FACE] == [P + "d1"]


def test_a_face_its_reading_names_must_stand_above_the_row(tmp_path):
    path = _db(tmp_path, [("d1", "921", "1205-08-16", LATE)] + _face("21"))
    cells, left = _ask(path, _reading("d1", "921", "21", "f0", "f5"))
    assert cells == [] and left[rt._DORSE_SEEN_GONE] == [P + "d1"]


def test_an_undated_row_with_a_reading_takes_the_year_its_named_face_gives(
        tmp_path):
    # another roll's membrane of the same number a year before: the walk by
    # the corpus's number would offer that year too, the reading's face not
    earlier = [(f"e{k}", "21", f"1203-08-{3 + 5 * k:02d}") for k in range(6)]
    undated = ("u1", "921", None, {"raw_date_text": "xvj. die Aug.",
                                   "date_confidence": "uncertain"})
    path = _db(tmp_path, earlier + _face("21") + [
        ("d0", "921", "1205-08-14", LATE), undated,
        ("d2", "921", "1205-08-18", LATE)])
    seen = {}
    for s in ("d0", "u1", "d2"):
        seen.update(_reading(s, "921", "21", "f0", "f5"))
    cells, left = rt.dorse_proposals(_open(path), read=_read("d0", "d2"),
                                     seen=seen)
    got = {(c["slug"][-2:], c["column"]): c["new"] for c in cells}
    assert got[("u1", "entry_date")] == "1204-08-16"
    assert not left


def test_a_face_bound_the_volume_no_longer_holds_leaves_the_row(tmp_path):
    path = _db(tmp_path, _face("21") + [("d1", "921", "1205-08-16", LATE)])
    for first, last in (("f0", "zz"), ("zz", "f5"), ("f5", "f0")):
        cells, left = _ask(path, _reading("d1", "921", "21", first, last))
        assert cells == [] and left[rt._DORSE_SEEN_GONE] == [P + "d1"]


def test_a_face_its_reading_names_with_no_date_stood_by_is_no_witness(
        tmp_path):
    face = [(s, m, d, {"date_confidence": "uncertain"})
            for s, m, d in _face("25")]
    path = _db(tmp_path, face + [("d1", "25", "1205-08-16", LATE)])
    cells, left = _ask(path, _reading("d1", "25", "25", "f0", "f5"))
    assert cells == [] and left[rt._DORSE_SEEN_UNDATED] == [P + "d1"]


def test_a_face_its_reading_names_must_still_be_a_season(tmp_path):
    face = _face("13") + [("f9", "13", "1205-01-20")]
    path = _db(tmp_path, face + [("d1", "13", "1205-08-16", LATE)])
    cells, left = _ask(path, _reading("d1", "13", "13", "f0", "f9"))
    assert cells == [] and left[rt._DORSE_WIDE] == [P + "d1"]


def test_the_cells_name_the_membrane_its_scan_prints(tmp_path):
    path = _db(tmp_path, _face("21") + [("d1", "921", "1205-08-16", LATE)])
    cells, _ = _ask(path, _reading("d1", "921", "21", "f0", "f5"))
    why = cells[0]["why"]
    assert "m. 21" in why and "921" in why and "read on its scan" in why
    # where the note prints the number the corpus holds, the reading bounded
    # the face and says so, not that the numbers differ
    path = _db(tmp_path, _face("18") + [("d1", "13", "1205-08-16", LATE)],
               name="e.db")
    cells, _ = _ask(path, _reading("d1", "13", "13", "f0", "f5"))
    why = cells[0]["why"]
    assert "m. 13" in why and "corpus holds" not in why
    assert "read on its scan" in why


def test_only_a_confirmed_reading_is_read(tmp_path):
    led = tmp_path / "seen.csv"
    rows = [dict(slug=s, stored="2", printed="27", face_first="a",
                 face_last="b", leaves="627", status=st, read_by="x",
                 note="") for s, st in (("c", "confirmed"), ("p", "proposed"),
                                        ("r", "rejected"))]
    with open(led, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    assert set(rt.dorse_membranes_seen(str(led))) == {"c"}
    assert rt.dorse_membranes_seen(str(tmp_path / "none.csv")) == {}


def test_the_gate_reads_the_readings_and_passes_once_written(tmp_path,
                                                            monkeypatch):
    path = _db(tmp_path, _face("21") + [("d1", "921", "1205-08-16", LATE)])
    led = str(tmp_path / "dorse.csv")
    monkeypatch.setattr(rt, "DORSE_LEDGER", led)
    monkeypatch.setattr(rt, "dorse_readings", lambda path=None: _read("d1"))
    seen = _reading("d1", "921", "21", "f0", "f5")
    monkeypatch.setattr(rt, "dorse_membranes_seen", lambda path=None: seen)
    conn = _open(path)
    ck = verify.Checks()
    verify.check_no_dorse_row_stands_a_year_after_its_membranes_face(conn, ck)
    assert ck.results[-1][0] == verify.FAIL
    cells, _ = rt.dorse_proposals(conn)
    assert cells
    rt.apply_dorse(conn, cells, led)
    ck = verify.Checks()
    verify.check_no_dorse_row_stands_a_year_after_its_membranes_face(conn, ck)
    assert ck.results[-1][0] == verify.PASS


def test_the_tracked_readings_name_the_eighteen_the_face_left():
    with open(rt.DORSE_SEEN_LEDGER, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert list(rows[0]) == FIELDS
    left = {"06458", "07451", "07452", "07453", "07454", "07455", "08591",
            "08592", "08593", "08599", "09298", "10285", "10287", "10288",
            "10289", "10290", "11408", "11409"}
    assert {r["slug"] for r in rows} == {P + s for s in left}
    assert len(rows) == len(left)
    for r in rows:
        assert r["status"] in ("confirmed", "proposed", "rejected")
        for col in ("face_first", "face_last"):
            assert not r[col] or r[col].startswith(P)
        # a blank number is a row whose dated act stands on the face
        assert bool(r["printed"]) == bool(r["face_first"]) == bool(
            r["face_last"])
