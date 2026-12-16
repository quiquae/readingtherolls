"""The whole-corpus memo on /viz never answers a filtered request.

web.db.memo_whole_corpus states the contract in its own docstring: "Callers
must have established there are no bound parameters before calling: the key
cannot see them, so passing one would serve one reader's answer to the
next." /viz is now a caller, because unfiltered it aggregates 584,660
entries five ways for an answer identical for every reader until the corpus
changes.

This is the test for the way that goes wrong. It is not about speed -- a
cache that is slow is a disappointment and a cache that is wrong is a lie
about the corpus, and only the second is worth a test.
"""
import re

import pytest


def _n(markup: str):
    """The totals the page states, so two answers can be compared."""
    return re.findall(r'"n"\s*:\s*(\d+)', markup)[:40]


def test_a_filtered_viz_does_not_get_the_whole_corpus(client):
    whole = client.get("/viz")
    assert whole.status_code == 200
    one_king = client.get("/viz?king=edw1")
    assert one_king.status_code == 200
    assert _n(whole.text) != _n(one_king.text), (
        "/viz?king=edw1 returned the same numbers as the unfiltered page:"
        " the memo is answering a filtered request with the whole corpus")


def test_the_unfiltered_page_is_stable(client):
    """Same question, same answer -- the cache may not change what is said."""
    a, b = client.get("/viz"), client.get("/viz")
    assert a.status_code == b.status_code == 200
    assert _n(a.text) == _n(b.text)


def test_each_granularity_is_its_own_answer(client):
    """`gran` is in the key. If it were not, the first reader's granularity
    would be served to everyone until the corpus changed."""
    year = client.get("/viz?gran=year")
    decade = client.get("/viz?gran=decade")
    assert year.status_code == decade.status_code == 200
    assert _n(year.text) != _n(decade.text), (
        "year and decade returned the same series: `gran` has fallen out of"
        " the cache key")


@pytest.mark.parametrize("q", ["/viz?date_from=1300", "/viz?roll=patent",
                               "/viz?q=abbot"])
def test_no_filter_shape_reaches_the_cache(client, q):
    """Every filter the route can carry, not only the one that was tried."""
    whole = _n(client.get("/viz").text)
    got = client.get(q)
    assert got.status_code == 200
    assert _n(got.text) != whole, f"{q} was answered with the whole corpus"
