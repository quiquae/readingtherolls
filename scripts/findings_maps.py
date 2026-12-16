#!/usr/bin/env python3
"""Small private pages for the network findings: offices hand to hand, old grants.

The owner, 16-17 November 2026: "for each can we have a littl eprivate map of
it", then "a big thing on old grants over time + all records of what happens
with them", "more data", "should link to entry in a more full way". The lost
letters page (scripts/lost_letters_view.py) shares this shell: a row of links,
a reading panel that opens the whole entry from any dot or row, a chart over
time with chips, and a grid of numbers.

Reads data/aalt/offices_surrendered.csv, data/aalt/confirmation_prices.csv,
data/aalt/old_grants.csv, data/aalt/grant_fates.csv and the petitions'
files (scripts/petitions.py); the plea-roll searches from the private folder
where they are (scripts/plea_roll_grants.py); the entries themselves from
the corpus, read-only. Writes self-contained HTML files to the owner's local
docs folder. Not published.

    python3 scripts/findings_maps.py --db data/rolls_current.db
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import confirmation_prices as cp  # noqa: E402
import offices_surrendered as osr  # noqa: E402
import old_grants as og  # noqa: E402
import petitions as pet  # noqa: E402
import price_maps as pm  # noqa: E402
import ward_marriage_view as wv  # noqa: E402
from etl.db import connect  # noqa: E402
from etl.entrylinks import citations_in  # noqa: E402
from etl.textnorm import dehyphenate  # noqa: E402

DOCS = os.environ.get("ROLLS_NOTES_DIR", "data/notes")
PAGES = (("lost-letters.html", "Lost letters"), ("old-grants.html", "Old grants"),
         ("offices-hand-to-hand.html", "Offices hand to hand"))
KINGS = {"john": "John", "hen3": "Henry III", "edw1": "Edward I", "edw2": "Edward II", "edw3": "Edward III",
         "ric2": "Richard II", "hen4": "Henry IV", "hen5": "Henry V", "hen6": "Henry VI", "edw4": "Edward IV",
         "ric3": "Richard III", "hen7": "Henry VII"}
LAST = {"edw1": "hen3", "edw2": "edw1", "edw3": "edw2", "ric2": "edw3", "hen4": "ric2", "hen5": "hen4", "hen6": "hen5",
        "edw4": "hen6", "ric3": "edw4", "hen7": "ric3"}
PERIODS = (("Before 1399", {"hen3", "edw1", "edw2", "edw3", "ric2"}), ("1399 to 1461", {"hen4", "hen5", "hen6"}),
           ("1461 on", {"edw4", "ric3", "hen7"}))
# The grid's columns: reigns, the short ones joined.
REIGNS = (("Henry III", {"john", "hen3"}), ("Edward I", {"edw1"}), ("Edward II", {"edw2"}), ("Edward III", {"edw3"}),
          ("Richard II", {"ric2"}), ("Henry IV", {"hen4"}), ("Henry V", {"hen5"}), ("Henry VI", {"hen6"}),
          ("Edward IV", {"edw4"}), ("Richard III, Henry VII", {"ric3", "hen7"}))
DECADES = range(1220, 1510, 10)
# The confirmation page's validated set (scripts/confirmation_view.py), light and dark; grey is the quiet default.
COLOURS = {"red": ("#e34948", "#e66767"), "purple": ("#863397", "#9247a6"), "blue": ("#2a78d6", "#3987e5"),
           "grey": ("#6b6a65", "#7f7d76")}
esc = wv.esc


def nav(here: str) -> str:
    return ('<nav class="also">' + " · ".join(f"<b>{esc(t)}</b>" if f == here else f'<a href="{f}">{esc(t)}</a>'
                                              for f, t in PAGES) + "</nav>")


def blob(data) -> str:
    """JSON for a <script type="application/json">: a "</" would end the script early."""
    return json.dumps(data, separators=(",", ":")).replace("</", "<\\/")


def page(name: str, title: str, body: str, colours: dict, css: str = "", scripts: str = "") -> str:
    """One self-contained page: the map's outlines, styles and scripts, the kinds coloured as given."""
    light = ";".join(f"--{k}:{COLOURS[c][0]}" for k, c in colours.items())
    dark = ";".join(f"--{k}:{COLOURS[c][1]}" for k, c in colours.items())
    style = (f':root{{{light}}}@media (prefers-color-scheme:dark){{:root:where(:not([data-theme="light"])){{{dark}}}}}'
             f':root[data-theme="dark"]{{{dark}}}')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"><title>{esc(title)}</title><style>{wv.CSS}{pm.CSS}{PARTS_CSS}{style}{css}'
            f'{pm.kind_css(dict.fromkeys(colours))}</style></head><body>{pm.defs()}<main>{nav(name)}{body}</main>'
            f'<script>{pm.DOTS_SCRIPT}</script><script>{pm.SCRIPT}</script><script>{pm.TIP_SCRIPT}</script>'
            f'<script>{PARTS_JS}</script>{scripts}</body></html>')


def write(name: str, html: str) -> None:
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, name), "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"-> {os.path.join(DOCS, name)} ({len(html) // 1024} KB)")


def tiles(*pairs) -> str:
    return '<div class="tiles">' + "".join(f'<div class="tile"><b>{esc(b)}</b><span>{esc(s)}</span></div>'
                                           for b, s in pairs) + "</div>"


def reader(conn, spans: dict) -> str:
    """The whole entries behind a page, for its reading panel. spans: slug -> a function of the entry's text
    giving the (start, end) to mark, or None."""
    out, slugs = {}, list(spans)
    rolls = dict(conn.execute("SELECT code, name FROM roll_types"))
    for i in range(0, len(slugs), 500):
        chunk = slugs[i:i + 500]
        for slug, year, date, roll, king, text, url, ref in conn.execute(
                "SELECT e.slug, e.year, e.entry_date, rt.code, m.short_code, e.entry_text, e.source_url, e.source_ref"
                " FROM entries e JOIN roll_types rt ON rt.id = e.roll_type_id JOIN monarchs m ON m.id = e.monarch_id"
                f" WHERE e.slug IN ({','.join('?' * len(chunk))})", chunk):
            t = dehyphenate(" ".join((text or "").split()))
            mark = spans[slug](t) if spans[slug] else None
            out[slug] = {"t": t, "h": f'{date or year or ""} · {KINGS.get(king, king)} · {rolls.get(roll, roll)}',
                         "u": (url or "").split("|")[0], "r": ((url or "").split("|")[1] if "|" in (url or "") else "")
                         or (ref or ""), "m": list(mark) if mark else None}
    return f'<script type="application/json" data-reader>{blob({"site": wv.SITE, "e": out})}</script>'


def columns(hid: str, title: str, chips: str, cols_html: str, data, note: str, kind: str) -> str:
    """A chart over time: one column per decade, numbers on the columns, chips above; `kind` names its script.
    The rate is per data["scale"] (1,000) of data["of"] ("entries") in the decade."""
    rate = f'Per {data.get("scale", 1000):,} {data.get("of", "entries")}' if isinstance(data, dict) else "Per 1,000 entries"
    unit = ('<span class="unit"><button type="button" class="pill chip" data-unit="n" aria-pressed="true">Number</button>'
            f'<button type="button" class="pill chip" data-unit="r" aria-pressed="false">{esc(rate)}</button></span>')
    return (f'<section class="cbox" data-{kind}><h2 id="{hid}">{esc(title)}</h2><div class="chips">{chips}{unit}</div>'
            f'<div class="tcols">{cols_html}</div><script type="application/json">{blob(data)}</script>'
            f'<p class="small muted">{note}</p></section>')


def decade_cols(stack: tuple = ("b",)) -> str:
    return "".join(f'<div class="tc" data-d="{d}" data-tip=""><span class="tc-n"></span><span class="tc-s">'
                   + "".join(f'<i class="s-{k}"></i>' for k in stack) + f'</span><span class="tc-x">{d}</span></div>'
                   for d in DECADES)


def grid(title: str, hid: str, rows: list, cols: list, note: str) -> str:
    """A grid of numbers: rows [(label, {col: (value, tip)})], cols [label]. Each row shaded by its own peak."""
    head = "".join(f"<th>{esc(c)}</th>" for c in cols)
    body = []
    for label, cells in rows:
        top = max((v for v, _ in cells.values()), default=0) or 1
        tds = []
        for c in cols:
            v, tip = cells.get(c, (0, ""))
            share = v / top
            shown = f"{v:,}" if isinstance(v, int) else f"{v:.1f}" if v < 100 else f"{v:,.0f}"
            tds.append(f'<td data-tip="{esc(tip)}" style="--s:{share:.2f}" class="{"dk" if share > .55 else ""}">'
                       f'{shown if v else ""}</td>')
        body.append(f"<tr><th>{esc(label)}</th>{''.join(tds)}</tr>")
    return (f'<h2 id="{hid}">{esc(title)}</h2><div class="gwrap"><table class="grid"><thead><tr><th></th>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div><p class="small muted">{note}</p>')


PARTS_CSS = """
.cbox .chips{align-items:center}.unit{display:inline-flex;gap:6px;margin-left:auto}
.tcols{display:grid;grid-template-columns:repeat(29,minmax(0,1fr));gap:3px;align-items:end;height:230px;margin:10px 0 28px;
padding:0 2px;border-bottom:1px solid var(--axis)}
.tc{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;position:relative}
.tc-n{font-size:11px;font-weight:600;font-variant-numeric:tabular-nums;color:var(--ink);min-height:14px}
.tc-s{display:flex;flex-direction:column-reverse;gap:2px;width:100%;height:190px;justify-content:flex-start}
.tc-s i{display:block;width:100%;border-radius:0}.tc-s i:last-of-type{border-radius:4px 4px 0 0}
.s-b{background:var(--ink2)}.tc:hover .s-b{background:var(--ink)}
.tc-x{position:absolute;bottom:-18px;font-size:10px;color:var(--muted);font-variant-numeric:tabular-nums}
.tc:nth-child(even) .tc-x{visibility:hidden}
.cbox{margin-bottom:34px}
.gwrap{position:relative;overflow:auto;margin:8px 0}
table.grid{border-collapse:separate;border-spacing:3px;font-size:13px;font-variant-numeric:tabular-nums}
table.grid th{font-weight:500;color:var(--ink2);text-align:right;padding:2px 8px 2px 0;white-space:nowrap}
table.grid thead th{text-align:center;font-size:12px;padding:0 2px 4px;white-space:normal;min-width:54px}
table.grid td{min-width:54px;height:30px;text-align:center;border-radius:4px;color:var(--ink);
background:color-mix(in oklab,var(--ink) calc(var(--s) * 62%),var(--surface))}
table.grid td.dk{color:var(--page);font-weight:600}
.reader{position:fixed;right:16px;top:16px;bottom:16px;width:min(440px,calc(100vw - 32px));background:var(--surface);
color:var(--ink);border:1px solid var(--border);border-radius:10px;box-shadow:0 10px 32px rgba(0,0,0,.18);
padding:18px 20px 16px;overflow:auto;z-index:30}
.reader h3{margin:0 28px 4px 0;font-size:15px}.reader .meta{color:var(--muted);font-size:13px;margin:0 0 10px}
.reader .rt{font-size:15px;line-height:1.6;max-width:none}
.reader mark{background:color-mix(in oklab,var(--ink) 14%,transparent);color:inherit;border-radius:3px;padding:0 2px;font-weight:600}
.reader .links{display:flex;flex-wrap:wrap;gap:8px 14px;font-size:14px;margin-top:12px}
.reader .x{position:absolute;top:10px;right:10px;font:inherit;font-size:20px;line-height:1;border:0;background:none;
color:var(--muted);cursor:pointer;padding:4px 8px}
[data-slug]{cursor:pointer}
.items{list-style:none;padding:0;margin:8px 0;display:grid;gap:8px;max-width:820px}
.items li{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:10px 12px;font-size:14px}
.items li:hover{border-color:var(--ink2)}.items b{font-variant-numeric:tabular-nums}
@media (max-width:700px){.reader{left:8px;right:8px;top:auto;bottom:8px;width:auto;max-height:62vh}
.tcols{height:190px}.tc-s{height:150px}.tc:not(:nth-child(5n+1)) .tc-x{visibility:hidden}
.tc-n{font-size:9px;writing-mode:vertical-rl;transform:rotate(180deg);min-height:0;line-height:1;margin-bottom:2px}
.unit{margin-left:0}}
"""

# The reading panel, and the charts' chips. Clicking a dot, a row or a link to an entry opens the whole entry.
PARTS_JS = r"""
(() => {
  const el = document.querySelector('script[data-reader]');
  if (el) {
    const R = JSON.parse(el.textContent);
    const box = document.createElement('aside'); box.className = 'reader'; box.hidden = true;
    box.setAttribute('aria-label', 'The entry');
    const x = document.createElement('button'); x.className = 'x'; x.type = 'button'; x.textContent = '×';
    x.setAttribute('aria-label', 'Close');
    const h = document.createElement('h3'), meta = document.createElement('p'), rt = document.createElement('p');
    meta.className = 'meta'; rt.className = 'rt';
    const links = document.createElement('p'); links.className = 'links';
    box.append(x, h, meta, rt, links); document.body.append(box);
    const link = (href, text) => { const a = document.createElement('a'); a.href = href; a.target = '_blank';
      a.rel = 'noopener'; a.textContent = text; return a; };
    function open(slug) {
      const e = R.e[slug]; if (!e) return false;
      h.textContent = e.h; meta.textContent = e.r || '';
      rt.replaceChildren();
      if (e.m) { const [a, b] = e.m, m = document.createElement('mark'); m.textContent = e.t.slice(a, b);
        rt.append(e.t.slice(0, a), m, e.t.slice(b)); } else rt.append(e.t);
      links.replaceChildren(link(R.site + slug, 'Open on Reading the Rolls ↗'));
      if (e.u) links.append(link(e.u, 'The printed calendar ↗'));
      box.hidden = false; box.scrollTop = 0;
      const mk = rt.querySelector('mark'); if (mk) mk.scrollIntoView({block: 'nearest'});
      return true;
    }
    x.addEventListener('click', () => { box.hidden = true; });
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape') box.hidden = true; });
    document.addEventListener('click', ev => {
      if (ev.metaKey || ev.ctrlKey || ev.shiftKey || box.contains(ev.target)) return;
      const out = ev.target.closest('a[href]');
      if (out && !out.getAttribute('href').includes('/entry/')) return;
      const a = ev.target.closest('[data-slug], a[href*="/entry/"]');
      if (!a) return;
      const slug = a.dataset.slug || a.getAttribute('href').split('/entry/')[1];
      if (open(slug)) ev.preventDefault();
    });
  }
  // A chart over time showing one series at a time, picked by a chip.
  document.querySelectorAll('[data-series]').forEach(box => {
    const D = JSON.parse(box.querySelector('script[type="application/json"]').textContent);
    const cols = [...box.querySelectorAll('.tc')];
    let key = D.first, unit = 'n';
    const scale = D.scale || 1000, of = D.of || 'entries', floor = D.floor || 1000;
    function draw() {
      const s = D.series[key] || {};
      const val = d => unit === 'n' ? (s[d] || 0) : (D.per[d] >= floor ? scale * (s[d] || 0) / D.per[d] : 0);
      const top = Math.max(1e-9, ...cols.map(c => val(c.dataset.d)));
      for (const c of cols) {
        const d = c.dataset.d, n = s[d] || 0, v = val(d), bar = c.querySelector('.s-b');
        bar.style.height = (100 * v / top) + '%'; bar.hidden = !v;
        c.querySelector('.tc-n').textContent = v ? (unit === 'n' ? n : v.toFixed(1)) : '';
        c.dataset.tip = d + 's\n' + D.labels[key] + ': ' + n + (D.per[d] ? '\n' + (scale * n / D.per[d]).toFixed(2)
          + ' per ' + scale.toLocaleString() + ' ' + of : '')
          + (unit === 'r' && D.per[d] < floor ? '\nfewer than ' + floor.toLocaleString() + ' ' + of : '');
      }
      box.querySelectorAll('[data-key]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.key === key)));
      box.querySelectorAll('[data-unit]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.unit === unit)));
    }
    box.querySelectorAll('[data-key]').forEach(b => b.addEventListener('click', () => { key = b.dataset.key; draw(); }));
    box.querySelectorAll('[data-unit]').forEach(b => b.addEventListener('click', () => { unit = b.dataset.unit; draw(); }));
    draw();
  });
  // A chart over time stacked by kind, the items filtered by a chip: items are [decade, kind, "tag tag"].
  document.querySelectorAll('[data-stacked]').forEach(box => {
    const D = JSON.parse(box.querySelector('script[type="application/json"]').textContent);
    const cols = [...box.querySelectorAll('.tc')];
    let pick = 'all', unit = 'n';
    function draw() {
      const per = {};
      for (const [d, k, t] of D.items) if (pick === 'all' || t.split(' ').includes(pick)) {
        const m = per[d] || (per[d] = {}); m[k] = (m[k] || 0) + 1; }
      const val = (d, n) => unit === 'n' ? n : (D.per[d] >= 1000 ? 1000 * n / D.per[d] : 0);
      const tot = d => Object.values(per[d] || {}).reduce((a, b) => a + b, 0);
      const top = Math.max(1e-9, ...cols.map(c => val(c.dataset.d, tot(c.dataset.d))));
      for (const c of cols) {
        const d = c.dataset.d, m = per[d] || {}, n = tot(d), v = val(d, n);
        c.querySelectorAll('.tc-s i').forEach(i => { const k = i.className.slice(2), x = m[k] || 0;
          i.style.height = (100 * val(d, x) / top) + '%'; i.hidden = !x || !v; });
        c.querySelector('.tc-n').textContent = v ? (unit === 'n' ? n : v.toFixed(1)) : '';
        c.dataset.tip = d + 's: ' + n + (n ? '\n' + D.order.filter(k => m[k]).map(k => D.kinds[k] + ' ' + m[k]).join(', ') : '')
          + (D.per[d] ? '\n' + (1000 * n / D.per[d]).toFixed(2) + ' per 1,000 entries' : '');
      }
      box.querySelectorAll('[data-tpick]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.tpick === pick)));
      box.querySelectorAll('[data-unit]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.unit === unit)));
    }
    box.querySelectorAll('[data-tpick]').forEach(b => b.addEventListener('click', () => { pick = b.dataset.tpick; draw(); }));
    box.querySelectorAll('[data-unit]').forEach(b => b.addEventListener('click', () => { unit = b.dataset.unit; draw(); }));
    draw();
  });
})();
"""


def per_decade(conn) -> dict:
    return {d: n for d, n in conn.execute("SELECT year / 10 * 10, COUNT(*) FROM entries WHERE is_canonical = 1"
                                          " AND roll_type_id <> 5 AND year IS NOT NULL GROUP BY year / 10 * 10")}


def per_reign(conn) -> dict:
    return dict(conn.execute("SELECT m.short_code, COUNT(*) FROM entries e JOIN monarchs m ON m.id = e.monarch_id"
                             " WHERE e.is_canonical = 1 AND e.roll_type_id <> 5 GROUP BY m.short_code"))


OFFICE_KINDS = {"handed": "Handed on", "partner": "A partner added"}
OFFICE_PICKS = {"all": "Every one", "kin": "To kin", "castle": "A castle", "park": "A park or forest",
                "faulty": "A faulty grant"}


def offices(conn) -> str:
    with open(osr.OUT, encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    movers = [r for r in rows if r["kind"] != "same holder"]
    placed = [r for r in movers if r["county"] and r["year"]]
    panels = []
    for label, kings in PERIODS:
        items = []
        for r in sorted((r for r in placed if r["king"] in kings), key=lambda r: (int(r["year"]), r["slug"])):
            low = r["opening"].lower()
            k = "handed" if r["kind"] == "handed on" else "partner"
            tags = {t for t, ok in (("kin", r["kin"] == "1"), ("castle", "castle" in low),
                                    ("park", any(w in low for w in ("park", "forest", "chase"))),
                                    ("faulty", r["faulty"] == "1")) if ok}
            items.append({"county": r["county"], "href": wv.SITE + r["slug"], "kind": k, "tags": tags,
                          "label": f'{r["year"]}, {r["office"] or "a grant"}, {r["county"]}',
                          "tip": (f'{r["year"]} · {KINGS.get(r["king"], r["king"])}',
                                  OFFICE_KINDS[k] + (f', from {r["to"]}' if k == "handed" and r["to"] else ""),
                                  r["opening"][:120] + "…", ", ".join(x for x in (r["place"], r["county"]) if x))})
        panels.append((label, items))
    n = len(rows)
    partner = [r for r in rows if r["kind"] == "partner added"]
    years = [int(r["year"]) for r in rows if r["year"]]
    lieu = lambda t: (m.span() if (m := osr.LIEU.search(t)) else None)  # noqa: E731
    body = f"""
<h1>Offices hand to hand</h1>
<p class="lede">Grants made "in lieu of" one surrendered, {min(years)} to {max(years)}. Most went back to the same holder on
better terms; the map shows the ones that changed hands. Click a dot to read the entry.</p>
{tiles((f"{n:,}", "grants in lieu of one surrendered"),
       (f"{100 * sum(r['kind'] == 'same holder' for r in rows) / n:.0f}%", "the same holder, on new terms"),
       (f"{100 * len(partner) / n:.0f}%", f"a partner added; {sum(r['kin'] == '1' for r in partner)} of {len(partner)} kin"),
       (f"{100 * sum(r['kind'] == 'handed on' for r in rows) / n:.0f}%", "handed to someone else"))}
{pm.figure(panels, OFFICE_KINDS, OFFICE_PICKS, hid="where", title="Where", columns=3, step=5.4, dot=3.8,
           note=f"{len(placed)} of the {len(movers)} that changed hands, placed by the office's place or the county the entry names.")}
<p class="small muted">Read by rules: <code>scripts/offices_surrendered.py</code>; <code>docs/NETWORK_FINDINGS_OFFICES_2026-11-10.md</code>.</p>
{reader(conn, {r["slug"]: lieu for r in placed})}
"""
    return page("offices-hand-to-hand.html", "Offices hand to hand", body, {"handed": "red", "partner": "blue"})


# The old grants page: every way a grant came back, and what the rolls noted later.
SERIES = (("Cited again", (("c:confirmed", "Confirmed"), ("c:surrendered", "Surrendered for a new grant"),
                           ("c:copied", "Copied out again"), ("c:lost", "Lost"), ("c:revoked", "Revoked"),
                           ("c:recited", "Recited"))),
          ("Noted later on the roll", (("f:surrendered", "Vacated: surrendered"), ("f:replaced", "Vacated: done again"),
                                       ("f:paid", "Cancelled: paid (Close Rolls, to 1395)"),
                                       ("f:not said", "Vacated, no reason"))),
          ("Other records", (("t:searched in the rolls", "The rolls searched"),
                             ("t:enrolled for safe keeping", "Enrolled for safe keeping"), ("t:forged", "Forged"),
                             ("t:damaged", "Damaged"))))
AGE_KINDS = {"old": "Over 100 years old", "mid": "25 to 100", "new": "Under 25"}
CHARTER_PICKS = {"all": "Every one", "last": "Cites the last king", "first": "A new king's first year",
                 "town": "A town", "house": "A religious house"}
CHARTER_PERIODS = (("Edward I to III", {"hen3", "edw1", "edw2", "edw3"}), ("Richard II", {"ric2"}),
                   ("Henry IV to VI", {"hen4", "hen5", "hen6"}), ("Edward IV and after", {"edw4", "ric3", "hen7"}))
ONE = {"religious": "a religious house", "town": "a town", "guild": "a gild"}


def first_cite(t: str):
    c = next(iter(citations_in(t)), None)
    return (c[4], c[4] + len(c[0])) if c else None


# Beside the rolls: the petitions (scripts/petitions.py) and the plea rolls (scripts/plea_roll_grants.py, private).
PETITION_KINDS = ("confirm", "revoked", "resumption", "renew", "lost", "infringed", "exemplify", "searched")
PLEA_TRENDS = os.path.join(DOCS, "plea_roll_trends.json")
PLEA_HITS = os.path.join(DOCS, "plea_roll_hits.csv")
PLEA_READ = os.path.join(DOCS, "plea_roll_read.csv")
PLEA_READ_AS = {"lost": "Said lost, burnt or stolen", "chancery": "The Chancery rolls named"}


def petition_item(g: dict, cite: str) -> str:
    """One petition: its date, reference (to the catalogue), petitioners, kinds, and the enrolment that answered it."""
    who = g["petitioners"].split(";")[0].strip() or "No petitioner named"
    kinds = ", ".join(pet.LABELS[k].lower() for k in g["kinds"].split(";"))
    attr = f' data-slug="{esc(g["slug"])}"' if g["slug"] else ""
    said = (f' · <span class="muted">answered: {esc(cite)}</span>' if g["slug"] else
            f' · <span class="muted">cites {esc(g["citations"])}</span>' if g["citations"] else "")
    more = "…" if len(g["request"]) > 260 else ""
    return (f'<li{attr}><b>{esc(g["dates"] or g["from"])}</b> · <a href="{pet.DETAILS}{esc(g["id"])}" target="_blank" '
            f'rel="noopener">{esc(g["reference"])}</a> · {esc(who)} · <span class="muted">{esc(kinds)}</span>{said}<br>'
            f'{esc(g["request"][:260])}{more}</li>')


def other_records(conn) -> tuple:
    """The petitions and the plea rolls beside the grants: (html, the entries the petitions reach)."""
    with open(pet.OUT, encoding="utf-8") as fh:
        grants = list(csv.DictReader(fh))
    with open(pet.LINKS_OUT, encoding="utf-8") as fh:
        cite_of = {(x["reference"], x["slug"]): x["citation"] for x in csv.DictReader(fh) if x["slug"]}
    with open(pet.DECADES_OUT, encoding="utf-8") as fh:
        per = {int(r["decade"]): int(r["petitions"]) for r in csv.DictReader(fh)}
    series = collections.defaultdict(collections.Counter)
    for g in grants:
        for k in g["kinds"].split(";") if g["from"] else ():
            series[k][int(g["from"]) // 10 * 10] += 1
    chips = "".join(f'<button type="button" class="pill chip" data-key="{k}" aria-pressed="false">{esc(pet.LABELS[k])}'
                    f'</button>' for k in PETITION_KINDS)
    over = columns("petitions", "Petitions to the king and council", chips, decade_cols(),
                   {"first": "confirm", "labels": pet.LABELS, "series": {k: dict(v) for k, v in series.items()},
                    "per": per, "scale": 100, "of": "petitions", "floor": 100},
                   f"{len(grants):,} Ancient Petitions (SC 8) ask about an earlier grant, shown by the first year the "
                   f"catalogue gives; the rate is of the {sum(per.values()):,} it dates. One petition can be of several "
                   "kinds. Sorted by rules, read in part: <code>scripts/petitions.py</code>.", "series")
    answered = [g for g in grants if g["slug"]]
    lists = []
    for k in PETITION_KINDS:
        its = sorted((g for g in answered if k in g["kinds"].split(";")), key=lambda g: g["from"])
        if its:
            lists.append(f'<details{" open" if not lists else ""}><summary>{esc(pet.LABELS[k])} ({len(its)})</summary>'
                         f'<ul class="items">'
                         + "".join(petition_item(g, cite_of.get((g["reference"], g["slug"]), "")) for g in its)
                         + "</ul></details>")
    lost = sorted((g for g in grants if "lost" in g["kinds"].split(";")), key=lambda g: g["from"])
    html = f"""
<h2 id="other">In the other records</h2>
<p class="small muted">The petitions asked for a grant to be confirmed, renewed, revoked or replaced; the editors of the
National Archives' catalogue cite the calendar page that answered many of them, and the entry on that page is found by
the petition's names.</p>
{over}
<h2 id="answered">Petitions answered on the rolls</h2>
<p class="small muted">{len(answered)} petitions about an earlier grant whose cited page holds an entry naming them. Click
one to read the entry; the reference opens the catalogue.</p>
{"".join(lists)}
<h2 id="lost-petitions">Petitions that say a document was lost</h2>
<p class="small muted">{len(lost)} petitions say a charter, letters or muniments were lost, burnt or stolen.</p>
<ul class="items">{"".join(petition_item(g, cite_of.get((g["reference"], g["slug"]), "")) for g in lost)}</ul>
{plea_rolls()}"""
    return html, {g["slug"]: None for g in answered + lost if g["slug"]}


def plea_rolls() -> str:
    """The plea-roll searches, from the private folder only (Glyph Machina's terms); '' where they are not here."""
    if not os.path.exists(PLEA_TRENDS):
        return ""
    with open(PLEA_TRENDS, encoding="utf-8") as fh:
        trends = json.load(fh)
    periods = sorted({p["period"] for t in trends.values() for p in t["periods"]})
    rows = [(t["label"], {str(p["period"]): (p["per10k"], f'{p["period"]} to {p["period"] + 24}\n{t["label"]}: '
                                             f'{p["found"]:,} of {p["entries"]:,} entries\n{p["per10k"]} per 10,000')
                          for p in t["periods"] if p["found"]}) for t in trends.values()]
    html = grid("In the plea rolls", "plea-rolls", rows, [str(p) for p in periods],
                "Entries found per 10,000 entries of the period, 25 years at a time; each row darkest where it peaks. "
                "Glyph Machina v2's transcription of AALT's photographs, searched with rotulus; private until Glyph "
                "Machina's terms allow. A search is not a reading: of 12 entries the lost-charter search found in the "
                "pleas, 6 lost a charter, every one a private deed.")
    if os.path.exists(PLEA_READ) and os.path.exists(PLEA_HITS):
        with open(PLEA_HITS, encoding="utf-8") as fh:
            hits = [(h["citation"], h["aalt"]) for h in csv.DictReader(fh)]
        with open(PLEA_READ, encoding="utf-8") as fh:
            read = list(csv.DictReader(fh))
        for key, label in PLEA_READ_AS.items():
            items = "".join(
                f'<li><a href="{esc(next((u for c, u in hits if c.startswith(r["citation"] + ",")), ""))}" '
                f'target="_blank" rel="noopener">{esc(r["citation"].removeprefix("TNA, "))}</a> · {esc(r["reading"])}</li>'
                for r in read if r["search"] == key)
            html += f'<details><summary>{esc(label)}: the entries read</summary><ul class="items">{items}</ul></details>'
    return html


def old_grants(conn) -> str:
    with open(og.OUT, encoding="utf-8") as fh:
        cited = list(csv.DictReader(fh))
    with open(og.FATES_OUT, encoding="utf-8") as fh:
        fates = list(csv.DictReader(fh))
    rows = [("c:" + r["why"], r) for r in cited] + [(("f:" if r["kind"] == "fate" else "t:") + r["class"], r)
                                                    for r in fates if r["kind"] in ("fate", "trace")]
    labels = {k: v for _, group in SERIES for k, v in group}
    series = collections.defaultdict(collections.Counter)
    for key, r in rows:
        if key in labels and r["year"]:
            series[key][int(r["year"]) // 10 * 10] += 1
    chips = "".join(f'<span class="cgroup muted small">{esc(g)}</span>' + "".join(
        f'<button type="button" class="pill chip" data-key="{esc(k)}" aria-pressed="false">{esc(v)}</button>' for k, v in keys)
        for g, keys in SERIES)
    over = columns("time", "Over time", chips, decade_cols(), {"first": "c:confirmed", "labels": labels,
                   "series": {k: dict(v) for k, v in series.items()}, "per": per_decade(conn)},
                   "Entries per decade. A chip shows one kind at a time.", "series")
    # by reign, per 1,000 entries
    canon = per_reign(conn)
    gr = []
    for _, group in SERIES:
        for k, label in group:
            cells = {}
            for col, kings in REIGNS:
                n = sum(1 for key, r in rows if key == k and r["king"] in kings)
                d = sum(canon.get(x, 0) for x in kings)
                if d:
                    cells[col] = (1000 * n / d, f"{col}\n{label}: {n:,}\n{1000 * n / d:.2f} per 1,000 entries")
            gr.append((label, cells))
    table = grid("By reign", "reigns", gr, [c for c, _ in REIGNS],
                 "Per 1,000 entries of the reign; each row darkest where that kind peaks. Cited grants are counted on the "
                 "Patent, Charter, Close and Fine Rolls. The corpus's Close Rolls end in 1395, Charter Rolls in 1417 and "
                 "Fine Rolls in 1461; only the Patent Rolls run to 1489, so a row that fades after 1399 may be the corpus.")
    # confirmed though the charters were lost
    lost = [r for r in fates if r["kind"] == "confirmed though lost"]
    texts = {s: dehyphenate(" ".join((t or "").split())) for s, t in conn.execute(
        f"SELECT slug, entry_text FROM entries WHERE slug IN ({','.join('?' * len(lost))})", [r["slug"] for r in lost])}
    items = "".join(f'<li data-slug="{esc(r["slug"])}"><b>{esc(r["year"])}</b> · {esc(KINGS.get(r["king"], r["king"]))}'
                    f' · <span class="muted">stood in: {esc(r["class"])}</span><br>{esc(texts[r["slug"]][:220])}…</li>'
                    for r in sorted(lost, key=lambda r: r["year"]))
    # the map of confirmations, coloured by the age of the oldest grant recited
    with open(cp.OUT, encoding="utf-8") as fh:
        conf = [r for r in csv.DictReader(fh) if r["counted"] == "1"]
    placed = [r for r in conf if r["grantee_type"] != "person" and r["county"] and r["age_years"] and r["year"]]
    panels = []
    for label, kings in CHARTER_PERIODS:
        its = []
        for r in sorted((r for r in placed if r["king"] in kings), key=lambda r: (int(r["year"]), r["slug"])):
            age, cs = int(r["age_years"]), list(dict.fromkeys(r["cited"].split(";")))
            k = "old" if age > 100 else "mid" if age >= 25 else "new"
            tags = {t for t, ok in (("last", LAST.get(r["king"]) in cs), ("first", r["first_year"] == "1"),
                                    ("town", r["grantee_type"] == "town"), ("house", r["grantee_type"] == "religious")) if ok}
            its.append({"county": r["county"], "href": wv.SITE + r["slug"], "kind": k, "tags": tags,
                        "label": f'{r["year"]}, {r["place"] or r["county"]}, {age} years',
                        "tip": (f'{r["year"]} · {KINGS.get(r["king"], r["king"])}',
                                f'{r["place"] or r["county"]}, {ONE.get(r["grantee_type"], "")}',
                                "Confirms " + ", ".join(KINGS.get(c, c) for c in cs),
                                f'The oldest {r["earliest_cited"]}, {age} years before', r["county"])})
        panels.append((label, its))

    def share(king: str) -> str:
        v = [LAST[king] in r["cited"].split(";") for r in conf if r["king"] == king and r["cited"]]
        return f"{100 * sum(v) / len(v):.0f}%"

    noted = [r for r in fates if r["kind"] == "fate"]
    others, other_spans = other_records(conn)
    body = f"""
<h1>Old grants: what happened to them</h1>
<p class="lede">Every way a royal grant comes back in the rolls: confirmed, copied out again, lost, surrendered, revoked; what
the rolls noted beside it later; and, beside the rolls, the petitions that asked for it and the pleas that tested it. Click
any dot, row or card to read the entry.</p>
{tiles((f"{len(cited):,}", "entries cite an earlier grant by its date"),
       (f"{len(noted):,}", "notes on the roll say what became of a grant"),
       (share("hen4"), "of Henry IV's confirmations recite Richard II, the king he deposed"),
       (share("edw4"), "of Edward IV's recite Henry VI"))}
{over}
{table}
<h2 id="lost">Confirmed though the charters were lost</h2>
<p class="small muted">{len(lost)} confirmations say the charters were lost, burnt or carried off, and what the king relied on
instead.</p>
<ul class="items">{items}</ul>
{pm.figure(panels, AGE_KINDS, CHARTER_PICKS, hid="where", title="Where, and how old", columns=2, step=5.4, dot=3.8,
           note=f"{len(placed)} confirmations by a house, town or gild that name where it was, coloured by the age of the "
                f"oldest grant they recite.")}
{others}
<p class="small muted">Read by rules: <code>scripts/old_grants.py</code>, <code>scripts/confirmation_prices.py</code>,
<code>scripts/petitions.py</code>, <code>scripts/plea_roll_grants.py</code>; <code>docs/OLD_GRANTS_2026-11-17.md</code>.</p>
{reader(conn, {**other_spans, **{r["slug"]: first_cite for r in placed}, **{r["slug"]: lambda t: (m.span() if (m := og.LOST_ARCHIVE.search(t)) else None) for r in lost}})}
"""
    return page("old-grants.html", "Old grants", body, {"old": "red", "mid": "purple", "new": "blue"},
                css=".cgroup{align-self:center;margin:0 2px 0 8px}.cgroup:first-child{margin-left:0}"
                    "details{max-width:820px;margin:6px 0}summary{cursor:pointer;font-weight:600;padding:4px 0}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    args = ap.parse_args()
    conn = connect(args.db, readonly=True)
    write("offices-hand-to-hand.html", offices(conn))
    write("old-grants.html", old_grants(conn))


if __name__ == "__main__":
    main()
