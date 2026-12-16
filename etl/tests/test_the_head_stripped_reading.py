"""The reading that strips a running head's words from a row's opening
(TODO.md, the item under "Found 2026-11-28: the day gate's survey proposes
10 cells"; step 1, opt-in and read-only, 2026-12-06).

Leaf 322 of `calendarpatentr00offigoog` prints `33 EDWARD I.—Part I. 309`,
`Membrane 20—cont.`, then the mortmain licence for Master Richard de
Morpath beside `Jan. 5.` / `Lincoln.`. Tesseract read the margin column
ahead of the body, so the parser in its order kept the head's tail in the
act's words (`. Part I. 309 Licence ...`) and gave it the foot's Jan. 15;
the parser in printed order meets the head as a head and holds the act as
`Licence ...` at Jan. 5. The day pass looked the row up in position by its
stored words, found none, and refused it as "not one act any more".
`in_position(..., heads=True)` asks again with the head's tail removed by a
pattern of the head, only where position holds no act of the row's words,
and only where exactly one act holds what is left, once. Step 1 built it as
a report; step 2 made it the default (`test_the_head_stripped_default.py`),
so a test here that measures the survey as it was asks `heads=False`."""
import hashlib
import sqlite3

import pytest

from etl import collapsedday as cd
from etl.aalt import ocr_tesseract
from etl.aalt.parse_djvu import _parse_pages

HEAD = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
        "\twidth\theight\tconf\ttext")


@pytest.fixture(autouse=True)
def no_ledgers(tmp_path, monkeypatch):
    """What the served corpus's place pass wrote is no fact about a
    fixture (the collapsed-day tests' own reason)."""
    monkeypatch.setattr(cd, "PLACE_LEDGER", str(tmp_path / "no_places.csv"))


def tsv(lines):
    """lines: (block, x, y, text) -> a Tesseract TSV in the order given."""
    rows, seen = [HEAD], {}
    for block, x, y, text in lines:
        seen[block] = seen.get(block, 0) + 1
        for i, word in enumerate(text.split()):
            rows.append(f"5\t1\t{block}\t1\t{seen[block]}\t{i + 1}"
                        f"\t{x + 60 * i}\t{y}\t50\t30\t95\t{word}")
    return "\n".join(rows) + "\n"


LICENCE = ("Licence for the alienation in mortmain by Master Richard de"
           " Morpath of land in Lincoln to the dean and chapter.")


def leaf322(head: str = "33 EDWARD I.—Part I. 309") -> str:
    """Leaf 322 as Tesseract read it: the margin first, then the running
    head, the membrane line and the body."""
    return tsv([
        (1, 10, 100, "1305."), (1, 10, 140, "Jan. 5."),
        (1, 10, 180, "Lincoln."),
        (1, 10, 440, "Jan. 12."), (1, 10, 480, "Lincoln."),
        (1, 10, 740, "Jan. 15."), (1, 10, 780, "Navenby."),
        (2, 500, 40, head),
        (3, 500, 90, "Membrane 20—cont."),
        (4, 500, 140, "Licence for the alienation in mortmain by Master"
                      " Richard"),
        (4, 500, 180, "de Morpath of land in Lincoln to the dean and"
                      " chapter."),
        (4, 500, 440, "Presentation of John de Buselingthorp to the church"
                      " of"),
        (4, 500, 480, "Saint Giles, Wyncestre, in the diocese of Lincoln."),
        (4, 500, 740, "Signification to the bishop of Coventry and"
                      " Lichfield of"),
        (4, 500, 780, "the royal assent to the election of the abbot."),
    ])


URL = "https://archive.org/details/vol322"


def corpus(tmp_path, text: str) -> str:
    """The parser's reading of `text` in Tesseract's order, as ingest wrote
    it, filed under 33 Edward I."""
    db = tmp_path / "c.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
        "INSERT INTO monarchs VALUES (2, 'edw1');"
        "CREATE TABLE volumes (id INTEGER PRIMARY KEY, monarch_id INTEGER);"
        "INSERT INTO volumes VALUES (1, 2);"
        "CREATE TABLE entries (id INTEGER PRIMARY KEY, slug TEXT,"
        " source_url TEXT, leaf INTEGER, raw_date_text TEXT,"
        " entry_date TEXT, year INTEGER, month INTEGER,"
        " entry_text TEXT, regnal_year INTEGER, monarch_id INTEGER,"
        " volume_id INTEGER, raw_location_text TEXT,"
        " date_confidence TEXT, entry_order INTEGER);")
    as_read = _parse_pages([(ocr_tesseract.tsv_to_page(text), None, 0)],
                           "vol322", "edw1", split=True)
    # the fault, as the served corpus holds it on leaf 322: the head's tail
    # opens the first act, and every act carries the foot's day
    assert [r["raw_date_text"] for r in as_read] == ["Jan. 15"] * 3
    assert as_read[0]["entry_text"].startswith(". Part I. 309 Licence")
    for i, r in enumerate(as_read, start=1):
        conn.execute(
            "INSERT INTO entries VALUES (?, ?, ?, 0, ?, '1305-01-15', 1305,"
            " 1, ?, 33, 2, 1, NULL, 'inferred', ?)",
            (i, "abc"[i - 1], URL, r["raw_date_text"], r["entry_text"], i))
    conn.commit()
    conn.close()
    return str(db)


def cache_of(tmp_path, text: str) -> str:
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    (cache / "vol322_leaf0.tsv").write_text(text)
    return str(cache)


def cells_of(cells):
    return {(c["slug"], c["column"]): (c["old"], c["new"]) for c in cells}


def survey(tmp_path, **kw):
    text = leaf322()
    conn = sqlite3.connect(corpus(tmp_path, text))
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1, **kw)
    cells, left = cd.proposals(conn, got)
    return got, cells, left


# --- the head's tail, by a pattern of the head ------------------------------

@pytest.mark.parametrize("text, rest", [
    # leaf 322 itself, and the shapes the 483 of 2026-10-27 open with
    (". Part I. 309 Licence for the alienation", "Licence for the alienation"),
    (". 28 Grant to Peter de Nevill, clerk", "Grant to Peter de Nevill, clerk"),
    (". : 51 Royal assent to the election", "Royal assent to the election"),
    ("( 162 ) Appointment during pleasure", "Appointment during pleasure"),
    ("IIi. 569 Inspextmus and confirmation", "Inspextmus and confirmation"),
    (". . 207 Notification, that the", "Notification, that the"),
    ("If. 209 Protection with clause", "Protection with clause"),
    (". Paar I. 243 Pardon to Walethef", "Pardon to Walethef"),
    (". -Part I. 69 Presentation of", "Presentation of"),
    (". Parr J. 413 Protection with", "Protection with"),
    ("]. Panrr I. 449 The like, on", "The like, on"),
    ("IJ. Parr II. 322 Indemnity for", "Indemnity for"),
    (". Parr IT. 56 Pardon, at the", "Pardon, at the"),
    (". Parr II. , 599 Commission of", "Commission of"),
    (". Parr I. _ 69 Presentation of", "Presentation of"),
    ("UI. Parr I. 103 Writ de intendendo", "Writ de intendendo"),
    ("I11. PFarr II. 203 Commission of", "Commission of"),
    ("If1. Pagr II. 458 Licence for", "Licence for"),
    ("Parr I. 19 Inspeximus and", "Inspeximus and"),
    (".--Parr I. 549 Grant to John", "Grant to John"),
    ("' If. Parr II. 459 Protection, until", "Protection, until"),
])
def test_a_head_s_tail_is_read_by_a_pattern_of_the_head(text, rest):
    assert cd.without_head(text) == rest


@pytest.mark.parametrize("text", [
    # no head: words, not a head's marks, numeral, part and page
    "Licence for the alienation in mortmain",
    "ee ee ee ee ee ee Exemption, for life, of Mauger",
    "a a a me Protection with clause rogamus",
    "Writs.) Mandate to Master John Walewayn",
    "The like for the following : William Stacy",
    # a page the OCR did not read as a number is no head this reads
    ". Parr I. al Grant, after inquisition",
    "I1. Parr II. B5 John de Hothum, clerk",
    # junk between the page and the act is not a head's
    ". 87 _ a - 0 Grant for life to Alexander",
    # a continuation is no act's opening: the head stands inside an act
    ". 211 of the manor of Wyke",
    # a head and nothing after it
    ". Part I. 309",
    # a bare number is no head this reads: the review of 2026-12-06 found
    # 11 of 25 such openings to be the row's own words (a papal `5 Kal.
    # April.`, `15 October 1313`, `32 Henry III.`), though a page's head
    # can read so (`177 Exemption ...` of CPR 1247-58)
    "177 Exemption for life of Thomas",
    "15 October 1313, at the request of",
    "5 Kal. April. Mandate to the bishop",
    # a stray mark with no page number is no head this reads, nor the part
    # alone, however the spaces fall (two let the part's own space stand
    # for the one before the act's first word)
    ". Grant to the prior and convent",
    ". Parr I.  Grant to the prior and convent",
    # a word that is not the king's numeral, or not the part, before a
    # number is the row's own
    "Item. 28 Grant to John de Bek",
    ". Item II. 28 Grant to John de Bek",
])
def test_words_that_are_not_a_head_s_tail_are_kept(text):
    assert cd.without_head(text) is None


def test_the_pattern_never_takes_more_than_the_head():
    # the act's own first words are never a head's, however many follow
    assert cd.without_head(". 28 Grant to Peter") == "Grant to Peter"
    assert cd.without_head(". Part I. 309 Part of the") == "Part of the"


# --- in position -------------------------------------------------------------

OWN = {"raw_date_text": "Jan. 5", "entry_date": "1305-01-05"}
OTHER = {"raw_date_text": "Jan. 12", "entry_date": "1305-01-12"}
ROW = ". Part I. 309 Licence for the alienation"
REST = "Licence for the alienation"


def test_in_position_strips_the_head_only_when_asked():
    held = {(0, REST): [OWN]}
    assert cd.in_position(0, ROW, held, heads=True) == REST
    # the default, which the day gate asks, never strips
    assert cd.in_position(0, ROW, held) == ROW


def test_the_row_s_own_words_win_where_position_holds_them():
    held = {(0, ROW): [OTHER], (0, REST): [OWN]}
    assert cd.in_position(0, ROW, held, heads=True) == ROW


def test_only_one_act_holding_what_is_left_once_is_the_act():
    # two acts hold it, or one holds it twice: which is this row is a guess
    assert cd.in_position(0, ROW, {(0, REST): [OWN, OTHER]},
                          heads=True) == ROW
    assert cd.in_position(0, ROW, {(0, REST): [OWN, OWN]}, heads=True) == ROW
    # none holds it
    assert cd.in_position(0, ROW, {(0, "Licence for"): [OWN]},
                          heads=True) == ROW
    # on another leaf it is another page's act
    assert cd.in_position(0, ROW, {(1, REST): [OWN]}, heads=True) == ROW


def test_words_no_head_pattern_reads_are_never_dropped():
    # position holds the act without the row's first words, but they are
    # the act before's `[Parl. Writs.]`, not a head: never "up to N words"
    row = "Writs.) Mandate to Master John"
    assert cd.in_position(0, row, {(0, "Mandate to Master John"): [OWN]},
                          heads=True) == row


def test_the_address_is_asked_before_the_head():
    # where position holds the row with the address the row before ends
    # with, that is the act, as it was before this reading
    held = {(0, f"To A. {ROW}"): [OTHER], (0, REST): [OWN]}
    assert cd.in_position(0, ROW, held, "To A.", heads=True) == f"To A. {ROW}"
    # and where it does not, the head is asked
    assert cd.in_position(0, ROW, {(0, REST): [OWN]}, "To A.",
                          heads=True) == REST


# --- the survey --------------------------------------------------------------

def test_the_licence_takes_the_day_printed_beside_it_read_without_the_head(
        tmp_path):
    got, cells, left = survey(tmp_path, heads=True)
    assert got["heads"] is True
    assert got["results"][0]["headed"] == ["a"]
    assert cells_of(cells)[("a", "raw_date_text")] == ("Jan. 15", "Jan. 5")
    assert cells_of(cells)[("a", "entry_date")] == ("1305-01-15",
                                                    "1305-01-05")
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["a"]["head"] == ". Part I. 309"
    assert named["a"]["in_position"] == cd.GIVES_OWN
    assert named["a"]["position_raw_date_text"] == "Jan. 5"
    # the next act, which carries no head, is the default's either way
    assert named["b"]["head"] is None and named["b"]["address"] is None


def test_without_heads_the_survey_is_what_it_was(tmp_path):
    got, cells, left = survey(tmp_path, heads=False)
    assert got["heads"] is False
    assert got["results"][0]["headed"] == []
    assert ("a", "entry_date") not in cells_of(cells)
    assert "a" in left[cd.MOVES_NOT]
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["a"]["head"] is None
    # what the survey without them writes, it writes with the heads too,
    # and no more
    (tmp_path / "h").mkdir()
    with_heads = cells_of(survey(tmp_path / "h", heads=True)[1])
    assert {k: v for k, v in with_heads.items() if k[0] != "a"
            } == cells_of(cells)


def test_a_head_stripped_row_carries_no_address_run(tmp_path):
    # the run of the row before's words is the address path's alone: the
    # head path's key is SHORTER than the row, and a run cut from it would
    # be garbage handed to the reader as an address
    got, _, _ = survey(tmp_path, heads=True)
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["a"]["address"] is None
    assert got["results"][0]["addressed"] == []


def test_the_report_counts_the_acts_read_without_a_head(tmp_path, capsys):
    got, cells, left = survey(tmp_path, heads=True)
    cd.report(got, cells, left)
    out = capsys.readouterr().out
    assert "1  of them read without a running head's words" in out


# --- a report only ------------------------------------------------------------

def digest(db: str) -> str:
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT * FROM entries ORDER BY id").fetchall()
    conn.close()
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def test_a_writ_read_with_its_address_is_no_head_stripped_row(tmp_path):
    """The address's path looks a row up by MORE words than its own, the
    head's by fewer: with `heads` the addressed writ is what it was, and
    carries no head."""
    from etl.tests.test_the_collapsed_day import survey_addressed
    (tmp_path / "d").mkdir()
    (tmp_path / "h").mkdir()
    plain = survey_addressed(tmp_path / "d", heads=False)
    got, cells, left = survey_addressed(tmp_path / "h", heads=True)
    assert cells_of(cells) == cells_of(plain[1])
    assert got["results"][0]["addressed"] == ["b"]
    assert got["results"][0]["headed"] == []
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["b"]["head"] is None and named["b"]["address"]


def test_a_head_s_page_that_refutes_the_regnal_year_is_refused(tmp_path):
    """The head the parser in position meets first is the one the row's own
    words carry the tail of, and the page prints a year: where position
    gives another year than the row's regnal year AND the year printed above
    it is not that year either, the regnal year is the doubtful part and the
    day would be written a year out (the survey of 2026-12-06: 5 such among
    the first 256, `calendarpatentr00britgoog-00182` holding 8 Henry IV
    under page 17's `1401.`). The address path's guard, asked of a head."""
    text = leaf322()
    db = corpus(tmp_path, text)
    conn = sqlite3.connect(db)
    # the row's regnal year read 32 where the head prints 33: 5 January of
    # 32 Edward I is 1304, the head and the page's `1305.` say 1305
    conn.execute("UPDATE entries SET regnal_year = 32, entry_date ="
                  " '1304-01-15', year = 1304 WHERE slug = 'a'")
    conn.commit()
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1,
                           heads=True)
    cells, left = cd.proposals(conn, got)
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["a"]["in_position"] == cd.GIVES_OWN_ELSEWHEN
    assert named["a"]["page_agrees"] == 0
    assert ("a", "entry_date") not in cells_of(cells)
    assert left[cd.HEAD_YEAR_REFUTED] == ["a"]


def test_a_long_run_of_marks_is_read_in_linear_time():
    """The review of 2026-12-06: `(?:mark{1,3}\\s*)*` tried every grouping
    of a run of marks not followed by a head, 2.4 s for 22 marks and
    growing 3.4 times every two; the served corpus's longest run at a row's
    start is 13, and the default flip would put this inside `etl.verify`."""
    import time
    t = time.perf_counter()
    assert cd.without_head("." * 40 + " Grant to John") is None
    assert cd.without_head(". " * 40 + "Grant to John") is None
    assert time.perf_counter() - t < 0.5


def test_a_row_whose_own_words_position_holds_twice_is_never_stripped():
    held = {(0, ROW): [OTHER, OTHER], (0, REST): [OWN]}
    assert cd.in_position(0, ROW, held, heads=True) == ROW


def test_a_row_the_parser_no_longer_reads_as_stored_is_not_headed(tmp_path):
    """A row whose head reads otherwise than the parser read it (`Parr` for
    `Part`) is not the parser's row: it is refused as not aligned, and not
    counted among those read without a head, though position holds its
    words without the head."""
    text = leaf322()
    db = corpus(tmp_path, text)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET entry_text = replace(entry_text,"
                 " '. Part I. 309', '. Parr I. 309') WHERE slug = 'a'")
    conn.commit()
    got = cd.survey_corpus(conn, cache_of(tmp_path, text), workers=1,
                           heads=True)
    named = {n["slug"]: n for n in got["results"][0]["named"]}
    assert named["a"]["in_position"] == cd.ALIGNS_NOT
    assert named["a"]["head"] == ". Parr I. 309"
    assert got["results"][0]["headed"] == []
