"""The settled palette, held by its winning declarations.

The stylesheet is layered: July's base, then the notebook theme, each
free to re-declare a token. Whichever :root declaration comes last wins,
so a stray override late in the file changes the whole site silently --
which is how the links went leadpoint gray while a commit message said
they were July blue. For each token below, the LAST declaration in the
file must be the settled value.
"""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

SETTLED = {                         # docs/DESIGN-RULES.md, Appendix A
    "--paper": "#fcfbf8",
    "--paper-sunk": "#f4f0e7",
    "--ink": "#191512",
    "--ink-muted": "#6e645a",
    "--rule": "#e6e0d4",
    "--rule-strong": "#918470",   # amended 2026-09-22, DESIGN-RULES §19
    "--accent": "#d12b1d",          # vermilion: the rubric, the current state
    "--link": "#2a4c9b",
    "--highlight": "#f7e6b0",
    "--evidence-exact": "#1f7a46",
    "--evidence-inferred": "#8a6100",
    "--evidence-uncertain": "#8a1c1c",
}


def _live(css: str) -> str:
    """The stylesheet as the browser reads it, with comments removed.

    This used to scan the raw text, which was fine until the file started
    carrying a palette inside a comment. On 13 September 2026 the drafted
    dark token set was parked, commented, under the live tokens, and because
    it sits LATER in the file every token it names won this check: the test
    reported the site's accent as the dark palette's #f0655a. Nothing was
    wrong with the site. A commented declaration cannot override anything.

    Stripping comments does not weaken the check, which is about which
    declaration a browser ends up applying. A real late override is still
    caught, because a real one is not inside a comment.
    """
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _last_value(css: str, token: str) -> str:
    last = ""
    for m in re.finditer(re.escape(token) + r"\s*:\s*([^;]+);", _live(css)):
        last = m.group(1).split("/*")[0].strip().lower()
    return last


def test_a_commented_palette_does_not_count_as_a_declaration():
    """The guard on the guard. A token named only inside a comment is not
    declared, and a token declared for real after it still wins."""
    css = ":root { --accent: #d12b1d; }\n/* :root { --accent: #ffffff; } */\n"
    assert _last_value(css, "--accent") == "#d12b1d"
    css += ":root { --accent: #000000; }\n"
    assert _last_value(css, "--accent") == "#000000", \
        "stripping comments has stopped this noticing a real late override"


def test_the_last_declaration_of_each_token_is_the_settled_value():
    css = (REPO / "web" / "static" / "css" / "site.css").read_text()
    wrong = {}
    for token, value in SETTLED.items():
        got = _last_value(css, token)
        if got != value:
            wrong[token] = got
    assert not wrong, wrong


RETIRED = (
    "#d4af37", "#b8932e", "#c9a84a",       # the gold palette
    "#4b72f3", "#3d5fe0", "#2b3ea7",       # the ultramarine one
    "#faf2ec", "#f3ece4", "#9894a8",       # the parchment one
    "rgba(212,175,55", "rgba(75,114,243",
    "#278458", "#206a45",                  # the green
    "#e7e1d3", "#241f19", "#8f271f", "#385161",   # the vellum surface
)


def test_no_drawing_carries_a_retired_palette():
    """Charts, maps and graphs paint onto canvas and SVG, which inherit no
    CSS, so each script once kept its own copy of the colours. The copies
    went stale: every chart on the site was still drawing the gold long
    after the site had left it, and no stylesheet lint could see it. The
    drawn palette now comes from web/static/js/palette.js, which reads the
    tokens; a retired colour reappearing anywhere is this test failing."""
    roots = [REPO / "web" / "static" / "js", REPO / "web" / "templates"]
    offenders = {}
    for root in roots:
        for path in sorted(root.rglob("*")):
            if path.suffix not in {".js", ".html"} or path.name == "palette.js":
                continue
            low = path.read_text().lower()
            hits = [c for c in RETIRED if c in low]
            if hits:
                offenders[path.name] = hits
    assert not offenders, offenders


def test_site_css_is_the_only_screen_stylesheet():
    """Every lint above reads site.css, so a second screen stylesheet is a
    blind spot: circle.css sat on the connections page repainting the strip
    beige while the palette and radius lints passed over site.css. One
    screen stylesheet; print.css styles a different medium."""
    files = {p.name for p in (REPO / "web" / "static" / "css").glob("*.css")}
    assert files == {"site.css", "print.css"}, sorted(files)
