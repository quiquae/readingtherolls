"""`etl.latinturnover` (2026-12-10): the turnover of 1 to 2 Henry III in the
Patent Rolls of 1216-1225, a book this corpus holds twice
(`patentrollsreig02lytegoog`, `patentrollsreig00sirgoog`). October writs of
1 Henry III were held as October 1216, before the accession (the 70); writs
of 10 to 14 October 1217 as 1218, a safe conduct's term "anno regni nostri
secundo" in the body read as their year (the 8); and writs of 28 October 1217
as 1216, the clerk still calling the anniversary the first year (the 4). The
year each is given is the one the editors print over it on its own page.
The fixture is a tiny book of both scans and a Tesseract cache of TSVs."""
import os
import sqlite3

import pytest

from etl import latinturnover as lt
from etl import refile

LYTE = "patentrollsreig02lytegoog"
SIR = "patentrollsreig00sirgoog"
HEN3, JOHN = 1, 13


def _words(seed: int, n: int = 30) -> list[str]:
    """`n` letter words no other seed shares."""
    out = []
    for k in range(n):
        x = seed * 1000 + k
        w = ""
        for _ in range(4):
            w += chr(97 + x % 26)
            x //= 26
        out.append("q" + w)
    return out


def _text(seed: int, clause: str) -> str:
    return " ".join(_words(seed)) + ". " + clause


CLAUSE_1 = "Teste comite, apud Lamheth, {d} die Octobris, anno regni nostri primo."
CLAUSE_NONE = "Teste comite, apud Lamheth, {d} die Octobris."
CLAUSE_2 = ("Teste comite, apud Lameth, {d} die Octobris, anno regni domini"
            " regis secundo.")
BODY_2 = ("Duret autem conductus iste usque ad festum apostolorum Simonis et"
          " Jude, anno regni nostri secundo. ")


def _tsv(lines: list[tuple[int, str]]) -> str:
    """A Tesseract TSV of `lines` (top, text), one word box per word."""
    out = ["level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft"
           "\ttop\twidth\theight\tconf\ttext"]
    for n, (top, line) in enumerate(lines, start=1):
        for k, w in enumerate(line.split(), start=1):
            out.append(f"5\t1\t1\t1\t{n}\t{k}\t{100 + 60 * k}\t{top}\t50\t30"
                       f"\t95.0\t{w}")
    return "\n".join(out) + "\n"


def _cache(tmp_path, leaves: dict) -> str:
    """{(ident, leaf): [(top, text)]} written as a Tesseract cache."""
    cache = tmp_path / "tess"
    cache.mkdir(exist_ok=True)
    for (ident, leaf), lines in leaves.items():
        (cache / f"{ident}_leaf{leaf}.tsv").write_text(_tsv(lines))
    return str(cache)


def _db(tmp_path, rows: list[dict]) -> str:
    path = str(tmp_path / "c.db")
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (1, 'hen3'), (13, 'john');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT,"
        " language TEXT);"
        f"INSERT INTO volumes VALUES (1, 'patent/ia_{LYTE}', 'latin'),"
        f" (2, 'patent/ia_{SIR}', 'latin'), (3, 'close/ia_other', 'latin');"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT UNIQUE,"
        " volume_id INTEGER, entry_order INTEGER, entry_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER, raw_date_text TEXT,"
        " date_confidence TEXT, regnal_year INTEGER,"
        " regnal_year_from_date INTEGER, monarch_id INTEGER,"
        " is_canonical INTEGER DEFAULT 1);")
    for i, r in enumerate(rows, start=1):
        y, m, _ = r["date"].split("-")
        conn.execute(
            "INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?,1)",
            (i, r["slug"], r.get("vol", 2), r["order"], r["text"], r["date"],
             int(y), int(m), r.get("raw"), r.get("conf", "uncertain"),
             r.get("regnal", 1), r.get("monarch", JOHN)))
    conn.commit()
    conn.close()
    return path


def _row(slug: str, order: int, seed: int, date: str, clause: str, d: str,
         **kw) -> dict:
    text = kw.pop("body", "") + _text(seed, clause.format(d=d))
    raw = None if "Octobris" not in clause else f"{d} die Octobris"
    return dict(slug=slug, order=order, text=text, date=date, raw=raw, **kw)


def _page(rows: list[dict], year: int = 1217, start: int = 300) -> list:
    """A page: the editors' year at its head, then each row's text."""
    lines = [(150, f"{year}.")]
    for k, r in enumerate(rows):
        lines.append((start + 100 * k, r["text"]))
    return lines


def _framed(seed0: int = 900, vol: int = 2) -> list[dict]:
    """Two writs dated by their own clauses in October 1217, framing the
    rows between them (orders 1 and 99)."""
    return [_row(f"f-{vol}-1", 1, seed0, "1217-10-01", CLAUSE_1, "j",
                 conf="inferred", monarch=HEN3, vol=vol),
            _row(f"f-{vol}-99", 99, seed0 + 1, "1217-10-30", CLAUSE_1, "xxx",
                 conf="inferred", monarch=HEN3, vol=vol)]


def _survey(tmp_path, rows, leaves):
    db = _db(tmp_path, rows)
    cache = _cache(tmp_path, leaves)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    return conn, lt.survey(conn, cache)


def _cells(got, slug):
    return {c["column"]: c["new"] for c in got["cells"] if c["slug"] == slug}


def test_a_writ_a_year_early_takes_the_year_printed_over_it(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "a") == {"entry_date": "1217-10-05", "year": "1217",
                                "monarch_id": str(HEN3),
                                "date_confidence": "inferred"}


def test_a_carry_keeps_its_grade(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", "Teste ut supra.", "")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "a") == {"entry_date": "1217-10-05", "year": "1217",
                                "monarch_id": str(HEN3)}


def test_the_anniversary_keeps_the_clerks_first_year(tmp_path):
    c = _row("c", 50, 2, "1216-10-28", CLAUSE_1, "xxviij", conf="inferred",
             monarch=HEN3)
    rows = _framed() + [c]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "c") == {"entry_date": "1217-10-28", "year": "1217"}


def test_a_body_terms_second_year_is_not_the_writs(tmp_path):
    """The root's own clause says the first year; a writ whose only "anno
    regni" is a body term, and a writ below it stating none, carry it."""
    root = _row("b1", 10, 3, "1218-10-10", CLAUSE_1, "x", body=BODY_2,
                conf="inferred", regnal=2, monarch=HEN3)
    term = _row("b2", 11, 4, "1218-10-14", CLAUSE_NONE, "xiiij", body=BODY_2,
                conf="inferred", regnal=2, monarch=HEN3)
    below = _row("b3", 12, 5, "1218-10-14", CLAUSE_NONE, "xiiij",
                 conf="inferred", regnal=2, monarch=HEN3)
    rows = _framed() + [root, term, below]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    for slug, day in (("b1", "10"), ("b2", "14"), ("b3", "14")):
        assert _cells(got, slug) == {"entry_date": f"1217-10-{day}",
                                     "year": "1217", "regnal_year": "1"}


def test_a_carried_second_year_below_no_corrected_writ_is_left(tmp_path):
    """sirgoog `-00585`: 3 October under a second year its clause does not
    state, below a writ this pass does not correct."""
    d = _row("d", 40, 6, "1218-10-03", CLAUSE_NONE, "iij", conf="inferred",
             regnal=2, monarch=HEN3)
    rows = _framed() + [d]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "d") == {}
    assert got["left"]["d"] == lt.CARRIED_TWO


def test_a_clause_stating_the_second_year_is_left(tmp_path):
    """sirgoog `-00518`: "ij die Octobris, anno regni domini regis secundo"
    on a page the editors head 1217: two printed witnesses disagree."""
    a = _row("a", 5, 1, "1216-10-02", CLAUSE_2, "ij")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "a") == {}
    assert got["left"]["a"] == lt.CLAUSE_OTHER


def test_a_page_printing_another_year_is_left(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows,
                        {(SIR, 10): _page(rows, year=1218)})
    assert _cells(got, "a") == {}
    assert got["left"]["a"] == lt.HEAD_OTHER


def test_a_page_printing_the_year_it_holds_agrees(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows,
                        {(SIR, 10): _page(rows, year=1216)})
    assert _cells(got, "a") == {} and "a" not in got["left"]
    assert got["classes"][lt.AGREES] == 1


def test_a_year_printed_lower_on_the_page_does_not_govern_a_writ_above(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    page = _page(rows, year=1218) + [(5000, "1217.")]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): page})
    assert got["left"]["a"] == lt.HEAD_OTHER


def test_a_writ_no_scan_places_is_left(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(_framed())})
    assert _cells(got, "a") == {}
    assert got["left"]["a"] == lt.UNPLACED


def test_two_scans_printing_two_years_leave_it(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows),
                                         (LYTE, 20): _page(rows, year=1216)})
    assert got["left"]["a"] == lt.TWO_YEARS


def test_the_other_scan_witnesses_a_writ_its_own_cache_lacks(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v", vol=1)
    rows = _framed(vol=1) + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "a")["entry_date"] == "1217-10-05"


def test_the_bracket_is_asked_after_the_redate(tmp_path):
    """The writ below `a1` is dated a year late (a body term's year), so the
    bracket asked before the re-date would refuse `a1`; asked after, it
    frames it. A writ the re-dated writs do not frame is left."""
    f1 = _row("f1", 1, 900, "1217-10-01", CLAUSE_1, "j", conf="inferred",
              monarch=HEN3)
    a1 = _row("a1", 2, 1, "1216-10-05", CLAUSE_1, "v")
    b = _row("b", 3, 3, "1218-10-10", CLAUSE_1, "x", body=BODY_2,
             conf="inferred", regnal=2, monarch=HEN3)
    a3 = _row("a3", 4, 2, "1216-10-12", CLAUSE_1, "xij")
    f2 = _row("f2", 5, 901, "1217-10-30", CLAUSE_1, "xxx", conf="inferred",
              monarch=HEN3)
    far = _row("far", 6, 4, "1216-10-08", CLAUSE_1, "viij")
    late = [_row("n1", 7, 5, "1217-12-20", CLAUSE_1, "xx", conf="inferred",
                 monarch=HEN3),
            _row("n2", 8, 6, "1217-12-24", CLAUSE_1, "xxiiij",
                 conf="inferred", monarch=HEN3)]
    rows = [f1, a1, b, a3, f2, far] + late
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "a1")["entry_date"] == "1217-10-05"
    assert _cells(got, "b")["entry_date"] == "1217-10-10"
    assert got["left"]["far"] == lt.BRACKET


def test_a_volume_outside_the_book_is_never_asked(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v", vol=3)
    rows = [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert got["cells"] == [] and "a" not in got["left"]


def test_apply_writes_and_revert_puts_back(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    ledger = str(tmp_path / "l.csv")
    assert lt.apply(conn, got, ledger) == 4
    assert tuple(conn.execute(
        "SELECT entry_date, year, monarch_id, date_confidence FROM entries"
        " WHERE slug='a'").fetchone()) == ("1217-10-05", 1217, HEN3,
                                           "inferred")
    assert refile.entries_held(conn, ledger, later=())["written"] == ["a"]
    again = lt.survey(conn, str(tmp_path / "tess"))
    assert again["cells"] == []
    n, left = lt.revert(conn, ledger)
    assert (n, left) == (4, [])
    assert tuple(conn.execute(
        "SELECT entry_date, year, monarch_id, date_confidence FROM entries"
        " WHERE slug='a'").fetchone()) == ("1216-10-05", 1216, JOHN,
                                           "uncertain")


def test_the_gate_fails_only_on_a_written_row_put_back(tmp_path, monkeypatch):
    from etl import verify
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    ledger = str(tmp_path / "l.csv")
    monkeypatch.setattr(lt, "LEDGER", ledger)
    ck = verify.Checks()
    verify.check_every_turnover_year_its_page_prints_still_holds(conn, ck)
    assert [r[0] for r in ck.results] == [verify.PASS]
    lt.apply(conn, got, ledger)
    conn.execute("UPDATE entries SET entry_date='1216-10-05' WHERE slug='a'")
    ck = verify.Checks()
    verify.check_every_turnover_year_its_page_prints_still_holds(conn, ck)
    assert [r[0] for r in ck.results] == [verify.FAIL]


def test_the_command_refuses_a_cache_with_no_page(tmp_path, capsys):
    db = _db(tmp_path, _framed())
    empty = tmp_path / "empty"
    empty.mkdir()
    assert lt.main([db, "--cache", str(empty)]) == 2
    assert "Nothing was read or written" in capsys.readouterr().err


# The independent review's pins (2026-12-10): each guard below survived a
# mutation of it with the first 17 tests green.

def test_a_year_printed_inside_the_writs_span_leaves_it(tmp_path):
    """A second year printed between the year read and the writ's end (the
    roll's back opening under `1216. [m. 15d.]` inside a row, lytegoog02
    `-00741`; a margin year Tesseract grouped with body words) leaves it."""
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    words = a["text"].split()
    rows = _framed() + [a]
    page = [(150, "1217."), (300, rows[0]["text"]), (400, rows[1]["text"]),
            (500, " ".join(words[:12])), (550, "1216. [m. 15d.]"),
            (600, " ".join(words[12:]))]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): page})
    assert got["left"]["a"] == lt.INSIDE_YEAR


def test_a_margin_year_grouped_with_body_words_above_the_writ_counts(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    page = [(150, "1217."), (300, rows[0]["text"]), (400, rows[1]["text"]),
            (450, "1218. Rex vicecomiti salutem"), (600, a["text"])]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): page})
    assert got["left"]["a"] == lt.INSIDE_YEAR


def test_a_page_with_no_year_read_is_no_head(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows,
                        {(SIR, 10): [(300 + 100 * k, r["text"])
                                     for k, r in enumerate(rows)]})
    assert got["left"]["a"] == lt.NO_HEAD


def test_the_year_walks_back_to_the_leaf_before_and_never_forward(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {
        (SIR, 9): [(150, "1217.")],
        (SIR, 10): [(300, rows[0]["text"]), (400, rows[1]["text"]),
                    (500, a["text"])],
        (SIR, 11): [(150, "1218.")]})
    assert _cells(got, "a")["entry_date"] == "1217-10-05"


def test_the_last_year_printed_above_the_writ_governs_it(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    rows = _framed() + [a]
    page = [(150, "1216."), (250, "1217."), (300, rows[0]["text"]),
            (400, rows[1]["text"]), (500, a["text"])]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): page})
    assert _cells(got, "a")["entry_date"] == "1217-10-05"


def test_a_day_after_the_accession_is_not_moved(tmp_path):
    a = _row("a", 5, 1, "1216-10-30", CLAUSE_1, "xxx", conf="inferred",
             monarch=HEN3)
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert got["left"]["a"] == lt.NOT_TURNOVER


def test_a_writ_held_in_1216_stating_another_year_is_left(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_NONE, "v", regnal=2)
    rows = _framed() + [a]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert got["left"]["a"] == lt.OTHER_REGNAL


def test_a_writ_held_in_1218_on_the_anniversary_is_left(tmp_path):
    b = _row("b", 50, 3, "1218-10-28", CLAUSE_NONE, "xxviij", body=BODY_2,
             conf="inferred", regnal=2, monarch=HEN3)
    rows = _framed() + [b]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert got["left"]["b"] == lt.OTHER_REGNAL


def test_a_writ_held_in_1218_under_the_third_year_is_left(tmp_path):
    b = _row("b", 10, 3, "1218-10-10", CLAUSE_1, "x", body=BODY_2,
             conf="inferred", regnal=3, monarch=HEN3)
    rows = _framed() + [b]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert got["left"]["b"] == lt.OTHER_REGNAL


def test_a_row_between_breaks_the_carry(tmp_path):
    root = _row("b1", 10, 3, "1218-10-10", CLAUSE_1, "x", body=BODY_2,
                conf="inferred", regnal=2, monarch=HEN3)
    other = _row("o", 11, 7, "1217-10-12", CLAUSE_1, "xij", conf="inferred",
                 monarch=HEN3)
    below = _row("b3", 12, 5, "1218-10-14", CLAUSE_NONE, "xiiij",
                 conf="inferred", regnal=2, monarch=HEN3)
    rows = _framed() + [root, other, below]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "b1")["regnal_year"] == "1"
    assert got["left"]["b3"] == lt.CARRIED_TWO


def test_an_uncertain_neighbour_frames_nothing(tmp_path):
    a = _row("a", 5, 1, "1216-10-05", CLAUSE_1, "v")
    far = _row("x", 6, 8, "1218-03-01", CLAUSE_1, "j", conf="uncertain",
               monarch=HEN3)
    rows = _framed() + [a, far]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert _cells(got, "a")["entry_date"] == "1217-10-05"


def test_a_writ_the_bracket_refuses_frames_nothing(tmp_path):
    """Asked to a fixpoint: `far` is refused, and with it gone `a` has no
    writ after it within reach."""
    f1 = _row("f1", 1, 900, "1217-10-01", CLAUSE_1, "j", conf="inferred",
              monarch=HEN3)
    a = _row("a", 2, 1, "1216-10-05", CLAUSE_1, "v")
    far = _row("far", 3, 4, "1216-10-08", CLAUSE_1, "viij")
    late = _row("n1", 4, 5, "1217-12-20", CLAUSE_1, "xx", conf="inferred",
                monarch=HEN3)
    rows = [f1, a, far, late]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert got["left"]["far"] == lt.BRACKET
    assert got["left"]["a"] == lt.BRACKET


def test_only_an_early_writ_is_graded_inferred(tmp_path):
    b = _row("b", 10, 3, "1218-10-10", CLAUSE_1, "x", body=BODY_2,
             conf="uncertain", regnal=2, monarch=HEN3)
    rows = _framed() + [b]
    conn, got = _survey(tmp_path, rows, {(SIR, 10): _page(rows)})
    assert "date_confidence" not in _cells(got, "b")


def test_the_undo_names_the_order(tmp_path):
    assert "etl.regnalturnover" in lt.__doc__ and "first" in lt.UNDO
