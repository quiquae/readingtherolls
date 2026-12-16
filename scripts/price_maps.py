#!/usr/bin/env python3
"""County maps for the price pages: outlines, centres, and a sunflower of dots.

The owner, 10 November 2026: "show me maps etc". Her maps that worked (MELD,
9 November) put one dot per document at its place, spiralled, in time panels,
with the key in coloured pills. Both price pages place a sale or a fee by
county: the calendars name the ward's county ("co. Devon") far more often than
a place the gazetteer can put a point on (739 of 2,904 places have
coordinates; most carry a county).

Outlines: web/static/geo/historic_counties.geojson, England whole and Wales in
part; its nine Scottish counties are left off. 181,679 points, simplified for a
page by Douglas-Peucker. A county's centre is the centroid of its largest
polygon, so an island or a detached part does not pull it out to sea.
"""
from __future__ import annotations

import collections
import html
import json
import math
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "web", "static", "geo", "historic_counties.geojson")
SCOTTISH = {"Aberdeenshire", "Fife", "Lanarkshire", "Midlothian", "Morayshire", "Perthshire", "Roxburghshire",
            "Stirlingshire", "West Lothian"}
GOLDEN = math.pi * (3 - math.sqrt(5))


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def _polygons(geom: dict) -> list:
    return geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]


def _simplify(pts: list, tol: float) -> list:
    """Douglas-Peucker, without recursion: some rings hold 10,000 points."""
    if len(pts) < 4:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        best, at = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            # a closed ring starts and ends on one point: measure from it
            d = abs(dy * (px - ax) - dx * (py - ay)) / norm if norm > 1e-9 else math.hypot(px - ax, py - ay)
            if d > best:
                best, at = d, i
        if best > tol:
            keep[at] = True
            stack += [(a, at), (at, b)]
    return [p for p, k in zip(pts, keep) if k]


def _area_centroid(ring: list) -> tuple:
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-12:
        return 0.0, sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring)
    return abs(a) / 2, cx / (3 * a), cy / (3 * a)


class CountyMap:
    """England and Wales by county, projected to a box `width` units wide."""

    def __init__(self, width: float = 300, tol: float = 0.45, min_area: float = 1.5):
        with open(GEO, encoding="utf-8") as fh:
            geo = json.load(fh)
        self.credit = geo.get("attribution", "")
        feats = [f for f in geo["features"] if f["properties"]["name"] not in SCOTTISH]
        lons = [x for f in feats for p in _polygons(f["geometry"]) for x, _ in p[0]]
        lats = [y for f in feats for p in _polygons(f["geometry"]) for _, y in p[0]]
        self.lon0, self.lat1 = min(lons), max(lats)
        self.cos = math.cos(math.radians((min(lats) + max(lats)) / 2))
        self.k = width / ((max(lons) - self.lon0) * self.cos)
        self.width, self.height = width, (max(lats) - min(lats)) * self.k
        self.paths, self.centres = {}, {}
        for f in feats:
            name, best = f["properties"]["name"], (0.0, 0.0, 0.0)
            parts = []
            for poly in _polygons(f["geometry"]):
                ring = [self.xy(x, y) for x, y in poly[0]]
                area, cx, cy = _area_centroid(ring)
                if area > best[0]:
                    best = (area, cx, cy)
                if area < min_area:          # specks of islands vanish at this size
                    continue
                ring = _simplify(ring, tol)
                parts.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in ring) + "Z")
            self.paths[name] = "".join(parts)
            self.centres[name] = (round(best[1], 1), round(best[2], 1))

    def xy(self, lon: float, lat: float) -> tuple:
        return (lon - self.lon0) * self.cos * self.k, (self.lat1 - lat) * self.k

    def path(self) -> str:
        return "".join(self.paths.values())

    def defs(self, pid: str = "counties") -> str:
        """The outlines once, for every panel to <use>."""
        return (f'<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>'
                f'<path id="{pid}" d="{self.path()}"/></defs></svg>')


def sunflower(i: int, step: float) -> tuple:
    """The i-th seat of a sunflower: dots packed round a centre without overlapping."""
    r, a = step * math.sqrt(i + 0.5), i * GOLDEN
    return r * math.cos(a), r * math.sin(a)


def seat(items: list, centres: dict, step: float, key=lambda r: r["county"]) -> tuple:
    """Give each item a px, py at its county; a county with no outline seats nothing.

    Items keep their order within a county, so sort them first (by year, say)."""
    seen, placed, off = {}, [], []
    for r in items:
        c = centres.get(key(r))
        if not c:
            off.append(r)
            continue
        i = seen.get(key(r), 0)
        seen[key(r)] = i + 1
        dx, dy = sunflower(i, step)
        placed.append({**r, "px": round(c[0] + dx, 1), "py": round(c[1] + dy, 1)})
    return placed, off


def figure(panels: list, kinds: dict, picks: dict, *, hid: str, title: str, note: str, columns: int = 3,
           step: float = 5.0, dot: float = 3.4) -> str:
    """Small multiples of the county map, as her MELD maps: one dot per item, the key
    as pills in the heading, a stacked bar under each panel, a picker of chips and
    "Surprise me"; numbers only in the tooltips.

    panels is [(label, items)]. An item is a dict: county, href, kind (a key of
    kinds), tags (the picks it belongs to), label (read aloud), tip (title, then
    lines). Items are seated in the order given, the first at the centre."""
    cmap = CountyMap()
    pts, figs, seen, off = [], [], collections.Counter(), 0
    for label, items in panels:
        seated, gone = seat(items, cmap.centres, step)
        off += len(gone)
        dots = []
        for r in seated:
            seen[r["kind"]] += 1
            dots.append(f'<circle class="dot d-{r["kind"]}" cx="{r["px"]}" cy="{r["py"]}" r="{dot}" data-i="{len(pts)}"'
                        f' data-k="{r["kind"]}" data-p="{" ".join(sorted(r["tags"]))}"/>')
            pts.append({"t": r["tip"][0], "l": list(r["tip"][1:]), "h": r["href"], "s": r["label"]})
        mix = collections.Counter(r["kind"] for r in seated)
        bar = "".join(f'<span class="s-{k}" data-k="{k}" style="flex-grow:{mix[k]}" title="{esc(v)}: {mix[k]}"'
                      f'{"" if mix[k] else " hidden"}></span>' for k, v in kinds.items())
        figs.append(f'<figure class="panel"><figcaption><b>{esc(label)}</b><span class="muted" data-n="{len(seated)}">'
                    f'{len(seated)}</span></figcaption><svg viewBox="0 0 {cmap.width:.0f} {cmap.height:.0f}" role="img" '
                    f'aria-label="{esc(label)}: {len(seated)} by county" aria-describedby="keys-{hid}" tabindex="0">'
                    f'<use href="#counties" class="land"/>{"".join(dots)}</svg>'
                    f'<div class="mix">{bar}</div></figure>')
    pills = "".join(f'<button type="button" class="pill" data-kind="{k}" aria-pressed="true"><svg width="12" height="12" '
                    f'aria-hidden="true"><circle class="d-{k}" cx="6" cy="6" r="5"/></svg>{esc(v)} '
                    f'<span class="muted">{seen[k]}</span></button>' for k, v in kinds.items() if seen[k])
    chips = "".join(f'<button type="button" class="pill chip" data-pick="{k}" aria-pressed="{str(i == 0).lower()}">'
                    f'{esc(v)}</button>' for i, (k, v) in enumerate(picks.items()))
    left = f" {off} in a county with no outline here are left off." if off else ""
    return f"""
<section class="mapfig" data-mapfig>
<div class="maphead"><h2 id="{hid}">{esc(title)}</h2><div class="pills">{pills}</div></div>
<div class="chips" role="group" aria-label="Show">{chips}<button type="button" class="pill surprise">Surprise me</button></div>
<div class="panels" style="--cols:{columns}">{"".join(figs)}<div class="tip" hidden></div></div>
<p class="small muted">{note}{left} <span id="keys-{hid}">{KEYS}</span> {esc(cmap.credit.split(";")[0])}.</p>
<script type="application/json">{json.dumps({"pts": pts, "kinds": kinds})}</script>
</section>"""


def defs() -> str:
    return CountyMap().defs()


def kind_css(kinds: dict) -> str:
    return "".join(f".d-{k}{{fill:var(--{k})}}.s-{k}{{background:var(--{k})}}" for k in kinds)


CSS = """
.maphead{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;margin:40px 0 10px}.maphead h2{margin:0}
.pills{display:flex;flex-wrap:wrap;gap:6px}
.pill{font:inherit;font-size:14px;display:inline-flex;align-items:center;gap:6px;padding:4px 11px;border:1px solid var(--border);
border-radius:999px;background:var(--surface);color:var(--ink);cursor:pointer}
.pill svg{flex:none}.pill[aria-pressed="false"]{color:var(--muted);background:transparent}
.pill[aria-pressed="false"] circle{fill:transparent;stroke:var(--muted);stroke-width:1.5}
.pill:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 10px}
.chip[aria-pressed="true"]{background:var(--ink);color:var(--page);border-color:var(--ink)}
.surprise{border-style:dashed}
.panels{position:relative;display:grid;grid-template-columns:repeat(var(--cols),1fr);gap:12px;margin:6px 0}
@media (max-width:760px){.panels{grid-template-columns:1fr}}
.panel{margin:0;background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:8px 8px 10px}
.panel figcaption{display:flex;justify-content:space-between;align-items:baseline;font-size:14px;margin:0 2px 4px}
.panel svg{display:block;width:100%;height:auto}
.land{fill:var(--land);stroke:var(--axis);stroke-width:.5;stroke-linejoin:round}
.mix{display:flex;gap:2px;height:6px;margin:6px 2px 0}.mix span{border-radius:3px;min-width:2px}
.dot{stroke:var(--surface);stroke-width:1.5;opacity:.85}.dot.off{opacity:.1}
.dot.at{opacity:1;stroke:var(--ink);stroke-width:2.5}svg.hot{cursor:pointer}
svg[tabindex]:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.tip.held{pointer-events:auto}.tip a{display:inline-block;margin-top:6px}
.small{font-size:14px}
nav.also{font-size:14px;margin:0 0 14px}
"""

KEYS = "Point at or tap a dot to read it; click it, or tap it again, to open its entry. Keys: ←\u00a0→ and Enter."

# The dots of a chart or a map are one Tab stop, not one each. On 17 November 2026 the price pages held
# 51,850 Tab stops, 50,007 of them dots that were links 8px across, 49,275 with no name (11,030 on the private
# debts' page), and a dot told its sum only on hover, so neither a keyboard nor a phone could read one.
# Here a pointer reads the nearest dot within reach and a click opens its entry; a tap reads it and
# offers the link; the arrow keys step through the dots shown, Enter opens one, Escape lets go; and
# what is read by key or tap is said through a live region that is always on the page.
DOTS_SCRIPT = """
window.dotField = (svg, f) => {
  let said = document.getElementById('said');
  if (!said) {
    said = document.createElement('p'); said.id = 'said'; said.className = 'sr'; said.setAttribute('aria-live', 'polite');
    document.body.append(said);
  }
  let at = null, how = '', kind = 'mouse';
  const near = (ev, reach, among) => {
    const m = svg.getScreenCTM();
    if (!m) return null;
    const q = new DOMPoint(ev.clientX, ev.clientY).matrixTransform(m.inverse()), r = reach / m.a;
    let best = null, bd = r * r;
    for (const d of among || f.dots()) {
      const dx = d.x - q.x, dy = d.y - q.y, dd = dx * dx + dy * dy;
      if (dd <= bd) { bd = dd; best = d; }
    }
    return best;
  };
  const api = {};
  const pick = (d, way) => {
    if (d && f.picked) f.picked(api);
    if (at) at.el.classList.remove('at');
    at = d; how = d ? way : '';
    svg.classList.toggle('hot', !!d && way === 'point');
    if (!d) { f.hide(); return; }
    d.el.classList.add('at');
    const text = f.show(d, way);
    if (way !== 'point') said.textContent = text;
  };
  api.pick = pick; api.clear = () => pick(null);
  svg.addEventListener('pointerdown', ev => { kind = ev.pointerType; });
  svg.addEventListener('pointermove', ev => {
    if (ev.pointerType !== 'mouse' || how === 'tap') return;
    const d = near(ev, 12);
    if (d !== at && (d || how === 'point')) pick(d, 'point');
  });
  svg.addEventListener('pointerleave', ev => { if (ev.pointerType === 'mouse' && how === 'point') pick(null); });
  svg.addEventListener('click', ev => {
    if (kind === 'mouse') { const d = near(ev, 12); if (d) f.open(d); return; }
    // a second tap near the dot held opens it, though a neighbour be nearer: a phone moves a tap
    // towards what it takes for a target, and in a cloud of dots two taps on one spot can land apart
    if (at && how === 'tap' && near(ev, 24, [at])) { f.open(at); return; }
    pick(near(ev, 24), 'tap');
  });
  svg.addEventListener('keydown', ev => {
    const list = f.dots(), step = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1, PageDown: 10, PageUp: -10}[ev.key];
    let i = at ? list.indexOf(at) : -1;
    if (step) i = i < 0 ? (step > 0 ? 0 : list.length - 1) : Math.max(0, Math.min(list.length - 1, i + step));
    else if (ev.key === 'Home') i = 0;
    else if (ev.key === 'End') i = list.length - 1;
    else if (ev.key === 'Enter' && at) { ev.preventDefault(); f.open(at); return; }
    else if (ev.key === 'Escape' && at) { pick(null); return; }
    else return;
    ev.preventDefault();
    if (list[i]) pick(list[i], 'key');
  });
  svg.addEventListener('blur', () => { if (how === 'key') pick(null); });
  return api;
};
"""


def contents(body: str) -> str:
    """'On this page', from the page's own h2s that carry an id: a long page's sections, one line."""
    heads = [(i, re.sub(r"<[^>]+>", "", t)) for i, t in re.findall(r'<h2 id="([^"]+)">(.*?)</h2>', body, flags=re.S)]
    if len(heads) < 4:
        return ""
    return ('<nav class="toc" aria-label="On this page">On this page: '
            + " · ".join(f'<a href="#{i}">{t}</a>' for i, t in heads) + "</nav>")

SCRIPT = """
document.querySelectorAll('[data-mapfig]').forEach(fig => {
  const D = JSON.parse(fig.querySelector('script[type="application/json"]').textContent);
  const wrap = fig.querySelector('.panels'), tip = fig.querySelector('.tip'), dots = [...fig.querySelectorAll('circle.dot')];
  const kinds = new Set(Object.keys(D.kinds));
  let pick = 'all';
  function show(d, how) {
    const p = D.pts[+d.el.dataset.i];
    tip.replaceChildren();
    const b = document.createElement('b'); b.textContent = p.t; tip.append(b);
    for (const s of p.l) { const e = document.createElement('div'); e.textContent = s; tip.append(e); }
    if (how === 'tap') {
      const a = document.createElement('a'); a.href = p.h; a.target = '_blank'; a.rel = 'noopener';
      a.textContent = 'Open the entry'; tip.append(a);
    }
    tip.classList.toggle('held', how === 'tap');
    tip.hidden = false;
    const box = wrap.getBoundingClientRect(), r = d.el.getBoundingClientRect();
    tip.style.left = Math.max(0, Math.min(r.left - box.left + 12, box.width - 260)) + 'px';
    tip.style.top = (r.bottom - box.top + 6) + 'px';
    return p.s;
  }
  function hide() { tip.hidden = true; tip.classList.remove('held'); }
  const fields = [...fig.querySelectorAll('.panel svg')].map(svg => {
    const mine = [...svg.querySelectorAll('circle.dot')].map(c => ({el: c, x: +c.getAttribute('cx'), y: +c.getAttribute('cy')}));
    const field = window.dotField(svg, {
      dots: () => mine.filter(d => !d.el.classList.contains('off')), show, hide,
      open: d => window.open(D.pts[+d.el.dataset.i].h, '_blank', 'noopener'),
      picked: api => fields.forEach(g => { if (g.api !== api) g.api.clear(); })});
    return {api: field, mine};
  });
  const letGo = () => fields.forEach(g => g.api.clear());
  function apply() {
    for (const c of dots) c.classList.toggle('off', !(kinds.has(c.dataset.k) && (pick === 'all' || c.dataset.p.split(' ').includes(pick))));
    fig.querySelectorAll('.panel').forEach(f => {
      const live = [...f.querySelectorAll('circle.dot:not(.off)')], n = f.querySelector('[data-n]');
      n.textContent = (live.length === +n.dataset.n ? '' : live.length + ' of ') + n.dataset.n;
      f.querySelectorAll('.mix span').forEach(s => {
        const k = live.filter(c => c.dataset.k === s.dataset.k).length;
        s.style.flexGrow = k; s.hidden = !k; s.title = D.kinds[s.dataset.k] + ': ' + k;
      });
    });
  }
  fig.querySelectorAll('[data-kind]').forEach(b => b.addEventListener('click', () => {
    const on = b.getAttribute('aria-pressed') !== 'true';
    b.setAttribute('aria-pressed', String(on));
    on ? kinds.add(b.dataset.kind) : kinds.delete(b.dataset.kind);
    letGo(); apply();
  }));
  fig.querySelectorAll('[data-pick]').forEach(b => b.addEventListener('click', () => {
    pick = b.dataset.pick;
    fig.querySelectorAll('[data-pick]').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
    letGo(); apply();
  }));
  fig.querySelector('.surprise').addEventListener('click', () => {
    const live = fields.flatMap(g => g.mine.filter(d => !d.el.classList.contains('off')).map(d => [g, d]));
    if (!live.length) return;
    const [g, d] = live[Math.floor(Math.random() * live.length)];
    g.api.pick(d, 'tap');
  });
  apply();
});
"""


# A tooltip for any element with data-tip (lines split on \\n), on both price pages.
TIP_SCRIPT = """
(() => {
  const tip = document.createElement('div'); tip.className = 'tip'; tip.hidden = true; tip.style.position = 'fixed';
  document.body.append(tip);
  let open = null;
  const show = e => {
    tip.replaceChildren();
    e.dataset.tip.split('\\n').forEach((s, i) => { const d = document.createElement(i ? 'div' : 'b'); d.textContent = s; tip.append(d); });
    tip.hidden = false; open = e;
    const r = e.getBoundingClientRect();
    tip.style.left = Math.max(4, Math.min(r.left + r.width / 2 + 10, innerWidth - 270)) + 'px';
    tip.style.top = (r.top - 8 - tip.offsetHeight > 0 ? r.top - 8 - tip.offsetHeight : r.bottom + 8) + 'px';
  };
  const hide = () => { tip.hidden = true; open = null; };
  document.querySelectorAll('[data-tip]').forEach(e => {
    e.addEventListener('mouseenter', () => show(e));
    e.addEventListener('mouseleave', hide);
    e.addEventListener('focus', () => show(e));
    e.addEventListener('blur', hide);
  });
  // a tap reads what a pointer would have: once to show, again or elsewhere to hide
  document.addEventListener('pointerup', ev => {
    if (ev.pointerType === 'mouse') return;
    const e = ev.target.closest && ev.target.closest('[data-tip]');
    if (e && e !== open) show(e); else if (open) hide();
  });
  addEventListener('scroll', () => { if (open && document.activeElement !== open) hide(); }, {passive: true});
})();
"""


if __name__ == "__main__":
    m = CountyMap()
    print(f"{len(m.paths)} counties, {m.width:.0f} x {m.height:.0f}, path {len(m.path()) // 1024} KB")
