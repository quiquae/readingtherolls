"""The running head prints two numbers and the parser read only one of them.

Measured on the corpus of 2026-09-29: of the 474 dated entries that fall
outside the years their own printed volume states, **391 sit under a running
head whose own printed calendar year contradicts the regnal number read off
the same head**, and 49 more are the tail of such a run. Eight distinct heads
account for all of them, and in eight of eight the calendar year printed on
the head falls INSIDE the volume's printed span while the regnal number read
off it falls outside:

    "38 EDWARD III.— PARTI. 215 1359*"      1359 is 33 Edward III, not 38
    "36 EDWARD HI.— PARTI. 1361. MEMBRANE37."  1361 is 35 Edward III, not 36
    "30 EDWARD III.— PARTI. 103 1365*"      1365 is 39 Edward III, not 30
    "46 EDWARD III.— PARTII. 319 1366."     1366 is 40 Edward III, not 46
    "31 EDWARD III.—PART I. 301 1347."      1347 is 21 Edward III, not 31

`parse_calendar` indexed the regnal number off every head and threw the
calendar year away, so one misread digit governed every entry to the next
head -- runs of 15, 23, 62, 128 entries, each carrying a year the same line
of print refutes.

The repair is refusal, not correction: a head that contradicts itself is not
evidence and is dropped from the index, so the entries under it inherit the
neighbouring head instead. Substituting the printed year would be a second
claim and belongs to a human (`data/aalt/head_year_disagreements.csv`).
"""
from etl.aalt import parse_calendar as pc
from etl.aalt import reigns


def _body(head: str) -> str:
    """One good head, an entry, the head under test, and a second entry."""
    return (
        "Membrane 44\n"
        "35 EDWARD III.— PART I. 1361.\n"
        "Feb. 1. Grant for life to Giles de Bello Campo of two tuns of wine "
        "in the port of Bristol yearly. By p.s.\n"
        f"{head}\n"
        "Feb. 2. Pardon to Richard atte Welle of the king's suit for the "
        "death of John de Cobeham of Kent. By K.\n"
    )


def _regnals(body: str) -> list:
    return [r["regnal_year"]
            for r in pc.parse_volume(body, "calendarpatentr02changoog",
                                     reign="edw3")]


def test_the_head_that_refutes_itself_does_not_govern_the_entries_under_it():
    # 1361 is 35 Edward III. A head reading 36 over it is one misread digit,
    # and the page says so two words to the right.
    assert _regnals(_body("36 EDWARD HI.— PARTI. 1361. MEMBRANE 37.")) == [35, 35]


def test_the_same_head_read_correctly_still_governs():
    # The control: change nothing but the digit the OCR got wrong.
    assert _regnals(_body("35 EDWARD HI.— PARTI. 1361. MEMBRANE 37.")) == [35, 35]
    assert _regnals(_body("36 EDWARD HI.— PARTI. 1362. MEMBRANE 37.")) == [35, 36]


def test_a_head_whose_printed_year_belongs_to_no_part_of_the_reign_is_kept():
    # Here the YEAR is the misread number, not the regnal one: Edward III's
    # reign holds no 1247 at all, so there is nothing to refute the 36 with.
    assert _regnals(_body("36 EDWARD HI.— PARTI. 1247. MEMBRANE 37.")) == [35, 36]


def test_a_head_that_prints_no_year_is_kept():
    # Most heads in this corpus print only the regnal number. They are
    # unchanged: 4,875 of the 5,098 that DO print both already agree.
    assert _regnals(_body("36 EDWARD HI.— PARTI. MEMBRANE 37.")) == [35, 36]


def test_a_year_reached_across_prose_is_not_the_head_s_own_year():
    # An all-caps king inside a recital, with a four-digit number further
    # along the same sentence. Read naively, "1361" would refute the 20 (1361
    # is 35 Edward III) and the 20 would be dropped. The prose between them is
    # what says this is not a running head, so nothing is dropped and the 20
    # governs the entry after it exactly as it did before.
    body = (
        "Membrane 44\n"
        "35 EDWARD III.— PART I. 1361.\n"
        "Feb. 1. Grant for life to Giles de Bello Campo of two tuns of wine "
        "in the port of Bristol yearly. By p.s.\n"
        "Feb. 2. Inspeximus of letters patent of 20 EDWARD III granting to "
        "the abbot the manor and the rent of 1361 marks yearly. By K.\n"
        "Feb. 3. Presentation of John Luffe, chaplain, to the church of "
        "Kyngesdoune, in the diocese of Canterbury.\n"
    )
    assert _regnals(body) == [35, 35, 20]


def test_printed_year_of_head_reads_the_year_and_refuses_prose():
    head = "36 EDWARD HI.— PARTI. 1361. MEMBRANE 37."
    assert pc.printed_year_of_head(head, 0) == 1361
    assert pc.printed_year_of_head("36 EDWARD III granting the manor"
                                   " and the rent of 1361 marks", 0) is None
    assert pc.printed_year_of_head("36 EDWARD III.— PART I.", 0) is None


def test_a_reign_says_which_calendar_years_it_covers():
    assert reigns.covers_year("edw3", 1361) is True
    assert reigns.covers_year("edw3", 1247) is False
    assert reigns.covers_year("edw3", 1377) is True     # the year he died
    assert reigns.covers_year("ric2", 1377) is True     # and the year of his heir
    assert reigns.covers_year("nobody", 1361) is False


# A SPREAD IS NOT A CONTRADICTION, and this is the fourth cause of the 474.
#
# A Calendar head over a verso-and-recto spread names both regnal years it
# covers and prints ONE calendar year, which belongs to whichever half the
# page falls in: "34-35 EDWARD III. 167 1360." is 34 Edward III (= 1360) and
# 35 Edward III bound together. `_REGNAL_RE` wants a word boundary before the
# digits, so it reads the 35, `printed_year_of_head` reads the 1360, and the
# head looked like one that refutes itself when it agrees with itself exactly.
#
# Measured on the served corpus of 2026-09-29: 97 of 7,333 heads print a
# range and 32 of them were being refused -- 32 of 172, 18.6%. Found from the
# other end: of the 877 entries `etl.headrefusal` would have re-dated, exactly
# 9 disagreed with the year printed on their own head, and all 9 sat under a
# range head. With this predicate the figures are 789 re-dated and 789 of 789
# agreeing, and the 377 the printed span vouches for are unchanged.

def test_a_head_that_prints_a_range_of_regnal_years_still_governs():
    # 34 Edward III IS 1360, so this head agrees with itself; only the regex
    # reading the second half of the range made it look otherwise.
    assert _regnals(_body("34-35 EDWARD III. 167 1360. Membrane 6 — cont.")) \
        == [35, 35]


def test_the_range_reader_knows_an_en_dash_and_a_hyphen_apart_from_prose():
    assert pc.head_prints_a_range("34-35 EDWARD III. 1360.", 3)
    assert pc.head_prints_a_range("34–35 EDWARD III. 1360.", 3)
    assert pc.head_prints_a_range("7-8 RICHARD II. 283 1383.", 2)
    # a bare head is not a range, and neither is a membrane number before one
    assert not pc.head_prints_a_range("35 EDWARD III. 1361.", 0)
    assert not pc.head_prints_a_range("Membrane 44\n35 EDWARD III. 1361.", 12)


def test_the_first_half_of_a_range_is_judged_normally():
    """Only the SECOND half has a year it cannot claim. `_REGNAL_RE` never
    matches the first half of `34-35 EDWARD III` -- there is no king after the
    34 -- so nothing is silently exempted by this."""
    body = _body("34-35 EDWARD III. 167 1360. Membrane 6 — cont.")
    ats = [m.start() for m in pc._REGNAL_RE.finditer(body)]
    assert sum(pc.head_prints_a_range(body, a) for a in ats) == 1, (
        "exactly one head in this body is the tail of a range")
