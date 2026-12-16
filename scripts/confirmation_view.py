#!/usr/bin/env python3
"""The price of a confirmation, as one page: where the payers were, the new king's rush, the tariff.

The owner, 10 November 2026: "show me maps etc", after the confirmation fees
(docs/PRICE_OF_A_CONFIRMATION_2026-11-10.md). Reads
data/aalt/confirmation_prices.csv (scripts/confirmation_prices.py); the rush
counts the Patent Roll's entries per regnal year from the corpus, read-only.
Writes one self-contained HTML file. Not published: the default is the
owner's local docs folder.

    python3 scripts/confirmation_view.py --db data/rolls_current.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import math
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import confirmation_prices as cp  # noqa: E402
import confirmation_stats as cs  # noqa: E402
import price_maps as pm  # noqa: E402
import ward_marriage_prices as wmp  # noqa: E402
import ward_marriage_view as wv  # noqa: E402
from etl.db import connect  # noqa: E402

OUT = os.path.join(os.environ.get("ROLLS_NOTES_DIR", "data/notes"), "price-of-a-confirmation.html")
KINGS = {"edw1": "Edward I", "edw2": "Edward II", "edw3": "Edward III", "ric2": "Richard II", "hen4": "Henry IV",
         "hen5": "Henry V", "hen6": "Henry VI", "edw4": "Edward IV", "ric3": "Richard III", "hen7": "Henry VII"}
KINDS = {"religious": "Religious houses", "town": "Towns", "guild": "Gilds"}
ONE = {"religious": "a religious house", "town": "a town", "guild": "a gild", "person": "a person"}
PANELS = (("Edward I and II", {"edw1", "edw2"}), ("Edward III", {"edw3"}), ("Richard II", {"ric2"}),
          ("Henry IV to Richard III", {"hen4", "hen5", "hen6", "edw4", "ric3", "hen7"}))
PICKS = {"all": "Every fee", "first": "A new king's first year", "half": "Half a mark", "dear": "5 marks or more",
         "many": "Two charters or more"}
FEE_PICKS = {"all": "Every fee", "first": "A new king's first year", "many": "Two charters or more",
             "office": "An annuity or office"}
RUSH_KINGS = ("edw2", "edw3", "ric2", "hen4", "hen5", "hen6", "edw4", "ric3")
MIN_ENTRIES = 50          # a regnal year with fewer Patent Roll entries is too few for a rate
esc, num = wv.esc, wv.num


def load() -> tuple[list, list]:
    with open(cp.OUT, encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["counted"] == "1"]
    fees = []
    for r in rows:
        if r["terms"] == "fine" and r["marks"]:
            r["y"], r["m"] = (int(r["year"]) if r["year"] else None), float(r["marks"])
            r["w"] = float(r["worker_years"]) if r["worker_years"] else None
            fees.append(r)
    fees.sort(key=lambda r: (r["y"] or 0, r["slug"]))
    return rows, fees


def fee_label(r: dict) -> str:
    """The fee as written: "40s.", "1 mark", "½ mark"."""
    if abs(r["m"] - 0.5) < 1e-9:
        return "½ mark"
    m = wmp.SUM.search(cp._OCR.sub("s.", wmp.ocr_money(r["words"] or "")))
    return " ".join(m.group(0).split()) if m else f'{num(r["m"])} marks'


def fee_points(fees: list) -> list:
    one = {"religious": "A religious house", "town": "A town", "guild": "A gild", "person": "A person"}
    return [{"y": r["y"], "m": r["m"], "r": float(r["marks_1300"]) if r["marks_1300"] else None, "w": r["w"],
             "k": r["grantee_type"], "s": r["slug"], "g": one[r["grantee_type"]], "n": r["place"],
             "o": wv.ROLL.get(r["roll"], r["roll"]), "f": fee_label(r), "v": r["slug"].rsplit("-", 1)[0],
             "rg": r["king"], "t": " ".join(t for t, ok in (("first", r["first_year"] == "1"),
                                                            ("many", int(r["documents"] or 0) >= 2),
                                                            ("office", r["what"] == "annuity_or_office")) if ok)}
            for r in fees if r["y"]]


def where(fees: list) -> str:
    inst = [r for r in fees if r["grantee_type"] != "person"]
    placed = [r for r in inst if r["county"]]
    panels = []
    for label, kings in PANELS:
        items = []
        for r in (r for r in placed if r["king"] in kings and r["y"]):
            tags = {t for t, ok in (("first", r["first_year"] == "1"), ("half", abs(r["m"] - 0.5) < 1e-9),
                                    ("dear", r["m"] >= 5), ("many", int(r["documents"] or 0) >= 2)) if ok}
            name = r["place"] or r["county"]
            items.append({"county": r["county"], "href": wv.SITE + r["slug"], "kind": r["grantee_type"], "tags": tags,
                          "label": f'{r["y"]}, {name}, {fee_label(r)}',
                          "tip": (f'{r["y"]} · {KINGS.get(r["king"], r["king"])}',
                                  f'{fee_label(r)}' + (f' · {num(r["w"])} years of pay' if r["w"] else ""),
                                  f'{name}, {ONE[r["grantee_type"]]}',
                                  f'{r["county"]} · {wv.ROLL.get(r["roll"], r["roll"])}')})
        panels.append((label, items))
    return pm.figure(panels, KINDS, PICKS, hid="where", title="Who paid, and where", columns=2,
                     note=f"{len(placed)} of {len(inst):,} fees paid by a house, a town or a gild name where it was; each dot "
                          f"sits in that county, the earliest at the centre. People ({len(fees) - len(inst):,} fees) are not mapped.")


def rush(conn, rows: list) -> str:
    """Small multiples: confirmations per 1,000 Patent Roll entries, each regnal year a bar."""
    per = cs.rush(conn, rows)
    # a regnal year past the reign is a misread numeral ("88" for "38"): no bar of its own
    span = cs.regnal_years(conn)
    years = {(k, ry): v for (k, ry), v in per.items() if k in RUSH_KINGS and 1 <= ry <= span.get(k, 0)}
    shown = {k: sorted((ry, c, n) for (king, ry), (c, n) in years.items() if king == k and n >= MIN_ENTRIES)
             for k in RUSH_KINGS}
    left = sum(1 for (c, n) in years.values() if n < MIN_ENTRIES)
    top = max(1000 * c / n for v in shown.values() for _, c, n in v)
    W, H, T, B = 240, 120, 16, 16
    cards = []
    for k in RUSH_KINGS:
        v = shown[k]
        if not v:
            continue
        last = span[k]
        bw = (W - 8) / last
        first = per.get((k, 1))
        r1, rl = (v or 0 for v in cs.first_year_rates(per, k, last))
        bars = []
        for ry, c, n in v:
            rate = 1000 * c / n
            h = max(1.0, (H - T - B) * rate / top)
            x = 4 + (ry - 1) * bw
            tip = f"{KINGS[k]}, year {ry}\n{c} confirmations in {n:,} entries\n{rate:.0f} per 1,000"
            bars.append(f'<rect class="{"r1" if ry == 1 else "rn"}" x="{x + bw * .12:.1f}" y="{H - B - h:.1f}" '
                        f'width="{max(1.0, bw * .76):.1f}" height="{h:.1f}" rx="1" data-tip="{esc(tip)}"/>')
        lab = (f'<text class="lab" x="{4 + bw * .5:.1f}" y="{H - B - (H - T - B) * r1 / top - 4:.1f}">{r1:.0f}</text>'
               if first else "")
        cards.append(f'<figure class="mini"><figcaption><b>{KINGS[k]}</b><span class="muted">'
                     f'{"year 1 " + f"×{r1 / rl:.1f}" if first and rl else ""}</span></figcaption>'
                     f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="{KINGS[k]}: {r1:.0f} per 1,000 in the first year, '
                     f'{rl:.0f} later"><line class="axis" x1="0" x2="{W}" y1="{H - B}" y2="{H - B}"/>{"".join(bars)}{lab}'
                     f'<text class="tick" x="4" y="{H - 2}">1</text><text class="tick" x="{W - 4}" y="{H - 2}" '
                     f'text-anchor="end">{last}</text></svg></figure>')
    return (f'<h2 id="rush">The new king\'s rush</h2><div class="minis">{"".join(cards)}</div>'
            f'<p class="small muted">Confirmations per 1,000 Patent Roll entries, by regnal year; the first year dark. '
            f'One scale for every king. {left} years with fewer than {MIN_ENTRIES} entries are left out, and every '
            f'year past the reign, a misread numeral.</p>')


def tariff(fees: list) -> str:
    by = collections.Counter(round(r["m"], 3) for r in fees)
    labels = {m: collections.Counter(fee_label(r) for r in fees if round(r["m"], 3) == m).most_common(1)[0][0] for m in by}
    top = by.most_common(10)
    most = top[0][1]
    rows = "".join(f'<div class="hb" data-tip="{esc(f"{labels[m]}: {k:,} fees, {100 * k / len(fees):.0f}%")}">'
                   f'<span class="hb-l">{esc(labels[m])}</span><span class="hb-t"><span class="hb-b" style="width:'
                   f'{100 * k / most:.1f}%"></span></span><span class="hb-n">{100 * k / len(fees):.0f}%</span></div>'
                   for m, k in top)
    rest = len(fees) - sum(k for _, k in top)
    return (f'<h2 id="tariff">A tariff, not a price</h2><div class="hbars">{rows}</div>'
            f'<p class="small muted">The ten commonest of {len(fees):,} fees; {rest:,} are some other sum.</p>')


def who_paid(fees: list) -> str:
    """Median fee by king and by who asked, on a doubling scale; HTML, so the labels keep their size on a phone."""
    kinds = {"person": "People", **{k: v for k, v in KINDS.items() if k != "guild"}}
    lo, hi = 0.25, 32.0
    pct = lambda v: 100 * (math.log2(min(max(v, lo), hi)) - math.log2(lo)) / (math.log2(hi) - math.log2(lo))  # noqa: E731
    kings = [k for k in RUSH_KINGS if sum(1 for r in fees if r["king"] == k) >= 20]
    ticks = "".join(f'<span class="dp-tick" style="left:{pct(v):.1f}%">{num(v)}</span>' for v in (0.5, 1, 2, 4, 8, 16))
    # The dots are a picture for a pointer or a tap; the figures are in the table under it. As 12px Tab
    # stops, two medians a few pixels apart (Henry V's towns and houses) were targets too close to tell apart.
    rows, cells = [], []
    for k in kings:
        dots, row = [], []
        for off, (kind, label) in zip((-5, 0, 5), kinds.items()):
            v = [r["m"] for r in fees if r["king"] == k and r["grantee_type"] == kind]
            if len(v) >= 5:
                med = statistics.median(v)
                tip = f"{KINGS[k]}, {label.lower()}\nmedian {num(med)} marks over {len(v)} fees"
                dots.append(f'<span class="dp-dot s-{kind}" style="left:{pct(med):.1f}%;top:calc(50% + {off}px)" '
                            f'data-tip="{esc(tip)}"></span>')
            row.append(f'<td class="n">{num(statistics.median(v))} <span class="muted">({len(v)})</span></td>'
                       if len(v) >= 5 else '<td class="n"></td>')
        rows.append(f'<div class="dp-row"><span class="dp-name">{KINGS[k]}</span><span class="dp-track">{"".join(dots)}'
                    f'</span></div>')
        cells.append(f'<tr><th scope="row">{KINGS[k]}</th>{"".join(row)}</tr>')
    figures = (f'<details><summary>The figures</summary><div class="tw"><table class="num"><caption>The median fee in marks (the fees '
               f'counted)</caption><thead><tr><th scope="col">King</th>'
               + "".join(f'<th scope="col" class="n">{esc(v)}</th>' for v in kinds.values())
               + f'</tr></thead><tbody>{"".join(cells)}</tbody></table></div></details>')
    key = "".join(f'<span class="key"><svg width="12" height="12" aria-hidden="true"><circle class="d-{k}" cx="6" cy="6" '
                  f'r="5"/></svg>{esc(v)}</span>' for k, v in kinds.items())
    return (f'<h2 id="who">Who paid more</h2><div class="legend">{key}</div><figure class="chart-wrap dp" aria-hidden="true">'
            f'<div class="dp-row dp-axis"><span class="dp-name"></span><span class="dp-track">{ticks}</span></div>'
            f'{"".join(rows)}</figure><p class="small muted">The median fee in marks, on a doubling scale; a dot where there '
            f'are 5 fees or more.</p>{figures}')


CSS = """
:root{--religious:#2a78d6;--town:#e34948;--guild:#863397;--person:#6b6a65}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){--religious:#3987e5;--town:#e66767;--guild:#9247a6;--person:#9a988f}}
:root[data-theme="dark"]{--religious:#3987e5;--town:#e66767;--guild:#9247a6;--person:#9a988f}
.d-person{fill:var(--person)}.s-person{background:var(--person)}
.minis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
@media (max-width:900px){.minis{grid-template-columns:repeat(2,1fr)}}
.mini{margin:0;background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:8px 8px 4px}
.mini figcaption{display:flex;justify-content:space-between;align-items:baseline;font-size:14px;margin:0 2px 2px}
.mini svg{display:block;width:100%;height:auto}
.r1{fill:var(--ink)}.rn{fill:var(--ink2);opacity:.45}@media (hover:hover){.r1:hover,.rn:hover{opacity:1;fill:var(--town)}}
.hbars{display:grid;gap:6px;max-width:640px}
.hb{display:grid;grid-template-columns:84px 1fr 44px;align-items:center;gap:10px;font-size:14px}
.hb-l{text-align:right;font-variant-numeric:tabular-nums}.hb-n{color:var(--ink2);font-variant-numeric:tabular-nums}
.hb-t{display:block;height:14px}.hb-b{display:block;height:14px;border-radius:0 4px 4px 0;background:var(--ink2)}
@media (hover:hover){.hb:hover .hb-b{background:var(--ink)}}
.dp{padding:10px 16px 14px}.dp-row{display:grid;grid-template-columns:96px 1fr;align-items:center;height:30px}
.dp-name{font-size:14px;color:var(--ink2);text-align:right;padding-right:12px}
.dp-track{position:relative;height:100%;border-bottom:1px solid var(--grid)}
.dp-axis{height:22px}.dp-axis .dp-track{border:0}
.dp-tick{position:absolute;top:0;transform:translateX(-50%);font-size:14px;color:var(--muted);font-variant-numeric:tabular-nums}
.dp-dot{position:absolute;width:12px;height:12px;border-radius:50%;transform:translate(-50%,-50%);
box-shadow:0 0 0 1.5px var(--surface);cursor:default}
.dp-dot:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
@media (max-width:480px){.minis{grid-template-columns:1fr}.dp-row{grid-template-columns:78px 1fr}}
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    rows, fees = load()
    per = cs.rush(conn, rows)
    r5 = per.get(("hen5", 1), (0, 1))
    half = sum(1 for r in fees if abs(r["m"] - 0.5) < 1e-9)
    years = [r["y"] for r in fees if r["y"]]
    body = f"""
<nav class="also"><a href="price-of-a-person.html">The price of a person</a></nav>
<h1>The price of a confirmation</h1>
<p class="lede">What the chancery charged to confirm an older grant, {min(years)} to {max(years)}, as the calendared rolls record it.
Read from the entries by rules; each confirmation counted once.</p>
<p><b>What a confirmation is.</b> A church, a town or a person brought an older grant to the king's chancery: a charter, letters
patent, an agreement. The king's new letters recited it ("we have inspected", <i>inspeximus</i>) and confirmed it, so that it held
under him too, and a new king was asked most. The chancery charged for the letters, and the calendar often notes the fee at the
end: "For ½ mark paid in the hanaper." That fee is the price on this page.</p>
<div class="tiles">
<div class="tile"><b>{len(fees):,}</b><span>fees, of {len(rows):,} confirmations</span></div>
<div class="tile"><b>{num(statistics.median(r["m"] for r in fees))} marks</b><span>the median fee</span></div>
<div class="tile"><b>{100 * half / len(fees):.0f}%</b><span>were half a mark, the commonest fee</span></div>
<div class="tile"><b>{1000 * r5[0] / r5[1]:.0f}</b><span>confirmations per 1,000 entries in Henry V's first year</span></div>
</div>
<!--toc-->
<h2 id="every">Every fee</h2>
{wv.chart(fee_points(fees), {**KINDS, "person": "People"}, FEE_PICKS, wv.trends_of("every_fees"),
          wv.opening_line(wv.trends_of("every_fees"), "reigns"), "fee")}
<h2 id="what">What was confirmed, and who asked</h2>
<p>A first sort, by the words that open each confirmation and name who asked; rules, not yet read by hand.</p>
<div class="tw">{wv.seg_table(fees, lambda r: r["grant"], {**{k: k[:1].upper() + k[1:] for k, _ in cp.GRANT_KINDS},
                                             "something else, or not said": "Something else, or not said"}, "The fee by what was confirmed",
                         unit="Fees", first="What")}</div>
<div class="tw">{wv.seg_table(fees, lambda r: r["asker"], {**{k: k[:1].upper() + k[1:] for k, _ in cp.ASKERS},
                                             "another person": "Another person"}, "The fee by who asked",
                         unit="Fees", first="Who")}</div>
{where(fees)}
{rush(conn, rows)}
{tariff(fees)}
{who_paid(fees)}
<h2 id="how">How it was read</h2>
<p class="small">Rules, not a model: <code>scripts/confirmation_prices.py</code>; the tests are in <code>scripts/confirmation_stats.py</code>
and <code>docs/PRICE_OF_A_CONFIRMATION_2026-11-10.md</code>. The fee is the last "By fine of" or "paid in the hanaper" in the entry.
The scan reads ½ as 4: "For 4 mark paid" is half a mark.</p>
"""
    kinds = {**KINDS, "person": "People"}
    body = body.replace("<!--toc-->", pm.contents(body), 1)
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"><title>The price of a confirmation</title><style>{wv.CSS}{pm.CSS}{CSS}{pm.kind_css(kinds)}'
            f'</style></head><body>{pm.defs()}<main>{body}</main><script>{pm.DOTS_SCRIPT}</script><script>{wv.SCRIPT}</script><script>{pm.SCRIPT}</script><script>{pm.TIP_SCRIPT}</script>'
            f'</body></html>')
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"{len(fees):,} fees -> {args.out} ({len(page) // 1024} KB)")


if __name__ == "__main__":
    main()
