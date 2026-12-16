"""The Calendar of Inquisitions Miscellaneous (Chancery), which states its
date inline in the entry's own opening sentence - day, English month, regnal
year, named king - rather than in a margin, a witness clause or a bare
regnal-year heading.

The routing tests are the point of this file, the same way they are the
point of `etl/tests/test_parse_escheat.py` and `etl/tests/test_parse_papal.py`:
`etl.aalt.parse_latin` was written, tested and called by nothing but its own
test, and six Latin volumes holding 17,000 writs were read by the wrong
parser for weeks because of it. So what is asserted here is not only that
this parser works but that `etl.aalt.reader` REACHES it, and that it reaches
nothing else.
"""
import glob
import os

import pytest

from etl.aalt import parse_inq_misc as pim
from etl.aalt import reader

TEXTS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "data", "aalt", "texts")
SCANS = os.path.join(TEXTS, "inquisitions_miscellaneous")

# The book's own banner, printed once on the title page and again immediately
# above entry 1 - see the module docstring, "The entry number is the anchor".
BANNER = "INQUISITIONS  MISCELLANEOUS \n(CHANCERY). \n\n\n"
TITLE = ("CALENDAR \nOF \nINQUISITIONS  MISCELLANEOUS \n(CHANCERY) \n"
        "PRESERVED  IN  THE \nPUBLIC  RECORD  OFFICE. \nVOL.  I. \n\n" + BANNER)

# Entry 1 and entry 2 of the real volume I, verbatim (whitespace as the OCR
# prints it) - grounding the fixture in the actual page rather than an
# invented shape, the same discipline `etl/tests/test_parse_papal.py` follows
# with its own `_PAGE`.
_ENTRY_1 = (
    "1.  Writ  to  the  sheriff  of  Norfolk.  Westminster.  12  January  3 Henry  III. \n"
    "[1219.] \n\n"
    "Extent.  Thursday  after  the  Purification  : —  The  manor  of  Couteshale \n"
    "is  of  ancient  demesne  and  is  worth  12s.  a year.  C.  Inq.  Misc.  File  1 . (1.) \n\n")
_ENTRY_2 = (
    "2.  Writ  to  the  sheriff  of  Oxford.  Witness  H.  de  Burgo.  Westminster. \n\n"
    "16  May.  7 Henry  III.  [1223.] \n\n"
    "Inquisition  : —  Walter  de  Haleton  held  a hide  of  land  in  Halton  as  the  dower \n"
    "of  Alice  his  wife.  C.  Inq.  Misc.  File  1.  (2.) \n\n")
# entry 773 of the real volume I (renumbered 3 here, so the fixture's own
# heading sequence stays ascending without 770 filler entries in between):
# the "de Rebellibus" sub-series, which opens with no "Writ to ..." address
# at all and glosses its feast day in an editorial bracket rather than
# stating a plain day - see the module docstring's second worked example.
_ENTRY_REBELLIBUS = (
    "3-  Lincoln  City. \n\n"
    "Inquisition  concerning  the  lands  and  tenements  of  those  who  openly  opposed \n"
    "the  king  in  the  late  war.  Lincoln.  Tuesday,  the  octave  of  Michaelmas \n"
    "[6  October],  49  Henry  III. \n\n"
    "Walter  de  Grey  had  land  worth  half  a mark  a year.  C.  Inq.  Misc.  File  12.  (12.) \n\n")
# entry 205 of the real volume I, verbatim: the one confirmed case of a
# misread king word ("Edward" for "Henry") that only the bracketed year
# catches - see the module docstring, "A second witness the OCR can defeat".
_ENTRY_MISREAD_KING = (
    "205.  Writ  to  Gilbert  Talebot,  Roger  de  Chaundos,  Richard  de \n"
    "Bagingedon,  and  Walter  de  Ellesford,  to  view  the  condition  in  which  Hereford \n"
    "castle  has  been  surrendered  by  William  de  Sancto  Omero  and  received  by  John \n"
    "le  Bretun.  Witnesses  Eleanor  the  queen  and  R.  earl  of  Cornwall,  the  king’s \n"
    "brother.  Westminster.  2 May  38  Edward  III.  [1254.] \n\n"
    "View.  (Imbert  de  Munferand  substituted  for  Walter  de  Ellesford.)  John \n"
    "Brito  received  the  castle  on  the  Monday  before  the  Ascension.  C.  Inq.  Misc.  File  1.  (205.) \n\n")
_CORRIGENDA = ("CORRIGENDA.\n\nP. 289, No.\n\n1007.  The date of the inquisition is 3 Edward II.\n\n"
              "1048,  for  TUleum  read  Tillemu.\n\n")
_GENERAL_INDEX = "GENERAL  INDEX \nAubrey, John, 12.\n" * 3

# A page for the tests that measure a row or a small handful, not a whole
# volume: the title, the corrigenda (which must NOT be read as entries), the
# banner, entry 1, entry 2 and the de Rebellibus entry.
ONE_PAGE = TITLE.replace(BANNER, "", 1) + _CORRIGENDA + BANNER + _ENTRY_1 + _ENTRY_2 + _ENTRY_REBELLIBUS

# A volume past both of `is_inq_misc`'s floors (1 banner, 100 headings):
# entry 1, entry 2, then 150 mechanically generated entries ascending from
# entry 3, then the general index.
def _gen(n, regnal, year):
    return (f"{n}.  Writ  to  the  sheriff  of  Kent.  Rochester.  1  March  {regnal} "
            f"Henry  III.  [{year}.] \n\nInquisition  : —  A holding worth 5s. a year. "
            f"C.  Inq.  Misc.  File  2.  ({n}.) \n\n")

_MANY = "".join(_gen(n, 8 + n // 20, 1224 + n // 20) for n in range(3, 153))
VOLUME = TITLE + _ENTRY_1 + _ENTRY_2 + _MANY + _GENERAL_INDEX


class TestCalendarSpan:
    def test_the_body_starts_at_the_last_banner_not_the_title_page(self):
        start, _end = pim.calendar_span(ONE_PAGE)
        assert start == ONE_PAGE.rindex(BANNER.strip())

    def test_the_body_stops_at_the_general_index(self):
        _start, end = pim.calendar_span(ONE_PAGE + _GENERAL_INDEX)
        assert end == (ONE_PAGE + _GENERAL_INDEX).index("GENERAL  INDEX")

    def test_no_banner_reads_the_whole_text(self):
        text = "no banner anywhere in this text"
        assert pim.calendar_span(text) == (0, len(text))


class TestHeadings:
    def test_the_corrigendas_dangling_number_is_excluded_by_the_span(self):
        # "1007." starts its own line in the corrigenda, well before the
        # banner - calendar_span must already have excluded it
        start, end = pim.calendar_span(ONE_PAGE)
        nums = [n for _p, _lp, n in pim.headings(ONE_PAGE, start, end)]
        assert 1007 not in nums
        assert nums == [1, 2, 3]

    def test_a_hyphenated_separator_is_still_read(self):
        # the OCR reads a heading's period as a hyphen often enough to
        # matter ("3-  Lincoln  City." for "3.  Lincoln  City.")
        assert "3-  Lincoln  City." in ONE_PAGE
        start, end = pim.calendar_span(ONE_PAGE)
        nums = [n for _p, _lp, n in pim.headings(ONE_PAGE, start, end)]
        assert 3 in nums

    def test_a_wild_jump_breaks_the_ascending_sequence(self):
        text = "1. Writ to the sheriff of Kent.\n\n2. Writ to the sheriff of York.\n\n9999. rent of 5s.\n\n3. Writ to the sheriff of Essex.\n\n"
        nums = [n for _p, _lp, n in pim.headings(text, 0, len(text))]
        assert 9999 not in nums
        assert nums == [1, 2, 3]


class TestReadDate:
    def test_the_plain_dateline_is_read_day_before_month(self):
        unit = pim._read_date("1. Writ to the sheriff of Norfolk. Westminster. "
                              "12 January 3 Henry III. [1219.]")
        assert unit["day"] == 12 and unit["month"] == 1 and unit["regnal"] == 3
        assert unit["king"] == "Henry" and unit["roman"] == "III"
        assert unit["ad_year"] == 1219

    def test_the_de_rebellibus_bracketed_feast_day_is_read_too(self):
        unit = pim._read_date("Lincoln. Tuesday, the octave of Michaelmas "
                              "[6 October], 49 Henry III.")
        assert unit["day"] == 6 and unit["month"] == 10 and unit["regnal"] == 49
        assert unit["king"] == "Henry" and unit["roman"] == "III"

    def test_a_bracketed_regnal_number_is_read(self):
        unit = pim._read_date("Windsor. [33] Henry III. [1249].")
        assert unit["day"] is None and unit["regnal"] == 33
        assert unit["king"] == "Henry" and unit["roman"] == "III"

    def test_no_day_falls_back_to_regnal_only(self):
        unit = pim._read_date("Inquisition made before R. de Dakre. "
                              "At the last vacancy the king gave 44 Henry III.")
        assert unit["day"] is None and unit["month"] is None
        assert unit["regnal"] == 44 and unit["king"] == "Henry"

    def test_nothing_at_all_is_an_empty_unit(self):
        assert pim._read_date("no date shaped text anywhere in this clause") == {}

    def test_the_last_match_in_the_window_wins(self):
        # a recital naming an earlier king by NUMBER (not by word, "the first
        # year of King Richard") would be the trap; here two genuine
        # candidates stand in the window and the operative one is the second
        window = ("Writ reciting a debt of 5 Henry III. Westminster. "
                  "12 January 3 Henry III. [1219.]")
        unit = pim._read_date(window)
        assert (unit["regnal"], unit["day"]) == (3, 12)


class TestKingMisreadCaughtByTheBracket:
    """The one confirmed OCR failure this module exists to catch: a king's
    name misread as a different one, where the arithmetic it produces is
    internally consistent and only the editors' own bracketed year
    contradicts it. See the module docstring, "A second witness the OCR can
    defeat"."""

    def _row(self):
        start, end = pim.calendar_span(_ENTRY_MISREAD_KING)
        heads = pim.headings(_ENTRY_MISREAD_KING, start, end)
        assert len(heads) == 1
        return pim.parse_text(_ENTRY_MISREAD_KING, identifier="t")[0]

    def test_edward_iii_and_1254_are_110_years_apart(self):
        from etl.aalt import reigns
        assert reigns.reign_year_exact("edw3", 38, 5, 2) == 1364

    def test_the_row_is_withdrawn_not_dated_either_way(self):
        row = self._row()
        assert row["entry_date"] is None
        assert row["year"] is None
        assert row["reign"] is None
        assert row["regnal_year"] is None
        assert row["date_confidence"] == "uncertain"
        # the printed words stay, so a reader can go look at the page
        assert row["raw_date_text"] == "2 May 38 Edward III"

    def test_a_turnover_year_apart_is_not_a_disagreement(self):
        # a regnal-only reading (no day) legitimately straddles two calendar
        # years; that is not the same failure and must not be withdrawn
        unit = {"day": None, "month": None, "regnal": 10, "king": "Edward",
                "roman": "I", "raw": "10 Edward I", "ad_year": 1282}
        row = pim._build_row(unit, "t", 1, "1. x", "other", "")
        assert row["year"] == 1281
        assert row["reign"] == "edw1"


class TestCounties:
    def test_the_english_abbreviations_resolve_at_exact_confidence(self):
        from etl import counties
        for token in ("York", "Salop", "Hants", "Wilts", "Northampton"):
            name, confidence = counties.resolve(token)
            assert name and confidence == "exact"

    def test_a_row_may_name_several_counties_and_keeps_them_in_order(self):
        span = "held land [co. York] and rents [co. Kent] and [co. York] again"
        assert pim._counties_in(span) == "Yorkshire, Kent"

    def test_no_bracket_is_no_location(self):
        assert pim._counties_in("no county bracket in this text at all") is None

    def test_the_join_is_capped_by_whole_counties(self):
        span = " ".join(f"[co. {c}]" for c in
                        ("York", "Northampton", "Gloucester", "Leicester",
                         "Huntingdon", "Nottingham", "Cambridge", "Somerset"))
        got = pim._counties_in(span)
        assert got is not None and len(got) <= pim._MAX_LOCATION


class TestPrintedRange:
    def test_neither_known_volume_states_a_span(self):
        # verified fact about the book, not a gap in this function - see the
        # module docstring, "No printed span to gate against"
        assert pim.printed_range(VOLUME) == (None, None)
        assert pim.printed_range(ONE_PAGE) == (None, None)

    def test_an_ad_statement_would_still_be_read_if_one_existed(self):
        text = "A.D. 1219-1307.\n\n" + BANNER + _ENTRY_1
        assert pim.printed_range(text) == (1219, 1307)


class TestParsingRows:
    def _rows(self):
        return pim.parse_text(ONE_PAGE, identifier="test-vol")

    def test_the_page_yields_its_three_entries(self):
        rows = self._rows()
        assert len(rows) == 3
        assert [r["source_ref"] for r in rows] == [
            "test-vol no.1", "test-vol no.2", "test-vol no.3"]

    def test_the_writ_entry_is_dated_exactly_as_the_book_states(self):
        row = self._rows()[0]
        assert row["entry_date"] == "1219-01-12"
        assert row["year"] == 1219 and row["month"] == 1
        assert row["date_confidence"] == "inferred"
        assert row["reign"] == "hen3" and row["regnal_year"] == 3

    def test_the_second_entry_reads_its_own_short_paragraph_dateline(self):
        # "16 May. 7 Henry III." sits in its OWN blank-line-separated
        # paragraph, between the address and "Inquisition:-" - see the
        # module docstring, "The recital is not the date"
        row = self._rows()[1]
        assert row["entry_date"] == "1223-05-16"

    def test_the_de_rebellibus_entry_reads_its_bracketed_feast_day(self):
        row = self._rows()[2]
        assert row["entry_date"] == "1265-10-06"
        assert row["reign"] == "hen3" and row["regnal_year"] == 49

    def test_never_exact_a_regnal_year_is_inferred(self):
        for row in self._rows():
            assert row["date_confidence"] in ("inferred", "uncertain")

    def test_the_heading_number_is_normalised_for_the_shared_classifier(self):
        # this entry scans as "3-", not "3."; etl.itemtypes' numbered-heading
        # rule wants a literal "N. " lead
        row = self._rows()[2]
        assert row["entry_text"].startswith("3. ")
        assert row["primary_type"] == "inquisition"

    def test_the_columns_verify_py_measures_are_within_its_limits(self):
        for row in self._rows():
            assert row["source"] == "ia"
            assert row["source_url"].startswith("https://archive.org/")
            for key, cap in (("raw_location_text", 80), ("raw_date_text", 120)):
                if row[key]:
                    assert len(row[key]) < cap and "\n" not in row[key]
            assert row["entry_text"].strip()
            assert row["has_warranty"] is False
            assert row["act_index"] is None
            assert row["membrane"] is None


class TestRouting:
    """That etl.aalt.reader REACHES this parser, and reaches nothing else
    with it. See the module docstring on etl.aalt.parse_latin's own history."""

    def test_the_reader_calls_this_edition_inq_misc(self):
        assert reader.edition(VOLUME) == reader.INQ_MISC

    def test_the_reader_reads_the_volume_with_this_parser(self):
        rows, ed, span = reader.read(VOLUME, "test-vol")
        assert ed == reader.INQ_MISC
        assert span == (None, None)
        assert rows == pim.parse_text(VOLUME, identifier="test-vol")

    def test_the_readers_printed_range_asks_this_module(self):
        assert reader.printed_range(VOLUME) == pim.printed_range(VOLUME)

    def test_a_hundred_headings_alone_are_not_enough(self):
        # the Inquisitions POST MORTEM series numbers its entries the
        # identical way; only the banner tells the two books apart
        headings_only = "".join(f"{n}. John son of Roger held a manor.\n\n"
                                for n in range(1, 150))
        assert not pim.is_inq_misc(headings_only)

    def test_the_banner_alone_is_not_enough(self):
        assert not pim.is_inq_misc(BANNER * 3)

    def test_an_english_calendar_is_not_inq_misc(self):
        page = ("Oct. 30. Westminster. Pardon to John de Grey.\n"
                "Nov. 2. Westminster. Grant to the abbot of Reading.\n") * 60
        assert reader.edition(page) != reader.INQ_MISC
        assert not pim.is_inq_misc(page)

    def test_a_latin_roll_is_not_inq_misc(self):
        writ = ("Rex salutem. Teste apud Westmonasterium, xxx die Octobris,"
                " anno regni nostri ij.\n") * 80
        assert reader.edition(writ) != reader.INQ_MISC

    def test_the_escheat_calendarium_is_not_inq_misc(self):
        text = ("CALENDARIUM INQUISITIONUM POST MORTEM\n"
                "TEMPORIBUS REGUM RIC. II. & HEN. IV.\n"
                "Escaet' de anno primo Ricardi Secundi.\n"
                "1. JOH'ES AUBREY.\nTatynton maner' - Somerset'.\n") * 40
        assert reader.edition(text) != reader.INQ_MISC

    def test_the_papal_registers_is_not_inq_misc(self):
        page = ("REGESTA, VOL. IV.\n1198.\n\n6 Kal. May.\n\nSt. Peter's, Rome.\n\n"
                "(f. 26 d.)\n\nConfirmation of an exchange made between Walter"
                " and the king.\n\n") * 110
        assert reader.edition(page) != reader.INQ_MISC

    def test_a_cross_reference_in_the_ipm_preface_does_not_trip_it(self):
        # the Inquisitions POST MORTEM prefaces mention "Inquisitions
        # Miscellaneous" once each, in a sentence that runs on to something
        # else and never continues "(CHANCERY)" - see the module docstring
        text = ("Inquisitions  Inquisitions  Miscellaneous \n\n"
                "Post  Mortem.  Ad  Quod  Damnum.\n\n"
                + "".join(f"{n}. John son of Roger held a manor.\n\n"
                         for n in range(1, 150)))
        assert not pim.is_inq_misc(text)


@pytest.mark.skipif(not glob.glob(os.path.join(SCANS, "*.txt")),
                    reason="the Inquisitions Miscellaneous scans are not downloaded")
class TestTheRealScans:
    """Against the two downloaded scans, when they are on disk."""

    def _paths(self):
        return sorted(glob.glob(os.path.join(SCANS, "*.txt")))

    def test_both_scans_route_here(self):
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                assert reader.edition(f.read()) == reader.INQ_MISC, path

    def test_no_row_anywhere_carries_a_fabricated_confidence(self):
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, _span = reader.read(f.read(), os.path.basename(path)[:-4])
            assert ed == reader.INQ_MISC
            assert all(r["date_confidence"] in ("inferred", "uncertain")
                      for r in rows), path
            assert all(r["date_confidence"] == "uncertain" or r["year"]
                      for r in rows), path

    def test_every_dated_row_is_a_day_the_calendar_actually_has(self):
        from etl import jdate
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, _span = reader.read(f.read(), os.path.basename(path)[:-4])
            for r in rows:
                if r["entry_date"]:
                    y, m, d = jdate.parse_iso(r["entry_date"])
                    assert jdate.is_valid(y, m, d), (path, r["entry_date"])

    def test_a_real_volume_dates_most_of_what_it_recognises(self):
        # the finding this module exists to fix: the old routing read these
        # two volumes for a MONTH-then-day margin pattern that is not on the
        # page, and held 210 and 278 wildly-mis-dated entries between them
        with open(os.path.join(SCANS, "calendarofinquis01lond.txt"),
                  encoding="utf-8", errors="replace") as f:
            rows, ed, _span = reader.read(f.read(), "calendarofinquis01lond")
        assert ed == reader.INQ_MISC
        assert len(rows) > 2000
        dated = [r for r in rows if r["entry_date"]]
        assert len(dated) > 1500
        assert len({r["year"] for r in dated}) > 60
        # every year sits inside this volume's real historical span - a
        # regression net for a reign misread that Would land 50-plus years
        # outside anything Henry III/Edward I could have printed
        assert all(1216 <= r["year"] <= 1310 for r in rows if r["year"])
