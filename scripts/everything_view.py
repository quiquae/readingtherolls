#!/usr/bin/env python3
"""Prices in the Patent Rolls: everything the calendars price, one row a kind, as a page.

The owner, 11 November 2026: "let's look at price data on EVERYTHING", "how are we
deciding what is priced?", "we need this clearly outlined in the documents and shown".
Reads data/aalt/prices_everything.json, which scripts/prices_everything.py writes: every
sum given a role, a first sort by rules, read by hand by role. Each kind with enough sums
has a page of its own (scripts/price_kind_pages.py), and the two series read entry by
entry have theirs.

    python3 scripts/everything_view.py --out <page.html>
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import os
import random
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import confirmation_view as cv  # noqa: E402
import price_copies as pc  # noqa: E402
import price_kind_pages as kp  # noqa: E402
import price_maps as pm  # noqa: E402
import prices_everything as pe  # noqa: E402
import ward_marriage_view as wv  # noqa: E402

SITE = "https://readingtherolls.com/entry/"


def copied(s: dict, how: str) -> int:
    """How many priced entries the summary sets aside as copies, by how they were found."""
    return int(s.get("copies", {}).get(how, 0))
WAYS = (("takes", "What the king took", "Fines and fees for grants, licences, pardons, wards and farms."),
        ("gives", "What the king paid", "Annuities, wages, orders to pay, debts repaid, works, gifts and purchases."),
        ("between", "Between subjects", "Debts one subject acknowledged to another, enrolled on the Close Rolls."),
        ("?", "Not yet sorted", "Acts whose kind the rules do not name yet; a sum here counts only on a strong price word "
                                "or a priced role in its own words."))
UNIT = {"once": "", "a year": " a year", "a day": " a day"}
# What each role is, the words that give it, and what reading 8 to 10 of each found (11 November 2026).
ROLE_DEFS = {
    pe.PRICE_TO_KING: ("What the king charged for a grant, a licence, a pardon or a commission: a fine, a hanaper fee.",
                       "a price word before it: for, by fine of, paying, render; in an act of no named kind only a fine, "
                       "the hanaper or 'to the king'", "9 of 10"),
    pe.PAYMENT: ("Money the king paid: wages, annuities, gifts, purchases, allowances, works.",
                 "liberate, computate, allocate, to have, pay to; granting ... yearly; of the king's gift; for his expenses",
                 "7 of 8"),
    pe.DEBT_SUBJECTS: ("A debt one subject acknowledged to another, enrolled for its security.",
                       "acknowledges that he owes to; bond to ... in; indebted to ... in; recognisance for", "8 of 8"),
    pe.RENDER: ("A yearly farm or rent paid to the king for land or an office.",
                "rendering; at a farm of; paying yearly; arented at", "7 of 8"),
    pe.DEBT_KING: ("Money owed to the king: recognisances to him, arrears, sums exacted, debts pardoned.",
                   "owes to the king; exacted from; charged with; pardon ... of; arrears of the farm", "7 of 8"),
    pe.LOAN: ("Money lent, to the king or by him.", "lent; advanced; as a loan; loan of; credit; paid by him for the king",
              "8 of 8"),
    pe.FINE: ("A fine or an amercement for a trespass, an escape or a contempt.",
              "fined at; amerced in; for each escape; made fine for their trespass", "8 of 8"),
    pe.VALUE: ("What land, goods or a rent were worth: an extent, a yearly value, a rent named.",
               "value of; worth; extent; extended at; rent of; by the service of", "7 of 8"),
    pe.RATE: ("A rate or a quota of a tax, a custom or an aid.", "subsidy of; custom of; on each sack; in the tun; of the "
              "fifteenth", "8 of 8"),
    pe.LAW: ("A sum claimed at law: a plea of debt, damages, a judgment.",
             "touching a debt of; plea of debt; damages; condemned in; recovery of", "8 of 8"),
    pe.PENALTY: ("A conditional penalty.", "under a pain of; penalty of; by way of penalty", "8 of 8"),
    pe.MOVED: ("Money delivered into the wardrobe or the Exchequer, or received.",
               "delivered in the wardrobe; paid at the receipt; receipt from", "8 of 8"),
    pe.NOT_MONEY: ("No money: an editor's page reference, a membrane's number or a weight, read by the scan as money.",
                   "[p. 361l.]; MEMBRANE 28d. (d. is the dorse); 164 sacks, 13 pounds", "8 of 8"),
    pe.RECITED: ("A sum in the act a confirmation repeats: its annuity, wage, rent or price. The confirmation's own price "
                 "is its fine in the hanaper, which the confirmation page reads; where none is printed, it has none here.",
                 "an inspeximus, exemplification or ratification with no fine of its own", "16 of 16"),
    pe.UNREAD: ("A sum whose words the rules do not read yet.", "", "two samples of 40 read; what they showed became rules"),
}


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def spark(by: dict, lo: float, hi: float) -> str:
    """The median of each 50 years, on one log scale for every row."""
    pts = [(int(k), v) for k, v in sorted(by.items(), key=lambda kv: int(kv[0])) if v and v > 0]
    if len(pts) < 2:
        return ""
    x = lambda h: 4 + (h - 1200) / 250 * 112  # noqa: E731
    y = lambda v: 4 + (math.log(hi) - math.log(min(max(v, lo), hi))) / (math.log(hi) - math.log(lo)) * 22  # noqa: E731
    tip = "&#10;".join(f"{h}–{h + 49}: {wv.num(v)}" for h, v in pts)
    return (f'<svg class="spark" viewBox="0 0 120 30" width="120" height="30" role="img" aria-label="median by 50 years">'
            f'<title>{tip}</title><polyline points="{" ".join(f"{x(h):.1f},{y(v):.1f}" for h, v in pts)}"/></svg>')


def table(kinds: list, lo: float, hi: float, links: dict) -> str:
    rows = []
    for d in kinds:
        name = esc(d["kind"][:1].upper() + d["kind"][1:])
        if d["kind"] in links:
            name = f'<a href="{links[d["kind"]]}">{name}</a>'
        med = f'{wv.num(d["median"])}{UNIT.get(d["unit"], "")}' if d["median"] is not None else ""
        half = f'{wv.num(d["q1"])}–{wv.num(d["q3"])}' if d["n"] >= 4 else ""
        sample = " ".join(f'<a href="{SITE}{esc(s["slug"])}" target="_blank" rel="noopener">{esc(s["year"] or "?")}</a>'
                          for s in d["sample"])
        rows.append(f'<tr><th scope="row">{name}</th><td class="n">{d["entries"]:,}</td><td class="n">{d["priced"]:,}</td>'
                    f'<td class="n">{med}</td><td class="n">{half}</td><td>{spark(d["by_50_years"], lo, hi)}</td>'
                    f'<td class="small">{sample}</td></tr>')
    return ('<table><thead><tr><th scope="col">Kind</th><th scope="col" class="n">Entries naming money</th>'
            '<th scope="col" class="n">Priced</th><th scope="col" class="n">Median, marks</th><th scope="col" class="n">Middle half</th>'
            '<th scope="col">By 50 years, 1200–1500</th><th scope="col">Read one</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table>")


def own_row(entries: int, series: list, seed: int = 20261111) -> dict:
    """A kind with a page of its own, counted as that page counts it: its reader's entries naming a sum (each copy), the
    sums its page draws (each act once), and their median, middle half and median by 50 years."""
    s = wv.stats([r["m"] for r in series])
    halves = {}
    for h in range(1200, 1500, 50):
        v = [r["m"] for r in series if r.get("y") and h <= r["y"] < h + 50]
        if len(v) >= 5:
            halves[str(h)] = round(statistics.median(v), 3)
    sample = random.Random(seed).sample(series, min(3, len(series)))
    return {"entries": entries, "priced": len(series), "n": s["n"], "unit": "once", "median": s.get("median"),
            "q1": s.get("q1"), "q3": s.get("q3"), "by_50_years": halves,
            "sample": [{"slug": r["slug"], "year": r.get("year") or ""} for r in sample]}


def own_rows() -> dict:
    """The rows of the two kinds with pages of their own. The first sort's figures for them were other sums: on 10
    December 2026 it gave confirmations a median of 2 marks, and 60 and 90 marks in 1200-99, from sums the confirmed
    grants recite, where the confirmation page's reader gives 1.5 marks, the fee paid in the hanaper."""
    ward_rows, sales = wv.load()
    with open(cv.cp.OUT, encoding="utf-8") as fh:
        fee_rows = [r for r in csv.DictReader(fh) if r["terms"] == "fine" and r["marks"]]
    _, fees = cv.load()
    return {"ward's marriage or lands": own_row(sum(1 for r in ward_rows if r["marks"]), sales),
            pe.CONFIRMATION: own_row(len(fee_rows), fees)}


def apply_own_rows(kinds: list, own: dict) -> None:
    """Each kind with a page of its own takes its page's figures; a name the inventory does not use is an error, where
    a lookup would leave that row the first sort's figures and say nothing."""
    by_kind = {d["kind"]: d for d in kinds}
    missing = sorted(set(own) - set(by_kind))
    if missing:
        raise ValueError(f"no inventory kind named {missing}: their rows would keep the first sort's figures")
    for kind, row in own.items():
        by_kind[kind].update(row)


def roles(s: dict) -> str:
    """Every role a sum can have, priced or not, with what it means and what reading found."""
    rows = []
    for r in s["roles"]:
        means, words, read = ROLE_DEFS.get(r["role"], ("", "", ""))
        med = f'{wv.num(r["median"])}{UNIT.get(r["unit"], "")}' if r["median"] is not None else ""
        rows.append(f'<tr><th scope="row">{esc(r["role"][:1].upper() + r["role"][1:])}</th>'
                    f'<td data-l="Priced">{"yes" if r["priced"] else ""}</td><td class="n" data-l="Entries">{r["entries"]:,}</td>'
                    f'<td class="n" data-l="Median, marks">{med}</td><td data-l="What it is">{esc(means)}</td>'
                    f'<td data-l="The words that give it">{esc(words)}</td><td data-l="Read by hand">{esc(read)}</td></tr>')
    return ('<table class="defs"><caption>Every entry naming money, by the role of its sum: the priced sum where there is one, '
            'else the first sum whose role is read</caption><thead><tr><th scope="col">Role</th><th scope="col">Priced</th>'
            '<th scope="col" class="n">Entries</th><th scope="col" class="n">Median, marks</th><th scope="col">What it is</th>'
            '<th scope="col">The words that give it</th><th scope="col">Read by hand</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table>")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with open(pe.SUMMARY, encoding="utf-8") as fh:
        s = json.load(fh)
    links = {**kp.OWN_PAGE, **{kind: name for kind, _, name, _ in kp.pages()}}
    apply_own_rows(s["kinds"], own_rows())
    meds = [v for d in s["kinds"] for v in d["by_50_years"].values() if v and v > 0]
    lo, hi = min(meds), max(meds)
    parts = []
    for way, title, line in WAYS:
        ks = [d for d in s["kinds"] if d["way"] == way and d["priced"]]
        if ks:
            parts.append(f'<h2 id="{"rest" if way == "?" else way}">{esc(title)}</h2><p>{esc(line)}</p>{table(ks, lo, hi, links)}')
    unread = next((r["entries"] for r in s["roles"] if r["role"] == pe.UNREAD), 0)
    body = f"""
<nav class="also"><a href="index.html">Prices in the Patent Rolls</a></nav>
<h1>Everything the rolls price</h1>
<p class="lede">{s["entries"]:,} entries in the Patent, Close, Fine, Charter and Liberate Rolls name money; {s["priced"]:,} are
<b>priced</b>: a sum the act itself pays, owes or charges, each act counted once. {s["not_money"]:,} more name only an
editor's page reference, a membrane's number or a weight that the scan read as money.</p>
<!--toc-->
<h2 id="priced">What "priced" means</h2>
<p>Every sum in an entry is given a role from the words just before and after it. A sum is priced when its role is a price
paid to the king, a fine for an offence, a farm or yearly render, a debt to the king, a payment by the king, a loan, or a debt
between subjects. The other roles are money the act only names: the value of land or goods, a rent, a tax rate, a sum sued
for, a penalty, money moved between the king's offices. They are kept, as data of their own, but are not prices.
{unread:,} entries have a sum whose role the rules cannot read yet.</p>
{roles(s)}
<details class="how"><summary>How this was made</summary><ol>
<li><b>Searched.</b> Every canonical entry of the five rolls (a second reading of one act counts once, as the corpus counts
it), read by rules: nothing here was written by a model.</li>
<li><b>The kind.</b> From the act's opening words, the first rule to speak among the kinds of what the king took, debts
between subjects, then what he paid; an act no rule names is "not yet sorted". Each kind's page gives its rule as written.</li>
<li><b>The sum.</b> What the king took: the first sum a price word leads into, not a value, a fee, a rent or a penalty. What
he paid: the first sum that is no value or rent. Then that sum's own words give its role (the table above); a sum whose role
is no price is set aside and the entry's other sums are asked in turn. Below 3s. 4d. a price is a rent, a fee or a
misreading. The scan's "4 mark" is half a mark.</li>
<li><b>The unit.</b> Once, a day or a year, from the words after the sum.</li>
<li><b>Counted.</b> Each act once. {copied(s, pc.SECOND_SCAN):,} priced entries are a second scan of one printed book
(the same sum, the words around it agreeing 8 letters in 10, at the same place in the book) and
{copied(s, pc.ANOTHER_ROLL):,} the act on another roll (one kind and sum, not an "other" kind, within three years, naming a
person the corpus names in 50 entries or fewer); each is set aside for the entry it copies. {html.escape(pc.READ)}</li>
<li><b>Checked.</b> The roles' rules were written from 80 entries read whole, then each role was checked by reading 8 to 10
of its entries (the right-hand column); every fault found is now a rule with a test that fails without it. The kinds have
not been read entry by entry, except the two with pages of their own (wards, confirmations), whose rows give their own
readers' figures, as their pages do.</li>
</ol></details>
{"".join(parts)}
<p class="small muted">The medians are in marks (13s. 4d.); a row's line is its median by 50 years, where 5 or more were
priced, on one scale for every row. A kind's page has every sum as a dot, by period, by roll, by role, the dearest and ten
at random.</p>
"""
    body = body.replace("<table", '<div class="tw"><table').replace("</table>", "</table></div>")
    body = body.replace("<!--toc-->", pm.contents(body), 1)
    css = (wv.CSS + ".spark polyline{fill:none;stroke:var(--ink);stroke-width:1.5}.spark{display:block}"
           ".how ol{padding-left:22px}.how li{margin:0 0 8px}"
           "table.defs{font-size:14px;min-width:900px}table.defs td{min-width:12ch}"
           "@media (max-width:700px){table.defs{min-width:0}table.defs thead{display:none}"
           "table.defs tr,table.defs th,table.defs td{display:block;min-width:0;border:0;padding:2px 0}"
           "table.defs tr{border-bottom:1px solid var(--border);padding:10px 0}table.defs td.n{text-align:left}"
           "table.defs td:empty{display:none}"
           "table.defs td::before{content:attr(data-l);display:block;color:var(--ink2);font-weight:600;font-size:14px}}")
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"><title>Everything the rolls price</title><style>{css}</style></head><body><main>{body}</main>'
            f'</body></html>')
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"{sum(1 for d in s['kinds'] if d['priced'])} kinds -> {args.out}")


if __name__ == "__main__":
    main()
