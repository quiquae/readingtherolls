"""Every price chart's trend is in data/aalt/price_trends.json, scored on the sums the chart draws.

A chart whose trend is missing offers only "50 years" and "None" and opens on neither curve nor score; nothing fails,
the page just loses the line the owner asked for (24 November 2026: "generally, i prefer curves"). The file is written
by `scripts/price_models.py --write` from the ledgers the pages read, so a change to a ledger, a reader or a kind's
name leaves it behind unless it is written again: decision 6, a stale derived layer is invisible. Measured on 25
November 2026, the file was current: 25 of 25 kinds, each scored on the sums its page draws, and the ward chart's 844
sales. Rebuild it with `python3 scripts/price_models.py --db data/rolls_current.db --write`."""
import json
import os

import pytest

from scripts import confirmation_view as cv
from scripts import price_kind_pages as kp
from scripts import price_models as pm
from scripts import ward_marriage_prices as wmp
from scripts import ward_marriage_view as wv

PATH = os.path.join(os.path.dirname(wmp.OUT), "price_trends.json")
REBUILD = "rebuild data/aalt/price_trends.json: python3 scripts/price_models.py --db data/rolls_current.db --write"


@pytest.fixture(scope="module")
def trends():
    with open(PATH, encoding="utf-8") as fh:
        return json.load(fh)


def sums(scores):
    return (scores or {}).get("sums")


def test_every_kind_page_drawn_has_its_trend_scored_on_its_own_sums(trends):
    # The kind pages read the inventory, git-ignored and built only where the site is built; from 26 November to
    # 10 December this test failed in every other checkout for want of it.
    if not os.path.exists(kp.pe.CSV_OUT):
        pytest.skip("no inventory here: python3 scripts/prices_everything.py --db data/rolls_current.db builds it")
    series, drawn = wmp.load_series(), {}
    for kind, rs in kp.load().items():
        if kind in kp.OWN_PAGE:
            continue
        pts = kp.points(rs, kp.main_unit(rs), series)
        if len(pts) >= kp.MIN_N:
            drawn[kind] = sum(1 for q in pts if q["m"] > 0)
    got = trends["kinds"]
    assert drawn and set(drawn) == set(got), (sorted(set(drawn) ^ set(got)), REBUILD)
    wrong = {k: (sums(got[k]["scores"]), n) for k, n in drawn.items() if sums(got[k]["scores"]) != n}
    assert not wrong, (wrong, REBUILD)


def test_the_ward_charts_are_scored_on_the_sales_the_page_draws(trends):
    _, sales = wv.load()
    every = trends["every_ward"]
    assert sums(every["scores"]) == len(sales) == trends["ward"]["sales"], REBUILD
    assert set(every["reign"]) == {r["slug"] for r in sales}, REBUILD     # each dot's reign line


def test_the_fee_chart_is_scored_on_the_fees_the_page_draws(trends):
    _, fees = cv.load()
    assert sums(trends["every_fees"]["scores"]) == sum(1 for r in fees if r["y"] and r["m"]), REBUILD


def test_every_trend_carries_what_the_page_draws_it_with(trends):
    for name, t in [("every_ward", trends["every_ward"]), ("every_fees", trends["every_fees"]), *trends["kinds"].items()]:
        assert set(t["h"]) == {"m", "r", "w"} and all(h in pm.WIDTHS for h in t["h"].values()), name
        assert t["spans"] and all(len(s) == 4 and s[2] < s[3] for s in t["spans"]), name
        assert t["scores"] is None or t["scores"]["pick"] in pm.SIMPLEST_FIRST, name
