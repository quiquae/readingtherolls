"""A price chart opens on the line that predicts calendar volumes it never saw, and on none where none does.

The owner, 23 November 2026: "are 50-year lines good? whats the standard stats work". Scored on whole volumes held out,
the 25 kinds' lines explained little: for gifts and alms every line did worse than the sums' median. So each chart's
lines (one median, 50 years' medians, each reign's, a kernel curve) are scored as drawn, and the chart opens on the
simplest within one standard error of the best (Breiman and others 1984; Hastie, Tibshirani and Friedman 7.10).

Scored first by squared error, the median of a two-humped kind (a commission's fee) came out far below no line at all,
because squared error rewards a mean and every line drawn is a median. So the curve is a local median too, every line is
judged by its absolute error of log price (the loss a median keeps), and the page's own script must draw the curve the
score was given for.

The owner, 24 November 2026: "the 50-year thing is arbitrary --> generally, i prefer curves". So every chart with a
curve opens on it, and the score became the note's evidence: whether any line comes nearer volumes it never saw than
one median by more than the noise, and whether the curve comes as near as the nearest."""
import json
import math
import random
import shutil
import subprocess

import numpy as np
import pytest

from scripts import price_models as pm
from scripts import ward_marriage_view as wv


def rows(effect: float, n: int = 600, seed: int = 5) -> list:
    """Sums in 30 volumes from 1250 to 1450, a step of `effect` (log scale) at 1350, and noise."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        y = 1250 + (i * 7) % 200
        out.append({"y": y, "m": 2.718281828 ** ((effect if y >= 1350 else 0.0) + rng.gauss(0, 1)),
                    "vol": f"v{i % 30}", "reign": "a" if y < 1350 else "b"})
    return out


def test_a_change_the_volumes_share_is_drawn():
    # A step of 2 in log price, noise of 1: one median misses by e^1.17, a line that knows the step by e^0.80.
    sc = pm.time_scores(rows(2.0), seeds=(1,))
    assert sc["pick"] != "none" and sc["err"]["none"] - sc["err"][sc["pick"]] > 0.25
    assert sc["miss"]["none"] == pytest.approx(math.exp(sc["err"]["none"]), rel=1e-3)


def test_a_sharp_change_is_drawn_by_a_narrow_curve():
    # The step at 1350 is best followed by a narrow kernel, its width chosen inside each fold.
    assert pm.time_scores(rows(2.0), seeds=(1,))["width"] < 20


def test_a_median_is_drawn_over_five_sums_or_more():
    assert pm.medians_as_drawn(["a"] * 5 + ["b"] * 4, [1.0] * 5 + [9.0] * 4) == {"a": 1.0}


def test_noise_draws_no_line():
    sc = pm.time_scores(rows(0.0), seeds=(1,))
    assert sc["pick"] == "none"


def test_the_simplest_line_within_one_standard_error_is_drawn():
    sc = pm.time_scores(rows(2.0), seeds=(1, 2))
    best = min(sc["err"], key=sc["err"].get)
    simpler = pm.SIMPLEST_FIRST[:pm.SIMPLEST_FIRST.index(sc["pick"])]
    assert sc["err"][sc["pick"]] <= sc["err"][best] + sc["se"][best]
    assert all(sc["err"][m] > sc["err"][best] + sc["se"][best] for m in simpler)


def test_too_few_volumes_to_hold_out_score_nothing():
    # Three volumes cannot fill ten folds, nor leave a fold's training enough to choose a width: no score, so the
    # chart opens on its curve with no note.
    few = [dict(r, vol=f"v{i % 3}") for i, r in enumerate(rows(1.0, n=90))]
    assert pm.time_scores(few) is None
    assert wv.opening_line({"h": {"m": 15}, "scores": None}, "b50") == "curve" and wv.line_note({"scores": None}) == ""


def test_the_same_repetition_three_times_is_no_surer_than_once():
    # The seeds reuse the same sums, so a line's noise is one repetition's, over its k folds: pooled over the
    # repetitions it would shrink by the root of their number for nothing.
    assert pm.time_scores(rows(0.5), seeds=(1, 1, 1))["se"] == pm.time_scores(rows(0.5), seeds=(1,))["se"]


def test_every_line_is_judged_by_its_absolute_error():
    # Nine sums in ten at 1 mark, the tenth at e^2 or e^-2: every line draws 1 mark and misses by 0.2 of log price on
    # average, where squared error would say 0.4 and judge a median by a mean's rule.
    out = []
    for i in range(600):
        y = 1250 + (i * 7) % 200
        lv = 0.0 if i % 10 else (2.0 if (i // 10) % 2 == 0 else -2.0)
        out.append({"y": y, "m": math.exp(lv), "vol": f"v{i % 30}", "reign": "a" if y < 1350 else "b"})
    err = pm.time_scores(out, seeds=(1,))["err"]
    assert all(err[m] == pytest.approx(0.2, abs=1e-4) for m in pm.SIMPLEST_FIRST), err


def test_a_line_not_drawn_is_scored_as_the_median_that_stands_for_it():
    # Three dear sums in a gap where the curve is not drawn count against it as against one median: a curve scored
    # only where it is drawn would pass over the sums it cannot reach.
    years = list(range(1250, 1330)) * 4 + list(range(1372, 1450)) * 4
    out = [{"y": y, "m": 1.0, "vol": f"v{i % 30}", "reign": "a"} for i, y in enumerate(years)]
    out += [{"y": 1350, "m": math.exp(3.0), "vol": "v0", "reign": "a"} for _ in range(3)]
    sc = pm.time_scores(out, seeds=(1,))
    assert sc["err"]["curve"] == sc["err"]["none"] > 0


def test_the_width_is_chosen_by_the_error_a_median_keeps():
    # On pure noise of spread 1 a local median misses by about 0.8 of log price (E|N(0,1)| and the median's own
    # wobble), where squared error would say about 1.0.
    _, cv = pm.kernel_width(rows(0.0), "m")
    assert all(0.75 < v < 0.92 for v in cv.values()), cv


def test_a_sum_dated_by_its_year_sits_in_the_reign_its_middle_falls_in():
    spans = {"edw1": ("Edward I", 1272.88, 1307.52), "edw2": ("Edward II", 1307.52, 1327.07)}
    assert pm.reign_of_year(1307, spans) == "edw1"     # 1307.5 is before 8 July
    assert pm.reign_of_year(1308, spans) == "edw2"
    assert pm.reign_of_year(1200, spans) == ""
    assert pm.reign_of_year(1307, {"a": ("A", 1300.0, 1307.3), "b": ("B", 1307.3, 1320.0)}) == "b"   # its middle


def test_the_curve_is_a_median_a_misread_sum_does_not_move():
    years = np.array([1300.0] * 9 + [1301.0])
    lv = np.log([10.0] * 9 + [10.0 ** 4])                  # one sum read with three figures too many
    med = pm.local_median([1300.5], years, lv, 6)[0]
    mean = float(np.average(lv, weights=np.exp(-0.5 * ((1300.5 - years) / 6) ** 2)))
    assert med == pytest.approx(math.log(10.0)) and math.exp(mean) > 1.9 * 10.0      # the mean nearly doubles


def test_the_curve_is_the_least_price_whose_weight_reaches_half():
    rng = random.Random(3)
    years = np.array([rng.uniform(1250, 1450) for _ in range(300)])
    lv = np.array([rng.gauss(3, 1.5) for _ in range(300)])
    at = np.arange(1252.0, 1450.0, 7.0)
    got = pm.local_median(at, years, lv, 10)
    for a, g in zip(at, got):
        w = np.exp(-0.5 * ((a - years) / 10) ** 2)
        order = np.argsort(lv)
        cum = np.cumsum(w[order])
        assert g == lv[order][np.searchsorted(cum, cum[-1] / 2)]


def test_no_curve_where_its_kernel_holds_under_four_sums():
    years = np.array([1250.0] * 40 + [1450.0] * 3)
    lv = np.zeros(43)
    got = pm.local_median([1250.0, 1450.0, 1350.0], years, lv, 4)
    assert not math.isnan(got[0]) and math.isnan(got[1]) and math.isnan(got[2])


def _engine() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("no JavaScript engine on this machine")
    return node


def test_the_page_draws_the_curve_the_score_was_given_for(tmp_path):
    """The page's own script (wv.SCRIPT's smooth) against local_median, at every year the page draws."""
    js = wv.SCRIPT
    body = js[js.index("  function rng(seed)"):js.index("  function draw()")]
    rng = random.Random(7)
    ps = [{"y": rng.choice(list(range(1250, 1330)) + list(range(1372, 1450))), "v": f"v{rng.randrange(12)}",
           "m": math.exp(rng.gauss(2, 1.2))} for _ in range(400)]
    ps += [{"y": 1350, "v": "v99", "m": 7.0},                       # one sum alone in the gap: no curve there
           {"y": 1250, "v": "v0", "m": 3.0}, {"y": 1449, "v": "v1", "m": 5.0}]
    h, fewer = 6, ps[:200]                                     # then another choice of dots: drawn afresh, not kept
    prog = ("const D = {trend: {h: {m: " + str(h) + "}, boot: 20, neff: " + str(wv.NEFF) + "}};\n"
            "let key = 'm', pick = 'all'; const kinds = new Set(['a']);\n" + body
            + "\nconst out = smooth(" + json.dumps(ps) + ");\npick = 'b';\nconst two = smooth(" + json.dumps(fewer)
            + ");\nconst q3 = o => o.map(q => [q.g, Math.log(q.m), q.ok]);\n"
            "console.log(JSON.stringify([q3(out), q3(two)]));\n")
    path = tmp_path / "smooth_probe.js"
    path.write_text(prog, encoding="utf-8")
    res, res2 = json.loads(subprocess.run([_engine(), str(path)], capture_output=True, text=True, check=True).stdout)
    assert len(res) == 100 and sum(not ok for _, _, ok in res) >= 5     # 1250 to 1448, with the gap undrawn
    for dots, drawn in ((ps, res), (fewer, res2)):
        years = np.array([p["y"] for p in dots], float)
        want = pm.local_median([g for g, _, _ in drawn], years, np.log([p["m"] for p in dots]), h)
        for (g, got, ok), w in zip(drawn, want):
            assert ok == (not math.isnan(w)), g
            if ok:
                assert got == pytest.approx(w, rel=1e-12, abs=1e-12), g


def scores(pick, best, miss, se=0.05):
    return {"pick": pick, "best": best, "miss": miss, "err": {m: math.log(v) for m, v in miss.items()},
            "se": {m: se for m in miss}}


def test_a_chart_opens_on_the_curve_wherever_it_has_one():
    # The owner, 24 November 2026: "the 50-year thing is arbitrary --> generally, i prefer curves". The score no
    # longer chooses the line drawn first; it is the note's evidence for how far the curve can be read.
    for pick in ("none", "b50", "reigns", "curve"):
        assert wv.opening_line({"h": {"m": 15}, "scores": scores(pick, "curve", {"none": 3, "b50": 3,
                                                                                  "reigns": 3, "curve": 3})}, "b50") == "curve"
    assert wv.opening_line({"h": {"m": 15}}, "b50") == "curve"         # a curve with no score yet is still the curve
    assert wv.opening_line(None, "b50") == "b50"                       # no curve offered: the page's own default


def test_the_note_says_how_far_the_curve_can_be_read():
    flat = {"scores": scores("none", "b50", {"none": 2.41, "b50": 2.39, "reigns": 2.50, "curve": 2.45})}
    note = wv.line_note(flat)
    assert note.startswith('<p class="muted small" id="why-line">The curve is drawn, but')
    assert "no line comes nearer these sums than one median of them all by more than the noise" in note
    assert "one median 2.41, 50 years' medians 2.39, reigns' medians 2.50, the curve 2.45" in note
    # The ward sales: the curve misses least.
    ward = {"scores": scores("b50", "curve", {"none": 3.79, "b50": 3.71, "reigns": 3.65, "curve": 3.61})}
    assert "The curve is drawn: on calendar volumes held out it comes as near these sums as any line" in wv.line_note(ward)
    # A kind where each reign's median comes nearer than the curve by more than the noise says so.
    reigns = {"scores": scores("reigns", "reigns", {"none": 6.6, "b50": 5.3, "reigns": 4.0, "curve": 5.0}, se=0.05)}
    assert "each reign's median came nearer these sums by more than the noise" in wv.line_note(reigns)
    assert wv.line_note(None) == "" and wv.line_note({"scores": None}) == ""
    assert wv.line_note({"scores": {"pick": "none", "r2": {}}}) == ""       # a score of the old kind says nothing
