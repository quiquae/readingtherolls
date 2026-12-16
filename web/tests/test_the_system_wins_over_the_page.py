"""A page may lay itself out. It may not restyle the system.

site.css says so at its own "Page layout" heading: "Colour and type come from
the system above; a page may only lay things out here." Nothing held that, and
on 1 November 2026 the stylesheet was found to be fighting itself. The design
pass of September wrote what it wanted ("tables are apparatus, not boxes", "a
section, not a box") as bare classes, near the end of the file, and the ported
page rules above them, one class stronger, went on winning:

  /families, /places, /counties and /kings kept the sunk table ground that had
  been abolished, because `.familieslist2 .data-table` (0,2,0) outranks
  `.data-table` (0,1,0) wherever it stands, and /people alone had been named
  in the fix, so /people looked different from the other four.

  "People named" stayed a card on every entry page.

  The filter a reader had just applied on /search printed vermilion on a
  vermilion fill: `.facet-active` set the text and `.search2 .facet-active`
  the ground, each reasonable alone, and the label could not be read.

`scripts/design_audit.py` printed "every measure within target" through all of
it, because it asks what each value is and never who wins. So the rule itself
is measured now: 80 page rules restyled a system component on 1 November, and
this file holds the count at none.

A selector only one page uses is that page's own component and is not asked
about, and every property that places a thing rather than paints it is free.
"""
import re
import subprocess
import sys
from pathlib import Path

from scripts.design_audit import (breakpoints, live_css, literal_colours,
                                  page_restyles, second_links,
                                  type_off_the_scale)

REPO = Path(__file__).resolve().parents[2]


def test_no_page_restyles_a_system_component():
    assert page_restyles(live_css()) == []


def test_there_is_one_link():
    assert second_links(live_css()) == []


def test_every_colour_is_a_token():
    assert literal_colours(live_css()) == []


def test_every_size_is_on_the_scale():
    assert type_off_the_scale(live_css()) == []


def test_nothing_animates_on_load():
    """R-86. `.reveal` faded the count strip of four pages in over 0.7s; the
    reduced-motion block's `animation-duration` is a brake, not an animation."""
    css = live_css()
    assert not re.findall(r"(?<![\w-])animation(?:-name)?\s*:", css)
    js = (REPO / "web" / "static" / "js" / "coverage.js").read_text(encoding="utf-8")
    assert "Chart.defaults.animation = false" in js


def test_there_are_two_breakpoints():
    """§5.2, as this file spells them: 40rem is 640px and 899px is 900px less
    one. There were eight, three of them inside 64px of each other."""
    assert set(breakpoints(live_css())) == {"40rem", "899px"}


def test_the_audit_agrees():
    """`--strict` is what a person runs, so it has to say the same."""
    r = subprocess.run([sys.executable, "scripts/design_audit.py", "--strict"],
                       cwd=REPO, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-1500:]


# Each measure has to be able to fail, on the fault as it shipped.

def test_a_restyle_is_caught_as_it_shipped():
    css = (".data-table { background-color: transparent; }\n"
           ".familieslist2 .data-table { background-color: var(--paper-sunk); }")
    assert page_restyles(css) == [
        ".familieslist2 .data-table { background-color }"]


def test_a_ground_on_a_class_that_set_only_its_text_is_caught():
    """The invisible filter. The two rules share no property, so comparing
    their values, the first thing tried, passes it."""
    css = (".facet-active { color: var(--accent); }\n"
           ".search2 .facet-active { background: var(--accent); }")
    assert page_restyles(css) == [".search2 .facet-active { background }"]


def test_a_rule_inside_a_media_block_is_read():
    css = (".x { color: red; }\n"
           "@media (max-width: 40rem) { .a2 .x { border: 0; } }")
    assert page_restyles(css) == [".a2 .x { border }"]


def test_laying_a_component_out_is_allowed():
    css = (".data-table { color: red; }\n"
           ".a2 .data-table { margin: 0; max-width: 40rem; display: grid; }")
    assert page_restyles(css) == []


def test_a_pages_own_component_is_its_own():
    assert page_restyles(".map2 .dot-place { background: var(--link); }") == []


def test_a_second_link_is_caught_as_it_shipped():
    css = (".king2 .mini-list a { text-decoration: none;"
           " border-bottom: 1px solid var(--rule-strong); }")
    assert second_links(css) == [".king2 .mini-list a"]


def test_a_tab_underlined_by_its_state_is_not_a_second_link():
    css = ".tabs a { text-decoration: none; border-bottom: 2px solid transparent; }"
    assert second_links(css) == []


def test_a_literal_colour_without_a_hash_is_caught():
    assert literal_colours(".x { background: rgba(39,132,88,.14); }")
    assert not literal_colours(":root { --x: rgba(0,0,0,.1); }")


def test_a_size_in_the_shorthand_is_caught():
    assert type_off_the_scale(".x { font: 11px Georgia, serif; }")
    assert not type_off_the_scale(".x { font: 400 var(--fs-14)/1.45 var(--font-ui); }")


# What a reader saw, each pinned where it was fixed.

def _css() -> str:
    return (REPO / "web" / "static" / "css" / "site.css").read_text(encoding="utf-8")


def test_a_number_stands_under_its_heading():
    """`.fam-n` is (0,1,0) and `.data-table td` (0,1,1), so the cell lost and
    `th.fam-n` won: headings right, numbers left, 92 to 142px from the column
    they head, measured on /families at 1280."""
    assert re.search(r"th\.fam-n,\s*td\.fam-n\s*\{[^}]*text-align:\s*right", _css())


def test_a_disclosure_sets_the_size_of_what_it_reveals():
    """Redefining --fs-18 inside a fold reaches a rule that asks for the token
    and never a plain <p>, which inherits 18px as a computed length: 12 of 98
    folds. test_a_fold_never_shouts reads classes, so it cannot see this."""
    assert re.search(r"^details \{ font-size: var\(--fs-14\); \}$", _css(), re.M)


def test_the_navigation_keeps_its_place_without_the_masthead_search():
    """/search and the 404 drop the masthead's box, and the nav came 391px left
    with it at 1280: "the top bar shifting", the owner, 18 September."""
    assert re.search(r"\.header-inner nav \{ margin-inline-start: auto; \}", _css())
