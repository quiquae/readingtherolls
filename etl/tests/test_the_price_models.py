"""`scripts/price_models.py`, which scores ways of drawing a price's trend.

A volume's sales move together (one editor, one scan, one roll), so a fold
that splits a volume lets a model learn that volume's level and call it a
trend; and a level a fold never saw must fall to the average, not to a guess."""
import math

import numpy as np

from scripts import price_models as pm


def rows(n=120, vols=12):
    out = []
    for i in range(n):
        y = 1250 + (i * 7) % 230
        out.append({"y": y, "ly": math.log(10 + i % 13), "x": (y - 1250) / 230, "vol": f"v{i % vols}",
                    "what": "ab"[i % 2], "lin": (y - 1350) / 100, "post": float(y >= 1349)})
    return out


def test_a_volume_is_never_split_across_folds():
    rs = rows()
    folds = pm.folds_by_volume(rs, 5, 3)
    home = {}
    for f, idx in enumerate(folds):
        for i in idx:
            assert home.setdefault(rs[i]["vol"], f) == f
    assert sorted(i for idx in folds for i in idx) == list(range(len(rs)))


def test_a_level_a_fold_never_saw_falls_to_the_average():
    rs = rows()
    spec = {"cats": ["what"], "num": []}
    model = pm.fit(rs, spec)
    new = [{**rs[0], "what": "c"}]
    mean = float(np.mean([r["ly"] for r in rs]))
    assert abs(pm.predict(model, new, spec)[0] - mean) < 0.05


def test_the_smoothness_is_chosen_from_the_grid_by_whole_volumes():
    rs = rows()
    spec = {"cats": [], "num": [], "spline": True, "by_volume": True}
    _, best = pm.fit(rs, spec)
    assert best[1] in pm.LAMS


def test_the_kernel_is_narrower_for_a_step_than_for_noise():
    """The scatter's curve is a kernel's local median, its width chosen by holding out volumes:
    a price that jumps gets a narrower kernel than one that only wobbles, and the curve drawn
    at that width keeps the jump. The width itself is no bound: a median keeps a step sharp
    where a mean blurs it, and on this step 4, 6 and 8 years score within 0.001 of one
    another (8 chosen since the median came in, 24 November)."""
    rng = np.random.default_rng(1)
    flat, step = [], []
    for i in range(400):
        y = 1250 + (i * 37) % 200
        base = {"y": y, "vol": f"v{i % 40}"}
        flat.append({**base, "m": math.exp(3 + rng.normal(0, 0.8))})
        step.append({**base, "m": math.exp((0.5 if y < 1350 else 4.0) + rng.normal(0, 0.2))})
    h_flat, _ = pm.kernel_width(flat, "m")
    h_step, _ = pm.kernel_width(step, "m")
    assert h_step < h_flat and h_flat >= 20
    years = np.array([r["y"] for r in step], float)
    before, after = pm.local_median(np.array([1345.0, 1355.0]), years, np.log([r["m"] for r in step]), h_step)
    assert abs(before - 0.5) < 0.2 and abs(after - 4.0) < 0.2      # five years either side: each level
