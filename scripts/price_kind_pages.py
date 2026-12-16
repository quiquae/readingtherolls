#!/usr/bin/env python3
"""Prices in the Patent Rolls: a page for each kind of price, and how it was made.

The owner, 11 November 2026: "for each price category we want more information,
akin to the wardship ones", "dropdowns explaining how we generated all of this for
each category", "this needs to be scholarly". Reads data/prices.nosync/everything.csv,
which scripts/prices_everything.py writes; writes one page for each kind with 100 or
more sums in its main unit. The ward and confirmation kinds have pages of their own,
read entry by entry; these are the first sort, by rules, and say so.

    python3 scripts/price_kind_pages.py --out-dir <dir>
"""
from __future__ import annotations

import argparse
import collections
import csv
import html
import json
import os
import random
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import price_copies as pc  # noqa: E402
import price_maps as pm  # noqa: E402
import prices_everything as pe  # noqa: E402
import ward_marriage_prices as wmp  # noqa: E402
import ward_marriage_view as wv  # noqa: E402
import what_the_rolls_price as first  # noqa: E402

SITE = "https://readingtherolls.com/entry/"
MIN_N = 100
OWN_PAGE = {"ward's marriage or lands": "price-of-a-person.html", "confirmation of a charter": "price-of-a-confirmation.html"}
# The rolls by what they record, three colours (red, purple, blue; checked for colour blindness, light and dark).
GROUPS = {"pc": "Patent and Charter Rolls", "cl": "Close and Liberate Rolls", "fi": "Fine Rolls"}
GROUP_OF = {"patent": "pc", "charter": "pc", "close": "cl", "liberate": "cl", "fine": "fi"}
CSS = """:root{--pc:#d6402e;--cl:#b277d6;--fi:#1b4f91}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){--pc:#e8604f;--cl:#9150c8;--fi:#5593da}}
.how ol{padding-left:22px}.how li{margin:0 0 8px}.how code{font-size:14px;overflow-wrap:anywhere}.refs{font-size:14px}"""
UNSORTED = ("Acts the rules do not yet name by kind. A sum here counts only on a strong price word (a fine, the hanaper, "
            "'paid to the king') or a role its own words give; 5 of 10 bare 'for N' here were read as no price.")
# What each act was, and where the scholarship on it starts. Only works the author has checked exist are named.
NOTES = {
    "mortmain licence": (
        "A licence to give land or rent to the church in mortmain. The Statute of Mortmain (De viris religiosis, 1279) forbade "
        "such gifts without the king's leave; from then a gift needed a licence, usually after an inquisition ad quod damnum, "
        "and a fine bought it. The licence states the gift's yearly value: that is the donation's value, not a price, and is "
        "counted apart (a value or a rent).",
        "Sandra Raban, Mortmain Legislation and the English Church, 1279-1500 (Cambridge, 1982)."),
    "a commission (its fee)": (
        "A commission a party sued out: of oyer and terminer, to inquire, to deliver a gaol. The sum read is the fee for the "
        "letters, paid in the hanaper; the damages a plea concerns are a sum sued for.",
        "R. W. Kaeuper, 'Law and order in fourteenth-century England: the evidence of special commissions of oyer and "
        "terminer', Speculum 54 (1979)."),
    "custody or farm of lands": (
        "The keeping of lands in the king's hand (escheats, forfeitures, the lands of minors) committed for a yearly farm, "
        "often the lands' extent: a rent to the Exchequer, read a year.", ""),
    "pardon: other": (
        "A pardon of a trespass, a debt or a contempt, bought by a fine. Pardons of outlawry, of felony and of land acquired "
        "without licence are kinds of their own.",
        "Helen Lacey, The Royal Pardon: Access to Mercy in Fourteenth-Century England (York, 2009)."),
    "a commitment, other": ("The keeping of land, an office or a house committed for a yearly render or a sum, mostly on the "
                            "Fine Rolls.", ""),
    "a licence, other": ("Any other licence: to hunt, to empark, to assign a rent, to go abroad. The fine bought it.", ""),
    "licence to alienate land held in chief": (
        "A tenant in chief needed the king's licence to grant away land held of him. From 1327 (1 Edward III, st. 2, c. 12) "
        "land alienated without one was pardoned for a fine rather than forfeited; that pardon is a kind of its own.", ""),
    "market, fair or free warren": (
        "A grant of a market, a fair, or free warren (the sole right to hunt small game on one's demesne), by charter and "
        "for a fine.",
        "Samantha Letters, Gazetteer of Markets and Fairs in England and Wales to 1516 (List and Index Society, 2003)."),
    "custody of a house in vacancy": (
        "The king, as patron, kept a religious house's temporalities while it had no head; the convent often bought its "
        "own keeping for a sum.", ""),
    "pardon: land acquired without licence": (
        "A pardon for land acquired or granted away without the licence the Statute of Mortmain or tenure in chief "
        "required, bought by a fine.", "Raban (1982)."),
    "widow's licence to marry": (
        "A tenant in chief's widow could not be made to remarry (Magna Carta, 1215, cl. 8) but needed the king's licence "
        "to do so; the fine bought it.",
        "Sue Sheridan Walker, 'Widow and ward: the feudal law of child custody in medieval England', Feminist Studies 3 "
        "(1976)."),
    "exemption": ("Exemption for life from juries, assizes and inquests, or from office as sheriff, coroner or escheator, "
                  "bought by a fine.", ""),
    "a debt to the king (recognisance)": ("A debt acknowledged to the king and enrolled, to be levied of the debtor's lands "
                                          "and chattels if unpaid.", ""),
    "wages, by the day": (
        "Wages the king paid by the day: keepers of parks, gaols and castles, watchmen, soldiers, sailors, his yeomen and "
        "serjeants. Read a day.",
        "C. Given-Wilson, The Royal Household and the King's Affinity: Service, Politics and Finance in England, 1360-1413 "
        "(New Haven, 1986)."),
    "an order to pay": ("A writ to pay or allow money: liberate (pay), computate and allocate (allow in an account), and "
                        "orders to the Exchequer, a sheriff or a keeper. The sum is the payment.", ""),
    "an annuity or pension": (
        "An annuity or pension, mostly for life, at the Exchequer or out of a county's issues: how the king retained "
        "servants, knights and followers. Read a year.",
        "J. M. W. Bean, From Lord to Patron: Lordship in Late Medieval England (Manchester, 1989); Given-Wilson (1986)."),
    "a debt or loan repaid": (
        "The king repaying what he borrowed or owed: Italian and English merchants, magnates, towns, servants' wages in "
        "arrear.",
        "R. W. Kaeuper, Bankers to the Crown: The Riccardi of Lucca and Edward I (Princeton, 1973); E. B. Fryde, William "
        "de la Pole: Merchant and King's Banker (London, 1988)."),
    "the king's works": ("Building and repairing the king's castles, houses, walls, bridges and mills.",
                         "H. M. Colvin (ed.), The History of the King's Works (London, 1963-82)."),
    "a gift or alms": ("The king's gifts of grace and his alms, to persons and religious houses.", ""),
    "the king's purchases": (
        "What the king bought or took by prise: wine, cloth, wax, horses, victuals.",
        "J. R. Maddicott, The English Peasantry and the Demands of the Crown, 1294-1341 (Past and Present Supplement 1, "
        "1975)."),
    "a private debt (recognisance)": (
        "A debt one subject acknowledged to another, enrolled on the Close Rolls for its security: to be levied of his "
        "lands and chattels if unpaid. Many are loans or the price of land; some secure a bargain.",
        "Pamela Nightingale, 'Monetary contraction and mercantile credit in later medieval England', Economic History "
        "Review 43 (1990)."),
}
SUM_RULE = {
    "takes": "the first sum a price word leads into (for, by fine of, paying, render), not the value of land, a fee, a rent "
             "or a penalty, and at least 3s. 4d.",
    "gives": "the first sum that is not the value or rent of land",
    "between": "the debt acknowledged",
    "?": "a sum with a strong price word (a fine, the hanaper, 'paid to the king') or a priced role in its own words",
}
CHECKED = ("The roles were checked by reading 8 to 10 entries of each, the latest reading after the last change: a price "
           "paid to the king 9 of 10, a payment by the king 7 of 8, a farm or render 7 of 8, a debt to the king 7 of 8, a "
           "value or rent 7 of 8; a debt between subjects, a loan, a fine for an offence, a sum sued for, a tax, a penalty, "
           "money moved and not money 8 of 8 each. This kind has not been read entry by entry.")


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def slug_of(kind: str) -> str:
    return "price-of-" + re.sub(r"[^a-z]+", "-", kind.lower()).strip("-") + ".html"


def rule_of(kind: str, way: str) -> str:
    """The regular expression that puts an entry in this kind, as written."""
    for table in (first.KINDS, pe.TAKES_TOO, pe.BETWEEN, pe.GIVES):
        for k, rx in table:
            if k == kind:
                return rx.pattern
    for w, k, rx in pe.REST:
        if k == kind:
            return rx.pattern
    return ""


def load() -> dict:
    """{kind: [rows]} of every entry naming money, from the inventory's CSV."""
    by = collections.defaultdict(list)
    with open(pe.CSV_OUT, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["role"] != pe.NOT_MONEY:
                by[r["kind"]].append(r)
    return by


def main_unit(rows: list) -> str:
    units = collections.Counter(r["unit"] for r in rows if r["pence"])
    return units.most_common(1)[0][0] if units else ""


def points(rows: list, unit: str, series: dict) -> list:
    base = series.get(wmp.BASE_YEAR)
    out = []
    for r in rows:
        if not (pe.once(r) and r["unit"] == unit and r["year"]):
            continue
        y, p = int(r["year"]), int(r["pence"])
        s = series.get(y)
        out.append({"y": y, "m": round(p / 160, 3), "r": round(p / 160 * base[0] / s[0], 3) if s and base else None,
                    "w": round(p / 240 / s[1], 4) if s else None, "k": GROUP_OF.get(r["roll"], "pc"), "s": r["slug"],
                    "g": r["role"], "n": " ".join(r["words"].split()[:8]), "o": GROUPS[GROUP_OF.get(r["roll"], "pc")],
                    "v": r["slug"].rsplit("-", 1)[0], "rg": "", "t": ""})
    return out


def table(head: tuple, rows: list, caption: str, cls: str = "num") -> str:
    """A label and its figures, the table as narrow as its figures: at 100% the eye
    crossed 1,000px from a label to its numbers."""
    th = "".join(f'<th scope="col"{" class=\"n\"" if i else ""}>{esc(h)}</th>' for i, h in enumerate(head))
    body = "".join("<tr>" + "".join((f'<th scope="row">{c}</th>' if i == 0 else f'<td class="n">{c}</td>')
                                     for i, c in enumerate(row)) + "</tr>" for row in rows)
    return f'<table class="{cls}"><caption>{esc(caption)}</caption><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>'


def by_period(pts: list) -> str:
    rows = []
    for h in range(1200, 1500, 50):
        v = [p["m"] for p in pts if h <= p["y"] < h + 50]
        if v:
            s = wv.stats(v)
            rows.append((f'<span class="nw">{h}–{h + 49}</span>', f"{s['n']:,}", wv.num(s["median"]), f"{wv.num(s['q1'])}–{wv.num(s['q3'])}"))
    return table(("Years", "Sums", "Median, marks", "Middle half"), rows, "By 50 years")


def by_group(pts: list) -> str:
    rows = []
    for k, label in GROUPS.items():
        v = [p["m"] for p in pts if p["k"] == k]
        if v:
            s = wv.stats(v)
            rows.append((label, f"{s['n']:,}", wv.num(s["median"]), f"{wv.num(s['q1'])}–{wv.num(s['q3'])}"))
    return table(("Rolls", "Sums", "Median, marks", "Middle half"), rows, "By the rolls they are on")


def by_role(rows: list) -> str:
    c = collections.Counter(r["role"] for r in rows)
    out = [(esc(role), f"{n:,}", "yes" if role in pe.PRICED_ROLES else "") for role, n in c.most_common()]
    return table(("What the sum is", "Entries", "Priced"), out, "Every entry of this kind naming money, by its sum's role")


# The other money a kind's acts name, as a series of its own: for mortmain, what was given.
OTHER_TITLE = {"mortmain licence": "What was given: the yearly value of the gifts",
               "pardon: land acquired without licence": "The land: its yearly value",
               "licence to alienate land held in chief": "The land: its yearly value"}


def other_money(kind: str, rows: list) -> str:
    """The commonest money in these acts that is no price (a value, a rent, a sum sued for), by 50 years."""
    by = collections.defaultdict(list)
    for r in rows:
        if r.get("other_pence") and r["year"]:
            by[(r["role"], r["other_unit"])].append(r)
    if not by:
        return ""
    (role, unit), rs = max(by.items(), key=lambda kv: len(kv[1]))
    if len(rs) < 50:
        return ""
    pts = [{"y": int(r["year"]), "m": int(r["other_pence"]) / 160} for r in rs]
    s = wv.stats([p["m"] for p in pts])
    title = OTHER_TITLE.get(kind, f"The other money: {role}")
    return (f'<h2 id="other">{esc(title)}</h2><p>{len(rs):,} entries of this kind name {esc(role)} where they name no price: '
            f'a median {wv.num(s["median"])} marks{"" if unit == "once" else " " + esc(unit)}, the middle half '
            f'{wv.num(s["q1"])}–{wv.num(s["q3"])}. It is not a price: it says what the act concerned, not what was paid.</p>'
            + by_period(pts).replace("By 50 years", f"{esc(role[:1].upper() + role[1:])}, by 50 years"))


def entries(rows: list, unit: str, caption: str) -> str:
    out = []
    for r in rows:
        words = esc(" ".join(r["words"].split()[:16]))
        out.append(f'<tr><th scope="row">{esc(r["year"] or "?")}</th><td class="n">{wv.num(int(r["pence"]) / 160)}'
                   f'{"" if unit == "once" else " " + esc(unit)}</td><td>{esc(GROUPS[GROUP_OF.get(r["roll"], "pc")])}</td>'
                   f'<td><a href="{SITE}{esc(r["slug"])}" target="_blank" rel="noopener">{words}</a></td></tr>')
    return (f'<table><caption>{esc(caption)}</caption><thead><tr><th scope="col">Year</th><th scope="col" class="n">Marks</th>'
            f'<th scope="col">Rolls</th><th scope="col">The entry</th></tr></thead><tbody>{"".join(out)}</tbody></table>')


def how(kind: str, way: str, rows: list, unit: str, pts: list) -> str:
    """The dropdown: how the rows of this kind were found, read, counted and checked."""
    priced = [r for r in rows if pe.once(r)]
    copies = collections.Counter(r["copy_how"] for r in rows if r.get("copy_of"))
    rule = rule_of(kind, way)
    found = (f"the entries whose opening words this kind's rule matches, the first rule to speak among the kinds tried in "
             f"order (what the king took, then debts between subjects, then what he paid)" if way != "?" else
             "the entries no kind's rule matched, named by their first word")
    return f"""<details class="how"><summary>How this was made</summary><ol>
<li><b>Searched.</b> Every canonical entry of the Patent, Close, Fine, Charter and Liberate Rolls (a second reading of the
same act is counted once, as the corpus does). Here: {found}. {len(rows):,} of them name money.</li>
<li><b>The sum.</b> For this kind: {esc(SUM_RULE.get(way, SUM_RULE['?']))}. Then the words just before and after that sum are
asked what it is (its role): a sum whose role is no price (the value or rent of land, a tax, a sum sued for, a penalty, money
moved, a page reference) is set aside, and the entry's other sums are asked in turn. {len(priced):,} are priced, each act
once.</li>
<li><b>The unit.</b> Once, a day or a year, from the words after the sum ("a day", "yearly", "for life ... at the
Exchequer"). This page shows the {len(pts):,} sums paid {esc(unit)}; the others are in the table of roles.</li>
<li><b>Counted.</b> Each act once. {copies[pc.SECOND_SCAN]:,} priced entries here are a second scan of one printed book
(the same sum, the words around it agreeing 8 letters in 10, at the same place in the book) and {copies[pc.ANOTHER_ROLL]:,}
the act on another roll (a grant and the order to pay it: one kind and sum, not an "other" kind, within three years,
naming a person the corpus names in 50 entries or fewer). Each is set aside for the entry it copies. {esc(pc.READ)} A
copy these rules cannot see is here twice, and an act recited years later is here again.</li>
<li><b>Real terms.</b> "At 1300 prices" divides by Gregory Clark's price index; "years of pay" by a worker's yearly
earnings in his series (MeasuringWorth).</li>
<li><b>The line.</b> Each line the chart offers was scored on whole calendar volumes it never saw (10 folds, three times
over, by scripts/price_models.py): one median of all the sums, each 50 years' median, each reign's, and the curve, a
local median whose width was chosen inside each fold. A line's score is the typical factor by which it misses a sum (the
geometric mean of the factor between the line and each sum held out), the error a median keeps. The chart opens on the
simplest line within one standard error of the best (Breiman and others, 1984), so a line that only follows noise is not
drawn. The 50-year table below is for citing: its edges are round numbers, not changes.</li>
<li><b>Read by hand.</b> {esc(CHECKED)}</li>
</ol>
<p class="small">The rule for the kind, as written (a regular expression, matched in the first 420 characters):</p>
<p class="small"><code>{esc(rule) or "none: the act's first word"}</code></p></details>"""


def page(kind: str, way: str, rows: list, series: dict, rng: random.Random) -> str | None:
    unit = main_unit(rows)
    pts = points(rows, unit, series)
    if len(pts) < MIN_N:
        return None
    priced = [r for r in rows if pe.once(r) and r["unit"] == unit and r["year"]]
    s = wv.stats([p["m"] for p in pts])
    years = [p["y"] for p in pts]
    what, refs = NOTES.get(kind, (UNSORTED, ""))
    dear = sorted(priced, key=lambda r: -int(r["pence"]))[:10]
    sample = rng.sample(priced, min(10, len(priced)))
    trend = (wv.trends_of("kinds") or {}).get(kind)
    for p in pts:                       # a sum dated by its year alone sits in the reign its year's middle falls in
        p["rg"] = next((c for c, _, a, b in (trend or {}).get("spans", []) if a <= p["y"] + 0.5 < b), "")
    chart = wv.chart(pts, GROUPS, {"all": "All"}, trend, wv.opening_line(trend, "b50"), "sum")
    # The ward page's note on its own chart names a section this page has not.
    chart = re.sub(r'<p class="muted small">Goods prices.*?</p>',
                   '<p class="muted small">Goods prices hardly moved, so "at 1300 prices" looks like marks; pay rose about x2.5 '
                   'by 1440, so years of pay sit lower after 1350.</p>', chart, count=1, flags=re.S)
    title = kind[:1].upper() + kind[1:]
    body = f"""
<nav class="also"><a href="index.html">Prices in the Patent Rolls</a> · <a href="prices-everything.html">Everything the rolls price</a></nav>
<h1>{esc(title)}</h1>
<p class="lede">{esc(what)}</p>
{f'<p class="refs">Further reading: {esc(refs)}</p>' if refs else ''}
<div class="tiles">
<div class="tile"><b>{len(pts):,}</b><span>sums paid {esc(unit)}, {min(years)} to {max(years)}</span></div>
<div class="tile"><b>{wv.num(s["median"])}</b><span>median, marks{"" if unit == "once" else " " + esc(unit)}</span></div>
<div class="tile"><b>{wv.num(s["q1"])}–{wv.num(s["q3"])}</b><span>the middle half, marks</span></div>
<div class="tile"><b>{len(rows):,}</b><span>entries of this kind naming money</span></div>
</div>
<!--toc-->
{how(kind, way, rows, unit, pts)}
<h2 id="every">Every sum</h2>
{chart}
<h2 id="time">Over time</h2>
<p>Medians of 50 years, for citing, with how many sums each holds; a period's edges are round numbers, not changes.</p>
{by_period(pts)}
<h2 id="rolls">By the rolls</h2>
<p>The Patent and Charter Rolls hold grants and licences under the great seal; the Close and Liberate Rolls, writs and orders
(the Liberate Rolls were split from the Close Rolls for writs of payment); the Fine Rolls, fines and commitments. A trend can
be a change of roll or of calendar: read it beside this table.</p>
{by_group(pts)}
<h2 id="roles">What the sums are</h2>
{by_role(rows)}
{other_money(kind, rows)}
<h2 id="dearest">The dearest</h2>
<p>The largest sums are where a rule's faults show first: read the entry before quoting one.</p>
{entries(dear, unit, "The 10 largest sums")}
<h2 id="sample">Ten at random</h2>
{entries(sample, unit, "Ten drawn at random (seed 20261111), to read")}
"""
    head = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"><title>{esc(title)}</title><style>{wv.CSS}{pm.CSS}{CSS}{pm.kind_css(GROUPS)}</style></head>')
    body = body.replace("<table", '<div class="tw"><table').replace("</table>", "</table></div>")
    body = body.replace("<!--toc-->", pm.contents(body), 1)
    return (f'{head}<body>{pm.defs()}<main>{body}</main><script>{pm.DOTS_SCRIPT}</script><script>{wv.SCRIPT}</script><script>{pm.SCRIPT}</script>'
            f'<script>{pm.TIP_SCRIPT}</script></body></html>')


def pages() -> list:
    """[(kind, way, file, rows)] for every kind with a page here."""
    by = load()
    ways = {}
    with open(pe.SUMMARY, encoding="utf-8") as fh:
        for d in json.load(fh)["kinds"]:
            ways[d["kind"]] = d["way"]
    out = []
    for kind, rows in by.items():
        if kind in OWN_PAGE:
            continue
        unit = main_unit(rows)
        if sum(1 for r in rows if pe.once(r) and r["unit"] == unit and r["year"]) >= MIN_N:
            out.append((kind, ways.get(kind, "?"), slug_of(kind), rows))
    return sorted(out, key=lambda k: -len(k[3]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    series = wmp.load_series()
    rng = random.Random(20261111)
    written = []
    for kind, way, name, rows in pages():
        p = page(kind, way, rows, series, rng)
        if p:
            with open(os.path.join(args.out_dir, name), "w", encoding="utf-8") as fh:
                fh.write(p)
            written.append(name)
    print(f"{len(written)} kind pages -> {args.out_dir}")


if __name__ == "__main__":
    main()
