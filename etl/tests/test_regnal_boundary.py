"""A regnal year turns over on the accession ANNIVERSARY, not on the 1st.

THE FAULT

`etl.parsing.regnal_to_year` unpacked `acc_m, _acc_d = mon.accession_md` and
compared the month alone. A regnal year runs from the accession anniversary, so
the accession MONTH belongs to two different calendar years either side of that
day, and assigning the whole month to the earlier one dated every entry falling
before the anniversary a calendar year too early.

Measured on the served corpus: 24,171 dated entries claimed a date BEFORE THE
START OF THE REGNAL YEAR THEY THEMSELVES RECORD, 5.1% of the 477,615 that carry
one, and 23,060 of them were badged `inferred` — they read as reasoned dates
rather than guesses. The corpus proved it against itself; no printed volume was
needed.

    Edward III 7,583   Henry III 5,351   Edward I 4,220   Richard II 3,485
    Edward II  1,572   Henry IV    714   others   1,246

    patent 13,076   close 8,006   fine 1,687   charter 679   liberate 387

THE SPECIMEN, one page of the Patent Rolls, membrane 17, regnal 4 Edward III,
who acceded 25 January:

    Dec. 30  ->  1330-12-30   correct
    Jan.  1  ->  1330-01-01   wrong, and the page said so: the entry printed
    Jan.  2  ->  1330-01-02   "Regnal year 4 Edward III" three lines below a
                              heading that read 1330-01-01

The aggregate signature is the anniversary itself: of Edward III entries dated
1 to 24 January, 12.14% jump backwards from the entry before them; from the
25th onward, 1.11%; the February baseline is 0.37%.

WHAT THESE TESTS HOLD

Both sides of the boundary for every reign the project knows, a month either
side of it, the deliberate None where the day is missing inside the accession
month, and the two reigns whose boundary is not a fixed date at all.
"""
import pytest

from etl.aalt import reigns
from etl.config import MONARCHS
from etl.parsing import regnal_to_year


# --- the specimen ----------------------------------------------------------

def test_the_patent_roll_specimen():
    """Edward III acceded 25 January 1327, so his 4th year is 25 Jan 1330 to
    24 Jan 1331 and holds two Januaries."""
    assert regnal_to_year("edw3", 4, 12, 30) == 1330      # Dec. 30, unchanged
    assert regnal_to_year("edw3", 4, 1, 1) == 1331        # was 1330
    assert regnal_to_year("edw3", 4, 1, 2) == 1331        # was 1330


@pytest.mark.parametrize("day,year", [(24, 1331), (25, 1330)])
def test_both_sides_of_the_edward_iii_boundary(day, year):
    """24 January is still the old regnal year; 25 January starts the new one."""
    assert regnal_to_year("edw3", 4, 1, day) == year


def test_a_month_either_side_is_never_ambiguous():
    assert regnal_to_year("edw3", 4, 12, 1) == 1330       # December, before it
    assert regnal_to_year("edw3", 4, 2, 1) == 1330        # February, after it
    assert regnal_to_year("edw3", 4, 2, 28) == 1330


def test_the_day_is_refused_rather_than_guessed():
    """Inside the accession month with no day, the year is genuinely unknown.

    Returning a number here is the whole bug. None is recorded as uncertain by
    every caller; a number was recorded as `inferred`."""
    assert regnal_to_year("edw3", 4, 1, None) is None
    assert regnal_to_year("edw3", 4, 1) is None
    assert regnal_to_year("edw3", 4, 2, None) == 1330     # any other month is fine
    assert regnal_to_year("edw3", 4, None) == 1330        # no month: the start year


# --- every reign the project knows -----------------------------------------

@pytest.mark.parametrize("code", sorted(MONARCHS))
def test_every_core_reign_splits_its_accession_month(code):
    acc_m, acc_d = MONARCHS[code].accession_md
    if acc_d == 1:
        pytest.skip(f"{code} acceded on the 1st: the month does not split")
    start = int(MONARCHS[code].reign_start[:4]) + 2      # regnal 3
    assert regnal_to_year(code, 3, acc_m, acc_d) == start
    assert regnal_to_year(code, 3, acc_m, acc_d - 1) == start + 1


@pytest.mark.parametrize("code,acc", sorted(reigns._ACCESSION.items()))
def test_every_extended_reign_splits_its_accession_month(code, acc):
    """Richard II to Henry VII ran a SECOND copy of the month-only rule, with
    the accession day sitting in a comment where no code could reach it."""
    if code == "john":
        pytest.skip("John's years are Ascension to Ascension; see below")
    acc_y, acc_m, acc_d = acc
    if acc_d == 1:
        pytest.skip(f"{code} acceded on the 1st: the month does not split")
    assert reigns.reign_year(code, 1, acc_m, acc_d) == acc_y
    assert reigns.reign_year(code, 1, acc_m, acc_d - 1) == acc_y + 1
    assert reigns.reign_year(code, 1, acc_m) is None      # no day, no answer


def test_edward_i_first_november():
    """The fixture four tests pinned the bug with. Edward I acceded 20
    November, so 3 November of his first regnal year is the SECOND November,
    1273 — not 1272."""
    assert regnal_to_year("edw1", 1, 11, 3) == 1273
    assert regnal_to_year("edw1", 1, 11, 20) == 1272
    assert regnal_to_year("edw1", 1, 11, 19) == 1273


def test_johns_boundary_is_computed_not_tabulated():
    """John was crowned on Ascension Day and his clerks counted from one
    Ascension to the next, so his boundary wanders five weeks across May and
    June and no fixed (month, day) can stand for it.

    `_ACCESSION` carries 27 May, the 1199 coronation, which is not the
    anniversary in any other year. Two writs of 28 and 29 May 1205 sat between
    that fixed date and the real Ascension of 3 June 1204 opening regnal 6, and
    came out 1204 by the table and 1205 by the computus. `reign_year` now asks
    `regnal_start`, which computes it."""
    assert reigns.regnal_start("john", 6) == (1204, 6, 3)
    assert reigns.reign_year("john", 6, 5, 28) == 1205
    assert reigns.reign_year("john", 6, 5, 29) == 1205
    assert reigns.reign_year("john", 6, 6, 3) == 1204


# --- one rule, not three ---------------------------------------------------

def test_reign_year_and_reign_year_exact_agree():
    """They were two answers to one question and only one of them was right."""
    for code in list(MONARCHS) + ["ric2", "hen4", "hen7"]:
        for regnal in (1, 3, 5):
            for month in range(1, 13):
                for day in (1, 15, 28):
                    assert (reigns.reign_year(code, regnal, month, day)
                            == reigns.reign_year_exact(code, regnal, month, day)), (
                        code, regnal, month, day)


def test_the_out_of_span_guard_still_refuses_a_misread():
    """A regnal number the reign never reached is still refused rather than
    fabricated, which the day must not have quietly disabled."""
    assert reigns.reign_year("ric2", 38, 6, 22) is None
    assert reigns.reign_year("edw2", 38, 6, 1) is None
    assert reigns.reign_year("edw1", 40, 6, 1) is None
