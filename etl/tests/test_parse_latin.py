"""The Latin editions, where the date is inside the sentence.

The routing tests at the end of this file are the point, the same way they
are the point of etl/tests/test_parse_escheat.py and
etl/tests/test_parse_papal.py: `etl.aalt.parse_latin` was written, tested and
called by nothing but its own test, and six Latin Close and Patent volumes of
Henry III holding about 17,000 writs were read as empty for weeks because
`etl.aalt.reader` never reached it. So what is asserted here is not only that
this parser reads a witness clause correctly but that the reader ROUTES a
Latin volume here, routes the Record Commission's near-identical diplomatic
transcripts elsewhere, and that every date it hands back honours the volume's
own printed range.
"""
import glob
import os

import pytest

from etl import jdate
from etl.aalt import reader
from etl.aalt.parse_latin import ORDINALS, parse_text, roman, split_entries

WRIT = ("Rex dilectis et fidelibus suis salutem. Sciatis quod concessimus"
        " Willelmo de Braose manerium de Barnestapl'. Teste apud"
        " Westmonasterium, xxx die Octobris, anno regni nostri ij.")
NEXT = (" Rex vicecomiti Kancie salutem. Mandamus quod habere faciatis."
        " Teste me ipso, apud Gloucestre, xxviij die Decembris, anno regni"
        " nostri secundo.")
SUPRA = " Abbas de Fescampo litteras habet de proteccione patentes. Teste ut supra."


class TestRomanNumerals:
    def test_the_medieval_final_j_is_an_i(self):
        assert roman("xxviij") == 28
        assert roman("viij") == 8
        assert roman("j") == 1

    def test_ordinary_numerals_still_read(self):
        assert roman("xxx") == 30 and roman("iv") == 4 and roman("xl") == 40

    def test_nonsense_is_not_a_number(self):
        assert roman("") is None and roman("hello") is None


def test_a_writ_yields_its_date_and_place():
    rows = parse_text(WRIT, reign="hen3")
    assert len(rows) == 1
    r = rows[0]
    assert r["entry_date"] == "1217-10-30"      # 30 October, 2 Henry III
    assert r["raw_location_text"] == "Westmonasterium"
    assert r["raw_date_text"] == "xxx die Octobris"


def test_the_regnal_year_may_be_a_word():
    rows = parse_text(WRIT + NEXT, reign="hen3")
    assert rows[1]["regnal_year"] == 2
    assert rows[1]["entry_date"] == "1217-12-28"


def test_every_latin_ordinal_maps_to_a_number():
    assert ORDINALS["primo"] == 1 and ORDINALS["vicesimo"] == 20
    assert all(isinstance(v, int) for v in ORDINALS.values())


def test_ut_supra_inherits_the_date_before_it():
    rows = parse_text(WRIT + SUPRA, reign="hen3")
    assert len(rows) == 2
    assert rows[1]["entry_date"] == rows[0]["entry_date"]
    assert rows[1]["raw_location_text"] == "Westmonasterium"


def test_ut_supra_inherits_the_year_as_well_as_the_day():
    """A date the row cannot be counted by is half a date.

    Every year measure in this project reads `entries.year`, not the date
    string, so carrying `entry_date` alone left 12,033 writs with no year,
    7,757 of them dated `inferred` and invisible to the gap report and to the
    site's coverage chart alike — the years read as holes while the entries
    sat there. `etl.aalt.parse_diplomatic` carries both at the same juncture;
    the two Latin readers have to agree."""
    rows = parse_text(WRIT + SUPRA, reign="hen3")
    assert rows[1]["year"] == rows[0]["year"] == 1217
    assert rows[1]["month"] == rows[0]["month"] == 10
    assert rows[1]["year"] == int(rows[1]["entry_date"][:4])
    assert rows[1]["month"] == int(rows[1]["entry_date"][5:7])


def test_a_writ_with_no_date_claims_none():
    rows = parse_text("Rex salutem. Sciatis quod dedimus. Teste.", reign="hen3")
    assert rows and rows[0]["entry_date"] is None
    assert rows[0]["date_confidence"] == "uncertain"


def test_the_scanning_boilerplate_is_not_a_writ():
    noise = ("This is a digital copy of a book that was preserved\n for"
             " generations on library shelves. Digitized by Google. Teste.")
    assert [c for _pos, c in split_entries(noise + WRIT)] == [WRIT.strip()]


def test_the_regnal_year_carries_to_the_writs_that_follow():
    """The volumes announce a year and then assume it."""
    later = " Rex salutem. Teste apud Wintonia, v die Maii."
    rows = parse_text(WRIT + later, reign="hen3")
    assert rows[1]["regnal_year"] == 2
    assert rows[1]["entry_date"] == "1218-05-05"


def test_the_day_is_not_cut_from_its_month_by_an_abbreviation_dot():
    """"xj. die Decembris" holds a period inside its own date. Ending the
    writ there cost two volumes nine tenths of their dates."""
    writ = ("19 HENRY III. Mandatum est quod habere faciat decem quercus."
            " Teste rege apud Basing', xj. die Decembris."
            " Pro Andrea Bukerel. Dominus rex perdonavit. Teste ut supra.")
    rows = parse_text(writ, reign="hen3")
    assert rows[0]["raw_date_text"] == "xj. die Decembris"
    assert rows[0]["entry_date"] == "1234-12-11"


def test_a_sentence_still_ends_the_writ():
    rows = parse_text(WRIT + NEXT, reign="hen3")
    assert len(rows) == 2
    assert "Braose" in rows[0]["entry_text"]
    assert "Braose" not in rows[1]["entry_text"]


class TestAnInheritedDateSaysSo:
    """"Teste ut supra" is good evidence for a writ or two and thin evidence
    twenty writs later."""

    def _chain(self, n):
        return WRIT + "".join(
            f" Mandatum est quod habeat {i} damas. Teste ut supra." for i in range(n))

    def test_a_short_chain_is_still_offered_as_a_date(self):
        rows = parse_text(self._chain(2), reign="hen3")
        assert all(r["entry_date"] == rows[0]["entry_date"] for r in rows)
        assert rows[-1]["date_confidence"] == "inferred"
        assert rows[-1]["date_carried_from"] == 2

    def test_a_long_chain_is_offered_as_uncertain(self):
        rows = parse_text(self._chain(12), reign="hen3")
        assert rows[-1]["entry_date"] == rows[0]["entry_date"]
        assert rows[-1]["date_confidence"] == "uncertain"

    def test_a_date_read_from_the_writ_resets_the_chain(self):
        text = (self._chain(8) + NEXT
                + " Rex vicecomiti Eboraci salutem. Mandatum est quod habere"
                  " faciat decem quercus in foresta. Teste ut supra.")
        rows = parse_text(text, reign="hen3")
        assert rows[-1]["date_confidence"] == "inferred"
        assert rows[-1]["date_carried_from"] == 1


class TestRouting:
    """That etl.aalt.reader REACHES this parser, and reaches nothing else for
    the Record Commission's near-identical transcripts."""

    # A volume-scale sample, well past MIN_LATIN_CLAUSES (50): the routing
    # threshold is what is under test here, not one clause. WRIT and NEXT
    # each carry one dated witness clause and SUPRA carries none, so 30
    # repeats give 60 dated clauses, comfortably clear of the floor.
    VOLUME = (WRIT + NEXT + SUPRA) * 30

    def test_the_reader_calls_this_edition_latin(self):
        assert reader.edition(self.VOLUME) == reader.LATIN

    def test_the_reader_reads_the_volume_with_this_parser(self):
        rows, ed, _span = reader.read(self.VOLUME, "test-volume")
        assert ed == reader.LATIN
        assert rows == parse_text(self.VOLUME, identifier="test-volume")

    def test_an_english_calendar_is_not_latin(self):
        page = ("Oct. 30. Westminster. Pardon to John de Grey.\n"
                "Nov. 2. Westminster. Grant to the abbot of Reading.\n") * 40
        assert reader.edition(page) != reader.LATIN

    def test_a_handful_of_quoted_clauses_is_not_a_latin_edition(self):
        """MIN_LATIN_CLAUSES exists exactly for this: measured over every
        downloaded volume, the largest incidental count anywhere outside the
        six real Latin editions is 8 (a family history quoting a writ)."""
        quote = (WRIT + " Some ordinary English prose discussing the charter,"
                 " page after page, with no more witness clauses at all.\n") * 3
        assert len(reader.parse_latin.DATE_RE.findall(quote)) < 50
        assert reader.edition(quote) != reader.LATIN

    def test_a_record_commissions_diplomatic_transcript_is_not_latin(self):
        """The nearest confuser: the Record Commission's own clauses are
        Latin too, with the month contracted past anything this parser's
        MONTHS spells out ("Octobz" for Octobris). etl.aalt.reader's
        DIPLOMATIC_RATIO exists to tell the two editions of the same book
        apart, and this is the case it has to get right."""
        clause = ("T. me ipo apud Westm. xxix. die Octobz, anno f. ii. ix*."
                  " Mandatum est vicecomiti quod habere faciat. ") * 210
        assert reader.edition(clause) == reader.DIPLOMATIC
        assert reader.edition(clause) != reader.LATIN


TEXTS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "data", "aalt", "texts")
# The six printed books (1227-1251) sit in two directories: acquire's own
# inventory calls the edition "Close Rolls (Latin edition)" in one source and
# etl.aalt.discover calls it "Close Rolls (Henry III)" in another, and
# etl.aalt.gapfill.SERIES_DIRS already has to map both names onto the same
# "close" roll for that reason. See docs/SOURCE_HUNT.md.
SCAN_DIRS = [os.path.join(TEXTS, "close_rolls_latin_edition"),
            os.path.join(TEXTS, "close_rolls_henry_iii")]


def _scan_paths() -> list:
    return sorted(p for d in SCAN_DIRS for p in glob.glob(os.path.join(d, "*.txt")))


@pytest.mark.skipif(not _scan_paths(),
                    reason="the close-roll Latin-edition scans are not downloaded")
class TestTheRealScans:
    """Against the downloaded scans of the six Close Roll volumes of Henry
    III (1227-1251), nine scans between the two directories, when they are on
    disk."""

    def test_the_reader_routes_every_scan_as_latin(self):
        for path in _scan_paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                ed = reader.edition(f.read())
            assert ed == reader.LATIN, path

    def test_a_record_commission_close_roll_does_not_route_here(self):
        """The real confuser, on disk beside these: the same Close Rolls,
        decades earlier, transcribed diplomatically by the Record Commission
        (Rotuli Litterarum Clausarum)."""
        rc = sorted(glob.glob(os.path.join(TEXTS, "rotuli_record_commission",
                                           "*.txt")))
        if not rc:
            pytest.skip("the Record Commission scans are not downloaded")
        for path in rc:
            with open(path, encoding="utf-8", errors="replace") as f:
                ed = reader.edition(f.read())
            assert ed != reader.LATIN, path

    def test_after_the_range_gate_no_row_is_dated_outside_the_volumes_own_covers(self):
        """Wrong by construction otherwise: the book states which years it
        holds. Raw rows commonly land outside it (a misread regnal numeral, a
        stray cross-reference to another year); the gate is what a caller has
        to apply before trusting a reading, and this proves applying it
        actually empties the list, volume by volume."""
        for path in _scan_paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, span = reader.read(f.read(),
                                             os.path.basename(path)[:-4])
            assert ed == reader.LATIN, path
            assert span[0], f"{path} states no range"
            for r in reader.outside(rows, span):
                reader.undate(r)
            assert reader.outside(rows, span) == [], path

    def test_no_row_anywhere_claims_a_date_better_than_inferred(self):
        """A regnal year plus a witness place is an inferred date, never an
        exact one. The vocabulary is exact / inferred / uncertain and this
        parser must never reach for the first."""
        for path in _scan_paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, _ed, _span = reader.read(f.read(),
                                               os.path.basename(path)[:-4])
            assert all(r["date_confidence"] in ("inferred", "uncertain")
                       for r in rows), path

    def test_every_dated_row_is_a_day_the_calendar_actually_has(self):
        for path in _scan_paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, _ed, _span = reader.read(f.read(),
                                               os.path.basename(path)[:-4])
            for r in rows:
                if not r["entry_date"]:
                    continue
                y, m, d = (int(r["entry_date"][:4]), int(r["entry_date"][5:7]),
                          int(r["entry_date"][8:10]))
                assert jdate.is_valid(y, m, d), (path, r["entry_date"])

    def test_the_measured_rows_pass_verifys_own_date_checks(self):
        """Wiring the parser and gating the range are not enough on their own
        if what comes out would still fail the checks a real build runs.
        etl/verify.py is asked directly, against a throwaway in-memory DB,
        rather than re-implementing its rules a second time just to agree
        with them."""
        import sqlite3

        from etl.verify import (Checks, check_dated_entries_carry_their_year,
                                check_dates_are_real_dates,
                                check_dates_belong_to_their_reign,
                                check_reign_bounds)

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript(
            "CREATE TABLE volumes (id INTEGER PRIMARY KEY, volume_code TEXT);"
            "CREATE TABLE roll_types (id INTEGER PRIMARY KEY, code TEXT);"
            "CREATE TABLE monarchs (id INTEGER PRIMARY KEY, short_code TEXT);"
            "CREATE TABLE entries (id INTEGER PRIMARY KEY, volume_id INTEGER,"
            " roll_type_id INTEGER, monarch_id INTEGER, source TEXT,"
            " entry_date TEXT, year INTEGER, month INTEGER,"
            " date_confidence TEXT, regnal_year INTEGER);"
            "INSERT INTO volumes (id, volume_code) VALUES (1, 'close/latin_test');"
            "INSERT INTO roll_types (id, code) VALUES (1, 'close');"
            "INSERT INTO monarchs (id, short_code) VALUES (1, 'hen3');")
        batch = []
        for path in _scan_paths():
            with open(path, encoding="utf-8", errors="replace") as f:
                rows, ed, span = reader.read(f.read(),
                                             os.path.basename(path)[:-4])
            assert ed == reader.LATIN, path
            for r in reader.outside(rows, span):
                reader.undate(r)
            batch += [(r["entry_date"], r["year"], r["month"],
                       r["date_confidence"], r["regnal_year"]) for r in rows]
        conn.executemany(
            "INSERT INTO entries (volume_id, roll_type_id, monarch_id,"
            " source, entry_date, year, month, date_confidence, regnal_year)"
            " VALUES (1, 1, 1, 'ia', ?, ?, ?, ?, ?)", batch)
        conn.commit()
        assert len(batch) > 10000, (
            f"only {len(batch)} rows loaded; are the real scans present?")
        for check in (check_dates_are_real_dates,
                      check_dated_entries_carry_their_year,
                      check_reign_bounds, check_dates_belong_to_their_reign):
            ck = Checks()
            check(conn, ck)
            assert not ck.failed, (check.__name__, ck.results)
