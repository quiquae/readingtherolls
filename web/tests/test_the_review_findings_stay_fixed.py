"""What the full design review of 10 November 2026 found, held fixed.

Read in Chrome over every page type at 390 and 1280
(`docs/review/2026-11-10-the-full-design-review.md`), with the static audit
(`scripts/design_audit.py --strict`) on target before and after:

- BELOW 900px THE SECTION HEADS OUTRANKED THE TITLE. `h1` is 26px there and
  `h2` was 26px and bold, so on every phone page with a section ("Who" on
  /browse, "People named" on an entry) the page's own title was the least
  of its headings. DESIGN-RULES §4.1 puts the h1 above the h2 at both widths.
- ON A PHONE AN APPARATUS ITEM BROKE ACROSS LINES. The entry's margin items
  were `display: inline`, so "regnal year" ended one line and "33" began the
  next, beside "Lincoln".
- THE ERA ROWS' YEARS WERE IN THE ACCENT, AND EACH ROW IS A LINK. R-04 keeps
  `--accent` off links; it marks only the era the page is showing.
- THE RESULT A READER CAME BACK TO WAS MARKED BY ITS GROUND ALONE, which
  R-07 says vanishes on a poor screen and R-10 says cannot carry a state.
"""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[2] / "web" / "static" / "css"
       / "site.css").read_text()
NAKED = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)


def _scale() -> dict:
    root = re.search(r":root\s*\{(.*?)\n\}", NAKED, re.S)
    assert root, "no :root token block in site.css"
    return {m.group(1): float(m.group(2))
            for m in re.finditer(r"(--fs-\d+)\s*:\s*([\d.]+)rem", root.group(1))}


def _media(condition: str) -> list[tuple[int, str]]:
    """(offset, body) of every top-level @media block with this condition."""
    out = []
    for m in re.finditer(r"@media\s*\(" + re.escape(condition) + r"\)\s*\{", NAKED):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(NAKED[i], 0)
            i += 1
        out.append((m.start(), NAKED[m.end():i - 1]))
    return out


def _size(body: str):
    m = re.search(r"font(?:-size)?\s*:[^;]*?var\((--fs-\d+)\)", body)
    return m.group(1) if m else None


def _headings() -> dict:
    """{width: {h1: rem, ...}} as the cascade resolves the four headings."""
    scale = _scale()
    base, where = {}, {}
    for m in re.finditer(r"(?m)^(h[1-4])\s*\{([^}]*)\}", NAKED):
        base[m.group(1)] = _size(m.group(2))
        where[m.group(1)] = m.start()
    assert set(base) == {"h1", "h2", "h3", "h4"}, base
    wide = dict(base)
    for at, body in _media("min-width: 900px"):
        # a bare `h2 {`, not `.person-head h2 {`: only the element's own rule
        for m in re.finditer(r"(?<![\w.#>~+-])(?<![\w.#>~+-] )(h[1-4])\s*\{([^}]*)\}", body):
            # `font:` resets the size, so a wide size declared before its base
            # rule loses to it: only a later block counts.
            if _size(m.group(2)) and at > where[m.group(1)]:
                wide[m.group(1)] = _size(m.group(2))
    return {w: {h: scale[t] for h, t in d.items()}
            for w, d in (("phone", base), ("wide", wide))}


def test_the_title_outranks_every_section_head_at_both_widths():
    for width, size in _headings().items():
        assert size["h1"] > size["h2"], (width, size)
        assert size["h2"] >= size["h3"] >= size["h4"], (width, size)


def test_a_wide_heading_size_comes_after_the_rule_it_overrides():
    """The trap the fix had to step round: written where the h1's wide size
    already sat, before `h2 { font: ... }`, the h2's would be reset by it."""
    sizes = _headings()
    assert sizes["wide"]["h2"] > sizes["phone"]["h2"], sizes


def test_an_apparatus_item_does_not_break_across_lines_on_a_phone():
    rules = [m.group(1) for _, body in _media("max-width: 899px")
             for m in re.finditer(r"\.entry__apparatus\s*>\s*div\s*\{([^}]*)\}", body)]
    assert rules, "no phone rule for the entry's apparatus items"
    for r in rules:
        display = re.search(r"display\s*:\s*([\w-]+)", r)
        assert display and display.group(1) != "inline", r


def test_the_era_rows_keep_the_accent_for_the_era_shown():
    when = re.search(r"(?m)^\.rail-when\s*\{([^}]*)\}", NAKED)
    assert when, "no .rail-when rule"
    assert "--accent" not in when.group(1), when.group(1)
    assert re.search(r"\.rail-row\.on\s+\.rail-when\s*\{[^}]*color\s*:\s*var\(--accent\)",
                     NAKED), "the era shown lost its mark"


def test_the_result_a_reader_came_back_to_has_more_than_a_ground():
    rule = re.search(r"\.result:target\s*\{([^}]*)\}", NAKED)
    assert rule, "no .result:target rule"
    assert re.search(r"box-shadow\s*:\s*inset|border", rule.group(1)), rule.group(1)


def test_a_chips_count_is_set_apart_by_tone_not_opacity():
    """Muted ink at 80% opacity rendered at 3.64:1 on /search's chips, 32
    counts on a person's entries page and 3 on their connections."""
    rule = re.search(r"\.chip \.freq, \.chip \.n\s*\{([^}]*)\}", NAKED)
    assert rule, "no rule for a chip's count"
    assert "opacity" not in rule.group(1), rule.group(1)
    for part in (".freq", ".n"):
        # a selected chip is ink on paper turned over: its count must follow
        assert re.search(r"\.chip\.on " + re.escape(part) + r"\b[^{]*\{[^}]*var\(--paper\)",
                         NAKED), part


def test_a_life_link_on_the_connections_page_is_a_finger_high():
    """18 "life N" links, 3 "Dead by" bounds and a card's word measured 20px
    tall at 390 on /person/<slug>/connections, each within 12px of the next
    link: under R-73's 24px with no room for the spacing exception."""
    life = re.search(r"(?m)^\.life-ref\s*\{([^}]*)\}", NAKED)
    assert life and "min-height: 24px" in life.group(1), life and life.group(1)
    assert re.search(r"\.band-bound a, a\.tcard-word\s*\{[^}]*min-height:\s*24px", NAKED)
