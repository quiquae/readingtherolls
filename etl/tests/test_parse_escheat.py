"""The Record Commission's Calendarium, which is an index and not a roll.

The routing tests are the point of this file. `etl.aalt.parse_latin` was
written, tested and called by nothing but its own test, and six Latin volumes
holding 17,000 writs were read by the wrong parser for weeks because of it. So
what is asserted here is not only that this parser works but that
`etl.aalt.reader` REACHES it, and that it reaches nothing else.
"""
import glob
import os

import pytest

from etl import counties
from etl.aalt import parse_escheat as esc
from etl.aalt import reader

TEXTS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "data", "aalt", "texts")
SCANS = os.path.join(TEXTS, "calendarium_inquisitionum_record_commission")

# A page of the book as the scanner returns it: the section heading, the number
# column, two entries with their counties, and - in the second - the recital of
# when the tenant died that must NOT be read as a heading. The running head is
# repeated because that is what the edition test counts.
HEAD = "Calendarium Inquis' post Mortem.\n"
PAGE = (
    "ESCAET' DE ANNO PRIMO RICARDI SECUNDI.\n"
    "Num'.\n"
    "1. JOH'ES AUBREY.\n"
    "Tatynton maner' 7^a pars et un' virgat' terr' - Somerset'.\n"
    "2. JOH'A QUE FUIT UXOR RESI AP GRIFFITH.\n"
    "Orreby maner' 4^a pars - Lincoln'.\n"
    "124. JOH'ES DEPEDEN qui obiit anno 42 Edwardi Tertii.\n"
    "Thorparches maner' ut de honore - Ebor'.\n"
) + HEAD * 30
# A volume of it: the title page, then the sections Richard II's years run to.
# Twelve of them, because the edition test wants a book and not a page.
_YEARS = ["PRIMO", "Secundo", "Tertio", "Quarto", "Quinto", "Sexto",
          "Septimo", "Octavo", "Nono", "Decimo", "Undecimo", "Duodecimo"]
VOLUME = ("CALENDARIUM INQUISITIONUM POST MORTEM\n"
          "TEMPORIBUS REGUM RIC. II. & HEN. IV.\n"
          + PAGE
          + "".join(f"Escaet' de anno {w} Ricardi Secundi.\n"
                    f"{i + 2}. WILL'US DE CORBET DE CHADDESLYE.\n"
                    f"Alvestone maner' extent' - Wigorn'.\n" + HEAD * 12
                    for i, w in enumerate(_YEARS[1:])))
# One section of it, for the tests that measure a row rather than a volume.
ONE = ("CALENDARIUM INQUISITIONUM POST MORTEM\n"
       "TEMPORIBUS REGUM RIC. II. & HEN. IV.\n" + PAGE)


class TestLatinOrdinals:
    """The year, in the words and misreadings the eight scans really print."""

    def test_the_plain_words(self):
        assert esc.ordinal_value(["PRIMO"]) == 1
        assert esc.ordinal_value(["Duodecimo"]) == 12
        assert esc.ordinal_value(["tricesimo"]) == 30

    def test_the_long_s_comes_back_as_f_or_J(self):
        # "vicefimo" is vicesimo, "Jecundo" secundo, "feptimo" septimo
        assert esc.ordinal_value(["Vicefimo"]) == 20
        assert esc.ordinal_value(["tricefimo", "Jecundo"]) == 32
        assert esc.ordinal_value(["vicefimt", "Jeptimo"]) == 27

    def test_the_octavo_family(self):
        assert esc.ordinal_value(["octavo"]) == 8
        assert esc.ordinal_value(["vicefino", "odtave"]) == 28

    def test_a_ten_and_a_unit_are_added(self):
        assert esc.ordinal_value(["Vicefimo", "Secundo"]) == 22
        assert esc.ordinal_value(["decimo", "quinto"]) == 15
        assert esc.ordinal_value(["guadragefimo", "nono"]) == 49
        assert esc.ordinal_value(["quinquagefimo", "primo"]) == 51

    def test_viginti_is_twenty_too(self):
        # volume IV prints the cardinal in two of its headings
        assert esc.ordinal_value(["Viginti", "Septimo"]) == 27

    def test_a_word_that_is_not_a_number_is_not_one(self):
        assert esc.ordinal_value(["Ricardi"]) is None
        assert esc.ordinal_value(["Henrici", "Quarti"]) != 11


class TestHeadings:
    def test_a_heading_is_read_with_its_year_and_king(self):
        found = esc.headings(PAGE)
        assert len(found) == 1
        assert found[0]["regnal"] == 1
        assert found[0]["house"] == "richard"
        assert found[0]["roman"] == "II"        # from the word "SECUNDI"

    def test_a_recital_of_a_death_is_not_a_heading(self):
        # "qui obiit anno 42 Edwardi Tertii" inside entry 124: read as a
        # heading it moves a block of Richard II into Edward III
        assert all(h["regnal"] != 42 for h in esc.headings(PAGE))

    def test_a_kingless_anno_needs_the_books_own_marker(self):
        # volume I's front matter lists the escheat rolls as "Anno 27°." and
        # "ADAM DE ANNO" is a surname; neither is a section
        assert esc.headings("mh = Anno 17°. aX\nAnno 27°.\nADAM DE ANNO.\n") == []
        assert len(esc.headings("Efcaet' de Anno Primo.\n")) == 1


class TestPrintedRange:
    def test_the_range_comes_from_the_kings_on_the_title_page(self):
        assert esc.declared_reigns(VOLUME) == ["ric2", "hen4"]
        assert esc.printed_range(VOLUME) == (1377, 1413)

    def test_only_the_volumes_own_title_line_is_read(self):
        # the front matter also lists the other three volumes of the set, so a
        # window rather than a line made volume II declare Edward I as well as
        # Edward III - and Edward I is the earlier king, so the candidate list
        # began at the wrong one
        text = ("Vol. I. Temporibus Regum Hen. III. Ed. I. & Ed. II.\n"
                "Vol. II. Tempore Regis Edwardi III.\n") + VOLUME
        assert esc.declared_reigns(text) == ["hen3", "edw1", "edw2"]

    def test_an_unreadable_title_gates_nothing(self):
        assert esc.printed_range("no title page here") == (None, None)


class TestReignSettling:
    def _marks(self, *heads):
        title = "TEMPORIBUS REGUM HEN.III. ED.I. & ED.II.\n"
        return esc.sections(title + "".join(h + "\n" for h in heads))

    def test_years_ascend_inside_one_reign(self):
        got = self._marks("Anno 10° Edw. I.", "Anno 11° Edw. I.")
        assert [m["reign"] for m in got] == ["edw1", "edw1"]

    def test_a_reset_means_the_next_king_whatever_the_numeral_says(self):
        # volume I prints Edward II's own sections "Edw. i."; trusting that
        # numeral held five thousand entries in Edward I, twenty years early
        got = self._marks("Anno 30° Edw. I.", "Anno 31° Edw. I.",
                          "Efcaet' de Anno 2° Edw. i.", "Efcaet' de Anno 3° Edw. i.")
        assert [m["reign"] for m in got] == ["edw1", "edw1", "edw2", "edw2"]

    def test_a_low_year_between_two_high_ones_is_a_misread(self):
        # volume II reads "anno triesfime odfavo" (38) as 30 and volume II's
        # other scan reads "quadragefimo fapiimo" (47) as 40. A drop that does
        # not land near 1 is not a coronation, and the reign carries on.
        got = self._marks("Anno 30° Edw. I.", "Anno 20° Edw. I.",
                          "Anno 31° Edw. I.")
        assert [m["reign"] for m in got] == ["edw1", None, "edw1"]

    def test_a_reset_needs_a_later_king_the_volume_declares(self):
        # volume II declares Edward III alone, so when "anno Doctoes tertio"
        # (13) came back as 3 there was no king for it to reset into. Read as
        # a coronation it left the fifteen sections after it with no reign.
        text = ("TEMPORE REGIS EDWARDI III.\n"
                "Anno Decimo Edw. III.\n"
                "Anno Doctoes tertio Edwardi III.\n"
                "Anno decimo quinto Edwardi III.\n")
        got = esc.sections(text)
        assert [m["reign"] for m in got] == ["edw3", None, "edw3"]

    def test_the_same_year_twice_is_a_volume_printed_in_two_parts(self):
        text = ("TEMPORE REGIS EDWARDI III.\n"
                "Prima pars efcaet' de anno quadragefimo nono Edw. III.\n"
                "Secunda pars efc' de anno quadragefimo nono Edw. III.\n")
        got = esc.sections(text)
        assert [(m["regnal"], m["reign"]) for m in got] == [(49, "edw3"),
                                                            (49, "edw3")]

    def test_a_year_the_king_never_reached_is_refused(self):
        got = self._marks("Anno 40° Edw. I.")     # Edward I reigned 35 years
        assert got[0]["reign"] is None


class TestCounties:
    def test_the_latin_forms_the_book_prints(self):
        assert esc.county_of("Ebor") == "Yorkshire"
        assert esc.county_of("Wigorn") == "Worcestershire"
        assert esc.county_of("Cantabr") == "Cambridgeshire"
        assert esc.county_of("Cornub") == "Cornwall"

    def test_the_long_s_is_folded(self):
        assert esc.county_of("Effex") == "Essex"
        assert esc.county_of("Suffex") == "Sussex"
        assert esc.county_of("Glouceftr") == "Gloucestershire"

    def test_the_forms_the_english_resolver_gets_wrong(self):
        # etl.counties.resolve derives its misreadings from the ENGLISH printed
        # indexes, so it reads these three as Lancashire, Wigtownshire and
        # Londonderry. A wrong county is worse than none.
        assert counties.resolve("Kanc")[0] == "Lancashire"
        assert esc.county_of("Kanc") == "Kent"
        assert esc.county_of("Wigor") == "Worcestershire"
        assert esc.county_of("London") is None      # the City was not a shire

    def test_the_column_head_and_the_editors_words_are_not_counties(self):
        for word in ("Num", "Convent", "Hundr", "Inquis", "maner", "Robert"):
            assert esc.county_of(word) is None

    def test_every_county_this_module_names_is_one_etl_counties_knows(self):
        # the one authoritative vocabulary is etl.counties; this table is only
        # the spellings THIS book uses, and the two may not drift apart
        for form, name in esc.COUNTY_FORMS.items():
            assert counties.classify(name), f"{form} -> {name} is not a region"

    def test_a_row_may_name_several_shires_and_keeps_them_in_order(self):
        got = esc.counties_in("Bereford - Wiltes'. Puteney - Somerfet'.")
        assert got == ["Wiltshire", "Somerset"]

    def test_the_join_is_capped_by_whole_counties(self):
        # etl/verify.py check_column_integrity holds raw_location_text under 80
        text = " ".join(f"x - {c}'." for c in
                        ["Northumbr", "Glouceftr", "Leiceftr", "Cantabr",
                         "Huntingdon", "Weftmorland", "Nottingham"])
        got = esc.counties_in(text, 79)
        assert len(", ".join(got)) <= 79
        assert all(counties.classify(c) for c in got)


class TestEntryHeads:
    def test_a_name_is_found_without_its_number(self):
        # the scan often reads the narrow marginal number column as a block of
        # its own, so the number that belongs to a name is nowhere near it
        block = ("13.\n14.\n15.\n"
                 "JOH'ES DE DAUBERNOUN.\n"
                 "Alneburgh maner' extent' - Cumbr'.\n"
                 "GALFR'US UPTHULL DE HEREDITATE MAISANTE\n")
        got = esc.entry_heads(block)
        assert [n for _at, n, _name in got] == [None, None]
        assert got[0][2].startswith("JOH'ES DE DAUBERNOUN")

    def test_the_number_is_kept_when_it_survived_beside_the_name(self):
        got = esc.entry_heads("151. BARTH'US DE ACRE DE NORWICO\n")
        assert got[0][1] == 151

    def test_a_holding_is_not_a_name(self):
        assert esc.entry_heads("Alneburgh maner' extent' - Cumbr'.\n") == []
        assert esc.entry_heads("Tenet 44 acr' in Modefmore\n") == []

    def test_a_name_that_wraps_is_one_entry_not_two(self):
        got = esc.entry_heads("RICUS CHARLES ET DE ASSIGNACOE DOTIS ALICIE\n"
                              "UXORIS EJUS\n")
        assert len(got) == 1
        assert got[0][2].endswith("UXORIS EJUS")


class TestBackMatter:
    def test_the_calendar_stops_at_the_index(self):
        text = "1. JOH'ES AUBREY.\nINDEX LOCORUM.\nAubrey, John, 12\n"
        assert esc.calendar_end(text) == text.index("INDEX LOCORUM")

    def test_the_calendar_stops_at_the_appendix(self):
        # volume IV's appendix runs from Edward III to James I, four reigns
        # past the volume's own covers, and sits after the last heading
        text = "1. JOH'ES AUBREY.\nAppendix.\nINQUISITIONES TEMPORE EDW. III.\n"
        assert esc.calendar_end(text) == text.index("Appendix")

    def test_a_word_in_the_front_matter_cannot_end_the_book(self):
        text = "Appendix to the Report.\n1. JOH'ES AUBREY.\n"
        assert esc.calendar_end(text, after=text.index("1. JOH")) == len(text)


class TestRows:
    def _rows(self):
        return esc.parse_text(ONE, identifier="10623132bsb")

    def test_the_page_yields_its_entries(self):
        rows = self._rows()
        assert rows
        assert any("AUBREY" in r["entry_text"] for r in rows)

    def test_no_row_carries_a_date_because_the_book_prints_none(self):
        # a regnal year is not a day: 1 Richard II ran from 22 June 1377 to 21
        # June 1378 and the book never says which day inside it
        assert all(r["entry_date"] is None for r in self._rows())

    def test_the_year_is_the_one_the_regnal_year_began_in(self):
        rows = self._rows()
        assert {r["year"] for r in rows} == {1377}
        assert {r["reign"] for r in rows} == {"ric2"}
        assert {r["regnal_year"] for r in rows} == {1}

    def test_the_printed_heading_is_kept_as_the_evidence(self):
        row = self._rows()[0]
        assert "ANNO PRIMO RICARDI SECUNDI" in row["raw_date_text"]

    def test_the_confidence_is_inferred_and_never_exact(self):
        for row in self._rows():
            assert row["date_confidence"] in ("inferred", "uncertain")
            assert (row["date_confidence"] == "inferred") == bool(row["year"])

    def test_a_section_with_no_reign_leaves_its_rows_undated(self):
        rows = esc.parse_text("TEMPORIBUS REGUM HEN.III. ED.I. & ED.II.\n"
                              "Anno 40° Edw. I.\n"    # neither Edward reached it
                              "1. JOH'ES AUBREY.\n"
                              "Tatynton maner' - Somerfet'.\n")
        assert rows and all(r["year"] is None for r in rows)
        assert all(r["date_confidence"] == "uncertain" for r in rows)
        assert all(r["regnal_year"] is None for r in rows)

    def test_the_reference_is_the_year_and_the_number(self):
        refs = [r["source_ref"] for r in self._rows()]
        assert any(ref.endswith("Esc. 1 Richard II, n. 1") for ref in refs)

    def test_the_row_is_an_inquisition(self):
        assert {r["primary_type"] for r in self._rows()} == {"inquisition"}

    def test_the_columns_verify_py_measures_are_within_its_limits(self):
        for row in self._rows():
            assert row["source"] == "ia"
            assert row["source_url"].startswith("https://archive.org/")
            for key, cap in (("raw_location_text", 80), ("raw_date_text", 120)):
                if row[key]:
                    assert len(row[key]) < cap and "\n" not in row[key]
            assert row["entry_text"].strip()


class TestRouting:
    """That etl.aalt.reader REACHES this parser, which is the whole point.

    parse_latin was written, tested, and called by nothing but its own test."""

    def test_the_reader_calls_this_edition_escheat(self):
        assert reader.edition(VOLUME) == reader.ESCHEAT

    def test_the_reader_reads_the_volume_with_this_parser(self):
        rows, ed, span = reader.read(VOLUME, "10623132bsb")
        assert ed == reader.ESCHEAT
        assert span == (1377, 1413)
        assert rows == esc.parse_text(VOLUME, identifier="10623132bsb")

    def test_the_readers_printed_range_asks_this_module(self):
        assert reader.printed_range(VOLUME) == esc.printed_range(VOLUME)

    def test_an_english_calendar_is_still_a_calendar(self):
        page = ("Oct. 30. Westminster. Pardon to John de Grey.\n"
                "Nov. 2. Westminster. Grant to the abbot of Reading.\n") * 40
        assert reader.edition(page) != reader.ESCHEAT

    def test_a_latin_roll_is_still_a_latin_roll(self):
        writ = ("Rex salutem. Teste apud Westmonasterium, xxx die Octobris,"
                " anno regni nostri ij.\n") * 80
        assert reader.edition(writ) != reader.ESCHEAT

    def test_the_running_head_alone_is_not_enough(self):
        # `india.history.resource.74625` carries it 79 times and parses no
        # heading at all: it is the Calendars of Proceedings in Chancery
        assert not esc.is_escheat(HEAD * 200)

    def test_the_headings_alone_are_not_enough(self):
        # `excerpta-e-rotulis-finium` heads its sections the same way and
        # yields 26 of them, more than the Calendarium scan that yields fewest
        heads = "".join(f"Anno {n}° Hen. III.\n" for n in range(20, 50))
        assert esc.headings(heads)
        assert not esc.is_escheat(heads)


@pytest.mark.skipif(not glob.glob(os.path.join(SCANS, "*.txt")),
                    reason="the Calendarium scans are not downloaded")
class TestTheRealScans:
    """Against the eight downloaded scans, when they are on disk."""

    def _paths(self):
        return sorted(glob.glob(os.path.join(SCANS, "*.txt")))

    def test_the_reader_routes_the_calendarium_and_only_it(self):
        got = {}
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                got[os.path.basename(path)] = reader.edition(f.read())
        escheat = [k for k, v in got.items() if v == reader.ESCHEAT]
        # seven of the eight; india.history.resource.74625 is a different book
        assert len(escheat) == 7
        assert got["india.history.resource.74625.txt"] != reader.ESCHEAT

    def test_no_row_is_dated_outside_the_volumes_own_covers(self):
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, span = reader.read(f.read(),
                                             os.path.basename(path)[:-4])
            if ed != reader.ESCHEAT:
                continue
            assert span[0], f"{path} states no range"
            assert reader.outside(rows, span) == [], path

    def test_no_row_anywhere_carries_a_fabricated_date(self):
        for path in self._paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, _span = reader.read(f.read(),
                                              os.path.basename(path)[:-4])
            if ed != reader.ESCHEAT:
                continue
            assert all(r["entry_date"] is None for r in rows), path
            assert all(r["date_confidence"] in ("inferred", "uncertain")
                       for r in rows), path
