#!/usr/bin/env python3
"""Lost letters, as one private page: when, where, what and whose, and the copies they caused.

The owner, 16-17 November 2026: "for each can we have a littl eprivate map of
it", then "i want more data on lost letters over time etc on the html" and
"should link to entry in a more full way". Reads data/aalt/lost_letters.csv
(scripts/lost_letters.py); counts copies and entries from the corpus,
read-only. Shares the page shell, reading panel and charts of
scripts/findings_maps.py. Writes one self-contained HTML file to the owner's
local docs folder. Not published.

    python3 scripts/lost_letters_view.py --db data/rolls_current.db
"""
from __future__ import annotations

import argparse
import csv
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import findings_maps as fm  # noqa: E402
import lost_letters as ll  # noqa: E402
import price_maps as pm  # noqa: E402
import ward_marriage_view as wv  # noqa: E402
from etl.db import connect  # noqa: E402

OUT = os.path.join(os.environ.get("ROLLS_NOTES_DIR", "data/notes"), "lost-letters.html")
KINGS = fm.KINGS
KINDS = {"war": "War", "fire": "Fire", "theft": "Theft", "lost": "Lost, or not said how"}
STACK = ("lost", "theft", "fire", "war")      # bottom to top
PICKS = {"all": "Every one", "sworn": "Sworn in Chancery", "pay": "An annuity or office", "pardon": "A pardon",
         "house": "A house or town", "old": "Over 50 years old"}
PANELS = fm.PERIODS
REPLACED = ("copied", "granted again")
esc = wv.esc


def load() -> list:
    with open(ll.OUT, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def kind(r: dict) -> str:
    return r["cause"] if r["cause"] in ("war", "fire", "theft") else "lost"


def tags(r: dict) -> set:
    return {t for t, ok in (("sworn", r["sworn"] in ("oath", "both")),
                            ("pay", r["what"] in ("an annuity or wages", "an office or keeping")),
                            ("pardon", r["what"] == "a pardon"),
                            ("house", r["holder"] in ("a religious house", "a town")),
                            ("old", r["lag_years"] != "" and int(r["lag_years"]) > 50)) if ok}


def chips(picks: dict, attr: str) -> str:
    return "".join(f'<button type="button" class="pill chip" data-{attr}="{k}" aria-pressed="{str(i == 0).lower()}">'
                   f'{esc(v)}</button>' for i, (k, v) in enumerate(picks.items()))


def key() -> str:
    return '<div class="legend">' + "".join(f'<span class="key"><i class="sw s-{k}"></i>{esc(v)}</span>'
                                            for k, v in KINDS.items()) + "</div>"


def over_time(conn, rows: list) -> str:
    items = [[int(r["year"]) // 10 * 10, kind(r), " ".join(sorted(tags(r)))] for r in rows if r["year"]]
    return key() + fm.columns(
        "time", "Over time", chips(PICKS, "tpick"), fm.decade_cols(STACK),
        {"items": items, "order": list(KINDS), "kinds": KINDS, "per": fm.per_decade(conn)},
        "Lost documents by the decade of the entry, coloured by how they were lost. Per 1,000 entries counts every "
        "roll; a decade with fewer than 1,000 entries is left blank.", "stacked")


def static_cols(keys: list, cells: dict, stacks: tuple, label, title: str, note: str, hid: str) -> str:
    """Columns drawn here, not by script: cells key -> (stack values, tip)."""
    top = max((sum(v) for v, _ in cells.values()), default=0) or 1
    cols = []
    for k in keys:
        vals, tip = cells.get(k, ((0,) * len(stacks), ""))
        segs = "".join(f'<i class="s-{s}" style="height:{100 * v / top:.1f}%"{"" if v else " hidden"}></i>'
                       for s, v in zip(stacks, vals))
        cols.append(f'<div class="tc" data-tip="{esc(tip)}"><span class="tc-n">{label(k, vals) if sum(vals) else ""}</span>'
                    f'<span class="tc-s">{segs}</span><span class="tc-x">{k}</span></div>')
    return (f'<h2 id="{hid}">{esc(title)}</h2><div class="tcols" style="grid-template-columns:repeat({len(keys)},minmax(0,1fr))">'
            f'{"".join(cols)}</div><p class="small muted">{note}</p>')


def sworn(rows: list) -> str:
    rep = [r for r in rows if r["act"] in REPLACED and r["year"]]
    cells = {}
    for d in fm.DECADES:
        rs = [r for r in rep if int(r["year"]) // 10 * 10 == d]
        if len(rs) >= 3:
            s = sum(r["sworn"] in ("oath", "both") for r in rs)
            cells[d] = ((100 * s / len(rs),), f"{d}s\n{s} of {len(rs)} replacements sworn in Chancery")
    return static_cols(list(fm.DECADES), cells, ("b",), lambda k, v: f"{v[0]:.0f}%", "Sworn in Chancery",
                       "The share of copies and new grants made on the loser's oath, by decade; decades with three or "
                       "more.", "sworn")


def wave(conn, rows: list) -> str:
    years = list(range(1461, 1486))
    per = ll.copies(conn, {r["slug"] for r in rows}, tuple((str(y), None, (y, y)) for y in years))
    cells = {int(lab): ((1000 * lost / n, 1000 * (ex - lost) / n),
                        f"{lab}\n{ex} copies in {n:,} entries: {1000 * ex / n:.1f} per 1,000\n{lost} for lost letters")
             for lab, n, ex, lost in per if n >= 100}
    return static_cols(years, cells, ("dark", "light"), lambda k, v: f"{sum(v):.0f}", "Edward IV, year by year",
                       "Copies per 1,000 Patent Roll entries; dark: for lost letters. He fled in October 1470 and "
                       "came back in March 1471.", "wave")


def grids(rows: list) -> str:
    cols = [c for c, _ in fm.REIGNS]
    out = []
    for field, title, hid in (("what", "What was lost", "what"), ("holder", "Who lost it", "who"),
                              ("cause", "How", "how")):
        order = [k for k, _ in sorted(((k, sum(r[field] == k for r in rows)) for k in {r[field] for r in rows}),
                                      key=lambda kv: -kv[1])]
        grid_rows = []
        for k in order:
            cells = {}
            for col, kings in fm.REIGNS:
                n = sum(1 for r in rows if r[field] == k and r["king"] in kings)
                if n:
                    cells[col] = (n, f"{col}\n{k}: {n}")
            grid_rows.append((k[:1].upper() + k[1:], cells))
        out.append(fm.grid(title, hid, grid_rows, cols, "Lost documents by reign; each row darkest where it peaks."))
    return "".join(out)


def ages(rows: list) -> str:
    out = []
    for col, kings in fm.REIGNS:
        v = [int(r["lag_years"]) for r in rows if r["lag_years"] != "" and r["king"] in kings]
        if len(v) >= 5:
            med = statistics.median(v)
            tip = f"{col}\n{len(v)} dated; median {med:.0f} years\noldest {max(v)} years"
            out.append((col, med, tip))
    top = max(m for _, m, _ in out)
    bars = "".join(f'<div class="cb" data-tip="{esc(t)}"><span class="cb-l">{esc(c)}</span><span class="cb-t">'
                   f'<span class="cb-lost" style="width:{100 * m / top:.1f}%;border-radius:0 4px 4px 0"></span></span>'
                   f'<span class="cb-n">{m:.0f} years</span></div>' for c, m, t in out)
    return (f'<h2 id="age">How old the lost letters were</h2><div class="cbars">{bars}</div>'
            f'<p class="small muted">Median years between the lost letters and the copy, where the copy dates them.</p>')


def where(rows: list) -> str:
    placed = [r for r in rows if r["county"] and r["year"]]
    panels = []
    for label, kings in PANELS:
        items = []
        for r in sorted((r for r in placed if r["king"] in kings), key=lambda r: (int(r["year"]), r["slug"])):
            said = r["words"] if len(r["words"]) <= 120 else "…" + r["words"][-118:]
            items.append({"county": r["county"], "href": wv.SITE + r["slug"], "kind": kind(r), "tags": tags(r),
                          "label": f'{r["year"]}, {r["what"]}, {r["county"]}',
                          "tip": (f'{r["year"]} · {KINGS.get(r["king"], r["king"])}',
                                  r["what"][:1].upper() + r["what"][1:],
                                  r["holder"][:1].upper() + r["holder"][1:],
                                  f'"{said}"',
                                  ", ".join(x for x in (r["place"], r["county"]) if x))})
        panels.append((label, items))
    return pm.figure(panels, KINDS, PICKS, hid="where", title="Where", columns=3, step=6.2, dot=4.3,
                     note=f"{len(placed)} of {len(rows)} placed by the house, town, place or county the entry names, "
                          f"or its original enrolment.")


def bars(rows: list) -> str:
    """Exemplifications per 1,000 Patent Roll entries, the part for lost letters dark."""
    rows = [r for r in rows if r[1]]
    top = max(1000 * ex / n for _, n, ex, _ in rows)
    out = []
    for label, n, ex, lost in rows:
        rate, part = 1000 * ex / n, 1000 * lost / n
        tip = f"{label}\n{ex} copies in {n:,} entries: {rate:.1f} per 1,000\n{lost} for lost letters ({100 * lost / ex:.0f}%)"
        out.append(f'<div class="cb" data-tip="{esc(tip)}"><span class="cb-l">{esc(label)}</span><span class="cb-t">'
                   f'<span class="cb-lost" style="width:{100 * part / top:.1f}%"></span>'
                   f'<span class="cb-rest" style="width:{100 * (rate - part) / top:.1f}%"></span></span>'
                   f'<span class="cb-n">{rate:.1f}<span class="muted"> · {100 * lost / ex:.0f}%</span></span></div>')
    legend = ('<div class="legend"><span class="key"><i class="sw sw-lost"></i>for lost letters</span>'
              '<span class="key"><i class="sw sw-rest"></i>other copies</span></div>')
    return (f'<h2 id="copies">Copies, and how many were for lost letters</h2>{legend}<div class="cbars">{"".join(out)}</div>'
            f'<p class="small muted">Exemplifications per 1,000 Patent Roll entries; the share for lost letters after the dot. '
            f'The calendar for 1452 to 1461 is not in the corpus.</p>')


def table(rows: list) -> str:
    body = "".join(f'<tr data-slug="{esc(r["slug"])}"><td>{esc(r["year"])}</td><td>{esc(KINGS.get(r["king"], r["king"]))}</td>'
                   f'<td>{esc(r["what"])}</td><td>{esc(r["holder"])}</td><td>{esc(r["cause"])}</td><td>{esc(r["sworn"])}</td>'
                   f'<td>{esc(r["county"])}</td><td>{esc(r["words"][:90])}</td></tr>' for r in rows)
    return (f'<details class="tw"><summary>Every one ({len(rows)}): click a row to read it</summary><table><thead><tr>'
            f'<th>Year</th><th>King</th><th>What</th><th>Who</th><th>How</th><th>Sworn</th><th>County</th><th>Words</th>'
            f'</tr></thead><tbody>{body}</tbody></table></details>')


CSS = """
.cbars{display:grid;gap:8px;max-width:720px;margin:8px 0}
.cb{display:grid;grid-template-columns:150px 1fr 110px;align-items:center;gap:10px;font-size:14px}
.cb-l{text-align:right;color:var(--ink2)}.cb-n{font-variant-numeric:tabular-nums;font-weight:600}
.cb-t{display:flex;gap:2px;height:18px}.cb-t span{display:block;height:18px}
.cb-lost{background:var(--ink);border-radius:4px 0 0 4px}.cb-rest{background:var(--axis);border-radius:0 4px 4px 0}
.cb:hover .cb-rest{background:var(--muted)}
.legend{display:flex;flex-wrap:wrap;gap:6px 14px;font-size:14px;color:var(--ink2);margin:4px 0}
.key{display:inline-flex;align-items:center;gap:6px}
.sw{display:inline-block;width:12px;height:12px;border-radius:3px}.sw-lost{background:var(--ink)}.sw-rest{background:var(--axis)}
.s-dark{background:var(--ink)}.s-light{background:var(--axis)}
details.tw{margin:28px 0}details.tw summary{cursor:pointer;font-weight:600}
details.tw table{border-collapse:collapse;font-size:13px;margin-top:8px}
details.tw td,details.tw th{text-align:left;padding:3px 10px 3px 0;border-bottom:1px solid var(--grid);vertical-align:top}
details.tw tbody tr:hover{background:var(--grid)}
@media (max-width:520px){.cb{grid-template-columns:96px 1fr 84px}}
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    rows = load()
    per = ll.copies(conn, {r["slug"] for r in rows})
    rate = {label: 1000 * ex / n for label, n, ex, _ in per if n}
    rep = [r for r in rows if r["act"] in REPLACED]
    sworn_in = lambda kings: [r["sworn"] in ("oath", "both") for r in rep if r["king"] in kings]  # noqa: E731
    before, after = sworn_in(PANELS[0][1]), sworn_in(PANELS[1][1] | PANELS[2][1])
    lags = [int(r["lag_years"]) for r in rows if r["lag_years"] != ""]
    years = [int(r["year"]) for r in rows if r["year"]]
    mark = lambda t: ll.loss(t)  # noqa: E731
    body = f"""
<h1>Lost letters</h1>
<p class="lede">Royal grants whose letters were lost, burnt or stolen, {min(years)} to {max(years)}: the holder came back to
the chancery for a copy or a new grant. Click any dot, bar or row to read the entry.</p>
{fm.tiles((f"{len(rows)}", "lost documents in the rolls"),
          (f"{100 * sum(before) / len(before):.0f}% → {100 * sum(after) / len(after):.0f}%",
           "of replacements sworn on oath, before 1399 and after"),
          (f'×{rate["Edward IV, 1471-74"] / rate["Edward IV, 1461-70"]:.1f}', "copies after Edward IV's return in 1471"),
          (f"{statistics.median(lags):.0f} years", "the median age of a lost letter"))}
{over_time(conn, rows)}
{sworn(rows)}
{where(rows)}
{bars(per)}
{wave(conn, rows)}
{grids(rows)}
{ages(rows)}
{table(rows)}
<p class="small muted">Read by rules from the entries: <code>scripts/lost_letters.py</code>;
<code>docs/NETWORK_FINDINGS_LOST_LETTERS_2026-11-17.md</code>, <code>docs/OLD_GRANTS_2026-11-17.md</code>.</p>
{fm.reader(conn, {r["slug"]: mark for r in rows})}
"""
    page = fm.page("lost-letters.html", "Lost letters", body,
                   {"war": "red", "fire": "purple", "theft": "blue", "lost": "grey"}, CSS)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"{len(rows)} lost documents -> {args.out} ({len(page) // 1024} KB)")


if __name__ == "__main__":
    main()
