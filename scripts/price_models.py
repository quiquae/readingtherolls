#!/usr/bin/env python3
"""Which way of drawing a price's trend predicts best: bins, reigns, or a smooth curve.

The owner, 10 November 2026: "best models/trends? should we do every 50 years?
by reign? what are the best actual ways to model". Each candidate models the
log price of a ward's sale or a confirmation's fee, holding fixed what the
entry says (what was sold, to whom, the family's rank, the roll; for a fee, who
asked, for what, how many charters, a first regnal year). It is scored on
sales it was not fitted on: ten random folds, five times over, and ten folds of
whole calendar VOLUMES, because a volume's editor, scan and roll move its
prices together and a trend that only learns a volume's level has learnt
nothing. The smooth curve is a penalised cubic spline, its smoothness chosen
by generalised cross-validation; volume effects are shrunk the same way (a
random effect). numpy only: scipy will not load on this Mac. Read-only.

    .venv/bin/python scripts/price_models.py --db data/rolls_current.db
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import confirmation_view as cv  # noqa: E402
import ward_marriage_view as wv  # noqa: E402
from etl.db import connect  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRENDS = os.path.join(ROOT, "data", "aalt", "price_trends.json")
LAMS = [10.0 ** k for k in range(-5, 9)]
MUS = [0.3, 1.0, 3.0, 10.0, 30.0, 100.0]
TIME = {"none": {}, "bins of 50 years": {"cats": ["b50"]}, "bins of 25 years": {"cats": ["b25"]},
        "decades": {"cats": ["b10"]}, "reigns": {"cats": ["reign"]}, "a straight line": {"num": ["lin"]},
        "a line, broken at 1349": {"num": ["lin", "post"]}, "a smooth curve": {"spline": True},
        "a smooth curve + volumes": {"spline": True, "volume": True},
        "a curve smoothed by volumes": {"spline": True, "by_volume": True},
        "the same + volumes": {"spline": True, "volume": True, "by_volume": True},
        "reigns + volumes": {"cats": ["reign"], "volume": True}}


def onehot(values, levels):
    at = {v: i for i, v in enumerate(levels)}
    m = np.zeros((len(values), len(levels)))
    for r, v in enumerate(values):
        if v in at:
            m[r, at[v]] = 1.0
    return m


def build(rows, spec, ctx, fit):
    """The design matrix and each column's penalty: 0, a small ridge, or the
    names "lam" (the spline's knots) and "mu" (the volumes)."""
    cols, pen = [np.ones(len(rows))], [0.0]
    for c in spec["cats"]:
        vals = [r[c] for r in rows]
        if fit:
            ctx[c] = sorted(set(vals))
        m = onehot(vals, ctx[c])          # a level the fold never saw falls to the intercept
        cols += list(m.T)
        pen += [1e-3] * m.shape[1]
    for c in spec["num"]:
        cols.append(np.array([float(r[c]) for r in rows]))
        pen.append(0.0)
    if spec.get("spline"):
        x = np.array([r["x"] for r in rows])
        if fit:
            ctx["knots"] = np.quantile(x, np.linspace(0.04, 0.96, 18))
        cols += [x, x ** 2, x ** 3] + [np.clip(x - k, 0, None) ** 3 for k in ctx["knots"]]
        pen += [0.0, 0.0, 0.0] + ["lam"] * len(ctx["knots"])
    if spec.get("volume"):
        vals = [r["vol"] for r in rows]
        if fit:
            ctx["vol"] = sorted(set(vals))
        m = onehot(vals, ctx["vol"])      # an unseen volume gets the average volume
        cols += list(m.T)
        pen += ["mu"] * m.shape[1]
    return np.column_stack(cols), pen


def solve(x, y, pen, lam, mu):
    p = np.array([lam if q == "lam" else mu if q == "mu" else q for q in pen], dtype=float)
    a = x.T @ x + np.diag(p)
    return np.linalg.solve(a, x.T @ y), a


def by_volume(rows, spec, lams, mus):
    """The smoothness that predicts whole volumes best, by five folds of volumes.
    GCV assumes each sale is independent, and sales of one volume are not, so it
    picks the least smoothing on offer: the curve then learns volumes' levels."""
    err = {(lam, mu): 0.0 for lam in lams for mu in mus}
    for test in folds_by_volume(rows, 5, 7):
        held = set(test)
        ctx = {}
        x, pen = build([r for i, r in enumerate(rows) if i not in held], spec, ctx, True)
        y = np.array([r["ly"] for i, r in enumerate(rows) if i not in held])
        xt, _ = build([rows[i] for i in test], spec, ctx, False)
        yt = np.array([rows[i]["ly"] for i in test])
        for key in err:
            beta, _ = solve(x, y, pen, *key)
            err[key] += float(((yt - xt @ beta) ** 2).sum())
    return min(err, key=err.get)


def fit(rows, spec):
    ctx = {}
    x, pen = build(rows, spec, ctx, True)
    y = np.array([r["ly"] for r in rows])
    lams = spec.get("lams") or (LAMS if spec.get("spline") else [0.0])
    mus = spec.get("mus") or (MUS if spec.get("volume") else [0.0])
    if spec.get("by_volume"):
        lams, mus = map(lambda v: [v], by_volume(rows, spec, lams, mus))
    best = None
    for lam in lams:
        for mu in mus:
            beta, a = solve(x, y, pen, lam, mu)
            res = y - x @ beta
            df = float(np.trace(np.linalg.solve(a, x.T @ x)))
            g = len(y) * (res @ res) / (len(y) - df) ** 2
            if best is None or g < best[0]:
                best = (g, lam, mu, beta, df)
    return ctx, best


def predict(model, rows, spec):
    ctx, best = model
    x, _ = build(rows, spec, ctx, False)
    return x @ best[3]


def folds_random(n, k, seed):
    idx = list(range(n))
    random.Random(seed).shuffle(idx)
    return [idx[i::k] for i in range(k)]


def folds_by_volume(rows, k, seed):
    vols = sorted({r["vol"] for r in rows})
    random.Random(seed).shuffle(vols)
    fold = {v: i % k for i, v in enumerate(vols)}
    return [[i for i, r in enumerate(rows) if fold[r["vol"]] == f] for f in range(k)]


def score(rows, spec, foldsets):
    """Out-of-sample error of log price, pooled over every fold of every set."""
    err = []
    for folds in foldsets:
        for test in folds:
            held = set(test)
            model = fit([r for i, r in enumerate(rows) if i not in held], spec)
            err += list(np.array([rows[i]["ly"] for i in test]) - predict(model, [rows[i] for i in test], spec))
    e = np.array(err)
    return math.sqrt(float(np.mean(e ** 2))), float(np.mean(np.abs(e) <= math.log(2)))


def compare(name, rows, covariates):
    n = len(rows)
    var = float(np.var([r["ly"] for r in rows]))
    rand = [folds_random(n, 10, s) for s in range(1, 6)]
    vols = [folds_by_volume(rows, 10, s) for s in range(1, 4)]
    print(f"\n{name}: {n:,} prices in {len({r['vol'] for r in rows})} volumes, {min(r['y'] for r in rows)}-"
          f"{max(r['y'] for r in rows)}; log price variance {var:.2f}")
    print(f"  {'time drawn as':28s} {'random folds':>22s}   {'whole volumes held out':>24s}")
    print(f"  {'':28s} {'error':>7s} {'R2':>5s} {'within x2':>9s}   {'error':>7s} {'R2':>5s} {'within x2':>9s}")
    rows_out = {}
    plain = {"cats": ["b50"], "num": []}
    for label, t in [("bins of 50 years, nothing else", None)] + list(TIME.items()):
        spec = plain if t is None else {"cats": covariates[0] + t.get("cats", []), "num": covariates[1] + t.get("num", []),
                                        "spline": t.get("spline", False), "volume": t.get("volume", False),
                                        "by_volume": t.get("by_volume", False)}
        a, aw = score(rows, spec, rand)
        b, bw = score(rows, spec, vols)
        rows_out[label] = (a, b)
        print(f"  {label:28s} {a:7.3f} {1 - a * a / var:5.2f} {100 * aw:8.0f}%   {b:7.3f} {1 - b * b / var:5.2f} {100 * bw:8.0f}%")
    return rows_out


def curve(rows, covariates, years, base):
    """The fitted smooth curve's multiplier against `base`, other things equal."""
    spec = {"cats": covariates[0], "num": covariates[1], "spline": True, "volume": True, "by_volume": True}
    ctx, best = fit(rows, spec)
    y0, y1 = min(r["y"] for r in rows), max(r["y"] for r in rows)
    probe = [{**rows[0], "x": (y - y0) / (y1 - y0)} for y in [base] + years]
    f = predict((ctx, best), probe, spec)
    return [(y, math.exp(v - f[0])) for y, v in zip(years, f[1:])], best[1], best[2], best[4]


def bootstrap_curve(rows, covariates, years, base, boot=200, seed=1):
    """The like-for-like curve with a 90% band, from resampling whole volumes:
    a volume's sales move together, so resampling sales would draw the band too
    narrow. The smoothness is chosen once, on all the sales, and held fixed."""
    spec = {"cats": covariates[0], "num": covariates[1], "spline": True, "volume": True}
    _, best = fit(rows, {**spec, "by_volume": True})
    spec = {**spec, "lams": [best[1]], "mus": [best[2]]}
    y0, y1 = min(r["y"] for r in rows), max(r["y"] for r in rows)
    probe = [{**rows[0], "x": (y - y0) / (y1 - y0)} for y in [base] + years]

    def at(sample):
        f = predict(fit(sample, spec), probe, spec)
        return f[1:] - f[0]

    by = {}
    for r in rows:
        by.setdefault(r["vol"], []).append(r)
    vols, rng = sorted(by), random.Random(seed)
    draws = np.array([at([r for v in (rng.choice(vols) for _ in vols) for r in by[v]]) for _ in range(boot)])
    lo, hi = np.percentile(draws, [5, 95], axis=0)
    return {"base": base, "years": years, "mid": [round(math.exp(v), 3) for v in at(rows)],
            "lo": [round(math.exp(v), 3) for v in lo], "hi": [round(math.exp(v), 3) for v in hi],
            "sales": len(rows), "volumes": len(vols), "boot": boot, "lam": best[1], "mu": best[2]}


WIDTHS = [4, 6, 8, 10, 12, 15, 20, 25, 30, 40]
NEFF = wv.NEFF     # the page draws its curve only where the sums near a year weigh as much as this many at the year


def local_median(at, years, lv, h, chunk=256):
    """The Gaussian kernel's local median of log price at each year in `at`, as the page draws it: the least log price
    whose weight, counted from the cheapest, reaches half the total. NaN where the kernel's total weight is under NEFF
    (a sum at the year itself weighs 1), where the page draws no curve: a share of weight alone cannot tell a year among
    the sums from one in a gap, where every weight is small and alike. A median and not a mean, as every other line
    and table on the pages: one misread figure (a 3 read as 8 makes a sum 2.7 times itself) moves a mean of log price
    and seldom a median."""
    order = np.argsort(lv, kind="stable")
    ys, ls = np.asarray(years, float)[order], np.asarray(lv, float)[order]
    at = np.asarray(at, float)
    out = np.full(len(at), np.nan)
    for i in range(0, len(at), chunk):
        w = np.exp(-0.5 * ((at[i:i + chunk, None] - ys[None, :]) / h) ** 2)
        cum = np.cumsum(w, axis=1)
        tot = cum[:, -1]
        idx = np.argmax(cum >= tot[:, None] / 2, axis=1)
        out[i:i + chunk] = np.where(tot >= NEFF, ls[idx], np.nan)
    return out


def kernel_width(rows, key, k=10, seed=3):
    """The width, in years, of the Gaussian kernel whose local median of log price misses whole volumes it never saw
    least (the mean absolute error of log price, the sums' median standing where the curve is not drawn). The page
    draws this smoother over whatever dots the reader filters to, so it must be cheap and honest there."""
    sub = [r for r in rows if r.get(key)]
    yr = np.array([r["y"] for r in sub], dtype=float)
    lv = np.log([r[key] for r in sub])
    folds = folds_by_volume(sub, k, seed)
    err = {}
    for h in WIDTHS:
        e = 0.0
        for test in folds:
            if not test:
                continue
            mask = np.ones(len(sub), bool)
            mask[test] = False
            pred = local_median(yr[test], yr[mask], lv[mask], h)
            e += float(np.abs(np.where(np.isnan(pred), np.median(lv[mask]), pred) - lv[test]).sum())
        err[h] = e / len(sub)
    return min(err, key=err.get), {h: round(v, 4) for h, v in err.items()}


def every_trend(rows, spans):
    """What a scatter's trend lines need: the kernel's width for each measure, and
    each reign's name and dates. The page computes the lines for the dots shown."""
    width, cv = {}, {}
    for key in ("m", "r", "w"):
        width[key], cv[key] = kernel_width(rows, key)
    return {"h": width, "cv": cv, "spans": [[c, n, a, b] for c, (n, a, b) in spans.items()]}


SIMPLEST_FIRST = ("none", "b50", "reigns", "curve")     # the page's lines, the fewest things fitted first
DRAWN = 5                                                # a period's or a reign's median is drawn over this many sums


def medians_as_drawn(keys: list, values) -> dict:
    """{group: median} as the chart draws its 50-year and reign lines: only a group of DRAWN sums or more."""
    by = {}
    for k, v in zip(keys, values):
        by.setdefault(k, []).append(v)
    return {g: float(np.median(v)) for g, v in by.items() if len(v) >= DRAWN}


def time_scores(rows, key="m", k=10, seeds=(1, 2, 3)) -> dict:
    """How near each line a chart offers comes to whole volumes it never saw, each as the chart draws it: none (the
    sums' median), each 50 years' median and each reign's (of DRAWN sums or more), and the kernel's local median, its
    width chosen inside each training fold (so choosing it wins nothing); where a line is not drawn the sums' median
    stands. The error is the mean absolute error of log price, the loss a median minimises, so no line is judged by a
    rule its kind of estimate does not keep (squared error, scored on 23 November, put the median of a two-humped kind
    below no line at all); `miss` is its exponential, the typical factor by which a line misses a sum (a geometric
    mean). `se` is a line's standard error over the k folds of one repetition, averaged over the repetitions: they
    reuse the same sums, so more seeds steady the error and do not shrink its noise. `pick` is the simplest line within
    one standard error of the best (Breiman, Friedman, Olshen and Stone 1984; Hastie, Tibshirani and Friedman,
    Elements of Statistical Learning, 7.10). Rows need "y", "vol", "reign" and `key`. None where there are fewer
    volumes than folds: no fold could be held out whole and still leave a choice of width to its training."""
    sub = [r for r in rows if r.get(key)]
    if len({r["vol"] for r in sub}) < k:
        return None
    y = np.array([r["y"] for r in sub], float)
    lv = np.log([r[key] for r in sub])
    groups = {"b50": [r["y"] // 50 for r in sub], "reigns": [r["reign"] for r in sub]}
    errs, ses, widths = {m: [] for m in SIMPLEST_FIRST}, {m: [] for m in SIMPLEST_FIRST}, []
    for seed in seeds:
        fold = {m: [] for m in SIMPLEST_FIRST}
        for test in folds_by_volume(sub, k, seed):
            if not test:
                continue
            train = np.ones(len(sub), bool)
            train[test] = False
            tr = np.where(train)[0]
            mid = float(np.median(lv[tr]))
            fold["none"].append(float(np.mean(np.abs(lv[test] - mid))))
            for m, keys in groups.items():
                med = medians_as_drawn([keys[i] for i in tr], lv[tr])
                pred = np.array([med.get(keys[i], mid) for i in test])
                fold[m].append(float(np.mean(np.abs(lv[test] - pred))))
            h, _ = kernel_width([sub[i] for i in tr], key, k=5, seed=11)
            widths.append(h)
            pred = local_median(y[test], y[tr], lv[tr], h)
            fold["curve"].append(float(np.mean(np.abs(lv[test] - np.where(np.isnan(pred), mid, pred)))))
        for m, v in fold.items():
            errs[m] += v
            ses[m].append(float(np.std(v, ddof=1) / math.sqrt(len(v))))
    err = {m: float(np.mean(v)) for m, v in errs.items()}
    se = {m: float(np.mean(v)) for m, v in ses.items()}
    best = min(err, key=err.get)
    pick = next(m for m in SIMPLEST_FIRST if err[m] <= err[best] + se[best])
    return {"miss": {m: round(math.exp(e), 3) for m, e in err.items()}, "err": {m: round(e, 4) for m, e in err.items()},
            "se": {m: round(v, 4) for m, v in se.items()}, "best": best, "pick": pick,
            "width": max(set(widths), key=widths.count), "sums": len(sub),
            "volumes": len({r["vol"] for r in sub}), "folds": len(errs["none"])}


def reign_of_year(y: int, spans: dict) -> str:
    """The reign a year's middle falls in (a sum dated by its year alone)."""
    mid = y + 0.5
    return next((c for c, (_, a, b) in spans.items() if a <= mid < b), "")


def kind_trends(conn) -> dict:
    """Every kind page's chart: the kernel's width for each measure, the reigns, and each line's held-out score."""
    import price_kind_pages as kp
    import ward_marriage_prices as wmp
    spans, series, out = spans_of(conn), wmp.load_series(), {}
    for kind, rs in sorted(kp.load().items()):
        if kind in kp.OWN_PAGE:
            continue
        pts = kp.points(rs, kp.main_unit(rs), series)
        if len(pts) < kp.MIN_N:
            continue
        rows = [{"y": q["y"], "m": q["m"], "r": q["r"], "w": q["w"], "vol": q["v"],
                 "reign": reign_of_year(q["y"], spans)} for q in pts if q["m"] > 0]
        out[kind] = {**every_trend(rows, spans), "scores": time_scores(rows)}
        sc = out[kind]["scores"]
        if not sc:
            print(f"  {kind[:44]:44s} too few volumes to hold one out: no score, the page's default line", flush=True)
            continue
        print(f"  {kind[:44]:44s} {sc['sums']:6,} sums, {sc['volumes']:3} volumes: "
              + " ".join(f"{m} x{sc['miss'][m]:.3f}" for m in SIMPLEST_FIRST) + f"; drawn: {sc['pick']}", flush=True)
    return out


def spans_of(conn) -> dict:
    """Each reign's name and dates, as decimal years."""
    def dec(iso):
        y, m, d = (int(x) for x in iso[:10].split("-"))
        return round(y + ((m - 1) * 30.4 + d - 1) / 365.25, 3)
    return {code: (name, dec(a), dec(b)) for code, name, a, b in
            conn.execute("SELECT short_code, name, reign_start, reign_end FROM monarchs ORDER BY reign_start")}


def break_scan(rows, covariates, lo=1300, hi=1420):
    """Where a single step in a straight line fits best, and how big it is."""
    out = []
    y = np.array([r["ly"] for r in rows])
    for b in range(lo, hi + 1):
        for r in rows:
            r["post"] = float(r["y"] >= b)
        spec = {"cats": covariates[0], "num": covariates[1] + ["lin", "post"]}
        ctx, best = fit(rows, spec)
        res = y - predict((ctx, best), rows, spec)
        out.append((float(res @ res), b, math.exp(best[3][-1])))
    for r in rows:
        r["post"] = float(r["y"] >= 1349)
    return min(out), [o for o in out if o[0] <= min(out)[0] * 1.003]


def prepare(rows, reign):
    y0, y1 = min(r["y"] for r in rows), max(r["y"] for r in rows)
    for r in rows:
        r["ly"] = math.log(r["m"])
        r["x"] = (r["y"] - y0) / (y1 - y0)
        r["lin"] = (r["y"] - 1350) / 100
        r["post"] = float(r["y"] >= 1349)
        r["b50"], r["b25"], r["b10"] = (str(r["y"] // w * w) for w in (50, 25, 10))
        r["reign"] = reign(r)
        r["vol"] = r["slug"].rsplit("-", 1)[0]
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--write", action="store_true", help="also write the ward curve to data/aalt/price_trends.json")
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    _, sales = wv.load()
    slugs = [r["slug"] for r in sales]
    king = {}
    for i in range(0, len(slugs), 500):
        part = slugs[i:i + 500]
        king.update(conn.execute("SELECT e.slug, COALESCE(m.short_code, '') FROM entries e LEFT JOIN monarchs m"
                                 f" ON m.id = e.monarch_id WHERE e.slug IN ({','.join('?' * len(part))})", part).fetchall())
    sales = prepare(sales, lambda r: king.get(r["slug"], ""))
    for r in sales:
        r["ins"] = float(r["insured"] == "1")
    ward_cov = (["what", "grantee", "family_rank", "ward", "roll"], ["ins"])
    compare("Ward sales", sales, ward_cov)
    pts, lam, mu, df = curve(sales, ward_cov, [1240, 1280, 1320, 1340, 1348, 1352, 1360, 1380, 1400, 1420, 1450, 1470], 1300)
    print(f"  the curve, as a multiple of 1300's price (lam {lam:g}, volumes mu {mu:g}, {df:.0f} effective parameters): "
          + ", ".join(f"{y} x{v:.2f}" for y, v in pts))
    (sse, b, step), near = break_scan(sales, ward_cov)
    print(f"  one step in a line fits best at {b} (x{step:.2f} after it); within 0.3% of that fit: {near[0][1]}-{near[-1][1]}")
    written = {}
    if args.write:
        written["ward"] = bootstrap_curve(sales, ward_cov, list(range(1240, 1481, 5)), 1300)
        written["every_ward"] = {**every_trend(sales, spans_of(conn)), "reign": {r["slug"]: r["reign"] for r in sales},
                                 "scores": time_scores(sales)}

    _, fees = cv.load()
    fees = prepare([r for r in fees if r["y"]], lambda r: r["king"])
    for r in fees:
        r["first"] = float(r["first_year"] == "1")
        r["docs"] = math.log1p(int(r["documents"] or 0))
    conf_cov = (["grantee_type", "what", "roll"], ["first", "docs"])
    compare("Confirmation fees", fees, conf_cov)
    pts, lam, mu, df = curve(fees, conf_cov, [1300, 1330, 1360, 1390, 1400, 1413, 1415, 1425, 1450, 1470], 1350)
    print(f"  the curve, as a multiple of 1350's fee (lam {lam:g}, volumes mu {mu:g}, {df:.0f} effective parameters): "
          + ", ".join(f"{y} x{v:.2f}" for y, v in pts))
    if args.write:
        for r in fees:
            r["r"] = float(r["marks_1300"]) if r["marks_1300"] else None
        written["every_fees"] = {**every_trend(fees, spans_of(conn)), "scores": time_scores(fees)}
        print("\nEach kind page's lines, scored on whole volumes held out (the typical miss, a factor; drawn: the"
              " one-standard-error rule's):")
        written["kinds"] = kind_trends(conn)
        with open(TRENDS, "w", encoding="utf-8") as fh:
            json.dump(written, fh, indent=1)
        print(f"\n-> {os.path.relpath(TRENDS, ROOT)}: " + ", ".join(written))


if __name__ == "__main__":
    main()
