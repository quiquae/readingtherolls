"""The walled volumes: which copy a member outside the United States can open,
which absent years each closes, and how a downloaded PDF is read.

On 9 November 2026 HathiTrust's Bibliographic API rated 58 of the 61 volumes
this corpus lacks open to a reader outside the United States. The download is
a person's; what these pin is everything either side of it: that a rights code
is read by where the reader is, that a year two volumes share is counted once,
and that a PDF is named only by an identifier it carries itself and refused
when its printed years are not its volume's.
"""
import json
import shutil
import sqlite3

import pytest

from etl.aalt import hathitrust as ht
from etl.aalt.tests.pdfmaker import minimal_pdf

needs_poppler = pytest.mark.skipif(not shutil.which("pdftotext"),
                                   reason="poppler's pdftotext not installed")


def _row(**kw):
    r = {"roll": "close", "series_dir": "calendar_of_close_rolls",
         "volume": "Calendar of Close Rolls, Henry VI vol III", "kind": "calendar",
         "printed_first": "1435", "printed_last": "1441", "published": "1937",
         "htid": "mdp.35112103530053", "copies": "mdp.35112103530053;mdp.39015005383255",
         "rights": "", "open_outside_us": "", "years_closed": "", "closes": "",
         "status": "proposed", "decided_by": "etl.aalt.hathitrust", "checked_on": "", "note": ""}
    r.update(kw)
    return r


# ------------------------------------------------------------ rights

def test_a_rights_code_is_read_by_where_the_reader_is():
    assert ht.is_open("pd") and ht.is_open("icus")
    assert not ht.is_open("pdus") and not ht.is_open("ic") and not ht.is_open("und")
    assert not ht.is_open("")                  # unanswered is never open
    assert ht.is_open("pdus", "us") and not ht.is_open("icus", "us")


def test_the_copy_chosen_is_open_and_pd_before_icus():
    rights = {"a": "icus", "b": "pd", "c": "ic", "d": "pdus"}
    assert ht.choose_copy(rights, ["a", "b"]) == "b"
    assert ht.choose_copy(rights, ["a", "c"]) == "a"
    assert ht.choose_copy(rights, ["c", "d"]) == ""
    assert ht.choose_copy(rights, ["c", "d"], "us") == "d"


def test_one_answer_names_every_item_of_its_record():
    asked = []

    def fetch(h):
        asked.append(h)
        return {"items": [{"htid": "x.1", "rightsCode": "pd"},
                          {"htid": "x.2", "rightsCode": "icus"}]}

    got = ht.ask_rights(["x.1", "x.2", "x.1", "y.9"], fetch, pause=0)
    assert asked == ["x.1", "y.9"]             # x.2 learned from x.1's record
    assert got["x.2"] == "icus" and got["y.9"] == ""


# ------------------------------------------------------------ years

def test_spans_and_unspan_are_inverses():
    ys = [1393, 1396, 1397, 1398, 1399, 1405]
    assert ht.spans(ys) == "1393, 1396-1399, 1405"
    assert ht.unspan(ht.spans(ys)) == set(ys)
    assert ht.spans([]) == "" and ht.unspan("") == set()


def _corpus(years_by_roll):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT)")
    conn.execute("CREATE TABLE entries (id INTEGER PRIMARY KEY, roll_type_id INT,"
                 " year INT, date_confidence TEXT, source TEXT)")
    for i, (roll, years) in enumerate(years_by_roll.items(), 1):
        conn.execute("INSERT INTO roll_types VALUES (?, ?)", (i, roll))
        for y in years:
            conn.execute("INSERT INTO entries (roll_type_id, year, source) VALUES (?, ?, 'ia')",
                         (i, y))
    return conn


def test_refresh_fills_rights_copy_and_absent_years():
    conn = _corpus({"close": [1435, 1436, 1440]})
    rows = [_row(),
            _row(volume="Calendar of Close Rolls, Henry IV vol V (index)", kind="index",
                 printed_first="1399", printed_last="1413", htid="i.1", copies="i.1")]

    def fetch(h):
        return {"items": [{"htid": "mdp.35112103530053", "rightsCode": "ic"},
                          {"htid": "mdp.39015005383255", "rightsCode": "pd"},
                          {"htid": "i.1", "rightsCode": "pd"}]}

    out = ht.refresh(rows, conn, fetch, today="2026-11-09", pause=0)
    vol = out[0]
    assert vol["htid"] == "mdp.39015005383255"         # the open copy, not the seed
    assert vol["rights"] == "pd" and vol["open_outside_us"] == "yes"
    assert vol["copies"] == "mdp.35112103530053=ic;mdp.39015005383255=pd"
    assert vol["years_closed"] == "4" and vol["closes"] == "1437-1439, 1441"
    assert out[1]["years_closed"] == "0"               # an index dates nothing


def test_a_second_refresh_reads_what_the_first_wrote():
    # The first refresh writes copies as "htid=rights". On 9 November 2026 the
    # second read those back as ids, asked the API about "mdp.x=pd", and
    # wrote 61 of 62 volumes shut.
    conn = _corpus({"close": [1435]})

    def fetch(h):
        return {"items": [{"htid": "mdp.35112103530053", "rightsCode": "ic"},
                          {"htid": "mdp.39015005383255", "rightsCode": "pd"}]}

    once = ht.refresh([_row()], conn, fetch, today="2026-11-09", pause=0)
    twice = ht.refresh(once, conn, fetch, today="2026-11-09", pause=0)
    assert twice == once
    assert twice[0]["open_outside_us"] == "yes"


def test_an_unanswered_copy_keeps_its_last_rating_or_stops_the_write():
    # On 9 November 2026 one unanswered call turned CPR Henry VII vol I shut
    # and dropped 5 years from the list.
    conn = _corpus({"close": [1435]})
    answered = {"items": [{"htid": "mdp.35112103530053", "rightsCode": "ic"},
                          {"htid": "mdp.39015005383255", "rightsCode": "pd"}]}
    once = ht.refresh([_row()], conn, lambda h: answered, today="2026-11-09", pause=0)
    silent = ht.refresh(once, conn, lambda h: {}, today="2026-11-09", pause=0)
    assert silent[0]["open_outside_us"] == "yes" and silent[0]["rights"] == "pd"
    assert ht.unanswered(silent) == []
    new = ht.refresh([_row()], conn, lambda h: {}, today="2026-11-09", pause=0)
    assert new[0]["open_outside_us"] == "no"
    assert ht.unanswered(new) == ["mdp.35112103530053", "mdp.39015005383255"]


def test_a_year_two_volumes_share_is_counted_once():
    rows = [_row(open_outside_us="yes", closes="1494-1509", years_closed="16",
                 roll="patent", volume="CPR Henry VII vol II"),
            _row(open_outside_us="yes", closes="1487, 1490-1494", years_closed="6",
                 roll="patent", volume="CPR Henry VII vol I"),
            _row(open_outside_us="no", closes="1261-1266", years_closed="6",
                 roll="liberate", volume="CLR vol V")]
    assert {k: len(v) for k, v in ht.distinct_closed(rows).items()} == {"patent": 21}
    md = ht.checklist(rows)
    assert "close 21 absent years" in md
    assert "Not open from outside the United States" in md and "CLR vol V" in md


# ------------------------------------------------------------ intake

def _calendar_page(year, n=30):
    return [f"{year}. HENRY VI. MEMBRANE {i}." if i % 2 else
            f"To the sheriff of Kent. Order to deliver ... {year}" for i in range(n)]


def _write(tmp_path, name, pages):
    p = tmp_path / name
    p.write_bytes(minimal_pdf(pages))
    return p


COVER = ["Calendar of the close rolls preserved in the Public Record Office",
         "Great Britain. Public Record Office.",
         "https://hdl.handle.net/2027/mdp.35112103530053",
         "Public Domain, Google-digitized / http://www.hathitrust.org/access_use#pd-google",
         "Generated for a reader (University of Oxford) on 2026-11-10 09:00 GMT"]


@needs_poppler
def test_intake_reads_a_downloaded_volume_and_keeps_its_record(tmp_path):
    rows = [_row()]
    pdf = _write(tmp_path, "download.pdf",
                 [COVER] + [_calendar_page(y) for y in (1435, 1437, 1439, 1441)])
    texts = tmp_path / "texts"
    verdict, msg = ht.intake_one(pdf, rows, texts=texts)
    assert verdict == "ok", msg
    dest = texts / "calendar_of_close_rolls" / "hathi_mdp.35112103530053.txt"
    body = dest.read_text(encoding="utf-8")
    assert body.count("\f") == 3                        # four book pages, coversheet gone
    assert "hathitrust" not in body.lower() and "Generated for" not in body
    rec = json.loads((dest.parent / "manifest.json").read_text())[dest.name]
    assert rec["url"] == "https://babel.hathitrust.org/cgi/pt?id=mdp.35112103530053"
    assert rec["coversheet_dropped"] is True and rec["stamp_lines_dropped"] == 3
    assert rec["pages_in_pdf"] == 5 and rec["pages_read"] == 4
    assert rec["identified_by"] == "mdp.35112103530053 in its text"
    assert ht.intake_one(pdf, rows, texts=texts)[0] == "skip"


@needs_poppler
def test_a_stamp_on_every_page_is_dropped_and_counted(tmp_path):
    stamp = "Generated for a reader on 2026-11-10 / https://hdl.handle.net/2027/mdp.35112103530053"
    pages = [_calendar_page(y) + [stamp] for y in (1436, 1438, 1440)]
    pdf = _write(tmp_path, "x.pdf", pages)
    verdict, msg = ht.intake_one(pdf, [_row()], texts=tmp_path / "t")
    assert verdict == "ok", msg
    assert "3 stamp lines dropped" in msg and "coversheet" not in msg


@needs_poppler
def test_the_filename_names_a_volume_when_its_text_does_not(tmp_path):
    pdf = _write(tmp_path, "mdp_39015005383255.pdf", [_calendar_page(y) for y in (1436, 1440)])
    verdict, msg = ht.intake_one(pdf, [_row()], texts=tmp_path / "t")
    assert verdict == "ok", msg
    assert (tmp_path / "t" / "calendar_of_close_rolls" / "hathi_mdp.39015005383255.txt").exists()


@needs_poppler
def test_a_volume_whose_years_are_not_its_own_is_refused(tmp_path):
    pdf = _write(tmp_path, "mdp.35112103530053.pdf",
                 [_calendar_page(y) for y in (1461, 1463, 1465)])   # Edward IV's years
    verdict, msg = ht.intake_one(pdf, [_row()], texts=tmp_path / "t")
    assert verdict == "refused" and "inside 1435-1441" in msg
    assert not (tmp_path / "t").exists()
    assert ht.intake_one(pdf, [_row()], force=True, texts=tmp_path / "t")[0] == "ok"


@needs_poppler
def test_a_pdf_naming_no_wanted_volume_or_two_is_refused(tmp_path):
    rows = [_row(), _row(volume="CCR Henry VI vol IV", htid="mdp.35112103530061",
                         copies="mdp.35112103530061")]
    stray = _write(tmp_path, "book.pdf", [_calendar_page(1436)])
    assert ht.intake_one(stray, rows, texts=tmp_path / "t")[0] == "refused"
    both = _write(tmp_path, "two.pdf", [["mdp.35112103530053 mdp.35112103530061"]
                                        + _calendar_page(1436)])
    verdict, msg = ht.intake_one(both, rows, texts=tmp_path / "t")
    assert verdict == "refused" and "more than one" in msg


@needs_poppler
def test_an_image_only_pdf_is_refused_not_written_empty(tmp_path):
    pdf = _write(tmp_path, "mdp.35112103530053.pdf", [[], [], []])
    verdict, msg = ht.intake_one(pdf, [_row()], texts=tmp_path / "t")
    assert verdict == "refused" and "no text layer" in msg and "ocr_pdf" in msg
    assert not (tmp_path / "t").exists()


def test_the_wanted_list_lands_only_where_gapfill_looks():
    rows = ht.load_wanted()
    assert len(rows) == 62
    assert {r["series_dir"] for r in rows} <= set(ht.SERIES_DIRS)
    assert all(ht.SERIES_DIRS[r["series_dir"]] == r["roll"] for r in rows)
    assert all(r["htid"] in r["copies"] for r in rows)
