"""CATMuS's reading of a page is added beside an entry, never written over it.

`etl.catmuspages` places each entry of six Latin record editions on the page
CATMuS read, by the entry's rare words and the book's order, and asks the
entry's own words to witness every placement (its docstring has the measured
case). These tests pin the four steps, the refusals, and the promise the owner
was given on 1 December: both readings kept, `entries` never touched.
"""
from __future__ import annotations

import csv
import os
import sqlite3

import pytest

import etl.catmuspages as cp

IDENT = "testvol-1"


def word(i: int) -> str:
    """A pseudo-word of letters only, distinct for every i."""
    out = ""
    for _ in range(5):
        out += chr(97 + i % 26)
        i //= 26
    return out


def page_text(p: int) -> str:
    """Page p prints thirty words no other page prints, and the formula."""
    return "Rex vicecomiti salutem. " + " ".join(word(1000 * p + j) for j in range(30))


def on(p: int, *js: int) -> str:
    """An entry's text made of page p's own words j."""
    return "Precipimus tibi quod " + " ".join(word(1000 * p + j) for j in js)


@pytest.fixture
def corpus(tmp_path):
    """A one-volume corpus, its CATMuS pages and a ledger path, built per test."""
    def build(pages: dict[int, str], texts: list[str]):
        db = tmp_path / "corpus.db"
        conn = sqlite3.connect(db)
        conn.executescript("""
            CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);
            CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,
                                  slug TEXT, entry_text TEXT);
            CREATE TABLE persons (id INTEGER PRIMARY KEY, name TEXT);
        """)
        conn.execute("INSERT INTO volumes VALUES (7, ?)", (f"close/ia_{IDENT}",))
        for n, t in enumerate(texts, start=1):
            conn.execute("INSERT INTO entries VALUES (?, 7, ?, ?)",
                         (100 + n, f"close-ia_{IDENT}-{n:05d}", t))
        conn.execute("INSERT INTO persons VALUES (1, 'Hubert de Burgo')")
        conn.commit()
        conn.close()
        cat = tmp_path / "catmus"
        (cat / IDENT).mkdir(parents=True)
        for leaf, t in pages.items():
            (cat / IDENT / f"{IDENT}_leaf{leaf}.cat.txt").write_text(t, encoding="utf-8")
        return str(db), str(cat), str(tmp_path / "ledger.csv")
    return build


def placed(db, cat, ledger=None):
    conn = sqlite3.connect(db)
    rows = cp.plan(conn, cat, ledger)[0]["rows"]
    conn.close()
    return {cp.entry_number(r["slug"]): r for r in rows}


def links(db):
    conn = sqlite3.connect(db)
    out = {}
    for eid, leaf, how in conn.execute(
            "SELECT entry_id, leaf, how FROM entry_catmus_pages ORDER BY entry_id, leaf"):
        out.setdefault(eid - 100, []).append(leaf)
    conn.close()
    return out


FIVE = {p: page_text(p) for p in range(1, 6)}


# -- the readings meet -------------------------------------------------------

def test_the_two_readings_of_one_writ_fold_to_the_same_words():
    """The module docstring's own case, rotuli-litterarum-clausarum-vol-1-03125."""
    stored = "Rex R. Vié de Abizun 4€. Mandam? vob rogantes"
    catmus = "REX R. Viẽ de Abizun te. Mandamꝯ vob rogantes"
    assert cp.words(stored) == cp.words(catmus) == ["abizun", "mandam", "rogantes"]


def test_the_abbreviation_letters_fold_to_the_letters_they_carry():
    assert cp.fold("ꝑ ꝓ ꝗ ꝙ ⁊") == "p p q q et"


# -- steps 1 to 3 -------------------------------------------------------------

def test_an_entry_is_pinned_to_the_page_its_rare_words_name(corpus):
    db, cat, _ = corpus(FIVE, [on(1, 0, 1, 2), on(2, 0, 1, 2), on(3, 0, 1, 2)])
    got = placed(db, cat)
    assert [(got[n]["leaves"], got[n]["how"]) for n in (1, 2, 3)] == [
        ([1], "anchored"), ([2], "anchored"), ([3], "anchored")]


def test_fewer_rare_words_than_asked_pin_nothing():
    ents = [(1, "s-00001", on(1, 0, 1)), (2, "s-00002", on(2, 5)), (3, "s-00003", on(3, 0, 1))]
    assert cp.align(ents, FIVE, min_rare=1)[1]["how"] == "anchored"
    assert cp.align(ents, FIVE, min_rare=2)[1]["how"] != "anchored"


def test_an_entry_with_no_rare_word_is_placed_by_order_not_pinned(corpus):
    db, cat, _ = corpus(FIVE, [on(2, 0, 1), "Teste rege, apud Westmonasterium.", on(2, 3, 4)])
    assert placed(db, cat)[2]["how"] == "between, one page"


def test_a_page_named_as_often_as_another_pins_neither(corpus):
    """Two rare words, each printed on pages 2 and 3: every vote is a tie."""
    pages = dict(FIVE)
    pages[2] += " zzzaa zzzab"
    pages[3] += " zzzaa zzzab"
    db, cat, _ = corpus(pages, [on(1, 0, 1), "Precipimus zzzaa zzzab", on(4, 0, 1)])
    assert placed(db, cat)[2]["how"] != "anchored"


def test_a_page_holding_under_the_share_of_the_rare_words_pins_nothing():
    """Page 2 holds 2 of 4 rare words, more than any other page: a pin at a
    share of a half, none above it."""
    ents = [(1, "s-00001", on(1, 0, 1)),
            (2, "s-00002", on(2, 0, 1) + " " + on(3, 5) + " " + on(4, 5)),
            (3, "s-00003", on(5, 0, 1))]
    assert cp.align(ents, FIVE, share=0.5)[1]["how"] == "anchored"
    assert cp.align(ents, FIVE, share=0.6)[1]["how"] != "anchored"


def test_a_pin_against_the_book_order_is_dropped_and_named(corpus):
    texts = [on(1, 0, 1), on(2, 0, 1), on(5, 9, 10), on(3, 0, 1), on(4, 0, 1), on(5, 0, 1)]
    db, cat, _ = corpus(FIVE, texts)
    got = placed(db, cat)
    assert got[3]["how"] == "between, a page turn" and got[3]["leaves"] == [2, 3]
    assert "off the book's order" in got[3]["why"]
    assert [got[n]["leaves"] for n in (1, 2, 4, 5, 6)] == [[1], [2], [3], [4], [5]]


def test_between_two_pins_on_one_page_is_that_page(corpus):
    db, cat, _ = corpus(FIVE, [on(2, 0, 1), "Teste ut supra.", on(2, 3, 4)])
    got = placed(db, cat)[2]
    assert (got["leaves"], got["how"]) == ([2], "between, one page")


def test_between_pins_on_consecutive_pages_is_both_pages(corpus):
    db, cat, _ = corpus(FIVE, [on(2, 0, 1), "Teste ut supra.", on(3, 0, 1)])
    got = placed(db, cat)[2]
    assert (got["leaves"], got["how"]) == ([2, 3], "between, a page turn")


def test_pins_further_apart_refuse_the_entry_between_them(corpus):
    db, cat, _ = corpus(FIVE, [on(1, 0, 1), "Teste ut supra.", on(3, 0, 1)])
    got = placed(db, cat)[2]
    assert got["leaves"] == [] and got["how"] == cp.REFUSED
    assert got["why"] == "anchors 2 pages apart (1 to 3)"


def test_an_entry_before_the_first_pin_or_after_the_last_is_refused(corpus):
    db, cat, _ = corpus(FIVE, ["Teste rege.", on(2, 0, 1), on(3, 0, 1), "Teste rege."])
    got = placed(db, cat)
    for n in (1, 4):
        assert got[n]["leaves"] == [] and got[n]["why"] == "before the first anchor or after the last"


def test_an_entry_whose_slug_gives_no_order_is_refused():
    rows = cp.align([(1, "close-ia_x-nonumber", on(1, 0, 1))], {1: page_text(1)})
    assert rows[0]["leaves"] == [] and "no place in the book's order" in rows[0]["why"]


# -- step 4, the witness ------------------------------------------------------

def test_the_witness_refuses_a_page_whose_neighbour_holds_more_of_the_words():
    rows = [{"entry_id": 1, "slug": "s-00001", "leaves": [2], "how": "between, one page", "why": ""}]
    got = cp.witness(rows, FIVE, {1: on(3, 9)})[0]
    assert got["leaves"] == [] and got["why"] == "its words sit better on leaf 3 (1 against 0)"


def test_the_witness_keeps_the_reason_a_pin_was_dropped(corpus):
    db, cat, _ = corpus(FIVE, [on(2, 0, 1), on(3, 9), on(2, 3, 4)])
    got = placed(db, cat)[2]
    assert got["leaves"] == []
    assert got["why"] == ("its words sit better on leaf 3 (1 against 0);"
                          " its own words pinned a page off the book's order")


def test_the_witness_keeps_a_tie(corpus):
    db, cat, _ = corpus(FIVE, [on(2, 0, 1), "Teste ut supra.", on(2, 3, 4)])
    assert placed(db, cat)[2]["leaves"] == [2]


def test_the_witness_asks_only_the_pages_either_side():
    """A page two away is no neighbour: the entry's words there do not refuse it."""
    rows = [{"entry_id": 1, "slug": "s-00001", "leaves": [2], "how": "between, one page", "why": ""}]
    kept = cp.witness(rows, FIVE, {1: on(4, 0, 1, 2)})
    assert kept[0]["leaves"] == [2]


# -- the write ----------------------------------------------------------------

def _schema(db):
    conn = sqlite3.connect(db)
    out = sorted(conn.execute("SELECT type, name FROM sqlite_master"))
    conn.close()
    return out


def _dump(db, table):
    conn = sqlite3.connect(db)
    out = list(conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2"))
    conn.close()
    return out


TEXTS = [on(1, 0, 1), "Teste ut supra.", on(2, 0, 1), on(3, 9), on(2, 3, 4),
         on(3, 0, 1), "Teste ut supra.", on(4, 0, 1)]


def test_a_report_writes_nothing(corpus, capsys):
    db, cat, ledger = corpus(FIVE, TEXTS)
    before = _schema(db), _dump(db, "entries"), os.path.getmtime(db)
    assert cp.main([db, "--catmus-dir", cat, "--ledger", ledger]) == 0
    assert (_schema(db), _dump(db, "entries"), os.path.getmtime(db)) == before
    assert not os.path.exists(ledger)
    assert "nothing written" in capsys.readouterr().out


def test_apply_adds_two_tables_and_moves_nothing_else(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    schema, entries, persons = _schema(db), _dump(db, "entries"), _dump(db, "persons")
    assert cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"]) == 0
    added = sorted(set(_schema(db)) - set(schema))
    assert added == [("index", "entry_catmus_pages_entry"),
                     ("index", "sqlite_autoindex_catmus_pages_1"),
                     ("index", "sqlite_autoindex_entry_catmus_pages_1"),
                     ("table", "catmus_pages"), ("table", "entry_catmus_pages")]
    assert set(schema) <= set(_schema(db))
    assert _dump(db, "entries") == entries and _dump(db, "persons") == persons
    assert [r[1] for r in _dump(db, "catmus_pages")] == [1, 2, 3, 4, 5]
    assert links(db) == {1: [1], 2: [1, 2], 3: [2], 5: [2], 6: [3], 7: [3, 4], 8: [4]}


def test_every_entry_has_one_ledger_row_and_only_placed_rows_acted(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    with open(ledger, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert sorted(int(r["entry_id"]) - 100 for r in rows) == list(range(1, 9))
    assert {r["status"] for r in rows if r["leaves"]} == {cp.ACTED}
    assert {r["status"] for r in rows if not r["leaves"]} == {cp.REFUSED}
    assert all(r["decided_by"] == cp.DECIDED_BY for r in rows)


def test_again_writes_the_same_bytes_and_rows(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    first = open(ledger, "rb").read(), _dump(db, "catmus_pages"), _dump(db, "entry_catmus_pages")
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    assert (open(ledger, "rb").read(), _dump(db, "catmus_pages"),
            _dump(db, "entry_catmus_pages")) == first


def test_revert_drops_both_tables_and_a_reapply_restores_them(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    schema, entries = _schema(db), _dump(db, "entries")
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    applied = _dump(db, "catmus_pages"), _dump(db, "entry_catmus_pages")
    assert cp.main([db, "--revert"]) == 0
    assert _schema(db) == schema and _dump(db, "entries") == entries
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    assert (_dump(db, "catmus_pages"), _dump(db, "entry_catmus_pages")) == applied


def test_a_write_that_moved_an_entry_is_rolled_back_whole(corpus, monkeypatch):
    db, cat, ledger = corpus(FIVE, TEXTS)
    schema, entries = _schema(db), _dump(db, "entries")
    monkeypatch.setattr(cp, "SCHEMA", cp.SCHEMA + "UPDATE entries SET entry_text = 'x' WHERE id = 101;")
    with pytest.raises(SystemExit, match="entries changed inside this write"):
        cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    assert _schema(db) == schema and _dump(db, "entries") == entries
    assert not os.path.exists(ledger)


def test_a_row_a_person_rejected_is_kept_and_its_entry_shown_no_page(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    with open(ledger, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        if r["entry_id"] == "103":
            r.update(status=cp.REJECTED, decided_by="the owner", why="page 2 is wrong")
    with open(ledger, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cp.LEDGER_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    with open(ledger, encoding="utf-8", newline="") as fh:
        after = {r["entry_id"]: r for r in csv.DictReader(fh)}
    assert after["103"] == next(r for r in rows if r["entry_id"] == "103")
    assert 3 not in links(db) and 5 in links(db)


# -- refusals that are sentences ---------------------------------------------

def test_planning_without_readings_is_a_sentence_not_a_traceback(corpus, tmp_path):
    db, _cat, _ledger = corpus(FIVE, TEXTS)
    with pytest.raises(SystemExit, match="no CATMuS readings at"):
        cp.plan(sqlite3.connect(db), str(tmp_path / "absent"))


def test_a_reading_naming_no_volume_is_an_error_never_skipped(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    os.makedirs(os.path.join(cat, "no-such-volume"))
    with pytest.raises(SystemExit, match="no-such-volume: 0 volumes match"):
        cp.main([db, "--catmus-dir", cat, "--ledger", ledger])


def test_the_database_is_required():
    with pytest.raises(SystemExit) as e:
        cp.main([])
    assert e.value.code == 2


def test_an_absent_database_is_refused_and_not_created(tmp_path):
    db = str(tmp_path / "absent.db")
    assert cp.main([db, "--apply"]) == 2
    assert not os.path.exists(db)


# -- the gate a build asks ----------------------------------------------------

def _gate(db, ledger, monkeypatch):
    from etl import verify as V
    monkeypatch.setattr(cp, "LEDGER", ledger)
    ck = V.Checks()
    conn = sqlite3.connect(db)
    V.check_every_catmus_page_beside_an_entry_was_placed_there(conn, ck)
    conn.close()
    assert len(ck.results) == 1
    return ck.results[0]


@pytest.fixture
def applied(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    return db, ledger


def test_the_gate_passes_a_corpus_the_pass_wrote_and_says_how_much_it_saw(applied, monkeypatch):
    status, _name, detail = _gate(*applied, monkeypatch)
    assert status == "PASS"
    assert detail == ("9 links over 8 entries of the volumes read, each on the leaves its"
                      " ledger row names (7 placed)")


def test_the_gate_leaves_a_corpus_without_the_layer_to_the_layer_check(corpus, monkeypatch):
    db, _cat, ledger = corpus(FIVE, TEXTS)
    assert _gate(db, ledger, monkeypatch)[0] == "WARN"


@pytest.mark.parametrize("break_it, says", [
    ("DELETE FROM catmus_pages WHERE leaf = 4", "2 links name a page CATMuS never read"),
    ("UPDATE entry_catmus_pages SET volume_id = 8 WHERE entry_id = 101",
     "1 links sit in another volume than their entry"),
    ("INSERT INTO entries VALUES (200, 7, 'close-ia_testvol-1-00009', 'Teste rege.')",
     "1 entries of a volume CATMuS read are not in its ledger"),
    ("DELETE FROM entry_catmus_pages WHERE entry_id = 105",
     "1 entries show other pages than their ledger row names"),
    ("UPDATE entry_catmus_pages SET leaf = 4 WHERE entry_id = 101",
     "1 entries show other pages than their ledger row names"),
    ("UPDATE entries SET id = 300 WHERE id = 108",
     "1 ledger rows name another id than their entry's"),
])
def test_the_gate_fails_each_way_a_page_can_stop_being_the_one_placed(applied, monkeypatch,
                                                                      break_it, says):
    db, ledger = applied
    conn = sqlite3.connect(db)
    conn.execute(break_it)
    conn.commit()
    conn.close()
    status, _name, detail = _gate(db, ledger, monkeypatch)
    assert status == "FAIL" and says in detail and "etl.catmuspages <db> --apply" in detail


def test_the_gate_fails_a_page_a_person_rejected_until_the_pass_runs_again(applied, monkeypatch):
    db, ledger = applied
    with open(ledger, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        if r["entry_id"] == "103":
            r["status"] = cp.REJECTED
    with open(ledger, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cp.LEDGER_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    status, _name, detail = _gate(db, ledger, monkeypatch)
    assert status == "FAIL" and "1 entries show other pages than their ledger row names" in detail


# -- what a person decided, and what the review of 2 December found ------------

def _ledger_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _save(path, rows, bom=False):
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cp.LEDGER_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _decide(path, slug_end, **fields):
    rows = _ledger_rows(path)
    for r in rows:
        if r["slug"].endswith(slug_end):
            r.update(fields)
    _save(path, rows)
    return next(r for r in rows if r["slug"].endswith(slug_end))


def test_a_verdict_is_read_however_the_file_spells_it(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    _decide(ledger, "-00003", status=" Rejected ", decided_by="the owner")
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    assert 3 not in links(db)
    assert next(r for r in _ledger_rows(ledger) if r["slug"].endswith("-00003"))["status"] == " Rejected "


def test_a_confirmed_row_is_kept_and_shows_the_leaves_it_names(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    kept = _decide(ledger, "-00004", status="confirmed", leaves="3", decided_by="the owner",
                   how="confirmed", why="read on the scan")
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    assert links(db)[4] == [3]
    assert next(r for r in _ledger_rows(ledger) if r["slug"].endswith("-00004")) == kept


def test_a_confirmed_row_naming_a_leaf_never_read_is_refused(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    _decide(ledger, "-00004", status="confirmed", leaves="9")
    with pytest.raises(SystemExit, match="was not read on"):
        cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])


def test_a_verdict_follows_its_entry_when_a_rebuild_renumbers_the_ids(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    _decide(ledger, "-00003", status="rejected", decided_by="the owner")
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET id = id + 1000")
    conn.commit()
    conn.close()
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    conn = sqlite3.connect(db)
    shown = {slug: leaf for slug, leaf in conn.execute(
        "SELECT e.slug, l.leaf FROM entry_catmus_pages l JOIN entries e ON e.id = l.entry_id")}
    conn.close()
    assert not any(s.endswith("-00003") for s in shown) and any(s.endswith("-00005") for s in shown)
    row = next(r for r in _ledger_rows(ledger) if r["slug"].endswith("-00003"))
    assert (row["status"], row["entry_id"]) == ("rejected", "1103")


def test_a_rejected_pin_anchors_no_neighbour(corpus):
    db, cat, ledger = corpus(FIVE, [on(1, 0, 1), "Teste rege.", on(1, 5, 6), "Teste rege.", on(3, 0, 1)])
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    assert links(db)[2] == [1]
    _decide(ledger, "-00003", status="rejected")
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    assert 2 not in links(db) and 3 not in links(db)


def test_a_pin_its_own_words_do_not_hold_anchors_nothing():
    """Page 2's two rare words vote for it; the entry's other words, printed on
    seven of eight pages but not on 2, sit better on 1 and 3."""
    common = " ".join(word(90000 + j) for j in range(3))
    pages = {p: page_text(p) + (" " + common if p != 2 else "") for p in range(1, 9)}
    ents = [(1, "s-00001", on(2, 0, 1)), (2, "s-00002", "Teste rege."),
            (3, "s-00003", on(2, 5, 6) + " " + common), (4, "s-00004", "Teste rege."),
            (5, "s-00005", on(2, 9, 10))]
    rows = {r["slug"]: r for r in cp.align(ents, pages)}
    assert rows["s-00003"]["how"] != "anchored"
    assert "its words sit better on leaf" in rows["s-00003"]["why"]
    assert rows["s-00002"]["leaves"] == [2] and rows["s-00004"]["leaves"] == [2]


def test_a_ledger_saved_with_a_bom_and_a_cleared_row_still_reads(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    rows = _ledger_rows(ledger)
    rows.insert(2, {k: "" for k in cp.LEDGER_FIELDS})
    _save(ledger, rows, bom=True)
    assert len(cp.read_ledger(ledger)) == 8
    assert cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"]) == 0


def test_a_ledger_naming_one_entry_twice_is_an_error(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    rows = _ledger_rows(ledger)
    _save(ledger, rows + rows[:1])
    with pytest.raises(SystemExit, match="twice"):
        cp.read_ledger(ledger)


def test_a_readings_directory_holding_no_volume_writes_nothing(corpus, tmp_path):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    before = open(ledger, "rb").read(), _dump(db, "entry_catmus_pages")
    (tmp_path / "empty").mkdir()
    with pytest.raises(SystemExit, match="no volume read under"):
        cp.main([db, "--catmus-dir", str(tmp_path / "empty"), "--ledger", ledger, "--apply"])
    assert (open(ledger, "rb").read(), _dump(db, "entry_catmus_pages")) == before


def test_a_run_missing_a_volume_the_ledger_names_writes_nothing(corpus, tmp_path):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    conn = sqlite3.connect(db)
    conn.execute("INSERT INTO volumes VALUES (8, 'close/ia_othervol-1')")
    conn.commit()
    conn.close()
    other = tmp_path / "other" / "othervol-1"
    other.mkdir(parents=True)
    (other / "othervol-1_leaf1.cat.txt").write_text(page_text(1), encoding="utf-8")
    with pytest.raises(SystemExit, match="does not hold"):
        cp.main([db, "--catmus-dir", str(tmp_path / "other"), "--ledger", ledger, "--apply"])


def test_no_readings_directory_is_a_named_skip_that_writes_nothing(corpus, tmp_path, capsys):
    db, _cat, ledger = corpus(FIVE, TEXTS)
    schema = _schema(db)
    assert cp.main([db, "--catmus-dir", str(tmp_path / "absent"), "--ledger", ledger, "--apply"]) == 0
    assert "skipped: no CATMuS readings at" in capsys.readouterr().out
    assert _schema(db) == schema and not os.path.exists(ledger)


def test_a_verdict_on_an_entry_a_reparse_took_is_kept_as_it_stands(corpus):
    db, cat, ledger = corpus(FIVE, TEXTS)
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    kept = _decide(ledger, "-00008", status="rejected", decided_by="the owner")
    conn = sqlite3.connect(db)
    conn.execute("DELETE FROM entries WHERE id = 108")
    conn.commit()
    conn.close()
    cp.main([db, "--catmus-dir", cat, "--ledger", ledger, "--apply"])
    assert next(r for r in _ledger_rows(ledger) if r["slug"].endswith("-00008")) == kept
