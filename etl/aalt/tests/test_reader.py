"""Choosing a parser by edition, and refusing an error page as a volume."""
from pathlib import Path

from etl.aalt import acquire, discover, reader

# One Latin writ as the early volumes print it: the date lives in the closing
# witness clause, and there is no marginal "Oct. 30." anywhere.
_WRIT = ("Rex vicecomiti Wiltesire salutem. Mandamus vobis quod habere "
         "faciatis priori de Ambresbir' decem quercus in foresta nostra. "
         "Teste rege apud Clarendon', xv. die Decembris, anno regni nostri ij.\n")
_LATIN = "19 HENRY III\n" + _WRIT * 60

# The same roll after the Record Office calendared it into English.
_CALENDAR = (
    "Membrane 12\n19 HENRY III\n"
    "Dec. 15. Mandate to the sheriff of Wiltshire to let the prior of "
    "Amesbury have ten oaks in the king's forest. By K.\n"
    "Dec. 16. Grant to John de Bello Campo of a tun of wine yearly.\n")

# The same writ as the Record Commission set it: the clerk's own suspensions,
# so the month is "Octobz" and the witness clause is "T." and not "Teste".
_DIPLOMATIC_WRIT = (
    "Rex vic Wiltes salt. Mandam vob qd here faciat prior de Ambresbir "
    "decem quercus in foresta nra. T. me ipo apud Westm. xxix. die Octobz, "
    "anno r. n. ix.\n")
_DIPLOMATIC = ("AB ANNO MCCIV. AD ANNUM MCCXXIV.\nA.D. 1207.]\n"
               + _DIPLOMATIC_WRIT * 300)


def test_edition_reads_the_latin_volume_as_latin():
    assert reader.edition(_LATIN) == reader.LATIN


def test_edition_reads_the_calendar_volume_as_calendar():
    assert reader.edition(_CALENDAR) == reader.CALENDAR


def test_a_quoted_witness_clause_does_not_reclassify_a_calendar():
    """An English calendar that prints one Latin writ is still a calendar: the
    floor is what stops a quotation from re-routing a whole volume."""
    assert reader.edition(_CALENDAR + _WRIT) == reader.CALENDAR


def test_latin_volume_yields_dated_writs_through_the_router():
    """The writ states its own regnal year ("anno regni nostri ij") and that
    beats the running head, so this is 15 Dec of 2 Henry III, not of 19."""
    rows = reader.parse_text(_LATIN, "closerollsofreig03grea")
    assert len(rows) > 1
    dated = [r for r in rows if r["entry_date"]]
    assert dated and dated[0]["entry_date"] == "1217-12-15"


def test_calendar_volume_still_goes_to_the_calendar_parser():
    rows = reader.parse_text(_CALENDAR, "calendarofpatent01grea")
    assert len(rows) == 2
    assert rows[0]["membrane"] == "12"          # only the calendar parser reads these


def test_auto_reign_reads_the_king_off_the_latin_heads():
    """"auto" must reach parse_latin too, or routing a volume there would
    silently blank every date it holds."""
    rows = reader.parse_text(_LATIN, "x", reign="auto")
    assert any(r["entry_date"] for r in rows)


# ------------------------------------------------- the third edition


def test_edition_reads_the_record_commission_volume_as_diplomatic():
    assert reader.edition(_DIPLOMATIC) == reader.DIPLOMATIC


def test_a_latin_edition_is_not_reclassified_as_diplomatic():
    """The Record Commission's clauses ARE Latin clauses with the month cut
    short, so the contracted count is high in a Public Record Office volume
    too. It is the ratio that separates them, and this is the volume that would
    be lost if the count alone decided."""
    assert reader.edition(_LATIN) == reader.LATIN


def test_the_diplomatic_volume_goes_to_its_own_parser():
    """Routed to parse_latin these writs date nothing at all: "Octobz" is not a
    month that reader can spell, which is the whole reason for the third
    branch."""
    rows = reader.parse_text(_DIPLOMATIC, "rotuli-litterarum-clausarum-vol-1")
    assert [r for r in rows if r["entry_date"]]


# ---------------------------------------- what the volume says it covers


def test_printed_range_reads_the_title_page_and_the_heads():
    text = ("EDWARD III. VOL. IX. A.D. 1350-1354.\n"
            + "".join(f"\n{y}.\n{_CALENDAR}" for y in (1350, 1351, 1352,
                                                       1353, 1354) for _ in range(4)))
    assert reader.printed_range(text) == (1350, 1354)


def test_a_garbled_title_page_does_not_beat_the_page_heads():
    """`calendarpatentr18offigoog` prints "A.D. 1840-1848" and its 427 page
    heads say 1340 to 1343. One statement against hundreds."""
    text = ("EDWARD III. A.D. 1840-1848.\n"
            + "".join(f"\n{y}.\n" for y in (1340, 1341, 1342, 1343) * 30))
    assert reader.printed_range(text) == (1340, 1343)


def test_a_title_page_widens_a_range_the_heads_only_half_agree_on():
    """Where the heads are in pieces the title page is the better witness, and
    the two are taken together rather than one instead of the other."""
    text = ("A.D. 1232-1247.\n"
            + "".join(f"\n{y}.\n" for y in (1240, 1241, 1242) * 20)
            + "".join(f"\n{y}.\n" for y in (1301, 1409, 1512, 1207) * 15))
    assert reader.printed_range(text) == (1232, 1247)


def test_no_legible_statement_is_reported_as_no_range():
    """Not as a range of nothing, and not as a pass: a caller has to be able to
    tell "checked and clean" from "could not be checked"."""
    assert reader.printed_range("Rex vicecomiti salutem. Teste rege.") == (None, None)


def test_outside_finds_the_entries_the_volume_cannot_hold():
    rows = [{"year": 1351}, {"year": 1372}, {"year": None}, {"year": 1346}]
    assert reader.outside(rows, (1350, 1354)) == [{"year": 1372}, {"year": 1346}]


def test_outside_reads_the_date_and_not_only_the_year_column():
    """etl.aalt.parse_latin fills `year` only for a writ that states its own
    regnal year, so 427 dated entries of one Close Roll carry a date and no
    year. Checking the column alone passed 15 writs dated seven years before
    the book begins."""
    rows = [{"entry_date": "1226-04-21", "year": None},
            {"entry_date": "1232-04-21", "year": None}]
    assert reader.outside(rows, (1231, 1234)) == [rows[0]]


def test_outside_accuses_nobody_when_there_is_no_range():
    assert reader.outside([{"year": 1372}], (None, None)) == []


def test_a_range_the_volume_contradicts_wholesale_is_refused():
    """The Inquisitions head their pages with a record number and a county, not
    a year, so the run of years this reader looks for is not there and what it
    finds is not a range. All sixteen ingested Inquisitions volumes would have
    had every date they hold withdrawn."""
    rows = [{"year": y} for y in (1272, 1273, 1274, 1275, 1276)]
    assert not reader.believable((1165, 1171), rows)
    assert reader.believable((1272, 1276), rows)


def test_the_guard_lets_a_real_range_through_even_when_it_excludes_plenty():
    """Measured, the rolls whose books head their pages with a year exclude 0%
    to 46% of their own dated entries and the Inquisitions 87% to 100%. Two
    Close Rolls scans sit at the top of that first band and their range is
    right; the entries outside it are the fault."""
    rows = [{"year": y} for y in (1339, 1340, 1341, 1342, 1343)]
    assert reader.believable((1338, 1341), rows)      # 40% out, and still the book's


def test_a_volume_with_no_dates_cannot_contradict_its_own_range():
    assert reader.believable((1350, 1354), [{"year": None}, {}])


def test_undate_withdraws_the_date_and_keeps_the_words():
    row = {"entry_text": "Grant to the abbot of Bury.", "entry_date": "1372-05-01",
           "year": 1372, "month": 5, "regnal_year": 46,
           "raw_date_text": "May 1.", "date_confidence": "exact"}
    reader.undate(row)
    assert row["entry_date"] is None and row["year"] is None
    assert row["date_confidence"] == "uncertain"
    assert row["raw_date_text"] == "May 1."          # the evidence is not in doubt
    assert row["entry_text"].startswith("Grant")     # and the writ is still a writ


# ------------------------------------ the day the regnal year turns over


def _writ(date, regnal, reign="hen3"):
    return {"entry_date": date, "year": int(date[:4]), "regnal_year": regnal,
            "reign": reign, "date_confidence": "inferred",
            "raw_date_text": "vij. die Octobris", "entry_text": "Mandatum est."}


def test_a_writ_before_the_anniversary_belongs_to_the_year_that_is_ending():
    """16 Henry III runs 28 Oct 1231 to 27 Oct 1232, so 7 October in it is
    1232. The month-only rule gives every October of the reign to the earlier
    year and put 692 writs a year early."""
    rows = [_writ("1231-10-07", 16)]
    assert reader.settle_regnal_years(rows, (1231, 1234))["corrected"] == 1
    assert rows[0]["entry_date"] == "1232-10-07" and rows[0]["year"] == 1232


def test_a_writ_on_the_anniversary_is_left_alone():
    rows = [_writ("1231-10-28", 16)]
    assert reader.settle_regnal_years(rows, (1231, 1234))["agree"] == 1
    assert rows[0]["entry_date"] == "1231-10-28"


def test_edward_iis_boundary_is_his_own_and_not_henrys():
    """8 July 1307, so 6 July of 5 Edward II is 1312 and 9 July is 1311."""
    rows = [_writ("1311-07-06", 5, "edw2"), _writ("1311-07-09", 5, "edw2")]
    reader.settle_regnal_years(rows, (1307, 1313))
    assert rows[0]["entry_date"] == "1312-07-06"
    assert rows[1]["entry_date"] == "1311-07-09"


def test_a_contradiction_outside_that_window_keeps_the_date_and_drops_the_claim():
    """Two witnesses disagreeing by three years is not the boundary, and
    neither can be preferred without reading the page. The date the parser read
    stands, because the running head it came from is evidence; the corpus stops
    standing behind it, and the regnal claim goes."""
    rows = [_writ("1238-02-20", 25)]
    assert reader.settle_regnal_years(rows, (1237, 1242))["contradicted"] == 1
    assert rows[0]["entry_date"] == "1238-02-20"
    assert rows[0]["date_confidence"] == "uncertain"
    assert rows[0]["regnal_year"] is None


def test_a_correction_that_would_leave_the_books_covers_is_refused():
    """The book is the check of last resort: a corrected year it cannot hold
    means the regnal numeral was misread, not the date."""
    rows = [_writ("1250-10-15", 30)]
    assert reader.settle_regnal_years(rows, (1247, 1251))["contradicted"] == 1
    assert rows[0]["date_confidence"] == "uncertain"


def test_a_regnal_year_the_reign_never_had_leaves_the_entry_undated():
    rows = [_writ("1240-05-01", 99)]
    assert reader.settle_regnal_years(rows, (1237, 1242))["refused"] == 1
    assert rows[0]["entry_date"] is None
    assert rows[0]["raw_date_text"] == "vij. die Octobris"


# ------------------------------------------- one scan per printed book


def _volume(tmp_path, name, lo, hi, copies=3):
    """A scan that states its range on the title page and at every page head,
    and whose writs really are dated inside it: the regnal head is the one that
    begins in `lo`, so "Dec. 15." falls in the volume's own first year."""
    regnal = lo - 1216 + 1                       # Henry III acceded in 1216
    body = _CALENDAR.replace("19 HENRY III", f"{regnal} HENRY III") * copies
    heads = "".join(f"\n{y}.\n" for y in range(lo, hi + 1) for _ in range(6))
    p = tmp_path / f"{name}.txt"
    p.write_text(f"A.D. {lo}-{hi}.\n{heads}\n" + body)
    return str(p)


def test_pick_keeps_one_scan_of_each_printed_book(tmp_path):
    """Three books, four scans, and the book with two scans loses one of them.

    Grouped on the dates a parser recovered, these would collapse: the reading
    of a Latin volume spills years past its own covers, and two spilt spans
    overlap. Grouped on what each book PRINTS about itself they do not."""
    paths = [
        _volume(tmp_path, "vol1_a", 1227, 1231),
        _volume(tmp_path, "vol1_b", 1227, 1231, copies=2),
        _volume(tmp_path, "vol2", 1231, 1234),
        _volume(tmp_path, "vol3", 1234, 1237),
    ]
    rows = reader.pick(paths, roll="close", quiet=True)
    kept = [r["identifier"] for r in rows if r["chosen"] == "yes"]
    assert len(kept) == 3                       # three books, not one and not four
    assert "vol2" in kept and "vol3" in kept
    assert sorted(r["identifier"] for r in rows if r["chosen"] != "yes") == ["vol1_b"]


def test_pick_reports_a_scan_that_states_no_range(tmp_path):
    """It still gets a group and a row; the row says the range was unreadable,
    so nobody reads its grouping as a fact about the book."""
    p = tmp_path / "nameless.txt"
    p.write_text(_CALENDAR * 3)
    rows = reader.pick([str(p)], roll="close", quiet=True)
    assert rows[0]["note"] == "no printed range on the page"


# ------------------------------- a finished writ must look finished


def test_a_diplomatic_writ_ends_closed_so_the_next_one_is_not_glued_to_it():
    """etl.fragments joins an entry that "stops mid-sentence" to the one before
    it. Every entry the Record Commission reader emits ends at its dating
    clause and is therefore finished, but the scanner leaves an asterisk or a
    Roman numeral where the page prints a full stop, and 1,219 of 1,510
    entries of Rotuli Chartarum were read as torn in half. The volume came out
    of the pipeline as 685 rows, 298 of them holding two or more charters."""
    from etl import fragments
    from etl.aalt import parse_diplomatic
    rows = parse_diplomatic.parse_text(_DIPLOMATIC, "rotulichartarumi00grea")
    assert rows
    assert not [r for r in rows if fragments._ends_open(r["entry_text"])]


def test_a_writ_that_already_ends_closed_is_not_given_a_second_stop():
    from etl.aalt.parse_diplomatic import _closed
    assert _closed("T. me ipo apud Westm.") == "T. me ipo apud Westm."
    assert _closed("T. ut s*") == "T. ut s*."
    assert _closed("") == ""


# --------------------------------------------- the other ingest path


def test_build_ia_gates_on_the_same_printed_range(tmp_path):
    """etl.aalt.build_ia reads the coordinate layer, which strips out the title
    page and the running heads on its way to the writs, so the range is read
    from the flattened text cached beside it. Without this the check lives only
    in the pass that measures gaps and never in the pass that ingests."""
    from etl.aalt import build_ia
    (tmp_path / "v1_djvu.txt").write_text(
        "A.D. 1350-1354.\n" + "".join(f"\n{y}.\n" for y in (1350, 1351, 1352,
                                                            1353, 1354) * 8))
    rows = [{"entry_date": "1351-05-01", "year": 1351},
            {"entry_date": "1352-05-01", "year": 1352},
            {"entry_date": "1372-05-01", "year": 1372}]
    assert build_ia.validate(rows, "v1", str(tmp_path)) == {
        "printed": [1350, 1354], "outside": 1}
    assert rows[0]["entry_date"] == "1351-05-01"
    assert rows[2]["entry_date"] is None


def test_build_ia_says_so_when_it_could_not_check(tmp_path):
    """No cached text means no range and no gate, and the manifest carries that
    as itself rather than as a clean bill."""
    from etl.aalt import build_ia
    got = build_ia.validate([{"entry_date": "1372-05-01", "year": 1372}],
                            "missing", str(tmp_path))
    assert got == {"printed": [None, None], "outside": None}


def test_is_ocr_text_rejects_an_nginx_error_page(tmp_path):
    p = tmp_path / "vol.txt"
    p.write_text("<html>\n<head><title>404 Not Found</title></head>\n</html>\n")
    assert not acquire.is_ocr_text(p)


def test_is_ocr_text_rejects_the_archives_item_not_available_page(tmp_path):
    p = tmp_path / "vol.txt"
    p.write_text("<!DOCTYPE html>\n<html lang=\"en\">\n<title>Item not available</title>")
    assert not acquire.is_ocr_text(p)


def test_is_ocr_text_accepts_a_short_book(tmp_path):
    """A content test, not a size test: a pamphlet is still a real text."""
    p = tmp_path / "vol.txt"
    p.write_text("The CONTENTS of the ACT for taking Inquisitions Post mortem.")
    assert acquire.is_ocr_text(p)


def test_djvu_text_name_returns_the_name_the_item_really_uses(monkeypatch):
    """The Archive names a derivative after the uploader's stem, not the
    identifier, which is what made <id>/<id>_djvu.txt 404 on real volumes."""
    monkeypatch.setattr(discover, "curl_json", lambda *a, **k: {"result": [
        {"name": "__ia_thumb.jpg"},
        {"name": "CalendarLiberateRollsHenryIIIvol2_djvu.txt"}]})
    assert (discover.djvu_text_name("calendar-liberate-rolls-henry-iiivol-2", None)
            == "CalendarLiberateRollsHenryIIIvol2_djvu.txt")
    assert discover.has_text_layer("calendar-liberate-rolls-henry-iiivol-2", None)


def test_a_lending_restricted_item_does_not_count_as_readable(monkeypatch):
    """The Archive lists a _djvu.txt for a lending item and then answers 403 for
    it; counting that as readable is what put unfetchable volumes in the plan."""
    monkeypatch.setattr(discover, "curl_json", lambda *a, **k: {
        "result": [{"name": "x_djvu.txt"}],
        "metadata": {"access-restricted-item": "true"}})
    assert discover.djvu_text_name("x", None) == "x_djvu.txt"
    assert discover.is_restricted("x", None)
    assert not discover.has_text_layer("x", None)


def test_djvu_text_name_is_none_when_the_item_carries_no_text(monkeypatch):
    monkeypatch.setattr(discover, "curl_json",
                        lambda *a, **k: {"result": [{"name": "scan.pdf"}]})
    assert discover.djvu_text_name("x", None) is None
    assert not discover.has_text_layer("x", None)


def test_download_text_retries_under_the_items_own_file_name(tmp_path, monkeypatch):
    tried = []

    def fake_curl(url, dest, **kw):
        tried.append(url)
        if url.endswith("/vol2/vol2_djvu.txt"):
            return False                       # the conventional name 404s
        Path(dest).write_text("Rex vicecomiti salutem. Teste rege.")
        return True

    monkeypatch.setattr(acquire, "curl_to_file", fake_curl)
    monkeypatch.setattr(acquire, "djvu_text_name", lambda i: "RealStem_djvu.txt")
    dest = tmp_path / "vol2.txt"
    nbytes, digest, used = acquire.download_text(
        "vol2", "https://archive.org/download/vol2/vol2_djvu.txt", dest)
    assert used.endswith("/vol2/RealStem_djvu.txt")   # the manifest records the truth
    assert nbytes and digest
    assert len(tried) == 2
