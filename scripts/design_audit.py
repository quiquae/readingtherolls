#!/usr/bin/env python3
"""Measure the stylesheet against DESIGN-RULES, now, rather than in August.

`docs/DESIGN-RULES.md` §14 is headed "Audit -- measured, not estimated" and it
is exactly that. It is also dated 2026-08-16, and by 2026-09-22 most of what it
records had been fixed and the table still said otherwise: 32 literal hexes
where there are none, a gold accent at 2.73:1 that is now vermilion at 4.98:1.
A measurement written into prose stops being a measurement. This runs it.

FOUR MEASUREMENT TRAPS, each of which I walked into before getting this right,
and each of which would have reported a defect that is not there:

  A HEX IN A TOKEN IS NOT A HEX IN A COMPONENT. R-01 says a component must
  reference a custom property, so `--accent: #D12B1D` is the rule being obeyed
  and `color: #D12B1D` is the rule being broken. Counting both gave "17
  defects" against a file that has none.

  A BREAKPOINT IS NOT A READING MEASURE. `@media (max-width: 40rem)` is a
  viewport; `max-width: 68ch` on a paragraph is a measure. Grepping
  `max-width:` gave "10 distinct reading measures" for a file whose reading
  measure is one token, `--w-text`.

  AN INSET FLAT RULE IS NOT A SHADOW. R-96 bans depth. `box-shadow: inset 2px
  0 0 var(--accent)` has no blur and no spread: it draws a 2px marker inside
  the box, which is what you use when a `border-left` would shift the content
  2px. Counted as a shadow it is a defect; measured for blur it is a border.

  A COMMENTED-OUT PALETTE IS NOT SHIPPED. A full dark token set sits in a
  block comment in site.css, deliberately parked and never rendered. Read as
  live CSS it doubles every token and reports colours nobody can see.

ON 1 NOVEMBER 2026 THIS SCRIPT SAID "every measure within target" WHILE:

  the filter a reader had just applied on /search printed vermilion on a
  vermilion fill, invisible, because `.search2 .facet-active` set the ground
  of a component whose text the system had already set to the same token;

  /families, /places, /counties and /kings kept a sunk table ground the file's
  own later rule had abolished, and "a section, not a box" lost on /entry the
  same way, because `.entry2 .e2people` outranks `.e2people`;

  a name on /king and a name on /glossary were underlined two different ways;

  three labels were set at `font: 11px Georgia`, a fourth family of size and a
  third of face, which `font-size:` never saw; and one colour was `rgba()`,
  which a search for hexes never saw;

  eight breakpoints stood where §5.2 allows two, printed below the table as an
  observation nobody was obliged to read.

Every number in its table was true. It asked what each VALUE was and never who
wins, and a stylesheet built in layers fails on who wins. So it now asks that
too: `page_restyles` is the rule the file states at its own "Page layout"
heading ("a page may only lay things out here"), and the rest close the gaps
above.

CONTRAST IS MEASURED AGAINST BOTH BACKGROUNDS. `--paper` and `--paper-sunk`
are both real, and a border that clears 3:1 on the page can fail on a sunk
panel: `--rule-strong` was 3.02 on paper and 2.75 on sunk while bounding the
masthead search input and a checkbox, which is what WCAG 1.4.11 is about. The
worse of the two is the one that counts.

R-12 FORBIDS ASSERTING A RATIO IN A COMMENT, because a comment claiming
"darkened for AA contrast" sat above a colour at 2.73:1 for weeks. This script
is where the numbers are allowed to live, because here they are computed.

    python3 scripts/design_audit.py
    python3 scripts/design_audit.py --strict    # exit 1 on any defect

Exit 0 when every measure is within target, 1 with --strict when one is not.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSS = os.path.join(ROOT, "web", "static", "css", "site.css")

# WCAG 2.1: 4.5:1 for body text, 3:1 for large text and for the visual
# information that identifies a UI component or its state (1.4.11).
TEXT_BAR = 4.5
UI_BAR = 3.0
# Tokens that are backgrounds or decorative hairlines. A background is what
# contrast is measured AGAINST, and a hairline separator carries no
# information a reader needs, so neither is held to a foreground bar.
NOT_FOREGROUND = ("--paper", "--paper-sunk", "--bg", "--highlight",
                  "--rule", "--band", "--window")
UI_BOUNDARY = ("--rule-strong",)


def live_css() -> str:
    """site.css with block comments removed.

    Load-bearing: a full dark palette is parked in a comment in this file and
    has never rendered."""
    return re.sub(r"/\*.*?\*/", " ", open(CSS, encoding="utf-8").read(),
                  flags=re.S)


def tokens(css: str) -> dict:
    return {m.group(1): m.group(2) for m in
            re.finditer(r"(--[-\w]+)\s*:\s*(#[0-9A-Fa-f]{3,8})\s*[;}]", css)}


def _lum(h: str) -> float:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def f(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a: str, b: str) -> float:
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------------------
# the measures


def hexes_in_components(css: str) -> list:
    """R-01: a literal hex outside a custom-property declaration."""
    out = []
    for m in re.finditer(r"([-\w]+)\s*:\s*([^;{}]*#[0-9A-Fa-f]{3,8}[^;{}]*)",
                         css):
        if not m.group(1).startswith("--"):
            out.append(f"{m.group(1)}: {m.group(2).strip()[:50]}")
    return out


def literal_colours(css: str) -> list:
    """R-01 again: `rgba(39,132,88,.14)` is a literal colour with no # in it."""
    return [f"{m.group(1)}: {m.group(2).strip()[:50]}" for m in re.finditer(
        r"([-\w]+)\s*:\s*([^;{}]*\b(?:rgb|hsl)a?\([^;{}]*)", css)
        if not m.group(1).startswith("--")]


def type_off_the_scale(css: str) -> list:
    """R-15: a size in the `font:` shorthand, which `font-size:` never sees."""
    return [m.group(0)[:60] for m in re.finditer(r"\bfont:[^;}]*", css)
            if re.search(r"\d(?:px|rem|em|pt)\b", m.group(0))]


# What a rule looks like and not where it sits.
_SKIN = re.compile(r"^(?:color|background(?:-color|-image)?|border(?:-[a-z-]+)?|"
                   r"font(?:-[a-z-]+)?|text-decoration(?:-[a-z-]+)?|outline)$")
_PAGE = re.compile(r"^\.[a-z]+2\s+(.+)$")


def _rules(css: str) -> list:
    """(selector, property names) for every rule, @media bodies included.

    A rule's body holds no braces and the regex cannot start a selector
    across one, so an @media prelude can never be read as part of a selector."""
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        props = [d.split(":", 1)[0].strip() for d in m.group(2).split(";")
                 if ":" in d]
        out.append((re.sub(r"\s+", " ", m.group(1)).strip(), props))
    return out


def page_restyles(css: str) -> list:
    """A page rule that changes how a system component LOOKS.

    site.css states the rule at its "Page layout" heading: "Colour and type
    come from the system above; a page may only lay things out here." A page
    scope outranks the bare class, so it does not matter where in the file the
    system's rule stands or how much later it was written: `.familieslist2
    .data-table` beat "tables are apparatus, not boxes" for two months. A
    selector only the page uses is the page's own component and is not asked
    about."""
    rules = _rules(css)
    system = {s.strip() for sel, _ in rules for s in sel.split(",")
              if not _PAGE.match(s.strip())}
    out = []
    for sel, props in rules:
        for s in sel.split(","):
            m = _PAGE.match(s.strip())
            skin = [p for p in props if _SKIN.match(p)]
            if m and skin and m.group(1) in system:
                out.append(f"{s.strip()} {{ {', '.join(skin)} }}")
    return out


def second_links(css: str) -> list:
    """A link underlined with a border: there is one link, and it is `main a`."""
    return [m.group(1).strip()[:70] for m in re.finditer(
        r"([^{}]+)\{([^{}]*)\}", css)
        if re.search(r"text-decoration:\s*none", m.group(2))
        and re.search(r"border-bottom:\s*1px solid var\(--rule-strong\)",
                      m.group(2))]


def element_measures(css: str) -> Counter:
    """max-width on an element, with media-query conditions excluded.

    `@media (max-width: 40rem)` -- the condition sits inside parentheses after
    @media, so the whole prelude is dropped before looking."""
    body = re.sub(r"@media[^{]*", " ", css)
    return Counter(m.group(1) for m in
                   re.finditer(r"max-width:\s*([0-9.]+(?:ch|rem|px))", body))


def reading_measure(css: str) -> list:
    """R-25 asks for ONE reading measure, and it is a token: `--w-text`.

    Counting distinct element max-widths is not that rule. A search box at
    34rem, a note cell at 24rem and a map at 38rem are three components, not
    three ways of setting a paragraph; the reading measure is what a line of
    the calendar is set to, and there is exactly one of those. Reported as a
    count once, which called seven deliberate component widths a defect, and
    the count was the wrong instrument rather than the CSS being wrong.

    So this checks the rule and nothing else: one `--w-text`, declared once.
    Pairs of component widths a rem or two apart are printed by `near_widths`
    as an observation for a human, and are NOT defects -- 24rem is a note cell
    and 26rem is a filter, 38rem is a map and 40rem is a filter in a sticky
    header, and calling those three violations makes an instrument that cries
    wolf, which is worse than no instrument."""
    out = []
    tok = [t.strip() for t in re.findall(r"--w-text:\s*([^;}]+)", css)]
    if len(set(tok)) != 1:
        out.append(f"--w-text declared {len(tok)} times with {len(set(tok))}"
                   f" different values: {tok}")
    return out


def near_widths(css: str) -> list:
    """Component widths close enough that one may be the other, mistyped.

    An observation, not a defect. Worth a glance and nothing more."""
    rems = sorted({float(v[:-3]) for v in element_measures(css)
                   if v.endswith("rem")})
    return [f"{a:g}rem and {b:g}rem" for a, b in zip(rems, rems[1:])
            if 0 < b - a <= 2]


def breakpoints(css: str) -> Counter:
    """§5.2 allows two: 640px, spelled 40rem, and 900px, spelled 899px."""
    return Counter(m.group(1) for m in
                   re.finditer(r"@media[^{]*?max-width:\s*([0-9.]+(?:rem|px|em))",
                               css))


def shadows(css: str) -> tuple[list, list]:
    """(depth shadows, flat inset rules). Only the first is what R-96 bans."""
    depth, flat = [], []
    for m in re.finditer(r"box-shadow:\s*([^;}]+)", css):
        v = m.group(1).strip()
        # `none` takes a shadow AWAY: MapLibre's popups and zoom buttons carry
        # the vendor's black shadows, and site.css removes them (2026-11-02).
        # Counting the removal as depth would make the rule punish obeying it.
        if v == "none":
            continue
        lengths = re.findall(r"(-?[0-9.]+)(?:px|rem|em)", v)
        blur = float(lengths[2]) if len(lengths) >= 3 else 0.0
        spread = float(lengths[3]) if len(lengths) >= 4 else 0.0
        (flat if v.startswith("inset") and blur == 0 and spread == 0
         else depth).append(v[:70])
    return depth, flat


def unused_tokens(css: str, tok: dict) -> list:
    return [f"{k}: {v}" for k, v in sorted(tok.items())
            if not re.search(r"var\(" + re.escape(k) + r"\b", css)]


def contrast(css: str, tok: dict) -> list:
    """(token, value, worst ratio, bar, where it fails) per foreground token."""
    backs = [tok[b] for b in ("--paper", "--paper-sunk") if b in tok]
    rows = []
    for name, val in sorted(tok.items()):
        if name in NOT_FOREGROUND or "-bg" in name or "font" in name:
            continue
        if not re.search(r"var\(" + re.escape(name) + r"\b", css):
            continue                      # unused: reported separately
        bar = UI_BAR if name in UI_BOUNDARY else TEXT_BAR
        worst = min((ratio(val, b) for b in backs), default=0.0)
        rows.append((name, val, worst, bar))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--strict", action="store_true",
                    help="exit 1 if any measure is over target")
    a = ap.parse_args(argv)

    css = live_css()
    tok = tokens(css)
    defects = []

    print(f"web/static/css/site.css, {len(css) / 1024:.0f} KB of live CSS"
          f" ({len(tok)} colour tokens)\n")

    fs = sorted(set(m.group(1).strip() for m in
                    re.finditer(r"font-size:\s*([^;}]+)", css)))
    radii = sorted(set(m.group(1).strip() for m in
                       re.finditer(r"border-radius:\s*([^;}]+)", css)))
    depth, flat = shadows(css)
    comp_hex = hexes_in_components(css)
    measures = element_measures(css)
    bps = breakpoints(css)
    uppercase = re.findall(r"text-transform:\s*uppercase", css)
    negls = re.findall(r"letter-spacing:\s*-[0-9.]+e?m", css)
    trans = sorted(set(m.group(1).strip() for m in
                       re.finditer(r"transition:\s*([^;}]+)", css)))
    clamps = [v for v in fs if "clamp" in v]
    rgb = literal_colours(css)
    off_scale = type_off_the_scale(css)
    restyles = page_restyles(css)
    links = second_links(css)
    animated = re.findall(r"(?<![\w-])animation(?:-name)?\s*:", css)
    tracking = sorted(set(m.group(1).strip() for m in
                          re.finditer(r"letter-spacing:\s*([^;}]+)", css)))

    table = [
        ("literal hex in a component", len(comp_hex), 0, "R-01"),
        ("literal rgb() or hsl()", len(rgb), 0, "R-01"),
        ("distinct font-size values", len(fs), 7, "R-15"),
        ("literal size in font:", len(off_scale), 0, "R-15"),
        ("fluid clamp() font sizes", len(clamps), 0, "R-16"),
        ("distinct border-radius values", len(radii), 1, "R-96"),
        ("box-shadow used for depth", len(depth), 0, "R-96"),
        ("distinct transition values", len(trans), 1, "R-85"),
        ("reading-measure faults", len(reading_measure(css)), 0, "R-25"),
        ("text-transform: uppercase", len(uppercase), 0, "R-22"),
        ("negative letter-spacing", len(negls), 0, "R-18"),
        ("colour tokens with no use", len(unused_tokens(css, tok)), 0, "R-15"),
        ("distinct letter-spacing values", len(tracking), 2, "R-21"),
        ("an animation declared", len(animated), 0, "R-86"),
        ("distinct breakpoints", len(bps), 2, "5.2"),
        ("a page restyling the system", len(restyles), 0, "16"),
        ("a link underlined by a border", len(links), 0, "R-05"),
    ]
    print(f"{'measure':<32}{'now':>5}{'target':>8}  rule    ")
    for name, now, target, rule in table:
        over = now > target
        if over:
            defects.append(f"{rule} {name}: {now} (target {target})")
        print(f"{name:<32}{now:>5}{target:>8}  {rule:<7}"
              f" {'OVER' if over else 'ok'}")

    print(f"\ncontrast, against the worse of --paper and --paper-sunk")
    for name, val, worst, bar in contrast(css, tok):
        ok = worst >= bar
        if not ok:
            defects.append(f"WCAG {name} {val}: {worst:.2f} needs {bar}")
        print(f"  {name:<22}{val:<9}{worst:>6.2f}  needs {bar}  "
              f"{'PASS' if ok else 'FAILS'}")

    for note in reading_measure(css):
        print(f"\nR-25: {note}")
    print(f"\ncomponent max-widths (not the reading measure): {dict(measures)}")
    near = near_widths(css)
    if near:
        print("  within 2rem of each other, worth a glance, not a defect: "
              + ", ".join(near))
    print(f"\nbreakpoints: {dict(bps)}")
    close = sorted(float(re.sub(r'[a-z]+$', '', b)) for b in bps
                   if b.endswith("rem"))
    crowded = [(a_, b_) for a_, b_ in zip(close, close[1:]) if 0 < b_ - a_ <= 4]
    if crowded:
        print("  crowded (within 4rem, so doing the same job): "
              + ", ".join(f"{a_:g}/{b_:g}rem" for a_, b_ in crowded))
    if flat:
        print(f"\ninset flat rules, not shadows (R-96 bans depth): {len(flat)}")
        for v in flat:
            print(f"  {v}")
    for title, found in (("literal hexes to replace with tokens", comp_hex),
                         ("literal colours to replace with tokens", rgb),
                         ("sizes off the scale", off_scale),
                         ("page rules restyling a system component", restyles),
                         ("links underlined by a border", links)):
        if found:
            print(f"\n{title}:")
            for v in found:
                print(f"  {v}")
    for v in unused_tokens(css, tok):
        print(f"\nunused token (deleting is a valid change, §15): {v}")

    print()
    if defects:
        print(f"{len(defects)} defect(s):")
        for d in defects:
            print(f"  {d}")
        return 1 if a.strict else 0
    print("every measure within target")
    return 0


if __name__ == "__main__":
    sys.exit(main())
