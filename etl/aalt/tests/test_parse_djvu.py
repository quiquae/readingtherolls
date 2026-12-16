"""Coordinate-aware DjVu parser: column split, place/date recovery, OCR month
fold, running-head skip, and edge cases."""
from etl.aalt import parse_djvu as P


# --- pure helpers -----------------------------------------------------------

def test_fix_months_folds_ocr_misreadings():
    assert P._fix_months("Bee. 4") == "Dec. 4"
    assert P._fix_months("Jnne 21") == "June 21"
    assert P._fix_months("Westminster") == "Westminster"   # untouched


def test_clean_place_strips_page_numbers_and_dates():
    # a place names one location: a repeated token (from a merged split) collapses
    assert P._clean_place("New Temple, Bee. 4. New Temple. 96137") == "New Temple"
    assert P._clean_place("Westminster.") == "Westminster"
    assert P._clean_place("1274. 44") is None            # only year + page no.
    assert P._clean_place("") is None


def test_clean_place_truncates_at_period_terminated_place():
    # the marginal place is period-terminated and the body continues after it on the
    # same line ("Westminster. writs..."); the period ends the place, so body prose
    # that bled into the margin column is dropped.
    assert P._clean_place("Westminster. writs Mandate") == "Westminster"
    assert P._clean_place("Westminster. one of the") == "Westminster"
    assert P._clean_place("New Temple. Grant to the abbot") == "New Temple"
    # an abbreviation that legitimately carries a period is NOT cut short
    assert P._clean_place("St. Albans. Grant to") == "St Albans"


def test_clean_place_strips_leading_act_heading():
    # the calendar prints an act heading in the margin above the place; when it leaks
    # onto the front ("Grant Westminster") it is dropped so the place stays linkable.
    assert P._clean_place("Grant Westminster") == "Westminster"
    assert P._clean_place("Inspeximus Westminster") == "Westminster"
    assert P._clean_place("Presentation Shene") == "Shene"
    assert P._clean_place("New Temple") == "New Temple"   # a real place is untouched


def test_clean_place_strips_close_roll_address_prefix():
    # Close Rolls open "To the sheriff of ..."; the leaked address prefix is dropped
    # so the real place (where present) stays linkable and a bare address becomes none.
    assert P._clean_place("To Westminster") == "Westminster"
    assert P._clean_place("To Master Westminster") == "Westminster"
    assert P._clean_place("the New Temple") == "New Temple"
    assert P._clean_place("To") is None
    assert P._clean_place("Totnes") == "Totnes"           # a real 'To...' place is safe


def test_dehyphenate_across_line_break():
    lines = ["belongs to the king by here-", "ditary succession, whereby the"]
    assert P._join_body(lines) == "belongs to the king by hereditary succession, whereby the"
    # a real compound that does NOT sit at a line end is untouched
    assert P._join_body(["a safe-conduct for", "the merchant"]) \
        == "a safe-conduct for the merchant"
    # a hyphen followed by an UPPER-case word is a real break, not a split word
    assert P._join_body(["granted to John- ", "Robert his heir"]) \
        == "granted to John- Robert his heir"


def test_clean_body_line_strips_headers_and_junk():
    out = P._clean_body_line("Membrane 20 — cont. ♦ Grant to X")
    assert "Membrane" not in out and "cont" not in out and "♦" not in out
    assert "Grant to X" in out
    assert "♦" not in P._clean_body_line("♦ Pardon to Y")
    assert P._clean_body_line("14 EDWARD III Mandate to Z").strip() == "Mandate to Z"


def test_margin_date_regex():
    assert P._MARGIN_DATE_RE.search("Nov. 3").group(2) == "3"
    assert P._MARGIN_DATE_RE.search(P._fix_months("Bee. 12")).group(2) == "12"


# --- integration on a synthetic two-column page -----------------------------

def _word(x, text):
    return f'<WORD coords="{x},100,{x + 40},130">{text}</WORD>'


def _line(words):
    return "<LINE>" + "".join(_word(x, t) for x, t in words) + "</LINE>"


def _page(lines):
    # body column left edge = 430; margin ≈ 210. Many body-only lines so the
    # line-initial mode lands on the body column (as in real Calendar pages).
    return "<OBJECT>" + "".join(_line(w) for w in lines) + "</OBJECT>"


SYNTH = ("<DjVuXML><BODY>" + _page([
    [(120, "44"), (790, "CALENDAR"), (1100, "OF"), (1240, "PATENT"), (1500, "ROLLS.")],  # running head
    [(210, "1273."), (430, "1"), (600, "EDWARD"), (900, "I.")],                          # regnal/year
    [(210, "Nov."), (300, "3."), (430, "Grant"), (600, "to"), (720, "William")],         # entry 1 opens
    [(210, "Westminster."), (430, "de"), (560, "Kaynesham"), (900, "of"), (1000, "the")],
    [(430, "manor"), (560, "of"), (650, "Penbeher"), (900, "to"), (1000, "hold.")],       # body-only
    [(430, "The"), (540, "like"), (650, "to"), (760, "John"), (900, "de"), (1000, "Grey.")],
    [(430, "witnessed"), (700, "by"), (800, "the"), (900, "chancellor.")],
    [(210, "Nov."), (300, "5."), (430, "Pardon"), (650, "to"), (760, "Hugh")],            # entry 2 opens
    [(430, "de"), (540, "Strubbi"), (760, "of"), (850, "the"), (950, "trespass")],
    [(430, "committed"), (700, "at"), (800, "York."), (1000, "cont.")],
]) + "</BODY></DjVuXML>")


def _parse(tmp_path, split=False):
    p = tmp_path / "vol_djvu.xml"
    p.write_text(SYNTH, encoding="utf-8")
    return P.parse_djvu(str(p), "vol", reign="edw1", split=split)


def test_running_head_is_skipped(tmp_path):
    entries = _parse(tmp_path)
    assert all("CALENDAR" not in e["entry_text"] for e in entries)


def test_two_entries_with_recovered_place_and_date(tmp_path):
    entries = _parse(tmp_path)
    assert len(entries) == 2
    e1, e2 = entries
    assert e1["raw_location_text"] == "Westminster"          # from the MARGIN, recovered
    # Edward I acceded 17 Nov 1272, so regnal year 1 + November -> 1272
    # 3 Nov., 1 Edward I. He acceded 20 November, so his first regnal
    # year runs 20 Nov 1272 to 19 Nov 1273 and the 3rd of November in
    # it is the SECOND November, 1273. This fixture asserted 1272 and
    # was pinning the accession-month bug in place.
    assert e1["entry_date"] == "1273-11-03"
    assert "Grant" in e1["entry_text"] and "Kaynesham" in e1["entry_text"]
    assert e2["entry_date"] == "1273-11-05"   # 5 Nov., 1 Edw. I: the second November
    assert "Pardon" in e2["entry_text"]


def test_marginal_column_removed_from_body(tmp_path):
    entries = _parse(tmp_path)
    # the place/date words must NOT pollute the entry text
    assert "Westminster" not in entries[0]["entry_text"]
    assert "Nov." not in entries[0]["entry_text"]


def test_split_breaks_out_the_like(tmp_path):
    entries = _parse(tmp_path, split=True)
    # entry 1 contains a "The like" -> at least one extra act
    assert len(entries) >= 3
    assert any(e["entry_text"].startswith("The like") for e in entries)


def test_membrane_and_no_place_are_ok(tmp_path):
    # an entry whose margin has no place name must simply yield place=None, not crash
    xml = ("<DjVuXML><BODY><OBJECT>"
           + _line([(210, "Jan."), (300, "9."), (430, "Mandate"), (600, "to"), (760, "X.")])
           + _line([(430, "concerning"), (600, "the"), (720, "peace"), (900, "everywhere.")])
           + _line([(430, "and"), (540, "all"), (650, "other"), (800, "things.")])
           + "</OBJECT></BODY></DjVuXML>")
    p = tmp_path / "v2_djvu.xml"
    p.write_text(xml, encoding="utf-8")
    entries = P.parse_djvu(str(p), "v2", reign="edw1")
    assert len(entries) == 1
    assert entries[0]["raw_location_text"] is None
    assert entries[0]["primary_type"] == "mandate"


# --- IPM layout (numbered records, writ dates, no date margin) ---------------

def _ipm_pages():
    """Two pages shaped like the printed IPM calendars (real strings and real
    word positions from cu31924011387804, leaves 60 and 75-76).

    The geometry is copied, not stylised, because the parser reads it: this
    volume is set with a HANGING indent: a numbered heading and a county
    subhead at the text block's left edge (x ~ 210), the writ clause a step in
    (x ~ 300), and the clause's own continuations a step further (x ~ 380).
    The Henry VII volumes are set the other way round, which is why the parser
    decides which it is looking at from the volume's own line starts, and why
    a fixture that flattened the continuations would test nothing real."""
    def L(*words):
        return list(words)
    p1 = [
        L((841, "EDWARD"), (1000, "I."), (1651, "47")),
        L((209, "153."), (300, "RoBERT"), (450, "DE"), (520, "Bosco.")),
        L((296, "Writ"), (380, "of"), (430, "certiorari,"), (560, "on"), (620, "the"),
          (680, "complaint"), (800, "of"), (860, "Robert,")),
        L((383, "had"), (440, "demised"), (560, "to"), (620, "the"), (700, "said"),
          (780, "Robert"), (900, "for"), (960, "life,"), (1020, "21"), (1080, "April,"),
          (1160, "1"), (1200, "Edw."), (1280, "I.")),
        L((210, "Dorset."), (330, "Inq."), (420, "Monday"), (560, "the"), (620, "morrow"),
          (760, "of"), (820, "SS."), (900, "Processus.")),
        L((298, "Childefrome."), (460, "The"), (540, "manor"), (660, "was"), (720, "demised"),
          (860, "by"), (920, "Robert"), (1040, "de"), (1090, "Bosco.")),
        L((381, "Waleraund"), (500, "for"), (560, "life,"), (640, "with"), (720, "reversion"),
          (860, "to"), (920, "the"), (980, "said"), (1060, "Robert")),
        L((382, "heirs."), (470, "No"), (530, "throwing"), (660, "down"), (740, "of"),
          (800, "trees"), (890, "or"), (950, "other"), (1040, "damage")),
        L((385, "wood"), (460, "of"), (520, "the"), (580, "manor"), (700, "by"),
          (760, "the"), (820, "subescheator,"), (1000, "but"), (1060, "all")),
        L((382, "wood"), (460, "was"), (530, "done"), (620, "by"), (680, "the"),
          (740, "said"), (820, "Robert,"), (950, "and"), (1010, "the")),
        L((1250, "C."), (1300, "Edw."), (1370, "I."), (1420, "File"), (1490, "11."), (1550, "(18.)")),
    ]
    p2 = [
        L((841, "EDWARD"), (1000, "I."), (1651, "48")),
        L((211, "154."), (300, "JoHN"), (400, "DE"), (460, "MAUNDEVILLE.")),
        L((296, "Writ,"), (400, "10"), (460, "Nov."), (540, "8"), (580, "Edw."), (660, "I.")),
        L((210, "Norfolk."), (330, "Inq."), (430, "(undated.)")),
        L((296, "Great"), (400, "Massingeham."), (560, "Rents"), (660, "and"),
          (720, "services"), (840, "of"), (900, "free"), (960, "men,"), (1020, "worth"),
          (1100, "41.")),
        L((384, "held"), (450, "of"), (510, "the"), (570, "king"), (650, "in"),
          (700, "chief"), (790, "by"), (850, "service"), (960, "of")),
        L((382, "hawk"), (460, "yearly,"), (570, "and"), (640, "the"), (700, "said"),
          (790, "manor"), (900, "was"), (970, "held")),
        L((377, "in"), (420, "the"), (480, "same"), (570, "manner"), (690, "as"),
          (750, "above"), (850, "by"), (910, "the"), (970, "heirs.")),
        L((339, "Heir"), (420, "as"), (470, "above,"), (580, "aged"), (660, "30.")),
    ]
    return [(p1, 47, 60), (p2, 48, 61)]


def test_ipm_numbered_headings_start_records():
    recs = P._parse_pages_ipm(_ipm_pages(), "vipm", "edw1")
    assert len(recs) == 2
    assert recs[0]["source_ref"].startswith("vipm no.153")
    assert recs[1]["source_ref"].startswith("vipm no.154")
    assert all(r["primary_type"] == "inquisition" for r in recs)
    # no issuing place is ever claimed for an inquisition
    assert all(r["raw_location_text"] is None for r in recs)


def test_ipm_writ_date_never_fabricated():
    recs = P._parse_pages_ipm(_ipm_pages(), "vipm", "edw1")
    # record 153: date closes a long writ sentence ("…for life, 21 April, 1 Edw. I.")
    assert recs[0]["entry_date"] == "1273-04-21"
    assert "21 April, 1 Edw" in recs[0]["raw_date_text"]
    # record 154: plain "Writ, 10 Nov. 8 Edw. I." November is Edward I's
    # accession month, and an IPM writ prints its day, so the shared
    # reign_year_exact settles it against the accession ITSELF: Edward acceded
    # on 20 November, so the 8th year runs from 20 Nov 1279 and the 10th of
    # November falls in 1280. The month-only rule would say 1279, and does for
    # the 27 days in 31 of that month it cannot place.
    assert recs[1]["entry_date"] == "1280-11-10"
    assert recs[1]["date_confidence"] == "inferred"


def test_ipm_file_reference_is_the_citation():
    recs = P._parse_pages_ipm(_ipm_pages(), "vipm", "edw1")
    assert recs[0]["membrane"] and "File 11" in recs[0]["membrane"]


def test_ipm_money_sums_never_open_records():
    pages = _ipm_pages()
    # a continuation line starting with a sum ("461. 19s. 2d.") at body indent
    pages[1][0].append([(378, "461."), (460, "19s."), (540, "2d."), (620, "dower.")])
    recs = P._parse_pages_ipm(pages, "vipm", "edw1")
    assert len(recs) == 2                     # still two records, no phantom

def test_ipm_wild_number_is_a_misread_not_a_record():
    pages = _ipm_pages()
    # a garbled far-left "9299." heading candidate far outside the sequence
    pages[1][0].insert(4, [(211, "9299."), (300, "Xyz"), (400, "garble.")])
    recs = P._parse_pages_ipm(pages, "vipm", "edw1")
    assert [int(r["source_ref"].split("no.")[1].split()[0]) for r in recs] == [153, 154]


# --- Papal Registers: Roman-calendar margins ---------------------------------

def test_roman_day_arithmetic():
    assert P.roman_day("kal", 16, 5, 1221) == (4, 16)   # 16 Kal. May = 16 April
    assert P.roman_day("id", 2, 10, 1252) == (10, 14)   # Ides Oct = 15th
    assert P.roman_day("non", 3, 10, 1252) == (10, 5)   # Nones Oct = 7th
    assert P.roman_day("kal", 2, 3, 1224) == (2, 29)    # leap February
    assert P.roman_day("kal", 2, 3, 1221) == (2, 28)
    assert P.roman_day("kal", 1, 6, 1250) == (6, 1)     # bare "Kal. June"
    assert P.roman_day("kal", 45, 6, 1250) is None      # impossible count


def _papal_pages():
    def L(*w): return list(w)
    p = [
        L((300, "REGESTA,"), (500, "VOL."), (620, "XL.")),
        L((205, "1221.")),
        L((205, "16"), (240, "Kal."), (270, "May."), (430, "Indult"), (520, "to"),
          (600, "the"), (660, "archbishop"), (800, "of"), (860, "Dublin"),
          (960, "to"), (1020, "dispense"), (1140, "with"), (1220, "clerks.")),
        L((207, "Lateran.")),
        L((205, "Ibid."), (430, "Mandate"), (560, "to"), (620, "the"),
          (680, "bishop"), (780, "of"), (830, "Winchester"), (980, "touching"),
          (1100, "the"), (1160, "peace"), (1240, "everywhere.")),
        L((207, "Lateran.")),
    ]
    return [(p, 80, 100)]


def test_papal_roman_margin_dates_and_ibid():
    recs = P._parse_pages(_papal_pages(), "vpap", "edw3", split=False)
    assert len(recs) == 2
    # 16 Kal. May 1221 = 16 April 1221; year from the page's own "1221." head
    assert recs[0]["entry_date"] == "1221-04-16"
    assert "Kal" in recs[0]["raw_date_text"]
    assert recs[0]["raw_location_text"] == "Lateran"
    # "Ibid." inherits the previous Roman date — the editors' explicit ditto
    assert recs[1]["entry_date"] == "1221-04-16"


def test_papal_year_requires_same_page_evidence():
    pages = _papal_pages()
    # second page WITHOUT a year head: its entry must stay undated
    q = [
        [(300, "REGESTA,"), (500, "VOL."), (620, "XL.")],
        [(205, "6"), (240, "Kal."), (270, "June."), (430, "Faculty"), (520, "to"),
         (600, "the"), (660, "bishop"), (760, "of"), (820, "London"),
         (920, "concerning"), (1060, "benefices"), (1200, "everywhere.")],
    ]
    pages.append(([list(map(tuple, ln)) for ln in q], 81, 101))
    recs = P._parse_pages(pages, "vpap", "edw3", split=False)
    assert recs[-1]["entry_date"] is None
    assert recs[-1]["date_confidence"] == "uncertain"


def test_title_page_year_walk_does_not_poison_the_body():
    # a contents page walking 1198..1304 in successive lines, then body pages
    # headed 1221 — the body's repeated head must win (confirmed jump back)
    def L(*w): return list(w)
    contents = [L((205, "1198."))] + [L((205, f"{y}.")) for y in (1216, 1250, 1304)]
    body1 = [L((205, "1221.")),
             L((205, "16"), (240, "Kal."), (270, "May."), (430, "Indult"),
               (520, "to"), (600, "the"), (660, "abbot"), (760, "of"),
               (860, "Melros"), (960, "for"), (1040, "a"), (1100, "portable"),
               (1200, "altar."))]
    body2 = [L((205, "1221.")),
             L((205, "3"), (240, "Non."), (270, "Oct."), (430, "Mandate"),
               (560, "to"), (620, "the"), (700, "prior"), (790, "of"),
               (860, "Carlisle"), (980, "touching"), (1100, "his"),
               (1160, "church"), (1250, "there."))]
    recs = P._parse_pages([(contents, 1, 1), (body1, 2, 2), (body2, 3, 3)],
                          "vpap", "edw3", split=False)
    dated = [r["entry_date"] for r in recs if r["entry_date"]]
    # the second 1221 head confirms the jump back; its entry is dated 1221
    assert "1221-10-05" in dated


class TestPageThresholds:
    """Scans drift sideways page to page; one pooled split amputated the
    first word of continuation lines on left-shifted pages (the Geoffrey de
    [Corton] case: read at 95% confidence, classed as margin, dropped)."""

    def _page(self, shift, n_lines=30):
        # margin column at ~250(+shift), body at ~500(+shift); every 6th line
        # starts with a margin date token, the rest start at the body edge
        pages = []
        for i in range(n_lines):
            if i % 6 == 0:
                pages.append([(250 + shift, "Oct."), (330 + shift, "22."),
                              (560 + shift, "To"), (700 + shift, "the")])
            else:
                pages.append([(500 + shift, "Corton,"), (640 + shift, "to"),
                              (760 + shift, "be")])
        return pages

    def test_drifted_pages_get_their_own_split(self):
        from etl.aalt.parse_djvu import _page_thresholds
        drifts = [0, 0, -140, 0, 150, 0]
        thrs = _page_thresholds([self._page(d) for d in drifts])
        for d, t in zip(drifts, thrs):
            assert 330 + d < t <= 500 + d, (d, t)   # day numeral margin-side,
                                                    # body first word body-side

    def test_sparse_pages_fall_back_to_the_volume_prior(self):
        from etl.aalt.parse_djvu import _page_thresholds
        pages = [self._page(0), [[(400, "PLATE")]], self._page(0)]
        thrs = _page_thresholds(pages)
        assert thrs[1] >= 150 and abs(thrs[1] - thrs[0]) <= 250


class TestDayRepair:
    def test_attested_eight_for_three_confusion_repairs(self):
        from etl.aalt.parse_djvu import _repair_day
        assert _repair_day("80") == 30 and _repair_day("81") == 31

    def test_everything_else_is_left_misread_not_invented(self):
        from etl.aalt.parse_djvu import _repair_day
        assert _repair_day("88") == 88      # 38 is no day either: keep honest
        assert _repair_day("47") == 47      # unattested confusion: no guess
        assert _repair_day("21") == 21      # valid days untouched
