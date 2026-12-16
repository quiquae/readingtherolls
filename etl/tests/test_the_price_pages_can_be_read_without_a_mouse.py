"""The price pages read by keyboard, by touch and at 14px, as they are written (17 November 2026).

The 29 pages held 51,850 Tab stops, 50,007 of them dots that were links (49,275 with no name); a dot told its sum
only on hover; text under 14px stood on 56 of 58 page-widths; the two read series had no way home; and the
site writer opened a page for writing before it framed it, so a refusal emptied the page. Chrome asks the
rest (scripts/check_the_price_pages_in_a_browser.py); these hold what the written HTML can show.
"""
import re

import pytest


def _sizes(css: str) -> list[float]:
    return [float(v) for v in re.findall(r"font-size:\s*([\d.]+)px", css)] + \
           [float(v) for v in re.findall(r"font:[^;}]*?([\d.]+)px", css)]


def test_no_word_on_a_price_page_is_set_under_14px(tmp_path, monkeypatch):
    from scripts import confirmation_view as cv
    from scripts import everything_view as ev
    from scripts import price_kind_pages as kp
    from scripts import price_maps as pm
    from scripts import price_pages_site as site
    from scripts import ward_marriage_view as v
    monkeypatch.setattr(ev.kp, "pages", lambda: [])
    out = tmp_path / "e.html"
    monkeypatch.setattr("sys.argv", ["everything_view.py", "--out", str(out)])
    ev.main()
    every = "".join(re.findall(r"<style>(.*?)</style>", out.read_text(encoding="utf-8"), flags=re.S))
    for name, css in (("ward", v.CSS), ("maps", pm.CSS), ("kinds", kp.CSS), ("confirmations", cv.CSS),
                      ("everything", every), ("frame", site.FRAME_CSS)):
        small = [s for s in _sizes(css) if s < 14]
        assert _sizes(css) and not small, (name, small)


def test_a_chart_is_one_tab_stop_and_its_dots_are_no_links():
    from scripts import ward_marriage_view as v
    pts = [{"s": f"patent-x-{i:05d}", "y": 1300 + i, "m": 10.0 + i, "k": "marriage", "t": "", "g": "g", "v": "x"}
           for i in range(6)]
    html = v.chart(pts, v.WHAT, {"all": "Every sale", "crown": "Crown servants"}, None, "b50", "sale")
    svg = re.search(r'<svg id="dots"[^>]*>', html).group(0)
    assert 'tabindex="0"' in svg and 'aria-describedby="keys"' in svg and 'id="keys"' in html
    assert html.count('tabindex="0"') == 1 and "<a " not in html
    assert "el('a'" not in v.SCRIPT and "dotField(svg" in v.SCRIPT


def test_a_map_is_one_tab_stop_a_panel_and_its_dots_are_no_links():
    from scripts import price_maps as pm
    items = [{"county": "Devon", "href": "https://readingtherolls.com/entry/x", "kind": "a", "tags": {"t"},
              "label": "1300, a, 5 marks, Devon", "tip": ["1300", "5 marks"]} for _ in range(3)]
    html = pm.figure([("1300-49", items), ("1350-99", items)], {"a": "A"}, {"all": "All", "t": "T"}, hid="where",
                     title="Where", note="Note.")
    svgs = re.findall(r"<svg viewBox[^>]*>.*?</svg>", html, flags=re.S)
    assert len(svgs) == 2 and all('tabindex="0"' in s and "<a " not in s for s in svgs)
    assert all('aria-describedby="keys-where"' in s for s in svgs) and 'id="keys-where"' in html
    assert '"h": "https://readingtherolls.com/entry/x"' in html


def test_a_choice_of_one_shows_no_chips():
    from scripts import ward_marriage_view as v
    pts = [{"s": f"s{i}", "y": 1300 + i, "m": 5.0, "k": "marriage", "t": "", "g": "g", "v": "x"} for i in range(6)]
    assert 'class="chips"' not in v.chart(pts, v.WHAT, {"all": "All"}, None, "b50", "sum")
    assert 'class="chips"' in v.chart(pts, v.WHAT, {"all": "All", "crown": "Crown"}, None, "b50", "sum")


def test_a_range_is_set_with_an_en_dash_that_does_not_break():
    from scripts import price_kind_pages as kp
    pts = [{"y": 1300 + i % 90, "m": 1.0 + i, "k": "pc"} for i in range(40)]
    period, group = kp.by_period(pts), kp.by_group(pts)
    assert '<span class="nw">1300–1349</span>' in period and "–" in group
    assert not re.search(r">\d{4}-\d{4}<|\d-\d", re.sub(r"<[^>]+>", " ", period + group))
    assert '<table class="num">' in period


def test_a_long_page_says_what_is_on_it():
    from scripts import price_maps as pm
    body = "".join(f'<h2 id="s{i}">Part <i>{i}</i></h2>' for i in range(5))
    toc = pm.contents(body)
    assert toc.count("<a href=\"#s") == 5 and "Part 3" in toc and 'aria-label="On this page"' in toc
    assert pm.contents(body.replace('<h2 id="s4">', "<h2>").replace('<h2 id="s3">', "<h2>")) == ""


def _page(title="Mortmain licence", nav='<nav class="also"><a href="index.html">Home</a></nav>'):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title><style></style></head>'
            f'<body><main>{nav}<h1>x</h1><svg><title>a dot</title></svg></main></body></html>')


def test_every_page_has_the_same_way_home_and_names_the_site():
    from scripts import price_pages_site as site
    page = site.framed(_page(), "price-of-mortmain-licence.html")
    assert page.index('class="skip-link" href="#main"') < page.index('<nav class="site"') < page.index('<main id="main">')
    assert re.findall(r'<nav class="site".*?</nav>', page)[0].count("<a ") == 4 and 'class="also"' not in page
    assert "<title>Mortmain licence · Prices in the Patent Rolls</title>" in page and "<title>a dot</title>" in page
    own = site.framed(_page(), "prices-everything.html")
    assert '<a href="prices-everything.html" aria-current="page">' in own and own.count('aria-current="page"') == 1
    with pytest.raises(SystemExit):
        site.framed(_page(nav='<nav class="also">a</nav><nav class="also">b</nav>'), "x.html")


def test_a_page_the_frame_refuses_is_left_as_it_was(tmp_path, monkeypatch):
    from scripts import price_pages_site as site
    monkeypatch.setattr(site.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(site.kp, "pages", lambda: [])
    for name in site.PAGES:
        (tmp_path / name).write_text(_page().replace("<main>", "<div>").replace("</main>", "</div>"), encoding="utf-8")
    before = (tmp_path / site.PAGES[0]).read_text(encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["price_pages_site.py", "--db", "x.db", "--out", str(tmp_path)])
    with pytest.raises(SystemExit):
        site.main()
    assert (tmp_path / site.PAGES[0]).read_text(encoding="utf-8") == before


def test_a_kind_page_no_longer_written_leaves_the_site(tmp_path):
    """10 December 2026: once confirmations left the other kinds, exemptions fell below a page of their own, and the
    page made on 25 November would have stayed on the site, its figures those of a sort no longer made."""
    from scripts import price_pages_site as site
    out = tmp_path / "site"
    out.mkdir()
    for name in ("price-of-exemption.html", "price-of-mortmain-licence.html"):
        (out / name).write_text(site.gated(_page()), encoding="utf-8")
    (out / "price-of-notes.html").write_text(_page(), encoding="utf-8")          # not one of the site's own pages
    (out / "index.html").write_text(site.gated(_page()), encoding="utf-8")         # locked, and no kind page
    assert site.move_stale_aside(str(out), {"price-of-exemption.html", "price-of-mortmain-licence.html"}) == []
    assert not (tmp_path / "_superseded").exists()                                 # nothing stale, no folder made
    moved = site.move_stale_aside(str(out), {"price-of-mortmain-licence.html"})
    assert moved == ["price-of-exemption.html"]
    assert sorted(p.name for p in out.iterdir()) == ["index.html", "price-of-mortmain-licence.html", "price-of-notes.html"]
    # Never deleted: moved beside the site, not inside it, so the site does not serve it and nothing is lost.
    kept = list((tmp_path / "_superseded").glob("*/price-of-exemption.html"))
    assert len(kept) == 1 and kept[0].read_text(encoding="utf-8") == site.gated(_page())


def test_the_lock_hides_the_page_under_it_and_says_a_wrong_word():
    from scripts import price_pages_site as site
    page = site.gated(_page())
    assert "html.locked body>:not(#gate){visibility:hidden}" in page and 'classList.add("locked")' in page
    assert 'id="gate-x" class="muted" aria-live="polite"' in page and 'aria-invalid' in page
    assert page.index('id="gate"') < page.index("<main>")
