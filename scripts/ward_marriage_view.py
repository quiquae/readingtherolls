#!/usr/bin/env python3
"""The price of a person, as one page: every sale, by what was sold, to whom, of what rank.

Reads data/aalt/ward_marriage_prices.csv (scripts/ward_marriage_prices.py) and the
MeasuringWorth cache that script fetches; writes one self-contained HTML file.
Not published: the default is the owner's local docs folder.

    python3 scripts/ward_marriage_view.py
    python3 scripts/ward_marriage_view.py --out /tmp/price.html
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import html
import json
import math
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import price_maps as pm  # noqa: E402
import ward_marriage_prices as wmp  # noqa: E402

OUT = os.path.join(os.environ.get("ROLLS_NOTES_DIR", "data/notes"), "price-of-a-person.html")
SITE = "https://readingtherolls.com/entry/"
ROLL = {"fine": "Fine Rolls", "patent": "Patent Rolls", "close": "Close Rolls", "charter": "Charter Rolls"}
WHAT = {"marriage": "Marriage alone", "both": "Wardship and marriage", "wardship": "Wardship alone"}
GRANTEE = {"mother": "The ward's mother", "ward": "The heir (own marriage)", "kin": "Other kin",
           "widow": "Another family's widow", "royal": "The king's family", "king": "The king", "crown_servant": "Crown servants",
           "other": "Others named", "unknown": "Buyer not read"}
RANK = {"royal": "The king's family", "magnate": "Earl, duke or lord", "knight": "Knight", "esquire": "Esquire or gentleman",
        "clergy": "Clergy or clerk", "merchant": "Citizen or merchant", "yeoman": "Yeoman, serjeant or valet",
        "none_stated": "Not stated"}
# What each class means, the words that give it, and what reading the entries found (11 November 2026).
RANK_DEFS = {
    "royal": ("The king's wife, children, brothers, sisters, uncles, aunts or cousins, or a prince.",
              "queen; the king's consort, mother, son, daughter, brother, sister, uncle, aunt, cousin or kinsman; prince",
              "11 buyers read. 'The king's kinsman' (consanguineus regis) was a style the chancery gave earls and others close "
              "to the crown, not proof of close kin (4 of the 11); 'brother' can be a half-brother or a brother-in-law."),
    "magnate": ("The titled nobility, with their wives and widows: dukes, earls, marquesses, viscounts and barons. From about "
                "1300 the barons are the lords summoned to parliament, whom the calendars style 'lord' (Henry de Ferrers, "
                "late lord of Groby).",
                "earl, countess, duke, duchess, marquis, viscount, baron, baroness; 'lord of' a lordship; 'Lord' before a name",
                "Every family so classed was read in its entry: before 11 November 19 of 37 were a lord's tenant ('tenant by "
                "knight service of ... the earl of Gloucester'), now refused; of the 18 left, 17 right. An untitled lord is not "
                "caught: Roger Mortimer of Wigmore (1318) has no title in his entry."),
    "knight": ("A dubbed knight.", "knight, chivaler, chevalier, miles; 'Sir' before a name",
               "The editors translate miles and chevalier as knight. A widow takes her late husband's rank ('Katharine, late "
               "the wife of Hugh de Swynford, knight')."),
    "esquire": ("The gentry below knighthood: an esquire, and from the fifteenth century a gentleman.",
                "esquire, armiger, squire, gentleman",
                "Rank words grow common after the Statute of Additions (1413), which required a defendant's estate or degree "
                "in original writs."),
    "clergy": ("A cleric of any order, or a clerk.",
               "archbishop, bishop, abbot, abbess, prior, prioress, dean, archdeacon, canon, parson, rector, vicar, chaplain, "
               "clerk; 'Master' before a name",
               "About half the buyers here are 'clerk', most of them the king's clerks: administrators in orders, also counted "
               "as crown servants. 'Master' marks a university graduate, usually a cleric."),
    "merchant": ("A townsman, named by his freedom or his trade.",
                 "citizen, burgess, merchant; mercer, draper, goldsmith, grocer, vintner, fishmonger, skinner, pepperer, "
                 "ironmonger, saddler, haberdasher, tailor, chandler, woolman, stapler", ""),
    "yeoman": ("Below the gentry, often in service.", "yeoman, serjeant, valet, franklin",
               "A mixed class: a serjeant may be at arms or at law; the king's yeomen and serjeants are also crown servants."),
    "none_stated": ("No rank word in the description.", "",
                    "An unstated rank is not a low one: rank is seldom written before 1350 (see the table below), and great men "
                    "are often named without a title."),
}
GRANTEE_DEFS = {
    "mother": ("The widow of the man whose heir or lands are sold, usually the heir's mother.",
               "a widow ('late the wife of', 'widow', 'relict') whose late husband the act ties to the heir: the heir is his "
               "son or daughter, his heir or lands are the ones sold ('the lands late of Peter', 'her late husband's lands'), "
               "or she is called mother. A remarried mother counts ('John Hakelut and Agnes, his wife, late the wife of "
               "Laurence de Hastynges').",
               "Of 21 sales first classed 'another widow', 18 were the mother. Of 12 mothers read, 10 the mother, 1 a "
               "stepmother (the heir's mother had died), 1 unclear. The calendars seldom say which."),
    "ward": ("The heir buys their own marriage.", "a licence to marry whom they will; 'his own marriage'; 'granted to the said "
             "John his marriage'",
             "10 read: 6 right, 2 unclear, 2 a widow's remarriage sold to another, now kept apart."),
    "kin": ("Another relative of the heir.", "uncle, grandparent, brother, sister, kinsman, cousin, stepfather, aunt or nephew "
            "'of the heir'; the dead man's widow where the heir is his kinsman (a grandmother)", ""),
    "widow": ("A widow of another family, buying another family's heir.", "a widow the act does not tie to the heir",
              "All 3 read: Joan, widow of William de Halghlee (1314); Isabel de Hastyng, widow of Ralph de Monthermer (1325); "
              "Joan Beauchamp, lady of Bergavenny (1420)."),
    "royal": ("The king's wife, children, brothers, uncles or cousins, or a prince.",
              "queen; the king's son, brother, uncle, cousin or kinsman; prince",
              "11 read: 7 the king's son, brother or uncle (half-brothers and a brother-in-law among them), 4 'the king's "
              "kinsman', a style rather than close kin."),
    "king": ("The king buys.", "'the king has bought'", ""),
    "crown_servant": ("A royal official or servant.",
                      "the king's clerk, yeoman, esquire, serjeant, knight, servant or secretary; of the household; keeper of "
                      "the wardrobe or privy seal; chancellor, treasurer, escheator, sheriff; officers of the Exchequer and "
                      "Chancery",
                      "12 read: 12 right."),
    "other": ("Named, with no tie to the heir and no royal office in the entry.", "a name the rules give no class",
              "12 read: 11 right; the 12th was the sureties, now refused. Mostly knights and gentry, some lords whose entry "
              "gives no title."),
    "unknown": ("No buyer could be read.", "",
                "10 read before the fixes of 11 November: 6 were no crown sale, now removed. 10 read after: 9 crown sales "
                "whose buyer the rules missed ('the king granted to him', 'to the same John Tiptoft'), 1 a bargain between "
                "subjects."),
}
MEASURES = {"m": "Marks", "r": "Marks at 1300 prices", "w": "Years of a worker's pay"}
# The map: three panels split at the plague, and a picker of what has enough dots
# (of the 175 placed sales, 4 were bought by mothers and 10 by women).
PANELS = ((0, 1349), (1350, 1399), (1400, 9999))
PICKS = {"all": ("Every sale", lambda r: True),
         "crown": ("Crown servants", lambda r: r["grantee"] == "crown_servant"),
         "woman": ("Bought by a woman", lambda r: r["grantee_sex"] == "woman"),
         "insured": ("From heir to heir", lambda r: r["insured"] == "1"),
         "dear": ("100 marks or more", lambda r: r["m"] >= 100),
         "cheap": ("Under 20 marks", lambda r: r["m"] < 20)}
STEP, DOT = 5.0, 3.4


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def num(v: float) -> str:
    if v >= 100:
        return f"{v:,.0f}"
    if v >= 10:
        return f"{v:.0f}" if v == int(v) else f"{v:.1f}"
    return f"{v:.2g}" if v < 1 else f"{v:.1f}".rstrip("0").rstrip(".")


def stats(vals: list) -> dict:
    vals = sorted(vals)
    if not vals:
        return {"n": 0}
    q = statistics.quantiles(vals, n=4) if len(vals) > 3 else [vals[0], statistics.median(vals), vals[-1]]
    return {"n": len(vals), "median": statistics.median(vals), "q1": q[0], "q3": q[2]}


def who_short(s: str) -> str:
    """The buyer's name and style, without the grant that follows ("..., of two-thirds of a messuage")."""
    m = re.search(r",\s*(?:of|for|to\s+have)\s+(?:the|a|an|all|two|three|his|her|their|\d)", s)
    s = (s[:m.start()] if m else s).strip(" ,")
    return s if len(s) <= 70 else s[:70].rsplit(" ", 1)[0] + "…"


def half(y: int) -> int:
    return y // 50 * 50


# Who bought the dearest marriage, in its entry's words; a sale not named here is captioned by its year.
DEAREST_SAID = {"patent-ia_calendarpatentr02offigoog-04582": "the earl of Kent, for the earl of March's heir"}


def load() -> tuple[list, list]:
    with open(wmp.OUT, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    sales = []
    for r in rows:
        if wmp.in_series(r) and r["counted"] == "1":
            r["y"], r["m"] = int(r["year"]), float(r["marks"])
            r["r"] = float(r["marks_1300"]) if r["marks_1300"] else None
            r["w"] = float(r["worker_years"]) if r["worker_years"] else None
            sales.append(r)
    sales.sort(key=lambda r: (r["y"], r["m"]))
    return rows, sales


def seg_table(sales: list, key, labels: dict, caption: str, unit: str = "Sales", first: str = "Who") -> str:
    """A table of medians by segment, with a bar on a log scale."""
    g = collections.defaultdict(list)
    for r in sales:
        g[key(r)].append(r)
    order = [k for k in labels if g.get(k)] + sorted(k for k in g if k not in labels)
    top = max(stats([r["m"] for r in g[k]])["median"] for k in order)
    out = [f'<table class="seg"><caption>{esc(caption)}</caption><thead><tr><th scope="col">{esc(first)}</th>'
           f'<th scope="col" class="n">{esc(unit)}</th><th scope="col" class="n">Median, marks</th>'
           '<th scope="col" class="n">Middle half</th><th scope="col" class="n">Years of pay</th>'
           '<th scope="col" class="bar-h"><span class="sr">Median, on a log scale</span></th></tr></thead><tbody>']
    for k in order:
        s = stats([r["m"] for r in g[k]])
        w = stats([r["w"] for r in g[k] if r["w"]])
        width = max(2.0, 100 * math.log10(1 + s["median"]) / math.log10(1 + top))
        out.append(f'<tr><th scope="row">{esc(labels.get(k, k))}</th><td class="n">{s["n"]:,}</td>'
                   f'<td class="n">{num(s["median"])}</td><td class="n">{num(s["q1"])}–{num(s["q3"])}</td>'
                   f'<td class="n">{num(w["median"]) if w["n"] else ""}</td>'
                   f'<td class="bar-c"><span class="bar" style="width:{width:.1f}%"></span></td></tr>')
    out.append("</tbody></table>")
    return "".join(out)


# How the act tied a widow to the heir, in plain words (the reader's grantee_basis).
BASIS = {"the said husband": "the heir's father is 'the said' husband", "the family's surname": "the family has his surname",
         "the lands late of him": "the lands sold were his", "his heir or lands": "'his heir' or 'his lands'",
         "his son or daughter and heir": "'his son and heir'", "the heir of him": "'the heir of' him",
         "her late husband": "'her late husband'", "called mother": "called mother", "the heir his son": "the heir is 'son of' him",
         "the said earl's heir": "'the said earl's heir'", "the heir's surname": "the heir has his surname",
         "the heir his son's": "he was the dead man's son and heir"}


def words_that_gave(sales: list, pairs: tuple) -> dict:
    """For each rank, the word in the stored phrases that gave it, counted ("earl 20, lord 12")."""
    out = collections.defaultdict(collections.Counter)
    for r in sales:
        for phrase, field in pairs:
            for rank, rx in wmp.RANKS:
                m = rx.search(r[phrase] or "")
                if m:
                    if rank == r[field]:
                        w = m.group(0).strip().lower()
                        out[rank][w.split()[0] if w.split()[0] in ("sir", "lord", "master") else w] += 1
                    break
    return out


def classes(sales: list, field: str, labels: dict, defs: dict, title: str, extra: dict | None = None,
            field2: str = "", heads: str = "Sales") -> str:
    """What each class means, the words that give it, its sales, and what reading the entries found.
    With field2 the sales column counts both fields ("families / buyers")."""
    n = collections.Counter(r[field] for r in sales)
    n2 = collections.Counter(r[field2] for r in sales) if field2 else None
    rows = []
    for k, label in labels.items():
        if k not in defs or not (n.get(k) or (n2 and n2.get(k))):
            continue
        means, words, read = defs[k]
        seen = (extra or {}).get(k)
        if seen:
            words = words.rstrip(".") + (". " if words else "") + "In these sales: " + \
                ", ".join(f"{w} {c}" for w, c in seen.most_common(8))
        count = f"{n[k]:,} / {n2[k]:,}" if n2 is not None else f"{n[k]:,}"
        rows.append(f'<tr><th scope="row">{esc(label)}</th><td data-l="What it means">{esc(means)}</td>'
                    f'<td data-l="The words that give it">{esc(words)}</td><td class="n" data-l="{esc(heads)}">{count}</td>'
                    f'<td data-l="Read by hand">{esc(read)}</td></tr>')
    return (f'<details class="defs"><summary>{esc(title)}</summary><table class="defs"><thead><tr>'
            '<th scope="col">Class</th><th scope="col">What it means</th><th scope="col">The words that give it</th>'
            f'<th scope="col" class="n">{esc(heads)}</th><th scope="col">Read by hand</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></details>")


def rank_by_period(sales: list) -> str:
    """How often an entry states the family's and the buyer's rank, by period."""
    out = []
    for lo, hi, label in ((0, 1300, "Before 1300"), (1300, 1350, "1300-1349"), (1350, 1413, "1350-1412"),
                          (1413, 9999, "1413 and after")):
        s = [r for r in sales if lo <= r["y"] < hi]
        if not s:
            continue
        f = sum(r["family_rank"] != "none_stated" for r in s)
        b = sum(r["grantee_rank"] != "none_stated" for r in s)
        out.append(f'<tr><th scope="row">{label}</th><td class="n">{len(s):,}</td>'
                   f'<td class="n">{100 * f / len(s):.0f}%</td><td class="n">{100 * b / len(s):.0f}%</td></tr>')
    return ('<table class="seg"><caption>Rank stated, by period</caption><thead><tr><th scope="col">Sales</th>'
            '<th scope="col" class="n">Sales</th><th scope="col" class="n">Family rank stated</th>'
            '<th scope="col" class="n">Buyer rank stated</th></tr></thead><tbody>' + "".join(out) + "</tbody></table>")


TRENDS = {"curve": "Curve", "reigns": "Reigns", "b50": "50 years", "none": "None"}
NEFF = 4     # the curve is drawn where the sums near a year weigh as much as this many at the year (price_models scores it)
LINE_NAMES = {"curve": "The curve", "reigns": "Each reign's median", "b50": "Each 50 years' median", "none": "No line"}


def opening_line(trend, default: str) -> str:
    """The line a chart opens on: the curve wherever the chart has one (the owner, 24 November 2026: "the 50-year
    thing is arbitrary --> generally, i prefer curves"), else `default`. Its held-out score is the note's evidence."""
    return "curve" if trend else default


MISS_NAMES = {"none": "one median", "b50": "50 years' medians", "reigns": "reigns' medians", "curve": "the curve"}


def line_note(trend) -> str:
    """How far the curve the chart opens on can be read: each line scored on whole calendar volumes it never saw, as
    the typical factor by which it misses a sum (scripts/price_models.py, time_scores). Where no line comes nearer
    than one median by more than the noise, the curve shows the sums' level more than a change."""
    sc = (trend or {}).get("scores")
    if not sc or "miss" not in sc:
        return ""
    miss = ", ".join(f"{MISS_NAMES[m]} {sc['miss'][m]:.2f}" for m in MISS_NAMES)
    best = sc.get("best") or min(sc["miss"], key=sc["miss"].get)
    if sc["pick"] == "none":
        why = ("The curve is drawn, but on calendar volumes held out no line comes nearer these sums than one median of"
               " them all by more than the noise: read it as their level more than a change")
    elif sc["err"]["curve"] <= sc["err"][best] + sc["se"][best]:
        why = "The curve is drawn: on calendar volumes held out it comes as near these sums as any line"
    else:
        why = (f"The curve is drawn; on calendar volumes held out {LINE_NAMES[best].lower()} came nearer these sums by"
               f" more than the noise")
    return (f'<p class="muted small" id="why-line">{why}. Held out, each line is out by a typical factor of: {miss}.'
            f' The others are a button away.</p>')


def trends_of(key: str):
    """What scripts/price_models.py --write left for one chart, or None."""
    path = os.path.join(os.path.dirname(wmp.OUT), "price_trends.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh).get(key)


def chart(points: list, kinds: dict, picks: dict, trend, default: str, one: str) -> str:
    """Every price as a dot: x the year, y the measure on a log scale. The reader picks
    the measure, which kinds and which buyers to show, and the trend line drawn over
    the dots shown: a kernel's local median with its band from resampling volumes (its
    width chosen by holding out volumes), each reign's median, the median of 50 years,
    or none. The chart opens on the line its held-out score picks (line_note)."""
    for p in points:
        p["j"] = int(hashlib.md5(p["s"].encode()).hexdigest()[:4], 16) / 65535 - 0.5
    offered = [k for k in TRENDS if trend or k in ("b50", "none")]
    default = default if default in offered else "b50"
    note = line_note(trend)
    counts = collections.Counter(p["k"] for p in points)
    pills = "".join(f'<button type="button" class="pill" data-skind="{k}" aria-pressed="true"><svg width="12" height="12" '
                    f'aria-hidden="true"><circle class="d-{k}" cx="6" cy="6" r="5"/></svg>{esc(v)} '
                    f'<span class="muted" data-count="{k}">{counts[k]:,}</span></button>' for k, v in kinds.items() if counts[k])
    # a choice of one is no choice: a page that offers only "All" shows no chips
    chips = "".join(f'<button type="button" class="pill chip" data-spick="{k}" aria-pressed="{str(i == 0).lower()}">{esc(v)}'
                    f'</button>' for i, (k, v) in enumerate(picks.items())) if len(picks) > 1 else ""
    measures = "".join(f'<button type="button" data-measure="{k}" aria-pressed="{str(k == "m").lower()}">{esc(v)}</button>'
                       for k, v in MEASURES.items())
    lines = "".join(f'<button type="button" data-trend="{k}" aria-pressed="{str(k == default).lower()}">{esc(TRENDS[k])}</button>'
                    for k in offered)
    years = [p["y"] for p in points]
    data = {"pts": points, "labels": MEASURES, "kinds": kinds, "default": default, "one": one,
            "trend": {"h": trend["h"], "spans": trend["spans"], "boot": 100, "neff": NEFF} if trend else None}
    return f"""
<div id="scatter">
<div class="viewbar"><div class="views" role="group" aria-label="Measure">{measures}</div>
<div class="views" role="group" aria-label="Trend">{lines}</div></div>
{note}
<p class="muted small">Goods prices hardly moved, so "at 1300 prices" looks like marks. Pay rose ×2.5 by 1440, so years of pay
sit lower after 1350, and the dots spread over ×30,000, so the shift is short on this scale: Like for like shows it.</p>
<div class="pills sk">{pills}</div>
{f'<div class="chips" role="group" aria-label="Show">{chips}</div>' if chips else ''}
<figure class="chart-wrap">
<svg id="dots" viewBox="0 0 960 440" role="img" aria-labelledby="dt dd" aria-describedby="keys" tabindex="0">
<title id="dt">Every {one}, by year, on a log scale</title>
<desc id="dd">{len(points):,} {one}s from {min(years)} to {max(years)}, one dot each.</desc>
<g id="grid"></g><g id="band"></g><g id="pts"></g><g id="meds"></g><g id="counts"></g></svg>
<div id="tip" class="tip" hidden></div>
<figcaption class="muted"><span id="shown"></span> <span id="cap"></span> <span id="keys">{pm.KEYS}</span></figcaption>
</figure>
<details><summary>The dots shown and the line drawn, by decade</summary><table class="num">
<caption>As the chart above: each decade's dots, and the line drawn at the decade's middle year.</caption>
<thead><tr><th scope="col">Decade</th><th scope="col" class="n">Dots</th><th scope="col" class="n" id="dec-line">The line</th>
</tr></thead><tbody id="decades"></tbody></table></details>
<script id="data" type="application/json">{json.dumps(data)}</script>
</div>
"""


def ward_points(sales: list, reign: dict) -> list:
    return [{"y": r["y"], "m": r["m"], "r": r["r"], "w": r["w"], "k": r["what"], "s": r["slug"],
             "g": GRANTEE.get(r["grantee"], r["grantee"]), "n": who_short(r["grantee_name"]),
             "o": ROLL.get(r["roll"], r["roll"]), "v": r["slug"].rsplit("-", 1)[0], "rg": reign.get(r["slug"], ""),
             "t": " ".join(t for t, (_, f) in PICKS.items() if t != "all" and f(r))} for r in sales]


def where(sales: list) -> str:
    """One dot per sale at the county of the ward's lands, earliest at the centre."""
    placed = [r for r in sales if r["county"]]
    panels = []
    for lo, hi in PANELS:
        years = [r["y"] for r in sales if lo <= r["y"] <= hi]
        items = [{"county": r["county"], "href": SITE + r["slug"], "kind": r["what"],
                  "tags": {t for t, (_, f) in PICKS.items() if t != "all" and f(r)},
                  "label": f'{r["y"]}, {WHAT[r["what"]].lower()}, {num(r["m"])} marks, {r["county"]}',
                  "tip": (f'{r["y"]} · {WHAT[r["what"]]}',
                          f'{num(r["m"])} marks' + (f' · {num(r["w"])} years of pay' if r["w"] else ""),
                          GRANTEE.get(r["grantee"], r["grantee"]) + (f': {who_short(r["grantee_name"])}' if r["grantee_name"] else ""),
                          f'Lands in {r["county"]} · {ROLL.get(r["roll"], r["roll"])}')}
                 for r in sorted((r for r in placed if lo <= r["y"] <= hi), key=lambda r: (r["y"], r["slug"]))]
        panels.append((f"{min(years)}–{max(years)}", items))
    return pm.figure(panels, WHAT, {k: v for k, (v, _) in PICKS.items()}, hid="where", title="Where the lands lay",
                     note=f"{len(placed)} of {len(sales):,} sales name the county of the ward's lands; each dot sits there,"
                          " the earliest at the centre.")


def like_for_like() -> str:
    """The modelled curve: a sale's price against 1300's, the same kind of sale to the
    same kind of buyer, with the band from resampling volumes (scripts/price_models.py)."""
    t = trends_of("ward")
    if not t:
        return ""
    w, h, left, right, top, bottom = 960, 300, 64, 84, 16, 34
    x0, x1, lo, hi = t["years"][0], t["years"][-1], 0.2, 4.0
    x = lambda yr: left + (yr - x0) / (x1 - x0) * (w - left - right)  # noqa: E731
    y = lambda v: top + (math.log(hi) - math.log(min(max(v, lo), hi))) / (math.log(hi) - math.log(lo)) * (h - top - bottom)  # noqa: E731
    at = dict(zip(t["years"], zip(t["mid"], t["lo"], t["hi"])))
    band = " ".join(f"{x(a):.1f},{y(v):.1f}" for a, v in zip(t["years"], t["hi"])) + " " + " ".join(
        f"{x(a):.1f},{y(v):.1f}" for a, v in zip(reversed(t["years"]), reversed(t["lo"])))
    line = " ".join(f"{x(a):.1f},{y(v):.1f}" for a, v in zip(t["years"], t["mid"]))
    # The same price in goods and in a worker's pay: the curve over Clark's price index and his earnings.
    series = wmp.load_series()
    other = {}
    if series and 1300 in series:
        c0, e0 = series[1300]
        other = {"goods": {a: v / (series[a][0] / c0) for a, v in zip(t["years"], t["mid"]) if a in series},
                 "pay": {a: v / (series[a][1] / e0) for a, v in zip(t["years"], t["mid"]) if a in series}}
    lines = "".join(f'<polyline class="trend {k}" points="{" ".join(f"{x(a):.1f},{y(v):.1f}" for a, v in d.items())}"/>'
                    for k, d in other.items())
    ends = [(y(t["mid"][-1]), "in marks")] + [(y(list(d.values())[-1]), "in " + k) for k, d in other.items()]
    ends.sort()
    for i in range(1, len(ends)):
        ends[i] = (max(ends[i][0], ends[i - 1][0] + 15), ends[i][1])
    lines += "".join(f'<text class="lab" x="{w - right + 6}" y="{v + 4:.1f}">{label}</text>' for v, label in ends)
    grid = "".join(f'<line class="{"axis" if v == 1 else "grid"}" x1="{left}" x2="{w - right}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                   f'<text class="tick" x="{left - 8}" y="{y(v) + 4:.1f}" text-anchor="end">×{num(v)}</text>' for v in (0.25, 0.5, 1, 2, 4))
    grid += "".join(f'<text class="tick" x="{x(a):.1f}" y="{h - 12}" text-anchor="middle">{a}</text>' for a in range(1250, 1500, 50))
    plague = (f'<line class="plague" x1="{x(1348.5):.1f}" x2="{x(1348.5):.1f}" y1="{top}" y2="{h - bottom}"/>'
              f'<text class="tick" x="{x(1348.5) + 5:.1f}" y="{top + 12}">Black Death</text>')
    step = (x(t["years"][1]) - x(t["years"][0]))
    def also(a):
        return "".join(f"&#10;in {k} ×{d[a]:.2f}" for k, d in other.items() if a in d)
    hits = "".join(f'<rect class="hit" x="{x(a) - step / 2:.1f}" y="{top}" width="{step:.1f}" height="{h - top - bottom}" '
                   f'data-tip="{a}&#10;×{m:.2f} of 1300\'s price (90%: {l:.2f} to {u:.2f}){also(a)}"/>' for a, (m, l, u) in at.items())
    m40, m60, m40b = at[1340][0], at[1360][0], at[1440][0]
    return f"""
<h2 id="like">Like for like</h2>
<p>Prices were falling long before the plague: ×{m40:.2f} of 1300's by 1340, ×{m60:.2f} by 1360, back to ×{m40b:.2f} by 1440.
{f"In goods the fall was about as deep (×{other['goods'][1360]:.2f} by 1360); in a worker's pay far deeper: ×{other['pay'][1360]:.2f} by 1360, and ×{other['pay'][1440]:.2f} still in 1440, because pay rose and goods did not." if other else ""}</p>
<figure class="chart-wrap"><svg viewBox="0 0 {w} {h}" role="img" aria-label="A sale's price against 1300's, like for like, 1240 to 1480">
{grid}<polygon class="band" points="{band}"/><polyline class="trend" points="{line}"/>{lines}{plague}{hits}</svg>
<figcaption class="muted">A sale's price as a multiple of 1300's, for the same kind of sale to the same kind of buyer. The band holds 90%
of {t["boot"]} resamples of the {t["volumes"]} volumes.{" Dashed: the same price in goods (Gregory Clark's price index); dotted: in a worker's pay (his earnings series)." if other else ""}</figcaption></figure>
"""


def big_buyers(sales: list) -> str:
    """Who bought more than one ward. A buyer is a forename and the skeleton of a surname, or a
    see; sales more than 20 years apart are kept apart, a son of the same name being another man."""
    by = collections.defaultdict(list)
    for r in sales:
        k = wmp.buyer_key(r["grantee_name"])
        if k:
            by[k].append(r)
    careers = []
    for rs in by.values():
        rs = sorted(rs, key=lambda r: r["y"])
        run = [rs[0]]
        for r in rs[1:]:
            if r["y"] - run[-1]["y"] > 20:
                careers.append(run)
                run = []
            run.append(r)
        careers.append(run)
    rep = [c for c in careers if len(c) >= 2]
    once = [c[0] for c in careers if len(c) == 1]
    if not rep or not once:
        return ""
    bought = [r for c in rep for r in c]
    money = 100 * sum(r["m"] for r in bought) / sum(r["m"] for r in sales)

    def pct(rs, f):
        return 100 * sum(1 for r in rs if f(r)) / len(rs)

    def often(a, b):
        return "about as often" if abs(a - b) < 5 else "more often" if a > b else "less often"

    def label(name):
        name = re.sub(r"\s+or\s+(?:his|her|their)\s+assign\w*.*$|\s+of\s+the\s+[a-z].*$", "", who_short(name))
        return name.strip(" ,")

    rows = "".join(f'<tr><td class="who">{esc(label(c[0]["grantee_name"]))}</td><td class="n">{len(c)}</td>'
                   f'<td class="n">{c[0]["y"]}{"–" + str(c[-1]["y"]) if c[-1]["y"] != c[0]["y"] else ""}</td>'
                   f'<td class="n">{num(sum(r["m"] for r in c))}</td></tr>'
                   for c in sorted(rep, key=lambda c: -sum(r["m"] for r in c))[:12])
    return f"""
<h3>The big buyers</h3>
<p>{len(rep)} buyers bought more than one ward: {len(bought)} sales ({100 * len(bought) / len(sales):.0f}%) and {money:.0f}% of the
money. They bought dearer ({num(statistics.median(r["m"] for r in bought))} marks a sale against
{num(statistics.median(r["m"] for r in once))} for a buyer of one), and insured {often(pct(bought, lambda r: r["insured"] == "1"),
pct(once, lambda r: r["insured"] == "1"))}: {pct(bought, lambda r: r["insured"] == "1"):.0f}% "from heir to heir" against
{pct(once, lambda r: r["insured"] == "1"):.0f}%.</p>
<table><caption>Who spent most, buying two wards or more</caption>
<thead><tr><th scope="col">Buyer</th><th scope="col" class="n">Sales</th><th scope="col" class="n">Years</th>
<th scope="col" class="n">Marks in all</th></tr></thead><tbody>{rows}</tbody></table>
<p class="muted small">A buyer is a forename and a surname as the scan spells it, or a see; sales more than 20 years apart are
kept apart, so a son of the same name is another buyer.</p>
"""


SCRIPT = """
(() => {
  const D = JSON.parse(document.getElementById('data').textContent);
  const box = document.getElementById('scatter'), svg = document.getElementById('dots'), NS = 'http://www.w3.org/2000/svg';
  const L = 64, R = 20, T = 30, B = 62, X0 = 1210, X1 = 1500, SH = 14;     // SH: the tallest decade's bar
  let W = 960, H = 440, drawn = 0;
  const x = yr => L + (Math.min(Math.max(yr, X0), X1) - X0) / (X1 - X0) * (W - L - R);
  const tip = document.getElementById('tip'), cap = document.getElementById('cap'), shown = document.getElementById('shown');
  const el = (n, a) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); return e; };
  const fmt = v => v >= 100 ? Math.round(v).toLocaleString('en-GB') : v >= 10 ? (+v.toFixed(1)).toString() : (+v.toPrecision(2)).toString();
  const median = a => { const s = [...a].sort((p, q) => p - q), n = s.length; return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2; };
  const kinds = new Set(Object.keys(D.kinds));
  let key = 'm', trend = D.default, pick = 'all', shownDots = [];
  const shows = p => p[key] > 0 && kinds.has(p.k) && (pick === 'all' || p.t.split(' ').includes(pick));
  function rng(seed) { return () => { seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  const smoothed = new Map();
  function smooth(ps) {
    // a Gaussian kernel's local median of the dots shown, every two years (scripts/price_models.py local_median);
    // the band from resampling their volumes. Kept for each choice of dots, so a resize draws it again for nothing.
    const sig = key + '|' + pick + '|' + [...kinds].sort().join(',');
    if (smoothed.has(sig)) return smoothed.get(sig);
    const h = D.trend.h[key], ys = ps.map(p => p.y), grid = [];
    for (let g = Math.ceil(Math.min(...ys)); g <= Math.max(...ys); g += 2) grid.push(g);
    const s = ps.map(p => ({y: p.y, l: Math.log(p[key]), v: p.v})).sort((a, b) => a.l - b.l), n = s.length;
    const vols = [...new Set(s.map(q => q.v))], vi = new Map(vols.map((v, j) => [v, j]));
    const V = Int32Array.from(s, q => vi.get(q.v)), ones = new Float64Array(vols.length).fill(1);
    const W = grid.map(g => Float64Array.from(s, q => Math.exp(-0.5 * ((q.y - g) / h) ** 2)));
    const S = W.map(w => { const t = new Float64Array(vols.length); for (let i = 0; i < n; i++) t[V[i]] += w[i]; return t; });
    const half = (w, c, tot) => {      // the least log price whose weight, counted from the cheapest, reaches half
      if (!(tot > 0)) return NaN;
      let run = 0;
      for (let i = 0; i < n; i++) { run += c[V[i]] * w[i]; if (run >= tot / 2) return s[i].l; }
      return NaN;
    };
    const r = rng(1), draws = [];
    for (let b = 0; b < D.trend.boot; b++) {
      const c = new Float64Array(vols.length);
      for (let j = 0; j < vols.length; j++) c[Math.floor(r() * vols.length)] += 1;
      draws.push(W.map((w, i) => { let tot = 0; for (let j = 0; j < vols.length; j++) tot += c[j] * S[i][j]; return half(w, c, tot); }));
    }
    const out = grid.map((g, i) => {
      const w = W[i]; let tot = 0;
      for (let k = 0; k < n; k++) tot += w[k];
      const col = draws.map(d => d[i]).filter(Number.isFinite).sort((a, b) => a - b);
      return {g, m: Math.exp(half(w, ones, tot)), lo: Math.exp(col[Math.floor(0.05 * (col.length - 1))]),
              hi: Math.exp(col[Math.floor(0.95 * (col.length - 1))]), ok: tot >= D.trend.neff};
    });
    smoothed.set(sig, out);
    return out;
  }
  function draw() {
    // below 600px one unit is one pixel, so the words keep their size
    drawn = Math.round(svg.getBoundingClientRect().width) || 960;
    W = drawn < 600 ? Math.max(drawn, 280) : 960;
    H = drawn < 600 ? Math.max(300, Math.round(W * 0.9)) : 440;
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    const all = D.pts.filter(p => p[key] > 0), vals = all.map(p => p[key]), on = all.filter(shows);
    const lo = Math.pow(10, Math.floor(Math.log10(Math.min(...vals)))), hi = Math.pow(10, Math.ceil(Math.log10(Math.max(...vals))));
    const y = v => T + (Math.log10(hi) - Math.log10(Math.min(Math.max(v, lo), hi))) / (Math.log10(hi) - Math.log10(lo)) * (H - T - B);
    const [grid, band, pts, meds, counts] = ['#grid', '#band', '#pts', '#meds', '#counts'].map(s => svg.querySelector(s));
    [grid, band, pts, meds, counts].forEach(g => g.replaceChildren());
    for (let v = lo; v <= hi; v *= 10) {
      grid.append(el('line', {class: 'grid', x1: L, x2: W - R, y1: y(v), y2: y(v)}));
      const t = el('text', {class: 'tick', x: L - 8, y: y(v) + 4, 'text-anchor': 'end'}); t.textContent = fmt(v); grid.append(t);
    }
    const u = el('text', {class: 'tick', x: L - 8, y: 14, 'text-anchor': 'end'});
    u.textContent = key === 'w' ? 'years' : 'marks'; grid.append(u);
    for (let yr = 1250; yr <= 1450; yr += 50) {
      grid.append(el('line', {class: 'grid', x1: x(yr), x2: x(yr), y1: T, y2: H - B}));
      const t = el('text', {class: 'tick', x: x(yr), y: H - B + 18, 'text-anchor': 'middle'}); t.textContent = yr; grid.append(t);
    }
    grid.append(el('line', {class: 'axis', x1: L, x2: W - R, y1: H - B, y2: H - B}));
    shownDots = [];
    for (const p of all) {
      const on1 = shows(p), cx = x(p.y + p.j * 1.6), cy = y(p[key]);
      const c = el('circle', {class: 'dot d-' + p.k + (on1 ? '' : ' off'), cx, cy, r: 4});
      pts.append(c);
      if (on1) shownDots.push({el: c, x: cx, y: cy, p});
    }
    shownDots.sort((a, b) => a.x - b.x);
    // under the years, a bar for each decade counts the dots shown, so a line drawn over few sums shows it
    const per = new Map();
    for (const p of on) { const a = Math.floor(p.y / 10) * 10; per.set(a, (per.get(a) || 0) + 1); }
    const most = Math.max(1, ...per.values());
    for (const [a, c] of per) {
      const x1 = x(a), x2 = x(a + 10), hb = Math.max(1, SH * c / most);
      if (x2 - x1 < 1) continue;
      const r = el('rect', {class: 'count', x: x1 + 0.5, y: H - 6 - hb, width: Math.max(1, x2 - x1 - 1), height: hb});
      const t = el('title', {}); t.textContent = a + '\\u2013' + (a + 9) + ': ' + c.toLocaleString('en-GB') + ' shown';
      r.append(t); counts.append(r);
    }
    field.clear();
    const label = (xx, v) => { const s = el('text', {class: 'lab', x: xx - 4, y: y(v) - 7, 'text-anchor': 'end'}); s.textContent = fmt(v); meds.append(s); };
    const seg = (x1, x2, v, what) => {
      const s = el('line', {class: 'med', x1, x2, y1: y(v), y2: y(v)}), t = el('title', {});
      t.textContent = what; s.append(t); meds.append(s); if (x2 - x1 > 40) label(x2, v);
    };
    let text = '', lineAt = () => null;          // the value of the line drawn at a year, for the table by decade
    if (trend === 'curve' && D.trend && on.length >= 5) {
      const runs = [[]], sm = smooth(on);
      for (const q of sm) { if (q.ok) runs[runs.length - 1].push(q); else if (runs[runs.length - 1].length) runs.push([]); }
      lineAt = yr => { const q = sm.find(q => Math.abs(q.g - yr) <= 1 && q.ok); return q ? q.m : null; };
      for (const run of runs.filter(rn => rn.length > 1)) {
        band.append(el('polygon', {class: 'band', points: run.map(q => x(q.g) + ',' + y(q.hi)).concat(run.map(q => x(q.g) + ',' + y(q.lo)).reverse()).join(' ')}));
        meds.append(el('polyline', {class: 'trend', points: run.map(q => x(q.g) + ',' + y(q.m)).join(' ')}));
      }
      text = 'The line is the local median of the dots shown, ' + D.trend.h[key] + ' years wide; its band holds 90% of ' + D.trend.boot + ' resamples of their volumes.';
    } else if (trend === 'reigns' && D.trend) {
      const drawnR = [];
      for (const [code, name, a, b] of D.trend.spans) {
        const v = on.filter(p => p.rg === code).map(p => p[key]);
        if (v.length >= 5) { seg(x(a), x(b), median(v), name + ': median ' + fmt(median(v)) + ' over ' + v.length); drawnR.push([a, b, median(v)]); }
      }
      lineAt = yr => { const r = drawnR.find(([a, b]) => a <= yr && yr < b); return r ? r[2] : null; };
      text = "Each line is a reign's median, over its own years (5 or more).";
    } else if (trend === 'b50') {
      const drawnB = new Map();
      for (let a = 1200; a < 1500; a += 50) {
        const v = on.filter(p => p.y >= a && p.y < a + 50).map(p => p[key]);
        if (v.length >= 5) { seg(x(a), x(a + 50), median(v), a + '\\u2013' + (a + 49) + ': median ' + fmt(median(v)) + ' over ' + v.length); drawnB.set(a, median(v)); }
      }
      lineAt = yr => drawnB.has(Math.floor(yr / 50) * 50) ? drawnB.get(Math.floor(yr / 50) * 50) : null;
      text = 'Each line is the median of 50 years (5 or more).';
    }
    cap.textContent = (text ? text + ' ' : '') + 'Under the years, a bar for each decade counts the dots shown.';
    const decades = document.getElementById('decades');
    document.getElementById('dec-line').textContent = trend === 'none' ? 'No line drawn' : 'The line, ' + D.labels[key].toLowerCase();
    decades.replaceChildren(...[...per].sort((p, q) => p[0] - q[0]).map(([a, c]) => {
      const tr = document.createElement('tr'), th = document.createElement('th'), n = document.createElement('td'), v = document.createElement('td');
      th.scope = 'row'; th.textContent = a + '\\u2013' + (a + 9);
      n.className = v.className = 'n'; n.textContent = c.toLocaleString('en-GB');
      const at = lineAt(a + 5); v.textContent = at === null ? '\\u2013' : fmt(at);
      tr.append(th, n, v); return tr;
    }));
    shown.textContent = (on.length === all.length ? all.length.toLocaleString('en-GB') : on.length.toLocaleString('en-GB') + ' of ' + all.length.toLocaleString('en-GB')) + ' ' + D.one + 's shown.';
    box.querySelectorAll('[data-count]').forEach(s => { s.textContent = all.filter(p => p.k === s.dataset.count && (pick === 'all' || p.t.split(' ').includes(pick))).length.toLocaleString('en-GB'); });
    box.querySelectorAll('[data-measure]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.measure === key)));
    box.querySelectorAll('[data-trend]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.trend === trend)));
    box.querySelectorAll('[data-spick]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.spick === pick)));
  }
  const entry = p => '""" + SITE + """' + p.s;
  function show(d, how) {
    const p = d.p;
    tip.replaceChildren();
    const b = document.createElement('b'); b.textContent = p.y + ' · ' + D.kinds[p.k]; tip.append(b);
    const lines = [(p.f || fmt(p.m) + ' marks') + (p.w ? ' · ' + fmt(p.w) + ' years of pay' : ''), p.g + (p.n ? ': ' + p.n : ''), p.o]
      .filter(Boolean);
    for (const s of lines) { const e = document.createElement('div'); e.textContent = s; tip.append(e); }
    if (how === 'tap') {
      const a = document.createElement('a'); a.href = entry(p); a.target = '_blank'; a.rel = 'noopener';
      a.textContent = 'Open the entry'; tip.append(a);
    }
    tip.classList.toggle('held', how === 'tap');
    tip.hidden = false;
    // beside the dot, or under it where neither side has room: never on it, or a second tap lands on the note
    const hb = (tip.offsetParent || svg).getBoundingClientRect(), fx = d.el.getBoundingClientRect(), w = tip.offsetWidth;
    let left = fx.right - hb.left + 10, top = fx.top - hb.top - 8;
    if (left + w > hb.width - 4) left = fx.left - hb.left - w - 10;
    if (left < 4) { left = Math.min(Math.max(4, fx.left - hb.left - w / 2), hb.width - w - 4); top = fx.bottom - hb.top + 10; }
    tip.style.left = Math.max(4, left) + 'px';
    tip.style.top = top + 'px';
    return [b.textContent, ...lines].join('. ');
  }
  function hide() { tip.hidden = true; tip.classList.remove('held'); }
  const field = window.dotField(svg, {dots: () => shownDots, show, hide, open: d => window.open(entry(d.p), '_blank', 'noopener')});
  const keep = () => history.replaceState(null, '', '#' + key + ',' + trend);
  box.querySelectorAll('[data-measure]').forEach(b => b.addEventListener('click', () => { key = b.dataset.measure; draw(); keep(); }));
  box.querySelectorAll('[data-trend]').forEach(b => b.addEventListener('click', () => { trend = b.dataset.trend; draw(); keep(); }));
  box.querySelectorAll('[data-spick]').forEach(b => b.addEventListener('click', () => { pick = b.dataset.spick; draw(); }));
  box.querySelectorAll('[data-skind]').forEach(b => b.addEventListener('click', () => {
    const k = b.dataset.skind, now = b.getAttribute('aria-pressed') !== 'true';
    b.setAttribute('aria-pressed', String(now)); now ? kinds.add(k) : kinds.delete(k); draw();
  }));
  const [hk, ht] = location.hash.slice(1).split(',');
  if (hk in D.labels) key = hk;
  if (ht && box.querySelector('[data-trend="' + ht + '"]')) trend = ht;
  draw();
  addEventListener('resize', () => { if (Math.abs(Math.round(svg.getBoundingClientRect().width) - drawn) > 8) draw(); });
})();
"""

CSS = """
:root{color-scheme:light;--page:#f9f9f7;--surface:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--muted:#6b6a65;
--grid:#e1e0d9;--axis:#c3c2b7;--border:rgba(11,11,11,.10);--land:#ecebe6;--marriage:#e34948;--both:#863397;--wardship:#2a78d6}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;
--ink:#f0efec;--ink2:#c3c2b7;--muted:#9a988f;--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--land:#232322;
--marriage:#e66767;--both:#9247a6;--wardship:#3987e5}}
:root[data-theme="dark"]{color-scheme:dark;--page:#0d0d0d;--surface:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--muted:#9a988f;
--grid:#2c2c2a;--axis:#383835;--border:rgba(255,255,255,.10);--land:#232322;--marriage:#e66767;--both:#9247a6;--wardship:#3987e5}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1040px;margin:0 auto;padding:32px 20px 64px;overflow-wrap:break-word}
h1{font-size:28px;line-height:1.2;margin:0 0 6px}h2{font-size:20px;margin:40px 0 10px}h3{font-size:16px;margin:22px 0 6px}
p,li{max-width:72ch}p{margin:0 0 12px}.muted{color:var(--muted)}.lede{color:var(--ink2)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin:22px 0}
.tile{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:14px 16px}
.tile b{display:block;font-size:28px;line-height:1.15;font-variant-numeric:tabular-nums}
.tile span{color:var(--ink2);font-size:14px}
.viewbar{display:flex;flex-wrap:wrap;gap:12px 20px;align-items:center;margin:8px 0}
.views{display:inline-flex;border:1px solid var(--border);border-radius:8px;overflow:hidden}
.views button{font:inherit;font-size:14px;padding:6px 12px;border:0;background:var(--surface);color:var(--ink2);cursor:pointer}
.views button+button{border-left:1px solid var(--border)}
.views button[aria-pressed="true"]{background:var(--ink);color:var(--page)}
.views button:focus-visible{outline:2px solid var(--wardship);outline-offset:-2px}
.legend{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:14px}.key{display:inline-flex;align-items:center;gap:6px}
.chart-wrap{position:relative;margin:0;background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:10px 10px 6px}
#dots{display:block;width:100%;height:auto}.key svg{flex:none;width:12px;height:12px}
.grid{stroke:var(--grid);stroke-width:1}.axis{stroke:var(--axis);stroke-width:1}
.tick,.lab{fill:var(--muted);font-size:14px;font-variant-numeric:tabular-nums}
.lab{fill:var(--ink);font-weight:600;paint-order:stroke;stroke:var(--surface);stroke-width:4px;stroke-linejoin:round}
.med{stroke:var(--ink);stroke-width:2;stroke-linecap:round}
.d-marriage{fill:var(--marriage)}.d-both{fill:var(--both)}.d-wardship{fill:var(--wardship)}
.tip{position:absolute;max-width:250px;background:var(--surface);color:var(--ink);border:1px solid var(--border);border-radius:6px;
padding:8px 10px;font-size:14px;line-height:1.4;box-shadow:0 4px 16px rgba(0,0,0,.12);pointer-events:none}
figcaption{font-size:14px;margin:6px 4px 2px}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums;margin:6px 0 18px}
.tw{position:relative;max-width:100%;overflow-x:auto}
.band{fill:var(--grid)}.count{fill:var(--muted)}.trend{fill:none;stroke:var(--ink);stroke-width:2.5;stroke-linejoin:round}.trend.goods{stroke-width:2;stroke-dasharray:7 5}.trend.pay{stroke-width:2.5;stroke-dasharray:1 5;stroke-linecap:round}
.plague{stroke:var(--ink2);stroke-width:1;stroke-dasharray:4 4}.hit{fill:transparent}@media (hover:hover){.hit:hover{fill:var(--border)}}.tw caption{max-width:calc(100vw - 40px)}
caption{text-align:left;color:var(--ink2);font-size:14px;padding:0 0 6px}
th,td{padding:6px 8px;border-bottom:1px solid var(--border);text-align:left;vertical-align:top}
thead th{color:var(--ink2);font-weight:600}.n{text-align:right;white-space:nowrap}
.bar-h{width:28%}.bar-c{padding-top:10px}.bar{display:block;height:8px;border-radius:0 4px 4px 0;background:var(--ink2)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.half td.m,.half td.b,.half td.w{text-align:right}
details{margin:8px 0}summary{cursor:pointer;color:var(--ink2)}
table.defs{font-size:14px;min-width:860px}table.defs th[scope="row"]{min-width:13ch}table.defs td{min-width:18ch}
table.defs td.n{min-width:0}
@media (max-width:700px){table.defs{min-width:0}table.defs thead{display:none}
table.defs tr,table.defs th,table.defs td{display:block;min-width:0;border:0;padding:2px 0}
table.defs tr{border-bottom:1px solid var(--border);padding:10px 0}table.defs th[scope="row"]{font-size:15px}
table.defs td.n{text-align:left}table.defs td:empty{display:none}
table.defs td::before{content:attr(data-l);display:block;color:var(--ink2);font-weight:600;font-size:14px}}
.all{font-size:14px}.all td{white-space:nowrap}.all td.who{white-space:normal}
a{color:inherit}ul{padding-left:20px}
.nw{white-space:nowrap}table.num{width:auto;min-width:min(100%,30rem)}
.toc{font-size:14px;color:var(--ink2);max-width:72ch;margin:0 0 10px}
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    rows, sales = load()
    series = wmp.load_series()
    with open(wmp.SUMMARY, encoding="utf-8") as fh:
        searched = json.load(fh)
    counted = [r for r in rows if r["counted"] == "1"]
    deals = sum(1 for r in rows if r["what"])
    by_what = {k: stats([r["m"] for r in sales if r["what"] == k]) for k in WHAT}
    dear_m = max((r for r in sales if r["what"] == "marriage"), key=lambda r: r["m"])
    w1300 = stats([r["w"] for r in sales if 1300 <= r["y"] < 1350 and r["w"]])["median"]
    w1350 = stats([r["w"] for r in sales if 1350 <= r["y"] < 1400 and r["w"]])["median"]
    w1400 = stats([r["w"] for r in sales if 1400 <= r["y"] < 1450 and r["w"]])["median"]
    def seg(key, pick=lambda r: True) -> dict:
        g = collections.defaultdict(list)
        for r in sales:
            if pick(r):
                g[key(r)].append(r["m"])
        return {k: stats(v) for k, v in g.items()}

    def med_in(what, lo):
        return num(stats([r["m"] for r in sales if r["what"] == what and half(r["y"]) == lo])["median"])

    sold_line = (f"Between 1300-49 and 1350-99 the median marriage fell from {med_in('marriage', 1300)} to "
                 f"{med_in('marriage', 1350)} marks, and wardship with marriage from {med_in('both', 1300)} to "
                 f"{med_in('both', 1350)}. Both rose again after 1400 ({med_in('marriage', 1400)} and {med_in('both', 1400)}).")
    gs = {k: s for k, s in seg(lambda r: r["grantee"]).items() if s["n"] >= 10 and k != "unknown"}
    low, high = min(gs, key=lambda k: gs[k]["median"]), max(gs, key=lambda k: gs[k]["median"])
    who_line = (f"{GRANTEE[low]} paid least: a median {num(gs[low]['median'])} marks over {gs[low]['n']} sales. "
                f"{GRANTEE[high]} paid most: {num(gs[high]['median'])} over {gs[high]['n']}.")
    fr = seg(lambda r: r["family_rank"])
    rank_line = (f"Where they do, the median was {num(fr['knight']['median'])} marks for a knight's heir and "
                 f"{num(fr['magnate']['median'])} for a magnate's, against {num(fr['none_stated']['median'])} where no rank is "
                 f"given. The dearest quarter of magnates' heirs began at {num(fr['magnate']['q3'])} marks."
                 if {"knight", "magnate", "none_stated"} <= set(fr) else "")
    n_rows = sum(1 for r in rows if wmp.in_series(r))
    n_copies = sum(1 for r in rows if wmp.in_series(r) and int(r["copies"] or 0) > 1)
    kinds = collections.Counter((r["what"], r["terms"]) for r in counted)
    latin = sum(1 for r in rows if r["lang"] == "latin" and r["marks"])

    def med_of(what, terms):
        v = [float(r["marks"]) for r in counted if r["what"] == what and r["terms"] == terms and r["marks"]]
        return num(statistics.median(v)) if v else "-"

    # by half-century, per what
    halves = sorted({half(r["y"]) for r in sales})
    trs = []
    for lo in halves:
        cells = []
        for k in WHAT:
            s = stats([r["m"] for r in sales if r["what"] == k and half(r["y"]) == lo])
            cells.append(f'<td class="n">{num(s["median"]) + " <span class=muted>(" + str(s["n"]) + ")</span>" if s["n"] else ""}</td>')
        a = stats([r["m"] for r in sales if half(r["y"]) == lo])
        wy = stats([r["w"] for r in sales if half(r["y"]) == lo and r["w"]])
        trs.append(f'<tr><th scope="row"><span class="nw">{lo}–{lo + 49}</span></th>{"".join(cells)}<td class="n">{num(a["median"])} '
                   f'<span class=muted>({a["n"]})</span></td><td class="n">{num(wy["median"])}</td></tr>')
    half_table = ('<table class="half"><caption>Median price in marks, and how many sales, by 50 years</caption><thead><tr>'
                  '<th scope="col">Years</th>' + "".join(f'<th scope="col" class="n">{esc(v)}</th>' for v in WHAT.values())
                  + '<th scope="col" class="n">All</th><th scope="col" class="n">Years of pay</th></tr></thead><tbody>'
                  + "".join(trs) + "</tbody></table>")

    # the money: four years, from the 11-year means
    money = []
    base = series.get(wmp.BASE_YEAR)
    for yr in (1300, 1350, 1400, 1450):
        s = series.get(yr)
        if s and base:
            money.append(f'<tr><th scope="row">{yr}</th><td class="n">{100 * s[0] / base[0]:.0f}</td>'
                         f'<td class="n">£{s[1]:.2f}</td><td class="n">{100 * 160 / 240 / s[1]:.0f}</td></tr>')
    money_table = ('<table><caption>Gregory Clark\'s series, averaged over 11 years</caption><thead><tr><th scope="col">Year</th>'
                   '<th scope="col" class="n">Prices (1300 = 100)</th><th scope="col" class="n">A worker\'s pay a year</th>'
                   '<th scope="col" class="n">100 marks = years of pay</th></tr></thead><tbody>' + "".join(money)
                   + "</tbody></table>") if money else '<p class="muted">Run --fetch-series for the money table.</p>'

    ratio = [(r["m"] / float(r["lands_yearly_marks"]), r) for r in sales if r["lands_yearly_marks"] and float(r["lands_yearly_marks"]) > 0]
    ratio_rows = "".join(
        f'<tr><th scope="row">{esc(WHAT[k])}</th><td class="n">{len(v)}</td><td class="n">{statistics.median(v):.1f}</td></tr>'
        for k in WHAT for v in [[x for x, r in ratio if r["what"] == k]] if v)

    all_rows = "".join(
        f'<tr><td>{r["y"]}</td><td>{esc(ROLL.get(r["roll"], r["roll"]))}</td><td>{esc(WHAT[r["what"]])}</td>'
        f'<td class="n">{num(r["m"])}</td><td class="n">{num(r["w"]) if r["w"] else ""}</td>'
        f'<td class="who">{esc(GRANTEE.get(r["grantee"], r["grantee"]))}{": " + esc(r["grantee_name"][:50]) if r["grantee_name"] else ""}</td>'
        f'<td class="who">{esc(r["father"][:50])}</td><td>{int(r["copies"] or 1)}</td>'
        f'<td><a href="{SITE}{esc(r["slug"])}" target="_blank" rel="noopener">entry</a></td></tr>'
        for r in sorted(sales, key=lambda r: -r["m"]))

    every = trends_of("every_ward")
    body = f"""
<nav class="also"><a href="price-of-a-confirmation.html">The price of a confirmation</a></nav>
<h1>The price of a person</h1>
<p class="lede">What the crown was paid for a ward's marriage and lands, {sales[0]["y"]} to {sales[-1]["y"]}, as the calendared rolls record it.
Every figure is read from the entries by rules. Each sale is counted once.</p>
<div class="tiles">
<div class="tile"><b>{len(sales):,}</b><span>sales with one price, counted once ({n_rows:,} entries)</span></div>
<div class="tile"><b>{num(by_what["marriage"]["median"])} marks</b><span>median for a marriage alone ({by_what["marriage"]["n"]} sales)</span></div>
<div class="tile"><b>{num(dear_m["m"])} marks</b><span>the dearest marriage, {dear_m["y"]}{": " + DEAREST_SAID[dear_m["slug"]] if dear_m["slug"] in DEAREST_SAID else ""}</span></div>
<div class="tile"><b>{w1300:.0f} → {w1350:.0f}</b><span>years of a worker's pay for the median sale, 1300–49 then 1350–99</span></div>
</div>
<!--toc-->

<h2 id="every">Every price</h2>
{chart(ward_points(sales, (every or {}).get("reign", {})), WHAT, {k: v for k, (v, _) in PICKS.items()}, every, opening_line(every, "curve"), "sale")}
{like_for_like()}
{where(sales)}

<h2 id="sold">What was sold</h2>
<p>A marriage alone cost a median {num(by_what["marriage"]["median"])} marks; the wardship of the lands with the marriage {num(by_what["both"]["median"])};
the wardship alone {num(by_what["wardship"]["median"])} ({by_what["wardship"]["n"]} sales). {sold_line}</p>
{half_table}

<h2 id="who">Who got it</h2>
<p>{who_line}</p>
{seg_table(sales, lambda r: r["grantee"], GRANTEE, "Median price by who got the grant")}
{classes(sales, "grantee", GRANTEE, GRANTEE_DEFS, "What each buyer class means, and how it was given",
         {"mother": collections.Counter(BASIS.get(r["grantee_basis"], r["grantee_basis"]) for r in sales
                                        if r["grantee"] == "mother")})}
{seg_table([r for r in sales if r["grantee"] == "other"], lambda r: r["grantee_rank"], RANK,
           "The others, by the rank their entry gives them")}
{big_buyers(sales)}

<h2 id="rank">Rank</h2>
<p>Most entries do not say the family's rank ({sum(1 for r in sales if r["family_rank"] == "none_stated"):,} of {len(sales):,}).
{rank_line}</p>
{seg_table(sales, lambda r: r["family_rank"], RANK, "Median price by the rank of the ward's family")}
{seg_table(sales, lambda r: r["grantee_rank"], RANK, "Median price by the rank of the buyer")}
{classes(sales, "family_rank", RANK, RANK_DEFS, "What each rank means, and how it was given",
         words_that_gave(sales, (("father", "family_rank"), ("grantee_name", "grantee_rank"))), "grantee_rank",
         "Families / buyers")}
<p>Rank is seldom written before 1350, so a median by rank compares periods as much as ranks.</p>
{rank_by_period(sales)}
<h3>Price against the lands</h3>
<p>{len(ratio)} sales also give the lands' yearly value. A price is that many years of the lands' income:</p>
<table><thead><tr><th scope="col">Sold</th><th scope="col" class="n">Sales</th><th scope="col" class="n">Median, years of the lands' value</th></tr></thead>
<tbody>{ratio_rows}</tbody></table>
<h3>Sons, daughters, women</h3>
{seg_table([r for r in sales if r["what"] == "marriage"], lambda r: r["ward"], {"son": "A son's marriage", "daughter": "A daughter's marriage", "unknown": "Not stated"}, "Marriage alone, by the ward")}
{seg_table(sales, lambda r: r["grantee_sex"], {"woman": "Bought by a woman", "man": "Bought by a man", "unknown": "Not stated"}, "By the buyer")}

<h2 id="once">Counted once</h2>
<ul>
<li>{searched["found"]:,} entries found by five searches; the first search alone found {searched["first_search"]:,}.</li>
<li>{deals:,} hold a ward's marriage or lands sold, leased or given, or a widow's licence to marry.</li>
<li>{n_rows:,} give one price for one ward, in English, with a year.</li>
<li>{len(sales):,} sales once a sale enrolled on two or three rolls is counted once ({n_rows - len(sales)} copies set aside; {n_copies} rows have a copy).</li>
</ul>
<p>Not in the series: {sum(v for (w, t), v in kinds.items() if t == "yearly"):,} yearly farms,
{sum(v for (w, t), v in kinds.items() if t == "gift"):,} gifts, {sum(v for (w, t), v in kinds.items() if t == "debt"):,} grants in payment of a debt,
{kinds[("widow_licence", "lump")]} widows' licences to remarry (median {med_of("widow_licence", "lump")} marks),
and {sum(v for (w, t), v in kinds.items() if t == "penalty")} fines for marrying without licence (median {med_of("marriage", "penalty")} marks for heirs).</p>

<h2 id="money">The money</h2>
<ul>
<li>A mark is a sum, not a coin: 13s. 4d., two-thirds of a pound, 160 pence, for the whole period. Every sum is turned into pence and shown in marks.</li>
<li>Prices hardly moved. On Gregory Clark's index a basket of goods cost about the same in 1450 as in 1300, so "at 1300 prices" changes little.</li>
<li>Pay doubled after the Black Death. The same price was about half as much work, so "years of a worker's pay" shows the fall after 1350 deeper: {w1300:.0f}, {w1350:.0f}, then {w1400:.0f} years.</li>
<li>The penny lost silver: over 22 grains until 1344, 18 by 1351, 15 by 1412, 12 by 1464
(<a href="https://en.wikipedia.org/wiki/Coins_of_the_pound_sterling">Coins of the pound sterling</a>). Clark's index is in pence as paid, so this is already in it.</li>
</ul>
{money_table}
<p class="muted">Source: {esc(wmp.SERIES_CREDIT)}. Used with credit; the yearly series is not reproduced here.</p>

<h2 id="missed">What is missed</h2>
<ul>
<li>The first search needed "marriage of" and the words marks, paying or "for which". It found {searched["first_search"]:,} entries; five searches now find {searched["found"]:,}.</li>
<li>Latin rolls (John, Henry III): {latin} prices read, kept out of the series until checked.</li>
<li>Misread figures: the scan's "401." for "40l." is read; "2772." and "607." are not.</li>
<li>Rank is stated in {100 * sum(1 for r in sales if r["family_rank"] != "none_stated") / len(sales):.0f}% of sales; the lands' value in {100 * len(ratio) / len(sales):.0f}%.</li>
</ul>

<h2 id="all">Every sale</h2>
<details><summary>All {len(sales):,} sales, dearest first</summary>
<table class="all"><thead><tr><th>Year</th><th>Roll</th><th>Sold</th><th class="n">Marks</th><th class="n">Years of pay</th><th>Who got it</th>
<th>Ward's father</th><th>Copies</th><th></th></tr></thead><tbody>{all_rows}</tbody></table></details>

<h2 id="how">How it was read</h2>
<p>Rules, not a model: <code>scripts/ward_marriage_prices.py</code>. Each row in <code>data/aalt/ward_marriage_prices.csv</code> keeps the rule and the words it read.
Checked by reading whole entries: the first 50 still 13 of 13; 54 more, the sale right in 35 of 37 and the buyer in 31 of 33; then 38 drawn after the rules were set,
the sale right in 25 of 30 and the buyer in 15 of 27 before the fixes they led to.
On 11 November every sale then classed "another widow" (21) and every family classed as titled (37) were read in their
entries, with 10 to 12 of each other buyer class; what they found is under each class above, and each fault is now a rule
with a test that fails without it.</p>
"""
    # A wide table scrolls in its own box, so a phone keeps the page at its width:
    # at 390px the tables ran 439 to 653px wide and the whole page was laid out at 674.
    # The box is positioned so the headers' absolute screen-reader labels stay in it
    # (unpositioned, they held the page at 477).
    body = body.replace("<table", '<div class="tw"><table').replace("</table>", "</table></div>")
    body = body.replace("<!--toc-->", pm.contents(body), 1)
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>The price of a person</title><style>{CSS}{pm.CSS}{pm.kind_css(WHAT)}</style></head><body>{pm.defs()}<main>{body}</main><script>{pm.DOTS_SCRIPT}</script><script>{SCRIPT}</script><script>{pm.SCRIPT}</script><script>{pm.TIP_SCRIPT}</script></body></html>')
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"{len(sales):,} sales -> {args.out} ({len(page) // 1024} KB)")


if __name__ == "__main__":
    main()
