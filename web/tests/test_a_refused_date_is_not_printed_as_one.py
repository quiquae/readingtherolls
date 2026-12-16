"""There is no 38th of August, so the site must not offer one as a link.

/year/1305 listed "Aug. 38", "Sept. 31", "May 33" and "Nov. 38" among its
entries. The date parser had already refused every one of them -- that is
why `entries.entry_date` is null for them -- and the page fell back to
printing `raw_date_text`, which put a misread page number in the slot
every other row fills with a resolved date.

The fallback itself is right: the roll's own words beat a blank. What was
wrong is that they were printed as though the site believed them.
"""
from __future__ import annotations

import pytest

from web.textfmt import printed_date


@pytest.mark.parametrize("bad", ["Aug. 38", "Sept. 31", "May 33", "Nov. 38",
                                 "Jan. 47", "December 99", "Feb 32"])
def test_a_day_that_cannot_exist_is_refused(bad):
    assert printed_date(bad) is None


@pytest.mark.parametrize("ok", ["Aug. 3", "Sept. 31".replace("31", "30"),
                                "1 May", "May 33".replace("33", "3"),
                                "12 November 1305", "Feb. 29", "Dec. 31"])
def test_a_day_that_could_exist_is_passed_through_untouched(ok):
    assert printed_date(ok) == ok.strip()


def test_it_refuses_and_does_not_repair():
    """Nothing here guesses what "Aug. 38" was meant to be. It says only
    that it is not a date, and the caller falls back to the year."""
    assert printed_date("Aug. 38") is None
    assert printed_date("Aug. 8") == "Aug. 8"


def test_a_string_with_no_month_is_refused():
    """CHANGED DELIBERATELY, later the same day. This first read "is left
    alone" and asserted that `m. 38` and `38 Edward III` pass through, on the
    reasoning that the rule should not swallow a membrane number. That was
    backwards: a membrane number in the DATE slot is exactly what should not
    be printed there, and /year/1305 then turned out to be a hundred
    consecutive links reading "Anno 34 Edw. 1." for the same reason. The
    only caller is `entry_line`'s date, so anything that is not a date is
    refused and the row falls back to the year or to "Undated"."""
    assert printed_date("m. 38") is None
    assert printed_date("38 Edward III") is None


def test_nothing_in_nothing_out():
    assert printed_date("") is None
    assert printed_date(None) is None
    assert printed_date("   ") is None


def test_the_year_page_prints_no_impossible_day(client):
    """End to end, against whatever the fixture corpus holds."""
    import re
    r = client.get("/year/1305")
    if r.status_code != 200:
        pytest.skip("no /year/1305 in the fixture corpus")
    days = re.findall(
        r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.?\s*(\d{1,2})\b",
        r.text)
    assert [d for d in days if not 1 <= int(d) <= 31] == []


def test_the_year_page_still_shows_its_year_and_not_undated(client):
    """Moving the refusal into the shared macro nearly cost this: with no
    fallback the row read "Undated" on a page whose whole subject is 1305.
    The first version of the test above passed anyway, because "Undated"
    contains no impossible day either."""
    import re
    r = client.get("/year/1305")
    if r.status_code != 200:
        pytest.skip("no /year/1305 in the fixture corpus")
    body = r.text
    # every entry link reads as a date or as the year, never as "Undated"
    links = re.findall(r'href="/entry/[^"]*"[^>]*>([^<]{0,40})</a>', body)
    assert "Undated" not in [t.strip() for t in links]


# ---------------------------------------------------------------------------
# a regnal heading is not a date either, and there are more of those

@pytest.mark.parametrize("heading", [
    "Anno 34° Edw. 1.",
    "ESCAET' DE ANNO PRIMO EDWARDI TERCIJ.",
    "Efcaet\" de anno quadragefae primo Edw, IIT.",
    "Anno 31° Edw. i. 4",
    "n.d.",
])
def test_a_regnal_heading_is_refused(heading):
    """/year/1305 printed about a hundred consecutive links all reading
    "Anno 34 Edw. 1." -- identical, Latin, and telling a reader on a page
    titled 1305 only the year they already had. 21,062 of the 32,998
    fragments printed in a date slot name no month at all."""
    assert printed_date(heading) is None


def test_a_resolved_date_passes_straight_through():
    """Callers hand this either the roll's words or entries.entry_date, and
    an ISO date has no month NAME. Refusing it worked only because every
    caller happened to fall back to entry_date next, which is a fragile
    reason for a real date to survive."""
    assert printed_date("1305-08-03") == "1305-08-03"
    assert printed_date("1305-08") == "1305-08"
    assert printed_date("1305") == "1305"          # /year's own fallback


def test_the_roll_s_own_day_and_month_still_print():
    assert printed_date("Oct. 29.") == "Oct. 29."
    assert printed_date("12 November 1305") == "12 November 1305"
