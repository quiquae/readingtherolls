"""The source-agnostic OCR foundation: reign math past Edward III, Tesseract TSV
parsing, printed-page-number tracking, and the pluggable coordinate core."""
from etl.aalt import reigns, ocr_tesseract, parse_djvu


# --- reign extension --------------------------------------------------------

def test_reign_year_new_reigns():
    # Richard II acceded 22 Jun 1377, so regnal 1 holds TWO Junes and the day
    # decides which: the 22nd onward is 1377, the 1st to the 21st is 1378.
    # This test asserted 1377 for June with no day at all, which is the very
    # rule that dated 17,344 entries a year early.
    assert reigns.reign_year("ric2", 1, 6, 22) == 1377
    assert reigns.reign_year("ric2", 1, 6, 21) == 1378
    assert reigns.reign_year("ric2", 1, 1) == 1378          # January is unambiguous
    assert reigns.reign_year("hen6", 10, 9, 1) == 1431      # acceded 1 Sep
    assert reigns.reign_year("hen7", 1, 8, 22) == 1485      # acceded 22 Aug
    assert reigns.reign_year("hen7", 1, 8, 21) == 1486


def test_reign_year_refuses_the_accession_month_without_a_day():
    """The honest answer where the year is genuinely undetermined.

    June 1377 under Richard II is either 1377 or 1378 depending on a day the
    caller has not supplied, and picking one is how this whole class of error
    began. None is recorded as uncertain by every caller; a number would be
    recorded as `inferred`."""
    assert reigns.reign_year("ric2", 1, 6) is None
    assert reigns.reign_year("hen7", 1, 8) is None
    assert reigns.reign_year("edw3", 4, 1) is None
    # a month either side of the accession month is never ambiguous
    assert reigns.reign_year("ric2", 1, 5) == 1378
    assert reigns.reign_year("ric2", 1, 7) == 1377


def test_reign_year_rejects_out_of_span_regnal():
    # a mis-read regnal number gives an impossible year -> None (flagged), not a
    # fabricated date. Richard II reigned 1377-1399, so regnal 38 (->1414) is out.
    assert reigns.reign_year("ric2", 38, 6, 22) is None
    assert reigns.reign_year("edw4", 30, 6, 1) is None   # ->1490, past 1483
    assert reigns.reign_year("ric2", 22, 6, 22) == 1398  # a valid regnal is kept
    assert reigns.reign_year("hen6", 45, 9, 1) == 1466   # readeption span allowed
    # the guard must also cover the CORE config reigns (edw1-edw3), which date via
    # the shared regnal_to_year -- Edward II reigned 1307-1327, so regnal 38 (->1345)
    # is a misread and must be rejected, not fabricated.
    assert reigns.reign_year("edw2", 38, 6, 1) is None   # ->1345, past 1327
    assert reigns.reign_year("edw2", 20, 6, 1) == 1327   # last valid Edw II regnal
    assert reigns.reign_year("edw1", 40, 6, 1) is None   # ->1311, past Edw I's 1307


def test_reign_year_defers_to_config_for_known_reigns():
    from etl.parsing import regnal_to_year
    for m in (1, 6, 11):
        assert reigns.reign_year("edw3", 20, m) == regnal_to_year("edw3", 20, m)


def test_accession_year_orders_reigns_forward():
    # the chronological key spans the config reigns and the extended ones
    assert reigns.accession_year("edw4") == 1461
    assert reigns.accession_year("ric3") == 1483
    assert reigns.accession_year("edw1") == 1272          # from etl.config
    assert reigns.accession_year("ric3") > reigns.accession_year("edw4")


# --- multi-reign volume: per-page reign from the UPPERCASE running head ----------

def _reign_page(head_words, day, name):
    """A minimal page (kept under the pooled-word floor so the column split uses the
    fixed test threshold): an UPPERCASE running head, a margin date, then body."""
    return [head_words,
            [(120, "Oct."), (200, day), (430, "Grant"), (560, "to"), (720, name)],
            [(430, "of"), (560, "the"), (700, "manor"), (840, "aforesaid.")]]


def test_multireign_volume_switches_on_confirmed_transition(monkeypatch):
    # A real 1461-1485 CPR volume runs Edward IV -> Richard III: the switch commits
    # once the new reign is confirmed across pages. Verified here with a low threshold
    # for a compact fixture; the production _REIGN_SWITCH_MIN (4, which stops even a
    # 3-page misread cluster from flipping) is tuned and validated on the real volumes.
    monkeypatch.setattr(parse_djvu, "_REIGN_SWITCH_MIN", 2)
    p1 = _reign_page([(120, "22"), (430, "EDWARD"), (560, "IV.")], "6.", "Roger.")
    p2 = _reign_page([(120, "2"), (430, "RICHARD"), (560, "III.")], "8.", "Anne.")   # 1st
    p3 = _reign_page([(120, "2"), (430, "RICHARD"), (560, "III.")], "9.", "Hugh.")   # 2nd
    entries = parse_djvu._parse_pages([(p1, 10), (p2, 12), (p3, 14)], "vol",
                                      "edw4", split=False, source="ia-tesseract")
    assert len(entries) == 3
    assert entries[0]["reign"] == "edw4" and entries[0]["entry_date"] == "1482-10-06"
    assert entries[1]["reign"] == "edw4"   # one Richard III head is not enough
    assert entries[2]["reign"] == "ric3" and entries[2]["entry_date"] == "1484-10-09"


def test_detect_reign_pages_picks_the_mode_not_a_misread():
    # reign='auto' seeds the parser from the dominant running head; the king is read
    # right, only the numeral scatters, so the mode is robust where "earliest" is not.
    pages = [
        [[(120, "16"), (300, "EDWARD"), (900, "IV.")]],   # edw4
        [[(120, "17"), (300, "EDWARD"), (900, "IV.")]],   # edw4
        [[(120, "17"), (300, "EDWARD"), (900, "I.")]],    # a II/IV->I glyph misread
        [[(120, "2"), (300, "RICHARD"), (900, "III.")]],  # a later reign, minority
    ]
    assert parse_djvu.detect_reign_pages(pages) == "edw4"
    assert parse_djvu.detect_reign_pages([[[(1, "just"), (2, "body")]]]) is None


def test_single_running_head_misread_does_not_flip_reign():
    # The failure that misdated 380 Edward II entries by 19 years: one leaf's head
    # OCR'd "6 EDWARD IIl" (a stray minim) parses as "6 Edward III" -> a forward-only
    # switch would flip the rest of the volume to Edward III. Confirmation prevents it:
    # a lone misread between real "EDWARD II" heads never commits.
    p1 = _reign_page([(120, "20"), (430, "EDWARD"), (560, "II.")], "6.", "Roger.")
    p2 = _reign_page([(120, "6"), (430, "EDWARD"), (560, "IIl.")], "8.", "Anne.")   # misread
    p3 = _reign_page([(120, "20"), (430, "EDWARD"), (560, "II.")], "9.", "Hugh.")
    entries = parse_djvu._parse_pages([(p1, 10), (p2, 12), (p3, 14)], "vol", "edw2",
                                      split=False, source="ia-tesseract")
    assert len(entries) == 3
    assert [e["reign"] for e in entries] == ["edw2", "edw2", "edw2"]
    # the misread page is dated in Edward II's reign (regnal 6 -> 1312), not 1332
    assert entries[1]["entry_date"].startswith("1312")


# --- Tesseract TSV -> page ---------------------------------------------------

TSV = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
       "5\t1\t1\t1\t1\t1\t222\t428\t60\t40\t96\tNov.\n"
       "5\t1\t1\t1\t1\t2\t333\t428\t30\t40\t95\t3.\n"
       "5\t1\t1\t1\t1\t3\t430\t428\t120\t40\t96\tGrant\n"
       "5\t1\t1\t1\t2\t1\t177\t500\t200\t40\t92\tWestminster.\n"
       "5\t1\t1\t1\t2\t2\t430\t500\t80\t40\t95\tto\n")


def test_tsv_to_page_groups_lines_keeps_x_and_confidence():
    page = ocr_tesseract.tsv_to_page(TSV)
    assert len(page) == 2                        # two lines
    assert page[0][0][:2] == (222, "Nov.")       # (left_x, text, conf), sorted by x
    assert page[0][0][2] == 96.0                 # confidence carried through
    assert page[1][0][:2] == (177, "Westminster.")


def test_entry_carries_mean_ocr_confidence():
    # words as (x, text, conf); the entry's ocr_confidence = mean of its body words
    lines = [
        [(210, "Nov.", None), (300, "3.", None), (430, "Grant", 95.0), (600, "to", 90.0)],
        [(430, "William", 80.0), (600, "de", 70.0), (760, "Kaynesham.", 60.0)],
        [(430, "the", 88.0), (600, "manor", 92.0), (760, "aforesaid.", 84.0)],
        [(430, "held", 90.0), (600, "of", 85.0), (760, "the", 88.0), (900, "king.", 91.0)],
    ]
    entries = parse_djvu._parse_pages([(lines, 5)], "vol", "edw1", split=False,
                                      source="ia-tesseract")
    assert len(entries) == 1
    c = entries[0]["ocr_confidence"]
    assert c is not None and 80 <= c <= 90       # mean of the body-word confidences


# --- page number + pluggable core -------------------------------------------

def test_page_number_from_running_head():
    page = [[(120, "44"), (790, "CALENDAR"), (1100, "OF"), (1400, "PATENT")]]
    assert parse_djvu._page_number(page) == 44
    assert parse_djvu._page_number([[(430, "Grant"), (600, "to")]]) is None


def test_core_runs_on_generic_pages_with_page_number():
    # feed the core (lines, page_no) pages directly, as a front end would — the page
    # number is supplied (44), a regnal header, then a dated entry with margin place.
    lines = [
        [(210, "1"), (430, "EDWARD"), (900, "I.")],                 # regnal
        [(210, "Nov."), (300, "3."), (430, "Grant"), (600, "to"), (760, "William.")],
        [(210, "Westminster."), (430, "of"), (600, "the"), (760, "manor.")],
        [(430, "To"), (600, "hold"), (760, "for"), (900, "life.")],   # body-only lines
        [(430, "witnessed"), (700, "by"), (800, "the"), (900, "chancellor.")],
        [(430, "at"), (600, "the"), (760, "same"), (900, "place.")],
        [(430, "on"), (600, "the"), (760, "day"), (900, "aforesaid.")],
    ]
    entries = parse_djvu._parse_pages([(lines, 44)], "vol", "edw1", split=False,
                                      source="ia-tesseract")
    assert len(entries) == 1
    e = entries[0]
    assert e["source"] == "ia-tesseract"
    # 3 Nov., 1 Edward I. He acceded 20 November, so his first regnal
    # year runs 20 Nov 1272 to 19 Nov 1273 and the 3rd of November in
    # it is the SECOND November, 1273. This fixture asserted 1272 and
    # was pinning the accession-month bug in place.
    assert e["entry_date"] == "1273-11-03"
    assert e["raw_location_text"] == "Westminster"
    assert e["page_number"] == 44
    assert "p.44" in e["source_ref"]


# --- second-chance OCR (retry_low_conf) --------------------------------------

def _tsv_with_conf(conf, text="word"):
    return ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop"
            "\twidth\theight\tconf\ttext\n"
            f"5\t1\t1\t1\t1\t1\t100\t10\t50\t20\t{conf}\t{text}\n")


def test_mean_conf_scores_a_leaf():
    assert ocr_tesseract._mean_conf(_tsv_with_conf(80.0)) == 80.0
    assert ocr_tesseract._mean_conf("level\t...\n") is None


def test_retry_selects_only_weak_leaves_with_images(tmp_path, monkeypatch):
    cache = str(tmp_path)
    # leaf 0: weak (conf 40) with image; leaf 1: strong (conf 95) with image;
    # leaf 2: weak but NO cached image -> must be skipped, never re-downloaded
    for leaf, conf, img in ((0, 40.0, True), (1, 95.0, True), (2, 30.0, False)):
        (tmp_path / f"v_leaf{leaf}.tsv").write_text(_tsv_with_conf(conf))
        if img:
            (tmp_path / f"v_leaf{leaf}.jpg").write_bytes(b"x" * 600)
    retried = []

    def fake_retry(args):
        ident, leaf, cd, psms = args
        retried.append(leaf)
        return (leaf, 40.0, 55.0)

    monkeypatch.setattr(ocr_tesseract, "_retry_leaf", fake_retry)
    stats = ocr_tesseract.retry_low_conf("v", cache, threshold=70.0,
                                         jobs=1, quiet=True)
    assert retried == [0]
    assert stats["weak"] == 1 and stats["improved"] == 1
    assert stats["mean_before"] == 40.0 and stats["mean_after"] == 55.0


def test_retry_leaf_keeps_the_better_tsv(tmp_path, monkeypatch):
    cache = str(tmp_path)
    tsv = tmp_path / "v_leaf0.tsv"
    tsv.write_text(_tsv_with_conf(40.0, "garble"))
    (tmp_path / "v_leaf0.jpg").write_bytes(b"x" * 600)

    def fake_run(cmd, **kw):
        # "tesseract img base --psm N ..." writes base.tsv
        base = cmd[2]
        psm = cmd[4]
        conf = {"6": 88.0, "3": 20.0}[psm]
        with open(base + ".tsv", "w") as f:
            f.write(_tsv_with_conf(conf, f"better{psm}"))
        class R: returncode = 0
        return R()

    monkeypatch.setattr(ocr_tesseract.subprocess, "run", fake_run)
    leaf, before, after = ocr_tesseract._retry_leaf(("v", 0, cache, ("6", "3")))
    assert (before, after) == (40.0, 88.0)
    assert "better6" in tsv.read_text()          # psm 6 won, psm 3 discarded


def test_retry_leaf_never_regresses(tmp_path, monkeypatch):
    cache = str(tmp_path)
    tsv = tmp_path / "v_leaf0.tsv"
    tsv.write_text(_tsv_with_conf(90.0, "good"))
    (tmp_path / "v_leaf0.jpg").write_bytes(b"x" * 600)

    def fake_run(cmd, **kw):
        with open(cmd[2] + ".tsv", "w") as f:
            f.write(_tsv_with_conf(10.0, "worse"))
        class R: returncode = 0
        return R()

    monkeypatch.setattr(ocr_tesseract.subprocess, "run", fake_run)
    _leaf, before, after = ocr_tesseract._retry_leaf(("v", 0, cache, ("6",)))
    assert before == after == 90.0
    assert "good" in tsv.read_text()             # original kept
