#!/usr/bin/env python3
"""The two price pages as one small site, for GitHub Pages.

The owner, 10 November 2026: "let me view online". This repository is private,
so the pages live in a public repository of their own, quiquae/rolls-prices,
served at https://quiquae.github.io/rolls-prices/ and marked noindex. This
writes the site; publishing it is a commit and push of OUT in that repository.

    python3 scripts/price_pages_site.py --db data/rolls_current.db --out <dir>
"""
from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import confirmation_view as cv  # noqa: E402
import price_kind_pages as kp  # noqa: E402
import ward_marriage_view as wv  # noqa: E402

NOINDEX = '<meta charset="utf-8"><meta name="robots" content="noindex"><link rel="icon" href="data:,">'
# A light lock, as the owner asked on 11 November 2026 ("not super hidden but just a tiny amount"): a form
# over the page until the word is given, remembered in the browser. The page itself is still in the HTML.
# While it stands, the page under it is hidden from Tab and from a screen reader (on 17 November a Tab past
# "Open" went to links under the lock, out of sight), and a wrong word is said, not only shown.
GATE_WORD = "password"
GATE = ('<style>html.locked body>:not(#gate){visibility:hidden}</style>'
        '<div id="gate" style="position:fixed;inset:0;z-index:99;background:var(--page,#f9f9f7);display:flex;'
        'align-items:center;justify-content:center"><form id="gate-f" style="width:min(20rem,85vw)">'
        '<label for="gate-p">Password</label><input id="gate-p" type="password" autocomplete="off" '
        'aria-describedby="gate-x" style="display:block;width:100%;font-size:16px;padding:.45rem;margin:.4rem 0 .6rem">'
        '<button type="submit">Open</button><p id="gate-x" class="muted" aria-live="polite"></p></form></div>'
        '<script>(() => { const g = document.getElementById("gate");'
        ' if (localStorage.getItem("rolls-prices") === "1") { g.remove(); return; }'
        ' document.documentElement.classList.add("locked");'
        ' const p = document.getElementById("gate-p"); p.focus();'
        ' document.getElementById("gate-f").addEventListener("submit", e => { e.preventDefault();'
        f' if (p.value.trim().toLowerCase() === "{GATE_WORD}") {{ localStorage.setItem("rolls-prices", "1");'
        ' document.documentElement.classList.remove("locked"); g.remove(); }'
        ' else { p.setAttribute("aria-invalid", "true"); document.getElementById("gate-x").textContent = "Not that one."; } });'
        ' })();</script>')


def move_stale_aside(out: str, written: set) -> list:
    """The kind pages this site made before and no longer writes, moved out of it: a kind that falls below a page of its
    own would otherwise keep a page of figures from a sort no longer made (exemptions, 10 December 2026). Only a page
    named as the site names kind pages and carrying its lock is touched, and none is deleted: each goes to
    _superseded/<time>/ beside the site, where nothing serves it."""
    stale = []
    for name in sorted(os.listdir(out)):
        if not (name.startswith("price-of-") and name.endswith(".html")) or name in written:
            continue
        with open(os.path.join(out, name), encoding="utf-8") as fh:
            if 'id="gate-f"' in fh.read():
                stale.append(name)
    if stale:
        aside = os.path.join(os.path.dirname(os.path.abspath(out)), "_superseded", time.strftime("%Y-%m-%dT%H%M%S"))
        os.makedirs(aside, exist_ok=True)
        for name in stale:
            shutil.move(os.path.join(out, name), os.path.join(aside, name))
    return stale


def gated(page: str) -> str:
    """The page with the lock first in its body."""
    if page.count("<body>") != 1:
        sys.exit("no single <body> to put the lock in")
    return page.replace("<body>", "<body>" + GATE, 1)


PAGES = ("price-of-a-person.html", "price-of-a-confirmation.html", "prices-everything.html")
SITE_NAME = "Prices in the Patent Rolls"
# One frame for every page. On 17 November the two read series linked only each other, so neither had a
# way home; the everything page linked home only; the kind pages home and everything.
NAV = (("index.html", SITE_NAME), (PAGES[0], "The price of a person"), (PAGES[1], "The price of a confirmation"),
       (PAGES[2], "Everything the rolls price"))
FRAME_CSS = (".skip-link{position:absolute;left:12px;top:-80px;z-index:98;padding:8px 12px;border-radius:6px;"
             "background:var(--ink);color:var(--page)}.skip-link:focus{top:12px}"
             "nav.site{max-width:1040px;margin:0 auto;padding:20px 20px 0;font-size:14px;display:flex;flex-wrap:wrap;"
             "gap:6px 18px}nav.site a{color:var(--ink2)}"
             "nav.site a[aria-current]{color:var(--ink);font-weight:600;text-decoration:none}main{padding-top:20px}")


def framed(page: str, here: str) -> str:
    """The page in the site's frame: a skip link, the four pages (this one marked), and the site's name
    in the title. A page's own link to its sibling goes, being one of the four."""
    page, n = re.subn(r'<nav class="also">.*?</nav>\n?', "", page, flags=re.S)
    cut = page.find("</head>")
    # the head's own title: a chart's svg carries titles of its own (the everything page, 29)
    if n > 1 or page.count("<main>") != 1 or page.count("</head>") != 1 or page[:cut].count("<title>") != 1:
        sys.exit("no single main, head and title to frame")
    head, rest = page[:cut], page[cut:]
    if here != "index.html":
        head = re.sub(r"<title>(.*?)</title>", lambda m: f"<title>{m.group(1)} · {SITE_NAME}</title>", head, count=1)
    links = "".join(f'<a href="{h}" aria-current="page">{html.escape(t)}</a>' if h == here
                    else f'<a href="{h}">{html.escape(t)}</a>' for h, t in NAV)
    rest = rest.replace("<main>", f'<a class="skip-link" href="#main">Skip to content</a><nav class="site" aria-label="Pages">'
                                  f'{links}</nav><main id="main">', 1)
    return f"{head}<style>{FRAME_CSS}</style>{rest}"


def is_other(kind: str) -> bool:
    """A catch-all kind ('Other', 'A grant, other'), listed after the kinds the rules name."""
    return kind == "other" or kind.endswith(", other") or kind.endswith(": other")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(HERE, "ward_marriage_view.py"), "--out",
                    os.path.join(args.out, PAGES[0])], check=True)
    subprocess.run([sys.executable, os.path.join(HERE, "confirmation_view.py"), "--db", args.db, "--out",
                    os.path.join(args.out, PAGES[1])], check=True)
    subprocess.run([sys.executable, os.path.join(HERE, "everything_view.py"), "--out", os.path.join(args.out, PAGES[2])],
                   check=True)
    subprocess.run([sys.executable, os.path.join(HERE, "price_kind_pages.py"), "--out-dir", args.out], check=True)
    kinds = sorted(((kind, name, len(rows)) for kind, _, name, rows in kp.pages()), key=lambda k: (is_other(k[0]), -k[2]))
    for name in PAGES + tuple(name for _, name, _ in kinds):
        p = os.path.join(args.out, name)
        with open(p, encoding="utf-8") as fh:
            page = fh.read()
        if page.count('<meta charset="utf-8">') != 1:
            sys.exit(f"{name}: no single charset tag to mark noindex beside")
        page = gated(framed(page.replace('<meta charset="utf-8">', NOINDEX), name))   # before the file is opened:
        with open(p, "w", encoding="utf-8") as fh:                                       # a refusal must not empty it
            fh.write(page)
    _, sales = wv.load()
    _, fees = cv.load()
    fy = [r["y"] for r in fees if r["y"]]
    index = f"""<!doctype html><html lang="en"><head>{NOINDEX}<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Prices in the Patent Rolls</title><style>{wv.CSS}
.pages{{list-style:none;padding:0;margin:22px 0}}.pages li{{margin:0 0 14px}}.pages a{{font-size:18px;font-weight:600}}
.kinds{{columns:2 16rem}}.kinds li{{margin:0 0 8px;break-inside:avoid}}.kinds a{{font-size:16px;font-weight:500}}</style></head>
<body><main><h1>Prices in the Patent Rolls</h1>
<p class="lede">What the crown charged, as the calendared rolls of medieval England record it: the data behind a publication in progress. Read from the entries by rules, each sale or fee counted once.</p>
<ul class="pages">
<li><a href="{PAGES[0]}">The price of a person</a><br><span class="muted">{len(sales):,} sales of a ward's marriage or lands, {sales[0]["y"]} to {sales[-1]["y"]}</span></li>
<li><a href="{PAGES[1]}">The price of a confirmation</a><br><span class="muted">{len(fees):,} fees to confirm an older grant, {min(fy)} to {max(fy)}</span></li>
<li><a href="{PAGES[2]}">Everything the rolls price</a><br><span class="muted">Every sum given a role, what the king took and what he paid: what "priced" means, and how it was made</span></li>
</ul>
<h2 id="kinds">Each kind of price</h2>
<p class="muted">A first sort by rules, each act counted once, each with how it was made; not yet read entry by entry. The
kinds the rules name come first, by the entries naming money; the rest after.</p>
<ul class="pages kinds">{"".join(f'<li><a href="{name}">{html.escape(kind[:1].upper() + kind[1:])}</a> '
                                  f'<span class="muted">{n:,}</span></li>' for kind, name, n in kinds)}</ul>
<p class="muted">From <a href="https://readingtherolls.com">Reading the Rolls</a>.</p>
</main></body></html>
"""
    with open(os.path.join(args.out, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(gated(framed(index, "index.html")))
    open(os.path.join(args.out, ".nojekyll"), "w").close()     # serve the files as they are
    moved = move_stale_aside(args.out, set(PAGES) | {name for _, name, _ in kinds})
    print(f"site -> {args.out}: index.html, {', '.join(PAGES)} and {len(kinds)} kind pages"
          + (f"; no longer written, moved to _superseded beside it: {', '.join(moved)}" if moved else ""))


if __name__ == "__main__":
    main()
