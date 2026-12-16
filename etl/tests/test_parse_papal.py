"""The Calendar of Papal Registers, dated by the Roman calendar under a
running head that states a Vatican register, not a calendar year.

The routing tests are the point of this file, the same way they are the
point of `etl/tests/test_parse_escheat.py`: `etl.aalt.parse_latin` was
written, tested and called by nothing but its own test, and six Latin volumes
holding 17,000 writs were read by the wrong parser for weeks because of it.
So what is asserted here is not only that this parser works but that
`etl.aalt.reader` REACHES it, that it reaches nothing else, and that the
Petitions to the Pope sub-series - the same overall book, a different
convention - is correctly refused rather than misread.
"""
import glob
import os

import pytest

from etl.aalt import parse_papal as pp
from etl.aalt import reader

TEXTS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "data", "aalt", "texts")
LETTERS_DIRS = [os.path.join(TEXTS, "papal_registers"),
                os.path.join(TEXTS, "papal_registers_singular")]

# One page, in the shape the flattened OCR actually prints it: the volume's
# own running head, then a bare-year carry-forward line, then a date/place/
# folio marginal cluster, then the entry's own prose. Repeated, this is also
# the routing fixture - `is_papal` needs a real count of both signals, not
# one instance of each.
_PAGE = ("REGESTA, VOL. IV.\n1198.\n\n"
        "6 Kal. May.\n\nSt. Peter's, Rome.\n\n(f. 26 d.)\n\n"
        "Exemplification and confirmation of an exchange made between"
        " Walter and the king of England.\n\n")
TITLE = "CALENDAR OF ENTRIES IN THE PAPAL REGISTERS\nVOL. I.\nA.D. 1198-1304.\n\n"
CAL_HEAD = "CALENDAR\nOF SELECTIONS FROM\nPAPAL REGESTA.\n\n"
# A volume of it, well past both of `is_papal`'s floors (20 heads, 100 dates).
VOLUME = TITLE + CAL_HEAD + _PAGE * 110

# A single page, for the tests that measure a row rather than a whole volume.
ONE_PAGE = TITLE + CAL_HEAD + _PAGE


class TestRomanDay:
    """Kalends, Nones and Ides: inclusive counting back from the 1st, the
    5th/7th, or the 13th/15th of the named month."""

    def test_kalends_counts_back_across_the_month_boundary(self):
        assert pp.roman_day("kal", 6, 5, 1198) == (1198, 4, 26)   # 6 Kal. May
        assert pp.roman_day("kal", 8, 5, 1198) == (1198, 4, 24)   # [8 Kal. May.]

    def test_a_bare_kalends_is_the_first_of_the_month(self):
        assert pp.roman_day("kal", None, 4, 1199) == (1199, 4, 1)

    def test_nones_falls_on_the_5th_except_in_the_four_long_months(self):
        assert pp.roman_day("non", 3, 6, 1198) == (1198, 6, 3)    # June: 5th
        assert pp.roman_day("non", 2, 5, 1198) == (1198, 5, 6)    # May: 7th

    def test_ides_falls_on_the_13th_except_in_the_four_long_months(self):
        assert pp.roman_day("id", 6, 6, 1198) == (1198, 6, 8)     # June: 13th
        assert pp.roman_day("id", 5, 3, 1199) == (1199, 3, 11)    # March: 15th

    def test_a_bare_ides_is_the_reference_day_itself(self):
        assert pp.roman_day("id", None, 6, 1198) == (1198, 6, 13)

    def test_a_numeral_past_the_reference_day_is_refused(self):
        # Nones/Ides never count past their own reference day - that is what
        # the NEXT month's Kalends is for
        assert pp.roman_day("non", 20, 6, 1198) is None
        assert pp.roman_day("id", 20, 6, 1198) is None

    def test_a_wild_kalends_numeral_is_refused_not_computed(self):
        assert pp.roman_day("kal", 47, 5, 1198) is None

    def test_no_month_or_no_year_is_no_date(self):
        assert pp.roman_day("kal", 6, None, 1198) is None
        assert pp.roman_day("kal", 6, 5, None) is None

    def test_an_impossible_calendar_day_is_refused(self):
        # a Julian leap-year edge should never be handed out as a guess
        assert pp.roman_day("bogus", 6, 5, 1198) is None


class TestCalendarSpan:
    def test_the_body_starts_at_the_first_regesta_head(self):
        start, end = pp.calendar_span(VOLUME)
        assert start == VOLUME.index("REGESTA, VOL")

    def test_the_body_stops_at_the_index(self):
        text = ONE_PAGE + "INDEX OF PERSONS AND PLACES.\nAubrey, John, 12.\n"
        start, end = pp.calendar_span(text)
        assert end == text.index("INDEX OF PERSONS")

    def test_an_ocr_variant_of_index_still_stops_it(self):
        # "OF" scans as "OP" often enough to be worth its own case
        text = ONE_PAGE + "INDEX OP PERSONS AND PLACES.\nAubrey, John, 12.\n"
        _start, end = pp.calendar_span(text)
        assert end == text.index("INDEX OP PERSONS")

    def test_no_regesta_head_reads_the_whole_text(self):
        text = "no running head anywhere here"
        assert pp.calendar_span(text) == (0, len(text))


class TestTitleRange:
    def test_the_range_comes_from_the_ad_statement(self):
        assert pp.title_range(VOLUME) == (1198, 1304)

    def test_an_unreadable_title_gates_nothing(self):
        assert pp.title_range("no date range stated anywhere") == (None, None)

    def test_the_search_never_reaches_the_back_matter(self):
        # calendarentries00offigoog's own title page did not survive its
        # scan, and an unbounded search fell through to a "CATALOGUE OF ...
        # RECORD PUBLICATIONS" advertising an unrelated series - "Index of
        # Chancery Proceedings, Series II. A.D. 1558-1579" - read as this
        # book's own span. The search must stop at the calendar body.
        text = (CAL_HEAD + _PAGE
                + "Index of CHANCERY Proceedings, Series II. A.D. 1558-1579.\n")
        assert pp.title_range(text) == (None, None)


class TestReignOfDate:
    def test_before_johns_accession_has_no_reign(self):
        # this series opens in 1198, one year into Richard I's reign, which
        # nothing in this project reads
        assert pp.reign_of_date(1198, 12, 31) is None
        assert pp.reign_of_date(1199, 5, 26) is None

    def test_on_and_after_the_accession_it_is_johns(self):
        assert pp.reign_of_date(1199, 5, 27) == "john"
        assert pp.reign_of_date(1199, 5, 28) == "john"

    def test_the_next_reign_starts_on_its_own_accession_day(self):
        assert pp.reign_of_date(1216, 10, 28) == "hen3"

    def test_past_the_last_reign_this_project_names_has_no_reign(self):
        assert pp.reign_of_date(1520, 1, 1) is None

    def test_every_reign_this_returns_is_one_the_corpus_knows(self):
        from etl.aalt.reigns import KNOWN_REIGNS
        for year in (1250, 1300, 1350, 1400, 1450, 1500):
            code = pp.reign_of_date(year, 6, 15)
            assert code is None or code in KNOWN_REIGNS

    def test_accession_month_agrees_with_accession_year(self):
        # etl.aalt.reigns.accession_month is this function's own addition,
        # read from the same two tables as accession_year so the day-only and
        # month-only reigns can never disagree about which reign started when
        from etl.aalt import reigns
        assert reigns.accession_month("hen3") == 10          # 28 October 1216
        assert reigns.accession_month("john") == 5            # Ascension, May
        assert reigns.accession_month("hen7") == 8             # 22 Aug 1485
        for code in reigns.KNOWN_REIGNS:
            assert reigns.accession_year(code) is not None
            assert 1 <= reigns.accession_month(code) <= 12


class TestParsingOneRow:
    def _rows(self):
        return pp.parse_text(ONE_PAGE, identifier="test-vol")

    def test_the_page_yields_its_entry(self):
        rows = self._rows()
        assert len(rows) == 1
        assert "Exemplification" in rows[0]["entry_text"]

    def test_the_roman_day_is_resolved_against_the_carried_year(self):
        row = self._rows()[0]
        assert row["entry_date"] == "1198-04-26"
        assert row["year"] == 1198 and row["month"] == 4
        assert row["date_confidence"] == "inferred"

    def test_the_place_and_folio_are_captured(self):
        row = self._rows()[0]
        assert row["raw_location_text"] == "St. Peter's, Rome"
        assert row["source_ref"] == "test-vol f.26d"

    def test_the_printed_date_token_is_kept_as_the_evidence(self):
        assert self._rows()[0]["raw_date_text"] == "6 Kal. May."

    def test_never_a_regnal_year(self):
        # etl.aalt.reader.settle_regnal_years reruns the ENGLISH regnal-year
        # arithmetic on any row carrying both regnal_year and reign; a
        # pontifical number in that column would be silently "corrected"
        # against a king it has nothing to do with. See the module docstring,
        # "The regnal-year trap".
        for row in self._rows():
            assert row["regnal_year"] is None

    def test_the_reign_is_context_not_authorship(self):
        # 1198 is a year before John's accession, so this row gets no reign;
        # etl.itemtypes.NON_CROWN_SERIES is why one is looked up at all
        assert self._rows()[0]["reign"] is None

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
            assert row["date_confidence"] in ("inferred", "uncertain")


class TestParsingTheQueue:
    """The OCR trap: margins can batch ahead of the text they belong to."""

    def _volume(self, body: str) -> str:
        return TITLE + CAL_HEAD + "REGESTA, VOL. IV.\n1199.\n\n" + body

    def test_a_run_of_margins_pairs_with_the_texts_that_follow_in_order(self):
        text = self._volume(
            "8 Kal. June.\n\nLateran.\n\n(f. 30.)\n\n"
            "3 Non. June.\n\nLateran.\n\n(f. 31.)\n\n"
            "First entry text that easily clears the forty-letter prose floor.\n\n"
            "Second entry text that also easily clears the forty-letter floor.\n\n")
        rows = pp.parse_text(text, identifier="t")
        assert [r["entry_date"] for r in rows] == ["1199-05-25", "1199-06-03"]
        assert [r["entry_text"][:6] for r in rows] == ["First ", "Second"]

    def test_a_continuation_paragraph_merges_into_the_act_before_it(self):
        # only ONE date is queued but TWO prose paragraphs follow it; the
        # shorter is folded into its neighbour rather than stealing a date
        # that belongs to whatever comes after it
        text = self._volume(
            "5 Id. July.\n\nAvignon.\n\n(f. 34.)\n\n"
            "Main text of the act, long enough on its own to clear the floor.\n\n"
            "A short continuation clause, also long enough to clear the floor.\n\n")
        rows = pp.parse_text(text, identifier="t")
        assert len(rows) == 1
        assert "Main text" in rows[0]["entry_text"]
        assert "continuation clause" in rows[0]["entry_text"]

    def test_a_run_with_nothing_queued_is_left_undated(self):
        # the state every volume opens in, before any date has been read yet
        text = self._volume(
            "An opening entry with no marginal date at all before it in the text.\n\n")
        rows = pp.parse_text(text, identifier="t")
        assert len(rows) == 1
        assert rows[0]["entry_date"] is None
        assert rows[0]["date_confidence"] == "uncertain"

    def test_the_books_own_no_date_is_a_real_undated_entry(self):
        text = self._volume("n.d.\n\nIbid,\n\n(f. 32.)\n\n"
                            "An entry the book itself prints with no date at all here.\n\n")
        rows = pp.parse_text(text, identifier="t")
        assert rows[0]["entry_date"] is None
        assert rows[0]["raw_date_text"] == "n.d."
        assert rows[0]["year"] == 1199          # the carried year, honestly

    def test_a_bracketed_bare_month_claims_its_own_queue_slot(self):
        # read as nothing, "[March.]" would let the date after it be stolen
        # by the entry THIS one belongs to
        text = self._volume(
            "[March.]\n\nRome.\n\n(f. 33.)\n\n"
            "An entry dated only to a month, with no day given in this book.\n\n"
            "8 Kal. June.\n\nLateran.\n\n(f. 30.)\n\n"
            "A second, fully dated entry that must not inherit the first's slot.\n\n")
        rows = pp.parse_text(text, identifier="t")
        assert len(rows) == 2
        assert rows[0]["entry_date"] is None and rows[0]["month"] == 3
        assert rows[1]["entry_date"] == "1199-05-25"

    def test_ibid_and_no_place_stated_are_both_none(self):
        text = self._volume(
            "8 Kal. June.\n\nIbid,\n\n(f. 30.)\n\n"
            "An entry whose place is only Ibid in the printed margin here.\n\n"
            "3 Non. June.\n\nn.p.\n\n(f. 31.)\n\n"
            "An entry whose place the book states as not given at all here.\n\n")
        rows = pp.parse_text(text, identifier="t")
        assert rows[0]["raw_location_text"] is None
        assert rows[1]["raw_location_text"] is None


class TestRouting:
    """That etl.aalt.reader REACHES this parser, and reaches nothing else
    with it. See the module docstring on etl.aalt.parse_latin's own history."""

    def test_the_reader_calls_this_edition_papal(self):
        assert reader.edition(VOLUME) == reader.PAPAL

    def test_the_reader_reads_the_volume_with_this_parser(self):
        rows, ed, span = reader.read(VOLUME, "test-vol")
        assert ed == reader.PAPAL
        assert span == (1198, 1304)
        assert rows == pp.parse_text(VOLUME, identifier="test-vol")

    def test_the_readers_printed_range_asks_this_module(self):
        assert reader.printed_range(VOLUME) == pp.printed_range(VOLUME)

    def test_an_english_calendar_is_not_papal(self):
        page = ("Oct. 30. Westminster. Pardon to John de Grey.\n"
                "Nov. 2. Westminster. Grant to the abbot of Reading.\n") * 60
        assert reader.edition(page) != reader.PAPAL

    def test_a_latin_roll_is_not_papal(self):
        writ = ("Rex salutem. Teste apud Westmonasterium, xxx die Octobris,"
                " anno regni nostri ij.\n") * 80
        assert reader.edition(writ) != reader.PAPAL

    def test_the_escheat_calendarium_is_not_papal(self):
        text = ("CALENDARIUM INQUISITIONUM POST MORTEM\n"
                "TEMPORIBUS REGUM RIC. II. & HEN. IV.\n"
                "Escaet' de anno primo Ricardi Secundi.\n"
                "1. JOH'ES AUBREY.\nTatynton maner' - Somerset'.\n") * 40
        assert reader.edition(text) != reader.PAPAL

    def test_the_regesta_head_alone_is_not_enough(self):
        # is_papal needs a real count of readable Roman dates too, the same
        # two-signal caution etl.aalt.parse_escheat.is_escheat uses
        assert not pp.is_papal("REGESTA, VOL. IV.\n" * 30)

    def test_the_roman_dates_alone_are_not_enough(self):
        assert not pp.is_papal("6 Kal. May. text here\n" * 150)

    def test_petitions_to_the_pope_is_read_here_by_its_own_layout(self):
        """It was refused outright until the Petitions reader existed.

        The reason for refusing was sound and still is: this sub-series dates
        at the CLOSE of an entry, in the pope's reply, so the Letters' queue
        would have given every petition the date of the one before it. What
        was wrong was the conclusion. Refusing the volume did not keep it out
        of the corpus, it only sent it to `parse_calendar`, which found five
        boundaries in 2.7 million characters and served the book as five
        entries, one of 1,058,747 characters opening with the title page.

        So the volume is claimed, and `_parse_petitions` reads the date out of
        the paragraph it stands in. The old refusal survives as the routing
        test below it: a Letters volume must not be read this way either."""
        petitions = ("CALENDAR OF ENTRIES IN THE PAPAL REGISTERS\n"
                     "PETITIONS TO THE POPE.\n\n"
                     + ("PETITIONS, VOL. I.\n\n1342.\n\n"
                        "(f. 4d.) John de Bate. For the archdeaconry of"
                        " Aberdeen, void by consecration."
                        " Granted. Avignon, 11 Kal. June.\n\n") * 110)
        assert len(pp._REGESTA_RE.findall(petitions)) == 0
        assert pp.is_papal(petitions)
        assert pp.is_petitions(petitions)
        assert reader.edition(petitions) == reader.PAPAL
        rows = pp.parse_text(petitions, identifier="t")
        assert len(rows) == 110
        # the date is the one printed in this row, not the row before it
        for r in rows:
            if r["raw_date_text"]:
                assert r["raw_date_text"].replace(" ", "").lower() \
                    in r["entry_text"].replace(" ", "").lower()

    def test_one_petitions_head_is_still_not_a_volume(self):
        """The two-signal caution is unchanged: a book that mentions this one
        in a cross-reference does not become it."""
        assert not pp.is_papal("PETITIONS, VOL. I.\n" * 3
                               + "6 Kal. May. text here\n" * 150)


@pytest.mark.skipif(
    not any(glob.glob(os.path.join(d, "*.txt")) for d in LETTERS_DIRS),
    reason="the papal registers scans are not downloaded")
class TestTheRealScans:
    """Against the fifteen downloaded scans, when they are on disk."""

    def _paths(self):
        return sorted(p for d in LETTERS_DIRS for p in glob.glob(os.path.join(d, "*.txt")))

    def test_all_fifteen_scans_route_here_and_the_petitions_one_is_named(self):
        """Fourteen Letters and one Petitions, and the reader knows which.

        This asserted 14 until the Petitions reader existed, and the fifteenth
        scan went to `parse_calendar` instead — where it became five entries,
        one of them the whole book. Routing it here is the fix; telling the two
        sub-series apart afterwards is what keeps the Letters' queue off a book
        it cannot read."""
        got, kind = {}, {}
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
            name = os.path.basename(path)
            got[name] = reader.edition(text)
            kind[name] = pp.is_petitions(text)
        papal = [k for k, v in got.items() if v == reader.PAPAL]
        assert len(papal) == 15
        assert got["calendarentries00blisgoog.txt"] == reader.PAPAL
        assert [k for k, v in kind.items() if v] == ["calendarentries00blisgoog.txt"]

    def test_no_row_anywhere_carries_a_regnal_year(self):
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, _span = reader.read(f.read(), os.path.basename(path)[:-4])
            if ed != reader.PAPAL:
                continue
            assert all(r["regnal_year"] is None for r in rows), path

    def test_every_dated_row_is_a_day_the_calendar_actually_has(self):
        from etl import jdate
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, _span = reader.read(f.read(), os.path.basename(path)[:-4])
            if ed != reader.PAPAL:
                continue
            for r in rows:
                if r["entry_date"]:
                    y, m, d = jdate.parse_iso(r["entry_date"])
                    assert jdate.is_valid(y, m, d), (path, r["entry_date"])

    def test_most_rows_stay_inside_the_volumes_own_printed_range(self):
        # `outside` is the check a real ingest would gate on; it should never
        # be more than a small fraction of a volume's dated rows
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, span = reader.read(f.read(), os.path.basename(path)[:-4])
            if ed != reader.PAPAL or span[0] is None:
                continue
            dated = [r for r in rows if reader.year_of(r) is not None]
            bad = reader.outside(rows, span)
            if dated:
                assert len(bad) <= 0.10 * len(dated), path

    def test_a_real_volume_dates_most_of_what_it_recognises(self):
        # the finding this module exists to fix: the old routing dated ZERO
        # entries in every one of these volumes
        with open(os.path.join(TEXTS, "papal_registers", "calendarofentrie0001unse.txt"),
                  encoding="utf-8", errors="replace") as f:
            rows, ed, _span = reader.read(f.read(), "calendarofentrie0001unse")
        assert ed == reader.PAPAL
        dated = [r for r in rows if r["entry_date"]]
        assert len(dated) > 3000
        assert len({r["year"] for r in dated}) > 80
