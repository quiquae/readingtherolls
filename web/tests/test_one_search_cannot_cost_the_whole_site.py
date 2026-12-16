"""An "or" search unions the corpus once per word, and nothing bounded it.

On 25 September a scrape took readingtherolls.com down, and it was not the
number of requests: it was the cost of each one. The queries were

    /search?q=lenti+OR+jusuc+OR+colo+OR+bali+OR+ries+OR+navib

six full-text lookups over 584,660 entries, unioned and ranked, timed at 5
to 7 seconds WARM in the deploy log. Two workers on a 2-core box do nothing
else while that runs. Both origins went down, the laptop at load 189.

`querylex.OR_TERM_CAP` bounds it. The discrimination that matters is that
this applies to OR and NOT to AND: an intersection gets CHEAPER with every
word, so a reader typing six words into the box is asking for something easy
and must not be punished for it.

The words over the cap are dropped and declared, never silently, because
this parser's contract is that it is total and never raises -- and a search
that quietly returns fewer results than asked for is worse than one that
says so.
"""
from __future__ import annotations

import pytest

from web.querylex import OR_TERM_CAP, explain, fts_match, parse

SCRAPE = "lenti OR jusuc OR colo OR bali OR ries OR navib"


def test_the_query_that_took_the_site_down_is_bounded():
    pq = parse(SCRAPE)
    assert pq.or_join, "the parser no longer reads OR, so nothing is unioned"
    assert len(pq.terms) == OR_TERM_CAP, (
        f"{len(pq.terms)} terms survived a cap of {OR_TERM_CAP}")
    assert pq.or_trimmed == 2
    assert fts_match(pq).count(" OR ") == OR_TERM_CAP - 1


def test_an_and_search_is_never_trimmed():
    """The whole point. AND is an intersection: every extra word makes it
    cheaper and narrower, which is exactly what a researcher wants."""
    pq = parse("wool cloth pardon westminster grant licence staple")
    assert not pq.or_join
    assert pq.or_trimmed == 0
    assert len(pq.terms) == 7, "an ordinary multi-word search was cut"
    assert " OR " not in (fts_match(pq) or "")


def test_an_ordinary_or_search_is_untouched():
    for q in ("wool OR cloth", "pardon OR licence OR grant"):
        pq = parse(q)
        assert pq.or_trimmed == 0, f"{q!r} was trimmed and should not be"


def test_the_reader_is_told_what_was_dropped():
    """Silently returning fewer results than asked for would be the worse
    failure, and this site already renders these bullets under the box."""
    bits = explain(parse(SCRAPE), mode="auto", whole_word=False)
    said = " ".join(bits).lower()
    assert f"first {OR_TERM_CAP} words" in said, (
        f"the explanation does not mention the cap: {bits}")
    assert "2 left out" in said
    # and it stays SHORT: these bits are joined into one sentence under the
    # search box, and the house rule is that interface text does not explain
    # itself at length. The reason lives in the code and the docs.
    cap_bit = next(b for b in bits if "left out" in b)
    assert len(cap_bit) <= 45, (
        f"the cap note is {len(cap_bit)} characters and reads like a comment:"
        f" {cap_bit!r}")


def test_nothing_is_said_when_nothing_was_dropped():
    bits = explain(parse("wool OR cloth"), mode="auto", whole_word=False)
    assert "left out" not in " ".join(bits).lower()


def test_the_cap_is_generous_enough_to_be_invisible_to_a_reader():
    """A bound set too tight is a feature removed. Four is past what a
    person writes and short of what fell over."""
    assert 3 <= OR_TERM_CAP <= 6, (
        f"OR_TERM_CAP is {OR_TERM_CAP}; below 3 it will bite real searches,"
        " above 6 it does not bound the cost that took the site down")


@pytest.mark.parametrize("q", [
    "", "   ", "OR", "OR OR OR", '"safe conduct" OR pardon',
    "a OR b OR c OR d OR e OR f OR g OR h OR i OR j OR k OR l",
])
def test_the_parser_is_still_total(q):
    """It must never raise, whatever it is handed. That contract predates
    the cap and the cap must not break it."""
    pq = parse(q)
    fts_match(pq)
    explain(pq, mode="auto", whole_word=False)
    assert len(pq.terms) <= OR_TERM_CAP or not pq.or_join
