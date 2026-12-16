"""The ward page's like-for-like curve holds fixed what was sold, and its band covers its line.

`bootstrap_curve` draws the ward page's "like for like" chart: the price against 1300's with what was sold held fixed,
its band from resampling whole volumes. Measured on 24 November 2026 (a coverage run of the price tests), no test ran
it. Its claim is the reason the chart exists: a market that sells dearer things later is no rise in price. Asked here
of two made-up markets of 40 volumes: one where only the mix moves from the cheap kind to the dear one (four times the
price), and one where every price doubles in a century."""
import math
import random
import statistics

from scripts import price_models as pm


def market(per_century: float, seed: int = 5) -> list:
    rng, rows = random.Random(seed), []
    for v in range(40):                                  # a volume covers five years, as a calendar does a few
        vol = math.exp(rng.gauss(0, 0.1))
        for i in range(50):
            y = 1280 + 5 * v + rng.randrange(5)
            dear = rng.random() < (y - 1280) / 200       # the dear kind's share rises from none to all
            m = (200 if dear else 50) * per_century ** ((y - 1300) / 100) * vol * math.exp(rng.gauss(0, 0.3))
            rows.append({"m": m, "y": y, "slug": f"v{v:02d}-{i:03d}", "what": "dear" if dear else "cheap"})
    return pm.prepare(rows, lambda r: "")


def at(rows, year):
    return statistics.median(r["m"] for r in rows if abs(r["y"] - year) <= 10)


def test_a_market_that_sells_dearer_things_later_shows_no_rise():
    rows = market(1.0)
    assert at(rows, 1400) / at(rows, 1300) > 2.5                  # the mix alone: a median rises
    got = pm.bootstrap_curve(rows, (["what"], []), [1350, 1400, 1450], 1300, boot=30)
    assert all(abs(v - 1) < 0.12 for v in got["mid"]), got["mid"]        # held fixed: 1.02, 1.02, 1.05


def test_a_price_that_doubles_in_a_century_is_drawn_doubling():
    got = pm.bootstrap_curve(market(2.0), (["what"], []), [1350, 1400, 1450], 1300, boot=30)
    truth = (2 ** 0.5, 2.0, 2 ** 1.5)
    assert all(abs(m / t - 1) < 0.12 for m, t in zip(got["mid"], truth)), got["mid"]      # 1.44, 2.03, 2.97


def test_the_band_holds_the_line_and_says_what_it_resampled():
    got = pm.bootstrap_curve(market(2.0), (["what"], []), [1350, 1400, 1450], 1300, boot=30)
    assert all(lo <= mid <= hi and lo < hi for lo, mid, hi in zip(got["lo"], got["mid"], got["hi"]))
    assert (got["volumes"], got["sales"], got["boot"], got["base"]) == (40, 2000, 30, 1300)
