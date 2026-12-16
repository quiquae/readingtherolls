"""Every reading of a priced sum is recorded, and rebuilds the ledger row it made.

The owner, 21 November 2026: "everything should be checkable and rigorous ... so that i can easily regenerate/check
against your work, especially if we find errors". The readings of 20 and 21 November had lived in a job's scratch
files; `data/aalt/price_glyph_readings.csv` now holds every one, and `price_glyphs.py write --check` rebuilds the
797 ledger rows they made from them alone, the same row for row. These hold the rebuild: a row spans the whole sum
its word stands in, a sum's mangled rest joins its row, and a check that cannot fail is no check."""
import csv
import sqlite3

from scripts import price_glyphs as pg

FIELDS = ["slug", "leaf", "read", "printed", "marks", "status", "decided_by", "note"]


def reading(slug, i, stored, read_as, decision="written", basis="eye+glyph", leaf="7", source="tess"):
    r = {f: "" for f in pg.READING_FIELDS}
    r.update(slug=slug, i=str(i), stored=stored, read_as=read_as, decision=decision, basis=basis, eye="3",
             votes="1.00", source=source, leaf=leaf, reader="a reader", date="2026-11-21")
    return r


def corpus(tmp_path, entries):
    db = tmp_path / "corpus.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE entries (slug TEXT, entry_text TEXT)")
    conn.executemany("INSERT INTO entries VALUES (?, ?)", entries)
    conn.commit()
    conn.close()
    return str(db)


def save(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def test_a_reading_spans_the_whole_sum_it_stands_in():
    words = "licence for 80 marks paid in the hanaper".split()
    assert pg.sum_spans(words, [2], " ".join(words)) == ([[2, 4, [2]]], [])
    printed, pence = pg.printed_of(words, {2: "30"}, 2, 4, 2)
    assert (printed, pence) == ("30 marks", 30 * 160)


def test_a_span_is_widened_until_it_stands_once():
    words = "of 80 marks and of 80 marks yearly".split()
    spans, lost = pg.sum_spans(words, [5], " ".join(words))
    assert spans == [[5, 8, [5]]] and lost == []                # "80 marks" twice; "80 marks yearly" once
    words = "80 marks 80 marks".split()
    assert pg.sum_spans(words, [0], " ".join(words)) == ([[0, 3, [0]]], [])


def test_the_mangled_rest_of_a_sum_joins_its_row():
    words = "of 28/. ON.8</. in which".split()
    reps = {1: "23l.", 2: "6s. 8d."}
    spans, lost = pg.sum_spans(words, [1, 2], " ".join(words))
    assert spans == [[1, 3, [1, 2]]] and lost == []
    assert pg.printed_of(words, reps, 1, 3, 1) == ("23l. 6s. 8d.", 23 * 240 + 6 * 12 + 8)


def test_a_note_names_the_fault_its_readings_read():
    three = reading("e-1", 2, "80", "30")
    half = reading("e-1", 3, "84d.", "8½d.", basis="eye-fraction", source="iiif", leaf="12")
    extra = reading("e-1", 4, "380s.", "30s.", basis="eye-extra", source="iiif", leaf="12")
    rest = reading("e-1", 5, "792.", "79l.", basis="eye-rest")
    assert pg.note_of([three, rest]).startswith("the flat-topped 3 read as 8: read as a 3")   # as the rows before
    assert pg.note_of([half]) == "read on the Archive's leaf 12: a printed fraction read as a figure: " \
                                 "the fraction read on its crop (votes 1.00)"
    assert pg.note_of([extra, rest]).startswith("read on the Archive's leaf 12: an 8 the page does not print: ")
    assert pg.note_of([three, half]).startswith("the flat-topped 3 read as 8 and a printed fraction read as a figure")


def test_a_row_is_found_by_its_words():
    words = "a fine of 80 marks and 80 marks".split()
    assert pg.find_span(words, "80 marks") == [3, 6]
    assert pg.find_span(words, "of 80 marks") == [2]


def test_the_check_rebuilds_a_row_and_finds_each_disagreement(tmp_path):
    db = corpus(tmp_path, [("e-1", "licence for 80 marks paid in the hanaper"), ("e-2", "a fine of 18l. 6s. 8d.")])
    readings = [reading("e-1", 2, "80", "30"), reading("e-2", 3, "18l.", "13l.", leaf="9")]
    ledger = [dict(slug="e-1", leaf="7", read="80 marks", printed="30 marks", marks="30", status="confirmed",
                   decided_by="x", note=""),
              dict(slug="e-2", leaf="9", read="18l. 6s. 8d.", printed="13l. 6s. 8d.", marks="20",
                   status="confirmed", decided_by="x", note="")]
    conn = sqlite3.connect(db)
    got = pg.realize(conn, readings, ledger)
    assert len(got["same"]) == 2 and not any(got[k] for k in ("differ", "new", "lost", "moved"))
    for field, value in (("printed", "80 marks"), ("marks", "80"), ("leaf", "8")):
        bad = [dict(r) for r in ledger]
        bad[0][field] = value
        assert len(pg.realize(conn, readings, bad)["differ"]) == 1, field
    assert len(pg.realize(conn, readings, ledger[1:])["new"]) == 1
    moved = [reading("e-1", 2, "81", "31")] + readings[1:]
    assert pg.realize(conn, moved, ledger)["moved"] == [("e-1", 2)]
    left = [reading("e-1", 2, "80", "80", decision="left", basis="eye")] + readings[1:]
    got = pg.realize(conn, left, ledger)                               # a reading left as stored makes no row
    assert len(got["same"]) == 1 and not got["differ"]


def test_write_appends_what_is_new_and_refuses_while_rows_disagree(tmp_path):
    db = corpus(tmp_path, [("e-1", "licence for 80 marks paid in the hanaper")])
    ledger, readings = tmp_path / "ledger.csv", tmp_path / "readings.csv"
    save(readings, [reading("e-1", 2, "80", "30")], pg.READING_FIELDS)
    save(ledger, [dict(slug="e-0", leaf="", read="x", printed="x", marks="", status="confirmed", decided_by="",
                       note="")], FIELDS)
    args = lambda check: type("A", (), dict(db=db, readings=str(readings), ledger=str(ledger), check=check))  # noqa
    assert pg.write(args(True)) == 1                                   # a row to add is a difference
    assert pg.write(args(False)) == 0
    rows = list(csv.DictReader(open(ledger, encoding="utf-8")))
    assert rows[-1]["read"] == "80 marks" and rows[-1]["printed"] == "30 marks" and rows[-1]["marks"] == "30"
    assert pg.write(args(True)) == 0                                   # and now the readings rebuild it
    save(readings, [reading("e-1", 2, "80", "50")], pg.READING_FIELDS)
    assert pg.write(args(False)) == 1                                  # nothing written while a row disagrees
    assert len(list(csv.DictReader(open(ledger, encoding="utf-8")))) == 2
    save(readings, [reading("e-1", 2, "80", "30", basis="a guess")], pg.READING_FIELDS)
    assert pg.write(args(True)) == 2                                   # a basis no rule names


def test_every_flag_must_be_accounted_for(tmp_path, capsys):
    flags, readings = tmp_path / "flags.csv", tmp_path / "readings.csv"
    save(flags, [dict(slug="e-1", i="2", word="80", votes="1.00", context="for 80 marks"),
                 dict(slug="e-2", i="5", word="18s.", votes="0.86", context="of 18s. 4d.")],
         ["slug", "i", "word", "votes", "context"])
    save(readings, [reading("e-1", 2, "80", "30")], pg.READING_FIELDS)
    args = type("A", (), dict(flags=str(flags), readings=str(readings)))
    assert pg.audit(args) == 1 and "UNREAD e-2 word 5" in capsys.readouterr().out
    save(readings, [reading("e-1", 2, "80", "30"), reading("e-2", 5, "18s.", "18s.", decision="left", basis="kept")],
         pg.READING_FIELDS)
    assert pg.audit(args) == 0
